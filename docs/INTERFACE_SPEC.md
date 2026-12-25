# 接口设计规范（Interface Design & Quality Specification）

本文是 wmshare 对外数据接口的**完整设计与验收规范**，覆盖：接口建模与参数/返回/单位/自说明性、数据质量三核（正确性/完整性/及时性）、EC 消耗治理、全量与开放平台文档闭环、单接口六层闭环测试、以及上下游五层工程闭环与运维自动化。

文档分工与唯一真相源（SSOT）：

- 贡献流程与公开仓库内容规范见 [../CONTRIBUTING.md](../CONTRIBUTING.md)；
- 版本兼容与弃用承诺见 [COMPATIBILITY.md](COMPATIBILITY.md)；
- 硬限制与分页/批量/限流上限见 [LIMITS.md](LIMITS.md)；
- 数据集新鲜度阈值与更新日历见 [DATA_CALENDAR.md](DATA_CALENDAR.md)；
- 错误码全集见 [ERRORS.md](ERRORS.md)；
- 财报三表治理见 [STATEMENTS_GOVERNANCE.md](STATEMENTS_GOVERNANCE.md)；
- 代理视角门禁摘要与防坑清单见 [../AGENTS.md](../AGENTS.md)；
- 跨仓内部运维命令、调度注册、热重载与多源发布实操细则见内部 SSOT `~/INTERFACE_CLOSURE_SPEC.md` 及各仓库根 `AGENTS.md`。

### 规则分级与两条基础纪律

- **MUST（红线）**：强制遵守，优先由静态检查、单元测试或离线棘轮门禁机械拦截；
- **SHOULD（推荐）**：默认遵守，确需偏离须在 PR 与文档中留痕说明原因与补偿护栏；
- **MAY（可选）**：按场景裁量。

贯穿全文的两条基础纪律：

1. **数字基线不写进文档**：域数、函数数、接口数、示例数、工具数一律以测试内基线常量为准，本文只指明位置。静态写死必然漂移；示例打印计数应从目录动态读取。
2. **生成物一律重生成**：`docs/API.md`、`docs/fields.json`、`docs/api_pack.json`、`docs/openapi.json`、`docs/swagger.html`、`llms.txt`、`llms-full.txt`、`docs/INDICATORS.md`、`docs/indicators/`、`docs/ERRORS.md`、`docs/DATA_CALENDAR.md`、`docs/changelog.xml`、`src/wmshare/api/_generated.py`、`src/wmshare/_catalog/generated/*.json` 全部由 `tools/gen_*.py` / `tools/extract_*.py` 产出，严禁手改；完整门禁命令见 [../AGENTS.md](../AGENTS.md) 首节。

---

## 1. 准入原则与落地路线

### 1.1 先查已有能力，再建新接口（MUST，最高优先级）

动手设计或编写任何新接口/新指标前，必须先排查是否已有现成能力：

1. 用 `wmshare.load()` 的 `cat.search(...)` / `cat.function(...)` / `cat.metric(...)` 检索现有目录函数与指标码；
2. 检索上游脚本仓 `../script` 的 `sys/**` 与 `web_echo/**` 确认是否已有预计算序列或预热缓存。

只有确认**「没有」**或**「已有但口径/性能不可用」**（需给出实测证据并写入注释）时，才允许新建接口或重新计算。

### 1.2 一接口一业务语义一窄 Schema（MUST）

- **禁止将不同金融概念、不同频率、互不相交字段集的实体硬塞进同一个接口**。
  - *反例*：港股日频卖空成交（7 个日频成交额/股数/占比字段）与美股双周空头头寸（3 个结算日/空头股数/回补天数字段）混在同一方法下，导致同一方法在不同市场返回完全不同的列集合与频率语义。
- 跨市场复用同一接口的前提是**业务概念、频率形态与核心字段集高度同构**（如日 K 线 `kline.bars`、交易日历 `calendar.days`）；否则必须拆成语义独立的接口或在市场命名空间下显式分离。

### 1.3 三种落地形态

| 路线 | 适用场景 | 最小改动面 | 准入与原则 |
|---|---|---|---|
| **A 目录注册全量** | 新数据域，或上游已有函数首次进入 SDK 目录 | 第 5.1 节全量级联表 | 标准路径；凡可目录化的能力一律走 A |
| **B eval 组合门面** | 已有目录序列的跨接口组合暴露，不新增目录函数 | `src/wmshare/api/__init__.py`（`COMPOSITE_METHODS`）+ `docs/API.md`（同提交重生成）+ `tests/test_api.py` + `tests/test_live.py` | **护栏 6 准入**：仅当能力不在目录且无法直接经上游目录暴露时才用 B；数值口径类必须配本地守护（量级/不变量抛 `DataError`）与离线 + live 测试；待条件成熟迁回路线 A |
| **C 变体** | 新 MCP 一级直达工具 / 新 CLI 动词 | 见第 5.2 节 | 受工具数/枚举等值/预算约束 |

### 1.4 目录设计对标（MUST，2026-12-09 用户定谳）

新域立项与存量域重构，设计前先对**外部成熟目录**（分三类分层：口径变体族 / 薄切片 / 目录+枚举面）同业务类目，回答四件并留档（对标结论进接口评审记录或 `.internal` 对标笔记，公开文档零竞品名）：

1. **提供哪些接口**（粒度）：一行一期长表为主形态、行内期次自证列；附注/深加工类只做薄切片（目录面+少量专用结构化表），不做整册透传；
2. **接口名称**：域动词词典（§2.1）+ 口径变体后缀（PIT/最新/单季/TTM 思路）；
3. **接口参数**：标的标识统一；**期次显式**（区间或枚举）；披露/公告日独立成轨；
4. **返回内容**：逐接口字段级契约（api_pack fields），组合面与核心接口同合同。

形态显著偏离（如目录 id 泛化接口、无法单跳完成的组合）必须在评审记录写明理由，否则按 §1.5 处置。

### 1.5 退役判据与双暴露禁令（MUST）

- **重叠收缩常态化**：与既有接口功能完全重叠（返回字段相同、成本不省、examples 与生产用量均无独立用途证据）的门面，按 `docs/COMPATIBILITY.md` §3.5 经产品确认后在 MINOR 直接移除（SDK 留 removed 桩至下一 MAJOR）。
- **无用判据四证据**：字段超集检查、EC 对比、30 天生产用量（生产调用日志取证）、examples 引用。四证据齐备才可提名收缩，防误删低频高价值面。
- **双暴露禁令**：同一能力全库只能有一个用户面公开入口（`kline.bars` 内部化先例、`cli.statements.*` 同源双暴露已裁决收敛）；目录直调面与 friendly 门面重叠时，目录面以内部函数登记。
- **组合面可用性门槛（六条，不达标=补齐或按 §3.5 收缩）**：① `when_to_use` 是用户任务句而非机制描述；② 一跳可用（参数好填、有默认、无必填的内部枚举 id——必须时有枚举目录面配套）；③ 返回自解释且带期次锚点；④ 方法级示例（单行形态，payload 型入参面豁免、页级示例兜底）；⑤ 一键测试 payload 或显式豁免+理由；⑥ EC 成本模型登记（`estimate_cost` 覆盖，实测档位）。

### 1.6 缺省参数成本规则（MUST）

缺省路径成本不得超显式路径一个数量级；超限即把该参数必填化或砍掉兜底（`statements.notes` 缺省期候选点查合规、68 万兜底已砍；`backtest.run` begin 必填先例）。成本数字以 `estimate_cost` 实测档为准。

---

## 2. 接口设计规范

### 2.1 接口建模、命名与窄 Normalizer（MUST）

1. **命名与动词词典**：域内函数统一 `<domain>.<action>` 英文 `snake_case`，动词按业务形态保持全库一致：
   - 行情/时序序列：`bars`（多期序列）、`min1` / `min_bars`（分钟序列）、`last`（最新已收盘一条）、`live`（盘中实时快照）、`snapshot` / `snapshot_batch`（截面快照）；
   - 双视角事件查询：`by_symbol`（按单标的查历史事件）、`by_date`（按单交易日查全市场事件）；
   - 主档与目录：`list`（清单）、`search`（检索）、`profile` / `info`（档案）、`summary`（汇总）、`detail`（明细）、`history`（历史变动）、`coverage` / `periods`（覆盖面与可用期次）。
2. **严禁跨无关业务共用超级并集 `fmt_maps` 宽表（MUST）**：
   - 每个独立实体/接口必须拥有**专属窄 normalizer** 与**窄 `returns.shape`**。
   - *反例*：把 7 个无关业务族塞进同一个 38 列宽表映射，调用单个接口每行拖带 23–31 个恒 `null`/空串列——既污染 DataFrame、抬高序列化/EC 成本，又让全空壳错误通过字段集对账。
   - 合法的 `row_kind` 判别式只适用于**同一接口确实返回多种紧密关联子记录类型**的场景，且各行有效字段占比必须合理，不得沦为跨业务大杂烩。

### 2.2 参数设计（按数据特征 + 按需查询）

#### 五类数据模型的标准参数契约（MUST）

禁止只机械透传底层 `store.query(sym, limit)` 而不按真实消费场景设计参数。新增接口前先判定数据所属模型，按表核对参数集：

