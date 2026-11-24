# Threads 内容内核系统架构与详细设计文档 (v1.0)

- **适用版本**：对齐 `PRD-v3` (P0 阶段)
- **目标受众**：系统架构师、后端/全栈开发工程师 (Anti Gravity Dev Team)
- **系统类型**：模块化单体 Web 系统 (Modular Monolith Web System)

---

## 1. 架构总览 (Architecture Overview)

### 1.1 系统拓扑 (System Topology)

本系统采用分层架构设计，划分为 **Web 前端控制台**、**核心业务单体应用**、**后台异步任务引擎**、**决定性渲染器** 和 **数据持久层**。

```text
+---------------------------------------------------------------------------------+
|                           Web 控制台 (Next.js / React)                          |
|  [案例准入工作台]   [选题与组装配置]   [三栏式人工审核台]   [元素效果/复盘看板]  |
+----------------------------------------+----------------------------------------+
                                         | REST API / WebSocket
+----------------------------------------v----------------------------------------+
|                      核心业务服务层 (FastAPI / NestJS)                          |
|                                                                                 |
|  +--------------------+    +--------------------+    +-----------------------+  |
|  | 1. 案例库与准入    |    | 2. 检索与组装引擎  |    | 3. 审核与反馈闭环     |  |
|  | - 10项机检脚本     |--->| - 降权与冷却计算   |--->| - 三栏视图数据聚合    |  |
|  | - 人工四问准入     |    | - PR配比与植入决策 |    | - 结构化打回与约束回写|  |
|  +--------------------+    +----------+---------+    +-----------------------+  |
|                                       |                                         |
|                                       v                                         |
|  +---------------------------------------------------------------------------+  |
|  | 4. 四层门禁流水线 (QG Pipeline Engine)                                     |  |
|  |  [L1 Schema] -> [L2 规则/5-gram] -> [L3 AI味检测] -> [L4 语义/元素落点]    |  |
|  +---------------------------------------------------------------------------+  |
+----------------------------------------+----------------------------------------+
                                         | 异步任务 (BullMQ / Celery)
+----------------------------------------v----------------------------------------+
|                         异步 Workers & Provider 调度层                          |
|                                                                                 |
|  +-------------------+     +--------------------+     +----------------------+  |
|  |  LLM Provider     |     |  AssetRenderer     |     | Threads API Channel  |  |
|  | (OpenAI/Claude API|     | (Playwright Headless     | (OAuth Token 刷新,   |  |
|  |  结构化 JSON 输出) |     |  HTML/CSS -> PNG)  |     |  两段式发布, Insights|  |
|  +-------------------+     +--------------------+     +----------------------+  |
+----------------------------------------+----------------------------------------+
                                         |
+----------------------------------------v----------------------------------------+
|                                存储层 (Data Layer)                              |
|   - PostgreSQL 16+ (关系数据 + 强类型 JSONB)                                   |
|   - Redis 7.0+ (任务队列、发布速率控制限制器)                                   |
|   - Object Storage (AWS S3 / Cloudflare R2: 渲染图片、存档截图)                |
+---------------------------------------------------------------------------------+
```

---

## 2. 数据库设计 (PostgreSQL DDL)

系统核心表结构设计如下，支持关系约束与 JSONB 扩展。

