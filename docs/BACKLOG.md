# 服务端候选与卫生窗待办（未排期）

> 仓纪律：`CHANGELOG.md` 的 `[Unreleased]` 保持为空（发版抽取器要求，见
> `tests/test_changelog_section.py`），未排期项一律登记在本文件。
> 本清单由 2026-11-19 消费端盘点产出，均不改现有合同；落地后应在此标记
> 状态并同步 CHANGELOG 的对应版本段。

## 工具门禁候选（2026-12-23 标准沉淀批登记；G1/G2 已于 2026-12-24 落地 ✅）

> 来源：futures.bars 日频补 3 列收口批（script `3003f150` / wmshare `e3eaf48b`）。
> 两条均为「文档标准已立（AGENTS.md 防坑清单 10-13 / INTERFACE_SPEC §7.3）、机器化待做」的候选。

| # | 事项 | 验收判据 |
|---|---|---|
| G1 ✅ 2026-12-24 | `gen_data_calendar` 兄弟仓缺失时从静默 SKIP（退出 0）改为显式告警：`gen_coverage` 检测到 `update_calendar.source_missing=true` 且非首次生成时至少 warn-only 提示 diff 异常（本次曾静默把 coverage.json 烤成占位、假删 1,797 行） | worktree 嵌套场景下重烤后能从命令输出/退出码看出日历未生效；`gen_coverage --check` 对占位塌缩给出可判读信号 |
| G2 ✅ 2026-12-24 | units CHECKS 注册表新增期货涨跌不变量：`change1 ≈ close − pre_settle`、`change2 ≈ settle − pre_settle`（容差与空值语义按 §6.1 硬约束；基准缺失行跳过） | futures.bars/daily 两面启用后全量 pytest 绿；上游口径漂移能被最早信号拦截 |

> G1/G2 落地注记（2026-12-24）：G1 两工具均为 stderr WARN、退出码不变（worktree/CI
> 单仓场景合法路径不受影响）；G2 启用前全量生产扫描——`mkt_futures_daily` 163 万行
> change1 违例 0/change2 违例 1（0.04 元，上游 1 位小数中间值舍入痕）→ 容差定为
> 0.05 元；`mkt_futures_kline` 日频暴露面 c1 24.4 万行/c2 25.3 万行零违例零假 0。
> 两面挂 `futures_change`（`futures.daily` 行键为 `trade_date`，不挂 date_iso——
> 该检查只认 `date` 键）。

## 后续计划·四轨（2026-12-18 起，基线 4.48.3）

> 依据：28 类对账（本文件 §D）+ 12-18 live 复测 + 上游进展。
> 排序原则：**先摘「SDK 自己就能摘的果子」，再等上游；每项都写验收判据，
> 没有判据的不进计划**。人日按单人估算，不含联调等待。
>
> **事实 / 假设 / 估算分列**（`~/AGENTS.md [0]`）：
> 事实（有工具输出为证）——`O`=2026-03-13、`00823`=2026-07-28、AAPL/00700=2026-12-17；
> `hsi` 原始 trend 无 `quality` 键；600519 `$RF`=1.68%/`$WACC`=8.09%；00700/AAPL
> `$RF`=3.5%/`$BETA`=1；十年回补 884,847 行、57.8% 票深达 2018；采集主机无外网出口，
> 而美股 PDF 抓取当前是**直连**境外站点。
> 估算（未验证）——全部人日。假设（需验证才可当结论）——按日游走可把覆盖率推到 90%+；
> 受控通道的抓取成本可接受。
>
> **编排口径**：凡需跨仓动作的事项，一律按「采集与调度 → 脚本读面/指标 → 网关生效 →
> 本仓契约与发布」自底向上推进，本文件只记**本仓可核验的结论**；某事项在链路上没走到
> 最后一步，只能标「已声明」，不得标「已修」。

### 轨道 E · 受控抓取通道（前置，先于一切境外数据项）

采集主机**没有境外出口**，而境外站点（SEC 归档、招股书 PDF、交易所站点）是美股披露与
十年回补的唯一来源。因此境外抓取一律改为「**队列 + 本机 worker 拉取**」：

- 服务端是队列的**唯一写者**：任务入队、状态流转、终态判定全在服务端；
- 本机 worker 只做三件事：认领任务 → 抓取 → 上传对象存储；状态回写经内部接口校验后落库；
- 租约机制（认领 + 续租 + 超时回收）保证本机关机/休眠不会产生僵尸任务；
- 失败进 `failed` 终态，不回流排队，避免死循环重磨。

| # | 事项 | 验收判据 |
|---|---|---|
| E1 | 美股 PDF 抓取从「采集主机直连」改为「入队 + 本机 worker」，且**复用既有文档队列的状态机**（新增拉取能力车道，不新开第二套队列）——该队列同时是对外 PDF 文档技能的取数面，另起队列会出现两份真相。**状态：已上线（12-19）——服务端部署 + 本机常驻 worker 持续归档中，抽样成功率 >99%（失败仅为失效旧链接，按 attempts 进终态）；具体数字以运行日志为准，不在本文写死** | 采集主机无外网时队列仍能出清；失败显式记 `egress_unreachable`，不再伪装成渲染失败；对外技能能正确显示「拉取中」中间态 |
| E2 | 队列化范围扩到按日游走回补、招股书 PDF、境外交易所站点 | 每类任务带能力标记与限速（SEC 每秒 ≤10 请求、带 UA 与联系邮箱） |
| E3 | 队列监控入 `STATS_CHECKS`：待领龄期、积压量、租约超时回收数 | 积压超阈值告警；超时自动回收 |
| E4 | 幂等与终态：唯一键（申报主体 + 申报编号）；失败终态可枚举 | 重跑不产重复行 |
| E5 | 凭证边界：worker 只持队列读 + 内部接口写令牌，**无数据库直写权限** | 越权写入被服务端拒绝 |
| E6 | worker 可用性：开机自启、断线重连、版本自检；**跑在维护者本机**（可能休眠/关机） | 本机恢复后自动续跑；离线期以「worker 离线」告警，不误报为数据缺失 |
| E7 | 对外技能同步：文档库技能说明补「美股文件由拉取车道处理、`downloading` 为正常中间态」，走技能仓校验与版本 bump | 技能侧文档与实际状态机一致；不出现「一直 pending」的用户感知 |
| E8 | **主机白名单 fail-closed**：无境外出口的采集主机与缓存主机**不得**成为拉取车道的消费者——服务端按 `host` 白名单拒领（缺省即拒），不是靠部署约定 | 把两台无出口主机误配成该车道时，认领被服务端拒绝并留审计字段「谁领的」；迁移期间旧的直连抓取调度必须先停，否则白烧重试次数 |
| E9 | 拉取通道离线时的对外语义：待拉取龄期超阈值显示「等待拉取」而非无限 `pending` | 用户侧不会再看到永远排队的文档；告警只报「通道离线」，不误报「数据缺失」 |

### 轨道 A · SDK 侧可独立完成（不依赖上游排期）

| # | 事项 | 对应 28 类 | 人日 | 验收判据 |
|---|---|---|---|---|
| A1a | 上游新增函数**分拣**：逐个判 internal / 暂不暴露 / 收编，产出清单（不写码） | — | 0.5 | 清单落本文件；每个新面有一句「对标外部成熟目录四件（提供什么/名称/参数/返回）」 |
| A1b | 按 A1a 清单收编（清单重生成 + 计数级联 + 测试基线 + 新接口验收模板） | — | 1.0~2.0 | 清单与上游一致；`test_catalog`/`test_guard_baseline`/`test_audit_drift`/`test_mcp_apis` 基线同步；README/AI/GUIDE/llms 计数一致 |
| A2 | 行情时效**复用既有语义**：MCP 已有 `data_freshness=live/stale/unknown`（默认 7 天），本项只补「交易日历口径 + 门面层透出」，不新建第二套 stale 定义 | P0-2 | 0.5 | 同一票在 MCP 信封与门面 `attrs` 判定一致；`O`/`00823` 必 `stale`，AAPL/00700 必 `live` |
| A3 | ~~`empty_reason` 扩档~~ **✅ 四档已随 4.59.0 发版（12-28 复核 `contract.py:775`：`no_data/not_applicable/stale/fetch_error`）**；`not_disclosed`/`zero` 两档诚实留空待上游信号（客户端猜=伪造归因，contract.py 注释既定）——残项归上游依赖，不再占 SDK 人日 | P0-7 | ~~1.0~~ 0 | ~~五档各有单测与样本~~ 四档已发版；两档等上游 |
| A4 | 美股披露/招股书读面：**在既有 filings 域内扩市场并新增函数**（不新建 namespace，受 §1.5 双暴露禁令约束）；前置 = E1/E2 已出清 | P0-5 / P0-6 | 2.5 | 24 只美股样本能取到申报编号/表格类型/文件日/对象存储链；未拍摄面显式登记；EC 档位 live probe 后入成本模型 |
| A5 | 港美三表 `currency`/`noticeDate` 复验（上游代码已实现，卡在部署/热载） | P0-4 | 0.2 | `00700`/`AAPL` 出现四键 meta 行且币种与 `$CCY_FIN` 一致；同步更新 §B 状态 |
| A6 | `quality` 字段「当前恒 `unknown`」写进目录 note + INDICATORS 锚，防机构误读为已分级 | — | 0.2 | `cat.function("index.trend")` 的 note 明示上游无源；文档不再暗示已分级 |

#### A 轨改动边界（计划门禁，写码前先报备）

| # | 要碰的文件 | 接口动作 | 明确不碰 |
|---|---|---|---|
| A1a | `docs/BACKLOG.md`（清单） | 无 | 不动 `_catalog/generated/*`、不动任何域 yaml |
| A1b | `_catalog/generated/{inventory,metrics}.json`、新增/修改的域 yaml、`tools/validate_catalog.py`（三分类）、`docs/{API,fields,openapi,coverage}.json` 等生成物（**只经 `gen_*` 重生成，不手改**） | 仅新增/迁出，不改既有函数签名 | 不改既有函数返回结构；不给新面加 `markets` 宽于实际能力 |
| A2 | `src/wmshare/mcp/core.py`（共用常量）、`contract.py`/门面 `kline.last`/`bars` 出口、`tests/`、对应域 yaml | `attrs`/信封内新增 `as_of`/`stale_days`/`stale`（additive，不改既有键） | 不新建 stale 常量；不改行表列；不改异常语义 |
| A3 | `src/wmshare/client.py:336-341`、`src/wmshare/contract.py:646`、`docs/COMPATIBILITY.md`、`CHANGELOG.md`、相关域 yaml、样本 | `empty_reason` 枚举扩张（additive 取值） | 不搞新旧值双轨；`no_data` 保留原义不重命名 |
| A4 | `_catalog/domains/disc.filings.yaml`（扩市场 + 新函数）、门面、`tests/replay_client.py`、`docs/COMPATIBILITY.md` | 同域新增函数 + `markets` 扩 us | 不新建 namespace；不改既有 cn 返回结构；不上未 probe 的成本档 |
| A5/A6 | `_catalog/domains/market.index.yaml`（note）、`docs/INDICATORS.md`（生成）、本文件 §B | 无（纯声明） | 不改运行时代码；不在 README 加数字 |

#### A1a · 上游新函数分拣清单（2026-12-26 初分；判据=函数定义文件+双暴露禁令+收编模板）

inventory 522 vs 目录 493 → **隐藏 29**（`python tools/validate_catalog.py` 运行时打印为唯一真源：
`inventory 反向差集：29 个未收录面（内部 helper 22 + 待收编公开面 7）`），三分桶：

| 桶 | 数 | 明细与处置 |
|---|---|---|
| internal（积木/物化/规整） | 22 | `board.cl_merge/cl_slice/materialize`、`income.materialize×3`、`fred.iso_date`、`segments.clamp_limit/dim_to_ui_tab/normalize_dim/normalize_source/take_limit/ui_tab_to_dim`、`segments.query_products/query_business/query_region/query_income`、`moneyflow.query_valid`、`margin.latest`、`pdf_doc.locate/period_from_title`、`kline.bars`——全部登记在 `tools/validate_catalog.py::INTERNAL_HELPERS`，不进任何门面 |
| 维持不暴露（DEFERRED_SURFACES） | 7 | `bank.coverage`（全库扫描式看板，逐行 status 已够用）、`sw.metric_catalog/cross/series/series_many`（硬前置=上游回填未执行）、`pdf_doc.locate_multi`、`intl.fmt_filings` |
| **收编候选** | 0 | **本批清空**——上表 7 条全部有硬前置（见下），不再列为「可立即收编」 |

> **账本权威性**：`tools/validate_catalog.py` 的 `INTERNAL_HELPERS`/`DEFERRED_SURFACES`
> 是机器真源，本表是派生清单，两者不一致时以代码为准（本行旧版写「494 / 隐藏 28 /
> internal 12 / 候选 12」三处均与代码账本不符，12-26 按运行时打印校正）。
>
> **7 条 DEFERRED 的硬前置**（逐条实证，勿当「随时可开」）：
> - `sw.metric×4`：上游回填未执行（现库仅 ~30 天，2026-10-29 起，API 文档宣称 2016 起不实）。
> - `pdf_doc.locate` / `locate_multi`：host 侧 `get`/`locate`/`read` 三能力全是 `ScopeOpsRead` +
>   `GrantApprovalRequired`（`winmale/internal/xscapability/pdfdoc/register.go:48-81`），
>   而各档位 scope_tiers 均不含 `ops:read`——P6 停写后新文档会落进「Mongo text 已摘且召回不可用」。
>   这是上游授权批前置，不是本仓能单独闭环的项。
> - `intl.fmt_filings`：美股申报行整形助手，暴露需先核字段边界与回放。
> - `bank.coverage`：全库扫描（2,000+ 文档），与逐行 `status` 信息重叠，宁缺毋滥。

### 轨道 B · 上游采集/指标层（需跨仓立项，SDK 只能声明）

| # | 事项 | 对应 28 类 | 阻塞影响 | 优先级 |
|---|---|---|---|---|
| B1 | `$RF`/`$BETA` 分市场化：港美用对应国债 + 个股滚动 Beta（CN 已动态） | P0-8/P0-9 | **DCF/WACC 类估值在三地不可用**，这是全库最贵的缺口 | P0 |
｜ 深化（12-26，**Beta 物化诊断已出结论：NO-GO**）｜**撤回原「接线即可」判断**。实测 89 只 A 股 `$BETA_HS300`：原始 beta 中位数 **+0.126**（理论应≈1.0）、**33% 为负值**；Blume 调整（0.67β+0.33）后中位数 **0.415**——**已低于 clamp 下界 0.5**；clamp[0.5,2.0] 后 **64% 落 0.5 下界**、中位数就是 0.500。10 只锚点票（银行/公用/白酒/券商/成长/周期）相对排序**完全正确**（工行 −0.43、招行 −0.29、长电 −0.28 为负；中信 +0.53、宁德 +0.89、紫金 +0.68 为正），说明**有真实信号但存在系统性水平偏置**。**技术根因已定位**：`RANGE(cursor.ds(252,"now"), $CLOSE_AR_DAY)` 的末点取到 `18.57`（工行后复权 2024 年水平），而 `store.latest("kline_after")` 当前值 `21.15`（`kline_sas=2026-09-30`）——**两端日期网格不一致，回归把不同年份的收益对齐相减**；且个股腿用 `$CLOSE_AR_DAY`、基准腿用 `m_idw_close_ar_day`（加权口径），两腿价格源本身也不同。**若真接线**：8/10 锚点票 Ke 下调 **3.25 个百分点**（beta 1.0→0.5, ERP=6.5%），是引入系统性低估而非改善。**结论：不做物化**；挂账注释改为「需先修回归输入口径（日期网格对齐 + 两腿同源），非接线工程」。修回归口径属引擎级改动（`AT`/`RANGE` 语义），另立批评估。HK/US 更远——`AT(index.*)` 全仓只消费 `index.hs300`，hsi/sp500 从未做过日频收益序列｜
｜ **实验定案（12-28 批3 三方对拍，10 锚点票）**｜**「引擎级」判断被证实、脚本级修法被证伪**。三方=引擎现值 vs 引擎腿重算 vs 库内后复权×官方 000300 真值：①`fin.factor_beta` **本身无缺陷**（腿重算 10/10 与现值一致）；②根因坐实为**引擎级日历网格**——`cursor.ds(252,"now")` 返回 `2026:D361→D110` 即 **252 个日历日 ≈ 仅 175 个交易日**，周末/假日位平价填充致两腿各含 **82~87 个零收益（34%）**，同窗真值对拍 Beta **系统性向 0 收缩中位 ~21%**（紫金 0.56× 最狠）；符号与排序 10/10 保持（工行真值 −0.42 属风格市真实负 beta）；③基准腿=`SUMWEIGHTED` 合成加权指数（非官方 000300 收盘）为第二口径偏差。**脚本层修法证伪**（任何 RANGE/cursor 表达式继承同一网格语义）→ 修回归输入口径属引擎级另批；物化接线维持 NO-GO（真值下 4/10 负 beta，Blume 后 clamp 低估风险不变）。**丙兜底已落**：`$BETA/$BETA_HS300/$IDW_BETA_HS300`+Alpha 族 desc 口径警示（script `e7203033`/`0e8568eb`/`8fdd9d78`、wmshare `294ff3c0`，INDICATORS/llms/API/server.json 全链重烤、基线 3056→3066）；顺带修收割器点目录污染（worktrees 陈旧副本覆盖主树 desc、source 指进 worktree 实证 81 文件）｜
| B2 | EV→股权桥调整链（净债务/少数股东/受限现金/租赁/可转债/稀释股数） | P0-10 | EV/EBITDA 只能做倍数，做不了目标价 | P0 |
｜ 调研（12-26，同日深化更正）｜script `$EV = $MV/$CR_CM + $SETL`（少数权益/其他权益工具/有息负债/总现金已并入）；~~缺口在科目行、方案=源侧摄取扩 4 行~~ **更正：4 行键在 script from_db.json 已有映射**（租赁负债三地齐——cn CurB.leaseLiab / hk 融资租赁两行 / us capitalLease 两行；受限现金 hk `$RCCE`、us `$RCOC+$RCON`（US 为「受限及其他」混装行口径偏宽须注记）；长投三地有且 begin.xs 已有 `$LEIT` 三市场合成胶水；稀释股本三地无键仍需 净利/dilutedEPS 反推须声明）；**真缺口=registry 别名认领 + 值覆盖探针**（statements_fields.yaml restricted_cash 只挂 composite_hk、long_term_equity_investment 无 composite_us；探针证实恒空的键才向数据供应侧发扩行单）；方案=探针+registry 认领（1 人日）+ script `$NET_DEBT/$EV_MARKET/$TARGET`+受限现金/租赁统一码（1.5 人日，`$EV_MARKET` 市场口径与既有 `$EV` 账面口径并存注释写边界）+ wmshare 收编 valuation.ev_bridge+七 gen+基线（1.5~2 人日）≈4~4.5 人日｜
｜ **值覆盖探针（12-29 批4 段一）**｜live 实测（600519/00700/AAPL 三锚 + DAL/WMT 扩抽样，eval 真值）：①租赁负债**三地齐且有值**——cn `$LELB`（600519 1.96 亿）、hk `$FLLC/$FLLN`（00700 56/146 亿）、us `$CLOC/$CLON`（DAL 60 亿/WMT 237 亿；AAPL 全 null=无此行公司诚实 nil，非缺陷）；②受限现金：hk `$RCCE` ✓（00700 84 亿），**cn 无 balance 键**、us `$RCOC/$RCON` 四票跨行业全 null（AAPL/DAL/WMT/O 房托）→ ~~恒空候选定案、列扩行单~~ **12-30 终核改判**：us 列撤案（列存在且对列示公司填充：COIN 89.2M/MSTR 1.67M 实证；四票全 null 系锚点偏差——均为主表不列示公司，教训=判恒空须抽列示/不列示对立锚点），cn 立案=附注节「所有权或使用权受到限制的资产」结构化提取（附注车道 53 节亦无此节）→ **FWT-002 工单文本已起草于 STATEMENTS_GOVERNANCE §9.4 待提交上游**；③长投：cn `$LEIT` ✓、hk `$EAVU/$EJVU` ✓（00700 3,136/64 亿）、**us 无 balance 键**（仅损益 `$EIIL`）＝composite_us 缺口实锤 → 扩行单或维持 begin.xs `$LEIT` 合成胶水；④**稀释股数账本更正：us 有直接键 `$HRBN`**（AAPL 147.2 亿股与真实年报一致；ADS 变体 `$DWAN`），cn/hk 无键 → 净利/dilutedEPS 反推维持并须声明。registry 现状：restricted_cash 只挂 composite_hk ✓、long_term_equity_investment 缺 composite_us ✓。段一产出=探针记录+扩行单候选清单；段二（script 统一码）从租赁/受限现金/稀释股数三件开工｜
｜ **段二统一码落地（12-29，script a7a83c28+8a04531e 双提交已部署 pipeline-7621；wmshare 4.60.0 待发）**｜新码 6 个三市场：`$LEASE_LIAB`（cn `$LELB` / hk `$FLLC+$FLLN` / us `$CLOC+$CLON`；探针实证三地 `$IBD`=TL−NIBD 兜底构造已含租赁全量——cn 含 $NL1Y 内租赁流动，另加即双计）、`$RESTRICTED_CASH`（hk `$RCCE` 独立报表行实证——$CASH 四桶分解 2401.2+412.2+2159.4+98.7 逐位吻合且 84.06 亿不在其中；cn 无键显式 nil 禁兜 0；us `$RCOC` 恒空真键绑定）、`$DILUTED_SHARES`（us `$HRBN` 直接键；cn/hk 净利/稀释EPS 反推 12.51 亿/91.83 亿股真值核）+ shared 组合码 `$NET_DEBT`（有息−总现金）/ `$EV_MARKET`（市值+少数+其他权益+净债务）/ `$TARGET`（摊薄每股，桥反推）。验收全绿：`$TARGET` 桥自检 1257.63 元/364.75 CNY/339.37 USD ≈现价三中三；`$EV_MARKET` 与 `$EV` 恒等三地成立；旧码冻结对拍 `$IBD/$CASH` diff=0；`$WACC` 三市场 8.09%/10.27%/11.34% 合理带。验收抓出 1 缺陷即修：`$LEASE_LIAB` 双键全 nil 加法吞 0（8a04531e 显式 nil，防坑13）——cn 字面 nil METRIC 注册通道验证可行。顺带根治收割器 splitCallArgs 括号开头参数断参 bug（METRIC 尾段『/ $DILUTED_SHARES』被当 desc）——23 个存量垃圾 desc 修复（`$AMPLITUDE`/`$BIAS_5~60`/`$AVG_*`/`$*_WEIGHTED` 从运算残片恢复真名，仅文案零值影响）。计数级联：script catalog 3072→3078 / wmshare 3066→3072 / 四基线 + 手面（README/GUIDE/METRIC_ADAPTER/SKILL/QUICKSTART_EN/server.json）+ 跨仓计数同步完成（open-platform sdkMetricsFull 3056→3072 两版漏同步一并补齐 de832fb；winmale-v2 generated.json 同步 2601b5c6，seoAssets 守恒 5/5 绿）+ inventory 反向差集新登记 10 个待收编面（上游语义化批 maps 族，validate_catalog DEFERRED 正门）。段三（wmshare 收编 valuation.ev_bridge 组合面）待开工；扩行单三行待发｜
| B3 | FCF 拆 FCFF/FCFE（剔除一次性处置回款） | P0-11 | 现金流估值两条路径都不可用 | P0 |
｜ 调研（12-26）｜现状 `$FCF = $NCFO - $CLAR + $DLAL`（+处置长期资产回款即本项要剔除的一次性项）——**$FCF 口径修正属已暴露精选码行为变更，须走 COMPATIBILITY §3/§6 登记**；拆分科目基本齐（利息费用 CN 有 $FIE、港美随 B1 明细项；净借款三地有；有效税率 METRICPAIR 三地有），方案=复用 ev_base 已修好的利息 TTM/税率钳制，≈2~3 人日｜
｜ 深化（12-26）｜净借款三地键已锚（cn `$RLCH-$PDCE`、hk `$NBIO-$RBBI`、us `$NBIO-$DRMA`）；$DLAL≥0 → 修正方向恒为减项=历史序列整体下移，抽样幅度量化（20 票×近 5 年 |ΔFCF| 分位，锚 600519 不跳变+一家重处置票验证方向）是客户沟通唯一缓冲不可省；下游共享估值基座 `m_biz_fcf_xs`（商业模式页「自由现金/净利近 5 年」）已确认一处引用须列入回归面；TTM 变体 memo 键须 `:v2` 后缀防旧口径残留；金融股 `_m_is_general=false` 诚实 nil；收敛 ≈2.5 人日｜
| B4 | `O`（12-28 已回补）/`00823`（2026-07-28）单票停更根因：单票覆盖 + 退市/改码探测 | P0-1/P0-2 | 会让任何按市值筛的样本静默偏斜 | P0 |
｜ 根因实锤（12-26 定位、12-28 收口）｜**①池子层已修并已部署（12-26 核实）**：`index_cons_fetch.py:505` 的 `US_EQUITY_NAME_WHITELIST`（8 票 REIT）在 `97d9d32c`，远端执行机 dags 目录 HEAD 实测 = `97d9d32c`，且文件内该常量命中 2 处（定义+引用）；库内实测 **`O` 已回到 usall 池**（票池快照全量 28,570 行，命中 `{"ABBR":"O","CODE":106,"NAME":"Realty Income Corp"}`）——「票池挤出」已闭环。**②行情断档已回补（12-28，生产写经批准执行）**：airflow CLI 触发 `market.us.kline_daily.daily`（conf：symbol=O、force_days=270、backfill_start=2026-05-01、phase=all），run `manual__2026-12-28T01:01:38` **success**（freshness 探针因 12-25 圣诞休市耗尽 6 轮后按设计过闸；跑中单票 30min）；mongosh 实证 `us.O` 新增 **165 行**（2026-05-01 起全段补齐），SDK 双读 `kline.last("O")`=**2026-12-24 close 59.93 量 184 万股**（12-25 库内档为 overnight 归属日、真实成交非假日占位），与同批 SPG（12-24 close 223.62）完全对齐——回补前为 2026-03-13/64.44。**00823=HK 主表系统性不收房托**（00823/00405/02778/87001 四票全缺）→ 根因进一步定位为**港股主表接口无证券类型字段**（该接口只回代码/名称/中英文全称/拼写/市场类别/上市状态与日期/交易单位/ISIN/币种共 12 项，**无 security_type**），而 `HK_LISTED_FS = "m:128 t:3,m:128 t:4"`（`index_cons_fetch.py:464`）是**死路径**（仅测试/联调在用，生产港股池走主表接口）——故不是扩 fs 参数能解，须换源；归轨道 C-2 主表扩类前置｜
｜ **批3 根因反转 + 修法落地（12-28）**｜四跳探针实锤（上游 hk_basic 源→hkall 池→raw→ref_info）：**上游 `hk_basic(list_status=L)` 全表 2,785 零房托**（四票单查全空=排除在源头）；hkall 池 2,785 无四票；raw 表反有 2024 旧档（00823 仅 19 字段无 LISTING_DATE，radd 单票历史残留）；`datastore.ref_info`（17,735 行，V2 档案真身）无四票=profile 400 直接落点。**上游 F10 `RPT_HKF10_INFO_ORGPROFILE` 空 filter 全量 6,891 行对房托数据完整**（00823 实测有档），判据圈定 **11 只真房托**（5 位数字码+**ORG_TYPE 空**+行业含房地产投资信托 **或** 名称含信托/REIT+上市日非空+名称无 B/N 票据后缀；反例 05057/40088/40977 票据、CMU 票与 00079/00296/00618 错分普通公司全剔除）——此前「须换源」修正为「**主表链路可承，缺的是宇宙发现与判据入口**」。修法已落（airflow `65bb1ed9`；**12-29 review live 回放抓出上线判据 13 只＝漏 87001（行业空）+混 3 错分公司（缺 ORG_TYPE 判据），`5f910cc4` 修正后回放恰 11 只已发布验证**）：`tasks/hk_reit_universe.py` 宇宙发现 + `init_missing_baseinfo` hk 分支并入判据（复用补爬→process_base_info→catalog_maps V2 桥→ref_info，skip 窗外旧档自然重拉），9 单测含噪声反例与错分负例；**生产写闸门 `hk_reit_universe_enabled` Variable 默认关**，启用后下次调度自愈建档 11 票。验收（12-29 闸门启用+手动触发自愈链实测）：**ref_info 11/11 在册**（00823 listingdate=2005-11-25、87001 经名称通道入册、orgtype 空=判别落点，updated_at=09:20 建档时刻）——采集侧闭环 ✓。**读面残留（引擎域）**：`info.profile("00823")` 仍 400「undefined variable symbol」——对照实验实锤引擎符号绑定**非 hkall 池驱动**（池外老票 hk.00007 metric eval 成功）、也非 K 线驱动（00823 与 00007 同为 2026-08-02 周线档）、新增 ref_info 行 21 分钟+15min 轮询周期未生效 → **引擎符号快照不随 ref_info 增量刷新**，刷新路径待 kernel 域定位（cursor 绑定闸在 superevaler 更深处，另批）。hkall 池行数不变 ✓（2,785）｜
| B5 | 按日游走补重申报人（1,750 票，卷宗上限截断） | P0-5 | 十年回补覆盖率 57.8% → **假设** 90%+ | P1（需 E2 通道就绪） |
｜ 深化（12-26）｜E1 已上线（12-19 部署、成功率>99%）→ 前置已满足；方案=复用 egress 车道加 `edgar_fts` 任务型（主机白名单/租约/attempt 机制零改动）+ worker 令牌桶 8 req/s（FTS 上限 10/s 带 UA）+ UA 复用既有 SEC 合规串并把 efts 域加进既有域匹配；游走窗 2010-01-01→2016-12-20（元数据缺口段；FTS 覆盖仅 2001 起且早年索引质量弱，首窗实测 2010-2013 命中率不足则改走 submissions 全量 JSON +0.5 人日）；幂等键=CIK+accession 去横杠 `$setOnInsert` 保首插时间戳、入库后自动被既有申报文档增量腿接走**下游零改动**；≈4~5 人日、元数据全窗 ≈1 个 worker 工作日（PDF 全文回补另计走既有车道断点续跑）｜
| B6 | `bank` 五面收编 + 金融垂直填列（32 恒空键） | P1-21/P1-22/P1-28 | 银行/保险/券商三条线全断 | P1 |
｜ 台账更正（12-26 实证）｜**五面已收编四面**（bank.metrics/series/board/metric_ids 2026-12-22 进 fund.bank 域，validate_catalog 注记为准），仅剩 `bank.coverage`（全库扫描式看板）维持 DEFERRED；32 恒空键根因=v2 摄取只填聚合行未填金融业子项，FWT-001 处置已备案（补映射 13 键待上游切模板=三线全断的实解，弃列 15 已 deprecated、年段 9 pending）；剩余工程=源侧切模板+金融股重抓（3~5 人日，上游）｜
｜ 深化（12-26）｜切模板工单正文已可发上游（提取管线仓）：宽表加金融业扩展列段（照专项域 label_hint 预筛先例）+ 概念词表 13 aliases + **行级判据**（报表出现「利息净收入」或「手续费及佣金净收入」聚合行→判金融表挂扩展列集；行业分类只预筛不裁决——跨行业集团 601318 是主验收锚）；三项硬门槛=①归一层四条兜底封死（聚合净额反填子项/镜像键跨面歧义/尾注平衡桶误译/恒 0 哨兵穿透）②升格回退序（先回填→probe 三锚点非零→注册表 13 键 pending→active→文档重烤；模板路由冲突时行级判据全命中才胜出）③金融股重抓幂等键=stock×period×domain；**映射纠偏：「经纪 14.75B」对应 agentSecurityNi 非 brokerNi**（600030 年报锚值 14,753M 唯一判据，做反会把净额当毛额）；验收=601318（银行 3+保险 4 双覆盖）/600030（证券 3）/601288（银行 3）最新年报期 13 键全部非零非恒 0；IFRS17 下保险 4 键与 2023 前年段语义断裂勿混入本批｜

#### B1 选型对比（`~/AGENTS.md [1]` 重大歧义先出对比表）

现状事实：`$BETA` 目录声明 `markets: [cn]`，但港美实测仍返回 1（无市场守卫）；
`$BETA_HS300`/`$IDW_BETA_HS300` 是**相对沪深 300** 的单基准 Beta，港美无对应基准；
美债 10Y 可取（`us_macro`），港股无同级政府债序列（待验证）。

| 方案 | 做法 | 成本 | 风险 | 结论 |
|---|---|---|---|---|
| 甲（推荐） | 上游指标层把 `$RF`/`$BETA` 分市场化：US=美债 10Y、HK=可用港币利率代理并**显式声明来源**、BETA=个股滚动窗口 vs 本地基准 | 上游 1 项立项 | 口径责任在上游，可审计 | **要做** |
| 乙 | SDK 自算：取美债 10Y + 自算滚动 Beta 造第二条 RSE | 2~3 人日 + 每月维护 | 港美缺本地基准指数与个股 Beta 序列，自算即**重复造轮子 + 口径漂移**（违反仓库 AGENTS 最高优先级） | **不做**（除非甲被拒且客户强需，才做独立命名 `research_proxy`，绝不冒用 `$RSE`） |
| 丙 | 维持现状，只在目录/INDICATORS 显著警示「港美 RF/BETA 为常数，DCF 结论不可用」 | 0.2 人日 | 无 | **兜底必做**（与甲并行） |

### 轨道 C · 行业垂直专项（均为建库，非 SDK 可解）

按「机构付费意愿 × 现有原料」排序，**每项单独立项**，不做批量承诺：

1. **保险**（EV/NBV/CSM/偿付能力）——三地全缺，寿险/财险必须分表。缺口段（12-26 深化，轨道 C 调研代理）：**「0→1 建契约」不成立**——报表抽取管线已有 6 张保险契约实证在仓（nbv_ev/solvency/premium_income/investment_assets/channel_mix/claims_payout，2026-09 平安 2025 年报实证建约：NBV 36,897 百万/EV 928,630 百万/NBV 率 28.5%）；真断点=多票覆盖 + rpt_dom 域化（ins.* 三域）+ 暴露接线。最小闭环 4~5 人日（601318 平安/601601 太保/601628 人寿/601336 新华/601319 人保五票——**勘误：601688 是华泰证券应归券商线**；CSM 需新增一张表级契约）。季度偿付能力（各司 IR 页+中保协）为里程碑二 +3 人日；IFRS17 结构化源不引（v2 宽表 13 保险键恒空实证），年报 PDF 深读为唯一车道
2. **地产与 REIT**（项目现金流/NOI/FFO/AFFO）——比数据更深一层：港股主表**连房托标的都没收**（`00823`/`00405`/`02778`/`87001` 全缺），`O` 行情停更；要先把证券类型扩到 trust/REIT，才谈得上 FFO/AFFO 口径。缺口段：**修复顺序必须先主表扩类（2~3 人日）后口径**（FFO=净利+折旧摊销−资产处置±权益法调整，可由现有三表近似+专章补齐）。**12-28 前置落地**：主表扩类代码已进建档自愈链（见 B4 批3 段），待闸门启用建档 11 票；security_type 判别以 `orgtype 空` 为自然落点（上游 ORG_TYPE 房托恒空实证）
3. **资源与周期**（储量/成本曲线/矿山寿命）——A 股有经营域储量底子（ops.reserves schema v1.76，255 股普查面已落地），港美零。缺口段：CN 的③建库④暴露已通，断在**港美②采集**（S-K 1300/JORC 均 PDF 源，头部 30~50 票深读 3~5 人日）；成本曲线①源缺
4. **生物医药**（适应症/临床阶段/专利到期）——纯建库。缺口段：**源最规整**（ClinicalTrials.gov 公开结构化 API+Drugs@FDA+Orange Book，NCT 号主键），断在②③采集建库全新域（ingest DAG→`bio.pipeline` 域→读面，5~8 人日；境内出口可达性待验证，不可达走 E 队列）
5. **科技与消费 / 公用与基建 / 券商资管**（P2，按客户需求触发）

### 轨道 G · 杂项登记（2026-12-26 调研批新增）

| # | 事项 | 现状/根因 | 处置 |
|---|---|---|---|
| G1 | comtrade 断源核实（**12-26 定性完成**） | 月度线断源段=201210–201512 共 44 个月（上游停报，getDA/preview 双重实证，`comtrade_annual.py:4-7`）；**年度补线已在库**（`cn_comtrade_annual_hs` 1992-2024 共 33 期）+ 13 国镜像在册 | 定性=月度缺口段源侧停报、年度兜底已建；公开口径按「月度缺 44 个月+年度补线」声明，不再记「断源」 |
| G2 | CODE_STORE 键注册 | script/sys/macro/query.xs 实测 **195 键**（12-26 逐行计数复核；非 "~40"，早前记 196 差 1） | 重新圈定范围（全量 or 宏观常用子集）后登记 |
| G3 | 全球指数键位 | 欧美日等全球键位无登记；已有的相近项=12-18 港美指数估值暴露批（market.index 13 个主题键） | 新需求立项（可搭 B1 Beta 基准扩展车） |
| G4 | `intl.issue_info` 空转腿（**12-26 实测定案**） | **US 腿实有已消费**（us_stock_issue_info→issue.*）；**HK 腿 raw 在库 2,910 行且最近有 run、但 cleaning:null**（hk.issue.PROPS 无清洗写入，mongosh 12-26 实证）；docs/API.md 描述全写美股、示例却是港股码（自相矛盾） | 文档改以美腿为主+港腿诚实标注（raw 有、清洗断）；HK 腿补清洗=采集侧小项可搭车 |
| G5 | 站点 metricsCatalog 滞后 | 站点生成器路径假设停在旧 winmale/scripts 布局（语料已迁 script 仓）；Jerry 树与本机树双向分叉（raw_unique 4195 vs 4076），本机树直跑 -536（screen.xs 表常量语法生成器不认）+414 码 | **跨仓协同**：统一 origin/main 为唯一语料源 + 生成器补表常量解析；勿直接改 CANDIDATES 指本机树重跑（AGENTS.md:25 警示） |
| G6 | R8 服务端根治 | INDEX_QUERY_SPEC 谓词编译期对 field_exprs 校验（所有客户端受益）；SDK 预校验已落（4.58.0） | 上游 winmale/script 立项；SDK `_terminal_5xx` 加新错误串 |
| G7 | R9 重校准探针批 | 档位样本是无质押空集票；有记录票 ≈5.9K EC/票量级 | 单独窗口 2~5 万 EC：行业聚合面找高质押行业→成员票→逐票鉴别→limit 三档实拍定档；同批核 query_pledge_detail（同空样本口径） |