| 数据模型 | 典型场景 | 必备按需参数 | 边界与分页契约 |
|---|---|---|---|
| **时间序列型** | 日/分钟 K 线、资金流、估值历史、两融历史、宏观历史 | `symbol`（或 `code`）、`begin`、`end`、`limit`（以及按需 `freq`/`adjust`） | 日期统一 ISO `YYYY-MM-DD`，默认闭区间 `[begin, end]`；高频/多票宽表（如 `backtest.run`、`daily_basic_multi`）**`begin` 强制必填**，防无界回拉全史；超服务端单次上限走**服务端锚点分页**（`query_at_anchor` 模式 + 锚点不前移即抛 `LimitError`），禁止客户端估算行数砍请求 |
| **截面/快照/榜单型** | 全市场快照、龙虎榜、可转债日报、换手率榜、多票批量 | `trade_date`（缺省最新交易日）或 `symbols: list[str]`、筛选维（`market`/`board`/`category`）、排序与 `limit` / `top_n` | 多标的批量注明单次上限与自动分块（如 500 档，避开超线性悬崖）；禁止无界全表返回 |
| **事件/披露/公告型** | 分红、业绩预告/快报、公告、股东增减持、大宗交易、沽空 | 双视角对称：`by_symbol(symbol, begin, end, ...)` + `by_date(trade_date, ...)`；类别筛选 `category`/`form` + `limit` | 合法空串（如 `form=""` 表示全部类别）必须在校验与一键测试生成中显式放行，不得误判为无效参数 |
| **周期报告/明细面板型** | 财报三表、分部收入、机构持仓、13F、分券商盈利预测明细 | `symbol` + 核心业务筛选维（如 `fiscal_year`/`years`/`period`/`report_type`/`org_name`/`begin`/`end`）+ `limit` | **防止按行硬切撕裂业务块**：同一主体/同一券商包含多财年行时，必须提供按核心维度（如 `fiscal_year` 或 `org_name`）精确筛选的能力，并在文档写清 `limit` 按行还是按业务块截断 |
| **静态主档/目录型** | 股票名录、交易日历、期货品种、概念板块、基金档案 | 轻量过滤参数（`market`/`status`/`keyword`/`active_only`） | 支持按需过滤与缓存读，避免每次查单条都要拉整张目录 |

#### 参数一致性、Fail-Fast 与多市场路由铁律（MUST）

1. **命名契约**：按单标的查询首参必叫 `symbol`（多标的 `symbols`），指标/宏观码必叫 `code`，禁止暴露 `sym` / `stk`（`tests/test_interface_quality.py::test_symbol_naming_contract` 强制）。
2. **三层默认值单一源**：门面方法签名、目录 YAML `params[].default` 与上游脚本 `DEFAULT(...)` 三处默认值必须完全一致（反例：门面默认 `limit=20`，生成层传 `None` 落到脚本默认 `40`）。
3. **边界校验前置（Fail-Fast，零静默回落）**：
   - 客户端必须在发请求前校验 `1 <= limit <= max_limit`、`begin <= end`、合法 ISO 日期、合法枚举值、必填时间窗与支持市场，不合法直接抛 `UsageError`（0 EC）；
   - **禁止服务端将非法参数（如 `limit=0` / `limit=-1` / `limit > max_limit`）静默改回默认条数**；同时注意底层 `store.query(..., limit=0)` 默认走 200 行而非全历史，严禁把 `0` 当“不限条数”暴露给用户。
4. **逃生口与按需投影统一**：
   - 所有目录门面统一透传 `_raw=True`（跳过规范化与单位换算，唯一原始口径逃生口）、`_units="base" | "native"`（保留规范字段名取原生单位）与 `_fields=[...]`（客户端列投影，非法列名抛 `UsageError(code="params")`，文档注明不降服务端 EC）；
   - `_df` 参数已废除，严禁在新接口中重新引入。
5. **三市场对称标的归一与市场路由单一源**：
   - 标的归一在发请求与市场推断前统一完成，覆盖常见写法（A 股 6 位裸码去 `cn./sh./sz./bj.` 与 `.SH/.SZ/.BJ`；港股 5 位前导补零去 `hk./.HK`；美股大小写与 `.`/下划线口径一致）；
   - 市场解析优先级固定：`显式参数 market= > 标的形态推断（排除 index./industry./*.INDEX 等选择器键，不把它们误判为美股字母码） > 会话默认`；**形态推断优先于会话**（显式 hk/us 会话遇到形态明确的异地代码如 600519/AAPL 同样按形态路由，仅歧义形态/选择器/非 ASCII 回落会话）；解析结果必须同步传入单位层（防止港/美股或指数误按 A 股手→股乘 100）；
   - 目录 YAML 的 `markets` 声明即运行时数据面依据：调用单市场专属接口传入不支持市场标的时，前置返回**空结果 + 提示**（不发请求、不计 EC）：Python `warnings.warn` + `client.last_market_note`，MCP `meta.market_note`（`code="market_unsupported"`）；提示必须给出替代接口/市场，**禁止无提示的静默空表**；
   - **SDK 与 MCP 复用同一套市场推断与归一函数**，不得出现 SDK 自动推断成功而 MCP 报错的分裂行为。
6. **服务端脚本参数排雷**：
   - 服务端脚本参数名禁止撞平台预绑定变量（如 `industry`、`symbol`），不可改名的历史入口须做类型守卫；
   - 薄壳脚本转发参数全部用 `DEFAULT(...)` 兜底，并做「不传任何可选参数」直接调用验证。

### 2.3 返回值模式统一与序列方向（MUST）

#### 三类唯一合法返回形态

| 接口类别 | 默认返回形态 | 查无数据语义 | 底层 `cli.call` / 逃生口 |
|---|---|---|---|
| **行表 / 时间序列门面**（`cli.<ns>.<method>`） | `pandas.DataFrame`（经 `_out()` / `to_output_frame()` 收口）；多标的批量返回 `BatchResult`（`dict[symbol, DataFrame]`） | 空 `DataFrame`（不抛异常、不伪造全零行） | `cli.call` 返回规范化 `list[dict]`；`_raw=True` 返回原始行 |
| **组合 / 面板 / 诊断面**（`COMPOSITE_METHODS`） | 统一信封 `{"ok": bool, "as_of": str, "data": Any, "meta": dict}`（失败时 `data={}`）；MCP 线协议同形对齐 `{"ok", "as_of", "meta", "links", "data"?, "error"?}` | `ok=True` 配空容器 + `meta` 说明，或缓存冷态显式 `MEMO_MISS` | 不受 `_fields` 投影裁剪 |
| **单实体快照 / 标量查询** | `dict` / 标量（`int`/`float`/`str`/`bool`） | `None`（绝不伪装成 `0` 或空壳 dict） | `_raw=True` 返回原始对象 |

> **信封内载荷类型**：统一信封顶层恒为 dict（`ok/as_of/data/meta` 保持）；信封内**行表/长表**字段（`data`、`data.rows`、`data.series`、`data.points`、`data.deals`、`data.items`、`data.holdings` 等）统一为 `pandas.DataFrame`（`_out()`/`finalize_surface()` 收口）；`data.quotes`、评分 `score`、月度序列 `monthly`、事件/持仓明细对象等映射/结构化载荷维持 `dict`/`list[dict]`，但必须在 docstring/API 文档明示类型，不得让调用方猜。
>
> **DataFrame 兼容边界**：DataFrame 由 `wmshare.contract.CompatDataFrame` 承接，常用旧行访问 `rows[0]` / `rows[-1]` / `rows[0]["field"]` 继续可用，且 `isinstance(x, pandas.DataFrame)` 与 pandas API 不变；列表遍历、拼接、整体相等和直接 `json.dumps` 不伪装——迁移到 `.to_dict("records")`、`.iloc` 或 SDK/MCP/CLI 的 wire 序列化。生成层与 friendly 同语义面共用 `wmshare.contract.SURFACES[].build` 构造器（friendly 与生成层两条入口形态由构造保证一致，如 `index.trend` 与 `indices.trend`）；无法兼容承接的面显式登记 `table`/`legacy`/`map`（如实声明、不改型）；新增信封/行表面必须在 `wmshare.contract.SURFACES` 登记路径契约（indices/income/bonus/rptdom 四生成 namespace 由 `test_generated_legacy_namespaces_fully_registered` 强制全覆盖），消费层（MCP/CLI/export）使用同一 `ROW_TABLE_KEYS` 解包。

#### 空值、方向与 Schema 契约

1. **空值语义铁律（`nil-not-zero`）**：源未披露、不适用、停牌缺失或上游脏极值（如比率 >100% 脏点）一律输出 `null`/`None`；`NaN`/`Inf` 在服务端序列化前用 `ISNAN` 归一为 `null`（防网关 BSON NaN 返回 200 空包）；**严禁补 `0` 伪装有效数据**。业务上合法全零的列（如未发生赎回的计数）须在审计台账中逐个登记。反向同理：**上游 ETL 兜 0.0 哨兵**（源缺失被写层兜成 0.0，与真 0 在库中不可分）必须在读侧消解为空值——不可能为 0 的价列 `>0` 才出值、带基准的差值列以「基准>0 且对侧非空」为前提、真 0（业务恰为零）保留；哨兵存量与守卫口径在接口 notes 如实声明（先例 `futures.bars` 的 pre_close/change1/change2，2026-12-23）。
2. **序列方向铁律**：
   - 时间序列门面默认 **date 升序（旧→新）**。若服务端返回降序，门面必须在 `_out()` 前调用 `_sort_rows_by_date()` 排序并配单元测试，不可仅靠 docstring 承诺；
   - 榜单、排名、最新事件/公告列表按业务自然序（如降序或最新在前），必须在 docstring 与目录说明中显式写明排序键与方向；
   - 服务端原语方向须与调用方一致（如 `indices.trend` 的 `base`/`med` 为新→旧，取当前值用 `points[0]`）；
   - 样本截断遵循 `tools/gen_api_docs.py::_sample_slice`：有日期键且严格升序取尾部（最新），排名/新→旧/全同日期/无日期取头部（防样本与新鲜度审计误抓最旧期或全零行）。
