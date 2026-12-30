#!/usr/bin/env python3
"""共享内省：友好层方法 → 参数/说明/示例/返回 schema（gen_api_docs 与 gen_openapi 共用）。

友好层注解为字符串形式（`from __future__ import annotations`），此处做轻量解析，
支持的注解集合即 api/ 包中实际使用的：str/int/float/bool/list[str]/dict 及 `X | None`。
"""
from __future__ import annotations

import inspect
import re
from dataclasses import dataclass

_PY2JSON = {"str": "string", "int": "integer", "float": "number", "bool": "boolean",
            "list": "array", "dict": "object", "list[str]": "array",
            "dict[str, Any]": "object", "Any": "object"}

# 内部目录命名空间的唯一事实源在包内（``wmshare.catalog``）——运行时收口
# （client 属性直达 / 目录检索）与文档生成物都要用同一份集合，不能各存一份。
from wmshare.catalog import (  # noqa: E402
    INTERNAL_CATALOG_NS,  # noqa: F401
)
from wmshare.catalog import (  # noqa: E402
    is_internal_name as is_internal_catalog_name,  # noqa: F401
)

# 示例值（按参数名；文档示例口径，非编造合同）
EXAMPLE_VALUES = {
    # indicator.history（4.21.0）拒绝 _LAST 截面码——样例码用报告期口径码
    "adj": '"qfq"', "code": '"$PE_TTM"',
    "codes": '["$PE_TTM", "$ROE_TTM"]',
    "category": '"回购"',
    # begin/end 全局取**宽窗**（近两年）而非窄窗（2026-12-24）：固定 2026Q1
    # 3 个月窗会把事件稀疏面（并购重组/违规处罚/股东户数等 15 面）筛成空集，
    # 样本失去 shape 锻炼价值（G6 幻影字段假红）；宽窗在稀薄面上自然取到行、
    # 密集面上由 limit 截断，两者都能测到 shape。窗口语义要紧的面自行覆盖。
    "begin": '"2025-01-01"', "end": '"2026-12-24"',
    "kind": '"annual"', "keyword": '"回购"', "window": '"3m"',
    "years": "3", "scope": '"合并"', "n": "30", "limit": "10",
    "symbols": '["600519", "000001"]', "date": '"2026-06-30"',
    "min_chg": "0.10", "min_ratio": "1.5", "desc": "True",
    "key": '"index.hs300"', "top_n": "10", "points": "12",
}

