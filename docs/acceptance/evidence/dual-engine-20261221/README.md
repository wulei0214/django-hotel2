# 双引擎全量回归证据（2026-12-21）

## 结论

| 引擎 | 结果 | 说明 |
|---|---|---|
| SQLite | Ran 2347 tests, OK (skipped=32) | `DJANGO_ENV=test`，exit 0 |
| MySQL 8.0.33 | Ran 2347 tests, OK (skipped=5) | `DJANGO_ENV=test`，exit 0 |

两侧均无 FAIL / ERROR，测试数一致（skipped 差异 32 vs 5 为并发/锁/触发器类
用例按 `connection.vendor` 整类跳过，属既定口径）。

## 被测树

- 分支 `fix/approval-export-tz-date-filter`，提交 `0e62963`
- 基线 main `e865057`（批次 5 收尾）

## 命令

```powershell
# SQLite
$env:DJANGO_DB_ENGINE='sqlite'; $env:DJANGO_ENV='test'
python manage.py test apps.api apps.billing apps.guests apps.identity `
  apps.core apps.inventory apps.reservations hotelapp -v 0

# MySQL（.env 显式加载 + 剥离 DJANGO_PLATFORM_ADMIN_*）
$env:DJANGO_ENV='test'
python .work/run_with_env.py test apps.api apps.billing apps.guests apps.identity `
  apps.core apps.inventory apps.reservations hotelapp -v 0
```

## 本轮修复的两个真实缺陷

### 1. 审批历史导出日期过滤在 MySQL 下静默返回空（实现缺陷）

`apps/api/approval_export.py` 原先用 `created_at__date__gte/lte` 过滤日期。
该写法在 MySQL + USE_TZ 下依赖 `CONVERT_TZ` 与时区表；本机 MySQL **未加载
时区表**，`CONVERT_TZ(..., 'Asia/Shanghai')` 返回 `NULL`，比较恒假 → 过滤
静默返回空列表（SQLite 下通过，掩盖了问题）。

已改为复用项目权威的 `apps.api.report_center._property_tz_bounds`，按物业
时区换算成 aware datetime 后用 `created_at__gte/lte` 比较；并补 `date_from`
晚于 `date_to` 的 400 校验。

### 2. 环境噪声（非代码缺陷，但曾造成 84 个假失败）

| 现象 | 根因 | 处置 |
|---|---|---|
| identity 64 项失败 + 21 项 error | `.env` 的 `DJANGO_PLATFORM_ADMIN_USERNAME=admin` 被带进测试进程，平台白名单只放行 admin，测试的平台超管账号被 302 拒绝 | 剥离 `DJANGO_PLATFORM_ADMIN_*`（项目既有纪律：MC11 教训） |
| `reconcile_test_users` 2 项 error | 命令要求 `DJANGO_ENV=test` + 库名含 `test`（或本机 DEBUG 开发库），测试运行器强制 `DEBUG=False` | 跑测试时 `DJANGO_ENV=test` |

## 未纳入本轮的已知限制

- 本机 MySQL **时区表未加载**（`mysql.time_zone_name` 为空）。生产环境应
  加载时区表（`mysql_tzinfo_to_sql`），否则任何依赖 `CONVERT_TZ` 的查询
  都会静默出错。本轮已让审批导出不再依赖它，但其他模块若使用 `__date`
  查找仍受影响——建议列入生产部署前置。
- 未做 E2E / 九岗位 / 浏览器复跑（本轮只做双引擎全量）。
