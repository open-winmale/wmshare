# wmshare 使用指南

本指南是 **how-to + 解释层**：会做什么 → 怎么做好。其他层各有其位——
教程看 [README](../README.md) 与 [examples/](../examples/README.md)（可运行课程），
接口参考看 [API.md](API.md)（按资产类别分章的 285 个核心接口，生成物），
AI 用法看 [AI.md](AI.md)。

> 代码块里的输出注释都是**真实运行结果**（2026-10-29，cn 市场，免费档凭证），
> 数值会随行情变化，口径与量级不会。README、SKILL 与各文档示例里的值取自
> 更早日期的实测，同一指标不同日数值不同（如 TTM 股息率 0.0396→0.0379），
> 属正常漂移。

## 1. 安装与凭证

```bash
pip install wmshare                  # 基础安装
python3 -c "import wmshare; print(wmshare.__version__)"   # 验证安装
```

不配凭证先试：`cli = wmshare.Client.from_env()`——无凭据自动免注册**免费试用**
（真实数据，按来源网络限流，需网络；`WMSHARE_DISABLE_ANON=1` 可关闭）。examples/ 的
示例统一 `main(cli=None)`，无凭证即可跑。要长期额度/更高限频按下节配置凭证（可选）。

凭证在开放平台（`https://open.winmale.com`）控制台的
「我的 → 开放平台 → 我的应用」页获取，
`AppId（Client ID）` 与 `API Key（Client Secret）` **两个值缺一不可**。配置任选其一：

```bash
# 方式一：环境变量
export WMSHARE_CLIENT_ID=<AppId> WMSHARE_CLIENT_SECRET=<API Key>
# 方式二：凭证文件 ~/.wmshare/credentials.env（KEY=VALUE 每行一条）
# 方式三：构造参数 cli = wmshare.Client(client_id="...", client_secret="...")
```

遇到 401/403/429 不要猜：**错误消息自带完整修复步骤**（申请步骤、配置方法、
续跑位置），直接照做或整段贴给 AI（见 [AI.md](AI.md)）。

## 2. 核心概念

### 2.1 双层 API：门面 + 目录

- **门面层** `cli.<命名空间>.<方法>()`：43 个命名空间、285 个核心接口，方法名动宾化可猜
  （`kline.bars`、`dividend.yield_ttm`、`screener.screen_limit_up`）。
- **目录层** `cli.call("<域>.<函数名>", ...)`：493 个底层函数按目录合同直调，
  参数名以 `cat.function(name)["params"]` 为准。**取数优先走门面**——门面带默认值、
  上限预检与成本估算；`cli.call` 直调会绕过这些保护，参数（尤其 `limit`）自行负责。
  门面未包装的函数经属性直达
  （如 `cli.dividend.index_where_high_yield_5()`）；目录之外的名字显式报错——
  门面不遮蔽目录公开函数（internal 辅助除外），292 个都能直达。

两层的名字对不上是常态：目录按上游域组织，门面按使用视角命名（如目录 `bonus` 对应
门面 `dividend`），17 个域挂 20 个门面。不必背映射——`cat.search("分红")` 一查即得；
`cli.call` 的域与函数名以 `cat.functions_by_domain()` 为准。

### 2.2 目录先行（防臆造）

指标码、函数名、参数**先查内置接口目录**（本地查询、不消耗额度），禁止编造：

```python
import wmshare

cat = wmshare.load()
cat.search("股息")                    # 中英文关键字混搜函数 + 指标码
cat.function("bonus.snapshot_yield_ttm")["params"]   # 任意函数的参数/返回/示例合同
cat.metric("$PE_TTM_LAST")            # 指标条目（精选码带单位与守护声明）
cat.metrics_in_group("dividend")      # 指标组内全部精选码
cat.symbols_search("茅台")            # 代码/名称/全拼/拼音首字母搜标的
                                     # 命中已换码标的时行内多一个 canonical（见下）
cat.functions_by_domain()             # 按域列全部函数名（cli.call 的域名以此为准）
```

**换码提示（北交所 `canonical`）**：北交所 2025-10 起把 `43/83/87xxx` 统一迁到
`92xxxx`（247 对，映射**不是尾 4 规则**，如 `831167→920267`）。随包代码表是与生产
同源的冻结快照兜底、**有意保留旧码行**，所以离线检索到的是旧码。命中这类标的时
`symbols_search` / `symbol()` 的结果多一个 `canonical`（现行新码）：

```python
import wmshare
cat = wmshare.load()
cat.symbols_search("锦波生物")   # [{'code': '832982', ..., 'canonical': '920982'}]
```

**取数请优先用 `canonical`**：用旧码调数据参数（如 `cli.kline.bars("832982")`）会读到
换码前的冻结档且**不报错**——网关只归一求值锚点，不归一脚本里的代码字面量。

### 2.3 单位铁律与数据守护（单位与数据守护详情）

| 维度 | 单位 | 示例 |
|---|---|---|
| 比率 / 涨跌幅 / 分位 | **小数** | 0.0396 = 3.96%；0.42 = 42% 分位 |
| 金额 / 价格 / 市值 | 元（报表原币） | — |
| 股数 / 成交量 | 股 | — |

无例外：宽度接口 `up_pct`/`down_pct`/`pct_of_total` 1.x 曾为百分数，2.0 起**统一小数**
（0.803 = 80.3%），同返回的 `median_pct` 与涨跌幅同样是小数。

**单位与数据守护**的做法：返回前 SDK 按目录声明做单位换算与关键不变量校验（如成交量×价
与成交额一致），违例抛 `DataError`——**数据在报警，不要吞掉**。精选 82 码另带口径与量级守护；
其余码不做量级判定，口径以返回值/注释为准。每个接口的单位口径写在它的接口页与
`docs/API.md` 对应小节（自动生成，随目录漂移）。

逃生口：`_raw=True`（返回上游原始行，字段名与规范化后不同）、`_units="native"`
（保留上游原单位，如 volume=手、百分数不折算）、`Client(validate=False)`（关校验留换算）。

### 2.4 限流模型：按请求次数计

服务端按**请求次数**限流（免费版 / 基础版 / 专业版档位不同，实时配额与限速以
https://open.winmale.com/benefits 与 https://open.winmale.com/docs?key=rate-limits 为准），与数据量无关——
一次批量请求取 500 家和一次单票请求都算 1 次。所以：**多标的一律走批量**（第 5 章），
`for code in codes: cli.kline.bars(code)` 这种逐票循环是撞 429 的最短路径。

### 2.5 多市场

`Client(market="cn" | "hk" | "us")`，缺省 cn。4.9.0 起**每次调用按优先级解析市场**：
显式参数（`market=`，notice 族等目录参数）> **代码形态推断**（6 位数字=cn、5 位数字=hk；
字母码在 kline/notice 域=us）> 会话默认。港美股代码在 cn 客户端不再误发到错误注册表——
推断外的情形（特殊码长、白名单外域的字母码）服务端仍会拒，错误信息会写明标的归属
注册表与两种修法（换会话市场 / 显式传参）。批次不能跨市场（第 5.4 节）。

美股用**裸代码**（`AAPL`、`BRK_B`）：带交易所后缀的 `AAPL.O`/`BRK.N` 上游会当成宏观序列，
指标脚本里的 `symbol` 变量不绑定（`_LAST` 族 500、分位静默返 0）。SDK 已按随包代码表
自动归一（`AAPL.O`→`AAPL`、`BRK.B`/`BRK-B`→`BRK_B`），归一无命中时才原样上送。

### 2.6 数据在哪找（按数据类型速查）

| 要找什么 | 在哪 | `cat.search` 关键词 |
|---|---|---|
| ETF 日 K / 分钟线 / 判别场内基金 | `cli.kline.bars("510300")`、`cli.kline.min1`/`min_bars`（与股票同一 seal 链路；min1 含采样 OHLC，min_bars 2026-12-08 起 seal 档带采样 OHLC、最近 5 日可回补 OHLC）、`cli.kline.is_etf` | ETF |
| 全市场筛选 / 涨跌宽度 / 盘口异动 | `cli.screener`（`query` 条件选股 + 单票筛选器 + 全景/分桶/涨跌榜）、`cli.board.highlow("hi60"/"lo60")`（新高/新低截面榜，20/60/90/240 日窗口，EOD） | 筛选 |
| 指数成分 / 权重 / **指数与行业估值历史** / 指数层指标码 | `cli.index`（`trend` 取周频 PE/PB 序列与 3/5/10 年分位；全量码见 INDICATORS.md「指数及 ETF」章） | 指数 |
| 盈利预测 / 业绩预告 | `cli.estimates`（`year_mark`：A=实际、E=预测）+ `cli.forecast`（预告/快报/日历）；港股一致预期与分券商明细走 `cli.intl.query_profit_forecast(_detail)`（币种随披露主体，见 `currency`） | 预测 |
| 分红 / 股息率 | `cli.dividend`（`disc.bonus` 域 45 个函数）+ dividend 指标组 | 股息 |
| 行业目录 / 成分股 / 行业均值与行业内分位 / **行业估值历史** | `cli.stocks.industries()`、`cli.stocks.industry_members()`、`cli.index.trend("industry.SXX")`（码族见 INDICATORS.md「行业数据」章）；**行业横截面**（兄弟行业估值快照 / 成员占比·质量·人效·股息）走 `cli.sw` | 行业 |
| **单季序列（季节性）** | `cli.indicator.history(sym, ["TR_SQ", "NP_SQ", "NCFO_SQ", "DPPR_SQ"], freq="quarter")`——单季仅这四个流量码有现成码（`_SQ` 族），比率码不可差分、不要自算 | 单季 |
| 管理层经营评述（年报/半年报正文） | `cli.text.biz_review("600519")`（CN 全文 / HK 回顾+展望，报告期升序） | 评述 |
| 宏观 / 中债收益率 / 期货主力 | `cli.macro`、`cli.indicator.get(sym, "$FUT_CLOSE", fut_symbol="cn.RB.SHF")` | 宏观 |

