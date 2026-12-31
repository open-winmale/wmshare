# -*- coding: utf-8 -*-
"""自动生成：目录驱动的类型化命名空间门面 —— 勿手改。

由 tools/gen_typed_api.py 从数据目录生成；方法签名与 docstring 来自目录合同，
运行时统一委托 ``client.call()``（参数校验、max_limit 上限、normalize_with
规范化均在该层生效）。2.0 返回契约：登记面按 ``wmshare.contract.SURFACES``
路径级契约收口（信封构造/行表转 DataFrame，与友好门面同一构造器——同一语义
面两条入口形态一致）；行数组默认经 ``to_output_frame`` 转 DataFrame；
``_raw=True`` 透传原始行。重新生成：

  python3 tools/gen_typed_api.py

命名解析优先级：友好层（wmshare.api 手写类）> 本层 > 通用 _Namespace。
"""
from __future__ import annotations

from typing import Any, NotRequired, TypedDict


def _out(value: Any, raw: bool, surface: str | None = None) -> Any:
    """2.0 返回收口：登记面按 SURFACES 契约收口；行数组默认转 DataFrame。"""
    if raw:
        return value
    if surface is not None:
        from wmshare.contract import finalize_surface
        value = finalize_surface(surface, value)
    from wmshare.client import to_output_frame
    return to_output_frame(value)



class _Ns:
    """类型化命名空间基类。"""

    def __init__(self, client: Any) -> None:
        self._client = client


# object-kind 返回结构（字段级类型；复合字段退化 Any）
BoardConcepts_ofRow = TypedDict("BoardConcepts_ofRow", {"symbol": str, "name": str, "tags": Any})
BoardHighlowRow = TypedDict("BoardHighlowRow", {"ok": bool, "as_of": str, "data": Any, "meta": Any})
BonusQuery_lastRow = TypedDict("BonusQuery_lastRow", {"sas": NotRequired[str], "dps": NotRequired[float], "total": NotRequired[float], "announce_date": NotRequired[str], "ex_div_date": NotRequired[str], "pay_date": NotRequired[str], "content": NotRequired[str], "payout_ratio": NotRequired[float]})
BonusQuery_at_sasRow = TypedDict("BonusQuery_at_sasRow", {"sas": NotRequired[str], "dps": NotRequired[float], "total": NotRequired[float], "announce_date": NotRequired[str], "ex_div_date": NotRequired[str], "pay_date": NotRequired[str], "content": NotRequired[str], "payout_ratio": NotRequired[float]})
BonusSnapshotRow = TypedDict("BonusSnapshotRow", {"symbol": str, "name": str, "industry": str, "quote_date": str, "is_suspend": bool, "yield_ttm": float, "yield_lyr": float, "yield_3y_avg": float, "yield_3y_min": float, "yield_3y_trend": str, "pct_yield_3y": float, "payout_ttm": float, "dps_ttm": float, "pe_ttm": float, "mv": float, "bonus_ttm": float, "bonus_total": float, "bonus_3y_trend": str, "bonus_npts_rate": float})
BonusIndex_field_loadRow = TypedDict("BonusIndex_field_loadRow", {"idx": NotRequired[Any]})
BonusIndex_field_load_analysisRow = TypedDict("BonusIndex_field_load_analysisRow", {"idx": NotRequired[Any]})
BuybackSnapshotRow = TypedDict("BuybackSnapshotRow", {"exec_1y": float, "exec_total": float, "plan_1y": float, "plan_total": float, "plan_1y_cancel": float, "plan_total_cancel": float, "market": str, "plan_covered": bool, "exec_covered": bool})
CbondMin1_metaRow = TypedDict("CbondMin1_metaRow", {"symbol": str, "market": str, "trading_day": str, "updated_at": str, "bar_n": int})
CbondCardRow = TypedDict("CbondCardRow", {"quote": Any, "terms": Any, "counts": Any, "region": str, "concepts": Any, "projects": Any, "share": Any, "holders": Any, "institution": Any})
CbondOne_quoteRow = TypedDict("CbondOne_quoteRow", {"bondCode": str, "bondName": str, "stockCode": str, "stockName": str, "convertPrice": NotRequired[float], "convertPriceInitial": NotRequired[float], "bondPrice": NotRequired[float], "stockPrice": NotRequired[float], "transferValue": NotRequired[float], "premiumRatio": NotRequired[float], "remainSize": NotRequired[float], "issueScale": NotRequired[float], "couponExplain": NotRequired[str], "couponIr": NotRequired[float], "bondExpire": NotRequired[float], "redeemValue": NotRequired[float], "valueDate": NotRequired[str], "redeemTrig": NotRequired[float], "resaleTrig": NotRequired[float], "transferStart": NotRequired[str], "expireDate": NotRequired[str], "listDate": NotRequired[str], "asOf": NotRequired[str], "quoteUrl": NotRequired[str], "detailUrl": NotRequired[str], "outstanding": bool})
CbondTermsRow = TypedDict("CbondTermsRow", {"bondCode": str, "bondName": str, "asOf": str, "resetClause": str, "callClause": str, "putClause": str, "guarantor": str, "guaranteeType": str, "issueObject": str, "remark": str, "suitability": str, "bondRating": str, "issueRating": str, "newestRating": str, "ratingComp": str})
CbondCountsRow = TypedDict("CbondCountsRow", {"callNeed": int, "callWindow": int, "resetNeed": int, "resetWindow": int, "putNeed": int, "putWindow": int, "callHits": NotRequired[int], "resetHits": NotRequired[int], "putHits": NotRequired[int]})
CbondMarketRow = TypedDict("CbondMarketRow", {"n": int, "priceMedian": float, "premiumMedian": float, "discountN": int})
CbondHoldersRow = TypedDict("CbondHoldersRow", {"bondCode": str, "asOf": str, "reportDate": str, "sourceKind": str, "holders": Any})
CbondInstitutionRow = TypedDict("CbondInstitutionRow", {"bondCode": str, "asOf": str, "period": str, "fundCount": int, "holdValue": NotRequired[float], "holdRatio": NotRequired[float], "funds": Any})
CbondLatest_shareRow = TypedDict("CbondLatest_shareRow", {"bondCode": str, "asOf": str, "endDate": str, "remainSize": float, "convertedRatio": float, "convertPrice": float})
CbondProjectsRow = TypedDict("CbondProjectsRow", {"bondCode": str, "asOf": str, "itemCount": int, "items": Any, "planInputTotal": float, "summary": str, "progress": str})
EquityQuery_release_holdersRow = TypedDict("EquityQuery_release_holdersRow", {"rows": Any, "total": int, "shown": int, "truncated": bool})
EquityQuery_buyback_detailRow = TypedDict("EquityQuery_buyback_detailRow", {"repurchase_shares": NotRequired[float], "repurchase_amount": NotRequired[float], "notice_date": NotRequired[str], "security_code": NotRequired[str], "security_name": NotRequired[str], "trade_date": NotRequired[str], "close_price": NotRequired[float], "price_low": NotRequired[float], "price_high": NotRequired[float], "method": NotRequired[str], "ccy": NotRequired[str]})
EquityQuery_exec_changeRow = TypedDict("EquityQuery_exec_changeRow", {"end_date": NotRequired[str], "holder_name": NotRequired[str], "change_num": NotRequired[float], "average_price": NotRequired[float], "executive_name": NotRequired[str], "position": NotRequired[str], "executive_relation": NotRequired[str], "trade_way": NotRequired[str], "change_after_holdnum": NotRequired[int]})
EquityQuery_exec_change_atRow = TypedDict("EquityQuery_exec_change_atRow", {"end_date": NotRequired[str], "holder_name": NotRequired[str], "change_num": NotRequired[float], "average_price": NotRequired[float], "executive_name": NotRequired[str], "position": NotRequired[str], "executive_relation": NotRequired[str], "trade_way": NotRequired[str], "change_after_holdnum": NotRequired[int]})
EquityQuery_capital_changeRow = TypedDict("EquityQuery_capital_changeRow", {"total_shares": NotRequired[float], "free_shares": NotRequired[float], "end_date": NotRequired[str]})
EquityQuery_capital_change_atRow = TypedDict("EquityQuery_capital_change_atRow", {"total_shares": NotRequired[float], "free_shares": NotRequired[float], "end_date": NotRequired[str], "annual": int, "sampling": str})
FilingsLatestRow = TypedDict("FilingsLatestRow", {"title": str, "report_date": str, "notice_date": str, "notice_type": str, "pdf_url": str})
FinancingEventsRow = TypedDict("FinancingEventsRow", {"date": str, "kind": str, "amount": float})
FinancingPresharesRow = TypedDict("FinancingPresharesRow", {"name": str, "amount": float, "num": float, "issue_price": float, "dividend_rate": float, "purpose": str})
FinancingBondsRow = TypedDict("FinancingBondsRow", {"name": str, "kind": str, "scale": float, "coupon_ir": float, "notice_date": str, "value_date": str, "expire_date": str, "transfer_start": str, "transfer_end": str, "transfer_price": float, "state": str})
ForecastYjyg_latestRow = TypedDict("ForecastYjyg_latestRow", {"report_date": str, "ann_date": str, "predict_type": str, "np_lower": float, "np_upper": float, "np_amp_lower": float, "np_amp_upper": float, "rev_amp_lower": float, "rev_amp_upper": float, "rev_lower": NotRequired[float], "rev_upper": NotRequired[float], "deduct_lower": NotRequired[float], "deduct_upper": NotRequired[float], "np_preyear": NotRequired[float], "revised_count": NotRequired[float], "first_ann_date": NotRequired[str], "content": NotRequired[str], "source": NotRequired[str]})
ForecastYjkb_latestRow = TypedDict("ForecastYjkb_latestRow", {"report_date": str, "ann_date": str, "revenue": float, "netprofit": float, "np_yoy": float, "rev_yoy": float, "roe": float, "basic_eps": float, "bvps": float, "netprofit_ly": NotRequired[float], "revenue_ly": NotRequired[float], "source": NotRequired[str]})
ForecastDisclosure_nextRow = TypedDict("ForecastDisclosure_nextRow", {"report_date": str, "report_type_name": str, "first_appoint_date": NotRequired[str], "latest_appoint_date": NotRequired[str], "actual_publish_date": NotRequired[str], "is_publish": str, "change_count": NotRequired[int], "source": str})
ForecastSnapshotRow = TypedDict("ForecastSnapshotRow", {"symbol": str, "yjyg": NotRequired[Any], "yjkb": NotRequired[Any], "next_disclosure": NotRequired[Any]})
FredSeries_metaRow = TypedDict("FredSeries_metaRow", {"id": str, "title": str, "title_zh": str, "blurb_zh": str, "units": str, "frequency_short": str, "release_name": str, "status": str, "has_data": bool, "series_url": str, "citation": str, "hint": str})
FxRateRow = TypedDict("FxRateRow", {"ccy": str, "date": str, "middle": float, "buy": float, "cash_buy": float, "currency": str})
IncomeRating_rowsRow = TypedDict("IncomeRating_rowsRow", {"ok": bool, "as_of": str, "data": Any, "meta": Any})
IncomeDiagnoseRow = TypedDict("IncomeDiagnoseRow", {"ok": bool, "as_of": str, "data": Any, "meta": Any})
IncomeCalendar_eventsRow = TypedDict("IncomeCalendar_eventsRow", {"ok": bool, "as_of": str, "data": Any, "meta": Any})
IncomeDecompRow = TypedDict("IncomeDecompRow", {"ok": bool, "as_of": str, "data": Any, "meta": Any})
IncomeDecomp_oneRow = TypedDict("IncomeDecomp_oneRow", {"ok": bool, "schema": str, "code": str, "years": int, "reason": NotRequired[str], "start_date": NotRequired[str], "end_date": NotRequired[str], "close_start": NotRequired[float], "close_end": NotRequired[float], "total_return": NotRequired[float], "price_return": NotRequired[float], "dividend_return": NotRequired[float], "cagr_total": NotRequired[float], "cagr_price": NotRequired[float], "cagr_dividend": NotRequired[float], "span_years": NotRequired[float], "attribution": NotRequired[Any], "monthly": NotRequired[Any], "yearly": NotRequired[Any]})
IncomeGateRow = TypedDict("IncomeGateRow", {"pass": bool})
IncomeScoreRow = TypedDict("IncomeScoreRow", {"tot": float, "gr": str, "dims": Any, "fl": Any})
IncomeRating_allRow = TypedDict("IncomeRating_allRow", {"ok": bool, "source": str, "as_of": str, "universe": int, "after_filter": int, "missing_slices": NotRequired[Any], "floor_degraded": bool, "bond_yield_10y": NotRequired[float], "filters": Any, "rows": Any, "facets_industries": Any, "facets_grades": Any, "note": str, "error": NotRequired[str], "message": NotRequired[str], "hint": NotRequired[str]})
IndicesTrendRow = TypedDict("IndicesTrendRow", {"ok": bool, "as_of": str, "data": Any, "meta": Any})
IndicesMembers_dailyRow = TypedDict("IndicesMembers_dailyRow", {"ok": bool, "as_of": str, "data": Any, "meta": Any})
IndicesValuationRow = TypedDict("IndicesValuationRow", {"ok": bool, "as_of": str, "data": Any, "meta": Any})
IntlFiling_docRow = TypedDict("IntlFiling_docRow", {"accession": NotRequired[str], "file_key": NotRequired[str], "stock_code": NotRequired[str], "form": NotRequired[str], "file_date": NotRequired[str], "source_url": NotRequired[str], "oss_url": NotRequired[str], "pdf_state": NotRequired[str], "status": NotRequired[str], "md_gate": NotRequired[str], "has_text": NotRequired[bool]})
IntlHoldings13f_holdingsRow = TypedDict("IntlHoldings13f_holdingsRow", {"ok": bool, "person_id": str, "name": str, "manager_name": str, "filer_cik": str, "reported_by_cik": str, "form": str, "accession": str, "filing_accessions": Any, "notice_accession": NotRequired[str], "filing_date": str, "period": str, "previous_period": NotRequired[str], "status": str, "scope": str, "position_count": int, "raw_row_count": int, "value_sum": float, "value_unit": str, "positions": Any, "changes": Any, "counts": Any, "_id": str, "error": NotRequired[str]})
IntlIssue_infoRow = TypedDict("IntlIssue_infoRow", {"SECUCODE": str, "SECURITY_CODE": str, "SECURITY_NAME_ABBR": str, "ISIN_CODE": str, "BOARD": str, "TRADE_MARKET": str, "TRADE_UNIT": int, "LISTING_DATE": str, "SECURITY_TYPE": str, "GANGGUTONGBIAODISHEN": NotRequired[str], "GANGGUTONGBIAODIHU": NotRequired[str]})
KlineQuery_lastRow = TypedDict("KlineQuery_lastRow", {"sas": NotRequired[str], "date": NotRequired[str], "open": NotRequired[float], "high": NotRequired[float], "low": NotRequired[float], "close": NotRequired[float], "volume": NotRequired[float], "amount": NotRequired[float], "percent": NotRequired[float], "pre_close": NotRequired[float], "change": NotRequired[float], "amplitude": NotRequired[float]})
KlineQuery_last_liveRow = TypedDict("KlineQuery_last_liveRow", {"date": NotRequired[str], "open": NotRequired[float], "high": NotRequired[float], "low": NotRequired[float], "close": NotRequired[float], "volume": NotRequired[float], "amount": NotRequired[float], "percent": NotRequired[float], "mv": NotRequired[float], "source": NotRequired[str]})
KlineQuery_min1_liveRow = TypedDict("KlineQuery_min1_liveRow", {"symbol": str, "market": str, "trading_day": str, "updated_at": str, "bars": Any, "bar_n": int})
KlineQuery_min1_live_metaRow = TypedDict("KlineQuery_min1_live_metaRow", {"symbol": str, "market": str, "trading_day": str, "updated_at": str, "bar_n": int})
KlineQuery_min_barsRow = TypedDict("KlineQuery_min_barsRow", {"symbol": NotRequired[str], "market": NotRequired[str], "trading_day": str, "updated_at": str, "source": NotRequired[str], "bar_n": int, "bars": Any})
KlineSnapshotRow = TypedDict("KlineSnapshotRow", {"symbol": str, "name": str, "industry": str, "kline_date": str, "kline_sas": str, "close": float, "percent": float, "volume": float, "amount": float, "chg_5d": float, "chg_10d": float, "chg_20d": float, "chg_90d": float, "roi_1y": float, "ma20": float, "ma60": float, "ma120": float, "vol_ratio_5": float, "mv": float, "mv_free": float, "ma60_up": bool, "is_st": bool, "is_suspend": bool})
KlineIndex_breadth_summaryRow = TypedDict("KlineIndex_breadth_summaryRow", {"total": int, "up_pct": float, "down_pct": float, "flat_pct": float, "median_pct": float, "up": NotRequired[int], "down": NotRequired[int], "flat": NotRequired[int]})
KlineQuery_last_adjRow = TypedDict("KlineQuery_last_adjRow", {"sas": NotRequired[str], "date": NotRequired[str], "open": NotRequired[float], "high": NotRequired[float], "low": NotRequired[float], "close": NotRequired[float], "volume": NotRequired[float], "amount": NotRequired[float], "percent": NotRequired[float], "pre_close": NotRequired[float], "change": NotRequired[float], "amplitude": NotRequired[float]})
KlineQuery_index_min1_live_metaRow = TypedDict("KlineQuery_index_min1_live_metaRow", {"symbol": str, "market": str, "trading_day": str, "updated_at": str, "bar_n": int})
KlineIndex_field_loadRow = TypedDict("KlineIndex_field_loadRow", {"idx": NotRequired[Any]})
KlineIndex_field_load_analysisRow = TypedDict("KlineIndex_field_load_analysisRow", {"idx": NotRequired[Any]})
KlineIndex_field_load_breadthRow = TypedDict("KlineIndex_field_load_breadthRow", {"idx": NotRequired[Any]})
MacroQueryRow = TypedDict("MacroQueryRow", {"ok": bool, "as_of": str, "data": Any, "meta": Any})
MoneyflowQuery_lastRow = TypedDict("MoneyflowQuery_lastRow", {"sas": NotRequired[str], "date": NotRequired[str], "net_mf": NotRequired[float], "elg_net": NotRequired[float], "lg_net": NotRequired[float], "md_net": NotRequired[float], "sm_net": NotRequired[float]})
MoneyflowQuery_last_liveRow = TypedDict("MoneyflowQuery_last_liveRow", {"date": NotRequired[str], "net_mf": NotRequired[float], "elg_net": NotRequired[float], "lg_net": NotRequired[float], "md_net": NotRequired[float], "sm_net": NotRequired[float], "source": NotRequired[str]})
MoneyflowSnapshotRow = TypedDict("MoneyflowSnapshotRow", {"symbol": str, "name": str, "industry": str, "mf_date": str, "quote_date": str, "source": str, "net_mf": float, "elg_net": float, "lg_net": float, "md_net": float, "sm_net": float, "net_5d": float, "net_10d": float, "net_20d": float, "net_mv_ratio": float, "trend_5d": str, "trend_20d": str})
NoticeQuery_major_eventsRow = TypedDict("NoticeQuery_major_eventsRow", {"date": str, "major": str, "event_type": str, "specific_event_type": str, "level1": str, "level2": Any, "info_code": str})
NoticeQuery_stats_recentRow = TypedDict("NoticeQuery_stats_recentRow", {"reduction": int, "insider_buy": int, "buyback": int, "equity_incentive": int, "forecast": int, "dividend": int})
NoticeQuery_buildRow = TypedDict("NoticeQuery_buildRow", {"NOTICE_DATE": NotRequired[Any], "NOTICE_TYPE": NotRequired[Any], "stock_code": NotRequired[str]})
NoticeRead_textRow = TypedDict("NoticeRead_textRow", {"ok": bool, "status": str, "text": str, "text_chars": int, "text_truncated": bool, "file_key": str, "source_url": str, "announce_date": str, "title": str, "error": str, "note": str})
NoticeWindow_errorRow = TypedDict("NoticeWindow_errorRow", {"error": str, "field": str, "message": str})
Pdf_docRead_textRow = TypedDict("Pdf_docRead_textRow", {"ok": bool, "status": str, "file_key": str, "text": str, "text_truncated": bool, "text_oss": NotRequired[str], "page": NotRequired[Any], "source_url": str, "error": NotRequired[str], "note": NotRequired[str]})
Pdf_docRead_markdownRow = TypedDict("Pdf_docRead_markdownRow", {"ok": bool, "file_key": str, "status": str, "source_url": str, "kind": NotRequired[str], "error": NotRequired[str], "note": str, "artifacts": NotRequired[Any], "markdown": Any, "mda": NotRequired[str], "stock_code": NotRequired[str], "summary": NotRequired[str], "report_period": NotRequired[str], "canonical_md": NotRequired[bool], "md_gate": NotRequired[str], "md_score": NotRequired[int], "md_rank": NotRequired[int], "md_metrics": NotRequired[Any], "base_text_available": NotRequired[bool], "mda_chars": NotRequired[int], "mda_sections": NotRequired[int]})
Pdf_docStatusRow = TypedDict("Pdf_docStatusRow", {"file_key": str, "status": str, "convert_policy": str, "kind": str, "has_markdown": bool, "task": Any, "source_url": str, "oss_url": str, "error": str, "summary": NotRequired[str], "report_period": NotRequired[str], "canonical_md": NotRequired[bool], "md_gate": NotRequired[str], "md_score": NotRequired[int], "md_rank": NotRequired[int], "md_metrics": NotRequired[Any]})
Pdf_docFind_by_urlRow = TypedDict("Pdf_docFind_by_urlRow", {"_id": str, "file_key": str, "status": str, "kind": str, "stock_code": str, "announcement_id": NotRequired[str], "title": str, "announce_date": str, "text_chars": NotRequired[int], "text": NotRequired[str], "convert_policy": str, "source_url": str, "oss_url": NotRequired[str], "size": NotRequired[int], "created_at": NotRequired[int], "updated_at": int, "task": NotRequired[Any], "artifacts": NotRequired[Any], "error": NotRequired[str], "summary": NotRequired[str], "report_period": NotRequired[str], "canonical_md": NotRequired[bool], "md_gate": NotRequired[str], "md_score": NotRequired[int], "md_rank": NotRequired[int], "md_metrics": NotRequired[Any], "archive_policy": NotRequired[str], "clean_state": NotRequired[str], "pdf_state": NotRequired[str], "meta_registered_at": NotRequired[int], "priority": NotRequired[int], "raw_backfill_adapter": NotRequired[str], "raw_backfill_state": NotRequired[str], "text_engine": NotRequired[str]})
Pdf_docFind_by_keyRow = TypedDict("Pdf_docFind_by_keyRow", {"_id": str, "file_key": str, "status": str, "kind": str, "stock_code": str, "announcement_id": NotRequired[str], "title": str, "announce_date": str, "text_chars": NotRequired[int], "text": NotRequired[str], "convert_policy": str, "source_url": str, "oss_url": NotRequired[str], "size": NotRequired[int], "created_at": NotRequired[int], "updated_at": int, "task": NotRequired[Any], "artifacts": NotRequired[Any], "error": NotRequired[str], "summary": NotRequired[str], "report_period": NotRequired[str], "canonical_md": NotRequired[bool], "md_gate": NotRequired[str], "md_score": NotRequired[int], "md_rank": NotRequired[int], "md_metrics": NotRequired[Any], "archive_policy": NotRequired[str], "clean_state": NotRequired[str], "pdf_state": NotRequired[str], "meta_registered_at": NotRequired[int], "priority": NotRequired[int], "raw_backfill_adapter": NotRequired[str], "raw_backfill_state": NotRequired[str], "text_engine": NotRequired[str]})
ReserveAsofRow = TypedDict("ReserveAsofRow", {"kind": str, "date": str, "value": float, "unit": str})
SegmentsSnapshotRow = TypedDict("SegmentsSnapshotRow", {"symbol": str, "name": NotRequired[str], "report_sas": NotRequired[str], "goods_sas": NotRequired[str], "note": NotRequired[str], "overview": NotRequired[Any], "income": Any, "region": Any, "products": Any, "business": Any, "coverage": Any, "sources": Any})
SegmentsCollectionRow = TypedDict("SegmentsCollectionRow", {"symbol": str, "rows": Any, "sources": NotRequired[Any], "completeness": NotRequired[Any], "note": NotRequired[str]})
SegmentsCoverageRow = TypedDict("SegmentsCoverageRow", {"symbol": str, "has_income": bool, "has_region": bool, "has_products": bool, "has_business": bool, "report_sas": int, "goods_sas": int, "has_overview": bool})
SegmentsList_sasRow = TypedDict("SegmentsList_sasRow", {"clean_last": NotRequired[str], "clean_last_q4": NotRequired[str]})
StocksLimit_priceRow = TypedDict("StocksLimit_priceRow", {"close": float, "percent": float, "basis": float, "limit_up": float, "limit_down": float, "rule": str, "symbol": str, "name": str, "board": str, "is_st": bool})
ValuationDaily_basicRow = TypedDict("ValuationDaily_basicRow", {"ok": bool, "as_of": str, "data": Any, "meta": Any})
ValuationDaily_basic_multiRow = TypedDict("ValuationDaily_basic_multiRow", {"ok": bool, "as_of": str, "data": Any, "meta": Any})
ValuationEv_bridgeRow = TypedDict("ValuationEv_bridgeRow", {"symbol": str, "name": str, "quote_date": str, "currency": str, "mv_currency": str, "price_currency": str, "price_last": float, "total_mv": float, "lease_liab": float, "restricted_cash": float, "diluted_shares": float, "net_debt": float, "ev_market": float, "target": float})
WorkoutBoardRow = TypedDict("WorkoutBoardRow", {"ok": bool, "as_of": str, "data": Any, "meta": Any})

class BankNS(_Ns):
    """银行资产质量（fund.bank）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 覆盖率：上市银行 41 家 × 2021–2025 五个年报期；非银行标的无此套指标（返回空）。 2018–2020 与半年报/季报未覆盖（源侧未提取）
    - 更新频率 = 年报频，且**非自动**：年报季后由维护者手工重跑物化，新一期入库后 board 的缺省期自动前移；无日更/季更承诺
    - status 五态必须逐行看：ok=三档断言全过；review=断言有未过项（值可疑）； unavailable=源侧不可得（该期无表/无合计行，**不是 0**）；missing_row=表在但缺 必要行（如缺分母）；out_of_range=量级不合理已弃值。把 review 当 ok 用=把可疑 数字当结论
    - 拨备两指标（覆盖率/拨贷比）覆盖率低是**源侧限制不是数据缺陷**：跨域取数 （拨备变动表期末余额 ÷ 五级分类分母），与披露值 2% 内对账通过才算 ok； 未过对账的如实标 review，缺期末余额行的标 unavailable。不必为此重试
    - disclosed_value 是年报披露值，只对三个指标有值：不良率（表内披露不良占比）、 拨备覆盖率、拨贷比；其余 7 个指标恒为 null（源侧不单独披露）
    - 与指标码族的分工：$NPLR/$LLPCR/$NPLR_LLPCR 是引擎实时求值口径（覆盖仅个别 银行），本域是年报原文五级分类表提取口径（覆盖 41 家 × 5 期、带质量状态）。 两者来源不同、数字可能不同，不可混用或互相校验
    - **不做数值换算**：value 是上游原值（率=百分数 1.2657=1.2657%、金额=百万元 或千元）。要「率=小数/额=元」请按 unit 自行换算——SDK 不替用户猜单位
    - **unit 不可全信**：库里金额一律写「百万元」，但部分银行（多为 2025 起新披露 表）实为千元。判别线索：同一 (证券, 报告期) 的 total_loans 实测两簇——百万元 上限 2.71e7、千元下限 1.34e8（间隙 5 倍、零重叠），>4e7 基本可判为千元表
    - **raw_value=0 不代表 0**：源侧不可得的期上游写了 0。status 非 ok 时 value 一律 不可用（unavailable=源侧无表/无合计行、missing_row=缺分母、review=值可疑）
    """

    def metrics(self, sym: str, period: str, _raw: bool = False) -> Any:
        """单家银行一期全部监管指标

:param sym: 6 位 A 股银行代码（也收带市场/交易所后缀写法）
:param period: 报告期 YYYY-MM-DD（年报期，已覆盖 2021-12-31 ~ 2025-12-31）

:returns: ARR · 10 行指标（指标固定序：规模→资产质量→五级分类→拨备）
        """
        return _out(self._client.call("bank.metrics", sym=sym, period=period, _raw=_raw), _raw, surface="bank.metrics")

    def series(self, sym: str, metric_id: str = 'bank.npl_ratio', _raw: bool = False) -> Any:
        """单家银行单指标五期序列

:param sym: 6 位 A 股银行代码（也收带市场/交易所后缀写法）
:param metric_id: 指标代码（bank. 前缀，见 bank.metric_ids；缺省 bank.npl_ratio）

:returns: ARR · 按期升序（旧→新）
        """
        kw: dict[str, Any] = {"sym": sym}
        if metric_id is not None:
            kw["metric_id"] = metric_id
        return _out(self._client.call("bank.series", **kw, _raw=_raw), _raw, surface="bank.series")

    def board(self, period: str = '', metric_id: str = 'bank.npl_ratio', _raw: bool = False) -> Any:
        """某期全行业单指标横截面

:param period: 报告期 YYYY-MM-DD；空 = 库内最新期末
:param metric_id: 指标代码（bank. 前缀，见 bank.metric_ids；缺省 bank.npl_ratio）

:returns: ARR · 按值升序（缺值在后）
        """
        kw: dict[str, Any] = {}
        if period is not None:
            kw["period"] = period
        if metric_id is not None:
            kw["metric_id"] = metric_id
        return _out(self._client.call("bank.board", **kw, _raw=_raw), _raw, surface="bank.board")

    def metric_ids(self, _raw: bool = False) -> Any:
        """银行指标代码目录

:returns: ARR · 10 行指标目录（固定序）
        """
        return _out(self._client.call("bank.metric_ids", _raw=_raw), _raw, surface="bank.metric_ids")

