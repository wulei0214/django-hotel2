from decimal import Decimal
from threading import local
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F, Q, Sum
from django.db.models.signals import m2m_changed
from django.utils import timezone


class ImmutableFinancialFactQuerySet(models.QuerySet):
    """支付、退款和现金变动禁止绕过领域服务进行批量修改或删除。"""

    def update(self, **kwargs):
        raise ValidationError("财务事实禁止 QuerySet.update；请调用 BillingService。")

    def delete(self):
        raise ValidationError("财务事实禁止批量删除；请保留账务审计轨迹。")

    def bulk_create(self, objs, **kwargs):
        raise ValidationError("财务事实禁止 bulk_create；请逐笔调用领域服务。")

    def bulk_update(self, objs, fields, **kwargs):
        raise ValidationError("财务事实禁止 bulk_update；请调用 BillingService。")


class ApprovalRecord(models.Model):
    """不可变高危审批事实；退款、冲销、夜审重开等通过此记录执行双人控制。"""

    objects = models.Manager.from_queryset(ImmutableFinancialFactQuerySet)()

    class Status(models.TextChoices):
        PENDING = "PENDING", "待审批"
        APPROVED = "APPROVED", "已批准"
        REJECTED = "REJECTED", "已驳回"
        EXPIRED = "EXPIRED", "已过期"
        CANCELLED = "CANCELLED", "已撤销"

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="approval_records",
        verbose_name="物业",
    )
    action_code = models.CharField(max_length=64, verbose_name="动作代码")
    entity_type = models.CharField(max_length=64, verbose_name="目标实体类型")
    entity_id = models.CharField(max_length=64, verbose_name="目标实体ID")
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="approvals_requested",
        verbose_name="申请人",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="approvals_approved",
        verbose_name="审批人",
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING, verbose_name="审批状态"
    )
    reason = models.CharField(max_length=240, verbose_name="申请原因")
    payload_snapshot = models.JSONField(null=True, blank=True, verbose_name="申请参数快照")
    idempotency_key = models.CharField(max_length=64, unique=True, verbose_name="幂等键")
    approved_at = models.DateTimeField(null=True, blank=True, verbose_name="审批时间")
    expires_at = models.DateTimeField(null=True, blank=True, verbose_name="过期时间")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="申请时间")

    class Meta:
        verbose_name = "高危审批记录"
        verbose_name_plural = "高危审批记录"
        ordering = ("-created_at",)
        indexes = [
            models.Index(
                fields=("property", "action_code", "status"), name="idx_approval_prop_action"
            ),
            models.Index(fields=("entity_type", "entity_id"), name="idx_approval_entity"),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding:
            if self.status != self.Status.PENDING or self.approved_by_id or self.approved_at:
                raise ValidationError("审批记录必须从待审批状态创建。")
        else:
            previous = (
                type(self)
                .objects.filter(pk=self.pk)
                .values(
                    "property_id",
                    "action_code",
                    "entity_type",
                    "entity_id",
                    "requested_by_id",
                    "reason",
                    "payload_snapshot",
                    "idempotency_key",
                    "expires_at",
                    "status",
                )
                .first()
            )
            if previous:
                immutable = (
                    "property_id",
                    "action_code",
                    "entity_type",
                    "entity_id",
                    "requested_by_id",
                    "reason",
                    "payload_snapshot",
                    "idempotency_key",
                    "expires_at",
                )
                if any(previous[field] != getattr(self, field) for field in immutable):
                    raise ValidationError("审批申请事实不可修改。")
                if previous["status"] != self.Status.PENDING:
                    raise ValidationError("已决策审批记录不可修改。")
                if self.status not in (
                    self.Status.APPROVED,
                    self.Status.REJECTED,
                    self.Status.EXPIRED,
                    self.Status.CANCELLED,
                ):
                    raise ValidationError("审批记录只允许从待审批转为最终状态。")
                if self.status in (self.Status.APPROVED, self.Status.REJECTED):
                    if not self.approved_by_id or not self.approved_at:
                        raise ValidationError("审批通过/驳回必须记录审批人和时间。")
                    if self.approved_by_id == self.requested_by_id:
                        raise ValidationError("申请人不能审批自己的申请。")
                elif self.approved_by_id:
                    raise ValidationError("过期/撤销审批不得伪造审批人。")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("审批记录不可删除")

    def __str__(self):
        return f"{self.action_code} {self.entity_type}#{self.entity_id} {self.status}"


class ImmutableApprovalEventQuerySet(models.QuerySet):
    """审批事件只追加：禁止批量改/删，也禁止批量建（须逐条走服务层）。"""

    def update(self, **kwargs):
        raise ValidationError("审批事件只追加，禁止 update。")

    def delete(self):
        raise ValidationError("审批事件只追加，禁止批量删除。")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("审批事件只追加，禁止 bulk_update。")


class ApprovalEvent(models.Model):
    """高危审批的只追加事件流（DOC-100 R-08 / ARCH-11 项一，2026-12-20）。

    为什么需要独立事件表：``ApprovalRecord`` 是「当前状态」的不可变事实，
    只能在 PENDING → 终态之间**改一次**；它无法承载「谁在什么时间、以什么
    请求链路、从哪个 IP 做了这次决定」这类**逐次发生**的轨迹。审计与合规
    追问的往往是后者：一次审批被驳回过、又重发再审，历史只剩最后状态时
    无法复盘。本表把每次动作各落一行，永不覆盖。

    设计边界（裁定明确要求，勿放宽）：
      * **只追加**：模型层禁 update/delete/bulk_update；无任何修改路径。
        生产库触发器由 DBA 在具备权限的环境安装（本机 MySQL 无 SUPER，
        建触发器报 1419，见 DOC-100 C-08），模型层拦截是当前有效护栏。
      * **不改既有审批语义**：本表是旁路记录，不参与 SoD（Q-05）、状态机
        与幂等仲裁；``ApprovalRecord`` 仍是唯一权威状态。
      * **不存敏感载荷**：只存动作、状态流转与请求元信息，不复制
        ``payload_snapshot``，避免把敏感参数再存一份。
      * **不含附件**：附件能力按 R-09 未获批准，转 PMS3，本模型不留挂载点。
    """

    class Action(models.TextChoices):
        REQUEST = "REQUEST", "发起申请"
        APPROVE = "APPROVE", "审批通过"
        REJECT = "REJECT", "审批驳回"
        EXPIRE = "EXPIRE", "超时过期"
        CANCEL = "CANCEL", "撤销"

    property: models.ForeignKey = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="approval_events",
        verbose_name="物业",
    )
    approval_record: models.ForeignKey = models.ForeignKey(
        ApprovalRecord,
        on_delete=models.PROTECT,
        related_name="events",
        verbose_name="审批记录",
        help_text="指向 ApprovalRecord（权威状态）；本表只记录逐次动作",
    )
    action: models.CharField = models.CharField(
        max_length=16, choices=Action.choices, verbose_name="事件动作"
    )
    from_status: models.CharField = models.CharField(
        max_length=12, blank=True, verbose_name="原状态"
    )
    to_status: models.CharField = models.CharField(max_length=12, verbose_name="目标状态")
    action_code: models.CharField = models.CharField(max_length=64, verbose_name="审批动作代码快照")
    entity_type: models.CharField = models.CharField(max_length=64, verbose_name="目标实体类型快照")
    entity_id: models.CharField = models.CharField(max_length=64, verbose_name="目标实体ID快照")
    actor: models.ForeignKey = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="approval_events",
        verbose_name="操作人",
        help_text="系统触发（如超时过期）为空",
    )
    reason: models.CharField = models.CharField(
        max_length=240, blank=True, verbose_name="原因/说明"
    )
    request_id: models.CharField = models.CharField(
        max_length=64, blank=True, verbose_name="请求链路ID"
    )
    ip: models.GenericIPAddressField = models.GenericIPAddressField(
        null=True, blank=True, verbose_name="来源IP"
    )
    user_agent: models.CharField = models.CharField(
        max_length=240, blank=True, verbose_name="User-Agent"
    )
    created_at: models.DateTimeField = models.DateTimeField(
        auto_now_add=True, verbose_name="发生时间"
    )

    objects = models.Manager.from_queryset(ImmutableApprovalEventQuerySet)()

    class Meta:
        verbose_name = "审批事件"
        verbose_name_plural = "审批事件"
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=("property", "created_at"), name="idx_approval_evt_prop_time"),
            models.Index(
                fields=("approval_record", "created_at"), name="idx_approval_evt_rec_time"
            ),
            models.Index(
                fields=("property", "action", "created_at"), name="idx_approval_evt_action"
            ),
        ]

    def save(self, *args, **kwargs):
        """只允许创建；任何对已存在行的保存一律拒绝。"""
        if not self._state.adding:
            raise ValidationError("审批事件只追加，禁止修改。")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("审批事件只追加，不可删除")

    def __str__(self):
        return f"{self.action} {self.action_code} {self.from_status}->{self.to_status}"


class Folio(models.Model):
    """住客账单（户头）：V1.1 M-04 支持多账单（主账/住客/公司/内部/押金）。

    规则：每张预订只有一个 MASTER 账单（数据库约束）；预订余额 = 所有未关闭
    Folio 余额之和；不可变凭证不搬迁——拆账/转账经 FolioTransfer 记录表达。
    """

    class Status(models.TextChoices):
        OPEN = "OPEN", "未结"
        CLOSED = "CLOSED", "已结"
        VOIDED = "VOIDED", "已作废"

    class FolioType(models.TextChoices):
        MASTER = "MASTER", "主账单"
        GUEST = "GUEST", "住客分账"
        COMPANY = "COMPANY", "公司账"
        HOUSE = "HOUSE", "内部账"
        DEPOSIT = "DEPOSIT", "押金单"

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="folios",
        verbose_name="所属酒店",
    )
    reservation = models.ForeignKey(
        "reservations.Reservation",
        on_delete=models.PROTECT,
        related_name="folios",
        verbose_name="预订主单",
        help_text="M-04：一单可多账单；MASTER 唯一（数据库约束）",
    )
    # 外键 attname：运行时由 ForeignKey 提供，无 django-stubs 时显式声明供类型检查识别。
    reservation_id: Any
    property_id: Any
    folio_type = models.CharField(
        max_length=12, choices=FolioType.choices, default=FolioType.MASTER, verbose_name="账单类型"
    )
    master_reservation_key = models.CharField(
        max_length=32, null=True, blank=True, unique=True, editable=False, verbose_name="主账唯一键"
    )
    guest = models.ForeignKey(
        "guests.Guest",
        on_delete=models.PROTECT,
        related_name="folios",
        verbose_name="住客",
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.OPEN,
        verbose_name="户头状态",
    )
    currency = models.CharField(max_length=3, default="CNY", verbose_name="币种")
    opened_at = models.DateTimeField(auto_now_add=True, verbose_name="开户时间")
    closed_at = models.DateTimeField(null=True, blank=True, verbose_name="结账时间")

    class Meta:
        ordering = ("-opened_at",)
        verbose_name = "住客账单"
        verbose_name_plural = "住客账单"

    def save(self, *args, **kwargs):
        desired_key = (
            str(self.reservation_id)
            if self.reservation_id and self.folio_type == self.FolioType.MASTER
            else None
        )
        if self.master_reservation_key != desired_key:
            self.master_reservation_key = desired_key
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"master_reservation_key"}
        if self.folio_type == self.FolioType.MASTER and self.reservation_id:
            dup = (
                Folio.objects.filter(
                    reservation_id=self.reservation_id,
                    folio_type=self.FolioType.MASTER,
                )
                .exclude(pk=self.pk)
                .exists()
            )
            if dup:
                raise ValidationError("该预订已存在主账单（M-04：MASTER 唯一）")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reservation.booking_no} / {self.status}"


class FolioTransfer(models.Model):
    """账务转移记录（V1.1 M-04）：不搬迁原凭证，成对表达转出/转入。"""

    from_folio = models.ForeignKey(
        Folio, on_delete=models.PROTECT, related_name="transfers_out", verbose_name="转出账单"
    )
    to_folio = models.ForeignKey(
        Folio, on_delete=models.PROTECT, related_name="transfers_in", verbose_name="转入账单"
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="转移金额")
    reason = models.CharField(max_length=240, verbose_name="原因")
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="folio_transfers_approved",
        verbose_name="审批人",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="时间")

    class Meta:
        verbose_name = "账务转移记录"
        verbose_name_plural = "账务转移记录"
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.from_folio_id}→{self.to_folio_id} {self.amount}"


class ImmutableLedgerEntryQuerySet(models.QuerySet):
    def delete(self):
        raise ValidationError("LedgerEntry 不允许批量物理删除；请创建红字冲销凭证。")

    def update(self, **kwargs):
        raise ValidationError("LedgerEntry 不允许直接修改；请创建红字冲销凭证。")

    def bulk_create(self, objs, **kwargs):
        raise ValidationError("LedgerEntry 必须通过 BillingService 逐笔追加。")

    def bulk_update(self, objs, fields, **kwargs):
        raise ValidationError("LedgerEntry 不允许批量修改；请创建红字冲销凭证。")