### 轨道 H · 有源未暴露登记（2026-12-26 调研批新增：源在采/清洗档在库、读面零消费）

> 判据：采集任务在册（airflow task_catalog）+ 清洗档在库（alt.bssaa，12-26 mongosh 实证），
> 而 script 四读面树（sys/assets/web_echo/xs）零引用。暴露需源名中性化 + 新接口验收模板全链。

| # | 项 | 源侧证据 | 消费现状 | 处置 |
|---|---|---|---|---|
| H1 | 资金流清洗档 5+1 族（ths 644K docs/535MB、cntths 47.8K、indths 11.2K、dc 2.30M docs/2.1GB、inddc 130K；**mktdc 清洗档在库为零**——任务在册无产出） | raw `cn_stock_moneyflow_ths/_dc` 系 **与既有 `cn_stock_moneyflow` 同源同族（独立行情数据源，task_catalog type 同一）**，任务 @daily active（catalog:6355-6541）；**清洗档全部新鲜（12-26 mongosh last=2026-12-25）** | script 只读 `moneyflow.PROPS`（sys/moneyflow/const.xs:4，对照库 11.56M docs 同日新鲜）；6 族清洗档零消费 | 先圈定对拍（dc/ths 族 vs 既有面增量与粒度）后收编；units 台账（额=元）；mktdc 先查采集侧无产出根因 |
| H2 | HK 六族披露面（executive/exchangehold/equity_change/employee/askcibizreview/gphghgmx） | **清洗档全部在库且新鲜（12-26 mongosh：exchangehold 698,517 docs/903MB、gphghgmx 93,876、equity_change 91,121、askcibizreview 72,178、employee 22,621、executive 2,806）**——注意真实库是 **`datastore.alt_bssaa_hk`**（V2 schema：`symbol` 前缀 `hk.<fam>.<TYPE>.<code>`，非 `name`），`hk.bssaa` 为 0 | **✅ 逐腿判定完成（12-26 批 B-2，e92578c2）**：exchangehold 扩 HK（markets [cn,hk]，live 00852 取 5 笔；无 EXECUTIVE_NAME/TRADE_WAY/JOB_TITLE/EXECUTIVE_RELATION 四列已声明恒 nil）；equity_change 本就支持 HK（00852 total_shares=2,123,364,090；HK 无「流通股份」已声明）；gphghgmx 由 buyback.snapshot 聚合消费（不新建面，§1.5），旧「本域无港股回购数据源」声明已纠错；employee **不补**——props 是繁体自由键值（员工总数/全職/30歲以下/女/男）与 CN typed 不同构，既有 boundary 声明准确 | 剩余：executive/askcibizreview 已双市场覆盖无需动；本期无未闭环腿 |
| H3 | 招股书 cn 清洗档 `prospectus.PROPS` | raw `cn_stock_prospectus` 3,583 行在库仍更新（config.py:7092-7110）+ PDF OSS daily 上传 | 四读面树零消费；公开面 `disc.pdf_doc` 按 title 可检索（600519 3 hits/OSS ready），kind 过滤不支持 | 完整性核对+元数据读面（见 28 类 §D #6）；kind 词表扩「招股说明书」=可选增强 |
| H4 | text 清洗档（新闻联播/主要财经门户 7×24 `text*.LIST`） | textcctv 3,976 docs 新鲜（12-25）；**门户快讯两族（`textflash*`）清洗档仅 20 docs（近空转，12-26）**；textgov 在库为零 | sys/text 直读 raw（init.xs:12-16）是实际读路径，清洗档近乎空转 | 降级：清洗档暴露价值低（快讯走 raw 直读已足），仅登记 |
| H5 | `msy.LIST` / `xingtun.PROPS` / `zyjgcgtj.PROPS` | **近休眠：msy 8 docs、xingtun 1 doc（12-23）；zyjgcgtj 958 docs 且 2026-11-30 后停更**（采集任务在册；zyjg 兄弟族 zyjgggmx/zyjghytj 已接 5+2 处，唯此族漏） | 四读面树零引用 | 降级：msy/xingtun 量级可忽略；zyjgcgtj 停更根因+是否值得接，登记待拍板 |
| H6 | HK 季频两任务活性对账盲区 | `hk_basic_stock_employee`/`hk_equity_stock_equity_change` 在册 @quarterly（catalog:8240-8300） | **不在 coverage.json/DATA_CALENDAR.md**（采集日历未覆盖） | 日历补登 + 新鲜度探针 |

### 轨道 D · 契约与治理债

| # | 事项 | 说明 |
|---|---|---|
| ~~D1~~ | ~~审计 verdict 口径统一~~ **已闭环 2026-12-26**：LIMITS §6 增口径对照段
（现行=12-17 尾批新分类器 `DECLARED-OK 922 + SCALAR 35 + NIL 7`，未定论 3；历史快照
=12-16 旧分类器 `DECIMAL-RAW 210 / RAW-NOTED 394 / NO-DATA 86`，含已根修误报），
unit_audit_summary.json superseded 段落机器可查；两套数字标注不同日期/分类器/桶语义禁混用 |
| D2 | 上游同步 SLA | 上游提交后 24h 内不做清单重生成，本仓清单检查必红（12-18 实例：上游两次提交导致 484→516）。要么排进例行，要么把该检查降为「维护者本地必跑、CI 跳过」并写明 |
| D3 | 版本上报一致性 | 4.48.2 已修客户端版本上报；把 MCP 侧与客户端侧两条路径用断言锁在一起 |
| D4 | 批 4E 遗留四项（2026-12-26 验收报告登记） | ①P3-2 CZCE `pre_close=0.0` 哨兵读侧域级守卫 **✅ 已落地（12-26：`_guard_czce_pre_close` CZCE 域 `<=0→None`、`_raw` 如实透出、FIELD_CONVENTIONS 注记）**；②P3-1 服务端对单边 `begin`/`end` 静默按无区间处理——script 补受控 400（未动；**12-28 落点已勘定**：`sys/futures/query_bars.xs:159-180` 单边静默进 store.query，修法=两端都给或都不给、报错式同 `kline.bars:300`；归批5 小件）；③P3-3 cost_estimate note 增补「首取含截面物化一次性成本」**✅ 已落地（option.bars note）**；④INE basic 档缺 `trade_date_part_1` 复合唯一索引（五所同族已升级、INE 分支漏）——生产写两步（建复合唯一+降级旧索引）**✅ 已落地（12-26 T+1 回查补建，batch4 postmortem T+1 行留证回滚点；12-28 getIndexes 复核：INE basic 档复合唯一 {trade_date,part} unique ✓ + `trade_date_1` 已降普通 ✓，daily 档按「复合唯一存在=chunked-ready / 否则 day 表 trade_date_1 唯一」规则核对无误）** |

### 轨道 R · 路由批实测登记的数据面缺陷（2026-12-25，AI 亲和性双路径实测产出）

> 来源：裸 SDK vs SKILL 双代理 6 任务轨迹 + 覆盖度/路由电池（183 探针）；
> R8/R9/R11 为 2026-12-26 闭环复测新增（原拟 R10「diagnose 重跑双计费」经用户校准撤项：
> EC 本身不固定，memo/结果缓存有命中与失效两种状态，重跑计费差异属预期行为，不作为缺陷登记）。
> 均为数据面/服务端问题，不在 SDK 侧修复范围；SDK 侧已把文案与文档口径改为实测真值。

| # | 缺陷 | 实测证据 | 建议处置 |
|---|---|---|---|
| R1 | `macro.query` 静默截断：n=24/120 实际只回 10 期（docstring 承诺 1–48、SKILL 承诺「不静默截断」，双违约） | 2026-12-25 控制组：6→6、24→10、120→10；**12-26 live 复验通过**：`$GD_PX_AGENCY` n=24 返 16 期（>10 帽已除）+ `meta.truncated=True`/note「数据覆盖仅 16 期（请求 24 期）」 | **已闭环**：script `94927cd3` listbs 显式 ysas.num（根除 10 帽）+ SDK `meta.truncated`/note 标注（`a6b62ff1`） |
| R2 | `$TSF_STOCK` 双通道分裂：`macro.asof` 返 0（上游兜 0 哨兵穿透）、`indicator.get` 同码返 4.68e14 元真值 | 同日双通道对拍；**12-26 live 复验**：asof 不再返假 0（改 nil 诚实）、indicator.get 仍 4.68e14 | **假 0 已根除**（script `94927cd3` asof 三守卫）；双通道值差（asof=None vs indicator 有值）=宏观序列无财报期概念根因残留，随 5.0.0 评估 |
| R3 | hsgt 南向三列（south_money/ggt_ss/ggt_sz）25 个交易日冻结 ±0.5% 窄带 | 2026-11-20~12-24 逐日序列（北向同期剧烈波动）；**12-26 定性完成**：上游源直连现值与库内逐日全等（south 55,1xx~55,4xx 百万窄带、ggt_ss 32,4xx~32,6xx）——上游发的就是慢变量形态，非停更/填充 | **定性=上游口径变更**：处置走替代源立项（行情站港股通资金流摘要接口建南向采集腿，源名不入公开文档）；airflow 冻结探测器已入 data_guard（定性落地后调阈值防告警疲劳）；SDK boundary 已声明疑点；回补无意义（上游同口径）不执行 |
| R4 | 北交所日 K 历史断档：920982 深度只到 2023-12-29（挂牌→2023-11 两码皆无）；旧码 832982 读 2024+ 触发量纲 DataError（脏行） | 锚点 limit=1 二段探针 | 上游回补或 coverage.json known_gaps 声明 |
| R5 | `$INDEX_AMOUNT_DAY/WEEK/LAST` 三码 400 undefine（目录可搜到、一选即炸）；`$ID_ADP` 静默 None | 抽样 31 码存活 27；**12-26 复测定案**：三码实为 scope=index 会话码（taxonomy scope=index），个股会话 400 属预期——SDK 拦截+逐码页指路已落（`a6b62ff1`），「死码」定性降级为「个股会话不可调」；`$ID_ADP` 个股/指数会话均静默 None | 三码维持 scope=index 处置；`$ID_ADP` 逐码页+码表 ⚠️ 静默警示已落（gen_indicators `MANUAL_SILENT_NONE`，INDICATORS 重烤）；上游 status 修正随提取侧 |
| R6 | `cat.metric()` 只回 {code, cn} 无单位/描述；159/391 公开函数 cat.function 无 params（L1 条目）；`$*_LAST` 与 hist_stats 的 as_of 锚点口径不一（报告期 vs 交易日） | 双代理轨迹两路独立抱怨 | **已闭环（12-26 复核）**：①`cat.metric` 四源合并（基础+精选组+taxonomy sidecar+units 台账）+ `anchor` 字段（`catalog.py:380-405`，`tests/test_catalog.py:221-241` 锁住）；②`cat.function` 投影 inventory params（`catalog.py:255-258`）——实测 **50 个无 params 条目全部 `max_args==0`（真·零参），"接受参数却看不到合同"归零**；③`hist_stats` 明确 `as_of_semantics="trade_date"`（`api/__init__.py:3761`，`tests/test_units.py:391-392`）。残量=上游提取侧参数描述质量（非 SDK 投影问题） |
| R7 | SkillHub wm-data/wm-xs 与 SDK skill 三面分叉互不引用（$GDP 万亿 vs 元标注、龙虎榜 supported vs unsupported、346 vs 3056 码表） | 12-25 SkillHub 包解包对拍 | **已闭环**：wmshare `gen_publish_facts.py` 事实快照（`264b9e52`）+ skillhub `check-published-facts.py` 门禁进 validate.sh（`042bf729`，12-26） |
| R8 | `screener.query` 对「目录已知但选股索引未物化」的码静默 count=0 且按扫描计费；目录未知码则客户端 CatalogError 0 EC——同一「质押进选股」证伪意图，一发 0 EC、一发 45,668 EC，行为与成本双不对称 | 12-26 闭环复测双侧：`$EQUITYPLEDGE_PF_TSR`→客户端拦截 0 EC；`$EQUITYPLEDGE_PF_NUM > 0`→服务端扫描 count=0 计 45,668 EC | **SDK 侧已闭环**：未物化码本地拦截已落（`api/__init__.py:2674-2720`，`code="metric_not_materialized"`，发出前 fail-fast，0 EC；docstring `:2626-2628` 已声明「目录有码 ≠ 索引已物化」）。**服务端根治仍挂 G6**（INDEX_QUERY_SPEC 谓词编译期校验，所有客户端受益） |
| R9 | `equity.query_pledge_summary` 成本档位的实测样本选了无质押记录票（茅台→空集 155 EC/票档位）；有质押记录的票要拉历史行，量级不同（pathB2 实测约 5,916 EC/票量级，且受缓存命中/失效影响浮动）。档位口径对「有记录票」场景不具代表性，易误导取数规划 | 12-26 pathB2 task6：cost_estimate 108~248 EC/票 vs call_batch 20 票量级差异 | 模型文案注明「档位按空样本口径，有记录票量级另计」；后续重校准时用有记录样本 |
| R11 | `$BONUS_RATE_TTM_LAST`（股息率 TTM）与 `$BONUS_TTM_RATE_LAST`（股利支付率）词序反转、语义全异，路径 B 实踩「差点用错码」 | 双码 `cat.metric` 实证：cn 分别为「股息率(LTM·报告期)(%)」「股利支付率(%)」 | **已闭环**：精选组消歧注记已落（`fund.indicators.yaml:150` R11 注释 + `disc.bonus.yaml:28` 交叉指路）；SKILL.md:242-244 明写两者量级差（股息率 0.03~0.05 / 支付率 0.5~0.9）与「词序差异是刻意设计」；`cat.metric` 现已回显 unit/note（R6a） |

### 轨道 F · skillhub 暴露面（2026-12-19，方案 B 定稿）

本周五新域（spot 现期表 / disc.holdings 主力六类 / fund.holdings 逐基金 / disc.survey 调研 / futures.inventory）SDK 侧已全量对接；skillhub 侧 12-18 P0 已落地（函数分片 2655 收编、wm-xs 域库表 23→32 域、wm-data 路由五条 + 「期货全市场扫描」口径修正为「行情单合约、库存已支持」）。分层收尾：

| # | 事项 | 状态 | 升级/降级判据 |
|---|---|---|---|
| F1 | `wm-fund-portfolio` L1 新技能（holdings/latest/periods + symbols≤20 批量） | 已落地 | call_log 出现「某票被哪些基金持有」高频查询 → 立项反向穿透（现只有基金→股票单向，反向需建索引，禁笛卡尔积） |
| F2 | `wm-shareholder-structure` 收编六类（`include=institutions6`，1.6.0；技能层出 canonical `hold_num`） | 已落地 | — |
| F3 | spot / survey 保持 P0 指路（wm-data routing + discover vfunc） | 已决策 | `wm-discover` vfunc 命中或对应自然语言 query 稳定出现 → 升 L1；指路行长期零命中 → 降 discover-only |
| F4 | `hould_num` 拼写债（上游 HOULD_NUM typo；wmshare 4.40 已公开） | **登记未动** | skill 层已 canonical；wmshare 侧改名走 Breaking 批次（skill+sys+yaml+下游 grep，不设双名期） |

### 里程碑

| 里程碑 | 内容 | 判定 |
|---|---|---|
| M1（本周） | A6（已发）+ B4 定性（已落账）+ E1 上线（已部署并常驻运行） | 剩余：旧直连任务拆分下线、存量死链清理、24h 吞吐观察 |
| M2（下周） | **E1/E2 上线** → A2 + A3 + A5 复验 | 无外网环境下队列能出清；过期行情可见；缺失原因可分；**港美币种 12-26 live 落地（A5 ✅，两键非四键）**；~~E2/A2/A3 未动~~ → **A2/A3 已随 4.59.0 发版落地（COMPATIBILITY §4.6：门面 attrs 时效三键 + empty_reason 四档；12-28 复核确认，本行原「未动」为过期账）**；E2 未动 |
| M3（两周） | A4（美股披露/招股书读面） | **申报读面已落地（intl 域 4.49.0/4.50.0）**；招股书读面定形待建；成本档位实测入模型 |
| M4（月度） | A1b 收编 + B1/B2/B3 立项 + C 轨首项（保险）拍板 | 上游给出排期或明确「不做」，二者都写进本文件 |

### 每里程碑的验证命令（提交前必跑，`~/AGENTS.md [3]`）

```bash
ruff check .                      # 或 .venv/bin/ruff
python tools/check_leak.py
python tools/validate_catalog.py
python tools/validate_doc_spec.py
python tools/validate_field_spec.py
python tools/validate_examples.py
python tools/check_version.py --check
python tools/guard_coverage.py --min 0.25
python -m tools.audit_units drift --strict
python tools/gen_api_docs.py --check   # 其余 gen_* --check 同批全跑
mypy
pytest -q --cov-branch --cov-fail-under=85
```

已知允许红项（必须能说清原因，否则视为回归）：`tests/test_drift.py::test_extractor_check_no_drift`
——上游前进而本仓未同步时必红（12-18 实例：上游两提交 → 484→516）。除该项外**不接受任何红**。

### 人工验收 checklist（本仓无法自动验证的部分）

- [ ] 港美三表 meta 的上游改动是否已部署到生产（本仓只看得到结果，看不到部署单）
- [ ] 上游是否已有美股披露读面与预热缓存（A4 前置，防重复造轮子）
- [ ] `O`/`00823` 停更属采集侧哪一环（需数据库/调度权限）
- [ ] `bank` 五面收编后是否与 `docs/STATEMENTS_GOVERNANCE.md` §9 金融业口径冲突
- [ ] B1（`$RF`/`$BETA`）上游是否接受立项——不接受则本文件改记「不做」，不再重复评估
- [ ] 本机 worker 的常开条件（休眠/关机策略）与 SEC 请求的联系邮箱

### 流程约束（本仓 + `~/AGENTS.md` 对齐）

- `~/AGENTS.md [4]`：**未经明确指令不推送远端**。审计/修复类改动一律只留本地，等指令再推。
- `~/AGENTS.md [5]`：**不读取凭证文件**；探活一律走 `Client.from_env()`。
- **一任务一会话**：跨会话开工前先读本节 + §D 对账表当 checkpoint；并发会话同工作树时，
  提交前先 `git status` 核对，只 `git add` 自己改的文件，禁 `git add -A`。

## 2026-12-30 全盘调研逐域对拍基线（40 域；报告 `.workbuddy/reports/FULL_PICTURE_SURVEY_20261230.md`，gitignore 内部报告，含对标平台名）

> 三轮调研（三仓盘点 → 状态账逐节对拍 → 逐域比较）落账；全程只读零 EC。对标平台名只在
> 内部报告与 `.internal/PARITY_*.md`，本节保持中性化。

**40 域状态分布**：★独有 4（income 收息 / pdf_doc 公告 PDF / spot 现期表 / workout 契约套利）
+ ✅对齐或领先 33 + 🟡部分对齐 3 + **整域缺口 0**（缺口全部下沉簇级）。
🟡3 域差什么：`bank`=四面已收编但 32 恒空键=源侧切模板未执行（B6）；`financing`=清洗采样档
对老票/旧事件覆盖有限（boundary 已声明，非全量发行明细）；`survey`=滚动窗 <14 月（公告线兜底已声明）。

**簇级 P0（数据已在库、纯暴露/对拍，零~机械人日；全部已有归属，本轮盘点收敛）**：
1. ~~轨道 H1 资金流清洗档 dc/ths 族对拍后收编~~ **12-31 修正：撤销——12-11 已有用户裁决
「本批不做，登记待需求证据」（个股 THS/DC 与 moneyflow.bars 同能力备选口径，§1.5 双暴露
禁令；重开条件=点名要 THS/DC 口径或工单证据，见 4.35.0 批实证段）**。本行与 12-26 轨道 H1
「先对拍后收编」表述冲突，以 12-11 用户裁决为准；mktdc 零产出根因随裁决一并挂起。
2. 宏观四组指标码注册（三峡/EIA/JODI/名酒；照搬 CCTD/PFSC 的 METRIC 注册通道）
3. 名酒一批价量价族（:2265）
4. G4 `intl.issue_info` HK 腿清洗（raw 2,910 行、cleaning:null）
5. 招股书 cn 元数据读面 + kind=招股说明书过滤（28 类 #6；raw 3,583 行 + PDF OSS 在库；12-31
注：script `333a8504` 已支持报告类型/形式/期间过滤——先探针核招股书覆盖度再定改动量）
6. W2-4 指数日频市值/换手率序列暴露（源接口有字段、series 只出 d/pe/pb——先探针确认）

**本轮新登记待核（账实矛盾）**：CN 退市日期两账矛盾——`market.stocks.yaml` boundary
（API.md:5852）声明「上游无退市日期源」，但 12-09 取证实证 `../airflow/tasks/base_info/cn_suspend_tags.py`
日更写 `ref_info.extras.SUSPEND.delist_date`。两者必有一错，当时批 C（退市字段暴露）未执行。
**★12-30 取证裁决＝12-09 结论正确、boundary 声明错误 → 批 C 重开（🔴a 纯暴露）**：生产实况=
`datastore.ref_info` **`data.extras.SUSPEND`**（V2 `data` 包装层——顶层 `extras.SUSPEND` 查不到，
12-30 第一轮探针因此误判「零文档」，靠 12-26 长跑日志拉回；查 V2 集合必查 `data.*` 内层）：
**631 文档（480 退市 + 151 停牌）**、日更新鲜（`base.cn.suspend_clean.daily` 05:00，12-30 run
`cleared=358/updated=355/delisted=347`），样例 000004 国华退
`{'status':'delisted','delist_date':'20260714','exchange':'SZSE','market':'主板'}`；
数据源三件套=cn_suspend_daily（上游 token 源 `stock_basic(D)` 带 delist_date + 沪深交易所官方退市
名单（交易所日历族接口 `stock_info_sh/sz_delist`）覆盖 B 股 + `stock_tfp_em` 停牌），DAG `base.cn.suspend_clean.daily`
每日 success（V1 物理 `cn.base_info` 空集合=有 catalog 映射仅写 V2 的正常形态，非故障）。
**批 C 实施要点（12-30 语义对齐核对后修订，待拍板后走既有面字段扩展模板 §7.3）**：
①落点=**`info.profile` 扩 `delist_date`（主）+ 新 cn 退市票清单面（stocks.delisted，复用
intl.query_delisted 参数形态）**——~~stocks.list 扩字段~~ 系伪暴露（stocks.list=当前在市
宇宙，退市票不在返回集，字段恒空）；②**不暴露 `list_status` 枚举**：本侧 `suspended`=
临时停牌（日级状态）≠ 对标基准 `list_status=P`（暂停上市生命周期），照搬必错位，退市新规
后 P 已无存量；delist_date 单一生命周期事实天然无歧义；③日期归一库合同 YYYY-MM-DD
（源 YYYYMMDD）；④boundary：stocks.list 的「上游无退市日期源」声明改为指向新面，
覆盖注记=cn only（us 退市池 delist_date 源侧不可得已实锤、hk 主表无该字段——与
对标基准覆盖面一致）；⑤数据质量：480 退市票全为 token 源 D 档（覆盖 2001 年起历史
全量，无停牌票混入，读面过滤 `status=='delisted'`）；业界对照=字段名与对标基准同名
同义、交易所「终止上市日期」同义链 ✓

**矩阵回写**：内部对标矩阵残余清单止于 12-04，本轮核销 9 项全部已处置（8 项销案 + owid 以
本文件 :2013「不做」定案为准）+ THS/DC ⛔ 被轨道 H1 翻案 + 增发 ⛔→🟡——已回写
内部对标矩阵（`.internal/PARITY_*` 附录 ⑩，12-30）。

**季度复跑**：以本节 + 报告 §7 主表为基线增量核销（方法见报告 §11.2）。

**12-31 批次收敛注记（P0 六项实际执行结果；含查重销账四格）**：
- **销账 ×4（并发会话已完成，本轮交叉验证）**：T0-a 退市取证（12-30 裁决在案，12-31 复测 632=480+152 一致）、
  T0-b usall③（280fdb8a 已修已部署，实测 coverage 0.983）、T6 资金流对拍（**12-11 用户裁决在先**，
  本节 P0#1 已撤销修正 f6b44717）、T9 usall①（换源腿按拍板休眠未接线，无需评估）。
- **T1 宏观四码 ✓ 已上线**（script b2a087d9→10158bfb 三修 + 0fa7091e harvest）：$SANXIA_LEVEL=169.41/
  $SANXIA_OUTFLOW=7100/$EIA_WTI=80.9/$EIA_BRENT=88.09 全部 live 且与生产库直查对拍一致。
  **★探针逮住引擎级缺陷（登记 kernel 域）**：store.get「最新单档」对 period 为对象类型的族失效——
  eia 取到 2026-09-30 旧档当最新、cjh/baijiu 族直接 nil；帧内 RANGE(listbs 期柄, store.get) 正常。
  读路径终版=eia_last（query+显式 period 排序+KEYS 缓存键含 TITLE）+ sanxia 帧内期序数组（键 bump _v3）。
  **12-31 复测校正（原「连带发现」为误判）**：三峡页面专栏 KPI **实测正常**（`analyze()` 走
  `RANGE(spots, sanxia_row())` 帧内求值，kpi.value=169.41 / 出库 7100 / 入库诚实 null）——
  扁平 `store.get` 只在**帧外**取旧档，页面全是帧内调用，无需修。本条销账。
- **T3 indices total_mv ✓ 已 live 验收**（script 4c02dc9f + fe74ad6a 二修）：series/current 扩 total_mv
  （series 用帧内 SUMS($MV) 真 as-of、current 用 $ID_MV_LAST 实时）；暖缓存 schema v2→v4；
  **12-31 test live 实测** `indices.valuation("index.hs300")` → series 80 行（2006-12-31~2026-09-30），
  total_mv 6.635e12→6.610e13 真实随季波动（峰 6.856e13），current.total_mv=6.422e13、as_of=2026-09-30；
  换手率键=新派生码需口径决策（Σamount/Σmv）**报备拆出未随本批**。
- **T4 招股书 ✓ 并发 333a8504 已实现**，我方实证 kind=prospectus 过滤可用（3,617 行、OSS ready
  3,614/3,617=99.9%）；raw cn_stock_prospectus 源集合物理库定位待核（raw/datastore 两库 0 命中，
  不挡读面）。
- **T5 HK 发行信息清洗 ✓ 已发布**（airflow 9fa637da）：task_catalog cleaning 补块 + auto_pipeline
  QUARTERLY 管道（沿用 atomic 层 hk_issue_info_clean 命名）；hk.issue.PROPS **2,902 行落库**、
  SDK intl.issue_info("00700") 返回完整档案 ✓（00823=raw 无房托发行档，诚实 nil）；手动触发
  无事件 run failed 属预期（事件驱动）。
- **T7 usall 快照失败告警 ✓ 已发布**：Notify WARN 接线（try 包裹），执行机回归 23 绿。
- **12-31 追加修复：`macro.asof` 取旧档（真 bug，已修 script）**。`sys/macro/query.xs` 的
  `macro.asof` 原用 `store.latest("alt.bssaa", key)`——AGENTS §3.5 第 6 条早已声明该 RPC 在
  `alt.bssaa`/`eco.macro` 上取旧值，此处一直未兑现。实测 `macro.asof("$CPI")` 返 100.9（M09），
  而目录契约（`market.macro.yaml` 时点口径注）承诺「macro.asof = 该 store 最新落库期」、同 store
  真最新 M10=100.7；`macro.query` 的 `latest` 同为 100.7——两条宏观点路径互不一致。修复=改走新增的
  `macro.latest_doc`（`store.query(...,1,{"order":"-samplingTs"})` 显式排序）。复测：cpi 100.7 ✓ /
  fiscal.income 2.3379e12 ✓ / us.job.less 4.1 ✓ / PROPS 族（tsfstock/baijiu）诚实 null ✓。
  **12-31 部署后 live 验收**（script `b208e335` → `pipeline-7700-job-19194`）：
  `macro.asof("$CPI")`=**100.7** 与 `macro.query.latest`（M10）一致；`$M2`=3.5906e14 / `$PPI`=105.7 /
  `$TSF_STOCK`=null（PROPS 族降级）；`macro.query("$CPI",4)` 序列 M07 100.5 / M08 100.8 / M09 100.9 /
  M10 100.7 **逐期不同（未被污染）**；`indicator.get("$CPI")` 仍返 100.9/as_of 2026-09-30（PIT 语义未动）。
  **同批澄清（不改）**：`indicator.get` 的宏观码「当期」由标的财报游标决定（PIT 语义，600519→
  Q3→9-30），是 catalog 已文档化的**设计行为**（market.macro.yaml:37-43「宏观时序与最新期请统一用
  macro.query / macro.asof」）——不是缺陷，205+95 处 MEMO 扁平 `store.get` 同属该语义，保持原样。
- **MCP 运行时 test 重部署 ✓ 已闭环（12-31）**：wheel 0.1.0（sha256 aa2234…）→ 新 release，
  **运行时 wmshare 4.63.0**；`healthz`/`readyz` 双绿（tools=29/functions=494）、SDK 同步检查
  test=ok。**通道纠错**：特权操作走运维手册已写明的 root SSH 通道，不是普通账号 `sudo -n`
  （其 sudoers 只授了一条 nginx 命令，systemctl 走 polkit 交互认证必然失败）。
  **prod 仍 4.62.1 落后，待当次明示**。
- **新欠账登记**：①JODI 及时性不达标缓上（源=annual CSV period 滞后 ~12 个月，上码前置=采集侧
  补 flash 腿——月度 flash 数据源在 jodidata.org 存在）；②三峡页面专栏 KPI 空值修复（同 T1 根因，
  reader 改帧内取值即可）；③**本地 NAS 脚本树曾落后两周**（12-31 已快进至 c2790d18）——
  xs-catalog-gen/metric-memo harvest 全部从 NAS 加载（liner.scriptsDir=NasDir()/winmale/scripts，
  --dir 只管输出），catalog 重烤前必须先同步 NAS，否则产出静默回退（本批实测踩坑）；
  ④批 C（退市列暴露）**待拍板**：12-30 语义对齐修订稿已备（info.profile 扩 delist_date +
  stocks.delisted 新面），拍板后走 §7.3 模板。

## 三地投研数据核验 28 类处置台账（2026-12-16 外部实盘抽测对拍；2026-12-18 收敛落账）

> 12-16 外部抽测（8 sheet / 44 只三地证券 / 28 类补数清单 / 15 种估值模型）与本仓
> 自核（`.workbuddy/reports/data-base-institutional-verification-2026-12-16.md`，
> gitignore 内部报告）双向对拍后的逐类处置账。**口径纪律：元数据/契约/警示层已修
> ≠ 数据已修**——「SDK 已修」指本仓可做且已做；「上游采集缺口」指需要采集/建库/
> 指标层立项，本仓只能声明诚实化。

### A. 已修（SDK 面，带提交号）

| 项 | 内容 | 提交 |
|---|---|---|
| 报表币种/公告日（CN） | `read.xs` META 黑名单删 4 键，CN 三表透出 currency/currencyName/noticeDate/updateDate（600519 实测） | script `afd9678b`（test 已发，**prod 待发布**）+ wmshare `8887e00` |
| 三市场计量货币口径 | 权威码 `$CCY_FIN`（HK=CNY 存储折算 / US=公司货币）+ `$CCY`=上市货币陷阱警示 + test_live 语义锚 | `aa7b394` |
| WACC 主公式三根因 | 市值权重（$SETL≤0 除）+ 利息支出分子（$FE<0 除）+ 税率 25% 钳制（$TAXR 除）+ Kd 钳制 + 债务闸门；CN `$RF` 改中债 10Y 动态 | script `714dbdd4`+`913a299d`（已随 main 部署生产） |
| 估值参数透明化 | `$RF/$RM/$BETA/$RSE/$ERP` + WACC 链 11 码入精选组，量级界+口径警示 | 12-16 批 + 本批（声明随 714dbdd4 同步） |
| BRK.B 别名 | `BRK.B`/`BRK-B`→`BRK_B` 全入口（目录/MCP/profile/symbols 解析器） | `9ff135c`+`4388f8b` |
| `$FCF` 口径警示 | 「含处置长期资产净回款（DLAL），非可持续 FCF；上游未拆 FCFF/FCFE」 | `9ff135c` |
| 美股 SEC 申报入口 | MCP intl 路由 `query_filings`/`holdings13f_holders` + coverage_start=2026-07-31 诚实声明 | `9ff135c` |
| 汇率日频指路 | `$CR_*_LAST` 月频指标码 → fx.rate/fx.history/fx.query_bars 日频面指路 | `9ff135c` |
| 时点/财年声明 | 组合面锚点字段契约 + 财年陷阱公告（美股 `stdReportDate`≠财年截止日，权威锚=`reportDataType`+`startDate`+`financialDate`） | D-2 批 + `STATEMENTS_GOVERNANCE` §8.1 |
| daily_basic 量级界 | 21 票×260 日探针零越界后收紧三族 ranges | `978b10e` |
| O 行情断流 | ✅ **全闭环（12-28 回补完成）**：①池子层已修已部署（`97d9d32c` 白名单制，`O` 已回 usall 票池）；②**行情断档已回补**——12-28 触发 `market.us.kline_daily.daily` 单票回补（2026-05-01 起 165 行落库），SDK `kline.last("O")`=2026-12-24 close 59.93、量 184 万股（12-25 库内档为 overnight 归属日真实成交），与同批 SPG（12-24 close 223.62）对齐；回补前 2026-03-13/64.44、库内停在 2026-04-30。`00823` 根因另见轨道 C-2 | 12-03 批（未覆盖）+ 12-18/12-26 live 复测 + 12-26 池子实证 + 12-28 回补双读 |
| US 无风险利率动态化（A9） | ✅ **已闭环（12-26 S-0）**：根因=A9 初版把文件级辅助函数 `_us_rf_from_fred` 写进 METRIC 表达式，热载重注册后求值帧拿不到文件级变量（引擎 landmine：文件级辅助函数跨帧失联）。修复=script `b01fea9b` 下沉 sys/fred 域函数 `fred.points_last_ratio("DGS10", 0.035)`（METRIC 表达式调域函数有 org.xs `quote.syms_cn()` 生产先例），缓存按数据版本键 `m_fred_last_ratio:v1:{SID}:{vkey}`、真值才长缓存/回落占位不缓存；热载切换 pipeline-7567 后 **live 全绿：AAPL `$RF`=0.0502=DGS10 5.02%/100（FRED 官网 2026-12-22 当日值对拍一致）、`$RM`/`$RSE`=$RF+6.5% 恒等、`$WACC`=0.1134 有限值；EC 二次命中实证 193→94（memo 跨帧生效，无需 cron 预热）；CN/HK 链回归不变**；防复发=xs/tests/domain/fred.xs 域断言入册（远程 10/10 PASS）+ us 域注记去 400 警示（wmshare `c09be727`） | script `94927cd3`→`b01fea9b` + 12-26 prod 探针两轮 |

### B. 本批处置中（2026-12-18 清欠总批）

| 项 | 动作 |
|---|---|
| HK/US 三表 noticeDate/currency | ✅ **已落地并生产生效（12-26 live 复验）**：`00700` 三表 currency=CNY+noticeDate 逐期（2022-04-07…2026-04-09）、`AAPL` currency=USD+noticeDate 逐期（2023-02-03…2026-11-09），attrs 机制级键仍在。**实际两键（currency/noticeDate）**，updateDate/currencyName 港美无等价源维持 CN-only——原 A5「四键」验收措辞修正为两键。落地链：script `7858db74`+`d3693b84`（12-18 read.xs 合成）→ wmshare 4.46.0（`56808d37`）暴露+yaml 注册 |
| WACC 声明滞后 | fund.indicators 目录声明随 714dbdd4 新口径重写（本批） |
| `$WACC_*` 分项码治理 | 12 分项码 + `$ERP` 入精选组（note+量级界，随 714dbdd4 新口径） |
| object 样本声明缺口 | ✅ **已清零并永久门禁化（12-26 批 A-1，fbc7805c）**：对账语义升级双向（声明必填⊆样本键 且 样本键⊆声明全集，嵌套 object 子层同规则）——required 口径权威清点 30→**4 面**（dividend.rating/calendar/decomp 的 data 子层嵌套信封键 9 键未声明 + cbond.holders 空表样本）；清偿 3 面（disc.income.yaml 补声明 9 键对齐样本全集）+ 豁免 1 面（holders 空表诚实样本，重拍自证挂 1.7）；**validate_examples 新增 E9 常驻规则**（E4 只查 fp 漂移面、fp 未变的声明/样本错位此前无人拦——本批补盲），违规走 examples_allowlist 棘轮只降不增 |
| live 样本重拍 | 过时样本定向重拍（维护者钱包，EC 经 Admin cost 接口按需补） |

### C. 上游采集/建库缺口（本仓只能声明诚实化，须采集/指标层立项）

