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
MarketArg = Annotated[MarketName | None, Field(description="目标市场 cn/hk/us；缺省用 server 配置市场")]
OutputArg = Annotated[OutputMode, Field(description="sample 返回样例；count 只返回计数；summary 返回压缩摘要")]
MaxRowsArg = Annotated[int, Field(ge=1, le=MAX_ROWS, description="单次返回的最大行数，硬上限 200")]
LimitArg = Annotated[int, Field(ge=1, le=100, description="返回条数上限")]
DateArg = Annotated[str | None, Field(description="日期，格式 YYYY-MM-DD")]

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
            f"{SOURCE}：29 个 task tools 覆盖高频与结论级数据面；长尾 friendly API 用 "
            "wmshare_call(mode='api')，目录函数批量用 wmshare_batch(params=...)。"
            "先离线 search/contract，再取数；多标的不要逐票循环。"
            "按意图选工具：估值分位→wmshare_metrics($PCT_*)或 "
            "wmshare_valuation(action='hist_stats')；指数估值→wmshare_market"
            "(domain='index')；全市场选股→wmshare_screen(action='query')；"
            "收息排行/诊断→wmshare_income；单股回测→wmshare_backtest；"
            "ETF 净值/溢价/持仓→wmshare_etf；宏观时序→wmshare_macro；"
            "龙虎榜→wmshare_toplist；期货主力→wmshare_futures；"
            "公告 PDF 结构化→wmshare_pdf；名字/代码不确定→先 "
            "wmshare_search/wmshare_symbols。"
            "N 票×指标当前值截面→wmshare_screen(action='query', params={'fields':[…]}) "
            "（服务端索引一次查完，勿逐票 metrics）；动手前大消耗用 "
            "wmshare_call(mode='cost') 预估（批量省请求次数不省算力）。"
            "比率/涨跌幅/分位/占比一律小数（0.0396=3.96%，0.803=80.3%），金额=元，量=股；"
            "*_pct 无例外。DataError 是数据守护报警，不要静默忽略。"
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
        """查看版本、市场、凭证、目录、能力覆盖和配置指引（零凭证可用）。"""
        return tools.status(rt, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_search(
        query: Annotated[str, Field(description="中文关键词、英文函数名、指标码、标的名或代码；多词空白切分（AND），命中行附类目 group、场景匹配类型 matched 与推荐门面")],
        kind: Annotated[
            Literal["all", "function", "metric", "symbol", "api"],
            Field(description=f"检索类型；api 搜索 {apis.route_count()} 个 SDK friendly API"),
        ] = "all",
        market: MarketArg = None,
        limit: Annotated[int, Field(ge=1, le=50, description="最多返回条数")] = 10,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 20,
    ) -> dict[str, Any]:
        """离线搜索函数、指标码、friendly API 和标的；任何名字/代码先查这里。"""
        return tools.search(rt, query, kind=kind, market=market, limit=limit,
                            output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_contract(
        name: Annotated[str, Field(description="目录函数名、指标码或 friendly API target")],
        kind: Annotated[
            Literal["function", "metric", "api"],
            Field(description="合同类型：catalog function、指标码或 SDK friendly API"),
        ] = "function",
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 50,
    ) -> dict[str, Any]:
        """查询函数、指标或 friendly API 合同：参数、返回、单位、示例、推荐 tool。"""
        return tools.contract(rt, name, kind=kind, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_symbols(
        query: Annotated[str, Field(description="公司名、拼音、别名或证券代码")],
        market: MarketArg = None,
        limit: Annotated[int, Field(ge=1, le=50, description="最多返回标的数")] = 20,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 20,
    ) -> dict[str, Any]:
        """把公司名、拼音、别名或代码解析为 SDK 标的代码。"""
        return tools.symbols(rt, query, market=market, limit=limit,
                             output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_quote(
        symbols: Annotated[list[str], Field(description="同市场标的列表；多只自动批量，不要逐票循环")],
        market: MarketArg = None,
        live: Annotated[bool, Field(description="true=盘中最新；false=最近快照")] = True,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 50,
    ) -> dict[str, Any]:
        """取一只或多只同市场标的的最新/盘中报价；多只自动批量。"""
        return tools.quote(rt, symbols, market=market, live=live,
                           output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_history(
        symbol: Annotated[str, Field(description="标的代码；先用 wmshare_symbols 解析")],
        market: MarketArg = None,
        n: Annotated[int | None, Field(ge=1, le=10000, description="最近 K 线根数；与 begin/end 二选一")] = None,
        adj: Annotated[Literal["qfq", "hfq"] | None, Field(description="复权：qfq 前复权或 hfq 后复权")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """取个股日 K：支持 n、前/后复权和 begin/end 区间；begin/end 必须成对。

        多票批量走 wmshare_batch(function='kline.query_bars', symbols=[...])；勿逐票循环本工具。"""
        return tools.history(rt, symbol, market=market, n=n, adj=adj,
                             begin=begin, end=end, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_metrics(
        symbol: Annotated[str, Field(description="标的代码")],
        codes: Annotated[list[str], Field(description="离线目录中真实存在的指标码；先 search 再调用")],
        market: MarketArg = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """先校验指标码存在，再批量取一只标的的多个指标当前值（单票多码）。

        多票指标截面用 wmshare_screen(action='query', where=..., params={'fields': codes})
        （服务端索引一次查完，EC 不随标的数放大）或 wmshare_valuation(action='daily_basic_multi')；勿逐票循环本工具。"""
        return tools.metrics(rt, symbol, codes, market=market,
                             output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_company(
        symbol: Annotated[str, Field(description="标的代码")],
        market: MarketArg = None,
        include: Annotated[list[CompanyBlock] | None, Field(description="公司研究包含的块；缺省取高频研究包")] = None,
        years: Annotated[int, Field(ge=1, le=10, description="报表年份数")] = 3,
        limit: Annotated[int, Field(ge=1, le=100, description="分红/公告等块条数")] = 20,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """取公司研究包：档案、报表、指标、分红、公告等可选块（单票）。

        多票对比先用 wmshare_screen(action='query') 圈定候选再逐个深查；勿全市场循环本工具。"""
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
            Field(description="筛选动作；boolean 需要 symbol/test，query 需要 where"),
        ],
        symbol: Annotated[str | None, Field(description="单票筛选用的标的代码")] = None,
        test: Annotated[
            Literal[
                "limit_up", "limit_down", "above_ma20", "ma60_up", "breakout_ma20",
                "momentum_20d", "pullback_20d", "volume_spike",
            ] | None,
            Field(description="action=boolean 时的筛选器"),
        ] = None,
        params: Annotated[dict[str, Any] | None, Field(description="筛选器额外参数，如 min_chg/min_ratio；query 可带 order/offset/fields")] = None,
        idx: Annotated[str | None, Field(description="宽度/涨跌榜/条件选股的服务端索引键")] = None,
        industry: Annotated[str | None, Field(description="industry_members 需要的行业 id")] = None,
        limit: LimitArg = 20,
        desc: Annotated[bool, Field(description="top_movers / query 的 order 是否降序")] = True,
        where: Annotated[str | None, Field(description="action=query 的条件表达式（$码 用 && / || / !，比率=小数）")] = None,
        normalize_last: Annotated[bool, Field(description="action=query 时是否把未带 _LAST 的已物化指标码自动归一到 *_LAST（默认开启）")] = True,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 100,
    ) -> dict[str, Any]:
        """取单票筛选、全市场条件选股、宽度、行业分布、涨跌榜或行业成分。

        示例：action='query', where='$ROE_TTM_LAST>0.15', limit=20（全市场条件选股，
        data.count=真实命中数）；action='breadth_summary'（涨跌全景）；
        action='boolean', symbol='600519', test='above_ma20'（单票筛选）。"""
        return tools.screen(rt, action, symbol=symbol, test=test, params=params,
                            idx=idx, industry=industry, limit=limit, desc=desc,
                            where=where, output=output, max_rows=max_rows,
                            normalize_last=normalize_last)

    @mcp.tool()
    @protocol
    def wmshare_disclosures(
        kind: Annotated[
            Literal["notice", "filing", "forecast", "dividend", "workout"],
            Field(description="披露族；高级公告查询请用 wmshare_notice"),
        ] = "notice",
        symbol: Annotated[str | None, Field(description="单票查询标的；部分全市场查询可空")] = None,
        market: MarketArg = None,
        window: Annotated[str, Field(description="相对窗口，如 3m/6m/1y 或正整数天数")] = "3m",
        keyword: Annotated[str, Field(description="公告标题关键词")] = "",
        begin: DateArg = None,
        end: DateArg = None,
        limit: LimitArg = 20,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 100,
    ) -> dict[str, Any]:
        """取公告、定期报告、业绩事件、分红历史或契约套利事件。

        示例：kind='notice', symbol='600519', window='3m'（近三个月公告）；
        kind='filing'（定期报告清单；美股 ticker 自动路由 intl.query_filings，
        返回 SEC 申报清单+原文 url；A 股走 filings.list）；
        kind='dividend', symbol='600519'（分红历史）。
        公告 PDF 正文结构化请用 wmshare_pdf。
        单票区间回看才是本工具；全市场公告流用 wmshare_notice(action='recent'/'on_date')，勿逐票循环。"""
        return tools.disclosures(rt, kind, symbol=symbol, market=market,
                                 window=window, keyword=keyword, begin=begin,
                                 end=end, limit=limit, output=output,
                                 max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_statement(
        action: Annotated[StatementAction, Field(description="报表动作")],
        symbol: Annotated[str | None, Field(description="标的代码；所有 action 都需要")] = None,
        market: MarketArg = None,
        years: Annotated[int, Field(ge=1, le=10, description="报表期数")] = 5,
        code: Annotated[str | None, Field(description="notes 必需：附注科目目录代码或中文名（如 MFNS/货币资金）；ops 必需：经营域域名（如 ops.reserves/ops.production_sales）")] = None,
        period: Annotated[str | None, Field(description="notes/policies 报告期 YYYY-MM-DD；缺省取最新期/最新年报")] = None,
        hist_years: Annotated[int | None, Field(ge=0, le=30, description="policies 历史卡截取最近 N 期，0=全期")] = 0,
        with_quote: Annotated[bool, Field(description="policies 当期卡是否含 quote 政策原文（False 省 EC）")] = True,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """取三大报表（cn/hk/us 宽表）、审计意见，或财报深研提取库视图
        （仅 A 股）：notes 附注明细 / notes_index 附注覆盖角标 / policies
        会计政策卡（当期含 quote 原文 + hist 全期历史卡）/ ops 经营域二维
        表卡（年报产销/产能/储量/采购/客户等，code=域名、period=逗号分隔
        年份可选如 '2024,2023'）。

        示例：action='notes', symbol='600519', code='货币资金'（该科目最新
        期附注）；action='policies', symbol='600519', hist_years=3（最近 3
        期政策卡 diff 底稿）；action='ops', symbol='600497',
        code='ops.reserves'（资源储量二维表卡）。

        EC 档位（2026-11-26 test-api 实测）：notes 显式期 ≈1.4 万 / 缺省期
        ≈68 万（先跑全量角标解析，例行查询请显式传 period）；notes_index
        ≈97 万（勿循环调用）；policies ≈3.8 万~7.3 万；ops 单卡
        ≈7.2k~8.4k（2026-12-05 实测）。
        单票接口：多票报表暂无批量工具，勿逐票循环（尤其 notes_index 冷调）。
        """
        return tools.statement(rt, action, symbol=symbol, market=market,
                               years=years, code=code, period=period,
                               hist_years=hist_years, with_quote=with_quote,
                               output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_segments(
        action: Annotated[SegmentAction, Field(description="经营分部动作")],
        symbol: Annotated[str | None, Field(description="标的代码；所有 action 都需要")] = None,
        market: MarketArg = None,
        source: Annotated[
            Literal["clean", "raw"],
            Field(description="分部数据源：clean 规范视图或 raw 原始视图"),
        ] = "clean",
        limit: LimitArg = 20,
        dimension: Annotated[
            Literal["business", "products", "region"],
            Field(description="history 专属：business 业务线 / products 分产品 / region 分地区"),
        ] = "business",
        n: Annotated[int, Field(description="history 专属：最近 N 期（1–28，缺省 11；years 显式时忽略）")] = 11,
        years: Annotated[list[int] | None, Field(description="history 专属：显式年份列表，给定时忽略 n")] = None,
        sampling: Annotated[
            Literal["annual", "quarter"],
            Field(description="history 专属：annual 仅年报 Q4 / quarter 全部采样点"),
        ] = "annual",
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """取经营分部的覆盖度、可用报告期、四维快照或多期序列。

        多票批量走 wmshare_batch(function='segments.snapshot', symbols=[...])；勿逐票循环本工具。"""
        return tools.segments(rt, action, symbol=symbol, market=market,
                              source=source, limit=limit, dimension=dimension,
                              n=n, years=years, sampling=sampling,
                              output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_dividend(
        action: Annotated[DividendAction, Field(description="分红动作")],
        symbol: Annotated[str | None, Field(description="标的代码；所有 action 都需要")] = None,
        market: MarketArg = None,
        limit: Annotated[int | None, Field(ge=1, le=1000, description="history 返回条数")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        window: Annotated[str, Field(description="window_stats 窗口，如 3y/5y")] = "3y",
        min_yield: Annotated[float | None, Field(description="最低股息率，小数；0.03=3%")] = None,
        payout_min: Annotated[float | None, Field(description="派息率下限，小数")] = None,
        payout_max: Annotated[float | None, Field(description="派息率上限，小数")] = None,
        min_pct: Annotated[float | None, Field(description="低估高分红的估值分位门槛，小数")] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """取分红历史、DPS、TTM 指标、窗口统计和质量筛选；率值均为小数。

        示例：action='yield_ttm', symbol='600519'（TTM 股息率 0.0396=3.96%）；
        action='screen_quality', symbol='600519'（单票质量筛选）。
        全市场收息排行/单票诊断请用 wmshare_income。"""
        return tools.dividend(rt, action, symbol=symbol, market=market,
                              limit=limit, begin=begin, end=end, window=window,
                              min_yield=min_yield, payout_min=payout_min,
                              payout_max=payout_max, min_pct=min_pct,
                              output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_income(
        action: Annotated[IncomeAction, Field(description="rating=全市场排行 / diagnose=批量诊断 / calendar=分红日历 / decomp=N 年持有收益拆解")],
        symbols: Annotated[list[str] | None, Field(description="diagnose/decomp 需要的标的列表（decomp ≤10 只）")] = None,
        top_n: Annotated[int, Field(ge=1, le=200, description="rating 排行条数")] = 20,
        grade: Annotated[str | None, Field(description="rating 评级过滤（如 strong）")] = None,
        industry: Annotated[str | None, Field(description="rating 行业过滤")] = None,
        min_yield: Annotated[float | None, Field(description="rating 最低股息率，小数；0.04=4%")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        years: Annotated[int, Field(ge=1, le=10, description="decomp 持有年数（口径 3/5/10）")] = 10,
        include_history: Annotated[bool, Field(description="diagnose deep 档：带分红史与方案（+18k EC/票）")] = False,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """收息闭环（仅 A 股）：全市场排行、批量诊断、分红日历、N 年持有收益拆解。

        rating ≈15k~70k EC 且榜单由 cron 物化（16:50/19:40）——冷缓存返回
        ok=false 时如实转述稍后重试，勿现场重算全市场评分。
        """
        return tools.income(rt, action, symbols=symbols, top_n=top_n,
                            grade=grade, industry=industry, min_yield=min_yield,
                            begin=begin, end=end, years=years,
                            include_history=include_history,
                            output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_estimates(
        action: Annotated[EstimateAction, Field(description="盈利预测/评级/研报/披露日动作")],
        symbol: Annotated[str | None, Field(description="标的代码；所有 action 都需要")] = None,
        market: MarketArg = None,
        limit: LimitArg = 8,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """取机构盈利预测、预测明细、评级、研报和财报披露日程。

        示例：action='forecast', symbol='600519'（逐年 EPS/PE）；
        action='next_disclosure', symbol='600519'（下次披露日）；
        action='yjkb_latest'（最新业绩快报）。
        仅 A 股（无目标价字段）；港股一致预期/分券商预测走 wmshare_intl(query_profit_forecast*)；
        美股无卖方一致预期/评级/目标价源。
        多票批量走 wmshare_batch(function='estimates.query_forecast', symbols=[...])；勿逐票循环本工具。"""
        return tools.estimates(rt, action, symbol=symbol, market=market,
                               limit=limit, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_corporate(
        action: Annotated[CorporateAction, Field(description="公司治理/股权/质押/增减持动作")],
        symbol: Annotated[str | None, Field(description="标的代码；全市场质押汇总 actions 可空")] = None,
        market: MarketArg = None,
        limit: LimitArg = 20,
        annual: Annotated[int | None, Field(description="*_at 查询的年报年度，如 2024")] = None,
        sampling: Annotated[str | None, Field(description="*_at 查询的报告期采样，如 Q4")] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """取股东、股本、增减持、质押、回购、高管、担保、诉讼、违规和机构持仓。

        示例：action='query_holder10', symbol='600519'（十大股东）；
        action='query_pledge_summary', symbol='600519'（质押汇总）；
        action='query_release', symbol='600519'（解禁排期）。
        单票 action 的多票批量走 wmshare_batch(function='equity.<action 名>', symbols=[...])；勿逐票循环本工具。"""
        return tools.corporate(rt, action, symbol=symbol, market=market,
                               limit=limit, annual=annual, sampling=sampling,
                               output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_market(
        domain: Annotated[
            MarketDomain,
            Field(description="市场数据域：分钟/资金流/两融/转债/指数/估值/证券全集"),
        ],
        action: Annotated[
            MarketAction,
            Field(description=f"合法组合（domain→action|action）：{MARKET_ACTIONS_TEXT}"),
        ],
        symbol: Annotated[str | None, Field(description="标的代码；全集/转债全市场/指数 keys 可空")] = None,
        market: MarketArg = None,
        key: Annotated[str | None, Field(description="指数键；members/weights/valuation 需要")] = None,
        n: Annotated[int | None, Field(ge=1, le=10000, description="历史窗口条数")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        points: Annotated[int | None, Field(ge=1, le=1000, description="指数估值时序采样点数")] = None,
        sort_by: Annotated[str | None, Field(description="指数成分排序字段")] = None,
        top_n: Annotated[int | None, Field(ge=1, le=200, description="指数成员/权重返回条数")] = None,
        metric: Annotated[
            Literal["pe", "pb", "ps", "pr"],
            Field(description="估值历史指标；金融/亏损股建议 pb"),
        ] = "pe",
        window: Annotated[str, Field(description="估值历史窗口，最大 3y")] = "3y",
        level: Annotated[int | None, Field(ge=1, le=3, description="行业目录层级")] = None,
        trig: Annotated[float | None, Field(description="可转债强赎触发价，元")] = None,
        src: Annotated[
            str | None,
            Field(description="板块资金流来源 ths_concept/ths_industry/dc（domain='board'）"),
        ] = None,
        date: Annotated[
            str | None,
            Field(
                description="日期 YYYY-MM-DD；domain='kline' 且 action='min_bars' "
                "时为交易日（缺省=最新已 seal 交易日）"
            ),
        ] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """取 1 分钟分时、历史分钟分时（seal 档）、资金流、两融、可转债、指数、
        估值历史、证券全集与板块资金流。

        kline/minute 与 kline/min_bars 三市场同入口（cn/hk/us；码制 A股 6 位 /
        港股 5 位补零 / 美股 ticker；ETF 与股票同一 seal 链路、从上线日起累积；
        2026-12-08 起三市场 seal 档带采样 OHLC，最近 5 日缺 OHLC 按需回补；
        live/bars_live 仍仅股票）。kline/minute 单票单次实测 ≈6.4 万 EC
        （241 桶逐行构造），批量/全市场勿用；历史档用 min_bars（≈123 EC/次，
        滚动保留近期交易日）。

        示例：domain='index', action='trend', key='index.hs300'（PE/PB 历史分位）；
        domain='board', action='moneyflow_last', src='ths_concept'（概念板块资金流）；
        domain='moneyflow', action='bars', symbol='600519', n=20（主力资金流）；
        domain='kline', action='min_bars', symbol='600519', date='2026-12-01'
        （历史分钟分时、CN 241 桶、量额累计、≈123 EC/次）；
        domain='kline', action='min_bars', symbol='510300', date='2026-12-02'
        （ETF 同入口，ETF 档从上线日起累积）；
        domain='kline', action='min_bars', symbol='00700' / 'AAPL'
        （港股 5 位补零 / 美股 ticker，2026-12 三市场）。"""
        return tools.market(rt, domain, action, symbol=symbol, market=market,
                            key=key, n=n, begin=begin, end=end, points=points,
                            sort_by=sort_by, top_n=top_n, metric=metric,
                            window=window, level=level, trig=trig,
                            src=src, date=date,
                            output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_valuation(
        action: Annotated[ValuationAction, Field(description="hist_stats=历史分位统计 / daily_basic=单票基础指标 / daily_basic_multi=多票 / daily_basic_coverage=覆盖面")],
        symbol: Annotated[str | None, Field(description="标的代码；daily_basic_multi 用 symbols")] = None,
        symbols: Annotated[list[str] | None, Field(description="daily_basic_multi 需要的标的列表")] = None,
        metric: Annotated[ValuationMetric, Field(description="hist_stats 指标；金融/亏损股建议 pb")] = "pe",
        window: Annotated[str, Field(description="hist_stats 窗口 3y/5y/10y（未知窗口显式报错）")] = "3y",
        begin: DateArg = None,
        end: DateArg = None,
        fields: Annotated[str | None, Field(description="daily_basic 列投影，逗号分隔")] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """估值历史统计与基础指标（仅 A 股）：PE/PB/PS/PR 的均值/中位/分位与多日多票面板。

        示例：action='hist_stats', symbol='600519', metric='pe', window='5y'；
        action='daily_basic_multi', symbols=['600519','000001'], begin=..., end=...。
        指数/行业的估值分位走 wmshare_market(domain='index', action='trend')。
        """
        return tools.valuation(rt, action, symbol=symbol, symbols=symbols,
                               metric=metric, window=window, begin=begin,
                               end=end, fields=fields, output=output,
                               max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_etf(
        action: Annotated[EtfAction, Field(description="card=一页档案 / nav=净值 / share=份额 / div=分红 / portfolio=持仓 / profile=产品档案 / premium=折溢价 / asset=资产配置 / rank=榜单指标")],
        symbol: Annotated[str, Field(description="ETF 场内代码，如 510300.SH 或裸码")],
        mode: Annotated[
            Literal["latest", "series"],
            Field(description="latest=当前值；series=时序（card/nav/share/premium 支持）"),
        ] = "latest",
        limit: Annotated[int | None, Field(ge=1, le=200, description="rank 返回条数")] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """ETF 九视图（仅 A 股场内）：档案/净值/份额/分红/持仓/折溢价/资产配置/榜单一次取齐。

        示例：action='card', symbol='510300'（九路数据合一页）；
        action='premium', symbol='510300', mode='series'（折溢价时序）；
        action='portfolio', symbol='510300'（最新季前十大持仓）。
        单票视图：暂无批量工具，多票勿大量逐票循环。
        """
        return tools.etf(rt, action, symbol=symbol, mode=mode, limit=limit,
                         output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_backtest(
        symbol: Annotated[str, Field(description="标的代码（仅 A 股）")],
        rule: Annotated[BacktestRule, Field(description="ma_cross=均线金叉/死叉；pe/pb/ps/pr=估值阈值")] = "ma_cross",
        fast: Annotated[int | None, Field(ge=2, le=250, description="ma_cross 快线周期")] = None,
        slow: Annotated[int | None, Field(ge=2, le=250, description="ma_cross 慢线周期")] = None,
        buy: Annotated[float | None, Field(description="估值规则买入阈值（pe/pb 为倍数）")] = None,
        sell: Annotated[float | None, Field(description="估值规则卖出阈值")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        adj: Annotated[str | None, Field(description="复权 qfq/hfq；缺省 qfq")] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 100,
    ) -> dict[str, Any]:
        """单股买卖点回测（仅 A 股）：成交明细 + 净值/回撤/胜率，固定口径次日开盘、T+1、整手。

        固定参数不可调：初始资金 100 万、佣金/印花固定、100 股整手。
        全历史估值回测可达 ~40 万 EC——先用 wmshare_call(mode='cost') 预估再跑。
        """
        return tools.backtest(rt, symbol, rule=rule, fast=fast, slow=slow,
                              buy=buy, sell=sell, begin=begin, end=end,
                              adj=adj, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_macro(
        action: Annotated[MacroAction, Field(description="query=近 n 期时序 / asof=最新一期值 / sampling=采样频率 / reserve=储备项清单 / reserve_history=储备时序（code 传 forex 或 gold） / us_topics=美宏观主题树 / us_search=美宏观序列检索（code 传关键词）/ us_series=美宏观序列点（code 传序列 id 如 GDP）")],
        code: Annotated[str, Field(description="宏观指标码，如 $CPI/$GDP/$M2；先 wmshare_search 查码。us_* 系列传美宏观序列 id 或关键词（如 GDP/DGS10/通胀）")],
        n: Annotated[int, Field(ge=1, le=100, description="query 返回期数")] = 6,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """宏观指标时序/最新值/采样频率（上游原值口径：价格指数=点、流量存量=元、收益率=小数）。

        示例：action='query', code='$CPI', n=6（近 6 个月 CPI）；
        action='asof', code='$GDP'（最新一期 GDP）；action='sampling', code='$CPI'；
        action='reserve', code='forex'（储备项清单，含 sdr 不可用标注）；
        action='reserve_history', code='forex', n=12（近 12 个月储备时序）。
        储备值单位：美元数值（外汇≈3.4e12、黄金≈3.1e11），非亿元/非亿美元。
        """
        return tools.macro(rt, action, code=code, n=n, output=output,
                           max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_fx(
        action: Annotated[FxAction, Field(description="rate=最新汇率 / history=日线 / bars=区间日线 / list=在库币种")],
        ccy: Annotated[str, Field(description="币种 ISO 代码，如 USD/EUR/JPY/HKD；list 时可留空")] = "USD",
        n: Annotated[int, Field(ge=1, le=500, description="history 返回根数")] = 30,
        begin: Annotated[str | None, Field(description="bars 起始日 YYYY-MM-DD")] = None,
        end: Annotated[str | None, Field(description="bars 结束日 YYYY-MM-DD")] = None,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """人民币外汇汇率（央行中间价 + 中行牌价，日频；每 1 单位外币折人民币）。

        middle/buy 均为「每 1 单位外币折人民币」（USD≈7.1、JPY≈0.042、HKD≈0.86）；
        上游原始中间价是每 100 外币口径（美元≈710），SDK 已统一 /100 归一。
        middle=央行中间价（缺失前向填充、连续）；buy=中行汇买价（仅发布日写入、可能有缺口）。

        示例：action='rate', ccy='USD'（最新美元中间价）；
        action='history', ccy='USD', n=30（近 30 个交易日）；action='list'（在库币种）。
        """
        return tools.fx(rt, action, ccy=ccy, n=n, begin=begin, end=end,
                        output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_toplist(
        action: Annotated[ToplistAction, Field(description="by_date=按交易日全榜 / by_symbol=按标的上榜历史")],
        symbol: Annotated[str | None, Field(description="by_symbol 需要的标的代码")] = None,
        trade_date: Annotated[str | None, Field(description="by_date 需要的交易日 YYYY-MM-DD")] = None,
        limit: Annotated[int, Field(ge=1, le=200, description="返回条数")] = 100,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """龙虎榜（仅 A 股）：按交易日取全榜或按标的取上榜历史。

        成本实测：冷查 ≈12,837 EC、热查 ≈154 EC——用近期交易日更省。
        示例：action='by_date', trade_date='2026-11-20'；
        action='by_symbol', symbol='600519'。
        """
        return tools.toplist(rt, action, symbol=symbol, trade_date=trade_date,
                             limit=limit, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_futures(
        action: Annotated[FuturesAction, Field(description="get=合约字段取值 / mapping=主力连续映射 / snapshot=合约快照 / bars=主力连续历史K线 / receipts=交易所仓单快照（按月） / holding=每日持仓排名（按合约） / settle=每日结算参数 / inventory=品种库存日序列 / inventory_latest=全品种最新库存截面 / inventory_varieties=库存品种目录 / contracts=期货合约主档 / daily=期货全合约日线")],
        code: Annotated[str | None, Field(description="get/snapshot/bars/holding 需要的合约/连续代码（如 AL.SHF / RB.SHF / global.CL / A2701）；inventory_latest/inventory_varieties 时可填交易所过滤（如 SHFE）；contracts/daily 时为精确合约代码")] = None,
        symbol: Annotated[str | None, Field(description="mapping 需要的品种代码，如 RB；contracts/daily 时为交易所过滤")] = None,
        field: Annotated[str, Field(description="get 的字段（close/open/…）")] = "close",
        freq: Annotated[str | None, Field(description="频率 d/w/m；snapshot/bars 缺省 d")] = None,
        native: Annotated[bool, Field(description="get=true 保留上游原值口径")] = False,
        n: Annotated[int | None, Field(description="bars 取最近 n 根（日频为交易日根数；默认 120；与 begin/end 二选一）；holding 时为行数上限（默认 200，上限 500）")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        include_delisted: Annotated[bool, Field(description="contracts 时是否包含已退市合约（active_on 有值时忽略）")] = True,
        offset: Annotated[int, Field(description="contracts 时跳过前 N 行，默认 0")] = 0,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """期货主力数据（74 商品+8 金融）：合约字段、主力连续映射、合约快照、历史K线。

        get/snapshot/bars 走 store 直读（交易日行、最新一根随上游日更；snapshot
        输出含 date）。mapping 冷查实测 ≈21.4 万 EC、热查 ≈141 EC——先
        wmshare_call(mode='cost') 预估；begin/end 需成对提供。bars 按行计费
        （冷 ≈190+126 EC/行、同日复跑版本键缓存 ≈135 EC；行数硬顶 d 3000/w 600/m 300），
        长区间建议 freq='m'；周/月线为上游周期 bar（不做二次聚合）。

        holding=每日持仓排名（code=合约如 A2701，begin=交易日，n=行数上限；
        按成交量降序）；settle=每日结算参数（code=合约代码或品种前缀如 CU，
        begin=交易日）。inventory=品种库存日序列（symbol=品种码/连续码/中文名如
        RB，n=行数，begin/end=日期）；inventory_latest=全品种最新库存截面（code
        可填交易所过滤如 SHFE）；inventory_varieties=库存品种目录（79 品种）；
        contracts=期货合约主档（code=contract_code、symbol=exchange、begin=active_on、
        n=limit（默认 500，受 Client.max_limit 约束）；offset/include_delisted
        见参数，10 年基线含已退市）；daily=期货全合约日线（code=contract_code、
        symbol=exchange、begin=trade_date（单日）或与 end 成对区间、n=limit）。
        """
        return tools.futures(rt, action, code=code, symbol=symbol, field=field,
                             freq=freq, native=native, n=n, begin=begin, end=end,
                             include_delisted=include_delisted, offset=offset,
                             output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_pdf(
        action: Annotated[PdfAction, Field(description="search=检索公告文件 / read_markdown=正文结构化为 Markdown / status=解析状态")],
        stock_code: Annotated[str | None, Field(description="search/read_markdown 的标的代码")] = None,
        title: Annotated[str | None, Field(description="search 的标题关键词")] = None,
        begin: DateArg = None,
        end: DateArg = None,
        kind: Annotated[str | None, Field(description="search 的公告类别过滤")] = None,
        file_key: Annotated[str | None, Field(description="read_markdown/status 的文件键（search 结果里拿）")] = None,
        source_url: Annotated[str | None, Field(description="read_markdown/status 的公告原文 URL")] = None,
        period: Annotated[str | None, Field(description="read_markdown 的报告期，如 2025-12-31（配 stock_code 直取定期报告）")] = None,
        limit: Annotated[int, Field(ge=1, le=100, description="search 返回条数")] = 20,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """公告 PDF 结构化（仅 A 股，wmshare 独有面）：检索→状态→正文 Markdown。

        示例：action='search', stock_code='600519'（该司可解析公告）；
        action='read_markdown', stock_code='600519', period='2025-12-31'
        （年报正文结构化）；action='read_markdown', file_key=...。
        报告正文结构化走这里，不要用 wmshare_notice 拿原文链接。
        """
        return tools.pdf(rt, action, stock_code=stock_code, title=title,
                         begin=begin, end=end, kind=kind, file_key=file_key,
                         source_url=source_url, period=period, limit=limit,
                         output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_intl(
        action: Annotated[IntlAction, Field(description="港美股专项动作")],
        symbol: Annotated[str, Field(description="港股或美股标的代码")],
        market: MarketArg = None,
        limit: LimitArg = 20,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """取 CCASS、主要股东、评级、盈利预测、沽空、美股 SEC 申报清单/13F 或发行信息；market 必须 hk/us（可由标的形态推断）。"""
        return tools.intl(rt, action, symbol=symbol, market=market,
                          limit=limit, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_notice(
        action: Annotated[NoticeAction, Field(description="公告高级查询动作")],
        symbol: Annotated[str | None, Field(description="标的代码；recent/by_category/on_date 可空")] = None,
        market: MarketArg = None,
        category: Annotated[str | None, Field(description="by_category 需要的公告类别")] = None,
        date: Annotated[str | None, Field(description="on_date 需要的 YYYY-MM-DD 日期")] = None,
        window: Annotated[str, Field(description="相对窗口，如 3m/6m/1y")] = "3m",
        keyword: Annotated[str, Field(description="公告标题关键词")] = "",
        begin: DateArg = None,
        end: DateArg = None,
        limit: LimitArg = 20,
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """取公告列表、按类别/日期查询、单票区间和回购/减持布尔信号。"""
        return tools.notice(rt, action, symbol=symbol, market=market,
                            category=category, date=date, window=window,
                            keyword=keyword, begin=begin, end=end,
                            limit=limit, output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_batch(
        function: Annotated[str, Field(description="目录函数名；先用 search/contract 确认")],
        symbols: Annotated[list[str], Field(description="同市场标的列表；不要混合 cn/hk/us")],
        market: MarketArg = None,
        batch_size: Annotated[int | None, Field(ge=1, le=500, description="每批标的数")] = None,
        on_batch_error: Annotated[
            Literal["raise", "skip"],
            Field(description="批级错误策略；skip 仍会记录失败批"),
        ] = "skip",
        params: Annotated[dict[str, Any] | None, Field(description="透传给 batch_iter 的目录函数参数")] = None,
        raw: Annotated[bool, Field(description="true 跳过单位规范化，仅诊断用")] = False,
        units: Annotated[
            Literal["base", "native"],
            Field(description="base 保持 SDK 单位守护；native 保留脚本原值"),
        ] = "base",
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = MAX_ROWS,
    ) -> dict[str, Any]:
        """批量调用目录函数；支持 params，返回请求数、错误和 429 续跑位置。"""
        return tools.batch(rt, function, symbols, market=market,
                           batch_size=batch_size, on_batch_error=on_batch_error,
                           params=params, raw=raw, units=units,
                           output=output, max_rows=max_rows)

    @mcp.tool()
    @protocol
    def wmshare_call(
        target: Annotated[str, Field(description="catalog function 或 friendly API 的 domain.method")],
        arguments: Annotated[dict[str, Any] | None, Field(description="目标函数/method 的公开参数")] = None,
        market: MarketArg = None,
        mode: Annotated[
            Literal["catalog", "api", "cost"],
            Field(description="catalog=目录函数；api=SDK friendly API；cost=成本估算（不发请求）"),
        ] = "catalog",
        raw: Annotated[bool, Field(description="true 跳过单位规范化，仅诊断用")] = False,
        units: Annotated[
            Literal["base", "native"],
            Field(description="base 保持 SDK 单位守护；native 保留脚本原值"),
        ] = "base",
        output: OutputArg = "sample",
        max_rows: MaxRowsArg = 100,
    ) -> dict[str, Any]:
        """受控通用网关：目录函数和全部 friendly API 的长尾兜底；禁止 _df。

        cbond.figures / cbond.article 会写任意路径，网关不开放（改本地 SDK）；
        单次调用 EC 超过部署上限（WMSHARE_MCP_MAX_EC）会报 ec_budget。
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
            f"{SOURCE} v{wmshare.__version__}；市场 {rt.market}。"
            f"目录：{stats['domains']} 个数据域、{stats['functions']} 个底层函数；"
            f"friendly API {apis.route_count()} 个。先用 search/contract，"
            "再用 task tools / batch / call。"
        )

    @mcp.resource("wmshare://envelope")
    def envelope() -> str:
        return (
            "所有 task tools 的返回信封（字段级结构另见各工具 outputSchema）："
            '成功 = {"ok":true,"as_of":"数据截止日或空串","data":…,'
            '"meta":{market,source,source_rev,units,row_count,rows_total,'
            'truncated,next_action,retrieved_at,data_freshness[,data_as_of,data_age_days,'
            'freshness_window_days]},"links":{console,docs}}；'
            '失败 = {"ok":false,"as_of":"","error":{kind,code,message,fix[]},'
            '"meta":{source,source_rev,next_action,retrieved_at,data_freshness},'
            '"links":{console,docs}}。'
            "顶层 as_of 与 SDK 门面 {ok,as_of,data,meta} 同层同义（4.9.5 重新引入）；"
            "meta.data_as_of 是同一日期的溯源副本，meta 内不设 as_of 键。"
            "data_freshness=live/stale/unknown：结果含截止日且超过 freshness_window_days"
            "（默认 7 天，WMSHARE_MCP_STALE_DAYS 可覆盖）即为 stale，低频数据请结合"
            " data_as_of 与 DATA_CALENDAR 判断，不要一律当实时。"
            "解析按 ok 分支；ok=false 先读 error.fix 与 meta.next_action 纠错，"
            "不要静默重试。data/error 二选一，SDK 序列化会在缺席一侧补 null（正常现象）。"
            "错误码全集见 docs/ERRORS.md；单位口径见 wmshare://units。"
        )

    @mcp.resource("wmshare://setup")
    def setup() -> str:
        return (
            "不配置凭证也能取真实数据：自动走免注册免费试用（按来源网络限流）。"
            "需要独立、稳定的额度时再配置开放平台 AppID：打开 open.winmale.com 登录 → "
            "右上角「我的」→「开放平台」→「我的应用」，复制 client_id 与 api-key；"
            "然后运行 wmshare-mcp setup --client-id <CLIENT_ID> "
            "--client-secret-stdin --market cn，再运行 wmshare-mcp doctor。"
            "凭证只写入 ~/.wmshare/credentials.env。"
        )

    @mcp.resource("wmshare://units")
    def units() -> str:
        return (
            "基础单位：比率/涨跌幅/分位/占比一律小数（0.0396=3.96%，0.803=80.3%，"
            "0.42=42% 分位）；金额/价格/市值=元；股数/成交量=股。"
            "screener 宽度接口的 *_pct/pct_of_total 2.0 起也是小数，无例外；"
            "展示层才格式化为百分比。"
            "units=native 仅用于诊断，会绕开默认规范化；raw=True（SDK 侧 _raw）同理，"
            "两者都会在返回信封里标出 meta.guards_off=true，禁止把诊断结果当已守护数据。"
        )

    @mcp.resource("wmshare://limits")
    def limits() -> str:
        return (
            "批量走 wmshare_batch，A 股全市场约 12 次请求；一个批次只能一个市场。"
            "429 返回 partial=true、error.kind=LimitError、retry_after_seconds、"
            "completed、resume_start 和 resume_symbols；不要重试已完成部分。"
            "等待限流窗口后用 symbols[resume_start:] 或 resume_symbols 续跑。"
            "单次 MCP 输出最多 200 行，超限时用 summary/count 或缩小范围；"
            "时间序列（date/sas 升序）超限保留最新段，其余列表保留头部。"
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
            "excluded_from_mcp": ["notice_poller", "长驻订阅"],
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
                "wmshare_status 查看凭证与能力",
                "wmshare_symbols/wmshare_search 解析标的、函数、指标或 API",
                "wmshare_contract 查参数与单位",
                "优先用 task tool；多标的用 wmshare_batch",
                "长尾用 wmshare_call(mode='catalog' 或 'api')；"
                "调用前估算 EC 用 wmshare_call(mode='cost', target=..., arguments={...})",
            ],
            "task_tools": list(TOOL_NAMES),
            "generic_modes": {
                "catalog": "目录函数；参数必须匹配离线目录合同",
                "api": "SDK friendly API；参数必须匹配真实方法签名",
            },
            "context_guard": "长结果先 output=summary/count，再按需 sample",
        }
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)

    @mcp.resource("wmshare://catalog/function/{name}")
    def function_contract(name: str) -> str:
        # 内部命名空间（rptdom 等）不提供对外合同：实现细节，只经 friendly API 暴露
        if is_internal_name(name):
            return json.dumps(
                {"error": f"{name} 是内部实现函数，不提供对外合同",
                 "hint": "三表与审计用 cli.statements.*；查 friendly API 用 wmshare_search"},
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
            f"请分析 {symbol}：先用 wmshare_symbols 确认代码，再用 wmshare_history 取近 120 根日 K、"
            "wmshare_metrics 取 PE_TTM 和 TTM 股息率相关目录码，wmshare_notice(action='list') 取近 3 个月公告；"
            "所有率/分位按基础单位读数，最终给出事实和风险。"
        )

    @mcp.prompt()
    def wmshare_fundamental_report(symbol: str) -> str:
        return (
            f"请用 wmshare_company 分析 {symbol}：包含 profile、income、balance、cashflow、"
            "indicators、dividend、notices；用 wmshare_statement/segments 补深挖视图，"
            "先用 output=summary 概览，再对需要的块取 sample。"
        )

    @mcp.prompt()
    def wmshare_market_screen() -> str:
        return (
            "请先用 wmshare_screen(action='breadth_summary') 判断市场宽度，"
            "再看 top_movers 或 industry_members；候选标的用 wmshare_batch 批量核对，"
            "不要逐票循环请求。"
        )


__all__ = ["build_server", "runtime_from_env", "MARKETS"]
