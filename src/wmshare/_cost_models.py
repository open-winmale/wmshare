"""EC 成本模型：estimate_cost 的模型本体（自 client.py 拆出）。

拆出理由：单函数 954 行 / 38 个顶层分支，与传输层混在一起无法 review。
本模块只做「接口名 → EC 区间」的纯函数映射，不取数、不发请求；
分支按域切成 pre / anchor / chain1..5 五段，逐字保留原分支与实测注记，
顺序与首匹配语义不变（tests/test_cost_models_golden.py 做逐键差分守护）。
"""
from __future__ import annotations

import datetime as _dt
from typing import Any

# 达到此票数的清单视为「准全市场」：批量原生调用改传空数组（服务端全市场
# 一次投影 + 客户端过滤），避免数组字面量按 AST 逐元素计费。
# 阈值与服务端对齐（2026-11-18）：上游 snapshot_batch 对去重 ≥2000 的清单
# 本来就走全市场无过滤扫描（5,693 行 ≈14.8 万 EC，与空参捷径冷启动同价），
# 而空参捷径按自然日 memo（复跑 ≈28 EC）——SDK 阈值高于服务端只会白白错过复跑折扣。
NATIVE_FULL_MARKET_MIN = 2000

# ---- EC 成本模型（2.0：计费透明度前置）----
# 系数来自仓库内记录的 live 实测（GUIDE §配额实测 / CHANGELOG / examples/17），
# 是「区间估算」不是承诺——实际消耗以 meta.metering 回传为准。
EC_PER_ROW = (60, 75)                 # 行数驱动类接口（K 线/资金流/分红列表）每行 EC
# moneyflow 服务端单次行数上限（script sys/moneyflow store_limit，2026-11-24 起）。
# 2026-11-16 实证 limit=10000 全历史单笔 5.15M EC（fmt_maps 规范化放大），服务端
# 对超限显式拒绝并携带引导文案；本常量供门面预检与 estimate_cost 对齐口径。
MONEYFLOW_SERVER_CAP = 500
# kline/bonus/cbond 服务端单次上限（script 同族治理，2026-11-24 起）。
# kline 实测 EC 线性 ≈67 EC/行（500→33,741 / 1000→67,241 / 2000→134,241）；
# 内核 store.query 硬顶 10000 行且超过静默半量，故服务端显式拒绝、门面预检引导
# 改用 begin/end 区间锚点分页（计费≈区间行数）。
KLINE_SERVER_CAP = 1000
BONUS_SERVER_CAP = 500
CBOND_KLINE_CAP = 1000
CBOND_QUERY_CAP = 500
EC_SCREENER_BASE = (70, 1_000)        # 轻列条件选股
EC_SCREENER_HEAVY = (40_000, 60_000)  # 重列（TTM 同比/年化族）
EC_SCREENER_COLD_NOTE = ("fields 引用未物化重列时有一次全市场物化成本，"
                         "实测可达 60 万 EC——先用轻列跑通，重列二次查询")
EC_HEAVY_SCREENER_TOKENS = ("NPTS_TTM_YOY", "NPTS_AR_", "TR_AR_", "DPPR_TTM_YOY")


def _days_between(begin: Any, end: Any) -> int:
    try:
        b = _dt.date.fromisoformat(str(begin)[:10])
        e = _dt.date.fromisoformat(str(end)[:10])
        return (e - b).days
    except ValueError:
        return 365


# 友好门面名 → 目录实测成本模型名映射（确保用户传 cli.cost_estimate("us_macro.points")
# 与传底层目录名 "fred.points_asc" 得到完全一致的实测档位，不再返 None）。
_COST_FRIENDLY_ALIASES: dict[str, str] = {
    "dividend.history": "bonus.query_list",
    "dividend.last": "bonus.query_last",
    "equity.buyback_snapshot": "buyback.snapshot",
    "fx.bars": "fx.query_bars",
    "index.trend": "indices.trend",
    "kline.last": "kline.query_last",
    "kline.live": "kline.query_last_live",
    "kline.batch_live": "kline.query_last_live_many",
    "macro.reserves": "reserve.list",
    "macro.reserves_asof": "reserve.asof",
    "macro.reserves_history": "reserve.query",
    "indicator.history": "metric.history",
    "moneyflow.live": "moneyflow.query_last_live",
    "notice.categories": "notice.type_keys",
    "notice.category_regex": "notice.type_regex",
    "us_macro.points": "fred.points_asc",
    "us_macro.search": "fred.search",
    "us_macro.series_meta": "fred.series_meta",
    "us_macro.topics": "fred.topics",
}