# 方法级示例值覆盖（同一参数名在不同接口语义不同，如 kind）
METHOD_EXAMPLE_VALUES = {
    # 财经语料（2026-12-07 B1）：联播示例取已回补且历史不可变日（memo 720h）；
    # 互动易/快讯走最新流语义（date/source 留空=最新），固定历史日会随
    # 采集窗口老化返空
    ("text", "cctv_daily"): {"date": '"2026-12-05"', "limit": "10"},
    ("text", "irm_qa"): {"date": '""', "limit": "10"},
    ("text", "flash_latest"): {"limit": "10", "source": '""'},
    # 2.0 新面（fut_code 必填缺表会落 … 占位并打红示例执行测试）
    ("futures", "get"): {"fut_code": '"RB.SHF"', "field": '"close"'},
    # 分钟/Tick（2026-12-08）：scale 是必填枚举，缺表会让示例落 … 占位
    ("kline", "min_bars_coarse"): {"scale": "15", "limit": "10"},
    ("futures", "receipts"): {"month": '"202611"'},
    ("futures", "mapping"): {"_symbol": '"RB.SHF"', "begin": '"2025-01-01"', "end": '"2026-12-01"'},
    # 4.55.0 门面化（测评批）四域 14 面：显式示例值防 … 占位（示例执行测试红线）。
    # 参数名用**门面层**名字（symbol），目录层的 sym 在门面签名上不存在，写错会
    # 被静默吞掉退化成命名空间默认值（2026-12-24 实证：fund 面因此拿到股票代码空集）。
    ("spot", "daily"): {"day": '"2026-12-23"'},
    ("spot", "latest"): {},
    ("spot", "varieties"): {},
    ("spot", "series"): {"name": '"铜"', "begin": '"2026-01-01"', "end": '"2026-12-23"', "limit": "30"},
    # 调研面无窗口语义：全局 EXAMPLE_VALUES 的 begin/end（2026Q1）会筛空大部分票，
    # 必须 _skip（2026-12-24 实证 600519 无窗口=0 行、000001 无窗口=10 行）
    ("survey", "stats"): {"_skip": ("begin", "end"), "limit": "10"},
    ("survey", "stat_events"): {"_skip": ("begin", "end"), "limit": "10"},
    ("survey", "detail"): {"_skip": ("begin", "end"), "limit": "5"},
    ("survey", "detail_events"): {"_skip": ("begin", "end"), "limit": "10"},
    ("holdings", "main"): {"org_type": "1", "limit": "8", "_skip": ("begin", "end")},
    ("holdings", "main_latest"): {},
    ("holdings", "org_types"): {},
    # fund 面吃**基金代码**不是股票代码：命名空间默认 600519 是股票 → 空集
    ("fund", "holdings"): {"_symbol": '"530010"', "limit": "20"},
    ("fund", "holdings_latest"): {"_symbol": '"530010"'},
    ("fund", "periods"): {"_symbol": '"530010"'},
    # index.bars 组合面（SDK 聚合）：默认 n=120 会派生 limit=720 超 500 单次帽
    # （2026-12-24 重拍实证 LimitError），样本口径 n=52 周线
    ("index", "bars"): {"freq": '"W"', "n": "52"},
    # ts-139：exchange/offset 扩列后示例带 exchange 演示（CU 本属 SHFE，一致）
    ("futures", "holding"): {"_skip": ("date",), "contract": '"CU"',
                             "exchange": '"SHFE"', "limit": "10"},
    # ts-140：仓单日报仓库行——超集形态（全部 18 列任意过滤面都在），CU+SHFE 一致；
    # symbol 走 _symbol 三级优先通道（普通 values 键对 symbol 参数无效）
    ("futures", "wsr"): {"_skip": ("date",), "_symbol": '"CU"',
                         "exchange": '"SHFE"', "limit": "10"},
    ("futures", "settle"): {"_skip": ("date",), "contract": '"CU"'},
    # 4.39.0 期货库存：symbol 收品种码 RB（非 A 股 600519）；示例取最近 30 行窗口
    ("futures", "inventory"): {"_symbol": '"RB"', "limit": "30",
                              "_skip": ("begin", "end")},
    # futures.daily 空占位重拍（2026-12-24）：活合约单合约序列（15 列任意查询面同形，
    # 防坑 10）；contract_code 非 symbol 命名合同参数，走普通 values 键；
    # begin/end 与合约序列演示无关，skip 防 31 日窗混淆
    ("futures", "daily"): {"contract_code": '"CU2606.SHF"', "limit": "10",
                           "_skip": ("begin", "end")},
    # 批次1 暴露层：类目键真实示例；PDF 定位参数指向取值来源
    ("notice", "category_regex"): {"key": '"buyback"'},
    ("notice", "list"): {"window": '"6m"', "keyword": '""', "limit": "10"},
    ("notice", "read_text"): {"_symbol": '"600519"', "date": '"2026-10-31"'},
    ("toplist", "by_date"): {"trade_date": '"2026-11-18"', "limit": "10"},
    ("toplist", "by_symbol"): {"_symbol": '"000530"', "limit": "10"},
    # 4.26.2 席位两面：席位明细与榜单不是同一天有数据（2026-12-09 live 实测：
    # by_date("2026-11-18") 有 6 行，seats_by_date 同日为空；席位只在 12-03/12-07
    # 有档）。示例日取实际有席位数据的交易日，避免文档示例永远是空响应。
    ("toplist", "seats_by_date"): {"trade_date": '"2026-12-03"', "limit": "10"},
    ("toplist", "seats_by_symbol"): {"_symbol": '"000530"', "limit": "10"},
    # 4.29.0 专业版补口第二期：重大事件（600519 事件密集）；融资两面取有档样本
    # （600036 配股+招行转债、000858 增发，2026-12-10 live 实测）
    ("notice", "major_events"): {"_symbol": '"600519"', "limit": "10"},
    ("financing", "events"): {"_symbol": '"000858"', "limit": "10"},
    ("financing", "bonds"): {"_symbol": '"600036"', "limit": "10"},
    # 板块资金流：来源与交易日是必填（缺表会让示例落 … 占位并打红示例执行测试）
    ("board", "moneyflow"): {"src": '"ths_concept"',
                             "trade_date": '"2026-11-20"', "limit": "10"},
    ("board", "moneyflow_last"): {"src": '"ths_concept"', "limit": "10"},
    # 大宗交易：单日榜需交易日；单票历史用裸码
    ("blocktrade", "by_date"): {"trade_date": '"2026-11-20"', "limit": "10"},
    ("blocktrade", "by_symbol"): {"limit": "10"},
    # 股东增减持：单日榜需公告日（上游不返回交易发生日 trade_date 列）；单票历史用裸码
    ("holdertrade", "by_date"): {"ann_date": '"2026-11-27"', "limit": "10"},
    ("holdertrade", "by_symbol"): {"limit": "10"},
    # 涨跌停/炸板榜（4.30.0）：单日榜需交易日（2026-12-10 回补完成后全史有档）；
    # 单票历史用近期连板样本 000066
    ("limitlist", "by_date"): {"trade_date": '"2026-12-09"', "limit": "10"},
    ("limitlist", "by_symbol"): {"_symbol": '"000066"', "limit": "10"},
    # 期权：标的必须带后缀；date 留空走最新交易日（防固定过期日返空）；bars 用 ETF 期权合约码（8 位数字 .SH）
    # equity.query_violation：600519 近两年零违规（样本空集）——用 600696（匹凸匹/
    # 岩石股份，违规高发）取到真实行；spec 见 2026-12-24 实证
    ("equity", "query_violation"): {"_symbol": '"600696"', "limit": "10"},
    # pdf_doc.search：kind=annual 无档（财报单行挂接走 read_markdown），
    # notice/filing 有档（2026-12-24 实证）；不传 kind 走全部
    ("pdf_doc", "search"): {"_skip": ("kind",), "limit": "10"},
    ("option", "contracts"): {"underlying": '"510050.SH"', "_skip": ("date",)},
    ("option", "bars"): {"contract": '"10004567.SH"', "limit": "20",
                         "_skip": ("begin", "end")},
    ("option", "chain"): {"underlying": '"510050.SH"', "_skip": ("date",), "limit": "20"},
    # 经营分部：茅台无 products 维，用美的 000333（与域 yaml 示例同源）
    ("segments", "products"): {"_symbol": '"000333"', "limit": "10"},
    # 分部多期：n=3 × limit=2 让样本落在 3 个报告期（SAMPLE_ROW_CAP=6），
    # 自证 period/end_date/source 判别列；years 跳过（互斥且数组字面量易误传）。
    ("segments", "history"): {"_symbol": '"000333"', "dim": '"business"',
                              "n": "3", "sampling": '"annual"', "limit": "2",
                              "_skip": ("years",)},
    # 分红历史：避开仅 Q1 空白窗，给近两年真实区间
    ("dividend", "history"): {"begin": '"2024-01-01"', "end": '"2026-12-01"', "limit": "10"},
    # 要约/套利：用真实活跃要约标的（山鹰国际 600567），避免茅台无要约白烧 EC 返空
    ("workout", "query"): {"_symbol": '"600567"'},
    # 指数成分日快照：前向 PIT 自 2026-11 累积，示例给有效窗口
    ("index", "members_history"): {"key": '"index.hs300"', "begin": '"2026-11-01"', "end": '"2026-12-02"'},
    # 美宏观：参数名为 series_id（非 code），用 10 年美债 DGS10
    ("us_macro", "series_meta"): {"series_id": '"DGS10"'},
    ("us_macro", "points"): {"series_id": '"DGS10"', "begin": '"2026-01-01"', "end": '"2026-11-30"', "limit": "10"},
    # 官方储备：kind 为储备项（forex/gold），不可落通用 "annual"
    ("macro", "reserves_asof"): {"kind": '"forex"'},
    ("macro", "reserves_history"): {"kind": '"forex"', "n": "12"},
    # 可转债按正股查：入参为正股 6 位码（300181 佐力药业 → 123291 佐力转债），不可传债码
    ("cbond", "of_stock"): {"_symbol": '"300181"'},
    # 转债条款事件：选近期含下修/强赎完整事件链的在市债（113649 丰山转债），
    # 避免 123290 单行 no_reset 事件 16/30 恒空列污染，也避免空表白烧 10K EC
    ("cbond", "query"): {"_symbol": '"113649"', "limit": "10"},
    # ST/停复牌史：停复牌可带区间（600837 含历史停复牌记录，避免茅台空表）；简称史/时间轴按票
    ("stocks", "suspend_history"): {"_symbol": '"600837"', "begin": '"2024-01-01"', "end": '"2026-12-01"'},
    # 历史涨跌停价：n 与 begin/end 互斥，示例取 n 缺省形态
    ("stocks", "limit_price_history"): {"n": "30", "_skip": ("begin", "end")},
    # 概念：concept_members 的概念名必须给真实值（占位会打红示例执行测试）
    ("board", "concepts_of"): {},
    ("board", "concept_members"): {"name": '"白酒"', "limit": "10"},
    ("board", "concept_list"): {"limit": "20"},
    # 机构持仓：样本参数取 600900 limit=40——4.33.0 起行带 fund_code/netvalue_ratio
    # （仅基金行有值），样本必须拍到基金行（600900 前 40 行含华泰柏瑞沪深300ETF/
    # 华夏上证50ETF 两条基金行）才能过 G6 声明↔运行时对账；窗口参数 _skip
    # （样本不演示窗口；begin/end 闭区间行为由 live 冒烟锁定）。
    # 返回新→旧，limit 40 时样本尾部截断仍落在最新报告期附近
    ("equity", "query_institution_detail"): {"_symbol": '"600900"', "limit": "40", "_skip": ("begin", "end")},
    ("equity", "query_institution_summary"): {"limit": "3"},
    # 经营分部两源合集（4.34.0 收编）：茅台双源最全（clean 四维 + rptdom 年报
    # 结构化）；years 不下发=最新一期，limit 10 兼顾行覆盖与样本体积。
    # 中耗档 ≈10.7K EC/股（2026-12-11 探针），上游无缓存。
    ("segments", "collection"): {"_symbol": '"600519"', "limit": "10", "_skip": ("years",)},
    # 事件型披露面：茅台无质押/解禁/回购明细/担保/诉讼，改用有真实记录的蓝筹标的
    ("equity", "query_pledge_detail"): {"_symbol": '"600031"', "limit": "10"},
    ("equity", "query_release"): {"_symbol": '"000333"', "limit": "10"},
    # 解禁厚口径（2026-12-03）：600519 在批次源无数据（老股无待解禁批次），
    # batches 用 001389（实测 10 批次）；holders 用 300910（全量 6,133 行），
    # limit=5 正好演示 total>shown 的截断语义。
    ("equity", "query_release_batches"): {"_symbol": '"001389"', "limit": "20"},
    ("equity", "query_release_holders"): {"_symbol": '"300910"', "limit": "5"},
    ("equity", "query_buyback_detail"): {"_symbol": '"000002"'},
    ("equity", "query_guarantee"): {"_symbol": '"600900"', "limit": "10"},
    ("equity", "query_litigation"): {"_symbol": '"000002"', "limit": "10"},
    ("stocks", "name_history"): {},
    ("stocks", "lifecycle"): {},
    # find_by_url 的入参是 search() 行里的 source_url；占位符会被下发器省略，
    # 导致一键测试 payload 为空、示例执行报 TypeError。用真实稳定样本键做示例
    # （pdf_doc.search 的 600519 年报行，2026-12-02 实测可定位）。
    ("pdf_doc", "find_by_url"): {"url": '"pdf_doc://filing/600519/2021-12-31"'},
    ("pdf_doc", "find_by_key"): {"file_key": '"24ee091286398acebd9c44f354b64b8a73f8522f"'},
    # pdf_doc 读面 2026-11-24 起要求「至少给一个」定位参数：
    # read_text 面向短文（如 notice/研报），传年报 filing 会报「财报请用 read_markdown」；
    # 取 pdf_doc.search(kind="notice") 实测 status=ready 短文，read_markdown 仍用茅台年报。
    ("pdf_doc", "read_text"): {"file_key": '"df5d5c6c7932f148d290f4903e60577af9a9cda2"'},
    ("pdf_doc", "read_markdown"): {"file_key": '"24ee091286398acebd9c44f354b64b8a73f8522f"',
                                   "_skip": ("source_url", "stock_code", "period")},
    ("pdf_doc", "status"): {"file_key": '"24ee091286398acebd9c44f354b64b8a73f8522f"'},
    ("futures", "snapshot"): {"fut_code": '"RB.SHF"'},
    # 互斥组取 n 缺省形态；freq 必须缺席（=日频）——声明 shape 是 d/w/m 三频的
    # 超集（日频独有 pre_settle/amount/oi_chg/change1/change2/pre_close），样本行
    # 须覆盖全集，m 频样本会触发字段对账棘轮「幻影字段」（2026-12-23 日频补 3 列）
    ("futures", "bars"): {"fut_code": '"AL.SHF"', "_skip": ("n", "begin", "end", "freq")},
    ("calendar", "is_open"): {"date": '"2026-01-05"'},
    ("calendar", "next"): {"date": '"2026-01-30"', "n": "3"},
    # dividend.calendar（income.calendar_events 门面）：codes 是**证券代码**列表
    # 不是指标码列表——全局 "codes" 示例值 `$PE_TTM` 会被当标的筛成空（2026-12-24
    # 实证：返回 as_of 为空 ok=false）。窗口取近两年保证事件行非空。
    ("dividend", "calendar"): {"codes": '["600519", "000858"]',
                              "begin": '"2025-01-01"', "end": '"2026-12-24"'},
    # 市场广度与财经日历（2026-12-04）：limit=5 精炼样本，财经日历筛重要经济数据演示公布/预测/前值形态
    ("board", "market_breadth"): {"limit": "5", "_skip": ("begin", "end")},
    ("board", "limit_pool"): {"status": '"limit_up"', "limit": "5", "_skip": ("trade_date",)},
    ("board", "limit_pool_by_symbol"): {"symbol": '"000158"', "limit": "5"},
    # 盘口异动（2026-12-04）：hi60 榜 size=20；desc 留 None 走榜单语义（hi60 降序）
    ("board", "highlow"): {"indicator": '"hi60"', "size": "20"},
    ("macro", "calendar"): {"importance": "3", "record_type": '"economic"', "limit": "5", "_skip": ("begin", "end", "country")},
    ("moneyflow", "hsgt"): {"limit": "5", "_skip": ("begin", "end")},
    ("moneyflow", "market"): {"limit": "5", "_skip": ("begin", "end")},
    ("cbond", "price_steps"): {"symbol": '"128136"', "limit": "10"},
    # 转债单债档案面：命名空间默认 123291 无转股披露（返空对象）——样本与
    # 一键测试必须落在有数标的（2026-12-04 接口核实批；127110 六键实测有数）。
    # 覆盖走 _symbol：api_pack params 是门面签名（symbol），目录层实参名 code
    # 由门面内部映射。
    ("cbond", "latest_share"): {"_symbol": '"127110"'},
    # intl 跨市场：命名空间级 symbol 示例是港股 00700，美股的申报/13F 必须
    # 方法级覆盖为 AAPL，否则文档示例在 us 客户端跑不通（且 query_filings 的
    # 语义是 SEC 申报，港股码恒空——示例等于教人拿错码）。
    # `_market` 供文档捕获期选客户端：无 symbol 参数的美股面（filing_forms /
    # filing_doc / holdings13f_roster / holdings13f_holdings）拿不到形态线索，不标就会以
    # cn 会话编译出 market=cn 的 payload，站点一键测试必报 MARKET_MISMATCH。
    ("intl", "query_profit_forecast_detail"): {
        "_skip": ("fiscal_year", "org_name", "begin", "end"),
    },
    ("intl", "query_sellshort"): {"_skip": ("begin", "end")},
    # issue_info 是美股面（inventory 真源示例=intl.issue_info("BRK_B")）：命名空间
    # 默认 00700 会落港腿，而 hk.issue 清洗链未落库 → 示例必返 None（文档自相矛盾，
    # 2026-12-26 G4 实证）。锁美股码。
    ("intl", "issue_info"): {"_symbol": '"BRK_B"', "_market": "us"},
    ("intl", "query_filings"): {"_symbol": '"AAPL"', "_market": "us",
                                "begin": '"2026-08-01"', "end": '"2026-11-30"'},
    ("intl", "query_filings_recent"): {"_market": "us"},
    ("intl", "filing_forms"): {"_market": "us"},
    ("intl", "filing_doc"): {"_market": "us",
                             "accession": '"0001493152-26-050599"'},
    ("intl", "holdings13f_roster"): {"_market": "us"},
    ("intl", "holdings13f_holdings"): {"_market": "us"},
    ("intl", "holdings13f_holders"): {"_symbol": '"AAPL"', "_market": "us"},
    # 美股 universe 清单（无 symbol 参数的美股面）：_market 锁 us；limit 压小控样本 EC
    ("intl", "query_delisted"): {"_market": "us", "classify": '"EQ"',
                                 "prefix": '"A"', "limit": "5"},
    ("intl", "query_etf_list"): {"_market": "us", "exchange": '"NYSEARCA"',
                                 "limit": "5"},
    ("margin", "market_summary"): {"limit": "6"},
    ("margin", "universe"): {"limit": "20"},
    ("statements", "compare"): {"kind": '"income"'},
    ("statements", "tree"): {"kind": '"balance"'},
    ("statements", "years"): {"kind": '"income"'},
    # 4.4 附注：code 用附注科目目录码（IO=存货，600519 已入库）——通用 code
    # 示例值是指标码 $PE_TTM，落在附注点查上 found=false 无演示意义
    ("statements", "notes"): {"code": '"IO"'},
    # 4.17 经营域：domain 是白名单枚举（机器推不出，600497 储量与生产样本同源）；
    # _symbol 必须同步换 600497——储量域是矿区披露面（铅锌/铜矿），缺省股 600519
    # 无储量数据，诚实空态合同返 0 行空卡（2026-12-09 一键测试空结果事故：样例
    # 只覆盖 domain 没覆盖 symbol，600519+ops.reserves 空卡被当成接口坏了）
    ("statements", "ops"): {"_symbol": '"600497"', "domain": '"ops.reserves"', "years": "[2024]"},
    ("statements", "ops_domains"): {},
    # 4.18 覆盖体检：缺省股 600519 覆盖丰富（产销/存货等 10+ 域），无需 _symbol
    # 覆盖；一键测试返回 has_data_count>0 且 ops.reserves=false——事故教学锚在册
    ("statements", "coverage"): {},
    ("valuation", "hist_stats"): {"metric": '"pe"', "window": '"3y"'},
    # 多票估值序列：symbols 必须是 list/tuple（裸串会被拒）
    ("valuation", "daily_basic_multi"): {
        "symbols": '["600519", "000001"]', "begin": '"2026-11-01"',
        "end": '"2026-11-18"', "fields": '["pe_ttm"]'},
    # 回撤筛选的示例取上游默认语义（近 20 日跌超 10%）
    ("screener", "screen_pullback_20d"): {"min_chg": "-0.10"},
    # 全市场条件选股：示例用真实可跑的「三年股息均值 > 3% 且 ROE > 15%」
    ("screener", "query"): {
        "where": '"$BONUS_RATE_3Y_AVG_LAST > 0.03 && $ROE_TTM_LAST > 0.15"',
        "order": '"$BONUS_RATE_3Y_AVG_LAST"',
    },
    # 报告期变体（annual=年报年度 / sampling=报告期采样）
    ("equity", "query_exec_change_at"): {"annual": "2024", "sampling": '"Q4"'},
    ("equity", "query_capital_change_at"): {"_symbol": '"000002"', "annual": "2025", "sampling": '"Q4"'},
    # 指数估值趋势：window 只接受 3y/5y/10y（通用 "3m" 会产生非法示例）
    ("index", "trend"): {"window": '"5y"'},
    # 强赎触发价（元，面值 100 口径的正股价示例）
    ("cbond", "call_hits"): {"trig": "130.0"},
    # 研究级组合接口：示例串成一条完整链路（取数 → 事实 → 成稿/出图）
    ("cbond", "article"): {"payload": "cli.cbond.daily(top_n=5)", "date": '"20261107"'},
    ("cbond", "figures"): {"payload": "cli.cbond.daily(top_n=5)",
                           "out_dir": '"/tmp/cb_figs"', "date": '"20261107"'},
    # 行业成分：中文名示例（引擎原生解析；SDK 侧另有模糊匹配兜底）
    ("stocks", "industry_members"): {"industry": '"银行"'},
    # 宏观（v1.11.0）：示例取活体实证过的取值（不可用股票指标码占位）
    ("macro", "query"): {"code": '"$CPI"', "n": "6"},
    ("macro", "asof"): {"code": '"$CPI"'},
    ("macro", "spots"): {"code": '"$GDP"', "n": "4"},
    ("macro", "sampling_of"): {"code": '"$GDP"'},
    ("macro", "bond_curve"): {"curve_name": '"中债国债收益率曲线"', "tenor": '"10年"'},
    ("macro", "nev_monthly"): {"brand": '"零跑"', "field": '"sales"'},
    ("macro", "nev_weekly"): {"brand": '"零跑"', "field": '"sales"'},
    ("macro", "avc_monthly"): {"category": '"消费级摄像头"', "field": '"volume"'},
    ("macro", "chinaiol_monthly"): {"category": '"洗衣机"', "field": '"volume"'},
    ("macro", "cpca_top"): {"manufacturer": '"比亚迪汽车"', "field": '"wholesale"'},
    ("macro", "phone_share"): {"brand": '"小米"', "field": '"share"'},
    # 4.35.0 行业情报名单/时序：family 枚举 + 主体名/指标列须真实可跑
    # （cpcatop 当期 Top10 含比亚迪汽车，wholesale 有值——2026-12-11 生产实测）
    ("macro", "intel_list"): {"family": '"cpcatop"'},
    ("macro", "intel_series"): {"family": '"cpcatop"', "name": '"比亚迪汽车"',
                                "metric": '"wholesale"', "n": "12"},
    # 专业版批次 2（4.21.0）：委托理财/证券投资茅台为空集（资金在集团财务公司、
    # 不做对外证券投资），样例取理财大户美的；重大合同取披露大户中国建筑
    ("equity", "query_wealth_mgmt"): {"_symbol": '"000333"', "limit": "10"},
    ("equity", "query_securities"): {"_symbol": '"000333"', "years": "3"},
    ("equity", "query_contract_stats"): {"_symbol": '"601668"', "years": "3"},
    ("equity", "query_contracts"): {"_symbol": '"601668"', "limit": "10"},
    # 行业比较批（4.23.0，库名 sw——industry 是引擎内建符号撞名）：估值快照
    # 二级（134 行最常用）；成员四截面取白酒三级行业（21 员，实测有值锚）
    ("sw", "valuation"): {"level": "2"},
    ("sw", "share"): {"_symbol": '"600519"'},
    ("sw", "returns"): {"_symbol": '"600519"'},
    ("sw", "efficiency"): {"_symbol": '"600519"'},
    ("sw", "dividend"): {"_symbol": '"600519"'},
    # 银行资产质量（4.52）：period 必填则示例必须给真实年报期（缺表会落 … 占位）；
    # code 是 bank.* 指标码，不能沿用 EXAMPLE_VALUES 的 $PE_TTM。
    ("bank", "metrics"): {"_symbol": '"600036"', "period": '"2025-12-31"'},
    ("bank", "series"): {"_symbol": '"600036"', "metric": '"npl_ratio"'},
    # board 的 period 可选（空=最新期），示例给显式期更能说明形态
    ("bank", "board"): {"period": '"2025-12-31"', "metric": '"npl_ratio"'},
}