class LedgerEntry(models.Model):
    """不可变账本凭证：账务事实只增不改不删，错账用红字冲销（void_of 指向原凭证）。"""

    objects = models.Manager.from_queryset(ImmutableLedgerEntryQuerySet)()

    class EntryType(models.TextChoices):
        ROOM_CHARGE = "ROOM_CHARGE", "房费"
        DEPOSIT = "DEPOSIT", "押金"
        PAYMENT = "PAYMENT", "收款"
        REFUND = "REFUND", "退款"
        ADJUSTMENT = "ADJUSTMENT", "调整"
        REVERSAL = "REVERSAL", "红字冲销"

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="ledger_entries",
        verbose_name="所属酒店",
    )
    folio = models.ForeignKey(
        Folio,
        on_delete=models.PROTECT,
        related_name="entries",
        verbose_name="住客账单",
    )
    stay = models.ForeignKey(
        "reservations.Stay",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="ledger_entries",
        verbose_name="关联在住",
        help_text="房费凭证关联到具体在住记录；其他类型可空",
    )
    entry_type = models.CharField(
        max_length=20,
        choices=EntryType.choices,
        verbose_name="凭证类型",
    )
    # Folio 视角：消费/房费为正；押金/收款为负；余额为正表示客人仍需支付。
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="金额（带符号）",
        help_text="房费/消费为正，押金/收款为负，不得为 0；红字冲销为负数",
    )
    currency = models.CharField(max_length=3, default="CNY", verbose_name="币种")
    business_date = models.DateField(
        verbose_name="营业日期",
        help_text="夜审口径的营业日，非自然日",
    )
    reference = models.CharField(
        max_length=160,
        unique=True,
        verbose_name="凭证号",
        help_text="全局唯一，幂等入账依据",
    )
    description = models.CharField(max_length=240, blank=True, verbose_name="摘要")
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="posted_ledger_entries",
        verbose_name="记账人",
    )
    void_of = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reversals",
        verbose_name="冲销原凭证",
        help_text="红字冲销凭证指向被冲销的原凭证；普通凭证为空",
    )
    void_reason = models.CharField(
        max_length=240,
        blank=True,
        verbose_name="冲销原因",
        help_text="红字冲销凭证必填（数据库约束强制）",
    )
    approval_record = models.ForeignKey(
        "ApprovalRecord",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reversal_entries",
        verbose_name="冲销审批记录",
        help_text="PMS2 新冲销必须关联值班经理/店长已批准的审批记录；历史冲销可为空",
    )
    legacy_workflow = models.BooleanField(
        default=False,
        verbose_name="历史旧流程冲销",
        help_text="仅迁移前无法证明审批关联的历史红字凭证为 True；新冲销必须为 False",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="入账时间")

    class Meta:
        verbose_name = "不可变账本凭证"
        verbose_name_plural = "不可变账本凭证"
        ordering = ("created_at", "id")
        indexes = [
            models.Index(fields=("property", "business_date"), name="idx_ledger_prop_date"),
            models.Index(fields=("folio", "business_date"), name="idx_ledger_folio_date"),
        ]
        constraints = [
            models.CheckConstraint(check=~Q(amount=0), name="ck_ledger_amount_nonzero"),
            models.CheckConstraint(
                check=Q(void_of__isnull=True) | Q(void_reason__gt=""),
                name="ck_ledger_reversal_has_reason",
            ),
            models.CheckConstraint(
                check=(
                    Q(entry_type="REVERSAL", legacy_workflow=True, approval_record__isnull=True)
                    | Q(
                        entry_type="REVERSAL",
                        legacy_workflow=False,
                        approval_record__isnull=False,
                        void_of__isnull=False,
                        void_reason__gt="",
                    )
                    | (
                        ~Q(entry_type="REVERSAL")
                        & Q(
                            legacy_workflow=False,
                            approval_record__isnull=True,
                            void_of__isnull=True,
                        )
                    )
                ),
                name="ck_ledger_reversal_approval_link",
            ),
        ]
        # 红字冲销使用 billing.reverse_entry（财务申请/执行）与
        # billing.reversal_approve（值班经理/店长审批），不复用旧权限码。
        permissions = (
            ("reverse_entry", "可以申请并执行已批准的账本红字冲销（LedgerEntry）"),
            ("reversal_approve", "可以审批账本红字冲销申请（LedgerEntry）"),
        )

    def __str__(self):
        return f"{self.reference}: {self.amount} {self.currency}"

    def save(self, *args, **kwargs):
        # WB-083：仿 AuditEvent.save() 的只追加模式——账本凭证只允许新建。
        # 实例已存在（self.pk 且库中已有该行）时拒绝保存，禁止通过
        # 实例 save() 修改任何账务事实；错账必须走红字冲销
        # （BillingService.reverse_entry）新增等额反向凭证表达。
        # 批量旁路（update/bulk_update/bulk_create/delete）由
        # ImmutableLedgerEntryQuerySet 守卫拦截，两处守卫互补。
        if self.pk is not None and (
            not self._state.adding or LedgerEntry.objects.filter(pk=self.pk).exists()
        ):
            raise ValueError("账本凭证不可变，禁止修改已存在的账务凭证；错账请创建红字冲销凭证。")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("LedgerEntry 不允许物理删除；请创建红字冲销凭证。")


class Payment(models.Model):
    """支付流水：一笔支付意图及其结果，与预订关联、入账后落到账本凭证。"""

    objects = models.Manager.from_queryset(ImmutableFinancialFactQuerySet)()

    class Status(models.TextChoices):
        CREATED = "CREATED", "已创建"
        PENDING = "PENDING", "待支付"
        SUCCEEDED = "SUCCEEDED", "成功"
        FAILED = "FAILED", "失败"
        CANCELLED = "CANCELLED", "已取消"
        REFUND_PENDING = "REFUND_PENDING", "退款处理中"
        PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED", "部分退款"
        REFUNDED = "REFUNDED", "已退款"

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name="所属酒店",
    )
    reservation = models.ForeignKey(
        "reservations.Reservation",
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name="预订主单",
    )
    folio = models.ForeignKey(
        Folio,
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name="住客账单",
    )
    cashier_shift = models.ForeignKey(
        "CashierShift",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name="收银班次",
        help_text="人工现金收款必须关联当班；线上/非现金支付可为空",
    )
    provider = models.CharField(
        max_length=24,
        default="mock",
        verbose_name="支付渠道",
        help_text="如 mock（本地模拟）/ wechat / alipay",
    )
    provider_ref = models.CharField(
        max_length=80,
        unique=True,
        verbose_name="渠道流水号",
        help_text="支付渠道返回的唯一引用，回调幂等依据",
    )
    method = models.CharField(max_length=24, default="MOCK", verbose_name="支付方式")
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="支付金额",
        help_text="必须大于 0",
    )
    currency = models.CharField(max_length=3, default="CNY", verbose_name="币种")
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name="支付状态",
    )
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name="支付完成时间")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(check=Q(amount__gt=0), name="ck_payment_amount_positive"),
        ]
        verbose_name = "支付流水"
        verbose_name_plural = "支付流水"

    def save(self, *args, **kwargs):
        if self._state.adding:
            if self.status not in (
                self.Status.CREATED,
                self.Status.PENDING,
                self.Status.SUCCEEDED,
                self.Status.FAILED,
                self.Status.CANCELLED,
            ):
                raise ValidationError("支付流水不得以退款完成状态直接创建。")
        else:
            previous = (
                type(self)
                .objects.filter(pk=self.pk)
                .values(
                    "cashier_shift_id",
                    "provider",
                    "provider_ref",
                    "method",
                    "amount",
                    "currency",
                    "property_id",
                    "reservation_id",
                    "folio_id",
                    "paid_at",
                    "status",
                )
                .first()
            )
            if previous:
                immutable = (
                    "cashier_shift_id",
                    "provider",
                    "provider_ref",
                    "method",
                    "amount",
                    "currency",
                    "property_id",
                    "reservation_id",
                    "folio_id",
                )
                if any(previous[field] != getattr(self, field) for field in immutable):
                    raise ValidationError("支付流水的原始交易事实及班次归属不可修改。")
                if previous["paid_at"] and self.paid_at != previous["paid_at"]:
                    raise ValidationError("支付成功时间不可回写。")
                allowed = {
                    self.Status.CREATED: {
                        self.Status.CREATED,
                        self.Status.PENDING,
                        self.Status.FAILED,
                        self.Status.CANCELLED,
                    },
                    self.Status.PENDING: {
                        self.Status.PENDING,
                        self.Status.SUCCEEDED,
                        self.Status.FAILED,
                        self.Status.CANCELLED,
                    },
                    self.Status.SUCCEEDED: {
                        self.Status.SUCCEEDED,
                        self.Status.REFUND_PENDING,
                        self.Status.PARTIALLY_REFUNDED,
                        self.Status.REFUNDED,
                    },
                    self.Status.REFUND_PENDING: {
                        self.Status.REFUND_PENDING,
                        self.Status.SUCCEEDED,
                        self.Status.PARTIALLY_REFUNDED,
                        self.Status.REFUNDED,
                    },
                    self.Status.PARTIALLY_REFUNDED: {
                        self.Status.PARTIALLY_REFUNDED,
                        self.Status.REFUND_PENDING,
                        self.Status.REFUNDED,
                    },
                    # 渠道迟到 SUCCESS 是外部资金事实，允许纠正本地先前的
                    # FAILED/CANCELLED 意图状态；必须由回调服务同时生成补偿审计。
                    self.Status.FAILED: {self.Status.FAILED, self.Status.SUCCEEDED},
                    self.Status.CANCELLED: {self.Status.CANCELLED, self.Status.SUCCEEDED},
                    self.Status.REFUNDED: {self.Status.REFUNDED},
                }
                if self.status not in allowed.get(previous["status"], {previous["status"]}):
                    raise ValidationError("支付状态不允许该迁移。")
                if self.status != previous["status"] and self.status in (
                    self.Status.PARTIALLY_REFUNDED,
                    self.Status.REFUNDED,
                ):
                    refunded_total = _current_refund_facts(
                        payment_id=self.pk, status=Refund.Status.SUCCEEDED
                    ).aggregate(total=models.Sum("amount"))["total"] or Decimal("0.00")
                    has_pending_refund = _current_refund_facts(
                        payment_id=self.pk,
                        status__in=(Refund.Status.PENDING, Refund.Status.APPROVED),
                    ).exists()
                    if has_pending_refund:
                        raise ValidationError(
                            "存在待审批/已批准退款时，支付状态必须保持 REFUND_PENDING。"
                        )
                    if self.status == self.Status.PARTIALLY_REFUNDED:
                        if not (Decimal("0.00") < refunded_total < self.amount):
                            raise ValidationError("部分退款状态必须与已执行退款累计金额一致。")
                    elif refunded_total < self.amount:
                        raise ValidationError("已退款状态必须有足额成功退款凭证。")
                if (
                    self.status != previous["status"]
                    and self.status == self.Status.REFUND_PENDING
                    and not _current_refund_facts(
                        payment_id=self.pk,
                        status__in=(Refund.Status.PENDING, Refund.Status.APPROVED),
                    ).exists()
                ):
                    raise ValidationError("退款处理中状态必须存在待审批或已批准退款申请。")
                if (
                    self.status != previous["status"]
                    and previous["status"] == self.Status.REFUND_PENDING
                    and self.status == self.Status.SUCCEEDED
                ):
                    if _current_refund_facts(
                        payment_id=self.pk, status=Refund.Status.SUCCEEDED
                    ).exists():
                        raise ValidationError("已有成功退款的支付不得回退为全额未退款状态。")
                    if _current_refund_facts(
                        payment_id=self.pk,
                        status__in=(Refund.Status.PENDING, Refund.Status.APPROVED),
                    ).exists():
                        raise ValidationError("仍有待处理退款的支付不得回退为 SUCCEEDED。")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("支付流水不可物理删除；请按业务规则退款或冲销。")

    def __str__(self):
        return f"{self.provider_ref} / {self.status}"


