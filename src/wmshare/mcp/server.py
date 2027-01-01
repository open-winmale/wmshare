"""FastMCP protocol adapter.  All data rules live in ``core``/``tools``."""

from __future__ import annotations

import functools
import inspect
import json
from collections.abc import Callable
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

import wmshare
from wmshare.catalog import is_internal_name
from wmshare.mcp import apis, tools
from wmshare.mcp.constants import (
    DEFAULT_MARKET,
    MARKET_ACTIONS_TEXT,
    MARKETS,
    MAX_ROWS,
    SOURCE,
    TOOL_NAMES,
)
from wmshare.mcp.core import Envelope, MCPRuntime, credential_values, error

OutputMode = Literal["sample", "count", "summary"]
MarketName = Literal["cn", "hk", "us"]
MarketArg = Annotated[MarketName | None, Field(description="Target market: cn/hk/us; defaults to the server-configured market")]
OutputArg = Annotated[OutputMode, Field(description="sample returns sample rows; count returns only the row count; summary returns an aggregated summary")]
MaxRowsArg = Annotated[int, Field(ge=1, le=MAX_ROWS, description="Maximum rows returned per call; hard cap is 200")]
LimitArg = Annotated[int, Field(ge=1, le=100, description="Maximum number of rows to return")]
DateArg = Annotated[str | None, Field(description="Date in YYYY-MM-DD format")]

StatementAction = Literal[
    "income", "balance", "cashflow", "indicators", "audit",
    "notes", "notes_index", "policies", "ops",
]
SegmentAction = Literal[
    "coverage", "periods", "snapshot", "history",
]
DividendAction = Literal[
    "history", "last", "dps", "yield_ttm", "payout_ttm", "window_stats",
    "screen_quality", "screen_high_yield", "screen_undervalued_yield",
]
EstimateAction = Literal[
    "forecast", "forecast_detail", "rating", "reports", "disclosure_history",
    "next_disclosure", "yjkb", "yjkb_latest", "yjyg", "yjyg_latest",
]
CorporateAction = Literal[
    "query_buyback_detail", "query_buyback_plan", "query_capital_change",
    "query_capital_change_at", "query_concert", "query_exec_change",
    "query_exec_change_at", "query_executives", "query_guarantee", "query_hgt",
    "query_holder10", "query_holdernum", "query_holdernum_history",
    "query_institution_detail",
    "query_institution_summary", "query_litigation", "query_national_team",
    "query_pledge_detail", "query_pledge_industry", "query_pledge_market",
    "query_pledge_org", "query_pledge_summary", "query_related_trade",
    "query_release", "query_reorg", "query_violation",
]
MarketDomain = Literal[
    "kline", "moneyflow", "margin", "cbond", "index", "valuation", "stocks",
    "board", "blocktrade", "holdertrade", "limitlist", "option",
]
IntlAction = Literal[
    "query_ccass", "query_shareholders", "query_org_rating",
    "query_profit_forecast", "query_profit_forecast_detail", "query_sellshort",
    "query_hk_sellshort", "query_us_short_interest",
    "query_filings", "holdings13f_holders",
    "issue_info",
]
NoticeAction = Literal[
    "list", "recent", "find", "by_category", "on_date",
    "has_buyback", "has_reduction",
]
IncomeAction = Literal["rating", "diagnose", "calendar", "decomp"]
BacktestRule = Literal["ma_cross", "pe", "pb", "ps", "pr"]
EtfAction = Literal[
    "card", "nav", "share", "div", "portfolio",
    "profile", "premium", "asset", "rank",
]
MacroAction = Literal["query", "asof", "sampling", "reserve", "reserve_history",
                      "us_topics", "us_search", "us_series"]
FxAction = Literal["rate", "history", "bars", "list"]
ValuationAction = Literal[
    "hist_stats", "daily_basic", "daily_basic_multi", "daily_basic_coverage"
]
ValuationMetric = Literal["pe", "pb", "ps", "pr"]
ToplistAction = Literal["by_date", "by_symbol"]
FuturesAction = Literal["get", "mapping", "snapshot", "bars", "receipts", "holding", "wsr", "settle",
                        "inventory", "inventory_latest", "inventory_varieties", "contracts",
                        "daily"]
PdfAction = Literal["search", "read_markdown", "status"]
CompanyBlock = Literal[
    "profile", "income", "balance", "cashflow", "indicators", "dividend", "notices"
]
# 必须与 constants.MARKET_ACTIONS 的并集等量（见
# tests/test_mcp_apis.py::test_domain_action_enums_are_machine_readable）。
# 这里刻意保持静态 Literal：动态生成会同时踩 3.10 语法、mypy [valid-type]
# 与 FastMCP import 期 get_type_hints 求值三个坑。
MarketAction = Literal[
    "minute", "min_bars", "is_etf", "bars", "live", "query",
    "universe", "latest_quotes", "of_stock", "call_hits", "kline_window", "keys",
    "members", "weights", "valuation", "hist_stats", "list", "trend",
    "universe_keys",
    "limit_price", "limit_prices", "limit_price_history", "moneyflow",
    "moneyflow_last",
    "by_date", "by_symbol", "suspend_history", "name_history", "lifecycle",
    "concepts_of", "concept_members", "concept_list", "contracts", "chain",
    "highlow", "highlow_low",
]


def runtime_from_env() -> MCPRuntime:
    market = credential_values()["WMSHARE_MARKET"] or DEFAULT_MARKET
    return MCPRuntime(market=market)


