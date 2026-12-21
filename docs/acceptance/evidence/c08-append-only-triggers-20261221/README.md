# C-08 append-only 触发器行为级验证（2026-12-21）

## 结论

**PASS** — 在本机真实 MySQL 8.0.33 上安装 6 条只追加触发器 + 1 条现金变动
班次保护触发器后，对核心表直接执行 UPDATE / DELETE 均被数据库层拒绝。

## 环境（现取）

| 项 | 值 |
|---|---|
| MySQL | 8.0.33 |
| 账号 | `hotelhotel@127.0.0.1`（库级 ALL PRIVILEGES，无 SUPER） |
| `log_bin` | 1 |
| `log_bin_trust_function_creators` | 1（负责人 2026-12-21 执行 `SET GLOBAL` 后） |
| 被测树 | main `af74d50` |

## 前置问题的解除

此前本机报 errno **1419**（`You do not have the SUPER privilege and binary
logging is enabled`）。成因：MySQL 开启 binlog 时创建触发器需 SUPER，或需
`log_bin_trust_function_creators=1`。负责人已执行：

```sql
SET GLOBAL log_bin_trust_function_creators = 1;
```

之后创建触发器成功，无需给应用账号授予 SUPER（避免权限过度授予）。
验证：`SELECT @@log_bin_trust_function_creators` = 1。

## 安装

```powershell
python manage.py install_mysql_append_only_guards
# 已安装 6 条只追加触发器及 1 条现金变动 OPEN 班次插入保护触发器。
```

守卫命令复核：

```powershell
python manage.py check_mysql_append_only_guards
# MySQL financial guard 通过：6 条只追加触发器和 1 条现金变动班次保护触发器全部存在。
```

## 行为级负向测试（绕开 ORM 守卫，直接走 SQL cursor）

| 操作 | 结果 |
|---|---|
| `UPDATE core_auditevent SET reason='tampered'` | BLOCKED — errno 1644 `PMS2 audit events are append-only` |
| `DELETE FROM core_auditevent` | BLOCKED — errno 1644 `PMS2 audit events cannot be deleted` |
| `UPDATE billing_ledgerentry SET amount=0` | BLOCKED — errno 1644 `PMS2 ledger entries are immutable; post a reversal` |
| `DELETE FROM billing_ledgerentry` | BLOCKED — errno 1644 `PMS2 ledger entries cannot be deleted` |

四类操作全部被数据库层拦截。刻意用直连 cursor 而非 ORM，是因为 ORM 层的
`ImmutableFinancialFactQuerySet` 会先抛异常——那样测到的是模型守卫，不是
DB 触发器；只有绕开它才能证明「数据库层」这道兜底真实有效。

## 限制与注意

- 触发器安装在**本机开发库**（`hotel`）。生产库需由 DBA 在部署后按同一条
  命令安装；本证据不构成生产安装证据。
- `SET GLOBAL` 重启 MySQL 后复位。如需持久化，应写入 `my.ini` 的
  `[mysqld]` 段：`log_bin_trust_function_creators=1`。
- 本次未在生产环境验证，仍归 PROD 系列。