class BlocktradeNS(_Ns):
    """大宗交易（market.blocktrade）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 行内只有证券代码（无简称）；要名称请用 cli.stocks.list 或 cli.info.profile 关联
    - 单日榜按成交额降序取前 N；单票历史按日期收集、SDK 门面统一升序（date 升序）
    - 买卖方为营业部/机构名称原文；同一交易日同票可有多笔（不同价格/买卖方）
    - B 股（900xxx.SH / 200xxx.SZ）price 为外币报价（美元/港币）、amount 仍为人民币， price×volume≠amount 属正常口径差；本接口不做汇率换算，跨市场比较需自行折算
    - 2010 年至今全量（约 3,900 个交易日 / 60 万行）；早于 2010 年上游无数据
    """

    def by_date(self, trade_date: str, limit: int = 100, _raw: bool = False) -> Any:
        """指定交易日大宗交易

:param trade_date: 交易日 YYYY-MM-DD 或 YYYYMMDD
:param limit: 返回前 N 条（成交额降序）

:returns: ARR · 大宗交易行（成交额降序）
        """
        kw: dict[str, Any] = {"trade_date": trade_date}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("blocktrade.by_date", **kw, _raw=_raw), _raw, surface="blocktrade.by_date")

    def by_symbol(self, sym: str, limit: int = 100, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """单票大宗交易历史

:param sym: 6 位裸码或带 .SH/.SZ/.BJ 后缀
:param limit: 最近 N 条事件

:returns: ARR · 单票大宗事件行（date 升序；字段同 blocktrade.by_date）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("blocktrade.by_symbol", **kw, _raw=_raw), _raw, surface="blocktrade.by_symbol")

class BoardNS(_Ns):
    """板块资金流（market.board）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 来源 src ∈ ths_concept（ths 概念 386 行/日）/ ths_industry（ths 行业 90 行/日）/ dc（dc 概念+行业 1,081 行/日，content_type 区分）
    - 单日榜按 net_amount 降序取前 N，不是时间序列；ths 与 dc 板块代码/名称不互通，不做跨源映射
    - ths 有买卖总额与领涨股涨跌幅，dc 有四档单量金额与净额占比；缺失字段 nil（不补 0）
    - 市场广度 market_breadth（2025-04-15 起，日频，每交易日收盘后更新）：涵盖全市场涨跌家数、四板块涨跌停（主板 10% / 主板 ST 2026-05-06 起 5%→10% / 创业板与科创板 20% / 北交所 30%）、炸板与封板率、连板高度、昨日涨停晋级率与溢价、情绪阶段标签及五大指数涨跌；额=元、率=小数，缺失数值返回 nil（不补 0）
    - 涨跌停个股池 limit_pool / limit_pool_by_symbol（2025-04-15 起，与广度表同源双写）：指定/最新交易日全市场涨跌停/炸板/连板名单（status ∈ limit_up/limit_down/broken，连板数 streak 涨停首板=1），name 为当日历史简称（非现名回溯）；单票历史走 items_symbol 索引直查
    - 盘口异动 highlow（2026-12-04 起 60 日；2026-12-05 扩 20/90/240 日，4 档窗口）：全市场新高/新低个股截面（hiN ≥0.99 / loN ≤0.01，60 日与广度表 hi60/lo60 家数同口径），分页信封 + 行情/行业/市值列；EOD 选样；240 日（≈一年）窗口要求满 240 根日K（不足自动落榜），52 周（250 日）不提供（240≠250 不冒充）
    """

    def moneyflow(self, src: str, trade_date: str, limit: int = 100, _raw: bool = False) -> Any:
        """指定交易日板块资金流

:param src: 数据来源（枚举见取值）
:param trade_date: 交易日 YYYY-MM-DD 或 YYYYMMDD
:param limit: 返回前 N 个板块（按主力净流入降序）

:returns: ARR · 板块资金流行（净额降序；单位见域说明）
        """
        kw: dict[str, Any] = {"src": src, "trade_date": trade_date}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("board.moneyflow", **kw, _raw=_raw), _raw, surface="board.moneyflow")

    def moneyflow_last(self, src: str, limit: int = 100, _raw: bool = False) -> Any:
        """最新交易日板块资金流

:param src: 数据来源（枚举见取值）
:param limit: 返回前 N 个板块（按主力净流入降序）

:returns: ARR · 最新交易日板块资金流行（净额降序；其余字段同 board.moneyflow）
        """
        kw: dict[str, Any] = {"src": src}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("board.moneyflow_last", **kw, _raw=_raw), _raw, surface="board.moneyflow_last")

    def concepts_of(self, sym: str, _raw: bool = False) -> BoardConcepts_ofRow | dict[str, Any]:
        """单票概念标签

:param sym: 6 位裸码或带 .SH/.SZ/.BJ 后缀

:returns: MAP · symbol/name/tags（未收录返回 nil）
        """
        return _out(self._client.call("board.concepts_of", sym=sym, _raw=_raw), _raw, surface="board.concepts_of")

    def concept_members(self, name: str, limit: int = 100, _raw: bool = False) -> Any:
        """概念成份股

:param name: 概念名（名称包含匹配，如 白酒/机器人）
:param limit: 返回前 N 只（按代码升序截断）

:returns: ARR · 成份行（代码升序）
        """
        kw: dict[str, Any] = {"name": name}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("board.concept_members", **kw, _raw=_raw), _raw, surface="board.concept_members")

    def concept_list(self, limit: int = 0, _raw: bool = False) -> Any:
        """概念板块目录

:param limit: 返回前 N 个概念（按成员数降序）；0 或缺省=全量

:returns: ARR · 概念行（成员数降序，同数按概念名升序）
        """
        kw: dict[str, Any] = {}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("board.concept_list", **kw, _raw=_raw), _raw, surface="board.concept_list")

    def market_breadth(self, begin: str = '', end: str = '', limit: int = 60, _raw: bool = False) -> Any:
        """全市场每日广度与涨跌停情绪

:param begin: 开始日期 YYYY-MM-DD（可空）
:param end: 结束日期 YYYY-MM-DD（可空）
:param limit: 返回最近 N 个交易日（1–500，默认 60；Client 单次上限）

:returns: ARR · 市场广度行（额=元、率=小数；底层按交易日降序，门面按 date 升序）
        """
        kw: dict[str, Any] = {}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("board.market_breadth", **kw, _raw=_raw), _raw, surface="board.market_breadth")

    def limit_pool(self, trade_date: str = '', status: str = '', limit: int = 200, _raw: bool = False) -> Any:
        """每日涨跌停/炸板/连板个股池

:param trade_date: 交易日 YYYY-MM-DD（空=最新交易日）
:param status: 状态筛选（空=全部）
:param limit: 返回前 N 条（1–500，默认 200；档内排序=涨停按连板数降序→炸板→跌停）

:returns: ARR · 个股涨跌停/炸板行（date/symbol/name/board/status/streak/close/high/pct_chg/amount/turnover_rate）
        """
        kw: dict[str, Any] = {}
        if trade_date is not None:
            kw["trade_date"] = trade_date
        if status is not None:
            kw["status"] = status
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("board.limit_pool", **kw, _raw=_raw), _raw, surface="board.limit_pool")

    def limit_pool_by_symbol(self, sym: str, limit: int = 60, _raw: bool = False) -> Any:
        """单票历史涨跌停/炸板记录

:param sym: 6 位裸码（也接受 .SH/.SZ/.BJ 后缀）
:param limit: 最近 N 条事件（1–500，默认 60）

:returns: ARR · 单票历史涨跌停/炸板事件行（字段同 limit_pool，最新在前）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("board.limit_pool_by_symbol", **kw, _raw=_raw), _raw, surface="board.limit_pool_by_symbol")

    def highlow(self, indicator: str, page: int = 1, size: int = 20, sort: str = 'range_position', desc: bool | None = None, min_amount: float = 0, exclude_st: bool = True, exclude_new: bool = True, _raw: bool = False) -> BoardHighlowRow | dict[str, Any]:
        """盘口异动——新高/新低个股截面（20/60/90/240 日窗口）

:param indicator: 榜单方向与窗口（4 档窗口 × 新高/新低，枚举见取值）
:param page: 页码（1 起）
:param size: 每页行数（1–100，缺省 20）
:param sort: 排序列（缺省 range_position；canonical-only，无旧名别名）
:param desc: 降序开关；缺省 hi*=true、lo*=false（榜单语义：最强/最弱在前）
:param min_amount: 成交额下限（元，过滤流动性）
:param exclude_st: 剔除 ST
:param exclude_new: 剔除上市不足 0.25 年（20/60/90 窗口的短史票主要靠它挡；240 窗口另有满 240 根门闩）

:returns: MAP · 统一信封（ok/as_of/data/meta；data 含分页指标与 rows 行表 DataFrame）
        """
        kw: dict[str, Any] = {"indicator": indicator}
        if page is not None:
            kw["page"] = page
        if size is not None:
            kw["size"] = size
        if sort is not None:
            kw["sort"] = sort
        if desc is not None:
            kw["desc"] = desc
        if min_amount is not None:
            kw["min_amount"] = min_amount
        if exclude_st is not None:
            kw["exclude_st"] = exclude_st
        if exclude_new is not None:
            kw["exclude_new"] = exclude_new
        return _out(self._client.call("board.highlow", **kw, _raw=_raw), _raw, surface="board.highlow")

class BonusNS(_Ns):
    """分红（disc.bonus）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：cn/hk/us——美股 2026-12-02 实测 `dividend.history("AAPL")` 返回 15 条 （dps/除权日/派息日/公告日齐全、货币 USD）；美股分红窗口固定 cash 口径 （除权日往前 12 个月），不读 bonus.CNHK_WINDOW 的 fiscal 开关
    - 美股新鲜度预警：美股分红上游链（record-level）的自动刷新已于 2026-10-15 退役 （dag_registry 标 retired），当前仅靠 8-K/6-K 公告抽取增量 + 手动回补 （`dbtool trigger-crawl` 按票触发）。**不承诺日更**——查询前先看 `announce` 列 判断覆盖到哪一期
    - 美股派生字段缺失：payout_ratio / net_profit 对美股恒 0（上游未回填）。要派息率 请用 DPS ÷ 对应期 EPS 自行计算
    - 已知问题：最新年度/中期分红记录的 net_profit/payout_ratio 列可能回填滞后（暂为 0）， 仅影响 history 明细展示；筛选/快照走 TTM 股利支付率（$BONUS_TTM_RATE_LAST=分红/归母净利，勿与股息率 $BONUS_RATE_TTM_LAST 混淆）不受影响。 screen_quality 默认「精品」窗口=股息率>3% 且派息率 30%–70%，出界判 False 属设计
    - 已知问题：直调 bonus.query_count_window 恒返回 0（上游 count 聚合存在缺陷）； 需要窗口计数用 dividend.window_stats / dividend.history 自行统计（SDK 已按除权日 自行计数绕开该缺陷）
    """

    def query_list(self, sym: str, limit: int | None = None, _raw: bool = False) -> Any:
        """分红历史明细

:param sym: 6 位裸码
:param limit: 条数

:returns: ARR · 分红行（announce/ex_date/pay/dps/total/content/sas/payout_ratio/bonus_share/record_date/status/kind/ccy）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("bonus.query_list", **kw, _raw=_raw), _raw, surface="bonus.query_list")

    def query_last(self, sym: str, _raw: bool = False) -> BonusQuery_lastRow | dict[str, Any]:
        """最近一次分红

:returns: 分红行 MAP 或 nil
        """
        return _out(self._client.call("bonus.query_last", sym=sym, _raw=_raw), _raw, surface="bonus.query_last")

    def query_at_sas(self, sym: str, sas: str, _raw: bool = False) -> BonusQuery_at_sasRow | dict[str, Any]:
        """指定报告期分红

:param sas: 报告期，如 "2024-Q4"

:returns: 分红行 MAP 或 nil
        """
        return _out(self._client.call("bonus.query_at_sas", sym=sym, sas=sas, _raw=_raw), _raw, surface="bonus.query_at_sas")

    def dps_rpt(self, sym: str, _raw: bool = False) -> Any:
        """财报期每股分红

:returns: float · 财报期每股分红（元/股）
        """
        return _out(self._client.call("bonus.dps_rpt", sym=sym, _raw=_raw), _raw, surface="bonus.dps_rpt")

    def dps_rpt_asof(self, rows: list, asof: str, _raw: bool = False) -> Any:
        """财报期每股分红（截至日）

:param rows: dps_rpt 结果
:param asof: 截至日期

:returns: 截至日的 DPS
        """
        return _out(self._client.call("bonus.dps_rpt_asof", rows=rows, asof=asof, _raw=_raw), _raw, surface="bonus.dps_rpt_asof")

    def query_dps_window(self, sym: str, window: str, _raw: bool = False) -> Any:
        """窗口内每股股利合计

:param window: 窗口（如 3y）

:returns: float · 元/股
        """
        return _out(self._client.call("bonus.query_dps_window", sym=sym, window=window, _raw=_raw), _raw, surface="bonus.query_dps_window")

    def query_total_window(self, sym: str, window: str, _raw: bool = False) -> Any:
        """窗口内总分红

:returns: float · 元
        """
        return _out(self._client.call("bonus.query_total_window", sym=sym, window=window, _raw=_raw), _raw, surface="bonus.query_total_window")

    def query_count_window(self, sym: str, window: str, _raw: bool = False) -> Any:
        """窗口内分红次数

:returns: int
        """
        return _out(self._client.call("bonus.query_count_window", sym=sym, window=window, _raw=_raw), _raw, surface="bonus.query_count_window")

    def query_valid(self, sym: str, limit: int | None = None, _raw: bool = False) -> Any:
        """有效分红序列（过滤无效行）

:returns: ARR · 分红行
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("bonus.query_valid", **kw, _raw=_raw), _raw, surface="bonus.query_valid")

    def snapshot(self, sym: str | None = None, _raw: bool = False) -> BonusSnapshotRow | dict[str, Any]:
        """股息快照（比率均为小数：yield_ttm=0.036 即 3.6%）

:returns: MAP · 股息/率快照
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("bonus.snapshot", **kw, _raw=_raw), _raw, surface="bonus.snapshot")

    def snapshot_yield_ttm(self, sym: str, _raw: bool = False) -> Any:
        """LTM 股息率

:returns: float · 小数（0.0396 = 3.96%）
        """
        return _out(self._client.call("bonus.snapshot_yield_ttm", sym=sym, _raw=_raw), _raw, surface="bonus.snapshot_yield_ttm")

    def snapshot_payout_ttm(self, sym: str, _raw: bool = False) -> Any:
        """TTM 派息率

:returns: float · 小数（0.799 = 79.9%）
        """
        return _out(self._client.call("bonus.snapshot_payout_ttm", sym=sym, _raw=_raw), _raw, surface="bonus.snapshot_payout_ttm")

    def screen_active(self, sym: str | None = None, _raw: bool = False) -> Any:
        """近年有分红"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("bonus.screen_active", **kw, _raw=_raw), _raw, surface="bonus.screen_active")

    def screen_has_dividend(self, sym: str | None = None, min_yield: Any | None = None, _raw: bool = False) -> Any:
        """有分红记录"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if min_yield is not None:
            kw["min_yield"] = min_yield
        return _out(self._client.call("bonus.screen_has_dividend", **kw, _raw=_raw), _raw, surface="bonus.screen_has_dividend")

    def screen_high_yield(self, sym: str | None = None, min_yield: Any | None = None, _raw: bool = False) -> Any:
        """高股息"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if min_yield is not None:
            kw["min_yield"] = min_yield
        return _out(self._client.call("bonus.screen_high_yield", **kw, _raw=_raw), _raw, surface="bonus.screen_high_yield")

    def screen_ample_payout(self, sym: str | None = None, _raw: bool = False) -> Any:
        """慷慨派息"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("bonus.screen_ample_payout", **kw, _raw=_raw), _raw, surface="bonus.screen_ample_payout")

    def screen_danger_payout(self, sym: str | None = None, _raw: bool = False) -> Any:
        """派息不可持续"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("bonus.screen_danger_payout", **kw, _raw=_raw), _raw, surface="bonus.screen_danger_payout")

    def screen_quality(self, sym: str | None = None, min_yield: Any | None = None, payout_min: Any | None = None, payout_max: Any | None = None, _raw: bool = False) -> Any:
        """分红质量优"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if min_yield is not None:
            kw["min_yield"] = min_yield
        if payout_min is not None:
            kw["payout_min"] = payout_min
        if payout_max is not None:
            kw["payout_max"] = payout_max
        return _out(self._client.call("bonus.screen_quality", **kw, _raw=_raw), _raw, surface="bonus.screen_quality")

    def screen_stable_yield(self, sym: str | None = None, _raw: bool = False) -> Any:
        """股息稳定"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("bonus.screen_stable_yield", **kw, _raw=_raw), _raw, surface="bonus.screen_stable_yield")

    def screen_improving_yield(self, sym: str | None = None, _raw: bool = False) -> Any:
        """股息改善"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("bonus.screen_improving_yield", **kw, _raw=_raw), _raw, surface="bonus.screen_improving_yield")

    def screen_trend_ok(self, sym: str | None = None, _raw: bool = False) -> Any:
        """分红趋势健康"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("bonus.screen_trend_ok", **kw, _raw=_raw), _raw, surface="bonus.screen_trend_ok")

    def screen_declining_yield(self, sym: str | None = None, _raw: bool = False) -> Any:
        """股息下滑"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("bonus.screen_declining_yield", **kw, _raw=_raw), _raw, surface="bonus.screen_declining_yield")

    def screen_undervalued_yield(self, sym: str | None = None, min_yield: Any | None = None, min_pct: Any | None = None, _raw: bool = False) -> Any:
        """低估+高股息"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if min_yield is not None:
            kw["min_yield"] = min_yield
        if min_pct is not None:
            kw["min_pct"] = min_pct
        return _out(self._client.call("bonus.screen_undervalued_yield", **kw, _raw=_raw), _raw, surface="bonus.screen_undervalued_yield")

    def index_where_active(self, _raw: bool = False) -> Any:
        """where·有分红"""
        return _out(self._client.call("bonus.index_where_active", _raw=_raw), _raw, surface="bonus.index_where_active")

    def index_where_no_dividend(self, _raw: bool = False) -> Any:
        """where·无分红"""
        return _out(self._client.call("bonus.index_where_no_dividend", _raw=_raw), _raw, surface="bonus.index_where_no_dividend")

    def index_where_has_dividend(self, _raw: bool = False) -> Any:
        """where·有记录"""
        return _out(self._client.call("bonus.index_where_has_dividend", _raw=_raw), _raw, surface="bonus.index_where_has_dividend")

    def index_where_high_yield(self, _raw: bool = False) -> Any:
        """where·高股息"""
        return _out(self._client.call("bonus.index_where_high_yield", _raw=_raw), _raw, surface="bonus.index_where_high_yield")

    def index_where_high_yield_5(self, _raw: bool = False) -> Any:
        """where·连续5年高股息"""
        return _out(self._client.call("bonus.index_where_high_yield_5", _raw=_raw), _raw, surface="bonus.index_where_high_yield_5")

    def index_where_ample_payout(self, _raw: bool = False) -> Any:
        """where·慷慨派息"""
        return _out(self._client.call("bonus.index_where_ample_payout", _raw=_raw), _raw, surface="bonus.index_where_ample_payout")

    def index_where_danger_payout(self, _raw: bool = False) -> Any:
        """where·派息危险"""
        return _out(self._client.call("bonus.index_where_danger_payout", _raw=_raw), _raw, surface="bonus.index_where_danger_payout")

    def index_where_quality(self, _raw: bool = False) -> Any:
        """where·质量"""
        return _out(self._client.call("bonus.index_where_quality", _raw=_raw), _raw, surface="bonus.index_where_quality")

    def index_where_stable(self, _raw: bool = False) -> Any:
        """where·稳定"""
        return _out(self._client.call("bonus.index_where_stable", _raw=_raw), _raw, surface="bonus.index_where_stable")

    def index_where_improving(self, _raw: bool = False) -> Any:
        """where·改善"""
        return _out(self._client.call("bonus.index_where_improving", _raw=_raw), _raw, surface="bonus.index_where_improving")

    def index_where_declining(self, _raw: bool = False) -> Any:
        """where·下滑"""
        return _out(self._client.call("bonus.index_where_declining", _raw=_raw), _raw, surface="bonus.index_where_declining")

    def index_where_trend_up(self, _raw: bool = False) -> Any:
        """where·趋势向上"""
        return _out(self._client.call("bonus.index_where_trend_up", _raw=_raw), _raw, surface="bonus.index_where_trend_up")

    def index_where_undervalued(self, _raw: bool = False) -> Any:
        """where·低估"""
        return _out(self._client.call("bonus.index_where_undervalued", _raw=_raw), _raw, surface="bonus.index_where_undervalued")

    def index_yield_bin_expr(self, _raw: bool = False) -> Any:
        """股息率分桶 where 表达式"""
        return _out(self._client.call("bonus.index_yield_bin_expr", _raw=_raw), _raw, surface="bonus.index_yield_bin_expr")

    def index_field_load(self, idx: Any | None = None, fields: list | None = None, _raw: bool = False) -> BonusIndex_field_loadRow | dict[str, Any]:
        """分红索引字段预加载"""
        kw: dict[str, Any] = {}
        if idx is not None:
            kw["idx"] = idx
        if fields is not None:
            kw["fields"] = fields
        return _out(self._client.call("bonus.index_field_load", **kw, _raw=_raw), _raw, surface="bonus.index_field_load")

    def index_field_load_analysis(self, idx: Any | None = None, _raw: bool = False) -> BonusIndex_field_load_analysisRow | dict[str, Any]:
        """分红分析字段预加载"""
        kw: dict[str, Any] = {}
        if idx is not None:
            kw["idx"] = idx
        return _out(self._client.call("bonus.index_field_load_analysis", **kw, _raw=_raw), _raw, surface="bonus.index_field_load_analysis")

    def index_fields_basic(self, _raw: bool = False) -> Any:
        """分红基础字段列表"""
        return _out(self._client.call("bonus.index_fields_basic", _raw=_raw), _raw, surface="bonus.index_fields_basic")

    def index_fields_analysis(self, _raw: bool = False) -> Any:
        """分红分析字段列表"""
        return _out(self._client.call("bonus.index_fields_analysis", _raw=_raw), _raw, surface="bonus.index_fields_analysis")

class BuybackNS(_Ns):
    """股东与股本（corp.equity）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：域 markets 为子函数并集——股东/股本/回购/解禁等披露面仅 A 股（沪深交易所披露口径）；高管名册（equity.query_executives）覆盖 cn/hk/us；公司档案部分经 cli.info 含 hk/us
    - 公司档案（名称/行业/上市日期/简介）经 cli.info.profile() 与 fund.indicators 的 profile 指标组（$NAME/$INDUSTRY_CUR/$ORG_ORGTYPE/$ORG_LISTINGDATE）获取
    - 比例字段换算以各函数 units 声明为准（同接口内可能混排：institution_summary 的 all_shares_ratio 为百分数、total_shares_ratio 已是小数）；ranges 为 2026-10-28 live 审计实测界；其余未声明字段保持披露原值
    - 2026-10-28 审计已核验为元/股/小数并补 ranges：reorg.deal_amount（元）、 violation.punish_amt（元）、executives.salary（元/年）、capital_change.total_shares （股）、holdernum 比例族（小数）、pledge_market.pledge_ratio_total（小数， 上游 inventory cn「百分数」为遗留标注）；guarantee_amt、exec_change 族仍待样本
    - query_exec_change_at / query_capital_change_at 按报告期取数（annual 如 2024、 sampling 如 Q4）
    """

    def snapshot(self, sym: str, _raw: bool = False) -> BuybackSnapshotRow | dict[str, Any]:
        """回购六口径快照

:param sym: 6 位 A 股裸码（本面仅 A 股；港股/美股调用返回空结果 + market_note，不发请求不计 EC）

:returns: MAP · 回购六口径（元/原币；无数据源字段 nil，不伪造 0）
        """
        return _out(self._client.call("buyback.snapshot", sym=sym, _raw=_raw), _raw, surface="buyback.snapshot")

class CalendarNS(_Ns):
    """交易日历（market.calendar）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：cn / hk / us 三市场全覆盖（1.1.0 起按 market 路由，1.2.0 补齐 hk 港交所年历）
    - days 返回 date 升序（旧→新，2.0 标准）；跨年区间自动合并年档， 年档缺失（如次年历未灌）按空处理——返回行数即覆盖度，**返空不代表休市**
    - hk 档来自港交所年历（香港回归纪念日/佛诞/重阳/圣诞/复活节等休市）；us 档来自 NYSE 年历 （感恩节/独立日/圣诞等休市），均只含交易日行，与 A 股档同形（is_open 由「有行」表达）
    - next 交易日不足 N 个时如实返回（LEN 判断），绝不静默循环补齐
    """

    def days(self, begin: str | None = None, end: str | None = None, limit: int | None = None, _raw: bool = False) -> Any:
        """交易日历区间"""
        kw: dict[str, Any] = {}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("calendar.days", **kw, _raw=_raw), _raw, surface="calendar.days")

    def is_open(self, date: str | None = None, _raw: bool = False) -> Any:
        """是否交易日"""
        kw: dict[str, Any] = {}
        if date is not None:
            kw["date"] = date
        return _out(self._client.call("calendar.is_open", **kw, _raw=_raw), _raw, surface="calendar.is_open")

    def next(self, date: str | None = None, n: int | None = None, _raw: bool = False) -> Any:
        """之后 N 个交易日"""
        kw: dict[str, Any] = {}
        if date is not None:
            kw["date"] = date
        if n is not None:
            kw["n"] = n
        return _out(self._client.call("calendar.next", **kw, _raw=_raw), _raw, surface="calendar.next")

class CbondNS(_Ns):
    """可转债（market.cbond）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：仅 A 股（沪深可转债）
    - quote_list/latest_quotes/board 为全市场快照（按日更新）；of_stock 按正股取关联债
    - 在市判据用 outstanding 字段（余额>0 且未到期）。仅判 remainSize>0 会把已到期债当在标
    - callHits 统计正股无复权收盘 ≥ 强赎触发价的近 30 个交易日天数，仅股价已跨线时返回；勿以单日价判定已满足
    - resetFloor / resetMeeting 等 reset* 字段取自 resetEvent（仍在进行中的下修提议），不是 event
    - event 是最新一条公告，不分类型——回售/转股结果会挤掉下修提议，取下修信息须用 resetEvent
    - kline_window 返回 store 列式窗口（open/close/high/low/volume/amount），samplingName 为降序需自行反转
    - min1_live 为缓存命中制，miss 返回 nil
    - event_list 深度是 90 个 YEAR_DAY 文档（约 111 自然日），更老的条款公告不在返回内
    - 转股价全历史走 cbond.price_steps（2008-01-02 起 18 年，992 只债）：按债索引点查 + 台阶压缩（分红除权微调与下修跳变一体覆盖），解决 event_rows_of 仅 111 天窗且全市场扫描成本高的问题
    - board 不含 volume/amount——成交额与换手率须经 kline_window 批量取（call_batch，每批 ≤120 只）
    - board 不含债券信用评级、基金持仓、正股流通市值；需评级时用 notice 域公告原文抽取，勿以其他指标冒充
    - kline_window 可批量：标的参数名为 code，call_batch 一次 eval 拼 MAP 即覆盖全表（省请求次数，不省 EC）
    """

    def board(self, _raw: bool = False) -> Any:
        """转债全市场面板（快照+最新事件+盘中价+callHits+下修地板价）

:returns: ARR · 面板行（fmt_quote 快照行 + 最新事件/下修地板/盘中价/计数合并）
        """
        return _out(self._client.call("cbond.board", _raw=_raw), _raw, surface="cbond.board")

    def quote_list(self, _raw: bool = False) -> Any:
        """转债合约快照全表

:returns: ARR · 原始快照行（snake_case，未规范化）
        """
        return _out(self._client.call("cbond.quote_list", _raw=_raw), _raw, surface="cbond.quote_list")

    def latest_quotes(self, _raw: bool = False) -> Any:
        """转债最新快照

:returns: ARR · 规范化快照行（每债取 asOf 最新一行；fmt_quote 全键合同）
        """
        return _out(self._client.call("cbond.latest_quotes", _raw=_raw), _raw, surface="cbond.latest_quotes")

    def of_stock(self, stk: Any | None = None, _raw: bool = False) -> Any:
        """正股关联转债

:returns: ARR · 该公司全部转债快照行（含已到期历史债，按 outstanding 过滤；键位同 cbond.latest_quotes）
        """
        kw: dict[str, Any] = {}
        if stk is not None:
            kw["stk"] = stk
        return _out(self._client.call("cbond.of_stock", **kw, _raw=_raw), _raw, surface="cbond.of_stock")

    def event_list(self, _raw: bool = False) -> Any:
        """转债条款事件列表"""
        return _out(self._client.call("cbond.event_list", _raw=_raw), _raw, surface="cbond.event_list")

    def event_rows_of(self, sym: Any | None = None, _raw: bool = False) -> Any:
        """单标的条款事件"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("cbond.event_rows_of", **kw, _raw=_raw), _raw, surface="cbond.event_rows_of")

    def query(self, sym: Any | None = None, limit: Any | None = None, _raw: bool = False) -> Any:
        """按标的查条款事件

:returns: ARR · 条款事件行（fmt_event 规范化投影；键位以 cbond.fmt_event 显式字面量为准，2026-12-01 溯源）
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("cbond.query", **kw, _raw=_raw), _raw, surface="cbond.query")

    def call_hits(self, code: Any | None = None, trig: Any | None = None, _raw: bool = False) -> Any:
        """强赎触发计数

:returns: int · 近 30 个交易日正股收盘 ≥ 触发价的天数
        """
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        if trig is not None:
            kw["trig"] = trig
        return _out(self._client.call("cbond.call_hits", **kw, _raw=_raw), _raw, surface="cbond.call_hits")

    def price_steps(self, code: str, limit: int = 60, _raw: bool = False) -> Any:
        """单债转股价全历史台阶

:param code: 6 位转债代码（也接受 .SH/.SZ 后缀）
:param limit: 最近 N 个台阶（1–500，默认 60）

:returns: ARR · 转股价台阶行（date/price/prev/change/src；底层最新在前，门面按 date 升序）
        """
        kw: dict[str, Any] = {"code": code}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("cbond.price_steps", **kw, _raw=_raw), _raw, surface="cbond.price_steps")

    def kline_window(self, code: Any | None = None, n: Any | None = None, _raw: bool = False) -> Any:
        """转债日K窗口"""
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        if n is not None:
            kw["n"] = n
        return _out(self._client.call("cbond.kline_window", **kw, _raw=_raw), _raw, surface="cbond.kline_window")

    def min1_live(self, code: Any | None = None, _raw: bool = False) -> Any:
        """转债盘中1分钟"""
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        return _out(self._client.call("cbond.min1_live", **kw, _raw=_raw), _raw, surface="cbond.min1_live")

    def min1_meta(self, code: Any | None = None, _raw: bool = False) -> CbondMin1_metaRow | dict[str, Any]:
        """转债盘中元信息

:returns: MAP · 盘中元信息（分时缓存未就绪/未开盘返回 nil）
        """
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        return _out(self._client.call("cbond.min1_meta", **kw, _raw=_raw), _raw, surface="cbond.min1_meta")

    def universe_codes(self, _raw: bool = False) -> Any:
        """转债代码全集"""
        return _out(self._client.call("cbond.universe_codes", _raw=_raw), _raw, surface="cbond.universe_codes")

    def card(self, code: Any | None = None, _raw: bool = False) -> CbondCardRow | dict[str, Any]:
        """转债个券详情（一次全量返回九键；退市/停牌债 quote 为空、counts 为 nil，其余按债键照常返回）

:returns: MAP · {quote, terms, counts, region, concepts, projects, share, holders, institution}
        """
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        return _out(self._client.call("cbond.card", **kw, _raw=_raw), _raw, surface="cbond.card")

    def one_quote(self, code: Any | None = None, _raw: bool = False) -> CbondOne_quoteRow | dict[str, Any]:
        """单债最新快照（只 fmt 命中行）

:returns: MAP · 规范化快照行（键位同 cbond.latest_quotes 行；未收录返空对象）
        """
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        return _out(self._client.call("cbond.one_quote", **kw, _raw=_raw), _raw, surface="cbond.one_quote")

    def terms(self, code: str, _raw: bool = False) -> CbondTermsRow | dict[str, Any]:
        """转债条款档案（条款原文/评级/担保）

:param code: 6 位转债代码

:returns: MAP · 条款原文与评级（terms DAG 未跑/未收录该债返空对象）
        """
        return _out(self._client.call("cbond.terms", code=code, _raw=_raw), _raw, surface="cbond.terms")

    def terms_list(self, _raw: bool = False) -> Any:
        """转债条款档案全表（terms DAG 未跑返回空）"""
        return _out(self._client.call("cbond.terms_list", _raw=_raw), _raw, surface="cbond.terms_list")

    def counts(self, code: str, _raw: bool = False) -> CbondCountsRow | dict[str, Any]:
        """强赎/下修/回售三项计数与窗口

:param code: 6 位转债代码

:returns: MAP · 计数与窗口（快照 DAG 未给计数时缺 hits 三键）
        """
        return _out(self._client.call("cbond.counts", code=code, _raw=_raw), _raw, surface="cbond.counts")

    def count_hits(self, code: Any | None = None, trig: Any | None = None, window: Any | None = None, _raw: bool = False) -> Any:
        """正股收盘≥触发价天数（按交易日窗）"""
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        if trig is not None:
            kw["trig"] = trig
        if window is not None:
            kw["window"] = window
        return _out(self._client.call("cbond.count_hits", **kw, _raw=_raw), _raw, surface="cbond.count_hits")

    def count_below(self, code: Any | None = None, trig: Any | None = None, window: Any | None = None, _raw: bool = False) -> Any:
        """正股收盘<触发价天数（下修/回售用）"""
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        if trig is not None:
            kw["trig"] = trig
        if window is not None:
            kw["window"] = window
        return _out(self._client.call("cbond.count_below", **kw, _raw=_raw), _raw, surface="cbond.count_below")

    def history(self, code: str, n: int = 60, _raw: bool = False) -> Any:
        """转债近 N 日历史（快照+债 K；快照上线前区间自动补齐）

:param code: 6 位转债代码
:param n: 条数，默认 60

:returns: ARR · 转债历史行
        """
        kw: dict[str, Any] = {"code": code}
        if n is not None:
            kw["n"] = n
        return _out(self._client.call("cbond.history", **kw, _raw=_raw), _raw, surface="cbond.history")

    def notices(self, code: Any | None = None, limit: Any | None = None, _raw: bool = False) -> Any:
        """正股近 5 年转债相关公告（上限 200）

:returns: ARR · 公告行（notice.fmt_maps 同合同，按转债关键词过滤）
        """
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("cbond.notices", **kw, _raw=_raw), _raw, surface="cbond.notices")

    def market(self, _raw: bool = False) -> CbondMarketRow | dict[str, Any]:
        """转债市场截面（价格/溢价中位数与折价只数）

:returns: MAP · 中位数与折价只数
        """
        return _out(self._client.call("cbond.market", _raw=_raw), _raw, surface="cbond.market")

    def concepts_of(self, stk: Any | None = None, _raw: bool = False) -> Any:
        """正股概念标签（精确题材匹配前 12）"""
        kw: dict[str, Any] = {}
        if stk is not None:
            kw["stk"] = stk
        return _out(self._client.call("cbond.concepts_of", **kw, _raw=_raw), _raw, surface="cbond.concepts_of")

    def holders(self, code: str, _raw: bool = False) -> CbondHoldersRow | dict[str, Any]:
        """十大持有人最新报告

:param code: 6 位转债代码

:returns: MAP · 持有人报告（按报告期+来源取最新；无报告返回空对象）
        """
        return _out(self._client.call("cbond.holders", code=code, _raw=_raw), _raw, surface="cbond.holders")

    def holders_list(self, code: Any | None = None, _raw: bool = False) -> Any:
        """十大持有人报告序列"""
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        return _out(self._client.call("cbond.holders_list", **kw, _raw=_raw), _raw, surface="cbond.holders_list")

    def institution(self, code: Any | None = None, _raw: bool = False) -> CbondInstitutionRow | dict[str, Any]:
        """机构持仓（基金数与持仓市值下限）

:returns: MAP · 基金持仓聚合（季报只披露前五名债，聚合值为下限；无数据返回空对象）
        """
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        return _out(self._client.call("cbond.institution", **kw, _raw=_raw), _raw, surface="cbond.institution")

    def fund_hold_of(self, code: Any | None = None, _raw: bool = False) -> Any:
        """机构持仓聚合（底层读取）"""
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        return _out(self._client.call("cbond.fund_hold_of", **kw, _raw=_raw), _raw, surface="cbond.fund_hold_of")

    def latest_share(self, code: str, _raw: bool = False) -> CbondLatest_shareRow | dict[str, Any]:
        """最新转股结果（剩余规模与已转股比例）

:param code: 6 位转债代码

:returns: MAP · 最新转股结果行（该债未披露过转股结果返空对象）
        """
        return _out(self._client.call("cbond.latest_share", code=code, _raw=_raw), _raw, surface="cbond.latest_share")

    def share_list(self, code: Any | None = None, _raw: bool = False) -> Any:
        """转股结果公告序列（约 24 份覆盖 6 年）"""
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        return _out(self._client.call("cbond.share_list", **kw, _raw=_raw), _raw, surface="cbond.share_list")

    def projects(self, code: Any | None = None, _raw: bool = False) -> CbondProjectsRow | dict[str, Any]:
        """转债募集资金投向

:returns: MAP · 募投项目与用途说明（募投 DAG 未跑/未收录该债返空对象）
        """
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        return _out(self._client.call("cbond.projects", **kw, _raw=_raw), _raw, surface="cbond.projects")

    def project_of(self, code: Any | None = None, _raw: bool = False) -> Any:
        """募集资金投向档案（底层读取）"""
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = code
        return _out(self._client.call("cbond.project_of", **kw, _raw=_raw), _raw, surface="cbond.project_of")

