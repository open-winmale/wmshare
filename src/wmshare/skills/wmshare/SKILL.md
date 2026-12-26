---
name: wmshare
description: 用 wmshare Python SDK 或本地/远程托管 MCP server 取 A 股数据：K 线（三种复权）、盘中快照、1 分钟分时、资金流、三大报表、3056 个指标码、选股筛选与全市场涨跌全景、分红、公告、公司档案。配置开放平台凭证后即可取数；内置接口目录可编程查询，指标码/函数名先查目录、禁止臆造。用户要 A 股行情/财务/指标/选股/分红/公告数据时用本 skill，即使用户没点名 wmshare。
when_to_use: 用户需要 A 股个股或全市场数据（价格、财务、指标、筛选、分红、公告）来回答问题、做分析或写代码时。
---

# wmshare：A 股个股数据 SDK

wmshare 是覆盖 A 股、港股、美股的 Python 财经数据 SDK（BSD-3-Clause 开源，云端数据服务需账号与配额）。本 skill 教你怎么把它
用对：先装好、先查目录、按单位铁律读数、按决策树选接口。

**MCP 优先级**：如果当前 AI 客户端已连接 `wmshare` MCP server，先用 `wmshare_search` /
`wmshare_contract` 发现合同，再优先用 29 个 task tools（quote/history/metrics/company/screen/
disclosures/statement/segments/dividend/income/estimates/corporate/market/valuation/etf/
backtest/macro/toplist/futures/pdf/intl/notice 等）；
多标的用 `wmshare_batch(params=...)`。长尾目录函数和 friendly API 分别用
`wmshare_call(mode="catalog")` / `wmshare_call(mode="api")`。没有 MCP 时继续按下面的 SDK 决策树写代码。

**它不是**：撮合级/组合级回测引擎（单股均线买卖点回测用 `cli.backtest.run`：次日开盘成交、
T+1、整手、佣金/印花固定，不复现盘口排队与分红税）；数据库（数据经云端 API 运行时获取，
不随包分发）；全品类数据超市（41 个数据域，覆盖 A 股个股常用研究数据、宏观时序与期货主力连续指标码，
场外/LOF/货基基金（仅场内 ETF 九视图）、期权、债券（可转债除外）未覆盖）。

## 1. 环境前置

```bash
python3 -c "import wmshare; print(wmshare.__version__)"   # 探测
# 缺失则安装（国内推荐清华等主流镜像，随 PyPI 自动同步；镜像滞后时指官方源）：
pip install -i https://pypi.tuna.tsinghua.edu.cn/simple wmshare
```

零配置取数：`cli = wmshare.Client.from_env()`——无凭据自动免注册免费试用（真实数据、按来源网络限流、需网络；`WMSHARE_DISABLE_ANON=1` 可关闭）。

MCP 安装与凭证写入：

```bash
pip install "wmshare[mcp]"
wmshare-mcp setup --client-id ... --client-secret-stdin --market cn
wmshare-mcp doctor
```

远程托管 MCP（免安装）：`https://api.winmale.com/v1/mcp`。匿名直连走公共池（与匿名 SDK / SkillHub
同一套规则：共享额度、按来源 IP 限流，重负载可能被拒）；也可加请求头 `Authorization: Bearer <MCP Token>`
用自有应用额度（登录 open.winmale.com/mcp 生成，一次性展示、默认 90 天；轮换 API Key 或删除应用即失效）。

凭证可选（无凭据时自动免注册免费试用）：要独立、稳定的额度在开放平台获取 client_id/api-key，
配置其一（构造参数 / WMSHARE_CLIENT_ID+WMSHARE_CLIENT_SECRET 环境变量 /
~/.wmshare/credentials.env 凭证文件）：


1. 打开 open.winmale.com，登录后在「我的 → 开放平台 → 我的应用」获取凭证；
2. 右上角「我的」→「开放平台」→ 左侧「我的应用」→「查看应用信息」，
   **两个值都要复制**（缺一不可）：AppId（Client ID）与 API Key（Client Secret）；
3. 配置其一：`export WMSHARE_CLIENT_ID=... WMSHARE_CLIENT_SECRET=...`，
   或凭证文件 `~/.wmshare/credentials.env`（内容两行：`WMSHARE_CLIENT_ID=你的client_id` 与 `WMSHARE_CLIENT_SECRET=你的api-key`）。

