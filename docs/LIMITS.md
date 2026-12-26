# 限制与配额

本文汇总 SDK 侧会主动拦你的硬限制、服务端配额语义与取数配方。目标是把「为什么被拦、
怎么绕」写在调用之前，而不是等报错。数值以代码常量为准（`tests/test_contract_docs.py`
校验本文与实现一致）。

## 1. 单次调用

| 限制 | 默认值 | 行为 | 突破方式 |
|---|---|---|---|
| 单次调用计费封顶 | **1,000,000 EC** | 2026-11-30 起服务端对单次请求的**实扣 EC** 封顶：执行与返回不受影响（结果完整、无新错误码），超出部分不计费；`cost_estimate` 的 `ec_hi` 反映工作量而非实扣，重活实扣以此为准 | 无需绕过——重活照跑、账单封顶；控制算力消耗另见 §4 |
| `Client(max_limit=500)` 单次行数/标的数 | **500** | 批量标的数超限抛 `LimitError(code="limit")`；注意这条通用熔断线**先于**域帽触发——kline 服务端帽是 1000，需要单页 >500 根时构造 `Client(max_limit=1000)` 对齐（4.9.0 起超限报错会附域级上限与区间分页入口引导） | `batch_all()` 自动分批；或构造时显式放开 |
| `moneyflow.query_bars` 服务端单次行数上限 | **500** | 2026-11-24 起 script `store_limit` 对超限**无条件拒绝**（背景：11-16 老客户端 `limit=10000` 全历史单笔 5.15M EC）；SDK 门面 `moneyflow.bars` 预先拦截并引导分页 | 更长历史走 `moneyflow.bars(begin=, end=)` 自动锚点分页（计费≈区间行数），或显式分段 n≤500 |
| `holdertrade.by_symbol` 服务端单次行数上限 | **200** | 服务端 `INT(文案)` 受控拒绝（HTTP 500 语义、文案可读、EC=0）；SDK `client._FACADE_LIMIT_CAPS` 已在门面先行拦下（201 起即抛 `LimitError(code="limit")`，零 EC），不留 200~500 漏检区间 | 更长历史用 `by_date()` 按公告日分段取；全市场当日扫描用 `by_date()` |
| `kline.query_bars` / `bonus.query_list` / `cbond.kline_window` / `cbond.query` 服务端单次上限 | **1000 / 500 / 1000 / 500** | 2026-11-24 起 script 侧对超限**无条件拒绝**（同 moneyflow 范式；`INT(文案)` 受控抛错，EC≈0）；SDK 门面先按 `max_limit` 拦截，服务端上限是兜底 | `kline.bars(begin=, end=)` 锚点分页；bonus 按年分段；cbond 减小 n/limit |
| `futures.holding` 单次行数上限 | **500**/页 | 单合约会员行实测最多 90（2026-11-23）；`exchange`/全市场保持上游顺序、SDK 对返回行做 (contract, vol) 稳定排序（查询路径禁大集合 SORTBY——单日 ~1 万行 SORTBY 成本过高）；全量取数走 `offset` 翻页（memo v4 过滤面缓存，翻页近零成本） | `offset` 翻页；单合约排名给 `contract`（服务端按成交量降序） |
| `futures.wsr` 单次行数上限 | **500**/页 | 仓库级仓单行；全市场单日 ~1,366 行、单品种 ~23 行（2026-12-23 实测）；仓库行无自然全序、保持上游仓库名序（不做排序）；`offset` 翻页取全量（memo v1 过滤面缓存） | `offset` 翻页；品种明细给 `symbol`、全所给 `exchange` |
| 区间查询行数上限 | **10,000**/片 | `kline.bars` 日 K 与 `moneyflow.bars` 区间自动锚点切片补齐（`kline.bars` 每片 ≤ `max_limit`；`moneyflow.bars` 每片 ≤ min(`max_limit`, 500)，覆盖 begin 即停，任意区间完整返回）；`dividend.history` 单次请求，超出显式报 `LimitError(code="range")` | 分红长区间：调大 `max_limit` 或收窄窗口 |
| 单一批次拼接票数告警 | **200** | 非原生路由接口逐票拼接 ≥200 票发 `UserWarning`（EC 随票数放大） | 用批量原生接口或 `batch_all()` 分批 |
| SDK 版本提示 | 最低支持 **1.22.2**（服务端可配） | 网关按 `X-WM-Client` 比对最新版（每 6h 从 PyPI 刷新）：落后挂 `X-WM-SDK-Upgrade` 响应头，SDK 转成一条 `RuntimeWarning`（同进程一次）；低于最低支持版另给 App 属主发站内通知 | `pip install -U wmshare`；`<1.22.2` 的大批逐票拼接会被 400 `LEGACY_SNAPSHOT_SPLICE_BLOCKED` 拦下（EC 0，正文带版本与升级命令） |
| 批量原生「准全市场」捷径阈值 | **2,000** | ≥2,000 票改传空数组（与服务端全市场扫描阈值对齐：≥2000 的数组清单上游本来就按全市场扫描计费，空参捷径另享按日 memo，复跑 ≈28 EC）；停牌/索引外标的缺席 → `BatchResult.truncated=True` | 缺席标的用小清单补拉（<2,000 票走逐票按量路径，含停牌行，≈58 EC/票） |
| `margin.universe` 服务端上限 | **5,000** 行 | 默认 `limit=None` = 全量（≈4,010 行） | 按需传 `limit` 降 EC |
| `board.highlow` 单次行数 | **100**/页（`size`） | SDK 门面预检 `LimitError(code="limit")`（零 EC）；`data.total` 全市场命中上限 **7,000**（服务端页表同帽）；`hi52w/lo52w`（52 周=250 日）不提供，SDK 前置 `UsageError(code="params")` 零 EC；一年量级用 `hi240/lo240`（240 交易日，满 240 根日K 才入榜） | `page` 递增翻页；240≠250 不冒充，250 日口径未立项（见 docs/BACKLOG） |
| `valuation.daily_basic` 返回窗口 | **1,500** 行（最新优先；XS 端 `DEFAULT_LIMIT`） | 2026-11-19 修复后实测：600519/000001 全量各回 **727 日**（2023-11-20 起，3y 全量可见）。背景：11-19 服务端发布波后 kernel 读面对 `limit≤0` 取 200 默认，曾使端点只回最新 ~200 交易日（11-19 午间发现，store 数据始终完好）；script `store_query` 包装层已把 ≤0 归一到 `DEFAULT_LIMIT`（commit `015032f2`，pipeline-5982）。计费按扫描行：floor ≈1,707 EC + ≈23 EC/日（估 `begin/end` 收窄，字段数几乎不加价） | 累积 >1,500 日（≈6 年）后更早区间**曾静默缺席**；**2.4.0 起**信封 `meta.window.truncated` 明示截断，SDK 按 `oldest_scanned` 自动向前翻页（上限 10 片 ≈15,000 交易日），跨窗口查询不再需要调用方手工拼接。可用范围可先查 [cli.valuation.daily_basic_coverage](API.md) |
| `statements.ops` 行数上限 | **200** 行/卡（上游缺省，`limit` 可调低） | rows **null=未披露或未过单位门（诚实空），勿当 0**；域未投影/无行返回 `{error: NO_ROWS}` 空态合同（不是异常）；domain 只认白名单（`statements.ops_domains()` 枚举，fin.*/未知域上游拒绝）；储量域 ops.reserves 单位污染面（601088/601899）整表 0 行见上游台账 | 成本 ≈7.2k~8.4k EC/卡（2026-12-05 实测）；先 ops_domains 枚举再点查 |
| `statements.coverage` 覆盖体检 | 26 域全量/票（无参数裁剪） | `has_data=false`=该股无此披露（诚实空态，**勿当故障/勿当 0**）——茅台 ops.reserves 空是「无矿区储量披露」非接口异常；`has_data_count=0`=该股无任何年报深研域投影；反查 domain→股票清单暂无接口（需上游物化，见 BACKLOG） | 成本 ≈1-3k EC/票冷、memo 热 1-20 EC（2026-12-09 实测 600519/600497）；动线=先 coverage 体检再 ops 点查，省对无披露域的空跑 |
| `gold.bars` / `gold.query_bars` 单次上限 | **2,000** 根 | 金交所现货日线（≈5,800 根全历史，2002 起）；超限在 script 侧归一到 2,000，不静默截断 | 更长区间用 `query_bars` 的 `begin=/end=` 分段（服务端 startTs/endTs 下推） |
| `kline.adj_factor` 成本 | **2× 同窗口** | 组合面：不复权与后复权各读一次 `kline.bars`（≈2×行数×60~75 EC 冷态），按 date 内积算 `hfq_close / nr_close` | 减小 `n`，或复跑（两次底层调用都走 kline 窗口缓存） |
| `index.bars` 源窗口 | **n×5（周）/ n×21（月）** 个交易日 | SDK 聚合面：先取这么多日线再重采样，留 20% 余量保证 n 根完整；单次不超过 `kline.MAX_QUERY_LIMIT=1000` | 长区间用 `begin=/end=`（复用 `kline.bars` 的锚点分页，不受单次上限约束） |

