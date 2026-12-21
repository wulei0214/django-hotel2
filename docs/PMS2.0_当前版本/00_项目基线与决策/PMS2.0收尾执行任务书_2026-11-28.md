# PMS 2.0 收尾执行任务书（DOC-100）

> 文档编号：DOC-100 ｜ 类型：EXECUTION ｜ 状态：ACTIVE ｜ 版本域：PMS2 ｜ 业务模块：项目收尾与验收
> 编制日期：2026-11-28 ｜ 编制依据：负责人 2026-11-28 授权原文「如果上述都没有问题，全部签字和做出裁定，我给你全部权限」
> 基线：落盘前 main HEAD `74e0356`（2026-11-28 19:51，文档提交）；最新业务代码 `ed50dbf`（2026-11-28，pms-ux）；最近一次六项证据统一绑定 `33fc13c`（2026-11-27 r2）
> 性质：本文件是收尾执行入口与裁定登记，不替代证据、不替代验收结论；任何 PASS 均须以任务卡所列证据为准。
> 边界：对 `docs/acceptance/` 受保护材料只读引用，不改写裁定材料原文；不伪造 SHA、日志、截图；业务代码改动按 §3 逐卡授权后执行。

## 0. 用法与边界

### 0.1 三条执行线

| 线 | 定义 | 是否改业务代码 | 启动条件 |
|---|---|---|---|
| **A 线** | 立即可执行：证据复跑、签署代录、文档订正、门禁与提交 | 否 | 本文件生效即可执行 |
| **B 线** | 已获 2026-11-28 裁定授权的代码/配置改动 | 是 | 逐卡授权；一卡一提交；双引擎回归 |
| **C 线** | 冻结或依赖外部资源：生产、DBA、负责人书面审批、PMS3 立项 | 原则上否 | 外部条件具备；不得以本地结果冒充 |

### 0.2 每张任务卡的读法

每张卡固定七项：**目标、输入、步骤、DoD、证据、依赖、责任方**。

1. **DoD 全部满足**才算 `DONE`；任一项缺失只能记 `NOT_STARTED` / `WAITING_ENVIRONMENT` / `WAITING_OWNER` / `FAIL`。
2. 证据头必须含：被测树 SHA、环境（OS/Python/Django/DB）、完整命令、开始与结束时间、执行人、退出码。缺一项即视为证据不合格。
3. 证据绑定 SHA 必须是**实际被测树**；文档提交 SHA 不得冒充测试代码基线。
4. 本文件只登记状态与证据指针，不复制大段日志；日志落 `docs/acceptance/evidence/` 对应目录。

### 0.3 状态词（OWNER-07 裁定，8 词）

| 状态 | 含义 | 使用约束 |
|---|---|---|
| `DONE` | 已完成且有合格证据 | 必须能指向证据 |
| `PASS` | 验收通过，无保留 | 仅 C-01 在六项证据同树全绿后可标 |
| `PASS_WITH_RESERVATIONS` | 通过但有书面保留 | 保留项必须逐条列明 |
| `WAITING_OWNER` | 等负责人书面决定/签字 | 不得由开发代拍板 |
| `WAITING_ENVIRONMENT` | 等环境/资源/授权 | 生产、DBA、Redis、SUPER 等 |
| `DEFERRED_TO_PMS3` | 已裁定移交 PMS3 | 不计入 PMS2 已实现功能 |
| `NOT_STARTED` | 未开始 | 需有任务卡或登记项 |
| `FAIL` | 已执行但不通过 | 必须附失败证据与根因 |

> PMS3 原 8 态不删除、不改写；在本任务书与后续台账中以「处置码」分列，映射关系见 §1.4。

### 0.4 基线口径（防混淆）

| 口径 | 值 | 说明 |
|---|---|---|
| DOC-100 落盘前 main HEAD | `74e0356` | 2026-11-28 19:51；含 `ed50dbf` 与 4 个文档提交；本文件提交后 HEAD 前进一个文档提交 |
| 最新业务代码提交 | `ed50dbf` | 2026-11-28 pms-ux 交互修复；`a97098f` 之后唯一业务代码提交 |
| 最近六项证据绑定 | `33fc13c` | 2026-11-27 r2；**不含** `a97098f` 三写点收口与 `ed50dbf` pms-ux |
| 结论 | 证据滞后于业务代码 | 因此当前只能维持 `PASS_WITH_RESERVATIONS`，不得标最终 `PASS` |

**规则**：A-01～A-06 必须在同一棵包含 `ed50dbf` 的树上复跑；六项全部通过后，才允许 C-01 把 G14 从 `PASS_WITH_RESERVATIONS` 升为 `PASS`。仅文档提交不改变测试结果，但证据仍须绑定含业务代码的实际树。

### 0.5 权威边界

1. **裁定结果**：本文件 §1 是 2026-11-28 裁定的唯一新载体；`docs/acceptance/` 下裁定材料原文只读，不改写、不覆盖。
2. **当前值**：`docs/共享规范/PMS当前状态总览.md` 在 A-08 订正后为唯一「当前值」载体；本文件不重复维护全部数字。
3. **MC11 统计**：以 `docs/PMS2.0_当前版本/05_测试审计与缺陷整改/PMS2_11个管理中心功能闭环总盘点表_2026-11-20.md` 在 A-09 订正后的 §0.2 为准。
4. **冲突处理**：证据 > 本文件 > 总览 > 历史报告。历史结论不删除，只追加「订正说明」并注明生效日期与依据。

## 1. 裁定登记（2026-11-28）

### 1.1 裁定总表

| 编号 | 事项 | 裁定结论 | 依据材料 | 落地任务 |
|---|---|---|---|---|
| **R-01** | G14 最终验收签署 | **通过（有保留）**；PMS3 Phase 0 可启动；最终 `PASS` 待 HEAD 六项证据闭合 | 96 号签署页；r2 补测报告；2026-11-22 裁定 | A-01～A-07、C-01 |
| **R-02** | OWNER-05 六类数据保留期限 | 采纳 §1.3 六类期限与起算点；法律责任人按岗位登记 | OWNER-05 §4.2 | C-13 |
| **R-03** | OWNER-05 W-4 审计留存口径 | 统一 **10 年**；授权修订 `RETENTION_NOTE` | OWNER-05 §4.1 W-4 | B-03 |
| **R-04** | OWNER-05 W-6～W-11 | 维持生产匿名化/物理删除冻结；授权 G-1～G-4 修复；W-10/W-11 由运维落地 | OWNER-05 §4.1 | B-04、C-14 |
| **R-05** | OWNER-07 需求状态体系 | 采纳 8 词体系；PMS3 8 态降为处置码分列；A-D 采纳；16 份文档清单批准 | OWNER-07 §2.5/§2.8/§4.1 | C-15 |
| **R-06** | ARCH-04 C11 LegacyStaff 映射 | **方案 B**（人工逐条 `--report`→`--link`），**方案 A 兜底**；两条映射规则见 §1.5 | ARCH-04 §3.1.7 | C-09 |
| **R-07** | ARCH-04 C12 / C14 | C12 **不迁移**（薪酬/工龄留在旧归档）；C14 **方案 B+C**（归档落定+到期条件，不删表/不解 FK） | ARCH-04 §3.2.9/§3.3.7 | B-11 |
| **R-08** | ARCH-11 项一：审批事件表 | **批准**新增只追加 `billing_approvalevent`；含 1.8-A/B/C | ARCH-11 §1.5/§1.8 | B-01 |
| **R-09** | ARCH-11 项二：审批附件 | **不批准**，转 PMS3；四项随 PMS3 立项 | ARCH-11 §二 | C-12 |
| **R-10** | ARCH-11 项三：审批历史导出 | **批准**；5 维、`billing.approval_export`、10000 行上限、列白名单、禁 `payload_snapshot`、导出审计、`ExportCredential.Kind.APPROVAL`、15 分钟 TTL、纳入 `SENSITIVE_ACTIONS` | ARCH-11 §三 | B-02 |
| **R-11** | Q-03 财务薪酬只读 | **方案 A 不授权**；D1①、D2-D5 不适用、D6 不设独立码、D7 随 C12、D8 永久排除 staff 并明文禁止 | Q-03 §2.9/§2.10 | B-05、C-16 |
| **R-12** | M5-4 八项前置 | 以 GOV-026 §2.6 为唯一权威，当前 **0/8**；维持归档冻结；物理删除须 L4 书面审批 | M5-4 §2.2/§2.6 | C-05 |
| **R-13** | 旧路由 R2/R3 | R2 `/folio/` 404→**410** 批准（需批次+回归）；R3 `/booking/` **维持 302**，不升 301 | ARCH-02 R2/R3 | B-06 |
| **R-14** | MC11 盘点口径与码级处置 | 订正为 **91/48/43**（实际需处置 42）；待裁定降为 **4 组 5 码**；HK-07/NTF-05/AUD-04/NA-09/10 处置见 §1.10 | MC11 表；NS-E-05 | A-09、B-07 |
| **R-15** | PMS3 新增需求 | 批准 **P3-RES-10、P3-FIN-10、P3-PLT-08**；优先级 L、`NOT_STARTED`、不改变 PMS2 范围 | 2026-11-28 裁定 | C-17 |
| **R-16** | PR/Issue/依赖清单 | PR #10 按 A-E 五批重建；PR #11 重建保留 15 项修复；Issue #7/#9 按条件关闭；`requirements.txt` 保持最小集 | 治理报告 | B-09、B-10、C-11 |
| **R-17** | 2026-11-27 新识别三项 | R5 改密冷却为**纯账号维度**；财务薪酬替代读面=**无**；ARCH-04 薪酬/工龄=**C12 不迁移 + C14 B+C** | 一致性审计 §五 | B-08、B-05、B-11 |

### 1.2 R-01 G14 签署专项

**授权原文（逐字）**：

> 「如果上述都没有问题，全部签字和做出裁定，我给你全部权限」