# 组合接口的文档补充：说明纯计算内核所在包（自备数据时不联网、不计 EC）
COMPOSITE_NOTES: dict[str, str] = {
    "cbond": "纯计算内核在 `wmshare.cb`（valuation / rules / facts / article），"
             "自备面板数据时不联网。",
    "backtest": "纯计算内核在 `wmshare.backtest`（`run_backtest` / `ma_cross_signals` / "
                "`valuation_signals` / `valuation_by_date`），自备 bars/signals 时"
                "不联网、不计 EC。",
    "statements": "读取脚本与平台专业版三表页同构：一次 `store.query` 窗口批量取回 "
                  "fin_income / fin_balance / fin_cashflow / fin_indicator 宽表全部期次，"
                  "按「披露科目原文 × 期次」透视成行式（披露原币，季度粒度；"
                  "period=\"quarter\" 为季报全档，期次键 \"2026-Q1\"）。"
                  "不经过目录合同的单位换算与量级守护层。",
    "etf": "读取已发布的 skillhub `skhub.etf_build` 脚本（九视图：card/nav/share/div/"
           "portfolio/profile/premium/asset/rank）；不走目录合同的单位换算层，"
           "由 SDK 本地补数值守护（量级/不变量异常抛 DataError）。"
           "取数与目录函数同端点、同价计费，不省 EC；落库为原生口径（比例/百分数/亿元），禁二次换算。"
           "`nav` 视图的 `net_asset` 是 {date, net_asset} 期间 MAP：SDK 已修二次换算"
           "（2026-12-03），换算一次即真实元值；若仍见 `data.note` 置空说明，才是上游真异常。",
}

