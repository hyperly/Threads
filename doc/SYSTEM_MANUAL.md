# Threads 内容运营核心系统（SaaS 版）完整使用与架构说明书

> **适用版本**：v0.4.0（多租户 SaaS 全闭环版）  
> **系统定位**：面向品牌方与内容运营代理商的多租户 Threads 内容生产、质量审核、智能排期、合规发布与互动复盘系统。  
> **技术栈**：FastAPI + SQLAlchemy 2.0 + Alembic（Python 3.14）｜ Next.js 15 App Router + TypeScript + Tailwind + TanStack Query ｜ PostgreSQL 16（支持行级安全 RLS）+ Redis + S3/R2。

---

## 目录

1. [系统总体架构与页面地图](#1-系统总体架构与页面地图)
2. [多用户、多租户与权限体系详解（重点）](#2-多用户多租户与权限体系详解重点)
   - [2.1 三层租户数据隔离模型](#21-三层租户数据隔离模型)
   - [2.2 精简双角色权限矩阵（管理员 vs 内容运营）](#22-精简双角色权限矩阵管理员-vs-内容运营)
   - [2.3 认证、可吊销会话、CSRF 与工作区 API Key](#23-认证可吊销会话csrf-与工作区-api-key)
   - [2.4 多用户日常协作全流程操作指南](#24-多用户日常协作全流程操作指南)
   - [2.5 平台运营后台与合规风控（独立鉴权）](#25-平台运营后台与合规风控独立鉴权)
3. [端到端内容生产、审核与发帖全流程（重点）](#3-端到端内容生产审核与发帖全流程重点)
   - [3.0 发帖前置条件检查清单](#30-发帖前置条件检查清单)
   - [3.1 第一步：异步生成候选稿件（Studio）](#31-第一步异步生成候选稿件studio)
   - [3.2 第二步：三栏审核台与四层质检（Review）](#32-第二步三栏审核台与四层质检review)
   - [3.3 第三步：分时区智能排期（Schedule）](#33-第三步分时区智能排期schedule)
   - [3.4 第四步：高可靠两段式发布与熔断防护（Publish）](#34-第四步高可靠两段式发布与熔断防护publish)
   - [3.5 第五步：发帖后互动、记忆库、复盘与删帖闭环（Inbox & Insights）](#35-第五步发帖后互动记忆库复盘与删帖闭环inbox--insights)
4. [商业化能力：LLM 网关、套餐账单与运维部署](#4-商业化能力llm-网关套餐账单与运维部署)
5. [关键环境变量与启动命令速查](#5-关键环境变量与启动命令速查)

---

## 1. 系统总体架构与页面地图

### 1.1 运行拓扑

```text
浏览器 / 外部集成
   │  (HttpOnly Session Cookie + Double-Submit CSRF / X-API-Key / X-Platform-Admin-Key)
   ▼
Next.js 15 前端工作台 (:3000) ──► FastAPI 业务 API (:8001)
                                      ├── 多租户 ORM 隔离拦截 + PG RLS 双键上下文
                                      ├── 异步任务入队 (AsyncJob) + SSE 实时进度流
                                      ├── 多厂商 LLM 网关 / BYOK + 提示词版本控制
                                      ├── Stripe REST Checkout / Portal / Webhook
                                      └── SMTP / Resend 事务邮件发信
                                      │
                                      ▼
                     PostgreSQL 16 (或本地 SQLite) + Redis + S3/R2
                                      ▲
                                      │
                     多角色后台 Worker (`python -m app.workers.runner`)
                       ├── generation : 异步生成与配图渲染
                       ├── publish    : 原子认领定时任务 + 指数退避重试
                       ├── data       : 每日粉丝快照 + D1/D3/D7 互动回采
                       └── scheduler  : 分布式选主扫码派发 + Token 自动续期
```

### 1.2 核心页面导航一览

| 所属分组 | 页面路由 | 核心用途 | 访问权限 |
| --- | --- | --- | --- |
| **工作台** | `/` | 今日概览、4 步新手引导横幅、账号健康与 PR 配比仪表盘 | 全员（登录用户） |
| **工作台** | `/review` | 三栏式人工审核台（参考案例对照 / 成稿预览 / 人设与质检） | 全员（管理员 / 内容运营） |
| **工作台** | `/schedule` | 分账号本地时区排期日历、PR 占比监控、定时/立即发布 | 全员（管理员 / 内容运营） |
| **工作台** | `/inbox` | 已发帖评论同步、质疑自动识别、回复草稿审核与删帖 | 全员（管理员 / 内容运营） |
| **内容生产** | `/studio` | 异步多变体创作台（SSE 实时流进度、LLM 模型角标、历史任务载入） | 全员（管理员 / 内容运营） |
| **内容生产** | `/drafts` | 全部候选稿件状态检索（待审 / 需修改 / 已通过 / 已打回） | 全员（管理员 / 内容运营） |
| **数据** | `/insights/posts` \| `growth` \| `elements` | 帖子表现复盘、涨粉曲线、参考元素效果回写 | 全员（管理员 / 内容运营） |
| **素材与规则** | `/library/cases` \| `insertions` | 案例库检索（增删改、准入特批、导入归档限管理员）与植入语料 | 检索全员 / 案例库写限管理员 |
| **素材与规则** | `/personas` \| `/brand` | 人设管理与品牌包/市场包版本化配置与回退 | 品牌写与回退限管理员 |
| **设置** | `/settings/accounts` | Threads 账号 OAuth 2.0 一键绑定、时区与发帖时间窗 | 管理员 |
| **设置** | `/settings/organization` | 组织治理（演练模式/四眼原则）、BYO Meta App、API Key、邀请、客服授权、GDPR 导出/注销 | 管理员（注销限所有者） |
| **设置** | `/settings/llm` | LLM 供应商路由、企业 BYOK 密钥、Token/USD 预算、提示词版本库 | 管理员 |
| **设置** | `/settings/members` | 团队成员账号创建、角色分配（管理员 / 内容运营）、密码重置与启停 | 管理员 |
| **设置** | `/settings/billing` | 4 档套餐、14 天试用横幅、用量仪表盘、超额硬限流与 Stripe 结账/门户 | 管理员 |
| **设置** | `/settings/audit` | 独立不可变安全审计事件流（`Before/After Diff`）+ SIEM CSV 导出 | 管理员 |
| **自助入口** | `/register` | 新租户自助注册开通（14 天试用）或凭一次性令牌接受团队邀请 | 公开 |
| **平台运维** | `/platform` | 全局发布急停开关、Feature Flags、租户启停、任务重试、Prometheus 指标 | 平台运维（独立密钥） |

---

## 2. 多用户、多租户与权限体系详解（重点）

### 2.1 三层租户数据隔离模型

系统采用 **「组织（Organization / Tenant） → 工作区（Workspace） → 业务实体」** 的三层多租户隔离架构（[tenancy.py](file:///g:/CodeHub/Threads/backend/app/core/tenancy.py)、[models/tenancy.py](file:///g:/CodeHub/Threads/backend/app/models/tenancy.py)）：

1. **组织（Organization，`tenant_id`）**：计费、安全策略与合规边界（例如一家公司或代理商一个组织）。组织级配置包含：
   - `dry_run_mode`：租户级演练模式开关（开启后客户端无法绕过）；
   - `require_four_eyes` / `require_four_eyes_pr`：四眼审核开关；
   - `TenantLlmConfig`（LLM 网关路由与 BYOK 密钥）与 `TenantMetaApp`（企业自带 Meta App）。
2. **工作区（Workspace，`workspace_id`）**：同一组织内可按客户、品牌或国家矩阵拆分多个完全隔离的工作区（例如「北美客户 A」「欧洲客户 B」）。每个工作区拥有各自独立的品牌包、人设、Threads 账号、稿件库、排期任务与发帖记忆。
3. **成员关系（Membership）**：同一个用户账号可以按不同工作区的 `Membership` 记录加入不同工作区并拥有各自角色。
4. **共享 vs 私有作用域**：
   - **严格私有表（`TenantScoped`）**：`accounts`、`personas`、`brands`、`candidates`、`publish_tasks`、`post_memories`、`post_comments`、`audit_logs`、`jobs` 等全部强制按 `(tenant_id, workspace_id)` 过滤与写入校验；
   - **平台公共精选 + 租户私有表（`SharedOrTenantScoped`）**：`reference_cases`、`case_elements`、`insertion_language_samples`、`prompt_templates` 允许平台提供 `tenant_id IS NULL` 的公共精选模板（租户只读引用，禁止修改或归档），同时支持租户自建私有案例与提示词版本。
5. **四重隔离防线**：
   - **请求绑定**：每次请求由 `require_auth` 校验 Cookie 或 API Key，并将已校验成员归属的 `(tenant_id, workspace_id)` 绑定到当前数据库 `Session`（禁止信任请求体里伪造的租户字段）；
   - **ORM 查询自动过滤**：通过 SQLAlchemy `do_orm_execute` + `with_loader_criteria` 为所有 SELECT/UPDATE/DELETE 自动注入 `(tenant_id, workspace_id)` 条件（跨租户访问直接返回 `404`）；
   - **ORM 写入越权拦截**：`before_flush` 监听自动填充并严禁跨租户/跨工作区写入或篡改归属；
   - **PostgreSQL 原生 RLS 兜底**：在 PG 生产库通过 `app.tenant_id` 与 `app.workspace_id` 会话 GUC 开启 `ENABLE + FORCE ROW LEVEL SECURITY`。

---

### 2.2 精简双角色权限矩阵（管理员 vs 内容运营）

为兼顾企业安全合规与小团队日常运营效率，系统将角色精简为 **「管理员 (`admin`)」** 和 **「内容运营 (`operator`)」** 两个清晰角色（内部保留 `owner` 组织创建者防误删保护，以及历史角色 `reviewer` / `editor` 向 `operator` 的无缝兼容映射，见 [permissions.py](file:///g:/CodeHub/Threads/backend/app/core/permissions.py)）：

| 功能模块 / 操作权限 | 管理员 (`admin` / `owner`) | 内容运营 (`operator`) | 说明与风控边界 |
| --- | :---: | :---: | --- |
| **工作台总览、创作台、草稿库、数据复盘** | 允许 | 允许 | 完整内容创作与查看权限 |
| **一般帖子自主复核**（待审核通过/打回/编辑/局部重生成） | 允许 | 允许 | 若组织开启四眼审核，作者不可审批自己起草的稿件 |
| **排期日历、定时发布、立即触发发帖与取消排期** | 允许 | 允许 | 统一由运营闭环把控发帖节奏 |
| **互动收件箱**（同步评论、生成回复草稿、复核发送回复、忽略、删帖） | 允许 | 允许 | 评论回复与日常运营一贯到底 |
| **人设配置与帖子记忆库维护** | 允许 | 允许 | 维护写作风格与事实记忆 |
| **案例库只读检索 & CL-1 预检** | 允许 | 允许 | 运营可检索案例并在创作台引用 |
| **案例库复核准入 / 特批放行 / 编辑 / 批量导入 / 归档与恢复** | **仅管理员** | 禁止 (`403`) | 案例库决定全站生成基线质量，需管理员统一复核把关 |
| **品牌包 & 市场包新建、编辑、版本回退** | **仅管理员** | 禁止 (`403`) | 防止误改品牌合规红线与禁用词 |
| **Threads 账号绑定（OAuth）、Token 校验/刷新与启停** | **仅管理员** | 禁止 (`403`) | 保护长效 OAuth Token 凭据安全 |
| **成员账号管理、团队邀请、工作区 API Key 签发/吊销** | **仅管理员** | 禁止 (`403`) | 防止权限横向/纵向越权 |
| **LLM 网关、BYOK、BYO Meta App、套餐账单、组织治理** | **仅管理员** | 禁止 (`403`) | 涉及计费与全局风控开关 |
| **全站不可变审计日志查看 & SIEM CSV 导出** | **仅管理员** | 禁止 (`403`) | 审计合规专有权限 |
| **永久注销组织（`DELETE /api/v1/organization`）** | **仅组织 Owner** | 禁止 (`403`) | 普通管理员也不可越权修改或删除 Owner 账号 |

---

### 2.3 认证、可吊销会话、CSRF 与工作区 API Key

1. **开发免登 vs 团队认证模式**：
   - 本地开发默认 `API_AUTH_ENABLED=false`：免登进入默认工作区 `org_default / ws_default`，且仍支持通过顶部工作区下拉框或 `/register` 切换并体验不同工作区的隔离数据（[security.py](file:///g:/CodeHub/Threads/backend/app/core/security.py) `resolve_local_dev_user`）；
   - 对外/团队部署必须设置 `API_AUTH_ENABLED=true`：所有业务接口强制校验登录态，前端未登录时自动弹出 [AuthGate.tsx](file:///g:/CodeHub/Threads/frontend/src/components/biz/AuthGate.tsx)（支持「登录 / 注册组织 / 接受邀请」三标签切换）。
2. **密码与可吊销服务端会话**：
   - 密码使用 **PBKDF2-HMAC-SHA256（260,000 次迭代 + 随机盐）** 哈希存储；
   - 登录后签发 **HMAC-SHA256 签名 `HttpOnly; SameSite=Lax` Cookie（`threads_session`）**，同时在 `user_sessions` 表记录 `token_hash`、IP 与 User-Agent；
   - 退出登录（`/auth/logout`）、修改密码（`/auth/change-password`）、管理员停用成员或点击右上角菜单 **「踢出全部在线设备」（`/auth/logout-all`）** 时，服务端立即把对应会话标记 `revoked_at`，彻底杜绝旧 Cookie 重放；
   - 认证接口内置滑动窗口限流（登录/注册每分钟 10 次返回 `429`）。
3. **Double-Submit CSRF 防护**：
   - 开启 `CSRF_PROTECTION_ENABLED=true` 时，登录后下发可读 Cookie `threads_csrf`，前端 [client.ts](file:///g:/CodeHub/Threads/frontend/src/lib/api/client.ts) 自动为所有写请求（`POST/PUT/PATCH/DELETE`）附带 `X-CSRF-Token` 请求头完成双重校验。
4. **工作区级 API Key（`X-API-Key: thk_...`）**：
   - 管理员可在 `/settings/organization` → **「API Keys」** 签发自动化集成密钥，绑定角色（`admin` / `operator`）及可选细粒度 `scopes` 与过期天数；
   - 明文 Key 仅在创建当次返回一次，数据库仅保存 SHA-256 哈希；跨工作区使用同一 API Key 将被拦截返回 `403`。

---

### 2.4 多用户日常协作全流程操作指南

#### 场景 A：新客户自助注册开通（14 天试用）
1. 访问 `/register`（或未登录时在登录弹窗点击 **「注册组织」**）。
2. 填写 **组织名称**、**首个品牌名称**、**目标市场**（如 `US`）、**账单邮箱** 与 **Owner 用户名/密码**。
3. 后端接口 `POST /api/v1/auth/register` 在同一事务中自动开通：
   - 独立 `Organization`（**默认开启 `dry_run_mode=true` 防误发保护**）+ 首个 `Workspace` + `Owner` 账号；
   - 14 天免费试用订阅（`plan_key="trial"`，`status="TRIAL"`）；
   - 初始化品牌包 `v1` 并自动签发登录 Cookie；
4. 跳转首页 `/` 后顶部自动展示 **「4 步新手上线引导清单」**（配置品牌包 → 创建人设 → OAuth 绑定账号 → 完成首次发帖），全部完成后自动隐藏。

#### 场景 B：邀请团队成员加入工作区（支持自动发信）
1. **方式一（管理员直接建号）**：管理员前往 `/settings/members` → 点击 **「新建成员」** → 填用户名、姓名、初始密码，选择 **「管理员」** 或 **「内容运营」**。
2. **方式二（72h 一次性邮箱邀请链接，推荐）**：
   - 管理员前往 `/settings/organization` → **「团队邀请」** 标签页 → 输入同事邮箱，选择角色（`内容运营 operator` 或 `管理员 admin`），设置有效期（1–168 小时，默认 72h）；
   - 点击 **「生成 72h 一次性邀请链接」**；
   - 若服务端配置了 `EMAIL_PROVIDER=smtp` 或 `resend`，系统会自动发送带 HTML 按钮的邀请邮件（[mailer.py](file:///g:/CodeHub/Threads/backend/app/services/mailer.py)）；未配置邮箱服务时，管理员可直接点击 **「复制加入链接」**（形如 `/register?mode=invite&token=inv_...`）发给同事；
   - 受邀成员打开链接后设置自己的用户名与登录密码，系统一次性核销邀请令牌（重放返回 `409`，过期返回 `410`）并自动登录进入该工作区。

#### 场景 C：多工作区新建与切换
1. 管理员点击顶部左侧工作区下拉框 → 点击 **「+ 新建」** → 输入新工作区名称和英文标识（如 `client-eu`）。
2. 在工作区下拉列表中点击目标工作区，前端调用 `POST /api/v1/workspaces/{id}/switch` 重签会话 Cookie 并更新 `X-Workspace-Id` 同步刷新全站视图，新旧工作区所有账号、稿件、排期完全隔离。

#### 场景 D：可选「四眼审核原则（防自创自审）」协作
1. 默认情况下，内容运营对自己创作的帖子与回复拥有自主复核放行权；
2. 当团队希望在重要帖子或全部帖子上实行「A 写 B 审」交叉把关时，管理员可在 `/settings/organization` → **「治理与 BYO Meta」** 开启：
   - **全量稿件四眼审核（`require_four_eyes`）**，或
   - **仅 PR 商业植入稿强制四眼审核（`require_four_eyes_pr`）**；
3. 开启后，系统在生成入库时记录 `candidate.created_by_user_id`；若作者本人点击通过审批，后端将拦截返回 `403` 提示「四眼原则阻断：请由另一位内容运营或管理员完成审批」。

#### 场景 E：审计留痕、客服限时授权与 GDPR 合规
- **不可变审计日志（`/settings/audit`）**：所有登录、角色变更、API Key 签发、品牌版本修改、案例编辑、治理策略更改、审批放行、取消排期、发帖执行与 Stripe 结账全部自动脱敏（密钥/Token 替换为 `***`）并写入只追加的 `audit_logs` 表（禁止任何代码级修改/删除），支持按操作人/动作/资源筛选与 **一键导出 SIEM CSV**。
- **平台客服 24h 限时授权**：平台客服默认对客户工作区业务数据**零权限**；仅当租户管理员在 `/settings/organization` → **「客服授权」** 主动签发限时授权后，平台客服才可在有效期内协助排查，且每次访问都会在租户审计日志中标红记为 `platform_staff` 访问。
- **数据导出与注销**：在 `/settings/organization` → **「导出与注销」** 可一键下载当前工作区全量脱敏 JSON 数据包；仅组织 `Owner` 在输入组织标识二次确认后可执行组织永久注销（立即断开全部 Threads 账号、清空 OAuth 凭据并吊销全部 API Key 与会话）。

---

### 2.5 平台运营后台与合规风控（独立鉴权）

平台运营控制台位于 `/platform`（[platform_ops.py](file:///g:/CodeHub/Threads/backend/app/api/v1/platform_ops.py)），**与租户登录体系完全隔离**，必须携带请求头 `X-Platform-Admin-Key`（校验 `PLATFORM_ADMIN_SECRET`）+ `X-Platform-Staff-Email`（支持配置 `PLATFORM_ADMIN_ALLOWED_IPS` 来源 IP 白名单）才可访问：
- **全局发布急停开关（Kill Switch）**：突发外部 API 事故或风控风险时一键开启，立即阻断全平台所有发布任务调度与执行；
- **租户元数据目录与启停**：仅查看脱敏聚合计数，支持 `ACTIVE / SUSPENDED` 租户生命周期控制与客服授权校验；
- **Feature Flags 动态开关、失败异步任务一键重试、Prometheus 指标端点（`/api/v1/platform/metrics`）**。

---

## 3. 端到端内容生产、审核与发帖全流程（重点）

```mermaid
flowchart LR
    A["0. 前置建档 (管理员)<br/>品牌包 + OAuth 账号 + 人设 + 案例库"] --> B["1. Studio 异步创作<br/>POST /generation-jobs (202 + SSE)"]
    B --> C["自动四层质检 QC<br/>L1 规则 / L2 品牌 / L3 人设 / L4 记忆矛盾"]
    C --> D["2. Review 三栏审核<br/>自主复核或四眼交叉审核"]
    D -->|打回需修改| D1["RV-1 归因要素/约束<br/>累计3次触发规则建议"]
    D -->|通过并勾选 RV-3| E["3. Schedule 分时区排期<br/>推荐 19:00-21:00 本地随机落点"]
    E --> F["4. Publish 原子状态机<br/>CLAIMED -> CONTAINER -> PUBLISHED"]
    F --> G["5. 发帖后闭环<br/>记忆抽取 + 评论同步/回复 + 效果归因"]
```

### 3.0 发帖前置条件检查清单

在发布第一条正式帖子前，工作区需具备以下 4 项条件（首页新手引导条实时检测）：
1. **品牌与市场包（`/brand`）**：配置目标市场（`US` / `UK` 等）、允许植入语料、禁用短语、禁用竞品名称，每次保存生成不可变版本快照（`brand_version`）。
2. **案例库（`/library/cases`）**：由**管理员**通过 `CL-1` 十项机检 + `CL-2` 人工四问准入或特批放行（`CL-3`），提供可拆解复用的表达骨架与钩子要素。
3. **Threads 账号绑定（`/settings/accounts`）**：由**管理员**通过 Meta OAuth 2.0 一键绑定（换取 60 天长效 `access_token` 并以 Fernet 加密落库），配置账号本地时区（默认 `America/New_York`）与每日发帖时间窗（默认每天 1 贴、`19:00–21:00` 随机落点）。演练模式下可通过「模拟 OAuth 绑定」零成本跑通全链路。
4. **人设绑定（`/personas`）**：配置写作人设、口吻、禁用话题与 **每周 PR 占比上限**（默认 `<= 20%`），并绑定到对应 Threads 账号（启用了账号一致性校验时，草稿发往非绑定账号会触发防错提醒）。

---

### 3.1 第一步：异步生成候选稿件（Studio）

在 `/studio` 页面选择品牌、人设、题材类型（`short-story` 短故事 / `chat-log` 聊天截图 / `profile-card` 资料卡 / `ask` 互动提问）、主题与是否商业植入 PR，可点击 **「生成 3 个对比版本」** 或 **「生成单条」**：

1. **生成规划（Plan 持久化）**：调用 `POST /api/v1/generations/plan`（或在单条/多变体任务中由服务端自动构建）匹配不与近期重复的参考案例骨架与拆解元素，并将方案持久化至 `PersistedGenerationPlan`。
2. **异步入队与幂等防重扣费（Phase 3）**：
   - 前端自动生成 `Idempotency-Key` 调用 `POST /api/v1/generation-jobs`，服务端先校验月度配额或 BYOK 预算上限，**立即返回 `202 Accepted` + `job_id`**；
   - 前端通过 **SSE 流（`GET /api/v1/generation-jobs/{id}/events`）** 实时接收阶段推送：`retrieving (15%) → drafting (40%) → humanizing → gating (70%) → rendering (90%) → done (100%)`；
   - 若任务失败，会自动释放保留配额（`quota_reserved`）。
3. **四层自动质检（Gate Report）**：
   - 生成时记录引用的 `brand_version` 与 `persona_version`；
   - 执行 **L1（格式/字符<=500上限/禁用句式）→ L2（品牌红线/竞品/允许植入）→ L3（人设语气/去 AI 味评分 `ai_flavor_score`）→ L4（账号历史记忆矛盾检查）**；
   - 未通过质检的稿件会标明具体失败项，阻断直接发布，引导前往审核台修改。
4. **确定性配图渲染**：
   - `chat-log` 与 `profile-card` 题材自动渲染真实 PNG 配图（完全禁用历史 HTML 降级输出，保证安全与 Threads `IMAGE` 媒体合规）；
   - 上传至 S3 / Cloudflare R2 或生成带有效期 HMAC 签名的后端图片接口 `/api/v1/assets/signed/{token}/{filename}`。

---

### 3.2 第二步：三栏审核台与四层质检（Review）

生成的候选稿件进入 `/review`（待审核队列 `PENDING_REVIEW`），界面采用三栏对照结构（`GET /api/v1/candidates/{id}/review-deck`）：
- **左栏（溯源参考）**：展示所引用的参考案例原文及高光句区间（标注证据级别，如「仅首帖」）。
- **中栏（帖子预览与精修）**：实时渲染 Threads 移动端帖子卡片预览（含文字、配图与拟回复角度）。
  - 支持直接手工编辑正文或对话配图（`PATCH /api/v1/candidates/{id}/edit`）；
  - 支持 **局部重生成**（单独重写开头、结尾、品牌植入句或配图对话，`POST /api/v1/candidates/{id}/regenerate`）；每次修改都会保留版本快照并**自动重跑四层质检**。
- **右栏（人设与风险控制）**：显示人设卡、账号绑定关系、引用元素历史表现（`reject_count`、若观众质疑次数 `skeptic_count >= 2` 自动标红预警）及 L1–L4 质检报告。
- **审核操作与硬规则**：
  - **通过（`POST /api/v1/candidates/{id}/approve`）**：
    - 强制门禁校验：未通过自动质检（`gate_passed=false`）的稿件禁止通过；`needs_product_check=true` 的产品功能相关稿件必须勾选 **`RV-3` 产品事实确认**；
    - 账号不匹配校验：目标账号与人设绑定账号不一致时需显式确认覆盖；
    - 可选四眼审核校验（若组织开启）；
    - 通过后状态转为 `APPROVED`，若勾选排期则同时自动生成 `PublishTask`；
  - **打回（`POST /api/v1/candidates/{id}/reject`）**：
    - **`RV-1` 结构化归因**：必须选择打回分类并填写具体原因及关联元素/约束；
    - **`RV-2` 规则演化**：同一元素或约束累计被打回满 3 次，自动触发并记录「待处理约束优化建议」。

---

### 3.3 第三步：分时区智能排期（Schedule）

进入 `/schedule` 可查看按每个 Threads 账号独立时区渲染的 7–14 天发布泳道日历（`GET /api/v1/publish/calendar`）：
1. **智能推荐槽位（`GET /api/v1/publish/recommend-slot`）**：
   - 自动换算目标账号所在本地时区（如美东 `America/New_York`）；
   - 按该账号配置的每日篇数上限（默认 `1` 贴/天）与发布时间窗（默认 `19:00–21:00`），避开已有排期（最小间隔默认 `120` 分钟）推荐随机落点，自动加随机分钟抖动（`jitter_minutes`），避免机械整点发帖被平台限流。
2. **每周 PR 占比预警**：泳道头部实时展示本周日常贴与 PR 贴配比及人设 `pr_ratio_cap` 阈值对比。
3. **取消与重排**：仅处于未发布状态（`SCHEDULED` / `RETRY_WAIT` / `FAILED`）的任务允许修改时间、切换账号或取消删除（`DELETE /api/v1/publish/tasks/{id}`，已写审计日志）；**已发布或已删除的帖子不可物理抹除**，保护历史数据归因与删帖合规留痕。

---

### 3.4 第四步：高可靠两段式发布与熔断防护（Publish）

无论是后台调度器到期自动派发，还是运营在 `/schedule` 点击 **「立即发布」**（同步 `/execute` 或异步入队 `/enqueue` 返回 `202`），均由 [threads_publisher.py](file:///g:/CodeHub/Threads/backend/app/services/threads_publisher.py) 执行严格的状态机流转：

#### 1. 发布前五重安全闸门（任意一条触发即阻断）
1. **平台全局发布急停开关**：若 `/platform` 开启 Kill Switch，全平台立即拒发；
2. **三层演练保护（Dry-Run）**：只要服务端环境变量 `THREADS_PUBLISH_DRY_RUN=true` **或** 当前组织 `dry_run_mode=true`，`resolve_effective_dry_run` 强制只执行模拟发布（生成 `dry_container_*` 与 `dry_post_*`），客户端传 `dry_run=false` 会被直接返回 `403` 拒绝；
3. **删帖禁令与过期拦截（`ENGAGE-5` / `SCHED-6`）**：已删帖（`is_deleted=true` 或 `DELETED`）永不重发；若已超过 `latest_publish_at` 最晚发布时间，自动标记 `EXPIRED` 绝不延迟补发旧热点；
4. **单账号 24h 发帖安全上限 & HTTP 429 熔断**：系统内置单号 24h 安全上限 **50 贴**（远低于 Meta 官方 250 贴配额）；一旦遭遇 Threads `429 Too Many Requests`，自动开启 **2 小时熔断器**（Redis 启用时多进程共享）；
5. **正文长度与 Token 自动续期**：校验正文 `<= 500` 字符；若账号 OAuth Token 距过期不足 **7 天**，发布前自动调用 `th_refresh_token` 无感续期。

#### 2. 原子认领与两段式 Graph API 发布
1. **原子抢占（`claim_publish_task`）**：SQL 原子条件更新 `SCHEDULED / RETRY_WAIT → CLAIMED`，防止多 Worker 并发重复发同一条帖子。
2. **幂等防重查验（`SCHED-5`）**：若任务已创建过容器或此前重试过，先查询 Threads `/v1.0/me/threads` 最近 5 帖确认是否已实际发布成功，已落地则直接回收真实 `threads_post_id` 转为 `PUBLISHED`。
3. **两段式官方发布（`CONTAINER_CREATED → PUBLISHED`）**：
   - **第一步创建容器**（`POST /{threads_user_id}/threads`）：纯文传 `media_type=TEXT`；带配图传 `media_type=IMAGE` + `image_url=<公网 S3/R2 或签名 PNG URL>`，拿到 `creation_id` 后立即刷库保存；
   - **第二步发布容器**（`POST /{threads_user_id}/threads_publish`）：正式对外发布并记录 `threads_post_id` 与 `published_at`。
4. **无阻塞指数退避重试（Phase 3）**：在异步 Worker 模式（`defer_retries=True`）下，遭遇 HTTP 5xx 或网络抖动时，**不阻塞 `time.sleep`**，而是直接切回 `RETRY_WAIT` 并投递延迟异步重试任务（退避间隔：`30s → 60s → 120s`）；超过最大重试次数后记为 `FAILED`（可在 `/platform` 队列健康面板一键重试）。

---

### 3.5 第五步：发帖后互动、记忆库、复盘与删帖闭环（Inbox & Insights）

帖子变为 `PUBLISHED` 后，同一数据库事务自动触发以下 3 项沉淀，并形成完整数据闭环：
1. **元素使用归因（`CaseUsageLog`）与事实记忆抽取（`PostMemory`）**：记录该帖子引用了哪些案例与元素，并自动抽取事实写入账号记忆库（即便是后续人工删帖，`PostMemory` 也会保留记录并标记 `is_deleted=true`，确保日后创作继续参与 L4 矛盾检测，避免人设穿帮）。
2. **互动收件箱与质疑预警（`/inbox`）**：
   - 点击同步评论（`POST /api/v1/engage/posts/{id}/comments/sync`）拉取 Threads 评论，自动识别包含质疑关键词的评论（`is_skepticism=true`）；
   - 点击 **「AI 起草回复」** 按人设语气生成草稿（同步跑质检）→ 由内容运营修改或直接点击 **「批准并发送回复」**，同时记入记忆库；
   - 对无需回复的评论可标记 **「忽略」**。
3. **安全删帖（`ENGAGE-5`）**：若发现已发帖子出现风险，内容运营或管理员在填写删除原因并二次确认后可执行 `POST /api/v1/engage/posts/{id}/delete`，调用 Threads 删帖接口（演练模式下模拟），将该任务与记忆标为永久已删除且不再允许重发。
4. **效果数据回采与复盘（`/insights/*`）**：后台 `data` Worker 定期抓取每日粉丝快照与 D1/D3/D7 曝光、点赞、回复数据，在 **元素复盘** 页面直观展示各骨架/元素表现，驱动案例库淘汰或优化。

---

## 4. 商业化能力：LLM 网关、套餐账单与运维部署

### 4.1 多厂商 LLM 网关、企业 BYOK 与提示词版本库（`/settings/llm`）
- **多区域供应商合规路由**（[llm_gateway.py](file:///g:/CodeHub/Threads/backend/app/services/llm_gateway.py)）：按租户切换 `openai` / `anthropic` / `azure` / `deepseek` / `mock`，支持配置故障降级备用模型（Fallback）；
- **企业 BYOK（Bring Your Own Key）**：支持租户输入自有大模型 Key，服务端 **Fernet 加密落库且接口永不回显明文**；启用 BYOK 后自动免除平台托管的月度生成次数硬限流；
- **计量与预算熔断**：每次调用记录入库 `UsageRecord`（Token 数 + 按各厂商官方费率预估的美元支出），支持配置每日 Token 上限或每月美元预算熔断；
- **提示词模板版本管理**：`GET/POST /api/v1/prompt-templates` 自动递增版本号（`v1 → v2`），支持查看正文与版本对比。

### 4.2 商业套餐目录与 Stripe 自动计费（`/settings/billing`）
- **四档商业方案**：`Trial`（14 天免费试用，含 50 次 LLM / 2 账号 / 30 贴）、`Pro`（\$49/月）、`Business`（\$149/月）、`Enterprise`（\$499/月），年付立省 20%；
- **Stripe 真实闭环**：
  - 点击 **「Stripe 在线订阅」**（`POST /api/v1/billing/checkout-session`）调用 Stripe REST API `/v1/checkout/sessions`（带 `Idempotency-Key` 与租户 `metadata`；未配置 `STRIPE_SECRET_KEY` 时返回模拟结账链接）；
  - 顶栏 **「Stripe 账单门户」**（`POST /api/v1/billing/portal-session`）支持按账单邮箱反查 Stripe 客户生成自助发票/换卡门户；
  - `POST /api/v1/billing/webhooks/stripe` 使用 `Stripe-Signature` HMAC-SHA256 验签 + 300 秒防重放，自动幂等同步套餐状态与超额硬限流开关（`402 Payment Required`）。

### 4.3 Meta 合规回调与企业 BYO App
- **OAuth 持久化状态**：`OAuthState` 存库并绑定租户/工作区（5 分钟单次防 CSRF 重放）；
- **企业 BYO Meta App**：在 `/settings/organization` 配置租户自有 Meta App ID/Secret 与回调域名，实现独立限流配额；
- **Meta 官方合规端点**：已内置带 `HMAC-SHA256` `signed_request` 验签的 `/api/v1/oauth/threads/deauthorize`（取消授权回调）与 `/api/v1/oauth/threads/data-deletion`（用户数据删除请求 + 回执状态查询页）。

---

## 5. 关键环境变量与启动命令速查

### 5.1 生产必改关键配置（详见 [`.env.example`](file:///g:/CodeHub/Threads/backend/.env.example)）

| 变量名 | 本地默认值 | 生产环境要求 |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | 设为 `production`（开启强密钥启动自检） |
| `DATABASE_URL` | 本地 SQLite | `postgresql+psycopg://...`（配合 `alembic upgrade head` 激活 RLS） |
| `REDIS_ENABLED` / `REDIS_URL` | `false` | `true`（多实例共享限流、429 熔断与调度器选主锁） |
| `APP_ENCRYPTION_KEY` | 本地开发占位 | **>= 32 位高强度随机密钥**（加密 OAuth Token、BYOK、Meta Secret） |
| `API_AUTH_ENABLED` | `false` | **`true`**（启用多用户登录与全接口 RBAC 鉴权） |
| `CSRF_PROTECTION_ENABLED` | `false` | **`true`**（启用 Double-Submit CSRF 防护） |
| `THREADS_PUBLISH_DRY_RUN` | `true` | 全局开关；对外真实放开时设为 `false`，由各组织 `dry_run_mode` 独立控制 |
| `ASSET_STORAGE_BACKEND` | `local` | 设为 `s3` 并配置 Cloudflare R2 / S3 凭据（供 Meta 拉取公网 PNG） |
| `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` | 空 | 填入 Stripe 商户密钥与 Webhook 签名密钥；可按需配置 `STRIPE_PRICE_*` |
| `EMAIL_PROVIDER` | `none` | 设为 `smtp` 或 `resend` 自动发送团队邀请邮件 |
| `PLATFORM_ADMIN_SECRET` | 本地演示值 | 平台运营后台 `/platform` 独立高强度密钥 + 可选 `PLATFORM_ADMIN_ALLOWED_IPS` |

### 5.2 常用运行与部署命令

- **数据库迁移**：`cd backend; ..\.venv\Scripts\alembic.exe upgrade head`
- **本地启动 API**：`cd backend; ..\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8001`
- **独立启动后台 Worker**：`cd backend; ..\.venv\Scripts\python.exe -m app.workers.runner --role all`（生产可拆分为 `generation` / `publish` / `data` / `scheduler` 四种角色容器）
- **生产 Docker Compose 一键编排**：`docker compose -f docker-compose.prod.yml up -d --build`（包含 Postgres 16 + Redis 7 + API + 4 角色 Worker + Next.js 前端，详见 [docker-compose.prod.yml](file:///g:/CodeHub/Threads/docker-compose.prod.yml)）
- **全量回归测试**：`cd backend; ..\.venv\Scripts\pytest.exe -q`（当前 119 项测试全绿）｜ `cd frontend; npx tsc --noEmit; npm run build`