全量指标码按数据类型的分章导航（每类码数、命名语法与死码清单）见 [INDICATORS.md](INDICATORS.md)；
选码纪律：**目录里有的码不要自己算**（eval 按标的数逐票计费 EC）。

#### 两个会误导的口径：PEG 与 DCF

目录里有 `$PEG_NP` / `$PEG_DPPR`（PEG、扣非 PEG）和 `$DCF2*`（8 码两段式折现），
**都能取到值，但都不是可自由调参的估值工具**——用之前先看这两条：

- **PEG 是前瞻型的**：分母增速腿取自 `$FC_NP_CAGR3`（未来三年一致预期净利润
  CAGR），不是历史已实现增速。所以 `$PEG_NP`/`$PEG_DPPR` **不能用于历史回测**
  （每期都会用到「当期之后」的预期数据，是未来函数）；只适合当下时点的横向比较。
- **DCF 参数是写死的**：`$DCF2` 的两段式模型在服务端固定为「第一段 3 年 / 增长率
  15% / 永续 2.5% / 折现率 10% / 目标用 TTM 归母净利」，**调用方无法传参**。
  所以它只能当「同一套假设下的相对参考值」（同假设比不同公司/不同时点），
  不能当「这家公司值多少钱」的结论。要自定义假设做 DCF，用 `cli.statements`
  与 `cli.estimates` 的现金流/预测数据在本地建模。

对照参考：主流数据 API 都不提供 PEG/DCF 字段——它们把**派生比率**做成一等字段
（速动比率、现金比率、经营现金流/负债、每股 FCFF 等），估值模型留给使用者。
本 SDK 与之一致：比率类看 [INDICATORS.md](INDICATORS.md) 的估值组，
现金流折现自行建模。

### 2.7 我想做 X → 用哪一行（完整表）

按你要完成的事查一行接口，末列是「省掉的计算」。单票快查用第一列；成规模横扫一律走
服务端批量或索引（见第 5 章），不要逐票循环。按资产类别浏览全量接口用
[API.md](API.md) 的「核心接口参考」目录树（13 章 × 章内业务类目，接口级唯一归属）。

| 我想做… | 一行接口 | 省掉的计算 |
|---|---|---|
| 看 TTM 股息率 | `cli.dividend.yield_ttm(sym)` | 拉全部分红史→截 TTM 窗→查市值→相除 |
| 判断估值贵不贵 | `cli.indicator.get(sym, "$PCT_PE_TTM_10Y_LAST")` | 拉十年估值史自己算百分位 |
| 看估值历史均值/中位/分位 | `cli.valuation.hist_stats(sym, "pe", "3y")` | 拉 3 年估值序列→自己算统计量 |
| 看公司在行业里的位置 | `$CUR_IND_ROE_PCT_LAST`（行业内 ROE 分位，1=行业最高） | 拉全行业成分→逐票取 ROE→排序 |
| 筛高股息且派息可持续 | `cli.dividend.screen_quality(sym)` | 自写股息/派息率质量模型 |
| 全市场按任意指标组合选股 | `cli.screener.query("$BONUS_RATE_3Y_AVG_LAST > 0.03 && $ROE_TTM_LAST > 0.15")` | 先批量拉全市场→本地过滤（还容易漏样本） |
| 按票清单圈定范围 | `cli.screener.query('IN($SYMBOL, ["600519"]) && $ROE_TTM_LAST > 0.15')`（成员用 `IN($码,[清单])`，非 `in` 中缀） | 免逐票 eval |
| 港股/美股选股 | `Client(market="hk").screener.query("$ROE_TTM_LAST > 0.15")`（换市场用 `market=` 不是 `idx=`；美股缺 NPTS 家族改用 NP 家族，跨市场命中数不可比） | 逐票批量再本地筛 |
| 收息排行与单票诊断 | `cli.dividend.rating(top_n=20)` / `cli.dividend.diagnose(["600900"])` | 拉全市场分红史→自建评分模型→排序 |
| ETF 一页看清（净值/溢价/份额/持仓） | `cli.etf.card(sym)` | 行情+基金档案+持仓九路数据自己拼 |
| 回测这只票的均线买卖点 | `cli.backtest.run("600519", fast=5, slow=20)` | 拉 K 线→自己写撮合/费用→算净值回撤 |
| 回测 PE/PB 估值买卖点 | `cli.backtest.run("600519", rule="pe", buy=20, sell=40)` | 拉估值序列→自己判买卖→算净值（估值序列平台最多 3 年） |
| 站上 20 日线了吗 | `cli.screener.screen_above_ma20(sym)` | 拉 K 线→算均线→比较 |
| 全市场今天涨跌如何 | `cli.screener.index_breadth_summary()` | 全市场扫描→聚合统计 |
| 换个市场/指数范围看涨跌 | `Client(market="hk")` 后同样调 `index_breadth_summary()`；**不要给 `idx` 传市场名或指数码** | 手写 `idx="aStock"` / `idx="index.hs300"`（会 500，见 §9.2） |
| 看最新十大股东 | `cli.equity.query_holder10(sym)` | 翻定期报告→抄股东名单 |
| 质押比例高不高 | `cli.equity.query_pledge_summary(sym)` | 翻质押公告→逐笔累加 |
| 下半年解禁压力大吗 | `cli.equity.query_release(sym)` | 翻解禁公告→手工排期 |
| 两融余额什么水平 | `cli.margin.query(sym)` | 翻交易所两融披露→对日期 |
| 券商怎么看这只票 | `cli.estimates.query_forecast(sym)` | 汇总各家研报预测→自己算均值 |
| 沪深300 都有谁 | `cli.index.members("index.hs300", "mv", 10)` | 找成分表→自己拉行情 |
| 这票正股有哪些转债 | `cli.cbond.of_stock(sym)` | 翻转债名录→逐只对正股 |
| 港股筹码在谁手里 | `cli.intl.query_ccass(sym)` | 上披露易→逐日查 CCASS |
| 今日涨幅榜前十 | `cli.screener.index_top_movers(limit=10)` | 全市场扫描→排序→取头部 |
| 哪些票创 60 日新高/新低 | `cli.board.highlow("hi60")`（新低换 `"lo60"`；一年量级 `hi240`/`lo240`，20/90 日同理） | 全市场拉 N 日窗口→逐票算高低区间位置→自建榜单→排序 |
| 近半年有无回购/减持 | `cli.notice.has_buyback(sym, "6m")` | 拉公告列表→分类匹配→截窗 |
| 拿全市场代码池 | `cli.stocks.list()` | 逐页拼列表→核对代码格式 |
| 银行股都有谁 | `cli.stocks.industry_members("银行")` | 查行业分类→逐票打标签 |
| 取 CPI/GDP 宏观时序 | `cli.macro.query("$CPI", 6)` | 找数据源→对齐期间→自己建时序 |
| 看期货主力连续行情 | `cli.indicator.get(sym, "$FUT_CLOSE", fut_symbol="cn.RB.SHF")` | 找期货源→清洗对齐 |
| 一批固定代码批量取任意接口 | `cli.batch_all(name, codes)`（目录函数 500/批；多目录函数有原生批量路由只 1 次） | 逐票 for 循环（必撞 429 且无容错续跑） |
| 多票估值序列 / 横截面 | `cli.valuation.daily_basic_multi(syms, begin=, end=)` | 逐票 daily_basic 把调度开销乘 N |
| 全市场资金流快照 | `cli.moneyflow.board()` | 全市场逐票 moneyflow 扫描 |
| 今日涨停 / 跌停 / 连板池 | `cli.board.limit_pool()` | 全市场逐票 screen_limit_up 循环 |
| 全市场公告流 / 每日公告日历 | `cli.notice.recent(...)` / `cli.notice.on_date(...)` | 逐票 notice.list 循环 |
| 可转债全市场面板 | `cli.cbond.daily()` | 逐债查询→自己拼面板 |
| 哪些票站上均线 / 放量 | `cli.call_batch("kline.screen_above_ma20", syms)` | 逐票布尔判定（布尔门面传列表恒 True，SDK 已拦） |
| 北向资金（沪深港通）成交 | `cli.moneyflow.hsgt(limit=5)`（**2024-08-19 起停披露净买入**，`north_money`=成交总额口径） | 找交易所披露公告逐条对口径 |
| 公司股权质押比例 | `cli.equity.query_pledge_summary(sym)`（比例=小数；行业/市场面同族） | 爬交易所质押公告自己汇总 |
| 最近龙虎榜 | `cli.toplist.by_date(trade_date="2026-12-24")` | 交易所网站逐日抄榜单 |
| 股东户数变化 | `cli.equity.query_holdernum_history(sym)` | 逐期财报翻股东数 |
| ETF 折溢价 | `cli.etf.premium("510300")` | 行情与净值两张表自己对齐日期相除 |
| 机构调研记录 | `cli.survey.stat_events(sym)` | 互动平台/公告逐条翻 |

