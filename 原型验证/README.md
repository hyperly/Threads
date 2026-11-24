# Threads 测试者数据读取与分析

一套可直接运行的脚本，用 Threads API（Graph API `graph.threads.net/v1.0`）读取你的测试应用中
**Threads 测试者（Threads Tester）** 账号数据，并生成分析报告。
实现依据 Meta 官方文档 [Threads Get Started](https://developers.facebook.com/documentation/threads/get-started)
及其下属的令牌、资料、帖子、洞察章节。

## 文件

| 文件 | 说明 |
| --- | --- |
| `threads_tester_analyzer.py` | 主脚本，仅依赖 Python 标准库（3.8+），无需 pip 安装 |

## 一、前置准备（在 App Dashboard 完成）

1. 用 Threads 用例创建 Meta 应用；在 **App settings > Basic** 记下 **Threads App ID** 与 **Threads App secret**
   （注意：应用有两套 ID/Secret，Threads 相关请用 Threads 那一套）。
2. 在 **App Dashboard > App roles > Roles** 点击 **Add People**，选择 **Threads Tester**，
   邀请你要分析的那个 Threads 账号。
3. 让对方在 Threads 网页版或 App 的 **Account Settings > Website permissions** 里接受邀请。
4. 在应用设置中登记 OAuth 重定向 URI，这个地址必须与脚本里 `--redirect-uri` 完全一致
   （App Dashboard 有时会自动补结尾的 `/`，请核对列表）。

> 未接受邀请的账号，接口会返回权限错误或空数据；这是最常见的"读不到数据"原因。

## 二、三步跑起来

### 1）让测试者授权，拿到令牌

```bash
python threads_tester_analyzer.py auth \
  --client-id <THREADS_APP_ID> \
  --client-secret <THREADS_APP_SECRET> \
  --redirect-uri <已登记的OAuth回调地址>
```

脚本会打印授权链接并自动打开浏览器；用 **测试者账号** 登录并同意授权后，回调会带回 `code`，
脚本自动完成：

`授权码 → short-lived token（1 小时）→ long-lived token（60 天）`

令牌保存在 `.threads_token.json`，后续命令自动复用。

如果应用只登记了 `https` 回调，本地无法直接接收回调，改用任意一种方式：

```bash
# 方式 A：本地 https + 自签证书（一次生成，之后自动接收回调）
python threads_tester_analyzer.py auth --tls-self-signed --client-id ... --client-secret ... \
  --redirect-uri https://localhost:8443/callback

# 方式 B：纯手动，打印链接 → 浏览器授权 → 粘贴跳转后的完整地址或 code
python threads_tester_analyzer.py auth --manual --client-id ... --client-secret ... --redirect-uri ...

# 方式 C：在别处已经拿到 code，直接换令牌
python threads_tester_analyzer.py auth --code <CODE> --client-id ... --client-secret ... --redirect-uri ...
```

详见下方「本地开发：回调地址怎么配」。

### 本地开发：回调地址怎么配

**什么是有效回调地址。** OAuth 授权窗口在你点「同意」后，会把浏览器跳转回应用预先登记的地址，
并在后面追加 `?code=...`；这个地址就是 redirect URI。它必须同时满足：

* 已经填进 **App Dashboard →（你的 Threads 用例）→ Settings → Client OAuth Settings →
  「valid OAuth redirect URIs」** 列表里并保存；
* 与脚本 `--redirect-uri` 传的值**逐字符一致**，包括协议、域名/端口、路径和结尾斜杠
  （App Dashboard 常会自动补结尾的 `/`，请以列表里显示的为准）；
* 授权时用的值和后面换取令牌时用的值必须是同一个；
* 一般要求 `https`。能否填 `http://localhost:xxxx` 以 App Dashboard 的实际校验结果为准，
  提示不合规时就按下面的方式做。

**方式 A：本地 https + 自签证书（推荐，一次配置长期可用）**

```bash
# App Dashboard 里登记：https://localhost:8443/callback
python threads_tester_analyzer.py auth --tls-self-signed \
  --client-id <APP_ID> --client-secret <APP_SECRET> \
  --redirect-uri https://localhost:8443/callback
```

脚本会用 `--tls-self-signed` 生成 `.threads_localhost_cert.pem` / `.threads_localhost_key.pem`
（需要 `cryptography`，没有就 `pip install cryptography`），随后本地以 https 监听并自动接住回调。
浏览器首次访问会提示证书不受信任，选择「继续访问」即可；授权码已在地址栏，之后流程自动完成。
也可自带证书：`--tls-cert cert.pem --tls-key key.pem`。

**方式 B：纯手动（零配置，最省事）**

登记任意一个 https 地址（例如 `https://localhost:8443/callback`），然后：

```bash
python threads_tester_analyzer.py auth --manual --client-id ... --client-secret ... \
  --redirect-uri https://localhost:8443/callback
```

浏览器授权后即使页面打不开也没关系，把地址栏里的完整 URL（或其中的 `code` 值）粘贴回终端即可。
脚本会自动去掉文档提到的结尾 `#_`。

**方式 C：用隧道把公网 https 地址转发到本地**

```bash
# 另开一个终端，得到一个公网地址，例如 https://xxxx.trycloudflare.com
cloudflared tunnel --url http://127.0.0.1:8080
# 或：ngrok http 8080
```

把 `https://xxxx.trycloudflare.com/callback` 登记到 App Dashboard，然后：

```bash
python threads_tester_analyzer.py auth \
  --redirect-uri https://xxxx.trycloudflare.com/callback \
  --listen 127.0.0.1:8080 --client-id ... --client-secret ...
```

`--listen` 用于把「登记的回调地址」和「本地实际监听的端口」解耦：隧道收到的请求会转发到本地 8080，
脚本在那里接收 `code`。

> 授权码 1 小时内有效且只能用一次。若提示 code 无效，重新跑一次 `auth` 即可；
> 用户点「取消」时回调会带 `error=access_denied`，脚本会直接给出提示。

### 2）读取并分析数据

```bash
python threads_tester_analyzer.py analyze

# 需要粉丝画像时（账号粉丝 ≥ 100）
python threads_tester_analyzer.py analyze --demographics country

# 只看帖子，不调洞察接口（只要 threads_basic 权限，速度更快）
python threads_tester_analyzer.py analyze --no-insights
```

### 3）令牌快到期时刷新（需距上次获取 ≥ 24 小时）

```bash
python threads_tester_analyzer.py refresh
```

> 不想走本地文件时，也可以用环境变量或命令行直接给令牌：
> `THREADS_ACCESS_TOKEN` / `--access-token <TOKEN>`（例如从 Graph API Explorer 复制）。
> 脚本还支持读取同目录下的 `.env` 文件：
>
> ```
> THREADS_APP_ID=990602627938098
> THREADS_APP_SECRET=a1b2c3d4...
> THREADS_REDIRECT_URI=https://your-domain.example/callback
> ```

## 三、先验证脚本本身可用（离线）

```bash
python threads_tester_analyzer.py demo
```

用内置样例数据跑通"读取 → 分析 → 出报告"全流程，不联网、不需要任何密钥，
用来确认 Python 环境和输出格式符合预期。

## 四、用到的接口与权限

| 用途 | 接口 | 权限 |
| --- | --- | --- |
| 换取访问令牌 | `POST graph.threads.com/oauth/access_token` | — |
| 换长期令牌 | `GET graph.threads.net/access_token`（`grant_type=th_exchange_token`） | — |
| 刷新长期令牌 | `GET graph.threads.net/refresh_access_token` | — |
| 测试者主页资料 | `GET /v1.0/me?fields=id,username,name,threads_profile_picture_url,threads_biography,is_verified` | `threads_basic` |
| 帖子列表（游标分页） | `GET /v1.0/me/threads?fields=...` | `threads_basic` |
| 帖子级洞察 | `GET /v1.0/{media-id}/insights?metric=views,likes,replies,reposts,quotes,shares` | `threads_manage_insights` |
| 账号级洞察 | `GET /v1.0/me/threads_insights?metric=...&since=&until=` | `threads_manage_insights` |
| 粉丝画像 | `GET /v1.0/me/threads_insights?metric=follower_demographics&breakdown=country` | `threads_manage_insights` |

默认申请权限 `threads_basic,threads_manage_insights`；如需读取回复内容，可在 auth 时加
`--scope threads_basic,threads_manage_insights,threads_read_replies`。

## 五、输出内容

每次 `analyze` 会在输出目录（默认 `threads_output/`）生成三份文件：

* `..._report.md` —— 中文分析报告
* `..._posts.csv` —— 每条帖子的明细表（可直接在 Excel 打开）
* `..._raw.json` —— 接口原始返回 + 完整分析结果，便于二次处理

报告包含：

1. 账号概览：粉丝数、播放、点赞、回复、转发、引用、分享、单帖均值、互动率
2. 最近 N 天 vs 前 N 天的环比（默认 30 天）
3. 内容构成：媒体类型分布、含媒体/链接/标签比例、文本长度、高频标签与关键词
4. 发布节奏：发帖频率、最活跃的星期与时段（按 `--tz-offset` 换算，默认 UTC+8）、发帖间隔
5. 排行榜：互动总量、播放、点赞、回复、互动率 Top N，附帖子链接
6. 粉丝画像（如开启）：国家/城市/年龄/性别分布
7. 主页浏览量时间序列（账号级 insights 的 `views`）

常用参数：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--max-posts` | 200 | 最多拉取多少条帖子 |
| `--since` / `--until` | 无 | 按日期过滤帖子，如 `--since 2026-01-01` |
| `--window-days` | 30 | 账号级洞察与环比的时间窗口 |
| `--tz-offset` | 8 | 本地时区相对 UTC 的偏移，用于"最活跃时段" |
| `--top-n` | 10 | 各排行榜条数 |
| `--out-dir` | `threads_output` | 输出目录 |
| `--delay` | 0.3 | 每次请求间隔秒数，遇到限流可调大 |

## 六、常见问题

| 现象 | 原因与处理 |
| --- | --- |
| 提示缺少权限 / 返回空数据 | 测试者未接受邀请，或授权时未勾选对应权限。让其重新走一次 `auth`。 |
| 令牌无效或已过期（错误码 190） | short-lived token 只有 1 小时；重新 `auth` 或执行 `refresh`。 |
| 洞察接口报权限错误 | 需要 `threads_manage_insights`，且测试者授权时必须勾选。 |
| 某条帖子的洞察是空的 | 转发他人内容（`REPOST_FACADE`）按文档返回空数组，属正常。 |
| 粉丝画像取不到 | 账号粉丝需 ≥ 100，且一次只能用一个 `breakdown` 维度。 |
| 提示 since/until 被拒绝 | 账号级洞察最早只支持 2024-04-13（Unix `1712991600`），脚本已自动兜底。 |
| 触发频率限制（错误码 4/17） | 调大 `--delay`，或减少 `--max-posts`。 |
| 网络超时 | 确认本机可访问 `graph.threads.net`；脚本已内置 4 次指数退避重试。 |

## 七、合规与安全

* 只能读取已授权该应用的测试者数据，请在授权范围内使用，遵守 Threads 平台条款与当地隐私法规。
* `Threads App secret` 只用于服务端换取/刷新令牌，不要写进客户端代码或提交到代码仓库。
* `.threads_token.json` 内含访问令牌，同样不要提交或外传；建议加入 `.gitignore`。
* 帖子级指标为 lifetime 口径且不含嵌套回复；播放量、分享量在官方文档中标注为"in development"，
  数值可能随时调整。
