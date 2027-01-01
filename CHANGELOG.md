# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

> 兼容政策：见 [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)——破坏性变更只能在
> MAJOR；弃用至少保留 1 个 MINOR，并在 `Deprecated` 段登记替代写法与移除版本。
> 升级前请扫一眼 Removed / Changed / Deprecated 段。

## [Unreleased]

## [4.66.4] - 2027-01-01

English canonical user-facing surfaces for global developers (error codes, status and return shapes unchanged).

### Changed

- **English runtime messages**: SDK exceptions/guidance, credential/configuration errors, auth/quota/rate-limit/validation
  messages, CLI output and `wmshare-mcp` setup/doctor/status hints are now English canonical.
- **English MCP surface**: all FastMCP tool descriptions, parameter field descriptions, resources and prompts are English.
- **CLI single-key setup**: top-level `wmshare setup` accepts `--api-key` / `--api-key-stdin` (mutually exclusive with
  `--client-id` / `--client-secret` / `--client-secret-stdin`).

### Docs

- Added `README.en.md`, `docs/MCP_EN.md`, `docs/ERRORS_EN.md`; updated `docs/QUICKSTART_EN.md` with single API key and
  hosted MCP setup.

## [4.66.3] - 2027-01-01

单 Key v2 认证（API Key v2）：一个不可读随机 key 即可鉴权，SDK / MCP / 直调 HTTP 全链路支持；旧版
`client_id` + `client_secret` 双 Key 完全兼容（同存时单 Key 优先）。

### Added

- **API Key v2 单 Key 认证**：`Client(api_key=...)` 与环境变量 `WMSHARE_API_KEY`（凭证文件同键）；OAuth 换票走
  `POST /v1/oauth/token` 的 `grant_type=api_key`（双 Key 仍走 `client_credentials`）；HTTP 直调可用
  `X-API-Key` 专用头。`Client.from_env()` 优先级：显式参数 > `WMSHARE_API_KEY`（环境变量 > 凭证文件）>
  `WMSHARE_CLIENT_ID` + `WMSHARE_CLIENT_SECRET`（环境变量 > 凭证文件）> 免注册回落；新增 `Client.auth_source`
  （`api_key` / `client_pair` / `access_token` / `public_pool`）。单 Key 与双 Key 混用、`_public_pool` 与凭证
  混用均在构造期报 `UsageError(code="config")`。
- **`wmshare-mcp` 单 Key 支持**：`wmshare-mcp setup --api-key-stdin`（或 `--api-key`），与
  `--client-id/--client-secret/--client-secret-stdin` 互斥；写单 Key 时清理旧双 Key 行，反之亦然，其他设置与
  注释保留，凭证文件仍为 0600 原子替换。`credential_status()` / `wmshare-mcp doctor` 新增 `has_api_key`、
  `credential_mode`（`api_key` / `client_pair`）与 `api_key_hint`（仅 `••••` + 末四位，不打印明文）。

### Changed

- 单 Key 的错误文案与获取/轮换指引改为按凭证形态给出（`APIKEY_GUIDANCE`）；密钥脱敏（`_redact` /
  `_safe_detail`）纳入 `api_key`。
- `README.md`、`docs/QUICKSTART_EN.md`、`docs/AI.md` 增补单 Key 用法；`llms.txt` 与 `llms-full.txt` 由
  `tools/gen_llms.py` 重新生成。

## [4.65.0] - 2026-12-31

宏观时序期数上限按频度放开 + 截断语义补全（配套 script `dcf30ed8`）；同版含
`equity.query_buyback_detail` 返回形态归一（MAJOR 级形态变更，见 Changed）。

### Fixed

- **`macro.query` / `macro.spots` 期数上限按频度放开：48 → 日 2000 / 月 600 / 季 240 / 年 120**（script `sys/macro/query.xs` 新增 `macro.spots_max`）：原实现 `if _n > 48 { _n = 48 }` 全局硬顶，日频码被压到 48 期。实测 `$CCTD_SPOT` 库内 **1834 期**（2018-08-13 起），而同一 store 在平台页面按 `macro_win_listbs` 可要 780/1300/2000 期（3y/5y/10y）——属「页面看得到、API 取不出」的口径割裂。**成本定性见下方「成本模型」条**（放开本身不引入回归——原成本模型本就漏算 n 线性项）。
- **`meta.truncated` 现在能区分两类截断**：原判据只有 `periods < n`，当 `n` 恰等于上限时 `periods == n`，「被上限截断」完全不可见——`$CCTD_SPOT` 请求 48 期拿 48 天就是这么被藏住的。服务端新增回传 `requested`/`cap`，SDK 据此分两路：超上限 → `meta.truncated=true` + `meta.cap`；数据不足 → 原 note。
- **两类截断可同时发生**（2026-12-31 生产实证）：`$CPI` n=700（月频帽 600、库内仅 213 期）实际返回 213 期，旧实现 `if over_cap / elif short` 一命中就短路，note 声称「已按上限返回」——上限是 600 不是 213，用户会按 600 规划下游。现两分支都把**实际返回期数**写进 note，两者同时成立时同时标注（"请求 700 期超过上限 600 期，且库内仅覆盖 213 期——实际返回 213 期"）。
- **成本模型补 n 线性项**（`_cost_models._cost_pre_rows`，2026-12-31 三档 live 实测）：原档位样本参数 n=6，线性项缺失 → `macro.query(n=1834)` 仍估 349~798 EC，而实付 **49,828 EC（低估 62 倍）**。实测拟合 `macro.query ≈ 310 + 27×n`、`macro.spots ≈ 179 + 1×n`——两族单价差 27 倍，差在 `query` 的**逐行 `EXPR(_metric)` 求值**（spots 只有 listbs ≈1 EC/期）。原 CHANGELOG 草稿记的「0.93 EC/期、1834 期 1856 EC」量的是 `macro.spots`，不是用户真正调的 `macro.query`。复跑同价=无 memo 命中，线性项必须显式建模。
- **`Client(max_limit=...)` 显式收紧不再被门面抬升表作废**：`_FACADE_LIMIT_RAISE`（macro 两面 2000）原用 `max(self.max_limit, 抬升值)`，把用户设的 `max_limit=100` 静默抬回 2000（实测该配置下 `macro.query(n=1500)` 被放行）。现抬升**只在 `max_limit` 处于缺省 500 时生效**；用户显式收紧/放宽一律以用户值为准。
- **MCP `macro` 工具 n 上限 100 → 2000**：原写死 100 让 MCP 用户拿不到日频码全史（`$CCTD_SPOT` 1834 期），「SDK 看得到、MCP 取不出」；按频度的更细拒绝交给服务端。
- **`macro.spots` 截断可观测性诚实化**：该面返回裸 `list`（`kind=array`），加 meta 会改返回形态，故**不标注截断**——docstring 与目录 `boundary` 明说「被 cap 截断」与「库里只有这么多」在返回里不可分，要区分请用 `query` 的 `meta.truncated`/`meta.cap`。
- **客户端预检线按门面抬升**（`client._FACADE_LIMIT_RAISE`）：`max_limit` 默认 500 是跨门面通用保险丝，日频 3000 的合法请求会被它先行拦下。`macro.query`/`macro.spots` 登记 3000 作预检线，更细的按频度拒绝交给服务端（它知道该码真实频率）。保险丝本身未拆：超 3000 仍报 `LimitError`。
- **合同同步**：`macro.query`/`macro.spots` 的 `boundary` 与 `n` 参数说明从「1–48」改为按频度上限并明示 `meta.cap`；`docs/API.md`/`llms-full.txt` 等生成物已重烤。

### Changed

- **`cli.equity.query_buyback_detail` 无数据返回 `None`（原 `[]`）**——返回形态统一，破坏性变更登记于 [COMPATIBILITY §4.11](docs/COMPATIBILITY.md)。该面是 `kind: object` 的**单实体快照**，INTERFACE_SPEC 规定其无数据语义为 `None`（不伪装成空壳）；而 4.3.0 为免港股调用方 `len()` 崩加了 `[]` 兜底，使同一函数在 `dict`（有数据）/`list`（无数据）间类型漂移，且与 `cli.call(...)`、目录层一直返回的 `None` 不同形。同库 `kind=object` 公开面**共 62 个**（目录实测），本面是唯一无数据返 `list` 的例外（其余为 `None` 或统一信封）；门禁 `test_object_faces_never_return_list_when_no_data` 按目录自动枚举并断言覆盖率 ≥90%（当前 61/62）。
  **迁移**：`if not rows:` 判空写法不变；若对返回值做了 `len()`/列表推导/`rows[0]`，改为 `d = cli.equity.query_buyback_detail(sym)` + `if d:` + `d["field"]`。有数据分支与 EC 零变化，仅无数据分支（港股全量、A 股无回购明细的标的）受影响。
  **门禁**：新增 `test_object_faces_never_return_list_when_no_data`——按目录自动枚举全部 `kind=object` 面、用「上游恒 null」客户端逐个打穿，无数据返回 list 即红；新增面自动入闸、无白名单。另有 `test_buyback_detail_no_data_is_none_like_cli_call` 锁 friendly/`cli.call`/生成层三入口同形（已反证：还原旧 `[]` 行为时两测试均变红）。

## [4.64.0] - 2026-12-31

回购数据面质量清偿批：返回契约补全 + `lim` 参数收编（两处均为实测发现的缺陷修复）。

### Added

- **`notice.signal_evidence_buyback` / `notice.signal_evidence_reduction` 增 `lim` 参数**（script `8cee19b2`）：两函数内部把 `notice.signal_evidence` 的 `lim` 硬编码为 3，导致窗口内公告被静默截断——2026-12-31 实测 000333 近 3 个月有 5 条回购公告，函数恒只返回 3 条。现签名加 `lim int`（`INT(DEFAULT(lim, 3))` 守卫），默认 3 保持向后兼容。生产验证：`lim=10/50` → 5 条全召回，不传 → 3 条。参数追加在末尾且带默认值，属 MINOR 增量。

### Fixed

- **`equity.query_buyback_detail` 补全返回契约**：L0 侧原为单行式写法，`returns` 与价格三列 `ranges` 均未声明（L1 `fmt_buyback_detail` 早已声明 11 字段），导致 `audit_units` 看不到未声明的价格列。现镜像 L1 补齐 11 字段声明，并新增 `close_price`/`price_low`/`price_high` 的 `[0, 1e6]` 量级界（同域 `close` 口径）。这是 000333 明细价 `13.17~15.09` 与同日收盘 `93.65` 的量级错位长期未被门禁捕获的直接原因。
- **同面返回形态契约明示**：该面绕过 `_out` 收口（保持 2.0 以来历史形态），有数据返回单行 MAP、无数据返回空数组 `[]`。行为不变，note 写明调用方须先判类型。
- **同面 `price_*` 口径定性**：源端 `HGZDJ`/`HGZGJ`/`SPJ` 原值直通，SDK 不做换算。000333 明细价反算均价 13.84 在该票近 5 年任何交易日均不存在（实际区间 40.09~96.60）且当日无除权跳空（`percent=0.34%`），定性为**源端填错**而非复权口径；同批 000002/601318 正常（均价/收盘 0.996/1.005）。note 已给出可疑判据：反算均价 ÷ `close_price` 偏离 >20% 视为存疑，勿直接用于择时分析。

## [4.63.0] - 2026-12-31

### Added
- **宏观能源四码**：`$SANXIA_LEVEL`（三峡坝上水位，米）/ `$SANXIA_OUTFLOW`（三峡出库流量，m³/s）——cjh 时频源、码=日频快照（小时级序列走页面专栏）；`$EIA_WTI`/`$EIA_BRENT`（WTI/Brent 现货价，美元/桶）——EIA bulk 日频。读路径勘误（live 实证）：引擎 store.get「最新档判定」对 period 对象类型族失效（EIA 取到 3 个月旧档、cjh/baijiu 直接 nil）——终版=eia_last（query+显式 period 排序+KEYS 版本缓存含 TITLE）+ sanxia 帧内期序数组（`script 10158bfb`）。inflow 源缺位恒空不上码；JODI 缓上（源=annual CSV 滞后 ~12 个月，上码前置=补 flash 腿）。
- **`indices.valuation` series/current 扩 `total_mv`**（COMPATIBILITY §4.10）：series=**季末 as-of 真实历史**（`SUMS($MV)` 帧内聚合，随季波动）、current=**实时快照**（`$ID_MV_LAST`）；cn 键单位=元，港美键=上市币种原币未折算。初版 series 误用快照码（历史帧恒当前值=假历史）已当会话修除未出发布；暖缓存 schema v2→v4。

### Changed
- **指标目录 catchup 3072→3109**：本地 NAS 脚本树快进（曾落后两周）后 harvest 补齐 12-17~12-31 注册链欠账（33 码）+ 新四码；taxonomy 新增 `macro` 物量桶（水位/流量等宏观物理量）+ 2 内核测试码 allowlist 登记；全库计数级联 18 处 + 基线三处 + 逐码页；llms-full 预算 900K→910K（tools/gen_llms.py 与 test_llms_budget 双边注记）。

## [4.62.1] - 2026-12-30

发布工程修复：v4.62.0 tag 因共享工作区并发提交入树时序，实际打在并发批（usall 护栏）中间态提交 `b9f4fe68` 上——该树 `docs/BACKLOG.md` 含第三方引用触发 release leak gate 红（并发批后续提交已修正）；GitHub tag ruleset 禁删禁改，坏 tag 留原地。本版仅版本级联重烤（SECURITY 表头/server.json/changelog feed），无代码/目录变化，4.62.0 未上 PyPI；syms 会话码拦截批内容与 4.62.0 段所述一致（`d9899a21`，现随本版发布）。

### Fixed

- 版本级联：`__version__` 4.62.1 + SECURITY.md 支持表 4.62.x 线 + server.json + docs/changelog.xml 重烤。

## [4.62.0] - 2026-12-30

syms 会话码本地拦截扩面（R5 scope=index 门卫的姊妹族收口）：外部用户经 `indicator.get("000568", "$ID_PE_TTM_MEDIAN_LAST", with_asof=True)`（wm_pub_02，2026-12-30 10:31）打出服务端 `EVAL_FAILED: undefined variable "syms"` 400——该族公式体自由引用引擎内建会话变量 `syms`，只在行业/指数会话或 `CONOF` 迭代帧绑定，个股会话恒 400 且错误文案泄漏内部变量名。

### Changed

- **syms 会话码个股会话本地拦截（`scope_syms`，0 EC）**：`$ID_PE_TTM_MEDIAN(_LAST)` / `$ID_PB_TTM_MEDIAN(_LAST)` / `$ID_PS_TTM_MEDIAN`（syms_derived MEDIAN 族，三市场共用）+ `$ID_NAME`（EXPR 拼 syms）+ `$SYMS`（裸 syms 变量）共 7 码，`indicator.get` / `indicator.metrics`（含 `with_asof=True` 模板）在出网前抛 `UsageError(code="scope_syms")`，文案指向行业面消费（`cli.sw.valuation` 的 pe/pb/ps/pcf 口径 dict 含 median；限 CN）与 `cat.search` 换个股口径。R5 既有 `scope_index` 行为与文案不变。此前这些调用**从来没有成功路径**（恒服务端 400），本变更为失败形态前置化（行为修正，同 4.58.0 R5 先例）；精确 `except ApiError` 的调用方会改捕 `UsageError`（同根 `WmshareError`）。显式列码而非 scope 判定的原因：`$ID_*` 前缀（scope=industry，525 码）与 SUMS 软 None 族（个股求值返 None 不炸）无法按前缀区分；根治=script 仓 metric 目录加 session 字段（上游协同批）。
- 逐码页 7 页（ID_PE_TTM_MEDIAN* / ID_PB_TTM_MEDIAN* / ID_PS_TTM_MEDIAN / ID_NAME / SYMS）「取数」行不再给必炸的单票示例，改行业面指引（与 SDK 拦截清单同源 `SYMS_SESSION_CODES`，防漂移）。

### Fixed

- taxonomy `$SYMS` scope 错标修正（stock→industry；裸 syms 变量是行业会话码不是个股码，前缀规则判不准，提取器显式覆盖）；industry 525→526 / stock 1848→1847。

## [4.61.1] - 2026-12-30

发布工程修复：v4.61.0 tag 因并发示例提交入树时序，coverage.json 的 fund.valuation markets 落后于域声明修正（[cn]→[cn,hk,us]），CI partial coverage gate 红——本版仅重烤 `docs/coverage.json`，无代码/目录变化，4.61.0 未上 PyPI。

### Fixed

- `docs/coverage.json` 重烤对齐 fund.valuation 域三市场声明。

## [4.61.0] - 2026-12-30

批4 段三收口：EV 股权桥一跳产品面（`valuation.ev_bridge` 组合快照）。

### Added

- **`valuation.ev_bridge` 快照面**（三市场，script `42dec619`/`c99d696c`）：底层为段二统一码 `$EV_MARKET`/`$NET_DEBT`/`$TARGET`/`$LEASE_LIAB`/`$RESTRICTED_CASH`/`$DILUTED_SHARES` 组合 MAP，一跳直出 13 字段（EV/净债务/桥反推每股价值/摊薄股数/租赁负债/受限现金/现价对照）。单位实证=**元非亿**（live mv 1.57e12=茅台市值量级；ev_base 冻结码「(亿)」标签系历史误标，`begin.xs:180` 同款前科——段二 5 码 desc 同步改标 (元)）。币种注记字段 `currency`/`mv_currency`/`price_currency` 区分 hk 混币（mv=HKD 未折算 vs 桥字段=CNY 折算）。缺档=显式 nil 不兜 0（cn/us 受限现金、us 租赁等无源字段随扩行单回填）；无新增缓存层（成本由底层指标 memo 吸收，cn 单票 ≈518 EC 实测）。
- `cli.valuation.ev_bridge` 核心接口（285→286，标准化接口 309→310，底层函数 493→494）；INDICATORS/逐码页/API.md/openapi/llms*/server.json 全链重烤。

## [4.60.1] - 2026-12-29

发布工程修复：v4.60.0 tag 因 GitHub tag ruleset（禁删禁改）钉在 changelog feed 未重烤的提交上，本版仅补 `docs/changelog.xml` 重烤——无任何代码/目录变化，4.60.0 未上 PyPI。

### Fixed

- `docs/changelog.xml` 重烤补齐 4.60.0 段（CI changelog feed drift gate 红转绿）。

## [4.60.0] - 2026-12-29

批4 段二收口：EV 股权桥指标码三市场落地 + 指标目录收割器文案修复。

### Added

- **EV 股权桥指标码 6 个**（三市场，script `a7a83c28`/`8a04531e`）：`$LEASE_LIAB`（租赁负债：cn `$LELB` / hk `$FLLC+$FLLN` / us `$CLOC+$CLON`；三地 `$IBD` 已内含租赁，净债务不另加防双计）、`$RESTRICTED_CASH`（受限现金：hk `$RCCE` 独立报表行；cn 无结构化源显式 nil；us `$RCOC` 恒空真键绑定——cn/us 扩行单在途）、`$DILUTED_SHARES`（摊薄加权股数：us `$HRBN` 直接键；cn/hk 净利/稀释EPS 反推）+ 组合码 `$NET_DEBT`（有息负债−总现金）/ `$EV_MARKET`（市值+少数股东+其他权益工具+净债务）/ `$TARGET`（摊薄每股价值，EV→股权桥反推）。写边界：`$EV`/`$SETL`/`$WACC` 既有链冻结不动；`$EV_MARKET` 与 `$EV` 数值恒等（组成式重述+命名纠偏）。真值锚定 2026-12-29 三市场探针（600519/00700/AAPL），`$TARGET` 桥自检 1257.63 元/364.75 CNY/339.37 USD 与现价吻合；逐码页见 `docs/INDICATORS.md`。

### Fixed

- **23 个指标码目录文案修复**：收割器 `splitCallArgs` 对「括号开头表达式+后缀运算」参数提前断参，`$AMPLITUDE`/`$AVG_*`/`$BIAS_5/10/20/30/60`/`$IO_WEIGHTED`/`$MIN_WEIGHTED`/`$NA_WEIGHTED` 等 desc 从 `/ 2`、`/ $MA_CLOSE_10` 等运算残片恢复正确中文名（值与口径零影响，仅目录文案）。

## [4.59.0] - 2026-12-26

批 A-2 收口：门面时效透出（A2）+ 空表原因扩档（A3）+ option.bars 成对参数契约兑现（D4②）。

### Added

- **门面 DataFrame `.attrs` 时效三键**（A2）：`data_as_of` / `stale_days` / `stale`——此前时效只在 MCP 信封可见，用户拿到停更三月的行情（`O` 最新 bar 停在 2026-03-13）无从判断。判定实现下沉 `wmshare.contract.freshness_of`，与 MCP `meta.data_freshness` 同源（窗口 `WMSHARE_MCP_STALE_DAYS`，默认 7 天）；取不到截止日不写键（不冒充判定结论）。行表截止日取**末行**日期列（升序合同），信封显式键优先——MCP 侧「取首行」语义不变（避免把升序序列首行=最旧点误标 stale，防坑 3）。
- **`empty_reason` 取值扩档**（A3）：`no_data`（默认，原义不变）/ `not_applicable` / `stale` / `fetch_error` 四档，判定函数 `contract.empty_reason_for`（优先级 fetch_error > not_applicable > stale > no_data）。**`not_disclosed`/`zero` 不输出**——需上游信号，客户端猜即伪造归因（FIELD_CONVENTIONS §6.1）。
- `BatchResult`（`cli.call_batch` 面）分支补写 `empty_reason` 与时效三键——此前该分支两者皆无。

### Changed

- `cli.option.bars` **单边 `begin`/`end` 从静默执行改为受控报错**（D4②）：此前只给一端被服务端当开区间执行且读 2,000 行倒筛（单次上限 1,000 行，读放大 2 倍）；目录 `deriv.option.yaml` 自 4.5 起即声明「成对」但两侧都没实现，属契约未兑现。现 SDK 前置 `UsageError(code="range")`（零 EC）+ script `sys/option/query.xs` 同口径 `INT()` 受控报错。影响面：仅单边调用；迁移：补另一端参数或改用 `limit`。

## [4.58.0] - 2026-12-26

服务端数据面修复批：路由批闭环实测与五路只读调研的 10 项处置（6 根治 + 4 声明）+ 治理债收尾。

### Added

- `cat.function()` 投影上游签名 `params`（真源 inventory.json 一直在，合并视图此前丢弃——159 个 L1 条目从此可直接读到形参合同）
- `cat.metric()` 四源合并：metric_taxonomy sidecar（`scope/topic/period/unit_kind/status`）+ units.yaml 台账（`native_unit/base_unit/note`）+ 机器可读锚点 `anchor`（`report_period` / `trade_date` / `sampling_date`）；`valuation.hist_stats` 信封显式 `as_of_semantics="trade_date"`（与 `indicator.get` 财报口径互认）
- 选股防白扫计费：`screener.query` 对「目录有码但选股索引未物化」的码本地拦截（`metric_not_materialized`，0 EC；field_exprs 取不到 fail-open 不阻断）——此形态生产实测一发 45,668 EC 且恒 count=0
- index 会话码门卫：`$INDEX_*` 族在股票会话调用本地拦截（`scope_index`，0 EC；服务端此形态 undefine 400）
- `macro.query` 数据覆盖不足显式标 `meta.truncated` + note（对齐「不静默截断」承诺；配套 script 侧 listbs 根数修复）
- `tools/gen_publish_facts.py` 对外发布事实快照（SkillHub 三卡事实门禁真源；`test_drift` 锁漂移）

### Fixed

- extractor 锚点追平上游（`ec7a9f4b → 4ca56d50`）——pytest 全量 0 红（此前唯一红 = inventory/metrics 漂移）
- `macro.asof` 文案：PROPS 型 store 返 None（配套 script 侧零值投影守卫；修复前 `$TSF_STOCK` 恒返 0）
- 质押成本档位双口径：`equity.query_pledge_summary` 区间放宽至有记录票量级 + 注记（样本为空集票、受缓存浮动，实付以 meta.metering 为准）
- 治理债：R10 表体残留行删除；D1 审计口径对照归档（LIMITS §6 对照段 + unit_audit_summary superseded）；「18 意图 17/18」更新为 18/18（30 条门禁实测绿）；`server.json` drift 断言与 mcp 硬编码版本负向断言进 `test_drift`

### Changed

- INDICATORS 逐码页：index 会话码不再给必炸取数示例（改指指数门面）
- 边界声明：hsgt 南向三列口径疑点（12-26 定性=上游口径变更，替代源立项）与北交所换码三边界进 boundary 与 `coverage.json` known_gaps（6→8 条）
- SKILL 坑位清单新增近名股息码消歧对照（`$BONUS_RATE_TTM_LAST`=股息率/分母市值 vs `$BONUS_TTM_RATE_LAST`=支付率/分母净利，词序反转是刻意设计）

## [4.57.0] - 2026-12-25

### Added

- **AI 路由优化批（整句检索 + 组合面进目录 + 路由门禁）**，来源：裸 SDK vs SKILL
  双路径实测（6 任务轨迹 + 18 意图×4 路由面电池，整句此前 0/18）：
  - `cat.search` 分词升级（`tokenize_for_search`）：整句/复合词中文查询经 CJK
    bigram 兜召回、语料级 IDF 加权排序（不占 coverage，词级精确命中的排序语义
    不变）；18 意图整句命中 0/18 → 18/18（30 条官方电池 12-26 全绿复核）。零命中换词建议
    `cat.search_suggest(query)`；CLI 空结果提示与 MCP `wmshare_search` 空结果
    `meta.hint` 共用（此前 MCP 整句一律 `ok:true,data:[]` 静默空成功）。
  - `cat.search` 新增 `kind="api"` 段：309 个 friendly 门面（含 24 组合面）进
    目录检索——组合面此前对 `cat.*` 全盲（`statements.income` 等最高频接口
    只能靠 MCP api 索引）；门面段与函数段配额混排（函数段独占前半窗，
    门面/科目/指标三段轮询保底，互不挤占）。
  - `cat.function(门面名)` / `cli.call(门面名)` 宽容：`"kline.bars"` 自动解析到
    权威底层 `kline.query_bars`（合同带 `resolved_from`）；真组合面给出
    「请用 `cli.<域>.<方法>()`」处方（此前裸报未知函数）。归一逻辑下沉为
    `api.friendly_underlying`，SDK 与 MCP 共用一张表（消除两套口径漂移）。
  - MCP `search_routes` 分词与目录检索共用（整句 words AND 全零命中时
    bigram IDF 回退）；`_index_underlying` 改消费下沉函数。
  - **路由门禁 `tools/validate_routing.py`**（CI 同步）：R1 结构完备性（309
    门面解析/处方 + 公开函数 cn 非空与全串召回）、R2 意图→路由电池
    （`tests/fixtures/routing_cases.json` 30 条，离线零 EC）、R3 只增不减棘轮
    （`tests/test_routing_gate.py` 基线常量）；AGENTS.md 门禁清单与「新接口
    验收模板」新增**路由同步步**（新接口须补 ≥1 条意图用例 + 口语语料）。
  - 语料补齐（实测 miss 逐项）：股权质押/美联储利率/13F 持仓/期货现货品种名
    （碳酸锂等）/分红日历口语/估值分位口语/主营业务简介——域 yaml when_to_use
    追加（不碰首条，召回不变式不破）与 DOC_SPEC 组合面条目。
  - `kline.bars(begin=/end=)` 计费文案四处改真值（docstring/LimitError/
    cost_estimate/SKILL）：**按扫描窗计费、每片 ≤max_limit 行**（2026-12-25
    实测单片 500 行 56,429 EC；旧文案「≈区间实际根数」被实测推翻）；区间档
    成本模型重写为 `range_scan` 并修复 `ec_lo>ec_hi` 倒挂。
  - SKILL.md：决策树补 9 行实测 miss 意图（北向/质押/龙虎榜/财务比率/股东
    户数/沽空/ETF 折溢价/调研/指数成分——北向行如实声明 2024-08-19 停披露、
    质押 TopN 如实声明无排行口与全扫成本）；`batch_all` 示例修复为
    DataFrame 可执行写法；北交所换码节按实测改口径（日 K 深度 2023-12 起、
    旧码读 2024+ 触发量纲守卫）；§3 新增检索拆词纪律。
  - docs：BACKLOG 新增轨道 R（7 项数据面缺陷实测登记：macro.query 静默截断、
    $TSF_STOCK 双通道分裂、hsgt 南向冻结、北交所断档、$INDEX_* 死码、
    cat.metric 无单位、三面分叉）；COMPATIBILITY §4.4；GUIDE §2.7 补 6 行；
    AI.md 错误对照表补 3 行。

## [4.56.1] - 2026-12-25

### Fixed

- **公开面计数再清与门禁扩面**：`docs/METRIC_ADAPTER.md` 两处「2,983 个指标码」→ 3056
  （该文件在 stale 黑名单扫描面内，但 2,983 从未被收录，属黑名单式防御的又一次漏网）；
  `tools/audit_units.py` docstring 的「113 核心接口」→「全部核心接口」（过时局部描述）。
- **`tools/check_counts.py` 扫描面 10 → 13 份文档**：补入 `METRIC_ADAPTER`、
  `INTERFACE_REVIEW`、`INDICATORS`；名词表补「friendly API」→ standardized（此前该口径
  完全不被检查）。覆盖面 63 → 76 处。
- **`docs/INTERFACE_REVIEW.md` 加时效标注**：首段明示「273 friendly API 是 4.26.0 成文
  快照，当前真值以 `api_pack.meta` 为准」——重审结论与批次路线图本身不随接口增长失效，
  故保留原文数字并登记门禁 EXEMPT，而非篡改历史结论。
- **公开面供应商名中性化**：`gen_api_docs._json_safe` 增 `_VENDOR_TOKENS` 词表脱敏
  （与站点 denylist 对齐），上游运行时 note/boundary 里的具体数据商名在样本层中性化为
  「数据源」；`segments.snapshot` 样本重拍。上游 script 仓 `ec7a9f4b` 同步中性化 note 源文案。

### Changed

- **商品期权 `underlying` 口径说明补强**（`deriv.option.contracts` / `chain`）：商品期权
  （DCE/CZCE/SHFE/INE/GFEX）的 `underlying` 是含年月的 `opt_code`（如 `OPA2211.DCE` =
  豆一 2022 年 11 月），只传品种（`OPA.DCE`）返回空——这是上游按到期月分档的设计。
  纯文档补强，参数与行为零变化。

## [4.56.0] - 2026-12-24

- **四域 14 面门面化**（测评批）：`cli.spot.daily/latest/varieties/series`（商品现期表）、
  `cli.survey.stats/stat_events/detail/detail_events`（机构调研）、
  `cli.holdings.main/main_latest/org_types`（主力持仓六类）、
  `cli.fund.holdings/holdings_latest/periods`（逐基金持仓）——此前仅生成面/
  底层 `cli.call` 可达、不在 FRIENDLY_INDEX 与 API.md；本批升入核心门面
  （271→285，命名空间 39→43），签名/docstring 与生成面同源、行为零变化。
- **`kline.bars`/`kline.last`/`kline.at_anchor`/`index.bars` 新增推导三列
  `pre_close`/`change`/`amplitude`**（§7.3 MINOR 增量）：pre_close=close÷(1+涨跌幅)
  反推（script fmt_maps 消费原始百分数、SDK 单行收口消费小数——数学等价）；
  源涨跌幅缺失的行诚实缺列不补 0、真 0（平盘）保留；换手率不进 K 线面
  （口径在 `valuation.daily_basic`，boundary 已指路）。script 侧缓存键
  `m_kline_fmtmaps` v7→v8。
- **`equity.query_holder10` 补报告期锚与增减持六列** `end_date`/`rank`/
  `hold_market_cap`/`hold_state`/`hold_num_change`/`hold_ratio_qoq`——口径与
  `query_holder10_history` 逐字段一致（缺失不落键）；股东性质源无字段诚实不建列。
  script 侧共享缓存键 `m_eq_*` v5→v6。

### Changed