```sql
-- 开启 UUID 扩展
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- 1. 账号与人设表
CREATE TABLE accounts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    handle VARCHAR(64) NOT NULL UNIQUE,
    display_name VARCHAR(128) NOT NULL,
    avatar_url TEXT,
    oauth_access_token TEXT NOT NULL,
    oauth_token_expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE', -- ACTIVE, SUSPENDED, CHALLENGE
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE personas (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    account_id UUID REFERENCES accounts(id) ON DELETE CASCADE,
    name VARCHAR(64) NOT NULL,
    tone_instructions TEXT NOT NULL,
    must_avoid_topics JSONB DEFAULT '[]'::jsonb, -- 必须避免的话题
    allowed_skeletons JSONB DEFAULT '[]'::jsonb, -- 可用骨架案例 ID 列表
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 2. 参考案例表
CREATE TABLE reference_cases (
    case_id VARCHAR(64) PRIMARY KEY, -- 如 TH-DATING-068
    title_zh VARCHAR(255) NOT NULL,
    url TEXT NOT NULL,
    author VARCHAR(128) NOT NULL,
    post_date DATE NOT NULL,
    market VARCHAR(32) NOT NULL DEFAULT 'US',
    language VARCHAR(16) NOT NULL DEFAULT 'en',
    human_confirmation VARCHAR(32) NOT NULL, -- 已确认 / 待校验
    status VARCHAR(32) NOT NULL DEFAULT 'ADMITTED', -- ADMITTED (已入库), NEGATIVE (负例库), CANDIDATE
    source JSONB NOT NULL, -- {first_post, author_thread, visible_comments, evidence_level}
    assessment JSONB NOT NULL, -- 五维评估 {interaction, resonance, hook, series, adaptation}
    form VARCHAR(64) NOT NULL, -- 短故事, 对话体短故事, 短文+聊天截图, 截图(资料卡), 一句话观点, 提问
    valence VARCHAR(16) NOT NULL, -- 正向, 中性, 负向
    usage_scope VARCHAR(32) NOT NULL, -- 主体, 结构, 辅助, 互动
    carrier VARCHAR(32) NOT NULL DEFAULT 'NONE', -- 文字, 界面, 无
    insertion VARCHAR(32) NOT NULL, -- 允许, 有条件, 禁止
    insertion_note TEXT,
    constraints JSONB DEFAULT '[]'::jsonb, -- 人工备注与负向约束
    usage_count INT DEFAULT 0,
    last_used_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 3. 案例拆解元素表
CREATE TABLE case_elements (
    element_id VARCHAR(128) PRIMARY KEY, -- {case_id}-E{n}
    case_id VARCHAR(64) REFERENCES reference_cases(case_id) ON DELETE CASCADE,
    role VARCHAR(32) NOT NULL, -- Hook, 故事结构, 具体细节, 语言节奏, 视觉证据, 评论入口
    mechanism TEXT NOT NULL,
    pattern TEXT NOT NULL, -- 带占位符的模板
    evidence TEXT NOT NULL,
    use_count INT DEFAULT 0,
    reject_count INT DEFAULT 0,
    skeptic_count INT DEFAULT 0,
    last_used_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 4. 生成候选内容表 (Candidate)
CREATE TABLE candidates (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    account_id UUID REFERENCES accounts(id),
    persona_id UUID REFERENCES personas(id),
    genre VARCHAR(32) NOT NULL, -- short-story, chat-log, profile-card, ask
    post_type VARCHAR(32) NOT NULL, -- 日常贴, PR贴
    body TEXT NOT NULL,
    asset_payload JSONB, -- 渲染器数据 (对话 JSON 或 资料卡 JSON)
    rendered_asset_url TEXT, -- 渲染生成的图片地址
    embed_carrier VARCHAR(32) NOT NULL, -- 文字, 界面, 无
    fit_point TEXT, -- 契合点
    references_data JSONB NOT NULL, -- [{element_id, role, slot, borrow_and_modify}]
    inherited_constraints JSONB DEFAULT '[]'::jsonb,
    is_concept BOOLEAN DEFAULT FALSE,
    needs_product_check BOOLEAN DEFAULT FALSE,
    downgrade_reason TEXT,
    comment_angles JSONB DEFAULT '[]'::jsonb,
    ai_flavor_score FLOAT DEFAULT 0.0,
    review_status VARCHAR(32) NOT NULL DEFAULT 'PENDING_REVIEW', -- PENDING_REVIEW, APPROVED, REJECTED
    rejection_reason JSONB, -- {category, target_element_id, detail}
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 5. 发布任务表
CREATE TABLE publish_tasks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    candidate_id UUID REFERENCES candidates(id),
    account_id UUID REFERENCES accounts(id),
    scheduled_at TIMESTAMP WITH TIME ZONE NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'SCHEDULED', -- SCHEDULED, CREATING_CONTAINER, PUBLISHED, FAILED
    threads_container_id VARCHAR(128),
    threads_post_id VARCHAR(128),
    error_message TEXT,
    published_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 6. 效果反馈与元素归因表
CREATE TABLE element_feedbacks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    publish_task_id UUID REFERENCES publish_tasks(id),
    threads_post_id VARCHAR(128) NOT NULL,
    post_age_days INT NOT NULL, -- 1, 3, 7
    views INT DEFAULT 0,
    likes INT DEFAULT 0,
    replies INT DEFAULT 0,
    reposts INT DEFAULT 0,
    quotes INT DEFAULT 0,
    has_audience_skepticism BOOLEAN DEFAULT FALSE,
    fetched_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 索引优化
CREATE INDEX idx_ref_cases_usage ON reference_cases(usage_scope, insertion, status);
CREATE INDEX idx_elements_lookup ON case_elements(role, last_used_at);
CREATE INDEX idx_candidates_status ON candidates(review_status, created_at);
CREATE INDEX idx_publish_tasks_schedule ON publish_tasks(status, scheduled_at);
```