3. **固定字段面 vs 合法动态键面**：
   - 固定行表必须完整声明 `returns.fields`；
   - 仅当返回对象的键名本质上随公司科目、标的列表或指标码动态变化时（已知动态键面：`kline.query_last_live_many`、`kline.snapshot_batch.values`、`macro.query.series`、`dividend.calendar.stocks`、`indices.trend.pct`、`income.rating_rows.facets_industries`、`segments.query_region.*`、`cbond.card.*`、`valuation.daily_basic_multi.meta.per_symbol`），才只声明容器键（`object`/`array`）并在 `cn` 中注明「键随…变化」，禁止为刷字段覆盖率硬编固定字段。

### 2.4 单位与币种统一（`units.yaml`）（MUST）

1. **全库默认基础单位铁律**：
   - **率 / 涨跌幅 / 占比 / 换手率 / 股息率 = 小数**（`0.05` 表示 `5%`，不是 `5.0`）；
   - **金额 / 市值 / 价格 / 每股指标 = 原报告币种元**（不是万元、亿元、百万元、分或仙）；
   - **股数 / 成交量 = 股**（A 股手→股 `×100`；指数点位成交量与港/美股不乘 100）。
2. **禁止同行混存多套量纲或暗含跨币种**：
   - 同一行内的金额与每股字段必须统一换算到原报告币种的 `1` 单位（反例：同行混存百万披露币的 `net_profit`、分/仙的 `eps`/`dps`、`1` 披露币的 `nav` 与恒为港元的 `target_price`）；
   - 若某行确实包含与主报告币种不同的字段（如 `currency="CNY"` 但目标价恒为 `"HKD"`），**必须拆出独立币种列**（如 `target_price_currency`），禁止用单一 `currency` 列误导全行；
   - 外汇等按“每 100 外币”报价的原始源，换算层必须统一折算为“每 1 外币”，防止错 100 倍；
   - 上游 ETL 解析中文金额单位时，必须同时覆盖 `元`/`万`/`亿` 全量纲并配单测（禁止硬剥 `"万"` 导致遇 `"亿"` 静默变 `NaN`）。
3. **单位台账即运行时契约**：
   - 偏离基础单位的指标码必须登记 `src/wmshare/_catalog/units.yaml` 的 `overrides`（`base_unit`/`native_unit`/`note`）并视需要配 `invariants` 锚点，由 `units.py::ledger_convert` 运行时消费；
   - 门面级换算登记 `units.yaml` 的 `facades` 段（`apply_facade_units` 仅对 `CONVERSIONS` 中的 `percent`/`yi_yuan`/`lot` 做运行时换算，只读审计 token 如 `price`/`zhang`/`money`/`text` 不触发换算）；
   - 严禁在新增接口中引入“部分字段百分数、部分字段小数”的量纲混存；存量问题经 `python3 tools/validate_units.py` 与 `python3 -m tools.audit_units drift --strict` / `matrix` 持续清零。

### 2.5 数据自说明性（MUST）

1. **字段语义自明**：统一英文 `snake_case` 与标准语义后缀（日期 `date`/`trade_date`/`report_date`/`publish_date`，金额 `*_amt`/`amount`，比率 `*_ratio`/`*_rate`/`pct_chg`，股数 `*_shares`/`volume`，数量 `*_cnt`，布尔 `is_*`）；禁止裸数字魔数（如 `1/2/3` 代表评级或方向），必须映射为可读字符串枚举或配明确说明；多口径/多币种行必带判别列（`currency`/`market`/`report_type`/`row_kind`）。
2. **响应级元数据自明**：
   - 组合面与 MCP 线协议信封必须带 `as_of`（业务截止日）、`meta.source_rev`（目录版本锚点）、`meta.data_freshness`（`live`/`stale`/`unknown`）与 `meta.data_as_of`/`data_age_days`；
   - 任何异常降级（`MEMO_MISS`、上游字段超量级置空、部分标的失败 `BatchResult.errors`）必须在 `meta` 或 `note` 中显式标注，禁止静默返回空或错误默认值。
3. **单一来源机器自省**：
   - 每个公开字段在域 YAML 中声明中文名 `cn`、类型 `type`、单位 `unit`、可空性 `optional`、值域 `range` 与检查器 `checks`，统一驱动 `wmshare.load()`、`docs/fields.json`、`docs/api_pack.json`、`docs/openapi.json`（含 `guard_manifest()`）与开放平台字段表；
   - **MCP `outputSchema` 跨 Python 版本兼容**：包装工具函数须显式构造 `__signature__` + `eval_str=True`；在 `from __future__ import annotations` 下采用函数式 `TypedDict`（避免类体 `ForwardRef` 破坏 schema 生成），确保 AI 客户端能读到完整字段级结构。

---

## 3. 数据质量三核（正确性 / 完整性 / 及时性）

新增或修改接口上线前，必须逐项完成「正确性、完整性、及时性」三核并留存验证证据。

### 3.1 正确性核对（Correctness，MUST）

1. **外部权威基准抽样对拍**：选取 **3–5 个典型标的**（覆盖大盘蓝筹、高价股/负值/ST/退市、跨市场 CN/HK/US 及 CNY/HKD/USD 多币种），与交易所原始公告、财报或官方行情逐字段核对。
2. **域内逻辑与跨接口不变量**：
   - 量价恒等：`amount ≈ close * volume`（`volume_amount` 检查器，防手/股/万元错位）；
   - 市值不变量：`circ_mv <= total_mv`；
   - 涨跌幅一致性：`diffp_ratio` 与前收/收盘自洽；
   - 财报聚合对账：合成口径与报表披露合计误差 `|hXX - XX| / |XX| < 0.5%`；
   - 跨接口口径一致：同一指标在快照、历史序列、选股器与组合面中语义一致，若口径不同（如分红 TTM vs 单次事件）必须以不同方法名/字段名显式区分；
   - 多市场判别式：交易日历类接口须取“同一自然日一市场开市、另一市场休市”的日期互验，确认绝不回落到 A 股日历。
3. **空值与缓存版本纪律**：
   - 严格执行 `nil-not-zero`，核对不存在把未披露/缺失值填 `0` 的列；
   - **任何映射逻辑、字段增删或口径语义变更，必须同步升级缓存键版本号（如 `v1→v2`）**，防止线上继续吐出修改前的旧错值。哨兵消解（§2.3 铁律 1 反向子句）与字段新增同属映射逻辑变更，必须与缓存键 bump 同批落地（先例 `m_futures_bars:v1→v2`，2026-12-23）。
4. **类型与值域守护闭环**：
   - 实拍样本字段的运行时值类型必须与域 YAML 声明的 `type` 完全一致（防 `fiscal_year: string` 实返 `int` 类漂移，由 `tests/test_sample_data_quality.py` 拦截）；
   - 域 YAML 的 `ranges` 必须基于全市场实测分布设定（覆盖美股高价股、负值、极值），`percent` 类型必配 `ranges`，绝不拍脑袋猜界。

### 3.2 完整性核对（Completeness，MUST）

1. **列完整（G6 双向对账）**：
   - 实拍样本运行时键集与目录声明 `returns.fields` 双向一致：零新增幻影字段（声明有、实际无）、零新增漏列字段（实际有、声明无）、非 `optional` 守护字段缺失率 **0%**（`tests/test_field_contract_reconciliation.py` 强制）；
   - 上游脚本注解不等于完整合同，字段集以实际 `fmt_*` 映射输出与新鲜实拍样本的交集为准；
   - **零全空壳行与零新增宽表污染**：非空样本中不得出现全 `null`/全空串行，不得新增恒空列超过 50% 的宽表（`tests/test_sample_data_quality.py` 强制）。
2. **标的与市场覆盖完整**：
   - 覆盖率校验必须使用**精确业务分母**（如两融标的用两融全集而非全市场 A 股数），严防过滤条件误杀（如港股 USD 报账蓝筹、科创/北交/美股 ADR）；
   - 多市场接口必须逐市场验证可用性与覆盖度。
3. **时间连续、写时去重与真实日期**：
   - 对比对应市场交易日历检查历史连续性，无非预期日期空洞；
   - 历史全量回补必须处理上游单次行数帽（分页翻页 + 唯一键去重），避免静默截断或重复堆积；
   - **快照类采集必须按业务主键覆盖写（写时去重）**，滚动窗口抓取必须在入库/清洗层按业务主键去重并保护历史不可变列（如历史收盘价），**严禁把去重推给读路径的有界扫描窗口导致静默截断**；
   - **缺失业务日期一律置 `null` 或触发告警，严禁填充 `today()` 伪造最新日期**；
   - 同一业务块中仅首行附带的块级属性（如券商研报的评级与目标价），须在解析层明确向下关联或独立建表，避免后续行半截为空。

### 3.3 及时性核对（Timeliness / Freshness，MUST）