class EquityNS(_Ns):
    """股东与股本（corp.equity）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：域 markets 为子函数并集——股东/股本/回购/解禁等披露面仅 A 股（沪深交易所披露口径）；高管名册（equity.query_executives）覆盖 cn/hk/us；公司档案部分经 cli.info 含 hk/us
    - 公司档案（名称/行业/上市日期/简介）经 cli.info.profile() 与 fund.indicators 的 profile 指标组（$NAME/$INDUSTRY_CUR/$ORG_ORGTYPE/$ORG_LISTINGDATE）获取
    - 比例字段换算以各函数 units 声明为准（同接口内可能混排：institution_summary 的 all_shares_ratio 为百分数、total_shares_ratio 已是小数）；ranges 为 2026-10-28 live 审计实测界；其余未声明字段保持披露原值
    - 2026-10-28 审计已核验为元/股/小数并补 ranges：reorg.deal_amount（元）、 violation.punish_amt（元）、executives.salary（元/年）、capital_change.total_shares （股）、holdernum 比例族（小数）、pledge_market.pledge_ratio_total（小数， 上游 inventory cn「百分数」为遗留标注）；guarantee_amt、exec_change 族仍待样本
    - query_exec_change_at / query_capital_change_at 按报告期取数（annual 如 2024、 sampling 如 Q4）
    """

    def query_holder10(self, sym: str | None = None, _raw: bool = False) -> Any:
        """最新一期十大流通股东"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("equity.query_holder10", **kw, _raw=_raw), _raw, surface="equity.query_holder10")

    def query_holder10_history(self, sym: str, limit_periods: int = 8, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """十大流通股东多期历史

:param sym: 6 位裸码（A 股）
:param limit_periods: 最近 N 个报告期（1–48；按期下推 store.query，8 期约 3 万 EC 量级）

:returns: ARR · 多期十大流通股东行（期次升序、期内名次升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit_periods is not None:
            kw["limit_periods"] = limit_periods
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_holder10_history", **kw, _raw=_raw), _raw, surface="equity.query_holder10_history")

    def query_holdernum(self, sym: str | None = None, _raw: bool = False) -> Any:
        """最新股东户数"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("equity.query_holdernum", **kw, _raw=_raw), _raw, surface="equity.query_holdernum")

    def query_holdernum_history(self, sym: str, limit: int = 40, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """股东户数历史序列

:param sym: 6 位裸码或带 .SH/.SZ/.BJ 后缀
:param limit: 最近 N 期（40 期≈10 年；上限 500）

:returns: ARR · 户数历史行（END_DATE 升序，最近 N 期）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_holdernum_history", **kw, _raw=_raw), _raw, surface="equity.query_holdernum_history")

    def query_pledge_detail(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """主要股东质押明细"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_pledge_detail", **kw, _raw=_raw), _raw, surface="equity.query_pledge_detail")

    def query_pledge_summary(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """公司质押比例

:returns: ARR · 公司质押汇总行
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_pledge_summary", **kw, _raw=_raw), _raw, surface="equity.query_pledge_summary")

    def query_pledge_market(self, limit: int | None = None, _raw: bool = False) -> Any:
        """市场整体质押"""
        kw: dict[str, Any] = {}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("equity.query_pledge_market", **kw, _raw=_raw), _raw, surface="equity.query_pledge_market")

    def query_pledge_industry(self, limit: int | None = None, _raw: bool = False) -> Any:
        """行业质押比例

:returns: ARR · 行业质押汇总行
        """
        kw: dict[str, Any] = {}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("equity.query_pledge_industry", **kw, _raw=_raw), _raw, surface="equity.query_pledge_industry")

    def query_pledge_org(self, limit: int | None = None, _raw: bool = False) -> Any:
        """质押机构分布

:returns: ARR · 质押机构行
        """
        kw: dict[str, Any] = {}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("equity.query_pledge_org", **kw, _raw=_raw), _raw, surface="equity.query_pledge_org")

    def query_institution_detail(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """机构持股明细"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_institution_detail", **kw, _raw=_raw), _raw, surface="equity.query_institution_detail")

    def query_institution_summary(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """机构持仓占比"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_institution_summary", **kw, _raw=_raw), _raw, surface="equity.query_institution_summary")

    def query_hgt(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """沪港通持股（互联互通/北向资金持股）

:returns: ARR · 沪港通持股行（含数据日 trade_date）
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_hgt", **kw, _raw=_raw), _raw, surface="equity.query_hgt")

    def query_national_team(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """国家队持股"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_national_team", **kw, _raw=_raw), _raw, surface="equity.query_national_team")

    def query_release(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """限售解禁日程"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_release", **kw, _raw=_raw), _raw, surface="equity.query_release")

    def query_release_batches(self, sym: str, limit: int = 40, _raw: bool = False) -> Any:
        """限售解禁批次明细

:param sym: 股票代码
:param limit: 批次条数（PROPS 形态受 limit 约束）

:returns: ARR · 解禁批次行（股数=万股、市值=亿元；*_pct 字段为 57.55=57.55% 口径）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("equity.query_release_batches", **kw, _raw=_raw), _raw, surface="equity.query_release_batches")

    def query_release_holders(self, sym: str, limit: int = 40, _raw: bool = False) -> EquityQuery_release_holdersRow | dict[str, Any]:
        """历史解禁股东（前 N 大）

:param sym: 股票代码
:param limit: 返回前 N 大（按新增上市股份降序）

:returns: MAP · {rows, total, shown, truncated}
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("equity.query_release_holders", **kw, _raw=_raw), _raw, surface="equity.query_release_holders")

    def query_buyback_plan(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """回购方案全览

:returns: ARR · 回购方案行
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_buyback_plan", **kw, _raw=_raw), _raw, surface="equity.query_buyback_plan")

    def query_buyback_detail(self, sym: str | None = None, _raw: bool = False) -> EquityQuery_buyback_detailRow | dict[str, Any]:
        """回购执行明细

:returns: 单行回购执行明细；查无数据为 None（单实体快照，不返回空数组/空壳）
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("equity.query_buyback_detail", **kw, _raw=_raw), _raw, surface="equity.query_buyback_detail")

    def query_reorg(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """并购重组"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_reorg", **kw, _raw=_raw), _raw, surface="equity.query_reorg")

    def query_related_trade(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """关联交易

:returns: ARR · 关联交易行
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_related_trade", **kw, _raw=_raw), _raw, surface="equity.query_related_trade")

    def query_concert(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """一致行动人

:returns: ARR · 一致行动人行
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_concert", **kw, _raw=_raw), _raw, surface="equity.query_concert")

    def query_guarantee(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """对外担保

:returns: ARR · 担保行
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_guarantee", **kw, _raw=_raw), _raw, surface="equity.query_guarantee")

    def query_litigation(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """诉讼记录

:returns: ARR · 诉讼行
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_litigation", **kw, _raw=_raw), _raw, surface="equity.query_litigation")

    def query_violation(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """违规处罚

:returns: ARR · 违规处罚行
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_violation", **kw, _raw=_raw), _raw, surface="equity.query_violation")

    def query_executives(self, sym: str | None = None, _raw: bool = False) -> Any:
        """高管名册

:returns: ARR · 高管行
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("equity.query_executives", **kw, _raw=_raw), _raw, surface="equity.query_executives")

    def query_exec_change(self, sym: str | None = None, _raw: bool = False) -> EquityQuery_exec_changeRow | dict[str, Any]:
        """高管增减持最新"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("equity.query_exec_change", **kw, _raw=_raw), _raw, surface="equity.query_exec_change")

    def query_exec_change_at(self, sym: str | None = None, annual: int | None = None, sampling: str | None = None, _raw: bool = False) -> EquityQuery_exec_change_atRow | dict[str, Any]:
        """指定报告期增减持"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if annual is not None:
            kw["annual"] = annual
        if sampling is not None:
            kw["sampling"] = sampling
        return _out(self._client.call("equity.query_exec_change_at", **kw, _raw=_raw), _raw, surface="equity.query_exec_change_at")

    def query_exec_change_history(self, sym: str, limit: int = 120, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """高管逐笔增减持历史

:param sym: 裸码（cn 6 位 / hk 5 位）
:param limit: 最近 N 笔事件（1–200；上限同专业版，逐笔按事件计费）

:returns: ARR · 逐笔增减持事件行（日期升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_exec_change_history", **kw, _raw=_raw), _raw, surface="equity.query_exec_change_history")

    def query_staff(self, sym: str, years: int = 10, _raw: bool = False) -> Any:
        """员工构成（年度）

:param sym: 6 位裸码（A 股）
:param years: 最近 N 个年报期（1–30；只取 Q4 年报档）

:returns: ARR · 年度员工构成行（year 升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if years is not None:
            kw["years"] = years
        return _out(self._client.call("equity.query_staff", **kw, _raw=_raw), _raw, surface="equity.query_staff")

    def query_raise_projects(self, sym: str, limit: int = 100, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """募集资金项目

:param sym: 6 位裸码（A 股）
:param limit: 最多返回条数（1–200）

:returns: ARR · 募投项目行（公告日新→旧）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_raise_projects", **kw, _raw=_raw), _raw, surface="equity.query_raise_projects")

    def query_lt_equity(self, sym: str, years: int = 10, _raw: bool = False) -> Any:
        """长期股权投资多期统计

:param sym: 6 位裸码（A 股）
:param years: 最近 N 个报告期（1–30）

:returns: ARR · 报告期行（end_date 升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if years is not None:
            kw["years"] = years
        return _out(self._client.call("equity.query_lt_equity", **kw, _raw=_raw), _raw, surface="equity.query_lt_equity")

    def query_wealth_mgmt(self, sym: str, limit: int = 100, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """委托理财逐笔

:param sym: 6 位裸码（A 股）
:param limit: 最多返回条数（1–500）

:returns: ARR · 理财行（公告日新→旧）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("equity.query_wealth_mgmt", **kw, _raw=_raw), _raw, surface="equity.query_wealth_mgmt")

    def query_securities(self, sym: str, years: int = 10, _raw: bool = False) -> Any:
        """证券投资多期汇总

:param sym: 6 位裸码（A 股）
:param years: 最近 N 个报告期（1–30）

:returns: ARR · 报告期行（end_date 升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if years is not None:
            kw["years"] = years
        return _out(self._client.call("equity.query_securities", **kw, _raw=_raw), _raw, surface="equity.query_securities")

    def query_contract_stats(self, sym: str, years: int = 10, _raw: bool = False) -> Any:
        """重大合同年度统计

:param sym: 6 位裸码（A 股）
:param years: 最近 N 个年度（1–30）

:returns: ARR · 年度行（year 升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if years is not None:
            kw["years"] = years
        return _out(self._client.call("equity.query_contract_stats", **kw, _raw=_raw), _raw, surface="equity.query_contract_stats")

    def query_contracts(self, sym: str, limit: int = 100, year: int = 0, _raw: bool = False) -> Any:
        """重大合同逐笔明细

:param sym: 6 位裸码（A 股）
:param limit: 最多返回条数（1–200）
:param year: 按年度过滤（0=全部）

:returns: ARR · 合同行（年度+披露日新→旧）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if year is not None:
            kw["year"] = year
        return _out(self._client.call("equity.query_contracts", **kw, _raw=_raw), _raw, surface="equity.query_contracts")

    def query_capital_change(self, sym: str | None = None, _raw: bool = False) -> EquityQuery_capital_changeRow | dict[str, Any]:
        """股本结构最新"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("equity.query_capital_change", **kw, _raw=_raw), _raw, surface="equity.query_capital_change")

    def query_capital_change_at(self, sym: str | None = None, annual: int | None = None, sampling: str | None = None, _raw: bool = False) -> EquityQuery_capital_change_atRow | dict[str, Any]:
        """指定报告期股本

:returns: MAP · 股本行 + 回显 annual/sampling + end_date
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if annual is not None:
            kw["annual"] = annual
        if sampling is not None:
            kw["sampling"] = sampling
        return _out(self._client.call("equity.query_capital_change_at", **kw, _raw=_raw), _raw, surface="equity.query_capital_change_at")

class EstimatesNS(_Ns):
    """盈利预测与研报（fund.estimates）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：仅 A 股（券商研报卖方口径）
    - year_mark A=实际值 E=预测值；YEAR1..YEAR4 为预测年份序列
    - 研报行含标题/机构/作者/行业/报告链接；研报正文不在接口范围
    - 跨市场路由：本域仅 A 股（无目标价字段，A 股目标价源侧无）；港股一致预期与分券商预测走 cli.intl.query_profit_forecast / query_profit_forecast_detail（港股专用，含目标价/目标价币种）；美股无卖方一致预期/评级/目标价源
    - 业绩预告/快报/披露日程见 cli.forecast（disc.events 域，仅 A 股）；预告/快报 ≠ 管理层业绩指引，目录无结构化 guidance 面
    """

    def query_forecast(self, sym: str | None = None, limit: int | None = None, _raw: bool = False) -> Any:
        """机构盈利预测"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("estimates.query_forecast", **kw, _raw=_raw), _raw, surface="estimates.query_forecast")

    def query_forecast_detail(self, sym: str | None = None, limit: int | None = None, _raw: bool = False) -> Any:
        """盈利预测明细"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("estimates.query_forecast_detail", **kw, _raw=_raw), _raw, surface="estimates.query_forecast_detail")

    def query_rating(self, sym: str | None = None, limit: int | None = None, _raw: bool = False) -> Any:
        """评级统计"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("estimates.query_rating", **kw, _raw=_raw), _raw, surface="estimates.query_rating")

    def query_reports(self, sym: str | None = None, limit: int = 8, report_type: str = 'stock', _raw: bool = False) -> Any:
        """研报列表（个股/行业/策略/宏观）

:param sym: 个股腿=股票码；行业腿=数字行业码（数据源行业口径，如 481 汽车零部件）；策略/宏观腿忽略
:param limit: 条数（1~500）
:param report_type: stock 个股 / industry 行业 / strategy 策略 / macro 宏观（大小写归一；未知值回空）
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if report_type is not None:
            kw["report_type"] = report_type
        return _out(self._client.call("estimates.query_reports", **kw, _raw=_raw), _raw, surface="estimates.query_reports")

class FilingsNS(_Ns):
    """定期报告清单（disc.filings）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：仅 A 股（交易所定期报告披露）
    - type_key 取值：all | annual(年报) | semi(半年报) | quarter(季报)
    """

    def query(self, sym: str, type_key: str = 'all', limit: int | None = None, _raw: bool = False) -> Any:
        """定期报告列表

:param sym: 6 位裸码

:returns: ARR · 报告行（报告期/类型/标题/PDF 链接）
        """
        kw: dict[str, Any] = {"sym": sym}
        if type_key is not None:
            kw["type_key"] = type_key
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("filings.query", **kw, _raw=_raw), _raw, surface="filings.query")

    def latest(self, sym: str, type_key: str = 'all', _raw: bool = False) -> FilingsLatestRow | dict[str, Any]:
        """最新一条定期报告

:returns: 报告行 MAP 或 nil
        """
        kw: dict[str, Any] = {"sym": sym}
        if type_key is not None:
            kw["type_key"] = type_key
        return _out(self._client.call("filings.latest", **kw, _raw=_raw), _raw, surface="filings.latest")

    def type_zh(self, type_key: str | None = None, _raw: bool = False) -> Any:
        """type_key 转中文"""
        kw: dict[str, Any] = {}
        if type_key is not None:
            kw["type_key"] = type_key
        return _out(self._client.call("filings.type_zh", **kw, _raw=_raw), _raw, surface="filings.type_zh")

class FinancingNS(_Ns):
    """融资事件（fund.financing）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 与 cli.cbond（可转债行情/条款面）互补：本域是「发行事件清单」视角
    - 量纲换算在上游读面：preshares 的 dividend_rate 上游原生百分数（600036 实测 4.81 = 4.81%），读面 ÷100 出小数（2026-12-10 live 探针实锤后修正）；bonds 的 coupon_ir 源生已是小数（600585/601398/000002 对照），不动
    """

    def events(self, sym: str, limit: int | None = None, _raw: bool = False) -> FinancingEventsRow | dict[str, Any]:
        """股权融资事件清单

:param sym: 6 位裸码
:param limit: 根数，缺省 100，1~500

:returns: ARR · 股权融资事件行（date/kind/amount，三字段全必填）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("financing.events", **kw, _raw=_raw), _raw, surface="financing.events")

    def preshares(self, sym: str, limit: int | None = None, _raw: bool = False) -> FinancingPresharesRow | dict[str, Any]:
        """优先股发行清单

:param sym: 6 位裸码
:param limit: 根数，缺省 100，1~500

:returns: ARR · 优先股发行行（name/amount/num/issue_price/dividend_rate/purpose，六字段全必填）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("financing.preshares", **kw, _raw=_raw), _raw, surface="financing.preshares")

    def bonds(self, sym: str, limit: int | None = None, _raw: bool = False) -> FinancingBondsRow | dict[str, Any]:
        """债券发行清单

:param sym: 6 位裸码
:param limit: 根数，缺省 100，1~500

:returns: ARR · 债券发行行（name/kind/scale/coupon_ir/notice_date/value_date/expire_date/transfer_start/transfer_end/transfer_price/state）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("financing.bonds", **kw, _raw=_raw), _raw, surface="financing.bonds")

class ForecastNS(_Ns):
    """业绩披露事件（disc.events）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：仅 A 股（交易所业绩预告/快报披露）
    - 业绩预告/快报为交易所披露文件的结构化直采，**不等于管理层业绩指引**；目录无结构化 guidance 字段（管理层指引/兑现率无源）
    - PIT 披露日配方（仅 A 股）：取 forecast.disclosure_rows(sym) → report_date 对齐 statements quarter 期次键 YYYY-Qn ↔ 季末日（03-31/06-30/09-30/12-31）→ 只留 actual_publish_date ≤ 评估日；预约日 latest_appoint_date 是计划不可当披露日；不解决源侧 vintage（更正版本链无源）
    - 预告为区间（下限/上限）；快报为披露的近似单值——两者在报告期正式报表发布前使用
    - 未披露的数值字段为 null（不补 0）——0 是合法预测值，补 0 会把「未披露」 伪装成「预测为零」（如扣非上下限仅在原文披露时给值）
    - 脚本原生 np_amp_* / rev_amp_* / np_yoy / rev_yoy / roe 为百分数；SDK 已换算为 小数并守护范围；_units="native"/_raw=True 取脚本原值
    - 预告/快报幅度与同比的下界由 -1 放宽到 -100：净利由盈转亏时降幅可远超 负一百个百分点，实测有 -443.09%（换算后 -4.4309）的合法行，原下界会让 默认调用抛 DataError。量级错配仍由 units.percent 与单位矩阵审计守护
    """

    def yjyg_rows(self, sym: str, limit: int | None = None, _raw: bool = False) -> Any:
        """业绩预告历史

:param sym: 6 位裸码
:param limit: 条数

:returns: ARR · 预告行（报告期/类型/净利与扣非区间/同比/修正轨迹）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("forecast.yjyg_rows", **kw, _raw=_raw), _raw, surface="forecast.yjyg_rows")

    def yjyg_latest(self, sym: str, _raw: bool = False) -> ForecastYjyg_latestRow | dict[str, Any]:
        """最新业绩预告

:returns: 预告行 MAP 或 nil（字段同 yjyg_rows 行；无预告为 nil）
        """
        return _out(self._client.call("forecast.yjyg_latest", sym=sym, _raw=_raw), _raw, surface="forecast.yjyg_latest")

    def yjkb_rows(self, sym: str, limit: int | None = None, _raw: bool = False) -> Any:
        """业绩快报历史

:returns: ARR · 快报行
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("forecast.yjkb_rows", **kw, _raw=_raw), _raw, surface="forecast.yjkb_rows")

    def yjkb_latest(self, sym: str, _raw: bool = False) -> ForecastYjkb_latestRow | dict[str, Any]:
        """最新业绩快报

:returns: 快报行 MAP 或 nil（字段同 yjkb_rows 行；无快报为 nil）
        """
        return _out(self._client.call("forecast.yjkb_latest", sym=sym, _raw=_raw), _raw, surface="forecast.yjkb_latest")

    def disclosure_rows(self, sym: str, limit: int | None = None, _raw: bool = False) -> Any:
        """财报预约披露历史

:returns: ARR · 预约披露行（报告期/计划披露日）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("forecast.disclosure_rows", **kw, _raw=_raw), _raw, surface="forecast.disclosure_rows")

    def disclosure_next(self, sym: str, _raw: bool = False) -> ForecastDisclosure_nextRow | dict[str, Any]:
        """下次财报披露

:returns: 预约披露行 MAP 或 nil（键位同 forecast.disclosure_rows 行）
        """
        return _out(self._client.call("forecast.disclosure_next", sym=sym, _raw=_raw), _raw, surface="forecast.disclosure_next")

    def snapshot(self, sym: str, _raw: bool = False) -> ForecastSnapshotRow | dict[str, Any]:
        """业绩披露快照（预告+快报+日历合并视图）

:returns: MAP · 快照
        """
        return _out(self._client.call("forecast.snapshot", sym=sym, _raw=_raw), _raw, surface="forecast.snapshot")

class FredNS(_Ns):
    """美宏观（market.us_macro）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 序列按原生频率分片（每片一段连续观测）；精选范围 = 11 主题 × 88 条，**不是** 上游全量目录（约 85 万行），检索只在这 88 条内做——精选即产品口径， 也避免万级扫描成本。
    - **单位随序列而变**，本域不声明统一量纲：GDP 是十亿美元（Billions of Dollars）、 UNRATE 是百分数（Percent）、PAYEMS 是千人（Thousands of Persons）。跨序列 比较前必须先读 `fred.series_meta(id).units`，否则量级必错。
    - **空值不是 0**：上游缺失记为 "."，落库为 nil，本域读面直接跳过该点（不补 0、 不插值）。需要原始文本时用 web 侧 `fred.series`（本域标 internal 未暴露）。
    - **需授权序列永不抓取**：`status=pre_approval_required` 的序列在上游即被粘住 （版权限制），`series_meta` 如实返回该状态且 `has_data=false`，不会自动补数。
    - 引用要求：数据来自圣路易斯联储 FRED，对外引用需保留 `citation` 字段原文。
    - 点序列 `date` 升序（旧→新，全库合同）；窗口用 `begin/end` 下推，服务端按 `startTs/endTs` 过滤，不全量取回再筛。
    """

    def topics(self, _raw: bool = False) -> Any:
        """精选主题树

:returns: ARR · 主题行（topic/name/series）；11 主题合计 88 条序列
        """
        return _out(self._client.call("fred.topics", _raw=_raw), _raw, surface="fred.topics")

    def search(self, keyword: str, limit: int | None = None, _raw: bool = False) -> Any:
        """精选序列检索

:param keyword: 关键词（匹配序列 id / 中文名 / 一句话说明；空串返回全部精选）
:param limit: 返回条数，缺省 20，上限 88

:returns: ARR · 命中行（id/title_zh/blurb_zh/topic）
        """
        kw: dict[str, Any] = {"keyword": keyword}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("fred.search", **kw, _raw=_raw), _raw, surface="fred.search")

    def series_meta(self, id: str, _raw: bool = False) -> FredSeries_metaRow | dict[str, Any]:
        """序列元信息

:param id: 序列 id（如 GDP、UNRATE、DGS10；大写，自动归一）

:returns: MAP · 元信息（id/title/title_zh/blurb_zh/units/frequency_short/release_name/status/has_data/series_url/citation/hint）
        """
        return _out(self._client.call("fred.series_meta", id=id, _raw=_raw), _raw, surface="fred.series_meta")

    def points_asc(self, id: str, begin: str | None = None, end: str | None = None, limit: int | None = None, _raw: bool = False) -> Any:
        """序列点（date 升序）

:param id: 序列 id（如 GDP、UNRATE、DGS10）
:param begin: 开始日期 YYYY-MM-DD（可空=全历史）
:param end: 结束日期 YYYY-MM-DD（可空）
:param limit: 根数（截最新 N 个点）。两层上限：Client 默认 max_limit=500（要更多须 Client(max_limit=None)），服务端单次硬顶 10000；更长历史按 begin/end 分段各取一次

:returns: ARR · 点（id/date/value；date 升序，空值已跳过）
        """
        kw: dict[str, Any] = {"id": id}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("fred.points_asc", **kw, _raw=_raw), _raw, surface="fred.points_asc")

class FundNS(_Ns):
    """逐基金持仓（fund.holdings）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 口径：报告期表格即权威快照 REPLACE——同 (基金,报告期) 重挖整体覆盖，读面无须 自行去重；内容不变 version 零写；数值缺失 nil-not-zero（源 `--` 落 null 不补 0）
    - 单位三态=源原值：HOLD_SHARES=万股、HOLD_VALUE=万元、NAV_RATIO=%（源列名带 单位后缀，采集层保单位保原值——字段名不带缩放语义，消费侧按万股/万元解读）
    - 调度：@daily 日更切片 + backfill_cursor 全宇宙深挖（10 年窗，实测最早桶 2017-03-31）；披露窗（季后 15 工作日）内陆续挂网，各基金最新报告期可能不同
    - 禁混算：与主力持仓六类 disc.holdings 互补不可互推——本线=基金侧明细（哪家 基金持有什么票），T5=机构侧聚合榜单（多少家机构持有该票，六类含基金外的 QFII/社保/券商/保险/信托）；机构侧家数 ≠ 基金侧明细求和
    - 读面 raw 直读；控制档 stock_code=_control 存两套游标（日更切片水位 + 深挖状态机），按精确基金码点查天然隔离
    """

    def holdings(self, sym: str, report_date: str = '', limit: int = 500, _raw: bool = False) -> Any:
        """单基金持仓全史或单期明细行

:param sym: 6 位基金代码（也收带后缀写法 530010.OF / cn. 前缀）
:param report_date: 报告期 YYYY-MM-DD（给定=仅该期；缺省=全史）
:param limit: 返回最近 N 行（默认 500，上限 2000；升序合同尾截=最新报告期优先）

:returns: ARR · 持仓行（报告期升序、行内股票代码升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if report_date is not None:
            kw["report_date"] = report_date
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("fund.holdings", **kw, _raw=_raw), _raw, surface="fund.holdings")

    def holdings_latest(self, sym: str, _raw: bool = False) -> Any:
        """单基金最新报告期持仓截面

:param sym: 6 位基金代码（也收带后缀写法）

:returns: ARR · 持仓行（行内股票代码升序）
        """
        return _out(self._client.call("fund.holdings_latest", sym=sym, _raw=_raw), _raw, surface="fund.holdings_latest")

    def periods(self, sym: str, _raw: bool = False) -> Any:
        """单基金报告期目录

:param sym: 6 位基金代码（也收带后缀写法）

:returns: ARR · 期次条目（报告期升序）
        """
        return _out(self._client.call("fund.periods", sym=sym, _raw=_raw), _raw, surface="fund.periods")

class FuturesNS(_Ns):
    """期货（market.futures）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 主力连续码形如 "RB.SHF"（品种.交易所）；82 品种（74 商品 + 8 金融）见 cli.futures.snapshot 的品种寻址；外盘键形如 "global.CL"（仅日线有数据）
    - 门面统一走 `futures.query_bars`（store 直读：日频只含交易日、最新一根随上游 日更、同数据版本复跑近零成本）；FUT 前缀标量 eval 会继承 A 股锚点的报告期 上下文（锚到锚点股最新财报期末），只适合显式 cursor 点读
    - 映射行不可变（换月历史固定），fmt_maps 结果按行指纹缓存（36a5de20 范式）
    - 周/月线是上游周期 bar（上游周/月线原样直存，成交量为周期合计），SDK 不做 二次聚合；外盘周/月线上游未提供（返回空）
    - 成本：query_bars 按行计费（≈190+126 EC/行 冷、同日复跑版本键缓存 ≈135 EC）； mapping 全历史冷 ≈21 万 EC，建议传 begin/end 收窄窗口
    """

    def mapping(self, sym: str, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """主力换月映射

:param sym: 主力连续码（品种.交易所，如 RB.SHF）
:param begin: 开始日期 YYYY-MM-DD（可空=全历史）
:param end: 结束日期 YYYY-MM-DD（可空）

:returns: ARR · 映射行（date 升序；换月事件≈每年 4-6 次）
        """
        kw: dict[str, Any] = {"sym": sym}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("futures.mapping", **kw, _raw=_raw), _raw, surface="futures.mapping")

    def query_bars(self, sym: str, begin: str | None = None, end: str | None = None, limit: int | None = None, period: str = 'D', _raw: bool = False) -> Any:
        """主力连续历史 K 线（store 直读）

:param sym: 主力连续码（品种.交易所，如 RB.SHF；自动补 cn. 前缀；郑商所后缀 .ZCE；外盘用 global.CL）
:param begin: 开始日期 YYYY-MM-DD（可空=全历史；含）
:param end: 结束日期 YYYY-MM-DD（可空；**开区间**，要含当日请传次日）
:param limit: 根数，缺省取满（日 5500/周 1200/月 360）
:param period: 周期 D/W/M（也收 day/week/month）

:returns: ARR · bars（date 升序；raw 键集见 notes）
        """
        kw: dict[str, Any] = {"sym": sym}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        if period is not None:
            kw["period"] = period
        return _out(self._client.call("futures.query_bars", **kw, _raw=_raw), _raw, surface="futures.query_bars")

    def receipts(self, month: str | None = None, _raw: bool = False) -> Any:
        """交易所仓单快照（按业务月）

:param month: 业务月 YYYYMM 或 YYYY-MM（空=最新月）

:returns: ARR · 仓单行（按 title 升序）
        """
        kw: dict[str, Any] = {}
        if month is not None:
            kw["month"] = month
        return _out(self._client.call("futures.receipts", **kw, _raw=_raw), _raw, surface="futures.receipts")

    def holding(self, date: str | None = None, contract: str | None = None, limit: int | None = None, exchange: str | None = None, offset: int | None = None, _raw: bool = False) -> Any:
        """期货每日持仓排名（按合约/交易所查会员排名，offset 翻页）

:param date: 交易日 YYYYMMDD 或 YYYY-MM-DD（空=最新交易日）
:param contract: 合约代码（如 A2701）；空=不限
:param limit: 单页行数上限（默认 200，最大 500）；翻页用 offset 勿调大 limit
:param exchange: 交易所 CFFEX/DCE/CZCE/SHFE/INE/GFEX（兼容 CFX/ZCE/SHF/GFE 别名）；空=全部
:param offset: 跳过前 N 行（>=0）；结果达到 limit 时请翻页

:returns: ARR · 持仓行（给 contract 时按 vol 降序；exchange/全市场上游顺序、SDK 侧 (contract, vol) 排序）
        """
        kw: dict[str, Any] = {}
        if date is not None:
            kw["date"] = date
        if contract is not None:
            kw["contract"] = contract
        if limit is not None:
            kw["limit"] = limit
        if exchange is not None:
            kw["exchange"] = exchange
        if offset is not None:
            kw["offset"] = offset
        return _out(self._client.call("futures.holding", **kw, _raw=_raw), _raw, surface="futures.holding")

    def wsr(self, symbol: str | None = None, date: str | None = None, limit: int | None = None, exchange: str | None = None, offset: int | None = None, _raw: bool = False) -> Any:
        """期货仓单日报（仓库级，按品种/交易所查仓库行，offset 翻页）

:param symbol: 品种码（如 CU/ZN）；空=不限
:param date: 交易日 YYYYMMDD 或 YYYY-MM-DD（空=最新交易日）
:param limit: 单页行数上限（默认 200，最大 500）；翻页用 offset 勿调大 limit
:param exchange: 交易所 CFFEX/DCE/CZCE/SHFE/INE/GFEX（兼容 CFX/ZCE/SHF/GFE 别名）；空=全部
:param offset: 跳过前 N 行（>=0）；结果达到 limit 时请翻页

