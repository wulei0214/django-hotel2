"""归档通道 staff 永久禁入守卫（DOC-100 B-05 / R-11 Q-03 D8 / R-07 C12）。

背景：旧 ``staff`` 表含**明文薪酬/工龄**列。若它被加入
``legacy_archive_query.TABLE_KEYS``，任何持 ``hotelapp.finance_access`` 的
账号即可绕过薪酬权限读到明文薪酬——这是负责人 2026-11-28 明确裁定禁止的
越权读面（Q-03 D1 = ①不授权；C12 = 薪酬/工龄不迁移）。

本模块把「staff 永不进归档查询通道」锁成可执行的断言，防止未来有人
为了「临时查一下」把 staff 加进表键映射：

1. 静态：``TABLE_KEYS`` 的键与值都不得指向 staff；
2. 静态：``FORBIDDEN_TABLE_NAMES`` 覆盖 staff 的常见写法；
3. 运行期：``resolve_spec`` 即便被喂 staff 键/值也拒绝；
4. 语义：``TABLE_KEYS`` 目前只有四个已批准源表，新增键必须同时更新本测试
   （刻意做成「加键要过门槛」，而不是自动放行）。

纯静态/纯函数断言，不触碰数据库，故用 SimpleTestCase。
"""

from django.test import SimpleTestCase

from apps.billing.legacy_archive_query import (
    FORBIDDEN_TABLE_NAMES,
    TABLE_KEYS,
    LegacyArchiveQueryError,
    resolve_spec,
)

# 负责人已批准的归档查询源表集合（新增须另行裁定后同步本常量）。
APPROVED_SOURCE_TABLES = frozenset({"folio", "finance_record", "night_audit", "accommodation"})

STAFF_LIKE_NAMES = ("staff", "hotelapp_staff", "Staff", "STAFF", "hotelapp.Staff")


class TableKeysStaticGuardTests(SimpleTestCase):
    """静态层：表键与源表名都不得指向 staff。"""

    def test_table_keys_is_exactly_the_approved_set(self):
        """TABLE_KEYS 的源表集合必须等于已批准集合，不多不少。"""
        self.assertEqual(set(TABLE_KEYS.values()), APPROVED_SOURCE_TABLES)

    def test_no_table_key_value_points_to_staff(self):
        """源表名不得为 staff 的任何写法。"""
        for key, source_table in TABLE_KEYS.items():
            with self.subTest(key=key):
                self.assertNotIn(
                    str(source_table).strip().lower(),
                    FORBIDDEN_TABLE_NAMES,
                    f"表键 {key!r} 指向了禁入源表 {source_table!r}",
                )

    def test_no_table_key_name_looks_like_staff(self):
        """对外表键本身也不得叫 staff（避免 URL 层出现该语义）。"""
        for key in TABLE_KEYS:
            with self.subTest(key=key):
                self.assertNotIn("staff", str(key).strip().lower(), f"表键 {key!r} 疑为 staff 通道")

    def test_forbidden_names_cover_staff_variants(self):
        """禁入清单必须覆盖 staff 的常见写法，开闭集不放宽。"""
        normalized = {n.strip().lower() for n in FORBIDDEN_TABLE_NAMES}
        for variant in STAFF_LIKE_NAMES:
            with self.subTest(variant=variant):
                self.assertIn(variant.strip().lower(), normalized, f"禁入清单缺少 {variant!r}")

    def test_forbidden_names_do_not_contain_approved_tables(self):
        """禁入清单不得误伤已批准的源表。"""
        self.assertFalse(set(FORBIDDEN_TABLE_NAMES) & APPROVED_SOURCE_TABLES)


class TableKeysRuntimeGuardTests(SimpleTestCase):
    """运行期层：解析入口即拒绝 staff，不依赖静态清单是否被改坏。"""

    def test_resolve_spec_rejects_raw_staff_source_table(self):
        """直接喂源表名 staff 也必须被拒绝。"""
        for variant in ("staff", "hotelapp_staff", "Staff"):
            with self.subTest(variant=variant), self.assertRaises(LegacyArchiveQueryError):
                resolve_spec(variant)

    def test_resolve_spec_reports_unknown_for_unregistered_key(self):
        """未知表键给稳定拒绝语义，不泄露内部裁定细节。"""
        with self.assertRaises(LegacyArchiveQueryError) as ctx:
            resolve_spec("payroll")
        self.assertIn("未知归档表", str(ctx.exception))

    def test_approved_keys_still_resolve(self):
        """回归：已批准的四个键必须继续可用（守卫不得误杀正常通道）。"""
        for key in ("folios", "finance-records", "night-audits", "accommodations"):
            with self.subTest(key=key):
                self.assertIsNotNone(resolve_spec(key))