1. **按语义分档定义新鲜度 SLA**（禁止用单一自然日阈值一刀切）：
   - `REALTIME / DAILY`（日频/盘中行情、资金流、两融、龙虎榜、可转债等）：按交易日 T+0 / T+1 约定就绪时刻验收；
   - `EVENT`（分红、业绩预告、公告、增减持、研报）：最近事件发生日久远不等于管道滞后，按管道采集健康度与事件披露日核查；
   - `QUARTERLY / SEMIANNUAL / ANNUAL`（财报、13F、机构持仓、分部）：按财报季披露窗口验收；
   - `STATIC`（静态档案、公司名录）：按主档同步周期验收；
   - `PARAM_DRIVEN / HIST`（由请求参数指定日期/合约/历史回测）：不按样本内日期判管道滞后。
2. **防新鲜度审计失明（MUST）**：
   - 新鲜度日期抽取必须取**数据产生/披露/交易/抓取时间**（如 `trade_date`、`publish_date`、`as_of`、`UpdatedAt`），**显式排除前瞻目标年份与未来到期日**（如 `fiscal_year`、`maturity_date`、`expiry_date`），防止 `fiscal_year=2028` 被误判为 `FUTURE` 而掩盖真实滞后；
   - 任何定时任务启用或恢复为日更调度时，必须同步核销监控配置中的暂停/超长阈值豁免，防止告警被长期静默。
3. **SLA 与对外承诺同源**：
   - 上游监控配置注册新鲜度阈值（`update_frequency` / `staleness_days` / `warn_days` / `priority`）→ 通过 `python3 tools/gen_data_calendar.py` 生成 `docs/DATA_CALENDAR.md`（内容 sha256 锚点防漂移）；
   - 滚动保留窗口类接口（如分钟线），对外承诺文案与内部保留窗/读缓存 TTL 保持一致，优先使用中性承诺口径避免硬编码具体天数产生漂移；
   - 盘中实时指标与盘后物化快照走双路径（防盘中看隔夜数据）；休市日时点异常先入「待观察」台账，待下一交易日复核后再决定是否调整契约。

---

## 4. EC 消耗治理与成本分级

### 4.1 成本分级与设计评审门槛（SHOULD / MUST）

| 成本档位（单次冷调实测） | 典型形态 | 设计与评审要求 |
|---|---|---|
| **低耗（≤ 5,000 EC）** | 单票点查、单票短窗口、预热缓存命中 | 常规验收，实测落档 `estimate_cost` |
| **中耗（5,000 – 50,000 EC）** | 单票中长序列、单日小范围截面 | 核查是否已上 fast mapper 与指纹缓存；在 docstring/文档提示窗口大小 |
| **高耗（50,000 – 200,000 EC）** | 全市场快照、大窗口多票宽表 | **MUST 评审**：是否必须强制必填 `begin` / 缩小默认 `limit` / 上定时物化缓存 / 拆接口；触发客户端 `ec_warn_threshold`（默认 `100,000`）提醒 |
| **红线（> 200,000 EC 或触发 1M 封顶）** | 无界全史、未分块全市场扫描、未优化 O(n²) 循环 | **MUST 阻断上线**：必须重构为物化三件套、索引下推、`slice+merge` 分片或服务端锚点分页（MCP 默认单次预算硬顶 `WMSHARE_MCP_MAX_EC = 200,000`，网关单次计费封顶 `1,000,000`） |

### 4.2 服务端 EC 防爆铁律（MUST）

1. **能力对标优先于客户端投机砍量**：禁止在客户端靠估算行数削减请求量换 EC；缺页统一走服务端锚点窗口分页。
2. **显式缓存键，禁止启发式猜 owner**：
   - 缓存键必须由调用上下文**显式传入 `(domain, surface, symbol/scope, data_version_or_hash)`**，带版本号 `m_<ns>_<surface>:v<N>:<...>`，映射或语义变更必升版本号；
   - **禁止靠猜行内英文字段提取 owner**（反例：中文行全落 `"anon"` 导致跨票串号），同时避免仅凭首末两行指纹漏判中间行更新；空集与单对象不缓存。
3. **优化统一走既有两件套范式**：
   - 取数侧：优先用 **1 行探针**（显式 `order="-samplingTs"`，不用行为异常的 `store.latest`）获取数据版本键再查 `memo`，未命中再拉全量；
   - 规范化侧：单遍 fast mapper（每行字段只读一次）+ 窄表结果缓存（因 `CONOF` 逐行求值往往比取数贵两个数量级，冷热都要优化）。
4. **禁用高危 O(n²) 与查询期重排序**：
   - 禁止逐行 `arr.append` 构造数组/下标（O(n²) 按元素复制计费），一律改 `CONOF(KEYS(rows), ...)` 向量化；
   - `n >= 1000` 禁止在查询路径使用 `SORTBY`/`SORTON`（每次比较重算键 2 次），改用索引服务端 `order` 下推或物化期 `TOPK`；
   - 跨集合关联必须先建 O(1) 哈希索引，禁止多层嵌套循环笛卡尔积扫描；
   - 大批量多标的查询按 500 一档分块，避开超线性悬崖。
5. **热页/全市场聚合必须配齐物化三件套**：定时物化种子配置 + 已导入生产并触发验收 + 缓存未命中显式返回 `MEMO_MISS`（禁止在用户请求中现场全量重算兜底）；单次超 1M EC 或 5 分钟拆 `slice` + `merge` 错峰任务；物化脚本带版本幂等守卫，TTL ≥ 2× 物化间隔。

### 4.3 成本实测与防误烧纪律（MUST）

1. **逐行路径任何改动（含修 bug）必须改前/改后重量 EC/行**，冷热端到端实测（`memo` 命中不代表首次冷调便宜）。
2. **先生产 probe 实测再写 `estimate_cost`**：在 `src/wmshare/client.py::estimate_cost` 新增分支并在 `note` 注明实测日期；无实测模型一律如实返回 `ec_lo=ec_hi=None`，严禁拍脑袋编造 `cache_hit`。同步将典型场景登记入 `tools/audit_ec.py` 的 `PANEL` / `HEAVY_PANEL`。
3. **明示 `cli.call` 直调风险**：底层直调绕过门面默认值、必填窗口预检与 `estimate_cost`，须在目录文档提示优先走友好门面。
4. **批处理与样本拍摄防爆**：任何批处理/重拍工具加新旗标，必须先用 2–3 个接口试跑核对选集后再放量；`tools/generate_api_pack_samples.py --reshoot` **必须与 `--only` 配对使用**，防止无过滤全量重拍烧毁百万 EC。

---

## 5. 文档齐备与开放平台闭环

### 5.1 路线 A：目录注册全量级联表

| # | 层 | 文件 / 命令 | 关键要求 |
|---|---|---|---|
| 1 | 目录源 | `src/wmshare/_catalog/domains/<域>.yaml` | 过 `domain.schema.json`；`units`/`ranges`/`checks` 至少一项非空；`markets`/`type`/`ranges` 实测齐备；禁止 YAML 重复键；**域 `version` 须 bump** |
| 2 | 单位台账 | `src/wmshare/_catalog/units.yaml` | 偏离基础单位的指标/门面须登记并通过 `validate_units.py` |
| 3 | 目录生成物 | `python3 tools/extract_from_scripts.py` + `extract_metric_taxonomy.py` | 重生成 `_catalog/generated/{inventory,metrics,metric_taxonomy}.json`，禁止手改；上游新增内部 helper 须登记 `validate_catalog.py::INTERNAL_HELPERS` |
| 4 | 类型化门面 | `python3 tools/gen_typed_api.py` | 生成 `src/wmshare/api/_generated.py` |
| 5 | 友好门面 | `src/wmshare/api/__init__.py` | 登记 `FRIENDLY_INDEX` + `DOC_META` + docstring（含 `:param` 与场景正文）+ 统一透传 `_raw/_units/_fields` |
| 6 | 客户端 | `src/wmshare/client.py` | 薄路由 + 参数 Fail-Fast 校验 + `estimate_cost` 实测分支；新错误码同提交登记 `tools/gen_errors.py::MEANINGS` |
| 7 | 离线夹具 | `tests/replay_client.py` | 新门面/改签名必须同形同向对齐；未拍摄面显式抛 `UsageError(code="replay_unsupported")` |
| 8 | MCP 层 | `src/wmshare/mcp/apis.py`（及按需 `tools.py`/`server.py`/`constants.py`） | 路由 + description（能力与实测 EC 档位）+ 可执行示例（禁 `<REQUIRED>`）；action 枚举与门面反射严格等值 |
| 9 | 实拍样本 | `python3 tools/generate_api_pack_samples.py --only <ns.method>` | 实拍写入 `docs/api_pack_samples.json`（市场路由精确、`result=None` 如实落盘、切片方向符合 `_sample_slice`） |
| 10 | 全量文档生成物 | `gen_api_docs` / `gen_openapi` / `gen_indicators` / `gen_llms` / `gen_errors` / `gen_data_calendar` / `gen_changelog_feed` | 生成 `API.md`、`fields.json`、`api_pack.json`、`openapi.json`、`swagger.html`、`INDICATORS.md`、`indicators/`、`llms*.txt`、`ERRORS.md`、`DATA_CALENDAR.md`、`changelog.xml` |
| 11 | 手写文档与示例 | `README.md`、`docs/{README,AI,GUIDE,LIMITS,SOLUTIONS}.md`、`src/wmshare/skills/wmshare/SKILL.md`、`examples/NN_主题.py` + `examples/README.md` | 计数级联、硬限制更新、示例四行元信息 + `main(cli=None)` + `NaN` 渲染安全 |
| 12 | 测试与基线 | `test_api` / `test_catalog` / `test_guard_baseline` / `test_audit_drift` / `test_mcp_*` / `test_field_contract_reconciliation` / `test_sample_data_quality` / `test_live` / `test_live_coverage` | 同步基线、补足语义断言与 live 冒烟 |
| 13 | 开放平台同步 | 开放平台仓库 `pnpm gen:api-docs` + `pnpm sync:skillhub-install` | 同步 `src/data/apiDocs.json`、站点计数、验证一键运行并按 `test → prod` 发布 |
| 14 | 变更登记 | `docs/BACKLOG.md`、`CHANGELOG.md`、目录 `upstream_rev` 锚点 | `[Unreleased]` 恒空；上游未推前不得先推本仓 |

