# 数据更新日历

本页由 `tools/gen_data_calendar.py` 从兄弟仓 `../airflow/data_monitor/stats_config.py` 的 `STATS_CHECKS` 生成（禁止手改）。用途：说明每个数据集**多久没更新算过期**、提前预警阈值与优先级；精确 cron 见 airflow `dag_registry.yaml`。
> 阈值快照：`STATS_CHECKS@1ad3392c9506`（源文件 sha256 前 12 位；上游配置变更即触发 `--check` 漂移，须重生本页）。

共 **192** 个监控数据集。`过期阈值` = 最新业务期龄超过即 FAIL（红）；`预警阈值` = 提前降级 WARN（黄）。

## 分组概览

| 分组 | 数据集数 | P0 | P1 | P2 |
|---|---|---|---|---|
| 两融 | 1 | 0 | 0 | 1 |
| 交易日历 | 3 | 0 | 3 | 0 |
| 估值 | 1 | 0 | 0 | 1 |
| 停复牌史 | 1 | 0 | 0 | 1 |
| 分红 | 1 | 0 | 1 | 0 |
| 利率 | 1 | 0 | 0 | 1 |
| 可转债 | 3 | 0 | 1 | 2 |
| 同行比较 | 3 | 0 | 3 | 0 |
| 员工信息 | 1 | 0 | 0 | 1 |
| 回购 | 1 | 0 | 0 | 1 |
| 基金持仓 | 1 | 0 | 1 | 0 |
| 大宗交易 | 1 | 0 | 0 | 1 |
| 大宗商品 | 1 | 0 | 1 | 0 |
| 宏观 | 90 | 0 | 73 | 17 |
| 并购重组 | 1 | 0 | 0 | 1 |
| 指数 | 2 | 0 | 0 | 2 |
| 期权 | 16 | 0 | 0 | 16 |
| 期货 | 3 | 0 | 1 | 2 |
| 机构持仓 | 4 | 0 | 4 | 0 |
| 机构调研 | 2 | 0 | 2 | 0 |
| 沪港通 | 1 | 0 | 0 | 1 |
| 沽空 | 2 | 0 | 0 | 2 |
| 涨跌停 | 2 | 0 | 2 | 0 |
| 港股披露 | 5 | 0 | 0 | 5 |
| 盈利预测 | 4 | 0 | 4 | 0 |
| 研报 | 3 | 0 | 3 | 0 |
| 简称变更史 | 1 | 0 | 0 | 1 |
| 美股基础面 | 2 | 0 | 2 | 0 |
| 股东 | 2 | 0 | 0 | 2 |
| 股东增减持 | 1 | 0 | 0 | 1 |
| 股本变动 | 2 | 0 | 1 | 1 |
| 行业分类 | 1 | 0 | 0 | 1 |
| 行情 | 1 | 0 | 0 | 1 |
| 语料 | 4 | 0 | 2 | 2 |
| 财报PDF | 2 | 2 | 0 | 0 |
| 财报三+一 | 8 | 8 | 0 | 0 |
| 质押 | 1 | 0 | 0 | 1 |
| 资本运作 | 1 | 0 | 1 | 0 |
| 资金流 | 8 | 0 | 0 | 8 |
| 龙虎榜 | 4 | 0 | 0 | 4 |

## 数据集明细

