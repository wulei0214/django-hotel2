"""批次 5 回归：会话过期显式化（C-14）与归档保留策略（B-11）。

C-14（DOC-100 R-04 W-10/W-11）：会话过期此前完全依赖 Django 框架默认
（2 周）。酒店前台多为共享终端，两周窗口过长——同一台机器上的下一位
使用者可能继承上一位的已认证会话。裁定要求显式设定且落在 8~24 小时。

B-11（ARCH-04 C14 方案 B+C / R-07）：归档需落定保留期限与到期条件，
但**不删表、不解 FK、不 RENAME**；真实销毁须 L4 书面审批（未获批）。

关键设计断言：保留策略**与只读批次表分表**。若把期限塞进
``LegacyArchiveRun``（登记后不可改），「调整保留期限」就变成「修改不可
变事实」——这条测试把该边界钉住。
"""

from datetime import timedelta

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from apps.billing.models import LegacyArchiveRetentionPolicy, LegacyArchiveRun
from apps.core.models import Property


class SessionCookieAgeTests(SimpleTestCase):
    """C-14：会话过期显式设定且落在裁定区间内。"""

    def test_session_cookie_age_is_explicitly_set(self):
        from django.conf import settings

        # 显式设定，而非依赖框架默认（默认 1209600 = 2 周）
        self.assertNotEqual(settings.SESSION_COOKIE_AGE, 1209600, "不得沿用 Django 默认的两周窗口")

    def test_session_cookie_age_within_ruling_range(self):
        """裁定区间 8~24 小时；越界即视为配置错误。"""
        from django.conf import settings

        self.assertGreaterEqual(settings.SESSION_COOKIE_AGE, 8 * 60 * 60)
        self.assertLessEqual(settings.SESSION_COOKIE_AGE, 24 * 60 * 60)

    def test_resolver_falls_back_to_default_on_invalid_input(self):
        """非法值必须回落默认，不能把窗口拉成永不过期或 0。"""
        import os

        from hotel.settings import (  # noqa: F401  (读取模块内解析函数)
            _SESSION_COOKIE_AGE_DEFAULT,
            _resolve_session_cookie_age,
        )

        original = os.environ.get("DJANGO_SESSION_COOKIE_AGE")
        try:
            for bad in ("abc", "-1", "0", "99999999", " "):
                os.environ["DJANGO_SESSION_COOKIE_AGE"] = bad
                self.assertEqual(
                    _resolve_session_cookie_age(),
                    _SESSION_COOKIE_AGE_DEFAULT,
                    f"非法值 {bad!r} 未回落默认",
                )
            os.environ["DJANGO_SESSION_COOKIE_AGE"] = "36000"
            self.assertEqual(_resolve_session_cookie_age(), 36000)
        finally:
            if original is None:
                os.environ.pop("DJANGO_SESSION_COOKIE_AGE", None)
            else:
                os.environ["DJANGO_SESSION_COOKIE_AGE"] = original


class ArchiveRetentionPolicyTests(TestCase):
    """B-11：归档保留策略落定，但不提供任何删除/归档执行入口。"""

    def setUp(self):
        self.property = Property.objects.get(code="DEFAULT")

    def _policy(self, source_table="folio", enabled=True, days=3650):
        return LegacyArchiveRetentionPolicy.objects.create(
            property=self.property,
            source_table=source_table,
            retention_days=days,
            retention_basis=LegacyArchiveRetentionPolicy.Basis.FINANCIAL_FACT,
            basis_note="财务凭证最低留存口径",
            expiry_condition="到期后须经 L4 书面审批方可销毁",
            enabled=enabled,
        )

    def test_policy_records_retention_and_expiry_condition(self):
        policy = self._policy()
        self.assertEqual(policy.retention_days, 3650)
        self.assertTrue(policy.expiry_condition)
        self.assertEqual(policy.retention_basis, "FINANCIAL_FACT")

    def test_enabled_policy_key_is_unique_per_property_and_table(self):
        first = self._policy(source_table="folio")
        self.assertEqual(first.enabled_policy_key, f"{self.property.pk}:folio")

    def test_disabled_policy_releases_the_unique_key(self):
        """停用后唯一键清空，允许同表另建一条启用策略（MySQL 无条件唯一约束的范式）。"""
        first = self._policy(source_table="finance_record")
        first.enabled = False
        first.save()
        self.assertIsNone(first.enabled_policy_key)
        second = self._policy(source_table="finance_record")
        self.assertEqual(second.enabled_policy_key, f"{self.property.pk}:finance_record")

    def test_retention_status_is_in_review_after_expiry(self):
        policy = self._policy(days=30)
        fresh = timezone.now() - timedelta(days=10)
        expired = timezone.now() - timedelta(days=60)
        self.assertEqual(policy.retention_status(fresh), LegacyArchiveRetentionPolicy.Status.RETAIN)
        self.assertEqual(
            policy.retention_status(expired),
            LegacyArchiveRetentionPolicy.Status.ELIGIBLE_FOR_REVIEW,
        )

    def test_expiry_is_not_deletion(self):
        """到期只表达「可进入评审」，模型上不得存在任何删除执行入口。"""
        policy = self._policy(days=1)
        expired_at = timezone.now() - timedelta(days=30)
        self.assertEqual(
            policy.retention_status(expired_at),
            LegacyArchiveRetentionPolicy.Status.ELIGIBLE_FOR_REVIEW,
        )
        # 到期状态只是枚举值，不存在 purge/delete/destroy 之类的方法
        for forbidden in ("purge", "destroy", "delete_archive", "execute_deletion"):
            self.assertFalse(hasattr(policy, forbidden), f"保留策略不得提供 {forbidden} 入口")

    def test_archive_run_metadata_stays_immutable(self):
        """C14 方案 B+C 边界：批次元数据仍只读，保留策略不得寄生其上。"""
        self.assertTrue(
            hasattr(LegacyArchiveRetentionPolicy, "retention_days"),
            "保留期限应落在策略表",
        )
        self.assertFalse(
            hasattr(LegacyArchiveRun, "retention_days"),
            "保留期限不得写进只读批次表——否则改期限等于改不可变事实",
        )
