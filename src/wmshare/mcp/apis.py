"""Friendly-API route registry for the MCP generic gateway.

The registry is introspected from the SDK's stable ``FRIENDLY_NAMESPACES`` so the
catalog and MCP capability matrix cannot silently drift from the Python API.
"""

from __future__ import annotations

import inspect
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable

from wmshare.api import (  # noqa: F401  REMOVED_STUBS 供路由枚举排除移除桩
    DOC_SPEC,
    FRIENDLY_GROUPS,
    FRIENDLY_INDEX,
    FRIENDLY_NAMESPACES,
    FRIENDLY_SPECIAL_CATALOG,
    REMOVED_STUBS,
    friendly_underlying,
)
from wmshare.catalog import is_internal_name, tokenize_for_search

_SYMBOL_NAMES = {"symbol", "sym", "stk", "code"}
_LIST_SYMBOL_NAMES = {"symbols", "codes"}
_DATE_NAME_HINTS = ("date", "begin", "end", "period")

#: 无默认值必填参数的按名样值（字面量，可被 ast.literal_eval）；推导不出返回 None。
#: None 的参数不进示例，路由示例缺参由 test_mcp_apis 的签名绑定门禁红出来补手工表。
_SAMPLE_BY_NAME: dict[str, str] = {
    "where": '"$ROE_TTM_LAST > 0.15 && !$IS_ST"',
    "key": '"index.hs300"',
    "n": "5",
    "trig": "130.0",
    "annual": "2024",
    # 4.52 银行资产质量：银行指标码（非 $ 前缀）与年报期
    "metric": '"npl_ratio"',
}

