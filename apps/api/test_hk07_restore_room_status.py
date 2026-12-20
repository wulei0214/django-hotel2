"""MC11 HK-07 显式恢复房态入口回归（DOC-100 R-14 / B-07，2026-12-20）。

裁定语义（不得放宽）：
  * **取消不回滚**：取消工单只改工单状态，房态仍停用；
  * **恢复须显式**：只有本入口能把房态改回可用，且必须填原因、持权限、
    每次落审计；
  * **不得绕过验收**：维修中/待验收工单一律拒绝恢复；
  * **复用唯一写入口**：恢复走 ``change_maintenance_status``，库存
    out_of_service 同步与房态审计一并继承。
"""

from datetime import timedelta

from apps.core.models import AuditEvent
from apps.inventory.models import MaintenanceTicket as Ticket
from apps.inventory.models import Room
from apps.inventory.services import get_room_type_availability

from .test_housekeeping_workflow import MaintenanceTicketWorkflowTests as _Base


class RestoreRoomStatusTests(_Base):
    """继承维修链夹具（值班经理/店长/清洁员 + 物业 + 房型）。"""

    def _create_ticket(self, room_number="HK07-01", reason="空调漏水需停用维修"):
        room = self._make_room(room_number)
        response = self._post(
            "/api/v1/maintenance/tickets/create",
            {"room_id": room.pk, "reason": reason, "severity": "HIGH"},
            user=self.dm,
        )
        assert response.status_code == 201, response.content
        return room, response.json()["data"]["id"]

    def _restore(self, ticket_id, payload=None, user=None):
        return self._post(
            f"/api/v1/maintenance/tickets/{ticket_id}/restore-room",
            payload if payload is not None else {"reason": "维修取消，确认房间可正常出租"},
            user=user or self.dm,
        )

    # ---------- 核心语义：取消不回滚 ----------

    def test_cancel_does_not_rollback_room_status(self):
        """取消工单后房态仍停用——「取消不回滚」语义必须保留。"""
        room, ticket_id = self._create_ticket()
        self.assertEqual(
            self._post(
                f"/api/v1/maintenance/tickets/{ticket_id}/cancel",
                {"reason": "误报，未实际损坏"},
                user=self.dm,
            ).status_code,
            200,
        )
        room.refresh_from_db()
        self.assertEqual(room.maintenance_status, Room.MaintenanceStatus.OUT_OF_ORDER)

    # ---------- 正常路径 ----------

    def test_cancelled_ticket_can_explicitly_restore_room(self):
        """已取消工单可显式恢复，房态回 NORMAL 且 changed=true。"""
        room, ticket_id = self._create_ticket()
        self._post(
            f"/api/v1/maintenance/tickets/{ticket_id}/cancel",
            {"reason": "误报，未实际损坏"},
            user=self.dm,
        )
        response = self._restore(ticket_id)
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()["data"]
        self.assertTrue(data["changed"])
        self.assertEqual(data["room"]["maintenance_status"], Room.MaintenanceStatus.NORMAL)
        room.refresh_from_db()
        self.assertEqual(room.maintenance_status, Room.MaintenanceStatus.NORMAL)

    def test_restore_writes_dedicated_audit_event(self):
        """每次实际恢复落 maintenance.room_status_restored 审计。"""
        room, ticket_id = self._create_ticket()
        self._post(
            f"/api/v1/maintenance/tickets/{ticket_id}/cancel",
            {"reason": "误报，未实际损坏"},
            user=self.dm,
        )
        before = AuditEvent.objects.filter(action="maintenance.room_status_restored").count()
        self._restore(ticket_id)
        after = AuditEvent.objects.filter(action="maintenance.room_status_restored").count()
        self.assertEqual(after, before + 1)
        event = (
            AuditEvent.objects.filter(action="maintenance.room_status_restored")
            .order_by("-id")
            .first()
        )
        assert event is not None, "恢复房态未落审计事件"
        self.assertEqual(event.entity_type, "MaintenanceTicket")
        self.assertEqual(event.entity_id, str(ticket_id))

    def test_restore_syncs_inventory_availability_back(self):
        """恢复必须把可售库存同步回来（复用唯一写入口的直接结果）。"""
        room, ticket_id = self._create_ticket()
        stopped = get_room_type_availability(
            self.property, self.room_type, self.today, self.today + timedelta(days=1), rooms=1
        )["available_count"]
        self._post(
            f"/api/v1/maintenance/tickets/{ticket_id}/cancel",
            {"reason": "误报，未实际损坏"},
            user=self.dm,
        )
        self._restore(ticket_id)
        restored = get_room_type_availability(
            self.property, self.room_type, self.today, self.today + timedelta(days=1), rooms=1
        )["available_count"]
        self.assertGreater(restored, stopped)

    # ---------- 不得绕过验收 ----------

    def test_repair_in_progress_ticket_cannot_restore(self):
        """维修中工单拒绝恢复，防止绕过验收直接放房。"""
        room, ticket_id = self._create_ticket("HK07-02")
        from apps.identity.models import StaffProfile

        self._post(
            f"/api/v1/maintenance/tickets/{ticket_id}/assign",
            {"assigned_to": StaffProfile.objects.get(user=self.dm).pk},
            user=self.dm,
        )
        self._post(f"/api/v1/maintenance/tickets/{ticket_id}/start", user=self.dm)
        response = self._restore(ticket_id)
        self.assertEqual(response.status_code, 409, response.content)
        room.refresh_from_db()
        self.assertEqual(room.maintenance_status, Room.MaintenanceStatus.OUT_OF_ORDER)

    def test_pending_verify_ticket_cannot_restore(self):
        """待验收工单同样拒绝恢复。"""
        room, ticket_id = self._create_ticket("HK07-03")
        from apps.identity.models import StaffProfile

        self._post(
            f"/api/v1/maintenance/tickets/{ticket_id}/assign",
            {"assigned_to": StaffProfile.objects.get(user=self.dm).pk},
            user=self.dm,
        )
        self._post(f"/api/v1/maintenance/tickets/{ticket_id}/start", user=self.dm)
        self._post(
            f"/api/v1/maintenance/tickets/{ticket_id}/resolve",
            {"notes": "已更换排水管"},
            user=self.dm,
        )
        ticket = Ticket.objects.get(pk=ticket_id)
        self.assertEqual(ticket.status, Ticket.TicketStatus.PENDING_VERIFY)
        response = self._restore(ticket_id)
        self.assertEqual(response.status_code, 409, response.content)
        room.refresh_from_db()
        self.assertEqual(room.maintenance_status, Room.MaintenanceStatus.OUT_OF_ORDER)

    # ---------- 输入校验与权限 ----------

    def test_reason_is_required(self):
        """原因必填：空原因 409。"""
        room, ticket_id = self._create_ticket("HK07-04")
        self._post(
            f"/api/v1/maintenance/tickets/{ticket_id}/cancel",
            {"reason": "误报"},
            user=self.dm,
        )
        response = self._restore(ticket_id, payload={"reason": "   "})
        self.assertEqual(response.status_code, 409, response.content)
        room.refresh_from_db()
        self.assertEqual(room.maintenance_status, Room.MaintenanceStatus.OUT_OF_ORDER)

    def test_cleaner_without_permission_is_rejected(self):
        """客房服务员无维修管理权限，403。"""
        room, ticket_id = self._create_ticket("HK07-05")
        self._post(
            f"/api/v1/maintenance/tickets/{ticket_id}/cancel",
            {"reason": "误报"},
            user=self.dm,
        )
        response = self._restore(ticket_id, user=self.hk)
        self.assertEqual(response.status_code, 403, response.content)
        room.refresh_from_db()
        self.assertEqual(room.maintenance_status, Room.MaintenanceStatus.OUT_OF_ORDER)

    # ---------- 幂等 ----------

    def test_restore_is_idempotent_when_room_already_normal(self):
        """房间本已可用时 changed=false，且不重复写审计。"""
        room, ticket_id = self._create_ticket("HK07-06")
        self._post(
            f"/api/v1/maintenance/tickets/{ticket_id}/cancel",
            {"reason": "误报"},
            user=self.dm,
        )
        first = self._restore(ticket_id)
        self.assertEqual(first.status_code, 200, first.content)
        audit_after_first = AuditEvent.objects.filter(
            action="maintenance.room_status_restored"
        ).count()

        second = self._restore(ticket_id, payload={"reason": "重复提交验证幂等"})
        self.assertEqual(second.status_code, 200, second.content)
        self.assertFalse(second.json()["data"]["changed"])
        self.assertEqual(
            AuditEvent.objects.filter(action="maintenance.room_status_restored").count(),
            audit_after_first,
        )