三个成规模的场景已单独成篇（含流程、产出物、EC 与口径坑位）：
财报解读、可转债全景、股息全景见 [SOLUTIONS.md](SOLUTIONS.md)。

## 3. 单票菜谱

可运行版本：`examples/01_quickstart.py`、`04_screener.py`、`05_dividend_screener.py`、
`06_indicator_tour.py`、`11_statements_tour.py`；公告订阅见 `10_notice_monitor.py`。

```python
import wmshare

cli = wmshare.Client.from_env()

# 最近 N 根日 K（2.0：date 升序=旧→新；percent 为小数）
cli.kline.bars("600519", n=3)
# [{'date': '2026-10-29', 'close': 1354, 'percent': 0.017471}, ...]

# 日期区间 K 线（单次区间上限 5 年；adj="qfq"/"hfq" 复权）
cli.kline.bars("600519", begin="2026-01-01", end="2026-06-30")

# 周 K / 月 K（服务端预派生：日期=周期末交易日，OHLC 由日线聚合）
cli.kline.bars("600519", n=20, freq="W")            # 周 K；freq="M" 为月 K
cli.kline.bars("AAPL", n=12, freq="M", adj="qfq")   # 月 K + 前复权

# 取数选型（详见 §5.5）：日更=query_last / snapshot（列表 ≥3 票自动批量）；
# 历史回补=bars(begin=, end=) 一次拿全区间。query_at_anchor 是 bars 区间分页
# 的底层切片原语（anchor_date 缺省=今天），别拿它做逐日更新。
cli.kline.last("600519")                              # 最新一根 bar（日更最省）
cli.kline.snapshot(["600519", "000858", "601088"])   # 多票快照（≥3 票自动批量）≈60~90 EC/票

# 盘中：最新快照 / 实时（休市时 live 返回最近收盘快照）
cli.kline.snapshot("600519")            # {'close': ..., 'chg_20d': ...}
cli.kline.min1("600519")                # 当日 1 分钟分时

# 历史分时（seal 档，三市场；CN 2026-11-28 / HK·US 2026-12 起每日累积，滚动保留近期交易日）
cli.kline.min_bars("600519")                # 最新已 seal 交易日（CN 收盘档 241 桶）
cli.kline.min_bars("600519", "2026-12-01")  # 指定交易日
cli.kline.min_bars("00700")                 # 港股 5 位补零（HK ≈331 桶）
cli.kline.min_bars("AAPL")                  # 美股 ticker（US ≈391 桶，跨北京午夜）
# 2026-12-08 起三市场 seal 档随 min1 采样 OHLC 落库（quality=sampled）；更早档只有
# close+累计量额（无 OHLC）。最近 5 个交易日缺 OHLC/缺口时三市场按需回补
# （quality=exact/repaired；CN 先公开 1m 源、HK/US 走公开行情源）。
# volume/amount 为当日累计，分钟增量用相邻行 diff（min1 行内才有 volume_delta/amount_delta）。
# 单票单日 ≈420~912 EC，全市场遍历按票线性。

# 当日 3 秒快照 / 3s K（公开快照源，单票按需，不落库；不是逐笔/Level-2）
cli.kline.trades_today("600519", 100)        # 3 秒成交行（time/last_price/volume/trades/side）
cli.kline.min3s("600519", 500)               # 3 秒 K（time/open/high/low/close/volume/trades）
                                             # limit 是「参与聚合的成交条数」，SDK 默认上限 500；
                                             # 更大需 Client(max_limit=...)（脚本上限 5000）

# CN 长周期分钟兜底（公开源 5/15/30/60m，最多 1023 根；港美不支持）
cli.kline.min_bars_coarse("600519", 15, 200)

# 主力资金净流入（元）
cli.moneyflow.bars("600519", n=1).tail(1)   # net_mf = 821186700（8.2 亿元）

# 三大报表 + 主要指标（三加一，cn/hk/us；行 = {k: 披露科目原文, vals: {期次: 值}}）
cli.statements.income("600519", years=1)          # 利润表，披露原币（元）
cli.statements.indicators("00700", years=2)       # 主要指标（fin_indicator 宽表）
cli.statements.income("600519", period="quarter") # 季报全档，期次键 "2026-Q1"
# 年报+季报双视图一次拉取（4.9.0）：同一批季度文档只付一遍 store 读取钱，约省 1/4
views = cli.statements.income("600519", years=5, period="both")
# views = {"annual": DataFrame（键=纯年份）, "quarter": DataFrame（键="2026-Q1"）}
# 完整可运行版：examples/11_statements_tour.py（含审计意见）

# 指标码取数（码先查目录；分位 0=最低 1=最高）
cli.indicator.get("600519", "$PCT_PE_TTM_10Y_LAST")   # 0.2115（近 10 年 21% 分位）
cli.indicator.get("600519", "$CUR_IND_ROE_PCT_LAST")  # 1.0（ROE 同行业最高）
cli.indicator.metrics("600519", ["$PE_TTM_LAST", "$ROE_TTM_LAST"])  # 批量取多码

# 估值历史统计（窗口上限 3 年；返回信封，统计量在 data 下）
st = cli.valuation.hist_stats("600519", metric="pe", window="3y")["data"]
f"当前={st['current']:.1f} 中位={st['median']:.1f} 位置={st['pct']:.0%}"
# '当前=20.8 中位=20.6 位置=54%'

# 分红：TTM 股息率（小数）/ 历史 / 质量筛选
cli.dividend.yield_ttm("600519")        # 0.0379（3.79%）
cli.dividend.history("600519")          # 明细行：ex_div / dps（元/股）/ payout_ratio
cli.dividend.screen_quality("600519")   # False——默认精品窗口=股息率>3% 且派息率 30%–70%，
#   茅台派息率 ~80% 出界属设计而非误判；放宽窗口才为 True：
cli.dividend.screen_quality("600519", min_yield=0.02, payout_max=1.5)  # True

# 公告与披露信号
cli.notice.list("600519", window="3m", limit=3)
cli.notice.has_buyback("600519", "6m")  # True
# 公告变更「订阅」轮询是另一套：§8 / examples/10_notice_monitor.py

# 股东治理：十大股东 / 质押 / 解禁
cli.equity.query_holder10("600519")
# 10 行；首行 {'holder_name': '中国贵州茅台酒厂(集团)有限责任公司',
#             'hold_num': 681282935, 'hold_num_ratio': 0.545, ...}
cli.equity.query_pledge_summary("600519")
cli.equity.query_release("600519")

# 两融（近 20 日明细行：融资余额/买入额/偿还额、融券余量…）
cli.margin.query("600519")

# 可转债：正股关联（无存续转债返回空表）
cli.cbond.of_stock("000001")            # 1 只：bondName / bondPrice / convertPrice …

# 可转债：全市场面板（一次调用 = 快照 + 最新条款事件 + 盘中债价 + 强赎/下修观测）
b = cli.cbond.board()                   # 行 = 快照行 + event/callHits/resetFloor/bondPercent
# premiumRatio 为小数（0.0702 = 7.02%，与 latest_quotes 同口径，SDK 已换算）
# callHits = 服务端 30 交易日窗「正股收盘 ≥ 强赎触发价」天数（勿以单日价判定）
# resetFloor = 下修地板价测算（仅下修提案/实施中的债有值）；stockName 含 ST 即风险警示

# 可转债：条款事件流（下修提案/实施、强赎/不强赎、回售、除权调价、转股期等 9 类）
evs = cli.cbond.event_list()            # 90 日回看；行含 convert_price_old/new 与公告原文链接

# 可转债：转债日 K 窗口（列式 MAP：open/close/high/low/volume/amount；读行式用 cbond.bars，date 升序）
kw = cli.cbond.kline_window("113050", 60)

# 可转债：一条链路跑完一期日更（取数 → 三道闸 → 事实包 → 成稿 → 出图）
payload = cli.cbond.daily(top_n=20, budget=30)
# payload 含三层口径（全表 1066 / 行情基座 / 闸门基座）、三道闸剔除明细、
# 七态强赎与五态下修状态机、事件日历、每只债的可追溯事实条目
art = cli.cbond.article(payload, date="20261107")   # {source, wechat, summary}
figs = cli.cbond.figures(payload, "/tmp/cb", date="20261107")  # 需 pip install "wmshare[figures]"

# 完整实战见 docs/notebooks/cb_double_low.ipynb（双低榜 + 强赎/下修观测 + 通道拨测）

# 指数：成分股（按市值权重取前 N）/ 权重股 / 估值时序
cli.index.members("index.hs300", "mv", 10)

# 选股筛选器（一行布尔；停牌恒 False）
cli.screener.screen_limit_up("600519")      # 今日涨停？
cli.screener.screen_above_ma20("600519")    # 站上 20 日线？
cli.screener.screen_volume_spike("600519")  # 放量？

# 全市场条件选股：一条表达式扫服务端索引（不是逐票 eval，也不本地过滤）
res = cli.screener.query(
    "$BONUS_RATE_3Y_AVG_LAST > 0.03 && $ROE_TTM_LAST > 0.15 && !$IS_ST",
    order="$BONUS_RATE_3Y_AVG_LAST", limit=10)
res["data"]["count"]                          # 全市场命中数（不受 limit 截断）
res["data"]["rows"].iloc[0].to_dict()         # {'symbol': '900948', 'name': '伊泰B股',
                                              #  '$BONUS_RATE_3Y_AVG_LAST': 0.2104, ...}
cli.screener.query("$ROE_TTM_LAST > 0.30", limit=0)   # 只要命中数（不拉行）

# 全市场宽度（服务端索引直出；2.0：*_pct 与 median_pct 均为小数）
cli.screener.index_breadth_summary()
# {'total': 5685, 'up': 540, 'down': 5002, 'up_pct': 0.095, 'median_pct': -0.0154, ...}
# total = 当日参与涨跌统计的家数（全市场列表是 5,375，含停牌等不参与统计的）
cli.screener.index_top_movers(limit=10)     # 涨幅榜（desc=False 跌幅榜）

# 公司档案
cli.info.profile("600519")
```

