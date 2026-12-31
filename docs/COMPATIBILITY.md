# 兼容与弃用政策

本文是**对外承诺**：SDK 公开面怎么变、变之前给多久、怎么迁移。内部实现（私有函数、
缓存 key、脚本层实现）不在此列。

## 1. 适用范围

| 属于公开面（受本政策约束） | 不属于（可随时调整） |
|---|---|
| `cli.<ns>.<method>` 门面方法名与签名 | 以 `_` 开头的客户端选项实现细节 |
| `cli.call` / `cli.call_batch` / `cli.batch_all` 语义 | 服务端 XS 脚本内部函数 |
| 返回形态（DataFrame/信封/行数组）、字段名、单位、序列方向 | 预热缓存 key 与 TTL |
| 异常类型与 `code` 取值（见 [ERRORS.md](ERRORS.md)） | 日志文案、警告措辞 |
| 随包目录：目录函数名、指标码、`units.yaml` 声明 | 日志文案、警告措辞 |

数据契约（单位、方向、信封键名）与接口签名同级：改它们算 MAJOR。

## 2. 版本语义

| 版本位 | 允许的变更 | 例子 |
|---|---|---|
| **MAJOR** | 删除/重命名接口、返回形态变化、默认单位或序列方向变化、异常体系重构 | 2.0.0 废除 `_df`、序列改升序 |
| **MINOR** | 新增接口/字段/可选参数；**行为修正**（须在 CHANGELOG `Changed` 标注） | 2.0.0 新增 `cli.calendar`；2.1.0 新增 `valuation.daily_basic` |
| **PATCH** | 缺陷修复、文档/生成物同步、无行为变化 | 2.9.1 修文档措辞 |

新增**可选**参数、返回**新增**列不算破坏性变更；删除列、改列义、改单位算。

## 3. 弃用流程（Deprecation）

1. **标记**：在 docstring 写 `.. deprecated:: x.y.z`，运行时触发
   `DeprecationWarning`（异常场景用 `UsageError(code="deprecated")`），消息里写明
   **替代写法**与**计划移除版本**。
2. **窗口**：至少保留 **1 个 MINOR 版本**（即标记版本的下一个 MINOR 之后才可移除）。
   窗口内新旧并存，结果必须一致。
3. **移除**：只能在下一个 **MAJOR**；同版本 CHANGELOG `Removed` + 迁移指南。
4. **例外**：安全漏洞或数据正确性缺陷可立即移除/改正，须在 CHANGELOG 明示原因。
5. **重叠收缩例外（2026-12-09 增补）**：与既有接口**功能完全重叠**的门面（返回
   字段相同、成本不省、examples 与生产用量均无独立用途证据），经产品确认可在
   **MINOR 直接移除**，不留弃用窗口——保留这种接口只会误导调用方。CHANGELOG
   `Removed` 须写明重叠证据（字段/EC/生产用量对照）、替代写法与拍板日期；SDK
   侧保留**移除指引桩**（同名方法调用即抛 `UsageError(code="removed")`，消息带
   替代写法），桩本体至下一个 MAJOR 移除。首例：4.25.0 移除
   `segments.products` / `segments.business` / `moneyflow.last` / `margin.latest`；
   第二例：4.29.0 移除 `segments.region` / `segments.income`；第三例：4.31.0
   移除 `moneyflow.valid`（证据见各版本 CHANGELOG）。

## 4. 别名与迁移表

历史改名不静默丢弃，登记在此（新条目随弃用流程追加）：