# 组合接口的文档示例（按命名空间；缺省不渲染示例块）
COMPOSITE_EXAMPLES: dict[str, list[str]] = {
    "cbond": [
        "res = cli.cbond.report()                             # 一键三连 daily→article→figures（需 wmshare[figures]）",
        "payload = cli.cbond.daily(top_n=20)                  # 事实包（3 次请求）",
        "cli.cbond.article(payload, date=\"20261107\")          # 源稿 + 公众号稿",
        "cli.cbond.figures(payload, \"/tmp/cb\", date=\"20261107\")  # 需 wmshare[figures]",
    ],
    "backtest": [
        "res = cli.backtest.run(\"600519\", fast=5, slow=20)   # 均线金叉买 / 死叉卖",
        "res = cli.backtest.run(\"600519\", rule=\"pe\", buy=20, sell=40)  # 估值阈值（≤3 年）",
        "res[\"trades\"][:2]                                    # 成交明细（买/卖各一行）",
        "res[\"summary\"][\"max_drawdown\"]                      # 净值汇总（8 个数字）",
    ],
    "statements": [
        "rows = cli.statements.income(\"600519\", years=3)      # 利润表近 3 个年报",
        "rows[0][\"vals\"]                                      # {年份: 值}，披露原币",
        "q = cli.statements.income(\"600519\", period=\"quarter\")  # 季报全档（键 2026-Q1）",
        "h = cli.statements.indicators(\"00700\", years=2)      # 主要指标（hk）",
        "audit = cli.statements.audit(\"600519\")               # 审计意见（按年报，cn）",
    ],
    "etf": [
        "card = cli.etf.card(\"510300\")                        # 档案卡（合并档案/净值/份额/分红）",
        "nav = cli.etf.nav(\"510300\")                          # 净值 + 规模（net_asset 亿元）",
        "asset = cli.etf.asset(\"510300\")                      # 资产配置（五类占净值比，→fund_asset）",
        "rank = cli.etf.rank(\"510300\")                        # 榜单指标（→etf_rank）",
        "series = cli.etf.nav(\"510300\", mode=\"series\")       # 净值序列（默认 latest；仅 nav 消费 mode）",
    ],
    "kline": [
        "fac = cli.kline.adj_factor(\"600519\", n=30)           # 累计因子（ipo 起算，date/factor）",
        "last = fac[\"factor\"].iloc[-1]                         # 归一因子 = 末值（最新日恒为 1）",
        "normed = fac.assign(factor=fac[\"factor\"] / last)      # qfq 口径归一因子序列",
    ],
    "index": [
        "wk = cli.index.bars(\"index.hs300\", freq=\"W\", n=52)   # 沪深300 近 52 周（SDK 侧重采样）",
        "mo = cli.index.bars(\"index.hs300\", freq=\"M\", n=24)    # 月 K；date 为周期内最后交易日",
        "wk[\"close\"].iloc[-1]                                  # 未走完周期 close=最新交易日收盘",
    ],
    "dividend": [
        "rep = cli.dividend.diagnose([\"600519\", \"000858\"])     # 原生批量四维评分（勿逐票循环）",
        "item = rep[\"data\"][\"items\"][0]                        # score.parts / floor_explain / rank / flags",
        "deep = cli.dividend.diagnose(\"600519\", include_history=True)  # 逐票带分红史（deep 档，贵）",
    ],
}