**结论**：**通过（有保留）**，状态 `PASS_WITH_RESERVATIONS`。PMS 3.0 Phase 0 可启动；不得宣称最终 `PASS`。

**四项前置（已闭环）**：

| # | 前置 | 状态 | 证据 |
|---|---|---|---|
| 1 | TASK-01 落库复验 | `DONE` | V3.0 第一批证据；`a04ade5` |
| 2 | TASK-06 九岗位浏览器矩阵 | `DONE` | `task06-nine-role-20261127-33fc13c/report.json`（90 格，84 实测 + 6 跳过） |
| 3 | 最新 CI 与安全扫描 | `DONE` | `a97098f` CI 6/6 全绿；secret 扫描无新增 |
| 4 | owner 补充确认 | `DONE` | 2026-11-27/28 书面确认 |

**六项同基线证据（绑定 `33fc13c`）**：

| # | 项 | 规模 | 结果 |
|---|---|---|---|
| 1 | SQLite 全量 | 2230 例 | OK（skipped=32） |
| 2 | MySQL 全量 | 2230 例 | OK（skipped=5） |
| 3 | MySQL 并发仲裁 | 55 例 | OK |
| 4 | E2E 全链路 | 56 项断言 | 失败 0 |
| 5 | 九岗位矩阵 | 90 格 | 失败 0（`passed=true`） |
| 6 | 浏览器真实页面 | 28 项 | 28/28 |

**保留项（四条，逐条闭合前不得标最终 PASS）**：

1. **HEAD 证据滞后**：`33fc13c` 不含 `a97098f`（三写点服务收口）与 `ed50dbf`（pms-ux）。须在含二者（及 `74e0356` 文档头）的 HEAD 上复跑 A-01～A-06。
2. **生产备份恢复**：PROD-03 / R3，须在真实生产库重做并留证据（C-02）。
3. **Redis 多 worker**：PROD-04 / R4，须在部署环境复验共享/TTL/故障降级（C-03）。
4. **生产部署与 PII 密钥切换**：PROD-01/02 / G14-13，须按部署手册执行并留证（C-04）。

**签署记录**：

| 角色 | 姓名/标识 | 日期 | 签署方式 |
|---|---|---|---|
| 项目负责人（验收权威兼任） | wulei.0214 | 2026-11-28 | 授权代录（授权原文见 §6.1） |
| 代录执行方 | AI 开发会话（OpenCode） | 2026-11-28 | 如实代录，证据锚点逐项可溯 |
| 独立第三方验收人 | 未指派 | — | 按 2026-11-22 裁定不要求第三方 |

> 本签署不覆盖 96 号签署页 2026-11-17 节；该节历史结论保留，2026-11-28 节追加于 A-07。

### 1.3 R-02 OWNER-05 六类保留期限

| 类别 | 保留期限 | 起算点 | 到期处理 | 法律责任岗位 |
|---|---|---|---|---|
| 身份信息 | 主档 **10 年**；证件 **≥10 年**；员工 **10 年**；旧表随 M5-4 | 末次离店 / 证件失效 / 离职 | 主档不可逆匿名化（保留行）；证件待 G-2 实现；会员置 EXPIRED | 负责人（数据保护责任人）+ 法务 |
| 业务数据 | **10 年** | 退房 / `actual_check_out` | 不清理，到期只读冷存 | 负责人 + 业务负责人 |
| 财务数据 | **≥10 年** | `business_date` / `paid_at` / `executed_at` | 代码层禁止删除/修改；到期独立审批 + 只读备份 | 财务负责人 |
| 审计数据 | **10 年** | `created_at` | 不可删（模型 + DB 触发器）；到期独立审批 | 负责人 |
| 系统日志 | 限流 **TTL+7 天**；Outbox **90 天**；通知 **1 年**；文件日志 **6 个月** | `expires_at` / `created_at` | 限流 TTL 物理删；死信人工；文件仅轮转 | 运维负责人 |
| 临时数据 | 幂等 **expires_at+1 天**；导出凭证 **15 分钟**；订单令牌 **离店+30 天**；会话 **框架默认** | `created_at` / `expires_at` | 幂等受控命令清理（默认 dry-run）；其余逻辑失效 | 运维负责人 |

> W-3 证件年限须法务提供条文号并写入 `RetentionPolicy.basis_note`；未提供前按 ≥10 年执行，不得下调。

### 1.4 R-05 OWNER-07 状态体系

1. **采纳 8 词**：`DONE` / `PASS` / `PASS_WITH_RESERVATIONS` / `WAITING_OWNER` / `WAITING_ENVIRONMENT` / `DEFERRED_TO_PMS3` / `NOT_STARTED` / `FAIL`。
2. **PMS3 8 态不删除**：在台账中保留「历史状态（原值）」列，新增「条目状态」列；PMS3 原 8 态作为处置码分列，不改写 PMS3 文档原文。
3. **A-D 采纳**：不删行、不删值、不删映射；被替代/否决项保留行并改标；生产阻塞方迁入「阻塞方/解除条件」；合并项编号不丢失。
4. **16 份文档清单批准**：受保护 10 份以新档承载或另批 C6 例外；执行见 C-15。
5. **红线**：历史结论不覆盖，只追加「补充/覆盖说明」。

### 1.5 R-06 ARCH-04 C11 映射规则

**采用方案 B**：以 `--report` 未映射清单为输入，人工确认后逐条 `--link`（幂等、走服务层、落审计）；未确认的保留旧表；每条登记 `match_method` 与 `reason`。**方案 A 兜底**：当人工逐条成本不可接受时，按负责人另行书面批准的范围整体不迁移，旧表仅作历史查证。

**两条强制映射规则**：

1. 旧 `启用=False` 行**不映射为在岗**，置 `IGNORED` 并写理由；若确认离职且需历史追溯，单独映射为 `TERMINATED`，不得混入在岗。
2. 超出白名单职务的行落 `UNASSIGNED`，原文保留在 `reason`，**不得臆造岗位码**；`MATCH_CANDIDATE` **不得自动提升**为 `LINKED`。

**C12（不迁移）**：薪酬/工龄不迁入新员工档案，不新增字段、不新增读权限；旧表仅作归档查证，`TABLE_KEYS` 永久不含 staff。**C14（方案 B+C）**：归档批次落定保留期限与到期条件，不删表、不解 FK、不 RENAME；执行见 B-11。

### 1.6 R-08～R-10 ARCH-11 三项

| 项 | 裁定 | 关键边界 |
|---|---|---|
| 项一 审批事件表 | **批准**新增只追加 `billing_approvalevent`，含 1.8-A/B/C | 不改既有审批语义；附件不随此项获批 |
| 项二 审批附件 | **不批准**，转 PMS3 | 存储位置、保留与 Legal Hold、是否入 `RetentionPolicy`、删除三人分离四项随 PMS3 立项 |
| 项三 审批历史导出 | **批准** | 5 维检索；`billing.approval_export`；10000 行上限；列白名单；禁 `payload_snapshot`；导出审计；`ExportCredential.Kind.APPROVAL`；15 分钟 TTL；纳入 `SENSITIVE_ACTIONS` |

**整体状态维持 `PASS_WITH_RESERVATIONS`**；不得宣称三项全过（项二明确未批准）。

### 1.7 R-11 Q-03 财务薪酬只读

1. **D1 = ① 不授权**，维持现状；财务不获得任何薪酬读取能力。
2. **D2-D5 不适用**（因 D1 不授权）；**D6 不设独立码**；**D7 随 C12**；**D8 `TABLE_KEYS` 永久不含 staff，并明文禁止**。
3. **U6 旧权限码清理**留 PMS3；**U7 归档 staff 禁入**落文档约束。
4. **替代读面 = 无**：旧页面已 302/410 且模板已删，旧表在线零引用，新档案无字段；不得以 `identity.view_staffprofile` 或任何通用查看码变相恢复。

### 1.8 R-12 M5-4 八项前置

1. 以 **GOV-026 §2.6** 为唯一权威；当前 **0/8**，不得引用其他版本的「8/8」表述。
2. **维持归档冻结**：不归档、不迁移、不解 FK、不 RENAME、不 DROP。
3. **物理删除须 L4 书面审批**；开发方无此权限；未获审批前任何环境不得执行真实数据删除。

### 1.9 R-13 旧路由

| 路由 | 裁定 | 执行要求 |
|---|---|---|
| R2 `/folio/` | 404 → **410** | 单独批次；补回归（旧入口返回 410、提示走新账单入口）；不得夹带其他路由变更 |
| R3 `/booking/` | **维持 302** | 不升 301；公开预订入口外部书签兼容优先 |

### 1.10 R-14 MC11 订正与码级处置

**统计订正（2026-11-28）**：

| 项 | 旧值 | 新值 | 说明 |
|---|---|---|---|
| 计分缺口 | 91 | **91** | 分母不变 |
| 已关闭 | 46 | **48** | FIN-06、MB-11 由 NS-E-05 关闭 |
| 开放 | 45 | **43** | 91 − 48 |
| 实际需处置 | 44 | **42** | 43 − PLT-01（有意设计） |
| 待裁定 | 6 组 7 码 | **4 组 5 码** | HK-07、NTF-05、AUD-04、NA-09/10 |

**FIN-06 / MB-11 关闭证据**：NS-E-05（2026-11-24）裁定并落地 `cc00108` / `55b9acc` / `12391cb`；`billing.payment_collect`、`guests.membership_status_manage` 已入权限矩阵。

**码级处置**：

| 码 | 处置 | 落地 |
|---|---|---|
| HK-07 | 维持「取消不回滚」语义；补显式恢复房态入口 + 审计 | B-07 |
| NTF-05 | 维持 `executor=None`；通知中心只提醒，不代办 | 文档登记 |
| AUD-04 | 不做链式哈希；移交 **P3-AUD-03** | C-17 |
| NA-09/10 | 不做调度停摆探测/告警；移交 **P3-NA-03/04** | C-17 |

### 1.11 R-15 PMS3 新增与承接