# 必选参数无自然字面值的方法走手工示例（占位描述指向取值来源，禁 <REQUIRED>）。
_HAND_EXAMPLES: dict[str, str] = {
    # 4.55.0 门面化四域 14 面：必填参数无法按名推导（day/name/org_type/sym，
    # 且 fund 面吃基金代码不是股票代码）——一律手工登记，禁推导错值
    "spot.daily": 'cli.spot.daily("2026-12-23")',
    "spot.latest": 'cli.spot.latest()',
    "spot.varieties": 'cli.spot.varieties()',
    "spot.series": 'cli.spot.series("铜", begin="2026-01-01", limit=30)',
    "survey.stats": 'cli.survey.stats("000001", limit=10)',
    "survey.stat_events": 'cli.survey.stat_events("000001", limit=10)',
    "survey.detail": 'cli.survey.detail("000001", limit=5)',
    "survey.detail_events": 'cli.survey.detail_events("000001", limit=10)',
    "holdings.main": 'cli.holdings.main("600519", org_type=1, limit=8)',
    "holdings.main_latest": 'cli.holdings.main_latest("600519")',
    "holdings.org_types": 'cli.holdings.org_types()',
    "fund.holdings": 'cli.fund.holdings("530010", limit=20)',
    "fund.holdings_latest": 'cli.fund.holdings_latest("530010")',
    "fund.periods": 'cli.fund.periods("530010")',
    # 4.52 银行资产质量：示例标的必须落在银行（600519 是白酒，返回空表）
    "bank.metrics": 'cli.bank.metrics("600036", period="2025-12-31")',
    "bank.series": 'cli.bank.series("600036", metric="npl_ratio")',
    "bank.board": 'cli.bank.board(period="2025-12-31", metric="npl_ratio")',
    "notice.category_regex": 'cli.notice.category_regex("buyback")',
    "pdf_doc.find_by_url": 'cli.pdf_doc.find_by_url("<公告行 url 字段>")',
    "pdf_doc.find_by_key": 'cli.pdf_doc.find_by_key("<search() 行 file_key 字段>")',
    "toplist.by_date": 'cli.toplist.by_date("2026-11-18", limit=10)',
    "board.moneyflow": 'cli.board.moneyflow("ths_concept", "2026-11-20", limit=10)',
    "board.moneyflow_last": 'cli.board.moneyflow_last("ths_concept", limit=10)',
    "blocktrade.by_date": 'cli.blocktrade.by_date("2026-11-20", limit=10)',
    "blocktrade.by_symbol": 'cli.blocktrade.by_symbol("000530", limit=10)',
    "holdertrade.by_date": 'cli.holdertrade.by_date("2026-11-27", limit=10)',
    "holdertrade.by_symbol": 'cli.holdertrade.by_symbol("600519", limit=10)',
    # 4.30 涨跌停/炸板榜（U=涨停/D=跌停/Z=炸板随行；2020-06 起全史）
    "limitlist.by_date": 'cli.limitlist.by_date("2026-12-09", limit=200)',
    "limitlist.by_symbol": 'cli.limitlist.by_symbol("000066", limit=20)',
    # 4.8 期权：标的必须带后缀；bars 用 ETF 期权合约码（8 位数字 .SH）
    "option.contracts": 'cli.option.contracts("510050.SH")',
    "option.bars": 'cli.option.bars("10004567.SH", limit=20)',
    "option.chain": 'cli.option.chain("510050.SH", limit=20)',
    "stocks.suspend_history": 'cli.stocks.suspend_history("600519", "2026-01-01", "2026-11-23")',
    "stocks.name_history": 'cli.stocks.name_history("000001")',
    "stocks.lifecycle": 'cli.stocks.lifecycle("000001")',
    "stocks.limit_price_history": 'cli.stocks.limit_price_history("600519", n=120)',
    "board.concepts_of": 'cli.board.concepts_of("600519")',
    "board.concept_members": 'cli.board.concept_members("白酒", limit=10)',
    "board.highlow": 'cli.board.highlow("hi60", size=20)',
    "board.highlow_low": 'cli.board.highlow("lo60", size=20)',
    # 4.17 经营域：domain 是白名单枚举（机器推不出，与生产样本同源）
    "statements.ops": 'cli.statements.ops("600497", "ops.reserves")',
    "statements.ops_domains": 'cli.statements.ops_domains()',
    # 4.18 覆盖体检：先体检后点查（600519 产销有数据、储量无披露）
    "statements.coverage": 'cli.statements.coverage("600519")',
    "toplist.by_symbol": 'cli.toplist.by_symbol("000530", limit=10)',
    "futures.bars": 'cli.futures.bars("AL.SHF", n=12, freq="m")',
    "valuation.daily_basic_multi":
        'cli.valuation.daily_basic_multi(["600519", "000001"], fields=["pe_ttm"])',
    "valuation.daily_basic_coverage": 'cli.valuation.daily_basic_coverage("600519")',
    # 2.5：收息场景闭环（批量优先——symbols 一次调用，勿逐票循环）
    "dividend.rating": 'cli.dividend.rating(top_n=20, grade="strong")',
    "dividend.diagnose": 'cli.dividend.diagnose(["600900", "600519"])',
    "dividend.calendar": 'cli.dividend.calendar("2026-11-01", "2026-11-30")',
    "dividend.decomp": 'cli.dividend.decomp(["600900", "601088"], years=3)',
    "index.members_history": 'cli.index.members_history("index.hs300", begin="2026-11-01")',
    # 3.6：组合面（两次取数）与金交所现货
    "index.bars": 'cli.index.bars("index.hs300", freq="W", n=10)',
    "kline.adj_factor": 'cli.kline.adj_factor("600519", n=3)',
    "gold.symbols": 'cli.gold.symbols()',
    "gold.bars": 'cli.gold.bars("Au99.99", n=5)',
    "gold.query_bars": 'cli.gold.query_bars("Au99.99", "2026-11-01", "2026-11-24", 100)',
    # 2026-12：美股 SEC 申报 / 13F（who 取 roster 名单内的 person_id）
    "intl.query_filings": 'cli.intl.query_filings("AAPL", form="10-K", limit=5)',
    "intl.query_filings_recent": 'cli.intl.query_filings_recent(7, form="8-K", limit=10)',
    "intl.filing_doc": 'cli.intl.filing_doc("0001493152-26-050599")',
    "intl.holdings13f_holdings": 'cli.intl.holdings13f_holdings("buffett")',
    "intl.holdings13f_holders": 'cli.intl.holdings13f_holders("AAPL")',
    # B2-3：占位符清零补齐——名字/类型规则推导不出的必填参数逐条手写（禁 <REQUIRED>）。
    # 值取自各方法 docstring 的示例口径（sampling="Q4"、field 枚举见对应说明）。
    "cbond.article": 'cli.cbond.article(payload={"url": "<公告行 url 字段>"})',
    "cbond.figures": 'cli.cbond.figures(payload={"url": "<公告行 url 字段>"}, out_dir="out/")',
    "equity.query_capital_change_at":
        'cli.equity.query_capital_change_at("600519", 2024, sampling="Q4")',
    "equity.query_exec_change_at":
        'cli.equity.query_exec_change_at("600519", 2024, sampling="Q4")',
    "indicator.metrics": 'cli.indicator.metrics("600519", codes=["$ROE_TTM_LAST"])',
    "stocks.industry_members": 'cli.stocks.industry_members("银行")',
    "notice.by_category": 'cli.notice.by_category("回购")',
    "macro.avc_monthly": 'cli.macro.avc_monthly("空调", field="volume_yoy")',
    "macro.bond_curve": 'cli.macro.bond_curve("国债", tenor="10Y")',
    "macro.chinaiol_monthly": 'cli.macro.chinaiol_monthly("多晶硅", field="volume")',
    "macro.cpca_top": 'cli.macro.cpca_top("比亚迪", field="wholesale")',
    "macro.nev_monthly": 'cli.macro.nev_monthly("蔚来", field="sales")',
    "macro.nev_weekly": 'cli.macro.nev_weekly("蔚来", field="sales")',
    "macro.phone_share": 'cli.macro.phone_share("苹果")',
    # 4.35.0 行业情报名单/时序：family 枚举 + 主体名/指标列须真实可跑
    "macro.intel_list": 'cli.macro.intel_list("cpcatop")',
    "macro.intel_series": 'cli.macro.intel_series("cpcatop", "比亚迪汽车", "wholesale", 12)',
    "futures.get": 'cli.futures.get("AL.SHF")',
    "futures.snapshot": 'cli.futures.snapshot("AL.SHF")',
    "futures.inventory": 'cli.futures.inventory("RB", limit=30)',
    "futures.inventory_latest": 'cli.futures.inventory_latest()',
    "futures.inventory_varieties": 'cli.futures.inventory_varieties()',
    "futures.contracts": 'cli.futures.contracts(limit=10)',
    "futures.daily": 'cli.futures.daily("CU1811.SHF", limit=10)',
}
_SPECIAL_CATALOG: dict[tuple[str, str], str | None] = FRIENDLY_SPECIAL_CATALOG