# 组合面方法级示例（4.26.0）：api_pack entry["example"] 的料源——单行调用
# 形态（validate_examples E2 与核心接口同参数校验）；payload 型入参
# （cbond.article/figures）无法单行字面量化，不登记（example=None，
# 页级示例走 COMPOSITE_EXAMPLES ns 块，allowlist example_missing 冻结保留）。
COMPOSITE_EXAMPLE_METHODS: dict[tuple[str, str], str] = {
    ("cbond", "daily"): 'cli.cbond.daily(top_n=20)',
    ("cbond", "report"): 'cli.cbond.report()',
    ("backtest", "run"): 'cli.backtest.run("600519", begin="2026-01-01", end="2026-06-30")',
    ("statements", "balance"): 'cli.statements.balance("600519", years=3)',
    ("statements", "income"): 'cli.statements.income("600519", years=3)',
    ("statements", "cashflow"): 'cli.statements.cashflow("600519", years=3)',
    ("statements", "indicators"): 'cli.statements.indicators("600519", years=3)',
    ("statements", "notes"): 'cli.statements.notes("600519", code="MFNS", period="2025-12-31")',
    ("statements", "notes_index"): 'cli.statements.notes_index("600519")',
    ("statements", "policies"): 'cli.statements.policies("600519", period="2024-12-31", hist_years=2)',
    ("etf", "card"): 'cli.etf.card("510300")',
    ("etf", "nav"): 'cli.etf.nav("510300")',
    ("etf", "share"): 'cli.etf.share("510300")',
    ("etf", "div"): 'cli.etf.div("510300")',
    ("etf", "portfolio"): 'cli.etf.portfolio("510300")',
    ("etf", "profile"): 'cli.etf.profile("510300")',
    ("etf", "premium"): 'cli.etf.premium("510300")',
    ("etf", "asset"): 'cli.etf.asset("510300")',
    ("etf", "rank"): 'cli.etf.rank("510300")',
    ("dividend", "diagnose"): 'cli.dividend.diagnose(["600519", "000858"])',
    ("kline", "adj_factor"): 'cli.kline.adj_factor("600519", n=30)',
    ("index", "bars"): 'cli.index.bars("index.hs300", freq="W", n=52)',
}

# 返回说明覆盖（目录 shape 过粗的动态列表返回，按上游实现补字段级说明；
# pct_of_total 为百分数数值（52.3=52.3%），涨跌幅/median_pct 为小数）
RETURNS_OVERRIDES = {
    # cbond.bars 底层是 kline_window（列式 MAP），包装后返回行数组：
    # 必须覆盖 shape，否则文档会照抄 MAP 列结构。
    ("cbond", "bars"): (
        "ARR · 行 {date, open, high, low, close, volume, amount}"
        "（列式窗口按位转行；量=张，价/额=元；不复权）"),
    ("screener", "index_breadth_bins"):
        "ARR · 行 label:str（档位） count:int pct_of_total:float（百分数，52.3=52.3%）",
    ("screener", "index_breadth_bin_industries"):
        "ARR · 行 bin:str（档位） industry:str（行业代码，如 industry.S77） count:int",
}

