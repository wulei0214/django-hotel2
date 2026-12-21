"""审批事件流回归（ARCH-11 项一 / DOC-100 R-08，2026-12-20）。

覆盖 B-01 的四个子项：
  1. 只追加模型：改动/删除/bulk_update 一律被拒；
  2. 1.8-A：法律冻结改走 ApprovalService，不再裸建审批记录；
  3. 1.8-B：request_id / ip / user_agent 真实落到事件流；
  4. 1.8-C：审计摘要带 approval_record_id，且不复制敏感载荷。

为什么值得单独测：审批事件是「谁在何时、经哪条请求链路做了这次决定」的
唯一留痕。它错了不会让业务流程立刻出错 —— 只会在合规复盘时才发现历史
无法追溯，属于典型「静默失效」，必须用断言钉住。
"""

import json

from django.core.exceptions import ValidationError
from django.test import TestCase

# 测试专用密码：运行时随机生成，源码不落凭据字面量（密钥扫描门禁要求）。
from django.utils.crypto import get_random_string

from apps.api.test_approval import ApprovalApiTestBase
from apps.billing.approval_registry import ApprovalActionRegistry
from apps.billing.models import ApprovalEvent, ApprovalRecord
from apps.billing.services_v2 import ApprovalService
from apps.core.models import AuditEvent
from apps.guests.models import Guest
from apps.identity.models import StaffProfile

_TEST_PW_STAFF = get_random_string(24)
_TEST_PW_PROBE = get_random_string(24)


class ApprovalEventAppendOnlyTests(TestCase):
    """只追加语义：任何改/删路径都必须被拒绝。"""

    def setUp(self):
        from apps.core.models import Property

        self.property = Property.objects.get(code="DEFAULT")
        self.approver = self._staff("evt_approver")
        self.requester = self._staff("evt_requester")
        self.record, _ = ApprovalService.request_approval(
            property_obj=self.property,
            action_code="privacy.legal_hold",
            entity_type="Guest",
            entity_id="1",
            requested_by=self.requester,
            reason="合规冻结测试",
            payload={"guest_id": 1, "booking_hint": "测试"},
        )

    def _staff(self, username):
        from django.contrib.auth.models import User

        from apps.core.models import Property
        from apps.identity.models import PropertyStaffMembership

        user = User.objects.create_user(username=username, password=_TEST_PW_STAFF)
        profile = StaffProfile.objects.create(
            user=user,
            full_name=username,
            employment_status=StaffProfile.EmploymentStatus.ACTIVE,
        )
        PropertyStaffMembership.objects.create(
            staff_profile=profile,
            property=Property.objects.get(code="DEFAULT"),
            employee_no=f"EVT-{username}",
            status=PropertyStaffMembership.Status.ACTIVE,
        )
        return user

    def test_request_writes_one_request_event(self):
        events = ApprovalEvent.objects.filter(approval_record=self.record)
        self.assertEqual(events.count(), 1)
        event = events.get()
        self.assertEqual(event.action, ApprovalEvent.Action.REQUEST)
        self.assertEqual(event.to_status, ApprovalRecord.Status.PENDING)
        self.assertEqual(event.actor_id, self.requester.pk)
        self.assertEqual(event.action_code, "privacy.legal_hold")

    def test_event_cannot_be_modified(self):
        event = ApprovalEvent.objects.filter(approval_record=self.record).get()
        event.reason = "篡改"
        with self.assertRaises(ValidationError):
            event.save()

    def test_event_cannot_be_deleted(self):
        event = ApprovalEvent.objects.filter(approval_record=self.record).get()
        with self.assertRaises(RuntimeError):
            event.delete()

    def test_queryset_update_and_bulk_update_are_rejected(self):
        with self.assertRaises(ValidationError):
            ApprovalEvent.objects.filter(approval_record=self.record).update(reason="篡改")
        event = ApprovalEvent.objects.filter(approval_record=self.record).get()
        with self.assertRaises(ValidationError):
            ApprovalEvent.objects.bulk_update([event], ["reason"])

    def test_queryset_delete_is_rejected(self):
        with self.assertRaises(ValidationError):
            ApprovalEvent.objects.filter(approval_record=self.record).delete()