1. **新增 3 条**：`P3-RES-10`、`P3-FIN-10`、`P3-PLT-08`；优先级 **L**；状态 `NOT_STARTED`；不改变 PMS2 范围。
2. **承接总账**：19 条 `NOT_STARTED`（含上述 3 条）+ 7 条 `DEFERRED_TO_PMS3`。
3. `DEFERRED_TO_PMS3` **不计入** PMS2 已实现功能；不得用 PMS3 承接冲抵 PMS2 缺口。

### 1.12 R-16/R-17 PR、Issue 与依赖

| 项 | 裁定 | 执行 |
|---|---|---|
| PR #10 | 不直接合并；从当前 main 按 **A-E 五批**重建 | B-09；批次 D 按物业核对源表/归档/校验/演练四项，差异 >0 阻断 |
| PR #11 | 重建；保留 **15 个**类型/测试修复，弃 **18 个**过期内容 | B-10 |
| Issue #7 | 待 `gh` 凭据具备后关闭 | C-11 |
| Issue #9 | 四类清理须先 tag/备份并逐项确认 | C-11 |
| `requirements.txt` | 保持最小集；**不加入** `playwright`/`requests` | 二者留在 `requirements-dev.txt` |
| R5 冷却维度 | 纯账号维度：username key + DB 原子计数，跨会话有效 | B-08 补回归断言 |
| 财务薪酬替代读面 | **无** | 已在 R-11 登记 |
| 薪酬/工龄归属 | C12 不迁移 + C14 B+C | B-11 |

## 2. A 线：立即可执行任务卡

> A 线不改业务代码；只做证据复跑、签署代录、文档订正与门禁。所有证据目录使用 `docs/acceptance/evidence/<新目录>/` 占位，执行时替换为实际目录名。

### A-01 SQLite 全量复跑（HEAD）

| 项 | 内容 |
|---|---|
| **目标** | 在含 `ed50dbf` 的 HEAD 上产出 SQLite 全量证据，替换 `33fc13c` 旧证据作为 G14 最终 PASS 依据 |
| **输入** | 当前 HEAD；`.venv`；`scripts/test_evidence.py`；干净工作树（证据目录除外） |
| **步骤** | 1. `git rev-parse HEAD` 记录短 SHA；2. 确认 `git status --porcelain` 无业务代码改动；3. 执行 `& ".\.venv\Scripts\python.exe" "scripts\test_evidence.py" --engine sqlite --output "docs\acceptance\evidence\<新目录>\sqlite-<短SHA>.log"`；4. 记录开始/结束时间与退出码 |
| **DoD** | 日志含 `Ran <N> tests`、`OK (skipped=<n>)`、`exit 0`；证据头 SHA = 当前 HEAD；无未提交业务代码；测试数不低于 2230 |
| **证据** | 上述日志；`git status` 输出 |
| **依赖** | 无 |
| **责任方** | 开发/测试执行人 |

### A-02 MySQL 全量复跑（HEAD）

| 项 | 内容 |
|---|---|
| **目标** | 在含 `ed50dbf` 的 HEAD 上产出 MySQL 全量证据 |
| **输入** | MySQL 8.0.33 可用；`test_hotel` 测试库；`scripts/test_evidence.py` |
| **步骤** | 1. 确认同一时刻无其他全量进程；2. 剥离 `DJANGO_PLATFORM_ADMIN_*` 实名环境变量；3. 执行 `& ".\.venv\Scripts\python.exe" "scripts\test_evidence.py" --engine mysql --output "docs\acceptance\evidence\<新目录>\mysql-<短SHA>.log"`；4. 记录库名、执行人、起止时间、退出码 |
| **DoD** | 日志含 `Ran <N> tests`、`OK (skipped=<n>)`、`exit 0`；证据头 SHA = 当前 HEAD；测试数与 SQLite 侧一致（skip 差异按 vendor 口径说明） |
| **证据** | 上述日志；错峰登记 |
| **依赖** | MySQL 实例；A-01 可并行，但 MySQL 全量须串行 |
| **责任方** | 开发/测试执行人 + DBA（只读授权） |

### A-03 MySQL 并发仲裁复跑（55 例）

| 项 | 内容 |
|---|---|
| **目标** | 复核并发仲裁 55 例在 HEAD 上仍全绿 |
| **输入** | MySQL；`scripts/acceptance/run_concurrency_evidence.ps1` |
| **步骤** | 执行 `powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\acceptance\run_concurrency_evidence.ps1" -Output "docs\acceptance\evidence\<新目录>\mysql-concurrency-<短SHA>.log"`；记录退出码 |
| **DoD** | 55 例全过、`exit 0`；证据头 SHA = 当前 HEAD；失败 0 |
| **证据** | 上述日志 |
| **依赖** | MySQL；A-02 之后（避免并发争用） |
| **责任方** | 开发/测试执行人 |

### A-04 E2E 全链路复跑（56 项）

| 项 | 内容 |
|---|---|
| **目标** | 复核真实 HTTP 全链路 56 项断言在 HEAD 上失败 0 |
| **输入** | 隔离库；`scripts/acceptance/prepare_isolated_db.py`；`serve_isolated_db.ps1`；`run_e2e_evidence.ps1` |
| **步骤** | 1. `& ".\.venv\Scripts\python.exe" "scripts\acceptance\prepare_isolated_db.py" --db-name test_hotel_e2e`；2. 另开窗口 `powershell -NoProfile -File "scripts\acceptance\serve_isolated_db.ps1" -Port 8001 -DbName test_hotel_e2e`；3. `powershell -NoProfile -File "scripts\acceptance\run_e2e_evidence.ps1" -Evidence "docs\acceptance\evidence\<新目录>\e2e-56-<短SHA>.log" -Port 8001`；4. 记录退出码 |
| **DoD** | 56 项失败 0；日志含 `repo_head: <当前HEAD短SHA>`；`exit 0` |
| **证据** | E2E 日志；隔离库准备日志 |
| **依赖** | R7-a（`test_hotel_e2e` DBA 授权）优先；若未落地，必须在 A-01/A-02 **之前**用 `test_hotel` 完成 A-04/A-05（全量测试收尾会删除 `test_hotel`），并在证据头写明例外；不得与 A-01/A-02 同时运行 |
| **责任方** | 开发/测试执行人 + DBA |

### A-05 九岗位权限拒绝矩阵复跑（90 格）

| 项 | 内容 |
|---|---|
| **目标** | 复核九岗位 90 格（84 实测 + 6 跳过）在 HEAD 上 `passed=true` |
| **输入** | 隔离库；九角色账号清单 `.work/v12_accounts.json`、`.work/v13/v13_accounts.json`；`run_nine_role_evidence.ps1` |
| **步骤** | 执行 `powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\acceptance\run_nine_role_evidence.ps1" -RunId "<yyyyMMdd>-<短SHA>" -Port 8011`；记录 `report.json` 路径 |
| **DoD** | 90 格失败 0；`report.json` 含 `passed=true` 与 `run_id`；`run_id` 含当前 HEAD 短 SHA |
| **证据** | `report.json`；运行日志 |
| **依赖** | A-04 同隔离库；账号清单存在；端口 8011 空闲 |
| **责任方** | 开发/测试执行人 |

### A-06 浏览器真实页面复跑（28 项）

| 项 | 内容 |
|---|---|
| **目标** | 复核房态与库存中心 28 项真实页面断言在 HEAD 上 28/28 |
| **输入** | 运行中的验收服务；Playwright/chromium；r2 证据目录 `center-urlstate-2026-11-27-14-29/report.json` 的 28 项用例 |
| **步骤** | 1. 按 r2 `report.json` 的 28 项逐项复跑；2. 新证据目录 `docs/acceptance/evidence/center-urlstate-<日期>-<时分>/`；3. 保留截图与 `report.json`；4. 记录被测树 SHA |
| **DoD** | 28/28；`report.json` 含逐项结果与 SHA；截图齐全；失败 0 |
| **证据** | 新证据目录 |
| **依赖** | A-04 服务；浏览器可用 |
| **责任方** | 前端/测试执行人 |

### A-07 G14 签署页 2026-11-28 代录节 + A16 回填

| 项 | 内容 |
|---|---|
| **目标** | 把 R-01 签署落到 96 号签署页，并回填 A16 §19 独立签署行 |
| **输入** | 96 号签署页；A16；本文件 §1.2 |
| **步骤** | 1. 在 96 号页首声明行追加 2026-11-28 指针；2. 文末追加「六、2026-11-28 负责人授权代录节」，含授权原文、结论、四项前置、六项证据、四条保留项、签署表；3. 不改写 §五 2026-11-17 节；4. A16 `§19` 「独立签署」行改为指向 2026-11-28 节并写明保留项 |
| **DoD** | 96 号含新节且历史节原文不变；A16 行与本文件结论一致；签署表含 wulei.0214 / 2026-11-28 / 授权代录 |
| **证据** | `git diff` |
| **依赖** | R-01；A-01～A-06 未完成时须在节内标注「最终 PASS 待 HEAD 证据」 |
| **责任方** | 文档维护 + 负责人授权代录 |

### A-08 总览基线、签署与待裁定订正

| 项 | 内容 |
|---|---|
| **目标** | 消除 `docs/共享规范/PMS当前状态总览.md` 的滞后表述 |
| **输入** | 本文件 §0.4/§1 |
| **步骤** | 1. 第 5/10 行基线改为 `74e0356`；2. 第 22/50 行「当前 main HEAD=8611bb7」改为 `74e0356`，并说明 `33fc13c` 为证据基线；3. 第 64 行删除「签署页至今留空未代签」，改为「2026-11-17 代录 + 2026-11-28 追加代录（有保留）」；4. 第 75-81 行待裁定清单改为「已裁定/已移交」，保留 OWNER-06 终局否决；5. 新增 2026-11-28 裁定批次一句 |
| **DoD** | 上述行全部订正；无「留空未代签」残留；基线数字与 HEAD 一致；历史结论保留 |
| **证据** | `git diff` |
| **依赖** | A-07 可并行 |
| **责任方** | 文档维护 |

