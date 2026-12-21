"""审批历史导出（ARCH-11 项三 / DOC-100 R-10，2026-12-20）。

裁定边界（R-10 逐条落实，**不得放宽**）：

  * **5 维检索**：物业（隐式）之外按 action_code / status / entity_type /
    entity_id / 时间区间 检索；
  * **10000 行上限**：超限直接拒绝（``BUSINESS_CONFLICT``），不静默截断——
    截断会让导出方误以为拿到了全量；
  * **列白名单**：只导出下方 ``EXPORT_COLUMNS`` 内的列；
  * **禁止 ``payload_snapshot``**：申请参数属敏感面，任何导出都不得出现，
    包括其派生字段；
  * **每次导出写审计**：``approval.export``（签发）与
    ``approval.export_download``（按凭证重下）；
  * **``ExportCredential.Kind.APPROVAL``**，TTL 由
    ``core.services.EXPORT_CREDENTIAL_TTL_SECONDS``（15 分钟）统一控制；
  * 权限码 ``billing.approval_export`` **独立于** ``finance_access`` 与
    ``audit_view``——不得借后两者变相获得审批历史导出能力。

数据来源：``ApprovalRecord``（权威状态）。本模块**不**导出
``ApprovalEvent`` 的逐次链路——那是事件流，另有权限面；混在一个导出里
会让「审批历史导出」悄悄变成「全链路轨迹导出」，超出 R-10 授权范围。
"""

import csv
import io
import json

from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.billing.models import ApprovalRecord
from apps.core.api_contract import ApiError, api_view
from apps.core.models import AuditEvent, ExportCredential
from apps.core.services import EXPORT_CREDENTIAL_TTL_SECONDS, issue_export_credential
from apps.identity.authorization import AuthorizationService

# 列白名单（顺序即 CSV 列序）。**禁止**加入 payload_snapshot 或任何
# 携带申请参数的字段——见模块 docstring。
EXPORT_COLUMNS = (
    "id",
    "action_code",
    "status",
    "entity_type",
    "entity_id",
    "requested_by",
    "approved_by",
    "reason",
    "created_at",
    "approved_at",
    "expires_at",
)

# R-10：10000 行上限；超限拒绝而非截断。
MAX_EXPORT_ROWS = 10000

# 5 维检索字段（物业维度由权限上下文强制注入，不接受客户端覆盖）。
FILTER_FIELDS = ("action_code", "status", "entity_type", "entity_id", "date_from", "date_to")

# 这些列名即便被请求也不得出现（负向白名单，防止未来误加）。
FORBIDDEN_COLUMNS = frozenset({"payload_snapshot", "payload", "before", "after"})


class ApprovalExportError(ValueError):
    """导出请求被拒绝（超限、口径非法）。"""


def _require_export_permission(request, property_obj):
    """校验独立导出权限 + 用途说明；返回用途文本。"""
    reason = str(request.GET.get("reason", "") or "").strip()
    if not 8 <= len(reason) <= 240:
        raise ApiError("VALIDATION_ERROR", "审批历史导出必须填写 8 至 240 个字符的用途说明。")
    if not AuthorizationService.has_permission(
        request.user, property_obj, "billing.approval_export"
    ):
        raise ApiError("PERMISSION_DENIED", "缺少审批历史导出权限，不能导出。")
    return reason


def _filters(request):
    """收集 5 维检索条件（物业维度不在此，由调用方强制注入）。"""
    return {key: request.GET.get(key, "") for key in FILTER_FIELDS}


def _parse_day(raw, field):
    from datetime import date

    try:
        return date.fromisoformat(str(raw))
    except (TypeError, ValueError):
        raise ApiError("VALIDATION_ERROR", f"{field} 必须为 YYYY-MM-DD 格式。") from None


def _filtered_records(property_obj, request):
    """按 5 维条件取审批记录；超 10000 行直接拒绝（不截断）。"""
    filters = _filters(request)
    qs = ApprovalRecord.objects.filter(property=property_obj)
    if filters["action_code"]:
        qs = qs.filter(action_code=filters["action_code"])
    if filters["status"]:
        qs = qs.filter(status=filters["status"])
    if filters["entity_type"]:
        qs = qs.filter(entity_type=filters["entity_type"])
    if filters["entity_id"]:
        qs = qs.filter(entity_id=str(filters["entity_id"]))
    # 日期边界按**物业时区**换算成 aware datetime 再比较，不用 created_at__date。
    # 原因（与 report_center._property_tz_bounds 注释一致）：
    #   1) __date 查找依赖 MySQL 的 CONVERT_TZ + 时区表；时区表未加载时
    #      CONVERT_TZ 返回 NULL，比较结果恒假 → 过滤静默返回空（本测试在
    #      MySQL 下实锤过）；生产库未加载时区表并不罕见。
    #   2) 即便时区表在，__date 也按 UTC 切日，上海凌晨写入的数据会落到
    #      "昨天"，导致"今天"过滤漏数据。
    # 复用项目权威的 _property_tz_bounds，不另写一套时间换算。
    if filters["date_from"] or filters["date_to"]:
        from apps.api.report_center import _property_tz_bounds

        requested_from = (
            _parse_day(filters["date_from"], "date_from")
            if filters["date_from"]
            else _parse_day(filters["date_to"], "date_to")
        )
        requested_to = (
            _parse_day(filters["date_to"], "date_to")
            if filters["date_to"]
            else _parse_day(filters["date_from"], "date_from")
        )
        if requested_from > requested_to:
            raise ApiError("VALIDATION_ERROR", "date_from 不得晚于 date_to。")
        tz_start, tz_end = _property_tz_bounds(property_obj, requested_from, requested_to)
        qs = qs.filter(created_at__gte=tz_start, created_at__lte=tz_end)

    total = qs.count()
    if total > MAX_EXPORT_ROWS:
        # 明确拒绝而不是切到 10000 行：截断会让导出方误以为拿到了全量。
        raise ApprovalExportError(
            f"符合条件的审批记录 {total} 条，超过单次导出上限 {MAX_EXPORT_ROWS} 条；"
            "请缩小时间区间或增加检索条件。"
        )
    qs = qs.select_related("requested_by", "approved_by").order_by("-created_at", "-id")
    return list(qs), filters, total


