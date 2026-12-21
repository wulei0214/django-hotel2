"""B-04 G-2/G-3 回归：证件清理执行器 + 冻结检查下沉（DOC-100 R-04，2026-12-20）。

两个缺口的本质：
  * **G-3**：此前只有批量清理路径会跳过 LegalHold 冻结对象；任何人直接
    调 ``anonymize_guest`` 都能绕过冻结抹掉数据。冻结是法律约束，不能
    只靠调用方自觉 —— 检查必须下沉到唯一写入口本身。
  * **G-2**：``GUEST_DOCUMENT`` 只有枚举、没有执行器，证件号密文与查重
    哈希在清理后仍残留在库里。

另有一个容易踩的约束：``GuestDocument`` 的
``UniqueConstraint(guest, doc_type, doc_no_hash)`` 意味着「把哈希都置空」
会在同客人两张同类型证件时撞唯一键。本模块专门验证占位值方案能扛住。
"""

from django.contrib.auth.models import User
from django.test import TestCase

# 测试专用密码：运行时随机生成，源码不落凭据字面量（密钥扫描门禁要求）。
from django.utils.crypto import get_random_string

from apps.core.models import Property
from apps.guests.models import Guest, GuestDocument, LegalHold
from apps.guests.retention import PURGED_DOC_HASH_PREFIX, anonymize_guest

_TEST_PW_USER = get_random_string(24)


class GuestFactoryMixin:
    def _user(self, username="retention_operator"):
        return User.objects.create_user(username=username, password=_TEST_PW_USER)

    def _guest(self, name="清理回归客", phone="13800008888"):
        return Guest.objects.create(
            property=Property.objects.get(code="DEFAULT"),
            full_name=name,
            phone=phone,
            phone_normalized=phone,
            phone_ciphertext="enc-placeholder",
            phone_hash="hash-placeholder",
        )

    def _document(self, guest, doc_type=GuestDocument.DocType.ID_CARD, doc_hash=None):
        return GuestDocument.objects.create(
            guest=guest,
            doc_type=doc_type,
            doc_no_ciphertext="enc-doc-no",
            doc_no_hash=doc_hash or f"hash-{guest.pk}-{doc_type}",
        )


class LegalHoldFreezeGuardTests(GuestFactoryMixin, TestCase):
    """G-3：冻结检查下沉到 anonymize_guest 本身。"""

    def test_anonymize_rejects_guests_under_active_hold(self):
        guest = self._guest()
        LegalHold.objects.create(
            property=guest.property,
            target_type="GUEST",
            target_id=str(guest.pk),
            hold_reason="案件冻结",
            hold_status=LegalHold.HoldStatus.ACTIVE,
            requested_by=self._user("hold_requester_a"),
        )
        with self.assertRaises(ValueError) as ctx:
            anonymize_guest(guest)
        self.assertIn("法律冻结", str(ctx.exception))
        guest.refresh_from_db()
        self.assertEqual(guest.full_name, "清理回归客", "冻结对象不得被匿名化")

    def test_anonymize_allows_guest_after_hold_released(self):
        guest = self._guest()
        hold = LegalHold.objects.create(
            property=guest.property,
            target_type="GUEST",
            target_id=str(guest.pk),
            hold_reason="案件冻结",
            hold_status=LegalHold.HoldStatus.ACTIVE,
            requested_by=self._user("hold_requester_b"),
        )
        from django.utils import timezone

        hold.hold_status = LegalHold.HoldStatus.RELEASED
        hold.released_at = timezone.now()
        hold.release_reason = "案件结案"
        hold.save(update_fields=["hold_status", "released_at", "release_reason"])

        self.assertTrue(anonymize_guest(guest))
        guest.refresh_from_db()
        self.assertNotEqual(guest.full_name, "清理回归客")

    def test_hold_of_other_guest_does_not_block(self):
        """冻结按对象隔离：他客冻结不得影响本客清理。"""
        held = self._guest(name="被冻结客", phone="13800001111")
        target = self._guest(name="可清理客", phone="13800002222")
        LegalHold.objects.create(
            property=held.property,
            target_type="GUEST",
            target_id=str(held.pk),
            hold_reason="仅冻结他客",
            hold_status=LegalHold.HoldStatus.ACTIVE,
            requested_by=self._user("hold_requester_c"),
        )
        self.assertTrue(anonymize_guest(target))


class GuestDocumentPurgeTests(GuestFactoryMixin, TestCase):
    """G-2：证件 PII 清理执行器。"""

    def test_documents_pii_is_purged(self):
        guest = self._guest()
        document = self._document(guest)
        anonymize_guest(guest)
        document.refresh_from_db()
        self.assertEqual(document.doc_no_ciphertext, "", "证件号密文必须抹除")
        self.assertTrue(
            document.doc_no_hash.startswith(PURGED_DOC_HASH_PREFIX),
            "查重哈希必须替换为占位值，原哈希不得残留",
        )

    def test_original_hash_can_no_longer_match(self):
        guest = self._guest()
        original_hash = "hash-original-secret"
        self._document(guest, doc_hash=original_hash)
        anonymize_guest(guest)
        self.assertFalse(
            GuestDocument.objects.filter(doc_no_hash=original_hash).exists(),
            "原哈希不得再被反查命中",
        )

    def test_two_same_type_documents_do_not_violate_unique_constraint(self):
        """唯一键是 (guest, doc_type, doc_no_hash)：两张同类型证件也必须能清理。"""
        guest = self._guest()
        first = self._document(guest, doc_hash="hash-a")
        second = self._document(guest, doc_hash="hash-b")
        anonymize_guest(guest)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.doc_no_ciphertext, "")
        self.assertEqual(second.doc_no_ciphertext, "")
        self.assertNotEqual(first.doc_no_hash, second.doc_no_hash, "占位值须按行唯一")

    def test_guest_without_documents_is_fine(self):
        guest = self._guest()
        self.assertTrue(anonymize_guest(guest))

    def test_audit_records_purged_document_count(self):
        guest = self._guest()
        self._document(guest)
        self._document(guest, doc_type=GuestDocument.DocType.PASSPORT)
        anonymize_guest(guest)
        from apps.core.models import AuditEvent

        event = (
            AuditEvent.objects.filter(action="privacy.guest_anonymized", entity_id=str(guest.pk))
            .order_by("-id")
            .first()
        )
        assert event is not None
        self.assertEqual(event.after_json["purged_documents"], 2)

    def test_anonymize_is_idempotent(self):
        guest = self._guest()
        self.assertTrue(anonymize_guest(guest))
        self.assertFalse(anonymize_guest(guest), "已匿名化对象再次调用应返回 False")
