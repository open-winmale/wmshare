# 财报提取内容治理契约（Statements Governance）

状态：已定稿 · 起版 4.9.6 批次（内容随 v4.10.0 发布）· 契约源 `src/wmshare/_catalog/statements_fields.yaml`
（校验器 `tools/validate_statement_fields.py`，CI 执行经 `tests/test_statement_fields.py`）

---

## 1. 治理对象与暴露链路

财报（定期报告）提取内容经四层暴露：

| 层 | 入口 | 行键命名族 |
|---|---|---|
| 目录域 | `fund.statements.yaml`（rptdom 12 函数） | snake_case（`total_revenue`）+ 树视图 UPPER 码（`TA`/`GM`） |
| 组合门面 | `cli.statements.*`（7 个组合方法 + 6 个核心方法，用户主入口） | composite 宽表 camelCase（`totalAsset`/`operateCost`） |
| MCP | `wmshare_statement`（9 actions） | 同组合门面 |
| 文档/示例/夹具 | docs/API.md、examples、replay 夹具 | 同上层 |

同一科目最多四套键名并行（历史演进而成，键名本身不改动——键名是返回合同）。
治理 = 把映射与口径收口到统一注册表，而不是改键。

## 2. 三轴模型

1. **科目轴（是什么）**：`statements_fields.yaml` 统一科目字典——canonical id /
   中文名 / 报表归属 / 展示层级 / 附注目录码 / 树码 / composite 键（CN 标量 +
   `composite_hk`/`composite_us` 市场键别名）/ unit_kind / caliber / status。
   分类词汇全部复用 `taxonomy.yaml` 与 `UNIT_VOCAB`，不造新词。
2. **口径轴（怎么算）**：caliber 复用 taxonomy 枚举（`consolidated`/`parent`/
   `deducted`）；双轨显式标记；车道（全文/存量）与 `period_role=comparative`
   在上游读取端处理。
3. **单位轴（什么量纲）**：`units.yaml` facades `"statements"` 组只登记文档审计
   token（`money`/`text`，不在 CONVERSIONS 词表、装载层即剔除）——**运行时零换算**。
   逐科目单位（每股/天数/倍数/原生百分数）在注册表 `unit_kind` 轴声明。

### 单位语义（注册表 unit_kind）

| token | 语义 | 实锚 |
|---|---|---|
| `money` | 披露原币（CN=元，HK/US=原币，不跨币种换算） | 茅台 2024 总资产 2,989.4 亿 |
| `ratio` | 比率（小数，SDK 铁律） | `grossProfitRatio`=0.9193、`debtAssetRatio`=0.1904 |
| `percent` | 原生百分数（未换算） | 树视图 `DART`=16.42 即 16.42%、`GM`=91.18 |
| `per_share` | 每股金额（元/股） | `basicEps`=68.64 |
| `multiple` | 倍数（fmt="x" 行） | 树视图 `LD`=5.09 |
| `days` | 天数 | `inventoryTdays`=1315.5 |
| `text` / `count` | 文本 / 计数 | `reportYear`（宽表混入的元数据列，`kind: meta`） |

## 3. 双轨原则

| 轨 | 面 | 地位 |
|---|---|---|
| 认证轨 | `cli.statements.balance/income/cashflow/indicators`（fin_* 全市场宽表） | **数值结论准绳** |
| as-reported 穿透轨 | `notes`/`notes_index`（附注原文卡：披露原值字符串千分位 + `unit_note`/`unit_scale` 透传） | 穿透溯源，不解析不换算 |
| 定性参数轨 | `policies`（会计政策卡，21 族 policy_id） | 定性参数；跨期变更检测用 `hist`（车道按期解析防混线假变更） |
| 辅助对拍轨 | `note_stmt_values`（提取车道重建） | 对账必须先与认证三表 diff，**差异以三表为准** |

**快照 vintage 敏感性（2026-12-01 实证）**：季度面为累计值，单季=相邻期差分；季度面历史会被上游修订/快照刷新改写（实证：茅台 TOI Q2/Q3'25 累计值在两次相邻拉取间变动 −23.8 亿后稳定），单季环比族（djd*）等派生锚点**绑定验证时快照**——memo 刷新或上游重述后需重验。当前快照下锚点与 kf 年度面逐位自洽。

**口径纪律**：全部条目=报告期口径；`metric_code` 字段恒空——SDK 指标码（metrics.json
的 `$XXX`）多为 TTM/LATEST 窗口，与报告期科目分属口径轴，机械映射=口径混淆
（实证：上游宽表线营业总收入 ≠ 利润表「营业收入」，茅台 2024 实锚 1,741.4 亿 vs 1,709.0 亿）。