> **`idx` 参数别手写**。宽度四件套（`index_breadth_summary` / `index_breadth_bins` /
> `index_breadth_bin_industries` / `index_top_movers`）与 `screener.query` 都有 `idx`，
> 但它是**引擎内部索引快照的 cache_key**（形如 `idx_1_5ce52254dd998cc4`，由服务端
> 按需生成），不是指数代码、也不是市场名——`aStock` / `cnall` / `index.cnall` /
> `index.hs300` 全都不存在，写了会在服务端报 `no meta`。**不传就对了**：门面自动
> 解析当前市场最新索引。要换市场请用 `Client(market="hk")`，不要拿 `idx` 当范围开关。

### 3.1 单股回测：买卖点 → 成交明细

一条调用出「金叉买 / 死叉卖」的逐笔成交与净值汇总。**按需优先**：`begin` 必传
（不传会显式报错，不再回拉全历史），`end` 缺省=今天；长区间回测才需要放开单次上限：

```python
cli = wmshare.Client.from_env()
res = cli.backtest.run("600519", fast=5, slow=20, begin="2024-01-01")  # 按需区间；收盘价 5/20 日均线交叉
res["trades"][:2]
# [{'date': '2026-07-16', 'side': 'buy', 'price': 1252.0, 'shares': 700,
#   'amount': 876400.0, 'fee': 262.92, 'reason': '金叉'},
#  {'date': '2026-08-06', 'side': 'sell', 'price': 1310.0, 'shares': 700,
#   'amount': 917000.0, 'fee': 733.6, 'pnl': 39603.48, 'ret': 0.045175,
#   'hold_days': 24, 'reason': '死叉'}]
res["summary"]
# {'total_return': 0.0689, 'cagr': 0.184, 'max_drawdown': -0.0861, 'sharpe': 1.06,
#  'n_trades': 4, 'win_rate': 0.5, 'avg_hold_days': 12.75, 'buy_hold_return': 0.1022}

# 换规则：PE/PB 估值买卖点（估值 <= buy 买、>= sell 卖）
res = cli.backtest.run("600519", rule="pe", buy=20, sell=40,
                       begin="2023-11-01", end="2026-11-01")
res["caliber"]["valuation"]   # {'metric': 'pe', 'window': '3y'}
```

**估值规则的上限**：单股估值序列只有 `cli.valuation.hist_stats` 的 **≤3 年日频**
（PE/PB/PS/PR，公告日 TTM、无未来函数），所以 `rule="pe"` 之类最多回测 3 年；
区间更早的部分会自动剔除并给 warning，亏损期等没有估值的日子当日不出信号。
`rule` 可取值：`ma_cross`（默认）/ `pe` / `pb` / `ps` / `pr`。

固定口径（不另有开关）：信号当根收盘后确定、**次日开盘**成交（T+1）；100 股整手；
佣金 0.03%（最低 5 元）、卖出印花 0.05%；一字板（`open==high==low==close`）与
零量（停牌占位）顺延到下一根，次数见 `caliber["skipped"]`；期末持仓按最后一根
收盘平仓（`reason="期末平仓"`）。

取数成本：不传 `begin/end` 时取全历史 1 万根，约 **40 万 EC**（EC 按请求行数计费）——
这是高成本的进阶用法；**按需优先**：只看近两年就显式传区间，只取该区间需要的根数，EC 降到几万——
`cli.backtest.run("600519", fast=5, slow=20, begin="2024-01-01", end="2026-11-01")`。

**两层分工（别把内核当入口）**：`cli.backtest.run` 是**取数入口**——K 线（与 PE/PB 规则的
估值序列）走服务端，请求次数与 EC 照常计；`wmshare.backtest` 下的
`run_backtest(bars, signals, cash=...)`、`ma_cross_signals`、`valuation_signals`、
`valuation_by_date` 是**纯计算内核**，自己准备 `bars`/`signals` 时不联网、不计 EC。

**不建模**（别当撮合级结果用）：历史 ST 与 ST 的 5% 涨跌停、涨跌停排队与部分成交、
分红税与送转（`adj="qfq"` 只调价格，`"nr"` 不复权会把分红日当亏损）、分钟级、
组合/加仓/做空、止损止盈（需要就把规则并进买卖点判断或自己拿到 `trades` 后二次加工）。

## 4. 全市场与行业

可运行版本：`examples/07_stocks_industry_batch.py`。

```python
rows = cli.stocks.list()          # 全市场证券列表（DataFrame），一次拿全
len(rows)                         # 5375（A 股；字段 symbol/name/exchange/industry/…）
rows.iloc[0].to_dict()            # 单行按 dict 取；字段：
                                  #  {'exchange': 'sz', 'industry': 'industry.S480301',
                                  #   'industry_name': '股份制银行', 'is_st': False,
                                  #   'listed': '1991-04-03', 'name': '平安银行',
                                  #   'symbol': '000001'}
rows[rows["symbol"] == "000001"].iloc[0]["name"]   # 按代码定位：'平安银行'

cli.stocks.industries(1)          # 一级行业目录（申万），31 个：S11 农林牧渔、S22 基础化工…
cli.stocks.industry_members("银行")   # 中文名直达（也可传 "S48" 代码），42 家
```

新鲜度注记：cn/hk 列表随上游每日刷新；**us universe 为手动刷新**（新上市/退市有滞后，
个别行 symbol 为空会被 `stocks.list()` 自动剔除）。

### 4.1 指数与行业的历史估值（14 年周频 PE/PB）

这是本 SDK 里**计算量最重**的一类数据：每个键的每一期估值，都要把该指数/行业**全部成分股**
的市值与归母净利润 TTM 汇总后相除。沪深 300 一个点 = 300 家公司的汇总；31 个申万一级行业
连起来覆盖全 A 股。周频 14 年就是「56 个键 × 约 730 期 × 每期数百至数千成分股」的量级，
单键单次全量重算实测约 **3.2M fuel / 39 秒**。所以它**不在请求时现算**，而是服务端 cron
预热成缓存，`cli.index.trend` 只读缓存——这也是它能在一次调用里返回 730 个历史点的原因。

```python
import wmshare
cli = wmshare.Client.from_env()

t = cli.index.trend("index.hs300", "5y")     # 宽基：11 个键（index.hs300/csi500/sz50/…）
t["data"]["n"], t["data"]["points"].iloc[0], t["data"]["points"].iloc[-1]      # 730 个周频点；升序（旧→新），最新点在末行
t["data"]["pe_pct"], t["data"]["pb_pct"]     # 0.7671 / 0.5753（小数，0.7671 = 76.7% 分位）
t["data"]["pe_pct_window"]                   # '5y'：实际生效的分位窗口

for k in cli.index.universe_keys("industry"):    # 申万一级 31 个键
    r = cli.index.trend(k, "5y")
    print(k, r["data"]["points"]["pe"].iloc[0], r["data"]["pe_pct"])
```

