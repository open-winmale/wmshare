"""Pure tool functions registered by :mod:`wmshare.mcp.server`."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import wmshare
from wmshare.catalog import is_internal_name
from wmshare.client import BatchResult
from wmshare.contract import statement_amount_meta
from wmshare.errors import CatalogError, LimitError
from wmshare.mcp.apis import (
    batchable_catalog_functions,
    invoke_api,
    route_catalog_fn,
    route_contract,
    route_count,
    routes_by_catalog_function,
    search_routes,
)
from wmshare.mcp.constants import (
    BACKTEST_RULES,
    COMPANY_BLOCKS,
    CORPORATE_ACTIONS,
    DIVIDEND_ACTIONS,
    ESTIMATE_ACTIONS,
    ETF_ACTIONS,
    FUTURES_ACTIONS,
    FX_ACTIONS,
    INCOME_ACTIONS,
    INTL_ACTIONS,
    MACRO_ACTIONS,
    MARKET_ACTIONS,
    MARKET_DOMAINS,
    MAX_ROWS,
    NOTICE_ACTIONS,
    PDF_ACTIONS,
    SEGMENT_ACTIONS,
    STATEMENT_ACTIONS,
    TOOL_NAMES,
    TOPLIST_ACTIONS,
    VALUATION_ACTIONS,
    VALUATION_METRICS,
)
from wmshare.mcp.core import (
    MCPRuntime,
    _market,
    batch_meta,
    credential_status,
    flatten_batch,
    request_bearer,
    success,
)


def _resolve_target(runtime: MCPRuntime, symbol: Any, market: str | None = None,
                    *, namespace: str | None = None) -> tuple[str, str]:
    """与 SDK 同源的标的解析（shape > session；显式 market 最高优先）。

    返回 (market, canonical_symbol)；MCP 各工具据此选 runtime.client(market)
    与回显 meta.market，避免「SDK 推断成功而 MCP 报错/错报市场」。
    ``None`` / 空串不是标的，不 coerced 成字符串 "None"。
    """
    from wmshare.errors import UsageError
    from wmshare.symbols import resolve_symbol

    raw = "" if symbol is None else str(symbol).strip()
    if not raw:
        raise UsageError("symbol cannot be empty", code="symbol")
    res = resolve_symbol(raw, explicit_market=market,
                         session_market=runtime.market,
                         catalog=wmshare.load(), namespace=namespace)
    return _market(res.market), res.symbol


def _resolve_symbols(runtime: MCPRuntime, values: Sequence[str],
                     market: str | None = None,
                     *, namespace: str | None = None) -> tuple[str, list[str]]:
    """批量标的解析；同批必须同市场，返回 (market, canonical symbols)。"""
    from wmshare.errors import UsageError
    from wmshare.symbols import resolve_symbol

    raw = _unique_symbols(values)
    res = [resolve_symbol(str(value), explicit_market=market,
                          session_market=runtime.market,
                          catalog=wmshare.load(), namespace=namespace)
           for value in raw]
    markets = {_market(item.market) for item in res}
    if len(markets) != 1:
        raise UsageError(
            f"Batch symbols span multiple markets: {sorted(markets)}; call separately per market",
            code="market")
    return next(iter(markets)), [item.symbol for item in res]

# matched 语料类型强度（合并函数/接口双命中时取更强者；
# scenario/boundary 是场景级信号，不应被 name/target 弱命中覆盖）
_MATCHED_STRENGTH: dict[str, int] = {
    "name": 0, "code": 0, "target": 1, "cn": 2, "desc": 3,
    "scenario": 4, "boundary": 5,
}


def status(
    runtime: MCPRuntime,
    output: str = "sample",
    max_rows: int = 50,
) -> dict[str, Any]:
    """Return runtime, credentials, and catalog facts without reading secrets."""
    creds = credential_status()
    if runtime.credential_source == "request":
        # 托管模式：凭证状态必须如实反映「本次请求」（反代注入），绝不能把
        # 服务器侧 env 的凭证状态报给用户（那不是调用方要计费的账户）。
        bearer = request_bearer.get()
        if bearer:
            creds = {
                "configured": True,
                "source": "request",
                "mode": "mcp_token",
                "hint": "Credentials are injected by the hosted gateway after MCP Token validation; rotating the API Key or deleting the app invalidates the Token",
            }
        else:
            creds = {
                "configured": False,
                "source": "request",
                "mode": "public_pool",
                "hint": "No MCP Token supplied: anonymous requests use the shared public pool (shared quota, rate-limited by source IP, heavy calls may be rejected); sign in at open.winmale.com/mcp to generate an MCP Token and use your own app quota",
            }
    stats = wmshare.load().stats()
    data = {
        "server_version": wmshare.__version__,
        "market": runtime.market,
        "credentials": creds,
        "catalog": stats,
        "capabilities": {
            "friendly_apis": route_count(),
            "api_gateway": "wmshare_call(mode='api')",
            "cost_gateway": "wmshare_call(mode='cost', target=…, arguments={…})",
            "batchable_catalog_functions": len(batchable_catalog_functions()),
            "first_class_tools": len(TOOL_NAMES),
            "excluded_from_mcp": ["notice_poller", "long-running subscription"],
        },
        "setup": {
            "console": "open.winmale.com Open Platform -> My Applications",
            "command": "wmshare-mcp setup --client-id ... --client-secret-stdin --market cn"
            if runtime.credential_source == "env"
            else "Hosted mode needs no local setup; generate an MCP endpoint URL in the console and use it directly",
            "credential_path": creds.get("credential_path", ""),
        },
    }
    return success(runtime, data, output=output, max_rows=max_rows)


def search(
    runtime: MCPRuntime,
    query: str,
    kind: str = "all",
    market: str | None = None,
    limit: int = 10,
    output: str = "sample",
    max_rows: int = 20,
) -> dict[str, Any]:
    """Search offline catalog functions, metric codes, and symbols."""
    query = str(query).strip()
    if not query:
        raise ValueError("query cannot be empty")
    if kind not in ("all", "function", "metric", "symbol", "api"):
        raise ValueError("kind must be one of all/function/metric/symbol/api")
    if not 1 <= int(limit) <= 50:
        raise ValueError("limit must be between 1 and 50")
    selected_market = _market(market or runtime.market)
    cat = wmshare.load()
    fn_metric_hits: list[dict[str, Any]] = []
    if kind in ("all", "function", "metric", "api"):
        fn_metric_hits.extend(
            cat.search(query, kind="all" if kind == "all" else kind, limit=int(limit)))
    api_hits: list[dict[str, Any]] = []
    if kind in ("all", "api"):
        api_hits.extend(search_routes(query, int(limit)))
    fn_rows = [r for r in fn_metric_hits if r.get("kind") == "function"]
    # cat.search 新增的 kind=api 行（2026-12-25 组合面进目录检索）与
    # search_routes 结果按 target 去重合流：search_routes 行优先（带
    # catalog_function/recommended_tool 合同元数据），目录行补其在 words OR
    # 语义下独有的命中；两者语料同源（DOC_SPEC），matched/frag 口径一致。
    cat_api_rows = [r for r in fn_metric_hits if r.get("kind") == "api"]
    metric_rows = [r for r in fn_metric_hits
                   if r.get("kind") not in ("function", "api")]
    api_seen = {a.get("target") for a in api_hits}
    for r in cat_api_rows:
        if r.get("target") not in api_seen:
            api_hits.append(r)
    # 函数/接口双命中归并：同一门面既以目录函数（cat.search）又以 friendly API
    # （search_routes）命中时合并为一行——api 行为主（含 group/推荐门面），附
    # ``underlying`` 列，matched 取两层中更强的语料类型（场景/边界信号不应被
    # 弱命中覆盖）。函数命中而 friendly 面自身未命中检索词时，**配对面无条件
    # 拉入结果**——函数行命中即代表其 friendly 面相关，类目/导购列才能随行。
    # 未配对的函数行原样保留（无 friendly 面的实现函数）。
    fn_rows_by_name: dict[str, dict[str, Any]] = {}
    for row in fn_rows:
        fn_rows_by_name.setdefault(row["name"], row)
    merged_api: list[dict[str, Any]] = []
    unmatched_fn: list[dict[str, Any]] = []
    seen_api: set[int] = set()
    cat_fn_index = routes_by_catalog_function()
    for row in fn_rows:
        pair = [a for a in api_hits
                if (a.get("catalog_function")
                    or route_catalog_fn(a.get("domain") or "", a.get("method") or ""))
                == row["name"]]
        if pair:
            for a in pair:
                seen_api.add(id(a))
                a.setdefault("underlying", row["name"])
                merged_api.append(a)
            continue
        lift = [dict(a) for a in cat_fn_index.get(row["name"], [])]
        if lift:
            for a in lift:
                a["underlying"] = row["name"]
                a["matched"] = row.get("matched")
                a["terms_hit"] = row.get("terms_hit")
            merged_api.extend(lift)
            continue
        unmatched_fn.append(row)
    for a in merged_api:
        fn_row = fn_rows_by_name.get(a.get("underlying") or "")
        if fn_row:
            a["terms_hit"] = fn_row.get("terms_hit") or a.get("terms_hit")
            if fn_row.get("matched") and (
                    not a.get("matched")
                    or _MATCHED_STRENGTH.get(fn_row["matched"], 0)
                    > _MATCHED_STRENGTH.get(a["matched"], 0)):
                a["matched"] = fn_row["matched"]
    pure_api = [a for a in api_hits if id(a) not in seen_api]
    hits: list[dict[str, Any]] = merged_api + unmatched_fn + metric_rows + pure_api
    if kind in ("all", "symbol"):
        sym_market = _resolve_target(runtime, query, market)[0] \
            if not market else selected_market
        for row in cat.symbols_search(query, market=sym_market,
                                      limit=int(limit)):
            hits.append({"kind": "symbol", **row})
    hits = hits[:int(limit)]
    # 指标命中行并入目录元数据（group/markets/量级界/unit）——「检索即带口径」：
    # 模型拿到码的同时拿到量级界，省一次 contract 往返（字段缺失留空不伪造）。
    for row in hits:
        if isinstance(row, dict) and row.get("kind") == "metric" and "group" not in row:
            meta = cat.metric(str(row.get("code") or ""))
            if meta:
                row["group"] = meta.get("group")
                row["markets"] = meta.get("markets")
                row["range"] = meta.get("range")
                if meta.get("unit"):
                    row["unit"] = meta["unit"]
    # 空结果不再静默 ok:true（2026-12-25 实测：整句查询 18 意图全空且无提示，
    # 是 AI 路由第一杀手）——给可执行的换词建议（frags 里语料 df 最低的词）。
    extra_meta: dict[str, Any] = {}
    if not hits:
        suggest = cat.search_suggest(query)
        if suggest:
            extra_meta["hint"] = (
                f"No hits; try splitting into keywords (try: {' / '.join(suggest)}), "
                "or use wmshare_search(kind='function') for functions and kind='api' for facades"
            )
        else:
            extra_meta["hint"] = ("No hits; try a more general term or split into multiple words (e.g. 'dividend history'), "
                                  "or look up symbols directly with wmshare_symbols")
    return success(runtime, hits, output=output, max_rows=max_rows,
                   query=query, kind=kind, market=selected_market, **extra_meta)


def contract(
    runtime: MCPRuntime,
    name: str,
    kind: str = "function",
    output: str = "sample",
    max_rows: int = 50,
) -> dict[str, Any]:
    """Return the offline contract for a function or curated metric code."""
    cat = wmshare.load()
    if kind == "function":
        # 内部命名空间（INTERNAL_CATALOG_NS）不给合同：它是实现细节，给出合同
        # 等于引导 Agent 直接调内部函数。机制为未来内部域保留——2026-12-09 起
        # 集合为空（rptdom 公开化，合同照常提供）。
        if is_internal_name(str(name)):
            raise CatalogError(
                f"{name} is an internal implementation function and has no public contract; "
                "use cli.statements.balance/income/cashflow/indicators/audit for statements and audit, "
                "or wmshare_search(kind='api') to find friendly APIs")
        data = cat.function(str(name))
    elif kind == "api":
        data = route_contract(str(name))
    elif kind == "metric":
        code = str(name)
        metric = cat.metric(code)
        if metric is None:
            raise CatalogError(f"Unknown metric {code!r}; search for metric codes with wmshare_search first")
        data = {"meta": cat.metric_meta(code) or {}, **metric}
    else:
        raise ValueError("kind must be one of function/metric/api")
    return success(runtime, data, output=output, max_rows=max_rows,
                   target_kind=kind, name=str(name))


def symbols(
    runtime: MCPRuntime,
    query: str,
    market: str | None = None,
    limit: int = 20,
    output: str = "sample",
    max_rows: int = 20,
) -> dict[str, Any]:
    """Resolve company names, pinyin, aliases, or codes to symbols.

    命中已换码标的（北交所 43/83/87xxx → 92xxxx）的行多一个 ``canonical``：
    离线代码表是与生产同源的冻结快照保底数据，仍是旧码；**取数请优先用
    canonical**——用旧码调数据参数会读到换码前的冻结档且不报错。
    """
    if not 1 <= int(limit) <= 50:
        raise ValueError("limit must be between 1 and 50")
    selected_market = _resolve_target(runtime, query, market)[0]
    rows = wmshare.load().symbols_search(
        str(query), market=selected_market, limit=int(limit)
    )
    return success(runtime, rows, output=output, max_rows=max_rows,
                   query=str(query), market=selected_market)


def quote(
    runtime: MCPRuntime,
    symbols: list[str],
    market: str | None = None,
    live: bool = True,
    output: str = "sample",
    max_rows: int = 50,
) -> dict[str, Any]:
    """Fetch one or more latest/realtime quotes without per-symbol loops."""
    selected_market, symbols = _resolve_symbols(runtime, symbols, market)
    cli = runtime.client(selected_market)
    meta: dict[str, Any] = {}
    if len(symbols) == 1:
        if live:
            data = cli.kline.live(symbols[0])
        else:
            data = cli.kline.snapshot(symbols[0])
    elif live:
        raw = cli.kline.batch_live(symbols)
        data = [
            {"symbol": symbol, **value} if isinstance(value, dict)
            else {"symbol": symbol, "value": value}
            for symbol, value in raw.items()
        ]
        meta = {"requests": 1, "requested": len(symbols)}
    else:
        result = cli.call_batch("kline.snapshot", symbols)
        data = flatten_batch(result)
        meta = batch_meta(result)
    return success(runtime, data, output=output, max_rows=max_rows,
                   live=live, market=selected_market, **meta)


def history(
    runtime: MCPRuntime,
    symbol: str,
    market: str | None = None,
    n: int | None = None,
    adj: str | None = None,
    begin: str | None = None,
    end: str | None = None,
    output: str = "sample",
    max_rows: int = 200,
) -> dict[str, Any]:
    """Fetch a daily bar series with SDK date/unit guards preserved."""
    if adj not in (None, "qfq", "hfq"):
        raise ValueError("adj must be None/qfq/hfq")
    if n is not None and (isinstance(n, bool) or not 1 <= int(n) <= 10000):
        raise ValueError("n must be between 1 and 10000")
    selected_market, resolved_symbol = _resolve_target(runtime, symbol, market)
    cli = runtime.client(selected_market)
    data = cli.kline.bars(
        resolved_symbol, n=None if n is None else int(n), adj=adj,
        begin=begin, end=end,
    )
    return success(runtime, data, output=output, max_rows=max_rows,
                   symbol=resolved_symbol, adj=adj, begin=begin, end=end,
                   market=selected_market)


def metrics(
    runtime: MCPRuntime,
    symbol: str,
    codes: list[str],
    market: str | None = None,
    output: str = "sample",
    max_rows: int = 200,
) -> dict[str, Any]:
    """Validate curated metric codes against the offline catalog, then fetch."""
    codes = list(dict.fromkeys(str(code) for code in codes if str(code).strip()))
    if not codes:
        raise ValueError("codes cannot be empty")
    if len(codes) > 100:
        raise ValueError("At most 100 metric codes per call; split larger lists into batches")
    cat = wmshare.load()
    missing = [code for code in codes if cat.metric(code) is None]
    if missing:
        raise CatalogError(f"Unknown metric {missing}; confirm metric codes with wmshare_search first")
    selected_market, resolved_symbol = _resolve_target(runtime, symbol, market)
    data = runtime.client(selected_market).indicator.metrics(resolved_symbol, codes)
    return success(runtime, data, output=output, max_rows=max_rows,
                   symbol=resolved_symbol, codes=codes,
                   market=selected_market)


def company(
    runtime: MCPRuntime,
    symbol: str,
    market: str | None = None,
    include: Sequence[str] | None = None,
    years: int = 3,
    limit: int = 20,
    output: str = "sample",
    max_rows: int = 200,
) -> dict[str, Any]:
    """Fetch a compact research package from high-level friendly APIs."""
    include = list(include or ["profile", "income", "indicators", "dividend", "notices"])
    unknown = [item for item in include if item not in COMPANY_BLOCKS]
    if unknown:
        raise ValueError(f"include does not support {unknown}; choose from {COMPANY_BLOCKS}")
    if not 1 <= int(years) <= 10:
        raise ValueError("years must be between 1 and 10")
    if not 1 <= int(limit) <= 100:
        raise ValueError("limit must be between 1 and 100")
    selected_market, resolved_symbol = _resolve_target(runtime, symbol, market)
    cli = runtime.client(selected_market)
    blocks: dict[str, Any] = {}
    if "profile" in include:
        blocks["profile"] = cli.info.profile(resolved_symbol)
    if "income" in include:
        blocks["income"] = cli.statements.income(resolved_symbol, years=int(years))
    if "balance" in include:
        blocks["balance"] = cli.statements.balance(resolved_symbol, years=int(years))
    if "cashflow" in include:
        blocks["cashflow"] = cli.statements.cashflow(resolved_symbol, years=int(years))
    if "indicators" in include:
        codes = ["$PE_TTM_LAST", "$BONUS_TTM_RATE_LAST"]
        blocks["indicators"] = cli.indicator.metrics(resolved_symbol, codes)
    if "dividend" in include:
        blocks["dividend"] = cli.dividend.history(resolved_symbol, limit=int(limit))
    if "notices" in include:
        blocks["notices"] = cli.notice.list(resolved_symbol, limit=int(limit))
    data = {"symbol": resolved_symbol, "blocks": blocks}
    return success(runtime, data, output=output, max_rows=max_rows,
                   symbol=resolved_symbol, include=include, market=selected_market)


def screen(
    runtime: MCPRuntime,
    action: str,
    symbol: str | None = None,
    test: str | None = None,
    params: dict[str, Any] | None = None,
    idx: str | None = None,
    industry: str | None = None,
    limit: int = 20,
    desc: bool = True,
    where: str | None = None,
    output: str = "sample",
    max_rows: int = 100,
    normalize_last: bool = True,
) -> dict[str, Any]:
    """Expose screener facts without turning Agent output into local loops."""
    if not 1 <= int(limit) <= 100:
        raise ValueError("limit must be between 1 and 100")
    cli = runtime.client()
    p = dict(params or {})
    if action == "boolean":
        tests = {
            "limit_up": cli.screener.screen_limit_up,
            "limit_down": cli.screener.screen_limit_down,
            "above_ma20": cli.screener.screen_above_ma20,
            "ma60_up": cli.screener.screen_ma60_up,
            "breakout_ma20": cli.screener.screen_breakout_ma20,
            "momentum_20d": cli.screener.screen_momentum_20d,
            "pullback_20d": cli.screener.screen_pullback_20d,
            "volume_spike": cli.screener.screen_volume_spike,
        }
        if test not in tests:
            raise ValueError(f"test must be one of {sorted(tests)}")
        if symbol is None:
            raise ValueError("action=boolean requires symbol")
        data = {"symbol": str(symbol), "test": test, "value": tests[test](str(symbol), **p)}
    elif action == "breadth_summary":
        data = cli.screener.index_breadth_summary(idx=idx)
    elif action == "breadth_bins":
        data = cli.screener.index_breadth_bins(idx=idx)
    elif action == "breadth_industries":
        data = cli.screener.index_breadth_bin_industries(idx=idx)
    elif action == "top_movers":
        data = cli.screener.index_top_movers(limit=int(limit), desc=desc, idx=idx)
    elif action == "query":
        if not where:
            raise ValueError("action=query requires where (e.g. \"$ROE_TTM_LAST > 0.15\")")
        query_kwargs = dict(
            order=p.get("order"), desc=bool(p.get("desc", desc)),
            limit=int(limit), offset=int(p.get("offset") or 0),
            fields=p.get("fields"), idx=idx,
        )
        if not normalize_last:
            query_kwargs["normalize_last"] = False
        data = cli.screener.query(where, **query_kwargs)
    elif action == "industries":
        data = cli.stocks.industries()
    elif action == "industry_members":
        if industry is None:
            raise ValueError("action=industry_members requires industry")
        data = cli.stocks.industry_members(industry, top_n=int(limit))
    else:
        raise ValueError("Unsupported action")
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, test=test)


def disclosures(
    runtime: MCPRuntime,
    kind: str = "notice",
    symbol: str | None = None,
    market: str | None = None,
    window: str = "3m",
    keyword: str = "",
    begin: str | None = None,
    end: str | None = None,
    limit: int = 20,
    output: str = "sample",
    max_rows: int = 100,
) -> dict[str, Any]:
    """Fetch disclosure families through their curated friendly APIs."""
    if kind not in ("notice", "filing", "forecast", "dividend", "workout"):
        raise ValueError("kind must be one of notice/filing/forecast/dividend/workout")
    if bool(begin) != bool(end):
        raise ValueError("begin and end must be provided together")
    if (begin or end) and (kind != "notice" or not symbol):
        raise ValueError("begin/end are currently supported only for single-symbol notice queries")
    if not 1 <= int(limit) <= 100:
        raise ValueError("limit must be between 1 and 100")
    if symbol:
        selected_market, resolved_symbol = _resolve_target(runtime, symbol, market)
    else:
        selected_market = _market(market or runtime.market)
        resolved_symbol = None
    cli = runtime.client(selected_market)
    if kind == "notice":
        if resolved_symbol:
            if begin and end:
                data = cli.notice.find(resolved_symbol, str(begin), str(end),
                                       keyword=keyword, limit=int(limit))
            else:
                data = cli.notice.list(resolved_symbol, window=window, keyword=keyword,
                                       limit=int(limit))
        else:
            data = cli.notice.recent(window=window, keyword=keyword, limit=int(limit))
    elif kind == "filing":
        if not resolved_symbol:
            raise ValueError("filing query requires symbol")
        if selected_market == "us":
            # 美股定期/临时披露清单走 SEC 申报面（清单+原文 url；非正文/XBRL）
            data = cli.intl.query_filings(resolved_symbol, limit=int(limit))
        else:
            data = cli.filings.list(resolved_symbol, limit=int(limit))
    elif kind == "forecast":
        if not resolved_symbol:
            raise ValueError("forecast query requires symbol")
        data = cli.forecast.yjyg(resolved_symbol, limit=int(limit))
    elif kind == "dividend":
        if not resolved_symbol:
            raise ValueError("dividend query requires symbol")
        data = cli.dividend.history(resolved_symbol, limit=int(limit))
    else:
        data = cli.workout.query(resolved_symbol) if resolved_symbol else cli.workout.board()
    return success(runtime, data, output=output, max_rows=max_rows,
                   kind=kind, symbol=symbol, window=window,
                   market=selected_market)


def batch(
    runtime: MCPRuntime,
    function: str,
    symbols: list[str],
    market: str | None = None,
    batch_size: int | None = None,
    on_batch_error: str = "skip",
    params: dict[str, Any] | None = None,
    raw: bool = False,
    units: str = "base",
    output: str = "sample",
    max_rows: int = 200,
) -> dict[str, Any]:
    """Batch a catalog function while preserving per-batch progress on 429."""
    symbols = _unique_symbols(symbols)
    if not symbols:
        raise ValueError("symbols cannot be empty")
    if on_batch_error not in ("raise", "skip"):
        raise ValueError("on_batch_error must be raise/skip")
    if batch_size is not None and (isinstance(batch_size, bool) or not 1 <= int(batch_size) <= 500):
        raise ValueError("batch_size must be between 1 and 500")
    function_name = str(function)
    # 与 call() 同一道闸：batch 也是通用网关，内部名/internal:true 不得经此触达
    # （batch 按标的逐票计费，缺口后果比单发更大）。拦截必须在 runtime.client()
    # 之前——失败要发生在任何网络请求之前。
    if is_internal_name(function_name):
        raise CatalogError(
            f"{function_name} is an internal implementation function and cannot be batch-called through the MCP gateway; "
            "use wmshare_search(kind='api') to find friendly APIs")
    fn = wmshare.load().function(function_name)  # fail before any network request
    if fn.get("internal"):
        raise CatalogError(
            f"{function_name} is marked internal:true and is not exposed publicly; use a friendly API instead")
    if units not in ("base", "native"):
        raise ValueError("units must be base/native")
    batch_params = dict(params or {})
    forbidden = sorted(set(batch_params) & {"_df", "_raw", "_units"})
    if forbidden:
        raise ValueError(f"Passing SDK private options {forbidden} via params is forbidden; use the tool's raw/units options")
    selected_market, canonical_symbols = _resolve_symbols(
        runtime, symbols, market,
        namespace=function_name.split(".", 1)[0])
    symbols = canonical_symbols
    cli = runtime.client(selected_market)
    collected = BatchResult()
    done = 0
    try:
        for part in cli.batch_iter(
            str(function), symbols, batch_size=batch_size,
            on_batch_error=on_batch_error,
            _raw=raw,
            _units=units,
            **batch_params,
        ):
            collected.results.update(part.results)
            collected.errors.update(part.errors)
            collected.error_details.update(part.error_details)
            collected.requests += part.requests
            collected.requested += part.requested
            done += part.requested
    except LimitError as exc:
        retry_after = getattr(exc, "retry_after", None)
        resume = symbols[done:] if 0 <= done <= len(symbols) else symbols
        resume_truncated = len(resume) > MAX_ROWS
        meta_extra = {
            "completed": min(done, len(symbols)),
            "resume_symbols_total": len(resume),
            "resume_start": min(done, len(symbols)),
            "resume_symbols_truncated": resume_truncated,
            "resume_symbols": resume[:MAX_ROWS],
            "retry_after_seconds": retry_after,
            "next_action": (
                "After the rate-limit window, resume from the failed position with symbols[resume_start:] or resume_symbols; "
                "do not blindly retry the whole batch"
            ),
        }
        response = success(runtime, collected, output=output, max_rows=max_rows,
                           function=str(function), market=selected_market,
                           raw=raw, units=units,
                           **batch_meta(collected), **meta_extra)
        response["ok"] = False
        response["partial"] = True
        response["error"] = {
            "kind": "LimitError",
            "code": "rate_limited",
            "message": str(exc),
            "fix": ["After waiting, resume remaining symbols from resume_start; do not retry already completed symbols"],
        }
        return response
    return success(runtime, collected, output=output, max_rows=max_rows,
                   function=str(function), market=selected_market,
                   raw=raw, units=units,
                   **batch_meta(collected))


def call(
    runtime: MCPRuntime,
    target: str,
    arguments: dict[str, Any] | None = None,
    market: str | None = None,
    mode: str = "catalog",
    raw: bool = False,
    units: str = "base",
    output: str = "sample",
    max_rows: int = 100,
) -> dict[str, Any]:
    """Controlled fallback for catalog functions and all friendly SDK APIs."""
    if units not in ("base", "native"):
        raise ValueError("units must be base/native")
    target_name = str(target)
    args = dict(arguments or {})
    array_keys = ("symbols", "syms", "codes", "cal_codes")
    _sym_key = next((k for k in ("symbol", "sym", "stk", "stock_code", "code")
                     if isinstance(args.get(k), str) and args[k].strip()), None)
    _array_key = next((k for k in array_keys
                       if isinstance(args.get(k), list) and args[k]), None)
    if _sym_key is not None:
        selected_market, canonical_symbol = _resolve_target(
            runtime, args[_sym_key], market,
            namespace=target_name.split(".", 1)[0])
        args[_sym_key] = canonical_symbol
    elif _array_key is not None:
        selected_market, canonical_symbols = _resolve_symbols(
            runtime, args[_array_key], market,
            namespace=target_name.split(".", 1)[0])
        args[_array_key] = canonical_symbols
    else:
        selected_market = _market(market or runtime.market)
    # 内部实现名不得经通用网关触达：contract/resource 已挡，call 是最后一个缺口。
    # 复用 catalog.is_internal_name 单一事实源（集合现为空——rptdom 已公开化）。
    if is_internal_name(target_name):
        raise CatalogError(
            f"{target_name} is an internal implementation function and cannot be called through the MCP gateway; "
            "use wmshare_search(kind='api') to find friendly APIs, or wmshare_contract to check the contract")
    fn = None
    if mode in ("catalog", "cost"):
        # internal:true 的 fmt_* 等辅助函数按模式补查；cost 也必须在
        # runtime.client() 之前拦，失败才发生在任何取数之前（且离线可测）。
        fn = wmshare.load().function(target_name)
        if fn.get("internal"):
            raise CatalogError(
                f"{target_name} is marked internal:true and is not exposed publicly; use a friendly API instead")
    if mode == "api":
        cli = runtime.client(selected_market)
        data = invoke_api(
            cli, str(target), args, market=selected_market,
            raw=raw, units=units,
        )
        # 事后计量：把单次消耗暴露给 LLM，并让超预算调用显式报错。
        # 上限由部署方通过 WMSHARE_MCP_MAX_EC 设定，不是 tool 参数。
        ec_cost = getattr(cli, "last_ec_cost", None)
        if isinstance(ec_cost, int) and ec_cost > runtime.max_ec_per_call:
            raise LimitError(
                f"{target} consumed {ec_cost} EC in one call, exceeding the MCP per-call cap "
                f"{runtime.max_ec_per_call}; narrow the request or use the local SDK",
                code="ec_budget")
        note = getattr(cli, "last_market_note", None)
        meta: dict[str, Any] = dict(
            target=str(target), mode=mode, raw=raw, units=units,
            market=selected_market, ec_cost=ec_cost)
        if note:
            meta["market_note"] = note
        return success(runtime, data, output=output, max_rows=max_rows, **meta)
    if mode == "cost":
        # 2.0 计费透明度：调用前预估 EC 区间（估算值；不发起取数请求）。
        est = runtime.client(selected_market).cost_estimate(str(target), **args)
        return success(runtime, est, output="sample", max_rows=100,
                       target=str(target), mode=mode, market=selected_market)
    if mode != "catalog":
        raise ValueError("mode must be one of catalog/api/cost")
    assert fn is not None  # mode=="catalog" 必经上方目录加载（internal 检查已过）
    allowed = {
        item["name"] for item in (
            fn.get("params") or wmshare.load().inventory_params(target_name) or []
        )
    }
    forbidden = sorted(set(args) & {"_df", "_raw", "_units"})
    if forbidden:
        raise ValueError(f"Passing SDK private options {forbidden} via arguments is forbidden; use the tool's raw/units options")
    unknown = sorted(set(args) - allowed)
    if unknown:
        raise ValueError(f"Unknown parameters {unknown}; catalog contract parameters are {sorted(allowed)}")
    cli = runtime.client(selected_market)
    data = cli.call(
        str(target), _raw=raw, _units=units, **args
    )
    note = getattr(cli, "last_market_note", None)
    meta = dict(target=str(target), mode=mode, raw=raw, units=units,
                market=selected_market)
    if note:
        meta["market_note"] = note
    return success(runtime, data, output=output, max_rows=max_rows, **meta)



def _optional_limit(value: int, upper: int = 100) -> int:
    if isinstance(value, bool) or not 1 <= int(value) <= upper:
        raise ValueError(f"limit must be between 1 and {upper}")
    return int(value)


def _required_date_pair(begin: str | None, end: str | None) -> tuple[str | None, str | None]:
    if bool(begin) != bool(end):
        raise ValueError("begin and end must be provided together")
    return begin, end


def statement(
    runtime: MCPRuntime,
    action: str,
    symbol: str | None = None,
    market: str | None = None,
    kind: str = "income",
    years: int = 5,
    code: str | None = None,
    period: str | None = None,
    hist_years: int | None = 0,
    with_quote: bool = True,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """Fetch curated statement views: three statements + audit + notes/policies."""
    if action not in STATEMENT_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(STATEMENT_ACTIONS)}")
    if symbol is None or not str(symbol).strip():
        raise ValueError(f"statement.{action} requires symbol")
    selected_market, resolved_symbol = _resolve_target(runtime, symbol, market)
    cli = runtime.client(selected_market)
    if action in {"income", "balance", "cashflow", "indicators"}:
        data = getattr(cli.statements, action)(resolved_symbol, years=int(years))
    elif action == "audit":
        data = cli.statements.audit(resolved_symbol)
    elif action == "notes":
        note_key = str(code or "").strip()
        if not note_key:
            raise ValueError(
                "notes requires code: a note line-item catalog code (e.g. MFNS/IO/PPE) or the Chinese line-item name")
        data = cli.statements.notes(resolved_symbol, note_key,
                                    period=period)
    elif action == "notes_index":
        data = cli.statements.notes_index(resolved_symbol)
    elif action == "ops":
        dom = str(code or "").strip()
        if not dom:
            raise ValueError(
                "ops requires code: an operations domain name (e.g. ops.reserves / "
                "ops.production_sales—enumerate available domains with SDK statements.ops_domains())")
        year_list: list[int] | None = None
        ps = str(period or "").strip()
        if ps:
            year_list = [int(y) for y in ps.replace("，", ",").split(",")
                         if y.strip().isdigit()]
        data = cli.statements.ops(resolved_symbol, dom,
                                  years=year_list)
    else:  # policies
        data = cli.statements.policies(resolved_symbol, period=period,
                                       hist_years=int(hist_years or 0),
                                       with_quote=bool(with_quote))
    amount_meta = (
        statement_amount_meta(selected_market)
        if action in {"income", "balance", "cashflow", "indicators"}
        else {}
    )
    return success(runtime, data, output=output, max_rows=max_rows,
                   **amount_meta,
                   action=action, kind=kind, symbol=symbol,
                   market=selected_market)


def segments(
    runtime: MCPRuntime,
    action: str,
    symbol: str | None = None,
    market: str | None = None,
    source: str = "clean",
    limit: int = 20,
    dimension: str = "business",
    n: int = 11,
    years: list[int] | None = None,
    sampling: str = "annual",
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """Fetch coverage/period/snapshot/history segment views."""
    if action not in SEGMENT_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(SEGMENT_ACTIONS)}")
    if action == "snapshot":
        limit = _optional_limit(limit)
    if symbol is not None:
        selected_market, resolved_symbol = _resolve_target(runtime, symbol, market)
        symbol_value = resolved_symbol
    else:
        selected_market = _market(market or runtime.market)
        symbol_value = _symbol(action, symbol, allow_empty=False)
    cli = runtime.client(selected_market)
    if action == "snapshot":
        data = cli.segments.snapshot(symbol_value, source=source)
    elif action == "coverage":
        data = cli.segments.coverage(symbol_value)
    elif action == "periods":
        data = cli.segments.periods(symbol_value)
    elif action == "history":
        # 多期序列：dimension/n/years/sampling 是本 action 专属参数，
        # source 不适用（行内 source 判别列自证 clean/raw 口径）。
        data = cli.segments.history(
            symbol_value, dimension=dimension, n=n, years=years,
            sampling=sampling, limit=limit,
        )
    else:  # pragma: no cover
        raise AssertionError(action)
    # meta.source 是信封的数据源标记（SOURCE 常量），不能被 segments 的
    # 清洗口径参数 source="clean"/"raw" 覆盖；回显改用 segment_source。
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, symbol=symbol_value, segment_source=source,
                   market=selected_market)


def dividend(
    runtime: MCPRuntime,
    action: str,
    symbol: str | None = None,
    market: str | None = None,
    limit: int | None = None,
    begin: str | None = None,
    end: str | None = None,
    window: str = "3y",
    min_yield: float | None = None,
    payout_min: float | None = None,
    payout_max: float | None = None,
    min_pct: float | None = None,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """Fetch dividend history, TTM metrics, window stats, and quality screens."""
    if action not in DIVIDEND_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(DIVIDEND_ACTIONS)}")
    if symbol is not None:
        selected_market, resolved_symbol = _resolve_target(runtime, symbol, market)
    else:
        selected_market = _market(market or runtime.market)
        resolved_symbol = None
    cli = runtime.client(selected_market)
    if action == "history":
        begin, end = _required_date_pair(begin, end)
        if limit is not None:
            _optional_limit(limit, 1000)
        data = cli.dividend.history(
            _symbol(action, resolved_symbol), limit=limit, begin=begin, end=end
        )
    elif action == "last":
        data = cli.dividend.last(_symbol(action, resolved_symbol))
    elif action == "dps":
        data = cli.dividend.dps(_symbol(action, resolved_symbol))
    elif action == "yield_ttm":
        data = cli.dividend.yield_ttm(_symbol(action, resolved_symbol))
    elif action == "payout_ttm":
        data = cli.dividend.payout_ttm(_symbol(action, resolved_symbol))
    elif action == "window_stats":
        data = cli.dividend.window_stats(_symbol(action, resolved_symbol), window=window)
    elif action == "screen_quality":
        data = cli.dividend.screen_quality(
            _symbol(action, resolved_symbol), min_yield=min_yield,
            payout_min=payout_min, payout_max=payout_max,
        )
    elif action == "screen_high_yield":
        data = cli.dividend.screen_high_yield(
            _symbol(action, resolved_symbol), min_yield=min_yield
        )
    else:
        data = cli.dividend.screen_undervalued_yield(
            _symbol(action, resolved_symbol), min_yield=min_yield, min_pct=min_pct
        )
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action,
                   symbol=resolved_symbol if resolved_symbol is not None else symbol,
                   window=window,
                   market=selected_market)


def estimates(
    runtime: MCPRuntime,
    action: str,
    symbol: str | None = None,
    market: str | None = None,
    limit: int = 8,
    report_type: str = "stock",
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """Fetch forecasts, ratings, reports (stock/industry/strategy/macro), and scheduled disclosure events."""
    if action not in ESTIMATE_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(ESTIMATE_ACTIONS)}")
    limit = _optional_limit(limit)
    _rt = (report_type or "stock").strip().lower()
    _symbol_optional = action == "reports" and _rt in ("strategy", "macro")
    if symbol is not None:
        selected_market, resolved_symbol = _resolve_target(runtime, symbol, market)
        symbol_value = resolved_symbol
    else:
        selected_market = _market(market or runtime.market)
        symbol_value = _symbol(action, symbol, allow_empty=_symbol_optional)
    cli = runtime.client(selected_market)
    if action == "forecast":
        data = cli.estimates.query_forecast(symbol_value, limit=limit)
    elif action == "forecast_detail":
        data = cli.estimates.query_forecast_detail(symbol_value, limit=limit)
    elif action == "rating":
        data = cli.estimates.query_rating(symbol_value, limit=limit)
    elif action == "reports":
        data = cli.estimates.query_reports(symbol_value, limit=limit,
                                           report_type=_rt)
    elif action == "disclosure_history":
        data = cli.forecast.disclosure_history(symbol_value, limit=limit)
    elif action == "next_disclosure":
        data = cli.forecast.next_disclosure(symbol_value)
    elif action == "yjkb":
        data = cli.forecast.yjkb(symbol_value, limit=limit)
    elif action == "yjkb_latest":
        data = cli.forecast.yjkb_latest(symbol_value)
    elif action == "yjyg":
        data = cli.forecast.yjyg(symbol_value, limit=limit)
    else:
        data = cli.forecast.yjyg_latest(symbol_value)
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, symbol=symbol_value, market=selected_market)


def _corporate_call(cli: Any, action: str, symbol: str | None,
                    limit: int | None, annual: int | None, sampling: str | None) -> Any:
    fn = getattr(cli.equity, action)
    sig_kwargs: dict[str, Any] = {}
    if limit is not None:
        sig_kwargs["limit"] = limit
    if annual is not None:
        sig_kwargs["annual"] = annual
    if sampling is not None:
        sig_kwargs["sampling"] = sampling
    if symbol is not None:
        sig_kwargs["symbol"] = symbol
    try:
        return fn(**sig_kwargs)
    except TypeError as exc:
        raise ValueError(f"Invalid parameter combination for action={action}: {exc}") from exc


def corporate(
    runtime: MCPRuntime,
    action: str,
    symbol: str | None = None,
    market: str | None = None,
    limit: int = 20,
    annual: int | None = None,
    sampling: str | None = None,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """Fetch equity governance and ownership facts without inventing catalog names."""
    if action not in CORPORATE_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(CORPORATE_ACTIONS)}")
    limit = _optional_limit(limit)
    if action.endswith("_at"):
        if annual is None or sampling is None:
            raise ValueError(f"action={action} requires both annual and sampling")
        symbol = _symbol(action, symbol, allow_empty=False)
        selected_market, symbol = _resolve_target(runtime, symbol, market)
    elif action in {"query_pledge_industry", "query_pledge_market", "query_pledge_org"}:
        symbol = None
        selected_market = _market(market or runtime.market)
    else:
        symbol = _symbol(action, symbol, allow_empty=False)
        selected_market, symbol = _resolve_target(runtime, symbol, market)
    cli = runtime.client(selected_market)
    data = _corporate_call(cli, action, symbol, limit, annual, sampling)
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, symbol=symbol, market=selected_market)


def market(
    runtime: MCPRuntime,
    domain: str,
    action: str,
    symbol: str | None = None,
    market: str | None = None,
    key: str | None = None,
    n: int | None = None,
    begin: str | None = None,
    end: str | None = None,
    points: int | None = None,
    sort_by: str | None = None,
    top_n: int | None = None,
    metric: str = "pe",
    window: str = "3y",
    level: int | None = None,
    trig: float | None = None,
    src: str | None = None,
    date: str | None = None,
    name: str | None = None,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """Fetch minute, historical minute bars, moneyflow, margin, CBond, index,
    valuation, and universe facts.

    kline/minute 与 kline/min_bars 三市场同入口（cn/hk/us；ETF 与股票同一
    seal 链路、从上线日起累积；2026-12-08 起三市场 seal 档带采样 OHLC，
    最近 5 日缺 OHLC 按需回补；live/bars_live 仍仅股票）。
    """
    if domain not in MARKET_DOMAINS:
        raise ValueError(f"domain must be one of {'/'.join(MARKET_DOMAINS)}")
    allowed_actions = MARKET_ACTIONS[domain]
    if action not in allowed_actions:
        raise ValueError(f"action for domain={domain} must be one of {'/'.join(allowed_actions)}")
    if symbol is not None:
        selected_market, _resolved = _resolve_target(
            runtime, symbol, market, namespace=domain)
        symbol = _resolved
    else:
        selected_market = _market(market or runtime.market)
    cli = runtime.client(selected_market)
    if begin is not None or end is not None:
        begin, end = _required_date_pair(begin, end)
    if domain == "kline" and action == "minute":
        data = cli.kline.min1(_symbol(action, symbol))
    elif domain == "kline" and action == "min_bars":
        # 历史 seal 档分时包：date 缺省=最新已 seal 交易日；MAP {trading_day, bars,...}
        data = cli.kline.min_bars(_symbol(action, symbol), day=date)
    elif domain == "kline" and action == "is_etf":
        data = {"symbol": _symbol(action, symbol), "is_etf": bool(cli.kline.is_etf(_symbol(action, symbol)))}
    elif domain == "moneyflow" and action == "bars":
        data = cli.moneyflow.bars(_symbol(action, symbol), n=n, begin=begin, end=end)
    elif domain == "moneyflow":
        data = getattr(cli.moneyflow, action)(_symbol(action, symbol))
    elif domain == "margin" and action == "query":
        data = cli.margin.query(_symbol(action, symbol), limit=_optional_limit(n or 20))
    elif domain == "cbond" and action == "universe":
        data = cli.cbond.universe_codes()
    elif domain == "cbond" and action == "latest_quotes":
        data = cli.cbond.latest_quotes()
    elif domain == "cbond" and action == "of_stock":
        data = cli.cbond.of_stock(_symbol(action, symbol))
    elif domain == "cbond" and action == "query":
        data = cli.cbond.query(_symbol(action, symbol))
    elif domain == "cbond" and action == "call_hits":
        if trig is None:
            raise ValueError("cbond.call_hits requires trig")
        data = cli.cbond.call_hits(_symbol(action, symbol), float(trig))
    elif domain == "cbond" and action == "kline_window":
        if n is None or isinstance(n, bool) or not 1 <= int(n) <= 10000:
            raise ValueError("cbond.kline_window requires n, and n must be between 1 and 10000")
        data = cli.cbond.kline_window(_symbol(action, symbol), n=int(n))
    elif domain == "index" and action == "keys":
        data = cli.index.keys()
    elif domain == "index" and action in {"members", "weights"}:
        if key is None:
            raise ValueError(f"index.{action} requires key; list available keys with action=keys first")
        data = getattr(cli.index, action)(key, sort_by=sort_by, top_n=top_n)             if action == "members" else cli.index.weights(key, top_n=top_n)
    elif domain == "index" and action == "valuation":
        if key is None:
            raise ValueError("index.valuation requires key; list available keys with action=keys first")
        data = cli.index.valuation(key, points=points)
    elif domain == "index" and action == "trend":
        if key is None:
            raise ValueError("index.trend requires key; list available keys with action=universe_keys first")
        data = cli.index.trend(key, window=window)
    elif domain == "index" and action == "universe_keys":
        data = cli.index.universe_keys()
    elif domain == "valuation":
        data = cli.valuation.hist_stats(
            _symbol(action, symbol), metric=metric, window=window
        )
    elif domain == "stocks" and action == "limit_price":
        data = cli.stocks.limit_price(_symbol(action, symbol))
    elif domain == "stocks" and action == "limit_prices":
        data = cli.stocks.limit_prices()
    elif domain == "stocks" and action == "limit_price_history":
        data = cli.stocks.limit_price_history(
            _symbol(action, symbol), n=n, begin=begin, end=end)
    elif domain == "stocks" and action == "suspend_history":
        data = cli.stocks.suspend_history(_symbol(action, symbol),
                                          begin=begin or "", end=end or "")
    elif domain == "stocks" and action == "name_history":
        data = cli.stocks.name_history(_symbol(action, symbol))
    elif domain == "stocks" and action == "lifecycle":
        data = cli.stocks.lifecycle(_symbol(action, symbol))
    elif domain == "board" and action == "concepts_of":
        data = cli.board.concepts_of(_symbol(action, symbol))
    elif domain == "board" and action == "concept_members":
        if not name:
            raise ValueError("board.concept_members requires name (concept name, e.g. 白酒)")
        data = cli.board.concept_members(name, limit=n or 100)
    elif domain == "board" and action == "concept_list":
        data = cli.board.concept_list(limit=n or 0)
    elif domain == "board" and action in ("highlow", "highlow_low"):
        # 盘口异动：hi60（action=highlow）/ lo60（action=highlow_low）单页截面；
        # n=每页行数（1–100，超出钳到上限），52 周（hi52w/lo52w）本期不提供
        data = cli.board.highlow(
            "lo60" if action == "highlow_low" else "hi60",
            page=1, size=min(n or 20, 100))
    elif domain == "board":
        board_src = src or "ths_concept"
        if board_src not in ("ths_concept", "ths_industry", "dc"):
            raise ValueError("src must be one of ths_concept/ths_industry/dc")
        if action == "moneyflow":
            if not date:
                raise ValueError("board.moneyflow requires date (trading day YYYY-MM-DD)")
            data = cli.board.moneyflow(board_src, date, limit=n or 100)
        else:
            data = cli.board.moneyflow_last(board_src, limit=n or 100)
    elif domain == "blocktrade" and action == "by_date":
        if not date:
            raise ValueError("blocktrade.by_date requires date (trading day YYYY-MM-DD)")
        data = cli.blocktrade.by_date(date, limit=n or 100)
    elif domain == "blocktrade":
        data = cli.blocktrade.by_symbol(_symbol(action, symbol), limit=n or 100)
    elif domain == "holdertrade" and action == "by_date":
        if not date:
            raise ValueError("holdertrade.by_date requires date (announcement date YYYY-MM-DD)")
        data = cli.holdertrade.by_date(date, limit=n or 100)
    elif domain == "holdertrade":
        data = cli.holdertrade.by_symbol(_symbol(action, symbol), limit=n or 100)
    elif domain == "limitlist" and action == "by_date":
        if not date:
            raise ValueError("limitlist.by_date requires date (trading day YYYY-MM-DD)")
        data = cli.limitlist.by_date(date, limit=n or 100)
    elif domain == "limitlist":
        data = cli.limitlist.by_symbol(_symbol(action, symbol), limit=n or 100)
    else:
        data = cli.stocks.list()
    return success(runtime, data, output=output, max_rows=max_rows,
                   domain=domain, action=action, symbol=symbol, key=key,
                   market=selected_market)


def intl(
    runtime: MCPRuntime,
    action: str,
    symbol: str,
    market: str | None = None,
    limit: int = 20,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """Fetch HK/US disclosure-facing international facts through the selected market."""
    if action not in INTL_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(INTL_ACTIONS)}")
    # 与 SDK 同源市场推断：未显式传 market 时，先按标的形态推断（5位/00700.HK→hk、
    # 字母/BRK.B→us），再回落 runtime.market，消除「SDK 自动推断成功而 MCP 报错」的分裂行为。
    selected_market, resolved_symbol = _resolve_target(runtime, symbol, market)
    if selected_market not in {"hk", "us"}:
        raise ValueError("intl APIs only support market=hk/us; do not use a cn client")
    limit = _optional_limit(limit)
    cli = runtime.client(selected_market)
    fn = getattr(cli.intl, action)
    sig_kwargs: dict[str, Any] = {"symbol": resolved_symbol}
    if action not in ("issue_info", "holdings13f_holders"):
        sig_kwargs["limit"] = limit
    data = fn(**sig_kwargs)
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, symbol=resolved_symbol, market=selected_market)


def notice(
    runtime: MCPRuntime,
    action: str,
    symbol: str | None = None,
    market: str | None = None,
    category: str | None = None,
    date: str | None = None,
    window: str = "3m",
    keyword: str = "",
    begin: str | None = None,
    end: str | None = None,
    limit: int = 20,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """Fetch advanced notice lists, date/category queries, and boolean signals."""
    if action not in NOTICE_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(NOTICE_ACTIONS)}")
    limit = _optional_limit(limit)
    if symbol is not None:
        selected_market, resolved_symbol = _resolve_target(runtime, symbol, market)
        sym_value = resolved_symbol
    else:
        selected_market = _market(market or runtime.market)
        sym_value = None
    cli = runtime.client(selected_market)
    if action == "list":
        data = cli.notice.list(sym_value if sym_value is not None else _symbol(action, symbol),
                               window=window, keyword=keyword, limit=limit)
    elif action == "recent":
        data = cli.notice.recent(window=window, keyword=keyword, limit=limit)
    elif action == "find":
        begin, end = _required_date_pair(begin, end)
        data = cli.notice.find(sym_value if sym_value is not None else _symbol(action, symbol),
                               str(begin), str(end), keyword=keyword, limit=limit)
    elif action == "by_category":
        if category is None:
            raise ValueError("notice.by_category requires category")
        data = cli.notice.by_category(category, window=window, limit=limit)
    elif action == "on_date":
        if date is None:
            raise ValueError("notice.on_date requires date")
        data = cli.notice.on_date(date, keyword=keyword, limit=limit)
    elif action == "has_buyback":
        _sv = sym_value if sym_value is not None else _symbol(action, symbol)
        data = {"symbol": _sv, "window": window,
                "value": bool(cli.notice.has_buyback(_sv, window=window))}
    else:
        _sv = sym_value if sym_value is not None else _symbol(action, symbol)
        data = {"symbol": _sv, "window": window,
                "value": bool(cli.notice.has_reduction(_sv, window=window))}
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, symbol=symbol, window=window,
                   market=selected_market)


def income(
    runtime: MCPRuntime,
    action: str,
    symbols: Sequence[str] | None = None,
    top_n: int = 20,
    grade: str | None = None,
    industry: str | None = None,
    min_yield: float | None = None,
    begin: str | None = None,
    end: str | None = None,
    years: int = 10,
    include_history: bool = False,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """收息闭环（仅 A 股）：全市场排行、批量诊断、分红日历、N 年持有收益拆解。

    rating ≈15k~70k EC，榜单由 cron 物化（16:50/19:40）——冷缓存返回 ok=false
    时如实转述稍后重试，勿现场重算全市场评分；diagnose 原生批量 ≈10k EC/票，
    include_history=True 是 deep 档（+18k EC/票）。
    """
    if action not in INCOME_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(INCOME_ACTIONS)}")
    cli = runtime.client("cn")           # disc.income 仅 A 股
    top_n = _optional_limit(top_n, 200)
    if action == "rating":
        data = cli.dividend.rating(top_n=top_n, grade=grade,
                                   industry=industry, min_yield=min_yield)
    elif action == "diagnose":
        data = cli.dividend.diagnose(_unique_symbols(symbols or []),
                                     include_history=bool(include_history))
    elif action == "calendar":
        data = cli.dividend.calendar(begin, end)
    else:
        if not 1 <= int(years) <= 10:
            raise ValueError("years must be between 1 and 10 (standard 3/5/10-year horizons)")
        data = cli.dividend.decomp(_unique_symbols(symbols or []), years=int(years))
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, market="cn")


def backtest(
    runtime: MCPRuntime,
    symbol: str,
    rule: str = "ma_cross",
    fast: int | None = None,
    slow: int | None = None,
    buy: float | None = None,
    sell: float | None = None,
    begin: str | None = None,
    end: str | None = None,
    adj: str | None = None,
    output: str = "sample",
    max_rows: int = 100,
) -> dict[str, Any]:
    """单股买卖点回测（仅 A 股）：均线金叉/死叉或估值阈值 → 成交明细+净值/回撤/胜率。

    固定口径：次日开盘成交、T+1、100 股整手、佣金/印花固定、初始资金 100 万；
    全历史估值回测可达 ~40 万 EC——先用 wmshare_call(mode='cost') 预估再跑。
    """
    if rule not in BACKTEST_RULES:
        raise ValueError(f"rule must be one of {'/'.join(BACKTEST_RULES)}")
    begin, end = _required_date_pair(begin, end)
    cli = runtime.client("cn")
    kwargs: dict[str, Any] = {"rule": str(rule)}
    if fast is not None:
        kwargs["fast"] = int(fast)
    if slow is not None:
        kwargs["slow"] = int(slow)
    if buy is not None:
        kwargs["buy"] = float(buy)
    if sell is not None:
        kwargs["sell"] = float(sell)
    if adj is not None:
        kwargs["adj"] = str(adj)
    if begin:
        kwargs["begin"], kwargs["end"] = begin, end
    data = cli.backtest.run(_symbol("backtest", symbol), **kwargs)
    return success(runtime, data, output=output, max_rows=max_rows,
                   symbol=_symbol("backtest", symbol), rule=str(rule), market="cn")


def etf(
    runtime: MCPRuntime,
    action: str,
    symbol: str,
    mode: str = "latest",
    limit: int | None = None,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """ETF 九视图（仅 A 股场内）：一页档案/净值/份额/分红/持仓/溢价/资产配置/榜单。

    mode='series' 取时序（card/nav/share/premium 支持）；rank 是单票榜单指标。
    """
    if action not in ETF_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(ETF_ACTIONS)}")
    cli = runtime.client("cn")
    fn = getattr(cli.etf, action)
    kwargs: dict[str, Any] = {"mode": str(mode)}
    if action == "rank" and limit is not None:
        kwargs["limit"] = _optional_limit(limit, 200)
    data = fn(_symbol(action, symbol), **kwargs)
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, symbol=_symbol(action, symbol), mode=str(mode),
                   market="cn")


def macro(
    runtime: MCPRuntime,
    action: str,
    code: str,
    n: int = 6,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """宏观指标时序/最新值/采样频率（$CPI/$GDP/$M2 …；码先 wmshare_search 查）。

    query 取近 n 期时序（date 升序），asof 取最新一期值，sampling 查该码的
    采样频率——返回值是上游原值口径（价格指数=点、流量存量=元、收益率=小数）。
    reserve 列储备项、reserve_history 取储备时序（元/美元数值，见返回 units）。
    us_topics/us_search/us_series 走美宏观序列（code 传序列 id 如 GDP/DGS10）：
    **单位随序列而变**，先 us_series 读 units 再解读数值。
    实测成本（2026-11-23）：us_topics ≈408 EC、us_search ≈1,324 EC；
    us_series 冷态 ≈150 EC/行（323 行约 4.7 万、10000 行约 46.8 万），
    **复跑恒定 ≈92 EC**——长历史先读一次再复算，或缩小 n。
    n 受 Client 默认 max_limit=500 约束（要更多须 Client(max_limit=None)），
    服务端 store 硬顶 10000；更长历史用 cli.us_macro.points(begin/end) 分段取。
    """
    if action not in MACRO_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(MACRO_ACTIONS)}")
    cli = runtime.client("cn")
    # 美宏观三 action 走 fred 命名空间（code 是序列 id，不是指标码）
    if action in ("us_topics", "us_search", "us_series"):
        if action == "us_topics":
            data = cli.us_macro.topics()
            return success(runtime, data, output=output, max_rows=max_rows,
                           action=action, market="cn")
        code_value = _symbol(action, code, allow_empty=False)
        if action == "us_search":
            data = cli.us_macro.search(code_value, limit=_optional_limit(n, 88))
        else:
            data = cli.us_macro.points(code_value, limit=_optional_limit(n, 500))
        return success(runtime, data, output=output, max_rows=max_rows,
                       action=action, code=code_value, market="cn")
    # 储备两 action 不消费 code（用 kind），先分流
    if action in ("reserve", "reserve_history"):
        kind = _symbol(action, code, allow_empty=False)
        if action == "reserve":
            data = cli.macro.reserves()
        else:
            data = cli.macro.reserves_history(kind, n=_optional_limit(n, 48))
        return success(runtime, data, output=output, max_rows=max_rows,
                       action=action, kind=kind, market="cn")
    code_value = _symbol(action, code, allow_empty=False)
    if action == "query":
        # 2026-12-31：上限 100 → 3000（与 Client._FACADE_LIMIT_RAISE 的日频帽对齐）。
        # 原写死 100 让 MCP 用户拿不到日频码全史（$CCTD_SPOT 库内 1834 期）——
        # 「SDK 看得到、MCP 取不出」。按频度更细的拒绝交给服务端（它知道该码真实
        # 频率）；MCP 侧只做「不超客户端预检线」的入参过滤。
        data = cli.macro.query(code_value, n=_optional_limit(n, 3000))
    elif action == "asof":
        data = cli.macro.asof(code_value)
    else:
        data = cli.macro.sampling_of(code_value)
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, code=code_value, market="cn")


def fx(
    runtime: MCPRuntime,
    action: str,
    ccy: str = "USD",
    n: int = 30,
    begin: str | None = None,
    end: str | None = None,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """人民币外汇汇率（央行中间价 + 中行牌价，日频）。

    rate=最新汇率快照（ccy/date/middle/buy/cash_buy），history=日线（date 升序），
    bars=区间日线（begin/end），list=在库币种清单。
    **口径**：middle/buy 均为「每 1 单位外币折人民币」（USD≈7.1、JPY≈0.042）；
    上游原始中间价是每 100 外币口径，SDK 已统一 /100 归一。
    """
    if action not in FX_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(FX_ACTIONS)}")
    cli = runtime.client("cn")
    code = _symbol(action, ccy, allow_empty=False)
    if action == "rate":
        data = cli.fx.rate(code)
    elif action == "history":
        data = cli.fx.history(code, n=_optional_limit(n, 500))
    elif action == "bars":
        data = cli.fx.bars(code, begin=begin, end=end)
    else:
        data = cli.fx.list()
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, ccy=code, market="cn")


def valuation(
    runtime: MCPRuntime,
    action: str,
    symbol: str | None = None,
    symbols: Sequence[str] | None = None,
    metric: str = "pe",
    window: str = "3y",
    begin: str | None = None,
    end: str | None = None,
    fields: str | None = None,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """估值历史统计与基础指标：hist_stats 分位、daily_basic 多日/多票/覆盖面。

    hist_stats(metric=pe/pb/ps/pr, window=3y/5y/10y) 返回均值/中位/分位；
    daily_basic_* 的 fields 用逗号分隔列名；窗口上限与覆盖面以返回的
    coverage/窗口白名单为准（未知窗口显式报错，不静默降 30 天）。
    """
    if action not in VALUATION_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(VALUATION_ACTIONS)}")
    if str(metric) not in VALUATION_METRICS:
        raise ValueError(f"metric must be one of {'/'.join(VALUATION_METRICS)}")
    cli = runtime.client("cn")
    begin, end = _required_date_pair(begin, end)
    if action == "hist_stats":
        data = cli.valuation.hist_stats(_symbol(action, symbol),
                                        metric=str(metric), window=str(window))
    elif action == "daily_basic":
        data = cli.valuation.daily_basic(_symbol(action, symbol), begin=begin,
                                         end=end, fields=fields)
    elif action == "daily_basic_multi":
        data = cli.valuation.daily_basic_multi(_unique_symbols(symbols or []),
                                               begin=begin, end=end, fields=fields)
    else:
        data = cli.valuation.daily_basic_coverage(_symbol(action, symbol),
                                                  begin=begin, end=end)
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, symbol=symbol, metric=str(metric),
                   window=str(window), market="cn")


def toplist(
    runtime: MCPRuntime,
    action: str,
    symbol: str | None = None,
    trade_date: str | None = None,
    limit: int = 100,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """龙虎榜（仅 A 股）：按交易日取全榜，或按标的取上榜历史。

    成本实测：冷查 ≈12,837 EC、热查 ≈154 EC——日期用近期交易日更省。
    """
    if action not in TOPLIST_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(TOPLIST_ACTIONS)}")
    limit = _optional_limit(limit, 200)
    cli = runtime.client("cn")
    if action == "by_date":
        if not trade_date:
            raise ValueError("toplist.by_date requires trade_date (YYYY-MM-DD)")
        data = cli.toplist.by_date(str(trade_date), limit=limit)
    else:
        data = cli.toplist.by_symbol(_symbol(action, symbol), limit=limit)
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, symbol=symbol, trade_date=trade_date, market="cn")


def futures(
    runtime: MCPRuntime,
    action: str,
    code: str | None = None,
    symbol: str | None = None,
    field: str = "close",
    freq: str | None = None,
    native: bool = False,
    n: int | None = None,
    begin: str | None = None,
    end: str | None = None,
    include_delisted: bool = True,
    offset: int = 0,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """期货主力：合约字段取值、主力连续映射、合约快照、历史K线（74 商品+8 金融）。

    code 是合约代码（如 RB2605.SHF）或主力连续；field 取 close/open/…；
    freq=d/w/m。mapping 冷查实测 ≈21.4 万 EC、热查 ≈141 EC——先 cost 预估。
    bars 走 store 直读，按**行数**计费（冷 ≈190+126 EC/行、同日复跑命中数据版本键
    缓存 ≈135 EC），长区间建议 freq='m'（行数省约 20 倍）。snapshot/get 单行 ≈135~320 EC。
    holding=每日持仓排名（code=合约如 A2701、begin=交易日、n=行数上限；单合约
    ≈200~3 千 EC）；settle=每日结算参数（code=合约代码或品种前缀；前缀过滤后
    数千 EC，全市场 ≈8.2 万 EC）。inventory=品种库存日序列（symbol=品种码/连续码/
    中文名，n=行数，begin/end=日期；上游约 15 个月，单位逐品种固定不可加总）；
    inventory_latest=全品种最新库存截面（code 可填交易所过滤）；inventory_varieties=
    库存品种目录（79 品种代码/连续码/中文名/交易所/单位；code 可填交易所过滤）；
    contracts=期货合约主档（code=精确合约代码，symbol=交易所过滤，begin=有效日期；
    n=行数上限，offset=跳过行数，include_delisted=是否含已退市，10 年基线）；
    daily=期货全合约日线（code=精确合约代码，symbol=交易所过滤，begin=交易日
    （给 begin 且无 end 时按单日截面）或 begin+end 区间，n=行数上限）。
    """
    if action not in FUTURES_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(FUTURES_ACTIONS)}")
    cli = runtime.client("cn")
    if action == "get":
        data = cli.futures.get(_symbol(action, code, allow_empty=False),
                               field=str(field),
                               freq=str(freq) if freq else None,
                               native=bool(native))
    elif action == "mapping":
        begin, end = _required_date_pair(begin, end)
        data = cli.futures.mapping(_symbol(action, symbol, allow_empty=False),
                                   begin=str(begin or ""), end=str(end or ""))
    elif action == "bars":
        if n is None and not (begin and end):
            raise ValueError("bars requires n (most recent n periods) or a paired begin+end range")
        data = cli.futures.bars(_symbol(action, code, allow_empty=False),
                                n=n,
                                begin=str(begin) if begin else None,
                                end=str(end) if end else None,
                                freq=str(freq) if freq else None)
    elif action == "receipts":
        # 交易所仓单快照（SHFE/CZCE/GFEX 三所；按业务月，只留当月最后一日）
        data = cli.futures.receipts(month=str(begin) if begin else None)
    elif action == "holding":
        # 每日持仓排名（按合约查会员排名；code=合约，begin=交易日，n=行数上限）
        data = cli.futures.holding(date=str(begin or ""), contract=str(code or ""),
                                   limit=int(n) if n else 200)
    elif action == "settle":
        # 每日结算参数（code=合约代码或品种前缀，begin=交易日）
        data = cli.futures.settle(date=str(begin or ""), contract=str(code or ""))
    elif action == "inventory":
        # 品种库存日序列（symbol=品种码/连续码/中文名；n=行数上限；begin/end=日期）
        data = cli.futures.inventory(_symbol(action, symbol, allow_empty=False),
                                     limit=int(n) if n else 500,
                                     begin=str(begin or ""), end=str(end or ""))
    elif action == "inventory_latest":
        # 全品种最新库存截面（code 可填交易所过滤，如 SHFE；空=全市场）
        data = cli.futures.inventory_latest(exchange=str(code or ""))
    elif action == "inventory_varieties":
        # 库存品种目录（code 可填交易所过滤）
        data = cli.futures.inventory_varieties(exchange=str(code or ""))
    elif action == "contracts":
        data = cli.futures.contracts(
            contract_code=str(code or ""), exchange=str(symbol or ""),
            active_on=str(begin or ""), include_delisted=bool(include_delisted),
            limit=int(n) if n else 500, offset=int(offset),
        )
    elif action == "daily":
        if begin and not end:
            data = cli.futures.daily(
                contract_code=str(code or ""), trade_date=str(begin),
                exchange=str(symbol or ""), limit=int(n) if n else 500,
                offset=int(offset),
            )
        else:
            data = cli.futures.daily(
                contract_code=str(code or ""), exchange=str(symbol or ""),
                begin=str(begin or ""), end=str(end or ""),
                limit=int(n) if n else 500, offset=int(offset),
            )
    else:
        data = cli.futures.snapshot(_symbol(action, code, allow_empty=False),
                                    freq=str(freq or "d"))
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, code=code, symbol=symbol, market="cn")


def pdf(
    runtime: MCPRuntime,
    action: str,
    stock_code: str | None = None,
    title: str | None = None,
    begin: str | None = None,
    end: str | None = None,
    kind: str | None = None,
    file_key: str | None = None,
    source_url: str | None = None,
    period: str | None = None,
    limit: int = 20,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
) -> dict[str, Any]:
    """公告 PDF 结构化（仅 A 股，wmshare 独有面）：检索→状态→正文 Markdown。

    search 按代码/标题/公告日区间找文件；read_markdown 把公告正文抽成
    Markdown（需 file_key 或 source_url，或 stock_code+period 直取定期报告）；
    status 查解析状态。报告正文结构化走这里，不要用 wmshare_notice 拿原文链接。
    """
    if action not in PDF_ACTIONS:
        raise ValueError(f"action must be one of {'/'.join(PDF_ACTIONS)}")
    limit = _optional_limit(limit, 100)
    cli = runtime.client("cn")
    if action == "search":
        begin, end = _required_date_pair(begin, end)
        data = cli.pdf_doc.search(
            stock_code=str(stock_code or ""), title=str(title or ""),
            announce_date_from=str(begin or ""), announce_date_to=str(end or ""),
            status="", kind=str(kind or ""), limit=limit)
    elif action == "read_markdown":
        if not any([file_key, source_url,
                    (stock_code and period)]):
            raise ValueError(
                "pdf.read_markdown requires file_key or source_url, or stock_code+period")
        data = cli.pdf_doc.read_markdown(
            file_key=str(file_key or ""), source_url=str(source_url or ""),
            stock_code=str(stock_code or ""), period=str(period or ""))
    else:
        if not file_key and not source_url:
            raise ValueError("pdf.status requires file_key or source_url")
        data = cli.pdf_doc.status(file_key=str(file_key or ""),
                                  source_url=str(source_url or ""))
    return success(runtime, data, output=output, max_rows=max_rows,
                   action=action, stock_code=stock_code, market="cn")


def _symbol(context: str, value: str | None, *, allow_empty: bool = True) -> str:
    if value is None or not str(value).strip():
        if allow_empty:
            return ""
        raise ValueError(f"{context} requires symbol")
    return str(value).strip()



def _unique_symbols(values: Sequence[str]) -> list[str]:
    out = [str(value).strip() for value in values if str(value).strip()]
    if not out:
        raise ValueError("symbols cannot be empty")
    return list(dict.fromkeys(out))


__all__ = [
    "backtest", "batch", "call", "company", "contract", "corporate",
    "disclosures", "dividend", "estimates", "etf", "futures", "history",
    "income", "intl", "macro", "market", "metrics", "notice", "pdf", "quote",
    "screen", "search", "segments", "statement", "status", "symbols", "toplist",
    "valuation",
]