## 4. 守护清单（全部零破坏）

| 守护 | 位置 | 内容 |
|---|---|---|
| 注册表一致性 | `validate_statement_fields.py` + 测试进程内调用 | 1:1 无重复、枚举合法、note_code 双向闭合、derived 必带 formula、pending 必带 note |
| 会计恒等式 | `tests/test_statement_fields.py`（replay 夹具 600519 逐分位） | 资产=负债+权益；权益=归母+少数；负债和权益总计=资产总计；净利润=归母+少数股东损益 |
| composite 键覆盖棘轮 | 同上（2026-12-01 live 实拍四张面 + 三表树码） | 实拍键必须全部被注册表认领 |
| 零换算锚点 | 同上 | `apply_facade_units("statements", …)` 对行式载荷/附注卡零数值改动 |
| 返回字段表 | `fund.statements.yaml` returns.shape → docs/API.md 渲染 + audit_units drift 合同 | 
  rptdom 为内部命名空间，按暴露政策**不进 fields.json/G6**（build_fields_json 显式排除）；
  组合面 fields 管线为已登记 BACKLOG 债 |

## 5. 命名债登记（键名原样保留，映射即治理）

- 单复数漂移：`inventories`（rptdom/注册表 canonical）vs `inventory`（composite CN/us）
  ——hk 市场反而用复数 `inventories`（三市场两拼法并存，已分字段登记）
- 旧名沿用：`advances_from_customers`（rptdom id）实为「合同负债」（composite `contractLiab`；
  hk/us 对应键 `deferredRevenue*` 递延收入，同域异名已挂别名）
- composite 拼写瑕疵：`userightAsset` / `unassignRpofit` / `assignDividendPorfit` /
  `monetaryfunds`（小写 f）——宽表原文键，勿修
- `reportYear`：宽表混入的元数据列（`kind: meta`，消费侧过滤）
- 同键异义：`endCash` CN（cf 面）=现金不含等价物 vs hk（kf 面）=期末现金含等价物
  （与 `endingCashandCashEquivalents` 逐位互证）——分属不同 statement 作用域，勿跨面混用
- 港式命名：`turnover`=营业收入（HK 术语）；`capitalSurplus`=股份溢价（≈资本公积）；
  `netAsset`=资产净值（=权益合计）
- 恒等式锚点解决命名债的实证：`profitBeforeTax` 与 `totalProfit` 夹具三期逐分位相同
  → 注册表从 pending 升格为已确认别名键

## 6. 上游指针（SSOT 与双改纪律）

- 三表列 schema 真源：上游提取仓 `tbl_schemas/fin.yaml`（script 仓
  `sys/rptdom/const.xs` STMT 为渲染镜像，新增列双改）
- 附注码→科目锚点：上游提取层 `gen_note_links_xs.py` → script
  `sys/rptdom/note_links.xs` NOTE_BY_CODE（生成器产物勿手改）
- 政策 21 族 policy_id 枚举真源：上游提取层 `accounting_policy_schema.yaml`
  （本表只登记结构字段，不复制枚举值；夹具实拍 `revenue`/`inventory_impairment` 仅为样例）
- composite 键以实拍为准（键集逐司按非空列透视），未观察键不外推

## 7. 与在途治理批的关系

- MCP 信封数据新鲜度字段（`as_of`/`data_age_days` 等）：与本契约正交，不冲突
- MCP 治理批（口径+内部名拦截、信封 outputSchema）：注册表是其 outputSchema 的
  天然字段源——消费接入登记在 BACKLOG，本批不接线

## 8. hk/us 市场键集（2026-12-01 盘点批）

四司实拍（00700 / 00005 / AAPL / MSFT，四面 annual 档）注册 156 个新条目 +
55 条既有条目挂市场别名，键集 100% 认领（覆盖棘轮嵌入测试）。市场键别名登记在
`composite_hk`/`composite_us` 字段，CN 标量 `composite` 不动——适配层三字段同索引反查。

### 8.1 消费陷阱一：财年语义（美股）

| 事实 | 实锚 |
|---|---|
| `stdReportDate` 恒=键年自然年末，**≠财年截止日** | MSFT 键 2025→2025-12-31（财年止 6-30）；AAPL 键 2026→2026-12-31（财年止 9-26） |
| vals 年份键=上游财年标签，**不可假定** | AAPL（9 月年结）键=财年结束年；MSFT（6 月年结）键=财年开始年（键 2025=FY 止 2026-06-30） |
| 权威期锚三字段 | `reportDataType`（财年标签）+ `startDate`（财年始）+ `financialDate`（财年截止日月），均已 `kind: meta` 登记 |