:returns: ARR · 仓单行（保持上游仓库名序，不做排序）
        """
        kw: dict[str, Any] = {}
        if symbol is not None:
            kw["symbol"] = symbol
        if date is not None:
            kw["date"] = date
        if limit is not None:
            kw["limit"] = limit
        if exchange is not None:
            kw["exchange"] = exchange
        if offset is not None:
            kw["offset"] = offset
        return _out(self._client.call("futures.wsr", **kw, _raw=_raw), _raw, surface="futures.wsr")

    def settle(self, date: str | None = None, contract: str | None = None, _raw: bool = False) -> Any:
        """期货每日结算参数

:param date: 交易日 YYYYMMDD 或 YYYY-MM-DD（空=最新交易日）
:param contract: 合约代码（如 CU2612.SHF）或品种前缀（如 CU）；空=全市场

:returns: ARR · 结算行（contract 升序）
        """
        kw: dict[str, Any] = {}
        if date is not None:
            kw["date"] = date
        if contract is not None:
            kw["contract"] = contract
        return _out(self._client.call("futures.settle", **kw, _raw=_raw), _raw, surface="futures.settle")

    def inventory(self, symbol: str, limit: int = 500, begin: str = '', end: str = '', _raw: bool = False) -> Any:
        """期货品种库存日序列

:param symbol: 品种码（如 RB / rb）、连续码（RB.SHF / cn.RB.SHF，兼容 .SHFE/.CZCE/.GFEX 后缀）或中文名（螺纹钢）
:param limit: 返回最近 N 行（默认 500，上限 2000）
:param begin: 开始日期 YYYY-MM-DD（按交易日，含）
:param end: 结束日期 YYYY-MM-DD（按交易日，含）

:returns: ARR · 库存行（date 升序）
        """
        kw: dict[str, Any] = {"symbol": symbol}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("futures.inventory", **kw, _raw=_raw), _raw, surface="futures.inventory")

    def inventory_latest(self, exchange: str = '', _raw: bool = False) -> Any:
        """期货品种最新库存截面

:param exchange: 交易所过滤（SHFE/INE/DCE/CZCE/GFEX，空=全市场；兼容 SHF/ZCE/GFE 别名）

:returns: ARR · 库存行（每品种一行；按交易所分组、代码升序）
        """
        kw: dict[str, Any] = {}
        if exchange is not None:
            kw["exchange"] = exchange
        return _out(self._client.call("futures.inventory_latest", **kw, _raw=_raw), _raw, surface="futures.inventory_latest")

    def inventory_varieties(self, exchange: str = '', _raw: bool = False) -> Any:
        """期货库存品种目录

:param exchange: 交易所过滤（SHFE/INE/DCE/CZCE/GFEX，空=全市场）

:returns: ARR · 品种目录行（按交易所分组、代码升序）
        """
        kw: dict[str, Any] = {}
        if exchange is not None:
            kw["exchange"] = exchange
        return _out(self._client.call("futures.inventory_varieties", **kw, _raw=_raw), _raw, surface="futures.inventory_varieties")

    def contracts(self, contract_code: str | None = None, exchange: str | None = None, active_on: str | None = None, include_delisted: bool = True, limit: int = 500, offset: int = 0, _raw: bool = False) -> Any:
        """期货合约主档

:param contract_code: 精确合约代码（如 CU2601.SHF），空=不限；无命中返回空表
:param exchange: 交易所 CFFEX/DCE/CZCE/SHFE/INE/GFEX；大小写归一，兼容 CFX/ZCE/SHF/GFE 别名，空=全部；非法值受控报错
:param active_on: 有效日期 YYYY-MM-DD；按 list_date <= active_on <= delist_date 过滤，给出时不看 include_delisted
:param include_delisted: 仅 active_on 为空时生效；true=含已退市，false=排除截至今天的已退市合约
:param limit: 本次返回行数，默认 500（受 Client.max_limit 约束，调大后可传至 10000 一次取全量 7,822 条）
:param offset: 跳过前 N 行（>=0）；结果行数达到 limit 时可能被截断，请调整 offset 翻页

:returns: ARR · 合约主档行（16 字段；按 contract_code 升序；空结果保留 16 字段 schema）
        """
        kw: dict[str, Any] = {}
        if contract_code is not None:
            kw["contract_code"] = contract_code
        if exchange is not None:
            kw["exchange"] = exchange
        if active_on is not None:
            kw["active_on"] = active_on
        if include_delisted is not None:
            kw["include_delisted"] = include_delisted
        if limit is not None:
            kw["limit"] = limit
        if offset is not None:
            kw["offset"] = offset
        return _out(self._client.call("futures.contracts", **kw, _raw=_raw), _raw, surface="futures.contracts")

    def daily(self, contract_code: str | None = None, trade_date: str | None = None, exchange: str | None = None, begin: str | None = None, end: str | None = None, limit: int = 500, offset: int = 0, _raw: bool = False) -> Any:
        """期货全合约日线

:param contract_code: 精确合约代码（如 CU1811.SHF，可带 cn. 前缀），空=不限
:param trade_date: 单交易日 YYYY-MM-DD 或 YYYYMMDD；与 begin/end 互斥；空=不按日筛
:param exchange: 交易所 CFFEX/DCE/CZCE/SHFE/INE/GFEX（兼容 CFX/ZCE/SHF/GFE 别名）；空=全部
:param begin: 区间起点（含，YYYY-MM-DD/YYYYMMDD）；须与 end 成对；不给 contract_code 时区间 ≤31 自然日
:param end: 区间终点（含）
:param limit: 本次返回行数（默认 500；调大 Client(max_limit) 后可传至 10000）
:param offset: 跳过前 N 行（>=0）；结果行数达到 limit 时可能被截断，请调整 offset 翻页

:returns: ARR · 全合约日线行（15 字段；按 trade_date 升序、同日按 contract_code；空结果保留 15 字段 schema）
        """
        kw: dict[str, Any] = {}
        if contract_code is not None:
            kw["contract_code"] = contract_code
        if trade_date is not None:
            kw["trade_date"] = trade_date
        if exchange is not None:
            kw["exchange"] = exchange
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        if offset is not None:
            kw["offset"] = offset
        return _out(self._client.call("futures.daily", **kw, _raw=_raw), _raw, surface="futures.daily")

class FxNS(_Ns):
    """外汇汇率（market.fx）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 口径：middle/buy 均为「每 1 单位外币折人民币」（已由上游 /100 归一；原始央行 中间价是每 100 外币口径，美元≈673.5、日元≈4.2，直接使用会差 100 倍）
    - 中间价（央行授权外汇交易中心发布）与中行牌价（汇买价/钞买价）是两个口径： middle=中间价，buy=中行汇买价，cash_buy=中行钞买价，勿混用
    - 在库币种由 fx.list 枚举（2026-11-23 实测 16 个：美元/欧元/日元/港币/英镑/澳元/ 加元/新加坡元/瑞士法郎/林吉特/泰铢/韩元/新西兰元/瑞典克朗/挪威克朗/丹麦克朗； 新台币与人民币不在库）；探测不到的币种不出现、不造 0
    - 中间价按交易日发布且缺失时前向填充（上游 common_fill_forward）；牌价仅在发布日写入 ——因此 buy 可能有缺口而 middle 连续
    - **指标层月频提示**：$CR_HKD_LAST / $CR_USD_LAST 等指标码取月频参考值（实测最新 2026-11-30）； 估值日即期或日频序列请用本域 fx.rate / fx.history / fx.query_bars（日频）
    """

    def rate(self, ccy: str, _raw: bool = False) -> FxRateRow | dict[str, Any]:
        """最新汇率

:param ccy: 币种 ISO 代码（USD/EUR/JPY/HKD；RMB/CNH 归一为 CNY）

:returns: MAP · 汇率快照（ccy/date/middle/buy/cash_buy/currency；无数据返回 nil）
        """
        return _out(self._client.call("fx.rate", ccy=ccy, _raw=_raw), _raw, surface="fx.rate")

    def history(self, ccy: str, n: int = 30, _raw: bool = False) -> Any:
        """汇率日线序列

:param ccy: 币种 ISO 代码（同 rate）
:param n: 根数（1..2000；n<=0 归一到 30——不是「取全部」，全历史请用 query_bars 的 begin/end）

:returns: ARR · 汇率日线（date 升序；date/ccy/middle/buy）
        """
        kw: dict[str, Any] = {"ccy": ccy}
        if n is not None:
            kw["n"] = n
        return _out(self._client.call("fx.history", **kw, _raw=_raw), _raw, surface="fx.history")

    def list(self, _raw: bool = False) -> Any:
        """在库币种清单

:returns: ARR · 在库币种（ccy/date/middle；按候选清单探测，无数据的币种不出现）
        """
        return _out(self._client.call("fx.list", _raw=_raw), _raw, surface="fx.list")

    def query_bars(self, ccy: str, begin: str | None = None, end: str | None = None, limit: int = 500, _raw: bool = False) -> Any:
        """汇率区间日线

:param ccy: 币种 ISO 代码
:param begin: 开始日期 YYYY-MM-DD（可空）
:param end: 结束日期 YYYY-MM-DD（可空）
:param limit: 根数上限（1..500，Client 单次上限）

:returns: ARR · 汇率日线（date 升序；date/ccy/middle/buy）
        """
        kw: dict[str, Any] = {"ccy": ccy}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("fx.query_bars", **kw, _raw=_raw), _raw, surface="fx.query_bars")

class GoldNS(_Ns):
    """金交所现货（market.gold）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - **计价口径**：价=元/克（黄金与白银同为元/克）、量=千克、额=元。实测 `volume × 1000 × close ≈ amount`（Au99.99 2026-11-24：10590.78 千克 × 777.72 元/克 = 8.24e9 ≈ amount 8.28e9），与国内期货（元/吨、手、万元） 完全不同，故独立成域而不并入 futures
    - percent 为 SDK 派生：上游 `pre_settle`/`pre_close` 恒为 0、`percent` 为 nil， 仅有 `change1`（相对前收的绝对涨跌额）——`percent = change1 / (close - change1)` （实测 777.72 - (-3.68) = 781.40 = 前一交易日收盘）。无法派生时为 nil，不发明 0
    - settle / 持仓量 / 持仓变化 对现货无意义，上游恒 0，本域不出这些字段
    - **键大小写敏感**：V2 键不做大小写归一，实存 `cn.Au99.99.SGE` / `cn.Au(T+D).SGE`。`cli.futures.bars("Au99.99.SGE")` 取不到（futures 归一器 会 UPPER 品种段），必须用本域 `cli.gold.bars("Au99.99")`
    - 品种清单由 `gold.symbols` 实探得出（候选清单见 script `sys/gold/init.xs`）， 不在库的品种不出现、不造 0；标注 .FWD 的远期/租赁报价合约不入库（无 OHLC）
    - 日期口径：trade_date 的 bar 含「当日 9:00-15:30 日盘 + 前一夜盘 20:00-02:30」 双向计量（交易所口径），与股票日线不可直接对比
    """

    def symbols(self, _raw: bool = False) -> Any:
        """在库现货品种清单

:returns: ARR · 品种清单（按候选顺序；探不到的不出现）
        """
        return _out(self._client.call("gold.symbols", _raw=_raw), _raw, surface="gold.symbols")

    def bars(self, code: str, limit: int = 60, _raw: bool = False) -> Any:
        """金交所现货日线窗口

:param code: 品种码（Au99.99 / Au(T+D) / Ag(T+D) / Pt99.95；带 .SGE 后缀也接受）
:param limit: 根数（1..2000；<=0 归一到 60——不是「取全部」，全历史请用 query_bars 的 begin/end）

:returns: ARR · 现货日线（date 升序）
        """
        kw: dict[str, Any] = {"code": code}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("gold.bars", **kw, _raw=_raw), _raw, surface="gold.bars")

    def query_bars(self, code: str, begin: str | None = None, end: str | None = None, limit: int = 500, _raw: bool = False) -> Any:
        """金交所现货区间日线

:param code: 品种码（同 bars）
:param begin: 开始日期 YYYY-MM-DD（可空）
:param end: 结束日期 YYYY-MM-DD（可空）
:param limit: 根数上限（1..2000）

:returns: ARR · 现货日线（date 升序）
        """
        kw: dict[str, Any] = {"code": code}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("gold.query_bars", **kw, _raw=_raw), _raw, surface="gold.query_bars")

class HoldertradeNS(_Ns):
    """股东增减持（market.holdertrade）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 上游不返回交易发生日（trade_date）列（2026-11-28 实测）——行只有公告日 ann_date； 增持/减持方向见 direction 字段（in_de=IN/DE 归一）
    - holder_type 中文对照（G=高管、C=大股东（≥5%，含机构）、P=机构投资者）以源披露为准， 未知代码原样透出
    - avg_price/after_share/after_ratio 部分行上游为 NaN/nil（源数据边界）→ 读面**不落该键** （不补 0，避免假 0 污染口径；NaN 落 JSON 会打穿网关成 HTTP 200 空包，2026-11-28 实证）
    - change_ratio/after_ratio 上游偶发 >100%（源缺陷；2026-11-28 全史实测 after_ratio 1,383/482,345 行、change_ratio 143 行）→ 读面按缺失处理（不落该键），量级守护 [0,1] 保持不放宽
    - 单日榜按变动股数降序取前 N；单票历史按公告日收集、SDK 门面统一升序（date 升序）
    - 行内只有证券代码（无简称）；要名称请用 cli.stocks.list 或 cli.info.profile 关联
    - 历史自 2010 年起（采集 initial_date=20100101），全史已回补（4,954 公告日 / 479,961 行，上游重复行已去重）； 成本档位见 estimate_cost（by_date/by_symbol 均 live 实测校准）
    """

    def by_date(self, ann_date: str, limit: int = 100, _raw: bool = False) -> Any:
        """指定公告日股东增减持

:param ann_date: 公告日 YYYY-MM-DD 或 YYYYMMDD
:param limit: 返回前 N 条（变动股数降序）

:returns: ARR · 股东增减持行（变动股数降序）
        """
        kw: dict[str, Any] = {"ann_date": ann_date}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("holdertrade.by_date", **kw, _raw=_raw), _raw, surface="holdertrade.by_date")

    def by_symbol(self, sym: str, limit: int = 100, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """单票股东增减持历史

:param sym: 6 位裸码或带 .SH/.SZ/.BJ 后缀
:param limit: 最近 N 条事件（上限 200，SDK 侧同帽预检、服务端受控报错）

:returns: ARR · 单票增减持事件行（date 升序；字段同 holdertrade.by_date）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("holdertrade.by_symbol", **kw, _raw=_raw), _raw, surface="holdertrade.by_symbol")

class HoldingsNS(_Ns):
    """主力持仓六类（disc.holdings）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 口径：季频披露窗（季后 15 工作日内陆续挂网）；日更探针仅新披露季全量拉取， 平季短路；覆盖 2020-03-31 起 27 季全量（known_periods 控制档）
    - 六类映射：01/1=基金、02/2=QFII、03/3=社保、04/4=券商、05/5=保险、06/6=信托 （WP0 2026-12-16 实证）；org_type 收 1-6 或类型名
    - 覆盖不均如实返回：六类并非每票全有（600519 仅基金/券商/保险三类；北交所小票 稀疏），不造行不补 0；新进行 holdcha_ratio=null 不补 0（112/112 实证）
    - 禁混算：与 F10 主要机构持股 cn_zyjg_ggmx（月更批次/最新期落后/一档一行/type=0 合计混分项）口径不同；与 T2 逐基金持仓 cn_fund_holdings 互补（本线只有 「多少家机构持有」，没有「哪家机构持有多少」）
    - 读面 raw 直读；控制档 stock_code=_control 只放回补状态，按票精确点查天然隔离
    """

    def main(self, sym: str, org_type: Any = 0, limit: int = 200, begin: str = '', end: str = '', _raw: bool = False) -> Any:
        """单票主力持仓六类全史季序列

:param sym: 6 位 A 股代码（也收带市场/交易所后缀写法）
:param org_type: 机构类型：1-6（基金/QFII/社保/券商/保险/信托）或类型名；0/""=全部六类
:param limit: 返回最近 N 行（默认 200=单票全史，上限 2000）
:param begin: 开始报告期 YYYY-MM-DD（按季末，含）
:param end: 结束报告期 YYYY-MM-DD（按季末，含）

:returns: ARR · 持仓行（date 升序、行内类型码升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if org_type is not None:
            kw["org_type"] = org_type
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("holdings.main", **kw, _raw=_raw), _raw, surface="holdings.main")

    def main_latest(self, sym: str, _raw: bool = False) -> Any:
        """单票最新报告期主力持仓六类截面

:param sym: 6 位 A 股代码（也收带市场/交易所后缀写法）

:returns: ARR · 持仓行（行内类型码升序）
        """
        return _out(self._client.call("holdings.main_latest", sym=sym, _raw=_raw), _raw, surface="holdings.main_latest")

    def org_types(self, _raw: bool = False) -> Any:
        """主力持仓六类机构类型目录

:returns: ARR · 目录条目（6 行）
        """
        return _out(self._client.call("holdings.org_types", _raw=_raw), _raw, surface="holdings.org_types")

class IncomeNS(_Ns):
    """收息（disc.income）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：仅 A 股。收息榜依赖 cron 物化 memo（每交易日 16:50 EOD / 19:40 晚间补跑）， 未就绪时 income.rating_rows 显式返回 COLD_CACHE——如实告知稍后重试，绝不现场重算全市场评分
    - 硬修正 flags 必须透传不静默：payout_danger（支付率>100% 档位封顶观察）/ decaying_high_yield（衰退式高息降一档）/ verify_data（TTM>12% 复核）/ floor_blind（静态下限双缺数据盲区）
    - diagnose 的 bond_yield_10y 依赖 $BOND_YIELD_GOV_10Y 指标码（服务端可用， 指标目录暂未收录——同 $BUYBACK_AMT* 先例，缺失时该字段为 nil）
    - 收益拆解股息贡献为差值口径（hfq 后复权 − nr 不复权），含分红再投效应， 非精确现金分红率；AT 锚点指标序列首查有冷物化惩罚（单票可达 20 万 EC 量级）， 复查热态 ≈1 万 EC/票
    """

    def rating_rows(self, top_n: int | None = None, grade: str | None = None, industry: str | None = None, min_yield: float | None = None, gates: bool | None = None, _raw: bool = False) -> IncomeRating_rowsRow | dict[str, Any]:
        """全市场收息排行（四维评分+档位+股息分排序）

:param top_n: 返回条数，默认 20，上限 100
:param grade: 收息档位过滤（空=全部）
:param industry: 行业：industry.SXX / SXX / 申万一级中文名
:param min_yield: TTM 股息率下限（小数 0.04=4%）
:param gates: 资格门开关，默认 true

:returns: MAP · 收息榜信封（data.rows 为 CompatDataFrame；COLD_CACHE 时 ok=false + meta.cache=miss）
        """
        kw: dict[str, Any] = {}
        if top_n is not None:
            kw["top_n"] = top_n
        if grade is not None:
            kw["grade"] = grade
        if industry is not None:
            kw["industry"] = industry
        if min_yield is not None:
            kw["min_yield"] = min_yield
        if gates is not None:
            kw["gates"] = gates
        return _out(self._client.call("income.rating_rows", **kw, _raw=_raw), _raw, surface="income.rating_rows")

    def diagnose(self, symbols: list, include_history: bool | None = None, _raw: bool = False) -> IncomeDiagnoseRow | dict[str, Any]:
        """收息诊断（原生批量：评分逐项解释+静态下限复原+榜内位置）

:param symbols: A 股代码数组（原生批量，一次 eval 按票计价；也接受单码带后缀写法）
:param include_history: 默认 false 只回评分/档位/flags/榜内 rank；true 才逐票带分红史+方案（批量不要开）

:returns: MAP · 批量诊断信封（data.items 为 CompatDataFrame；逐票嵌套对象保持原生）
        """
        kw: dict[str, Any] = {"symbols": symbols}
        if include_history is not None:
            kw["include_history"] = include_history
        return _out(self._client.call("income.diagnose", **kw, _raw=_raw), _raw, surface="income.diagnose")

    def calendar_events(self, cal_from: str | None = None, cal_to: str | None = None, cal_codes: list | None = None, _raw: bool = False) -> IncomeCalendar_eventsRow | dict[str, Any]:
        """分红日历（窗口查全市场分红事件）

:param cal_from: YYYY-MM-DD，缺省当月 1 日
:param cal_to: YYYY-MM-DD，缺省当月末
:param cal_codes: 可选代码过滤

:returns: MAP · 分红日历信封（data.events 为 CompatDataFrame；data.stocks 保持 dict）
        """
        kw: dict[str, Any] = {}
        if cal_from is not None:
            kw["cal_from"] = cal_from
        if cal_to is not None:
            kw["cal_to"] = cal_to
        if cal_codes is not None:
            kw["cal_codes"] = cal_codes
        return _out(self._client.call("income.calendar_events", **kw, _raw=_raw), _raw, surface="income.calendar_events")

    def decomp(self, symbols: list, years: int | None = None, _raw: bool = False) -> IncomeDecompRow | dict[str, Any]:
        """收益拆解（≤10 票批量：总收益=价格+股息贡献）

:param symbols: A 股代码数组，≤10（超出截断并标 truncated）
:param years: 持有年限 3/5/10，默认 10

:returns: MAP · 批量拆解信封（data.items 为 CompatDataFrame；monthly/yearly 保持 list）
        """
        kw: dict[str, Any] = {"symbols": symbols}
        if years is not None:
            kw["years"] = years
        return _out(self._client.call("income.decomp", **kw, _raw=_raw), _raw, surface="income.decomp")

    def decomp_one(self, sym: str, years: int | None = None, _raw: bool = False) -> IncomeDecomp_oneRow | dict[str, Any]:
        """收益拆解（单票）

:param years: 3/5/10，默认 10

:returns: MAP · 单票拆解包（成功 19 键 / 失败 ok+schema+code+years+reason）
        """
        kw: dict[str, Any] = {"sym": sym}
        if years is not None:
            kw["years"] = years
        return _out(self._client.call("income.decomp_one", **kw, _raw=_raw), _raw, surface="income.decomp_one")

    def dividend_score(self, v: dict, _raw: bool = False) -> Any:
        """股息分 = 0.6×TTM 股息率 + 0.4×近 3 年最低（缺项重归一，双缺 nil）

:param v: 指标字段行（$FIELD 键或 memo 紧凑行）

:returns: float · 小数排序分（非股息率，勿当收益率表述）
        """
        return _out(self._client.call("income.dividend_score", v=v, _raw=_raw), _raw, surface="income.dividend_score")

    def gate(self, v: dict, _raw: bool = False) -> IncomeGateRow | dict[str, Any]:
        """资格门五条（连续分红/流动性≥5000万/可交易/支付率(0,1]/近5年扣非ROE>0）

:returns: MAP · 各门布尔 + pass（缺失不拦：缺数据 ≠ 危险）
        """
        return _out(self._client.call("income.gate", v=v, _raw=_raw), _raw, surface="income.gate")

    def grade_of(self, total: int, _raw: bool = False) -> Any:
        """总分→档位

:returns: string · strong(≥75)/good(≥60)/watch(≥45)/avoid
        """
        return _out(self._client.call("income.grade_of", total=total, _raw=_raw), _raw, surface="income.grade_of")

    def score(self, v: dict, bond: float | None = None, _raw: bool = False) -> IncomeScoreRow | dict[str, Any]:
        """四维收息评分（紧凑：tot/gr/dims/fl 硬修正标记）

:param v: 指标字段行
:param bond: 十年国债收益率（小数，利差腿参照）

:returns: MAP · tot 0~100 / gr 档位 / dims[收益,持续,稳定,成长] / fl 硬修正
        """
        kw: dict[str, Any] = {"v": v}
        if bond is not None:
            kw["bond"] = bond
        return _out(self._client.call("income.score", **kw, _raw=_raw), _raw, surface="income.score")

    def score_explain(self, v: dict, bond: float | None = None, _raw: bool = False) -> Any:
        """四维收息评分（含 parts 逐项加减分解释，诊断用）

:param v: 指标字段行
:param bond: 十年国债收益率（小数，利差腿参照）

:returns: MAP · tot/gr/dims 同 income.score，另带 parts[4]（dim/score/max/items[{label,delta}]）
        """
        kw: dict[str, Any] = {"v": v}
        if bond is not None:
            kw["bond"] = bond
        return _out(self._client.call("income.score_explain", **kw, _raw=_raw), _raw, surface="income.score_explain")

    def rating_all(self, grade: str | None = None, industry: str | None = None, min_yield: float | None = None, gates: bool | None = None, _raw: bool = False) -> IncomeRating_allRow | dict[str, Any]:
        """全市场收息排行·全量（无 top_n 上限）

:param grade: 档位过滤 strong/good/watch/avoid
:param industry: 行业：industry.SXX / SXX / 申万一级中文名
:param min_yield: TTM 股息率下限（小数 0.04=4%）
:param gates: 资格门开关，默认 true

:returns: MAP · 收息榜（rows 行 + facets 全集 + 元数据；COLD_CACHE 时 ok=false 并带 error/message/hint）
        """
        kw: dict[str, Any] = {}
        if grade is not None:
            kw["grade"] = grade
        if industry is not None:
            kw["industry"] = industry
        if min_yield is not None:
            kw["min_yield"] = min_yield
        if gates is not None:
            kw["gates"] = gates
        return _out(self._client.call("income.rating_all", **kw, _raw=_raw), _raw, surface="income.rating_all")

    def diag_fields(self, _raw: bool = False) -> Any:
        """收息取数字段包（27 字段）

:returns: ARR · 字段名数组（$FIELD 形态，供 INDEX_ROW_VALUES_MANY_SPEC）
        """
        return _out(self._client.call("income.diag_fields", _raw=_raw), _raw, surface="income.diag_fields")

    def floor_explain(self, v: dict, _raw: bool = False) -> Any:
        """静态收益下限双腿复原（扣非盈利腿×PE 分位门 + 可持续股息腿×质量门）

:param v: 兼容原始 $FIELD 行与 memo 紧凑行（dp/pd/q5/b5/r5/fy）

:returns: MAP · ey_raw/pe_gate/ey_leg/dy_leg/composite/actual/residual/gate_uncertain
        """
        return _out(self._client.call("income.floor_explain", v=v, _raw=_raw), _raw, surface="income.floor_explain")

class IndicesNS(_Ns):
    """指数（market.index）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：成分股/权重/行业键为 cn 口径；trend 估值趋势另覆盖港美主题键（见覆盖 note）
    - v1.1.0 函数前缀 index.* → indices.*：上游内建 index 常量 MAP 占名（selector policy violation），cli.index 门面不变
    - 成员行 roe_ttm/pe_ttm 等为指标层原值（比率小数、倍数口径），SDK 不再换算
    - valuation.series 为季采样点（d/pe/pb），前端/调用方可自行算分位；trend.base/med 为周频/月频点，均为降序（新→旧）
    - trend 自带历史分位：rank0/(n-1) 并列取中点，pct.pe/pb/pe_med 各含 p/p3/p5/p10；win_trunc=true 表示缓存序列盖不住所选窗口，相关分位为 null（不拿短窗口冒充长窗口）
    - trend 的 pct.<col>.p 恒为 5 年分位（平台 pct_bundle 固定，与入参 window 无关）；SDK 按请求取 p3/p5/p10。data.window/requested_window 恒为请求值，effective_window 是实际生效窗口（截断为 null），service_window 只保存上游回显诊断；旧 pe_pct_window 与 effective_window 同义但已弃用
    - trend 覆盖宽基 11 + 申万一级 31（industry.SXX）+ 红利 14 键 + 港美主题 13 键（恒生系/港股通系 hsi/hscei/hscgsi/hkmsmall/hkdividend/csihktech/hstech + 美股 sp500/ndx + 沪港深 csihksdivlv/csihkscons50 + CN 红利主题 spdivopp/hzdiv50——2026-12-18 v2 预热缓存实测 13/13 命中，约 810 周频点/键）；universe_keys 的 hk 组=恒生系/港股通系 7 键。L2/L3 行业未预热（ok=false），中信行业无该数据。指数/行业 PE 历史只能走 trend（$PCT_PE_TTM_* 按个股 $SYMBOL 绑定，不随 key 切换）
    - 港美 13 键成分口径分级（上游 _names.xs 口径边界）：hstech=恒生官方名单（30 只）；hsi/hscei/hscgsi/hkmsmall/sp500/ndx/spdivopp/hzdiv50=基金定期报告全持仓近似（半年频、无权重，趋势分位可用但非官方逐日口径）；沪港深 csihksdivlv/csihkscons50 跨市场成分未做汇率折算，整体法 PE 与指数公司有系统性偏差（趋势分位仍可用）；sp500/ndx 成分 USD 自洽，PB 与主流行情口径差约 +20~50%（SE 分母口径差异，与全库 PB 同源同偏差）
    - **`quality` 块当前恒为 `unknown`**：上游 `indices.trend` 原始响应不含 `quality` 键（2026-12-18 live 复测 hsi 原始 17 键无一携带），SDK 按契约把缺失事实降级为 `unknown`，不按指数键维护第二份名单。上一行的成分口径分级**只在文档里**，不要把 `quality.components` 当「已分级」读取；待上游把成分来源/权重/换汇归一作为结构化 meta 透出后才生效
    - trend 口径：整体法 PE=Σ成分股市值/Σ成分股归母净利润TTM（$ID_PE_TTM_TOTAL），PB=ΣMV/ΣSE_NOGW；分母≤0 时 PE 为 nil（行业整体亏损则无 PE，SDK 标 pe_missing）。周频约 730 点（cursor.ds(3650)≈14.5 年，为覆盖 10y 分位窗口），月频约 174 点出正 PE 中位数。单键全量重算实测约 3.2M fuel/39s，故 cron 预热（交易日 16:20-16:29 增量首批、16:25-18:55 每半小时补跑班、19:00 最终兜底、周六全量）而非请求时现算；当日点在官方日 K 落库（SLA 16:10）后由 asof 门控推进
    - 股息率：v2 缓存起 trend 的 base 第 4 列为 dy 序列，并提供 dy_pct 分位与 dv_has_history 标志（dy 有效点 ≥30 才置 true）。v2 未预热的键服务端回退 v1 旧缓存，此时仅 PE/PB 可用、dy 列为空——判据看 dv_has_history 而非假定。行业层（sw.dividend）仍只有成员当前截面，无行业股息率分位
    - indices.weights 传入未注册的指数键时上游返回 HTTP 500（不是空结果）；SDK 以 ServerError 透出，不自动重试、不降级为空数组。先用 indices.keys / indices.universe_keys 校验键
    """

    def keys(self, _raw: bool = False) -> Any:
        """指数键列表"""
        return _out(self._client.call("indices.keys", _raw=_raw), _raw, surface="indices.keys")

    def members(self, key: str | None = None, sort_by: str | None = None, top_n: int | None = None, _raw: bool = False) -> Any:
        """指数成分

:returns: ARR · 成分行（可按 mv/pe/pb/roe/ps 排序取前 N）
        """
        kw: dict[str, Any] = {}
        if key is not None:
            kw["key"] = key
        if sort_by is not None:
            kw["sort_by"] = sort_by
        if top_n is not None:
            kw["top_n"] = top_n
        return _out(self._client.call("indices.members", **kw, _raw=_raw), _raw, surface="indices.members")

    def weights(self, key: str | None = None, top_n: int | None = None, _raw: bool = False) -> Any:
        """指数权重股

:returns: ARR · 权重行（披露权重降序）
        """
        kw: dict[str, Any] = {}
        if key is not None:
            kw["key"] = key
        if top_n is not None:
            kw["top_n"] = top_n
        return _out(self._client.call("indices.weights", **kw, _raw=_raw), _raw, surface="indices.weights")

    def trend(self, key: str, window: str = '3y', _raw: bool = False) -> IndicesTrendRow | dict[str, Any]:
        """指数估值趋势(周频整体法)

:param key: 指数键（index.hs300 等，用 indices.universe_keys 枚举）
:param window: 分位回溯窗口（缺省 3y；pct.<col>.p 恒为 5 年分位，SDK 按 window 回显对应分位）

:returns: MAP · 周频趋势信封（data.points 为 DataFrame 升序旧→新；约 14 年周采样 + 3/5/10 年分位）
        """
        kw: dict[str, Any] = {"key": key}
        if window is not None:
            kw["window"] = window
        return _out(self._client.call("indices.trend", **kw, _raw=_raw), _raw, surface="indices.trend")

    def members_daily(self, key: str, begin: str, end: str | None = None, _raw: bool = False) -> IndicesMembers_dailyRow | dict[str, Any]:
        """指数成分日快照（前向 PIT：begin 时点的成分名单）

:param key: 指数键（如 index.hs300）
:param begin: 起始日 YYYY-MM-DD
:param end: 截止日，缺省最新

:returns: MAP · 成分快照信封（as_of=表内最新快照日，与过滤区间无关）
        """
        kw: dict[str, Any] = {"key": key, "begin": begin}
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("indices.members_daily", **kw, _raw=_raw), _raw, surface="indices.members_daily")

    def valuation(self, key: str, points: int | None = None, _raw: bool = False) -> IndicesValuationRow | dict[str, Any]:
        """指数估值时序（key 为指数键，如 index.hs300；可用键由 indices.universe_keys 枚举）

