# Goldfish Review Report — Stage 9（Implementation Readiness）

**Target:** `doc/case-library-autoupdate-service-plan-2026-12-08.md`（第 376–441 行；全文用于核对前提）
**Standard:** `implementation-readiness-standard.md`（implementation-readiness / codebase-details）；style 无 standard
**评审视角:** implementation-readiness · codebase-details · style

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-implementation-readiness` | completed |
| `egm-codebase-details` | completed |
| `egm-style` | completed |

---

## 发现（Blocker → Major → Nit）

### 核心前提错误：文档称"没有任何 Google Sheet 代码 / 读取器"，仓库已有完整只读同步链路 — 严重度: 🔴 Blocker

* **Reviewer Lens:** codebase-details + implementation-readiness
* **Affected Scope:** §1.2 第 65 行、§0 第 34 行、§8.2 M1 第 394 行
* **Discrepancy Description:** 文档写"Zip 里没有 `read_live_library.py`，也没有任何 Google Sheet 代码，只有文件上传导入""现有系统只改两处"。仓库实际存在：`backend/app/services/google_sheet_sync.py`（629 行，`sync_cases_from_google_sheet`、`_sync_duet_five_tab_workbook`、`run_due_case_sheet_sync`）、`backend/app/services/scheduler.py`（`run_case_sheet_sync_job` 已挂进 `run_scheduler_tick`）、`backend/tests/test_google_sheet_sync.py`、前端 `CasesView.tsx` 的 Sheet 配置与"立即同步"按钮（233–289、671–679 行），以及 `doc/Duet-Threads-2026-11-25/.../scripts/read_live_library.py`。文档在错误前提上规划"从零新建同步"，会重复开发并覆盖现有实现。
* **Rationale & Recommendation:** 重写 §1.1/§1.2/§8.2 M1，以 `google_sheet_sync.py` 为基线，列"已有 / 需补 / 需改"三栏；删除"Zip 里没有""只改两处"的表述，并据此重估 M1 工作量。

### §8 实施整节不满足 Implementation Readiness Standard 的强制项 — 严重度: 🔴 Blocker

* **Reviewer Lens:** implementation-readiness
* **Affected Scope:** §8 第 376–416 行
* **Discrepancy Description:** 缺三块强制内容：(1) 无"Target Scope & File Boundary"——没有精确到仓库相对路径的 create/modify/delete 清单；§1.1 路径前缀自相矛盾（`backend/app/models/case.py` 与 `services/case_importer.py`、`api/v1/cases.py` 混用，文首又称"路径相对 Zip 包根目录"）；(2) 无逐文件 Actionable Steps——没有"改哪个文件、加哪个路由、建哪张表、函数/接口签名"；(3) 无 Test Plan——§8.2 只有验收口径，没有 happy path / 边界测试用例。标准要求"fresh AI session 能零决策执行"，当前只能现场发明。
* **Rationale & Recommendation:** 在 §8 前补三节：目标文件 allowlist（Create/Modify/Delete 标注）、每模块公开函数与路由签名、每个里程碑对应的 pytest 用例与断言（校验失败、部分损坏、锁定案例、仅 AI 候选、回写冲突）。

### 数据模型只有表名，缺字段/主键/索引；"帖子短码"去重键未定义 — 严重度: 🔴 Blocker

* **Reviewer Lens:** implementation-readiness
* **Affected Scope:** §8.1 第 382–385 行
* **Discrepancy Description:** 原文仅"原始帖子：去重键为帖子短码；指标快照、候选、判定结果；平衡运行与动作、Sheet 写入日志"。缺关键字段：指标快照的 `observed_at`、来源通道（A/B/C）、likes/replies/reposts、是否隐藏计数、原始响应体/哈希、证据链接；候选的 `first_seen_at`、跟踪截止、达标时刻、AI 判定外键、人工决定/处理人/时间、锁定、28 天过期；判定结果的模型名、提示词版本、两轮原始输出、一致性、置信度分项、token 用量；平衡运行的运行编号、动作明细、快照标识、回滚状态。"短码"未规定从哪种返回结构抽取、`threads.net`/`threads.com`/数字 ID 如何归一、跨通道如何对齐。
* **Rationale & Recommendation:** 给出每张表完整 DDL（列名、类型、可空、默认、唯一约束、索引）；去重键定义为 `platform_post_id` + 归一化 `shortcode` + `canonical_url_hash` 三列，并给规范化伪代码与冲突合并策略。

### 凭据与 Sheet 保护范围模型与现状不符，按现文无法落地 — 严重度: 🔴 Blocker

* **Reviewer Lens:** implementation-readiness + codebase-details
* **Affected Scope:** §8.1 第 386 行、§6.2 第 310 行
* **Discrepancy Description:** 文档称"服务账号只授权这一个工作簿和存档文件夹""系统用量页只允许现有系统的服务账号编辑"。现状：`google_sheet_sync.py` 用匿名导出 URL（`/export?format=xlsx`，526–529 行），文件头注明"never writes back"；全仓库无 `googleapiclient`/`gspread`/`service_account` 引用，"现有系统的服务账号"不存在。另：Google 服务账号在个人账号下无独立 Drive 配额，向个人 Drive 上传图片/快照会占用所有者配额；用 Shared Drive 隔离需 Workspace 付费版与域内用户，文档未决定。
* **Rationale & Recommendation:** 在 §8.1 明确工作簿 owner、雷达 SA 邮箱、现有系统 SA 邮箱、各自共享的页签/文件夹、个人 Drive 还是 Shared Drive、以及匿名导出切换认证读写的迁移步骤；新增 Google 认证依赖与 scope 清单。

### "仅AI初评 后自动不当 PR 骨架、不用改代码"与代码行为不符 — 严重度: 🔴 Blocker

* **Reviewer Lens:** codebase-details
* **Affected Scope:** §1.1 第 54 行、§4.1 第 206 行、§6.4 第 327 行
* **Discrepancy Description:** 运行期 `_sync_duet_five_tab_workbook` 写 `human_confirmation="已确认"/"未确认"`，从不写"仅AI初评"；只有一次性脚本 `align_cases_from_google_sheet.py` 写"仅AI初评"。若新同步复用运行期实现，AI 案例落成"未确认"，而 `assembly.py:238–252` 的 PR 备选条件是 `!= "仅AI初评"`，"未确认"恰好通过。且该过滤是软兜底：库中只剩"仅AI初评"候选时第二个列表为空，`if pr_candidates:` 不成立，AI 案例仍可被选。
* **Rationale & Recommendation:** 改称"需改代码"：统一同步与对齐脚本的 `human_confirmation` 取值；把 `_pick_skeleton_case` 的 PR 过滤改为硬性 `continue`（无合规候选即报错）并补测试。

### M4 验收"可用案例 95–100 条"与 §10.3 已确认的"允许低于 100"直接冲突 — 严重度: 🔴 Blocker

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §8.2 M4 第 398 行（对照 §5.3 第 274 行、§10.3 第 438 行、§8.3 第 406 行）
* **Discrepancy Description:** §10.3 已确认"维持入库标准，允许库存暂时低于 100 条……低于 80 条报警"。若影子运行量出流入不足，M4 首次正式运行的合法结果就是 <95 条，但验收写死 95–100。两个条款在文档内自相矛盾，验收不可判定，可能永远无法通过。
* **Rationale & Recommendation:** 改为条件式验收："流入充足时 95–100 条；流入不足时按 §5.3 只执行硬规则且 ≥80 条，否则告警并记录缺口"；另加"首次运行前 48 小时用影子数据预演"的断言。

### M0/M1 里程碑前提过时：读取器已存在、`case_sheet_sync` 已存在且默认 360 分钟 — 严重度: 🔴 Blocker

* **Reviewer Lens:** implementation-readiness + codebase-details
* **Affected Scope:** §8.2 M0 第 393 行、M1 第 394 行、§6.4 第 322 行
* **Discrepancy Description:** (1) M0 交付物"拿到 `read_live_library.py`"——文件已在仓库，应改为"复核现有读取器并决定后端是否复用其 `validate()`"；(2) §6.4 写"新增 `case_sheet_sync` 定时任务：每小时一次"——`run_case_sheet_sync_job` 已存在并已接入调度，且 `sync_interval_minutes` 默认 360 分钟（`google_sheet_sync.py:107–113`），不是每小时；仅对 `auto_sync_enabled=true` 工作区生效；(3) 因此 M1 验收"1 小时内系统生效"在默认配置下不成立。另 `read_live_library.py` 硬编码 `BOOK` 工作簿 ID（第 22 行）并走匿名导出（第 112 行），与"服务账号+保护范围"模型冲突。
* **Rationale & Recommendation:** M1 改写为"改造 `google_sheet_sync.py` + `scheduler.py`"的 diff 级任务；若要每小时，说明把默认 `sync_interval_minutes` 360→60 并迁移已有 `PlatformSetting`；M0 删除"拿到读取器"，改为确认目标工作簿 ID 与读取器归属。

---

### M3 抽查 50 条、同意率 ≥85% 无抽样口径与计分规则 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §8.2 M3 第 396 行、§8.3 第 404 行
* **Discrepancy Description:** 未说明随机/分层抽样、50 条从哪个总体抽（全部候选/仅入库/仅高置信度）、"同意"是分类完全一致还是可接受、单评审还是双评审、分歧如何裁决、置信区间。M3"AI 判定同意率"与影子运行"变更方案同意率"是两个不同指标，却复用 85%。
* **Rationale & Recommendation:** 给确定性抽样脚本（固定种子、按形式/置信度分层、N=50）、评分表（0/1 或三档）、双人盲评与 Cohen's kappa 门槛，并分别定义两个 85% 的分子分母。

### 影子运行验收"量出真实流入"不是可判定条件 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §8.2 影子运行第 397 行
* **Discrepancy Description:** 只写"量出"，无阈值与决策规则。"流入不足"仅 §5.3 给了 <80 条报警，没说明每两周新增爆文低于多少即判不足、是否启用暂停软规则。影子结束没有通过/不通过判据，无法决定是否进入 M4；同格"变更方案人工同意率 ≥85%"与 M3 指标重复。
* **Rationale & Recommendation:** 预登记 `inflow_threshold_low`（如每期 <20 条）与 `inflow_threshold_ok`（≥ 空位数）；固定影子报告模板（发现数、达标数、适合数、去重后可用数、人工提名漏检数）；去掉与 M3 重复的指标。

### 给现有 106 条补判时效缺方法、批次与集中归档风险 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness
* **Affected Scope:** §8.2 M3 第 396 行、§4.2 第 211 行
* **Discrepancy Description:** 未说明单轮还是双轮判定、人工复核多少条、结果写回 `assessment` 哪个键、如何避免把事件日期已超 30 天的案例在首次运行集中归档。若 106 条大量被补判为时效型且事件已过期，M4 首次运行会触发大规模归档，与"保持 100 条"冲突。
* **Rationale & Recommendation:** 增加独立子任务：批量判定 → 输出"将被立即过期"清单 → 人工确认 → 分两批归档并记录；明确存储键 `assessment.time_sensitivity` / `expires_on` 与类型。

### 技术选型与部署重复建设，compose 参数全缺 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness + codebase-details + style
* **Affected Scope:** §8.1 第 380 行
* **Discrepancy Description:** `docker-compose.yml` 仅 `postgres`、`redis`；`docker-compose.prod.yml` 的 `postgres` 是各服务共享实例，方案却称新服务"自带 PostgreSQL 或 SQLite""不连现有数据库"，二者冲突；未指明改哪套 compose，未给镜像、network、volume、env、healthcheck、restart、资源限制。"也可以单独放一台机器"未定义网络、DNS、凭据分发。现有后端用自研 `BackgroundScheduler` 线程（`scheduler.py:275–344`），`requirements.txt` 无 APScheduler/Google SDK，均为新依赖且未列。APScheduler 无 leader 选举（现有系统用 `coordination.try_scheduler_leader_lock`），多副本/重启会重复执行双周动作。
* **Rationale & Recommendation:** 写死目标 compose 与 DB 选择（复用现有 postgres 新建 schema，或独立实例）；给完整 service 片段与 `.env` 键；列 APScheduler/Google 依赖；指定 jobstore、`coalesce`/`max_instances`/`misfire_grace_time`，用"运行编号+状态机"保证幂等。

### 成本算术与采集节奏自相矛盾，且漏项 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §8.4 第 413 行（对照 §2 第 129 行）
* **Discrepancy Description:** 成本按"20 关键词×每天 2 次×50 条"= 6 万条/月；但 §2 写"每 4 小时采集新帖"= 每天 6 次，即 36 万条/月，按 3.6 美元/千条约 1,296 美元，是 200–300 美元的 4–6 倍。未计入：97 个作者观察名单定时拉取、跟踪名单每 6 小时×48 小时重复取数（每条约 8 次）、图片/截图 Drive 存储、LLM 双轮判定与 106 条补判 token、Sheets/Drive 超额。"约""起""量级"三重对冲，无法报批。
* **Rationale & Recommendation:** 先锁定真实采集频率，给分项预算表（搜索/作者/跟踪取数条数×单价、token、存储、缓冲 20%），删除无分项粗估。

### "Google API 免费额度足够"未核，Drive 快照会占配额 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §8.4 第 415 行、§6.3 第 317 行
* **Discrepancy Description:** 每次双周运行"用 Drive API 复制整个工作簿"产生新文件副本并占存储；每小时导出整本 xlsx 计入请求量；服务账号在个人账号下无独立存储配额，无法自行持有副本。文档未给副本存放位置、保留份数、清理策略。
* **Rationale & Recommendation:** 明确副本存 owner 个人 Drive 还是 Shared Drive、保留份数与自动清理、配额上限与超额行为；如用 Shared Drive，在 §10 增加"是否需要 Workspace 付费版"确认项。

### 写锁、快照、回滚、报警停在名词，无可执行定义 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §6.3 第 315–318 行、§8.1 第 387 行
* **Discrepancy Description:** `SYNC STATE` 单个"写锁"单元格无原子获取语义，Sheets API 无 compare-and-set，两写入方会互相覆盖。Drive 复制整本生成新文件 ID，回滚若另存新工作簿则现有系统配置 URL 失效；若回滚单元格内容，未定义范围与顺序。报警未指定渠道、收件人、级别、去重/升级。回滚触发（自检失败自动还是人工）无 runbook。
* **Rationale & Recommendation:** 给出锁的具体实现（运行编号+时间戳+持有者的乐观锁，写前读-校验-写-复核；或外部 DB 行锁）、快照命名/保留策略、回滚精确 API 序列与验证断言、报警渠道配置与收件人、5 步回滚 runbook。

### 时区与节假日未定义，现有调度按 UTC — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §8.2 第 398 行（对照 §2 第 125–136 行、`scheduler.py:43`）
* **Discrepancy Description:** "北京时间双周周一 09:00"未说明：起始周一具体日期、14 天从哪天起算、遇中国法定节假日顺延还是跳过、进程按 UTC 还是 `Asia/Shanghai` 计算、09:00 生成失败后 18:00 是否照常。现有调度器 `datetime.now(timezone.utc)`，直接套用产生 8 小时偏移。
* **Rationale & Recommendation:** 写死 `timezone=Asia/Shanghai`、首个正式运行日期、14 天递推规则、节假日表来源与处理动作，并在规则页暴露这些值。

### 09:00 / 18:00 / 19:00 三段耦合无失败与重试语义 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §8.2 第 398 行、§2 第 133–136 行
* **Discrepancy Description:** 18:00 执行若半途失败（部分动作写成功、部分失败），19:00 现有系统同步会读到半成品；无事务边界、断点续跑或整期回滚。"随后触发现有系统同步"现状不会发生：`run_due_case_sheet_sync` 受 `sync_interval_minutes`（默认 360）约束，无"立即触发"接口或强制标志。
* **Rationale & Recommendation:** 每期定义状态机与事务边界（全部成功才提交可见状态，任一失败整期回滚告警）；为现有系统增加带鉴权与幂等键的 `force_sync` 入口并列入 §8.1 文件清单。

### "现有系统只改两处"与 §6.4 自相矛盾，M1 3–4 天漏掉前端改造 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §0 第 34 行 vs §6.4 第 320–332 行、M1 第 394 行
* **Discrepancy Description:** §6.4 实际列出：新增 `case_sheet_sync`、新增 `case_usage_writeback`、案例页编辑/归档/恢复/导入写操作改道、显示同步时间与"立即同步"按钮、新增四类字段。"页面写操作改走 Sheet"涉及 `cases.py` 的 POST/PATCH/archive/restore 与前端 CasesView（已有部分 UI），但 M1 只给 3–4 天且无前端工作量条目。
* **Rationale & Recommendation:** §0 改为与 §6.4 一致的清单；M1 拆后端（2 天）、前端（2 天）、联调验收（1 天），列出具体端点与组件文件。

### 风险表遗漏真实风险，且对策无责任人/触发条件 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §9 第 419–430 行
* **Discrepancy Description:** 未覆盖：第三方服务商限流/IP 封禁单点与降级 SLA、LLM 单价漂移或模型下线、Sheet 人工编辑与 AI 写入并发竞态、Drive 快照删除/配额耗尽导致数据丢失、服务账号密钥泄露与轮换、时区/节假日误触发、Meta 条款合规由谁拍板。对策列多为"可插拔/先量/抽查"，无负责人、阈值、演练频率；"被封或涨价"只讲了封和切换，未覆盖涨价成本上限。
* **Rationale & Recommendation:** 每条补"触发信号、负责角色、处置动作、验证方式"；新增"单点服务商""密钥轮换"两行；把合规拍板升级为 §10 确认项；风险表加影响面/等级列。

### §10 第 4 条仍属未确认且阻塞 M1；第 5 条默认管理员不足以支撑 9 小时窗口 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §10 第 439–440 行（标题第 434 行）
* **Discrepancy Description:** 第 4 条"需要改三点"无"已确认"标记，而这三点是 PRD 层变更（CASE-1 允许雷达写、允许系统回写、页面写操作改道），直接决定 M1 范围；不确认无法冻结 M1。第 5 条"默认是管理员"：09:00–18:00 的 9 小时否决窗口内要处理每期 ≤15 条复核加否决，单人无排班/备份/超时策略，容量未验证。未列入但会阻塞的：具体数据服务商与额度、工作簿与 Google 账号所有权、部署主机、通知渠道、读取器以哪份为准。标题"需要你确认的事"下混放已确认与待决项。
* **Rationale & Recommendation:** 第 4 条改显式"待确认，阻塞 M1"并给 PRD 精确章节与措辞；第 5 条补主/备两名处理人、超时顺延、每期复核上限与溢出策略；补入上述五项；标题改"决策记录与待确认事项"并逐条标状态。

### M2 采集适配器、插件提交、AI 候选页 schema 全未定义 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness
* **Affected Scope:** §8.1 第 380 行、§8.2 M2 第 395 行、§3.1 第 150 行
* **Discrepancy Description:** "每个通道做成一个适配器"无契约（输入关键词/作者、输出规范化帖子、错误与限流行为、幂等）；"插件提交"接口无鉴权、请求体 schema、去重防滥用、人工补录浏览量的证据字段；"写 AI 候选页（只记录不入库）"无列 schema 与写入幂等键。
* **Rationale & Recommendation:** 给出 `CollectorAdapter` 抽象（方法签名、返回 dataclass、异常类型、重试/退避）、`/submit` 路由鉴权与请求/响应模型、AI INBOX 列定义与写入去重键。

### 复用断言失真：`run_cl1_checks` 不支持"只跑第 3–10 项" — 严重度: 🟡 Major

* **Reviewer Lens:** codebase-details
* **Affected Scope:** §1.1 第 48 行
* **Discrepancy Description:** `admission.py:121–347` 固定执行 10 项，第 1 项强制 `human_confirmation=="已确认"`、第 2 项强制人工五维档位，无 `skip`/`only` 参数。传 AI 案例必然在 CL1-01/CL1-02 失败，无法"只跑 3–10"。
* **Rationale & Recommendation:** 改为"需给 `run_cl1_checks` 增加可跳过项，或在同步路径单独调用第 3–10 项"，不要列为开箱即用复用。

### 复用断言失真：`archive_case` / `restore_archived_case` 是路由函数，服务层不可直接调用 — 严重度: 🟡 Major

* **Reviewer Lens:** codebase-details
* **Affected Scope:** §1.1 第 49 行
* **Discrepancy Description:** 二者是 FastAPI 路由（`cases.py:224–270`、`:273–305`），依赖 `AuthUser=require_permissions(...)` 与租户判断；同步器/调度器无 `AuthUser` 上下文。且 `google_sheet_sync` 创建 `ReferenceCase` 时未写 `tenant_id`（默认 `None`），落库为"平台公共"，会被租户归档保护挡住。
* **Rationale & Recommendation:** 抽出服务层 `archive_case_service(db, case_id, reason, operator)`；明确 Sheet 同步产生的行是 `tenant_id=NULL` 公共行还是当前工作区行。

### 复用断言失真："按 CASE-1 校验"现有同步未实现 — 严重度: 🟡 Major

* **Reviewer Lens:** codebase-details
* **Affected Scope:** §6.4 第 323 行
* **Discrepancy Description:** `google_sheet_sync.py:546–550` 仅用 `"Sheet1" in sheets and "CASE MANAGEMENT" in sheets` 判定格式，缺表/缺页签时只解析出空列表不报错；真正的"5 页签齐全、三表编号一致、关键表头存在"在 `read_live_library.py:73–105` 的 `validate()`，后端未移植。
* **Rationale & Recommendation:** 明确"将 `read_live_library.validate()` 逻辑移植进 `google_sheet_sync`"，列入 M1 步骤与测试（缺页签、重复编号、跨表编号不一致）。

### 复用断言失真："复用 `case_importer` 表头别名"对五页签主库不成立 — 严重度: 🟡 Major

* **Reviewer Lens:** codebase-details
* **Affected Scope:** §1.1 第 47 行、§6.4 第 324 行
* **Discrepancy Description:** `HEADER_ALIASES`/`_normalize_*` 只用于 `import_cases_from_file` 平表路径；五页签主库走 `_sync_duet_five_tab_workbook`，按列号硬编码取值、形式/载体用内联关键词启发式（`google_sheet_sync.py:358–367`），不调用 `_map_record`。新增"来源/时效/过期日/人工锁定"列不会被现有代码读取。
* **Rationale & Recommendation:** 区分 flat_table 与五页签两条路径；五页签路径说明新增列的位置与表头契约，而非"复用别名"。

### "故意弄坏 Sheet 保持上一版"与现有逐行容错、部分提交不符 — 严重度: 🟡 Major

* **Reviewer Lens:** codebase-details
* **Affected Scope:** §8.2 M1 第 394 行
* **Discrepancy Description:** 现实现逐条 `try/except` 累加 `skipped`/`errors`，末尾统一 `db.commit()`；半本损坏时会部分导入并提交，不是"保持上一版"。只有下载失败时才不改库。
* **Rationale & Recommendation:** 把"校验失败不导入、保留上一版"明确列为 M1 要新增的能力（先校验、单事务写、失败回滚），测试加"部分行损坏不得落库"。

### `assessment` JSON 放新字段：DB 层成立但契约缺失且会被覆盖 — 严重度: 🟡 Major

* **Reviewer Lens:** codebase-details
* **Affected Scope:** §6.4 第 332 行
* **Discrepancy Description:** `reference_cases.assessment` 确为 `JSONBCompat`（`models/case.py:34`），无需迁移。但：(1) 未定义键名/结构/读写方，违反 Zero-Decision；(2) `admit_case` 用 `FiveDimAssessment.model_dump()` 整体覆盖 assessment（`admission.py:381`），会清掉来源/时效/锁定键；(3) archive 已占用该 JSON 存归档元数据（`cases.py:243–248`）；(4) 按过期日筛选需在 JSON 上查询，SQLite 未给方案。
* **Rationale & Recommendation:** 给固定键名（`assessment.source`、`temporal_type`、`expires_at`、`human_locked`）与唯一写入方，明确"admission 合并而非覆盖"；否则改为新增列迁移。

### 术语"硬规则/软规则"在定义前使用，§9 又改口"软退役" — 严重度: 🟡 Major

* **Reviewer Lens:** style
* **Affected Scope:** §9 第 425 行、§10.3 第 438 行、§5.2 第 258 行（定义迟至 §10.3）
* **Discrepancy Description:** §5.1 规则表未标"硬/软"，§5.2 定义前就使用，§9 改口"软退役"。读者在 §5–§9 无法判断哪几条属硬、哪几条属软。
* **Rationale & Recommendation:** §5.1 每条规则加"硬/软"标记并给定义；§8–§10 统一用"硬规则/软规则"，删除"软退役"变体。

### "高置信度自动执行"无阈值或映射规则 — 严重度: 🟡 Major

* **Reviewer Lens:** style（并影响 implementation-readiness）
* **Affected Scope:** §9 第 426 行（依据 §4.3 第 216–222 行）
* **Discrepancy Description:** "高置信度"只描述三个合成因素（双判一致、规则信号、离门槛距离），没有阈值/映射，无法写出确定性判定，自动执行门形同口号。
* **Rationale & Recommendation:** 给可执行判据（如"双判一致 且 指标离门槛 ≥ X% 且 来源可验证"判为高），写入规则页。

### "研究用公开数据采集"边界未定义，PRD 适用范围有争议 — 严重度: 🟡 Major

* **Reviewer Lens:** style
* **Affected Scope:** §10 第 436 行
* **Discrepancy Description:** "研究用"未定义，而同一批数据直接进入生产案例库并用于写稿，术语与用途不符；PRD 适用范围据此划定会被质疑。
* **Rationale & Recommendation:** 按行为界定（"仅读取公开页面、不使用运营账号、不写入运营系统"），并注明对应 PRD 条款。

### 衡量指标不可客观测量 — 严重度: 🟡 Major

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §8.3 第 408–409 行
* **Discrepancy Description:** "人工提名但雷达漏掉的爆文比例 逐期下降"无基线、无分母、无采集方式，未被提名的漏采永远不可见（指标循环）；"引用 AI 案例的帖子浏览量不低于人工精选"无样本量、时间窗、账号归一化口径。
* **Rationale & Recommendation:** 漏检率 = 人工提交中"48h 内点赞≥5000 且雷达未产出"的条数 / 人工提交总数；浏览量对比用账号内中位数归一化比值，规定最小样本（每类 ≥20 帖）与观察窗（D3/D7），并标为观察项而非验收门。

---

### 术语与命名不统一 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §8.1 第 380 行（平衡器 vs 双周平衡器）、§2 第 92 行 / §6.1 第 293 行（AI 候选页 vs `AI INBOX｜AI 候选`）、§0 第 14 行 vs §3.3 第 165–166 行（30 万 vs 300,000）、§8.3 第 409 行（人工精选 vs 人工确认）
* **Discrepancy Description:** 同一对象多种写法，未声明等价；阈值两种数字格式。
* **Rationale & Recommendation:** 首次出现给全称并注明简称，或全篇固定一种；阈值统一一种写法；基线集合统一为"人工确认的案例"。

### "候补档"全文仅一处且无定义 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §10.3 第 438 行
* **Discrepancy Description:** 读者不知道指候选池顺延、库存下限还是别的机制。
* **Rationale & Recommendation:** 先定义，或改写为可指认的机制名（如"不缩短候选池 28 天有效期"）。

### 口语化与不可判定措辞 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §8.2 第 393–396 行（"定采集通道""拿到""故意弄坏 Sheet""该复核的都进了复核队列"）、§8.1 第 386 行（API Key / LLM Key 命名不齐）、第 387 行（通知逗号枚举不明确）
* **Discrepancy Description:** "定采集通道"与 §10.1 已确认冲突；"该复核的"指代不明；"拿到"掩盖来源问题；枚举式逗号使"邮件"归属不可判定。
* **Rationale & Recommendation:** 改为"落实采集通道（已定，见 §10.1）""取得（来源：……）""构造校验失败的 Sheet""§4.3 列出的情形均已进入复核队列"；凭据统一命名；通知改清单式"邮件 / 企业微信 / 飞书机器人（三选一）"。

### M1 "1 小时内生效"起点与"生效"未定义 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §8.2 M1 第 394 行
* **Discrepancy Description:** "1 小时"起点是修改时刻还是下一同步周期；"生效"是检索到、页面可见还是写稿可选，双方可得出不同结论。
* **Rationale & Recommendation:** 写明"自修改时刻起 ≤1 小时，在案例库检索中可查到该条"。

### M2 验收"影子运行开始"是触发事件而非质量门 — 严重度: 🟢 Nit

* **Reviewer Lens:** implementation-readiness + style
* **Affected Scope:** §8.2 M2 第 395 行
* **Discrepancy Description:** M2 无法据此判定"完成"。
* **Rationale & Recommendation:** 补可验收项（采集通道跑通、候选写入 AI 候选页、人工提交入口可用）。

### 工作量单位混用、无合计行 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §8.2 第 391–398 行
* **Discrepancy Description:** "2–3 天""约 1 周""4–5 天"混用，无合计，与 §0"约 4 周"需读者自行换算；"约 4 周"未区分人力投入与日历工期（影子运行重叠后总日历无法从 M0–M4 推回）。
* **Rationale & Recommendation:** 统一为天/人日，追加合计行；分开写"人力投入 ≈ N 人日"与"日历工期 ≈ M 周（含 2 周影子重叠）"并与里程碑对齐。

### §8.3 混放验收门槛与观察指标，且阈值与 §8.2 重复 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §8.3 第 402–409 行、§8.2 第 396/398 行
* **Discrepancy Description:** 85% 与 95–100 条在两节重复定义，改一处会漏另一处；观察项易被当门禁；"每期复核 ≤15 条"与未知流入量无关联。
* **Rationale & Recommendation:** 拆"验收指标 / 观察指标"两组，阈值单点定义并互相引用。

### 风险表缺影响面/责任人/等级列 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §9 第 421–430 行
* **Discrepancy Description:** 排期时无法区分主次。
* **Rationale & Recommendation:** 至少加"影响（排期/成本/数据）"或"监控责任人"一列。

### "随时切到人工提交"未评估吞吐 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §9 第 423 行
* **Discrepancy Description:** 人工提交能否支撑每期 100 条库存未量化，切换预案不可执行。
* **Rationale & Recommendation:** 给切换触发条件、预计处理量与责任人。

### "沿用现有的用量计量"与"凭据完全分开"矛盾 — 严重度: 🟢 Nit

* **Reviewer Lens:** implementation-readiness
* **Affected Scope:** §8.4 第 414 行、§8.1 第 386 行
* **Discrepancy Description:** 现有计量走 `llm_gateway.resolve_tenant_llm_route`/`record_llm_usage`（按租户库）；新服务自带 DB 与独立 LLM Key，无法"沿用"。
* **Rationale & Recommendation:** 明确新服务自建用量表，或改为调用现有网关并说明鉴权与网络路径。

### M0"改过结构的 Sheet 仍通过校验"未给可枚举改动集 — 严重度: 🟢 Nit

* **Reviewer Lens:** implementation-readiness
* **Affected Scope:** §8.2 M0 第 393 行、§6.1 第 299 行
* **Discrepancy Description:** `validate()` 只校验 5 个 `REQUIRED` 页签，未知页签被忽略，"新增页签"本身不破坏校验；真正风险是三表编号集合必须一致——AI 追加新卡时若 Sheet1 与 CASE MANAGEMENT/SOURCE ARCHIVE 不在同一次写入同步追加，校验会失败。M0 未列新增页签名/列名/保护范围/写入顺序。
* **Rationale & Recommendation:** M0 交付物写成"新增 4 个页签的名称+列头+保护范围清单"，§6.3 写明"三表编号一致"为写后自检强制断言。

### 已可由代码确定，不应留作待确认 — 严重度: 🟢 Nit

* **Reviewer Lens:** codebase-details
* **Affected Scope:** §6.1 第 299 行
* **Discrepancy Description:** "需确认 `read_live_library.py` 遇到不认识页签是否忽略"——`validate()`（73–105 行）只遍历 5 个 `REQUIRED` 页签，未知页签既不报错也不参与校验。
* **Rationale & Recommendation:** 删除该待确认项，直接写"未知页签被忽略，新增页签不影响校验"。

### "A–F 分类"不是模型字段 — 严重度: 🟢 Nit

* **Reviewer Lens:** codebase-details
* **Affected Scope:** §1.1 第 46 行
* **Discrepancy Description:** `models/case.py` 无 A–F 枚举，分类实际落在 `assessment`（`content_type`/`archetype`）与 `legacy_archetype`。
* **Rationale & Recommendation:** 改为"A–F 分类存于 assessment/legacy_archetype"，避免读者以为有专用列。

### 影子运行行无编号、§10 状态标签不齐 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §8.2 第 397 行、§10 第 434/439–440 行
* **Discrepancy Description:** 影子运行插在 M3 与 M4 之间却无 M 编号，线性顺序暗示其在 M4 前完成，排期读法不唯一；§10 第 1–3 条用"已确认"，第 4 条无状态，第 5 条"默认"，格式不齐。
* **Rationale & Recommendation:** 影子运行给编号（如 M3.5）或注"并行轨，不占关键路径"；§10 统一状态标签（已确认/待确认/待办），待办补责任人与目标日期。

---

## 严重度计数

| 严重度 | 数量 |
| --- | --- |
| 🔴 Blocker | 7 |
| 🟡 Major | 23 |
| 🟢 Nit | 14 |

## 总体判断

这份计划目前不能直接开工：它是方案级叙述，不是可排期、可估工、可验收的实施文档。最关键的缺口有三类：(1) §8 缺文件边界、逐文件步骤、数据表 DDL 与测试计划，违反 Zero-Decision；(2) 文档的多条"现状/复用/凭据"前提与当前仓库相反（已有 Google Sheet 只读同步与读取器、`case_sheet_sync` 已存在且默认 6 小时间隔、现有系统无服务账号、"仅AI初评"并不会硬性阻止当 PR 骨架），M1 的 3–4 天与"只改两处"不成立；(3) 验收标准不可测且与 §10.3 已确认策略冲突（85% 无抽样口径、95–100 条与"允许低于 100"矛盾），M3/M4 无法判定通过。
