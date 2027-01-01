# 用 AI 学会并用好 wmshare

本页回答一个问题：**怎么让 AI（国内优先 WorkBuddy、CodeBuddy、TRAE、通义 / Qoder、豆包工作、千问办公，以及 Claude Code、Cursor、自建 agent 等）第一次就写对
wmshare 取数代码**。优先用 MCP；没有 MCP 时用 skill 或文档上下文。完整的 46 个官方金融 Skill + 4 个投研 Role 在 [SkillHub](https://open.winmale.com/skillhub.html)（公开安装卡口径），客户端安装矩阵见 https://open.winmale.com/ai-clients.html 。

## 为什么这个 SDK 对 AI 友好

- **目录先行**：指标码与函数可编程检索（`cat.search("中文")`），AI 不需要"背"接口，
  查一下再用；编造的码在发请求前就被 `CatalogError` 拦下。
- **MCP server（本地 stdio / 远程托管 Streamable HTTP）**：29 个 task tools 覆盖发现、行情、财务、治理、披露、收息、估值、
  ETF、回测、宏观、龙虎榜、期货、公告结构化与批量；全部 310 个 friendly API（286 登记 +
  24 个组合接口）均可经 `wmshare_call(mode="api")` 兜底（macro 长尾与
  `cbond.article/figures` 仅网关路径）。输出统一 units/rows/next_action。
  结果是**结构化行数组**（DataFrame 在 MCP 边界统一转 records，NaN/NaT→null，
  可直接 `json.dumps`）；时间序列超 `max_rows` 保留**最新**一段，排名类列表仍保留头部。
- **skill 随包分发**：单位铁律、意图→接口决策树、坑位清单、错误速查，装进 agent 即生效
  （`wmshare.skill_dir()`）。
- **错误消息即修复指引**：401/403/429 的消息里就是申请与配置步骤，429 附批量续跑位置。
- **llms.txt**：仓库根的 AI 友好文档索引（[llms.txt 规范](https://llmstxt.org)），
  `llms-full.txt` 是接口章节拼接版（API 全量函数附录未内联，按需查 docs/API.md），可直接投喂。

## 路径 A：MCP server（推荐，AI 直接调工具）

```bash
pip install "wmshare[mcp]"
wmshare-mcp setup --api-key-stdin --market cn          # 单 Key v2（推荐；提示后粘贴 API Key）
# 旧版双 Key 仍可用：wmshare-mcp setup --client-id <AppId> --client-secret-stdin --market cn
wmshare-mcp doctor && wmshare-mcp --check
```

客户端配置只写启动命令，不写密钥。JSON 型客户端：

```json
{"mcpServers":{"wmshare":{"command":"wmshare-mcp","args":[]}}}
```

TOML 型客户端：

```toml
[mcp_servers.wmshare]
command = "wmshare-mcp"
args = []
```

本地 MCP server 走 **stdio**：客户端以子进程启动 `wmshare-mcp`，不监听端口。

**远程托管 MCP（免安装）**：不想在本机安装时，可直连官方 Streamable HTTP 端点
`https://api.winmale.com/v1/mcp`（test 为 `https://test-api.winmale.com/v1/mcp`）。

- **匿名直连（公共池）**：不带 `Authorization` 也能握手、列工具和调用数据工具——网关按访客 IP
  签名透传，sidecar 走匿名公共池，与匿名 SDK / SkillHub 同一套规则（共享额度、按来源 IP 限流/计量/封禁；
  长区间、全市场批量等重负载可能被拒）。适合零门槛试用。
- **带 MCP Token（自有应用额度）**：在 [开放平台 MCP 页](https://open.winmale.com/mcp) 登录后点
  「生成 MCP Token」，把一次性展示的 Token 填入客户端配置（默认有效期 90 天；轮换 API Key 或删除应用后立即失效）：

```json
{"mcpServers":{"wmshare":{"url":"https://api.winmale.com/v1/mcp","headers":{"Authorization":"Bearer <MCP Token>"}}}}
```

托管端点与本地 stdio 共用同一套 29 个 task tools、目录、应用计费/限流/审计；Token 仅随
`Authorization` 头逐请求直透，不落盘。匿名请求必须经 `/v1/mcp` 网关入口（由网关签出访客标识），
直连 sidecar 缺访客标识时返回 `visitor_ip_missing`，不裸落公共池。

doctor 成功时看 `ok=true`、`credentials.configured=true`、`client_constructed=true`；失败时
`ok=false` 会给出凭证或 client 错误。零凭证仍可用 `wmshare_status`、`wmshare_search(kind="api")`、
`wmshare_contract(kind="api")` 发现合同；真实取数返回 `credential_required` 修复步骤，不静默降级。

Agent 工作流：

1. `wmshare_status` 看市场、凭证、目录和 capability coverage；
2. `wmshare_search` / `wmshare_contract` 找标的、函数、指标码、friendly API 与参数；
3. 高频意图优先用 29 个 task tools（statement、segments、dividend、income、estimates、
   corporate、market、valuation、etf、backtest、macro（含美宏观 us_* action）、toplist、
   futures、pdf、intl、notice 等领域面都已 first-class 暴露）；
4. 多标的用 `wmshare_batch`；`params/raw/units` 会透传给 SDK `batch_iter`；
5. 长尾目录函数用 `wmshare_call(mode="catalog")`，长尾 friendly API 用
   `wmshare_call(mode="api")`；**调用前想估算 EC 消耗**用 `wmshare_call(mode="cost",
   target=..., arguments={...})`（返回区间估算，不发起取数；无模型接口如实返回 None）；
6. 超限结果先读 `meta.next_action`，再改 `output=summary/count` 或缩小范围；
7. 429 时保留 `partial=true`、已完成结果、`resume_start`、`resume_symbols` 和
   `retry_after_seconds`，等待后续跑，不重试已完成部分。

429 响应关键字段示例：

```json
{"ok":false,"partial":true,"meta":{"resume_start":500,"resume_symbols":["600519"],"retry_after_seconds":3},"error":{"kind":"LimitError","code":"rate_limited"}}
```

## 路径 B：装 skill（无 MCP 时一条命令）

国内客户端优先：WorkBuddy 用 `~/.workbuddy/skills/`，CodeBuddy 用 `~/.codebuddy/skills/`，TRAE 用 `~/.trae-cn/skills/`，通义 / Qoder（灵码）用 `~/.lingma/skills/`；Cursor、Claude Code、Codex、GitHub Copilot、Gemini CLI、Windsurf、OpenClaw 等各有对应目录，通用兜底 `~/.agents/skills/`。

```bash
cp -r "$(python3 -c 'import wmshare; print(wmshare.skill_dir())')" ~/.agents/skills/wmshare
# 国内客户端示例：cp -r "$(python3 -c 'import wmshare; print(wmshare.skill_dir())')" ~/.workbuddy/skills/wmshare
# 豆包工作、千问办公等支持自定义连接器的客户端优先走 MCP（见上节）
```

装完无需再解释用法——AI 会在写代码前先查目录。验证方式（把这句话发给 AI）：

> 用 wmshare 帮我取 600519 近 30 根日 K，并给出 TTM 股息率与 PE 分位。

正确行为：先 `cat.search` 确认接口与指标码，再写 `cli.kline.bars("600519", n=30)` 与
`cli.indicator.get("600519", "$PCT_PE_TTM_10Y_LAST")`；涨跌幅/股息率/分位读小数
（0.0396 = 3.96%），不做二次换算。日更取最新一根用 `cli.kline.last(sym)` 或
`cli.kline.snapshot(codes)`（列表 ≥3 票自动批量，≈60~90 EC/票），勿逐日重拉大窗口；补区间用
`cli.kline.bars(begin=, end=)`（计费≈区间内实际根数）。

## 路径 C：文档作上下文（无 skill / 无 MCP 的 agent）

接口按资产类别分章、章内按业务类目分组（接口级唯一归属），目录树见
[API.md](API.md)「核心接口参考」与 [llms.txt](../llms.txt) 的「Interface Catalog Tree」段。


把以下材料之一放进 system prompt / 项目上下文（按上下文预算从大到小）：
`llms-full.txt`（接口章节全文）→ `README.md + docs/GUIDE.md` → `docs/GUIDE.md + docs/API.md`。

可直接复制的提示词模板：

```text
你将帮我用 wmshare（Python 财经数据 SDK，覆盖 A/港/美）写取数与分析代码。规则：
1. 目录先行：任何指标码/函数名/参数先查内置接口目录（wmshare.load() 后 cat.search /
   cat.function），禁止凭记忆编造；
2. 单位铁律：比率/涨跌幅/分位一律小数（0.0396 = 3.96%、0.42 = 42% 分位），金额=元、
   量=股，不要做二次换算；宽度接口的 *_pct 2.0 起也是小数（1.x 百分数例外已移除）；
3. 批量铁律：多标的取数用 cli.batch_all / cli.batch_iter（原生批量路由 1 次；
   其余按 500/批，A 股 5,375 家 11 次），绝不写 for 循环逐票请求；一个批次只能同一个市场；
   注意批量省的是请求次数不省 EC（开放 API 按计算量计费，多标的脚本按标的数
   逐票计价）——全市场最新快照类数据优先用服务端一次取数接口
   （如 cli.moneyflow.board()），大消耗看 BatchResult.ec_cost / cli.last_ec_cost；
4. 错误处理：捕获 WmshareError 并把消息原文打印/转述给我——消息自带修复步骤，
   DataError 是数据报警，不许静默吞掉。
凭证已通过 WMSHARE_API_KEY（单 Key v2，优先）或 WMSHARE_CLIENT_ID / WMSHARE_CLIENT_SECRET（旧版双 Key）环境变量配置，
代码里用 wmshare.Client.from_env()，不要把密钥写进代码。
```

## 路径 D：报错驱动（零配置兜底）

没有凭证？`Client.from_env()` 无凭据自动免注册免费试用（真实数据，按来源网络限流，需网络）——让 AI 直接在真实接口上验证调用形态；回落被关闭（`WMSHARE_DISABLE_ANON=1`）时按报错指引配置凭证。

错误消息本身就是为了"贴给 AI 能直接修"设计的：

| 看到的报错 | 消息里已包含 | AI 能直接做的事 |
|---|---|---|
| `AuthError` 401/403 | 申请 AppID 的步骤与三种配置方式 | 引导你配置凭证 |
| `LimitError` 429 | 已完成标的数与 `codes[done:]` 续跑切片 | 改写成 `batch_all(name, codes[done:])` 续跑 |
| `CatalogError` | "查目录"提示 | `cat.search` 找到正确码后重写 |
| `UsageError` | 参数合同出处（`cat.function()["params"]`） | 按合同修正参数名/类型 |

把 traceback **原样**贴给 AI（不要只截图摘要），这是成本最低的排障路径。

## AI 常见错误对照表

| AI 容易犯的错 | 后果 | 给 AI 的纠正指令 |
|---|---|---|
| 凭记忆编造指标码 | `CatalogError` | "先 `cat.search` 确认码存在，再写取数代码" |
| 把小数又 ×100 | 全部数值错 100 倍 | "返回值已是小数，展示时才格式化成百分比" |
| `for code in codes:` 逐票请求 | 全市场必撞 429 | "改 `cli.batch_all(name, codes)`，5,375 家=1 次请求（kline.snapshot；其余按 500/批 11 次）" |
| 全市场指标截面逐票 `indicator.metrics` | 请求与 EC 双爆（实测全市场 ≈5,691 次 / ≈45.6 万 EC；screener 同款 1 次 ≈227 EC） | "多票截面改 `cli.screener.query(where=..., fields=codes)` 一次查完；少量多票用 `IndicatorAdapter.many(symbols, codes)`" |
| 把全市场塞进一次批量反复跑 | 请求次数省了，EC 按标的数逐票计价照全额扣——重放几百遍会打穿配额 | "最新快照类用 `cli.moneyflow.board()` 一次取数；确需逐票历史用 batch_iter 边取边落盘，别循环重放" |
| MCP 长结果塞爆上下文 | 后续推理变慢 | "改 `output=summary/count`，或缩小日期/标的范围" |
| 一个批次混 A 股与港股 | 数据静默错误 | "一个 Client 只服务一个市场，分三次跑（共 29 批）" |
| try/except 吞 `DataError` | 错误量级入库 | "DataError 是数据报警，先看消息再决定" |
| `up_pct` 当百分数 | 差 100 倍 | 1.x 宽度接口 `*_pct` 是百分数；**2.0 起为小数**（0.803 = 80.3%） |
| `call_batch(on_error="skip")` 票级容错 | 逐票发请求，11 批放大成 5,375 次，正好制造 429 | "改批级 `batch_all(on_batch_error='skip')`——两个参数名不同是刻意的" |
| screener 按 topN 抽样后再逐票补判 | 系统性漏样本（实测真命中 108 只、按排序取前 60 只捞到 8 只） | "`count` 才是全市场命中数，用 offset 翻页取全" |
| 把列表传给单票布尔门面（screen_above_ma20 / has_buyback / is_etf） | 旧版恒返回 True（静默错值），现在 SDK 直接报错 | "多票布尔判定用 `cli.call_batch('<目录函数>', syms)`，报错消息里带函数名" |
| 行业情报主体名靠猜（写「比亚迪」） | 时序面按披露原文精确匹配，猜名=静默空表 | "先 `cli.macro.intel_list('<族>')` 取当期全名单，主体名一字不差再传 `intel_series`；`n` 是期档数不是行数" |
| 整句自然语言直接喂 `cat.search` / `wmshare_search`（如「北向资金净买入」） | 整句命中质量差甚至空（引擎无中文分词，靠 bigram 兜底） | "拆出关键词再搜（`cat.search(\"北向\")` 一发即中）；空结果用 `cat.search_suggest(整句)` 取换词建议" |
| `cli.call("kline.bars")` / `cat.function("kline.bars")` 门面名直调 | 旧版裸报「未知函数」（门面名/目录名双轨） | "2026-12-25 起具体门面名自动解析到权威底层合同；真组合面（`cbond.daily` / `statements.income` 等）给「请用 `cli.<域>.<方法>()`」处方——`cat.search` 现在也能直接搜到组合面（kind=api 段）" |
| `cli.kline.bars(begin=, end=)` 以为按区间根数计费 | 实测按扫描窗计费、每片 ≤max_limit 行（2026-12-25 实测单片 500 行 ≈5.6 万 EC）；旧文案「≈区间实际根数」已证伪 | "窄区间/日更用 `n=` 形态（5 根实测 985 EC）或 snapshot；动手前 `cli.cost_estimate` 估" |

自查一行命令（验证 AI 写的指标码是否存在）：

```bash
python3 -c "import wmshare; print(wmshare.load().metric('\$PE_TTM_LAST'))"
```

## 凭证安全（AI 协作红线）

- 密钥只放环境变量或 `~/.wmshare/credentials.env`（`.gitignore` 已覆盖 `.env`）；
- **不要**把 API Key 粘贴进对话、代码、issue 或让 AI 写死在脚本里；
- AI 只需要知道"凭证已配置"——代码统一 `wmshare.Client.from_env()`；
- 怀疑泄漏时到开放平台重置 API Key。

## 进阶

- **全文投喂**：`llms-full.txt`（README + 指南 + AI.md + API 接口章节拼接；全量函数附录未内联）适合大上下文
  agent；`llms.txt` 是带注释的链接索引，适合按需抓取。
- **skill 源文件**：`wmshare.skill_dir()` 返回随包路径，可直接读 `SKILL.md` 原文
  （不装目录、只要 AI 读一遍也有效）。
- **MCP 自检**：`wmshare-mcp --check` 零凭证校验 29 个工具注册；`wmshare-mcp doctor`
  额外检查凭证与市场配置；MCP resource `wmshare://coverage` 暴露能力矩阵。
- **编程自查**：`cat.search / cat.function / cat.metric / cat.symbols_search` 全部
  离线零额度，适合做 agent 工具调用前的静态校验。
