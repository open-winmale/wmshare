# AGENTS.md

给 AI 编码代理（Claude Code、ZCode、Codex…）的仓库工作约定。人类贡献者的唯一事实源是
[CONTRIBUTING.md](CONTRIBUTING.md)，本文件只是代理视角的摘要；两者冲突时以 CONTRIBUTING 为准。

## 门禁（提交前全部跑一遍，CI 同款）

```bash
ruff check .                          # lint（语法/未定义名/未使用/导入序/bugbear）
python tools/check_leak.py            # 泄漏 / 竞品名 / 凭证字面量
python tools/validate_catalog.py      # 目录合同 + 防编造
python tools/check_counts.py          # 对外计数正向断言（真源=目录运行时值，防旧值回潮；见规范 §5.5）
python tools/validate_routing.py      # 路由门禁：意图→路由电池（30 条棘轮）+ 309 门面解析/处方 + 公开函数 cn 召回（2026-12-25 起；夹具 tests/fixtures/routing_cases.json 只增不减）
python tools/extract_metric_taxonomy.py --check  # 指标适配层 sidecar 漂移
python tools/validate_metric_taxonomy.py         # sidecar 与 metrics.json 1:1
python tools/validate_units.py                   # 单位台账（手/亿元/百分数）
python tools/check_version.py --check  # 六处版本声明互校（含 SECURITY.md 表头）
python tools/guard_coverage.py --min 0.25  # 守护声明覆盖率下限（防回退；不带 --min 只打印不判定。阈值以 tests/test_guard_baseline.py 基线为准，收紧时同步本行与 ci.yml）
python -m tools.audit_units drift --strict  # shape/units/ranges 声明漂移（ERROR/WARN 均拦）
python tools/validate_doc_spec.py                 # 文档规范：when_to_use/boundary 必填 + options↔门面白名单（docs_visible 全量=当前 api_pack meta 值，含 24 组合面；数字随语料补齐只增不减）
python tools/validate_field_spec.py               # 字段契约：命名/单位/时点/容器行字段（规范见 docs/FIELD_CONVENTIONS.md；存量 allowlist 只降不增）
python tools/audit_field_spec.py                  # 只读清欠清单（按规则/接口汇总；--write-allowlist 冻结存量）
python tools/validate_examples.py                 # 示例/样本门禁：presence/params/freshness/shape-drift（allowlist 只降不增）
python tools/check_where_semantics.py             # where 语义门禁：行业键字段禁中文名等值（静默 0 行）、数组标签字段禁 CONTAINS（子串误伤+无法下推；见 GUIDE §4.0）
python tools/audit_examples.py --check            # 示例审计棘轮：四行元信息/文档锚点/无漏测/域 40、docs_visible≥153
python tools/check_license.py --check             # License 一致性（BSD-3-Clause）
python tools/gen_api_docs.py --check  # 以下为生成物漂移门禁
python tools/gen_typed_api.py --check
python tools/gen_openapi.py --check
python tools/gen_llms.py --check
python tools/gen_indicators.py --check   # INDICATORS.md + indicators/ 逐码页
python tools/gen_errors.py --check       # docs/ERRORS.md（错误码全集来自源码扫描）
python tools/gen_data_calendar.py --check  # 兄弟仓缺失时 SKIP
python tools/gen_coverage.py --check       # docs/coverage.json 数据覆盖边界单源（域声明×LIMITS §6×更新日历）
python tools/gen_changelog_feed.py --check # docs/changelog.xml
python tools/gen_server.py --check        # server.json 漂移（随 __version__ 生成）
python -m mypy
pytest -q --cov-branch                # 离线全量（行/分支覆盖率 ≥85%，CI 同款）
```

## 硬规则

- **先查已有指标，再写计算代码（最高优先级）**：任何指标/序列/分位，动手算之前必须先在
  `../script` 与 wmshare 里找「是否已有算好的」——`cat.search` / `cat.function` 查指标码，
  再到 `../script` 的 `sys/**` 与 `web_echo/**` 里找现成函数/预热缓存。**自己从头重算等于
  重复造轮子且口径必然漂移**（历史教训：绕过平台序列自算分位，把 2020 年的分位当今天用）。
  只有确认「没有」或「有但不可用」时才自己算，且必须在注释里写明理由。