## 2. 批量与全市场

| 场景 | 推荐入口 | 请求数 | EC 量级 |
|---|---|---|---|
| 全市场快照（A 股 ≈5,691 家） | `cli.batch_all("kline.snapshot", codes)` | **1** 次（原生路由不分批） | 60~90 EC/票 |
| 逐票快照（<3 票或关闭原生路由） | `cli.kline.snapshot([...])` | 1 次/票 | ≈10,250 EC/票（首算含均线回看） |
| 历史行批量（如全市场日 K） | `cli.batch_iter(...)` 边取边落盘 | ⌈N/500⌉ 次 | 按行计（≈60~75 EC/行） |
| 跨市场 | **禁止混批** | — | 按市场分别建 `Client(market=...)`（A 股 12 批 + 港股 6 批 + 美股 11 批 = 29 次请求） |

`BatchResult` 判读：`requests` = 实际请求次数、`requested` = 请求标的数、
`truncated` = 结果是否缺标的、`errors`/`error_details` = 失败项（`retryable` 标记）。

## 3. 限流与重试

| 项 | 值 | 说明 |
|---|---|---|
| 服务端请求限流（按会员档） | **实时以开放平台会员权益页与公开价格接口为准**（https://open.winmale.com/benefits · `GET https://api.winmale.com/v1/public/pricing`） | 429 按请求次数计；批量/分批是唯一正解 |
| 客户端重试 | `retries=2`、`backoff=0.5s`、抖动 `0.1` | 仅对瞬时故障（连接/超时/5xx）重试 |
| `Retry-After` 上限 | `max_retry_after=10s` | 服务端给更长等待时按上限截断 |
| 配额耗尽 | 不重试 | `QuotaError`：换默认应用凭证 / 等周补 / 升级或充值 |
| 限流耗尽 | 停止并给续跑位置 | 报错含已完成标的数 + `codes[done:]` 切片 |