# 返回说明兜底（FRIENDLY_INDEX 底层列不可回溯目录 shape 的核心接口）
FALLBACK_RETURNS = {
    ("valuation", "ev_bridge"): "MAP · EV 桥快照 {symbol, name, quote_date, currency, mv_currency, price_currency, price_last, total_mv, lease_liab, restricted_cash, diluted_shares, net_debt, ev_market, target}（金额=元非亿；hk 混币 mv=HKD vs 桥=CNY，见币种注记键）",

    ("statements", "balance"): "ARR · 科目行 {k: 披露科目原文, cn: 同名, vals: {期次: 值}}（披露原币）",
    ("statements", "income"): "ARR · 科目行 {k: 披露科目原文, cn: 同名, vals: {期次: 值}}（披露原币）",
    ("statements", "cashflow"): "ARR · 科目行 {k: 披露科目原文, cn: 同名, vals: {期次: 值}}（披露原币）",
    ("statements", "indicators"): "ARR · 指标行 {k: 指标原文列名, cn: 同名, vals: {期次: 值}}",
    ("statements", "notes"):
        "MAP · {found, code, cn, period, source, sections}"
        "（附注明细卡；found=false=该科目该期尚未入附注库，勿外推覆盖）",
    ("statements", "notes_index"):
        "DF · 附注覆盖角标 {code, cn, period}（code 升序、期内 period 降序）",
    ("statements", "policies"):
        "MAP · {symbol, periods, period, cards, hist}"
        "（会计政策卡；cards 当期含 quote 原文，hist 全期卡不含 quote）",
    ("statements", "ops_domains"):
        "ARR · 经营域目录 {id, cn, cols:[{k, cn, unit}]}"
        "（年报经营数据入册面白名单，随上游域扩张自动增长）",
    ("statements", "ops"):
        "MAP · {sym, domain, cn, periods, columns, rows}"
        "（经营域二维表卡：columns 列目录含声明族键 unit；rows null=未披露/"
        "未过单位门诚实空；无行时 {error: NO_ROWS} 空态合同）",
    ("indicator", "get"): "数值 · 单指标当前值",
    ("indicator", "metrics"): "MAP · {code: 值}",
    ("indicator", "basic"):
        "MAP · {pe_ttm, pb, turnover_rate, total_mv}（最新 TTM 估值；市值=元）",
    ("indicator", "financials"):
        "MAP · {roe_ttm, roe_avg, eps_ttm}（roe_avg=近3年平均；eps_ttm=归母）",
    ("futures", "get"):
        "标量 · 最新一根周期 bar 的字段值（价=元、量=手、额=万元；`$码` 透传上游口径）",
    ("futures", "snapshot"):
        "MAP · {字段: 值, date}（最新一根周期 bar；date=周期起点口径）",
    ("futures", "bars"):
        "DF · 历史K线（date 升序；日频只含交易日、无周末占位行；日频 14 字段/周月 8 字段，"
        "价=元、量=手、额=万元；date 为周期起点口径：月=当月 1 日、周=ISO 周一、日=当日）",
    ("valuation", "daily_basic"):
        "MAP · {ok, as_of, data: [{date, symbol, field, value}], meta}"
        "（10 字段长表，date 升序；as_of=表内最新行日期；"
        "meta.window.truncated 标读窗口截断）",
    ("valuation", "daily_basic_multi"):
        "MAP · {ok, as_of, data: [{date, symbol, field, value}], meta}"
        "（多票长表，行合同与 daily_basic 一致；meta.per_symbol 给每票"
        " count/oldest_scanned/truncated）",
    ("valuation", "daily_basic_coverage"):
        "MAP · {ok, as_of, data: {as_of, oldest_scanned, scan_days, scan_limit,"
        " truncated, pages}}（不拉序列，只探可用范围）",
    ("dividend", "window_stats"):
        "MAP · {dps: 每股股利合计(元/股), total: 总分红(元), count: 次数}"
        "（按除权日计、截至今天）",
    ("cbond", "bars"):
        "ARR · 行 date/open/high/low/close/volume/amount（列式转行；量=张，价/额=元）",
    ("info", "profile"): "MAP · 档案（name/industry/style_industry/org_type/listing_date）",
    ("valuation", "hist_stats"):
        "MAP · {avg, current, median, min, max, pct, count, series:[unix秒,值]}（窗口上限 3 年）",
    ("screener", "query"):
        "MAP · 信封 {ok, as_of: serving 报价日 YYYY-MM-DD, data: {count: 全市场命中数（不受 limit 截断）, rows: [{symbol, name, $码: 值}]}}",
    ("cbond", "daily"):
        "MAP · {facts, derived, gates, states, top, scatter, calendar, featured_band,"
        " caliber_layers, coverage}（口径分层 + 三道闸 + 状态机 + 事件日历）",
    ("cbond", "article"):
        "MAP · {source, wechat, summary, date, campaign}（源稿与公众号稿）",
    ("cbond", "report"):
        "MAP · {payload, article, figures, date, campaign}（一键日更成稿："
        "payload=daily() 同构事实包，article/figures 见各自面）",
    ("cbond", "figures"):
        "MAP · {table, scatter, band_<code>: 图片路径}（需 wmshare[figures]）",
    ("backtest", "run"):
        "MAP · {trades: 成交明细, summary: 8 个汇总数字, equity: [{date, nav}], caliber}",
    # etf 九视图（组合门面，不回溯目录 shape；字段来自 skhub.etf_build 各 build）。
    ("etf", "card"):
        "MAP · {ok, view, symbol, quote, premium（嵌套MAP）, nav, share, div, portfolio, profile, freshness}",
    ("etf", "nav"):
        "MAP · {ok, view, symbol, latest, net_asset（{date,亿元}；常缺回落 fund_nav）}",
    ("etf", "share"):
        "MAP · {ok, view, symbol, date, fd_share（亿份）}",
    ("etf", "div"):
        "MAP · {ok, view, symbol, rows: 历史分红行}",
    ("etf", "portfolio"):
        "MAP · {ok, view, symbol, date, holdings: 最新披露季 top10（空数组=未披露）}",
    ("etf", "profile"):
        "MAP · {ok, view, symbol, profile: {基金公司/跟踪标的/费率等}}",
    ("etf", "premium"):
        "MAP · {ok, view, symbol, close, quote_date, unit_nav, nav_date, premium_pct（折溢价率%）}",
    ("etf", "asset"):
        "MAP · {ok, view, symbol, date, stock/bond/cash/other/fund_ratio（占净值%），"
        "net_asset（亿元）；按季披露}",
    ("etf", "rank"):
        "MAP · {ok, view, symbol, asof, chg_w1/m1/m3（涨幅%）, avg_amount, flow_20,"
        "premium_mean, net_asset（亿元；常缺回落 fund_nav）}",
    # 2.5：收息场景闭环（sys/income 直通/组合面，合同在 disc.income.yaml）
    ("dividend", "rating"):
        "MAP · {ok, as_of, data: {rows: [{rank, symbol, name, industry, yield_ttm,"
        " score: {total, grade, dimensions, flags}, dividend_score, gate_pass}],"
        " facets_industries}, meta}（股息分降序，过资格门块在前；COLD_CACHE 时"
        " ok=false + meta.cache=miss）",
    ("dividend", "diagnose"):
        "MAP · {ok, data: {items: [{symbol, found, score: {total, grade, dimensions,"
        " flags, parts}, floor_explain, rank, bond_yield_10y}]}, meta}（原生批量；"
        "include_history=True 另带 dividend_history/dps_rpt）",
    ("dividend", "calendar"):
        "MAP · {ok, data: {from, to, count, events: [分红事件（公告/登记/除息/到账"
        " 四日期）], stocks: {代码: {name, yield, mv}}}, meta}",
    ("dividend", "decomp"):
        "MAP · {ok, data: {items: [{code, years, total_return, price_return,"
        " dividend_return, cagr_*, monthly: 月末累计序列, yearly: 逐年表,"
        " attribution}]}, meta}（差值口径：hfq−nr，含再投效应；≤10 票批量）",
    # 2.5 并发会话：指数成分日快照（前向 PIT，同事 members_daily 门面）
    ("index", "members_history"):
        "MAP · {ok, as_of, data: {key, begin, end, members: [{symbol, name, weight,"
        " …]}}}（begin 时点的成分名单快照）",
    ("stocks", "limit_price_history"):
        "历史涨跌停价行表：date/name/close/high/low/percent/basis/limit_up/"
        "limit_down/band/rule/is_st，date 升序（basis=除权参考前收；"
        "rule=ipo/unbounded/no_price 时价格为空）",
}
# 无目录 shape 的核心门面返回说明补全（取自各方法 docstring 首句，人话口径；
# 开放平台接口文档站的「返回」段直接渲染该文本——不加 ARR·/MAP· 前缀，
# kind 由生成器按形态归类）。
FALLBACK_RETURNS.update({
    ("margin", "query"): "个股两融历史行表：trade_date/fin_buy_amt/fin_repay_amt/fin_balance 等，date 升序",
    ("calendar", "next"): "某日之后 N 个交易日（date 升序；不足 N 个如实返回）",
    ("toplist", "by_date"): "指定交易日的全市场龙虎榜行表（席位买卖/净额/上榜原因等，date 升序）",
    ("toplist", "by_symbol"): "单票上榜历史（最近事件行，按日期升序）",
    ("index", "valuation"): "宽基估值时序（信封：data.series 为 d/pe/pb 序列，按 d 升序）",
    ("futures", "mapping"): "主力换月映射行表（主力连续码 → 当日实际合约；date 升序）",
    ("estimates", "query_forecast"): "机构盈利预测（逐年 EPS/PE，A=实际 E=预测）",
    ("estimates", "query_forecast_detail"): "盈利预测明细（机构/研究员/归母净利/评级）",
    ("estimates", "query_rating"): "评级统计（综合评级与买卖家数按窗口）",
    ("estimates", "query_reports"): "个股研报列表（标题/机构/作者/行业/报告链接）",
    ("notice", "list"): "单票公告行表：date/title/type/url/pdf_url，date 升序",
    ("notice", "recent"): "全市场近期公告行表：date/title/type/symbol/url，date 升序（cn/hk）",
    ("notice", "by_category"): "按类别查公告行表（如「回购」），date 升序（cn/hk）",
    ("notice", "find"): "按日期区间查单票公告行表，date 升序（begin/end 均含当日）",
    ("notice", "on_date"): "指定日期的全市场公告行表（date 格式 YYYY-MM-DD；cn/hk）",
    ("pdf_doc", "read_text"): "MAP：{ok, status, file_key, text, text_truncated, source_url}（正文前 4000 字预览；未就绪不入队）",
    ("pdf_doc", "read_markdown"): "MAP：财报 markdown 挂接正文 / 经营评述",
    ("pdf_doc", "status"): "MAP：文档转换状态（status/convert_policy/kind/has_markdown/task）",
    ("equity", "query_holder10"): "最新一期十大股东行表（holder_name/hold_num/hold_num_ratio/end_date/rank/hold_market_cap/hold_state/hold_num_change/hold_ratio_qoq）",
    ("equity", "query_holdernum"): "最新股东户数单行（end_date/hold_focus/avg_hold_amt）",
    ("equity", "query_pledge_detail"): "主要股东质押明细行表（质押家数/数量/比例/状态）",
    ("equity", "query_pledge_summary"): "公司质押比例时序（trade_date/pledge_ratio/质押股数/质押市值）",
    ("equity", "query_pledge_market"): "市场整体质押时序（全市场口径，不传标的）",
    ("equity", "query_pledge_industry"): "行业质押比例（全市场按行业，不传标的）",
    ("equity", "query_pledge_org"): "质押机构分布（质权人类型维度，不传标的）",
    ("equity", "query_institution_detail"): "机构持股明细（机构 × 报告期持股数/市值/占比）",
    ("equity", "query_institution_summary"): "机构持仓占比时序（机构家数/合计占比/环比变动）",
    ("equity", "query_hgt"): "沪港通持股行表（机构/持股数/市值/占比变动）",
    ("equity", "query_national_team"): "国家队持股（证券主体 × 报告期持股占比）",
    ("equity", "query_release"): "限售解禁日程行表（解禁日期/数量/占比/类型）",
    ("equity", "query_buyback_plan"): "回购方案全览单行（进度/价格上限/金额上限/起始日）",
    ("equity", "query_buyback_detail"): "回购执行明细单行（已回购股数/金额/公告日）",
    ("equity", "buyback_snapshot"): "回购六口径快照（exec/plan × 近1年/累计 × 含/不含注销式）",
    ("equity", "query_reorg"): "并购重组行表（进度/交易金额/公告日）",
    ("equity", "query_related_trade"): "关联交易行表（关联方/交易金额/公告日）",
    ("equity", "query_concert"): "一致行动人行表（组合名称/合计持股比例）",
    ("equity", "query_guarantee"): "对外担保行表（担保方/金额/是否履行完毕）",
    ("equity", "query_litigation"): "诉讼记录行表（案名/涉案金额/原告/被告）",
    ("equity", "query_violation"): "违规处罚行表（类型/处分/罚款金额）",
    ("equity", "query_executives"): "高管名册行表（姓名/职务/薪酬/持股）",
    ("equity", "query_exec_change"): "高管增减持最新一行（日期/高管/变动股数/均价）",
    ("equity", "query_exec_change_at"): "指定报告期的高管增减持单行",
    ("equity", "query_capital_change"): "股本结构最新一行（总股本/流通股本）",
    ("equity", "query_capital_change_at"): "指定报告期的股本结构单行",
    ("intl", "query_ccass"): "港股 CCASS 经纪持仓行表（经纪商/持股数/占发行股比）",
    ("intl", "query_shareholders"): "港股主要股东/董事权益行表（股东/持股数/占总股比）",
    ("intl", "query_org_rating"): "港股机构评级行表（机构/评级/目标价，披露币种）",
    ("intl", "query_profit_forecast"): "港股盈利预测行表（一致预期汇总：财政年度/纯利/每股盈利等，披露币种）",
    ("intl", "query_profit_forecast_detail"): "港股盈利预测明细行表（证券商/评级/目标价/更新日期）",
    ("intl", "query_sellshort"): "港美沽空（沽空量/占比，shares=股）",
    ("intl", "issue_info"): "美股发行信息快照（发行价/数量/日期，以披露源为准）",
    # 3.6：两次取数的组合面（不新增目录函数，returns 靠本表兜底）
    ("kline", "adj_factor"):
        "DataFrame · date/factor（累计复权因子 = 后复权收盘 ÷ 不复权收盘，"
        "ipo 起算；需归一因子时除以末值）",
    ("index", "bars"):
        "DataFrame · date/open/high/low/close/volume/amount/percent/pre_close/"
        "change/amplitude（SDK 聚合；date=周期内最后交易日，含未走完的当前周期）",
})