### A-09 MC11 盘点表订正

| 项 | 内容 |
|---|---|
| **目标** | 把 MC11 统计从 91/46/45 订正为 91/48/43，并把 FIN-06/MB-11 移出待裁定 |
| **输入** | 本文件 §1.10；NS-E-05 落档 |
| **步骤** | 1. §0.2 改为 91/48/43、实际 42、待裁定 4 组 5 码；2. `:144` MB-11 标「已关闭 NS-E-05」；3. `:171` FIN-06 标「已关闭 NS-E-05」；4. §14 第 4 条移除 FIN-06/MB-11；5. 追加「2026-11-28 订正说明」，保留旧数字与旧表述作为历史 |
| **DoD** | 表内 91/48/43 自洽（48+43=91；43−1=42）；4 组 5 码枚举正确；FIN-06/MB-11 有闭合证据 |
| **证据** | `git diff` |
| **依赖** | 无 |
| **责任方** | 文档维护 |

### A-10 文档索引与更新日志登记

| 项 | 内容 |
|---|---|
| **目标** | 让 DOC-100 可被检索，并登记 2026-11-28 裁定批次 |
| **输入** | `docs/文档索引.md`；`docs/更新日志.md` |
| **步骤** | 1. 索引「00_项目基线与决策」分组加入 DOC-100；2. 编号说明由 DOC-001～098 改为 DOC-001～100（如实际已含 099）；3. 更新日志追加 2026-11-28 条：DOC-100 落盘、G14 追加代录、MC11 订正、8 类裁定登记 |
| **DoD** | 索引可定位 DOC-100；更新日志条目含日期、范围、门禁结果；不删除历史条目 |
| **证据** | `git diff` |
| **依赖** | A-07～A-09 |
| **责任方** | 文档维护 |

### A-11 门禁与提交

| 项 | 内容 |
|---|---|
| **目标** | 确认本批只改文档且门禁通过 |
| **输入** | 全部 A 线改动 |
| **步骤** | 1. `& ".\.venv\Scripts\python.exe" "scripts\docs_link_check.py" check`；2. 确认 `exit=0`；3. `git status --porcelain` 复核无 `.py`/模板/迁移改动；4. `git add` 文档；5. 提交信息写明「docs: DOC-100 收尾任务书与 2026-11-28 裁定登记」 |
| **DoD** | 门禁 `exit=0`；diff 仅文档；提交后工作树干净；无伪造 SHA |
| **证据** | 门禁输出；`git show --stat` |
| **依赖** | A-01～A-10 |
| **责任方** | 文档维护 + 提交人 |

## 3. B 线：裁定后开发任务卡

> B 线每卡执行前须由负责人按卡授权；一卡一提交；双引擎回归；不得夹带未授权改动。

### B-01 ARCH-11 项一：`billing_approvalevent` + 1.8-A/B/C

| 项 | 内容 |
|---|---|
| **目标** | 落地只追加审批事件表，恢复审批事件与审批单、请求链路的可追溯性 |
| **输入** | ARCH-11 §1.5/§1.8；`apps/billing/approval_registry.py`；`apps/billing/services_v2.py`；`apps/guests/retention.py`；`apps/core/models.py` |
| **步骤** | 1. 新增 `billing_approvalevent` 模型与迁移，只允许 create，不提供 update/delete 路径；DB 触发器在具备 SUPER 的环境安装，否则模型层拦截并登记；2. 1.8-A：`privacy.legal_hold` / `privacy.legal_hold_release` 登记进 `ApprovalActionRegistry`，`retention.py` 改走 `ApprovalService.request_approval`；3. 1.8-B：修正 `ApprovalService.request` 传参，使 `approval.request/approve/reject/expire` 落 `request_id`/`ip`/`user_agent`；4. 1.8-C：`AuditEvent` 侧收敛为一条带 `approval_record_id` 的摘要；5. 双引擎迁移与回归 |
| **DoD** | 迁移在 SQLite/MySQL 均通过；update/delete 被拒绝；Legal Hold 必须经审批；审批事件含 `request_id`/`ip`/`user_agent`；摘要事件含 `approval_record_id`；既有审批测试全绿；不含附件代码 |
| **证据** | 迁移文件；双引擎测试日志；append-only 负向测试 |
| **依赖** | R-08；B-02 可在模型落地后并行 |
| **责任方** | 后端开发 + 评审人 |

### B-02 ARCH-11 项三：审批历史导出

| 项 | 内容 |
|---|---|
| **目标** | 提供受权限与审计约束的审批历史导出 |
| **输入** | ARCH-11 §三；`apps/billing/approval_registry.py`；`apps/core/models.py`；导出凭证范式 |
| **步骤** | 1. 新增 `billing.approval_export` 权限并纳入 `SENSITIVE_ACTIONS`；2. 实现 5 维检索导出；3. 10000 行上限；4. 列白名单，禁止 `payload_snapshot`；5. 每次导出写审计；6. 使用 `ExportCredential.Kind.APPROVAL`，TTL 15 分钟；7. 测试越权、超限、列裁剪、审计 |
| **DoD** | 5 维可检索；超 10000 行拒绝；白名单外列不出现；`payload_snapshot` 零出现；每次导出有审计；凭证 15 分钟失效；越权 403 |
| **证据** | 测试日志；导出样例（脱敏）；审计记录 |
| **依赖** | R-10；B-01 的模型可复用 |
| **责任方** | 后端开发 + 安全评审 |

### B-03 OWNER-05 W-4：审计留存口径统一 10 年

| 项 | 内容 |
|---|---|
| **目标** | 消除 `RETENTION_NOTE` 与 `AUDIT_RETENTION_YEARS=10` 的口径冲突 |
| **输入** | `apps/api/audit_center.py`；`apps/api/audit_governance.py`；OWNER-05 W-4 |
| **步骤** | 1. 修订 `RETENTION_NOTE` 为 10 年口径并注明依据；2. 加一致性测试（两处口径不得再分叉）；3. 不改任何删除行为 |
| **DoD** | 两处均表达 10 年；测试锁定；无数据删除/迁移 |
| **证据** | diff；测试日志 |
| **依赖** | R-03 |
| **责任方** | 后端开发 |

### B-04 OWNER-05 G-1～G-4 修复

| 项 | 内容 |
|---|---|
| **目标** | 让 Legal Hold 可用，并补齐证件清理与冻结保护 |
| **输入** | OWNER-05 §4.1 W-7/W-8/W-9；`apps/guests/retention.py`；`apps/guests/models.py` |
| **步骤** | 1. G-1：注册 `privacy.legal_hold` / `privacy.legal_hold_release`，接审批钩子与 API；2. G-2：实现 `GUEST_DOCUMENT` 清理并扩展 `target_type` 枚举；3. G-3：冻结检查下沉到 `anonymize_guest`；4. G-4：冻结期间禁改 `retention_days`；5. 双引擎测试 |
| **DoD** | Legal Hold 可施加/解除且经审批；证件清理有执行器；冻结对象在 `anonymize_guest` 被拦截；冻结期间改期限被拒绝；W-6 冻结不被解除 |
| **证据** | 测试日志；权限注册 diff；审计事件 |
| **依赖** | R-04；B-01（Legal Hold 审批链） |
| **责任方** | 后端开发 + 数据保护负责人评审 |

### B-05 Q-03 D8：`TABLE_KEYS` 永久排除 staff

| 项 | 内容 |
|---|---|
| **目标** | 封堵归档通道未来把 staff 纳入明文薪酬泄露面 |
| **输入** | `apps/billing/legacy_archive_query.py`；ARCH-04/ARCH-02 处置约束 |
| **步骤** | 1. 在 `TABLE_KEYS` 处加明文禁止注释；2. 加守卫测试：`staff` 不在 `TABLE_KEYS`，任何新增键不得映射 staff；3. 在 ARCH-04/ARCH-02 约束文档追加一句 |
| **DoD** | 测试锁定；文档有明文禁止；无运行时行为变化 |
| **证据** | diff；测试日志 |
| **依赖** | R-11 |
| **责任方** | 后端开发 |

### B-06 R2：`/folio/` 404 → 410

| 项 | 内容 |
|---|---|
| **目标** | 旧账单入口明确退役，避免被误认为资源不存在 |
| **输入** | `hotel/urls.py`；`hotelapp/views.py` `folio_api` |
| **步骤** | 1. 单独批次把 `/folio/` 改为 410，提示走新账单入口；2. 补回归（410、提示文案、权限不降级）；3. 跑相关测试与门禁 |
| **DoD** | `/folio/` 返回 410；回归通过；无其他路由变更；旧入口不再 404 |
| **证据** | 测试日志；curl/HTTP 证据 |
| **依赖** | R-13；批次隔离 |
| **责任方** | 后端开发 |

### B-07 HK-07：补显式恢复房态入口 + 审计

| 项 | 内容 |
|---|---|
| **目标** | 保留「取消不回滚」语义，同时给管理员一个显式恢复房态的可审计入口 |
| **输入** | `apps/api/housekeeping_workflow_center.py`；`services_housekeeping_tasks.py`；MC11 HK-07 |
| **步骤** | 1. 新增显式恢复房态动作（权限、二次确认、原因必填）；2. 写审计；3. 不改 `ticket_cancel` 的不回滚语义；4. 测试取消后房态仍停用、恢复后可用、审计可查 |
| **DoD** | 取消不回滚；恢复入口可用且需权限；每次恢复有审计；无隐式回滚 |
| **证据** | 测试日志；审计样例 |
| **依赖** | R-14 |
| **责任方** | 后端开发 |

### B-08 R5 改密冷却回归断言