- **`moneyflow.hsgt` when_to_use 口径**：首条任务句改为「北向今日成交了多少
  （2024-08-19 起披露成交总额）」——原文案仍教用户问净流入，与自家 boundary
  的口径切换警戒自相矛盾。
- **`equity.query_hgt` boundary 明示季度披露**：2024-08-19 起交易所停止每日
  披露北向持股明细、改季度披露（实测最新一期 2026-09-30 单期截面）；
  when_to_use 同步收敛为「最新季度持仓截面」。
- **`index.valuation` boundary 明示季度采样**：series 为每季末一档（最新档可能
  滞后一个季度内，属设计而非断更）。
- **`stocks.list` boundary 修正**：删「含退市标识列」假声明（实现无该列，
  上游亦无退市日期源），改指 `intl.query_delisted` 与 `lifecycle`。
- **`valuation.daily_basic` notes 补新鲜度合同**：工作日 17:05 物化、引擎
  17:30 前未交付按 T-1 落库（2026-12-23 实证一轮）、缺口次日 self_heal 回补；
  上游监控双登记（datastore 48h SLA + DATA_CALENDAR 180 集）。
- **`dv_ttm` 双向互链**：valuation 侧明示「即个股股息率日频序列（TTM，仅 A 股）」、
  `dividend.snapshot_yield_ttm` 侧指路日频序列。
- **`kline` 域 `amount` 上界 1e11→1e12**：重拍实证指数键（沪深300 日成交
  3.5e11）被个股口径误伤。
- **`market.cbond.yaml` 量纲守护范围重校准（4 字段 × 三处同构块）**：全市场
  1071 只转债实测分布定标——`bondAmount` 上界 1e10→1e11（146 亿成交被打穿）、
  `amount` 同步 1e10→1e11、`stockRoe` [-2,5]→[-200,20]（分母趋零双尾无界，
  实测 min -193.9 / max 5.63）、`stockPe` ±1e4→±1e5（EPS 趋零时 -69058 实测）、
  `onlineWinRate` [0,1]→[0,10] 且单位标签由「小数」订正为「%」（实测 med
  0.0042 / max 5.31 = 百分数数值，原声明单位与范围双错）。
- **`deriv.option.yaml` 三面声明对齐上游 0d4d7429 读面扩面**：`option.bars`
  补 `begin`/`end` 区间参数声明（原 yaml 缺参被 catalog 门禁拦下）+ `pre_close`/
  `exchange` 两列；`option.contracts`/`option.chain` 补 9 合约静态键
  （opt_code/exchange/opt_multiplier/s_month/list_price/last_edate/last_ddate/
  quote_unit/min_price_chg，chain 另加 exercise_type）。
- **`disc.pdf_doc.yaml` 五面声明补齐实拍键**：`read_text` 补 `text_oss`；
  `read_markdown` 补质量门族 10 键（summary/report_period/canonical_md/
  base_text_available/md_gate/md_score/md_rank/md_metrics/mda_chars/mda_sections）；
  `status` 补 7 键；`find_by_key`/`find_by_url`/`search` 原始文档行补归档回补族
  15 键；`text` 由必填改 optional（元数据面惰性投影，按需才回正文）。
- **`disc.income.yaml` 分红日历 events 行补 12 键**：清洗层其余原键透传
  （_id/report_period/dividend_type/dps/bonus_share/transfer/currency/status/
  uk/notice_title/notice_url/notice_pdf），声明须覆盖样本全集。
- **`__init__.py` DOC_SPEC 三处补登**：`index.bars` 补推导三列声明、
  `kline.live` 补上游 tip 新增 4 键（symbol/change/amplitude/turnover_rate）。
- **示例参数表修正（`tools/_introspect.py`）**：全局 `begin`/`end` 由 2026Q1
  窄窗（3 个月）改近两年宽窗——窄窗把并购重组/违规处罚/股东户数等 15 个事件
  稀疏面筛成空集、样本失去 shape 锻炼价值；`survey`/`holdings`/`fund` 新面参数名
  由目录层 `sym` 订正为门面层 `symbol`（写错被静默吞掉退化成命名空间默认值，
  fund 面因此拿到股票代码返空集）；`dividend.calendar` 的 `codes` 由指标码示例
  （$PE_TTM）订正为证券代码（600519/000858）；`equity.query_violation` 示例标的
  改 600696（600519 近两年零违规）；`pdf_doc.search` skip kind（annual 无档）。
- **`tests/test_field_contract_reconciliation.py` 债务账本**：`holdertrade.by_symbol`
  重拍后销账、`KNOWN_MISMATCH` 清空；新增 4 条 POLY 分支登记（intl.query_filings_recent
  的 dn_enqueued、kline.trades_today 的 kind、pdf_doc.search 的 7 个归档运维列）。

## [4.55.0] - 2026-12-24

### Added

- **`cli.screener.query(..., normalize_last=True)` 默认归一已物化指标码**：SDK 入口会先解析
  `where / order / fields` 中的 `$码`，对未带 `_LAST` 且指标目录存在同名 `_LAST` 的码，
  按查询索引 `INDEX_INFO(idx).field_exprs` 确认已物化后自动改写为 `*_LAST` 快照码
  （如 `$ROE_5Y_MIN` → `$ROE_5Y_MIN_LAST`、`$PE_TTM` → `$PE_TTM_LAST`）；未物化指标保持
  原样，不会把全市场逐票历史计算静默送进索引查询。传 `normalize_last=False` 可关闭归一；
  CLI 为 `wmshare screen --no-normalize-last`，MCP `wmshare_screen` / `tools.screen`
  同步新增 `normalize_last` 参数（默认开启）。查询索引 `field_exprs` 在客户端按市场+索引
  缓存 300 秒；元数据不可读时按指标目录同名 `_LAST` 兜底。

## [4.54.0] - 2026-12-24

### Changed

- **`cli.board.moneyflow` / `board.moneyflow_last` 非法 `src` 由静默空表改为
  `UsageError(code="params")`**：`src` 白名单仅 `ths_concept`（ths 概念板块榜）/
  `ths_industry`（ths 行业板块榜）/ `dc`（概念+行业全量，content_type 区分）；此前传「行业」、
  「concept」等未知值会静默返回空 DataFrame（脚本侧「不猜默认」约定），调用方
  无法区分「真没数据」与「参数写错」。守卫在出网前拦截（零 EC），错误消息带
  三源语义对照；与 `board.highlow` indicator、`segments.history` dimension 的
  既有守卫同款。合法调用行为零变化，无需迁移。

## [4.53.0] - 2026-12-24

### Added

- **期货仓单日报 `cli.futures.wsr(symbol, date, limit, exchange, offset)`**：仓库级
  每日仓单明细（18 列 DataFrame：交易所/品种/仓库/仓库地址/方向/仓单量/当日增减/
  可用库容等；不排序、保持上游顺序）。覆盖 2017-01 起十年历史并随交易日日更；
  支持 `exchange` 交易所过滤（SHF/DCE/CZCE/GFE 别名归一）与 `offset` 翻页
  （单页 ≤1,000，全市场单日约 1.4 千行）；配套 `cli.futures.wsr_dates()` 返回
  已入档日期目录（纯离线）。成本（实拍）：单品种页 ≈87 EC、offset 翻页 ≈79 EC、
  冷态首查约 2 万 EC。缺失值语义如实登记：上游缺失值以 0.0 呈现（与
  `futures.holding` 同一既定补偿，见 docs/LIMITS.md §6）。

### Changed

- **`cli.futures.holding` 扩 `exchange`/`offset`，历史深度扩展为 2005-01 起全历史**：
  新增交易所过滤与 offset 翻页两个位置参数（追加在 `limit` 之后，旧 3 位置调用
  `(date, contract, limit)` 兼容不变，签名序与目录/服务端一致）；返回行新增
  `exchange` 列（additive，9→10 列，contract 后）；此前仅 2026-11 下旬起日更档。
  排序合同：给 `contract` 时按 vol 降序不变；`exchange`/全市场保持上游顺序并对
  返回行做 (contract, vol) 稳定排序。缺失值语义不变（上游缺失值以 0.0 呈现，
  如实登记见 docs/LIMITS.md §6）。
- **`cli.futures.bars(freq="d")` 日频补 3 列**：`pre_close` / `change1` / `change2`
  （additive，日频 11→14 列，列序对齐 `cli.futures.daily`）；`change1=收盘价−昨结算价`、
  `change2=结算价−昨结算价`，单位均元。周期合同不变：周/月仍 8 列；`_raw=True`
  原始形态（`{sas, vals}`）与 `$FUT_*` 码族、`get()`/`snapshot()` 键集均不变。
  缺失语义：上游历史批次以 0 落库的缺失哨兵，读侧消解为空值呈现、不透假 0；
  真 0（收/结算==昨结算）保留；周/月恒空。
- **龙虎榜域覆盖期声明修正**：席位明细面覆盖期由「2026-11 下旬起日更档」更正为
  「2012-01-04 起全历史（受控回补 + 日更自动追加）」，榜单面注明 2005-01-19 起
  （2005-01..2006-06 上游空日已定性留痕）——文档口径与库内实况对齐，接口行为不变。

### Notes

- `futures.holding` / `futures.wsr` 的成本模型档位均按生产实拍校准（实测日期登记在
  成本模型源码注记内）；两个面的历史回补均为受控回补 + 日更自动追加，后续交易日
  无需人工干预。
- 本版无 Removed / Deprecated。

## [4.52.0] - 2026-12-22

### Added

- **银行资产质量域 `fund.bank`（A 股上市银行年报五级分类 + 拨备，10 指标）**：
  上游年报原文提取的监管口径数据（41 家 × 2021–2025 五个年报期），此前只登记在
  `DEFERRED_SURFACES`、SDK 用户拿不到。本批收编四面：
  - `cli.bank.metrics(symbol, period)` 单家一期全部 10 指标（指标固定序）；
  - `cli.bank.series(symbol, metric)` 单家单指标五期序列（period 升序）；
  - `cli.bank.board(period, metric)` 某期全行业横截面（39~40 家，按上游值升序）；
  - `cli.bank.metric_ids()` 10 指标目录（纯离线，零 EC）。
  指标：贷款总额 / 不良贷款余额 / 不良率 / 五级分类五档占比（正常/关注/次级/
  可疑/损失）/ 拨备覆盖率 / 拨贷比。

  **数值原样透传，SDK 不做任何换算**：`raw_value` 是上游年报提取原值、`unit` 是
  源表声明单位（率=百分数 1.2657=1.2657%；金额=百万元或千元）。要「率=小数/
  额=元」请自行按 `unit` 换算——SDK 不替用户猜单位。

  **两个源侧瑕疵如实标注、不改数**（写进类 docstring / 域 notes / boundary）：
  1. `unit` 不可全信——金额一律标「百万元」但部分银行（多为 2025 起新披露表）实为
     千元。判别线索：同一 (证券, 报告期) 的 `total_loans` 实测两簇——百万元上限
     2.71e7、千元下限 1.34e8（间隙 5 倍、零重叠），>4e7 基本可判为千元表。
  2. `raw_value=0` 不代表 0——源侧不可得时上游写 0，**`status` 非 `ok` 时
     `raw_value` 一律不可用**（`unavailable` 源侧无表/无合计行、`missing_row`
     缺分母、`review` 值可疑）。拨备两指标覆盖率偏低即属此类（跨域取数 + 与披露值
     2% 内对账通过才算 ok），不是缺陷、重试无用。

  `disclosed` 只对不良率/拨备覆盖率/拨贷比有值——上游对全部 10 个指标都写同一个
  不良率，本层按指标取正确来源，其余 7 指标为 null（不把不良率冒充成该指标的
  披露值）。`board` 的 `name` 由本地冻结证券表补齐（零 EC）；`period` 显式传入时
  回显、传空取上游最新期（上游不回传该字段，此时留空串不编造）。

  成本（实拍）：metric_ids ≈9 EC、metrics ≈610 EC、series ≈330 EC、board ≈3.1k EC。
  配套：`examples/64_bank_quality.py`（课程表第 64 篇）、`docs/API.md`「财务数据·
  银行资产质量」类目 4 页、api_pack 实拍样本 4 份、回放夹具 4 条、live 语义断言
  （五类占比之和、不良率=后三类之和、disclosed 不串号、缺数与 status 自洽）。

### Changed

- **对外计数正向断言门禁 `tools/check_counts.py`**：README / GUIDE / AI / API.md /
  llms* / server.json / SKILL.md 里每个「N 个数据域 / 底层函数 / 核心接口 / 指标代码」
  逐处比对目录运行时真源，不符即 FAIL。取代只能覆盖已犯写法的「过时值黑名单」——
  穿透 HTML 标签分隔（`<strong>36</strong>个数据域`）、markdown 表格列
  （`| 数据域 | 36 |`）、省略「底层」的「N 个函数」三类历史漏检形态；跨仓技能/Role
  数不校验数值但要求带 SkillHub 溯源。配套 `tests/test_counts_gate.py` 锁住门禁
  自身（扫描面不缩水、注入陈旧值必被捕获、真源取自运行时目录）。
  规范写入 `docs/INTERFACE_SPEC.md` §5.5（计数铁律 + 三次事故记录），AGENTS /
  CONTRIBUTING / ci.yml 同步接入。
- 公开面计数修正：GUIDE「42 个命名空间」→ 39、GUIDE FAQ「468 个函数」→ 490 个底层
  函数、README/AI 技能数 42 → 46（SkillHub 公开安装卡口径）、llms 随源重生成。

### Notes

- **上游未做任何改动**：`bank.*` 五个读面（含 `bank.coverage`）保持原样，出口
  口径由 SDK 门面收口，平台 eval / L0 discover 等既有直调方零影响。
- `bank.coverage`（全库扫描式质量看板）继续留在 DEFERRED：SDK 用户按逐行
  `status` 已能判断缺数，该面单次扫全部 2,000+ 文档、EC 高，暂不开放。
- 与指标码族的分工写进域 `boundary`：`$NPLR`/`$LLPCR`/`$NPLR_LLPCR` 是引擎实时
  求值口径（覆盖仅个别银行），本域是年报五级分类表提取口径（覆盖 41 家 × 5 期、
  带质量状态）；两者来源不同，数字可能不同，不可混用或互相校验。

## [4.51.1] - 2026-12-22

### Added

- **`screener.query` 的 `where` 语法守卫**：SQL/Python 风格的 `in` 中缀
  （`$SYMBOL in [...]`）在 XS 表达式层不合法——`in` 只是 `for ... in` 的
  上下文关键字，成员判断只认 `IN($码, [清单])` 函数形态。此前这类写法会
  原样发给服务端并回一句无指向性的 `expected ';'`，用户无从判断错在哪。
  现在 SDK 在本地拦下并给出正确写法（`IN($SYMBOL, ["600519"])`，或 `||`
  展开等值）；同时把 Python 布尔词守卫扩到大小写（`AND`/`OR`/`NOT` 同拦）
  并先剥离字符串字面量以免内容误伤（`$NAME == "in and out"` 正常放行）。
- **`examples/04_screener.py` 补经典策略与三市场同构示例**：新增 7 条 A 股
  策略 where 模板（格雷厄姆防御型七准则 / 晚年机械法、市赚率低估桶与阶梯
  入场、神奇公式宇宙过滤、行业内筛选、`IN()` 圈定自选清单），其中格雷厄姆
  两法与市赚率阶梯的表达式原文取自平台策略脚本（`xs/product/graham/*.xs`、
  `xs/simulation/lib/pr_ladder.xs`）。另加三市场同构段：同一条策略按
  `Client(market="cn"/"hk"/"us")` 切换，注释逐条写明实测差异——`$LISTING_BOARD`
  仅 A 股有板块语义；`$IS_SUSPEND` 港股可用（实测命中 138 只）但美股恒假；
  美股索引无可靠 NPTS 家族，改用 NP 家族（两者口径不同，**跨市场命中数不可
  直接比较**）。live 实测三个市场均出数（A 股防御型 21 / 港股 23 / 美股 11）。

### Fixed

- **`examples/04_screener.py` 的 `data.rows` 迭代错误**：`screener.query` 返回
  的信封里 `data.rows` 默认是 DataFrame，示例却按 dict 迭代取 `r["symbol"]`，
  8 处均会抛 `TypeError: string indices must be integers`。改为统一的
  `_rows()` 转换（`to_dict("records")`）。此前未被测试发现，因为
  `test_04_screener` 不断言这一段输出。
- **`examples/04_screener.py` 离线测试会发真实请求**：三市场段对 hk/us 走
  `Client.from_env(market=...)`，而 `test_04_screener` 只注入 cn 的 fake
  client——离线 pytest 实测发起 12 次真实连接（本机有凭证时真计费、CI 无
  凭证时打匿名池），且「跳过路径仍绿」会掩盖这一泄漏。改为
  `main(cli=None, market_clients=None)` 注入式，测试传 `market_clients={}`
  后连接尝试归零。
- **`idx` 参数写错时的错误链路**：给宽度接口（`index_breadth_summary` /
  `index_breadth_bins` / `index_breadth_bin_industries`）或 `screener.query`
  传手写的索引名（`aStock`、`cnall`、`index.cnall`、`index.hs300` 等）时，
  服务端 500，SDK 又把 500 当可重试错误，导致确定性参数错被重试 3 次
  （实测 1.75s）并提示「稍后重试」。现在：
  - 门面在本地校验 `idx`，只放行引擎 cache_key 形态（`idx_<n>_<hex>`），
    其余抛 `UsageError(code="params")` 并给可执行指引——**零请求、零 EC**
    （实测 0.01s）；
  - 服务端仍然报缺键时（形态合法但快照已失效），新增
    `ServerError(code="index_not_found")`，不再重试，也不再回显引擎原文中的
    Redis namespace / `MIDX` 等内部细节。
  - `idx=""` / 纯空白统一视同「未提供」，五个门面行为一致（此前
    `index_top_movers` 会带空键发请求）。
- **文档纠正**：宽度四件套此前在文档中只有「服务端索引键（高级）」一句，
  没有说明它既不是指数代码也不是市场名，且 `screener.query` 的报错文案曾把
  `index.hs300` 当正例（该值实测同样 500）。现补齐 `when_to_use` /
  `boundary` / 输出字段表与 `idx` 完整释义，GUIDE、SKILL、站点错误码页同步
  成文「不传即默认，勿手写」。

### Changed

- `cli.index.keys()` 的语义与文档对齐：返回**指数实体键**（`index.*`，
  宽基 + 红利 + 港股三组共 32 个，逐个可直接用于 `members` / `weights` /
  `valuation`），不再返回引擎查询索引 cache_key。此前实现与 docstring 承诺
  不符——`members(index.keys()[0])` 必然 400。需要引擎 cache_key 的运维场景
  用 `ops.index_list`。

## [4.51.0] - 2026-12-21

### Added

- **示例覆盖补全**：新增 `examples/53_discover_then_fetch.py` 至
  `examples/63_holder_survey_fund.py` 共 11 个示例，补齐 ETF 九视图、估值日频、
  申万行业、金交所现货、业绩预告、公告申报与原文、限售解禁、机构调研、
  基金持仓与股东/调研等空白，示例总数 63 个、覆盖全部 40 个数据域。
- `tools/audit_examples.py` 示例审计棘轮（四行元信息、文档锚点、无漏测、
  域 40/40、docs_visible≥153），并接入 CI 与发布门禁。
- `futures.contracts` 期货合约主档友好接口（六所普通合约、含退市，
  支持按合约码/交易所/有效日期过滤，16 字段），MCP 与文档同步。
- `docs/api_pack_samples.json` 补拍 `futures.contracts` 样本。

### Changed

- 既有示例按真实签名、日期窗与返回契约重写，统一 `main(cli=None)`
  与四行元信息；63 个示例全部纳入离线回放端到端测试（4 个纯离线 + 59 个回放），
  新增 `tests/fixtures/replay_examples_ext.json` 扩展夹具。
- 示例文档与生成物同步：示例目录、README/AI/GUIDE、openapi/swagger、
  llms-full 与 API 文档按新示例与新接口重生成。

### Fixed

- 示例 14 的双低筛选过滤 NaN（原会把 NaN 当有效价）；示例 24 对原始 FRED
  零值如实说明；示例 56 营收比率仅对利润表可用；示例 63 ETF 展示改为
  `%` / 万股 / 万元口径；示例 59 删除样例夹具措辞；并修正若干示例的
  文档锚点、日期边界与内部字段泄漏文案。
- `tests/test_live.py` 合同断言改用 schema 列断言，保持泄漏门禁零命中。

## [4.50.4] - 2026-12-21

### Docs

- 修正 `kline.min_bars` / `kline.min1` 的分钟 OHLC 口径说明（2026-12-21 live 实测
  与上游 `min_bars_repair` 对齐）：2026-12-08 起三市场 seal 档随 `min1` 采样 OHLC
  落库（`quality=sampled`），更早档只有 close+累计量额（无 OHLC）；最近 5 个交易日
  缺 OHLC/缺口时 cn/hk/us 三市场读时按需回补（`quality=exact/repaired`，CN 先公开
  1m 源、HK/US 走公开行情源）。同步删除 `min_bars` 桶的
  `volume_delta/amount_delta` 字段声明（该两字段仅 `min1` 行有）。
- 目录、API 文档、GUIDE/LIMITS/COMPATIBILITY/SKILL、MCP 描述与生成物同步。

## [4.50.3] - 2026-12-21

### Fixed

- `screener.query` 旧引擎回退补漏：旧版服务端把脚本错误包成 **HTTP 500 →
  `ServerError`**（与错误信封的 `ApiError` 是兄弟类），4.50.2 仅捕 `ApiError`
  导致旧引擎上直接报错（live 实证）。放宽为捕 `WmshareError` + 引擎报错文案
  精确子串匹配，其余错误照旧上抛；补 HTTP 500 路径的离线回归（含 5xx 自动重试
  语义——拒的是脚本不是次数）。

## [4.50.2] - 2026-12-21

> 注：4.50.1 的 tag 因发布流水线未被触发（tag 经镜像同步不带 push 事件）未上 PyPI，
> 同内容重号为 4.50.2；tag v4.50.1 保留在仓内仅作历史标记。

### Changed

- `screener.query` 生成的服务端脚本单查化：同一条 `INDEX_QUERY_SPEC` 由引擎一次带
  回命中总数（切片前，与 `limit` 无关的契约不变）与分页行（`fields` 走物化列直取，
  不再逐行 CONOF）。旧版服务端不认识新参数时自动回退两查模板（混跑窗口安全）；
  `limit=0` 只取 count 的路径不变。返回信封、行形状与台账换算零变化。

### Fixed

- 上游同步 `generated/inventory.json`/`metrics.json`/`metric_taxonomy.json`
  （script 仓演进的存量漂移，本机维护者执行 extract 同步）。

## [4.50.0] - 2026-12-19

### Added

- `intl.filing_doc(accession)` 收编为友好接口：按 `query_filings` 行的 `_id`
  返回单条美股申报原文归档 MAP（`doc_file_key`/`oss_url`/`pdf_state`/`md_gate`/
  `has_text` 等 11 个字段），未找到返回 `{}`。归档字段由服务端投影写入
  `us_stock_filing` 行内，`query_filings`/`query_filings_recent` 直接读行内字段，
  不在脚本侧跨库 join。实测成本档 50~200 EC（2026-12-19 命中 141 EC/未命中
  54 EC）；MCP 路由、examples/39、接口目录与文档同步收编。

## [4.49.0] - 2026-12-19

### Added

- `intl.query_filings` / `intl.query_filings_recent` 行合同新增 5 个归档平面字段：
  `doc_file_key`（文档平面 file_key）、`oss_url`（归档链接权威现值）、
  `pdf_state`（pending|downloading|fetched|failed）、`has_text`（正文可读性）、
  `md_gate`（正文质量三态 ok|degraded|fail）。行归档注入由服务端 `_attach_doc`
  统一执行，未入队/未归档行诚实给空值，不拿 sec.gov 链接冒充已归档。
  实时进度取决于公告订阅 egress 车道抓取（≈39 条/分持续消化）。

### Changed

- 两个申报面的 `coverage_start` 由 `2026-07-31`（发现链上线日）更正为
  `2016-12-20`：上游 submissions 深回补实测最早 2016-12-20；重申报人（如 BAC
  每年上千条 424B2）受 SEC submissions.recent[] 窗口截断，较早年份可能缺行。
- `intl.query_filings_recent` 的行 shape 声明补齐与 `query_filings` 一致的
  10 个字段（`dn_enqueued`/`ec_enqueued`/`PDF_*` 稀疏列 + 5 归档字段），
  字段对账棘轮两面均转 EXACT；`ec_enqueued`/`PDF_*` 为稀疏列（仅部分行携带），
  按 `POLYMORPHIC_BRANCH_FIELDS` 惯例登记为分支字段。

### Fixed

- 上游脚本 `sys/intl/filings.xs` 的 `_attach_doc` 尾行误写为自调用造成无限
  递归，两个申报读面每次调用都撞服务端超时（空集路径 0.58s 实证基查询无碍，
  修复后 `query_filings` 实测 2s 内返回）。随上游 inventory 同步（516→517），
  `intl.filing_doc` 登记为待收编公开面（与归档字段服务端投影同批收编）。

## [4.48.4] - 2026-12-19

### Fixed

- `dividend.window_stats` 生成底层 `bonus.query_list` 脚本时，现在统一钳到服务端
  单次上限 500，不再把 `Client(max_limit=1000)` 这类通用熔断线透传为分红历史行数。
  修复该场景下取数服务报 `INVALID_REQUEST` 且整个窗口统计失败的问题。
- 上游取数服务同步对已发 SDK 的超帽请求做兼容：`bonus.query_list` 收到超过 500 的
  limit 时钳到 500 后继续执行；分红历史约十年、实际 ≈80 条，不会截掉可用数据。

## [4.48.3] - 2026-12-18

### Fixed · 宏观域时点口径声明止血（纯文档，零行为变更）

- `market.macro` / `fund.indicators` 明确 **`indicator.get` 与 `macro.query` 的「当期」
  不是同一概念**：前者对宏观码沿用**标的财报游标**（降粒度到月后精确命中，缺月返回
  `null`），后者取**该 store 最新落库期**（缺期自动回溯）。实测同码可不同期甚至一空一有
  （河北 `$HE_PX_AGENCY`：`indicator.get=null` / `macro.query=2026-M08`；广东
  `$GD_PX_AGENCY`：505.8 vs 489.6）。宏观最新期与序列请统一用 `macro.query` / `macro.asof`
- 修正 `market.macro` 内升降序自相矛盾的说明：`data.series` 为**升序**（旧→新，最新在
  末行，`as_of=series[-1].sas`），服务端 `spots` 原始降序由 SDK 统一翻转
- 修正一致性承诺措辞：`indicator.get` 对齐的是 `macro.asof`（`store.latest` 语义），
  不是 `macro.query.latest`
- 定位结论：这是**锚点设计差异**而非缺数据——宏观时序/分位/最新值以 macro 域为准

### Changed · 上游巡检补盲（airflow 仓随本版说明）

- `daily_data_guard` 新增宏观 PROPS 期次停更检测：按「缺 2 期」口径（100 天）抓长期
  不动的最小期次，补动量检测只看环比的盲区（河北电价 2026-08 停更 4 个月此前在日报
  完全不可见）。首轮实测命中 4 个真停更（河北 139d、广东月竞/中长期 139d、山东 382d），
  其余 29 个 prefix 零误报
- 河北电网代购价补跑（上游采集侧 transcription 修复后的补数，与 SDK 无关）

## [4.48.2] - 2026-12-18

### Fixed

- SDK 上报版本改为取源码 `__version__`（安装元数据只兜底）：editable 安装或
  源码直跑时 `importlib.metadata` 可能远落后于代码（实测代码 4.48.1、元数据
  4.24.2），网关按 `X-WM-Client` 判版本落后会在每次成功响应上挂
  `X-WM-SDK-Upgrade`，并提示走「按票线性放大 EC」的旧批量路径。现 User-Agent /
  `X-WM-Client` 与实际运行的代码同源，并加回归测试防再次漂移。

### Docs

- `docs/BACKLOG.md` 新增 §D「28 类逐项对账」：按外部核验表 `02 补数清单`
  逐行 1:1 落账（P0 11 + P1 14 + P2 3），判定 = 部分 16 / 未建或无源 10 /
  未做 2，并列出 SDK 侧仍可推进的 6 项。
- 台账三项勘误（以 2026-12-18 live 复测为证据）：`O` 行情断流**未修复**
  （最新 bar 仍 2026-03-13）；港股/美股三表 `currency`/`noticeDate` **未落地**
  （`00700` 仍只有 `cn/k/vals`）；新增「指数 `quality` 无上游源（当前恒
  `unknown`）」「港美 `$RF`/`$BETA` 仍为常数」「单票行情时效无守卫（`00823`
  停在 2026-07-28 且 `info.profile` 400）」「`JNJ` 年表仍 0 行」四行。

## [4.48.1] - 2026-12-18

### Added

- 指数估值趋势/宽基估值增加可选 `quality`：描述成分来源、权重、跨市场换汇与
  PE/PB 可比范围。事实由数据服务提供，缺失保持 `unknown`，SDK 不按指数键猜。
- 认证财报 DataFrame 通过 `attrs`、MCP 通过 `meta` 暴露金额基准和时点边界：
  港股金额为上游归一人民币，内地/美国为报告币种；当前数据是快照，不声明
  `pit_supported`。未提供的原币与折算信息保持 `null`。

### Changed

- `index.trend` / `indices.trend` 的 `window` 明确为规范化的请求窗口；新增
  `requested_window`、`effective_window` 与 `service_window`。截断时
  `effective_window` 为 `null`，上游陈旧回显只保留在诊断字段。
- 单位审计 verdict 拆分为 `DECLARED` 与 `RANGE-CONSISTENT`：两者只证明声明或
  量级自洽，不再作为独立单位/语义核验计数。
- 港美指数估值的已知近似成分、未换汇和有偏 PB 统一以 `data.quality` 表达，
  不再只能从说明文字推断可比范围。

### Deprecated

- `data.pe_pct_window` 保留为 `effective_window` 的只读兼容别名，计划 5.0.0 移除。

### Fixed

- 修正指数分位实际使用 3 年而 `data.window` 返回上游陈旧 5 年回显的矛盾。
- 修正港股财报金额在目录与文档中被同时描述为“披露原币”和“统一折算人民币”的冲突；
  当前明确为平台报告币种，不伪造原币金额或折算日期。
- 同步重新生成 `llms-full.txt`，补齐本次财报金额基准和指数质量/窗口契约说明，
  修复发布工作流中的生成文档漂移门禁。

## [4.47.0] - 2026-12-18

### Added · 港美指数估值序列暴露（13 键全命中）+ US noticeDate 十年回补启动

- `cli.indices.trend` 覆盖扩展到港美主题 13 键：恒生系/港股通系（hsi/hscei/hscgsi/
  hkmsmall/hkdividend/csihktech/hstech）+ 美股（sp500/ndx）+ 沪港深（csihksdivlv/
  csihkscons50）+ CN 红利主题（spdivopp/hzdiv50）——上游 v2 预热缓存实测 13/13 命中，
  约 810 周频点/键（≈15.5 年）。成分口径分级如实声明：hstech=恒生官方名单；恒生系/
  美股等=基金定期报告全持仓近似（半年频、无权重）；沪港深两键跨市场成分未折算汇率
  （趋势分位可用，绝对值与指数公司有系统性偏差）；sp500/ndx PB 与主流行情口径差约
  +20~50%（SE 分母口径，与全库同源同偏差）
- `cli.indices.universe_keys` 新增 ``hk`` 组（恒生系/港股通系 7 键）；`all` 组扩为
  四组并集；CLI `index trend --group` choices 同步加 `hk`
- 目录 market.index 1.10.0：`markets [cn]` → `[cn, hk, us]`；覆盖与口径 note 增补
- US noticeDate 十年回补启动（数据层，随本版声明）：SEC submissions 深回补
  （usall 池 5208 CIK）进行中，回补后 `cli.statements` 美股面 noticeDate 历史期次
  自动变厚；`docs/BACKLOG.md` 台账 4 行按调研结论更正（美股披露原文=PDF 在库差读面、
  招股书 raw 表已存在、港美估值序列指数级不缺、US noticeDate 回补中）