class Refund(models.Model):
    """退款申请、审批和执行三段独立事实；只有执行成功才追加 REFUND 凭证。"""

    objects = models.Manager.from_queryset(ImmutableFinancialFactQuerySet)()

    class Status(models.TextChoices):
        PENDING = "PENDING", "待审批"
        APPROVED = "APPROVED", "已批准待执行"
        SUCCEEDED = "SUCCEEDED", "已执行完成"
        REJECTED = "REJECTED", "已驳回"
        EXPIRED = "EXPIRED", "已过期"

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="refunds",
        verbose_name="所属酒店",
    )
    approval_record = models.ForeignKey(
        ApprovalRecord,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="refunds",
        verbose_name="关联审批记录",
    )
    payment = models.ForeignKey(
        Payment,
        on_delete=models.PROTECT,
        related_name="refunds",
        verbose_name="原支付流水",
    )
    refund_liability = models.ForeignKey(
        "RefundLiability",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="refunds",
        verbose_name="关联待退款负债",
        help_text="仅用于财务后续主动发起退款时关联待退款负债；不自动发起退款。",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="退款金额")
    currency = models.CharField(max_length=3, default="CNY", verbose_name="币种")
    reason = models.CharField(max_length=240, verbose_name="退款原因")
    idempotency_key = models.CharField(max_length=64, verbose_name="幂等键")
    provider_ref = models.CharField(max_length=80, unique=True, verbose_name="退款登记编号")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name="退款状态",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="requested_refunds",
        verbose_name="申请人",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="approved_refunds",
        verbose_name="审批人",
    )
    executed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="executed_refunds",
        verbose_name="执行人",
    )
    executed_at = models.DateTimeField(null=True, blank=True, verbose_name="执行时间")
    execution_reference = models.CharField(
        max_length=80, blank=True, verbose_name="退款渠道/凭据参考号"
    )
    execution_idempotency_key = models.CharField(
        max_length=96, null=True, blank=True, unique=True, verbose_name="退款执行幂等键"
    )
    execution_shift = models.ForeignKey(
        "CashierShift",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="executed_refunds",
        verbose_name="退款执行班次",
    )
    legacy_workflow = models.BooleanField(
        default=False,
        editable=False,
        verbose_name="历史退款流程记录",
        help_text="迁移前无法证明申请/审批/执行三方分离的历史记录；只读保留，不代表新流程验收。",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="申请时间")
    processed_at = models.DateTimeField(null=True, blank=True, verbose_name="处理时间")
    # WB-EMP-01 同类治理：MySQL 8 不支持 condition 唯一约束（W036）。
    # 用可空唯一键在数据库层保证「同一物业内渠道退款凭据不重复」；
    # execution_reference 为空（现金退款）时为 NULL，不受唯一约束限制。
    execution_reference_key = models.CharField(
        max_length=128,
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="退款渠道凭据唯一键",
    )

    class Meta:
        verbose_name = "退款申请"
        verbose_name_plural = "退款申请"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("property", "idempotency_key"),
                name="uq_refund_property_idempotency",
            ),
            models.CheckConstraint(check=Q(amount__gt=0), name="ck_refund_amount_positive"),
            models.CheckConstraint(
                check=(
                    Q(legacy_workflow=True)
                    | Q(approved_by__isnull=True)
                    | ~Q(requested_by=F("approved_by"))
                ),
                name="ck_refund_sod_request_approve",
            ),
            models.CheckConstraint(
                check=(
                    Q(legacy_workflow=True)
                    | Q(executed_by__isnull=True)
                    | ~Q(requested_by=F("executed_by"))
                ),
                name="ck_refund_sod_request_execute",
            ),
            models.CheckConstraint(
                check=(
                    Q(legacy_workflow=True)
                    | Q(executed_by__isnull=True)
                    | Q(approved_by__isnull=True)
                    | ~Q(approved_by=F("executed_by"))
                ),
                name="ck_refund_sod_approve_execute",
            ),
            models.CheckConstraint(
                check=(
                    Q(legacy_workflow=True)
                    | (
                        Q(status="PENDING", approved_by__isnull=True)
                        | Q(
                            status__in=("APPROVED", "SUCCEEDED", "REJECTED"),
                            approved_by__isnull=False,
                        )
                        | Q(status="EXPIRED", approved_by__isnull=True)
                    )
                ),
                name="ck_refund_approval_facts",
            ),
            models.CheckConstraint(
                check=(
                    Q(legacy_workflow=True)
                    | (
                        Q(
                            status="SUCCEEDED",
                            executed_by__isnull=False,
                            executed_at__isnull=False,
                            execution_idempotency_key__isnull=False,
                        )
                    )
                    | (
                        Q(
                            status__in=("PENDING", "APPROVED", "REJECTED", "EXPIRED"),
                            executed_by__isnull=True,
                            executed_at__isnull=True,
                            execution_idempotency_key__isnull=True,
                            execution_shift__isnull=True,
                        )
                    )
                ),
                name="ck_refund_execution_facts",
            ),
            models.CheckConstraint(
                check=(
                    Q(legacy_workflow=True) | Q(status="PENDING") | Q(approval_record__isnull=False)
                ),
                name="ck_refund_nonpending_approval_record",
            ),
            models.CheckConstraint(
                check=(
                    Q(legacy_workflow=True)
                    | (
                        Q(status__in=("PENDING", "APPROVED"), processed_at__isnull=True)
                        | Q(
                            status__in=("REJECTED", "SUCCEEDED", "EXPIRED"),
                            processed_at__isnull=False,
                        )
                    )
                ),
                name="ck_refund_processed_at_state",
            ),
            models.CheckConstraint(
                check=(Q(legacy_workflow=True) | Q(status="SUCCEEDED") | Q(execution_reference="")),
                name="ck_refund_execution_reference_state",
            ),
        ]
        permissions = (
            ("refund_request", "可以登记退款申请"),
            ("refund_approve", "可以审批退款申请"),
            ("refund_execute", "可以执行已批准退款"),
        )

    def save(self, *args, **kwargs):
        # MySQL 8 无 partial index：以可空唯一键替代 condition UniqueConstraint。
        # 必须与 update_fields 同步写入，否则执行成功写入参考号时约束不生效。
        reference = (self.execution_reference or "").strip()
        self.execution_reference_key = (
            f"{self.property_id}:{reference}" if reference and self.property_id else None
        )
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"execution_reference_key"}
        if self.payment_id and self.property_id != self.payment.property_id:
            raise ValidationError("退款与原支付必须属于同一物业。")
        if self.payment_id and self.currency != self.payment.currency:
            raise ValidationError("退款币种必须与原支付币种一致。")
        if self.refund_liability_id:
            liability = self.refund_liability
            if (
                liability.property_id != self.property_id
                or liability.reservation_id != self.payment.reservation_id
                or liability.folio_id != self.payment.folio_id
                or liability.currency != self.currency
            ):
                raise ValidationError(
                    "退款、待退款负债与原支付必须属于同一物业、预订、账单和币种。"
                )
            if not liability.source_payments.filter(pk=self.payment_id).exists():
                raise ValidationError("退款原支付必须属于该待退款负债登记的候选支付流水。")
        if not self.legacy_workflow and self.status == self.Status.SUCCEEDED:
            if self.payment.method == "CASH":
                if not self.execution_shift_id:
                    raise ValidationError("现金退款执行成功必须关联执行人本人收银班次。")
                shift = self.execution_shift
                if shift.property_id != self.property_id or shift.cashier_id != self.executed_by_id:
                    raise ValidationError("现金退款执行班次必须属于当前物业和实际执行人。")
            elif self.execution_shift_id:
                raise ValidationError("非现金退款不得伪造现金执行班次。")
        if self._state.adding:
            if self.legacy_workflow:
                raise ValidationError(
                    "legacy_workflow 仅允许历史数据迁移设置，新退款不得伪装成历史记录。"
                )
            if (
                self.status != self.Status.PENDING
                or self.approved_by_id
                or self.executed_by_id
                or self.executed_at
                or self.execution_reference
                or self.execution_idempotency_key
                or self.execution_shift_id
                or self.processed_at
            ):
                raise ValidationError("退款必须从待审批申请开始，不能直接创建已审批/已执行记录。")
        else:
            previous = (
                type(self)
                .objects.filter(pk=self.pk)
                .values(
                    "payment_id",
                    "refund_liability_id",
                    "property_id",
                    "requested_by_id",
                    "amount",
                    "currency",
                    "reason",
                    "idempotency_key",
                    "provider_ref",
                    "approval_record_id",
                    "approved_by_id",
                    "executed_by_id",
                    "executed_at",
                    "execution_reference",
                    "execution_idempotency_key",
                    "execution_shift_id",
                    "processed_at",
                    "status",
                    "legacy_workflow",
                )
                .first()
            )
            if previous:
                immutable_request = (
                    "payment_id",
                    "refund_liability_id",
                    "property_id",
                    "requested_by_id",
                    "amount",
                    "currency",
                    "reason",
                    "idempotency_key",
                    "provider_ref",
                    "legacy_workflow",
                )
                if any(previous[field] != getattr(self, field) for field in immutable_request):
                    raise ValidationError(
                        "退款申请的原支付、物业、申请人、金额、原因和编号不可修改。"
                    )
                if previous["legacy_workflow"] != self.legacy_workflow:
                    raise ValidationError("历史退款流程标记由数据迁移维护，业务代码不得修改。")
                immutable_once_set = (
                    "approval_record_id",
                    "approved_by_id",
                    "executed_by_id",
                    "executed_at",
                    "execution_reference",
                    "execution_idempotency_key",
                    "execution_shift_id",
                    "processed_at",
                )
                if previous["legacy_workflow"]:
                    historical_fields = immutable_once_set + ("status",)
                    if any(previous[field] != getattr(self, field) for field in historical_fields):
                        raise ValidationError("历史退款记录只读，不能补写或改写审批/执行事实。")
                elif previous["status"] in (
                    self.Status.SUCCEEDED,
                    self.Status.REJECTED,
                    self.Status.EXPIRED,
                ):
                    # 终态后所有审批/执行字段（包括空参考号、空班次）都冻结；
                    # 否则现金退款的空 execution_reference 可在事后被补写篡改。
                    terminal_fields = immutable_once_set + ("status",)
                    if any(previous[field] != getattr(self, field) for field in terminal_fields):
                        raise ValidationError("已完成/已驳回退款的审批与执行事实不可修改。")
                else:
                    for field in immutable_once_set:
                        old_value = previous[field]
                        if old_value not in (None, "") and getattr(self, field) != old_value:
                            raise ValidationError("退款审批/执行事实不可覆盖或改写。")
                    allowed = {
                        self.Status.PENDING: {
                            self.Status.PENDING,
                            self.Status.APPROVED,
                            self.Status.REJECTED,
                            self.Status.EXPIRED,
                        },
                        self.Status.APPROVED: {self.Status.APPROVED, self.Status.SUCCEEDED},
                        self.Status.SUCCEEDED: {self.Status.SUCCEEDED},
                        self.Status.REJECTED: {self.Status.REJECTED},
                        self.Status.EXPIRED: {self.Status.EXPIRED},
                    }
                    if self.status not in allowed.get(previous["status"], {previous["status"]}):
                        raise ValidationError("退款状态不允许该迁移。")
        if not self.legacy_workflow:
            if self.approved_by_id and self.approved_by_id == self.requested_by_id:
                raise ValidationError("退款申请人与审批人必须是不同账号。")
            if self.executed_by_id and self.executed_by_id == self.requested_by_id:
                raise ValidationError("退款申请人与执行人必须是不同账号。")
            if (
                self.executed_by_id
                and self.approved_by_id
                and self.executed_by_id == self.approved_by_id
            ):
                raise ValidationError("退款审批人与执行人必须是不同账号。")
            if self.status == self.Status.PENDING and self.approved_by_id:
                raise ValidationError("待审批退款不得预先设置审批人。")
            if (
                self.status in (self.Status.APPROVED, self.Status.REJECTED, self.Status.SUCCEEDED)
                and not self.approved_by_id
            ):
                raise ValidationError("已审批/驳回/执行退款必须记录审批人。")
            if (
                self.status
                in (
                    self.Status.APPROVED,
                    self.Status.REJECTED,
                    self.Status.SUCCEEDED,
                    self.Status.EXPIRED,
                )
                and not self.approval_record_id
            ):
                raise ValidationError("已审批/驳回/执行/过期退款必须关联审批记录。")
            if self.status == self.Status.EXPIRED and self.approved_by_id:
                raise ValidationError("已过期退款不得伪造审批人。")
            if self.status == self.Status.SUCCEEDED:
                if (
                    not self.executed_by_id
                    or not self.executed_at
                    or not self.execution_idempotency_key
                    or not self.processed_at
                ):
                    raise ValidationError(
                        "退款执行成功必须完整记录执行人、时间、处理时间和幂等键。"
                    )
            elif (
                self.executed_by_id
                or self.executed_at
                or self.execution_reference
                or self.execution_idempotency_key
                or self.execution_shift_id
            ):
                raise ValidationError("退款未执行成功前不得写入执行事实。")
            if self.status in (self.Status.PENDING, self.Status.APPROVED) and self.processed_at:
                raise ValidationError("待审批/已批准待执行退款不得预先写入处理完成时间。")
            if self.status in (self.Status.REJECTED, self.Status.EXPIRED) and not self.processed_at:
                raise ValidationError("已驳回/已过期退款必须记录处理时间。")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("退款事实不可物理删除；必须保留申请、审批与执行轨迹。")

    def __str__(self):
        return f"{self.provider_ref} / {self.status}"