#: 实拍样本回填档（4.36.0 质量债清偿批）：口径 = docs/api_pack_samples.json 里
#: 该接口**真实拍摄**的 `ec` 字段——即生产 metering.ec_cost，不是估算值。取档
#: 规则：点值 ×[0.7, 1.6] 覆盖取样波动（同一接口不同标的/窗口的实测分布），
#: 实测点恒落在区间内，tests/test_cost_models_coverage.py 逐条断言。
#: 表结构：name -> (实测 EC, ec_lo, ec_hi, 拍摄日, 样本 kwargs)
#: 用途：销掉「新接口成本黑箱」存量账——2026-12-04 冻结 115 个核心面 + 24 个
#: 组合面（COMPOSITE_METHODS 此前完全不进棘轮，18 面零模型）。
_SAMPLE_TIERS: dict[str, tuple[float, int, int, str, str]] = {
    "calendar.is_open": (103.0, 72, 164, "2026-12-05", "{'date': '2026-01-05'}"),
    "calendar.next": (363.0, 254, 580, "2026-12-05", "{'date': '2026-01-30', 'n': 3}"),
    "cbond.article": (36.0, 25, 57, "2026-12-05", "{'payload': '<cbond.daily() 产出>'}"),
    "cbond.bars": (285.0, 199, 456, "2026-12-05", "{'symbol': '123291', 'n': 30}"),
    "cbond.call_hits": (5103.0, 3572, 8164, "2026-12-05", "{'symbol': '113050', 'trig': 130.0}"),
    "cbond.daily": (36.0, 25, 57, "2026-12-09", "{'top_n': 10}"),
    "cbond.figures": (36.0, 25, 57, "2026-12-05", "{'payload': '<cbond.daily() 产出>', 'out_dir': '/var/folders/fn/lh4g3t353lg875kwd1hh5dj80000gn/T/wmshare-figures-qin86uzs'}"),
    "cbond.kline_window": (285.0, 199, 456, "2026-12-05", "{'symbol': '123291', 'n': 30}"),
    "cbond.latest_quotes": (246.0, 172, 393, "2026-12-05", "{}"),
    "cbond.of_stock": (6444.0, 4510, 10310, "2026-12-05", "{'symbol': '300181'}"),
    "cbond.report": (36.0, 25, 57, "2026-12-09", "{'top_n': 10}"),
    "cbond.universe_codes": (31266.0, 21886, 50025, "2026-12-05", "{}"),
    # 别名目标（_COST_FRIENDLY_ALIASES 先把门面名归一成目录名，表按目录名命中）；
    # 实测值取自对应门面名的实拍样本（kline.last 95 / kline.live 92 /
    # kline.batch_live 157 / moneyflow.live 120 / dividend.last 109）。
    "kline.query_last": (95.0, 66, 152, "2026-12-05", "{'symbol': '600519'}"),
    "kline.query_last_live": (92.0, 64, 147, "2026-12-05", "{'symbol': '600519'}"),
    "kline.query_last_live_many": (157.0, 109, 251, "2026-12-05", "{'symbols': ['600519', '000001']}"),
    "moneyflow.query_last_live": (120.0, 84, 192, "2026-12-05", "{'symbol': '600519'}"),
    "bonus.query_last": (109.0, 76, 174, "2026-12-05", "{'symbol': '600519'}"),
    "dividend.dps": (8327.0, 5828, 13323, "2026-12-05", "{'symbol': '600519'}"),
    "dividend.last": (109.0, 76, 174, "2026-12-05", "{'symbol': '600519'}"),
    "dividend.payout_ttm": (24.0, 16, 38, "2026-12-05", "{'symbol': '600519'}"),
    "dividend.screen_high_yield": (219.0, 153, 350, "2026-12-05", "{'symbol': '600519'}"),
    "dividend.screen_quality": (624.0, 436, 998, "2026-12-05", "{'symbol': '600519'}"),
    "dividend.screen_undervalued_yield": (478.0, 334, 764, "2026-12-05", "{'symbol': '600519'}"),
    # 2026-12-18 重拍 5,699 EC：12-17 窗口回显批后 composite 增读（limit 10000 全窗），
    # 旧档 856（2026-12-05）不再代表现口径
    "dividend.window_stats": (5699.0, 3989, 7980, "2026-12-18", "{'symbol': '600519', 'window': '3m'}"),
    "dividend.yield_ttm": (23.0, 16, 36, "2026-12-05", "{'symbol': '600519'}"),
    "equity.query_buyback_detail": (204.0, 142, 326, "2026-12-05", "{'symbol': '000002'}"),
    "equity.query_buyback_plan": (166.0, 116, 265, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "equity.query_capital_change": (99.0, 69, 158, "2026-12-08", "{'symbol': '600519'}"),
    "equity.query_capital_change_at": (101.0, 70, 161, "2026-12-08", "{'symbol': '000002', 'annual': 2025, 'sampling': 'Q4'}"),
    "equity.query_concert": (327.0, 228, 523, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "equity.query_exec_change": (179.0, 125, 286, "2026-12-05", "{'symbol': '600519'}"),
    "equity.query_exec_change_at": (37.0, 25, 59, "2026-12-05", "{'symbol': '600519', 'annual': 2024, 'sampling': 'Q4'}"),
    "equity.query_executives": (171.0, 119, 273, "2026-12-08", "{'symbol': '600519'}"),
    "equity.query_guarantee": (179.0, 125, 286, "2026-12-05", "{'symbol': '600900', 'limit': 10}"),
    "equity.query_hgt": (412.0, 288, 659, "2026-12-08", "{'symbol': '600519', 'limit': 10}"),
    "equity.query_holder10": (146.0, 102, 233, "2026-12-05", "{'symbol': '600519'}"),
    "equity.query_holdernum": (128.0, 89, 204, "2026-12-05", "{'symbol': '600519'}"),
    "equity.query_institution_detail": (207.0, 144, 331, "2026-12-11", "{'symbol': '600900', 'limit': 40}"),
    "equity.query_institution_summary": (155.0, 108, 248, "2026-12-05", "{'symbol': '600519', 'limit': 3}"),
    "equity.query_litigation": (179.0, 125, 286, "2026-12-05", "{'symbol': '000002', 'limit': 10}"),
    "equity.query_national_team": (72.0, 50, 115, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "equity.query_pledge_detail": (466.0, 326, 745, "2026-12-05", "{'symbol': '600031', 'limit': 10}"),
    "equity.query_pledge_industry": (331.0, 231, 529, "2026-12-05", "{'limit': 10}"),
    "equity.query_pledge_market": (331.0, 231, 529, "2026-12-05", "{'limit': 10}"),
    "equity.query_pledge_org": (154.0, 107, 246, "2026-12-05", "{'limit': 10}"),
    # R9（2026-12-26 校准）：档位实测样本是无质押空集票（600519 仅 7 笔质押），
    # 实拍 155~203 EC。有质押记录的票按底层记录量扫描，量级不同（12-26 实测
    # 20 票批量 ≈5,9xx EC/票量级，受缓存命中/失效浮动）——区间上界放宽到覆盖
    # 有记录票量级，estimate 为量级参考，实付以 meta.metering 为准。
    "equity.query_pledge_summary": (155.0, 108, 9500, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "equity.query_related_trade": (155.0, 108, 248, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "equity.query_release": (179.0, 125, 286, "2026-12-05", "{'symbol': '000333', 'limit': 10}"),
    "equity.query_reorg": (327.0, 228, 523, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "equity.query_violation": (155.0, 108, 248, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "estimates.query_forecast": (152.0, 106, 243, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "estimates.query_forecast_detail": (152.0, 106, 243, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "estimates.query_rating": (180.0, 125, 288, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "etf.asset": (1246.0, 872, 1993, "2026-12-09", "{'symbol': '510300'}"),
    "etf.card": (1968.0, 1377, 3148, "2026-12-09", "{'symbol': '510300'}"),
    "etf.div": (1232.0, 862, 1971, "2026-12-09", "{'symbol': '510300'}"),
    "etf.nav": (1321.0, 924, 2113, "2026-12-09", "{'symbol': '510300'}"),
    "etf.portfolio": (1236.0, 865, 1977, "2026-12-09", "{'symbol': '510300'}"),
    "etf.premium": (1366.0, 956, 2185, "2026-12-09", "{'symbol': '510300'}"),
    "etf.profile": (1299.0, 909, 2078, "2026-12-09", "{'symbol': '510300'}"),
    "etf.rank": (1250.0, 875, 2000, "2026-12-09", "{'symbol': '510300', 'limit': 10}"),
    "etf.share": (1230.0, 861, 1968, "2026-12-09", "{'symbol': '510300'}"),
    "filings.latest": (306.0, 214, 489, "2026-12-05", "{'symbol': '600519', 'kind': 'annual'}"),
    "filings.list": (1520.0, 1064, 2432, "2026-12-05", "{'symbol': '600519', 'kind': 'annual', 'limit': 10}"),
    "forecast.disclosure_history": (384.0, 268, 614, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "forecast.next_disclosure": (454.0, 317, 726, "2026-12-05", "{'symbol': '600519'}"),
    "forecast.yjkb": (661.0, 462, 1057, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "forecast.yjkb_latest": (276.0, 193, 441, "2026-12-05", "{'symbol': '600519'}"),
    "forecast.yjyg": (172.0, 120, 275, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "forecast.yjyg_latest": (330.0, 230, 528, "2026-12-05", "{'symbol': '600519'}"),
    "gold.bars": (3117.0, 2181, 4987, "2026-12-05", "{'symbol': 'Au99.99', 'n': 30}"),
    "gold.query_bars": (1176.0, 823, 1881, "2026-12-05", "{'symbol': 'Au99.99', 'begin': '2026-01-01', 'end': '2026-03-31', 'limit': 10}"),
    "gold.symbols": (64.0, 44, 102, "2026-12-05", "{}"),
    "index.keys": (25.0, 17, 40, "2026-12-05", "{}"),
    "index.members": (6304.0, 4412, 10086, "2026-12-05", "{'key': 'index.hs300', 'top_n': 10}"),
    "index.universe_keys": (15.0, 10, 24, "2026-12-05", "{}"),
    # 2026-12-31 T3 total_mv 扩键后实测（index.valuation 与 indices.valuation 同一上游，
    # 成本一致；旧 411-657 为扩键前口径已过期）：暖（300s 回退 memo/sticky 命中）≈15.8K、
    # 冷（非常见键/缓存 miss，SUMS($MV) 逐成员帧聚合 12 点）≈135.4K——常见键由
    # cron 暖缓存（3×日）覆盖，冷档仅非常见键首次命中。
    "index.valuation": (15771.0, 15771, 135374, "2026-12-31", "{'key': 'index.hs300', 'points': 12}"),
    "index.weights": (11095.0, 7766, 17752, "2026-12-05", "{'key': 'index.hs300', 'top_n': 10}"),
    "indices.valuation": (15771.0, 15771, 135374, "2026-12-31", "{'key': 'index.hs300', 'points': 12}"),
    "indicator.basic": (43.0, 30, 68, "2026-12-05", "{'symbol': '600519'}"),
    "indicator.financials": (28.0, 19, 44, "2026-12-05", "{'symbol': '600519'}"),
    "indicator.get": (13.0, 9, 20, "2026-12-05", "{'symbol': '600519', 'code': '$PE_TTM_LAST'}"),
    "indicator.metrics": (20.0, 14, 32, "2026-12-05", "{'symbol': '600519', 'codes': ['$PE_TTM_LAST', '$ROE_TTM_LAST']}"),
    "info.profile": (75.0, 52, 120, "2026-12-05", "{'symbol': '600519'}"),
    "intl.issue_info": (31.0, 21, 49, "2026-12-05", "{'symbol': '00700'}"),
    "intl.hk_hold": (979.0, 685, 1566, "2026-12-12", "{'symbol': '00700', 'limit': 20}"),
    "rptdom.statement_periods": (1504.0, 1053, 2406, "2026-12-12", "{'sym': '600519', 'domain': 'fin.income_statement'}"),
    "intl.query_ccass": (1124.0, 786, 1798, "2026-12-05", "{'symbol': '00700', 'limit': 10}"),
    "intl.query_org_rating": (407.0, 284, 651, "2026-12-05", "{'symbol': '00700', 'limit': 10}"),
    "intl.query_profit_forecast": (598.0, 418, 956, "2026-12-05", "{'symbol': '00700', 'limit': 10}"),
    "intl.query_shareholders": (1760.0, 1232, 2816, "2026-12-05", "{'symbol': '00700', 'limit': 10}"),
    "kline.adj_factor": (232.0, 162, 371, "2026-12-05", "{'symbol': '600519', 'n': 30, 'begin': '2026-01-01', 'end': '2026-03-31'}"),
    "kline.batch_live": (157.0, 109, 251, "2026-12-05", "{'symbols': ['600519', '000001']}"),
    "kline.is_etf": (80.0, 56, 128, "2026-12-05", "{'symbol': '600519'}"),
    "kline.last": (95.0, 66, 152, "2026-12-05", "{'symbol': '600519'}"),
    "kline.live": (92.0, 64, 147, "2026-12-05", "{'symbol': '600519'}"),
    "macro.asof": (105.0, 73, 168, "2026-12-05", "{'code': '$CPI'}"),
    "macro.avc_monthly": (32.0, 22, 51, "2026-12-05", "{'category': '消费级摄像头', 'field': 'volume'}"),
    "macro.bond_curve": (36.0, 25, 57, "2026-12-05", "{'curve_name': '中债国债收益率曲线', 'tenor': '10年'}"),
    "macro.chinaiol_monthly": (86.0, 60, 137, "2026-12-05", "{'category': '洗衣机', 'field': 'volume'}"),
    "macro.cpca_top": (36.0, 25, 57, "2026-12-05", "{'manufacturer': '比亚迪汽车', 'field': 'wholesale'}"),
    "macro.nev_monthly": (91.0, 63, 145, "2026-12-05", "{'brand': '零跑', 'field': 'sales'}"),
    "macro.nev_weekly": (86.0, 60, 137, "2026-12-05", "{'brand': '零跑', 'field': 'sales'}"),
    "macro.phone_share": (67.0, 46, 107, "2026-12-05", "{'brand': '小米', 'field': 'share'}"),
    "macro.query": (499.0, 349, 798, "2026-12-09", "{'code': '$CPI', 'n': 6}"),
    "macro.sampling_of": (94.0, 65, 150, "2026-12-05", "{'code': '$GDP'}"),
    "macro.spots": (201.0, 140, 321, "2026-12-05", "{'code': '$GDP', 'n': 4}"),
    "margin.query": (156.0, 109, 249, "2026-12-05", "{'symbol': '600519', 'limit': 10}"),
    "moneyflow.board": (20.0, 14, 32, "2026-12-05", "{}"),
    "moneyflow.live": (120.0, 84, 192, "2026-12-05", "{'symbol': '600519'}"),
    "notice.by_category": (448.0, 313, 716, "2026-12-05", "{'category': '回购', 'window': '3m', 'limit': 10}"),
    "notice.find": (354.0, 247, 566, "2026-12-05", "{'symbol': '600519', 'begin': '2026-01-01', 'end': '2026-03-31', 'keyword': '回购', 'limit': 10}"),
    "notice.has_buyback": (280.0, 196, 448, "2026-12-05", "{'symbol': '600519', 'window': '3m'}"),
    "notice.has_reduction": (280.0, 196, 448, "2026-12-05", "{'symbol': '600519', 'window': '3m'}"),
    "notice.list": (1395.0, 976, 2232, "2026-12-05", "{'symbol': '600519', 'window': '6m', 'keyword': '', 'limit': 10}"),
    "notice.on_date": (265.0, 185, 424, "2026-12-05", "{'date': '2026-06-30', 'keyword': '回购', 'limit': 10}"),
    "notice.read_text": (661.0, 462, 1057, "2026-12-05", "{'symbol': '600519', 'date': '2026-10-31'}"),
    "notice.recent": (434.0, 303, 694, "2026-12-05", "{'window': '3m', 'keyword': '回购', 'limit': 10}"),
    "screener.index_breadth_bin_industries": (139568.0, 97697, 223308, "2026-12-05", "{}"),
    "screener.index_breadth_bins": (134091.0, 93863, 214545, "2026-12-05", "{}"),
    "screener.index_breadth_summary": (5850.0, 4094, 9360, "2026-12-05", "{}"),
    "screener.index_top_movers": (453.0, 317, 724, "2026-12-05", "{'limit': 10, 'desc': True}"),
    "screener.screen_above_ma20": (84.0, 58, 134, "2026-12-05", "{'symbol': '600519'}"),
    "screener.screen_breakout_ma20": (151.0, 105, 241, "2026-12-05", "{'symbol': '600519'}"),
    "screener.screen_limit_down": (42.0, 29, 67, "2026-12-05", "{'symbol': '600519'}"),
    "screener.screen_limit_up": (42.0, 29, 67, "2026-12-05", "{'symbol': '600519'}"),
    "screener.screen_ma60_up": (53.0, 37, 84, "2026-12-05", "{'symbol': '600519'}"),
    "screener.screen_momentum_20d": (52.0, 36, 83, "2026-12-05", "{'symbol': '600519', 'min_chg': 0.1}"),
    "screener.screen_pullback_20d": (53.0, 37, 84, "2026-12-05", "{'symbol': '600519', 'min_chg': -0.1}"),
    "screener.screen_volume_spike": (60.0, 42, 96, "2026-12-05", "{'symbol': '600519', 'min_ratio': 1.5}"),
    "segments.coverage": (324.0, 226, 518, "2026-12-05", "{'symbol': '600519'}"),
    "segments.periods": (50.0, 35, 80, "2026-12-05", "{'symbol': '600519'}"),
    "segments.snapshot": (1519.0, 1063, 2430, "2026-12-05", "{'symbol': '600519'}"),
    "statements.audit": (795.0, 556, 1272, "2026-12-05", "{'symbol': '600519'}"),
    "statements.balance": (8176.0, 5723, 13081, "2026-12-05", "{'symbol': '600519', 'years': 3}"),
    "statements.cashflow": (8193.0, 5735, 13108, "2026-12-05", "{'symbol': '600519', 'years': 3}"),
    "statements.income": (12653.0, 8857, 20244, "2026-12-05", "{'symbol': '600519', 'years': 3}"),
    "statements.indicators": (7525.0, 5267, 12040, "2026-12-05", "{'symbol': '600519', 'years': 3}"),
    "stocks.industries": (98.0, 68, 156, "2026-12-05", "{}"),
    "stocks.industry_members": (2790.0, 1952, 4464, "2026-12-05", "{'industry': '银行', 'top_n': 10}"),
    "stocks.list": (109.0, 76, 174, "2026-12-05", "{}"),
}



def _cost_pre_rows(name: str, p: dict[str, Any], out: dict[str, Any]) -> bool:
    """rows 计算之前的分支（高耗实测档 + 参数无关档）。命中返回 True。"""
    # macro.query / macro.spots 必须在 _SAMPLE_TIERS 之前拦：两族成本**随 n 线性**
    # 且单价差 27 倍（2026-12-31 三档实测），固定档会把「放开期数上限」后的成本
    # 低估到 1/27。样本参数都是小 n（query n=6 / spots n=4），线性项在外面看不到。
    #   实测（$CCTD_SPOT 日频，单次、无 memo 命中，复跑同价）：
    #     query  48→1,606 / 500→13,810 / 1,834→49,828  ⇒ 310 + 27.0×n
    #     spots  48→  227 / 500→  679 / 1,834→ 2,013  ⇒ 179 +  1.0×n
    #   query 的 27 EC/期是**逐行 EXPR(_metric) 求值**，spots 只有 listbs(≈1 EC/期)。
    #   月频同构：$CPI n=6→496 / n=100→2,940 / n=213→5,878（300 + 27×n）。
    if name in ("macro.query", "macro.spots"):
        try:
            _n = int(p.get("n") or (6 if name == "macro.query" else 4))
        except (TypeError, ValueError):
            _n = 6 if name == "macro.query" else 4
        _n = max(1, _n)
        if name == "macro.query":
            _ec, _base, _per = 310 + 27.0 * _n, 310, 27.0
            _daily_warn = (
                "；**日频码按此价**——放开期数上限后 n=1834 实付 49,828 EC，"
                "取数前先确认真的需要全史" if _n >= 200 else "")
        else:
            _ec, _base, _per = 179 + 1.0 * _n, 179, 1.0
            _daily_warn = ""
        out.update(ec_lo=int(_ec * 0.7), ec_hi=int(_ec * 1.6), model="measured",
                   note=(f"随 n 线性（2026-12-31 三档 live 实测）："
                         f"≈{_base} + {_per:g}×n = {_ec:,.0f} EC（n={_n}）{_daily_warn}"))
        return True
    tier = _SAMPLE_TIERS.get(name)
    if tier is not None:
        ec, lo, hi, day, sample_kw = tier
        out.update(ec_lo=lo, ec_hi=hi, model="measured",
                   note=f"实拍样本档（{day}，样本参数 {sample_kw}）：本次实付 {ec:,.0f} EC 为"
                        f"生产计费真值，区间按取样波动 ×[0.7, 1.6] 展开；参数放大（多票/"
                        f"更长窗口）按线性外推，以 cli.last_ec_cost 实测为准")
        return True
    if name == "calendar.days":
        out.update(ec_lo=40, ec_hi=200, model="measured",
                   note="交易日历区间点查（2026-12-03 实测 ≈50~150 EC，热缓存恒低）")
        return True
    if name in ("workout.board", "workout.query"):
        out.update(ec_lo=1_100, ec_hi=80_000, model="measured",
                   note="全市场要约事件表：当日冷首查 ≈75,000 EC，复跑走 m_workout_open:v1 "
                        "memo 仅 ≈1,150 EC（2026-12-03 实测 board 1,128 / query 1,151）")
        return True
    if name == "statements.notes_index":
        out.update(ec_lo=200_000, ec_hi=350_000, model="measured",
                   note="红线高耗：全量年报附注索引扫描 ≈29.5 万 EC（2026-12-09 "
                        "三次跨调用实测均 294,885 / 2026-12-03 294,951，单次即超 MCP "
                        "默认预算帽）；上游 memo 声称 12h 热路径但跨调用实测未命中"
                        "（待上游核查），勿按热路径做预算，按需调用勿循环")
        return True
    if name == "cbond.board":
        out.update(ec_lo=50_000, ec_hi=80_000, model="measured",
                   note="全市场可转债面板（2026-12-03 实测 64,403 EC，按日更新一次取全量）")
        return True
    if name == "option.chain" and not p.get("date"):
        out.update(ec_lo=50_000, ec_hi=1_000_000, model="measured",
                   note="未传 date 时可能触发大窗全链扫描（2026-12-03 实测触 1,000,000 EC 封顶）；"
                        "强烈建议显式传近期 date=YYYY-MM-DD")
        return True
    # 2026-12-04 实测档（2026-12-02~04 新增面，来自 api_pack 实拍与直呼 probe 的
    # metering 计费；单点实测标区间两端同值，参数变化按比例外推仅供参考）：
    if name == "intl.query_filings":
        out.update(ec_lo=700, ec_hi=1_500, model="measured",
                   note="EDGAR 申报清单（2026-12-03 实拍 730 EC @limit=20；随 limit 线性增长）")
        return True
    if name == "intl.query_filings_recent":
        out.update(ec_lo=1_000, ec_hi=2_000, model="measured",
                   note="全市场近期申报日窗发现链（2026-12-03 实拍 1,228 EC @limit=10）")
        return True
    if name == "intl.filing_forms":
        out.update(ec_lo=4, ec_hi=8, model="measured",
                   note="恒 18 类静态枚举（2026-12-03 实拍 4 EC）")
        return True
    if name == "intl.filing_doc":
        out.update(ec_lo=50, ec_hi=200, model="measured",
                   note="单条申报归档 document 读面（2026-12-19 实测命中 141 EC/未命中 54 EC）")
        return True
    if name == "intl.holdings13f_roster":
        out.update(ec_lo=500, ec_hi=600, model="measured",
                   note="13F 名单制 8 位投资者（2026-12-03 实拍 524 EC）")
        return True
    if name == "intl.holdings13f_holdings":
        out.update(ec_lo=70, ec_hi=120, model="measured",
                   note="单机构单季账本（2026-12-03 实拍 75 EC @period 缺省最新季）")
        return True
    if name == "intl.holdings13f_holders":
        out.update(ec_lo=5_000, ec_hi=6_500, model="measured",
                   note="单标的持牌机构反查（2026-12-03 实拍 5,755 EC @AAPL；热度越高越贵）")
        return True
    if name == "estimates.query_reports":
        rt = str((p or {}).get("report_type") or "stock").lower()
        if rt == "industry":
            out.update(ec_lo=30, ec_hi=80, model="measured",
                       note="行业研报（2026-12-04 生产实测 42 EC @行业码 481 limit≤5）")
        elif rt in ("strategy", "macro"):
            out.update(ec_lo=30, ec_hi=80, model="measured",
                       note="策略/宏观研报 global 桶（2026-12-04 生产实测 42 EC @limit≤5）")
        else:
            out.update(ec_lo=50, ec_hi=150, model="measured",
                       note="个股研报（2026-12-04 生产实测 68~91 EC @limit≤5；随 limit 微增）")
        return True
    if name == "intl.query_profit_forecast_detail":
        out.update(ec_lo=2_500, ec_hi=3_200, model="measured",
                   note="港股逐券商盈利预测明细（2026-12-03 实拍 2,813 EC @00700 limit=20）")
        return True
    if name in ("intl.query_hk_sellshort", "intl.query_us_short_interest",
                "intl.query_sellshort"):
        out.update(ec_lo=1_400, ec_hi=3_700, model="measured",
                   note="港美沽空窄表（2026-12-04 实测 HK 3,619 / US 1,403 EC @limit=20；"
                        "合并面按行内市场分发同档）")
        return True
    if name == "intl.query_delisted":
        out.update(ec_lo=350, ec_hi=280_000, model="measured",
                   note="退市池清单（2026-12-04 直呼 probe 实测：小 limit 浏览 336~436 冷/"
                        "≈54 热；limit=500 常用类 EQ ≈23,000；稀有类×大 limit 冷全扫"
                        " 22,717 行 ≈277,000——12h 结果缓存内仅付一次，稀有类建议"
                        "配 prefix 限定扫描段")
        return True
    if name == "intl.query_etf_list":
        out.update(ec_lo=350, ec_hi=60_000, model="measured",
                   note="ETF 现役清单（2026-12-04 直呼 probe 实测：小 limit 592 冷/"
                        "≈63 热；limit=500 全扫 4,702 行 ≈28,000；12h 结果缓存）")
        return True
    if name == "equity.query_release_batches":
        out.update(ec_lo=150, ec_hi=250, model="measured",
                   note="解禁批次厚口径（2026-12-03 实拍 181 EC @001389 limit=40）")
        return True
    if name == "equity.query_release_holders":
        out.update(ec_lo=50, ec_hi=150, model="measured",
                   note="历史解禁前 N 大（2026-12-03 实拍 55 EC @300910 limit=40）")
        return True
    if name == "cbond.terms":
        out.update(ec_lo=350, ec_hi=500, model="measured",
                   note="转债条款档案（2026-12-03 实拍 403 EC）")
        return True
    if name == "cbond.counts":
        out.update(ec_lo=5_000, ec_hi=8_000, model="measured",
                   note="强赎/下修/回售计数需读正股窗口序列（2026-12-03 实拍 6,451 EC）")
        return True
    if name == "cbond.history":
        out.update(ec_lo=250_000, ec_hi=400_000, model="measured",
                   note="红线高耗：近 N 日历史逐日快照+债 K 合成（2026-12-03 实拍 376,223 EC "
                        "@n=60；N 越大越贵，单次近 MCP 预算帽，勿循环调用）")
        return True
    if name == "text.cctv_daily":
        out.update(ec_lo=65, ec_hi=1_600, model="measured",
                   note="单日联播条目（2026-12-08 深回补 3.6k 信封后 live 复测：memo 命中 65、"
                        "诚实空 96、冷首查 821~1,517 EC——点查成本随 raw 信封集规模线性增长，"
                        "未建 result.data.date 索引（建索引=v2 候选）；memo 720h 按日缓存）")
        return True
    if name == "text.irm_qa":
        out.update(ec_lo=30, ec_hi=29_000, model="measured",
                   note="互动易问答元数据（2026-12-07 live 实测：memo 热 ≈30~32 EC；冷看形态——"
                        "date 空=最新 N 条走最近 200 信封窗 ≈18,000；date 指定日走信封点查但"
                        "命中全库回补大信封 22,800~28,900；按 (date,limit) memo 1h。"
                        "冷高耗根因=信封携带问答全文，读面剥离发生在展平后；"
                        "回补信封按月分片为 v2 候选）")
        return True
    if name == "text.flash_latest":
        out.update(ec_lo=30, ec_hi=16_000, model="measured",
                   note="7x24 快讯最新流（2026-12-07 live 实测：memo 热 ≈29~30 EC；冷 ≈13,600~"
                        "15,400——双腿最近 3 信封全文展平；memo 10m。返回行数受最近 ≈15 分钟"
                        "窗口约束，limit>50 不增加扫描深度）")
        return True
    if name == "cbond.market":
        out.update(ec_lo=100_000, ec_hi=130_000, model="measured",
                   note="全市场转债截面（2026-12-03 实拍 118,206 EC，按日更新一次取全量）")
        return True
    if name in ("cbond.holders", "cbond.latest_share"):
        out.update(ec_lo=250, ec_hi=350, model="measured",
                   note="转债持有人/转股结果单债点查（2026-12-03 实拍 284 EC；"
                        "查无披露返空对象照常计费）")
        return True
    if name == "moneyflow.snapshot":
        out.update(ec_lo=120, ec_hi=180, model="measured",
                   note="单票资金流快照 16 字段（2026-12-03 实拍 141 EC）")
        return True
    if name in ("dividend.snapshot", "bonus.snapshot"):
        out.update(ec_lo=170, ec_hi=2200, model="measured",
                   note="单票股息 MAP 快照 19 字段：memo 热 173~278 EC、"
                        "首算冷 ≈2,155 EC（2026-12-04 live，600519/000001；"
                        "按票缓存，逐票循环按票数线性）")
        return True
    if name == "valuation.ev_bridge":
        out.update(ec_lo=450, ec_hi=900, model="measured",
                   note="单票 EV 桥快照 13 字段：2026-12-30 live 600519/AAPL/00700 "
                        "= 498/578/599 EC（memo 热）；冷算或财报季驱动指标链重锚 "
                        "时上浮（地板留 450 防缓存命中档虚标，防坑 9）")
        return True
    if name in ("board.highlow", "board.highlow_page"):
        out.update(ec_lo=1_500, ec_hi=8_000, model="measured",
                   note="盘口异动新高/新低截面单页（20/60/90/240 日窗口；2026-12-04 live 实测 "
                        "1,932 EC @hi60 size=20；查询路径零 memo 恒价，"
                        "成本随 size 缓增 ≈60 EC/行，全量翻页按页数乘）")
        return True
    return False


def _cost_rows_anchor(name: str, p: dict[str, Any], out: dict[str, Any], *,
                       rows: int | None, native_batch_min: int) -> bool:
    """rows 计算之后、巨型 chain 之前的锚点/行数档。命中返回 True。"""
    if name == "kline.at_anchor":
        # 锚点日前 K 线单页直读（2026-12-04 live 实测，600519）：冷读 ≈48 EC/根
        # 线性（120 根 5,795 EC、5 根 253 EC），memo 热 ≈238/页（eval 网关底价，
        # 与 anchor_page 家族口径一致）。区间全史勿逐页手撸：
        # cli.kline.bars(begin=, end=) 自动锚点分页；计费按扫描窗（每片
        # ≤max_limit 行，2026-12-25 实测），窄区间/日更用 n= 形态。
        _n = rows if (rows and rows > 0) else 120
        out.update(ec_lo=240, ec_hi=max(6000, _n * 50), model="measured",
                   note=f"n={_n}：冷读 ≈50 EC/根（120 根实测 5,795 EC）、"
                        "memo 热 ≈238/页；区间全史用 cli.kline.bars(begin=, end=)")
        return True
    if name in ("statements.note_codes", "statements.fields"):
        # 纯离线元数据面（0 EC、无网络请求）：读随包 statements_fields.yaml。
        out.update(ec_lo=0, ec_hi=0, model="measured",
                   note="纯离线注册表读取（0 EC、无网络）：科目字典/附注目录随包分发")
        return True
    if name == "margin.leverage":
        # 实测（2026-12-10 live，600900）：20 行 9,908 / 60 行 18,831 EC。
        # 成本 = 两融取数 + 日频网格对齐（网格天数 = days×1.5+30，逐日求
        # $CLOSE_DAY/$MV_FREE/$AMOUNT_DAY 三指标）；每行 ≈310 EC，随 days 线性。
        # days 不是 limit/n/lim 族（分派层不认），档位直接读参数本身
        try:
            _d = int(p.get("days") or 0)
        except (TypeError, ValueError):
            _d = 0
        _n = _d if _d > 0 else 250
        # 实测两点定档：20 行 9,908 / 60 行 18,831 → 每行 ≈223 EC，
        # 加固定底价 ≈5,400（日频网格冷建）。lo/hi 用「每行 210~320 + 底价 5,000~9,500」。
        out.update(ec_lo=int(_n * 210) + 5_000, ec_hi=int(_n * 320) + 9_500,
                   model="measured",
                   note=f"days≈{_n}：≈310 EC/行（20 行实测 9,908、60 行 18,831，"
                        "2026-12-10 live 600900）；成本主体是分母侧日频网格"
                        "（$MV_FREE 逐日对齐），非两融行数本身。长历史请按需取。")
        return True
    if name == "moneyflow.query_valid":
        # 实测（2026-12-05 live，600519）：20 行 396 / 120 行 2,096——≈17.5 EC/行线性。
        # 4.31.0 起 SDK 门面 moneyflow.valid 已移除（重叠收缩），本档只服务
        # 直呼目录函数 cli.call("moneyflow.query_valid", ...) 的场景。
        _n = rows if (rows and rows > 0) else 20
        out.update(ec_lo=400, ec_hi=max(2_100, _n * 18), model="measured",
                   note=f"limit={_n}：过滤空行的资金流行 ≈17.5 EC/行（20 行实测 396、"
                        "120 行 2,096）；单次上限 500，长历史走 "
                        "cli.moneyflow.bars(begin=, end=) 锚点分页")
        return True
    if name in ("moneyflow.net_mf", "moneyflow.snapshot_net_mf"):
        # 实测（2026-12-05 live，600519）：16 EC 固定标量读。
        out.update(ec_lo=16, ec_hi=16, model="measured",
                   note="固定标量读（2026-12-05 实测 16 EC）：只取主力净流入一个数；"
                        "多字段单票快照用 moneyflow.snapshot（≈120~180 EC）")
        return True
    if name in ("dividend.rating_all", "income.rating_all"):
        # 实测（2026-12-05 live）：grade=strong（267 行）160,379；无过滤全量 1,687
        #   行触单次 1M 封顶——append ≈600 EC/行 主导，过滤只省 append 不省扫描。
        out.update(ec_lo=160_000, ec_hi=1_000_000, model="measured",
                   note="全量收息榜 append ≈600 EC/行（2026-12-05 实测：grade=strong "
                        "267 行 160k；无过滤全量触单次 1M 封顶）。整表浏览/导出用本面；"
                        "常规取数一律 cli.dividend.rating（够数即停 ≈15k~70k）。"
                        "COLD_CACHE 显式失败不重算")
        return True
    if name in ("bonus.query_list", "dividend.history"):
        # 实测（2026-12-08 live，fmt_maps v4 含 status/kind）：冷态 ≈150~160 EC/行
        # （8 行 1,290、30 行 4,394——normalize_with 归一主导，通用 rows 族
        # 60~75 EC/行 低估 ~2×）；复跑走 fmt_maps 指纹缓存 ≈110 EC。
        n = rows if (rows and rows > 0) else 20
        n = min(n, 500)
        out.update(ec_lo=int(n * 145), ec_hi=int(n * 200), model="measured",
                   note=f"按 limit={n} 估算：冷态 ≈150~160 EC/行（2026-12-08 实测"
                        "8 行 1,290、30 行 4,394，行规范化主导成本）；同一批行复跑"
                        "走指纹缓存 ≈110 EC。分红历史约十年 ≈80 条，单次上限 500")
        return True
    if name in ("index.members_history", "indices.members_daily"):
        # 实测（2026-12-05 live）：hs300 1 个月与 12 个月窗口同价 54,994——固定整表读。
        out.update(ec_lo=54_994, ec_hi=54_994, model="measured",
                   note="固定整表读（2026-12-05 实测 54,994 EC，1 个月与 12 个月窗口"
                        "同价；过滤区间不影响计费，as_of=表内最新快照日）。"
                        "现时点成分清单用 cli.index.members")
        return True
    if name in ("index.trend", "indices.trend"):
        # 实测（2026-12-05 live，hs300 5y 窗）：v2 命中 139,063 / v1 回退命中 91,307——
        # memo 缓存命中不降本，服务端分位现算主导；窗口参数不影响计费。
        out.update(ec_lo=91_307, ec_hi=139_063, model="measured",
                   note="单键序列+服务端分位现算（2026-12-05 实测：v2 含 dy 分位 "
                        "139,063 EC、v1 回退 91,307 EC，缓存命中不显著降本，窗口"
                        "不影响计费）。批量取多键指数估值序列请逐键调用并先 "
                        "cost_estimate 评估预算")
        return True
    return False


def _cost_chain_1(name: str, p: dict[str, Any], out: dict[str, Any], *,
                 rows: int | None, native_batch_min: int) -> None:
    """巨型 if/elif/else 链第 1 段（kline/screener/backtest/notice）。"""
    if name.startswith(("kline.query_bars", "moneyflow.query_bars",
                        "kline.bars", "moneyflow.bars",
                        "bonus.query_list", "cbond.query")):
        if p.get("begin") and p.get("end") and not name.startswith(("bonus.", "cbond.")):
            # 日 K/资金流区间查询走锚点分页：计费按**扫描窗**——切片 limit=
            # min(max_limit, 1000)（门面无 limit 入参），2026-12-25 live 实测
            # 单片 500 行 = 56,429 EC（≈113 EC/行，memo 冷档）；2026-11-28 审计
            # 1000 行页 72,255 EC（≈72/行）。此前「计费 ≈ 区间实际根数」文案被
            # 实测推翻：1 天区间同烧一整片扫描窗（模型旧档 ec_lo=300 > ec_hi=75
            # 倒挂同根因）。窄区间/日更请用 n= 形态（实测 5 根 985 EC）或
            # snapshot；目录名直调传 limit 时按显式 limit 计扫描窗。
            raw_limit = p.get("limit")
            scan = int(raw_limit) if isinstance(raw_limit, int) else 500
            scan = max(1, min(scan, 1000))
            ec_lo = min(scan * 50, scan * 113)
            ec_hi = max(scan * 60, scan * 113)
            out.update(ec_lo=ec_lo, ec_hi=ec_hi, model="range_rows",
                       note=f"区间 {p['begin']}~{p['end']} 按扫描窗计费：每片物化"
                            f" ≤{scan} 行（≈50~113 EC/行；2026-12-25 实测 500 行单片"
                            " 56,429 EC、2026-11-28 审计 1000 行 72,255 EC）——"
                            "窄区间/日更用 n= 形态（5 根实测 985 EC）或 snapshot")
            return
        if p.get("begin") and p.get("end"):
            # 分红/转债条款等区间单次请求 limit（Client 默认 max_limit=500）；
            # 区间超出单次上限时门面显式报错（不静默截断）
            n = rows if (rows and rows > 0) else 500
            out.update(ec_lo=n * EC_PER_ROW[0], ec_hi=n * EC_PER_ROW[1],
                       model="rows",
                       note=f"区间查询单次请求 {n} 行（Client 默认 max_limit=500，"
                            f"超出会显式报错）× {EC_PER_ROW} EC/行")
            return
        n = rows if (rows and rows > 0) else (120 if "query_bars" in name else 20)
        # 服务端单次上限（2026-11-24 起，script 各域同族治理）：超限直接拒绝，
        # 估算按上限值并注明，不给虚假的行数预算。
        cap = 0
        if name.startswith("moneyflow."):
            cap = MONEYFLOW_SERVER_CAP
        elif name.startswith("kline.query_bars"):
            cap = KLINE_SERVER_CAP
        elif name.startswith("bonus.query_list"):
            cap = BONUS_SERVER_CAP
        elif name.startswith("cbond.query"):
            cap = CBOND_QUERY_CAP
        if cap and n > cap:
            n = cap
            page_hint = ("cli.kline.bars(begin=, end=)" if name.startswith("kline.")
                         else f"cli.{name.split('.')[0]}.bars(begin=, end=)"
                         if name.startswith("moneyflow.") else "分段查询")
            out.update(ec_lo=n * EC_PER_ROW[0], ec_hi=n * EC_PER_ROW[1],
                       model="rows",
                       note=f"服务端单次上限 {n} 行（超限显式拒绝）；更长历史走 "
                            f"{page_hint} 锚点分页 × {EC_PER_ROW} EC/行")
            return
        out.update(ec_lo=n * EC_PER_ROW[0], ec_hi=n * EC_PER_ROW[1],
                   model="rows", note=f"按 {n} 行 × {EC_PER_ROW} EC/行估算")
    elif name.startswith(("kline.query_at_anchor", "kline.query_at_anchor_adj",
                          "moneyflow.query_bars_anchor")):
        # 回补分页原语：无固定单价模型（冷/热差 300 倍），如实返回 None 不编造；
        # note 写生产实测口径并指路正确入口——它是 kline.bars 区间分页的底层切片，
        # 逐日更新拿它拉千根大页是 2026-11-30 实锤的日更反模式（单票 ~2.3 万 EC/天）。
        out.update(ec_lo=None, ec_hi=None, model="anchor_page",
                   note=("回补分页原语（cli.kline.bars 区间分页的底层切片）：单页物化"
                         " ≤anchor 的 N 根，冷读 ≈50~75 EC/根——千根页冷态 2.3万~7.2万 EC"
                         "（2026-11-28 审计实测 72,255/页；2026-11-30 生产 call_log "
                         "23,237~46,474/笔），memo 热 ≈232/页（2026-11-30 实测 226）。"
                         "**勿当日更接口**：日更请用 cli.kline.bars(begin=, end=)"
                         "（区间按扫描窗计费，每片 ≤max_limit 行；窄区间用 n=）或 cli.kline.snapshot(codes)"
                         "（列表 ≥3 票自动路由批量原生，≈60~90 EC/票）"))
    elif name in ("kline.query_min_bars", "kline.min_bars"):
        # 历史分钟分时 seal 档：单票单交易日一档直读。实测（2026-11-30 live）
        # 冷 123 / 热 123 EC——冷热同价：历史档不可变 + 服务端 memo 永久缓存，
        # 复跑不再省（固定底=eval 网关底价，与桶数无关）。读面单票单日受控
        # （无多日循环口，EC 保护三铁律），全市场遍历 = 票数 × 本档位线性。
        #
        # 门面名（kline.min_bars）与目录名（kline.query_min_bars）双轨：全库
        # 惯例是只写门面名（futures.bars / fx.history / margin.universe 等），
        # 但 min_bars 与区间模型一样曾有「只认一个名字」的漏配（4.9.1 实测
        # cli.cost_estimate("kline.min_bars") 落到兜底「暂无成本模型」）。
        out.update(ec_lo=400, ec_hi=1_000, model="measured",
                   note="单票单日实测 420~912 EC（2026-12-08：CN 420~580、HK 回补 912）；"
                        "含 OHLC/quality/增量字段，历史档 memo 15 天；"
                        "最近 5 日缺 OHLC/缺口才访问源；全市场遍历按票数线性")
    elif name in ("kline.trades_today", "kline.trades"):
        # 2026-12-08 live 实测（600519）：100/500/1000/2000/3600 行
        # ≈4.8k/27k/4.8k/107k/193k EC（CONFT+CONOF 线性构造后 ≈50 EC/行）。
        n = rows if (rows and rows > 0) else 500
        if n > 5000:
            n = 5000
        out.update(ec_lo=max(1_000, n * 50), ec_hi=max(2_000, n * 60),
                   model="rows",
                   note=f"limit={n}：3 秒快照行 ≈50 EC/行（2026-12-08 live："
                        "100 行 4.8k、2000 行 107k、3600 行 193k）；单票 3 秒 memo；"
                        "上限 5000，全市场遍历勿用")
    elif name == "kline.min3s":
        # 2026-12-08 live 实测：600/2000 条均 ≈12.3k EC（details 返回条数封顶，
        # 聚合为 CONOF 线性，主要成本在 trades_today + 桶构造）。
        out.update(ec_lo=10_000, ec_hi=20_000, model="measured",
                   note="单票实测 ≈12.3k EC（2026-12-08，600/2000 条同档）；"
                        "3 秒快照聚合、仅当日、不落库，全市场遍历勿用")
    elif name == "kline.min_bars_coarse":
        # 2026-12-08 live 实测（600519/15m）：500 行 22.5k、1000 行 44.6k
        # ≈44 EC/行；1023 根上限。
        n = rows if (rows and rows > 0) else 500
        if n > 1023:
            n = 1023
        out.update(ec_lo=n * 40 + 2_000, ec_hi=n * 50 + 3_000,
                   model="rows",
                   note=f"n={n}：公开源长周期分钟 ≈44 EC/行（2026-12-08 live："
                        "500 行 22.5k、1000 行 44.6k）；仅 CN、上限 1023、1h memo")
    elif name in ("kline.query_min1_live", "kline.min1"):
        # 当日 1 分钟分时（live memo 读面）：241 桶逐行构造，实测单票单次
        # 63,726 EC（2026-12-01 live，600519；与指数分时 ~6.4 万 EC 同档）。
        # 全市场遍历按票数线性放大（1,638 ETF ≈ 1.04 亿 EC）——批量/全市场
        # 勿用 min1；历史档用 min_bars（≈123 EC/票/日），盘中单票按需读。
        out.update(ec_lo=60000, ec_hi=70000, model="measured",
                   note="单票单次实测 63,726 EC（2026-12-01 live，241 桶逐行构造）；"
                        "2026-12-08 起桶内含采样 OHLC/quality；全市场遍历按票数"
                        "线性放大（1,638 ETF ≈ 1.04 亿 EC），批量/全市场勿用；"
                        "历史档用 min_bars（≈420~912 EC/票/日）")
    elif name == "kline.snapshot" or name == "kline.snapshot_batch":
        # 门面参数名是 symbol，底层目录参数名是 sym；两者都认，避免按门面习惯
        # 传 symbol=[...] 时被当成单票低估（2026-11-18 修）。
        codes: Any = None
        for _key in ("sym", "codes", "symbol"):
            if _key in p:
                codes = p[_key]
                break
        if isinstance(codes, (list, tuple)) and len(codes) == 0:
            # 显式空数组 = 全市场捷径（服务端全市场投影），不是「单票」
            out.update(ec_lo=110_000, ec_hi=150_000, model="full_market_shortcut",
                       note="空参 = 服务端全市场投影一次（实测 ≈14.2 万 EC）；"
                            "停牌/ETF/索引外标的静默缺席（truncated=True）")
            return
        n = len(codes) if isinstance(codes, (list, tuple)) else 1
        if n >= int(native_batch_min or 3):
            if n >= NATIVE_FULL_MARKET_MIN:
                out.update(ec_lo=110_000, ec_hi=150_000,
                           model="full_market_shortcut",
                           note=f"{n} 票达准全市场阈值 {NATIVE_FULL_MARKET_MIN}，"
                                "走空参捷径（服务端全市场投影）；停牌/ETF 索引外标的"
                                "静默缺席，需完整名单请分批到阈值以下")
            else:
                out.update(ec_lo=n * 55, ec_hi=n * 65, model="batch_per_symbol",
                           note=f"批量原生路由 ≈58 EC/票 × {n} 票；"
                                "单票首触另计均线回看 ≈10,250 EC")
        else:
            out.update(ec_lo=n * 10_000, ec_hi=n * 11_000, model="first_touch",
                       note=f"{n} 票低于批量阈值：逐票首算 ≈10,250 EC/票；"
                            "≥3 票自动走批量原生（≈58 EC/票）")
    elif name == "screener.query" or (name.startswith("kline.") and "where" in p):
        codes = " ".join([str(p.get("where") or ""), str(p.get("order") or ""),
                          *map(str, p.get("fields") or [])])
        if any(tok in codes for tok in EC_HEAVY_SCREENER_TOKENS):
            out.update(ec_lo=EC_SCREENER_HEAVY[0], ec_hi=EC_SCREENER_HEAVY[1],
                       model="screener_heavy", note=EC_SCREENER_COLD_NOTE)
        else:
            out.update(ec_lo=EC_SCREENER_BASE[0], ec_hi=EC_SCREENER_BASE[1],
                       model="screener_base",
                       note="轻列 70~1,000 EC；重列物化另计（count-only 更低）；"
                            "目录有码但索引未物化时 SDK 本地拦截（0 EC），"
                            "不会发出白扫请求")
    elif name.startswith("backtest.run") or name == "backtest.run":
        begin, end = p.get("begin"), p.get("end")
        if begin and end:
            days = abs(_days_between(begin, end))
            n = min(10000, max(int(days * 0.8) + 40, 22))
            out.update(ec_lo=n * EC_PER_ROW[0], ec_hi=n * EC_PER_ROW[1],
                       model="rows", note=f"按区间 {n} 根日 K 估算；不给区间拉全历史 ≈40 万 EC")
        else:
            out.update(ec_lo=380_000, ec_hi=420_000, model="full_history",
                       note="全历史 1 万根 ≈40 万 EC；传 begin/end 可降 1~2 个数量级")
    elif name == "index.bars":
        # 4.26.0 补档：周/月 K 走日 K 行模型（上游只有指数日线），SDK 侧
        # 重采样不计 EC。W≈5 交易日/期、M≈21 交易日/期；样本 hs300 三个月
        # 周聚合实测 23,894 EC（2026-11-26 api_pack 实拍）。
        freq = str(p.get("freq") or "W").upper()
        n = max(1, int(p.get("n") or 120))
        per = 5 if freq.startswith("W") else 21
        rows_n = min(10000, max(n * per, 22))
        out.update(ec_lo=rows_n * EC_PER_ROW[0], ec_hi=rows_n * EC_PER_ROW[1],
                   model="rows",
                   note=f"指数日 K 行模型：{freq}≈{per} 交易日/期 × n={n} 期 "
                        f"≈{rows_n} 根；SDK 重采样不另计费（样本 hs300 3 个月周 "
                        "聚合实测 23,894 EC，2026-11-26）")
    elif name.startswith("valuation.hist_stats"):
        out.update(ec_lo=4, ec_hi=200, model="cache_hit",
                   note="走预热缓存（实测命中 ≈4 EC）；缓存冷的回填成本未物化，"
                        "勿按本估算做回填预算")
    elif name == "buyback.snapshot":
        # 实测（2026-11-19 live，5 票）：171~709 EC，与是否有回购数据无关
        # （无数据票 171，六口径齐全票 697~709）——成本在按票取数+组装，
        # 不是按行；**不缓存**（复跑同价），单票一次。
        out.update(ec_lo=170, ec_hi=750, model="measured",
                   note="按票一次取数 ≈170~710 EC（2026-11-19 实测 5 票）；"
                        "复跑同价（无结果缓存），无回购数据的票走地板 ≈170 EC")
    elif name == "notice.type_keys":
        out.update(ec_lo=5, ec_hi=15, model="measured",
                   note="静态类目表（14 键），实测 ≈9 EC")
    elif name == "notice.type_regex":
        out.update(ec_lo=8, ec_hi=20, model="measured",
                   note="单键正则解析，实测 ≈14 EC")
    elif name == "notice.major_events":
        # 2026-12-10 live 实测：limit=50 冷 77,991 EC / limit=200 冷 333,195 EC
        # （bssaa LIST 档按扫描行计费，limit 下推只减回传不减扫描）；
        # 复跑走取数缓存（m_notice_majorevents:v1，TTL 12h）≈零 EC。
        out.update(ec_lo=2_000, ec_hi=340_000, model="measured",
                   note="重大事件 6 族点查（2026-12-10 实测 limit=50 冷 ≈7.8 万 / "
                        "limit=200 冷 ≈33.3 万 EC，按扫描行计费）；复跑走 12h 取数"
                        "缓存 ≈零 EC；limit 越小冷态越省")
    elif name == "financing.events":
        # 2026-12-10 live 实测（拆分后 3 字段股权融资）：000858 3 事件 ≈228~258 EC
        # ——store.query 采样行 + 折叠，点查级成本，无缓存复跑同价。
        out.update(ec_lo=180, ec_hi=350, model="measured",
                   note="股权融资采样折叠（2026-12-10 实测 ≈228~258 EC，随采样"
                        "行数浮动）；无结果缓存，复跑同价")
    elif name == "financing.preshares":
        # 2026-12-10 live 实测：600036（1 优先股）54 EC。
        out.update(ec_lo=40, ec_hi=150, model="measured",
                   note="优先股采样折叠（2026-12-10 实测 ≈54 EC）；无结果缓存，复跑同价")
    elif name == "financing.bonds":
        # 2026-12-10 live 实测：600036（1 债券）144 EC。
        out.update(ec_lo=100, ec_hi=250, model="measured",
                   note="债券采样折叠（2026-12-10 实测 ≈144 EC）；无结果缓存，复跑同价")
    else:
        _cost_chain_2(name, p, out, rows=rows, native_batch_min=native_batch_min)


def _cost_chain_2(name: str, p: dict[str, Any], out: dict[str, Any], *,
                 rows: int | None, native_batch_min: int) -> None:
    """巨型 if/elif/else 链第 2 段（原 elif 顺延，语义不变）。"""
    if name == "equity.query_holdernum_history":
        # 实测（2026-11-23 live）：8 期 冷 1,967 → 热 794 EC；95 期 冷 15,623 → 热 1,853 EC。
        # 成本在 CONOF 逐行规范化（取数只是单档 store.find），所以按 limit 线性。
        n = rows if (rows and rows > 0) else 40
        out.update(ec_lo=700 + int(n * 10), ec_hi=800 + int(n * 170),
                   model="measured",
                   note=f"按返回期数线性：8 期冷 ≈2,000 / 热 ≈800 EC，95 期冷 ≈1.6 万 / 热 ≈1,850 EC"
                        f"（实测 2026-11-23）；此 limit={n} 冷态 ≈{800 + n * 170} EC，"
                        "复跑走 fmt 指纹缓存；单票上限 300 期（上游档宽）")
    elif name == "equity.query_exec_change_history":
        n = rows or p.get("limit") or 120
        out.update(ec_lo=int(n * 15), ec_hi=int(n * 120), model="measured",
                   note="逐笔事件按行计费：2026-12-08 生产采样实测 10 行 180 EC（≈18/行，"
                        "store 直读 limit 下推）；专业版页面口径 ≈90 EC/行为上限档")
    elif name == "equity.query_holder10_history":
        n = int(p.get("limit_periods") or 8)
        out.update(ec_lo=int(n * 5_000), ec_hi=int(n * 9_000), model="estimate",
                   note=f"按 {n} 期估算：专业版页面实测 3 期 8,159 / 12 期 43,159 / "
                        "20 期 87,859 / 48 期 344,912 EC（2026-12-07）；"
                        "2026-12-08 生产采样复跑 179 EC 为 fmt 指纹缓存命中（热值）")
    elif name == "equity.query_staff":
        n = int(p.get("years") or 10)
        out.update(ec_lo=int(n * 100), ec_hi=int(n * 300), model="measured",
                   note=f"按 {n} 年估算：2026-12-08 生产采样实测 600519 全册 1,079 EC "
                        "（10 年档，落在预估带内）")
    elif name == "metric.history":
        codes = p.get("codes") or []
        n_codes = len(codes) if isinstance(codes, (list, tuple)) else 1
        freq = str(p.get("freq") or "annual").lower()
        n = int(p.get("periods") or (10 if freq == "annual" else 12))
        values = n_codes * n
        out.update(ec_lo=900 + int(values * 2), ec_hi=1_100 + int(values * 11),
                   model="measured",
                   note=f"按值计费、链路有较固定开销（{n_codes} 码×{n} 期={values} 值）："
                        "2026-12-08 生产采样实测 2 码×10 期=1,101 EC（冷）；"
                        "2026-12-07 远程实测 10 码×14 期 1,176 EC（cn）/ 2,599 EC（hk）；"
                        "结果按 asof 指纹缓存，复跑近零")
    elif name == "equity.query_raise_projects":
        n = int(p.get("limit") or 100)
        out.update(ec_lo=150 + int(n * 3), ec_hi=400 + int(n * 15), model="measured",
                   note=f"逐项目文档直读（金额已是元），limit 下推 store（{n} 行）："
                        "2026-12-08 生产采样实测 600519 limit=10（1 行）186 EC")
    elif name == "equity.query_lt_equity":
        n = int(p.get("years") or 10)
        out.update(ec_lo=200 + int(n * 30), ec_hi=200 + int(n * 120),
                   model="measured",
                   note=f"按报告期文档直读（{n} 期）：2026-12-08 生产采样实测 "
                        "600519 3 期 3 行 406 EC")
    elif name == "equity.query_wealth_mgmt":
        n = int(p.get("limit") or 100)
        out.update(ec_lo=int(n * 150), ec_hi=int(n * 400), model="measured",
                   note=f"逐笔文档直读、summary 含公告原文是成本大头（{n} 行）："
                        "2026-12-08 生产采样实测 000333 10 行 3,228 EC（≈320/行）")
    elif name == "equity.query_securities":
        n = int(p.get("years") or 10)
        out.update(ec_lo=300 + int(n * 40), ec_hi=600 + int(n * 120),
                   model="measured",
                   note=f"按报告期文档直读（{n} 期）：2026-12-08 生产采样实测 "
                        "000333 3 年档 932 EC")
    elif name == "equity.query_contract_stats":
        n = int(p.get("years") or 10)
        out.update(ec_lo=300 + int(n * 50), ec_hi=500 + int(n * 100),
                   model="measured",
                   note=f"按年度文档直读（{n} 期）：2026-12-08 生产采样实测 "
                        "601668 3 年档 777 EC")
    elif name == "equity.query_contracts":
        n = int(p.get("limit") or 100)
        out.update(ec_lo=500 + int(n * 20), ec_hi=5_000 + int(n * 60),
                   model="measured",
                   note=f"逐笔文档直读、contents 含公告原文是成本大头（{n} 行）；"
                        f"year 过滤需全集（单票 <500 行）；2026-12-08 生产采样实测 "
                        "601668 limit=10 3,852 EC")
    elif name == "text.biz_review":
        n = int(p.get("limit") or 10)
        out.update(ec_lo=50 + int(n * 10), ec_hi=150 + int(n * 40), model="measured",
                   note=f"store 直读 ≈14 EC/期（{n} 期）：2026-12-08 实测 600519 "
                        "10 期 140 EC、00700 3 期 67 EC；正文大小进响应载荷不进计费；"
                        "结果 1h 缓存，复跑近零")
    elif name == "sw.valuation":
        out.update(ec_lo=60, ec_hi=400, model="measured",
                   note="上游 cron 写暖快照直读（memo 键守卫+读取），暖读与行数无关；"
                        "2026-12-08 生产实测 cachehas 守卫 18 EC/3 键；冷算 "
                        "146,101~156,756 EC 已禁用（缓存未命中报错指引等待写暖）")
    elif name in {"sw.share", "sw.returns", "sw.efficiency", "sw.dividend"}:
        # 成员面与行业成员数线性（客户端未知成员数）：带以实测 21 员白酒三级行业
        # 为锚的整面区间；一级最大 554 员（S37）。2026-12-08 生产实测。
        # 4.24.0 加 report_period/period_mixed（每成员多取 REPORT_PERIOD_LAST），
        # 21 员白酒三级行业实测：share 3,978 / returns 7,809 / efficiency 2,953 /
        # dividend 1,801 EC（2026-12-08 重拍样本）。
        measured = {"sw.share": (3_978, (170, 230)),
               "sw.returns": (7_809, (320, 430)),
               "sw.efficiency": (2_953, (120, 170)),
               "sw.dividend": (1_801, (70, 110))}[name]
        anchor = measured[0]
        lo_rate, hi_rate = measured[1]
        out.update(ec_lo=20 * lo_rate, ec_hi=554 * hi_rate, model="measured",
                   note=f"按行业成员数线性（客户端未知成员数，给实测带）：21 员白酒行业 "
                        f"整面实测 {anchor} EC（含码/名解析与行组装开销，高于裸 CONOF "
                        f"探针）；一级最大 554 员按每成员 {lo_rate}~{hi_rate} EC 推上界；"
                        "传细分行业节点码可显著降本")
    elif name == "segments.history":
        # 2026-12-08 生产实测（600585/600276/000002 × 11 期 × 三维）：
        # 冷态 7,918~21,814 EC（逐期 store.get，期数×行数线性；raw 兜底期更贵），
        # 同 asof 复跑缓存 828~1,357 EC；空维票 152 EC。
        out.update(ec_lo=800, ec_hi=22_000, model="measured",
                   note="单票×单维×11 期：冷态实测 7,918~21,814 EC、复跑缓存 "
                        "828~1,357 EC（2026-12-08 生产 probe）；n 与行数近似线性，"
                        "raw 兜底期成本高于 clean；空维票 ≈152 EC")
    elif name == "segments.collection":
        # 2026-12-11 生产实测（600519，limit=8/最新一期）：10,696 EC——中耗档。
        # 上游无 memo 缓存，复跑同价；years 多期与 limit 放大近似线性。
        out.update(ec_lo=5_000, ec_hi=25_000, model="measured",
                   note="单票两源合集：600519 实测 10,696 EC（2026-12-11 probe）；"
                        "clean 每维截断 ≤30、rptdom years 多期近似线性放大；"
                        "上游无缓存复跑同价")
    elif name in {"board.moneyflow", "board.moneyflow_last"}:
        # 实测（2026-11-23 live，limit=20）：ths_concept 冷 16,137 → 热 185；
        # dc 冷 53,663 → 热 185（整档行数与冷态成本成正比）。
        src = p.get("src") or "ths_concept"
        cold = {"ths_concept": 16_200, "ths_industry": 6_000, "dc": 54_000}.get(src, 16_200)
        out.update(ec_lo=185, ec_hi=cold, model="measured",
                   note=f"src={src}：冷态 ≈{cold} EC（整日一档读取+排序，limit 只影响返回行数）、"
                        "复跑走数据版本键/fmt 指纹缓存 ≈185 EC")
    elif name == "stocks.limit_prices":
        # 全市场索引一次投影（7 字段 × 非停牌 ≈5,683 行）。冷态档位对齐同规模
        # 投影实测（kline.snapshot_batch 2026-11-17：5,693 行 ≈142,260 EC），
        # 本接口 2026-11-23 live 复跑 75 EC（按自然日 memo）。
        out.update(ec_lo=75, ec_hi=150_000, model="measured",
                   note="全市场索引一次投影 ≈25 EC/行（冷 ≈14 万）、按自然日缓存，"
                        "复跑 ≈75 EC；停牌股不返回")
    elif name == "stocks.limit_price":
        out.update(ec_lo=30, ec_hi=60, model="measured",
                   note="单票索引点查 ≈30-50 EC（无全市场投影）")
    else:
        _cost_chain_3(name, p, out, rows=rows, native_batch_min=native_batch_min)


def _cost_chain_3(name: str, p: dict[str, Any], out: dict[str, Any], *,
                 rows: int | None, native_batch_min: int) -> None:
    """巨型 if/elif/else 链第 3 段（原 elif 顺延，语义不变）。"""
    if name == "statements.notes":
        # 实测（2026-11-26 test-api，600519）：显式期 ≈13.8k EC（memo 冷）；
        # 4.26.0 起缺省期=候选 4 期点查、全 miss 诚实 found=false+hint，
        # **不再回落 note_index 全量扫描（旧兜底冷 ≈29.5 万）**。
        if p.get("period"):
            out.update(ec_lo=5_000, ec_hi=30_000, model="measured",
                       note="显式期：memo 冷 ≈1.4 万（2026-11-26 实测）/ 热 ≈5k "
                            "（2026-12-09 实测 600519/MFNS 4,958）；幅度随科目的"
                            "域数（每域一次 80 档初步表扫描+卡片组装）")
        else:
            out.update(ec_lo=1_000, ec_hi=60_000, model="measured",
                       note="缺省期=候选 4 期点查（最坏 ≈5.6 万冷；memo 热 ≈1k，"
                            "2026-12-09 实测候选首中 976）；全 miss 诚实 found=false"
                            "+指引，不再回落全量扫描（2026-12-09 砍兜底）")
    elif name == "rptdom.notes_for":
        # 4.5 放行的目录直调面（组合面 cli.statements.notes 同源）。实测
        # （2026-11-26 test-api，600519/MFNS 显式期）单域 ≈4.2k EC；域多的
        # 科目按域数放大（每域一次 80 档初步表扫描+卡片组装）。
        out.update(ec_lo=3_000, ec_hi=30_000, model="measured",
                   note="显式期直调 ≈4.2k EC 起（2026-11-26 test-api 实测），"
                        "幅度随科目的域数线性放大")
    elif name == "rptdom.note_index":
        out.update(ec_lo=200_000, ec_hi=350_000, model="measured",
                   note="全量角标扫描 ≈29.5 万 EC（2026-12-09 三次跨调用实测均 "
                        "294,885；旧测 ≈68 万为降本前）；上游 memo 声称 12h 热路径"
                        "但跨调用实测未命中（待核查）。接近沙箱上限，勿并发/循环；"
                        "cli.statements.notes 缺省期已不触发本扫描（2026-12-09）")
    elif name == "rptdom.note_stmt_values":
        out.update(ec_lo=4_000, ec_hi=12_000, model="measured",
                   note="派生集合单档读取 ≈5.4k EC（2026-11-26 test-api 实测 "
                        "600519/2025-12-31，anchors 全科目值一次返回）")
    elif name in ("statements.ops", "rptdom.ops"):
        out.update(ec_lo=2_000, ec_hi=15_000, model="measured",
                   note="经营域单卡直读：memo 冷 ≈7.2k~8.4k EC（2026-12-05 实测 "
                        "600519 采购 4 行=7,198 / 600497 储量 20 行=8,392）；"
                        "卡 memo v3 24h 热复跑 ≈2.7k（2026-12-09 实测 2,708/2,695），"
                        "幅度随行数缓增（rows limit 缺省 200 封顶）")
    elif name in ("statements.ops_domains", "rptdom.ops_index"):
        out.update(ec_lo=5_000, ec_hi=12_000, model="measured",
                   note="域目录一次聚合 ≈8k~11k EC（2026-12-05 实测 7,987 / "
                        "2026-12-09 复测 10,933，21 域白名单——OPS_TBL∩DOMAINS "
                        "随上游域扩张自动增长）")
    elif name in ("statements.coverage", "rptdom.coverage"):
        out.update(ec_lo=1_000, ec_hi=4_000, model="measured",
                   note="单票覆盖体检 ≈1-3k EC/票冷（2026-12-09 实测 600519 "
                        "26×listbs 探档）；memo 热路径 1-20 EC（TTL 12h 对齐夜批，"
                        "全空卡 1h）——先体检后点查，省掉对无披露域的空跑")
    elif name == "statements.policies":
        hy = p.get("hist_years")
        full_hist = not hy
        out.update(ec_lo=35_000, ec_hi=80_000, model="measured",
                   note="实测（2026-11-26 test-api）hist 截 2 期 ≈3.8 万 / 全期历史"
                        " ≈7.3 万 EC；with_quote=False 跳过当期卡（cards 空、仅 hist）"
                        + ("，本估算按全期档" if full_hist else "，本估算按截 N 期档"))
    elif name == "stocks.limit_price_history":
        # 历史序列需同时读不复权+后复权两档（除权参考价用 hfq/nr 因子还原），
        # 外加简称史（≈110~2000 EC）与一次锚点探针；n 越小越省，复跑无缓存。
        hist_n = rows if (rows and rows > 0) else 120
        if p.get("begin") and p.get("end"):
            hist_days = max(1, abs(_days_between(p["begin"], p["end"])) + 1)
            hist_n = int(hist_days * 0.7) + 2
        out.update(ec_lo=hist_n * 2 * 60 + 110, ec_hi=hist_n * 2 * 75 + 2_100,
                   model="measured",
                   note="2026-11-24 实测 n=120 冷 ≈1.7 万 EC（不复权/后复权各 ≈8.3k + "
                        "简称史 111 + 锚点 297）；n 越小越省，复跑走 kline 窗口缓存")
    elif name.startswith("toplist."):
        # 实测（2026-11-19 live，修复后）：
        #   by_date 单日整榜 95 行 冷 12,858 → 热 175 EC（fmt_maps 指纹缓存）
        #   by_symbol 单票 10 条   冷 1,567  → 热 185 EC
        # 冷态成本在逐 doc 扫全市场行（不是取数：store.find 仅 37 EC）。
        if name == "toplist.by_date":
            out.update(ec_lo=170, ec_hi=13_000, model="measured",
                       note="单日整榜 ≈95 行：冷态 ≈1.3 万 EC（逐行 CONOF 规范化）、"
                            "复跑走指纹缓存 ≈175 EC；盘后当日榜单当日可查")
        elif name == "toplist.seats_by_date":
            # 2026-12-09 live 实测：2026-12-03 首查冷态 ≈46.5 万 EC（整档逐行重建；
            # 上游注释估的 17 万偏低 ≈2.7 倍——行数比注释的 870 更多或 CU 更贵）；
            # 命中 memo 720h 后 ≈48 EC。空日期也走 ≈48 EC 快速返回。
            out.update(ec_lo=48, ec_hi=470_000, model="measured",
                       note="单日席位明细：冷态 ≈46.5 万 EC（2026-12-09 实测，整档"
                            "逐行重建）、复跑走 memo 720h ≈48 EC；无该日档时 ≈48 EC "
                            "返空；limit 越小冷态越省")
        elif name == "toplist.seats_by_symbol":
            # 2026-12-09 live 实测：limit=10 首查 7,200 EC；逐行 .append() 收集按
            # 长度计费（超线性，故上游帽 200 行）；复跑走 memo 数据版本键缓存。
            out.update(ec_lo=200, ec_hi=7_200, model="measured",
                       note="单票席位历史（帽 200 行）：2026-12-09 实测 limit=10 首查 "
                            "7,200 EC、复跑走 memo 数据版本键缓存 ≈200 EC；"
                            "limit 越小冷态越省（逐行收集按长度计费）")
        else:
            out.update(ec_lo=185, ec_hi=1_600, model="measured",
                       note="单票上榜历史：冷态 ≈1,600 EC（逐 doc 扫全市场行）、"
                            "复跑走数据版本键缓存 ≈185 EC；limit 越小冷态越省")
    elif name.startswith("limitlist."):
        # 实测（2026-12-10 live，2020-06 起回补完成 + fmt_maps 部署后）：
        #   by_date 单日全榜 121 行 冷 35,806（sanitize 逐行重建主体）→
        #     fmt_maps 同键热 163 EC；非交易日空榜 ≈83 EC 快速返回
        #   by_symbol 高频票 000720 全史 55 行 冷 110,197（逐 doc 扫描+逐行收集）
        #     → memo 热 207 EC；低频票（000066 全史 2 行）冷仅 809
        if name == "limitlist.by_date":
            out.update(ec_lo=83, ec_hi=36_000, model="measured",
                       note="单日全榜 ≈70~150 行：冷态 ≈3.6 万 EC（2026-12-10 实测，"
                            "sanitize 逐行重建主体）、复跑走指纹缓存 ≈163 EC；"
                            "非交易日空榜 ≈83 EC；limit 只影响返回行数不影响冷态成本")
        else:
            out.update(ec_lo=200, ec_hi=110_000, model="measured",
                       note="单票触板历史（帽 200 行）：冷态随上榜频次线性 ≈2,000 EC/行"
                            "（2026-12-10 实测高频票 55 行 11.0 万、低频票 2 行 809）、"
                            "复跑走 memo 数据版本键缓存 ≈207 EC；limit 越小冷态越省")
    elif name == "stocks.suspend_history":
        # 实测（2026-11-23 live）：清洗档一票一日一档，成本 ≈185 EC/档；
        # 000001 全史约 500 档 ≈9 万 EC，当日复跑走 memo ≈200 EC。
        out.update(ec_lo=140, ec_hi=40_000, model="measured",
                   note="清洗档按年分档后冷态 ≈100 EC/事件（143 行 ≈1.5 万 EC，2026-11-23 实测；"
                        "长停个股 300+ 行 ≈3 万）；当日复跑走 memo ≈140 EC")
    elif name == "stocks.name_history":
        # 实测（2026-11-23 live）：3 段简称史 580 EC（档数少）。
        out.update(ec_lo=110, ec_hi=2_000, model="measured",
                   note="简称史档数少（通常 1-10 段）：冷态 ≈630 EC（3 段）、当日复跑走 memo ≈110 EC")
    elif name == "stocks.lifecycle":
        # 实测（2026-11-23 live）：000001（3 段简称 + 200 停牌档）68,524 EC。
        out.update(ec_lo=110, ec_hi=95_000, model="measured",
                   note="简称史 + 停复牌史合并：冷态随事件数线性（≈250-320 EC/事件；"
                        "133 事件 ≈3.3 万、278 事件 ≈8.9 万，2026-11-23 实测）；"
                        "当日复跑走 memo ≈110 EC")
    elif name == "board.concepts_of":
        # 实测（2026-11-23 live）：索引单票点查 88 EC。
        out.update(ec_lo=60, ec_hi=120, model="measured",
                   note="索引单票点查 ≈90 EC（2026-11-23 实测）；未收录返回 None")
    elif name == "board.concept_members":
        # 实测（2026-11-23 live）：CONTAINS 过滤无法走索引，冷 81,148 → 热 ≈200 EC。
        # 2026-12-26 补测：同形过滤改 HAS 走索引列下推 70 EC（单条件 50,421 → 70，
        # 约 720 倍）；CONTAINS 不在 kernel 下推白名单，对数组做拼接子串匹配。
        # 用户文档侧已同步（GUIDE §4.0 + 逐码页「筛选写法」）。
        out.update(ec_lo=200, ec_hi=85_000, model="measured",
                   note="索引全表扫描：冷 ≈8.1 万 EC、当日复跑走 memo ≈200 EC；"
                        "limit 只影响返回行数不影响冷态成本。"
                        "改 HAS() 可下推（≈70 EC）")
    elif name == "board.concept_list":
        # 实测（2026-11-24 live）：日更物化档 memo 点查 109~113 EC（limit 不影响，
        # memo 整读）；物化的投影+聚合冷态由服务端 cron 承担，不经本接口。
        out.update(ec_lo=100, ec_hi=150, model="measured",
                   note="日更物化档 memo 点查 ≈110 EC（2026-11-24 实测）；"
                        "未物化时段受控报错（EC≈0）")
    elif name == "board.market_breadth":
        # 实测（2026-12-04 live）：5 日冷 3,628 / 热 180 EC；60 日冷 40,639 EC
        # （≈675 EC/日，CONOF 37 字段映射）；复跑走数据版本键缓存 ≈180 EC。
        lim = max(1, min(1000, int(p.get("limit") or 60)))
        out.update(ec_lo=180, ec_hi=max(1_000, int(lim * 700)), model="measured",
                   note=f"全市场广度（limit={lim}）：冷态约 675 EC/日（60 日冷 40,639 EC），"
                        "同日复跑走数据版本键缓存 ≈180 EC（2026-12-04 实测）")
    elif name == "macro.calendar":
        # 实测（2026-12-04 live）：5 条冷 1,203 / 热 116 EC；100 条冷 20,803 EC
        # （≈205 EC/条）；复跑走数据版本键缓存 ≈116 EC。
        lim = max(1, min(500, int(p.get("limit") or 100)))
        out.update(ec_lo=116, ec_hi=max(600, int(lim * 220)), model="measured",
                   note=f"全球财经日历（limit={lim}）：冷态约 205 EC/条（100 条冷 20,803 EC），"
                        "同日复跑走数据版本键缓存 ≈116 EC（2026-12-04 实测）")
    elif name == "moneyflow.hsgt":
        # 实测（2026-12-04 live）：5 日冷 1,003 / 热 84 EC；60 日冷 10,463 EC
        # （≈175 EC/日）；复跑走数据版本键缓存 ≈84 EC。
        lim = max(1, min(1000, int(p.get("limit") or 60)))
        out.update(ec_lo=84, ec_hi=max(500, int(lim * 185)), model="measured",
                   note=f"沪深港通每日资金流（limit={lim}）：冷态约 175 EC/日（60 日冷 10,463 EC），"
                        "同日复跑走数据版本键缓存 ≈84 EC（2026-12-04 实测）")
    elif name == "moneyflow.market":
        # 实测（2026-12-04 live）：5 日冷 1,773 / 热 84 EC；60 日冷 19,593 EC
        # （≈325 EC/日）；复跑走数据版本键缓存 ≈84 EC。
        lim = max(1, min(1000, int(p.get("limit") or 60)))
        out.update(ec_lo=84, ec_hi=max(800, int(lim * 340)), model="measured",
                   note=f"A 股大盘每日资金流（limit={lim}）：冷态约 325 EC/日（60 日冷 19,593 EC），"
                        "同日复跑走数据版本键缓存 ≈84 EC（2026-12-04 实测）")
    elif name == "macro.intel_list":
        # 2026-12-11 生产实测（cli 门面 + last_ec_cost，四族各一次）：
        # avc 319 / chinaiol 3,517 / nevm 2,905 / cpcatop 3,570 EC。
        # 成本 ≈ 档内主体行数 × 指标列数（长表展开是独立大头，AVG ≈80 EC/行）；
        # 上游无 memo，复跑同价（实测复跑 cpcatop 仍 3,570）。
        # 与既有 helper 对比：macro.cpca_top 点查单值仅 36 EC——列名单要付全档代价。
        out.update(ec_lo=300, ec_hi=4_000, model="measured",
                   note="行业情报当期名单：单期档全读 + 长表展开（2026-12-11 实测 "
                        "avc 319 / chinaiol 3,517 / nevm 2,905 / cpcatop 3,570 EC）；"
                        "成本随档内主体数×指标列数增长；上游无 memo 复跑同价")
    elif name == "macro.intel_series":
        # 2026-12-11 生产实测（cpcatop 比亚迪汽车 wholesale）：n=6 → 1,755 /
        # n=12 → 2,401 / n=24 → 2,401 / n=60 → 2,401 EC。**不是线性**：只读
        # 「该主体有值的期档」，主体历史短时 n 加大不加价（比亚迪汽车仅 8 期有值）。
        # 上界按 n 全命中估算（≈200 EC/期档），下界按单档起步。
        periods = max(1, min(60, int(p.get("n") or 24)))
        out.update(ec_lo=1_500, ec_hi=max(3_000, int(periods * 210)),
                   model="measured",
                   note=f"行业情报单指标时序（n={periods} 期）：读 n 期档并按主体过滤，"
                        "成本 ≈ 命中期档数 × 档内主体行（2026-12-11 实测 n=12/24/60 均 "
                        "2,401 EC，因该主体仅 8 期有值）；上游无 memo 复跑同价")
    elif name == "board.limit_pool":
        # 实测（2026-12-04 live，探针 eval）：单日档点查整档 11,641 EC（146 条档内全读
        # + CONOF 投影）；limit 截断在档内切片，档已整读故成本与 limit 基本无关。
        out.update(ec_lo=6_000, ec_hi=20_000, model="measured",
                   note="单日个股池档点查 ≈1.2 万 EC（档内整读+投影，2026-12-04 实测）；"
                        "历史日走 720h 不可变缓存 ≈100 EC")
    elif name == "board.limit_pool_by_symbol":
        # items.symbol 索引点查逐档提取；成本随命中天数线性（≈300 EC/命中日）。
        out.update(ec_lo=200, ec_hi=150_000, model="measured",
                   note="单票涨跌停历史：走 items_symbol 索引 ≈300 EC/命中日"
                        "（limit=60 约 1.5 万 EC 上界），复跑走数据版本键缓存 ≈200 EC")
    elif name == "cbond.price_steps":
        # v2 双源合并（2026-12-04 实测）：A 骨架 cb_share 索引点查（300 行老债）+
        # B 覆盖层公告事件点查（bond_announce_idx），冷 1,091 EC（118005 实测）、
        # 台阶压缩后缓存热读 ≈310 EC；缓存键 m_cbond_steps:v2。
        out.update(ec_lo=310, ec_hi=15_000, model="measured",
                   note="单债转股价台阶（v2 双源）：冷态老债 ≈1.1 千~1.1 万 EC"
                        "（cb_share 行数×30 + 事件点查），复跑走双源版本键缓存 ≈310 EC"
                        "（2026-12-04 实测）")

    else:
        _cost_chain_4(name, p, out, rows=rows, native_batch_min=native_batch_min)


def _cost_chain_4(name: str, p: dict[str, Any], out: dict[str, Any], *,
                 rows: int | None, native_batch_min: int) -> None:
    """巨型 if/elif/else 链第 4 段（原 elif 顺延，语义不变）。"""
    if name == "blocktrade.by_date":
        # 实测（2026-11-23 live，全量回补后 4,100 日 / 68 万行）：
        # 单日档点查 1,272~1,703 EC（按当日行数浮动，档内行数即读取量）。
        out.update(ec_lo=1_200, ec_hi=1_800, model="measured",
                   note="单日一档点查 ≈1,300~1,700 EC（2026-11-23 全量回补后实测）；"
                        "成本随当日大宗笔数浮动，非固定开销")
    elif name == "blocktrade.by_symbol":
        # 实测（2026-11-23 live）：冷 4,814 → 热 243 EC（数据版本键缓存）。
        out.update(ec_lo=240, ec_hi=4_900, model="measured",
                   note="单票历史：冷态 ≈4,800 EC（raw 按日分档，单票过滤需扫全档）、"
                        "复跑走数据版本键缓存 ≈240 EC；limit 越小冷态越省")
    elif name == "holdertrade.by_date":
        # 实测（2026-11-28 live，冷态逐档首查）：39 行 8,046 / 42 行 8,663 / 53 行
        # 11,289 / 72 行 16,072 / 74 行 16,611 EC ≈ 400 + 215 EC/行；复跑走结果缓存
        # ≈1,100~2,600（53 行热 1,447、93 行热 2,562）。
        out.update(ec_lo=1_000, ec_hi=18_000, model="measured",
                   note="单公告日一档：冷态 ≈200 EC/行 × 当日公告行数（2026-11-28 实测"
                        "39 行 8,046、53 行 11,289、74 行 16,611）；复跑走结果缓存"
                        "≈1,100~2,600 EC（53 行热 1,447）。成本随当日公告笔数浮动")
    elif name == "holdertrade.by_symbol":
        # 实测（2026-12-08 live，BSSAA 分档直读 + CONOF 适配版，script 5407f31f）：
        # 冷态 ≈300~353 EC/行（10 行 3,029 / 100 行 33,360 / 198 行 69,887）——
        # 大头是门面 fmt_maps 归一（~200/行）+ 适配 ~95/行；热态（数据版本键 +
        # fmt_maps 指纹缓存双命中）≈288 EC 平价。旧 raw 全市场档扫描冷态
        # （cap=100 83k / cap=200 14.3 万，扫描随全市场档量浮动）降 ~1.6~2×，
        # 且冷态成本变为行数的稳定线性函数。
        _hl = rows if (rows and rows > 0) else 100
        _hl = min(_hl, 200)
        out.update(ec_lo=int(500 + 150 * _hl), ec_hi=int(1_000 + 400 * _hl),
                   model="measured",
                   note=f"按 limit={_hl} 估算：冷态 ≈300~350 EC/行（2026-12-08 实测"
                        "10 行 3,029、100 行 33,360、198 行 69,887；归一+适配线性"
                        "主导）；复跑双缓存命中 ≈288 EC；服务端上限 200 条（超限"
                        "受控报错）；清洗滞后窗内最新公告以清洗落档为准")
    elif name == "option.contracts":
        # 实测（2026-11-30 live，script pipeline-6402 树）：标的 u 档按行计费，
        # 冷读 ≈700 EC/行——588000（1,452 行）首查实测触 1M 帽 ⇒ ≥690/行，
        # 510300（2,998 行）同样触帽；同标的复跑走结果 memo ≈194~290。
        # 返回「曾存在」合约全集（1,452~5,114 行，含已摘牌），行数不可调。
        out.update(ec_lo=200, ec_hi=1_000_000, model="measured",
                   note="冷态首查=标的 u 档冷读 ≈700 EC/行 × 合约全集（1.4k~5.1k 行），"
                        "普遍触单次 1M 封顶（2026-11-30 起计费封顶兜底）；复跑走 memo"
                        "≈200 EC。首查贵、复跑趋零——同一标的反复分析成本可忽略")
    elif name == "option.bars":
        # 实测（2026-11-30 live）：冷 ≈210 EC/行 + ≈1K 底（5 行 1,069、120 行
        # 25,458）；复跑走数据版本键 memo ≈236（与行数无关）。
        _ob = rows if (rows and rows > 0) else 20
        _ob = min(_ob, 1000)
        out.update(ec_lo=240, ec_hi=1_000 + 220 * _ob, model="measured",
                   note=f"按 limit={_ob} 估算：冷态 ≈210 EC/行 + ≈1K 底"
                        "（2026-11-30 实测 5 行 1,069、120 行 25,458）；"
                        "复跑走版本键 memo ≈236 EC；"
                        "begin/end 区间档首查多扫至 2000 行（读窗上界），"
                        "档位待 live 实测校准（批 4 验收补，防坑 9）；"
                        "同一「所×日」截面的首次物化为一次性大额成本"
                        "（2026-12-26 实测 8 合约首取累计 ~101K EC，物化后该所"
                        "该日全合约永久共用；批 4E 验收补 P3-3）")
    elif name == "option.chain":
        # 实测（2026-12-03 live，script@21c6de8f TOPK 前置后）：先对主档行做 O(n)
        # TOPK(cap) 选出目标合约再仅合并命中行，510050 limit=20 从旧 1M 封顶降至
        # 冷 94,543 EC、同日复跑命中 m_option_chain:v5 memo 仅 254 EC。
        _oc = rows if (rows and rows > 0) else 200
        _oc = min(_oc, 500)
        out.update(ec_lo=250, ec_hi=120_000 + 200 * _oc, model="measured",
                   note=f"limit={_oc}：2026-12-03 TOPK 前置优化后冷态约 9.5 万起（510050 "
                        "limit=20 实测 94,543 EC，视标的合约全集大小浮动）；"
                        "同日复跑命中结果 memo 仅 ≈254 EC")
    elif name == "futures.mapping":
        # 实测（2026-11-19 live）：窗口 13 行 冷 833 → 热 160 EC；
        # 全历史 4,287 行 冷 214,514 EC（CONOF 逐行计费），必须传窗口。
        out.update(ec_lo=160, ec_hi=5_000, model="measured",
                   note="按窗口行数：13 行冷 ≈833 / 热 ≈160 EC；"
                        "全历史 4,287 行冷 ≈21.4 万 EC——务必传 begin/end 收窄窗口")
    elif name == "futures.receipts":
        # 单 doc 点查（按月档，61 行）+ 月键 memo；实测前先给保守区间（2026-11-24 待 probe）。
        out.update(ec_lo=100, ec_hi=1_500, model="estimate",
                   note="按月单 doc 点查（≈61 品种），月键 memo 命中后近乎免费；"
                        "非逐日历史（上游按月 REPLACE 只留当月最后一日）")
    elif name == "futures.holding":
        # 实测（2026-11-24 live）：单日 10,532 行全量规范化 ≈121 万 EC；
        # 已改过滤下推（先按合约筛/截断再 CONOF），单合约会员行实测最多 90。
        _lim = min(int(p.get("limit") or 200), 500)
        out.update(ec_lo=200, ec_hi=3_000 + 120 * _lim, model="estimate",
                   note=f"过滤下推后按命中行规范化 ≈120 EC/行 × {_lim} 行；"
                        "单日全量 10,532 行 ≈121 万 EC（2026-11-24 实测）已避免；"
                        "单合约会员行实测最多 90")
    elif name == "futures.wsr":
        # 2026-12-24：过滤下推（symbol/exchange 在原始行层筛）+ memo v1 过滤面
        # 缓存（翻页切片近零成本）。live 实测（2026-12-24）：CU 面冷 ≈1.99 万 EC
        # （维护者重拍口径）、热面 ≈87 EC、offset=500 翻页 ≈79 EC；全市场
        # ~1,366 行/日（Phase 0 探针）。
        _lim = min(int(p.get("limit") or 200), 500)
        _sym = str(p.get("symbol") or "").strip()
        if _sym:
            out.update(ec_lo=200, ec_hi=4_000 + 120 * _lim, model="estimate",
                       note=f"品种过滤面 ≈23 行/日（CU 实测），命中行规范化"
                             f" ≈120 EC/行 × {_lim} 行；单品种仓库行实测最多 ~30")
        else:
            out.update(ec_lo=2_000, ec_hi=200_000, model="estimate",
                       note="全市场单日 ~1,366 行（2026-12-23 探针）全量规范化"
                            "十万级 EC；传 symbol 品种码或 exchange 可降 1-2 个量级")
    elif name == "futures.settle":
        _ct = str(p.get("contract") or "").strip()
        if _ct:
            out.update(ec_lo=200, ec_hi=8_000, model="estimate",
                       note="按合约代码前缀先过滤再规范化（前缀为空才规范化全量）")
        else:
            out.update(ec_lo=2_000, ec_hi=90_000, model="measured",
                       note="全市场单日 874 行规范化 ≈8.2 万 EC（2026-11-24 live）；"
                            "传 contract/品种前缀可降到数千 EC")
    elif name == "futures.inventory":
        # 实测（2026-12-15 live 实拍，RB limit=30）：8,893 EC（≈170 EC/行 + 档点查）；
        # 上游单品种最多约 65 行（窗口 ~15 个月但实测仅 ~65 交易日），按有效行数封顶。
        _lim = min(int(p.get("limit") or 500), 2000)
        _eff = min(_lim, 80)
        out.update(ec_lo=300, ec_hi=3_000 + 220 * _eff, model="measured",
                   note=f"实拍样本档（2026-12-15，RB limit=30 实付 8,893 EC）；单品种档点查 "
                        f"+ 按 limit={_lim} 取尾行规范化（有效行封顶 80 ≈170 EC/行）；"
                        "同版本参数复跑命中 memo 近零；上游仅约 15 个月历史")
    elif name == "futures.inventory_latest":
        # 实测（2026-12-15 live 实拍，全市场 79 品种）：6,547 EC。
        out.update(ec_lo=3_000, ec_hi=15_000, model="measured",
                   note="实拍样本档（2026-12-15，全市场 79 品种实付 6,547 EC）：读取各品种最新档"
                        "末行（只取末行不规范化全史），按 doc 版本指纹缓存；exchange 过滤可减少文档数")
    elif name == "futures.inventory_varieties":
        # 实测（2026-12-15 live 实拍，79 品种静态目录）：6,351 EC。
        out.update(ec_lo=2_000, ec_hi=15_000, model="measured",
                   note="实拍样本档（2026-12-15，79 品种目录实付 6,351 EC）：静态 79 品种目录"
                        "（无 store 读）；exchange 过滤只构造子集")
    elif name == "futures.contracts":
        # 实测（2026-12-21 live eval，生产同版 XS 函数）：1 行 244、50 行 5,487、
        # 500 行 53,637、1,000 行 107,137、全量 7,822 行 836,657 EC；
        # 冷读按输出行规范化约 137 + 107×行，无 memo；按实际 rows 或 limit 估档。
        _fc = rows if (rows and rows > 0) else int(p.get("limit") or 500)
        if not rows and p.get("contract_code"):
            _fc = 1
        _fc = min(max(_fc, 1), 10_000)
        out.update(ec_lo=137 + 106 * _fc, ec_hi=137 + 108 * _fc,
                   model="measured",
                   note=f"2026-12-21 live eval 实测：1 行 244、50 行 5,487、500 行 53,637、"
                        f"1,000 行 107,137、全量 7,822 行 836,657 EC；冷态约 "
                        f"137+107×{_fc}（按返回行号，无 memo）；"
                        "调大 Client(max_limit)/limit 前先看此行数成本")
    elif name == "futures.daily":
        # 模型口径同 futures.contracts（同 store.find + CONOF 逐行规范化）：
        # 冷读按输出行 ≈137 + 107×行；按实际 rows 或 limit 估档。
        # 待 live eval 实测后校准（2026-12-22 首版为同族类比模型）。
        _fd = rows if (rows and rows > 0) else int(p.get("limit") or 500)
        if not rows and (p.get("contract_code") or p.get("trade_date")):
            _fd = 1
        _fd = min(max(_fd, 1), 10_000)
        out.update(ec_lo=137 + 106 * _fd, ec_hi=137 + 108 * _fd,
                   model="measured",
                   note=f"按返回行数估档（同 futures.contracts 同族：store.find + "
                        f"逐行规范化）≈137+107×{_fd} EC；调大 Client(max_limit)/limit "
                        "前先看此行数成本")
    elif name == "futures.bars":
        # 实测（2026-11-23 live，store 直读 futures.query_bars）：
        # 1 行冷 317 / 6 行 947 / 21 行 2,844 / 250 行 31,691 EC
        # → 冷 ≈190 + 126×行；同日复跑命中数据版本键缓存 ≈135 EC（与行数基本无关）。
        # 门面已按 freq 硬顶行数（d 3000/w 600/m 300）。
        _freq = str(p.get("freq") or "d").strip().lower()
        _freq = {"day": "d", "daily": "d", "week": "w", "weekly": "w",
                 "month": "m", "monthly": "m"}.get(_freq, _freq) or "d"
        est = rows
        if est is None and p.get("begin") and p.get("end"):
            days = max(1, abs(_days_between(p["begin"], p["end"])) + 1)
            if _freq == "w":
                est = days // 7 + 1
            elif _freq == "m":
                est = days // 30 + 1
            else:
                est = days
        est = max(1, int(est or 120))  # 120 = bars 默认 n
        out.update(ec_lo=135, ec_hi=190 + 126 * est, model="measured",
                   note=f"store 直读按行计费：冷 ≈190+126×{est}≈{190 + 126 * est} EC、"
                        "同日复跑命中数据版本键缓存 ≈135 EC；"
                        "长区间建议 freq='m'（行数省 20 倍）")
    elif name in ("futures.snapshot", "futures.get"):
        # 实测（2026-11-23 live）：store 单行冷 317 EC、同日复跑 ≈135 EC。
        out.update(ec_lo=135, ec_hi=320, model="measured",
                   note="store 单行取数（最新一根）：冷 ≈317 EC、同日复跑 ≈135 EC"
                        "（数据版本键缓存）")
    elif name == "futures.query_bars":
        # 实测（2026-11-23 live，RB.SHF）：10 行冷 867、250 行冷 31,691 EC
        # → 线性 ≈128 EC/行（CONOF 逐行计费）；同日复跑命中数据版本键缓存 ≈135 EC。
        # 周期上限：日 5500 / 周 1200 / 月 360（缺省取满，超上限会被截到上限）。
        _period = str(p.get("period") or "D").strip().upper()[:1]
        _cap = {"W": 1200, "M": 360}.get(_period, 5500)
        n = rows if (rows and rows > 0) else _cap
        out.update(ec_lo=max(300, int(n * 128) - 450), ec_hi=int(n * 128) + 450,
                   model="measured",
                   note=f"按行数线性 ≈128 EC/行 × {n} 行（10 行冷 867、250 行冷 31,691 "
                        "实测）；同日复跑走数据版本键缓存 ≈135 EC——全历史长窗冷态"
                        "上万元 EC，按需传 limit 或 begin/end")
    elif name == "holdings.org_types":
        # 实测（2026-12-16 live，production eval metering）：6 EC——静态六类目录
        # （函数字面量），无 store 读、无缓存语义。
        out.update(ec_lo=1, ec_hi=10, model="measured",
                   note="静态六类机构目录实测恒 6 EC（无 store 读）")
    elif name == "holdings.main":
        # 实测（2026-12-16 live，production eval metering）：600519（68 行）与
        # 000001（90 行）三连复跑均恒 134 EC——索引键点查小档的固定成本，
        # 与行数/冷热复跑无关（此量级 memo 命中与全量重算同价）。
        out.update(ec_lo=100, ec_hi=400, model="measured",
                   note="单票点查+行规范化实测恒 ≈134 EC（68/90 行两票同价、冷热无差，"
                        "limit 只截尾不改取数面）；上限给到理论满档 162 行余量；"
                        "域测试 harness 冷 122,711 / 热 9,751 EC（含模块首次编译一次性成本）")
    elif name == "holdings.main_latest":
        # 实测（2026-12-16 live，production eval metering）：600519 截面 3 行 73 EC。
        out.update(ec_lo=50, ec_hi=150, model="measured",
                   note="单票最新报告期截面实测 ≈73 EC（600519 3 行；max 日期扫描在同一档内）")
    elif name == "spot.daily":
        # 实测（2026-12-16 live，production eval metering）：单桶 55 行 81 EC。
        out.update(ec_lo=50, ec_hi=200, model="measured",
                   note="单日桶点查+行规范化实测 ≈81 EC（55 行；非交易日空桶近零）；"
                        "同 version 复跑命中 memo 近零")
    elif name == "spot.latest":
        # 实测（2026-12-16 live）：最新桶 55 行 123 EC。
        out.update(ec_lo=80, ec_hi=300, model="measured",
                   note="最新桶（sort 1 次 + daily 点查）实测 ≈123 EC；日更后首次冷取")
    elif name == "spot.varieties":
        # 实测（2026-12-16 live，真实现直读 VAR_NAME）：热 50 EC（memo 命中）；
        # 冷 2,758 EC——冷态大头是**部署后首次调用的模块编译一次性成本**，
        # 非品种目录本身（同 release 内 daily=81 / latest=123 同档量级）。
        out.update(ec_lo=20, ec_hi=3_000, model="measured",
                   note="品种目录实测热 50 EC / 冷 2,758 EC（冷含部署后模块编译一次性）；"
                        "同 version memo 命中近零")
    elif name == "spot.series":
        # 实测（2026-12-16 live，铜 2026-11-01..12-14 31 桶）：20,751 EC ≈ 670 EC/桶。
        _lim = min(int(p.get("limit") or 500), 1500)
        _days = 120  # 缺省无窗口按保守 120 桶估（请传 begin/end 精确控窗）
        out.update(ec_lo=500, ec_hi=600 + 700 * _days, model="measured",
                   note=f"按窗口桶数线性 ≈670 EC/桶（31 桶实测 20,751 EC，limit={_lim}）；"
                        "无 begin/end 时全史 3,385 桶会被 1500 帽 fail-loud 引导分窗；"
                        "缓存键含最新桶 version——日更后首次重扫")
    elif name == "fund.holdings":
        # 实测（2026-12-17 live，production eval metering）：530010 全史 25 桶
        # 20 行冷 58,476 EC（全桶装载+规范化），同签名复跑命中 memo 2,662 EC。
        out.update(ec_lo=2_000, ec_hi=60_000, model="measured",
                   note="单基金全史冷 ≈58k EC（25 桶）；report_date 单期点查与 memo "
                        "复跑 ≈2-3k EC；limit 尾截不降装载成本——只取最新期用 "
                        "fund.holdings_latest")
    elif name == "fund.holdings_latest":
        # 实测（2026-12-17 live）：最新报告期截面 10 行 2,232 EC。
        out.update(ec_lo=1_000, ec_hi=3_000, model="measured",
                   note="末桶点查+截面规范化实测 2,232 EC；memo 命中近零")
    elif name == "fund.periods":
        # 实测（2026-12-17 live）：25 期目录 2,639 EC。
        out.update(ec_lo=1_000, ec_hi=3_000, model="measured",
                   note="全桶 (bucket,version) 签名+目录实测 2,639 EC；memo 命中近零")
    elif name in ("survey.stats", "survey.stat_events"):
        # 实测（2026-12-17 live，production eval metering）：000001 各 3 行 115 EC
        #（窗口 <14 个月、档小，单票点查同为 115）。
        out.update(ec_lo=50, ec_hi=300, model="measured",
                   note="统计腿单票点查实测 115 EC（limit≤1000 行级放大有限）；"
                        "同 version memo 命中近零")
    elif name in ("survey.detail", "survey.detail_events"):
        # 实测（2026-12-17 live）：detail 2 行（CONTENT 全文）/detail_events 3 活动
        # 均 590 EC——明细腿档行带问答全文，单票整档装载 ≈0.6k EC。
        out.update(ec_lo=200, ec_hi=1_000, model="measured",
                   note="明细腿单票点查实测 590 EC（CONTENT 行较重）；limit 500 上限"
                        "时按行数近线性；同 version memo 命中近零")
    elif name == "bank.metric_ids":
        # 实测（2026-12-22 live，production eval metering）：9 EC——函数字面量目录，
        # 无 store 读、无缓存语义（同 holdings.org_types 量级）。
        out.update(ec_lo=1, ec_hi=20, model="measured",
                   note="静态 10 条指标目录实测恒 9 EC（零 store 读）；复跑同价无 memo")
    elif name == "bank.metrics":
        # 实测（2026-12-22 live，**上游出口归一改造前基线**）：600036/601288/000001
        # 各 10 行 610~620 EC。改造后不增读（同一次 find 取全部字段），出口只做纯换算。
        out.update(ec_lo=400, ec_hi=1_500, model="measured",
                   note="单家单期 10 行点查实测 ≈610 EC（2026-12-22 三票复验）；"
                        "一期一 find、出口纯换算无额外读；复跑同价（无 memo）")
    elif name == "bank.series":
        # 实测（2026-12-22 live，改造前基线）：单指标 5 期 328 EC。金额指标改造后
        # 追加 1 次 total_loans 批读（逐期判单位）——按同档单价估 ≈+150 EC。
        out.update(ec_lo=200, ec_hi=1_200, model="measured",
                   note="单票单指标 5 期点查实测 328 EC（2026-12-22）；金额指标多一次"
                        "同票批读判单位（≈+0.2k）；无跨票扫描")
    elif name == "bank.board":
        # 实测（2026-12-22 live，改造前基线）：39 行全行业 = 3,131 EC（率类）/
        # 3,167 EC（金额类）；金额指标改造后再多一次 total_loans 全期扫描 ≈+0.3k。
        # 成本大头是逐行规范化 + 名称查询，不是行数本身。
        out.update(ec_lo=2_000, ec_hi=8_000, model="measured",
                   note="全行业 39~40 行横截面实测 3.1k EC（2026-12-22）；金额指标多"
                        "一次同票批读判单位；与 metric_ids 不同**有 store 全期扫描**")
    elif name.startswith(("fx.", "reserve.")):
        # 实测（2026-11-23 部署后 probe，全部取 metering.ec_cost）：
        #   fx.history 冷/热均 85；fx.list 61（含整表缓存）；reserve.asof 102；
        #   reserve.list 67；reserve.query(12期) 冷 889 → 热 90；
        #   fx.query_bars(100行) 冷 1,901 → 热 111（数据版本键缓存）。
        # 共同点：**缓存命中后基本恒定**（1 行探针 + memo 命中），冷态才有
        # 下行数相关的取数成本——与 K 线类「按行线性」不同，勿套 EC_PER_ROW。
        if name in ("fx.list",):
            out.update(ec_lo=61, ec_hi=61, model="measured",
                       note="整表版本键缓存后恒定 ≈61 EC（命中零探测；冷首次含 16 币种探测）")
        elif name == "fx.rate":
            out.update(ec_lo=147, ec_hi=147, model="measured",
                       note="单次 store.query 取 1 行 ≈147 EC")
        elif name == "fx.history":
            out.update(ec_lo=85, ec_hi=85, model="measured",
                       note="数据版本键缓存后恒定 ≈85 EC（n 大小不改变成本；冷首次同价）")
        elif name in ("fx.query_bars", "fx.bars"):
            out.update(ec_lo=111, ec_hi=1_901, model="measured",
                       note="区间读面：冷态按行数（100 行 ≈1,901 EC）→ 热态走数据版本键"
                            "缓存 ≈111 EC")
        elif name == "reserve.asof":
            out.update(ec_lo=102, ec_hi=102, model="measured",
                       note="单期储备最新值（单次 store.query）≈102 EC")
        elif name == "reserve.list":
            out.update(ec_lo=67, ec_hi=67, model="measured",
                       note="整表缓存后恒定 ≈67 EC（4 项探测仅首次）")
        else:  # reserve.query
            out.update(ec_lo=90, ec_hi=889, model="measured",
                       note="月频时序：冷态 ≈889 EC（12 期）→ 热态 ≈90 EC（数据版本键缓存）")
    elif name.startswith("fred."):
        # 实测（2026-11-23 部署后 metering.ec_cost，cn 客户端）：
        #   topics 408（静态包，但 xs.call 加载本身计费）/ search 1,324（同）/
        #   series_meta 746 / points(20行) 冷 986 → 热 92 / 窗口 2 年 7 行 394。
        # 2026-11-23 review 修正：行内组装从逐行 append 改为 CONOF/CONFT 向量化
        # （append 深拷贝是 O(n²)），实测重标 45 EC/行（500 行 22,619 / 2,000 行
        # 90,180 / 10,000 行 450,509，线性 ≈45 EC/行 + ~2,000 固定）。
        # 热态仍恒定 ≈92 EC（数据版本键缓存命中后不组装）。
        if name == "fred.topics":
            out.update(ec_lo=408, ec_hi=408, model="measured",
                       note="静态主题包直读，恒定 ≈408 EC（xs.call 加载计费，无 store 取数）")
        elif name == "fred.search":
            out.update(ec_lo=1_324, ec_hi=1_324, model="measured",
                       note="在 88 条精选内匹配，实测 ≈1,324 EC（含中文名/说明包加载）")
        elif name == "fred.series_meta":
            out.update(ec_lo=746, ec_hi=746, model="measured",
                       note="1 行探针判 has_data + 目录元信息单查，实测 ≈746 EC")
        else:  # fred.points_asc
            n = rows if (rows and rows > 0) else 500
            if n > 10_000:
                n = 10_000  # store 单次硬顶，更大的 limit 不会多拿行
            cold = 2_000 + int(n * 45)
            out.update(ec_lo=92, ec_hi=cold, model="measured",
                       note=f"冷态 ≈45 EC/行 + ~2,000 固定（实测 500 行 22,619、"
                            f"2,000 行 90,180、10,000 行 450,509），{n} 行 ≈{cold}；"
                            "**复跑恒定 92 EC**（数据版本键缓存）。上限 10000 行"
                            "（store 单次硬顶）；更长历史按 begin/end 分段各取一次"
                            "（2 年 7 行仅 394 EC）")
    elif name.startswith("pdf_doc."):
        # 实测（2026-11-19 live）：search 5 行 ≈836 EC（含 fmt_one 组装，
        # 无结果缓存，复跑同价）；find_by_key/status/read_* 单行点查数百 EC。
        if name == "pdf_doc.search":
            n = rows if (rows and rows > 0) else 20
            out.update(ec_lo=int(n * 150), ec_hi=int(n * 200) + 200, model="measured",
                       note=f"按命中行 ≈150~200 EC/行 × {n} 行（含元数据组装，"
                            "无结果缓存，复跑同价）；正文不在 search 返回里")
        else:
            out.update(ec_lo=200, ec_hi=1_200, model="measured",
                       note="单文档点查/正文预览 ≈200~1,200 EC（正文越长越高）")
    elif name.startswith("valuation.daily_basic"):
        # 实测（2026-11-19 生产 probe，全部取 metering.ec_cost）：
        # **单票 + begin/end**：读窗按 kernel window 锚下推，只扫窗口覆盖的日文档
        #   实测 1 日 578、13 日 962、1 年 8,626 → ≈550 + 22 EC/自然日
        # **单票无 begin/end**：读 DEFAULT_LIMIT(1,500) 日文档后客户端过滤
        #   全量 727 文档 = 23,414 EC
        # **多票（daily_basic_multi）**：一次 eval 内逐票扫 per-symbol 物化表，
        #   EC 按票计价。18 天窗口实测 1→674 / 5→2,858 / 10→5,588 / 30→16,521
        #   / 50→26,625；span 1/90 的 5 票为 1,401 / 10,218。
        #   统一拟合：total ≈ 150 + 票数 × (230 + 20 × 自然日跨度)，
        #   上表全部落点误差 <12%。
        #   批量只省请求调度，**不省算力**。此前本分支忽略 syms，多票预估
        #   算的是单票价（低估一个数量级以上）——预估失真比没有预估更危险。
        b, e = p.get("begin"), p.get("end")
        span = max(1, abs(_days_between(b, e)) + 1) if (b and e) else 0
        syms = p.get("syms") or p.get("symbols") or []
        n_syms = max(1, len(syms)) if isinstance(syms, (list, tuple)) else 1
        if b or e:
            base_lo = 150 + n_syms * (230 + 20 * span)
            out.update(ec_lo=int(base_lo * 0.75), ec_hi=int(base_lo * 1.7),
                       model="measured")
        else:
            out.update(ec_lo=20_000 * n_syms, ec_hi=26_000 * n_syms,
                       model="measured")
        if n_syms > 1:
            out["note"] = (
                f"多票 ×{n_syms}：EC 按票计价（18 天窗口边际 ≈550 EC/票），"
                f"合计 ≈{out['ec_lo']:,}~{out['ec_hi']:,} EC。"
                "批量只省请求调度，**不省算力**；大清单建议先小样本确认口径")
        elif b or e:
            out["note"] = (
                f"读窗已下推（kernel window 锚）：按窗口自然日跨度 ≈{span} 天文档，"
                "≈550 EC 地板 + ≈22 EC/日；实测单日 578、13 日 962、1 年 8,626 EC。"
                "**不给 begin/end 时仍是全表扫 ≈23,414 EC**（727 文档），区间查询务必传"
            )
        else:
            out["note"] = (
                "不给 begin/end = 全表扫（1,500 日文档上限）≈23,414 EC（2026-11-19 实测）；"
                "传 begin/end 会下推读窗、成本随窗口走（单日 ≈578、13 日 ≈962 EC）"
            )



    else:
        _cost_chain_5(name, p, out, rows=rows, native_batch_min=native_batch_min)


def _cost_chain_5(name: str, p: dict[str, Any], out: dict[str, Any], *,
                 rows: int | None, native_batch_min: int) -> None:
    """巨型 if/elif/else 链第 5 段（原 elif 顺延，语义不变）。"""
    if name.startswith("indices.trend"):
        out.update(ec_lo=1, ec_hi=50, model="cache_hit",
                   note="只读预热缓存；未命中返回 ok=False（不现算、不产生 EC）")
    elif name in ("margin.universe", "margin.market_summary"):
        # 实测（2026-11-17 live）：市场级两融按行物化 ≈100~115 EC/行
        is_univ = name.endswith("universe")
        per = 112 if is_univ else 101
        n = rows if (rows and rows > 0) else (4010 if is_univ else 60)
        out.update(ec_lo=int(n * per * 0.9), ec_hi=int(n * per * 1.1),
                   model="rows_per_symbol",
                   note=(f"≈{per} EC/行 × {n} 行（市场级逐行物化）；"
                         + ("全量名单 ≈4,010 行 ≈45 万 EC，按需传 limit 可线性降低"
                            if is_univ else
                            "默认 60 行 ≈6 千 EC；跨交易所同日并存，每行一个 (日期,交易所)")))
    elif name.startswith("dividend.rating") or name.startswith("income.rating_rows"):
        # 实测（2026-11-20 live，循环去 DEFAULT 化后）：memo 直读 + 全表过滤遍历为主成本
        #   top20 无行业过滤 54,277 / top100+grade 67,123 / 行业过滤早停 17,537
        out.update(ec_lo=15_000, ec_hi=70_000, model="measured",
                   note="memo 直读零冷算（全市场评分在 cron 物化侧分 5 片防 fuel 顶）"
                        "≈15k~70k EC（2026-11-20 实测：top20 全量 54k、top100 67k、"
                        "行业过滤早停 17k）。COLD_CACHE（cron 未就绪）显式失败。"
                        "老口径现场重算全市场评分曾 95 万 EC/次——已由服务端直读替代，"
                        "AI 勿自行重算榜单")
    elif name.startswith("dividend.diagnose") or name.startswith("income.diagnose"):
        # 实测（2026-11-20 live）：INDEX_ROW_VALUES_MANY_SPEC 原生批量 + 榜内 rank 映射
        #   批量档 2 票 21,688（≈11k/票）；deep 档单票（含分红史/方案逐票读）28,462
        n_syms = 1
        s = p.get("symbols") or p.get("symbol")
        if isinstance(s, (list, tuple)):
            n_syms = max(1, len(s))
        out.update(ec_lo=10_000 * n_syms, ec_hi=35_000 * n_syms, model="measured",
                   note=("原生批量 ≈10k EC/票 + 榜内 rank 映射（2 票实测 21.7k）；"
                         "deep 档 include_history=True 逐票加分红史/方案读 ≈28k/票。"
                         "批量一次调用，勿逐票循环"))
    elif name.startswith("dividend.calendar") or name.startswith("income.calendar_events"):
        # 实测（2026-11-20 live）：当月窗口 19,535（147 事件 + 全票指标 enrich）
        out.update(ec_lo=15_000, ec_hi=45_000, model="measured",
                   note="store 窗口查 + 逐票指标 enrich ≈15k~45k EC（当月实测 19.5k /"
                        " 147 事件）；窗口越宽事件越多，建议按月查询")
    elif name.startswith("dividend.decomp") or name.startswith("income.decomp"):
        # 实测（2026-11-20 live）：热态 ≈9.9k/票线性（月 K 双序列 + AT 锚点序列）。
        # **冷首查尖刺**：AT 锚点指标序列（$PE_TTM/$BONUS_RATE_TTM 月频）首查物化——
        #   600036 217k（2026-11-20）；2026-12-05 decomp_one 复测 600900(3y) 208k、
        #   600519(10y) 720k，复查即热 35k。上界按实测最大尖刺 720k 留量。
        n_syms = 1
        s = p.get("symbols") or p.get("symbol")
        if isinstance(s, (list, tuple)):
            n_syms = max(1, len(s))
        out.update(ec_lo=int(8_000 * n_syms),
                   ec_hi=int(max(15_000, 720_000) * n_syms), model="measured",
                   note=("热态 ≈10k~35k EC/票 线性（≤10 票一次调用）；**AT 锚点指标"
                         "序列首查有冷物化惩罚，单票尖刺实测 20.8 万~72 万 EC，"
                         "复查即热**，上界按尖刺留量。次新股 K 线覆盖不足 ok=false "
                         "如实呈现"))
    else:
        out["note"] = ("暂无该接口的成本模型：EC 按实际计算量计费，随数据量与缓存冷热浮动，"
                       "未实测前不编造数字。可用 cli.last_ec_cost 观测本次实际消耗；"
                       "维护者对账入口见 tools/audit_ec.py。")


def apply_cost_model(name: str, p: dict[str, Any], out: dict[str, Any], *,
                     native_batch_min: int = 3) -> dict[str, Any]:
    """按名字分派成本模型，原地写 out 并返回。name 需已过别名归一。"""
    if _cost_pre_rows(name, p, out):
        return out
    limit = p.get("limit") or p.get("n") or p.get("lim")
    rows = None
    try:
        rows = int(limit) if limit is not None else None
    except (TypeError, ValueError):
        rows = None
    if _cost_rows_anchor(name, p, out, rows=rows,
                         native_batch_min=native_batch_min):
        return out
    _cost_chain_1(name, p, out, rows=rows,
                  native_batch_min=native_batch_min)
    return out