## [4.46.0] - 2026-12-18

### Changed · 声明清偿与台账批（HK/US 三表 meta 透出 + 30 面声明对齐）

- `cli.etf.portfolio`（及 `etf.card` 的 portfolio 块）持仓行键改名：上游第三方数据商
  指纹键（带市场后缀代码键）→ `code_full`。列集不变仅改名，旧行解包改按 `code_full` 取；
  依兼容政策 §3.4 例外（泄漏门禁红线：第三方数据商指纹键不得上公开面）立即改正并在此明示
- `cli.statements` 港/美面补齐 `currency` / `noticeDate` meta 行（与 A 股同款 PIT 锚）：
  HK 币种=人民币常量（存储层已统一折算）、US=公司货币；公告日 HK join 披露库
  NOTICE_DATE、US join SEC 申报 `file_date`（EDGAR 发现链自 2026-07-31 起，更早期次
  诚实缺行）；`updateDate` 港美无等价源，维持 A 股独有。上游脚本已部署生产
- WACC 指标族声明随上游主公式重写同步（市值权重 + 利息支出分子 + 税率/债务成本钳制）：
  CN 无风险利率=中债 10Y 动态值、Beta=市场中性 1.0（逐票回归另行挂账）、HK/US 无风险
  利率仍为占位值；12 个 `$WACC_*` 分项码补进精选组，range 按实测量级收紧
- 30 面信封声明清偿：etf 八视图 `returns_shape` 对齐 2.0 信封形；`buyback.snapshot` /
  `stocks.limit_price` / `segments.coverage` / `pdf_doc.*` 等补缺声明字段；
  `filings.latest` 键名对齐运行时投影；`intl.holdings13f_holdings` 字段表重写；
  条件出现字段 optional 化（声明必填⊆样本⊆声明全集）
- 新增 object 形样本顶层信封对账门禁（声明↔样本双向对账），存量缺口清零且不再回潮；
  E5 离线结构复核回填 149 个样本指纹 + 定向重拍（`statements.ops` / `dividend.window_stats` /
  `kline.live` / `dividend.rating_all`）
- `docs/BACKLOG.md` 落「三地投研数据核验 28 类处置台账」：逐类标注已修（带提交号）/
  已声明不立项 / 待上游采集 / 待立项

## [4.45.0] - 2026-12-18

### Changed · 生成层契约全量对齐（同语义面双入口同形；行为修正 + 代码层兼容）

- 生成层旧 raw MAP/list 面与 friendly 同语义面统一返回形态：`cli.indices.trend` /
  `indices.valuation` / `indices.members_daily`、`cli.income.rating_rows` / `rating_all` /
  `diagnose` / `calendar_events` / `decomp` 与 `cli.rptdom.ops` / `coverage` 收敛为统一信封
  `{ok, as_of, data, meta}` + 兼容型 DataFrame——常用旧行访问 `rows[0]["field"]` 由
  CompatDataFrame 继续承接；`indices.trend` 的 `base`/`med` 点阵重排为 `data.points` /
  `data.med` **升序** DataFrame，分位按**请求**窗口取档（服务端回显停在默认档时不再把
  3y 窗口静默当 5y 用）；`income.rating_all` `asof`→`as_of` 键制归一。需要原始 wire
  形态用 `_raw=True` / `cli.call`。迁移指引见 `docs/COMPATIBILITY.md` §4
- 收息榜/诊断/日历/拆解的构造逻辑单一来源化（`wmshare.contract.SURFACES[].build`）：
  friendly `dividend.*` 与生成层 `income.*` 走同一构造函数；`dividend.decomp`
  `data.items` 声明补 `start_date`/`end_date`（声明-样本对账暴露的存量缺口）
- indices / income / bonus / rptdom 四生成 namespace 返回契约 100% 登记
  （SURFACES 25→98 条），新面未登记门禁即红；行数组面已是 DataFrame、标量/布尔/
  where 表达式面如实标 legacy 不改型（兼容边界见 `docs/COMPATIBILITY.md`）
- 修复 `examples/19_income_rating.py` 对信封行表的 list 语义遍历（pandas 迭代产出
  列名），迁移 `.to_dict("records")`
- gen_api_docs 嵌套字段深度 2→3：信封形三级嵌套（data→rows→score.fields）不再从
  fields.json / api_pack 断链

## [4.44.1] - 2026-12-17

### Fixed · 发布修（v4.44.0 tag 门禁失败，未发布任何产物；patch 等价承载）

- `tests/test_interface_quality.py` 保留码名单补 `credentials_missing`：该码在
  4.44.0 已退役进 `RESERVED` / `docs/ERRORS.md` 保留码节，原测试名单漏列导致
  Offline test suite 失败，v4.44.0 未创建 Release 也未上传 PyPI/MCP Registry。

## [4.44.0] - 2026-12-17

### Added · 托管 Remote MCP 支持匿名公共池

- 无 MCP Token 的 `POST /v1/mcp` 不再 401：网关按访客 IP 签名写入
  `X-WM-MCP-Client-IP` 透传，sidecar 以 `Client(_public_pool=True)` 走匿名公共池，
  与匿名 SDK / SkillHub 同一套规则（共享额度、按来源 IP 限流/计量/封禁、重负载可能被拒）；
  带 Token 仍按 MCP Token 归属应用额度与限流。
- 匿名托管客户端按访客标识指纹 LRU 缓存（上限 64），访客标识经 middleware →
  contextvar → 会话头逐请求透传；缺网关签名访客标识时显式报 `visitor_ip_missing`，
  不裸落公共池。
- `wmshare_status` 托管模式区分 `mcp_token` / `public_pool` 两种来源并给出生成 Token 提示；
  README / docs/AI.md / SECURITY.md / SKILL.md 同步匿名公共池说明。

## [4.43.1] - 2026-12-17

### Fixed · 发布修（v4.43.0 tag 被 GitHub 保护规则锁定不可平移，patch 递进承载）

- docs/changelog.xml 走 `gen_changelog_feed.py` 生成器重出——前次手写 sed 未过
  生成器，CI「Generated docs drift gate」第九条拦下（4.43.0 tag 因此未发布任何
  PyPI 产物，本版本为其等价内容 + 本修复）

## [4.43.0] - 2026-12-17

### Added · 逐基金持仓（fund.holdings 新域；T2 线）+ 调研明细面（disc.survey 扩展；T1 线）

- **`fund.holdings` 新域（raw 直读，T2）**：公募基金逐只持仓明细（天天基金 F10
  jjcc，权益类宇宙 12,060 码）。一(基金,报告期)一桶权威快照 REPLACE，季报前十大
  + 年/半年报全持仓；三读面 `fund.holdings`（全史/单期，500/2000）、
  `fund.holdings_latest`（最新期截面）、`fund.periods`（期次目录含行数辨别期型）。
  单位三态=源原值（nav_ratio=%、hold_shares=万股、hold_value=万元），nil-not-zero；
  深挖 10 年（最早桶 2017-03-31）+ @daily 日更双游标
- **`survey.detail` / `survey.detail_events`（disc.survey 明细面，T1）**：调研问答
  全文行（CONTENT 100% 填充、INVESTIGATORS 名单、URL=AN 公告号 100% 可锚回
  公告线 pdf_doc 平面）与活动级目录（无正文轻量版，url 消歧同日多活动）。
  CONTENT 同活动拆行逐行重复（2026-12-17 实档复核 000002 六机构 distinct=1），
  禁按行数当活动数；窗口 ~13 个月日更必跑
- 成本模型 7 面实测回填（production eval metering）：fund.holdings 全史冷 ≈58k EC
  （25 桶）/memo 热 ≈2.7k；latest/periods ≈2.2-2.6k；survey 统计腿 115、明细腿 590
- 生产 live 探针七面全通（remote eval 实跑出真数：survey.detail 问答 1,809 字符、
  AN 公告号、holdings 25 期/前十大截面）

### Changed

- `extract_from_scripts.py` INCLUDED_NS += fund；llms-full 预算 775K→780K
  （fund 域+survey 明细面实测 766,807 B；test_llms_budget 硬顶同步 784K）
- disc.survey.yaml v1.0.0→v1.1.0：明细两面收编 + units(sum/content_chars) +
  CONTENT 拆行重复与 url 勾稽口径注记（涓流「最新 300 饥饿」缺口登记
  airflow docs/operations/t1-notice-wp0.md §5）



## [4.42.1] - 2026-12-16

### Documentation · 托管 Remote MCP 文档与契约测试补齐

- README / docs/AI.md / docs/QUICKSTART_EN.md / 随包 SKILL.md 补官方远程托管 MCP
  接入（`https://api.winmale.com/v1/mcp` + `Authorization: Bearer <MCP Token>`、
  控制台一次性展示、默认 90 天、轮换 API Key / 删除应用即失效），与本地 stdio 并列
- SECURITY.md 补 Hosted MCP Token 合同：按应用 scope `analysis:xs:eval` 90 天 TTL、
  无明文存储、缺失/无效拒绝且不回退匿名公共池、auth-epoch 轮换立即失效
- 测试补 Authorization Bearer 注入/非 Bearer、request 模式 LRU 上限、CLI
  `--transport streamable-http --stateless --json-response --host/--port` 分发

## [4.42.0] - 2026-12-16

### Added · 托管 Remote MCP（Streamable HTTP）

- **托管模式**：`wmshare-mcp --transport streamable-http [--host 127.0.0.1] [--port 8765]
  [--stateless] [--json-response]`；服务器入口 `/v1/mcp` 校验 MCP Token（Bearer，长效
  access_token，默认 90 天、控制台可随时吊销）后反代到回环内的 wmshare-mcp 常驻进程，
  同一 Bearer 直透数据面复用计费/限流/封禁/审计；拒绝匿名请求，不回退免注册公共池
- 托管 request 模式按请求注入 Bearer：客户端按 token 指纹 LRU 缓存（上限 64）、
  缺凭证显式 `credentials_missing`；`WMSHARE_BASE_URL` 在托管模式生效（test 实例可
  指到 test-api）；`/healthz` 回环探针（不经公网代理暴露）
- `server.json` 增 `remotes[]`（`streamable-http` → `https://api.winmale.com/v1/mcp`，
  registry 可发现）；控制台 MCP 页可一键生成 Token 并复制客户端配置

### Fixed

- 注入 `access_token` 的 `Client(...)` 构造不再被「缺少凭证」拦截（仅影响托管 request 模式）

## [4.41.0] - 2026-12-16

### Added · 商品现期表（commodity.spot 新域；T3 线）

- **新域 `commodity.spot`**：大宗商品「现期表」每日快照（页面原值直读）——
  `spot.daily(day)` 单日全品种、`spot.latest()` 最新桶、`spot.varieties()` 品种目录、
  `spot.series(name, begin?, end?, limit?)` 单品种日序列；目录 **38→39 域 /
  475→479 函数**（raw 365→369）
- 口径（WP0 2026-12-16 生产实测，110/110 数值自洽实证）：3,385 桶自 2013-01-04
  （源 2011-2012 无档如实）、55 品种 roster 随源变化；**量纲三态**——
  `spot_px`=页面原值不换算（单位随品种）、`*_diff`=已按品种系数换算的期货可比口径
  （换算后现货−合约价）、`*_diff_pct`=DIFF/(px+DIFF)×100（分母=换算后现货，
  **≠页面原值**）；非交易日/源缺日无档返回空数组
- typed 门面 `cli.spot.*`（generated NS）+ `wmshare_call` 透传（MCP 零枚举扩展）
- 上游锚点 `upstream_rev` → script `e080c2bd`（sys/spot 五件套 + 域测试 14 断言
  关系不变量：PCT 自洽/桶序/尾截/不串品种/不造行）；series 窗口帽 1500 桶 fail-loud
- 成本档（live 实测）：`daily`≈81 / `latest`≈123 / `varieties` 优化后百级 /
  `series`≈670 EC/桶

## [4.40.0] - 2026-12-16

### Added · 主力持仓六类（disc.holdings 新域；T5 线）

- **新域 `disc.holdings`**：A 股主力持仓六类（「主力数据」榜单 zlsj/list raw 直读）——
  `holdings.main(sym, org_type?, limit?, begin?, end?)` 单票六类全史季序列（date 升序、
  行内类型码升序）、`holdings.main_latest(sym)` 最新报告期截面、`holdings.org_types()`
  六类目录；目录 **37→38 域 / 472→475 函数**（raw 365）
- 口径（WP0 2026-12-16 生产实测）：六类=基金/QFII/社保/券商/保险/信托（ORG_TYPE
  01..06 / TYPE_NUM 1..6）；2020-03-31 起 27 季全量（known_periods 控制档）；
  hold_value=元（600519 锚值 601.8 亿对拍）；占比=百分数值；holdcha_ratio=较上期
  持股量变化率（相对 % 非百分点：减仓下限 -100=清仓，增仓自近零基数不封顶——
  全库 19.1 万行实测 max 29.17 亿%）；新进行 holdcha_ratio=null 不补 0；
  覆盖不均如实（600519 仅三类 68 行；北交所稀疏）
- typed 门面 `cli.holdings.*`（generated NS）+ FRIENDLY 分组不涉（wmshare_call
  透传路由，survey 先例）+ MCP 经 `wmshare_call` 零枚举扩展
- 上游锚点 `upstream_rev` → script `ac1d551d`（sys/holdings 五件套 + 域测试 30 断言
  关系不变量；T4 教训：目录函数字面量/无冻结计数）

## [4.39.2] - 2026-12-15

**文档与对外说明同步：个人首选定位、公开价格与国内 AI 客户端**

### Changed

- README 与对外 SDK 说明统一：个人投资者的首选数据接入方案；明确三档价格快照（免费版可用、基础版 ¥8.88/月、专业版 ¥12.88/月）与实时入口；42 个官方金融 Skill + 4 个投研 Role；国内客户端优先 WorkBuddy、CodeBuddy、TRAE、通义 / Qoder，豆包工作、千问办公走 MCP；补充 PIT / 复权 / 开源 CI 与 SLA 边界说明。
- 限流与额度文档不再写死旧免费档数字，统一指向开放平台会员权益页与公开价格接口；同步 API / Guide / Limits / Quickstart / SKILL 与 llms 索引。

## [4.39.1] - 2026-12-15

### Changed

- 目录锚点 `upstream_rev` 同步 script `2e91e21c`：期货库存域测试移除固定行数/品种计数断言
  （改关系不变量，避免每日新增交易日导致测试失败）；无接口行为变化。

## [4.39.0] - 2026-12-15

**期货品种库存读面（futures.inventory）**

### Added

- `market.futures` 域新增 3 个 raw 直读接口（79 品种四所：SHFE 20 / INE 4 / DCE 23 /
  CZCE 27 / GFEX 5；上游 RPT_FUTU_STOCKDATA，一品种一档，历史约 15 个月）：
  - `cli.futures.inventory(symbol, limit=500, begin="", end="")`：单品种库存日序列
    （`date` 升序；`inventory`=库存量、`change`=较前一交易日增减、`unit`=逐品种固定
    单位，跨品种禁直接加总；symbol 收品种码/连续码/中文名；每品种首行 change 为 null）。
  - `cli.futures.inventory_latest(exchange="")`：全品种最新库存截面（每品种一行，
    exchange 可过滤；注意各品种最新日期可能不同）。
  - `cli.futures.inventory_varieties(exchange="")`：79 品种目录（代码/连续码/中文名/
    交易所/单位）。
- 目录 37 域 / 472 底层函数（+3 raw）；typed 门面/文档/LLMS/OpenAPI 生成物与测试基线同步；
  MCP `wmshare_futures` action 枚举同步（inventory / inventory_latest / inventory_varieties）。

## [4.38.0] - 2026-12-15

**新域：机构调研统计（disc.survey）**

### Added

- 新增 `disc.survey` 数据域：机构调研/业绩说明会统计（上游 RPT_ORG_SURVEYNEW，
  一票一档，raw 直读）——`cli.survey.stats(sym, limit, begin, end)` 单票调研
  统计明细（活动×接待对象拆行，`org_count`=该活动接待机构数量，同活动多行
  重复禁逐行相加）、`cli.survey.stat_events(...)` 活动级聚合（`objects` 接待
  对象名单 + `object_num`）。上游窗口 <14 个月；调研纪要正文/机构名单（明细表）
  另立项。
- 目录 37 域 / 469 底层函数（+2 raw）；typed 门面/文档/LLMS/OpenAPI 生成物
  与测试基线同步。

## [4.37.8] - 2026-12-14

**补丁：字母标的的市场推断覆盖到所有证券域**

### Fixed

- 此前只有 `kline.` / `notice.` / `intl.` 域把字母代码推断为美股，其余域（如
  `holdertrade.by_symbol("AAPL")`）会以会话市场 `cn` 发出请求，绕过 `markets`
  空结果提示，表现为"无提示空表"。
- 现在除 `macro` / `gold` / `futures` / `cbond`（code 分别是指标码、品种码、
  合约码、债券码）外，字母标的都按证券代码推断市场；配合 4.37.7 的空结果 +
  `market_note`，`holdertrade.by_symbol("AAPL")` 会返回空表并明确提示"A 股专属"。

## [4.37.7] - 2026-12-14

**补丁：错市场调用改为「空结果 + 提示」**

### Changed

- 目录函数在"函数只覆盖某市场 + 标的属于另一个市场"时不再抛 `UsageError(code="market")`：
  按目录声明的返回形状返回空值（ARR→`[]`、MAP→`{}`、标量→`None`），不发请求、不计 EC。
  Python 侧仍 `warnings.warn`，并把说明写入 `client.last_market_note`；
  MCP 信封带 `meta.market_note`（`code="market_unsupported"`）。
  例如 `holdertrade.by_symbol("AAPL")` 返回空表并提示"A 股专属数据"。
- 跨市场标的（cn 会话查 AAPL / us 会话查 600519）仍按代码形态自动路由；
  错市场只影响"该函数根本没有这个市场的数据"，不影响单标的求值。

## [4.37.6] - 2026-12-14

**补丁：宏观指标码不再被当成证券游标**

### Fixed

- `macro.query("PMI")` / `macro.asof` 等宏观指标码：`code` 参数此前被当作证券代码
  送进请求游标，`PMI` 恰好与美股代码同名时会被路由到美股注册表，报
  `MARKET_MISMATCH`（或把 CN 口径的 $PMI 查成美股空序列）。现在 `macro` 域的
  `code` 只作为目录参数下发，游标保持会话默认锚点。

### Changed

- 跨市场调用不再依赖「请求 market 与标的一致」：网关已改为按标的注册表市场开
  求值上下文（cn 会话查 AAPL、us 会话查 600519 均可），SDK 侧的代码形态推断
  保持不变；`index.hs300` 等选择器键跨市场也能落到正确市场。

## [4.37.5] - 2026-12-13

**补丁：兼容 Yahoo 沪市后缀 `.SS`**

### Fixed

- `000905.SS` / `000001.SS` / `600519.SS` 等 `.SS` 后缀（Yahoo 沪市写法）
  此前被当作未知后缀，指数代码会因 `market=us` 报 `MARKET_MISMATCH`。
  现 `.SS` 等价 `.SH`：指数代码归一为 `*.INDEX`，个股去后缀，市场判定为 `cn`。

## [4.37.4] - 2026-12-13

**补丁：港/美指数别名不再被推成美股**

### Fixed

- `HSI` / `恒生指数` / `标普500` / `SPX` 等港美指数别名：SDK 用一份精简别名表
  显式路由 `hk` / `us`，不再落进「非纯数字 → us」分支。中文 A 股指数名仍回落
  会话默认市场（cn 客户端即 cn），由服务端完整别名表解析。

## [4.37.3] - 2026-12-13

**补丁：中文指数名/别名不再被猜成美股**

### Fixed

- `kline.query_bars(sym="上证50")` 等中文指数名在 cn 客户端此前被
  `_resolve_call_market` 的「非纯数字 → us」分支判成美股，网关报
  `MARKET_MISMATCH`。现非 ASCII 标识符不再猜市场，回落会话默认（cn），
  由服务端 `index_alias` 解析为 `index.sz50`。
- 服务端配套：指数标识符兼容扩展到 `index.*` / 短键 / 代码 / 交易所双向写法 /
  中文名（生成表 `index_alias.generated.xs`）；`indices.*` 入参同步归一。

## [4.37.2] - 2026-12-13

**补丁：交易所标记的 A 股指数不再误判为美股 / 不再落到同号个股**

### Fixed

- `SH000001` / `000001.SH` / `SZ399001` / `399001.SZ` 等「交易所 + 指数号段」
  写法此前被 `infer_market` 按「非纯数字 → us」判成美股，网关读
  `body.market=us` 后直接报
  `MARKET_MISMATCH: market mismatch for 000001: request=us registry=MARKET_CN`。
  现统一识别为 `cn`，并归一到平台指数键 `000001.INDEX` / `399001.INDEX`；
  `SH600519`、`000001.SZ` 等个股写法不受影响，裸 `000001` 仍按平安银行处理。
- 显式美股会话下同样强制 `cn`，避免 A 股指数被路由到 us 库。
- 平台侧配套：`kline.is_index_sym` / `index_quote.store_symbol` 同步识别
  交易所标记写法；`indices.members` / `indices.weights` 对裸代码（如 `930955`）
  给出可执行的参数错误，不再抛 `COUNT: not container type` 内部错误。

## [4.37.0] - 2026-12-12

**小版本：新增期档枚举面 + 南向持股面；年报原文表能力全链路删除**

### Added

- **`rptdom.statement_periods`（经 `cli.rptdom` / `cli.call` 可达）**：单域期档全集
  枚举（SAS 串含 `":Q1"` 级采样后缀，新→旧；2026-12-12 实测 42 档/约 1.5k EC）。补齐既有发现
  面缺口——`statement_years` 只回 Q4 年轴、`coverage.domains[].periods` 只回年份
  去重、`periods` 折叠成年份，三者都答不了「某深研域有哪些半年报/季报档」。
  域合同写了与上述三面的分工 boundary。
- **`cli.intl.hk_hold(sym, limit=40)` 港股通（南向）持股日频序列**：`date` /
  `vol`（股）/ `ratio`（已发行股份占比小数，0.0156=1.56%）/ `name`，date 降序。
  生产实测覆盖 **2017-03-17 起、1,592 个交易日、日频约 1000 票/日**（最新
  2026-12-10）。与 `query_ccass`（CCASS 参与者级）/ `cli.moneyflow.hsgt`（市场级
  资金流）/ `$HOLD_*_DAY_HK`（当前值单点）的分工见域 yaml boundary。
  **注意**：读面代码随本版交付，服务端部署后方可调用（未部署前返空表）；
  样本拍摄与回放罐头待部署后补。

### Fixed

- `rptdom.statement` 的 `opts` 合同补 `sampling`（Q1..Q4）——上游早已支持定向取
  某采样档，此前 yaml 与 API.md 均未声明，用户无从知道可按季探测。

### Removed

- **年报原文表能力全链路删除**（用户判定废弃）：服务端读库五文件 + 页面端点 +
  两个 xs 测试；airflow 侧对应 BSSAA 投影配置、任务模块、DAG 工厂、dbtool 入口、
  测试一并移除；三生成物精确清 7 条。
  删除前实测无活依赖（页面入口已下架、DAG 2026-10-13 注销、cron/task_catalog/
  SDK 四重零引用）。raw 层原文字段集合与附注读面依赖的预处理集合未动。

### 台账

- `intl.hk_hold` 原记「已交付 + 季频」双重勘误：从未交付、且实测为日频。

## [4.36.4] - 2026-12-12

**补丁：回放夹具补拍批 + 工程卫生件（零接口行为变化）**

### Added

- 回放夹具补拍（文档执行闸 baseline **13 → 4**，清账 9 条）：28+2 组合 live 实拍
  转罐头——README 全市场选股表达式、GUIDE 回测/港美多市场/期货 m 频/外汇/
  官方储备/美宏观五块、cbond.daily/board；`tests/replay_client.py` 的
  fx / us_macro / intl / cbond 四域由「整域 replay_unsupported 垫片」升级为
  「已拍方法逐面回放、未拍方法仍显式报错」；`ReplayClient` 新增 `market`
  路由（hk=00700 / us=AAPL），港美文档块离线可执行。示例 14（转债双低）
  随 cbond 四面罐头（含 article 与 daily 信封配对实拍）可离线全链跑通。
- **工程卫生件**：①script 树行业批（d7032f41…）沉降后完成 extractor 窗口
  重抽取——纯锚点推进 `cc37c5e9`→`8631b150`（492 functions / 3,029 metrics
  码集零变化），本地 `extract --check` 既有红销账；②holdertrade 受控上限
  观察窗复核通过（生产 call_logs：11-28 后 14 天零复发、EC 全程 0），登记销账。

### Changed

- 回放快照体积闸 768 KiB → 3 MiB（三市场 kline.min_bars seal 桶、cbond 面板
  与条款事件全量为体积大头，提额已注明批次）。

### 挂账（未清，baseline 留账 4 条）

- GUIDE 全门面巡礼大块（~50 调用）、`statements.income(period="both")`、
  dividend 四连块（rating 依赖 cron 物化 memo）、`statements.indicators
  years=10`——单块清账需 2.5 万~10 万+ EC，专批处理（见 docs/BACKLOG.md）。

## [4.36.3] - 2026-12-12

**补丁：README 定位语去绝对化——「最优」改「理性」（零代码与接口行为变化）**

### Changed

- README 定位块两处去绝对化：标题「个人投资者的最优数据方案」→「理性数据方案」、
  定位句「个人投资者的最优选择」→「理性选择」，目录锚点同步；`llms-full.txt`
  随 `gen_llms` 再烤。档位描述里的「强档（评分最优）」是评分档位语义，不属定位
  语，不动。

## [4.36.2] - 2026-12-12

**补丁：intel 两面增强收尾——MCP 检索语料镜像 + 覆盖起点实测 + 回放罐头 + 示例课程（零接口行为变化、零新增 EC）**

4.35.0 的 `macro.intel_list` / `macro.intel_series` 六条可用性门槛当时已全部满足；
本版补的是四条增强缺口（自闭环核查发现），全部零 EC：

### Added

- **回放罐头**：`macro.intel_list` / `intel_series` 两面接入离线回放（此前是显式
  `replay_unsupported` 豁免桩）——罐头数据 = `api_pack_samples.json` 2026-12-11
  实拍样本原样转存（`data.intel`），零新增 EC。examples/CI 离线端到端自此覆盖两面；
  夹具字节锚与 content_hash 已同步重算。
- **示例 52**：`examples/52_industry_intel.py`——当期全名单（长表 unit 自描述、
  跨族禁加总）→ 名单面兼作主体枚举目录 → 单指标 12 期时序（n=期档数、period
  升序）→ 空表降级演示；课程表/README 计数级联 51→52。
- **DOC_SPEC 镜像条目**：两面 when_to_use/boundary 逐字镜像进 DOC_SPEC——此前
  MCP `wmshare_search(kind='api')` 的 scenario/boundary 语料段对两面为空（设计上
  yaml 面靠 cat.search 兜底，kind='api' 检索只能命中 target/desc 段）。新增
  `tests/test_doc_spec_yaml_mirror.py`（2 镜像守卫 + 1 检索可达性），防「检索语料
  与文档双源漂移」。
- **coverage_start**：两面补结构化覆盖起点——2026-12-12 生产 store 直查实测
  （`datastore.alt_bssaa_cn` 四族期档）：nevm 2025-01 / cpcatop 2025-07 /
  chinaiol 2026-01 / avc 2026-07，渐进回补中（3~17 期档）。

### Changed

- 文档引用补链：GUIDE §6.1 增 intel 两面用法与代码块；AI.md 常见错误对照表增
  「主体名靠猜=静默空表」行；README 宏观行补行业情报描述与 `macro.intel_list`
  深链。生成物（API.md/openapi/llms 等）随域 yaml 与 DOC_SPEC 变更同批再生成。

### Notes

- 罐头只拍 cpcatop 一族两面各一份（实拍即样本、不造数据）：非 cpcatop 族回放
  返回空表（与 live「该族当期无档」同语义，不伪造）。
- units 维持「逐行 unit 列自描述」既有设计，不强加族级 units 映射（yaml boundary
  已声明口径）。

## [4.36.1] - 2026-12-11

**补丁：文档渲染层静默丢料的四类同型缺陷（料源都在，只有出口缺席）**

4.36.0 修的是「门禁不覆盖」，这一版修的是「覆盖了但渲染层丢掉」——两类同属
「api_pack 里数据是好的，人读的文档与机器合同却缺席」，后者更难发现。

### Fixed

- **组合面的 `when_to_use`/`boundary` 从未进 API.md**：`composite_section` 只渲染
  docstring 正文，24 个组合面在 HTML 文档里没有「适用场景」与「边界」段
  （核心接口 237 处 vs 组合面 0 处）。料源在 `DOC_SPEC` 里一直是全的，纯渲染缺失。
  补渲染后 261 处（236 核心 + 24 组合 + 变体页）。
- **openapi 缺 24 个组合面**：`gen_openapi` 只遍历 `FRIENDLY_INDEX`，机器可读合同
  是 260 条而接口总数 283——而 `docs/API.md` 把 openapi 描述为「机器可读合同」，
  读者会以为全覆盖。现补 `_composite_paths()`，组合面带 `x-wmshare-composite: true`
  标记位（消费方得以区分「本地编排」与「单目录函数直通」）。
- **`market.fund` 的域能力描述张冠李戴**：能力总览对「0 个 L0 函数且无指标组」的域
  一律落写死的「公司档案：名称/行业/组织类型/上市日期」——那是为静态档案域设计的
  兜底。ETF 域九视图全在组合面，于是被写成「公司档案」，与域自身 description
  （「产品档案、净值、份额、分红、持仓…九视图」）直接矛盾。改用域 description 首句。
- **`filings.list` 的 `kind` 枚举静默丢失**：`disc.filings.yaml` 里 `type_key` 的
  `enum: [all, annual, semi, quarter]` 是全库**唯一**的 `enum:` 声明，因门面参数
  改名 `kind` 而 `_PARAM_ALIASES` 无映射，api_pack 的 `options` 为空、参数说明退化
  到通用兜底。补 `"kind": ("type_key",)` 别名后枚举恢复结构化罗列。

### Notes

- 新增 `tests/test_doc_rendering_completeness.py`（4 例）钉住上述四条：组合面
  boundary 原文必须出现在 API.md、openapi 的 path 集合必须 ⊇ api_pack 全量接口、
  能力总览不得再落写死兜底、`filings.list.kind` 的 options 必须完整。四例在旧生成器
  下**全部红**（已实测反证），新生成器下全绿——不是空转测试。
- 旧数字校正：`tools/gen_openapi.py` 头注「44 个方法」（实际 283）、
  `tests/test_when_to_use.py` 注释「205 docs_visible」（实际 260）。
- 依旧零接口行为变化：不改任何返回值、字段、单位、签名；本轮只动渲染与文档。

## [4.36.0] - 2026-12-11

**Minor：接口质量债清偿——组合面进棘轮 + 133 面成本档回填 + 三条规范承诺落地**

一次「把自检机制本身修好」的发版：不改任何接口的返回形态与数值，只让门禁
真正覆盖它声称覆盖的东西，并把「规范写了但没人查」的三条规则落到机器判定。
**零新增 EC 消耗**——全部成本档取自 `docs/api_pack_samples.json` 里已支付过的
实拍值（该字段即生产 `metering.ec_cost`）。

### Added

- **`estimate_cost` 覆盖 133 个接口**（此前裸调用返回 `ec_lo=None`）：
  - 115 个核心面（`kline.last`/`moneyflow.board`/`equity.*`/`intl.*`/`macro.*`/
    `notice.*`/`forecast.*`/`dividend.*`/`screener.*` 等存量欠账）；
  - 18 个组合面（`etf` 九视图、`statements` 四表、`cbond` 四面、`kline.adj_factor`）。
  档位口径见 `_cost_models.py::_SAMPLE_TIERS`（点值 + ×[0.7,1.6] 区间 + 拍摄日 +
  样本参数），一条 `_cost_pre_rows` 分支统一出账。