**覆盖范围**（三类键共 56 个，均有预热缓存）：

| 组 | 个数 | 键形如 | 取值 |
|---|---|---|---|
| 宽基指数 | 11 | `index.hs300` / `index.csi500` / `index.sz50` / `index.cybz` / `index.star50` / `index.shzs` … | `universe_keys("broad")` |
| 申万一级行业 | 31 | `industry.S11`（农林牧渔）… | `universe_keys("industry")` |
| 红利指数 | 14 | `index.csidividend` / `index.ssedividend` … | `universe_keys("dividend")` |

外加伪键 `energy`（煤炭 + 石油石化 + 公用事业三行业合并，月频）。**申万二级/三级（L2/L3）
不预热**——`trend` 对这类键返回 `ok=False`（不会静默给假数据）；中信行业分类无此数据。

#### 口径算法

**① 指标公式（整体法）**

```
PE(TTM) = Σ 成分股市值 / Σ 成分股归母净利润(TTM)     # $ID_PE_TTM_TOTAL
PB      = Σ 成分股市值 / Σ 成分股净资产(不含商誉)    # $ID_PB_TTM_TOTAL
```

即**整体法**（aggregate method）：先汇总全成分股的市值与利润，再相除。这与「逐票算 PE 再
平均」完全不同——后者会被小市值高 PE 股拖偏。分母 Σ归母净利润 ≤ 0 时（该行业整体亏损）
PE 返回空值，而不是负数或 0：因此某些行业在特定时期**本来就没有 PE**。

另附月频 `pe_med`（成分股中正 PE 的中位数，剔除 PE≤0 的亏损股），用于对照「中位数视角」。

**② 采样与深度**

- 回溯窗口 `cursor.ds(3650)` ≈ **14.5 年**，取这个长度是为了让 10 年分位窗口有足够样本
  （若只取 2430 个交易日 ≈ 6.6 年，10 年分位必然截断）。
- 周采样每 5 个交易日取一点 → 约 **730 点**；月采样每 21 个交易日 → 约 174 点（用于中位数）。
- 增量更新在头部按日补点（每周最多 5 个日点），周六全量重算后重锚回周网格。

**③ 分位算法**

```python
# noexec: 分位算法的数学伪代码（中文占位符 + 依赖上文的 n），不是可运行示例
rank0 = (小于当前值的样本数 + 小于等于当前值的样本数 - 1) / 2   # 并列取中点
分位  = rank0 / (n - 1)                                        # 归一到 [0, 1]
```

- 只统计**正数样本**（PE/PB 为空的期次跳过），`n` 是该窗口内的有效样本数。
- 测的是 `points[0]`（最新点），窗口下界 = asof 回退 N 个**日历年**。
- **窗口盖不住时给 `None`，绝不降级**：沪深 300 缓存跨 2016-11-16 → 2026-11-09（9.98 年），
  所以 `window="10y"` 的 `pe_pct` 是 `None` 且 `pct.pe.trunc10=True`——不拿 9.98 年冒充 10 年。
- 一次调用返回三档（`pct.pe.p3/p5/p10`），`window` 只决定 `pe_pct` 取哪一档，不改变序列长度。

**④ 更新时点**

cron 每交易日收盘后分批增量（16:20 宽基、16:23/16:26 申万一级前后半、16:29 红利、
16:32/35/38 主题三等分），官方日 K 落库（SLA 16:10）后由 asof 门控推进当日点；
16:25-18:55 每半小时另有补跑班兜「首批没赶上」的键，19:00 为最终兜底，周六全量重算。
`as_of` 是数据截止日；缓存未命中返回 `ok=False`，不会拿旧值冒充。

#### 读返回时要注意的四件事

| 现象 | 含义 |
|---|---|
| `points` 是**升序**（旧→新，2.0 标准） | 最新点在 `points.iloc[-1]`。写成 `points.iloc[0]` 会拿到 2016 年的值 |
| `pe_pct` 为 `None` 且 `pe_missing=True` | 该主体**当前无 PE**（行业整体亏损），不是数据缺失 |
| `pe_pct` 为 `None` 且 `win_trunc=True` | 窗口盖不住（如 10y），可降窗口重取 |
| `dv_has_history=False` | 股息率**只有当前值、无历史序列**，因此没有股息率分位 |

实战榜单（三组键 × 估值 + 通道拨测 + 星级）见
[docs/notebooks/index_daily.ipynb](notebooks/index_daily.ipynb)。

### 4.2 分位怎么算对：个股一行直出，指数/行业从序列自算

「现在的估值处在历史什么位置」有两条**互斥**的路径，按主体类型选，混用必错：

**个股：`PCT` 家族分位码一行直出（如 `$PCT_PE_TTM_10Y_LAST`）。**

```python
import wmshare
cli = wmshare.Client.from_env()

cli.indicator.get("600519", "$PCT_PE_TTM_10Y_LAST")   # ≈0.17（小数 = 17% 分位；0=最低 1=最高）
cli.indicator.get("600519", "$CUR_IND_ROE_PCT_LAST")  # 行业内 ROE 分位（1=行业最高）
```

**指数 / 申万行业：不能用 `PCT` 家族分位码，要从序列自算。** 这类按求值
会话的 symbol 绑定（个股语义）：在 `index.hs300`、`industry.S11` 这类键上
**不随 key 切换**，拿到的是「会话 symbol 那只个股」的分位——静默错值、不报错、
字段齐全。指数/行业的历史估值序列走 `cli.index.trend`（上一节），分位在序列上
用 pandas 自算，口径与上一节的服务端算法一致（并列取中点，归一到 [0,1]）：

```python
import wmshare
cli = wmshare.Client.from_env()

t = cli.index.trend("index.hs300", "10y")   # 序列升序（旧→新），最新点在末行
pe = t["data"]["points"]["pe"].dropna().astype(float)  # 整体亏损的期次无 PE（空值），剔除
win = pe.tail(520)                          # 10 年 ≈ 520 个周频点
pct = (win.rank(method="average").iloc[-1] - 1) / max(len(win) - 1, 1)
print(f"最新 PE {win.iloc[-1]:.2f}，样本 n={len(win)}，10 年分位 {pct:.2%}")
```

两个口径细节：

- `rank(method="average")` 并列取平均再减 1，与服务端 `(小于数 + 小于等于数 − 1)/2 ÷ (n−1)`
  恒等（pandas 平均名次 = 小于数 + (并列数+1)/2，代数上消去 ±0.5）；
- **别把空值当 0 参与分位**：行业整体亏损的期次没有 PE（见上一节口径算法①），
  `dropna()` 后样本变少是正常的，混入 0 会把分位系统性抬高。

股息率是个反例记忆点：它**只有当前值、无历史序列**（上一节读返回表），所以任何
「股息率分位」都不成立——不是算法问题，是无序列可算。

## 5. 批量取数（请求次数、并发与 EC）

可运行版本：`examples/07_stocks_industry_batch.py`。

**先明确一件事**：批量解决的是**请求次数**，不是算力成本。服务端对并发与频次有硬限制
（按会员档的限速与配额实时以 https://open.winmale.com/benefits 为准），逐票循环必撞限；而 EC 按服务端物化的行计费，
**批量不省 EC**。所以正确的顺序是：先按需取数（够用就好）→ 确需多标的才批量 →
先 `cost_estimate` 再动手。

### 5.1 三个入口怎么选

| 入口 | 用途 | 请求数（N 个标的） | 关键参数 |
|---|---|---|---|
| `batch_all(name, symbols)` | 一站式：自动分批并聚合 | 路由接口 1 次；其余 ⌈N/500⌉ | `on_batch_error="raise"/"skip"` |
| `batch_iter(name, symbols)` | 逐批流式：进度/中断/落盘 | 同上 | 逐批 yield `BatchResult` |
| `call_batch(name, symbols)` | 单批（≤500，路由接口不限） | 1 | `on_error` 是**票级**，勿做容错 |

**批量省的是请求次数，多数接口不省 EC。** 开放平台开放 API 按计算量（EC）计费：
除批量原生路由接口（如 `kline.snapshot`，按量计费）外，多标的批量在服务端仍按
标的数逐票计算，重放几百遍就是数亿 EC。两个习惯：① `BatchResult.ec_cost` 与
`cli.last_ec_cost` 会回传每次消耗，单次超过 `Client(ec_warn_threshold=…)`
（默认 10 万）SDK 直接告警；② 全市场**最新快照**类数据（资金流等）优先用
服务端一次取数接口（如 `cli.moneyflow.board()`），逐票批量留给确需逐票
历史的场景，并配合 `batch_iter` 边取边落盘。动手前可用
`cli.cost_estimate(name, **params)` 先估 EC 区间。

### 5.2 一站式：全市场快照 = 1 次请求

```python
codes = cli.stocks.list()["symbol"].tolist()   # DataFrame → 代码列表
res = cli.batch_all("kline.snapshot", codes)   # 批量原生路由：单次 eval
len(res.results), res.requests    # 全市场一轮 1 次请求（逐票要 5,375 次）
res.to_df()                       # 每标的一行长表（symbol 列在前）
```