class RefundLiability(models.Model):
    """退房后待财务处理的退款负债；登记负债不等于申请或执行退款。"""

    objects = models.Manager.from_queryset(ImmutableFinancialFactQuerySet)()

    class Status(models.TextChoices):
        OPEN = "OPEN", "待处理"
        PARTIALLY_SETTLED = "PARTIALLY_SETTLED", "部分处理"
        SETTLED = "SETTLED", "已处理"

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="refund_liabilities",
        verbose_name="所属酒店",
    )
    reservation = models.ForeignKey(
        "reservations.Reservation",
        on_delete=models.PROTECT,
        related_name="refund_liabilities",
        verbose_name="预订主单",
    )
    folio = models.OneToOneField(
        Folio, on_delete=models.PROTECT, related_name="refund_liability", verbose_name="来源账单"
    )
    source_payments = models.ManyToManyField(
        Payment,
        blank=True,
        related_name="candidate_refund_liabilities",
        verbose_name="候选原支付流水",
        help_text="仅记录可供财务核对的原支付候选，不代表系统已分配退款金额。",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="负债原始金额")
    remaining_amount = models.DecimalField(
        max_digits=12, decimal_places=2, verbose_name="待处理余额"
    )
    currency = models.CharField(max_length=3, default="CNY", verbose_name="币种")
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN, verbose_name="负债状态"
    )
    idempotency_key = models.CharField(max_length=96, unique=True, verbose_name="幂等键")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="created_refund_liabilities",
        verbose_name="登记人",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="登记时间")
    settled_at = models.DateTimeField(null=True, blank=True, verbose_name="结清时间")

    class Meta:
        verbose_name = "待退款负债"
        verbose_name_plural = "待退款负债"
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(check=Q(amount__gt=0), name="ck_rfl_amt_pos"),
            models.CheckConstraint(
                # DEC-02-A1：经批准执行的账务调整可增加应退净额（remaining_amount
                # 允许超过原始登记额），数据库只保留非负下限。
                check=Q(remaining_amount__gte=0),
                name="ck_rfl_rem_nonneg",
            ),
            models.CheckConstraint(
                # DEC-02-A1：经批准调整执行后 remaining_amount 可不等于原始额
                # （冲销/新增应退会增大、抵扣会减小），状态由服务层同步维护。
                check=(
                    Q(status="OPEN", remaining_amount=F("amount"), settled_at__isnull=True)
                    | Q(status="PARTIALLY_SETTLED", settled_at__isnull=True, remaining_amount__gt=0)
                    & ~Q(remaining_amount=F("amount"))
                    | Q(status="SETTLED", remaining_amount=0, settled_at__isnull=False)
                ),
                name="ck_rfl_status",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.folio_id:
            folio = self.folio
            if (
                folio.property_id != self.property_id
                or folio.reservation_id != self.reservation_id
                or self.reservation.property_id != self.property_id
                or self.reservation.currency != self.currency
            ):
                raise ValidationError("待退款负债、账单与预订必须属于同一物业、预订和币种。")
            if folio.currency != self.currency:
                raise ValidationError("待退款负债币种必须与来源账单一致。")
        if self.amount is None or self.amount <= 0:
            raise ValidationError("待退款负债金额必须大于零。")
        # DEC-02-A1：经批准执行的冲销/新增应退调整可增加应退净额，
        # remaining_amount 允许超过原始登记额；下限仍为 0（禁止负余额）。
        # 上限保护由服务层承担：仅"已批准调整执行"与"退款执行"可变动余额。
        if self.remaining_amount is None or self.remaining_amount < 0:
            raise ValidationError("待退款负债余额不能为负数。")
        expected = (
            self.Status.OPEN
            if self.remaining_amount == self.amount
            else (
                self.Status.SETTLED if self.remaining_amount == 0 else self.Status.PARTIALLY_SETTLED
            )
        )
        if self.status != expected:
            raise ValidationError("待退款负债状态必须与剩余金额一致。")
        if (self.status == self.Status.SETTLED) != bool(self.settled_at):
            raise ValidationError("待退款负债结清时间必须与结清状态一致。")
        if self.pk:
            previous = (
                type(self)
                .objects.filter(pk=self.pk)
                .values(
                    "property_id",
                    "reservation_id",
                    "folio_id",
                    "amount",
                    "remaining_amount",
                    "status",
                    "settled_at",
                    "currency",
                    "idempotency_key",
                    "created_by_id",
                )
                .first()
            )
            if previous:
                immutable = (
                    "property_id",
                    "reservation_id",
                    "folio_id",
                    "amount",
                    "currency",
                    "idempotency_key",
                    "created_by_id",
                )
                if any(previous[field] != getattr(self, field) for field in immutable):
                    raise ValidationError("待退款负债来源、原始金额和登记事实不可修改。")
                # DEC-02-A1：回增仅允许"已批准账务调整执行"这一受控通道
                # （调用方必须显式传 sanctioned_increase=True，并同事务落审计），
                # 普通编辑回增仍然禁止。
                sanctioned = bool(kwargs.pop("sanctioned_increase", False))
                if self.remaining_amount > previous["remaining_amount"] and not sanctioned:
                    raise ValidationError(
                        "待退款负债余额只能因退款成功而减少；回增必须经"
                        "已批准账务调整执行通道（DEC-02-A1）。"
                    )
                if (
                    previous["status"] == self.Status.SETTLED
                    and (
                        self.status != self.Status.SETTLED
                        or self.settled_at != previous["settled_at"]
                    )
                    and not sanctioned
                ):
                    raise ValidationError("已结清待退款负债不可重新打开或修改结清时间。")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("待退款负债是财务追踪事实，禁止物理删除。")

    def __str__(self):
        return f"{self.folio_id} / {self.remaining_amount} {self.currency} / {self.status}"


def _validate_refund_liability_payment_candidates(
    sender, instance, action, reverse, pk_set, **kwargs
):
    """候选原支付只能属于负债相同的物业、预订、账单和币种。"""
    if action != "pre_add" or not pk_set:
        return
    if reverse:
        payments = [instance]
        liabilities = RefundLiability.objects.filter(pk__in=pk_set).values(
            "property_id", "reservation_id", "folio_id", "currency"
        )
        payment = payments[0]
        for liability in liabilities:
            if (
                payment.property_id != liability["property_id"]
                or payment.reservation_id != liability["reservation_id"]
                or payment.folio_id != liability["folio_id"]
                or payment.currency != liability["currency"]
            ):
                raise ValidationError("候选原支付必须与待退款负债属于同一物业、预订、账单和币种。")
        return

    payments = Payment.objects.filter(pk__in=pk_set).values(
        "property_id", "reservation_id", "folio_id", "currency"
    )
    for payment in payments:
        if (
            payment["property_id"] != instance.property_id
            or payment["reservation_id"] != instance.reservation_id
            or payment["folio_id"] != instance.folio_id
            or payment["currency"] != instance.currency
        ):
            raise ValidationError("候选原支付必须与待退款负债属于同一物业、预订、账单和币种。")


m2m_changed.connect(
    _validate_refund_liability_payment_candidates,
    sender=RefundLiability.source_payments.through,
    dispatch_uid="billing.validate_refund_liability_payment_candidates",
)


def _current_refund_facts(**filters):
    """支付状态机校验读取退款事实必须基于“当前读”。

    MySQL REPEATABLE READ 下，事务内普通读使用事务首个一致读建立的旧快照；
    支付行锁等待期间其他事务可能已提交新的退款申请/执行。若用普通读校验
    支付状态迁移，会依据过期快照放行与事实不符的状态。因此事务内一律用
    SELECT ... FOR UPDATE 当前读（与 BillingService 的 Payment→Refund 全局
    锁顺序一致）；autocommit 下每条语句本身即当前读，无需加锁。
    """
    qs = Refund.objects.all()
    if transaction.get_connection().in_atomic_block:
        qs = qs.select_for_update()
    return qs.filter(**filters)


class CashierShift(models.Model):
    """现金班次对账（V1.1 M-10 P1）：前台现金收支按班次闭合，差异必须说明。"""

    objects = models.Manager.from_queryset(ImmutableFinancialFactQuerySet)()

    class ShiftStatus(models.TextChoices):
        # WB-095：RECONCILED 是不可达状态——班次只能从 OPEN 创建并只能
        # 关账为 CLOSED（save 状态机），关班即完成对账，全代码库无任何
        # 写入/引用，故删除该未使用状态（迁移 0027 同步 choices）。
        OPEN = "OPEN", "开班中"
        CLOSED = "CLOSED", "已关班"

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="cashier_shifts",
        verbose_name="所属酒店",
    )
    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cashier_shifts",
        verbose_name="收银员",
    )
    opened_at = models.DateTimeField(auto_now_add=True, verbose_name="开班时间")
    closed_at = models.DateTimeField(null=True, blank=True, verbose_name="关班时间")
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="closed_cashier_shifts",
        verbose_name="关班人",
    )
    opening_cash = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00"), verbose_name="开班备用金"
    )
    expected_cash = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="应收现金",
        help_text="关班时由系统计算（开班备用金 + 现金收入 - 现金支出）",
    )
    actual_cash = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, verbose_name="实收现金"
    )
    variance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="差异金额",
        help_text="actual - expected；差异必须填写说明",
    )
    variance_reason = models.CharField(max_length=240, blank=True, verbose_name="差异说明")
    status = models.CharField(
        max_length=12,
        choices=ShiftStatus.choices,
        default=ShiftStatus.OPEN,
        verbose_name="班次状态",
    )
    open_shift_key = models.CharField(
        max_length=96,
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="开放班次唯一键",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        verbose_name = "现金班次"
        verbose_name_plural = "现金班次"
        ordering = ("-opened_at",)
        constraints = [
            models.CheckConstraint(
                check=Q(opening_cash__gte=0), name="ck_cashier_shift_opening_cash_nonnegative"
            ),
            models.CheckConstraint(
                check=Q(expected_cash__isnull=True) | Q(expected_cash__gte=0),
                name="ck_cashier_shift_expected_cash_nonnegative",
            ),
            models.CheckConstraint(
                check=Q(actual_cash__isnull=True) | Q(actual_cash__gte=0),
                name="ck_cashier_shift_actual_cash_nonnegative",
            ),
        ]
        permissions = (
            ("cashier_shift_manage", "可以开立和关闭收银班次"),
            ("cash_movement_manage", "可以登记班次现金收入与支出"),
        )

    def save(self, *args, **kwargs):
        if self.opening_cash is None or self.opening_cash < 0:
            raise ValidationError("开班备用金不能为负数。")
        if self._state.adding:
            if self.status != self.ShiftStatus.OPEN:
                raise ValidationError("收银班次必须从 OPEN 状态创建。")
            if any(
                value is not None
                for value in (
                    self.closed_at,
                    self.closed_by_id,
                    self.expected_cash,
                    self.actual_cash,
                    self.variance,
                )
            ):
                raise ValidationError("新班次不得预先写入关班事实。")
        else:
            previous = (
                type(self)
                .objects.filter(pk=self.pk)
                .values(
                    "property_id",
                    "cashier_id",
                    "opened_at",
                    "opening_cash",
                    "status",
                    "closed_at",
                    "closed_by_id",
                    "expected_cash",
                    "actual_cash",
                    "variance",
                    "variance_reason",
                )
                .first()
            )
            if previous:
                immutable = ("property_id", "cashier_id", "opened_at", "opening_cash")
                if any(previous[field] != getattr(self, field) for field in immutable):
                    raise ValidationError("班次物业、收银员、开班时间和备用金不可修改。")
                if previous["status"] == self.ShiftStatus.OPEN:
                    if self.status not in (self.ShiftStatus.OPEN, self.ShiftStatus.CLOSED):
                        raise ValidationError("班次只允许从 OPEN 关账为 CLOSED。")
                    if self.status == self.ShiftStatus.OPEN and any(
                        value is not None
                        for value in (
                            self.closed_at,
                            self.closed_by_id,
                            self.expected_cash,
                            self.actual_cash,
                            self.variance,
                        )
                    ):
                        raise ValidationError("OPEN 班次不得提前写入关班事实。")
                    if self.status == self.ShiftStatus.CLOSED:
                        if (
                            not self.closed_at
                            or not self.closed_by_id
                            or self.expected_cash is None
                            or self.actual_cash is None
                            or self.variance is None
                        ):
                            raise ValidationError(
                                "关班必须完整记录关班人、时间、应有现金、实盘现金和差异。"
                            )
                        if self.expected_cash < 0 or self.actual_cash < 0:
                            raise ValidationError("关班应有现金和实盘现金不能为负数。")
                        if self.variance != self.actual_cash - self.expected_cash:
                            raise ValidationError("关班差异必须等于实盘现金减去应有现金。")
                        if self.variance != 0 and not (self.variance_reason or "").strip():
                            raise ValidationError("现金差异非零必须填写差异说明。")
                else:
                    closure_fields = (
                        "status",
                        "closed_at",
                        "closed_by_id",
                        "expected_cash",
                        "actual_cash",
                        "variance",
                        "variance_reason",
                    )
                    if any(previous[field] != getattr(self, field) for field in closure_fields):
                        raise ValidationError("已关班的财务事实不可修改或重新打开。")
        desired_key = (
            f"{self.property_id}:{self.cashier_id}"
            if self.property_id and self.cashier_id and self.status == self.ShiftStatus.OPEN
            else None
        )
        if self.open_shift_key != desired_key:
            self.open_shift_key = desired_key
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"open_shift_key"}
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("收银班次是财务事实，禁止物理删除。")

    def __str__(self):
        return f"{self.property_id}/{self.cashier_id} {self.status}"


class CashierShiftMovement(models.Model):
    """班次现金增减事实；只追加，作为备用金调整/现金支出的审计来源。"""

    objects = models.Manager.from_queryset(ImmutableFinancialFactQuerySet)()

    class Direction(models.TextChoices):
        IN = "IN", "现金收入/补入"
        OUT = "OUT", "现金支出/取出"

    shift = models.ForeignKey(
        CashierShift,
        on_delete=models.PROTECT,
        related_name="cash_movements",
        verbose_name="收银班次",
    )
    direction = models.CharField(max_length=3, choices=Direction.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=240)
    idempotency_key = models.CharField(max_length=64)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cashier_shift_movements",
        verbose_name="登记人",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")
        constraints = [
            models.UniqueConstraint(
                fields=("shift", "idempotency_key"), name="uq_shift_movement_idempotency"
            ),
            models.CheckConstraint(check=Q(amount__gt=0), name="ck_shift_movement_amount_positive"),
            models.CheckConstraint(
                check=Q(direction__in=("IN", "OUT")), name="ck_shift_movement_direction"
            ),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding:
            shift = (
                CashierShift.objects.filter(pk=self.shift_id)
                .values("status", "cashier_id", "opening_cash")
                .first()
            )
            if shift is None:
                raise ValidationError("现金变动必须关联有效收银班次。")
            if shift["status"] != CashierShift.ShiftStatus.OPEN:
                raise ValidationError("已关班的收银班次不得新增现金变动。")
            if shift["cashier_id"] != self.created_by_id:
                raise ValidationError("现金变动登记人必须是该班次收银员。")
            # WB-092-旧：模型层兜底（服务层 record_shift_movement 之外的
            # 直写路径也必须受控）——OUT 不得超过班次当时可用现金。口径与
            # BillingService.cash_shift_breakdown 一致：开班备用金 + 现金收入
            # − 现金退款 + IN 合计 − OUT 合计（不含本条；本条尚未入库）。
            if self.direction == CashierShiftMovement.Direction.OUT:
                cash_income = Payment.objects.filter(
                    cashier_shift_id=self.shift_id,
                    method="CASH",
                    status__in=(
                        Payment.Status.SUCCEEDED,
                        Payment.Status.REFUND_PENDING,
                        Payment.Status.PARTIALLY_REFUNDED,
                        Payment.Status.REFUNDED,
                    ),
                ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
                cash_refunds = Refund.objects.filter(
                    execution_shift_id=self.shift_id,
                    payment__method="CASH",
                    status=Refund.Status.SUCCEEDED,
                ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
                cash_in = CashierShiftMovement.objects.filter(
                    shift_id=self.shift_id,
                    direction=CashierShiftMovement.Direction.IN,
                ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
                cash_out = CashierShiftMovement.objects.filter(
                    shift_id=self.shift_id,
                    direction=CashierShiftMovement.Direction.OUT,
                ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
                available_cash = (
                    shift["opening_cash"] + cash_income - cash_refunds + cash_in - cash_out
                )
                if self.amount is not None and self.amount > available_cash:
                    raise ValidationError(
                        f"班次现金余额不足：当前应有 {available_cash}，" f"本次支出 {self.amount}。"
                    )
        elif self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("班次现金变动是不可变财务事实，禁止修改。")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("班次现金变动是不可变财务事实，禁止删除。")


class ChargeLine(models.Model):
    """账单科目明细（V1.1 M-11 P1）：一笔凭证拆成房费/餐饮/服务费/税等科目行。

    规则：sum(ChargeLine.amount) = LedgerEntry.amount。
    """

    class ChargeType(models.TextChoices):
        ROOM = "ROOM", "房费"
        FOOD = "FOOD", "餐饮"
        LAUNDRY = "LAUNDRY", "洗衣"
        EXTRA_BED = "EXTRA_BED", "加床"
        SERVICE = "SERVICE", "服务费"
        PENALTY = "PENALTY", "违约金"
        OTHER = "OTHER", "其他"

    ledger_entry = models.ForeignKey(
        LedgerEntry, on_delete=models.PROTECT, related_name="charge_lines", verbose_name="账本凭证"
    )
    charge_type = models.CharField(
        max_length=12, choices=ChargeType.choices, verbose_name="科目类型"
    )
    revenue_code = models.CharField(max_length=32, blank=True, verbose_name="收入科目")
    description = models.CharField(max_length=240, blank=True, verbose_name="摘要")
    quantity = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("1.00"), verbose_name="数量"
    )
    unit_price = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00"), verbose_name="单价"
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="金额")
    tax_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00"), verbose_name="税额"
    )
    tax_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("0.00"), verbose_name="税率%"
    )
    is_tax_inclusive = models.BooleanField(default=True, verbose_name="含税价")
    department = models.CharField(max_length=32, blank=True, verbose_name="部门")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        verbose_name = "账单科目明细"
        verbose_name_plural = "账单科目明细"
        ordering = ("ledger_entry_id", "id")

    def __str__(self):
        return f"{self.ledger_entry_id}:{self.charge_type} {self.amount}"


class TaxLine(models.Model):
    """税费行（V1.1 M-11 P1）：发票/税额追溯。"""

    charge_line = models.ForeignKey(
        ChargeLine, on_delete=models.PROTECT, related_name="tax_lines", verbose_name="科目明细"
    )
    tax_code = models.CharField(max_length=32, verbose_name="税种代码")
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, verbose_name="税率%")
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="税额")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        verbose_name = "税费行"
        verbose_name_plural = "税费行"

    def __str__(self):
        return f"{self.charge_line_id}:{self.tax_code} {self.tax_amount}"


class BillingAdjustment(models.Model):
    """DEC-02-A1：退房后账务调整/抵扣独立记录（财务发起、值班经理审批）。

    原始 RefundLiability.amount 冻结不改写；经批准并执行的调整通过独立
    凭证与负债余额变化体现，净额可从原始负债、已执行调整与已成功退款
    完整重建。记录不可物理删除或改写。
    """

    objects = models.Manager.from_queryset(ImmutableFinancialFactQuerySet)()

    class AdjustmentType(models.TextChoices):
        CHARGE_ADD = "CHARGE_ADD", "费用补记（形成抵扣，减少应退净额）"
        CHARGE_REVERSE = "CHARGE_REVERSE", "费用冲销（增加应退净额）"
        REFUND_INCREASE = "REFUND_INCREASE", "新增应退款事项（增加应退净额）"

    class Status(models.TextChoices):
        REQUESTED = "REQUESTED", "待审批"
        APPROVED = "APPROVED", "已批准待执行"
        EXECUTED = "EXECUTED", "已执行"
        REJECTED = "REJECTED", "已驳回"

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="billing_adjustments",
        verbose_name="所属酒店",
    )
    reservation = models.ForeignKey(
        "reservations.Reservation",
        on_delete=models.PROTECT,
        related_name="billing_adjustments",
        verbose_name="预订主单",
    )
    folio = models.ForeignKey(
        Folio, on_delete=models.PROTECT, related_name="billing_adjustments", verbose_name="来源账单"
    )
    refund_liability = models.ForeignKey(
        RefundLiability,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="billing_adjustments",
        verbose_name="关联待退款负债",
    )
    adjustment_type = models.CharField(
        max_length=20, choices=AdjustmentType.choices, verbose_name="调整类型"
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="调整金额")
    currency = models.CharField(max_length=3, default="CNY", verbose_name="币种")
    reason = models.CharField(max_length=240, verbose_name="调整原因")
    evidence_note = models.CharField(
        max_length=500, blank=True, default="", verbose_name="证据/备注"
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.REQUESTED, verbose_name="状态"
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="requested_billing_adjustments",
        verbose_name="财务发起人",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="approved_billing_adjustments",
        verbose_name="审批人",
    )
    executed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="executed_billing_adjustments",
        verbose_name="执行人",
    )
    requested_at = models.DateTimeField(auto_now_add=True, verbose_name="发起时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")
    approved_at = models.DateTimeField(null=True, blank=True, verbose_name="审批时间")
    executed_at = models.DateTimeField(null=True, blank=True, verbose_name="执行时间")
    ledger_entry = models.ForeignKey(
        LedgerEntry,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="billing_adjustments",
        verbose_name="调整凭证",
    )
    idempotency_key = models.CharField(max_length=96, unique=True, verbose_name="幂等键")

    class Meta:
        verbose_name = "账务调整（DEC-02-A1）"
        verbose_name_plural = "账务调整（DEC-02-A1）"
        ordering = ("-requested_at",)
        constraints = [
            models.CheckConstraint(check=Q(amount__gt=0), name="ck_adj_amt_pos"),
        ]

    def __str__(self):
        return f"{self.adjustment_type} {self.amount} {self.currency} [{self.status}]"