- **先查目录再写代码**：指标码/函数名/参数一律 `wmshare.load()` 后
  `cat.search / cat.function` 确认，禁止凭记忆编造；
- **公开文档零竞品名、零导流话术**（CTA 禁词表见 `tests/test_docs.py::test_docs_no_ad_diversion_cta`，
  Gitee 内容风控会拦截导流类措辞，故全库执行）；
- **生成物不手改**：docs/API.md、docs/fields.json、docs/api_pack.json、
  docs/api_pack_samples.json（维护者联网拍摄）、docs/openapi.json、
  docs/swagger.html、llms.txt、llms-full.txt、docs/INDICATORS.md、docs/indicators/、
  docs/ERRORS.md、docs/DATA_CALENDAR.md、docs/changelog.xml
  由 `tools/gen_*.py` 生成——改源头后重新生成，漂移门禁会拦截手改；
- **公开面变更走兼容政策**：接口签名、返回字段、单位、信封、异常 `code` 的破坏性
  变更只能在 MAJOR；弃用窗口 ≥1 个 MINOR，按 `docs/COMPATIBILITY.md` 登记
  `Deprecated`（替代写法 + 移除版本），不得静默删除；
- **README ≤270 行**（`test_readme_is_lean`）：README 是
  「数据资产店面」——标语、三层入口、账号档位与权益、12 章数据表（深链开放平台接口页）、
  示例与截图、上手教程、按需取数；how-to 与完整意图表下沉 `docs/GUIDE.md`，指标/单位细则归接口页。
  README 的深链由 `test_readme_open_platform_links_resolve` 对拍 `docs/api_pack.json`；
- **README 不写配额数字**：档位权益只给定性对照 + 权威链接（`winmale.com/profile`、
  `open.winmale.com/console`、`docs?key=rate-limits`、`docs?key=appkey`）。配额由后端
  `membership_quota_profiles` 配置、运营可调，写死必然过期；`test_readme_tier_links_are_authoritative`
  会拦下「顺手补个数字」的改动。免费档按注册天数分四级衰减，静态表格一定会写错；
- **不要写「绕开限流」当卖点**：限流是约束不是功能。对外一律讲「按需取数」——拉多少付多少、
  批量省请求不省 EC、先 `cost_estimate` 再取；绝对 EC 量级表放 GUIDE/LIMITS，不进 README；
- **对外计数只做正向断言，不做「过时值黑名单」（MUST，2026-12-22）**：README/GUIDE/
  API.md/llms*/SKILL.md 里每个「N 个数据域 / N 个底层函数 / N 个核心接口 / N 个指标代码」
  必须等于目录运行时真源，由 `python tools/check_counts.py` 逐处比对（规范见
  `docs/INTERFACE_SPEC.md` §5.5）。**禁止靠往黑名单里加旧数字解决问题**——黑名单只能
  覆盖已犯过的错，坏值写法无穷（换数字/插 HTML 标签/换名词/改表格列）；站点
  `"36 个数据域"` 匹配不到 `<strong>36</strong>个数据域`，假绿一周就是教训。
  新增计数口径先补 `NOUN_TO_KEY`；跨仓数字（技能/Role）必须带「SkillHub」溯源。
- **新增示例**：`NN_主题.py` 编号进 examples/ 课程表，docstring 四行元信息
  （前提/运行/学到/文档），`main(cli=None)` 可注入，tests 端到端覆盖，并加进 examples/README.md 索引；
- **文档引用全部受门禁校验**：README/GUIDE/AI 里的 `cli.*` 调用、`$指标码`、`cat.*` 方法、
  域 id 必须真实存在；
- **凭证纪律**：密钥只走环境变量或 `~/.wmshare/credentials.env`，任何密钥字面量不得入库；
- **发版必须同步托管 MCP 运行时（2026-12-30 硬规则）**：每次新版本发上 PyPI 后，必须重部署
  `../wmshare-mcp-server`（test 先行、prod 需用户明示确认），并跑其
  `deploy/scripts/check_sdk_sync.sh` 确认线上 healthz `wmshare_version` 等于 PyPI 最新版——
  落后即事故（12-18 部署 4.48.1 后 SDK 连发 14 版无人重部署的教训；服务器 pip 默认走
  阿里云 ECS 镜像会滞后，deploy.sh 已默认强制官方源）；
