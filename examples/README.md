# examples：可运行示例（渐进式课程）

**编号即学习路径**：每个脚本独立可跑；输出里的数值都带单位注释——读输出就能学会
「率/分位=小数（0.0396 = 3.96%）、金额=元、量=股」的基础口径。
65 个示例的测试策略：4 个纯离线在 CI 里子进程真实执行（02/03/09/12）；其余在 CI
注入离线回放夹具端到端跑 `main(cli)`（签名/输出不回退）；20 号在免注册回落关闭时
走确定性的降级路径。运行时统一 `main(cli=None)`，无凭证自动免注册免费试用。
可放心照抄。

## 运行

```bash
pip install wmshare                    # 仓库开发：pip install -e .
python examples/01_quickstart.py       # 无凭证自动免注册免费试用（真实数据、需网络）
export WMSHARE_CLIENT_ID=... WMSHARE_CLIENT_SECRET=...   # 长期额度：配置自己的凭证
```

- **零凭证可跑**（不联网）：`02_catalog_tour`、`03_error_handling`、`09_ai_skill_setup`
- **零凭证可跑**（联网，自动免注册试用）：其余全部——真实数据、免费试用、免注册
- **依赖**：pandas 自 2.0 起是核心依赖，无需额外 extra（`08_pandas_analysis` 直接用）

## 课程表