---

## 3. 核心子系统与管道设计 (Pipeline Specifications)

### 3.1 入库准入管道 (Admission Engine)

```text
[新案例 Candidate] 
   |
   v
(CL-1 十项确定性机检) ---> [违规/漏填] ---> [阻断并提示原因]
   | (全部通过)
   v
(CL-2 人工复读四问)  ---> [否] ---------> [进入负例库 (status='NEGATIVE')]
   | (四个均为“是”)
   v
[写入 reference_cases (status='ADMITTED') 并拆解生成 case_elements]
```

* **CL-1 机检逻辑 (Code Level)**：
  1. `human_confirmation == '已确认'`
  2. 人工评估五维完整且在枚举 `['好', '中-好', '中', '差']` 内
  3. `url` 可进行 HTTP HEAD 200 校验
  4. `author`, `url`, `post_date` (YYYY-MM-DD) 非空
  5. `market == Current_Campaign_Market`
  6. `tags.form` 与 `tags.valence` 已标注
  7. `case_id` 满足全局唯一正则 `^TH-[A-Z]+-[0-9]{3}$`
  8. 无未解决冲突标志
  9. `ai_note` 未包含 `未读全评论` / `未读全串文` 关键字
  10. AI 提及的串文/评论必须在 `source.visible_comments` 或 `source.author_thread` 中定位到。

### 3.2 检索、组装与 LLM 生成引擎 (Assembly & Generation Engine)

```text
                                  [选题 Topic + 人设 Persona]
                                               |
                                               v
                                  (1. 校验可植入主体库存)
                                  (重算本周 PR 贴上限 CL-20)
                                               |
                                               v
                              +---------------------------------+
                              | 2. 选定骨架故事 (GEN-1)        |
                              | 3. 选定辅助/评论入口 (GEN-2/3)  |
                              +---------------------------------+
                                               |
                                               v
                                  (4. 动态构建 GenerationPlan)
                                  - 注入 inherited_constraints
                                  - 注入 Product Fit Matrix
                                               |
                                               v
                              (5. LLM Structured Output 生成)
                                               |
                                               v
                              (6. 是否存在渲染图需求?)
                                 /                  \
                             (是)                    (否)
                              /                        \
      (调用 AssetRenderer Playwright 渲染 PNG)    (保留纯文本)
                              \                        /
                                 \                  /
                                  v                v
                                 [进入 QG 门禁流水线]
```

#### 组装约束算法 (`GEN-1` ~ `GEN-11`)
1. **并发降权算法 (`CL-20`)**：
   * 检索时，对 `last_used_at` 在 14 天内的 `CaseElement` 赋予权重因子 $W = 0.3$。
   * 7 天内使用过的 `reference_case` （作为主体骨架）强制从候选池剔除。
2. **PR 贴配比上限控制 (`GEN-11`)**：
   $$\text{Max\_PR\_Posts\_Per\_Week} = \min\left( \text{Count}(\text{Available\_Admitted\_Main\_Cases}), \text{Total\_Weekly\_Posts} \times 0.6 \right)$$
3. **Prompt 模板设计规范**：
   系统调用大模型（如 `gpt-4o` 或 `claude-3-5-sonnet`）时必须配置 **System Prompt + JSON Schema Mode**，严格锁定输出格式。

---

### 3.3 决定性资产渲染器 (`AssetRenderer`)