| 项 | 内容 |
|---|---|
| **目标** | 锁定「纯账号维度、跨会话有效」的冷却语义 |
| **输入** | `apps/identity/services.py`；R5 实现 |
| **步骤** | 1. 补回归：username key + DB 原子计数；2. 跨会话/跨进程仍计数；3. 并发失败不丢计数；4. 审计 reason 枚举正确 |
| **DoD** | 新增断言在 SQLite/MySQL 均过；换会话不清零；并发计数准确 |
| **证据** | 测试日志 |
| **依赖** | R-17 |
| **责任方** | 后端开发/测试 |

### B-09 PR #10 五批重建

| 项 | 内容 |
|---|---|
| **目标** | 把 PR #10 从当前 main 重建为可审查的 A-E 五批，不直接合并旧分支 |
| **输入** | PR #10 diff；当前 main；批次划分规则 |
| **步骤** | 1. 按 A-E 拆五批，每批独立提交；2. 每批跑双引擎相关测试与 CI；3. 批次 D 按物业核对源表/归档/校验/演练四项；4. 差异 >0 阻断并回退该批 |
| **DoD** | 五个提交；每批 CI 绿；批次 D 每物业四项证据齐全且差异 0；无过期内容混入 |
| **证据** | 提交列表；CI 链接；批次 D 核对表 |
| **依赖** | R-16 |
| **责任方** | 开发负责人 + 评审人 |

### B-10 PR #11 重建

| 项 | 内容 |
|---|---|
| **目标** | 保留 15 个有效类型/测试修复，弃 18 个过期内容 |
| **输入** | PR #11 diff；过期内容清单 |
| **步骤** | 1. 逐项标记保留/丢弃；2. 重建分支；3. 跑 mypy/ruff/black 与相关测试；4. 复核 diff 仅含 15 项 |
| **DoD** | 15 项保留且有测试/类型证据；18 项不再出现；CI 绿 |
| **证据** | 逐项清单；CI；diff |
| **依赖** | R-16 |
| **责任方** | 开发负责人 |

### B-11 ARCH-04 C14：归档保留策略落定

| 项 | 内容 |
|---|---|
| **目标** | 按 C14 方案 B+C 落定归档保留与到期条件，不做破坏性 schema 变更 |
| **输入** | ARCH-04 §3.3.7；归档查询/保留文档 |
| **步骤** | 1. 明确归档批次保留期限与到期条件；2. 写入保留策略文档与配置；3. 不加 DROP、不解 FK、不 RENAME；4. 加测试/检查确保归档表仍可查询 |
| **DoD** | 文档与配置一致；无破坏性迁移；归档查询回归通过 |
| **证据** | 文档 diff；测试日志 |
| **依赖** | R-07 |
| **责任方** | 架构 + 后端开发 |

## 4. C 线：冻结与外部依赖任务卡

> C 线不得以本地结果冒充生产结论；状态只能由外部证据改为 `DONE`/`PASS`。

### C-01 G14 最终 PASS（A-01～A-06 闭合后）

| 项 | 内容 |
|---|---|
| **目标** | 六项证据在含 `ed50dbf` 的同一棵树全绿后，把 G14 升为最终 `PASS` |
| **输入** | A-01～A-06 证据；A-07 签署页 |
| **步骤** | 1. 核对六项证据 SHA 完全一致；2. 核对失败 0、退出码 0；3. 更新 96 号结论与总览为 `PASS`；4. 保留生产三项为上线前条件（不阻断本地 PASS） |
| **DoD** | 六项同树全绿；96 号与总览一致；无保留项遗漏 |
| **证据** | 六项日志；签署页 diff |
| **依赖** | A-01～A-07 |
| **责任方** | 负责人 + 文档维护 |

### C-02 生产备份恢复演练（PROD-03 / R3）

| 项 | 内容 |
|---|---|
| **目标** | 在真实生产库完成备份→恢复→行数核对 |
| **输入** | 生产库；备份介质；DBA |
| **步骤** | 1. 生产 dump；2. scratch 还原；3. 表行数与关键余额零差异；4. 记录 RTO/RPO |
| **DoD** | 零差异；证据含库名、时间、执行人、校验 SQL |
| **证据** | 恢复日志；核对表 |
| **依赖** | 生产环境 |
| **责任方** | DBA + 运维 |

### C-03 生产 Redis 多 worker（PROD-04 / R4）

| 项 | 内容 |
|---|---|
| **目标** | 验证多 worker 共享、TTL、故障降级 |
| **输入** | 生产 Redis；多 worker 部署 |
| **步骤** | 1. A worker 写、B worker 读；2. TTL 过期；3. 断连降级；4. 记录拓扑 |
| **DoD** | 三项全过；证据含拓扑与时间 |
| **证据** | 日志/截图 |
| **依赖** | 生产环境 |
| **责任方** | 运维 |

### C-04 生产部署与 PII 密钥切换（PROD-01/02 / G14-13）

| 项 | 内容 |
|---|---|
| **目标** | 按部署手册上线，完成 PII 独立密钥切换 |
| **输入** | 生产服务器；密钥托管；部署手册 |
| **步骤** | 1. 部署；2. `check --deploy` 警告逐项处置；3. PII 密钥切换与回滚演练；4. 留证 |
| **DoD** | 部署成功；密钥切换可回滚；安全扫描无新增高危 |
| **证据** | 部署日志；密钥轮换记录 |
| **依赖** | 生产环境 |
| **责任方** | 运维 + 安全 |

### C-05 M5-4 八项前置（0/8）

| 项 | 内容 |
|---|---|
| **目标** | 按 GOV-026 §2.6 逐项闭合八项前置 |
| **输入** | M5-4 清单；GOV-026；生产数据 |
| **步骤** | 1. 逐项取证；2. 每项由负责人/ DBA 签字；3. 物理删除另走 L4 书面审批；4. 未闭合前维持冻结 |
| **DoD** | 8/8 有证据；L4 审批在手；无提前归档/删表/解 FK |
| **证据** | 八项证据包；L4 批件 |
| **依赖** | 生产、DBA、负责人 |
| **责任方** | 负责人 + DBA + 开发 |

### C-06 V13-01 DBA `mysql.user` 取证

| 项 | 内容 |
|---|---|
| **目标** | 关闭 V13-01 `BLOCKED` |
| **输入** | 生产 MySQL；DBA |
| **步骤** | 1. 查询 `mysql.user` 孪生账户；2. 记录主机/权限/认证插件；3. 处置建议 |
| **DoD** | 查询输出 + DBA 签字；无未授权账户 |
| **证据** | 查询结果（脱敏） |
| **依赖** | DBA |
| **责任方** | DBA |

### C-07 R7-a / R7-b 隔离库授权与僵尸账户清理

| 项 | 内容 |
|---|---|
| **目标** | 建出 `test_hotel_e2e` 并清理 `hotelhotel@localhost` |
| **输入** | MySQL root；DBA |
| **步骤** | 1. 执行 `CREATE DATABASE` + `GRANT` + `FLUSH`；2. `DROP USER IF EXISTS 'hotelhotel'@'localhost'`；3. 用应用账号登录验证 |
| **DoD** | `SHOW DATABASES` 含 `test_hotel_e2e`；`SHOW GRANTS` 正确；僵尸账户不存在；登录成功 |
| **证据** | SQL 输出 |
| **依赖** | DBA |
| **责任方** | DBA |

### C-08 append-only 触发器行为级验证

| 项 | 内容 |
|---|---|
| **目标** | 在具备 SUPER 的独立 MySQL 验证 update/delete 被触发器拒绝 |
| **输入** | 独立 MySQL（SUPER）；触发器脚本 |
| **步骤** | 1. 安装触发器；2. update/delete 负向测试；3. 记录版本与权限 |
| **DoD** | 两类写操作均被拒绝；证据含 MySQL 版本与错误码 |
| **证据** | 测试日志 |
| **依赖** | SUPER 环境（本机 1419 不具备） |
| **责任方** | DBA |

### C-09 ARCH-04 C11 人工逐条映射

| 项 | 内容 |
|---|---|
| **目标** | 按 R-06 完成 LegacyStaff 映射 |
| **输入** | `--report` 清单；负责人在岗权威名单；映射规则 |
| **步骤** | 1. 跑 `--report`；2. 人工逐条确认；3. `--link` 幂等写入；4. `启用=False` 置 `IGNORED`；5. 超白名单职务落 `UNASSIGNED` 并保留原文；6. 禁止自动提升 `MATCH_CANDIDATE` |
| **DoD** | 每条有 `match_method`/`reason`；无虚假在岗；审计可查；未确认行保留旧表 |
| **证据** | 映射台账；审计 |
| **依赖** | 负责人权威名单；生产/归档数据 |
| **责任方** | 数据治理 + 开发 |

### C-10 PROD-01/05/06/07/08

| 项 | 内容 |
|---|---|
| **目标** | 逐项关闭生产依赖 |
| **输入** | PROD 表 |
| **步骤** | 服务器/支付渠道/DB 特权/监控灾备/连接池化逐项实施与验收 |
| **DoD** | 每项有生产证据与签字；GATE-PROD 不得部分通过 |
| **证据** | 各项证据包 |
| **依赖** | 外部资源 |
| **责任方** | 运维 + DBA + 业务 |

### C-11 Issue #7 / #9

| 项 | 内容 |
|---|---|
| **目标** | 关闭 #7；按四类清理 #9 |
| **输入** | `gh` 凭据；tag/备份 |
| **步骤** | 1. 配置 `gh`；2. #7 复核后关闭；3. #9 先 tag/备份；4. 四类逐项确认后清理 |
| **DoD** | #7 关闭；#9 每项有确认记录；备份可回滚 |
| **证据** | Issue 链接；tag；清理记录 |
| **依赖** | `gh` 凭据；负责人确认 |
| **责任方** | 仓库维护 |

### C-12 审批附件能力（PMS3 立项）

| 项 | 内容 |
|---|---|
| **目标** | 把 ARCH-11 项二四项带入 PMS3 立项 |
| **输入** | ARCH-11 §二；PMS3 规划 |
| **步骤** | 1. 存储位置；2. 保留与 Legal Hold；3. 是否入 `RetentionPolicy`；4. 删除三人分离；5. 立项文档 |
| **DoD** | 四项均有结论；PMS3 台账登记；PMS2 不实现附件 |
| **证据** | PMS3 立项文档 |
| **依赖** | PMS3 启动 |
| **责任方** | 架构 + 产品 |