# 有文件系统副作用的 friendly 路由：out_dir / fig_dir 可指向任意路径并
# mkdir+savefig。SDK 层保留（examples/14 用绝对路径），只在 MCP 网关拒绝，
# 这样不破坏公开 API 也不给 LLM 一个任意写文件的入口。
MCP_DENIED_ROUTES = frozenset({
    ("cbond", "figures"),
    ("cbond", "article"),
})


class GatewayPolicyError(ValueError):
    """MCP 网关策略拒绝；带结构化 code 供 core.error 生成专属 fix。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.code = "gateway_policy"


@dataclass(frozen=True)
class ApiRoute:
    """One invokable friendly-API method exposed through ``wmshare_call``."""

    target: str
    domain: str
    method: str
    description: str
    signature: str
    parameters: tuple[str, ...]
    example: str
    recommended_tool: str
    catalog_function: str | None
    supports_raw: bool
    supports_units: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "domain": self.domain,
            "method": self.method,
            "description": self.description,
            "signature": self.signature,
            "parameters": list(self.parameters),
            "example": self.example,
            "recommended_tool": self.recommended_tool,
            "catalog_function": self.catalog_function,
            "supports_raw": self.supports_raw,
            "supports_units": self.supports_units,
        }


def _is_route_method(owner: type, name: str, func: Callable[..., Any]) -> bool:
    if name.startswith("_"):
        return False
    # Exclude helpers inherited from the private facade base class.
    owner_func = inspect.getattr_static(owner, name, None)
    return owner_func is not None and inspect.isfunction(owner_func)


#: intl 域里参数形态装不进 ``wmshare_intl`` 方法签名的方法 → 推荐到通用网关。
#: （美股披露面未接入 wmshare_intl 的 5 面：见 ``_recommended_tool`` 内的理由）
_INTL_GENERIC_CALL_METHODS = frozenset({
    "query_filings_recent", "filing_forms", "filing_doc",
    "holdings13f_roster", "holdings13f_holdings",
})


def _recommended_tool(domain: str, method: str) -> str:
    if domain == "kline":
        if method == "bars":
            return "wmshare_history"
        if method in {"last", "live", "snapshot", "batch_live"}:
            return "wmshare_quote"
        return "wmshare_market"
    if domain == "screener":
        return "wmshare_screen"
    if domain in {"moneyflow", "margin", "cbond", "index", "valuation", "board",
                  "blocktrade", "holdertrade", "limitlist", "option"}:
        return "wmshare_market"
    # futures / calendar 必须显式分流：MARKET_DOMAINS 都不含它们，推荐到
    # wmshare_market 会让调用方按推荐直接吃「domain 只支持…」。
    if domain == "futures":
        return "wmshare_futures"
    if domain == "calendar":
        return "wmshare_call"
    if domain == "stocks":
        # limit_price/limit_prices/停复牌与简称史由 wmshare_market 的 stocks 域
        # 直接服务；只有行业成分/宽度类走 screen。
        return ("wmshare_market"
                if method in {"list", "limit_price", "limit_prices",
                              "limit_price_history",
                              "suspend_history", "name_history", "lifecycle"}
                else "wmshare_screen")
    if domain == "statements":
        return "wmshare_statement"
    if domain == "segments":
        return "wmshare_segments"
    if domain == "estimates":
        return "wmshare_estimates"
    if domain == "indicator":
        return "wmshare_metrics"
    if domain == "notice":
        return "wmshare_notice"
    if domain in {"filings", "workout"}:
        return "wmshare_disclosures"
    if domain == "forecast":
        return "wmshare_estimates"
    if domain == "dividend":
        return "wmshare_dividend"
    if domain == "info":
        return "wmshare_company"
    if domain == "equity":
        return "wmshare_corporate"
    if domain == "intl":
        # 6 个美股披露面方法（SEC 申报 3 + 13F 3）不走 wmshare_intl：
        # ① 工具签名 `intl(action, symbol, market, limit, ...)` 装不下
        #    form/begin/end/who/period——参数会被静默丢弃；
        # ② holdings13f_roster() 根本没有 symbol 参数，工具要求必填；
        # ③ INTL_ACTIONS 是 action 枚举的白名单，加动作要同步 schema 与矩阵测试。
        # 统一推荐到 wmshare_call（mode="api"），它能透传全部公开参数且不扩枚举。
        if method in _INTL_GENERIC_CALL_METHODS:
            return "wmshare_call"
        return "wmshare_intl"
    return "wmshare_call"


#: friendly API 反射 description 固定后缀：docstring 首行常写「→ DataFrame」，
#: MCP 边界已转行数组+信封，后缀让形态预期不分叉（结构详见 wmshare://envelope）。
_MCP_SHAPE_SUFFIX = "; MCP returns row arrays + envelope (structure: wmshare://envelope)"


def _sample_value(param: inspect.Parameter) -> str | None:
    """无默认值必填参数 → 字面量样值；推导不出返回 None（禁 <REQUIRED> 占位符）。

    None 的参数不进示例，路由示例缺参会被 test_mcp_apis 的签名绑定门禁
    红出来，逼着手工补 _HAND_EXAMPLES——门禁兜底比占位符诚实。
    """
    name = param.name
    if name in _SYMBOL_NAMES:
        return '"600519"'
    if name in _LIST_SYMBOL_NAMES:
        return '["$ROE_TTM_LAST"]'
    if name in _SAMPLE_BY_NAME:
        return _SAMPLE_BY_NAME[name]
    if any(hint in name.lower() for hint in _DATE_NAME_HINTS):
        return '"2026-11-20"'
    ann = param.annotation
    ann_s = ann if isinstance(ann, str) else getattr(ann, "__name__", "") or ""
    if ann_s == "float":
        return "0.01"
    if ann_s == "bool":
        return "False"
    if ann_s == "int":
        return "3"
    return None


def _example(target: str, params: list[inspect.Parameter]) -> str:
    if target in _HAND_EXAMPLES:
        return _HAND_EXAMPLES[target]
    parts: list[str] = []
    for param in params:
        sample = _sample_value(param)
        if sample is not None:
            parts.append(f"{param.name}={sample}")
    return f"cli.{target}({', '.join(parts)})"


def _catalog_function(domain: str, method: str, func: Callable[..., Any]) -> str | None:
    if (domain, method) in _SPECIAL_CATALOG:
        return _SPECIAL_CATALOG[(domain, method)]
    try:
        source = inspect.getsource(func)
    except (OSError, TypeError):
        return None
    match = re.search(
        r'(?:\.call|\.call_batch)\(\s*["\']([a-z][a-z0-9_]*\.[A-Za-z0-9_]+)["\']',
        source,
    )
    if not match:
        return None
    # 内部命名空间（如 rptdom，statements.audit 的底层）不对外露出：这个字段
    # 会经 wmshare_contract(kind='api') 与 wmshare_search(kind='api') 直接
    # 呈现给 Agent，写上 rptdom.* 等于把实现细节又漏回去。
    return None if is_internal_name(match.group(1)) else match.group(1)


@lru_cache(maxsize=1)
def api_routes() -> tuple[ApiRoute, ...]:
    """Return every public friendly-API method in stable order."""
    routes: list[ApiRoute] = []
    for domain, cls in FRIENDLY_NAMESPACES.items():
        for name, func in inspect.getmembers(cls, inspect.isfunction):
            if (domain, name) in REMOVED_STUBS:
                continue  # 4.25.0 移除指引桩不是路由（调用即 removed，COMPATIBILITY §3.5）
            if not _is_route_method(cls, name, func):
                continue
            sig = inspect.signature(func)
            public_params = [
                param for param in sig.parameters.values()
                if param.name != "self" and not param.name.startswith("_")
            ]
            doc = inspect.getdoc(func) or "SDK friendly API"
            target = f"{domain}.{name}"
            routes.append(ApiRoute(
                target=target,
                domain=domain,
                method=name,
                description=doc.splitlines()[0].strip() + _MCP_SHAPE_SUFFIX,
                signature=str(sig),
                parameters=tuple(param.name for param in public_params),
                example=_example(target, public_params),
                recommended_tool=_recommended_tool(domain, name),
                catalog_function=_catalog_function(domain, name, func),
                supports_raw="_raw" in sig.parameters,
                supports_units="_units" in sig.parameters,
            ))
    return tuple(routes)


def route_count() -> int:
    return len(api_routes())


@lru_cache(maxsize=1)
def _index_underlying() -> dict[tuple[str, str], str]:
    """(ns, method) → 归一目录函数名（``api.friendly_underlying`` 权威映射）。

    去变体后缀（``kline.query_bars[_adj]`` → ``kline.query_bars``）；组合/eval
    型底层（中文占位）不可映射则省略。比 ``route.catalog_function``（源码正则
    提取，组合式门面为 None）覆盖更全，作为检索配对键的兜底。归一逻辑
    2026-12-25 下沉到 ``api/__init__.py``，与 SDK 侧 ``cat.function`` 别名
    解析共用，两处口径不漂移。
    """
    out: dict[tuple[str, str], str] = {}
    for _cat, ns, method, _cn, _underlying in FRIENDLY_INDEX:
        u = friendly_underlying(ns, method)
        if u:
            out[(ns, method)] = u
    return out


def route_catalog_fn(domain: str, method: str) -> str | None:
    """friendly 门面的归一目录函数名（FRIENDLY_INDEX 权威键）。"""
    return _index_underlying().get((domain, method))


@lru_cache(maxsize=1)
def routes_by_catalog_function() -> dict[str, list[dict[str, Any]]]:
    """目录函数名 → friendly API 行（含 group/kind）。检索配对提升用。

    一个底层函数可对应多个门面（如 ``bonus.snapshot`` 同时支撑
    ``dividend.snapshot`` 与 ``dividend.dps``）——多对一全列出，由
    ``tools.search`` 在函数命中时把配对面无条件拉入结果（类目导购主路径：
    函数行命中即代表其 friendly 面相关，即便该面自身未被检索词命中）。
    """
    out: dict[str, list[dict[str, Any]]] = {}
    for route in api_routes():
        key = route.catalog_function or route_catalog_fn(route.domain, route.method)
        if not key:
            continue
        row = route.as_dict()
        row["kind"] = "api"
        row["group"] = FRIENDLY_GROUPS.get((route.domain, route.method))
        out.setdefault(key, []).append(row)
    return out


# 低层 Client 方法不接受 LLM 输入：eval() 会把字符串原样拼进服务端 XS。
# 网关本就只内省 FRIENDLY_NAMESPACES（这些方法到不了），此处再显式拒绝一次
# 作为纵深防御，防止未来扩展 registry 时被无意带上。
DENIED_CLIENT_METHODS = frozenset({
    "eval", "eval_result", "call", "call_batch", "batch_iter", "batch_all",
    "_request", "_post_authed",
})


def find_route(target: str) -> ApiRoute:
    """Find one friendly route or raise a prescriptive ValueError."""
    clean = str(target).strip()
    if clean in DENIED_CLIENT_METHODS:
        raise ValueError(
            "Low-level Client methods are not exposed through the MCP gateway (eval/call/_request pass input "
            "directly into server scripts); use wmshare_call(mode='catalog'/'api') or wmshare_batch")
    parts = clean.split(".")
    if len(parts) != 2 or any(not part for part in parts):
        raise ValueError("target must use the friendly API domain.method format")
    for route in api_routes():
        if route.target == clean:
            return route
    known = ", ".join(sorted(FRIENDLY_NAMESPACES))
    raise ValueError(f"Unknown friendly API {clean!r}; available domains: {known}; search first with wmshare_search(kind='api')")


def search_routes(query: str, limit: int) -> list[dict[str, Any]]:
    """Friendly API 检索（分词与目录检索共用 ``tokenize_for_search``）。

    语料 = target/recommended_tool + 描述 + when_to_use + boundary。组合接口的
    场景语料在 DOC_SPEC（无目录 yaml 函数），目录 yaml 语料由 ``cat.search``
    覆盖——两层在 ``tools.search`` 汇合，各自覆盖自己的料源。单词分级：
    0 target/recommended_tool > 1 描述 > 2 when_to_use > 3 boundary。words
    走多词 AND（全部词须命中，按累计 rank 升序——旧版「够 limit 即 break」
    按 FRIENDLY_NAMESPACES 插入序占坑（字典序前的域永远赢），已修）；整句/
    复合词 words 全零命中时 frags（CJK bigram）回退兜召回，按语料级 IDF 加权
    降序（2026-12-25：此前整句查询在 api 段恒空且静默 ok:true，18 意图实测
    0/18）。命中行附 ``group``（章内业务类目）与 ``matched``。
    """
    words, frags = tokenize_for_search(str(query))
    if not words:
        return []
    frag_idf: dict[str, float] = {}
    if frags:
        try:
            import wmshare  # noqa: PLC0415 方法内惰性导入；目录单例已随包缓存

            frag_idf = wmshare.load()._frag_idf()
        except Exception:
            frag_idf = {}
    rows_word: list[tuple[int, str, dict[str, Any]]] = []
    rows_frag: list[tuple[float, str, dict[str, Any]]] = []
    for route in api_routes():
        spec = DOC_SPEC.get((route.domain, route.method)) or {}
        sections = (
            f"{route.target} {route.recommended_tool}".casefold(),
            route.description.casefold(),
            " ".join(str(w).casefold() for w in (spec.get("when_to_use") or [])),
            str(spec.get("boundary") or "").casefold(),
        )
        type_names = ("target", "desc", "scenario", "boundary")
        score = 0
        best_rank, best_type = 99, "target"
        ok = True
        for t in words:
            token_best: tuple[int, str] | None = None
            for rank, (section, type_name) in enumerate(zip(sections, type_names, strict=False)):
                if section and t in section:
                    token_best = (rank, type_name)
                    break
            if token_best is None:
                ok = False
                break
            score += token_best[0]
            if token_best[0] < best_rank:
                best_rank, best_type = token_best
        row = route.as_dict()
        row["kind"] = "api"
        row["group"] = FRIENDLY_GROUPS.get((route.domain, route.method))
        if ok:
            row["matched"] = best_type
            rows_word.append((score, route.target, row))
            continue
        # words AND 全零命中：frags 回退（整句「北向资金净买入」→ bigram「北向」
        # 可命中）。IDF 加权让稀有片段（北向）压过泛片段（资金）。
        if not frags:
            continue
        frag_score = 0.0
        for f in frags:
            if any(sec and f in sec for sec in sections):
                frag_score += frag_idf.get(f, 1.0)
        if frag_score <= 0:
            continue
        row["matched"] = "cnfrag"
        rows_frag.append((-round(frag_score, 4), route.target, row))
    rows_word.sort(key=lambda t: (t[0], t[1]))
    rows_frag.sort(key=lambda t: t[0])
    ordered = rows_word if rows_word else rows_frag
    return [row for _, _, row in ordered[:limit]]


def route_contract(target: str) -> dict[str, Any]:
    route = find_route(target)
    data = route.as_dict()
    data.update({
        "kind": "api",
        "units": "Return units are normalized by the SDK; ratios/percentiles default to decimals, amounts/prices=yuan, volume=shares",
        "batch": "Friendly APIs do not go through wmshare_batch; for multiple symbols look up the same-name catalog function and use batch",
        "allowed_arguments": list(route.parameters),
    })
    return data


def batchable_catalog_functions() -> tuple[str, ...]:
    """Return catalog functions that can batch symbols without required extra params."""
    import wmshare

    cat = wmshare.load()
    functions = cat.inventory.get("functions") or []
    symbol_names = {"sym", "symbol", "stk"}
    out: list[str] = []
    for item in functions:
        name = item.get("name")
        if not name:
            continue
        params = cat.inventory_params(name) or []
        if not any(
            param.get("type") == "string" and param.get("name") in symbol_names
            for param in params
        ):
            continue
        if any(
            param.get("required") and param.get("name") not in symbol_names
            for param in params
        ):
            continue
        out.append(str(name))
    return tuple(sorted(out))


def invoke_api(
    client: Any,
    target: str,
    arguments: dict[str, Any] | None,
    *,
    market: str,
    raw: bool,
    units: str,
) -> Any:
    """Invoke one friendly API with MCP-safe argument validation."""
    route = find_route(target)
    if (route.domain, route.method) in MCP_DENIED_ROUTES:
        raise GatewayPolicyError(
            f"{route.target} writes to arbitrary paths and is not exposed by the MCP gateway; "
            "call the local Python SDK directly (wmshare.Client / examples/14) and control output directories in your own environment")
    if route.domain == "intl" and market not in {"hk", "us"}:
        raise ValueError(
            "intl APIs require a HK/US market client: market must be hk/us; "
            "do not use a cn client for HK/US-specific data"
        )
    args = dict(arguments or {})
    forbidden = sorted(set(args) & {"_df", "_raw", "_units"})
    if forbidden:
        raise ValueError(f"Passing SDK private options {forbidden} via arguments is forbidden; use the tool's raw/units options")
    fn = getattr(client, route.domain)
    fn = getattr(fn, route.method)
    # Validate against introspected class metadata, not arbitrary doubles/spies.
    allowed = set(route.parameters)
    unknown = sorted(set(args) - allowed)
    if unknown:
        raise ValueError(
            f"Unknown parameters {unknown}; {route.target} allows {sorted(allowed)}"
        )
    call_args = dict(args)
    if raw:
        if not route.supports_raw:
            raise ValueError(f"{route.target} does not support raw=True")
        call_args["_raw"] = True
    if units != "base":
        if not route.supports_units:
            raise ValueError(f"{route.target} does not support units={units!r}")
        call_args["_units"] = units
    return fn(**call_args)


__all__ = [
    "ApiRoute",
    "DENIED_CLIENT_METHODS",
    "GatewayPolicyError",
    "MCP_DENIED_ROUTES",
    "api_routes",
    "batchable_catalog_functions",
    "find_route",
    "invoke_api",
    "route_contract",
    "route_count",
    "search_routes",
]
