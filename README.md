# wmshare

> English version: [README.en.md](README.en.md)

> **经过治理的数据，才是 AI 时代的资产；未经治理的数据，是垃圾资产。**
> wmshare 把 A股 / 港股 / 美股的一手披露数据治理成这样的资产：口径统一、单位可校验、
> 指标服务端算好、接口一查就用——AI 和人都能直接引用而不必先怀疑数字。

## 定位：个人金融数据库的 Python SDK

**个人金融数据库的官方 Python SDK**——赢麻了是面向个人投资者的个人金融数据库；wmshare 不用自建数据管线、不必另购机构终端，一个 SDK 拿全 A 股 / 港股 / 美股：

- **数据覆盖全**：41 个数据域 · 494 个底层函数 · 3109 个指标代码（SDK 内置目录全量，含内部保留码；开放平台对外公开目录以 open.winmale.com 当前快照为准）；A 股深度覆盖（行情/资金/两融/龙虎榜/股东/转债/期货/宏观）+ 港股美股披露与行情（分层见下表）
- **结构化完整**：口径统一、单位可校验（率=小数、额=元、量=股），AI 与人都能直接引用
- **指标预计算**：估值分位、多窗口均值、行业相对位服务端算好直出，省去自算与昂贵的企业级数据源
- **免费可用**：不注册也能 `wmshare.Client.from_env()` 免注册取真实数据；免费版可用，基础版 ¥8.88/月、专业版 ¥12.88/月起
- **性价比**：按需取数、拉多少付多少，免费档即可完成日常研究
- **AI 亲和**：机器可读目录 + llms.txt + MCP server + Agent 技能；国内客户端优先 WorkBuddy、CodeBuddy、TRAE、通义 / Qoder，豆包工作、千问办公走 MCP
- **边界与可靠性**：面向个人与团队的日常研究与轻量生产，非逐笔 Level-2 / 高频撮合；公开文档未承诺机构级 SLA（机构级 SLA、私有化与商务合作联系 support@yamaltech.cn）；开源仓库 + CI + CHANGELOG + 版本兼容政策可查