| 旧写法 | 新写法 | 起始 | 状态 |
|---|---|---|---|
| `board.highlow` 行字段 `close` / `pct` / `turnover` / `mv` / `position` | `last_price` / `pct_chg` / `turnover_rate` / `total_mv` / `range_position`；**4.19.0 起 canonical-only、无别名**（别名从未发布即删除，无 5.0.0 过渡；4.19.0 曾计划保留别名至 5.0.0，发布前定谳取消） | 4.19.0 | 生效（行字段 19 canonical 键；含新增 `open/high/low/float_mv/window_days/window_high/window_low/pct_to_high`） |
| `cli.call(..., _df=True)` | 门面默认 DataFrame；底层用 `_raw=True` 取原始行 | 2.0.0 | 已移除（调用即报 `UsageError`） |
| `cli.kline.bars(..., _df=False)` | 同上（`_df` 参数已废除） | 2.0.0 | 已移除 |
| `_units="native"` 之外的原生单位默认 | 默认基础单位（率=小数/额=元/量=股） | 2.0.0 | 已切换（逃生口 `_units="native"` / `native=True`） |
| `Client.from_env()` 无凭据必报错 | 凭据双缺自动免注册访问（2.8.0～3.2.x 为申领匿名凭据，3.3.0 起见下方各行） | 2.8.0 | 生效（逃生口 `WMSHARE_DISABLE_ANON=1`） |
| `wmshare.demo_client()` / `--demo`（CLI & MCP）/ `demo_unsupported` 等四个错误码 / MCP 信封 `demo`·`as_of`·`data_freshness` 溯源键 | `wmshare.Client.from_env()`（凭据双缺自动免注册访问，真实数据） | 3.0.0 | 已移除（迁移：删掉 demo 入口即可，免注册试用覆盖同一职责） |
| `Client.from_env()` 无凭据时申领并落盘匿名凭据（`~/.wmshare/anon_credentials.env`、`WMSHARE_ANON_CREDENTIALS`、动态属性 `anon_credentials_path`） | 同一行 `from_env()`：无凭据时构造免注册客户端（不申领、不落盘凭据，服务端按来源网络记账）；访问方式看 `Client.auth_mode` | 3.3.0 | 生效（行为变更；入口、签名、返回形态不变，`WMSHARE_DISABLE_ANON=1` 语义不变） |
| CLI `--anonymous`「显式匿名试用（一次性小配额）」 | 同一旗标：强制免注册免费试用（忽略已配置的凭证） | 3.3.0 | 生效（行为变更；旗标不变） |
| `Client.anonymous(refresh=True)` 重新申领凭据 | `Client.anonymous()`（强制免注册；`refresh` 已无意义） | 3.3.0 | 弃用：仅 `refresh` 参数，计划 **5.0.0** 移除（4.0.0 为历史基线重置，代码与 3.7.1 一致，未含移除） |
| 错误码 `anon_unavailable` / `anon_quota` / `anon_failed` / `anon_bad_response` | 不再触发；免注册被拒改报 `ip_rate_limited` / `pool_unavailable` / `ip_banned` | 3.3.0 | 保留码（仍登记在 [ERRORS.md §5](ERRORS.md)），计划 **5.0.0** 移除 |
| `valuation.daily_basic` 的 `circ_mv` / `float_share`：收盘 × 上游「流通股份」（该字段恒等于总股本，故 `circ_mv ≡ total_mv`） | 收盘 × **当日无限售股份**（自由流通口径，常态 `circ_mv ≤ total_mv`）；要旧口径请用 `total_mv` | 4.3.0 | 生效（行为修正：签名/字段集不变，仅数值口径；历史行以 repair 窗口为界，窗口外仍为旧口径） |
| `cli.call`/目录门面的市场路由：body.market 恒为会话默认（缺省 cn），5 位港股码/字母码在 cn 客户端发出必报网关 `MARKET_MISMATCH`；notice 族显式 `market=` 只落 XS 脚本参数层 | 每次调用按「显式 kwargs `market=` > 代码形态推断（6 位=cn / 5 位=hk；字母码限 kline/notice 域=us）> 会话默认」解析，求值锚点随动；会话字段 `self.market` 不变。推断外情形仍会被网关拒，报错译为中文指引 | 4.9.0 | 生效（行为修正：此前必报 mismatch 的调用现按正确市场发出；显式参数与跨市场批量语义不变） |
| `backtest.run` 不传 `begin`：自动回拉 1990 年起全历史（≈1 万根、40 万 EC） | `begin` 必传（`end` 缺省=今天）；缺省显式报 `UsageError(code="range")` 并给按需指引；原全历史口径可 `begin="1990-01-01"` 显式复现 | 4.9.6 | 生效（行为修正：防无界回拉，签名其余不变） |
| `valuation.daily_basic_multi` 不传 `begin`：开区间回拉（每票 ≤1,500 日文档 ≈2~2.6 万 EC，大清单百万级） | `begin` 必传；缺省显式报 `UsageError(code="params")` 并给按需指引；长历史请分段 + `cost_estimate` | 4.9.6 | 生效（行为修正：防无界回拉，签名其余不变） |
| `cli.calendar` 对 `hk`/`us` 客户端返回 **A 股**交易日（脚本层硬编码 `cn_trade_calendar` 集合，`is_open`/`next` 同样错标） | 按客户端市场路由本地年历：`cn`→沪深年历、`us`→NYSE 年历、`hk`→港交所年历（1.2.0 补齐）。签名与返回形态不变；某档年历缺失时该市场返回空，**不回落到 A 股年历** | 目录 1.1.0（1.2.0 补齐 hk）/ SDK 4.12.0 | 生效（**行为修正**：此前港美客户端拿到的是沪深交易日，属错标不是缺数据。依赖旧行为的代码本就在用错数据，无需迁移路径） |
| MCP 信封 `meta.data_freshness` 实际只有 live/unknown 两态（永不变 stale，溯源承诺脱钩） | 三态 `live`/`stale`/`unknown`：从数据显式截止日（`as_of`/`data_as_of`/`updated_at`/`kline_date` 等键，递归有界下钻）判定；新增 `meta.data_as_of`/`data_age_days`/`freshness_window_days`（无截止日结果不新增，字节兼容），窗口默认 7 天可 `WMSHARE_MCP_STALE_DAYS` 覆盖 | 4.9.7 | 生效（纯增量：新取值 + 新键，既有键语义不变） |
| MCP 信封顶层无 `as_of`、`meta` 无数据快照版本（SDK 门面有顶层 as_of，双信封不同形） | 信封顶层加 `as_of`（成功=数据截止日或空串，失败=空串；`meta` 内仍无 as_of，3.0.0 移除不变）；`meta.source_rev` = 随包目录 `upstream_rev`（目录异常降级空串） | 4.9.7 | 生效（纯增量：对齐 SDK 门面 `{ok, as_of, data, meta}` 同层同义） |
| ETF 的 `cli.kline.min1` / `min_bars` 返回 `unsupported` 或无档（ETF 无分钟源） | `min1`（盘中当日）与 `min_bars`（历史 seal 档）对场内 ETF 返回数据：与股票同一分钟线原始档 + `mkt.kline_min`，1 分钟采样 OHLC + 当日累计量额，从上线日起累积；`live`/`bars_live` 仍仅股票 | 4.10.0 | 生效（纯增量：原报错入口现给数据，签名/返回形态不变；`min1` 单票单次 ≈6.4 万 EC，批量请用 `min_bars`） |
| `cli.kline.min_bars` 分时桶只有 close + 累计量额（无 OHLC） | 读时按需回补 OHLC/缺口（`quality=exact/repaired`）；2026-12-08 起三市场 seal 档随 min1 采样 OHLC 落库（`quality=sampled`），更早档只有 close+累计量额（无 OHLC）。回补：CN 先公开 1m 源、回退公开行情源；HK/US 走公开行情源；指数/转债按源可用性。新增 `quality/ohlc_source` 字段（`volume_delta/amount_delta` 仅 `min1` 行有），老字段语义不变 | 4.24.3（待发） | 生效（纯增量字段；不伪造 OHLC，源失败返回原 seal 档） |
| `equity.query_release` 的 `total_shares_ratio` / `unlimited_ratio` 被二次换算：上游清洗已 ×0.01，SDK 又按 `units: percent` 除 100，返回值为真值的 **1/100** | 两字段不再换算，直出上游小数（`0.5755` = 57.55%）；`ranges` 守护保留，`unlimited_ratio` 上界 1→5（该批解禁量可大于现有流通盘） | 4.14.2 | 生效（**行为修正**：签名/字段集不变，仅数值口径。旧值偏小 100 倍，不可能是任何场景下的正确口径，故不留迁移开关） |
| `cli.segments.products(symbol, source, limit)` | `cli.segments.history(symbol, dimension="products", n=1, sampling="quarter")`（行含 `period/end_date` 期次锚点，4.25.0 起另含 `tr_text`；`source` 列自证口径） | 4.25.0 | 已移除（重叠收缩例外 §3.5：history 是带锚点超集，近 30 天生产用量 0 笔、examples 零引用；调用报 `removed` 桩） |
| `cli.segments.business(symbol, source, limit)` | `cli.segments.history(symbol, dimension="business", n=1, sampling="quarter")` | 4.25.0 | 已移除（同上：近 30 天生产用量 0 笔） |
| `cli.moneyflow.last(symbol)` | `cli.moneyflow.bars(symbol, n=1)`（返回 DataFrame，最新一行即原 last 结果） | 4.25.0 | 已移除（与 `bars` 返回字段完全相同且样本 EC 相同 120/120，无省成本价值；近 30 天生产用量 90 笔，调用报 `removed` 桩指引） |
| `cli.margin.latest(symbol)` | `cli.margin.query(symbol, limit=1)` | 4.25.0 | 已移除（字段与 `query` 相同且样本 EC 倒挂 182>156；近 30 天生产用量 109 笔，调用报 `removed` 桩指引） |
| `cli.segments.region(symbol, source, limit)` | `cli.segments.history(symbol, dimension="region", n=1, sampling="quarter")`（分地区明细行带 `period/end_date` 期次锚点；境内外占比在明细行按披露名目归桶） | 4.29.0 | 已移除（重叠收缩例外 §3.5 第二例：本面参数锁死最新一期（上游 `*_LAST` 快照码族），境内外聚合+同比口径随面收缩不保留（2026-12-10 拍板知情选择）；近 30 天生产用量 SDK 直调 48 笔、EC 均值 341；调用报 `removed` 桩指引） |
| `cli.segments.income(symbol, limit)` | `cli.segments.snapshot(symbol)["income"]`（同口径主营标签行）或指标层 `revenue_mix` 指标组 | 4.29.0 | 已移除（同上：上游主营标签是 symbol 快照、源侧无报告期维度且返回无任何期次/时点锚；近 30 天生产用量 SDK 直调 19 笔、EC 均值 207；调用报 `removed` 桩指引） |
| `cli.moneyflow.valid(symbol, limit)` | `cli.moneyflow.bars(symbol, n=...)`（行字段完全相同；要剔除无数据日自行过滤 `net_mf` 非空行） | 4.31.0 | 已移除（重叠收缩例外 §3.5 第三例：与 `bars` 返回字段完全相同、无省成本价值（≈17.5 EC/行，与 bars 同行）；上游 `moneyflow.query_valid` 只是 `CONFT(query_bars, row_valid)` 一行谓词、无独立数据路径；近 30 天生产用量 **24 笔**（同期 `bars` 10,307 笔，占比 0.23%）、`ec_cost_used` 合计 0；examples/GUIDE/AI.md 零引用；调用报 `removed` 桩指引） |
| `indicator.get/metrics` 对 syms 会话码（`$ID_*_MEDIAN` 族 / `$ID_NAME` / `$SYMS`）：服务端 `ApiError`（HTTP 400 `EVAL_FAILED: undefined variable "syms"`，文案泄漏内部变量名） | 本地 `UsageError(code="scope_syms")`（0 EC，文案带行业面指引：`cli.sw.valuation` 的 pe/pb/ps/pcf 口径 dict 含 median、限 CN）；`$INDEX_*` 族 4.58.0 R5 `scope_index` 同形先例 | 4.62.0 | 生效（**行为修正**：该 7 码个股会话从未有过成功路径、恒服务端 400——仅失败形态前置化与文案脱敏；`cli.call` 裸脚本自绑行业会话逃生口不变；精确 `except ApiError` 的调用方改捕 `UsageError`，同根 `WmshareError`） |

