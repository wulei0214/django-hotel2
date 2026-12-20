"""审批历史导出回归（ARCH-11 项三 / DOC-100 R-10，2026-12-20）。

逐条验证裁定六项要求：
  1. 5 维检索（action_code / status / entity_type / entity_id / 日期区间）；
  2. 10000 行上限 —— **超限拒绝而非截断**；
  3. 列白名单，**禁止 payload_snapshot**；
  4. 每次导出写审计；
  5. ExportCredential.Kind.APPROVAL，TTL 15 分钟；
  6. 权限 billing.approval_export 独立于 finance_access / audit_view。

为什么锁「超限拒绝」：若实现成截断，导出方会以为拿到了全量数据，
用于合规举证时属于静默错误——比直接报错危害大得多。
"""

import csv
import io

from django.utils import timezone

from apps.api.approval_export import EXPORT_COLUMNS, MAX_EXPORT_ROWS
from apps.api.test_approval import ApprovalApiTestBase
from apps.billing.models import ApprovalRecord
from apps.core.models import AuditEvent, ExportCredential


class ApprovalExportBase(ApprovalApiTestBase):
    """带 billing.approval_export 权限的员工 + 若干审批记录夹具。"""

    URL = "/api/v1/approvals/export"

    def setUp(self):
        super().setUp()
        self._make_group_with_permission("approval-exporters", "billing", "approval_export")
        self.exporter = self._make_staff("apr_exporter", group_name="approval-exporters")

    def _make_record(self, action_code="privacy.legal_hold", status=None, entity_id="1"):
        """造一条审批记录；非 PENDING 状态须经服务层流转（模型层禁止直建终态）。"""
        record = ApprovalRecord.objects.create(
            property=self.property,
            action_code=action_code,
            entity_type="Guest",
            entity_id=str(entity_id),
            requested_by=self.exporter,
            reason=f"导出夹具 {action_code}",
            payload_snapshot={"guest_id": entity_id, "secret_hint": "不得导出"},
            idempotency_key=f"apr-{action_code}-{entity_id}-{timezone.now().timestamp()}",
        )
        if status and status != ApprovalRecord.Status.PENDING:
            # 走服务层改状态：ApprovalRecord 只允许 PENDING → 终态 的一次流转，
            # 且申请人不得自批，故这里用另一名审批人。
            from apps.billing.services_v2 import ApprovalService

            approver = self._make_staff(f"apr_approver_{entity_id}")
            if status == ApprovalRecord.Status.REJECTED:
                ApprovalService.reject(
                    record.pk,
                    approved_by=approver,
                    property_obj=self.property,
                    reason="夹具驳回",
                )
            elif status == ApprovalRecord.Status.APPROVED:
                ApprovalService.approve(record.pk, approved_by=approver, property_obj=self.property)
            record.refresh_from_db()
        return record

    def _export(self, **params):
        params.setdefault("reason", "季度合规复盘取证")
        self.client.force_login(self.exporter)
        return self.client.get(self.URL, params)

    def _parse_csv(self, response):
        text = response.content.decode("utf-8-sig")
        return list(csv.DictReader(io.StringIO(text)))


class ApprovalExportPermissionTests(ApprovalExportBase):
    """需求 6：权限独立，不得借 finance_access / audit_view 变相获得。"""

    def test_requires_approval_export_permission(self):
        other = self._make_staff("apr_no_perm")
        self.client.force_login(other)
        response = self.client.get(self.URL, {"reason": "季度合规复盘取证"})
        self.assertEqual(response.status_code, 403, response.content)

    def test_finance_access_alone_does_not_grant_export(self):
        """持 finance_access 但无 approval_export，仍须 403。"""
        self._make_group_with_permission("fin-only", "hotelapp", "finance_access")
        finance_user = self._make_staff("apr_fin_only", group_name="fin-only")
        self.client.force_login(finance_user)
        response = self.client.get(self.URL, {"reason": "季度合规复盘取证"})
        self.assertEqual(response.status_code, 403, response.content)

    def test_reason_is_required(self):
        self.client.force_login(self.exporter)
        short = self.client.get(self.URL, {"reason": "短"})
        self.assertEqual(short.status_code, 400, short.content)
        missing = self.client.get(self.URL)
        self.assertEqual(missing.status_code, 400, missing.content)