- **门禁规则 R9/R10/R11**（`tools/validate_field_spec.py`）：把 `FIELD_CONVENTIONS`
  §2/§3 里三条「写着但从未实现」的规则落到机器判定 —— 信封 `as_of` 自证（ISO 且
  不晚于拍摄日）、实时价须 `last_` 前缀、分页模板 `pages == ceil(total/size)` 且
  `page >= 1`。正负例 18 例见 `tests/test_field_spec_sample_rules.py`（含 4 个实测
  误报源的排除断言）。
- **`tests/test_drift.py::test_inventory_anchor_is_self_consistent`**：CI 看不到
  `../script` 时 extractor 检查必然 SKIP，本用例补一道**锚点自洽**防线（`upstream_rev`
  是合法 commit SHA、`function_count` 与实测一致、目录函数全部可回查 inventory），
  挡住「手改生成物却忘了升锚点」。
- **`tests/test_live.py::test_cbond_report_live`**：`cbond.report` 此前是唯一没有
  live 调用点的组合面（`_MISSING_COMPOSITE_LIVE_DEBT` 唯一剩余项），现补信封六键与
  `as_of` 自证断言，该债务清零。

### Changed

- **组合面纳入成本棘轮**（`tests/test_cost_models_coverage.py`）：扫描面从
  `FRIENDLY_INDEX` 扩到 `FRIENDLY_INDEX ∪ COMPOSITE_METHODS`。此前 24 个组合面
  完全在棘轮之外——这是 `INTERFACE_SPEC` §1.5 六条门槛⑥「EC 成本模型登记」
  整类失守的根因。同时新增 `test_none_debt_ledger_is_exact`：账本与实测**精确相等**，
  补了档不销账同样红。
- **`validate_doc_spec` 扩扫 composites**（`tools/validate_doc_spec.py`）：此前只遍历
  `interfaces`，新组合面漏 `when_to_use`/`boundary` 可静默通过。扩面后立刻抓出
  `cbond.article`/`figures`/`report` 三面只有 2 条场景（<3 条硬红线），本批补齐各
  1 条任务句。
- **`_PARAM_ALIASES` 补 `dimension → dim`**（`tools/gen_api_docs.py`）：`segments.history`
  的门面参数叫 `dimension`、目录 yaml 叫 `dim`，未登记别名导致 yaml 的
  `options`（business/products/region）与 desc 全部静默丢失，api_pack 参数表
  只剩通用兜底。`index.bars` 的 `freq` 同步补 W/M 枚举。
- **台账数字校正（8 处自相矛盾）**：
  - `docs/BACKLOG.md`：allowlist「136 / 251」→ 实测「43 / 196」（同文件上方早有
    「136 → 41」，两处互相打架）；
  - `docs/INTERFACE_REVIEW.md` / `docs/BACKLOG.md`：R7 统一为实测 **105**；
  - `AGENTS.md`：`validate_doc_spec` 覆盖「205 docs_visible」→ **260**（含 24 组合面）；
  - `docs/COMPATIBILITY.md`：「六个生成物」→ 七个（实列 7 项）；
  - `docs/FIELD_CONVENTIONS.md`：`tools/check_data_freshness.py`（**该文件不存在**）
    → `.internal/audit_freshness.py`（真实存在，进 CI 的是手动发版前跑）；
  - `docs/INTERFACE_SPEC.md` §6.4：`RANGE_DEBT`（**该常量不存在**）→ 实际四个
    `*_DEBT` 常量；
  - `docs/FIELD_CONVENTIONS.md` §1 规则 3：`num` 从禁用裸名移除（它是既定的股数
    量词后缀，`SHARE_WORDS` 一直归它为股数类，实现从未拦它——以实现为准）。

### Notes

- **两条真缺陷冻结待 5.0.0**（`tools/field_spec_allowlist.json` +2）：
  `kline.live` 自述「含当日实时价」却输出 `close/open/high/low`（`FIELD_CONVENTIONS`
  §5 反例①同款）；`macro.query` 信封 `as_of` 承载期次标签（`"2026:M10"`）而非
  `YYYY-MM-DD`。两者改名/改语义都属破坏性变更，按 COMPATIBILITY 只能进 MAJOR。
- **规范可信度教训**：R9–R11 自 2026-12-05 就写进 `FIELD_CONVENTIONS`，但
  `validate_field_spec.py` 一条都没实现——「规范承诺了但没人查」比不写更糟，
  评审会误以为已覆盖。此后本仓任何「必须/硬门禁」措辞都要能指到具体规则 id 或
  测试用例，否则只能写 SHOULD（已写进 `FIELD_CONVENTIONS` §7 结尾）。
- 本批**不含**：223 个 legacy 样本重拍（启用 `shape_fp` 漂移检测）、R7 声明批
  ~45 面、12 个回放 baseline 块、thbj 四族 PROPS 修复——均已登记 BACKLOG，
  需要联网重拍或生产写，单独确认。

## [4.35.1] - 2026-12-11

**补丁：README 档位节去重精简（机制说明下沉 LIMITS.md）**

### Changed

- README「账号档位与权益」节精简：删掉与 `docs/LIMITS.md` 重复的三段说明
  （双产品线引语、`wm_open_*` 自建应用钱包、会员 ≠ 充 EC）——同一件事在公开面
  只说一处，README 只留四行档位对照表 + 匿名边界 + 默认 AppID 一句 + 权威入口。
  机制口径未丢：`docs/LIMITS.md` 完整保留默认应用 vs 自建应用、会员 vs 充 EC、
  三个钱包不互通、单次算力上限四条。
- 守卫测试同步收口：`test_readme_tier_links_are_authoritative` 的机制词检查改为
  「README 或 `docs/LIMITS.md` 至少一处在讲」（防的是机制从公开面彻底消失，
  不是逼 README 复述）；`test_readme_tier_table_separates_api_from_pages` 相应
  只保留 README 内确有落点的三个词。零代码与接口行为变化。

## [4.35.0] - 2026-12-11

**Minor：行业情报 LIST 族名单面 + 时序面（`macro.intel_list` / `macro.intel_series`）**

### Added

- **`cli.macro.intel_list(family)`** 行业情报当期名单长表：四个在更新族
  （`avc` 奥维家电品类月度 / `chinaiol` 产业在线家电产销月度 / `nevm`
  新势力月交付 / `cpcatop` 乘联会厂商排行）此前只有「按名取单值」点查面，
  **列不出当期有哪些主体、取不到多期序列**。返回长表
  `family/period/name/metric/metric_value/unit`——逐行 `unit` 自描述
  （万台/亿元/辆/万辆/ratio/rank），跨族禁加总。
- **`cli.macro.intel_series(family, name, metric, n=24)`** 单主体单指标多期序列：
  `period` 升序（旧→新）；**`n` 是期档数不是行数**（每期档内含当期全主体行）。

### Changed

- 长表数值列命名 `value` → **`metric_value`**（`FIELD_CONVENTIONS` §1 黑名单
  禁用裸 `value`；与 `macro.query` 既有列同形）。
- 同比类字段**原值透传**：清洗层已是小数（`-0.165` = -16.5%），不二次 ÷100。

### Notes

- 仅覆盖 4 个在更新族。另两族源已停发不在 `family` 枚举内：新势力周销量
  （自 2025-09）、手机品牌周份额（自 2026-09）；旧点查接口保留历史末档。
- `period` 是数据期不是发布期；`avc` 当期可能只有 1 个品类在榜（源侧覆盖窄）。
- 主体名须与披露原文精确匹配（`比亚迪汽车` 不能写 `比亚迪`）。

## [4.34.1] - 2026-12-11

**补丁：segments.collection 样本口径声明去厂商名（站点 denylist 闸实证拦截）**

### Changed

- 上游 `segments.collection` note 字段措辞中性化：口径声明去掉行情终端
  厂商名（保留 `$INCOME_STRU_*` 指标族名，公开面零竞品名纪律）——真实
  样本随行透出，重拍同步；零代码行为变化。

## [4.34.0] - 2026-12-11

**Minor：经营分部两源合集收编 + 宏观量价 28 码补口（电价 14 省/CCTD/农产品批发价）**

### Added

- **`cli.segments.collection` 经营分部两源合集**：clean 标准清洗截面 × rptdom
  年报自研结构化并列——`rows` 两源混排（源生字段不换算不重名），双源同键行带
  `cross_source`/`xg` 勾稽组；`sources`/`completeness`/`note` 自说明。
  实测 ≈10.7K EC/股（2026-12-11 probe，中耗档，成本模型实测档已入
  `estimate_cost`）；`limit` 1–30、`years` 多期显式。
- **电网代购价新增 14 省**：`$BJ/GS/GX/GZ/HA/HN/HL/JL/JS/NX/QH/SH/XJ/ZJ_PX_AGENCY`
  （元/MWh，月频）——清洗档在库经真实引擎实证；山东/云南配置在册但清洗档
  未落库，如实不注册（数据到位后补）。
- **`$CCTD_SPOT`** CCTD 动力煤现货价 5500K（元/吨，日频）。
- **农产品批发价日报 `$PFSC_*` 13 码**：猪/牛/羊/蛋/鸡/28 蔬/6 果/四水产均价
  （元/公斤）+ 农产品批发价格 200 指数 + 菜篮子指数（日频）。

### Changed

- **notes 白名单域合同化落点声明**（fund.statements v1.10.0）：OPS_TBL 实数
  **11 个 notes.* 域**（原记 10 系笔误）；动态列单位随 columns 目录运行时
  自描述=契约本体；**`notes.executives` 的 `remuneration` 列=万元**（装配器
  元→万元归一，全经营域唯一非元金额列）显式入 notes。
- 上游 macro 域单测同车（精确表优先于 BJ_ 前缀回归 + 新码解析 + 采样频率
  声明）；metric-memo-catalog 同批再生成（2990→3029 码）。
- 「容易增加」盘点结论登记 BACKLOG（T1/T2/T3 池 + postalupu 库空/山东云南
  清洗档未落剔除归因 + sw.metric 等回填维持 DEFERRED）。

## [4.33.0] - 2026-12-11

**Minor：机构持股明细补基金维度两键（fund_code / netvalue_ratio）**

### Added

- **`equity.query_institution_detail` 行新增 `fund_code` 与 `netvalue_ratio`**：
  基金行（`fund_code` 非空，与 `org_type=01` 一一对应）现在可以直接回答
  「哪些基金进了这只票的前十大股东、各占该基金净值多少」；非基金行两键缺省
  （不伪造空值）。`netvalue_ratio` 源为百分数（`"1.33"`=1.33%），SDK 已归一为
  小数；`units`/`ranges` 契约同步声明（0~1，双十红线上界护栏）。
- 边界如实声明：该口径只覆盖进入前十大股东名单的机构/基金行，
  **不是全市场基金持仓映射**——全量公募逐基金持仓属上游另一采集链路
  （见 docs/BACKLOG.md 立项书）。

### Changed

- 上游规范化行合同与 memo 缓存键同步（v4→v5，行形状变更）；
  目录 returns 字段、api_pack / API.md / openapi / llms / INDICATORS 生成链再生。
- 上游窗口助手修复：带 `begin`/`end` 的区间查询此前会把**闭区间末日整日丢掉**
  （报告期行时间成分不在当日零点，`endTs` 零点截断），涉及机构持股明细等
  14 个面——现在 `end=当日` 恒含当日数据（本版 live 冒烟已加回归锁）。

## [4.32.3] - 2026-12-10

**补丁：对外文案内部实现名清零（纯文档，零行为变化）**

### Changed

- **内部存储键形态改业务语言**：`estimates.query_reports` 四腿说明不再出现
  `cn.research_report.LIST.<股票码>` 类存储键（改述为「个股腿按股票码取、行业腿按
  行业码取、策略/宏观腿共享按发布日倒序的序列」）；`market.us_macro` 说明不再出现
  `eco.macro / fred.LIST.{id}`、`xs/data/fred/topics.json` 与「store 硬顶」表述
  （改述为「按原生频率分片」「内置静态主题包」「服务端单次硬顶」）。
- **档案表名出说明**：`fund.indicators` profile 组 caliber 与 `stocks.query_list`
  成本说明中的 `ref.info` 改为「公司档案／档案点查」。生成链
  （API.md / api_pack / llms-full / INDICATORS / openapi / _generated）同步再生，
  公开产物零内部名残留。

## [4.32.2] - 2026-12-10

**补丁：财报族文档与行为自相矛盾修正（纯文案，零行为变化）**

### Fixed

- **`statements.balance/income/cashflow/indicators` 文档仍写旧行为**：方法
  docstring 的「cn: 同名／科目映射由消费侧负责」与 4.32.0 起的实际行为矛盾
  （SDK 门面已用注册表把 `cn` 替换为真中文名，未登记科目保持键名回显）；
  行说明补 `cn` 列（`k=科目原文，cn=中文名，vals=各期值`），未命中反查指引
  指向 `statements.fields`。
- **类文档过期架构描述**：「一次 ``store.query`` 窗口批量取回」已不成立
  （4.31.1 合并后 statements 改道平台读取脚本 `sys/statements/read.xs`，
  SDK 不再外发 `store.query`）；「不知道英文键怎么办」三条路的版本归属
  4.31.0 → 4.32.0，并注明不经 SDK 的直连调用（官网测试面板/直连 API）
  看到的是服务端键名回显。`_stmt_xs` 模块头与 `statements_fields.yaml`
  头注释同步。

## [4.32.1] - 2026-12-10

**补丁：财报透视 cn 中文名真正生效 + margin.leverage 实测成本档入包**

### Fixed

- **`statements.balance/income/cashflow/indicators` 的 `cn` 列未替换成中文名**：
  4.32.0 引入的 `_statement_cn_map` 有两处缺陷——① 从门面的 `Session` 对象取
  `catalog`（Session 没有该属性，异常被降级吞掉 → 空映射）；② 把门面 `kind`
  （`balance`/`income`/`cashflow`/`indicators`）直接当注册表 `statement`
  （`bs`/`is`/`cf`/`kf`）传，`composite_cn_map` 恒返回空。两处都表现为
  「cn 静默退回键名回显」，用户看到的仍是 `totalEquity` 而不是「所有者权益合计」。
  现改为走 `wmshare.load()` + kind→statement 映射；补两条回归守卫
  （`test_statement_cn_map_kind_to_registry_statement` /
  `test_apply_statement_cn_replaces_key_echo`）。

### Changed

- **`margin.leverage` measured 成本档入包**（实测 2026-12-10 live 600900：
  20 行 9,908 EC / 60 行 18,831 EC ≈ 每行 223 + 固定底价；成本主体是分母侧
  日频网格 `$MV_FREE` 逐日对齐，非两融行数）。从 `_COST_NONE_DEBT` 出账，
  新增 `test_margin_leverage_measured_tiers_scale_with_days` 守住「随 days 缩放」。
  样本同批拍摄（`api_pack_samples` 286/286）。

## [4.32.0] - 2026-12-10

**接口/文档质量整改批：valid 家族收缩、时间参数全库补齐、在线测试全覆盖、财报科目中文名、目录对标 Datayes 九章重构**

### Removed

**重叠收缩例外（`docs/COMPATIBILITY.md` §3.5 第三例，2026-12-10 拍板：直接删除
不留窗口）。保留「移除指引桩」，调用即抛 `UsageError(code="removed")` 并给替代
写法，桩本体 5.0.0 摘除：**

- **`moneyflow.valid`** → `moneyflow.bars(symbol, n=...)`（自行过滤 `net_mf`
  非空行）。证据：与 `bars` 返回字段完全相同（date/net_mf/elg_net/lg_net/
  md_net/sm_net 六字段、金额=元）、无省成本价值（每行 ≈17.5 EC，与 bars 同行）；
  上游 `moneyflow.query_valid` 只是 `CONFT(query_bars, row_valid)` 一行谓词过滤，
  无独立数据路径；近 30 天生产用量 **24 笔**（同期 `moneyflow.query_bars`
  10,307 笔，占比 0.23%）、`ec_cost_used` 合计 0；examples/GUIDE/AI.md 零引用。

### Changed

- **valid 家族全库审核（结论入目录文档，不改代码）**：全库 4 个 `query_valid`
  中，`moneyflow.query_valid` 是唯一有 SDK 门面的（本轮移除）；其余三个
  `kline.query_valid` / `kline.query_valid_adj` / `bonus.query_valid` **本就无门面**，
  只是 `CONFT(主面, row_valid)` 一行谓词——在 `market.kline.yaml` /
  `disc.bonus.yaml` 的条目补 `when_to_use`/`boundary`，明写「过滤语义 =
  row_valid 谓词，直接调主面后自行过滤等价，无独立数据路径」。

### Added

- **`cli.margin.leverage(symbol, days=250)`** — 个股杠杆率（融资余额 ÷ 流通市值）
  日频序列：`{date, fin_balance, float_mv, leverage_ratio, close, amount}`，
  金额=元、`leverage_ratio`=小数（0.0153 = 1.53%）。对标平台「资金流向·杠杆率」
  页（专业版四组页签中此前唯一无 SDK 入口的数据）。**分母固定用流通市值**
  （总市值含未流通股本会系统性压低、自由流通市值会明显抬高，两者都与主站
  「杠杆率(日)」对不上，600900 2026-11-17 实测 114.46 亿 ÷ 7487.27 亿 = 1.53%）；
  骨架是两融披露日（只在交易日有档，天然过滤周末/节假日），缺报日如实缺行、
  不补 0。上游新增 `sys/margin/leverage.xs`（不并入 `margin.query`——分母不在
  两融源，需日频指标网格对齐）。
- **`cli.statements.fields(statement=None, keyword=None, status="active")`** —
  科目字典（零 EC 离线元数据面）：注册表 480 条 active 科目的
  `id / cn / composite / statement / section / unit_kind / note_code / tree_code`。
  **「不知道英文科目名」的正面解法**：`fields(keyword="应交税费")` → `taxPayable`。
- **`cat.search` 新增「财报科目」结果段**（`kind="statement_field"`）：中文名/
  键名命中返回行键与所属报表，并 `hint` 指到 `cli.statements.fields`；CLI
  `wmshare search 应交税费` 同步支持。
- **`StatementsAdapter.by_cn()` / `composite_cn_map()`**：中文科目名反查与
  按表导出的 `composite 键 → 中文名` 映射（`_stmt_xs` 透视 `cn` 列的料源）。

### Changed

- **财报透视 `cn` 列从「键名回显」改为真中文名**（`_stmt_xs` 注入 `CN := {...}`
  映射）：此前 `balance()` 返回 `{"k": "totalAsset", "cn": "totalAsset"}`——
  消费方看到的是键名而不是「资产总计」，这是「不知道英文名是什么科目」的直接
  成因。注册表未登记的列回落键名本身（覆盖不足时不编造中文名）。
- **可选参数传 `None` 视为「未提供」**（`Client.call` 参数校验，行为放宽）：
  此前 `begin=None` 会撞「参数需要 string，收到 NoneType」——门面把可选区间参数
  统一以 `None` 透传时无法通过。现在非必填参数传 `None` 直接剔除（不落 XS 字面量、
  不触发类型校验），必填参数传 `None` 仍报错。签名不变的行为放宽（MINOR），让
  「有默认值的参数显式传 None = 用默认」成立。
- **时间参数全库补齐（25 个门面新增可选 `begin`/`end`）**：`margin.query`、
  `toplist.by_symbol`/`seats_by_symbol`、`blocktrade.by_symbol`、
  `holdertrade.by_symbol`、`limitlist.by_symbol`、`equity` 家族 19 面
  （`query_holder10_history`/`query_holdernum_history`/质押 2/解禁/机构 2/沪港通/
  国家队/公司投资 3/高管增减持/回购/重组/关联交易/一致行动人/担保/诉讼/处罚）。
  全部为**可选参数**（签名向后兼容，MINOR 允许）：区间在库侧下推
  （`store.find` 的 `$gte/$lte` 或 `store.query` 的 `startTs/endTs`，V2 已有
  `idx_symbol_ts_desc` 索引，零回填），与 `limit`/`limit_periods` 同时生效。
  上游同步改 `sys/{margin,toplist,blocktrade,holdertrade,limitlist,equity}/*.xs`。
- **目录重构：13 章 → 9 章，对标 Datayes 一级分类**（站点左树与 API.md 分章同源）。
  `财务数据`（statements/indicator/segments/valuation/dividend/forecast）→
  `股本股东`（equity/holdertrade/financing/workout）→ `A股数据`（kline/screener/
  backtest/moneyflow/margin/calendar/stocks/toplist/board/blocktrade/limitlist/info）
  → `公告与研报` → `指数与行业` → `宏观` → `ETF` → `转债与衍生` → `港股与美股`。
  首三章即用户最常取的「财务 / 股东 / 行情资金」。收敛动作：取消「参考数据」章
  （info 1 面迁 A股·个股资料）、「财经语料」章（4 面迁公告与研报）、四个小资产章
  合并为「转债与衍生」；`sw` 从财务迁「指数与行业」、`forecast` 从披露迁
  「财务数据」；`equity` 整章提升为「股本股东」（**不拆命名空间**——拆分会
  破坏 `cli.equity.*` 兼容）。接口级组名同步重切：`equity.query_exec_change*`
  从「高管与员工」并入「股东增减持」，「解禁回购与重大事项」拆为「解禁与回购」
  +「并购与重大事项」（对齐 Datayes 与专业版页签口径）。
- **`llms.txt` 域描述截断阈值 72 → 200 字**：原阈值把 `corp.equity` 的
  「公司投资/回购/解禁」整段切掉——这是「股东数据/公司投资看不到」的另一成因
  （llms 是 AI 检索索引面，截断后半句能力词等于让 AI 查不到那些接口）。
  域描述同步补「公司投资（募投项目/长期股权投资/委托理财/证券投资）、重大合同」。
- **`equity.query_hgt` 补「互联互通 / 北向资金持股」同义名与 when_to_use**：
  能力早已存在（`query_hgt`），但目录里零命中「互联互通」——用户按专业版页签
  名称搜不到。同批给 `market.margin.yaml` 的 `margin.query` 补杠杆资金问法。

### Fixed

- **在线测试覆盖：8 个「不支持测试」面 → 0**（用户口径「所有接口都应该支持测试」）。
  三档分流：① **多步顺序回放**（`stocks.limit_price_history` 2 步定步数面）；
  ② **本机计算面诚实标注**（`cbond.daily/article/figures/report`、`backtest.run`
  ——eval 次数随数据变化或含本地出图，`test=null` + `test_note` 说明原因 +
  可复制示例）；③ **离线静态期望**（`statements.note_codes`、`statements.fields`,
  `test.kind="offline"`，0 EC 直接展示前 5 行实际值）。开放平台
  `InterfaceTestPanel` 支持 `steps` 顺序 POST 分栏展示、`test_note` 渲染与离线表；
  `test_api_pack_contract` 新增全量闸——成页接口不允许 test/test_note/example 三空。
- **站点页面内导航滚走即消失**（用户第 7 条）：根因是栏 wrapper 被父级
  `items-start` 压成内容高度（sticky 的包含块塌缩），CSS `.app-sticky-aside`
  的 `align-self: start` 同病。三处栏 wrapper 与 CSS 全部改为 `stretch`，
  `ApiDocsSidebar`/`ApiDocsPage`/`DocsPage`/`DocsAnchor` 右侧目录滚动到底仍可见。
## [4.31.1] - 2026-12-10

### Fixed

- `cli.statements.indicators()` 的平台脚本参数改为单数 `indicator`；4.31.0
  把 API 复数名直接透传，命中 `statement must be income|balance|cashflow|indicator`。
  新增 `test_statements_translation` 断言，避免复数名再次回流。

## [4.31.0] - 2026-12-10

**statements 全量切平台 `sys/statements` 封装**

### Changed

- `cli.statements.balance/income/cashflow/indicators` 改为发送
  `ARGS(..., xs.call("sys/statements/read.xs"))`，由平台脚本在 trusted catalog
  内读取 `fin_*` 宽表；外部请求不再直接出现 `store.query`。
- 保留单票门面拦截（传列表会报错）；返回形状、期次键（`YYYY-Qn`）与
  `period=annual|quarter|both` 语义不变，`both` 仍为单次窗口双视图。

### Fixed

- 适配开放平台 `store` selector 收敛：旧路径在 deny preset 下会返回
  403 `POLICY_DENIED / denied_selector`；新路径在标准应用上正常返回三表/指标。

### Docs

- 公开接口文档移除 `store` 读取措辞与 raw store 示例，数据来源统一中性化。

## [4.30.0] - 2026-12-10

**涨跌停/炸板榜新域：limitlist 两面收编（对标最大漏项销账；上游同日完成 2020-06 起全史回补）**

### Added

- **`cli.limitlist.by_date(trade_date, limit=100)`** — 指定交易日全市场涨跌停/
  炸板榜：一次调用取全榜（U=涨停/D=跌停/Z=炸板随行区分，不做榜别参数拆分——
  客户端按行过滤零成本）；逐行携带首末封板时间（HHMMSS）/炸板次数/封单额/
  炸板额/连板天数/连板统计（x/y）/行业/双市值，缺失键=该榜别不适用（诚实缺列）。
  率=小数（上游百分数已换算）、额=元、日期=ISO。
- **`cli.limitlist.by_symbol(symbol, limit=100)`** — 单票涨跌停/炸板历史：
  连板史与封板强度复盘；上限 200（SDK 侧同帽预检，超限抛 `LimitError` 且
  零 EC）；门面统一 date 升序。
- **覆盖期 2020-06-01 起**——上游采集任务同日完成 2020-06 以来逐日回补
  （锚点 2020-06-01/2021-06-01/2023-06-01/2025-12-01/2026-12-09 live 探针
  全 HIT 后才收编；回补前库内仅有 3 个交易日，「宁缺毋滥」不交付）。
- 与 `board.limit_pool`（2025-04-15 起、status 枚举参数、streak 连板数）互为
  补充：limitlist 独有首末封板时间/炸板次数/封单额/连板统计/行业/双市值，
  起点回溯至 2020-06（连板梯队回测/历史涨停统计的可用面）。

## [4.29.0] - 2026-12-10

**专业版补口第二期：重大事件收编 + 融资事件新面；随车修复 policies 隔离拒绝与公开面暴露清零**

### Added

- **`cli.notice.major_events(symbol, limit=200)`** — 重大事件清单（A 股）：
  专业版「舆情公告·重大事件」页同源口径，每行含 `major`（重大事件大类，页签
  分组口径）/`event_type`/`specific_event_type`/`level1` 一级内容摘要/
  `level2` 二级内容列表/`info_code`；时间锚=NOTICE_DATE。与 `by_category` 的
  14 公告类目**不是同一分类体系**（boundary 写明勿混）；部分老票上游清洗档
  时点覆盖有限，行数 ≠ 事件全史。上游同批增强：`major` 字段补齐 + limit
  服务端下推（消除 LIST 全量回传的读放大）。
- **`cli.financing.events(symbol, limit=100)`** — 融资事件清单（首发/增发/
  配股/优先股统一事件行，`kind` 区分；金额=元）。专业版「融资分析」页同源
  （清洗采样档相邻重复折叠为事件行）。覆盖边界如实声明：采样档对老票/旧
  事件时点覆盖有限，行数 ≠ 完整融资史。
- **`cli.financing.bonds(symbol, limit=100)`** — 债券发行清单（含可转债转股
  条款：转股价/转股期；`notice_date` 事件锚）。可转债二级市场面仍走
  `cli.cbond`（两域互补不重叠）。
- **批量指路批：全接口「多票→批量」提示面全覆盖**——生产日志实证 AI 逐票循环
  `indicator.metrics`（全市场 ≈5,691 次 / ≈45.6 万 EC，screener 同款 1 次 ≈227 EC）。
  DOC_SPEC 64 条边界按批量能力分类统一指路（可批量面 `batch_all('<fn>', codes)`
  句式；statements/etf/futures 等无批量口面诚实标注勿传列表）；22 个组合面
  docstring 同步（API.md 正文渲染源自 docstring）；SKILL §4 决策树/AI.md 错误
  对照表/GUIDE §2.7 意图表/MCP 九个单票工具描述补批量指路；三处「教逐票」
  反模式文案清零（client.py 报错「全市场指标请逐票调用」、gen_api_docs
  「没有批量入口」、min_bars「全市场遍历请逐票发起」）。
- **单票门面传列表响亮拦截**——两类静默隐患变带批量指路的报错：直连 eval 面
  （statements 四表/indicator 族/valuation.hist_stats/notice.find/info.profile）
  此前把列表 `str()` 进脚本且 `infer_market(list)` 误判 us（损坏请求烧 EC）；
  布尔门面（screener.screen_* 8 个、notice.has_buyback/has_reduction、
  kline.is_etf）此前把 BatchResult 包成恒 True（静默错值）。守卫
  `_require_single_symbol` 在任何网络访问前拦截，11 个单测钉住。

### Removed

**重叠收缩第二例（`docs/COMPATIBILITY.md` §3.5，2026-12-10 产品拍板：直接删除不留
窗口——单期无锚面「没用的接口留着反而让人误解」）。两个同名门面保留「移除指引桩」，
调用即抛 `UsageError(code="removed")` 并给出替代写法，桩本体 5.0.0 摘除：**

- **`segments.region`** → `segments.history(symbol, dimension="region", n=1,
  sampling="quarter")`。证据：分地区明细行带 `period/end_date` 期次锚点（本面
  参数锁死最新一期，上游实现用 `*_LAST` 快照码族）；本面 clean 口径虽带
  `report_sas` 锚，但境内外两桶聚合+同比是 history（per_stock 明细）没有的
  衍生口径——**聚合口径随面移除不保留**（拍板知情选择），境内外占比在明细行
  按披露名目归桶；近 30 天生产用量 SDK 直调 48 笔（≈1.6 次/日）、EC 均值 341
  （318–549，2026-12-10 生产日志 probe）。script 侧 `query_region` 转 internal
  （snapshot 地区维内部后端，skillhub skill 内部调用不受影响）。
- **`segments.income`** → `segments.snapshot(symbol)["income"]`（同口径标签行）
  或指标层 `revenue_mix` 指标组。证据：上游 `$INCOME_STRU_*` 是 symbol 快照、
  非 SAS-keyed，**源侧无报告期维度**（加时间参数不可能），且本面返回连期次/
  时点锚都没有；近 30 天生产用量 SDK 直调 19 笔（≈0.6 次/日）、EC 均值 207
  （201–243）。script 侧 `query_income` 转 internal（snapshot 标签维内部后端）。
- **MCP**：`wmshare_segments` 移除 region/income 动作（错误信息列现存动作）。

### Fixed

- **`statements.policies` 在原始库隔离后对用户拒绝（4.28.0 引入的回归）**：
  SDK 曾在客户端拼 `store.find` 直读提取库，服务端隔离 enforce 后该门面被拒
  （HTTP 500）。改为 `ARGS` + `xs.call` 转调专业版「会计政策」页读面，门面
  签名与返回五键合同不变（600519/000858 双样本对拍验证）。
- **financing 新面字段契约欠账（随车修，面未发布前改名零破坏）**：
  `financing.events`/`financing.preshares` boundary 补时点声明（非实时，清洗
  采样截面；R4）；`financing.preshares` 裸字段 `price` → `issue_price`（R5；
  SDK 门面映射上游裸键，`_raw=True` 保留原键，样本已重拍）；
  `extract_from_scripts` 发布白名单补 `financing`/`limitlist` 两 ns（in_scope
  暴露面门禁修复），inventory/metrics/metric_taxonomy 随上游 rev 重生成；
  上游 `sys/financing/manifest.json` 同批补档（缺档致干净提取漏域）。
- **`financing.preshares` 的 `dividend_rate` 量纲修正（上游 ÷100）**：live 终验
  探针实锤上游 COUPON_DIVIDEND_RATE 原生百分数（600036 实测 4.81 = 4.81%），
  触发 SDK 量纲守护（声明 [0, 0.2] 小数）诚实拒绝——读面统一 ÷100 出小数
  （0.0481）；bonds 的 coupon_ir 经 600585/601398/000002 对照源生已是小数，
  不动。