| # | 脚本 | 阶段 | 前提 | 学到什么 | 对应文档 |
|---|---|---|---|---|---|
| 01 | `01_quickstart.py` | 入门 | 免注册/凭证 | 行情/财务/披露/参考四类取数一次过；多标的走批量接口（省请求次数，不省 EC） | GUIDE·单票菜谱、批量取数 |
| 02 | `02_catalog_tour.py` | 入门 | **离线** | 目录先行：`cat.search`、函数合同、指标组（防臆造） | GUIDE·核心概念 |
| 03 | `03_error_handling.py` | 入门 | **离线** | WmshareError 家族、按类型分支、code/status 程序化处理 | GUIDE·故障排查 |
| 04 | `04_screener.py` | 进阶 | 免注册/凭证 | 全市场条件选股（一条表达式，count=真命中数）；涨停/均线/放量单票筛选；全景/分桶/涨跌榜；`IN()` 成员判断与格雷厄姆/市赚率/神奇公式 where 模板；三市场同构选股（`Client(market=...)`）；`*_pct` 统一小数（展示时格式化百分比） | GUIDE·单票菜谱 |
| 05 | `05_dividend_screener.py` | 进阶 | 免注册/凭证 | 分红质量筛选；call_batch 票级批量；底层函数属性直达 | GUIDE·单票菜谱 |
| 06 | `06_indicator_tour.py` | 进阶 | 免注册/凭证 | 指标码体系：`cat.search`→分位/TTM→`hist_stats`，小数读法 | GUIDE·核心概念 |
| 07 | `07_stocks_industry_batch.py` | 生产 | 免注册/凭证 | 全市场列表→行业成分→batch_all/batch_iter/call_batch 三入口分工 | GUIDE·批量取数 |
| 08 | `08_pandas_analysis.py` | 生产 | 免注册/凭证 | 门面默认 DataFrame（date 升序）：MA20/动量/资金流/分红表 | GUIDE·pandas |
| 09 | `09_ai_skill_setup.py` | AI | **离线** | skill 自检与装入 agent；AI 正确行为的验证标准 | AI.md（全文） |
| 10 | `10_notice_monitor.py` | 进阶 | 免注册/凭证 | 公告轮询器：poll_now 手动一轮、ack/at-least-once、seek_oldest 重置 | GUIDE·公告变更订阅 |
| 11 | `11_statements_tour.py` | 进阶 | 免注册/凭证 | 三大报表科目行结构、合并 vs 母公司（diffp 小数）、审计意见 | GUIDE·单票菜谱 |
| 12 | `12_mcp_server.py` | AI | **离线自检** | `wmshare-mcp` 安装自检、凭证写入、最小 MCP 配置、29 个工具入口与 friendly API 兜底 | README·MCP server、AI·MCP 路径 |
| 13 | `13_futures_macro.py` | 进阶 | 免注册/凭证 | 期货主力指标码（fut_symbol 换合约/外盘）、宏观时序与中债收益率（原生口径） | GUIDE·§6.1、API·期货/宏观章 |
| 14 | `14_cbond_double_low.py` | 生产 | 免注册/凭证 | 前半手工算双低（board 原始字段，看清在市口径）；后半 `cbond.daily()` 一条链路出事实包 + `article()` 成稿 + `figures()` 出图；缺条目即抛错不补猜测值 | GUIDE·单票菜谱·可转债、docs/notebooks/cb_double_low.ipynb |
| 15 | `15_backtest_ma.py` | 进阶 | 免注册/凭证 | 单股均线买卖点回测：逐笔成交明细（买/卖、费用、盈亏、持有天数）+ 净值/回撤汇总；固定口径次日开盘、T+1、整手 | GUIDE·单票菜谱·单股回测 |
| 16 | `16_metric_adapter.py` | 进阶 | 免注册/凭证 | 指标适配层：scope/topic 找码、combinable_groups 看组合边界、table 长表、many 小列表多标的 | docs/METRIC_ADAPTER.md |
| 17 | `17_prr_dividend_screen.py` | 生产 | 免注册/凭证 | 三维红利排雷：硬卡点全压一条 where（count=真命中数）→ 本地剔金融、现金流覆盖、PRR 分位与 CHI 排名 | GUIDE·单票菜谱 |
| 18 | `18_calendar_margin.py` | 2.0 新面 | 免注册/凭证 | 交易日历（回测窗口前置）+ 市场级两融汇总（杠杆水位）+ 标的名单资格判定 | API·market.calendar / market.margin |
| 19 | `19_income_rating.py` | 2.5 收息场景 | 免注册/凭证（收息面依赖 cron 物化） | 收息流闭环：全市场排行（四维评分）→ 批量诊断 → 分红日历 → N 年拿息拆解；COLD_CACHE 与批量纪律 | API·disc.income / dividend.rating·diagnose·calendar·decomp |
| 20 | `20_free_trial.py` | 免注册试用 | 无需凭证（回落关闭时打印注册指引） | `from_env()` 免注册取真实数据；`auth_mode` 判别访问方式；免注册访问的边界与升级路径 | README「零凭证先试」、LIMITS·限流与配额 |
| 21 | `21_cli_export.py` | 成品出口 | 免注册/凭证（xlsx 需 `wmshare[excel]`） | `wmshare.export` 三件套：`to_markdown`（as_of+单位口径表头）、`write` 按扩展名分派、`write_bundle` + manifest.json；命令行同能力见 README「不写 Python」节 | README·命令行出成品 |
| 22 | `22_futures_bars.py` | 2.9 期货新面 | 免注册/凭证 | `futures.bars` 与 kline.bars 同形（date=周期起点/升序/DF）、日频只含交易日、周/月线=上游周期 bar、begin/end 与 n 二选一、按行计费先估后取 | GUIDE·§6.1、API·期货章 |
| 23 | `23_fx_reserves.py` | 3.0 外汇与储备新面 | 免注册/凭证 | `fx.rate/history/list` 的「每 1 单位外币」口径（上游每 100 外币已 /100）、中间价 vs 中行牌价、`macro.reserves*` 值=美元数值且黄金为市值口径、SDR 无生产者如实标注 | GUIDE·§6.2、API·宏观章 |
| 24 | `24_us_macro.py` | 3.1 美宏观新面 | 免注册/凭证 | 主题树零取数成本、中文检索、`series_meta().units` 是唯一口径来源（GDP 十亿美元 / UNRATE 百分数 / PAYEMS 千人）、点序列 date 升序且空值不补 0、需授权序列 has_data=False | GUIDE·§6.2、API·宏观章 |
| 25 | `25_limit_price.py` | 3.1 涨跌停价新面 | 免注册/凭证 | 规则价=前收盘×(1±带宽) 四舍五入到分；带宽只看代码号段（30x/68x=20%、北交所=30%、其余=10%）；收盘价==规则价即当日封板；rule=unbounded/delisting 时价格为空不猜 | GUIDE·§6.1、API·证券与行业基础章 |
| 26 | `26_board_moneyflow.py` | 3.1 板块资金流新面 | 免注册/凭证 | 三源（ths 概念/行业、dc 概念+行业）各成体系不跨源映射；额=元（THS 原值亿元已换算）、率=小数、板块指数=点位；单日榜按主力净额降序；ths 有买卖总额、dc 有四档单量，缺失为空 | GUIDE·§6.1、API·板块资金流章 |
| 27 | `27_block_trade.py` | 3.1 大宗交易新面 | 免注册/凭证 | 行内只有证券代码（名称需 join stocks/info）；额=元、量=股（上游万元/万股已换算）；单日榜成交额降序、单票历史 date 升序；同票同日多笔各一行；成交额≈价×量可自检 | GUIDE·§6.1、API·大宗交易章 |
| 28 | `28_stock_lifecycle.py` | 3.3 ST/停复牌史新面 | 免注册/凭证 | 停复牌按交易日（S/R）、简称变更按生效日；ST 判定=简称含 ST（覆盖 *ST/SST）；lifecycle 合并派生 rename/st_enter/st_exit/suspend/resume，日期升序；不含上市/退市事件 | GUIDE·§6.1、API·证券与行业基础章 |
| 29 | `29_concept_tags.py` | 3.3 概念标签新面 | 免注册/凭证 | 概念标签=索引物化数组（$CONCEPT_TAGS，去 s: 前缀）；含指数/风格标签不做分流；concept_members 名称包含匹配、代码升序；当前截面无 PIT 历史，不能回测历史成份 | GUIDE·§6.1、API·板块章 |
| 30 | `30_limit_price_history.py` | 3.4 历史涨跌停价新面 | 免注册/凭证 | 逐日规则价：basis=除权参考前收（hfq/nr 因子还原，除权日不能用原始前收）；主板 ST 5%（2026-05-06 前）/10%（之后）、创业板 2020-08-24 前 10% 后 20%；rule=ipo/unbounded/no_price 时价格为空；n 与 begin/end 二选一 | GUIDE·§6.1、API·证券与行业基础章 |
| 31 | `31_board_concept_list.py` | 3.5 概念板块目录新面 | 免注册/凭证 | 目录=日更物化档（读当日 memo，不做索引扫描）；行形 name/count/members、成员数降序；与 concept_members/concepts_of 同源（上游概念口径，含指数/风格标签不分流）；当前截面无 PIT 历史 | GUIDE·§6.1、API·板块章 |
| 32 | `32_futures_receipts.py` | 3.6 仓单快照新面 | 免注册/凭证 | 仓单=交易所注册仓单量（吨/张逐行，看 unit），不是成交量/持仓量；覆盖 SHFE/CZCE/GFEX，DCE 反爬未采；按月口径（上游按月 REPLACE 只留当月最后一天），非逐日历史 | GUIDE·§6.1、API·期货章 |
| 33 | `33_futures_holding.py` | 3.6 持仓排名/结算参数新面 | 免注册/凭证 | 持仓排名按合约查会员（成交量降序），不给合约按上游顺序截 limit（跨合约排序成本过高）；结算参数 fee_rate=‰ 原值、保证金率多为小数（个别 50）、settle 单位随合约，SDK 不做换算 | GUIDE·§6.1、API·期货章 |
| 34 | `34_financial_notes_policy.py` | 4.4 财报附注/会计政策新面 | 免注册/凭证 | 附注按「科目×报告期」点查（code 认目录码也认中文名，found=false=未入库勿外推）；notes_index 先探覆盖再查明细；政策卡当期含 quote 原文、hist 不含（车道按期解析，跨期 diff 防假变更）；仅 A 股 | API·财务基本面章 |
| 35 | `35_holder_trade.py` | 4.7 股东增减持新面 | 免注册/凭证 | 上游不返回交易发生日（行只有公告日）；direction=增持/减持；量=股、率=小数（上游 % 已 ×0.01）、价=元；holder_type 中文对照（G/C/P）以源披露为准；单日榜变动股数降序、单票历史 date 升序；高管口径另见 equity.query_exec_change | GUIDE·§6.1、API·股东增减持章 |
| 36 | `36_option.py` | 4.8 期权新面（仅金融期权三所） | 免注册/凭证 | 价=元、量=张（1 手=1 张）；标的必须带 .SH/.SZ 后缀（CFFEX 指数期权标的是 .SH 结尾、合约码 .CFX，读面自动命中归属所）；主档=曾存在全集含已摘牌；bars 门面统一 date 升序；chain 行权价升序 C/P 分组；IV/希腊字母派生层不做 | GUIDE·行情、API·期权章 |
| 37 | `37_backfill_vs_daily.py` | 4.9 回补 vs 日更取数纪律 | 免注册/凭证 | 日更=kline.last / snapshot_batch（批量 ≈60~90 EC/票）；缺口=bars(begin,end)（计费≈区间实际根数）；query_at_anchor 是 bars 区间分页的切片原语（anchor_date 缺省=今天）勿作日更——千根页冷 2.3万~7.2万 EC（2026-11 实测）；回补脚本建议调低 ec_warn_threshold | GUIDE·§5.5、LIMITS·§1/§4 |
| 38 | `38_minute_bars.py` | 4.9 历史分钟分时（seal 档；4.11 三市场） | 免注册/凭证 | 分时语义=分钟收盘+量额（2026-12-08 起 seal 档带采样 OHLC）；volume/amount 当日累计、分钟增量=相邻行差分（客户端一行 diff 零 EC）；收盘档桶数 CN 241 / HK ≈331 / US ≈391；滚动保留近期交易日、day 缺省=最新已 seal 交易日；当日实时另见 kline.min1；ETF（510300）/港股（00700）/美股（AAPL）同入口，从上线日起累积 | GUIDE·行情、API·行情K线 |
| 39 | `39_us_disclosure.py` | 2026-12 美股披露新面（SEC 申报 + 原文归档 + 13F） | 免注册/凭证 | SEC 申报来自 EDGAR 日窗发现链，覆盖自 2016-12-20 起（重申报人受 submissions.recent[] 窗口截断，较早年份可能缺行；**非历史全量**）、发现面 18 类（内部人 3/4/5 与代理类不在面内）；行含 url 指向 EDGAR 原文，filing_doc 按 accession 查单条归档状态（doc_file_key/oss_url/pdf_state/md_gate/has_text）；13F **名单制 8 人** + 13(f) 证券多头口径（空头/现金/港A股不在账内）；value 单位随申报（usd / thousands_usd），跨人比金额前先看 value_unit | GUIDE·§6 港美专项、API·港美股披露章 |
| 40 | `40_hk_profit_forecast.py` | 2026-12 港股盈利预测双口径（一致预期 + 分券商明细） | 免注册/凭证 | `query_profit_forecast` 是**一致预期汇总**（按财年一行，无机构名称）；机构名称/评级/目标价走 `query_profit_forecast_detail`（按更新日期降序）；数值为披露原文口径：纯利=百万披露币、每股=分/仙、目标价=港元，币种随披露主体（`currency`=CNY/HKD/USD）——先读 `currency` 再换数量级 | GUIDE·§6 港美专项、API·港美股披露章 |
| 41 | `41_board_highlow.py` | 2026-12 盘口异动轮询（60 日新高/新低截面） | 免注册/凭证 | 口径=收盘价在 60 日高低区间的位置（≥0.99 新高/≤0.01 新低，与广度 hi60/lo60 家数同口径），**EOD 截面**不是盘中最高价突破、盘中轮询返回上一交易日收盘选样（17:30 后盖回）；52 周（hi52w/lo52w）本期不提供显式 UsageError；额=元、率/position=小数，≈1.9k EC/页 | GUIDE·§2.6/§2.7 全市场速查、API·行情与选股章、LIMITS·§1 |
| 42 | `42_statements_ops.py` | 2026-12 经营域二维表（年报经营数据第五张表） | 免注册/凭证 | 先 `ops_domains()` 枚举白名单入册面再 `ops(symbol, domain)` 点查（domain 只认白名单，fin.*/未知域上游拒绝）；columns 列目录含声明族键 unit（储量=吨、采购金额=元）；rows **null=未披露或未过单位门（诚实空），勿当 0**；无行返回 `{error: NO_ROWS}` 空态合同；≈7.2k~8.4k EC/卡 | API·财务章（statements.ops/ops_domains）、BACKLOG（域覆盖现状）、LIMITS |
| 43 | `43_text_corpus.py` | 2026-12 财经语料三面（联播/互动易/7x24 快讯元数据流） | 免注册/凭证 | 三面**只透元数据行**（联播 content、问答正文、快讯 summary/rich_text 均仅 raw 留存）；联播 2016-02 起有档、无档日诚实空数组；快讯=最新流语义（≈15 分钟滚动窗，limit 不加回看深度；源 B 行仅时间骨架；source=`sl`/`em`/空=双源合并）；联播 memo 命中 ≈65、冷首查 ≈0.8~1.6k EC、互动易/快讯 memo 热 ≈30 EC（互动易冷首查可达 ≈2~3 万 EC） | API·财经语料章（text.*）、DATA_CALENDAR（更新时点）、LIMITS |
| 44 | `44_exec_staff_holders.py` | 2026-12 专业版高管员工/股东多期数据面 | 免注册/凭证 | 高管逐笔增减持=exchangehold 交易截止日口径（含关联人/交易方式，与 holdertrade 公告日口径不同）；员工构成只取 Q4 年报、金额=元/人效=元/人（指标标签「亿/万」是展示值）；十大流通股东多期 hold_ratio/qoq=小数，成本随 limit_periods 线性（8 期约 3 万 EC），最新一期用 query_holder10 更省 | API·参考数据章（equity 三面）、BACKLOG（员工/高管口径边界） |
| 45 | `45_indicator_history.py` | 2026-12 指标多期序列（基本面深度指标通用底座） | 免注册/凭证 | 报告期轴（年报/季报累计）对任意目录内指标码取多期长表（period 升序、逐码 units 口径列）；`_LAST`/分位/窗口平均/一致预期/DCF/行业聚合码 fail-fast 拒绝（滑期恒定=静默错数据）；nil 不出行（缺行=该期无值）；成本 ≈8–13 EC/值、结果按披露进度缓存 | API·指标层章（indicator.history）、INDICATORS（选码） |
| 46 | `46_company_investment.py` | 2026-12 公司投资四页 / 重大合同两页 | 免注册/凭证 | 金额一律=元（页面亿元是前端换算）、率=小数；委托理财行分 kind=quota 额度公告与 item 逐笔两类；重大合同当年未披露完 total_amount=None（上年值滚动在 prev_amount）、结构化金额常空（金额嵌 contents 文本）；六面 A 股口径、空态诚实空表 | API·参考数据章（equity 六面）、BACKLOG |
| 47 | `47_coverage.py` | 2026-12 单票数据覆盖体检（先体检后点查） | 免注册/凭证 | 披露依赖型数据发现前置：coverage(symbol) 一次回 26 域×期次（`has_data=false`=该股无此披露，诚实空态**勿当故障/勿当 0**）；茅台 ops.reserves 空卡=无矿区储量披露非接口异常（2026-12-09 事故教学锚）；≈1-3k EC/票冷、memo 热 1-20 EC——先体检再点查总成本更低（单卡 ≈7.2k~8.4k EC）；反查 domain→股票清单暂无（BACKLOG 登记需上游物化） | API·财务章（statements.coverage）、LIMITS·§1、BACKLOG（反查未排期） |
| 48 | `48_company_research_flow.py` | 2026-12 公司基本面研究动线（估值→质量→成长→同业→资金面） | 免注册/凭证 | 分位码（`$PCT_*`/`$CUR_IND_*_PCT_LAST`）锚定当前时点只能取当下值，历史序列走 `indicator.history` 的报告期轴（period 升序、nil 不出行）；`indicator.history` 拒绝滑期恒定码（`_LAST`/窗口均值/`period=snapshot` 快照码）——`$ROI_NERAST_*` 这类上游钉在最新交易日的码会逐期返回同一常数；单季只有四个 `_SQ` 流量码有现成实现，比率码不可差分；龙虎榜榜单面=席位买卖汇总额、席位面（`seats_by_date`/`seats_by_symbol`）=逐营业部明细，两者不可互推且席位行是「一席位一侧」（单席位净额需按 exalter 自聚合） | GUIDE·单票菜谱 + 「两个会误导的口径：PEG 与 DCF」、INDICATORS（选码纪律）、API·龙虎榜章 |
| 49 | `49_financing_events.py` | 融资事件盘点（首发/增发/配股/优先股 + 债券发行 + 重大事件分布） | 免注册/凭证 | 金额=元、率=小数（dividend_rate/coupon_ir 0.01=1%）；`events.date` 为事件起始日（优先股行与部分历史记录为空串）；清洗采样档覆盖有限——行数 ≠ 完整融资史，勿断言「只融过 N 次」；可转债二级市场走 `cli.cbond`（本面只给发行事件清单）；`notice.major_events` 与 `by_category` 14 类目不是同一分类体系（勿混），时间锚=NOTICE_DATE，部分老票清洗档时点覆盖有限 | API·财务基本面章（financing）+ 公告章（major_events）|
| 50 | `50_limitlist.py` | 涨跌停/炸板榜（连板梯队 + 封板强度） | 免注册/凭证 | 榜别 U=涨停/D=跌停/Z=炸板随行（一次调用即全榜，不做参数拆分）；率=小数（pct_chg 0.1002=+10.02%）、额=元、时间=HHMMSS 原样；榜别字段系统性缺失（first_time 仅 U/Z、last_time 仅 D/U、limit_amount 仅 D、fd_amount/limit_times 仅 D/U、up_stat 仅 U/Z、industry 个别行缺）——缺失键=不适用不是 0；覆盖期 2020-06-01 起；by_symbol 上限 200，更长历史用 by_date 按交易日取；与 board.limit_pool（2025-04 起、status 枚举参数）互为补充 | API·A 股行情与选股章、GUIDE·按需取数 |
| 51 | `51_moneyflow_board.py` | 全市场资金流快照 | 免注册/凭证 | `moneyflow.board` 服务端索引一次取数（免逐票批量，勿与全市场扫描混用）；额=元、net_mv_ratio=小数；榜单天然按主力净流入降序；绝对额榜与占市值比榜是两个问题——大盘股霸榜时用 ratio 看相对强度 | GUIDE·§2.7 速查、§5 一站式快照、API·moneyflow 章 |
| 52 | `52_industry_intel.py` | 行业情报名单/时序新面 | 免注册/凭证 | `intel_list` 当期全名单一次取全榜（长表每行=主体×指标、unit 逐行自描述、跨族禁加总）；名单面兼作 intel_series 的主体枚举目录；`intel_series` 的 n 是期档数不是行数、返回行数=该主体有值的期数、主体名须精确匹配、period 升序；同比列源已是小数勿再 ÷100；空表=当期无档是合法返回 | GUIDE·§6.2、API·宏观数据章 |