:param key: 指数键（index.hs300 等，用 indices.universe_keys 枚举）
:param points: 季采样点数；series 可自行算分位

:returns: MAP · 统一信封（ok/as_of/data/meta；data={current,series}，series 为 DataFrame）
        """
        kw: dict[str, Any] = {"key": key}
        if points is not None:
            kw["points"] = points
        return _out(self._client.call("indices.valuation", **kw, _raw=_raw), _raw, surface="indices.valuation")

    def universe_keys(self, group: str | None = None, _raw: bool = False) -> Any:
        """指数域可用键"""
        kw: dict[str, Any] = {}
        if group is not None:
            kw["group"] = group
        return _out(self._client.call("indices.universe_keys", **kw, _raw=_raw), _raw, surface="indices.universe_keys")

class IntlNS(_Ns):
    """港美股披露（market.intl）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 客户端 market 参数须与标的注册市场一致：cn 客户端调港美股代码会 400 market mismatch（v1.1.0 起如实标注）
    - A股标的调用多返回空（对应数据集为港美股口径）
    - 港股盈利预测 = 市场一致预期汇总（按财政年度；8 列汇总行不含 org_name/rating_name/ target_price——这些字段只在分券商明细 query_profit_forecast_detail 存在）。数值为披露 原文口径不做换算，币种随披露主体（currency 字段=CNY/HKD/USD 等）：纯利=百万 披露币、每股盈利/每股派息=分或仙（如 00700 纯利 226795 = 2.27 千亿人民币、 00005 每股 167.1 美仙 = 1.671 美元），目标价为港元（2026-12-02 三币种实测）
    - issue_info 为美股发行快照（发行价/数量/日期），字段以披露源为准
    - 卖方一致预期/评级/目标价仅港股（query_profit_forecast* 与 query_org_rating）；美股无卖方一致预期/评级/目标价源（美股披露走 SEC 申报清单与 13F）
    - SEC 申报（2026-12 新增）覆盖边界：来自 EDGAR 全市场日窗发现链，自 2016-12-20 起累积（重申报人受 SEC submissions.recent[] 窗口截断，较早年份可能缺行）， **不是历史申报全量**；发现面 18 类（内部人 3/4/5 与 DEF 14A / SC 13G 代理类不在面内，见 filing_forms）；PDF 层约 9.6% 行有 PDF_OSS_URL，缺失不阻塞行； url 由 cik+accession+primary_document 拼出，缺料时为空串
    - 美股 universe 两清单（2026-12 新增）=周更单文档快照直读（退市池 ≈22,717 只 / ETF 现役 ≈4,702 只，行序=symbol 升序上游原生序）；不做 offset 分页（SDK 单次 帽 500，全量游标用 prefix 逐段 A/B/…）；早退扫描+TTL 结果缓存，快照周更下 ≤12h 陈旧无业务风险；list_date 缺失原样空串不伪造；退市票 ticker 可能与 现役池复用（GE/FITB 同现两池），活跃态判定以 usall 为准
    """

    def query_ccass(self, sym: str | None = None, limit: int | None = None, _raw: bool = False) -> Any:
        """港股CCASS持仓"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_ccass", **kw, _raw=_raw), _raw, surface="intl.query_ccass")

    def query_shareholders(self, sym: str | None = None, limit: int | None = None, _raw: bool = False) -> Any:
        """港股主要股东"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_shareholders", **kw, _raw=_raw), _raw, surface="intl.query_shareholders")

    def query_org_rating(self, sym: str | None = None, limit: int | None = None, _raw: bool = False) -> Any:
        """港股机构评级"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_org_rating", **kw, _raw=_raw), _raw, surface="intl.query_org_rating")

    def hk_hold(self, sym: str, limit: int = 40, _raw: bool = False) -> Any:
        """港股通（南向）持股

:param sym: 港股 5 位码（00700）
:param limit: 交易日数（1~500，最新在前）

:returns: ARR · 南向持股行（date 降序；vol=股、ratio=小数）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.hk_hold", **kw, _raw=_raw), _raw, surface="intl.hk_hold")

    def query_profit_forecast(self, sym: str, limit: int = 20, _raw: bool = False) -> Any:
        """港股盈利预测

:param sym: 港股代码（00700 / 09988）
:param limit: 条数（按财政年度降序）

:returns: ARR · 一致预期盈利预测汇总窄行（8 列：财政年度/币种/纯利/每股盈利/每股派息/每股资产净值/最高/最低）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_profit_forecast", **kw, _raw=_raw), _raw, surface="intl.query_profit_forecast")

    def query_profit_forecast_detail(self, sym: str, limit: int = 20, _raw: bool = False) -> Any:
        """港股盈利预测明细

:param sym: 港股代码（00700 / 09988）
:param limit: 条数（按更新日期降序）

:returns: ARR · 分券商盈利预测明细窄行（10 列：发布日/证券商/财政年度/币种/纯利/每股盈利/每股派息/评级/目标价/目标价币种）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_profit_forecast_detail", **kw, _raw=_raw), _raw, surface="intl.query_profit_forecast_detail")

    def query_profit_forecast_detail_filtered(self, sym: str, fiscal_year: int = 0, org_name: str = '', begin: str = '', end: str = '', limit: int = 20, _raw: bool = False) -> Any:
        """港股盈利预测明细（按需筛选）

:param sym: 港股代码（00700 / 09988）
:param fiscal_year: 财政年度过滤（0=全部，如 2026）
:param org_name: 券商名子串过滤（空=全部，如 美银）
:param begin: 更新日期起（含，YYYY-MM-DD）
:param end: 更新日期止（含，YYYY-MM-DD）
:param limit: 条数（按更新日期降序）

:returns: ARR · 按财年/券商/日期窗按需筛选的港股分券商盈利预测明细窄行（10 列）
        """
        kw: dict[str, Any] = {"sym": sym}
        if fiscal_year is not None:
            kw["fiscal_year"] = fiscal_year
        if org_name is not None:
            kw["org_name"] = org_name
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_profit_forecast_detail_filtered", **kw, _raw=_raw), _raw, surface="intl.query_profit_forecast_detail_filtered")

    def query_sellshort(self, sym: str, limit: int = 20, _raw: bool = False) -> Any:
        """港美沽空

:param sym: 港股 5 位码（00700）或美股 ticker（AAPL）
:param limit: 条数（最新在前）

:returns: ARR · 港股日频卖空成交（7 列：trade_date/short_vol/short_amt/short_avg_price/total_amt/short_to_tot_rate/cur_price）或美股双周未平仓空头（3 列：settle_date/short_selling_shares/cover_days）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_sellshort", **kw, _raw=_raw), _raw, surface="intl.query_sellshort")

    def query_hk_sellshort(self, sym: str, begin: str = '', end: str = '', limit: int = 20, _raw: bool = False) -> Any:
        """港股日频卖空成交

:param sym: 港股 5 位码（00700 / 09988）
:param begin: 交易日期起（含，YYYY-MM-DD）
:param end: 交易日期止（含，YYYY-MM-DD）
:param limit: 条数（最新在前）

:returns: ARR · 港股日频卖空成交窄行（7 列，支持 begin/end 区间筛选）
        """
        kw: dict[str, Any] = {"sym": sym}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_hk_sellshort", **kw, _raw=_raw), _raw, surface="intl.query_hk_sellshort")

    def query_us_short_interest(self, sym: str, begin: str = '', end: str = '', limit: int = 20, _raw: bool = False) -> Any:
        """美股双周空头头寸

:param sym: 美股 ticker（AAPL / BRK_B）
:param begin: 结算日期起（含，YYYY-MM-DD）
:param end: 结算日期止（含，YYYY-MM-DD）
:param limit: 条数（最新在前）

:returns: ARR · 美股双周未平仓空头头寸窄行（3 列，支持 begin/end 区间筛选）
        """
        kw: dict[str, Any] = {"sym": sym}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_us_short_interest", **kw, _raw=_raw), _raw, surface="intl.query_us_short_interest")

    def query_filings(self, sym: str, form: str | None = None, begin: str | None = None, end: str | None = None, limit: int = 40, _raw: bool = False) -> Any:
        """美股SEC申报清单

:param sym: 美股 ticker（AAPL / BRK_B）
:param form: 申报类别（10-K/8-K/424B2…；空=全部已发现类别，见 filing_forms）
:param begin: 文件日期起（含，YYYY-MM-DD）；可单边
:param end: 文件日期止（含，YYYY-MM-DD）；可单边
:param limit: 条数 1~500

:returns: ARR · 申报行（file_date 降序；含 url 原文链接）
        """
        kw: dict[str, Any] = {"sym": sym}
        if form is not None:
            kw["form"] = form
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_filings", **kw, _raw=_raw), _raw, surface="intl.query_filings")

    def query_filings_recent(self, window_days: int = 7, form: str | None = None, limit: int = 40, _raw: bool = False) -> Any:
        """美股近期SEC申报

:param window_days: 回看自然日（<=0 或 >90 归 7）
:param form: 申报类别过滤（空=全部）
:param limit: 条数 1~500

:returns: ARR · 申报行（file_date 降序；行合同与 query_filings 完全一致，含归档字段 doc_file_key/oss_url/pdf_state/has_text/md_gate）
        """
        kw: dict[str, Any] = {}
        if window_days is not None:
            kw["window_days"] = window_days
        if form is not None:
            kw["form"] = form
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_filings_recent", **kw, _raw=_raw), _raw, surface="intl.query_filings_recent")

    def filing_forms(self, _raw: bool = False) -> Any:
        """美股申报类别清单

:returns: ARR · 已纳入发现面的 18 类申报类别
        """
        return _out(self._client.call("intl.filing_forms", _raw=_raw), _raw, surface="intl.filing_forms")

    def filing_doc(self, accession: str, _raw: bool = False) -> IntlFiling_docRow | dict[str, Any]:
        """美股申报原文归档

:param accession: 申报 accession 号（如 0000320193-26-000026）

:returns: MAP · 单条申报归档文档（未找到时 {}）
        """
        return _out(self._client.call("intl.filing_doc", accession=accession, _raw=_raw), _raw, surface="intl.filing_doc")

    def holdings13f_roster(self, _raw: bool = False) -> Any:
        """13F机构名单

:returns: ARR · 机构行（名单制 8 人）
        """
        return _out(self._client.call("intl.holdings13f_roster", _raw=_raw), _raw, surface="intl.holdings13f_roster")

    def holdings13f_holdings(self, who: str = 'buffett', period: str | None = None, _raw: bool = False) -> IntlHoldings13f_holdingsRow | dict[str, Any]:
        """13F单季账本

:param who: person_id（见 holdings13f_roster，缺省 buffett）
:param period: 报告期 YYYY-MM-DD（空=该人最新季）

:returns: MAP · 单季账本（人/期不存在时 {ok:false, error}）
        """
        kw: dict[str, Any] = {}
        if who is not None:
            kw["who"] = who
        if period is not None:
            kw["period"] = period
        return _out(self._client.call("intl.holdings13f_holdings", **kw, _raw=_raw), _raw, surface="intl.holdings13f_holdings")

    def holdings13f_holders(self, sym: str, _raw: bool = False) -> Any:
        """13F按股票找人

:param sym: 美股 ticker（AAPL / BRK.B / BRK_B）

:returns: ARR · 持有人行（action: add|trim|hold|exit）
        """
        return _out(self._client.call("intl.holdings13f_holders", sym=sym, _raw=_raw), _raw, surface="intl.holdings13f_holders")

    def query_delisted(self, classify: str | None = None, prefix: str | None = None, limit: int = 200, _raw: bool = False) -> Any:
        """美股退市池清单

:param classify: 类别过滤（空=全部；EQ 主板普通股 / ADR / PF 优先股 / GDR，大小写归一，非法枚举回空）
:param prefix: 代码前缀过滤（大小写归一，空=不过滤；全量游标用 prefix 逐段）
:param limit: 条数 1~500（<=0 或 >500 归 200）

:returns: ARR · 退市票行（symbol 升序=上游原生序；周更快照，池 ≈22,717 只）
        """
        kw: dict[str, Any] = {}
        if classify is not None:
            kw["classify"] = classify
        if prefix is not None:
            kw["prefix"] = prefix
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_delisted", **kw, _raw=_raw), _raw, surface="intl.query_delisted")

    def query_etf_list(self, exchange: str | None = None, fund_type: str | None = None, prefix: str | None = None, limit: int = 200, _raw: bool = False) -> Any:
        """美股ETF清单

:param exchange: 交易所过滤（空=全部；NYSEARCA / NASDAQ / NYSE / …，大小写归一）
:param fund_type: 基金类型过滤（空=全部；股票型 / 债券型 / 商品型 / … 中文枚举原文匹配）
:param prefix: 代码前缀过滤（大小写归一，空=不过滤）
:param limit: 条数 1~500（<=0 或 >500 归 200）

:returns: ARR · ETF 行（symbol 升序=上游原生序；现役池 ≈4,702 只，不含已清盘）
        """
        kw: dict[str, Any] = {}
        if exchange is not None:
            kw["exchange"] = exchange
        if fund_type is not None:
            kw["fund_type"] = fund_type
        if prefix is not None:
            kw["prefix"] = prefix
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("intl.query_etf_list", **kw, _raw=_raw), _raw, surface="intl.query_etf_list")

    def issue_info(self, sym: str | None = None, _raw: bool = False) -> IntlIssue_infoRow | dict[str, Any]:
        """美股发行信息

:returns: MAP · 发行信息（上游 UPPER 键原样透传；2026-11-30 实拍键位）
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("intl.issue_info", **kw, _raw=_raw), _raw, surface="intl.issue_info")

class KlineNS(_Ns):
    """行情K线（market.kline）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 复权 adj 取值 nr(不复权,默认)/qfq(前复权)/hfq(后复权)
    - 周期 period 取值 D(日,默认)/W(周)/M(月)——周/月为服务端预派生（日期=周期末交易日）； 指数键只有日频，period 非 D 返回空数组。美股 after 原为历史快照（止于 2026-03-13）， **2026-12-02 起换源公开行情源的美股日线接口（后复权档）日更**（airflow us_kline_after 腿，基线 2016 起单因子基；基线回填完成前快照缺口段仍会缺行）。 港股 hfq 因子真实（实测 00700 累计 5.9453，ipo 起算）
    - 指数键（index.hs300 / 399xxx 等）自动分流指数点位；指数无复权，*_adj 忽略 adj
    - 盘中三分工：query_last_live=最新一根快照；query_bars_live=最近 n 根日 K（外部行情源）； query_min1_live=当日 1 分钟分时（有损合成采样，非逐笔 Level2）
    - 快照入口：cli.kline.snapshot 单票快照（23 字段 MAP）；门面传 ≥3 票列表自动路由 snapshot_batch（单次 eval 按量计费），<3 票或 Client(native_batch=False) 逐票—— 目录函数本身只收单票 sym，批量请走门面列表或 kline.snapshot_batch
    - 分时历史分工（2026-11-30；2026-12-02 三市场补齐；2026-12-08 补 OHLC）： query_min1_live=盘中当日 memo（休市读上一交易日；cn/hk/us 三市场，US 仅盘中 core 时段写入；实时 OHLC 为 15s/5s 采样值 quality=sampled）；query_min_bars=历史 seal 档 （分钟线原始档按市场分集合，盘后落库：CN 15:40 2026-11-28 起、HK 16:40 / US 凌晨 05:40 北京时间自 2026-12 起，滚动保留 120 天，超窗受控报错）。两面包字段同形 （trading_day/bars{t,hm,open,high,low,close,volume,amount,quality,n,...}）
    - 分时 OHLC（2026-12-08 起）：query_min1_live 实时桶为采样 OHLC（quality=sampled）； seal 档自 2026-12-08 起随 min1 采样 OHLC 落库（quality=sampled，三市场同）； 更早的 seal 档只有 close+累计量额（无 open/high/low/quality 字段）。query_min_bars 读时：已带 OHLC 的档零外网；最近 5 个交易日若缺 OHLC/缺桶，cn/hk/us 三市场均 按需回补（quality=exact/repaired，CN 先公开 1m 源、回退公开行情源； HK/US 走公开行情源；ohlc_source 为回补来源）；指数/转债按源可用性。 volume/amount 为当日**累计**；分钟增量：query_min1_live 行内带 volume_delta/amount_delta（服务端算），query_min_bars 桶**没有**这两个字段， 用相邻行差分
    - seal 档=盘后 seal 任务把当日 memo 分钟包固化到分钟线原始档与 V2；2026-12-08 前 只有 close+累计量额，不是交易所完整 1m bar，不伪造 OHLC
    - ETF（沪 51/52/56/58、深 159，共 1600+ 只）日线有数据；分钟线（2026-12 起） 与股票同链路：15s warm 独立 cron（ETF 权威清单缓存）+ 15:40 etf_min1_seal_cn 落同一分钟线原始档（cn 集合）与 mkt.kline_min。min1/min_bars 已放开；query_last_live / query_bars_live 仍拦截（ETF 日 K warm 未做）。ETF 档 从上线日起累积，无上线前历史
    - HK/US 分钟线（2026-12-02 三市场补齐）：min1（盘中 live memo）与 min_bars（历史 seal 档）同入口；码制=港股 5 位补零（00700，hk. 前缀可选）/美股裸 ticker（AAPL）。 seal 链 min1_seal_hk（16:40）/min1_seal_us（05:40，US trading_day=刚结束的美股 交易日）；raw 落分钟线原始档（hk/us 集合），V2 同集合 mkt.kline_min 靠 hk./us. 前缀区分（对 SDK 透明）。从上线日起累积，无上线前历史
    - query_bars_live 读预热变量而非实时请求：冷缓存返回空数组（尚未预热）， 语义不是「该标的无数据」；按防坑清单不得把空数组当 0 或静默降级， 需显式标注缓存状态，或改用 query_bars 取已入库日 K
    - 指数键（index.hs300 / 399xxx）在 query_last_live / query_last_live_many / query_min1_live 三个个股盘中入口下无数据；上游另有 query_index_last_live / query_index_last_live_many / query_index_min1_live / query_index_min1_live_meta。 SDK 不自动改写路由，调用方须显式选指数入口；返回空 MAP 或 nil 属入口不匹配， 不得解读为「指数无行情」
    - 返回根数：财报季 query_bars 不因披露进度截断；日频回测口径仍按已披露数据截断
    - 脚本原生 volume 为手（仅 cn/ETF）；港美上游即股——SDK 的手×100 换算只在 market="cn" 生效，港美原值直出；换算后守护 volume×close≈amount 不变量 （query_bars_adj 为复权价，不套该不变量）；_units="native"/_raw=True 可取原值
    """

    def query_bars(self, sym: str, limit: int = 120, _raw: bool = False) -> Any:
        """历史 K 线

:param sym: 6 位裸码（自动剥 cn./sh. 前缀与 .SH/.SZ/.BJ 后缀）
:param limit: 根数，默认 120

:returns: ARR · bars（date/open/high/low/close/volume/amount/percent/pre_close/change/amplitude）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("kline.query_bars", **kw, _raw=_raw), _raw, surface="kline.query_bars")

    def query_bars_period(self, sym: str, limit: int = 120, period: str = 'D', _raw: bool = False) -> Any:
        """历史 K 线（周/月周期）

:param sym: 标的裸码（A股 6 位 / 港股 5 位 / 美股 ticker）
:param limit: 根数（按所选周期计），默认 120
:param period: 周期 D=日 / W=周 / M=月（未知值按 D）

:returns: ARR · bars（date/open/high/low/close/volume/amount/percent/pre_close/change/amplitude）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if period is not None:
            kw["period"] = period
        return _out(self._client.call("kline.query_bars_period", **kw, _raw=_raw), _raw, surface="kline.query_bars_period")

    def query_bars_period_adj(self, sym: str, limit: int = 120, period: str = 'D', adj: str | None = None, _raw: bool = False) -> Any:
        """历史 K 线（周/月周期·复权）

:param sym: 标的裸码
:param limit: 根数（按所选周期计）
:param period: 周期 D/W/M
:param adj: 复权口径 nr(不复权,默认)/qfq(前复权)/hfq(后复权)

:returns: ARR · bars（字段同 query_bars_period）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if period is not None:
            kw["period"] = period
        if adj is not None:
            kw["adj"] = adj
        return _out(self._client.call("kline.query_bars_period_adj", **kw, _raw=_raw), _raw, surface="kline.query_bars_period_adj")

    def query_last(self, sym: str, _raw: bool = False) -> KlineQuery_lastRow | dict[str, Any]:
        """最新一根 K 线

:param sym: 6 位裸码

:returns: MAP · bar 或 nil
        """
        return _out(self._client.call("kline.query_last", sym=sym, _raw=_raw), _raw, surface="kline.query_last")

    def is_etf(self, sym: str, _raw: bool = False) -> Any:
        """是否场内 ETF

:returns: bool · true=场内 ETF
        """
        return _out(self._client.call("kline.is_etf", sym=sym, _raw=_raw), _raw, surface="kline.is_etf")

    def query_last_live(self, sym: str, _raw: bool = False) -> KlineQuery_last_liveRow | dict[str, Any]:
        """盘中日K快照

:returns: MAP · 盘中 bar（date/ohlcv/amount/percent/mv/source）
        """
        return _out(self._client.call("kline.query_last_live", sym=sym, _raw=_raw), _raw, surface="kline.query_last_live")

    def query_last_live_many(self, syms: list, _raw: bool = False) -> Any:
        """盘中日K批量快照

:param syms: 裸码列表

:returns: MAP · symbol → bar
        """
        return _out(self._client.call("kline.query_last_live_many", syms=syms, _raw=_raw), _raw, surface="kline.query_last_live_many")

    def query_bars_live(self, sym: str, limit: int | None = None, _raw: bool = False) -> Any:
        """盘中拉最近 n 根日K（外部行情源 HTTP，≠分时）

:param limit: 最近 n 个交易日

:returns: ARR · bars
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("kline.query_bars_live", **kw, _raw=_raw), _raw, surface="kline.query_bars_live")

    def query_min1_live(self, sym: str, _raw: bool = False) -> KlineQuery_min1_liveRow | dict[str, Any]:
        """当日 1 分钟分时（含采样 OHLC）

:param sym: 标的裸码：A股 6 位（600519）/ 港股 5 位补零（00700）/ 美股 ticker（AAPL）；场内 ETF 与 A 股股票同入口

:returns: MAP · 盘中分时包（缓存未就绪返回 nil）
        """
        return _out(self._client.call("kline.query_min1_live", sym=sym, _raw=_raw), _raw, surface="kline.query_min1_live")

    def query_min1_live_meta(self, sym: str, _raw: bool = False) -> KlineQuery_min1_live_metaRow | dict[str, Any]:
        """分时头（无 bars）

:returns: MAP · 分时头（盘中缓存未就绪返回 nil）
        """
        return _out(self._client.call("kline.query_min1_live_meta", sym=sym, _raw=_raw), _raw, surface="kline.query_min1_live_meta")

    def query_min_bars(self, sym: str, day: str | None = None, _raw: bool = False) -> KlineQuery_min_barsRow | dict[str, Any]:
        """历史分钟分时（seal 档 + 三市场最近 5 日 OHLC/缺口回补）

:param sym: 标的裸码：A股 6 位（可带 cn./sh./sz. 前缀或 .SH/.SZ/.BJ 后缀）/ 港股 5 位补零（00700）/ 美股 ticker（AAPL，.NASDAQ/.NYSE 等后缀自动剥离）；场内 ETF/指数/可转债同入口
:param day: 交易日 YYYY-MM-DD，缺省=最新已 seal 交易日

:returns: MAP · 分时包；bars 每桶 t/hm/open/high/low/close/volume(当日累计)/amount(当日累计)/quality/n/source——收盘档桶数 CN 241（0930..1130+1305..1500）/ HK ≈331（0930..1200+1305..1600，半日市减半）/ US ≈391（0930..1600 美东，跨北京午夜连续会话）；2026-12-08 起三市场 seal 档带采样 OHLC（quality=sampled），最近 5 日缺 OHLC/缺口按需回补（exact/repaired）；更早档为 sealed（仅 close+量额）
        """
        kw: dict[str, Any] = {"sym": sym}
        if day is not None:
            kw["day"] = day
        return _out(self._client.call("kline.query_min_bars", **kw, _raw=_raw), _raw, surface="kline.query_min_bars")

    def trades_today(self, sym: str, limit: int = 500, _raw: bool = False) -> Any:
        """当日 3 秒成交（3 秒快照源；单票按需）

:param sym: 标的裸码：A股 6 位 / 港股 5 位补零 / 美股 ticker / 指数键 / 可转债 6 位
:param limit: 条数（SDK 默认 500；脚本上限 5000，需调大 Client(max_limit)）

:returns: ARR · 当日 3 秒成交行（time/last_price/volume/trades/side；按时间升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("kline.trades_today", **kw, _raw=_raw), _raw, surface="kline.trades_today")

    def min3s(self, sym: str, limit: int = 500, _raw: bool = False) -> Any:
        """当日 3 秒 K（3 秒快照聚合；单票按需）

:param sym: 标的裸码：A股 6 位 / 港股 5 位补零 / 美股 ticker / 指数键 / 可转债 6 位
:param limit: 参与聚合的成交条数（SDK 默认 500；脚本上限 5000，需调大 Client(max_limit)）

:returns: ARR · 3 秒桶（time/open/high/low/close/volume/trades；按时间升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("kline.min3s", **kw, _raw=_raw), _raw, surface="kline.min3s")

    def min_bars_coarse(self, sym: str, scale: int, limit: int = 500, _raw: bool = False) -> Any:
        """CN 长周期分钟兜底（公开源 5/15/30/60m，1023 根）

:param sym: A股 6 位裸码（可带 cn./sh./sz. 前缀或 .SH/.SZ/.BJ 后缀）
:param scale: 周期 5/15/30/60 分钟
:param limit: 根数（SDK 默认 500；脚本上限 1023，需调大 Client(max_limit)）

:returns: ARR · 长周期分钟 bar（time/open/high/low/close/volume/amount；按时间升序）
        """
        kw: dict[str, Any] = {"sym": sym, "scale": scale}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("kline.min_bars_coarse", **kw, _raw=_raw), _raw, surface="kline.min_bars_coarse")

    def snapshot(self, sym: str, _raw: bool = False) -> KlineSnapshotRow | dict[str, Any]:
        """行情快照（单票 MAP；列表 ≥3 票自动路由批量）

:returns: MAP · 23 字段行情快照（价量/涨跌/均线/市值/标识）
        """
        return _out(self._client.call("kline.snapshot", sym=sym, _raw=_raw), _raw, surface="kline.snapshot")

    def snapshot_batch(self, codes: list | None = None, _raw: bool = False) -> Any:
        """多标的行情快照（索引按量投影，60~90 EC/票）

:param codes: 标的代码数组；空/nil 返回全市场非停牌

:returns: ARR · 索引原始行 [{row, values}]；values 内为 $指标→值（21 个字段）
        """
        kw: dict[str, Any] = {}
        if codes is not None:
            kw["codes"] = codes
        return _out(self._client.call("kline.snapshot_batch", **kw, _raw=_raw), _raw, surface="kline.snapshot_batch")

    def screen_above_ma20(self, sym: str, _raw: bool = False) -> Any:
        """收盘价在 MA20 之上

:returns: bool
        """
        return _out(self._client.call("kline.screen_above_ma20", sym=sym, _raw=_raw), _raw, surface="kline.screen_above_ma20")

    def screen_momentum_20d(self, sym: str, min_chg: float, _raw: bool = False) -> Any:
        """近 20 日涨幅达标

:param min_chg: 如 0.1 = 10%

:returns: bool
        """
        return _out(self._client.call("kline.screen_momentum_20d", sym=sym, min_chg=min_chg, _raw=_raw), _raw, surface="kline.screen_momentum_20d")

    def index_breadth_summary(self, idx: Any, _raw: bool = False) -> KlineIndex_breadth_summaryRow | dict[str, Any]:
        """全市场涨跌全景

:param idx: 查询索引 cache_key（形如 idx_1_xxx，由服务端生成、无稳定字面量；勿手写短名如 aStock/cnall/index.hs300，均在服务端报 no meta。缺省解析走 LatestIndexKey()，推荐经 cli.screener 门面免传）

:returns: MAP · 涨跌统计
        """
        return _out(self._client.call("kline.index_breadth_summary", idx=idx, _raw=_raw), _raw, surface="kline.index_breadth_summary")

    def index_top_movers(self, idx: Any, limit: int | None = None, desc: bool | None = None, _raw: bool = False) -> Any:
        """涨跌榜

:param idx: 查询索引 cache_key（同上：服务端生成，勿手写短名）
:param desc: true=涨幅榜

:returns: ARR · 行
        """
        kw: dict[str, Any] = {"idx": idx}
        if limit is not None:
            kw["limit"] = limit
        if desc is not None:
            kw["desc"] = desc
        return _out(self._client.call("kline.index_top_movers", **kw, _raw=_raw), _raw, surface="kline.index_top_movers")

    def index_pct_bin_expr(self, _raw: bool = False) -> Any:
        """涨跌幅分桶 where 表达式

:returns: string · 可用于 INDEX_QUERY where
        """
        return _out(self._client.call("kline.index_pct_bin_expr", _raw=_raw), _raw, surface="kline.index_pct_bin_expr")

    def query_bars_adj(self, sym: str, limit: int = 120, adj: str | None = None, _raw: bool = False) -> Any:
        """历史 K 线（复权）

:param sym: 6 位裸码（自动剥 cn./sh. 前缀与 .SH/.SZ/.BJ 后缀）
:param limit: 根数，默认 120（与 query_bars 同族缺省）
:param adj: 复权口径 nr/qfq/hfq（缺省 nr=不复权）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if adj is not None:
            kw["adj"] = adj
        return _out(self._client.call("kline.query_bars_adj", **kw, _raw=_raw), _raw, surface="kline.query_bars_adj")

    def query_bars_props(self, sym: str, limit: int = 120, *, props: list, _raw: bool = False) -> Any:
        """历史 K 线（指定字段）

:param sym: 6 位裸码（自动剥 cn./sh. 前缀与 .SH/.SZ/.BJ 后缀）
:param limit: 根数，默认 120（与 query_bars 同族缺省）
:param props: 字段名列表（如 ["close", "volume"]）
        """
        kw: dict[str, Any] = {"sym": sym, "props": props}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("kline.query_bars_props", **kw, _raw=_raw), _raw, surface="kline.query_bars_props")

    def query_bars_props_adj(self, sym: str, limit: int = 120, *, props: list, adj: str | None = None, _raw: bool = False) -> Any:
        """历史 K 线（字段+复权）

:param sym: 6 位裸码（自动剥 cn./sh. 前缀与 .SH/.SZ/.BJ 后缀）
:param limit: 根数，默认 120（与 query_bars 同族缺省）
:param props: 字段名列表（如 ["close", "volume"]）
:param adj: 复权口径 nr/qfq/hfq（缺省 nr=不复权）
        """
        kw: dict[str, Any] = {"sym": sym, "props": props}
        if limit is not None:
            kw["limit"] = limit
        if adj is not None:
            kw["adj"] = adj
        return _out(self._client.call("kline.query_bars_props_adj", **kw, _raw=_raw), _raw, surface="kline.query_bars_props_adj")

    def query_last_adj(self, sym: str | None = None, adj: str | None = None, _raw: bool = False) -> KlineQuery_last_adjRow | dict[str, Any]:
        """最新一根 K 线（复权）"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if adj is not None:
            kw["adj"] = adj
        return _out(self._client.call("kline.query_last_adj", **kw, _raw=_raw), _raw, surface="kline.query_last_adj")

    def query_valid(self, sym: str | None = None, limit: int | None = None, _raw: bool = False) -> Any:
        """有效 K 线序列（过滤停牌空bar）"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("kline.query_valid", **kw, _raw=_raw), _raw, surface="kline.query_valid")

    def query_valid_adj(self, sym: str, limit: int = 120, adj: str | None = None, _raw: bool = False) -> Any:
        """有效 K 线（复权）

:param sym: 6 位裸码（自动剥 cn./sh. 前缀与 .SH/.SZ/.BJ 后缀）
:param limit: 根数，默认 120（与 query_bars 同族缺省）
:param adj: 复权口径 nr/qfq/hfq（缺省 nr=不复权）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if adj is not None:
            kw["adj"] = adj
        return _out(self._client.call("kline.query_valid_adj", **kw, _raw=_raw), _raw, surface="kline.query_valid_adj")

    def query_at_anchor(self, sym: str, limit: int = 120, anchor_date: str | None = None, _raw: bool = False) -> Any:
        """锚点日前 K 线

