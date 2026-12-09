# Goldfish Review Report — Stage 8（Intermediate Zoom Out）

**Target:** `doc/case-library-autoupdate-service-plan-2026-12-08.md`（441 行）
**Mode:** REVIEW — 收敛与裁决
**裁定基线:** 当前工作区代码 + `doc/PRD-v5.1-edit.md`，不采信前序报告的转述
**用户目标（最终判断标准）:** 为现有 Threads 案例库增加自动更新机制——自动发现 dating 爆文、AI 判定、双周平衡约 100 条库存、人工可增删改兜底。

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-zoom-out` | completed |

## 前序发现核验

### Blocker 逐条核验

四份前序报告去重后共 33 个 Blocker。逐条以代码/文档复核，合并同源项后判定如下。

| # | 前序 Blocker（来源） | 裁定 | 证据 |
| --- | --- | --- | --- |
| 1 | 基线过期：称 `google_sheet_sync.py`/`read_live_library.py`/sync 调度“不存在”（Stage 5 B1、Stage 7 B3、Stage 9 B1/B7） | **confirmed** | `backend/app/services/google_sheet_sync.py` 630 行，`_sync_duet_five_tab_workbook` L251、`run_due_case_sheet_sync` L584；`scheduler.py` L229–243、L264 已挂载；`read_live_library.py` 存在。文档 §0 L34、§1.2 L65、§8.2 L393 与代码相反。 |
| 2 | AI 判定输出被现有同步丢弃（Stage 5 B2） | **confirmed** | 五页签新建案例 `assessment={}`（`google_sheet_sync.py` L389），只生成 1 个默认元素；更新分支不写五维/分类/AI 解释/时效。§1.1 L46、§6.4 L327 的“不用改表、直接对齐”不成立。 |
| 3 | `run_cl1_checks` 无“只跑 3–10 项”；同步不跑 CL-1；`仅AI初评` 映射缺失（Stage 5 B3） | **confirmed** | `admission.py` 签名 L121–128 无 skip/only，CL1-01 L137–146、CL1-02 L148–174 强制人工档位，`passed=len(failed_codes)==0` L340–347；`google_sheet_sync.py` L434 直接写 `cl1_passed=True` 且不 import `admission`。 |
| 4 | 合规矛盾被“已确认”改名而非消除（Stage 5 B4、Stage 7 B1） | **confirmed** | §0 L18“需要你决定”、§3.1 L146“主力，需你决定”、§10 L436“已确认（2026-12-08）”三处并存；正文无条款风险承担方、服务商被封止损或法务意见。 |
| 5 | “主判据=浏览量”在自动流程不可得（Stage 5 B5） | **confirmed** | §3.3 L165 写主判据浏览量，§0 L13–14 与 §1.3 L73–74 说明自动流程只有点赞；自动流程永走“备用判据”。 |
| 6 | 约 100 与“允许低于 100 / 95–100 验收”冲突（Stage 5 B6、Stage 6 C、Stage 9 B6） | **confirmed** | `config.py` L77 为 ceiling；PRD L771 称 106 条全部可用；§5.3 L274 允许低于 100、§8.2 L398/§8.3 L406 又写 95–100。首期空位 −6、无收敛规则（§5.2 L259、§5.4 L279）。 |
| 7 | “Sheet 唯一主库/只经 Sheet 交换”与雷达接口写、用量回写冲突（Stage 5 B7、Stage 7 接口 Major） | **confirmed** | §0 L7、§2 L120–123 对 §6.4 L330（雷达接口写 Sheet）与 L328（系统回写）；存在第二条 HTTP 通道与双写面。 |
| 8 | 多租户架构冲突（Stage 5 B8） | **overstated** | 模型本就 `SharedOrTenantScoped`（`models/case.py` L20、L66），`run_due_case_sheet_sync` L589–629 按 `case_sheet_sync:<ws>` 逐 workspace 同步、每 workspace 独立 Sheet URL（L103）。缺的是方案未写“单 workspace / 单 Sheet”边界（§0 L7、§2 L121），属 Major 文档缺口，非代码冲突。 |
| 9 | 独立服务 + 自带 PG/SQLite + APScheduler 属过度设计（Stage 5 B9） | **overstated** | 既有 `job_queue`、`BackgroundScheduler`（scheduler L246–344）、`llm_gateway`、`object_storage`、`mailer` 确实可复用，但 §8.1 L386 的凭据隔离是成立理由。应降为 Major：改为“独立 worker/容器复用现有 DB/队列”，而非整机拆分。 |
| 10 | 重复实现退役统计与用量回写，制造第三份数据源（Stage 5 B10） | **confirmed** | `get_case_maintenance_summary` 已在 `api/v1/cases.py` L176–221；`threads_publisher.py` 已写 `CaseUsageLog`。§1.1 L51–53 却另建 `SYSTEM USAGE` 页与 `case_usage_writeback`（§6.1 L295、§6.4 L328）。 |
| 11 | 同一决策同时标“待定”与“已确认”（Stage 7 B2） | **confirmed** | §0 L18 vs §5.3 L274 vs §10 L436，同一采集/合规决策两种状态并存。 |
| 12 | 缺备选方案评估（Stage 7 B4） | **confirmed** | §0–§7 仅在 §3.1 比较采集通道，未评估“扩展现有 sync / DB 主存 / 持续补充”等架构备选。 |
| 13 | `仅AI初评` 枚举未贯通，CASE-4 可被绕过（Stage 7 B5、Stage 9 B5） | **confirmed** | `google_sheet_sync.py` L387 只写“已确认/未确认”；`assembly.py` L246–250 兜底条件 `!= "仅AI初评"` 使“未确认”通过，L251 `if pr_candidates:` 为空时 `仅AI初评` 仍可能被选。§1.1 L54“不用改代码”为虚假保证。 |
| 14 | Google Sheet 写锁是伪互斥（Stage 7 B6） | **confirmed** | §6.3 L315 用单元格写锁；Sheets 无 CAS，人工编辑不遵守锁；`google_sheet_sync.py` L490–581 无任何读锁校验。裁定：**只废锁机制**，只读导出→DB 同步本身成立。 |
| 15 | §8 整节不满足 Zero-Decision（Stage 9 B2） | **overstated（仅实施闸门）** | 缺文件边界、DDL、测试计划属 implementation-readiness 缺陷，不构成高层设计错误。Stage 8 层面 §8 可整段后置，不改变“方案是否成立”的判断。 |
| 16 | 数据模型只有表名，缺字段/主键/索引（Stage 9 B3） | **confirmed** | §8.1 L382–385 仅列表名；“帖子短码”未定义归一化与跨通道对齐。属实施细节，非设计根因。 |
| 17 | 凭据/保护范围模型与现状不符（Stage 9 B4） | **confirmed** | 全仓无 `googleapiclient`/`gspread`/`service_account`/`google-auth`；`google_sheet_sync.py` 走匿名 `export?format=xlsx`（L85、L526–529）。“现有系统的服务账号”不存在（§8.1 L386、§6.2 L310）。 |
| 18 | M0/M1 里程碑前提过时（Stage 9 B7） | **confirmed** | M0 的“拿到 `read_live_library.py`”（§8.2 L393）文件已在库；`case_sheet_sync` 已存在且 `sync_interval_minutes` 默认 360（`google_sheet_sync.py` L108、L133），§6.4 L322“每小时一次”与 M1“1 小时内生效”默认不成立。 |
| 19 | §1.2“没有任何采集代码”（Stage 5 Major、Stage 7 B3 附带） | **refuted（按原文措辞）** | `hot_topics.py` 已做 Google Trends RSS L336、Wikimedia L113、自定义 RSS L245；`daily_autopilot.py` 已被调度（scheduler L221）。准确说法应为“没有 Threads 爆文计数采集”。 |

**计数：confirmed 15 / overstated 3 / refuted 1。**

### 根因合并（19 个核验项 → 5 个根因）

- **RC1 基线过期（代码事实）**：把已有 `google_sheet_sync`、`read_live_library`、`case_sheet_sync` 调度、`hot_topics` 当成“待新建”。映射 #1、#18，以及 #8 的“无边界声明”。
- **RC2 复用断言不成立（核心数据流断裂）**：五页签写 `assessment={}`、只产默认元素、丢弃五维/分类/AI 解释；`run_cl1_checks` 无 3–10 模式；同步从不写 `仅AI初评`；骨架过滤是软兜底。映射 #2、#3、#13、#16、#17。**这是唯一直接打穿用户目标“AI 判定入主库”的根因。**
- **RC3 “只经 Sheet + 写锁 + 双写”IPC 模型**：Sheets 无 CAS、人工不遵守锁、`SYSTEM USAGE` 回写与“立即触发”无机制。映射 #7、#10、#14。
- **RC4 库存语义错位**：把 ceiling=100 当目标库存，无 106→100 收敛，流入未知，验收 95–100 与“允许低于 100”互斥。映射 #6。
- **RC5 采集可行性/范围**：浏览量不可得却称“主判据”；A 通道定为主力而合规未决；无写凭据；单/多租户边界未写。映射 #4、#5、#9（凭据隔离理由）、#8。

### 过度外推（前序结论被高估）

- Stage 5 B9“独立服务属过度设计（Blocker）”→ 降为 **Major**：凭据隔离是有效理由，问题是“整机拆分”而非“任何隔离”。
- Stage 5/Stage 7“§6 同步整体不可用”→ 仅写锁与回写不可用；只读导出→DB 同步已成立（`google_sheet_sync.py` L490–581）。
- Stage 5 B8“多租户架构冲突（Blocker）”→ **Major**：workspace 逐表同步已存在（L589–629），缺的是边界声明。
- Stage 9 B2“§8 不满足 Zero-Decision（Blocker）”→ 仅 **实施闸门** 成立，设计闸门不成立。
- Stage 5“没有任何采集代码”→ 应改为“无 Threads 爆文采集”。

## 高层架构结论

**经得起四轮的（保留）：**

- Sheet 作人工工作台 + 单向下行只读导出→DB（已实现，应复用不重写；§0 L34、§6.4 L322 的“新建”表述错误）。
- 归档不改行、Case ID 永不复用（§5.1 L254）——与 `status` 模型一致。
- 时效型/常青型分治，不按 `post_date` 过期（§4.2 L210–212）——方向正确，但事件日期缺失时的兜底须改为进复核（前序 Stage 7 已列，不重复）。
- AI 输出对齐既有五维/元素模型（§4.1 L192–206）——**概念成立，但必须补同步契约**（RC2）。
- 退役候选复用 `get_case_maintenance_summary`（§1.1 L51；`api/v1/cases.py` L176–221）——成立。
- 新增页签不破坏 `validate()`（§6.1 L299）——已由 `read_live_library.py` L73–105 证实。

**必须放弃或降级的：**

- 独立服务 + 自带 PostgreSQL/SQLite + APScheduler（§8.1 L380）→ 落到现有 `job_queue` / `BackgroundScheduler` 的 job type，或独立 worker 复用现有 DB/队列。
- `SYNC STATE` 写锁 + 整本 Drive 快照 + “立即触发”（§6.3 L315–318、§6.4 L322）→ 单写者 + Google 版本历史 + 下一 tick 轮询。
- `SYSTEM USAGE` 回写作为必备链路（§6.1 L295、§6.4 L328）→ 退役数据取自现有 DB 汇总，回写可删。
- “主判据=浏览量”（§3.3 L165）→ 降为质量标注，点赞是唯一自动闸门。
- 双模型/双提示置信度、候选池作为第二真相源 → 后置。

**一句话裁决：** 方案的“目标与数据模型”成立，“用独立服务 + Sheet 当 IPC + 自动执行”的高层架构不成立；真正阻断用户目标的是 RC2（AI 判定进不了主库），不是实现细节。

## 发现（Blocker → Major → Nit）

以下为 Stage 8 新增或需单列裁决的发现，不重复前序已确认细节。

### RC2 是设计层唯一未被消解的真 Blocker — 严重度: Blocker
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** §1.1 L46、L54；§4.1 L192–206；§6.4 L327；§8.2 M1 L394
* **Discrepancy Description:** 前序已确认“五维/分类/元素被同步丢弃、`仅AI初评` 不落库、CL-1 无 3–10 模式、骨架过滤为软兜底”。这四点在 Stage 8 合并为同一根因：方案假设“AI 输出对齐现有格式、现有系统不用改表”，而代码事实相反。其余 Blockers 多可用降级、后置或重写文档消解，只有这一条直接决定“AI 判定的爆文能不能进案例库并成为可用骨架”。
* **Recommendation:** 把“同步契约”列为开工第一步（见最小路径第 2 步），并在方案中删除“不用改表/不用改代码”的断言。

### `validate()` 不可“移植”，数据形状不兼容 — 严重度: Major（NEW）
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** §6.4 L323；§8.2 M1 L394；对照 `read_live_library.py` L67–71、L80 与 `google_sheet_sync.py` L195–225
* **Discrepancy Description:** 前序建议“将 `validate()` 移植进 `google_sheet_sync`”，但 `validate/ids_for` 吃 `{'rows':[{'row','cells'}]}`，而 `_read_all_xlsx_sheets_safe` 返回 `list[list[str]]`。直接复用会抛错，M1 工作量被低估。文档未给校验数据结构的适配层。
* **Recommendation:** 明确“按 `list[list[str]]` 重写校验”或加适配层；把“缺页签、重复编号、跨表编号不一致”三类用例写入 M1 测试。

### 8 行卡片窗口会静默丢弃人工反馈层 — 严重度: Major（NEW）
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** §6.1 L289；§4.1 L206；对照 `google_sheet_sync.py` L280、L297、L387
* **Discrepancy Description:** `_sync_duet_five_tab_workbook` 扫描 `range(i+1, min(i+9, n))` 找“AI 初评/人工”层。§6.1 L289 要求“新卡片按现有多行卡片模板追加”，一旦 AI 卡片行数超 8 或含空行，人工层被漏读 → `has_human_review=False` → 落“未确认”。与“人工补完五维改已确认”直接冲突。
* **Recommendation:** 卡片行窗口改为按模板结构定界（主键/分隔行），不按固定 8 行；补“超长卡片/空行”回归测试。

### 状态按子串解析，未知状态静默复活为可用 — 严重度: Major（NEW）
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** §5.1 L247–254；§6.4 L325；对照 `google_sheet_sync.py` L309–315
* **Discrepancy Description:** `mgmt` 解析只认“归档/候选”，其余一律 `ADMITTED`。方案依赖人工在 Sheet 填中文状态；任一错字或新状态词会把已归档案例静默恢复为可用，直接破坏 §5.1 的库存与退役控制。
* **Recommendation:** 状态改为受控枚举 + 未知值拒绝导入并报警；补“未知状态不得改变现有状态”的测试。

### 独立服务/多租户两项前序 Blocker 降级为设计选择 — 严重度: Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** §8.1 L380–387；§2 L121；§7.2 L355–365
* **Discrepancy Description:** 独立部署与单 Sheet 假设不是正确性错误，而是未声明边界 + 未复用既有基础设施。文档既未写“单 workspace/单 Sheet”，又用凭据隔离为独立服务辩护，导致读者无法判断多租户下 RULES/平衡运行/用量是否互相污染。
* **Recommendation:** 在小节开头写死“单 workspace、单 Sheet、单平衡器”或声明多租户分区方案；独立服务改为“独立 worker/容器复用现有 DB/队列/LLM 网关”。

### 前序“移植 validate”与“重写 §8”两条建议需合并 — 严重度: Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** Stage 5 与 Stage 9 的 M1 建议
* **Discrepancy Description:** 两条建议不矛盾：同步层硬化现有 `google_sheet_sync` 是真最小；雷达服务层的 DDL/文件边界只在决定自建时才需要。并列会误导执行者同时做两件粒度不同的事。
* **Recommendation:** 先“硬化 sync + 人工提交”，雷达整体后置；DDL/§8 重写等到第 2–5 步被证明后再做。

## 推荐的最小可行路径（按用户目标排序，最多 6 步）

1. **重写 §1 基线**：以当前仓库列“已有/需补/需改”；写死“单 workspace / 单 Sheet”；确认工作簿 owner 与服务账号归属（当前无写凭据）。对应 RC1、RC5。
2. **把同步契约做实**：硬化 `google_sheet_sync`——AI 卡片列映射进 `assessment`/元素（不写 `{}`）、新增 `仅AI初评` 映射、给 `run_cl1_checks` 加 AI 子集模式、校验前置、单事务。对应 RC2。这是唯一必须在“发现”之前完成的步骤。
3. **先人工通道 + 3 天探针**：人工提交/贴链接 + 补录指标先跑，量出“每两周达标条数”，再决定是否上 A 通道。对应 RC5。
4. **AI 判定落为现有 job**：用 `job_queue` + `llm_gateway`，单模型 + 确定性信号，只写 AI INBOX，不建独立服务与独立 DB。对应 RC3。
5. **库存对账用现成汇总**：复用 `get_case_maintenance_summary`，定义 106→100 收敛与硬/软规则，只出变更方案、人工批。对应 RC4。
6. **后置**：独立服务、写锁、快照回滚、Drive 存档、双模型、多页签控制面——等第 2–5 步被证明后再评估。

## False compromise 检查

**存在假妥协（5 处）：**

1. **“保持约 100” vs “允许低于 100、<80 报警” vs M4“95–100”** —— §0 L7 / §5.3 L274 / §8.2 L398 / §8.3 L406 / §10.3 L438。流入不足时按 §5.3 合法的结果就是 <95，M4 验收不可判定，两个约束不能同时成立。
2. **“只经 Google Sheet 交换” vs “通过案例雷达的接口写进 Sheet” vs “用量回写”** —— §0 L7、§2 L120–123 对 §6.4 L330 与 L328。存在第二条 HTTP 通道，“单一接口”声明不可信。
3. **“AI 自动执行高置信度” vs “9 小时否决窗口” vs “≤15 条/期”** —— §4.3 L222–237（9 类必进复核）、§8.3 L405（≤15 无测算）、§2 L132–136（09:00–18:00 单人），首期还叠加 106 条补判。人工兜底未吸收负载。
4. **“主判据=浏览量” vs “自动流程只有点赞”** —— §3.3 L165–166 对 §0 L13–14。自动流程永走“备用”，主判据名不副实。
5. **“仅AI初评 自动不当 PR 骨架、不用改代码”** —— §1.1 L54、§4.1 L206。`assembly.py` L246–250 为软兜底且“未确认”通过；`google_sheet_sync.py` L387 从不写“仅AI初评”。这是虚假保证，不是可接受的折中。

**结论：** 不能用“影子运行/已确认/人工兜底”把上述冲突封口；第 2 步的同步契约与第 5 步的库存语义必须先在文档里二选一，再谈自动执行。