| 53 | `53_discover_then_fetch.py` | 2026-12 发现动线（目录→合同→守卫→新鲜度→成本→取数） | 免注册/凭证 | 先 `cat.search` 找接口，再用 `cat.function`/`inventory_params` 看合同、`guard_manifest` 查守卫、`symbols_search`+`symbols_freshness` 定 universe，`cost_estimate` 先算 EC，最后才用 `cli.call` 取小样本；全程无接口名可凭记忆造句 | GUIDE·核心概念（目录先行、按需取数）、AI.md（防臆造纪律） |
| 54 | `54_etf_views.py` | 2026-12 ETF 九视图（资产配置/一页看全/分红/净值/持仓/溢价/概况/排行/份额） | 免注册/凭证 | `etf.asset/card/div/nav/portfolio/premium/profile/rank/share` 九个组合面一次学；占净值比=小数、金额=元、份额=份；单票视图别逐票批量刷 | API·ETF 章、GUIDE·核心概念 |
| 55 | `55_estimates.py` | 2026-12 盈利预测四面（一致预期/分券商明细/评级统计/研报列表） | 免注册/凭证 | `query_forecast` 一致预期 ≠ `query_forecast_detail` 分券商明细（机构/评级/目标价在这里）；评级统计看多空家数，reports 是研报元数据（title/rating/report_url）；EPS=元/股、PE=倍 | API·公告与研报章、GUIDE·核心概念 |
| 56 | `56_segments.py` | 2026-12 经营分部（snapshot/coverage/periods/collection/history） | 免注册/凭证 | 先 `segments.coverage` 看有没有披露（has_*=false=没披露，勿当 0），再 `snapshot` 看 business/region/products/income，`history` 多期轴看每期披露什么；ratio=小数、金额=元；空表=该维度未披露 | API·财务数据章、GUIDE·核心概念 |
| 57 | `57_valuation_daily.py` | 2026-12 每日估值序列（daily_basic 单票/多票/分位） | 免注册/凭证 | `valuation.daily_basic` 返回长表 `{date, field, symbol, value}`（value=倍，按字段 read units）；`daily_basic_multi` 一次 eval 多票（行合同相同）；`hist_stats` 一步给当前值/分位/中位数（分位=小数 0.68→68%）；仅 CN；未知字段诚实报告 | API·A股数据章、GUIDE·核心概念 |
| 58 | `58_sw_industry.py` | 2026-12 申万行业五面（估值/营收占比/盈利质量/人均效率/股息） | 免注册/凭证 | `sw.valuation` 给行业内 PE/PB 分位（分位=小数）；`sw.share/returns/efficiency/dividend` 是同行公司对照横断面；ROE/占比/分位=小数；行业口径默认申万二级 | API·指数与行业章、GUIDE·全市场与行业 |
| 59 | `59_gold_spot.py` | 2026-12 黄金与现货（金交所 gold.* + commodity.spot.*） | 免注册/凭证 | `gold.symbols/bars/query_bars` 是上金所现货日线（月/区间用 query_bars）；`commodity.spot.varieties/latest/daily/series` 是现货快照/序列、要 `cli.call`（日期参数传 day）；价=元、量按行读 unit；spot 返回 list 非 DataFrame | API·A股数据章、GUIDE·核心概念 |
| 60 | `60_forecast_timeline.py` | 2026-12 业绩披露事件线（预告/快报 + 预约披露历史/下次预约） | 免注册/凭证 | `forecast.yjyg/yjkb` 是历史序列，`yjyg_latest/yjkb_latest` 是最新一条（dict）；`disclosure_history` 配 `next_disclosure` 看预约排期；next_disclosure 无记录返回 None（诚实空态）；np_amp_*=同比小数 | API·公告与研报章、GUIDE·核心概念 |
| 61 | `61_filings_workout.py` | 2026-12 定期报告清单 + 契约套利（filings.list/latest、workout.board/query） | 免注册/凭证 | filings 按 report_date 报告期（title/pdf_url/report_date DataFrame）；`workout.board` 信封 `{ok, as_of, data:{deals, quotes}}`，quotes 是 code→价（元）；`workout.query` 单票条款（offerPrice=元、exchangeRatio=小数）；dealType=contract/tender/merger 以行内值为准 | API·公告与研报章、GUIDE·核心概念 |
| 62 | `62_pdf_doc_flow.py` | 2026-12 公告 PDF 全文（search → read_text/read_markdown → status → find_by_url） | 免注册/凭证 | 先用 `pdf_doc.search(title=…)` 定位再拿 file_key/source_url；search 只回元数据不含正文；read_text 前 4000 字预览（text_truncated）、read_markdown 给经营评述 mda、status 看转换进度；has_markdown 与 status=fetched 才是就绪 | API·公告与研报章、GUIDE·核心概念 |
| 63 | `63_holder_survey_fund.py` | 2026-12 机构持仓/调研纪要/公募基金持仓（三族底层函数） | 免注册/凭证 | 这三族没有 cli.<ns>.<method> 门面，统一 `cli.call("<domain>.<fn>", **params)` 返回 list[dict] 需自己组织；holdings 先 `org_types` 枚举再主表；survey 的 stats 是统计口径、detail 才是正文；基金用 6 位基金代码 | API·公告与研报章、GUIDE·核心概念 |
| 64 | `64_bank_quality.py` | 2026-12 银行资产质量（年报五级分类 + 拨备 10 指标） | 免注册/凭证 | `bank.*` 每行带 `status`——`unavailable` 是源侧不可得**不是 0**，排名前先过滤；率=小数、额=元（同一家跨期已统一）；`disclosed_value` 只对不良率/拨备覆盖率/拨贷比有值；覆盖 41 家 × 2021-2025 年报期 | API·财务数据章、GUIDE·核心概念 |
| 65 | `65_pe_reversion.py` | 生产 | 免注册/凭证 | 沪深300 PE 均值回归：`index.trend` 预计算 PE/PB/股息率与 3/5/10 年分位；PE ≤10.4/10.1/9.8 分三档买 30%/30%/40%、≥14.2/14.7/15.2 逐档卖，周线信号、次周开盘成交，整手/佣金/滑点计入；固定 10 年 510300 回测（历史不代表未来） | GUIDE·核心概念、API·指数与行业章 |

## 约定（新增示例请遵守）

- 文件名 `NN_主题.py`（两位编号，接在现有最大编号后）；
- docstring 固定四行元信息：**前提 / 运行 / 学到 / 文档**；
- 骨架 `def main(cli=None)` + `__main__` 捕获 `WmshareError` 打印原文（消息自带修复步骤）；
- 客户端统一 `main(cli=None)` 内 `wmshare.Client.from_env()`（无凭证自动免注册免费试用）；
  离线测试注入回放夹具或打桩客户端（见 `tests/test_examples.py`）；
- 打印值带单位注释；新增后同步本表，并在 `tests/test_examples.py` 加对应测试（CI 会拦截漏网的示例）；
- **示例按需取数**：默认小样本（`n=` 取小、`limit=0` 只取命中数），需要全市场时明确注释量级
  与 `cost_estimate` 前置——示例是用户照抄的第一份代码，不能教人一次烧掉一整天额度。
