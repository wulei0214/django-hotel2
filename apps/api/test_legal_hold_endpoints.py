"""法律冻结端点回归（DOC-100 R-04 / B-04 G-1，2026-12-20）。

背景：``request_legal_hold()`` 此前全仓无调用方、也无端点 —— Legal Hold
实际不可用。本模块验证接通后的三条端点：申请、审批生效、解除。

裁定边界（勿放宽）：
  * 申请≠审批（SoD），申请人自批必须被拒；
  * 冻结在审批通过前不生效；
  * 解除必须填原因并留审计；
  * 冻结期内保留名额清理应跳过该对象（与既有 retention 逻辑一致）。
"""

from apps.api.test_approval import ApprovalApiTestBase
from apps.billing.models import ApprovalRecord
from apps.core.models import AuditEvent
from apps.guests.models import Guest, LegalHold


class LegalHoldEndpointTests(ApprovalApiTestBase):
    """申请 / 审批生效 / 解除 三条端点的权限与语义。"""

    def _guest(self, name="冻结端点测试客", phone="13800007777"):
        return Guest.objects.create(
            property=self.property,
            full_name=name,
            phone=phone,
            phone_normalized=phone,
        )

    def _setup_roles(self):
        self._make_group_with_permission("lh-requesters", "privacy", "legal_hold")
        self._make_group_with_permission("lh-releasers", "privacy", "legal_hold_release")
        self._make_group_with_permission("lh-approvers", "guests", "retention_approve")
        requester = self._make_staff("lh_requester", group_name="lh-requesters")
        approver = self._make_staff("lh_approver", group_name="lh-approvers")
        releaser = self._make_staff("lh_releaser", group_name="lh-releasers")
        return requester, approver, releaser

    def test_request_creates_pending_approval_and_no_active_hold(self):
        """申请只产生待审批记录；冻结在审批前不生效。"""
        requester, _, _ = self._setup_roles()
        guest = self._guest()
        self.client.force_login(requester)
        response = self._post_json(
            "/api/v1/privacy/legal-holds",
            {"guest_id": guest.pk, "reason": "案件调查需保留数据"},
        )
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()["data"]
        self.assertEqual(data["status"], ApprovalRecord.Status.PENDING)
        self.assertEqual(data["guest_id"], guest.pk)
        self.assertFalse(
            LegalHold.objects.filter(target_type="GUEST", target_id=str(guest.pk)).exists(),
            "审批通过前不得产生生效中的冻结",
        )

    def test_request_requires_reason(self):
        requester, _, _ = self._setup_roles()
        guest = self._guest()
        self.client.force_login(requester)
        response = self._post_json("/api/v1/privacy/legal-holds", {"guest_id": guest.pk})
        self.assertEqual(response.status_code, 400, response.content)

    def test_request_requires_guest_in_same_property(self):
        requester, _, _ = self._setup_roles()
        self.client.force_login(requester)
        response = self._post_json(
            "/api/v1/privacy/legal-holds",
            {"guest_id": 999999, "reason": "跨物业探测"},
        )
        self.assertEqual(response.status_code, 404, response.content)

    def test_requester_cannot_approve_own_hold(self):
        """SoD：申请人不得自批。"""
        requester, _, _ = self._setup_roles()
        guest = self._guest()
        self.client.force_login(requester)
        created = self._post_json(
            "/api/v1/privacy/legal-holds",
            {"guest_id": guest.pk, "reason": "自批探测"},
        ).json()["data"]
        response = self._post_json(
            f"/api/v1/privacy/legal-holds/{created['approval_id']}/approve", {}
        )
        self.assertEqual(response.status_code, 403, response.content)

    def test_approve_activates_hold_and_writes_audit(self):
        """审批通过后冻结生效，并留下冻结创建审计。"""
        requester, approver, _ = self._setup_roles()
        guest = self._guest()
        self.client.force_login(requester)
        created = self._post_json(
            "/api/v1/privacy/legal-holds",
            {"guest_id": guest.pk, "reason": "正式冻结申请"},
        ).json()["data"]
        self.client.force_login(approver)
        response = self._post_json(
            f"/api/v1/privacy/legal-holds/{created['approval_id']}/approve", {}
        )
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()["data"]
        self.assertEqual(data["hold_status"], LegalHold.HoldStatus.ACTIVE)
        self.assertTrue(AuditEvent.objects.filter(action="privacy.legal_hold_created").exists())

    def test_release_requires_reason(self):
        requester, approver, releaser = self._setup_roles()
        guest = self._guest()
        self.client.force_login(requester)
        created = self._post_json(
            "/api/v1/privacy/legal-holds",
            {"guest_id": guest.pk, "reason": "待解除测试"},
        ).json()["data"]
        self.client.force_login(approver)
        hold_id = self._post_json(
            f"/api/v1/privacy/legal-holds/{created['approval_id']}/approve", {}
        ).json()["data"]["hold_id"]

        self.client.force_login(releaser)
        response = self._post_json(f"/api/v1/privacy/legal-holds/{hold_id}/release", {})
        self.assertEqual(response.status_code, 400, response.content)

    def test_release_marks_released_and_writes_audit(self):
        requester, approver, releaser = self._setup_roles()
        guest = self._guest()
        self.client.force_login(requester)
        created = self._post_json(
            "/api/v1/privacy/legal-holds",
            {"guest_id": guest.pk, "reason": "解除链测试"},
        ).json()["data"]
        self.client.force_login(approver)
        hold_id = self._post_json(
            f"/api/v1/privacy/legal-holds/{created['approval_id']}/approve", {}
        ).json()["data"]["hold_id"]

        self.client.force_login(releaser)
        response = self._post_json(
            f"/api/v1/privacy/legal-holds/{hold_id}/release",
            {"reason": "案件已结案"},
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["data"]["hold_status"], LegalHold.HoldStatus.RELEASED)
        self.assertTrue(AuditEvent.objects.filter(action="privacy.legal_hold_released").exists())

    def test_release_is_rejected_when_already_released(self):
        requester, approver, releaser = self._setup_roles()
        guest = self._guest()
        self.client.force_login(requester)
        created = self._post_json(
            "/api/v1/privacy/legal-holds",
            {"guest_id": guest.pk, "reason": "重复解除探测"},
        ).json()["data"]
        self.client.force_login(approver)
        hold_id = self._post_json(
            f"/api/v1/privacy/legal-holds/{created['approval_id']}/approve", {}
        ).json()["data"]["hold_id"]
        self.client.force_login(releaser)
        self._post_json(f"/api/v1/privacy/legal-holds/{hold_id}/release", {"reason": "第一次解除"})
        second = self._post_json(
            f"/api/v1/privacy/legal-holds/{hold_id}/release", {"reason": "第二次解除"}
        )
        self.assertEqual(second.status_code, 409, second.content)

    def test_anonymous_is_rejected(self):
        guest = self._guest()
        response = self._post_json(
            "/api/v1/privacy/legal-holds",
            {"guest_id": guest.pk, "reason": "匿名探测"},
        )
        self.assertEqual(response.status_code, 401, response.content)