## 2. 单位铁律（读数前必读）

返回值统一**基础单位**，不要自己再换算：

| 维度 | 单位 | 示例 |
|---|---|---|
| 比率 / 涨跌幅 / 分位 | 小数 | 0.0396 = 3.96%；0.01 = 1%；0.42 = 42% 分位 |
| 金额 / 价格 / 市值 | 元（报表原币） | — |
| 股数 / 成交量 | 股 | — |

例外要在读数时留意：`cli.screener` 宽度接口（全景/分桶）的 `up_pct`/`down_pct`/
`pct_of_total` 与 `median_pct` 均为**小数**（2.0 统一；1.x pct_of_total 曾是百分数）
涨跌幅仍是小数——字段级口径以各方法 docstring 为准。

每次返回前 SDK 做量级守护与关系不变量校验，违例抛 `DataError`（含字段/实际值/
期望范围）——**这是数据在报警，不要 try/except 吞掉**。逃生口：`_raw=True`
（上游原始行）、`_units="native"`（保留上游原单位）、`Client(validate=False)`
（关校验留换算）。

## 3. 目录先行（防臆造，AI 最重要的纪律）

**指标码、函数名、参数必须先查内置接口目录，禁止编造 `$XXX` 码或猜函数名**。
目录随 SDK 提供、本地查询不耗额度：

```python
import wmshare

cat = wmshare.load()                                    # 数据目录对象
hits = cat.search("股息")                                # 函数 + 门面 + 指标码混合检索（中文口语可查）
cat.function("bonus.snapshot_yield_ttm")["params"]       # 任意函数的参数/返回/示例合同
cat.metric("$PE_TTM_LAST")                               # 指标条目（精选码带单位与守护声明）
cat.metrics_in_group("dividend")                         # 指标组内全部精选指标
cat.symbols_search("锦波生物")                            # 代码/名称/拼音搜标的
# → [{'code': '832982', ..., 'canonical': '920982'}]   命中换码标的时带现行码
```

**检索拆词纪律**：`cat.search` 对无空格的中文整句做 bigram 兜底召回（2026-12-25 起），
但**先拆关键词再搜更准**——「北向资金净买入」拆成 `cat.search("北向")` 一发即中；
整句搜不到/结果不对时，用 `cat.search_suggest(整句)` 取换词建议。friendly 门面名
（`kline.bars`、组合面 `statements.income` 等）也进了检索与 `cat.function`：门面名
能解析到权威底层合同；真组合面会得到「请用 `cli.<域>.<方法>(...)` 属性访问」处方。
**门面名直调三边界（2026-12-26 闭环实测）**：①形参按目录合同（`cli.call("kline.bars", sym=, limit=)`，门面形参 symbol/n 不同名）；②返回底层行数组、服务端原序（通常新→旧）——升序/信封整形只在门面属性层；③形参写错时报错附正确写法提示。

**北交所换码：取数用 `canonical`**。北交所 2025-10 起 `43/83/87xxx` 迁到 `92xxxx`
（247 对，映射非尾 4 规则）。随包代码表是冻结快照兜底、有意保留旧码行。实测口径
（2026-12-25）：**日 K 历史深度两码都只到 2023-12 起**（挂牌至 2023-11 的日 K 暂无
数据）；新码 `92xxxx` 是权威取数码；旧码读 2024+ 行会触发量纲守卫抛 `DataError`
（上游冻结档脏行，勿绕过）——网关只归一求值锚点，不归一脚本里的代码字面量。
检索结果带 `canonical` 时优先用它。

检索返回的函数一律可用两种方式调用：`cli.call("<域>.<函数名>", ...)`（按目录参数名
传参；门面名如 `"kline.bars"` 会自动解析到权威底层）或友好层方法（见下节决策树）。

## 4. 意图 → 接口决策树