| 项 | 现状与性质 |
|---|---|
| 港美三表币种/公告日的**历史期次** | 12-18 十年回补完成：SEC submissions 深回补（usall 池）入库 **884,847 行**（回补前 submissions 36,635、总 89,931），10-K/10-Q/20-F 7,580→**130,043**，覆盖 2016-12-20→2026-12-17。实测 4,144 票中 **2,394 票（57.8%）** 的 10-K/10-Q 最早记录 ≤2018；其余 1,750 票受 SEC submissions `recent[]` 上限截断（重申报人如 BAC 十年仅 4 条 10-K/10-Q）——此为源侧硬边界，深补需 FTS 按日游走（另批可选） |
| `00823` 身份未识别 | ~~HK 代码表无此码、上游档案缺失~~ → **12-18 更正：不是"身份待核"，是港股主表系统性不收房托/信托**。实测随包港股主表 2,673 条：`00700` 在，而 `00823`（领展）、`00405`（越秀房托）、`02778`（冠君）、`87001`（汇贤）**四条全缺**——房托基金/信托类被证券类型过滤掉。影响：28 类 P1「地产与 REIT」连标的名录都没有；修法在采集侧扩证券类型并在主表承接 `security_type`。`O` 属另一类：美股主表**有**该码（SPG/PLD/VNO/AVB 也在），是行情停更，需查票池成员与抓取重试（见 §A `O` 行） |
| `JNJ`/`09988` 财年/年轴 | 源侧年轴异常（美股 `stdReportDate` 恒自然年末；港股 Q4 年轴两源同名异源）——SDK 已声明陷阱，数据修复在上游 |
| 美股披露原文历史（0/24） | ✅ **EDGAR 域读面已落地（12-19/4.49.0 `a8056e9a` + 4.50.0 `164df76a`）**：`intl.query_filings/_recent/filing_forms/filing_doc`+13F 三面，返回带归档投影（EDGAR 原文 URL/PDF_OSS_URL/pdf_state/has_text/md_gate）——走 intl 域路线，原「缺 EDGAR 域读面（现只认 A 股 caibao 域）」判定过期；**12-19 拉取车道上线后 AAPL 10-K 抽样 10/10 fetched**（12-26 单票抽样，全市场归档率另测）；剩余=发现面扩类（内部人 3/4/5/DEF 14A/SC 13G——FTS forms 参数限制，须切 ciks 批量+本地过滤）+全市场归档率对账 |
| 美股分析师预测 | 无卖方一致预期/评级/目标价源（BACKLOG 登记「不做」） |
| 宏观电价期次停更（河北/山东等） | 12-18 实测：**不是源断供、不是清洗漏配**——22 省 raw 集合齐全、任务在册调度正常（每月 12 日）。河北停 M08（139d）、山东停 2025-12（382d）、广东月竞/中长期停 M08（139d）系采集侧转录/勾稽连续失败：`marker_all_candidates_fail n=3` → GLM 回退 `read timed out` → `reconcile_fail`（电度电价=Σ5分项 1e-4 不过）。12-18 上游 marker 主路+表头提升修复后**仍未通过**（补跑实测 0/1 months reconciled fail-loud）。下一步选项：① 提高 GLM 超时/换转录引擎；② 河北改走 95598 portal 通道；③ 对反复失败月建 dead-letter 不再重磨。**SDK 侧不可解** |
| macro 双接口时点口径差异 | 12-18 定位：`indicator.get` 对宏观码走 `store.get`（ts **精确等值**，按标的财报游标折算月，缺月 nil）；`macro.query` 走 `cursor.listbs`（ts **desc**，缺期自动回溯）。同码可不同期甚至一空一有（GD 505.8 vs 489.6）。根因=宏观序列无「财报期」概念却被 `SAMPLING(M)` 折算。**已声明止血**（4.48.3 文档明确以 macro 域为准）；根治需内核 `store.get` fallback 或 270 处声明改写，风险大，随 5.0.0 评估 |
| 港美估值序列 | 12-18 调研更正：**指数级上游已存在**——v2 预热缓存 13 个港美主题键（恒生系/港股通系/美股/沪港深），wmshare 4.47.0 起暴露（trend + universe_keys hk 组）；个股级 HK 序列原料齐（日线/股本阶梯/财报/分红/CN 组装范式），建线另批待立项；流通股本逐日源仍缺（维持诚实缺列） |
| 港美分部/附注 | 上游只采 A 股年报深研库（rptdom cn-only 已显式声明）；港美覆盖需建库 |
| 港美治理（proxy/内部人） | US proxy（DEF 14A）不在 EDGAR 发现面；HK 已有 CCASS/股东权益面 |
| EV→股权桥（净债务/少数股东/现金调整项） | **本批前仓内无留账**（本表首登）；上游无现成调整链，需指标层立项 |
| 招股书 | **12-26 mongosh 定案**：cn 档 raw `cn_stock_prospectus` 3,583 行在库且仍在更新+PDF OSS；**us/hk 腿采集任务不存在（airflow 零引用、库内无表）——定性=采集缺口**（原「us/hk 档活性待取证」收口）；公开面 `disc.pdf_doc` 按 title 已可检索（600519 招股书附录 3 hits/OSS ready），kind 过滤不支持「招股说明书」——读面定形=补完整性核对+元数据读面（不新建重复面，§1.5 双暴露禁令）；us/hk 腿建线走 E 队列车道另批 |
| 研报正文 | raw 只存 REPORT_URL；PDF 抓取/解析层未建（另立项维持登记） |
| 银行保险等金融垂直 | 金融业 32 恒空键（宽表列存在恒 0）+ bank 五面 DEFERRED 只登记未收编——需上游填列+收编专批 |
| 相对估值历史时点 | 快照族上游只供最新截面；现值/分位在港美真实可用（实测锚已录） |
| 汇率指标码日频 | `$CR_*` 指标层恒月频（日频走 fx 域面已指路）；日频指标码=上游指标层立项 |
| A 股目标价 | 源侧无 TARGET_PRICE 字段（仅港股链路有）——**源侧硬边界不立项**（实测 25 键留证） |
| 全量边界/无报价券 | 停牌/索引外标的缺席走 `BatchResult.truncated` 声明；无报价券全量补拉=采集缺口 |
| CN 长历史残余 | 股本族 pre-2022-11 尾巴 ≈695 万行（circ_mv==total_mv）；PE band 1,319 票缺档（standalone 无 oplog） |
| 港股口径债 | Tr 族存储 ÷100 消费需 ×100、equityRatio 跨市场漂移、00005 键族——声明+锚测试（`STATEMENTS_GOVERNANCE` §8.2/8.4） |
| `cbond.holders` 全空卡 | prod/test 四库实测全空，上游未回补（unit_audit NO-DATA 登记） |
| K 线巡检扫大表风险（生产安全） | ✅ **批2 写入侧状态表落地（12-28，airflow `94a4db83`）**：写入唯一收口 `upsert_kline_docs` 顺手 upsert 每票水位 + catalog run 水位到 `datastore.mkt_kline_state`（票级 `_id=catalog.freq:v2sym`、主写成功后才落、失败只 WARN 不伤主链）；停滞探测器快路径（覆盖≥90% 且水位 3d 新鲜 → 免窗口聚合直读，冷启动回退 scan 慢路径行为不变）+ `enumerate_kline_state_surplus_payload`（状态表−池=池外旧基候选，O(池) 读法）。单测 30 例；剩余收益待首夜水位灌满后兑现（死票宇宙枚举/源侧未供给区分归 v2） |
| `find_by_url` 反查失效 | 上游 URL 反查返回 source_url/oss_url 均 None（audit NIL 登记） |
| `O` 非池旧基残留 | ✅ **12-29 上下游链路贯通 + 口径二次修正（../airflow 全链调研）**：冻结残留正确定义=「**写入宇宙外**」——写入宇宙真身=V1 `us/index` usall（**5,563 票**，gen 2024-08 原地日更 + 11-25 起新股腿只增不减并入），而残留探测器池=raw `index_cons_symbols` usall **联合快照**（9,920 票，含 2024-09-21 建档且从未更新的 2,000 行分页档）→ 联合池比写入宇宙大 4,357 票，**旧口径漏检冻结票近一倍**。三表冻结拆账：**before 10,128 票 1,646.0 万行**（raw 池外 6,445/905.1 万 + 池内不在写 3,683/741.0 万）、**us 6,314 票 1,390.9 万行**（2,635/671.8 万 + 3,679/719.1 万）、after 0（12-04 时账 6,267 只已随换基重建清偿）；冻结唯一票 10,152（6,290 两表都有行），**合计 3,036.9 万行**（旧账 1,576.8 万被池定义掩护）。行内容时点：冻结 bar 止点集中 2025-01（池外 1,974 只 + 池内 2,629 只=旧基/less kline 退役截点）+ 2026-11/12 自然掉队尾 145 只。写入史（ObjectId 写入月直方图实证）：冻结行 81~94% 写于 **2026-07-22~24 V2 转换层批量搬家**（V1 statement→物理表 2b0e69f4），其余写于 2026-11-05~09（新任务 f93ae056 用旧宇宙短史全窗重写），11-10 usall 入日更（3c61455d）收缩到活跃池后停止。判定沿用：非重复（三表票集互补）；before=口径分裂脏；us=残缺孤本；脚本作者可达 qfq、普通用户不可达；BRK_A 下划线新键日更 vs BRK.A 点形旧键止 2023-12 实证；脏票 `us.600519`（5,884 行止 2026-03-23）随删除批次一并清理。同批调研发现的池维护链三问题独立登记（见「usall 池维护链带伤运行」行）。清单落盘 `o_residue_work/`（O 口径 2 份 + frozen_all_symbols.txt 10,152 票含双表行数）。**处置（12-29 用户拍板）＝挂起不删**：冻结数据留存无业务影响（写入侧只写 us.index 宇宙→冻结集不涨；普通用户读面不可达；存储 GB 级非压力；唯一行为面=脚本作者读退市票 qfq 拿到冻结旧基数据，属现状既有语义非新增风险）。重启删除时按「写入宇宙外」口径走（删前重跑枚举 + mongodump 备份 + 分批串行 + 与写入宇宙交集守卫 + 末 bar 近 60 天票先人工复核——可能是过滤误杀活票，吸取 12-04 批删压垮宿主机教训） |
| usall 池维护链带伤运行（12-29 调研发现；**12-30 根因反转定案**，未修） | **12-30 根因反转（任务日志+容器态+代理实测三层取证，推翻 12-29 两处初判）**：**①全量腿 30 连败真根因=隧道请求预算 vs 140 页全量需求（12-30 三轮实测，撤销同日中午「容器停摆」初判——今晨日志实证容器在转发：04:01-04:02 分页实拉到 page_4-7）**：粗测预算 ≈10 个 pz=100 请求/短窗，烧穿后两端口同时秒断（HTTP=000/0.4s——两端口共用同一隧道入口=入口/账号级预算非单出口 IP 级），冷却 ≈3 分钟（90s 不够、3min 恢复，单发即 200 全量）；今晨 run 68 请求/16 分钟=阶梯反复「烧-断-试」，最多推进 page_7 → 140 页全量按现节奏（1.5-4s/页 ≈15-40 req/min）结构性拉不完。11-25 记录的「页 4+ 路由重置」=同一现象；12-01 起 30 连败（11 月尚有 11-05/11-18/11-30 三次成功=烧-冷却循环内推完）。**全量腿最后成功=11-30**（raw 大档 ts=11-30 04:09），12 月零成功；同代理的 after 腿同受累（写入量 ObjectId 分布：12-20 正常 49k 行 → 12-22~25 骤停至 7~75 行/日 → 12-26 起部分恢复 16k → 12-29 22k）。代理转发本身健康（用户连通性检查双端口 OK+出口 IP、今晨 page_2~4 实拉）。**②44 行小档改判**——12-03~12-19 的 7 份 43~45 行小档=**新股腿（usall_incr）operator raw sink 的产物**（transform 后 recent-listings 窗口 41~45 行，新增日插入，ver 键不匹配→upsert 变插入），不是全量腿失败快照；内容全是真票（⊆池）暂无实害。**③usall_recent「零落盘」改判=非 bug**——merge_add 仅 added>0 才写快照（noop 提前 return），12-29 前 0 份=此前无新增；12-30 added=2（GLTK/FLEXV）已落盘（log `raw_replaced` 实证），新股腿本身健康（今日 280 行→41→+2→pool 5,565）。**探测器池盲区（原③）维持+成分定性（12-30 用户追问触发，D 档交叉+双语关键词归类）**——`_index_pool_symbols` 取联合快照 9,920 vs 写入宇宙 us.index 5,565，4,357 只被算「池内」的票**主体不是普通股**：ETF/期权收益 ETF/结构性票据（AAPL Notes 系列）/权证（Wt/W/WS 后缀）/SPAC 及单位/优先股 ≈85%+（双语关键词+样例定性），D 档退市在册仅 127 直配 + 2024-09 后消失未入档的 SPAC/权证若干，个别垃圾键（us.106）；来源=2024-09-21 分页档系**未过普通股过滤的全量工具清单**（2024-09 全工具 ≈1.15 万行 vs 今日同口径 clist 13,924），它们不在写入宇宙是 filter_us_listed_equities 的**有意排除**而非池更新故障牺牲品——探测器池改读 us.index（=普通股宇宙）的修复方向反而更正当。**影响评估**：us.index 基线停 11-30，12 月退市票清不出池（只增不减）；数据正确性无恙。**修复方向（待立项）**：a) fetch 侧按预算节流改造（烧穿感知+退避至冷却结束续拉同页，全量 ≈45-90 分钟/run，DAG 超时放宽）+ data_guard 用真实页请求探活（TCP 探活探不到这种断，task_proxy_snapshot 现只记配置）；b) 全量腿改上游 token 源 `us_basic(list_status=L)`（us_delisted 同源 2.4 万行全量分页实证可行）绕开上游节流；c) incr 腿 sink 指向 usall_recent 或改 INSERT 模式止小档污染；d) 探测器池改读 us.index（原③）。**★写入安全护栏（12-30 用户明示「别把错误的数据更新到 usall 中」，修复批 DoD 前置）**：现行四层兜底=条数地板 3000（index_cons.py:22）+ 90% 漂移守卫拒写保旧池并回滚 raw（index_cons.py:206,280）+ incr 腿只增不减/池档缺失拒绝/raw 快照另存 `_recent` 键（index_cons.py:317）+ 普通股过滤双腿共用（index_cons_fetch.py:576）；**两个现行护栏拦不住的窗口必须在修复批内堵上**——R1 漂移守卫漏网带：截断拉取至旧池 91~99% 会过 90% 守卫静默挤掉数百真票→停止日更→制造新增 O 残留（守卫设计目标是拦数量骤缩，拦不住 5-10% 缩水），堵法=全量腿「翻页未到底绝不落库」（complete-pull-or-nothing，不许靠地板/漂移守卫兜残拉）+ 增减绝对阈（added/dropped 超 ~200 票转人工复核）；R2 换源口径漂移：us_basic(L) 原始 2.4 万行 vs 现过滤后 5.5k，且现行池条目带上游行情页市场号 `mkt` 字段（105./106./107.，us_kline_daily 单点翻译依赖），换源若不保此语义=全宇宙换码下游全错——堵法=换源首跑影子模式（写临时档出 added/dropped diff 报告人工确认后再切）+ `mkt` 字段语义保持或同步改 us_kline_daily 翻译（此为换源隐藏工作量）；**R3 垃圾标的混入硬门（12-30 用户追加明示「不要把垃圾标的更新到 usall 中」）**：2024-09-21 分页档污染=未过普通股过滤的全量工具清单入池的既有实证，堵法四件——①换源时 filter_us_listed_equities 必须移植到新源 schema 后**无条件前置**（`list_status=L` 只是上市状态过滤≠普通股过滤，us_basic 同源实测含 PF/ADR/ETF，裸用必混垃圾）；②merge_add 侧加防御性二次过滤（防 fetch 侧失守重演——历史已实证过一次失守路径）；③垃圾键形拒收（纯数字/无字母 ticker 拒入，us.106 教训）；④影子首跑 diff 报告含成分抽查（added 样本人工核非垃圾）；手动触发 usall 刷新=生产写，须在修复落地后执行且按纪律等用户明示确认。**★12-30 修复落地（airflow `280fdb8a` 已 push+release 冒烟 PASS，23+88 用例绿）**：①新源 fetch/transform 腿已实现**未接线**（us_basic(L) 13 页/24,157 行 6.6s 分页实证；complete-pull-or-nothing=任一页异常即抛+raw 地板 18000 拦截断）——换源腿定位「只删不增」宇宙刷新（us_basic 无交易所字段、20,003 EQ 混 OTC 粉单不可作增量源）：存活=池∩L、点/横→下划线归一（BRK.B→BRK_A，含池内点形旧键防御）、mkt 市场号继承（市场号仅用于行情互证后缀，缺失=互证跳过不影响写库）、**增量归 incr 腿**（T+1 带市场号）成「incr 管进/全量腿管出」闭环、字母码正则拦数字码（韩股 035420 类）与结构票据（AIG.GSD 类）、**删除双源确认**（L 缺席且 D 档在册才删）/单源嫌疑保守保留；②漂移守卫绝对阈 added>800/dropped>300 拒写转人工复核（拦 91~99% 截断带）；③merge_add `_recent` 快照 body 键修复——**机制勘误：44 行小档真身=merge_add 快照 body 携带全量键 "usall" 而查询键 usall_recent 永不命中→replace_one upsert 按 body 插入新档进 usall 字段家族**（非②此前记的 operator raw sink；实证：全库无 stock_code=usall_recent 文档、41~45 行小档与 2024-09 分页档 2,000×3 共存 raw 家族 18 文档）；④探测器池 us 已切 us.index（池档缺失回退旧口径不静默空集）。**影子 dry-run（零 Mongo 写，15:17 生产实跑）**：池 5,565 → 存活 5,319 + 保留 231 − 删 15 = payload **5,550**（99.7%≫90% 守卫、dropped 15≪300 绝对阈）；**将删 15 只全有 D 档佐证**=12 月并购/交割退市批（BOLD/CCHH/FULC/HOWL/HTCO/JBDI/LAB/NXTC/OMEX/OMH/PULM/RACC/RYET/TGL/XPON）；**单源嫌疑 231 只=优先股系列/ETN/CEF/SPAC 单位（AGM_D-I、AHL_D-F、CIM_A-D、ETRACS/MicroSectors ETN、AFJKU 类 SPAC 单位）——真实在市有行情证券，保守保留不动**；added 候选 16,777 只（OTC 粉单为主，AABB/AACAF 类）一概不进池=R3 拦截实证。**★12-30 用户拍板＝不删、只保证新股纳入**：接线切换与手动刷新均不执行，换源腿保持**休眠未接线**（代码+测试已入库，将来若要「已审计的删除刷新」可直接启用；单源嫌疑 231 只优先股/ETN/CEF 亦不动，维持现状语义）；新股纳入完整性当日探针实证——recent-listings 窗口 41 票（incr 腿同源同过滤）**全部在池缺口 0**，incr 腿 T+1 健康（当日 added=2 GLTK/FLEXV）；覆盖论证=11-30 全量基线（≤11-30 全量在池）+ incr 日窗 ≤300 票扫尾（11-25 起）= 三大所新上市无缺口，incr 失败有 operator WeChat ERROR 告警兜底。附带观察：旧全量腿（上游行情页 140 页）在此方向下已无任何职能（删除被否、增量归 incr），夜间照常失败=告警噪音，暂留现状不改调度（未经要求不动 CI/调度纪律） |
| 指标 markets 标签覆盖 | metrics.json 缺 markets 标签码 2,276（drift INFO P2）；`$FE` 误标 [us] 与 CN 科目层冲突——随上游提取侧修正 |
| 指数估值 `quality` 无上游源 | 4.48.0 已发 `quality{components,weights,fx_normalized,metrics}` 字段，但 2026-12-18 live 实测 `indices.trend(_raw=True)` 原始响应**无 `quality` 键**（hsi 全键 17 个已列），SDK 按契约降级为 `unknown` —— **当前 13 个港美键全部回 `unknown`，口径分级只在目录 note 里**。要落地须上游 `_names.xs` 把成分口径/权重/fx 归一作为结构化 meta 透出；在此之前不得把 `quality` 当「已分级」读取 |
| 三地 `$BETA` 均为中性 1.0（物化诊断 NO-GO） | **RF 链三市场已全部动态 ✓**：CN（600519 $RF=1.68% 中债）；US（S-0 `b01fea9b`，AAPL $RF=0.0502=DGS10）；**HK（12-28 script `1c11756f` `hk/wacc_params.xs` 接 `fred.points_last_ratio("DGS10")` 挂钩口径）**——00700 live `$RF`=0.0502、`$WACC` 0.0891→0.1027，00388/00005 交叉一致（金融票退化 WACC=Ke=0.1152 行为正确），memo 与 US 同键 94 EC 零边际。**选型改判（原「HKMA EFBN 选型已定案」作废）**：HKMA 开放 API 采集机实测可达，但 EFBN 长端已不存在——2026-12-24 存续票据最长剩余 2.67y（旧 15 年期票，到期后继续萎缩）、日期过滤参数被忽略无历史可回补，HIBOR 只有 ON–12M 短端且按月刷，MSB gov-bond 表为金额非收益率 → 联系汇率下 HK RF 取美债 10Y（外部估值实务通例）。**Beta 三地仍 1.0 中性，但物化已诊断定性 NO-GO（12-26，89 只抽样）**——接线会让 64% 的票 clamp 到 0.5 下界、8/10 锚点票 Ke 下调 3.25pct；根因是回归输入日期网格与两腿价格源双不一致（详见 B1 行），修法属引擎级改动 |
| 单票行情时效无守卫 | `O` 12-28 已回补恢复（现=12-24 与同批一致），`00823` 仍 2026-07-28 且 `info.profile` 400「symbol 不存在」（12-18 复测记录）。**SDK 标记侧已闭环（4.59.0 A2：门面 attrs 时效三键 `contract.freshness_of`，COMPATIBILITY §4.6）**；**采集侧持续停滞探测已补（12-28：airflow data_guard `detect_kline_symbol_stall` 入链 fire-and-notify）**——xs_cron kline_update_check 的完成度阈值看不见单票掉队（O 断流 8 个月零告警根因），本探测器按「逐票最新日 K 落后池内众数日 ≥5d」直击该盲区。**查询形态（生产安全纪律，12-28 确立）**：全量聚合经 explain 实证=COLLSCAN+100MB 阻塞排序（35M 档、209s）禁用；实现=按池分批 `$in` 索引探针 + `ts≥cutoff` 窗口边界（活票仅扫窗口内、停滞票 0 命中），三市场实测 **3.5s**。首跑信号 12-28 全裁决（只读有界探针，源侧双腿对拍）＝**零采集缺陷、回补清单为空**：CN 27 只（5 近窗全在上游停牌名单接口在册 + 22 深窗长期停牌/退市，`cn.000638` 256d 属此类）；HK 257 只＝上游 HK 日快照接口**无成交剔除机制实证**（12-23 快照 2,201 行 zero_vol=0，抽查 6/6 源侧缺席且源侧最新=库内最新——港股仙股无成交不出 bar 属源口径）；US 近窗 79 只抽样 18/18（批量行情 + 全史回填两腿）源侧一致或更早断＝**12 月收购交割退市批**（ROKU 全史腿止 11-10、NWE/AES 等）。深窗残留：US 窗口外 ≈4,388 只死票（含 2025-01-10×172 历史簇）＝池含退市宇宙，归因/清理挂写入侧状态表另批；样本已改近窗优先（`06827daa`，原 lag 降序被死票淹没不可 triage）。B 股（900/200）与 kline_update_check 同口径排除；票池三种写代形状归一（剥 `.SZ/.SH/.BJ/.HK` 后缀 + `^\d+\.` 前缀）。**同批附带：R4 BSE 深度探针假绿修复**（原读 `common.kline_normal`——该 ns 在生产实例不存在，上线起恒空静默 no-op；改读 V2 + 池来源有界化）。**R4 首轮证伪（12-28）**：固定阈值「>2024-06」把 7 只 920 直挂新股全误报——实证 12/12 直挂票深史起点==`ref_info.listingdate` 完全一致；判据改对拍上市日（宽限 30d）后**反证出 920982 真洞**（起点 2023-12-29 vs 上市日 2023-07-20，源侧 2023-07-20→12-28 有 110 根 bar——换码合并漏窗，**12-28 已回补**：`market.cn.kline_refetch.manual`（conf symbol=920982/start=20230720）run success 16s，mongosh 实证起点 2023-12-29→**2023-07-20** 恰上市日、daily 835 行）。已知边界：池外停滞票与正常退市在 K 线层不可分且池外宇宙需全量聚合（已被 explain 否决），待接退市源或写入侧状态表后另批。**批2 快路径验收（12-29）**：写入侧状态表 `datastore.mkt_kline_state` 首灌 HK 8,044 行（≈2,785×3 相位，daily/before/after 各 ~2,678），探测器实跑 `hk mode=state_fast | coverage 0.96 | state_rows 2678`——HK 巡检 O(池) 化生效。**cn/us 快路径验收（12-30 B-0）**：cn `mode=state_fast | coverage 0.996 | state_rows 7300` ✅；hk 0.961 ✅；**us 走 scan 回退**——快路径 coverage 0.551 <0.9 被联合池分母挡住（state 5,470 行=写入宇宙 us.index 5,563 的 98.3%，对真实写入宇宙已达标），结构上不可达根因=「usall 池维护链」行盲区③（探测器池=raw 联合快照），修复未立项前 us 判据按写入宇宙口径核对。**B-0 符号自愈验收（12-30）**：`info.profile("00823")` **200**（领展房产基金全档、listing_date=2005-11-25，asdk 注册表 24h ticker 自愈如预期；另观察该档案 industry_l1/industry 值疑似异常（"indus"/"industry."），归 ref_info 档案质量另查不挡本验收）；winmale.com `Base.SearchSymbol` 搜「领展房产基金」命中（HK/company/00823）——v2 搜索面同树受益 ✓（9 行 market=None 系 run 水位行设计如此） |
| `JNJ` 年表空 | 12-16 抽测记录「有当日行情但年度序列空」，2026-12-18 live 复测仍为 0 行（`attrs.empty_reason=no_data`）——已验证原因标记可用，数据本体仍未回补（上游） |

### D. 28 类逐项对账（2026-12-18 复核 xlsx 原件）

> 原件：`赢麻了_三地投研数据缺口与估值核验_20261216.xlsx`（8 sheet / 44 只三地证券 /
> 15 种估值模型，微信附件，不入仓）。A/B/C 三表是按处置动作分的，本表按 xlsx「02 补数
> 清单」**逐行 1:1** 对账（P0 11 + P1 14 + P2 3 = 28），证据 = 仓内提交号 + 2026-12-18
> live 复测（`Client.from_env()` 真机、`indices.trend(_raw=True)`/`statements.*`/`kline.last`）。
> **判定纪律：契约/声明层已修 ≠ 数据已修**——标「部分」均指声明已到位、数据仍缺。

| # | 优先级 | xlsx 主题 | 现状 | 承接面与证据 | 归属 |
|---|---|---|---|---|---|
| 1 | P0 | 全量边界·上市公司与证券主表 | 部分 | `BRK.B`→`BRK_B` 全入口（`9ff135c`/`4388f8b`）；`00823` 身份未识别（live `info.profile` 400）；交易所主表/永久发行人 ID/代码有效期/上市状态史无源；无报价券走 `BatchResult.truncated` | 上游建库 |
| 2 | P0 | 时点与版本·行情时效和状态 | 🟡 守卫落地+首跑裁决零误报 | `O` 12-28 回补后恢复（12-24，与同批一致）；`00823`=2026-07-28 依旧；**SDK 逐票时效标记已发（4.59.0 A2 attrs）+ 采集侧停滞探测器已入链（12-28 `detect_kline_symbol_stall`，首跑信号全裁决＝零采集缺陷，见 C 表单票时效行）**；残项=池外/深窗死票宇宙（US ≈4,388 只）待写入侧状态表、00823 本体修 C-2 | ~~采集 + SDK 守卫~~ 守卫已落（死票宇宙另账） |
| 3 | P0 | 时点与版本·财年/报告期/可见日期 | 部分 | 财年陷阱已声明（`STATEMENTS_GOVERNANCE` §8.1；权威锚 `reportDataType`+`startDate`+`financialDate`）；`09988`/`BABA` 两源年轴异常、`JNJ` 年表 0 行未回补；首披/更正版本链无源，`pit_supported=false` | 上游 |
| 4 | P0 | 可比口径·报表币种与汇兑 | ✅ 已落地 | 三市场 live：CN 四键（600519 CNY/人民币/noticeDate/updateDate）+ **HK/US 两键生产生效（00700=CNY+noticeDate 逐期、AAPL=USD+noticeDate 逐期，12-26 复验）**；currencyName/updateDate 港美无源维持 CN-only（诚实边界）；4.48.0 机制级 `amount_basis`/`source_currency` 仍在 | SDK+script（已完成） |
| 5 | P0 | 美股披露原文（10-K/10-Q/8-K/20-F/委托书） | ✅ 读面已落地 | 十年回补 130,043 行（2016-12-20 起；57.8% 票深达 2018，重申报人源侧截断）+ intl 域申报读面与归档投影（4.49.0/4.50.0）+ 拉取车道（12-19；AAPL 10-K 抽样 10/10 fetched）；剩余=发现面扩类（DEF 14A/3/4/5 通道限制）+全市场归档率 | 已落地；扩类另批 |
| 6 | P0 | 招股与完整历史报告 | 部分 | cn：raw 3,583 行在库+PDF OSS+pdf_doc title 可检索（600519 3 hits）；**us/hk：采集任务不存在、库内无表（12-26 mongosh 定案）**；读面=补完整性核对+元数据读面 | cn=SDK 另批；us/hk=采集缺口 |
| 7 | P0 | 三表科目与缺失标记 | 部分 | `empty_reason` 已随行表 attrs 暴露（live JNJ=`no_data`）；原报/标准科目双列、追溯调整、审计意见分市场分级未做（审计意见 cn-only） | SDK + 上游 |
| 8 | P0 | 资本成本·股权成本按市场与公司重建 | ✅ RF 链全闭环 | CN 已动态（`$RF`=1.68%→`$RSE`=8.18%）；**US 已动态 ✓（S-0 live：`$RF`=0.0502=DGS10、`$RSE`=0.1152、`$WACC`=0.1134）**；**HK 已动态 ✓（12-28 script `1c11756f` 挂钩口径接 DGS10：00700 live `$RF`=0.0502、`$WACC` 0.0891→0.1027；EFBN 选型作废——长端实测不存在，见 §C 港美 RF 行）**；Beta 三地 1.0 中性（物化已诊断 NO-GO，见 B1 行） | ~~script 修复~~ ✅ 已落（`b01fea9b` + `1c11756f`） |
| 9 | P0 | 资本成本·债务成本与 WACC | 部分 | live `$WACC`：600519=8.09%（动态链完好）、**AAPL=11.34%（S-0 后动态链完好）**、**00700=10.27%（12-28 挂钩口径 `$RF` 后；此前 8.91% 为占位 RF 产物）**；股债权重与利息收支拆分未逐票验证 | 上游逐票验证 |
| 10 | P0 | 企业价值→股权价值调节链 | 未做 | 本批首登台账；上游无净债务/少数股东/受限现金/租赁调整链 | 指标层立项 |
| 11 | P0 | 可持续自由现金流（FCFF/FCFE） | 声明化 | `$FCF` 口径警示（含 DLAL，未拆 FCFF/FCFE）；两条路径重建未做 | 指标层立项 |
| 12 | P1 | 港美分部深研 | ❌ | `rptdom` cn-only 已显式声明；港美分部合集实测空 | 上游建库 |
| 13 | P1 | A 股分部明细与成本可比 | 部分 | `fund.segments` 双源合集有记录；跨源毛利率口径未归一（缺单位/口径对齐声明） | SDK 后续 |
| 14 | P1 | 美股分析师预测与修订 | ❌ | 无卖方一致预期源（登记「不做」）；`estimates.query_forecast` 美股 0/24 | 不立项 |
| 15 | P1 | A/H 股预测口径与公司指引 | 部分 | A 股 `$FC_EPS_2` 10/10、港股 `intl.query_profit_forecast` 9/10；`forecast` 动作 INPUT_INVALID（12-16 实测，待上游核）；公司指引无源 | 上游入口 |
| 16 | P1 | 港美治理与高管激励 | 部分 | US proxy（DEF 14A）不在 EDGAR 发现面；港股 CCASS/主要股东/南向持股有面；高管入口仅 A 股 | 上游 |
| 17 | P1 | 分红、回购与稀释事件 | 部分 | A 股 dividend 15 面 + buyback（预案/注销口径）；港美仅快照与有限专项，稀释事件无结构化 | SDK 部分 + 上游 |
| 18 | P1 | 会计附注与非经常项目 | 部分 | 附注三函数（`note_index`/`notes_for`/`note_stmt_values`）+ 会计政策族 cn-only；港美无附注 | 上游 |
| 19 | P1 | 竞争与经营驱动（量价/份额/订单/集中度） | ❌ | 宏观与行业序列不能替代单司经营指标；无订单/客户集中度源 | 上游 |
| 20 | P1 | 相对估值同业样本与历史时点 | 部分 | 倍数族现值/分位可用（A 股个股直出，港美走指数级 `trend`）；历史行业归属/退市样本/同日分母对齐无源 | 上游 |
| 21 | P1 | 银行资本与资产质量 | 部分 | `bank` 五面在 `tools/validate_catalog.py::DEFERRED_SURFACES`（5 项，未收编）；CAR 仅两家 A 股银行有值 | 上游填列 + 收编专批 |
| 22 | P1 | 保险专用（EV/NBV/CSM/偿付能力） | ❌ | 无结构化寿险/财险口径，物化库不含保险 | 上游 |
| 23 | P1 | 地产与 REIT（项目现金流/NOI/FFO） | ❌ | 无物业级数据与 FFO/AFFO 标准化；`O` 行情停更叠加 | 上游 |
| 24 | P1 | 资源与周期（储量/成本曲线） | 部分 | `rptdom.ops` 26 域有 A 股储量面（茅台空卡=无披露）；港美无矿山/油田级 | 上游 |
| 25 | P1 | 生物医药研发管线 | ❌ | 无适应症/临床阶段/专利到期结构化 | 上游 |
| 26 | P2 | 科技与消费单位经济 | ❌ | 无订阅/留存/CAC/同店结构化 | 上游 |
| 27 | P2 | 公用与基建受监管资产 | ❌ | 无核定资产基础/允许回报/特许权年限 | 上游 |
| 28 | P2 | 券商与资管资本占用 | ❌ | 与 #21 同批（金融垂直）；无分业务收入/净资本限额 | 上游 |

**汇总（12-26 复核：28 = ✅落地 2（#4/#5）+ 部分 14 + 未建/无源 10 + 未做 2）**：SDK 侧仍可
推进的只有 #6（招股书完整性核对+元数据读面）、#7（缺失标记分级）、#13（跨源口径归一）、
#17 部分；其余属采集/建库/指标层立项，本仓只能做诚实声明。

## ✅ 公告变更订阅（notice stream）端到端闭环（2026-12-14，test 环境验证）

`NoticePoller`（1.6.0 起）⇄ 网关 `/v1/notice-stream/{poll,read,ack}` ⇄ airflow
生产端三层全通：winmale `48140b06`/`69f675c6`/`bc34248d`（网关 + 合同文档
`docs/notice-stream-api.md`，4 处悬空引用销账；reset 把 seq=1 当合法流起点；
ack 绝对置位支持回拨）+ airflow `8bc79d28`/`79b47da6`（快车道 dataset 伴生
DAG、水位卡死守卫、`detect_notice_stream_health` 停摆检测、head 只按实际
插入 seq 推进）。test 环境 `20261214141237-bc34248` 七段 E2E 全过：poll
（首见 acked=head）/read（含头游标 + 字段白名单）/StreamReset 正负例/ack
对拍/回拨重放/计费（read 200 EC 固定档带 X-WM-Metering、poll/ack 免费）/
负例 400·401·405。

**遗留销账条件**：
1. **prod 开放**（✅ 2026-12-14 当日完成：winmale prod 随 `20261214144204-9967e1d`
   上线——该构建包含网关全部提交；airflow `make release` `79b47da6` 同日上线。
   prod 实证：poll/read 真连、盘后公告潮 644 条真实入流（cn head 343→995 跟随
   真实插入）、防虚推修复生效（eid 重复重扫批 head 冻结不再冲高）、快车道
   dataset 触发两连跑 success（15:35:34/15:44:06，单轮 ≈3s——端到端秒级，
   15m cron 退居兜底）。CHANGELOG Added 段随下个 wmshare 版本补（版本线
   并发会话持有，避免撞车；现网 SDK≤4.37.5 即可用——404 降级提示只在端点
   缺失时触发，prod 开放后自然不再出现）。
2. ~~快车道时延复测~~ ✅（见上，秒级实测）。
3. 既有残影：`head.hk=344`（首日崩溃-重试产物，单调无害），真实 hk 事件越过
   即自然覆盖，不手工修数。

## ✅ 已闭环（2026-12-10，4.29.0 同车）：segments.region/income 单期面移除（§3.5 第二例）

用户在文档站发现两面仍无时间参数，追溯定案：4.25.0 收缩批拍板只点名
products/business（region 当时因 clean 返回带 `report_sas` 锚 + 境内外聚合是
history 没有的口径而套不上 §3.5；income 源侧 `$INCOME_STRU_*` 是 symbol 快照
无历史）。2026-12-10 用户拍板两面**直接移除**：region →
`history(dimension="region", n=1, quarter)`（境内外聚合+同比口径随面收缩不
保留，知情选择）；income → `snapshot()["income"]` / `revenue_mix` 指标组。
随车：removed 桩 + MCP 动作移除 + R7 白名单/各基线销账 + script 侧两函数转
internal（snapshot 内部后端，skillhub wm_operating_segments 的 50/21 笔/30 天
内部调用不受影响）；用量证据（SDK 直调 48/19 笔、EC 341/207）入
CHANGELOG/COMPATIBILITY。同时销上批欠账：`financing.preshares.price` →
`issue_price`（R5）、financing 两面 boundary 补 R4 时点声明（R4）、
extractor `INCLUDED_NS` 补 financing/limitlist + 上游 financing manifest 补档
（inventory 484 账实对齐）。