### Security

- **公开面内部实现暴露清零**（红线：对外发布内容不暴露数据库名/表名）：
  catalog notes/stores、文档与生成物、CHANGELOG/SECURITY/COMPATIBILITY 全部
  中性化；BACKLOG 部署细节段脱密；`check_leak` 新增原始库命名前缀禁词防回归。

## [4.28.0] - 2026-12-09

**专业版页面补口批：龙虎榜席位明细上公开面 + `indicator.history` 拦截当前时点快照码**

### Added

- **`cli.toplist.seats_by_date(trade_date, limit=None)`** — 指定交易日的龙虎榜
  席位（营业部）明细。上游席位明细集合自 2012-01-04 起有数据、单日 ≈870 行，
  此前被登记为内部 helper 导致用户面不可达（而 `toplist.by_date` 的适用场景里
  早已写着「席位买卖明细」「游资动向」，属目录承诺但取不到）。一行 = 一席位
  一侧（同席位买卖各一行，单席位净额需按 `exalter` 自聚合）。
- **`cli.toplist.seats_by_symbol(symbol, limit=100)`** — 单票席位明细历史；
  单次上限 200 行（逐行收集按长度计费、超线性，超限受控报错不静默截断）。
- 两面均做客户端字段投影：`trade_date`→`date`(ISO)、带交易所后缀的代码字段→
  `symbol`(6 位裸码)、`side` `"0"/"1"`→`"buy"/"sell"`；率字段由目录 `units`
  声明 `percent` 驱动 `apply_units` 换算（全库单一口径）。`_raw=True` 跳过投影。
- `examples/48_company_research_flow.py` — 公司基本面研究动线（估值位置 →
  盈利质量与成长 → 季报轴 → 同业坐标 → 资金面），覆盖分位锚定 vs 序列锚定的
  区别与席位面/榜单面的分工。

### Fixed

- **`cli.indicator.history` 拦截当前时点快照码（静默错数据）**：`period=snapshot`
  的码（如 `$ROI_NERAST_1`，上游钉在最新交易日求值）多期取数会**逐期返回同一个
  常数**且无任何告警。上游 `hist_deny_reason` 只按码名前缀拦
  `_LAST`/`PCT_`/`FC_`/`DCF2`/`ID_`/`_AVG*`，覆盖不到这批；现按 taxonomy 的
  `period` 锚判定，一处收口全部快照码。报告期滑动码（`$TR_SQ`/`$PE_TTM`/
  `$ROE_TTM`）不受影响。

### Docs

- GUIDE 新增「两个会误导的口径：PEG 与 DCF」：`$PEG_NP`/`$PEG_DPPR` 的增速腿取自
  一致预期（`$FC_NP_CAGR3`）属**前瞻型**，不可用于历史回测；`$DCF2*` 的两段式
  参数在服务端**写死**（3 年 / 15% / 2.5% / 10%），只能同假设下横比、不能当
  估值结论。
- `market.toplist` 域：删除「席位明细上游无落库，不提供按席位查询」的错误声明
  （事实错误，已由本次收编纠正），并修正 `by_date`/`by_symbol` 的适用场景措辞
  （汇总额 vs 逐席位明细）。

## [4.27.0] - 2026-12-09

**文档可信度门禁 + 北交所换码 canonical（新增 `canonical` 字段与执行门禁；无签名/口径变更）**

起因：对标外部项目时复核自身，实证「文档示例抄了就错、CI 全绿」与「北交所旧码
读冻结档且不报错」两类问题。本版把文档代码块纳入执行门禁，并给离线检索补现行码。

### Added

- **文档代码块双闸门禁**（`tests/test_docs_code_blocks.py`）：
  - **语法闸**：README / `docs/GUIDE.md` / `docs/SOLUTIONS.md` /
    `docs/QUICKSTART_EN.md` / `docs/AI.md` 的每个 ```python 块都过
    `ast.parse(feature_version=(3, 11))`。
  - **执行闸**：默认用离线回放夹具执行，跑不通必须写 `# noexec: <可复核理由>`
    显式豁免（拒绝「懒得修」式敷衍：理由 <8 字即失败）。回放夹具未覆盖的块
    不算示例错，登记在 `test_fixture_gap_blocks_are_ratcheted` 的 baseline，
    **只降不增**。
  - 门禁强制 patch `wmshare.Client.from_env()`：文档示例普遍写
    `wmshare.Client.from_env()`，只注入 `cli` 会让它们构造真实客户端直接联网
    （实测把免费档每小时配额打爆，HTTP 429）——测试绝不联网。
- **`symbols_search` / `symbol()` 新增 `canonical`**（仅命中已换码标的时出现）：
  北交所 2025-10 起 `43/83/87xxx` → `92xxxx`（247 对，**映射非尾 4 规则**）。
  随包代码表是与生产同源的冻结快照兜底、有意保留旧码行，故离线检索到的是旧码；
  返回 `canonical` 让调用方拿到可用于取数的现行码。
- **随包 `_catalog/symbols/merged.cn.json`**：247 对旧→新对照，数据源与生产同源
  （`ref_info.data.acode`），由维护者同步。文件缺失/损坏时降级为「不提供
  canonical」，不让目录检索失败。
- **`docs/GUIDE.md` §2.2、随包 Skill §3** 补「北交所换码：取数用 canonical」
  说明。

### Fixed

- **文档示例：DataFrame 当 dict 取值（4 处，照抄必报错）**
  - `docs/GUIDE.md`：`cli.stocks.list()` 返回 DataFrame，示例写 `rows[0]`
    （→ `KeyError: 0`），改 `rows.iloc[0].to_dict()`。
  - `docs/GUIDE.md`：`[r["symbol"] for r in cli.stocks.list()]` 迭代 DataFrame
    得到的是列名，改 `cli.stocks.list()["symbol"].tolist()`。
  - `docs/GUIDE.md`：`res["data"]["rows"][0]` 同上（screener 的 rows 是
    DataFrame），改 `.iloc[0].to_dict()`。
  - `docs/GUIDE.md`：`hk.intl.query_ccass()` 上 `sorted(...)` 迭代 DataFrame，
    改 `.sort_values(...)`；同块的 `["data"]["points"][0]` 改 `["points"]["pe"].iloc[0]`。
- **文档示例：返回形态误述（2 处）**
  - `cli.valuation.hist_stats` 返回信封、统计量在 `data` 下，示例写
    `st['current']`（→ `KeyError: 'current'`），改 `["data"]`。
  - `cli.kline.min3s("600519", 600)` 超过 SDK 默认单次上限 500（→ `LimitError`），
    改 500 并注明「更大需 `Client(max_limit=...)`」。
- **`tests/test_docs.py` 的 screener 桩返回 list**：与真实 `data.rows` 是
  DataFrame 的形态不一致，把 README 的错示例焊成绿色。改返回 `pd.DataFrame`——
  这是「README 有 exec 仍漏错」的根因（该处注释记录过同类事故）。

### Notes

- `docs/GUIDE.md` 与 `docs/SOLUTIONS.md` 的两处「散文误入代码块」（blockquote
  嵌套、中文正文行）已改为标准写法，语法闸随之生效。
- `tests/test_docs_code_blocks.py` 的执行闸同时也是一份**回放夹具覆盖度清单**：
  当前 baseline 的 12 个块对应夹具尚未拍过的门面（`fx.*` / `us_macro.*` /
  `macro.reserves*` / `cbond.*` / 港美标的面）。补齐夹具后棘轮要求同步收账。

## [4.27.0] - 2026-12-09（同批续：覆盖起点 + 空结果原因）

### Added

- **`coverage_start` 结构化覆盖起点**（域 YAML 字段 → `docs/API.md`「覆盖起点」行
  → `docs/api_pack.json`）：回答用户「我这个日期查得到吗」。此前这条信息散落在
  `boundary`/`notes` 散文里，写了约 20 个接口、其余没写，AI 与人都要读中文猜。
  - `date` 为 `YYYY-MM-DD` 或 `null`；`null` 表示源头无稳定起点，`note` 必须写明
    原因（`validate_doc_spec` 新规则强制 ≥8 字，「没查过」不是理由）。
  - 首批 7 个接口：`board.market_breadth` / `board.limit_pool` /
    `moneyflow.hsgt`（2014-11-17）/ `moneyflow.market`（2026-06-29）/
    `stocks.suspend_history`（1999 起）/ `cbond.price_steps`（2008-01-02）/
    `text.cctv_daily`（2016-02-01）。
  - 棘轮 `test_coverage_start_coverage_does_not_regress` 看住已声明数只增不减。
- **空 DataFrame 带 `attrs["empty_reason"]="no_data"`**：空结果此前无任何说明，
  调用方无法区分「这只票确实没有」与「上游/缓存出问题」。只在空表时写，不改变
  列结构与 `to_dict`（既有下游零影响）。

### Docs

- `docs/FIELD_CONVENTIONS.md` 新增 §5.1（覆盖起点用法）与 §6.1（**硬约束 vs
  启发式**分级表）：给返回数据写断言前先分清类别——把启发式当硬约束会在数据
  正确时误报，把硬约束当启发式会放过真缺陷。`units.py` 的 7 条 CHECKS 逐条归类。
- `docs/INTERFACE_SPEC.md` §5.3 修正口径矛盾：`when_to_use`/`boundary` 原标 SHOULD，
  而 `validate_doc_spec` 实际硬 FAIL（<3 条即红），统一为 MUST；同时补
  `coverage_start` 行，并更新已过时的「体积预算约 15KB 余量」（实为约 5.5KB）。
- `FULL_SIZE_BUDGET` 755K → 760K（实测 754,510B，余量约 5.5K）。**下一批必须先
  减负再提额**——已在生成器注释与测试注释双边标注。

### Changed（随包目录上游同步）

- `_catalog/generated/` 重跑提取器：`upstream_rev` 9c08d020 → 613ceab9，
  `function_count` 477 → 479。上游新增两个带 `xs:catalog` 注解的公开面：
  `notice.query_major_events`（清洗层重大事件 6 族，事件大类由上游 `EVENT_TYPE`
  给出，**与 `notice.query_by_category` 的 14 类目键不是同一分类体系**）与
  `pdf_doc.locate_multi`。按「宁缺毋滥」登记进 `DEFERRED_SURFACES`（收编需专批：
  EC 实测 + 样本 + replay + 域 yaml 契约），**不对外暴露**。
- 这条同时消除了长期红的 `tests/test_drift.py::test_extractor_check_no_drift`：
  此前它在维护者本机（上游可见）必红，是 2026-12-09 之前就存在的欠账。
- `test_readme_documents_inventory_reconciliation` 改为校验「差额各段之和 ==
  inventory − 对外」，不再要求单一段落写死「N 个 internal helper」——差额构成
  会随上游变动（internal helper + 待收编公开面），写死会逼人改测试。

## [4.26.1] - 2026-12-09

**文档口径修订版：外部文档去除「离线目录」误导表述 + 数字/示例纠错（无接口与数据变更）**

### Fixed

- **外部文档去除误导性「离线目录」表述**：`README.md`、英文快速入门、GUIDE、
  AI/SOLUTIONS 文档与随包 Skill 统一改为「内置接口目录」；FAQ「数据能离线吗」
  明确回答「不能，行情财报全部在云端」，本地只提供可查询的接口清单。
  消除外部读者把「离线目录」误读为「数据可离线」的风险。
- **数字纠错**：英文快速入门示例数 46→47（实测 47 个编号示例）；README
  friendly API 登记数 247→249（249 核心 + 24 组合 = 273）；GUIDE FAQ 函数数
  377→455（与 README 对外口径一致）。
- **README 成本估算示例修正**：`cost_estimate("kline.bars", {...})` 改为关键字参数
  `cost_estimate("kline.bars", symbol=..., n=...)`，与真实签名 `(name, /, **params)`
  一致——原写法照抄会 `TypeError`。
- **测试 mock 与真实签名对齐**：`tests/test_docs.py` 的 `ReadmeClient.cost_estimate`
  改为 `(name, /, **params)` 同形签名，避免 README 代码块执行测试误报。
- 英文快速入门的示例查询词 `"股息"`→`"dividend"`，与英文文档语境一致。

### Changed

- 派生文档 `llms-full.txt` / `docs/changelog.xml` 等随源文档重生成，无漂移。

## [4.26.0] - 2026-12-09

**接口设计对标重整批：组合面字段级契约 + 附注族成本整形 + 锚点三分法 + 全量重审**

### Added

- **`statements.note_codes()`**：附注科目 53 码目录面（code/cn/anchors，零 EC 纯离线
  元数据，与上游 NOTE_BY_CODE 同源）——`notes` 的 `code` 取值表，对标外部科目目录面。
  friendly 计数 272→273（249 核心 + 24 组合）。
- **`statements.ops` 信封行投影**：`rows` 只保留列目录 keys + 溯源轴字段
  （period/product/product_raw/dimension_kind/entity_scope/filing_period/
  expense_category），上游透传的 14 个内部加工字段（TITLE/engine/lexicon/slice_key
  等）不再进用户面；`period`/`filing_period` 归一 ISO（剥上游秒噪声）。
- **`cbond.daily` / `cbond.report` 信封顶层 `as_of`**（=数据截止日，随包回带）。
- **组合面字段级契约**（api_pack fields，进 fields.json/开放平台/锚点门禁）：etf
  九视图、`statements.notes`、`statements.notes_index`、`kline.adj_factor`——组合面
  首次与核心接口同合同。
- **组合面方法级示例**（22 面，单行调用形态，过 validate_examples E2 参数校验）；
  组合面 wtu/boundary 合同补齐（statements 七面 + cbond 四面 + backtest.run +
  index.bars + kline.adj_factor + dividend.diagnose）。
- **锚点三分法**（FIELD_CONVENTIONS §2 正文化）：数据日/报告期/事件日锚白名单
  （事件日族 announce_date/ann_date/notice_date/pub_date/publish_date/file_date/
  lift_date/ex_date/record_date/pay_date 收编）+ 豁免类（诚实留空登记）。
  **R7 132→104 / R8 4**（棘轮只降不增）。
- **设计规范三硬规**（INTERFACE_SPEC §1.4-1.6）：目录设计对标四件 / 退役判据+
  双暴露禁令+组合面六条可用性门槛 / 缺省参数成本规则；全量重审结论
  `docs/INTERFACE_REVIEW.md`（D0-D4，含后续五批次路线图）。

### Changed

- **`statements.notes` 砍 ≈68 万兜底**：缺省期保留最近 4 个法定报告期候选点查
  （≈1.5-6 万，符合缺省参数成本规则），全 miss 诚实 `found=false` + `hint` 指引
  （显式传期 / `note_codes()` 查目录 / `notes_index` 摸底）——不再回落全量角标扫描。
- **成本档实测校准（2026-12-09 probe）**：`ops` 卡 memo 热 ≈2.7k（600497/600519
  双锚）、`ops_domains` ≈8k-11k（21 域）、`notes` 显式期热 ≈5k、缺省候选首中 ≈1k；
  `notes_index` ≈29.5 万（294,885×3 跨调用实测）——上游 memo 12h 热路径宣称实测未
  命中，文档改冷值口径（核查登记 BACKLOG）；`index.bars` 补成本模型（W≈5/M≈21
  交易日行模型）；`statements.notes` 缺省档 650k-1M→1k-60k、显式档下限 8k→5k。
- **字段规范化（canonical-only 别名政策，无别名期）**：`etf.rank` data `asof`→
  `as_of`；`etf.card` quote 块 `percent`→`pct_chg`。
- 旧版 `docs/INTERFACE_SPEC.md §1.3` 后新增 §1.4-1.6；`FIELD_CONVENTIONS §2` 升级
  锚点三分法；AGENTS.md 2.0 摘要同步。

### Removed

- allowlist 净销账：examples 22 条组合面 `example_missing` 冻结（示例接线后合规）
  + 17 条重拍后失效的 `sample_legacy`（4.25.0 批）——222→199 条。

## [4.25.0] - 2026-12-09

**接口收缩批：重叠接口移除（COMPATIBILITY §3.5 首例）+ 期次锚点/文档契约清欠**

### Removed

**重叠收缩例外（`docs/COMPATIBILITY.md` §3.5，2026-12-09 产品拍板：直接删除不留
窗口——「没用的接口留着反而让人误解」）。四个同名门面保留「移除指引桩」，调用即抛
`UsageError(code="removed")` 并给出替代写法，桩本体 5.0.0 摘除：**

- **`segments.products` / `segments.business`** → `segments.history(symbol,
  dimension="products"/"business", n=1, sampling="quarter")`。证据：history 是带
  `period/end_date` 期次锚点的行字段超集；两面近 30 天生产用量 **0 笔**、examples
  零引用；products clean 路径还有 600519 返回 0 行的正确性缺陷（BACKLOG 既有记录）。
  `tr_text`（披露展示串）已并入 history 行，替代后无字段损失。
- **`moneyflow.last`** → `moneyflow.bars(symbol, n=1)` 末行。证据：与 bars 返回
  字段完全相同、样本 EC 相同（120/120）、boundary 一字不差；近 30 天生产用量
  90 笔（≈3 次/日，6 个应用）。
- **`margin.latest`** → `margin.query(symbol, limit=1)` 末行。证据：字段与 query
  相同且样本 EC 倒挂（182 > 156）；近 30 天生产用量 109 笔（≈3.6 次/日，单一外部
  应用为主）。

### Added

- **`segments.history` 行补 `tr_text`**（披露展示串，如「2334.83亿」；clean 取
  props stdlist `text` 列、raw 取 Detail `Text`）——单期切片面移除后 history 成为
  行字段超集；memo 缓存键升 v2（行结构变更禁旧缓存）。script 侧
  `query_products`/`query_business`/`margin.latest` 转 internal（保留函数体，
  snapshot/平台页内部消费）。
- **ETF 九视图补 `when_to_use`/`boundary` 契约料源**（card/nav/share/div/
  portfolio/profile/premium/asset/rank 九面此前 wtu/boundary 全空）。

### Changed

- **信封 `as_of` 诚实回填（R8 清欠 12→4）**：`etf.card`（freshness 净值日）、
  `etf.nav`（最新净值日）、`etf.premium`（净值日）、`etf.div`（最新分红除权日）、
  `dividend.calendar`（窗口内最新公告日；空窗口诚实留空）、`dividend.decomp`
  （拆解窗口最末日）、`index.valuation`（最新采样点）、`macro.query`（最新报告期）、
  `valuation.hist_stats`（逐日序列最新点）。留账 4 面均有诚实理由：
  `dividend.diagnose`/`etf.profile`（模型快照/静态档案，无单一数据截止日——
  boundary 写明「不填调用时刻冒充数据日」）、`valuation.daily_basic_coverage`
  （隐藏面）。**绝不为过门禁填调用时刻。**
- **R7 期次锚点白名单增补**（`report_sas`/`goods_sas`/`clean_last`/`clean_last_q4`
  ——sas 系期次键本质是锚点）：`segments.region`/`snapshot`/`periods` 出账；
  加上移除的 4 面，**R7 基线 136→131、R8 基线 12→4**（棘轮账实一致）。
- **MCP**：`wmshare_segments` 移除 business/products 动作；`wmshare_market`
  移除 moneyflow.last/margin.latest 动作（错误信息列现存动作）。
- 文档引用同步：`examples/01_quickstart`、`docs/GUIDE.md`、SKILL 资金流行改
  `moneyflow.bars(n=1)`；错误码 `removed` 登记 ERRORS.md。

### Deprecated

- 无（重叠收缩例外直接移除，不留弃用窗口；常规弃用仍按 §3.1-3.3 流程）。

## [4.24.2] - 2026-12-08

**期次锚点补齐（P0 二期）+ 字段契约门禁 R7/R8**

### Added

- **`equity.query_capital_change` / `query_capital_change_at`** 行补 `end_date`
  （结束日期/变更日期/公告日期跨市场归一，10/13 位 epoch 经 TIME_FORMAT 转
  YYYY-MM-DD）；`_at` 回显 `annual`/`sampling`（收参数必回显）。
- **`screener.query`** 信封 `as_of` = serving 索引报价日（YYYY-MM-DD，缺省
  LatestIndexKey 路径；显式 `idx` 留空——未加载索引的 INDEX_INFO 会 500）。
- **`indicator.get` / `metrics` / `basic` / `financials`** 新增 keyword-only
  `with_asof=False`：True 时返回 `{value(s), as_of, period}` 信封（默认形态
  完全不变）；as_of=财报数据截止日、period=最近报告期（价格腿为最新收盘）。

### Changed

- `sw.*` 成员面成本档按加锚后重测更新（21 员白酒：share 3,978 / returns 7,809 /
  efficiency 2,953 / dividend 1,801 EC）。
- `api_pack` / `llms-full` 预算按合并后实测校准（1900K / 747K，见 tools 注释）。

### Fixed

- `segments.history` 缓存键补 `limit`（防小 limit 冷结果污染大 limit 调用）；
  segments 门面越界参数改 `UsageError`（dim/sampling/n/limit 不静默回落）。
- 门禁 R4 时点词「收盘」收紧为复合词，修「前收盘」子串假阳性；新增 R7/R8
  期次锚点存量 audit + `tests/test_period_anchor_ratchet.py` 棘轮（新接口无锚点、
  信封 `as_of` 空串即红；2026-12-08 基线 R7 136 / R8 12）。
- equity 归一缓存 v3→v4、概念成份缓存 v1→v2（输出形状变化防旧档）。

## [4.24.1] - 2026-12-08

**期次锚点批（P0 首批，目录锚 script@67581b27）**——给已有行补期次/数据日锚点，
让跨期对齐与「数据截到哪一天」可自证；不新增接口、不改既有字段语义。

### Added

- **`board.concept_members`** 行补 `trade_date`（行情数据日 YYYY-MM-DD）。
- **`equity.query_hgt`** 行补 `trade_date`（持股数据日 YYYY-MM-DD）。
- **`sw.valuation`** 行补 `as_of`（快照数据日 YYYY-MM-DD）。
- **`sw.share` / `sw.returns` / `sw.efficiency` / `sw.dividend`** 行补
  `report_period`（成员报告期 YYYY-QN）与 `period_mixed`（成员报告期是否混合）。

### Changed

- 上述 7 个接口实拍样本重拍（shape_fp 更新）；`board.concept_members` /
  `equity.query_hgt` 的 legacy 样本欠账销账，allowlist 减 2。

## [4.24.0] - 2026-12-08

**分部多期序列 + 期次锚点 P0 清欠 + 分钟/Tick 补全（单批多段）**

### Added

- **`segments.history`** 分部多期序列：business/products/region 三维 × clean/raw
  双源，行带 `period`/`end_date`/`report_type`/`dimension`/`source` 判别列与
  `total`（占比分母）；期次升序、期内收入降序；`n`(1–28)/`years` 显式/`sampling`/
  `limit`（按期截断）。冷态 7,918~21,814 EC、同 asof 复跑 828~1,357 EC
  （2026-12-08 生产实测，`model=measured`）；实拍 3,802 EC（000333 business 3 期
  6 行）。保留负值抵销行；`income` 维无历史（上游主营标签是 symbol 快照），
  rptdom 原文多期走 `statements.ops`。
- **`cli.kline.trades_today` / `min3s` / `min_bars_coarse`**：当日 3 秒成交快照
  （time/last_price/volume/trades/side，CN 限流回落公开逐笔源）、3 秒 K（桶
  OHLC/量/笔数）、CN 5/15/30/60m 长周期兜底（最多 1023 根）。三者均单票按需、
  不落库；3s 是快照不是逐笔/Level-2。端点字段 canonical 化（time/last_price），
  默认 limit=500 受 SDK 单次上限保护。
- **`cli.kline.min1` / `min_bars` 补 OHLC**：min1 桶新增 open/high/low/quality
  （实时 15s/5s 采样，quality=sampled）；min_bars 最近 5 个交易日读时回补精确
  OHLC/缺口（CN 优先公开 1m 源，港美/指数/转债走 trends2），新增
  volume_delta/amount_delta/quality/ohlc_source 字段；更早仍为 close+累计量额
  （quality=sealed），不伪造 OHLC。读窗口对齐 120 天。
- **P0 期次锚点（14 接口，纯加法）**：`equity.query_hgt.trade_date`、
  `query_capital_change(_at).end_date`（`_at` 回显 annual/sampling）、
  `sw.valuation.as_of`、`sw.share/returns/dividend.report_period+period_mixed`、
  `sw.efficiency.report_period`、`board.concept_members.trade_date`、
  `screener.query` 信封 `as_of`（serving 报价日）、
  `indicator.get/metrics/basic/financials` 新增 keyword-only `with_asof=False`
  （True 时返回 `{value(s), as_of, period}`，默认形态不变）。

### Changed

- `estimate_cost` 补分钟/Tick 四档（2026-12-08 live）：min_bars 400~1000、
  trades_today ≈50 EC/行、min3s ≈12.3k/次、min_bars_coarse ≈44 EC/行。
- 分部域 `cost/margin/ratio` 量级守护放宽：负 cost / 负值抵销行 / 负 ratio 是
  真实会计口径（601398 region cost -2,200 万、600585 ratio 1.2775 实测）。
- `sw.*` 成员面成本档按加锚后重测更新（21 员白酒：share 3,978 / returns 7,809 /
  efficiency 2,953 / dividend 1,801 EC）。
- `api_pack` / `llms-full` 预算按先例提额（1900K / 745K，覆盖期次字段、样本与
  分钟/Tick 面；合并后实测见 tools 注释）。

### Fixed

- `segments.history` 缓存键补 `limit`（小 limit 冷结果污染大 limit 调用）；
  门面越界参数改 `UsageError`（dim/sampling/n/limit 不再静默回落）。
- 门禁 R4 时点词「收盘」收紧为复合词，修「前收盘」子串假阳性；新增 R7/R8
  期次锚点存量 audit + `tests/test_period_anchor_ratchet.py` 棘轮（新接口
  无锚点、信封 `as_of` 空串即红）。
- equity 归一缓存 v3→v4、概念成份缓存 v1→v2（输出形状变化防旧档）。

## [4.23.0] - 2026-12-08

**行业比较五面（批次 C 缺口①，专业版「行业比较」页签 API 化）**——申万兄弟行业
估值快照 + 同行业成员占比/质量/人效/股息四截面。白酒竞争坐标视图不做（上游为
硬编码 3 家公司的行业特定对比，宁缺毋滥）。

### Added

- **`sw.valuation`** 行业估值比较快照：申万 1/2/3 级（31/134/346 行）× 26 字段，
  多口径倍数并排（整体法/中位数/加权/平权）+ 整体法 PE/PB 3/5/10 年历史分位；
  客户端 `parent` 参数按 S 码前缀过滤兄弟行业（零 EC）。数据为平台 cron
  （工作日 09:35/16:35）写暖快照，暖读 EC 与行数无关；缓存未命中报错指引等待、
  不降级冷算（冷算 14 万+ EC 禁用），陈旧（>6 个交易日）拒服务。
- **`sw.share`** 行业内占比：营收/净利/总资产/市值四维 SHARE（成员/行业合计，
  0..1 小数）；**`sw.returns`** 成员质量六指标（杜邦 ROE/扣非 ROE/加权 ROA/
  毛利率/净利率/费用率）；**`sw.efficiency`** 人均营收/人均利润+员工数（年报轴
  绑定）；**`sw.dividend`** 股息率 TTM+分红比例 TTM（当前截面，历史分位禁造）。
  成员面传个股代码取其所属申万三级行业（页面同语义），或传任意行业节点码
  （`node="S3300"`）；成员含 B 股，自然序输出。
- **`text.biz_review`** 管理层经营评述逐期正文：CN 定期报告「管理层讨论与分析」
  全文（披露抽取优先 + 旧源兜底；单期 9K~35K 字，char_count/extract_partial
  质量旗标）/ HK 业务回顾+未来展望分离（HK F10 披露源 RPT_HKF10）；报告期升序、上限 60 期、
  ≈14 EC/期（store 直读实测）；披露原文属性例外口径见 market.text 域 notes。
- `cli.sw.*` 门面 + MCP 兜底 + 开放平台文档页（成本档 model=measured，
  2026-12-08 生产整面实测：share 3,500 / dividend 1,302 / returns 7,310 /
  efficiency 2,220 EC/21 员，与成员数线性，一级最大 554 员）。
- 批次 C 缺口③④⑤调研销账（不立项，证据链见 BACKLOG）：一致预期历史已被
  estimates.query_forecast 承载（共识行 org_code=00000000）、净利/目标价上游
  无字段；单季序列已由 indicator.history + `_SQ` 四流量码承载（GUIDE 速查表
  补使用行）；HK 高管字段已由 equity.query_executives 全量透出（学历档/
  角色位），两册无第二族源。

### Changed

- **`holdertrade.by_symbol` 读路径切 BSSAA 清洗分档直读**（同车 script
  c95627e3/5407f31f）：旧 raw 全市场档扫描（冷态 cap=100 83k / cap=200 14.3 万 EC，
  随全市场档量浮动）→ 端到端冷态 ≈300~350 EC/行 稳定线性（fmt_maps 归一主导）、
  复跑双缓存命中 ≈288 EC；签名/帽 200/输出字段不变，25 票 789 行部署前后逐行
  对拍 PASS（比率 1~3 ulp 浮点噪声 rel≈1e-16，façade 级不可见）；新鲜度头锚改
  BSSAA 档最新公告日（清洗落档即前移，采集刚落库未清洗时单票面短暂滞后，
  by_date 读 raw 无此窗——boundary 已声明）。附带：raw 行 NaN 槽位源头清除
  （`_raw=True` 不再可能打穿网关）。
- **`dividend.history`/`bonus.query_list` 行补 `status`/`kind` 两键**（同车 script
  4ebd3749，fmt_maps 缓存 v3→v4）：status=方案状态原文（董事会预案/已执行/取消/
  否决/不分配）、kind=分红类型（年度/中期/转增，源未披露为空）。
- **`holdertrade.by_date/by_symbol` 的 `after_share` 量级帽 1e11→1e12**：巨量股本
  股（工行总股本 ≈3.6e11）汇金/财政部持股行 1.24e11 股曾被旧帽误拦（DataError）。
- `estimate_cost` 两档按 AGENTS 规则 9 实测回填：holdertrade.by_symbol 线性档
  （500+150n ~ 1000+400n）、bonus.query_list 专用档（145~200 EC/行，通用 rows 族
  60~75 低估 ~2×）。
- 上游 `web_echo/industry/industry_valcompare_list.xs` 三分支各加一行
  `memo.cacheset` 全局镜像键（`m_wm_ic_mirror:v1:l*`）：MEMOXS 缓存属脚本栈族、
  跨脚本/函数帧不可读（2026-12-08 实锤），镜像使 sys 面可读；cron 与页面命中
  路径都会刷新，同车 script 8baa8447/13507ce4。

## [4.22.0] - 2026-12-08

**目录树消费闭环：检索接线（api_mix_search 对位）**——把第一轮写进目录树的场景
语料（when_to_use/boundary，160/291 目录函数）与类目归属（264 条 group）接进
检索面，场景锚不再是「写完不进检索的死数据」。零生成物变化（API.md/llms/
api_pack 不动），纯客户端运行时改造。

### Changed

- **`cat.search` 多词语义 + 相关性排序**：查询按空白切词（OR 语义，按「命中
  词数降序 → 累计 rank 升序」排序，全词命中排在单词命中前）；检索语料从
  name+cn 扩到 **when_to_use/boundary**；单词分级 0 精确名 > 1 名前缀 >
  2 cn 前缀 > 3 name/cn 包含 > 4 场景 > 5 边界（照 `symbols_search` 分级范式，
  消除旧版按域插入序截断的占坑偏差）；internal helper 与内部命名空间（rptdom）
  不参与（口径不变）。返回行新增 `matched`（最优语料类型）与 `terms_hit`
  （命中词列表），既有键零变化；排序差异属行为修正。