class CheckoutExceptionRelease(models.Model):
    """DEC-02-B2：退房异常放行与待财务核查记录。

    不是退款负债：不进入退款申请入口，不作为可退款余额。仅当财务核查
    证据补齐并通过受控流程后，才转登记正式 RefundLiability 或按审批关闭。
    """

    objects = models.Manager.from_queryset(ImmutableFinancialFactQuerySet)()

    class ReasonCode(models.TextChoices):
        NO_PAYMENT_SOURCE = "NO_PAYMENT_SOURCE", "无可用原支付来源"
        LEDGER_MISSING = "LEDGER_MISSING", "收款账本凭证缺失"
        INSUFFICIENT_CANDIDATE = "INSUFFICIENT_CANDIDATE", "候选原支付可退余额不足"
        INCONSISTENT_RELATION = "INCONSISTENT_RELATION", "支付/凭证/关联关系不一致"
        OTHER = "OTHER", "其他需财务核查情形"

    class Status(models.TextChoices):
        REQUESTED = "REQUESTED", "待审批"
        APPROVED = "APPROVED", "已批准待放行"
        RELEASED = "RELEASED", "已放行待财务核查"
        CONVERTED_LIABILITY = "CONVERTED_LIABILITY", "已转正式退款负债"
        CLOSED_NO_REFUND = "CLOSED_NO_REFUND", "核查无需退款已关闭"
        REJECTED = "REJECTED", "已驳回"

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="checkout_exception_releases",
        verbose_name="所属酒店",
    )
    reservation = models.ForeignKey(
        "reservations.Reservation",
        on_delete=models.PROTECT,
        related_name="checkout_exception_releases",
        verbose_name="预订主单",
    )
    folio = models.ForeignKey(
        Folio,
        on_delete=models.PROTECT,
        related_name="checkout_exception_releases",
        verbose_name="来源账单",
    )
    stay = models.ForeignKey(
        "reservations.Stay",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="checkout_exception_releases",
        verbose_name="放行的最后入住单",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="涉及金额")
    currency = models.CharField(max_length=3, default="CNY", verbose_name="币种")
    reason_code = models.CharField(
        max_length=32, choices=ReasonCode.choices, verbose_name="异常原因代码"
    )
    reason_text = models.CharField(max_length=500, verbose_name="异常说明")
    status = models.CharField(
        max_length=24, choices=Status.choices, default=Status.REQUESTED, verbose_name="状态"
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="requested_checkout_releases",
        verbose_name="前台申请人",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="approved_checkout_releases",
        verbose_name="值班经理审批人",
    )
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="verified_checkout_releases",
        verbose_name="财务核查人",
    )
    requested_at = models.DateTimeField(auto_now_add=True, verbose_name="申请时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")
    approved_at = models.DateTimeField(null=True, blank=True, verbose_name="审批时间")
    released_at = models.DateTimeField(null=True, blank=True, verbose_name="放行时间")
    verified_at = models.DateTimeField(null=True, blank=True, verbose_name="核查时间")
    verify_note = models.CharField(max_length=500, blank=True, default="", verbose_name="核查结论")
    refund_liability = models.ForeignKey(
        RefundLiability,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="checkout_exception_releases",
        verbose_name="转出的正式负债",
    )
    idempotency_key = models.CharField(max_length=96, unique=True, verbose_name="幂等键")
    # WB-112：MySQL 8 不支持条件唯一索引（models.W036），用可空唯一键实现
    # 「同一 Folio 最多一笔在途异常放行」的**数据库级**兜底。服务层的
    # select_for_update(Folio) + 在途查询是主防线，本字段防止任何绕过
    # 服务层的直写或 SQLite 部署（行锁为 no-op）产生两笔在途申请。
    active_folio_key = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="在途放行唯一键",
    )

    _ACTIVE_RELEASE_STATUSES = ("REQUESTED", "APPROVED", "RELEASED")

    def save(self, *args, **kwargs):
        desired = (
            f"cxr:folio:{self.folio_id}"
            if self.status in self._ACTIVE_RELEASE_STATUSES and self.folio_id
            else None
        )
        if self.active_folio_key != desired:
            self.active_folio_key = desired
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"active_folio_key"}
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = "退房异常放行（DEC-02-B2）"
        verbose_name_plural = "退房异常放行（DEC-02-B2）"
        ordering = ("-requested_at",)
        constraints = [
            models.CheckConstraint(check=Q(amount__gte=0), name="ck_cxr_amt_nonneg"),
        ]

    def __str__(self):
        return f"{self.reason_code} {self.amount} {self.currency} [{self.status}]"


class PaymentIntent(models.Model):
    """支付意图：PMS 发起的一次支付请求，不代表渠道已扣款。

    状态机：CREATED→PENDING→PROCESSING→SUCCEEDED/FAILED/EXPIRED/CANCELLED
    PENDING/PROCESSING→UNKNOWN（非终态需查询）；SUCCEEDED 不可回退。
    FAILED/EXPIRED/CANCELLED 后重新支付创建新意图。
    """

    objects = models.Manager.from_queryset(ImmutableFinancialFactQuerySet)()

    class Status(models.TextChoices):
        CREATED = "CREATED", "已创建"
        PENDING = "PENDING", "待支付"
        PROCESSING = "PROCESSING", "处理中"
        SUCCEEDED = "SUCCEEDED", "成功"
        FAILED = "FAILED", "失败"
        EXPIRED = "EXPIRED", "已过期"
        CANCELLED = "CANCELLED", "已取消"
        UNKNOWN = "UNKNOWN", "未知（需查询）"

    class Purpose(models.TextChoices):
        ROOM_FEE = "ROOM_FEE", "房费"
        DEPOSIT = "DEPOSIT", "押金"
        OTHER = "OTHER", "其他"

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="payment_intents",
        verbose_name="所属酒店",
    )
    reservation = models.ForeignKey(
        "reservations.Reservation",
        on_delete=models.PROTECT,
        related_name="payment_intents",
        verbose_name="预订主单",
    )
    folio = models.ForeignKey(
        Folio, on_delete=models.PROTECT, related_name="payment_intents", verbose_name="来源账单"
    )
    intent_no = models.CharField(max_length=64, unique=True, verbose_name="意图编号")
    idempotency_key = models.CharField(max_length=96, unique=True, verbose_name="幂等键")
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="金额")
    currency = models.CharField(max_length=3, default="CNY", verbose_name="币种")
    purpose = models.CharField(
        max_length=16, choices=Purpose.choices, default=Purpose.ROOM_FEE, verbose_name="用途"
    )
    provider_code = models.CharField(max_length=32, default="mock", verbose_name="渠道代码")
    provider_config_version = models.CharField(
        max_length=32, blank=True, default="", verbose_name="渠道配置版本"
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.CREATED, verbose_name="状态"
    )
    expires_at = models.DateTimeField(null=True, blank=True, verbose_name="过期时间")
    max_expires_at = models.DateTimeField(null=True, blank=True, verbose_name="最大过期时间")
    extension_count = models.PositiveSmallIntegerField(default=0, verbose_name="延长次数")
    confirmed_payment = models.ForeignKey(
        Payment,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payment_intents",
        verbose_name="确认后的收款事实",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="created_payment_intents",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        verbose_name = "支付意图"
        verbose_name_plural = "支付意图"
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(check=Q(amount__gt=0), name="ck_pi_amt_pos"),
        ]
        indexes = [
            models.Index(
                fields=("property", "reservation", "status"), name="idx_pi_prop_resv_status"
            ),
        ]

    def __str__(self):
        return f"{self.intent_no} [{self.status}] {self.amount} {self.currency}"


# WB-125（第 32 轮）：渠道交易状态白名单与合法迁移矩阵由**模型层**定义为
# 唯一权威来源（payment_intents 从这里导入，服务层校验与模型校验共用
# 同一口径）。任何受控推进——即使持有授权上下文——save() 仍会再次按
# 白名单 + 迁移矩阵校验，非法状态或非法跳转一律拒绝。
PROVIDER_CHANNEL_STATUSES = frozenset(
    {
        "PENDING",  # 渠道侧待支付
        "PROCESSING",  # 渠道侧处理中（查询返回）
        "SUCCESS",  # 渠道扣款成功（必须验签，终态）
        "FAILED",  # 渠道扣款失败
        "CLOSED",  # 渠道订单关闭（超时未支付）
        "UNKNOWN",  # 渠道状态未知（须先查询渠道再推进，PAY-P0-02）
    }
)

# 合法迁移矩阵：SUCCESS 为终态；FAILED/CLOSED 仅允许沿「迟到成功」推进
# （WB-087 场景）；同状态重放视为幂等通知；UNKNOWN 经渠道查询可返回
# 任意合法状态。
PROVIDER_CHANNEL_TRANSITIONS = {
    "PENDING": frozenset({"PENDING", "PROCESSING", "SUCCESS", "FAILED", "CLOSED", "UNKNOWN"}),
    "PROCESSING": frozenset({"PROCESSING", "SUCCESS", "FAILED", "CLOSED", "UNKNOWN"}),
    "UNKNOWN": frozenset({"PENDING", "PROCESSING", "SUCCESS", "FAILED", "CLOSED", "UNKNOWN"}),
    "FAILED": frozenset({"FAILED", "SUCCESS"}),
    "CLOSED": frozenset({"CLOSED", "SUCCESS"}),
    "SUCCESS": frozenset({"SUCCESS"}),
}


# WB-125：受控状态机推进的线程本地授权令牌。第 32 轮起不再由 models 提供
# 公开的 `authorized_provider_transition` 上下文管理器——受控入口收口到
# 支付领域服务（payment_intents._provider_transition_authorization，私有
# 函数），其他模块无法从模型层获得公开的放行入口；即使绕过服务层直接
# 操作线程本地，save() 仍会按白名单 + 迁移矩阵再次校验。
_provider_transition_state = local()


def _provider_transition_authorized():
    """内部检查：当前线程是否处于领域服务的受控推进上下文内。"""
    return getattr(_provider_transition_state, "authorized", False)


class ProviderTransaction(models.Model):
    """渠道交易主记录：同一渠道交易号唯一，承载该交易**最新**渠道状态。

    WB-119：状态推进语义明确化——同一交易号的每次渠道通知/查询结果是
    一条不可变事件，落 ``ProviderTransactionEvent``（事件历史）；主记录
    仅由 ``record_provider_event`` 按受控状态机更新到最新事实，终态
    （SUCCESS）不得倒退。数据库唯一键：同一渠道交易号只归属一个意图。
    """

    objects = models.Manager.from_queryset(ImmutableFinancialFactQuerySet)()

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="provider_transactions",
        verbose_name="所属酒店",
    )
    intent = models.ForeignKey(
        PaymentIntent,
        on_delete=models.PROTECT,
        related_name="provider_transactions",
        verbose_name="关联支付意图",
    )
    provider_code = models.CharField(max_length=32, verbose_name="渠道代码")
    provider_transaction_id = models.CharField(max_length=128, verbose_name="渠道交易号")
    event_id = models.CharField(max_length=128, blank=True, default="", verbose_name="渠道事件 ID")
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="交易金额")
    currency = models.CharField(max_length=3, verbose_name="币种")
    channel_status = models.CharField(max_length=32, verbose_name="渠道状态")
    signature_verified = models.BooleanField(default=False, verbose_name="验签通过")
    occurred_at = models.DateTimeField(null=True, blank=True, verbose_name="交易发生时间")
    provider_confirmed_at = models.DateTimeField(null=True, blank=True, verbose_name="渠道确认时间")
    received_at = models.DateTimeField(auto_now_add=True, verbose_name="PMS 接收时间")
    last_queried_at = models.DateTimeField(null=True, blank=True, verbose_name="最后查询时间")
    query_count = models.PositiveSmallIntegerField(default=0, verbose_name="查询次数")
    payload_hash = models.CharField(max_length=64, blank=True, default="", verbose_name="报文摘要")
    # 同 Refund：以可空唯一键替代 MySQL 不支持的 condition UniqueConstraint，
    # 保证渠道事件（provider_code, event_id）在数据库层真实唯一。
    provider_event_key = models.CharField(
        max_length=192,
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="渠道事件唯一键",
    )

    class Meta:
        verbose_name = "渠道交易事实"
        verbose_name_plural = "渠道交易事实"
        ordering = ("-received_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("provider_code", "provider_transaction_id"), name="uq_pt_provider_txn"
            ),
        ]

    def save(self, *args, **kwargs):
        # WB-125（第 31 轮）：废除 _allow_controlled_transition 实例属性
        # 放行——任何调用方都能设置该属性，不构成可信授权。改为
        # 「事实比对 + 状态机校验」：与库中已落盘行逐字段比对，除
        # _TRANSITIONABLE_FIELDS 白名单外全部不可变；白名单字段仅允许
        # 在 authorized_provider_transition() 上下文（仅服务层状态机
        # 使用）内沿合法迁移推进。属性伪造放行标志不再有任何效果。
        if not self._state.adding:
            self._validate_controlled_update()
        event_id = (self.event_id or "").strip()
        self.provider_event_key = f"{self.provider_code}:{event_id}" if event_id else None
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"provider_event_key"}
        return super().save(*args, **kwargs)

    def _validate_controlled_update(self):
        """WB-125：既有渠道交易记录的实例级保存必须通过事实比对。"""
        previous = (
            type(self)
            .objects.filter(pk=self.pk)
            .values(
                "property_id",
                "intent_id",
                "provider_code",
                "provider_transaction_id",
                "event_id",
                "amount",
                "currency",
                "channel_status",
                "signature_verified",
                "provider_event_key",
                "occurred_at",
                "provider_confirmed_at",
                "payload_hash",
            )
            .first()
        )
        if previous is None:
            return
        immutable = (
            "property_id",
            "intent_id",
            "provider_code",
            "provider_transaction_id",
            "event_id",
            "amount",
            "currency",
            "provider_event_key",
            "occurred_at",
            "payload_hash",
        )
        changed = [f for f in immutable if previous[f] != getattr(self, f)]
        if changed:
            raise ValueError(
                "渠道交易事实不可变（WB-125）：字段 "
                f"{', '.join(changed)} 不得通过实例 save() 修改；"
                "状态变化请通过 record_provider_event 记录新的渠道事件，"
                "由受控状态机推进。"
            )
        fact_changed = (
            self.channel_status != previous["channel_status"]
            or bool(self.signature_verified) != bool(previous["signature_verified"])
            or self.provider_confirmed_at != previous["provider_confirmed_at"]
        )
        if fact_changed:
            # 渠道状态/验签/确认时间只允许在受控上下文内推进；
            # 普通调用方即使伪造放行属性也必须被拒绝。
            if not _provider_transition_authorized():
                raise ValueError(
                    "渠道交易事实不可变（WB-125）：渠道状态、验签结果与"
                    "确认时间仅允许经 record_provider_event 的受控状态机"
                    "推进，不得通过实例 save() 直接修改。"
                )
            # WB-125（第 32 轮）：受控上下文内仍须二次校验状态白名单与
            # 迁移矩阵——授权上下文不是无限通行证，非法状态（如
            # "INVALID_STATUS"）与非法跳转（如 SUCCESS→PENDING）一律拒绝。
            if self.channel_status not in PROVIDER_CHANNEL_STATUSES:
                raise ValueError(
                    f"渠道状态 {self.channel_status} 不在允许取值内"
                    f"（{sorted(PROVIDER_CHANNEL_STATUSES)}）（WB-125）。"
                )
            legal_targets = PROVIDER_CHANNEL_TRANSITIONS.get(
                previous["channel_status"], frozenset()
            )
            if self.channel_status not in legal_targets:
                raise ValueError(
                    f"渠道状态迁移 {previous['channel_status']} → "
                    f"{self.channel_status} 不在合法迁移矩阵内（WB-125）。"
                )
            if previous["signature_verified"] and not self.signature_verified:
                raise ValueError(
                    "渠道交易验签结果不可回退（WB-125）：已验签事实不得被" "未验签结果覆盖。"
                )
            if (
                self.channel_status != previous["channel_status"]
                and previous["channel_status"] == "SUCCESS"
            ):
                raise ValueError(
                    "渠道交易 SUCCESS 是终态（WB-125）：不得倒退为 " f"{self.channel_status}。"
                )
            if self.channel_status == "SUCCESS" and not self.signature_verified:
                raise ValueError("未验签事件不能推进渠道交易成功状态（WB-125）。")
            if (
                previous["provider_confirmed_at"] is not None
                and self.provider_confirmed_at != previous["provider_confirmed_at"]
            ):
                raise ValueError("渠道确认时间不可修改（WB-125）。")
            if (
                previous["provider_confirmed_at"] is None
                and self.provider_confirmed_at is not None
                and self.channel_status != "SUCCESS"
            ):
                raise ValueError("渠道确认时间只能在确认成功时写入（WB-125）。")

    def __str__(self):
        return f"{self.provider_code}:{self.provider_transaction_id} [{self.channel_status}]"


