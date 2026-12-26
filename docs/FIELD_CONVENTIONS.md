# 接口字段契约规范（FIELD_CONVENTIONS）

> 适用范围：`docs_visible` 接口的**返回字段**（行字段与信封字段）的命名、单位、时点声明与容器形状。
> 违反本规范的存量接口登记在 `tools/field_spec_allowlist.json`，只降不增；新增接口零容忍（CI 硬门禁 `tools/validate_field_spec.py`）。
> **别名政策（2026-12-05 用户定谳）：不留兼容期**——新接口出厂即 canonical-only，禁止输出「旧名别名（5.0 移除）」过渡条目；存量旧名直接改名（CHANGELOG Breaking 登记），不设双名期。board.highlow 4.19.0 起为示范（19 canonical 行键）。

## 0. 验收五维（2026-12-05 用户定谳，适用**全部** docs_visible 接口）

| # | 维度 | 机制 / 门禁 |
|---|---|---|
| 1 | **命名规范** | §1 字典 + validate_field_spec R5（含 shape_ref 跟随后全量生效）；DEPRECATED_NAMES 全量启用；无别名期 |
| 2 | **内层字段有接口说明** | 任何用户面接口的 array/object 返回必须声明行级 fields（R3 硬门禁）；desc-only 的内联 L1 逐个定性：用户面→补说明，纯管道→`internal: true` |
| 3 | **字段设计满足业务需求** | 逐接口「when_to_use 场景 × 字段集」矩阵审查（批次必备步）：场景答不了→补字段（先例：highlow 补 `window_high/low/pct_to_high`）；有争议→登记 BACKLOG 不擅自造字段 |
| 4 | **示例与接口匹配** | validate_examples 门禁：docs_visible 必有 example、参数静态校验（类型/枚举/ranges/canonical）、样本行键↔声明 fields 双向 diff、样本 `shape_fp` 过期检测（漂移即重拍） |
| 5 | **数据正确、更新正常** | 逐域数据验证探针（计算型独立复算 delta、原始暴露型自洽断言）+ 新鲜度断言（`.internal/audit_freshness.py`，**不进 CI、发版前手动跑**，按 DATA_CALENDAR staleness 声明判定）+ `as_of` 静态自证（R9 硬门禁：ISO 格式且不得晚于拍摄日；「等于最近交易日」需交易日历比对，属联网审计）。R9/R10/R11 三条机器规则 4.36.0 落地，见 §7 |

五维勾销表按域维护在 `docs/BACKLOG.md`，逐批清零。

## 1. 字段字典（canonical 名）

| 概念 | canonical | 单位 | 说明 | 旧名/别名（deprecated） |
|---|---|---|---|---|
| 最新价 | `last_price` | 元 | 盘中为实时最新成交价；收盘后=当日收盘价 | `close`（仅当确为「最新价」语义） |
| 收盘价 | `close` | 元 | **只用于确为收盘价的字段**（日K/历史序列） | — |
| 昨收 | `pre_close` | 元 | 期权 CZCE 域例外：上游不提供昨收，读侧恒 None（0.0 哨兵消解，批 4E P3-2；`_raw=True` 原始口径如实透出） | — |
| 昨结算 | `pre_settle` | 元 | 期货/结算口径字段 | — |
| 涨跌1/涨跌2 | `change1` / `change2` | 元 | 期货价差：收盘价-昨结算价 / 结算价-昨结算价（`futures.daily`/`futures.bars` 日频） | — |
| 涨跌额 | `change` | 元 | 现货价差：收盘价-昨收（`kline.bars` 推导列，2026-12-24 起） | — |
| 开/高/低 | `open` / `high` / `low` | 元 | 当日行情 | — |
| 振幅 | `amplitude` | 小数 | (high−low)÷pre_close，0.03 = 3%（`kline.bars` 推导列，2026-12-24 起） | — |
| 涨跌幅 | `pct_chg` | 小数 | 0.05 = +5%（禁止存百分数，除非字段名带 `_pct` 且说明百分数） | `pct`、`percent` |
| 换手率 | `turnover_rate` | 小数 | 0.02 = 2% | `turnover` |
| 成交量 | `volume` | 股 | 禁止手/万股混用（非股口径必须写进单位） | `vol` |
| 成交额 | `amount` | 元 | — | — |
| 总市值 | `total_mv` | 元 | — | `mv`、`market_cap` |
| 流通市值 | `float_mv` | 元 | 自由流通口径须在说明中注明 | `mv_free` |
| 区间位置 | `range_position` | 小数 0–1 | 必须同时提供区间边界字段（`window_high`/`window_low`）或说明分母 | `position` |
| 区间极值 | `window_high` / `window_low` | 元 | 必须注明复权口径（前复权/不复权） | — |
| 距高点 | `pct_to_high` | 小数 | `last_price / window_high − 1`，≤0 | — |
| 比率族 | `*_rate` / `*_pct` / `*_ratio` | 小数 | 一律小数；百分数口径必须在 cn 注明 | — |