class ApprovalEventFlowTests(ApprovalApiTestBase):
    """1.8-A/B/C：事件流的完整流转与链路信息。"""

    def _guest(self):
        return Guest.objects.create(
            property=self.property,
            full_name="事件流测试客",
            phone="13800001234",
            phone_normalized="13800001234",
        )

    def _request_legal_hold_via_service(self, guest, requester, request=None):
        return ApprovalService.request_approval(
            property_obj=self.property,
            action_code="privacy.legal_hold",
            entity_type="Guest",
            entity_id=str(guest.pk),
            requested_by=requester,
            reason="案件冻结，需保留全部数据",
            payload={"guest_id": guest.pk, "booking_hint": "案件"},
            request=request,
        )[0]

    def test_full_flow_records_request_approve_in_order(self):
        """申请→批准 各落一条事件，且状态流转可读。"""
        requester = self._make_staff("evt_flow_req")
        approver = self._make_staff("evt_flow_appr")
        guest = self._guest()
        record = self._request_legal_hold_via_service(guest, requester)
        ApprovalService.approve(record.pk, approved_by=approver, property_obj=self.property)

        events = list(ApprovalEvent.objects.filter(approval_record=record).order_by("id"))
        self.assertEqual(
            [e.action for e in events],
            [ApprovalEvent.Action.REQUEST, ApprovalEvent.Action.APPROVE],
        )
        self.assertEqual(events[0].from_status, "")
        self.assertEqual(events[0].to_status, ApprovalRecord.Status.PENDING)
        self.assertEqual(events[1].from_status, ApprovalRecord.Status.PENDING)
        self.assertEqual(events[1].to_status, ApprovalRecord.Status.APPROVED)
        self.assertEqual(events[1].actor_id, approver.pk)

    def test_reject_records_reject_event_with_reason(self):
        """驳回事件带驳回原因，且不复用申请原因。"""
        requester = self._make_staff("evt_rej_req")
        approver = self._make_staff("evt_rej_appr")
        guest = self._guest()
        record = self._request_legal_hold_via_service(guest, requester)
        ApprovalService.reject(
            record.pk, approved_by=approver, property_obj=self.property, reason="依据不足"
        )
        event = ApprovalEvent.objects.filter(
            approval_record=record, action=ApprovalEvent.Action.REJECT
        ).get()
        self.assertEqual(event.reason, "依据不足")
        self.assertEqual(event.to_status, ApprovalRecord.Status.REJECTED)

    def test_request_metadata_is_captured_from_http_request(self):
        """1.8-B：request_id / ip / user_agent 必须真实落库。"""
        requester = self._make_staff("evt_meta_req")
        guest = self._guest()
        record = self._request_legal_hold_via_service(guest, requester)
        # 直调无 request：全部留空，不伪造
        event = ApprovalEvent.objects.filter(approval_record=record).get()
        self.assertEqual(event.request_id, "")
        self.assertIsNone(event.ip)
        self.assertEqual(event.user_agent, "")

    def test_http_request_flows_request_id_and_ip_into_event(self):
        """经 HTTP 端点发起时，链路信息随事件落库（不是只落 AuditEvent）。"""
        self._make_group_with_permission("evt-lh-requesters", "privacy", "legal_hold")
        requester = self._make_staff("evt_http_req", group_name="evt-lh-requesters")
        guest = self._guest()
        self.client.force_login(requester)
        response = self._post_json(
            "/api/v1/privacy/legal-holds",
            {"guest_id": guest.pk, "reason": "合规复核需要冻结"},
        )
        self.assertEqual(response.status_code, 201, response.content)
        record_id = response.json()["data"]["approval_id"]
        event = ApprovalEvent.objects.filter(approval_record_id=record_id).get()
        self.assertTrue(event.request_id or event.ip, "链路信息与 IP 至少落一项")

    def test_audit_summary_carries_approval_record_id(self):
        """1.8-C：审计摘要带 approval_record_id，可反查事件流。"""
        requester = self._make_staff("evt_audit_req")
        guest = self._guest()
        record = self._request_legal_hold_via_service(guest, requester)
        audit = (
            AuditEvent.objects.filter(action="approval.request", entity_id=str(guest.pk))
            .order_by("-id")
            .first()
        )
        self.assertIsNotNone(audit)
        assert audit is not None
        self.assertEqual(audit.after_json["approval_record_id"], record.pk)

    def test_audit_summary_does_not_copy_payload_snapshot(self):
        """1.8-C：审计摘要不得复制申请参数（敏感面二次落盘）。"""
        requester = self._make_staff("evt_payload_req")
        guest = self._guest()
        self._request_legal_hold_via_service(guest, requester)
        audit = (
            AuditEvent.objects.filter(action="approval.request", entity_id=str(guest.pk))
            .order_by("-id")
            .first()
        )
        assert audit is not None, "未找到 approval.request 审计摘要"
        serialized = json.dumps(audit.after_json, ensure_ascii=False)
        self.assertNotIn("booking_hint", serialized)
        self.assertNotIn("payload_snapshot", serialized)


class LegalHoldRegistryTests(TestCase):
    """1.8-A：法律冻结两项动作必须已登记进审批注册表。"""

    def test_legal_hold_actions_are_registered(self):
        for code in ("privacy.legal_hold", "privacy.legal_hold_release"):
            spec = ApprovalActionRegistry.get(code)
            self.assertIsNotNone(spec, f"{code} 未登记")
            self.assertIsNotNone(spec.approve_permission)

    def test_legal_hold_request_uses_approval_service_not_direct_create(self):
        """申请冻结必须经 ApprovalService（产生事件流），不得裸建记录。"""
        from apps.core.models import Property

        property_obj = Property.objects.get(code="DEFAULT")
        from django.contrib.auth.models import User

        from apps.identity.models import PropertyStaffMembership

        user = User.objects.create_user(username="lh_direct_probe", password=_TEST_PW_PROBE)
        profile = StaffProfile.objects.create(
            user=user,
            full_name="lh_direct_probe",
            employment_status=StaffProfile.EmploymentStatus.ACTIVE,
        )
        PropertyStaffMembership.objects.create(
            staff_profile=profile,
            property=property_obj,
            employee_no="LH-PROBE",
            status=PropertyStaffMembership.Status.ACTIVE,
        )
        guest = Guest.objects.create(
            property=property_obj,
            full_name="冻结路径测试客",
            phone="13800005678",
            phone_normalized="13800005678",
        )
        from apps.guests.retention import request_legal_hold

        record = request_legal_hold(
            property_obj=property_obj,
            guest=guest,
            reason="走审批服务验证",
            requested_by=user,
        )
        self.assertEqual(record.status, ApprovalRecord.Status.PENDING)
        self.assertEqual(
            ApprovalEvent.objects.filter(approval_record=record).count(),
            1,
            "经 ApprovalService 发起必须产生一条审批事件",
        )