- 提交信息用 conventional 前缀（`feat:`/`fix:`/`docs:`/`chore:`）。

## 2.0 接口契约（破坏性变更已定版，新代码必须遵守）

- **返回形态**：门面（`cli.ns.method`）行表/序列默认 DataFrame（date 升序=旧→新；
  `_out()` 收口）；面板/时序组合面用统一信封 `{ok, as_of, data, meta}`；
  底层 `cli.call` 保持行数组。`_df` 已废除，`_raw=True` 是唯一原始口径逃生口。
- **单位**：率=小数/额=元/量=股全库默认；台账（units.yaml overrides/facades）是
  **运行时换算声明**（`ledger_convert`/`apply_facade_units` 消费），不是纯文档；
  新增偏离口径的码必须登记台账 + `validate_units` 锚点测试。
- **内部函数**：目录标 `internal: true`（fmt_* 等）不进任何门面属性直达；
  新增辅助函数默认标 internal。
- **接口设计三硬规（4.26.0，全文见 docs/INTERFACE_SPEC.md §1.4-1.6）**：目录设计先对标外部成熟目录（提供哪些/名称/参数/返回四件）；**锚点三分法**（数据日/报告期/事件日锚任一自证，豁免类诚实留空——FIELD_CONVENTIONS §2）；**组合面六条可用性门槛**（任务句 wtu/一跳可用/返回带锚/方法级示例/一键测试或豁免/成本模型登记）+ **缺省参数成本规则**（缺省不得超显式一个数量级）+ 双暴露禁令；全量重审结论见 docs/INTERFACE_REVIEW.md；
- **新接口验收模板**：目录 yaml（units/ranges/checks 非空声明）→ FRIENDLY_INDEX →
  六 gen 再生成 → INDICATORS 锚点 → examples 课程表条目 → 离线夹具同步（DF/升序/信封，
  未拍摄面显式 `replay_unsupported`）→ 计数级联（README/AI/GUIDE/SKILL/llms）→
  **路由同步**（`tests/fixtures/routing_cases.json` 补 ≥1 条意图用例 +
  when_to_use/DOC_SPEC 覆盖口语说法——`validate_routing` 与 `test_when_to_use`
  会拦漏）→
  测试基线级联（`test_catalog` / `test_guard_baseline` / `test_audit_drift` /
  `test_routing_gate` / `test_mcp_apis`，数字以各测试内基线常量为准，不写进本文件）。
  完整接口设计规范（参数/返回/单位/自说明、正确性·完整性·及时性三核、EC 成本与开放平台文档、
  六层闭环测试与反橡皮图章守卫、五层上下游工程闭环与总验收 checklist）见
  `docs/INTERFACE_SPEC.md`；跨仓内部运维命令与调度/监控/发布细则见 `~/INTERFACE_CLOSURE_SPEC.md`。
- **既有面字段扩展模板（MINOR 增量，2026-12-23 沉淀，全文见 docs/INTERFACE_SPEC.md §7.3）**：
  守卫与缓存键 bump（script 侧）→ `xs:catalog` + func-catalog/discover-index 再生 →
  SDK 投影与文案源（`_introspect`/`gen_api_docs`）→ 目录 yaml（shape/field_units/ranges/notes）→
  units facades → FIELD_CONVENTIONS 字典 → 拍摄参数超集核对 → 样本 `--reshoot` →
  生成物全量重烤（**含 gen_data_calendar**）→ 测试（列集常量/守卫用例/合同不变面）→
  门禁全清单 → 生产验收（列集/自洽不变量/合同不变面/跨面对拍，checklist 见 §7.3）→
  COMPATIBILITY §4 备案。新增列=MINOR；`$码` 族/`_raw`/快照等既有合同面默认不动。

## 防坑清单（都踩过，别再踩）

1. **HIST_PCT 家族丢 key 绑定**：`$PCT_PE_TTM_3Y/5Y/10Y` 在指数/行业键上**不按 key 区分**，
   返回的是求值会话 `$SYMBOL` 的分位。给指数/行业算分位必须从序列自算（`index.trend`）。