**规则**：
1. 比率/占比/位置一律**小数**；百分数仅当字段说明明确写「百分数」且字段名带 `_pct`。
2. 金额一律**元**、量一律**股**、价一律**元**；不得用「亿/万/手」作默认单位（除非字段名与说明同时声明）。
3. 禁止裸名：`price`、`value`、`data`、`info`、`pos`（无上下文的数字/对象）。
   **`num` 不在此列**：它是既定的「股数/量词」后缀（`holder_num`/`org_num`/`policy_num` 等
   数十个字段在用，`validate_field_spec.py` 的 `SHARE_WORDS` 也把它归为股数类），禁它会
   误伤整片存量面且无收益。2026-12-11 校正：此前本行把 `num` 写进黑名单，与实现不一致
   （实现从未拦它），以实现为准。
4. 新字段一律进本表；本表没有的概念先补表再写代码。
5. **0.0 哨兵 ≠ 真 0（2026-12-23）**：上游 ETL 把源缺失兜成 0.0 落库（与真 0 不可分）时，
   读侧新增列必须守卫消解——不可能为 0 的价列 `>0` 才出值、带基准的差值列以「基准>0 且
   对侧非空」为前提；业务恰为零的真 0 保留。哨兵存量占比与守卫口径写入接口 notes
   （先例 `futures.bars` 三列，日频哨兵 26.7%/15.4%/30.4% 实证）。

## 2. 时点声明与期次锚点（锚点三分法，4.26.0 定谳）

每个 docs_visible 接口必须能自证「这是哪一期/哪一天的数据」——**数据日锚 / 报告期锚 / 事件日锚** 三类白名单任一命中即可（R7）；信封快照类另有 `as_of` 空串禁令（R8）：

| 锚点类 | 字段白名单（任一命中即自证） | 适用面 |
|---|---|---|
| 数据日锚 | `trade_date` / `as_of` / `date` / `quote_date` / `query_date` | 截面/序列/快照面：行字段或信封必须带数据日 |
| 报告期锚 | `period` / `end_date` / `report_date` / `report_period` / `filing_period` / `sas` 系（`report_sas`/`goods_sas`/`clean_last`/`clean_last_q4`） | 财报/分部/估值周期面：必须自证「哪一期」 |
| 事件日锚 | `announce_date` / `ann_date` / `notice_date` / `pub_date` / `publish_date` / `file_date` / `lift_date` / `ex_date` / `record_date` / `pay_date` | 事件清单面（公告/申报/解禁/分红事件）：行=事件，事件时间坐标即锚 |
| 豁免类 | 无锚字段——**诚实留空登记**，不填调用时刻冒充 | 静态档案（etf.profile）、纯布尔预检（segments.coverage）、无截止日语义（dividend.diagnose） |

配套铁律：

- **信封必须有 `as_of`**（YYYY-MM-DD，空串=未知即 R8 债）；EOD 接口 `as_of` 必须等于最近交易日。
- **实时字段**必须带 `last_` 前缀；说明写「盘中实时；收盘后=当日收盘」。
- **EOD 字段**必须在 `boundary` 或 `notes` 出现「EOD / 交易日 / 收盘后」之一，写清「选样/计算用哪一日收盘」。
- 同一行混用实时与 EOD 允许，但**必须在文档中显式声明**（反例见 §5-①）。
- **行字段与声明严格一致**（G6 双向对账）：上游透传的内部加工字段（引擎/词表/切片键等）不得进用户面——SDK 客户端投影到声明字段（`statements.ops` 范式）。
- **零 EC 元数据面**（纯离线注册表，如 `statements.note_codes`）无时间语义，属豁免类，成本模型入 NONE 账本。