class ProviderTransactionEvent(models.Model):
    """渠道事件历史（不可变事实，WB-119）。

    同一渠道交易号的每次通知/查询结果各记一行：event_id 幂等（同一事件
    重放做完整事实核对），不同事件追加新行；事件本身永不修改。主记录
    ``ProviderTransaction`` 只保存受控状态机推进后的最新事实。
    """

    objects = models.Manager.from_queryset(ImmutableFinancialFactQuerySet)()

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="provider_transaction_events",
        verbose_name="所属酒店",
    )
    intent = models.ForeignKey(
        PaymentIntent,
        on_delete=models.PROTECT,
        related_name="provider_transaction_events",
        verbose_name="关联支付意图",
    )
    transaction = models.ForeignKey(
        ProviderTransaction,
        on_delete=models.PROTECT,
        related_name="events",
        verbose_name="渠道交易主记录",
    )
    provider_code = models.CharField(max_length=32, verbose_name="渠道代码")
    provider_transaction_id = models.CharField(max_length=128, verbose_name="渠道交易号")
    event_id = models.CharField(max_length=128, blank=True, default="", verbose_name="渠道事件 ID")
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="交易金额")
    currency = models.CharField(max_length=3, verbose_name="币种")
    channel_status = models.CharField(max_length=32, verbose_name="渠道状态")
    signature_verified = models.BooleanField(default=False, verbose_name="验签通过")
    received_at = models.DateTimeField(auto_now_add=True, verbose_name="PMS 接收时间")
    # 同 ProviderTransaction：可空唯一键替代 MySQL 不支持的条件唯一约束，
    # 保证（provider_code, event_id）在事件历史中真实唯一。
    provider_event_key = models.CharField(
        max_length=192,
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="渠道事件唯一键",
    )

    class Meta:
        verbose_name = "渠道事件历史"
        verbose_name_plural = "渠道事件历史"
        ordering = ("-received_at", "-pk")
        indexes = [
            models.Index(
                fields=["provider_code", "provider_transaction_id"], name="idx_pte_code_txn"
            ),
        ]

    def save(self, *args, **kwargs):
        # WB-119（第 31 轮）：事件历史是只追加的不可变事实——实例已存在
        # 时拒绝任何 save() 修改（同 LedgerEntry 只追加模式）；批量旁路
        # （update/bulk_update/bulk_create/delete）由
        # ImmutableFinancialFactQuerySet 拦截；实例 delete() 一并拒绝。
        if self.pk is not None and (
            not self._state.adding or type(self).objects.filter(pk=self.pk).exists()
        ):
            raise ValueError(
                "渠道事件历史不可变（WB-119）：禁止修改已存在的渠道事件；"
                "渠道状态变化请追加新的事件记录。"
            )
        event_id = (self.event_id or "").strip()
        self.provider_event_key = f"{self.provider_code}:{event_id}" if event_id else None
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"provider_event_key"}
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError(
            "渠道事件历史不可删除（WB-119）：事件只追加，原始支付状态" "证据必须永久保留。"
        )

    def __str__(self):
        return f"{self.provider_code}:{self.provider_transaction_id}#{self.event_id} [{self.channel_status}]"


class PaymentCompensationTask(models.Model):
    """D3 P0：持久化支付补偿任务。

    数据库租约/条件更新抢占；多 worker 不重复执行有效任务；
    超最大重试进 DEAD_LETTER；人工重放复用原意图幂等键。
    """

    objects = models.Manager.from_queryset(ImmutableFinancialFactQuerySet)()

    class TaskType(models.TextChoices):
        CHANNEL_QUERY = "CHANNEL_QUERY", "渠道查询"
        CALLBACK_CONFIRM_RETRY = "CALLBACK_CONFIRM_RETRY", "回调确认重试"
        PAYMENT_LEDGER_REPAIR = "PAYMENT_LEDGER_REPAIR", "支付账本修复"
        HOLD_COORDINATION = "HOLD_COORDINATION", "Hold 状态协调"
        RECONCILIATION_DIFF = "RECONCILIATION_DIFF", "对账差异处理"

    class Status(models.TextChoices):
        PENDING = "PENDING", "待执行"
        LEASED = "LEASED", "已抢占"
        SUCCEEDED = "SUCCEEDED", "成功"
        DEAD_LETTER = "DEAD_LETTER", "死信"
        CANCELLED = "CANCELLED", "已取消"

    task_type = models.CharField(max_length=32, choices=TaskType.choices, verbose_name="任务类型")
    aggregate_type = models.CharField(max_length=64, verbose_name="关联实体类型")
    aggregate_id = models.BigIntegerField(verbose_name="关联实体 ID")
    idempotency_key = models.CharField(max_length=96, unique=True, verbose_name="幂等键")
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, verbose_name="状态"
    )
    attempt_count = models.PositiveSmallIntegerField(default=0, verbose_name="已尝试次数")
    max_attempts = models.PositiveSmallIntegerField(default=5, verbose_name="最大尝试次数")
    next_attempt_at = models.DateTimeField(null=True, blank=True, verbose_name="下次执行时间")
    lease_owner = models.CharField(
        max_length=128, blank=True, default="", verbose_name="租约持有者"
    )
    lease_expires_at = models.DateTimeField(null=True, blank=True, verbose_name="租约到期时间")
    last_error_code = models.CharField(
        max_length=64, blank=True, default="", verbose_name="最后错误代码"
    )
    last_error_summary = models.CharField(
        max_length=500, blank=True, default="", verbose_name="最后错误摘要"
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    started_at = models.DateTimeField(null=True, blank=True, verbose_name="开始时间")
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name="完成时间")

    class Meta:
        verbose_name = "支付补偿任务"
        verbose_name_plural = "支付补偿任务"
        ordering = ("next_attempt_at", "created_at")
        indexes = [
            models.Index(
                fields=("task_type", "status", "next_attempt_at"), name="idx_pct_type_status_next"
            ),
        ]

    def __str__(self):
        return f"{self.task_type}:{self.aggregate_type}:{self.aggregate_id} [{self.status}]"


class FolioReconciliationRun(models.Model):
    """FIN-P0：账务对账运行（差异扫描批次）。"""

    objects = models.Manager()

    property = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="folio_reconciliation_runs",
        verbose_name="所属酒店",
    )
    scanned_at = models.DateTimeField(auto_now_add=True, verbose_name="扫描时间")
    scanned_folios = models.PositiveIntegerField(default=0, verbose_name="扫描账单数")
    diff_count = models.PositiveIntegerField(default=0, verbose_name="差异数")
    checked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="folio_reconciliation_runs",
        verbose_name="扫描人",
    )

    class Meta:
        verbose_name = "账务对账运行"
        verbose_name_plural = "账务对账运行"
        ordering = ("-scanned_at",)

    def __str__(self):
        return f"账务对账 {self.property_id} 差异 {self.diff_count}"


class FolioReconciliationDiff(models.Model):
    """FIN-P0：单条账务差异记录（只读报告，不自动改写账本）。"""

    objects = models.Manager()

    class DiffType(models.TextChoices):
        PAYMENT_NO_ENTRY = "PAYMENT_NO_ENTRY", "收款 Payment 缺对应 PAYMENT 凭证"
        ENTRY_NO_PAYMENT = "ENTRY_NO_PAYMENT", "PAYMENT 凭证缺对应 Payment"
        DEPOSIT_NO_ENTRY = "DEPOSIT_NO_ENTRY", "押金 Payment 缺对应 DEPOSIT 凭证"
        REFUND_NO_ENTRY = "REFUND_NO_ENTRY", "退款 Refund 缺对应 REFUND 凭证"
        ADJUSTMENT_NO_ENTRY = "ADJUSTMENT_NO_ENTRY", "已执行调整缺对应 ADJUSTMENT 凭证"
        CHARGE_LINES_MISMATCH = "CHARGE_LINES_MISMATCH", "凭证科目行合计与凭证金额不一致"
        BALANCE_MISMATCH = "BALANCE_MISMATCH", "Folio 余额与账本合计不一致"
        LIABILITY_NET_MISMATCH = "LIABILITY_NET_MISMATCH", "负债剩余额与重建净额不一致"

    run = models.ForeignKey(
        FolioReconciliationRun,
        on_delete=models.PROTECT,
        related_name="diffs",
        verbose_name="对账运行",
    )
    folio = models.ForeignKey(
        Folio,
        on_delete=models.PROTECT,
        related_name="reconciliation_diffs",
        verbose_name="关联账单",
    )
    diff_type = models.CharField(max_length=32, choices=DiffType.choices, verbose_name="差异类型")
    entity_type = models.CharField(max_length=64, verbose_name="关联实体类型")
    entity_id = models.BigIntegerField(verbose_name="关联实体 ID")
    detail = models.CharField(max_length=500, verbose_name="差异描述")

    class Meta:
        verbose_name = "账务差异记录"
        verbose_name_plural = "账务差异记录"
        ordering = ("-id",)

    def __str__(self):
        return f"{self.diff_type} folio={self.folio_id}"


class ImmutableBatchQuerySet(models.QuerySet):
    """迁移批次守卫（迁移方案 §5.2 · R6-03 N12）。

    第四轮设计只有 save 守卫冻结 scope——``filter(status="ACTIVE").update(...)``
    这类 QuerySet 批量路径不经过 save()，守卫会被静默绕过。故批量入口一律拒绝，
    状态流转只能走带守卫的 save()。
    """

    def update(self, **kwargs: Any) -> int:
        raise ValidationError("迁移批次禁止 QuerySet.update；状态流转须走带守卫的 save()。")

    def delete(self) -> tuple[int, dict[str, int]]:
        raise ValidationError("迁移批次禁止批量删除；请置 CLOSED 终态保留授权轨迹。")

    def bulk_create(self, objs: Any, *args: Any, **kwargs: Any) -> list[Any]:
        raise ValidationError("迁移批次禁止 bulk_create；须逐条登记审批事实。")

    def bulk_update(self, objs: Any, fields: Any, *args: Any, **kwargs: Any) -> int:
        raise ValidationError("迁移批次禁止 bulk_update；状态流转须走带守卫的 save()。")


class LegacyMigrationBatch(models.Model):
    """历史财务迁移批次授权（迁移方案 §5.2，阶段 D 受控入口的唯一凭证来源）。

    授权闭环：PENDING（迁移负责人登记）→ ACTIVE（项目负责人批准，approved_by 记录）
    → CLOSED（终态）。ACTIVE 后 scope_* 与 executed_by 冻结；CLOSED 不可重新激活。
    批准人 ≠ 执行人由 DB CheckConstraint 强制（SoD）。
    """

    objects = models.Manager.from_queryset(ImmutableBatchQuerySet)()

    class Status(models.TextChoices):
        PENDING = "PENDING", "待批准"
        ACTIVE = "ACTIVE", "执行中"
        CLOSED = "CLOSED", "已关闭"
        REJECTED = "REJECTED", "已驳回"

    # 合法状态转换白名单：PENDING→ACTIVE/CLOSED/REJECTED；ACTIVE→CLOSED；其余拒绝。
    _ALLOWED_TRANSITIONS = {
        Status.PENDING: frozenset({Status.ACTIVE, Status.CLOSED, Status.REJECTED}),
        Status.ACTIVE: frozenset({Status.CLOSED}),
        Status.CLOSED: frozenset(),
        Status.REJECTED: frozenset(),
    }
    # ACTIVE 后冻结的授权字段（改即拒绝）：授权范围与执行人不得在执行中被扩大。
    _FROZEN_WHEN_ACTIVE = (
        "scope_property_id",
        "scope_source_models",
        "scope_record_range",
        "executed_by_id",
    )

    batch_uid: models.CharField = models.CharField(
        max_length=64,
        unique=True,
        verbose_name="批次身份",
        help_text="迁移批次唯一标识；受控入口凭证绑定此值",
    )
    # 外键 attname：运行时由 ForeignKey 提供，显式声明供类型检查识别。
    approved_by_id: Any
    executed_by_id: Any
    scope_property_id: Any
    approved_by: models.ForeignKey = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="legacy_batches_approved",
        verbose_name="批准人",
    )
    approved_at: models.DateTimeField = models.DateTimeField(
        null=True, blank=True, verbose_name="批准时间"
    )
    approval_basis: models.CharField = models.CharField(
        max_length=240, blank=True, verbose_name="审批依据", help_text="批准所依据的文档/Issue 链接"
    )
    scope_property: models.ForeignKey = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="legacy_migration_batches",
        verbose_name="授权物业",
    )
    scope_source_models = models.JSONField(
        default=list, verbose_name="授权来源模型", help_text='如 ["Folio", "FinanceRecord"]'
    )
    scope_record_range = models.JSONField(
        default=dict,
        verbose_name="授权记录范围",
        help_text="pk 区间或 id 清单快照；受控入口逐条校验记录 ⊆ 此范围",
    )
    executed_by: models.ForeignKey = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="legacy_batches_executed",
        verbose_name="执行人",
        help_text="须与批准人分离（SoD）",
    )
    status: models.CharField = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING, verbose_name="批次状态"
    )
    closed_at: models.DateTimeField = models.DateTimeField(
        null=True, blank=True, verbose_name="关闭时间"
    )
    created_at: models.DateTimeField = models.DateTimeField(
        auto_now_add=True, verbose_name="登记时间"
    )

    class Meta:
        verbose_name = "历史迁移批次"
        verbose_name_plural = "历史迁移批次"
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                check=~Q(approved_by=F("executed_by")),
                name="ck_legacy_batch_sod",
            ),
        ]

    def __str__(self):
        return f"{self.batch_uid} ({self.status})"

    def save(self, *args, **kwargs):
        if self.pk is None:
            super().save(*args, **kwargs)
            return
        previous = (
            type(self)
            .objects.filter(pk=self.pk)
            .values(
                "status",
                *self._FROZEN_WHEN_ACTIVE,
            )
            .first()
        )
        if previous is None:
            super().save(*args, **kwargs)
            return
        old_status = previous["status"]
        allowed = self._ALLOWED_TRANSITIONS.get(old_status, frozenset())
        if self.status != old_status and self.status not in allowed:
            raise ValidationError(
                f"迁移批次状态不可从 {old_status} 转为 {self.status}；"
                "CLOSED 为终态且不可重新激活。"
            )
        if old_status == self.Status.ACTIVE:
            changed = [
                field
                for field in self._FROZEN_WHEN_ACTIVE
                if previous[field] != getattr(self, field)
            ]
            if changed:
                raise ValidationError(
                    "批次已 ACTIVE，授权范围与执行人已冻结，禁止修改：" + ", ".join(changed)
                )
        super().save(*args, **kwargs)