> 教训入库：域 YAML 收编新面时，`extract_from_scripts.py::INCLUDED_NS` 与上游
> 域 `manifest.json` 必须同车——漏了当时不红（inventory 是在含未提交工具改动的
> 树里生成的），下次干净重提才爆。

## ✅ 已闭环（2026-12-09，4.27.0）

### extractor 漂移 —— 已修（`7a1fd87`）

`tools/extract_from_scripts.py --check` 曾报 `extract drift: ['inventory.json', 'metrics.json']`，
`tests/test_drift.py::test_extractor_check_no_drift` 随之在本机红（CI 因
`UPSTREAM_UNAVAILABLE` 跳过，属既有欠账）。

**处置已落地**：重跑提取器，`upstream_rev` 9c08d020 → 613ceab9，`function_count`
477 → 479。上游新增两个带 `xs:catalog` 注解的公开面
（`notice.query_major_events` / `pdf_doc.locate_multi`）已登记进
`tools/validate_catalog.py::DEFERRED_SURFACES`——**有注解但不收编**，收编需专批
（EC 实测 + 样本 + replay + 域 yaml 契约）。
后续：`notice.query_major_events` **已于 4.29.0 收编**进 disc.notice 域
（`cli.notice.major_events`，上游同批补 major 字段/limit 下推/12h 取数缓存——
实测冷 33.3 万 EC → 热 29 EC）；`pdf_doc.locate_multi` 仍在册（实现细节 vs
公开面待定性）。~~4.29.0 同时新增并发上游面 `limitlist.by_date/by_symbol` 的
DEFERRED 登记~~——**已于 4.30.0 收编**（涨跌停/炸板榜新域，见下）。

**limitlist 收编闭环（2026-12-10，4.30.0）**：数据面真相（当时库内仅
2026-12-07 起三日、「16 万行」是回补计划参数非实有——A4 同款二例）→ 当日
拍板回补，`task.global_trading_cn_limit_list.daily` DAG run
（test__2026-12-10T02:12:43，10:12→12:22 ≈2h10m）success；锚点
2020-06-01/2021-06-01/2023-06-01/2025-12-01/2026-12-09 live 探针全 HIT，
**coverage_start=2020-06-01**（回补后实测，非配置参数）。上游同批补
`limitlist.fmt_maps` 规范化（script 427bd33c：date ISO/symbol 裸码/率×0.01
小数/optional 键 nil 透传=CONOF 诚实缺列；顺带修正 const.xs 榜别语义笔误——
实测 U=涨停/D=跌停/Z=炸板，旧注释 Z/U 对调）。SDK 侧 market.limitlist 域
（by_date/by_symbol 双面 + fmt_maps internal，照 holdertrade/toplist 样板），
与 board.limit_pool 分工见域 notes（2025-04 起/status 枚举/streak vs 本域
2020-06 起/榜别随行/首末封板时间·炸板次数·封单额·连板统计·行业·双市值独有）。
DEFERRED 登记撤销。

> 后续再遇同类漂移：重跑提取器后先看 `validate_catalog.py` 的反向差集报错，
> 新公开面要么收编进域 yaml、要么进 `DEFERRED_SURFACES`（带理由注释），
> 不要塞进 `INTERNAL_HELPERS`——那会谎称它是实现细节。

### llms-full 体积余量 —— 12-10 减负批后余量充足（76KB 已释放）

`FULL_SIZE_BUDGET` 现值 **775K**（770K→775K：4.29.0 融资三面+重大事件提额），
实测一度 **770,685 B（余量 ≈4.3K）**；2026-12-10 减负批落地：
`_function_notes_digest` 跳过门面承载函数（其 notes/boundary 已随 API.md
内联接口节存在，188 行/76,199B 纯重复）——实测 **769,374B → 694,486B**，
余量 **≈80.5K**。非门面公开函数（27 行）与域级 notes（附录剥除后独有）保留，
信息不损失。

**下一批加内容前无需再减负**；若未来余量再度跌破 10K，剩余旋钮=
GUIDE 中与 API.md 重复的段落（57KB 段）与 API.md 长尾接口章节出内联
（结构级大改）。提额须在 `tools/gen_llms.py` 的 `FULL_SIZE_BUDGET` 行内
注明批次与实测值（既有约定），并同步 `tests/test_llms_budget.py` 硬闸。

## 2026-12-09 回放夹具覆盖缺口（文档执行闸的 baseline 块）

`tests/test_docs_code_blocks.py::test_fixture_gap_blocks_are_ratcheted` 的 baseline
（**机器事实以该测试内常量为准**）列出「文档有示例、回放夹具未拍」的块。

**2026-12-12 夹具补拍批（4.36.4）清账 9 条**：README screener 全市场查询、
GUIDE backtest/港美多市场/期货/fx/官方储备/美宏观五块、cbond.daily、
cbond.board——28+2 组合 live 实拍转罐头（`tests/fixtures/replay_data.json` 新增
kline_ext/backtest_cans/intl_ext/calendar_us/futures_m/fx_cans/macro_ext/
us_macro_cans/cbond_cans 九段 + screener 全市场信封），`tests/replay_client.py`
fx/us_macro/intl/cbond 四域由整域垫片转「已拍方法逐面回放」，`ReplayClient`
新增 market 路由（hk=00700 / us=AAPL）。示例 14（转债双低）随之可离线全链跑通。
**实付成本复盘（生产 call_logs 对账）**：本批 31 笔实拍实付 **≈16~20 万 EC**，
显著超出立项时「少量 EC」预估（≈2~3 万）——大头两处：①`cbond.event_list`
全量（750 行）单笔 6.4 万；②`backtest.run` qfq 长区间（2~3 年）实付 ≈2.3 万/
笔，约为线性成本模型 10 倍（复权因子腿计费）。**教训：夹具补拍预算闸不能只按
estimate_cost 线性外推，实拍前对长区间/全量面先单笔 probe 再拍板**。
**余 4 条留账**（单块清账需 2.5 万~10 万+ EC，专批处理）：GUIDE 全门面巡礼大块
（~50 调用混 period="both"/cbond article/figures 链/min3s/margin.query 等）、
statements.income(period="both")、dividend 四连块（rating 依赖 cron 物化 memo）、
statements.indicators years=10。

**为什么值得补**：这些面此前**没有任何离线形态守护**——夹具返回形态与真实门面
同构才有「文档照抄能跑」的保证。补齐后棘轮要求从 baseline 删除（只降不增）。
（4.36.2 已按同范式清掉 intel 两面的回放缺口：实拍样本转罐头。）

## 站点指标目录滞后（metricsCatalog.json，跨仓台账盲点补登 2026-12-12）

open-platform 站点的 `src/data/metricsCatalog.json` 停在 2026-12-10（Jerry 机器的
winmale/scripts 检出生成，published 2979），wmshare 侧指标已到 3029（差 ≈50：
4.34.0 宏观 28 码 + 并发批新增）。**2026-12-12 实证：这不是「把生成器指到本机
`../script` 就能解」**——两树语料双向分叉：Jerry 树 raw_unique=4195 / origin/main
本机树 4076；本机树直跑会 **-536 码（screen.xs 408 个，60ad26b2 重构后表常量
`[...]` 语法生成器正则不认）+ 414 码**，指标目录页会可见回退。生成器
`scripts/gen-data-catalog.py`（站点仓）的解析语法与 Jerry 树当前内容耦合。
**解锁路径（需 Jerry 协同，任一）**：① Jerry 树推齐 origin/main 并确认生成器在
main 树上输出无损（可能需给生成器补表常量语法）；② 双方确认 winmale/scripts 与
end/script 是同一仓的两个检出后，统一以 origin/main 为唯一语料源重生成。
登记前指标目录页新码不可见属已知滞后，不影响接口页。

## 2026-12-12 年报原文表能力全链路删除（用户判定废弃）

用户判定「年报原文表」能力已废弃，要求全删。删除前实测确认**无任何活依赖**：
页面入口早于本次已下架（`assets/cn/company/config.json` 原文表项不存在）、DAG
2026-10-13 已注销（`dag_registry.yaml` 仅剩注释）、cron/task_catalog/atomic_tasks/
SDK 目录四重零引用。

**已删**：script 仓 服务端读库（5 文件）、页面端点脚本、
两个 xs 测试、`docs/xs/DOMAIN_LIBRARY.md` 对应条目，
并精确清 `func-catalog.json`（7 条）、`discover-index.json`（7+1 条）、
`builtin-symbols.json`（7 条）三生成物（全量重烤会因本机 Go 工具链版本差异引入
约 170 行系统漂移，故按 qualified 名精确删除）；airflow 仓 `bssaa/config.py`
三块（集合清单常量 + 任务配置构造函数 + 展开）、
`bssaa/pre_processes.py` 的对应预处理器段（123 行）、任务模块、DAG 工厂、dbtool 的对应入口、对应测试；`dag_registry.yaml` 改为永久「勿重建」注释。

**未动**：raw 层原文三集合、附注读面依赖的预处理集合（rptdom
附注读面依赖）、`bssaa/pre_processes.py` 的 `_rptstd_*` 共享 helper（rptstd 仍在用）。

## 2026-12-12 上游 bank 五面待收编（DEFERRED 登记）

上游并发批（`f8884ff9`）新增 `sys/bank/metric.xs` 五面（`metric_ids` / `metrics` /
`series` / `board` / `coverage`）：银行监管指标库，数据源 `raw.rpt_bank_metric`，
2021-2025 五级分类 8 指标 + 拨备类，每条指标带 `status`（ok/review/unavailable）
与 `assertions` 三档校验。有 `xs:catalog` 注解、已进 script 侧 func-catalog。

**处置**：`bank` ns 已补进 extractor `INCLUDED_NS`（使 inventory 如实收录），
五面登记在 `DEFERRED_SURFACES`——**只登记不收编**。收编需专批：`status` 三态
语义合同（`unavailable` 不是 0 的口径必须写死）+ `assertions` 字段声明 +
EC 实测 + 样本 + replay + 域 yaml（含 units/ranges）。

## 2026-12-09 原始库访问隔离（P0 安全）

用户红线：用户不能访问原始库，只能访问清洗库；需要 raw 的场景经服务端脚本转发。
机制与验收见 `SECURITY.md`「Raw-store isolation」。

**已落地**：内核脚本帧追踪（帧栈维护 + 函数调用切到定义文件）+ 全部 store 读入口
闸门（11 个）+ 用户面源码读取白名单（只放行用户工作区）+ host 侧授权表加载器
（服务端持有：库名 → 数据访问实现脚本，用户面永不授权）+ 前端 3 处直读迁移为
服务端脚本转发。内部文件名/路径细节见仓内 SECURITY 机制描述，公开面不点名。

**待办（未闭环）**：

1. **`requires: {path: sys/<ns>/init.xs}` 协议暴露（另批）**：34 个域 yaml 与
   api_pack 的调用协议里含内部入口脚本路径（入口脚本，非实现文件，历史定性
   风险可控）；协议级收口（opaque domain handle）需服务端配合，登记待立项。
2. **`employee/wm-product/catalog.json`** 76 条脚本路径明文（公开 pack）。均为入口脚本
   （`assets/pages/**`、`web_echo/**`），不含 `sys/**` 实现文件，风险可控；若要彻底收口
   可改 opaque capability id。
3. **`store.insert/update/upsert` 不在本次闸门内**（走 `storeWriteGranted` 另一套
   capability 判定），如需对称管控另批评估。
4. ~~observe → enforce 切换~~ **已完成（2026-12-09）**：授权表切 enforce 并同步
   服务器脚本目录；切换前对拍零漏登，test + prod 双环境验证全绿（红线全拒 /
   业务全通），跨请求隔离多轮交替无泄漏。回滚：授权表 mode 改回 observe
   （分钟级热重载生效）。
5. ~~skillhub 直连 Mongo~~ **已处置（2026-12-09）**：该脚本实为内部工具（其连接
   串解析链只指向内部开发机配置，外部 pack 用户本就不可用），随 pack 化误带出。
   已从 pack 移除并回内部目录，skill 文档改为引导 SDK 门面；公开包内不再有
   可执行直连通道，也不再有库名。
6. ~~公开文档/包内的库名暴露~~ **已清零（2026-12-09）**：SDK 源码/catalog/公开文档/
   skill pack 全部改中性表述，泄漏门禁（check_leak）已加该前缀禁词防回归；
   财报「会计政策」门面同步改为转调服务端页面读面（SDK 曾内联直读提取库，
   隔离 enforce 后该门面被拒，已随本批修复）。

### prod 部署来源核查 —— 已查清（2026-12-09）

此前账本记「prod 跑的 commit 不在主线历史」，**结论是误判**，原因是核查时本地
仓库落后于远端（未 `git fetch`）：三个并发 commit 都在 `origin/main` 上，prod
运行版本经构建信息逐版核对全部对应主线（由正常 CI/发布链路推进，无来源不明
的产物）；内核依赖版本与本批发版一致；隔离机制在每个新构建上都重新装载。
脚本目录逐文件对拍，唯一差异是「提交晚于部署」的正常时序（并发同事的修复
在部署后才推送），非来源不明的热修。

**结论**：不需要回滚或重发。

> 教训：跨会话核查他人部署时，**先 `git fetch` 再看 commit 是否存在**。本地对象缺失
> 只说明本地没拉过，不说明远端没有。这次差点把正常发版误判成「来源不明的产物」。

### ★发布停摆事故：手工部署残留锁卡死 CI 部署队列（2026-12-09，已处置）

**现象**：一个已推送的修复迟迟未上线 —— **推送成功 ≠ 已上线**。

**根因链**（实测）：此前一次手工部署异常退出，未释放部署锁；CI 部署 job 与手工
部署共用同一把锁且无 stale 检测，卡在锁等待直至超时，发布队列停摆数十分钟。

**处置**：清除遗留锁后 CI 数十秒内恢复并完成部署，线上内容与主线一致。

**遗留改进项（需改 CI/manual-install，按纪律先提不改）**：

1. **锁加 owner 与过期判定**：锁内写 `pid`+`host`+`started_at`，等待方发现
   持锁进程已死即自动抢锁（当前是纯存在性判定，无 stale 检测）。
2. **手工部署改走 CI**：手工路径与 CI 抢同一把锁却不受资源组串行化保护，
   是本次事故的结构性根源。要么禁用手工路径，要么独立锁且只做内容落盘、
   切换仍由 CI 完成。
3. **部署后自检**：CI 末尾加「构建 HEAD == 线上 manifest 里 commit」断言，
   避免「job 绿但没切」。
4. **手工部署也写 manifest**：缺 manifest 时「线上到底是哪个 commit」无法自证。

## 2026-12-09 接口设计对标重整批（4.26.0）后续路线图

重审全文见 `docs/INTERFACE_REVIEW.md`（D0 逐域对标 / D1 锚点三分法 104 条定性 /
D2 组合面六条门槛 / D3 冗余候选 / D4 基本面动线）。后续批次（未排期）：

1. **script 同车批**：`cli.rptdom.ops/ops_index` 转 internal（双暴露收敛，kline.bars
   先例）+ policies memo 物化（按期不可变数据，指纹 memo 范式）+ cbond 行内 `asOf`→
   `as_of` 跨仓改名（canonical-only 别名政策）。
2. **合同声明批**：R7 存量 ~45 面补目录 shape 声明出账 + `cbond.daily/report`/
   `backtest.run`/`index.bars` 组合面 returns 字段声明（重拍预算 ≈100k EC）。
3. **补锚批**：~20 面需上游补真实时间字段（screen 族筛选基准日、cbond 截面 MAP
   行情日、moneyflow 行情日等，清单见 REVIEW D1）。
4. **冗余取证批**：`dividend.screen_*` vs `screener.query`、`statements.notes_index`
   vs `notes`、`cbond.kline_window` vs `cbond.bars`、`stocks.limit_price(s)`——四证据
   （字段超集/EC 对比/30 天生产用量/examples 引用）取证后用户拍板 §3.5 收缩名单。
5. **notes_index memo 核查（上游）**：上游声称 `m_rptdom_noteidx:v1` 12h 热路径
   ≈1-20 EC，但 2026-12-09 三次跨调用实测均冷值 294,885——护栏权限/部署版本/键
   版本三选一排查；核查结论出来前 SDK 文档按冷值口径。

## 2026-12-09 覆盖度发现批（正查已交付；反查未排期）

**已交付：`statements.coverage`（= `rptdom.coverage`，script `ba11e8b3`）**——单票
数据覆盖体检（26 域×期次，冷 ≈1-3k EC/票、memo 热 1-20 EC）。背景：2026-12-09
「茅台×ops.reserves 空卡被误读为接口故障」一键测试事故——披露依赖型数据（矿区
储量/产销/客户集中度等）此前无任何「这只股票有哪些数据」的发现面。动线：先
coverage 体检→对 has_data=true 的域调 ops 点查。

**未排期：反查 domain→symbols（选股式发现：「储量域有哪些公司有数据」）**。
BSSAA 无 prefix/distinct 原语，请求时现算 = 5.4k 票×26 域点查 ≈1500-2000 万 EC
（触发 INTERFACE_SPEC §4.1 红线，MUST 走物化）。推荐路线：airflow
夜批（wrap_rptdom，02:00/04:00/05:00，BSSAA 装配链
`_RPTDOM_BSSAA_SPECS`，跨仓内部名按规范不点名）投影时顺带写覆盖度倒排文档（如 `{domain, symbols[], asof}` 一份/域），
读侧 = 1 次 `store.find` ≈数百 EC，正查反查均可从它派生。备选：XS 侧 cron 分片
扫（board.cl_slice 范式，6-8 片×26 域，周更 ≈800-2000 万 EC/轮，物化三件套）。
INDEX_FIELD_LOAD/INDEX_COLUMN_DISTINCT 不适用（rptdom 投影在 alt.bssaa LIST doc，
非查询索引列——引擎侧加 `$RPTDOM_*` 覆盖列超出 script 仓范围）。

## 2026-12-09 4.25.0 接口收缩批（已交付）

**重叠收缩首例（COMPATIBILITY §3.5，产品拍板「直接删除不留窗口」）**：移除
`segments.products` / `segments.business`（history 带锚点超集；30 天生产用量 0 笔；
products clean 路径 600519 返回 0 行的正确性缺陷随之销案——history 的期次逐维枚举
本就为修它而立）、`moneyflow.last`（与 bars 字段/EC 全同）、`margin.latest`（EC
倒挂）。同名门面保留 `removed` 指引桩至 5.0.0；script 侧三函数转 internal
（`7b89064e`）。`tr_text` 并入 history 行（缓存键 v1→v2）。

**复核勘误（对 12-09 调研代理结论）**：①「boundary 陈旧指针」大部分为**误报**——
`notice.query_by_symbol`/`notice.query_find`/`bonus.query_list`/`forecast.yjyg_rows`/
`disclosure_rows`/`moneyflow.query_bars` 都是真实存在的 catalog 函数名（inventory
逐名核验零命中不存在引用）；全量扫描无真陈旧指针，**不设新引用门禁**。②「stale
样本」实为家族抄写缺陷：`dividend.last` 整包抄 `bonus.query_list` 合同——已在
gen_api_docs 加「底层≠门面名时 DOC_SPEC 覆盖」规则并补契约（EC 109 vs 1,572 有
独立价值，**不删**）。③`estimates.query_forecast` vs `detail` 维持 12-05 销案
（46 字段相同但汇总/分机构分工 + 互指边界句齐全）；`board.moneyflow_last` 保留
（便利面）；`margin.query`/`notice 五入口` 等单期面均有省 EC 硬证据，不动。

**组合面 wtu/boundary 清欠**：etf 九视图 9 面 + dividend.last 已补料源；其余 14 个
空合同组合面（statements 七面、cbond.daily/article/figures、backtest.run、
index.bars、kline.adj_factor、dividend.diagnose）下批同法补（DOC_SPEC 或 yaml）。

**R7/R8 账本**：R7 136→131（移除 4 面 + sas 系白名单出账 3 面；后经 4.26.0 声明批与
4.31.0 陆续出账，2026-12-11 实测 **105**）；R8 12→4
（回填 8 面 + 留账 4 面均有诚实理由：diagnose/profile 无截止日语义、calendar
空窗口、daily_basic_coverage 隐藏面）。**34 域 caliber/period_anchor 全量声明仍留
P2 未动**（P0 白名单+棘轮已达成「新接口硬拦」）。

## 2026-12-08 4.24.0 分部多期批（段 A 交付中 + 并发欠账）

**背景**：用户实测 `cli.segments.products` 返回行**无任何期次字段**（无法自证数据属期、
无法跨票对齐、无法多期分析）。追查结论=**读面缺失而非存储缺失**：清洗档
`optr{goods,business,area}_clean.PROPS.<sym>` 一档一期、历史完整（实测 600519
area 68 期 / business 78 期 / goods 30 期，最早 2001:Q4），而 `sys/segments` 全部读面
只取最新采样点；上游 `init.xs` L1 注释「历史多期序列、名目跨期对齐后续再开」即指此。
页面侧早已实现多期（`经营分析/read.xs` 用 `cursor.ys(11)`+`AT(sas,$TRB/$TRG/$TRA)`；
`deepread/*/money.xs` 用 clean 码 15 年 + 当年中报），SDK 落后于自家页面。

**段 A（交付中）**：新增 `segments.history`（script `b5fb0877`）
- 实测依据（Phase 0 探针）：`$OP_*_PER_STOCK` 值=**元**（指标标签写「亿」是错的，无需
  换算）；`AT(历史 sas, 码)` 逐期正确、与 `store.get` 零差异；clean 档 `store.get×1`
  取 income+cost（1,874 EC/11 期）比 `AT×2`（3,591）省 45%，raw 档 `store.get` 拿不到
  props 故兜底才用 AT；clean 档**零合计行污染**（上游已剔，域库不加过滤不会算歪占比）
- 修正的既有隐患：`$OP_GOODS_TWO_LIST_LAST` 锚在**区域**档 `m_op_tr_sas_last`，
  600519 区域最新 2026:Q3 而 goods 最新 2025:Q4 → 既有 `query_products` clean 路径
  返回 0 行（raw 却有数据）。history 按各维自己的 key 独立枚举期次，不复用区域 SAS
- 口径：照搬页层 `segment_mix`（剔合计/小计/总计/汇总 + 空名、ratio 分母=当期有效行
  合计），但**保留负值行**（银行「抵销」-7.5 亿是真实会计口径，页层为画条丢弃）；
  只丢 `num==0` 占位行（raw 档大量存在：其他业务/平衡项目/调整项目）
- `cost` 按分部名对齐，对不上为 nil（business 维成本常是「其中:」子项粒度，000333
  实测 2024/2025 年报全对不上、2023 年报能对上）；`end_date` 由 sas 推导
  （`props.reportDate` 实测恒空）
- 行字段 11 个含三个判别/锚点列：`period`/`end_date`/`report_type`/`dimension`/
  `source`（clean|raw 自证口径）；**不放中文 label**（展示层文案）
- `CONOF` 对数组返回值**不展平**（实测 flat 仍是嵌套），展平用双层 append（与
  MAP+CONOF 方案 EC 相当 3,591 vs 3,645）；`years` 精确匹配（CONTAINS 子串会把
  `[202]` 误命中 2024）；`limit` 按期截断不撕裂「期×维」业务块

**段 A 验证（2026-12-08 完成）**：
- **分源对拍**：24 票（含 B 股 200596/900901、亏损 600115、银行/保险、无分部票）×
  三维 × 11 期（+4 票 quarter 档）= **1,966 行 0 差异**（`source=clean` 对
  `store.get().props`、`source=raw` 对 `AT(sas,$TRx/$COx)`，逐名逐值 rel 1e-12）。
- **边界**：n=1/28、years 显式（忽略 n）、sampling 两档、空维票（900901 返回空表）、
  合计/零占位剔除、缺档期不出行、limit 按期截断、越界参数 UsageError——17 项全过。
- **EC 实测**（600585/600276/000002 × 11 期 × 三维）：冷 7,918~21,814 EC、
  同 asof 复跑 828~1,357 EC、空维票 152 EC；`estimate_cost` 档 800~22,000
  （model=measured，`tools/audit_ec.py` 已加回归探针）。
- **A3 自查修出的缺陷**（均已修）：缓存键漏 `limit`（小 limit 冷结果污染大 limit）；
  门面越界参数静默回落（dim/sampling/n/limit 改为 UsageError）；行序未保证
  「期内收入降序」（门面 `_neg_tr_key` 收口）；`cost/margin/ratio` ranges 拒绝
  负值抵销行（cost/margin/ratio 放宽为 ±1e13/±100）。
- **样本**：`segments.history` 实拍（000333 business n=3×limit=2，3 期 6 行、
  11 字段，3,802 EC）；api_pack 实测 1,856,560B，预算 1850K→1860K。

**预算提额（按先例）**：`API_PACK_BUDGET` 1840K→1850K（4.23.0 sw.valuation 样本）
→1860K（段 A）→1900K（分钟/Tick 批，实测 1,873,038B）；`FULL_SIZE_BUDGET`
724K→732K→745K（分钟/Tick 批实测 740,383B；测试硬顶同步 <748K）。

**分钟/Tick 收编（2026-12-08 完成，随 4.24.0）**：原 DEFERRED 的 3 个公开读面
`kline.min3s` / `kline.min_bars_coarse` / `kline.trades_today` 已按专批收编：
目录/YAML 字段合同（time/last_price canonical、limit=500 SDK 默认）、门面、
成本模型四档 live 校准（min_bars 400~1000 / trades_today ≈50 EC/行 /
min3s ≈12.3k / min_bars_coarse ≈44 EC/行）、3s/长周期实拍样本、live 冒烟与
reconciliation 分支字段（trades_today.kind）全齐；`min1`/`min_bars` 同批补
采样/回补 OHLC、quality、volume_delta/amount_delta 与 120 天窗口。


**段 B（2026-12-08 已交付）**：P0 14 接口期次锚点 + 门禁 R7/R8/R4。
- script `67581b27`：`equity.query_hgt.trade_date`（raw TRADE_DATE 归一）、
  `query_capital_change(_at).end_date`（结束日期/变更日期/公告日期跨市场归一，
  TIME_FORMAT 解 epoch）、`sw.valuation.as_of`（payload.as_of）、
  `sw.share/returns/dividend.report_period+period_mixed`（逐成员
  `$REPORT_PERIOD_LAST`）、`sw.efficiency.report_period`（cursor.last(Q4) 取财年）、
  `board.concept_members.trade_date`（`INDEX_INFO(idx).opts.quote_date`，实测
  2026-12-08；缓存 v1→v2）；equity fmt 缓存 v3→v4。
- SDK：`query_capital_change_at` 回显 annual/sampling；`indicator.get/metrics/
  basic/financials` 新增 keyword-only `with_asof=False`（True 时
  `{value(s), as_of, period}`，默认形态不变）；`screener.query` 信封 `as_of`
  取 serving 报价日（自定义 idx 留空，因 `INDEX_INFO` 对未加载索引会 500）。
- **门禁**：R4「收盘」收紧为复合词（修「前收盘」假阳性）；R7/R8 采用
  「存量审计 + 棘轮」——`tools/audit_field_spec.py` 输出无锚点接口与空 `as_of`
  信封，存量冻结在 `tools/period_anchor_baseline.json`（合并后 R7 136 / R8 12），
  `tests/test_period_anchor_ratchet.py` 只降不增；新接口违规即 CI 红。
  **偏离**：原计划的域 yaml `caliber/period_anchor` 全量声明未落（34 域混合
  calibers + 静态面占比高，一次性加会引入 138 条噪声）；当前以字段白名单 +
  棘轮达成同等「新接口硬拦」，caliber 声明留 P2。
- 验证：14 项 live 逐个锚点在场（hgt 2026-09-30 / 股本 2026-05-28 / sw
  as_of 2026-12-07 / 成员期 2026-Q3 / 人效 2025 / 概念 2026-12-08 / 选股 2026-12-08 /
  indicator 2026-09-30·2026-Q3）；样本重拍 11 面；全量门禁 + pytest 绿。

## 2026-12-08 工程质量治理批（已交付 + 阻塞 + 未排期）

**已交付**：
- 目录重抽至 `script@7483a6b2`（inventory 472 = 453 对外 + 19 helper）；
  `pdf_doc.read_text` 补 `opts` 契约；六 gen 与基线级联全绿。
- ruff 接入（`E4/E7/E9/F/I/B`，行宽 `E501` 延后）：142 → 0；顺手修掉两个真实缺陷
  （`replay_client` 未定义 `sym`、`test_contract` 重复字典键）；CI + pre-commit 同步。
- 依赖上界（`requests<3` / `PyYAML<7` / `pandas<4`）+ `requirements-dev.lock`
  （uv `--universal --generate-hashes`）；CI `pip-audit --require-hashes` 通过。
- `estimate_cost` 954 行单函数拆为 `_cost_models` 分段模型（`estimate_cost` 13 行）；
  2,360 条金样差分 0 差异，`tests/test_cost_models_golden.py` 守护。
- 覆盖率补强：`cli.py` 69%→84%、`mcp/cli.py` 73%→90%（综合 88%）。
- `docs/RELEASE_PROVENANCE.md` 落地；`generated-images/`、`.DS_Store` 移出跟踪。

**阻塞（后端 / 数据侧，非 SDK 改法）**：
- `validate_examples` 唯一红项 `sw.valuation:sample_error`：服务端 500
  「行业估值快照镜像未命中（level=2）」。待工作日 09:35/16:35 cron 写暖后
  `python tools/generate_api_pack_samples.py --reshoot sw.valuation`。
- 4.23.0 tag 因此暂缓；上述样本转绿后按 `docs/RELEASE_PROVENANCE.md` 发版。

**未排期**：
- extractor drift 在无 `../script` 树的 CI 中自动 SKIP（当前唯一防线是维护者本地）；
  若要 CI 可判红，需 pin 上游 rev 或冻结签名夹具。
- `api/__init__.py`（约 8.3k 行）与 `mcp/tools.py`（约 1.5k 行）按域拆分（路线见
  `_cost_models` 先例：逐字搬运 + 金样/合同测试守护）。

## 2026-12-07 Dream 专业版批（批次 1+2 已交付待发 + 批次 C 未排期）

**15 tab 覆盖矩阵结论（批次 2 方案，已按页结构全面调研）**：三大报表/主要指标/
财报政策/股东股权/机构持仓/资金流向/舆情公告/盈利预测/经营分析主营构成 高coverage
已覆盖不重做；真缺口三块=指标多期序列、公司投资+重大合同、行业比较同业对比。

**已交付（4.21.0 待发，批次 1+2 同车）**：
- `equity.query_exec_change_history`（高管逐笔增减持全史：交易日口径、关联人/交易方式/结存；
  与 `holdertrade.by_symbol` 公告日口径不同；`direction` 0 量为 null）
- `equity.query_executives` 字段扩展（`rank_code`/角色位/`hold_ratio` 小数/`hold_market_cap`/
  `industry`/`report_date`/`resume`；定向换缓存键 `executives_v2`，旧 v3 档不污染）
- `equity.query_staff`（员工构成：`m_employee` 主源、只取 Q4、金额=元/人效=元/人；
  母子公司/离退休为源披露字段，缺失 null；不依赖 rptdom）
- `equity.query_holder10_history`（十大流通股东多期 + 加仓/减仓/新进/不变三件套；
  期次升序、`hold_ratio`/`hold_ratio_qoq` 小数；8 期约 3 万 EC 量级）
- `indicator.history`（指标多期序列通用底座：报告期轴长表 period/end_date/code/value/units、
  逐码台账换算、nil 不出行；`_LAST`/分位/窗口平均/一致预期/DCF/行业聚合码双层拒绝
  ——上游 metric.hist_deny_reason + SDK taxonomy scope/window/status；
  now 锚码逐族实测留证 script/tmp/phase0；缓存 m_mhist:v1 带 asof 门控；
  成本 ≈8–13 EC/值。覆盖专业版 盈利/成长/运营/偿债/现金流/估值等 10 个只有当前值的子页）
- 公司投资四页 + 重大合同两页（F10 披露口径源 alt.bssaa 直读，A 股）：
  `equity.query_raise_projects`（募投项目）/ `query_lt_equity`（长期股权多期，asset_ratio 已对拍）/
  `query_wealth_mgmt`（委托理财，kind=quota/item 两类行）/ `query_securities`（证券投资多期，
  源 QMJZTB 口径未定不透出）/ `query_contract_stats`（年度统计，当年未披露完 total_amount=null）/
  `query_contracts`（逐笔明细，金额嵌 contents 文本 v1 不抽取、year 过滤）

**边界/已覆盖不重做**：股东增减持 `holdertrade.by_symbol` 内容已覆盖（公告日口径）；
机构持仓、三表/附注/会计政策/经营域/盈利预测/公告/质押/解禁/回购/并购重组/
对外担保/诉讼/违规处罚均已暴露；行业估值序列已有 index.trend/valuation。

**批次 C（2026-12-08 L1×L2 补调研后修订：五缺口全收，逐面 Phase 0 先行）**：

> 对拍口径：以专业版截图 15 个 L1 tab 为需求源，`script/assets/cn/company/config.json`
> （13 组 63 个 L2 子页）+ `assets/pages/cn/company/` 目录树为证据并集。三级判定：
> ✅ 单一接口直达约 57 页（三表/主要指标/财报政策/股东股权 11/11/机构持仓 4/4/
> 公司投资 4/4/舆情公告 5/5/业绩披露/盈利预测当前值/分红股息/资金流向龙虎榜两融主力）；
> 🟡 底座组合可达不立项（见下）；❌ 真缺口 5 项如下。注意 config.json 与线上导航
> 存在结构差异（缺资金流向/财报政策组），页面级字段清单以每面 Phase 0 读上游
> `.xs` 实现为准（行号引用留证），不做名称级想当然。

1. ✅ **行业比较六视图 → 4.23.0 `sw.*` 五面已交付**（估值比较/收益率比较/人效比较/
   股息比较/占比分析）。库名 **sw**：`industry` 是引擎内建符号（申万成员映射 +
   industry_ops.* 族），撞名=静默 null（index→indices 同款先例，2026-12-08 生产实锤）。
   估值快照=上游 cron 写暖的**全局镜像键**直读（MEMOXS 脚本栈族跨帧不可读实锤：
   函数帧 cacheget=nil/memo.get unit not found/全局族键可读；上游 valcompare 三分支
   各加一行 memo.cacheset 镜像，冷算禁用 14 万+ EC、陈旧 6 交易日拒服务）；
   成员四截面=所属三级行业成员 CONOF（含 B 股；员工族码必须年报轴 AT 绑定；
   整面实测 21 员 share 3,500 / dividend 1,302 / returns 7,310 / efficiency 2,220 EC）。
   **白酒竞争坐标不做**：上游 `行业比较.白酒竞争坐标.xs:9` 硬编码 3 家公司字典
   （600519/000858/000568），行业特定无通用化价值（宁缺毋滥）
2. ✅ **经营评述逐期正文 → 4.23.0 `text.biz_review` 已交付**（alt.bssaa
   `cn/hk.askcibizreview.PROPS` 直读；CN=披露抽取全文 content/char_count/
   extract_partial，HK=回顾+展望分离；报告期升序；≈14 EC/期；内容面披露原文
   属性例外口径见 market.text 域 notes）
3. **销账（2026-12-08 Phase 0 实证，不立项）**：①一致预期历史已被
   `estimates.query_forecast` 承载——org_code=00000000 共识快照行在族内
   （600519 实测 7 期，eps/pe 逐发布日变化，org_name=近六月平均）；②一致预期
   **净利**上游恒 nil（共识行只有 EPS/PE，净利在明细族且分机构），硬造=推算；
   ③**目标价**：ylycjgyc/ylycycmx 两族全键均无 TARGET_PRICE（detail 族 25 键
   实测），上游不存在该字段。HK 侧已有 intl.query_profit_forecast
4. **销账（2026-12-08 Phase 0 实证，不立项）**：可差分白名单=上游已有
   `_SQ` 单季码族且全部 active（$TR_SQ/$NP_SQ/$NCFO_SQ/$DPPR_SQ 四流量码，
   scope=stock window=none；比率码不可差分不设码）——单季序列已由
   `indicator.history(codes=["TR_SQ",...], freq="quarter")` 承载（600519
   实测 Q2 396.5 亿→Q3 398.1 亿逐季变化）；暴露面补一条使用示例即可
   （indicator.history 使用指南，随车）
5. **HK 高管专属结构**（两册/角色位/学历档）另立 `intl` 接口；HK 员工自由键值不做 typed API

**🟡 底座组合可达（不立项，落 indicator.history 使用指南组合示例）**：市赚率
（PE÷ROE 两码组合，目录无现成码）、盈余再投资、杠杆率（两融余额/流通市值）、
成本分析部分视图、银行/保险/证券专项（statements 字段为主；净息差等专项指标码
目录 0 命中）；PEG 族码存在（9 命中）但逐码过 taxonomy scope/window 认证。
「公告之重大事件」类目映射**已核对（2026-12-08 探针，组合可达不立项）**：上游
页面数据=`m_major_*` 指标族（$MAJORALL_EVENT_TYPE/NOTICE_DATE/LEVEL1_CONTENT/
LEVEL2_CONTENT/SPECIFIC_EVENTTYPE/INFO_CODE 六码全部在册且 active、scope=stock、
window=none——指标层/indicator 路径可达），公告列表侧 notice.categories 14 类
（pledge/reduction/report/…）语义横跨该页各分册（业绩披露/利润分配/交易提示等），
无一一对应「重大事件」单类；不缺新接口，缺的只是使用指引（可随组合示例批
一并覆盖）。