R7/R8 门禁：新接口硬拦 + 存量棘轮只降不增（`tools/period_anchor_baseline.json`；`tests/test_period_anchor_ratchet.py`）；账本精确一致，补锚出账必须同步收账本。

## 3. 容器与分页模板

| 形态 | 适用 | 契约 |
|---|---|---|
| 分页榜单 | 全市场筛选/榜单 | `{ok, as_of, data:{..., total, page, size, pages, rows:[行]}}`；`total`=全市场命中数、`pages=ceil(total/size)`、`page` 从 1 起 |
| 行数组 | 单票序列 | `rows`（array of object）或直接 DataFrame；行字段必须声明 |
| 单对象 | 快照/摘要 | `data` 为对象；字段必须声明 |

**规则**：任何 `type: array` 的容器字段**必须**在目录 yaml 里给出 `items.fields`（行字段的 name/type/cn），否则视为文档不完整（CI 硬失败）。行字段的说明会在 API.md/站点渲染为 `rows[].xxx` 子表。

## 4. 派生字段规则

派生值（位置/分位/占比/比率）必须满足其一：
1. 同接口提供分子/分母的原始字段（如 `range_position` + `window_high`/`window_low`）；
2. 在 `boundary` 里写明计算公式与数据来源。

## 5. 反例库（来自真实返修）

- ① `close` 被用作「盘中实时最新价」——名不符实，用户无法判断是收盘还是现价。→ 改 `last_price`（2026-12-05 起直接改名，不再保留别名）。
- ② `position` 只给 0–1 比值、不给窗口高/低——用户看到 `position=1` 不知道新高是多少钱。→ 补 `window_high/window_low/pct_to_high`。
- ③ `rows` 只写「当页个股行」，行字段说明被生成器丢弃——用户对着 JSON 猜字段。→ 容器字段必须声明 `items.fields`（生成器已修）。
- ④ `coverage_start` 只写在 `boundary` 散文里（「2025-04-15 起日频…」）——AI 与人都要读中文猜，且约 20 个接口写了、其余没写。→ 结构化字段（4.27.0，见 §4.1）。
- ⑤ 多频面（日/周/月同函数）的**周期专属列**被上游写层兜 0.0：周/月源本无这些列，库里全量 0.0 假值，读面一透出即伪造数据。→ 读侧按周期恒空 + 0 哨兵消解（`futures.bars` 三列守卫，2026-12-23，见 §1 规则 5）。

## 5.1 覆盖起点（coverage_start，4.27.0）

每个有明确历史起点的接口在域 YAML 里声明：

```yaml
coverage_start: {date: "2025-04-15", note: "与涨跌停池同源双写，收盘后 17:30 更新"}
```

- `date` 为 `YYYY-MM-DD` 或 `null`；**`null` 表示源头无稳定起点**，此时 `note`
  必须写明原因（`validate_doc_spec` 强制 ≥8 字）——「没查过」不是理由。
- 只校验「写了就必须合法」；未声明的接口不拦，由
  `tests/test_coverage_and_empty.py::test_coverage_start_coverage_does_not_regress`
  的棘轮看住已声明数只增不减。
- 该字段随 `gen_api_docs.py` 进 `docs/API.md`（「覆盖起点」行）与
  `docs/api_pack.json`（站点接口页 / AI 检索）。

## 6. 新增接口自检四问（PR 必答）

1. 每个返回字段都在字典里吗？单位是什么？
2. 哪些字段是实时、哪些是 EOD？`as_of` 是什么？
3. 数组容器有行字段说明吗？
4. 派生值有锚点字段或公式说明吗？
5. 数据从哪一天起有？（`coverage_start`，见 §5.1）

## 6.1 硬约束 vs 启发式（写测试前必读）