- **`wmshare_search`（MCP）函数/接口双命中归并**：同一门面既以目录函数又以
  friendly API 命中时合并为一行——api 行为主（含 `group` 章内类目），附
  `underlying` 列，`matched` 取两层中更强的语料类型；函数命中而 friendly 面
  自身未命中检索词时**配对面无条件提升入结果**（类目/导购列随行）。修复旧版
  「够 limit 即 break」按字典序占坑（api 路全量打分后截断）。
- **`wmshare_search` 工具描述**补多词与命中行新列说明。

### Fixed

- `screener.query` 去掉 `INDEX_FIELD_LOAD` 字段预载：索引缓存写在标准生产沙箱
  被 403（`state.write.runtime`），改 `INDEX_QUERY_SPEC` 惰性加载字段——实测
  等价（同 count/rows），标准沙箱不再 403（同车 `dbdd73b`）。

### Added

- **CLI `wmshare search "问法"`**：离线检索出口（零网络、免凭证，`--kind`/
  `--limit`；输出匹配类型/名称/中文/域/场景词表）。
- `mcp.apis.routes_by_catalog_function()` / `route_catalog_fn()`：目录函数 ↔
  friendly 面权威配对索引（FRIENDLY_INDEX 归一键，组合/eval 型不可映射省略），
  检索归并与后续导购共用。

## [4.21.0] - 2026-12-07

**Dream 专业版批：高管员工 / 股东多期 / 指标序列 / 公司投资（11 新面 + 名册字段扩展）**：
把平台专业版「高管员工」「股东股权」「公司投资」「重大合同」页面与基本面 14 子页
共同依赖的指标多期序列补进 SDK——`indicator.history` 通用底座（任意目录内指标码按
年报/季报轴取多期长表）、公司投资四页 + 重大合同两页六面；高管逐笔增减持全史、
员工构成年度序列、十大流通股东多期三件套；高管名册补履历/角色位/持股比例字段。
目录 33 域 / 441 函数，inventory 464（含 23 helper），示例课程 46。

### Added

- **`cli.indicator.history(symbol, codes, freq="annual", periods=None)`**：指标多期
  序列通用底座（专业版基本面 14 子页与主要指标图表的数据源）。报告期轴
  （年报=Q4 轴 / 季报=披露累计值），长表 `period/end_date/code/value/units`
  period 升序；逐码台账换算并附 units 口径列；nil 不出行（缺行=该期无值）。
  `_LAST` 截面码 / 分位 / 窗口平均 / 一致预期 / DCF / 行业聚合码 fail-fast 拒绝
  （滑期恒定=静默错数据，2026-12-07 逐族实测）。成本 ≈8–13 EC/值
  （10 码×14 期实测 1,176 EC），结果按披露进度（asof）缓存。
- **`cli.equity.query_raise_projects(symbol, limit=100)`**：募集资金项目清单
  （募投名称/计划 vs 实际投入/公告日/建设周期，公告新→旧；金额=元）。
- **`cli.equity.query_lt_equity(symbol, years=10)`**：长期股权投资多期统计
  （持股家数/期末账面/损益/占总资产比，end_date 升序）。
- **`cli.equity.query_wealth_mgmt(symbol, limit=100)`**：委托理财逐笔，行分
  `kind=quota` 现金管理额度公告行（受托方空、amount=额度上限）与 `kind=item`
  逐笔行；含公告原文摘要。
- **`cli.equity.query_securities(symbol, years=10)`**：证券投资多期汇总
  （持仓数/期末价值/占总资产比/损益；源 QMJZTB 口径未定不透出）。
- **`cli.equity.query_contract_stats(symbol, years=10)`**：重大合同年度统计
  （总金额/笔数/占上年营收比；当年未披露完 total_amount=null、上年值滚动在
  prev_amount，nil-not-zero）。
- **`cli.equity.query_contracts(symbol, limit=100, year=None)`**：重大合同逐笔
  明细（合同名/类型/对手方/签署单位/披露日；结构化金额常空——金额嵌 contents
  文本，v1 不做文本抽取）；年度+披露日新→旧，year 过滤。
  以上六面均为 A 股口径（F10 披露口径，store alt.bssaa 直读），空态诚实空表。

- **`cli.equity.query_exec_change_history(symbol, limit=120)`**：高管逐笔增减持
  全史（`end_date` 升序）。含执行人/职位/与执行人关系（本人/配偶…）/交易方式/
  带符号变动股数/均价/变动金额/结存股数。金额缺均价为 null；方向按带符号股数，
  0 量为 null。与 `holdertrade.by_symbol`（公告日口径、无关联关系维度）不是
  同一口径；最新单条仍用 `query_exec_change`。仅 A 股，limit ≤200。
- **`cli.equity.query_staff(symbol, years=10)`**：员工构成年度序列（仅 Q4 年报）。
  员工总数/生产/销售/技术/财务/行政/其他、学历五项、母子公司/离退休人数，以及
  人均营收/人均净利/人均薪酬（金额=元、人效=元/人；源指标标签的「亿/万」是展示值）。
  字段名逐家不同按候选键兼容；缺数 null 不补 0。仅 A 股。
- **`cli.equity.query_holder10_history(symbol, limit_periods=8)`**：十大流通股东
  多期（期次升序、期内名次升序），含持股数/流通占比/持股市值/增减状态
  （加仓/减仓/新进/不变）/较上期变动/占比环比。`hold_ratio`/`hold_ratio_qoq`
  均为小数；成本随期数线性（8 期约 3 万 EC 量级），最新一期用 `query_holder10`
  更省。仅 A 股。

### Changed
### Changed

- **接口文档目录树重组（参照主流数据平台目录形态）**：`docs/API.md`「核心接口参考」
  从「13 章 × 命名空间平铺」重组为「章 → 业务类目 → 接口」三级树——54 个业务类目、
  264 个接口级唯一归属（同命名空间可跨类目，如 board 分属资金流向/市场广度/板块与
  概念）；**章归属与接口签名零变更**（兼容红线：chapter/ns/category/schema_version
  冻结）。归属元数据 `FRIENDLY_GROUPS` / `CHAPTER_GROUPS` / `CHAPTERS` 三表同址
  `wmshare/api/__init__.py`（单一事实源）。
- **接口条目补齐四要素（api_info 式）**：适用场景料源统一（API.md 161→219，与
  api_pack/站点接口页对齐）；新增 **使用说明**（notes，91 接口）、**同族变体**
  （4 宿主页）、**相关接口**（同类目兜底 3 条）三小节。
- **`docs/api_pack.json` 条目新增可选键 `group`**（类目归属，供站点面包屑）：
  chapter/ns/category/schema_version 全量不变，开放平台 `gen-api-docs` validate
  需同步放行可选键。
- **`llms.txt` 新增「Interface Catalog Tree」段**（13 章 × 类目计数导航）；
  `docs/GUIDE.md` §2.7 与 `docs/AI.md` 增目录树指引。新增目录树结构守卫测试两条；
  生成物预算按先例提额：api_pack 1745K→1760K、llms-full 628K→700K（实测 695,117B）。

- **`cli.equity.query_executives` 字段扩展（CN）**：新增 `rank_code`（职务层级码）、
  `position_type_code`、`is_director/is_supervisor/is_executive`、`hold_ratio`（小数，
  源百分数点 ÷100）、`hold_market_cap`、`industry`、`report_date`、`resume`、
  `incumbent_date`。HK/US 新字段多为 null（源缺失）；名册不返回累计增减持金额
  （逐笔用 `query_exec_change_history`）。normalizer 缓存键定向升级 `executives_v2`，
  旧 v3 档不再污染。
- `api_pack` 预算 1.70M→1.71M、`llms-full` 预算 610K→614K（本批料源增长；
  硬顶 615K 不变）。
- `estimate_cost("text.cctv_daily")` 冷档复测校正（2026-12-08，深回补 3.6k 单日
  信封后）：memo 命中 65、诚实空 96、冷首查 **821~1,517 EC**（`ec_hi` 150→1,600）
  ——点查成本随 raw 信封集规模线性增长；`result.data.date` 建索引登记 v2 候选。
  示例 43 / examples/README 成本行同步。

### Fixed

- `equity.fmt_executives` / `equity.fmt_exec_change_history` / `equity.fmt_holder10_history`
  的窄 normalizer：比例/增减字段按小数口径归一，非数字字符串（不变/新进）为 null，
  缺失不补 0。

## [4.20.1] - 2026-12-07

**修复示例与离线夹具的返回形态漂移（无接口语义变更）**：`cli.text` 三面门面
默认 DataFrame，但示例 43 按 list 写、replay 夹具也返回 list——离线测试全绿、
live 实跑在 `r['date']` 处 TypeError。已把示例改为 DataFrame 惯用式
（`head/iterrows/empty`），夹具同形返回 DataFrame（`_raw=True` 仍返行数组），
并新增回归测试锁住返回形态。

### Fixed

- `examples/43_text_corpus.py`：改为 DataFrame 取值；无档判断用 `rows.empty`；
  文档边界注「空 DataFrame」。
- `tests/replay_client.py`：text 三面夹具默认 DataFrame、`_raw=True` 行数组，
  与 live 门面同形。
- `tests/test_replay_fixture.py::test_text_facades_mirror_live_dataframe_contract`：
  锁住三面返回形态，防夹具再次漂移。

## [4.20.0] - 2026-12-07

**新增 `cli.text` 财经语料域（B1）**：新闻联播、互动易问答、7x24 快讯三面，
元数据先行——联播正文、问答正文、快讯摘要/富文本均留在 raw 层，公开面只透
时间/标题/代码/分类等元数据（版权与合规拍板前不扩大透出）。目录 33 域 /
429 函数，inventory 446（含 17 helper），示例课程 43。

### Added

- **`cli.text.cctv_daily(date, limit=50)`**：单日新闻联播条目
  （`date/title/url`）。2016-02 起有档，个别日期空档返回空数组（诚实空态）；
  按日缓存 + 日期过滤下推，实测 ≈65–96 EC。
- **`cli.text.irm_qa(date="", limit=50)`**：互动易问答元数据
  （`es_id/pub_date/answer_date/symbol/company/industry/board/qa_status`）；
  `date` 空=最新流，指定日=按提问日过滤；正文 `mainContent/attachedContent`
  不透出。热读 ≈30 EC，冷首查可达约 2.9 万 EC（`estimate_cost` 已实测注记）。
- **`cli.text.flash_latest(limit=50, source="")`**：7x24 快讯双源合并
  （`time/source/title/symbol/id`；`source="em"/"sl"/""`）。最新流语义——
  只覆盖最近约 15 分钟滚动窗，`limit` 调大不增加回看深度；源 B 腿仅时间骨架。
  热读 ≈30 EC，冷读约 1.5 万 EC（实测注记）。
- **`estimate_cost` 三面 measured 档**：以生产 metering 探针为准，模型标注实测日期。
- **示例 `43_text_corpus.py` + replay 夹具 + live 冒烟**：三面端到端课程。

### Changed

- 目录/文档计数：33 域、429 函数、43 示例、inventory 446；`text` 进入
  wmshare inventory（含 `cctv_daily/irm_qa/flash_latest` 三面）。

### Boundary

- 互动易全库量级约 1.0 万条（分页 101 页即空）；更早历史与源侧未公开部分无承诺。
- 快讯是「最新流」不是历史库；断采窗口不可回补，长历史需求当前无源。
- 联播 2016-02 之前走旧站，不在本批范围。

## [4.19.2] - 2026-12-06

**`index.trend` 股息率历史序列（对标补齐 A1）**：全平台此前股息率只有当前值
（个股 `dv_ttm` 日频、指数 `valuation().current.dv`），无任何历史序列。本批把
周频整体法估值序列升级 v2，base 行追加第 4 列股息率 TTM（Σ分红TTM/ΣMV，报告期
LTM 口径，与 PE/PB 同批锚点求值），支持「股息率历史与分位」（股债性价比/红利
策略场景）。live 实证（2026-12-05）：hs300 序列 801 点（2015-12→2026-12），
min/med/max=1.86%/2.78%/4.17%，EC 实测 v2 命中 139,063 / v1 回退 91,307；
分红归属为报告期 LTM 而非逐除息日 trailing（系统性差 ≈0.83pp，boundary 已注明）。

### Added

- **`index.trend` `data.points` 行新增 `dy` 列**：股息率 TTM 小数，**0 合法**
  （成分当期无分红）；`dv_has_history=false`（预热未到该键）时列缺省，不静默给错值。
- **`data.dy`/`data.dy_pct`/`data.dy_missing`/`meta.dv_has_history`**：当期值、
  历史分位（0 值参与——无分红期是真实低分位点，高分位=股息吸引力高，与 PE 反向）、
  最新点缺失标志、是否有历史序列（dy 有效点 ≥30）。
- **`data.ok`**：是否命中预热缓存（显式空态——False 时 `n=0`、分位全 None）。
- **`data.cache_v`**：缓存版本（`2`=v2 含 dy；`1`=服务端回退 v1 旧缓存，PE/PB
  照常、dy 系列为空；旧服务端不出现）。
- 财报 PIT 披露日防前视指引：`statement` 文档补「报告期取数防前视」段
  （`forecast.disclosure_rows` 按 (symbol, period) join 首披日的写法与边界）。

### Changed

- 服务端估值趋势缓存 v1→v2（`m_valtrend_series`，周频 base 行 3 列→4 列），
  由既有 cron 网格逐键重建；未预热键读侧回退 v1 旧缓存，`cache_v=1` 显式标注。

## [4.19.2] - 2026-12-06（续：字段契约批）

**`board.highlow` 行字段 v2 + 全库字段契约规范/门禁**：用户反馈「close 命名看不懂、
rows 没说明、口径没写清」，核查为全库通病（同义异名：percent/pct/pct_chg、
turnover/turnover_rate、mv/float_mv/mv_free/market_cap；close 混指最新价；数组
容器行字段被生成器丢弃）。

### Added

- **`board.highlow` 行新增**：`last_price`（最新价，盘中实时/收盘后=当日收盘）、
  `open/high/low`、`pct_chg`、`turnover_rate`、`total_mv/float_mv`、`window_days`
  （20/60/90/240）、`window_high/window_low`（前复权窗口极值）、`pct_to_high`
  （=last_price/window_high−1）、`range_position`（窗口位置 0–1）。
- **`docs/FIELD_CONVENTIONS.md`**：字段字典（canonical 名/单位/旧名）、时点三分类
  （as_of / last_* 实时 / EOD 声明）、容器与分页模板、反例库、新增接口四问。
- **`tools/validate_field_spec.py`**（CI 硬门禁）+ **`tools/audit_field_spec.py`**
  （只读清欠清单，支持 `--write-allowlist` 收缩冻结清单）。
- 文档生成器支持**数组字段的嵌套行字段**：`rows[].xxx` 进入 API.md/api_pack/
  fields.json 与站点输出字段子表（此前 11 个接口的行字段说明被整体丢弃）。

### Changed

- `board.highlow` 口径文档写清：最近一个交易日（as_of）**收盘价**在窗口（前复权
  日K，截至 as_of）中的位置 ≥0.99/≤0.01 = 新高/新低，**不是盘中突破**；240 需满
  240 根；行情列盘中实时、选样 EOD。`sort` 缺省 `range_position`，只收 canonical 名。
- `window_high/window_low/pct_to_high` 口径修正（script `b43faa49`+`d4d72e98`，极值随索引列物化）：极值与
  `range_position` **同源同锚（截至 as_of 的 EOD 日K）**，此前裸 `$MAX_DAY_N`
  在 eval 会话锚报告期会给出数周前的极值；因 `last_price` 是实时价，最新价创窗口
  新高时 `pct_to_high` 可为正。
- 字段契约存量冻结：首轮审计 137 项/70 接口进 `tools/field_spec_allowlist.json`
  （只降不增），分档清欠登记 `docs/BACKLOG.md`。

### Removed

- **`board.highlow` 旧名别名字段（发布前定谳取消兼容期）**：`close/pct/turnover/
  mv/position` 五个别名键与信封冗余键 `asof`（只留 `as_of`）自 4.19.2 起**不存在**
  ——别名未发布即删，无 5.0.0 过渡；行字段为 19 个 canonical 键
  （`last_price/pct_chg/turnover_rate/total_mv/float_mv/range_position` 等）。
  `sort` 参数只收 `range_position/pct_chg/amount/total_mv/turnover_rate`（缺省
  `range_position`）。字段契约政策同步改为「canonical-only、无别名期」
  （`docs/FIELD_CONVENTIONS.md`；`docs/COMPATIBILITY.md` §4 已改记）。

## [4.18.0] - 2026-12-05

**`board.highlow` 多窗口**：从 60 日单档扩到 20/60/90/240 交易日 4 档窗口
（`hi20/lo20/hi60/lo60/hi90/lo90/hi240/lo240`）。240 交易日 ≈ 一年，用于
「一年新高/新低」；250 日/52 周口径仍不提供（240≠250 不冒充）。

### Added

- **`board.highlow` indicator 扩 8 值**：4 档窗口 × 新高/新低。240 窗口要求上市满
  240 个交易日（上游聚合在历史不足时会用可用 bar 凑，故新增 `$PRICE_POSITION_240_LAST`
  带「满 240 根」count 门闩，不足自动落榜）；`window` 返回 20d/60d/90d/240d。
- 平台指标 `$PRICE_POSITION_240/_LAST`、`$KLINE_BARS_240`（近 240 根日K 可用数）。

### Changed

- `hi52w/lo52w/hi250/lo250` 的拒绝文案改为指向 `hi240/lo240`（仍 `UsageError(params)`）。
- 查询索引新增 `$PRICE_POSITION_240_LAST` 列，随每日 EOD leftover_rest 刷新
  （同 MA120_LAST 路径，非一次性物化）。
- `position` 行值统一 FLOAT 归一（上游偶发把 0 写成字符串 "0" 的 P3 类型抖动收口，
  nil 保 nil）。

### Fixed

- `board.highlow` 60 日榜在极少数行上 position 漏进行表（类型抖动）已随上一条归一一并修复。

## [4.17.2] - 2026-12-05

接口文档结构化批（对齐 datayes 式分节 + 参数枚举完整罗列；全部为文档/料源变更，
无任何运行时行为变化）。

### Added

- **参数枚举 `options`**：目录 yaml 参数新增 `options: [{value, desc}]`（兼容存量
  `enum` 纯值），流入 API.md 输入参数表与 api_pack `params[].options`——枚举取值
  完整罗列（如 board.highlow 的 indicator=hi60/lo60、sort 五列）。
- **分节料源全量覆盖**：`when_to_use`（应用场景）/`boundary`（口径与边界）从
  M 批 23 接口推广到 **205 个 docs_visible 接口全覆盖**；无目录位的门面
  （equity/intl/indicator/screener 等 61 条）走新增 `DOC_SPEC` 料源。
- **`tools/validate_doc_spec.py`（翻硬）**：when_to_use/boundary 必填 +
  options↔门面源码白名单一致性——后续新增接口缺料源或枚举漂移直接红
  （挂 AGENTS 门禁清单与 ci.yml gates）。
- **`tools/audit_doc_structure.py`**：文档结构只读审计（长 intro/缺料源/丢尾段
  清单，软规范追踪）。

### Changed

- `_doc_paragraphs`：`:param` 字段区后的收尾段（首个空行分隔）不再静默丢弃，
  恢复进 intro（42 接口曾整段丢失）；`.. note::` 指令前缀剥离。
- `gen_llms` 预算 532K→590K（when_to_use/boundary 全量料源 + API.md 内联节增长，
  实测 578,647B；硬帽 test 同步 600K）。
- api_pack 预算 1.6M→1.7M（同批料源增长余量）。

## [4.17.1] - 2026-12-05

发布件纠偏：v4.17.0 tag 命中 gates（`docs/changelog.xml` 在 CHANGELOG 内部名
清洗后未随 `gen_changelog_feed` 再生——tag 不可变规则下按惯例 bump 改线）。
本版包含 4.17.0 全部内容：经营域二维表收编（`cli.statements.ops/ops_domains`
+ MCP action=ops）与并行接口收尾批。v4.17.0 tag 无 Release、未上传 PyPI。

### Fixed

- `docs/changelog.xml` 随 CHANGELOG 4.17.0 段再生入库。

## [4.17.0] - 2026-12-05

**经营域二维表收编（年报经营数据=第五张表）**：上游 script 经营域读面
（产销量/产能/储量/采购/客户集中度等 18 域白名单直读，附注做法同构：目录 +
单域卡）走完完整收编模板。同版并入并行「接口收尾批」（moneyflow.valid /
moneyflow.net_mf / dividend.rating_all / dividend.decomp_one / index.members_history
五面实测成本档与 live 冒烟）。

### Added

- `cli.statements.ops_domains()`：经营域目录（域×中文名×列清单，白名单随上游
  域扩张自动增长）；实测 ≈8k EC。
- `cli.statements.ops(symbol, domain, years=, scope=, limit=)`：经营域二维表卡
  （columns 列目录含声明族键 unit；rows null=未披露/未过单位门诚实空；无行
  `{error: NO_ROWS}` 空态合同）；实测 ≈7.2k~8.4k EC/卡。
- MCP `wmshare_statement` 新 action `ops`（code=域名、period=逗号分隔年份可选）。
- 目录 `fund.statements.yaml` 1.6.0：两函数合同（params/returns shape/example/
  notes 口径警示）；inventory 重抽取 upstream 锚点 f8b93843→4f09656d
  （440 functions，+2 全为经营域族、经 statements 组合面暴露）。
- 示例 `examples/42_statements_ops.py`（目录枚举→储量/采购卡读取→NO_ROWS
  空态处理）；api_pack 两面实拍样本（ops 600497 储量 20 行 / ops_domains 18 域）。

## [4.16.3] - 2026-12-05

发布件纠偏第二跳：4.16.2 的 tag 携带提交漏入了 `docs/swagger.html`（`gen_openapi`
写盘时连带再生，打包清单未含），release.yml 门禁在 swagger.html 漂移上拦截；
tag 不可变规则下按惯例再走补丁线。本版为 **PyPI 首发版**（4.16.0/4.16.1/4.16.2
均未上传 PyPI），内容包含三版全部变更：board.highlow 盘口异动、单位口径治理批、
GUIDE 速查条目与 llms-full.txt 再生。

### Fixed

- `docs/swagger.html` 随 openapi 版本号再生入库（4.16.2 携带提交遗漏）。

## [4.16.2] - 2026-12-05

发布件纠偏：v4.16.1 tag 命中 GitHub 仓库 tag 不可变规则无法重打（首次推送的
tag 在 llms-full.txt 漂移拦截后发现料源遗漏），按惯例补丁线推进——本版包含
4.16.0（board.highlow 盘口异动）与 4.16.1（单位口径治理批）全部内容。

### Fixed

- `llms-full.txt` 再生：`41_board_highlow.py` docstring 的 GUIDE 章节指针修正
  （悬空的「A 股盘面」→ §2.6/§2.7 实际章节）后未重跑 `gen_llms`，生成物漂移
  被 release.yml 门禁拦截；已再生收口，PyPI 发布件以本版为准（4.16.0/4.16.1
  未曾上传 PyPI，无已发布件需要迁移）。

## [4.16.1] - 2026-12-04

单位口径治理批（全库单位审计后的问题修复与登记补齐；`print.plain` / 原始值
合同为基准：值恒为基础单位或显式豁免，名称标签仅显示用）。

### Changed

- **`cbond.history` `premiumRatio` 百分数 → 小数（破坏性）**：上游百分数透传
  与同域 board/latest_quotes/of_stock/query 的换算小数三刻度混排——同名跨函数
  join 会 100× 错读。补 `units: {premiumRatio: percent}` + ranges [-100, 1000]
  守护，SDK 输出统一小数（0.4371=43.71%）；`CbondApi.history` docstring 的
  「率=小数」自此为真（此前与实际相反）。升级后该字段数值 ÷100。
- `cbond.market` `premiumMedian` 文档口径修正：声明本就是 percent（输出小数），
  目录字段与门面 docstring 的「百分数口径」双双漂移，已改小数；同域四处
  premiumRatio 字段标签「百分比数值 4.87」改为「小数 0.0487」（描述 SDK 输出）。
- **`cbond.board/latest_quotes/of_stock` `addRate` 百分数 → 小数（破坏性）**：
  live 实测 1,047 只（min 0 / med 8 / max 27，百分数形态）后补
  `units: {addRate: percent}` + ranges [0, 100]，输出统一 ÷100（8 → 0.08）。

### Fixed

- **`income.rating` 家族 `mv` 标签错标「亿元」**：实测 000651 mv=2.24e11 元
  （≈2238 亿），值本来就是元——按 2026-12-03 ×100 错标同病处理，改「元」
  并在域 units 注明实证，未做任何换算。
- `screener` 宽度三面（`index_breadth_summary/bins/bin_industries`）的 ×0.01
  手写散换算（`_normalize_pct`）改由 `units.yaml facades."screener.breadth"`
  声明驱动（行为不变，散换算必须有台账背书）；`kline.yaml` 的
  `pct_of_total` 标签「百分数」漂移一并修正为小数。
- `equity.query_release_batches` 万股/亿元/百分数原始单位族补**豁免登记**
  （域 notes：字段名后缀自描述、ranges 原生标定守护、与 query_release 不同
  量纲勿跨函数 join）；`query_release_holders` 大写键实测已为基础单位
  （股/元，300910：1.06 亿股 / 50.9 亿元），门面 docstring 补单位句与跨接口
  join 警示。
- `docs/LIMITS.md` §6：`cat.metric(native=True)` 为不存在的签名，改为实际
  逃生口（`cli.call(..., _units="native")` / `cli.indicator.get(native=True)`）；
  单位审计快照按 22 面 matrix 重跑刷新（未定论 344 + FIX-PERCENT 5，
  WRONG-DECL=0）；`futures.bars` 万元豁免补消歧 note（store 原始函数
  `futures.query_bars` 金额=元，门面统一 /1e4 折万元）。

## [4.16.0] - 2026-12-04

盘口异动批：上游 `board.highlow`（60 日新高/新低截面）收编 + MCP 两个新 action。

### Added

- **`cli.board.highlow`**（FRIENDLY_INDEX 221→222）：CN 全市场 60 日新高/新低
  个股截面（`indicator="hi60"/"lo60"`），统一信封 `{ok, as_of, data, meta}`：
  `data` 含 indicator/window/direction/total（上限 7,000）/page/size/pages/sort/
  desc/rows，`rows` 为 DataFrame（symbol/name/industry/board/close/pct/amount/
  mv/turnover/position/is_st），`as_of` 为行情交易日。口径与市场广度 hi60/lo60
  家数同源（60 日价格位置 ≥0.99 / ≤0.01，前复权收盘价，**EOD 截面**——不是
  盘中最高价突破，盘中轮询返回上一交易日收盘选样）；默认剔除停牌与 B 股，
  `exclude_st`/`exclude_new`/`min_amount` 可再收紧。52 周（`hi52w/lo52w`）本期
  **不提供**：SDK 前置 `UsageError(code="params")` 零 EC（250 日窗口见
  docs/BACKLOG，勿拿 90 日口径冒充一年）。成本实测 ≈1.9k EC/页（2026-12-04，
  hi60 size=20；查询路径零缓存恒价，随 size 缓增）。
- MCP `wmshare_market` 新 action：`board/highlow`（hi60 榜）与
  `board/highlow_low`（lo60 榜），`n`=每页行数（钳 1–100）。
- 实拍样本 `api_pack_samples.json` +1（241/241，ec=1866 @hi60 size=20）；
  live 冒烟 +1（position 界 / 缺省排序方向 / 52 周显式拒绝）；质量棘轮
  `_ANCHOR_BASELINE` 锁 `board.highlow`；示例 `41_board_highlow.py`
  （含轮询姿势与 NaN 安全打印，课程表 40→41）。
- docs/LIMITS §1：`board.highlow` 单次 100/页、`data.total` 7,000 帽、
  52 周拒绝语义登记。

## [4.15.1] - 2026-12-04

逐接口质量审计批（对拍 / 恒等式 / 监控纳管 / 棘轮四维核验后的问题修复与执法补强）。

### Fixed

- **`cbond.price_steps` 台阶缺口**（独立对拍发现）：纯转股结果公告采样在停转股期
  整段缺失（实测 123215 复牌大修 19.19→12.0 无台阶）。script v2 双源合并——cb_share
  骨架（18 年）+ 公告事件链覆盖层（2025-10 起 price_adj/reset 逐事件精确），
  同日事件优先；行补 `src` 列。
- **`moneyflow.hsgt` 上游单日异常如实标注**：2024-07-08 north 与 hgt+sgt 自身不符
  （差 2,018.62 百万，1/2,327 天），原值照录并登记 notes。

### Added

- 四个 SDK 运行时行级不变量 checker（违例抛 `DataError`，缺值行跳过）：
  `hsgt_identity`（north=hgt+sgt / south=ggt_ss+ggt_sz，容差 1.5 万元=源端舍入残差）、
  `mf_market_identity`（net=elg+lg）、`breadth_alive`（alive=up+down+flat）、
  `price_step_change`（change≈(price-prev)/prev）——分别在四域 yaml 声明执法。
- `board` 纳入离线样本日期方向契约（`ASC_CONTRACT_NS`）；质量棘轮 `_ANCHOR_BASELINE`
  延伸至本波 7 个新接口（数值锚点只增不减）。
- 新增 `tests/test_data_invariants.py`（4 checker × 正反例 11 用例）；live 测试补
  恒等式断言与「个股池 ↔ 广度表同源对账」。

### 4.15.0 数据面监控（airflow 侧，同批）

- 涨跌停个股池、转股结果两张集合补入 STATS_CHECKS
  （DATA_CALENDAR 156→158）；财经日历 `warn_days=1` T+1 预警（源端当日行晚间才
  可取，12-03 22:00 run 漏 132 行已手动回补）；事件表补 `bond_announce_idx` 索引。

## [4.15.0] - 2026-12-04

Wave 1 底座变现 + Wave 2 首两批自派生：新增六个读面（零新采集，全部复用已激活的
airflow 底座表与索引直查）。

### Added

- **市场广度** `cli.board.market_breadth(begin, end, limit=60)`：全市场每日广度与
  涨跌停情绪（2025-04-15 起日频；四板块涨跌停、炸板/封板率、连板高度、昨日涨停
  晋级率与溢价、情绪阶段标签、五大指数；额=元、率=小数）。实测 5 日冷 3,628 /
  热 180 EC，60 日冷 40,639 EC。
- **全球财经日历** `cli.macro.calendar(begin, end, country, importance,
  record_type, limit=100)`：77 国 4 类日程（economic/event/holiday/meet），
  actual/forecast/previous 保留原披露口径配 unit 列自说明。实测 5 条冷 1,203 /
  热 116 EC。
- **沪深港通资金流** `cli.moneyflow.hsgt(begin, end, limit=60)`：2014-11-17 起
  2,838 交易日；明示 2024-08-19 北向净流入→成交总额口径切换。实测 5 日冷 1,003 /
  热 84 EC。
- **A 股大盘资金流** `cli.moneyflow.market(begin, end, limit=60)`：主力与四档单量
  净流入额/占比 + 沪深指数点位（2026-06-29 起）。实测 5 日冷 1,773 / 热 84 EC。
- **涨跌停个股池** `cli.board.limit_pool(trade_date, status, limit=200)` 与
  `cli.board.limit_pool_by_symbol(symbol, limit=60)`：与广度表同源双写的
  每交易日个股明细（当日历史简称/四板块/连板高度/元额/小数率）与单票历史回溯。
- **转股价全历史** `cli.cbond.price_steps(symbol, limit=60)`：2008-01-02 起 992 只债
  完整转股价台阶（分红除权 + 下修一体覆盖）——治理 `cbond.event_rows_of` 111 天
  窗口 + 70.4 万 EC 双痛点，单债全史热 ≈313 EC。

### Changed

- `llms-full.txt` 预算 482K→520K（当前 495,972 B；真内联 INDICATORS 226 KB /
  API 附录 186 KB 仍直接击穿，守护语义不变）。
- 计数级联：底层函数 409→421、核心接口 210→217、friendly API 233→240。

## [4.14.2] - 2026-12-03

补丁批次：解禁数据面修复与厚口径补齐——解禁比率错标修正 + 批次/股东两读面接入。