2. **股息率没有历史序列**：`$ID_BONUS_RATE_TTM` 只能取当前值，`indices.valuation` 的 series
   只有 `d/pe/pb`。任何「股息率分位」都是造假。
3. **序列方向**：服务端 `indices.trend` 的 `base`/`med` 是**新→旧**（cursor.ds 顺序）。
   取「当前值」用 `points[0]`；`reversed(points)` 拿到的是最旧点（历史 bug 根因）。
4. **夹具与 live 必须同向**：离线回放夹具（`tests/replay_client.py`）曾按升序生成、
   用 `pts[-1]`，与 live 相反，导致 1143 个测试全绿也没抓到分位错位。改夹具后要断言方向。
5. **预热缓存会冷**：`m_valtrend_series:v1:{key}` 依赖 cron。未命中的键必须优雅降级
   （显式标「缓存未命中」），不能当 0 或静默给错值。
6. **EC 优化只走既有范式，评估必须端到端**：统一用「memo 取数缓存 + `fmt_maps` 结果
   缓存（`rows_fingerprint` 指纹键带 `v1`，空集不缓存）」两件套（上游 `36a5de20`/`54a89b19`
   范式）。memo 只覆盖取数——`CONOF` 逐行规范化是独立成本大头（实测放大 ×127~×293），
   所以规范化结果也要按指纹缓存；不许自创方案（2026-11-18 自创 A/B/C/D 选项被用户否决）。
7. **能力对标优先于客户端砍量**：区间/全量查询不得用「估算行数、砍请求量」换 EC
   （2026-11-18 `estimate_interval_rows` 被用户否决为投机取巧）；缺页走服务端锚点窗口
   分页（`query_at_anchor(_adj)` 模式），并配「锚点未前移即抛 `LimitError`」快速失败守卫。
8. **夹具与 live 签名必须同形**：不只是方向同向——新增/改签名门面必须同步
   `tests/replay_client.py`（58 对由 `test_replay_signatures_cover_live_facade_params`
   逐对比对强制）；未拍摄面显式抛 `replay_unsupported`，不允许 `TypeError` 或静默吞参。
9. **`estimate_cost` 档位必须 live 实测校准**：成本模型数字以生产 `metering.ec_cost`
   probe 为准，禁止拍脑袋标 `cache_hit`（2.2.1 实证：daily_basic 标 4~200，实测按扫描行
   计费 1,707~18,317 EC）。新增档位先 probe 再写模型，模型里注明实测日期。
10. **样本拍摄参数必须取声明 shape 的超集形态**：`METHOD_EXAMPLE_VALUES` 配了低频变体
    （futures.bars 曾配 `freq="m"`）重拍出 10 键样本，缺日频独有 6 字段 → G6 字段对账
    棘轮「幻影字段」直接红（声明有/运行时无，债务账本只许减不许增）。多频面样本一律
    拍超集频（2026-12-23 实证）。
11. **worktree 嵌套会断兄弟仓路径**：`extract_from_scripts`/`extract_metric_taxonomy`/
    `gen_data_calendar` 默认 `REPO.parent/兄弟仓`，在 `.agents/worktrees/<name>` 下全断
    ——显式 `--scripts-root`/`--upstream`，或临时 symlink **三层 `../../../`**
    （worktrees→.agents→wmshare→src/end；两层会落到 wmshare 内，静默 not found）。
12. **生成物再生命令清单必须含 `gen_data_calendar`**：漏跑 + 嵌套路径 SKIP →
    `gen_coverage` 把 `update_calendar` 烤成 `source_missing` 占位（coverage.json
    静默假删 1,797 行，2026-12-23 实证）——重烤后必看 coverage.json diff 体量。
13. **上游 ETL 兜 0.0 哨兵必须读侧消解**：写入侧 `_f` 把源缺失兜成 0.0，与真 0 在
    库里不可分（mkt_futures_kline 三列哨兵 26.7%/15.4%/30.4% 实证）。读面新增列必须
    守卫：不可能为 0 的价列 `>0` 才出值；带基准的差值列「基准>0 且对侧非空」；
    真 0（收==昨结算类）保留。范式见 script `sys/futures/query_bars.xs` 守卫函数。