给返回数据写断言/校验时，先分清它属于哪一类——**把启发式当硬约束，会在数据正确的
情况下报错；把硬约束当启发式，会放过真缺陷**。`src/wmshare/units.py` 的 CHECKS
注册表（`diffp_ratio` / `volume_amount` / `date_iso` / `hsgt_identity` /
`mf_market_identity` / `breadth_alive` / `price_step_change`）全部属**硬约束**：

| 类别 | 判据 | 例子 | 违例时怎么办 |
|---|---|---|---|
| **硬约束** | 数学/定义上必然成立，无反例 | `amount ≈ close × volume`（同源同刻）；`circ_mv ≤ total_mv`；`net_amount == elg_net + lg_net`（主力=超大+大）；涨跌幅与前收自洽；`change1 ≈ close − pre_settle`、`change2 ≈ settle − pre_settle`（期货涨跌，同源同刻，2026-12-23 实锚） | 抛 `DataError(code="invariant")`，**不许放过**——这是上游口径漂移的**最早信号** |
| **启发式** | 统计上常见，但分布形态可变 | 「现价 < 均线 ⇒ 涨幅为负」；「分位 < 0.5 ⇔ 便宜」；「获利比例 > 50% ⇔ 现价高于平均成本」（对称分布才成立，右偏不成立） | **不得**写成断言；要进文档就标明「启发式」，不成立不代表数据错 |

判断方法：把反例代进去——存在一组数值使得实体业务上正确而等式不成立，那它就是启发式。
ST 股/负值/停牌/一字板/跨市场币种是常用反例来源。

## 7. 门禁

- `python tools/validate_field_spec.py`：硬门禁（CI：`.github/workflows/ci.yml`）
  - R1 字段 `cn` 非空；数值字段单位可判定（money/share/ratio 强制）
  - **单位声明位**：函数级 `field_units: {字段: 单位}`（展示单位，不参与换算）与
    `units`（换算 token：percent/yi_yuan/lot）并存；`shape_ref: inventory` 等字段体
    由上游生成、无 `cn` 落点的接口用 `field_units` 声明。词表见
    `tools/validate_units.py::FIELD_UNIT_VOCAB`（野词即失败）。
  - R3 数组容器必须有 `items.fields`
  - R4 含行情字段的接口必须有 EOD/实时声明
  - R5 命名黑名单（新接口零容忍；存量 allowlist 只降不增）
  - R6 派生字段有锚点或在 boundary 说明
  - **R9 信封 `as_of` 自证**（4.36.0）：非空时必须是 `YYYY-MM-DD` 且**不晚于拍摄日**
    （未来日期一定是错的——要么伪造、要么把预测/到期日误当时点）。空串由 R8 棘轮
    （`tools/period_anchor_baseline.json`）看住。「等于最近交易日」需交易日历比对，
    属联网审计，不在静态门禁。
  - **R10 实时价须 `last_` 前缀**（4.36.0）：接口**正向自述**提供实时价
    （`箱中实时快照`/`实时价` 等）时，价格字段不得仍叫 `close/open/high/low`。
    判据含**指向语与否定式排除**（「盘中实时价走 cli.kline.live」「非盘中实时」
    不是自述）——实测这些写法是主要误报源。
  - **R11 分页模板自洽**（4.36.0）：信封给 `data.total` 时必须同时给 `size/pages`，
    且 `pages == ceil(total/size)`、`page >= 1`（§3 的机器化）。
  - 三条新规则的正负例见 `tests/test_field_spec_sample_rules.py`（18 例，含 4 个
    实测误报源）。
- `python tools/audit_field_spec.py`：只读清单（R1–R6 逐条 + R7/R8 锚点分档），输出到终端并登记 `docs/BACKLOG.md`。
- **为什么 R9–R11 晚了半年**：这三条规则自 2026-12-05 就写在本文件 §2/§3，但
  `validate_field_spec.py` 一条都没实现——「规范承诺了但没人查」比不写更糟，
  评审会误以为已覆盖。4.36.0 补齐；此后本文件任何「必须/硬门禁」措辞都要能指到
  具体规则 id 或测试用例，否则只能写 SHOULD。