| 信封内行表（`dividend.rating` `data.rows`、`calendar` `data.events`、`diagnose`/`decomp` `data.items`、`rating_all` `rows`、`etf.div` `data.rows`、`etf.portfolio` `data.holdings`、`etf.card` `data.div`/`portfolio.holdings` 等）为 Python list | 统一为兼容型 `pandas.DataFrame`（嵌套 `score`/`monthly`/`yearly` 保持 dict/list 并在文档明示类型）；常用旧行访问 `rows[0]`/`rows[-1]`/`rows[0]["field"]` 由 `CompatDataFrame` 继续承接，`isinstance(x, pandas.DataFrame)` 与 pandas API 不变；列表遍历/拼接/整体相等/直接 `json.dumps` 不伪装，迁移到 `.to_dict("records")`/`.iloc`/wire 序列化。`index.valuation`/`macro.query` 空序列与 `index.trend` `med` 恒为 DataFrame；声明信封失败分支 `data={}`；生成层同语义面随下一行登记同步收敛 | 4.45.0 | 生效（**行为修正 + 代码层兼容**：对齐 2.0 信封内行表契约；迁移：优先保留 `rows[0]`，或改 `.iloc[0]` / `.to_dict("records")`；需要原始 list 用 `_raw=True` / `cli.call`） |
| `cli.etf.portfolio`（及 card 的 portfolio 块）持仓行上游第三方指纹键（ts 开头 code 结尾的带市场后缀代码键） | `code_full`（带后缀全码；SDK 投影改名，行为修正） | 4.46.0 | 生效（**行为修正**：上游第三方数据商指纹键名不上公开面；列集不变仅改名，旧行解包按 `code_full` 取） |
| 生成层旧 raw MAP/list 面（`cli.indices.trend`/`indices.valuation`/`indices.members_daily`、`cli.income.rating_rows`/`rating_all`/`diagnose`/`calendar_events`/`decomp`、`cli.rptdom.ops` `rows` 与 `coverage` `domains`）返回裸 dict/点阵/裸行数组 | 与 friendly 同语义面**同形**：信封 `{ok, as_of, data, meta}` + 行表 CompatDataFrame（`indices.trend` 的 `base`/`med` 点阵重排为 `data.points`/`data.med` 升序 DataFrame，分位按请求窗口取档；`income.rating_all` `asof`→`as_of` 归一）；旧 `res["rows"][0]["field"]` 由 CompatDataFrame 承接。其余生成面如实登记不改型：行数组面（`indices.members`、`bonus.query_list`、`rptdom.statement` 等）已是 DataFrame、标量/布尔/where 表达式面标 `legacy`、单票 MAP 面（`bonus.snapshot`、`rptdom.note_*` 等）标 `map` 原样透传 | 4.45.0 | 生效（**行为修正 + 代码层兼容**：同一语义面两条入口形态一致，构造器单一来源 `wmshare.contract.SURFACES[].build`——friendly 与生成层共用同一函数；四生成 namespace（indices/income/bonus/rptdom）契约登记 100% 进门禁，新面未登记即红；需要原始 wire 形态用 `_raw=True` / `cli.call`） |
| gold/futures 等 excluded 域的求值锚点曾二次按裸字母码推断为 us；批量与数组标的（`syms`/`symbols`/`cal_codes`）曾丢 namespace/market、gold 批量丢原始大小写；`call_batch(..., market=)` 曾只影响脚本参数不影响锚点 | 全部单发/批量/数组入口走 `wmshare.symbols.resolve_symbol`：gold 大小写敏感码原样保留、锚点跟随解析/显式市场，跨市场数组与批量显式拒绝，`market=` 影响归一、同市场校验与 eval 锚点 | 4.45.0 | 生效（**行为修正**：签名不变；此前错市场/错大小写请求属错误数据路径，不保留旧行为） |
| `indices.trend` / `index.trend` 的 `data.pe_pct_window` | `data.effective_window`（截断/无分位为 `null`；`data.requested_window` 是规范化的请求值，`data.service_window` 仅保存上游回显诊断） | 4.48.1 | 弃用：4.48.1 起保留 `pe_pct_window` 为只读兼容别名，计划 **5.0.0** 移除；`data.window` 仍表示请求窗口 |
| `cli.board.moneyflow` / `board.moneyflow_last` 传非法 `src`（如「行业」/「concept」）：静默返回空 DataFrame（脚本侧 `board.coll`「不猜默认」约定） | `UsageError(code="params")`，错误消息带三源语义对照（`ths_concept` ths 概念板块榜 / `ths_industry` ths 行业板块榜 / `dc` 概念+行业全量）；守卫出网前拦截（零 EC） | 4.54.0 | 生效（**行为修正**：仅错误路径，合法调用零变化、无需迁移；与 `board.highlow` indicator、`segments.history` dimension 守卫同款） |
| `kline.bars`/`kline.last`/`kline.at_anchor`/`index.bars` 返回 9 列 | 新增推导列 `pre_close`/`change`/`amplitude`（additive MINOR，§7.3 补列批：script fmt_maps v7→v8 + SDK 单行收口同步；源涨跌幅缺失行诚实缺列） | 4.55.0 | 生效（**纯新增列**：既有 9 列合同不变，消费方按列名取值不受影响） |
| `equity.query_holder10` 返回 3 数据列 | 新增 `end_date`/`rank`/`hold_market_cap`/`hold_state`/`hold_num_change`/`hold_ratio_qoq`（口径与 `query_holder10_history` 逐字段一致；缺失不落键；nature 源无字段不建列） | 4.55.0 | 生效（**纯新增列 + 补锚出账**：period_anchor 账本 69→68） |
| 四域 14 函数（spot.daily/latest/varieties/series、survey.stats/stat_events/detail/detail_events、holdings.main/main_latest/org_types、fund.holdings/holdings_latest/periods）仅生成面/`cli.call` 可达 | 升入核心门面 `cli.spot.*`/`cli.survey.*`/`cli.holdings.*`/`cli.fund.*`（FRIENDLY_INDEX 271→285、命名空间 39→43；生成面保留、行为零变化） | 4.55.0 | 生效（**暴露面扩展**：旧入口不动，`cli.call("spot.daily")` 等继续可用） |
| `cbond.board`/`latest_quotes` 量纲守护范围（`bondAmount` 1e10 / `stockRoe` [-2,5] / `stockPe` ±1e4 / `onlineWinRate` [0,1] 标「小数」） | 按全市场 1071 只实测分布重校准：`bondAmount`/`amount` 1e10→1e11、`stockRoe` →[-200,20]、`stockPe` →±1e5、`onlineWinRate` →[0,10] 且单位由「小数」订正为「%」 | 4.55.0 | 生效（**守护放宽/单位订正**：此前合法真实值被误拦成 `DataError(code="range")`，现放行；返回值口径与数值本身零变化） |
| `option.bars`/`contracts`/`chain` 声明字段（10/12/11 键） | 对齐上游 0d4d7429 读面扩面：bars 补 `pre_close`/`exchange` + `begin`/`end` 参数；contracts/chain 补 9 合约静态键（`opt_code`/`exchange`/`opt_multiplier`/`s_month`/`list_price`/`last_edate`/`last_ddate`/`quote_unit`/`min_price_chg`，chain 另加 `exercise_type`） | 4.55.0 | 生效（**纯新增列/参数**：既有键与调用形态不变） |
| `pdf_doc.read_text`/`read_markdown`/`status`/`find_by_key`/`find_by_url`/`search` 声明字段 | 补齐实拍命中键：`read_text` 补 `text_oss`；`read_markdown` 补质量门族 10 键；`status` 补 7 键；原始文档行补归档回补族 15 键；`text` 由必填改 optional（元数据面惰性投影） | 4.55.0 | 生效（**声明补齐 + optional 放宽**：运行时行为与返回值零变化，仅去掉误报的「必填未出现」对账红） |
| `dividend.calendar`（`income.calendar_events`）`data.events` 行声明（5 键） | 补 12 键至清洗层原键透传全量（`_id`/`report_period`/`dividend_type`/`dps`/`bonus_share`/`transfer`/`currency`/`status`/`uk`/`notice_title`/`notice_url`/`notice_pdf`） | 4.55.0 | 生效（**纯声明补齐**：运行时键集零变化） |