### Added

- **解禁厚口径两读面**（`corp.equity`）：`equity.query_release_batches`（批次明细：解禁市值/当日价/20 日涨跌/批内持有人数/余量递推；覆盖显著优于旧源——8 票抽样 7/8 有数 vs 旧源 4/8，600519/600900 旧源为空而本源有数；`total_pct`/`free_pct` 为百分数口径 57.55=57.55%，`free_pct` 可 >100，待解禁批次的 `cap_yi` 按抓取日现价估算）与 `equity.query_release_holders`（历史解禁股东前 N 大，返回 `{rows,total,shown,truncated}` 信封；截断在 SDK 侧做——源的 limit 只约束季度文档数不约束数组元素，300910 实测 6,133 行）。底层函数 405→409、核心接口 208→210、friendly API 231→233。

### Fixed

- **`equity.query_release` 解禁比率 ×100 错标**：`total_shares_ratio` / `unlimited_ratio` 原声明 `units: percent` 会让 SDK 再除 100——源 `cn.bssaa/gdyjxsjj` 清洗时已过 `common_scale`（×0.01），库内本来就是小数。实测 001389 的 2027-04-02 批次解禁 272,057,420 股 / 总股本 472,727,000 股 = **57.55%**，此前返回 0.5755%。两字段改由 `ranges` 守护、不再换算；`unlimited_ratio` 上界由 1 放宽到 5（该批解禁量可大于现有流通盘，原上界把错误值「守」成合规，反而掩盖了量级错）。依赖旧值（偏小 100 倍）的代码需自行迁移——旧值不可能是正确口径。样本同步重拍（000333 2026-07-20：4,395,925 股 → 0.0006）。

## [4.14.1] - 2026-12-03

补丁批次：宏观情报数据及时性修复的 SDK 侧收口——停发序列如实标注、字段合同销账、样本回真值。接口签名与返回形态无变化。

### Changed

- **停发序列如实标注**：`macro.nev_weekly`（源：中汽中心 NEV 周榜经 OFweek 转载，2025-09 起行业停发）与 `macro.phone_share`（源：网易号作者页，疑似已注销，2026-09 起停发）在接口页与域 notes 标注暂停态——接口保留历史末档，返回的是停发前最后值而非当期；恢复发布或换源后自动续更（`market.macro` 1.2.2）。
- **宏观情报样本回真值**：`macro.nev_monthly`（零跑 10 月交付 106,127）/ `nev_weekly`（小米 9,900）/ `chinaiol_monthly`（洗衣机 368.5）/ `phone_share`（小米 share 11）重拍为真实有数期；`avc_monthly` 源覆盖挂账维持 nil 如实呈现。
- **DATA_CALENDAR 口径勘误同步**：`cn_macro_intel_avc_monthly`→「奥维家电月度」、`cn_macro_intel_chinaiol_monthly`→「产业在线家电月度」（上游 `airflow@f1dd9858`）。

### Fixed

- **字段合同销账 3→1**：`equity.query_guarantee`（11 键）/ `equity.query_litigation`（12 键）目录 shape 按 `script` 上游 `fmt_guarantee`/`fmt_litigation` 实际输出键集补齐声明，字段双向对账恢复 EXACT；`KNOWN_MISMATCH` 仅剩 `holdertrade.by_symbol`（数据窗工件，平台注解已声明 optional）。

## [4.14.0] - 2026-12-03

功能批次：接口设计规范升级落地——intl/estimates 超级并集宽表拆窄 Schema、三市场标的归一与目录市场守卫、0-EC 参数 Fail-Fast、EC 成本校准，以及全量 224 接口 Live 语义覆盖与样本活化。

### Added

- **三市场标的归一与目录市场守卫**：`normalize_symbol` 补齐港股（`.HK`/`hk.`/`700→00700`）与美股（`BRK_B↔BRK.B`）对称归一；32 个域 YAML 全量声明 `markets:`，SDK 与 MCP 共用同一市场推断函数，错市场标的在发出请求前 0 EC 报错（`code="market"`）。
- **0-EC 参数 Fail-Fast**：`limit/lim/n <= 0` 前置 `UsageError`（豁免目录显式 `default=0` 的受控枚举面）；可选 `begin/end` 区间统一 `begin > end` 校验，不再穿透服务端静默回落。
- **intl 窄 Schema 新接口**（`market.intl` 1.7.0）：`query_hk_sellshort`（港股日频卖空 7 列）/ `query_us_short_interest`（美股双周空头 3 列）独立成面；`query_profit_forecast_detail` 补 `fiscal_year`/`org_name`/`begin`/`end` 筛选参数；`query_sellshort` 补 `begin`/`end`。
- **`estimate_cost` 全量覆盖**：224/224 接口可查成本（`fx.bars` 错路由修复、友好名双轨映射），`option.chain`/`workout.board`/`workout.query` 成本模型按生产实测校准并注明日期。
- **测试底座**：`tests/test_sample_data_quality.py` 七维离线样本棘轮（空壳/宽表/类型漂移/升序/值域/percent/信封）；`tests/test_live_coverage.py` 反橡皮图章 AST 守卫；`docs/DATA_CALENDAR.md` 同步 153 数据集。

### Changed

- **intl/estimates 超级并集宽表默认拆窄 Schema**（`estimates.query_rating`/`query_reports`、`intl.query_ccass`/`shareholders`/`org_rating`/`profit_forecast`/`profit_forecast_detail`/`sellshort`）：默认返回由 21–38 列并集（多数恒空）改为每实体窄字段集，行语义与数值不变；旧宽表口径仍可经 `cli.call(..., _raw=True)` 获取。港美沽空按行内市场键自动分发（HK 7 列 / US 3 列）。
- **Playground 默认示例活化**：`equity.query_pledge_detail`/`query_release`/`query_buyback_detail`/`query_guarantee`/`query_litigation`/`query_capital_change_at`、`cbond.query`、`stocks.suspend_history` 换真实有数标的；`notice.read_text`/`pdf_doc.read_text` 换就绪活靶；intl 盈利预测明细与沽空默认跳过日期滤窗——一键测试不再返空或高耗扫窗。

### Fixed

- **字段类型漂移全核销**：机构评级 `target_price`/`pre_target_price` 字符串转浮点、高管 `age`/`birth_year` 字符串转整数、质押机构 `pledge_num` 浮点转整数（上游 `script@ece2bf86` 源头修复，同步 `equity.fmt_cached` 高阶 CONOF 同会话串表 P0）；样本质量门禁类型匹配表与 `fields.json` 类型词表对齐（`int`/`int64`/`float64`），pandas 空值整值浮点按合同豁免。
- **信封失败样本清零**：`ENVELOPE_FAIL_DEBT` 2→0；四个样本质量棘轮（空壳/宽表/类型/信封）全部归零，224/224 接口具备 Live 语义断言（橡皮图章 15→0、组合面缺口 5→0）。
- **文档生成链**：`gen_api_docs` 参数说明兜底表按市场收窄（仅 A 股门面不再宣传港美标的）；`llms-full.txt` 随样本重拍同步重烤。

## [4.13.1] - 2026-12-03

补丁批次：修复指数/行业键市场推断、Python 3.14 MCP `outputSchema` 兼容、文档样本方向与多处口径/示例刷新。接口签名与返回形态无变化。

### Fixed

- **指数 K 线市场误判**：`client._resolve_call_market` 此前对 `kline.*` 字母码一律推断 `market="us"`，把 `index.hs300`/`industry.S11`/`*.INDEX` 送去查美股库——选择器键改为跟随会话市场；配合上游 `index_quote_lib` 迁 V2 过滤，`index.bars`/`kline.bars(index.*)` 恢复返数。
- **MCP `outputSchema` 在 Python 3.14 退化为空 object**：3.14 起 `functools.wraps` 不再共享内层注解、`inspect.signature` 沿 `__wrapped__` 读内层签名导致 `__annotations__` 覆写失效；改为显式设置 `wrapped.__signature__`（`eval_str=True`），29 个工具的字段级信封 schema 全量恢复。
- **MCP `data_age_days` 跨日单时钟对齐**：`_provenance` 由同一 `now` 快照换算调用端本地自然日（`now.astimezone().date()`），与 `retrieved_at` 共享单次取时钟且与本地 `date.today()` 口径一致，避免 UTC 跨日差 1 天或跨午夜竞态。
- **缺失数值不补 0 口径与目录说明**：配合上游 `forecast.p_num`、`segments`（`cost`/`tr`）与 `pdf_doc.search`（`text_chars`）在源未披露时改返 `null`，同步更新目录与文档说明；`valuation.daily_basic` 更新为引擎通常 T+1 交付口径。
- **文档示例样本方向与一键测试刷新**：`gen_api_docs._sample_slice` 改为日期严格升序序列取尾部最新、榜单/新→旧披露取头部（覆盖 `file_date`/`settle_date`/`notice_date`/`sas` 等键）；`pdf_doc.find_by_url`/`find_by_key` 改用稳定真实键，全量样本刷新至 224/224 成功。
- **示例与 live 冒烟修复**：`examples/40_hk_profit_forecast.py` 修正缺失目标价 `NaN` 打印为 `"nan 港元"`；`tests/test_live.py` 断言统一走 2.0 DataFrame `_rows()` 适配。

## [4.13.0] - 2026-12-02

功能批次：港股盈利预测补齐分券商明细接口，修正一致预期口径与披露币种文档。

### Added

- **港股盈利预测明细**（`market.intl` 1.5.0）：新门面
  `cli.intl.query_profit_forecast_detail(symbol, limit=20)`——逐券商逐财年
  预测行（证券商/纯利/每股盈利/每股派息/评级/目标价/更新日期，按更新日期
  降序），MCP `wmshare_intl` 同步支持该 action。
- 行规范化新增 `currency` 字段与 `forecast_detail` 行种。

### Fixed

- **港股盈利预测口径修正**：`query_profit_forecast` 文档明示其为**一致预期
  汇总**（按财政年度，无机构名称字段）；数值币种随披露主体（CNY/HKD/USD，
  读 `currency`），不再统一标「港元/仙」。
- **跨标的缓存串号修复**（上游 `intl.fmt_maps`）：此前盈利预测行无标的标识，
  规范化缓存键退化致同长度批次跨票串结果——已随上游升版修复，并换新缓存键
  空间即时失效脏数据。

## [4.12.1] - 2026-12-02

补丁批次：补齐港股交易日历、修正接口文档一键测试物料、更新美股后复权口径。
接口签名与返回形态无变化。

### Added

- **港股交易日历**（`market.calendar` 1.2.0）：`hk` 客户端此前无日历档，现读
  港交所年历（回归纪念日/佛诞/重阳/圣诞/复活节等休市），与 `cn`（沪深年历）、
  `us`（NYSE 年历）三市场全覆盖。某档年历缺失时该市场仍返空、**不回落到 A 股
  年历**——宁可空也不给错数。

### Fixed

- **接口文档一键测试物料三处误判**（影响开放平台站点的「在线测试」）：
  1. 捕获 eval payload 时恒用 cn 会话编译，美股面（`intl.query_filings` /
     `holdings13f_*`，标的 `AAPL`）的 payload 带 `market=cn`，点击测试必报
     `MARKET_MISMATCH`。改为按方法级市场标注 > 标的形态推断选会话。
  2. `_example_kwargs` 不读方法级 `_symbol` 覆盖，文档示例写 `AAPL`、payload 却
     从命名空间默认取 `00700`（港股）。改为「方法级覆盖 > 命名空间默认」，
     与示例生成同表同源。
  3. `_payload_usable` 把「出现空串实参」一律判废，但可选参数的空串是合法语义
     （`query_filings(sym, form="")` 的 form 空串=全部类别，实测正常返行），
     使 6 个面的一键测试被误置为 null。改判「全部字符串实参皆空**且**首参
     不可定位」才是废。
  - 净效果：`test=null` 的接口 14 → 6，本轮新增的 6 个美股披露面全部可一键测试。
  - 样本拍摄器同步修正：`intl` 命名空间原先整体固定用 hk 客户端，美股面样本
    必报 `MARKET_MISMATCH`；改为按方法级市场标注选 cn/hk/us。6 个新接口样本补齐
    （`sampled` 213 → 219）。
- **`cli.kline.adj_factor` 美股口径更新**：美股后复权表由历史快照（止于
  2026-03）换源重建（采集腿上线、基线 2016 起）。基线回填完成前，快照外区间
  hfq 缺行时仍自动回退前复权（`factor = qfq_close / nr_close`，末值 1，
  `attrs["adj_basis"]="qfq"`）；回填完成后走 hfq 主路径（累计因子、长期递增）。
  docstring 与目录 notes 的「需等上游补因子源」表述同步更新。

### Docs

- README「港股与美股」行补 **美股 SEC 申报原文与 13F 机构持仓**，深链改指
  `sdk-api/intl/query_filings`。PyPI 项目描述取自 README，此项让 4.12.0 新增的
  美股披露面出现在包描述里。
- `docs/COMPATIBILITY.md` / `docs/GUIDE.md` §6 的交易日历条目由「hk 无档」更新为
  三市场全覆盖。

## [4.12.0] - 2026-12-02

新增 6 个美股披露门面（MINOR），含一处**行为修正**（交易日历按市场路由）与一处
**能力放开**（美股分红）。目录 385→391 个底层函数、194→200 个核心接口。

### Added

- **美股披露面 6 个门面**（`market.intl` 目录 1.3.0→1.4.0）：
  - `cli.intl.query_filings(symbol, form=None, begin=None, end=None, limit=20)`——
    EDGAR 申报清单，行含 `file_date`/`form`/`accession`/`url`（原文直链）。
  - `cli.intl.query_filings_recent(days=7, form=None, limit=20)`——全市场近期申报
    （日窗发现链，按 `file_date` 降序）。
  - `cli.intl.filing_forms()`——发现面收录的 18 类申报类别。
  - `cli.intl.holdings13f_roster()` / `_holdings(who, period="")` /
    `_holders(symbol)`——13F 机构持仓：名单制 8 位投资者、13(f) 证券多头口径。

  **三条边界照抄前必读**（目录 notes 与示例 39 同口径）：① 申报来自 EDGAR 日窗
  发现链，**覆盖自 2026-07-31 起、不是历史全量**，发现面 18 类（内部人 3/4/5 与
  DEF 14A / SC 13G 等代理类不在面内）；② 13F 是**名单制**而非全市场机构，且为
  13(f) 证券**多头**口径——空头/现金/港股/A 股不在账内；③ `value` 单位随申报
  （多数 `usd`，个别 `thousands_usd`），跨人比金额前先看 `value_unit` 字段。
- **示例 39 `examples/39_us_disclosure.py`**：SEC 申报 + 13F 抄作业实跑，docstring
  写明上述三条边界；离线回放显式抛 `replay_unsupported`（发现链无夹具）。
- **美股交易日历**：`cli.calendar` 对 `us` 客户端走 NYSE 年历（airflow 新增
  `us_trade_calendar` 采集，按 NYSE 交易所年历落库、只写开市日）。
- **美股行业树**：实测可用（yahoo 三级 167 节点），修正此前「恒空/不可用」的
  陈旧声明；`industry_key` 补 Y 前缀裸码。
- **NDX 日频**：指数日频序列补齐（IXIC 键仍未注册，登记在 BACKLOG）。
- `cli.kline.adj_factor` 美股回退路径新增 `DataFrame.attrs["adj_basis"]="qfq"` 与
  `attrs["adj_note"]`（见 Fixed）。

### Changed

- **美股分红能力放开**（`disc.bonus`）：「仅 A 股」改为 **cn/hk/us**。实测
  `dividend.history("AAPL")` 返 15 条（dps/除权日/派息日/公告日齐全、货币 USD），
  美股窗口固定 cash 口径（除权日往前 12 个月）。两点如实注记：① 美股分红上游
  record-level 自动链已于 2026-10-15 退役，当前靠 8-K/6-K 公告抽取增量 + 手动回补，
  **不承诺日更**——查询前先看 `announce` 列判断覆盖到哪一期；② `payout_ratio` /
  `net_profit` 对美股**恒 0**（上游未回填），要派息率请用 DPS ÷ 对应期 EPS 自算。
- `disc.bonus` 的 `dps` 单位描述由「元/股」改为「**每股股利（本币）**——cn=元 /
  us=美元，以行内 `ccy` 字段为准」。跨市场拼表时不再默认人民币。
- **`cli.calendar` 行为修正（此前是错标，不是缺数据）**：脚本层此前硬编码
  `cn_trade_calendar` 集合、不读会话市场，所以 **hk/us 客户端拿到的是沪深交易日**
  ——实测 2026-11-26 感恩节，旧实现 `us.is_open` 返 True（A 股开市），真实 NYSE
  休市。现按市场路由本地年历：`cn`→沪深年历、`us`→NYSE 年历、`hk`→港交所年历
  （1.2.0 补齐），三市场全覆盖。某档年历缺失时该市场返回空、**不回落到 A 股年历**
  ——宁可空也不给错数。签名与返回形态不变；依赖旧行为的代码本就在用错数据，
  无需迁移路径。登记见 [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)。
- `cli.statements.*` 等既有面不变；`docs/GUIDE.md` §6 补日历市场边界与港美示例。

### Fixed

- **美股 `adj_factor` 返空表或直接抛错**：美股后复权表是 2026-03 的停更快照，
  此前 `AAPL` 返空表、`BRK_B` 因空表缺列抛 `adj_factor: 底层缺 date/close 列`。
  现在按「**全覆盖**」判据（不是有交集——部分重叠会给出错位残段因子，属静默给错
  值）回退前复权：`factor = qfq_close / nr_close`，末值恒 1，并在 `attrs` 标注
  `adj_basis="qfq"` + 说明长周期研究需交叉验证上游 qfq 老段因子。hfq 与 qfq 均未
  覆盖请求区间时显式抛 `UsageError(code="range")`，不静默返残段。
- `intl` 两处示例符号改 `AAPL`（原示例在 cn 客户端会撞市场校验）。

### Docs

- README/AI/GUIDE/QUICKSTART_EN/INDICATORS/examples 课程表/llms 全链计数与新增面
  同步（391 底层 / 200 核心 / 223 friendly / 39 示例）。
- `docs/BACKLOG.md` 新增「2026-12-02 美股披露面补齐」节，登记 9 项**不做/待立项**
  并逐项写明理由（后复权新鲜度、ETF 列表、退市票池、指数成分权重、`snapshot_batch`
  收录美股、粉单/期权/两融/tick 不做）。

## [4.11.2] - 2026-12-02

纯文档批次，无接口、字段、单位或返回形态变化。

### Added

- **README「账号档位与权益」节**：三档定性对照（免费版只讲免费可用）、匿名访问的真实
  边界（免注册可用，但额度由全体匿名用户共享、**单次算力有上限**，重负载请求会被
  服务端拒绝而非静默给错值）、平台默认应用 `wm_def_*` 随会员周补 vs 自建 `wm_open_*`
  独立钱包、以及会员（周补给）与充 EC（即时到账、相互独立）的区别。目标是把用户从
  「缺额度就充 EC」引导到「先看升档是否够用」。
- **权威入口**：权益对比链接改指 `https://open.winmale.com/benefits`——新增的公开页，
  **免登录可浏览**三档对比与功能门槛（此前档位信息只活在开放平台 console 的登录后
  弹层里，外部用户看不到购买决策的前置信息）。
- **`docs/LIMITS.md`「会员档与额度体系」**：承接机制说明与入口链接。
- **门禁 `test_readme_tier_links_are_authoritative`**：四个权威链接必须存在、机制说明
  齐全、不得出现 `/vip` 等不存在路由，且 **README 不得出现配额数值**。

### Changed

- **配额数字一律不进 README**。真值在 winmale 的 `membership_quota_profiles`（Mongo
  运行时覆盖、运营可调，代码中多个 `MembershipQuotaRevision*` 常量证明已多次调整），
  免费档还按注册天数分四级衰减——任何静态表格都会写错。README 只给定性描述。
- **README 上限 250 → 270 行**（新增节后实测 264）。
- 修正两处与后端实现矛盾的口径：自建应用**并非**「一次性、不参与每周补充」，而是每周
  补到一个固定的小目标额度（`TierFree.WeeklyTopUpTarget`）；quickstart 里写死的
  starter 窗口数字改为链接，不再复述。

## [4.11.1] - 2026-12-02

纯文档与门禁批次，无接口、字段、单位或返回形态变化。

### Added

- **三大方案 `docs/SOLUTIONS.md`**：财报解读（三表结构 → 指标十年 → 现金流质量 →
  附注与会计政策穿透）、可转债全景（`board → daily → article → figures`）、
  股息全景（`rating → diagnose → calendar → decomp`），每节六段式——数据面 →
  分步流程 → 产出物 → EC 量级 → 口径坑位 → 可运行示例。方案里的 `cli.*`、`$码`
  与 `cat.function` 引用由 `tests/test_docs.py::test_solutions_references_are_valid`
  逐条校验，防随目录演进而腐烂。
- **示例报告 `docs/samples/`**：真实产出的可转债全景日报（含数据截止日、一键复现
  命令与指标解释附录），大表截断并在页首指明完整产物入口。
- **README 深链门禁 `test_readme_open_platform_links_resolve`**：README 数据表指向
  开放平台接口页的 `/sdk-api/{ns}/{method}` 必须能在 `docs/api_pack.json` 命中成页
  接口，且表的章名集合必须与接口文档的章集合相等——此前相对链接检查显式跳过
  http(s)，外链写错无人守。

### Changed

- **README 店面化重排（339 → 245 行，上限同步下调到 250）**：定位从「能力清单」
  改为「数据资产店面」。删掉全部「11 次请求绕开限流」表述，改为**按需取数**——
  拉多少付多少、批量**省请求不省 EC**、服务端对并发与频次有硬限制、先
  `cost_estimate` 再取。主站 / 开放平台 / SkillHub 三层入口提到正文第一节；
  新增 12 行数据分类表（与开放平台接口文档的 12 章 1:1，末列深链逐接口页）；
  新增开放平台接口页与 notebook 两张截图；「我想做 X → 用哪一行」整节（27 行）
  下沉 `docs/GUIDE.md` §2.7；「单位与数据守护」细则下沉 GUIDE §2.3 与接口页。
- **`docs/GUIDE.md`**：新增 §2.7 完整意图表（承接 README 移出内容）；§2.3 补齐
  「单位与数据守护」措辞与逃生口说明；§5 标题由「批量取数（绕开 429 的正解）」
  改为「批量取数（请求次数、并发与 EC）」，正文改为「批量解决请求次数，不省算力成本」。
- **`docs/README.md`**：导航加三大方案与示例报告两条；「五个高频任务」更正为
  「六个」（原文写五个但列了六行）；去掉「批量绕 429」措辞。
- **`examples/README.md` / `examples/01`、`07`**：修复课程表 37/38 两行被「约定」
  标题切断的排版缺陷；「批量绕开 429」改为「多标的走批量接口（省请求次数，不省 EC）」；
  约定节新增「示例按需取数」一条（示例是用户照抄的第一份代码，不能教人一次烧掉额度）。
- **`llms.txt` / `llms-full.txt`**：`FULL_PARTS` 纳入 `docs/SOLUTIONS.md`；
  Docs 索引补三大方案与示例报告；「批量绕 429」bullet 改写为按需取数。
- **`AGENTS.md`**：README 上限同步为 250 并写明店面化定位；新增「不要写『绕开限流』
  当卖点」的硬规则。

### Fixed

- **leak gate 对二进制资产的误报**：`tools/check_leak.py` 此前对全部跟踪文件做正文
  扫描，新增的 `docs/img/open-platform-api.png` 其 zlib 压缩流恰好出现一段四字节
  大写 ASCII 片段、命中第三方禁词正则，CI gates 三个 Python 版本全红（v4.11.1 tag
  的 release workflow 因此在 gates 停下、未发布任何东西）。修复：二进制后缀
  （png/jpg/gif/pdf/zip/whl/字体等）跳过正文扫描——压缩流是像素不是行文，与既有
  「.ipynb 剥 base64 图片载荷」同一性质；内部标识/机器路径/凭证扫描仍按原文执行。
  新增 `tests/test_host_allowlist.py::test_leak_gate_skips_binary_assets_but_not_prose`
  守两侧：二进制确实跳过，且文本面（md/py/json/ipynb）一个都不许进白名单。
  另一个坑：本地跑 gate 时新图尚未 `git add`，而 gate 只扫已跟踪文件，所以本地
  全绿、CI 才红——新增二进制资产后要先 `git add` 再跑门禁。

## [4.11.0] - 2026-12-02

### Added

- **历史分钟分时三市场（cn/hk/us）**：`cli.kline.min_bars` 扩港股（5 位补零
  `00700`，`hk.` 前缀可选）与美股（裸 ticker `AAPL`，`.NASDAQ/.NYSE` 等后缀
  服务端自动剥离）；`cli.kline.min1` 盘中当日同步三市场（US 仅盘中 core 时段
  写入）。落库链：HK 16:40 / US 凌晨 05:40（北京时间）盘后 seal 落
  分钟线原始档（hk/us 集合）+ V2 同集合 `mkt.kline_min`（`hk.`/`us.` symbol
  前缀区分）；收盘档桶数 CN 241 / HK ≈331（半日市减半）/ US ≈391（跨北京
  午夜连续会话）。从上线日起累积，无上线前历史；hk/us 无对账源（上游分钟端点
  不支持港美码），质量监控走 seal 台账新鲜度。
- **min_bars 目录条目 1.10.0**：sym/returns/notes 三市场口径；`ranges.close`
  上界放宽至 1e6（覆盖美股高价股 BRK.A 量级，CN 实测样本远低于界）。

### Changed

- **分时保留窗收紧为滚动保留近期交易日**（2026-12-02 改拍板，替代 2026-11-28
  的「滚动 1 年」，对外不承诺固定天数）：目录 notes、门面 docstring、
  GUIDE/README/SKILL 同步；服务端查询守卫同窗收紧（超窗受控报错）。动机=
  只提供实际留存期内的近期数据，避免冷数据请求；1 年口径从未真正到达（数据
  2026-11-28 起累积）。旧口径文档（含 4.10.0 段「滚动保留 1 年」）以本段为准。
- `min1` docstring 美股「保留 36 小时」表述统一为「盘中写入、休市读上一交易日」
  （与 memo TTL 实际口径一致）。
- `kline.min_bars` estimate_cost note 补 hk/us 同档首发说明（档位仍 100~200，
  123 EC 为 CN 实测；hk/us 以 live 探针复核）。

## [4.10.0] - 2026-12-01

### Added

- **财报科目注册表治理（`statements_fields.yaml` 271→528 条目）**：hk/us composite
  键集盘点 263 未认领键全归位（键集 100% 认领棘轮）；hk 口径攻坚 13 键实证升格
  （Sq 族=上年比值×100、快照族=最新截面等，消费陷阱见
  `docs/STATEMENTS_GOVERNANCE.md` §8）；恒空键族 32 键分族处置（金融业细分科目
  恒 0 键登记 pending 挡位 + 聚合替代指引）；`feInterestIncome`/`feInterestExpense`
  与 C 类 3 键（其他债权投资公允价值变动/折旧摊销/可重分类 OCI）经年报 PDF 源
  逐位实证升格；金融业实拍键集补登记（income 面 14 键 + bs/cf/kf 三面 86 落点）；
  `note_codes` 补登记 `ProL`（53 码）并加兄弟仓伴生清单跨仓对账测试；kf 面量纲
  实证（金融业 10 比率键结构体标签(%)但存储小数）。
- **用户面**：`cli.statements` 类文档新增「恒空子项」聚合替代段（API.md/llms-full
  同步）；`docs/STATEMENTS_GOVERNANCE.md` 新增 §9.1 恒空键替代表与 §9 债务清单。

- **ETF 分钟线（1 分钟 close + 当日累计量额，无 OHLC）**：`cli.kline.min1("510300")`
  盘中当日、`cli.kline.min_bars("510300", day)` 历史档；与股票同一套链路——
  独立 15s warm（ETF 权威清单缓存（`cn_etf_listed`））写 `klinelive:min1:cn:{sym}`，
  15:40 `etf_min1_seal_cn` 落同一分钟线原始档（cn 集合）+ V2 `mkt.kline_min`，
  滚动保留 1 年。ETF 档从上线日起累积，无上线前历史；`live`/`bars_live` 仍仅股票。
  EC：`min1` 单票单次实测 63,726 EC（241 桶逐行构造，批量/全市场勿用）；
  `min_bars` 沿用单票单日 ≈123 EC（历史档 memo 永久缓存）。

## [4.9.7] - 2026-12-01

### Added

- **typed 门面字段级返回注解**：`tools/gen_typed_api.py` 从目录 `returns_shape` 为 42 个
  object-kind 方法生成函数式 `TypedDict`（如 `BonusSnapshotRow`），返回注解收窄为
  `XxxRow | dict[str, Any]`；array/无 shape 方法维持 `-> Any`（默认返回 DataFrame，
  不伪造结构）。复合字段类型（`object`/`array`/`ARR`/`map[string]any`）退化 `Any`，
  `$gte` 等非法 Python 字段名不进 TypedDict。纯注解增强，运行时零变化。
- **MCP 信封溯源增强**：`meta.data_freshness` 三态 `live`/`stale`/`unknown`（从数据
  显式截止日判定，升序序列 `date` 首行不算截止日）+ 新键 `meta.data_as_of`/
  `data_age_days`/`freshness_window_days`（窗口默认 7 天，`WMSHARE_MCP_STALE_DAYS`
  可覆盖）+ 信封顶层 `as_of`（对齐 SDK 门面 `{ok, as_of, data, meta}` 同层同义，
  `meta` 内仍无 as_of）+ `meta.source_rev`（随包目录 `upstream_rev`）。已登记
  [COMPATIBILITY.md](docs/COMPATIBILITY.md)（纯增量）。
- **`notice.query_by_symbol` 补 `market` 参数**（四源：script `cb189422` → skillhub
  分片 → 本仓 catalog 1.3.0 → 门面）：缺省按代码推断（6 位=cn / 5 位=hk，与 4.9.0
  市场路由同口径），显式 `market="hk"` 覆盖，不支持的市场返空；`cli.notice.list`
  尾插 keyword-only `market=""`（缺省不上送，字节兼容）。

### Changed

- **`notice.query_by_symbol` 的 `limit` 补口径文档**：desc 明示「服务端缺省 500」
  （desc-only，不设 `default:` 键——`cli.call` 的缺省注入会让
  `Client(max_limit<500)` 的裸调被 `LimitError` 拒绝，不得翻转该语义）。
- **kline 快照入口 typed 指引**：域 notes 补快照分工行（typed 类 docstring 随之）
  ——目录函数只收单票 sym，批量走门面列表（≥3 票自动路由 `snapshot_batch`）或
  `kline.snapshot_batch`。
- **目录守护 +8**（guard 101→109/384 = 28.39%）：`market.moneyflow` 四接口、
  `disc.bonus` 三接口、`kline.query_bars_live` 补 ranges（界复用同族已验证声明）。
- **文档面**：`docs/README.md` 计数刷新；llms-full 相对链接改绝对 URL（20→0）；
  逐码页口径说明诚实化（unit_kind 13 类「推断：」标注 + 64 码实测守护行 +
  77 码 XS 残片渲染层清洗为「未登记中文名」）；`docs/LIMITS.md` 新增「已知口径/
  单位缺口」节 + `cli.etf.nav` net_asset 不可用声明；`docs/DATA_CALENDAR.md`
  注入 `STATS_CHECKS@<sha256[:12]>` 快照锚点。
- **测试**：新增字段合同对账 ratchet（46 可对账面 / 24 严格相等 / 22 债务白名单
  只许减）与 97 接口静态锚点 ratchet（防回退门禁，标注非 live 真值）。

## [4.9.6] - 2026-12-01

### Changed