class RestoreRoomStatusServiceTests(_Base):
    """服务层直调：返回三元组 (room, changed, ticket)，且不改取消语义。"""

    def test_service_returns_triple_and_keeps_ticket_cancelled(self):
        from apps.inventory import services_housekeeping_tasks as svc

        room = self._make_room("HK07-S1")
        response = self._post(
            "/api/v1/maintenance/tickets/create",
            {"room_id": room.pk, "reason": "服务层直调用例", "severity": "LOW"},
            user=self.dm,
        )
        ticket_id = response.json()["data"]["id"]
        svc.cancel_maintenance_ticket(
            property_obj=self.property, ticket_id=ticket_id, actor=self.dm, reason="误报"
        )
        restored_room, changed, ticket = svc.restore_room_maintenance_status(
            property_obj=self.property,
            ticket_id=ticket_id,
            actor=self.dm,
            reason="确认可出租",
        )
        self.assertTrue(changed)
        self.assertEqual(restored_room.pk, room.pk)
        self.assertEqual(restored_room.maintenance_status, Room.MaintenanceStatus.NORMAL)
        # 恢复房态不改工单状态：工单仍是 CANCELLED（两个事实相互独立）。
        self.assertEqual(ticket.status, Ticket.TicketStatus.CANCELLED)