**`kline.snapshot` 传列表自动走批量原生（2.0 默认，推荐）**：单次请求、按量计费
60~90 EC/票；≥2,000 票的准全市场清单自动走空参捷径（≈11~15 万 EC，对比逐票
拼接首算的数千万 EC）：

```python
# noexec: 依赖上一块定义的 codes
res = cli.kline.snapshot(codes)   # 自动路由 kline.snapshot_batch，1 次请求
res.results["600519"]["ma60"]     # 23 字段快照（kline_date/kline_sas 为 None）
```

`batch_all`/`call_batch` 对 `kline.snapshot` 同样自动路由且不再分批；
`kline_date/kline_sas` 索引未物化置 None，价格为索引 EOD 快照值（盘中实时价用
`live`/`batch_live`），ETF/新上市等索引外标的自动回退逐票快照（数值一致）。
`Client(native_batch=False)` 或 `native_batch_min=N` 可回到逐票拼接语义。
其余接口的批量仍是「同次计算逐票计费」，继续按本节习惯控制 EC。

**服务端会告诉你版本落后了**：网关按 `X-WM-Client` 判定 SDK 版本，落后时在响应
挂 `X-WM-SDK-Upgrade: latest=…; min=…; client=wmshare-py/…`，SDK 读到后转成一条
`RuntimeWarning`（同进程同类提示只发一次）。低于最低支持版本时，平台还会给 App
属主发一条站内通知（open.winmale.com 消息中心；不进企业微信群），按文案里的
`pip install -U "wmshare>=…"` 升级即可。旧到读不到响应头的版本（<1.22.2）触发
大批逐票拼接时会被直接拦下（400 `LEGACY_SNAPSHOT_SPLICE_BLOCKED`，EC 0），
错误正文带当前版本、最新版本与升级命令。

实测（2026-10-30，免费档，当时全市场 5,691 家）：500 标的单批 0.7–4 秒（随网络波动），
全市场一波 9–16 秒跑完，0 错误；20 只银行股单批 0.06 秒 1 次请求。
历史类多行结果（`kline.bars`/`dividend.history`）建议改用 `batch_iter` 边取边落盘。

### 5.3 容错与续跑

- **批级容错**：`batch_all(..., on_batch_error="skip")` 跳过失败批继续，失败批进 `errors`
  （键形如 `batch#3[1000:1500]`）。**不要用 `call_batch(on_error="skip")` 做容错**——
  它逐票发请求，全市场会放大成 5,375 次、正好制造 429。
- **429 续跑**：限流在任何模式下都会停止并给出续跑位置——消息含已完成标的数与
  `codes[done:]` 切片，稍后续跑 `batch_all(name, codes[done:])` 即可，不要无脑重试。
- **算力超限**：单批触发 `CALC_LIMIT_EXCEEDED` 时减小 `batch_size`。
- 三个入口的 `name`/`symbols` 都是位置参数；`_raw=True`/`_units="native"` 通用；
  批量入口的 `results` 恒为行数组/逐票 MAP（长表用 `to_df()`，门面级 DF 见第 4 章）。
- **`name` 必须是目录函数名**（`cat.functions_by_domain()` 可查）；指标码不是
  函数名——一票多码用 `cli.indicator.metrics(sym, codes)`（传 `"indicator.get"` 会报
  `CatalogError`）。**全市场按指标条件选股不要逐票批量**：一条表达式交给
  `cli.screener.query(...)`（服务端索引引擎，见第 3 章与 10.1）。

### 5.4 市场边界：一个批次只能一个市场

`Client(market="cn")` 只传 A 股代码。混入他市场代码 SDK 直接报 `UsageError`——
网关不校验批内代码，但错误市场的代码会在本市场引擎里走错数据管线，返回的
close/涨跌幅不可信（实测同一港股标的混批后涨跌方向都相反）。跨市场分别调用：
`kline.snapshot` 每市场 1 次请求（批量原生路由），其余接口按 ⌈N/500⌉ 分批
（A 股 12 批 + 港股 6 批 + 美股 11 批 = 29 次）。

### 5.5 K 线回补 vs 日更：两种负载，两种取法（别混用）

**按需优先**：绝大多数分析用 `n=`（默认 120）取最近根数即可，成本随根数线性放大，
拉得越少越省。K 线读取在 SDK 里有明确分工，混用是真实烧钱事故的根源（2026-11-30
有用户拿回补原语做逐日更新，单票每天重复拉千根大页 ≈2.3 万 EC，全市场一天烧掉
2 亿 EC；另有重度用户全市场全史回拉，两天 2 亿 EC——全史仅回测/研究确需时使用）：

| 负载 | 正确入口 | EC 量级（实测口径） |
|---|---|---|
| **按需取数**（绝大多数分析） | `cli.kline.bars(sym, n=120)`——默认 120 根，按需调小 | 每次千级 EC 以内 |
| **日更**（补最新一根） | `cli.kline.last(sym)`（单票）/ `cli.kline.snapshot(codes)`（列表 ≥3 票自动路由批量原生，≈60~90 EC/票） | 每票每天百级 EC |
| 补区间缺口（漏采/停牌恢复） | `cli.kline.bars(sym, begin=, end=)`——自动锚点切片补齐区间，计费 ≈区间实际根数 ×60~75 | 只为缺口付费 |
| **全史回拉**（仅回测/研究确需） | `cli.kline.bars(sym, begin=上市日, end=今天)`——**高成本进阶**：一只票全史数十万 EC、全市场全史属亿级；先 `cost_estimate` 估再取 | 慎用 |
| 分页翻全史（底层原语） | `kline.query_at_anchor(sym, N, anchor)`——**仅作 bars 区间分页的切片用**；anchor_date 缺省=今天 | 千根页冷 2.3万~7.2万 EC、memo 热 ≈232（2026-11-28/11-30 实测） |
| **历史分时**（分钟级回看） | `cli.kline.min_bars(sym, day=None)`——seal 档单票单交易日一包（CN 241 / HK ≈331 / US ≈391 桶），day 缺省=最新已 seal，读窗口 120 天；2026-12-08 起三市场 seal 档带采样 OHLC，最近 5 日缺 OHLC 按需回补（更早档仅 close+累计量额）；**当日盘中分时用 `cli.kline.min1(sym)`** | ≈420~912 EC/次（2026-12-08 实测） |
| **3 秒快照 / 3s K**（当日） | `cli.kline.trades_today(sym, limit=)` / `cli.kline.min3s(sym, limit=)`——公开快照源约 3s 一档，单票按需、不落库；不是逐笔 | 百~千级 EC，随返回行数线性（≈50 EC/行） |
| **CN 长周期分钟** | `cli.kline.min_bars_coarse(sym, scale, limit)`——公开源 5/15/30/60m，最多 1023 根；港美不支持 | ≈44 EC/行（2026-12-08 实测） |

三条纪律：

1. **回补完成后切日更入口**——日更永远不要重拉大窗口；补区间缺口用
   `bars(begin=上次同步日, end=今天)`，计费只算区间内的几根。
2. **回补脚本调低 EC 告警阈值**：`Client(ec_warn_threshold=20_000)`——单页冷读
   2~7 万 EC 高于默认告警线（10 万）的口径不含千根页组合，回补时超限告警要当场可见。
3. 千根大页需要拆分时交给 `bars(begin=, end=)`（SDK 自动切片），不要手写
   `query_at_anchor` 循环——锚点推进、覆盖判定、停机条件 SDK 都已处理对。

完整对照演示：`examples/37_backfill_vs_daily.py`（日更批量快照 / 缺口补齐 /
反模式成本对照，离线可跑）。

### 5.6 常见投研任务：一次大概花多少 EC

把上面的接口量级翻译成「一次任务」的直观花费。下表为**单个任务一次完整执行的
实测聚合**（构成调用逐项取自 `api_pack_samples.json` 实拍 EC，维护者凭证、
2026-12-15 口径；热缓存为主，冷缓存首跑可能上浮数倍，动手前先
`cli.cost_estimate(...)` 估一次）：

| 任务 | 构成调用 | 实测 EC |
|---|---|---|
| 单票 30 根日 K + 5 年 PE 分位 | `kline.bars(n=30)` + `indicator.get("$PCT_PE_TTM_5Y_LAST")` | ≈255 |
| 全市场条件选股一次 | `screener.query`（如股息>3% 且 ROE>15%，取前 10） | ≈230 |
| 行业估值对比 | `sw.valuation(level=2)` | ≈330 |
| 单票体检（三表+估值分位+股息史） | `statements.balance/income/cashflow` + `valuation.hist_stats` + `dividend.history` | ≈3.1 万 |
| 转债双低清单（全市场面板自排） | `cbond.board` 一次 + 客户端按「价格+溢价率」排序 | ≈6.4 万 |