- **按需取数护栏（防无界回拉）**：`backtest.run` 的 `begin` 改为必传（`end` 缺省=今天）——
  此前缺省自动回拉 1990 年起全历史（≈1 万根、40 万 EC）；`valuation.daily_basic_multi`
  的 `begin` 改为必传——此前缺省开区间按票 × 全窗口（≤1,500 日文档 ≈2~2.6 万 EC/票，
  大清单百万级）计费。两者缺省均显式报 `UsageError` 并给按需指引，已登记
  [COMPATIBILITY.md](docs/COMPATIBILITY.md) 行为修正。
- **文档口径**：README/GUIDE/kline.bars 文档不再以「自上市首日全覆盖 / 首拉全史」为
  卖点——按需 `n=`（默认 120）为首选，长区间/全史降级为高成本进阶；目录层 `cli.call`
  明示直调绕过门面默认值/预检/成本估算。背景：生产实锤两个重度用户全市场全史回拉
  （两天合计 ≈3 亿 EC），全部绕开门面防护。

## [4.9.5] - 2026-11-30

### Changed

- **typed 门面类 docstring 注入域备注**：生成层 `_generated.py` 的每个命名空间
  类此前只有一句话标题——成本语义/冷缓存行为/入口分工只活在域 yaml notes 与
  GUIDE。现类 docstring 附「域备注」节（每域一次，不逐方法复制同一段），
  AI/IDE 侧搜到方法签名即可见选型指引；kline 11 个取数入口无指引的根因消除。
- **kline 同族签名缺省齐平**：`query_bars_adj` / `query_bars_props` /
  `query_bars_props_adj` / `query_valid_adj` / `query_at_anchor` /
  `query_at_anchor_adj` 六个变体此前回退 inventory 签名（`limit` 必填），与
  同族 `query_bars` 的 default 120 两源不一致；显式 params 后六者 `limit`
  缺省=120，`cli.call` 缺省时注入 120 字面量（与上游 script
  `DEFAULT(limit, kline.DEFAULT_LIMIT=120)` 逐字一致，非放宽合同）。
  required 落在带缺省参数之后的（`props` / `anchor_date`）在 typed 签名里
  成 keyword-only——保住目录合同参数顺序，kwargs 调用无感。

### Fixed

- **`cli.call("kline.bars")` 误用提示**：组合门面名（estimate 提示与文档里
  常见的写法）不是目录函数，此前只报「未知函数」——用户会被推向编造字符串
  路径。现错误信息指回 `cli.kline.bars(...)` 属性访问；真不存在的名字不受
  影响（FRIENDLY_INDEX 无命中时保持原错误）。

## [4.9.4] - 2026-11-30

### Fixed

- **MCP 分时包截断提示给出无解建议**：4.9.2 修尾盘截断时把 `next_action` 写成
  「提高 `max_rows`（<= 200 为默认可调上限）」，但 `MAX_ROWS=200` 是 schema
  （`MaxRowsArg` 的 `le=MAX_ROWS`）与 `_max_rows()` 的双重硬上限，而
  `wmshare_market` 的默认值本就是 200——调用方照此建议操作会被 schema 直接
  拒绝；且 `min_bars` 全天 241 桶 > 硬上限，MCP 单次永远拿不全。现按上限分档：
  未到上限时仍引导提 `max_rows`；已在硬上限时明示「单次硬上限 200」，并把
  全量的真正出口指向 SDK 门面 `cli.kline.min_bars(...)`（或 `output=summary`
  看聚合）。

## [4.9.3] - 2026-11-30

### Added

- **旧版客户端升级提示（服务端下发，SDK 读取）**：平台网关按 `X-WM-Client` 判定
  SDK 版本（最新版每 6 小时从 PyPI 刷新），落后时在响应挂
  `X-WM-SDK-Upgrade: latest=…; min=…; client=wmshare-py/…` 与 `X-WM-SDK-Latest`。
  SDK 现在读取该头并转成一条 `RuntimeWarning`（同进程同一版本组合只提示一次），
  文案区分「低于最低支持版本」与「落后于最新版」两种措辞，并给出
  `pip install -U "wmshare>=<latest>"`（服务端尚未拿到最新版时退化为
  `pip install -U wmshare`，不拼空约束）。
  平台侧低于最低支持版（内置 1.22.2）时还会给 App 属主发一条站内通知
  （open.winmale.com 消息中心，同 App 同客户端族 24h 一条），并把
  `LEGACY_SNAPSHOT_SPLICE_BLOCKED` 拦截文案与企微告警里的版本号改为动态解析。
  背景：2026-11-16/23/30 三次「500 票 `kline.snapshot` 逐票拼接」告警都来自
  停在 1.19.0 的自动化任务——服务端能拦（400，EC 0），但用户看不到，升级提示
  必须出现在他每天都会读的那条响应上。

## [4.9.2] - 2026-11-30

### Fixed

- **`estimate_cost("kline.min_bars")` 落到兜底「暂无成本模型」**：4.9.1 补登的
  档位分支只匹配目录名 `kline.query_min_bars`，而用户实际入口与 MCP
  `cost_estimate(mode='cost')` 的 target 都是门面名 `kline.min_bars`——两个都指向
  同一份服务端读取，档位必须一致。现改为双轨匹配（门面名 + 目录名），
  `cli.cost_estimate("kline.min_bars")` 返回实测档 `ec_lo=100 / ec_hi=200 /
  model="measured"`（123 EC，2026-11-30 live，冷热同价）。
- **MCP `wmshare_market(domain='kline', action='min_bars')` 丢下午尾盘**：`bars`
  是 dict 内的普通 list，既非 DataFrame（无 date/sas 列可判升序）也非顶层列表，
  于是走 `MAX_ROWS=200` 的**头部**截断——241 桶只回 09:30..13:44，下午 41 桶
  （13:45..15:00）不可达，而分时最新时段恰恰在尾盘。现对分时包的 `bars` 键
  按时间序列**尾部保留**（新增 `_TAIL_LIST_KEYS` 键名白名单，精确锁定 `bars`，
  不影响 holdertrade/by_date 等行数组的头部截断语义）；该场景的 `next_action`
  也从对定长单日包无意义的「缩小查询范围」改为可执行建议。

### Changed

- **MCP `wmshare_market` 描述补充历史分钟分时**：工具描述与示例此前只有「1 分钟
  分时」（`minute`），未提及 4.9.0 新增的历史 seal 档；`date` 参数说明也补上
  「`domain='kline'` 且 `action='min_bars'` 时为交易日（缺省=最新已 seal）」。
  该参数注解就地内联（`DateArg` 被 9+ 工具共用，不改全局）。

### Docs

- **GUIDE 补历史分时**：行情节新增 `cli.kline.min_bars` 用法与语义（无 OHLC、
  量额累计、滚动 1 年、≈123 EC），§5.5「两种负载两种取法」表格新增「历史分时」
  行——此前 `examples/38_minute_bars.py` 的 docstring 指向 GUIDE「行情」节但
  该节并无对应内容。
- **BACKLOG 登记 min_bars 余项**：引擎侧三件（clan 标签 / decoder 拼写 / SORTBY
  错误文案）逐条写明不动的理由；G6-G10 五项可选余项（api_pack 拍摄、字段级
  shape、INDICATORS 入口句、inventory exports、成本档 audit_ec 场景）登记待办。

## [4.9.1] - 2026-11-30

### Fixed

- **`kline.min_bars`（4.9.0 新面）的 `estimate_cost` 档位补登**：单票单交易日
  一档直读实测 **123 EC**（2026-11-30 live，冷热同价——历史档不可变+服务端
  memo 永久缓存，复跑不再省；固定底=eval 网关底价）。4.9.0 包内该门面可用
  但成本档缺位（模型在发版 tag 后半小时补齐）；4.9.1 一并补登 4.9.0 变更
  日志漏写的 min_bars 条目（见 4.9.0 Added）。

## [4.9.0] - 2026-11-30

### Added

- **`cli.kline.min_bars`（历史分钟分时 seal 档，仅 A 股）**：单票单交易日分时包
  `{trading_day, updated_at, bar_n, bars}`（收盘档 241 桶、1 分钟粒度
  0930..1130+1305..1500）。数据链=winmale sealmin1 每交易日 15:40 盘后
  memo→Mongo（2026-11-28 起累积），**滚动保留 1 年**（超窗受控报错，1 年外
  =设计内淘汰）；无档返回 `[]`。分时语义=分钟收盘+量额，**无 OHLC**；
  `volume/amount` 为当日累计，分钟增量=相邻行差分（客户端一行 diff，零 EC）。
  **EC 保护三铁律**（实测 2026-11-30：单票单日一档直读 123 EC，冷热同价）：
  服务端 bars 原样直出不逐行构造、memo 永久缓存、单票单日受控面（无多日
  循环口，全市场遍历按票数 ×123 EC 线性）。与 `cli.kline.min1` 分工：
  min1=当日盘中 memo，min_bars=历史 seal 档。MCP `wmshare_market` 新增
  `kline→min_bars` action；`estimate_cost` 实测档位已登记。
- **`cli.statements.*` 新增 `period="both"` 双视图一次拉取**：单次 `store.query`
  窗口拉 `years*4` 个季度文档、脚本内双透视，返回 `{"annual": DF, "quarter": DF}`——
  语义与分别调 annual/quarter 等价，但同一批季度文档只付一遍 store 读取钱
  （quarter 文档是 annual 档的真子集，两次调用约多付 1/4 财报成本）。
  annual/quarter 单视图行为不变；离线回放对 `both` 显式 `replay_unsupported`
  （冻结夹具无 quarter 键数据，不造假）。
- **`cost_estimate` 新增 `anchor_page` 档（`kline.query_at_anchor(_adj)` /
  `moneyflow.query_bars_anchor`）**：回补分页原语无固定单价（冷/热差 300 倍），
  `ec_lo/ec_hi` 如实返回 `None` 不编造；`note` 写生产实测口径（2026-11-28 审计
  72,255/页冷、2026-11-30 call_log 23,237~46,474/笔、memo 热 226/页）并指路
  日更正确入口（`cli.kline.bars(begin=, end=)` / `snapshot_batch`）。
- **示例 `37_backfill_vs_daily.py`**：回补 vs 日更取数纪律的逐段对照
  （日更批量快照 / 缺口补齐 / 反模式成本对照，离线可跑）。

### Changed

- **market 解析统一（行为修正）**：`cli.call` 此前从不向 eval 传 market，
  body.market 恒为会话默认（默认 cn）——5 位港股码在 cn 客户端发出必报
  `MARKET_MISMATCH`；`notice.find(market='hk')` 的 market 只落到 XS 脚本参数层、
  到不了网关路由读的 body 层。4.9.0 起按「显式 kwargs `market=` > 代码形态推断
  （6 位=cn / 5 位=hk；字母码限 kline/notice 域=us）> 会话默认」解析，
  求值锚点随解析结果切换；会话字段 `self.market` 不变（单位换算口径不受影响）。
  网关 `MARKET_MISMATCH` 拒绝翻译为中文指引（写明归属注册表与两种修法），
  不再透传英文原串。
- **成本提示修正**：`range_rows` 档同时命中目录名与友好门面名（此前只认
  `kline.query_bars` 这个目录合同不接受 begin/end 的名字）；超限引导文案补
  `cli.` 前缀（`cli.kline.bars(begin=, end=)`）并按域附服务端上限（kline 1000 /
  moneyflow 500）；无模型 fallback 删除「多数读接口在数百 EC 量级」的误导表述。
  `api/__init__` 区间未覆盖报错的「上游单次硬上限 10000 行」过期文案更新为
  现行域级帽（2026-11-24 起 kline 1000 / moneyflow 500）。

### Docs

- GUIDE：K 线取数选型表 + 「回补 vs 日更」配方（§5.5）、market 优先级语义（§2.5）、
  statements 双视图与期次键连字符口径订正（§3）；LIMITS：通用熔断与域级帽对照、
  回补脚本 `ec_warn_threshold` 建议；AI.md/SKILL.md 同步日更与双视图指引；
  notice 目录 market 参数补 desc。
- examples/38_minute_bars.py：历史分时用法（`day` 缺省=最新已 seal 交易日；
  量额为当日累计，分钟增量=相邻行 diff）。

## [4.8.1] - 2026-11-30

### Fixed

- **期权 `estimate_cost` 三面模型落档（live 实测校准）**：`option.contracts`
  冷态首查=标的 u 档冷读 ≈700 EC/行 × 合约全集（1,452~5,114 行），普遍触单次
  1M EC 封顶、复跑走结果 memo ≈200；`option.bars` 冷 ≈210 EC/行 + ≈1K 底
  （实测 5 行 1,069、120 行 25,458）、复跑 ≈236；`option.chain` 冷态实测
  37~95 万 EC（CONOF 合并 ≈250 EC/行 × 合约全集，随标的大小线性）、复跑 ≈254。
  配套服务端成本治理（script `37a7bc64`）：contracts/chain 的标的档双读合一、
  memo 检查前置、chain 合并 CONOF 化（逐行 append O(n²) 与 contracts 事故同病）。
- **`option.chain` T 型排序反向修复（script `c265a780`）**：XS `SORTBY` 数值键
  为降序——T 型截面此前整表反向（行权价降序、同价 P 前 C），键取负得升序，
  域测试补「行权价升序 + C/P 分组」断言防回退。

## [4.8.0] - 2026-11-29

### Added

- **期权域 `deriv.option`（仅金融期权 SSE/SZSE/CFFEX 起步）**：`cli.option.contracts`
  （标的合约主档，主档=曾存在全集含已摘牌）、`cli.option.bars`（单合约日行情，
  date 升序；价=元/量=张/额=元）、`cli.option.chain`（标的 T 型截面，主档×当日
  行情合并、行权价升序 C/P 分组）。采集=opt_basic/opt_daily 分所三任务
  （主档 full 快照档，单次 12,000 行上游帽 offset 翻页取全；日行情分所免翻页）；
  标的代码必须带 .SH/.SZ 后缀（CFFEX 指数期权的标的是 .SH 结尾，读面自动命中
  归属所）。历史起点 SSE 2015-02-09、SZSE/CFFEX 2019-12-23；商品期权与
  IV/希腊字母登记不做。estimate_cost 按生产 metering 实测校准（memo/直读分档）。
- **freeholder 流通口径改接线（原位翻转+全史回补）**：`cli.equity.query_holder10`
  出参合同不变、语义翻转为**流通口径**（榜单=流通股东前十、`hold_num_ratio`=
  占流通股本比例小数、限售控股股东不入榜）；上游流通版报告逐票全报告期回补
  （5,681 票/272,868 清洗档），采集层完成列名映射（FREE_HOLDNUM_RATIO→
  HOLD_NUM_RATIO），下游代码零改；历史脏行 >100% 按缺失处理（4/272,868 档，
  量级守护 [0,1] 不放宽）。季度兜底接线（此前文档声称已接实际未接）+ stats
  索引集合名 typo 修复；`cn_equity_freeholders.quarterly` 全市场兜底 DAG 上线。

### Changed

- 站点/文档计数级联：32 个数据域 · 383 个底层函数 · 193 个核心接口 ·
  216 个 friendly API · 36 个编号示例；MCP `wmshare_market` 新增
  `option→contracts|bars|chain` action。

## [4.7.2] - 2026-11-28

### Fixed

- **`estimate_cost` 的 `holdertrade.by_date` 冷态档位修正**：此前按记忆命中态录成
  1,100~4,300 EC，逐日首查实测为 **≈400 + 215 EC/行**（39 行 8,046、53 行 11,289、
  74 行 16,611），区间改为 1,000~18,000 并在 note 标注复跑缓存档（≈1,100~2,600）；
  避免按旧档位误判日档查询成本。

## [4.7.1] - 2026-11-28

### Fixed

- **股东增减持两处源端边界**：①`change_ratio`/`after_ratio` 上游偶发 >100%（源缺陷；
  全史实测 after_ratio 1,383/482,345 行、change_ratio 143 行）此前会落键并打穿量级
  守护，令**整次** `holdertrade.by_date`/`by_symbol` 抛 DataError——现按缺失处理
  （不落键、不补 0），守护范围保持 [0,1] 不放宽。

### Changed

- **`holdertrade.by_symbol` 单次上限 200 条**（服务端受控报错，不静默截断）：逐行
  `.append()` 收集按长度计费且超线性，实测 limit=20 ≈7,111 EC、limit=500 ≈107 万 EC，
  故收口到 200；`estimate_cost` 改为按 limit 估算（≈4,000 EC 底 + 超线性项，
  例如 limit=100 ≈4.6~7.9 万 EC）。更长历史用 `by_date` 按公告日取。

## [4.7.0] - 2026-11-28

> 4.6.0 未单独发版，本版一并发布其变更（MCP outputSchema、friendly API 示例、
> action 枚举同源等，见下一条目）。

### Added

- **股东增减持新域 `market.holdertrade`**：`cli.holdertrade.by_date`（单公告日
  全市场，按变动股数降序）/ `cli.holdertrade.by_symbol`（单票全史，date 升序）。
  字段 date / symbol / holder / holder_type / holder_role / direction /
  change_vol / change_ratio / after_share / after_ratio / avg_price；量=股、
  率=小数、价=元。可选字段源端为 NaN 时**省略键**（不补 0），调用方以缺失
  判断「未披露」。数据链路四层（raw `cn_holder_trade` 一公告日一档 → BSSAA
  清洗 `cn.holdertrade.LIST` → 脚本域 → SDK/MCP），全史 2010-01 起，@daily
  日更。附 `examples/35_holder_trade.py`；MCP 走
  `wmshare_market(domain="holdertrade", action="by_date"|"by_symbol")`。
  口径：上游不返回交易发生日列，行只有公告日；holder_type G=高管 / C=大股东
  （≥5%，含机构）/ P=机构投资者，以源披露为准。
- **`estimate_cost` 补 holdertrade 两档实测**（`model="measured"`，按生产
  `metering.ec_cost` 冷/热实测校准，数值与日期见 note）。

## [4.6.0] - 2026-11-27

### Added

- **MCP 全部工具字段级 outputSchema**：protocol 层把工具返回注解就地覆写为
  `core.Envelope`（函数式 TypedDict，规避 ForwardRef 探测吃掉 `NotRequired`
  的坑），29 个工具的 outputSchema 从宽松 object 变 `{ok, as_of, data, meta}`
  字段级契约，成功/错误两路径均过 FastMCP 双重校验；新增 `wmshare://envelope`
  resource 说明信封结构与两形态差异。
- **friendly API 路由示例零占位可执行**：`_example` 只产出可执行字面量
  （规则推导 + 手工表 15 条），30 条 `<REQUIRED>` 棘轮清零并删除生产点；
  自动示例统一 `cli.` 前缀，description 带返回形态后缀；新增全路由
  ast.parse + 签名绑定门禁，示例不可执行直接红。
- **wmshare_market action 枚举同源**：action 参数 description 与
  `MARKET_ACTIONS` 常量同源等值断言，杜绝枚举清单双处漂移。

### Fixed

- **MCP 通用网关拦截内部名**：`tools.call` / `batch` / `cost` 三入口统一拦截
  `is_internal_name` 与目录 `internal: true` 项（catalog 分支复用已加载 fn），
  内部域不再可绕道通用网关直调；新增 6 组合参数化网关测试。
- **`*_pct` 口径统一小数**：MCP instructions 与 `wmshare://units` 的百分数
  旧口径写法（80.3%）统一为小数（0.803=80.3%），examples/04 与 README
  few-shot 同步；test_docs 口径门禁扩到 8 个 Agent 面 + stale_claims。
- **错误码全集补登**：`gen_errors` 扫描扩为双模式（`self.code` 赋值 +
  `code or` 兜底，`\b` 防误报），补登 10 个漏网码（gateway_policy /
  credential_required / auth / catalog / tool 与 client.py HTTP 映射兜底
  5 项）；SECURITY.md demo/as_of 过时描述对齐现行网关策略。

## [4.5.0] - 2026-11-26

### Added

- **放行内部报表域的附注提取三函数进目录（`cli.call` 直调；4.4.0 组合面的底层原函数）**：
  `note_index`（附注角标）/ `notes_for`（附注明细卡）/ `note_stmt_values`（报表行值），
  挂内部命名空间下（属性面/搜索/文档/MCP 不露出，直调形如
  `cli.call("<内部域>.notes_for", sym=…, code=…, period=…)`）。目录合同
  （params/returns/example）落 `fund.statements.yaml` v1.4.0，
  inventory 上游 rev 前进至 `edf8dd2d`（388 = 374 对外 + 14 内部）。
  - **口径警示（与认证三表分离）**：`note_stmt_values` 是提取车道重建的报表行值
    （全文车道优先、存量回落，构建期定线），**不是** `fin.balance/fin.income/fin.cashflow`
    认证宽表——重述调整与车道回落会造成两源差异，对账必须先与
    `cli.statements.balance/income/cashflow` diff 核对、以三表为准；正式数值结论一律
    用三表组合面。`notes_for` 返回披露原文提取卡（原值字符串+千分位），非结构化报表数字。
  - 内部域属性锁不松：`cli.rptdom` 属性访问 / `cat.search` / friendly 属性 / docs / MCP
    仍不露出（仅 `cli.call` 直调）。
  - EC 档位实测（2026-11-26 test-api）：notes_for 显式期 ≈4.2k 起（随域数放大）、
    note_index ≈68 万、note_stmt_values ≈5.4k；已登记 `estimate_cost`。

### Changed

- **inventory 上游同步（964affe0 → edf8dd2d）**：上游新增 `kline.bars(sym, begin, end)`
  （区间日 K 直调）暂登记 INTERNAL_HELPERS 不进目录——与 friendly 组合面
  `cli.kline.bars` 同名，公开待独立评估（EC 档位/区间护栏/双面歧义）。

## [4.4.0] - 2026-11-26

### Added

- **`cli.statements.notes` / `notes_index` / `policies`：财报附注与会计政策组合门面（仅 A 股）**，
  与平台专业版「经营分析·会计政策」页及 skill 侧 `wm-statements view=notes` 同构，读取脚本镜像上游实现：
  - `notes(symbol, code, period=None)` → 附注明细卡 `{found, code, cn, period, source, sections}`。
    科目认目录代码（MFNS/IO/PPE 等 53 码）也认中文名（脚本内按附注目录双匹配）；
    `period` 缺省在脚本内解析该科目最新期（单次请求）；`found=false` = 该科目该期
    尚未入附注库（覆盖以返回为准，勿外推）；`source` 为平台提取车道标识（全文车道
    优先、存量车道回落）。不做聊天侧的段数截断，返回全量卡片。
  - `notes_index(symbol)` → 附注覆盖角标 DataFrame `{code, cn, period}`（code 升序、
    期内 period 降序；periods 为各提取车道并集）。查明细前先探覆盖，避免空跑。
  - `policies(symbol, period=None, hist_years=0, with_quote=True)` → 会计政策卡
    `{symbol, periods, period, cards, hist}`（镜像专业版页合同）：当期全套卡含
    `quote` 政策原文串；`hist` 全期历史卡**不含 quote**（体积控制），`hist_years>0`
    截最近 N 期。提取车道按期解析（全文车道优先、无车道存量回落，两线卡不混），
    跨期 diff 不出假变更；`period` 不在期次表回落最新年报；仅年报期（12-31）。
  - MCP `wmshare_statement` 同步新增 `notes` / `notes_index` / `policies` 三个 action
    （新增 `code` / `period` / `hist_years` / `with_quote` 参数）。
  - **EC 成本（2026-11-26 test-api 实测，已登记 `estimate_cost`）**：`notes` 显式期
    ≈1.4 万 EC、缺省期先跑全量角标解析 ≈68 万 EC（**例行查询请显式传期**）；
    `notes_index` ≈97 万 EC/次（近沙箱计算上限，勿循环调用）；`policies` ≈3.8 万~7.3 万 EC。
  - 组合门面（eval 读取脚本），不新增目录函数、不经过目录合同的单位换算与量级守护层；
    附注库覆盖为持续扩充的白名单制，以 `notes_index` / `found` 返回为准。

## [4.3.0] - 2026-11-26

### Changed

- **`valuation.daily_basic` 的 `circ_mv` / `float_share` 改用「无限售股份」（自由流通口径）**。
  此前取上游股本快照的「流通股份」，实测该字段恒等于「总股份」（600519 16 档 /
  000001 63 档 / 301558 17 档逐档核对）——于是 `circ_mv ≡ total_mv`，次新股的自由
  流通市值被大幅高估：最极端 688801 只流通 4.16%（虚增约 24 倍）、688781 4.16%、
  001399 5.81%，全市场 **3,082 / 6,167 票**受影响。
  现在 `circ_mv = 当日收盘 × 当日无限售股份`，行内仍满足
  `circ_mv / float_share == 当日 close`，常态 `circ_mv ≤ total_mv`。
  - **影响面**：只改数值口径；签名、信封、字段集均不变（仍 10 字段）。
  - **历史边界**：只有 repair 窗口（默认近 60 交易日）内的行被重写，窗口外的旧行
    仍是「流通股份」口径，同一条序列可能出现一次跳变。
  - **迁移**：需要口径一致的长历史请用 `total_mv`；或先用
    `cli.valuation.daily_basic(symbol, begin=…, end=…)` 确认该区间的口径边界。

### Fixed

- `cli.equity.query_buyback_detail` / `query_buyback_plan` 对港股标的返回 `None`
  （调用方 `len()` 直接崩）→ 改为空行数组 / 空表；`query_buyback_detail` 的
  **返回形态保持不变**（历史契约是行数组，不经 `_out`），只把 `None` 归一为 `[]`。
- `cli.equity.query_holder10` 对非 A 股标的静默返回空表 → 改为抛
  `UsageError(code="market")` 并指向港股替代入口 `cli.intl.query_shareholders`
  （口径不同：主要股东权益披露，不是「十大流通股东」）。

## [4.2.2] - 2026-11-25

### Fixed

- **内部目录命名空间不再对外暴露底层函数名**。此前隐藏规则只落在文档生成器，
  运行时完全没有过滤：内部命名空间的五个函数属性直达、`dir(cli)` 补全可见、
  `cat.search("报表")` 首条即命中内部函数。Agent 照着检索结果调用，又撞上
  该函数要求 `fin.*` 全名 domain，形成误导路径。现在统一由
  `wmshare.catalog.INTERNAL_CATALOG_NS` 收口：
  - `cat.search()` 跳过内部命名空间（MCP `wmshare_search` 随之修复）
  - `dir(cli)` 不再列出；内部命名空间的属性直达报错并给出替代指引
  - `cli.statements.statement` / `statement_years` / `statement_compare` /
    `statement_tree` 四条动态透传一并关闭——它们此前会经 `_Api.__getattr__`
    绕过 Client 层拦截，把内部函数漏回给用户
  - MCP `wmshare_contract(kind="function")` 与
    `wmshare://catalog/function/{name}` 资源对内部函数拒绝并给替代指引；
    `api_routes` 的 `catalog_function` 字段对内部底层置 `null`
  - 类型化门面不再生成内部命名空间类；`gen_llms` / `gen_api_docs` 略去整域
    notes（此前 `llms-full.txt` 与 `docs/API.md` 会输出「domain 取值
    fin.balance_sheet / ...」这类内部参数契约）
  - 保留 `cli.call()` 对内部函数的底层直调（`cli.statements.audit` 依赖它）、
    `cat.function()` 目录查询，以及 `cat.namespaces()` / `stats()` 的全量口径

  对外接口 `cli.statements.balance / income / cashflow / indicators / audit`
  行为完全一致，无需迁移。

- 内部三表透视族的 `domain` 参数补齐取值说明，并给其中两个函数补上与另两个
  一致的 enum 声明（此前四者对同一参数口径不一）。

## [4.2.1] - 2026-11-25

### Fixed

- 站点接口文档生成：`kline.adj_factor` / `index.bars` 两条组合面在
  `tools/_introspect.py::FALLBACK_RETURNS` 补返回说明（站点生成器
  `scripts/gen-api-docs.py` 要求每个接口有返回说明与字段表，缺则拒绝生成并
  报「返回说明与字段表双缺」）。接口行为与 4.2.0 完全一致。

## [4.2.0] - 2026-11-25

### Added

- `cli.gold.symbols() / bars(symbol, n) / query_bars(symbol, begin, end, limit)`：
  **金交所现货日线**（Au99.99 / Au(T+D) / Ag(T+D) / Pt99.95 等）。数据本就在库
  日更（airflow 每交易日 17:30 → `mkt.futures_kline` 的 `exchange="SGE"` 品种族），
  此前读不到是因为期货归一器会 UPPER 品种段、而存储键大小写敏感。口径：
  **价=元/克、量=千克、额=元**（实测 `volume×1000×close ≈ amount`），与期货
  （元/吨、手、万元）不同，故独立成域。`percent` 由 `change1` 派生（上游
  `pre_settle/pre_close` 恒 0、`percent` 为 nil）。
- `cli.kline.adj_factor(symbol, n=120, begin=None, end=None)`：**累计复权因子**
  （`hfq_close / nr_close`，ipo 起算、长期递增）。组合面（两次取数内积），
  不新增目录函数；需要最新日恒为 1 的归一因子时除末值即可。
- `cli.index.bars(key, freq="W"|"M", n=120, begin=None, end=None)`：**指数周/月 K 线**
  （SDK 聚合；上游不派生指数周月 K）。`date`=周期内最后交易日，含未走完的当前
  周期，`percent` 由周期末收盘重算。此前 `kline.bars(freq="W")` 对指数报
  `UsageError(code="freq")`，该限制保留（语义不同：一个是原生派生、一个是聚合）。
- `valuation.daily_basic` / `daily_basic_multi` 新增 **`total_share` / `float_share`**
  两个字段（当日总股本 / 流通股本，单位股）——与市值族同源，故行内满足
  `total_mv / total_share ≈ close`，可用作市值口径的自检锚。字段全集 8 → 10。
  注意上游披露的「流通股份」实测恒等于「总股份」，故 `float_share == total_share`；
  真实可流通口径为「无限售股份」，无逐日源，暂不落。

### Changed

- **行为修正（数据正确性）**：`valuation.daily_basic` / `daily_basic_multi` 的
  `total_mv` / `circ_mv` / `turnover_rate` / `dv_ttm` 由「取物化时刻最新行情」
  改为「按行日期取当日值」。字段名、单位、返回形态均不变。
  - 缺陷事实：旧实现用 `$MV_LAST / $MV_FREE_LAST / $TURNOVER_RATE_LAST /
    $BONUS_RATE_TTM_LAST` 配 `AT(锚日)` 求「某日的市值族」，但这四个码的缓存
    级别是 symbol、定义里带 `LAST(store.latest(...))`——**取的是求值时刻的 K 线
    tip**，`AT` 只改求值锚不会让 `LAST` 回到锚日。实测（600519，总股本
    1,250,081,601）：11-19/11-20/11-23 三行的 `total_mv` 分别等于
    11-20/11-23/11-24 收盘 × 股本（**前视一天，误差为 0**）；11-06～11-18
    九个交易日四字段完全冻结（事故修复把同一 tip 写进多行）。
  - 影响面：2026-11-18 起物化的全部历史行中，市值族与换手率/股息率可能存在
    同日错位或整段冻结。`pe_ttm/pb/ps/pr` 走 `HIST_STATS` 序列，**不受影响**。
  - 迁移：无需改代码。历史行由 airflow `pipeline.cn.valuation_daily.manual`
    传 `{"repair_mv_days": 60}` 重写近 60 交易日整行（近窗自愈也会顺带刷新
    缺股本列的老行）。跨窗口的自查方法：`total_mv / total_share` 应等于当日
    `close`（偏差 >0.5% 即为旧口径遗留）。
  - 防复发：`daily_data_guard` 新增 `valuation_daily_mv_consistency` 检测器
    （行内自洽 + 跨日不冻结，近 10 交易日抽样 300 票），偏差或冻结即告警。

## [4.0.0] - 2026-11-25

### Changed

- **版本线重置（MAJOR）**：自本版本起仓库提交历史重置为单基线提交；版本号在
  旧线末版 3.7.1 之上叠加 MAJOR 至 4.0.0，已安装用户 `pip install -U wmshare`
  可正常升级，无版本号回退歧义。代码功能面与 3.7.1 完全一致，此前 1.7.0–3.7.1
  的发布记录与逐版发行说明可在 PyPI 历史版本页查阅。