| 分组 | 数据集 | 市场 | 集合 | 更新频率 | 过期阈值 | 预警阈值 | 优先级 |
|---|---|---|---|---|---|---|---|
| 财报PDF | 公告PDF | cn | `cn_stock_notice` | 日 | 30 天 | — | P0 |
| 财报PDF | 公告PDF | hk | `hk_stock_notice` | 日 | 30 天 | — | P0 |
| 财报三+一 | 利润表 | cn | `cn_stock_fn_income` | 季（A 股） | 120 天 | — | P0 |
| 财报三+一 | 利润表 | hk | `hk_stock_fn_income` | 季（港股） | 120 天 | — | P0 |
| 财报三+一 | 现金流量表 | cn | `cn_stock_fn_cashflow` | 季（A 股） | 120 天 | — | P0 |
| 财报三+一 | 现金流量表 | hk | `hk_stock_fn_cashflow` | 季（港股） | 120 天 | — | P0 |
| 财报三+一 | 财务指标 | cn | `cn_stock_fn_main` | 季（A 股） | 120 天 | — | P0 |
| 财报三+一 | 财务指标 | hk | `hk_stock_fn_main` | 季（港股） | 120 天 | — | P0 |
| 财报三+一 | 资产负债表 | cn | `cn_stock_fn_balance` | 季（A 股） | 120 天 | — | P0 |
| 财报三+一 | 资产负债表 | hk | `hk_stock_fn_balance` | 季（港股） | 120 天 | — | P0 |
| 交易日历 | A股交易日历 | cn | `cn_trade_calendar` | 月 | 400 天 | — | P1 |
| 交易日历 | NYSE交易日历 | us | `us_trade_calendar` | 月 | 400 天 | — | P1 |
| 交易日历 | 港交所交易日历 | hk | `hk_trade_calendar` | 月 | 400 天 | — | P1 |
| 分红 | 分红(第三方源) | cn | `cn_stock_dividend_lxr` | 时间戳 | 90 天 | — | P1 |
| 可转债 | 转债合约快照 | cn | `cn_kzz_cb_list` | 日 | 4 天 | — | P1 |
| 同行比较 | 估值比较 | cn | `cn_stock_thbj_gzbj` | 季（A 股） | 90 天 | — | P1 |
| 同行比较 | 成长性比较 | cn | `cn_stock_thbj_czfx` | 季（A 股） | 90 天 | — | P1 |
| 同行比较 | 杜邦分析 | cn | `cn_stock_thbj_dbfx` | 季（A 股） | 90 天 | — | P1 |
| 基金持仓 | 逐基金持仓 | cn | `cn_fund_portfolio_hold` | 季（A 股） | 120 天 | — | P1 |
| 大宗商品 | 生意社100ppi | cn | `cn_spot_100ppi` | 日 | 10 天 | — | P1 |
| 宏观 | CCTD动力煤现货价 | cn | `cn_macro_cctd_spot` | 日 | 10 天 | — | P1 |
| 宏观 | CEA碳价日行情 | cn | `cn_macro_cea_daily` | 日 | 10 天 | 3 天 | P1 |
| 宏观 | CLD到岸价日度 | cn | `cn_macro_cld_daily` | 日 | 5 天 | 3 天 | P1 |
| 宏观 | EIA开放数据bulk | cn | `cn_macro_eia_bulk` | 日 | 10 天 | 7 天 | P1 |
| 宏观 | JODI石油 | cn | `cn_macro_jodi_oil` | 月 | 400 天 | — | P1 |
| 宏观 | UPU全球邮政统计 | cn | `cn_macro_postal_upu` | annual | 800 天 | — | P1 |
| 宏观 | USGS矿产展望 | cn | `cn_macro_usgs_outlook` | annual | 800 天 | — | P1 |
| 宏观 | USGS矿产年报 | cn | `cn_macro_usgs_mcs` | annual | 800 天 | — | P1 |
| 宏观 | USGS矿产年鉴抽表 | cn | `cn_macro_usgs_ofr_myb` | annual | 800 天 | — | P1 |
| 宏观 | USGS矿产快报 | cn | `cn_macro_usgs_mis` | weekly | 200 天 | — | P1 |
| 宏观 | USGS矿产概览 | cn | `cn_macro_usgs_mcs_overview` | annual | 800 天 | — | P1 |
| 宏观 | USGS铜快报档案 | cn | `cn_macro_usgs_mis_cu` | weekly | 200 天 | — | P1 |
| 宏观 | USGS铝快报档案 | cn | `cn_macro_usgs_mis_al` | weekly | 200 天 | — | P1 |
| 宏观 | 三峡水库水情 | cn | `cn_cjh_sanxia_water` | 日 | 3 天 | 1 天 | P1 |
| 宏观 | 上海电网代购价 | cn | `cn_macro_power_px_sh_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 乘用车产销 | cn | `cn_macro_cpca_pv` | 月 | 60 天 | — | P1 |
| 宏观 | 云南电网代购价 | cn | `cn_macro_power_px_yn_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 交易所仓单日报 | cn | `cn_macro_futures_receipts` | 日 | 10 天 | 4 天 | P1 |
| 宏观 | 光伏新增装机 | cn | `cn_macro_nea_solar` | quarterly | 180 天 | — | P1 |
| 宏观 | 全社会用电量 | cn | `cn_macro_nea_electricity` | 月 | 60 天 | — | P1 |
| 宏观 | 农产品批发价日报 | cn | `cn_macro_pfsc_farm_daily` | 日 | 10 天 | 3 天 | P1 |
| 宏观 | 北京电网代购价 | cn | `cn_macro_power_px_bj_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 厂商排行 | cn | `cn_macro_cpca_man_rank` | 月 | 60 天 | — | P1 |
| 宏观 | 发电装机 | cn | `cn_macro_nea_capacity` | 月 | 60 天 | — | P1 |
| 宏观 | 吉林电网代购价 | cn | `cn_macro_power_px_jl_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 名酒一批价 | cn | `cn_macro_baijiu_batch` | 日 | 5 天 | — | P1 |
| 宏观 | 四川电网代购价 | cn | `cn_macro_power_px_sc_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 天津电网代购价 | cn | `cn_macro_power_px_tj_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 宁夏电网代购价 | cn | `cn_macro_power_px_nx_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 安徽电网代购价 | cn | `cn_macro_power_px_ah_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 山东电网代购价 | cn | `cn_macro_power_px_sd_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 山西电网代购价 | cn | `cn_macro_power_px_sx_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 巴西海关镜像 | cn | `cn_macro_br_comexstat` | 月 | 60 天 | — | P1 |
| 宏观 | 广东中长期综合价 | cn | `cn_macro_power_px_gd_midlong` | 月 | 60 天 | — | P1 |
| 宏观 | 广东月竞综合价 | cn | `cn_macro_power_px_gd_bid` | 月 | 60 天 | — | P1 |
| 宏观 | 广东电网代购价 | cn | `cn_macro_power_px_gd_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 广西电网代购价 | cn | `cn_macro_power_px_gx_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 德国包裹市场年度件量收入 | cn | `cn_macro_postal_de` | annual | 800 天 | — | P1 |
| 宏观 | 快递业务量 | cn | `cn_macro_spb_express` | 月 | 60 天 | — | P1 |
| 宏观 | 房地产市场 | cn | `cn_macro_nbs_real_estate` | 月 | 60 天 | — | P1 |
| 宏观 | 新疆电网代购价 | cn | `cn_macro_power_px_xj_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 新能源汽车产销 | cn | `cn_macro_cpca_nev` | 月 | 60 天 | — | P1 |
| 宏观 | 日本宅配便年度実績 | cn | `cn_macro_postal_jp_annual` | annual | 900 天 | — | P1 |
| 宏观 | 日本宅配便月度取扱個数 | cn | `cn_macro_postal_jp` | 月 | 120 天 | — | P1 |
| 宏观 | 欧盟海关HS | cn | `cn_macro_eu_comext_hs` | 月 | 50 天 | — | P1 |
| 宏观 | 江苏电网代购价 | cn | `cn_macro_power_px_js_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 江西电网代购价 | cn | `cn_macro_power_px_jx_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 河北电网代购价 | cn | `cn_macro_power_px_he_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 河南电网代购价 | cn | `cn_macro_power_px_ha_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 法国包裹市场 | cn | `cn_macro_postal_fr` | annual | 800 天 | — | P1 |
| 宏观 | 浙江电网代购价 | cn | `cn_macro_power_px_zj_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 海关HS | cn | `cn_macro_comtrade_hs` | 月 | 400 天 | — | P1 |
| 宏观 | 海关月报量值 | cn | `cn_macro_gacc_monthly` | 月 | 60 天 | — | P1 |
| 宏观 | 海南电网代购价 | cn | `cn_macro_power_px_hn_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 甘肃电网代购价 | cn | `cn_macro_power_px_gs_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 社零 | cn | `cn_macro_nbs_retail` | 月 | 60 天 | — | P1 |
| 宏观 | 福建电网代购价 | cn | `cn_macro_power_px_fj_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 系别结构 | cn | `cn_macro_cpca_origin` | 月 | 60 天 | — | P1 |
| 宏观 | 级别结构 | cn | `cn_macro_cpca_segment` | 月 | 60 天 | — | P1 |
| 宏观 | 统计局精选全量 | cn | `cn_macro_nbs_std` | 月 | 60 天 | — | P1 |
| 宏观 | 美国USPS季度邮件量 | cn | `cn_macro_postal_us` | quarterly | 200 天 | — | P1 |
| 宏观 | 美国海关镜像 | cn | `cn_macro_us_census` | 月 | 60 天 | — | P1 |
| 宏观 | 航交所运价SCFI | cn | `cn_macro_sse_freight_index` | weekly | 10 天 | — | P1 |
| 宏观 | 英国邮政监测 | cn | `cn_macro_postal_uk` | annual | 700 天 | — | P1 |
| 宏观 | 贵州电网代购价 | cn | `cn_macro_power_px_gz_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 车型大类 | cn | `cn_macro_cpca_body` | 月 | 60 天 | — | P1 |
| 宏观 | 辽宁电网代购价 | cn | `cn_macro_power_px_ln_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 运价指数BDI | cn | `cn_macro_shipping_index` | 日 | 5 天 | — | P1 |
| 宏观 | 重庆电网代购价 | cn | `cn_macro_power_px_cq_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 陕西电网代购价 | cn | `cn_macro_power_px_snx_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 青海电网代购价 | cn | `cn_macro_power_px_qh_agency` | 月 | 60 天 | — | P1 |
| 宏观 | 韩国택배月度件量 | cn | `cn_macro_postal_kr` | 月 | 90 天 | — | P1 |
| 宏观 | 黑龙江电网代购价 | cn | `cn_macro_power_px_hl_agency` | 月 | 60 天 | — | P1 |
| 期货 | 品种库存 | cn | `cn_futures_inventory` | 日 | 10 天 | — | P1 |
| 机构持仓 | 主力持仓六类 | cn | `cn_stock_main_hold` | 季（A 股） | 120 天 | — | P1 |
| 机构持仓 | 机构持仓占比 | cn | `cn_stock_gdyj_jgcczb` | 季（A 股） | 90 天 | — | P1 |
| 机构持仓 | 机构明细 | cn | `cn_stock_gdyj_jgmx` | 季（A 股） | 90 天 | — | P1 |
| 机构持仓 | 机构统计 | cn | `cn_stock_gdyj_jgtj` | 季（A 股） | 90 天 | — | P1 |
| 机构调研 | 调研明细 | cn | `cn_stock_survey` | 日 | 7 天 | — | P1 |
| 机构调研 | 调研统计 | cn | `cn_stock_survey_stat` | 日 | 7 天 | — | P1 |
| 涨跌停 | 市场广度 | cn | `cn_market_breadth_daily` | 日 | 3 天 | — | P1 |
| 涨跌停 | 涨跌停个股池 | cn | `cn_limit_pool_daily` | 日 | 3 天 | — | P1 |
| 盈利预测 | 机构预测 | cn | `cn_stock_ylyc_jgyc` | 季（A 股） | 90 天 | — | P1 |
| 盈利预测 | 港股一致预期 | hk | `hk_stock_profit_forecast` | 时间戳 | 7 天 | — | P1 |
| 盈利预测 | 港股机构预测明细 | hk | `hk_stock_profit_forecast_detail` | 时间戳 | 7 天 | — | P1 |
| 盈利预测 | 评级统计 | cn | `cn_stock_ylyc_pjtj` | 季（A 股） | 90 天 | — | P1 |
| 研报 | 宏观研报 | cn | `cn_macro_research_report` | weekly | 10 天 | 8 天 | P1 |
| 研报 | 策略研报 | cn | `cn_strategy_research_report` | weekly | 10 天 | 8 天 | P1 |
| 研报 | 行业研报 | cn | `cn_industry_research_report` | weekly | 10 天 | 8 天 | P1 |
| 美股基础面 | 美股ETF清单 | us | `us_etf_listed` | weekly | 10 天 | 8 天 | P1 |
| 美股基础面 | 美股退市池 | us | `us_delisted` | weekly | 10 天 | 8 天 | P1 |
| 股本变动 | 股本变动 | cn | `cn_stock_equity_change` | 时间戳 | 90 天 | — | P1 |
| 语料 | 第三方源快讯 | cn | `cn_news_flash_em` | 日 | 1 天 | — | P1 |
| 语料 | 第三方源快讯 | cn | `cn_news_flash_第三方源` | 日 | 1 天 | — | P1 |
| 资本运作 | 资金募集进度 | cn | `cn_stock_zbyz_zjmjjd` | 时间戳 | 90 天 | — | P1 |
| 两融 | 个股融资融券 | cn | `cn_stock_margin` | 日 | 10 天 | — | P2 |
| 估值 | 个股每日估值 | cn | `alt_valuation_daily` | 日 | 4 天 | 1 天 | P2 |
| 停复牌史 | 停复牌史 | cn | `cn_suspend_d` | 日 | 10 天 | — | P2 |
| 利率 | LPR利率 | cn | `cn_lpr_rate` | 月 | 35 天 | — | P2 |
| 可转债 | 十大持有人 | cn | `cn_kzz_cb_holders` | 月 | 200 天 | 170 天 | P2 |
| 可转债 | 转股结果 | cn | `cn_kzz_cb_share` | 日 | 14 天 | — | P2 |
| 员工信息 | 港股员工信息 | hk | `hk_stock_employee` | 季（港股） | 120 天 | — | P2 |
| 回购 | 回购明细 | cn | `cn_gphg_hgmx` | 时间戳 | 10 天 | — | P2 |
| 大宗交易 | 大宗交易 | cn | `cn_block_trade` | 日 | 10 天 | — | P2 |
| 宏观 | 中行汇率 | cn | `currency_exchange_rate` | 日 | 10 天 | — | P2 |
| 宏观 | 产业在线家电月度 | cn | `cn_macro_intel_chinaiol_monthly` | 月 | 60 天 | — | P2 |
| 宏观 | 公募AUM | cn | `cn_macro_amac_fund_nav` | 月 | 70 天 | — | P2 |
| 宏观 | 原保险保费 | cn | `cn_macro_nfra_insurance` | 月 | 60 天 | — | P2 |
| 宏观 | 啤酒产量 | cn | `cn_macro_nbs_beer` | 月 | 120 天 | — | P2 |
| 宏观 | 国债收益率 | cn | `cn_macro_bond_yield` | 日 | 10 天 | — | P2 |
| 宏观 | 奥维家电月度 | cn | `cn_macro_intel_avc_monthly` | 月 | 60 天 | — | P2 |
| 宏观 | 手机份额 | cn | `cn_macro_intel_phone_share` | 月 | 45 天 | — | P2 |
| 宏观 | 新势力周交付 | cn | `cn_macro_intel_nev_weekly` | weekly | 21 天 | — | P2 |
| 宏观 | 新势力月交付 | cn | `cn_macro_intel_nev_monthly` | 月 | 70 天 | — | P2 |
| 宏观 | 汇率(服务层) | cn | `bssaa` | 日 | 10 天 | — | P2 |
| 宏观 | 生鲜乳周价 | cn | `cn_macro_moa_raw_milk` | weekly | 14 天 | — | P2 |
| 宏观 | 白酒产量 | cn | `cn_macro_nbs_baijiu` | 月 | 120 天 | — | P2 |
| 宏观 | 社融存量 | cn | `cn_macro_tsf_stock` | 月 | 60 天 | — | P2 |
| 宏观 | 股基成交额 | cn | `cn_macro_stockfund_turnover` | 月 | 45 天 | — | P2 |
| 宏观 | 财经日历 | cn | `第三方源_finance_calendar` | 日 | 3 天 | 1 天 | P2 |
| 宏观 | 食饮产量 | cn | `cn_macro_nbs_food` | 月 | 60 天 | — | P2 |
| 并购重组 | 并购重组 | cn | `cn_stock_bgcz` | 时间戳 | 10 天 | — | P2 |
| 指数 | 指数成分日快照 | cn | `cn_index_members_daily` | 日 | 4 天 | — | P2 |
| 指数 | 指数行情 | cn | `index_quote` | 日 | 4 天 | — | P2 |
| 期权 | 期权合约主档-上交所 | cn | `cn_option_basic_sse` | 日 | 10 天 | — | P2 |
| 期权 | 期权合约主档-上期所 | cn | `cn_option_basic_shfe` | 日 | 10 天 | — | P2 |
| 期权 | 期权合约主档-上期能源 | cn | `cn_option_basic_ine` | 日 | 10 天 | — | P2 |
| 期权 | 期权合约主档-中金所 | cn | `cn_option_basic_cffex` | 日 | 10 天 | — | P2 |
| 期权 | 期权合约主档-大商所 | cn | `cn_option_basic_dce` | 日 | 10 天 | — | P2 |
| 期权 | 期权合约主档-广期所 | cn | `cn_option_basic_gfex` | 日 | 10 天 | — | P2 |
| 期权 | 期权合约主档-深交所 | cn | `cn_option_basic_szse` | 日 | 10 天 | — | P2 |
| 期权 | 期权合约主档-郑商所 | cn | `cn_option_basic_czce` | 日 | 10 天 | — | P2 |
| 期权 | 期权日行情-上交所 | cn | `cn_option_daily_sse` | 日 | 10 天 | — | P2 |
| 期权 | 期权日行情-上期所 | cn | `cn_option_daily_shfe` | 日 | 10 天 | — | P2 |
| 期权 | 期权日行情-上期能源 | cn | `cn_option_daily_ine` | 日 | 10 天 | — | P2 |
| 期权 | 期权日行情-中金所 | cn | `cn_option_daily_cffex` | 日 | 10 天 | — | P2 |
| 期权 | 期权日行情-大商所 | cn | `cn_option_daily_dce` | 日 | 10 天 | — | P2 |
| 期权 | 期权日行情-广期所 | cn | `cn_option_daily_gfex` | 日 | 10 天 | — | P2 |
| 期权 | 期权日行情-深交所 | cn | `cn_option_daily_szse` | 日 | 10 天 | — | P2 |
| 期权 | 期权日行情-郑商所 | cn | `cn_option_daily_czce` | 日 | 10 天 | — | P2 |
| 期货 | 期货每日持仓排名 | cn | `cn_fut_holding` | 日 | 10 天 | 4 天 | P2 |
| 期货 | 期货每日结算参数 | cn | `cn_fut_settle` | 日 | 10 天 | 4 天 | P2 |
| 沪港通 | 沪港通持股 | cn | `cn_stock_gdyj_hgtcg` | 日 | 10 天 | — | P2 |
| 沽空 | 港股沽空 | hk | `hk_stock_sellshort` | 日 | 10 天 | — | P2 |
| 沽空 | 美股空头头寸 | us | `us_stock_sellshort` | 日 | 21 天 | — | P2 |
| 港股披露 | A股回购预案 | cn | `cn_gphg_hgql` | 日 | 14 天 | — | P2 |
| 港股披露 | 港股回购明细 | hk | `hk_stock_gphg_hgmx` | 日 | 14 天 | — | P2 |
| 港股披露 | 港股机构评级 | hk | `hk_stock_org_rating` | 日 | 14 天 | — | P2 |
| 港股披露 | 港股经营评述 | hk | `hk_stock_business_review` | 日 | 120 天 | — | P2 |
| 港股披露 | 港股高管 | hk | `hk_stock_executive` | 日 | 30 天 | — | P2 |
| 简称变更史 | 简称变更史 | cn | `cn_namechange` | 事件驱动 | 30 天 | — | P2 |
| 股东 | 十大流通股东 | cn | `cn_stock_free_holders` | 季（A 股） | 90 天 | — | P2 |
| 股东 | 股东人数 | cn | `cn_stock_holder_num` | 季（A 股） | 90 天 | — | P2 |
| 股东增减持 | 股东增减持 | cn | `cn_holder_trade` | 日 | 10 天 | — | P2 |
| 股本变动 | 港股股本变动 | hk | `hk_stock_equity_change` | 季（港股） | 120 天 | — | P2 |
| 行业分类 | 申万行业分类 | cn | `industry` | 月 | 40 天 | — | P2 |
| 行情 | 分钟线 | cn | `cn_kline_min` | 日 | 4 天 | — | P2 |
| 语料 | 互动易问答 | cn | `cn_irm_qa` | 日 | 2 天 | — | P2 |
| 语料 | 新闻联播 | cn | `cn_cctv_news` | 日 | 2 天 | — | P2 |
| 质押 | 质押概况 | cn | `cn_gqzy_sctj` | 事件驱动 | 10 天 | — | P2 |
| 资金流 | 第三方源板块资金流 | cn | `cn_sector_moneyflow_dc` | 日 | 10 天 | — | P2 |
| 资金流 | 第三方源资金流 | cn | `cn_stock_moneyflow_dc` | 日 | 10 天 | — | P2 |
| 资金流 | 个股资金流 | cn | `cn_stock_moneyflow` | 日 | 10 天 | — | P2 |
| 资金流 | 第三方源资金流 | cn | `cn_stock_moneyflow_ths` | 日 | 10 天 | — | P2 |
| 资金流 | 大盘资金流 | cn | `cn_market_moneyflow_dc` | 日 | 10 天 | — | P2 |
| 资金流 | 概念板块资金流 | cn | `cn_sector_moneyflow_ths` | 日 | 10 天 | — | P2 |
| 资金流 | 沪深港通资金流 | cn | `moneyflow_hsgt` | 日 | 10 天 | — | P2 |
| 资金流 | 行业板块资金流 | cn | `cn_industry_moneyflow_ths` | 日 | 10 天 | — | P2 |
| 龙虎榜 | 席位明细 | cn | `cn_top_inst` | 日 | 2 天 | — | P2 |
| 龙虎榜 | 涨跌停榜单 | cn | `cn_limit_list_d` | 日 | 2 天 | — | P2 |
| 龙虎榜 | 港股通持股 | hk | `hk_hold` | quarterly | 110 天 | — | P2 |
| 龙虎榜 | 龙虎榜 | cn | `cn_top_list` | 日 | 10 天 | — | P2 |

## 口径说明

1. **过期阈值**按数据类型的自然更新节奏设（日更类 3~7 天、季报类 100~120 天），不是统一 SLA；以本表为准。
2. **预警阈值**用于「漏一期」在 T+1 被看见（早于过期阈值先黄），None = 未启用提前预警。
3. 两融/日历等 2.0 新增面在 airflow 独立 DAG + `verify.freshness_hours` 中另有约束（48h 默认），见对应 DAG 定义。
