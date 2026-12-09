# Goldfish Review Report — Stage 5（Initial Zoom Out Review）

**Target:** doc/case-library-autoupdate-service-plan-2026-12-08.md（441 行）
**评审基线:** 当前工作区代码 + `doc/PRD-v5.1-edit.md`
**评审目标（用户判断标准）:** 为现有 Threads 案例库增加"自动更新机制"——自动发现 dating 爆文、AI 判定、双周平衡保持约 100 条库存、人工可增删改兜底。评审判断方案是否真正达成该目的，而非文档写得多好。

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-zoom-out` | completed |
| `egm-inventive-catalyst` | completed |

## 发现（Blocker → Major → Nit）

### 基线失实：现有 Google Sheet 同步与 `read_live_library.py` 已存在，方案却称"Zip 里没有" — 严重度: Blocker
* **Reviewer Lens:** zoom-out + inventive-catalyst
* **Affected Scope:** §0 L34；§1.2 L65；§8.2 L393（M0/M1）
* **Discrepancy Description:** 方案称"定时从 Sheet 同步案例（Zip 里目前还没有这段代码）""Zip 里没有这个读取器，也没有任何 Google Sheet 代码"。实际 `backend/app/services/google_sheet_sync.py` 已有 629 行（五页签解析、只读增量 upsert、配置读写），`backend/app/services/scheduler.py` L229/L264 已挂载 `run_case_sheet_sync_job`，`backend/app/api/v1/cases.py` L372–418 已有配置/立即同步接口；`doc/Duet-Threads-2026-11-25/.../scripts/read_live_library.py` 也存在且 `validate()` 已做五页签与三表编号一致性校验。方案把"已有同步器"当"待新建"，把 PRD 指定复用的读取器当"待获取"。
* **Rationale & Recommendation:** 这直接导致范围、工期、验收全部失真，"只改两处"的结论不成立。应以当前仓库重建基线：把 M1 改为"硬化现有 `google_sheet_sync.py` 的差距清单"（CASE-1 校验、事务性保护、AI 字段映射、用量回写取舍），删除 M0"拿到 `read_live_library.py`"的无效任务，复用 `validate()` 作为同步前置门，不要新建第二个同步器。

### AI 判定输出无法经现有 Sheet 同步进入数据库（五维/分类/元素/解释被丢弃） — 严重度: Blocker
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §1.1 L46；§4.1 L192–206；§6.4 L327
* **Discrepancy Description:** 方案假定"AI 判定输出直接对齐主库格式，现有系统不用改表"。实际五页签同步器创建案例时写 `assessment={}` 且只生成 1 个默认元素；更新分支只同步 title/url/author/status/首帖/植入说明，不写五维、A–F 分类、AI 解释、时效类型。`case_importer.py` 的 `HEADER_ALIASES` 也只有 form/valence/usage_scope/carrier/insertion 等基础字段。也就是说，AI 在 Sheet 里产出的核心判定结果会被同步过程丢弃，DB 里只剩标题、链接、作者和一条默认元素——本方案最关键的"AI 判定→Sheet→现有库"链路实际不通。
* **Rationale & Recommendation:** 先定义版本化的 Sheet 卡片契约（五维 AI/人工三层、分类、元素、时效、置信度），再扩展解析器；或让雷达直接调用现有导入接口传结构化 JSON。补契约测试：写入一条 AI 案例后，DB 中五维、元素、时效字段逐项可比。

### CL-1 "只跑第 3–10 项"不存在；现有同步根本不跑 CL-1，"仅AI初评"映射缺失 — 严重度: Blocker
* **Reviewer Lens:** zoom-out + inventive-catalyst
* **Affected Scope:** §1.1 L48、L54；§4.1 L206；§6.4 L327
* **Discrepancy Description:** `admission.py` 的 `run_cl1_checks` 固定执行 10 项，`passed = len(failed_codes)==0`，没有"只跑 3–10"的参数；CL1-02 要求五维人工档位、CL1-08 对"主体"案例要求 adaptation="好"，AI 案例必然失败。而现有 `google_sheet_sync.py` 的 `GOOGLE_SHEET_SYNC` 审计直接写 `cl1_passed=True`，根本不调用 `run_cl1_checks`；同步链路也没有"来源=AI→human_confirmation=仅AI初评"的映射规则（只有 `has_human_review` 决定已确认/未确认）。若不补映射，AI 新案例可能以"未确认"入库；而 `assembly.py` 只在 fallback 里排除 `仅AI初评`，极端情况下（库里只剩 AI 案例）PR 骨架仍可能选中它。
* **Rationale & Recommendation:** 增加显式 AI 准入模式（`mode="ai_initial"`，跳过 1–2 项并记录原因、真实返回 3–10 子集结果），禁止写假的 `cl1_passed=True`；同步映射显式把"来源=AI 且无人工反馈"写成"仅AI初评"；若要 CASE-4 成为硬保证，PR 模式改为硬过滤并补"库内只剩 AI 案例"边界测试。

### 合规矛盾被"已确认"重新命名而非消除 — 严重度: Blocker
* **Reviewer Lens:** zoom-out + inventive-catalyst
* **Affected Scope:** §0 L16–18；§3.1 L146；§10 L436
* **Discrepancy Description:** PRD 原则 5 约束的是"是否违反 ToS"，不是"是否涉及运营账号"。方案把"第三方读取未登录公开页面"改写成"研究用途、独立服务、不涉及运营账号"，并据此声称与原则 5 相容，还用"已确认（2026-12-08）"关闭问题；但文档没有任何证据说明谁承担条款风险、服务商被封时如何止损，也没有"风险主要在服务商一侧"这一判断的依据——使用方同样受 Meta 条款约束。
* **Rationale & Recommendation:** 把 B 人工提交（唯一能拿到浏览量、风险最低）设为"爆文认定"主通道；A 第三方只做低成本发现与点赞预筛；C 官方搜索只做发现。若坚持 A 为主，必须在 PRD 层显式记录"接受 ToS 风险 + 法务意见 + 服务商被封的降级方案"，而不是修改原则 5 的适用范围措辞。

### "主判据=浏览量"在自动流程中不可得，两个判据不可比 — 严重度: Blocker
* **Reviewer Lens:** inventive-catalyst
* **Affected Scope:** §0 L11–14；§3.3 L165–166
* **Discrepancy Description:** 自动流程唯一可用的判据只有点赞，却仍把浏览量写成"主判据（拿得到时，目前只来自人工补录）"。这造成两条不可比的入库路径：5,000 赞（无浏览量）与 350,000 浏览（可能仅 4,000 赞）都算达标；300k/5k 阈值也没有任何推导，所谓"主判据"名不副实。
* **Rationale & Recommendation:** 二选一，不能并行：要么把闸门统一为粉丝归一化的互动速度（点赞/粉丝比 + 增速 + 绝对下限），浏览量降为质量标注；要么把"带截图的人工补录浏览量"作为唯一正式认定，A 只负责发现。阈值需重新校准。

### 目标"约 100 条"与"流入未知/允许低于 100"冲突，验收"95–100"不可达 — 严重度: Blocker
* **Reviewer Lens:** zoom-out + inventive-catalyst
* **Affected Scope:** §0 L7、L20；§5.2 L260；§5.3 L272–275；§8.3 L406；§10 第 3 条
* **Discrepancy Description:** `config.py` 的 `active_case_capacity_limit=100` 是上限；PRD 也写"可用案例上限 100，目前 106 条全部可用"。方案把"上限"当"目标库存"，同时 §5.3 明确允许低于 100、低于 80 才报警，于是 M4 验收"95–100"在流入不足时根本不可达。更严重的是初始 106 条全部 `ADMITTED`，方案没有定义 106→100 的收敛规则，而 001–100 是人工确认案例、按 §4.3 又要进复核，不能自动退役，首轮很可能一条都不减。用"影子运行"把"每两周到底能找到多少"推迟到开发后测量，也没确认任何数量。
* **Rationale & Recommendation:** 明确 100 为 ceiling，成功标准改为"无形式低于最低库存 + 无案例超闲置/时效阈值"，库存只作观测值；开发前先做 3 天真实数据探针再决定是否投入；给出确定性首轮收敛规则（优先退役 101–106 低表现者，或明确接受 106 并下一轮自然收敛）。

### "Sheet 唯一主库"与现有系统写操作/雷达代理写 Sheet 制造双写与单点依赖 — 严重度: Blocker
* **Reviewer Lens:** inventive-catalyst
* **Affected Scope:** §0 L7；§1.2 L64；§6.4 L330；§2 L120
* **Discrepancy Description:** 一边说"只通过 Sheet 交换数据"，一边允许前端"通过案例雷达的接口写进 Sheet"——引入 HTTP 耦合与雷达单点；现有系统已有 `case:admit/case:archive/case:write` 权限与 `CaseAdmissionAudit`，全部改为 Sheet 后 RBAC 与审计链被绕开。同时"平衡完成立即触发同步"要求雷达调用现有系统接口，与"雷达不连现有系统"直接矛盾。品牌包/人设/枚举也需要从现有系统流向雷达，不是 Sheet 能覆盖的。
* **Rationale & Recommendation:** 强制二选一、消除双写。A) Sheet 为唯一写面：系统写端点改显式只读/409，所有编辑在 Sheet；或 B) DB 为唯一主：Sheet 仅作导入/导出视图。不要保留"雷达代理写"的第三条路。立即触发改为版本指针/无数据通知，由现有系统在下一 tick 自行拉取。

### 多租户架构冲突：单 Sheet、单平衡器 vs workspace/tenant 作用域 — 严重度: Blocker
* **Reviewer Lens:** inventive-catalyst
* **Affected Scope:** §0 L7；§2 L121；§6.1 页签；§7.2 权限表
* **Discrepancy Description:** 现有 `ReferenceCase/CaseElement` 是 `SharedOrTenantScoped`，`CaseUsageLog/CaseAdmissionAudit` 是 `TenantScoped`，`google_sheet_sync.py` 按 `case_sheet_sync:<workspace_id>` 循环同步，`Brand` 也是 `TenantScoped`。方案却假设"一个团队、一个 Sheet、一个平衡器、一个 100 条库"，多 workspace 下 RULES/候选/平衡运行/用量会互相污染。现有多租户 SaaS（提交 a1191a8）与该假设冲突。
* **Rationale & Recommendation:** 明确雷达是"单租户独立部署"还是"多租户服务"。若多租户，每个 workspace 一套 Sheet + 一套运行编号，雷达 DB 按 tenant/workspace 分区，RULES 页按 workspace 版本化；若只服务单一 Duet 工作区，必须在方案里写死边界。

### 独立服务 + 自有 PostgreSQL/SQLite + FastAPI + APScheduler 属于过度设计 — 严重度: Blocker
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §2 总体架构；§8.1 L380–387
* **Discrepancy Description:** 现有系统已有 `scheduler.py`（选主、周期任务）、`job_queue.py`（持久化任务）、`workers/runner.py`、docker compose、`llm_gateway`（用量与预算）、`object_storage.py`、`mailer.py`、`PlatformSetting`、审计日志。案例雷达是每天几次、每两周一次的批处理，不需要独立部署、独立数据库、独立 API。正因为"不连现有 DB"，才被迫用 Sheet 做 IPC、自建用量回写，把复杂度自己放大。
* **Rationale & Recommendation:** 以实现为现有应用的 job type（`case_radar_collect/judge/balance`）落地，复用现有 worker/scheduler/LLM/存储/通知；若担心凭据隔离，做独立 worker 容器即可，不需要独立服务与独立数据库。

### 重复实现既有退役统计与用量回写，制造第三份数据源 — 严重度: Blocker
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §1.1 L51–53；§5.1；§6.4 L328
* **Discrepancy Description:** 现有 `GET /cases/maintenance/summary` 已从 DB 算出"用满 5 次、元素累计打回 ≥3、观众质疑 ≥2"的退役候选，`ElementFeedback` 已有发帖级指标，`threads_publisher.py` 已写 `CaseUsageLog`。方案却另建 `SYSTEM USAGE` 页、`case_usage_writeback` 任务并在雷达内重实现退役规则。结果是 DB、Sheet 用量页、雷达候选库三处状态，任一漂移都会让退役判断失真；回写还需给现有系统新增 Google 写权限，与 §8.1"凭据完全分开"冲突。
* **Rationale & Recommendation:** 退役统计留在现有系统，雷达通过只读 API/服务函数获取（可把 `get_case_maintenance_summary` 抽成服务函数复用）；删除 `SYSTEM USAGE` 回写链路，或改为现有系统单向导出到独立文件供雷达消费。

---

### 采集频率与成本估算自相矛盾（低估约 3–6 倍） — 严重度: Major
* **Reviewer Lens:** zoom-out + inventive-catalyst
* **Affected Scope:** §2 L129；§3.2 L157；§8.4 L413
* **Discrepancy Description:** §2 说"每 4 小时采集新帖"（6 次/日），§8.4 成本却按"每天各查 2 次"算。按实际：20 词 × 2 排序 × 6 次/日 × 50 条 ≈ 1.2 万条/日 ≈ 36 万条/月，与"6–8 万条/月、200–300 美元"差 3 倍以上；97 个作者观察名单的轮询完全没算。按 $3.6/1000 条约 $1,300/月。
* **Rationale & Recommendation:** 按调度表重算成本，或明确降为 2 次/日并接受发现延迟；作者名单分热度分桶低频轮询；用增量游标只查上次之后的新帖。成本模型必须与调度表一致。

### 48 小时判定与 4 小时发现 + 6 小时采样存在系统性漏检 — 严重度: Major
* **Reviewer Lens:** inventive-catalyst
* **Affected Scope:** §2 L129–130；§3.3 L169–173
* **Discrepancy Description:** 帖子若 44 小时才被首次发现只剩一次采样；若 50 小时才发现已在窗口外，即使 40 小时就达标也被丢弃。影子运行测到的"真实流入"会系统性偏低。另外首次"有潜力"就进 48 小时跟踪、每帖最多 8 次取数，在流入未知时会放大调用成本。
* **Rationale & Recommendation:** 按"帖龄"而非"发现时刻"评估——对首次观测已过 48 小时的帖子回取 48 小时附近第一个快照；固定"发帖后 48±6 小时"窗口；只跟踪"6 小时内接近门槛"的 Top-N，其余单次快照。

### 候选池有效期自相矛盾（14 天 vs 28 天），且无清理任务 — 严重度: Major
* **Reviewer Lens:** zoom-out + inventive-catalyst
* **Affected Scope:** §4.3 L237；§5.2 L260
* **Discrepancy Description:** §4.3 说候选在池里放 28 天过期，§5.2 说候选池只放"最近 14 天判为适合"的爆文。一个刚过双周窗口的候选可能在第 14 天被"最近 14 天"排除，却要第 28 天才过期，导致既不在排序池也不过期；也没有定义过期清理由哪个任务执行。
* **Rationale & Recommendation:** 统一为"有效期 28 天；每期排序取最近 14 天但保留 28 天供下期复用"，在变更记录标注"本期是否参与排序"，清理挂到现有 scheduler。

### 归档规则优先级冲突（原帖失效自动归档 vs 人工锁定/确认进复核） — 严重度: Major
* **Reviewer Lens:** inventive-catalyst
* **Affected Scope:** §5.1 L250–252；§4.3 L233
* **Discrepancy Description:** 一条 001–100 人工确认案例原帖被删时，按 §5.1 应自动归档、按 §4.3 应进复核；一条"人工锁定"案例原帖失效时，"原帖失效自动归档"与"人工锁定不自动归档"直接对撞。
* **Rationale & Recommendation:** 定义优先级"人工锁定 > 人工确认 > 硬规则"；原帖失效只标记"证据不可用/退出主体池"，不改归档状态。需新增"降级/不可用"状态与检索过滤。

### 人工确认的 001–100 实际被冻结，自动平衡只能 churn AI 案例 — 严重度: Major
* **Reviewer Lens:** inventive-catalyst
* **Affected Scope:** §5.1 L251；§4.3 L233；§5.2 L267
* **Discrepancy Description:** 替换排除"非人工确认"、归档人工确认又要复核，结果是 100 条人工精选永远不动，新 AI 案例只能在 101+ 之间互相替换。方案声称"自动更新"，实际更新不到用户最想更新的旧库。
* **Rationale & Recommendation:** 对人工确认案例引入"软退役"（降级为仅结构/辅助/评论入口，退出主体骨架池但保留行与编号），表现持续差的再走人工归档；检索与装配逻辑需识别"降级"状态。

### "按分数填空位 + 保证各形式最低库存"是多约束装箱，贪心会无解 — 严重度: Major
* **Reviewer Lens:** inventive-catalyst
* **Affected Scope:** §5.2 L264–268
* **Discrepancy Description:** 先按综合分排序再填空位，同时要满足"聊天截图≥8、提问≥12、其他形式最低库存"。高分候选可能集中在某一形式，贪心填完后剩余形式无候选可补，即使存在可行解也会失败。
* **Rationale & Recommendation:** 两阶段——先按各形式最低库存做约束满足/最小费用流，再按综合分填剩余空位；无解时显式降级并报警；校验"最低库存之和 > 100"的配置错误。

### 用 Google Sheet 单元格当写锁不可靠；现有 sync 根本不检查锁 — 严重度: Major
* **Reviewer Lens:** zoom-out + inventive-catalyst
* **Affected Scope:** §6.3 L315；§6.1 L287–299；§7.3
* **Discrepancy Description:** Sheets 没有原子 CAS/租约/fencing，写入方崩溃会死锁，两个写入者可能同时读到"未加锁"；现有 `google_sheet_sync.py` 只读导出 URL、根本不检查锁，方案"现有系统读之前检查锁"在实际代码里不存在。叠加 5 个新页签、列归属矩阵、整本快照、写后自检，复杂度与脆弱性过高；Google Sheets 自带版本历史，整本 Drive 快照是重复建设。
* **Rationale & Recommendation:** 改成单一写入者模型（雷达只追加 AI INBOX，人工只改决定列，合并/入库由一个进程完成）；用"不可变快照 + 当前版本指针"替代单元格写锁与整本快照回滚；锁/回滚优先用 Google 版本历史 + `CaseAdmissionAudit`。

### 回滚只覆盖 Sheet 不覆盖 DB/审计；现有 sync 非事务性 — 严重度: Major
* **Reviewer Lens:** zoom-out + inventive-catalyst
* **Affected Scope:** §6.3 L317–318；§6.4 L323、L326
* **Discrepancy Description:** `_sync_duet_five_tab_workbook` 对每条案例 try/except，失败只 `skipped += 1`，最后统一 `db.commit()`，没有 savepoint 或全量回滚；结构损坏时可能部分更新后提交，无法保证"保留上一次的库"。回滚 Sheet 不会回滚已写入 `ReferenceCase/CaseElement/CaseAdmissionAudit` 的本地变更。现有同步也只用"存在 Sheet1 + CASE MANAGEMENT"判格式，不校验五页签齐全与三表编号一致（那正是 `read_live_library.validate()` 的能力，但没被调用）。
* **Rationale & Recommendation:** 同步改为"先全量解析校验，再在一个事务内 upsert"，解析失败不写库，或用 savepoint 按案例回滚；回滚按"结构版本号 + 幂等 upsert"重放；让现有同步调用/移植 `validate()`；M1 验收改为可执行的故障注入测试。

### 新字段放 `assessment` JSON"不用迁移"不成立 — 严重度: Major
* **Reviewer Lens:** inventive-catalyst + zoom-out
* **Affected Scope:** §6.4 L332
* **Discrepancy Description:** 现有 `google_sheet_sync` 新建案例 `assessment={}`、更新时完全不碰 `assessment`；`case_importer` 同样。`archive_case` 又向 `assessment` 写 `archive_reason/archived_at`。来源/时效/过期日/人工锁定若只写 Sheet 新列，sync 不会映射进 `assessment`；若写进 `assessment`，又与归档原因共用同一 JSON 键，缺命名空间与并发规则。且 `get_case_maintenance_summary`、`_pick_skeleton_case` 不读这些键，按过期日/锁定过滤需全表加载后在 Python 筛。
* **Rationale & Recommendation:** 要么在 sync 中显式映射并定义与 `archive_*` 的合并规则，要么加独立字段（需迁移）。至少在 `get_case_maintenance_summary` 与同步逻辑里读取这些键；若后续要做按过期日查询，考虑正式列。

### 首期复核量会远超"≤15 条/期"目标 — 严重度: Major
* **Reviewer Lens:** inventive-catalyst
* **Affected Scope:** §8.3 L405；§4.3 L233；§4.2 L212
* **Discrepancy Description:** 首个周期同时叠加 106 条时效补判、001–100 归档复核、贴近门槛/证据不足项，复核量不是 15 条量级。方案把"≤15"写成常态目标，未为首期设豁免。
* **Rationale & Recommendation:** 首期分 3–4 期灰度；106 条用"规则批量 + 抽样复核"；把"≤15"改为稳态目标并注明首期豁免。

### 4 周/1 人估算不足，且与同日《日常贴自动发布方案》重复建设 — 严重度: Major
* **Reviewer Lens:** inventive-catalyst + zoom-out
* **Affected Scope:** §8.1 L380；§8.2 L391–398；§1.2 L61；对照 `doc/daily-post-autopilot-plan-2026-12-08.md`
* **Discrepancy Description:** `hot_topics.py` 已实现热点雷达（Google Trends/Wikimedia/RSS + 安全红线过滤），`daily_autopilot.py` 已实现日常贴生成/排期；同日 autopilot 方案也把"热点雷达"列为其模块。方案 §1.2 L61 说"没有任何采集代码"与工作区不符；两份同日方案各自建采集器/热点雷达，职责重叠、限流与成本无法共享。4 周估算未包含 Drive 存档、OCR、通知、权限、多租户、可观测。
* **Rationale & Recommendation:** 合并为一个"研究/采集子服务"，共享采集适配器与限流，案例雷达只消费候选；把方案拆成"3 天数据探针 → 1 周最小采集+人工提交 → 1 周平衡器 → 1 周同步硬化"，AI 判定后置。

### 绝对点赞阈值与"以小博大"目标冲突 — 严重度: Major
* **Reviewer Lens:** inventive-catalyst
* **Affected Scope:** §3.3 L166、L175
* **Discrepancy Description:** 绝对 5,000 赞系统性偏向大号与泛化内容，而方案自己承认"小号爆文更能证明写法有效"，却把点赞/粉丝比只用于排序、不用于门槛，会让大号平庸爆款挤掉小号高效爆款。
* **Rationale & Recommendation:** 门槛改为"粉丝归一化比值 ≥ X 且绝对点赞 ≥ 下限"，或按粉丝分桶取百分位；粉丝数据缺失时分桶冷启动校准。

### "表现差=引用帖浏览量连续低于中位数"缺少联接与口径 — 严重度: Major
* **Reviewer Lens:** inventive-catalyst + zoom-out
* **Affected Scope:** §5.1 L249；§1.1 L53
* **Discrepancy Description:** `get_case_maintenance_summary` 只统计 `reject_count/skeptic_count`，不统计浏览量；`ElementFeedback.views` 是发帖级指标，经 `publish_task_id/threads_post_id` 关联帖子，不直接带 `case_id`，要算"引用某案例的帖子浏览量中位数"需经 `CaseUsageLog` 联接，方案把这写成现成能力，未说明归因路径与一个帖子引用多案例的重复计数问题。
* **Rationale & Recommendation:** 先做只读报表验证联接（案例→发布帖→ElementFeedback.views），定义窗口/最少样本/去重口径；验证前不要列为退役软规则。

### 双模型/双提示置信度是未经验证的加倍成本 — 严重度: Major
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §4.3 L216–237
* **Discrepancy Description:** 方案承认"模型自报把握度不可靠"，却用"两种提示词或两个模型各判一次"合成置信度，把每条达标帖 LLM 调用翻倍，两次不一致仍要人工，等于用更高成本换一个未校准信号。
* **Rationale & Recommendation:** 先用确定性信号做主判（指标离门槛倍数、存档完整度、安全红线、OCR 可用性、相似度），单模型只负责内容判定；只有信号冲突或贴近门槛时进复核；积累 50–100 条人工结论后再决定是否上第二模型。

### 案例管理页改"跳转 Sheet / 调雷达接口"是 UX 与 RBAC 的退步 — 严重度: Major
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §6.4 L329–331；§7.2 L355–365
* **Discrepancy Description:** 现有 `/library/cases` 已有新增/编辑/归档/恢复/批量导入/审计，且受 `case:write`/`case:archive` 权限控制。方案要求写操作"跳转 Sheet 或调雷达接口写 Sheet"，让管理员离开现有审核流，Sheet 保护范围无法表达现有 RBAC，内容运营能否编辑只靠 Sheet 共享设置。
* **Rationale & Recommendation:** 保留现有管理页作为人工工作台、作为唯一写案例三表的入口；或明确 Sheet 只读、AI 只写 INBOX。不要把权限模型降级为 Google 共享设置。

### 品牌包、人设、受控枚举的来源未定义 — 严重度: Major
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §4.1 L195–206；§7.2
* **Discrepancy Description:** AI 判定要"依据品牌包"、输出 A–F 分类与主库枚举，但雷达"不连现有系统数据库"；品牌包在 `Brand` 模型、人设在 `PERSONA DATABASE`、枚举在 `admission.py` 的 `VALID_FORMS/VALENCES/INSERTIONS`。方案未说明雷达从哪拿这些规则，结果是复制一份并随时间漂移。
* **Rationale & Recommendation:** 由现有系统暴露只读配置 API，或把规则作为版本化 JSON 导出；雷达不维护第二份规则；方案必须写明唯一事实源。

### 里程碑时序矛盾：影子运行需要平衡器出方案，但平衡器（M4）排在影子之后/并行 — 严重度: Major
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §5.4 L279；§8.2 L397–398
* **Discrepancy Description:** §5.4 说"影子期间平衡器照常出方案"，§8.2 却把 M4 放在影子之后且影子与 M3/M4 并行。若 M4 未完成，前几周影子没有平衡方案；若并行，平衡器在影子期间仍在开发，无法稳定校准；M3 判定也是影子输入，时序同样含糊。
* **Rationale & Recommendation:** 明确影子只依赖 M2 + 一个最小判定器；平衡器在影子结束后再开发，或把影子拆成"流入测量"和"方案演练"两阶段；把影子设为 go/no-go 门禁而非开发并行项。

### 多处可复用组件被忽略 — 严重度: Major
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §8.1 L381–387；§6.1
* **Discrepancy Description:** 代码库已有 `object_storage.py`（可存原帖图片，替代 Google Drive）、`mailer.py`（通知）、`PlatformSetting`（规则/配置）、现有审计与 `CaseAdmissionAudit`、现有 scheduler。方案分别新建 Drive 集成、通知模块、RULES 页签、CHANGE LOG、定时器。
* **Rationale & Recommendation:** 逐项做"复用映射"：图片→object_storage；通知→mailer；规则→PlatformSetting + 现有管理界面；审计→CaseAdmissionAudit；定时→现有 scheduler。只有确实缺失的才新建。

### 影子后立即默认自动执行高置信度动作，跳跃过大 — 严重度: Major
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §2 L133–136；§7.1 L349
* **Discrepancy Description:** 影子只出方案不执行，无法验证自动执行的真实后果；首次正式运行就允许高置信度动作自动执行（会归档人工确认案例、改变写稿骨架），只靠 9 小时否决窗口兜底，过于激进。
* **Rationale & Recommendation:** 前 2–3 期正式运行只用"整批人工批准"模式，累计无事故后按动作类型逐个开启自动执行（先新增、后归档、最后替换）；规则页"自动执行"默认关。

### 原帖存档依赖评论正文，但第三方能力表只列"回复"计数 — 严重度: Major
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §1.3 L69–74；§3.4 L181
* **Discrepancy Description:** §3.4 要求存"作者补充评论、前 10 条一级评论"，但 §1.3 第三方接口只承诺"正文、作者、时间、点赞、回复、转发"，没有承诺评论内容。把"回复"当"评论正文"是能力误读；拿不到评论则 CL-1 第 10 项证据链和"为什么会爆"的评论区证据无法成立。
* **Rationale & Recommendation:** 在采集能力矩阵明确"评论正文是否可得、可得多少、是否需额外调用"；若不可得，把存档降级为"首帖 + 串文 + 评论链接/截图"，相应放宽 AI 判定证据要求。

### "替换评分最低"缺少现有案例的综合分定义 — 严重度: Major
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §5.2 L251–267
* **Discrepancy Description:** 候选排序有"爆文强度、以小博大、Duet 契合度、去重、形式缺货"五维，但"库里最弱的可替换案例"只写"评分最低"。现有 `assessment` 只有五维档位，没有综合分；候选分与案例分不同量纲，无法直接比较。
* **Rationale & Recommendation:** 定义现有案例的可替换分（使用次数、元素打回/质疑、引用帖表现、时效、是否人工确认），与候选分同量表；或先只做"空位补入"，把"替换"推迟到有足够数据后。

### 全量原帖存档（串文、评论、Drive 图片、打码、OCR）超出首版目标 — 严重度: Major
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §3.4 L179–184；§8.1
* **Discrepancy Description:** 首版就要做作者串文、补充评论、前 10 条评论、Google Drive 图片、PII 打码、OCR。这些对判定/拆爆点有帮助，但不是维持 100 条库存的必要条件；尤其 Drive 集成与 PII 打码是独立大工程。
* **Rationale & Recommendation:** 分阶段：P0 只存首帖 + 串文 + 评论文本（可得时）；P1 加图片链接与 OCR；P2 再做 Drive 归档与打码；先用 `object_storage.py` 不要新建 Drive 集成。

---

### 引用不存在的文档 — 严重度: Nit
* **Reviewer Lens:** zoom-out + inventive-catalyst
* **Affected Scope:** L3；L150；L175
* **Discrepancy Description:** `docs/PRD-v5.1-draft.md` 不存在（实际为 `doc/PRD-v5.1-edit.md`）；`docs/viral-post-library-research-2026-11-27.md`、`docs/xaicreator-reverse-engineering-2026-11-27.md` 在仓库中未找到，仅在本方案被引用，导致"依据"不可复核。
* **Rationale & Recommendation:** 改为实际路径或一并交付引用材料；删除无法核对的引用。

### `read_live_library.py` 对未知页签是忽略的，M0 的"需要确认"可直接从代码回答 — 严重度: Nit
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §6.1 L299
* **Discrepancy Description:** `validate()` 只遍历 `REQUIRED` 五个页签，额外页签不会报错，新增列也不影响 `Status/Use Count/Last Used` 表头检查。M0 把它当待确认项，说明没读现有读取器。
* **Rationale & Recommendation:** 删除该待确认项，改为验证"新增页签不会让现有同步误判格式"并加测试。

### 106 条、97 个作者、"最近一个月 0 条"等数字缺少可复现查询 — 严重度: Nit
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §0 L20；§3.2 L156
* **Discrepancy Description:** 这些数字直接驱动"按发帖日期过期会删光全库"的重大规则，但方案没给查询或数据快照，也未区分"演示库"与"真实 Sheet 主库"的统计口径（按 `post_date`？按 Sheet 主库？）。
* **Rationale & Recommendation:** 附可复现 SQL/导出脚本；区分演示库与生产主库数字，避免用演示库结论指导生产规则。

### "6 小时内点赞 > 500 进跟踪"是规则页之外的魔法数 — 严重度: Nit
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §3.3 L171
* **Discrepancy Description:** 规则页声称"数值都放在规则页"，但 500 未列入。
* **Rationale & Recommendation:** 并入规则页或删除。

### 图片/截图/OCR/Drive 未进入模块清单与成本 — 严重度: Nit
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §3.4 L182–184；§8.1 L381
* **Discrepancy Description:** 方案提到"图片存 Google Drive""截图打码"，但模块表没有 Drive/OCR；工作区已有 `backend/app/services/ocr_service.py`（未跟踪），方案未说明是否复用。
* **Rationale & Recommendation:** 模块清单补齐 Drive/OCR/PII 打码，并说明复用现有 `ocr_service.py` 还是新建。

### "Google API 免费额度足够"未评估整本复制与写保护 — 严重度: Nit
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §8.4 L415
* **Discrepancy Description:** 每期 Drive 整本复制 + Sheets 批量写 + 保护范围变更的配额与权限模型（服务账号写共享盘）未量化。
* **Rationale & Recommendation:** 量化配额用量，给出超额后的降级（如减少快照频率、增量快照）。

### "明显好于""连续低于""9 小时窗口"等未量化/未定义时区 — 严重度: Nit
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §5.2 L267；§5.1 L249；§2 L133–136
* **Discrepancy Description:** "明显好于""连续低于中位数"没有数值定义；跨时区团队、节假日、无人值守时"否决窗口"如何顺延未定义。
* **Rationale & Recommendation:** 给出可执行阈值（如"综合分高 15% 以上"、"连续 3 期"）并写明时区与顺延规则。

### "适合的人设"输出对当前案例库是 YAGNI — 严重度: Nit
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §4.1 L203
* **Discrepancy Description:** 案例库全部是 dating、人设也全部是 dating，入库阶段输出"哪些账号能用"对维护 100 条库存无直接作用，反增一次 LLM 判断与一个复核项。
* **Rationale & Recommendation:** 首版删除该字段，多题材/多人设时再加。

### "每期最多替换 10 条"未进规则页 — 严重度: Nit
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §5.2 L267
* **Discrepancy Description:** 方案称"数值都放在规则页"，但替换上限 10 硬编码在正文；不同流入量下需调整。
* **Rationale & Recommendation:** 纳入 RULES 配置，给默认值与上下限。

### 独立服务无法"沿用现有 LLM 用量计量" — 严重度: Nit
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §8.4 L414
* **Discrepancy Description:** `llm_gateway` 的用量计量与预算熔断在现有应用内；独立雷达服务用自己的 LLM Key，无法自动沿用，方案未说明跨服务成本归集。
* **Rationale & Recommendation:** 让雷达调用现有 LLM 网关，或在雷达内单独做预算与计量并接入统一报表。

### 浏览器插件与官方搜索适配器属于超前建设 — 严重度: Nit
* **Reviewer Lens:** zoom-out
* **Affected Scope:** §3.1 L147–148
* **Discrepancy Description:** 插件开发成本高于"贴链接 + 补录"表单；官方关键词搜索尚未过审，先写适配器是投机。
* **Rationale & Recommendation:** B 通道先用现有表单/书签脚本；C 通道等过审后再做，不进入首版里程碑。

---

## 汇总结论

**Reviewer Status:** `egm-zoom-out` completed；`egm-inventive-catalyst` completed。

**严重度计数：** 🔴 Blocker ×10，🟡 Major ×20，🟢 Nit ×11。

**最关键结论：**
1. 方案的事实基线已过期：现有工作区已有 629 行 `google_sheet_sync.py`、scheduler 挂载的同步任务、`/cases/google-sheet/*` 接口和 `read_live_library.py`，方案却称"Zip 里没有"，导致范围、工期、验收全部失真，"只改两处"不成立。
2. 核心数据流不成立：现有 Sheet 同步不导入五维/分类/元素/AI 解释，也不跑 CL-1，"只跑 3–10 项""仅AI初评"在代码中都不存在，AI 判定结果会被丢弃、AI 案例可能以"未确认"入库并当 PR 骨架。
3. 用户目标"约 100 条"被方案自己降级为"允许低于 100、低于 80 才报警"，且 106 条初始库存没有收敛规则、验收"95–100"在流入不足时不可达；"主判据=浏览量"在自动流程中根本拿不到。
4. 合规、双写/单点、多租户三处根矛盾被"已确认（2026-12-08）""只经 Sheet""影子运行"封口而非消除；独立服务+自有数据库+双模型置信度+5 页签 Sheet 控制面属于明显过度设计。
5. 建议先做 3 天真实数据探针回答"流入量/可用信号"，再决定是否自建；同步部分直接硬化现有 `google_sheet_sync.py`，把"发现+判定"（只增、可自动）与"退役+替换"（破坏性、默认人工批）拆成两个可独立成败的闭环，而非靠 9 小时否决窗口硬撑。