| 用户意图 | 一行调用 |
|---|---|
| 某股最近 N 根日 K | `cli.kline.bars("600519", n=30)`（`adj="qfq"/"hfq"` 复权） |
| 周 K / 月 K | `cli.kline.bars("600519", n=20, freq="W")`（`freq="M"` 月 K；服务端预派生） |
| 某股日期区间 K 线 | `cli.kline.bars("600519", begin="2026-01-01", end="2026-06-30")`——**高成本**：区间按扫描窗计费、每片 ≤max_limit 行（2026-12-25 实测单片 500 行 ≈5.6 万 EC）；只要最近几十根用 `n=`（百 EC 级），动手前 `cli.cost_estimate` 估 |
| **全市场 / 上百只取数（避免 429）** | `codes = [r["symbol"] for r in cli.stocks.list().to_dict(orient="records")]` 再 `cli.batch_all("kline.snapshot", codes)`——原生批量路由 **1 次**；其余接口按 500/批（A 股 5,375 家 11 次）；`stocks.list()` 返回 DataFrame，**不能按 dict 直接迭代**（迭代出的是列名）；**绝不要写 `for code in codes: cli.kline.bars(code)`（5,375 次请求必撞限流）** |
| 最新价 / 盘中快照 | `cli.kline.last("600519")`；盘中实时用 `cli.kline.live("600519")` 或 `cli.kline.batch_live(["600519"])`；`cli.kline.snapshot(...)` 是行情摘要（收盘/涨跌幅），不是盘中 tip |
| 当日 1 分钟分时 | `cli.kline.min1("600519")`（有损合成采样，非逐笔） |
| 历史分钟分时（seal 档，三市场） | `cli.kline.min_bars("600519", day="2026-12-01")`（单票单日；2026-12-08 起 seal 档带采样 OHLC，最近 5 日可回补 OHLC；量额累计；`day` 缺省=最新已 seal 交易日；hk 5 位补零 / us ticker 同入口；滚动保留近期交易日） |
| 今日涨停了吗 / 全市场涨停梯队 | 单票 `cli.screener.screen_limit_up("600519")`；**全市场涨停梯队 `cli.board.limit_pool()`**（一发全市场，勿逐票循环 screen_limit_up） |
| **全市场按指标条件选股（股息/ROE/PE 任意组合）** | `cli.screener.query("$BONUS_RATE_3Y_AVG_LAST > 0.03 && $ROE_TTM_LAST > 0.15 && !$IS_ST", order="$BONUS_RATE_3Y_AVG_LAST")`——服务端索引一次查完，返回 `{"count": 全市场命中数, "rows": 前 N 行}`；**不要先批量取数再本地过滤**（`count` 才是真命中数，`len(rows)` 不是）。未带 `_LAST` 的指标码默认自动归一到已物化 `*_LAST` 快照码（如 `$ROE_5Y_MIN` → `$ROE_5Y_MIN_LAST`）；需要原始码时传 `normalize_last=False` |
| 给一只票跑买卖点回测 | `cli.backtest.run("600519", fast=5, slow=20)`（均线金叉/死叉）或 `cli.backtest.run("600519", rule="pe", buy=20, sell=40)`（估值阈值；估值序列 ≤3 年）——返回 `trades`（每笔买/卖，卖出带 pnl/ret/hold_days）+ `summary` + `equity`；取全历史需 `Client(max_limit=None)`；**`cli.backtest.run` 会取数、EC 按请求行数**，纯内核 `wmshare.backtest.run_backtest(bars, signals)` 不联网 |
| 全市场今天涨跌如何 | `cli.screener.index_breadth_summary()` |
| 涨幅榜 / 跌幅榜 | `cli.screener.index_top_movers(limit=20)`（`desc=False` 跌幅） |
| 站上 20 日线了吗 / 放量了吗 | 单票 `cli.screener.screen_above_ma20(sym)` / `screen_volume_spike(sym)`（布尔门面勿传列表——恒 True，SDK 已拦）；一批票用 `cli.call_batch("kline.screen_above_ma20", syms)` |
| 资金流 | `cli.moneyflow.bars(sym, n=20)`（最新一行取 `n=1` 的末行） |
| 利润表 / 资产负债表 / 现金流 | `cli.statements.income(sym, years=5)` / `balance` / `cashflow`；年报+季报一起要就 `period="both"`（一次窗口返回 `{"annual","quarter"}`，比调两次省约 1/4） |
| 最新一根 K 线 / 日更 | `cli.kline.last(sym)` / `cli.kline.snapshot(codes)`（列表 ≥3 票自动路由批量原生，≈60~90 EC/票）；**勿逐日重拉大窗口**——补几根历史用 `cli.kline.bars(sym, n=30)`；确需日期区间才用 `begin=/end=`（按扫描窗计费、每片 ≤max_limit 行，窄区间 n= 更省） |
| 估值指标当前值 | 单票 `cli.indicator.get(sym, "$PE_TTM_LAST")`（码先查目录）；**多票截面 `cli.screener.query(where=..., fields=[...])` 一次查完**（勿逐票循环 indicator.metrics）或 `cli.valuation.daily_basic_multi(syms)` |
| 估值历史分位 | `cli.valuation.hist_stats(sym, metric="pe", window="3y")` |
| TTM 股息率 / 分红历史 | `cli.dividend.yield_ttm(sym)` / `cli.dividend.history(sym)` |
| 分红质量筛选 | `cli.dividend.screen_quality(sym)`（默认精品窗口：股息率>3% 且派息率 30%–70%；窗口不合适就显式传 min_yield/payout_min/payout_max） |
| 哪些股票适合收息 / 高股息排行 / 帮我筛一批能拿息的 | `cli.dividend.rating(top_n=20, grade="strong")`（全市场一次取数：四维评分+档位+资格门，industry/min_yield 过滤；COLD_CACHE=榜单 cron 未就绪，如实告知勿重算） |
| 这票股息可持续吗 / 一批票的分红体检（评分解释+榜内位置） | `cli.dividend.diagnose(["600900", "600519"])`——**原生批量一次调用，勿逐票循环**；include_history=True 才带分红史/方案（批量不要开） |
| 最近/下个月谁分红 / 除息日历 | `cli.dividend.calendar("2026-11-01", "2026-11-30", codes=[...])`（窗口内任一日期命中即返回） |
| 这票拿 N 年总收益多少 / 股息贡献 vs 价格贡献 | `cli.dividend.decomp(["600900"], years=10)`（≤10 票批量；差值口径 hfq−nr；**首次查某票有冷物化尖刺 ~20 万 EC，复查即热**） |
| 公告 / 有无回购 | `cli.notice.list(sym, window="3m")` / `cli.notice.has_buyback(sym, "6m")` |
| 美股 SEC 申报清单 / 13F | `cli.intl.query_filings("AAPL")` / `cli.intl.holdings13f_holders("AAPL")`（清单+原文 url；不是正文/XBRL；自 2016-12-20 起累积） |
| 业绩预告 | `cli.forecast.yjyg_latest(sym)`（仅 A 股；预告/快报 ≠ 管理层指引） |
| 盈利预测 | A 股 `cli.estimates.query_forecast(sym)`（无目标价字段）；港股 `cli.intl.query_profit_forecast(sym)`（分券商含目标价走 `query_profit_forecast_detail`）；美股无卖方预测源 |
| 高管名册（三地） | `cli.equity.query_executives(sym)`（cn/hk/us；增减持 `query_exec_change*` 仅 A 股） |
| 公司档案 | `cli.info.profile(sym)` |
| 可转债双低榜 / 强赎下修观测 | `cli.cbond.daily()`（全市场面板一次取数 → 三层口径 + 三道闸 + 状态机 + 事件日历，返回带 `sources` 的事实包）；只要原始面板用 `cli.cbond.board()` |
| 可转债图文成稿 / 出图 | `cli.cbond.article(payload, date="20261107")` / `cli.cbond.figures(payload, "/tmp/cb", date="20261107")`（后者需 `pip install "wmshare[figures]"`） |
| 宏观时序 / 最新单值 | `cli.macro.query("$CPI", 6)`（价格指数=点）/ `cli.macro.asof("$GDP")`（元） |
| 人民币汇率 / 外汇与黄金储备 | `cli.fx.rate("USD")`（每 1 单位外币，USD≈7.1）/ `cli.macro.reserves_asof("forex")`（美元数值 ≈3.4e12，除 1e12 得万亿美元） |
| 美国宏观（GDP/失业率/利率…） | `cli.us_macro.search("通胀")` → `cli.us_macro.series_meta(id)` 读 units → `cli.us_macro.points(id)`；**单位随序列而变**（百分数/十亿美元/千人），不换算直接读 |
| 期货主力连续 | `cli.indicator.get("600519", "$FUT_CLOSE", fut_symbol="cn.RB.SHF")`（symbol 传任意 A 股码；外盘 global.CL） |
| 全市场代码池（A/港/美全表） | `cli.stocks.list()`（行含 symbol/name/exchange/industry/listed；港/美换 `Client(market=...)`） |
| 行业目录 / 行业成分 | `cli.stocks.industries(1)`（申万/恒生；美股目录树暂缺）/ `cli.stocks.industry_members("银行")`（中文名或代码 S48） |
| 北向资金（沪深港通）今日净买入 | `cli.moneyflow.hsgt(limit=5)`——**2024-08-19 起交易所停披露每日净买入**，此后 `north_money` 是成交总额口径（非净买入，如实告知）；当日行晚间才可取，问「今天」先核 `date` |
| 公司股权质押比例 / 质押 TopN | `cli.equity.query_pledge_summary(sym)`（时序，比例=小数）；行业/市场面 `query_pledge_industry` / `query_pledge_market`；**无全市场质押排行接口**——TopN 只能逐票扫全市场（2026-12-25 实测 12 批 ×500 票共 1,543,600 EC，对话场景勿做，如实告知成本） |
| 最近龙虎榜（上榜股票/席位） | `cli.toplist.by_date(trade_date="2026-12-24")` / `cli.toplist.by_symbol(sym)`（单票上榜史） |
| 单票主要财务比率（毛利率/ROE/净利率） | `cli.statements.indicators(sym)`（主要指标宽表多期）；找科目行键用 `cli.statements.fields(keyword="毛利率")` |
| 股东户数变化 | `cli.equity.query_holdernum_history(sym)`（历史序列）/ `cli.equity.query_holdernum(sym)`（最新） |
| 港股沽空 / 美股空头 | `cli.intl.query_sellshort(sym)`（港/美沽空同入口，市场随客户端） |
| ETF 折溢价 | `cli.etf.premium("510300")`（折溢价率=小数，随行情日+净值日给出；九视图之一） |
| 机构调研记录 | `cli.survey.stat_events(sym)`（活动级聚合）/ `cli.survey.detail_events(sym)`（明细目录；纪要全文走 `detail`） |
| 指数成分股 | `cli.index.members(key="000300.SH")`（`index.keys()` 查可用指数键） |
| 少量标的单批（≤500） | `cli.call_batch("kline.snapshot", ["600519", "000001"])` 或任意单标的接口传 list：`cli.kline.last(["600519", "000001"])`；`to_df()` 出每标的一行长表 |

