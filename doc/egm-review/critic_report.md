# Goldfish Review Report — Stage 7（Critic Review）

**Target:** `doc/case-library-autoupdate-service-plan-2026-12-08.md`（1–375 行，§0–§7）

**评审模式:** REVIEW（对抗式）  
**评审范围:** 第 1–375 行；§8 及之后（实施细节）不在本次范围。  
**用户目标:** 为现有 Threads 案例库增加自动更新机制——自动发现 dating 爆文、AI 判定、双周平衡约 100 条库存、人工可增删改兜底。判断方案设计是否成立、是否过度设计、是否与现有系统冲突。

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-design` | completed |
| `egm-structural` | completed |
| `egm-style` | completed |

## 总体结论

按现稿不具备进入实施的条件。方案的核心风险不在细节，而在三个前置项：第三方抓取与 PRD 原则 5 的冲突被降级成「§10 待确认」而非决策门；现状盘点与仓库已有实现不一致，导致工作量和架构判断失真；「只通过 Google Sheet 交换、用写锁防人机互踩」在目标介质上不可实现。此外，若干规则（时效兜底、首次超容、库存只降、复核容量）会在运行初期直接把系统推向文档自己声称要避免的失败状态。

以下发现已跨三个 reviewer 去重合并；严重度按「是否阻断实施/是否导致数据或品牌损坏」判定。

## 发现（Blocker → Major → Nit）

### 合规前提悬空，且第三方采集已被定为「主力」 — 严重度: 🔴 Blocker

* **Reviewer Lens:** design
* **Affected Scope:** §3.1（L144–150，尤其 L146）；§0（L18）；对照 PRD 原则 5（L45）与附录 E.1（L824）
* **Discrepancy Description:** §3.1 把「第三方公开数据接口」写成「主力，需你决定」，§0 也承认这与 PRD 原则 5「只走 Threads 官方 API；不用云手机或浏览器自动化」冲突。但文档同时说明官方通道即使过审也拿不到计数（L73、L148），即不存在完全合规的自动判定路径。冲突被留作待确认，而方案主体（采集器、指标跟踪、AI 判定、平衡器）全部建立在 A 通道可用之上。
* **Rationale & Recommendation:** 这是 go/no-go 前置项，不是可以后置的开放问题。应把「是否允许第三方采集」提为第 0 节决策门，并给出两条明确分支：允许时写明法务/供应商责任边界；不允许时把目标降级为「官方搜索发现 + 人工补录计数」，并说明此时 100 条/双周是否仍成立。当前写法会让读者误以为方案已获授权。

### 同一决策被标成「待定」与「已确认」两种相反状态 — 严重度: 🔴 Blocker

* **Reviewer Lens:** structural / style
* **Affected Scope:** §0 L18「需要你决定（§10）」；§5.3 L274「（已确认，见 §10）」；§10 第 1 条（L436）
* **Discrepancy Description:** §0 说合规冲突「需要你决定」，§5.3 说「已确认」，§10 又写「已确认（2026-12-08）」。同一决策在文内出现两种状态，读者无法判断方案是否已获授权、能否作为实施依据。
* **Rationale & Recommendation:** 决策状态必须单一来源。建议新增「关键决策与假设」小节，逐条记录决策内容、日期、影响范围与责任人；§10 只保留决策日志，删除「待确认/已确认」互相打架的措辞。

### 现状盘点基于过期基线，与仓库已有实现及文内另一处自相矛盾 — 严重度: 🔴 Blocker

* **Reviewer Lens:** design / structural / style
* **Affected Scope:** §1.2 L65；§6.1 L299；§0 L34；§6.4 L322–333；§1.2 L61
* **Discrepancy Description:** 文档称「Zip 里没有这个读取器，也没有任何 Google Sheet 代码」「没有任何采集代码」，并据此把「新增 Sheet 同步」列为待补。但仓库当前已存在 `backend/app/services/google_sheet_sync.py`（五页签同步、`run_due_case_sheet_sync`）、`scheduler.py` 已挂载 `case_sheet_sync`（L229/L264）、`read_live_library.py` 存在，`hot_topics.py` 已提供官方源热点采集。更直接的是文内矛盾：L65 说读取器不存在，L299 却问「`read_live_library.py` 遇到不认识的页签时是否忽略」。
* **Rationale & Recommendation:** 无论这些文件是否晚于文档写成，§1 的「缺口」结论与 4 周工期都建立在失真基线上，会重复实现已有能力并误判工作量。应注明基线快照（哪个 Zip/哪次提交），以仓库当前状态重做 §1，并把「扩展既有 sync」与「另写同步」明确区分。同时把 L299 的自问改为结论：`read_live_library.validate` 只遍历 `REQUIRED` 五项，未知页签本就被忽略。

### 缺备选方案评估（标准强制项） — 严重度: 🔴 Blocker

* **Reviewer Lens:** design / structural
* **Affected Scope:** §0–§7 全篇；§2 L80–123
* **Discrepancy Description:** `feature-spec-standard.md` 的 Alternatives Rule 要求证明其他可行设计已被考虑并以具体技术/范围理由否决。本文只在 §3.1 比较了三个采集通道，对核心架构没有任何「考虑并拒绝」：雷达直接经内部 API 写 backend DB、扩展现有 `google_sheet_sync`、Google Sheet 仅作人工工作台而雷达用数据库主存、双周批量 vs 持续补充，均未评估。
* **Rationale & Recommendation:** 读者无法判断「独立服务 + Sheet 唯一主库 + 单向同步」是否最简。建议新增「备选方案」小节，逐项给出否决理由（耦合、合规、成本、并发一致性）。这一项直接决定是否「过度设计」。

### 「仅AI初评」枚举未贯通，CASE-4 保护可被绕过 — 严重度: 🔴 Blocker

* **Reviewer Lens:** design
* **Affected Scope:** §4.1 L206；§6.4 L327；对照 `google_sheet_sync.py` L387、`assembly.py` L243–250
* **Discrepancy Description:** 文档要求 AI 新增案例写 `human_confirmation="仅AI初评"`，并依赖现有检索逻辑自动禁止其当 PR 骨架。但当前五页签同步只产出「已确认 / 未确认」（`google_sheet_sync.py` L387）；`_pick_skeleton_case` 的兜底条件是 `!= "仅AI初评"`，因此「未确认」会通过筛选，在无人工确认候选时可能被选为 PR 骨架，直接违反 CASE-4。`run_cl1_checks` 的 CL1-01 也只接受「已确认」，文档所说「只跑第 3–10 项」没有现成分支。
* **Rationale & Recommendation:** 枚举值、同步产物、骨架筛选、准入分支四者未对齐。应新增受控枚举并在所有写入路径强制写该标记，显式改造骨架筛选（白名单而非黑名单），并为 AI 案例提供专用准入分支与测试。

### Google Sheet 写锁是伪互斥，无法防止人机互踩 — 严重度: 🔴 Blocker

* **Reviewer Lens:** design
* **Affected Scope:** §6.2 L308；§6.3 L315–318；§6.4 L322
* **Discrepancy Description:** 方案用 `SYNC STATE` 的「写锁」协调雷达与现有系统，并称可防止人机互踩。但 Google Sheets 没有原子 compare-and-set；人在表格里编辑不会遵守锁；状态列又允许 AI 与人工都写，本质是 last-writer-wins。所谓「读之前检查锁」也无法阻止读到写了一半的工作簿。
* **Rationale & Recommendation:** 该机制在目标介质上不可实现。应改为单写者模型：雷达是唯一写者，backend 只读导出，人工只写受保护的人工列/决定列；或引入真正的事务中介（内部 API/DB），把 Sheet 降为展示与人工工作台。否则 §6 的一致性保证不成立。

### 时效型兜底规则 + 存量迁移会制造首期复核洪水 — 严重度: 🟡 Major

* **Reviewer Lens:** design / structural
* **Affected Scope:** §4.2 L210–212；§4.3 L233；§0 L20–21
* **Discrepancy Description:** §4.2 规定「看不出事件日期时用发帖日期 + 30 天」，而演示库最新一条发于 2026-10-18（L20）。按此规则 106 条在首期全部立即过期；虽有人工确认案例进复核的挡板，但会把上百条同时推入复核，与「不会删光」的安抚及复核容量假设直接冲突。
* **Rationale & Recommendation:** 文档用一个兜底规则重新引入了它自己警告的库存清零风险，只是从「自动删」变成「复核爆炸」。存量迁移应默认判常青型、迁移期不触发归档；时效兜底仅对明确带日期的事件生效，其余标「待人工判定」并限流。

### 首次运行 106→100 超容无收敛规则 — 严重度: 🟡 Major

* **Reviewer Lens:** design
* **Affected Scope:** §5.2 L259；§5.4 L277–279；对照 PRD 附录 C.3（L771）与 `config.py` `active_case_capacity_limit=100`
* **Discrepancy Description:** PRD 称 106 条全部「可用」，配置上限 100。按 §5.2「空位 = 100 − 剩余可用案例数」，首期空位为 −6；文档未说明哪 6 条降容、按何规则退役，§5.4 首次运行也未覆盖。
* **Rationale & Recommendation:** 用户目标就是「保持约 100 条」，收敛逻辑缺失属核心缺口。应补「首次降容」确定性规则（例如最低分且非人工确认的 AI 案例优先，全部入复核），并说明编号与归档记录如何保留。

### 置信度合成无算法、无阈值、无冲突消解 — 严重度: 🟡 Major

* **Reviewer Lens:** design
* **Affected Scope:** §4.3 L216–222
* **Discrepancy Description:** 「两次独立判定 + 规则信号 + 离门槛距离」三部分如何合成为高/中/低没有权重、阈值或冲突规则；「两种不同提示词或两个模型」中，同模型两种提示词并非真正独立，会虚高一致率。「只有高置信度自动执行」因此没有可执行判据。
* **Rationale & Recommendation:** 自动执行/复核分流完全依赖这个未定义函数。应给出确定性合成公式与阈值，明确哪些信号具否决权，并用影子运行实测一致率与误判率后再开启自动执行。

### 复核队列容量、SLA 与积压上限无依据 — 严重度: 🟡 Major

* **Reviewer Lens:** design
* **Affected Scope:** §4.3 L222–237；§2 L132–134
* **Discrepancy Description:** 9 类情况一律进复核、每日 10:00 推送、周一 09:00–18:00 否决窗口；文档未给复核 SLA、人力假设、单期容量，所述「≤15 条/期」在 1–375 行内无出处或测算。「没处理顺延下一期」会累积积压。
* **Rationale & Recommendation:** 人工兜底是目标的一部分，但吞吐被当作无限。应定义队列容量、优先级、积压上限与人力假设，并把「每期复核量」作为影子运行的必测产出。

### 绝对点赞门槛系统性偏置，与「以小博大」和形式库存目标冲突 — 严重度: 🟡 Major

* **Reviewer Lens:** design
* **Affected Scope:** §3.3 L162–175；§5.2 L266
* **Discrepancy Description:** 主/备用判据实际只用「绝对点赞 ≥ 5000」，而 L175 自己强调「小号爆文更能证明写法本身有效」；同时 §5.2 要求聊天截图类 ≥8、提问类 ≥12 的最低库存。绝对点赞门槛偏向大号与高曝光形式，可能使低曝光形式永远无法达标，「各形式不缺货」在采集层即不可达。
* **Rationale & Recommendation:** 引入点赞/粉丝比或按形式分档的门槛，并在影子运行中先验证各形式的达标率。否则平衡器的形式库存目标与采集判据自相矛盾。

### 达标证据链不可审计，且与人工补录标准不对称 — 严重度: 🟡 Major

* **Reviewer Lens:** design
* **Affected Scope:** §3.3 L169–173；§4.3 L228
* **Discrepancy Description:** 自动达标证据只是第三方抓取的「当时的数字」，没有来源、取数时间戳、原始响应快照或 hash，事后无法复核；而 §4.3 对「人工补录无截图」却要求证据。自动数据的可信度被默认高于人工数据。
* **Rationale & Recommendation:** 每次取数记录 `source / fetched_at / raw snapshot or hash`，支持抽检回放；人工补录与自动采集使用同一证据标准，避免双标。

### 库存只降不升：软规则暂停但硬规则仍持续退役 — 严重度: 🟡 Major

* **Reviewer Lens:** design
* **Affected Scope:** §5.3 L274–275
* **Discrepancy Description:** 流入不足时「只执行硬规则」，但硬规则（用满 5 次、热点过期）仍会持续退役；「低于 80 报警」只告警不阻断。多期后库存可跌破 80 并继续下降，直到可用骨架枯竭。
* **Rationale & Recommendation:** 设库存下限硬停：低于 80 暂停硬退役或改为人工确认，把「报警」升级为「阻断 + 人工介入」，并给出恢复条件。

### 新增列未约束追加位置，解析器按固定列位读取 — 严重度: 🟡 Major

* **Reviewer Lens:** design
* **Affected Scope:** §6.1 L290；§6.2 L302–310；对照 `google_sheet_sync.py` 的固定列读取
* **Discrepancy Description:** 文档只说 CASE MANAGEMENT「新增列」，未要求追加到末尾。现有解析按固定列位/固定表头取值，任何插列都会让字段错位，§6.3 的自检未必能发现。
* **Rationale & Recommendation:** 定义列契约与结构版本号，强制新列一律末尾追加，并在同步时校验表头与版本号；结构变更走显式迁移而不是人工插列。

### 回滚不可执行：Drive 副本不等于原地恢复 — 严重度: 🟡 Major

* **Reviewer Lens:** design
* **Affected Scope:** §6.3 L317–318
* **Discrepancy Description:** 「用 Drive API 复制工作簿作为快照，出问题一键回滚」未定义回滚是替换主库文件还是把值批量拷回原表。后者本身可能再次部分失败或产生竞态；「自检不通过就回滚」也缺具体流程与人工确认点。
* **Rationale & Recommendation:** 明确「以副本为新主库」的切换步骤、通知与人工确认，并演练一次。这是防止整库损坏的最后一道闸，当前描述不可操作。

### 用量回写破坏 CASE-1 只读不变量，凭据模型未设计 — 严重度: 🟡 Major

* **Reviewer Lens:** design
* **Affected Scope:** §6.4 L328；对照 PRD CASE-1（L392）与 `google_sheet_sync.py` 匿名只读导出
* **Discrepancy Description:** 现有读取器用匿名 `export?format=xlsx` 只读，无凭据。写回系统用量页需要服务账号与编辑权限，但密钥管理、最小权限、轮换、写审计均未设计；这也是对 CASE-1「系统不回写 Sheet」的直接突破，超出「唯一例外」一句话所能覆盖。
* **Rationale & Recommendation:** 单独给出凭据获取/保管/轮换方案、仅写单页签的强制约束、写操作审计，并确认这是经批准的 PRD 例外（需同步修订 PRD，而不只是方案注释）。

### 「立即触发同步」缺机制，实际轮询最多滞后 1 小时 — 严重度: 🟡 Major

* **Reviewer Lens:** design / structural
* **Affected Scope:** §2 L133–136；§6.4 L322；§6.3 L315
* **Discrepancy Description:** 时间线要求「平衡完成后再立即触发同步」「19:00 前同步完成」，但雷达与 backend 只经 Sheet 交换，backend 仅每小时轮询；所谓立即触发没有机制，靠 `SYNC STATE` 标志位仍是轮询。§6.3 要求「读之前检查锁」，§6.4 改造清单却没有读侧锁校验。
* **Rationale & Recommendation:** 要么定义完成标志并缩短轮询，要么接受「最长 1 小时」并修正时间线；同时把读锁检查写入 §6.4 改造项，明确获取失败时的行为（等待/告警/保留旧库）。

### 原帖失效自动归档过激进，且「作者要求移除」不可检测 — 严重度: 🟡 Major

* **Reviewer Lens:** design
* **Affected Scope:** §5.1 L250；§3.4 L183；对照 `admission._check_url_live`
* **Discrepancy Description:** 「原帖删除或作者要求移除 → 自动归档」。现有 `_check_url_live` 把网络错误、非 2xx 一律判失败，瞬时 404/超时会触发误杀；「作者要求移除」没有任何数据来源或检测机制。
* **Rationale & Recommendation:** 要求连续多次确认或隔期复核才归档，且一律先入复核；「作者要求移除」改为人工登记事件，不进入自动路径。

### 接口与改动清单口径自相矛盾 — 严重度: 🟡 Major

* **Reviewer Lens:** design / structural / style
* **Affected Scope:** §0 L7、L34；§2 L120–123；§6.4 L329–330
* **Discrepancy Description:** L7/L34 称「雷达与现有系统只通过 Google Sheet 交换」「现有系统只改两处」，但 §6.4 又写「通过案例雷达的接口写进 Sheet」（HTTP 第二通道），实际改造至少含同步任务、用量回写、案例库页面写操作改道、新字段四组。工作量口径被系统性低估。
* **Rationale & Recommendation:** 统一为单一交互面（要么 Sheet，要么内部 API），并把改动清单与工期如实列出。否则 4 周估算没有可信基础。

### 「复用表头别名 / 不用改表」不成立 — 严重度: 🟡 Major

* **Reviewer Lens:** design
* **Affected Scope:** §1.1 L46–54；§6.1 L324；§6.4 L332
* **Discrepancy Description:** Sheet1 是多行卡片（PRD 附录 C.2），而 `case_importer.py` 按扁平表首行表头解析；真实五页签同步对新建案例直接写 `assessment={}`，五维、元素、爆点、分类并未从卡片导入，只读了少量字段。`ReferenceCase` 也没有 A–F 分类与「人设匹配」字段（只有 `form`/`legacy_archetype`）。
* **Rationale & Recommendation:** 「AI 判定输出直接对齐、现有系统不用改表」缺乏依据。应列出新增列/JSON 映射清单，扩展五页签解析器（不要复用扁平解析器），并明确 A–F 分类与跨类型机制的落库字段。

### 无调用量、成本与配额估算 — 严重度: 🟡 Major

* **Reviewer Lens:** design
* **Affected Scope:** §0–§7；§6.3 L316
* **Discrepancy Description:** 每 4 小时采集 97 个作者 + 20 关键词×2、每 6 小时×48 小时跟踪、双模型判定、Drive 截图存储、Sheets 写入、双周整本快照——均无调用量、费用、配额预算。§6.3 只笼统说「避免触发每分钟配额」。
* **Rationale & Recommendation:** 给出每期采集/判定/存储/配额的量化估算与限额触发策略，并把成本列为方案可行性的一部分（第三方接口按量计费时尤其关键）。

### 必备章节缺失：非目标、假设与依赖、失败模式、验收与成功指标 — 严重度: 🟡 Major

* **Reviewer Lens:** structural / design
* **Affected Scope:** §0–§7 全篇
* **Discrepancy Description:** 没有独立的 Non-goals、假设与依赖、失败模式、验收标准与成功指标段落。§2 L118–123 的「不做」是组件职责，不是功能非目标；依赖散落 §1.2/§3.1；失败模式散落 §6.3；验收只在 §8（超出范围）。
* **Rationale & Recommendation:** 按 `feature-spec-standard.md` 补齐五节。成功指标至少覆盖：采集命中率、判定精确率、误杀率、复核积压、库存稳定度、单位成本。

### 候选生命周期 28 天与「最近 14 天」冲突，候选存储模型不清 — 严重度: 🟡 Major

* **Reviewer Lens:** style / structural
* **Affected Scope:** §4.3 L237；§5.2 L260；§2 L88–89；§6.1 L293
* **Discrepancy Description:** §4.3 说候选在池里 28 天过期，§5.2 说池里是「最近 14 天判为适合……以及上期没用完的」。一个 20 天未处理的候选是否仍可入库，读者无法判断。同时 §2 的内部 POOL、§6.1 的 AI INBOX、§4.3 的「复核队列」三者是同一存储还是镜像、谁写谁读，均未定义。
* **Rationale & Recommendation:** 拆成「入池年龄」与「过期年龄」两条独立规则；给出候选数据模型与流向（雷达 DB ↔ AI INBOX 的同步方向与字段所有权）。

### 各形式最低库存数值与 PRD 现有分布冲突且无出处 — 严重度: 🟡 Major

* **Reviewer Lens:** style / structural
* **Affected Scope:** §5.2 L266；对照 PRD 附录 C.4
* **Discrepancy Description:** 文档举例「聊天截图类主体案例不少于 8 条、提问类不少于 12 条」，但评审比对 PRD 附录 C.4 现有分布，提问类仅约 6 条。若该数字成立，初始即不可能满足最低库存，且 8/12 两个数字没有任何推导依据。
* **Rationale & Recommendation:** 在 §5 给出完整的「形式 × 最低库存」初始表，每个数字注明依据（现有分布 + 冷却/上限反推），并说明不满足时的处理。请以 PRD 附录 C.4 实际分布复核后再定值。

### 「用满 5 次」计数口径冲突，且库内案例无评分 — 严重度: 🟡 Major

* **Reviewer Lens:** structural
* **Affected Scope:** §5.1 L247；§6.1 L290；§5.2 L267；对照 PRD 附录 C.3（L774）
* **Discrepancy Description:** §5.1 用「系统发布使用次数」，SYSTEM USAGE 也是「发布使用次数」，但 CASE MANAGEMENT 的「使用次数」按 PRD 附录 C.3 是「已用于成稿」。同一工作簿存在两个口径，退役规则未说明读哪一列。另一方面，§5.1/§5.2 的「评分最低」「最弱的可替换案例」需要库内案例评分，而综合分只定义给候选，库内没有分数来源，替换规则无法执行。
* **Rationale & Recommendation:** 指定唯一数据源与换算规则；库内评分可复用 `usage_count / reject_count / skeptic_count` 构造确定性排序，或显式定义评分函数。

### 主/备用判据标签与运行现实相反；硬/软规则术语未定义 — 严重度: 🟡 Major

* **Reviewer Lens:** structural
* **Affected Scope:** §3.3 L165–166 vs §0 L13–14；§5.3 L274；§5.1 规则表 L245–252
* **Discrepancy Description:** §0 说自动流程按点赞判定、浏览量仅人工补录；§3.3 却把浏览量列为「主判据」、点赞为「备用判据」，自动流程实际永远走「备用」。§5.3 突然使用「硬规则/软规则」，§5.1 规则表未标注每条属于哪类，读者无法判断哪些会自动执行。
* **Rationale & Recommendation:** 改名为「自动判据 / 人工佐证」或调整主备顺序；在 §5.1 规则表增加「类型（硬/软）」列，并在首次出现处定义。

### 外部引用不可追溯，代码路径前缀不一致 — 严重度: 🟡 Major

* **Reviewer Lens:** structural / style
* **Affected Scope:** L3；L46–54；L150；L175
* **Discrepancy Description:** L3 引 `docs/PRD-v5.1-draft.md`，仓库实际为 `doc/PRD-v5.1-edit.md`；L150、L175 引用的两份 research 文档在仓库内未找到。L46 写 `backend/app/models/case.py`，L47–54 却省略 `backend/app/`，而 L3 声明路径相对 Zip 根目录，后者无法解析。
* **Rationale & Recommendation:** 统一为可解析路径（`doc/...`、`backend/app/...`），引用的外部文档要么补入仓库要么删除，避免决策者按错误路径查找。

### 与同日 daily-post-autopilot 计划的采集边界缺失 — 严重度: 🟡 Major

* **Reviewer Lens:** structural
* **Affected Scope:** §1.2 L61；§3 全节；对照 `doc/daily-post-autopilot-plan-2026-12-08.md` 与 `hot_topics.py`
* **Discrepancy Description:** daily-post-autopilot 计划的 §5 已定义 HOT 热点雷达与关键词/热点采集（`hot_topics` 表），与本方案 §3 在「话题/热点发现」上重叠；该计划还指出 106 条案例全为 dating、无法支撑非 dating 日常贴，而本方案继续维持 dating-only 库容。两文互不引用，职责与候选是否共用不明。
* **Rationale & Recommendation:** 在 §1 或 §2 增加边界说明：谁负责哪类发现、`hot_topics` 与案例雷达的候选是否共用、dating-only 库容是否是长期约束。否则会出现两套采集器与两套候选池。

### 「页」指代歧义；「照旧在案例卡片手填」与同步覆盖冲突；权限口径三处不一致 — 严重度: 🟡 Major

* **Reviewer Lens:** structural / style
* **Affected Scope:** §6.1 L289–297；§7.1 L338、L342–347；§6.4 L329–330；§0 L7；§7.2 L359
* **Discrepancy Description:** §6.1 把 Sheet1、CASE MANAGEMENT 称为页签；§7.1 用「案例卡片里手填」「案例管理页」「AI 候选页」描述操作；§6.4 又要求系统 `/library/cases` 写操作改道 Sheet。读者分不清是 Sheet 页签还是系统 UI。§7.1 说「照旧在案例卡片里手填」，与 §6.4「否则在系统里改的内容会被下次同步覆盖」直接矛盾。权限上，§0 L7 说「人工可以随时新增、删除、修改」，§7.2 却规定仅管理员可决定入库/归档/恢复与修改内容，内容运营只能提名；§7.1 标题「人工能做什么」又把统一角色当成无差别主体。
* **Rationale & Recommendation:** 区分「Sheet 页签」与「系统页面」两套命名，删除或改写「照旧手填」；§7.1 改为「管理员能做什么」或每行标注角色，并与 §0、§7.2 的权限表述统一。

### §0「三件事」遗漏最大不确定性，读锁要求未落到改造清单 — 严重度: 🟡 Major

* **Reviewer Lens:** structural
* **Affected Scope:** §0 L9–21；§5.3 L272；§6.3 L315；§6.4 L322–332
* **Discrepancy Description:** 概览只讲浏览量、合规、过期三点，未提「真实流入量未知」——这是直接决定 100 条目标能否达成、且需影子运行才能回答的最大不确定性。另 §6.3 要求现有系统读前检查锁，§6.4 改造清单没有对应项，`google_sheet_sync.py` 当前也不检查任何锁。
* **Rationale & Recommendation:** 把流入量列为第 1 件要知道的事，并写明「若流入不足，目标如何降级」；把读锁校验写入 §6.4 改造清单与验收项。

### 文风：口号化标题与不可验证断言 — 严重度: 🟡 Major

* **Reviewer Lens:** style
* **Affected Scope:** L5「一页看懂」；L7「保持在 100 条左右」；L20「删光整个库」；L175「小号爆文更能证明写法本身有效」
* **Discrepancy Description:** 「一页看懂」是营销口号，不含操作含义；「100 条左右」与硬上限 100、空位公式（L259）、低于 80 报警自相矛盾；「删光整个库」为夸张表述；「小号爆文更能证明写法本身有效」是不可验证的过度断言，且与绝对点赞门槛的实际做法冲突。
* **Rationale & Recommendation:** 标题改「摘要」或「结论与待决策事项」；删除「左右」，明确是「上限 100、下限报警 80」；「小号爆文」只作为排序加分信号，不宣称证明写法有效。

### 文风：未定义术语、单位体例与中英混排不统一 — 严重度: 🟡 Major

* **Reviewer Lens:** style / structural
* **Affected Scope:** L14/L166/L165/L228（数字）；L195–196（品牌包、Hook 与新颖度）；L54/L206/L327（PR 骨架）；L266（7 天冷却）；L31/L260/L266（候选池、形式缺货）；L7/L131 vs L204/L222（拿不准 vs 置信度）
* **Discrepancy Description:** 数字体例混用「5000 / 5,000」「30 万 / 300,000 / 32 万」；「品牌包」「PR 帖 / PR 骨架」「7 天冷却」「候选池」「形式缺货」首次出现均未定义；五维维度名「Hook 与新颖度」漏字，PRD 为「Hook 与概念新颖度」，写回主库必须一致；「拿不准」与「高/中/低置信度」两套术语没有映射。
* **Rationale & Recommendation:** 全篇统一千分位或全用「万」；增加术语表并明确「拿不准 = 中或低置信度」；维度名与 PRD 逐字对齐；「7 天冷却」补一句出处或定义。

## 🟢 Nit

### 关键词数量与列举不符 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §3.2 L154
* **Discrepancy Description:** 称「初始约 20 个」，实际列举 15 个。
* **Rationale & Recommendation:** 改为「15 个示例如下，可按需扩充」或补齐到 20 个。

### 页签命名风格不一致，「三张案例表」未指明 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §6.1 L289–297；L299
* **Discrepancy Description:** 部分页签带中文副名（`SOURCE ARCHIVE｜原帖存档`），部分不带（`CASE MANAGEMENT`）；「三张案例表」未说明是哪三张。
* **Rationale & Recommendation:** 统一命名规则；直接列出三张表名（Sheet1 / CASE MANAGEMENT / SOURCE ARCHIVE）。

### 中英间距与空格不统一 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** L206、L327
* **Discrepancy Description:** 「仅AI初评」紧排，而全文其余如「48 小时」「AI 判定」带空格。
* **Rationale & Recommendation:** 统一中英混排规则；枚举值本身可保留紧排，但需在术语表注明。

### 口语与夸张措辞 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** L20、L195、L237、L251、L272、L279
* **Discrepancy Description:** 「删光」「不苦哈哈地控诉」「白话」「挤出」「来量」「那个周一」等口语化表达混入技术方案；L195 还有「契合「让契合的人轻松见面」」的重复。
* **Rationale & Recommendation:** 改为中性技术表述，保留具体含义而非语气。

### 「把握度」与「置信度」并置未界定 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §4.3 L216
* **Discrepancy Description:** 同一段出现「模型自己报的把握度」与「置信度」，未说明差异。
* **Rationale & Recommendation:** 统一为「置信度」，或明确「模型自报把握度」只是其中一个输入信号。

### JSON 字段是建议还是定案不明 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §6.4 L332
* **Discrepancy Description:** 「可以放在 `reference_cases.assessment` 这个 JSON 字段里」语气是建议，但被当作结论支撑「不用做数据库迁移」。
* **Rationale & Recommendation:** 明确为定案并给出读写路径，或标为待定并列入开放问题。

### 「美国市场 / 英文」的判定方法未交代 — 严重度: 🟢 Nit

* **Reviewer Lens:** style / design
* **Affected Scope:** §3.2 L158；§3.3 L167
* **Discrepancy Description:** 过滤条件写入规则，但作者地区与语言如何判定（作者资料、文本检测、人工）没有说明，采集器无法落地。
* **Rationale & Recommendation:** 补充判定字段与阈值，并把误判处理写进复核规则。

### mermaid 图无图例且缺关键节点 — 严重度: 🟢 Nit

* **Reviewer Lens:** structural
* **Affected Scope:** §2 L82–116
* **Discrepancy Description:** 使用 COL/TRK/ARC/ANA/POOL/CUR/DB 等缩写但无图例；缺 §6.3 依赖的 `SYNC STATE` 与快照机制。
* **Rationale & Recommendation:** 补图例与状态节点，使图与 §6.3 的写锁/快照描述一致。

### 编号分配无并发保护 — 严重度: 🟢 Nit

* **Reviewer Lens:** design
* **Affected Scope:** §5.2 L268
* **Discrepancy Description:** 「新案例编号从当前最大号往后接」未定义原子分配；人工与雷达同时新增卡片可能撞号，而「编号永不复用」是硬约束。
* **Rationale & Recommendation:** 由雷达集中分配编号、人工仅提名，或引入全局计数器页签串行化。

### 跟踪准入启发式无依据 — 严重度: 🟢 Nit

* **Reviewer Lens:** design
* **Affected Scope:** §3.3 L171
* **Discrepancy Description:** 「发帖 6 小时内点赞过 500 则进入跟踪」与目标（48h ≥5000）的比例关系无推导；晚发现、低点赞的潜在爆文不会被跟踪，存在召回偏差。
* **Rationale & Recommendation:** 明确跟踪准入的滑窗/轨迹判据，并用影子运行校准，避免系统性漏采。

### 角色表「—」含义不明 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §2 L121–123
* **Discrepancy Description:** 「不做」列用「—」，无法区分「不适用」与「无限制」。
* **Rationale & Recommendation:** 改为「不适用」「无此权限」等明确措辞。

### 标题层级不统一 — 严重度: 🟢 Nit

* **Reviewer Lens:** structural
* **Affected Scope:** §0 L9、L23、L36
* **Discrepancy Description:** **目标**、**方案**、**工期** 以粗体充当小节，而 §1–§10 用 H2/H3。
* **Rationale & Recommendation:** 改为正式标题或统一为粗体摘要，保持层级一致。

### 「题材」与「形式」混用 — 严重度: 🟢 Nit

* **Reviewer Lens:** style
* **Affected Scope:** §5.2 L266
* **Discrepancy Description:** 同一段先用「形式」，后说「每种题材都要有可用骨架」，两个概念未界定关系。
* **Rationale & Recommendation:** 统一为「形式」，若「题材」是另一维度则单独定义。

---

**统计:** 🔴 Blocker × 6，🟡 Major × 26，🟢 Nit × 13，合计 45 条（原始 82 条经去重合并）。
