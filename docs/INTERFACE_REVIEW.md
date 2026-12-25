# 接口设计全量重审（4.26.0，对标外部成熟目录）

> 2026-12-09 定谳的设计基准（用户拍板）：**接口设计对标外部成熟数据目录**——提供哪些接口、
> 接口名称、接口参数、返回内容四件；不出「垃圾设计」：无任务价值的目录面、不可用的组合面
> 宁可不提供。规范落点：`INTERFACE_SPEC.md §1.4-1.6`（对标四件 / 退役判据+双暴露禁令 /
> 缺省参数成本规则）+ `FIELD_CONVENTIONS.md §2`（锚点三分法）+ AGENTS.md 2.0 摘要。
> 本文档是按新规范对 **273 个 friendly API（249 核心 + 24 组合）** 的重审结论与后续批次路线图。
> **数字基线=4.26.0 成文时快照**（当前真值以 `docs/api_pack.json` 的 `meta` 为准）；本文的
> 重审结论与批次路线图不随接口增长失效，但引用的计数不要当现值使用。
> 数字基线：R7 **105** / R8 4（本批从 132/4 降 28，棘轮账本 `tools/period_anchor_baseline.json`；
> 2026-12-11 实测校正 104→105——本节成文后的声明批又出了几条正反、净 +1）。

## D0 逐域对标（财务 / 附注 / 经营数据 / 分部 / 估值）

对标基准（外部目录实测，只落 `.internal/PARITY_DATAYES.md`）：财务域 =口径变体族（PIT/最新/单季/TTM）
+ 附注薄切片（科目目录面 + 少量专用结构化表，无整册透传）+ 经营数据单一 EAV 面 + 主营构成双形态；
参数惯例 = 标的统一标识 + 期次显式（区间/枚举）+ 披露日独立轨；返回惯例 = 一行一期长表、期次自证列。

| 域 | wmshare 现状 | 对标结论 | 处置 |
|---|---|---|---|
| 财报三表+指标（statements 四面） | `{k, cn, vals:{期次:值}}` 透视面，期次在 vals 键位 | 外部=一行一期长表+期次自证列；wmshare 透视形态等价（期次可自证但字段名层无锚） | **保留**（形态等价）；R7 豁免类留账（vals 键位期次）；docstring 已写 PIT 需配 `forecast.disclosure_rows` |
| 财报附注（notes/notes_index/policies/note_codes） | 薄切片（53 码科目目录 + 科目×期次点查 + 覆盖角标 + 政策卡） | 外部同样只做薄切片（9 表 EAV + 3 专用表 + 零 EC 科目目录面）——**wmshare 形态对标一致** | **本批整形**：note_codes 零 EC 目录面上线（对标科目目录面）、notes 砍 68 万兜底、notes_index 成本真值纠偏（29.5 万实测，memo 热宣称未命中待查）；policies 政策卡保留（BACKLOG：memo 物化） |
| 经营数据（ops/ops_domains/coverage） | 目录面 + 域二维表卡 + 单票覆盖体检（先体检后点查） | 外部=单一 EAV 面（statTypeCD 枚举+期次区间必填） | **保留+整形**（本批完成）：rows 客户端投影到声明字段（14 个上游内部字段不再入用户面）、period ISO 归一、EC 三套数并一（2026-12-09 probe 实测 2,708 热/10,933 目录）、coverage 前置动线写明；coverage 反查（domain→symbols）需上游物化已登记 BACKLOG |
| 分部（segments 六面） | history 多期序列为主形态 + region/snapshot/periods 锚定面 + income 标签快照 + coverage 预检 | 外部=老式传期调用/新式单期一呼双形态并存；wmshare 多期序列形态**领先**（期次锚点+披露展示串） | **保留**（4.25.0 已收缩四个单期切片面）；income 无报告期维度（上游标签快照）+ coverage 无时间语义 → 豁免类留账 |
| 估值（valuation 三面 in R7） | daily_basic 长表信封（as_of 非 null）+ hist_stats 缓存面 | 外部估值面带期次/披露轨 | daily_basic/multi：信封 as_of 在场但字段声明缺——**声明批**补；hist_stats 缓存面豁免倾向 |

## D1 锚点分类（R7 105 条三分法定性）

工具：`python tools/audit_field_spec.py --review`（按域分布输出）。本批出账 28 条 =
事件日白名单收编（equity 7、intl 3、cbond 0、dividend.history 族已在账外）+ 组合面声明（etf 8、
notes/notes_index、kline.adj_factor）+ sas 系（前批）。

**豁免类（诚实留空，共 14 条，理由入档不修补）**：
`etf.profile`（静态档案）、`statements.note_codes`（零 EC 离线元数据）、`segments.coverage`
（纯布尔预检）、`dividend.diagnose`
（计算快照无单一截止日）、`dividend.calendar`（空窗口）、`statements.balance/income/cashflow/
indicators`（期次在 vals 键位，字段名层结构性无锚）、`indicator.get/metrics/basic/financials`
（当前值标量/截面，无期次语义）、`macro.asof`（本身就是期次查询面）、`info.profile`（静态档案）、
`board.concepts_of`（静态映射）、`stocks.industries`（静态目录）、`us_macro.search/series_meta`
（元数据面）、`index.keys/universe_keys`（键目录面）、`margin.universe`（静态清单）。