完整 285 个核心接口 + 24 个组合接口（可转债 4 + 回测 1 + 报表 10〔三加一 + 附注明细/覆盖角标/科目目录 + 会计政策卡 + 经营域目录/二维表卡〕 + ETF 9 + 收息诊断 1 + 复权因子 1 + 指数周月线 1 + 大宗交易 2 + 股东增减持 2 + 涨跌停榜 2 + 期权 3）与全部底层函数：仓库用户看 docs/GUIDE.md（上手）与
docs/API.md（参考）；pip 用户用 `cat.search(...)` / `cat.function(...)` 查（同一份合同）。
全量指标码（3056 个）按数据类型分章的导航、命名语法与死码清单见 docs/INDICATORS.md（生成物）。

## 5. 工作流示例（返回长这样，从这些字段读）

> 场景深流程按需读（渐进披露）：收息闭环全流程（发现→研判→跟踪→验证 + 口径红线 +
> 成本速查）见 `scenes/income.md`——只有用户问题命中该场景才加载，平时不占上下文。

```python
import wmshare

cli = wmshare.Client.from_env()

# 日 K：date 升序（旧→新，2.0 标准）；percent 为小数（0.005215 = 0.52%）、volume 为股
bars = cli.kline.bars("600519", n=5)
print(bars[0])
# {'date': '2026-10-20', 'close': 1331.88, 'volume': 3413500.0,
#  'amount': 4525398959.0, 'percent': 0.005215, 'open': ..., 'high': ..., 'low': ...}

# 全市场涨跌全景：服务端预计算索引直出；*_pct 与 median_pct 均为小数（2.0）
s = cli.screener.index_breadth_summary()
print(s)
# {'total': 5685, 'up': 4567, 'down': 934, 'flat': 184,
#  'up_pct': 0.803, 'down_pct': 0.164, 'flat_pct': 0.032, 'median_pct': 0.015363}

# TTM 股息率：小数，0.0396 = 3.96%
print(cli.dividend.yield_ttm("600519"))        # 0.0396

# 估值温度计：PE(TTM) 近 10 年分位，0.42 = 42% 分位
print(cli.indicator.get("600519", "$PCT_PE_TTM_10Y_LAST"))   # 0.42

# 窗口分红统计：dps 元/股、total 元、count 次（按除权日计）
print(cli.dividend.window_stats("600519", "3y"))   # {'dps': ..., 'total': ..., 'count': 6}
```