### 8.1b PIT 披露日过滤配方（仅 A 股；不解决源侧 vintage）

三表按报告期回填、行内无披露时间戳，历史期会被上游修订改写（§1）；做回测/时点时点研究时，可用 A 股的 `cli.forecast.disclosure_rows(symbol)`（`disc.events` 域，markets=[cn]）做披露日过滤：
按 `report_date` 把 `quarter` 档期次键 `YYYY-Qn` 对齐到季末日（`Q1=03-31 / Q2=06-30 / Q3=09-30 / Q4=12-31`）→ 再只保留 `actual_publish_date <= 评估日` 的期次。`actual_publish_date` 为空的行不要纳入（未实际披露）；预约日 `latest_appoint_date` 只是计划，不能当披露日。该配方是消费侧过滤，**不是**上游 vintage/更正版本链——严格 PIT 的源侧版本链仍为已知缺口（BACKLOG）。

运行结果不把该配方升级成“支持 PIT”：返回的 DataFrame 在 `attrs` 中明确
`temporal_coverage="current_snapshot"`、`pit_supported=false`；MCP 将同名字段写入
`meta`。金额同时标明 `amount_basis`：内地/美国为 `as_reported`，港股为
`normalized`（上游折算人民币）；上游未提供的原币和折算信息保持 `null`，SDK 不推测。

### 8.2 消费陷阱二：存储档位跨市场/跨司分裂

| 键 | CN（600519） | hk（00700） | us/银行 |
|---|---|---|---|
| `totalAssetTr` | 真实次/100 | 真实次/100（×100=收入/平均TA 逐位） | 真实次/100（同左逐位） |
| `accountsReceTr` | **真实次**（4307.6） | **真实次/100**（平均应收基逐位） | 真实次/100 |
| `inventoryTr` | 真实次/100 | **真实次**（Tdays 互证逐位） | 真实次/100（COGS/平均存货 逐位） |
| `inventoryTdays` | 真实天数 | **真实天数本体**（00700 存 0.5378 天＝365÷存货周转 678.7 次逐位；×100 得 53.78 是**假天数**，勿乘） | — |
| `equityRatio` | 小数（负债/归母权益） | 小数（00700）但 **00005=×100** | ×100（AAPL 逐位） |

规律（2026-12-02 修订）：Tr 族（`totalAssetTr`/`inventoryTr`）=「分子/平均余额」÷100
（存储层误除 bug，数据供应侧 2026-12-02 确认；消费需 ×100，根治在上游存储层、修复需
版本窗联动下游 `(%)` 标签）；Tdays=365/真实周转次（存储为**天数本体**，无需换算）；
equityRatio 档位跨市场/跨司漂移——消费前必测值域，勿跨市场直算。
已实证基与四面科目不可互推的键：hk `roicYearly` 标 `pending_identify`；
hk `inventoryTr`、us `totalAssetTdays` 为 active（缺省），穷举排除结论内嵌注册表 note
（`inventoryTr` 分子基已由数据供应侧 2026-12-02 补出：收入成本（营业收入−毛利，即
`operatingExpense`）÷平均存货，00700 2025 329,173M÷485M=678.7 次逐位）。

### 8.2b hk 口径攻坚（2026-12-01 第二批：11 键直接升格 + 2 错挂别名独立条目，合计 13）

| 键 | 语义（逐位实锚） | 陷阱 |
|---|---|---|
| `currentAssetTdays` | 流动资产周转**次** = 收入/平均流动资产（差 2.5e-13） | 键名说 Tdays 存的是次；天数=365/本键 |
| `diviRatio` | 最新快照 `dpsHkd` ÷ 期 `epsTtm` × 每司恒定因子（00700 1.107150 / 00005 1.123714） | **跨口径混算**：分子快照、分母期值；历史行复用最新分红 |
| `dividendRate` | `dpsHkd`/隐含股价×100（差 4.3e-13），隐含股价=`totalMarketCap`/`issuedCommonShares` | 真快照截面 |
| `peTtm`/`pbTtm`/`peTtmSq`/`pbTtmSq`/`dpsHkd`/市值族 | **真快照截面**：三司三年各期返回同值 | 历史行给的是最新快照，**不是该期历史估值**；隐含 EPS/BPS 与期 `epsTtm`/`bps` 不同基 |
| `epsTtm`/`bps`/`perOi` | 期口径（逐年变化）；`perOi` 隐含**加权平均股本**（回购致加权<期末） | 与快照族隐含值勿混 |
| **`Sq` 族**（`roeAvgSq`/`netProfitRatioSq`/`roaSq`/`*QoqSq`） | **上年比值 × 100**（原生百分数，四司双年差<1e-12） | Sq = 上年行 ×100，不是本年某值 |
| `taxEbt`（hk） | 实际税率=所得税/税前利润（00700 逐位） | 独立键，**不是** CN `taxrate` 别名 |
| `currentRatio`（hk/us） | 流动比率=流动资产/流动负债（逐位） | 独立键，**不是** CN `ld` 别名 |