> 2.0.0 与 3.0.0 是无兼容负担的一次性大版本：全部破坏性变更集中在该版本，未做
> 渐进弃用（2.0.0 拆 `_df` 与单位口径，3.0.0 拆 demo 模式——免注册试用已覆盖其
> 用户面职责，离线测试夹具迁入 `tests/`）；小版本间按本文流程执行。
>
> **4.47 基线冻结（2026-12-18）**：4.45/4.46 已发布的返回形态不再回滚，避免对已迁移用户
> 造成第二次中断。后续返回字段、类型、窗口/方向语义和默认值变更必须附弃用版本与移除
> 版本，只能在下个 MAJOR 移除；仅为修正明显错误值而改变同一字段的解释也必须在变更公告
> 中单列并配旧行为测试。新增质量、金额口径、版本等可选信息不改变旧字段时按 MINOR 发布。
>
> 3.3.0 把免注册访问从「申领匿名凭据」换成「不带令牌、按来源网络记账」，按本文
> 流程走 MINOR：入口、旗标、签名与返回形态全部不变，只有 `refresh` 参数进入弃用
> 窗口、`anon_*` 四个码转为保留码。

### 4.1 财报科目弃用登记（2026-12-04）

`statements_fields.yaml` 注册表引入 `deprecated` 第三态。**服务端行为不变**（列若
存在照旧返回），弃用为**元数据级**公告：`StatementsAdapter` 摘要单列 deprecated 档，
消费侧不应再把下列键当可用字段。物理移除按本文档 §3 走 ≥1 MINOR 窗口，最早 5.0.0。

