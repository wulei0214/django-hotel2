"""审计留存口径一致性回归（DOC-100 B-03 / R-03，2026-12-20）。

背景：``audit_center.RETENTION_NOTE`` 曾写「保留期限为待确认项，当前不设定
固定年限」，而 ``audit_governance.AUDIT_RETENTION_YEARS`` 已按负责人
2026-11-17 裁定为 **10 年**——两处对外文案与常量长期分叉。

本模块把「唯一权威口径」用断言锁定：

1. 年限常量只有一个真源（``audit_center.AUDIT_RETENTION_YEARS``）；
2. ``audit_governance`` 只是再导出同一对象，不是独立字面量；
3. 对外文案 ``RETENTION_NOTE`` 必须真实表达该年限，且不得再出现
   「不设定固定年限」这类失效表述；
4. 响应 meta 里下发的 note 与常量一致（防止有人就地拼字符串）。

本模块不改任何删除行为，纯口径锁定；复用 AuditCenterTestBase 的
DEFAULT 物业与审计查看岗位，不另建夹具。
"""

from apps.api import audit_governance
from apps.api.audit_center import AUDIT_RETENTION_YEARS, RETENTION_NOTE
from apps.api.test_audit_center import AuditCenterTestBase


class RetentionConstantTests(AuditCenterTestBase):
    """常量层一致性：真源唯一、再导出同一对象、文案不漏年限。"""

    def test_retention_years_is_ten(self):
        """R-02 §1.3：审计数据保留 10 年，与财务凭证口径一致。"""
        self.assertEqual(AUDIT_RETENTION_YEARS, 10)

    def test_governance_reexports_the_same_constant(self):
        """audit_governance 必须是再导出，而非另写一份字面量。"""
        self.assertIs(audit_governance.AUDIT_RETENTION_YEARS, AUDIT_RETENTION_YEARS)
        self.assertIs(audit_governance.RETENTION_NOTE, RETENTION_NOTE)

    def test_retention_note_actually_states_the_years(self):
        """文案必须真实表达年限，不能只写「见常量」。"""
        self.assertIn(str(AUDIT_RETENTION_YEARS), RETENTION_NOTE)
        self.assertIn("年", RETENTION_NOTE)

    def test_retention_note_no_longer_says_undetermined(self):
        """回归：失效表述不得复现（B-03 根因）。"""
        for stale in ("不设定固定年限", "待法务/业务负责人确认项", "待确认项"):
            self.assertNotIn(stale, RETENTION_NOTE, f"留存文案仍含失效表述：{stale}")

    def test_retention_note_keeps_append_only_and_destruction_terms(self):
        """改写不得丢原有约束语义：只追加 + 到期销毁须独立审批。"""
        self.assertIn("只追加", RETENTION_NOTE)
        self.assertIn("独立审批", RETENTION_NOTE)
        self.assertIn("audit_immutability.sql", RETENTION_NOTE)


class RetentionResponseMetaTests(AuditCenterTestBase):
    """行为层：对外响应 meta 下发的 retention_note 必须等于唯一常量。"""

    def test_list_meta_note_equals_module_constant(self):
        """审计列表端点 meta.retention_note 与 RETENTION_NOTE 完全一致。"""
        self._event()
        response = self.client.get("/api/v1/audit/events")
        self.assertEqual(response.status_code, 200)
        meta = response.json().get("meta") or {}
        self.assertEqual(meta.get("retention_note"), RETENTION_NOTE)

    def test_governance_endpoint_meta_note_equals_module_constant(self):
        """审计治理留存状态端点同样使用唯一常量（note 与年限都来自同一真源）。"""
        self._event()
        response = self.client.get("/api/v1/audit/retention/status")
        self.assertEqual(response.status_code, 200)
        data = response.json().get("data") or {}
        self.assertEqual(data.get("retention_note"), RETENTION_NOTE)
        self.assertEqual(data.get("retention_years"), AUDIT_RETENTION_YEARS)