保持 `pending_identify` 的键（穷举结论已写入注册表 note）：4 条 `nonoperatingItems`
条目（3 种拼写，映射污染；数据供应侧确认=厂商模板「非运算项目」尾注平衡桶误译，
2026-12-04 已转 deprecated）、`roicYearly`（厂商黑箱透传，2026-12-04 已转
deprecated）、`operate_outflow_other`（跨司映射不同，供应商未给映射表）。原
`grossProfitQoq`/`totalOperatingIncomeQoq`/`npParentQoq`/`kfjlrgdhbzc`/`xsjxlyysr`
已于 2026-12-04 自证升格 active（见 §9.3）。hk `inventoryTr` 为 active
（缺省，见 §8.2 修订——分子基已补出，非 pending）。

注册表待定口径（2026-12-04 S-2 后）：pending 33 键 = 恒空族 22（补映射 13 +
年段保留 9）+ 非恒空 11（`operate_outflow_other` 1 + OCI 7 + NBV 3）；deprecated 15；
active 480；条目总数 528（`test_statements_adapter` 锁死）。

### 8.3 结构性发现（逐位实锚）

- 港式利润表恒等式：`operatingIncome = turnover + otherOperatingIncome`；
  `totalOperatingCost = operatingExpense + saleExpense + manageExpense`；
  `profitBeforeTax = operatingProfit + 分占联营 + 利息收入 + 其他利润项 − 融资Cost`
- 美式间接法现金表：`NCOF = 调整合计 + 营运变动`；调整合计=净利+折摊+SBC+其他调整
- 跨面锚：cf 期末现金 = bs `cashandCashEquivalents`（双市场逐位）
- `roe`/`roa` 分母=**平均**权益/平均资产（00700 归母/平均归母权益 逐位；MSFT 逐位）
- `Sq` 族=上年同期值（2024 行存 2023 值逐位）；比值类 Sq 键部分 ×100 部分口径未定（pending）
- 镜像键跨面歧义：hk 指标面镜像 bs/is/cf 行（`totalAsset` 等）——**不带 statement 的
  适配层反查对这类键返回 None**（歧义契约），消费侧带 statement

### 8.4 银行键族（00005 汇丰）

贷存比族 `loanDeposit`/`loanAsset`/`depositAsset` 等=原生百分数；`perShares`=每手股数
（`lot`，00700=100/00005=400）；`profitAttributabletoHoldersofPerpetual*`=永续证券族。
非金融司的 `loanRateOfReturn`/`depositRateOfReturn`=0（AAPL 实测，是否恒空未证勿挡消费）。

## 9. 已知债务（登记 BACKLOG，按优先级）

1. **kf 面量纲混存（已数值实锚的消费陷阱）**：同面内比率小数（`roe`/`taxrate`）、原生百分数（`roic`=35.04、`roictz` 同比）与坏存储（`totalAssetTr`/`inventoryTr`=真实周转率(次)÷100，实证 360/Tdays=0.618 次 vs 存储 0.00609）三种口径并存——消费侧逐键核对注册表 `unit_kind`/note，勿跨键直算。**2026-12-02 补充**：金融业比率键（`nonperloan`/`ltdrr`/`newcapitalader`/`hxyjbczl`/`bldkbbl`/`jzbjzc`/`zygdsylzqjzb`/`netRoi`/`surrenderRateLife`/`solvencyAr` 10 键）结构体标签(%)但存储为小数（600036 nonperloan 0.0094=0.94% 实证），同属此债。**2026-12-02 量纲修订**：`inventoryTdays`（hk）存储为天数本体（勿 ×100，旧「×100=53.78 天」指引作废，见 §8.2）；Tr 族 ÷100 根因=存储层误除（数据供应侧确认），根治需版本窗联动下游 `(%)` 标签
2. **kf 面不可判定键**（`totalOperatingIncomeQoq`/`netProfitAttrQoq`/`kfjlrgdhbzc`/
   `xsjxlyysr` 4 键）：年度同比、单季环比候选均被数值排除，
   季度面仅存 5 期无法构造单季同比——保持 `pending_identify`，已排除候选记入注
   （2026-12-02 B1 已实证升格 `zzcjll`/`zzcjlltz`：总资产净利率=净利/平均总资产、
   同比=(本期/上期−1)×100；同批升格 `taxrate`/`ld`）。**2026-12-02 数据供应侧已补
   定义**：`xsjxlyysr`=（销售收现−购买付现）÷营业收入（600519 12 位逐位）、
   `kfjlrgdhbzc`=扣非净利 TTM 滚动环比÷100（0.01pp 之谜=单季环比 vs TTM 滚动环比
   之差）、hk `totalOperatingIncomeQoq`/`npParentQoq`/`grossProfitQoq` 同为 TTM
   滚动环比（00700 2026Q3 逐位）——注册表升格另批执行，排除记录保留为过程证据