| 弃用键（canonical id） | 弃用理由 | 替代写法 | 计划移除 |
|---|---|---|---|
| `broker_ni` / `finance_adviser_ni` / `fund_manage_ni` / `fund_sale_ni` / `recommend_ni` / `commission_ni_other` | 证券手续费子项：结构化主表无源（仅年报附注有值），净额已并入聚合列 | `netIncomefromFeesandCommissions`（净额）/ `incomefromFeesandCommissions`（毛收入） | 5.0.0 |
| `earned_premium_balance` | 唯一全程无源的保险键 | 已赚保费用 `indicators.earnedPremium` | 5.0.0 |
| `operate_expense_balance` / `operate_income_balance` / `other_operating_revenue_items` | 恒 0/null 实测，无独立行 | 无（并入上级聚合行） | 5.0.0 |
| `nonoperating_items_bs` / `nonoperating_items_us` / `nonoperational_items_hk` / `cf_nonoperating_items` | 厂商模板尾注平衡桶**误译**：映射存在但语义错误 | 无（勿消费；按 statement 取对应正确科目） | 5.0.0 |
| `roic_yearly` | 黑箱透传：13 种基均不逐位，分子分母定义非标准口径；数据供应侧确认弃列 | 无 | 5.0.0 |

**年段保留（不弃用，仅注记）**：`claim_expense` / `amortize_claim_expense` /
`insurance_reserve_provision` / `amortize_insurance_reserve` / `extract_unexpire_reserve` /
`reinsure_income` / `reinsure_premium` / `amortize_reinsure_expense` /
`other_operating_expense` —— ≤2022 有值、2023+ 新准则无行，仍为 pending 态。

### 4.2 美股申报读面归档字段（2026-12-19，MINOR）