:param sym: 6 位裸码（自动剥 cn./sh. 前缀与 .SH/.SZ/.BJ 后缀）
:param limit: 根数，默认 120（与 query_bars 同族缺省）
:param anchor_date: 锚点日 YYYY-MM-DD（缺省=anchor.date() 当天，读 ≤ 锚点的最近 limit 根）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if anchor_date is not None:
            kw["anchor_date"] = anchor_date
        return _out(self._client.call("kline.query_at_anchor", **kw, _raw=_raw), _raw, surface="kline.query_at_anchor")

    def query_at_anchor_adj(self, sym: str, limit: int = 120, *, anchor_date: str, adj: str | None = None, _raw: bool = False) -> Any:
        """锚点日前 K 线（复权）

:param sym: 6 位裸码（自动剥 cn./sh. 前缀与 .SH/.SZ/.BJ 后缀）
:param limit: 根数，默认 120（与 query_bars 同族缺省）
:param anchor_date: 锚点日 YYYY-MM-DD（读 ≤ 锚点的最近 limit 根）
:param adj: 复权口径 nr/qfq/hfq（缺省 nr=不复权）
        """
        kw: dict[str, Any] = {"sym": sym, "anchor_date": anchor_date}
        if limit is not None:
            kw["limit"] = limit
        if adj is not None:
            kw["adj"] = adj
        return _out(self._client.call("kline.query_at_anchor_adj", **kw, _raw=_raw), _raw, surface="kline.query_at_anchor_adj")

    def snapshot_close(self, sym: str | None = None, _raw: bool = False) -> Any:
        """最新收盘价"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.snapshot_close", **kw, _raw=_raw), _raw, surface="kline.snapshot_close")

    def snapshot_percent(self, sym: str | None = None, _raw: bool = False) -> Any:
        """最新涨跌幅"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.snapshot_percent", **kw, _raw=_raw), _raw, surface="kline.snapshot_percent")

    def snapshot_chg_20d(self, sym: str | None = None, _raw: bool = False) -> Any:
        """近 20 日涨跌幅"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.snapshot_chg_20d", **kw, _raw=_raw), _raw, surface="kline.snapshot_chg_20d")

    def screen_above_ma60(self, sym: str | None = None, _raw: bool = False) -> Any:
        """收盘价在 MA60 之上"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.screen_above_ma60", **kw, _raw=_raw), _raw, surface="kline.screen_above_ma60")

    def screen_above_ma120(self, sym: str | None = None, _raw: bool = False) -> Any:
        """收盘价在 MA120 之上"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.screen_above_ma120", **kw, _raw=_raw), _raw, surface="kline.screen_above_ma120")

    def screen_breakout_ma20(self, sym: str | None = None, _raw: bool = False) -> Any:
        """突破 MA20"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.screen_breakout_ma20", **kw, _raw=_raw), _raw, surface="kline.screen_breakout_ma20")

    def screen_ma60_up(self, sym: str | None = None, _raw: bool = False) -> Any:
        """MA60 上行"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.screen_ma60_up", **kw, _raw=_raw), _raw, surface="kline.screen_ma60_up")

    def screen_active(self, sym: str | None = None, _raw: bool = False) -> Any:
        """当日有成交"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.screen_active", **kw, _raw=_raw), _raw, surface="kline.screen_active")

    def screen_up_today(self, sym: str | None = None, _raw: bool = False) -> Any:
        """今日上涨"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.screen_up_today", **kw, _raw=_raw), _raw, surface="kline.screen_up_today")

    def screen_down_today(self, sym: str | None = None, _raw: bool = False) -> Any:
        """今日下跌"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.screen_down_today", **kw, _raw=_raw), _raw, surface="kline.screen_down_today")

    def screen_flat_today(self, sym: str | None = None, _raw: bool = False) -> Any:
        """今日平盘"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.screen_flat_today", **kw, _raw=_raw), _raw, surface="kline.screen_flat_today")

    def screen_limit_up(self, sym: str | None = None, _raw: bool = False) -> Any:
        """涨停"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.screen_limit_up", **kw, _raw=_raw), _raw, surface="kline.screen_limit_up")

    def screen_limit_down(self, sym: str | None = None, _raw: bool = False) -> Any:
        """跌停"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("kline.screen_limit_down", **kw, _raw=_raw), _raw, surface="kline.screen_limit_down")

    def screen_pullback_20d(self, sym: str | None = None, min_chg: Any | None = None, _raw: bool = False) -> Any:
        """近 20 日回撤可控"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if min_chg is not None:
            kw["min_chg"] = min_chg
        return _out(self._client.call("kline.screen_pullback_20d", **kw, _raw=_raw), _raw, surface="kline.screen_pullback_20d")

    def screen_volume_spike(self, sym: str | None = None, min_ratio: Any | None = None, _raw: bool = False) -> Any:
        """放量"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if min_ratio is not None:
            kw["min_ratio"] = min_ratio
        return _out(self._client.call("kline.screen_volume_spike", **kw, _raw=_raw), _raw, surface="kline.screen_volume_spike")

    def query_index_last_live(self, key: str | None = None, _raw: bool = False) -> Any:
        """指数盘中点位"""
        kw: dict[str, Any] = {}
        if key is not None:
            kw["key"] = key
        return _out(self._client.call("kline.query_index_last_live", **kw, _raw=_raw), _raw, surface="kline.query_index_last_live")

    def query_index_last_live_many(self, keys: list | None = None, _raw: bool = False) -> Any:
        """指数盘中点位批量"""
        kw: dict[str, Any] = {}
        if keys is not None:
            kw["keys"] = keys
        return _out(self._client.call("kline.query_index_last_live_many", **kw, _raw=_raw), _raw, surface="kline.query_index_last_live_many")

    def query_index_min1_live(self, key: str | None = None, _raw: bool = False) -> Any:
        """指数盘中 1 分钟分时"""
        kw: dict[str, Any] = {}
        if key is not None:
            kw["key"] = key
        return _out(self._client.call("kline.query_index_min1_live", **kw, _raw=_raw), _raw, surface="kline.query_index_min1_live")

    def query_index_min1_live_meta(self, key: str | None = None, _raw: bool = False) -> KlineQuery_index_min1_live_metaRow | dict[str, Any]:
        """指数分时头

:returns: MAP · 指数分时头（盘中缓存未就绪返回 nil）
        """
        kw: dict[str, Any] = {}
        if key is not None:
            kw["key"] = key
        return _out(self._client.call("kline.query_index_min1_live_meta", **kw, _raw=_raw), _raw, surface="kline.query_index_min1_live_meta")

    def index_breadth_bins(self, idx: Any | None = None, _raw: bool = False) -> Any:
        """涨跌幅分桶结果

:returns: ARR · 分桶行（按涨跌幅区间升序）
        """
        kw: dict[str, Any] = {}
        if idx is not None:
            kw["idx"] = idx
        return _out(self._client.call("kline.index_breadth_bins", **kw, _raw=_raw), _raw, surface="kline.index_breadth_bins")

    def index_breadth_bin_industries(self, idx: Any | None = None, _raw: bool = False) -> Any:
        """分桶行业分布

:returns: ARR · 桶×行业行（按桶升序）
        """
        kw: dict[str, Any] = {}
        if idx is not None:
            kw["idx"] = idx
        return _out(self._client.call("kline.index_breadth_bin_industries", **kw, _raw=_raw), _raw, surface="kline.index_breadth_bin_industries")

    def index_field_load(self, idx: Any | None = None, fields: list | None = None, _raw: bool = False) -> KlineIndex_field_loadRow | dict[str, Any]:
        """索引字段预加载"""
        kw: dict[str, Any] = {}
        if idx is not None:
            kw["idx"] = idx
        if fields is not None:
            kw["fields"] = fields
        return _out(self._client.call("kline.index_field_load", **kw, _raw=_raw), _raw, surface="kline.index_field_load")

    def index_field_load_analysis(self, idx: Any | None = None, _raw: bool = False) -> KlineIndex_field_load_analysisRow | dict[str, Any]:
        """分析字段预加载"""
        kw: dict[str, Any] = {}
        if idx is not None:
            kw["idx"] = idx
        return _out(self._client.call("kline.index_field_load_analysis", **kw, _raw=_raw), _raw, surface="kline.index_field_load_analysis")

    def index_field_load_breadth(self, idx: Any | None = None, _raw: bool = False) -> KlineIndex_field_load_breadthRow | dict[str, Any]:
        """涨跌全景字段预加载"""
        kw: dict[str, Any] = {}
        if idx is not None:
            kw["idx"] = idx
        return _out(self._client.call("kline.index_field_load_breadth", **kw, _raw=_raw), _raw, surface="kline.index_field_load_breadth")

    def index_fields_basic(self, _raw: bool = False) -> Any:
        """基础字段列表"""
        return _out(self._client.call("kline.index_fields_basic", _raw=_raw), _raw, surface="kline.index_fields_basic")

    def index_fields_analysis(self, _raw: bool = False) -> Any:
        """分析字段列表"""
        return _out(self._client.call("kline.index_fields_analysis", _raw=_raw), _raw, surface="kline.index_fields_analysis")

    def index_fields_breadth(self, _raw: bool = False) -> Any:
        """涨跌全景字段列表"""
        return _out(self._client.call("kline.index_fields_breadth", _raw=_raw), _raw, surface="kline.index_fields_breadth")

class LimitlistNS(_Ns):
    """涨跌停/炸板榜（market.limitlist）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 行合同：榜别 limit 列（U/D/Z）随行返回，一次调用即全榜（读面不做榜别参数 拆分——客户端按行过滤零成本）；字段按榜别系统性缺失（first_time 仅 U/Z、 last_time 仅 D/U、limit_amount 仅 D、fd_amount/limit_times 仅 D/U、 up_stat 仅 U/Z、industry 个别行缺）——诚实缺列禁补 0
    - 覆盖期 **2020-06-01 起**（2026-12-10 上游逐日回补完成后锚点实测： 2020-06-01/2021-06-01/2023-06-01/2025-12-01/2026-12-09 live 探针全 HIT； 回补前仅有 2026-12-07 起三日——A4 同款「采集配置参数≠实有数据」教训）
    - 复跑近免费：fmt_maps 规范化结果按行指纹缓存（榜单历史不可变，720h 档）； by_date 单日冷 ≈2.4 万 EC（sanitize 逐行重建主体，121 行实测）
    - 涨停判定以交易所披露口径为准（收盘封住=U、盘中触板未封住=Z）；open_times 为当日炸板次数（U 行也可>0=封住前开过板）
    """

    def by_date(self, trade_date: str, limit: int = 100, _raw: bool = False) -> Any:
        """指定交易日涨跌停/炸板榜

:param trade_date: 交易日（YYYY-MM-DD 或 YYYYMMDD）
:param limit: 条数上限（全档单日 ≈70~150 行，传 200 可取全档）

:returns: ARR · 榜单行（U=涨停/D=跌停/Z=炸板随行；缺失键=该榜别不适用）
        """
        kw: dict[str, Any] = {"trade_date": trade_date}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("limitlist.by_date", **kw, _raw=_raw), _raw, surface="limitlist.by_date")

    def by_symbol(self, sym: str, limit: int = 100, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """单票涨跌停/炸板历史

:param sym: 6 位裸码（自动拼交易所后缀）
:param limit: 最近事件条数（≤200）

:returns: ARR · 榜单事件行（字段与 by_date 一致；门面按 date 升序返回）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("limitlist.by_symbol", **kw, _raw=_raw), _raw, surface="limitlist.by_symbol")

class MacroNS(_Ns):
    """宏观（market.macro）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：中国内地宏观口径
    - 汇率类指标码 $CR_HKD_LAST / $CR_USD_LAST 为月频（不是估值日即期）；日频/即期请用 cli.fx.rate / fx.history / fx.query_bars
    - 宏观数值为上游原生口径不做换算：$CPI 等价格指数=点（上年同期=100，实测 100.9）， $GDP/$M2 等流量存量=元（asof 实测 $GDP 107107120000000 ≈ 107.1 万亿元）；使用时 按指标含义解读，勿套用全库小数比率口径
    - bond_curve 返回小数口径收益率（10年 0.0168 = 1.68%，2026-11 实测）；曲线名/期限 须与服务端披露名一致
    - query.series 按期**升序**（旧→新，最新在末行，as_of=series[-1].sas）；服务端 spots 原始返回为降序（新→旧），SDK 已统一翻转为升序，调用方取最新点用 iloc[-1]。 期点格式如 "2026:M09"/"2026:Q3"；指标码大小写与 $ 前缀可省（"cpi" 等价 "$CPI"）
    - 行业情报按披露名单精确匹配取值（厂商「比亚迪汽车」、品牌「小米」），当期无行/ 名单不含该名返回 nil（实测 nev_weekly/avc/chinaiol 部分名单在库为空即返回 nil）； share/rank 为披露原值（小米 share=11、rank=4）
    - nev_weekly/phone_share 源已停发（分别自 2025-09 / 2026-09 起，采集任务暂停）： 接口返回的是停发前最后值而非当期，调用方勿当作实时数据使用； nev_monthly/avc_monthly/chinaiol_monthly 采集正常持续更新
    - 指标码层等价物：cli.indicator.get(sym, "$CPI") 与 macro.asof **同源**（两者都走 store.latest 语义：取该 store 最新落库期；指标码层另过单位换算管线，本域返回上游 原值）
    - **时点口径差异（重要）**：cli.indicator.get 对宏观码的「当期」由**标的财报游标** 决定（游标降粒度到月后精确命中，缺该月文档即返回 null），与宏观数据自身发布期 无关；macro.query 的 latest 是**该 store 最新落库期**（缺期自动回溯到更早一期）。 因此同一码两者可能不同期甚至一个 null 一个有值（2026-12-18 实测：河北 $HE_PX_AGENCY indicator.get=null / macro.query=2026-M08；广东 $GD_PX_AGENCY 505.8 / 489.6）。**宏观时序与最新期请统一用 macro.query / macro.asof**； indicator.get 仅适合「随标的财报期对齐」的横向比较
    - 官方储备（reserve.*）：forex/gold 有数据、sdr/total 上游无生产者（reserve.list 以 available=false 如实标注）；返回美元数值（实测 forex=3.405e12=3.4 万亿美元、 gold=3.064e11=3064 亿美元），不是亿元也不是亿美元——上游 Base=亿美元×1e8， 展示层 /1e8 还原成亿美元；黄金为美元市值口径（非吨数/盎司）
    - 储备数据来自已停摆的采集链，末值可能滞后（实测 forex/gold 最新期 2026-10）； reserve.asof/query 返回真实期次，调用方自行判断新鲜度，勿假定当月
    - 全球财经日历（macro.calendar）：覆盖 77 个国家/地区的经济数据公布（economic）、 重大财经事件（event）、交易所休市安排（holiday）与专题会议（meet）；importance=1/2/3 （一般/重要/极重要）；经济数据 actual/forecast/previous 保留原披露口径并配 unit 列 自说明，未公布或缺失字段返回 nil（不补 0）
    """

    def query(self, code: str, n: int = 6, _raw: bool = False) -> MacroQueryRow | dict[str, Any]:
        """宏观时序

:param code: 指标码或名称（$CPI / cpi 均可，服务端自动归一为 $CPI 形态）
:param n: 期数（上限按频度：日频 3000 / 月频 600 / 季频 240 / 年频 120；超限时 meta.truncated=true 并回 meta.cap）

:returns: 统一信封 {ok, as_of, data, meta}；data={frequency, periods, latest, series}，data.series 为 DataFrame（sas 升序，含 sas/annual/sampling/value）
        """
        kw: dict[str, Any] = {"code": code}
        if n is not None:
            kw["n"] = n
        return _out(self._client.call("macro.query", **kw, _raw=_raw), _raw, surface="macro.query")

    def asof(self, code: str, _raw: bool = False) -> Any:
        """宏观 as-of 单点

:param code: 指标码或名称（同 query；人口类序列勿用）

:returns: 最新一期原生值（无数据返回 nil）
        """
        return _out(self._client.call("macro.asof", code=code, _raw=_raw), _raw, surface="macro.asof")

    def spots(self, code: str, n: int = 4, _raw: bool = False) -> Any:
        """宏观原生点列

:param code: 指标码或名称
:param n: 期数（上限按频度：日 3000 / 月 600 / 季 240 / 年 120）

:returns: ARR · 原生采样期点
        """
        kw: dict[str, Any] = {"code": code}
        if n is not None:
            kw["n"] = n
        return _out(self._client.call("macro.spots", **kw, _raw=_raw), _raw, surface="macro.spots")

    def sampling_of(self, code: str, _raw: bool = False) -> Any:
        """宏观指标原生采样频率

:param code: 指标码或名称

:returns: "month"/"quarter"/"year"/"day"（无法判定时回退 "month"）
        """
        return _out(self._client.call("macro.sampling_of", code=code, _raw=_raw), _raw, surface="macro.sampling_of")

    def bond_curve(self, curve_name: str, tenor: str, _raw: bool = False) -> Any:
        """中债收益率按曲线名+期限

:param curve_name: 曲线披露名（如「中债国债收益率曲线」）
:param tenor: 期限列名（如「10年」「1年」）

:returns: 该曲线该期限的最新收益率原值
        """
        return _out(self._client.call("macro.bond_curve", curve_name=curve_name, tenor=tenor, _raw=_raw), _raw, surface="macro.bond_curve")

    def nev_monthly(self, brand: str, field: str, _raw: bool = False) -> Any:
        """新势力月交付

:param brand: 品牌披露名（如「零跑」「小米」）
:param field: 取值列（sales/rank）

:returns: 当月单值（掉榜返回 nil）
        """
        return _out(self._client.call("macro.nev_monthly", brand=brand, field=field, _raw=_raw), _raw, surface="macro.nev_monthly")

    def nev_weekly(self, brand: str, field: str, _raw: bool = False) -> Any:
        """新势力周销量

:param brand: 品牌披露名
:param field: 取值列（sales/rank）

:returns: 当周单值（掉榜返回 nil）。源（中汽中心 NEV 周榜经 OFweek 转载）自 2025-09 起行业停发，采集任务已暂停；接口保留历史末档，恢复发布或换源后自动续更
        """
        return _out(self._client.call("macro.nev_weekly", brand=brand, field=field, _raw=_raw), _raw, surface="macro.nev_weekly")

    def avc_monthly(self, category: str, field: str, _raw: bool = False) -> Any:
        """奥维家电品类月度

:param category: 品类披露名（如「消费级摄像头」）
:param field: 取值列（volume/volume_yoy/value/value_yoy）

:returns: 当月单值（掉榜返回 nil）
        """
        return _out(self._client.call("macro.avc_monthly", category=category, field=field, _raw=_raw), _raw, surface="macro.avc_monthly")

    def chinaiol_monthly(self, category: str, field: str, _raw: bool = False) -> Any:
        """家电产销月度

:param category: 品类披露名（如「洗衣机」）
:param field: 取值列（volume=内销量/volume_yoy/value=内销额/value_yoy）

:returns: 当月单值（掉榜返回 nil）
        """
        return _out(self._client.call("macro.chinaiol_monthly", category=category, field=field, _raw=_raw), _raw, surface="macro.chinaiol_monthly")

    def cpca_top(self, manufacturer: str, field: str, _raw: bool = False) -> Any:
        """乘联会厂商排行

:param manufacturer: 厂商披露名（如「比亚迪汽车」）
:param field: 取值列（如 wholesale/retail）

:returns: 当月单值（掉榜返回 nil）
        """
        return _out(self._client.call("macro.cpca_top", manufacturer=manufacturer, field=field, _raw=_raw), _raw, surface="macro.cpca_top")

    def phone_share(self, brand: str, field: str = 'share', _raw: bool = False) -> Any:
        """手机品牌周份额

:param brand: 品牌披露名（如「小米」）
:param field: 取值列（share/rank）

:returns: 当周单值（掉榜返回 nil）。源（网易号作者页，疑似已注销）自 2026-09 起停发，采集任务已暂停；接口保留历史末档，换源后自动续更
        """
        kw: dict[str, Any] = {"brand": brand}
        if field is not None:
            kw["field"] = field
        return _out(self._client.call("macro.phone_share", **kw, _raw=_raw), _raw, surface="macro.phone_share")

    def intel_list(self, family: str, _raw: bool = False) -> Any:
        """行业情报当期名单（4 族长表）

:param family: 情报族（枚举见取值）

:returns: ARR · 情报长表行（family/period/name/metric/metric_value/unit）
        """
        return _out(self._client.call("macro.intel_list", family=family, _raw=_raw), _raw, surface="macro.intel_list")

    def intel_series(self, family: str, name: str, metric: str, n: int = 24, _raw: bool = False) -> Any:
        """行业情报单指标多期序列

:param family: 情报族（枚举同 intel_list）
:param name: 主体名（须与披露原文精确匹配，如「比亚迪汽车」）
:param metric: 指标列名（volume/sales/wholesale/volume_yoy/…）
:param n: 期档数 1–60（默认 24 期；**是期数不是行数**）

:returns: ARR · 情报长表行（period 升序=旧→新）
        """
        kw: dict[str, Any] = {"family": family, "name": name, "metric": metric}
        if n is not None:
            kw["n"] = n
        return _out(self._client.call("macro.intel_series", **kw, _raw=_raw), _raw, surface="macro.intel_series")

    def calendar(self, begin: str = '', end: str = '', country: str = '', importance: int = 0, record_type: str = '', limit: int = 100, _raw: bool = False) -> Any:
        """全球财经日历（经济数据/事件/休市/会议）

:param begin: 开始日期 YYYY-MM-DD（可空）
:param end: 结束日期 YYYY-MM-DD（可空）
:param country: 国家或地区中文名（如 中国/美国/欧元区，空不限）
:param importance: 最小重要度（0=不限）
:param record_type: 类型 economic/event/holiday/meet（空不限）
:param limit: 返回条数上限（1–500，默认 100）

:returns: ARR · 财经日历行（date/time/record_type/country/importance/title/period/actual/forecast/previous/unit/area/content）
        """
        kw: dict[str, Any] = {}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if country is not None:
            kw["country"] = country
        if importance is not None:
            kw["importance"] = importance
        if record_type is not None:
            kw["record_type"] = record_type
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("macro.calendar", **kw, _raw=_raw), _raw, surface="macro.calendar")

class MarginNS(_Ns):
    """融资融券（market.margin）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：仅 A 股（沪深交易所两融披露口径，无港美形态）
    - 1.1.0 起含市场级面：market_summary（沪深两融汇总日表，BSE 无公开口径缺席） 与 universe（当前可两融标的 ≈4,010 行；源为沪深保证金比例表，不含调入调出 日期故 in_date/out_date 为空）——采集腿 airflow tasks/cn_margin_summary.py 与 tasks/cn_margin_universe.py；此前「上游无独立数据集」声明就此移除
    - margin.latest 于 4.25.0 移除（重叠收缩，COMPATIBILITY §3.5）：字段与 query 相同且样本 EC 倒挂（182>156）；最新一日用 query(sym, limit=1) 末行
    - 市场级 EC（2026-11-17 live 实测）：逐行物化 ≈100~115 EC/行—— market_summary 默认 60 行 ≈6 千 EC；universe 不传 limit = 全量 ≈4,010 行 ≈45 万 EC，按需传 limit 线性降低（cli.cost_estimate 可先估）
    - market_summary 偿还列口径：SSE 融资偿还额（fin_repay_amt）为交易所直报； SZSE 交易所汇总与明细均未单列偿还额，取平台汇总/余额差额口径；沪深融券 偿还量（loan_repay_vol）增量段为余量差额口径，历史回补段可为 null
    """

    def query(self, sym: str | None = None, limit: int | None = None, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """个股融资融券

:returns: ARR · 两融行
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("margin.query", **kw, _raw=_raw), _raw, surface="margin.query")

    def leverage(self, sym: str, days: int = 250, _raw: bool = False) -> Any:
        """个股杠杆率（融资余额÷流通市值）

:param sym: 6 位裸码
:param days: 交易日数上限（1..4000）

:returns: ARR · 杠杆率行（date 升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if days is not None:
            kw["days"] = days
        return _out(self._client.call("margin.leverage", **kw, _raw=_raw), _raw, surface="margin.leverage")

    def market_summary(self, limit: int | None = None, _raw: bool = False) -> Any:
        """市场级两融汇总"""
        kw: dict[str, Any] = {}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("margin.market_summary", **kw, _raw=_raw), _raw, surface="margin.market_summary")

    def universe(self, limit: Any | None = None, _raw: bool = False) -> Any:
        """两融标的名单

:returns: ARR · 两融标的行
        """
        kw: dict[str, Any] = {}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("margin.universe", **kw, _raw=_raw), _raw, surface="margin.universe")

class MetricNS(_Ns):
    """指标层（fund.indicators）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 指标代码带 _LAST 后缀 = 最新截面值；不带后缀 = 随最新财报期取值
    - 对**宏观码**（$CPI / $CCTD_SPOT / $*_PX_AGENCY 等）上一条的「随最新财报期」指的是 **标的的财报期**（如传 symbol=600519 则随其季报游标折算成月），不是宏观数据自身的 发布期；宏观最新期与序列请用 cli.macro.query / cli.macro.asof（详见 market.macro 域 notes「时点口径差异」）。两者可能不同期，宏观码走 indicator.get 时缺月返回 null
    - 指标层比率统一为小数（0.332=33.2%），金额统一为元（上游 cn 名偶带 "(%)"/"(亿)" 后缀， 是命名遗留、不代表数值口径）；业绩预告的同比/幅度字段 SDK 已换算为小数（disc.events 域）
    - 新旧会计准则适配在指标计算内部完成，输出口径已归一
    - 精选指标中声明 range 的代码由 SDK 在返回前做量级守护（违例抛 DataError）
    - units.yaml 台账登记的码（成交量族=手、宏观房地产=亿元、$ROC_TTM 族=百分数） 由 SDK 默认换算到基础单位；非登记且未精选的代码按上游原值返回。 原始口径逃生口：indicator.get/metrics(native=True)、cli.call(_units="native")
    - **港美估值码实测锚（2026-12-16，Client(market="hk"/"us")）**：估值倍数与分位 在港美**真实可用**——00700 PE=11.25/PB=2.19/PS=3.31/EV_EBITDA=11.50、 PE 10Y 分位 0.0106（历史低位）；00005 PE=9.73；AAPL PE=36.03/PB=42.48/ PCT_PE_10Y=0.885。与独立外部数据源对拍 00700 PE 差约 1%（换算时点正常差）， 值域与量级互证。派生指标由服务端内部保持币种一致（股价=交易币种、 利润=披露币种时已归一），勿在消费端对派生指标再换算；三市场披露/ 计量货币判别：**$CCY_FIN**（财报计量货币——CN/HK=CNY 存储口径 〔上游港股金额存储层已统一折算人民币〕、US=公司货币，2026-12-17 实测 600519=CNY/00700=CNY/AAPL=USD）。注意 $CCY 在港美戳的是**上市 货币**（00700=HKD）不可用作披露币种；CN 面三表另带逐期 currency/currencyName meta 行（read.xs 2026-12-17 透出）。 注意：$PS_TTM_LAST/$EV_EBITDA_LAST 精选组无 range（不守护），取数后 自行量级核对；$EV/$EV_EBITDA（无 _LAST）带 cn 门控，港美会话不可用。
    """

    def history(self, sym: str, codes: list, freq: str = 'annual', periods: int = 10, _raw: bool = False) -> Any:
        """指标多期序列（基本面深度指标通用底座）

:param sym: 标的裸码
:param codes: 指标码数组（$ 可省，1–40 个；码须在指标目录内且为个股 active 码）
:param freq: annual=年报轴 / quarter=季报累计披露值
:param periods: 期数：annual 1–16（缺省 10）/ quarter 1–28（缺省 12）

:returns: DataFrame 长表 · period/end_date/code/metric_value/units（period 升序；值为 nil 的期·码不出行）
        """
        kw: dict[str, Any] = {"sym": sym, "codes": codes}
        if freq is not None:
            kw["freq"] = freq
        if periods is not None:
            kw["periods"] = periods
        return _out(self._client.call("metric.history", **kw, _raw=_raw), _raw, surface="metric.history")

class MoneyflowNS(_Ns):
    """资金流向（market.moneyflow）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：仅 A 股（EOD 日频，不含停牌）——bars/last/live 的 symbol 为 6 位 A 股裸码
    - 日频为 EOD 落库；query_last_live 为外部公开源当日读数（HTTP，短 TTL；非盘中行情）
    - 非 Level2：为单子分级聚合口径，非逐笔委托
    - query_last 上游返回单条 MAP 而非数组，XS normalizer 只吃数组；命中 NotSupportedType:record 属上游返回形态问题，SDK 以 ServerError 透出且 不重试、不静默转空，需要数组口径请用 query_bars(limit=1) / query_valid(limit=1)
    - 单次行数上限 500（2026-11-24 起 store_limit 无条件拒绝超限请求；背景 11-16 limit=10000 全历史单笔 5.15M EC）——更长历史走 cli.moneyflow.bars(begin=, end=) 锚点分页（计费 ≈ 区间实际行数），不做服务端跨段拼接
    - 沪深港通每日资金流（moneyflow.hsgt，2014-11-17 起）：金额统一为元（百万元原值已 ×1e6）； 2024-08-19 起交易所停止披露北向每日净买入额、改披露北向每日成交总额（2024-08-16 为最后一日 净流入口径，2024-08-19 起 north_money/hgt/sgt 恒正且量级跳升至千亿元）；2016-12-05 前深股通未开通 对应字段为 nil（不补 0）
    - A 股大盘每日资金流（moneyflow.market，2026-06-29 起）：主力与四档单量净流入（元）及占比（小数）， 附沪深两市当日指数点位与涨跌幅（小数）
    """

    def query_bars(self, sym: str, limit: int = 20, _raw: bool = False) -> Any:
        """资金流向历史

:param sym: 6 位裸码
:param limit: 根数，默认 20；单次上限 500（超限服务端拒绝，长历史走 bars 区间分页）

:returns: ARR · 资金流行（date/net_mf/elg_net/lg_net/md_net/sm_net）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("moneyflow.query_bars", **kw, _raw=_raw), _raw, surface="moneyflow.query_bars")

    def query_bars_anchor(self, sym: str | None = None, limit: int | None = None, anchor_date: str | None = None, _raw: bool = False) -> Any:
        """锚点前资金流

:returns: ARR · 资金流行（字段与 query_bars 一致）
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if limit is not None:
            kw["limit"] = limit
        if anchor_date is not None:
            kw["anchor_date"] = anchor_date
        return _out(self._client.call("moneyflow.query_bars_anchor", **kw, _raw=_raw), _raw, surface="moneyflow.query_bars_anchor")

    def query_last(self, sym: str, _raw: bool = False) -> MoneyflowQuery_lastRow | dict[str, Any]:
        """最新资金流向

:returns: 资金流行 MAP 或 nil
        """
        return _out(self._client.call("moneyflow.query_last", sym=sym, _raw=_raw), _raw, surface="moneyflow.query_last")

    def query_last_live(self, sym: str, _raw: bool = False) -> MoneyflowQuery_last_liveRow | dict[str, Any]:
        """资金流当日读数（外部源）

:returns: MAP · 资金流快照
        """
        return _out(self._client.call("moneyflow.query_last_live", sym=sym, _raw=_raw), _raw, surface="moneyflow.query_last_live")

    def snapshot(self, sym: str, _raw: bool = False) -> MoneyflowSnapshotRow | dict[str, Any]:
        """资金流向快照（金额均为元；net_mv_ratio 为小数）

:returns: MAP · 快照
        """
        return _out(self._client.call("moneyflow.snapshot", sym=sym, _raw=_raw), _raw, surface="moneyflow.snapshot")

    def snapshot_net_mf(self, sym: str, _raw: bool = False) -> Any:
        """最新主力净流入

:returns: float · 主力净流入（元）
        """
        return _out(self._client.call("moneyflow.snapshot_net_mf", sym=sym, _raw=_raw), _raw, surface="moneyflow.snapshot_net_mf")

    def board(self, _raw: bool = False) -> Any:
        """全市场资金流快照（金额均为元；net_mv_ratio 为小数）

:returns: ARR · 资金流行（symbol/name/net_mf/net_mv_ratio/lg_net/elg_net/md_net/sm_net/industry，按主力净流入降序）
        """
        return _out(self._client.call("moneyflow.board", _raw=_raw), _raw, surface="moneyflow.board")

    def hsgt(self, begin: str = '', end: str = '', limit: int = 60, _raw: bool = False) -> Any:
        """沪深港通每日资金流（北向/南向）

:param begin: 开始日期 YYYY-MM-DD（可空）
:param end: 结束日期 YYYY-MM-DD（可空）
:param limit: 返回最近 N 个交易日（1–500，默认 60；Client 单次上限）

:returns: ARR · 沪深港通资金流行（date/hgt/sgt/north_money/ggt_ss/ggt_sz/south_money，额=元）
        """
        kw: dict[str, Any] = {}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("moneyflow.hsgt", **kw, _raw=_raw), _raw, surface="moneyflow.hsgt")

    def market(self, begin: str = '', end: str = '', limit: int = 60, _raw: bool = False) -> Any:
        """A 股大盘每日资金流（主力与四档单量）

:param begin: 开始日期 YYYY-MM-DD（可空）
:param end: 结束日期 YYYY-MM-DD（可空）
:param limit: 返回最近 N 个交易日（1–500，默认 60；Client 单次上限）

:returns: ARR · 大盘资金流行（额=元、率=小数、指数收盘=点）
        """
        kw: dict[str, Any] = {}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("moneyflow.market", **kw, _raw=_raw), _raw, surface="moneyflow.market")