3. **恒空键族（32 键 `pending_identify`）**：保险/分保 13、证券手续费子项 9、
   银行利息分项 3、其他经营项 7——宽表中系统性未填充，四司实测（平安银行/
   中国平安/中信证券/中国人寿 2024）全 0，含标准 CAS 保险科目（赔付支出/退保金/
   提取准备金等）与证券手续费子项（经纪/承销/资管，其净额已并入聚合列）。
   **2026-12-02 v2 交叉核对**：61 司定向 + 283 司随机样本（2025 年报档）32 键全 0；
   聚合数与年报 PDF 提取源逐位吻合（招行/工行/中信证券），说明 32 子项是供应商
   未提供的细分行。原表误列 `feInterestIncome`/`feInterestExpense` 为恒空——实为
   财务费用项下利息收支（276/268 司非零），已升格 active。v2 摄取侧确认补映射
   或弃列前保持 pending（上游债登记 BACKLOG P1）。**2026-12-02 数据供应侧已逐键
   回复**（上游任务板 FWT-001）：补映射 13（银行 3=综合金融活键、证券 3、保险 4
   IFRS17 下仍活、其他 3=金融表核心行）、年段保留 9（≤2022 有值）、弃列确认
   14+`roicYearly`——注册表逐键处置另批执行，逐键处置见 §9.1
4. 组合面进 fields.json 管线（G6 覆盖 cli.statements.*）
   —— 2026-12-02 调研结论：暂不实施（样本 6 行截断不能当键集源；固定字段表与
   「逐司可变」冲突；现有四市场覆盖棘轮已等效达成）。前置条件见 BACKLOG P2。
5. StatementsAdapter / MCP outputSchema 消费注册表（待接线；现仅适配层/校验器消费）
6. `ops.*`（产销量/产能/经销商等，rptdom 内部域未暴露）未来暴露时按 INTERFACE_SPEC
   路线注册；`fund.segments` 已确认由 catalog 契约完整治理（returns.shape/ranges/units
   齐全、单一命名体系），无需进注册表
7. 上游提取层债务：单位 gate 覆盖面、附注车道三处实现收敛、`note_index` 53 vs
   `NOTE_BY_CODE` 52 码差、deepread 手写政策数据管线化——**2026-12-02 已全部处理**
   （单位 gate=上游 A2 已解决；附注车道复核语义一致；53 码差=SDK 漏登记 `ProL`
   已补 + 伴生清单对账；deepread 政策已管线化），详见 BACKLOG P3。

### 9.1 恒空子项 → 聚合键替代（2026-12-02）

32 个 A 类恒空键在 v2 文档中键存在但恒 0，消费时请改用同文档聚合键（均为 active，
数值经 61 司定向 + 283 司随机交叉核对，聚合数与年报 PDF 提取源逐位吻合）。
**2026-12-02 数据供应侧已逐键正式回复**（上游任务板 FWT-001）：补映射 13、
年段保留（≤2022 有值）9、弃列确认 14 + `roicYearly`——本表处置列已按回复更新，
**注册表逐键处置（升格/年段注记/弃用窗口）另批执行**。跨市场红线（回复原文）：
`operateExpense`/`claimExpense`/`insuranceReserveProvision`/`otherOperatingExpense`/
`gainsLossesfromChangesinFairValue` 5 键在 hk/us 侧活跃消费，弃列仅限 CN 年段，
严禁跨市场同键处置。