_PARAM_RE = re.compile(r"^:param (\w+):\s*(.*)$")

# JSON schema 类型映射（目录/returns_shape 用）
SHAPE_TYPE = {"string": "string", "int": "integer", "int64": "integer",
              "float": "number", "float64": "number", "bool": "boolean"}


@dataclass
class Param:
    name: str
    json_type: str      # string/integer/number/boolean/array/object
    py_ann: str         # 原注解串
    required: bool
    default: str | None = None
    desc: str = ""


def parse_docstring(doc: str | None) -> tuple[str, str, dict[str, str]]:
    """docstring → (summary 首行, body 其余文本, {param: desc})。

    支持 reST ``:param name:`` 79 列硬换行续行拼接（直到空行或下一个 ``:``
    指令行），避免 ``kline.bars n`` / ``backtest.run begin`` 等长参数说明在
    docs/API.md 与 api_pack.json 中被截断成半句。
    """
    if not doc:
        return "", "", {}
    lines = doc.strip().splitlines()
    summary = lines[0].strip()
    params: dict[str, str] = {}
    body: list[str] = []
    cur_param: str | None = None
    for raw_ln in lines[1:]:
        t = raw_ln.strip()
        if not t:
            cur_param = None
            continue
        m = _PARAM_RE.match(t)
        if m:
            cur_param = m.group(1)
            params[cur_param] = m.group(2).strip()
            continue
        if t.startswith(":"):
            cur_param = None
            body.append(t)
            continue
        if cur_param is not None and raw_ln[:1].isspace():
            sep = "" if (params[cur_param] and params[cur_param][-1] in "（(「『—") else ""
            # 中文续行不插空格，ASCII 词间补空格防粘连
            if params[cur_param] and params[cur_param][-1].isascii() and t[0].isascii():
                sep = " "
            params[cur_param] = f"{params[cur_param]}{sep}{t}"
            continue
        cur_param = None
        body.append(t)
    return summary, "、".join(body) if body else "", params