class NoticeNS(_Ns):
    """公告（disc.notice）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - type_regex 按公告标题/类型正则过滤；market 缺省 cn，港股自动路由
    - 市场边界（2026-12-16 实测）：cn + hk。港股 00700 `notice.list` 返回真实行（title/pdf_url/url 齐全）； **美股无公告库**——`Client(market="us")` 下 `notice.list("AAPL")` 返回 0 行（非报错）。 美股申报信息走 `cli.intl.query_filings`（SEC 口径，非本域）。
    """

    def query_by_symbol(self, sym: str, window: str | None = None, type_regex: str | None = None, limit: int | None = None, market: str | None = None, _raw: bool = False) -> Any:
        """单票公告列表

:param sym: 6 位裸码（港股 5 位）
:param window: 时间窗
:param type_regex: 类型正则
:param limit: 根数，服务端缺省 500
:param market: 缺省按 sym 推断（6 位=cn / 5 位=hk）；显式传 cn/hk 覆盖，不支持的市场返空

:returns: ARR · 公告行（date/title/type/url/pdf_url）
        """
        kw: dict[str, Any] = {"sym": sym}
        if window is not None:
            kw["window"] = window
        if type_regex is not None:
            kw["type_regex"] = type_regex
        if limit is not None:
            kw["limit"] = limit
        if market is not None:
            kw["market"] = market
        return _out(self._client.call("notice.query_by_symbol", **kw, _raw=_raw), _raw, surface="notice.query_by_symbol")

    def query_recent(self, window: str | None = None, type_regex: str | None = None, limit: int | None = None, market: str | None = None, _raw: bool = False) -> Any:
        """近期公告（全市场）

:param market: 缺省 cn

:returns: ARR · 公告行（date/title/type/url/pdf_url）
        """
        kw: dict[str, Any] = {}
        if window is not None:
            kw["window"] = window
        if type_regex is not None:
            kw["type_regex"] = type_regex
        if limit is not None:
            kw["limit"] = limit
        if market is not None:
            kw["market"] = market
        return _out(self._client.call("notice.query_recent", **kw, _raw=_raw), _raw, surface="notice.query_recent")

    def query_by_category(self, category: str, window: str | None = None, limit: int | None = None, market: str | None = None, _raw: bool = False) -> Any:
        """按类别查公告

:param market: 缺省 cn；网关按标的注册表校验，港股显式传 hk（美股无公告库）

:returns: ARR · 公告行（date/title/type/url/pdf_url）
        """
        kw: dict[str, Any] = {"category": category}
        if window is not None:
            kw["window"] = window
        if limit is not None:
            kw["limit"] = limit
        if market is not None:
            kw["market"] = market
        return _out(self._client.call("notice.query_by_category", **kw, _raw=_raw), _raw, surface="notice.query_by_category")

    def query_major_events(self, sym: str, limit: int | None = None, _raw: bool = False) -> NoticeQuery_major_eventsRow | dict[str, Any]:
        """重大事件清单

:param sym: 6 位裸码
:param limit: 根数，缺省 200，1~500（服务端下推截断）

:returns: ARR · 重大事件行（date/major/event_type/specific_event_type/level1/level2/info_code）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("notice.query_major_events", **kw, _raw=_raw), _raw, surface="notice.query_major_events")

    def query_on_date(self, date: str, type_regex: str | None = None, limit: int | None = None, market: str | None = None, _raw: bool = False) -> Any:
        """指定日期公告

:param market: 缺省 cn；网关按标的注册表校验，港股显式传 hk（美股无公告库）

:returns: ARR · 公告行（date/title/type/url/pdf_url）
        """
        kw: dict[str, Any] = {"date": date}
        if type_regex is not None:
            kw["type_regex"] = type_regex
        if limit is not None:
            kw["limit"] = limit
        if market is not None:
            kw["market"] = market
        return _out(self._client.call("notice.query_on_date", **kw, _raw=_raw), _raw, surface="notice.query_on_date")

    def query_find(self, from_date: str, to_date: str, type_regex: str | None = None, stock_code: str | None = None, limit: int | None = None, market: str | None = None, _raw: bool = False) -> Any:
        """按日期区间查公告

:param market: 缺省 cn；网关按标的注册表校验，港股显式传 hk（美股无公告库）

:returns: ARR · 公告行（date/title/type/url/pdf_url）
        """
        kw: dict[str, Any] = {"from_date": from_date, "to_date": to_date}
        if type_regex is not None:
            kw["type_regex"] = type_regex
        if stock_code is not None:
            kw["stock_code"] = stock_code
        if limit is not None:
            kw["limit"] = limit
        if market is not None:
            kw["market"] = market
        return _out(self._client.call("notice.query_find", **kw, _raw=_raw), _raw, surface="notice.query_find")

    def signal_has_buyback(self, sym: str, window: str | None = None, _raw: bool = False) -> Any:
        """窗口内是否有回购公告

:returns: bool
        """
        kw: dict[str, Any] = {"sym": sym}
        if window is not None:
            kw["window"] = window
        return _out(self._client.call("notice.signal_has_buyback", **kw, _raw=_raw), _raw, surface="notice.signal_has_buyback")

    def signal_has_reduction(self, sym: str, window: str | None = None, _raw: bool = False) -> Any:
        """窗口内是否有减持公告

:returns: bool
        """
        kw: dict[str, Any] = {"sym": sym}
        if window is not None:
            kw["window"] = window
        return _out(self._client.call("notice.signal_has_reduction", **kw, _raw=_raw), _raw, surface="notice.signal_has_reduction")

    def signal_has_insider_buy(self, sym: str, window: str | None = None, _raw: bool = False) -> Any:
        """窗口内是否有增持公告

:returns: bool
        """
        kw: dict[str, Any] = {"sym": sym}
        if window is not None:
            kw["window"] = window
        return _out(self._client.call("notice.signal_has_insider_buy", **kw, _raw=_raw), _raw, surface="notice.signal_has_insider_buy")

    def signal_has_equity_incentive(self, sym: str, window: str | None = None, _raw: bool = False) -> Any:
        """窗口内是否有股权激励公告

:returns: bool
        """
        kw: dict[str, Any] = {"sym": sym}
        if window is not None:
            kw["window"] = window
        return _out(self._client.call("notice.signal_has_equity_incentive", **kw, _raw=_raw), _raw, surface="notice.signal_has_equity_incentive")

    def signal_evidence_rows(self, sym: str, type_regex: str, window: str | None = None, lim: int | None = None, _raw: bool = False) -> Any:
        """信号证据（原始公告行）

:returns: ARR · 公告行（键位同 notice.query_* 公告行合同）
        """
        kw: dict[str, Any] = {"sym": sym, "type_regex": type_regex}
        if window is not None:
            kw["window"] = window
        if lim is not None:
            kw["lim"] = lim
        return _out(self._client.call("notice.signal_evidence_rows", **kw, _raw=_raw), _raw, surface="notice.signal_evidence_rows")

    def signal_evidence_buyback(self, sym: str, window: str | None = None, lim: int | None = None, _raw: bool = False) -> Any:
        """回购证据（规范化行）

:param lim: 返回条数上限（默认 3）

:returns: ARR · 规范化证据行（按公告日倒序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if window is not None:
            kw["window"] = window
        if lim is not None:
            kw["lim"] = lim
        return _out(self._client.call("notice.signal_evidence_buyback", **kw, _raw=_raw), _raw, surface="notice.signal_evidence_buyback")

    def signal_evidence_reduction(self, sym: str, window: str | None = None, lim: int | None = None, _raw: bool = False) -> Any:
        """减持证据（规范化行）

:param lim: 返回条数上限（默认 3）

:returns: ARR · 规范化证据行（按公告日倒序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if window is not None:
            kw["window"] = window
        if lim is not None:
            kw["lim"] = lim
        return _out(self._client.call("notice.signal_evidence_reduction", **kw, _raw=_raw), _raw, surface="notice.signal_evidence_reduction")

    def signal_has(self, sym: str | None = None, type_regex: str | None = None, window: str | None = None, anchor_date: str | None = None, _raw: bool = False) -> Any:
        """窗口内是否匹配类型正则"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if type_regex is not None:
            kw["type_regex"] = type_regex
        if window is not None:
            kw["window"] = window
        if anchor_date is not None:
            kw["anchor_date"] = anchor_date
        return _out(self._client.call("notice.signal_has", **kw, _raw=_raw), _raw, surface="notice.signal_has")

    def signal_has_category(self, sym: str | None = None, category: str | None = None, window: str | None = None, _raw: bool = False) -> Any:
        """窗口内是否有指定类别"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if category is not None:
            kw["category"] = category
        if window is not None:
            kw["window"] = window
        return _out(self._client.call("notice.signal_has_category", **kw, _raw=_raw), _raw, surface="notice.signal_has_category")

    def signal_no_reduction(self, sym: str | None = None, window: str | None = None, _raw: bool = False) -> Any:
        """窗口内是否无减持"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if window is not None:
            kw["window"] = window
        return _out(self._client.call("notice.signal_no_reduction", **kw, _raw=_raw), _raw, surface="notice.signal_no_reduction")

    def signal_evidence(self, sym: str | None = None, type_regex: str | None = None, window: str | None = None, lim: int | None = None, _raw: bool = False) -> Any:
        """信号证据（规范化）"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if type_regex is not None:
            kw["type_regex"] = type_regex
        if window is not None:
            kw["window"] = window
        if lim is not None:
            kw["lim"] = lim
        return _out(self._client.call("notice.signal_evidence", **kw, _raw=_raw), _raw, surface="notice.signal_evidence")

    def query_symbols_on_date(self, date: str | None = None, type_regex: str | None = None, _raw: bool = False) -> Any:
        """指定日期出现公告的代码列表"""
        kw: dict[str, Any] = {}
        if date is not None:
            kw["date"] = date
        if type_regex is not None:
            kw["type_regex"] = type_regex
        return _out(self._client.call("notice.query_symbols_on_date", **kw, _raw=_raw), _raw, surface="notice.query_symbols_on_date")

    def query_stats_recent(self, window: str | None = None, _raw: bool = False) -> NoticeQuery_stats_recentRow | dict[str, Any]:
        """近期公告类别计数"""
        kw: dict[str, Any] = {}
        if window is not None:
            kw["window"] = window
        return _out(self._client.call("notice.query_stats_recent", **kw, _raw=_raw), _raw, surface="notice.query_stats_recent")

    def type_keys(self, _raw: bool = False) -> Any:
        """公告类目键列表

:returns: ARR · 类目键列表（reduction/insider_buy/buyback/equity_incentive/forecast/dividend/risk/mna/contract/pledge/issue/report/suspend/correct）
        """
        return _out(self._client.call("notice.type_keys", _raw=_raw), _raw, surface="notice.type_keys")

    def type_regex(self, key: str, _raw: bool = False) -> Any:
        """公告类目匹配正则

:param key: 类目键；未知键原样透传（可直接传自定义正则）

:returns: string · NOTICE_TYPE 匹配正则
        """
        return _out(self._client.call("notice.type_regex", key=key, _raw=_raw), _raw, surface="notice.type_regex")

    def query_build(self, from_date: str | None = None, to_date: str | None = None, type_regex: str | None = None, stock_code: str | None = None, _raw: bool = False) -> NoticeQuery_buildRow | dict[str, Any]:
        """构建公告 Mongo filter"""
        kw: dict[str, Any] = {}
        if from_date is not None:
            kw["from_date"] = from_date
        if to_date is not None:
            kw["to_date"] = to_date
        if type_regex is not None:
            kw["type_regex"] = type_regex
        if stock_code is not None:
            kw["stock_code"] = stock_code
        return _out(self._client.call("notice.query_build", **kw, _raw=_raw), _raw, surface="notice.query_build")

    def query_build_visible(self, from_date: str | None = None, to_date: str | None = None, type_regex: str | None = None, stock_code: str | None = None, _raw: bool = False) -> Any:
        """构建可见日公告 filter"""
        kw: dict[str, Any] = {}
        if from_date is not None:
            kw["from_date"] = from_date
        if to_date is not None:
            kw["to_date"] = to_date
        if type_regex is not None:
            kw["type_regex"] = type_regex
        if stock_code is not None:
            kw["stock_code"] = stock_code
        return _out(self._client.call("notice.query_build_visible", **kw, _raw=_raw), _raw, surface="notice.query_build_visible")

    def query_date_range(self, from_date: str | None = None, to_date: str | None = None, _raw: bool = False) -> Any:
        """日期区间条件"""
        kw: dict[str, Any] = {}
        if from_date is not None:
            kw["from_date"] = from_date
        if to_date is not None:
            kw["to_date"] = to_date
        return _out(self._client.call("notice.query_date_range", **kw, _raw=_raw), _raw, surface="notice.query_date_range")

    def query_ts_range(self, from_date: str | None = None, to_date: str | None = None, _raw: bool = False) -> Any:
        """入库时间区间条件"""
        kw: dict[str, Any] = {}
        if from_date is not None:
            kw["from_date"] = from_date
        if to_date is not None:
            kw["to_date"] = to_date
        return _out(self._client.call("notice.query_ts_range", **kw, _raw=_raw), _raw, surface="notice.query_ts_range")

    def read_text(self, sym: str, date: str, url: str | None = None, full: bool | None = None, _raw: bool = False) -> NoticeRead_textRow | dict[str, Any]:
        """公告正文读取（纯读，未就绪不入队）

:param sym: 6 位裸码/港股 5 位
:param date: YYYY-MM-DD；传 url 时可空串
:param url: PDF链接；空则由 sym+date 定位
:param full: false=前4000字预览，true=全量

:returns: MAP · 正文与状态
        """
        kw: dict[str, Any] = {"sym": sym, "date": date}
        if url is not None:
            kw["url"] = url
        if full is not None:
            kw["full"] = full
        return _out(self._client.call("notice.read_text", **kw, _raw=_raw), _raw, surface="notice.read_text")

    def window_error(self, window: str | None = None, _raw: bool = False) -> NoticeWindow_errorRow | dict[str, Any]:
        """公告窗口校验（合法返回 nil）

:param window: 窗口 7d/1m/1y 或纯天数（w=7 天，q=90 天）

:returns: MAP · 校验错误或 nil
        """
        kw: dict[str, Any] = {}
        if window is not None:
            kw["window"] = window
        return _out(self._client.call("notice.window_error", **kw, _raw=_raw), _raw, surface="notice.window_error")

class OptionNS(_Ns):
    """期权（deriv.option）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 起步范围=金融期权（ETF 期权+股指期权，三所）；商品期权登记不做（上游无参调用 会混入商品且单次 12,000 行帽截断——2026-11-29 探针，采集侧已分所三任务规避）
    - 主档为「曾存在」全集（含已摘牌合约，delist_date 预填到期日非摘牌标记）； 日快照增量 upsert 不删
    - 日行情 exchange 多值参数上游不支持 → 分所采集三任务；读面按合约码后缀路由 （.SH→SSE/.SZ→SZSE/.CFX→CFFEX）；标的所属所不能按代码后缀推断（CFFEX 指数 期权的标的是 .SH/.SZ 结尾），读面按 basic_u 前缀命中
    - 上游无合约调整事件字段（除权除息导致的合约调整）→ 读面不做调整推断，以交易所 公告为准；IV/希腊字母为派生层登记不做
    - T 型截面（chain）行情侧读 raw 一日档 memo 永久物化（历史日期键不可变）；主档 侧走按标的分档 V2 小文档——按合约分档文档 1.3 万行，raw 直读按行计费不可接受
    - 历史起点：SSE 2015-02-09、SZSE/CFFEX 2019-12-23（2026-11-29 实测）
    - 量=张（1 手=1 张）；amount 上游万元，清洗层 ×1e4（bars/chain 读面均为元）； 单位台账 units.yaml facades 显式豁免不换算
    """

    def contracts(self, underlying: str, date: str | None = None, _raw: bool = False) -> Any:
        """标的期权合约主档

:param underlying: 标的代码（可带 OP 前缀；必须带 .SH/.SZ 后缀，裸 6 位受控报错）；商品期权传含年月的 opt_code（OPA2211.DCE），只传品种返回空
:param date: 快照日 YYYY-MM-DD（缺省=最新）

:returns: ARR · 合约主档行
        """
        kw: dict[str, Any] = {"underlying": underlying}
        if date is not None:
            kw["date"] = date
        return _out(self._client.call("option.contracts", **kw, _raw=_raw), _raw, surface="option.contracts")

    def bars(self, contract: str, limit: int = 120, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """单合约期权日行情

:param contract: 合约码（.SH/.SZ/.CFX 后缀路由交易所）
:param limit: 最近 N 个交易日（上限 1000，超限受控报错）
:param begin: 起始日期（含，YYYY-MM-DD）；须与 end 成对，与 limit 互斥优先级：区间优先
:param end: 结束日期（含）；命中数 >MAX_BARS 受控报错，不静默截断

:returns: ARR · 日行情行（date 升序）
        """
        kw: dict[str, Any] = {"contract": contract}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("option.bars", **kw, _raw=_raw), _raw, surface="option.bars")

    def chain(self, underlying: str, date: str | None = None, limit: int = 200, _raw: bool = False) -> Any:
        """标的期权 T 型截面

:param underlying: 标的代码（可带 OP 前缀；必须带 .SH/.SZ 后缀）；商品期权传含年月的 opt_code（OPA2211.DCE），只传品种返回空
:param date: 交易日 YYYY-MM-DD（缺省=最新）
:param limit: 截前 N 行（行权价升序 + C/P 分组；上限 500 超限受控报错）

:returns: ARR · 截面行（主档字段 + 当日行情；行权价升序 C/P 分组）
        """
        kw: dict[str, Any] = {"underlying": underlying}
        if date is not None:
            kw["date"] = date
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("option.chain", **kw, _raw=_raw), _raw, surface="option.chain")

class Pdf_docNS(_Ns):
    """公告 PDF 全文（disc.pdf_doc）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 短文走 pdftotext 正文（read_text）；财报类走 report.md markdown 与经营评述 （read_markdown）；未就绪时 read_text 不入队（纯读）
    - submit/ensure 为写面（触发抓取任务，需 ops:pipeline 能力），默认 internal 不进公开门面； 无能力时 submit 返回 submit_unavailable 软失败
    - **kind 取值**（12 值，上游写入口径）：notice / short_notice / filing / prospectus / power / us_filing / finpdf_backup / dividend_calendar / dividend_notice / workout / postal_us / postal_jp。读侧原样下推、不做枚举校验，未知值返空而非报错；别名 （notice_short→short_notice、annual|half|q1|q3|ndbg|zqbg|yjdbg|sjdbg→filing、 power_price→power）须调用方自行归一——本层不做映射
    - **招股书检索路径**：`kind="prospectus"` 只命中正主招股说明书（600519 实测 1 行）； `title="招股"` 覆盖更广（实测 3 行）——**附录/附件类归 `kind=filing`**，只查 prospectus 会漏。两者并用才完整。**港美招股书库内无表**（采集任务不存在）， 传美股/港股码会返空——属采集缺口不是检索问题
    """

    def search(self, opts: dict | None = None, _raw: bool = False) -> Any:
        """PDF 文档检索

:param opts: {stock_code/symbol, title, announce_date_from/to, status, kind, limit, skip}；kind 取值见 notes（12 值，招股书用 prospectus）

:returns: ARR · 命中文档元数据行（不含正文；正文用 read_text/read_markdown）
        """
        kw: dict[str, Any] = {}
        if opts is not None:
            kw["opts"] = opts
        return _out(self._client.call("pdf_doc.search", **kw, _raw=_raw), _raw, surface="pdf_doc.search")

    def read_text(self, file_key: str, source_url: str | None = None, opts: dict | None = None, _raw: bool = False) -> Pdf_docRead_textRow | dict[str, Any]:
        """读 PDF 提取正文（opts: page/query/max_chars 片段寻址）

:param file_key: 文档键；与 source_url 至少给一个
:param source_url: 原文链接
:param opts: {page, query, max_chars} 片段寻址；给 page 时只回该页并附 page 字段

:returns: MAP · 正文与状态（片段寻址时附 page）
        """
        kw: dict[str, Any] = {"file_key": file_key}
        if source_url is not None:
            kw["source_url"] = source_url
        if opts is not None:
            kw["opts"] = opts
        return _out(self._client.call("pdf_doc.read_text", **kw, _raw=_raw), _raw, surface="pdf_doc.read_text")

    def read_markdown(self, file_key: str | None = None, source_url: str | None = None, stock_code: str | None = None, period: str | None = None, _raw: bool = False) -> Pdf_docRead_markdownRow | dict[str, Any]:
        """读财报 markdown/经营评述

:param file_key: 文档键；与 source_url/stock_code 至少给一个
:param source_url: 原文链接
:param stock_code: 6 位裸码（定期报告定位用）
:param period: 报告期；裸年份=年报档（YYYY-12-31），半年报/季报传完整日期（如 2026-06-30）

:returns: MAP · markdown 挂接或经营评述正文
        """
        kw: dict[str, Any] = {}
        if file_key is not None:
            kw["file_key"] = file_key
        if source_url is not None:
            kw["source_url"] = source_url
        if stock_code is not None:
            kw["stock_code"] = stock_code
        if period is not None:
            kw["period"] = period
        return _out(self._client.call("pdf_doc.read_markdown", **kw, _raw=_raw), _raw, surface="pdf_doc.read_markdown")

    def status(self, file_key: str, source_url: str | None = None, _raw: bool = False) -> Pdf_docStatusRow | dict[str, Any]:
        """PDF 文档状态

:param file_key: 文档键；与 source_url 至少给一个
:param source_url: 原文链接

:returns: MAP · 转换状态
        """
        kw: dict[str, Any] = {"file_key": file_key}
        if source_url is not None:
            kw["source_url"] = source_url
        return _out(self._client.call("pdf_doc.status", **kw, _raw=_raw), _raw, surface="pdf_doc.status")

    def find_by_url(self, url: str, _raw: bool = False) -> Pdf_docFind_by_urlRow | dict[str, Any]:
        """按原文链接定位文档

:returns: MAP · 原始文档行或 nil（字段同 find_by_key 原始文档行）
        """
        return _out(self._client.call("pdf_doc.find_by_url", url=url, _raw=_raw), _raw, surface="pdf_doc.find_by_url")

    def find_by_key(self, file_key: str, _raw: bool = False) -> Pdf_docFind_by_keyRow | dict[str, Any]:
        """按文档键定位文档

:returns: MAP · 原始文档行或 nil（2026-11-30 实拍键位）
        """
        return _out(self._client.call("pdf_doc.find_by_key", file_key=file_key, _raw=_raw), _raw, surface="pdf_doc.find_by_key")

class ReserveNS(_Ns):
    """宏观（market.macro）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：中国内地宏观口径
    - 汇率类指标码 $CR_HKD_LAST / $CR_USD_LAST 为月频（不是估值日即期）；日频/即期请用 cli.fx.rate / fx.history / fx.query_bars
    - 宏观数值为上游原生口径不做换算：$CPI 等价格指数=点（上年同期=100，实测 100.9）， $GDP/$M2 等流量存量=元（asof 实测 $GDP 107107120000000 ≈ 107.1 万亿元）；使用时 按指标含义解读，勿套用全库小数比率口径
    - bond_curve 返回小数口径收益率（10年 0.0168 = 1.68%，2026-11 实测）；曲线名/期限 须与服务端披露名一致
    - query.series 按期**升序**（旧→新，最新在末行，as_of=series[-1].sas）；服务端 spots 原始返回为降序（新→旧），SDK 已统一翻转为升序，调用方取最新点用 iloc[-1]。 期点格式如 "2026:M09"/"2026:Q3"；指标码大小写与 $ 前缀可省（"cpi" 等价 "$CPI"）
    - 行业情报按披露名单精确匹配取值（厂商「比亚迪汽车」、品牌「小米」），当期无行/ 名单不含该名返回 nil（实测 nev_weekly/avc/chinaiol 部分名单在库为空即返回 nil）； share/rank 为披露原值（小米 share=11、rank=4）
    - nev_weekly/phone_share 源已停发（分别自 2025-09 / 2026-09 起，采集任务暂停）： 接口返回的是停发前最后值而非当期，调用方勿当作实时数据使用； nev_monthly/avc_monthly/chinaiol_monthly 采集正常持续更新
    - 指标码层等价物：cli.indicator.get(sym, "$CPI") 与 macro.asof **同源**（两者都走 store.latest 语义：取该 store 最新落库期；指标码层另过单位换算管线，本域返回上游 原值）
    - **时点口径差异（重要）**：cli.indicator.get 对宏观码的「当期」由**标的财报游标** 决定（游标降粒度到月后精确命中，缺该月文档即返回 null），与宏观数据自身发布期 无关；macro.query 的 latest 是**该 store 最新落库期**（缺期自动回溯到更早一期）。 因此同一码两者可能不同期甚至一个 null 一个有值（2026-12-18 实测：河北 $HE_PX_AGENCY indicator.get=null / macro.query=2026-M08；广东 $GD_PX_AGENCY 505.8 / 489.6）。**宏观时序与最新期请统一用 macro.query / macro.asof**； indicator.get 仅适合「随标的财报期对齐」的横向比较
    - 官方储备（reserve.*）：forex/gold 有数据、sdr/total 上游无生产者（reserve.list 以 available=false 如实标注）；返回美元数值（实测 forex=3.405e12=3.4 万亿美元、 gold=3.064e11=3064 亿美元），不是亿元也不是亿美元——上游 Base=亿美元×1e8， 展示层 /1e8 还原成亿美元；黄金为美元市值口径（非吨数/盎司）
    - 储备数据来自已停摆的采集链，末值可能滞后（实测 forex/gold 最新期 2026-10）； reserve.asof/query 返回真实期次，调用方自行判断新鲜度，勿假定当月
    - 全球财经日历（macro.calendar）：覆盖 77 个国家/地区的经济数据公布（economic）、 重大财经事件（event）、交易所休市安排（holiday）与专题会议（meet）；importance=1/2/3 （一般/重要/极重要）；经济数据 actual/forecast/previous 保留原披露口径并配 unit 列 自说明，未公布或缺失字段返回 nil（不补 0）
    """

    def list(self, _raw: bool = False) -> Any:
        """储备项清单

:returns: ARR · 储备项（kind/label/available/date/value/unit；缺生产者项 available=false）
        """
        return _out(self._client.call("reserve.list", _raw=_raw), _raw, surface="reserve.list")

    def query(self, kind: str, n: int = 12, _raw: bool = False) -> Any:
        """储备时序

:param kind: 储备项（forex=国家外汇储备 / gold=黄金储备）
:param n: 期数（1..48，月频）

:returns: ARR · 储备时序（date 升序 YYYY-MM；date/kind/value）
        """
        kw: dict[str, Any] = {"kind": kind}
        if n is not None:
            kw["n"] = n
        return _out(self._client.call("reserve.query", **kw, _raw=_raw), _raw, surface="reserve.query")

    def asof(self, kind: str, _raw: bool = False) -> ReserveAsofRow | dict[str, Any]:
        """储备最新值

:param kind: 储备项（forex / gold；sdr 无数据返回 nil）

:returns: MAP · 储备快照（kind/date/value/unit；无数据返回 nil）
        """
        return _out(self._client.call("reserve.asof", kind=kind, _raw=_raw), _raw, surface="reserve.asof")

class RptdomNS(_Ns):
    """财务报表（fund.statements）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 域级 markets 含三市场组合面 cli.statements 认证三表（cn/hk/us）；本域 functions 仅 rptdom.* 提取域（cn）——组合面覆盖见 cli.statements（不属本域目录函数）
    - domain 取值 fin.balance_sheet / fin.income_statement / fin.cashflow_statement
    - opts.scope = 合并(默认) | 母公司；opts.n 期数（默认 5，年报降序）；opts.years 年份数组（如 [2024,2023]）
    - 新旧会计准则口径适配在平台内部层完成，本域输出已归一
    - 可见性（2026-12-09 起）：rptdom.* 为公开目录面（cli.rptdom.* 属性直达、 cat.search/docs 收录）；提取域口径与 cli.statements 认证三表口径分离， 深研/as-reported 场景用本域，认证合并口径用 cli.statements
    - 可用性注记：目录函数族面向平台内部页面（平台内部宽表 LIST 投影，合并/母公司 口径与溯源列）；SDK 对外报表（cli.statements 三加一）读取全市场宽表 fin_income / fin_balance / fin_cashflow / fin_indicator（季度粒度、平台 报告币种、列名=披露科目原文；港股金额已由上游折算，非披露原币）， 经平台 sys/statements 封装读取，不经本目录函数
    - 科目口径治理：三面键名（composite 宽表 camelCase / rptdom snake_case / 树视图+附注 UPPER 码族）的映射与单位分类统一登记在 _catalog/statements_fields.yaml（科目注册表），治理契约见 docs/STATEMENTS_GOVERNANCE.md；composite 行键本身不翻译，映射由消费侧 按注册表负责
    - **币种与公告日 meta 行（2026-12-17 起，CN 面）**：read.xs 透视透出 currency（ISO，实测 CNY）/ currencyName（人民币）/ noticeDate（公告日， 值形 2025-04-03 00:00:00，取前 10 位）四类 meta 行——PIT 公告锚与币种 判别直接可读，中文名由注册表映射（statements_fields.yaml currency_* / notice_date_* / update_date_* 条目）。**HK/US 面口径**：港美源 fin 文档 不带币种/公告日键，meta 行由 read.xs 脚本层合成（2026-12-18 起）—— currency 按 **$CCY_FIN** 权威口径（HK=CNY 存储层已折算、US=公司货币， 实测 00700=CNY / AAPL=USD）；noticeDate HK join 披露库 caibao.LIST、 US join SEC 申报 file_date（EDGAR 覆盖自 2016-12-20 起，更早期次诚实 缺行；重申报人受 SEC submissions.recent[] 窗口截断，较早年份可能缺行）； updateDate 港美无等价源维持 CN-only。合成前的 $CCY（kf 文档 元数据）在港美戳的是**上市货币**（00700=HKD）勿混淆。SDK 全程零换算 （fx.rate/fx.history 归消费端）
    """

    def statement(self, sym: str, domain: str, opts: dict | None = None, _raw: bool = False) -> Any:
        """提取口径：科目×期次透视（非认证三大报表）

:param sym: 6 位裸码
:param domain: 报表域全名（非 income/balance 短名；对应 fin.balance_sheet/fin.income_statement/fin.cashflow_statement）
:param opts: {scope: 合并|母公司(默认合并), n: 期数(默认5), years: 年份数组, sampling: Q1|Q2|Q3|Q4（定向取某采样档；要枚举全部可用档用 statement_periods）}

:returns: ARR · 科目行（科目代码/中文名×期次列）
        """
        kw: dict[str, Any] = {"sym": sym, "domain": domain}
        if opts is not None:
            kw["opts"] = opts
        return _out(self._client.call("rptdom.statement", **kw, _raw=_raw), _raw, surface="rptdom.statement")

    def statement_years(self, sym: str, domain: str, _raw: bool = False) -> Any:
        """报表可用年报（Q4 档，降序）

:param domain: 报表域全名（非 income/balance 短名）

:returns: ARR · 年份
        """
        return _out(self._client.call("rptdom.statement_years", sym=sym, domain=domain, _raw=_raw), _raw, surface="rptdom.statement_years")

    def statement_periods(self, sym: str, domain: str, _raw: bool = False) -> Any:
        """报表可用期间全集（SAS 串含采样后缀，新→旧）

:param domain: 财报域全名（如 fin.balance_sheet / fin.income_statement；深研域见 ops_index）

:returns: ARR · 期档串（如 "2026:Q1" / "2025:Q4" / "2024"，含半年报与季报采样后缀）
        """
        return _out(self._client.call("rptdom.statement_periods", sym=sym, domain=domain, _raw=_raw), _raw, surface="rptdom.statement_periods")

    def statement_compare(self, sym: str, domain: str, opts: dict | None = None, _raw: bool = False) -> Any:
        """合并 vs 母公司报表比较

:param domain: 报表域全名（非 income/balance 短名）
:param opts: 同 statement（差额/差额占比%为派生计算）

:returns: ARR · 科目行 + 合并/母公司/差额/差额占比
        """
        kw: dict[str, Any] = {"sym": sym, "domain": domain}
        if opts is not None:
            kw["opts"] = opts
        return _out(self._client.call("rptdom.statement_compare", **kw, _raw=_raw), _raw, surface="rptdom.statement_compare")

    def statement_tree(self, sym: str, domain: str, opts: dict | None = None, _raw: bool = False) -> Any:
        """提取口径：目录树视图（树序 + 比率/占比行；非认证三大报表）

:param domain: 报表域全名（非 income/balance 短名）
:param opts: 同 statement

:returns: ARR · 树序科目行；含派生比率行（LD/IBD_RATE/GM 等 pct 行）
        """
        kw: dict[str, Any] = {"sym": sym, "domain": domain}
        if opts is not None:
            kw["opts"] = opts
        return _out(self._client.call("rptdom.statement_tree", **kw, _raw=_raw), _raw, surface="rptdom.statement_tree")

    def statement_audit(self, sym: str, _raw: bool = False) -> Any:
        """审计意见（Q4 年轴）

:returns: MAP · {年份: 审计意见}
        """
        return _out(self._client.call("rptdom.statement_audit", sym=sym, _raw=_raw), _raw, surface="rptdom.statement_audit")

    def note_index(self, sym: str, _raw: bool = False) -> Any:
        """附注角标（提取原文口径）

:param sym: 6 位裸码（附注提取库仅覆盖 A 股）

:returns: MAP · {科目目录码: {cn, periods[报告期降序]}}（各提取车道并集）
        """
        return _out(self._client.call("rptdom.note_index", sym=sym, _raw=_raw), _raw, surface="rptdom.note_index")

    def notes_for(self, sym: str, code: str, period: str, _raw: bool = False) -> Any:
        """附注明细（提取原文卡）