## 6. 坑位清单

- **率与涨跌幅都是小数**（0.04 = 4%）；业绩预告的同比才是百分数口径换算后的小数。
  无例外（宽度接口 `*_pct` 1.x 曾为百分数，2.0 起统一小数）。
- **window 白名单**：`"7d"/"1m"/"3m"/"6m"/"1y"/"3y"/"5y"` 或天数整数；未知 token
  显式报错（不会静默按 30 天处理）。
- **日期区间上限 5 年**（`begin/end` 含端点）；数据覆盖不足抛 `LimitError`，
  不会静默截断。
- **单次拉取上限**：`Client(max_limit=500)` 可调；超限显式报错（批量标的数同限，
  报错附分批写法与 `batch_all()` 提示）。
- **限流按请求次数计**（免费版 / 基础版 / 专业版档位不同，实时配额与限速以 https://open.winmale.com/benefits 为准），所以：
  ①大批量一律走 `batch_all`/`batch_iter`（N 家 = ⌈N/500⌉ 次请求），不要自己逐票循环；
  动手前先 `cli.cost_estimate(name, **params)` 估 EC（批量省请求次数不省 EC）；
  ②**容错用 `batch_all(on_batch_error="skip")`（批级），绝不能用 `call_batch(on_error="skip")`**
  ——后者逐票发请求，11 批会放大成 5,375 次，正好制造 429；两个参数名不同是刻意的
  （`on_batch_error` 跳过整批，`on_error` 逐票请求）；批量入口也无 `_df`，长表用 `to_df()`；
  ③遇 429 会停止并给 `codes[done:]` 续跑位置，按提示稍后续跑，不要无脑重试；
  ④单批撞 `CALC_LIMIT_EXCEEDED`（算力超限）时减小 `batch_size`。
