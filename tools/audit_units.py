"""单位口径审计：跨接口一致性核验（cross）+ 全量接口逐字段单位矩阵（matrix）。

维护者命令（联网）：
    python tools/audit_units.py                       # cross：样本宇宙 + 跨接口一致性（默认）
    python tools/audit_units.py matrix                # matrix：113 核心接口逐字段单位审计
    python tools/audit_units.py matrix --only equity  # 只跑某域
    python tools/audit_units.py matrix --refresh      # 忽略缓存重取

离线（不联网、不需要凭证，可在 CI 里跑）：
    python tools/audit_units.py drift                 # 目录声明 vs 上游的静态漂移
    python tools/audit_units.py drift --json         # 机器可读报告

drift 比对三类：returns_shape 字段集（悬空声明）、markets 可用性（指标码市场声明
覆盖率）、checks 适用性（不变量是否注册 / percent 是否配量级守护）。
ERROR 影响退出码；markets 覆盖率与 shape 覆盖上游属 INFO（P2 跨仓待办），不拦门禁。

SDK 默认调用路径（call() / indicator.get）已内置换算 + 量级守护 + 行内不变量。
cross 在其之上补**跨接口**一致性核验（数据是否对所有公司同口径，而非单一样本）。
matrix 以 `_units="native"` 逐接口取脚本原值，对每个数值字段给出判定：
  DECLARED      换算声明与样本一致（native ≈ 基础单位 × 因子）；只证明
                声明自洽，不证明声明本身正确
  RANGE-CONSISTENT 已声明 ranges 且实测全部界内；只证明没有量级突变，
                不证明单位、币种或业务语义，必须另有独立锚点才可算核验
  WRONG-DECL    已声明但原值已是基础单位（换算会把值弄错）→ 修声明
  FIX-PERCENT   未声明但证据指向百分数 → 补 units: percent
  DECIMAL-RAW   未声明、实测已是小数/元等基础单位 → 建议补 ranges 固化
                （补界后归 RANGE-CONSISTENT；这是量级观察，不是口径核验）
  RAW-NOTED     披露原文口径存疑（万/元两说等）→ 保持原值 + notes 说明；
                补量级界不消解口径存疑，定性后才翻
  OUT-OF-RANGE  实测越出已声明 ranges（运行时将 DataError）→ 放宽界或修数据
                （与 WRONG-DECL 同级：声明错误，退出码 1）
  NO-DATA       样本标的下无数据（不代表能力缺失）
报告写 .internal/UNIT_AUDIT.md；原始响应缓存 .internal/audit-cache/（断点续跑省额度）。
存在 WRONG-DECL/OUT-OF-RANGE 时退出码 1；FIX-PERCENT/RAW-NOTED 属发现项，不影响退出码。
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import wmshare
from wmshare import DataError

DEFAULT_UNIVERSE = ["600519", "601318", "300750", "688981", "601857"]
DEFAULT_ETF = "510300"
METRIC_CODES = [
    "$CLOSE_LAST", "$MV_LAST", "$MV_FREE_LAST", "$AMOUNT_LAST",
    "$BONUS_TTM", "$BONUS_RATE_TTM_LAST", "$ROE_TTM_LAST", "$TL_RATE_LAST",
    "$TR_TTM_LAST", "$NP_TTM_LAST",
]

# AMOUNT_LAST（live 截面）与 EOD bars amount 的时间戳不同，只校验同量级（同为中心元）
AMOUNT_SCALE_RATIO = (0.02, 50.0)

REPO = Path(__file__).resolve().parents[1]
CACHE_DIR = REPO / ".internal" / "audit-cache"
REPORT_PATH = REPO / ".internal" / "UNIT_AUDIT.md"
THROTTLE_SEC = 0.4

# ---- matrix：live 合法样例参数（对齐 tests/test_contract.py SAMPLES，但值必须真实可取） ----
SAMPLE_PARAMS: dict[str, object] = {
    "sym": "600519",
    "syms": ["600519"],
    "stock_code": "600519",
    "category": "回购",
    "date": "2026-06-30",
    "domain": "fin.income_statement",
    "type_key": "annual",
    "type_regex": "年报",
    "window": "3y",
    "from_date": "2026-01-01",
    "to_date": "2026-03-31",
    "limit": 5,
    "market": "cn",
    "min_chg": 0.01,
    "idx": None,
    "key": "index.hs300",
    "kind": "annual",
    # 2026-12-17 填参修复（此前 25 个 ERR 面的一半根因是标量/数组类型错填）：
    "annual": 2025,            # 股本变动/高管变动等报告期（int 非字符串）
    "codes": ["$ROE_TTM_LAST"],  # 指标码数组（metric.history）
    "symbols": ["600519"],     # 批量标的数组（income.decomp 等）
    "n": 30,                   # 近 N 条（cbond.history 等）
    "ind": "S48",              # 行业节点（stocks.industry_members）
}
# 域级客户端与标的覆盖（intl 按市场路由；indices 用 cn 客户端 + 指数键）
MATRIX_OVERRIDES: dict[str, dict] = {
    # catalog_name 前缀 → {"market": ..., "sym": ...}
    "intl.query_ccass": {"market": "hk", "sym": "00700"},
    "intl.query_shareholders": {"market": "hk", "sym": "00700"},
    "intl.query_org_rating": {"market": "hk", "sym": "00700"},
    "intl.query_profit_forecast": {"market": "hk", "sym": "00700"},
    "intl.query_sellshort": {"market": "hk", "sym": "00700"},
    "intl.issue_info": {"market": "us", "sym": "BRK_B"},
    # 2026-12-17 定界刷新批（2b）：ERR 面按 api_pack_samples 已验证 kwargs 定向
    # 填参（此前必填缺失是 macro 11 面 ERR 的根因）；cbond.history 压 n=5
    # （n=30 实测 37.6 万 EC/次，压后 ≈6 万且成功后落缓存）
    "macro.query": {"code": "$CPI", "n": 6},
    "macro.asof": {"code": "$CPI"},
    "macro.spots": {"code": "$GDP", "n": 4},
    "macro.sampling_of": {"code": "$GDP"},
    "macro.bond_curve": {"curve_name": "中债国债收益率曲线", "tenor": "10年"},
    "macro.avc_monthly": {"category": "消费级摄像头", "field": "volume"},
    "macro.chinaiol_monthly": {"category": "洗衣机", "field": "volume"},
    "macro.nev_monthly": {"brand": "零跑", "field": "sales"},
    "macro.nev_weekly": {"brand": "零跑", "field": "sales"},
    "macro.phone_share": {"brand": "小米", "field": "share"},
    "macro.cpca_top": {"manufacturer": "比亚迪汽车", "field": "wholesale"},
    "option.contracts": {"underlying": "510050.SH", "date": None},
    "option.chain": {"underlying": "510050.SH", "limit": 20, "date": None},
    "option.bars": {"contract": "10004567.SH", "limit": 20},
    "kline.min_bars_coarse": {"scale": 15, "limit": 10},
    "cbond.call_hits": {"code": "113050", "trig": 130.0},
    "cbond.history": {"code": "123291", "n": 5},
    # 2c-live（2026-12-17）：NO-DATA/SAMPLE-NULL 面换真参/换票。参数名=inventory 名，
    # 值取自 api_pack_samples 已验证 kwargs 对映（symbol→sym/code/stk 按 inventory
    # 改写）；事件面样本换事件-rich 票（600376=2026-12-16 涨停探针票、000530=龙虎榜
    # 常客样例票、000333=回购/理财票、600567=契约套利样例票）；EOD 当日行
    # （moneyflow net_mf/live）盘中取样恒空，属诚实空，2d 收尾若盘后复拍
    "futures.query_bars": {"sym": "RB.SHF"},
    "futures.holding": {"contract": "CU", "date": None},
    "futures.settle": {"contract": "CU", "date": None},
    "futures.mapping": {"sym": "RB.SHF", "begin": "2025-01-01", "end": "2026-12-01"},
    "futures.inventory": {"symbol": "RB"},
    "gold.bars": {"code": "Au99.99"},
    "gold.query_bars": {"code": "Au99.99"},
    "fx.rate": {"ccy": "USD"},
    "fx.history": {"ccy": "USD", "n": 30},
    "fx.query_bars": {"ccy": "USD", "begin": "2026-01-01", "end": "2026-03-31", "limit": 10},
    "fred.points_asc": {"id": "DGS10"},
    "reserve.query": {"kind": "forex", "n": 12},
    "reserve.asof": {"kind": "forex"},
    "macro.intel_list": {"family": "cpcatop"},
    "macro.intel_series": {"family": "cpcatop", "name": "比亚迪汽车", "metric": "wholesale", "n": 12},
    "notice.query_by_symbol": {"sym": "600519", "window": "6m", "type_regex": ""},
    "notice.query_find": {"from_date": "2026-10-01", "to_date": "2026-12-17", "type_regex": ""},
    "notice.query_on_date": {"date": "2026-04-30", "type_regex": ""},
    "notice.type_regex": {"key": "buyback"},
    "notice.signal_has_buyback": {"sym": "000333"},
    "notice.signal_has_reduction": {"sym": "000530"},
    "toplist.by_date": {"trade_date": "2026-12-16"},
    "toplist.seats_by_date": {"trade_date": "2026-12-16"},
    "toplist.by_symbol": {"sym": "000530"},
    "toplist.seats_by_symbol": {"sym": "000530"},
    "blocktrade.by_date": {"trade_date": "2026-12-16"},
    "holdertrade.by_date": {"ann_date": "2026-12-16"},
    "limitlist.by_date": {"trade_date": "2026-12-16"},
    "board.moneyflow": {"src": "ths_concept", "trade_date": "2026-12-16"},
    "board.moneyflow_last": {"src": "ths_concept"},
    "board.concept_members": {"name": "白酒"},
    "board.limit_pool_by_symbol": {"sym": "600376"},
    "kline.screen_limit_up": {"sym": "600376"},
    "kline.screen_limit_down": {"sym": "600376"},
    "kline.screen_above_ma20": {"sym": "600376"},
    "kline.screen_ma60_up": {"sym": "600376"},
    "kline.screen_breakout_ma20": {"sym": "600376"},
    "kline.screen_momentum_20d": {"sym": "600376"},
    "kline.screen_pullback_20d": {"sym": "600376"},
    "kline.screen_volume_spike": {"sym": "600376"},
    "kline.is_etf": {"sym": "510300"},
    "calendar.days": {"begin": "2026-01-01", "end": "2026-03-31"},
    "calendar.is_open": {"date": "2026-01-05"},
    "text.irm_qa": {"date": ""},
    "text.biz_review": {"symbol": "600519"},
    "cbond.of_stock": {"stk": "300181"},
    "cbond.query": {"sym": "113649"},
    "cbond.kline_window": {"code": "123291", "n": 5},
    "cbond.terms": {"code": "123291"},
    "cbond.counts": {"code": "123291"},
    # 2026-12-17 live 复核：127119（test_live 锚）与 113071/113050/123291 在 prod/test 均返空对象——
    # 上游持有人报告当前无数据（非换票可解），留 NO-DATA 待上游回补
    "cbond.holders": {"code": "127119"},
    "cbond.latest_share": {"code": "127110"},
    "cbond.price_steps": {"code": "113050", "limit": 5},
    "equity.query_exec_change_at": {"sym": "000002", "annual": 2024, "sampling": "Q4"},
    "equity.query_pledge_detail": {"sym": "000001"},
    "equity.query_national_team": {"sym": "000001"},
    "equity.query_release_batches": {"sym": "001389", "limit": 60},
    "equity.query_release": {"sym": "000002"},
    "equity.query_buyback_detail": {"sym": "000333"},
    "equity.query_guarantee": {"sym": "000002"},
    "equity.query_litigation": {"sym": "000002"},
    "equity.query_wealth_mgmt": {"sym": "000333"},
    "equity.query_contract_stats": {"sym": "000002"},
    "equity.query_contracts": {"sym": "000002"},
    "financing.preshares": {"sym": "000001"},
    "financing.bonds": {"sym": "000001"},
    "equity.query_capital_change_at": {"sym": "000002", "annual": 2025, "sampling": "Q4"},
    "equity.query_release_holders": {"sym": "000002"},
    "workout.query": {"sym": "600567"},
    "pdf_doc.find_by_key": {"file_key": "acb0f2ac48b25e57d49e8b89aeebd933202ea3b6"},
    # 2026-12-17 live 复核：find_by_url 对 find_by_key 返回的 source_url/oss_url 均返 None
    # （prod/test 同）——上游按 URL 反查失效；不设 override 以免假装清账，留 NO-DATA 待上游修复
    "intl.hk_hold": {"market": "hk", "sym": "00700"},
    "intl.query_filings": {"market": "us", "sym": "AAPL", "begin": "2026-08-01", "end": "2026-11-30"},
    "intl.holdings13f_holders": {"market": "us", "sym": "AAPL"},
    "bonus.dps_rpt": {"sym": "600519"},
    "bonus.snapshot_yield_ttm": {"sym": "600519"},
    "bonus.snapshot_payout_ttm": {"sym": "600519"},
    "bonus.screen_quality": {"sym": "600376"},
    "bonus.screen_high_yield": {"sym": "600376"},
    "bonus.screen_undervalued_yield": {"sym": "600376"},
    "forecast.disclosure_next": {"sym": "600519"},
}
SPECIAL_PROBES = ("指标代码直查", "指标代码批量直查", "组合接口（宿主 HIST_STATS）",
                  "bonus.query_*_window", "kline.query_bars[_adj]")

# 字段名 → 比例语义提示（判定用；大小写不敏感子串）
RATIO_NAME_HINTS = ("ratio", "pct", "tsr", "percent", "rate", "ratio_")
# 比例名排除词："modifiedDuration" 的子串 "ratio"（duRATIOn）会误命中比例名——
# 久期语义=年，2026-12-17 FIX-PERCENT 误报根因（cbond.board/latest_quotes）
RATIO_NAME_EXCLUDES = ("duration",)
MONEY_NAME_HINTS = ("amt", "amount", "balance", "total", "salary", "deal", "profit",
                    "revenue", "cost", "tr", "buy", "sell", "net", "mv", "cap")

# 字段级豁免（cat_name, field）→ 说明：raw-only 字段不补声明。
# hold_ratio_cn 仅存在于 raw 视图、fmt 层已剥离，门面合同无此字段（d05b695 定性）；
# 换样本/refresh 都消不掉（上游 raw 持续返回），必须显式豁免。
MATRIX_FIELD_EXEMPTS: dict[tuple[str, str], str] = {
    ("kline.query_last", "hold_ratio_cn"):
        "raw-only 豁免（d05b695：fmt 层已剥离、门面合同无此字段，不补声明以免悬空）",
    ("kline.query_last", "turnover_rate"):
        "raw-only 豁免：store.latest 原行附带列，合同 shape（9 键）无此字段；"
        "同口径换手率界已在 fund.valuation turnover_rate [0,2] 声明",
    ("kline.query_last_live", "mv_free"):
        "raw-only 豁免：快照行附带列，inventory shape（10 键）无此字段；"
        "同口径总市值界同域 snapshot.mv [0,1e13] 已声明",
    ("kline.query_last_live", "turnover_rate"):
        "raw-only 豁免：同 query_last.turnover_rate（shape 无此字段）",
    ("sw.valuation", "mv"):
        "raw-only 豁免：上游原键 mv 经 fmt 投影为 market_value（shape 键）且已有界 "
        "[0,1e14]；raw 键不在合同 shape，补声明会悬空（drift WARN）",
    # cbond 盘中 overlay 条件列（bondPercent 仅 live 命中、正股五键仅实时盘有值）：
    # 76 键合同不含这些条件列，补声明悬空；同键量级界已在 board 面声明
    ("cbond.latest_quotes", "bondPercent"): "盘中 overlay 条件列，界见 cbond.board",
    ("cbond.latest_quotes", "stockDiv"): "实时正股 overlay 条件列，界见 cbond.board",
    ("cbond.latest_quotes", "stockMv"): "实时正股 overlay 条件列，界见 cbond.board",
    ("cbond.latest_quotes", "stockPb"): "实时正股 overlay 条件列，界见 cbond.board",
    ("cbond.latest_quotes", "stockPe"): "实时正股 overlay 条件列，界见 cbond.board",
    ("cbond.of_stock", "bondPercent"): "盘中 overlay 条件列，界见 cbond.board",
    ("cbond.of_stock", "stockDiv"): "实时正股 overlay 条件列，界见 cbond.board",
    ("cbond.of_stock", "stockMv"): "实时正股 overlay 条件列，界见 cbond.board",
    ("cbond.of_stock", "stockPb"): "实时正股 overlay 条件列，界见 cbond.board",
    ("cbond.of_stock", "stockPe"): "实时正股 overlay 条件列，界见 cbond.board",
    # rptdom 源生键（revenue/gross_margin/pct 等）随 domain 不同逐域变化，
    # 合同「不逐键枚举」（segments.collection boundary 已声明）；清洗口径列
    # tr/cost/ratio 已有界
    ("segments.collection", "pct"): "rptdom 源生键（不逐键枚举纪律），界见 rows[].ratio",
    ("segments.collection", "revenue"): "rptdom 源生键（不逐键枚举纪律），界见 rows[].tr",
    # workout.board deals[] 为要约条款行（43 行缓存实测合同稳定），但 catalog
    # shape 只信封级声明（as_of/deals/quotes）；行字段合同批次另行收编
    ("workout.board", "exchangeRatio"): "deals[] 行字段未逐键枚举（信封级 shape）",
    ("workout.board", "cashOption"): "deals[] 行字段未逐键枚举（信封级 shape）",
    ("workout.board", "offerPrice"): "deals[] 行字段未逐键枚举（信封级 shape）",
    # store.latest / 快照原行附随列（合同 9/10 键外）：口径同 hold_ratio_cn
    ("kline.query_last", "chg"): "raw 附随列（store.latest 原行，合同 shape 无）",
    ("kline.query_last", "annual"): "raw 附随列（store.latest 原行，合同 shape 无）",
    ("kline.query_last", "hold_volume_cn"): "raw 附随列（store.latest 原行，合同 shape 无）",
    ("kline.query_last", "midx"): "raw 附随列（store.latest 原行，合同 shape 无）",
    ("kline.query_last", "samplingTs"): "raw 附随列（Unix 秒时间戳，合同 shape 无）",
    ("kline.query_last", "samplingType"): "raw 附随列（采样档位码，合同 shape 无）",
    ("kline.query_last", "timestamp"): "raw 附随列（Unix 毫秒时间戳，合同 shape 无）",
    ("kline.query_last_live", "amplitude"): "raw 附随列（振幅，合同 shape 无）",
    ("kline.query_last_live", "change"): "raw 附随列（涨跌额，合同 shape 无）",
    ("kline.trades_today", "price"):
        "raw 键 price 经门面投影为 last_price（shape 键已有界）；raw 键补声明悬空",
    # 分红日历 events 行的清洗层透传原键（合同只声明五日期键，其余透传）
    ("income.calendar_events", "dps"): "清洗层透传原键（每股分红，元/股）",
    ("income.calendar_events", "transfer"): "清洗层透传原键（送转比例）",
    # 长表形态：ranges 按 field 值作用（units.py 长表双键自限，pe_ttm 等 10 字段
    # 均有界），value 列本身量纲随 field，不设标量界
    ("valuation.daily_basic", "value"): "长表值列（量纲随 field；ranges 按 field 名作用）",
    ("valuation.daily_basic_multi", "value"): "长表值列（量纲随 field；ranges 按 field 名作用）",
    # 宏观原披露口径多量纲（cn 已注明），通用界无意义
    ("macro.calendar", "actual"): "宏观值原披露口径多量纲（cn 已注明）",
    ("macro.calendar", "previous"): "宏观值原披露口径多量纲（cn 已注明）",
    ("macro.query", "value"): "宏观值随指标量纲（GDP 万亿级~利率小数）",
    # segments rptdom 源生成本键（direct_* 等，同 pct/revenue 纪律）
    ("segments.collection", "direct_labor"): "rptdom 源生键（不逐键枚举纪律）",
    ("segments.collection", "direct_material"): "rptdom 源生键（不逐键枚举纪律）",
    ("segments.collection", "fuel_power"): "rptdom 源生键（不逐键枚举纪律）",
    ("segments.collection", "manufacturing_overhead"): "rptdom 源生键（不逐键枚举纪律）",
    ("segments.collection", "yoy"): "rptdom 源生键（不逐键枚举纪律）",
    # 2c-live 补（2026-12-17 终轮）
    ("futures.query_bars", "oi"): "raw 行附带列（门面投影 oi→open_interest 已有界）",
    ("futures.query_bars", "percent"): "raw 行附带列（percent 小数对前结算，合同 shape 键外）",
    ("equity.query_buyback_detail", "close_price"): "raw 行附带列（合同 shape 3 键：股/额/公告日）",
    ("equity.query_buyback_detail", "price_high"): "raw 行附带列",
    ("equity.query_buyback_detail", "price_low"): "raw 行附带列",
    ("financing.preshares", "price"): "raw 键 price 经门面投影为 issue_price（已有界）",
    # store.latest 原行的港美/估值稀疏列（A 股客户端恒空，门面合同无）
    ("kline.query_last", "amount_post"): "raw 附随列（美股盘后额，A 股客户端恒空）",
    ("kline.query_last", "hold_ratio_hk"): "raw 附随列（港股持股比，A 股恒空）",
    ("kline.query_last", "hold_volume_hk"): "raw 附随列（港股持股量，A 股恒空）",
    ("kline.query_last", "market_capital"): "raw 附随列（港式市值口径列，合同用 mv）",
    ("kline.query_last", "monthNum"): "raw 附随列（月序号）",
    ("kline.query_last", "net_volume_cn"): "raw 附随列（cn 净量）",
    ("kline.query_last", "net_volume_hk"): "raw 附随列（hk 净量，A 股恒空）",
    ("kline.query_last", "orgType"): "raw 附随列（机构类型码）",
    ("kline.query_last", "pb"): "raw 附随列（raw 估值列，valuation 域有界声明）",
    ("kline.query_last", "pcf"): "raw 附随列（raw 估值列）",
    ("kline.query_last", "pe_ttm"): "raw 附随列（raw 估值列，valuation 域有界声明）",
    ("kline.query_last", "psr"): "raw 附随列（raw 估值列）",
    ("kline.query_last", "volume_post"): "raw 附随列（美股盘后量，A 股恒空）",
    # 产物/事件性稀疏列
    ("notice.read_text", "text_chars"): "产物稀疏列（md 未生成时 0/null）",
    ("pdf_doc.search", "md_rank"): "产物稀疏列（无 markdown 产物时缺）",
    ("pdf_doc.find_by_key", "md_rank"): "产物稀疏列（同上）",
    ("pdf_doc.find_by_key", "meta_registered_at"): "raw 行附带列（调度元数据，shape 键外）",
    ("pdf_doc.find_by_key", "priority"): "raw 行附带列（调度优先级，shape 键外）",
    ("equity.query_exec_change", "change_after_holdnum"): "事件性稀疏列（减持行为无增持后持股）",
    # 第三方情报指标值多量纲混合（同比小数已归一 + 绝对值原口径，cn 已注明），
    # 通用量级界无意义
    ("macro.intel_list", "metric_value"): "多量纲混合（同比小数+绝对值，cn 已注明）",
    ("macro.intel_series", "metric_value"): "多量纲混合（同比小数+绝对值，cn 已注明）",
    # 单位豁免（2026-12-04 域 notes）：query_release_batches 为原始单位，_pct 后缀=百分数原文
    # 不做基础单位换算（test_live 锁定 57.55=57.55% 口径）；补 units:percent 会二次除 100
    ("equity.query_release_batches", "a20_pct"): "单位豁免：原始百分数不换算（域 notes 2026-12-04）",
    ("equity.query_release_batches", "b20_pct"): "单位豁免：原始百分数不换算（域 notes 2026-12-04）",
    ("equity.query_release_batches", "total_pct"): "单位豁免：原始百分数不换算（域 notes 2026-12-04）",
    ("equity.query_release_batches", "free_pct"): "单位豁免：原始百分数不换算（域 notes 2026-12-04）",
}


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[bool, str, str]] = []

    def add(self, ok: bool, check: str, detail: str) -> None:
        self.rows.append((ok, check, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {check:<28} {detail}")

    def ok(self) -> bool:
        return all(r[0] for r in self.rows)


def _is_num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def audit_symbol(rep: Report, cli: wmshare.Client, sym: str, with_fundamentals: bool = True) -> None:
    # 1) K 线：volume(股)×close≈amount(元)——SDK 运行时已守护，这里复核并记录
    bars = cli.call("kline.query_bars", sym=sym, limit=3)
    bar = bars[-1] if bars else {}
    v, c, a = bar.get("volume"), bar.get("close"), bar.get("amount")
    if v and c and a:
        ratio = v * c / a
        rep.add(0.4 <= ratio <= 2.5, "kline.volume_amount",
                f"{sym}: volume={v:.0f}股 ratio={ratio:.3f}")
    else:
        rep.add(False, "kline.volume_amount", f"{sym}: bars 缺 volume/close/amount")

    if not with_fundamentals:
        return

    # 2) 指标层：runtime 已做 range 守护（违例抛 DataError）；补跨接口一致性
    try:
        m = cli.indicator.metrics(sym, METRIC_CODES)
    except DataError as e:
        rep.add(False, "indicator.range", f"{sym}: {e}")
        return
    mv, mv_free = m.get("$MV_LAST"), m.get("$MV_FREE_LAST")
    if mv and mv_free:
        rep.add(mv_free <= mv * 1.01, "indicator.mv_free_le_mv",
                f"{sym}: MV_FREE/MV={mv_free / mv:.3f}")
    amount_last = m.get("$AMOUNT_LAST")
    if amount_last and v and a:
        scale = amount_last / a
        lo, hi = AMOUNT_SCALE_RATIO
        rep.add(lo <= scale <= hi, "indicator.amount_scale_yuan",
                f"{sym}: $AMOUNT_LAST/bars.amount={scale:.3g}（同为中心元则接近 1）")
    # 3) 跨接口恒等：yield_ttm == $BONUS_RATE_TTM_LAST
    rate = m.get("$BONUS_RATE_TTM_LAST")
    if rate:
        y = cli.dividend.yield_ttm(sym)
        rep.add(y is not None and abs(y - rate) <= 1e-9, "cross.yield_identity",
                f"{sym}: yield_ttm={y} vs $BONUS_RATE_TTM_LAST={rate}")


# ---------------------------------------------------------------------------
# matrix：全量接口逐字段单位审计
# ---------------------------------------------------------------------------

def _flatten_rows(result: object) -> tuple[str, list[dict]]:
    """把接口返回规整成 (形态, 行列表)，覆盖 行数组/单行 MAP/容器 MAP。

    2026-12-17 起区分标量族形态（2c-live）：裸标量/布尔（is_etf=true、
    bonus.dps_rpt=53.6、cbond.call_hits=0）、字符串列表（universe_codes、
    indices.keys）、None（disclosure_next 无预约）——这些没有行形态可审，
    此前一律落 "empty" 被误记 NO-DATA。标量面是 D-2 锚点豁免类
    （FIELD_CONVENTIONS §2：标量/布尔面不可加日期锚），矩阵诚实标注。
    """
    if result is None:
        return "nil", []
    if isinstance(result, bool) or isinstance(result, (int, float, str)):
        return "scalar", []
    if isinstance(result, list):
        if result and all(not isinstance(x, dict) for x in result):
            return "scalar_list", []
        return "array", [r for r in result if isinstance(r, dict)]
    if isinstance(result, dict):
        if not result:
            return "empty", []
        dict_vals = [v for v in result.values() if isinstance(v, list)
                     and v and all(isinstance(x, dict) for x in v)]
        if dict_vals:  # 容器 MAP（如 forecast.snapshot / workout.board.deals）
            rows: list[dict] = []
            for v in dict_vals:
                rows.extend(v)
            return "container", rows
        return "object", [result]
    return "empty", []


def _field_cn_hints(fn: dict) -> dict[str, str]:
    """从 returns_shape 抽 字段→中文描述（inventory cn 常带“百分数/万/亿”线索）。

    array 形态在 items.fields、object 信封形态直接在 shape.fields——此前只读
    items 分支，object 面（moneyflow.snapshot 的 sm_net「（元）」等）hints 全空，
    两说分支拿不到 cn 单位证据。
    """
    hints: dict[str, str] = {}
    shape = (fn.get("returns_shape") or {})
    items = shape.get("items") if isinstance(shape, dict) else None
    fields = (items or {}).get("fields") if isinstance(items, dict) else None
    if fields is None and isinstance(shape, dict):
        fields = shape.get("fields")
    for f in fields or []:
        if isinstance(f, dict) and f.get("name"):
            hints[str(f["name"])] = str(f.get("cn") or "")
    # MAP 面（无 shape）以 field_units 作单位证据；已有 shape cn 时合成
    # （sm_net shape cn「小单」+ field_units「元」→「小单（元）」——两说启发式
    # 据此放行；field_units 是运行时换算台账，单位词比展示 cn 更权威）
    for k, v in (fn.get("field_units") or {}).items():
        k, v = str(k), str(v)
        hints[k] = f"{hints[k]}（{v}）" if k in hints and v not in hints[k] else (v if k not in hints else hints[k])
    return hints


def _stats(nums: list[float]) -> str:
    if not nums:
        return "n=0"
    if len(nums) == 1:
        return f"n=1 v={nums[0]:.6g}"
    return (f"n={len(nums)} min={min(nums):.4g} med={statistics.median(nums):.4g} "
            f"max={max(nums):.4g}")


def _classify_field(field: str, nums: list[float], token: str | None,
                    cn_hint: str, rng: list | None = None) -> tuple[str, str]:
    """返回 (verdict, 说明)。nums 为 native 口径实测值；rng 为已声明量级界 [lo, hi]。"""
    med = statistics.median(nums) if nums else 0.0
    name_l = field.lower()
    ratio_named = any(h in name_l for h in RATIO_NAME_HINTS) \
        and not any(x in name_l for x in RATIO_NAME_EXCLUDES)

    def _range_verdict() -> tuple[str, str]:
        """量级界检查：已声明 ranges → 界内 RANGE-CONSISTENT / 越界 OUT-OF-RANGE。

        只证明样本与自报界不冲突；宽界会同时容纳正确值和单位错误的
        ×100 值，因此该结论不得计入独立口径核验。
        """
        lo, hi = float(rng[0]), float(rng[1])
        if all(lo <= v <= hi for v in nums):
            return "RANGE-CONSISTENT", (
                f"声明范围内，仅证明量级一致（{_stats(nums)}；"
                f"界 [{lo:g}, {hi:g}]）；单位/语义仍需独立锚点")
        return "OUT-OF-RANGE", (f"实测越声明界（{_stats(nums)}；界 [{lo:g}, {hi:g}]）"
                                "——运行时将 DataError，放宽界或修数据")

    if max(nums) == 0 and min(nums) == 0:
        # 合法零值出口（2026-12-17 2c-live）：计数/事件未触发类字段全 0 是真值
        # （强赎未触发 callHits=0、当日无北交所跌停、未送转 bonus_share=0），
        # 量级界已声明即认定 0 在界内合法；未声明界则维持换票复核留账
        if rng is not None:
            return _range_verdict()
        return "SAMPLE-NULL", "样本全 0（缺数占位），无法判定口径——换 symbol 复核"

    # 金额量级抢占（2026-12-17）：真百分数/比例的量级不可能 ≥1e6——字段名或 cn
    # 带金额语义且实测 ≥1e6 时先按元口径定案（segments.history total 的 cn
    # 「占比分母」曾把金额字段顺带带进比例分支误报 FIX-PERCENT）
    if abs(med) >= 1e6 and (any(h in name_l for h in MONEY_NAME_HINTS) or "元" in cn_hint):
        if rng is not None:
            return _range_verdict()
        return "DECIMAL-RAW", f"金额量级 ≈ 元（{_stats(nums)}）"

    # 数量口径抢占（2026-12-17）：cn 明示数量单位而字段名含 money 词根时，词根是
    # 子串误命中（loan_sell_vol 的 "sell" 曾被打成「万/元两说」）——按数量口径走
    # 未声明/界内判定，不做金额两说存疑。显式换算声明（percent/lot）与比例语义
    # （*_ratio、占比/比例）优先于本分支：后者保留 FIX-PERCENT/WRONG-DECL 检测
    _QTY_UNITS = ("股", "手", "份", "人", "户", "只", "家", "笔", "次", "条", "点")
    _QTY_COMPOUND = ("年度", "年份", "出生年", "财政年", "预测年")
    _qty_cn = any(w in cn_hint for w in _QTY_UNITS) \
        or any(w in cn_hint for w in _QTY_COMPOUND)
    if token not in ("percent", "lot") and not ratio_named \
            and "占比" not in cn_hint and "比例" not in cn_hint \
            and (_qty_cn or (("股" in cn_hint or "手" in cn_hint or "份" in cn_hint)
                             and "元" not in cn_hint and "额" not in cn_hint)):
        if rng is not None:
            return _range_verdict()
        return "RAW-NOTED", f"未声明（{_stats(nums)}；cn 明示数量口径）"

    if token == "percent":
        # 声明过 range 的小口径字段（票面利率 0.2% 等）以因子一致性为准：
        # native×0.01 落在声明 range 内即自洽（纯量级启发式对 <1.5% 的利率会误判）
        range_hi = float(rng[1]) if rng else None
        if range_hi is not None and max(nums) * 0.01 <= range_hi:
            return "DECLARED", (f"换算后落在声明 range（≤{range_hi:g}），小口径字段声明自洽"
                                f"（{_stats(nums)}）")
        # 原值应为百分数：典型 >1.5；若中位数 ≤1.5 且 max≤2 说明已是小数 → 声明错
        if med <= 1.5 and max(nums) <= 2.0:
            return "WRONG-DECL", f"原值已是小数（{_stats(nums)}），percent 换算会再除 100"
        return "DECLARED", f"原值百分数口径（{_stats(nums)}）→ 换算后小数"
    if token == "lot":
        return "DECLARED", "lot 换算由 volume_amount 不变量另行守护（cross 模式）"

    # 未声明字段（cn 明说「小数」即信 cn——示意写法 0.0613=6.13% 的 % 号
    # 曾让 hold_ratio_qoq 被判 CONFLICT）
    if ("百分数" in cn_hint or "%" in cn_hint) and "小数" not in cn_hint:
        if med <= 1.5 and max(nums) <= 2.0:
            return "CONFLICT", f"inventory cn 称百分数但实测小数（{_stats(nums)}）"
        return "FIX-PERCENT", f"inventory cn 称百分数且实测百分数（{_stats(nums)}）→ 补 units: percent"
    if ratio_named or "占比" in cn_hint or "比例" in cn_hint:
        if 0 < med <= 1.5 and max(nums) <= 2.0:
            if rng is not None:
                return _range_verdict()
            return "DECIMAL-RAW", f"比例语义、实测小数（{_stats(nums)}）→ 建议补 range 固化"
        if med > 1.5:
            return "FIX-PERCENT", f"比例语义、实测百分数形态（{_stats(nums)}）→ 补 units: percent"
    if any(h in name_l for h in MONEY_NAME_HINTS) or "元" in cn_hint:
        if abs(med) >= 1e6:
            return "DECIMAL-RAW", f"金额量级 ≈ 元（{_stats(nums)}）"
        if 1e2 <= abs(med) < 1e6:
            # cn 明示任意单位词（元/百万/亿/万/币/价）+ 界已声明 = 定性完成：
            # 两说启发式只在 cn 无单位证据时才有意义（收盘价 1374 元、目标价
            # 600 港元、纯利百万披露币都是 cn 已定口径的价签误报）；cn 未明示
            # 币值口径的仍留人工定性（LIMITS §6 缺口路线）
            if rng is not None and any(w in cn_hint for w in ("元", "百万", "亿", "万", "币", "价")):
                return _range_verdict()
            return "RAW-NOTED", f"金额量级可疑（{_stats(nums)}）——万/元两说，需人工判定"
    if rng is not None:  # 量级界已声明：无换算语义的数值字段以界内一致性收口
        return _range_verdict()
    return "RAW-NOTED", f"未声明（{_stats(nums)}）"


def _ratio_sum_anchor(rows: list[dict]) -> list[str]:
    """行内比例求和锚：同名字段跨行求和 ≈1 → 小数，≈100 → 百分数。"""
    out: list[str] = []
    ratio_fields: set[str] = set()
    for r in rows[:50]:
        for k, v in r.items():
            if _is_num(v) and any(h in k.lower() for h in RATIO_NAME_HINTS):
                ratio_fields.add(k)
    for k in sorted(ratio_fields):
        s = sum(v for r in rows[:50] if _is_num(r.get(k)) for v in [r[k]])
        if 0.95 <= s <= 1.05:
            out.append(f"{k}: 列和≈1 → 小数")
        elif 95 <= s <= 105:
            out.append(f"{k}: 列和≈100 → 百分数")
    return out


def run_matrix(cli: wmshare.Client, rep: Report, only: str | None, refresh: bool,
               limit_domains: int = 0) -> int:
    from wmshare.api import FRIENDLY_INDEX

    # 合并目录视图不含 params（合同在 inventory.json，与 tests/test_contract.py 同源）
    inv_raw = json.loads((Path(wmshare.__file__).parent / "_catalog" / "generated"
                          / "inventory.json").read_text(encoding="utf-8"))
    inv = {f["name"]: f for f in inv_raw["functions"]}

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cat = cli.catalog
    clients: dict[str, wmshare.Client] = {"cn": cli}

    def client_for(market: str) -> wmshare.Client:
        if market not in clients:
            clients[market] = wmshare.Client.from_env(market=market)
        return clients[market]

    lines: list[str] = ["# 单位口径审计矩阵（native 实测）", "",
                        f"- wmshare {wmshare.__version__} | upstream_rev "
                        f"{cat.stats().get('upstream_rev')}", ""]
    verdict_count: dict[str, int] = {}
    wrong = 0

    for entry in FRIENDLY_INDEX:
        category, ns, method, cn_title, cat_name = entry
        if only and only not in ns and only not in cat_name:
            continue
        if cat_name in SPECIAL_PROBES or "." not in cat_name:
            lines += [f"## {ns}.{method}（{cn_title}）", "",
                      f"- 特殊接口（{cat_name}）：单位由指标精选 range/既有 cross 恒等式守护，矩阵略。", ""]
            continue
        try:
            fn = cat.function(cat_name)
        except Exception as e:
            rep.add(False, "matrix.catalog", f"{cat_name}: {e}")
            continue

        ov = next((v for pre, v in MATRIX_OVERRIDES.items() if cat_name.startswith(pre)), None)
        market = (ov or {}).get("market", "cn")
        # 填参规则：名字在 SAMPLE_PARAMS 里的标量参数一律填（idx=None → 服务端
        # LatestIndexKey 解析；limit 压到 5 省额度），再加 min_args 覆盖的必填项兜底；
        # MATRIX_OVERRIDES 的 sym/syms/stock_code 覆盖一切默认
        inv_fn = inv.get(cat_name, {})
        required_n = int(inv_fn.get("min_args") or 0)
        kwargs: dict[str, object] = {}
        for i, p in enumerate(inv_fn.get("params") or []):
            name = p["name"]
            if ov and name in ov:
                # MATRIX_OVERRIDES 支持任意 kwargs（2026-12-17 扩展）：此前只认
                # sym/syms/stock_code，option 后缀/macro 必填/日期敏感换票无法定向。
                # 值为 None = 显式省参（2c-live：option date 等可选参传空串会空结
                # 果，样例 kwargs 是「不带该键」）
                if ov[name] is not None:
                    kwargs[name] = ov[name]
            elif name in SAMPLE_PARAMS:
                kwargs[name] = SAMPLE_PARAMS[name]
            elif i < required_n:
                kwargs[name] = "x"

        cache_key = cat_name.replace("/", "_")
        cache_file = CACHE_DIR / f"{cache_key}.json"
        status, rows, err = "OK", [], ""
        cache_hit = False
        if cache_file.exists() and not refresh:
            blob = json.loads(cache_file.read_text(encoding="utf-8"))
            # 缓存键只按 cat_name 不按 kwargs：override/默认参数变了必须重取，
            # 否则出现「报告打印新 args、实际仍是旧 args 缓存」的假结果
            # （2026-12-17 equity.query_release_batches 踩坑）。
            if blob.get("args") == kwargs:
                status, rows, err = blob["status"], blob["rows"], blob.get("err", "")
                cache_hit = True
        if not cache_hit:
            shape_kind = ""
            try:
                res = client_for(market).call(cat_name, **dict(kwargs), _units="native")
                time.sleep(THROTTLE_SEC)
                shape_kind, rows = _flatten_rows(res)
            except wmshare.WmshareError as e:
                err = f"{type(e).__name__}: {str(e)[:160]}"
                status = "ERR"
            if status == "OK":  # 失败结果不落缓存，下次自动重试
                cache_file.write_text(json.dumps({"args": kwargs, "status": status,
                                                  "rows": rows, "err": err,
                                                  "shape": shape_kind},
                                                 ensure_ascii=False), encoding="utf-8")

        lines += [f"## {ns}.{method}（{cn_title} · `{cat_name}`）", "",
                  f"- market={market} args={json.dumps(kwargs, ensure_ascii=False)} → {status}"
                  + (f"（{err}）" if err else ""), ""]
        if status != "OK":
            rep.add(False, f"matrix.{cat_name}", f"{market} 取数失败：{err}")
            continue
        if not rows:
            # 形态分型（2c-live）：标量/布尔/字符串列表/nil 不是 NO-DATA——
            # 标量面属 D-2 锚点豁免类（FIELD_CONVENTIONS §2），无行形态可审；
            # 缓存旧格式无 shape 键时按 NO-DATA 语义回退
            kind = (json.loads(cache_file.read_text(encoding="utf-8")).get("shape", "")
                    if cache_file.exists() else "")
            if kind == "scalar" or kind == "scalar_list" or kind == "nil":
                label = {"scalar": "SCALAR（标量/布尔面：返回裸值，D-2 锚点豁免类，无行形态可审）",
                         "scalar_list": "SCALAR-LIST（字符串列表，无数值字段可审）",
                         "nil": "NIL（单值面如实返回 nil，样本标的下无该数据）"}[kind]
                lines += [f"- {label}", ""]
                key = "SCALAR" if kind in ("scalar", "scalar_list") else "NIL"
                verdict_count[key] = verdict_count.get(key, 0) + 1
            else:
                lines += ["- NO-DATA（样本标的下无数据）", ""]
                verdict_count["NO-DATA"] = verdict_count.get("NO-DATA", 0) + 1
            continue

        units_decl = fn.get("units") or {}
        hints = _field_cn_hints(fn)
        cols = sorted({k for r in rows[:50] for k in r})
        anchors = _ratio_sum_anchor(rows)
        lines += ["| 字段 | 声明 | native 实测 | inventory cn | 判定 |", "|---|---|---|---|---|"]
        for col in cols:
            if (cat_name, col) in MATRIX_FIELD_EXEMPTS:
                lines.append(f"| {col} | {units_decl.get(col, '—')} | 豁免 | {hints.get(col, '')} "
                             f"| SKIP-EXEMPT：{MATRIX_FIELD_EXEMPTS[(cat_name, col)]} |")
                continue
            nums = [v for r in rows[:50] if _is_num(v := r.get(col))]
            cn_hint = hints.get(col, "")
            if not nums:
                sample = next((r.get(col) for r in rows if r.get(col) is not None), None)
                lines.append(f"| {col} | {units_decl.get(col, '—')} | 非数值 {type(sample).__name__} "
                             f"| {cn_hint} | SKIP |")
                continue
            rng = (fn.get("ranges") or {}).get(col)
            if rng is None:
                # 路径式守卫键（rows[].yield_ttm 等）按叶子名对位（与 drift 同规则）：
                # 信封组合面的 ranges 写在嵌套行键上，矩阵逐列查表须剥路径前缀
                for k, v in (fn.get("ranges") or {}).items():
                    if isinstance(k, str) and k.rsplit(".", 1)[-1].replace("[]", "") == col:
                        rng = v
                        break
            rng = rng if isinstance(rng, list) and len(rng) == 2 else None
            verdict, why = _classify_field(col, nums, units_decl.get(col), cn_hint, rng)
            verdict_count[verdict] = verdict_count.get(verdict, 0) + 1
            if verdict in ("WRONG-DECL", "OUT-OF-RANGE"):
                wrong += 1
                rep.add(False, f"matrix.{cat_name}.{col}", why)
            lines.append(f"| {col} | {units_decl.get(col, '—')} | {_stats(nums)} | {cn_hint} "
                         f"| {verdict}：{why} |")
        if anchors:
            lines += ["", "求和锚：" + "；".join(anchors)]
        lines.append("")

    lines += ["## 汇总", ""] + [f"- {k}: {v}" for k, v in sorted(verdict_count.items())]
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rep.add(True, "matrix.report", f"{REPORT_PATH}（WRONG-DECL={wrong}）")
    print(f"\n# 矩阵报告 → {REPORT_PATH}")
    print("# 判定汇总:", json.dumps(verdict_count, ensure_ascii=False))
    return 1 if wrong else 0


# ---- drift：离线静态漂移（目录声明 vs 上游 inventory / 指标 markets / checks 注册） ----

def _shape_fields(shape: dict | None) -> set[str]:
    """returns_shape 的字段名集合（兼容 array.items.fields / object.fields）。

    递归收集嵌套字段的子 fields：运行时守护 ``walk`` 会下探未声明键的嵌套
    容器（``units.py`` apply_fields 只匹配字段名），``segments.snapshot`` 的
    region 块这类 ``{domestic: {tr, pct, ...}}`` 的守护字段只出现在嵌套层——声明语义
    上它们就是 shape 的一部分，不递归会把合法嵌套守护误报为声明滞后。
    """
    out: set[str] = set()

    def walk_fields(fields: Any) -> None:
        for f in fields or []:
            if not isinstance(f, dict) or not f.get("name"):
                continue
            out.add(f["name"])
            nested = f.get("items") if isinstance(f.get("items"), dict) else f
            walk_fields(nested.get("fields"))

    if not isinstance(shape, dict):
        return out
    items = shape.get("items") if isinstance(shape.get("items"), dict) else shape
    walk_fields((items or {}).get("fields"))
    return out


def collect_drift(cat, inventory_doc: dict, metrics_doc: dict,
                  strict: bool = False) -> dict[str, Any]:
    """纯函数：只读目录与生成器产物，产出 drift 报告（便于正负例单测）。

    ERROR（默认拦）：未注册的 checks、percent 缺 ranges（尊重 notes「量级豁免」
    先例）——两者都是声明内部的自洽性，与上游 shape 无关。
    WARN（默认只报告）：units / ranges 字段不在 returns_shape。带 normalize_with
    的函数，catalog 取的是 fmt 函数的 shape（字段滞后），而守护声明按 normalize
    后实测字段书写；守护按运行时字段名匹配仍生效，属上游 shape 声明滞后。
    既存 test_unit_meta 规则 1 在 fields 为空时会跳过，本工具把这些滞后项显式化，
    需逐函数用域 YAML ``returns.shape`` 覆盖核实。``strict=True`` 可升级为失败。
    INFO：SDK 侧 shape 覆盖上游清单、指标码 markets 覆盖率、matrix 已覆盖节数。
    """
    from wmshare.units import CHECKS

    errors: list[str] = []
    warnings: list[str] = []
    manifest = cat.guard_manifest()
    inv_by_name = {f["name"]: f for f in inventory_doc.get("functions", [])}
    shape_overrides: list[str] = []

    for name, guards in manifest.items():
        fn = cat.function(name)
        fields = _shape_fields(fn.get("returns_shape"))
        unit_fields = set(guards.get("units") or {})
        range_fields = set(guards.get("ranges") or {})
        # 信封组合面（shape 含 ok/data/meta）的 units/ranges 声明作用在 data
        # 行字段上（如 valuation.daily_basic 的 pe_ttm 等行级界），不在信封键
        # 层——dangling 检查的「shape 字段=守护字段」假设对面级合同不成立，
        # 显式豁免（2026-12-01 G5-A-1 信封 shape 落地时实证的两处误伤）。
        envelope_face = {"ok", "data", "meta"} <= set(fields)
        for kind, declared in (("units", unit_fields), ("ranges", range_fields)):
            if declared and fields and not envelope_face:
                # 路径式守卫键（rows[].yield_ttm / items[].score.total）作用在嵌套
                # 行字段上，运行时 apply_fields 按行字段名匹配；与扁平 shape 字段集
                # 直接比较是构造性误报——取末段叶子再比（_shape_fields 已递归收集
                # 嵌套 items.fields，叶子命中即说明声明有对应 shape 覆盖）。
                declared = {k.rsplit(".", 1)[-1] for k in declared}
                dangling = sorted(declared - fields)
                if dangling:
                    warnings.append(
                        f"shape: {name} {kind} 字段 {dangling} 不在 returns_shape"
                        "（疑似上游 shape 声明滞后，需逐函数核实 returns.shape 覆盖）")
        for cid in guards.get("checks") or []:
            if cid not in CHECKS:
                errors.append(
                    f"checks: {name} 不变量 {cid!r} 未注册（可用 {sorted(CHECKS)}）")
        notes = " ".join(fn.get("notes") or []) + " " + " ".join(
            (cat.domains.get(fn.get("domain"), {}) or {}).get("notes") or [])
        for f, tok in (guards.get("units") or {}).items():
            if tok == "percent" and f not in (guards.get("ranges") or {}) \
                    and "量级豁免" not in notes:
                errors.append(f"checks: {name}.{f} percent 声明缺 ranges 量级守护")

        inv_fields = _shape_fields(inv_by_name.get(name, {}).get("returns_shape"))
        if fields and inv_fields and fields != inv_fields:
            shape_overrides.append(name)

    metrics = metrics_doc.get("metrics") or []
    by_market: dict[str, int] = {}
    declared_markets = 0
    for m in metrics:
        ms = m.get("markets") or []
        if ms:
            declared_markets += 1
            for mk in ms:
                by_market[mk] = by_market.get(mk, 0) + 1

    audit_sections = 0
    if REPORT_PATH.is_file():
        audit_sections = sum(
            1 for line in REPORT_PATH.read_text(encoding="utf-8").splitlines()
            if line.startswith("## "))

    total_functions = cat.stats()["functions"]
    return {
        "errors": errors,
        "warnings": warnings,
        "strict": strict,
        "info": {
            "guard_declared": len(manifest),
            "functions": total_functions,
            "guard_ratio": round(len(manifest) / total_functions, 6)
            if total_functions else 0.0,
            "shape_overrides": sorted(shape_overrides),
            "markets": {
                "total": len(metrics),
                "declared": declared_markets,
                "undeclared": len(metrics) - declared_markets,
                "ratio": round(declared_markets / len(metrics), 6) if metrics else 0.0,
                "by_market": dict(sorted(by_market.items())),
            },
            "matrix_sections": audit_sections,
        },
        "pass": not (errors or (warnings if strict else [])),
    }


def run_drift(json_output: bool = False, strict: bool = False) -> int:
    """离线 drift 入口：读随包目录，不联网、不需要凭证。"""
    cat = wmshare.load()
    gen = REPO / "src" / "wmshare" / "_catalog" / "generated"
    inventory_doc = json.loads((gen / "inventory.json").read_text(encoding="utf-8"))
    metrics_doc = json.loads((gen / "metrics.json").read_text(encoding="utf-8"))
    result = collect_drift(cat, inventory_doc, metrics_doc, strict=strict)
    if json_output:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0 if result["pass"] else 1
    info = result["info"]
    print(f"# drift 审计 | 声明 {info['guard_declared']}/{info['functions']} 函数 "
          f"({info['guard_ratio'] * 100:.2f}%)")
    print(f"# shape 覆盖上游 {len(info['shape_overrides'])} 处（INFO，跨仓待办）")
    m = info["markets"]
    print(f"# markets 声明 {m['declared']}/{m['total']} ({m['ratio'] * 100:.2f}%)，"
          f"缺 {m['undeclared']}（INFO，P2）· 分市场 {m['by_market']}")
    print(f"# matrix 已覆盖 {info['matrix_sections']} 节（INFO，扩矩阵需联网额度，单独排期）")
    print(f"# ERROR {len(result['errors'])} · WARN {len(result['warnings'])} "
          f"(strict={strict})")
    for e in result["errors"]:
        print("ERROR:", e)
    for w in result["warnings"]:
        print("WARN:", w)
    return 0 if result["pass"] else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="单位口径审计（cross 跨接口一致性 / matrix 全量逐字段 / drift 离线静态漂移）")
    ap.add_argument("--universe", default=",".join(DEFAULT_UNIVERSE),
                    help="cross：逗号分隔的样本宇宙")
    ap.add_argument("--etf", default=DEFAULT_ETF, help="cross：ETF 代码")
    ap.add_argument("--compare-syms", default=2, type=int,
                    help="cross：对前 N 家跑 statement_compare（配额友好；0 关闭）")
    ap.add_argument("mode", nargs="?", choices=("cross", "matrix", "drift"),
                    default="cross", help="cross（默认，联网）/ matrix（联网）/ drift（离线）")
    ap.add_argument("--only", default=None, help="matrix：只跑名字含该子串的接口")
    ap.add_argument("--refresh", action="store_true", help="matrix：忽略缓存重取")
    ap.add_argument("--json", action="store_true", help="drift：机器可读 JSON 输出")
    ap.add_argument("--strict", action="store_true",
                    help="drift：把 WARN（shape 声明滞后）升级为失败")
    args = ap.parse_args(argv)

    # drift 必须在构造 Client 之前分流：它是离线静态检查，不该要求凭证、不该联网。
    if args.mode == "drift":
        return run_drift(json_output=args.json, strict=args.strict)

    cli = wmshare.Client.from_env()
    rep = Report()

    if args.mode == "matrix":
        rc = run_matrix(cli, rep, args.only, args.refresh)
        return rc if rep.ok() else 1

    print(f"# 单位口径审计 | 样本宇宙 {args.universe} | ETF {args.etf}")
    print(f"# wmshare {wmshare.__version__} | catalog upstream_rev "
          f"{cli.catalog.stats().get('upstream_rev')}")

    universe = [s.strip() for s in args.universe.split(",") if s.strip()]
    for _i, sym in enumerate(universe):
        try:
            audit_symbol(rep, cli, sym)
        except wmshare.WmshareError as e:
            rep.add(False, "call", f"{sym}: {type(e).__name__}: {e}")
    if args.etf:
        try:
            audit_symbol(rep, cli, args.etf, with_fundamentals=False)
        except wmshare.WmshareError as e:
            rep.add(False, "call", f"ETF {args.etf}: {type(e).__name__}: {e}")
    for sym in universe[:max(0, args.compare_syms)]:
        try:
            cli.statements.compare(sym, kind="income", years=1)
            rep.add(True, "statements.diffp_ratio", f"{sym}: SDK 不变量通过（diffp 小数口径）")
        except DataError as e:
            rep.add(False, "statements.diffp_ratio", f"{sym}: {e}")

    fails = sum(1 for r in rep.rows if not r[0])
    print(f"\n# 结果：{len(rep.rows) - fails}/{len(rep.rows)} 通过"
          + ("" if not fails else f"；{fails} 项 FAIL（单位口径可能已漂移，请核查目录声明）"))
    return 0 if rep.ok() else 1


if __name__ == "__main__":
    sys.exit(main())