| 族 | 恒空键（32） | 聚合替代键 | 数据供应侧回复处置（2026-12-02） |
|---|---|---|---|
| 银行利息分项（3） | `bankInterestNi` / `bankInterestExpense` / `bankInterestIncome` | `interestIncome` / `interestExpense` / `netInterestIncome` | **纠偏：非纯银行行，3 键补映射**——综合金融集团活键（601318 2025 银行利息收入/支出/净额 169,704/(81,042)/88,662M 实证）；纯银行用聚合行即可 |
| 证券手续费子项（9） | `brokerNi` / `securityUnderwriteNi` / `agentSecurityNi` / `financeAdviserNi` / `fundSaleNi` / `fundManageNi` / `recommendNi` / `assetManageNi` / `commissionNiOther` | `netIncomefromFeesandCommissions`（净额）；毛收入 `incomefromFeesandCommissions` 已由 `fees_commissions_income` 的 `composite_hk` 认领（active，BACKLOG P2 更正） | **3 键补映射**（`agentSecurityNi`/`securityUnderwriteNi`/`assetManageNi`，600030 2025 年报锚 14,753/6,336/12,177M——「经纪 14.75B」对应 `agentSecurityNi` 非 `brokerNi`）；**6 键弃列确认**（`brokerNi`/`financeAdviserNi`/`fundManageNi`/`fundSaleNi`/`recommendNi`/`commissionNiOther`，全市场结构化主表无源，仅年报附注有值） |
| 保险/分保（13） | `claimExpense` / `amortizeClaimExpense` / `insuranceReserveProvision` / `amortizeInsuranceReserve` / `extractUnexpireReserve` / `earnedPremiumBalance` / `reinsureIncome` / `amortizeReinsureExpense` / `uninsuranceCi` / `uninsuranceCe` / `uninsuranceCni` / `insuranceBusinessIncome` / `reinsurePremium` | 利润表无一一对应聚合；已赚保费见 `indicators` 的 `earnedPremium`（`fin_indicator` 三险企有值） | **纠偏：4 键 IFRS17 下仍活 → 补映射**（`uninsuranceCni`/`uninsuranceCi`/`uninsuranceCe`/`insuranceBusinessIncome`，601318 2025 实证 43,532/52,235/(8,703)M、2026Q3 保险服务收入 422,944M）；**8 键年段保留**（`claimExpense`/`amortizeClaimExpense`/`insuranceReserveProvision`/`amortizeInsuranceReserve`/`extractUnexpireReserve`/`reinsureIncome`/`reinsurePremium`/`amortizeReinsureExpense`，≤2022 有值、2023+ 新准则无行）；**1 键弃列**（`earnedPremiumBalance`，唯一全程无源保险键） |
| 其他经营项（7） | `operateExpense` / `operateExpenseBalance` / `operateIncomeBalance` / `otherOperatingRevenueItems` / `otherOperatingExpense` / `businessManageExpense` / `gainsLossesfromChangesinFairValue` | 仅 `gainsLossesfromChangesinFairValue` → `fairvalueChangeIncome`（死键→活键，600030 等实证）；其余无一一对应 | **纠偏：3 键为金融表核心行 → 补映射**（`businessManageExpense`/`operateExpense`/`gainsLossesfromChangesinFairValue`，招行 2025 107,952/158,280M 实证；后者 CN 侧同步回填 `fairvalueChangeIncome`）；**1 键年段保留**（`otherOperatingExpense`）；**3 键弃列确认**（`operateExpenseBalance`/`operateIncomeBalance`/`otherOperatingRevenueItems` 恒 0/null 实测） |

注册表状态保持 `pending_identify`（勿当可用字段消费）。回复落地后的执行顺序：
补映射键待上游切模板填充后随注册表处置批升格；年段键补年段注记；弃列键按
`docs/COMPATIBILITY.md` 走弃用窗口后再考虑移除（引入弃用态需同步校验器/适配层/
测试三处基线）。

### 9.2 逐键处置执行（2026-12-04，S-1 批）

§9.1 的逐键回复已落地到注册表，引入第三态 `deprecated`（此前只有
`active` / `pending_identify`）。三处基线同步：

| 基线 | 改动 |
|---|---|
| 校验器 `tools/validate_statement_fields.py` | `STATUSES` 加 `deprecated`；新增 `DEPRECATED_SCOPES`（`all`/`cn`/`cn_pre2023`/`rptdom`/`note`）；`deprecated` 条 must 有 `note`（弃列依据），CN 限定必须写 `deprecated_since` |
| 适配层 `src/wmshare/statements_adapter.py` | `statements()` 摘要从 active/pending 二分改为 **active/pending/deprecated 三分**（此前弃用键会被算进 active，显得可用） |
| 测试 `tests/test_statement_fields.py` | `test_always_empty_family_ratchet` 放宽为「pending 或 deprecated」；新增 `test_fwt001_three_way_dispatch`（弃列 10 / 年段 9 / 补映射 13 三组棘轮）与 `test_deprecated_scope_never_all_for_cross_market_live_keys`（跨市场红线） |