- `intl.query_filings` / `intl.query_filings_recent` 返回行新增
  `doc_file_key` / `oss_url` / `pdf_state` / `has_text` / `md_gate` 五个字段
  （additive；未入队或未归档时为空串/false，不删任何既有键）。
- `intl.query_filings*` 的 `coverage_start` 由 2026-07-31 更正为 2016-12-20
  （submissions 深回补实测最早日期），并注明重申报人受 `recent[]` 窗口截断。
- 语义边界：`oss_url` 是文档平面现值（权威）；元数据表的 `PDF_OSS_URL`
  是回填值，可能滞后。

### 4.4 检索/门面名宽容（2026-12-25，MINOR）

- `cat.search` 新增 `kind="api"` 段：`kind="all"` 结果里开始出现
  `kind:"api"` 行（FRIENDLY_INDEX ∪ COMPOSITE_METHODS 共 309 门面，组合面
  自此可被目录检索路由到）。既有键（name/cn/matched/terms_hit）不变；
  新增键 target/domain/method/group/composite/frag_hits 为增量字段。statement_field/metric 行同批补 `name` 键（field=key、metric=code，消费方 `r["name"]` 取列不再 KeyError）。门面名经 `cli.call` 直调的三边界：XS 发射名使用合同权威名（服务端同名域函数签名不同，2026-12-26 闭环实测直调旧名会 500）；形参按目录合同（与门面形参可能不同名）；返回底层行数组（服务端原序，升序整形仍只在门面属性层）。
- `cat.search` 分词升级：整句/复合词中文查询经 bigram（IDF 加权）兜召回，
  words 精确命中的排序语义不变；`matched` 可能出现新值 `"cnfrag"`（纯
  bigram 命中行）。行为只增不减（此前这类查询多为零召回）。
- `cat.function(门面名)` / `cli.call(门面名)`：具体门面名（如
  `"kline.bars"`）自动解析到权威目录函数（返回合同带 `resolved_from`
  留痕）；真组合面（`cbond.daily` 等）保持 CatalogError 但消息升级为
  「请用 `cli.<域>.<方法>()`」处方。旧报错文案不再出现——若脚本依赖
  「未知函数」字样断言需同步。
- `wmshare_search`（MCP）空结果 meta 新增 `hint`（换词建议）；`search_routes`
  整句 words 全零命中时 frags（bigram）回退兜召回，`matched` 同样可能为
  `"cnfrag"`。

### 4.3 futures.bars 日频补 3 列（2026-12-23，MINOR）

- `cli.futures.bars(freq="d")` 返回行新增 `pre_close` / `change1` / `change2`
  三个字段（additive；日频 11→14 字段）。`change1=收盘价−昨结算价`、
  `change2=结算价−昨结算价`、单位均元；列序对齐 `cli.futures.daily`。
- **周期合同不变**：`freq="w"/"m"` 仍 8 字段；`_raw=True` 原始形态（`{sas, vals}`，
  vals 按 `$码` 顺序 11 列）与 `$FUT_*` 码族、`get()`/`snapshot()` 键集均不变。
- **缺失语义**：上游历史批次对缺失昨收/涨跌以 0 落库（哨兵），读侧一律消解为空值
  呈现、不透假 0；真 0（收/结算==昨结算）保留；周/月恒空。
- 未发版（随下一次 MINOR 发版统一出 CHANGELOG）。

### 4.4 futures.holding 扩 exchange/offset + SDK 排序（2026-12-23，MINOR）

- `cli.futures.holding(date, contract, limit, exchange, offset)` 新增
  `exchange`（交易所过滤，兼容 CFX/ZCE/SHF/GFE 别名归一）与 `offset`
  （offset 翻页，单页 ≤500）两个位置参数——**追加在 `limit` 之后**（additive；
  旧 3 位置调用 `(date, contract, limit)` 兼容不变，签名序与目录/服务端一致）。
  返回行新增 `exchange` 列（additive；9→10 列，列序 contract 后）。
- **历史深度**：2005-01 起全历史（受控回补 + 日更自动追加）；此前仅
  2026-11 下旬起日更档。memo 缓存键 v3→v4（按 (date, contract, exchange)
  过滤面缓存过滤后全量行，翻页切片命中缓存）。
- **排序合同**：给 `contract` 时服务端按 vol 降序（不变）；
  `exchange`/全市场保持上游顺序、SDK 侧对返回行做 (contract, vol) 稳定排序
  （查询路径禁大集合 SORTBY）。
- **缺失语义（如实登记）**：上游缺失值以 0.0 呈现（2026-11-24 NaN 打穿
  网关 JSON 的既定补偿，LIMITS §6）——本批未改该行为。
- 未发版（随下一次 MINOR 发版统一出 CHANGELOG）。

### 4.5 option.bars 扩 begin/end 区间 + exchange/pre_close 列 + 商品五所（2026-12-24，MINOR）

- `cli.option.bars(contract, limit, begin, end)` 新增 `begin`/`end` 区间参数
  （追加在 `limit` 之后、keyword 兼容——旧 2 位置调用 `(contract, limit)` 与
  3 位置调用不受影响）；区间命中 >1000 行受控报错（不静默截断，批 4 拍板）。
- 返回行新增 `pre_close` / `exchange` 两列（additive；清洗档字段透出）。
- 合约码后缀路由扩商品五所（.DCE/.CZCE/.SHF/.INE/.GFE）；商品日行情历史起点
  DCE 2017-03-31 / CZCE 2017-04-19 / SHFE 2018-09-21 / INE 2021-06-21 /
  GFEX 2022-12-26（Phase 0 实测）。