### 免注册试用（无凭证）

`Client.from_env()` 未配置凭证时走免注册访问：不申领、不落盘凭据，请求不带访问令牌，
由服务端按**来源网络**记账。与自有应用凭证的差别：

| 项 | 免注册访问 | 自有应用凭证 |
|---|---|---|
| 身份 | 无，按来源网络 | 每个应用独立 |
| 额度 | 全体免注册用户共享，不补满 | 应用自己的额度（周补 / 日顶） |
| 限流 | 按来源网络计，同一网络下多人共用 | 按应用计 |
| 被拒的 `code` | `ip_rate_limited`（网络频次到顶）、`pool_unavailable`（服务端暂停免注册额度）、`ip_banned`（网络被封禁）；共享额度用尽为配额码 | `rate_limited`；配额码 |

上表三个免注册拒绝码都是终态，SDK 不自动重试；报错消息给的是注册路径，不套用
「换默认应用 / 等周补」（池的普通限流与 5xx 仍照常退避重试）。`Client.auth_mode`（`"public_pool"` / `"credentials"`）判别当前方式；
`WMSHARE_DISABLE_ANON=1` 关闭回落（恢复「缺少凭证」报错）；`Client.anonymous()`
强制免注册（忽略已配置的凭证）。需要独立、稳定的额度请配置凭证。

### 会员档与额度体系（数字以平台为准）

**本节不复述配额数字。** 档位的周额度、日顶、限速与单次上限由后端
`membership_quota_profiles` 配置（种子在 `winmale/internal/conf/config.yaml`，
Mongo 集合可运行时覆盖，运营可调）——任何写死的表格都会过期。要准确数字，看：