**声明批（字段已在返回中、缺目录 shape 声明，下一批收编出账，约 45 条）**：
`cbond` 16 面（holders/query/terms/universe_codes/kline_window/latest_share 行有披露/行情日；
board/latest_quotes/of_stock 行内 `asOf` camelCase → 跨仓改名批后出账）、`intl` 8 面（filings 族
行带 file_date；shapes 未声明）、`stocks` 6 面（limit_price 族带日期行）、`equity` 5 面
（holder10/pledge_org/violation 等行加报告期回显）、`notice` 4 面（categories/has_* 元数据+事件
行）、`estimates.query_rating`、`futures` 3 面、`text` 3 面（date 行锚）、`pdf_doc` 3 面、
`index` 6 面（members/weights/trend/valuation 带日期行）、`valuation` 2 面、`moneyflow` 2 面、
`board.concept_list`、`macro` 3 面、`us_macro.topics`、`statements.audit/policies`、
`backtest.run`、`dividend` 标量族 5 面（入参 period 回显即可出账）。

**需补真字段（上游协同，约 20 条）**：`dividend.screen_*` 三面（筛选快照带筛选基准日）、
`equity.buyback_snapshot`（六口径快照带数据日）、`cbond.market/counts/call_hits`（截面 MAP 带
行情日）、`moneyflow.board/net_mf`（带行情日）、`index.members_history`（区间行带生效日）等——
随上游批补齐；`workout.query`/`option.contracts`/`screener.query` 随各域批顺带。

**R8 4 条**：`dividend.calendar`（空窗口）、`dividend.diagnose`（设计性空）、`etf.profile`（静态）、
`valuation.daily_basic_coverage`（探针面）——全部诚实留空，不修补。

## D2 组合面 24×六条门槛

门槛：任务句 wtu / 一跳可用 / 返回自解释带锚 / 方法级示例 / 一键测试或豁免 / 成本模型登记。

| 族 | 本批后状态 |
|---|---|
| etf 九视图 | **全过**（4.25.0 wtu/boundary + 本批 returns_shape + asof→as_of、percent→pct_chg 规范化 + 方法级示例） |
| statements 七面 | wtu/boundary 全补 + notes/notes_index shape+示例；四表 shape 留声明批（vals 键位期次）；一键测试 5/7（balance/cashflow 等有 payload）|
| cbond 四面 | wtu/boundary 全补 + report/daily 示例 + 顶层 as_of；shape 留声明批；一键测试豁免（multi-eval）合理 |
| backtest.run / index.bars / kline.adj_factor / dividend.diagnose | wtu/boundary 全补 + adj_factor shape+示例；backtest/index.bars shape 留声明批（percent 系字段命名族对齐时顺带）；diagnose 一键测试在场 |

遗留缺口（全部已登记 BACKLOG「组合面合同声明批」）：cbond.daily/report 与 backtest.run/index.bars
的 returns 字段声明、cbond.article/figures 的方法级示例（payload 入参，页级示例兜底）。

## D3 冗余与双暴露

- **双暴露裁决（本批定案）**：`cli.statements.ops/ops_domains` 为用户面唯一入口（curated 卡面），
  `cli.rptdom.ops/ops_index` 下批 script 转 internal（kline.bars 同名双面先例；与 policies memo
  同车 script 批）。
- **冗余候选（待 30 天用量取证，不凭感觉删）**：`dividend.screen_*` 三面 vs `screener.query`
  表达力重叠；`statements.notes_index` vs `notes` 内置候选期解析后的必要性；`cbond.kline_window`
  vs `cbond.bars`；`stocks.limit_price(s)` 双形态。取证四证据（字段超集/EC 对比/生产用量/examples
  引用）齐备才提名 §3.5。
- **已豁免**：`dividend` TTM 标量族（23 EC 级）、`indicator.get`（13 EC）、`moneyflow.net_mf`
  （16 EC）、`cbond.latest_quotes`（246 vs 64,403 EC）——成本优势实锤，保留。

## D4 专业版基本面分析动线走查（只审不新增）

「这家公司基本面如何」现有动线能否友好完成：
1. **概览**：`indicator.basic/financials`（当前估值+盈利截面，13-30 EC）→ `statements.indicators`
   （多期比率）✓
2. **三表深查**：`statements.balance/income/cashflow`（symbol+years 两参即用）✓
3. **附注证据**：`note_codes()` 查目录 → `notes(code, period)` 点查（4.26.0 后无成本悬崖）✓
4. **分部结构**：`segments.history`（多期三维）+ `region/snapshot` ✓
5. **股东回报**：`dividend.diagnose`（批量四维评分）+ `history/TTM 族` ✓
6. **行业内比较**：`sw.valuation/share/returns/efficiency/dividend` 五面（report_period+period_mixed
   锚点，4.24.1 批）✓
7. **经营数据**：`coverage(symbol)` 体检 → `ops(domain)` 点查（4.26.0 投影后行=声明字段）✓

**缺口结论**：动线可全程完成，无「必须新增组合面」的结构性缺口——不做基本面速览新面（宁缺毋滥；
六条门槛下的真缺口是各面的 shape 声明与锚点出账，见声明批）。

## 后续批次路线图（全部已登记 docs/BACKLOG.md）

1. **script 同车批**：`cli.rptdom.ops/ops_index` 转 internal + policies memo 物化 + cbond `asOf`→`as_of`
   跨仓改名；
2. **合同声明批**：D1 声明批 ~45 面 shape 声明 + D2 遗留 shape（重拍预算 ≈100k EC）；
3. **补锚批**：D1 需补真字段 ~20 面（上游协同）；
4. **冗余取证批**：D3 候选四证据取证 → 用户拍板 §3.5 收缩名单；
5. **notes_index memo 核查**（上游）：三次跨调用实测均冷值 294,885，上游声称的 12h 热路径未命中——
   护栏权限/部署版本/键版本三选一排查后再决定是否恢复热路径宣称。