def _resolve(ann: object) -> tuple[str, str]:
    s = ann if isinstance(ann, str) else getattr(ann, "__name__", str(ann))
    s = s.strip()
    t = _PY2JSON.get(s)
    if t is None:
        t = _PY2JSON.get(s.split("|", 1)[0].strip(), "object")
    return t, s


def method_params(cls: type, method: str) -> list[Param]:
    """方法签名 → 业务参数列表（self/_raw/_df 等传输细节不进接口文档）。"""
    fn = getattr(cls, method)
    out: list[Param] = []
    for name, p in inspect.signature(fn).parameters.items():
        if name == "self" or name.startswith("_"):
            continue
        jt, py = _resolve(p.annotation)
        has_default = p.default is not inspect.Parameter.empty
        out.append(Param(name=name, json_type=jt, py_ann=py, required=not has_default,
                         default=repr(p.default) if has_default else None))
    descs = parse_docstring(inspect.getdoc(fn))[2]
    cls_descs = parse_docstring(inspect.getdoc(cls))[2]
    if not descs:  # 参数说明全在类 docstring 时（如 StatementsApi 旧式）
        descs = cls_descs
    else:
        # 方法级与类级按参数名合并：方法 docstring 只写新增参数时，
        # 其余参数（scope/years 等）仍继承类级说明，不落「—」
        _merged = dict(cls_descs)
        _merged.update(descs)
        descs = _merged
    for p in out:
        p.desc = descs.get(p.name, "")
    return out


def method_doc(cls: type, method: str) -> tuple[str, str]:
    return parse_docstring(inspect.getdoc(getattr(cls, method)))[:2]


# symbol 参数的示例值：默认是 A 股代码；转债/指数/港美股/黄金/ETF 命名空间用各自真实代码。
SYMBOL_EXAMPLES = {
    "cbond": '"123291"',
    "etf": '"510300"',
    "gold": '"Au99.99"',
    "index": '"index.hs300"',
    "intl": '"00700"',
}


def method_example(ns: str, method: str, params: list[Param]) -> str:
    """机械生成调用示例：symbol 位置用该命名空间的真实代码，其余取示例值表。

    无示例值的必填参数以 … 占位。symbol 不能一律写 "600519"——转债/指数接口
    用股票代码会是跑不通的示例。

    命名空间级 symbol 示例对「同域跨市场」不够用：``intl`` 既有港股接口
    （CCASS/股东/评级）也有美股接口（SEC 申报/13F/发行信息），而
    ``SYMBOL_EXAMPLES["intl"]`` 只能是其中一个。故 ``METHOD_EXAMPLE_VALUES``
    支持 ``"_symbol"`` 键做方法级覆盖——注意它必须经此函数消费：下方循环对
    ``symbol`` 参数是 ``continue`` 跳过的（symbol 只能走这一条通道），把
    ``"symbol"`` 写进 override 字典会被静默吞掉。
    """
    overrides = METHOD_EXAMPLE_VALUES.get((ns, method), {})
    values = {**EXAMPLE_VALUES, **overrides}
    skip = overrides.get("_skip") or ()  # 显式不参与示例的参数（互斥组，如 n vs begin/end）
    parts: list[str] = []
    if any(p.name == "symbol" for p in params):
        parts.append(overrides.get("_symbol") or SYMBOL_EXAMPLES.get(ns, '"600519"'))
    for p in params:
        if p.name == "symbol" or p.name in skip:
            continue
        if p.name in values:
            parts.append(f"{p.name}={values[p.name]}")
        elif p.required:
            parts.append(f"{p.name}=…")
    return f"cli.{ns}.{method}({', '.join(parts)})"


def underlying_fn(underlying: str) -> str | None:
    """FRIENDLY_INDEX 底层列 → 可回溯的目录函数名；不可映射（$CODE eval 等）返回 None。"""
    s = underlying.split("[")[0].strip()
    return s if re.fullmatch(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*", s) else None


# 友好层包装返回单个对象（底层是数组，取首行/None）；文档/OpenAPI 不能沿用数组 shape。
SINGLE_OBJECT_METHODS = {
    ("kline", "last"),
    ("moneyflow", "last"),
    ("dividend", "last"),
}


def return_shape_for(catalog: object, ns: str, method: str, underlying: str) -> dict | None:
    """核心接口的返回 shape：目录 shape + 单对象包装修正。"""
    fn_key = underlying_fn(underlying)
    if not fn_key:
        return None
    try:
        shape = catalog.function(fn_key).get("returns_shape")  # type: ignore[attr-defined]
    except Exception:
        return None
    if (ns, method) in SINGLE_OBJECT_METHODS and shape and shape.get("kind") == "array":
        items = shape.get("items") or {}
        return {
            "kind": "object",
            "cn": f"{items.get('cn') or '结果'} 或 None（无数据）",
            "fields": list(items.get("fields") or []),
        }
    return shape


# 上游 inventory 的字段中文名滞后于 SDK 换算：SDK 已把「手」×100 成「股」、
# 「亿」×1e8 成「元」，但字段 cn 仍写原生口径。文档与 openapi 统一在此归一，
# 避免 docs/API.md 顶部「volume=股、金额=元」与输出字段表 / schema 自相矛盾。
FIELD_CN_UNIT_FIX = {"量(手)": "量(股)", "市值亿": "市值(元)"}


def field_cn(f: dict) -> str:
    """字段中文名（按 SDK 换算后口径归一）。"""
    cn = f.get("cn", "") or ""
    return FIELD_CN_UNIT_FIX.get(cn, cn)


def shape_to_schema(shape: dict | None) -> dict:
    """目录 returns_shape → JSON schema（OpenAPI 3.1 兼容）。"""
    if not shape:
        return {}
    out: dict = {}
    if shape.get("cn"):
        out["description"] = shape["cn"]
    kind = shape.get("kind")
    if kind == "array":
        out["type"] = "array"
        items = shape.get("items") or {}
        if items.get("fields"):
            out["items"] = _fields_object(items["fields"])
        elif items.get("type") in SHAPE_TYPE:
            out["items"] = {"type": SHAPE_TYPE[items["type"]]}
        return out
    if kind in ("object", "map") and shape.get("fields"):
        # map=XS MAP 返回（inventory TYPE_MAP 的 MAP→object 在字段层，shape.kind
        # 保留上游原词）——4.17.0 statements.ops 首次让 map 形走 OpenAPI 路径实证
        out.update(_fields_object(shape["fields"]))
    return out


def _fields_object(fields: list[dict]) -> dict:
    props = {}
    for f in fields:
        t = SHAPE_TYPE.get(f.get("type", "any"))
        prop: dict = {"type": t} if t else {}
        cn = field_cn(f)
        if cn:
            prop["description"] = cn
        props[f["name"]] = prop
    return {"type": "object", "properties": props}