- 本账号当前档位与用量 → [开放平台控制台](https://open.winmale.com/console)
- 各档配额、限速与计费口径（含免注册与自建应用） → [限速与 EC 配额](https://open.winmale.com/docs?key=rate-limits)
- 权益对比与开通 → [主站个人中心](https://winmale.com/profile)
- AppID 与凭证、默认应用与自建应用的差别 → [AppID 与凭证](https://open.winmale.com/docs?key=appkey)

三件容易搞混的事：

1. **默认应用 vs 自建应用**：登录即自动创建的 `wm_def_*` 额度随主站账号会员档、每周补满；
   控制台手动创建的 `wm_open_*` 是独立钱包，每周补到的目标额度远低于会员档。日常取数用
   默认应用。
2. **会员 ≠ 充 EC**：会员是每周自动补给（周期性），充 EC 是即时到账（一次性），两者
   相互独立、互不替代。额度不够先看升档是否够用，再考虑充值。
3. **三个钱包不互通**：投研 EC（`wm_def_*`）、开放与 Skill EC（`wm_open_*`）、模型额度
   是各自独立的余额；会员周补作用于投研钱包。

免注册访问额外受**单次算力上限**约束：重负载请求（长区间 K 线、全市场批量、深研附注等）
会被服务端按 `per_request_calc_limit` 拒绝，报错明确、不静默降级。轻量查询够用，重负载
请配置凭证。

## 4. EC 成本防护

| 项 | 值 | 说明 |
|---|---|---|
| 单次 EC 告警阈值 | **100,000** | `Client(ec_warn_threshold=...)` 可调；`None` 关闭。回补/深页负载建议显式调低（如 20,000）——K 线千根大页冷读 2.3万~7.2万 EC 低于默认线不会告警（2026-11-28/11-30 实测，见 GUIDE §5.5） |
| 成本预估 | `cli.cost_estimate(name, **params)` | 纯离线返回 `{ec_lo, ec_hi, model, note}`；无模型如实返回 `None` |
| 列投影 `_fields=` | **不降 EC** | EC 按服务端物化行计，投影只收窄返回体 |
| 原生批量 vs 逐票 | 批量原生便宜约两个数量级 | 列表 ≥3 票自动走原生路由（`native_batch=True` 默认）；具体数字用 `cli.cost_estimate` 先估 |
| 大结果集复跑 | **第二次起近乎免费** | 全量/市场级结果（如 `margin.universe` 全量）在服务端按**数据版本**缓存：同一批数据反复读取只物化一次，数据日更后自动换键重算。不需要预热任务，也不会读到旧档 |

## 5. 参数与形态

| 限制 | 说明 |
|---|---|
| 日期 | 统一 ISO `YYYY-MM-DD`（也接受 `YYYYMMDD` 与 `date`/`datetime`）；起止需成对 |
| 序列方向 | 全库升序（旧→新）；取最新值用 `[-1]`/`last()`，不要 `[0]` |
| 市场 | `Client(market=...)` 只接受 `cn`/`hk`/`us`；期货/转债/指数在 `cn` 下走专域 |
| `_fields` | list[str] 或逗号串；未知字段报 `UsageError(code="params")`；统一信封不参与投影 |
| 单位 | 默认基础单位（率=小数/额=元/量=股）；逃生口 `_units="native"` / `native=True` / `_raw=True` |

## 6. 已知口径/单位缺口（诚实登记）

以下为上游数据面现状，SDK 不承诺修复时点。调用方应以返回值为准，不要据未闭环字段外推。

> **审计口径对照（D1，2026-12-26 归档）**：下表「单位口径审计」行为**现行**口径
> （2026-12-17 尾批、新分类器）。历史快照 **2026-12-16**（旧分类器，260 接口/261 节）：
> `DECIMAL-RAW 210 / RAW-NOTED 394 / NO-DATA 86`——含 12-17 已根修的误报
> （FIX-PERCENT 4→0、CONFLICT 1→0 等），仅历史留档，机器可查版见
> `docs/unit_audit_summary.json` 的 superseded 段。两套数字**不同日期、不同分类器、
> 不同桶语义**，禁止混用对比。

| 面 | 缺口 | SDK 现有行为 | 调用方应做 |
|---|---|---|---|
| ~~`cli.etf.nav`~~ | ~~`net_asset` 实测约 9.49e18 元~~ **已闭环 2026-12-03**：根因是 SDK `apply_facade_units` 对期间 MAP（`{date, net_asset}`）二次换算（948.72 亿 → 9.49e18），非上游异常 | 已返回真实元值；`data.note` 置空分支保留作上游真异常兜底 | 正常使用；若仍见 `note` 说明上游确有量级问题 |
| 股本族长历史 | 全史重算后残余约 695 万行 pre-2022-11 尾巴；上游「流通股份」恒等于「总股份」，无逐日无限售源 | `total_mv = close × total_share` 行内恒等；`circ_mv == total_mv` | 2022-11 前的 `circ_mv` 不当真实自由流通市值使用 |
| 估值 PE band | 约 1,319 票 + 34,440 行 PE 快照永久缺档（上游 Mongo standalone 无 oplog，日志兜底不可行） | 缺值如实为缺，不补 0、不外推 | 这些票/行的长历史估值分位按缺值处理 |
| 单位口径审计 | `audit_units matrix` 快照（2026-12-17 尾批，覆盖 260 接口 / 261 节）：未定论 **3**（RAW-NOTED 2【质押笔数实测 1e9 量级与「笔数」语义差 6 个数量级、损益合计 1e4 量级万/元两说】+ NO-DATA 1【cbond.holders：prod/test 127119 等实测均空，上游未回补】）；find_by_url 实拍对真实 source_url 亦返 None（上游 URL 反查失效）按契约归 NIL 并记待上游修复；**WRONG-DECL=0**、OUT-OF-RANGE=0；其余 964 项判定收敛（旧标签 DECLARED-OK 922 + SCALAR 35【标量/布尔面属锚点豁免类】+ NIL 7）；守护面 185 个（units/ranges/checks 声明，4.43.0 合流后 181+4）。新分类器已拆成 `DECLARED` 与 `RANGE-CONSISTENT`：两者都只证明声明/量级自洽，不计独立口径核验 | 未声明字段按基础单位透传，不替调用方猜测 | 需要精确单位时读 `cat.metric()` 的声明 + `units.yaml` overrides，或用 `cli.call(..., _units="native")` / `cli.indicator.get(native=True)` 自判原始值 |
| CN 分钟历史 | 2026-12-08 起 seal 档带采样 OHLC；最近 5 个交易日缺 OHLC/缺口可回补；公开源长周期分钟（5/15/30/60m）最多 1023 根（详见 §5.5 与 `market.kline.yaml`） | `min_bars` seal 档单票单交易日一包；`min_bars_coarse` 超 1023 根截断 | 更长分钟历史与完整 OHLC 深度按缺值处理，不要当全史用 |
| `futures.holding` 上游缺失值 | 部分会员行的 vol/持仓在上游缺失（pandas NaN 落库）；读面以 **0.0** 呈现——2026-11-24 NaN 打穿网关 JSON 编码的既定补偿，缺失与真 0 在读面不可分 | 上游原值口径不改；缺失语义见 `market.futures.yaml` notes | 需要区分「缺报」与「真 0」的分析以原始库为准，或联系维护者 |
| HK/US 分钟历史 | 2026-12-08 前只有 seal 档（close + 累计量额，无 OHLC）；2026-12-08 起 seal 档带采样 OHLC，最近 5 个交易日缺 OHLC/缺口可回补（quality=exact/repaired） | `min_bars` 返回 seal 档（quality=sampled/sealed） | 更早档按无 OHLC 处理；当日盘中用 `min1` |
| 沪深港通南向三列 | `south_money`/`ggt_ss`/`ggt_sz` 2026-11-20 起 25 个交易日冻结 ±0.5% 窄带（北向同期正常波动、hsgt_identity 行不变量仍自洽）——疑上游停披露后转累计/慢变量口径，airflow 定性核查中（BACKLOG 轨道 R3） | 如实透传存储值，缺列 nil 不补 0；boundary 已声明疑点 | 定性前南向三列不当日度净买入用；北向成交总额口径不受影响 |
| 北交所日 K 深史 | 换码标的（2025-09-30 行情切码）：920 新码深史自 2023-12-29 起（挂牌段上游即缺）；旧码序列冻结于 2025-09-30 且 2024+ 存在量纲脏行（上游数据缺陷，BACKLOG 轨道 R4） | 量纲违例行抛 `DataError`（有意设计，`_raw=True` 逃生口）；boundary 已声明三边界 | 换码票一律用 canonical 新码；新码深史按 2023-12-29 起处理，挂牌段按缺值 |

以上缺口均在上游数据面；本仓只做声明与登记，不做无依据的修复承诺。

## 7. 常用配方

```python
# 先估后取：避免盲目打满配额
est = cli.cost_estimate("margin.universe", limit=500)
rows = cli.margin.universe(limit=500, _fields=["security_code", "exchange"])

# 按需取数：默认 n=120 够绝大多数分析；成本随根数线性放大（冷读 46~75 EC/根）
df = cli.kline.bars("600519", n=60)      # 近 60 根，而不是长区间/全历史
est = cli.cost_estimate("kline.query_at_anchor", sym="600519", limit=1000)
# ↑ 长区间/全史属高成本进阶：一只票全史数十万 EC、全市场全史属亿级——先估再取

# 全市场快照：一次请求，缺标的显式判断
res = cli.batch_all("kline.snapshot", codes)
missing = [c for c in codes if c not in res.results] if res.truncated else []

# 历史批量：边取边落盘，避免内存峰值
for part in cli.batch_iter("kline.query_bars", codes, batch_size=200):
    write(part.results)

# 日更只补增量：一根 ≈ 百级 EC；不要重拉大窗口（回补 vs 日更见 GUIDE §5.5）
cli.kline.last("600519")
cli.kline.bars("600519", begin="2026-11-27", end="2026-11-28")   # 缺口补齐
cli.kline.snapshot(codes)              # 批量（≥3 票自动原生路由）≈60~90 EC/票
```