### 5.2 路线 C 变体要点

- **MCP 直达工具**：一级工具数焊死在 `len(TOOL_NAMES)`（`tests/test_mcp_server.py`）；README 工具计数与 status caps 断言在 `tests/test_mcp_apis.py`；工具 action 枚举与 friendly 门面反射严格等值（`tests/test_mcp_tools_matrix.py`）；同步重生成 `llms*.txt`。
- **CLI 动词**：更新 `pyproject.toml` entry point + README 命令行节（受行数预算约束）+ `server.json`；argparse 子 parser 与顶层共享 namespace，子层布尔旗标必须显式 `default=SUPPRESS`（防止静默覆写顶层参数走错客户端）。

### 5.3 目录 YAML 字段与内部命名空间收敛

schema 见 [../src/wmshare/_catalog/schema/domain.schema.json](../src/wmshare/_catalog/schema/domain.schema.json)，一域一文件：

| 字段 | 规则 |
|---|---|
| `layer` | `L0`=原始行表 / `L1`=规范化辅助层（`fmt_*` 等，默认 `internal: true`） |
| `internal` | `true` 不进门面直达；定时物化脚本必须标 `internal: true` 或登记 `INTERNAL_HELPERS` |
| `markets` | 显式声明支持市场（`cn`/`hk`/`us`），作为文档与运行时市场守卫依据 |
| `checks` | 量纲检查器 id（`volume_amount`/`date_iso`/`diffp_ratio` 等），引用未注册 id 即报错 |
| `ranges` | 字段量级界 `[min, max]`，须来自实测分布；`percent` 类必配 `ranges` |
| `units` / `unit` | 偏离基础单位须同步登记 `units.yaml` |
| `normalize_with` | 指向专属窄 L1 规范化函数；声明漂移由 `python3 -m tools.audit_units drift --strict` 拦截 |
| `params` / `returns` | `returns` 声明窄字段表（字段级返回表只增不减 `FIELD_TABLE_MIN`）；`type` 必须与运行时实测类型一致 |
| `example` | 可 AST 绑定真实签名的可执行示例（禁省略号、MCP 侧禁 `<REQUIRED>`） |
| `when_to_use` | **场景锚点（MUST，2026-12-04 起；`validate_doc_spec` 对 docs_visible 硬 FAIL：<3 条即红）**：3-8 条高频自然语言问法，回答「用户问什么时该用这个接口」。面向 AI 检索与开放平台导购；与 `notes`（坑位/限制）语义分离，**勿混写**。流向 `fields.json` / `api_pack.json` / `API.md`（不进 llms-full——问法属检索面；llms-full 12-10 减负后余量 ≈80KB，见 BACKLOG「llms-full 体积余量」节） |
| `boundary` | **边界一句话（MUST；同上硬 FAIL）**：`「别用这个，用那个」`——指向应改用的接口名或说明不适用场景。流向同上四处 + llms-full（一行摘要） |
| `coverage_start` | **覆盖起点（4.27.0，写了必须合法）**：`{date: YYYY-MM-DD｜null, note}`，回答「我这个日期查得到吗」。`date=null` 须在 `note` 写明源头为何无稳定起点。流向 `API.md`（「覆盖起点」行）与 `api_pack.json`。见 `FIELD_CONVENTIONS.md` §5.1 |

- **防编造与防重复键**：`tools/validate_catalog.py` 与 `tools/validate_units.py` 强制禁止 YAML 重复键，并校验 `functions[].name` 全部可回溯至 `inventory.json` 且反向差集与 `INTERNAL_HELPERS` 严格一致。
- **内部命名空间收敛**：隐藏命名空间由 `catalog.py::INTERNAL_CATALOG_NS` 单一常量驱动，统一拦截四处出口（`catalog.search`、`Client.__getattr__` 在 `_Namespace` 兜底之前、`_Api.__getattr__`、MCP 合约/资源与搜索），并核查开放平台发现索引与技能安装文档不外泄内部原语。

### 5.4 Docstring 合同与开放平台文档闭环（MUST）

`tools/gen_api_docs.py` 将门面方法 docstring 首行取为 `desc`，正文段落经 `_doc_paragraphs` 取为开放平台场景介绍 `intro`，`:param` 行取为结构化参数说明：

1. **Docstring 写作约束**：
   - `intro` 结构：使用场景 → 取数姿势（与兄弟接口分工）→ 限制/单位/成本口径（1–3 段，成页接口不得为空）；
   - 事实纪律：只写目录合同、`LIMITS.md` 与实测确认的口径，不确定宁缺毋编；
   - 格式约束：79 列硬换行，行内代码用 reST 双反引号（`` ``code`` ``），少量 `**加粗**` 与 `- ` 条目允许，不在加粗内嵌代码，不用 Markdown 链接/表格；
   - `:param` 合同：不得截断，写清 `None` 哨兵语义；`docs/api_pack.json` 必须满足**参数 D 档 = 0** 且 **`returns.desc` 零内部形态前缀泄漏**（`ARR · `/`MAP · `/`标量 · `/`数值 · `，由 `tests/test_interface_quality.py` 强制）。
2. **文档物料三同源门禁（MUST）**：
   - **docstring 示例参数**、**`api_pack.json` 预编译一键测试 `test.body`**（含 `market`、标的与合法空串实参）、**`api_pack_samples.json` 实拍 `sample`** 三处使用的标的与市场必须完全自洽；
   - 确保 `docs/api_pack.json` 控制在 `API_PACK_BUDGET` 字节预算内。
3. **开放平台接口页 9 要素验收清单（缺一不可）**：
   - [ ] 清晰接口摘要与场景介绍（`desc` + `intro`）
   - [ ] 完整输入参数表（类型、必填、默认值、枚举、单位/边界、无 D 档空说明）
   - [ ] 完整输出字段表（中文名、类型、单位、可空性、值域、与实拍一致）
   - [ ] 真实新鲜的返回示例（非手写假 JSON、非全空壳、切片方向正确）
   - [ ] 一键在线测试（Playground）在测试站实际点击运行返回 HTTP 200 且数据与 EC 展示正常
   - [ ] EC 成本预期与分页/单次硬限制提示
   - [ ] 错误码说明（双向同步 `docs/ERRORS.md`）
   - [ ] 更新频率与过期阈值入 `docs/DATA_CALENDAR.md`
   - [ ] 关联示例/导航目录/首页与文档统计计数同步（含 SkillHub 安装文档同步）

### 5.5 计数级联、示例与内容合规红线

**计数铁律（MUST，2026-12-22 定版）**：对外公开面出现的每一个「N 个XX」（数据域/
底层函数/核心接口/组合接口/标准化接口/命名空间/指标代码/指标组/精选指标码），
必须**等于目录运行时真源**，或在门禁里显式登记豁免理由。**禁止把「过时值黑名单」
当唯一防线**——黑名单只能覆盖已经犯过的错，见下方三次事故。

| 同步面 | 校验点 |
|---|---|
| 全部公开计数面（README / GUIDE / AI / docs-README / QUICKSTART_EN / API.md / llms* / server.json / SKILL.md / METRIC_ADAPTER / INTERFACE_REVIEW / INDICATORS） | **正向断言**：`tools/check_counts.py` 逐处比对目录真源（`catalog.stats()` + `FRIENDLY_INDEX` + `api_pack.meta`），不符即 FAIL；未登记名词经 `--verbose` 露头。2026-12-25 扩面补入 METRIC_ADAPTER（漏网 2,983）、INTERFACE_REVIEW（273 历史快照，已加时效标注并登记 EXEMPT）、INDICATORS，并把「friendly API」纳入名词表映射到 `standardized` |
| `README.md` / `docs/API.md` | 底层函数/核心接口/指标代码计数与目录实时值一致（`tests/test_docs.py`） |
| `docs/{GUIDE,AI,README}.md` / `QUICKSTART_EN.md` / `server.json` | 历史过时计数黑名单（`test_docs_no_stale_counts`）——**仅作补充防线，不得单独依赖** |
| `src/wmshare/api/__init__.py` docstring | 底层函数计数与目录实时值一致 |
| `llms.txt` / `llms-full.txt` | 头部计数 + 组合方法在列 + 字节预算（`tests/test_llms_budget.py`） |
| `src/wmshare/skills/wmshare/SKILL.md` | 所有 `cli.*` / `cat.*` 引用可真实绑定（`tests/test_skill.py`） |
| `tests/test_mcp_apis.py` | README 工具计数 == 路由/工具定义 |
| 跨仓（技能 / Role 数） | 权威在 SkillHub 仓 `catalog.json`（visibility=public+opt_in）；wmshare 侧只引用，**该句必须带「SkillHub」字样可溯源**，数值本身不由本仓校验 |
| 开放平台门户 | `src/data/apiDocs.json` 由 `pnpm gen:api-docs` 生成；`platformStats.ts` 是站点唯一数值源，`platformStats.test.ts` 对拍生成物；手写静态资产（about.html / llms*.txt）**必须用正向断言绑定 `PLATFORM_STATS`，不能只靠禁词黑名单** |