class ImmutableArchiveQuerySet(models.QuerySet):
    """归档表只读守卫（归档门禁 §5：历史只读，无有效期）。

    SQLite 测试环境无 DB 触发器——模型层是本层唯一防线；生产 MySQL 的
    归档表只读由「表权限 + 归档命令只在 D3 执行」共同保障，不做跨表触发器。
    """

    def update(self, **kwargs: Any) -> int:
        raise ValidationError("归档表只读：历史凭证禁止批量修改。")

    def delete(self) -> tuple[int, dict[str, int]]:
        raise ValidationError("归档表只读：历史凭证禁止删除。")

    def bulk_create(self, objs: Any, *args: Any, **kwargs: Any) -> list[Any]:
        raise ValidationError("归档表只读：归档须经 archive_legacy_finance 逐条写入。")

    def bulk_update(self, objs: Any, fields: Any, *args: Any, **kwargs: Any) -> int:
        raise ValidationError("归档表只读：历史凭证禁止批量修改。")


class LegacyArchiveRecord(models.Model):
    """四张 ``legacy_*_archive`` 归档表的公共契约（归档门禁 §5 结构要求）。

    结构 = 源表全列快照（类型保真）+ ``archived_at`` + ``archive_batch`` +
    ``verified_checksum``（checksum-v2 行摘要）。归档行创建即不可变：
    主键沿用源表主键，不用自增（否则无法与源表逐行对位）。
    """

    objects = models.Manager.from_queryset(ImmutableArchiveQuerySet)()

    archive_batch: models.CharField = models.CharField(
        max_length=64, db_index=True, verbose_name="归档批次"
    )
    archived_at: models.DateTimeField = models.DateTimeField(
        auto_now_add=True, verbose_name="归档时间"
    )
    verified_checksum: models.CharField = models.CharField(
        max_length=64,
        blank=True,
        verbose_name="行摘要",
        help_text="checksum-v2 行摘要（hex）；整表摘要登记在 LegacyArchiveRun",
    )
    property: models.ForeignKey = models.ForeignKey(
        "core.Property",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        db_index=True,
        verbose_name="物业归属（快照）",
        help_text=(
            "FIN-02（2026-11-16 负责人裁定）：归档表增补物业快照列；"
            "裁定 3 逐记录核验后回填，D6 归档读路径切换的物业级过滤依据。"
            "查询层按 room_id 反推在同号多物业历史数据上有歧义，故以快照列为准"
        ),
    )

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        # 归档行以源表主键显式写入，pk 一开始就非空，不能用 pk is None 判定
        # 「新建 vs 修改」——必须用 _state.adding（Django 的插入态标志）。
        if not self._state.adding:
            raise ValidationError("归档表只读：归档行创建后不可修改。")
        # 显式主键 + 非 force_insert 时 Django 会先试 UPDATE（0 行）再 INSERT，
        # 而 auto_now_add 只在插入态填充 → archived_at 会以 NULL 落库触发 NOT NULL。
        # 归档行语义就是「创建即插入」，显式 force_insert 消除这条歧义路径。
        kwargs.setdefault("force_insert", True)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("归档表只读：归档行不可删除。")


class LegacyFolioArchive(LegacyArchiveRecord):
    """旧 ``folio`` 全列快照（旧账单流水：押金/房费/消费/收款/冲账）。"""

    id: models.BigIntegerField = models.BigIntegerField(primary_key=True, verbose_name="源主键")
    order_id: models.BigIntegerField = models.BigIntegerField(
        null=True, blank=True, verbose_name="旧订单 id"
    )
    entry_type: models.CharField = models.CharField(max_length=10, verbose_name="旧类型")
    amount_text: models.CharField = models.CharField(max_length=45, verbose_name="旧金额(字符串)")
    subject: models.CharField = models.CharField(max_length=100, verbose_name="旧事由")
    date_text: models.CharField = models.CharField(max_length=45, verbose_name="旧日期(字符串)")
    handler: models.CharField = models.CharField(
        max_length=45, null=True, blank=True, verbose_name="旧经手人"
    )

    class Meta:
        verbose_name = "旧账单流水归档"
        verbose_name_plural = "旧账单流水归档"
        db_table = "legacy_folio_archive"


class LegacyFinanceRecordArchive(LegacyArchiveRecord):
    """旧 ``finance_record`` 全列快照（旧财务流水：收入/支出）。"""

    id: models.BigIntegerField = models.BigIntegerField(primary_key=True, verbose_name="源主键")
    record_type: models.CharField = models.CharField(max_length=10, verbose_name="旧类型")
    amount_text: models.CharField = models.CharField(max_length=45, verbose_name="旧金额(字符串)")
    subject: models.CharField = models.CharField(max_length=100, verbose_name="旧事由")
    related_order: models.CharField = models.CharField(
        max_length=45, null=True, blank=True, verbose_name="旧关联订单(字符串)"
    )
    date_text: models.CharField = models.CharField(max_length=45, verbose_name="旧日期(字符串)")
    handler: models.CharField = models.CharField(
        max_length=45, null=True, blank=True, verbose_name="旧经手人"
    )

    class Meta:
        verbose_name = "旧财务流水归档"
        verbose_name_plural = "旧财务流水归档"
        db_table = "legacy_finance_record_archive"


class LegacyNightAuditArchive(LegacyArchiveRecord):
    """旧 ``night_audit`` 全列快照（旧夜审日结）。"""

    id: models.BigIntegerField = models.BigIntegerField(primary_key=True, verbose_name="源主键")
    business_date_text: models.CharField = models.CharField(
        max_length=45, verbose_name="旧营业日期(字符串)"
    )
    in_house_count: models.IntegerField = models.IntegerField(default=0, verbose_name="旧在住单数")
    rollover_total_text: models.CharField = models.CharField(
        max_length=45, null=True, blank=True, verbose_name="旧过租总额(字符串)"
    )
    no_show_count: models.IntegerField = models.IntegerField(default=0, verbose_name="旧未到处理数")
    operator: models.CharField = models.CharField(max_length=45, verbose_name="旧操作人")
    executed_at_text: models.CharField = models.CharField(
        max_length=45, verbose_name="旧执行时间(字符串)"
    )

    class Meta:
        verbose_name = "旧夜审记录归档"
        verbose_name_plural = "旧夜审记录归档"
        db_table = "legacy_night_audit_archive"


class LegacyAccommodationArchive(LegacyArchiveRecord):
    """旧 ``accommodation`` 全列快照（订单主表；归档只做快照，不改旧表）。

    含顾客关联与联系方式——查询通道的权限/脱敏要求见归档门禁 §4.1，
    归档表本身不提供对外报表出口。
    """

    id: models.BigIntegerField = models.BigIntegerField(primary_key=True, verbose_name="源主键")
    client_id: models.IntegerField = models.IntegerField(
        null=True, blank=True, verbose_name="旧顾客 id"
    )
    room_id: models.IntegerField = models.IntegerField(
        null=True, blank=True, verbose_name="旧客房编号"
    )
    check_in_text: models.CharField = models.CharField(
        max_length=45, null=True, blank=True, verbose_name="旧入住日期(字符串)"
    )
    status: models.CharField = models.CharField(
        max_length=10, null=True, blank=True, verbose_name="旧订单状态"
    )
    contact_phone: models.CharField = models.CharField(
        max_length=45, null=True, blank=True, verbose_name="旧联系电话"
    )
    received_amount_text: models.CharField = models.CharField(
        max_length=45, null=True, blank=True, verbose_name="旧收款金额(字符串)"
    )
    deposit_text: models.CharField = models.CharField(
        max_length=45, null=True, blank=True, verbose_name="旧押金(字符串)"
    )
    check_out_text: models.CharField = models.CharField(
        max_length=45, null=True, blank=True, verbose_name="旧退房日期(字符串)"
    )
    reversed_by: models.CharField = models.CharField(
        max_length=45, null=True, blank=True, verbose_name="旧冲账人"
    )
    reversed_at_text: models.CharField = models.CharField(
        max_length=45, null=True, blank=True, verbose_name="旧冲账日期(字符串)"
    )

    class Meta:
        verbose_name = "旧客房订单归档"
        verbose_name_plural = "旧客房订单归档"
        db_table = "legacy_accommodation_archive"


class LegacyClientArchive(LegacyArchiveRecord):
    """旧 ``client`` 快照（顾客主档；M5-4 §2.1/§2.3 PII 门禁版）。

    姓名/身份证号为高敏 PII：密文 + 带密钥 HMAC 盲索引（V1.1 §3.2 裁定
    唯一方案，明文快照已被否决）；id 为映射锚点（LegacyRecordLink 源）。
    归档表无揭示出口；揭示需求经映射后新侧受控通道承接。
    """

    id: models.BigIntegerField = models.BigIntegerField(
        primary_key=True, verbose_name="源主键(顾客id)"
    )
    name_ciphertext: models.CharField = models.CharField(
        max_length=256,
        null=True,
        blank=True,
        verbose_name="姓名密文",
        help_text="Fernet(PII_KEY, 规范化姓名)；明文快照已被 V1.1 §3.2 否决",
    )
    name_hash: models.CharField = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        verbose_name="姓名盲索引",
        help_text="HMAC-SHA256(PII_KEY, 规范化姓名)，判等核对用",
        db_index=True,
    )
    id_no_ciphertext: models.CharField = models.CharField(
        max_length=256,
        null=True,
        blank=True,
        verbose_name="身份证号密文",
        help_text="与 encrypt_doc_no 同机制（末位 X 规整后加密）",
    )
    id_no_hash: models.CharField = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        verbose_name="身份证号盲索引",
        help_text="与 doc_no_hash 同机制",
        db_index=True,
    )

    class Meta:
        verbose_name = "旧顾客主档归档"
        verbose_name_plural = "旧顾客主档归档"
        db_table = "legacy_client_archive"


class LegacyVipArchive(LegacyArchiveRecord):
    """旧 ``vip`` 快照（会员主档；M5-4 §2.1/§2.3 PII 门禁版）。

    姓名/联系方式密文+盲索引；rank 为非敏感枚举维持明文；
    源主键（会员编号）是新旧会员映射锚点（legacy_vip_id）。
    """

    id: models.BigIntegerField = models.BigIntegerField(
        primary_key=True, verbose_name="源主键(会员编号)"
    )
    name_ciphertext: models.CharField = models.CharField(
        max_length=256,
        null=True,
        blank=True,
        verbose_name="姓名密文",
        help_text="Fernet(PII_KEY, 规范化姓名)",
    )
    name_hash: models.CharField = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        verbose_name="姓名盲索引",
        db_index=True,
    )
    rank_text: models.CharField = models.CharField(
        max_length=45,
        verbose_name="会员等级",
        help_text="普通会员/高级会员（非敏感枚举，明文快照）",
    )
    contact_ciphertext: models.CharField = models.CharField(
        max_length=256,
        null=True,
        blank=True,
        verbose_name="联系方式密文",
        help_text="与 encrypt_phone 同机制（标准化后加密）",
    )
    contact_hash: models.CharField = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        verbose_name="联系方式盲索引",
        db_index=True,
    )

    class Meta:
        verbose_name = "旧会员主档归档"
        verbose_name_plural = "旧会员主档归档"
        db_table = "legacy_vip_archive"


class LegacyStaffArchive(LegacyArchiveRecord):
    """旧 ``staff`` 快照（员工主档；ARCH-04 C8 归档落点）。

    姓名按 PII 门禁（V1.1 §3.2）落密文 + 盲索引；职务/薪酬/工龄/启用为非
    标识列，明文保留旧值——旧表全列入档，旧表退役后历史事实仍可逐行对位。
    源主键（员工id）是新旧员工档案映射的锚点（StaffProfile.legacy_staff）。
    """

    id: models.BigIntegerField = models.BigIntegerField(
        primary_key=True, verbose_name="源主键(员工id)"
    )
    name_ciphertext: models.CharField = models.CharField(
        max_length=256,
        null=True,
        blank=True,
        verbose_name="姓名密文",
        help_text="Fernet(PII_KEY, 规范化姓名)",
    )
    name_hash: models.CharField = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        verbose_name="姓名盲索引",
        help_text="HMAC-SHA256(PII_KEY, 规范化姓名)，判等核对用",
        db_index=True,
    )
    job_title_text: models.CharField = models.CharField(
        max_length=45, verbose_name="旧职务", help_text="总经理/大堂经理/厨师/服务员/保安"
    )
    salary_text: models.CharField = models.CharField(
        max_length=45, verbose_name="旧月薪(字符串)", help_text="非负数字，最多两位小数"
    )
    service_years_text: models.CharField = models.CharField(
        max_length=45, null=True, blank=True, verbose_name="旧工龄(字符串)"
    )
    enabled_text: models.CharField = models.CharField(
        max_length=8, verbose_name="旧启用标志", help_text="启用/停用"
    )

    class Meta:
        verbose_name = "旧员工主档归档"
        verbose_name_plural = "旧员工主档归档"
        db_table = "legacy_staff_archive"