- **全市场选股别用 topN 抽样**：按某个指标排序取前 N 再逐票判另一口径，会系统性漏样本
  （实测「3Y 股息均值 > 3% 且 ROE > 15%」真命中 108 只，按 TTM 股息取前 60 只捞到 8 只）。
  全市场条件选股用 `cli.screener.query(...)`，`count` 才是全市场命中数。
- **批量不能跨市场**：一个批次只能是同一市场（`Client(market="cn")` 只传 A 股）——实测
  网关不拒但数据是错的（cn 上下文里查该港股标的的 close/percent 与 hk 客户端不符，涨跌方向都相反）。
  SDK 已主动拦截报 `UsageError`；跨市场请分别建 Client：A 股 12 批 + 港股 6 批 + 美股 11 批。
- **stocks 域新鲜度**：cn/hk 全市场列表随上游每日刷；us universe 为手动刷新
  （新上市/退市有滞后）。美股行业目录为 yahoo 三级分类（167 节点、L1 共 11 个，
  `standard="yahoo"`），`industries()` 与 `industry_members()` 均可用，行业键可传
  裸码 `Y01` 或 `industry.Y01`。
- **indicator.metrics 批内任一码失效会整批 500**：目录里存在个别上游未注册依赖的码
  （如 `$AMOUNT_LIVE` 这类原始 LIVE 码，单码也 500），混进 `cli.indicator.metrics`
  批量会中止整批；错误消息会点名未定义变量——把该码剔除后重试即可，其余码是好码。
  单码取值 `cli.indicator.get` 不受影响。
- **盘中语义**：休市时 `live`/`min1` 返回最近收盘快照 / 上一交易日；事件筛选
  （涨停等）以「当日有成交」为前置，停牌恒 `False`。