**为什么废除黑名单式防御（三次真实事故，同一根因）**：

1. **wmshare「127 / 2,639 / 2,752」**：每发现一个陈旧值就往 `stale` 元组加一条，
   但 `docs/GUIDE.md` 的「468 个函数」因名词是「函数」而非「底层函数」，三条黑名单
   全不匹配，漂移多个版本；「42 个命名空间」（真值 39）从未被任何黑名单收录。
2. **站点「284 / 260 / 36 / 223」**：`seoAssets.test.ts` 黑名单写 `"36 个数据域"`，
   而实际 HTML 是 `<strong>36</strong>个数据域`、Markdown 是 `| 数据域 | 36 |`。
   **测试全绿，线上错了整整一周**（2026-12-15 → 12-22 才发现）。
3. **跨仓技能数**：wmshare 写 42、站点写 43、SkillHub 实际 47（三个口径各自漂移）。
   更隐蔽的一层：本机存在两个 skillhub 检出（`end/skillhub` 52 卡 / `web/skillhub`
   48 卡），`pnpm sync:skillhub-install` 的默认路径 `$root/../skillhub` 命中的是
   **与 open-platform 同级**的那个，于是把 46 卡镜像同步成 42 卡并误删 `wm-learn`
   （它在旧检出里不存在）。**同步脚本一旦指向错树，镜像会静默退化成旧版**；脚本
   现已加「多检出」告警，跨仓同步一律用 `SKILLHUB_ROOT=<最新检出>` 显式指定。

共同根因不是「漏加黑名单」，而是**真值方向反了**：黑名单枚举坏值，而坏值有无穷多种
写法（换数字、插标签、换名词、换语序）；正确方向是枚举好值——运行时取真源逐条正向
断言，只有显式登记的例外才放行。

**跨仓口径定版（2026-12-22）**：技能数对外一律以「SkillHub 公开安装卡」为口径
（= `public/install/skills/wm-*.md` 数量 = 站点 `PLATFORM_STATS.skills`），
wmshare 文档引用同一数字并带「SkillHub」溯源。注意 `wm-product` 虽在 catalog 标
`public`，但 `path` 在 `employee/` 侧、不产 install 卡，**不计入**该口径——
catalog 的 `visibility=public+opt_in`（47）与安装卡（46）差的就是它。

**门禁自身不可被削弱（MUST）**：`tests/test_counts_gate.py` 锁三件事——
① 门禁脚本存在且扫描面清单不缩水（少一个文件即 FAIL）；② 故意注入陈旧值必须被捕获
（自证用例）；③ 匹配器能穿透 HTML 标签与「N 个函数」省略形态。任何人删门禁、砍
扫描面、放宽匹配再「通过」，测试先红。

- **示例规范**（[../examples/README.md](../examples/README.md)）：`NN_主题.py` 顺延编号；四行元信息（前提/运行/学到/文档）；`def main(cli=None)` 走 `Client.from_env()`；打印带单位注释；**必须正确处理 DataFrame 中的 `NaN`/`None`（禁止打印 `"nan 港元"` 等脏串）**；同步课程表与 `tests/test_examples.py`；计数动态打印。
- **公开仓内容红线**：`python3 tools/check_leak.py` 零第三方/竞品名、零内网主机与路径、零凭证字面量；`README.md` 守行数上限（`test_readme_is_lean`）、零配额数字（`test_readme_tier_links_are_authoritative`）、零导流话术（`test_docs_no_ad_diversion_cta`）、不写「绕开限流」；所有 `docs/*.md` 相对链接仅指向仓内已跟踪文件（跨仓与本地路径用行内代码）。

---

## 6. 单接口六层闭环测试体系

每新增或修改一个接口，必须走完 L1–L6 闭环测试；**未完成全部层级不得标记完成**。

### 6.1 单接口必测用例矩阵（MUST）

| 维度 | 必测内容 |
|---|---|
| **正常路径** | 标准单票、全适用市场（`cn`/`hk`/`us`）与全报告币种（如 `CNY`/`HKD`/`USD`）、典型时间窗、全省略可选参数直接调用 |
| **边界与 Fail-Fast 异常** | 空结果（无数据标的/休市日）、非法参数（`limit<=0`、`limit>max_limit`、`begin>end`、非法日期、缺必填 `begin`、不支持市场）前置抛 `UsageError` 且 0 网关请求、合法空串实参 |
| **契约、单位与逃生口** | 返回形态（DF/信封/`BatchResult`）、时间序列 date 升序、默认基础单位换算 vs `_units="native"` vs `_raw=True`、`_fields` 投影与非法列名报错、`DataError` 范围/不变量守卫 |
| **缓存与去重防线** | 带缓存接口必跑**双标的互斥测试**（查 A 再查 B，断言 `res(A) != res(B)` 防串号）；验证业务主键唯一无重复堆积（如共识 `fiscal_year` 唯一、日频 `trade_date` 唯一） |
| **渲染与跨层一致** | 示例在含 `NaN`/`None` 单元格的 DataFrame 夹具下无 `"nan"` 泄漏；离线夹具同形同向；MCP 路由与 `outputSchema` 有效 |

### 6.2 反橡皮图章测试红线（MUST）

- **严禁仅做类型判空的伪测试**（例如 `assert r is None or hasattr(r, "columns") or isinstance(r, list)`——此类断言对 10 行全 `null` 壳、跨票串号与 4 倍重复行都会全绿放行）。
- `tests/test_live_coverage.py::test_no_new_rubber_stamp_live_assertions` 离线静态扫描 `tests/test_live.py`，锁定历史债务只减不增，任何新增接口写入纯类型兜底断言即红。
- 每个新接口的闭环测试必须满足 **5 条刚性语义断言**：
  1. 非空结果中核心业务列非全空（`row_kind != ""` 且关键数值/日期列非全 `null`）；
  2. 业务主键唯一、无重复堆积；
  3. 带缓存接口有双标的互斥验证；
  4. 覆盖接口声明的全部适用市场与币种；
  5. 服务端 `../script/xs/tests/domain/<domain>.xs` 具备对应域单测（含映射与缓存隔离）。

### 6.3 六层闭环漏斗

| 层级 | 执行方式 | 核心检验与门禁文件 |
|---|---|---|
| **L1 静态契约与漂移门禁** | 离线 CI | `check_leak`、`validate_catalog`（防编造 + 禁重复键 + Gate 6）、`validate_units`（禁重复键）、`extract_metric_taxonomy --check`、`validate_metric_taxonomy`、`guard_coverage --min`、`audit_units drift --strict`、全量 `gen_* --check`、`mypy` |
| **L2 单测与运行时契约** | 离线 CI | `FakeSession` 单测（`test_api` / `test_contract` / `test_v2_contracts` / `test_data_contract` / `test_units*` / `test_internal_ns_visibility`），`pytest --cov-branch --cov-fail-under=85` |
| **L3 离线夹具与质量棘轮** | 离线 CI | `tests/replay_client.py` 同形同向（见 6.4）；`test_interface_quality.py`（命名/`:param`/示例绑定/字段表/相对链接/`api_pack` D 档与前缀泄漏）；`test_guard_baseline.py`、`test_audit_drift.py`、`test_docs.py` |
| **L4 实拍样本与多维离线审计** | 实拍 + 离线 CI | `generate_api_pack_samples.py --only` 实拍 → `test_field_contract_reconciliation.py`（G6 双向对账 + 0% 必填缺失）+ `test_sample_data_quality.py`（7 维：全空壳/宽表恒空列/类型一致/升序/值域/`percent`/信封）+ `.internal/audit_freshness.py`（发版前核对，排除前瞻年份） |
| **L5 Live 冒烟、单位与 EC 实测** | 联网 | `WMSHARE_LIVE=1 pytest tests/test_live.py -k <接口>`（语义断言 + `test_live_coverage.py` 覆盖与反橡皮图章守卫）+ `tools/audit_units.py cross/matrix`（`WRONG-DECL=0`）+ `tools/audit_ec.py --run`（冷热 EC 校准） |
| **L6 多入口端到端验收** | 离线 + 测试站 | MCP（`test_mcp_apis` / `test_mcp_server` / `test_mcp_tools_matrix` 枚举等值 + `outputSchema` 跨版本）、CLI 与 `examples/NN_*.py` 真实跑通、开放平台测试站点击「运行」验证一键测试返回 200 |

### 6.4 离线回放夹具纪律与质量棘轮索引

- **夹具同形同向**（`tests/replay_client.py` + `tests/fixtures/replay_data.json`）：
  - Live 门面每个形参夹具必须能接收（`test_replay_signatures_cover_live_facade_params` 强制，无白名单）；未拍摄面显式抛 `UsageError(code="replay_unsupported")`，绝不返回空结果冒充成功或抛 `TypeError`；
  - 序列方向与 live 合同严格一致，改夹具后断言方向；夹具字节 SHA 锚定在 `tests/test_replay_fixture.py`，不耦合当前 SDK 版本号。