对于 `chat-log` (聊天截图) 和 `profile-card` (资料卡截图)，禁止使用生成式 AI 绘图，采用 **Headless Chromium Playwright + Vue/React HTML 模板** 进行 100% 像素级确定性渲染：

```typescript
// 渲染管道 Node.js 伪代码
import { chromium } from 'playwright';

export async function renderAsset(type: 'chat-log' | 'profile-card', payload: object): Promise<string> {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 750, height: 1334, deviceScaleFactor: 2 } });
  
  // 载入本地 HTML/CSS 视觉规范模板 (含品牌专有字体)
  const templatePath = `file://${process.cwd()}/templates/${type}.html`;
  await page.goto(templatePath);
  
  // 将 Payload 数据注入前端 Vue/React window 实例
  await page.evaluate((data) => { window.renderApp(data); }, payload);
  
  const elementHandle = await page.$('#capture-target');
  const imageBuffer = await elementHandle.screenshot({ type: 'png' });
  await browser.close();
  
  // 上传至 S3/R2 对象存储并返回公共 URL
  return await uploadToS3(imageBuffer);
}
```

---

### 3.4 四层质量门禁流水线 (Quality Gate Pipeline)

门禁按照 **L1 -> L2 -> L3 -> L4** 顺序顺序执行，任何一层未通过则立刻阻断并记录 `gate_report`。

```text
[Candidate 候选稿]
       |
       v
 +--------------+     失败
 | L1 Schema    | ------------> [阻断: 格式错误 / 字符溢出]
 +--------------+
       | 通过
       v
 +--------------+     失败
 | L2 Rule      | ------------> [阻断: 照搬检测 / 违规词 / 约束碰撞]
 +--------------+
       | 通过
       v
 +--------------+     失败
 | L3 AI Flavor | ------------> [触发自动回炉改写 (保留骨架)]
 +--------------+
       | 通过
       v
 +--------------+     失败
 | L4 Semantic  | ------------> [剥离无落点元素 / 标记未证实词]
 +--------------+
       | 通过
       v