**批次 C 内优化项（随车，2026-12-08 交付）**：
- ✅ `bonus.fmt_maps` v4：行补 `status`（方案状态原文：董事会预案/已执行/取消/否决/
  不分配，与内部 rpt_* 过滤同源）与 `kind`（分红类型：年度/中期/转增，源未披露为空），
  缓存 `m_bonus_fmtmaps:v3→v4`。**勘误**：原登记的 `announce_caliber`（首次公告日）
  实测 24 行仅 1 行有值且与公告日期同值=零增量信号不做；`pay_arrival_date`/
  `payout_annual` 已由既有 `pay`/`payout_ratio` 承载（登记时误列）；props 另两枚
  未映射键 `marketDividendAmount`（与 total 量级重叠、语义不可证）与 `财报时间`
  （被 sas 承载、特别分红行会把公告日写进该键）不暴露
- ✅ `holdertrade.by_symbol` 读路径切 BSSAA `cn.holdertrade.LIST.<裸码>` 分档直读：
  **读侧** raw 全市场档扫描 5.4万~8.3万 EC/百行（cap=200 一发 14.3 万）→ BSSAA
  61 EC/百行（~1000×）；**端到端**冷态 83k/百行（扫描主导）→ 33k/百行（fmt_maps
  归一 ~200/行 + CONOF 适配 ~95/行 线性主导）= **~1.6~2.5×**，且冷态成本变为
  行数的稳定线性函数（旧随全市场档量浮动）；热态 ≈288 EC 持平。行适配回 raw
  合同（比率 ×100 交 fmt_maps 统一归一，二次舍入实测 216/789 行差 1~3 ulp、
  rel ≈1e-16，façade 级不可见）；缓存键 v1→v3（CONOF 版）带 BSSAA 头锚
  （清洗落档即前移零滞后，替代旧 raw 全局锚的清洗滞后窗劈叉）；签名/帽 200/
  输出字段不变（部署前 25 票 789 行快照对拍 G/C/P 全覆盖 + 部署后全数 PASS；
  附带改善：raw 行 1,914 个 NaN 槽位源头清除，`_raw=True` 不再可能打穿网关）；
  同批 `after_share` 量级帽 1e11→1e12（工行汇金持股 1.24e11 股曾被误拦）
- 按需再立项：分机构类型持仓聚合、~~增发配股明细~~（**已交付 4.29.0**：`cli.financing.events/preshares/bonds` 融资事件三面）、薪酬结构明细、股权激励行权；
  不做：新闻正文/情感打分、US 盈利预测

## 4.23.0 发版阻塞（2026-12-08：sw.valuation 样本 + script 部署停摆，已定位）

- `validate_examples` 唯一红项：`sw.valuation:sample_error`。2026-12-08 重拍仍
  HTTP 500，服务端正文为「行业估值快照镜像未命中（level=2）；镜像随工作日 09:35/16:35
  cron 写暖，冷算禁用（单次 14 万+ EC）」——属镜像写暖/服务端问题，SDK 侧无改法。
  待镜像写暖后执行 `python tools/generate_api_pack_samples.py --reshoot sw.valuation`。
- **2026-12-08 17:20 追查更新**：旧镜像键 `m_wm_ic_mirror:v1:l*` 的写方
  （`industry_valcompare_list.xs`）已被两阶段物化重构（script `d10908ea`）删除，
  新写方 `industry_valcompare_memo.xs` 写 `m_ivc_snap3_l1/l2/l3`（31/134/346 行，
  96h TTL）。`sw.valuation` 已改读新键（script `b1799b4e`），否则旧镜像 96h 过期后
  整面拒服务；样本重拍须待该修复部署生效。
- **2026-12-08 17:25 部署停摆根因**：script CI 的 `refresh-capability-catalogs`
  先在 pristine checkout 跑 `catalog_freshness_check.py`；`history.xs` 的新
  xs:catalog 注解未入 committed `func-catalog.json` → 16:12 起所有 pipeline 在
  validate 阶段红，线上停在 `d10908ea`。已补条目（script `323baa2b`）恢复预检；
  CI 仍会用同款二进制全量重生成 catalogs 随发布下发。

## 目录树重组批（2026-12-08：批内已交付 + 三项遗留登记）

**已交付（随下个版本发）**：文档目录树「13 章 × 章内业务类目」——CHAPTERS/FRIENDLY_GROUPS/
CHAPTER_GROUPS 三表同址 `wmshare/api/__init__.py`（单一事实源）；API.md「章 → 类目 → 接口」
三级分节（命名空间注记聚合章首）；api_pack 条目级可选键 `group`（chapter/ns/category/schema_version
零变化，兼容红线）；条目新增 使用说明(notes 91)/同族变体(4 宿主)/相关接口(同类目兜底 3 条) 三小节；
适用场景料源补 DOC_SPEC 回退（API.md 161→219 与 api_pack 对齐）；llms.txt 新增
「Interface Catalog Tree」段；结构守卫测试两条（全集覆盖 + 章内类目序/不越章）。
预算按先例提额：api_pack 1745K→1760K、llms-full 628K→700K（实测 695,117B）。

**遗留三项（登记不装死）**：
1. **跨章移动候选**（接口归属零移动的兼容承诺下不做，未来版本按 docs/COMPATIBILITY.md
   弃用流程公告后再动）：`forecast`（业绩预告/预约披露 6 接口，信息披露章 → 财务基本面·盈利预测）、
   `calendar`（交易日历 3 接口，A 股章 → 参考数据）、`stocks` 代码表拆分（list → 参考数据）。
2. **成本行渲染通路**：条目模板预留「成本」小节位，但目录合同无机器可读 EC 声明字段
   （17 处 "cost" 均为业务字段）；EC 档位必须 live 实测校准禁止拍脑袋——待
   「目录 yaml `cost:` 声明字段 + estimate_cost 实测回填」立项后启用，当前不渲染。
3. **开放平台仓联动**（跨仓独立提交）：`web/open-platform/scripts/gen-api-docs.py` 的
   `validate()` 需放行条目级可选键 `group`（现行最小合同校验遇未知键可能拒收）；
   `InterfacePanel.tsx` 可选增强类目面包屑；`pnpm gen:api-docs` → test 站验收。

## 接口字段契约清欠（2026-12-05 起，量化跟踪）

> 规范：`docs/FIELD_CONVENTIONS.md`；门禁：`tools/validate_field_spec.py`（CI 硬失败，
> 存量 `tools/field_spec_allowlist.json` 冻结只降不增）；清单：`tools/audit_field_spec.py`。

**2026-12-08 D4-A 清欠进度**：违规 **144 → 41**，接口 71 → 28；allowlist
**136 → 41 条**。R2 单位 / R3 容器 / R4 时点已全部清零，剩余 41 项全部是 R5 命名
（36 项破坏性改名留 5.0；5 项 close 措辞受 inventory 生成物约束，随 5.0 别名批
一并处理）。本批同时新增 `field_units`（字段展示单位，只读声明）机制，覆盖
`shape_ref: inventory` 接口无 cn 落点的问题。详见 `CHANGELOG` 无条目——按仓纪律
`[Unreleased]` 保持为空，本条目不改变任何运行时返回值。

首轮审计（228 个 docs_visible 接口）：**违规 137 项 / 70 接口**，按规则：

| 规则 | 数量 | 含义 | 处置 |
|---|---|---|---|
| R2 单位 | 64 | 数值字段 cn 无单位词、units 未声明（money/share/ratio 三类） | P0/P1 按域补 |
| R5 旧名 | 39 | 裸 `close`/`percent`/`pct`/`turnover`/`mv`/`position`（存量约定不一） | P1 命名迁移（**直接改 canonical，无别名期**——2026-12-05 用户定谳） |
| R3 容器 | 15 | 数组字段无行字段说明（rows/items/series/base…） | P0 清单已补 11（嵌套管线）；余 15 逐域补 |
| R4 时点 | 18 | 行情类字段接口未声明 实时/EOD/交易日/as_of | P0 补 boundary 一句 |
| R6 锚点 | 1 | 派生比值无锚点字段/公式 | 随 R5 迁移一并处理 |

分档：
- **P0（4.19.0 本批）**：highlow v2（口径/last_price/window_high-low/rows 说明）已清 0；
  **4.19.0 收口追加：highlow 行字段 canonical-only（删 close/pct/turnover/mv/position 别名，
  无 5.0.0 过渡）**；生成器嵌套行字段修复（11 接口）；门禁 + 规范 + allowlist 上线。
- **P1**：R2 单位与 R4 时点按高频域（kline/moneyflow/toplist/screener/board/valuation）先清；
  R5 命名迁移按域分批（**直接改 canonical 名，CHANGELOG Breaking 登记，无别名期**）。
- **P2**：低频参考数据域补齐。

每次清欠后跑 `python tools/audit_field_spec.py --write-allowlist` 收缩冻结清单，
并在本表更新数字（只降不增）。

### 五维勾销表（2026-12-05 起，验收标准见 FIELD_CONVENTIONS §0；对象=全部 docs_visible）

> ①命名余 = `field_spec_allowlist.json` 条数；④example 余 = `examples_allowlist.json`
> 中 example_missing/example 违规；④样本余 = legacy/漂移/陈旧样本（重拍即销）。
> ③业务矩阵与⑤数据验证在批次内逐接口过，域行打 ✔ 表示该域全量通过。

| 域 | 接口(docs_visible) | ①命名余 | ③业务矩阵 | ④example 余 | ④样本余 | ⑤数据验证 | 批次 |
|---|---|---|---|---|---|---|---|
| kline | 53 | 29 | 待批次 | 1 | 9 | 待批次 | 1 |
| equity | 29 | 15 | 待批次 | 0 | 29 | 待批次 | 3 |
| cbond | 32 | 8 | 待批次 | 3 | 17 | 待批次 | 4 |
| dividend(bonus/income) | 54 | 14 | 待批次 | 1 | 16 | 待批次 | 2 |
| intl | 18 | 10 | 待批次 | 0 | 15 | 待批次 | 5 |
| index | 7 | 10 | 待批次 | 1 | 8 | 待批次 | 6 |
| statements(rptdom) | 10 | 1 | 待批次 | 7 | 10 | 待批次 | 2 |
| etf | 9 | 0 | 待批次 | 9 | 9 | 待批次 | 6 |
| board | 9 | 6 | 待批次 | 0 | 9 | 待批次 | 6 |
| moneyflow | 10 | 5 | 待批次 | 0 | 9 | 待批次 | 6 |
| stocks | 8 | 4 | 待批次 | 0 | 9 | 待批次 | 6 |
| macro | 15 | 4 | 待批次 | 0 | 9 | 待批次 | 5 |
| futures | 5 | 5 | 待批次 | 0 | 7 | 待批次 | 6 |
| gold | 3 | 8 | 待批次 | 0 | 3 | 待批次 | 6 |
| notice | 26 | 0 | 待批次 | 0 | 10 | 待批次 | 4 |
| segments | 7 | 2 | 待批次 | 0 | 7 | 待批次 | 6 |
| fx | 4 | 4 | 待批次 | 0 | 4 | 待批次 | 6 |
| estimates | 4 | 3 | 待批次 | 0 | 4 | 待批次 | 6 |
| us_macro | 4 | 2 | 待批次 | 0 | 4 | 待批次 | 5 |
| option | 3 | 2 | 待批次 | 0 | 3 | 待批次 | 6 |
| blocktrade | 2 | 2 | 待批次 | 0 | 2 | 待批次 | 3 |
| toplist | 2 | 2 | 待批次 | 0 | 2 | 待批次 | 3 |
| forecast/pdf_doc/margin/valuation/backtest/其余 | ~30 | 0 | 待批次 | 2 | ~30 | 待批次 | 7 |

全局账（只降不增，收口归零）：field_spec allowlist **43**；examples allowlist **196**。
（2026-12-11 校正：此两数字自 12-08 D4-A 清欠后未同步——同文件上方「136 → 41」
才是实况；4.36.0 又新增 2 条 R9/R10 真缺陷冻结 → 43。examples 侧 196 = 193
`sample_legacy` + 2 `example_missing` + 1 `sample_missing`，即绝大多数是「无 shape_fp
的旧样本」，需重拍而非白名单清理。2026-12-12 口径统一：**legacy 样本量一律以
`tools/examples_allowlist.json` 现时计数为机器事实**（CHANGELOG 散文里的 223、
本表逐域合计 ≈225 均为不同清欠时点的快照，引用时写「allowlist 现值」并附日期，
不再维护第三个数。）

## `valuation.daily_basic` 增强候选

| 候选 | 预期效果 | 状态 |
|---|---|---|
| 分页 + `truncated` 标志 | 消除 >1,500 日（≈6 年）区间的静默缺席 | **已落地 2.4.0**（2026-11-19，`meta.window` + SDK 自动翻页） |
| `begin/end` ts 下推 | 现为 XS 拉全窗后过滤，EC 随扫描而非请求跨度 | **已落地 2.4.1**（2026-11-19，kernel `window`+`anchorTs` 锚点下推；13 天窗口 11,944→249 EC，实测 6 标的 × 6 跨度逐行等价）。~~原结论「依赖上游 kernel 能力」是未实测的误判~~ |
| coverage API | 可用日期/符号发现 | **已落地 2.4.0**（`cli.valuation.daily_basic_coverage`） |
| 多票批量路由 | 消灭逐票调度开销（EC 仍按票计价） | **已落地 2.4.0**（`valuation.daily_basic_multi` + SDK 门面；全市场扩容仍前置 wmshare-qlib 扩容评审） |
| `estimate_cost` 再校准 | 表累积 >3y 后全史 18,317 EC 档失真 | **已校准 2.4.0**（分页后不再单次全史；多票按票数线性） |

## 卫生窗待办

- ~~**【P0 数据正确性，2026-11-19 消费端发现】`kline.bars(sym, n=5, adj=None)`
  对 600519 返回后复权价**~~ **已修复并 live 验证（2026-11-19）**：
  `close` 末值曾是 **12473.67**（真实不复权收盘 **1442.66**），整 5 行都被污染。
  **根因不在 n=5，而在复权口径串号**——任何「同票同窗口、不同 adj」的调用都会
  双向互相污染（先调者胜）：
  `kline.rows_fingerprint` 的结果缓存键只有 `symbol + 行数 + 首末采样时间戳`，
  nr/qfq/hfq 读三个不同库但这三项完全相同 → 键必然碰撞。`n=5` 只是恰好撞上
  一条已被 hfq 填过的旧条目，所以看起来像「n=5 专属 bug」。

  修复过程（script 仓，两轮）：`893c7267` 先把 `catalog` 加进指纹，但 XS 侧
  `rows[0].catalog` **实测恒为 nil**（v2.Rec 不含该字段），等于加了空串、无效；
  `ee87a56e`（v4）改用**行内数值指纹**（首末行 open/close/volume/amount 采样）
  ——口径不同则价格差达复权因子量级，键必不同；日频 EOD 不可变，命中率不受损。

  live 复验（2026-11-19，部署后）：
  `kline.bars("600519", n=5, adj=None)` → **1442.66**（正确）；
  `n=203` 的 nr/hfq 比值 **8.4464**（≈复权因子，口径隔离生效）；
  双向顺序测试（先 nr 后 hfq / 先 hfq 后 nr）均不再串号。
  交叉回归（消费端独立复验，4 标的 × 5 窗口 × 2 口径 = 20 组）：0 不一致，
  各票复权因子清晰分离（600519 ≈8.65×、000858 ≈21.2×、601318 ≈3.30×、
  600036 ≈6.66×）；wmshare-qlib `dump-history --live` 的 hfq+raw 双取路径
  恢复（`integrity.ok=true`、`null_values=0`、EC 3,712）。

  残留提醒：`validate=False` 下 SDK 仍不拦量级异常（这是该开关的定义），
  但错价源头已消除；`_raw=True` 始终可作独立核对口径。


- ~~**kernel 读面 `limit≤0→200` 默认对其他 catalog 的影响**~~ **已排查闭环
  （2026-11-19）**：逐域实测 `limit=0` 行为——`kline.query_bars` 返 **0 行**、
  `moneyflow.query_bars` 返 200 行（kernel 默认，非域默认 20）、
  `bonus.query_list` 恰好 33 行（< 200 默认，无差异）。已在包装层统一归一：
  `kline.store_window_limit`（≤0→120，覆盖 5 个窗口入口）、
  `moneyflow.store_limit`（≤0→20，含 anchor 变体）、`bonus.store_query` 内联；
  `forecast` 三个入口原已走 `clamp_limit`；`intl/estimates/margin/equity/
  filings` 用 `{"unwrap":"list"}` 无 limit 参数，不受影响。

## 已发布面遗留（登记不装死）

- **2026-11-25 P0：估值宽表市值族前视/冻结（已修、已部署、已 repair 并全量重写）**：
  `valuation.daily_basic` 的 `total_mv/circ_mv/turnover_rate/dv_ttm` 此前用
  metric 层 `$MV_LAST/$MV_FREE_LAST/$TURNOVER_RATE_LAST/$BONUS_RATE_TTM_LAST`
  配 `AT(锚日, ITER(...))` 求值。这四个码的 memo cachetype 是 symbol 级、定义里
  带 `LAST(store.latest(...))`（`../script/sys/metric/shared/kline.xs:154,182`），
  **取的是求值时刻的 K 线 tip**——`AT` 只改求值锚、不会让 `LAST` 回到锚日。
  实测后果（600519，总股本 1,250,081,601）：11-19/11-20/11-23 三行的
  `total_mv` 分别等于 11-20/11-23/11-24 收盘 × 股本（前视一天，误差 0）；
  11-06～11-18 九个交易日四字段完全冻结（11-18 事故修复把同一 tip 写进多行）。
  修法：行日期由 K 线交易日决定，市值族从同一行的 `close` 与**当日**股本算出
  （`total_mv = close × 当日总股本`），结构上不可能错位；同批新增
  `total_share/float_share` 两列使行内自洽可验（`total_mv / total_share == close`）。
  防复发：`daily_data_guard` 新增 `valuation_daily_mv_consistency` detector
  （行内自洽 + 跨日不冻结 + **数据日不超前**，近 10 交易日抽样 300 票）。
  存量修复：`pipeline.cn.valuation_daily.manual` 传 `{"repair_mv_days": 60}`
  重写近 N 个交易日整行（2026-11-25 已执行：600519 等 10 票 × 6 交易日抽查
  `total_mv / total_share` 与当日收盘 **diff 0.0000%**，全票 0 错值）。
  repair 窗口中更早的历史行仍保持旧口径（诚实缺列 `total_share/float_share`），
  市值族在窗口外不再保证行内自洽——需要用旧口径时请以 `as_of` 与 repair 窗口为准。
  **收口实证（2026-11-25/26）**：三层缺陷修完后对全市场 5,695 票整轮 radd 重写，
  展开 `data.list` 按集合比对最近 11 个交易日 `V2 == raw`（0 missing / 0 extra），
  `V2@11-25 == raw@11-25 == 0`；生产 detector `status=ok`、phantom/orphan/frozen 全 0、
  `share_coverage=1.0`，且 `rows_checked(2664) > sampled_symbols(297)`（抽样健康判据）；
  API `as_of` 全部回落到 11-24，`total_mv/total_share` 反推价与同日收盘逐票零误差。
- **2026-11-25 验收发现的第二个缺陷：无行情支撑的「当日伪行」（已修并部署）**：
  首轮 repair 成功后仍有一半标的（实测 3,069 / 5,695 票）带
  `trade_date=2026-11-25` 的行，形态固定为「3~4 个字段、无
  `total_share/float_share`、无 `pe_ttm/pb/ps/pr`，`total_mv` **严格等于**
  前一日值」（1,408/1,408 抽样全中）——旧口径 `$*_LAST` 冻结 tip 的另一面。
  11-25 的 K 线要到 16:10 才落库，这些行没有任何行情支撑，却被 clean 洗成
  V2 文档把 `as_of` 顶到 11-25（API 面 `as_of=2026-11-25` 而当日无行）。
  根因：`_merge_raw_doc_rows` 的「旧行按 trade_date 全保留」在**整窗重算**
  模式下也是无条件保留，所以 repair 只重写 K 线覆盖的交易日、伪日永不清除。
  修法：`replace_symbol_rows(..., authoritative_window=(lo, hi))`——整窗重算
  （backfill/repair）时，`day >= lo` 的旧行必须由本轮结果背书，本轮没有即删；
  `lo` 取「N 个交易日前的日历日」（**不能取结果最小日**，否则 backfill 的
  PE-only 历史会被全删）。增量模式不传窗口（只产前沿+补行，不能拿它删别日）。
  检测：detector 增加 `phantom_symbols/phantom_count`（行的 `trade_date` 晚于
  「已有行情支撑的最晚一天」即判伪日，占比 >1% → error）。上界取 **raw 层
  全市场最大数据日**而不是「日历 + 已过 16:10」：后者假设 K 线当天 16:10 必
  落库，实测会迟（2026-11-25 17:30 仍没有 11-25 的 K 线），于是 16:10 之后
  白底写满伪行的表反而判 ok——事故正好落在这个窗口里。
  该 detector 自身还有两个缺陷一并修了（同样属于「绿了但没测到」）：
  ① 窗口下界取 `days[0]`，而 `_trade_dates_le` 是**降序**返回 → 检查范围退化成
  最新一天，采样只覆盖 300 票 × 1 行；② 单次 `find(ts>=floor).sort(ts,-1)
  .limit(300*10)` 在分组前全局截断，1,067 万条「一票一行」的集合里只够取到
  最新一天的部分票。两者叠加使 `frozen`（同票跨日 `total_mv` 连续多日同值）
  **永久假阴性**，生产征兆是 `rows_checked == sampled_symbols`。改为
  `min(days)` 作下界 + 「先 `distinct('symbol')` 定票、再按票取各自窗口」；
  冻结阈值同时由 3 提到 5（低价股在 1 分钱价位连续 3 日平收是真实行情，
  实测 000980 三连平 1.44 元、301558 两连平 5.55 元，事故形态是 9 连平）。
- **2026-11-25 验收发现的第三个缺陷：radd 的 V2 删除静默空转（已修）**：
  第二个缺陷修好 raw、`build` 与 `clean` 双双 success 之后，V2 层的 3,069
  条 11-25 文档**一条没少**，API 对 301558/688798/900953 仍报
  `as_of=2026-11-25`。根因不在估值链路，而在 `bssaa` 的
  `_delete_v2_for_radd`：它把 `v2_catalog` 写死成 `alt.bssaa`，而
  `dual_write_delete` 用 `v2_collection_for(catalog, symbol)` 选物理表——
  普通 `bssaa` 表恰好对得上（`alt.bssaa` 是分片 catalog → `alt_bssaa_cn`），
  独立 catalog 的表就打到别的集合上：`valuation_daily` 的真实物理表是
  `alt_valuation_daily`，删除却指向 `alt_bssaa_cn`，`delete_many` 匹配 0 条
  且不报错。于是 `radd`（删除后全量重写）退化成「只 upsert 本轮产出的行」，
  **范围之外（未来日）的旧文档永久留存**——`clean` 报 success 并不代表旧档
  已清。修法：`v2_catalog = resolve_catalog(dest_db, dest_collection) or
  "alt.bssaa"`；未映射的 collection 仍回退旧值。已按修好的路径先对 3,067 票
  重跑一次 radd，再对全市场 5,695 票整轮重写，使 V2 == raw；`as_of` 回落到
  11-24（900953 回落到其真实的 2024-06-11）。
  同一坑的旁证：`index_members_daily` 等独立 catalog 的表有同样风险。
  **2026-11-26 穷举审计**（248 条清洗规则的全部 dest，`resolve_catalog` 逐条反解）：
  共 6 个 distinct dest，**全部有映射、0 个落回 `alt.bssaa`**；其中 3 个是独立 catalog：
  - `cn/valuation_daily` → `alt.valuation_daily` → 物理表 `alt_valuation_daily`（1,062 万行）
  - `cn/index_members_daily` → `alt.index_members_daily` → `alt_index_members_daily`（12 行快照）
  - `common/bssaa` → **`eco.macro`** → `eco_macro`（74 万行；汇率/沪深港通资金流/大盘资金流DC 3 条规则）
  修复后这三张表的 radd 删除各打自己的物理表。新增契约单测：
  `test_bssaa_radd_delete_tiering.py` 里参数化断言三张独立表各命中自己的 catalog，
  并断言「248 条规则的全部 dest 都必须能反解出 catalog」（未映射即 fail，防止未来
  新增独立 catalog 表时又静默回退）。
  **待观察**：`eco_macro` 的 `currencyrate.PROPS` 此前若走 radd，删除一直是空转，
  可能残留过期键——下次汇率 DAG 跑完后抽查该表 `currencyrate` 行集合是否收敛。
- **`circ_mv` / `float_share` 用错了股本口径（2026-11-26 定位，构建侧已修）**：
  上游 `cn.equity_change.PROPS.<sym>` 的 props 里「流通股份」**实测恒等于「总股份」**
  （600519 16 档 / 000001 63 档 / 301558 17 档逐档相等），真实自由流通口径是
  **「无限售股份」**——同一份 props 里就有值：
  301558 2025-12-31 档 总股本 790,540,023 / 无限售 219,481,852（IPO 锁定 72%），
  2026-09-28 档 无限售 790,045,023（解禁后）；000001 也有 19,405,684,991 vs
  19,405,918,198 的真实差额。
  旧构建取「流通股份」→ `float_share` 恒等于 `total_share`、`circ_mv` 恒等于 `total_mv`
  （301558 这类次新股的 `circ_mv` **虚增 3.6 倍**，任何以它为权重的筛选/加权都偏）。
  修法（airflow `tasks/valuation_marks.py`）：`EQUITY_FREE_KEY` 改为「无限售股份」，
  缺失时回退「流通股份」（早年档位）；`circ_mv = close × 无限售股份`。
  **影响面（2026-11-26 全量聚合，取每票最新股本档）**：6,167 票有股本档，
  **3,082 票（50%）的 `无限售/总股本 < 99%`**，最极端的次新股只流通 4~8%：
  688801 4.16%（旧 `circ_mv` 虚增 **24 倍**）、688781 4.16%、001399 5.81%、
  301689 6.20%、688828 6.51%——这些票的流通市值/自由流通加权此前全错。
  **已部署 + 全市场 repair 完成（2026-11-26 实测闭环）**：airflow `29624377` 当日
  部署后，`pipeline.cn.valuation_daily.manual` 全市场 60 交易日 repair 一次跑通：
  **5,695 票 / 340,682 行 / failed=0 / 实测 5,342,688 EC（≈938 EC/票）**；build
  ≈21.5 分钟，clean 全表重投影 ≈54 分钟（run 总时长 75 分钟，瓶颈在 clean）。
  旧估「6k EC/票 / 全市场 ≈34M EC」高估约 7 倍——repair 成本是每票固定 2 次
  eval，与窗口天数弱相关。验收（raw 层 + V2 投影 + 全表对账三层）：
  688801 全 48 行 ratio 0.0416（无限售 17,900,325/430,351,728，「虚增 24 倍」消除）；
  301558 窗内 0.2782 → 09-18/09-21 档 0.2798/0.2795 → 09-28 解禁档 0.9994，阶梯正确；
  recon 全历史 missing=0 / extra=0 / circ>total=0，`circ==total` 由 10,613,862 降至
  **10,403,738**（窗内 34.07 万行中 21.78 万行实现 circ<total 真实区分）。
  **残留清偿（2026-11-26 全史 backfill 已跑完）**：mv_days=1000 整票重算全市场 =
  5,695 票 / 528.8 万行 / failed=0 / **66,183,864 EC（≈12.5 EC/行，EC 近乎按行
  计费）**，build 48 分钟 + clean 54 分钟；recon 三零保持，`circ==total`
  10,403,738 → **6,945,193**（repair→backfill 累计消除旧口径 366.9 万行）。
  残余 ≈695 万行 = pre-2022-11 尾巴（kline 单查 1,000 根硬上限，引擎分页是
  平台级新工程，登记不排期）+ 真全流通票（口径自然相等）。
  **放行前 review 抓出并修复的两个连环缺陷**（airflow `dcdaa6d8`）：
  ① 档位阶梯 50 条截断——equity_change PROPS 是月度快照节奏（000333 有 670 档），
  `store.query` 默认 50 条只够 ~4 个月，整窗重算产「壳行」；诊断指纹=壳行止日
  与各票第 50 档生效日逐日对齐；修=`DEEP_LADDER_FETCH_LIMIT=1000`（仅整窗重算
  传），26 票重跑 327,516 EC 清壳，全表扫残留仅 920067×3 行（北交所上游档位
  缺口，登记）。② K 线窗（1000 根≈4 年）> 序列窗（3y 硬上限）→ 权威窗整行
  替换把 2022-11..2023-11 带的 PE-only 旧行冲成无 PE 行（≈140 万行）；修=
  `CARRY_FIELDS`{pe_ttm,pb,ps,pr,dv_ttm}+序列地板 `carry_before` 窗外回带
  （回带源必须含被权威窗 prune 的行）。build 前抢救 710,799 行/4,376 票 PE
  快照；early-clean ≈1,319 票 band PE 不可恢复（诚实登记）。
  **回带实绩（2026-11-26 夜，回带结果数字已回填）**：CARRY 实测只救回少数
  （restore 复扫 95% 快照行仍缺值，勿当已闭环）；`valuation_pe_band_restore.py`
  （--apply 门控、只补缺失列、幂等可重跑、排在日更 build 段后防 17:05 竞态）
  补齐可补 676,359 行（raw 676,019 + 验证批 340 / V2 676,018 + 验证批 340
  + 首跑已落 1），余 34,440 行 = 行已带值或行缺失；recon 全历史三零保持、
  `circ==total` 6,945,193 逐位不变（只补列不动行集）。首跑曾因「投影取文档
  + 整文档 ReplaceOne」抹掉 V2 身份字段撞 `uk_symbol_catalog_ts` 唯一索引
  崩批（1 文档已按同 ts 镜像手工恢复）——批处理写库必须 `$set` 只碰目标
  字段，且真实退出码勿经 `| tail` 吞掉。
  **oplog 兜底评审结案（2026-11-27，终态=永久缺口）**：三证据——存储
  Mongo 为 standalone（`isMaster` 无 setName，7.0.3，oplog 物理不存在）+
  服务凭据对 local 库无权限 + 全仓无 mongodump 例程（ops 文档均为操作级
  一次性备份）；且 band PE 文档本体为 ≈3 年前插入，任何日志类兜底都够
  不到。≈1,319 early-clean 票 + 34,440 行残留维持诚实缺档，不再排期。
  SDK 侧口径说明与 4.3.0 CHANGELOG `Changed` 已随 `b24f007` 先行落地，数据面本次对齐。
- **`float_share` 与 `total_share` 相等（上游口径）**（历史记录，保留备查）：股本变动快照披露的
  「流通股份」实测恒等于「总股份」；真实可流通口径是「无限售股份」，**该字段上游有值**
  ——见上一条。
- **数据质量审计 2026-11-24 六项结论**（来源 `.internal/data_quality_report.json`，
  处置已在版本线重置前随 3.7.1 落地，随 4.0.0 基线继承）：
  - `valuation.daily_basic` / `daily_basic_multi` date 非升序：**已修**（门面按
    `(date, field)` / `(symbol, date, field)` 排序；服务端原生为日期降序）。
  - `index.members_history` 空窗口 `ok=False`：**非缺陷**——契约写明 `count==0`
    表示「尚无快照」；物化表快照自 2026-11-20 起，更早窗口空是诚实的（live：
    11-01..11-20 返 300 行、6 月窗口 0 行）。
  - `notice.read_text` `no_pdf_url`：**非缺陷**，无 PDF 链接的受控结果（note 引导传 url）。
  - `pdf_doc.read_text/read_markdown` 空参 `ok=False`：**审计误用**（无参数调用）；
    门面已补 `UsageError(code="params")` 前置校验，不再打上游。
  - `pdf_doc.find_by_url` 全失败：**审计用错字段**；实测传 `search` 行的
    `source_url`（形如 `pdf_doc://filing/600519/2018-12-31`）可命中。
  - `pdf_doc.search` `text_chars` 超声明：**已修**——上限 1e7→5e7（巨型年报实测
    1,450 万字符）。
  - `etf.nav` `net_asset` 差 6 个量级：**已闭环（2026-12-03）**——根因不是上游
    异常，而是 SDK `units.apply_facade_units` 的 `walk()` 对期间 MAP
    （`net_asset={"date":…, "net_asset":…}`）二次换算：948.72 亿 ×1e8 → 9.49e10，
    递归命中内层同名键再 ×1e8 → 9.49e18。修复后返回真实元值；`data.note` 的
    1e14 置空分支保留作上游真异常兜底。
- **汇率/储备未纳入新鲜度看板**：`../airflow/data_monitor/stats_config.py` 的
  `STATS_CHECKS` 无 `currencyrate` 与 `currency.reserve.*` 条目（上游 Go 采集链已
  paused）。故 `docs/DATA_CALENDAR.md` 不含这两项——**不伪造新鲜度条目**，
  待上游恢复生产后补登记。
- **美宏观无新鲜度阈值**：`fred.*` 同样不在 `STATS_CHECKS`；序列更新频率随
  各序列原生频率（D/W/M/Q）而异，单一阈值无意义。点序列取回后以末点日期自判。
- **受控上限统一映射 HTTP 500 INTERNAL_ERROR，可诱发客户端重试（2026-11-30 登记；
  同日复核勘误）**：`holdertrade.by_symbol` 超限（limit>200，4.7.1 有意设的受控拒绝）
  与 `moneyflow.query_bars` 超限（limit>500，3.4.0 前身批）走**同一条**
  `INT(文案)` 抛错通道（script `store.xs`/`query.xs` 同款），网关统一映射
  **500 INTERNAL_ERROR**（文案完整可读、EC=0）——生产日志实锤两者状态完全一致
  （moneyflow 3 笔 / holdertrade 6 笔皆 500）。~~此前登记的「moneyflow 先例 501、
  两种 HTTP 形态」系记录错误，勘误~~。真实影响：500 语义易诱发客户端重试——
  2026-11-28 生产实锤同一平台 agent 15 秒 6 连重试（每次 EC=0，无计费损害）；
  持牌 SDK 调用方不受影响（client.py 通用预检 limit>max_limit 先行 LimitError，
  moneyflow 帽 500 特意与预检对齐；**holdertrade 帽 200 的 200~500 漏检小缺口
  已闭环 —— 2026-12-03 核实 `client.py:1137-1143` 的 `_FACADE_LIMIT_CAPS`
  早已含 `{"holdertrade.by_symbol": 200}`，`test_api_design.py:255-275`
  覆盖 201/500 拦截与 200 放行；原「未排期」登记已过期，docstring 与
  LIMITS.md 的帽说明本次一并补齐**）。其余缓解候选（非紧迫，未排期）：
  ② winmale 网关按「INT: 」前缀把受控拒绝归类 4xx usage（启发式，网关发版）；
  ③ 引擎新增 FAIL(code,msg) 业务错误原语（正确解，但为个位数/日的重试损耗
  动共享引擎不成比例，需独立拍板）。**holdertrade 观察窗复核通过（2026-12-12，
  生产 call_logs 实测）：11-28 以来 holdertrade 调用 197 笔，受控拒绝（limit>200
  →500）仅 6 笔且全部集中在 11-28 当天事故窗口（同一调用方同参数连击），
  此后 14 天零复发、EC 全程 0、拒绝文案可读且给了替代路径（by_date/分段）——
  观察窗通过，本项销账**；②③缓解候选维持「非紧迫、未排期」登记。

## 上游指标目录缺席（登记待办，SDK 侧不伪造）

- ~~`$BOND_YIELD_GOV_10Y`~~ **已闭环（2026-12-03 核实）**：上游
  `script/xs-lang-extension/catalogs/metric-memo-catalog.json:749` 已于
  2026-11-30 收录（`metric_count: 2996`），wmshare 侧
  `src/wmshare/_catalog/generated/metrics.json:749` 与
  `metric_taxonomy.json:1582-1590`（scope=macro / unit=ratio / active）均已含。
  原「上游未收录，SDK 不伪造」的登记已过期。

## 覆盖面补齐队列（2026-11-23 对标盘点，逐项全链路）

> 与主流 token 制数据 SDK 的全量对标（内部矩阵，不入库）后产出的缺口队列。
> 每项 = 一个独立覆盖单元，走完整链路（airflow 采集 → script 读面 → 暴露门禁），
> 一个数据一个数据补，不并批。

