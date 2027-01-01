"""Stable contracts shared by the tool registry, CLI, and tests."""

from __future__ import annotations

MAX_ROWS = 200
DEFAULT_MARKET = "cn"
MARKETS = ("cn", "hk", "us")
SOURCE = "wmshare MCP"
CONSOLE_URL = (
    "https://open.winmale.com/?utm_source=wmshare-mcp"
    "&utm_medium=mcp&utm_campaign=v1"
)
DOCS_URL = "https://github.com/open-winmale/wmshare/blob/main/docs/AI.md"
CREDENTIAL_PATH = "~/.wmshare/credentials.env"
TOOL_NAMES = (
    "wmshare_status",
    "wmshare_search",
    "wmshare_contract",
    "wmshare_symbols",
    "wmshare_quote",
    "wmshare_history",
    "wmshare_metrics",
    "wmshare_company",
    "wmshare_screen",
    "wmshare_disclosures",
    "wmshare_statement",
    "wmshare_segments",
    "wmshare_dividend",
    "wmshare_income",
    "wmshare_estimates",
    "wmshare_corporate",
    "wmshare_market",
    "wmshare_valuation",
    "wmshare_etf",
    "wmshare_backtest",
    "wmshare_macro",
    "wmshare_fx",
    "wmshare_toplist",
    "wmshare_futures",
    "wmshare_pdf",
    "wmshare_intl",
    "wmshare_notice",
    "wmshare_batch",
    "wmshare_call",
)
COMPANY_BLOCKS = (
    "profile",
    "income",
    "balance",
    "cashflow",
    "indicators",
    "dividend",
    "notices",
)
STATEMENT_ACTIONS = (
    "income", "balance", "cashflow", "indicators", "audit",
    "notes", "notes_index", "policies", "ops",
)
# business/products（4.25.0）与 region/income（4.29.0）动作已移除（重叠收缩，
# COMPATIBILITY §3.5）：单期截面用 history(dim=..., n=1, sampling="quarter")；
# 主营标签块与境内外聚合仍可从 snapshot 取。
SEGMENT_ACTIONS = (
    "coverage", "periods", "snapshot", "history",
)
DIVIDEND_ACTIONS = (
    "history", "last", "dps", "yield_ttm", "payout_ttm", "window_stats",
    "screen_quality", "screen_high_yield", "screen_undervalued_yield",
)
ESTIMATE_ACTIONS = (
    "forecast", "forecast_detail", "rating", "reports", "disclosure_history",
    "next_disclosure", "yjkb", "yjkb_latest", "yjyg", "yjyg_latest",
)
CORPORATE_ACTIONS = (
    "query_buyback_detail", "query_buyback_plan", "query_capital_change",
    "query_capital_change_at", "query_concert", "query_exec_change",
    "query_exec_change_at", "query_executives", "query_guarantee", "query_hgt",
    "query_holder10", "query_holdernum", "query_holdernum_history",
    "query_institution_detail",
    "query_institution_summary", "query_litigation", "query_national_team",
    "query_pledge_detail", "query_pledge_industry", "query_pledge_market",
    "query_pledge_org", "query_pledge_summary", "query_related_trade",
    "query_release", "query_reorg", "query_violation",
)
MARKET_DOMAINS = (
    "kline", "moneyflow", "margin", "cbond", "index", "valuation", "stocks",
    "board", "blocktrade", "holdertrade", "limitlist", "option",
)
MARKET_ACTIONS = {
    "kline": ("minute", "min_bars", "is_etf"),
    "moneyflow": ("bars", "live"),
    "margin": ("query",),
    "cbond": ("universe", "latest_quotes", "of_stock", "query", "call_hits", "kline_window"),
    "index": ("keys", "members", "weights", "valuation", "trend", "universe_keys"),
    "valuation": ("hist_stats",),
    "stocks": ("list", "limit_price", "limit_prices", "limit_price_history",
               "suspend_history", "name_history", "lifecycle"),
    "board": ("moneyflow", "moneyflow_last",
              "concepts_of", "concept_members", "concept_list",
              "highlow", "highlow_low"),
    "blocktrade": ("by_date", "by_symbol"),
    "holdertrade": ("by_date", "by_symbol"),
    "limitlist": ("by_date", "by_symbol"),
    "option": ("contracts", "bars", "chain"),
}

#: Description text for the action parameter of wmshare_market (generated from MARKET_ACTIONS; single source).
#: The LLM reads the parameter description to choose combinations; tools.market runtime validation is the fallback.
MARKET_ACTIONS_TEXT = "; ".join(
    f"{domain}→{'|'.join(actions)}" for domain, actions in MARKET_ACTIONS.items()
)
INTL_ACTIONS = (
    "query_ccass", "query_shareholders", "query_org_rating",
    "query_profit_forecast", "query_profit_forecast_detail", "query_sellshort",
    "query_hk_sellshort", "query_us_short_interest",
    "query_filings", "holdings13f_holders",
    "issue_info",
)
NOTICE_ACTIONS = (
    "list", "recent", "find", "by_category", "on_date",
    "has_buyback", "has_reduction",
)
# 2.8 直达层扩展：结论级/高频/差异化面从网关提为 task tool（action 与对应
# friendly 门面公开方法一一对应，测试与反射集等值断言）。
INCOME_ACTIONS = ("rating", "diagnose", "calendar", "decomp")
BACKTEST_RULES = ("ma_cross", "pe", "pb", "ps", "pr")
ETF_ACTIONS = (
    "card", "nav", "share", "div", "portfolio",
    "profile", "premium", "asset", "rank",
)
MACRO_ACTIONS = ("query", "asof", "sampling", "reserve", "reserve_history",
                 "us_topics", "us_search", "us_series")
# 外汇汇率：rate=最新 / history=日线 / bars=区间 / list=在库币种
FX_ACTIONS = ("rate", "history", "bars", "list")
VALUATION_ACTIONS = (
    "hist_stats", "daily_basic", "daily_basic_multi", "daily_basic_coverage",
)
VALUATION_METRICS = ("pe", "pb", "ps", "pr")
TOPLIST_ACTIONS = ("by_date", "by_symbol")
FUTURES_ACTIONS = ("get", "mapping", "snapshot", "bars", "receipts", "holding", "wsr", "settle",
                   "inventory", "inventory_latest", "inventory_varieties", "contracts",
                   "daily")
PDF_ACTIONS = ("search", "read_markdown", "status")