- `option.contracts` / `option.chain` 行新增合约静态字段（opt_code/exchange/
  opt_multiplier/s_month/list_price/last_edate/last_ddate/quote_unit/
  min_price_chg/exercise_type；additive，stored 主档全字段 100% 非空）。
- 未发版（随下一次 MINOR 发版统一出 CHANGELOG）。

### 4.6 门面 DataFrame attrs 时效键 + `empty_reason` 扩档（2026-12-26，MINOR）

- **`attrs` 新增时效三键**（additive，不改行表列）：门面行表（`cli.ns.method`
  返回的 DataFrame）`.attrs` 现带 `data_as_of`（最新数据日）、`stale_days`
  （距今天数）、`stale`（bool，超 7 天窗为 True）。判定与 MCP 信封
  `meta.data_freshness` 同源（`wmshare.contract.freshness_of`，窗口可用
  `WMSHARE_MCP_STALE_DAYS` 覆盖）；取不到截止日时不写任何键（不冒充判定结论）。
  影响面：零——`DataFrame.attrs` 不参与比较/序列化/`to_dict`。
- **`empty_reason` 取值扩档**（additive 取值，`no_data` 保留原义不改名）：
  现域为 `no_data`（默认）/ `not_applicable`（非支持市场）/ `stale`（有截止日
  但超窗）/ `fetch_error`（调用层已捕获的上游失败）。
  **`not_disclosed` / `zero` 两档不在此期输出**——需上游/服务端信号才能准确判定，
  客户端猜测即伪造归因（FIELD_CONVENTIONS §6.1）。待上游给信号后按本节追加取值。
- **`BatchResult` 分支补口**：多标的一次调用（`cli.call_batch` 面）此前既不写
  `empty_reason` 也不写时效键，本期补齐（与单标的行为一致）。
- 状态：生效（纯增量：新取值 + 新键；合法调用零变化、无需迁移）。

### 4.7 option.bars 单边 begin/end 由静默执行改为受控报错（2026-12-26，MINOR）

- `cli.option.bars(contract, limit, begin, end)`：只给 `begin` 或只给 `end`
  此前被服务端当**开区间**静默执行（`bkey != "" || ekey != ""` 即 `has_window`，
  单个条件各自生效），且该分支读 2,000 行（`WINDOW_READ_CAP`）再倒筛，
  而单次上限是 1,000 行（`MAX_BARS`）——读放大 2 倍。
- 目录 `deriv.option.yaml` 自 4.5 起即声明「begin 须与 end 成对」，但 SDK 与
  script 两侧都没实现——属**契约未兑现**。本期两侧同口径补齐：
  - SDK：`OptionApi.bars` 前置 `UsageError("begin 与 end 需同时提供", code="range")`
    （零 EC，范式同 `kline.bars`/`moneyflow.bars`）；
  - script：`sys/option/query.xs` 同步 `INT(...)` 受控报错（范式同
    `sys/futures/daily.xs:120-122`）。
- 影响面：仅传单边参数的调用（此前静默拿半个窗口的结果，语义模糊）；迁移：
  补上另一端参数，或删除该端改用 `limit`。
- 状态：生效（**行为修正**：仅错误路径，合法调用零变化、无需迁移）。

### 4.8 valuation.ev_bridge 一跳快照面新增（2026-12-30，MINOR 4.61.0）

- 新增核心接口 `cli.valuation.ev_bridge(symbol)`（底层目录函数
  `valuation.ev_bridge`，段二统一码 `$EV_MARKET/$NET_DEBT/$TARGET/$LEASE_LIAB/
  $RESTRICTED_CASH/$DILUTED_SHARES` 组合 MAP，script `42dec619`/`c99d696c`）。
- 纯增量：不动既有 `valuation.daily_basic*`/`hist_stats` 签名与行为，不动
  `$EV/$SETL/$WACC` 冻结链；缺档字段显式 `None`（cn/us 受限现金、us 租赁等
  无源字段，随上游扩行单回填后值域自然收敛）。
- 单位合同（2026-12-30 live 实证入档）：金额字段=**元非亿**——mv 为本币
  （hk=HKD 未折算），桥字段经 `$CR_CM` 折算（hk=CNY）；段二 5 码 desc 的
  「(亿)」历史误标同批改标 (元)（仅目录文案，值与口径零影响；
  `begin.xs:180` 早在 2026-11-04 就已记录同款前科）。
- 状态：生效（纯增量 + 纯目录文案修正；合法调用零变化、无需迁移）。

### 4.9 `futures.query_bars` 单边 begin/end 弃用（阶段一：warn，2026-12-30，MINOR 4.61.1）

- `futures.query_bars(sym, begin, end, limit, period)` 只给 `begin` 或只给
  `end` 的调用：行为从未声明过（现行为=开区间截半——只有 begin 时读
  「begin→最新」、只有 end 时读「最早→end」）。阶段一**零行为变更**：
  script `926d77da` 在缓存 miss 取数路径加 `ECHO` 弃用警示（transcript 可见，
  缓存命中不打防刷屏；**缓存键 `m_futures_bars:v2` 不 bump**——bump=全量
  缓存作废 EC 突增）。
- **Deprecated**：替代写法=`begin`/`end` 成对提供，或都不给（改用 `limit`）。
  移除版本=下一个 MAJOR（届时单边收紧为受控 400，范式同 §4.7 option.bars）。
- 已知消费方：winmale-v2 `futures-continuous`（`range.ts:43-49` 单边直传 →
  `RangePanel.tsx:61-62`）——**阶段二收紧的前置条件=v2 RangePanel 改两端必填**
  （另仓改造，届时单独排期）。