| # | 数据项 | 定性 | 链路 | 状态 |
|---|---|---|---|---|
| 1 | 期货日线/周月线历史序列 | 补暴露面 | wmshare 目录 | **已上线**（`cli.futures.bars` 门面 2.9.0 + `futures.query_bars` store 直读进目录，2026-11-23——全历史长窗/结算·持仓字段/同日复跑缓存，分工见 API.md 期货节） |
| 2 | 官方储备（外汇储备/黄金储备/SDR） | **已上线 3.0+**：`cli.macro.reserves/reserves_history/reserves_asof`（月频外汇+黄金，值=美元数值）；**遗留**：SDR 上游无生产者（`available=False` 如实标注）、黄金仅市值口径无吨数/盎司、国别维度待走 FRED 目录核（丢队列④） | script → wmshare | 已上线（部分） |
| 3 | 外汇（人民币中间价/日线/基础信息） | **已上线 3.0+**：`cli.fx.rate/history/bars/list`（采集零新增，数据日更在库）；口径=每 1 单位外币折人民币（上游每 100 外币已 /100 归一），中间价与中行牌价分列 | script → wmshare | 已上线 |
| 4 | FRED 美宏观序列暴露 | **已上线（3.2）**：`cli.us_macro.topics/search/series_meta/points`（精选 88 条 × 11 主题）；单位随序列而变（读 `series_meta().units`）、空值不补 0、需授权序列 `has_data=False` 永不抓取。**遗留**：web 页面读面 `fred.points`/`fred.series` 是「新→旧 + 期间码 year」契约，已标 internal 不进 SDK | wmshare（域 yaml + fred 读面） | 已上线 |
| 5 | 股东人数历史序列（现仅最新值） | **已上线 3.2**：`cli.equity.query_holdernum_history(symbol, limit)` 读 raw 层单票多期档（600519 实测 108 期、2001-12-31 起），日期升序、比例=小数、与 `query_holdernum` 同口径；单票上限 300 期 | script 历史读面 → wmshare 条目 | 已上线 |
| 6 | 每日涨跌停价格 | **已上线 3.2（当日快照）+ 已实现历史序列（3.4.0 已发版）**：快照 `cli.stocks.limit_price/limit_prices` 规则价=前收盘×(1±带宽) 四舍五入到分，带宽按代码号段（30x/68x=20%、北交所=30%、其余=10%）；历史 `cli.stocks.limit_price_history` 逐日给 basis/limit_up/limit_down/band/rule，basis 用 hfq/nr 因子还原交易所除权参考价（实测 600519 2024-06-19 得 1490.62），主板 ST 5%（至 2026-05-05）/10%（2026-05-06 起；2026 年样本实测切换日）、创业板 2020-08-24 前 10% 后 20%、科创板 20%、北交所 30%，IPO 前 N 日 rule=ipo。**遗留**：当日快照按板块带宽（主板 ST 10%，与 2026-05-06 起制度一致）且除权日仍用原始前收（全市场索引无 hfq 因子）；历史退市整理期无逐日源 | script 派生 → wmshare 暴露 | 已上线（快照+历史） |
| 7 | 概念板块（分类/成份/每日行情） | **已上线 3.2 + 3.3 + 3.5**：①资金流 `cli.board.moneyflow/moneyflow_last`（ths 概念/行业 + dc 概念·行业）；②概念标签 `cli.board.concepts_of`（单票 tags，≈90 EC）与 `concept_members`（名称包含匹配，代码升序；冷 ≈8.1 万 EC、当日 memo ≈200）；③目录 `cli.board.concept_list`（3.5：周更物化档 memo 点查 ≈110 EC，周六 09:00 片 / 09:15 merge，最多滞后一周；members 物化序、门面本地升序）。~~暂缓~~已闭环：物化一次实测 ≈318 万 EC（81,875 对；XS 逐元素 ~5-10 EC/op 是地板，投影 ≈15 万 只占零头），日更 ≈8.8 亿/年不可持续 → **周更 cron**（周六 09:00 片 / 09:15 merge，TTL 720h，年 ≈1.2 亿）——「cron 预算另议」落点，2026-11-24 实测后按推荐默认执行 | 小步暴露 → script cron 物化（airflow 零改动） → wmshare 域 | 已上线（资金流+标签/成份+目录） |
| 8 | 大宗交易 | **已上线 3.3**：`cli.blocktrade.by_date/by_symbol`（额=元/量=股/价=元；单日榜成交额降序、单票 date 升序）；2010 至今全量回补 4,100/4,100 交易日、67.9 万行；B 股 price 为外币、amount 为人民币（口径差已在接口 notes 注明，不做汇率换算） | airflow → script → wmshare | 已上线 |
| 9 | ST/停复牌变动历史（现仅时点旗标） | **已上线 3.3**：`cli.stocks.suspend_history/name_history/lifecycle`（停复牌按交易日、简称变更按生效日；ST 段由简称含 ST 判定；时间轴 rename/st_enter/st_exit/suspend/resume 日期升序）；采集 1999 起停复牌 644k 行 + 2000 起简称变更 13k 行，单票读面走清洗档点查（≈200-800 EC）；**遗留**：历史涨跌停价（⑥）已由 3.4 历史序列闭环（namechange ST 段 + hfq/nr 因子），无需再续接 | airflow → script → wmshare | 已上线 |
| 10 | 金交所现货（Au/Ag/Pt 日线） | **已上线 4.2.0**：`cli.gold.symbols/bars/query_bars`（价=元/克、量=千克、额=元；口径实测 `volume×1000×close ≈ amount`）。数据本就在库日更（airflow `market.cn.gold_spot_daily` 17:30 → `mkt.futures_kline` exchange=SGE），此前读不到的原因是 `futures.norm_symbol` 会 UPPER 品种段，而 V2 键大小写敏感（`cn.Au99.99.SGE`）→ 恒返 0 行。独立成域而非改 futures 归一器（后者会波及全部期货键）。**遗留**：`percent` 由 `change1` 派生（上游 pre_settle/pre_close 恒 0、percent 为 nil）；远期/租赁报价合约（`*.FWD`）无 OHLC 不入库 | script → wmshare（采集零新增） | 已上线 |
| 11 | 每日股本（total_share/float_share） | **已上线 4.1.0**：并入 `valuation.daily_basic` 字段（与市值族同源，`total_mv = close × total_share` 行内恒等）。**遗留**：上游披露的「流通股份」恒等于「总股份」，真实可流通口径是「无限售股份」——无逐日源，故 `circ_mv == total_mv` | wmshare（airflow 物化） | 已上线（口径受限） |
| 12 | 复权因子（累计 hfq/nr） | **已上线 4.2.0**：`cli.kline.adj_factor`（组合面，两次取数内积；实测 600519 近三日 8.6469 恒定）。**口径**：累计因子（ipo 起算、长期递增）；归一因子 `factor / factor.iloc[-1]`。**遗留**：美股 hfq 无国内因子源，factor 恒 1 | wmshare（组合面，零目录改动） | 已上线 |
| 13 | 指数周/月 K 线 | **已上线 4.2.0**：`cli.index.bars(key, freq="W"/"M")`（SDK 聚合；上游不派生指数周月 K）。date=周期内最后交易日，percent 由周期末收盘重算，含未走完的当前周期 | wmshare（组合面，零目录改动） | 已上线 |
| 14 | 股东增减持（5% 以上股东/特定股东/高管明细） | **已上线 4.7.0**：`cli.holdertrade.by_date/by_symbol`（按公告日全市场变动股数降序 / 单票 date 升序；量=股、率=小数、价=元）。采集=上游 token 制 SDK 增减持接口直采（raw 库 `cn_holder_trade` 一公告日一档，@daily，initial 20100101）；**全史已回补 2010-01~2026-11：4,954 公告日 / 479,961 行（去重后）**，逐票抽样与上游逐行相等。高管口径另有 `equity.query_exec_change`（高管持股变动表，两源互补）。**口径边界**：上游不返回交易发生日列（2026-11-28 实测），行只有公告日；holder_type G=高管/C=大股东（≥5%，含机构）/P=机构投资者，以源披露为准；源端会重复返回同一公告行，落库已 `drop_duplicates`；estimate_cost 已 live 实测校准（防坑 9；3,000 行/次上游帽的补采教训见 airflow `docs/governance.md`） | airflow（采集+BSSAA）→ script（sys/holdertrade）→ wmshare（market.holdertrade 域） | 已上线 |

## 本轮对标复验结论（2026-11-25）

- **已闭环、无需再做**：期货仓单/结算/持仓（3.7.0）、可转债 P1 四项（评级/票息/
  十大持有人/转股结果均在 `cbond.terms`/`holders`/`latest_share`）、LPR
  （`$LPR_1Y/$LPR_5Y` 在指标目录）。
- **无上源、登记不做**：SHIBOR（script/airflow 全仓无落库；**2026-12-04 生产库
  终核实闭环**：宏观第三方采集 raw 集合全库仅 78 文档、最后成功时间戳=2024-09-15，
  `macro_china_shibor_all`/`repo_rate_hist` **0 文档**、
  `repo_rate_query` 仅 1 条 2024-09-15 枯档；调度侧对应宏观采集 DAG 注册为
  **manual-only 无 schedule**——12-03 勘误发现的第三方采集任务定义不构成
  数据源，「定义存在≠数据在」。~~维持不做~~ → **v3 计划 B2 立项重建（2026-12-05
  拍板）**：不动已死第三方族，走第三方聚合库活源接口（`macro_china_shibor_all`）新采集
  DAG+清洗+macro 域暴露（小数利率）；一并核实回购定盘利率源活性）、沪深港通十大成交股
  （上游无落库 + 交易所披露口径已收紧）、基金公司/基金经理主档（无源）、
  龙虎榜营业部席位明细（`sys/toplist/query.xs` 明示本端无落库；**2026-12-04 探针
  更正**：源侧有数据——权限可用、2026-12-03 单日 850 行含 exalter/side/buy_rate，
  「不做」是采集成本决策而非无源，见文末 N+3 探针结论）、
  十大流通股东（~~只有总口径~~ **2026-11-29 起有源**：freeholder 改接线落地，
  源切上游流通股东报告全史回补——读面 `equity.query_holder10` 语义翻转为流通占比，
  详见下文对标复核批结论）、
  增发/IPO/退市史（`disc.events` 只覆盖业绩披露，
  `stocks.lifecycle` 明示无上市/退市日期源）、高管简历（`query_executives` 无该字段）。
- **研报探针结论（2026-11-26 no-go → 2026-11-27 清洗链已盘活，更新）**：raw 层
  **有数据**、清洗档曾**全空**，根因是**清洗从未被执行**（规则在但无任何自动
  路径会跑；采集 DAG 亦从未排程、纯手动）。2026-11-27 修复+实跑：
  - 实 dump 校准推翻两条旧判断：行业报告真实行键就是 `INDUSTRY_CODE`（82 个
    行业码，「无对应清洗规则」系注释样例拿错集合的误判）；策略/行业顶层
    `stock_code='global'` 占位使 `FROM_RECORD/stock_code` 可用
  - 真缺陷=宏观规则两处拼写（source `cn_marco`→`cn_macro`、name_prefix 同样
    拼错），已修；个股/行业/策略三条规则实跑产出：
    `cn.research_report.LIST.*` **终局 126,692 行/4,874 票**（2026-11-27 下午
    cnall 全量重拉后终验；早盘 2,601 票/17,381 行 → ×7.3）、行业 **8,619 行/82
    符号**、策略 **230 行/1 global 符号**；guard 零产出巡检 `status=ok`
  - **采集链四层断裂当天全修**（上游采集库升级打断采集、raw 停在
    2024 的真根因链）：①签名只剩 `(symbol)`→`ak_params={}`+operator 注入；
    ②无研报关股票（次新 301xxx）KeyError('infoCode')→compat 垫片归一 0 行
    空表；③新版中文列 schema≠2024 存量英文键→transform 七键改名（bssaa
    规则 quota/dt 硬依赖，不归一则 radd 会冲掉历史清洗档）；④transform 真
    契约=(symbol, df, totol_pages)→整信封（镜像 default_transform_func）。
    终局重拉 4,713 成功/17 网络失败（0.36%），全绿无熔断；早盘 71,433 行
    中文键一次性 munge 收敛、复扫零残留
  - **行业/策略/宏观重新采集已恢复（2026-12-03 直连腿上线）**：上游采集库
    report_type 入口消亡的替代落地=直连数据源站点接口（行业 `list?qType=1`、
    策略/宏观 `jg?qType=2|3`，从站点前端 JS 反查实锤——list?qType=3 恒 0 行），
    行形态复刻旧大写键供下游摄取清洗规则直接消费（airflow `131a1900`）；
    首跑近窗 行业381/策略117/宏观115 行（宏观为该集合首批数据）；
    周度调度 DAG `reference.cn.research_report_direct` 已上线（`7e8e92c8`，
    周日 08:10）防再度停更；断档回补完成（行业 44,154 / 策略 10,405 /
    宏观 10,564 行，2024-09→2026-12 共 26 个月）
  - **全链路闭环（2026-12-04 接口核实批）**：raw→清洗档已打通——清洗规则
    早已修好但无任何调度会跑（2026-11-27 系手动实跑），12-04 手动触发三条
    规则清洗落库（行业 29,559 / 策略 969 / 宏观 741 行）；raw 三集合已入
    STATS_CHECKS 周更监控 + data_guard 清洗零产出巡检（行业/宏观补齐，
    宏观在清洗跑到前如实红）；清洗调度本身仍无 DAG 承载（登记后置——
    周更采集 + 手动清洗可维持，日更清洗调度需单独确认）
  - **cbond.holders 全债返空已修（2026-12-04 接口核实批发现）**：采集器
    `tasks/cbond/holders.py`（公告 PDF→持有人名单）早已有但从未调度，
    raw 仅 4 条人工 doc——已接月度调度 `market.cn.cbond_holders_refresh`
    （airflow `4b7d9eef`，3 日 03:20 全窗 ~3h）+ STATS_CHECKS 登记，
    首轮全窗回补进行中；`latest_share`/其余 cbond 档案面不受影响
  - **仍未建（另立项，维持登记）**：研报 PDF 正文抓取/解析层（raw 只存
    `REPORT_URL` 链接；`pdf_doc` 是公告域与研报无关）、SDK 研报域暴露
    （公开面走 INTERFACE_SPEC 独立流程）、script `研究报告.个股研报.xs` 空壳
    实现、采集/清洗日更调度（生产行为变更，盘活验证后单独确认）

## 口径核验批结论（2026-11-26：5 项待核定论 + 2 项生产探针）

> 只读核验（live 探针 + 生产库只读查询）；探针脚本与逐字段对照在 `.internal/`
> （不入库）。live 探针消耗 ≈215 万 EC：statements 2.4k-6.1k/次、HK kline 窗口
> 读 ≈36k/次、转债 `event_rows_of` 一次 703,582 EC（LIST 档全表载入）——重读面
> 接口勿在循环里逐票调用。

- **港美股财报三表 ✅ 实证通过**：`statements.income/balance/cashflow/indicators`
  三市场路由（6 位→cn / 5 位→hk / 其余→us）live 全通且非空（00700 四表 994~
  6,402 行、美股同），科目=披露原文、披露原币。此前「是否支持港美股待核」定论：
  支持，且对面为独立付费档、本端免费档含。
- **龙虎榜 P1 缺陷（已修复 2026-11-26，script `f4c3a52e7`）**：raw `cn_top_list`
  （3,118 天）近 25 个交易日 **19 天 `float_values`/`turnover_rate` NaN 污染** →
  eval 返回打穿网关（HTTP 200「不合法 JSON」）；`by_date` 仅 6 个健康日
  （10-22/28/29、11-05/17/18）可用，`by_symbol` 拉单票全历史几乎必撞污染日 =
  **门面生产态大面积不可用**。**读链 NaN 归一已修+部署+验收**（污染日
  `by_date` 恢复可用）；采集侧写链归一根治登记不排期。字段面定论：聚合口径
  （`seat_*`/`net_*`/`reason`/`amount_ratio`）已覆盖可覆盖部分，逐席位/营业部
  明细上游无落库=维持不做；11-21/11-14 空=周六非交易日（行为正确）。
- **ETF 基准 ✅**：`etf.profile.benchmark` 6/6 类型实测有值（宽基/行业/债券/
  QDII/创业板/科创，均「指数×100%」）。缺口登记：①基准指数**主档**（对面为
  独立 8000 分接口：基日/基点/发布机构/调整周期）=低优；②`p_value` 单位不一
  （511010=100 其余=1）**已归一（2026-11-26 小修批）**——skillhub `_etf_profile`
  读链统一小数口径（>1 视为百分数 /100，0-1 与 nil 透传；本地 kernel 4 断言 +
  `xs/tests/domain/skillhub_etf.xs` 用例落库）。代码级跟踪指数字段本端上游亦无=非缺口。
- **intl.fmt_maps row_kind ✅（2026-11-26 小修批）**：五源共用规范化补行种判别——
  `row_kind` ∈ `ccass/holder/rating/short/forecast`（各源签名键互斥按判别力排序，
  不命中=""；上游加源显式补分支不猜）；fmt_maps memo 缓存键 v2→v3；wmshare
  `market.intl.yaml` shape 同步。本地 kernel 六例断言全过（含空行=""）。
- **转债 ✅/登记**：发行要素核心 `cbond.board` 行已覆盖（规模/票息+分年票息表/
  期限/起息到期/上市日/转股期/赎回价/转股价）；「发行过程面」（中签率/老股东
  配售/网下发行/包销）上游无源=不做。转股价变动：**近 111 天窗口完整可还原**
  （event 行带 `convert_price_old/new/eff`+公告日+PDF；693 行中 61 条下修；
  history 台阶可见：三角转债 22.69→17.67），全历史无源（上游=90 文档滚动窗）
  →「转股价全历史变更序列」登记缺口。
- **复权口径声明修正（yaml notes + adj_factor docstring 已改，gen 全绿）**：
  live 实测推翻「美股 hfq 恒 1」旧声明——美股 after=历史快照（AAPL 因子
  ≈232.6、快照尾端 2026-03-13 不日更、快照窗口外 hfq 缺行→`adj_factor` 返空）；
  **港股 hfq 因子真实**（00700 累计 5.9453，ipo 起算）；港股 qfq 在无除权窗内
  =不复权（符合前复权语义），**跨除权窗已验 PASS（2026-11-26 实测 ≈7.2 万 EC）**：
  00700.HK 2026-01-01..11-25 全窗 221 根，qfq/nr 比值仅 {0.988483, 1.0} 两值，
  跳变边界=**2026-05-15 除权日**（05-14 nr 460.20 → qfq 454.90，扣减 ≈年度股息
  5.30），除权后 133 根恒 1.0（锚点=最新价）——qfq 跨除权真实调整、语义正确。
  与对面口径差：对面=前复权因子
  （close×factor=前复权价），本端=后复权累计（归一因子自行除以末值）。
- **期权：P0 探针通过（2026-11-28）→ 4.8 立项实施（2026-11-29）**：合约主档/日行情两接口当前
  token 直接可用（无积分墙，0.3~0.6s/次）；单次行数帽 15,000、**opt_basic 主档另有
  12,000 行帽**（offset 翻页取全，SSE 全集 12,948；无参调用混入商品期权且同样触帽
  → 采集侧分所三任务规避）；exchange 多值参数不支持 → 日行情分所三任务（日行数
  650/620/742 免翻页）；分钟接口不存在（方案里本就是非目标）；主档字段完整（标的/行权价/合约单位/到期/
  上市摘牌/欧式·认购认沽），合约码 8 位数字+交易所后缀与股票/期货码空间天然隔离；
  调整事件字段无 → 读面不做调整推断，以交易所公告为准。历史起点 SSE 2015-02-09、
  SZSE/CFFEX 2019-12-23。**P1-P3 实施中（4.8）**：主档快照/日行情/T 型截面三读面
  （`cli.option.contracts/bars/chain`），商品期权与 IV/希腊字母登记不做。**estimate_cost 三面模型已 live 实测校准（4.8.1，2026-11-30）**：bars 冷 ≈210 EC/行+≈1K 底/热 ≈236；contracts 冷态首查=标的 u 档冷读 ≈700 EC/行 × 合约全集普遍触 1M 帽、复跑 ≈200；chain 冷态 37~76 万（CONOF 合并 ≈250 EC/行 × 合约全集）/热 ≈254——配套服务端治理见 script 37a7bc64（u 档双读合一+chain 合并 CONOF 化）与 c265a780（SORTBY 降序致 T 型反向修复）
- **分钟线累积（seal v3 上线后首周盘点，2026-11-30 复核 + 当日闭环）**：
  - ~~**读面仍未上线**：`cli.kline.min_bars` 仍为 P3（catalog 仅日/周/月 K），
    数据在库无公开接口~~ → **已上线 4.9.0/4.9.1（2026-11-30）**：
    `cli.kline.min_bars(symbol, day=None)`（script `43fcba91`+`7d3a8e74` /
    wmshare `60fd5e1`+`8da60a2`），EC 三铁律（bars 原样直出、memo 永久缓存、
    单票单日受控面）。详见下方 EC 条。
  - **累积实况**：分钟线原始档（cn 集合）已有 **2026-11-27（周五）一天全量**
    （5,695 票 ×48 桶/票一档）。~~本段初稿误判「11-28 缺失且不可回补」~~——勘误：
    11-28/29 为周末非交易日，本无分时数据；ledger 两条 `sealed=0` 是发版冒烟
    （周六 10:45 手动）与非交易日误跑（周日 12:26 补 seal 实测）的诚实记录，
    **无任何丢档**。memo 机制完好：键 TTL≈14 天、pack 自带 `trading_day` 戳、
    `-day` 补 seal 与包内日期匹配即收（周末不翻转 pack，周一开盘起覆盖为当日）。
  - **遗留两债 → 均已处理（2026-11-30）**：
    ① ~~**seal cron 无失败兜底**——单次触发 warm 未齐即 sealed=0 无重试/告警~~
    → **已补监控**：airflow `348c432b` 在 `monitor.all.data_guard`（04:00）
    新增 `detect_min1_seal_freshness`，按交易日历判期望日、台账 `sealed==0`
    即 ERROR 并给 `cmd/min1seal -day D` 补档指引（不改 seal 本身的自判惯例）。
    ② ~~**对账 close 容差对低价股过硬**——首跑 200 票 fail=16 全是 1~2 元低价股
    1 分钱差（1.84 vs 1.83 ≈0.5~1%，超 0.5% 容差）误报 fail~~ → **已修**：
    airflow `81fc5286` 容差改 `max(0.5%, 1 tick=0.01 元)` + 价差 round 4 位消
    浮点尾差；11-27 同批 16 票现场回放全绿（close_bad=0，factor 恒 1.0）。
- **历史分钟线：平台无档实锤**——datastore K 线族（日/周/月 × nr/qfq/hfq 分表）
  period 仅 `sampling_type=5` 日档、`*min*` 集合零命中；分钟只存 script 仓
  Redis memo（TTL 14 天、仅当日、30s 有损滚桶；设计文档明确「历史多日分时
  落库」为 non-goal；仅 HK 有收盘补桶 seal job，CN 无）；无任何积累 DAG。
  体量：CN ≈5,400 票 × 240 分钟 ≈130 万行/日（年 ≈3.2 亿行/市场）；
  ~~**读面=日线 240 倍**（65-80 EC/行 → 单票单日 ≈1.6-2 万 EC，批量/全市场
  回放完全不可读，只可单票短窗）~~——**该 EC 估算已被实测推翻（2026-11-30）**：
  seal 档读面走 `store.find` **按次**计费，单票单日实测 123 EC（见上「分钟线
  累积」节 EC 条），全市场单日遍历 ≈70 万 EC 而非 1 亿+。路线：A=从今日起每日
  seal 落库（**已落地并上线读面**）；B=外购（不采）。

长线另立项（不入常规批次）：**期权** 与 **历史分钟线**——两者都是平台级工程，
本轮只立要点、不做实现；上游探针已于 2026-11-26 完成（结论见上节），排期另议。

- **期权（合约 / 行情 / 希腊字母）** 要点：
  - **P0 已过（2026-11-28）**：两接口可用/帽 15,000 需分页/日 2.7 万行/金融期权
    1,690 行·年 ≈42 万（BSSAA 通用表装得下）/分钟接口不存在（非目标）/码形态=
    8 位数字+交易所后缀（与股票·期货天然隔离）/主档字段完整。「积分不够→挂起」
    分支解除。
  - 上游（2026-11-26 探针）：10 库 opt 零命中、期货交易所枚举无期权市场、上游文档
    opt_* 标未接线——采集走 token 制 SDK 直采（大宗交易先例通道），不等上游接线。
    立项=全链路新采集：合约主档（含到期/行权价/合约单位，定 symbol 编码规则）+
    日行情新 raw 源 → 新 catalog。
  - 数据量（粗估）：A 股 ETF 期权在挂合约约 1~3 千张/日，10 年 → 数百万至千万行级；
    商品期权另计。加合约主档（含到期/行权价/合约单位）。
  - EC：按行计费（60~75 EC/行），全历史单次拉取不可行 → 必须服务端物化 + 门面分页；
    隐含波动率/希腊字母若上游不给，自算需标的收盘 + 无风险利率 + 分红，属派生层工作。
  - 读面契约（草案）：`cli.option.contracts(underlying)`（在挂合约）、
    `bars(contract, n/begin/end)`、`chain(underlying, date)`（T 型报价 + IV）。
  - 阻塞点：无合约主档即无法定 symbol 编码规则，先探针。
- **历史分钟线** 要点（2026-11-28 P1 已落地，本条转为跟踪态）：
  - 上游：平台无历史分钟档（2026-11-26 探针实锤）；分时数据**每天在产生但从不
    落库**（memo TTL 14 天仅当日；HK 有补桶 seal、CN 无）。
  - **seal 路线定案 v3（2026-11-28，三次收敛后）**：XS store 写全通道 denied
    （adhoc 探针实证）→ b 安全组撤回（无鉴权 Redis 扩面+耦合内部信封）→
    上游分钟接口降兜底（读取权限已有但偏好不用）→ **定案：winmale 仓 Go maintenance
    handler**（`internal/sealmin1`，进程本就配置 memo Redis+存储 Mongo，
    `@maintenance:min1_seal_cn` 直调，`openapi_ec_weekly_topup` 先例）——零
    外购源、零安全组、零全局翻转。**分时语义=分钟收盘+量额累计（2026-12-08 起 seal 档随 min1 采样 OHLC 落库；更早无 OHLC）**，
    读面差分沿用 9d4ec52 口径。
  - 存储（用户拍板：存储已切 V2，不建 V1 正表）：分钟线原始档忠实
    日志（一键一日，可全量重建 V2）+ V2 `mkt.kline_min`/`mkt_kline_min` 读面
    （storage/v2 双写旁路；catalog 三件套已登记，check_v2_mapping 17↔17 PASS；
    不并入股票 kline 族——一行一文档 3.4 亿/年不可行的既有结论维持，票×日
    内嵌 ≤242 桶）。
  - 保留策略（2026-12-02 改拍板，替代 2026-11-28 的「滚动最近 1 年」）：内部滚动
    保留最近 **20 自然日**（≈14 交易日；对外不宣称固定天数，统一写「滚动保留近期
    交易日」；script 守卫 `MIN_WINDOW_DAYS=20` 与 airflow `RETENTION_DAYS=20` 同值；
    历史读缓存 `m_kline_min:v1:*` TTL 设为 15 天）、无归档；稳态 ≈15.1 GB 逻辑 /
    ≈5.3–6.8 GB 单节点磁盘（三市场+ETF 共 15,983 标的 Raw+V2 双写）。改窗动机=
    控制空间并只提供近期留存数据，避免冷数据请求；1 年口径从未真正到达（数据
    2026-11-28 起累积）。HK/US 三市场 seal 同批上线（winmale ced4d1e8 / script
    2f209d1f→ee5c0574 / airflow 59e033b7→b65ff447）
  - 状态（2026-11-28 当天发版闭环）：storage v1.0.166 / winmale 51966cd（test+prod
    已发）/ script 种子已入 cron（单 job 导入 `upserted=1 preserved_custom=407`）/
    airflow StatsCheck 已部署冒烟 PASS。管道已实弹验证：手动 trigger 全链 5.2s，
    首跑抓出 cnall symbols 文档数组 decode bug 当日修复；非交易日台账诚实记
    `sealed=0 missing=5695 bad=0`（5695 票 MGET 全部解信封成功）。**待周一首
    个交易日 15:40 自动实弹 + 10 交易日验收**（docs≈票数、V2 行数、幂等重跑）；
    读面 ~~后置 P3~~ **已随 4.9.0 上线（2026-11-30）**：`cli.kline.min_bars`，
    bars 原样直出不做服务端差分（volume/amount 仍为当日累计，差分在客户端零 EC
    完成；units 台账锚点已按「量=股累计」登记）。
  - **历史回补定案（2026-11-28 spike 实测）**：2026-11-27（周五）全市场包已用
    `cmd/min1seal`（RunDay 目标日参数化）补档——5,695 票 raw+V2 双落（33.8s，
    missing=0）；更早深历史实测**无免费可行源**：上游分钟数据服务该档位限速
    1 次/小时（40203 实证，全市场回补数学上不可行）、站点直连 1 分钟仅近 5 个
    交易日、5 分钟仅 ~6 周。**可行路径=分钟数据服务升档位换频次**（升后全市场
    1 年 ≈33 万 calls，几小时~两周可拉完，写入时归一 seal bar 契约 +
    `source` 标记 + OHLC 附加字段）或**从 2026-11-27 起靠每日 seal 累积**。
    默认走后者（零成本），升档另议。免费快照站点补测（2026-11-28）：快照主源
    站点 mkline 免费无鉴权完整 OHLCV 但**条数钳制 320 根**（1min≈1.3 天/5min≈
    6.7 天/60min≈4 个月——60min 粒度若要利用需另立目录）；降级备源站点分钟
    K 线两代接口实测全停用（Service not valid/null）。主源站点 m5/m60 免费源
    可兼作每日 seal 的 close/量额对账源。
  - **累积路线定稿（2026-11-28 用户拍板：不购历史分钟权限，只每日累积，范围
    仅 A 股股票）**——三条硬化已落地：① `market.cn.min1_reconcile`（airflow，
    交易日 16:40）抽样 200 票拉快照主源站点 mkline m5 交叉对账（close 桶级
    容差 `max(0.5%, 1 tick)`/全天量 factor/桶数 240-242）→ 对账台账集合，
    ≥5% raise 红条；首跑 5 票全绿（48/48 桶对齐、量分毫不差 factor≡1，量=股同
    口径）。容差 2026-11-30 由固定 0.5% 改为 `max(0.5%, 1 tick)`（airflow
    `81fc5286`）：首跑 200 票 fail=16 全为 1~2 元股 1 分钱差误报，同批回放全绿。
    ② 滚动 1 年删除（同 DAG 尾任务，raw 顶层 trading_day + V2 顶层 ts，
    dry_run Param）。③ 缺档 SOP：memo TTL 14 天内 `cmd/min1seal -day D` 补；
    TTL 外显式登记永久缺档（04:00 data_guard `detect_min1_seal_freshness`
    已在 seal 静默时告警，airflow `348c432b`）。**升档回补触发条件**：读面
    `cli.kline.min_bars` **已上线（4.9.0）**，待出现深历史需求时再议（届时
    全市场 1 年 ≈6.8 万 calls，500 次/分钟档半天跑完，写入归一 seal bar 契约
    + `source` 标记 + OHLC 附加字段）。python V2 镜像分钟分支已补齐
    （kline_min 频率豁免 + DeriveTS 直取，含双形状 mkline 解析单测）。
  - EC：~~单根 60~75 EC → 单票单日 ≈1.6-2 万 EC 维持原判；读面必须配额制 +
    memo 物化（P3 设计项）~~ → **按行计费假设被实测推翻（2026-11-30）**：
    `store.find` 直读**按次**计费不按行，`kline.query_min_bars` 单票单日一档
    实测 **123 EC/次，冷热同价**（历史档不可变 + memo 永久缓存，复跑仍付固定
    底价）；SDK `estimate_cost` 已落 measured 档 100~200 EC。不做实时推送
    （tick/WS 见不做清单）。
不做清单：LOF/场外/货基、游资名录/热榜/竞价明细、~~第三方源资金流变体~~（**v3 B3
恢复为个股 THS/DC 资金流变体读面——数据已在库 @daily，只缺 script 读面**）、中信行业、
韩国宏观、组合 CRUD、tick、实时 WS 推送、DCE 仓单（反爬）。

## v3 拍板对账（2026-12-07：批准计划回写，防旧清单误判）

2026-12-05 批准的「需补齐数据 v3（双对标合并）」对本文件历史「不做」判定有四处
翻案/恢复，此处集中记账（正文见上文对应条目）：

- **A4 龙虎榜席位 `top_inst`**：**已交付（4.26.2）**——`cli.toplist.seats_by_date` /
  `seats_by_symbol` 收编公开面（此前被钉在 `validate_catalog` 的 `INTERNAL_HELPERS`，
  而 `by_date` 的适用场景已承诺「席位买卖明细」，属目录承诺但取不到）。
  ★**2026-12-09 live 复核推翻了「2012-01-04 起历史回补」的记录**：实测 2015/2020/
  2024/2025 多个日期全空，库内只有 **2026-12-03/04/07 三个交易日**有档——回补任务
  未真正跑完，席位面是「按日增量」而非全历史归档。catalog 与门面文档已改为
  「覆盖期以库内实有交易日为准」，不写起始年。回补补齐属上游采集侧待办。
- **B2 SHIBOR**：终核「不做」翻案为重建——不动已死第三方族，第三方聚合库活源新采集链。
- **B3 个股 THS/DC 资金流变体**：从「不做清单」恢复为读面批（数据已在库）。
- **B4 南向持股 `hk_hold`（2026-12-12 勘误 + 4.37.0 交付）**：本条原记「已交付
  `cli.intl.hk_hold` + 2024-08-20 起季频」——**两处都错**。①交付状态：勘误前
  `cli.intl.hk_hold` 在 SDK/script/inventory 三重零命中，从未交付；②频率：生产
  实测 `hk.hkhold.PROPS` 族 **2017-03-17 起、1,592 个交易日、日频**（每日约 1000
  票，最新 2026-12-10），不是季频——季频说法源自北向资金 2024-08-20 改季度披露的
  政策，被误套到南向个股持股上。
  **4.37.0 交付**：script `sys/intl/query.xs` 新读面 `intl.hk_hold(sym, limit)`
  （PROPS 多期直读，date 降序，vol=股、ratio=已发行占比小数）；SDK 侧
  `cli.intl.hk_hold` + 域合同（coverage_start=2017-03-17）+ FRIENDLY_INDEX +
  DOC_SPEC + GUIDE 引用。**待办**：上游 script 部署后实拍样本（现 allowlist 登记
  `intl.hk_hold:sample_missing`）、回放罐头、GUIDE 块启用该行（现为注释）。
  与 `query_ccass`（参与者级）/`moneyflow.hsgt`（市场级资金流）/$HOLD_*_DAY_HK
  （当前值单点）的边界见域 yaml boundary。

  **2026-12-12 交付闭环（本批完成）**：服务端读面 `f80cde06` 已推 → CI 部署生产脚本树
  → live 实测 20 行（最新 2026-12-10、样本标的 ratio 0.1224、vol 11.13 亿股）
  → 成本实测 **979 EC** 入 measured 模型 → 样本实拍 **519 EC**、api_pack 290/290
  → 回放罐头 6 行入夹具（含字节锚）→ `examples_allowlist` 的 sample_missing 已销
  → GUIDE 恢复可执行调用 → 站点 apiDocs 284 接口/260 核心/283 样本已发 test。

其余「不做」判定（对面机构向品类/版权/定位冲突）经 v3 重审**维持**，明细见
内部对标矩阵（不入库笔记）§9 与 v3 计划「真维持不做（6 项硬约束）」。


## 对标复核批结论（2026-11-28：三条争议项实锤 + 股东增减持立项落地）

- **freeholder 口径勘误（生产库实弹）→ 4.8 改接线实施（2026-11-29）**：勘误实锤后
  已拍板**原位翻转+全史回补**——爬虫生效 URL 切流通版报告（列名映射
  FREE_HOLDNUM_RATIO→HOLD_NUM_RATIO 在采集层完成，raw 保上游原列；下游代码零改、
  语义全线翻转：平台「十大流通股东」页由名不副实变正确、专业版页文案同步、
  App「第一大流通股东」标签同步、MEMO 指标重建后与历史不可比）。
  raw 清库重采全市场全报告期（流通版逐票全报告期一页可达，2026-11-29 探针）。
  `cli.equity.query_holder10` 出参合同不变、数值口径改为流通占比。
- **投资者互动问答：登记不做（2026-11-28 复核）**：airflow/script 全仓零采集零读面
  （唯一沾边=公告标题分类词「投资互动」，非问答数据）；上游文档对应沪深两所互动
  问答接口均标未接线。可行路径=新采集（互动平台公开接口或上游接线）→ BSSAA →
  读面，全链路新立；需求出现再启动。
- **股东增减持立项落地**：见覆盖面补齐队列 #⑭（采集+清洗+读面+wmshare 域四层全链
  已上线 4.7.0；全史 2010 起、4,954 公告日 / 482,345 行；高管口径 `query_exec_change`
  既有互补）。
- **期权 P0 探针通过**：见上节期权条目（立项阻塞解除，P1-P3 排期另议）。

## 目录重生成欠账（登记备忘，勿静默欠账）

- **~~当前欠账~~（2026-12-12 已吸收，纯锚点推进）**：script 树行业批（d7032f41
  当日 live 快照 + 740ca0ca/260b4f8b series 等）于 12-12 沉降 origin/main 后
  完成窗口重抽取——extract 重抽结果=**纯锚点推进**（`cc37c5e9`→`8631b150`，
  492 functions / 3,029 metrics；metrics 码集零变化，metric_taxonomy.json 随烤）。
  validate_catalog 反向差集 27 个未收录面中待收编公开面仍为既有 5 面
  （pdf_doc.locate_multi + sw.metric 四族，DEFERRED 登记不变），**无新增未登记面**
  ——行业批是在已登记的 sw.metric 族上续做 + 快照 TTL 修复，无新公开面。
  test_drift 全绿；CI 无 scripts 树自动 SKIP 的既有性质不变，scripts 树再前进时
  按本节流程重跑（`extract_from_scripts.py` → 六 gen → 基线）。
- **上一轮欠账（2026-12-08 12:50 登记）**：script 树在 4.23.0 窗口内持续前进——
  已推 `a94518f9`（旧写法门禁 CI 兼容，零函数变化）+ 工作树**未提交**在飞改动
  （470→472 functions，新增 pdf_doc.locate/period_from_title 两个内部函数，非
  docs_visible，六 gen 产物字节零变化）。inventory.json 本地已重抽至与工作树
  一致（未提交，避免把他人 WIP 烤进历史）；本地 validate_catalog 因此暂红
  （2 个未登记内部函数——并发会话 WIP，不代登记，落定后由其提交人或 tag 窗口
  处理）。4.23.0 tag 前按本节流程再跑一次 `extract_from_scripts.py` → 六 gen →
  基线（届时并发改动应已落定）。CI 无 scripts 树自动 SKIP，本地 extract --check
  是唯一防线。