- **质量棘轮基线索引**（存量债务只减不增，新增缺口即红）：

| 测试文件 | 强制不变量 | 基线位置 |
|---|---|---|
| `tests/test_catalog.py` | 域/函数/原始/计算/指标总数 | 文件内断言常量 |
| `tests/test_guard_baseline.py` | 守护覆盖率下限（收紧时同步 `AGENTS.md` 与 `ci.yml`）；漂移 ERROR 恒零、WARN 不增 | `ZERO_GUARD_BASELINE` / `DRIFT_WARN_BASELINE` |
| `tests/test_audit_drift.py` | 目录与声明分布基线 | 文件内基线常量 |
| `tests/test_interface_quality.py` | `symbol` 首参；`:param` 债务；字段表下限；错误码双向；相对链接；MCP 示例无占位；`api_pack` 零 D 档与零返回前缀泄漏 | `PARAM_DOC_DEBT` / `FIELD_TABLE_MIN` |
| `tests/test_field_contract_reconciliation.py` | G6 实拍字段双向对账（零幻影/零漏列）；非 `optional` 范围字段 0% 缺失 | `COMPARABLE_MIN` / `EXACT_BASELINE` / `KNOWN_MISMATCH` |
| `tests/test_sample_data_quality.py` | 7 维实拍质量：无全空壳行、无新增超级宽表污染、运行时类型匹配 YAML `type`、序列升序、`ranges` 界、`percent` 小数、信封 `ok` | `EMPTY_SHELL_DEBT` / `WIDE_SPARSE_DEBT` / `TYPE_MISMATCH_DEBT` / `ENVELOPE_FAIL_DEBT`（4.36.0 校正：此前误写 `RANGE_DEBT`，该常量不存在；`ranges` 维度属**无债务硬断言**，违规即红） |
| `tests/test_live_coverage.py` | 全核心接口 Live 调用覆盖；数值断言覆盖只增；禁止新增橡皮图章纯类型 Live 断言 | `_ANCHOR_BASELINE` / `_RUBBER_STAMP_LIVE_DEBT` |
| `tests/test_mcp_apis.py` / `test_mcp_server.py` / `test_mcp_tools_matrix.py` | 一级工具数；路由全集；action 枚举与门面反射严格等值 | 文件内断言 |

---

## 7. 上下游五层工程闭环与运维自动化

新增或修改依赖上游数据的接口，必须打通全部五层工程并实现运维自动化；任何一层未闭环即视为未完成交付。

### 7.1 五层依赖拓扑与自底向上顺序（MUST）

```text
① 存储层（统一数据存储模型、唯一键索引、迁移与保留策略）
   ↓
② 采集与清洗编排层（可写源配置 → 生成目录/原子 DAG → 任务激活 → 受控回补 → 监控告警与自动补偿）
   ↓
③ 计算与脚本层（加载顺序 → 窄 Schema 规范化与显式缓存键 → 域单测 → 物化三件套 → CI 原子发布与热重载）
   ↓
④ 网关与后台服务层（路由/权限/EC 计费封顶/发现索引/@maintenance 受控写库/可观测性 → test 验证 → 确认发 prod）
   ↓
⑤ 客户端与多源分发层（SDK 目录/样本/文档/门禁 → 纯净 tag 自动发包与五源核验 → 技能包与开放平台 test → prod）
```

- **自底向上强制铁律**：上游未推送、部署并验证生效前，下游严禁提前推送依赖提交（防止悬空 `upstream_rev`、Go 依赖错版、CI 漂移或运行时报错）。
- **跨仓 Schema 变更原子闭环**：上游修改 `fmt_*` 字段集或口径语义 → 同步升级缓存键版本号 → 推上游等待热重载生效 → 同步更新下游域 YAML（`returns`/`ranges`/`units`/`type`）与关联消费页 → 定向 `--reshoot --only` 重拍样本 → 跑通全量离线与 Live 门禁 → 同步开放平台文档站。

### 7.2 五大运维自动化支柱（MUST）

1. **自动化采集、写时去重与任务激活**：
   - 所有新增采集/清洗任务必须走可写配置源 + 自动生成调度产物 + 全量漂移门禁，严禁手改生成目录；
   - 定时增量任务具备幂等可重跑、重试退避与超时隔离；**新建调度任务必须显式激活（unpause）并验证首次自动运行**；
   - 快照抓取显式覆写、滚动抓取写时去重并保护历史不可变列、缺失日期禁填 `today()`；历史回补统一经受控 CLI 触发编排任务（分页翻页 + 去重），禁止脚本直连生产库手写。
2. **自动化监控、告警与自愈补偿**：
   - 必入统一新鲜度监控清单（设定频率、预警/过期阈值与优先级）并自动同步 `docs/DATA_CALENDAR.md`；
   - **新采集腿双登记**：采集腿不得只登 `dag_registry.yaml`——凡产数据集必须同时登记新鲜度监控（raw 表进 `STATS_CHECKS`，V2 datastore 表进 `v2_health_check_dag._FRESHNESS_TARGETS`）；airflow 仓 `test_monitor_cadence_guard.py::test_new_collection_legs_are_monitored` 以显式映射表机械拦截漏登（2026-12-04 起五腿事故形态封死）；
   - **单例 doc 型采集必须带 ISO `date` 字段**（`YYYY-MM-DD` 字符串）：看板 collector 按 `date_field` 字符串比较取最新档，epoch 时间戳（`timestamp`）会解析失败恒绿假阳（2026-12-04 监控接线实锤）；存量 doc 由下一次刷新自然替换补齐；
   - 必核销历史暂停/超长阈值豁免，保证监控阈值与实际调度频率一致；
   - 关键数据集接入统一日巡检守护：自动检出缺数/滞后/一致性异常 → 聚合告警 → 条件自动触发原子补偿任务自愈；
   - 网关层纳入调用日志、EC 异常与单次封顶观测，确认新接口不暴露任何内部写原语或未授权命名空间。
3. **自动化缓存版本切换与物化预热**：
   - 优先使用数据版本键实现“落库即自动切换缓存”，零人工清缓存；
   - 物化页面与聚合接口配齐三件套（定时任务种子 + 显式导入生产激活并触发验收 + `MEMO_MISS` 显式降级与版本幂等守卫），避免靠人肉刷新。
4. **自动化数据生命周期与存储清理**：
   - 滚动保留窗类数据（如分钟线）配自动封存（服务端受控维护任务）与超期清理策略；调度日志与临时产物纳入每日自动清理，防止磁盘与内存膨胀。
5. **自动化基线校核、渐进发布与一键回滚**：
   - 发前必查远端基线（落后主干拒绝构建），**先推送再发布**，线上产物必须对应已推送 commit；
   - 只使用各仓库唯一发布命令，严禁手工覆盖线上产物；
   - 双环境服务与开放平台严格执行 **test 环境部署 + 运行时证据验收（进程 PID 稳定、正常/错误状态码、核心接口与一键测试实测）→ 获明确确认后再发 prod**，动手前记录回滚点确保可一键回滚；
   - SDK 发布遵循纯净态打 tag → CI 自动发 PyPI 与 Release → 同步镜像与 MCP Registry → 五源自动化核验。

> 各内部仓库的精确路径、CLI（`dbtool` / `ops.cron_import` / `make release` / `deploy.sh` 等）、监控注册点与发布核对命令，统一维护于内部 SSOT `~/INTERFACE_CLOSURE_SPEC.md` 及各仓库根 `AGENTS.md`，本文不重复抄写以防漂移与公开仓泄漏。

### 7.3 既有面字段扩展（MINOR 增量）原子闭环（MUST，2026-12-23 沉淀）

给**已发布面**新增返回列（additive MINOR）不走 §5.1 新接口全量级联，走本节精简闭环；
改名/删列/改单位等破坏性变更不适用本节，按 [COMPATIBILITY.md](COMPATIBILITY.md) §3 走弃用窗口。
完整实战例：`futures.bars` 日频补 pre_close/change1/change2（script `3003f150` + wmshare `e3eaf48b`）。

**级联顺序**（上游在前，逐层生效后再动下游）：

1. **上游（script）**：读侧守卫（哨兵/缺列语义，§2.3 铁律 1 反向子句）→ CONOF 补字段 →
   **缓存键版本 bump**（§3.1 纪律 3）→ `xs:catalog` 注解补 fields（optional 标注仅部分周期携带的列）→
   func-catalog/discover-index 再生 + `catalog_freshness_check` 验绿 → 推送部署并验证热载生效；
2. **SDK（wmshare）**：投影补列（列序对齐同域先例）→ 文案源（类 docstring、
   `tools/_introspect.py` FALLBACK、`tools/gen_api_docs.py` 生成串）→ 域 yaml
   （shape/field_units/ranges/notes）→ units facades → [FIELD_CONVENTIONS.md](FIELD_CONVENTIONS.md)
   字典（新概念先补表）→ **拍摄参数超集核对**（`METHOD_EXAMPLE_VALUES`：多频面样本必须拍声明
   shape 的超集频，低频变体样本缺列 = G6 幻影字段）→ 样本 `--reshoot` →
   生成物全量重烤（**必含 gen_data_calendar**，防 coverage 静默塌缩）→
   测试（列集常量/守卫用例/合同不变面）→ 门禁全清单；
3. **备案**：COMPATIBILITY.md §4 MINOR 条目；闭包台账/批记。

**MINOR 增量验收 checklist**（§8.2 通用项之上的增量专项）：