[进入人工审核队列 status='PENDING_REVIEW']
```

1. **L1 Schema 门禁**：
   * 正文字符长度 $\le 500$ 字符。
   * 包含外链 URL 数量 $\le 5$。
2. **L2 确定性规则门禁 (`QG-1` ~ `QG-6`)**：
   * **`QG-2` 5-gram 照搬检测**：将 `Candidate.body` 与引用案例原帖正文切词分块，进行 5-gram 匹配，重合度 $>0$ 且非白名单短语则阻断。
   * **`QG-3` 继承约束匹配**：正则扫描竞品词（如 Hinge, Bumble, Tinder）、限制开头词（如未发前情禁止以 "Update" 开头）。
   * **`QG-4` PR 贴契合点强校验**：`fit_point` 必须在正文或渲染图中被标点匹配到。
3. **L3 AI 味检测引擎**：
   * 正则与困惑度（Perplexity）扫描高危 AI 词汇列表（如 "delve", "testament", "in a world where...", "landscape"）。
   * 得分超过阈值（`0.4`）自动带着保留清单触发 LLM 重写，重写限制：**严禁修改骨架 Story 节点顺序**。
4. **L4 语义与落点校验引擎**：
   * 调用 LLM 轻量 Evaluator 对 `references` 逐项比对，如果发现某 `element_id` 借用的 `pattern` 在成稿中无实际表达，自动将该 `element_id` 从 `references` 中移除并给出警告。

---

### 3.5 三栏式人工审核台交互与数据聚合

后端提供 `GET /api/v1/candidates/{id}/review-deck` 接口，聚合渲染三栏视图数据：

```json
{
  "candidate_id": "c7b8a9e0-1234-5678-9abc-def012345678",
  "left_column": {
    "reference_cases": [
      {
        "case_id": "TH-DATING-005",
        "archive_text": "told a guy i fly out sunday... (原帖完整文字)",
        "highlight_spans": [[0, 32], [85, 110]]
      }
    ]
  },
  "middle_column": {
    "body": "told a guy i fly out sunday for 3 weeks...\n\nhe didn't ask when...",
    "rendered_asset_url": "https://cdn.brand.com/assets/render-005.png",
    "post_type": "PR贴"
  },
  "right_column": {
    "element_breakdown": [
      {
        "element_id": "TH-DATING-005-E2",
        "role": "Hook",
        "borrowed_and_modified": "借用了离开本地的时间压力促成见面的结构，修改了具体的运动项目"
      }
    ],
    "inherited_constraints_check": [
      {"constraint": "不出现竞品名", "passed": true},
      {"constraint": "必须补一个具体契合点", "passed": true}
    ],
    "flags": {
      "is_concept": false,
      "needs_product_check": true,
      "evidence_level": "仅首帖"
    }
  }
}
```

* **强制交互规则 (`RV-3`)**：若 `needs_product_check == true`，前端必须强行阻断通过按钮，直到用户手动勾选“已人工核对真实产品功能”。
* **结构化打回逻辑 (`RV-1`, `RV-2`)**：打回时必须提交 `target_element_id` 及分类（照搬 / 植入生硬 / 契合点不成立 / AI味）。累积 3 次触发自动打标约束建议。

---

### 3.6 Threads 官方 API 发布器与凭证托管 (`PUB-1` ~ `PUB-3`)

系统严格遵守 Threads 官方 API 的标准生命周期，**禁止代理 IP 伪装或云手机接入**。

```text
[发布任务 Worker Triggered]
           |
           v
 (1. 检查 Account OAuth Access Token 有效性)
 (若距离过期 < 3天，自动触发 Token 刷新接口)
           |
           v
 (2. 调用 Threads API 创建媒体/文本容器)
 POST https://graph.threads.net/v1.0/{threads-user-id}/threads
 Payload: { media_type: "TEXT" | "IMAGE", text: body, image_url: asset_url }
           |
           v
      <获得 container_id>
           |
           v
 (3. 轮询容器状态直至 FINISHED)
 GET https://graph.threads.net/v1.0/{container-id}?fields=status
           |
           v
 (4. 正式发布)
 POST https://graph.threads.net/v1.0/{threads-user-id}/threads_publish
 Payload: { creation_id: container_id }
           |
           v
 (5. 获得 threads_post_id, 写入 publish_tasks 表)
           |
           v
 (6. 向 Redis 延迟队列投递 D1, D3, D7 采集任务)
```

* **速率限制与熔断 (Rate Limiter)**：
  * 单账号在 24 小时内滚动发布限制为 250 条（系统内部配额阈值设为 50 条/天）。
  * 若 API 返回 `429 Too Many Requests`，触发单账号级熔断，暂停该账号队列 2 小时。

---

### 3.7 元素级效果反馈闭环 (`FB-1` ~ `FB-4`)

1. **自动数据采集 (Insights)**：
   发布 Worker 在 **D1 (24h)、D3 (72h)、D7 (168h)** 触发后台 Job，调用 Threads Insights API：
   `GET https://graph.threads.net/v1.0/{threads-post-id}/insights?metric=views,likes,replies,reposts,quotes`
2. **归因回写 (`FB-1`)**：
   采集到的指标关联到发布任务所使用的每一个 `element_id` 上：
   $$\text{Element\_Score} = \frac{\sum \text{Views} \times 0.1 + \sum \text{Likes} \times 1.0 + \sum \text{Replies} \times 2.0}{\text{Element\_Use\_Count}}$$
3. **观众质疑追踪 (`FB-3`)**：
   运营人员在后刊管理中标记质疑评论，或评论区关键词捕获（“AI写的”、“广告”），累积 2 次后在 `case_elements` 表中将 `skeptic_count` 加 1，并在审核台右栏加注警示图标。

---

## 4. REST API 接口规范 (API Specifications)

通用 Header：`Content-Type: application/json`, `Authorization: Bearer <JWT>`

### 4.1 案例库与准入模块
* `POST /api/v1/cases/check`：执行 CL-1 十项机检。
* `POST /api/v1/cases`：提交新案例（包含 CL-2 人工复读四问结果）。
* `GET /api/v1/cases`：案例检索列表（支持按 `usage_scope`, `form`, `valence` 筛选）。
* `POST /api/v1/cases/{case_id}/override`：带有理由的人工特批放行接口（`CL-3`）。