- **~~上一轮欠账~~（2026-12-08 12:06 已清偿，随 ad53cb8）**：script `846cabfa`（universe_hk）+
  `772141ab`（index_quote_keys 再生）落地 origin 后完成窗口重生成——extract 重抽
  结果=**纯锚点推进**（`a0e23ca5`→`772141ab`，846cabfa 只改既有函数行为+键分组、
  无可抽新函数；435 functions/2,990 metrics 计数不变）+ 六 gen 顺带把并发
  `9c2c661`（cbond.latest_share 样本回真值 127110）的生成物传播落盘
  （api_pack.json/llms-full.txt）。18 门禁 + mypy + pytest 全量 exit=0 全绿。
  notice market 参数（`cb189422`）已随本窗口 inventory 重抽捕捉。**当前无欠账**；
  scripts 树再前进时按本节流程重跑（`extract_from_scripts.py` → 六 gen → 基线）。
- **~~历史欠账 6e5258d3→450ab426~~（已随前序批次重生成清偿）**。
- **~~`extract_from_scripts.py --check` 本地红~~（2026-11-28 已清）**：inventory/
  metrics/metric_taxonomy 已随本批重生成（`upstream_rev b58b0586`，391 = 377 对外 +
  14 内部 allowlist），validate_catalog 全绿。extractor `INCLUDED_NS` 白名单同步放行
  `holdertrade`；内部报表深研域放行面维持 4.5 定案（附注三函数经 `cli.call` 直调、
  属性/搜索/docs/MCP 不露出）。后续 scripts 树再前进时仍须发版前重跑同步。
  原始登记（2026-11-26）：scripts 上游树自
  `upstream_rev 964affe0` 冻结后已前进（附注车道三函数、2026-10-19 车道切换等），
  `inventory.json` / `metrics.json` 漂移。**本次 4.4.0 未随带重生成**（4.4 是组合
  门面路线 B，不动目录；重生成会牵入上游新函数 → typed api/docs/计数基线/MCP
  路由全量级联，须独立发版窗口）。CI 无 scripts 树会自动 SKIP，本地红是唯一
  防线——下次发版前由维护者执行 `python tools/extract_from_scripts.py` 同步，
  并核对内部报表深研域的上游函数白名单（extractor 内常量）：附注三函数是否
  放行属产品决策，默认不放行——SDK 经 `cli.statements.notes` 组合门面消费，
  不直曝内部域函数名。

## 4.9.0 批次遗留（2026-11-30 登记；4.9.5 已收四项）

- **~~服务端财报 Annual 下推~~（2026-12-01 P-F 探针否决，不可行）**：fin_* 宽表为季度
  粒度，annual 视图拉 years×4 行只留 Q4——原设想 store 层 `samplingtype.Annual` 下推
  （annual 物化 12 行而非 48 行）再省约一半财报成本。探针实测：引擎 samplingtype
  枚举只有 Month/Quarter/Week/Year/YearDay/YearMonth/YearWeek，**无 Annual**，
  `cursor.samplingof(samplingtype.Annual, …)` 直接 500 UnknownType（2026-12-01 生产
  实测）；现行 `Quarter + partof("a")` 即唯一正确路径。SDK 侧 `period="both"`（实测
  17,604 vs 两次调用 33,499 EC，省 47%）已是现实优化，勿再提案。
- **~~typed 门面 docstring 不携带 yaml notes~~（4.9.5 已修）**：生成层命名空间类
  docstring 注入域 notes「域备注」节（`gen_typed_api.py`，类级不逐方法）。
- **~~kline 同族签名缺省不齐~~（4.9.5 已修）**：六个 L1 变体显式 params，limit
  缺省齐平 120（cli.call 注入字面量，与 script DEFAULT 逐字一致）；required
  后置者在 typed 签名成 keyword-only。
- **~~两层门面默认漂移~~（2026-12-04 评估收口：维持现状，不做）**：
  notice.recent（友好 limit=50）vs NoticeNS.query_recent（typed 交服务端默认）、
  kline.snapshot（友好层收列表自动批量）vs typed 层仅单票——评估结论=这是 2.0
  契约的**有意分层**：友好层取「易用语义」（贴用户直觉的缺省/自动批量），
  typed 层取「保真语义」（交服务端缺省、签名所见即所得）；强行对齐要么破坏
  友好层既有用户行为（兼容风险），要么让 typed 层吞掉隐性批量（EC 透明度损失）。
  维持现状；如未来出现两层行为不一致导致的真实用户事故再单独立项。
- **~~notice.query_by_symbol 无 market 覆盖参数~~（script 侧已闭环 2026-12-01）**：
  script `cb189422` 已尾插 market 参数（签名 (sym, window, type_regex, limit, market)，
  显式传 "hk"/"cn" 覆盖 `infer_market` 推断，透传 `query_find` 市场路由），
  **已随 script 树推 origin/main**。剩余动作仅 wmshare 侧 inventory 重抽取
  （随下一个动 catalog 的窗口执行，见「目录重生成欠账」节）。
- **~~`cli.call("kline.bars", ...)` 错误提示优化~~（4.9.5 已修）**：组合门面名
  命中 FRIENDLY_INDEX 时错误指回 `cli.<ns>.<method>(...)` 属性访问。
- **~~snapshot_batch 空参全市场投影的 US 覆盖~~（2026-12-01 P-E 一级探针否决，US 未收录）**：
  大盘 10 票（AAPL/MSFT/NVDA/GOOGL/AMZN/META/TSLA/JPM/V/XOM）实测全部 `row=-1`
  （回退行，索引未收录美股），且回退路径单票 ≈11,928 EC（10 票 119,275 EC，远贵于
  索引命中 60~90 EC/票）——「日更底座切 14 万 EC/次」提案对 US 不成立；CN/HK 已实证
  ≈14.2 万 EC/次的口径不变。若未来上游索引灌 US 数据，重新立项再议。
- **观察：部分 HK 票日 K 断层（live 冒烟实锤 00204 止于 2026-07-29）**——数据面
  缺口归采集队列核实覆盖起止与补采，非 SDK 范畴。

## min_bars 上线余项（2026-11-30 二轮体检，4.9.2 已修 5 项 / 下列登记不动）

4.9.2 已修：G1 `estimate_cost` 门面名+目录名双轨（`client.py`，此前
`cli.cost_estimate("kline.min_bars")` 落兜底无模型）、G2 MCP 描述补「历史分钟分时」
语义与 `date` 交易日说明（`mcp/tools.py`/`mcp/server.py`，`DateArg` 被 9+ 工具共用
故就地内联不全局改）、G3 MCP `bars` 尾部保留（`mcp/core.py` 加 `_TAIL_LIST_KEYS`
白名单；此前 241 桶被 `MAX_ROWS=200` 头部截断丢整个下午）、G4 `test_live` 补
`day=None` 路径与累计单调断言、G5 GUIDE 行情节补 `min_bars`（此前示例 38 的
docstring 指针指向不存在的段落）。

**登记不动（逐项写明理由，勿重复评估）**：

| 项 | 位置 | 不动的理由 |
|---|---|---|
| clan 标签「十大股东」/「十大自由持股人」 | `less/lokison/eastwolfclan.go:494,498,501` | 纯显示名；跨仓零联动（airflow `gen_less_clan_registry.py` 只抓 clan 代码名 `newEastWolfDef("freeholder"`，不取 `Name`）；`Clan.Name` 唯一消费点 `lokison/son.go:1095 LoadLocalWolfBy` 在仓内无调用方。改它零收益 |
| decoder 拼写 6 处（`defulatFilter`/`Ifilter`/`dateFiled`/`dateFileds`/`valueFiled`/`isamplint`） | `less/lokison/eastdecoder.go`、`transferwolfhelper.go`、`common/transfer.go` | 100+ 行机械替换、零功能收益，不达共享引擎改动门槛（=无绕行且有持续生产损害） |
| SORTBY 错误文案 | `kernel/analysis/vfunc_global.go:409` EX 写「按 TR **升序**排列」，实现与测试均为**默认降序**（`conop.go:1850-1875`、`vfunc_test.go:4495`、`xs/tests/func/sortby.xs:2`） | **确是真错**，但修一句文案要走 kernel→script（`tools/check/func-catalog.json` + `xs-lang-extension` 两 JSON → 4 个生成物）→skillhub（`evalers-1/2.md` 两分片 + pack 重发 + 家族版本 bump）四跳；与收益不成比例，等下次 kernel 发版顺带 |

## min_bars 三市场批（2026-12-02，hk/us 补齐 + 内部保留 20 天 / 读缓存 15 天）

四仓落地：winmale `ced4d1e8`（sealmin1 参数化 + usTargetDay + US 桶序 wrap 修正 +
min1seal -mk）/ script `2f209d1f`→`ee5c0574`（seeds + query 三市场路由 + 内部守卫
20 天 + 读缓存 TTL 15 天 + ETF 独立节拍键）/ airflow `59e033b7`→`b65ff447`（purge
20 天逐日分批 + 索引 + guard hk/us staleness）/ storage `2934019`（注释）。
wmshare 侧=4.11.0（目录 1.10.0 + 门面 docstring + MCP + README/GUIDE/SKILL + 示例 38，
对外不宣称固定保留天数）。

**登记不动 / 后置（逐项写明理由）**：

| 项 | 现状 | 理由 |
|---|---|---|
| hk/us 对账（站点分钟端点 mkline m5 三项校验） | probe 实测 `hk00700`/`usAAPL.OQ` 均 `param error`（2026-12-02），端点不支持港美码 | 源不可得=消除不了，直接不做；质量监控走 seal 台账新鲜度（guard staleness 已上线），hk/us 日历任务另立项 |
| estimate_cost hk/us 独立档位 | 按 cn 同档首发（100~200），note 注明待 live 探针复核 | AGENTS 规则 9：先 probe 再写模型；首发档位是假设不是实测，探针后回填 |
| api_pack_samples hk/us 实拍 | 未拍（需 hk/us seal 上线首档后） | 维护者联网拍摄流程，随发版后补（BACKLOG:569 先例） |
| hk/us 交易日历集合 | 无（guard 用台账自证 staleness 降级口径） | 单独采集任务（对标源 trade_cal hk/us）另立项；staleness 已兜住断链/连缺 |
| US 桶 amount 字段完整性 | 首跑人工检查（美股上游源未验证 amount） | seal 原样封存不阻塞；缺字段则在 SDK notes 登记口径差异 |

**可选余项（G6-G10）进展**：

- ~~**G9 周边文档未同步**~~ **已完成 4.9.4（`9b769fd`）**：INDICATORS 入口句
  （gen_indicators.py 源头修 + 重生成）、SKILL.md 决策表历史分时行、CHANGELOG
  [4.9.0] Docs 补列示例 38（`60fd5e1` 引入，`git tag --contains` 实证属 4.9.0）。
- ~~**G6 `docs/api_pack_samples.json` 缺 min_bars 实拍**~~ **已完成（2026-11-30）**：
  `generate_api_pack_samples.py --only min_bars` 联网实拍（110 EC，`symbol=600519`
  返 241 桶真样本），provenance `captured_at` 推进到 2026-11-30（173/173 ok），
  `api_pack.json` 随 gen_api_docs 并入样本。
- ~~**G10 无成本档自动化锚定**~~ **已完成（2026-11-30）**：`tools/audit_ec.py` PANEL
  加「历史分时 seal 档单日」（`kline.query_min_bars`，预估 100~200 EC 档随
  estimate_cost 双名模型联动）。
- **G7 无字段级返回结构（仍登记）**：`returns_shape: null`、`fields.json` 的
  `fields: []`、openapi 200 响应裸 object、API.md 无「输出字段」表——与
  `query_min1_live` 同病（分时包 shape 在 `bars` 数组内部，声明 shape 会触发
  audit_units drift WARN）。统一设计另立项。
- **G8 `inventory.json` 的 kline `exports` 未含 `kline.query_min_bars`（仍登记）**
  （`functions` 里有，exports 清单滞后）——无消费方，纯干净度，随下次脚本树
  重生成自然收敛。

## 2026-11-30 首日实弹验收（分钟线 seal + 对账新容差）

- **seal 首个真实交易日全绿**：seal 台账集合 11-30 条目
  `universe=5695 sealed=5695 missing=0 bad=0 raw_fail=0 v2_docs=5695`，
  `sealed_at=15:48:24`（cron 15:40，xs-cron 调度偏移 8m24s，与历史观测一致）。
  `cn_kline_min` 现有 11-27 + 11-30 两天各 5,695 docs；V2 同步 5,695×2。
  「seal cron 无失败兜底」债的实弹检验通过；04:00 `detect_min1_seal_freshness`
  监控已部署（airflow `348c432b`）作为未来故障的保险。
- **对账新容差实弹**：`recon_log` 11-30 条目 **`sampled=200 ok=187 warn=13
  fail=0`**，`mismatch_rate=6.5%`、`vol_factor_median=1.0`。对比 11-28 旧容差
  首跑 `fail=16`（触发 `AirflowFailException: errors=25 rate=12%`）——
  **fail 清零**。13 票 warn 全是 1~2 桶 2~5 分钱差（低价股快照粒度噪声，
  量侧分毫不差），按校准后的语义只进 recon_log 不拉警报。

## 财报提取治理批遗留（2026-12-01 登记；契约见 docs/STATEMENTS_GOVERNANCE.md）

科目注册表（`statements_fields.yaml`，528 条目，2026-12-02 实测）与三面键名映射已落契约，下列按优先级登记：

- **P1 kf 面量纲混存治理**（已实锚三类并存：小数/原生百分数/坏存储÷100——
  `totalAssetTr`/`inventoryTr` 存储=次/100，消费侧需 ×100；根治需上游修列或
  SDK 侧按注册表声明换算，属行为变更需走版本窗）；拼音缩写键语义核实
  （53 键 `pending_identify` = 恒空族 32 + 非恒空 21（2026-12-02 年报 PDF 源复核后实测；
  `feInterestIncome`/`feInterestExpense` 经全市场抽检升格 active，
  `creditorFairvalueChange`/`faIrDepr`/`ableOci` 经年报 PDF 源逐位升格 active；
  同日金融业实拍补登记 OCI/其他 7 条 + NBV 三键 3 条 pending），
  其中 kf 面不可判定 4：`totalOperatingIncomeQoq`/`netProfitAttributabletoParentCompanyShareholdersQoq`/`kfjlrgdhbzc`/`xsjxlyysr`）——需上游确认语义与量纲后
  在注册表补 cn/formula 并从 pending 升格；量纲实测用 600519/000001 双票对照。
  （2026-12-02 数据供应侧已补定义：`xsjxlyysr`=（销售收现−购买付现）÷营业收入、
  `kfjlrgdhbzc`=扣非净利 TTM 滚动环比÷100、hk QoQ 三键=TTM 滚动环比——
  升格随注册表处置批执行）
- **P1 上游债（宽表列未填充）**：A 类恒空 **32 键** = 保险/分保 13（赔付/退保/
  准备金/分保等）+ 证券手续费子项 9（经纪/承销/资管/顾问等）+ 银行利息分项 3
  （`bank*`）+ 其他经营项 7（营业支出/收支余额/公允价值变动/业务及管理费等）
  ——v2 原始文档实测全 0（2026-12-02，61 司定向 + 283 司随机交叉核对），键净额已
  并入聚合列；v2 摄取侧补映射或确认弃列前，注册表以恒空 pending 挡位。
  **交叉核对修正**：`feInterestIncome`/`feInterestExpense` 原被误归恒空，实为
  财务费用项下利息收入/支出（随机 283 司中 276/268 司非零，如 600519），已升格
  active；聚合数经年报 PDF 提取源（`rpt_tab_financial`）与 v2 逐位核对一致
  （招行/工行/中信证券）。
  **源侧定位（2026-12-02 调研；同日修订：v1 已下线）**：`cn`/`hk`/`us` 三库实测均无
  income/balance/cashflow/indicator 集合，现行数据全在 v2 原生 `datastore.fin_income`/
  `fin_balance_sheet`/`fin_cashflow`/`fin_indicator`；storage 仓 `v2/mapping.go` 只是
  v1→v2 迁移/读桥注册表，**不是活数据来源**。v2 原始文档复核（created 2026-10-27~11-30）：
  子项键恒 0，同文档聚合键有值（`interestincome`/`netinterestincome`/
  `incomefromfeesandcommissions` 等）；`fin_indicator.earnedpremium` 三险企 2024/2025 有值
  ——恒空是 v2 写入只填聚合行、未填金融业子项，非 v1 迁移残留。script 与上游提取仓两仓
  **均无写入链**（上游提取仓只产 rpt_* 附注/政策，script 只读）——列值填充/语义/污染须
  源侧（v2 摄取与数据供应）处理，SDK 侧只做 pending 挡位与文档。`nonoperatingItems` 族
  污染同属源侧（同一别名跨市场/报表）。
  （已实施收口 2026-12-01：`deferredIncomeTax`≡dtAssetReduce、头寸四键=现金+等价物
  恒等式、`qycs`=TA/totalEquity、`sd`=速动比率、`xjllb`=NCOF/TCL、`profitAfterTax`
  ≡netProfit、djd*三键=单季环比×100、拼音 tz 族 8 键同比%——均逐位互证后升格）
  **2026-12-02 数据供应侧逐键回复已到**（上游任务板 FWT-001，逐键处置详见
  GOVERNANCE §9.1）：A 类 32 键=补映射 13（银行 3 纠偏为综合金融活键不可弃列、
  证券 3、保险 4 IFRS17 下仍活、其他 3 金融表核心行）+ 年段保留 9（≤2022 有值）
  + 弃列确认 14；B 类 4 键=厂商模板尾注平衡桶误译、弃列确认（映射表在回复稿）；
  C 类 5 键定义公式逐位实证 + `roicYearly` 弃列确认；含 `inventoryTdays` 量纲翻转
  （存储=真实天数本体，旧 ×100 指引作废，GOVERNANCE §8.2 已修）。
  上游切模板有 3 项硬门槛（purge 归一层 4 条兜底/回退序/金融股重抓），值填充前
  SDK 侧不动；**注册表逐键处置（升格/年段注记/弃用窗口，含弃用态引入三处基线）
  另批执行**。
- **P2 组合面进 fields.json 管线（2026-12-02 调研结论：暂不实施）**：G6 字段对账目前
  不覆盖 cli.statements.*（fields.json 零 statements 键；api_pack 已有 8 实拍）。
  否决三条：① api_pack 样本受 `SAMPLE_ROW_CAP=6` 截断（statements.balance 仅 6 行，
  全表约 50-100 键），不能当键集源；② fields.json 是固定字段表形态，而 composite
  键集「逐司按非空列透视」——固定表会对其他公司失实；③ 现有
  `test_statement_fields` 已有 CN/HK/US 四市场全键集覆盖棘轮，等效目标已达成。
  重启前置（需同时满足）：专用全键集样本（非 6 行截断）+ 可变字段契约设计
  （键集声明为「并集 + 逐司可变」而非固定字段表）+ fields.json schema 消费方评估。
  轻量替代：G6 测试层加 statements 样本 6 键交叉哨兵（不触碰生成器）。
- **P2 StatementsAdapter / MCP outputSchema 消费注册表**：statements_fields.yaml
  是 MCP 治理批（信封 outputSchema）的天然字段源，接线待排期。
- **P2 金融业实拍键集覆盖缺口 ✅ 四面全收口（2026-12-02-fin-3face）**：income 面先收口
  （600036/600030 年档实拍 8,908 EC，14 键登记，`test_financial_income_keys_claimed` 棘轮）；
  同日 bs/cf/kf 三面补盘点（600036/600030 bs·cf + 三司 kf，7 次调用 4,208 EC）——
  86 个落点（85 unique 键，`osopinionType` 双面各一）全部登记（active 83/pending 3：
  NBV 三键无结构体 cn 标签），`test_financial_three_face_keys_claimed` 棘轮冻结；
  kf 比率键量纲实证=存储小数（600036 nonperloan 0.0094=0.94%，结构体标签(%)≠存储）。
  **更正**：`incomefromFeesandCommissions` 此前已由 `fees_commissions_income` 的
  `composite_hk` 认领（适配层三字段同索引），「未登记」系误判。
  **遗留**：OCI 兜底项（ableOciOther 601318 −296.6B/86.1B 大额）与 NBV 三键语义待上游。
- **P2 `ops.*`（产销量/产能/经销商等，内部报表域）未来暴露时按路线注册✅ 已收口（4.17.0，2026-12-05）**：`cli.statements.ops/ops_domains` 收编（18 域白名单二维表直读，fund.statements.yaml 1.6.0 合同）；储量域 ops.reserves 随上游 RES-001 落地（600497/601212 等 255 股普查面，601088/601899 单位污染面见上游台账）；
  **残余挂账**：ops.capacity 产能域仍在 rpt_tab_misc 未探形（上游 data-gaps-ledger P2 待接入）；
  `fund.segments` 已核实由 catalog 契约完整治理（shape/ranges/units 齐全），无需登记注册表。
  （2026-12-02 修正：此前登记为「需登记注册表」系误判——该域单一命名体系无键名映射需求）
- **P2 hk/us composite 键集盘点登记 ✅ 已收口（2026-12-01-hkus）**：四司实拍
  （00700/00005/AAPL/MSFT 四面 annual）——263 未认领键全部归位（55 条挂
  composite_hk/composite_us 别名 + 156 新条目，注册表 271→427；hk 攻坚批
  再 +2 独立条目至 429），键集 100% 认领
  覆盖棘轮 + hk/us 恒等式位值锚入测试；消费陷阱入治理文档 §8（美股财年语义、
  存储档位跨市场分裂、Sq 族、镜像键歧义）。
- **P2 hk 口径攻坚 ✅ 已收口（2026-12-01 第二批）**：pending 64→52（批次时点；
  后续批次演进至终态 53 = 32 恒空 + 21 非恒空），hk 侧 11 键直接升格 +
  2 错挂别名独立条目（合计 13 键，
  Sq 族=上年比值×100 四司双年逐位、`currentAssetTdays` 实为周转次、
  `diviRatio` 跨口径混算拆解、快照族三司三年恒定、`perOi`=加权股本），并修正
  两处错挂别名（`taxEbt`≠`taxrate`、`currentRatio`≠`ld`，各建独立条目）；
  锚点测试 4 条 + 穷举结论入 note。遗留（2026-12-02 数据供应侧已逐键回复，
  见 GOVERNANCE §9.1）：`roicYearly` 回复=黑箱透传建议弃列、
  `grossProfitQoq`/QoQ 族=TTM 滚动环比、hk `inventoryTr` 分子基=收入成本÷平均存货
  （存储 ÷100 为存储层 bug）——注册表处置另批执行；
  快照族系上游只供最新快照（历史估值需自算，属**数据面限制非治理债**）。
- **P3 上游债移交（2026-12-02 逐项处理完毕）**：
  ① **单位 gate 覆盖面 ✅ 已由上游提取仓 A2（clean-1.10）解决**：裸表题
  「人民币百万元」物化已落地；2026-12-02 复核 600938 2025-12-31：174 篇中 90 篇
  表题含单位词、89 篇有 unit_scale，唯一残余为 `meta.glossary`（非金额表，无需）。
  ② **附注车道三处实现 ✅ 复核=语义一致，无代码改动**：note_index 并集 /
  notes_for 按域回落 / policy 车道后缀（`policy_load.py` 车道隔离）三者口径一致，
  保留为设计文档口径（原「收敛」是重构建议非缺陷）。
  ③ **note_index 目录码 53 vs 52 ✅ 已修**：根因=SDK 注册表 `note_codes` 漏登记
  `ProL`（预计负债）；已补条目并把测试锚改 53；上游提取仓生成器新增伴生清单
  上游提取仓 sys 报表域 `note_codes.json` 伴生清单（与 note_links.xs 同源），SDK 新增跨仓对账
  测试（兄弟仓缺失时跳过），同类漂移从此机器可拦。
  ④ **deepread 手写政策数据 ✅ 已管线化**：script 新增
  上游提取仓 sys 报表域新增 `policy.xs`（`depreciation_policy(sym, period)`，直读 `rpt_policy`）；
  600900 `assets/deepread/cn/600900/money.xs` 折旧政策块改由库内政策卡生成（原手写
  常量保留为兜底）；2026-12-02 实测 2025-12-31：直线法 / 挡水 40-60（1.67-2.50）/
  机器设备 5-32，与手写值一致（method 文案由「平均年限法」改为库内「直线法」）。

## 2026-12-01 两融与 ETF 分时上线附带独立债（已核实，未排期）

- ~~**`margin.query` kernel 缺省 limit=200**~~ **已闭环（2026-12-03）**：
  script `56859e6c`「三域行表读面 limit 下推」已把 limit 显式下推 `store.query`
  （`margin.norm_limit` 归一 nil/非法→60、上限 500，内核 clampQueryLimit 默认 200
  不再静默截断 201~500 区间）；已随 script 树推 origin/main。
- **`fmt_maps` 12h memo 指纹无内容 hash（2026-12-04 调研后维持登记，附精确触发条件）**：
  16 域 `rows_fingerprint` 现组成=owner+行数+首末 samplingTs，注释声明「日频 EOD
  历史不可变故无需内容哈希」。逐域核实：16 域读面全部为 append-only 日更采集
  （无同日覆写机制）；有同日覆写实证的两处——`valuation_daily`（repair/backfill
  机器）不走这些 fmt 缓存，`cn_kzz_cb_share` 历史回补会被 `cbond.price_steps`
  的双源版本键（A/B 源最新 announce_date 组合）自然换键。结论=**现状无暴露面，
  暂不实施 16 域 × 版本号递增的机械改造**（错误指纹=缓存串号，风险大于收益）。
  **触发条件（满足其一再启动）**：①任一 fmt 缓存面出现「同日覆写行值且行集/
  时间戳不变」的真实事故；②新增 repair/回补机制波及这 16 张表。启动时照抄
  kline v4 行内数值指纹范式（`ee87a56e` 先例），逐域独立发版窗口。
- **网页端 `margin_memo` 周更口径滞后（T-2）**：与 SDK/数据库 T+1 链路分离，待后续评估改为日更。
- **数据巡检存量缺口（airflow 仓）**：`data_health/freshness.py` 排除 migrated 任务导致迁移后任务不被旧 freshness 巡检覆盖，且 `dbtool_diagnose` 仍以抓取时间戳而非业务日期判定新鲜度；两融已由独立业务日期巡检 DAG（`monitor.cn.margin_freshness.daily`）补位，其余任务待统一收口。

## 2026-12-02 美股披露面补齐（SEC 申报 + 13F）+ 美股对标盘点

**已上线（本轮）**：`intl.query_filings` / `intl.query_filings_recent` / `intl.filing_forms`
（EDGAR 申报清单 + 原文 url）、`intl.holdings13f_roster` / `intl.holdings13f_holdings` /
`intl.holdings13f_holders`（13F 名单制 8 人）；美股行业目录树确认已可用（yahoo 三级
分类 167 节点，`industry_key` 补 Y 前缀裸码）；美股分红门面口径放开（`disc.bonus`
由「仅 A 股」改为 cn/hk/us，含新鲜度与派生字段两项如实注记）。

> **部署已验证（2026-12-02）**：script `6057db08` 经 GitLab CI 发布并原子切换
> 生产脚本树（release 目录 + symlink，`sys/intl/` 三个文件时间戳为部署时刻）。
> live 冒烟全绿：18 类申报、`file_date` 降序、url 前缀
> `https://www.sec.gov/Archives/edgar/data/`、13F 恰 8 人、账本 `ok=true` 且
> positions 非空、反查落在名单内。示例 39 实跑出真实数据（巴菲特 2026-09-30
> 账本 30 只 / 合计 3041.97 亿 usd；klarman 的 `value_unit=thousands_usd`
> 如实显示——跨人比金额前必须先看该字段）。
>
> 首跑抓到一处**测试缺陷**（非产品缺陷）：live 断言写死 `isinstance(..., list)`，
> 而门面按 2.0 契约返回 DataFrame，已改为 `to_dict("records")` 转写（同文件其余
> live 用例的既有写法）。

**美股对标盘点结论（2026-12-02）**：真实短板不在于「没数据」，而在于上游已采但
SDK 未暴露——SEC 原文与 13F 两块上游都有生产数据，SDK 侧此前零暴露，也正是
对标源（token 制数据平台的「美股 11 接口」与免费爬虫库的美股面）都没有的空白。

**产品边界（用户 2026-12-02 拍板）**：美股日 K 起点 `2016-01-01`（≈10 年）为既定
口径，不追对标源的 1980/1972 深度；对标表里列出深度差异只作事实陈述。

**2026-12-04 N+1b 已落地两读面**：`cli.intl.query_delisted`（退市池 ≈22,717 只，
EQ/ADR/PF/GDR + prefix 游标；**仍无 delist_date**）+ `cli.intl.query_etf_list`
（现役 4,702 只；**日 K 采集腿仍暂缓**，启用时复用 `us_kline_after` 管线）。
尾部实现要点：周更单文档快照直读 + 早退扫描 + 12h 结果缓存（稀有类×大 limit
冷全扫实测 ≈27.7 万 EC，是 EC 上限；小 limit 浏览 336~436 EC）；
`list_date` 缺失原样空串不伪造；PC 计数级联 423 functions/219 核心/242 friendly；
script `8023e89f`（含 catalog 再生欠账修复 `438f257b`）+ wmshare `f2dc21d` +
站点 `e671a0c`（open-test→open 双环境验证）。
「IXIC 键注册」与「ETF 日 K 采集腿」两项维持原状态不变。

**登记后置（逐项写明理由）**：

| 项 | 现状 | 前置条件 / 理由 |
|---|---|---|
| 美股后复权（hfq）新鲜度 | **已上线（2026-12-03 全量重建闭环）**：原表为 2026-03-13 止的历史快照，现已换源公开行情源的美股日线接口后复权档（`fqt=2`），**整表换基重建**（2016-01-01 起，全池 **5,547/5,557 只、0 失败**，落库 949.4 万行，清除 889.8 万行 2016 前旧基残留）；live 长窗实测 `adj_factor("AAPL", 2024~2026-12)` 733 行回归 hfq 主路径（`attrs={}`），`NVDA` 2024-06-10 10 拆 1 精确跳升 10×（48.06→480.61）。**12-04 残留量化**：表内另有 **6,267 只非池旧基残留**（历史快照时代覆盖的已退市票，不在 usall 活跃池、用户读面不可达；pre-2016 行 424 万）——**12-29 复核实证本表现非池=0（已随换基重建清偿）** | 日常增量由 `us_kline_daily` DAG `after` 相位维持并已入 v2_health SLA 监控（96h）；真实非池残留已移账 before/us 两表（账本 `O` 行：1,576.8 万行拆账与处置方案，待用户确认） |
| 美股 ETF 列表 + 日 K | **控制面清单已上线（2026-12-03）**：raw 直连表 `us_etf_listed`（周更 DAG `base.us.etf_listed_refresh`，上游 token 源 ETF 主档全量翻页）已灌库 **4,702 只现役**（其中交易所挂牌含市场号 **3,932 只**，不混入 `usall`）；**日 K 采集腿暂缓** | 日线源已验通（公开行情源美股日线接口，`107.SPY`/`105.QQQ` 直出，token 源日线不含 ETF）；后续启用时直接复用 `us_kline_after` 同款管线写 US V2 K 线表，读面复用 `cli.kline.bars` |
| 美股退市 / 历史代码池 | **采集腿已上线（2026-12-03）**：raw 直连表 `us_delisted`（周更 DAG `base.us.delisted_refresh`）已灌库 **22,717 只美股风格字母码退市票**（EQ 19,541 / ADR 2,417 / PF 620 / GDR 139；D 档全量 24,029 中剔除 6 位数字码非美股 1,285）；**`delist_date` 不可得——逐票日线反推被源日线接口 1 次/分钟限频实锤否决**（2.3 万票 ≈16 天连续轮询），池行只带 `list_date`（约 26% 有值）。ticker 复用按历史事实保留（GE/FITB 同现于退市池与活跃池），活跃态判定以 `usall` 为准 | 剩余=读面接线：script store 读独立池 + `stocks.list` 历史态标注（新接口走 INTERFACE_SPEC 链，随下个动 catalog 的窗口收口）；回测生存偏差消除需读面先行 |
| 美股指数补齐 | **NDX 日频已接（2026-12-02）**：`cli.kline.bars("index.ndx")` EOD 到 2026-12-01（源=公开行情源的日线接口，2024-12-07 起 496 根，接上原 tip-only 状态）；IXIC 仍无（见下）。SP500/NDX 成分靠跟踪基金半年报近似、无权重 | **IXIC 数据源可用但键未注册**：`index.ixic` 键表由 `catalog/gen_index_artifacts.py` 从生产 cn.index 引擎快照生成，主源不在四仓内，**不能自造键**（自造在读面表现为「暂无数据」）；只登记「数据可入、读面待键」。正式成分与权重需外部授权源 |
| 美股交易日历 | **三市场全上线（2026-12-02）**：`cn`/`hk`/`us` 按市场分别路由至 A 股/港交所/NYSE 年历（raw 直连库 `cn_trade_calendar` / `hk_trade_calendar` / `us_trade_calendar`，2026 年分别 243/247/251 交易日） | 此前港美客户端拿到的是**沪深交易日**（错标），已按市场隔离并补齐港股与美股年历 |
| `snapshot_batch` 收录美股 | 未收录，实测 10 只大盘股全 `row=-1` 回落逐票 ≈11,928 EC/票（索引命中档 60~90） | 需在 US 查询索引补物化列（`query_index_us` 的 MATERIALIZE 清单）；按既有 memo+fmt_maps 范式，不自创方案 |
| 美股粉单 OTC | 不在票池（票池构建时已剔 ETF/Fund/SPAC/权证类） | 非目标用户需求，登记不做 |
| 美股期权链 / IV | 无 | 无免费源；期权域当前仅 A 股金融期权 |
| 美股两融 | 无 | 美国无对应披露口径（登记不做） |
| 实时 tick / L2 / 订单簿 | 无 | 需交易所实时授权 + 推送基建，与「日频语义层」定位冲突；登记不做 |
| 全量历史分钟 | 仅 20 日滚动 seal 档 | 存储亿级；登记不做 |

### B4 探针结论（2026-12-02）：`snapshot_batch` 收录美股 —— **不做**

原设想的收益是「每票 11,928 → 60~90 EC」。三个探针做完后判定不做，理由如下。

**探针 1（Phase-1 边界的由来）：理由不可考 → 不可消除风险**

`xs/cron/query_index_us.xs:4-5` 写着 `Phase-1: no tech / multi-day CHG / ROI
(even if metric returns values)`。该行由 `fab72eb30`（2026-08-01）引入，同一
提交的注释指向两个依据物：`docs/xs/cron/query_index_us_allow.json` 与
`tools/run_us_spot_matrix.py`（号称「哪些指标在美股真有值」的实测矩阵）。
**两者在整个 git 历史中从未存在过**（`git ls-tree -r` 全历史无命中，只有
commit message 提到）。也就是说：当初排除这 11 列的具体判据已丢失，只留下
「即使指标能算也不进索引」这句结论。

在判据丢失的前提下补列 = 推翻一个理由不明的决策，且**依赖它的下游结论
（`snapshot_batch` 23 字段等值保证）无法自证成立**。按「不可消除风险即不做」处置。

**探针 2（US 日 K 连续性）：序列类列在缺口日会给出错数**

`MA_CLOSE_20/60`、`CHG_5D/10D/20D/90D`、`ROI_NERAST_1`、`VOL_RATIO_5` 都是
「回看 K 线序列」的派生量。美股日 K 有已知断层（`_query_index_flags.xs` 的
`us_dayk_eod` 曾为 false、价量权威是 warm tip；历史票也不均匀）。只要某票在
回看窗内缺行，这些列就会算出偏小/偏大的均值与涨跌幅，**且索引里看不出来**
（值非空、形态正常）。CN 侧同一批列有 EOD 齐套门闩兜住，US 侧没有同等门闩。

**探针 3（常驻成本）：是每日重复成本，不是一次性投入**

`INDEX_FIELD_MATERIALIZE` 是列主序 × 全市场（US ≈5.3k 票）求值，每天 EOD 跑。
US 索引现有 68 个物化列（CN 125 个），补 11 列等于把 US 物化面扩 16%，且
其中 `$IS_ST` 对美股**语义恒空**（美股无 ST 制度，`sys/metric/begin.xs:56` 取
`m_ref_info.is_st`）——纯成本零信息。即便如此，收益面（9 只大盘股省 EC）
与「永久增支 + 推翻不明判据」相比不划算。

**登记为不做（附可重开条件）**：若将来同时满足 ① 找回当年 spot matrix 的判据
或由数据供应侧重新确认这 11 列在美股的语义可信；② US 日 K 有齐套门闩（可
类比 CN 的 `_query_index_flags`）；③ 实测确认常驻增量在可接受区间——再立项。
在此之前，美股批量快照请继续用逐票 `kline.snapshot`，或对小清单显式接受
≈11,928 EC/票。

## 元数据批候选输入：生产调用 Top（2026-12-04 采样，M 批 P0 选型依据）

> 取自生产 `winmale.open_api_call_logs` 近 30 天 eval 路径（analysis.xs.eval /
> bailian.xs_eval / sdkagent.eval_script），对 `xs_script_preview` 正则聚合
> `ns.method(` 形态（共 1,586,505 次 eval 调用/30 天；去顶层内部函数
> xs.*/store.*/cursor.*/out.append 等；fmt_* 为 L1 内部规范化由门面包装，
> 按所属域并入同门面计数）。用途=函数级 `when_to_use`/`boundary` 两字段的
> Top-20 选型（对标外部目录树 P0），**按真实用量排序，不拍脑袋**。

