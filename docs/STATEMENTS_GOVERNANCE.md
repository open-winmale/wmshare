# 财报提取内容治理契约（Statements Governance）

状态：已定稿 · 起版 4.9.6 批次 · 契约源 `src/wmshare/_catalog/statements_fields.yaml`
（校验器 `tools/validate_statement_fields.py`，CI 执行经 `tests/test_statement_fields.py`）

---

## 1. 治理对象与暴露链路

财报（定期报告）提取内容经四层暴露：

| 层 | 入口 | 行键命名族 |
|---|---|---|
| 目录域 | `fund.statements.yaml`（rptdom 8 函数） | snake_case（`total_revenue`）+ 树视图 UPPER 码（`TA`/`GM`） |
| 组合门面 | `cli.statements.*`（7 方法，用户主入口） | composite 宽表 camelCase（`totalAsset`/`operateCost`） |
| MCP | `wmshare_statement`（8 actions） | 同组合门面 |
| 文档/示例/夹具 | docs/API.md、examples、replay 夹具 | 同上层 |

同一科目最多四套键名并行（历史演进而成，键名本身不改动——键名是返回合同）。
治理 = 把映射与口径收口到统一注册表，而不是改键。

## 2. 三轴模型

1. **科目轴（是什么）**：`statements_fields.yaml` 统一科目字典——canonical id /
   中文名 / 报表归属 / 展示层级 / 附注目录码 / 树码 / composite 键 / unit_kind /
   caliber / status。分类词汇全部复用 `taxonomy.yaml` 与 `UNIT_VOCAB`，不造新词。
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

- 单复数漂移：`inventories`（rptdom/注册表 canonical）vs `inventory`（composite）
- 旧名沿用：`advances_from_customers`（rptdom id）实为「合同负债」（composite `contractLiab`）
- composite 拼写瑕疵：`userightAsset` / `unassignRpofit` / `assignDividendPorfit` /
  `monetaryfunds`（小写 f）——宽表原文键，勿修
- `reportYear`：宽表混入的元数据列（`kind: meta`，消费侧过滤）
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

## 8. 已知债务（登记 BACKLOG，按优先级）

1. **kf 面量纲混存（已数值实锚的消费陷阱）**：同面内比率小数（`roe`/`taxrate`）、原生百分数（`roic`=35.04、`roictz` 同比）与坏存储（`totalAssetTr`/`inventoryTr`=真实周转率(次)÷100，实证 360/Tdays=0.618 次 vs 存储 0.00609）三种口径并存——消费侧逐键核对注册表 `unit_kind`/note，勿跨键直算
2. **kf 面不可判定键**（`totalOperatingIncomeQoq`/`netProfitAttrQoq`/`kfjlrgdhbzc`/
   `xsjxlyysr`/`zzcjll`/`zzcjlltz` 6 键）：年度同比、单季环比候选均被数值排除，
   季度面仅存 5 期无法构造单季同比——保持 `pending_identify`，已排除候选记入注
3. **恒空键族（33 键 `pending_identify`）**：保险/证券子项列族与银行利息分项在
   宽表中系统性未填充——四司实测（平安银行/中国平安/中信证券/中国人寿 2024）
   全 0，含标准 CAS 保险科目（赔付支出/退保金/提取准备金等）与证券手续费子项
   （经纪/承销/资管，其净额已并入聚合列）——上游债：列未填充，登记 BACKLOG
4. 组合面进 fields.json 管线（G6 覆盖 cli.statements.*）
5. IndicatorAdapter / MCP outputSchema 消费注册表
6. `ops.*`（产销量/产能/经销商等，rptdom 内部域未暴露）未来暴露时按 INTERFACE_SPEC
   路线注册；`fund.segments` 已确认由 catalog 契约完整治理（returns.shape/ranges/units
   齐全、单一命名体系），无需进注册表
5. 上游 上游提取层：单位 gate 覆盖面、附注车道三处实现收敛、`note_index` 53 vs
   NOTE_BY_CODE 52 码差、deepread 手写政策数据管线化