- [ ] 新列列集 == 目录声明（G6 双向棘轮绿；样本行覆盖声明全集）
- [ ] 既有合同不变面逐项断言不变：`_raw` 原始形态（如 vals 列数）、快照键集、其它周期字段集、`$码` 族映射（未拍板不动）
- [ ] 数值自洽不变量成立（如 `change1 ≈ close − pre_settle`，非空行抽样验证）
- [ ] 排序合同不变；若变更按 §2.3 铁律 2 显式声明
- [ ] 缺失/哨兵语义：0.0 哨兵已消解、真 0 保留、空结果保留完整列 schema
- [ ] 跨面对拍：同一底层事实在两个接口（如主力连续 bars ↔ 单合约 daily 经 mapping 定位）逐值一致
- [ ] 生产验收：受控 400 无 500；有翻页面时 offset 翻页不重叠
- [ ] 新列进 units 台账 + field_units，token 与同域先例一致
- [ ] 缓存键已 bump（上游映射变更时），memo 旧档不复用
- [ ] 样本 `shape_fp` 已随重拍更新（`validate_examples` E4 绿）

---

## 8. 兼容、发版级联与总验收 Checklist

> 既有面字段扩展（MINOR 增量）不走本节全流程，走 **§7.3 精简闭环 + 其增量 checklist**；
> 破坏性变更仍走本节 + [COMPATIBILITY.md](COMPATIBILITY.md)。

### 8.1 兼容与发版级联速查

- 公开面（签名/返回形态/字段/单位/方向/信封/异常 `code`）破坏性变更仅限 MAJOR，按 [COMPATIBILITY.md](COMPATIBILITY.md) 走 ≥1 MINOR 弃用窗口；行为修正算 MINOR 并在 `CHANGELOG.md` `Changed` 段明示。
- 版本互校：`python3 tools/check_version.py --check`（六处版本源 + `SECURITY.md` 表头）；`CHANGELOG.md` 的 `[Unreleased]` 节恒空（`tests/test_changelog_section.py`）。

### 8.2 全流程六阶段总验收 Checklist（路线 A / B / C 通用）

#### 阶段 1：设计审查（写代码前）
- [ ] 已查 `wmshare.load()` 与上游脚本，确认无现成指标/序列/缓存可直接复用
- [ ] 满足「一接口一业务语义一窄 Schema」，未将无关概念混装，未使用超级并集宽表
- [ ] 参数匹配数据模型（时间序列配 `begin`/`end`、宽表 `begin` 必填、明细配核心筛选维、双视角对称），三层默认值一致，边界全部前置 Fail-Fast
- [ ] 返回形态（DF / 信封 / 标量）、方向（序列升序）、单位（默认基础单位、无同行多量纲混存、跨币种拆独立币种列）与自说明字段已定案
- [ ] 评估 EC 成本档位（高耗/红线项先定物化/分页/索引方案）

#### 阶段 2：上下游工程与运维自动化（涉及新数据/新脚本时）
- [ ] 存储层 V2 映射、唯一键与保留/清理策略就绪
- [ ] 编排层增量 DAG 已注册并 **unpause**、可写源→生成物 `make check` 绿、快照/滚动写时去重就绪、禁 `today()` 造假、受控回补完成
- [ ] 新鲜度阈值已注册并同步 `docs/DATA_CALENDAR.md`，已核销陈旧暂停覆写，关键数据接入自动巡检告警与补偿
- [ ] 脚本层加载序与 `# xs:catalog` 合规、显式缓存键（改语义已升版本）、域单测（含双标的互斥）通过、物化三件套已导入激活并首跑验收、CI 热重载已生效
- [ ] 网关与服务层路由/维护任务/发现索引就绪且无内部原语泄漏，按 `test → 验收 → prod` 闭环

#### 阶段 3：SDK 实现与 EC 校准
- [ ] 路线 A：域 YAML 过 schema、`units`/`ranges`/`checks` 非空、`markets`/`type`/`ranges` 实测齐备、无重复键、域 `version` 已 bump、偏离单位入 `units.yaml`
- [ ] 路线 B：`COMPOSITE_METHODS` 登记 + 护栏 6 本地数值守护 + `docs/API.md` 同提交重生成
- [ ] 路线 C：MCP 工具数/枚举等值/预算同步；CLI entry point + 子 parser `default=SUPPRESS`
- [ ] 标的归一与市场路由在 SDK / MCP 同源，目录门面透传 `_raw`/`_units`/`_fields`，非支持市场返回空结果 + `market_note`（不发请求）
- [ ] 生产冷热 EC probe 实测完成，`estimate_cost` 如实更新（无实测填 `None`）并入 `tools/audit_ec.py`

#### 阶段 4：六层闭环测试
- [ ] L1 全量离线静态门禁绿（[../AGENTS.md](../AGENTS.md) 首节全表，含 `check_leak` / `validate_catalog` / `validate_units` / `audit_units drift --strict` / 全量 `gen_* --check` / `mypy`）
- [ ] L2 离线单测覆盖正常/异常 Fail-Fast/单位/逃生口/方向/去重，`pytest --cov-branch --cov-fail-under=85` 绿
- [ ] L3 `tests/replay_client.py` 同形同向，质量棘轮基线同步（`test_catalog` / `test_guard_baseline` / `test_audit_drift` / `test_interface_quality` / `test_mcp_*`）
- [ ] L4 `--only` 实拍入 `docs/api_pack_samples.json`，`test_field_contract_reconciliation.py` 与 `test_sample_data_quality.py` 全绿，发版前新鲜度审计无真 `STALE`（排除前瞻年份）
- [ ] L5 `test_live.py` 具备语义断言（无橡皮图章、覆全市场/多币种、双标的互斥、主键唯一），`audit_units cross/matrix` `WRONG-DECL=0`
- [ ] L6 MCP `outputSchema` 与路由矩阵绿；示例过含 `NaN` 渲染安全验证并入课程表

#### 阶段 5：文档与开放平台闭环
- [ ] `desc` / `intro` / `:param` 完备无截断，`api_pack` 零 D 档、零返回前缀泄漏
- [ ] 文档物料三同源通过（docstring 示例、一键测试 `test.body`、实拍 `sample` 标的/市场/合法空串一致）
- [ ] 计数级联全量同步（第 5.5 节表）；`BACKLOG.md` / `CHANGELOG.md` / `upstream_rev` 登记完成
- [ ] 开放平台侧完成 `apiDocs.json` 同步、页面 9 要素与一键运行测试站实测 200、SkillHub 同步

#### 阶段 6：多源发布与验证
- [ ] 上游已推并生效；本仓纯净态打 tag 触发发布，核验 PyPI JSON API / GitHub Release / 镜像 / MCP Registry `/versions` `isLatest` 与洁净环境安装
- [ ] 开放平台与相关服务按 `test → 验收 → 获确认发 prod` 闭环并留存回滚点与验证证据

---

## 9. 已知缺口与反模式速查

### 9.1 已知基础设施缺口（登记不掩盖）

| 缺口 | 影响 | 处置 |
|---|---|---|
| 点路径 `ranges`/`units` 键（嵌套字段）不被审计与运行时匹配（只认行顶层 key） | 一旦用点路径声明，量级界与换算会静默不生效 | 2026-11-23 登记，全库 0 个点路径实例；若未来需嵌套守护，先改造 `units.py::apply_fields` 与 `audit_units` 路径解析再落声明 |

### 9.2 十大高频反模式速查（均来自真实线上事故）

1. **概念混装**：不同金融概念/不相交字段集硬塞一接口 → 拆独立接口（§1.2）。
2. **超级并集宽表**：跨无关业务共用 30+ 列 `fmt_maps` 拖带大量恒空列并掩盖全空壳 → 独立窄 normalizer + `test_sample_data_quality.py` 拦截（§2.1）。
3. **参数缺筛选硬切块**：只给 `(symbol, limit)` 缺时间窗/核心维导致撕裂多行业务块 → 按五类数据模型配齐参数（§2.2）。
4. **越界静默回落**：`limit <= 0` 或越界不报错而是静默重置默认条数 → 客户端 Fail-Fast 抛 `UsageError`（§2.2）。
5. **同行混存多量纲/暗含跨币种**：百万/分/元与港元/人民币混在一行不拆币种列 → 统一基础单位或拆独立 `*_currency`（§2.4）。
6. **启发式缓存键串号**：靠猜行内字段提取 owner 致不同标的共享缓存 → 调用上下文显式传入 `(domain, surface, symbol, version)` + 双标的互斥测试（§4.2）。
7. **橡皮图章 Live 测试**：只写 `assert r is None or hasattr(r, "columns")` 放行全空样本 → 反橡皮图章守卫 + 五条语义断言（§6.2）。
8. **读时去重截断 & `today()` 造假日期**：滚动采集不清重复推给读时有界扫描、缺失日期填今天 → 写时主键去重 + 缺失日期置 `null`/告警（§3.2）。
9. **新鲜度与监控失明**：前瞻年份 `fiscal_year=2028` 被判 `FUTURE`、任务恢复日更却留 45 天暂停覆写 → 排除前瞻目标年 + 调度与监控一致性核对（§3.3）。
10. **跨仓 Schema 同步断链**：上游 `fmt_*` 已加字段并升 `upstream_rev`，但域 YAML/消费页/样本未同步 → 走跨仓原子闭环与定向重拍（§7.1）。

更多平台级历史防坑模式见 [../AGENTS.md](../AGENTS.md) 防坑清单。