**本批实际处置 24 键**：

- **弃列 15 键 → `deprecated`**
  - 全市场弃列 10（A 类恒空，结构化主表无源）：`broker_ni`/`finance_adviser_ni`/
    `fund_manage_ni`/`fund_sale_ni`/`recommend_ni`/`commission_ni_other`/
    `earned_premium_balance`/`operate_expense_balance`/`operate_income_balance`/
    `other_operating_revenue_items`
  - B 类 4 键（厂商模板尾注平衡桶**误译**，映射存在但语义错误）：
    `nonoperating_items_bs`/`nonoperating_items_us`/`nonoperational_items_hk`/
    `cf_nonoperating_items` —— 归 `MISWIRED_DEPRECATED` 白名单，允许带 composite 键
    全市场弃用（与「活键不得全市场弃用」红线区分：误译型不是活键）
  - C 类 1 键（黑箱透传，分子分母口径不可验证）：`roic_yearly`
- **年段保留 9 键 → 仍 `pending_identify` + note 前置【年段保留】**：`claim_expense`/
  `amortize_claim_expense`/`insurance_reserve_provision`/`amortize_insurance_reserve`/
  `extract_unexpire_reserve`/`reinsure_income`/`reinsure_premium`/
  `amortize_reinsure_expense`/`other_operating_expense`
- **补映射 13 键 → 仍 `pending_identify` 不变**（待上游切模板填充后升格；现在升格会暴露恒 0 字段）

**跨市场红线（已在测试里机器化）**：全市场弃用除 `MISWIRED_DEPRECATED` 白名单外，
不得同时带 `composite_hk`/`composite_us`——防止把 hk/us 活键一起砍掉。
`operate_expense`/`gains_losses_fair_value` 属补映射组（未弃用），红线安全。

**未做的部分（明确登记）**：补映射 13 键升格（前置=上游 v2 摄取切模板）；
弃用键的物理移除（按 COMPATIBILITY 走 ≥1 MINOR 弃用窗口 + 下一 MAJOR 移除）。

### 9.3 S-2 收尾：C 键自证升格 + note 纠偏（2026-12-04）

**方法（零 EC，生产库只读）**：`datastore.fin_indicator` / `fin_cashflow` / `fin_income`
近 12 季（600519 + 00700）。先由累计值差分得单季，再 4 季滚动得 TTM；TTM 环比
= TTM(本期)/TTM(上期)−1。旧登记曾把「累计同比」「单季环比」当候选，均不匹配；
本次两种构造分别实算后，五键定义全部逐期命中。

| 键 | 自证定义 | 对拍（示例 2025-12-31） | 量纲 |
|---|---|---|---|
| `kf_kfjlrgdhbzc` | 扣非归母净利 TTM 滚动环比 | −0.0870814557461 = 82.293/90.143−1（600519 10 期） | ratio |
| `kf_total_operating_income_qoq` | 营业总收入 TTM 滚动环比 | −0.0542598458275 = 172.054/181.933−1（600519 10 期） | ratio |
| `kf_np_parent_qoq` | 归母净利 TTM 滚动环比 | −0.08561036932437 = 82.320/90.027−1（600519 10 期） | ratio |
| `kf_gross_profit_qoq` | 毛利 TTM 滚动环比（hk） | 0.04355030287166 = 422.593/404.957−1（00700 12 期） | ratio |
| `kf_xsjxlyysr` | （销售收现−购买付现）÷营业收入 | 1.021927260362（600519 10 期；分母=营业收入非营业总收入） | ratio |

**★量纲更正**：五键全部存小数（−0.087081 即 −8.71%）。此前 BACKLOG「4 个 kf 键
应为 percent」与 2026-12-02 注记「原生百分数存储」均为误判，本轮以逐期对拍作废，
`unit_kind` 全部保持 `ratio`。`operate_outflow_other` 供应商未给映射，维持 pending。

**note 纠偏**：`确认弃列` 句实际在 31 个键中（12 补映射 + 9 年段保留 + 10 已弃用；
`reinsure_premium` 无此句）。本批改前 21 个为 FWT-001 实际处置（补映射 12=活键待
切模板、年段 9=≤2022 有值），已弃用 10 个保留原文。10 个上游未回复键（OCI 7 +
NBV 3）note 统一追加「FWT-001 未覆盖，判定暂不处置」。