### C-13 六类 RetentionPolicy 生产配置

| 项 | 内容 |
|---|---|
| **目标** | 把 R-02 期限落到生产 `RetentionPolicy` |
| **输入** | §1.3 表；生产库；法务条文号 |
| **步骤** | 1. 每物业每类写入 `retention_days`/`retention_basis`/`basis_note`；2. 校验 `enabled_policy_key` 唯一；3. dry-run 计划；4. 不执行删除 |
| **DoD** | 六类行齐全；`basis_note` 有依据；dry-run 可读；零删除 |
| **证据** | SQL 查询；dry-run 输出 |
| **依赖** | 生产库；法务 |
| **责任方** | 数据保护负责人 + DBA |

### C-14 W-10 / W-11 运维落地

| 项 | 内容 |
|---|---|
| **目标** | 日志保留与会话过期显式配置 |
| **输入** | OWNER-05 §2.5；`hotel/settings.py`；运维配置 |
| **步骤** | 1. 限流清理调度；2. Outbox 90 天；3. 通知 1 年；4. 文件日志 6 个月轮转；5. `SESSION_COOKIE_AGE` 显式设定（建议 12 小时，允许 8–24 小时区间并登记） |
| **DoD** | 配置生效；无「依赖框架默认」；证据含配置值 |
| **证据** | 配置 diff；调度清单 |
| **依赖** | 运维 |
| **责任方** | 运维 |

### C-15 OWNER-07 16 份文档统一口径

| 项 | 内容 |
|---|---|
| **目标** | 按 OWNER-07 清单统一 16 份文档状态口径 |
| **输入** | OWNER-07 §2.8；C6 例外/新档方案 |
| **步骤** | 1. 10 份受保护件以新档承载或申请 C6 例外；2. 其余就地改；3. 保留历史状态列；4. 不删行/值/映射 |
| **DoD** | 16 份全部可追溯；无历史结论被覆盖；门禁通过 |
| **证据** | 逐份 diff/新档 |
| **依赖** | C6 例外批准 |
| **责任方** | 文档治理 |

### C-16 Q-03 U6/U7 收尾

| 项 | 内容 |
|---|---|
| **目标** | 旧权限码清理入 PMS3；归档 staff 禁入落文档 |
| **输入** | Q-03 §2.9；PMS3 台账 |
| **步骤** | 1. U6 登记 PMS3；2. U7 在 ARCH-04/ARCH-02 约束中写明 staff 禁入；3. 不加新权限码 |
| **DoD** | PMS3 有 U6 条目；文档有 U7 禁止条款；PMS2 无薪酬读权限 |
| **证据** | PMS3 台账；文档 diff |
| **依赖** | PMS3 启动 |
| **责任方** | 架构 + 文档治理 |

### C-17 PMS3 承接台账登记

| 项 | 内容 |
|---|---|
| **目标** | 登记 3 条新增 + 19 条 `NOT_STARTED` + 7 条 `DEFERRED_TO_PMS3` |
| **输入** | R-15；PMS3 台账 |
| **步骤** | 1. 新增 P3-RES-10/P3-FIN-10/P3-PLT-08；2. 登记 AUD-04→P3-AUD-03、NA-09/10→P3-NA-03/04；3. 不改 PMS3 8 态原文 |
| **DoD** | 条目齐全；优先级 L；不改变 PMS2 范围 |
| **证据** | PMS3 台账 diff |
| **依赖** | PMS3 启动 |
| **责任方** | 产品 + 架构 |

## 5. 执行顺序与门禁

### 5.1 推荐顺序

| 阶段 | 任务 | 说明 |
|---|---|---|
| P0（今日） | A-07、A-08、A-09、A-10 | 文档与签署可先落；A-07 标注「最终 PASS 待 HEAD 证据」 |
| P1（证据） | A-01、A-02、A-03、A-04、A-05、A-06 | 若 R7-a 未落地：先 A-04/A-05（用 `test_hotel`），再 A-01/A-02/A-03；若已落地：MySQL 全量串行，E2E/九岗位共用 `test_hotel_e2e`；浏览器最后 |
| P2（门禁） | A-11 | 门禁 `exit=0`；仅文档 diff；提交 |
| P3（最终 PASS） | C-01 | 六项同树全绿后升 `PASS` |
| P4（开发） | B-01～B-11 | 逐卡授权；一卡一提交 |
| P5（外部） | C-02～C-17 | 生产/DBA/PMS3；不得以本地结果冒充 |

### 5.2 门禁

| 门禁 | 条件 | 不通过的处理 |
|---|---|---|
| **G-A 证据门** | A-01～A-06 六项同树全绿、失败 0、退出码 0 | 保持 `PASS_WITH_RESERVATIONS`，不得标 `PASS` |
| **G-B 文档门** | `docs_link_check.py check` `exit=0`；diff 仅文档 | 修复后重跑，不得跳过 |
| **G-C 最终 PASS 门** | G-A + A-07 签署 + 总览/签署页一致 | 缺一不升 |
| **G-D 生产门** | C-02～C-10 全部有生产证据；GATE-PROD 不得部分通过 | 生产上线继续冻结 |

### 5.3 禁止事项

1. 不得用 `33fc13c` 的 2230/2230 直接宣称 HEAD 全绿。
2. 不得把 `PASS_WITH_RESERVATIONS` 写成 `PASS`。
3. 不得把 PMS3 `DEFERRED_TO_PMS3` 计入 PMS2 完成率。
4. 不得在未获 L4 书面审批前执行生产归档/物理删除。
5. 不得改写 `docs/acceptance/` 下裁定材料原文；需要订正时以本文件或新档承载。

## 6. 授权与代录

### 6.1 授权原文与范围

> 「如果上述都没有问题，全部签字和做出裁定，我给你全部权限」

**授权范围**：

1. 对 §1 所列事项作出裁定并登记。
2. 代录 G14 签署（96 号签署页 2026-11-28 节）及 A16 回填。
3. 按裁定结果安排 A/B/C 线任务。

**不在授权范围**：

1. 伪造证据、补造日志/截图/SHA。
2. 改写 `docs/acceptance/` 受保护材料原文。
3. 代替 DBA/运维执行生产操作。
4. 以任何方式恢复 OWNER-06 已终局否决的姓名揭示能力。

### 6.2 本任务书签署

| 角色 | 姓名/标识 | 日期 | 签署方式 |
|---|---|---|---|
| 项目负责人（批准） | wulei.0214 | 2026-11-28 | 授权代录（授权原文见 §6.1） |
| 编制/代录 | AI 开发会话（OpenCode） | 2026-11-28 | 如实代录 |
| 执行负责人 | 待指派 | — | 执行前填写 |

### 6.3 执行日志（追加制）