- 状态：生效（弃用窗口开启；行为不变、无需迁移）。

### 4.10 `indices.valuation` series/current 扩 `total_mv` 列（2026-12-31，MINOR）

- 纯增量（additive）：series 行与 current 各加 `total_mv` 键（成分股总市值
  合计，单位=元，cn 键口径；港美键=上市币种原币未折算，boundary 声明）。
  **语义分野（12-31 二修实证）**：series=**季末 as-of 真实历史**（`SUMS($MV)`
  帧内聚合，随季波动 66.1~68.6 万亿）；current=**实时快照**（`$ID_MV_LAST`，
  64.46 万亿）——两者差值=季末与现在的时间差，属正常。初版 series 误用
  `$ID_MV_LAST`（快照码历史帧恒当前值=假历史 12 季全等）已当会话修除，
  未出过发布。
- 既有键 pe/pb/dv 形状不变。暖缓存 schema v2→v4 两次 bump
  （script `4c02dc9f`→`fe74ad6a`）：首轮 cron 全量重建一次（gv_keys conf
  支持分批）。
- 已知消费方：indices.valuation 直接调用方（新增键 additive 无破坏）；
  港美 13 键随首夜 warm 重灌。换手率键=另派生码（$ID_TURNOVER 需口径决策，
  未随本批，另登记）。
- 状态：生效（4.63.0 起）。

### 4.11 `equity.query_buyback_detail` 无数据返回 `None`（原 `[]`，2026-12-31，MAJOR 级形态变更）

- **变更**：`cli.equity.query_buyback_detail(symbol)` 查无数据时返回 `None`，
  不再返回空数组 `[]`。有数据时不变（单行 `dict`）。
- **理由**：该面目录声明 `kind: object`，是**单实体快照**；INTERFACE_SPEC
  「三类唯一合法返回形态」规定单实体快照为 `dict`/标量、查无数据为 `None`
  （绝不伪装成空壳）。而 4.3.0 为免港股调用方 `len()` 崩加了 `[]` 兜底，
  使同一函数在 `dict`（有数据）/`list`（无数据）间**类型漂移**，调用方必须先
  判类型；且同一语义面的 `cli.call(...)` 与目录层一直返回 `None`——两条入口
  不同形，违背「同语义面同形」。同库 `kind=object` 公开面**共 62 个**（2026-12-31
  目录实测），本面在 4.65.0 前是**唯一**无数据返 `list` 的例外——其余为 `None`
  （多数）或统一信封 `{ok, as_of, data, meta}`（6 个组合面）。该事实由
  `test_object_faces_never_return_list_when_no_data` 按目录自动枚举锁定
  （当前打穿 61/62，唯一未覆盖是 `board.highlow`——上游拒绝，构造不出合法调用）。
- **迁移**：判空从 `if not rows:` 保持不变（`None` 与 `[]` 同义）；若代码对返回值
  做了 `len()`/列表推导/`rows[0]`，改为先取 dict：`d = cli.equity.query_buyback_detail(sym)`
  → `if d: ...`，字段直接 `d["repurchase_shares"]`。需要原始口径用
  `_raw=True`（一直返回 `None`，行为未变）。
- **影响面**：仅无数据分支（港股标的全量、A 股无回购明细的标的）。有数据分支
  零变化，无 EC 变化。已在 `docs/COMPATIBILITY.md` §3.4 例外条款下作为
  **数据正确性缺陷改正**处理，随下个 MAJOR 正式化（`[]` 从未是正确形态，
  不保留双形态弃用窗口——保留只会让类型漂移继续存在）。
- **门禁**：新增 `tests/test_return_shape_contract.py::test_object_faces_never_return_list_when_no_data`
  按目录自动枚举全部 `kind=object` 面，无数据返回 list 即红（新增面自动入闸，
  无白名单）；`test_buyback_detail_no_data_is_none_like_cli_call` 锁三入口同形。
- 状态：生效（4.65.0 起）。

## 5. 变更公告模板（写入 CHANGELOG 对应版本段）

```markdown
### Added
- `cli.ns.method(...)`：一句话能力 + 关键参数 + 返回形态。

### Changed
- 行为变更：<接口> 从 <旧> 改为 <新>；影响面 <谁>；迁移：<一行代码>。

### Deprecated
- `cli.ns.old(...)`：原因；替代 `cli.ns.new(...)`；计划在 x.(y+1).0 移除。

### Removed
- `cli.ns.gone(...)`：移除版本与迁移路径（MAJOR 段；重叠收缩例外按 §3.5 可在 MINOR）。
```

## 6. 改动检查清单

任何触及公开面的 PR 必须同时更新（缺一即被门禁拦截）：

1. 目录 yaml（`src/wmshare/_catalog/domains/*.yaml`）与 `units.yaml`（如涉及单位）；
2. 七个生成物：`docs/API.md`、`docs/fields.json`、`docs/openapi.json`、
   `docs/swagger.html`、`llms.txt`、`llms-full.txt`、`docs/INDICATORS.md`
   （`tools/gen_* --check` 校验，禁止手改）；
3. `CHANGELOG.md` 对应版本段（按第 5 节模板）；
4. 测试：新行为用例 + 旧行为回归（弃用窗口内两者都要过）；
5. `tools/check_version.py --check` 六处版本一致。

回滚策略：发布后发现问题，优先**补丁版**修复；无法补丁的破坏性回退按 MAJOR 处理，
并在 CHANGELOG 说明影响面与替代方案。