def build_server(
    runtime: MCPRuntime | None = None,
    *,
    stateless_http: bool = False,
    json_response: bool = False,
) -> FastMCP:
    """Create an MCP server.

    本地 stdio：``run('stdio')``。官方托管（streamable-http）：
    ``build_server(rt, stateless_http=True, json_response=True)`` 后取
    ``streamable_http_app()`` 由反代/uvicorn 承载——stateless+json 组合规避
    nginx SSE buffering，且无服务端会话态，多实例可水平扩展。
    """
    rt = runtime or runtime_from_env()
    mcp = FastMCP(
        "wmshare",
        stateless_http=stateless_http,
        json_response=json_response,
        instructions=(
            f"{SOURCE}: 29 task tools cover high-frequency and conclusion-level datasets. "
            "Use wmshare_call(mode='api') for long-tail friendly APIs, and "
            "wmshare_batch(params=...) for batching catalog functions. "
            "Search/contract offline first, then fetch data; never loop symbol by symbol for multi-symbol tasks. "
            "Route by intent: valuation percentiles -> wmshare_metrics($PCT_*) or "
            "wmshare_valuation(action='hist_stats'); index valuation -> wmshare_market"
            "(domain='index'); whole-market screening -> wmshare_screen(action='query'); "
            "dividend rankings/diagnostics -> wmshare_income; single-stock backtest -> wmshare_backtest; "
            "ETF NAV/premium/holdings -> wmshare_etf; macro series -> wmshare_macro; "
            "dragon-tiger list -> wmshare_toplist; futures main contracts -> wmshare_futures; "
            "structured announcement PDFs -> wmshare_pdf; uncertain names/codes -> start with "
            "wmshare_search/wmshare_symbols. "
            "N symbols x current metric values -> wmshare_screen(action='query', params={'fields':[...]}) "
            "(the server index resolves it in one pass; do not loop wmshare_metrics per symbol). "
            "Estimate large calls beforehand with wmshare_call(mode='cost') "
            "(batching saves request count, not compute). "
            "Ratios/returns/percentiles/share percentages are always decimals "
            "(0.0396=3.96%, 0.803=80.3%), amounts are in yuan, volume is in shares; "
            "*_pct has no exceptions. DataError is a data-guard alert: do not silently ignore it."
        ),
    )

    def protocol(tool_fn: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
        @functools.wraps(tool_fn)
        def wrapped(*args: Any, **kwargs: Any) -> dict[str, Any]:
            try:
                return tool_fn(*args, **kwargs)
            except Exception as exc:  # MCP boundary converts failures to data.
                return error(exc, rt)
        # wire 级 outputSchema：FastMCP 用 inspect.signature 读返回注解并生成字段级
        # Envelope schema（spike 实证 mcp 1.27.1 成功/错误两路径均过校验）。
        # 不能只改 __annotations__：Python ≤3.13 的 functools.wraps 按引用共享内层
        # 注解，就地覆写有效；3.14 起 wraps 复制注解且 inspect.signature 沿
        # __wrapped__ 读内层签名——覆写丢失，schema 退化为空 object。显式设置
        # __signature__ 跨版本稳定（参数注解仍来自内层签名）。
        # 内层源码注解保持 dict[str, Any] 不动——mypy 读源码，不受运行时覆写影响。
        wrapped.__annotations__["return"] = Envelope
        # eval_str：本模块有 from __future__ import annotations，签名里的参数注解
        # 是字符串；FastMCP 对自带 __signature__ 的 callable 不再二次求值，必须先
        # 在定义模块作用域解析（OutputArg/MaxRowsArg 等），否则 Pydantic 建型失败。
        wrapped.__signature__ = inspect.signature(  # type: ignore[attr-defined]
            tool_fn, eval_str=True).replace(return_annotation=Envelope)
        return wrapped

    @mcp.tool()
    @protocol
    def wmshare_status(
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 50,
    ) -> dict[str, Any]:
        """Show version, market, credentials, catalog, capability coverage, and setup guidance (works without credentials)."""
        return tools.status(rt, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_search(
        query: Annotated[str, Field(description="Chinese or English keywords, function name, metric code, symbol name or code; multiple words are split on whitespace (AND); hits include group, match type matched, and recommended facade")],
        kind: Annotated[
            Literal["all", "function", "metric", "symbol", "api"],
            Field(description=f"Search type; api searches all {apis.route_count()} SDK friendly APIs"),
        ] = "all",
        market: MarketArg = None,
        limit: Annotated[int, Field(ge=1, le=50, description="Maximum number of results")] = 10,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 20,
    ) -> dict[str, Any]:
        """Offline search across functions, metric codes, friendly APIs, and symbols; start here for any name or code."""
        return tools.search(rt, query, kind=kind, market=market, limit=limit,
                            output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_contract(
        name: Annotated[str, Field(description="Catalog function name, metric code, or friendly API target")],
        kind: Annotated[
            Literal["function", "metric", "api"],
            Field(description="Contract kind: catalog function, metric code, or SDK friendly API"),
        ] = "function",
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 50,
    ) -> dict[str, Any]:
        """Look up a function, metric, or friendly API contract: parameters, return shape, units, examples, and recommended tool."""
        return tools.contract(rt, name, kind=kind, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_symbols(
        query: Annotated[str, Field(description="Company name, pinyin, alias, or security code")],
        market: MarketArg = None,
        limit: Annotated[int, Field(ge=1, le=50, description="Maximum number of symbols to return")] = 20,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 20,
    ) -> dict[str, Any]:
        """Resolve a company name, pinyin, alias, or code to a canonical SDK symbol code."""
        return tools.symbols(rt, query, market=market, limit=limit,
                             output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_quote(
        symbols: Annotated[list[str], Field(description="List of symbols in the same market; multiple symbols are batched automatically—do not loop per symbol")],
        market: MarketArg = None,
        live: Annotated[bool, Field(description="true=live intraday quote; false=latest snapshot")] = True,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 50,
    ) -> dict[str, Any]:
        """Fetch the latest/intraday quote for one or more symbols in the same market; multiple symbols are batched automatically."""
        return tools.quote(rt, symbols, market=market, live=live,
                           output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_history(
        symbol: Annotated[str, Field(description="Symbol code; resolve it with wmshare_symbols first")],
        market: MarketArg = None,
        n: Annotated[int | None, Field(ge=1, le=10000, description="Number of most recent bars; use either n or begin/end")] = None,
        adj: Annotated[Literal["qfq", "hfq"] | None, Field(description="Price adjustment: qfq forward-adjusted or hfq backward-adjusted")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Fetch daily stock bars: supports n, forward/backward adjustment, and begin/end ranges; begin/end must be paired.

        For multiple symbols use wmshare_batch(function='kline.query_bars', symbols=[...]); do not loop this tool per symbol."""
        return tools.history(rt, symbol, market=market, n=n, adj=adj,
                             begin=begin, end=end, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_metrics(
        symbol: Annotated[str, Field(description="Symbol code")],
        codes: Annotated[list[str], Field(description="Metric codes that exist in the offline catalog; search before calling")],
        market: MarketArg = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Validate metric codes against the catalog, then fetch current values for multiple metrics for one symbol (one symbol, many codes).

        For a multi-symbol metric cross-section use wmshare_screen(action='query', where=..., params={'fields': codes})
        (the server index resolves it in one pass; EC does not scale with symbol count) or wmshare_valuation(action='daily_basic_multi'); do not loop this tool per symbol."""
        return tools.metrics(rt, symbol, codes, market=market,
                             output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_company(
        symbol: Annotated[str, Field(description="Symbol code")],
        market: MarketArg = None,
        include: Annotated[list[CompanyBlock] | None, Field(description="Company research blocks to include; defaults to the high-frequency research package")] = None,
        years: Annotated[int, Field(ge=1, le=10, description="Number of fiscal years of statements")] = 3,
        limit: Annotated[int, Field(ge=1, le=100, description="Row limit for dividend/notice blocks")] = 20,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Fetch a company research package: optional profile, statements, indicators, dividends, and notices blocks (single symbol).

        For multi-symbol comparison, shortlist candidates with wmshare_screen(action='query') first, then drill down one by one; do not loop this tool across the whole market."""
        return tools.company(rt, symbol, market=market, include=include,
                             years=years, limit=limit, output=output,
                             max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_screen(
        action: Annotated[
            Literal[
                "boolean", "breadth_summary", "breadth_bins", "breadth_industries",
                "top_movers", "industries", "industry_members", "query",
            ],
            Field(description="Screen action; boolean requires symbol/test, query requires where"),
        ],
        symbol: Annotated[str | None, Field(description="Symbol code for single-stock screening")] = None,
        test: Annotated[
            Literal[
                "limit_up", "limit_down", "above_ma20", "ma60_up", "breakout_ma20",
                "momentum_20d", "pullback_20d", "volume_spike",
            ] | None,
            Field(description="Screener to run when action=boolean"),
        ] = None,
        params: Annotated[dict[str, Any] | None, Field(description="Extra screener parameters such as min_chg/min_ratio; query may include order/offset/fields")] = None,
        idx: Annotated[str | None, Field(description="Server-side index key for breadth/top movers/query screening")] = None,
        industry: Annotated[str | None, Field(description="Industry id required by industry_members")] = None,
        limit: LimitArg = 20,
        desc: Annotated[bool, Field(description="Whether top_movers / query order is descending")] = True,
        where: Annotated[str | None, Field(description="Filter expression for action=query ($codes use && / || / !; ratios are decimals)")] = None,
        normalize_last: Annotated[bool, Field(description="For action=query, automatically normalize materialized metric codes without _LAST to *_LAST (default on)")] = True,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 100,
    ) -> dict[str, Any]:
        """Run single-stock screening, whole-market query screening, breadth, industry distribution, top movers, or industry members.

        Examples: action='query', where='$ROE_TTM_LAST>0.15', limit=20 (whole-market screening;
        data.count is the true hit count); action='breadth_summary' (market breadth);
        action='boolean', symbol='600519', test='above_ma20' (single-stock screen)."""
        return tools.screen(rt, action, symbol=symbol, test=test, params=params,
                            idx=idx, industry=industry, limit=limit, desc=desc,
                            where=where, output=output, max_rows=max_rows,
                            normalize_last=normalize_last)

    @mcp.tool()
    @protocol
    def wmshare_disclosures(
        kind: Annotated[
            Literal["notice", "filing", "forecast", "dividend", "workout"],
            Field(description="Disclosure family; use wmshare_notice for advanced announcement queries"),
        ] = "notice",
        symbol: Annotated[str | None, Field(description="Symbol for single-stock queries; optional for some whole-market queries")] = None,
        market: MarketArg = None,
        window: Annotated[str, Field(description="Relative window, e.g. 3m/6m/1y or a positive integer number of days")] = "3m",
        keyword: Annotated[str, Field(description="Announcement title keyword")] = "",
        begin: DateArg = None,
        end: DateArg = None,
        limit: LimitArg = 20,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 100,
    ) -> dict[str, Any]:
        """Fetch announcements, periodic reports, earnings events, dividend history, or contractual arbitrage events.

        Examples: kind='notice', symbol='600519', window='3m' (last three months of announcements);
        kind='filing' (periodic report list; US tickers route to intl.query_filings automatically,
        returning the SEC filing list plus source URLs; A-shares use filings.list);
        kind='dividend', symbol='600519' (dividend history).
        For structured PDF text use wmshare_pdf.
        Use this tool for single-symbol interval lookback; for whole-market announcement streams use wmshare_notice(action='recent'/'on_date') and avoid per-symbol loops."""
        return tools.disclosures(rt, kind, symbol=symbol, market=market,
                                 window=window, keyword=keyword, begin=begin,
                                 end=end, limit=limit, output=output,
                                 max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_statement(
        action: Annotated[StatementAction, Field(description="Statement action")],
        symbol: Annotated[str | None, Field(description="Symbol code; required by every action")] = None,
        market: MarketArg = None,
        years: Annotated[int, Field(ge=1, le=10, description="Number of reporting periods")] = 5,
        code: Annotated[str | None, Field(description="Required for notes: note line-item catalog code or Chinese name (e.g. MFNS/货币资金); required for ops: operations domain name (e.g. ops.reserves/ops.production_sales)")] = None,
        period: Annotated[str | None, Field(description="Reporting period YYYY-MM-DD for notes/policies; defaults to the latest period/latest annual report")] = None,
        hist_years: Annotated[int | None, Field(ge=0, le=30, description="For policies, number of recent periods of historical cards; 0=all periods")] = 0,
        with_quote: Annotated[bool, Field(description="For policies, whether the current-period card includes verbatim policy quotes (False saves EC)")] = True,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Fetch the three financial statements (cn/hk/us wide tables), audit opinions, or deep-report extracted library views
        (A-shares only): notes line-item details / notes_index note coverage index / policies
        accounting-policy cards (current period with verbatim quote + historical cards) / ops operations domain 2D
        table cards (annual production/sales/capacity/reserves/purchases/customers, etc.; code=domain name, period=comma-separated
        years such as '2024,2023').

        Examples: action='notes', symbol='600519', code='货币资金' (latest-period note for that line item);
        action='policies', symbol='600519', hist_years=3 (policy-card diff working paper for the last 3 periods);
        action='ops', symbol='600497', code='ops.reserves' (resource-reserve 2D table card).

        EC tiers (measured 2026-11-26 on test-api): notes with explicit period ≈14k / default period
        ≈680k (runs a full coverage-index parse first; pass period explicitly for routine queries); notes_index
        ≈970k (do not call in a loop); policies ≈38k–73k; single ops card
        ≈7.2k–8.4k (measured 2026-12-05).
        Single-symbol surface: no batch tool for multi-symbol statements; do not loop per symbol (especially cold notes_index).
        """
        return tools.statement(rt, action, symbol=symbol, market=market,
                               years=years, code=code, period=period,
                               hist_years=hist_years, with_quote=with_quote,
                               output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_segments(
        action: Annotated[SegmentAction, Field(description="Segment action")],
        symbol: Annotated[str | None, Field(description="Symbol code; required by every action")] = None,
        market: MarketArg = None,
        source: Annotated[
            Literal["clean", "raw"],
            Field(description="Segment data source: clean normalized view or raw view"),
        ] = "clean",
        limit: LimitArg = 20,
        dimension: Annotated[
            Literal["business", "products", "region"],
            Field(description="history only: business lines / products / region"),
        ] = "business",
        n: Annotated[int, Field(description="history only: number of most recent periods (1–28, default 11; ignored when years is given)")] = 11,
        years: Annotated[list[int] | None, Field(description="history only: explicit year list; when given, n is ignored")] = None,
        sampling: Annotated[
            Literal["annual", "quarter"],
            Field(description="history only: annual = annual reports (Q4) only / quarter = all sampling points"),
        ] = "annual",
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Fetch segment coverage, available reporting periods, four-dimension snapshot, or multi-period series.

        For multiple symbols use wmshare_batch(function='segments.snapshot', symbols=[...]); do not loop this tool per symbol."""
        return tools.segments(rt, action, symbol=symbol, market=market,
                              source=source, limit=limit, dimension=dimension,
                              n=n, years=years, sampling=sampling,
                              output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_dividend(
        action: Annotated[DividendAction, Field(description="Dividend action")],
        symbol: Annotated[str | None, Field(description="Symbol code; required by every action")] = None,
        market: MarketArg = None,
        limit: Annotated[int | None, Field(ge=1, le=1000, description="Number of rows returned by history")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        window: Annotated[str, Field(description="window_stats window, e.g. 3y/5y")] = "3y",
        min_yield: Annotated[float | None, Field(description="Minimum dividend yield, decimal; 0.03=3%")] = None,
        payout_min: Annotated[float | None, Field(description="Minimum payout ratio, decimal")] = None,
        payout_max: Annotated[float | None, Field(description="Maximum payout ratio, decimal")] = None,
        min_pct: Annotated[float | None, Field(description="Valuation-percentile threshold for undervalued high-yield screen, decimal")] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Fetch dividend history, DPS, TTM metrics, window statistics, and quality screens; all rates are decimals.

        Examples: action='yield_ttm', symbol='600519' (TTM dividend yield 0.0396=3.96%);
        action='screen_quality', symbol='600519' (single-stock quality screen).
        For whole-market income rankings/single-stock diagnostics use wmshare_income."""
        return tools.dividend(rt, action, symbol=symbol, market=market,
                              limit=limit, begin=begin, end=end, window=window,
                              min_yield=min_yield, payout_min=payout_min,
                              payout_max=payout_max, min_pct=min_pct,
                              output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_income(
        action: Annotated[IncomeAction, Field(description="rating=whole-market ranking / diagnose=batch diagnostics / calendar=dividend calendar / decomp=N-year holding-return decomposition")],
        symbols: Annotated[list[str] | None, Field(description="Symbol list required by diagnose/decomp (decomp ≤10 symbols)")] = None,
        top_n: Annotated[int, Field(ge=1, le=200, description="Number of ranking rows for rating")] = 20,
        grade: Annotated[str | None, Field(description="Rating filter for rating (e.g. strong)")] = None,
        industry: Annotated[str | None, Field(description="Industry filter for rating")] = None,
        min_yield: Annotated[float | None, Field(description="Minimum dividend yield for rating, decimal; 0.04=4%")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        years: Annotated[int, Field(ge=1, le=10, description="Holding years for decomp (3/5/10)")] = 10,
        include_history: Annotated[bool, Field(description="diagnose deep mode: include dividend history and plans (+18k EC/symbol)")] = False,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Income loop (A-shares only): whole-market ranking, batch diagnostics, dividend calendar, N-year holding-return decomposition.

        rating costs ≈15k–70k EC and the ranking is materialized by cron (16:50/19:40)—when a cold cache returns
        ok=false, relay that the caller should retry later and do not recompute whole-market scores on the fly.
        """
        return tools.income(rt, action, symbols=symbols, top_n=top_n,
                            grade=grade, industry=industry, min_yield=min_yield,
                            begin=begin, end=end, years=years,
                            include_history=include_history,
                            output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_estimates(
        action: Annotated[EstimateAction, Field(description="Earnings forecast/rating/research report/disclosure-date action")],
        symbol: Annotated[str | None, Field(description="Symbol code; required by every action")] = None,
        market: MarketArg = None,
        limit: LimitArg = 8,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Fetch institutional earnings forecasts, forecast details, ratings, research reports, and disclosure schedules.

        Examples: action='forecast', symbol='600519' (annual EPS/PE);
        action='next_disclosure', symbol='600519' (next disclosure date);
        action='yjkb_latest' (latest earnings flash).
        A-shares only (no target-price fields); for HK consensus/analyst forecasts use wmshare_intl(query_profit_forecast*);
        US has no sell-side consensus/rating/target-price source.
        For multiple symbols use wmshare_batch(function='estimates.query_forecast', symbols=[...]); do not loop this tool per symbol."""
        return tools.estimates(rt, action, symbol=symbol, market=market,
                               limit=limit, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_corporate(
        action: Annotated[CorporateAction, Field(description="Corporate governance/equity/pledge/holdings-change action")],
        symbol: Annotated[str | None, Field(description="Symbol code; optional for whole-market pledge-summary actions")] = None,
        market: MarketArg = None,
        limit: LimitArg = 20,
        annual: Annotated[int | None, Field(description="Annual report year for *_at queries, e.g. 2024")] = None,
        sampling: Annotated[str | None, Field(description="Reporting-period sampling for *_at queries, e.g. Q4")] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Fetch shareholders, share capital, holdings changes, pledges, buybacks, executives, guarantees, litigation, violations, and institutional holdings.

        Examples: action='query_holder10', symbol='600519' (top 10 shareholders);
        action='query_pledge_summary', symbol='600519' (pledge summary);
        action='query_release', symbol='600519' (lockup release schedule).
        For multiple symbols on single-symbol actions use wmshare_batch(function='equity.<action>', symbols=[...]); do not loop this tool per symbol."""
        return tools.corporate(rt, action, symbol=symbol, market=market,
                               limit=limit, annual=annual, sampling=sampling,
                               output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_market(
        domain: Annotated[
            MarketDomain,
            Field(description="Market data domain: minute bars/money flow/margin/convertible bonds/index/valuation/securities universe"),
        ],
        action: Annotated[
            MarketAction,
            Field(description=f"Valid combinations (domain→action|action): {MARKET_ACTIONS_TEXT}"),
        ],
        symbol: Annotated[str | None, Field(description="Symbol code; optional for universe/whole-market convertible bonds/index keys")] = None,
        market: MarketArg = None,
        key: Annotated[str | None, Field(description="Index key; required by members/weights/valuation")] = None,
        n: Annotated[int | None, Field(ge=1, le=10000, description="Number of rows in the historical window")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        points: Annotated[int | None, Field(ge=1, le=1000, description="Number of sampling points for index valuation history")] = None,
        sort_by: Annotated[str | None, Field(description="Sort field for index constituents")] = None,
        top_n: Annotated[int | None, Field(ge=1, le=200, description="Number of index members/weights rows to return")] = None,
        metric: Annotated[
            Literal["pe", "pb", "ps", "pr"],
            Field(description="Valuation-history metric; pb is recommended for financial/loss-making stocks"),
        ] = "pe",
        window: Annotated[str, Field(description="Valuation-history window, up to 3y")] = "3y",
        level: Annotated[int | None, Field(ge=1, le=3, description="Industry catalog level")] = None,
        trig: Annotated[float | None, Field(description="Convertible-bond forced-redemption trigger price, in yuan")] = None,
        src: Annotated[
            str | None,
            Field(description="Board money-flow source: ths_concept/ths_industry/dc (domain='board')"),
        ] = None,
        date: Annotated[
            str | None,
            Field(
                description="Date YYYY-MM-DD; for domain='kline' and action='min_bars' "
                "this is the trading day (default: latest sealed trading day)"
            ),
        ] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Fetch 1-minute intraday bars, historical minute bars (sealed tier), money flow, margin, convertible bonds, index data,
        valuation history, the securities universe, and board money flow.

        kline/minute and kline/min_bars share one entry point across all three markets (cn/hk/us; symbol formats: A-shares 6 digits /
        HK 5 digits zero-padded / US ticker; ETFs and stocks share the same sealed pipeline and accumulate from launch;
        since 2026-12-08 the three-market sealed tier includes sampled OHLC, backfilled on demand for the most recent 5 days;
        live/bars_live remain stocks-only). kline/minute measured ≈64k EC per single-symbol call
        (241 buckets constructed row by row)—do not use it for batch/whole-market; use min_bars for historical data (≈123 EC/call,
        rolling retention of recent trading days).

        Examples: domain='index', action='trend', key='index.hs300' (PE/PB historical percentiles);
        domain='board', action='moneyflow_last', src='ths_concept' (concept board money flow);
        domain='moneyflow', action='bars', symbol='600519', n=20 (main-fund money flow);
        domain='kline', action='min_bars', symbol='600519', date='2026-12-01'
        (historical minute bars, CN 241 buckets, cumulative volume/amount, ≈123 EC/call);
        domain='kline', action='min_bars', symbol='510300', date='2026-12-02'
        (same entry for ETFs; ETF tier accumulates from launch);
        domain='kline', action='min_bars', symbol='00700' / 'AAPL'
        (HK 5-digit zero-padded / US ticker, three markets as of 2026-12)."""
        return tools.market(rt, domain, action, symbol=symbol, market=market,
                            key=key, n=n, begin=begin, end=end, points=points,
                            sort_by=sort_by, top_n=top_n, metric=metric,
                            window=window, level=level, trig=trig,
                            src=src, date=date,
                            output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_valuation(
        action: Annotated[ValuationAction, Field(description="hist_stats=historical percentile stats / daily_basic=single-symbol basic metrics / daily_basic_multi=multi-symbol / daily_basic_coverage=coverage")],
        symbol: Annotated[str | None, Field(description="Symbol code; daily_basic_multi uses symbols")] = None,
        symbols: Annotated[list[str] | None, Field(description="Symbol list required by daily_basic_multi")] = None,
        metric: Annotated[ValuationMetric, Field(description="hist_stats metric; pb is recommended for financial/loss-making stocks")] = "pe",
        window: Annotated[str, Field(description="hist_stats window 3y/5y/10y (unknown windows raise an explicit error)")] = "3y",
        begin: DateArg = None,
        end: DateArg = None,
        fields: Annotated[str | None, Field(description="daily_basic column projection, comma-separated")] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Valuation history statistics and basic metrics (A-shares only): PE/PB/PS/PR mean/median/percentile and multi-day multi-symbol panels.

        Examples: action='hist_stats', symbol='600519', metric='pe', window='5y';
        action='daily_basic_multi', symbols=['600519','000001'], begin=..., end=....
        For index/industry valuation percentiles use wmshare_market(domain='index', action='trend').
        """
        return tools.valuation(rt, action, symbol=symbol, symbols=symbols,
                               metric=metric, window=window, begin=begin,
                               end=end, fields=fields, output=output,
                               max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_etf(
        action: Annotated[EtfAction, Field(description="card=one-page profile / nav=NAV / share=shares / div=dividends / portfolio=holdings / profile=product profile / premium=premium-discount / asset=asset allocation / rank=ranking metrics")],
        symbol: Annotated[str, Field(description="ETF exchange code, e.g. 510300.SH or the bare code")],
        mode: Annotated[
            Literal["latest", "series"],
            Field(description="latest=current value; series=time series (supported by card/nav/share/premium)"),
        ] = "latest",
        limit: Annotated[int | None, Field(ge=1, le=200, description="Number of rows returned by rank")] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """ETF nine views (A-share exchange-traded only): profile/NAV/shares/dividends/holdings/premium-discount/asset allocation/rankings in one place.

        Examples: action='card', symbol='510300' (nine datasets in one page);
        action='premium', symbol='510300', mode='series' (premium-discount time series);
        action='portfolio', symbol='510300' (top 10 holdings of the latest quarter).
        Single-symbol view: no batch tool yet; avoid heavy per-symbol loops for many ETFs.
        """
        return tools.etf(rt, action, symbol=symbol, mode=mode, limit=limit,
                         output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_backtest(
        symbol: Annotated[str, Field(description="Symbol code (A-shares only)")],
        rule: Annotated[BacktestRule, Field(description="ma_cross=MA golden/death cross; pe/pb/ps/pr=valuation thresholds")] = "ma_cross",
        fast: Annotated[int | None, Field(ge=2, le=250, description="Fast moving-average period for ma_cross")] = None,
        slow: Annotated[int | None, Field(ge=2, le=250, description="Slow moving-average period for ma_cross")] = None,
        buy: Annotated[float | None, Field(description="Valuation buy threshold (pe/pb are multiples)")] = None,
        sell: Annotated[float | None, Field(description="Valuation sell threshold")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        adj: Annotated[str | None, Field(description="Price adjustment qfq/hfq; defaults to qfq")] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 100,
    ) -> dict[str, Any]:
        """Single-stock signal backtest (A-shares only): trade log + NAV/drawdown/win rate, fixed conventions: next-open fills, T+1, whole lots.

        Fixed, non-configurable parameters: initial capital 1,000,000, fixed commission/stamp duty, 100-share lots.
        Full-history valuation backtests can cost ~400k EC—estimate first with wmshare_call(mode='cost') before running.
        """
        return tools.backtest(rt, symbol, rule=rule, fast=fast, slow=slow,
                              buy=buy, sell=sell, begin=begin, end=end,
                              adj=adj, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_macro(
        action: Annotated[MacroAction, Field(description="query=latest n-period series / asof=latest period value / sampling=sampling frequency / reserve=reserve-item list / reserve_history=reserve series (code=forex or gold) / us_topics=US macro topic tree / us_search=US macro series search (code=keyword) / us_series=US macro series points (code=series id such as GDP)")],
        code: Annotated[str, Field(description="Macro indicator code, e.g. $CPI/$GDP/$M2; search for codes with wmshare_search first. For us_* actions pass the US macro series id or keyword (e.g. GDP/DGS10/inflation)")],
        n: Annotated[int, Field(ge=1, le=100, description="Number of periods returned by query")] = 6,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Macro indicator series/latest value/sampling frequency (upstream native units: price index=points, flows/stocks=yuan, yields=decimals).

        Examples: action='query', code='$CPI', n=6 (last 6 months of CPI);
        action='asof', code='$GDP' (latest GDP); action='sampling', code='$CPI';
        action='reserve', code='forex' (reserve-item list, with the sdr unavailable flag);
        action='reserve_history', code='forex', n=12 (last 12 months of reserves).
        Reserve values are in USD numbers (forex≈3.4e12, gold≈3.1e11), not 100M yuan or 100M USD.
        """
        return tools.macro(rt, action, code=code, n=n, output=output,
                           max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_fx(
        action: Annotated[FxAction, Field(description="rate=latest exchange rate / history=daily series / bars=date-range daily series / list=available currencies")],
        ccy: Annotated[str, Field(description="ISO currency code, e.g. USD/EUR/JPY/HKD; optional for list")] = "USD",
        n: Annotated[int, Field(ge=1, le=500, description="Number of rows returned by history")] = 30,
        begin: Annotated[str | None, Field(description="Start date for bars, YYYY-MM-DD")] = None,
        end: Annotated[str | None, Field(description="End date for bars, YYYY-MM-DD")] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """CNY FX rates (PBOC central parity + Bank of China quotes, daily; CNY per 1 unit of foreign currency).

        middle/buy are both CNY per 1 unit of foreign currency (USD≈7.1, JPY≈0.042, HKD≈0.86);
        the upstream raw central parity is per 100 units (USD≈710), which the SDK normalizes by /100.
        middle=PBOC central parity (forward-filled across missing days, continuous); buy=Bank of China buying rate (written only on publication days, may have gaps).

        Examples: action='rate', ccy='USD' (latest USD central parity);
        action='history', ccy='USD', n=30 (last 30 trading days); action='list' (available currencies).
        """
        return tools.fx(rt, action, ccy=ccy, n=n, begin=begin, end=end,
                        output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_toplist(
        action: Annotated[ToplistAction, Field(description="by_date=full list for a trading day / by_symbol=listing history for a symbol")],
        symbol: Annotated[str | None, Field(description="Symbol code required by by_symbol")] = None,
        trade_date: Annotated[str | None, Field(description="Trading day YYYY-MM-DD required by by_date")] = None,
        limit: Annotated[int, Field(ge=1, le=200, description="Number of rows to return")] = 100,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Dragon-tiger list (A-shares only): full list for a trading day or listing history for a symbol.

        Measured cost: cold ≈12,837 EC, warm ≈154 EC—recent trading days are cheaper.
        Examples: action='by_date', trade_date='2026-11-20';
        action='by_symbol', symbol='600519'.
        """
        return tools.toplist(rt, action, symbol=symbol, trade_date=trade_date,
                             limit=limit, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_futures(
        action: Annotated[FuturesAction, Field(description="get=contract field value / mapping=main continuous mapping / snapshot=contract snapshot / bars=main continuous K-line history / receipts=exchange warehouse receipt snapshot (monthly) / holding=daily open-interest ranking (by contract) / settle=daily settlement params / inventory=variety inventory daily series / inventory_latest=latest inventory snapshot for all varieties / inventory_varieties=inventory variety catalog / contracts=futures contract master / daily=futures daily bars for all contracts")],
        code: Annotated[str | None, Field(description="Contract/continuous code required by get/snapshot/bars/holding (e.g. AL.SHF / RB.SHF / global.CL / A2701); for inventory_latest/inventory_varieties may be an exchange filter (e.g. SHFE); for contracts/daily the exact contract code")] = None,
        symbol: Annotated[str | None, Field(description="Variety code required by mapping, e.g. RB; for contracts/daily an exchange filter")] = None,
        field: Annotated[str, Field(description="Field for get (close/open/...)")] = "close",
        freq: Annotated[str | None, Field(description="Frequency d/w/m; snapshot/bars default to d")] = None,
        native: Annotated[bool, Field(description="For get, true preserves upstream native values")] = False,
        n: Annotated[int | None, Field(description="For bars, number of most recent bars (trading-day count for daily; default 120; use either n or begin/end); for holding, row limit (default 200, max 500)")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        include_delisted: Annotated[bool, Field(description="For contracts, whether to include delisted contracts (ignored when active_on is set)")] = True,
        offset: Annotated[int, Field(description="For contracts, skip the first N rows; default 0")] = 0,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Futures main-contract data (74 commodities + 8 financials): contract field values, main continuous mapping, contract snapshot, historical K-lines.

        get/snapshot/bars read the store directly (trading-day rows; the latest bar updates with the upstream daily refresh; snapshot
        output includes date). mapping measured cold ≈214k EC, warm ≈141 EC—estimate first with
        wmshare_call(mode='cost'); begin/end must be supplied as a pair. bars is billed per row
        (cold ≈190+126 EC/row, same-day rerun cache hit by data-version key ≈135 EC; hard row caps d 3000/w 600/m 300);
        for long ranges prefer freq='m'; weekly/monthly bars are upstream periodic bars (no re-aggregation).

        holding=daily open-interest ranking (code=contract such as A2701, begin=trading day, n=row limit;
        sorted by volume descending); settle=daily settlement params (code=contract code or variety prefix such as CU,
        begin=trading day). inventory=variety inventory daily series (symbol=variety code/continuous code/Chinese name such as
        RB, n=rows, begin/end=dates); inventory_latest=latest inventory snapshot for all varieties (code
        may be an exchange filter such as SHFE); inventory_varieties=inventory variety catalog (79 varieties);
        contracts=futures contract master (code=contract_code, symbol=exchange, begin=active_on,
        n=limit (default 500, bounded by Client.max_limit); offset/include_delisted
        as documented, 10-year baseline includes delisted); daily=futures daily bars for all contracts (code=contract_code,
        symbol=exchange, begin=trade_date (single day) or paired with end as a range, n=limit).
        """
        return tools.futures(rt, action, code=code, symbol=symbol, field=field,
                             freq=freq, native=native, n=n, begin=begin, end=end,
                             include_delisted=include_delisted, offset=offset,
                             output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_pdf(
        action: Annotated[PdfAction, Field(description="search=search announcement files / read_markdown=structure text as Markdown / status=parse status")],
        stock_code: Annotated[str | None, Field(description="Symbol code for search/read_markdown")] = None,
        title: Annotated[str | None, Field(description="Title keyword for search")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        kind: Annotated[str | None, Field(description="Announcement category filter for search")] = None,
        file_key: Annotated[str | None, Field(description="File key for read_markdown/status (from search results)")] = None,
        source_url: Annotated[str | None, Field(description="Original announcement URL for read_markdown/status")] = None,
        period: Annotated[str | None, Field(description="Reporting period for read_markdown, e.g. 2025-12-31 (with stock_code to fetch a periodic report directly)")] = None,
        limit: Annotated[int, Field(ge=1, le=100, description="Number of rows returned by search")] = 20,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Structured announcement PDFs (A-shares only, a wmshare-only surface): search -> status -> Markdown text.

        Examples: action='search', stock_code='600519' (parseable announcements for that company);
        action='read_markdown', stock_code='600519', period='2025-12-31'
        (structured annual-report text); action='read_markdown', file_key=....
        Use this for structured report text, not wmshare_notice (which only returns source links).
        """
        return tools.pdf(rt, action, stock_code=stock_code, title=title,
                         begin=begin, end=end, kind=kind, file_key=file_key,
                         source_url=source_url, period=period, limit=limit,
                         output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_intl(
        action: Annotated[IntlAction, Field(description="HK/US-specific action")],
        symbol: Annotated[str, Field(description="HK or US symbol code")],
        market: MarketArg = None,
        limit: LimitArg = 20,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Fetch CCASS, major shareholders, ratings, earnings forecasts, short selling, US SEC filings/13F, or issuance info; market must be hk/us (inferred from symbol shape when possible)."""
        return tools.intl(rt, action, symbol=symbol, market=market,
                          limit=limit, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_notice(
        action: Annotated[NoticeAction, Field(description="Advanced announcement query action")],
        symbol: Annotated[str | None, Field(description="Symbol code; optional for recent/by_category/on_date")] = None,
        market: MarketArg = None,
        category: Annotated[str | None, Field(description="Announcement category required by by_category")] = None,
        date: Annotated[str | None, Field(description="YYYY-MM-DD date required by on_date")] = None,
        window: Annotated[str, Field(description="Relative window, e.g. 3m/6m/1y")] = "3m",
        keyword: Annotated[str, Field(description="Announcement title keyword")] = "",
        begin: DateArg = None,
        end: DateArg = None,
        limit: LimitArg = 20,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Fetch announcement lists, category/date queries, single-symbol ranges, and buyback/reduction boolean signals."""
        return tools.notice(rt, action, symbol=symbol, market=market,
                            category=category, date=date, window=window,
                            keyword=keyword, begin=begin, end=end,
                            limit=limit, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_batch(
        function: Annotated[str, Field(description="Catalog function name; confirm with search/contract first")],
        symbols: Annotated[list[str], Field(description="List of symbols in the same market; do not mix cn/hk/us")],
        market: MarketArg = None,
        batch_size: Annotated[int | None, Field(ge=1, le=500, description="Number of symbols per batch")] = None,
        on_batch_error: Annotated[
            Literal["raise", "skip"],
            Field(description="Batch-level error policy; skip still records failed batches"),
        ] = "skip",
        params: Annotated[dict[str, Any] | None, Field(description="Catalog function parameters passed through to batch_iter")] = None,
        raw: Annotated[bool, Field(description="true skips unit normalization; diagnostic use only")] = False,
        units: Annotated[
            Literal["base", "native"],
            Field(description="base keeps SDK unit guards; native preserves raw script values"),
        ] = "base",
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """Batch-call a catalog function; supports params and returns request count, errors, and a 429 resume position."""
        return tools.batch(rt, function, symbols, market=market,
                           batch_size=batch_size, on_batch_error=on_batch_error,
                           params=params, raw=raw, units=units,
                           output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_call(
        target: Annotated[str, Field(description="Catalog function name or friendly API domain.method")],
        arguments: Annotated[dict[str, Any] | None, Field(description="Public parameters of the target function/method")] = None,
        market: MarketArg = None,
        mode: Annotated[
            Literal["catalog", "api", "cost"],
            Field(description="catalog=catalog function; api=SDK friendly API; cost=cost estimate (no request sent)"),
        ] = "catalog",
        raw: Annotated[bool, Field(description="true skips unit normalization; diagnostic use only")] = False,
        units: Annotated[
            Literal["base", "native"],
            Field(description="base keeps SDK unit guards; native preserves raw script values"),
        ] = "base",
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 100,
    ) -> dict[str, Any]:
        """Controlled generic gateway: fallback for catalog functions and all long-tail friendly APIs; _df is forbidden.

        cbond.figures / cbond.article can write to arbitrary paths and are not exposed by the gateway (use the local SDK);
        calls whose EC exceeds the deployment cap (WMSHARE_MCP_MAX_EC) raise ec_budget.
        """
        return tools.call(rt, target, arguments=arguments, market=market,
                          mode=mode, raw=raw, units=units,
                          output=output, max_rows=max_rows)

    _add_resources(mcp, rt)
    _add_prompts(mcp)
    return mcp


def _add_resources(mcp: FastMCP, rt: MCPRuntime) -> None:
    @mcp.resource("wmshare://overview")
    def overview() -> str:
        stats = wmshare.load().stats()
        return (
            f"{SOURCE} v{wmshare.__version__}; market {rt.market}. "
            f"Catalog: {stats['domains']} data domains, {stats['functions']} underlying functions; "
            f"{apis.route_count()} friendly APIs. Start with search/contract, "
            "then use task tools / batch / call."
        )

    @mcp.resource("wmshare://envelope")
    def envelope() -> str:
        return (
            "Return envelope for all task tools (field-level schemas are in each tool's outputSchema): "
            'success = {"ok":true,"as_of":"data cutoff date or empty string","data":...,'
            '"meta":{market,source,source_rev,units,row_count,rows_total,'
            'truncated,next_action,retrieved_at,data_freshness[,data_as_of,data_age_days,'
            'freshness_window_days]},"links":{console,docs}}; '
            'failure = {"ok":false,"as_of":"","error":{kind,code,message,fix[]},'
            '"meta":{source,source_rev,next_action,retrieved_at,data_freshness},'
            '"links":{console,docs}}. '
            "Top-level as_of has the same meaning as the SDK facade {ok,as_of,data,meta} (reintroduced in 4.9.5); "
            "meta.data_as_of is a provenance copy of the same date; meta has no as_of key. "
            "data_freshness=live/stale/unknown: when the result has a cutoff date older than freshness_window_days "
            "(default 7 days, overridable via WMSHARE_MCP_STALE_DAYS) it is stale; judge low-frequency data "
            "with data_as_of and DATA_CALENDAR instead of assuming real time. "
            "Branch on ok; when ok=false read error.fix and meta.next_action to correct the call, "
            "do not retry silently. data/error are mutually exclusive; SDK serialization adds null on the missing side (expected). "
            "Full error-code list: docs/ERRORS_EN.md; unit conventions: wmshare://units."
        )

    @mcp.resource("wmshare://setup")
    def setup() -> str:
        return (
            "Real data works without credentials: it falls back automatically to the free guest public pool (rate-limited by source network). "
            "For an independent, stable quota, configure your own open-platform credentials. Recommended single API Key v2: "
            "open https://open.winmale.com, log in, go to My -> Open Platform -> My Applications -> API Keys to create/rotate a key, "
            "then run `wmshare-mcp setup --api-key-stdin --market cn` (or set WMSHARE_API_KEY). "
            "Legacy pair: copy client_id and api-key from Application Info, then run "
            "`wmshare-mcp setup --client-id <CLIENT_ID> --client-secret-stdin --market cn`. "
            "Finally run `wmshare-mcp doctor`. Credentials are written only to ~/.wmshare/credentials.env."
        )

    @mcp.resource("wmshare://units")
    def units() -> str:
        return (
            "Base units: ratios/returns/percentiles/share percentages are always decimals (0.0396=3.96%, 0.803=80.3%, "
            "0.42=42nd percentile); amounts/prices/market cap are in yuan; share counts/volume are in shares. "
            "Screener breadth *_pct/pct_of_total fields have also been decimals since 2.0, with no exceptions; "
            "only presentation layers format them as percentages. "
            "units=native is diagnostic only and bypasses default normalization; raw=true (SDK _raw) does the same. "
            "Both flag meta.guards_off=true in the return envelope—never treat diagnostic output as guarded data."
        )

    @mcp.resource("wmshare://limits")
    def limits() -> str:
        return (
            "Use wmshare_batch for batching; a full A-share market takes about 12 requests, and one batch can only cover one market. "
            "On 429 the response has partial=true, error.kind=LimitError, retry_after_seconds, "
            "completed, resume_start, and resume_symbols; do not retry already completed symbols. "
            "After the rate-limit window, resume with symbols[resume_start:] or resume_symbols. "
            "Single MCP output is capped at 200 rows; when truncated use summary/count or narrow the request; "
            "time series (ascending date/sas) keep the latest segment, other lists keep the head."
        )

    @mcp.resource("wmshare://coverage")
    def coverage() -> str:
        routes = apis.api_routes()
        by_domain: dict[str, int] = {}
        for route in routes:
            by_domain[route.domain] = by_domain.get(route.domain, 0) + 1
        payload = {
            "catalog_functions": wmshare.load().stats().get("functions"),
            "friendly_apis": len(routes),
            "friendly_apis_by_domain": dict(sorted(by_domain.items())),
            "first_class_tools": len(TOOL_NAMES),
            "api_gateway": "wmshare_call(mode='api')",
            "catalog_gateway": "wmshare_call(mode='catalog')",
            "cost_gateway": "wmshare_call(mode='cost')",
            "batchable_catalog_functions": len(apis.batchable_catalog_functions()),
            "excluded_from_mcp": ["notice_poller", "long-running subscription"],
            "contract_paths": [
                "wmshare_search(kind='api')",
                "wmshare_contract(kind='api')",
            ],
        }
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)

    @mcp.resource("wmshare://routing")
    def routing() -> str:
        payload = {
            "workflow": [
                "wmshare_status: inspect credentials and capabilities",
                "wmshare_symbols/wmshare_search: resolve symbols, functions, metrics, or APIs",
                "wmshare_contract: check parameters and units",
                "Prefer task tools; use wmshare_batch for multiple symbols",
                "For long-tail calls use wmshare_call(mode='catalog' or 'api'); "
                "estimate EC first with wmshare_call(mode='cost', target=..., arguments={...})",
            ],
            "task_tools": list(TOOL_NAMES),
            "generic_modes": {
                "catalog": "Catalog function; parameters must match the offline catalog contract",
                "api": "SDK friendly API; parameters must match the real method signature",
            },
            "context_guard": "For long results request output=summary/count first, then sample as needed",
        }
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)

    @mcp.resource("wmshare://catalog/function/{name}")
    def function_contract(name: str) -> str:
        # 内部命名空间（rptdom 等）不提供对外合同：实现细节，只经 friendly API 暴露
        if is_internal_name(name):
            return json.dumps(
                {"error": f"{name} is an internal implementation function and has no public contract",
                 "hint": "Use cli.statements.* for the three statements and audit; use wmshare_search to find friendly APIs"},
                ensure_ascii=False, sort_keys=True)
        data = wmshare.load().function(name)
        return json.dumps(data, ensure_ascii=False, sort_keys=True)

    @mcp.resource("wmshare://api/{target}")
    def api_contract(target: str) -> str:
        return json.dumps(apis.route_contract(target), ensure_ascii=False, sort_keys=True)


def _add_prompts(mcp: FastMCP) -> None:
    @mcp.prompt()
    def wmshare_quick_analysis(symbol: str) -> str:
        return (
            f"Analyze {symbol}: first confirm the code with wmshare_symbols, then fetch the last 120 daily bars with wmshare_history, "
            "use wmshare_metrics for catalog codes related to PE_TTM and TTM dividend yield, and wmshare_notice(action='list') for announcements over the last 3 months. "
            "Read all rates/percentiles in base units and finish with facts and risks."
        )

    @mcp.prompt()
    def wmshare_fundamental_report(symbol: str) -> str:
        return (
            f"Analyze {symbol} with wmshare_company: include profile, income, balance, cashflow, "
            "indicators, dividend, and notices; use wmshare_statement/segments for deeper views, "
            "start with output=summary for an overview, then sample the blocks you need."
        )

    @mcp.prompt()
    def wmshare_market_screen() -> str:
        return (
            "First use wmshare_screen(action='breadth_summary') to gauge market breadth, "
            "then look at top_movers or industry_members; verify candidate symbols in batches with wmshare_batch, "
            "do not loop requests per symbol."
        )


__all__ = ["build_server", "runtime_from_env", "MARKETS"]