**状态基线（S-2 后）**：pending 33（恒空 22 + 非恒空 11）/ deprecated 15 / active 480，
条目总数 528 不变。测试新增 `test_upstream_defined_keys_now_active`、
`test_unreplied_keys_no_action_declared`；`kf_gross_profit_qoq` 从 hk pending 族
移入 active 族。

### 9.4 FWT-002 扩行单：受限现金/附注级行补齐申请（2026-12-30 起草；**12-30 用户裁决=上游提取层暂不动，自实施路径挂起**——工单文本与证据链留档，解挂后按请求 1 直接实施）

来源=批4 EV 桥值覆盖探针（12-29~30）：宽表锚点实测
600519/00700/AAPL/COIN/MSTR/KO/O/DAL/WMT/600036/000002（`datastore.fin.balance`
最新期），三候选行逐一核判后**仅一行立案、一行撤案、一行转问询**。

**请求 1（cn，立案）附注节新增「所有权或使用权受到限制的资产」（首项=使用受限的货币资金）**

- 现状：cn 主表（CAS 标准模板）无受限类行——600036/000002/600519 宽表 0 个
  restrict 类键（现金类键仅 `monetaryfunds`/`cashdepositpbc` 等）；附注车道
  `rptdom.NOTE_BY_CODE` 53 节也无此节（有 `notes.monetary`/`notes.lease_liabilities` 等）
- 依据：证监会年报格式准则要求披露「所有权或使用权受到限制的资产」明细表，
  标准披露全公司适用；受限货币资金为其首项
- 建议结构化行：`notes.restricted_assets`（明细行=项目/账面价值，输出 `net_end`）
- 锚点：600519 2026-09-30 货币资金 499.27 亿（宽表 `monetaryfunds`），其中受限
  部分以附注明细为准
- 消费面：`$RESTRICTED_CASH` cn 分支（当前显式 nil 禁兜 0）→ `ev_bridge.restricted_cash` 覆盖 cn
- **口径红线**：受限货币资金 ⊆ 货币资金（披露口径拆分，非新增资产行）——本节仅
  入附注车道，**不得并回/改动主表行**（主表 `monetaryfunds` 原样保留，资产=负债+
  权益恒等式不动）；消费侧禁止与 `$CASH`/货币资金累加（重复计算），仅作 memo/
  展示与披露拆分用途

**请求 2（us，问询）附注级行覆盖主表不列示公司**

- 现状：宽表 face 行（`restrictedCashandOtherCurrent/Noncurrent`、
  `capitalLeaseObligationsCurrent/Noncurrent`、`longterminvestments`）只对
  **主表列示该行**的公司有值——COIN 89,158,000 / MSTR 1,671,000（受限现金
  列示者）有值 ✓；AAPL/DAL/WMT/KO/O 全 0（主表不列示，披露在附注：AAPL 的
  finance lease liabilities、KO 的权益法投资归 `otherinvestments` 混装行 20.71B）
- 问询：对「租赁负债（ASC 842 附注明细）」「权益法投资（ASC 披露）」能否出
  附注级结构化行覆盖主表不列示公司？模板代价大则请给可行性结论即可
- 消费面：`$LEASE_LIAB`（AAPL 类现为 nil）/`$RESTRICTED_CASH` us 覆盖面；us
  `$RESTRICTED_CASH` 现绑 `$RCOC`（face 行）不动

**撤案 1（us 受限现金 balance 行）**：12-29 探针曾判「`$RCOC/$RCON` 四票跨行业
全 null → 恒空候选定案、列扩行单」——**锚点选择偏差**（AAPL/DAL/WMT/O 四票均为
主表不列示公司），宽表列存在且对列示公司正常填充（COIN 89.2M / MSTR 1.67M
实证，12-30 终核）→ **撤案，无需扩行**。教训：判「恒空」前先抽披露形态对立面
锚点（列示者/不列示者各若干），四票同行业向不可定案。

跨市场注记：hk 无请求（`$RCCE` 独立报表行，00700 84 亿实证已在链）；本单不涉
既有键处置，无 FWT-001 弃列红线问题。指标层复验：us.COIN 经网关 eval 因公共池
IP 限流未完成，证据链=宽表字段非零值 + `$RESTRICTED_CASH` us 分支 `$RCOC` 直通
（`sys/metric/us/ev_bridge.xs:18`），下个 metric 批接入时补 live 复验。

**顺带登记（下个 metric 批）**：us `$RESTRICTED_CASH` desc「源键恒空」表述过时
（仅 script 内部注释/目录，用户面逐码页为 cn 行不受影响）——下批随 desc 级联修正。