| 目录函数（XS 层） | 30 天命中 | 对应门面域 |
|---|---|---|
| kline.query_last_live | 210,949 | kline（实时快照点查） |
| moneyflow.query_bars（+fmt_maps 150,840） | 150,028 | moneyflow（个股资金流） |
| notice.query_find（+fmt_maps 39,645） | 37,186 | notice（公告检索） |
| kline.query_at_anchor（+_adj 8,027） | 35,843 | kline（锚点窗口取数） |
| quote.market | 25,244 | market（全市场快照） |
| kline.snapshot | 22,455 | kline（单票快照） |
| kline.query_min1_live/min_bars/meta | ≈13,200 | kline（分时族） |
| kline.query_bars（+_adj 4,316） | 10,259 | kline（日 K） |
| bonus.snapshot（+yield_ttm 3,367） | 7,829 | dividend（分红/股息率） |
| equity.query_institution_detail | 5,903 | equity（机构持仓明细） |
| cbond.kline_window | 4,196 | cbond（转债 K 线） |
| indices.trend | 3,733 | index（指数趋势） |
| notice.query_by_symbol | 2,929 | notice（单票公告） |
| cbond.call_hits | 2,058 | cbond（强赎计数） |
| estimates.fmt_maps + query_forecast | 3,629 | estimates（盈利预测） |
| indices.valuation | 1,689 | index（指数估值） |

M 批实施顺序（待排期）：① 以本表 Top-20 定接口清单 → ② `$defs.function` 加
`when_to_use`(3-8 高频问法)+`boundary`(「别用这个用那个」) 两字段 +
INTERFACE_SPEC 合同条款 → ③ 流到 fields.json/api_pack/openapi/llms/MCP
五消费方（生成器跟随，不手改）。P1 后续=`available_at`（跨仓 STATS_CHECKS）、
股息率日频族。

## 2026-12-04 S-1 + N+2 批落档（接口盘点方案后续批）

**S-1 财报注册表弃用态（已上线，`fda7c45`）**：`statements_fields.yaml` 引入第三态
`deprecated`（此前只有 active/pending_identify，「弃列」无处表达）。三处基线同步=
校验器（`STATUSES`+`DEPRECATED_SCOPES`：all/cn/cn_pre2023/内部报表域/note）、适配层
（`statements()` 摘要三分，此前弃用键被算进 active）、测试（恒空族棘轮放宽 +
新增三分分流棘轮 + 跨市场红线棘轮）。**实际处置 24 键**：弃列 15（A 类全市场 10 +
B 类尾注误译 4 + C 类黑箱 1）+ 年段保留注记 9（仍 pending）。**补映射 13 键不动**
（待上游切模板填充后升格，现在升格=暴露恒 0 字段）。物理移除按 COMPATIBILITY
走 ≥1 MINOR 窗口后、最早 5.0.0。

**S 批遗留 → S-2 已全部收口（2026-12-04）**：
- ✅ **打包缺口已修**：`pyproject.toml` package-data 漏 `_catalog/statements_fields.yaml`
  → 装包用户 `StatementsAdapter` 必抛 `CatalogError`（`test_catalog_shipped` 原本
  不查此文件，CI 不拦）。已补 package-data + 补测试断言。
- ✅ **10 键无上游回复已声明不处置**（OCI 7 键 `unable_oci`/`creditor_impairment_reserve`/
  `cashflow_hedge_valid`/`able_oci_other`/`unable_oci_other`/`acf_end_income`/
  `setup_profit_change` + NBV 3 键 `kf_nbvRate`/`kf_nbvLife`/`kf_nhjzCurrentAmt`）：
  note 统一追加「FWT-001 未覆盖，判定暂不处置」，重开条件=上游二次回复。
- ✅ **C 键 5 个已自证升格**（`kf_xsjxlyysr`/`kf_kfjlrgdhbzc`/`kf_total_operating_income_qoq`/
  `kf_np_parent_qoq`/`kf_gross_profit_qoq`）：生产库近 12 季按「累计差分→4 季滚动」
  自算 TTM 滚动环比，与存储值逐期对拍（600519 10 期、00700 12 期全中）→ active；
  `operate_outflow_other` 因跨司映射不同维持 pending。
  **★量纲更正（旧说法作废）**：5 键全部存小数（-0.087081 即 -8.71%），
  此前「4 个 kf 键应为 percent」的登记是误判，`unit_kind` 保持 ratio。
- ✅ **note 反向误导已纠**：`确认弃列` 句在 31 个键里（非 13），本批改 21 个
  （12 补映射 + 9 年段保留；`reinsure_premium` 无此句），10 个已弃用键保留原文。

**N+2-1 研报三腿读面（已上线，script `861963fe`+`3e5e72da` / wmshare `deebe1a`）**：
`estimates.query_reports(symbol, limit, report_type)` 四腿（stock/industry/strategy/macro）。
**生产实锤的键形态**：个股 `research_report.LIST.<股票码>`；行业
`industry_research_report.LIST.<数字行业码>`（82 个，行内 INDUSTRY_CODE/INDUSTRY_NAME）；
策略/宏观单 `global` 桶。**旧样例误标纠正**：`INDV_INDU_*` 是个股腿的行业名字段，
不是行业腿字段（`bssaa/config.py:5974` 注释已写明，本次读面按真实行键取）。
**实现要点**：`fmt_reports` 未传腿时按首行键自动判腿（门面 `normalize_with` 只传
rows 不传 report_type——实测抓到：不自动判腿则行业腿被按个股腿映射成空
`security_code`）；缓存键 v4 带腿。**成本实测**：个股 68~91 / 行业 42 / 策略 42 EC。
**遗留**：行业码是数据源行业口径（非申万/中信）无对照表——建议后续补码表；
清洗腿无日更调度承载（周更采集 + 手动清洗）。

**N+2-3 港股高管名册（已上线，同 `deebe1a`）**：**调研修正原假设**——原以为要对标
A 股「增减持」新建接口，实为高管**名录**且 `equity.query_executives` 早就存在、
script 侧本就按 `quote.market(sym)` 分市场；唯一误拦是 `corp.equity` 域级
`markets: [cn]`。修法=函数级覆盖 `[cn, hk, us]`（1 行）。live 实测 00700：22 行、
马化腾/执行董事/薪酬 4853.2 万、52 EC。yaml 补港股口径注记（HK=董事及最高行政
人员 ≠ A 股董监高；nationality/hold_num 在 hk 源缺失返空非 0）。

**owid 项结论（不做）**：调研确认**生产零数据**（airflow 文档三处明示「生产库还没有
跑过目录同步，带这段逻辑的 winmale 还没部署」，全仓无 `owid.LIST.*` 生产数字），
且 12.7% 指标不可再分发、最新观测年中位 2022。按「定义存在≠数据在」判据，
本轮不立项（重开前置=先跑生产目录同步 + 首次 ingest + StatsCheck + registry 登记）。

**M 批 函数级 when_to_use/boundary（已上线，`739f15e`）**：元数据面对标 P0 落地。
`domain.schema.json` 的 `$defs.function` 加两键（`when_to_use` array minItems 1 /
`boundary` string）；**必须先扩 schema**——`additionalProperties: false`（:248）
会直接拒未登记键。四消费方：`gen_api_docs` 三处（fields.json 函数条目 /
api_pack entry / API.md「适用场景」+「边界」块）+ `gen_llms` notes digest
（boundary 一行摘要）。**落键策略=只在有值时落键**（未填接口零噪音，老档结构不变）。
INTERFACE_SPEC §5.3 目录 YAML 字段表补两行（含「勿与 notes 混写」纪律）。

**首批 9 接口**（按生产 30 天调用量 Top 选）：`kline.snapshot` / `kline.query_bars` /
`kline.query_at_anchor` / `moneyflow.query_bars` / `notice.query_find` /
`bonus.snapshot` / `indices.trend` / `indices.valuation` / `cbond.kline_window`。

**M-2 续填 9 接口（2026-12-04）**：`kline.query_last_live`（21.1 万/30 天，全站第一，
首批漏填）/ `kline.query_last_live_many` / `kline.query_min1_live` / `kline.query_min_bars` /
`kline.query_min1_live_meta` / `equity.query_institution_detail` / `estimates.query_forecast` /
`notice.query_by_symbol` / `cbond.call_hits`。**至此生产 Top-20 全覆盖**（唯一缺口
`quote.market` 不在目录，XS 直调名无法注册）。3 条 flow 式条目（institution_detail /
forecast / call_hits）已改块式。llms-full 505,064→509,564 B（+4.5KB，预算 520,000）。

**M 批质量复核（2026-12-04，新增门禁）**：新增 `tests/test_catalog_refs.py`——扫描全部
域函数 notes/boundary/when_to_use 里的 `cli.<ns>.<method>` 引用（41 处）并逐个校验
门面可达。**抓到 1 处真错**：`notice.query_find` 的 boundary 引用不存在的
`cli.notice.by_symbol`（应为 `cli.notice.list`）——该缺陷单测与站点均拦不住，
是「文案方法名」类缺陷的第一个机器化守卫；另把 2 处目录式名归一为门面名
（`notice.query_recent`→`notice.recent`、`kline.query_bars`→`kline.bars`）。
**另修 2 处事实误述**（逐句对照代码/notes 抓出）：`kline.snapshot` 原写「盘中实时
逐笔用 cli.kline.live」——live 只是最新报价快照、无逐笔，已改为「盘中最新价
（单票单次快照，非逐笔）」；`equity.query_institution_detail` 域级 `markets: [cn]`，
boundary 补「仅 A 股」防港美股误用。其余 16 个已填接口的问法/边界与代码逐项对照无异议。
**登记（非缺陷）**：`kline.query_at_anchor` 与 `bonus.snapshot` 已填元数据但不在
FRIENDLY_INDEX，站点 API.md 不渲染其场景块（主站要上图需另批把它们加入门面索引，
属接口暴露面变更）。

**预算实测修正**：原计划「问法不进 llms-full」以省预算——**实测不可行**，
llms-full 内联 API.md 全文，问法随 API.md 一起进入。好在增量极小
（501,598→505,033 B，+3.4KB，预算 520,000 余 15KB），故两字段一并进入
（对 Agent 更有用）。测试 `test_when_to_use.py` 锁死预算断言。

**遗留（M 批长尾）**：其余 241 个目录函数（259−18）未填；按「新接口必填 +
存量按用量」执行，不批量填（全量需把 llms 预算提到约 600KB + 大量内容工作）。
`quote.market` 不在目录（生产日志里的 XS 直调名），Top 清单里这条无法注册，已从选型中剔除；
P1 候选=`available_at`（跨仓 STATS_CHECKS）与股息率日频族。

## 2026-12-04 N+3 探针结论（三项：上游权限 + 本端落库）

> 口径：上游 token 源只读请求 7 次（凭证自 `.env_prd`，不回显；less.storage 本机
> 上游 SDK 1.4.29）+ 生产 Mongo 集合盘点。零写入、零 wmshare EC。**用户已授权本次外部调用**。

| 项 | 本端落库 | 源侧权限 / 数据 | 结论 |
|---|---|---|---|
| 指数每日基本面 `index_dailybasic`（W2-4） | 无（指数原始档仅成分日快照；估值原始档仅个股） | **有权限**：000300.SH 2016-01-04~2026-12-04 共 2,653 行；字段=total/float_mv、total/float/free_share、turnover_rate(_f)、pe、pe_ttm、pb，**不含 dv_ratio/dv_ttm** | **不新增接口**：现有 `index.valuation` 已覆盖 d/pe/pb；**「股息率无历史」是源侧硬边界**（该接口本身不返回股息率），不是本端欠账。重开条件=源侧加 dv 字段 |
| 龙虎榜席位 `top_inst`（W3-1） | ~~无~~ **已立项交付（2026-12-05 v3 计划 A4 翻案）**：airflow 采集（`cn_top_inst`，initial 2012-01-04 回补）+清洗+script `toplist.seats_*` 读面全部已推，待部署激活 | **有权限**：2026-12-03 单日 **850 行**；字段=exalter/side/buy/buy_rate/sell/sell_rate/net_buy/reason | ~~维持不做~~ → **已交付待部署**：SDK 门面（`cli.toplist.seats_by_date/seats_by_symbol`）在首采回补验证后交付 |
| 机构调研 `stk_surv`（W3-2） | 无（`survey_responses` 是用户问卷，无关） | **有权限**：2026-12-03 单日 65 行；平安银行 2025-01~2026-12 共 10 条；字段=surv_date/fund_visitors/rece_place/rece_mode/rece_org/org_type/comp_rece | **候选登记（P2）**：数据量小、字段清晰；前置=采集链 + 覆盖度核实（600519 在 2026 年窗口 0 条，覆盖不均，不能承诺全票） |

**后续**：三项均无「本端改一行就能上」的接口；W3-1/W3-2 若要落地都是四层整链项目，
需单独立项。探针脚本未入库（一次性）。

## 2026-12-04 门面索引批：`kline.at_anchor` / `dividend.snapshot` 进 FRIENDLY_INDEX

上一段登记的「不进站点登记」两项已闭环：两个目录函数原有经属性直达的调用面
（`cli.kline.query_at_anchor` / `cli.dividend.snapshot`）但无显式门面、不进
FRIENDLY_INDEX，API.md/api_pack/站点不渲染。本批补齐（核心接口 219→221）：

- 新增显式薄封装 `KlineApi.at_anchor`（n/anchor_date/_raw/_fields，date 升序，
  n>1000 显式拒绝）与 `DividendApi.snapshot`（MAP 19 字段）；FRIENDLY_INDEX 各 +1 行。
- 成本实测档（live 探针，600519/000001，2026-12-04）：`at_anchor` 冷读 ≈50 EC/根
  （120 根 5,795、5 根 253）、memo 热 ≈238/页；`dividend.snapshot` memo 热 173~278 EC、
  首算冷 ≈2,155 EC（按票缓存）。
- `test_when_to_use.py` 的 api_pack 断言由「数量比对」收紧为**精确名比对**
  （`FILLED_FACADE | {cbond.bars, moneyflow.last}`）——此前「17==17」的数量巧合
  掩盖了这两行实际缺登记（api_pack 里顶名的是同底层双门面 cbond.bars/moneyflow.last）。
- live 冒烟 +2 用例；replay 垫片按 live 签名自动镜像，零改动；计数级联
  README/GUIDE/docs/README/AI/SKILL/QUICKSTART_EN 219→221、242→244。

## 上游新增收编：`board.highlow` 完成（2026-12-04 两批接力）

上游 script 当日推进（b721aafb→d9554116+）：brief_facts 扩展、equity 国家队
快照（已随 corp.equity.yaml 先行收编）、board.highlow 60 日新高/新低截面。

- **board.highlow 已收编**（4.16.0，同日批）：完整收编模板走完——目录 yaml
  1.3.0 → `BoardApi.highlow` + FRIENDLY_INDEX 221→222 → 成本实测 ≈1.9k EC/页
  → live 冒烟 +1 → 实拍样本 241/241 → 计数级联 8 处 → MCP `highlow`/
  `highlow_low` 双 action。锚点一并前移（upstream_rev → d3d7ca74），
  inventory/metrics/taxonomy 三份生成物随本批再生。
- **52 周（一年）新高/新低 → 已以 240 日窗口收编**（2026-12-05，wmshare 4.18.0）：
  放开 4 档窗口 hi20/lo20/hi60/lo60/hi90/lo90/hi240/lo240；240 交易日 ≈ 一年，
  新增 `$PRICE_POSITION_240_LAST`（leftover_rest 逐日 EOD 刷新，带「满 240 根」
  count 门闩——不足 240 根自动落榜，不拿短窗凑）。250 日/52 周口径仍不提供：
  `hi52w/lo52w` 继续 `UsageError(code="params")`，240≠250 不冒充。
- **position 值类型抖动（P3，2026-12-05 已修）**：上游索引行值偶发把 0 写成
  字符串 `"0"`；已在 `sys/board/highlow.xs` 出行时 `FLOAT()` 归一（nil 保 nil），
  下游不再需要 `pd.to_numeric` 自保。

## 2026-12-05 接口收尾批：moneyflow×2 + dividend×2 门面 + 1 补档（222→226）

「还有哪些接口要新增」盘点（2026-12-05，上游 4f09656d 时点）的落地批。真实缺口
比初盘的「~20 个候选」大幅收敛——期货 4 个 helper 是设计性 internal、futures.query_bars
与 valuation.daily_basic(_multi) 三件套本就齐全：

- **+4 门面行**：`MoneyflowApi.valid`（moneyflow.query_valid，过滤空行同族口径）、
  `MoneyflowApi.net_mf`（moneyflow.snapshot_net_mf，主力净流入标量）、
  `DividendApi.rating_all`（income.rating_all，全量收息榜）、
  `DividendApi.decomp_one`（income.decomp_one，单票拆解原生 MAP）。后两者此前受
  「dividend ns→bonus 域」映射限制**连属性直达都没有**（只能 `cli.call` 逃生口）。
- **成本实测档 5 面（2026-12-05 生产 probe）**：`valid` 396@20 行 / 2,096@120 行
  （≈17.5 EC/行线性）；`net_mf` 固定 16 EC；`rating_all` grade=strong 267 行 160k /
  无过滤全量 1,687 行**触单次 1M 封顶**（append ≈600 EC/行 主导，过滤只省 append
  不省扫描）；`decomp_one` 热 ≈3.5 万/票、冷首查尖刺实测 600900(3y) 208k、
  600519(10y) 720k——`income.decomp*` 共享档上界由 ~20 万放宽至 72 万；
  `index.members_history` 固定整表读 54,994 EC（1 个月与 12 个月窗口同价）。
- **顺带修复**：`cost_estimate("moneyflow.last")` 别名原指向 `moneyflow.query_last`
  （上游单 MAP 缺陷口径、无档）与实现（query_bars limit=1）脱节——改为专属 1 行档，
  并从 `_COST_NONE_DEBT` 摘除 `moneyflow.last` / `index.members_history`（123→121）。
- **预算上调**（提交内明示）：api_pack 1.50M→1.52M（实测 1,505,683B）、
  llms-full 520K→525K（实测 524,711B，硬顶 530K 内）。
- 计数级联：核心接口 222→226、friendly API 245→249（README 内层「217 登记」
  陈旧值一并修为 226）；FILLED 20→24 / FILLED_FACADE 19→23；live 冒烟 +4。

### 同日销案（盘点结论，不再重开除非条件变化）

| 项 | 结论 |
|---|---|
| `quote.market`（生产 Top-20 唯一「漏项」） | **销案**：引擎 builtin 纯函数（symbol→市场代码，零 EC，builtin-symbols.json），不是接口、不进目录 |
| `brief_facts` 指数估值块（eac49b5b） | **销案**：App 页渲染块（web_echo/v2market/brief_facts.xs），数据与 SDK 已有 invest-rating 读面同源（同一 memo 缓存 m_invest_rating:v4），无需新开接口 |
| `holder_national_team.xs` | **受阻登记**：web_echo App 页通道脚本（ARGS symbol/limit_periods，读 alt.bssaa `cn.freeholder.LIST`，国家队判定 HOLDER_NEWTYPE=="国家队"），不在提取宇宙——SDK 收编需上游先目录化（sys 域 + xs:catalog 注解），重开=上游入册 inventory |
| futures.receipts_latest/receipts_months/holding_dates/settle_dates | **维持 internal**：目录显式 `internal: true`（属性直达设计性拦截），公开化需先摘 internal 并立项，当前无需求 |
| moneyflow.query_bars_anchor | **维持现状**：已是 bars 区间分页底层切片（有 anchor_page 如实 None 档），公开化与 kline.at_anchor 重复 |
| moneyflow.query_last | **维持门面绕开**：上游返回单条 MAP、XS normalizer 只吃数组，SDK 以 ServerError 透出（yaml:114 注记）；本批仅修 cost 别名脱节 |
| income score 族原语（dividend_score/gate/grade_of/score/score_explain/diag_fields/floor_explain） | **维持不登记**：评分构件（L1 公开只读），承载在 rating/diagnose 组合面内 |

### 合流与销账补记（2026-12-05 下午）

本批与并发会话的 内部报表域 ops 批（4.17.0）同日交付：工作区在飞改动被并发会话整批
合流入 70cd30b（「并合流接口收尾批」——计数 226→228 由 ops 批续推，gen 预算再上调
至 api_pack 1.6M / llms 532K+硬顶 535K）。

**moneyflow.valid 字段债务已销账（KNOWN_MISMATCH 2→1）**：上游引擎内建
`moneyflow.query_valid` 返回原始 store Units（五档净额嵌 props、忽略 `_raw` 下行；
`sys/moneyflow/query.xs` 的 CONFT 规范化版被内建遮蔽是死代码，生产与 test 网关
同形实证）——首拍样本因此是 36 列原始行、与声明的 bars 同族 6 字段对不上。处置：
门面客户端投影（`props.trade_date`→`date`、`net_mf_amount`→`net_mf`、买卖额差→
四档净额，与 query_bars 同日行**逐值一致**对拍），`_raw=True` 保留原始行逃生口；
`--reshoot moneyflow.valid` 定向重拍自证（226 EC），字段双向对账恢复 EXACT。

## 2026-12-05 内部报表域 剩余 7 面结案：statement* 暂缓 + 附注面已被组合面承载

盘点的最后 7 个 内部报表域 面逐面评估完毕，本轮 **0 个新增**，FRIENDLY 维持 228：

| 面 | 结论 | 依据 |
|---|---|---|
| 内部报表域.statement / statement_years / statement_compare / statement_tree | **暂缓**（歧义未解前不出） | 与 `cli.statements` 三加一「同名异源」：内部报表域 读年报深研库（A 股、Q4 年轴），三加一读 fin_* 宽表（cn/hk/us、季度粒度）——同名「利润表」两套数据源两种覆盖，并列会让人误以为可互换。解歧义要件：命名区分（如独立 extract 线）+ 文档双口径声明，解后再评估 |
| 内部报表域.note_index / notes_for | **不新增** | 已由组合面 `cli.statements.notes_index` / `notes` 承载；`notes` 还认科目中文名、归一 `found` 语义（直连原始门面是倒退） |
| 内部报表域.note_stmt_values | **不新增** | yaml 自注「勿与三表混用」：附注提取车道重建值，定位内部对拍轨，正式数值结论以三表宽表为准 |

- **原则更新**：「内部报表域是内部命名空间」不再作为拒绝理由（附注三面 / ops 两面的
  先例已经放出）；判据统一为**用户面价值增量**。按此判据，3 个附注面是「已有更好
  的承载、重复暴露为负」，4 个 statement* 是「歧义未解、暂缓」。
- **母公司口径产品调研（同日，主站前端）**：主站专业版三报表页**只出合并口径**——
  页头为静态「合并报表」标签，测试锁死无母公司切换 / 并排 / 差异视图；取数走独立
  脚本线（read.xs + schema.xs 的 $ 指标 + 静态树），不经过 内部报表域.statement*——
  statement* 仅出现在 XS 编辑器补全符号表、产品代码零调用（statement_years 仅
  员工页脚本间接使用）。产品编辑口径明写「母公司报表不看，看合并归母净利润」。
  全站唯一把合并 / 母公司 / 差额 / 差额占比摆成表的，是上游「年报提取」XS 脚本线
  的五列表（合并(亿) / 母公司(亿) / 差额(亿) / 差额占合并%），前端零消费。
- **未来若解歧义后暴露母公司口径**：形态参照应是上面五列表（组合面单方法：
  科目 / 合并 / 母公司 / 差额 / 差额占比），而不是把 statement* 目录门面并列
  放出来。本段结论供下次重开时直接引用，不必重跑调研。

## 文档结构化清欠（2026-12-05 规范批遗留，audit_doc_structure 追踪）

- **LOST-TAIL 39 个**：docstring `:param` 字段区后无空行分隔的收尾段仍被丢弃
  （`audit_doc_structure` LOST-TAIL 清单）——修法=补空行（机械）或迁 notes；
  误伤风险点：`:param` 续行会被误判为尾段，逐个手工过。
- **LONG-INTRO 32 个**：单段 >200 字的混排 intro（kline.bars/screener.query/
  kline.snapshot 等）——按「概述短段化、细节进 when_to_use/boundary」拆写。
- ~~fund.statements/fund.estimates 6 条~~：冲突让位后已随组三补齐（现无缺料源接口）。
- 两项均为软规范（audit 报告不拦门禁）；结构规范（when_to_use/boundary/options）
  已翻硬（validate_doc_spec 挂 AGENTS 门禁清单 + ci.yml gates）。

## `statements` 经营分部合集读面（未收编）

- ~~segments.collection 两源合集~~ **已于 4.34.0 收编**：`cli.segments.collection`
  门面 + fund.segments.yaml 合同（v1.4.0；BACKLOG 原记 statements.collection
  系笔误——目录 ns 语义归 segments）。EC 实测 600519=10,696/样本 10,631
  （2026-12-11，中耗档，成本模型实测档已入 _cost_models）。上游无 memo 缓存、
  逐行 append——上游优化候选（物化两件套），登记不阻塞。
- **储量域 601088/601899 单位污染修复**（上游提取链 clean-1.12/engine v1.2）
  生产装配进行中；锚值落库后同步本清单与 LIMITS 残余挂账销账。
- 储量域 601088/601899 单位污染修复（上游提取链 clean-1.12/engine v1.2）
  生产装配进行中；锚值落库后同步本清单与 LIMITS 残余挂账销账。

## 2026-12-11 接口扩充调研：七候选结论与立项处置

> 背景：外部对标七候选（机构调研纪要 / 产业链量价 / 基金持仓明细 / 附注明细 /
> ESG / 一致预期明细 / 股份冻结）跨仓取证（采集仓 + 调度仓 + 本仓三路探索）后，
> 用户拍板处置：**基金持仓 G2 收口先行（4.33.0 已交付）**；调研纪要只登记评估
> 另批立项；产业链转「已采集量价族暴露」另批；P1 按下述结论处置。
> 需求证据 = 生产调用日志 30 天聚合（2026-11-11~12-11，1,848,750 次函数调用 /
> 1,465 个函数，本机只读 mongosh 聚合，已清理凭证痕迹）。

### ③ 基金持仓明细——G2 已交付（4.33.0），G1 立项书（另批未排期）

- **已覆盖盘点（本批前）**：ETF 季报 top10 持仓=`cli.etf.portfolio`（latest+series，
  底层 `skhub.etf_build` 30 天 388 次）；个股×机构明细=`cli.equity.query_institution_detail`
  （**30 天 6,386 次、全站 TOP23**——高频面）。
- **G2 缺口实锤与收口**：该面此前投影丢基金维度（上游行函数 7 键无基金码/占净值比，
  目录注解还是过期的 5 键）。4.33.0 起行新增 `fund_code`/`netvalue_ratio`
  （仅基金行有值；fund_code 非空 ⇔ org_type=01，600900/600519/300750 三票 raw 实测）。
  netvalue_ratio 源为百分数（"1.33"=1.33%），SDK 归一小数。**口径边界（boundary 已声明）**：
  该面只覆盖进入前十大股东名单的基金行，不是全市场基金持仓映射——这是 G1 才能解的。
- **G1 立项书：全市场开放式公募（非 ETF）逐基金持仓明细**：
  - 源：头部基金代销平台 F10 持仓端点家族——同族资产配置端点已在本平台 ETF 采集
    DAG（`etf_fund_data.py`）稳定运行多年，限频/风控已知，授权风险低。
  - 挂靠：现有 ETF 基金数据 DAG 族扩展持仓腿（周更）或独立 @quarterly 任务。
  - 回补：季频披露，≈16 季起步；**必须按报告期参数分季拉取**（上游同族采集实证：
    不带 period 全量拉会被行数上限截断）。
  - 量级：≈1.1 万只公募 × 季 × 前十大持仓行；EC 成本**需 probe 后再定**
    （禁拍脑袋写成本模型——AGENTS 防坑 9）。
  - 边界：季报只披露前十大（披露制度边界）；基金半年报/年报全量持仓是
    PDF 结构化另一条链路，不在本立项。
  - 立项判据：①数据可得性已实证（同族端点在用）②分析动线明确
    （选基/持仓穿透/被动覆盖度）③无双暴露（ETF 已有、公募无）。
  - 判读：**排 ①调研纪要之前**（数据源已知、链路模板现成、ROI 可预期）。

### ① 机构调研纪要——评估结论（本批只登记，采集链另批）

- **上游现状**：零采集（全仓无采集器/集合/DAG；三处易误报已澄清：
  `sys/ops/survey.xs`=用户运营问卷、`$ORG_IR_WEB`=投关 URL 映射、
  research_focus 战法=研报覆盖数）。
- **源侧两案**（对拍后取覆盖厚者）：

  | 案 | 权限 | 覆盖 | 备注 |
  |---|---|---|---|
  | 上游 token 源 `stk_surv`（12-04 W3-2 已探针） | 有权限，单日 65 行 | 平安银行 2 年 10 条；600519 2026 窗口 0 条 | 覆盖不均，不能承诺全票 |
  | 行情终端 datacenter 调研端点（明细+统计两口径） | 未探针 | 字段齐 | 本平台已有同站 spider 家族先例（机构持仓/盈利预测均在采），接入成本低 |

- **排期建议**：G1 之后；采集前先做 600519/600900/300750 三票两源覆盖度探针。
  本仓候选登记仍在上方 12-04 N+3 条目（P2）。**ESG/冻结级别的需求证据出现前，
  不提前排期**。

### ② 产业链量价——无授权源，转「已采集量价族暴露」另批

- **结论**：专业产业链数据商（化工品价格库类）无授权，自建无源；上游也无
  「产业链」专项集（全仓无 chain/开工率专项采集器，唯一开工率命中是研报
  产能表格的 PDF 解析角色词）。
- **但上游已落库大量行业量价族**（多数未进本仓目录）：家电产销月度两源
  （产销口径+零售推总口径，互斥禁加总）、27 省电网代购电价、煤炭现货价、
  农产品批发价日报、生鲜乳周价、名酒一批价、新能源车产销、光伏新增装机、
  快递业务量、运价指数、交易所仓单日报、海关贸易镜像 10+ 族、USGS 矿产 8 族。
- **转性结论**：这是「已有资产的暴露产品化」不是「新增采集」。按用户圈定的
  行业范围（家电/电力/煤炭/农业/白酒/新能源车/光伏/快递中选）做
  「行业 → 量价指标」目录面映射。范围未圈定前不开工。

### P1 四项处置（需求证据：30 天生产调用量）

| 候选 | 30 天调用证据 | 处置 |
|---|---|---|
| 一致预期明细 | `estimates.query_forecast` **6,908 次**（TOP22）；逐券商明细 `query_forecast_detail` 仅 28 次、评级统计 39 次 | **销账**：汇总与明细两面均已覆盖且汇总面高频在用；唯一真缺口=目标价，A股腿源侧无此字段（仅港股链路有）——源侧硬边界不立项 |
| ④附注明细 | `rptdom.note_index` 119 / `notes_for` 108 / `note_stmt_values` 6 | **维持排 P0 后**：已三形态暴露（附注三函数 + statements.notes/notes_index/policies + 科目码目录），有真实但温和的用量；剩余工作=下游 26 域白名单中 **11 个 notes.\* 域**扩展评估（2026-12-11 OPS_TBL 实数，原记 10 系笔误；注册表共 57 notes 域）+ units/ranges/checks 合同化——**合同化已 4.34.0 落**（动态列单位随 columns 运行时自描述=契约本体，静态 field_units/checks 不适用系记录过的设计决定；executives remuneration=万元特例已显式声明进 fund.statements.yaml notes） |
| ESG | 无接口无调用 | **挂起**：上游无评分源（仅年报 ESG 章节表级原文 + ESG 主题指数行情 + 碳价序列）；重开条件=工单/群反馈点名或授权落地 |
| 股份冻结 | 无接口无调用 | **挂起**：上游零采集；原料在公告流（标题正则可抽冻结事件，day_events 打标已有同款先例）或质押域相邻扩展；重开条件同上 |

### 「容易增加」盘点（2026-12-11 三代理三仓实证；用户拍板：零采集补口批已随 4.34.0 落，其余登记待排）

**已随 4.34.0 落地**：电价 14 省代购价码（BJ/GS/GX/GZ/HA/HN/HL/JL/JS/NX/QH/SH/XJ/ZJ_PX_AGENCY，
山东 sd/云南 yn 采集配置在册但**清洗档未落库**——xs --remote store.get 实证 nil，数据到位后补注册）；
CCTD 动力煤现货 $CCTD_SPOT（5500K 元/吨日频；fut_settle 语义未证不上码）；农产品批发价日报
$PFSC_* 13 码（农业农村部口径，元/公斤日频）；segments.collection 收编（见上节）；
notes 白名单 11 域合同化落点声明（executives 万元特例显式化）。

**剔除与实证归因**：
- **postalupu 万国邮联**：airflow 配置在册但 `cn.postalupu.LIST.global` 生产库 **0 文档**
  （mongosh 实证）——limitlist「采集配置≠实有数据」同款；重开条件=采集验证回补。
- **sw.metric_* 四面**（Dream 99c45fe3 行业指标历史库）：维持 DEFERRED，硬前置=**上游回填未执行**
  （现库仅 ~30 天，2026-10-29 起，API 文档宣称 2016 起不实）；selector.store 授权疑漏抄已被
  上游 4ea1930f 修复；回填后按 catalog→cross→series→series_many 专批收编。
- **alert.xs 企微告警 5 函数 / KlineLiveFetch*+MoneyflowLiveFetchLast 4 函数**：无 xs:catalog
  注解→不进 inventory→DEFERRED/INTERNAL_HELPERS 两账本 stale 语义强制 ⊆ inventory，
  **登记即红**；门禁对其天然不可见、无账面缺口，维持现状（若上游补注解再走三选一）。
- **pdf_doc.locate_multi**：维持 DEFERRED；同族 locate 已判 internal，大概率跟随 internal 一行迁移。

**T1 模板收编池**（读链模板同形、每面≈一对 query/fmt+域条目+EC 实测）：

**已随 4.35.0 落地**：intel LIST 族「名单面 + 时序面」——`macro.intel_list(family)` 与
`macro.intel_series(family, name, metric, n)`，覆盖 4 个在更新族（avc/chinaiol/nevm/cpcatop），
长表窄 schema（`family/period/name/metric/metric_value/unit`）。**死源两族不暴露**：
nevw（自 2025-09 停发）、phone_share（自 2026-09 停发），DAG 已 pause；旧点查接口保留历史末档。

**moneyflow 7 变体实为「5 个已被覆盖 + 2 个真缺口」**（4.35.0 开工实证推翻原盘点）：
- 已被覆盖：`moneyflowhsgt`→`cli.moneyflow.hsgt`（raw 直读）、`moneyflowmktdc`→
  `cli.moneyflow.market`、`moneyflowcntths/indths/inddc`→`board.moneyflow(src=ths_concept/
  ths_industry/dc)`（同一份 raw 表）。原记「7 变体零读面」不实。
- 真缺口 = **个股 THS / DC 两族**（`cn.moneyflowths.PROPS` / `cn.moneyflowdc.PROPS` 在库、
  字段集比现有 `moneyflow.bars` 口径多占比/涨跌幅/5 日净额）。但与 `moneyflow.bars` 是
  **同能力备选口径**（§1.5 双暴露禁令）——**用户 2026-12-11 裁决：本批不做，登记待需求证据**。
  重开条件 = 用户点名要 THS/DC 口径（如需要 `buy_lg_amount_rate` 分档占比）或工单证据。

**thbj 同行比较 4 族：数据层结构性缺陷，全部出批（4.35.0 开工实证）**

四族（czfx 成长性 / dbfx 杜邦 / gzbj 估值 / scbx 市场表现）的**采集清洗链路有同源缺陷**：
`airflow/bssaa/config.py` 四族均配 `"value_type": ValueType.PROPS`，而
`mongo_utils.load_data_to_mongo` 的 V1 upsert 键是
`statement.symbol + statement.sampling + statement.annual`。上游这几个 API **一次返回多行**，
清洗时每行生成同键文档 → `$set` 后写覆盖前写 → **只剩最后一行**。

实测证据（2026-12-11 `xs --remote` 打生产库）：

| 族 | 实测 `SECURITY_CODE`（应为本票码） | 结论 |
|---|---|---|
| czfx 成长性 | 600519→`行业平均`；000333/000858/300750/600900/601318→`行业中值` | 本票行丢失 |
| dbfx 杜邦 | 600519→`行业中值`；600900→`行业平均` | 本票行丢失 |
| gzbj 估值 | 000858/600519/600900→`行业平均` | 本票行丢失 |
| scbx 市场表现 | 600519→`600519`（贵州茅台） | 本票行在，但见下 |

- **czfx/dbfx/gzbj**：源端 `sortColumns=PAIMING` 升序，`PAIMING=null` 的行业聚合行排最后
  → 最后写入 → 存活。**本票的同行比较数据（含 `PAIMING` 排名）在数据层就不存在**。
- **scbx**：每交易日上游返回 4 档 `TIME_TYPE` 窗口涨跌幅（1=近1日、2/3/4=更长窗口），
  清洗后**只剩 1 档**且档位随日期漂移（近 40 期=1、9-11 月=2、7-9 月=3、更早=4）——
  用户拿到的 `changerate` 在不同日期可能是「近1日」也可能是「某长窗口」，**口径不可解释**。

**修复路径（跨采集仓，另批）**：
1. `airflow/bssaa/config.py` 四族改 `ValueType.LIST`（单 symbol 一条 LIST 文档装多行）；
2. **全量重采回补**（czfx/dbfx/gzbj 季频、scbx 日频）——采集层改动 + 生产写，需单独确认；
3. 回补验证后按 T1 模板收编为 `equity.peer_growth/dupont/valuation/market` 四面
   （行内含 `PAIMING` 排名 + `TOTAL_COUNT` 样本数，正是专业版复盘点名的「同业对比」缺口）。

**T2 中成本池**：textgov 官方文本（text 模块模板）、jd_liquor 京东白酒零售指数、xingtun 鑫椤锂电、
msy 钛媒体 TMT 周报、futures_basic 合约元数据（乘数/保证金，deriv 域自然补充）、
statements.ops 多票变体（行业普查场景，EC 按票计价需先 probe）。

**T3 大体量/待圈定池**：海关镜像+comtrade 13 族（数据被指标链验证可用，需从 assets 海关镜像
移植归一化成 sys 读模块）、USGS 矿产 8 族、碳价 CEA/到岸价 CLD（ESG 重开切入点）——
量价行业范围仍待用户圈定后一并评估。