读法：**查询单票轻量面是百级 EC，体检类万级，全市场面板万级起步**——对照会员档
周补给（数字以平台为准，见 LIMITS §3.2 与权益页）即知日常研究绰绰有余；批量/回
补需求才需要 §5.5 的入口纪律。重复执行近免费（memo 命中 EC 趋零），真正的钱花
在「首次冷读」与「无谓的全量重拉」。

## 6. 多市场与港美专项

`cli.intl` 挂在对应市场的客户端上（函数内部按标的代码路由港美数据族）：

```python
hk = wmshare.Client.from_env(market="hk")
hk.kline.last("00700")            # {'date': '2026-10-29', 'close': 377.6, 'percent': -0.0258}

# 港股 CCASS 筹码：按持仓占比排序（返回 DataFrame）
rows = hk.intl.query_ccass("00700").sort_values("pct_of_issued", ascending=False)
rows.iloc[0]["participant_name"], f"{rows.iloc[0]['pct_of_issued']:.2%}"
# ('THE HONGKONG AND SHANGHAI BANKING ', '32.36%')

hk.intl.query_shareholders("00700")   # 主要股东
hk.intl.query_sellshort("00700")      # 沽空
hk.intl.hk_hold("00700", 20)          # 南向（港股通）持股日频序列：date/vol/ratio（占比=小数）

us = wmshare.Client.from_env(market="us")
us.kline.snapshot("AAPL")             # {'close': 348.91, 'percent': 0.0148}（当日新鲜）
us.kline.bars("AAPL", n=5)            # 美股日 K 日更常态（上游管线调度转正，见注记）
us.kline.bars("AAPL", n=5, freq="W")  # 美股周 K（日线派生；月用 freq="M"）
us.intl.query_sellshort("AAPL")       # 美股沽空

# 交易日历按市场路由：cn=A 股年历 / us=NYSE 年历 / hk 无（返空）
us.calendar.days("2026-11-01", "2026-11-30")   # 含 11-26 感恩节休市（不出行）
us.calendar.next("2026-11-25", 2)              # 跳过感恩节 → 11-27、11-30
```

注记：美股日 K 已转日更常态（上游管线调度转正 + EOD 盖回翻闸，2026-11-09 验收；偶发 T-1 滞后属正常），最新价量以
`kline.live/snapshot` 为权威；港美专项覆盖矩阵见 [README](../README.md)「市场覆盖」。

**交易日历的市场边界（4.12.0 行为修正）**：`cli.calendar` 目录 1.1.0 起按客户端
`market` 路由——此前脚本层硬编码 A 股集合，港美客户端会**静默拿到沪深交易日**
（错标，不是缺数据）。现三市场各自读本地年历：`cn`→沪深交易所年历、`us`→NYSE
年历（元旦/马丁路德金日/总统日/耶稣受难日/阵亡将士纪念日/六月节/独立日/劳动节/
感恩节/圣诞休市）、`hk`→港交所年历（回归纪念日/佛诞/重阳/圣诞/复活节等休市，
1.2.0 补齐）。避免错数优先于补齐——若某档年历缺失，该市场宁返回空也不回落 A 股
年历；登记见 [COMPATIBILITY.md](COMPATIBILITY.md)。

### 6.1 宏观与期货

宏观走 `cli.macro`（上游原生口径：$CPI 等价格指数=点、$GDP/$M2=元；中债收益率=小数）：

```python
cli.macro.query("$CPI", 6)            # 信封：data.series 为 DataFrame（sas 升序）；台账码默认换算
cli.macro.asof("$GDP")                # 最新单值（元；实测 107107120000000 ≈ 107.1 万亿）
cli.macro.sampling_of("$CPI")         # 原生频率 "month"/"quarter"/"year"/"day"
cli.macro.bond_curve("中债国债收益率曲线", "10年")   # 0.0168 = 1.68%（小数）
cli.macro.nev_monthly("零跑", "sales")               # 行业情报单值（名单精确匹配，掉榜 None）
```

行业情报另有名单/时序两面（4 个在更新族：avc 家电品类/chinaiol 家电产销/
nevm 新势力月交付/cpcatop 乘联会厂商排行）——单值 helper 列不出全名单，
`intel_list` 一次取当期全部主体×指标（长表，unit 逐行自描述、跨族禁加总），
`intel_series` 盯单主体单指标多期（`n` 是期档数不是行数，名称须精确匹配，
period 升序）：

```python
cli.macro.intel_list("cpcatop")       # 当期厂商排行全名单（长表；同比列已是小数）
cli.macro.intel_series("cpcatop", "比亚迪汽车", "wholesale", 12)   # 近 12 期批发量
```

期货走 `cli.futures` 门面（主力连续，**须 cn 客户端**；合约键 `RB.SHF`/`global.CL`，
单位为期货原生口径：价格=元、量=手、金额=万元）。数据统一读 store 直读的
`futures.query_bars`：**日频只含交易日**、最新一根随上游日更、同数据版本复跑近零成本；
周/月线是上游周期 bar（成交量为周期合计），SDK 不做二次聚合；外盘仅日线。

```python
cli.futures.snapshot("RB.SHF")                       # 最新日频 11 字段 + date
cli.futures.get("AL.SHF", "settle", freq="m")        # 单字段单值（外盘换 global. 前缀）
cli.futures.bars("AL.SHF", n=6, freq="m")            # 历史K线 DataFrame（date=周期起点，升序）；
                                                     # n=根数；begin/end 与 n 二选一（含端点）；
                                                     # 长区间用 m 频（行数省 20 倍，d 硬顶 3000）
cli.cost_estimate("futures.bars", n=120)             # 先估成本（按行计费）
```

指标码层（FUT 前缀码）适合自建 eval 序列；**标量求值继承 A 股锚点的报告期上下文，
会锚到锚点股最新财报期末而不是今天**——取当前值请用上面的门面：

```python
cli.indicator.get("600519", "$FUT_CLOSE")                           # 缺省 cn.SR.ZCE
cli.indicator.get("600519", "$FUT_CLOSE", fut_symbol="global.CL")   # 外盘 WTI
```

代码表与口径详见 [API.md](API.md)「期货」「宏观」「美宏观」三章。

### 6.2 汇率、官方储备与美国宏观

**人民币外汇汇率**走 `cli.fx`——口径是「**每 1 单位**外币折人民币」（USD≈7.1、
JPY≈0.042）；上游原始中间价是「每 100 外币」口径（美元≈670），SDK 已统一 /100
归一，看到 600+ 量级的美元值说明读的是未归一原值：

```python
cli.fx.rate("USD")                     # {'ccy','date','middle','buy','cash_buy'}
cli.fx.history("USD", n=30)            # 日线 DataFrame（date 升序）
cli.fx.bars("USD", begin="2026-11-01", end="2026-11-21")   # 区间
cli.fx.list()                          # 在库币种（USD/EUR/JPY/HKD…）
```

`middle` 是央行授权发布的中间价（缺失按前值填充、连续）；`buy` 是中行汇买价
（仅发布日写入、可能有缺口）。两者口径不同，勿混用。

**官方储备**挂在 `cli.macro` 的 `reserves*` 家族，月频（外汇 + 黄金）：

```python
cli.macro.reserves()                   # 清单：kind/label/available/value
cli.macro.reserves_asof("forex")       # {'date': '2026-10', 'value': 3405178000000}
cli.macro.reserves_history("forex", n=6)
```

**量纲铁律**：`value` 是**美元数值**（外汇≈3.4e12 = 3.4 万亿美元、黄金≈3.1e11
= 3064 亿美元），不是元、也不是亿美元——除 1e12 得万亿美元。黄金是**市值口径**，
没有吨数/盎司。`sdr` 上游无生产者，清单里 `available=False`、`reserves_asof`
返回 `None`（不返回 0）。

**美国宏观序列**走 `cli.us_macro`（精选 88 条 × 11 主题）：

```python
cli.us_macro.topics()                        # 11 主题及其序列清单（零取数成本）
cli.us_macro.search("通胀", 5)                # 中文/英文检索 → id + 中文名 + 说明
cli.us_macro.series_meta("GDP")              # units/frequency/status/has_data
cli.us_macro.points("GDP", limit=20)         # 点序列 DataFrame（date 升序）
```

**口径铁律**：本域**不做统一单位换算**——GDP 是十亿美元（Billions of Dollars）、
UNRATE 是百分数（Percent）、PAYEMS 是千人（Thousands of Persons）。跨序列比较前
必须先读 `series_meta().units`，否则量级必错。`status="pre_approval_required"`
的序列在上游即被版权粘住、永不抓取（`has_data=False` 如实标注）。

## 7. pandas 与 DataFrame

可运行版本：`examples/08_pandas_analysis.py`（pandas 为 2.0 硬依赖，随包安装）。

```python
df = cli.kline.bars("600519", n=120)  # 2.0：默认 DataFrame，date 已升序
# 2.0：bars 默认 DataFrame 且 date 已升序，直接 rolling 即可（1.x「降序返回」的坑已移除）
df["ma20"] = df["close"].rolling(20).mean()
```