:param sym: 6 位裸码
:param code: 科目目录码（如 MFNS/IO/PPE，53 码见附注目录；不认中文名——中文名匹配走 cli.statements.notes 组合面）
:param period: 报告期 YYYY-MM-DD（年报/半年报档）

:returns: MAP · {code, cn, period, source 车道, sections[附注卡]}
        """
        return _out(self._client.call("rptdom.notes_for", sym=sym, code=code, period=period, _raw=_raw), _raw, surface="rptdom.notes_for")

    def note_stmt_values(self, sym: str, period: str, _raw: bool = False) -> Any:
        """报表行值（提取车道重建，非认证三表）

:param sym: 6 位裸码
:param period: 报告期 YYYY-MM-DD（年报档）

:returns: MAP · 财报口径报表行值（合并口径）
        """
        return _out(self._client.call("rptdom.note_stmt_values", sym=sym, period=period, _raw=_raw), _raw, surface="rptdom.note_stmt_values")

    def ops_index(self, _raw: bool = False) -> Any:
        """经营域目录（年报经营数据入册面）

:returns: ARR · {id, cn, cols:[{k, cn, unit?}]}（每域一条）
        """
        return _out(self._client.call("rptdom.ops_index", _raw=_raw), _raw, surface="rptdom.ops_index")

    def ops(self, sym: str, domain: str, opts: dict | None = None, _raw: bool = False) -> Any:
        """经营域二维表卡（年报经营数据直出：产销/产能/储量/采购/客户等）

:param sym: 6 位裸码（A 股年报经营数据提取库）
:param domain: 域名（本域目录函数枚举；如 ops.production_sales / ops.reserves / ops.procurement_structure / notes.top5_customers——仅白名单域，fin.* 与未知域拒绝）
:param opts: {years: [2024,2023] 年份过滤；scope: "母公司"（缺省=全部口径行，行自带 entity_scope 列）；limit: 行数上限（默认 200）}

:returns: MAP · {sym, domain, cn, periods, columns, rows}
        """
        kw: dict[str, Any] = {"sym": sym, "domain": domain}
        if opts is not None:
            kw["opts"] = opts
        return _out(self._client.call("rptdom.ops", **kw, _raw=_raw), _raw, surface="rptdom.ops")

    def coverage(self, sym: str, _raw: bool = False) -> Any:
        """单票数据覆盖体检（26 域×期次：先体检后点查）

:param sym: 6 位裸码（A 股年报经营数据提取库）

:returns: MAP · {sym, domains, has_data_count}
        """
        return _out(self._client.call("rptdom.coverage", sym=sym, _raw=_raw), _raw, surface="rptdom.coverage")

class SegmentsNS(_Ns):
    """经营分部（fund.segments）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：仅 A 股（定期报告分部披露）
    - query_products/query_business 于 4.25.0 移除、query_region/query_income 于 4.29.0 移除（重叠收缩，COMPATIBILITY §3.5）：script 侧同名函数保留（snapshot 内部后端）；单期截面用 history(dim, n=1, sampling="quarter")；主营标签块与 境内外聚合仍可从 snapshot 取
    - 行结构 {name, tr, tr_text, cost, margin, ratio}；margin = (tr - cost) / tr（小数）， cost 缺失时为 nil；ratio 仅 income 维填充占比、其余维为 0 占位
    - 各维可用报告期不同（coverage/list_sas 可查）；products 维在部分公司为空
    - 多期序列用 history（business/products/region 三维，按报告期出行、带 period/end_date/ report_type/source 判别列）；单期截面用 history(dim, n=1, sampling="quarter")。 income 维无历史（symbol 快照），标签行仅 snapshot 承载
    - cost 可为负：分部间抵销/内部交易抵消是真实披露口径（2026-12-08 实测 601398 region -2,200 万、600028 products -1.37 万亿），ranges 下限 -1e13
    - margin=(tr-cost)/tr 在 cost 为负时可>1（601398 region 实测 1.3377）， 用 [-10,10] 宽界：负 cost 合法可>1（601398 实测 1.3377），但百分数混入（92.28）仍被拦
    - ratio=tr/当期有效行合计，含负值行（抵销）时分母可小于单行 tr → ratio>1 （600585 region 实测 1.2775）；history 维给 [-10,10] 宽松界（实测最大 1.2775），仍可拦百分数混入（如 127.75）
    - 脚本原生输出即基础单位（元/小数），SDK 不做换算，仅做量级守护
    """

    def snapshot(self, sym: str, opts: dict | None = None, _raw: bool = False) -> SegmentsSnapshotRow | dict[str, Any]:
        """经营分部截面快照

:param opts: {source: clean|raw}

:returns: MAP · 快照 {overview, income, region, product, business, coverage}
        """
        kw: dict[str, Any] = {"sym": sym}
        if opts is not None:
            kw["opts"] = opts
        return _out(self._client.call("segments.snapshot", **kw, _raw=_raw), _raw, surface="segments.snapshot")

    def collection(self, sym: str, opts: dict | None = None, _raw: bool = False) -> SegmentsCollectionRow | dict[str, Any]:
        """经营分部两源合集

:param opts: {limit: clean 每维截断（默认 8 上限 30）, years: rptdom 多期年份 ARR（缺省最新一期）}

:returns: MAP · {symbol, rows, sources, completeness, note}
        """
        kw: dict[str, Any] = {"sym": sym}
        if opts is not None:
            kw["opts"] = opts
        return _out(self._client.call("segments.collection", **kw, _raw=_raw), _raw, surface="segments.collection")

    def coverage(self, sym: str, _raw: bool = False) -> SegmentsCoverageRow | dict[str, Any]:
        """分部披露覆盖度

:returns: MAP · 覆盖度预检（8 键：symbol/四维 has_* 布尔 + 清洗口径期次锚）
        """
        return _out(self._client.call("segments.coverage", sym=sym, _raw=_raw), _raw, surface="segments.coverage")

    def list_sas(self, sym: str, _raw: bool = False) -> SegmentsList_sasRow | dict[str, Any]:
        """可用报告期

:returns: MAP · {clean_last, clean_last_q4} 清洗口径锚点报告期
        """
        return _out(self._client.call("segments.list_sas", sym=sym, _raw=_raw), _raw, surface="segments.list_sas")

    def history(self, sym: str, dim: str = 'business', n: int = 11, years: list | None = None, sampling: str = 'annual', limit: int = 200, _raw: bool = False) -> Any:
        """分部多期序列

:param sym: 6 位裸码
:param dim: 维度：business 业务线 / products 分产品 / region 分地区（per_stock 明细）
:param n: 最近 N 期（1–28；years 显式时忽略）
:param years: 显式年份列表（如 [2023, 2024, 2025]），给定时忽略 n
:param sampling: annual 仅年报（Q4）/ quarter 全部采样点
:param limit: 每期行数帽（1–2000；按期截断，不撕裂业务块）

:returns: ARR · 分部多期行（period 升序、期内收入降序；nil 不出行、不补 0）
        """
        kw: dict[str, Any] = {"sym": sym}
        if dim is not None:
            kw["dim"] = dim
        if n is not None:
            kw["n"] = n
        if years is not None:
            kw["years"] = years
        if sampling is not None:
            kw["sampling"] = sampling
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("segments.history", **kw, _raw=_raw), _raw, surface="segments.history")

class SpotNS(_Ns):
    """商品现期表（commodity.spot）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 量纲（WP0 110/110 实证）：SPOT_PX=页面原值不换算（单位随品种——玻璃 元/㎡、 鸡蛋 元/斤 等），DIFF=已按品种系数换算为期货可比口径（换算后现货−合约价； 玻璃 12.25×80−871=109、鸡蛋 7.72×500−3468=392、生猪 9.73×1000−9155=575 实证）， DIFF_PCT=DIFF/(px+DIFF)×100（分母=换算后现货 非 SPOT_PX）——跨品种比价前先统一 单位口径（按品种系数换算挂账后置清洗层）
    - 覆盖：2013-01-04 起（源 2011-2012 无档如实）；非交易日/源缺日（已知 2018-09-12） 无档自然跳过；品种 roster 随源变化（现 55：铜/螺纹钢/…/碳酸锂/多晶硅/氢氧化锂）， 不冻结——varieties() 实时返回
    - T+0：当日页 16:30 挂网，日更 19:05 拾取；档级新鲜度入 STATS_CHECKS（桶级 date， staleness 10d 容长假）
    - 读面 raw 直读；控制档 _control 只放回补水位，按 (stock_code,bucket) 点查天然隔离
    """

    def daily(self, day: str, _raw: bool = False) -> Any:
        """大宗商品现期表单日快照

:param day: 交易日 YYYY-MM-DD（桶日；非交易日/源缺日 → 空数组）

:returns: ARR · 现期表行（品种序=源页原序）
        """
        return _out(self._client.call("spot.daily", day=day, _raw=_raw), _raw, surface="spot.daily")

    def latest(self, _raw: bool = False) -> Any:
        """大宗商品现期表最新交易日快照

:returns: ARR · 现期表行（品种序=源页原序）
        """
        return _out(self._client.call("spot.latest", _raw=_raw), _raw, surface="spot.latest")

    def varieties(self, _raw: bool = False) -> Any:
        """现期表品种目录

:returns: ARR · 目录条目
        """
        return _out(self._client.call("spot.varieties", _raw=_raw), _raw, surface="spot.varieties")

    def series(self, name: str, begin: str = '', end: str = '', limit: int = 500, _raw: bool = False) -> Any:
        """单品种现期表日序列

:param name: 品种名（精确匹配 VAR_NAME；spot.varieties() 查目录）
:param begin: 开始日期 YYYY-MM-DD（含）
:param end: 结束日期 YYYY-MM-DD（含）
:param limit: 返回最近 N 行（date 升序尾截；缺省 500，上限受 Client max_limit）

:returns: ARR · 现期表行（date 升序、行内 name 全等请求品种）
        """
        kw: dict[str, Any] = {"name": name}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("spot.series", **kw, _raw=_raw), _raw, surface="spot.series")

class StocksNS(_Ns):
    """证券与行业基础（market.stocks）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 全表单次返回（cn≈5.7k / hk≈2.8k / us≈5.3k 行），排序不保证；SDK 侧可自行排序过滤
    - cn/hk universe 随上游每日刷新；us universe 为手动 DAG 刷新，新上市/退市有滞后
    - 上游 usall 含空 symbol 占位行，域库侧已剔除（us 5560→5337）；返回行数恒等有效标的数
    - 美股行业目录为 yahoo 三级分类（2026-12-02 实测：167 节点，L1=Y01..Y11 共 11 个），industry_list/industry_members 可用；行业键用裸码 Y01/Y0101/Y010102 或带前缀 industry.Y01（standard=yahoo，与 cn 的 sw2021 / hk 的 hsi 区分）
    - exchange 为小写交易所简称（sz/sh/bj/hk…），部分档案缺失为空串
    - ST/停复牌史为 A 股专项：停复牌按交易日、简称变更按生效日；无上市/退市日期源，时间轴不含上市事件
    """

    def query_list(self, _raw: bool = False) -> Any:
        """全市场证券列表

:returns: ARR · 全市场证券行（cn≈5.7k / hk≈2.8k / us≈5.3k；排序不保证）
        """
        return _out(self._client.call("stocks.query_list", _raw=_raw), _raw, surface="stocks.query_list")

    def industry_list(self, level: int | None = None, _raw: bool = False) -> Any:
        """行业目录

:param level: 行业层级（按树层级过滤）
        """
        kw: dict[str, Any] = {}
        if level is not None:
            kw["level"] = level
        return _out(self._client.call("stocks.industry_list", **kw, _raw=_raw), _raw, surface="stocks.industry_list")

    def industry_members(self, ind: str | None = None, _raw: bool = False) -> Any:
        """行业成分股

:returns: ARR · 行业成分股行（2026-11-30 实拍键位）
        """
        kw: dict[str, Any] = {}
        if ind is not None:
            kw["ind"] = ind
        return _out(self._client.call("stocks.industry_members", **kw, _raw=_raw), _raw, surface="stocks.industry_members")

    def limit_prices(self, _raw: bool = False) -> Any:
        """全市场涨跌停价（当日快照）

:returns: ARR · 涨跌停价行（非停牌全市场，按代码升序）
        """
        return _out(self._client.call("stocks.limit_prices", _raw=_raw), _raw, surface="stocks.limit_prices")

    def limit_price(self, sym: str, _raw: bool = False) -> StocksLimit_priceRow | dict[str, Any]:
        """单票涨跌停价（当日快照）

:param sym: 6 位裸码或带 .SH/.SZ/.BJ 后缀

:returns: MAP · 涨跌停价行（字段同 stocks.limit_prices；未收录/停牌返回 nil）
        """
        return _out(self._client.call("stocks.limit_price", sym=sym, _raw=_raw), _raw, surface="stocks.limit_price")

    def suspend_history(self, sym: str, begin: str = '', end: str = '', _raw: bool = False) -> Any:
        """单票停复牌事件

:param sym: 6 位裸码或带 .SH/.SZ/.BJ 后缀
:param begin: 起始日 YYYY-MM-DD（空=不限）
:param end: 结束日 YYYY-MM-DD（空=不限）

:returns: ARR · 停复牌事件行（date 升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("stocks.suspend_history", **kw, _raw=_raw), _raw, surface="stocks.suspend_history")

    def name_history(self, sym: str, _raw: bool = False) -> Any:
        """单票简称变更史

:param sym: 6 位裸码或带 .SH/.SZ/.BJ 后缀

:returns: ARR · 简称段行（按生效日升序）
        """
        return _out(self._client.call("stocks.name_history", sym=sym, _raw=_raw), _raw, surface="stocks.name_history")

    def lifecycle(self, sym: str, _raw: bool = False) -> Any:
        """单票 ST/停复牌变动时间轴

:param sym: 6 位裸码或带 .SH/.SZ/.BJ 后缀

:returns: ARR · 时间轴事件行（date 升序）
        """
        return _out(self._client.call("stocks.lifecycle", sym=sym, _raw=_raw), _raw, surface="stocks.lifecycle")

class SurveyNS(_Ns):
    """机构调研（disc.survey）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 口径：统计表 RPT_ORG_SURVEYNEW 行 = 调研活动 × 接待对象（RECEIVE_OBJECT）拆行； SUM=该活动接待机构数量，同一活动多行重复同一数值——禁逐行相加（活动级聚合 用 survey.stat_events）
    - 两表不可混算：统计表 SUM=活动机构数（活动×对象拆行）；明细表行=参与机构记录 带全文（同活动拆行 CONTENT 逐行重复，2026-12-17 实档复核 000002 2026-03 六机构 6 行 distinct_CONTENT=1）——活动级消费明细表用 survey.detail_events
    - 窗口：统计表上游滚动窗口 <14 个月（2026-12-15 实况 4,718 票档；2025-10 前统计 为空）；明细表窗口 ~13 个月日更必跑（断流超窗永久丢数）；超窗历史走公告线兜底
    - 读面 raw 直读；控制档 stock_code=_control 只放回补状态，按票精确点查天然隔离
    - 明细行 URL=AN 公告号 100%（一公告=一活动），勾稽公告线经 cn_all_stock_notice CODE 点查→PDF_URL→document plane（涓流「最新 300 饥饿」缺口见 airflow docs/operations/t1-notice-wp0.md §5）
    """

    def stats(self, sym: str, limit: int = 200, begin: str = '', end: str = '', _raw: bool = False) -> Any:
        """单票机构调研统计明细（活动×接待对象）

:param sym: 6 位 A 股代码（也收带市场/交易所后缀写法）
:param limit: 返回最近 N 行（默认 200，上限 1000）
:param begin: 开始日期 YYYY-MM-DD（按接待日期，含）
:param end: 结束日期 YYYY-MM-DD（按接待日期，含）

:returns: ARR · 调研统计行（日期升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("survey.stats", **kw, _raw=_raw), _raw, surface="survey.stats")

    def stat_events(self, sym: str, limit: int = 200, begin: str = '', end: str = '', _raw: bool = False) -> Any:
        """单票机构调研活动（按活动聚合）

:param sym: 6 位 A 股代码（也收带市场/交易所后缀写法）
:param limit: 返回最近 N 个活动（默认 200，上限 1000）
:param begin: 开始日期 YYYY-MM-DD（按接待日期，含）
:param end: 结束日期 YYYY-MM-DD（按接待日期，含）

:returns: ARR · 调研活动行（日期升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("survey.stat_events", **kw, _raw=_raw), _raw, surface="survey.stat_events")

    def detail(self, sym: str, limit: int = 50, begin: str = '', end: str = '', _raw: bool = False) -> Any:
        """单票调研明细行（CONTENT 问答全文+名单+公告号）

:param sym: 6 位 A 股代码（也收带市场/交易所后缀写法）
:param limit: 返回最近 N 行（默认 50，上限 500；行带全文较重）
:param begin: 开始日期 YYYY-MM-DD（按接待日期，含）
:param end: 结束日期 YYYY-MM-DD（按接待日期，含）

:returns: ARR · 调研明细行（接待日期升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("survey.detail", **kw, _raw=_raw), _raw, surface="survey.detail")

    def detail_events(self, sym: str, limit: int = 200, begin: str = '', end: str = '', _raw: bool = False) -> Any:
        """单票调研活动目录（按活动聚合，无正文）

:param sym: 6 位 A 股代码（也收带市场/交易所后缀写法）
:param limit: 返回最近 N 个活动（默认 200，上限 1000）
:param begin: 开始日期 YYYY-MM-DD（按接待日期，含）
:param end: 结束日期 YYYY-MM-DD（按接待日期，含）

:returns: ARR · 调研活动行（接待日期升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("survey.detail_events", **kw, _raw=_raw), _raw, surface="survey.detail_events")

class SwNS(_Ns):
    """行业比较（market.industry）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 成员面解析：sym 缺省用会话标的；industry 节点码优先（裸 S 码或 industry. 前缀均可， 用 stocks.industry_list 查节点码）；成员=当前截面，含 B 股
    - 估值快照由平台 cron 每工作日 09:35/16:35 写暖（TTL 96h），冷算禁用（单次 14 万+ EC）；缓存未命中受控报错而非降级冷算
    - 白酒竞争坐标视图不提供：上游为硬编码 3 家公司的行业特定对比，无通用化价值（宁缺毋滥）
    """

    def valuation(self, level: int = 2, _raw: bool = False) -> Any:
        """行业估值比较快照（申万兄弟行业）

:param level: 申万层级：1=一级 31 行 / 2=二级 134 行 / 3=三级 346 行

:returns: ARR · 行业估值比较行（上游快照 v2 原形，行=申万行业）
        """
        kw: dict[str, Any] = {}
        if level is not None:
            kw["level"] = level
        return _out(self._client.call("sw.valuation", **kw, _raw=_raw), _raw, surface="sw.valuation")

    def share(self, sym: str | None = None, node: str | None = None, _raw: bool = False) -> Any:
        """行业内占比分析

:param sym: 个股裸码（取其所属申万三级行业；缺省用会话标的；node 传入时忽略）
:param node: 行业节点码（裸 S 码或 industry. 前缀，如 S3300；优先于 sym）

:returns: ARR · 成员占比行（成员自然序）
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if node is not None:
            kw["node"] = node
        return _out(self._client.call("sw.share", **kw, _raw=_raw), _raw, surface="sw.share")

    def returns(self, sym: str | None = None, node: str | None = None, _raw: bool = False) -> Any:
        """行业内收益率比较

:param sym: 个股裸码（取其所属申万三级行业；缺省用会话标的；node 传入时忽略）
:param node: 行业节点码（裸 S 码或 industry. 前缀；优先于 sym）

:returns: ARR · 成员质量行（成员自然序）
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if node is not None:
            kw["node"] = node
        return _out(self._client.call("sw.returns", **kw, _raw=_raw), _raw, surface="sw.returns")

    def efficiency(self, sym: str | None = None, node: str | None = None, _raw: bool = False) -> Any:
        """行业内人效比较

:param sym: 个股裸码（取其所属申万三级行业；缺省用会话标的；node 传入时忽略）
:param node: 行业节点码（裸 S 码或 industry. 前缀；优先于 sym）

:returns: ARR · 成员人效行（成员自然序）
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if node is not None:
            kw["node"] = node
        return _out(self._client.call("sw.efficiency", **kw, _raw=_raw), _raw, surface="sw.efficiency")

    def dividend(self, sym: str | None = None, node: str | None = None, _raw: bool = False) -> Any:
        """行业内股息比较

:param sym: 个股裸码（取其所属申万三级行业；缺省用会话标的；node 传入时忽略）
:param node: 行业节点码（裸 S 码或 industry. 前缀；优先于 sym）

:returns: ARR · 成员股息行（成员自然序）
        """
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        if node is not None:
            kw["node"] = node
        return _out(self._client.call("sw.dividend", **kw, _raw=_raw), _raw, surface="sw.dividend")

class TextNS(_Ns):
    """财经语料（market.text）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 正文=元数据先行（2026-12-05 拍板）：联播 content（央视版权）、互动易问答 mainContent/attachedContent（公开披露属性）、快讯 summary/rich_text（平台汇编） 均只在 raw 层留存，透出策略后续单独拍板
    - 及时性：快讯双腿 */5 轮询（SLA 5-15 分钟）；联播 22:30 日更（19:00 播后）； 互动易 20:30 日更；回补深度=联播 2016-02 起（单日空档跳过）、互动易全库 1.0 万条（2026-12-07 回补实证：分页 101 页即空，探针 totalRecord 4.2 万为 源侧不可达口径）、快讯自上线起积累——**快讯源 B 腿历史仅 ≈5 天滚动窗，停机缺口不可回补**
    - 上线节奏：读面与采集层同批交付，采集部署前读面为诚实空态（空数组）
    """

    def cctv_daily(self, date: str, limit: int | None = None, _raw: bool = False) -> Any:
        """指定日期新闻联播条目（元数据）

:param date: 日期 YYYY-MM-DD 或 YYYYMMDD
:param limit: 返回条数上限（缺省 50）

:returns: ARR · 元数据行（date/title/url）
        """
        kw: dict[str, Any] = {"date": date}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("text.cctv_daily", **kw, _raw=_raw), _raw, surface="text.cctv_daily")

    def irm_qa(self, date: str | None = None, limit: int | None = None, _raw: bool = False) -> Any:
        """互动易问答元数据

:param date: 提问日 YYYY-MM-DD（空=最新）
:param limit: 返回条数上限（缺省 50，上限 200）

:returns: ARR · 元数据行（es_id/pub_date/answer_date/symbol/company/industry/board/qa_status）
        """
        kw: dict[str, Any] = {}
        if date is not None:
            kw["date"] = date
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("text.irm_qa", **kw, _raw=_raw), _raw, surface="text.irm_qa")

    def flash_latest(self, limit: int | None = None, source: str | None = None, _raw: bool = False) -> Any:
        """7x24 快讯元数据（双源）

:param limit: 返回条数上限（缺省 50）
:param source: "em"|"sl"|空=双源合并（em=源 A，sl=源 B）

:returns: ARR · 元数据行（time/source/title/symbol/id）
        """
        kw: dict[str, Any] = {}
        if limit is not None:
            kw["limit"] = limit
        if source is not None:
            kw["source"] = source
        return _out(self._client.call("text.flash_latest", **kw, _raw=_raw), _raw, surface="text.flash_latest")

    def biz_review(self, symbol: str, limit: int | None = None, _raw: bool = False) -> Any:
        """管理层经营评述逐期正文

:param symbol: 标的裸码（CN 6 位 / HK 5 位）
:param limit: 返回期数上限（缺省 10，上限 60）

:returns: ARR · 逐期正文行（报告期升序；CN/HK 字段族不同，见 boundary）
        """
        kw: dict[str, Any] = {"symbol": symbol}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("text.biz_review", **kw, _raw=_raw), _raw, surface="text.biz_review")

class ToplistNS(_Ns):
    """龙虎榜（market.toplist）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 行合同：同票多上榜原因各一行；率为小数（上游百分数已 /100）、金额=元、日期=ISO
    - ranges 为结构性宽界（2026-11-19 live 锚点：单日 95 行、涨跌幅 ±20cm 内、 成交额最大 ≈8.5e9 元），用于拦数量级错位；后续按分布实测收紧
    - 复跑近免费：fmt_maps 规范化结果按行指纹缓存（榜单历史不可变，36a5de20 范式）
    - 席位面一行=一席位一侧（同席位买卖各一行），不是「一席位一行」的合并视角； 席位明细覆盖 2012-01-04 起全历史（2026-12-23 受控回补 + 日更自动追加； 2012 首个交易日 380 行）——榜单面覆盖 2005-01-19 起（首个非空交易日， 2005-01..2006-06 上游源空日已定性留痕）
    """

    def by_date(self, trade_date: str, limit: int = 100, _raw: bool = False) -> Any:
        """指定交易日龙虎榜

:param trade_date: 交易日（YYYY-MM-DD 或 YYYYMMDD）
:param limit: 条数上限

:returns: ARR · 榜单行（同票多上榜原因各一行）
        """
        kw: dict[str, Any] = {"trade_date": trade_date}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("toplist.by_date", **kw, _raw=_raw), _raw, surface="toplist.by_date")

    def by_symbol(self, sym: str, limit: int = 100, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """单票上榜历史

:param sym: 6 位裸码（自动拼交易所后缀）
:param limit: 最近事件条数

:returns: ARR · 上榜事件行（字段与 by_date 一致；按日期升序返回）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("toplist.by_symbol", **kw, _raw=_raw), _raw, surface="toplist.by_symbol")

    def seats_by_date(self, trade_date: str, limit: int | None = None, _raw: bool = False) -> Any:
        """指定交易日席位明细

:param trade_date: 交易日（YYYY-MM-DD 或 YYYYMMDD）
:param limit: 条数上限；缺省/0=全档不截断（单日 ≈870 行）

:returns: ARR · 席位行（同席位买卖两侧各一行，net_buy 降序）
        """
        kw: dict[str, Any] = {"trade_date": trade_date}
        if limit is not None:
            kw["limit"] = limit
        return _out(self._client.call("toplist.seats_by_date", **kw, _raw=_raw), _raw, surface="toplist.seats_by_date")

    def seats_by_symbol(self, sym: str, limit: int = 100, begin: str | None = None, end: str | None = None, _raw: bool = False) -> Any:
        """单票席位明细历史

:param sym: 6 位裸码（自动拼交易所后缀）
:param limit: 条数上限（≤200）

:returns: ARR · 席位行（字段与 seats_by_date 完全一致）
        """
        kw: dict[str, Any] = {"sym": sym}
        if limit is not None:
            kw["limit"] = limit
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        return _out(self._client.call("toplist.seats_by_symbol", **kw, _raw=_raw), _raw, surface="toplist.seats_by_symbol")

class ValuationNS(_Ns):
    """每日估值（fund.valuation）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：仅 A 股（CN 专用表；HK/US 无流通股份源，诚实缺列不建表）
    - 数据自物化日起可用；历史回填由样本 DAG 提供（pe/pb/ps/pr ≤3y，引擎窗口硬顶； mv 族按 mv_days=1000 整票重算，覆盖约 4 年（起点约 2022-11），更早区间诚实缺行； 2022-11 前的遗留行 circ_mv 仍是旧「流通股份」口径，同一序列可能有一次跳变）
    - **口径（2026-11-25 修正）**：市值族取「当日收盘 × 当日股本」，不随物化时刻的 最新行情漂移。此前实现用 metric 层 `$MV_LAST` 一族（symbol 级缓存、恒为求值时 刻 tip）配 `AT(锚日)`，会把 T 的市值写进 T-1 的行，事故修复还会造成整段冻结； 修正后行内满足 `total_mv / total_share ≈ close`
    - 行内缺失字段诚实缺列（不零填充）；亏损期 pe_ttm 缺行与平台现算口径一致
    - **口径（2026-11-26 变更，4.3.0）**：`float_share`/`circ_mv` 改取「无限售股份」 （自由流通口径）。此前取上游「流通股份」，实测恒等于「总股份」，导致 `circ_mv` 与 `total_mv` 相同、次新股自由流通市值虚增（最极端 688801 只流通 4.16%，虚增约 24 倍；全市场 3,082/6,167 票受影响）。**历史行有边界**：只有 repair 窗口（默认近 60 交易日）内被重写，窗口外的旧行仍是「流通股份」口径， 同一条序列可能出现一次性跳变——需要口径一致的旧数据时用 `total_mv`，或核对 该票的 repair 覆盖区间。
    - `circ_mv ≤ total_mv` 是常态（全流通票取等）；个别行 `circ_mv > total_mv` 说明该行仍是旧口径或上游档位异常
    """

    def daily_basic(self, sym: str, begin: str | None = None, end: str | None = None, fields: list | None = None, _raw: bool = False) -> ValuationDaily_basicRow | dict[str, Any]:
        """个股每日估值序列

:param sym: 6 位裸码
:param begin: ISO 起日（含），""=开区间
:param end: ISO 止日（含），""=开区间
:param fields: 字段子集 ARR，nil/空=全部 10 个

:returns: MAP 信封 {ok, as_of, data, meta}；data=长表 DataFrame（列 date/symbol/field/value，按 (date, field) 升序）
        """
        kw: dict[str, Any] = {"sym": sym}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if fields is not None:
            kw["fields"] = fields
        return _out(self._client.call("valuation.daily_basic", **kw, _raw=_raw), _raw, surface="valuation.daily_basic")

    def daily_basic_multi(self, syms: list, begin: str | None = None, end: str | None = None, fields: list | None = None, _raw: bool = False) -> ValuationDaily_basic_multiRow | dict[str, Any]:
        """多票每日估值序列

:param syms: 标的清单 ARR（≥1）
:param begin: ISO 起日（含），""=开区间
:param end: ISO 止日（含），""=开区间
:param fields: 字段子集 ARR，nil/空=全部 10 个

:returns: MAP 信封 {ok, as_of, data, meta}；data=多票长表 DataFrame（列 date/symbol/field/value，按 (symbol, date, field) 升序），meta.per_symbol 给每票 count/oldest_scanned/truncated
        """
        kw: dict[str, Any] = {"syms": syms}
        if begin is not None:
            kw["begin"] = begin
        if end is not None:
            kw["end"] = end
        if fields is not None:
            kw["fields"] = fields
        return _out(self._client.call("valuation.daily_basic_multi", **kw, _raw=_raw), _raw, surface="valuation.daily_basic_multi")

    def ev_bridge(self, sym: str, _raw: bool = False) -> ValuationEv_bridgeRow | dict[str, Any]:
        """EV 股权桥快照

:param sym: 标的代码（us.AAPL / hk.00700 / 6 位裸码）

:returns: MAP · EV 桥快照（金额字段=元，本币/桥口径见 currency/mv_currency 注记）
        """
        return _out(self._client.call("valuation.ev_bridge", sym=sym, _raw=_raw), _raw, surface="valuation.ev_bridge")

class WorkoutNS(_Ns):
    """契约套利（disc.workout）。

    域备注（入口选择与口径；完整语义见 docs/GUIDE.md）：
    - 可用性：仅 A 股（要约收购/换股/现金选择权等沪深披露）
    - board() 返回统一信封 {ok, as_of, data, meta}（data.deals DataFrame / data.quotes dict）；query(sym) 返回单票规范化条款行
    - 现价 < 公告对价 的折价窗口由调用方自行判定，SDK 不内置收益测算（算法放工具仓）
    """

    def board(self, _raw: bool = False) -> WorkoutBoardRow | dict[str, Any]:
        """进行中契约套利看板

:returns: 统一信封 {ok, as_of, data, meta}；data.deals 为进行中条款行 DataFrame，data.quotes 为 {symbol: price} 现价映射 dict
        """
        return _out(self._client.call("workout.board", _raw=_raw), _raw, surface="workout.board")

    def query(self, sym: str | None = None, _raw: bool = False) -> Any:
        """单票契约套利条款"""
        kw: dict[str, Any] = {}
        if sym is not None:
            kw["sym"] = sym
        return _out(self._client.call("workout.query", **kw, _raw=_raw), _raw, surface="workout.query")

NAMESPACES: dict[str, type[_Ns]] = {
    "bank": BankNS,
    "blocktrade": BlocktradeNS,
    "board": BoardNS,
    "bonus": BonusNS,
    "buyback": BuybackNS,
    "calendar": CalendarNS,
    "cbond": CbondNS,
    "equity": EquityNS,
    "estimates": EstimatesNS,
    "filings": FilingsNS,
    "financing": FinancingNS,
    "forecast": ForecastNS,
    "fred": FredNS,
    "fund": FundNS,
    "futures": FuturesNS,
    "fx": FxNS,
    "gold": GoldNS,
    "holdertrade": HoldertradeNS,
    "holdings": HoldingsNS,
    "income": IncomeNS,
    "indices": IndicesNS,
    "intl": IntlNS,
    "kline": KlineNS,
    "limitlist": LimitlistNS,
    "macro": MacroNS,
    "margin": MarginNS,
    "metric": MetricNS,
    "moneyflow": MoneyflowNS,
    "notice": NoticeNS,
    "option": OptionNS,
    "pdf_doc": Pdf_docNS,
    "reserve": ReserveNS,
    "rptdom": RptdomNS,
    "segments": SegmentsNS,
    "spot": SpotNS,
    "stocks": StocksNS,
    "survey": SurveyNS,
    "sw": SwNS,
    "text": TextNS,
    "toplist": ToplistNS,
    "valuation": ValuationNS,
    "workout": WorkoutNS,
}