[![PyPI](https://img.shields.io/pypi/v/wmshare)](https://pypi.org/project/wmshare/) [![Python](https://img.shields.io/pypi/pyversions/wmshare)](https://pypi.org/project/wmshare/) [![CI](https://github.com/open-winmale/wmshare/actions/workflows/ci.yml/badge.svg)](https://github.com/open-winmale/wmshare/actions/workflows/ci.yml) [![License: BSD-3-Clause](https://img.shields.io/badge/license-BSD--3--Clause-blue)](LICENSE)

> **English TL;DR** — `wmshare` is a BSD-3-Clause Python SDK for China A-share / Hong Kong / US
> market data: k-line, intraday, money flow, statements, screener, whole-market batch, and
> **3,109 server-precomputed metrics** (percentile ranks, multi-window averages, industry-relative
> ranks — no DIY computation). Ships a searchable interface catalog, data guards and AI skill. **No sign-up**
> needed: `wmshare.Client.from_env()` auto-falls-back to free guest access (real data).
> The official Python SDK for WinMale, a personal financial database for individual investors: full coverage, fully structured, free to start, AI-agent ready.
> **Install**: `pip install wmshare`. **Full English quickstart**: [docs/QUICKSTART_EN.md](docs/QUICKSTART_EN.md).

> ⚠️ **取数前先确认版本。** 低于 **4.9.0** 的版本在批量取数上按票线性放大 EC，服务端会
> 直接拦截（实例：1.19.0 客户端把 500 票 `kline.snapshot` 拆成逐票调用，预估 5.12M EC，
> 已拦下、未扣费）。查版本 `python -c "import wmshare; print(wmshare.__version__)"`，
> 升级 `pip install -U wmshare`。新版在落后时会主动提示；**旧版读不到这个提示**。

## 目录

[项目定位](#定位个人金融数据库的-python-sdk) · [主站 / 开放平台 / SkillHub](#主站--开放平台--skillhub) · [账号档位与权益](#账号档位与权益) ·
[包含什么数据](#包含什么数据) · [示例与截图](#示例与截图) · [上手教程](#上手教程) ·
[按需取数](#按需取数作者的建议) · [给 AI / Agent](#给-ai--agent) ·
[三大方案与示例报告](#三大方案与示例报告) · [更多](#更多)

## 主站 / 开放平台 / SkillHub

同一套数据三层入口，按你「想怎么用」选：

- **[open.winmale.com](https://open.winmale.com)（开放平台）** — 数据的**说明书与调试台**。
  每个接口一页：输入参数、输出字段（带单位）、**真实网关响应样本**、**可在线测试**，
  还有指标目录、分析脚本目录、限流与 EC 说明。下面「包含什么数据」每行都可以直接跳进去看。
- **[winmale.com](https://winmale.com)（主站）** — 不想写代码就看结果：估值阶梯、
  可转债、指数定投、财报专业版（三表十年表页）、抄作业（13F）、市场总览。
- **[SkillHub](https://open.winmale.com/skillhub)** — 在 AI 助手里用自然语言提问：
  46 个官方金融 Skill + 4 个投研 Role（SkillHub 公开安装卡口径，与站点一致），国内优先装进 WorkBuddy、CodeBuddy、TRAE、通义 / Qoder（灵码），也支持 Cursor、Claude Code、Codex 等；豆包工作、千问办公经 MCP 接入（本地 stdio 或官方远程托管，矩阵：https://open.winmale.com/ai-clients.html）。

**本 SDK 是开放平台的官方 Python 封装**：取数走同一套接口与额度，但把目录、单位换算、
数据守护、批量与重试都做在客户端。

## 账号档位与权益

| 形态 | 开放接口（SDK / API） | 主站页面功能 | 价格与配额 |
|---|---|---|---|
| 匿名（不配凭证） | 数据查询与选股可调；策略保存等有状态能力需凭证 | 无（无账号，会员功能需登录） | 免费；公开池共享额度、按网络限流、不补给 |
| 免费版 | 全部接口可调 | 基础行情与选股页面 | 免费；小额周补给 |
| 基础版 | 全部接口可调 | + 在岗助手、深解讨论 / 写互动、市赚率诊断、市场宽度 | 折合每天几毛钱（¥8.88/月，年付 ¥95.9 起）；更大周补给与限速 |
| 专业版 | 全部接口可调 | + 深解提交、市赚率阶梯 / 13F / 银行 PB | 折合每天几毛到一块（¥12.88/月，年付 ¥139.1 起）；最大周补给、更高限速与单次上限 |

三档价格与配额快照（2026-12-15）：免费版可用；基础版 ¥8.88/月；专业版 ¥12.88/月；另有年付与充 EC 包。实时价格、配额与限速以 [会员权益](https://open.winmale.com/benefits) 与 [限速与 EC 配额](https://open.winmale.com/docs?key=rate-limits) 为准。

**匿名也能用，但有边界**：`Client.from_env()` 不配凭证即自动免注册；额度由全体匿名共享、按来源网络限流，且**单次算力有上限**，重负载接口容易被服务端拒绝。
重负载或长期使用请注册配凭证。

**优先用平台默认 AppID**（`wm_def_`，登录即自动创建）：它的额度跟随主站账号会员档、每周自动补满。

权威口径与入口（数字都在这里，跟着平台更新）：

- 三档权益对比（**免登录可看**）→ [会员权益](https://open.winmale.com/benefits)
- 权益开通与续费 → [主站个人中心](https://winmale.com/profile)
- 当前用量与档位 → [开放平台控制台](https://open.winmale.com/console)
- 各档配额、限速与计费口径 → [限速与 EC 配额](https://open.winmale.com/docs?key=rate-limits)
- AppID 与凭证、默认应用与自建应用的差别 → [AppID 与凭证](https://open.winmale.com/docs?key=appkey)

## 包含什么数据

内置接口目录：**41 个数据域 · 494 个底层函数 · 3109 个指标代码**
（上游 inventory 545 = 494 对外 + 22 个内部 helper + 29 个待收编公开面）；友好层 **286 个核心接口**（+ 24 个组合接口 = 310 个标准化接口；SDK 目录另含内部保留码，开放平台对外公开目录以 open.winmale.com 当前快照为准），
按使用视角组织为 12 个指标组、94 个精选常用指标代码。全库统一口径：率=小数（指标层 0.332 = 33.2%）、金额=元、量=股，每个接口的单位写在它的接口页与 [API 参考](docs/API.md)。
表末列直达开放平台的接口页（参数表、输出字段、真实响应、在线测试）。

| 数据类别 | 市场 | 包含什么 | 开放平台文档 |
|---|---|---|---|
| **财务数据** | cn / hk / us（附注/估值/分部等仅 cn） | 三大报表 + 主要指标（季度粒度、披露原币；CN 三表含币种/公告日 meta 行）、分红历史与 TTM 股息率、派息率；财报附注与会计政策、审计意见、每日估值、经营分部、业绩预告/快报与披露节奏、**11 个质量筛选器**、收息排行与诊断、分红日历（后四项仅 cn） | [statements.balance](https://open.winmale.com/sdk-api/statements/balance) · [dividend.history](https://open.winmale.com/sdk-api/dividend/history) · [valuation.daily_basic](https://open.winmale.com/sdk-api/valuation/daily_basic) |
| **股本股东** | cn（高管名册 cn/hk/us） | 十大股东与户数、股本结构、股权质押（明细+比例+行业分布）、解禁与回购、机构持股（占比/沪港通/国家队）、高管名册（三地：HK 董事及最高行政人员、US SEC 口径；增减持仅 A 股）、公司投资（募投项目/长期股权投资/委托理财/证券投资）、并购重组/关联交易/担保/诉讼处罚、融资事件 | [equity.query_holder10](https://open.winmale.com/sdk-api/equity/query_holder10) · [equity.query_hgt](https://open.winmale.com/sdk-api/equity/query_hgt) · [equity.query_raise_projects](https://open.winmale.com/sdk-api/equity/query_raise_projects) |
| **A股数据** | cn | 日/周/月 K（三种复权，覆盖起点见接口页）、1 分钟分时与历史分时、快照与盘中、条件选股、涨跌全景、资金流、**杠杆率**、两融、龙虎榜、大宗交易、股东增减持、涨跌停/炸板榜、板块与概念、交易日历、公司档案与代码表 | [kline.bars](https://open.winmale.com/sdk-api/kline/bars) · [margin.leverage](https://open.winmale.com/sdk-api/margin/leverage) · [stocks.list](https://open.winmale.com/sdk-api/stocks/list) |
| **公告与研报** | cn / hk（公告）；预测仅 A 股 | 公告检索（cn/hk）与 PDF 全文解析（cn）、披露文件与财报原文（cn）、机构盈利预测与评级（A 股；港股专用预测走 intl）、研报（cn）、公告交易信号（回购/减持）、新闻联播/互动易/7×24 快讯（元数据行，cn）；美股 SEC 申报清单见「港股与美股」行 | [notice.find](https://open.winmale.com/sdk-api/notice/find) · [pdf_doc.read_markdown](https://open.winmale.com/sdk-api/pdf_doc/read_markdown) · [estimates.query_forecast](https://open.winmale.com/sdk-api/estimates/query_forecast) |
| **指数与行业** | cn | 指数键目录、成分股与权重、**指数与申万一级行业估值趋势**（周频整体法 PE/PB，约 14 年，带 3/5/10 年分位）、成分日快照（前向 PIT）、申万行业比较（估值/份额/收益/效率/股息） | [index.trend](https://open.winmale.com/sdk-api/index/trend) · [sw.valuation](https://open.winmale.com/sdk-api/sw/valuation) |
| **宏观** | cn / us | 宏观时序与 as-of、中债收益率曲线、官方储备（外汇/黄金）、人民币汇率（中间价 + 中行牌价）、行业情报名单/时序（家电产销/新势力交付/乘联会排行 4 族）、美国宏观精选 88 条序列 | [macro.query](https://open.winmale.com/sdk-api/macro/query) · [macro.intel_list](https://open.winmale.com/sdk-api/macro/intel_list) · [fx.rate](https://open.winmale.com/sdk-api/fx/rate) |
| **ETF** | cn / hk / us | 场内 ETF 九视图（净值/溢价/份额/持仓/分红…）、ETF 日 K 与 1 分钟分时 | [etf.card](https://open.winmale.com/sdk-api/etf/card) · [etf.nav](https://open.winmale.com/sdk-api/etf/nav) |
| **转债与衍生** | cn | 可转债全市场面板（快照+条款事件+盘中价+强赎计数+下修地板）、条款事件流、正股关联、独立日 K 与分时、日更事实包 → 成稿 → 出图；期货主力连续与仓单/持仓/结算；金融期权三所合约与 T 型截面；金交所现货 | [cbond.report](https://open.winmale.com/sdk-api/cbond/report) · [futures.bars](https://open.winmale.com/sdk-api/futures/bars) · [option.chain](https://open.winmale.com/sdk-api/option/chain) |
| **港股与美股** | hk / us | 港股 CCASS 筹码、主要股东、机构评级、盈利预测、港美沽空、**美股 SEC 申报清单与 13F 机构持仓**（清单含原文 url，非正文/XBRL）、美股发行信息、港股/美股高管名册（equity.query_executives） | [intl.query_ccass](https://open.winmale.com/sdk-api/intl/query_ccass) · [intl.holdings13f_holdings](https://open.winmale.com/sdk-api/intl/holdings13f_holdings) |

## 示例与截图

**每个接口都有这样一页**（开放平台）：参数表、输出字段（带单位）、可直接复制的示例、
真实网关响应样本、在线测试，以及这一页的实测 EC——「包含什么数据」表里每一行都能跳进去：

![开放平台接口文档页：cli.statements.income 的参数、输出字段、示例与实测 EC](docs/img/open-platform-api.png)

**10 行代码筛出高股息 + PE 十年低位的股票**（2026-11-19 真实数据，Jupyter）：

![notebook 实战：Jupyter 里 10 行代码筛出高股息 + PE 十年低位的股票](docs/img/quickstart.png)

挑选高股息 + 低估值的股票，一条表达式交给服务端索引引擎扫全市场（不是逐票请求、
也不是本地过滤）。`count` 是**真实命中数**，`rows` 只是前 N 条：

```python
import wmshare

res = wmshare.Client.from_env().screener.query(
    "$BONUS_RATE_3Y_AVG_LAST > 0.03 && $ROE_TTM_LAST > 0.15"
    " && !$IS_ST && !$IS_SUSPEND",
    order="$BONUS_RATE_3Y_AVG_LAST", limit=10,
)
print(res["data"]["count"])    # 全市场命中数（不是 10）；2026-11-10 实测 108
for r in res["data"]["rows"].head(5).to_dict("records"):   # rows 是 DataFrame
    print(f'{r["symbol"]}  {r["name"]}  '
          f'三年股息率均值 {r["$BONUS_RATE_3Y_AVG_LAST"]:.2%}  '
          f'ROE {r["$ROE_TTM_LAST"]:.2%}')
# 900948  伊泰B股  三年股息率均值 21.04%  ROE 16.31%
```

单票快查更便宜——只取你要的那几个数（估值分位、TTM 股息率这类指标**服务端算好直出**，
不用自己拉历史再算）：

```python
import wmshare
cli = wmshare.Client.from_env()

print(cli.dividend.yield_ttm("600519"))                      # 0.0396 → TTM 股息率 3.96%
print(cli.indicator.get("600519", "$PCT_PE_TTM_10Y_LAST"))   # 0.42  → PE 十年分位
print(cli.indicator.get("600519", "$CUR_IND_ROE_PCT_LAST"))  # 1.0   → 行业内 ROE 最高
```

可转债日更一条链路出图文（成品长什么样见 [示例报告](docs/samples/cbond_daily_report.md)）：

```bash
wmshare cbond daily --out ./cb/     # 事实包 + 成稿 + 图 + manifest.json
```

## 上手教程

**第 1 步 · 安装与首跑**（不需要注册）：

```python
import wmshare
cli = wmshare.Client.from_env()          # 无凭证自动免注册免费试用
print(wmshare.__version__)               # 取数前先确认版本（见首屏提示）
print(cli.screener.index_breadth_summary()["total"])   # 5685
```

安装 `pip install wmshare`；国内直连不稳时换源：
`pip install -i https://pypi.tuna.tsinghua.edu.cn/simple wmshare`。

**第 2 步 · 查目录再写代码**——函数名、参数、指标码都在内置接口目录里，查得到才写得对：

```python
import wmshare

cat = wmshare.load()
print(cat.search("股息"))                        # 函数 + 指标码混合检索（中文口语可查）
print(cat.function("bonus.snapshot_yield_ttm"))  # 参数 / 返回 / 示例合同
```

**第 3 步 · 配置凭证（可选，长期额度用）**——在开放平台「我的 → 我的应用」取 `AppId` 与
`API Key`（缺一不可，**用平台默认应用**，理由见上节）。
新接入推荐使用**单 Key v2**：在「我的应用 → API Keys」创建一个 Key，`export WMSHARE_API_KEY=<Key>` 即可
（`Client(api_key="...")` 同理）；旧版 `WMSHARE_CLIENT_ID + WMSHARE_CLIENT_SECRET` 双 Key 继续可用，
两者都配置时 `WMSHARE_API_KEY` 优先。

```bash
export WMSHARE_CLIENT_ID=<AppId> WMSHARE_CLIENT_SECRET=<API Key>   # 方式一：环境变量
# 方式二：~/.wmshare/credentials.env（KEY=VALUE 每行一条）
# 方式三：cli = wmshare.Client(client_id="...", client_secret="...")
```

**第 4 步 · 动手前先估成本**（EC 按服务端物化的行计费）：

```python
import wmshare

cli = wmshare.Client.from_env()
print(cli.cost_estimate("kline.bars", symbol="600519", n=30))
```

**第 5 步 · 不写 Python 也能出成品**——装完即得 `wmshare` 命令，四个任务动词直出
md/csv/xlsx，其余目录函数用 `call k=v` 透传：

```bash
wmshare screen --where "$ROE_TTM_LAST > 0.15" --order "$BONUS_RATE_3Y_AVG_LAST" --out roe.xlsx
wmshare income --top-n 20 --diagnose 600900,600519 --out ./income/   # 收息排行 + 单票诊断
wmshare index trend --keys index.hs300,index.csi500 --out trend.md   # PE/PB 历史分位
wmshare call kline.query_bars sym=600519 limit=30 --json             # 其余函数透传
```

系统学一遍：65 个编号示例见 [examples/](examples/README.md)（入门 → 进阶 → 生产 → AI →
成品出口，CI 端到端覆盖）；完整指南见 [GUIDE.md](docs/GUIDE.md)。

<!-- mcp-name: io.github.open-winmale/wmshare -->

## 按需取数（作者的建议）

数据是算出来的，不是免费的。**拉多少付多少**——能答你问题的最小样本，就是最好的样本。
K 线尤其不要一次拉很久：全史回拉一只票就是数十万 EC，全市场全史是亿级。服务端对
并发与频次有硬限制，多标的逐票循环必撞限。

| 你的场景 | 该用的入口 | 说明 |
|---|---|---|
| 看最近一段走势 | `cli.kline.bars(sym, n=30)` | 默认 120 根，按需要调小 |
| 补最新一根 | `cli.kline.last(sym)` / `cli.kline.snapshot([...])` | 列表 ≥3 票自动走批量原生接口 |
| 补区间缺口 | `cli.kline.bars(sym, begin=, end=)` | 自动分页，只为缺口付费 |
| 当日盘中分时 | `cli.kline.min1(sym)` | 单票当日，含采样 OHLC |
| 历史分时回看 | `cli.kline.min_bars(sym, day=)` | 单票单日一包；2026-12-08 起三市场 seal 档带采样 OHLC，最近 5 日缺 OHLC 按需回补（更早档仅 close+累计量额） |
| 全史回拉 | 仅回测/研究确需 | **先 `cost_estimate` 再取** |

三条纪律：① 日更不要重拉大窗口（补最新一根用 `last`/`snapshot`）；② 多标的走
`cli.batch_all(name, codes)`，逐票循环会撞并发与频次限制；③ **批量省请求不省 EC**——
EC 按服务端物化的行计费，`cli.cost_estimate(...)` 先估，`last_ec_cost` /
`BatchResult.ec_cost` 回传每次消耗，超 `ec_warn_threshold` 会告警。

量级表、回补与日更的分工见 [GUIDE · K 线回补 vs 日更](docs/GUIDE.md#55-k-线回补-vs-日更两种负载两种取法别混用)。

## 给 AI / Agent

- **先查目录再写代码**：`python3 -c "import wmshare; print(wmshare.load().search('股息'))"`
- **MCP server**：29 个 task tools + **全部 310 个 friendly API**（286 核心 + 24 个组合接口，`wmshare_call(target=..., mode="api")` 兜底），两种接入：
  - **本地 stdio**：`pip install "wmshare[mcp]"` → 单 Key：`wmshare-mcp setup --api-key-stdin --market cn`（推荐；旧版 `--client-id <AppId> --client-secret-stdin` 仍可用；`wmshare-mcp doctor` 体检），最小配置 `{"mcpServers":{"wmshare":{"command":"wmshare-mcp","args":[]}}}`。
  - **官方远程托管（Streamable HTTP，免安装）**：`https://api.winmale.com/v1/mcp`；不带 `Authorization` 直接连也可用——匿名请求走公共池（与匿名 SDK / SkillHub 同一套规则：共享额度、按来源 IP 限流；重负载接口可能被拒）；登录后在 [开放平台 MCP 页](https://open.winmale.com/mcp) 生成 `MCP Token`（仅展示一次，默认 90 天；轮换 API Key 或删除应用即失效），以 `Authorization: Bearer <MCP Token>` 使用自己的应用额度与限流。
  国内客户端可接豆包工作、千问办公等支持自定义连接器的客户端；接入路径见 [AI.md](docs/AI.md)。
- **skill 随包分发**：`wmshare.skill_dir()` 可复制进 `.agents`/`.workbuddy`/`.lingma`/`.trae-cn`/`.cursor`/`.claude` 的 `skills/`；完整的 46 个金融 Skill + 4 个投研 Role 在 [SkillHub](https://open.winmale.com/skillhub.html)（客户端矩阵：https://open.winmale.com/ai-clients.html）。
- **AI 友好索引**：[llms.txt](llms.txt)（索引）/ [llms-full.txt](llms-full.txt)（接口章节拼接，大上下文直读）。

## 三大方案与示例报告

三个高频投研场景已固化成方案（数据面 → 分步流程 → 产出物 → EC → 口径坑位 → 可运行示例）：

- **财报解读**：三表结构 → 指标十年 → 现金流质量 → 附注与会计政策穿透 → [SOLUTIONS §1](docs/SOLUTIONS.md#1-财报解读从三表到附注穿透)
- **可转债全景**：全市场面板 → 三道闸 → 强赎/下修状态机 → 事件日历 → 图文成稿 → [SOLUTIONS §2](docs/SOLUTIONS.md#2-可转债全景面板--事实包--图文)
- **股息全景**：全市场排行 → 单票诊断 → 分红日历 → 收益拆解 → [SOLUTIONS §3](docs/SOLUTIONS.md#3-股息全景发现--研判--跟踪--验证)

示例报告（真实产物，含数据截止日与一键复现）：
[可转债全景日报](docs/samples/cbond_daily_report.md) — 312 只在市转债、双低中位 206.09、
双低榜前 20、条款事件日历、全表面板与指标解释。

## 更多

- **文档中心 [docs/](docs/README.md)**：使用指南 GUIDE（单票菜谱/批量/多市场/故障排查）·
  指标库 [INDICATORS.md](docs/INDICATORS.md) · AI 用法 · 三大方案 · [API 参考](docs/API.md)
- **生态**：[big-winner](https://github.com/open-winmale/big-winner)；成品出口 `wmshare.export`
  可把信封/DataFrame 落成带口径表头的文件（`write_bundle` 附 manifest.json）
- **许可**：[BSD-3-Clause](LICENSE)，可自由使用、修改、再分发（含商业用途）。云端数据服务需
  [开放平台](https://open.winmale.com)账号（额度见上节）。数据仅供研究参考，不构成投资建议。
- **反馈**：[Discussions](https://github.com/open-winmale/wmshare/discussions) /
  [Issues](https://github.com/open-winmale/wmshare/issues) / QQ 群 `1127142074`（搜索「wmshare开源交流群」）

![wmshare开源交流群 QQ 群二维码（群号 1127142074，扫一扫加入）](docs/img/qq_group_qr.png)