- **403「策略拒绝」（POLICY_DENIED）≠ 额度不足**：是 AppID 的接口权限范围限制
  （换 AppID 不解决、勿反复重试），按错误消息到开放平台检查应用权限，或改用
  无此限制的其他接口。
- **screen_quality 判 False 先看窗口语义**：默认 = 股息率>3% 且派息率 ∈[30%,70%]
  （「精品」定义——茅台 ~80% 派息率出界属设计而非误判）；窗口不合适就显式传阈值。
  分红 `history` 明细里最新记录的 net_profit/payout_ratio 列可能回填滞后为 0，
  只影响展示、不影响筛选与窗口统计（筛选走 TTM 股利支付率）。判读用
  `cli.dividend.yield_ttm(sym)` 与 `cli.indicator.get(sym, "$BONUS_TTM_RATE_LAST")`。
- **近名股息码词序反转、分母全异，严禁互换**（12-26 实踩差点用错）：
  `$BONUS_RATE_TTM_LAST`=**股息率**（分红/市值，量级 0.03~0.05），
  `$BONUS_TTM_RATE_LAST`=**股利支付率**（分红/归母净利，量级 0.5~0.9）。
  词序差异是刻意设计（ID 族 `$ID_BONUS_RATE_TTM_LAST`/`$ID_BONUS_TTM_RATE`
  同规则成对）；screener 表达式混用即错（股息率门 >0.03，支付率门 >1 才是
  超百%）。免踩坑入口：`cli.dividend.yield_ttm(sym)` / `cli.dividend.payout_ttm(sym)`。
  两码 cn 尾缀「(%)」是历史遗留——值都是小数（0.04=4%，全库合同）。
  另：指标返回 None（如预付账款的 `$ID_ADP`）是**该标的缺列=数据缺失非缺码**，
  换有数据的标的可取到。
- **宽度/选股接口的 `idx` 不要传臆造键**：不传 = 服务端自动解析当前市场最新查询索引。
  `idx` 是引擎内部索引快照的 cache_key（形如 `idx_1_5ce52254dd998cc4`，服务端按需生成），
  **不是**指数代码、也不是市场名——`aStock` / `cnall` / `index.cnall` / `index.hs300`
  全都不存在（服务端报 `not in this process runtime map`）。换市场用 `Client(market="hk")`。
  SDK 已在本地拦下非 cache_key 形态的 `idx`（`UsageError`，零 EC 零重试）。
- **空结果 ≠ 市场为空**：先核对 symbol 与窗口再下结论。
- 门面默认 DataFrame（pandas 为硬依赖）；`_df` 参数已移除，`_raw=True` 取原始行。
- ETF 用 6 位码直接查（如 `510300`）；`cli.kline.is_etf(sym)` 可判断。

## 7. 错误处理速查（都是 `WmshareError` 子类）

| 异常 | 含义 | 怎么做 |
|---|---|---|
| `AuthError`（401/OAuth） | 凭证无效或过期 | 按第 1 节申请自己的 AppID 并配置环境变量 |
| `AuthError`（403 策略拒绝） | AppID 无此接口权限范围 | 与额度无关，勿重试：按错误消息到 open.winmale.com 开放平台查应用权限，或改用无此限制的接口 |
| `LimitError` | 429 限流 / 超上限 | 稍等重试；批量/连跑可申请自己的 AppID 提额；区间类缩小 begin/end |
| `UsageError` | 参数不合法 | 按消息修正；参数合同查 `cat.function(name)["params"]` |
| `DataError` | 单位/守护校验违例 | 数据在报警：换指标或核实口径，勿静默吞掉 |
| `CatalogError` | 目录查无此函数/指标 | `cat.search(...)` 找正确名字，禁止臆造 |
| `TransportError` / `ServerError` | 网络 / 服务端 | 可重试；持续失败再排查凭证与网络 |

## 8. 装入 AI agent

skill 随包分发，复制到 agent 的 skill 目录即可被自动发现：

```bash
cp -r "$(python3 -c 'import wmshare; print(wmshare.skill_dir())')" ~/.agents/skills/wmshare
# 项目级：放进仓库的 .zcode/skills/ 或 .claude/skills/（各工具发现路径不同）
```

许可：BSD-3-Clause——代码可自由使用（含商业）；云端数据服务需开放平台账号与配额。