### 4.2 组装与生成模块
* `POST /api/v1/generations/plan`：提交选题并生成组装计划 (`GenerationPlan`)。
* `POST /api/v1/generations/execute`：根据组装计划调用大模型与渲染器，输出 Candidate 并自动过门禁。

### 4.3 审核与门禁模块
* `GET /api/v1/candidates/pending`：获取待审核 Candidate 列表。
* `GET /api/v1/candidates/{id}/review-deck`：获取三栏审核台聚合数据。
* `POST /api/v1/candidates/{id}/approve`：审核通过（可带指定发布时间）。
* `POST /api/v1/candidates/{id}/reject`：审核打回（强校验 `rejection_reason` 绑定 `element_id`）。

### 4.4 发布与反馈模块
* `POST /api/v1/publish/tasks`：创建定时发布任务。
* `GET /api/v1/analytics/elements`：查询元素级效果看板与复盘数据。
* `POST /api/v1/feedbacks/skepticism`：标记特定帖子的观众质疑记录。

---

## 5. 开发里程碑与交付计划 (Roadmap & Milestones)

系统根据 PRD-v3 分为 **5 个子里程碑 (P0-1 ~ P0-5)** 推进实施：

```text
+-------------------------------------------------------------------------+
| Milestone P0-1: 案例库 & 准入脚本 (Sprint 1)                              |
| - 完成 PostgreSQL 表结构迁移                                            |
| - 实现 CL-1 十项机检 CLI / 脚本                                          |
| - 导出 seed-v1 10 条种子库入库                                          |
+-------------------------------------------------------------------------+
                                    |
                                    v
+-------------------------------------------------------------------------+
| Milestone P0-2: 生成组装 & 四层门禁 (Sprint 2)                           |
| - 实现 LLM Provider 组装器                                              |
| - 实现 L1-L4 门禁 (特别是 5-gram 照搬检测与 L3 AI 味改写)                |
| - 实现 Playwright AssetRenderer (聊天截图与资料卡截图)                   |
+-------------------------------------------------------------------------+
                                    |
                                    v
+-------------------------------------------------------------------------+
| Milestone P0-3: 三栏审核台 & 官方 API 发布器 (Sprint 3)                  |
| - 开发 Web 端三栏式审核 Dashboard                                       |
| - 对接 Meta Threads Graph API (OAuth 授权、容器发布)                    |
+-------------------------------------------------------------------------+
                                    |
                                    v
+-------------------------------------------------------------------------+
| Milestone P0-4: Insights 回收 & 元素反馈闭环 (Sprint 4)                   |
| - 实现 D1/D3/D7 Insights 自动回收 Cron                                   |
| - 实现元素级看板与结构化打回回写机制                                    |
+-------------------------------------------------------------------------+
                                    |
                                    v
+-------------------------------------------------------------------------+
| Milestone P0-5: 案例库扩容与准入清洗 (Sprint 5)                          |
| - 补读主库剩余案例的评论与串文                                          |
| - 扩容案例库至 30+ 条，达成 P0 验收标准                                  |
+-------------------------------------------------------------------------+
```

---

## 6. 技术栈总结 (Tech Stack Standard)

| 架构层级 | 推荐选型 | 选用理由 |
| :--- | :--- | :--- |
| **Web 前端** | Next.js 14+ (App Router), Tailwind CSS, Shadcn UI | 快速构建响应式界面，天然支持 SSR 与三栏布局展示 |
| **后端 API** | TypeScript (NestJS) 或 Python (FastAPI) | 强类型契约支持，原生适合 JSON Schema 与 LLM 处理 |
| **任务队列** | Redis + BullMQ | 高可靠异步任务调度，自带延迟队列与重试机制 |
| **渲染引擎** | Playwright (Headless Chromium) | 确定性 CSS/HTML 转图片，100% 避免 AI 生成图片的失真 |
| **主数据库** | PostgreSQL 16 | 强关系事务 + JSONB 混合架构，完美贴合 PRD 契约 |
| **对象存储** | AWS S3 / Cloudflare R2 | 托管渲染生成的图片资产与存档证据截图 |
| **发布通道** | Threads Official Graph API | 零设备指纹风险，官方合规授权，稳定性高 |