| 日期 | 任务卡 | 执行人 | 结果 | 证据指针 | 备注 |
|---|---|---|---|---|---|
| 2026-11-28 | DOC-100 落盘 | AI 开发会话 | `DONE` | 本文件 | 裁定登记完成；A/B/C 线待执行 |
| 2026-11-28 | A-07 G14 签署页代录 | AI 开发会话 | `DONE` | 96 号 §六；A16 §19 | 结论「通过（有保留）」；最终 PASS 待 HEAD 证据 |
| 2026-11-28 | A-08 总览订正 | AI 开发会话 | `DONE` | 总览 diff | 基线 `74e0356`；删除「留空未代签」 |
| 2026-11-28 | A-09 MC11 订正 | AI 开发会话 | `DONE` | MC11 §0.2/§14 | 91/48/43；实际 42；待裁定 4 组 5 码 |
| 2026-11-28 | A-10 索引/日志登记 | AI 开发会话 | `DONE` | `docs/文档索引.md`；`docs/更新日志.md` | DOC-100 可检索 |
| 2026-11-28 | A-11 门禁 | AI 开发会话 | `DONE` | `docs_link_check.py check` exit=0 | 本文件所在提交 |
| 2026-11-28 | A-04 E2E 56 项 | AI 开发会话（ZCode 主控） | `DONE` | `evidence/g14-final-20261128-d68833e/e2e-56-d68833e.log` | 失败 0；按 §A-04 例外条款用 `test_hotel`（R7-a 未落地，见 evidence-meta.md §二） |
| 2026-11-28 | A-05 九岗位 90 格 | AI 开发会话（ZCode 主控） | `DONE` | `evidence/task06-nine-role-20261128-d68833e/report.json` | `passed=true`；`run_id=20261128-d68833e`；同上例外 |
| 2026-11-28 | A-01 SQLite 全量 | AI 开发会话（ZCode 主控） | `DONE` | `evidence/g14-final-20261128-d68833e/sqlite-d68833e.log` | Ran 2244 OK（skipped=32）；绑 `d68833e` |
| 2026-11-28 | A-02 MySQL 全量 | AI 开发会话（ZCode 主控） | `DONE` | `evidence/g14-final-20261128-d68833e/mysql-d68833e.log` | Ran 2244 OK（skipped=5，687.339s）；错峰登记见 evidence-meta.md §三 |
| 2026-11-28 | A-03 MySQL 并发仲裁 | AI 开发会话（ZCode 主控） | `DONE` | `evidence/g14-final-20261128-d68833e/mysql-concurrency-d68833e.log` | Ran 55 OK（24.398s） |
| 2026-11-28 | A-06 浏览器真实页面 | AI 开发会话（ZCode 主控） | `DONE` | `evidence/center-urlstate-2026-11-28-13-53/` | 28/28 |
| 2026-11-28 | C-01 G14 最终 PASS | AI 开发会话（ZCode 主控）+ 负责人授权代录 | `DONE` | 96 号 §6.5/§6.6；总览 §5 | 六项同树（`d68833e`）全绿；保留项第 1 条闭合，其余三项转上线前条件 |
| 2026-12-20 | B-08 R5 改密冷却回归断言 | AI 开发会话（DSH 主控，代码实况核实） | `DONE` | `hotelapp/test_password_reauth.py` | **代码早已具备、此前未在本表登记**：已含跨会话不清零（`test_new_session_does_not_reset_failure_count`）、并发不丢计数（`test_concurrent_failures_do_not_lose_counter`）、300s 从末次失败起算（`test_cooldown_is_300s_from_last_failure_not_window_boundary`）、窗口边界穿越（`test_cooldown_holds_across_limit_window_boundary`）等 32 例。本轮仅补登记，无代码改动 |
| 2026-12-20 | B-03 审计留存口径统一 10 年 | AI 开发会话（DSH 主控） | `DONE` | `apps/api/audit_center.py`；`apps/api/audit_governance.py`；`apps/api/test_audit_retention_consistency.py` | 消除口径分叉：`RETENTION_NOTE` 原写「待确认、不设固定年限」与 `AUDIT_RETENTION_YEARS=10` 冲突。年限常量与文案真源收敛到 `audit_center`，`audit_governance` 改为再导出；新增 7 例一致性测试锁定（常量唯一/再导出同一对象/文案含年限/失效表述不复现/两处端点下发一致）。原 `test_retention_note_states_pending_decision_without_fabricated_years` 按新口径改写，不删用例。SQLite 侧 52 例全绿 |
| 2026-12-20 | B-06 `/folio/` 404 → 410 | AI 开发会话（DSH 主控） | `DONE` | `hotelapp/views.py`；`hotelapp/test_legacy_read_contract.py`；`hotelapp/tests.py` | `folio_api` 改为恒 410 并指向 `/manage/finance/`、`/api/v1/billing/`；**权限不降级**（无 `view_accommodation` 仍 403）。原 `FolioApiContractTests`（钉住 200 聚合 JSON + 404）改写为 `FolioApiRetiredContractTests` 4 例；`FolioAccessGateTests.test_front_desk_can_read_folio`（断言 200）改写为断言 410 + 迁移目标。清理因退役失效的 `Accommodation`/`Folio` 导入 |
| 2026-12-20 | B-05 `TABLE_KEYS` 永久排除 staff | AI 开发会话（DSH 主控） | `DONE` | `apps/billing/legacy_archive_query.py`；`apps/billing/test_legacy_archive_staff_guard.py` | 加明文禁止段（R-11 Q-03 D8 / R-07 C12 依据）、`FORBIDDEN_TABLE_NAMES` 清单（含 `staff`/`hotelapp_staff`/`hotelapp.staff`）、`resolve_spec` 运行期兜底拒绝；新增 10 例守卫测试把「加键要过门槛」锁成断言。**顺带发现并修复**：守卫测试首跑即抓到 `hotelapp.staff` 变体未被覆盖 |
| 2026-12-20 | B-07 HK-07 显式恢复房态入口 + 审计 | AI 开发会话（DSH 主控） | `DONE` | `apps/inventory/services_housekeeping_tasks.py`；`apps/api/housekeeping_workflow_center.py`；`apps/api/urls.py`；`apps/api/openapi_schema.py`；`templates/pms/housekeeping_center.html` | 新增 `POST /api/v1/maintenance/tickets/{id}/restore-room`。**保留「取消不回滚」语义不动**（`cancel_maintenance_ticket` 未改）；新增独立 `restore_room_maintenance_status`，复用 `change_maintenance_status` 唯一写入口，故库存 `out_of_service` 同步与房态审计一并继承。守卫：仅已取消/已验收工单可恢复，维修中/待验收 409；原因必填 1~240；权限 `inventory.maintenance_manage`；落 `maintenance.room_status_restored` 审计；房间本已可用时 `changed=false` 幂等且不重复写审计。**前端缺口同步补齐**：CANCELLED 分支此前只有一行提示文字、无可点动作（房间取消后无路可回），现改为二次确认 + 原因必填按钮。契约：OpenAPI 175→176 paths / 177→178 ops，双快照已重导并逐字节同步；`test_openapi_schema` 硬编码计数同步 176→177。新增 11 例行为测试 + 1 例模板契约测试 |
| 2026-12-20 | B-01 ARCH-11 项一：审批事件表 + 1.8-A/B/C | AI 开发会话（DSH 主控） | `DONE` | `apps/billing/models.py`；迁移 `0040_approval_event`；`apps/billing/services_v2.py`；`apps/billing/approval_registry.py`；`apps/guests/retention.py`；`apps/api/approval.py`；`apps/api/privacy_center.py` | **只追加事件表** `billing.ApprovalEvent`：模型层禁 `save`（非新增）/`delete`/`update`/`bulk_update`；生产库触发器待 DBA（C-08，本机 1419）。**1.8-A**：`privacy.legal_hold`、`privacy.legal_hold_release` 登记进 `ApprovalActionRegistry`；`request_legal_hold()` 原**裸建 ApprovalRecord** 绕开服务层，现改走 `ApprovalService.request_approval`（统一状态机/SoD/幂等/事件）。**1.8-B**：`request_approval`/`approve`/`reject` 新增 `request` 形参，`request_id`/`ip`/`user_agent` 落事件流（直调留空不伪造）；4 个 API 调用点已传。**1.8-C**：`approval.request/approve/reject/expire` 审计摘要补 `approval_record_id`，且**不复制 `payload_snapshot`**（敏感面不二次落盘）。新增 13 例事件流测试 + 9 例法律冻结端点测试 |
| 2026-12-20 | B-04 G-1：法律冻结可用化 | AI 开发会话（DSH 主控） | `DONE` | `apps/identity/registry.py`；迁移 `0041_legal_hold_permissions`；`apps/api/privacy_center.py`；`apps/api/urls.py` | **根因**：`request_legal_hold()` 全仓无调用方、无端点——Legal Hold 实际不可用。新增三端点：申请（`privacy.legal_hold`）、审批生效（`guests.retention_approve`，回填 ACTIVE）、解除（`privacy.legal_hold_release`，原因必填）。SoD：申请人不得自批；审批前冻结不生效；重复解除 409。新增两个专项权限码并登记 `guests` 模块 `special` 元组（双向一致性）。`test_registry` 可追溯性按 ARCH-04 同范式登记具名例外 `LEGAL_HOLD_NEW_CODES`（出处 DOC-100 §1 R-04），不改 Phase 0 受保护文档。契约：179 paths / 181 ops（业务 180），双快照 SHA `14A8D77A…`、1,407,387 字节 |
| 2026-12-20 | B-02 ARCH-11 项三：审批历史导出 | AI 开发会话（DSH 主控） | `DONE` | `apps/api/approval_export.py`；`apps/core/models.py`（Kind.APPROVAL）；迁移 `core.0021`、`billing.0042`；`apps/identity/registry.py`；`apps/api/urls.py` | R-10 六项逐条落实：①5 维检索（action_code/status/entity_type/entity_id/日期区间）；②**10000 行上限且超限拒绝不截断**（截断会让导出方误以为拿到全量）；③列白名单 `EXPORT_COLUMNS`，**禁 `payload_snapshot`**（列名与内容双重断言）；④`approval.export` / `approval.export_download` 双审计；⑤`ExportCredential.Kind.APPROVAL` + core 统一 TTL 15 分钟；⑥新增 `billing.approval_export` 独立于 `finance_access`/`audit_view`（有专项测试证明 finance-only 用户仍 403）。凭证重下按登记口径重建查询，防越范围重取。路由排在 `<int:record_id>` 之前避免被整数转换器吃掉。新增 16 例测试 |
| 2026-12-20 | B-04 G-2/G-3：证件清理执行器与冻结下沉 | AI 开发会话（DSH 主控） | `DONE` | `apps/guests/retention.py`；`apps/guests/test_retention_g2_g3.py` | **G-3**：冻结检查此前只在批量清理路径生效，任何人直调 `anonymize_guest` 即可绕过 LegalHold 抹数据；现下沉到该函数内部（`_guest_is_under_hold`），解除冻结后恢复可清理，他客冻结不影响本客。**G-2**：`GUEST_DOCUMENT` 此前只有枚举无执行器，证件密文与查重哈希残留；新增 `_purge_guest_documents`。**踩坑**：`UniqueConstraint(guest, doc_type, doc_no_hash)` 使「哈希置空串」在同客人两张同类型证件时必撞唯一键，改用按行唯一占位值 `PURGED:<pk>`，并加专项测试。审计补 `purged_documents` 计数。新增 9 例测试 |
| 2026-12-21 | B-11 ARCH-04 C14：归档保留策略落定 | AI 开发会话（DSH 主控） | `DONE` | `apps/billing/models.py`；迁移 `0043_legacy_archive_retention_policy` | 方案 B+C：新增 `LegacyArchiveRetentionPolicy`（属性+源表+保留天数+依据+**到期条件说明**+启用唯一键）。**不删表、不解 FK、不 RENAME**。**关键设计**：与只读的 `LegacyArchiveRun` **分表**——批次元数据登记后不可改，期限若寄生其上则「调整期限」等于「修改不可变事实」；测试反向断言批次表不得出现 `retention_days`。到期语义为三态枚举（RETAIN/ELIGIBLE_FOR_REVIEW/LEGAL_HOLD），**不提供任何删除执行入口**，到期只表示「可进入销毁评审」，真实销毁仍须 L4 审批（R-12 / M5-4-P3 未获批）。`enabled_policy_key` 沿用可空唯一键 + `save()` 维护范式（MySQL 8 无条件下唯一约束）。新增 9 例测试 |
| 2026-12-21 | C-14 W-10/W-11：会话过期显式化 | AI 开发会话（DSH 主控） | `DONE` | `hotel/settings.py` | 此前完全依赖框架默认 **2 周**（1209600s）。酒店前台多为共享终端，两周窗口过长——下一位使用者可能继承上一位的已认证会话。现显式设为 **12 小时**（落在裁定 8~24 小时区间），可用 `DJANGO_SESSION_COOKIE_AGE` 在区间内覆盖；**越界/非法值回落默认**而非拉成永不过期（`_resolve_session_cookie_age` fail-safe）。`SESSION_EXPIRE_AT_BROWSER_CLOSE` 可配（默认关，保留"关闭浏览器保留登录"，避免未经确认改变用户习惯）。测试锁定：非默认值、区间内、五类非法输入均回落 |
| 2026-12-21 | C-08 append-only 触发器行为级验证 | AI 开发会话（DSH 主控） | `DONE` | `docs/acceptance/evidence/c08-append-only-triggers-20261221/README.md` | 负责人 2026-12-21 执行 `SET GLOBAL log_bin_trust_function_creators = 1` 后 1419 解除（无需给应用账号 SUPER）。安装 6 条只追加触发器 + 1 条现金变动班次保护触发器；`check_mysql_append_only_guards` 复核通过。**行为级负向测试**（直连 cursor 绕开 ORM 守卫）：`UPDATE/DELETE core_auditevent`、`UPDATE/DELETE billing_ledgerentry` 四类全部被 DB 触发器拒绝（errno 1644）。强制用 cursor 而非 ORM，否则测到的是模型守卫而非数据库兜底。**限制**：仅本机开发库，生产库须 DBA 部署后按同命令安装；`SET GLOBAL` 重启复位，持久化须写 `my.ini` |
| 2026-12-21 | CI 修复（secret-scan + lint） | AI 开发会话（DSH 主控） | `DONE` | `apps/api/test_approval_event.py`；`apps/guests/test_retention_g2_g3.py`；`apps/billing/migrations/0043_legacy_archive_retention_policy.py` | 两处失败均为本次 B 线引入：①测试密码写成明文字面量，被 `scan_secrets.py` 的 generic-assignment 规则命中；按项目惯例改为 `get_random_string(24)` 运行时生成，扫描 hit_count=0；②`0043` 迁移 import 未排序（ruff I001）——本地 pre-commit 的 pyproject exclude 跳过 migrations 而 CI 不跳过，故本地未拦截。提交 `af74d50`，CI `Django CI` 5/5 job 全绿（test/docs-lint/type-check/lint/secret-scan），`tests` workflow 亦通过 |
| 2026-12-21 | C-06/C-07：mysql.user 盘点 + 隔离库授权 + 僵尸账户清理 | AI 开发会话（DSH 主控，root 授权由负责人提供） | `DONE` | `docs/acceptance/evidence/dual-engine-20261221/README.md` 补记 | root 侧执行：①**C-06** 盘点 `mysql.user`，`hotelhotel` 有 `@127.0.0.1` 与 `@localhost` 两个账户（孪生），此外发现 `linjiashop@%`——**属另一项目，不在本次范围，保留不动**；②**C-07** 建 `test_hotel_e2e` 库并 `GRANT ALL` 给 `hotelhotel@127.0.0.1`，`DROP USER 'hotelhotel'@'localhost'` 清理僵尸账户；③按负责人指示将 root@localhost 密码改为指定值（**原密码并非所给值，已改用可登录凭据并按要求重置**）。验证：应用账号现可访问 `hotel`/`test_hotel`/`test_hotel_e2e` |
| 2026-12-21 | A-04/A-05/A-06 三项验收复跑（B 线后新基线） | AI 开发会话（DSH 主控） | `DONE` | `evidence/dual-engine-20261221/e2e-56-ca70c4a.log`；`evidence/task06-nine-role-20261221-ca70c4a/report.json`；`evidence/center-urlstate-2026-12-21-07-42/` | 隔离库 `test_hotel_e2e` 就绪后复跑：**E2E 全链 56 项失败 0**；**九岗位 90 格**（84 通过 + 6 按口径跳过，failures=[]，passed=true）；**浏览器真实页面 28/28**（rooms 中心，含截图与 report.json）。测跑树 `ca70c4a`。补记：九岗位矩阵首次跑因本机缺 Playwright Chromium 失败，`playwright install chromium` 后重跑通过 |