全市场批量长表（`codes` 来自上文的 `cli.stocks.list()["symbol"].tolist()`）：

```python
# noexec: 依赖上文的 codes（全市场代码清单）
snap = cli.batch_all("kline.snapshot", codes).to_df()   # BatchResult 长表
snap.sort_values("percent", ascending=False).head()     # 全市场今日涨幅前十
```

## 8. 公告变更订阅（轮询器）

```python
poller = cli.notice_poller(group="my-app", consumer="worker-1",
                           on_events=lambda events: print(len(events)))
events = poller.poll_now()   # 手动一轮：探针 → 逐市场拉新 → 回调 → ack；返回本轮交付事件
poller.start()               # 或切后台：daemon 线程定时轮询；退出前 poller.stop()
```

消费进度按 `(group, consumer)` 存服务端，ack 前崩溃会重投（at-least-once）；
进度超保留期抛 `StreamResetError`，按消息用 `seek_oldest()` 重置。
完整可运行版：`examples/10_notice_monitor.py`（ack 语义端到端）。

## 9. 故障排查

### 9.1 错误家族（都是 `WmshareError` 子类，带 `code`/`status` 可程序化分类）

| 异常 | 含义 | 怎么做 |
|---|---|---|
| `AuthError`（401/OAuth） | 凭证无效或过期 | 按消息申请并配置凭证（第 1 章） |
| `AuthError`（403 POLICY_DENIED） | AppID 无此接口权限范围，或脚本用了被 compute sandbox 禁用的语句（如 `_ :=` 赋值） | 与额度无关、勿重试；权限问题到开放平台查应用权限；语句问题改用普通变量名赋值（沙箱禁 `_` 开头赋值） |
| `QuotaError`（429 EC_BALANCE_EXHAUSTED） | 周钱包空（持续性，SDK 不重试） | 换用默认应用凭证（默认应用每周一补满）；自建附加应用是一次性额度、不参与周补；或升级会员/充值 |
| `QuotaError`（429 DAILY_EC_CAP_EXCEEDED） | 当日 EC 到顶 | 等 UTC 日切恢复，或升级会员；勿重试当日 |
| `LimitError`（429 其他，如 RATE_LIMITED） | 按请求次数限流（瞬时限流，SDK 已自动退避重试 2 次） | 批量+续跑位置（第 5.3 节）；勿无脑重试 |
| `LimitError`（range/limit） | 区间/条数超上限 | 缩小 `begin/end` 或调 `Client(max_limit=...)` |
| `UsageError` | 参数不合法/跨市场混批 | 按消息修正；参数合同查 `cat.function()["params"]` |
| `DataError` | 量级守护/不变量违例 | **数据在报警**：核实口径，勿 try/except 吞掉 |
| `CatalogError` | 目录查无此函数/指标 | `cat.search()` 找正确名字，禁止臆造 |
| `StreamResetError` | 订阅进度超出服务端事件保留期 | `seek_oldest()` 重置（第 8 章）；保持不落后需缩短轮询间隔 |
| `TransportError` / `ServerError` | 网络 / 服务端 5xx | 可重试；持续失败再排查网络 |

### 9.2 按症状查

| 症状 | 多半是 | 出路 |
|---|---|---|
| 全市场跑一半撞 429 | 逐票循环或 `call_batch(on_error="skip")` 逐票放大 | 改 `batch_all`/`batch_iter`（第 5 章） |
| 同一错误连续十几次 | 脚本循环无脑重发坏请求（错误 0 计费但纯烧时间） | 先最小化脚本定位；429 配额类看上表 QuotaError 两行 |
| 数值大了 100 倍 | 把小数当百分数又 ×100，或字段本是百分数数值 | 回读第 2.3 节单位表 |
| 报「未知指标」 | AI 或记忆编造了不存在的指标码 | `cat.search("中文")` 查真码 |
| 批量结果里混入怪值 | 跨市场混批 | 分市场建 Client（第 5.4 节） |
| 拉十年 K 线报 LimitError | 区间超 5 年上限 | 分段拉取或缩窗口 |
| ETF 查不到 | 用了场内全称 | 6 位码直查（`510300`），`kline.is_etf()` 可判 |
| 空结果 | symbol 拼错 / 窗口无数据 / 该票无此类事件 | 先 `cat.symbols_search` 核对代码再下结论 |
| 报 `index_not_found` / 500「not in this process runtime map」 | 给 `idx` 手写了索引名（`aStock`/`cnall`/`index.hs300` 等），服务端查不到该 cache_key | 删掉 `idx` 参数即用当前市场最新索引；换市场用 `Client(market=...)`。SDK ≥4.51.1 已在本地拦下这类值，不再打到服务端 |

## 10. 配额与性能实测

三档价格、限速与配额当前快照（实时以 https://open.winmale.com/benefits 与 `GET https://api.winmale.com/v1/public/pricing` 为准）：免费版可用；基础版 ¥8.88/月、专业版 ¥12.88/月。按请求次数计费意味着批量是乘法级省**请求次数**：非路由接口全市场 4 个指标 × 11 批
= 44 次；`kline.snapshot` 走批量原生后全市场 1 次请求。
实测基线（2026-10-29，当时全市场 5,691 家）：全市场一波 9 秒、0 错误；
`res.requests` 字段可直接对比标的数看省了多少。

注意口径：SDK 配额按请求次数算，开放平台 EC 按**计算量**算（第 5.1 节）——
批量对前者是省、对后者不省。EC 消耗经 `BatchResult.ec_cost` /
`cli.last_ec_cost` 可见，超大单次消耗 SDK 会主动告警。

### 10.1 全市场选股：一条索引查询 vs 逐票 eval vs topN 抽样（2026-11-10 实测）

同一道题「三年股息率均值 > 3% 且 ROE > 15%」（剔停牌/ST/B 股）三种做法的实测：

| 做法 | 请求 | EC | 命中数 |
|---|---|---|---|
| `cli.screener.query("$BONUS_RATE_3Y_AVG_LAST > 0.03 && $ROE_TTM_LAST > 0.15 && !$IS_ST && !$IS_SUSPEND", order=..., limit=10)` | 1 | **219**（count-only 70） | **108（全量）** |
| 逐票 `cli.indicator.metrics(sym, [...])` 扫全市场 | 5,691 | ≈45.6 万 | 108 |
| 先按 TTM 股息率排序取前 60，再逐票判 3Y 均值 + ROE | 12 + 60 | ≈5 千 | **8**（漏 100） |

- 逐票 eval 是 **EC 最贵**的路径：eval 按标的数逐票计价，全市场一轮 ≈45.6 万 EC，
  且 SDK 会触发阈值告警（`Client(ec_warn_threshold=None)` 可关）。
- `screener.query` 的 EC 随 where/order **引用列的物化成本**变化（轻列 70~500，
  重列如 `$NPTS_TTM_YOY_LAST` 实测 4.8 万），但**不随标的数放大**：一次请求扫完
  整个全市场。还是那句话：先 `cat.search` 查码，能用已物化的轻列就别绕重列。
- topN 抽样不仅省不了钱，还会**算错**：3Y 均值与 TTM 并不单调（例：立霸股份 TTM
  6.9%、3Y 均值 11.4%，进不了 top60），而且真命中 108 只、`[:60]` 这个截断本身就不够。
- 纪律：**先 `cat.search` 查码再写计算**；条件选股走 `cli.screener.query`；批量
  （`batch_all`）留给确需逐票历史的场景；全市场快照类优先服务端直出
  （`cli.moneyflow.board()`）。

## 11. 用 AI 学会并用好 SDK

完整指南见 [AI.md](AI.md)。三句话版本：

1. **装 skill（一条命令）**：`cp -r "$(python3 -c 'import wmshare; print(wmshare.skill_dir())')" ~/.agents/skills/wmshare`，AI 自动获得目录先行、单位铁律、意图→接口决策树；
2. **没 skill 目录的 agent**：把本指南与 [API.md](API.md) 喂作上下文，或直接喂 `llms.txt`（仓库根，AI 友好索引）；
3. **报错驱动**：错误消息自带修复步骤，把 traceback 原样贴给 AI 即可定位。

## 12. FAQ

- **和直接下交易所数据比，图什么？** 目录先行 + 单位统一 + 数据守护 + 批量限流治理——
  取数正确性的工程问题 SDK 替你管了。
- **数据能离线吗？** 不能。行情、财报等数据全部在云端，需凭证与额度（免注册试用有共享额度）；
  本地只提供可查询的接口清单（493 个底层函数/3056 个指标码/代码表），供写代码前核对，不含数据。
- **支持哪些 Python？** ≥3.11（3.10 已 EOL，1.19.0 起不再支持）；pandas 自 2.0 起为核心依赖。
- **怎么贡献/报漏洞？** 见 [CONTRIBUTING](../CONTRIBUTING.md) 与 [SECURITY](../SECURITY.md)；
  agent 贡献者另见 [AGENTS.md](../AGENTS.md)。