def _row_for(record):
    """单条记录的导出视图（严格按列白名单取值，绝不整对象序列化）。"""
    return {
        "id": record.pk,
        "action_code": record.action_code,
        "status": record.status,
        "entity_type": record.entity_type,
        "entity_id": record.entity_id,
        "requested_by": getattr(record.requested_by, "username", "") or "",
        "approved_by": getattr(record.approved_by, "username", "") or "",
        "reason": record.reason,
        "created_at": record.created_at.isoformat() if record.created_at else "",
        "approved_at": record.approved_at.isoformat() if record.approved_at else "",
        "expires_at": record.expires_at.isoformat() if record.expires_at else "",
    }


def _write_csv(property_obj, rows):
    """生成 CSV；列顺序固定为白名单顺序。"""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(EXPORT_COLUMNS), extrasaction="ignore")
    writer.writeheader()
    for record in rows:
        writer.writerow(_row_for(record))
    return buffer.getvalue()


def _issue(request, property_obj, *, filters, rows, reason):
    """签发 APPROVAL 类导出凭证（TTL 由 core 统一为 15 分钟）。"""
    return issue_export_credential(
        property_obj=property_obj,
        kind=ExportCredential.Kind.APPROVAL,
        report_code="",
        params=filters,
        columns=list(EXPORT_COLUMNS),
        row_count=len(rows),
        reason=reason,
        created_by=request.user,
    )


@require_GET
@api_view
def approval_export(request):
    """GET /api/v1/approvals/export —— 导出审批历史 CSV（5 维检索）。"""
    from apps.api.approval import _require_membership

    property_obj = _require_membership(request)
    reason = _require_export_permission(request, property_obj)
    try:
        rows, filters, total = _filtered_records(property_obj, request)
    except ApprovalExportError as exc:
        raise ApiError("BUSINESS_CONFLICT", str(exc)) from None

    payload = _write_csv(property_obj, rows)
    credential = _issue(request, property_obj, filters=filters, rows=rows, reason=reason)
    AuditEvent.record(
        action="approval.export",
        entity_type="ApprovalExport",
        entity_id=json.dumps(filters, sort_keys=True, ensure_ascii=False)[:64],
        actor=request.user,
        property_obj=property_obj,
        after={
            "row_count": len(rows),
            "filters": filters,
            "columns": list(EXPORT_COLUMNS),
            "credential_id": credential.pk,
            "expires_at": credential.expires_at.isoformat(),
            "ttl_seconds": EXPORT_CREDENTIAL_TTL_SECONDS,
        },
        reason=reason,
        request=request,
    )
    response = HttpResponse(payload, content_type="text/csv; charset=utf-8-sig")
    response["Content-Disposition"] = (
        f'attachment; filename="approvals-{property_obj.code}-'
        f'{timezone.localtime().strftime("%Y%m%d%H%M")}.csv"'
    )
    response["X-Export-Credential"] = credential.token
    return response


@require_GET
@api_view
def approval_export_download(request, token):
    """GET /api/v1/approvals/export/{token} —— 按凭证重下同一口径导出。"""
    from apps.api.approval import _require_membership

    property_obj = _require_membership(request)
    if not AuthorizationService.has_permission(
        request.user, property_obj, "billing.approval_export"
    ):
        raise ApiError("PERMISSION_DENIED", "缺少审批历史导出权限，不能下载。")

    credential = ExportCredential.objects.filter(
        property=property_obj, token=token, kind=ExportCredential.Kind.APPROVAL
    ).first()
    if credential is None:
        raise ApiError("RESOURCE_NOT_FOUND", "导出凭证不存在或不属于当前物业。")
    if credential.expires_at <= timezone.now():
        raise ApiError("BUSINESS_CONFLICT", "导出凭证已过期，请重新导出。")

    # 用凭证登记的原始口径重建查询，避免「同一 token 拉不同范围」。
    stored = credential.params or {}
    shadow = _FiltersProxy(stored)
    try:
        rows, _, _ = _filtered_records(property_obj, shadow)
    except ApprovalExportError as exc:
        raise ApiError("BUSINESS_CONFLICT", str(exc)) from None

    payload = _write_csv(property_obj, rows)
    AuditEvent.record(
        action="approval.export_download",
        entity_type="ApprovalExport",
        entity_id=str(credential.pk),
        actor=request.user,
        property_obj=property_obj,
        after={"row_count": len(rows), "credential_id": credential.pk},
        reason=credential.reason,
        request=request,
    )
    response = HttpResponse(payload, content_type="text/csv; charset=utf-8-sig")
    response["Content-Disposition"] = (
        f'attachment; filename="approvals-{property_obj.code}-redownload.csv"'
    )
    return response


class _FiltersProxy:
    """把凭证里存的筛选口径伪装成 request，复用 ``_filtered_records``。

    只暴露 ``GET`` 字典接口，避免下载路径另写一套筛选逻辑而与签发口径分叉。
    """

    def __init__(self, params):
        self.GET = {k: str(v) for k, v in (params or {}).items()}