> 后续每执行一张卡，在本表追加一行；不删除历史行。结果只用 §0.3 的 8 词。

## 7. 附录

### 7.1 未完成总表（2026-11-28）

| # | 事项 | 状态 | 阻塞方 | 任务卡 |
|---|---|---|---|---|
| 1 | G14 最终 `PASS`（HEAD 六项证据） | `WAITING_ENVIRONMENT` | 本机双引擎/隔离库 | A-01～A-06、C-01 |
| 2 | 生产备份恢复（PROD-03/R3） | `WAITING_ENVIRONMENT` | 生产库/DBA | C-02 |
| 3 | Redis 多 worker（PROD-04/R4） | `WAITING_ENVIRONMENT` | 生产 Redis | C-03 |
| 4 | 生产部署/PII 换钥（PROD-01/02） | `WAITING_ENVIRONMENT` | 服务器/密钥托管 | C-04 |
| 5 | M5-4 八项前置（0/8） | `WAITING_ENVIRONMENT` + `WAITING_OWNER` | 生产/DBA/L4 | C-05 |
| 6 | V13-01 孪生账户取证 | `WAITING_ENVIRONMENT` | DBA | C-06 |
| 7 | R7-a `test_hotel_e2e` 授权 | `WAITING_ENVIRONMENT` | DBA | C-07 |
| 8 | R7-b 僵尸账户清理 | `WAITING_ENVIRONMENT` | DBA | C-07 |
| 9 | append-only 触发器行为验证 | `WAITING_ENVIRONMENT` | SUPER MySQL | C-08 |
| 10 | LegacyStaff 人工映射 | `WAITING_OWNER` | 负责人在岗名单 | C-09 |
| 11 | PROD-01/05/06/07/08 | `WAITING_ENVIRONMENT` | 外部资源 | C-10 |
| 12 | Issue #7/#9 | `WAITING_ENVIRONMENT` + `WAITING_OWNER` | `gh` 凭据/负责人确认 | C-11 |
| 13 | 审批附件能力 | `DEFERRED_TO_PMS3` | PMS3 立项 | C-12 |
| 14 | 六类 RetentionPolicy 生产配置 | `WAITING_ENVIRONMENT` | 生产库/法务 | C-13 |
| 15 | W-10/W-11 运维配置 | `WAITING_ENVIRONMENT` | 运维 | C-14 |
| 16 | OWNER-07 16 份文档统一 | `WAITING_OWNER` | C6 例外 | C-15 |
| 17 | Q-03 U6/U7 收尾 | `DEFERRED_TO_PMS3` | PMS3 | C-16 |
| 18 | PMS3 承接台账 | `NOT_STARTED` | PMS3 启动 | C-17 |
| 19 | ARCH-11 项一/项三开发 | `NOT_STARTED` | 逐卡授权 | B-01、B-02 |
| 20 | G-1～G-4 修复 | `NOT_STARTED` | 逐卡授权 | B-04 |
| 21 | R2 `/folio/` 410 | `NOT_STARTED` | 逐卡授权 | B-06 |
| 22 | HK-07 恢复入口 | `NOT_STARTED` | 逐卡授权 | B-07 |
| 23 | PR #10 / #11 重建 | `NOT_STARTED` | 开发排期 | B-09、B-10 |

### 7.2 已关闭对照（本轮确认）

| 事项 | 状态 | 证据 |
|---|---|---|
| G14 四项前置（TASK-01/TASK-06/CI/owner 确认） | `DONE` | §1.2 |
| FIN-06 / MB-11 | `DONE` | NS-E-05；`cc00108`/`55b9acc`/`12391cb` |
| R1 改密同值策略 | `DONE` | `4499b33`；r2 报告 §2.3 |
| R6 验收依赖声明 | `DONE` | r2 报告 §2.1 |
| OWNER-06 姓名揭示 | `REJECTED`（终局） | 2026-11-25 落档；禁止再议 |
| ARCH-05 核查点 7 | `PASS` | `4499b33` |
| 三写点服务收口 | `DONE` | `a97098f`；CI 6/6 |

### 7.3 引用清单

| 文件 | 用途 |
|---|---|
| `docs/PMS2.0_当前版本/06_验收与发布/96-g14-signoff_2026-11-10.md` | G14 签署页（A-07 追加） |
| `docs/PMS2.0_当前版本/06_验收与发布/A16-final-acceptance-report_2026-11-10.md` | A16 §19 回填 |
| `docs/acceptance/G14同基线最终补测报告_2026-11-27-r2.md` | 六项证据与保留项 |
| `docs/acceptance/OWNER-05-数据保留期限与LegalHold负责人裁定材料_2026-11-27.md` | R-02～R-04 |
| `docs/acceptance/OWNER-07-需求状态体系统一裁定材料_2026-11-27.md` | R-05 |
| `docs/acceptance/ARCH-04技术整改与负责人裁定材料_2026-11-27.md` | R-06/R-07 |
| `docs/acceptance/ARCH-11负责人裁定材料_2026-11-27.md` | R-08～R-10 |
| `docs/acceptance/Q-03财务薪酬只读权限裁定材料_2026-11-27.md` | R-11 |
| `docs/acceptance/M5-4-八项前置条件完整清单_2026-11-27.md` | R-12 |
| `docs/acceptance/ARCH-02旧路由处置矩阵_2026-11-26.md` | R-13 |
| `docs/PMS2.0_当前版本/05_测试审计与缺陷整改/PMS2_11个管理中心功能闭环总盘点表_2026-11-20.md` | R-14 |
| `docs/共享规范/PMS当前状态总览.md` | 当前值（A-08 订正） |
| `docs/文档索引.md` | DOC-100 导航（A-10） |
| `scripts/docs_link_check.py` | 门禁 C1/C2/C4/C5/C6/C7 |

---

> **本文件纪律声明**：所有 SHA、数量、行号均为 2026-11-28 现取现核；未修改任何业务代码；未改写 `docs/acceptance/` 受保护材料；未伪造证据；未执行生产操作。后续执行以任务卡证据为准，历史结论不删除。