class ApprovalExportContentTests(ApprovalExportBase):
    """需求 1/3：5 维检索与列白名单。"""

    def test_csv_columns_are_exactly_the_whitelist(self):
        self._make_record()
        response = self._export()
        self.assertEqual(response.status_code, 200, response.content)
        rows = self._parse_csv(response)
        self.assertTrue(rows, "应至少导出一条记录")
        self.assertEqual(tuple(rows[0].keys()), EXPORT_COLUMNS)

    def test_payload_snapshot_never_appears_in_output(self):
        """需求 3：禁 payload_snapshot —— 列名与内容都不得出现。"""
        self._make_record(entity_id="777")
        response = self._export()
        text = response.content.decode("utf-8-sig")
        self.assertNotIn("payload_snapshot", text)
        self.assertNotIn("secret_hint", text)
        self.assertNotIn("不得导出", text)

    def test_filter_by_action_code(self):
        self._make_record(action_code="privacy.legal_hold", entity_id="11")
        self._make_record(action_code="billing.refund", entity_id="12")
        response = self._export(action_code="billing.refund")
        rows = self._parse_csv(response)
        self.assertTrue(rows)
        self.assertTrue(all(r["action_code"] == "billing.refund" for r in rows))

    def test_filter_by_status(self):
        self._make_record(status=ApprovalRecord.Status.PENDING, entity_id="21")
        self._make_record(status=ApprovalRecord.Status.REJECTED, entity_id="22")
        rows = self._parse_csv(self._export(status="REJECTED"))
        self.assertTrue(all(r["status"] == "REJECTED" for r in rows))

    def test_filter_by_entity_type_and_id(self):
        self._make_record(entity_id="31")
        self._make_record(entity_id="32")
        rows = self._parse_csv(self._export(entity_type="Guest", entity_id="31"))
        self.assertEqual([r["entity_id"] for r in rows], ["31"])

    def test_filter_by_date_range(self):
        self._make_record(entity_id="41")
        today = timezone.localdate().isoformat()
        rows = self._parse_csv(self._export(date_from=today, date_to=today))
        self.assertTrue(rows)
        far_past = self._parse_csv(self._export(date_from="2000-01-01", date_to="2000-01-02"))
        self.assertEqual(far_past, [])


class ApprovalExportLimitTests(ApprovalExportBase):
    """需求 2：10000 行上限 —— 超限必须拒绝，不得截断。"""

    def test_over_limit_is_rejected_not_truncated(self):
        """用 count 打桩模拟超限，避免真的插 10001 行拖慢测试。"""
        from unittest.mock import patch

        from django.db.models import QuerySet

        with patch.object(QuerySet, "count", lambda self: MAX_EXPORT_ROWS + 1):
            response = self._export()
        self.assertEqual(response.status_code, 409, response.content)
        body = response.json()
        self.assertEqual(body["error"]["code"], "BUSINESS_CONFLICT")
        self.assertIn(str(MAX_EXPORT_ROWS), body["error"]["message"])

    def test_limit_constant_matches_ruling(self):
        self.assertEqual(MAX_EXPORT_ROWS, 10000)


class ApprovalExportCredentialTests(ApprovalExportBase):
    """需求 4/5：审计 + APPROVAL 类凭证 + 15 分钟 TTL。"""

    def test_export_issues_approval_kind_credential_with_15min_ttl(self):
        self._make_record()
        response = self._export()
        self.assertEqual(response.status_code, 200)
        token = response["X-Export-Credential"]
        credential = ExportCredential.objects.get(token=token)
        self.assertEqual(credential.kind, ExportCredential.Kind.APPROVAL)
        remaining = (credential.expires_at - timezone.now()).total_seconds()
        self.assertGreater(remaining, 13 * 60)
        self.assertLessEqual(remaining, 15 * 60 + 5)

    def test_export_writes_audit_event(self):
        self._make_record()
        before = AuditEvent.objects.filter(action="approval.export").count()
        self._export()
        after = AuditEvent.objects.filter(action="approval.export").count()
        self.assertEqual(after, before + 1)

    def test_redownload_returns_same_scope_and_writes_audit(self):
        self._make_record(action_code="billing.refund", entity_id="51")
        first = self._export(action_code="billing.refund")
        token = first["X-Export-Credential"]
        before = AuditEvent.objects.filter(action="approval.export_download").count()
        second = self.client.get(f"/api/v1/approvals/export/{token}")
        self.assertEqual(second.status_code, 200, second.content)
        self.assertGreaterEqual(
            AuditEvent.objects.filter(action="approval.export_download").count(), before + 1
        )
        self.assertEqual(self._parse_csv(first), self._parse_csv(second))

    def test_expired_credential_is_rejected(self):
        from datetime import timedelta

        self._make_record()
        token = self._export()["X-Export-Credential"]
        ExportCredential.objects.filter(token=token).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        response = self.client.get(f"/api/v1/approvals/export/{token}")
        self.assertEqual(response.status_code, 409, response.content)

    def test_unknown_token_returns_404(self):
        self.client.force_login(self.exporter)
        response = self.client.get("/api/v1/approvals/export/nonexistent-token")
        self.assertEqual(response.status_code, 404, response.content)