class LegacyArchiveRun(models.Model):
    """归档批次元数据（checksum-v2 第 9 条：算法版本/行数/min-max 主键/时间/执行人）。

    一次归档 = 一张表一行；整表摘要落在这里，行摘要落在归档行 ``verified_checksum``。
    D4 恢复演练与 D3 收口按本表逐表比对，不重新猜算法。
    """

    objects = models.Manager.from_queryset(ImmutableArchiveQuerySet)()

    batch_uid: models.CharField = models.CharField(
        max_length=64, db_index=True, verbose_name="归档批次"
    )
    source_table: models.CharField = models.CharField(max_length=64, verbose_name="源表")
    archive_table: models.CharField = models.CharField(max_length=64, verbose_name="归档表")
    algorithm_version: models.CharField = models.CharField(max_length=32, verbose_name="算法版本")
    row_count: models.IntegerField = models.IntegerField(verbose_name="源表行数")
    min_pk: models.BigIntegerField = models.BigIntegerField(
        null=True, blank=True, verbose_name="最小主键"
    )
    max_pk: models.BigIntegerField = models.BigIntegerField(
        null=True, blank=True, verbose_name="最大主键"
    )
    table_digest: models.CharField = models.CharField(max_length=64, verbose_name="整表摘要")
    computed_at: models.DateTimeField = models.DateTimeField(verbose_name="计算时间")
    operator: models.CharField = models.CharField(max_length=120, verbose_name="执行人")
    created_at: models.DateTimeField = models.DateTimeField(
        auto_now_add=True, verbose_name="落库时间"
    )

    class Meta:
        verbose_name = "归档批次元数据"
        verbose_name_plural = "归档批次元数据"
        ordering = ("batch_uid", "source_table")
        constraints = [
            models.UniqueConstraint(
                fields=("batch_uid", "source_table"), name="uq_archive_run_per_table"
            ),
        ]

    def __str__(self):
        return f"{self.batch_uid}/{self.source_table} {self.row_count} 行"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("归档元数据只读：批次摘要登记后不可修改。")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("归档元数据只读：批次摘要不可删除。")


class LegacyArchiveRetentionPolicy(models.Model):
    """归档批次保留策略（ARCH-04 C14 方案 B+C / DOC-100 R-07，2026-12-20）。

    裁定要点（**不得放宽**）：
      * 只「落定保留期限与到期条件」，**不删表、不解 FK、不 RENAME**；
      * 与 ``LegacyArchiveRun`` 分开建表：批次元数据是只读事实（登记后
        不可改），而保留策略需能随法务口径调整。把期限塞进只读表会把
        「改期限」变成「改不可变事实」，既违宪也做不成。
      * 本模型**不提供任何删除/归档执行入口**：到期只表达「可进入销毁
        评审」，真实销毁须 L4 书面审批（R-12 / M5-4-P3 未获批）。

    到期语义刻意做成三态枚举而非布尔，避免「是否过期」被误读成
    「是否已删除」。
    """

    class Status(models.TextChoices):
        RETAIN = "RETAIN", "保留中"
        ELIGIBLE_FOR_REVIEW = "ELIGIBLE_FOR_REVIEW", "到期可进入销毁评审"
        LEGAL_HOLD = "LEGAL_HOLD", "法律冻结保留"

    class Basis(models.TextChoices):
        LAW = "LAW", "法律法规要求"
        CONTRACT = "CONTRACT", "合同义务"
        LEGITIMATE_INTEREST = "LEGITIMATE_INTEREST", "正当业务目的"
        FINANCIAL_FACT = "FINANCIAL_FACT", "财务事实最低留存"

    property: models.ForeignKey = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="legacy_archive_retention_policies",
        verbose_name="物业",
    )
    source_table: models.CharField = models.CharField(
        max_length=64,
        verbose_name="源表",
        help_text="与 LegacyArchiveRun.source_table 同口径，如 folio / finance_record",
    )
    retention_days: models.PositiveIntegerField = models.PositiveIntegerField(
        verbose_name="保留天数（自批次 computed_at 起算）"
    )
    retention_basis: models.CharField = models.CharField(
        max_length=24, choices=Basis.choices, verbose_name="保留依据"
    )
    basis_note: models.CharField = models.CharField(
        max_length=240, blank=True, verbose_name="依据说明（法条/条款号）"
    )
    expiry_condition: models.CharField = models.CharField(
        max_length=240,
        blank=True,
        verbose_name="到期条件说明",
        help_text="到期后须经单独审批才可销毁；本字段只描述口径，不触发任何动作",
    )
    enabled: models.BooleanField = models.BooleanField(default=True, verbose_name="启用")
    enabled_policy_key: models.CharField = models.CharField(
        max_length=128,
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="启用策略唯一键",
        help_text="property:source_table；仅 enabled=True 时有值，保证每物业每源表仅一条启用策略",
    )
    created_at: models.DateTimeField = models.DateTimeField(
        auto_now_add=True, verbose_name="创建时间"
    )
    updated_at: models.DateTimeField = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        verbose_name = "归档批次保留策略"
        verbose_name_plural = "归档批次保留策略"
        ordering = ("property_id", "source_table")

    def save(self, *args, **kwargs):
        # 与 guests.RetentionPolicy 同一范式：MySQL 8 不支持条件唯一约束，
        # 故用「可空唯一键 + save() 维护」保证每物业每源表仅一条启用策略。
        self.enabled_policy_key = (
            f"{self.property_id}:{self.source_table}" if self.enabled else None
        )
        super().save(*args, **kwargs)

    def retention_status(self, computed_at=None):
        """按批次落库时间与保留天数推算到期状态（纯计算，不落库、不触发动作）。"""
        from datetime import timedelta

        if computed_at is None:
            return self.Status.RETAIN
        expires_at = computed_at + timedelta(days=self.retention_days)
        if timezone.now() < expires_at:
            return self.Status.RETAIN
        return self.Status.ELIGIBLE_FOR_REVIEW

    def __str__(self):
        state = "启用" if self.enabled else "停用"
        return f"{self.source_table} 保留 {self.retention_days} 天（{state}）"


class ImmutableMapQuerySet(models.QuerySet):
    """订单-预订关系映射的批量路径守卫（迁移方案 §1.5.2 R5-04-B 模型层）。

    ``save()`` 守卫只能拦单实例修改；``filter(...).update(...)`` 这类批量路径
    不经过 save()，会静默改写"已确认的关系事实"，故批量入口一律拒绝。
    关系演进只能"追加新行 + supersedes 版本链"。
    """

    def update(self, **kwargs: Any) -> int:
        raise ValidationError(
            "关系映射只读：确认事实禁止 QuerySet.update；改映射须追加 supersedes 新行。"
        )

    def delete(self) -> tuple[int, dict[str, int]]:
        raise ValidationError("关系映射只读：确认事实禁止批量删除；改映射须追加 supersedes 新行。")

    def bulk_create(self, objs: Any, *args: Any, **kwargs: Any) -> list[Any]:
        raise ValidationError("关系映射只读：须逐条 confirm_pair() 确认并留痕。")

    def bulk_update(self, objs: Any, fields: Any, *args: Any, **kwargs: Any) -> int:
        raise ValidationError(
            "关系映射只读：确认事实禁止 bulk_update；改映射须追加 supersedes 新行。"
        )


class LegacyOrderReservationMap(models.Model):
    """旧订单 ↔ 新预订的人工确认关系（迁移方案 §1.5.2）。

    一行 = 一对（旧订单, 新预订）确认关系；关系基数（1:1 / 1:N / N:1 / N:M）
    由行数表达，不在行内放"多目标"字段。设计要点：

    * **创建即 CONFIRMED，此后永远不可变**：没有状态字段、没有状态流转，
      改映射只能追加新行并以 ``supersedes`` 指向被取代的旧行（旧行原样保留）；
    * **当前有效关系为派生口径**：未被任何行 ``supersedes`` 引用（``superseded_by IS NULL``）；
    * ``legacy_order`` 外键 ``db_constraint=False``：旧表物理退役时 DB 外键不阻断
      归档下线（旧模型物理删除后 ORM 关系仍在，设计 R4-05 的明确答案）；
    * 物业一致性（关系行 property == 新 Reservation.property）由确认时点
      应用层校验阻断——跨表一致性无法用 CheckConstraint 表达。
    """

    objects = models.Manager.from_queryset(ImmutableMapQuerySet)()

    class RelationType(models.TextChoices):
        ONE_TO_ONE = "ONE_TO_ONE", "一对一"
        SPLIT_SOURCE = "SPLIT_SOURCE", "拆分来源（一旧订单对多新预订）"
        MERGED_TARGET = "MERGED_TARGET", "并入目标（多旧订单对一新预订）"
        OTHER = "OTHER", "其他（须在匹配依据中说明）"

    # 外键 attname：运行时由 ForeignKey 提供，显式声明供类型检查识别。
    legacy_order_id: Any
    reservation_id: Any
    property_id: Any
    confirmed_by_id: Any
    supersedes_id: Any

    legacy_order: models.ForeignKey = models.ForeignKey(
        "hotelapp.Accommodation",
        on_delete=models.PROTECT,
        db_constraint=False,
        related_name="reservation_maps",
        verbose_name="旧订单",
        help_text="旧表物理退役时 DB 外键不阻断归档下线（db_constraint=False）",
    )
    reservation: models.ForeignKey = models.ForeignKey(
        "reservations.Reservation",
        on_delete=models.PROTECT,
        related_name="legacy_order_maps",
        verbose_name="新预订",
    )
    property: models.ForeignKey = models.ForeignKey(
        "core.Property",
        on_delete=models.PROTECT,
        related_name="legacy_order_maps",
        verbose_name="物业",
    )
    relation_type: models.CharField = models.CharField(
        max_length=16, choices=RelationType.choices, verbose_name="关系角色"
    )
    match_basis: models.CharField = models.CharField(
        max_length=240,
        verbose_name="匹配依据",
        help_text="客人/日期/房型等人工核对依据，确认时必填",
    )
    confirmed_by: models.ForeignKey = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="legacy_order_maps_confirmed",
        verbose_name="确认人",
    )
    confirmed_at: models.DateTimeField = models.DateTimeField(
        default=timezone.now, verbose_name="确认时间"
    )
    supersedes: models.OneToOneField = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="superseded_by",
        verbose_name="取代的关系行",
        help_text="OneToOne 唯一约束保证一行至多被取代一次（可空唯一 = 允许多行不取代任何行）",
    )
    position_key: models.CharField = models.CharField(
        max_length=80,
        editable=False,
        verbose_name="配对版本位置键",
        help_text="物化 'order:reservation:root|sup:<被取代行>'；唯一约束的防重载体"
        "（可空 supersedes 直接进约束会因 NULL 相异失去普通确认防重）",
    )
    created_at: models.DateTimeField = models.DateTimeField(
        auto_now_add=True, verbose_name="落库时间"
    )

    class Meta:
        verbose_name = "旧订单-新预订关系"
        verbose_name_plural = "旧订单-新预订关系"
        ordering = ("-created_at", "-id")
        # FIN-01（2026-11-16 负责人裁定）：并发防护口径 = 同一「配对版本位置」拒绝第二行；
        # 同配对回退（改映射后又改回原预订，经 supersedes 链回指）自然支持。
        # 实现采用本仓 MySQL 8 惯用模式（无 partial index，条件唯一以可空唯一键替代——
        # 三元组约束含可空 supersedes 时 NULL 相异会导致普通确认失去防重）：
        # position_key 物化 "order:reservation:root|sup:<被取代行>"，单列唯一。
        constraints = [
            models.UniqueConstraint(fields=("position_key",), name="uq_legacy_map_position_key"),
        ]
        indexes = [
            models.Index(fields=("property", "legacy_order"), name="ix_legacy_map_prop_order"),
        ]

    def __str__(self):
        return f"旧订单#{self.legacy_order_id} → 预订#{self.reservation_id}"

    def save(self, *args, **kwargs):
        # 确认事实创建后不可变（含状态字段在内的任何字段）。改映射走 supersedes 追加。
        if not self._state.adding:
            raise ValidationError(
                "关系映射只读：确认事实创建后不可修改；改映射须追加 supersedes 新行。"
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("关系映射只读：确认事实不可删除；改映射须追加 supersedes 新行。")


class DayUsePolicy(models.Model):
    """日租（day-use）价格政策（TASK-01，负责人裁定 2.3）。

    按 物业×房型×日期区间 配置日租价格、约定使用时段、宽限与超时费率。
    day-use 订单创建/入住时必须能解析到覆盖当日的活跃政策，否则拒绝
    （不得静默 0 元，也不得自动套用过夜房价）。价格金额、时段与超时
    阈值属于经营配置，不硬编码在代码中。
    """

    property: models.ForeignKey = models.ForeignKey(
        "core.Property",
        on_delete=models.CASCADE,
        related_name="day_use_policies",
        verbose_name="物业",
    )
    room_type: models.ForeignKey = models.ForeignKey(
        "inventory.RoomType",
        on_delete=models.CASCADE,
        related_name="day_use_policies",
        verbose_name="适用房型",
    )
    day_use_price: models.DecimalField = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="日租价格",
        help_text="单次日租总房费（非每晚价）",
    )
    start_time: models.TimeField = models.TimeField(verbose_name="使用开始时间")
    end_time: models.TimeField = models.TimeField(verbose_name="约定结束时间")
    grace_minutes: models.PositiveIntegerField = models.PositiveIntegerField(
        default=60,
        verbose_name="超时宽限（分钟）",
    )
    overtime_hourly_rate: models.DecimalField = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="超时费率（元/小时）",
        help_text="超出宽限期后按小时向上取整计费",
    )
    valid_from: models.DateField = models.DateField(verbose_name="生效日期")
    valid_to: models.DateField = models.DateField(verbose_name="失效日期")
    is_active: models.BooleanField = models.BooleanField(default=True, verbose_name="是否启用")
    created_at: models.DateTimeField = models.DateTimeField(
        auto_now_add=True, verbose_name="创建时间"
    )
    updated_at: models.DateTimeField = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        verbose_name = "日租价格政策"
        verbose_name_plural = "日租价格政策"
        ordering = ("-valid_from", "-id")
        constraints = [
            # 同一物业、同一房型、同一生效日只允许一条政策：解析规则是
            # "覆盖当日的启用政策中取 valid_from 最晚者"，若允许同起点重复
            # 就退化为不确定取值（哪条生效取决于主键顺序），价格不可复现。
            models.UniqueConstraint(
                fields=("property", "room_type", "valid_from"),
                name="uq_dayuse_property_type_from",
            ),
            models.CheckConstraint(
                check=models.Q(end_time__gt=models.F("start_time")),
                name="ck_dayuse_end_after_start",
            ),
            models.CheckConstraint(
                check=models.Q(valid_to__gte=models.F("valid_from")),
                name="ck_dayuse_valid_range",
            ),
            models.CheckConstraint(
                check=models.Q(day_use_price__gt=0),
                name="ck_dayuse_price_positive",
            ),
        ]
        indexes = [
            models.Index(
                fields=("property", "room_type", "is_active"),
                name="ix_dayuse_prop_type_active",
            ),
        ]

    def covers(self, day):
        return self.is_active and self.valid_from <= day <= self.valid_to

    def __str__(self):
        return f"day-use #{self.pk} {self.room_type_id} ¥{self.day_use_price}"
