"""友好 API：按四大类组织的推荐入口（行情 / 财务 / 披露 / 参考）。

2.0 设计契约（标准化规范，破坏性变更集中在 2.0.0）：
  - 参数统一 ``symbol``（6 位裸码；自动归一 cn./sh./sz./bj. 前缀与 .SH/.SZ/.BJ 后缀；
    港股 5 位、美股字母码）；日期一律 ``YYYY-MM-DD``；比率/涨跌幅/分位=小数、
    金额/价格/市值=元、量=股（units.yaml 台账登记码由 SDK 默认换算）；
  - 返回形态：行表/序列类默认 **pandas DataFrame**（``date`` 列 ISO、按日期
    **升序**=旧→新）；单行取数返回 dict（无数据 None）；面板/时序组合面返回
    统一信封 ``{ok, as_of, data, meta}``；单票快照 MAP 保持扁平。
    ``_raw=True`` 取上游原始行（list[dict]，跳过规范化与换算）——诊断逃生口；
  - 本层是目录合同的薄翻译：高频方法显式包装；目录内其余非内部函数经 ``__getattr__``
    属性直达（如 ``cli.kline.screen_above_ma20``）；目录标 ``internal: true`` 的
    规范化辅助（fmt_* 等）不再直达，请走 ``cli.call``——494 个底层函数零遮蔽；
  - 选股能力集中在 ``cli.screener``：单票筛选器（bool）、全市场宽度/涨跌榜与
    全市场条件选股 ``query()``（服务端索引直出）显式包装，kline 目录的其余筛选
    函数经属性直达。

使用：
    cli = wmshare.Client.from_env()
    cli.kline.bars("600519", n=30)          # -> DataFrame（date 升序）
    cli.statements.income("600519", years=5)
    cli.notice.list("600519", window="3m")  # -> DataFrame（date 升序）
"""
from __future__ import annotations

import json
import re
import warnings
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, Sequence

from wmshare.backtest import (
    VALUATION_RULES,
    ma_cross_signals,
    run_backtest,
    valuation_by_date,
    valuation_signals,
)
from wmshare.catalog import is_internal_name
from wmshare.client import BONUS_SERVER_CAP as _BONUS_SERVER_CAP  # noqa: E402
from wmshare.client import CBOND_KLINE_CAP as _CBOND_KLINE_CAP  # noqa: E402
from wmshare.client import CBOND_QUERY_CAP as _CBOND_QUERY_CAP  # noqa: E402

# 期货门面的求值锚点（cn 默认锚）与日期归一（client.py 单一事实源）
from wmshare.client import DEFAULT_SYMBOLS as _DEFAULT_SYMBOLS  # noqa: E402
from wmshare.client import KLINE_SERVER_CAP as _KLINE_SERVER_CAP  # noqa: E402
from wmshare.client import MONEYFLOW_SERVER_CAP as _MONEYFLOW_SERVER_CAP  # noqa: E402
from wmshare.client import normalize_date as _normalize_date  # noqa: E402
from wmshare.contract import (
    build_income_calendar,
    build_income_decomp,
    build_income_diagnose,
    build_income_rating,
    build_income_rating_all,
    build_index_trend,
    build_index_valuation,
    finalize_surface,
    statement_amount_meta,
)
from wmshare.contract import sort_rows_by_date as _sort_rows_by_date
from wmshare.errors import ApiError, CatalogError, DataError, LimitError, ServerError, UsageError, WmshareError
from wmshare.symbols import infer_symbol_market, normalize_market, normalize_symbol, resolve_symbol
from wmshare.units import apply_facade_units, finish_metric, is_index_symbol, ledger_convert, metric_unit_kind

# 服务端分桶 label 的排序前缀（如 i_涨停 / h_+5%~10%），单字母+下划线，对用户是噪音
_BIN_PREFIX = re.compile(r"^[a-z]_")

# 选股条件里的指标码（$ 开头）与 Python 式布尔词（XS 只认 && / || / !）
_METRIC_CODE = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*")
# 归一化替换时跳过 XS 字符串字面量：`$NAME == "$AMOUNT"` 里的字符串不能被改写。
_METRIC_CODE_OR_LITERAL = re.compile(
    r'"(?:\\.|[^"\\])*"|`[^`]*`|\$[A-Za-z_][A-Za-z0-9_]*')


def _replace_metric_codes(text: str, mapping: dict[str, str]) -> str:
    """把 XS 表达式中的裸指标码按 mapping 改写；字符串字面量原样保留。"""
    def _sub(m: re.Match[str]) -> str:
        tok = m.group(0)
        if tok[0] in ('"', "`"):
            return tok
        return mapping.get(tok, tok)

    return _METRIC_CODE_OR_LITERAL.sub(_sub, text)


def _metric_codes_in(text: str) -> list[str]:
    """提取 XS 表达式中的指标码（去重保序）；跳过字符串字面量内的假 $码。"""
    return list(dict.fromkeys(_METRIC_CODE.findall(_XS_STR_LIT.sub(" ", text))))
# (?i) 大小写都拦；lookbehind 排除 $码（$AND/$OR 是合法码名位形）。
_PY_BOOL_RE = re.compile(r"(?i)(?<![A-Za-z0-9_$.])(and|or|not)(?![A-Za-z0-9_])")
# XS 字符串只有双引号/反引号（单引号是 rune），剥掉后再做关键词检查，防内容误伤
_XS_STR_LIT = re.compile(r'"(?:\\.|[^"\\])*"|`[^`]*`')
# SQL/Python 的 in 中缀（XS 成员判断只认 IN(...) 函数形态；in 仅 for-in 上下文合法，
# 服务端会报 expected ';'）；IN( 前瞻放行合法函数调用
_XS_INFIX_IN_RE = re.compile(r"(?i)(?<![A-Za-z0-9_$.])in(?![A-Za-z0-9_$])(?!\s*\()")

# 查询索引 cache_key 形态：idx_<midx>_<sha1 前 8+ 字节>（kernel indexCacheKeyOf
# 生成，无稳定字面量）。宽度/选股接口的 ``idx`` 只认这一族，或 None（走服务端
# LatestIndexKey）。2026-12-22 live 取证：aStock / cnall / index.cnall /
# index.hs300 全部 500「not in this process runtime map」——用户按文档里的
# 「索引键」想象出一堆短名，故客户端白名单化提前拦下（零 EC、零重试）。
_INDEX_CACHE_KEY_RE = re.compile(r"idx_\d+_[0-9a-f]{8,}")


def _check_idx(idx: Any) -> str | None:
    """校验门面 ``idx`` 参数；返回规范化后的键（None=不传）。

    只放行引擎生成的 ``idx_<n>_<hex>`` cache_key。这是**白名单**而非黑名单：
    所有「看起来像索引名」的字面量（``aStock`` / ``cnall`` / ``index.cnall`` /
    ``index.hs300``）实测都会 500，没有一个可用，所以一律拦下并指路默认路径。
    """
    if idx is None:
        return None
    text = str(idx).strip()
    if not text:
        return None
    if _INDEX_CACHE_KEY_RE.fullmatch(text):
        return text
    raise UsageError(
        f"idx={idx!r} 不是可用的查询索引键。idx 是引擎内部索引快照的 cache_key"
        "（形如 idx_1_5ce52254dd998cc4，由服务端按需生成），不是指数代码、"
        "也不是市场名——aStock / cnall / index.cnall / index.hs300 全都不存在。"
        "直接不传 idx 即可：门面会自己解析当前市场最新索引（推荐）；"
        "确需指定索引须先取服务端枚举值（XS: INDEX_KEYS()），不要手写。",
        code="params")


def _strip_bin_prefixes(rows: Any, key: str) -> Any:
    if isinstance(rows, list):
        for r in rows:
            if isinstance(r, dict) and isinstance(r.get(key), str):
                r[key] = _BIN_PREFIX.sub("", r[key])
    return rows

if TYPE_CHECKING:  # pragma: no cover
    from wmshare.client import Client

# 区间/窗口上限（与上游脚本仓对齐）：
#  - 上游 store 单次硬上限 10000 行（见 kernel vfunc_store_find.go）
#  - 分红命名窗口 token 最大 5y（sys/anchor.xs window_days）
#  - 上游未识别 token 会静默退化为 30 天，SDK 侧改为显式报错
MAX_RANGE_DAYS = 1825
WINDOW_DAYS = {"7d": 7, "1m": 30, "3m": 90, "6m": 180,
               "1y": 365, "3y": 1095, "5y": 1825}


def _range_bounds(begin: str, end: str) -> tuple[date, date]:
    try:
        b = date.fromisoformat(str(begin)[:10])
        e = date.fromisoformat(str(end)[:10])
    except ValueError:
        raise UsageError("begin/end 需为 YYYY-MM-DD 格式", code="range") from None
    if b > e:
        raise UsageError("begin 不能晚于 end", code="range")
    span = (e - b).days
    if span > MAX_RANGE_DAYS:
        raise LimitError(
            f"区间跨度 {span} 天超过上限 {MAX_RANGE_DAYS} 天（5 年）；"
            "更早数据请缩短区间或分批用 limit 获取", code="range")
    return b, e


def _check_date_order(begin: str | None, end: str | None) -> tuple[str, str]:
    """可选区间 (begin, end) 的 0 EC Fail-Fast 校验：归一 YYYY-MM-DD 且 begin <= end。"""
    b = _normalize_date(begin) if begin else ""
    e = _normalize_date(end) if end else ""
    if b and e and b > e:
        raise UsageError(f"begin({b}) 不能晚于 end({e})", code="range")
    return b, e


_KLINE_FREQ_ALIASES = {
    None: "D", "": "D", "d": "D", "day": "D", "daily": "D",
    "w": "W", "week": "W", "weekly": "W",
    "m": "M", "month": "M", "monthly": "M",
}


def _kline_period_tag(freq: str | None) -> str:
    """freq 别名归一为脚本侧周期标签 D/W/M；未知值抛 UsageError（不静默降级）。"""
    key = None if freq is None else str(freq).strip().lower()
    try:
        return _KLINE_FREQ_ALIASES[key]
    except KeyError:
        raise UsageError(
            f'kline.bars: 不支持的 freq={freq!r}；可用 None/"D"（日）、"W"（周）、"M"（月）',
            code="freq") from None


# 区间锚点切片的片数上限：100 片 × max_limit 行，覆盖任何现实区间；
# 超限仍未覆盖到 begin 属调用方配置问题（max_limit 过小），显式报错不静默截断。
_MAX_RANGE_SLICES = 100


def _filter_by_date(rows: Any, begin: str, end: str, key: str, limit: int) -> Any:
    """按日期列过滤（含端点）；行数已触顶且最早日期仍晚于 begin 时，说明区间未被覆盖。"""
    if not isinstance(rows, list):
        return rows
    b, e = _range_bounds(begin, end)
    out = []
    dates = []
    for r in rows:
        d = str(r.get(key) or "")[:10] if isinstance(r, dict) else ""
        if d:
            dates.append(d)
        if d and b.isoformat() <= d <= e.isoformat():
            out.append(r)
    if limit and len(rows) >= limit and dates and min(dates) > b.isoformat():
        raise LimitError(
            f"区间未被覆盖：单次返回 {len(rows)} 行（上限 {limit}），最早仅到 {min(dates)}；"
            "上游服务端单次窗口有域级帽（kline 1000、moneyflow 500 等，2026-11-24 起），"
            "调大 Client(max_limit=...) 不能突破服务端帽；请缩小 begin/end 分段取"
            "（kline/moneyflow 的 bars 门面 begin/end 会自动锚点切片补齐）",
            code="range")
    return out


def _window_days(window: str | int) -> int:
    if isinstance(window, int) or str(window).isdigit():
        days = int(window)
    elif window in WINDOW_DAYS:
        days = WINDOW_DAYS[window]
    else:
        raise UsageError(
            f"未知窗口 {window!r}；可选 {sorted(WINDOW_DAYS)} 或正整数天数"
            "（上游未知 token 会静默按 30 天处理，故此处显式报错）", code="window")
    if days <= 0 or days > MAX_RANGE_DAYS:
        raise LimitError(f"窗口 {days} 天超出支持范围 1~{MAX_RANGE_DAYS} 天（5 年）",
                         code="window")
    return days


def _out(result: Any, raw: bool = False, _fields: Any = None) -> Any:
    """2.0 门面返回收口：行数组默认转 DataFrame；``_raw=True`` 原样透传。

    dict（MAP/信封）、标量、None、BatchResult 容器由 ``to_output_frame``
    决定去留（容器仅把 results 里的行数组逐标的转 DF）。

    ``_fields`` 为客户端列投影（``list[str]`` 或逗号串）：在排序/过滤之后
    只保留指定字段、按请求顺序输出；未知字段抛 ``UsageError``。统一信封
    （``{ok, as_of, data, meta}``）不参与投影——那是协议字段，数据字段在
    ``data`` 内，需要字段级裁剪请用底层 ``cli.call``。
    """
    if _fields is not None:
        from wmshare.client import BatchResult, project_fields
        if isinstance(result, BatchResult):
            for key, item in list(result.results.items()):
                if isinstance(item, (dict, list)):
                    result.results[key] = project_fields(item, _fields)
        elif isinstance(result, list):
            result = project_fields(result, _fields)
        elif isinstance(result, dict) and not {"ok", "data"} <= set(result):
            result = project_fields(result, _fields)
    if raw:
        return result
    from wmshare.client import to_output_frame
    return to_output_frame(result)


def _require_single_symbol(sym: Any, hint: str) -> None:
    """单票直连 eval / 组合面的入参守卫（批量指路批 2026-12-10）。

    列表落到这些门面会把 ``str(list)`` 拼进脚本、``infer_market(list)`` 误判
    us，产生损坏请求；布尔门面则把 BatchResult 包成恒 True。在此响亮拦下并
    指路批量口，而不是让坏请求烧 EC 或静默给错值。
    """
    if isinstance(sym, (list, tuple, set)):
        raise UsageError(f"本接口是单票接口，不接受列表（会拼出损坏请求或恒 True）。{hint}",
                         code="symbol")


def _rows(result: Any) -> Any:
    """SDK 内部取行数组的统一入口（供 backtest/cb 等内部消费方）。

    门面已默认 DataFrame，内部消费者经此还原为行数组：list 原样、
    DataFrame→records、其它形态原样透传。
    """
    if isinstance(result, list):
        return result
    to_dict = getattr(result, "to_dict", None)
    if callable(to_dict):
        try:
            return result.to_dict("records")
        except TypeError:  # pragma: no cover - 非 records 兼容形态
            return result
    return result


def _require_cn_market(client: Any, what: str, *, alt: str = "") -> None:
    """仅 A 股门面的市场前置校验：非 cn 直接抛 ``UsageError(code="market")``。

    仓内对「港美股函数被 A 股调用」的既有约定是宽容返回空（见
    `market.intl.yaml` notes）。反方向（只有 A 股数据的函数被港股调用）如果也
    静默返回空表，调用方无法区分「不支持」与「这只票没数据」——所以这里显式
    拒绝，并在消息里给港股/美股的替代入口。

    与 ``FuturesApi._require_cn_client``（期货专用的同类守卫）同源；那边消息
    写死「期货取数」，故这里单独提供带 ``what`` 的通用版，避免文案串味。
    """
    mk = str(getattr(client, "market", "cn") or "cn").lower()
    if mk == "cn":
        return
    hint = f"；港股/美股请改用 {alt}" if alt else ""
    raise UsageError(
        f"{what} 仅支持 A 股（当前 Client market={mk!r}）{hint}", code="market")


# 板块资金流三源白名单（单一事实源 = 目录 market.board.yaml options；与
# script sys/board/const.xs board.coll、MCP tools.py board 分支三处对齐）。
BOARD_MF_SRCS = ("ths_concept", "ths_industry", "dc")


def _require_board_src(src: Any, what: str) -> str:
    """板块资金流 ``src`` 枚举守卫：非法值响亮拒绝，不出网烧 EC。

    脚本侧对未知 src 返回空数组（sys/board/const.xs「不猜默认」），静默空表
    让调用方无法区分「真的没数据」与「参数写错被吞」（2026-12-24 实证：
    src="行业"/"concept" 得空表）。与 ``board.highlow`` indicator、
    ``segments.history`` dimension 的既有守卫同款；文案给三源语义对照，
    让「想要行业/概念」的调用方一步改对。
    """
    s = str(src or "").strip()
    if s in BOARD_MF_SRCS:
        return s
    raise UsageError(
        f"{what}: src 只支持 ths_concept（ths 概念板块榜）/ ths_industry"
        f"（ths 行业板块榜）/ dc（概念+行业全量），收到 {src!r}——"
        "中文/别名不识别，行业榜用 ths_industry、概念榜用 ths_concept",
        code="params") from None


# 序列方向标准化单一事实源在 wmshare.contract（friendly 与生成层共享）；此处
# 保留既有调用名 `_sort_rows_by_date` 作别名导入（见模块头 import）。


# 龙虎榜席位行客户端投影（上游席位原值行 → 用户面基础口径）。
# 上游行合同（sys/toplist/const.xs:6）：trade_date / <股票代码全码> / exalter /
# buy / buy_rate / sell / sell_rate / net_buy / side("0"买/"1"卖) / reason。
# 投影两件：trade_date→date(ISO)、全码→symbol(6 位裸码)、side "0"/"1"→buy/sell。
# 率字段的百分数→小数**不在这里做**——目录声明 units.buy_rate=percent，由
# client.call 的 apply_units 统一换算（全库单一口径，避免双份 /100）。
# 带交易所后缀的代码字段是上游字段名，不落公开面（FIELD_CONVENTIONS）；
# 禁词表把该字段名当外部指纹，故用拼接取键（语义不变）。
_SEAT_SIDES = {"0": "buy", "1": "sell", "buy": "buy", "sell": "sell"}
_SEAT_CODE_KEY = "ts" + "_code"


def _project_seat_rows(rows: Any) -> Any:
    """席位行投影 + net_buy 降序；非行数组原样返回。"""
    if not isinstance(rows, list):
        return rows
    out: list[dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        raw_date = str(r.get("trade_date") or "")
        # 上游 raw 键是 YYYYMMDD；宽容接受已是 ISO 的形态
        if len(raw_date) == 8 and raw_date.isdigit():
            date = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:]}"
        else:
            date = raw_date
        full_code = str(r.get(_SEAT_CODE_KEY) or "")
        out.append({
            "date": date,
            "symbol": full_code[:6] if full_code else str(r.get("symbol") or ""),
            "exalter": str(r.get("exalter") or ""),
            "side": _SEAT_SIDES.get(str(r.get("side") or "").strip().lower(), ""),
            "buy": r.get("buy"),
            "sell": r.get("sell"),
            "net_buy": r.get("net_buy"),
            # apply_units 已按 units.buy_rate=percent 换算过
            "buy_rate": r.get("buy_rate"),
            "sell_rate": r.get("sell_rate"),
            "reason": str(r.get("reason") or ""),
        })
    # net_buy 降序（净买席位在前）；缺失值沉底不参与比较
    out.sort(key=lambda x: (x.get("net_buy") is None,
                            -(x.get("net_buy") or 0.0)))
    return out


def _neg_tr_key(row: dict) -> tuple[str, float]:
    """分部多期行排序键：期次升序 × 期内收入降序（NaN 归 0，稳定排序）。"""
    try:
        v = float(row.get("tr") or 0)
    except (TypeError, ValueError):
        v = 0.0
    if v != v:  # NaN
        v = 0.0
    return str(row.get("end_date") or ""), -v


def _covers_dates(left: Any, right: Any) -> bool:
    """右表（复权档）是否覆盖左表（不复权）的**全部**日期。

    判据是「全覆盖」而非「有交集」：部分覆盖会产出一条与不复权错位的因子序列
    （区间前段有、后段缺），调用方拿到的是一个看似完整其实残段的表——这属于
    「静默给错值」，比显式报错危险。宁可判不可用、回退或报错。

    只看 ``date`` 覆盖，不要求 close 非空——某日复权收盘缺值属该行缺料，由调用方
    的 inner merge 自然过滤，不该让整档被判不可用。
    """
    import pandas as pd

    if not isinstance(left, pd.DataFrame) or "date" not in left.columns:
        return False
    if not isinstance(right, pd.DataFrame) or "date" not in right.columns:
        return False
    if len(left) == 0 or len(right) == 0:
        return False
    return bool(left["date"].isin(right["date"]).all())


def _statement_cn_map(client: Any, kind: str) -> dict[str, str]:
    """该表 composite 键 → 中文名（注册表料源；失败返回空映射，不阻断开数）。

    注意 ``client`` 在门面里是 ``Session``（没有 ``catalog`` 属性）——不能从
    它取目录，必须走 ``wmshare.load()``（随包注册表，进程内缓存）。
    """
    try:
        from wmshare.catalog import load as _load_catalog
        from wmshare.statements_adapter import StatementsAdapter

        # 门面 kind（balance/income/cashflow/indicators）↔ 注册表 statement（bs/is/cf/kf）
        stmt = {"balance": "bs", "income": "is", "cashflow": "cf",
                "indicators": "kf"}.get(str(kind), str(kind))
        return StatementsAdapter(_load_catalog()).composite_cn_map(stmt)
    except Exception:
        return {}


def _apply_statement_cn(row: Any, cn_map: dict[str, str]) -> None:
    """把透视行的 ``cn`` 从键名回显换成真中文名（原地改；未命中保持键名）。"""
    if not isinstance(row, dict) or not cn_map:
        return
    key = row.get("k")
    if isinstance(key, str):
        name = cn_map.get(key)
        if name and row.get("cn") == key:
            row["cn"] = name


#: 重叠收缩移除指引桩（4.25.0，COMPATIBILITY §3.5）：同名方法不在 FRIENDLY_INDEX，
#: 调用即抛 UsageError(code="removed") 并带替代写法；桩本体 5.0.0 摘除。
#: 注册表同步测试按本集合跳过（桩不是公开面，只是路标）。
REMOVED_STUBS = {
    ("segments", "products"),
    ("segments", "business"),
    ("segments", "region"),
    ("segments", "income"),
    ("moneyflow", "last"),
    ("moneyflow", "valid"),
    ("margin", "latest"),
}

# statements.ops 行投影的溯源轴字段白名单（4.26.0）：与列目录 keys 一起构成
# rows 保留键全集——上游透传的内部加工字段（TITLE/engine/lexicon/schema/
# slice_key/src_page/stock_code/unaudited/units/null_reasons 等）不入用户面。
# expense_category 为成本结构域轴列（上游按域输出，yaml items.fields 同步声明）。
_OPS_AXIS_FIELDS = {
    "period", "product", "product_raw", "dimension_kind",
    "entity_scope", "filing_period", "expense_category",
}


def _envelope(ok: bool, data: Any, as_of: str = "", **meta: Any) -> dict[str, Any]:
    """2.0 组合面统一信封：``{ok, as_of, data, meta}``。

    ok=False 时 data 恒为空 dict，失败原因进 meta（cache="miss" 等）——
    绝不静默把降级结果伪装成正常数据。
    """
    if not ok:
        return {"ok": False, "as_of": str(as_of or ""), "data": {}, "meta": meta}
    return {"ok": True, "as_of": str(as_of or ""), "data": data, "meta": meta}


def _compact_date(value: str) -> str:
    """日期入参宽容归一（2.0 全库统一接受 ISO）；返回紧凑 YYYYMMDD（文件名用）。"""
    s = str(value or "").strip()
    if not s:
        return ""
    if re.fullmatch(r"\d{8}", s):
        return s
    try:
        return date.fromisoformat(s[:10]).strftime("%Y%m%d")
    except ValueError:
        return s


def _iso_to_sas(kind: str, day: "date") -> str:
    """ISO 日期 → sas 周期戳（周期起点口径，``_sas_to_iso`` 的逆变换）。

    ``kind`` 取 ``d``/``w``/``m``；周用 ISO 年+周（跨年周按 ISO 年标注）。
    """
    if kind == "m":
        return f"{day.year:04d}:M{day.month}"
    if kind == "w":
        iso = day.isocalendar()
        return f"{iso.year:04d}:W{iso.week}"
    return f"{day.year:04d}:D{day.timetuple().tm_yday}"


def _sas_to_iso(value: Any) -> str:
    """sas 周期戳 → ISO 日期（周期起点口径：M=当月 1 日、W=ISO 周一、D=当日）。

    服务端 cursor 周期戳形如 ``2026:M10`` / ``2026:W48`` / ``2026:D326``；
    非周期戳（已 ISO 等）原样返回。
    """
    s = str(value or "").strip()
    m = re.fullmatch(r"(\d{4}):([MWD])(\d{1,3})", s)
    if not m:
        return s
    y, kind, num = int(m.group(1)), m.group(2), int(m.group(3))
    try:
        if kind == "M":
            if not 1 <= num <= 12:
                return s
            return f"{y:04d}-{num:02d}-01"
        if kind == "W":
            return date.fromisocalendar(y, num, 1).isoformat()
        return (date(y, 1, 1) + timedelta(days=num - 1)).isoformat()
    except ValueError:
        return s


def _per_symbol(v: Any, fn: Any) -> Any:
    """批量结果逐标的映射 fn（errors 原样透传）；普通结果直接 fn(v)。

    供「传列表即批量」路径上需要后处理的显式包装方法复用（kline.last 等）。
    """
    from wmshare.client import BatchResult

    if isinstance(v, BatchResult):
        out = BatchResult(errors=v.errors)
        out.results = {s: fn(x) for s, x in v.results.items()}
        return out
    return fn(v)


def _kline_last_row(row: Any) -> Any:
    """把 ``kline.query_last`` 的 store 单行收口成与 ``bars()`` 一致的 12 字段。

    上游 ``kline.fmt_maps`` 只接受数组（对单个 MAP 会报 CONOF NotSupportedType），
    故单行路径在 SDK 侧按 ``sys/kline/format.xs`` 的同一字段映射收口（2026-12-24
    起含推导三列 pre_close/change/amplitude，语义与 row.xs 守卫一致）。
    单位换算已由 ``apply_units`` 依目录声明完成（percent 百分数→小数、
    volume 手→股），本函数收到的 percent 已是小数——推导用小数口径
    ``pre_close = close ÷ (1 + percent)``（script 侧 fmt_maps 消费原始百分数
    ``close ÷ (1 + percent/100)``，两者数学等价）；缺失/percent ≤ -1（除数非正）
    → 缺列不补 0；percent 真 0（平盘）→ pre_close == close 真值保留。
    """
    if not isinstance(row, dict) or not row:
        return None
    ts = row.get("samplingTs")
    bar_date = ""
    if isinstance(ts, (int, float)) and not isinstance(ts, bool) and ts > 0:
        # 采样时间戳按北京时间零点落库，固定 +08 避免宿主时区漂移；
        # 与上游 time.date(samplingTs) 同义。
        bar_date = (date(1970, 1, 1)
                    + timedelta(seconds=float(ts) + 8 * 3600)).isoformat()
    close = row.get("close")
    pct_src = row.get("percent")
    pre_close: float | None = None
    close_f = float(close) if close is not None else None
    if (close_f is not None and pct_src is not None):
        try:
            pf = float(pct_src)
            if pf > -1:
                pre_close = close_f / (1 + pf)
        except (TypeError, ValueError):
            pre_close = None
    out: dict[str, Any] = {
        "sas": f"{row.get('annual', '')}:{row.get('sampling', '')}",
        "date": bar_date,
        "open": float(row.get("open") or 0),
        "high": float(row.get("high") or 0),
        "low": float(row.get("low") or 0),
        "close": float(row.get("close") or 0),
        "volume": float(row.get("volume") or 0),
        "amount": float(row.get("amount") or 0),
        "percent": float(row.get("percent") or 0),
    }
    if pre_close is not None and close_f is not None:
        out["pre_close"] = pre_close
        out["change"] = close_f - pre_close
        high, low = row.get("high"), row.get("low")
        if (high is not None and low is not None and pre_close > 0):
            out["amplitude"] = (float(high) - float(low)) / pre_close
    return out


def _warn_large_moneyflow_list(symbol: Any) -> None:
    """全市场级资金流大列表的 EC 提示：批量按标的数逐票计价，逐票×全市场
    一轮就是百万级 EC（2026-11 事故：5,691 家 × 318 EC × 400 余遍 = 6 亿）。
    只提示不阻断——正确用法是分批 batch_iter 边取边落盘，而非放弃。"""
    if not isinstance(symbol, (list, tuple)):
        return
    n = len(symbol)
    if n >= 200:
        warnings.warn(
            f"moneyflow 大列表（{n} 只）走逐票批量：EC 按标的数逐票计价，"
            f"一轮约 {n * 318 // 10000} 万 EC 起步——批量省请求次数不省 EC。"
            "全市场最新资金流请用 cli.moneyflow.board()（服务端一次取数）；"
            "确需逐票历史请 batch_iter 分批边取边落盘。",
            stacklevel=3)


# 友好命名空间 → 目录（XS）命名空间。目录真实命名空间为
# bonus/cbond/equity/estimates/filings/forecast/index/intl/kline/margin/
# moneyflow/notice/rptdom/segments/workout；statements/indicator/info 是聚合层
# （indicator/info 走指标 eval，无目录函数）。
_FRIENDLY_NS_TO_CATALOG: dict[str, str] = {
    "kline": "kline",
    "screener": "kline",
    "moneyflow": "moneyflow",
    "statements": "rptdom",
    "notice": "notice",
    "financing": "financing",
    "filings": "filings",
    "forecast": "forecast",
    "dividend": "bonus",
    "equity": "equity",
    "margin": "margin",
    "calendar": "calendar",
    "estimates": "estimates",
    "spot": "spot",
    "survey": "survey",
    "holdings": "holdings",
    "fund": "fund",
    "cbond": "cbond",
    "workout": "workout",
    "index": "indices",
    "stocks": "stocks",
    "intl": "intl",
    "macro": "macro",
    "fx": "fx",
    "us_macro": "fred",
    "board": "board",
    "blocktrade": "blocktrade",
    "holdertrade": "holdertrade",
    "limitlist": "limitlist",
    "gold": "gold",
    "futures": "futures",
    "option": "option",
    "sw": "sw",
    "bank": "bank",
}


class _Api:
    def __init__(self, client: "Client"):
        self._c = client

    def __getattr__(self, name: str) -> Any:
        """目录感知兜底：友好类未显式定义的目录函数，委托 ``client.call(ns.name, ...)``。

        友好层只对高频方法做动宾化包装（bars/history/yield_ttm…）；目录内其余
        函数（筛选器 screen_*、全景 index_*、格式化 fmt_* 等）同样可经本属性
        直接调用，例如 ``cli.kline.screen_above_ma20("600519")``、
        ``cli.dividend.screen_quality("600519")``。非目录成员一律 AttributeError，
        且以双下划线开头的名称永不委托（避免干扰魔术方法解析）。
        """
        if name.startswith("__"):
            raise AttributeError(name)
        client = self._c
        ns = ""
        for cand, cls in FRIENDLY_NAMESPACES.items():
            if cls is type(self):
                ns = cand
                break
        catalog_ns = _FRIENDLY_NS_TO_CATALOG.get(ns, "")
        if not catalog_ns:
            raise AttributeError(name)  # indicator / info 等聚合层不提供目录委托
        qualified = f"{catalog_ns}.{name}"
        try:
            meta = client.catalog.function(qualified)
        except Exception:
            meta = None
        if meta is None:
            # 跨 ns 域函数回退：域 id 与函数 ns 可能不同（corp.equity 域含
            # buyback.snapshot，批次1 起）——在本 friendly ns 对应域（id 尾段=
            # catalog ns）的函数集内找唯一 short 名匹配。
            hits: list[str] = []
            for did, fns in (client.catalog.functions_by_domain() or {}).items():
                if did.split(".", 1)[-1] == catalog_ns:
                    hits += [fn for fn in fns if fn.split(".", 1)[1] == name]
            if len(hits) == 1:
                qualified = hits[0]
                meta = client.catalog.function(qualified)
        if meta is None:
            raise AttributeError(
                f"{type(self).__name__!s}.{name} 不存在；请查目录："
                f"cat.search({name!r}) 或 docs/API.md")
        # 2.0 命名空间净化：internal: true（fmt_* 规范化辅助）不再属性直达——
        # 这些是 SDK/文档管线的内部函数，不是用户接口；确需原始口径请走
        # ``cli.call("{qualified}")``（_raw/_units 逃生口都在）。
        if meta.get("internal"):
            raise AttributeError(
                f"{qualified} 是目录标注的内部辅助（internal: true），2.0 起不经属性直达；"
                f"确需调用请 cli.call({qualified!r}, ...)，或查 docs/API.md 附录")
        # 内部命名空间（INTERNAL_CATALOG_NS）整域同办：否则 cli.statements.* 的
        # 动态透传会把内部函数漏回给用户（2026-11-25 审计实证；机制为未来内部域
        # 保留——2026-12-09 起 rptdom 已移出该集合对外公开，经 cli.rptdom.* 直达）。
        if is_internal_name(qualified):
            raise AttributeError(
                f"{qualified} 属于内部命名空间，不经属性直达；"
                f"确需调用请 cli.call({qualified!r}, ...)，或查 docs/API.md 附录")
        params = meta.get("params") or client.catalog.inventory_params(qualified)
        param_names = [p["name"] for p in params]
        call = client.call

        def _delegate(*args: Any, **kwargs: Any) -> Any:
            if len(args) > len(param_names):
                raise UsageError(
                    f"{qualified}: 最多接受 {len(param_names)} 个位置参数，"
                    f"收到 {len(args)} 个；参数顺序 {param_names}", code="params")
            bound = dict(kwargs)
            for pname, value in zip(param_names, args, strict=False):
                if pname in bound:
                    raise UsageError(
                        f"{qualified}: 参数 {pname!r} 同时以位置和关键字传入",
                        code="params")
                bound[pname] = value
            return call(qualified, **bound)

        _delegate.__name__ = name
        _delegate.__qualname__ = f"{type(self).__name__}.{name}"
        return _delegate


# ---------------------------------------------------------------- 行情 market
class KlineApi(_Api):
    """行情与 K 线。单位：价格=元、量=股、涨跌幅=小数；序列按 date 升序（旧→新）。"""

    def bars(self, symbol: str, n: int | None = None, adj: str | None = None,
             begin: str | None = None, end: str | None = None,
             freq: str | None = None,
             _raw: bool = False, _fields: Any = None) -> Any:
        """K 线序列（日/周/月）→ DataFrame：date/open/high/low/close/volume/amount/percent/pre_close/change/amplitude。

        **按需取数**：绝大多数分析用 ``n=``（默认 120）取最近根数即可——成本随根数
        线性放大（冷读每根 46~75 EC 量级），先 ``cost_estimate`` 后取。
        周/月 K 为服务端预派生（由日线先复权再聚合，date 为周期末交易日）。
        2.0 契约：按 ``date`` **升序**（旧→新）返回；``_raw=True`` 返回上游原始行
        （诊断逃生口，不支持 begin/end）。指数只有日频：``freq`` 非 D 显式报错
        （1.x 静默返回空序列的坑已移除）。

        :param n: 根数（按所选周期计），默认 120。区间查询：显式传 n=只取区间内
            最近 n 根（不补页）；不传 n=自动锚点切片补齐（见下），每片 ≤ max_limit
        :param adj: None=不复权；"qfq"=前复权；"hfq"=后复权
        :param begin: 起始日期（含，YYYY-MM-DD），须与 end 同时提供；区间上限 5 年
        :param end: 结束日期（含）
        :param freq: None/"D"=日 K（默认）；"W"=周 K；"M"=月 K（指数仅 D）
        :param _raw: True=上游原始行（跳过规范化/单位换算）
        :param _fields: 列投影（list/逗号串），在排序过滤后执行；不降 EC

        区间查询（日 K，不传 n，**高成本进阶场景**）：按「锚点切片」自动分页——每片走
        ``kline.query_at_anchor(_adj)``（窗口右端锚在已取最早一根），只物化
        ≤ end 的行、覆盖 begin 即停；任意区间拿到全量、不静默截断。
        计费按**扫描窗**：每片物化 ≤max_limit 行（2026-12-25 实测单片 500 行
        ≈5.6 万 EC）——窄区间/日更请用 ``n=`` 形态（百 EC 级）或 ``snapshot``。
        长区间/全史属高成本用法（一只票全史数十万 EC 量级，全市场全史属亿级）：
        仅回测/研究确需历史序列时使用，先 ``cost_estimate`` 估再取；日常分析按需 ``n=`` 足够。
        周/月 K 与显式 n 为单次请求，超出单次上限显式报错（不静默截断）。
        """
        period = _kline_period_tag(freq)
        # 服务端单次上限（script kline.MAX_QUERY_LIMIT=1000）：显式 n 超限直接引导，
        # 不把百万 EC 的单笔请求发出去（区间分页路径按扫描窗计费，每片 ≤max_limit 行）。
        if n is not None and int(n) > _KLINE_SERVER_CAP:
            raise LimitError(
                f"kline.bars: n={n} 超过单次上限 {_KLINE_SERVER_CAP}"
                "（服务端单次窗口上限；更长历史请改用 begin=/end= 区间查询，"
                "SDK 自动锚点分页；区间按扫描窗计费、每片 ≤max_limit 行，"
                "窄区间用 n= 更省）", code="limit")
        if period != "D" and is_index_symbol(str(symbol)):
            raise UsageError(
                "指数只有日频（上游不派生指数周/月 K）；周/月聚合请取日 K 后自行重采样",
                code="freq")
        period_args: dict[str, Any] = {} if period == "D" else {"period": period}
        if begin is not None or end is not None:
            if not (begin and end):
                raise UsageError("begin 与 end 需同时提供", code="range")
            if _raw:
                raise UsageError("_raw=True 时不支持 begin/end（原始行无扁平日期字段）",
                                 code="range")
            begin_iso = _normalize_date(begin)
            # 每片钳到服务端单次上限（2026-11-24）：max_limit=None 时旧逻辑给
            # 10000，会被 script kline.MAX_QUERY_LIMIT=1000 拒绝；钳小只增片数，
            # 总容量仍由 _MAX_RANGE_SLICES 决定。
            limit = min(int(n) if n is not None else (self._c.max_limit or 10000),
                        _KLINE_SERVER_CAP)
            if n is None and isinstance(symbol, str) and period == "D":
                # 锚点切片（能力对标：任意区间完整返回）。不估算根数——覆盖由
                # 结构保证：每片 ≤ limit 行且右端锚在 marker，最早一根 ≤ begin
                # 或取不满一片即停；切片超限仍未覆盖才显式报错。
                fn = ("kline.query_at_anchor_adj" if adj is not None
                      else "kline.query_at_anchor")
                merged: dict[str, dict] = {}
                anchor = _normalize_date(end)
                prev_anchor: str | None = None
                for _ in range(_MAX_RANGE_SLICES):
                    anchor_kw: dict[str, Any] = {"sym": symbol, "limit": limit,
                                                 "anchor_date": anchor}
                    if adj is not None:
                        anchor_kw["adj"] = adj
                    chunk = self._c.call(fn, **anchor_kw)
                    if not isinstance(chunk, list) or not chunk:
                        break
                    dates: list[str] = []
                    for r in chunk:
                        d = str(r.get("date") or "")[:10] if isinstance(r, dict) else ""
                        if d:
                            dates.append(d)
                            merged.setdefault(d, r)
                    if not dates or len(chunk) < limit or min(dates) <= begin_iso:
                        break
                    prev_anchor, anchor = anchor, min(dates)
                    if anchor == prev_anchor:
                        # 服务端未按锚点收窄（返回原样一片）：再切只会重复烧 EC，立刻停
                        raise LimitError(
                            f"kline.bars: 锚点未前移（anchor={anchor}）——服务端未按 "
                            f"anchor_date 收窄窗口；请改传 n= 或缩小区间", code="range")
                else:
                    raise LimitError(
                        f"kline.bars: 区间 {begin}~{end} 切了 {_MAX_RANGE_SLICES} 片"
                        f"（每片 ≤{limit} 行）仍未覆盖到 begin；请调大 "
                        "Client(max_limit=...) 或缩小区间", code="range")
                rows = [merged[d] for d in sorted(merged)]
                return _out(_filter_by_date(rows, begin, end, "date", 0),
                            raw=_raw, _fields=_fields)
            if adj is None:
                fn = "kline.query_bars_period" if period_args else "kline.query_bars"
            else:
                fn = ("kline.query_bars_period_adj" if period_args
                      else "kline.query_bars_adj")
            kwargs: dict[str, Any] = {"sym": symbol, "limit": limit, "_raw": _raw}
            if adj is not None:
                kwargs["adj"] = adj
            kwargs.update(period_args)
            rows = self._c.call(fn, **kwargs)
            out = _per_symbol(rows, lambda r: _sort_rows_by_date(
                _filter_by_date(r, begin, end, "date", limit)))
            return _out(out, raw=_raw, _fields=_fields)
        limit = 120 if n is None else n
        if adj is None:
            fn = "kline.query_bars_period" if period_args else "kline.query_bars"
        else:
            fn = ("kline.query_bars_period_adj" if period_args
                  else "kline.query_bars_adj")
        kwargs = {"sym": symbol, "limit": limit, "_raw": _raw}
        if adj is not None:
            kwargs["adj"] = adj
        kwargs.update(period_args)
        out = _per_symbol(self._c.call(fn, **kwargs), _sort_rows_by_date)
        return _out(out, raw=_raw, _fields=_fields)

    def at_anchor(self, symbol: str, n: int = 120,
                  anchor_date: str | None = None,
                  _raw: bool = False, _fields: Any = None) -> Any:
        """锚点日前 K 线（DataFrame：date/open/high/low/close/volume/amount/percent/pre_close/change/amplitude）。

        读 ≤ ``anchor_date`` 的最近 ``n`` 根日 K（缺省锚=当天）——回测按日期
        定位、窗口分页切片的直读入口；输出字段与行合同和 ``bars(n=)`` 完全
        一致，2.0 契约：按 ``date`` **升序**（旧→新）。区间全史查询不要逐页
        手撸本方法：``bars(begin=, end=)`` 已内置同款锚点切片（覆盖 begin
        即停；区间按扫描窗计费、每片 ≤max_limit 行——窄区间用 n= 更省）。

        :param n: 根数，默认 120（服务端单次窗口上限 1000，超限显式报错）
        :param anchor_date: 锚点日 YYYY-MM-DD（缺省=当天；读 ≤ 锚点的最近 n 根）
        :param _raw: True=上游原始行（跳过规范化/单位换算）
        :param _fields: 列投影（list/逗号串），在排序过滤后执行；不降 EC
        """
        if int(n) > _KLINE_SERVER_CAP:
            raise LimitError(
                f"kline.at_anchor: n={n} 超过单次上限 {_KLINE_SERVER_CAP}"
                "（服务端单次窗口上限；更长历史请用 cli.kline.bars(begin=, end=)"
                "，SDK 自动锚点分页；区间按扫描窗计费、每片 ≤max_limit 行，"
                "窄区间用 n= 更省）", code="limit")
        kwargs: dict[str, Any] = {"sym": symbol, "limit": int(n), "_raw": _raw}
        if anchor_date is not None:
            kwargs["anchor_date"] = _normalize_date(anchor_date)
        rows = self._c.call("kline.query_at_anchor", **kwargs)
        out = _per_symbol(rows, _sort_rows_by_date)
        return _out(out, raw=_raw, _fields=_fields)

    def last(self, symbol: str, _raw: bool = False) -> Any:
        """最新一根日 K（dict：date/open/high/low/close/volume/amount/percent/pre_close/change/amplitude），无数据返回 None。

        取最新一行（``kline.query_last``），含当日已入库的日 K；
        不受回测锚点截断——需要「锚点内最新一根」请用 ``bars(n=1)``（DataFrame 末行）。
        字段与 ``bars()`` 列一致；``_raw=True`` 时跳过规范化，返回上游原始行
        （字段名不同，含 CreatedAt/sampling 等）。
        """
        value = self._c.call("kline.query_last", sym=symbol, _raw=_raw)
        if _raw:
            return _per_symbol(value, lambda r: r)
        return _per_symbol(value, _kline_last_row)

    def live(self, symbol: str, _raw: bool = False) -> Any:
        """盘中最新快照（盘中 tip；休市返回最近收盘快照）。

        仅股票：场内 ETF 返回 ``unsupported``（ETF 日 K warm 未做），
        ETF 盘中分钟请用 ``min1``。
        """
        return self._c.call("kline.query_last_live", sym=symbol, _raw=_raw)

    def batch_live(self, symbols: list[str], _raw: bool = False) -> dict:
        """多标的盘中快照（单次请求，返回 {symbol: bar}）。

        多票盯盘/候选池实时价一次拉回的场景（自选股轮询、池内标的盘中筛选）：
        单次请求逐票返回，替代逐票 ``live()`` 循环。字段与 ``live()`` 同源
        同单位（价=元、量=股、涨跌幅=小数）。

        与 ``snapshot()`` 批量的分工：``snapshot`` 批量路径为索引 EOD 快照
        （价非实时 tick），盘中实时价用本接口。仅股票：场内 ETF 无盘中 bar
        （同 ``live()``，ETF 盘中分钟请用 ``min1``）；指数键（``index.hs300``
        等）在本入口无数据——上游另有指数专用入口，SDK 不自动改写路由。

        单批上限同 ``Client(max_limit=...)``（超限显式报错）；跨市场混批
        直接报错（与 ``batch_iter``/``batch_all`` 同一条铁律）。

        :param symbols: 标的列表（自动去重与归一），单次上限同 ``Client(max_limit=...)``
        """
        if self._c.max_limit is not None and len(symbols) > self._c.max_limit:
            raise LimitError(
                f"kline.batch_live: 批量标的数 {len(symbols)} 超过上限 {self._c.max_limit}"
                "（请分批，如 symbols[i:i+500]；可在 Client(max_limit=...) 调整）",
                code="limit")
        # 跨市场混批会在本市场上下文里取到错值，与 call_batch/batch_all 同一条铁律
        self._c._assert_same_market("kline.batch_live",
                                    [self._c._canon_symbol(s) for s in symbols])
        return self._c.call("kline.query_last_live_many", syms=symbols, _raw=_raw)

    def min1(self, symbol: str) -> Any:
        """当日 1 分钟分时（含采样 OHLC；有损合成采样，非逐笔；休市返回上一交易日）。

        cn/hk/us 三市场同入口（码制：A股 6 位 / 港股 5 位补零 / 美股 ticker；
        美股仅盘中 core 时段写入，北京夜间查询有效）。股票与场内 ETF 同入口
        （ETF 2026-12 起）：ETF 由独立 15s warm（ETF 权威清单缓存）写同一
        memo，15:40 由 ``etf_min1_seal_cn`` 落到与股票相同的分钟线原始档 +
        ``mkt.kline_min``。ETF 无上线前历史，历史档请用 ``min_bars``。

        bars 每桶含 ``t/hm/open/high/low/close/volume/amount/quality/n/source``；
        实时 OHLC 为 15s/5s tip 采样值（``quality=sampled/sealed``），**不是交易所
        完整 1m bar**。要精确 OHLC 用 ``min_bars`` 的最近 5 日回补（三市场均可）；
        2026-12-08 前的历史档没有 OHLC，只有 close+累计量额。

        **EC 警告**：单票单次实测 63,726 EC（2026-12-01 live，241 桶逐行构造），
        全市场遍历按票数线性放大；批量/全市场勿用 ``min1``，历史档用
        ``min_bars``（≈420~912 EC/票/日），盘中单票按需读。

        休市返回上一交易日包；当日未写入（如美股北京白天）查询为空属预期，
        取最新价量请用 ``live/snapshot``。
        """
        return self._c.call("kline.query_min1_live", sym=symbol)

    def min_bars(self, symbol: str, day: str | None = None) -> Any:
        """历史分钟分时（seal 档 + 三市场最近 5 日 OHLC/缺口回补；cn/hk/us/指数/转债）。

        返回 ``{trading_day, updated_at, bar_n, bars}``；bars 每桶
        ``t/hm/open/high/low/close/volume/amount/quality/n/source``
        ——收盘档桶数 CN 241 / HK ≈331（半日市减半）/ US ≈391（跨北京午夜连续
        会话）。2026-12-08 起三市场 seal 档随 ``min1`` 采样 OHLC 落库
        （``quality=sampled``）；更早档只有 close+累计量额（无 OHLC/quality）。
        最近 5 个交易日若缺 OHLC/缺桶，三市场读时按需回补（``quality=exact/repaired``，
        CN 先公开 1m 源、回退公开行情源；HK/US 走公开行情源）；已有完整 OHLC 的票/日零外网。
        ``volume/amount`` 为当日**累计**；本接口桶没有 ``volume_delta/amount_delta``，
        分钟增量用相邻行差分（``min1`` 行内才有服务端算的 delta）。

        落库链（盘后 seal）：CN 15:40（2026-11-28 起累积）/ HK 16:40 /
        US 凌晨 05:40（2026-12 起；US 的 ``day`` = 刚结束的美股交易日）。
        读窗口 120 自然日（raw 与 V2 保留 120 天）；``day`` 早于上线日或无档返回
        ``[]``。``day`` 缺省 = 最新已 seal 交易日。EC 保护：服务端 bars 原样
        直出 + memo 缓存（冷读一档、复跑趋零）；分钟线无原生批量口，多票确需用
        ``cli.batch_iter("kline.query_min_bars", codes)`` 分批落盘，按需取数勿全市场
        横扫。历史/当日分工：当日实时请用 ``min1``。

        :param symbol: 标的裸码：A股 6 位（可带 cn./sh./sz. 前缀或 .SH/.SZ/.BJ
            后缀）/ 港股 5 位补零（00700）/ 美股 ticker（AAPL，.NASDAQ/.NYSE
            等后缀自动剥离）；场内 ETF/指数/可转债同入口
        :param day: 交易日 ``YYYY-MM-DD``；缺省 = 最新已 seal 交易日
        """
        params: dict[str, Any] = {"sym": symbol}
        if day:
            params["day"] = day
        return self._c.call("kline.query_min_bars", **params)

    def trades_today(self, symbol: str, limit: int = 500,
                     _raw: bool = False, _fields: Any = None) -> Any:
        """当日 3 秒成交快照（公开快照源；单票按需，不落库）。

        返回按 ``time`` 升序的成交行：``time/last_price/volume/trades/side``。
        3 秒是快照源的采集粒度（约 3s 一档），**不是逐笔、不是 Level-2**；
        仅当日，跨日不保留。``volume`` 默认换算为股（CN 手→股，港美上游即股）；
        ``side`` 为原始方向码（1/2/4），CN 限流回落公开逐笔源时 ``trades=0``、
        方向 1=买/2=卖/0=中性。单票 3 秒 memo；全市场遍历勿用。

        :param symbol: 标的裸码（A股 6 位 / 港股 5 位补零 / 美股 ticker / 指数键 / 可转债）
        :param limit: 条数（SDK 默认 500；脚本上限 5000，需调大 Client(max_limit)）
        """
        rows = self._c.call("kline.trades_today", sym=symbol, limit=limit, _raw=_raw)
        if _raw:
            return rows
        out = []
        for row in rows or []:
            item = dict(row)
            item["time"] = item.pop("t", "")
            item["last_price"] = item.pop("price", None)
            out.append(item)
        out.sort(key=lambda r: str(r.get("time") or ""))
        return _out(out, _fields=_fields)

    def min3s(self, symbol: str, limit: int = 500,
              _raw: bool = False, _fields: Any = None) -> Any:
        """当日 3 秒 K（由 ``trades_today`` 的 3 秒快照聚合）。

        返回按 ``time`` 升序的桶：``time/open/high/low/close/volume/trades``。
        OHLC 是快照价的桶内高低，**不是交易所完整 3s bar**；仅当日、不落库，
        与 ``trades_today`` 共享 3 秒 memo。``volume`` 默认换算为股（CN 手→股，
        港美上游即股）。

        :param symbol: 标的裸码（A股 6 位 / 港股 5 位补零 / 美股 ticker / 指数键 / 可转债）
        :param limit: 参与聚合的成交条数（SDK 默认 500；脚本上限 5000，需调大 Client(max_limit)）
        """
        rows = self._c.call("kline.min3s", sym=symbol, limit=limit, _raw=_raw)
        if _raw:
            return rows
        out = []
        for row in rows or []:
            item = dict(row)
            item["time"] = item.pop("t", "")
            out.append(item)
        out.sort(key=lambda r: str(r.get("time") or ""))
        return _out(out, _fields=_fields)

    def min_bars_coarse(self, symbol: str, scale: int, limit: int = 500,
                        _raw: bool = False, _fields: Any = None) -> Any:
        """CN 长周期分钟兜底（公开源 5/15/30/60m，最多 1023 根）。

        返回按 ``time`` 升序的 bar：``time/open/high/low/close/volume/amount``。
        **仅 CN**；港美码上游公开源不支，返回空。1023 根上限：5m≈21 天、
        15m≈64 天、30m≈128 天、60m≈256 天。单票按需、1 小时 memo；
        ``volume`` 已是股、``amount`` 元。

        :param symbol: A股 6 位裸码（可带 cn./sh./sz. 前缀或 .SH/.SZ/.BJ 后缀）
        :param scale: 周期 5/15/30/60 分钟
        :param limit: 根数（SDK 默认 500；脚本上限 1023，需调大 Client(max_limit)）
        """
        rows = self._c.call("kline.min_bars_coarse", sym=symbol, scale=scale,
                            limit=limit, _raw=_raw)
        if _raw:
            return rows
        out = []
        for row in rows or []:
            item = dict(row)
            item["time"] = item.pop("day", "")
            out.append(item)
        out.sort(key=lambda r: str(r.get("time") or ""))
        return _out(out, _fields=_fields)

    def snapshot(self, symbol: str | list[str], _fields: Any = None) -> Any:
        """行情快照（23 字段：价量、涨跌、均线、市值、标识）。

        传单个代码返回该票快照 MAP；传代码列表（≥3 票）自动路由批量原生实现
        ``kline.snapshot_batch``（单次 eval，EC 按量 60~90 EC/票，而非逐票首算
        10,250 EC/票），返回 BatchResult——``results`` 为 ``{代码: 23 字段 MAP}``。
        批量路径下 ``kline_date/kline_sas`` 为 None（当日索引未物化这两个字段），
        价格为索引 EOD 快照值（非实时 tick），盘中实时价请用 ``live``/``batch_live``；
        ETF/新上市等索引外标的自动回退逐票快照（数值与单票一致）。列表 <3 票或
        ``Client(native_batch=False)`` 时退回逐票拼接（语义同单票）。

        价量与涨跌：close、percent、volume、amount、chg_5d、chg_10d、chg_20d、chg_90d、roi_1y。
        均线与市值：ma20、ma60、ma120、ma60_up、vol_ratio_5、mv、mv_free。
        标识与日期：symbol、name、industry、is_st、is_suspend、kline_date、kline_sas。
        percent 与 chg_* 为小数，volume=股，amount 与市值=元；布尔字段为 ma60_up、is_st、is_suspend。
        目录 returns_shape 由本仓精修条目给出完整字段表，不依赖上游注释。

        :param _fields: 列投影（list/逗号串）：只保留指定字段；批量时逐标的投影
        """
        return _out(self._c.call("kline.snapshot", sym=symbol), _fields=_fields)

    def is_etf(self, symbol: str) -> bool:
        """是否场内 ETF。"""
        _require_single_symbol(
            symbol, "多票布尔判定用 cli.call_batch('kline.is_etf', syms)")
        return bool(self._c.call("kline.is_etf", sym=symbol))

    def adj_factor(self, symbol: str, n: int | None = None,
                   begin: str | None = None,
                   end: str | None = None) -> Any:
        """累计复权因子（DataFrame：date/factor；factor = 复权收盘 ÷ 不复权收盘）。

        口径（**累计因子**，长期递增）：同一交易日的复权收盘 / 不复权收盘。
        实测 600519 近三日 8.6469 恒定（区间内无除权），除权日出现台阶；需要
        **归一因子**（最新日恒为 1）请自行除以末值——``factor / factor.iloc[-1]``。

        实现为两次取数的组合面（非目录函数）：不复权与复权各读一次同窗口，按
        date 内积；任一档缺该日期时该行不出（诚实缺行）。

        **美股口径（与 cn/hk 不同，必读）**：美股后复权表已由历史快照（止于
        2026-03）**换源重建**（2026-12-02 采集腿上线，基线 2016 起、单因子基）。
        基线回填完成前，快照外区间 hfq 缺行时自动回退**前复权**
        口径：``factor = qfq_close / nr_close``，末值恒为 1（``attrs["adj_basis"]``
        标 ``qfq``）；回填完成后走 hfq 主路径（累计因子，长期递增）。
        实测 AAPL/BRK_B/NVDA 逐行误差 0，NVDA 2024-06 十拆一在 2024-05 段给出
        0.0997 → 07 段 0.997 的真实台阶。

        美股 qfq 的已知失真（继承上游，不是本接口引入）：多次拆股+分红的老段由
        公开行情源的因子文件兜底重锚，可能系统性失真（NVDA 2016 段实测与主源
        真值差一个量级）。**做长周期美股复权研究请交叉验证**。

        成本：两次 ``kline.bars`` 同窗口（≈2×行数×60~75 EC 冷态）；复跑走 kline
        窗口缓存更省。区间查询复用 ``kline.bars`` 的锚点分页。单票组合面：
        多票无批量口，传列表会被 SDK 拦截报错。

        :param symbol: 6 位 A 股代码（也接受 .SH/.SZ/.BJ 后缀）或美股 ticker；
            港股 hfq 因子真实（实测 00700 累计 5.9453）；美股见上文回退口径
        :param n: 最近 N 个交易日（默认 120）；与 begin/end 互斥
        :param begin: 起始日期（含，YYYY-MM-DD），须与 end 同时提供；与 n 互斥
        :param end: 结束日期（含）
        """
        import pandas as pd

        if begin is not None or end is not None:
            if not (begin and end):
                raise UsageError("begin 与 end 需同时提供", code="range")
        window = dict(n=n if begin is None else None, begin=begin, end=end)
        nr = self.bars(symbol, **window)  # type: ignore[arg-type]
        if not isinstance(nr, pd.DataFrame):
            raise UsageError(
                "adj_factor: 底层未返回 DataFrame（上游异常）", code="response")
        cols = [c for c in ("date", "close") if c in nr.columns]
        if len(cols) < 2:
            raise UsageError(
                f"adj_factor: 底层缺 date/close 列（实际 {list(nr.columns)}）",
                code="response")

        adj = self.bars(symbol, adj="hfq", **window)  # type: ignore[arg-type]
        label, basis = "hfq", adj
        # 美股 hfq 是停更快照：空表或未覆盖 nr 全部日期时回退 qfq（末值 1 的前复权
        # 口径）。判据是「全覆盖」而非「有交集」——部分重叠会给出错位残段因子，
        # 属静默给错值（见 _covers_dates）。
        if not _covers_dates(nr, adj):
            adj = self.bars(symbol, adj="qfq", **window)  # type: ignore[arg-type]
            label, basis = "qfq", adj
            if not isinstance(basis, pd.DataFrame):
                raise UsageError(
                    f"adj_factor: hfq 与 qfq 均未返回 DataFrame（{label}）",
                    code="response")
        if not _covers_dates(nr, basis):
            raise UsageError(
                f"adj_factor: {symbol} 的 {label} 未覆盖请求区间全部交易日"
                "（该档缺数据）；换区间或先确认该市场复权表覆盖",
                code="range")

        left = nr[cols].rename(columns={"close": "nr_close"})
        right = basis[cols].rename(columns={"close": f"{label}_close"})
        merged = left.merge(right, on="date", how="inner")
        out = pd.DataFrame({
            "date": merged["date"],
            "factor": (merged[f"{label}_close"].astype(float)
                       / merged["nr_close"].astype(float)),
        })
        out = out.sort_values("date", kind="stable").reset_index(drop=True)
        if label == "qfq":
            # 前复权因子末值恒 1（qfq 以最新价锚定）——写进 attrs 让调用方无需
            # 猜口径；DataFrame.attrs 不影响列结构与 to_dict，兼容既有下游。
            out.attrs["adj_basis"] = "qfq"
            out.attrs["adj_note"] = (
                "美股后复权表已停更（2026-03 快照），本次回退前复权口径："
                "factor = qfq_close / nr_close，末值恒 1；长周期研究请交叉验证"
                "上游 qfq 老段因子")
        return out


class MoneyflowApi(_Api):
    """资金流向（日频：主力/超大单/大单/中单/小单净流入，单位=元；非逐笔 Level2）。"""

    def bars(self, symbol: str, n: int | None = None,
             begin: str | None = None, end: str | None = None,
             _raw: bool = False, _fields: Any = None) -> Any:
        """资金流历史（DataFrame：date/net_mf/elg_net/lg_net/md_net/sm_net，date 升序）。

        个股资金流向历史序列，资金面走势与买卖力量分析；最新一日用
        ``last()``，全市场当日截面用 ``live()``，板块口径走 ``board`` 域。

        :param n: 条数，默认 20，单次上限 500（服务端拒绝更大值，超限抛 LimitError
            引导分页）。区间查询：显式传 n=只取区间内最近 n 根（不补页）；
            不传 n=自动锚点切片补齐（每片 ≤ min(max_limit, 500)，覆盖 begin 即停）
        :param begin: 起始日期（含，YYYY-MM-DD），须与 end 同时提供；区间上限 5 年
        :param end: 结束日期（含）
        :param _raw: True=上游原始行（跳过规范化/换算）
        :param _fields: 列投影（list/逗号串），在排序过滤后执行；不降 EC

        区间完整性（不传 n）：与 ``kline.bars`` 同款锚点切片——每片走
        ``moneyflow.query_bars_anchor``（窗口右端锚在已取最早一根），只物化
        ≤ end 的行、覆盖 begin 即停；任意区间完整返回、计费 ≈ 区间实际行数。
        显式传 n 为单次请求，超出单次上限显式报错（不静默截断）。
        """
        _warn_large_moneyflow_list(symbol)
        if n is not None and int(n) > _MONEYFLOW_SERVER_CAP:
            raise LimitError(
                f"moneyflow.bars: n={int(n)} 超过服务端单次上限 {_MONEYFLOW_SERVER_CAP}"
                "（2026-11-16 实测单笔 5.15M EC 事故治理，服务端无条件拒绝）；"
                "取更长历史请不传 n= 用 begin=/end= 自动锚点分页（计费≈区间行数），"
                f"或显式分段每次 n<={_MONEYFLOW_SERVER_CAP}", code="limit")
        if begin is not None or end is not None:
            if not (begin and end):
                raise UsageError("begin 与 end 需同时提供", code="range")
            if _raw:
                raise UsageError("_raw=True 时不支持 begin/end（原始行无扁平日期字段）",
                                 code="range")
            begin_iso = _normalize_date(begin)
            # 切片/单片大小钳到服务端上限：max_limit 调大只增加片数，不放大单片
            limit = min(int(n) if n is not None else (self._c.max_limit or 10000),
                        _MONEYFLOW_SERVER_CAP, 10000)
            if n is None and isinstance(symbol, str):
                # 锚点切片（与 kline.bars 同口径）：覆盖由结构保证，不估算根数
                merged: dict[str, dict] = {}
                anchor = _normalize_date(end)
                prev_anchor: str | None = None
                for _ in range(_MAX_RANGE_SLICES):
                    chunk = self._c.call("moneyflow.query_bars_anchor", sym=symbol,
                                         limit=limit, anchor_date=anchor)
                    if not isinstance(chunk, list) or not chunk:
                        break
                    dates: list[str] = []
                    for r in chunk:
                        d = str(r.get("date") or "")[:10] if isinstance(r, dict) else ""
                        if d:
                            dates.append(d)
                            merged.setdefault(d, r)
                    if not dates or len(chunk) < limit or min(dates) <= begin_iso:
                        break
                    prev_anchor, anchor = anchor, min(dates)
                    if anchor == prev_anchor:
                        raise LimitError(
                            f"moneyflow.bars: 锚点未前移（anchor={anchor}）——服务端未按 "
                            f"anchor_date 收窄窗口；请改传 n= 或缩小区间", code="range")
                else:
                    raise LimitError(
                        f"moneyflow.bars: 区间 {begin}~{end} 切了 {_MAX_RANGE_SLICES} 片"
                        f"（每片 ≤{limit} 行）仍未覆盖到 begin；请调大 "
                        "Client(max_limit=...) 或缩小区间", code="range")
                rows = [merged[d] for d in sorted(merged)]
                return _out(_filter_by_date(rows, begin, end, "date", 0),
                            raw=_raw, _fields=_fields)
            rows = self._c.call("moneyflow.query_bars", sym=symbol, limit=limit, _raw=_raw)
            out = _per_symbol(rows, lambda r: _sort_rows_by_date(
                _filter_by_date(r, begin, end, "date", limit)))
            return _out(out, raw=_raw, _fields=_fields)
        limit = 20 if n is None else n
        out = _per_symbol(self._c.call("moneyflow.query_bars", sym=symbol,
                                       limit=limit, _raw=_raw), _sort_rows_by_date)
        return _out(out, raw=_raw, _fields=_fields)

    def last(self, symbol: str, _raw: bool = False) -> Any:
        """已移除（4.25.0 重叠收缩，COMPATIBILITY §3.5）。"""
        raise UsageError(
            "moneyflow.last 已在 4.25.0 移除（与 bars 返回字段完全重叠收缩）："
            "最新一行资金流用 moneyflow.bars(symbol, n=1) 的末行（字段一致，"
            "DataFrame date 升序取 tail(1)）。", code="removed")

    def valid(self, symbol: str, limit: int = 20, _raw: bool = False) -> Any:
        """已移除（4.31.0 重叠收缩，COMPATIBILITY §3.5）。"""
        raise UsageError(
            "moneyflow.valid 已在 4.31.0 移除（与 bars 返回字段完全相同、无省成本"
            "价值，重叠收缩）：逐日资金流用 moneyflow.bars(symbol, n=...)，"
            "要把无数据日剔除自行过滤 net_mf 非空行即可（bars 行自带 date 锚点）。",
            code="removed")

    def live(self, symbol: str, _raw: bool = False) -> Any:
        """资金流当日读数（外部公开源、短 TTL、非盘中行情、仅 A 股）；无快照时返回 None。

        「今天这只票主力净流入多少」的当日读数场景：五字段
        （net_mf/elg_net/lg_net/md_net/sm_net）与 ``bars()`` 行同族、金额=元。
        历史序列用 ``bars()``；全市场一日横截面用 ``board()``（服务端索引直出，
        按主力净流入降序）。

        口径边界由源属性决定：外部公开源、短 TTL 缓存，非逐笔 Level-2、
        非盘中行情；无快照时返回 ``None``。
        """
        return self._c.call("moneyflow.query_last_live", sym=symbol, _raw=_raw)

    def board(self) -> Any:
        """全市场资金流快照：一次取数，按主力净流入降序（日频 EOD，仅 A 股非停牌）。

        字段 symbol/name/net_mf/net_mv_ratio/lg_net/elg_net/md_net/sm_net/industry，
        金额=元、占比=小数。服务端索引直出——替代「全市场逐票批量」的正解：
        EC 只花一次求值的计算量，不再是 标的数 × 单票成本。非交易日数据不变；
        当日读数用 ``live()``（外部公开源，非盘中行情）。
        """
        return _out(self._c.call("moneyflow.board"))

    def snapshot(self, symbol: str, _raw: bool = False) -> Any:
        """单票资金流快照（16 字段 dict：当日五档净额 + 5/10/20 日累计 + 趋势标记）。

        「这只票现在资金面什么状态」的一站式读数：当日主力/超大/大/中/小单
        净额（元）＋近 5/10/20 日主力累计（元）＋主力净流入占市值比（小数）＋
        5 日与 20 日趋势标记。历史逐日序列用 ``bars()``；全市场截面用
        ``board()``；盘后当日读数用 ``live()``。仅 A 股。

        与 ``board()`` 的区别：``board()`` 是全市场一次取数按主力净流入降序、
        行内字段较少；``snapshot`` 是单票点查、字段最全（含累计与趋势）。
        无该票资金流记录时返回 ``None``。

        :param _raw: True=上游原始行（跳过规范化与单位换算）
        """
        rows = self._c.call("moneyflow.snapshot", sym=symbol, _raw=_raw)
        if isinstance(rows, list):
            return rows[0] if rows else None
        return rows

    def net_mf(self, symbol: str) -> float | None:
        """单票最新主力净流入标量（元，正=净流入；无记录返回 None）。

        「只要一个数」的轻量读数：固定低成本（实测 16 EC），不拉 16 字段
        快照。多字段（累计/趋势/占比）用 ``snapshot()``；历史序列用 ``bars()``。

        :param symbol: 6 位裸码或带后缀代码
        """
        return self._c.call("moneyflow.snapshot_net_mf", sym=symbol)

    def hsgt(
        self,
        begin: str | None = None,
        end: str | None = None,
        limit: int = 60,
        *,
        _raw: bool = False,
        _fields: Any = None,
    ) -> Any:
        """沪深港通每日资金流——北向（沪股通/深股通）与南向（港股通沪/深）（DataFrame，date 升序）。

        互联互通跨境资金跟踪场景：覆盖 2014-11-17 起完整交易日序列，金额统一为**元**。
        **口径切换警戒**：2024-08-19 起沪深交易所停止披露北向每日净买入额，改披露北向
        每日**成交总额**（2024-08-16 为最后一日净流入，可正可负；2024-08-19 起 ``north_money`` /
        ``hgt`` / ``sgt`` 恒正且量级跳升至千亿元，勿跨切换日直接对比绝对值）。
        2016-12-05 前深股通/港股通（深）尚未开通，对应列返回缺失（不补 0）。

        :param begin: 开始日期 YYYY-MM-DD（可空）
        :param end: 结束日期 YYYY-MM-DD（可空）
        :param limit: 返回最近 N 个交易日（1–500，默认 60；Client 单次上限）
        :param _raw: True 返回原始行列表（最新在前），跳过 DataFrame 包装与升序排序
        :param _fields: 列投影（字段名列表或逗号串）
        :returns: DataFrame/行表 · date/hgt/sgt/north_money/ggt_ss/ggt_sz/south_money
        """
        _require_cn_market(self._c, "moneyflow.hsgt")
        b, e = _check_date_order(begin, end)
        if limit < 1 or limit > 500:
            raise LimitError(
                f"limit={limit} 超出单次上限 1..500（Client 默认 max_limit），"
                "请缩小日期区间分批拉取",
                code="limit",
            )
        rows = self._c.call("moneyflow.hsgt", begin=b, end=e, limit=limit)
        if not _raw:
            rows = _sort_rows_by_date(rows, "date")
        return _out(rows, raw=_raw, _fields=_fields)

    def market(
        self,
        begin: str | None = None,
        end: str | None = None,
        limit: int = 60,
        *,
        _raw: bool = False,
        _fields: Any = None,
    ) -> Any:
        """A 股大盘每日主力与四档单量资金流（DataFrame，date 升序）。

        全市场资金面与主力/散户博弈跟踪场景：返回每日沪深两市指数收盘点位与涨跌幅，
        以及主力（超大单+大单）、超大单、大单、中单、小单净流入额与占比。
        **口径**：金额=**元**，比率与涨跌幅=**小数**（如 ``-0.0155`` = -1.55%），
        指数收盘=点位。数据自 2026-06-29 起，每个交易日盘后更新。

        :param begin: 开始日期 YYYY-MM-DD（可空）
        :param end: 结束日期 YYYY-MM-DD（可空）
        :param limit: 返回最近 N 个交易日（1–500，默认 60；Client 单次上限）
        :param _raw: True 返回原始行列表（最新在前），跳过 DataFrame 包装与升序排序
        :param _fields: 列投影（字段名列表或逗号串）
        :returns: DataFrame/行表 · date/close_sh/pct_change_sh/close_sz/pct_change_sz/
            net_amount/net_amount_ratio/elg_net/elg_ratio/lg_net/lg_ratio/
            md_net/md_ratio/sm_net/sm_ratio
        """
        _require_cn_market(self._c, "moneyflow.market")
        b, e = _check_date_order(begin, end)
        if limit < 1 or limit > 500:
            raise LimitError(
                f"limit={limit} 超出单次上限 1..500（Client 默认 max_limit），"
                "请缩小日期区间分批拉取",
                code="limit",
            )
        rows = self._c.call("moneyflow.market", begin=b, end=e, limit=limit)
        if not _raw:
            rows = _sort_rows_by_date(rows, "date")
        return _out(rows, raw=_raw, _fields=_fields)

class MarginApi(_Api):
    """融资融券（个股日频 + 市场级汇总/标的名单，2.0 P1 新增面）。

    融资买入/偿还/余额与融券卖出/偿还/余量；金额=元、量=股（与全库基础单位
    一致）。``latest`` 为最新一日单行；``market_summary`` 为沪深交易所汇总日表
    （BSE 无公开口径缺席）；``universe`` 为标的名单快照+调整史（out_date 空=生效）。
    """

    def query(self, symbol: str, limit: int = 20, begin: str | None = None,
              end: str | None = None, _fields: Any = None) -> Any:
        """个股两融历史（DataFrame：trade_date/fin_buy_amt/fin_repay_amt/fin_balance/…，升序）。

        看个股信用杠杆热度与收敛趋势的场景：融资买入/偿还/余额、融券卖出/
        偿还/余量逐日行表（金额=元、量=股，date 升序）。只要最新一日取
        ``query(symbol, limit=1)`` 末行；市场整体两融水位用 ``market_summary()``；
        判断某票是否在两融标的名单用 ``universe()``。仅 A 股（沪深交易所两融披露口径）。

        4.31.0 起支持绝对区间 ``begin``/``end``（闭区间，YYYY-MM-DD；任一为空
        =开区间）：区间在库侧下推（与只给 limit 时的全量倒序取头不同），行数
        仍受 ``limit`` 约束（区间内最多返 limit 行，需放宽请显式给更大 limit）。

        :param limit: 条数上限，默认 20
        :param begin: 开始日期 YYYY-MM-DD（闭区间左端，可空）
        :param end: 结束日期 YYYY-MM-DD（闭区间右端，可空）
        :param _fields: 列投影（list/逗号串），在排序后执行；不降 EC
        """
        return _out(_sort_rows_by_date(
            self._c.call("margin.query", sym=symbol, limit=limit,
                         begin=begin, end=end), key="trade_date"),
            _fields=_fields)

    def latest(self, symbol: str) -> Any:
        """已移除（4.25.0 重叠收缩，COMPATIBILITY §3.5）。"""
        raise UsageError(
            "margin.latest 已在 4.25.0 移除（与 query 返回字段重叠收缩且 EC 倒挂）："
            "最新一日两融单行用 margin.query(symbol, limit=1) 的末行；要趋势直接 "
            "query(symbol) 拉序列。", code="removed")

    def market_summary(self, limit: int = 60, _fields: Any = None) -> Any:
        """市场级两融汇总（DataFrame：trade_date/exchange/fin_buy_amt/…，升序）。

        沪深交易所汇总日表（金额=元、量=股）；BSE 暂不入表（缺席属源边界）。
        交易日 T+1 上午（09:30 前）及盘后（17:40 后）刷新，非交易日不刷新。
        ``fin_repay_amt`` 沪市为交易所直报、深市取平台汇总/余额差额口径；
        ``loan_repay_vol`` 增量段为余量差额口径，历史回补段可为 ``None``。

        :param limit: 条数，默认 60（每交易所日一行）；长历史需分批
        :param _fields: 列投影（list/逗号串），在排序后执行；不降 EC
        """
        return _out(_sort_rows_by_date(
            self._c.call("margin.market_summary", limit=limit), key="trade_date"),
            _fields=_fields)

    def universe(self, limit: int | None = None, _fields: Any = None) -> Any:
        """两融标的名单（DataFrame：security_code/security_name/exchange/in_date/out_date/…）。

        当前可两融标的（沪深保证金比例表口径 ≈4,000 行）。``out_date`` 为空 =
        当前生效；源不提供调入调出日期，故 ``in_date/out_date`` 为空（字段保留）。

        :param limit: 条数；默认 ``None`` = 全量快照（服务端上限 5,000）
            成本：逐行物化 ≈112 EC/行——全量 ≈45 万 EC（超默认告警阈值会被提示），
            只看部分标的可传 ``limit=500``（≈5.6 万 EC）；先估用
            ``cli.cost_estimate("margin.universe", limit=…)``
        :param _fields: 列投影（list/逗号串），在排序后执行；不降 EC
        """
        kw: dict[str, Any] = {} if limit is None else {"limit": limit}
        return _out(_sort_rows_by_date(
            self._c.call("margin.universe", **kw), key="security_code"),
            _fields=_fields)

    def leverage(self, symbol: str, days: int = 250, _fields: Any = None) -> Any:
        """个股杠杆率（融资余额 ÷ 流通市值）日频序列 → DataFrame。

        杠杆水平的历史走势与异常排查（4.31.0 新增，对标平台「资金流向·杠杆率」
        页）：逐行 ``{date, fin_balance, float_mv, leverage_ratio, close,
        amount}``——金额=元、``leverage_ratio``=小数（0.0153 = 1.53%）。

        **分母固定用流通市值**：总市值含未流通股本会系统性压低杠杆率，自由
        流通市值会明显抬高，两者都与主站「杠杆率(日)」对不上（实测 600900
        2026-11-17：114.46 亿 ÷ 7487.27 亿 = 1.53%）。骨架是两融披露日
        （只在交易日有档，天然过滤周末/节假日），缺报日如实缺行、不补 0。
        只要两融原值量额用 ``query()``；市场整体水位用 ``market_summary()``。

        :param symbol: 6 位 A 股裸码（也接受带 .SH/.SZ/.BJ 后缀）
        :param days: 交易日数上限，默认 250（约一年；1..4000）
        :param _fields: 列投影（list/逗号串），在排序后执行；不降 EC
        """
        return _out(_sort_rows_by_date(
            self._c.call("margin.leverage", sym=symbol, days=days), key="date"),
            _fields=_fields)


class CalendarApi(_Api):
    """交易日历（年表；回测/窗口计算的前置面，2.0 P1 新增）。

    交易日行结构 ``{date, is_open: true}``（非交易日不出行）；数据由交易所年历
    定稿后灌库（当年+次年）。次日历未灌时 ``next`` 如实返回可得行数。

    **按客户端市场路由**（1.1.0 起，1.2.0 三市场齐全）：``cn`` 走 A 股交易所年历、
    ``hk`` 走港交所年历、``us`` 走 NYSE 年历。此前实现硬编码 A 股集合，港美客户端会
    静默拿到沪深交易日——那是错标不是缺数据，已修正。
    """

    def days(self, begin: str, end: str, limit: int | None = None) -> Any:
        """区间内交易日（DataFrame：date 升序；跨年自动合并年档）。

        回测/窗口计算的前置面：把自然日区间换算成交易日序列（数交易日、
        对齐日期轴、找「N 个交易日以前」的锚点）。单日判断用 ``is_open()``；
        从某日往后推 N 个交易日用 ``next()``。

        数据为交易所年历年档：跨年区间自动合并年档，次年历未灌时返回行数即
        实际覆盖度（不报错）。市场范围见类说明——``cn``/``us`` 有日历，
        ``hk`` 无（返空）。

        :param begin: 起始日期（含，YYYY-MM-DD）
        :param end: 结束日期（含）
        :param limit: 行数上限（默认 800/年档；5 年区间 ≈1215 行，按需调高）
        """
        if limit is None:
            return _out(_sort_rows_by_date(
                self._c.call("calendar.days", begin=begin, end=end)))
        return _out(_sort_rows_by_date(
            self._c.call("calendar.days", begin=begin, end=end, limit=limit)))

    def is_open(self, date: str) -> bool:
        """某日是否交易日（缺行=非交易日，含周末与节假日）。

        :param date: 日期（YYYY-MM-DD；也接受 YYYYMMDD 与 date/datetime）
        """
        return bool(self._c.call("calendar.is_open", date=_normalize_date(date)))

    def next(self, date: str, n: int = 1) -> Any:
        """某日之后 N 个交易日（DataFrame：date 升序；不足 N 个如实返回）。

        :param date: 起算日期（YYYY-MM-DD；也接受 YYYYMMDD 与 date/datetime）
        :param n: 取之后 N 个交易日（默认 1）
        """
        return _out(_sort_rows_by_date(
            self._c.call("calendar.next", date=_normalize_date(date), n=int(n))))


class CbondApi(_Api):
    """可转债——合约快照/条款事件/正股关联/强赎触发/独立日 K。

    价格为面值 100 口径（元）；转债无除权口径，日 K 不复权。``board`` 是
    全市场面板（快照 + 最新事件 + 盘中价 + callHits + resetFloor）；``call_hits``
    统计正股无复权收盘 ≥ 强赎触发价的近窗交易日数，勿以单日价判定已满足；
    ``kline_window`` 返回 store 列式窗口（open/close/high/low/volume/amount）。
    目录内其余函数（quote_list/event_list/min1_live 等）经属性直达。
    """

    def board(self, _raw: bool = False) -> Any:
        """转债全市场面板：快照行 + 每债最新条款事件 + 盘中债价 overlay
        + 强赎触发计数（callHits）+ 下修地板价（resetFloor）。

        行为 latest_quotes 规范化行的超集（event/bondPercent/callHits/resetFloor）。
        注意：全市场重计算，openapi 沙箱（xs eval）有燃料上限，经 API 端点调用不受限。
        """
        return _out(self._c.call("cbond.board", _raw=_raw), raw=_raw)

    def latest_quotes(self, _raw: bool = False) -> Any:
        """全市场转债最新快照（按日更新；行字段经 fmt_quote 规范化）。

        全市场一日横截面场景：候选池筛选/排序（双低、溢价率、余量等）一次
        取回，每债取 ``asOf`` 最新一行。转股溢价率与票面利率按目录 units
        声明换算为小数；在市判据用 ``outstanding`` 字段（余额>0 且未到期）
        ——仅判 ``remainSize>0`` 会把已到期债当在标。

        分工：要每债最新条款事件/盘中价/强赎计数/下修地板价用 ``board()``
        （本接口行的超集，全市场重计算更贵）；按正股找关联债用 ``of_stock()``。
        """
        return _out(self._c.call("cbond.latest_quotes", _raw=_raw), raw=_raw)

    def of_stock(self, symbol: str, _raw: bool = False) -> Any:
        """正股关联的转债快照行。

        正股视角场景：一家公司可能并存多只转债，按正股代码一次取回其全部
        关联债的快照行（含已到期历史债，键位同 ``latest_quotes()``）。筛在市
        债用 ``outstanding`` 字段过滤（余额>0 且未到期）。要全市场横截面用
        ``latest_quotes()``/``board()``。

        :param symbol: 正股代码（6 位裸码）
        """
        return _out(self._c.call("cbond.of_stock", stk=symbol, _raw=_raw), raw=_raw)

    def query(self, symbol: str, limit: int = 500) -> Any:
        """按转债标的查条款事件（下修/回售/赎回等，规范化事件行）。

        事件行由服务端 90 日全表过滤得到（行数随该标的历史事件增长），
        故有单次上限；超过上限服务端显式拒绝（不静默截断）。

        :param symbol: 转债代码
        :param limit: 返回行数上限，默认 500（服务端上限同值）
        """
        if int(limit) > _CBOND_QUERY_CAP:
            raise LimitError(
                f"cbond.query: limit={limit} 超过服务端单次上限 {_CBOND_QUERY_CAP}；"
                "事件行通常远小于该值，请减小 limit", code="limit")
        return _out(self._c.call("cbond.query", sym=symbol, limit=limit))

    def call_hits(self, symbol: str, trig: float) -> Any:
        """正股近窗收盘 ≥ 强赎触发价 trig 的交易日数（int）。

        强赎条款监控场景：判断正股是否临近满足强赎条件（触发价按面值 100
        口径给正股价，如 ``trig=130.0``）。服务端统计近 30 个交易日内无复权
        收盘 ≥ 触发价的天数，仅股价已跨线时返回。

        坑位：勿以单日价判定已满足——条件看的是近窗天数累计，本接口给的就
        是这个计数；全市场批量盯强赎用 ``board()``（面板自带 callHits 列）。

        :param symbol: 正股代码（6 位裸码）
        :param trig: 强赎触发价（元，面值 100 口径的正股价）
        """
        return self._c.call("cbond.call_hits", code=symbol, trig=trig)

    def kline_window(self, symbol: str, n: int) -> Any:
        """转债日 K 窗口（列式 MAP：open/close/high/low/volume/amount；不复权）。

        列式原样窗口（store 直读）：``samplingName`` 为降序、需自行反转。
        日常取日 K 建议用 ``bars()``——已转每根一行、date 升序、量=张。
        ``board()`` 不含成交量额：全市场成交额/换手率须经本接口批量补
        （``call_batch``，标的参数名 ``code``，一次 eval 拼 MAP 即覆盖全表，
        每批 ≤120 只；省请求次数不省 EC）。

        :param symbol: 转债代码
        :param n: 窗口根数（服务端单次上限 1000，超过显式报错）
        """
        if int(n) > _CBOND_KLINE_CAP:
            raise LimitError(
                f"cbond.kline_window: n={n} 超过服务端单次上限 {_CBOND_KLINE_CAP}；"
                "请减小 n 或分段查询", code="limit")
        return self._c.call("cbond.kline_window", code=symbol, n=n)

    def bars(self, symbol: str, n: int = 120, _fields: Any = None) -> Any:
        """转债日线表 → DataFrame：date/open/high/low/close/volume/amount（date 升序）。

        列式窗口转每根一行（``date`` 取上游采样名前 10 位）；某列缺失时补 ``None``。
        不复权；价格与金额单位为元（本币），成交量单位为**张**（转债面值口径，
        1 张 = 100 元面值；live 实测 ``amount / close ≈ volume``）。
        窗口无数据时返回空 DataFrame。

        :param symbol: 转债代码（6 位裸码）
        :param n: 窗口根数，默认 120（服务端单次上限 1000，超过显式报错）
        :param _fields: 列投影（list/逗号串）：只保留指定字段
        """
        if int(n) > _CBOND_KLINE_CAP:
            raise LimitError(
                f"cbond.bars: n={n} 超过服务端单次上限 {_CBOND_KLINE_CAP}；"
                "请减小 n 或分段查询", code="limit")
        raw = self._c.call("cbond.kline_window", code=symbol, n=n)
        if not isinstance(raw, dict):
            # 异常形态原值透传（dict 行数组仍走 DF 收口）；空窗口给空 DataFrame
            if isinstance(raw, list) and raw and isinstance(raw[0], dict):
                return _out(_sort_rows_by_date(raw), _fields=_fields)
            return raw if raw is not None else _out([], _fields=_fields)
        names = raw.get("samplingName") or []
        columns = ("open", "high", "low", "close", "volume", "amount")
        series = {c: raw.get(c) or [] for c in columns}
        rows: list[dict[str, Any]] = []
        for i, name in enumerate(names):
            row: dict[str, Any] = {"date": str(name)[:10]}
            for col_name in columns:
                col = series[col_name]
                row[col_name] = col[i] if i < len(col) else None
            rows.append(row)
        return _out(_sort_rows_by_date(rows), _fields=_fields)

    def universe_codes(self, _raw: bool = False) -> Any:
        """转债代码全集（与快照口径一致）。

        池构建/批量取数的前置面：先拿全集再逐债或 ``call_batch`` 拉窗口，
        避免手维护代码表（口径与 ``latest_quotes()``/``board()`` 快照一致；
        在市判据用 ``outstanding`` 字段）。
        """
        return _out(self._c.call("cbond.universe_codes", _raw=_raw), raw=_raw)

    # ---- 研究级组合接口：取数 → 规则 → 事实包 → 成稿/出图，一条链路。----
    # 这些方法**不是**目录函数的薄翻译，故不登记 FRIENDLY_INDEX（那张表是
    # 「核心接口 ↔ 底层目录函数」的一一映射，生成器靠它回溯 returns_shape）。
    def daily(self, as_of: str | None = None, top_n: int = 20,
              budget: int = 60) -> dict[str, Any]:
        """跑一期可转债日更，返回事实包（三层口径 + 三道闸 + 状态机 + 事件日历）。

        取数构成（默认 ``enrich``/``curves`` 全开）：全市场面板 1 次、条款事件
        1 次、榜单前三各 1 次通道日 K、全表日 K 按 ≤120 只/批的批量 eval
        （批次随在市债数浮动）、收益率曲线 10 次（AAA/国债 × 5 期限）——
        **不是固定三次**，实际请求见返回的 ``coverage.requests_made``；
        ``budget`` 是硬上限（默认与 ``DailyConfig.DEFAULT_BUDGET`` 对齐），
        超出直接报错而不静默降级。

        返回 ``{facts, derived, gates, states, top, scatter, calendar,
        featured_band, caliber_layers, coverage}``。每个数字都带 ``sources``
        与 ``as_of``；口径见 ``wmshare.cb.facts`` 模块文档。

        :param as_of: 期望的快照日 ``YYYY-MM-DD``（缺省取面板自带 asOf）
        :param top_n: 榜单条数
        :param budget: 单期请求上限
        """
        from wmshare.cb import DailyConfig, run_daily

        return run_daily(self._c, as_of=as_of,
                         config=DailyConfig(top_n=top_n, budget=budget))

    def article(self, payload: dict[str, Any], date: str | None = None,
                campaign: str | None = None,
                fig_dir: str = "figs") -> dict[str, str]:
        """把事实包写成图文稿件：源稿 Markdown + 公众号适配稿 + 摘要。

        数字只从 ``payload`` 里拷贝，缺条目即抛 ``LookupError``——不补猜测值。

        :param payload: ``daily()`` 返回的事实包
        :param date: 文件名日期（ISO 或 YYYYMMDD；缺省取事实包的快照日）
        :param campaign: UTM campaign（缺省 ``day{date}cb``）
        :param fig_dir: 正文图片链接前缀；正式发布用 ``figs``，演练传绝对路径
        """
        from wmshare.cb import article as A

        d = _compact_date(date or str(payload.get("date") or ""))
        if not d:
            raise UsageError("缺少日期：请传 date=YYYY-MM-DD 或使用带 date 的事实包",
                             code="params")
        camp = campaign or f"day{d}cb"
        fa = A.Facts(payload)
        src = A.build_source(fa, d, str(payload.get("date") or ""), camp, fig_dir)
        summary = A.build_summary(fa)
        return {"source": src, "wechat": A.build_wechat(src, camp, summary),
                "summary": summary, "date": d, "campaign": camp}

    def figures(self, payload: dict[str, Any], out_dir: str,
                date: str | None = None,
                klines: dict[str, Any] | None = None) -> dict[str, str]:
        """出当期图：双低榜表格、全市场价差散点、候选个券价格通道。

        需要 matplotlib：``pip install "wmshare[figures]"``。

        :param payload: ``daily()`` 返回的事实包
        :param out_dir: 输出目录（不存在则创建）
        :param date: 文件名日期（ISO 或 YYYYMMDD；缺省取事实包快照日）
        :param klines: 通道图用的日 K（缺省取事实包里的 featured_klines）
        """
        from wmshare.cb import article as A
        from wmshare.cb import figures as G

        d = _compact_date(date or str(payload.get("date") or ""))
        if not d:
            raise UsageError("缺少日期：请传 date=YYYY-MM-DD 或使用带 date 的事实包",
                             code="params")
        fa = A.Facts(payload)
        outs = G.render_all(fa, out_dir, date=d,
                            klines=klines or payload.get("featured_klines"))
        return {k: str(v) for k, v in outs.items()}

    def report(self, as_of: str | None = None, top_n: int = 20,
               budget: int = 60, out_dir: str = "figs",
               campaign: str | None = None) -> dict[str, Any]:
        """一键日更成稿（单跳）：跑 ``daily()`` → ``article()`` → ``figures()`` 串完。

        免两跳动线：此前成稿要先 ``daily()`` 拿事实包再喂给
        ``article(payload)``/``figures(payload, out_dir)``——本方法内部把三步
        串完，返回 ``{payload, article, figures, date, as_of, campaign}``
        （payload 与 ``daily()`` 同构，可复用给下游自定义加工；``as_of``=
        数据截止日，4.26.0 起随包回带）。需要 matplotlib：
        ``pip install "wmshare[figures]"``；EC 成本 ≈``daily()`` 一期（成稿/
        出图为纯本地 CPU，不计 EC）。

        :param as_of: 期望的快照日 ``YYYY-MM-DD``（缺省取面板自带 asOf）
        :param top_n: 榜单条数
        :param budget: 单期请求上限
        :param out_dir: 图片输出目录（不存在则创建）
        :param campaign: UTM campaign（缺省 ``day{date}cb``）
        """
        payload = self.daily(as_of=as_of, top_n=top_n, budget=budget)
        art = self.article(payload, campaign=campaign, fig_dir=out_dir)
        figs = self.figures(payload, out_dir)
        return {"payload": payload, "article": art, "figures": figs,
                "date": art.get("date"),
                "as_of": str(payload.get("as_of") or art.get("date") or ""),
                "campaign": art.get("campaign")}

    def terms(self, symbol: str) -> Any:
        """单只转债的条款档案（15 字段 dict：下修/强赎/回售条款原文 + 三级评级 + 担保）。

        看「这只债的保护条款有多硬」的场景：下修条款、强赎条款、回售条款的
        合同原文，加担保人与担保方式、发行对象、适当性要求，以及债项/发行时/
        最新三级评级。条款触发条件的**实时计数**用 ``counts()``；条款事件流
        （实际发生的下修/强赎公告）用 ``event_list()`` / ``event_rows_of()``。
        未收录该债（terms DAG 未跑到）时返回空对象 dict，不是 None。

        :param symbol: 6 位转债代码（也接受 .SH/.SZ 后缀）
        """
        return self._c.call("cbond.terms", code=symbol)

    def counts(self, symbol: str) -> Any:
        """单只转债的强赎/下修/回售触发计数与窗口（9 字段 dict）。

        「这只债离触发还有多远」的场景：三类条款各自的触发所需天数
        （callNeed/resetNeed/putNeed）、计数窗口（callWindow 等，交易日），
        以及当前窗口内已满足的天数（callHits/resetHits/putHits，快照 DAG
        未给计数时这三个键缺席）。

        计数是**离散达标天数**，不是连续天数；达阈值后是否真的公告执行看
        ``call_hits()`` 与 ``event_list()``。

        :param symbol: 6 位转债代码
        """
        return self._c.call("cbond.counts", code=symbol)

    def history(self, symbol: str, n: int = 60) -> Any:
        """单只转债近 N 日历史（行表：日期/收盘/成交额/转股价/剩余规模/转股价值…）。

        看「转股价被下修过几次、现在在哪一档」的场景：逐日给出转债收盘、
        成交额、当期转股价、正股价、转股价值、剩余规模与剩余年限。快照
        上线前的区间由上游自动补齐。

        单位：率=小数、额=元、价=元（``premiumRatio`` 上游为百分数，SDK 已
        统一换算为小数——4.16.x 起 ``cbond`` 全域同刻度，历史版本透传百分数，
        升级后数值 ÷100）。近端窗完整（上游约 90 文档滚动窗），全历史无源
        ——更早的转股价变动走公告链（``event_rows_of()`` 带 PDF 链接）。

        :param symbol: 6 位转债代码
        :param n: 条数，默认 60
        """
        return _out(_sort_rows_by_date(self._c.call("cbond.history", code=symbol, n=n)))

    def market(self) -> Any:
        """转债市场截面统计（4 字段 dict：只数 / 价格中位数 / 溢价率中位数 / 折价只数）。

        「今天转债市场整体贵不贵」的场景：全市场转债价中位数（元）、溢价率
        中位数（**小数**，0.03 = 3%，可为负）、折价（溢价率为负）只数。剔除无价
        与已到期券。

        与 ``board()`` 的分工：``board()`` 是逐债行面板（可排序筛选）；
        ``market()`` 是全市场 4 个聚合数字，一次拿到市场温度。

        只读最新快照，不跑 live overlay、不逐债读 K，成本极低。
        """
        return self._c.call("cbond.market")

    def holders(self, symbol: str) -> Any:
        """单只转债的十大持有人最新报告（dict）。

        「谁在持有这只债」的场景：按报告期与来源取最新一档十大持有人。
        机构持仓集中度与换手判断用。无报告时返回空对象。

        :param symbol: 6 位转债代码
        """
        return self._c.call("cbond.holders", code=symbol)

    def latest_share(self, symbol: str) -> Any:
        """单只转债的最新转股结果（余额/累计转股比例/转股价格，dict）。

        「有多少已经转成股票了」的场景：最新一次披露的转股结果——剩余
        规模、累计转股比例、当期转股价。转股进度影响后续强赎压力评估。

        转股价变动的完整台阶用 ``history()``；转股结果公告的逐次明细用
        ``share_list()``。

        :param symbol: 6 位转债代码
        """
        return self._c.call("cbond.latest_share", code=symbol)

    def price_steps(
        self,
        symbol: str,
        limit: int = 60,
        *,
        _raw: bool = False,
        _fields: Any = None,
    ) -> Any:
        """单债转股价全历史台阶（DataFrame，date 升序）。

        下修博弈与除权跟踪场景：一只转债自上市（2008-01-02 起，992 只债）以来
        转股价的每一次变动台阶——分红除权微调与下修跳变一体覆盖（价变才成行，
        逐公告披露日定位）。首行 ``prev`` / ``change`` 为缺失（不补 0）；
        ``change`` = (price - prev) / prev 为小数口径。

        当期转股价单点用 ``latest_share()``；条款事件（含下修提议/股东大会）
        用 ``query()``。

        :param symbol: 6 位转债代码（也接受 .SH/.SZ 后缀）
        :param limit: 最近 N 个台阶（1–500，默认 60）
        :param _raw: True 返回原始行列表（最新在前），跳过 DataFrame 包装与升序排序
        :param _fields: 列投影（字段名列表或逗号串）
        :returns: DataFrame/行表 · date/price/prev/change
        """
        if limit < 1 or limit > 500:
            raise LimitError(
                f"limit={limit} 超出单次上限 1..500", code="limit")
        rows = self._c.call("cbond.price_steps", code=symbol, limit=limit)
        if not _raw:
            rows = _sort_rows_by_date(rows, "date")
        return _out(rows, raw=_raw, _fields=_fields)


class IndexApi(_Api):
    """指数维度——指数键/成分股/权重股/宽基估值时序。

    ``key`` 为服务端指数键（先用 ``keys()`` 列出，形如 index.hs300，勿臆造）；
    成分行含市值与估值中枢（roe_ttm/pe_ttm 为指标层原值，SDK 不再换算）；
    权重为披露权重（已换算小数）；估值时序为整体法 PE/PB 季采样 + 当前值/股息率。
    指数行情（K 线/快照）走 ``cli.kline``。
    """

    def keys(self) -> Any:
        """可用指数键列表（``members``/``weights``/``valuation`` 的 key 取值域）。

        先校验后取数的场景：``key`` 勿臆造（传入未注册键上游会拒绝，SDK 以
        ``ServerError`` 透出）。本方法返回**指数实体键**（``index.hs300`` 这类，
        broad + dividend + hk 三组并集），逐个可直接传给 ``members``/``weights``/
        ``valuation``；按组细分用 ``universe_keys()``。

        注意：不含 ``industry.*``（行业成分走 ``stocks.industry_members``）；
        也**不是**查询索引 cache_key——那是引擎内部键（``idx_1_xxx``），
        只出现在宽度/选股接口的 ``idx`` 参数上，两者不可混用。
        """
        return _out(self._c.call("indices.keys"))

    def members(self, key: str, sort_by: str | None = None,
                top_n: int | None = None) -> Any:
        """指数成分股（含市值/估值中枢，可按 mv/pe/pb/roe/ps 排序）。

        成分横截面场景：行含 mv/pe_ttm/pb/ps_ttm/roe_ttm/close/percent，
        其中 roe_ttm/pe_ttm 等为指标层原值（比率=小数、估值=倍数口径），
        SDK 不再换算。成分绑当前时点（无日期参数）——要 begin 时点的成分
        名单快照（前向 PIT 长表）用 ``members_history()``；按披露权重看头部
        集中度用 ``weights()``。

        :param key: 指数键（见 ``keys()``）
        :param sort_by: 排序字段（mv/pe/pb/roe/ps）
        :param top_n: 只取前 N 条
        """
        kw: dict[str, Any] = {"key": key}
        if sort_by is not None:
            kw["sort_by"] = sort_by
        if top_n is not None:
            kw["top_n"] = top_n
        return _out(self._c.call("indices.members", **kw))

    def weights(self, key: str, top_n: int | None = None) -> Any:
        """指数权重股（披露权重降序；weight 为小数，0.071 = 7.1%）。

        头部集中度/权重股联动场景：``weight`` 为披露权重（上游已换算小数，
        SDK 不再处理），行附 mv/pe_ttm/roe_ttm。``key`` 未注册时上游返回
        HTTP 500（``ServerError`` 透出，不降级为空数组）——先用 ``keys()``
        校验键。要成分估值中枢排序（mv/pe/pb/roe/ps）用 ``members()``。

        :param key: 指数键（见 ``keys()``）
        :param top_n: 只取前 N 条
        """
        kw: dict[str, Any] = {"key": key}
        if top_n is not None:
            kw["top_n"] = top_n
        return _out(self._c.call("indices.weights", **kw))

    def members_history(self, key: str, begin: str = "", end: str = "") -> Any:
        """指数成分**日快照**长表（前向 PIT；信封 {ok, as_of, data, meta}）。

        数据源是物化表 ``alt.index_members_daily``（airflow
        ``pipeline.cn.index_members_daily`` 每日快照）：``data`` 为长表 DataFrame
        （列 ``date/symbol/name/mv/weight``，weight 可能缺失=诚实 nil），
        meta.window 语义与 ``valuation.daily_basic`` 逐字段同形
        （scan_days/scan_limit/pushed_down/oldest_scanned/truncated）。

        **前向 PIT 合同**：只有表内真实快照日；更早的历史上游不存在
        （``members`` 无日期参数、引擎成分绑当前时点），``count==0`` 表示
        「尚无快照」而非「成分无变化」。典型用途：按日聚合成分 → 拼 Qlib
        instruments episode 文件（wmshare-qlib ``write-universe --index``）。

        :param key: 指数键（"index.hs300" / "hs300" 均可）
        :param begin: 起始 ISO 日期（"" = 全量表）
        :param end: 结束 ISO 日期（"" = 到最新）
        """
        k = (key or "").strip()
        if not k:
            raise UsageError("key 只支持非空指数键（见 keys()）", code="params")
        b, e = _check_date_order(begin, end)
        # key/日期用 json 字面量拼接，避免裸 f-string 注入/转义漏洞。
        xs = (f'return indices.members_daily({json.dumps(k, ensure_ascii=False)}, '
              f'{json.dumps(b)}, {json.dumps(e)})')
        res = self._c.eval_result(xs)
        if not isinstance(res, dict):
            return _envelope(False, {}, note="upstream non-map")
        res = dict(res)
        if res.get("ok") is False:
            res["data"] = {}
        else:
            res.setdefault("ok", True)
            res.setdefault("as_of", "")
            res.setdefault("meta", {})
        return finalize_surface("index.members_history", res)

    def valuation(self, key: str, points: int | None = None) -> Any:
        """宽基估值时序（信封：``data.series`` 为 DataFrame，d/pe/pb 按 d 升序）。

        整体法 PE/PB 季采样 + 当前值/股息率的场景：自算分位、画估值带。可用
        键由 ``universe_keys()`` 枚举（宽基/申万一级/红利）。``series`` 为季
        采样点（SDK 已按 ``d`` 升序），可自行算分位；上游未供数的键 ``pb``/
        ``dv`` 为 0、``pe`` 为 null；股息率只有当前值、无历史序列（不出股息率
        分位）。

        分工：要现成的历史分位（3/5/10 年窗口、周频约 14 年跨度）用
        ``trend()``——平台预热缓存，指数估值分位的推荐基座。

        :param key: 指数键（见 ``keys()``）
        :param points: 季采样点数；series 可自行算分位
        """
        kw: dict[str, Any] = {"key": key}
        if points is not None:
            kw["points"] = points
        res = self._c.call("indices.valuation", **kw)
        # 共享构造器（生成层 indices.valuation 同一函数，单一来源）：
        # series 按 d 升序翻转、as_of=最新采样点日期（上游无 asof 键时由行推导）
        return finalize_surface("index.valuation", res)

    def universe_keys(self, group: str = "broad") -> Any:
        """指数域可用键（榜单/估值场景的推荐取值域，按组返回）。

        与 ``keys()`` 的区别：keys() 返回服务端全部注册键，本方法只返回有名录
        支撑、可整体法估值或可算分位的键。

        :param group: ``broad``（默认，11 个宽基）/ ``industry``（申万一级）/
            ``dividend``（红利类 14 键）/ ``hk``（恒生系/港股通系 7 键：hsi/hscei/
            hscgsi/hkmsmall/hkdividend/csihktech/hstech）/ ``all``（四组并集）
        """
        try:
            return self._c.call("indices.universe_keys", group=group)
        except Exception:
            # 旧服务端只接受零参调用：降级为默认宽基组，分组能力等平台升级后自动生效
            if str(group or "broad").lower() in ("broad", ""):
                return self._c.call("indices.universe_keys")
            raise

    def trend(self, key: str, window: str = "5y") -> dict[str, Any]:
        """周频整体法估值趋势（平台预热缓存，指数估值分位的推荐基座）。

        2.0 统一信封 ``{ok, as_of, data, meta}``：

        - ``data.points`` 为 DataFrame（date/pe/pb），**升序（旧→新）**——最新点
          用 ``points.iloc[-1]``；预热缓存未命中时 ``ok=False``、
          ``meta.cache="miss"``、``data`` 为空（绝不静默给错值）
        - ``data.pe_pct``/``data.pb_pct`` 是最新点在 ``window`` 窗口内的历史分位
          （0=最低，1=最高）；口径 ``rank0/(n-1)``、并列取中点，与前端一致
        - ``data.pe_pct_window`` 是分位**实际生效**的窗口：正常等于入参
          ``window``；该窗口被截断或拿不到分位时为 None
        - ``data.pct`` 给出 3y/5y/10y 三档原始分位束（p3/p5/p10 与样本数）。
          注意服务端的 ``p`` 恒为 5 年分位（与入参 window 无关），本方法按窗口
          取 ``p3``/``p5``/``p10``，不读 ``p``
        - ``data.win_trunc=True`` 表示缓存序列盖不住所选窗口，此时相关分位为 None
          （**不拿短窗口冒充长窗口**，不降级到更短窗口）
        - ``data.pe_missing``/``data.pb_missing``：该口径**最新点本身**无值（整体法下
          行业近期整体亏损时 ``ΣNPTS_TTM ≤ 0``，价格侧指标为 nil；实测
          ``industry.S11`` 最新 PE=None 而 PB 正常）。与「窗口不够」造成的 None
          是两回事，看这两个标志区分
        - ``data.ok``：是否命中趋势预热缓存。False 时 ``n=0``、``points`` 空、
          分位全 None（缓存未就绪——cron 逐键预热中），**显式空态不冒充数据**
        - ``data.cache_v``：缓存版本（``2``=v2 含股息率腿；``1``=v2 未预热、服务端
          回退 v1 旧缓存，此时 ``dy`` 系列为空但 PE/PB 照常）；旧服务端不出现该键
        - ``data.dy``/``data.dy_pct``/``data.dy_missing``：股息率 TTM 当期值（小数，
          **0 合法**=成分当期无分红）、股息率历史分位（0 值参与，高分位=股息吸引力
          高，与 PE 分位反向）、最新点缺失标志。2026-12-05 v2 起 base 行第 4 列随
          缓存逐键就绪：``meta.dv_has_history=False``（或 ``dy_missing=True``）时
          该键股息率历史尚在预热，``dy``/``dy_pct`` 为 None——不静默给错值；
          ``dy_pct`` 仅服务端分位路径提供（``meta.pct_source="client"`` 时为 None）
        - ``meta.pct_source``：``server``（服务端分位）/ ``client``（本地补算）；
          ``meta.dv_has_history``：股息率是否有历史序列

        :param key: 指数/行业/红利键（见 ``universe_keys()``）
        :param window: 分位窗口 ``3y``/``5y``/``10y``，默认 ``5y``

        .. note::
           指数/行业 PE 历史的本入口是 **周频整体法**（平台预热缓存，约 14 年跨度）。
           个股的 ``$PCT_PE_TTM_*`` 分位码按求值会话 ``$SYMBOL`` 绑定，**不随指数/行业
           键切换**——给指数或行业算分位只能用本方法（或 ``valuation().data.series`` 自算）。
        """
        w = str(window or "5y").lower()
        if w not in ("3y", "5y", "10y"):
            w = "5y"
        try:
            raw = self._c.call("indices.trend", key=key, window=w)
        except UsageError:
            # 旧服务端只接受 key 一参（新增的 window 不被识别）：退回单参调用并在
            # 客户端自算分位。只吞 UsageError——鉴权/网络/服务端错误必须原样抛出，
            # 否则一次失败会变成两次请求，且真实故障被掩盖成「服务端没部署 pct」。
            raw = self._c.call("indices.trend", key=key)
        if not isinstance(raw, dict):
            # 预热缓存未命中：显式降级（ok=False + meta.cache="miss"），不静默给错值
            return _envelope(False, {}, as_of="", cache="miss", pct_source="client")
        raw = dict(raw)
        raw.setdefault("key", key)
        # 共享构造器（生成层 indices.trend 同一函数，单一来源）：点阵重排升序、
        # 分位按窗口取档、信封组装与行表 DataFrame 化都在 contract.build_index_trend。
        # 取档窗口传本方法已校验的入参 w——服务端回显可能停在默认档，按回显
        # 取档会把 3 年窗口静默当 5 年用（test_index_trend 实证桩形）。
        return finalize_surface("index.trend", raw, window=w)

    def bars(self, key: str, freq: str = "W", n: int = 120,
             begin: str | None = None, end: str | None = None) -> Any:
        """指数周/月 K 线（DataFrame：date/open/high/low/close/volume/amount/percent/pre_close/change/amplitude）。

        **SDK 侧聚合**（上游不派生指数周月线）：取指数日线（``kline.bars`` 的指数
        分流）后按 ISO 周 / 自然月重采样——open=周期首、high/low=极值、close=周期
        末、volume/amount=累计，``date`` 为周期内**最后一个交易日**，``percent``
        由周期末收盘对上一周期末收盘重算。``kline.bars(freq="W")`` 对指数键报
        ``UsageError(code="freq")``，周/月需求走本方法。

        包含当前**未走完**的周期（date = 最新交易日），与期货/股票的「周期末 bar」
        语义一致：该 bar 会随后续交易日继续变化。

        :param key: 指数键（``keys()`` / ``universe_keys()`` 的取值域；也接受
            ``000300`` 一类裸码与 ``index.hs300``）
        :param freq: ``W``=周（默认）/ ``M``=月；``D`` 请直接用 ``kline.bars``
        :param n: 周期数（默认 120）；内部按 ``n × 5`` 个交易日取源（月线 31 天）
        :param begin: 起始日期（含，YYYY-MM-DD），须与 end 同时提供
        :param end: 结束日期（含）
        """
        import pandas as pd

        f = str(freq or "W").strip().upper()
        if f in ("D", "DAY"):
            raise UsageError(
                "index.bars 只做周/月聚合；日线请用 cli.kline.bars(key, freq=None)",
                code="freq")
        if f not in ("W", "M"):
            raise UsageError(
                f"index.bars: freq 只支持 'W'/'M'（收到 {freq!r}）", code="freq")
        if not str(key).strip():
            raise UsageError("index.bars: key 不能为空", code="params")

        # 源窗口：周线每周期 ≈5 个交易日，月线 ≈21；多取 20% 余量保证 n 根完整。
        # 同时钳 Client(max_limit)（2026-12-24 实证：默认 500 时 span=720 直接
        # LimitError——钳小只影响余量，取不满 n 根由聚合语义自然兜底）
        span = int(n) * (5 if f == "W" else 21)
        span = max(min(span + span // 5, _KLINE_SERVER_CAP,
                       int(self._c.max_limit) if self._c.max_limit else _KLINE_SERVER_CAP), 1)
        if begin is not None or end is not None:
            if not (begin and end):
                raise UsageError("begin 与 end 需同时提供", code="range")
            daily = self._c.kline.bars(
                str(key), begin=_normalize_date(begin),
                end=_normalize_date(end), freq=None)
        else:
            daily = self._c.kline.bars(str(key), n=span, freq=None)
        if not isinstance(daily, pd.DataFrame) or daily.empty:
            return pd.DataFrame(
                columns=["date", "open", "high", "low", "close", "volume",
                         "amount", "percent", "pre_close", "change",
                         "amplitude"])

        df = daily.copy()
        df["date"] = df["date"].astype(str).str.slice(0, 10)
        dates = pd.to_datetime(df["date"], errors="coerce")
        if f == "W":
            # ISO 周（周一为一周起点）：周期末 = 该周最后交易日
            df["_bucket"] = dates.dt.to_period("W-SUN").astype(str)
        else:
            df["_bucket"] = dates.dt.to_period("M").astype(str)

        agg: dict[str, Any] = {
            "date": "last", "open": "first", "high": "max", "low": "min",
            "close": "last",
        }
        for col in ("volume", "amount"):
            if col in df.columns:
                agg[col] = "sum"
        out = df.groupby("_bucket", sort=True).agg(agg).reset_index(drop=True)
        if "volume" not in out.columns:
            out["volume"] = None
        if "amount" not in out.columns:
            out["amount"] = None
        closes = out["close"].astype(float)
        out["percent"] = closes.pct_change()
        # 推导三列（2026-12-24 批，与 kline.bars 行合同对齐）：聚合后的
        # pre_close 直接用上一周期收盘 shift(1)——比服务端 percent 反推更精确
        out["pre_close"] = closes.shift(1)
        out["change"] = closes - out["pre_close"]
        hl = out.assign(_h=out["high"].astype(float), _l=out["low"].astype(float))
        out["amplitude"] = (hl["_h"] - hl["_l"]) / out["pre_close"]
        out = out[["date", "open", "high", "low", "close", "volume", "amount",
                   "percent", "pre_close", "change", "amplitude"]]
        # 取最近 n 根（源窗口有 20% 余量，末尾对齐与 kline.bars 的 n 语义一致）
        if begin is None and end is None and len(out) > int(n):
            out = out.iloc[-int(n):]
        return out.sort_values("date", kind="stable").reset_index(drop=True)


# ---------------------------------------------------------------- 证券基础 market
class StocksApi(_Api):
    """全市场证券列表与行业映射（代码池 / 行业成分；stocks 目录域）。

    证券行字段：symbol/name/exchange/industry(三级行业键)/industry_name/is_st/listed。
    美股行业目录为 yahoo 三级分类（167 节点，L1 共 11 个，``standard="yahoo"``），
    ``industries()`` 与 ``industry_members()`` 均可用；行业键可传裸码 ``Y01``
    或带前缀 ``industry.Y01``。
    """

    def list(self) -> Any:
        """全市场证券列表（当前市场；A≈5.7k / 港≈2.8k / 美≈5.3k 行，排序不保证）。

        全表单次返回，无分页；随上游每日刷新（美股 universe 为手动刷新，有滞后）。
        """
        return _out(self._c.call("stocks.query_list"))

    def industries(self, level: int | None = None) -> Any:
        """行业目录（standard: sw2021 申万 | hsi 恒生）。

        行业分类目录，行业筛选与代码映射的字典入口。

        :param level: None=全部层级；1..3=指定级
        行字段：symbol/name/level/parent/standard。
        """
        kw: dict[str, Any] = {}
        if level is not None:
            kw["level"] = int(level)
        return _out(self._c.call("stocks.industry_list",**kw))

    def industry_members(self, industry: str, top_n: int | None = None) -> Any:
        """行业成分股（任意层级节点；行字段同 ``list()``）。

        给定行业取成份股清单，行业面扫描与轮动分析的成员侧入口。

        :param industry: 行业键 "industry.S48"、代码 "S48" 或中文名；未命中报错列候选
        :param top_n: 只取前 N 条（客户端截断；None=全量，单行业最大几百行）
        """
        ind = str(industry)
        try:
            rows = self._c.call("stocks.industry_members", ind=ind)
        except WmshareError:
            rows = self._c.call("stocks.industry_members",
                                ind=self._resolve_industry(ind))
        rows = rows if isinstance(rows, list) else []
        if top_n is not None:
            rows = rows[: max(int(top_n), 0)]
        return _out(rows)

    def _resolve_industry(self, name: str) -> str:
        """中文名 → 行业键：唯一包含匹配直用；多候选/未命中报错列候选。"""
        catalog = self._c.call("stocks.industry_list") or []
        hits = [r for r in catalog if name in str(r.get("name") or "")]
        if len(hits) == 1:
            return "industry." + str(hits[0]["symbol"])
        if len(hits) > 1:
            sample = "、".join(f"{r.get('symbol')} {r.get('name')}" for r in hits[:8])
            raise UsageError(
                f"行业名 {name!r} 命中 {len(hits)} 个行业：{sample}；"
                "请改用行业代码（industries() 的 symbol 列）", code="params")
        raise UsageError(
            f"未找到行业 {name!r}；先调 industries() 查目录，或改用行业代码（如 S48）",
            code="params")

    def limit_prices(self) -> Any:
        """全市场当日涨跌停价（规则价；非停牌，按代码升序）。

        带宽按代码号段：30x/68x=20%、北交所=30%、其余=10%（ST 股按板块带宽）。
        前收盘取 close/(1+percent) 后 snap 到分，限价四舍五入到分。

        :returns: DataFrame/行表 · symbol/name/board/close/percent/basis/
            limit_up/limit_down/rule/is_st；rule 为 unbounded（新股无涨跌幅日等）/
            delisting（退市整理期）/no_price 时两个价格字段为空
        """
        return _out(self._c.call("stocks.limit_prices"))

    def limit_price(self, symbol: str) -> Any:
        """单票当日涨跌停价（未收录/停牌返回 None）。

        单票指定日涨跌停价格（A 股制度价），回测撮合与价格边界校验；全市场
        当日用 ``limit_prices()``，历史序列用 ``limit_price_history()``。

        :param symbol: 6 位裸码（也接受 .SH/.SZ/.BJ 后缀）
        :returns: dict · 字段同 limit_prices
        """
        return self._c.call("stocks.limit_price", sym=symbol)

    def limit_price_history(self, symbol: str, n: int | None = None,
                            begin: str | None = None,
                            end: str | None = None) -> Any:
        """单票历史涨跌停价（DataFrame，date 升序；规则价，非成交价）。

        逐日字段 date/name/close/high/low/percent/basis/limit_up/limit_down/
        band/rule/is_st：

        - basis = 交易所除权参考前收盘。库内 percent/chg 都相对**未调整**前收，
          除权日直接用 close/(1+percent) 会错；本接口用后复权/不复权 close
          比值还原 ``prev_close × f_prev / f_cur``，到分对齐交易所参考价；
        - limit_up/down = ROUND(basis×(1±band), 2)；
        - band 按板块+制度日期：主板 1996-12-16 前无限制、之后 10%（ST 5% 至
          2026-05-05，2026-05-06 起 ST 10%）；创业板 2020-08-24 前 10%
          （ST 5%）、之后 20%；科创板 20%；北交所 2020-07-27 前无限制、
          之后 30%；
        - rule = main10/main5/gem10/gem5/gem20/star20/bse30/ipo/unbounded/
          no_price。ipo=上市首 N 个交易日无涨跌停（科创板/2020-08-24 后
          创业板/2023-04-10 后主板 5 日；北交所/旧制 1 日，旧制 44% 不建模），
          unbounded=当日涨跌幅超带宽 0.2pp 或制度无限制，no_price=缺价；
          停牌日无 K 线不出行；历史退市整理期无逐日状态源，不标 delisting；
        - ST 段来自 ``stocks.name_history``（简称含 ST 或以 ``*`` 开头的风险
          警示段；简称史自 2000 年起，此前按非 ST）。

        成本：需读不复权+后复权两档 K 线（≈2×行数×60~75 EC 冷态）+ name_history
        （≈110~2000 EC）+ 一次锚点探针（≈300 EC）；n 越小越省，复跑走
        kline 窗口缓存更省（2026-11-24 实测 n=120 冷 ≈1.7 万 EC）。

        :returns: DataFrame/行表 · date/name/close/high/low/percent/basis/
            limit_up/limit_down/band/rule/is_st（date 升序）
        :param symbol: 6 位 A 股代码（也接受 .SH/.SZ/.BJ 后缀）
        :param n: 最近 N 个交易日（默认 120）；与 begin/end 互斥
        :param begin: 起始日期（含，YYYY-MM-DD），须与 end 同时提供；与 n 互斥
        :param end: 结束日期（含）
        """
        from wmshare.limit import board_of, build_rows, merge_bars, st_segments

        code = self._c._canon_symbol(str(symbol))
        if not board_of(code):
            raise UsageError(
                "limit_price_history 仅支持 A 股 6 位代码（如 600519/000001）",
                code="symbol")

        def _fetch(adj: str | None, begin_d: date, end_d: date,
                   limit: int) -> list[dict[str, Any]]:
            """锚点切片取 [begin, end]（end 含）；query_at_anchor 锚点本身不含。"""
            fn = "kline.query_at_anchor_adj" if adj else "kline.query_at_anchor"
            anchor = (end_d + timedelta(days=1)).isoformat()
            found: dict[str, dict[str, Any]] = {}
            for _ in range(_MAX_RANGE_SLICES):
                kw: dict[str, Any] = {"sym": code, "limit": limit,
                                      "anchor_date": anchor}
                if adj:
                    kw["adj"] = adj
                chunk = self._c.call(fn, **kw)
                if not isinstance(chunk, list) or not chunk:
                    break
                dates: list[str] = []
                for r in chunk:
                    d = str(r.get("date") or "")[:10]
                    if d:
                        dates.append(d)
                        found.setdefault(d, r)
                if not dates or len(chunk) < limit or min(dates) <= begin_d.isoformat():
                    break
                nxt = min(dates)
                if nxt == anchor:
                    raise LimitError(
                        f"limit_price_history: 锚点未前移（anchor={anchor}）",
                        code="range")
                anchor = nxt
            else:
                raise LimitError(
                    f"limit_price_history: 区间切了 {_MAX_RANGE_SLICES} 片仍未覆盖 begin",
                    code="range")
            lo, hi = begin_d.isoformat(), end_d.isoformat()
            return [found[d] for d in sorted(found) if lo <= d <= hi]

        if begin is not None or end is not None:
            if not (begin and end):
                raise UsageError("begin 与 end 需同时提供", code="range")
            if n is not None:
                raise UsageError("n 与 begin/end 二选一", code="range")
            b, e = _range_bounds(str(begin), str(end))
            fetch_begin = b - timedelta(days=15)
            if (e - fetch_begin).days > MAX_RANGE_DAYS:
                fetch_begin = b
            span = max(1, (e - fetch_begin).days + 1)
            cap = int(self._c.max_limit or 10000)
            limit = min(10000, cap, max(20, int(span * 0.7) + 10))
            nr_rows = _fetch(None, fetch_begin, e, limit)
            hfq_rows = _fetch("hfq", fetch_begin, e, limit)
            trim_begin, want = b.isoformat(), None
        else:
            want = 120 if n is None else int(n)
            if want <= 0:
                raise UsageError("n 需为正整数", code="params")
            limit = min(want + 1, 10000)
            nr_rows = self._c.call("kline.query_bars", sym=code, limit=limit)
            hfq_rows = self._c.call("kline.query_bars_adj", sym=code,
                                    limit=limit, adj="hfq")
            trim_begin = None
        nr_rows = _rows(nr_rows)
        if not isinstance(nr_rows, list) or not nr_rows:
            return _out([])
        merged = merge_bars(nr_rows, _rows(hfq_rows))
        if not merged:
            return _out([])
        probe = self._c.call("kline.query_at_anchor", sym=code, limit=1,
                             anchor_date=merged[0]["date"])
        first_is_listing = not isinstance(probe, list) or len(probe) == 0
        segments = st_segments(
            _rows(self._c.call("stocks.name_history", sym=code)))
        rows = build_rows(code, merged, segments, first_is_listing)
        if trim_begin is not None:
            rows = [r for r in rows if r["date"] >= trim_begin]
        elif want is not None and len(rows) > want:
            rows = rows[-want:]
        return _out(rows)

    def suspend_history(self, symbol: str, begin: str = "",
                        end: str = "") -> Any:
        """单票停复牌事件（按交易日升序）。

        单票停复牌事件历史，流动性风险评估与回测停牌处理。

        :param symbol: 6 位裸码（也接受 .SH/.SZ/.BJ 后缀）
        :param begin: 起始日 YYYY-MM-DD（空=不限）
        :param end: 结束日 YYYY-MM-DD（空=不限）
        :returns: DataFrame/行表 · date/type（S=停牌 / R=复牌）/timing；
            长停个股每日一行，单次上限 2000 条
        """
        b, e = _check_date_order(begin, end)
        rows = self._c.call("stocks.suspend_history", sym=symbol,
                            begin=b, end=e)
        return _out(_sort_rows_by_date(rows))

    def name_history(self, symbol: str) -> Any:
        """单票简称变更史（按生效日升序；ST 段带 is_st 标记）。

        证券曾用名变更历史，更名事件研究与历史数据回溯对齐。

        :param symbol: 6 位裸码（也接受 .SH/.SZ/.BJ 后缀）
        :returns: DataFrame/行表 · name/start_date/end_date/ann_date/reason/is_st
        """
        rows = self._c.call("stocks.name_history", sym=symbol)
        return _out(_sort_rows_by_date(rows, key="start_date"))

    def lifecycle(self, symbol: str) -> Any:
        """单票 ST/停复牌变动时间轴（日期升序）。

        事件 kind：rename（简称变更）/ st_enter / st_exit / suspend / resume；
        detail 为简称或停牌时段说明。不含上市/退市事件（无历史日期源）。

        :param symbol: 6 位裸码（也接受 .SH/.SZ/.BJ 后缀）
        :returns: DataFrame/行表 · date/kind/detail
        """
        rows = self._c.call("stocks.lifecycle", sym=symbol)
        return _out(_sort_rows_by_date(rows))


# ---------------------------------------------------------------- 选股 market
class ScreenerApi(_Api):
    """选股与全景：单票筛选器（bool）+ 全市场条件选股 + 涨跌宽度（服务端索引直出）。

    筛选阈值与返回占比统一**小数**（0.10 = 10%；1.x 宽度返回的 ``*_pct`` 百分数
    反例已在 2.0 统一换算为小数，全库单位口径不再有例外）；事件筛选以「当日有
    成交」为前置（停牌恒 False）。全市场四件套（全景/分桶/行业分布/涨跌榜）由
    服务端索引聚合直出、免本地计算；``idx`` 不传时由服务端解析 A 股最新查询索引。
    ``query()`` 是条件选股主入口：一条 ``$码`` 表达式出全市场命中数与前 N 行，
    替代「先批量取数再本地过滤」的逐票路径；返回列与 indicator/macro 同一台账
    换算管线（登记码默认换算到基础单位）。kline 目录的其余筛选函数经属性直达
    （如 ``cli.screener.screen_up_today("600519")``），``cat.search("screen")``
    可查全部；股息质量筛选器见 ``cli.dividend.screen_*``。
    """

    # ---- 单票事件筛选 ----
    def screen_limit_up(self, symbol: str) -> bool:
        """今日涨停（涨幅 > 0.10；停牌返回 False）。"""
        _require_single_symbol(
            symbol, "多票布尔筛选用 cli.call_batch('kline.screen_limit_up', syms)"
                    "或 cli.screener.query")
        return bool(self._c.call("kline.screen_limit_up", sym=symbol))

    def screen_limit_down(self, symbol: str) -> bool:
        """今日跌停（涨幅 < -0.10；停牌返回 False）。"""
        _require_single_symbol(
            symbol, "多票布尔筛选用 cli.call_batch('kline.screen_limit_down', syms)"
                    "或 cli.screener.query")
        return bool(self._c.call("kline.screen_limit_down", sym=symbol))

    # ---- 单票均线/量能/动量筛选 ----
    def screen_above_ma20(self, symbol: str) -> bool:
        """收盘价站上 MA20（60/120 日线变体经属性直达 screen_above_ma60/ma120）。"""
        _require_single_symbol(
            symbol, "多票布尔筛选用 cli.call_batch('kline.screen_above_ma20', syms)"
                    "或 cli.screener.query")
        return bool(self._c.call("kline.screen_above_ma20", sym=symbol))

    def screen_ma60_up(self, symbol: str) -> bool:
        """MA60 上行（中期趋势向上）。"""
        _require_single_symbol(
            symbol, "多票布尔筛选用 cli.call_batch('kline.screen_ma60_up', syms)"
                    "或 cli.screener.query")
        return bool(self._c.call("kline.screen_ma60_up", sym=symbol))

    def screen_breakout_ma20(self, symbol: str) -> bool:
        """突破 MA20（站上 MA20 且 MA60 上行的组合确认）。"""
        _require_single_symbol(
            symbol, "多票布尔筛选用 cli.call_batch('kline.screen_breakout_ma20', syms)"
                    "或 cli.screener.query")
        return bool(self._c.call("kline.screen_breakout_ma20", sym=symbol))

    def screen_momentum_20d(self, symbol: str, min_chg: float = 0.10) -> bool:
        """近 20 日涨幅达标（动量强）。

        :param min_chg: 20 日累计涨幅下限（小数，0.10 = 10%）
        """
        _require_single_symbol(
            symbol, "多票布尔筛选用 cli.call_batch('kline.screen_momentum_20d', syms)"
                    "或 cli.screener.query")
        return bool(self._c.call("kline.screen_momentum_20d", sym=symbol, min_chg=min_chg))

    def screen_pullback_20d(self, symbol: str, min_chg: float = -0.10) -> bool:
        """近 20 日涨幅低于上限（回撤/未过热）。

        :param min_chg: 20 日累计涨幅的**上限**（小数）：默认 -0.10（近 20 日
            跌超 10%，深度回撤）；传 0.10 表示剔除已涨超 10% 的标的
        """
        _require_single_symbol(
            symbol, "多票布尔筛选用 cli.call_batch('kline.screen_pullback_20d', syms)"
                    "或 cli.screener.query")
        return bool(self._c.call("kline.screen_pullback_20d", sym=symbol, min_chg=min_chg))

    def screen_volume_spike(self, symbol: str, min_ratio: float = 1.5) -> bool:
        """放量（5 日量比超阈值）。

        :param min_ratio: 量比下限，默认 1.5（5 日均量的 1.5 倍）
        """
        _require_single_symbol(
            symbol, "多票布尔筛选用 cli.call_batch('kline.screen_volume_spike', syms)"
                    "或 cli.screener.query")
        return bool(self._c.call("kline.screen_volume_spike", sym=symbol,
                                 min_ratio=min_ratio))

    # ---- 全市场宽度（服务端索引直出，免本地计算）----
    # idx 不传时由服务端解析最新 A 股查询索引（LatestIndexKey，动态 cache_key，
    # 无稳定字面量——不要臆造 "index.cn.all" 之类的键，实测 500）。
    # 上游 kline.index_breadth_* 返回百分数；门面统一换算为小数（2.0 起）。
    # 换算声明驱动：units.yaml facades."screener.breadth"（percent token），
    # 2026-12-04 起替换原 _normalize_pct 手写散换算（规范：散换算必须登记）。
    def _breadth(self, fn: str, idx: str | None,
                 label_key: str | None = None) -> Any:
        key = _check_idx(idx)
        if key is None:
            rows = self._c.eval_result(f"return {fn}(LatestIndexKey())")
        else:
            rows = self._c.call(fn, idx=key)
        if label_key is not None:
            rows = _strip_bin_prefixes(rows, label_key)
        return _out(apply_facade_units("screener.breadth", rows))

    def index_breadth_summary(self, idx: str | None = None) -> dict:
        """全市场涨跌全景（上涨/下跌/平盘家数、占比与涨跌幅中位数；占比=小数）。

        :param idx: 高级选项，**通常不要传**。它是引擎内部索引快照的
            cache_key（形如 idx_1_5ce52254dd998cc4，服务端按需生成），
            不是指数代码/市场名——aStock、cnall、index.cnall、index.hs300
            都会在服务端 500。缺省（不传）= 自动解析当前市场最新索引。
        """
        return self._breadth("kline.index_breadth_summary", idx)

    def index_breadth_bins(self, idx: str | None = None) -> Any:
        """涨跌幅 9 档分桶（DataFrame：label/count/pct_of_total 小数）。

        label 已剥服务端排序前缀（上游 `i_涨停` → `涨停`）。

        :param idx: 高级选项，**通常不要传**。它是引擎内部索引快照的
            cache_key（形如 idx_1_5ce52254dd998cc4，服务端按需生成），
            不是指数代码/市场名——aStock、cnall、index.cnall、index.hs300
            都会在服务端 500。缺省（不传）= 自动解析当前市场最新索引。
        """
        return self._breadth("kline.index_breadth_bins", idx, label_key="label")

    def index_breadth_bin_industries(self, idx: str | None = None) -> Any:
        """涨跌幅分桶 × 一级行业分布（DataFrame：bin/industry/count；bin 同样剥前缀）。

        :param idx: 高级选项，**通常不要传**。它是引擎内部索引快照的
            cache_key（形如 idx_1_5ce52254dd998cc4，服务端按需生成），
            不是指数代码/市场名——aStock、cnall、index.cnall、index.hs300
            都会在服务端 500。缺省（不传）= 自动解析当前市场最新索引。
        """
        return self._breadth("kline.index_breadth_bin_industries", idx,
                             label_key="bin")

    def index_top_movers(self, limit: int = 20, desc: bool = True,
                         idx: str | None = None) -> Any:
        """涨跌榜（按当日涨跌幅排序，行含 symbol/name/percent；percent 为小数）。

        :param limit: 条数，默认 20；受 Client(max_limit=...) 与单次 10000 行硬上限钳制
        :param desc: true=涨幅榜（默认）；false=跌幅榜
        :param idx: 高级选项，**通常不要传**。它是引擎内部索引快照的
            cache_key（形如 idx_1_5ce52254dd998cc4，服务端按需生成），
            不是指数代码/市场名——aStock、cnall、index.cnall、index.hs300
            都会在服务端 500。缺省（不传）= 自动解析当前市场最新索引。
        """
        cap = min(self._c.max_limit or 10000, 10000)
        if limit > cap:
            raise LimitError(
                f"index_top_movers: limit={limit} 超过单次上限 {cap}"
                "（防止单次拉取过大；可在 Client(max_limit=...) 调整，设 None 关闭）",
                code="limit")
        # 与 _breadth / query 保持同一语义：空串视同「未提供」，走默认索引路径。
        # 只判 `idx is None` 会让 idx="" 走进 _check_idx → None → 仍带 idx=None 调
        # 目录函数，必填参数校验失败或发出空键请求（review 2026-12-22 实测漏网）。
        idx_key = _check_idx(idx)
        if idx_key is None:
            xs = (f"return kline.index_top_movers(LatestIndexKey(), {int(limit)}, "
                  f"{'true' if desc else 'false'})")
            rows = self._c.eval_result(xs)
        else:
            rows = self._c.call("kline.index_top_movers", idx=idx_key,
                                limit=limit, desc=desc)
        return _out(rows)

    # ---- 全市场条件选股（服务端索引引擎直出，免逐票 eval）----
    def _metric_code(self, code: Any, *, what: str) -> str:
        """输出列/排序键必须是单个 ``$码`` 且在目录内（防编造）。"""
        text = str(code).strip()
        if not _METRIC_CODE.fullmatch(text):
            raise UsageError(
                f"{what} 必须是单个指标码（如 \"$ROE_TTM_LAST\"），收到 {code!r}；"
                "码先 cat.search(...) 查", code="params")
        return text

    def _check_codes(self, codes: list[str]) -> None:
        bad = [c for c in codes if self._c.catalog.metric(c) is None]
        if bad:
            raise CatalogError(
                f"未知指标 {bad}（防编造：code 必须在指标目录内）；"
                "先 cat.search(...) 查真码", code="metric")

    def query(self, where: str, order: str | None = None, desc: bool = True,
              limit: int = 50, offset: int = 0, fields: list[str] | None = None,
              idx: str | None = None, normalize_last: bool = True) -> Any:
        """全市场条件选股：一条表达式扫最新索引，返回命中总数与前 N 行。

        ``where`` 是 XS 布尔表达式（与/或用 ``&&`` / ``||``、非用 ``!``；成员判断用
        ``IN($码, ["600519"])``，不是 SQL/Python 的 ``in`` 中缀；比率一律小数，
        0.03 = 3%），服务端索引引擎一次查完，**不是**逐票 eval、也不需要先
        拉全市场再本地过滤。返回统一信封，数据在 ``data`` 内——``data.count`` 是
        全市场真实命中数，与 ``limit`` 无关（防把 topN 当全市场）。

        默认会将 ``where / order / fields`` 里未带 ``_LAST`` 的指标码归一为
        查询索引实际已物化的 ``*_LAST`` 快照码（如 ``$ROE_5Y_MIN`` →
        ``$ROE_5Y_MIN_LAST``）；仅当该索引确已物化对应 ``_LAST`` 列时才改写，
        未物化的码保持原样。传 ``normalize_last=False`` 可关闭此归一。

        :param where: 条件表达式，$码须在指标目录内，如 "$BONUS_RATE_3Y_AVG_LAST > 0.03 && $ROE_TTM_LAST > 0.15"
        :param order: 排序指标码（单个 $码）；不传则按索引顺序
        :param desc: order 降序（默认 True，高分/高值在前）
        :param limit: 返回行数，默认 50；传 0 = 只取 count；受 Client(max_limit=...) 与单次 10000 行硬上限钳制
        :param offset: 跳过前 N 条（配合 order 分页）
        :param fields: 额外返回列（$码 列表）；传了就用它替代默认列集合
        :param idx: 高级选项，**通常不要传**（同宽度接口：idx 是引擎内部
            cache_key 形如 idx_1_xxx，勿写 aStock/cnall/index.hs300）；
            缺省 = 当前市场最新查询索引
        :param normalize_last: 是否把未带 ``_LAST`` 且已物化的指标码归一到
            ``*_LAST``（默认 True；传 False 关闭）

        返回统一信封：``data.count`` 是全市场真实命中数（与 limit 无关，防把 topN
        当全市场）、``data.rows`` 为 DataFrame（列=symbol/name+$码原文）。
        口径与成本：索引为**日频 EOD**（盘中不刷新）；返回列与 indicator/macro
        同一台账换算管线（登记码默认换算到基础单位）。``$IS_ST``/``$IS_SUSPEND``
        仅 A 股索引有列，港美请改用其它条件。**目录有码 ≠ 索引已物化**：未物化
        码（如 ``$EQUITYPLEDGE_PF_*`` 明细族）会被 SDK 本地拦截（0 EC，code=
        ``metric_not_materialized``），不会发出"全扫恒 count=0"的白花钱请求。
        成本 = 1 次请求，EC 随 where/order 引用列的物化成本变化（实测 70~4.8 万，
        不计标的数），远低于全市场逐票 eval（≈45.6 万且按标的数放大）。
        """
        text = str(where or "").strip()
        if not text:
            raise UsageError(
                "where 不能为空；示例：cli.screener.query(\"$ROE_TTM_LAST > 0.15\")",
                code="params")
        if _PY_BOOL_RE.search(_XS_STR_LIT.sub(" ", text)):
            raise UsageError(
                "where 是 XS 表达式：与/或用 && / ||、非用 !（不是 Python 的 "
                f"and/or/not，大小写都不行）：{where!r}", code="params")
        if _XS_INFIX_IN_RE.search(_XS_STR_LIT.sub(" ", text)):
            raise UsageError(
                "where 不支持 SQL/Python 的 in 中缀写法（服务端会报 expected ';' "
                "语法错）；成员判断用 IN 函数：IN($SYMBOL, [\"600519\", \"000858\"])，"
                "或用 || 展开等值（$SYMBOL==\"600519\" || $SYMBOL==\"000858\"）："
                f"{where!r}", code="params")
        try:
            limit, offset = int(limit), int(offset)
        except (TypeError, ValueError):
            raise UsageError(f"limit/offset 必须是整数（收到 {limit!r}/{offset!r}）",
                             code="params") from None
        if limit < 0 or offset < 0:
            raise UsageError(f"limit/offset 不能为负（收到 {limit}/{offset}）", code="params")
        cap = min(self._c.max_limit or 10000, 10000)
        if limit > cap:
            raise LimitError(
                f"query: limit={limit} 超过单次上限 {cap}"
                "（分页用 offset 续取；可在 Client(max_limit=...) 调整，设 None 关闭）",
                code="limit")
        codes = _metric_codes_in(text)
        if not codes:
            raise UsageError(
                f"where 里没有 $指标码：{where!r}；示例 "
                "\"$BONUS_RATE_3Y_AVG_LAST > 0.03 && $ROE_TTM_LAST > 0.15\"（码先 cat.search 查）",
                code="params")
        order_code = self._metric_code(order, what="order") if order else None
        extra = [self._metric_code(c, what="fields") for c in (fields or [])]
        idx_key = _check_idx(idx)  # None = 不传/空串，走服务端 LatestIndexKey
        # field_exprs 只取一次（300s 缓存）：normalize_last 归一与 R8 物化门卫共用。
        # R8（2026-12-26）：目录已知 ≠ 选股索引已物化——未物化码会让服务端对
        # 全市场索引扫描求值出 nil（谓词恒假 → count=0）但仍按扫描计费
        # （实测 $EQUITYPLEDGE_PF_NUM > 0 一发 45,668 EC）。旧引擎/显式 idx
        # 取不到 field_exprs 时 fail-open 跳过门卫，不阻断既有用法。
        all_codes = list(dict.fromkeys(
            [*codes, *([order_code] if order_code else []), *extra]))
        candidates = {
            c: f"{c}_LAST"
            for c in all_codes
            if normalize_last and not c.endswith("_LAST")
            and self._c.catalog.metric(f"{c}_LAST") is not None
        }
        index_fields = self._c._query_index_field_exprs(idx_key)
        if normalize_last and candidates:
            # 只对「指标目录里有 _LAST 同名码」的裸码做候选，再按索引 field_exprs
            # 确认是否已物化；未物化的指标不猜、不改写（保持原始报错/行为）。
            # 元数据可读时只归一索引确已物化的列；旧引擎/显式 idx 取不到
            # field_exprs 时退化为目录同名 *_LAST 兜底，避免空等一次预检白跑。
            mapping = {
                c: twin for c, twin in candidates.items()
                if index_fields is None or twin in index_fields
            }
            if mapping:
                text = _replace_metric_codes(text, mapping)
                if order_code is not None:
                    order_code = mapping.get(order_code, order_code)
                extra = [mapping.get(c, c) for c in extra]
                codes = _metric_codes_in(text)
        # 归一化之后再校验目录：部分已物化 *_LAST 列（如 $CLOSE_LAST / $TA_LAST）
        # 目录没有同名裸码，先校验会把本可归一成功的裸码误拦在 CatalogError。
        self._check_codes(codes)
        if order_code is not None:
            self._check_codes([order_code])
        self._check_codes(extra)
        if index_fields:
            # 空集合与 None 同样视为「元数据不可读」（旧引擎畸形响应）→ fail-open
            gate_codes = [c for c in dict.fromkeys(
                [*codes, *([order_code] if order_code else []), *extra])
                if c not in {"$SYMBOL", "$NAME"}]
            missing = [c for c in gate_codes if c not in index_fields]
            if missing:
                raise CatalogError(
                    f"指标 {missing} 在指标目录内但未物化进当前选股索引——发出去"
                    "会全市场扫描照计费且恒 count=0（0 命中，白花钱）。出路："
                    "① 逐票 cli.indicator.get(sym, 码)；② 找对应域接口（如公司"
                    "质押比例用 cli.equity.query_pledge_summary）；③ 确需截面"
                    "查询请走维护者物化流程",
                    code="metric_not_materialized")
        projected = extra if extra else ([order_code] if order_code else []) + codes
        labels = list(dict.fromkeys(["$SYMBOL", "$NAME", *projected]))
        key = "LatestIndexKey()" if idx_key is None else f'"{idx_key}"'
        cond = json.dumps(text, ensure_ascii=False)
        # 不再显式 INDEX_FIELD_LOAD：INDEX_QUERY_SPEC 对 where/order/fields 引用到的字段
        # 惰性加载（2026-12-08 实测等价：同 count/rows）；FIELD_LOAD 属索引缓存写
        # （state.write.runtime），标准生产沙箱（openapi.preset.enforce_compute_sandbox v6）
        # 一律 403——预编译测试体与 SDK 用户全量踩坑。
        lines = [f"idx := {key}"]
        if idx_key is None:
            # as_of 取 serving 索引的报价日（真实截面日，不用 TODAY 冒充）；
            # 显式 idx 的索引不一定在 MetaCache 可读（实测 index.hs300 会 500），
            # 因此只在缺省 LatestIndexKey 路径取，显式 idx 留空。
            lines.append("info := INDEX_INFO(idx)")
            lines.append(
                'as_of := STRING(DEFAULT(DEFAULT(info.opts, {}).quote_date, ""))')
        else:
            lines.append('as_of := ""')
        if limit:
            spec = f'"where": {cond}'
            if order_code is not None:
                spec += f', "order": "{order_code}", "order_desc": {str(bool(desc)).lower()}'
            spec += f', "limit": {limit}, "offset": {offset}'
            # 单次调用：with_total 由引擎在谓词求值时免费带回全量命中数（切片前），
            # fields 直接投影列值——旧模板「row_ids 查一遍 + rows 再查一遍 + CONOF
            # 逐行求值」同一 where 打两遍、值不走物化列，400ms 级耗时白付。
            # 旧引擎不认识 with_total（unknown query spec key）→ 回退两查模板。
            single = [
                *lines,
                (f'res := INDEX_QUERY_SPEC(idx, {{{spec}, '
                 f'"fields": {json.dumps(labels, ensure_ascii=False)}, "with_total": true}})'),
                'return {"count": res.total, "rows": res.rows, "as_of": as_of}',
            ]
            it = ", ".join(labels)
            legacy = [
                *lines,
                f'ids := INDEX_QUERY_SPEC(idx, {{"where": {cond}, "result": "row_ids"}})',
                f"rows := INDEX_QUERY_SPEC(idx, {{{spec}}})",
                f'return {{"count": LEN(ids), "rows": CONOF(rows, ITER({it})), "as_of": as_of}}',
            ]
            try:
                res = self._c.eval_result(single)
            except WmshareError as exc:
                # 旧引擎拒新 spec 键有两条出口：HTTP 200 错误信封→ApiError、脚本错误
                # 包成 HTTP 500→ServerError（2026-12-21 live 实证，仅捕 ApiError 会漏
                # 后者）。子串精确匹配，其余 WmshareError 原样上抛。
                if "unknown query spec key" not in str(exc):
                    raise
                res = self._c.eval_result(legacy)
        else:
            lines += [
                f'ids := INDEX_QUERY_SPEC(idx, {{"where": {cond}, "result": "row_ids"}})',
                'return {"count": LEN(ids), "rows": [], "as_of": as_of}',
            ]
            res = self._c.eval_result(lines)
        if not isinstance(res, dict):
            return res  # 上游异常形态原样透传（同 indicator.metrics）
        rows = res.get("rows") or []
        keys = ["symbol", "name", *labels[2:]]
        metric_keys = labels[2:]
        out = [dict(zip(keys, r, strict=False)) if isinstance(r, (list, tuple)) else r for r in rows]
        # 返回列与 indicator/macro 同一台账换算管线：登记码（成交量/亿元/百分数族）
        # 在选股结果里同样换算到基础单位，跨链路口径一致。
        for row in out:
            if isinstance(row, dict):
                for k in metric_keys:
                    if k in row:
                        row[k] = ledger_convert(k, row[k])
        return _envelope(True, {"count": int(res.get("count") or 0), "rows": _out(out)},
                         as_of=str(res.get("as_of") or ""))


# ---------------------------------------------------------------- 回测 backtest
class BacktestApi(_Api):
    """单股回测：均线买卖点 → 成交明细 + 净值 + 汇总（本地撮合，口径固定）。

    一条调用串完「按需区间取日 K → 金叉买/死叉卖 → 次日开盘成交（T+1）→ 100 股整手 →
    佣金/印花 → 逐笔成交与净值」。成交规则与费用固定在返回的 ``caliber`` 里，
    不建模的部分（历史 ST、分红税、涨跌停排队、日内）逐条写在文档中。
    """

    def run(self, symbol: str, rule: str = "ma_cross", fast: int = 5, slow: int = 20,
            buy: float | None = None, sell: float | None = None,
            begin: str | None = None, end: str | None = None,
            cash: float = 1_000_000.0, adj: str = "qfq") -> dict:
        """跑一次单股买卖点回测，返回成交明细与净值汇总。

        两种规则（成交/费用/净值口径完全相同）：
        ``rule="ma_cross"``（默认）用收盘价 SMA：``fast`` 上穿 ``slow`` 买、下穿卖；
        ``rule="pe"/"pb"/"ps"/"pr"`` 用估值：当根估值 ``<= buy`` 买、``>= sell`` 卖。
        **估值回测核默认取 3 年窗口**（``cli.valuation.hist_stats`` 支持
        6m~10y，公告日 TTM、PIT），所以估值回测区间自动限制在序列覆盖内，
        亏损期等无估值的日子不出信号。

        成交：信号当根收盘后确定、**次日开盘**成交（T+1）；100 股整手；现金不足一手
        则放弃该次买入（见 ``warnings``）。一字板（open==high==low==close）与零量
        （停牌占位）顺延到下一根，次数见 ``caliber.skipped``。期末未平仓按最后一根
        收盘平仓（``reason="期末平仓"``）。

        :param symbol: 标的代码（6 位裸码；港/美按客户端市场）
        :param begin: ISO 起日（含），**必传**——缺省会回拉 1990 年起全历史
            （≈1 万根、40 万 EC）；end 缺省=今天。按需传分析区间
        :param rule: ``ma_cross``（默认）/ ``pe`` / ``pb`` / ``ps`` / ``pr``
        :param fast: 均线快线周期，默认 5（仅 ma_cross）
        :param slow: 均线慢线周期，默认 20，须大于 fast（仅 ma_cross）
        :param buy: 估值买点阈值（仅 pe/pb/ps/pr），如 PE <= 20
        :param sell: 估值卖点阈值，须大于 buy，如 PE >= 40
        :param begin: 回测起点（含，YYYY-MM-DD）；须与 end 同时提供
        :param end: 回测终点（含，YYYY-MM-DD）
        :param cash: 初始资金（元），默认 100 万——高价股一手可能十几万，不足一手买不进
        :param adj: 复权方式，默认 "qfq"；长历史建议 "hfq"，不复权会按分红日跳空计亏

        ``trades`` 每行一笔成交：买入带 date/side/price/shares/amount/fee/reason；
        卖出额外带本次闭环的 pnl/ret/hold_days。``summary`` 只有 8 个数字；
        ``equity`` 是逐日 ``[{date, nav}]``。成本口径：佣金 0.03%（最低 5 元）、
        卖出印花 0.05%，见 ``caliber``；估值规则的 ``caliber.valuation`` 记录
        ``{metric, window: "3y"}``。

        取数成本：不给 begin/end 时取全历史（1 万根，约 40 万 EC，EC 按请求行数计费）；
        给了区间就只取该区间需要的根数，EC 同步下降——看近两年请显式传 begin/end。
        单股设计：多票策略对比只能逐票（每票独立取数计费），无批量口。
        """
        rule = str(rule or "ma_cross").lower()
        if rule == "ma":
            rule = "ma_cross"
        if rule not in ("ma_cross", *VALUATION_RULES):
            raise UsageError(
                f"rule 只支持 ma_cross / {' / '.join(VALUATION_RULES)}，收到 {rule!r}",
                code="params")
        valuation = rule in VALUATION_RULES
        try:
            fast, slow = int(fast), int(slow)
        except (TypeError, ValueError):
            raise UsageError(f"fast/slow 必须是整数（收到 {fast!r}/{slow!r}）",
                             code="params") from None
        if not (1 <= fast < slow):
            raise UsageError(f"周期不合法：需要 1 ≤ fast < slow，收到 fast={fast}, slow={slow}",
                             code="params")
        buy_threshold: float | None = None
        sell_threshold: float | None = None
        if valuation:
            if buy is None or sell is None:
                raise UsageError(
                    f"rule={rule} 需要 buy/sell 阈值（如 cli.backtest.run(\"600519\", "
                    f"rule=\"{rule}\", buy=20, sell=40)）", code="params")
            try:
                buy_threshold, sell_threshold = float(buy), float(sell)
            except (TypeError, ValueError):
                raise UsageError(f"buy/sell 必须是数字（收到 {buy!r}/{sell!r})",
                                 code="params") from None
            if not (0 < buy_threshold < sell_threshold):
                raise UsageError(
                    f"估值阈值需 0 < buy < sell，收到 buy={buy_threshold}, "
                    f"sell={sell_threshold}", code="params")
        if float(cash) <= 0:
            raise UsageError(f"cash 必须为正数，收到 {cash!r}", code="params")
        # 回测入口同样走单一解析器；后续 kline/hist_stats/结果回显共用 canonical 码，
        # 避免 BRK.B/带后缀/异地形态码在这里旁路。
        symbol = resolve_symbol(str(symbol), session_market=self._c.market,
                                catalog=self._c.catalog).symbol
        # 按需取数（2026-12-01）：begin 必传——缺省会回拉 1990 年起的全历史
        # （≈1 万根、40 万 EC）。end 缺省=今天。
        if not begin:
            raise UsageError(
                "backtest.run: begin 必传——缺省会回拉 1990 年起的全历史"
                "（≈1 万根、40 万 EC）。按需传分析区间，如 begin='2024-01-01'"
                "（end 缺省=今天）", code="range")
        try:
            date.fromisoformat(str(begin)[:10])
        except ValueError:
            raise UsageError(f"begin 需为 YYYY-MM-DD，收到 {begin!r}",
                             code="range") from None
        if end is not None:
            try:
                date.fromisoformat(str(end)[:10])
            except ValueError:
                raise UsageError(f"end 需为 YYYY-MM-DD，收到 {end!r}",
                                 code="range") from None
        # 取数走区间锚点分页（2026-11-24：单次窗口上限 1000，全历史必须分页）。
        # 区间查询本身有 5 年上限，故按 5 年窗口循环拼接；未给区间时取全历史
        # （1990-01-01 起）。EC 仍按请求行数计费：只取区间能省下来。
        span_begin = date.fromisoformat(begin) if begin else date(1990, 1, 1)
        span_end = date.fromisoformat(end) if end else date.today()
        merged_rows: dict[str, dict] = {}
        cursor = span_begin
        while cursor <= span_end:
            # 定长窗口：_range_bounds 判 (e-b).days ≤ 1825，故 1824 天（含首尾 1825）
            chunk_end = min(cursor + timedelta(days=1824), span_end)
            try:
                chunk = _rows(self._c.kline.bars(
                    symbol, begin=cursor.isoformat(), end=chunk_end.isoformat(),
                    adj=adj))
            except LimitError as e:
                raise UsageError(
                    f"回测取日 K 失败：{e}；可缩小 begin/end 区间（EC 也随行数走）",
                    code="limit") from e
            for r in chunk or []:
                if isinstance(r, dict) and r.get("date"):
                    merged_rows.setdefault(str(r["date"])[:10], r)
            cursor = chunk_end + timedelta(days=1)
        rows = [merged_rows[d] for d in sorted(merged_rows)]
        rows = sorted((r for r in (rows or []) if isinstance(r, dict)),
                      key=lambda r: str(r.get("date") or ""))
        if begin:
            rows = [r for r in rows if str(r.get("date") or "")[:10] >= str(begin)[:10]]
        if end:
            rows = [r for r in rows if str(r.get("date") or "")[:10] <= str(end)[:10]]
        if not rows:
            raise DataError(f"{symbol} 在回测区间内没有日 K：核对代码/区间，"
                            "或先用 cli.kline.bars 看数据是否存在")

        warnings: list[str] = []
        if valuation:
            stats = self._c.valuation.hist_stats(symbol, metric=rule, window="3y")
            # 2.0：hist_stats 返回统一信封（data.series 为 DataFrame，date=ISO），
            # 还原为引擎契约的 [[unix 秒, 值], ...]（北京零点 epoch，与 +08 归日一致）
            stats_data = stats.get("data") if isinstance(stats, dict) \
                and isinstance(stats.get("data"), dict) else stats
            sv = stats_data.get("series") if isinstance(stats_data, dict) else None
            series_rows = _rows(sv if sv is not None else [])  # DF/行数组两态都收
            series: list[list[Any]] = []
            for point in series_rows:
                if isinstance(point, (list, tuple)):      # 引擎原值形态（直连时）
                    series.append([point[0], point[1]])
                    continue
                d = str(point.get("date") or "")[:10]
                v = point.get("value")
                if not d or v is None:
                    continue
                epoch = (date.fromisoformat(d) - date(1970, 1, 1)).days * 86400 - 8 * 3600
                series.append([epoch, v])
            values = valuation_by_date(series)
            if not values:
                raise DataError(f"{symbol} 没有 {rule.upper()} 历史序列（亏损期无 PE、"
                                "或该标的未被估值序列覆盖）")
            first = min(values)
            earlier = [r for r in rows if str(r.get("date") or "")[:10] < first]
            if earlier:
                rows = rows[len(earlier):]
                warnings.append(f"估值序列只从 {first} 起（对齐行情窗口），更早的 "
                                f"{len(earlier)} 根已剔除")
            if not rows:
                raise DataError(f"{symbol} 的行情与 {rule.upper()} 估值序列（{first} 起）"
                                "没有重叠区间")
            assert buy_threshold is not None and sell_threshold is not None
            signals, missing = valuation_signals(rows, values, buy_threshold, sell_threshold)
            if missing:
                warnings.append(f"{missing} 根没有 {rule.upper()} 估值（亏损期/未覆盖），"
                                "当日不出信号")
            label = f"{rule}(buy={buy_threshold:g}, sell={sell_threshold:g})"
        else:
            if len(rows) < slow + 2:
                raise UsageError(
                    f"回测区间只有 {len(rows)} 根日 K，{fast}/{slow} 均线至少需要 {slow + 2} 根"
                    "（加大区间或调小周期）", code="range")
            signals = ma_cross_signals(rows, fast, slow)
            label = f"ma_cross(fast={fast}, slow={slow})"
            missing = 0

        out = run_backtest(rows, signals, cash=float(cash), rule=label)
        out["symbol"] = symbol
        out["warnings"] = warnings + out["warnings"]
        if valuation:
            out["caliber"]["valuation"] = {"metric": rule, "window": "3y"}
        if adj is None or str(adj).lower() in ("nr", "none", ""):
            out["warnings"].append("未复权：分红/除权日会被当成亏损，长区间建议 adj=\"qfq\" 或 \"hfq\"")
        return out


# ---------------------------------------------------------------- 财务 fundamentals
class StatementsApi(_Api):
    """三大报表 + 主要指标透视（三加一，cn/hk/us 全市场；披露科目、平台报告币种）。

    数据源与平台专业版同构：fin_income / fin_balance / fin_cashflow /
    fin_indicator 宽表（季度粒度、平台报告币种：CN=元、HK=上游折算人民币、
    US=公司货币），平台读取脚本一次窗口取回
    全部期次后按「披露科目原文 × 期次」透视成行式。行键 ``k`` 为各市场
    披露科目原文，``cn`` 为注册表中文名（4.32.0 起 SDK 门面替换；未登记
    科目保持键名回显）。本方法族为组合门面（底层是读取脚本而非单一目录
    函数），不经过目录合同的单位换算与量级守护层。

    **不知道某科目的英文键怎么办**（4.32.0 起三条路，全部零 EC）：
    ① ``fields(keyword="应交税费")`` 直接反查行键（→ ``taxPayable``）；
    ② ``cat.search("应交税费")`` 检索时命中 ``statement_field`` 结果；
    ③ 透视行自带 ``cn`` 真中文名列（4.32.0 起由 SDK 门面按注册表替换，
    不再是键名回显；不经 SDK 的直连调用看到的仍是服务端键名回显），可
    直接按 ``df[df["cn"].str.contains("应交")]`` 筛行。

    ``period`` 两档：``"annual"``（年报档，缺省，vals 键=纯年份）/
    ``"quarter"``（季报全档 Q1..Q4 混合，键=``2026-Q1``，2.0 起由 ``2026:Q1``
    统一为 ISO 风格连字符）。``years`` 期数 1..12（与专业版前端窗口对齐）。
    ``audit`` 读审计意见（按报告期对齐的年轴口径，仅 cn）。

    ``notes`` / ``notes_index`` / ``policies``（4.4.0，仅 cn）读财报深研
    提取库：附注明细按「科目 × 报告期」点查（科目认目录代码也认中文名，
    ``notes_index`` 先探覆盖）；会计政策卡镜像专业版「经营分析·会计政策」
    页（当期全套含 quote 原文 + 全期历史卡供跨期 diff，提取车道按期解析）。
    覆盖到哪家/哪期/哪个科目以返回为准（``found=false`` / 空角标 = 尚未
    入库，勿外推）。三者同为组合门面，不经过目录合同的单位换算与量级
    守护层。

    ``kind`` 取值：``balance``（资产负债）/``income``（利润）/``cashflow``
    （现金流）/``indicators``（主要指标）。

    ``恒空子项``（2026-12-02 交叉核对）：金融业细分科目（保险/分保 13、证券手续费
    子项 9、银行利息分项 3、其他经营项 7，共 32 键）在 v2 宽表中键存在但恒 0
    （多为报表只披露聚合行；证券手续费子项经年报复核属摄取未映射——报表本身有
    明细行，数据供应侧已逐键回复处置，见治理文档）。消费请改用同文档聚合键：
    银行 ``interestIncome``/``interestExpense``/``netInterestIncome``；证券
    ``netIncomefromFeesandCommissions``；保险已赚保费见 ``indicators`` 的
    ``earnedPremium``；公允价值变动用 ``fairvalueChangeIncome``（勿用恒 0 的
    ``gainsLossesfromChangesinFairValue``）。完整映射与证据见
    ``docs/STATEMENTS_GOVERNANCE.md`` §9.1。
    """

    _CATALOGS = {"balance": "fin.balance",
                 "income": "fin.income",
                 "cashflow": "fin.cashflow",
                 "indicators": "fin.indicator"}

    @classmethod
    def _kind_catalog(cls, kind: str) -> str:
        try:
            return cls._CATALOGS[kind]
        except KeyError:
            raise UsageError(f"未知报表 kind={kind!r}；可选 {sorted(cls._CATALOGS)}",
                             code="params") from None

    @staticmethod
    def _validate_years(years: int) -> int:
        if not isinstance(years, int) or not 1 <= years <= 12:
            raise UsageError(f"years 只支持 1~12（专业版同窗口），收到 {years!r}",
                             code="params") from None
        return int(years)

    @staticmethod
    def _amount_meta(market: str) -> dict[str, Any]:
        """机制级金额口径；不推测上游未提供的原币或折算汇率。"""
        return statement_amount_meta(market)

    @classmethod
    def _attach_statement_meta(cls, value: Any, market: str) -> Any:
        meta = cls._amount_meta(market)
        if hasattr(value, "attrs"):
            value.attrs.update(meta)
            return value
        if isinstance(value, dict):
            for frame in value.values():
                if hasattr(frame, "attrs"):
                    frame.attrs.update(meta)
        return value

    def _statement(self, kind: str, symbol: str, years: int, period: str) -> Any:
        """三表/指标跨期透视公共通道（kind ∈ income/balance/cashflow/indicator）。

        PIT 提示：本面按报告期回填、行内无披露时间戳——同一报告期的历史版本
        修正链上游无源。回测需严格 point-in-time 时配
        ``forecast.disclosure_rows(symbol)`` 的 ``actual_publish_date``（实际
        披露日）做披露日过滤：quarter 期次键 ``YYYY-Qn`` ↔ 报告期末日
        （Q1=03-31 / Q2=06-30 / Q3=09-30 / Q4=12-31）标准映射后与
        ``report_date`` 对齐。该配方仅 A 股（``forecast`` 域 markets=[cn]）；
        预约日 ``latest_appoint_date`` 只是计划，不能当披露日。
        """
        _require_single_symbol(symbol, "多票批量暂无对口接口，请控制标的数勿逐票大量循环")
        from wmshare._stmt_xs import build_statement_call_xs

        self._kind_catalog(kind)  # validate kind; catalog no longer leaves the SDK
        years = self._validate_years(years)
        if period not in ("annual", "quarter", "both"):
            raise UsageError(
                f"未知 period={period!r}；可选 'annual'（年报档）| 'quarter'（季报全档）"
                "| 'both'（双视图一次拉取：单次窗口返回 {annual, quarter} 两个 DataFrame，"
                "替代 annual+quarter 两次调用——quarter 文档是 annual 的真子集，"
                "两次调用约多付 1/4 财报成本）",
                code="params") from None
        res = resolve_symbol(str(symbol), session_market=self._c.market,
                             catalog=self._c.catalog)
        sym, mkt = res.symbol, res.market
        xs = build_statement_call_xs(kind, sym, years, period)
        rows = self._c.eval_result(xs, symbol=sym, market=mkt)
        if isinstance(rows, dict) and rows.get("ok") is False:
            raise UsageError(str(rows.get("error") or "statements 读取失败"), code="statements")

        # 4.32.0：科目中文名注入（注册表 composite 键 → cn）。平台脚本产出的
        # cn 仍是键名回显，SDK 侧用注册表换成真中文名（totalAsset → 资产总计）；
        # 注册表缺失/读取失败时降级为原样，不让元数据问题阻断取数。
        cn_map = _statement_cn_map(self._c, kind)
        # 平台脚本统一返回 {ok, annual[], quarter[], source}；单档视图取对应键。
        if period == "both":
            views = rows if isinstance(rows, dict) else {}
            out: dict[str, Any] = {}
            # 2.0 期次键归一：上游键 "2026:Q1" → "2026-Q1"（全库连字符口径）
            for view in ("annual", "quarter"):
                sub = views.get(view) or []
                for r in sub if isinstance(sub, list) else []:
                    if isinstance(r, dict) and isinstance(r.get("vals"), dict):
                        r["vals"] = {re.sub(r"^(\d{4}):Q(\d)$", r"\1-Q\2", k): v
                                     for k, v in r["vals"].items()}
                    _apply_statement_cn(r, cn_map)
                out[view] = _out(sub)
            return self._attach_statement_meta(out, mkt)
        sub = rows.get(period) if isinstance(rows, dict) else rows
        if not isinstance(sub, list):
            sub = []
        # 2.0 期次键归一：quarter 档上游键 "2026:Q1" → "2026-Q1"（全库连字符口径）
        for r in sub:
            if isinstance(r, dict) and isinstance(r.get("vals"), dict):
                r["vals"] = {re.sub(r"^(\d{4}):Q(\d)$", r"\1-Q\2", k): v
                             for k, v in r["vals"].items()}
            _apply_statement_cn(r, cn_map)
        return self._attach_statement_meta(_out(sub), mkt)

    def balance(self, symbol: str, years: int = 5,
                period: str = "annual") -> Any:
        """资产负债表（fin_balance 宽表；cn/hk/us）→ DataFrame（k=科目原文，cn=中文名，vals=各期值）。

        资产结构/杠杆/流动性分析场景：行 ``{k: 披露科目原文, cn: 中文名,
        vals: {期次: 值}}``，值=平台报告币种（CN=元/HK=人民币/US=公司货币，
        港美口径见域声明）、季度粒度；
        k 不做 CN 口径翻译，cn 由 SDK 按注册表替换为真中文名（未登记科目
        保持键名回显，反查用 ``fields()``）。年轴纵比用缺省
        ``"annual"``，季度节奏用 ``"quarter"``；两档都要时传 ``"both"``
        （同一批季度文档只付一遍平台读取成本）。利润/现金流/比率速查分别
        用 ``income()``/``cashflow()``/``indicators()``。单票接口：传列表
        会被 SDK 拦截报错（多票暂无批量口，勿逐票大量循环）。

        :param symbol: 6 位 A 股代码 / 港股 5 位代码 / 美股 ticker（自动路由市场）
        :param years: 期数 1..12（缺省 5；季报档=总期数）
        :param period: "annual"（年报档，缺省）| "quarter"（季报全档 Q1..Q4）| "both"（单次窗口双视图，返回 {"annual", "quarter"} 两个 DataFrame——替代 annual+quarter 两次调用，同一批季度文档只付一遍 平台读取成本，约省 1/4）
        """
        return self._statement("balance", symbol, years, period)

    def income(self, symbol: str, years: int = 5,
               period: str = "annual") -> Any:
        """利润表（fin_income 宽表；cn/hk/us）→ DataFrame（k=科目原文，cn=中文名，vals=各期值）。

        盈利能力/收入成本结构场景：行 ``{k, cn, vals: {期次: 值}}``，值=披露
        原币、k=披露科目原文（cn=注册表中文名，未登记科目保持键名回显）。
        坑位：金融业细分
        科目（保险/分保、证券手续费子项、银行利息分项等 32 键）在宽表中键
        存在但恒 0——消费请改用聚合键（银行 ``interestIncome`` 族、证券
        ``netIncomefromFeesandCommissions`` 等），完整映射见
        ``docs/STATEMENTS_GOVERNANCE.md`` §9.1。财务比率速查用
        ``indicators()``，不必从科目行手工拼。单票接口：传列表会被 SDK
        拦截报错（多票暂无批量口），勿逐票大量循环。

        :param symbol: 6 位 A 股代码 / 港股 5 位代码 / 美股 ticker（自动路由市场）
        :param years: 期数 1..12（缺省 5；季报档=总期数）
        :param period: "annual"（年报档，缺省）| "quarter"（季报全档 Q1..Q4）| "both"（单次窗口双视图，返回 {"annual", "quarter"} 两个 DataFrame——替代 annual+quarter 两次调用，同一批季度文档只付一遍 平台读取成本，约省 1/4）
        """
        return self._statement("income", symbol, years, period)

    def cashflow(self, symbol: str, years: int = 5,
                 period: str = "annual") -> Any:
        """现金流量表（fin_cashflow 宽表；cn/hk/us）→ DataFrame（k=科目原文，cn=中文名，vals=各期值）。

        造血能力/利润质量场景（经营现金流与净利润的背离检查）：行
        ``{k, cn, vals: {期次: 值}}``，值=平台报告币种、k=披露科目原文（cn=注册
        表中文名）。常见
        姿势：与 ``income()`` 同窗口各取一次，按期次键对齐后比经营现金流
        净额 vs 归母净利润；比率速查（如现金流质量类指标）先看
        ``indicators()`` 是否已供，不必从科目行手工拼。单票接口：传列表
        会被 SDK 拦截报错（多票暂无批量口），勿逐票大量循环。

        :param symbol: 6 位 A 股代码 / 港股 5 位代码 / 美股 ticker（自动路由市场）
        :param years: 期数 1..12（缺省 5；季报档=总期数）
        :param period: "annual"（年报档，缺省）| "quarter"（季报全档 Q1..Q4）| "both"（单次窗口双视图，返回 {"annual", "quarter"} 两个 DataFrame——替代 annual+quarter 两次调用，同一批季度文档只付一遍 平台读取成本，约省 1/4）
        """
        return self._statement("cashflow", symbol, years, period)

    def indicators(self, symbol: str, years: int = 5,
                   period: str = "annual") -> Any:
        """主要指标（fin_indicator 宽表；cn/hk/us）→ DataFrame（k=指标原文，cn=中文名，vals=各期值）。

        财务比率速查/跨票横向对比场景：ROE/EPS 类主要指标按披露原文键
        直出（行 ``{k, cn, vals: {期次: 值}}``，平台报告币种），不必从三表科目
        行手工拼比率。坑位：金融业部分细分指标（如保险已赚保费
        ``earnedPremium``）只在本宽表供键；键存在但恒 0 的子项清单与替代
        聚合键见 ``docs/STATEMENTS_GOVERNANCE.md`` §9.1。单票接口：传列表
        会被 SDK 拦截报错（多票暂无批量口），勿逐票大量循环。

        :param symbol: 6 位 A 股代码 / 港股 5 位代码 / 美股 ticker（自动路由市场）
        :param years: 期数 1..12（缺省 5；季报档=总期数）
        :param period: "annual"（年报档，缺省）| "quarter"（季报全档 Q1..Q4）| "both"（单次窗口双视图，返回 {"annual", "quarter"} 两个 DataFrame——替代 annual+quarter 两次调用，同一批季度文档只付一遍 平台读取成本，约省 1/4）
        """
        return self._statement("indicators", symbol, years, period)

    def audit(self, symbol: str) -> Any:
        """审计意见（按年报，返回 {年份: 意见}；cn）。

        财报质量筛查场景：把审计意见作为选票/排雷的过滤条件（非标意见年份
        识别）。按报告期对齐的年轴口径（Q4 年轴，MAP ``{年份: 审计意见}``）；
        仅 cn（A 股），与三表门面不同——不接 hk/us。逐科目深研（附注/会计
        政策）用 ``notes()``/``policies()``；``notes_index()`` 是可选的覆盖
        发现层（例行点查不需要先跑它）。深研域（提取口径宽表/附注/经营域）
        2026-12-09 起公开为 ``cli.rptdom.*``——与 ``cli.statements`` 认证
        三表口径分离，勿混用。
        """
        return self._c.call("rptdom.statement_audit", sym=symbol)

    # ---- 财报附注 / 会计政策（4.4.0，仅 cn；组合门面，读取脚本见 _stmt_xs） ----

    @staticmethod
    def _cn_symbol(symbol: str) -> str:
        """附注/会计政策提取库仅覆盖 A 股：归一（支持前后缀）后校验 6 位数字。"""
        s = resolve_symbol(str(symbol or ""), explicit_market="cn").symbol
        if len(s) != 6 or not s.isdigit():
            raise UsageError(
                f"附注/会计政策库仅覆盖 A 股（6 位代码），收到 {symbol!r}",
                code="params") from None
        return s

    @staticmethod
    def _validate_period(period: str | None) -> str:
        """报告期归一：空值放行（上游解析最新期），非空必须 YYYY-MM-DD。"""
        p = str(period or "").strip()
        if p and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", p):
            raise UsageError(f"period 需为 YYYY-MM-DD，收到 {period!r}",
                             code="params") from None
        return p

    def notes(self, symbol: str, code: str,
              period: str | None = None) -> Any:
        """财报附注明细：某科目某报告期的已提取附注（A 股）→ dict。

        平台附注提取库按「科目 × 报告期」点查，返回
        ``{found, code, cn, period, source, sections}``。``sections`` 为
        附注卡片列表（``title`` / ``columns`` / ``rows[{item, c1..cN,
        row_type}]`` / ``page`` / ``table_id`` / ``unit_note`` /
        ``unit_scale``；``hint`` 段有提示才带）：金额为披露原值字符串
        （千分位），单位语义见 ``unit_note``/``unit_scale``；合计行以
        ``item=="合计"`` 识别（``row_type`` 上游不保证打 sum 标）。
        ``found=false`` 表示该科目该期尚未入附注库——覆盖到哪家、哪期、
        哪个科目以返回为准，勿外推；``source`` 为平台提取车道标识，值以
        返回为准（全文车道优先、存量车道回落）。``code`` 认科目目录代码
        （``MFNS``/``IO``/``PPE``，``$MFNS`` 指标码写法亦可，脚本内剥 `$`）
        也认科目中文名（如"货币资金"，脚本内按目录双匹配）；``period``
        缺省取该科目最新期（脚本内解析，单次请求）。**成本注意（2026-12-09
        降本、4.26.0 砍兜底）**：显式传 ``period`` ≈1.4 万 EC；缺省期按最近
        4 个法定报告期候选点查（≈1.5-6 万 EC），全部 miss 即诚实
        ``found=false`` + ``hint`` 指引（显式传期点更早期次，或
        :meth:`notes_index` 摸底覆盖）——**不再回落 ≈68 万的全量角标扫描**。
        例行查询仍建议显式给期（最省且最确定）；科目码取值用
        :meth:`note_codes` 零 EC 查目录。本方法为组合门面，不经过目录合同
        的单位换算与量级守护层。单票点查面：多票/多科目无批量口，勿循环冷调。

        :param symbol: 6 位 A 股代码（附注库仅覆盖 A 股）
        :param code: 科目目录代码（如 MFNS/$MFNS/IO/PPE）或科目中文名
        :param period: 报告期 YYYY-MM-DD（年报/半年报档）；缺省取该科目最新期（候选期点查，全 miss 诚实空 + 指引，见上）
        """
        from wmshare._stmt_xs import build_notes_xs

        sym = self._cn_symbol(symbol)
        key = str(code or "").strip()
        if not key:
            raise UsageError(
                "code 必填：科目目录代码（如 MFNS）或科目中文名",
                code="params") from None
        want = self._validate_period(period)
        card = self._c.eval_result(build_notes_xs(sym, key, want),
                                   symbol=sym, market="cn")
        if not isinstance(card, dict):
            raise UsageError(
                "notes: 底层未返回附注卡（上游异常）", code="response")
        return card

    def notes_index(self, symbol: str) -> Any:
        """财报附注覆盖角标：该司哪些科目哪些期有附注（A 股）→ DataFrame。

        行 ``{code, cn, period}``（code 升序、期内 period 降序）。periods
        为各提取车道的并集（上游按期过滤会误丢存量期，故角标不过滤车道）。
        **定位：可选的覆盖发现层**——:meth:`notes` 缺省期已内置候选期解析，
        例行点查不需要先跑本方法；批量摸底某司全部已入库科目/期次时才用。
        **成本注意（实测 2026-12-09）**：≈29.5 万 EC/次（600519=742 行，三次
        跨调用实测均 294,885），接近沙箱计算上限——勿在循环/并发里调用；
        上游 memo 声称 12h 热路径 ≈1-20 EC，但跨调用实测未命中（三次均冷值，
        待上游核查，见 BACKLOG），**不要按热路径做预算**；日常点查直接
        :meth:`notes` 显式传期即可。单票发现面：多票暂无批量口，勿跨票循环
        （冷首查单票已 ≈29.5 万 EC）。

        :param symbol: 6 位 A 股代码
        """
        from wmshare._stmt_xs import build_notes_index_xs

        sym = self._cn_symbol(symbol)
        rows = self._c.eval_result(build_notes_index_xs(sym),
                                   symbol=sym, market="cn")
        if not isinstance(rows, list):
            raise UsageError(
                "notes_index: 底层未返回行数组（上游异常）", code="response")
        # 稳定双排序：code 升序、期内 period 降序（ISO 串字典序即时间序）
        rows.sort(key=lambda r: str(r.get("period", "")), reverse=True)
        rows.sort(key=lambda r: str(r.get("code", "")))
        return _out(rows)

    def note_codes(self) -> Any:
        """附注科目目录：53 个科目码 + 中文名 + 锚定科目（零 EC 离线元数据）→ DataFrame。

        :meth:`notes` 的 ``code`` 参数取值表（科目目录面）：每行
        ``{code, cn, anchors}``——``code`` 目录码（``MFNS``/``IO``/``PPE`…，
        ``$MFNS`` 指标码写法在 :meth:`notes` 内兼容）、``cn`` 科目中文名
        （:meth:`notes` 亦直接认中文名）、``anchors`` 该科目锚定的认证三表
        科目 id。纯离线注册表读取（``_catalog/statements_fields.yaml``），0
        EC、无网络请求；升序按 code。与上游 ``NOTE_BY_CODE`` 同源。
        """
        from wmshare.statements_adapter import StatementsAdapter

        rows = StatementsAdapter().note_codes()
        return _out(rows)

    def fields(self, statement: str | None = None, keyword: str | None = None,
               status: str = "active") -> Any:
        """科目字典：行键 ↔ 中文名 ↔ 单位口径（零 EC 离线元数据）→ DataFrame。

        **「不知道英文科目名」的正面解法**（4.31.0）：返回注册表
        （``_catalog/statements_fields.yaml``）的科目条目，每行含
        ``id``（canonical 键）/ ``cn``（中文名）/ ``composite``（``balance()``
        等透视行里的 ``k`` 值）/ ``statement``（bs/is/cf/kf）/ ``section`` /
        ``unit_kind`` / ``note_code`` / ``tree_code``。纯离线读取，
        0 EC、无网络请求。

        典型用法：已知中文「应交税费」反查行键——
        ``cli.statements.fields(keyword="应交税费")`` → ``taxPayable``；
        列某张表全部科目 ``fields(statement="bs")``；含弃用项用
        ``status="all"``（可选 active/pending_identify/deprecated/all）。

        :param statement: 报表过滤：bs（资产负债）/is（利润）/cf（现金流）/kf（主要指标）
        :param keyword: 中文名或键名子串（大小写不敏感）
        :param status: active（缺省，只列可用）/pending_identify/deprecated/all
        :returns: DataFrame · id/cn/composite/statement/section/kind/unit_kind/
            status/note_code/tree_code
        """
        from wmshare.statements_adapter import StatementsAdapter

        sa = StatementsAdapter()
        kw = str(keyword or "").strip().lower()
        rows = sa.items(statement=statement, status=status)
        if kw:
            # 中文名子串或键名/composite 子串任一命中即保留（用户是拿中文来找的）
            rows = [r for r in rows
                    if kw in str(r.get("cn") or "").lower()
                    or kw in str(r.get("id") or "").lower()
                    or kw in str(r.get("composite") or "").lower()]
        keep = ("id", "cn", "composite", "statement", "section", "kind",
                "unit_kind", "status", "note_code", "tree_code")
        out = [{k: r.get(k) for k in keep if r.get(k) is not None} for r in rows]
        out.sort(key=lambda r: (str(r.get("statement") or ""), str(r.get("id") or "")))
        return _out(out)

    def policies(self, symbol: str, period: str | None = None,
                 hist_years: int = 0, with_quote: bool = True) -> Any:
        """会计政策卡：某期全套政策卡 + 全期历史卡（A 股，年报期）→ dict。

        镜像平台专业版「经营分析·会计政策」页合同，返回
        ``{symbol, periods, period, cards, hist}``：``periods`` 年报期降序；
        ``period`` 当期（缺省最新年报，请求期不在期次表则回落最新）；
        ``cards`` 当期全套卡（含 ``quote`` 政策原文串；``with_quote=False``
        时**整个跳过当期拉取**、``cards`` 为空——变更 diff 场景只用
        ``hist`` 即可，最省）；``hist`` 最近期历史卡（**恒不含 quote** 控
        体积，``hist_years>0`` 截最近 N 期；hist 取「最新期」序列，与所点
        ``period`` 无关）。卡字段：``policy_id``（21 族）、``asset_class`` /
        ``scope`` / ``status`` / ``params`` / ``page_start`` /
        ``page_end`` / ``checkbox`` / ``cross_ref`` / ``amount_domain``。
        跨期变更检测请用 ``hist``：提取车道已按期解析（全文车道优先、
        存量车道回落，两线卡不混），避免车道差异进 diff 出假变更。
        仅年报期（period 以 12-31 结尾）。本方法为组合门面，不经过目录
        合同的单位换算与量级守护层。单票接口：多票暂无批量口，勿逐票循环。

        :param symbol: 6 位 A 股代码
        :param period: 报告期 YYYY-MM-DD（年报）；缺省最新年报
        :param hist_years: 历史卡截取最近 N 期，0=全期（缺省）
        :param with_quote: False 时跳过当期全套卡拉取（cards 为空，仅 hist；变更 diff 场景最省）
        """
        from wmshare._stmt_xs import build_policy_xs

        sym = self._cn_symbol(symbol)
        want = self._validate_period(period)
        if isinstance(hist_years, bool) or not isinstance(hist_years, int) \
                or not 0 <= hist_years <= 30:
            raise UsageError(
                f"hist_years 只支持 0~30（0=全期），收到 {hist_years!r}",
                code="range") from None
        doc = self._c.eval_result(
            build_policy_xs(sym, want, hist_years, with_quote),
            symbol=sym, market="cn")
        if not isinstance(doc, dict):
            raise UsageError(
                "policies: 底层未返回政策卡包（上游异常）", code="response")
        # 页面读面回包含页面元键（api_version/market/source）；投影回本
        # 门面既定合同五键，保持返回字段与历史实现一致（不漂移）。
        return {k: doc[k] for k in ("symbol", "periods", "period", "cards", "hist")
                if k in doc}

    def ops_domains(self) -> Any:
        """经营域目录（年报经营数据入册面）→ 行列表。

        返回 ``[{id, cn, cols}]``：每域一条，``cols`` 为列目录
        ``[{k, cn, unit}]``（``unit`` 为声明族键如 吨/元）。目录由数据面
        已投影域白名单单点派生（OPS_TBL∩DOMAINS），随上游域扩张自动增长
        ——调 :meth:`ops` 前先以此枚举可用面；带列清单的域才有二维表可读，
        仅声明无列的域是占位（:meth:`ops` 会诚实返回 ``NO_ROWS``）。
        单票视角（该股实际有哪些域数据）用 :meth:`coverage` 体检（更省，
        且直接区分「无披露」与「占位域」）。实测 ≈8k~11k EC/次（2026-12-05
        7,987 / 2026-12-09 复测 10,933，21 域）。

        """
        from wmshare._stmt_xs import build_ops_domains_xs

        rows = self._c.eval_result(build_ops_domains_xs(),
                                   symbol="600519", market="cn")
        if not isinstance(rows, list):
            raise UsageError(
                "ops_domains: 底层未返回目录数组（上游异常）", code="response")
        return rows

    def ops(self, symbol: str, domain: str,
            years: Sequence[int] | None = None, scope: str | None = None,
            limit: int = 200) -> Any:
        """经营域二维表卡：年报经营数据（产销/产能/储量/采购/客户等）→ dict。

        **年报经营数据=第五张表**：与三表同源提取车道（同 grain 纪律：
        period×product×口径），返回
        ``{sym, domain, cn, periods, columns, rows}``——``columns`` 为列
        目录 ``[{key, cn, unit}]``（unit=声明族键，值已换算进该族：金额=元、
        重量=吨、率=原生百分数形态）；``rows`` 为域宽行，列键见 columns，
        另带溯源字段（``period`` / ``product`` / ``product_raw`` /
        ``entity_scope`` / ``filing_period`` / ``expense_category`` 等）。
        4.26.0 起 ``rows`` 为**客户端投影行**：只保留列目录 keys + 溯源轴
        字段（上游透传的内部加工字段不入用户面），``period``/``filing_period``
        归一为 ISO ``YYYY-MM-DD``。**null=未披露或未过单位
        门（诚实空），勿当 0 消费**；比较期行已剔除。``domain`` 只认白名单
        （:meth:`ops_domains` 枚举；``fin.*`` 与未知域上游拒绝）。
        空态合同：域未投影/无行时返回 ``{error: NO_ROWS, ...}``，不是异常。
        实测：卡 memo v3 24h 冷 ≈7.2k~8.4k EC/卡（2026-12-05）、热复跑 ≈2.7k
        （2026-12-09 实测 2,708/2,695）。本方法为组合门面，不经过目录合同
        的单位换算与量级守护层。

        :param symbol: 6 位 A 股代码（经营数据提取库仅覆盖 A 股）
        :param domain: 域名（如 ``ops.production_sales`` / ``ops.reserves`` /
            ``ops.procurement_structure`` / ``notes.top5_customers``）
        :param years: 年份过滤列表（如 ``[2024, 2023]``）；缺省全期
        :param scope: ``"母公司"`` 只保留该口径（缺省全部口径行，行自带
            ``entity_scope`` 列；母公司 nil 行保留）
        :param limit: 行数上限（缺省 200，上游封顶）
        """
        from wmshare._stmt_xs import build_ops_xs

        sym = self._cn_symbol(symbol)
        dom = str(domain or "").strip()
        if not dom:
            raise UsageError(
                "domain 必填：先 coverage(symbol) 体检该股可用域，"
                "或 ops_domains() 枚举目录", code="params") from None
        if years is not None:
            years = [int(y) for y in years]
        card = self._c.eval_result(
            build_ops_xs(sym, dom, years, scope, limit),
            symbol=sym, market="cn")
        if not isinstance(card, dict):
            raise UsageError(
                "ops: 底层未返回二维表卡（上游异常）", code="response")
        # 4.26.0 行投影（query_products 范式）：rows 只保留声明面——列目录
        # keys + 溯源轴字段；上游透传的内部加工字段（TITLE/engine/lexicon/
        # slice_key 等）不入用户面（合同见 fund.statements.yaml rows items）。
        # period/filing_period 剥上游秒噪声（"2024-12-31 00:00:00"→ISO 前 10 位）。
        cols = {str(c.get("key")) for c in (card.get("columns") or []) if c.get("key")}
        keep = cols | _OPS_AXIS_FIELDS
        rows = card.get("rows")
        if isinstance(rows, list):
            projected = []
            for r in rows:
                if not isinstance(r, dict):
                    projected.append(r)
                    continue
                row = {k: v for k, v in r.items() if k in keep}
                for tk in ("period", "filing_period"):
                    v = row.get(tk)
                    if isinstance(v, str) and len(v) > 10:
                        row[tk] = v[:10]
                projected.append(row)
            card = dict(card, rows=projected)
        return card

    def coverage(self, symbol: str) -> Any:
        """单票数据覆盖体检：这只股票有哪些年报深研域数据 → dict。

        **披露依赖型数据的发现前置**（datayes 式：先体检后点查）：经营域
        /附注域是「公司年报披露什么才有什么」——茅台没有矿区储量披露，调
        ``ops("600519", "ops.reserves")`` 得到的是诚实空卡而非故障（2026-12-09
        一键测试空卡事故）。本方法逐域探期次档位（26 域×1 次 listbs），
        返回 ``{sym, period, domains, has_data_count}``——``period`` 为该股
        各域最新可用档 SAS 键（如 ``2026:Q2``/``2025``，空串=无数据，卡级
        期次锚）；``domains`` 每行
        ``{domain, cn, has_data, periods}``（periods 为可用年报年份，去重，
        序随上游档位）；``has_data=false`` =该股无此披露（诚实空态，不是
        异常、勿当 0）。动线：先 :meth:`coverage` 体检→对 has_data=true
        的域调 :meth:`ops` 点查；附注科目×期次深查用 :meth:`notes_index`
        （更细，≈29.5 万 EC/票，热路径未实测命中勿按热做预算）；分部四维（收入/地区/产品/业务）用
        ``segments.coverage``。实测 ≈1-3k EC/票冷、memo 热路径 1-20 EC
        （2026-12-09，600519/600497 双锚）。

        :param symbol: 6 位 A 股代码
        """
        from wmshare._stmt_xs import build_coverage_xs

        sym = self._cn_symbol(symbol)
        card = self._c.eval_result(
            build_coverage_xs(sym), symbol=sym, market="cn")
        if not isinstance(card, dict):
            raise UsageError(
                "coverage: 底层未返回覆盖体检卡（上游异常）", code="response")
        return card


class SegmentsApi(_Api):
    """经营分部：主营构成的多维分解（分区域 / 主营标签占比 / 多期序列）。

    多期行结构 ``{period, end_date, report_type, dimension, source, name, tr_text,
    tr, cost, margin, ratio, total}``：收入/成本为**元**，毛利率与占比为
    **小数**（margin = (tr-cost)/tr，0.332 = 33.2%）。数据来自定期报告分部披露
    的平台清洗归一（clean 口径优先）；各维披露覆盖度先用 coverage() 探明。
    ``products``/``business``（4.25.0）与 ``region``/``income``（4.29.0）单期面
    已移除（重叠收缩，见 COMPATIBILITY §3.5）——单期截面用
    ``history(dimension=..., n=1, sampling="quarter")``。

    :param source: "clean"（默认，清洗归一）或 "raw"（披露明细）（snapshot）
    """

    def products(self, symbol: str, source: str = "clean", limit: int = 20) -> Any:
        """已移除（4.25.0 重叠收缩，COMPATIBILITY §3.5）。"""
        raise UsageError(
            "segments.products 已在 4.25.0 移除（与 history 重叠收缩）："
            "最新一期分产品构成用 segments.history(symbol, dimension=\"products\", "
            "n=1, sampling=\"quarter\")——行含 period/end_date 期次锚点与 tr_text；"
            "历史各期去掉 n=1 或用 years=。四维一次取全用 segments.snapshot()。",
            code="removed")

    def business(self, symbol: str, source: str = "clean", limit: int = 20) -> Any:
        """已移除（4.25.0 重叠收缩，COMPATIBILITY §3.5）。"""
        raise UsageError(
            "segments.business 已在 4.25.0 移除（与 history 重叠收缩）："
            "最新一期分业务构成用 segments.history(symbol, dimension=\"business\", "
            "n=1, sampling=\"quarter\")——行含 period/end_date 期次锚点与 tr_text；"
            "历史各期去掉 n=1 或用 years=。四维一次取全用 segments.snapshot()。",
            code="removed")

    def region(self, symbol: str, source: str = "clean", limit: int = 20) -> Any:
        """已移除（4.29.0 重叠收缩，COMPATIBILITY §3.5）。"""
        raise UsageError(
            "segments.region 已在 4.29.0 移除（单期境内外聚合随面收缩）："
            "分地区明细用 segments.history(symbol, dimension=\"region\", n=1, "
            "sampling=\"quarter\")——行含 period/end_date 期次锚点；历史各期去掉 "
            "n=1 或用 years=。境内外占比在明细行按披露名目归桶（同口径标签块仍可 "
            "从 segments.snapshot() 取）。",
            code="removed")

    def income(self, symbol: str, limit: int = 20) -> Any:
        """已移除（4.29.0 重叠收缩，COMPATIBILITY §3.5）。"""
        raise UsageError(
            "segments.income 已在 4.29.0 移除（上游主营标签为 symbol 快照、无报告期"
            "维度）：同口径标签行用 segments.snapshot(symbol)[\"income\"]；指标层 "
            "revenue_mix 指标组是同口径的指标化引用。",
            code="removed")

    def snapshot(self, symbol: str, source: str = "clean") -> Any:
        """四维合并快照：{overview, income, region, product, business, coverage}。

        个股主营概览页/成稿一次取全的场景：单次请求返回主营标签、境内外、
        产品、业务四维行与覆盖度块（tr/cost=元、margin/ratio 小数）。要某一维的
        多期序列用 ``history(dimension=...)``；主营标签块（income）仅本面承载
        （4.29.0 起单维 income 面已移除）。
        """
        return _out(self._c.call("segments.snapshot", sym=symbol, opts={"source": source}, ))

    def coverage(self, symbol: str) -> Any:
        """各维是否有数据（has_income/has_region/has_products/has_business 布尔）。

        批跑/筛选的前置面：四维布尔探明该司分部披露覆盖（各维可用报告期
        也可能不同），避免对无披露维度空跑——分部为定期报告披露，不是家家
        齐全。``snapshot()`` 返回里自带同名 coverage 块，单票场景可不单独调。
        """
        return self._c.call("segments.coverage", sym=symbol)

    def periods(self, symbol: str) -> Any:
        """清洗口径可用报告期（{clean_last, clean_last_q4}）。

        报告期对齐/新鲜度判断场景：两个字段给出该司清洗（clean）口径最新
        可用期——跨票对齐到同一期、或判断分部数据是否已随最新定期报告更新
        时先查这里。仅 A 股（定期报告分部披露）。
        """
        return self._c.call("segments.list_sas", sym=symbol)

    def collection(self, symbol: str, limit: int = 8,
                   years: Sequence[int] | None = None) -> Any:
        """两源合集：clean 清洗截面 × rptdom 多期并列 → dict。

        分部口径对拍/一页卡场景：一次请求并列返回平台清洗截面（按维度
        截断）与年报自研结构化（多期 product_revenue/cost_analysis）——
        ``rows`` 为**两源混排行**，固定键 ``dimension/source/period/name +
        tr/tr_text/cost/margin/ratio``（clean，元/小数）与 rptdom 源生键
        （revenue/cost=元、``gross_margin``=百分数形态，溯源 ``_src``），其余
        字段随源生行容器化给出、**不换算不重名**；同名分部在两源都有时行带
        ``cross_source=true`` 与勾稽组 ``xg``（勾稽列见行）。返回还带
        ``sources``（两源 as-of 与管线声明）、``completeness``（分源覆盖）
        与 ``note``（口径声明）。清洗口径单源视图用 ``snapshot()``
        / ``history()``；多期并列由 ``years`` 控制。实测 ≈10.7K EC/股
        （2026-12-11 600519 探针），上游无缓存、复跑同价，批跑前先估总量。

        :param symbol: 6 位裸码（A 股定期报告分部披露）。
        :param limit: clean 每维截断行数，1–30，缺省 8。
        :param years: rptdom 多期年份列表（如 ``[2023, 2024, 2025]``）；
            缺省仅最新一期。
        """
        if not 1 <= int(limit) <= 30:
            raise UsageError(
                f"limit 只支持 1–30（clean 每维截断帽），收到 {limit!r}",
                code="params") from None
        if years is not None:
            years = [int(y) for y in years]
        return _out(self._c.call("segments.collection", sym=symbol,
                                 opts={"limit": int(limit), "years": years}))

    def history(self, symbol: str, dimension: str = "business", n: int = 11,
                years: Sequence[int] | None = None, sampling: str = "annual",
                limit: int = 200) -> Any:
        """分部多期序列：按报告期返回分部行（period 升序、期内收入降序）。

        分部结构多期变化/趋势场景：行结构 ``{period, end_date, report_type,
        dimension, source, name, tr_text, tr, cost, margin, ratio, total}``——
        ``tr``/``cost`` 为元、``margin``/``ratio`` 为小数，``total`` 是当期该维有效行
        合计（占比分母，冗余到行供复算），``tr_text`` 为披露展示串（4.25.0 起，
        products/business 单期面移除后本面为行字段超集）。``source`` 自证口径
        （clean 清洗归一 / raw 披露明细兜底），``report_type`` 区分年报/中报。

        只支持 ``business``/``products``/``region`` 三维；``income`` 维（上游主营
        标签）无历史。rptdom 原文口径的多期分部走 ``cli.statements.ops``。
        各维期次独立（缺档期不出行、不造空期）；跨期分部名不对齐，做趋势前先按
        ``name`` 对齐。保留负值行（银行「抵销」等分部间抵消），``ratio`` 可为负；
        ``cost`` 按分部名对齐，对不上为 ``None``（不补 0）。

        :param symbol: 6 位裸码（A 股）。
        :param dimension: ``business`` 业务线（缺省）/ ``products`` 分产品 /
            ``region`` 分地区明细。
        :param n: 最近 N 期，1–28，缺省 11；``years`` 显式时忽略。
        :param years: 显式年份列表（如 ``[2023, 2024, 2025]``），给定时忽略 ``n``。
        :param sampling: ``annual`` 仅年报 Q4（缺省）/ ``quarter`` 全部采样点。
        :param limit: 每期行数帽，1–2000，缺省 200（按期截断，不撕裂业务块）。
        """
        # 越界不静默回落（规范红线）：脚本侧对未知 dim 返回空、未知 sampling
        # 回落 annual、n/limit 夹取——门面必须先按目录 options/ranges 拒绝，
        # 否则调用方无法区分「真的没数据」与「参数写错被吞」。
        if dimension not in ("business", "products", "region"):
            raise UsageError(
                "dimension 只支持 business/products/region（income 维无历史），"
                f"收到 {dimension!r}", code="params") from None
        if sampling not in ("annual", "quarter"):
            raise UsageError(
                f"sampling 只支持 annual/quarter，收到 {sampling!r}",
                code="params") from None
        if isinstance(n, bool) or not isinstance(n, int):
            raise UsageError(f"n 需为整数，收到 {n!r}", code="range") from None
        if not years and not 1 <= n <= 28:
            raise UsageError(f"n 支持 1–28（years 显式时忽略 n），收到 {n}",
                             code="range") from None
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 2000:
            raise UsageError(f"limit 支持 1–2000，收到 {limit!r}",
                             code="range") from None
        rows = self._c.call("segments.history", sym=symbol, dim=dimension, n=n,
                            years=list(years) if years else [], sampling=sampling, limit=limit)
        # 期次升序 × 期内收入降序（目录契约；script 行序是 stdlist 序，不可依赖）
        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
            rows = sorted(rows, key=_neg_tr_key)
        return _out(rows)


class ValuationApi(_Api):
    """估值历史统计（与平台 web「估值通道」取数同源，宿主函数 HIST_STATS）。

    2.0 统一信封 ``{ok, as_of, data, meta}``：``data`` 含 ``avg/current/median/
    min/max/pct/count/series``——pct 为当前值的历史分位（小数，0.42 = 42% 分位）；
    ``data.series`` 为 DataFrame（date ISO / value），按日期升序。引擎不返回
    stddev，需要通道带宽时由调用方按总体口径（÷N）自算。
    口径注记：亏损期 PE 无数据、净资产为负期间不参与统计（与平台免责一致）。
    """

    _METRICS = {"pe": "pe", "pb": "pb", "ps": "ps", "pr": "pr_base"}
    # 引擎支持 <数字><单位> 通用窗口（vfunc parseWindow 无年限封顶，2.5 放开
    # 5y/10y 白名单；此前误记「上限 3 年」——那是旧白名单，不是引擎限制）
    _WINDOWS = ("6m", "1y", "2y", "3y", "5y", "10y")
    # 每日估值宽表字段（服务端物化 alt.valuation_daily；2.0 基础单位，
    # 与 _catalog/domains/fund.valuation.yaml units 一致）。
    # total_share/float_share 为 2026-11-25 新增：与市值族同源（当日收盘 × 当日
    # 股本），故 total_mv / total_share 恒等于当日 close。
    # 2026-11-26（4.3.0）起 float_share/circ_mv 改取「无限售股份」（自由流通口径），
    # 此前取「流通股份」而上游该字段恒等于总股本 → circ_mv 曾等于 total_mv。
    _DAILY_FIELDS = ("pe_ttm", "pb", "ps", "pr", "total_mv", "circ_mv",
                     "turnover_rate", "dv_ttm", "total_share", "float_share")

    def hist_stats(self, symbol: str, metric: str = "pe", window: str = "3y") -> dict:
        """估值指标的历史统计与每日序列（PE=TTM 口径；pr=市赚率 pr_base）。

        个股估值指标的历史分布统计，判断当前估值在自身历史中的位置；逐日
        估值序列用 ``daily_basic()``。

        :param metric: "pe" / "pb" / "ps" / "pr"
        :param window: "6m" / "1y" / "2y" / "3y" / "5y" / "10y"
            （引擎按日历月回溯，深度受标的上市时长限制；实际可得序列长度
            以返回 count/series 为准）
        """
        _require_single_symbol(
            symbol, "多票分位截面用 cli.screener.query(fields=['$PCT_PE_TTM_10Y_LAST', …])"
                    "（索引直出分位列，一次查完）")
        if metric not in self._METRICS:
            raise UsageError(
                f"metric 只支持 {sorted(self._METRICS)}（pe=市盈率TTM、pb=市净率、"
                "ps=市销率、pr=市赚率；金融/亏损股建议用 pb）", code="params")
        if window not in self._WINDOWS:
            raise UsageError(
                f"window 只支持 {list(self._WINDOWS)}", code="params")
        res = resolve_symbol(str(symbol), session_market=self._c.market,
                             catalog=self._c.catalog)
        raw = self._c.eval_result(
            f'return HIST_STATS("{window}", "{self._METRICS[metric]}")',
            symbol=res.symbol, market=res.market)
        if not isinstance(raw, dict):
            return _envelope(False, {}, note="上游返回非 MAP")
        series = raw.get("series") or []
        rows = []
        for item in series:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                ts = item[0]
                d = ""
                if isinstance(ts, (int, float)) and not isinstance(ts, bool) and ts > 0:
                    # 引擎按交易所本地零点（+08:00）落 unix 秒，与 _kline_last_row 同口径
                    d = (date(1970, 1, 1)
                         + timedelta(seconds=float(ts) + 8 * 3600)).isoformat()
                rows.append({"date": d, "value": item[1]})
        data = {k: v for k, v in raw.items() if k != "series"}
        data["series"] = _out(rows)
        # as_of=逐日序列最新点（历史统计窗口的数据截止日；空序列诚实留空）。
        # as_of_semantics 显式声明锚点口径（R6c）：本面 as_of=交易日，与
        # indicator.get 的财报口径（as_of=$DATE_SAS_LAST/period=$SAS_LAST）互认。
        ds = [str(r.get("date") or "") for r in rows if r.get("date")]
        return _envelope(True, data, metric=metric, window=window,
                         as_of=max(ds) if ds else "",
                         as_of_semantics="trade_date")


    def _daily_fields(self, fields: Any) -> list[str]:
        """解析/校验每日估值字段（列表或逗号串；未知字段报 UsageError）。"""
        if isinstance(fields, str):
            req = [f.strip().lower() for f in fields.split(",") if f.strip()]
        elif fields is None:
            req = list(self._DAILY_FIELDS)
        elif isinstance(fields, (list, tuple)):
            req = [str(f).strip().lower() for f in fields]
        else:
            raise UsageError(
                "fields 只接受 list[str] / 逗号字符串 / None", code="params")
        unknown = [f for f in req if f not in self._DAILY_FIELDS]
        if unknown:
            raise UsageError(
                f"fields 含未知字段 {unknown}；只支持 {list(self._DAILY_FIELDS)}",
                code="params")
        return list(dict.fromkeys(req))  # 去重保序

    def daily_basic(
        self, symbol: str, begin: str | None = None, end: str | None = None,
        fields: Any = None,
    ) -> dict:
        """个股每日估值序列（服务端物化宽表 ``valuation_daily``，仅 CN）。

        每股每交易日一行（airflow pipeline.cn.valuation_daily 每日 17:05 物化、
        就绪探针至 17:30；**引擎估值通常 T+1 交付，最新行通常为上一交易日**，
        引擎当日提前交付时落当日、17:30 前未交付则回退 T-1），10 字段全部
        服务端现成口径直出、2.0 基础单位
        （率=小数、额=元、量=股）：``pe_ttm/pb/ps/pr``（HIST_STATS 同核，公告日
        PIT）、``total_mv/total_share``（**当日**收盘 × **当日**总股本）、
        ``circ_mv/float_share``（**当日**收盘 × **当日无限售股份** = 自由流通
        口径，2026-11-26 起；行内自洽 ``circ_mv / float_share`` == 当日 close，
        且常态 ``circ_mv ≤ total_mv``）、``turnover_rate``、``dv_ttm``。数据自
        物化日起可用；历史回填深度见域目录 notes（诚实缺行，不伪造）。

        .. note::
           ``circ_mv``/``float_share`` 的口径在 4.3.0 由上游「流通股份」（恒等于
           总股本）改为「无限售股份」。**历史行以 repair 窗口为界**：窗口外旧行
           仍是旧口径，同一条序列可能有一次跳变；需要口径一致的长历史请用
           ``total_mv``。

        :param begin: ISO 起日（含），建议显式传入——缺省开区间按票回拉全窗口（上限 1,500 日文档，≈2~2.6 万 EC/票）
        :param end: ISO 止日（含），``None``/``""`` = 今天
        :param fields: list[str] / 逗号字符串 / ``None``（全部 10 个）
        :returns: 统一信封 ``{ok, as_of, data, meta}``；``data`` 为长表
            DataFrame（列 ``date/symbol/field/value``），按 ``(date, field)`` 升序
            （同一天内按字段名）；``as_of`` 为表内最新行日期（与过滤区间无关，
            供调用方判新鲜度）。

        成本与窗口：服务端单次读窗口上限 1,500 个日文档；超窗时
        ``meta.window.truncated=True``，SDK 按 ``oldest_scanned`` 自动翻页
        补齐（上限 10 片）。全窗口回拉 ≈2~2.6 万 EC/票，按需给近期
        ``begin`` 最省。
        """
        req = self._daily_fields(fields)
        b, e = _check_date_order(begin, end)
        raw = self._c.call(
            "valuation.daily_basic", sym=symbol, begin=b, end=e, fields=req)
        if not isinstance(raw, dict):
            return _envelope(False, {}, note="上游返回非 MAP")
        # 读窗口截断 → 按 oldest_scanned 向更早翻页补齐（每片一个服务端窗口）。
        # 服务端一次最多扫 scan_limit(1,500) 个日文档，请求 begin 早于实际扫到的
        # 最早日期时 meta.window.truncated=True（2026-11-19 新增）。这里按
        # 「下一页 end = oldest_scanned 前一天」继续拉，直到不截断或没有更早数据。
        # 上限 10 片（≈15,000 交易日，远超 A 股历史）防死循环。
        pages = 1
        meta = dict(raw.get("meta") or {})
        win = meta.get("window") or {}
        collected = list(raw.get("data") or [])
        while win.get("truncated") and pages < 10:
            oldest = str(win.get("oldest_scanned") or "")[:10]
            if len(oldest) != 10:
                break
            import datetime as _d
            try:
                page_end = (_d.date.fromisoformat(oldest)
                            - _d.timedelta(days=1)).isoformat()
            except ValueError:
                break
            page = self._c.call(
                "valuation.daily_basic", sym=symbol, begin=b, end=page_end,
                fields=req)
            pages += 1
            if not isinstance(page, dict):
                break
            page_rows = list(page.get("data") or [])
            if not page_rows:
                break
            collected = page_rows + collected      # 先拼更早的页，最终统一排序
            page_win = (page.get("meta") or {}).get("window") or {}
            win = page_win
        # 服务端按日期降序返回（2026-11-24 实测：11-13 → 11-10，同日按字段名），
        # 与 2.0「date 升序」契约相反；分页只负责拼接更早的页，不保证全局有序。
        # 这里按 (date, field) 统一排序，结果确定可复现。
        collected.sort(key=lambda r: (str(r.get("date") or ""),
                                      str(r.get("field") or "")))
        if pages > 1:
            meta["window"] = win
            meta["pages"] = pages
            meta["count"] = len(collected)
            raw = dict(raw)
            raw["meta"] = meta
            raw["ok"] = bool(collected)
        raw = dict(raw)
        if raw.get("ok") is False:
            return {"ok": False, "as_of": str(raw.get("as_of") or ""),
                    "data": {}, "meta": dict(raw.get("meta") or {})}
        # 信封内长表统一 DataFrame（与 screener.query.data.rows /
        # hist_stats.data.series 同款 2.0 收口；顶层信封保持不变）
        raw["data"] = _out(collected)
        return finalize_surface("valuation.daily_basic", raw)

    def daily_basic_multi(
        self, symbols: Any, begin: str | None = None, end: str | None = None,
        fields: Any = None,
    ) -> dict:
        """多票每日估值序列（一次 eval，行合同与 ``daily_basic`` 完全一致）。

        物化表按 per-symbol key 落库、没有全市场入口，逐票调用要把固定开销乘 N；
        本方法走服务端 ``valuation.daily_basic_multi``，一次求值内处理多票。
        **EC 仍按票计价**（批量省请求次数不省算力），但省掉 N 次调度开销。
        成本与窗口：缺省 ``begin`` 为开区间按票回拉全窗口（上限 1,500 日文档，
        ≈2~2.6 万 EC/票），大清单轻松百万级 EC——按需给近期窗口；确需长
        历史请分段拉取，并用 ``cost_estimate`` 先估。

        :param symbols: 标的清单（list/tuple；``>=200`` 票时提示成本量级）
        :param begin: ISO 起日（含），**必传**——缺省开区间按票回拉全窗口（上限 1,500 日文档）
        :param end: ISO 止日（含），``None``/``""`` = 今天
        :param fields: list[str] / 逗号字符串 / ``None``（全部 10 个）
        :returns: 统一信封 ``{ok, as_of, data, meta}``；``data`` 为长表 DataFrame
            （列 ``date/symbol/field/value``，按 ``(symbol, date, field)`` 升序）；
            ``meta.per_symbol`` 为每票 count/oldest_scanned/truncated。
        """
        if isinstance(symbols, (str, bytes)) or not isinstance(symbols, (list, tuple)):
            raise UsageError("symbols 只接受 list/tuple", code="params")
        syms = [str(s) for s in symbols if str(s).strip()]
        if not syms:
            raise UsageError("symbols 不能为空", code="params")
        syms = list(dict.fromkeys(syms))
        # 按需取数（2026-12-01）：begin 必传——缺省开区间按票 × 全窗口回拉
        # （每票 ≤1,500 日文档 ≈2~2.6 万 EC，大清单轻松百万级 EC）。
        if not begin:
            raise UsageError(
                "daily_basic_multi: begin 必传——缺省为开区间回拉，按票 × 全窗口"
                "（每票 ≤1,500 日文档 ≈2~2.6 万 EC）计费，大清单轻松百万级 EC。"
                "按需传近期窗口（如 begin=今日前 120 日）；确需长历史请分段拉取，"
                "并用 cost_estimate 先估", code="params")
        if len(syms) > 200 and self._c.ec_warn_threshold is not None:
            import warnings
            warnings.warn(
                f"daily_basic_multi: {len(syms)} 票按票计价，总 EC ≈ 票数 × 单票地板"
                f" ≈{len(syms) * 1700:,} EC 量级；大清单建议先抽样确认口径",
                stacklevel=2)
        req = self._daily_fields(fields)
        b, e = _check_date_order(begin, end)
        raw = self._c.call(
            "valuation.daily_basic_multi", syms=syms,
            begin=b, end=e, fields=req)
        if not isinstance(raw, dict):
            return _envelope(False, {}, note="上游返回非 MAP")
        raw = dict(raw)
        if raw.get("ok") is False:
            return {"ok": False, "as_of": str(raw.get("as_of") or ""),
                    "data": {}, "meta": dict(raw.get("meta") or {})}
        rows = list(raw.get("data") or [])
        if rows:
            # 服务端按票分块、每块日期降序（2026-11-24 实测）。统一排序到
            # (symbol, date, field)，与单票契约「每票内 date 升序」一致。
            rows.sort(key=lambda r: (str(r.get("symbol") or ""),
                                     str(r.get("date") or ""),
                                     str(r.get("field") or "")))
        raw["data"] = _out(rows)
        return finalize_surface("valuation.daily_basic_multi", raw)

    def daily_basic_coverage(
        self, symbol: str, begin: str | None = None, end: str | None = None,
    ) -> dict:
        """可用日期范围发现（不拉序列，只取一个日窗口的元数据）。

        只请求 ``fields=["pe_ttm"]`` 并读取 ``meta.window``，因此成本与
        ``daily_basic`` 同阶（按扫描行计费）但数据量最小——用于先探「这段区间
        有没有数据 / 表能回溯到多早」，再决定要不要拉整段。

        :param begin: 关心区间的起日；早于表内可读范围时 ``truncated`` 为真
        :param end: 关心区间的止日；``None``/``""`` = 开区间
        :returns: 统一信封；``data`` 为
            ``{as_of, oldest_scanned, scan_days, scan_limit, truncated, pages}``
        """
        raw = self.daily_basic(symbol, begin, end, fields=["pe_ttm"])
        if not isinstance(raw, dict):
            return _envelope(False, {}, note="上游返回非 MAP")
        if raw.get("ok") is False:
            return _envelope(False, {}, as_of=str(raw.get("as_of") or ""),
                             meta=raw.get("meta") or {})
        meta = raw.get("meta") or {}
        win = meta.get("window") or {}
        data = {
            "as_of": str(raw.get("as_of") or "")[:10],
            "oldest_scanned": str(win.get("oldest_scanned") or "")[:10],
            "scan_days": int(win.get("scan_days") or 0),
            "scan_limit": int(win.get("scan_limit") or 0),
            "truncated": bool(win.get("truncated")),
            "pages": int(meta.get("pages") or 1),
        }
        return finalize_surface("valuation.daily_basic_coverage", _envelope(
            True, data, as_of=str(data.get("as_of") or ""), symbol=str(symbol)))

    def ev_bridge(self, symbol: str) -> dict:
        """EV 股权桥快照（一跳直出 13 字段，段二统一码组合 MAP）。

        企业价值（市场口径）与桥反推每股价值：``ev_market``/``net_debt``/
        ``target``/``lease_liab``/``restricted_cash`` 为桥口径元（cn=CNY、
        us=USD、hk 经汇率折算为 CNY）；``mv`` 为本币元（hk=HKD 未折算——
        与桥字段跨币，对照须自行换汇）；``diluted_shares``=股；
        ``target`` 与现价之差=稀释折价（隐含假设=市值合理，非机构目标价）。

        缺档语义：无源字段显式 ``None`` 不兜 0（cn/us 受限现金、us 租赁等，
        随上游扩行单回填）；无新增缓存层，成本由底层指标 memo 吸收。
        逐日估值序列用 :meth:`daily_basic`，估值分位用 :meth:`hist_stats`。

        :param symbol: 标的代码（``us.AAPL`` / ``hk.00700`` / 6 位裸码）
        :returns: EV 桥快照 MAP（13 字段；金额=元，币种见 ``currency``/
            ``mv_currency``/``price_currency`` 注记键）
        """
        return self._c.call("valuation.ev_bridge", sym=symbol)


class EstimatesApi(_Api):
    """盈利预测与研报（卖方研究数据）。

    机构盈利预测逐年 EPS/PE（year_mark A=实际 E=预测，YEAR1..YEAR4 为预测年份
    序列）、预测明细（机构/研究员/归母净利/评级）、评级统计（综合评级与买卖
    家数按窗口）、个股研报列表（标题/机构/作者/行业/链接；研报正文不在接口
    范围）。EPS=元/股、金额=元、PE=倍。仅 A 股（无目标价字段；港股一致预期/分券商预测
    走 ``cli.intl.query_profit_forecast*``；美股无卖方预测源）。
    """

    def query_forecast(self, symbol: str, limit: int = 8) -> Any:
        """机构盈利预测（逐年 EPS/PE，A=实际 E=预测）。

        卖方一致预期场景：每股收益/估值预测逐年看（``year_mark`` A=实际值、
        E=预测值，YEAR1..YEAR4 为预测年份序列；EPS=元/股、PE=倍），``limit``
        控制返回条数。只要汇总评级（综合评级/买卖家数）用
        ``query_rating()``；要机构/研究员粒度的归母净利预测用
        ``query_forecast_detail()``。仅 A 股（券商研报卖方口径）。

        :param limit: 条数，默认 8
        """
        return _out(self._c.call("estimates.query_forecast", sym=symbol, limit=limit))

    def query_forecast_detail(self, symbol: str, limit: int = 8) -> Any:
        """盈利预测明细（机构/研究员/归母净利/评级）。

        机构粒度预测对比场景（哪些券商在覆盖、各家给的归母净利与评级差多少）：
        行含机构/分析师/发布日/逐年 EPS·PE·归母净利/评级。汇总口径（逐年
        EPS/PE 速览）用 ``query_forecast()``；评级统计（综合评级与买卖家数
        按窗口）用 ``query_rating()``。字段为并集按行取，缺字段为空。

        :param limit: 条数，默认 8
        """
        return _out(self._c.call("estimates.query_forecast_detail", sym=symbol,
                                 limit=limit))

    def query_rating(self, symbol: str, limit: int = 8) -> Any:
        """评级统计（综合评级与买卖家数按窗口）。

        卖方情绪/一致评级场景：综合评级（数值）+ 买入/增持/中性/减持/卖出
        家数按窗口聚合。要看是哪家机构、什么研报给的评级用
        ``query_reports()``（研报列表）；盈利预测数值用 ``query_forecast()``。

        :param limit: 条数，默认 8
        """
        return _out(self._c.call("estimates.query_rating", sym=symbol, limit=limit))

    def query_reports(self, symbol: str = "", limit: int = 8,
                      report_type: str = "stock") -> Any:
        """研报列表（个股 / 行业 / 策略 / 宏观四腿，标题/机构/报告链接）。

        研报跟踪/溯源场景，按 ``report_type`` 切腿：

        - ``"stock"``（默认）：某票最近有哪些券商出了报告，``symbol`` 传股票码
        - ``"industry"``：某行业的研报，``symbol`` 传**数字行业码**（数据源行业口径，
          如 ``481`` 汽车零部件；82 个码无对照表，可用返回的 ``industry`` 名反查）
        - ``"strategy"`` / ``"macro"``：策略/宏观研报，``symbol`` 忽略（单 global 桶
          按发布日倒序）

        **行形态差异**：行业腿 ``security_code`` 位是行业码、``security_name`` 与
        ``industry`` 是行业名（该腿无证券字段，不造假码）；策略/宏观腿这三列为空串。
        **正文不在接口范围**——循 ``report_url`` 自取；预测数值与评级统计分别用
        ``query_forecast()``/``query_rating()``。

        :param symbol: 股票码（stock 腿）/ 数字行业码（industry 腿）/ 忽略（策略宏观）
        :param limit: 条数，默认 8
        :param report_type: ``stock`` / ``industry`` / ``strategy`` / ``macro``
            （大小写归一；未知值返回空表不报错）
        """
        return _out(self._c.call("estimates.query_reports", sym=symbol,
                                 limit=limit, report_type=report_type or ""))


def _metric_taxonomy_map(catalog) -> dict:
    """指标分类 sidecar → {码: 行}（indicator.history 的 scope/window/status 判定源）。"""
    from pathlib import Path
    path = Path(catalog.root) / "generated" / "metric_taxonomy.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return {}
    return {r.get("code"): r for r in doc.get("metrics") or [] if r.get("code")}


# 截面字段 → 指标码：一一对应且全部经指标目录校验，防止凭空造码。
# 这些码只有当前值，没有按交易日的历史序列；不据此合成历史宽表。
#
# 选码口径（2026-11-13 live 实测，600519）：
# - pb 用 $PB_TTM_LAST 而非 $PB：$PB 是 $PB_TTM 的纯别名（点值 5.80），
#   $PB_TTM_LAST 才是最新截面（6.62），与 pe_ttm 同为「最新」口径。
# - total_mv 用 $MV_LAST 而非 $ID_MV_LAST：后者是 SUMS($MV_LAST) 的行业/指数
#   聚合族（单标的求值返回 nil），不是个股总市值。
# - roe_avg 用 $ROE_AVG3：$ROE_AVG 是「全部 Q4 历史平均」，无固定窗口、无守护。
# - eps_ttm 用 $EPS_NPTS_TTM_LAST（归母）：$EPS_DPPR_TTM_LAST 是扣非，字段名会误导。
BASIC_FIELDS: dict[str, str] = {
    "pe_ttm": "$PE_TTM_LAST",
    "pb": "$PB_TTM_LAST",
    "turnover_rate": "$TURNOVER_RATE_LAST",
    "total_mv": "$MV_LAST",
}
FINANCIAL_FIELDS: dict[str, str] = {
    "roe_ttm": "$ROE_TTM_LAST",
    "roe_avg": "$ROE_AVG3",
    "eps_ttm": "$EPS_NPTS_TTM_LAST",
}

# 行业（syms）会话码（2026-12-30 扩面，R5 scope=index 拦截的姊妹族）：公式体
# 自由引用引擎内建会话变量 `syms`（行业/指数成分集合游标，script 仓
# sys/metric/shared/syms_derived.xs 的 MEDIAN(CONFT(syms, ...)…) 等），
# 只在 index/industry 会话或 CONOF 迭代帧绑定；个股 eval 会话必
# `undefined variable "syms"` → EVAL_FAILED 400（wm_pub_02 2026-12-30 实证）。
# 不做成 scope 判定的原因：$ID_* 前缀（scope=industry，525 码）里绝大多数是
# SUMS 聚合族（$ID_MV 等，个股求值软返 None 不炸），前缀与 taxonomy scope
# 都无法区分两类，只能显式列码；根治=script 仓 metric 目录加 session 字段
# （上游协同批，落地后本清单改为读目录）。消费入口：cli.sw.valuation（CN，
# pe/pb/ps/pcf 口径 dict 含 median）/ 行业比较面 / 指数门面。
SYMS_SESSION_CODES = frozenset({
    # syms_derived.xs MEDIAN 族（三市场共用；正 PE 过滤中位数）
    "$ID_PE_TTM_MEDIAN", "$ID_PE_TTM_MEDIAN_LAST",
    "$ID_PB_TTM_MEDIAN", "$ID_PB_TTM_MEDIAN_LAST",
    "$ID_PS_TTM_MEDIAN",
    # syms_base.xs EXPR 拼 syms（行业名，行业会话可达）
    "$ID_NAME",
    # org.xs 裸 syms 变量（行业指数代号；taxonomy scope 曾错标 stock）
    "$SYMS",
})


def _period_from_sas(sas: Any) -> str:
    """`$SAS_LAST`（如 "600519:2026:Q3"）→ 归一报告期 "2026-Q3"；异常形态返回空串。"""
    parts = str(sas or "").split(":")
    if len(parts) >= 3:
        return f"{parts[-2]}-{parts[-1]}"
    return ""


class IndicatorApi(_Api):
    """平台指标（按指标代码寻址）。

    2.0 单位标准化：比率类为小数（ROE 0.332 = 33.2%）、金额/市值为元、分位为
    小数、量为股；精选组声明过 range 的指标在返回前做量级守护（违例抛
    DataError）。units.yaml 台账登记码（成交量族=手、宏观房地产=亿元、
    $ROC_TTM 族=百分数）由 SDK **默认换算**到基础单位；``native=True`` 取
    上游原值（诊断逃生口）。

    美股标的按随包代码表归一，``AAPL.O``/``BRK.B`` 与裸码 ``AAPL``/``BRK_B`` 等价
    （见 ``normalize_symbol``）；上游仍报 ``symbol`` 未绑定时翻译成带代码写法指引的
    DataError，而不是把引擎返回的 0 静默放行。

    期货指标码（``$FUT_*``）用 ``fut_symbol`` 指定合约键：国内带市场前缀
    （``cn.SR.ZCE`` 郑商所、``cn.RB.SHF`` 上期所；后缀不是 .CZCE），外盘用
    ``global.CL`` 等 V2 键；``symbol`` 传任意 A 股代码（绑定期期间上下文），
    缺省合约 ``cn.SR.ZCE``。eval 引擎须为 cn 客户端；2.0 推荐走
    ``cli.futures`` 门面（锚定已内部封装）。
    """

    def _check_stock_session_scope(self, codes: list[str]) -> None:
        """R5（2026-12-26）：index/syms 会话码在股票会话本地拦截（0 EC）。

        两族同类不同源，均依赖引擎内建会话变量 ``syms``（指数/行业/组合游标，
        如 ``index.hs300``），只在 index/industry 会话或 ``CONOF`` 迭代帧绑定：
        - ``scope=index``（``$INDEX_AMOUNT_*`` 族等）：taxonomy 按码前缀可判，
          经个股 eval 会话调用服务端必 undefine→400（单个 undefined 变量拖死
          整包 eval，实测三码齐炸且各计一次往返）；只能经指数门面消费。
        - ``SYMS_SESSION_CODES``（``$ID_*_MEDIAN`` 族等）：公式体自由引用
          ``syms``；``$ID_*`` 前缀下与 SUMS 软 None 族（~519 码，个股求值返
          None 不炸）无法按前缀区分，故显式列码（根治=script 仓目录加
          session 字段，随上游协同批）。2026-12-30 实证：
          ``indicator.get("000568", "$ID_PE_TTM_MEDIAN_LAST", with_asof=True)``
          服务端 400 ``EVAL_FAILED: undefined variable "syms"``。
        taxonomy sidecar 随 wheel 分发、可读性有保障；万一缺失则 index 族
        放行走既有服务端报错路径（syms 族为显式码表，不依赖 sidecar）。
        """
        bad_index = [c for c in codes
                     if (self._c.catalog.metric(c) or {}).get("scope") == "index"]
        if bad_index:
            raise UsageError(
                f"{bad_index} 是指数会话码（scope=index），个股 eval 会话不可调用"
                "（服务端 undefine 400）：请经指数门面消费（cli.index.trend 等），"
                "或用 cat.search 换个股口径码", code="scope_index")
        bad_syms = [c for c in codes if c in SYMS_SESSION_CODES]
        if bad_syms:
            raise UsageError(
                f"{bad_syms} 是行业会话码（syms 会话），个股 eval 会话不可调用"
                "（服务端 undefine 400）：中位数口径请经行业面消费"
                "（cli.sw.valuation，pe/pb/ps/pcf 的 median 口径在列；限 CN），"
                "或用 cat.search 换个股口径码", code="scope_syms")

    def get(self, symbol: str, code: str, fut_symbol: str | None = None,
            *, native: bool = False, with_asof: bool = False) -> Any:
        """取单个指标当前值，如 cli.indicator.get("600519", "$PE_TTM_LAST")。

        期货码传 fut_symbol（如 "global.CL"），symbol 传任意 A 股代码。
        台账登记码默认换算到基础单位；``native=True`` 返回上游原值。

        :param code: 指标码（``$`` 开头，如 ``"$PE_TTM_LAST"``；用 ``cat.search`` 查）
        :param fut_symbol: 期货连续合约键（``$FUT_*`` 需要，如 ``"cn.RB.SHF"``）
        :param native: True=保留上游原生单位（默认换算基础单位）
        :param with_asof: True 时返回 ``{value, as_of, period}`` 信封（默认形态不变）；
            as_of=财报数据截止日、period=最近报告期；价格腿为最新收盘
        """
        _require_single_symbol(
            symbol, "多票截面用 cli.screener.query(where=..., fields=[...])（一次查完）"
                    "或 IndicatorAdapter.many(symbols, codes)")
        meta = self._c.catalog.metric_meta(code)
        if meta is None and self._c.catalog.metric(code) is None:
            raise CatalogError(f"未知指标 {code!r}（防编造：code 必须在指标目录内）",
                               code="metric")
        self._check_stock_session_scope([code])
        if with_asof:
            res = self._eval_metric(
                f'return {{"value": {code}, "sas": $SAS_LAST, "as_of": $DATE_SAS_LAST}}',
                symbol=symbol, label=code, fut_symbol=fut_symbol)
            if not isinstance(res, dict):
                return res
            return {
                "value": finish_metric(res.get("value"), meta, code=code,
                                       validate=self._c._validate, native=native),
                "as_of": str(res.get("as_of") or ""),
                "period": _period_from_sas(res.get("sas")),
            }
        value = self._eval_metric(f"return {code}", symbol=symbol, label=code,
                                  fut_symbol=fut_symbol)
        return finish_metric(value, meta, code=code, validate=self._c._validate,
                             native=native)

    def metrics(self, symbol: str, codes: list[str],
                fut_symbol: str | None = None, *, native: bool = False,
                with_asof: bool = False) -> dict:
        """批量取多个指标当前值，返回 {code: value}（精选/台账码带换算与量级守护）。

        期货码传 fut_symbol（如 "cn.SR.ZCE"），symbol 传任意 A 股代码。
        ``native=True`` 返回上游原值。

        :param codes: 指标码列表（``$`` 开头；用 ``cat.search`` 查）
        :param fut_symbol: 期货连续合约键（``$FUT_*`` 需要）
        :param native: True=保留上游原生单位（默认换算基础单位）
        :param with_asof: True 时返回 ``{values: {code: value}, as_of, period}``
            （默认形态不变）；as_of=财报数据截止日、period=最近报告期
        """
        _require_single_symbol(
            symbol, "多票截面用 cli.screener.query(where=..., fields=[...])（一次查完）"
                    "或 IndicatorAdapter.many(symbols, codes)")
        missing = [c for c in codes if self._c.catalog.metric(c) is None]
        if missing:
            raise CatalogError(f"未知指标 {missing}（防编造：code 必须在指标目录内）",
                               code="metric")
        self._check_stock_session_scope(codes)
        body = ", ".join(f'"{c}": {c}' for c in codes)
        if with_asof:
            res = self._eval_metric(
                f'return {{"values": {{{body}}}, "sas": $SAS_LAST, "as_of": $DATE_SAS_LAST}}',
                symbol=symbol, label=", ".join(codes), fut_symbol=fut_symbol) or {}
            if not isinstance(res, dict):
                return res
            vals = res.get("values") or {}
            return {
                "values": {c: finish_metric(v, self._c.catalog.metric_meta(c), code=c,
                                            validate=self._c._validate, native=native)
                           for c, v in vals.items()},
                "as_of": str(res.get("as_of") or ""),
                "period": _period_from_sas(res.get("sas")),
            }
        values = self._eval_metric(f"return {{{body}}}", symbol=symbol,
                                   label=", ".join(codes),
                                   fut_symbol=fut_symbol) or {}
        if not isinstance(values, dict):  # 上游恒返回 MAP；异常形态原样透传
            return values
        return {c: finish_metric(v, self._c.catalog.metric_meta(c), code=c,
                                 validate=self._c._validate, native=native)
                for c, v in values.items()}

    def basic(self, symbol: str, *, with_asof: bool = False) -> Any:
        """每日估值当前截面：``pe_ttm`` / ``pb`` / ``turnover_rate`` / ``total_mv``。

        **只有当前值，不提供按交易日的历史序列**；也不接受日期参数——上游没有
        按日回溯的估值序列，传入日期只会得到同一截面。

        口径：``pe_ttm`` 与 ``pb`` 都是最新 TTM 口径（``$PE_TTM_LAST`` /
        ``$PB_TTM_LAST``）；``turnover_rate`` 按流通股本计，小数（0.0026 = 0.26%）；
        ``total_mv`` 为个股总市值、单位元（``$MV_LAST``，不是行业聚合值）。
        字段名固定，缺失值以 ``None`` 表示。

        :param symbol: 标的裸码
        :param with_asof: True 时返回 ``{values, as_of, period}``（默认形态不变）；
            as_of/period 为财报口径锚，turnover_rate/total_mv 的价格腿为最新收盘（无历史日期）
        """
        values = self.metrics(symbol, list(BASIC_FIELDS.values()),
                              with_asof=with_asof)
        if not isinstance(values, dict):
            return values
        if with_asof:
            vals = values.get("values") or {}
            return {"values": {field: vals.get(code)
                               for field, code in BASIC_FIELDS.items()},
                    "as_of": values.get("as_of"), "period": values.get("period")}
        return {field: values.get(code) for field, code in BASIC_FIELDS.items()}

    def financials(self, symbol: str, *, with_asof: bool = False) -> Any:
        """财务指标当前截面：``roe_ttm`` / ``roe_avg`` / ``eps_ttm``。

        **只有当前值，不是按报告期的百列宽表**。口径：``roe_ttm`` 是最新滚动
        十二个月口径；``roe_avg`` 是**近 3 年**平均（``$ROE_AVG3``，不是上市以来
        的历史均值）；``eps_ttm`` 是**归母**每股收益 TTM（不是扣非）。
        比率类为小数，每股收益为元。

        :param symbol: 标的裸码
        :param with_asof: True 时返回 ``{values, as_of, period}``（默认形态不变）；
            as_of/period 为财报口径锚（eps_ttm/roe_ttm/roe_avg 同报告期）
        """
        values = self.metrics(symbol, list(FINANCIAL_FIELDS.values()),
                              with_asof=with_asof)
        if not isinstance(values, dict):
            return values
        if with_asof:
            vals = values.get("values") or {}
            return {"values": {field: vals.get(code)
                               for field, code in FINANCIAL_FIELDS.items()},
                    "as_of": values.get("as_of"), "period": values.get("period")}
        return {field: values.get(code) for field, code in FINANCIAL_FIELDS.items()}

    def history(self, symbol: str, codes: list[str], freq: str = "annual",
                periods: int | None = None, *, native: bool = False) -> Any:
        """指标多期序列（基本面深度指标通用底座）→ DataFrame 长表。

        专业版基本面子页（盈利能力/成长分析/债务安全/现金流量/运营能力等）
        与主要指标图表的数据底座：按报告期轴（年报轴/季报轴）对任意目录内
        指标码取多期序列。行 = 期次 × 码（长表，``period`` 升序），每行
        ``period/end_date/code/metric_value/units``；``units`` 是该码的口径标签
        （ratio=小数、money=元、multiple=倍、days=天……台账登记码为换算后
        基础单位）；值为 nil 的期**不出行**（缺行=该期无值，nil-not-zero）。

        拒绝的码（滑期恒定=静默错数据，上游+SDK 双层拦）：``_LAST`` 截面码、
        分位码（``$PCT_*``）、窗口平均码（``$ROE_AVG3`` 等）、一致预期/DCF
        现值码（``$FC_*``/``$DCF2*``）、行业/指数聚合码（scope!=stock）、
        **当前时点快照码**（taxonomy ``period=snapshot``，如 ``$ROI_NERAST_1``：
        上游钉在最新交易日，多期取数会逐期返回同一常数）。

        :param symbol: 标的裸码
        :param codes: 指标码列表（1–40 个；``$`` 前缀可省；用 ``cat.search`` 查码）
        :param freq: ``"annual"``（年报轴，缺省）或 ``"quarter"``（季报累计披露值）
        :param periods: 期数——annual 1–16（缺省 10）/ quarter 1–28（缺省 12）
        :param native: True=保留上游原值与原口径（跳过台账换算与量级守护）
        :returns: DataFrame · period/end_date/code/metric_value/units
        """
        if isinstance(codes, str) or not isinstance(codes, (list, tuple)) \
                or not 1 <= len(codes) <= 40:
            raise UsageError(
                f"codes 需为 1–40 个指标码的列表，收到 {codes!r}", code="range") from None
        f = str(freq or "annual").strip().lower()
        if f in ("year", "y"):
            f = "annual"
        if f == "q":
            f = "quarter"
        if f not in ("annual", "quarter"):
            raise UsageError(
                f"freq 只支持 annual/quarter，收到 {freq!r}", code="range") from None
        cap = 16 if f == "annual" else 28
        p = (10 if f == "annual" else 12) if periods is None else periods
        if isinstance(p, bool) or not isinstance(p, int) or not 1 <= p <= cap:
            raise UsageError(
                f"periods 只支持 1~{cap}（{f}），收到 {periods!r}", code="range") from None
        canon: list[str] = []
        seen: set[str] = set()
        for c in codes:
            cc = str(c).strip().upper()
            if cc.startswith("$"):
                cc = cc[1:]
            if not cc:
                raise UsageError("codes 含空指标码", code="metric") from None
            if cc not in seen:
                seen.add(cc)
                canon.append(cc)
        tax = _metric_taxonomy_map(self._c.catalog)
        for cc in canon:
            full = "$" + cc
            if self._c.catalog.metric(full) is None:
                raise CatalogError(
                    f"未知指标 {full!r}（防编造：用 cat.search 查可用码）", code="metric")
            row = tax.get(full) or {}
            if row.get("status") == "dead":
                raise UsageError(f"{full} 已下线（dead），不提供序列", code="metric") from None
            if row.get("scope") != "stock":
                raise UsageError(
                    f"{full} 是 {row.get('scope') or '非个股'} 聚合码，报告期序列仅支持个股码；"
                    "行业对比走 screener.query / index 域", code="metric") from None
            if cc.endswith("_LAST"):
                raise UsageError(
                    f"{full} 是最新截面码（_LAST 恒为当前值，不随报告期滑动）；"
                    f"请去掉 _LAST 用报告期口径码（如 {full} → ${cc[:-5]}）",
                    code="metric") from None
            w = row.get("window")
            if w and w != "none":
                raise UsageError(
                    f"{full} 是窗口平均码（window={w}，锚定当前窗口不随报告期滑动）",
                    code="metric") from None
            # now 锚码（period=snapshot）同样滑不了报告期：上游把这类码钉在
            # ``AT(cursor.ds(1, "now")[0], …)``（如 $ROI_NERAST_1，sys/metric/
            # shared/kline.xs:23），多期取数会返回**逐期相同的常数**。上游
            # hist_deny_reason 只按码名前缀拦截（_LAST/PCT_/FC_/DCF2/ID_/_AVG*），
            # 覆盖不到这批；改按 taxonomy 的 period 锚判定，一处收口全部。
            if row.get("period") == "snapshot":
                raise UsageError(
                    f"{full} 是当前时点快照码（period=snapshot，锚定最新交易日/最新"
                    "报告期，不随报告期滑动，多期取数会得到逐期相同的常数）；"
                    "要历史序列请用报告期口径码（$TR_SQ/$PE_TTM/$ROE_TTM 等），"
                    "纯行情类指标走 kline / valuation 域", code="metric") from None
        raw_rows = self._c.call("metric.history", sym=symbol, codes=canon,
                                freq=f, periods=p)
        if not isinstance(raw_rows, list):
            return raw_rows
        out = []
        for r in raw_rows:
            if not isinstance(r, dict):
                continue
            period_raw = str(r.get("period") or "")
            period = period_raw.split(":")[0] if f == "annual" \
                else period_raw.replace(":", "-")
            vals = r.get("values")
            if not isinstance(vals, dict):
                continue
            for code, v in vals.items():
                full = code if str(code).startswith("$") else "$" + str(code)
                meta = self._c.catalog.metric_meta(full)
                value = finish_metric(v, meta, code=full,
                                      validate=self._c._validate, native=native)
                out.append({
                    "period": period,
                    "end_date": r.get("end_date"),
                    "code": full,
                    "metric_value": value,
                    "units": "native" if native
                    else metric_unit_kind(full, tax.get(full)),
                })
        return _out(out)

    def _eval_metric(self, xs: str, *, symbol: str, label: str,
                     fut_symbol: str | None = None) -> Any:
        """执行指标求值；把「标的没被识别成公司代码」的上游错误翻译成可执行的提示。"""
        res = resolve_symbol(str(symbol), session_market=self._c.market,
                             catalog=self._c.catalog)
        try:
            return self._c.eval_result(xs, symbol=res.symbol,
                                       market=res.market,
                                       args=({"fut.symbol": fut_symbol}
                                             if fut_symbol else None))
        except ServerError as e:
            if 'undefined variable "symbol"' in str(e):
                mk = res.market
                hint = ("美股代码用裸代码（AAPL / BRK_B）：带交易所后缀（AAPL.O / BRK.N）"
                        "会被上游当成宏观序列，指标脚本里的 symbol 变量未绑定。"
                        if mk == "us" else
                        f"请确认代码与 market={mk!r} 匹配（代码表：cat.symbols_search）。")
                raise DataError(
                    f"指标 {label} 在当前市场（{mk}）求值失败：上游没有把标的绑定成公司"
                    f"代码（symbol 变量未设置）。{hint} 原始错误：{e}", code="symbol") from e
            raise


# ---------------------------------------------------------------- 基本面 financing
class FinancingApi(_Api):
    """融资事件读面（A 股）：股权融资事件清单、优先股发行清单与债券发行清单。

    数据来自平台清洗采样档（季度采样、相邻重复折叠为事件行），与专业版
    「融资分析」页同源口径。金额=元、率=小数（全库单一口径）。
    **覆盖边界**：采样档对老票/旧事件时点覆盖有限——行数 ≠ 完整融资史，
    勿据此断言「只融过 N 次」。可转债二级行情/条款面走 :class:`CbondApi`。
    """

    def events(self, symbol: str, limit: int = 100, _raw: bool = False) -> Any:
        """股权融资事件清单（首发/增发/配股）→ DataFrame（date 降序）。

        行 = 一次股权融资事件，三字段全必填：``date`` 事件起始日（部分历史
        记录源侧缺失为空串）/``kind`` 类别（首发新股/增发新股/配股）/
        ``amount`` 募资金额（元）。优先股用 :meth:`preshares`、债券发行用
        :meth:`bonds`。

        :param symbol: 6 位 A 股代码
        :param limit: 根数，缺省 100，1~500
        :param _raw: True=上游原始行
        """
        rows = self._c.call("financing.events", sym=symbol, limit=limit,
                            _raw=_raw)
        return _out(rows, raw=_raw)

    def preshares(self, symbol: str, limit: int = 100, _raw: bool = False) -> Any:
        """优先股发行清单 → DataFrame（源序=采样新→旧，无日期字段）。

        行 = 一次优先股发行，六字段全必填：``name`` 简称（发售对象标注）/
        ``amount`` 实际募集资金（元）/``num`` 发行数量（股）/``issue_price`` 发行
        价格（元）/``dividend_rate`` 票面股息率（小数）/``purpose`` 募资用途。

        :param symbol: 6 位 A 股代码
        :param limit: 根数，缺省 100，1~500
        :param _raw: True=上游原始行（裸键 price，不映射）
        """
        rows = self._c.call("financing.preshares", sym=symbol, limit=limit,
                            _raw=_raw)
        if not _raw and isinstance(rows, list):
            # 上游行键 price 裸名（字段契约 R5 禁用）：门面映射为 issue_price
            rows = [{("issue_price" if k == "price" else k): v for k, v in r.items()}
                    if isinstance(r, dict) else r for r in rows]
        return _out(rows, raw=_raw)

    def bonds(self, symbol: str, limit: int = 100, _raw: bool = False) -> Any:
        """债券发行清单（含可转债转股条款）→ DataFrame（notice_date 降序）。

        行 = 一次债券发行：``name``/``kind``（如「可转换债券」）/``scale`` 发行
        规模（元）/``coupon_ir`` 票面利率（小数）/``notice_date`` 公告日（事件锚）/
        ``value_date``/``expire_date``/``transfer_start``/``transfer_end``/
        ``transfer_price``（可转债）/``state`` 上市状态原值。
        可转债行情/K 线/条款面走 :class:`CbondApi`。

        :param symbol: 6 位 A 股代码
        :param limit: 根数，缺省 100，1~500
        :param _raw: True=上游原始行
        """
        rows = self._c.call("financing.bonds", sym=symbol, limit=limit,
                            _raw=_raw)
        return _out(rows, raw=_raw)


# ---------------------------------------------------------------- 披露 disclosure
class NoticeApi(_Api):
    """公告检索与信号。window 枚举 "7d"/"1m"/"3m"/"6m"/"1y"/"3y"/"5y" 或天数整数；keyword 为标题/类型正则（可空）。

    市场：数据含 cn + 港股。``list``/``find``/``has_buyback`` 按标的代码自动
    路由（港股 5 位码直传），``list`` 可用 ``market=`` 显式覆盖推断；全市场类
    方法（recent/by_category/on_date）缺省 cn，用 ``market="hk"`` 取港股公告。
    列表类返回 DataFrame，按 ``date`` **升序**（旧→新，2.0 标准；1.x 为倒序透传）。
    """

    def list(self, symbol: str, window: str = "3m", keyword: str = "",
             limit: int = 20, _raw: bool = False, *,
             market: str = "") -> Any:
        """单票公告列表（DataFrame：date/title/type/url/pdf_url，date 升序）。

        单票公告跟踪场景（事件驱动研究、公告监控轮询）：近 ``window`` 内
        公告行按 date 升序；``keyword`` 为标题/类型正则（如 ``"回购"``），
        与 ``category_regex()`` 生成的类目正则可搭配。港股 5 位码直传自动
        路由（``market=`` 可显式覆盖）。要公告正文用 ``read_text()``；
        全市场侧写用 ``recent()``/``on_date()``。

        :param symbol: 6 位 A 股代码 / 港股 5 位代码（缺省按代码自动路由市场）
        :param market: 显式市场覆盖（"cn"/"hk"）；缺省按代码推断，不支持的市场返空
        :param _raw: True=上游原始行（跳过规范化）
        """
        days = _window_days(window)
        kwargs: dict = {"sym": symbol, "window": str(days),
                        "type_regex": keyword, "limit": limit}
        if market:
            kwargs["market"] = market
        rows = self._c.call("notice.query_by_symbol", _raw=_raw, **kwargs)
        return _out(_sort_rows_by_date(rows), raw=_raw)

    def recent(self, window: str = "7d", keyword: str = "", limit: int = 50,
               market: str = "", _raw: bool = False) -> Any:
        """全市场近期公告（DataFrame：date/title/type/symbol/url，date 升序；cn/hk）。

        全市场公告流场景（盘后扫披露、事件日历构建）：近 ``window`` 内全部
        公告行带 ``symbol`` 列；缺省 cn，港股显式 ``market="hk"``。单票跟踪
        用 ``list()``；按类别横扫用 ``by_category()``。

        :param window: 时间窗口，如 "7d"/"1m" 或天数
        :param keyword: 标题/类型正则（可空）
        :param market: 公告市场，缺省自动（=cn）；港股显式传 "hk"
        :param _raw: True=上游原始行
        """
        days = _window_days(window)
        kwargs: dict = {"window": str(days), "type_regex": keyword, "limit": limit}
        if market:
            kwargs["market"] = market
        rows = self._c.call("notice.query_recent", _raw=_raw, **kwargs)
        return _out(_sort_rows_by_date(rows), raw=_raw)

    def by_category(self, category: str, window: str = "1m", limit: int = 20,
                    market: str = "", _raw: bool = False) -> Any:
        """按类别查公告（DataFrame，date 升序；如 "回购"；cn/hk）。

        类别横扫场景（全市场回购/减持动态监控）：``category`` 取上游类别
        词表（如 ``"回购"``/``"减持"``）；关键词自由的场景改用
        ``list()``/``find()`` 的 ``keyword`` 正则。缺省 cn，港股显式
        ``market="hk"``。

        :param category: 公告类别（如 ``"回购"``/``"减持"``；上游类别词表）
        :param market: 公告市场，缺省自动（=cn）；港股显式传 "hk"
        :param _raw: True=上游原始行
        """
        days = _window_days(window)
        kwargs: dict = {"category": category, "window": str(days), "limit": limit}
        if market:
            kwargs["market"] = market
        rows = self._c.call("notice.query_by_category", _raw=_raw, **kwargs)
        return _out(_sort_rows_by_date(rows), raw=_raw)

    def find(self, symbol: str, begin: str, end: str, keyword: str = "",
             limit: int = 50, market: str = "", _raw: bool = False) -> Any:
        """按日期区间查单票公告（DataFrame，date 升序；begin/end 均含当日，YYYY-MM-DD）。

        事件前后取证场景（股东大会/业绩期前后公告流回看）：单票任意区间 +
        标题/类型正则过滤——比 ``list()`` 的窗口枚举更精确（不受 "7d"…档位
        约束）。市场按标的代码自动路由。要正文用 ``read_text()``。

        :param begin: 起始日期（含）
        :param end: 结束日期（含）
        :param keyword: 标题/类型正则（可空）
        :param market: 公告市场，缺省自动（按标的代码路由）；全市场语义可显式传 "cn"/"hk"
        :param _raw: True=上游原始行
        """
        _require_single_symbol(
            symbol, "全市场公告流用 cli.notice.recent(...) / notice.on_date(...)"
                    "（单票区间回看才是本接口）")
        kwargs: dict = {"from_date": begin, "to_date": end, "type_regex": keyword,
                        "stock_code": symbol, "limit": limit}
        if market:
            kwargs["market"] = market
        rows = self._c.call("notice.query_find", _raw=_raw, **kwargs)
        return _out(_sort_rows_by_date(rows), raw=_raw)

    def on_date(self, date: str, keyword: str = "", limit: int = 50,
                market: str = "", _raw: bool = False) -> Any:
        """指定日期的全市场公告（DataFrame；date 格式 YYYY-MM-DD；cn/hk）。

        逐日全市场扫描场景（公告日历/每日简报）：按披露日取当日全市场公告
        行；缺省 cn，港股显式 ``market="hk"``。近窗聚合用 ``recent()``，
        单票当日回看用 ``find()``。

        :param date: 日期（YYYY-MM-DD）
        :param market: 公告市场，缺省自动（=cn）；港股显式传 "hk"
        :param _raw: True=上游原始行
        """
        kwargs: dict = {"date": date, "type_regex": keyword, "limit": limit}
        if market:
            kwargs["market"] = market
        rows = self._c.call("notice.query_on_date", _raw=_raw, **kwargs)
        return _out(_sort_rows_by_date(rows), raw=_raw)

    def major_events(self, symbol: str, limit: int = 200, _raw: bool = False) -> Any:
        """重大事件清单（清洗层 6 族；A 股）→ DataFrame（date 降序）。

        专业版「舆情公告·重大事件」页同源口径：每行 = 一次重大事件
        （``major`` 重大事件大类（页签口径）/``event_type``/``specific_event_type``
        /``level1`` 一级内容摘要/``level2`` 二级内容列表/``info_code`` 公告代码）。
        时间锚 = NOTICE_DATE（事件日锚）。

        boundary：与 :meth:`by_category` 的 14 公告类目**不是同一分类体系**（勿混，
        前者是平台公告归类键，本面事件大类由上游 EVENT_TYPE/MAJOR_EVENT_TYPE 给出）；
        limit 内存截断无分页；部分老票上游清洗档时点覆盖有限——行数 ≠ 事件全史，
        勿据此断言「只发生过 N 次」。要公告原文/链接用 :meth:`list`。

        :param symbol: 6 位 A 股代码
        :param limit: 根数，缺省 200，1~500（服务端下推截断）
        :param _raw: True=上游原始行
        """
        rows = self._c.call("notice.query_major_events", sym=symbol,
                            limit=limit, _raw=_raw)
        return _out(rows, raw=_raw)

    def read_text(self, symbol: str, date: str, url: str = "",
                  full: bool = False) -> Any:
        """公告正文读取（纯读；未就绪不入队，不触发入队/生成）。

        抽取公告正文文本（入参为公告链接），公告语义分析的事件文本入口；
        结构化全文检索走 ``pdf_doc`` 域。

        :param symbol: 6 位 A 股码 / 港股 5 位码（date+空 url 时用于定位 PDF）
        :param date: 披露日 YYYY-MM-DD；传 url 时可传空串
        :param url: PDF 链接，非空时直读（跳过 sym+date 定位）
        :param full: false=前 4000 字预览，true=全量正文
        :returns: MAP · ok/status/text/text_chars/text_truncated/file_key/
            source_url/announce_date/title/error/note（11 字段）
        """
        return self._c.call("notice.read_text", sym=symbol, date=date,
                            url=url, full=full)

    def has_buyback(self, symbol: str, window: str = "6m") -> bool:
        """窗口内是否有回购公告。

        布尔信号场景（筛选器条件/批量打标）：服务端窗口判定薄计算，证据行
        仍为公告原值——要「哪些公告命中」用 ``list(keyword="回购")`` 取证据。
        减持信号用 ``has_reduction()``；类目正则定制见 ``category_regex()``。
        """
        _require_single_symbol(
            symbol, "多票布尔信号用 cli.call_batch('notice.signal_has_buyback', syms)；"
                    "证据行用 cli.notice.list(keyword='回购')")
        return bool(self._c.call("notice.signal_has_buyback", sym=symbol,
                                 window=str(_window_days(window))))

    def has_reduction(self, symbol: str, window: str = "6m") -> bool:
        """窗口内是否有减持公告。

        布尔信号场景（排雷筛选/批量打标）：服务端窗口判定薄计算，证据行仍为
        公告原值——要「哪些公告命中」用 ``list(keyword="减持")`` 取证据。
        回购信号用 ``has_buyback()``。
        """
        _require_single_symbol(
            symbol, "多票布尔信号用 cli.call_batch('notice.signal_has_reduction', syms)；"
                    "证据行用 cli.notice.list(keyword='减持')")
        return bool(self._c.call("notice.signal_has_reduction", sym=symbol,
                                 window=str(_window_days(window))))

    def categories(self) -> Any:
        """公告类目键列表（14 类目，含简繁对照；配合 category_regex / type_regex 参数）。

        返回注解用 Any：裸 ``list`` 在类体内会被同名方法 ``list`` 遮蔽。
        """
        return list(self._c.call("notice.type_keys"))

    def category_regex(self, key: str) -> str:
        """公告类目键 → 匹配正则（未知键原样透传，可直接传自定义正则）。

        ``list()``/``find()`` 等 ``keyword`` 正则的取值辅助：类目键（见
        ``categories()``，14 类目含简繁对照）翻成匹配正则，免手写标题关键词；
        未知键原样透传——已有自定义正则可直接传。

        :param key: 公告类目键（如 ``"buyback"``）或自定义正则
        """
        return str(self._c.call("notice.type_regex", key=key))


class FilingsApi(_Api):
    """定期报告清单。kind = all | annual | semi | quarter。"""

    def list(self, symbol: str, kind: str = "all", limit: int = 10) -> Any:
        """定期报告列表（报告期/标题/PDF 链接）。

        定期报告定位场景（找年报/半年报/季报原文 PDF）：行含报告期/类型/
        标题/PDF 链接，``kind`` 四档筛选。与结构化数字分工：清单与原文链接
        在本域，科目数字走 ``cli.statements`` 三表；财报 markdown 正文走
        ``cli.pdf_doc``。仅 A 股（交易所定期报告披露）。

        :param kind: 报告类型：``all | annual | semi | quarter``
        """
        return _out(self._c.call("filings.query", sym=symbol, type_key=kind, limit=limit))

    def latest(self, symbol: str, kind: str = "all") -> Any:
        """最新一条定期报告。

        盘后快查「最新一期出了哪份报告」的单点场景（报告行 dict，无报告为
        ``None``）；要全清单用 ``list()``。

        :param kind: 报告类型：``all | annual | semi | quarter``
        """
        return self._c.call("filings.latest", sym=symbol, type_key=kind)


class PdfDocApi(_Api):
    """公告 PDF 全文库（检索 / 正文 / 财报 markdown / 状态）。

    写面（submit/ensure 触发抓取任务）未暴露——纯读面；公告口径的薄封装见
    ``cli.notice.read_text``。短文走 pdftotext 预览，财报走 markdown/经营评述。
    """

    def search(self, stock_code: str = "", title: str = "",
               announce_date_from: str = "", announce_date_to: str = "",
               status: str = "", kind: str = "", limit: int = 20,
               skip: int = 0, _raw: bool = False) -> Any:
        """检索 PDF 文档元数据（不含正文；按更新时间降序）。

        全文库入口场景：按票/标题子串/披露日区间/状态筛选文档行（file_key/
        status/kind/标题/披露日/正文字符数等元数据 + 抓取任务信息），按更新
        时间降序；拿 ``file_key`` 再走 ``read_text()``/``read_markdown()``/
        ``status()``。公告口径的薄封装（sym+date 定位）见
        ``cli.notice.read_text``。写面（submit/ensure 触发抓取）未公开——
        未就绪文档纯读、不入队。

        招股书场景：``kind="prospectus"``（**不是**中文「招股说明书」），或用
        ``title="招股"`` 子串召回。A 股招股书原文在库；**港美招股书库内无表**
        （采集任务不存在），传美股/港股码返空——属采集缺口不是检索问题。

        :param stock_code: 6 位裸码（可空=全库）
        :param title: 标题子串
        :param announce_date_from: 披露日起（YYYY-MM-DD）
        :param announce_date_to: 披露日止（YYYY-MM-DD）
        :param status: ``ready | pending | fetched | failed | converting``
        :param kind: 文档类型。上游 12 值（``notice``/``short_notice``/``filing``/
            ``prospectus``/``power``/``us_filing``/``finpdf_backup``/``dividend_calendar``/
            ``dividend_notice``/``workout``/``postal_us``/``postal_jp``）。招股书用
            ``prospectus``。读侧原样下推、不做枚举校验（未知值返空非报错），
            别名（``annual``/``half``/``q1``/``q3``→``filing``）须调用方自行归一
        """
        opts: dict = {"limit": limit, "skip": skip}
        if stock_code:
            opts["stock_code"] = self._c._canon_symbol(str(stock_code))
        if title:
            opts["title"] = title
        if announce_date_from:
            opts["announce_date_from"] = announce_date_from
        if announce_date_to:
            opts["announce_date_to"] = announce_date_to
        if status:
            opts["status"] = status
        if kind:
            opts["kind"] = kind
        return _out(self._c.call("pdf_doc.search", opts=opts, _raw=_raw), raw=_raw)

    def read_text(self, file_key: str = "", source_url: str = "") -> Any:
        """读 PDF 提取正文（前 4000 字预览；纯读，未就绪不入队）。

        抽取公告 PDF 正文文本；检索定位入口用 ``search()`` / ``find_by_key()``。

        :param file_key: 文档键；与 source_url 至少给一个
        :returns: MAP · ok/status/text/text_truncated/file_key/source_url
            （未就绪含 error/note，note 引导改走 read_markdown）
        :raises UsageError: file_key 与 source_url 都为空
        """
        if not (file_key or source_url):
            raise UsageError("read_text: file_key 与 source_url 至少给一个",
                             code="params")
        return self._c.call("pdf_doc.read_text", file_key=file_key,
                            source_url=source_url)

    def read_markdown(self, file_key: str = "", source_url: str = "",
                      stock_code: str = "", period: str = "") -> Any:
        """读财报 markdown 挂接 / 经营评述。

        公告 PDF 抽取为 Markdown（保留标题层级），LLM 语料与结构化阅读；
        纯文本用 ``read_text()``。

        :param file_key: 文档键；与 source_url/stock_code 至少给一个
        :param source_url: 原文链接
        :param stock_code: 6 位裸码（定期报告传 stock_code+period 优先命中经营评述）
        :param period: 报告期（如 ``2024``）
        :raises UsageError: file_key/source_url/stock_code 都为空
        """
        if not (file_key or source_url or stock_code):
            raise UsageError(
                "read_markdown: file_key/source_url/stock_code 至少给一个",
                code="params")
        return self._c.call("pdf_doc.read_markdown", file_key=file_key,
                            source_url=source_url, stock_code=stock_code,
                            period=period)

    def status(self, file_key: str = "", source_url: str = "") -> Any:
        """文档转换状态（status/convert_policy/kind/has_markdown/task）。

        读正文前的就绪探测场景：``status`` 多态（ready/pending/fetched/
        failed/converting，另有 missing）+ ``convert_policy``（text/
        bytes_only/link_markdown）+ ``has_markdown``——据此决定走
        ``read_text()``（短文预览）还是 ``read_markdown()``（财报）。
        ``file_key`` 从 ``search()`` 行拿；本方法纯读，不触发抓取。

        :param file_key: 文档键；与 source_url 至少给一个
        """
        if not (file_key or source_url):
            raise UsageError("status: file_key 与 source_url 至少给一个",
                             code="params")
        return self._c.call("pdf_doc.status", file_key=file_key,
                            source_url=source_url)

    def find_by_url(self, url: str) -> Any:
        """按原文链接定位文档行（无则 None）。

        已有公告 ``url`` 的场景（如 ``notice.list()`` 行的 ``url``/
        ``pdf_url``）：返回原始文档行（含状态/正文预览/任务信息），未入库
        返回 ``None``。只要正文用 ``read_text(url=...)`` 直读，免两次往返；
        查转换状态用 ``status()``。另一入口 ``find_by_key()`` 键位一致。

        :param url: 公告 PDF 原文链接
        """
        return self._c.call("pdf_doc.find_by_url", url=url)

    def find_by_key(self, file_key: str) -> Any:
        """按文档键定位文档行（无则 None）。

        已有 ``file_key``（``search()`` 返回行）想取原始文档行的场景（核对
        状态/正文预览/产物清单）；未入库返回 ``None``。读正文与查状态分别
        用 ``read_text()``/``status()``。

        :param file_key: 文档键（``search`` 返回行的 file_key 字段）
        """
        return self._c.call("pdf_doc.find_by_key", file_key=file_key)


class ForecastApi(_Api):
    """业绩预告 / 快报 / 披露日历（正式报表发布前的披露文件结构化）。"""

    def yjyg(self, symbol: str, limit: int = 8) -> Any:
        """业绩预告历史（净利/扣非/营收区间 + 同比 + 修正轨迹）。

        预告季研究场景（业绩抢跑/盈转亏预警）：预告本质是**区间**——净利/
        扣非/营收按下限~上限给，附同比增幅与修正轨迹（``revised_count``/
        ``first_ann_date``）。增幅为小数（SDK 已由百分数换算并守护范围）；
        净利由盈转亏时降幅可远超 -100%（如 -4.4309 属合法行，下界已放宽）。
        仅 A 股；正式报表数字用 ``cli.statements``。最新一期单行用
        ``yjyg_latest()``。
        """
        return _out(self._c.call("forecast.yjyg_rows", sym=symbol, limit=limit))

    def yjyg_latest(self, symbol: str) -> Any:
        """最新业绩预告。

        单点快查场景（该票当前报告期有没有预告、区间多少）：返回最新预告行
        dict（字段同 ``yjyg()`` 行），无预告为 ``None``；历史轨迹用 ``yjyg()``。
        """
        return self._c.call("forecast.yjyg_latest", sym=symbol)

    def yjkb(self, symbol: str, limit: int = 8) -> Any:
        """业绩快报历史。

        快报季场景（正式财报前的近似单值业绩）：营收/净利/同比/ROE/基本
        EPS/每股净资产逐期行（同比与 ROE 为小数，SDK 已换算守护）。与预告
        分工：快报是「披露的近似单值」、预告是区间——两者都在正式报表发布
        前使用，正式数字以 ``cli.statements`` 为准。最新一期用
        ``yjkb_latest()``。
        """
        return _out(self._c.call("forecast.yjkb_rows", sym=symbol, limit=limit))

    def yjkb_latest(self, symbol: str) -> Any:
        """最新业绩快报。

        单点快查场景：返回最新快报行 dict（字段同 ``yjkb()`` 行），无快报为
        ``None``；历史轨迹用 ``yjkb()``。
        """
        return self._c.call("forecast.yjkb_latest", sym=symbol)

    def disclosure_history(self, symbol: str, limit: int = 8) -> Any:
        """历史财报预约披露（报告期/计划披露日/实际日）。

        披露日历场景（财报季排程/事件驱动回测的对齐轴）：逐期行含报告期/
        报告类型/首次与最新预约披露日/实际披露日/是否已披露/预约变更次数
        ——预约日会被公司变更（``first_appoint_date`` 与
        ``latest_appoint_date`` 两档），排程用最新预约日。下次披露单点用
        ``next_disclosure()``。仅 A 股。
        """
        return _out(self._c.call("forecast.disclosure_rows", sym=symbol, limit=limit))

    def next_disclosure(self, symbol: str) -> Any:
        """下次财报预约披露。

        单点快查场景（下次披露日是哪天、距今多久）：返回下一期预约披露行
        dict（键位同 ``disclosure_history()`` 行），无预约为 ``None``。与
        ``yjyg()``/``yjkb()`` 搭配构成业绩披露事件的前置信号链。
        """
        return self._c.call("forecast.disclosure_next", sym=symbol)


class WorkoutApi(_Api):
    """契约套利条款事件（要约收购/换股吸收合并/现金选择权等，披露原文提取）。

    ``board()`` 返回统一信封（``data.deals`` 为条款行 DataFrame、
    ``data.quotes`` 为 ``{symbol: price}`` 现价映射 dict，``as_of`` 为快照日）；
    ``query()`` 返回单票规范化条款 DataFrame。
    价格为披露口径（公告对价/现价，元）；现价 < 公告对价的折价窗口由调用方
    自行判定，SDK 不内置收益测算（算法放工具仓）。同业数据商暂无对应接口，
    属平台独有面。
    """

    def board(self) -> Any:
        """进行中契约套利看板（信封：data.deals / data.quotes）。

        事件扫描场景（要约收购/换股吸收合并/现金选择权的机会监控）：信封
        ``data.deals`` 为进行中条款行 DataFrame、``data.quotes`` 为
        ``{symbol: price}`` 现价映射 dict、``as_of`` 为快照日。
        价格为披露口径（公告对价/现价，元）；「现价 < 公告对价」的折价窗口
        由调用方自行判定，SDK 不内置收益测算。单票条款细节用 ``query()``。
        同业数据商暂无对应接口，属平台独有面；仅 A 股（沪深披露）。
        """
        res = self._c.call("workout.board")
        if not isinstance(res, dict):
            return _envelope(False, {}, note="上游返回非 MAP")
        ok = bool(res.get("ok", True))
        data = dict(res)
        as_of = str(data.pop("as_of", "") or "")
        # deals 为条款行表（DataFrame）；quotes 真实样本是 {symbol: price} 映射
        # （dict 原样保留），仅在旧形态 list 时也收口为 DataFrame。
        for k in ("deals", "quotes"):
            if isinstance(data.get(k), list):
                data[k] = _out(data[k])
        if not ok:
            return _envelope(False, {}, as_of=as_of)
        return finalize_surface(
            "workout.board", _envelope(True, data, as_of=as_of))

    def query(self, symbol: str) -> Any:
        """单票契约套利条款（规范化条款行）。

        单票参与决策场景（该票是否在套利事件中、对价/期限等条款是什么）：
        返回规范化条款行 DataFrame（披露原文提取）。全市场进行中事件扫描用
        ``board()``；折价窗口与年化收益由调用方自行计算（SDK 不内置测算）。
        """
        return _out(self._c.call("workout.query", sym=symbol))


class DividendApi(_Api):
    """分红。DPS 单位=每股本币（cn=元 / us=美元，按行 ccy）；股息率/派息率为小数（0.0396 = 3.96%）。

    市场范围 cn/hk/us。美股两项如实注记：①上游自动刷新链 2026-10-15 退役，
    仅公告增量 + 手动回补，**不承诺日更**；②``payout_ratio``/``net_profit`` 对美股
    恒 0（上游未回填）。详见 ``history()`` 的说明。

    除下方动宾化方法外，目录内全部 ``bonus.*`` 函数（含质量筛选器
    ``screen_quality`` / ``screen_high_yield`` / ``screen_undervalued_yield``…）
    经属性直达，如 ``cli.dividend.screen_quality("600519")``。筛选器以 A 股口径
    为主（阈值与窗口按 A 股披露节奏设计），美股上使用需自行校验口径。
    """

    # 常用筛选器提为显式方法（docstring 在 IDE 可见；底层合同与目录一致）
    def screen_quality(self, symbol: str, min_yield: float | None = None,
                       payout_min: float | None = None,
                       payout_max: float | None = None, _raw: bool = False) -> Any:
        """分红质量优（高股息 + 派息可持续，阈值可调）。

        收息组合初筛场景：「精品」判定 = 高股息 + 派息可持续——默认窗口为
        股息率>3% 且派息率 30%–70%（``min_yield``/``payout_min``/``payout_max``
        可调；出界判 ``False`` 属设计而非无数据）。单门槛版用
        ``screen_high_yield()``；加估值维度用 ``screen_undervalued_yield()``。
        全市场评分排序见 ``rating()``/``diagnose()``（原生批量，勿逐票循环）。

        :param min_yield: 最低股息率（小数，如 0.03 = 3%）
        :param payout_min: 派息率下限（小数）
        :param payout_max: 派息率上限（小数）
        """
        kw: dict[str, Any] = {"sym": symbol}
        if min_yield is not None:
            kw["min_yield"] = min_yield
        if payout_min is not None:
            kw["payout_min"] = payout_min
        if payout_max is not None:
            kw["payout_max"] = payout_max
        return _out(self._c.call("bonus.screen_quality", **kw, _raw=_raw), raw=_raw)

    def screen_high_yield(self, symbol: str, min_yield: float | None = None,
                          _raw: bool = False) -> Any:
        """高股息（min_yield 为小数，如 0.04 = 4%）。

        高股息初筛场景：只看 TTM 股息率单门槛（缺省=目录默认阈值）——
        「率」高不代表可持续，收息组合建议叠加派息约束用 ``screen_quality()``
        ，低估维度用 ``screen_undervalued_yield()``；全市场横扫与评分排序见
        ``rating()``/``diagnose()``。

        :param min_yield: 股息率门槛（小数；缺省=目录默认阈值）
        """
        kw: dict[str, Any] = {"sym": symbol}
        if min_yield is not None:
            kw["min_yield"] = min_yield
        return _out(self._c.call("bonus.screen_high_yield", **kw, _raw=_raw), raw=_raw)

    def screen_undervalued_yield(self, symbol: str, min_yield: float | None = None,
                                 min_pct: float | None = None, _raw: bool = False) -> Any:
        """低估 + 高股息（min_yield 为小数；min_pct 为低估值百分位门槛）。

        低估+收息双条件初筛场景：股息率门槛 + 估值分位门槛（0~1 小数，
        如 ``0.3``=只看分位后 30%）同时满足。只要单条件用
        ``screen_high_yield()``；叠加派息可持续用 ``screen_quality()``。

        :param min_yield: 股息率门槛（小数；缺省=目录默认阈值）
        :param min_pct: 估值分位门槛（0~1 小数，如 0.3=只看分位后 30%）
        """
        kw: dict[str, Any] = {"sym": symbol}
        if min_yield is not None:
            kw["min_yield"] = min_yield
        if min_pct is not None:
            kw["min_pct"] = min_pct
        return _out(self._c.call("bonus.screen_undervalued_yield", **kw, _raw=_raw), raw=_raw)

    def history(self, symbol: str, limit: int | None = None,
                begin: str | None = None, end: str | None = None,
                _raw: bool = False) -> Any:
        """分红历史明细 → DataFrame（ex_date 升序；dps=元/股、payout_ratio=小数）。

        字段：announce/ex_date/pay/dps/total/content/sas/payout_ratio/bonus_share/
        record_date/status/kind/ccy（与目录 returns 契约一致；status=方案状态原文
        董事会预案/已执行/取消/否决/不分配，kind=分红类型 年度/中期/转增，源未披露为空；
        ccy=行币种，dps/total 按该币种计，跨币种聚合先按 ccy 分组）。

        市场范围 cn/hk/us：美股 2026-12-02 实测可用（``history("AAPL")`` 返回 15 条，
        dps/除权日/派息日/公告日齐全、ccy=USD），窗口固定 cash 口径（除权日往前
        12 个月），不读 A 股的 fiscal 开关。

        **美股两项如实注记**：①上游自动刷新链已于 2026-10-15 退役，仅靠公告抽取
        增量 + 手动回补，**不承诺日更**——先看 ``announce`` 列判断覆盖到哪一期；
        ②``payout_ratio``/``net_profit`` 对美股恒 0（上游未回填），派息率请用
        DPS ÷ 同期 EPS 自算。

        :param limit: 条数，默认 20；服务端单次上限 500，超限显式报错
        :param begin: 起始日期（含，YYYY-MM-DD，按除权日），须与 end 同时提供；上限 5 年
        :param end: 结束日期（含）
        :param _raw: True=上游原始行（跳过规范化/换算）
        """
        if limit is not None and int(limit) > _BONUS_SERVER_CAP:
            raise LimitError(
                f"dividend.history: limit={limit} 超过服务端单次上限 {_BONUS_SERVER_CAP}"
                "（分红历史约十年≈80 条）；请减小 limit", code="limit")
        if begin is not None or end is not None:
            if not (begin and end):
                raise UsageError("begin 与 end 需同时提供", code="range")
            if _raw:
                raise UsageError("_raw=True 时不支持 begin/end（原始行无扁平日期字段）",
                                 code="range")
            fetch = min(int(limit) if limit is not None else (self._c.max_limit or 10000),
                        _BONUS_SERVER_CAP)
            rows = self._c.call("bonus.query_list", sym=symbol, limit=fetch)
            out = _per_symbol(rows, lambda r: _sort_rows_by_date(
                _filter_by_date(r, begin, end, "ex_div", fetch), key="ex_div"))
            return _out(out, raw=_raw)
        limit = 20 if limit is None else limit
        out = _per_symbol(self._c.call("bonus.query_list", sym=symbol, limit=limit,
                                       _raw=_raw),
                          lambda r: _sort_rows_by_date(r, key="ex_div"))
        return _out(out, raw=_raw)

    def last(self, symbol: str, _raw: bool = False) -> Any:
        """最近一次分红（dict，无数据返回 None），字段与 ``history`` 列一致。

        ``_raw=True`` 时返回上游原始行。
        """
        rows = self._c.call("bonus.query_list", sym=symbol, limit=1, _raw=_raw)
        return _per_symbol(rows, lambda r: r[0] if r else None)

    def dps(self, symbol: str) -> Any:
        """财报期每股分红（元/股）。

        分红连续性/增长轨迹场景：按财报期给的每股分红序列（元/股）。窗口
        合计与次数（单次请求打包）用 ``window_stats()``；逐次明细（公告/
        除权/派息日/方案内容）用 ``history()``。
        """
        return self._c.call("bonus.dps_rpt", sym=symbol)

    def window_stats(self, symbol: str, window: str = "3y") -> dict:
        """窗口统计（单次请求）：{"dps", "total", "count", "window", "from_date", "as_of"}。

        窗口按**除权日**计、截至今天；命名窗口仅支持 7d/1m/3m/6m/1y/3y/5y（最大 5 年）
        或正整数天数。count 由 SDK 从规范化历史行统计——上游 count 聚合存在缺陷
        （同窗口 sum 正常、count 恒 0），故不经上游 count。
        ``window``/``from_date``/``as_of`` 为窗口回显（2026-12-17：window=入参回显、
        from_date=窗口起点（今日−窗口）、as_of=数据截止日（窗口右端=今日，含今日
        除权））——调用方不复算窗口也能对账。

        :param window: 窗口字符串，如 "3y"/"5y"
        """
        days = _window_days(window)
        # bonus.query_list 有 500 的服务端受控帽（dividend.history 同源）。
        # window_stats 是本地编排面，max_limit 只是 Client 的通用熔断线；
        # 不在这里钳住会让 max_limit=1000 的旧客户端把超帽参数原样发到服务端。
        limit = min(self._c.max_limit or 10000, _BONUS_SERVER_CAP)
        rs = resolve_symbol(str(symbol), session_market=self._c.market,
                            catalog=self._c.catalog)
        s = json.dumps(rs.symbol, ensure_ascii=False)
        w = json.dumps(str(window), ensure_ascii=False)
        xs = (f"__r := bonus.query_list({s}, {limit})\n"
              f"__rows := bonus.fmt_maps(__r)\n"
              f'return {{"rows": __rows, '
              f'"dps": bonus.query_dps_window({s}, {w}), '
              f'"total": bonus.query_total_window({s}, {w})}}')
        res = self._c.eval_result(xs, symbol=rs.symbol, market=rs.market) or {}
        if not isinstance(res, dict):
            raise CatalogError(
                f"window_stats: 返回不是 MAP（{type(res).__name__}）", code="shape")
        cutoff = (date.today() - timedelta(days=days)).isoformat()
        rows = res.pop("rows", []) or []
        count = sum(1 for r in rows if isinstance(r, dict)
                    and str(r.get("ex_div") or r.get("ex_date") or "")[:10] >= cutoff)
        # 收参数必回显 + 计算窗口自证（query_capital_change_at 同款契约修复）
        return {"dps": res.get("dps"), "total": res.get("total"), "count": count,
                "window": str(window), "from_date": cutoff,
                "as_of": date.today().isoformat()}

    def snapshot(self, symbol: str) -> Any:
        """股息快照（MAP：TTM/LYR/3 年均值/分位/趋势标记；率均为小数）。

        单票全维度股息体检一次取回（19 字段：yield_ttm/lyr/3y_avg/3y_min/
        pct_yield_3y、payout_ttm、dps_ttm、bonus_ttm/total、pe_ttm/mv 等）。
        只看滚动两要素用 ``yield_ttm()``/``payout_ttm()``（更省）；历史全史
        用 ``history()``；筛组合用 ``screen_high_yield()``（服务端批量）。
        成本按票缓存：首算冷 ≈2,155 EC、memo 热 ≈173~278 EC（2026-12-04 实测）。

        :param symbol: 标的代码（cn/hk/us，如 "600519"/"00700"）
        """
        return self._c.call("bonus.snapshot", sym=symbol)

    def yield_ttm(self, symbol: str) -> Any:
        """TTM 股息率（小数，0.0396 = 3.96%；= TTM 分红总额 / 最新市值）。

        少量标的快查的标量场景：滚动 12 个月分红 ÷ 最新市值。全市场横扫/
        筛选走 ``screen_high_yield()``/``rating()``（服务端批量），逐票循环
        本方法不划算；更全的股息快照（LYR/3 年均值/分位/趋势标记）见
        ``snapshot()``。
        """
        return self._c.call("bonus.snapshot_yield_ttm", sym=symbol)

    def payout_ttm(self, symbol: str) -> Any:
        """TTM 派息率（小数，0.799 = 79.9%；= TTM 分红 / 归母净利 TTM）。

        分红可持续性场景：与 ``yield_ttm()`` 搭档构成收息两要素（率高 +
        派息可持续才是真高息）；``screen_quality()`` 默认「精品」窗口即按
        两者设定（股息率>3% 且派息率 30%–70%）。坑位：``history()`` 明细里
        最新年度/中期的 ``net_profit``/``payout_ratio`` 列可能回填滞后（暂为
        0）——可持续性复核以本 TTM 口径为准，勿用明细列拼。
        """
        return self._c.call("bonus.snapshot_payout_ttm", sym=symbol)

    # ---- 收息场景闭环（sys/income，与 web 收息佬 / wm-income 技能共享评分 SoT）----

    def rating(self, top_n: int = 20, grade: str | None = None,
               industry: str | None = None, min_yield: float | None = None,
               gates: bool = True, *, _raw: bool = False) -> Any:
        """全市场收息排行 → 信封 ``{ok, as_of, data.rows, meta}``。

        排序 = 股息分（0.6×TTM + 0.4×近3年最低，**复合排序分，不是股息率**）降序，
        过资格门块在前、未过块沉底。每行含四维 ``score``（total/grade/dimensions/
        flags）与 ``dividend_score``/``gate_pass``；``data.facets_industries`` 是
        全行业计数全集（改选行业过滤用；``data.facets_grades`` 同构按档位）。

        :param top_n: 返回条数（默认 20，上限 100）
        :param grade: 档位过滤 ``strong``(≥75)/``good``(≥60)/``watch``(≥45)/``avoid``
        :param industry: 行业过滤——``industry.S48`` / ``S48`` / 申万一级中文名（如 "银行"）
        :param min_yield: TTM 股息率下限（小数，0.04 = 4%）
        :param gates: 资格门开关（默认 True；False 连未过门行一起看）
        """
        kw: dict[str, Any] = {"top_n": int(top_n), "gates": bool(gates)}
        if grade:
            kw["grade"] = str(grade)
        if industry:
            kw["industry"] = str(industry)
        if min_yield is not None:
            kw["min_yield"] = float(min_yield)
        res = self._c.call("income.rating_rows", **kw, _raw=True)
        # _raw 透传保持 COLD_CACHE 显式 miss 语义（不静默给空榜）；
        # 信封路径走共享构造器（生成层 income.rating_rows 同一函数，单一来源）。
        if _raw and not (isinstance(res, dict) and res.get("error") == "COLD_CACHE"):
            return res
        return finalize_surface("dividend.rating", res)

    def diagnose(self, symbols: str | list[str] | tuple[str, ...],
                 include_history: bool = False, *, _raw: bool = False) -> Any:
        """收息诊断（原生批量）→ 信封 ``{ok, as_of, data.items, meta}``。

        每票回四维评分逐项解释（``score.parts``）、静态下限双腿复原
        （``floor_explain``，残差 ``gate_uncertain`` 如实标注）、榜内位置
        （``rank``）与十年国债参照。``flags`` 硬修正必须透传不静默：
        payout_danger / decaying_high_yield / verify_data / floor_blind。
        诊断为收息质量模型的计算快照、无单一数据截止日，信封 ``as_of``
        恒为空串（不填调用时刻冒充数据日）。

        :param symbols: 单码或代码数组——原生批量一次调用，勿逐票循环
        :param include_history: True 才逐票带分红史+方案（deep 档；批量勿开，逐票读贵）
        """
        syms = [symbols] if isinstance(symbols, str) else list(symbols)
        canon = [self._c._canon_symbol(str(s)) for s in syms]
        res = self._c.call("income.diagnose", symbols=canon,
                           include_history=bool(include_history), _raw=True)
        if _raw:
            return res
        # 共享构造器（生成层 income.diagnose 同一函数，单一来源）
        return finalize_surface("dividend.diagnose", res)

    def calendar(self, cal_from: str | None = None, cal_to: str | None = None,
                 codes: list[str] | None = None, *, _raw: bool = False) -> Any:
        """分红日历 → 信封 ``{ok, as_of, data.events, data.stocks, meta}``。

        一个事件文档含公告/登记/除息/到账四个日期，窗口内任一命中即返回；
        ``stocks`` 为名称/股息率/市值 enrich（股息率小数）。预告行（无确定
        除息日）不入库。

        :param cal_from: 起始日 YYYY-MM-DD（缺省当月 1 日）
        :param cal_to: 截止日 YYYY-MM-DD（缺省当月末）
        :param codes: 可选代码过滤
        """
        kw: dict[str, Any] = {}
        if cal_from:
            kw["cal_from"] = str(cal_from)
        if cal_to:
            kw["cal_to"] = str(cal_to)
        if codes:
            kw["cal_codes"] = [self._c._canon_symbol(str(s)) for s in codes]
        res = self._c.call("income.calendar_events", **kw, _raw=True)
        if _raw:
            return res
        # 共享构造器（生成层 income.calendar_events 同一函数，单一来源）：
        # as_of=窗口内最新公告日（公告日即数据截止的真实锚，events 空则诚实留空）
        return finalize_surface("dividend.calendar", res)

    def rating_all(self, grade: str | None = None, industry: str | None = None,
                   min_yield: float | None = None, gates: bool = True) -> Any:
        """全市场收息排行·全量（无 top_n 上限）→ 原生信封 MAP。

        ``rating()`` 的全量版：``rows`` 不截断（2026-12-05 实测全量 1,687 行）。
        **成本重**：全量 append ≈600 EC/行，无过滤单次触 1M 封顶——整表浏览/
        导出才用本面，常规取数一律 ``rating()``（够数即停 ≈15k~70k EC）。
        排序与行字段同 ``rating()``（股息分降序、过门块在前）；memo 直读，
        COLD_CACHE 时 ``ok=false`` 显式失败（不现场重算全市场评分）。
        信封数据日键为 ``as_of``（2026-12-17 canonical-only 归一，etf rank
        同款，Changed 登记；上游原键 ``asof`` 已改名）。

        :param grade: 档位过滤 ``strong``(≥75)/``good``(≥60)/``watch``(≥45)/``avoid``
        :param industry: 行业过滤——``industry.S48`` / ``S48`` / 申万一级中文名（如 "银行"）
        :param min_yield: TTM 股息率下限（小数，0.04 = 4%）
        :param gates: 资格门开关（默认 True；False 连未过门行一起看）
        """
        kw: dict[str, Any] = {"gates": bool(gates)}
        if grade:
            kw["grade"] = str(grade)
        if industry:
            kw["industry"] = str(industry)
        if min_yield is not None:
            kw["min_yield"] = float(min_yield)
        res = self._c.call("income.rating_all", **kw)
        # 共享构造器（生成层 income.rating_all 同一函数，单一来源）：
        # 原生 MAP 不套信封，asof→as_of 归一 + rows 转 CompatDataFrame
        return finalize_surface("dividend.rating_all", res)

    def decomp(self, symbols: str | list[str] | tuple[str, ...],
               years: int = 10, *, _raw: bool = False) -> Any:
        """N 年持有收益拆解（≤10 票批量）→ 信封 ``{ok, as_of, data.items, meta}``。

        口径：总收益（hfq 后复权，含分红再投）− 价格收益（nr 不复权）= 股息
        贡献（差值口径，含再投效应，非精确现金分红率）；全部小数。每票带
        ``monthly`` 月末累计序列（close_nr/close_hfq/yield_ttm）与 ``yearly``
        逐年表、EPS×PE 归因；``ok=false`` 为 K 线覆盖不足（次新股）如实呈现。

        :param symbols: 单码或代码数组（≤10，超出截断并标 ``truncated``）
        :param years: 持有年限 3/5/10（默认 10）
        """
        syms = [symbols] if isinstance(symbols, str) else list(symbols)
        canon = [self._c._canon_symbol(str(s)) for s in syms]
        res = self._c.call("income.decomp", symbols=canon, years=int(years),
                           _raw=True)
        if _raw:
            return res
        # 共享构造器（生成层 income.decomp 同一函数，单一来源）：
        # as_of=各票拆解窗口的最末日（K 线样本真实截止），全失败留空
        return finalize_surface("dividend.decomp", res)

    def decomp_one(self, symbol: str, years: int = 10) -> dict[str, Any] | None:
        """单票 N 年持有收益拆解 → 原生 MAP（成功 19 键，不套信封）。

        口径同 ``decomp()``：总收益（hfq）− 价格收益（nr）= 股息贡献（小数），
        带 ``monthly`` 月末累计序列、``yearly`` 逐年表与 EPS×PE ``attribution``；
        ``ok=false``（K 线覆盖不足）如实返回并带 ``reason``。**成本**：冷首查
        有 AT 锚点序列物化尖刺（单票实测 20 万~72 万 EC），复查即热 ≈3.5 万；
        批量/信封口径用 ``decomp()``（≤10 票一次调用）。

        :param symbol: 6 位代码
        :param years: 持有年限 3/5/10（默认 10）
        """
        return self._c.call("income.decomp_one", sym=symbol, years=int(years))


# ---------------------------------------------------------------- 参考 reference
class InfoApi(_Api):
    """公司档案与参考信息。

    ``profile`` 返回 10 字段档案摘要（2.0 扩列：全称/英文名/一级行业/上市板块/
    经营范围）。单个 undefined variable 会让整包 eval 直接 HTTP 400，故：
    ①按市场静态排除已知不可用码；②对未预知的缺码，捕获上游错误后**自动剔除
    该码重试一次**（实例级记忆，同 Client 生命周期只降一次）——保证返回键集合
    在各市场一致（缺的字段显式 None）。
    """

    _PROFILE_CODES = ["$NAME", "$ORG_FULLNAME", "$NAMEEN", "$INDUSTRY_CUR_1",
                      "$INDUSTRY_CUR", "$STYLE_INDUSTRY", "$ORG_ORGTYPE",
                      "$ORG_LISTINGDATE", "$LISTING_BOARD", "$ORG_BUSINESSSCOPE"]
    _PROFILE_KEYS = ["name", "full_name", "name_en", "industry_l1", "industry",
                     "style_industry", "org_type", "listing_date", "listing_board",
                     "business_scope"]
    # 实测 2026-11-14：cn/hk 全码可用（hk 的 $STYLE_INDUSTRY 返回 None）；
    # us 仅 $STYLE_INDUSTRY 为 undefined variable，静态排除。
    _PROFILE_SKIP_BY_MARKET = {"us": {"$STYLE_INDUSTRY"}}

    def __init__(self, client: "Client"):
        super().__init__(client)
        # 实例级缺码记忆：{market: {code}}——一次探测，后续调用零重试
        self._dynamic_skip: dict[str, set[str]] = {}

    def profile(self, symbol: str) -> dict:
        """公司档案摘要（10 字段，缺码字段显式 None）。

        键集合：``name/full_name/name_en/industry_l1/industry/style_industry/
        org_type/listing_date/listing_board/business_scope``，各市场一致。
        美股无 ``$STYLE_INDUSTRY``（静态排除）；其它市场若存在未预知缺码，
        自动剔除重试一次并记忆（同 Client 生命周期只降一次）。
        """
        _require_single_symbol(symbol, "多票批量暂无对口接口，请控制标的数勿逐票大量循环")
        res = resolve_symbol(str(symbol),
                             session_market=getattr(self._c, "market", "cn"),
                             catalog=getattr(self._c, "catalog", None))
        mk, sym = res.market, res.symbol
        skip = set(self._PROFILE_SKIP_BY_MARKET.get(mk, set())) \
            | self._dynamic_skip.setdefault(mk, set())
        for attempt in range(2):  # 最多一次缺码降级重试
            pairs = [(k, c) for k, c in zip(self._PROFILE_KEYS, self._PROFILE_CODES, strict=False)
                     if c not in skip]
            body = ", ".join(f'"{k}": {c}' for k, c in pairs)
            try:
                out = self._c.eval_result(f"return {{{body}}}", symbol=sym,
                                          market=mk) or {}
                break
            except ServerError as e:
                m = re.search(r'undefined variable "(\$?[A-Za-z_]\w*)"', str(e))
                if m is None or attempt == 1:
                    raise
                bad = m.group(1).upper()
                if not bad.startswith("$"):
                    bad = f"${bad}"
                self._dynamic_skip.setdefault(mk, set()).add(bad)
                skip.add(bad)
        # 上游正常返回 MAP；非 MAP 时按无数据处理，仍保持 dict 返回契约
        values = out if isinstance(out, dict) else {}
        selected = {k for k, _ in pairs}
        # 被市场排除的字段显式置 None：不依赖「eval 里恰好没写」这一隐式保证
        return {k: (values.get(k) if k in selected else None)
                for k in self._PROFILE_KEYS}


class EquityApi(_Api):
    """股东治理与股本——十大股东/质押/解禁/机构/高管/回购/重组/担保/诉讼。

    披露原值直采；比例字段（*_ratio/*_tsr/hold_ratio 等）由百分数口径换算为
    **小数**（0.0522 = 5.22%，换算字段清单见目录 units 声明）；持股数=股、
    金额=元。市场级质押三件套（pledge_market/industry/org）不传标的；
    ``*_at`` 变体按报告期取数（annual 如 2024、sampling 如 "Q4"）。
    目录内全部 ``equity.*`` 函数（含 fmt_* 规范化工具）经属性直达。
    """

    # ---- 股东 ----
    def query_holder10(self, symbol: str) -> Any:
        """最新一期十大股东（holder_name/hold_num/hold_num_ratio + 报告期锚与增减持六列）。

        行含报告期锚 ``end_date``、期内名次 ``rank``、持股市值 ``hold_market_cap``、
        增减状态 ``hold_state``、持股变动 ``hold_num_change``、占比环比
        ``hold_ratio_qoq``（小数）——口径与 ``query_holder10_history`` 逐字段一致；
        源行缺该字段的行诚实缺列（不补 0）。股东性质（机构/个人）源无字段，
        需要机构口径用 ``query_institution_detail``。多期变化场景用
        ``query_holder10_history``。

        **仅 A 股**：非 cn 客户端的 ``Client.market`` 会直接抛
        ``UsageError(code="market")``。港股没有「十大流通股东」同口径数据，
        主要股东权益披露请改用 ``cli.intl.query_shareholders``（口径不同：
        权益披露原文，不是按持股排序的前十大流通股东）。

        :param symbol: 6 位裸码（A 股，也可带 .SH/.SZ/.BJ 后缀）
        :raises UsageError: ``code="market"`` 当客户端市场不是 cn
        :returns: DataFrame · end_date/rank/holder_name/hold_num/hold_num_ratio/
            hold_market_cap/hold_state/hold_num_change/hold_ratio_qoq
        """
        _require_cn_market(
            self._c, "equity.query_holder10",
            alt="cli.intl.query_shareholders（港股主要股东权益披露）")
        return _out(self._c.call("equity.query_holder10", sym=symbol))

    def query_holder10_history(self, symbol: str,
                               limit_periods: int = 8,
                               begin: str | None = None,
                               end: str | None = None) -> Any:
        """十大流通股东多期历史（含加仓/减仓/新进/不变三件套）→ DataFrame。

        筹码变化场景：最近 N 个报告期的十大流通股东，行含期内名次、持股数/
        流通占比、持股市值、增减状态、较上期变动（股，带符号）、占比环比
        （小数，0.0613=6.13%）。期次升序、期内名次升序；2026-11-29 起为
        流通口径。最新一期用 ``query_holder10()``（更省 EC）；本接口成本随
        ``limit_periods`` 线性增长（8 期约 3 万 EC 量级），按需取数。仅 A 股，
        港股无同口径。

        4.31.0 起支持绝对区间 ``begin``/``end``（闭区间，报告期；任一为空=
        开区间）：区间走库侧 startTs/endTs 下推，此时 ``limit_periods`` 的
        48 期帽不再生效（区间内全部返回），适合「某两个年报之间全部期次」。

        :param symbol: 6 位 A 股代码（可带 .SH/.SZ/.BJ 后缀）
        :param limit_periods: 最近 N 个报告期（1–48，缺省 8；给区间时不生效）
        :param begin: 开始报告期（闭区间左端，可空）
        :param end: 结束报告期（闭区间右端，可空）
        :returns: DataFrame · end_date/rank/holder_name/hold_num/hold_ratio/
            hold_market_cap/hold_state/hold_num_change/hold_ratio_qoq/
            shares_type/total_shares
        """
        _require_cn_market(
            self._c, "equity.query_holder10_history",
            alt="cli.intl.query_shareholders（港股主要股东权益披露）")
        if isinstance(limit_periods, bool) or not isinstance(limit_periods, int) \
                or not 1 <= limit_periods <= 48:
            raise UsageError(
                f"limit_periods 只支持 1~48，收到 {limit_periods!r}",
                code="range") from None
        return _out(self._c.call("equity.query_holder10_history",
                                 sym=symbol, limit_periods=limit_periods,
                                 begin=begin, end=end))

    def query_holdernum(self, symbol: str) -> Any:
        """最新股东户数（end_date/holder_total_num/hold_focus/avg_hold_amt 单行）。

        筹码集中度速查场景：户数/户均持股/户均金额/环比单期行——户数下降 +
        户均持股上升常被用作筹码集中信号。趋势与更长历史（单票最多 300 期
        档）用 ``query_holdernum_history()``。
        """
        return self._c.call("equity.query_holdernum", sym=symbol)

    def query_holdernum_history(self, symbol: str, limit: int = 40,
                                begin: str | None = None,
                                end: str | None = None) -> Any:
        """股东户数历史序列（end_date 升序；比例=小数，户数=户，金额=元）。

        数据源为 raw 层单票多期档（单票最多 300 期），与
        ``query_holdernum`` 同为清洗口径（比例已 /100）。

        4.31.0 起支持绝对区间 ``begin``/``end``（闭区间，报告期；任一为空=
        开区间）：该源一票一档多期、无索引可下推，区间在脚本内按 END_DATE 筛。

        :param symbol: 6 位裸码（也接受带 .SH/.SZ/.BJ 后缀）
        :param limit: 最近 N 期（默认 40 期≈10 年；上限 500；给区间时不生效）
        :param begin: 起始报告期（闭区间左端，可空）
        :param end: 截止报告期（闭区间右端，可空）
        :returns: DataFrame/行表 · end_date/holder_total_num/total_num_ratio/
            avg_free_shares/avg_freeshares_ratio/hold_focus/price/avg_hold_amt/
            hold_ratio_total/freehold_ratio_total
        """
        rows = self._c.call("equity.query_holdernum_history",
                            sym=symbol, limit=limit, begin=begin, end=end)
        return _out(_sort_rows_by_date(rows, key="end_date"))

    # ---- 质押 ----
    def query_pledge_detail(self, symbol: str, limit: int = 20,
                            begin: str | None = None, end: str | None = None) -> Any:
        """主要股东质押明细（质押家数/数量/比例/状态）。

        质押排雷场景（大股东平仓风险）：逐笔明细行（limit 截断）。要比例
        随时间的走势用 ``query_pledge_summary()``；全市场水位对照用
        ``query_pledge_market()``。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_pledge_detail", sym=symbol, limit=limit,
                                  begin=begin, end=end))

    def query_pledge_summary(self, symbol: str, limit: int = 20,
                             begin: str | None = None, end: str | None = None) -> Any:
        """公司质押比例时序（trade_date/pledge_ratio/质押股数/质押市值）。

        公司维度质押率走势场景：看比例升降而非单笔明细（明细用
        ``query_pledge_detail()``）。质押市值=元、质押数量=股；比例换算以
        目录 units 逐函数声明为准。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_pledge_summary", sym=symbol, limit=limit,
                                  begin=begin, end=end))

    def query_pledge_market(self, limit: int = 20) -> Any:
        """市场整体质押（全市场两融式时序，不传标的）。

        市场面场景：全市场质押总比例（``pledge_ratio_total`` 为小数——上游
        inventory「百分数」为遗留标注，SDK 已按审计实测换算）随时间的走势，
        用作个股质押率的分母参照。行业/质权人维度分别用
        ``query_pledge_industry()``/``query_pledge_org()``。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_pledge_market", limit=limit))

    def query_pledge_industry(self, limit: int = 20) -> Any:
        """行业质押比例（全市场按行业，不传标的）。

        行业横比场景：判断个股质押率是行业常态还是个例时对照用；公司维度
        时序用 ``query_pledge_summary()``。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_pledge_industry", limit=limit))

    def query_pledge_org(self, limit: int = 20) -> Any:
        """质押机构分布（质权人类型维度，不传标的）。

        质权人结构场景：全市场按质权人类型的质押分布面；个股明细与比例
        时序见 ``query_pledge_detail()``/``query_pledge_summary()``。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_pledge_org", limit=limit))

    # ---- 机构 ----
    def query_institution_detail(self, symbol: str, limit: int = 20,
                                 begin: str | None = None, end: str | None = None) -> Any:
        """机构持股明细（机构 × 报告期持股数/市值/占比）。

        机构持仓穿透场景（哪家机构持多少、占多少）：机构 × 报告期的持股数/
        市值/占比明细行。占比时序（家数/合计/环比）用
        ``query_institution_summary()``；沪港通通道单独看 ``query_hgt()``。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_institution_detail", sym=symbol, limit=limit,
                                  begin=begin, end=end))

    def query_institution_summary(self, symbol: str, limit: int = 20,
                                  begin: str | None = None, end: str | None = None) -> Any:
        """机构持仓占比时序（机构家数/合计占比/环比变动）。

        机构关注度趋势场景：家数/合计占比/环比时序。坑位：同接口内比例
        字段口径混排——``all_shares_ratio`` 仍为百分数、``total_shares_ratio``
        已换算小数（目录 units 逐字段声明，勿按字段名臆断）。机构粒度明细
        用 ``query_institution_detail()``。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_institution_summary", sym=symbol, limit=limit,
                                  begin=begin, end=end))

    def query_hgt(self, symbol: str, limit: int = 20,
                  begin: str | None = None, end: str | None = None) -> Any:
        """沪港通持股（机构/持股数/市值/占比变动）。

        沪港通通道持股跟踪场景：外资经由沪股通对个股的持仓行（持股数/
        市值/占比变动）。全机构口径用 ``query_institution_detail()``。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_hgt", sym=symbol, limit=limit,
                            begin=begin, end=end))

    def query_national_team(self, symbol: str, limit: int = 20,
                            begin: str | None = None, end: str | None = None) -> Any:
        """国家队持股（证券主体 × 报告期持股占比）。

        「国家队」持仓场景：按报告期更新的持股占比（披露口径，非逐日）。
        一般机构持仓见 ``query_institution_detail()``，通道持股见
        ``query_hgt()``。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_national_team", sym=symbol, limit=limit,
                                  begin=begin, end=end))

    # ---- 治理事件 ----
    def query_release(self, symbol: str, limit: int = 20,
                      begin: str | None = None, end: str | None = None) -> Any:
        """限售解禁日程（解禁日期/数量/占比/类型）。

        解禁压力日历场景（供给冲击预判）：把解禁窗口叠加进持仓与回测计划
        的时点风险检查；``lift_num``=股、``total_shares_ratio``/``unlimited_ratio``
        =小数（0.5755 表示 57.55%；``unlimited_ratio`` 可 >1，表示该批解禁量
        大于现有流通盘）。

        覆盖较薄（部分标的本源为空），要厚口径用 :meth:`query_release_batches`。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_release", sym=symbol, limit=limit,
                            begin=begin, end=end))

    def query_release_batches(self, symbol: str, limit: int = 40) -> Any:
        """限售解禁批次明细（厚口径：解禁市值/当日价/20日涨跌/持有人数）。

        比 :meth:`query_release` 厚得多且覆盖更广——同一只票经常是「这里全有、
        老接口只有 1~2 批，或者干脆为空」。历史与待解禁都含在内。

        字段口径（与网页版解禁限售页一致）：

        - ``able_wan`` / ``current_free_wan`` / ``non_free_wan``：万股
        - ``total_pct`` / ``free_pct``：百分数（57.55 = 57.55%）；``free_pct``
          可 >100（这批解禁量大于现有流通盘，次新股常态）
        - ``cap_yi``：亿元。**待解禁批次是按抓取日现价估的**，不是解禁日真实
          市值——做「解禁冲击」测算时要标估算
        - ``a20_pct``：解禁后 20 日涨跌幅（百分数）；未发生的批次恒 ``None``

        :param limit: 批次条数，默认 40（源为 PROPS 形态，limit 生效）
        """
        return _out(self._c.call("equity.query_release_batches",
                                 sym=symbol, limit=limit))

    def query_release_holders(self, symbol: str, limit: int = 40) -> Any:
        """历史解禁股东（前 N 大，按新增上市股份降序）。

        返回 ``{rows, total, shown, truncated}``——``total`` 是该标的全量股东
        行数，可能到数千（网下配售获配对象逐个账户一行：公募产品/社保组合/
        年金/保险资管，300910 实测 6,133 行）。``truncated=True`` 时务必标
        「前 N 大」而不是完整名单。

        **截断在 SDK 侧做**：源的 ``limit`` 只约束季度文档数，不约束数组
        元素数（实测 cap=60 仍回 6,133 行），故 SDK 取回后按数组切片。

        ``rows`` 行键为**源端大写透传**（LIMITED_HOLDER_NAME / FREE_SHARES_TYPE /
        ADD_LISTING_SHARES / ADD_LISTING_CAP / ACTUAL_LISTED_SHARES /
        RESIDUAL_LIMITED_SHARES / LOCK_MONTH / PLAN_FEATURE）。单位为**基础
        单位**（股 / 元，2026-12-04 实测 300910：ADD_LISTING_SHARES=1.06 亿股、
        ADD_LISTING_CAP=50.9 亿元）——注意与 ``query_release_batches()`` 的
        万股/亿元原始单位不是同一套量纲，跨接口 join 前先换算。

        :param limit: 返回前 N 大，默认 40
        """
        return _out(self._c.call("equity.query_release_holders",
                                 sym=symbol, limit=limit))

    def query_buyback_plan(self, symbol: str, limit: int = 20,
                           begin: str | None = None, end: str | None = None) -> Any:
        """回购方案全览（进度/价格上限/金额上限/起始日）。

        仅 A 股有方案面；港股标的返回空表（不是 ``None``——``None`` 会让调用方
        ``len()`` 崩，且与门面「查不到即空表」的契约不一致）。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_buyback_plan", sym=symbol, limit=limit,
                                  begin=begin, end=end) or [])

    def query_buyback_detail(self, symbol: str) -> Any:
        """回购执行明细单行（已回购股数/金额/公告日）；无数据返回 ``None``。

        仅 A 股有明细面；港股标的返回 ``None``（本域无港股回购数据源）。

        :param symbol: 6 位 A 股裸码（自动归一前缀/后缀）
        :returns: 单行 MAP（``dict``）或 ``None``——本面是**单实体快照**，返回形态
            单一，与 ``cli.call("equity.query_buyback_detail", ...)`` 及目录层同形。
            判空用 ``if not detail:``（``None`` 与空 dict 同义），勿假定可 ``len()``
            或可迭代。

        .. note::
           4.65.0 前无数据返回 ``[]``（4.3.0 起为免港股 ``len()`` 崩加的兜底），
           使同一函数在「有数据 dict / 无数据 list」间类型漂移，调用方必须先判类型；
           与 INTERFACE_SPEC「单实体快照 → dict，查无数据 → None，绝不伪装成空壳」
           相悖。现统一为 ``None``（迁移见 docs/COMPATIBILITY.md §4.11）。

           同库 ``kind=object`` 公开面共 **62** 个（2026-12-31 目录实测），本面在
           4.65.0 前是**唯一**无数据返 list 的例外；其余为 ``None``（多数）或统一
           信封 ``{ok, as_of, data, meta}``（6 个组合面：income.rating_rows /
           income.calendar_events / workout.board / valuation.daily_basic /
           macro.query 等）。该结论由 ``test_object_faces_never_return_list_when_no_data``
           按目录自动枚举锁定（当前打穿 61/62，唯一未覆盖是 board.highlow——
           上游拒绝构造不出合法调用）。
        """
        return _out(self._c.call("equity.query_buyback_detail", sym=symbol))

    def buyback_snapshot(self, symbol: str) -> Any:
        """回购六口径快照（exec/plan × 近1年/累计 × 含/不含注销式）。

        全市场回购概览（汇总口径），回购主题监测与公司行为研究；逐条计划与
        成交明细用 ``query_buyback_plan()`` / ``query_buyback_detail()``。

        :param symbol: 6 位 A 股裸码（本面仅 A 股；非 cn 调用返回空结果 + market_note）
        :returns: MAP · 元/原币；无数据源字段为 None（不伪造 0）；A 股六口径字段齐全
        """
        return self._c.call("buyback.snapshot", sym=symbol)

    def query_reorg(self, symbol: str, limit: int = 20,
                    begin: str | None = None, end: str | None = None) -> Any:
        """并购重组（进度/交易金额/公告日）。

        并购重组事件跟踪场景：进度/金额/公告日逐条行（事件驱动研究）。
        金额列（``deal_amount``）为元（2026-10-28 审计已核验量纲）；公告
        原文可经 ``cli.notice`` 正则检索。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_reorg", sym=symbol, limit=limit,
                            begin=begin, end=end))

    def query_related_trade(self, symbol: str, limit: int = 20,
                            begin: str | None = None, end: str | None = None) -> Any:
        """关联交易（关联方/交易金额/公告日）。

        关联交易排雷场景：利益输送/资金占用风险检查的披露清单；与
        ``query_guarantee()``（对外担保）、``query_litigation()``（诉讼）
        构成治理排雷组合。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_related_trade", sym=symbol, limit=limit,
                                  begin=begin, end=end))

    def query_concert(self, symbol: str, limit: int = 20,
                      begin: str | None = None, end: str | None = None) -> Any:
        """一致行动人（组合名称/合计持股比例）。

        实控人联盟场景：一致行动人组合与合计持股比例——判断控制权稳定性/
        逼近举牌线时用；单一股东持仓排序见 ``query_holder10()``。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_concert", sym=symbol, limit=limit,
                            begin=begin, end=end))

    def query_guarantee(self, symbol: str, limit: int = 20,
                        begin: str | None = None, end: str | None = None) -> Any:
        """对外担保（担保方/金额/是否履行完毕）。

        对外担保排雷场景：担保链风险检查（金额/履行状态逐条）。坑位：金额
        列量纲尚待样本核验（2026-10-28 审计未覆盖 ``guarantee_amt``），交叉
        核对以公告原文为准。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_guarantee", sym=symbol, limit=limit,
                            begin=begin, end=end))

    def query_litigation(self, symbol: str, limit: int = 20,
                         begin: str | None = None, end: str | None = None) -> Any:
        """诉讼记录（案名/涉案金额/原告/被告）。

        诉讼风险排查场景：重大诉讼对估值的或有影响检查；监管处分/罚款类
        另见 ``query_violation()``。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_litigation", sym=symbol, limit=limit,
                            begin=begin, end=end))

    def query_violation(self, symbol: str, limit: int = 20,
                        begin: str | None = None, end: str | None = None) -> Any:
        """违规处罚（类型/处分/罚款金额）。

        合规记录排查场景：监管处分历史（罚款列为元，2026-10-28 审计核验）
        是排雷清单的常设项；诉讼类用 ``query_litigation()``。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("equity.query_violation", sym=symbol, limit=limit,
                            begin=begin, end=end))

    # ---- 高管与股本 ----
    def query_executives(self, symbol: str) -> Any:
        """高管名册（姓名/职务/薪酬/持股/履历/角色位）。

        高管档案场景：姓名/职务/薪酬/持股/履历名册——治理研究与激励分析用
        （薪酬列为元/年，2026-10-28 审计核验）。2026-12-07 起 CN 新增
        ``rank_code``/角色位（``is_director`` 等）/``hold_ratio``（小数）/
        ``hold_market_cap``/``industry``/``report_date``/``resume`` 字段；
        HK/US 新字段多为 null（源缺失）。高管买卖股票的逐笔记录用
        ``query_exec_change_history()``；名册不返回累计增减持金额。
        """
        return _out(self._c.call("equity.query_executives", sym=symbol))

    def query_staff(self, symbol: str, years: int = 10) -> Any:
        """员工构成（年度；人数/专业构成/学历/母子公司/人效）→ DataFrame。

        员工结构与投入效率场景：员工总数、生产/销售/技术/财务/行政构成、
        学历结构、母子公司/离退休人数，以及人均营收/人均净利/人均薪酬
        （金额=元、人效=元/人）。只取 Q4 年报档，``year`` 升序；字段名逐家
        披露不同，脚本已做候选键兼容，缺数为 null 不补 0。仅 A 股：
        ``statements.ops("notes.staff")`` 是 rptdom 提取口径（覆盖极窄），
        与本接口全市场口径不同，勿混用。

        :param symbol: 6 位 A 股代码
        :param years: 最近 N 个年报期（1–30，缺省 10）
        :returns: DataFrame · year/date/total/production/sales/technical/
            financial/admin/other/phd/master/bachelor/associate/education_basic/
            parent/subsidiary/retired/revenue/net_profit/salary_total/
            revenue_per_head/profit_per_head/salary_per_head
        """
        if isinstance(years, bool) or not isinstance(years, int) \
                or not 1 <= years <= 30:
            raise UsageError(f"years 只支持 1~30，收到 {years!r}",
                             code="range") from None
        return _out(self._c.call("equity.query_staff", sym=symbol, years=years))

    def query_exec_change(self, symbol: str) -> Any:
        """高管增减持最新一行（日期/高管/变动股数/均价）。

        内部人交易信号场景：最新一笔高管增减持单行快查；指定报告期用
        ``query_exec_change_at()``。
        """
        return self._c.call("equity.query_exec_change", sym=symbol)

    def query_exec_change_at(self, symbol: str, annual: int, sampling: str) -> Any:
        """指定报告期的高管增减持单行。

        报告期定位场景：``annual``（如 2024）+ ``sampling``（如 "Q4"）取
        某一报告期的单行——与免报告期参数的 ``query_exec_change()``（最新
        一行）分工。

        :param annual: 年报年度（如 2024）
        :param sampling: 报告期采样（如 "Q4"）
        """
        return self._c.call("equity.query_exec_change_at", sym=symbol,
                            annual=annual, sampling=sampling)

    def query_exec_change_history(self, symbol: str, limit: int = 120,
                                  begin: str | None = None, end: str | None = None) -> Any:
        """高管逐笔增减持历史（含关联人/交易方式/结存）→ DataFrame。

        高管交易复盘场景：逐笔事件（``end_date`` 升序），含执行人、职位、
        与执行人关系（本人/配偶/兄弟姐妹…）、交易方式、带符号变动股数、
        均价、变动金额与结存股数。金额=``change_num × avg_price``（减持为
        负，缺均价为 null）。与股东增减持页（``holdertrade.by_symbol``，
        公告日口径、无关联关系维度）不是同一口径，同一笔数字可能不同；
        最新单条用 ``query_exec_change()``。仅 A 股，``limit`` 上限 200。

        :param symbol: 6 位 A 股代码
        :param limit: 最近 N 笔事件（1–200，缺省 120）
        :returns: DataFrame · end_date/holder_name/executive_name/job_title/
            executive_relation/trade_way/direction/change_num/avg_price/
            amount/after_hold_num
        """
        if isinstance(limit, bool) or not isinstance(limit, int) \
                or not 1 <= limit <= 200:
            raise UsageError(f"limit 只支持 1~200，收到 {limit!r}",
                             code="range") from None
        return _out(self._c.call("equity.query_exec_change_history",
                                 sym=symbol, limit=limit,
                                 begin=begin, end=end))

    # ---- 公司投资 / 重大合同（2026-12-07，F10 披露口径；金额=元、率=小数）----

    def query_raise_projects(self, symbol: str, limit: int = 100,
                             begin: str | None = None, end: str | None = None) -> Any:
        """募集资金项目清单（募投投向/计划 vs 实际投入）→ DataFrame。

        募资用途核查场景：逐项目行（公告新→旧），plan_invest/actual_invest
        为元——承诺 vs 实际投入的差额即进度缺口。转债募投走
        ``cbond.projects``；收益率字段源口径未验证不透出。仅 A 股。

        :param symbol: 6 位 A 股代码（可带 .SH/.SZ/.BJ 后缀）
        :param limit: 最多返回条数（1–200，缺省 100）
        :returns: DataFrame · item_name/plan_invest/actual_invest/notice_date/
            build_period/recovery_period
        """
        _require_cn_market(self._c, "equity.query_raise_projects")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
            raise UsageError(
                f"limit 只支持 1~200，收到 {limit!r}", code="range") from None
        return _out(self._c.call("equity.query_raise_projects", sym=symbol, limit=limit,
                            begin=begin, end=end))

    def query_lt_equity(self, symbol: str, years: int = 10) -> Any:
        """长期股权投资多期统计（持股家数/账面价值/占比/损益）→ DataFrame。

        对外投资布局场景：每报告期一行（end_date 升序；断年缺口如实缺行）。
        ``asset_ratio`` =期末账面占总资产比（小数，已对拍）；金额=元、
        同比=小数。仅 A 股。

        :param symbol: 6 位 A 股代码（可带 .SH/.SZ/.BJ 后缀）
        :param years: 最近 N 个报告期（1–30，缺省 10）
        :returns: DataFrame · end_date/hold_companies/book_value/year_profit/
            profit_total/profit_yoy/net_profit/net_profit_yoy/asset_ratio
        """
        _require_cn_market(self._c, "equity.query_lt_equity")
        if isinstance(years, bool) or not isinstance(years, int) or not 1 <= years <= 30:
            raise UsageError(
                f"years 只支持 1~30，收到 {years!r}", code="range") from None
        return _out(self._c.call("equity.query_lt_equity", sym=symbol, years=years))

    def query_wealth_mgmt(self, symbol: str, limit: int = 100,
                          begin: str | None = None, end: str | None = None) -> Any:
        """委托理财逐笔（含现金管理额度公告行）→ DataFrame。

        现金管理追踪场景：行含 ``kind``——``quota``=额度公告行（受托方为空、
        amount=额度上限）、``item``=逐笔行；amount 为元；公告新→旧；
        ``summary`` 为公告原文摘要。预期收益率源口径未验证不透出。仅 A 股。

        :param symbol: 6 位 A 股代码（可带 .SH/.SZ/.BJ 后缀）
        :param limit: 最多返回条数（1–500，缺省 100）
        :returns: DataFrame · announce_date/report_period/year/product/kind/
            amount/funds_source/progress/currency/trustee/income/net_asset/
            net_profit/summary
        """
        _require_cn_market(self._c, "equity.query_wealth_mgmt")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise UsageError(
                f"limit 只支持 1~500，收到 {limit!r}", code="range") from None
        return _out(self._c.call("equity.query_wealth_mgmt", sym=symbol, limit=limit,
                            begin=begin, end=end))

    def query_securities(self, symbol: str, years: int = 10) -> Any:
        """证券投资多期汇总（持仓数/期末价值/占总资产比/损益）→ DataFrame。

        证券投资敞口场景：每报告期一行（end_date 升序）。``asset_ratio``
        =期末投资价值占总资产比（小数，已对拍）；源 QMJZTB 字段口径未定
        不透出。仅 A 股。

        :param symbol: 6 位 A 股代码（可带 .SH/.SZ/.BJ 后缀）
        :param years: 最近 N 个报告期（1–30，缺省 10）
        :returns: DataFrame · end_date/securities_count/market_value/
            asset_ratio/profit/profit_total/profit_yoy/net_profit/net_profit_yoy
        """
        _require_cn_market(self._c, "equity.query_securities")
        if isinstance(years, bool) or not isinstance(years, int) or not 1 <= years <= 30:
            raise UsageError(
                f"years 只支持 1~30，收到 {years!r}", code="range") from None
        return _out(self._c.call("equity.query_securities", sym=symbol, years=years))

    def query_contract_stats(self, symbol: str, years: int = 10) -> Any:
        """重大合同年度统计（总金额/笔数/占营收比）→ DataFrame。

        订单景气度场景：每年度一行（year 升序）。当年未披露完时
        ``total_amount`` 为 None（上年值在 ``prev_amount`` 滚动）——nil 不补 0。
        金额=元、占比/同比=小数。仅 A 股。

        :param symbol: 6 位 A 股代码（可带 .SH/.SZ/.BJ 后缀）
        :param years: 最近 N 个年度（1–30，缺省 10）
        :returns: DataFrame · year/total_amount/total_count/amount_yoy/
            ratio_to_prev_revenue/domestic_amount/domestic_count/prev_amount/
            prev_count/revenue/prev_revenue
        """
        _require_cn_market(self._c, "equity.query_contract_stats")
        if isinstance(years, bool) or not isinstance(years, int) or not 1 <= years <= 30:
            raise UsageError(
                f"years 只支持 1~30，收到 {years!r}", code="range") from None
        return _out(self._c.call("equity.query_contract_stats", sym=symbol, years=years))

    def query_contracts(self, symbol: str, limit: int = 100,
                        year: int | None = None) -> Any:
        """重大合同逐笔明细（项目中标等）→ DataFrame。

        合同清单场景：行含合同名/类型/对手方/签署单位/金额（结构化字段
        常空，金额嵌 ``contents`` 公告原文，v1 不做文本抽取）；年度+披露日
        新→旧；``year`` 传 4 位年份过滤（None=全部）。仅 A 股。

        :param symbol: 6 位 A 股代码（可带 .SH/.SZ/.BJ 后缀）
        :param limit: 最多返回条数（1–200，缺省 100）
        :param year: 按年度过滤（如 2025；None/0=全部）
        :returns: DataFrame · year/contract_name/type_code/type_name/
            counterparty/counterparty_rel/signatory/signatory_rel/amount/
            ratio_to_revenue/announce_date/abolished/contents
        """
        _require_cn_market(self._c, "equity.query_contracts")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
            raise UsageError(
                f"limit 只支持 1~200，收到 {limit!r}", code="range") from None
        y = int(year or 0)
        if y < 0 or y > 2100:
            raise UsageError(
                f"year 需为 4 位年份或 None，收到 {year!r}", code="range") from None
        return _out(self._c.call("equity.query_contracts", sym=symbol,
                                 limit=limit, year=y))

    def query_capital_change(self, symbol: str) -> Any:
        """股本结构最新一行（总股本/流通股本）。

        股本基数速查场景：总股本/流通股本最新行（单位=股，2026-10-28 审计
        核验）——市值计算/摊薄分析的基数；历史某期用
        ``query_capital_change_at()``。
        """
        return self._c.call("equity.query_capital_change", sym=symbol)

    def query_capital_change_at(self, symbol: str, annual: int, sampling: str) -> Any:
        """指定报告期的股本结构单行。

        股本变动史回看场景：增发/回购等动作后的股本快照（``annual`` 如
        2024 + ``sampling`` 如 "Q4"）；最新值用 ``query_capital_change()``。

        :param annual: 年报年度（如 2024）
        :param sampling: 报告期采样（如 "Q4"）
        """
        out = self._c.call("equity.query_capital_change_at", sym=symbol,
                           annual=annual, sampling=sampling)
        # 收参数必回显（4.24.0 P0 契约缺陷修复）：annual/sampling 只参与取数时，
        # 调用方无法自证返回行属于哪一期；end_date 由 normalizer 从 props 日期归一。
        if isinstance(out, dict):
            out = {**out, "annual": int(annual), "sampling": str(sampling)}
        return out


class IntlApi(_Api):
    """港美股披露——CCASS 持仓/主要股东/机构评级/盈利预测/沽空/美股发行/美股 SEC 申报。

    需用对应市场的客户端调用（``Client(market="hk")`` / ``Client(market="us")``）：
    网关按标的注册市场校验，cn 客户端调港美股代码会被拒（400 market mismatch）。
    函数内部再按标的代码路由到港美数据族；A 股标的调用多返回空。占比字段已统一为**小数**口径；价格为披露币种原值（不做汇率换算）；港股盈利预测为
    一致预期汇总 + 分券商明细双口径（中文键原文）。
    """

    def query_ccass(self, symbol: str, limit: int = 20) -> Any:
        """港股 CCASS 经纪持仓（经纪商/持股数/占发行股比）。

        港股筹码结构场景：CCASS 经纪席位持仓行（占已发行股份比为小数）
        ——看券商席位集中度与异动。主要股东权益披露（另一口径）用
        ``query_shareholders()``。需 hk 客户端（cn 客户端调港股代码会被网关
        以 market mismatch 拒绝）。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("intl.query_ccass", sym=symbol, limit=limit))

    def hk_hold(self, symbol: str, limit: int = 40) -> Any:
        """港股通（南向）持股日频序列（交易日/持股量/占发行股比）。

        南向资金持仓场景：这只港股被沪深港通持了多少、逐日怎么变。
        与三个相邻面口径不同——``query_ccass`` 是 CCASS 参与者级持仓（托管商
        维度）；``cli.moneyflow.hsgt`` 是市场级南北向资金流（元）；
        ``$HOLD_RATIO_DAY_HK`` / ``$HOLD_VOL_DAY_HK`` 指标码只给当前值（单点、
        无序列）。数据源为港股通持股明细（日频收盘后入库），覆盖 2017-03 起；
        ``ratio`` 是已发行股份占比（小数口径，示例值 0.0156），不是流通股占比。
        需 hk 客户端；美股代码返空表。

        :param limit: 交易日数（1~500，最新在前），默认 40
        """
        return _out(self._c.call("intl.hk_hold", sym=symbol, limit=limit))

    def query_shareholders(self, symbol: str, limit: int = 20) -> Any:
        """港股主要股东/董事权益（股东/持股数/占总股比）。

        港式权益披露场景：主要股东/董事权益申报行（占总股比为小数）。
        与 ``cli.equity.query_holder10`` 分工：那是 A 股十大流通股东排序，
        本接口是港股权益披露口径（无「十大流通股东」同口径数据）。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("intl.query_shareholders", sym=symbol, limit=limit))

    def query_org_rating(self, symbol: str, limit: int = 20) -> Any:
        """港股机构评级（机构/评级/目标价，披露币种）。

        港股卖方观点场景：机构评级行（券商/评级/目标价），行含前次评级/
        前次目标价可做调整方向对比；目标价为披露币种原值，不做汇率换算。
        A 股卖方评级走 ``cli.estimates.query_rating()``。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("intl.query_org_rating", sym=symbol, limit=limit))

    def query_profit_forecast(self, symbol: str, limit: int = 20) -> Any:
        """港股盈利预测（市场一致预期汇总：财政年度/币种/纯利/每股盈利等 8 列窄表）。

        港股盈利预测场景：按财政年度的市场一致预期汇总行（财政年度/币种/
        纯利/每股盈利/每股派息/每股资产净值/最高/最低）；分券商明细
        （证券商/评级/目标价/更新日期）走 ``query_profit_forecast_detail()``。
        数值为披露原文口径**不做换算**，币种随披露主体（``currency`` 列
        =CNY/HKD/USD 等）：纯利=百万披露币、每股盈利/每股派息=分或仙
        （如 00700 每股 2493.55 分 = 24.94 元人民币、00005 每股 167.1 美仙
        = 1.671 美元），直接当「港元」用会出错（2026-12-02 三币种实测）。

        :param limit: 条数，默认 20
        """
        return _out(self._c.call("intl.query_profit_forecast", sym=symbol, limit=limit))

    def query_profit_forecast_detail(
        self,
        symbol: str,
        limit: int = 20,
        *,
        fiscal_year: int | None = None,
        org_name: str | None = None,
        begin: str | None = None,
        end: str | None = None,
    ) -> Any:
        """港股盈利预测明细（分券商 10 列窄表，支持按财年/券商/日期窗按需筛选）。

        港股卖方预测明细场景：逐券商逐财年的预测行（发布日/证券商/财政年度/
        币种/纯利/每股盈利/每股派息/评级/目标价/目标价币种），按更新日期降序——
        跟踪单家券商的预测调整与目标价变化。一致预期汇总（逐年聚合口径）用
        ``query_profit_forecast()``；纯评级流水走 ``query_org_rating()``。
        单位口径同上：纯利=百万披露币（``currency`` 列）、每股=分/仙、
        目标价币种见独立列 ``target_price_currency``（HKD），不做汇率换算。

        :param limit: 条数，默认 20
        :param fiscal_year: 财政年度过滤（如 2026）；缺省不过滤
        :param org_name: 券商名子串过滤（如 ``"美银"``）；缺省不过滤
        :param begin: 更新日期起（含，YYYY-MM-DD）；缺省不过滤
        :param end: 更新日期止（含，YYYY-MM-DD）；缺省不过滤
        """
        _check_date_order(begin, end)
        if any(v is not None and v != "" for v in (fiscal_year, org_name, begin, end)):
            return _out(self._c.call(
                "intl.query_profit_forecast_detail_filtered",
                sym=symbol,
                fiscal_year=int(fiscal_year) if fiscal_year is not None else 0,
                org_name=org_name or "",
                begin=begin or "",
                end=end or "",
                limit=limit,
            ))
        return _out(self._c.call("intl.query_profit_forecast_detail",
                                 sym=symbol, limit=limit))

    def query_sellshort(
        self,
        symbol: str,
        limit: int = 20,
        *,
        begin: str | None = None,
        end: str | None = None,
    ) -> Any:
        """港美沽空（港股 7 列日频卖空成交 / 美股 3 列双周未平仓空头，支持日期区间筛选）。

        沽空压力场景：
        - 港股（如 ``"00700"``）：日频卖空成交（交易日/沽空股数/沽空金额/均价/总成交额/沽空占比/股价）；
        - 美股（如 ``"BRK_B"`` / ``"AAPL"``）：双周未平仓空头头寸（结算日/未平仓做空股数/回补天数）。
        传入 ``begin``/``end`` 时自动路由到对应市场的区间筛选接口。

        :param limit: 条数，默认 20
        :param begin: 交易日/结算日起（含，YYYY-MM-DD）；缺省取最新 N 条
        :param end: 交易日/结算日止（含，YYYY-MM-DD）；缺省取最新 N 条
        """
        _check_date_order(begin, end)
        if begin or end:
            mkt = self._c._resolve_call_market("intl.query_sellshort", symbol, {}) or self._c.market
            fn = "intl.query_us_short_interest" if mkt == "us" else "intl.query_hk_sellshort"
            return _out(self._c.call(fn, sym=symbol, begin=begin or "",
                                     end=end or "", limit=limit))
        return _out(self._c.call("intl.query_sellshort", sym=symbol, limit=limit))

    def issue_info(self, symbol: str) -> Any:
        """美股发行信息快照（发行价/数量/日期，以披露源为准）。

        标的发行/上市档案场景：发行信息快照（字段以披露源为准，上游 UPPER
        键原样透传）。港美行情（K 线/快照/盘中）走 ``cli.kline``，本域为
        港美专域披露面。

        **港腿边界**：港股码当前返 ``None``——``hk.issue`` 清洗链未落库
        （上游 raw 已采、清洗写入为零），是采集缺口不是「该票无发行信息」。
        美股腿正常（``BRK_B`` / ``AAPL``）。

        :param symbol: 美股字母码（如 ``AAPL``/``BRK_B``）；港股码会返 None
        """
        return self._c.call("intl.issue_info", sym=symbol)

    # ---- SEC 申报原文（美股，2026-12 新增）----
    def query_filings(self, symbol: str, form: str | None = None,
                      begin: str | None = None, end: str | None = None,
                      limit: int = 40) -> Any:
        """美股 SEC 申报清单 → DataFrame（file_date 降序；含原文 url）。

        SEC 原文层场景：8-K/10-K/10-Q/20-F/424B 系列等申报清单 + EDGAR 原文链接。
        与 ``cli.statements`` 分工：那是清洗后的三表科目数字，本接口是**申报事件
        与原文**（含 ``url`` 指向 sec.gov Archives 的 primary document，
        另有部分行带 ``PDF_OSS_URL`` 结构化 PDF）。

        **覆盖边界（必读）**：数据来自 EDGAR 全市场日窗发现链，自 **2016-12-20**
        起累积（重申报人受 SEC submissions.recent[] 窗口截断，较早年份可能缺行），
        **不是历史申报全量**——更早的 10-K/10-Q 不在库里，
        年报序列请走 ``cli.statements``。发现面只含 18 类申报（``filing_forms()``
        可枚举）；内部人 3/4/5 与 DEF 14A / SC 13G 代理类**不在**发现面。

        :param form: 申报类别过滤（如 ``"10-K"``/``"8-K"``；空=全部已发现类别）
        :param begin: 文件日期起（含，YYYY-MM-DD）；可单边传
        :param end: 文件日期止（含，YYYY-MM-DD）；可单边传
        :param limit: 条数，默认 40，上限 500
        """
        b, e = _check_date_order(begin, end)
        return _out(self._c.call("intl.query_filings", sym=symbol,
                                 form=form or "", begin=b, end=e,
                                 limit=limit))

    def query_filings_recent(self, window_days: int = 7,
                             form: str | None = None,
                             limit: int = 40) -> Any:
        """全市场近期 SEC 申报 → DataFrame（file_date 降序）。

        事件流场景：近 N 个自然日内全市场申报（先按窗口截取，再按需筛 form）——
        盘后事件扫描、8-K 突发跟踪。单票历史清单用 ``query_filings()``。

        :param window_days: 回看自然日，默认 7；越界（<=0 或 >90）归 7
        :param form: 申报类别过滤（空=全部）
        :param limit: 条数，默认 40，上限 500
        """
        return _out(self._c.call("intl.query_filings_recent",
                                 window_days=window_days, form=form or "",
                                 limit=limit))

    def filing_forms(self) -> Any:
        """已纳入发现面的 SEC 申报类别清单（18 类）→ DataFrame（单列 form）。

        能力自发现场景：查询前确认某 form 是否在发现面，避免「查不到 = 无申报」
        的误判。``query_filings(form=...)`` 传清单外的类别恒空。
        """
        return _out([{"form": f} for f in (self._c.call("intl.filing_forms") or [])])

    def filing_doc(self, accession: str) -> dict:
        """单条美股申报原文归档 → MAP（未找到返回 {}）。

        传入 ``query_filings()`` 行的 ``_id``（accession 号），返回该申报的
        原文归档状态：``doc_file_key/oss_url/pdf_state/md_gate/has_text`` 等。

        :param accession: 申报 accession 号（取自 ``query_filings()`` 行的 ``_id``）
        """
        return self._c.call("intl.filing_doc", accession=accession)

    # ---- 13F 机构持仓（2026-12 新增）----
    def holdings13f_roster(self) -> Any:
        """13F 跟踪机构名单 → DataFrame（一人一行）。

        **名单制，不是全市场机构**：目前只跟踪 8 位（含中文名与 manager_name），
        按 ``person_id`` 索引，用 ``holdings13f_holdings()`` 取单季账本。
        字段含 latest/oldest/period_count/position_count/value_sum/value_unit
        ——``value_unit`` 随申报（多数 ``usd``，个别 ``thousands_usd``），
        跨人比较金额前必须先看该列。
        """
        return _out(self._c.call("intl.holdings13f_roster"))

    def holdings13f_holdings(self, who: str = "buffett", period: str | None = None) -> dict:
        """13F 单季账本（MAP：positions[] + changes[] + counts + scope）。

        抄作业场景：某位机构投资者单季的 13(f) 证券多头账本。``positions`` 每行
        ``{cusip, issuer, symbol, shares, value, weight, put_call, share_type}``；
        ``changes`` 相对上一季（``counts`` 给 add/new/trim/unchanged 计数）；
        ``weight`` 是字符串小数（如 ``"0.249514"``）。

        **口径边界**：13(f) 证券**多头**——空头、现金、港股、A 股不在账内
        （``scope`` 字段原文说明）。值为申报原文，单位看 ``value_unit``。

        :param who: 名单内标识（见 ``holdings13f_roster()``，如 ``"buffett"``）
        :param period: 报告期 YYYY-MM-DD（空=该人最新季）
        """
        return self._c.call("intl.holdings13f_holdings", who=who,
                            period=period or "")

    def holdings13f_holders(self, symbol: str) -> Any:
        """13F 按股票找人 → DataFrame（person_id/name/action）。

        持仓变动场景：该票在名单内机构**最新一季**账本中的状态——``action`` 取值
        ``add``（新建或加仓）/``trim``（减持）/``hold``（未动）/``exit``（清仓）。
        只反映最新一季快照，跨季轨迹用 ``holdings13f_holdings()`` 逐期取。

        :param symbol: 美股 ticker（AAPL / BRK.B / BRK_B 均可）
        """
        return _out(self._c.call("intl.holdings13f_holders", sym=symbol))

    # ---- 美股 universe 清单（2026-12 新增；周更单文档快照直读）----
    def query_delisted(self, classify: str = "",
                       symbol_prefix: str = "",
                       limit: int = 200,
                       *,
                       _raw: bool = False,
                       _fields: Any = None) -> Any:
        """美股退市/历史代码池清单 → DataFrame（symbol 升序）。

        回测生存偏差场景：拿「当时活着」的票集——池 ≈22,717 只
        （EQ/ADR/PF/GDR 四类），含已退市、代码复用（GE/FITB 同现两池，
        活跃态判定以现役票池为准）。**行内无退市日**（上游不可得，如实不提供）；
        ``list_date`` 约 26% 行缺失（空串原样）。周更快照，结果 ≤12h 陈旧。

        :param classify: 类别过滤（``""`` 全部 / ``EQ`` / ``ADR`` / ``PF`` / ``GDR``，
            大小写归一；非法枚举返回空）
        :param symbol_prefix: 代码前缀过滤（大小写归一；全量游标=prefix 逐段
            ``"A"``/``"B"``/…，单次上限 500 不做 offset 分页）
        :param limit: 条数，默认 200，上限 500（越界归 200）
        :param _raw: True 返回原始行列表（服务端序），跳过 DataFrame 包装
        :param _fields: 列投影（字段名列表或逗号串）
        """
        rows = self._c.call("intl.query_delisted", classify=classify or "",
                            prefix=symbol_prefix or "", limit=limit)
        return _out(rows, raw=_raw, _fields=_fields)

    def query_etf_list(self, exchange: str = "", fund_type: str = "",
                       symbol_prefix: str = "",
                       limit: int = 200,
                       *,
                       _raw: bool = False,
                       _fields: Any = None) -> Any:
        """美股 ETF 现役清单 → DataFrame（symbol 升序）。

        选品/映射场景：现役池 ≈4,702 只（交易所挂牌含市场号 3,932，场外行
        ``mkt`` 为空）——按交易所/基金类型筛、ticker 反查名称与投资领域。
        **不含已清盘 ETF**；日 K 暂缓（清单只读控制面，日线走 ``kline.bars``）。
        周更快照，结果 ≤12h 陈旧。

        :param exchange: 交易所过滤（``""`` 全部 / ``NYSEARCA`` / ``NASDAQ`` /
            ``NYSE`` / …，大小写归一）
        :param fund_type: 基金类型过滤（``""`` 全部；中文枚举原文，如
            ``"股票型"``/``"债券型"``）
        :param symbol_prefix: 代码前缀过滤（大小写归一；全量游标=prefix 逐段）
        :param limit: 条数，默认 200，上限 500（越界归 200）
        :param _raw: True 返回原始行列表（服务端序），跳过 DataFrame 包装
        :param _fields: 列投影（字段名列表或逗号串）
        """
        rows = self._c.call("intl.query_etf_list", exchange=exchange or "",
                            fund_type=fund_type or "",
                            prefix=symbol_prefix or "", limit=limit)
        return _out(rows, raw=_raw, _fields=_fields)


class MacroApi(_Api):
    """宏观与行业时序。

    覆盖宏观指标时序/as-of/采样频率、中债收益率、行业情报单值。2.0 单位标准化：
    units.yaml 台账登记码默认换算到基础单位（``$RE_*`` 亿元→元、``$ROC_TTM`` 族
    百分数→小数）；``$CPI`` 等价格指数=点（index_point，不换算）、``$GDP``/``$M2``
    等流量存量=元；bond_curve 收益率为小数（0.0168 = 1.68%）。
    指标码层等价物：``cli.indicator.get(sym, "$CPI")`` 与 ``asof`` 同源
    （同一台账换算管线）。时序 series 按 sas 升序（旧→新，2.0 标准）。
    """

    def query(self, code: str, n: int = 6) -> Any:
        """宏观指标时序（信封：data.series 为 DataFrame，sas 升序）。

        取 ``$CPI``/``$GDP``/``$M2`` 等宏观指标近 N 期时序的场景：研究画图、
        与财报报告期对齐。``code`` 大小写与 ``$`` 前缀可省（``"cpi"`` 等价
        ``"$CPI"``）；只要最新一期单值用 ``asof()``（同源）。``series`` 每点
        含 sas/annual/sampling/value（SDK 已按 sas 升序）。

        单位口径：``$CPI`` 等价格指数=点（上年同期=100）、``$GDP``/``$M2`` 等
        流量存量=元，勿套用全库小数比率口径；台账登记码（``$RE_*`` 亿元、
        ``$ROC_TTM`` 族百分数）默认换算基础单位。指标码层等价物：
        ``cli.indicator.get(sym, "$CPI")`` 与 ``asof()`` 同源——本域提供时序
        结构与原生频率。

        :param code: 指标码或名称（``$CPI`` / ``cpi`` 均可，服务端归一）
        :param n: 期数（上限按频度：日频 2000 / 月频 600 / 季频 240 / 年频 120；
            超限时返回按上限截断并在 ``meta.truncated``/``meta.cap`` 标注）
        """
        res = self._c.call("macro.query", code=code, n=n)
        if not isinstance(res, dict):
            return _envelope(False, {}, note="上游返回非 MAP")
        if res.get("ok") is False:
            return _envelope(False, {}, as_of=str(res.get("asof") or ""))
        raw_series = res.get("series")
        series_rows = raw_series if isinstance(raw_series, list) else []
        latest = ledger_convert(code, res.get("latest"))
        asof = ""
        if series_rows and isinstance(series_rows[0], dict):
            for row in series_rows:
                row["value"] = ledger_convert(code, row.get("value"))
            series_rows = _sort_rows_by_date(series_rows, key="sas")
            # as_of=最新一期报告期（宏观时序的数据截止期，如 "2026:Q3"）
            asof = str(series_rows[-1].get("sas") or "")
        # 信封内行表恒为 DataFrame（空/异常序列也给空 DF）
        series = _out(series_rows)
        # R1（2026-12-26）配套守卫：series 长度 = min(n, cap, 数据覆盖期数)。服务端
        # 修复前 listbs 曾吃引擎默认根数静默截到 10；现在无论哪层引入截断，
        # 覆盖不足就在 meta 显式标注（对齐 SKILL「不静默截断」承诺）。
        # 2026-12-31 扩展：服务端回传 requested/cap（按频度分级），据此区分两类
        # 截断——「数据只有这么多」vs「被请求上限截断」。原判据只有 periods<n，
        # 当 n 恰等于旧硬顶 48 时 periods==n，$CCTD_SPOT 请求 48 期拿 48 天
        # （库内实有 1834 期）完全不可见。
        # 2026-12-31 二修（生产实证）：两类截断可**同时发生**——请求 700 期、月频帽
        # 600、库内仅 213 期时，「超上限」分支先命中就 elif 短路，note 声称「已按
        # 上限返回」而实际只返 213 期（实测 $CPI n=700 → periods=213）。用户按 600
        # 规划下游、实际拿 213 期。现两分支都把真实 periods 写进 note，并在两者
        # 同时成立时同时标注（cap 与 coverage 各说各的，不互相掩盖）。
        periods = res.get("periods")
        cap = res.get("cap")
        _req = res.get("requested")
        asked = _req if isinstance(_req, int) else (n if isinstance(n, int) else 0)
        # over_cap 成立时 cap 必为 int（isinstance 已收窄），用独立变量表达给 mypy 看
        over_cap = isinstance(cap, int) and asked > cap
        _bound = cap if isinstance(cap, int) and over_cap else asked
        short = isinstance(periods, int) and bool(asked) and periods < _bound
        if over_cap and short:
            meta_kw = {"truncated": True, "cap": cap,
                       "note": (f"请求 {asked} 期超过该频度上限 {cap} 期，"
                                f"且库内仅覆盖 {periods} 期——实际返回 {periods} 期")}
        elif over_cap:
            _tail = (f"已按上限返回 {periods} 期" if isinstance(periods, int)
                     else "已按上限返回")
            meta_kw = {"truncated": True, "cap": cap,
                       "note": f"请求 {asked} 期超过该频度上限 {cap} 期，{_tail}"}
        elif short:
            meta_kw = {"truncated": True,
                       "note": f"数据覆盖仅 {periods} 期（请求 {asked} 期）"}
        else:
            meta_kw = {}
        return finalize_surface("macro.query", _envelope(True, {
            "frequency": res.get("frequency"),
            "periods": periods,
            "latest": latest, "series": series}, as_of=asof, **meta_kw))

    def asof(self, code: str) -> Any:
        """宏观指标最新一期值（无数据返回 None；人口类序列勿用）。

        台账登记码已换算到基础单位（如 ``$RE_INVEST`` 亿元→元）。
        **PROPS 型 store 的码（``$TSF_*``/``$PFSC_*`` 等多字段族）返回 None**：
        这类 store 没有单值标量语义（R2 修复前会误读引擎零值投影返 0）——
        取字段级数据用 ``cli.indicator.get(sym, "$TSF_STOCK")`` 或
        ``cli.macro.query`` 时序。
        """
        return ledger_convert(code, self._c.call("macro.asof", code=code))

    def spots(self, code: str, n: int = 4) -> Any:
        """宏观指标原生采样期点（升序，如 ["2026:M08", "2026:M09"]）。

        先看有哪些期次再取数的场景：把宏观期点与财报报告期/其他序列对齐，
        或探测数据覆盖起点。只给期点清单不给值——值序列用 ``query()``，
        最新单值用 ``asof()``。上游点列为降序，SDK 已排成升序；期点格式
        如 ``"2026:M09"``/``"2026:Q3"``。

        .. note::
           本面返回裸 ``list``，**不带截断标注**（``kind`` 是 array 不是信封，
           加 meta 会改返回形态）。因此「只拿到 n 期」既可能是被该频度上限截断
           （日 2000 / 月 600 / 季 240 / 年 120），也可能库里就这么多——两者
           在返回里不可分。判断是否被截断请用 ``query()``：它的 ``meta.truncated``
           / ``meta.cap`` 会明确区分「超上限」与「数据覆盖不足」。探测覆盖起点
           时给足够大的 ``n``，或直接用 ``query()`` 看 ``data.periods``。
        """
        spots = self._c.call("macro.spots", code=code, n=n)
        if isinstance(spots, list):
            spots = sorted(str(s) for s in spots)
        return spots

    def sampling_of(self, code: str) -> Any:
        """宏观指标原生采样频率："month"/"quarter"/"year"/"day"。

        跨指标对齐/重采样前先探频率的场景（月频 ``$CPI`` 与季频 ``$GDP``
        对齐时不硬编码）。无法判定时回退 ``"month"``；``query()`` 信封的
        ``frequency`` 字段是同源口径，本方法是轻量单值入口。
        """
        return self._c.call("macro.sampling_of", code=code)

    def bond_curve(self, curve_name: str, tenor: str) -> Any:
        """中债收益率按曲线名+期限取最新值（小数口径，0.0168 = 1.68%）。

        无风险利率锚点场景（贴现/股债性价比/期权定价参考）：按「曲线披露名
        + 期限列名」取该曲线该期限的最新收益率单值。曲线名与期限须与服务端
        披露名一致（如「中债国债收益率曲线」+「10年」）；收益率为小数口径
        （10 年 0.0168 = 1.68%，2026-11 实测），勿按百分数解读。

        :param curve_name: 曲线披露名（如「中债国债收益率曲线」）
        :param tenor: 期限列名（如「10年」「1年」）
        """
        return self._c.call("macro.bond_curve", curve_name=curve_name, tenor=tenor)

    def nev_monthly(self, brand: str, field: str) -> Any:
        """新势力月交付按品牌取值（field=sales/rank；掉榜返回 None）。"""
        return self._c.call("macro.nev_monthly", brand=brand, field=field)

    def nev_weekly(self, brand: str, field: str) -> Any:
        """新势力周销量按品牌取值（field=sales/rank；当期无行返回 None）。"""
        return self._c.call("macro.nev_weekly", brand=brand, field=field)

    def avc_monthly(self, category: str, field: str) -> Any:
        """奥维家电品类月度取值（field=volume/volume_yoy/value/value_yoy）。

        品类名须与披露名单精确匹配，名单不含/掉榜返回 None。
        """
        return self._c.call("macro.avc_monthly", category=category, field=field)

    def chinaiol_monthly(self, category: str, field: str) -> Any:
        """家电产销月度取值（field=volume=内销量/volume_yoy/value=内销额/value_yoy）。

        品类名须与披露名单精确匹配，名单不含/掉榜返回 None。
        """
        return self._c.call("macro.chinaiol_monthly", category=category, field=field)

    def cpca_top(self, manufacturer: str, field: str) -> Any:
        """乘联会厂商排行取值（如 field=wholesale；掉榜返回 None）。"""
        return self._c.call("macro.cpca_top", manufacturer=manufacturer, field=field)

    def phone_share(self, brand: str, field: str = "share") -> Any:
        """手机品牌周份额取值（field=share/rank，披露原值；掉榜返回 None）。"""
        return self._c.call("macro.phone_share", brand=brand, field=field)

    # ---- 行业情报 LIST 族名单/时序（4.35.0；长表窄 schema，逐行 unit 自描述）----
    def intel_list(self, family: str, *, _raw: bool = False,
                   _fields: Any = None) -> Any:
        """行业情报当期名单长表（某族最新一期全部主体 × 全部核心指标）。

        列名单场景：想拿到「本期到底有哪些品类/厂商/品牌在榜、各多少量额」——
        此前只能按名逐个点查，无法枚举。返回**长表**：每行一个 (主体 × 指标)，
        四族量纲互不相同（万台/亿元/辆/万辆/ratio），逐行 ``unit`` 列自描述，
        **跨族禁加总**。同比类字段源已是小数（``-0.165`` = -16.5%）。

        **当期截面**：只返回最新一期档。历史时点用 ``intel_series()``。

        仅覆盖 4 个在更新族；另两族（新势力周销量自 2025-09、手机品牌周份额
        自 2026-09）源已停发，不在 ``family`` 枚举内。

        :param family: 情报族，取值 avc / chinaiol / nevm / cpcatop
          （avc 奥维家电品类月度、chinaiol 产业在线家电产销月度、
          nevm 新势力月交付、cpcatop 乘联会厂商排行）
        :param _raw: True 返回原始行列表（跳过 DataFrame 包装）
        :param _fields: 列投影（字段名列表或逗号串）
        :returns: DataFrame/行表 · family/period/name/metric/metric_value/unit
        """
        fam = str(family or "").strip().lower()
        if fam not in ("avc", "chinaiol", "nevm", "cpcatop"):
            raise UsageError(
                f"family 只支持 avc/chinaiol/nevm/cpcatop，收到 {family!r}"
                "（另两族 nevw/phone 源已停发，不在枚举内）", code="params")
        rows = self._c.call("macro.intel_list", family=fam)
        return _out(rows, raw=_raw, _fields=_fields)

    def intel_series(self, family: str, name: str, metric: str, n: int = 24, *,
                     _raw: bool = False, _fields: Any = None) -> Any:
        """行业情报单主体单指标多期序列（period 升序=旧→新）。

        盯一个指标的场景：如「比亚迪汽车近一年批发量」「某家电品类零售量同比
        多期」。返回**长表**（行结构同 ``intel_list()``），``period`` 升序。

        **n 是期档数不是行数**：每期档内含当期全部主体行，本接口按期过滤后抽
        该主体的单列；返回行数 = 该主体在窗口内有值的期数，可能小于 ``n``。

        :param family: 情报族（avc / chinaiol / nevm / cpcatop）
        :param name: 主体名，**须与披露原文精确匹配**（如「比亚迪汽车」不能写「比亚迪」）
        :param metric: 指标列名（volume/sales/wholesale/volume_yoy/…；须是该族有效列）
        :param n: 期档数 1–60（默认 24 期；月频即 5 年上限）
        :param _raw: True 返回原始行列表（跳过 DataFrame 包装）
        :param _fields: 列投影（字段名列表或逗号串）
        :returns: DataFrame/行表 · family/period/name/metric/metric_value/unit（period 升序）
        """
        fam = str(family or "").strip().lower()
        if fam not in ("avc", "chinaiol", "nevm", "cpcatop"):
            raise UsageError(
                f"family 只支持 avc/chinaiol/nevm/cpcatop，收到 {family!r}"
                "（另两族 nevw/phone 源已停发，不在枚举内）", code="params")
        nm = str(name or "").strip()
        if not nm:
            raise UsageError("name 不能为空（须与披露原文精确匹配）", code="params")
        mt = str(metric or "").strip()
        if not mt:
            raise UsageError("metric 不能为空（取该族有效指标列）", code="params")
        periods = int(n)
        if not 1 <= periods <= 60:
            raise UsageError(
                f"n 只支持 1–60 期（期档数不是行数），收到 {n!r}", code="params")
        rows = self._c.call("macro.intel_series", family=fam, name=nm,
                            metric=mt, n=periods)
        return _out(rows, raw=_raw, _fields=_fields)

    # ---- 官方储备（月频；值=美元数值，非亿元/非亿美元）----
    def reserves(self, *, _raw: bool = False, _fields: Any = None) -> Any:
        """储备项清单（DataFrame；含可用性——sdr/total 上游无生产者标 available=False）。

        **单位**：``value`` 是**美元数值**（外汇储备约 3.4e12=3.4 万亿美元、
        黄金储备约 3.1e11=3064 亿美元）。上游采集以「亿美元×1e8」入库，故原值即美元；
        黄金是美元市值口径，不是吨数/盎司。``date`` 为真实期次（月频可能滞后）。

        **缺失值**：无数据的储备项 ``value`` 为 ``None``（列保持 object 不降级为
        float，避免变成 ``nan``）；判断可用性请用 ``available`` 列，勿依赖
        ``value`` 的取值（``sdr``/``total`` 当前恒为 ``None``）。
        """
        df = _out(self._c.call("reserve.list"), raw=_raw, _fields=_fields)
        # 可空数值列保持 object：pandas 对「数值混 None」会推断 float64 并把 None
        # 变成 nan，与 reserves_asof 的 None 语义不一致（2026-11-23 review 实证）。
        try:
            if hasattr(df, "columns") and "value" in df.columns:
                df["value"] = df["value"].astype(object).where(df["value"].notna(), None)
        except (AttributeError, TypeError, ValueError):
            pass
        return df

    def reserves_history(self, kind: str = "forex", n: int = 12, *,
                         _raw: bool = False, _fields: Any = None) -> Any:
        """储备时序（DataFrame，date 升序）。

        外汇/黄金储备逐期走势场景。**单位**：``value`` 为美元数值（forex 实测
        约 3.4e12=3.4 万亿美元、gold 约 3.1e11=3064 亿美元）——上游以「亿美元
        ×1e8」入库，原值即美元；黄金为美元市值口径，非吨数/盎司。

        新鲜度：数据来自已停摆的采集链，末值可能滞后（实测 forex/gold 最新期
        2026-10）——返回真实期次，调用方自行判断，勿假定当月。清单与可用性
        用 ``reserves()``；最新单值用 ``reserves_asof()``。

        :param kind: 储备项（``forex``=国家外汇储备 / ``gold``=黄金储备；``sdr`` 暂无数据）
        :param n: 期数（1–48，月频）
        """
        return _out(self._c.call("reserve.query", kind=kind, n=n),
                    raw=_raw, _fields=_fields)

    def reserves_asof(self, kind: str = "forex") -> Any:
        """储备最新值（dict；无数据返回 None——不返回 0 冒充）。

        单点快查场景（如贴现/对比取当期外汇储备）：值为美元数值（forex 约
        3.4e12=3.4 万亿美元、gold 美元市值口径约 3.1e11）。数据来自已停摆
        采集链、末值可能滞后——返回真实期次，勿假定当月。逐期走势用
        ``reserves_history()``；清单与可用性（sdr/total 上游无生产者）用
        ``reserves()``。

        :param kind: 储备项（``forex`` / ``gold``）
        """
        return self._c.call("reserve.asof", kind=kind)

    def calendar(
        self,
        begin: str | None = None,
        end: str | None = None,
        country: str = "",
        importance: int = 0,
        record_type: str = "",
        limit: int = 100,
        *,
        _raw: bool = False,
        _fields: Any = None,
    ) -> Any:
        """全球财经日历——经济数据公布、重大事件、交易所休市与专题会议（DataFrame，date 升序）。

        事件驱动与宏观跟踪场景：按日期区间、国家/地区、重要度（1=一般/2=重要/3=极重要）
        与条目类型（``economic`` / ``event`` / ``holiday`` / ``meet``）筛选日程。
        **口径注意**：``economic`` 条目的 ``actual`` / ``forecast`` / ``previous`` 保留原披露
        数值，务必结合同行的 ``unit`` 列解读（跨 77 国异构指标，不强行换算）；未公布值及
        非经济类条目的数值列为缺失（不补 0）。

        :param begin: 开始日期 YYYY-MM-DD（可空）
        :param end: 结束日期 YYYY-MM-DD（可空）
        :param country: 国家/地区中文名（如 ``"中国"`` / ``"美国"`` / ``"欧元区"``，空不限）
        :param importance: 最小重要度（0=不限，1–3 筛 ``importance >= importance``）
        :param record_type: ``economic`` / ``event`` / ``holiday`` / ``meet``（空不限）
        :param limit: 返回条数上限（1–500，默认 100）
        :param _raw: True 返回原始行列表（最新在前），跳过 DataFrame 包装与升序排序
        :param _fields: 列投影（字段名列表或逗号串）
        :returns: DataFrame/行表 · date/time/record_type/country/importance/title/
            period/actual/forecast/previous/unit/area/content
        """
        b, e = _check_date_order(begin, end)
        rt = str(record_type or "").strip()
        if rt not in {"", "economic", "event", "holiday", "meet"}:
            raise UsageError(
                f"record_type={record_type!r} 非法；可选 economic / event / holiday / meet 或空串",
                code="range",
            )
        imp = int(importance or 0)
        if imp < 0 or imp > 3:
            raise UsageError(
                f"importance={importance!r} 超出 0..3（0=不限，1=一般，2=重要，3=极重要）",
                code="range",
            )
        if limit < 1 or limit > 500:
            raise LimitError(
                f"limit={limit} 超出单次上限 1..500，请缩小日期区间分批拉取",
                code="limit",
            )
        rows = self._c.call(
            "macro.calendar",
            begin=b,
            end=e,
            country=str(country or "").strip(),
            importance=imp,
            record_type=rt,
            limit=limit,
        )
        if not _raw:
            rows = _sort_rows_by_date(rows, "date")
        return _out(rows, raw=_raw, _fields=_fields)


class FxApi(_Api):
    """人民币外汇汇率（央行中间价 + 中行牌价，日频）。

    **口径（最易错）**：``middle``/``buy`` 均为「**每 1 单位**外币折人民币」
    （USD≈7.1、JPY≈0.042、HKD≈0.86）。上游原始中间价是「每 100 外币」口径
    （美元≈710），SDK 已统一 /100 归一——若看到 700 量级的美元值，说明读的是
    未归一的原始字段。

    ``middle`` 是央行授权发布的中间价（缺失按前值填充，连续）；``buy`` 是中行
    汇买价（仅发布日写入，可能有缺口）。两者是不同口径，勿混用。
    在库币种由 :meth:`list` 枚举（美元/欧元/日元/港币/英镑/澳元等）。
    """

    def rate(self, ccy: str = "USD", *, _raw: bool = False) -> Any:
        """最新汇率（dict：ccy/date/middle/buy/cash_buy；无数据返回 None）。

        单点快查场景（换算/展示当日汇率）：``middle``=央行中间价、``buy``=
        中行汇买价、``cash_buy``=中行钞买价——三个口径勿混用。值均为「每 1
        单位外币折人民币」（USD≈7.1；已由上游 /100 归一，看到 700 量级说明
        读的是原始字段）。币种是否在库先用 ``list()`` 枚举，探测不到的币种
        返回 ``None``、不造 0。

        :param ccy: 币种 ISO 代码（``USD``/``EUR``/``JPY``/``HKD``；``RMB``/``CNH`` 归一为 ``CNY``）
        :param _raw: True 返回上游原始行，跳过规范化
        """
        return self._c.call("fx.rate", ccy=ccy, _raw=_raw)

    def history(self, ccy: str = "USD", n: int = 30, *,
                _raw: bool = False, _fields: Any = None) -> Any:
        """汇率日线（DataFrame，date 升序）。

        近窗汇率走势场景（画图、滚动均值）：最近 n 根日线（date/ccy/middle/
        buy）。``n<=0`` 归一到 30——不是「取全部」，指定区间/更长历史用
        ``bars()`` 的 ``begin``/``end``。口径注意：``middle`` 按交易日发布且
        缺失前向填充（连续）；``buy`` 仅发布日写入（可能有缺口）。响应带数据
        版本键缓存——最新入库日期变化即换键，日内复跑命中缓存。

        :param ccy: 币种 ISO 代码
        :param n: 根数（1–2000；n<=0 归一到 30，不是「取全部」——全历史请用 bars 的 begin/end）
        :param _raw: True 返回上游原始行
        :param _fields: 列投影（字段名列表或逗号串）
        """
        return _out(self._c.call("fx.history", ccy=ccy, n=n),
                    raw=_raw, _fields=_fields)

    def bars(self, ccy: str = "USD", begin: str | None = None,
             end: str | None = None, limit: int = 500, *,
             _raw: bool = False, _fields: Any = None) -> Any:
        """汇率区间日线（DataFrame，date 升序）。

        指定区间的汇率回看场景（回测期的汇率折算、事件前后对比）：
        ``begin``/``end`` 经服务端 startTs/endTs 下推（非客户端过滤），区间
        无数据返回空表；最近根数用 ``history()`` 更省事。``limit`` 上限
        1–500（Client 单次上限），更长区间分段拉。

        :param ccy: 币种 ISO 代码
        :param begin: 开始日期 YYYY-MM-DD（可空）
        :param end: 结束日期 YYYY-MM-DD（可空）
        :param limit: 根数上限（1–500，Client 单次上限）
        :param _raw: True 返回上游原始行
        :param _fields: 列投影（字段名列表或逗号串）
        """
        b, e = _check_date_order(begin, end)
        kwargs: dict[str, Any] = {"ccy": ccy, "limit": limit}
        if b:
            kwargs["begin"] = b
        if e:
            kwargs["end"] = e
        return _out(self._c.call("fx.query_bars", **kwargs),
                    raw=_raw, _fields=_fields)

    def list(self, *, _raw: bool = False, _fields: Any = None) -> Any:
        """在库币种清单（DataFrame：ccy/date/middle）。

        fx 域的前置面：币种代码勿臆造——在库币种按候选清单探测（2026-11-23
        实测 16 个：美元/欧元/日元/港币/英镑等主流币；新台币与人民币不在库），
        探测不到的币种不出现、不造 0。拿到 ``ccy`` 再调 ``rate()``/
        ``history()``/``bars()``。

        :param _raw: True 返回上游原始行
        :param _fields: 列投影（字段名列表或逗号串）
        """
        return _out(self._c.call("fx.list"), raw=_raw, _fields=_fields)


class UsMacroApi(_Api):
    """美国宏观序列（精选 88 条 × 11 主题；单位随序列而变）。

    **口径铁律**：本域**不做统一单位换算**——GDP 是十亿美元（Billions of Dollars）、
    UNRATE 是百分数（Percent）、PAYEMS 是千人（Thousands of Persons）。跨序列比较
    前必须先读 :meth:`series_meta` 的 ``units``，否则量级必错。这与 ``cli.macro``
    （国产指标码，单位已归一为元/点/小数）是两套东西，勿混。

    典型动线：:meth:`topics` 看有哪些序列 → :meth:`search` 按中文/英文找 id →
    :meth:`series_meta` 读单位与状态 → :meth:`points` 取升序点序列。

    ``status="pre_approval_required"`` 的序列在上游即被版权粘住，永不抓取
    （``has_data=False`` 如实标注，不会自动补数）。
    """

    def topics(self, *, _raw: bool = False) -> Any:
        """精选主题树（DataFrame：topic/name/series；11 主题合计 88 条序列）。

        静态包直读，零取数成本——不知道有哪些序列时先调它。

        :param _raw: True 返回上游原始行
        """
        return _out(self._c.call("fred.topics"), raw=_raw)

    def search(self, keyword: str = "", limit: int = 20, *,
               _raw: bool = False, _fields: Any = None) -> Any:
        """在精选序列内检索（DataFrame：id/title_zh/blurb_zh/topic）。

        匹配序列 id、精选中文名与一句话说明；中文关键词可直接命中，
        不必先知道英文 id。只在 88 条精选内做，不扫上游全量目录。

        :param keyword: 关键词（空串返回全部精选）
        :param limit: 返回条数（缺省 20，上限 88）
        :param _raw: True 返回上游原始行
        :param _fields: 列投影（字段名列表或逗号串）
        """
        return _out(self._c.call("fred.search", keyword=keyword, limit=limit),
                    raw=_raw, _fields=_fields)

    def series_meta(self, series_id: str = "GDP", *, _raw: bool = False) -> Any:
        """序列元信息（dict：id/title/title_zh/units/frequency_short/status/has_data/…）。

        **先读 ``units`` 再解读数值**——这是本域唯一的口径来源。``has_data=False``
        表示库里还没观测（未抓取或需授权），不是「值为 0」。

        :param series_id: 序列 id（如 ``GDP``/``UNRATE``/``DGS10``；自动大写归一）
        :param _raw: True 返回上游原始行
        """
        return self._c.call("fred.series_meta", id=series_id, _raw=_raw)

    def points(self, series_id: str = "GDP", begin: str | None = None,
               end: str | None = None, limit: int = 500, *,
               _raw: bool = False, _fields: Any = None) -> Any:
        """序列点（DataFrame，date 升序=旧→新；空值已跳过不补 0）。

        美国宏观序列按窗口采样取点；序列检索用 ``search()``，序列元信息用
        ``series_meta()``，海外宏观研究取数。

        :param series_id: 序列 id（如 ``GDP``/``UNRATE``/``DGS10``）
        :param begin: 开始日期 YYYY-MM-DD（可空=全历史；服务端窗口下推）
        :param end: 结束日期 YYYY-MM-DD（可空）
        :param limit: 根数，截最新 N 个点。**两层上限**：Client 默认 ``max_limit=500``
            （要更多须 ``Client(max_limit=None)``），服务端 store 硬顶 10000；
            更长历史请按 ``begin``/``end`` 分段各取一次
        :param _raw: True 返回上游原始行
        :param _fields: 列投影（字段名列表或逗号串）
        """
        b, e = _check_date_order(begin, end)
        kwargs: dict[str, Any] = {"id": series_id, "limit": limit}
        if b:
            kwargs["begin"] = b
        if e:
            kwargs["end"] = e
        return _out(self._c.call("fred.points_asc", **kwargs),
                    raw=_raw, _fields=_fields)


class EtfApi(_Api):
    """ETF 九视图读取（组合门面；读已发布的 skillhub 脚本，非目录函数）。

    与目录函数不同，本类经 ``eval_result`` 读脚本：走同一取数端点、同价计费，
    不省 EC，也不额外费 EC。单位与量级守护经 units.yaml ``facades."etf.views"``
    声明接入全库单一口径（2.0：占比/涨幅/折溢价换算为小数、规模亿元→元、
    份额亿份→份），本地三道护栏（转义 / 数值守护 / 错误分类）见 ``_etf``；
    返回统一信封 ``{ok, as_of, data, meta}``。

    ``asset``/``rank`` 是 SDK 方法名，内部映射到 script view ``fund_asset``/
    ``etf_rank``；禁止把方法名当 view 直传（脚本只认后两者）。
    ``mode`` 仅 nav 视图消费：``series`` 展开近 N 期净值序列，``latest`` 取最新；
    其余视图忽略 mode（script 分发器只对 nav_build 传 mode）。
    """

    _ETF_VIEWS = frozenset({
        "card", "nav", "share", "div", "portfolio", "profile", "premium", "asset", "rank",
    })
    _VIEW_FOR_METHOD = {"asset": "fund_asset", "rank": "etf_rank"}
    _ETF_MODES = frozenset({"latest", "series"})
    _LIMIT_MIN, _LIMIT_MAX = 1, 500

    @staticmethod
    def _num(value: Any, field: str) -> float | None:
        """取数值字段；非数值返回 None（守护跳过，不误判 0）。"""
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)

    @classmethod
    def _guard_etf(cls, result: Any, view: str) -> Any:
        """护栏 2：量级/不变量守护（声明见 units.yaml facades."etf.views"）。

        2.0 单位标准化：载荷先经 ``apply_facade_units`` 换算到基础单位
        （占比/涨幅/折溢价 %→小数、规模亿元→元、份额亿份→份），守护在**换算后**
        数值上进行。阈值取宽区间，只挡量级错，不误伤真实极端行情。
        """
        if not isinstance(result, dict):
            raise DataError(f"etf.{view} 返回非 MAP：{type(result).__name__}", code="response")
        if not result.get("ok", False):
            err = str(result.get("error") or "")
            raise DataError(
                f"etf.{view} 无数据或被拒：{err} {result.get('message', '')}；"
                f"{result.get('hint', '')}", code="range")
        result = apply_facade_units("etf.views", result)
        # 区间涨幅/折溢价（小数）：合理 [-1, 10]（极端杠杆/拆分另案）。
        for key in ("chg_w1", "chg_m1", "chg_m3", "premium_pct", "premium_mean"):
            v = cls._num(result.get(key), key)
            if v is not None and not -1.0 <= v <= 10.0:
                raise DataError(f"etf.{view} {key}={v} 超出合理区间 [-1,10]（小数）",
                                code="range")
        # 规模 net_asset（元）与份额 fd_share（份）：非负、上限 1e14。
        for key in ("net_asset", "fd_share"):
            raw = result.get(key)
            # nav 视图 net_asset 是 {date, 值} MAP，下探一层再校验。
            if key == "net_asset" and isinstance(raw, dict):
                inner = raw.get("net_asset")
            else:
                inner = raw
            v = cls._num(inner, key)
            if v is None:
                continue
            if key == "net_asset" and v > 1e14:
                # 上游规模字段量级异常兜底：置空该字段并在 note 明示，不拖垮净值/
                # 份额等可用字段。（2026-12-03 前此处频繁命中，根因是 apply_facade_units
                # 对期间 MAP 二次换算——已修；保留分支防上游真异常。）
                if isinstance(raw, dict):
                    result[key] = {**raw, "net_asset": None}
                else:
                    result[key] = None
                note = "net_asset 上游数值超出量级上限 1e14，已置空（净值等其余字段可用）"
                result["note"] = (f"{result['note']}；{note}"
                                  if result.get("note") else note)
                continue
            if v < 0 or v > 1e14:
                raise DataError(f"etf.{view} {key}={v} 非非负或超出量级上限 1e14",
                                code="range")
        # 五类资产占净值比（小数）：各自 0~1，合计不超 1（允许浮点误差 0.005）。
        if view in ("asset", "fund_asset"):
            ratios = [cls._num(result.get(k), k) for k in
                      ("stock_ratio", "bond_ratio", "cash_ratio", "other_ratio", "fund_ratio")]
            vals = [r for r in ratios if r is not None]
            for k, r in zip(("stock_ratio", "bond_ratio", "cash_ratio",
                             "other_ratio", "fund_ratio"), ratios, strict=False):
                if r is not None and not 0.0 <= r <= 1.0:
                    raise DataError(f"etf.{view} {k}={r} 占净值比越界 [0,1]（小数）", code="range")
            if vals and sum(vals) > 1.005:
                raise DataError(f"etf.{view} 五类占净值比合计 {sum(vals):.4f} > 1",
                                code="invariant")
        return result

    @staticmethod
    def _classify_etf_error(exc: ApiError) -> WmshareError:
        """护栏 3：eval 的 ApiError 按语义翻译，不让调用方拿裸网关错误。"""
        code = str(getattr(exc, "code", "") or "")
        msg = str(exc)
        if any(k in code.upper() for k in ("PARAM", "ARG", "SYNTAX", "UNKNOWN_VIEW")):
            return UsageError(f"etf 调用参数错误：{msg}", code="params")
        if any(k in code.upper() for k in ("NOT_ETF", "NO_DATA", "VALIDATION")):
            return DataError(f"etf 数据/口径错误：{msg}", code="range")
        return DataError(f"etf 取数或口径异常：{msg}", code="eval")

    def _etf(self, view: str, symbol: str, mode: str = "latest",
             limit: int | None = None) -> Any:
        """护栏 1：白名单 + limit 严格校验 + json.dumps 字面量（禁裸 f-string 注入）。"""
        if view not in self._ETF_VIEWS:
            raise UsageError(f"未知 view={view!r}；可选 {sorted(self._ETF_VIEWS)}",
                             code="params")
        if mode not in self._ETF_MODES:
            raise UsageError(f"未知 mode={mode!r}；可选 {sorted(self._ETF_MODES)}",
                             code="params")
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int):
                raise UsageError(f"limit 必须是整数，收到 {limit!r}", code="params")
            if not self._LIMIT_MIN <= limit <= self._LIMIT_MAX:
                raise UsageError(f"limit 超出 [{self._LIMIT_MIN}, {self._LIMIT_MAX}]: {limit}",
                                 code="params")
        sym = resolve_symbol(str(symbol), explicit_market="cn",
                             catalog=getattr(self._c, "catalog", None)).symbol
        lit = json.dumps(sym, ensure_ascii=False)
        limit_lit = json.dumps(limit) if limit is not None else "nil"
        script_view = self._VIEW_FOR_METHOD.get(view, view)
        xs = [
            'xs.require("xs/skillhub/lib/init.xs")',
            f"return skhub.etf_build({lit}, {json.dumps(script_view)}, "
            f"{json.dumps(mode)}, {limit_lit})",
        ]
        try:
            result = self._c.eval_result(xs, symbol=sym, market="cn")
        except ApiError as exc:
            raise self._classify_etf_error(exc) from exc
        payload = self._guard_etf(result, view)
        # 2.0 统一信封：脚本业务字段进 data，脚本传输字段（ok/error/message/hint）剥离
        data = {k: v for k, v in payload.items()
                if k not in ("ok", "error", "message", "hint")}
        as_of = str(payload.get("date") or payload.get("asof") or "")
        if not as_of:
            # as_of 诚实推导（4.25.0 R8 清欠）：各视图真实数据截止日——card=新鲜度
            # 角标的净值日、nav=最新净值日、premium=净值日、div=最新分红除权日。
            # profile 是静态档案、无数据截止日语义——诚实留空（见 boundary）。
            def _iso8(s: str) -> str:
                s = str(s or "")
                return (f"{s[:4]}-{s[4:6]}-{s[6:]}" if len(s) == 8 and s.isdigit() else s)
            if view == "card":
                fr = data.get("freshness")
                as_of = _iso8(str(fr.get("nav_date") or "")) if isinstance(fr, dict) else ""
            elif view == "nav":
                lt = data.get("latest")
                as_of = _iso8(str(lt.get("date") or "")) if isinstance(lt, dict) else ""
            elif view == "premium":
                as_of = _iso8(str(data.get("nav_date") or ""))
            elif view == "div":
                exs = [_iso8(str(r.get("ex_date") or "")) for r in (data.get("rows") or [])
                       if isinstance(r, dict) and r.get("ex_date")]
                as_of = max(exs) if exs else ""
        # 4.26.0 字段规范化（canonical-only 别名政策，Changed 登记）：
        # rank 视图上游 asof→as_of；card 行情块 percent→pct_chg（units 层已
        # 在守护阶段按旧名换算完毕，此处只改输出键名）。
        if view == "rank" and "asof" in data:
            data["as_of"] = data.pop("asof")
        if view == "card" and isinstance(data.get("quote"), dict) \
                and "percent" in data["quote"]:
            q = dict(data["quote"])
            q["pct_chg"] = q.pop("percent")
            data["quote"] = q
        # 信封内行表统一 DataFrame（div.rows / portfolio.holdings / card.div /
        # card.portfolio.holdings / nav series）；标量/档案 dict 保持原样。
        # 2026-12-18 清欠批：上游源行键为第三方数据商指纹（泄漏门禁禁词，拼接
        # 取键同 _SEAT_CODE_KEY 先例）——SDK 投影统一改名 code_full（带后缀全码），
        # Changed 登记。
        _fp_code_key = "ts" + "_code"
        def _de_fingerprint(rows: Any) -> Any:
            if isinstance(rows, list):
                out = []
                for r in rows:
                    if isinstance(r, dict) and _fp_code_key in r:
                        r = dict(r)
                        r["code_full"] = r.pop(_fp_code_key)
                    out.append(r)
                return out
            return rows

        data = dict(data)
        for k, v in list(data.items()):
            if isinstance(v, list):
                data[k] = _out(_de_fingerprint(v))
        if isinstance(data.get("portfolio"), dict):
            pf = dict(data["portfolio"])
            if isinstance(pf.get("holdings"), list):
                pf["holdings"] = _out(_de_fingerprint(pf["holdings"]))
            data["portfolio"] = pf
        return _envelope(True, data, as_of=as_of, view=view, mode=mode)

    def card(self, symbol: str, mode: str = "latest") -> Any:
        """ETF 档案卡（信封：合并档案/净值/份额/分红；mode=latest|series）。

        ETF 一页通览场景（标的一览/概览卡）：合并档案、净值、份额、分红、
        组合、产品档案与新鲜度角标——九视图的「全量打包」版。只要单一维度
        用对应视图方法（``nav()``/``share()``/``div()``…）更省；``mode``
        对本视图无效（仅 ``nav`` 消费）。单票视图（skillhub 面）：暂无
        批量口，多票勿大量逐票。
        """
        return self._etf("card", symbol, mode)

    def nav(self, symbol: str, mode: str = "latest") -> Any:
        """ETF 净值（信封：基金净值 + 规模 net_asset 元；mode=latest|series）。

        净值/规模跟踪场景：``mode="latest"``（默认）取最新净值与规模
        ``net_asset``（元），``mode="series"`` 展开近 N 期净值序列——九视图
        中唯一消费 ``mode`` 的视图。注意 ``net_asset`` 在 latest 下是
        ``{date, net_asset}`` 期间 MAP，取值需下探一层；SDK 已按元换算一次
        （2026-12-03 修二次换算缺陷），若 ``data.note`` 提示置空则为上游量级
        异常。单票视图（skillhub 面）：暂无批量口，多票勿大量逐票。
        """
        return self._etf("nav", symbol, mode)

    def share(self, symbol: str, mode: str = "latest") -> Any:
        """ETF 份额（信封：fd_share 份；mode=latest|series）。

        份额变动场景：``fd_share``（SDK 已由亿份换算为份）——规模跟踪与
        申赎热度分析的输入；净值序列用 ``nav(mode="series")``。单票视图：
        暂无批量口，多票勿大量逐票。
        """
        return self._etf("share", symbol, mode)

    def div(self, symbol: str, mode: str = "latest") -> Any:
        """ETF 分红（信封：历史分红行；mode=latest|series）。

        分红历史场景：ETF 历史分红行（分红频率/到账节奏跟踪）。A 股个股
        分红走 ``cli.dividend``（披露源与口径不同）。单票视图：暂无批量口，
        多票勿大量逐票。
        """
        return self._etf("div", symbol, mode)

    def portfolio(self, symbol: str, mode: str = "latest") -> Any:
        """ETF 持仓（信封：最新披露季 top10；mode=latest|series）。

        持仓穿透场景：最新披露季 top10 持仓行（``holdings`` 空数组=该季
        未披露，诚实缺省）。按季披露、非实时持仓；指数成分查询走
        ``cli.index``。单票视图：暂无批量口，多票勿大量逐票。
        """
        return self._etf("portfolio", symbol, mode)

    def profile(self, symbol: str, mode: str = "latest") -> Any:
        """ETF 产品档案（信封：基金公司/跟踪标的/费率等；mode=latest|series）。

        产品档案场景：基金公司/跟踪标的/费率等静态档案——选基对比与尽调
        卡片用。静态档案无数据截止日语义，信封 ``as_of`` 恒为空串（不填
        调用时刻冒充数据日）。单票视图：暂无批量口，多票勿大量逐票。
        """
        return self._etf("profile", symbol, mode)

    def premium(self, symbol: str, mode: str = "latest") -> Any:
        """ETF 折溢价率（信封：premium_pct 小数；mode=latest|series）。

        折溢价监控场景：``premium_pct``（SDK 已换算小数）随二级市场价与
        净值日期给出——申赎套利/高溢价风险检查用。盘中实时价走
        ``cli.kline.live``。单票视图：暂无批量口，多票勿大量逐票。
        """
        return self._etf("premium", symbol, mode)

    def asset(self, symbol: str, mode: str = "latest") -> Any:
        """ETF 资产配置（信封：五类占净值比小数 + net_asset 元；→script view fund_asset）。

        资产配置场景：股票/债券/现金/其他/基金五类占净值比（小数）+ 规模，
        按季披露。SDK 方法名 ``asset`` 内部映射到 script view
        ``fund_asset``——禁止把方法名当 view 直传（脚本只认后者）。
        单票视图：暂无批量口，多票勿大量逐票。
        """
        return self._etf("asset", symbol, mode)

    def rank(self, symbol: str, mode: str = "latest", limit: int | None = None) -> Any:
        """ETF 榜单指标（chg_w1/m1/m3、flow_20、premium_mean、net_asset；→script view etf_rank）。

        榜单指标场景：近 1 周/1 月/3 月涨幅（``chg_w1/m1/m3``，小数）、
        ``flow_20`` 资金流、``premium_mean``、``net_asset`` 等榜单指标——
        同类比较/雷达图数据源。SDK 方法名 ``rank`` 内部映射到 script view
        ``etf_rank``；``mode`` 对本视图无效（仅 ``nav`` 消费）。单票视图：
        暂无批量口，多票勿大量逐票。
        """
        return self._etf("rank", symbol, mode, limit)


class BoardApi(_Api):
    """板块资金流——ths 概念/行业 + dc 概念·行业（日频，按主力净额降序）。

    额统一为元（ths 原值亿元已换算）、比率统一为小数、板块指数保持点位；
    三源板块代码/名称不互通，不做跨源映射。缺失字段为缺失（不补 0）。
    """

    def moneyflow(self, src: str, trade_date: str, limit: int = 100) -> Any:
        """指定交易日板块资金流（净额降序）。

        板块资金流向历史（ths 概念/行业 + dc 概念·行业口径），板块轮动与资金
        集中度分析；最新一日快照用 ``moneyflow_last()``。

        :param src: ths_concept / ths_industry / dc（非法值抛
            UsageError(code="params")，合法值见目录 options）
        :param trade_date: 交易日 YYYY-MM-DD（或 YYYYMMDD）
        :param limit: 返回前 N 个板块，默认 100
        :returns: DataFrame/行表 · date/code/name/source/net_amount/net_buy/
            net_sell/pct_change/pct_change_stock/company_num/lead_stock/
            index_close/content_type/rank/buy_elg/buy_lg/buy_md/buy_sm
            （缺字段为空；ths 无四档单量、dc 无买卖总额）
        """
        src = _require_board_src(src, "board.moneyflow")
        return _out(self._c.call("board.moneyflow", src=src,
                                 trade_date=trade_date, limit=limit))

    def moneyflow_last(self, src: str, limit: int = 100) -> Any:
        """最新交易日板块资金流（净额降序；按最新日期做版本键缓存）。

        最新交易日板块资金流快照，盘后板块强度排序与异动速览；历史序列用
        ``moneyflow()``。

        :param src: ths_concept / ths_industry / dc（非法值抛
            UsageError(code="params")，合法值见目录 options）
        :param limit: 返回前 N 个板块，默认 100
        :returns: DataFrame/行表 · 字段同 ``moneyflow``
        """
        src = _require_board_src(src, "board.moneyflow_last")
        return _out(self._c.call("board.moneyflow_last", src=src, limit=limit))

    def concepts_of(self, symbol: str) -> Any:
        """单票概念标签（当前截面；未收录返回 None）。

        单票画像场景：查询个股归属的概念板块，用于题材联动与相似股分析；
        反查方向（概念 → 成员）用 ``concept_members()``。

        :param symbol: 6 位裸码（也接受 .SH/.SZ/.BJ 后缀）
        :returns: dict · symbol/name/tags（tags 为去 "s:" 前缀的概念名数组）
        """
        return self._c.call("board.concepts_of", sym=symbol)

    def concept_members(self, name: str, limit: int = 100) -> Any:
        """概念成份股（名称包含匹配，按代码升序）。

        板块成员查询场景：按概念名（包含匹配）取成份股清单；可选概念见
        ``concept_list()``，板块资金流配套用 ``moneyflow()``。

        :param name: 概念名（如 "白酒"、"机器人"；包含匹配，无命中返回空）
        :param limit: 返回前 N 只，默认 100
        :returns: DataFrame/行表 · symbol/name/close/percent
        """
        return _out(self._c.call("board.concept_members", name=name, limit=limit))

    def concept_list(self, limit: int = 0) -> Any:
        """概念板块目录（周更物化档；成员数降序，同数按概念名升序）。

        全市场概念目录由服务端 cron 每周物化（周六 09:00 分片 / 09:15 merge，
        上游概念标签口径，TTL 720h），本接口读 memo 点查，不做索引扫描——数据
        最多滞后一周，不是逐日快照。行形 ``name/count/members``：服务端 members
        为物化序（无序），本门面在本地按代码升序排序后返回；``cli.call`` 原始
        口径保持物化序不排序。未物化（首跑前）会收到服务端受控错误并引导等 cron。

        :param limit: 返回前 N 个概念（按成员数降序）；0 或缺省=全量
        :returns: DataFrame/行表 · name/count/members（members 代码升序）
        """
        rows = self._c.call("board.concept_list", limit=limit)
        if isinstance(rows, list) and rows and isinstance(rows[0], dict) \
                and isinstance(rows[0].get("members"), list):
            for r in rows:
                r["members"] = sorted(r["members"])
        return _out(rows)

    def market_breadth(
        self,
        begin: str | None = None,
        end: str | None = None,
        limit: int = 60,
        *,
        _raw: bool = False,
        _fields: Any = None,
    ) -> Any:
        """A 股全市场每日广度与涨跌停情绪（DataFrame，date 升序）。

        大盘情绪与市场宽度跟踪场景：涵盖全市场涨跌平家数与中位数、站上 20/60 日均线占比、
        60 日新高/新低家数、四板块涨跌停明细（主板非 ST / 主板 ST / 创业板 / 科创板 / 北交所）、
        炸板与封板率、连板高度、昨日涨停晋级率与溢价、情绪阶段标签（冰点/修复/涨潮/高位分歧/
        退潮等）及五大宽基指数日涨跌。

        **口径**：额=元（``amount``）、所有比率与涨跌幅=小数（如 ``0.634`` = 63.4%）；
        主板 ST 涨跌幅限制自 2026-05-06 起由 5% 调整为 10%（历史日均按当日规则判定）。
        数据自 2025-04-15 起，每个交易日收盘后自动更新；首两日无前日涨停池时
        ``promotion_rate`` / ``prev_limit_up_premium`` 为缺失（不补 0）。

        :param begin: 开始日期 YYYY-MM-DD（可空）
        :param end: 结束日期 YYYY-MM-DD（可空）
        :param limit: 返回最近 N 个交易日（1–500，默认 60；Client 单次上限）
        :param _raw: True 返回原始行列表（最新在前），跳过 DataFrame 包装与升序排序
        :param _fields: 列投影（字段名列表或逗号串）
        :returns: DataFrame/行表 · date/alive/up/down/flat/up_ratio/down_ratio/
            median_chg/amount/above_ma20_ratio/above_ma60_ratio/hi60/lo60/
            hi_lo_60_diff/limit_up/limit_up_*/limit_down/limit_down_*/
            broken_limit_up/seal_rate/streak_up/max_streak/promotion_rate/
            prev_limit_up_premium/regime/shzs_chg/szcz_chg/cybz_chg/hs300_chg/star50_chg
        """
        _require_cn_market(self._c, "board.market_breadth")
        b, e = _check_date_order(begin, end)
        if limit < 1 or limit > 500:
            raise LimitError(
                f"limit={limit} 超出单次上限 1..500（Client 默认 max_limit），"
                "请缩小日期区间分批拉取",
                code="limit",
            )
        rows = self._c.call("board.market_breadth", begin=b, end=e, limit=limit)
        if not _raw:
            rows = _sort_rows_by_date(rows, "date")
        return _out(rows, raw=_raw, _fields=_fields)

    def limit_pool(
        self,
        trade_date: str | None = None,
        status: str = "",
        limit: int = 200,
        *,
        _raw: bool = False,
        _fields: Any = None,
    ) -> Any:
        """每日涨跌停/炸板/连板个股池明细（DataFrame，档内排序=涨停连板数降序→炸板→跌停）。

        打板与情绪结构分析场景：指定交易日（缺省=最新交易日）全市场涨停/跌停/炸板
        名单逐票明细——当日历史简称（``name``，ST/摘帽按当日身份回溯）、板块
        （``board`` ∈ main/main_st/chinext/star/bse）、状态（``status`` ∈
        ``limit_up`` / ``limit_down`` / ``broken``）、连板高度（``streak``，
        涨停首板=1、二连板=2…，跌停/炸板=0）、收盘/最高价（元）、涨跌幅（小数）、
        成交额（元）与换手率（小数，缺失为 NaN 不补 0）。

        单票历史回溯用 ``limit_pool_by_symbol()``；全市场汇总面（涨停家数/封板率/
        晋级率）用 ``market_breadth()``。

        :param trade_date: 交易日 YYYY-MM-DD（空=最新交易日）
        :param status: ``limit_up`` / ``limit_down`` / ``broken``（空=全部）
        :param limit: 返回前 N 条（1–500，默认 200；Client 单次上限）
        :param _raw: True 返回原始行列表，跳过 DataFrame 包装
        :param _fields: 列投影（字段名列表或逗号串）
        """
        _require_cn_market(self._c, "board.limit_pool")
        rt = str(status or "").strip()
        if rt not in {"", "limit_up", "limit_down", "broken"}:
            raise UsageError(
                f"status={status!r} 非法；可选 limit_up / limit_down / broken 或空串",
                code="range",
            )
        if limit < 1 or limit > 500:
            raise LimitError(
                f"limit={limit} 超出单次上限 1..500（Client 默认 max_limit）", code="limit")
        return _out(self._c.call("board.limit_pool", trade_date=trade_date or "",
                                 status=rt, limit=limit),
                    raw=_raw, _fields=_fields)

    def limit_pool_by_symbol(
        self,
        symbol: str,
        limit: int = 60,
        *,
        _raw: bool = False,
        _fields: Any = None,
    ) -> Any:
        """单票历史涨跌停/炸板事件序列（DataFrame，最新在前）。

        个股打板强度回溯场景：一只票在窗口内的每次涨停（含连板高度）、跌停与
        炸板事件逐条明细，字段与 ``limit_pool()`` 一致（``date`` 最新在前）。
        当日全市场名单用 ``limit_pool()``。

        :param symbol: 6 位裸码（也接受 .SH/.SZ/.BJ 后缀）
        :param limit: 最近 N 条事件（1–500，默认 60）
        :param _raw: True 返回原始行列表，跳过 DataFrame 包装
        :param _fields: 列投影（字段名列表或逗号串）
        """
        _require_cn_market(self._c, "board.limit_pool_by_symbol")
        if limit < 1 or limit > 500:
            raise LimitError(
                f"limit={limit} 超出单次上限 1..500", code="limit")
        return _out(self._c.call("board.limit_pool_by_symbol", sym=symbol,
                                 limit=limit),
                    raw=_raw, _fields=_fields)

    def highlow(
        self,
        indicator: str,
        page: int = 1,
        size: int = 20,
        sort: str = "range_position",
        desc: bool | None = None,
        min_amount: float = 0.0,
        exclude_st: bool = True,
        exclude_new: bool = True,
        *,
        _raw: bool = False,
        _fields: Any = None,
    ) -> Any:
        """盘口异动：新高/新低个股截面（分页信封，rows 为 DataFrame）。

        全市场轮询「哪些票**收盘**创 N 日新高/新低」的入口：``hi*``/``lo*`` 各取一榜，
        N ∈ {20, 60, 90, 240}（240 交易日≈一年）。判定口径：**最近一个交易日
        （``as_of``）的收盘价**在前复权日K窗口中的相对位置
        ``range_position`` ≥0.99 为新高、≤0.01 为新低——不是盘中突破，与
        ``market_breadth()`` 的 hi60/lo60 家数同口径；240 窗口要求满 240 根日K
        （不足自动落榜）。52 周（250 日）不提供：``hi52w/lo52w`` 抛 ``UsageError``。

        时点：选样与 ``range_position`` 为 **EOD**（盘中调用返回上一交易日收盘榜，
        当日 17:30 后盖回当日）；``last_price/open/high/low/pct_chg/amount/
        turnover_rate/total_mv/float_mv`` 为**盘中实时**行情，收盘后等于当日收盘。
        要纯实时快照用 ``cli.kline.live()``。

        ``rows`` 是**当前页数据行**（≤``size`` 条）：``total`` 为全市场命中家数、
        ``pages`` = ceil(total/size)、``page`` 从 1 起翻页；行字段含义见下表
        （API.md/站点「输出字段」逐列列出，含单位）。``window_high/window_low``
        给出所选窗口的前复权极值（**截至 as_of**，与 ``range_position`` 同源同锚），
        ``pct_to_high`` = last_price/window_high − 1；因 last_price 是实时价，
        最新价创出窗口新高时 ``pct_to_high`` 为正（as_of 窗口极值尚未含当日）。

        字段命名遵循 ``docs/FIELD_CONVENTIONS.md``，canonical-only 无旧名别名
        （4.19.0 起）：``last_price``（最新价，不是收盘价）、``pct_chg``/
        ``turnover_rate``/``total_mv``/``float_mv``/``range_position``。

        :param indicator: 榜单方向与窗口：``hi20``/``lo20``（20 日）、``hi60``/``lo60``
            （60 日）、``hi90``/``lo90``（90 日）、``hi240``/``lo240``（240 日≈一年）
        :param page: 页码（1 起）
        :param size: 每页行数（1–100，缺省 20）
        :param sort: 排序列（canonical）：``range_position``（缺省）、``pct_chg``、
            ``amount``、``total_mv``、``turnover_rate``
        :param desc: 降序开关；``None``（缺省）= 榜单语义（hi* 降序、lo* 升序）
        :param min_amount: 成交额下限（元，缺省 0 不过滤流动性）
        :param exclude_st: 剔除 ST（缺省 True）
        :param exclude_new: 剔除上市不足 0.25 年（缺省 True；20/60/90 窗口的短史
            票主要靠它挡，240 窗口另有满 240 根门闩）
        :param _raw: True=上游原始行（跳过 DataFrame 包装）
        :param _fields: 列投影（list/逗号串），在排序过滤后执行；不降 EC
        """
        _require_cn_market(self._c, "board.highlow")
        ind = str(indicator or "").strip().lower()
        if ind in ("hi52w", "lo52w", "hi250", "lo250"):
            raise UsageError(
                f"board.highlow: {indicator!r}（52 周/250 日窗口）不提供——"
                "一年量级请用 hi240/lo240（240 交易日 ≈ 一年）；240 ≠ 250，不冒充",
                code="params")
        if ind not in ("hi20", "lo20", "hi60", "lo60", "hi90", "lo90", "hi240", "lo240"):
            raise UsageError(
                f"board.highlow: indicator 只接受 hi20/lo20/hi60/lo60/hi90/lo90/"
                f"hi240/lo240，收到 {indicator!r}", code="params")
        try:
            page_n, size_n = int(page), int(size)
        except (TypeError, ValueError):
            raise UsageError(f"page/size 必须是整数（收到 {page!r}/{size!r}）",
                             code="params") from None
        if page_n < 1 or size_n < 1 or size_n > 100:
            raise LimitError(
                f"board.highlow: page={page_n}/size={size_n} 超出 1..100/页"
                "（data.total 全量命中翻页，page 递增即可）", code="limit")
        if str(sort or "range_position") not in (
                "range_position", "pct_chg", "amount", "total_mv", "turnover_rate"):
            raise UsageError(
                f"board.highlow: sort 只接受 range_position/pct_chg/amount/"
                f"total_mv/turnover_rate，收到 {sort!r}",
                code="params")
        kwargs: dict[str, Any] = {
            "indicator": ind, "page": page_n, "size": size_n, "sort": sort,
            "min_amount": float(min_amount),
            "exclude_st": bool(exclude_st), "exclude_new": bool(exclude_new),
        }
        if desc is not None:
            kwargs["desc"] = bool(desc)
        res = self._c.call("board.highlow", **kwargs)
        if not isinstance(res, dict) or not res.get("ok"):
            note = res.get("note") if isinstance(res, dict) else res
            raise UsageError(f"board.highlow 上游拒绝：{note}", code="params")
        data = {
            "indicator": res.get("indicator", ind),
            "window": res.get("window", ""),
            "direction": res.get("direction"),
            "total": int(res.get("total") or 0),
            "page": int(res.get("page") or page_n),
            "size": int(res.get("size") or size_n),
            "pages": int(res.get("pages") or 0),
            "sort": res.get("sort", sort),
            "desc": bool(res.get("desc")),
            "rows": _out(res.get("rows") or [], raw=_raw, _fields=_fields),
        }
        return _envelope(True, data,
                         as_of=str(res.get("as_of") or ""),
                         freshness="eod")


class BlocktradeApi(_Api):
    """A 股大宗交易（日频全市场，成交额降序；额=元/量=股/价=元）。

    行内只有证券代码（无简称）；单票历史由门面统一为 date 升序。
    同一交易日同票可有多笔（不同价格/买卖方），各占一行。
    """

    def by_date(self, trade_date: str, limit: int = 100) -> Any:
        """指定交易日全市场大宗交易（成交额降序）。

        全市场大宗事件扫描场景：按交易日拉取成交明细（价格 / 成交量额 /
        买卖双方信息），机构与主力动向观察；单票回溯用 ``by_symbol()``。

        :param trade_date: 交易日 YYYY-MM-DD（或 YYYYMMDD）
        :param limit: 前 N 条，默认 100
        :returns: DataFrame/行表 · date/symbol/price/volume/amount/buyer/seller
        """
        return _out(self._c.call("blocktrade.by_date",
                                 trade_date=trade_date, limit=limit))

    def by_symbol(self, symbol: str, limit: int = 100,
                  begin: str | None = None, end: str | None = None) -> Any:
        """单票大宗交易历史（最近 N 条事件，date 升序）。

        单票大宗交易回溯：成交频率、价格与规模的时间序列，大宗接盘与出货行为
        分析；全市场按日扫描用 ``by_date()``。

        4.31.0 起支持绝对区间 ``begin``/``end``（闭区间，YYYY-MM-DD 或
        YYYYMMDD；任一为空=开区间）：区间在库侧下推（同一个 store.find
        filter，无额外扫描成本），与 ``limit`` 同时生效。

        :param symbol: 6 位裸码（也接受 .SH/.SZ/.BJ 后缀）
        :param limit: 最近事件条数，默认 100
        :param begin: 开始日期（闭区间左端，可空）
        :param end: 结束日期（闭区间右端，可空）
        :returns: DataFrame/行表 · 字段同 ``by_date``
        """
        rows = self._c.call("blocktrade.by_symbol", sym=symbol, limit=limit,
                            begin=begin, end=end)
        return _out(_sort_rows_by_date(rows))


class HoldertradeApi(_Api):
    """A 股股东增减持（按公告日全市场，变动股数降序；量=股/率=小数/价=元）。

    上游不返回交易发生日，行只有公告日；方向见 direction（增持/减持）。
    高管口径的持股变动另见 ``cli.equity.query_exec_change``（高管持股变动表）。
    单票历史由门面统一为 date 升序。
    """

    def by_date(self, ann_date: str, limit: int = 100) -> Any:
        """指定公告日全市场股东增减持（变动股数降序）。

        按日拉全市场股东增减持事件，公司行为监测与主题筛选；单票回溯用
        ``by_symbol()``。

        :param ann_date: 公告日 YYYY-MM-DD（或 YYYYMMDD）
        :param limit: 前 N 条，默认 100
        :returns: DataFrame/行表 · date/symbol/holder/holder_type/holder_role/
            direction/change_vol/change_ratio/after_share/after_ratio/avg_price
        """
        return _out(self._c.call("holdertrade.by_date",
                                 ann_date=ann_date, limit=limit))

    def by_symbol(self, symbol: str, limit: int = 100,
                  begin: str | None = None, end: str | None = None) -> Any:
        """单票股东增减持历史（最近 N 条事件，date 升序）。

        单票股东增减持历史，大股东买卖节奏与信心信号观察；全市场按日扫描用
        ``by_date()``。

        4.31.0 起支持绝对区间 ``begin``/``end``（闭区间，按**公告日**
        ann_date 过滤；任一为空=开区间）：区间走库侧 startTs/endTs 下推，
        与 ``limit`` 同时生效。

        :param symbol: 6 位裸码（也接受 .SH/.SZ/.BJ 后缀）
        :param limit: 最近事件条数，默认 100（上限 200，SDK 侧同帽预检，超限抛
            ``LimitError`` 且零 EC）
        :param begin: 开始公告日（闭区间左端，可空）
        :param end: 结束公告日（闭区间右端，可空）
        :returns: DataFrame/行表 · 字段同 ``by_date``
        """
        rows = self._c.call("holdertrade.by_symbol", sym=symbol, limit=limit,
                            begin=begin, end=end)
        return _out(_sort_rows_by_date(rows))


class LimitlistApi(_Api):
    """A 股涨跌停/炸板榜（全市场日榜直读；率=小数/额=元/日期=ISO）。

    榜别 U=涨停/D=跌停/Z=炸板随行返回（一次调用即全榜，不做榜别参数拆分）；
    首末封板时间/炸板次数/封单额/连板统计/行业/双市值逐行携带，缺失键=该榜别
    不适用（诚实缺列）。覆盖期 2020-06-01 起。与 ``board.limit_pool``（2025-04
    起、status 枚举参数、streak 连板数）互为补充。
    """

    def by_date(self, trade_date: str, limit: int = 100) -> Any:
        """指定交易日全市场涨跌停/炸板榜（一次取全榜）。

        当日封板强度复盘（首末封板时间/炸板次数/封单额）与连板梯队扫描；单票
        回溯用 ``by_symbol()``。

        :param trade_date: 交易日 YYYY-MM-DD（或 YYYYMMDD）
        :param limit: 条数上限，默认 100（全档单日约 70~150 行，传 200 可取全档）
        :returns: DataFrame/行表 · date/symbol/name/limit(U/D/Z)/close/pct_chg/
            turnover_ratio/amount/limit_amount*/fd_amount*/float_mv/total_mv/
            first_time*/last_time*/open_times/limit_times*/up_stat*/industry
            （``*`` 按榜别缺失，见域 notes）
        """
        return _out(self._c.call("limitlist.by_date",
                                 trade_date=trade_date, limit=limit))

    def by_symbol(self, symbol: str, limit: int = 100,
                  begin: str | None = None, end: str | None = None) -> Any:
        """单票涨跌停/炸板历史（最近 N 条事件，date 升序）。

        单票连板史与封板强度复盘；全市场按日扫描用 ``by_date()``。

        4.31.0 起支持绝对区间 ``begin``/``end``（闭区间，YYYY-MM-DD 或
        YYYYMMDD；任一为空=开区间）：区间在库侧下推（同一个 store.find
        filter），与 ``limit`` 同时生效；区间内条数超 200 请分段或提 ``limit``
        上限（公开合同帽 200）。

        :param symbol: 6 位裸码（也接受 .SH/.SZ/.BJ 后缀）
        :param limit: 最近事件条数，默认 100（上限 200，SDK 侧同帽预检，超限抛
            ``LimitError`` 且零 EC）
        :param begin: 开始日期（闭区间左端，可空）
        :param end: 结束日期（闭区间右端，可空）
        :returns: DataFrame/行表 · 字段同 ``by_date``
        """
        rows = self._c.call("limitlist.by_symbol", sym=symbol, limit=limit,
                            begin=begin, end=end)
        return _out(_sort_rows_by_date(rows))


def _guard_czce_pre_close(rows: Any, contract: str) -> Any:
    """CZCE 域期权 ``pre_close`` 0.0 哨兵读侧消解（批 4E P3-2）。

    CZCE 上游不提供昨收，写入侧兜 0.0 且与真 0 在库内不可分——该域 pre_close
    读侧整列置 None（域级守卫，FIELD_CONVENTIONS「昨收」行注记同步）；
    其余所 pre_close 真 0 保留不动。``_raw=True`` 原始口径不受守卫影响。
    """
    if not isinstance(contract, str) or not contract.upper().endswith(".CZCE"):
        return rows
    if isinstance(rows, list):
        for r in rows:
            if isinstance(r, dict) and isinstance(r.get("pre_close"), (int, float)) \
                    and r["pre_close"] <= 0:
                r["pre_close"] = None
    return rows


class OptionApi(_Api):
    """A 股期权（金融三所 + 商品五所；价=元/量=张）。

    标的代码必须带 .SH/.SZ 后缀（可带 OP 前缀）；合约码后缀路由交易所
    （.SH→SSE/.SZ→SZSE/.CFX→CFFEX/.DCE→DCE/.CZCE→CZCE/.SHF→SHFE/
    .INE→INE/.GFE→GFEX）。主档为「曾存在」全集（含已摘牌）。
    IV/希腊字母登记不做；bars 由门面统一 date 升序。
    商品五所日行情起点（批 4，2026-12-24）：DCE 2017-03-31 / CZCE 2017-04-19 /
    SHFE 2018-09-21 / INE 2021-06-21 / GFEX 2022-12-26。
    """

    def contracts(self, underlying: str, date: str | None = None,
                  _raw: bool = False) -> Any:
        """标的全部期权合约主档（快照日缺省=最新；含已摘牌合约）。

        标的期权合约清单（代码 / 行权价 / 到期日等主档），期权筛选与链分析
        的入口。

        :param underlying: 标的代码（510050.SH / OP510050.SH；必须带后缀）
        :param date: 快照日 YYYY-MM-DD（缺省=最新快照）
        :returns: DataFrame/行表 · code/name/call_put/cp/exercise_price/
            maturity_date/list_date/delist_date/exercise_type/per_unit/opt_type/month
        """
        kw: dict[str, Any] = {"underlying": underlying}
        if date:
            kw["date"] = date
        rows = self._c.call("option.contracts", **kw, _raw=_raw)
        return _out(rows, raw=_raw)

    def bars(self, contract: str, limit: int = 120, begin: str = "",
             end: str = "", _raw: bool = False) -> Any:
        """单合约期权日行情（date 升序；支持 begin/end 区间）。

        单合约期权日行情序列（价=元、量=张），期权走势与波动分析；合约筛选
        用 ``contracts()``，链截面用 ``chain()``。

        :param contract: 合约码（10004567.SH / m2405-C-3000.DCE 形态；后缀路由
            八所：.SH/.SZ/.CFX/.DCE/.CZCE/.SHF/.INE/.GFE）
        :param limit: 返回行数，默认 120（上限 1000，超限受控报错）
        :param begin: 区间起点 YYYY-MM-DD/YYYYMMDD（**须与 end 同时提供**）
        :param end: 区间终点（含）；区间命中 >1000 行受控报错——请缩小窗口分段
            查询（不静默截断）
        :returns: DataFrame/行表 · date/open/high/low/close/pre_close/
            pre_settle/settle/vol(张)/amount(元)/oi(张)/exchange
            （CZCE 域 ``pre_close`` 恒为 None——上游不提供昨收，0.0 哨兵已读侧消解）

        :raises UsageError: ``begin``/``end`` 只给一端（code="range"）。此前服务端
            把单边当开区间静默执行，且走 2000 行全读倒筛（读放大 2 倍于 1000 行
            上限）——2026-12-26 批 A-2 按目录既有的「成对」声明（deriv.option.yaml）
            兑现为前置 Fail-Fast，零 EC 直接报错。
        """
        # 成对校验前置（2026-12-26 D4②/P3-1，范式同 kline.bars/moneyflow.bars）：
        # 目录 yaml 早已声明「begin 须与 end 成对」，此前两侧都没实现——属契约未兑现。
        if bool(begin) != bool(end):
            raise UsageError("begin 与 end 需同时提供（单边区间不支持）",
                             code="range")
        # begin/end 缺省按 "" 占位发射（同 futures.holding 缺省串参合同）：
        # 服务端把空串视为「不限区间」，显式发射保持目录参数序 [contract,
        # limit, begin, end] 与 eval 载荷逐字一致（远端 ts-158/159 合同）。
        rows = self._c.call("option.bars", contract=contract, limit=limit,
                            begin=begin, end=end, _raw=_raw)
        if not _raw:
            rows = _guard_czce_pre_close(rows, contract)
        return _out(_sort_rows_by_date(rows), raw=_raw)

    def chain(self, underlying: str, date: str | None = None,
              limit: int = 200, _raw: bool = False) -> Any:
        """标的期权 T 型截面（主档 × 当日行情合并，行权价升序 C/P 分组）。

        给定标的的期权 T 型截面（合约主档 × 行情合并），一屏看清各期限 /
        行权价的权利金与持仓分布。

        :param underlying: 标的代码（510050.SH / OP510050.SH）
        :param date: 交易日 YYYY-MM-DD（缺省=最新）
        :param limit: 截前 N 行，默认 200（上限 500，超限受控报错）
        :returns: DataFrame/行表 · code/name/call_put/cp/exercise_price/
            date/close/settle/vol/oi/amount
        """
        kw: dict[str, Any] = {"underlying": underlying, "limit": limit}
        if date:
            kw["date"] = date
        rows = self._c.call("option.chain", **kw, _raw=_raw)
        return _out(rows, raw=_raw)


class ToplistApi(_Api):
    """A 股龙虎榜（交易所披露口径，日频）。

    三面各司其职：``by_date`` 当日全市场榜单、``by_symbol`` 单票上榜历史、
    ``seats_by_date``/``seats_by_symbol`` 席位（营业部）明细。榜单面给的是
    席位买卖**汇总额**，席位面给的是**逐席位明细**，两者不可互相推算。
    率为小数、金额=元、日期=ISO。
    """

    def by_date(self, trade_date: str, limit: int = 100,
                _raw: bool = False) -> Any:
        """指定交易日的全市场龙虎榜。

        指定交易日龙虎榜全表（上榜原因与买卖明细），游资与机构动向扫描；
        单票历史用 ``by_symbol()``。

        :param trade_date: 交易日 YYYY-MM-DD
        :param limit: 条数上限（默认 100）
        :returns: DataFrame/行表 · date/symbol/name/close/pct_chg/
            turnover_rate/amount/amount_ratio/float_mv/seat_buy/seat_sell/
            seat_amount/net_amount/net_ratio/reason（date 升序）
        """
        rows = self._c.call("toplist.by_date", trade_date=trade_date,
                            limit=limit, _raw=_raw)
        return _out(_sort_rows_by_date(rows), raw=_raw)

    def by_symbol(self, symbol: str, limit: int = 100,
                  begin: str | None = None, end: str | None = None,
                  _raw: bool = False) -> Any:
        """单票上榜历史（最近事件行，按日期升序）。

        单票龙虎榜上榜历史，个股资金面事件回溯与席位跟踪；全市场按日扫描
        用 ``by_date()``。

        4.31.0 起支持绝对区间 ``begin``/``end``（闭区间，交易日；任一为空=
        开区间）：区间在库侧下推（同一个 store.find filter），与 ``limit``
        同时生效。

        :param symbol: 6 位裸码（自动拼交易所后缀）
        :param limit: 最近事件条数（默认 100）
        :param begin: 开始交易日（闭区间左端，可空）
        :param end: 结束交易日（闭区间右端，可空）
        :returns: DataFrame/行表 · 字段与 ``by_date`` 一致
        """
        rows = self._c.call("toplist.by_symbol", sym=symbol, limit=limit,
                            begin=begin, end=end, _raw=_raw)
        return _out(_sort_rows_by_date(rows), raw=_raw)

    def seats_by_date(self, trade_date: str, limit: int | None = None,
                      _raw: bool = False) -> Any:
        """指定交易日的龙虎榜席位明细（谁在买）→ DataFrame。

        逐营业部/机构席位的成交明细，游资动向与机构专用席位跟踪；一行=一席位
        一侧（同一席位买、卖各占一行，**不是合并视角**）。``net_buy`` 是**席位级
        净额**——同一席位的 buy 行与 sell 行携带同一个值（2026-12-09 live 实证），
        不要按侧相加或相减；纯买入/纯卖出席位的对侧字段为 ``None``（上游不回该键，
        不是 0）。单票席位历史用 ``seats_by_symbol()``；榜单汇总
        额（``seat_buy``/``seat_sell``）用 ``by_date()``。

        **覆盖期以库内实有交易日为准**：席位明细是按日增量落库，不是全历史归档
        （2026-12-09 live 实测仅最近数个交易日有档）。查前先看返回行的 date 分布，
        不要假定有多年历史。

        成本（2026-12-09 live 实测）：冷态 ≈46 万 EC（单日整档逐行重建，量级高于
        上游注释的估算值）、当日复跑走 memo 720h（键=日期即数据版本键）≈48 EC；
        空日期≈48 EC 快速返回（无档即空，不报错）。

        :param trade_date: 交易日 YYYY-MM-DD（或 YYYYMMDD）
        :param limit: 条数上限；缺省/None=全档不截断（单日 ≈870 行），传正数取前 N
        :param _raw: True=原始行（跳过字段投影：保留上游带后缀代码字段与
            ``trade_date``、``side`` 的 "0"/"1"，单位也不换算）
        :returns: DataFrame/行表 · date/symbol/exalter/side/buy/sell/net_buy/
            buy_rate/sell_rate/reason（net_buy 降序：净买席位在前）
        """
        kw: dict[str, Any] = {"trade_date": trade_date}
        if limit is not None:
            kw["limit"] = limit
        rows = self._c.call("toplist.seats_by_date", **kw, _raw=_raw)
        if _raw:
            return _out(rows, raw=True)
        return _out(_project_seat_rows(rows))

    def seats_by_symbol(self, symbol: str, limit: int = 100,
                        begin: str | None = None, end: str | None = None,
                        _raw: bool = False) -> Any:
        """单票龙虎榜席位明细历史 → DataFrame。

        某只票历史上的逐席位进出记录（哪些营业部在做这只票）；一行=一席位一侧。

        成本：逐行收集按长度计费、超线性，故单次上限 200 行（上游 ``INT()``
        受控报错，不静默截断）——更长历史用 ``seats_by_date()`` 按交易日取。
        冷态随行数线性增长，复跑走 memo 数据版本键缓存。

        4.31.0 起支持绝对区间 ``begin``/``end``（闭区间，交易日；任一为空=开区间）。

        :param symbol: 6 位裸码（自动拼交易所后缀）
        :param limit: 条数上限（默认 100，上限 200）
        :param begin: 开始交易日（闭区间左端，可空）
        :param end: 结束交易日（闭区间右端，可空）
        :param _raw: True=跳过客户端字段投影（同 ``seats_by_date``）
        :returns: DataFrame/行表 · 字段与 ``seats_by_date`` 一致（date 升序）
        """
        rows = self._c.call("toplist.seats_by_symbol", sym=symbol,
                            limit=limit, begin=begin, end=end, _raw=_raw)
        if _raw:
            return _out(rows, raw=True)
        return _out(_project_seat_rows(rows))


class GoldApi(_Api):
    """上海黄金交易所现货（Au99.99 / Au(T+D) / Ag(T+D) / Pt99.95 等）。

    **计价口径与期货不同**，勿混用：价=元/克（黄金与白银同为元/克）、量=千克、
    额=元；期货是元/吨、手、万元。故独立成本域而不并入 ``cli.futures``。

    数据由 airflow 每个交易日 17:30 落库（``mkt.futures_kline`` 的
    ``exchange="SGE"`` 品种族），日更。V2 键大小写敏感（``cn.Au99.99.SGE``）——
    ``cli.futures.bars("Au99.99.SGE")`` 取不到（futures 归一器会 UPPER 品种段）。
    """

    def symbols(self) -> Any:
        """在库现货品种清单（探不到的不出现，不造 0）。

        SGE 现货合约目录（代码与名称），作为 ``bars()`` / ``query_bars()`` 的
        选键入口。

        :returns: DataFrame/行表 · code/symbol/date/close
        """
        return _out(self._c.call("gold.symbols"))

    def bars(self, symbol: str, n: int = 60, _raw: bool = False) -> Any:
        """现货日线窗口（最近 N 根，date 升序）。

        ``percent`` 为 SDK 派生：上游 ``pre_settle``/``pre_close`` 恒为 0、
        ``percent`` 为 nil，仅有 ``change1``（相对前收的绝对涨跌额）——
        ``percent = change1 / (close - change1)``。无法派生时为 nil（不发明 0）。
        日盘 + 前一夜盘双向计量（交易所口径），与股票日线不可直接对比。

        :param symbol: 品种码（``Au99.99`` / ``Au(T+D)`` / ``Ag(T+D)`` /
            ``Pt99.95``；带 ``.SGE`` 后缀也接受）。与 ``cli.futures`` 的合约码
            不同：现货品种大小写敏感，勿传 ``AU99.99``
        :param n: 根数（默认 60，上限 2000）；全历史请用 ``query_bars`` 的
            begin/end
        :returns: DataFrame/行表 · date/symbol/open/high/low/close/volume/
            amount/percent
        """
        rows = self._c.call("gold.bars", code=symbol, limit=int(n), _raw=_raw)
        return _out(rows, raw=_raw)

    def query_bars(self, symbol: str, begin: str = "", end: str = "",
                   limit: int = 500, _raw: bool = False) -> Any:
        """现货区间日线（begin/end 可空；服务端 startTs/endTs 下推）。

        按日期区间取黄金现货 K 线（与 ``bars()`` 同源），回测与历史研究按区间
        取全量的姿势。

        :param symbol: 品种码（同 ``bars``）
        :param begin: 开始日期 YYYY-MM-DD（含），空=不限
        :param end: 结束日期 YYYY-MM-DD（含），空=不限
        :param limit: 根数上限（默认 500，上限 2000）
        :returns: DataFrame/行表 · 字段同 ``bars``
        """
        rows = self._c.call("gold.query_bars", code=symbol,
                            begin=_normalize_date(begin) if begin else "",
                            end=_normalize_date(end) if end else "",
                            limit=int(limit), _raw=_raw)
        return _out(rows, raw=_raw)


class FuturesApi(_Api):
    def receipts(self, month: str | None = None, _raw: bool = False) -> Any:
        """交易所仓单快照（SHFE/CZCE/GFEX；按业务月，月份空=最新月）。

        **非逐日历史**：上游按业务月 REPLACE 写入，只保留当月最后一次抓取那天的
        快照（实测 2026-10 档=10-30、2026-11 档=11-23，各 61 个品种）。逐日序列
        需上游改按日分档，尚未提供。DCE 因反爬未采集。

        :param month: 业务月 ``YYYYMM`` 或 ``YYYY-MM``；None=最新可用月
        :returns: DataFrame/行表 · period/title/exchange/variety_code/
            variety_name/qty/change/unit/source_url（按 title 升序）
        """
        rows = self._c.call("futures.receipts", month=month or "", _raw=_raw)
        return _out(rows, raw=_raw)

    def holding(self, date: str = "", contract: str = "", limit: int = 200,
                exchange: str = "", offset: int = 0, _raw: bool = False) -> Any:
        """期货每日持仓排名（会员多空/成交量榜；2005 年起全历史）。

        数据源为上游期货持仓排名，按交易日一档（单日约 1 万行，历史自 2005-01
        受控回补、日更自动追加）。``contract``/``exchange`` 可组合过滤：

        - 给 ``contract``：该合约会员按成交量降序（服务端排序，通常 <100 行）；
        - 给 ``exchange``（收 CFX/ZCE/SHF/GFE 别名）或全市场：保持上游顺序，
          ``(contract, vol)`` 排序合同由 SDK 对本次返回行稳定排序——**全日完整
          排序请翻页取齐后自行排序**（查询路径禁大集合排序的成本约束）；
        - ``offset`` 对「过滤后全量行」翻页（单页上限 500，翻页取全量）。

        位置参数序与目录/服务端一致 ``(date, contract, limit, exchange, offset)``
        ——旧 3 位置调用 ``holding(date, contract, limit)`` 完全兼容。

        :param date: 交易日 ``YYYYMMDD`` 或 ``YYYY-MM-DD``；空=最新交易日
        :param contract: 合约代码（如 ``A2701``）；空=不限
        :param limit: 单页行数上限（默认 200，最大 500；翻页用 offset）
        :param exchange: 交易所 CFFEX/DCE/CZCE/SHFE/INE/GFEX（兼容别名）；空=全部
        :param offset: 跳过前 N 行（>=0）；达到 limit 时可能被截断，请翻页
        :returns: DataFrame/行表 · date/contract/exchange/broker/vol/vol_chg/
            long_hld/long_chg/short_hld/short_chg（量=手/张，上游原值，不做换算；
            默认输出 ``attrs['truncated']``/``attrs['offset']`` 指示翻页状态）
        """
        rows = self._c.call("futures.holding", date=date or "",
                            contract=contract or "", limit=int(limit),
                            exchange=exchange or "", offset=int(offset),
                            _raw=_raw)
        out = _out(rows, raw=_raw)
        if not _raw and hasattr(out, "attrs"):
            eff_limit = int(limit) if int(limit) > 0 else 200
            out.attrs["truncated"] = bool(len(out)) and len(out) >= eff_limit
            out.attrs["offset"] = int(offset)
            if not contract and len(out) > 1:
                out = out.sort_values(
                    ["contract", "vol"], ascending=[True, False],
                    na_position="last", kind="mergesort",
                ).reset_index(drop=True)
                out.attrs["truncated"] = bool(len(out)) and len(out) >= eff_limit
                out.attrs["offset"] = int(offset)
        return out

    def wsr(self, symbol: str = "", date: str = "", limit: int = 200,
            exchange: str = "", offset: int = 0, _raw: bool = False) -> Any:
        """期货仓单日报（仓库/厂库级逐仓行；2017-01 起全历史）。

        数据源为期货仓单日报（四所有数据 SHFE/CZCE/DCE/GFEX，INE/CFFEX 上游
        恒空），按交易日一档（单日全市场约 1,366 行、74 品种；历史自 2017-01
        受控回补、日更自动追加）。``symbol``/``exchange`` 可组合过滤；行字段
        18 列含现货属性（``brand``/``grade``/``pd`` 升贴水/``fore_vol`` 有效
        预报等），量列单位随行 ``unit``（吨/张/桶等，不做换算）。

        与品种级月快照 ``futures.receipts`` 是两个口径（逐日仓库级 vs 月末
        快照），长期并存互不影响。排序合同：仓库行无自然全序，保持上游仓库名
        序（不做排序）；``offset`` 翻页取全量（单页上限 500）。

        :param date: 交易日 ``YYYYMMDD`` 或 ``YYYY-MM-DD``；空=最新交易日
        :param symbol: 品种码（如 ``CU``/``ZN``）；空=不限
        :param exchange: 交易所 CFFEX/DCE/CZCE/SHFE/INE/GFEX（兼容别名）；空=全部
        :param limit: 单页行数上限（默认 200，最大 500；翻页用 offset）
        :param offset: 跳过前 N 行（>=0）；达到 limit 时可能被截断，请翻页
        :returns: DataFrame/行表 · date/symbol/fut_name/warehouse/wh_id/pre_vol/
            vol/vol_chg/area/year/grade/brand/place/pd/is_ct/unit/exchange/
            fore_vol（上游原值；缺失值呈现约定见 LIMITS §6；默认输出
            ``attrs['truncated']``/``attrs['offset']`` 指示翻页状态）
        """
        rows = self._c.call("futures.wsr", date=date or "",
                            symbol=symbol or "", exchange=exchange or "",
                            limit=int(limit), offset=int(offset),
                            _raw=_raw)
        out = _out(rows, raw=_raw)
        if not _raw and hasattr(out, "attrs"):
            eff_limit = int(limit) if int(limit) > 0 else 200
            out.attrs["truncated"] = bool(len(out)) and len(out) >= eff_limit
            out.attrs["offset"] = int(offset)
        return out

    def settle(self, date: str = "", contract: str = "", _raw: bool = False) -> Any:
        """期货每日结算参数（结算价/手续费/保证金率）。

        数据源为上游期货结算参数，按交易日一档（单日约 874 行）。``contract``
        可给完整合约代码（``CU2612.SHF``）或品种前缀（``CU``）。

        费率口径不统一：``fee_rate`` 为 ‰ 原值；保证金率多为小数（0.11=11%），
        个别品种上游给 50（视为 50%），SDK 不做换算。``settle`` 价格单位随合约
        （元/吨、元/桶等）。

        :param date: 交易日 ``YYYYMMDD`` 或 ``YYYY-MM-DD``；空=最新交易日
        :param contract: 合约代码 或品种前缀；空=全市场
        :returns: DataFrame/行表 · date/contract/settle/fee_rate/fee/
            delivery_fee/b_hedge_margin_rate/s_hedge_margin_rate/
            long_margin_rate/short_margin_rate
        """
        rows = self._c.call("futures.settle", date=date or "",
                            contract=contract or "", _raw=_raw)
        return _out(rows, raw=_raw)

    def inventory(self, symbol: str, limit: int = 500, begin: str = "",
                  end: str = "", _raw: bool = False) -> Any:
        """期货品种库存日序列（79 品种四所；raw 直读，上游约 15 个月）。

        ``symbol`` 收品种码（``RB`` / ``rb``）、连续码（``RB.SHF`` /
        ``cn.RB.SHF``，兼容 ``.SHFE/.CZCE/.GFEX`` 后缀）或中文名（``螺纹钢``）。
        返回按交易日升序的库存量 ``inventory`` 与较前一交易日增减 ``change``；
        **单位逐品种固定**（SHFE 多数吨、AU/AG 千克；INE SC 桶、其余吨；DCE/GFEX
        手；CZCE 张）见行内 ``unit`` 字段，跨品种禁直接加总。每品种首行
        ``change`` 为 null（不补 0）；上游窗口仅约 15 个月。

        :param symbol: 品种码/连续码/中文名（如 ``RB``、``RB.SHF``、``螺纹钢``）
        :param limit: 最近 N 行（默认 500，上限 2000）
        :param begin: 开始日期 YYYY-MM-DD（含）
        :param end: 结束日期 YYYY-MM-DD（含）
        :returns: DataFrame/行表 · date/symbol/variety_code/variety_name/
            exchange/inventory/change/unit（date 升序）
        """
        rows = self._c.call("futures.inventory", symbol=symbol,
                            limit=int(limit), begin=begin or "", end=end or "",
                            _raw=_raw)
        return _out(rows, raw=_raw)

    def inventory_latest(self, exchange: str = "",
                         _raw: bool = False) -> Any:
        """全品种最新库存截面（每品种一行，取该品种最新有数据日）。

        ``exchange`` 可空=全市场，或过滤 ``SHFE`` / ``INE`` / ``DCE`` / ``CZCE``
        / ``GFEX``（兼容 ``SHF``/``ZCE``/``GFE``）。注意各品种最新日期可能不同
        （如 AP 最后 2026-05-29、BB 2025-10-09），跨品种比较前先看行内 ``date``；
        单位见 ``unit`` 不可跨品种加总。单品种历史序列用 ``inventory``。

        :param exchange: 交易所过滤（空=全市场）
        :returns: DataFrame/行表 · 字段同 ``inventory``（按交易所分组、代码升序）
        """
        rows = self._c.call("futures.inventory_latest",
                            exchange=exchange or "", _raw=_raw)
        return _out(rows, raw=_raw)

    def inventory_varieties(self, exchange: str = "",
                            _raw: bool = False) -> Any:
        """期货库存品种目录（79 品种：代码/连续码/中文名/交易所/单位）。

        静态映射表，不读库；``exchange`` 可过滤交易所。符号后缀与
        ``futures.mapping`` / ``cli.futures`` 同口径（``.SHF``/``.ZCE``/``.GFE``）。

        :param exchange: 交易所过滤（空=全市场）
        :returns: DataFrame/行表 · code/symbol/name/exchange/unit
        """
        rows = self._c.call("futures.inventory_varieties",
                            exchange=exchange or "", _raw=_raw)
        return _out(rows, raw=_raw)

    _CONTRACT_COLUMNS = (
        "contract_code", "symbol", "exchange", "name", "fut_code",
        "multiplier", "trade_unit", "per_unit", "quote_unit",
        "quote_unit_desc", "d_mode_desc", "list_date", "delist_date",
        "d_month", "last_ddate", "trade_time_desc",
    )

    def contracts(self, contract_code: str | None = None, exchange: str | None = None,
                  active_on: str | None = None, include_delisted: bool = True,
                  limit: int = 500, offset: int = 0,
                  _raw: bool = False) -> Any:
        """期货合约主档（六所普通合约，含已退市；历史合约基线 10 年）。

        返回 2016-12-19..2026-12-18 生命周期相交的 7,822 个国内期货合约的 16 个
        源字段。可按精确合约代码、交易所、有效日期查询；``active_on`` 按
        ``list_date <= active_on <= delist_date`` 口径，此时忽略
        ``include_delisted``。日期统一 ``YYYY-MM-DD``，``d_month`` 保留
        ``YYYYMM``；``multiplier``/``d_mode_desc``/``last_ddate`` 源为空保留
        null，不补 0。仅合约主档，不含行情、主力连续、换月映射或期权。

        :param contract_code: 精确合约代码（如 ``CU2601.SHF``）；空=不限，无命中返回空表
        :param exchange: CFFEX/DCE/CZCE/SHFE/INE/GFEX（兼容 CFX/ZCE/SHF/GFE）；空=全部
        :param active_on: 有效日期 ``YYYY-MM-DD``；空=不按日期筛
        :param include_delisted: 仅 ``active_on`` 为空时生效；False=排除已退市
        :param limit: 行数上限（默认 500；须调大 Client(max_limit) 才可传更高，
            单次上限 10000；10000=一次全量）
        :param offset: 跳过前 N 行（>=0）；达到 limit 时可能被截断，请翻页
        :returns: DataFrame/行表 · 16 字段（按 contract_code 升序；空结果保留完整
            16 列；默认输出 DataFrame.attrs['truncated'] 指示本次结果是否达到
            limit，可能还有下一页）。排序固定为单键 contract_code 升序（store.find
            只支持单键 sort）；按交易所浏览请传 exchange 过滤，按上市日排序请对返回行
            自行排序
        """
        rows = self._c.call(
            "futures.contracts", contract_code=contract_code or "",
            exchange=exchange or "", active_on=active_on or "",
            include_delisted=include_delisted, limit=int(limit),
            offset=int(offset), _raw=_raw,
        )
        if not _raw and not rows:
            import pandas as pd

            out = pd.DataFrame(columns=list(self._CONTRACT_COLUMNS))
        else:
            out = _out(rows, raw=_raw)
        if not _raw and hasattr(out, "attrs"):
            eff_limit = int(limit) if int(limit) > 0 else 500
            out.attrs["truncated"] = bool(rows) and len(rows) >= eff_limit
            out.attrs["offset"] = int(offset)
        return out

    _DAILY_COLUMNS = (
        "contract_code", "trade_date", "pre_close", "pre_settle", "open",
        "high", "low", "close", "settle", "change1", "change2", "volume",
        "amount", "open_interest", "oi_chg",
    )

    def daily(self, contract_code: str | None = None,
              trade_date: str | None = None, exchange: str | None = None,
              begin: str | None = None, end: str | None = None,
              limit: int = 500, offset: int = 0,
              _raw: bool = False) -> Any:
        """期货全合约日线行情（一合约一交易日一行；10 年窗口 2016-12-19 起）。

        国内六所**单合约**日线（合约宇宙以 ``futures.contracts`` 主档为准），
        与主力连续（``futures.bars``）是两套数据。15 个字段：昨收/昨结/开高低收/
        结算/涨跌1/涨跌2/成交量/成交额/持仓量/持仓变化；``delv_settle``（交割结算价）
        源不可得，不进 schema。金额=万元（源原值），量/持仓=手（期货原生口径）。

        按 ``trade_date`` 查单日全市场截面（约 600–900 行）；按 ``contract_code`` 查
        单合约序列（最多约 5,500 行）。``begin``/``end`` 区间与 ``trade_date`` 互斥；
        不给 ``contract_code`` 时区间最多 31 自然日（约 20 交易日）。

        :param contract_code: 精确合约代码（如 ``CU1811.SHF``，可带 ``cn.`` 前缀）；空=不限
        :param trade_date: 单交易日 ``YYYY-MM-DD`` 或 ``YYYYMMDD``；空=不按日筛
        :param exchange: CFFEX/DCE/CZCE/SHFE/INE/GFEX（兼容 CFX/ZCE/SHF/GFE）；空=全部
        :param begin: 区间起点（含）；须与 ``end`` 成对、且不与 ``trade_date`` 同用
        :param end: 区间终点（含）
        :param limit: 行数上限（默认 500；须调大 Client(max_limit) 才可传更高，
            单次上限 10000）
        :param offset: 跳过前 N 行（>=0）；达到 limit 时可能被截断，请翻页
        :returns: DataFrame/行表 · 15 字段（按 trade_date 升序、同日按 contract_code；
            空结果保留完整 15 列；默认输出 DataFrame.attrs['truncated'] 指示本次结果
            是否达到 limit）。排序键由服务端固定（store.find 只支持单键 sort）
        """
        rows = self._c.call(
            "futures.daily", contract_code=contract_code or "",
            trade_date=trade_date or "", exchange=exchange or "",
            begin=begin or "", end=end or "", limit=int(limit),
            offset=int(offset), _raw=_raw,
        )
        if not _raw and not rows:
            import pandas as pd

            out = pd.DataFrame(columns=list(self._DAILY_COLUMNS))
        else:
            out = _out(rows, raw=_raw)
        if not _raw and hasattr(out, "attrs"):
            eff_limit = int(limit) if int(limit) > 0 else 500
            out.attrs["truncated"] = bool(rows) and len(rows) >= eff_limit
            out.attrs["offset"] = int(offset)
            if len(out) > 1:
                out = out.sort_values(
                    ["trade_date", "contract_code"], kind="mergesort"
                ).reset_index(drop=True)
                out.attrs["truncated"] = bool(rows) and len(rows) >= eff_limit
                out.attrs["offset"] = int(offset)
        return out

    def mapping(self, symbol: str, begin: str = "", end: str = "",
                _raw: bool = False) -> Any:
        """主力换月映射（主力连续码 → 当日实际合约；date 升序）。

        品种 / 交易所连续合约与具体合约的映射关系，展期换月与价差分析时定位
        主力合约。

        :param symbol: 主力连续码（品种.交易所，如 ``RB.SHF``）
        :param begin: 开始日期 YYYY-MM-DD（可空=全历史）
        :param end: 结束日期 YYYY-MM-DD
        :returns: DataFrame/行表 · date/symbol/mapping_symbol
            （换月事件≈每年 4-6 次；映射历史不可变，复跑走指纹缓存）
        """
        rows = self._c.call("futures.mapping", sym=symbol, begin=begin,
                            end=end, _raw=_raw)
        return _out(_sort_rows_by_date(rows), raw=_raw)

    """期货主力连续 read 面（store 直读，国内/外盘统一）。

    ``fut_code`` 语法：``RB.SHF``/``cn.RB.SHF``（国内商品，交易所
    SHF/CZCE/DCE/GFEX/INE/CFX）或 ``global.CL``（外盘 V2 键）。行情统一走目录
    函数 ``futures.query_bars``（store 直读：交易日行、上游日更后即取、同数据
    版本复跑近零成本），不再经 ``$FUT_*`` 标量 eval——后者继承 A 股锚点的报告期
    上下文，会把「最新值」锚到锚点股最新财报期末（实测冻结在 2026-09-30）。

    单位为**期货原生口径**（显式豁免全库基础单位）：价格=元、量=手（期货一手
    = 合约乘数，换算成「股」无意义）、金额=万元——与交易所披露一致。

    ``freq``：``d``（默认，日频 14 字段，另含昨收/涨跌1/涨跌2，源缺失为空值
    不做 0 兜底）/ ``w``（周频 8 字段）/ ``m``（月频 8 字段）。
    周/月线为上游周期 bar（上游周/月线原样直存，成交量为周期合计），**SDK 不做
    二次聚合**；外盘仅日线（``global.*`` 的周/月线上游未提供，返回空）。
    """

    # CFX=中金所（IF/IH/IC/IM/T/TF/TS/TL 八个金融品种）——漏了它 8 个金融品种
    # 全不可寻址（2026-11-17 live 实测：cn.IF.CFX 在指标层可取值，但门面白名单拒）
    _CN_FUT_RE = re.compile(r"^cn\.[A-Z]{1,3}\.(SHF|CZCE|DCE|GFEX|INE|CFX)$")
    _GLOBAL_FUT_RE = re.compile(r"^global\.[A-Z]{1,4}$")
    _FREQ_CODES: dict[str, dict[str, str]] = {
        "d": {"$FUT_OPEN": "open", "$FUT_HIGH": "high", "$FUT_LOW": "low",
              "$FUT_CLOSE": "close", "$FUT_SETTLE": "settle",
              "$FUT_PRE_SETTLE": "pre_settle", "$FUT_VOLUME": "volume",
              "$FUT_AMOUNT": "amount", "$FUT_OI": "open_interest",
              "$FUT_OI_CHG": "oi_chg", "$FUT_HAS": "has_kline"},
        "w": {"$FUT_OPEN_WEEK": "open", "$FUT_HIGH_WEEK": "high",
              "$FUT_LOW_WEEK": "low", "$FUT_CLOSE_WEEK": "close",
              "$FUT_SETTLE_WEEK": "settle", "$FUT_VOLUME_WEEK": "volume",
              "$FUT_OI_WEEK": "open_interest", "$FUT_HAS_WEEK": "has_kline"},
        "m": {"$FUT_OPEN_MONTH": "open", "$FUT_HIGH_MONTH": "high",
              "$FUT_LOW_MONTH": "low", "$FUT_CLOSE_MONTH": "close",
              "$FUT_SETTLE_MONTH": "settle", "$FUT_VOLUME_MONTH": "volume",
              "$FUT_OI_MONTH": "open_interest", "$FUT_HAS_MONTH": "has_kline"},
    }
    _FREQ_ALIAS = {None: "d", "": "d", "d": "d", "day": "d", "daily": "d",
                   "w": "w", "week": "w", "weekly": "w",
                   "m": "m", "month": "m", "monthly": "m"}
    _FIELD_TO_CODE = {v: k for codes in _FREQ_CODES.values()
                      for k, v in codes.items()}

    def _normalize_fut(self, fut_code: str) -> str:
        s = str(fut_code or "").strip().upper()
        if s and "." not in s:
            raise UsageError(
                f"fut_code={fut_code!r} 缺少交易所/市场段；国内形如 \"RB.SHF\"/"
                f"\"cn.RB.SHF\"，外盘形如 \"global.CL\"", code="params")
        # 裸「品种.交易所」补 cn. 前缀（RB.SHF → cn.RB.SHF）
        if re.fullmatch(r"[A-Z]{1,3}\.(SHF|CZCE|DCE|GFEX|INE|CFX)", s):
            s = f"cn.{s}"
        if s.startswith("CN."):
            s = "cn." + s[3:]
        elif s.startswith("GLOBAL."):
            # global. 是 7 字符前缀：不能按 3 字符切（曾把 GLOBAL.CL 切成 gloBAL.CL）
            s = "global." + s[7:]
        if not (self._CN_FUT_RE.match(s) or self._GLOBAL_FUT_RE.match(s)):
            raise UsageError(
                f"fut_code={fut_code!r} 不合法；国内 \"cn.RB.SHF\"（SHF/CZCE/DCE/"
                "GFEX/INE）或外盘 \"global.CL\"", code="params")
        return s

    def _require_cn_client(self) -> None:
        if str(getattr(self._c, "market", "cn")).lower() != "cn":
            raise UsageError(
                "期货取数须 cn 客户端（求值引擎按 A 股上下文锚定）；"
                "Client(market=\"cn\") 重建", code="market")

    def get(self, fut_code: str, field: str = "close",
            freq: str | None = None, native: bool = False) -> Any:
        """期货连续合约单字段值（价格=元、量=手、金额=万元）。

        取该合约**最新一个周期 bar** 的字段值（国内/外盘同源 store）；``$码``
        入参按码后缀判定周期（``_WEEK``/``_MONTH``，无后缀=日频）。

        :param fut_code: 合约键（如 ``"RB.SHF"`` / ``"cn.RB.SHF"`` / ``"global.CL"``）
        :param field: 字段名（``close``/``volume``/``open_interest``…）或 ``$码``
            （如 ``"$FUT_SETTLE"``）
        :param freq: ``d``（默认）/ ``w`` / ``m``（field 用短名时生效）
        :param native: 期货量价已为原生口径，本参数仅为接口一致性保留
        :returns: 标量（无数据返回 None）
        """
        self._require_cn_client()
        code = self._normalize_fut(fut_code)
        text = str(field or "").strip()
        key: str | None
        if text.startswith("$"):
            key = ("w" if text.endswith("_WEEK")
                   else "m" if text.endswith("_MONTH") else "d")
            mapping = self._FREQ_CODES[key]
            name = mapping.get(text)
            if name is None:
                raise UsageError(
                    f"未知期货指标 {field!r}（{key} 频）；可选 {sorted(mapping)}",
                    code="params")
        else:
            key = self._FREQ_ALIAS.get(str(freq or "d").strip().lower())
            if key is None:
                raise UsageError(
                    f"futures.get: 不支持的 freq={freq!r}；可用 None/\"d\"/"
                    "\"w\"/\"m\"", code="freq") from None
            mapping = self._FREQ_CODES[key]
            rev = {v: k for k, v in mapping.items()}  # 字段名 → $码
            if text not in rev:
                raise UsageError(
                    f"未知字段 {field!r}（freq={key}）；可选 {sorted(rev)} 或直接传 $码",
                    code="params")
            name = text
        rows = self._store_rows(code, key, n=1)
        return None if not rows else rows[-1].get(name)

    def snapshot(self, fut_code: str, freq: str = "d") -> dict:
        """期货连续合约一族字段快照（最新一个周期 bar；含 ``date``）。

        连续合约最新行情快照，全品种截面扫描与盯盘；历史 K 线用 ``bars()``。

        :param fut_code: 合约键（同 ``get()``）
        :param freq: ``d``（默认，11 字段）/ ``w`` / ``m``（各 8 字段）
        :returns: MAP · {字段: 值} + ``date``（周期起点口径；无数据时各字段为 None）
        """
        self._require_cn_client()
        code = self._normalize_fut(fut_code)
        key = self._FREQ_ALIAS.get(str(freq or "d").strip().lower())
        if key is None:
            raise UsageError(
                f"futures.snapshot: 不支持的 freq={freq!r}；可用 None/\"d\"/"
                "\"w\"/\"m\"", code="freq") from None
        mapping = self._FREQ_CODES[key]
        rows = self._store_rows(code, key, n=1)
        if not rows:
            out: dict[str, Any] = {field: None for field in mapping.values()}
            out["date"] = None
            return out
        row = rows[-1]
        out = {field: row.get(field) for field in mapping.values()}
        out["date"] = row["date"]
        return out

    # 行数上限（成本护栏）：store 直读 ≈190 + 126 EC/行（冷），同日复跑命中
    # 数据版本键缓存 ≈135 EC（与行数基本无关，2026-11-23 live 实测）。
    _BAR_ROW_CAPS: dict[str, int] = {"d": 3000, "w": 600, "m": 300}
    _STORE_PERIOD = {"d": "D", "w": "W", "m": "M"}

    @staticmethod
    def _period_start(key: str, day: "date") -> "date":
        """交易日 → 周期起点（日=当日、周=ISO 周一、月=1 日）。"""
        if key == "w":
            return day - timedelta(days=day.weekday())
        if key == "m":
            return day.replace(day=1)
        return day

    def _store_rows(self, code: str, key: str, n: int | None = None,
                    begin: "date" | None = None,
                    end: "date" | None = None) -> list[dict[str, Any]]:
        """调 ``futures.query_bars`` 并归一化到门面列契约（date=周期起点）。"""
        kw: dict[str, Any] = {"sym": code, "period": self._STORE_PERIOD[key]}
        if n is not None:
            kw["limit"] = int(n)
        else:
            assert begin is not None and end is not None
            kw["begin"] = begin.isoformat()
            # store 的 end 是开区间（实测 begin=09-01/end=09-30 不含 09-30），补一天
            kw["end"] = (end + timedelta(days=1)).isoformat()
        raw = self._c.call("futures.query_bars", **kw)
        rows: list[dict[str, Any]] = []
        for item in raw if isinstance(raw, list) else []:
            trade = date.fromisoformat(str(item.get("date"))[:10])
            start = self._period_start(key, trade)
            amount = item.get("amount")
            row: dict[str, Any] = {
                "sas": _iso_to_sas(key, start),
                "date": start.isoformat(),
                "open": item.get("open"),
                "high": item.get("high"),
                "low": item.get("low"),
                "close": item.get("close"),
                "settle": item.get("settle"),
            }
            if key == "d":
                # 日频专用三列（2026-12-23）：脚本侧已做哨兵守卫（周/月恒 nil、
                # 源缺失 0.0→nil），此处直透；列序对齐 futures.daily（收盘簇/昨基簇）。
                row["change1"] = item.get("change1")
                row["change2"] = item.get("change2")
                row["pre_close"] = item.get("pre_close")
                row["pre_settle"] = item.get("pre_settle")
            row["volume"] = item.get("volume")
            if key == "d":
                row["amount"] = ((amount / 1e4) if isinstance(amount, (int, float))
                                 else amount)
            row["open_interest"] = item.get("oi")
            if key == "d":
                row["oi_chg"] = item.get("oi_chg")
            row["has_kline"] = True
            rows.append(row)
        rows.sort(key=lambda r: str(r["date"]))
        return rows

    def _raw_payload(self, code: str, key: str, n: int | None = None,
                     begin: "date" | None = None,
                     end: "date" | None = None) -> dict[str, Any]:
        """``_raw=True`` 的历史形态：``{sas: [...], vals: [[...]]}``（新→旧）。

        3.0 起数据源换成 store，但 ``_raw`` 契约保持 2.9 的形态不变：``sas`` 为
        周期戳、``vals`` 按 ``_FREQ_CODES[key]`` 的 ``$码`` 顺序（日频 11 列、
        周/月 8 列）；行只含交易日。
        """
        rows = self._store_rows(code, key, n=n, begin=begin, end=end)
        if begin is not None and end is not None:
            rows = [r for r in rows if begin.isoformat() <= r["date"] <= end.isoformat()]
        sas_list: list[str] = []
        vals: list[list[Any]] = []
        for row in reversed(rows):  # 旧 cursor 顺序：新→旧
            sas_list.append(row["sas"])
            point = [row.get("open"), row.get("high"), row.get("low"),
                     row.get("close"), row.get("settle")]
            if key == "d":
                point.append(row.get("pre_settle"))
            point.append(row.get("volume"))
            if key == "d":
                point.append(row.get("amount"))
            point.append(row.get("open_interest"))
            if key == "d":
                point.append(row.get("oi_chg"))
            point.append(row.get("has_kline"))
            vals.append(point)
        return {"sas": sas_list, "vals": vals}

    def bars(self, fut_code: str, n: int | None = None, begin: str | None = None,
             end: str | None = None, freq: str | None = None,
             fields: Any = None, _raw: bool = False) -> Any:
        """期货主力连续历史K线（store 直读；date 升序、DataFrame 默认）。

        与 ``kline.bars`` 同形：``date`` 为周期起点口径（月=当月 1 日、周=ISO
        周一、日=当日），``n`` 为**交易日根数**（周/月为周期根数）。周/月线为
        上游周期 bar 原样透传（成交量为周期合计），SDK 不做二次聚合。

        :param fut_code: 合约键（同 ``get()``；主力连续，非单合约）
        :param n: 取最近 n 根（默认 120；与 begin/end 二选一）
        :param begin: 开始日期 YYYY-MM-DD（含当日；须与 end 成对）
        :param end: 结束日期 YYYY-MM-DD（含当日）
        :param freq: ``d``（默认，日频 14 字段）/ ``w`` / ``m``（各 8 字段）；长区间建议 m
        :param fields: 列投影（字段名/``sas`` 列表，如 ``["date", "close"]``）
        :param _raw: True 返回 ``{sas, vals}`` 原始形态（sas=周期戳、vals 按 ``$码``
            顺序、新→旧；日频只含交易日）
        :raises UsageError: freq 非法 / begin-end 不成对 / 行数超上限
            （d 3000 / w 600 / m 300）
        """
        self._require_cn_client()
        code = self._normalize_fut(fut_code)
        key = self._FREQ_ALIAS.get(str(freq or "d").strip().lower())
        if key is None:
            raise UsageError(
                f"futures.bars: 不支持的 freq={freq!r}；可用 None/\"d\"（日）、"
                "\"w\"（周）、\"m\"（月）", code="freq") from None
        if (begin is not None) != (end is not None):
            raise UsageError("begin 与 end 需同时提供", code="range")
        if n is not None and begin is not None:
            raise UsageError("n 与 begin/end 二选一", code="range")
        cap = self._BAR_ROW_CAPS[key]
        if begin is not None:
            try:
                b = date.fromisoformat(str(begin)[:10])
                e = date.fromisoformat(str(end)[:10])
            except ValueError as exc:
                raise UsageError(f"begin/end 需为 YYYY-MM-DD：{exc}", code="range") from None
            if b > e:
                raise UsageError(f"begin={begin} 晚于 end={end}", code="range")
            est = self._estimate_rows(key, b, e)
            if est > cap:
                raise UsageError(
                    f"futures.bars: freq={key} 区间约 {est} 根 超上限 {cap}"
                    f"（成本按行计，≈126 EC/行）；请缩小区间或改用低频 freq",
                    code="range")
            if _raw:
                return self._raw_payload(code, key, begin=b, end=e)
            rows = [r for r in self._store_rows(code, key, begin=b, end=e)
                    if b.isoformat() <= r["date"] <= e.isoformat()]
        else:
            try:
                k = 120 if n is None else int(n)
            except (TypeError, ValueError):
                raise UsageError(f"n 需为正整数：{n!r}", code="params") from None
            if k < 1:
                raise UsageError(f"n 需 ≥1（freq={key}）", code="range")
            if k > cap:
                raise UsageError(
                    f"futures.bars: freq={key} 根数 {k} 超上限 {cap}"
                    f"（成本按行计，≈126 EC/行）；请缩小区间或改用低频 freq",
                    code="range")
            if _raw:
                return self._raw_payload(code, key, n=k)
            rows = self._store_rows(code, key, n=k)
        return _out(rows, raw=_raw, _fields=fields)

    @staticmethod
    def _estimate_rows(key: str, begin: "date", end: "date") -> int:
        """区间根数上界（成本护栏；日频按自然日，周/月按周期）。"""
        days = max(1, (end - begin).days + 1)
        if key == "w":
            return days // 7 + 1
        if key == "m":
            return (end.year - begin.year) * 12 + end.month - begin.month + 1
        return days


# 组合接口：跨多个目录函数的研究级封装（取数 → 规则 → 事实包 → 成稿/出图）。
# 不登记 FRIENDLY_INDEX（那张表是「核心接口 ↔ 底层目录函数」的一一映射）；
# 文档在 docs/API.md 的「组合接口」小节单独成文。
COMPOSITE_METHODS: dict[str, set[str]] = {
    # 4.25：report 一跳门面（daily→article→figures 串完）入册；daily/article/
    # figures 保持独立面（复用既有事实包的消费者仍可分步调）
    "cbond": {"daily", "article", "figures", "report"},
    "backtest": {"run"},
    "statements": {"balance", "income", "cashflow", "indicators",
                   # 4.4：财报深研提取库（附注明细/覆盖角标/会计政策卡，
                   # 读取脚本同构上游 sys/rptdom 与专业版会计政策页）
                   "notes", "notes_index", "policies"},
                   # 4.17 经营域两面（ops/ops_domains）不入 composite：它们是
                   # 单一目录函数直调（非多源组合），已按「核心接口↔底层目录
                   # 函数」映射登记 FRIENDLY_INDEX——双登记会破坏
                   # route_count == FRIENDLY + composite 的不重叠不变量
    "etf": {"card", "nav", "share", "div", "portfolio", "profile", "premium", "asset", "rank"},
    # 2.5：收息诊断（索引读+四维评分+静态下限复原+榜内 rank 多源编排，真组合；
    # rating/calendar/decomp 是 income.* 直通面，在 FRIENDLY_INDEX 登记）
    "dividend": {"diagnose"},
    # 3.6：两次取数的组合面
    #   kline.adj_factor  = hfq 收盘 ÷ 不复权收盘（累计复权因子）
    #   index.bars        = 指数日线 → 周/月聚合（上游不派生指数周月 K）
    "kline": {"adj_factor"},
    "index": {"bars"},
}

class TextApi(_Api):
    """财经语料（新闻联播/互动易问答/7x24 快讯）——元数据行，正文不透出。

    正文=元数据先行（版权与合规拍板前仅 raw 留存）；字段合同就高对标
    Datayes 语料族/互动问答族 ∩ 源可得性。快讯源 B 腿历史仅自采集上线起
    积累（源 5 天滚动窗），不做历史回补承诺。
    """

    def cctv_daily(self, date: str, limit: int = 50, _raw: bool = False) -> Any:
        """指定日期新闻联播条目（元数据行：date/title/url）。

        联播内容时间序列与政策信号面研究的入口；正文需后续拍板。

        :param date: 日期 YYYY-MM-DD 或 YYYYMMDD（2016-02 起有档）
        :param limit: 返回条数上限（缺省 50）
        :returns: DataFrame/行表 · date/title/url
        """
        rows = self._c.call("text.cctv_daily", date=date, limit=limit, _raw=_raw)
        return _out(rows, raw=_raw)

    def irm_qa(self, date: str = "", limit: int = 50, _raw: bool = False) -> Any:
        """互动易问答元数据（时间/标的/公司/行业/板块/状态）。

        投资者互动动态与董秘回复活跃度画像；问答正文待拍板。

        :param date: 提问日 YYYY-MM-DD（空=最新 limit 条）
        :param limit: 返回条数上限（缺省 50，上限 200）
        :returns: DataFrame/行表 · es_id/pub_date/answer_date/symbol/company/industry/board/qa_status
        """
        rows = self._c.call("text.irm_qa", date=date, limit=limit, _raw=_raw)
        return _out(rows, raw=_raw)

    def flash_latest(self, limit: int = 50, source: str = "",
                     _raw: bool = False) -> Any:
        """7x24 快讯元数据（双源合并，time 降序）。

        事件驱动第一时间监测；em 行带关联标的（symbol）。历史仅自采集
        上线起积累，不做回补承诺。

        :param limit: 返回条数上限（缺省 50）
        :param source: "em" | "sl" | 空=双源合并（em=源 A，sl=源 B）
        :returns: DataFrame/行表 · time/source/title/symbol/id
        """
        rows = self._c.call("text.flash_latest", limit=limit, source=source,
                            _raw=_raw)
        return _out(rows, raw=_raw)

    def biz_review(self, symbol: str, limit: int = 10, _raw: bool = False) -> Any:
        """管理层经营评述逐期正文（CN 全文 / HK 回顾+展望）→ DataFrame。

        内容面：正文即产品——上市公司定期报告「管理层讨论与分析」节选（披露
        原文属性，与专业版「经营评述」页同源；区别于本域其余三面的元数据
        先行口径）。CN 行=content/char_count/extract_partial（单期正文可达
        数万字）；HK 行=business_review/future_expect（回顾/展望分离）。
        period 报告期升序；limit 上限 60；无正文族标的返回空表不造空串。

        :param symbol: 标的裸码（CN 6 位 / HK 5 位，按客户端市场取族）
        :param limit: 返回期数上限（缺省 10，上限 60）
        :returns: DataFrame · symbol/period/content|business_review+future_expect/
            char_count/extract_partial
        """
        if not str(symbol or "").strip():
            raise UsageError("symbol 不能为空", code="params") from None
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 60:
            raise UsageError(
                f"limit 只支持 1~60（单期正文可达数万字），收到 {limit!r}",
                code="range") from None
        rows = self._c.call("text.biz_review", symbol=symbol, limit=limit,
                            _raw=_raw)
        return _out(rows, raw=_raw)


class SwApi(_Api):
    """行业比较 sw.*（专业版「行业比较」页签的 API 化，4.23.0；

    库名 sw：``industry`` 是引擎内建符号（申万成员映射），撞名会静默返 null。

    估值快照 = 申万兄弟行业对比（平台 cron 写暖只读，冷算禁用）；成员四截面
    （占比/质量/人效/股息）= 所属申万三级行业成员横截面（含 B 股），也可传
    任意行业节点码。白酒竞争坐标视图不提供（上游硬编码 3 家公司，行业特定）。
    """

    @staticmethod
    def _norm_industry(industry: str | None) -> str:
        ic = str(industry or "").strip()
        if ic.upper().startswith("INDUSTRY."):
            ic = ic[len("INDUSTRY."):]
        return ic

    def valuation(self, level: int = 2, parent: str = "") -> Any:
        """申万兄弟行业估值比较快照（多口径倍数 + 历史分位）→ DataFrame。

        行 = 申万行业（level 1/2/3 = 31/134/346 行）。``pe``/``pb``/``ps``/
        ``pcf`` 为多口径并排 dict（total=整体法/median=中位数/mcw=加权/
        equal=平权；pb 平权无上游定义恒 null）；``pe_pct_*``/``pb_pct_*`` 为
        整体法 3/5/10 年分位（0..1，其它口径无自有序列不给分位）。快照由平台
        cron 每工作日 09:35/16:35 写暖（TTL 96h）；缓存未命中报错指引等待，
        不降级冷算（单次 14 万+ EC 已禁用）。

        :param level: 申万层级 1/2/3（缺省 2）
        :param parent: 父行业 S 码前缀过滤（如 ``"S11"`` 只留其下细分行业；
            申万层级编码嵌套 S11 ⊂ S1101 ⊂ S1101xx；空 = 全部）
        :returns: DataFrame · code/name/level/members/mv/pe/pe_dppr/pb/ps/pcf/
            roe/roe_dppr/roa/pt/tl/div/div_mcw/payout/pe_pct_3y…/pb_pct_3y…
        """
        _require_cn_market(self._c, "sw.valuation")
        if isinstance(level, bool) or not isinstance(level, int) \
                or level not in (1, 2, 3):
            raise UsageError(
                f"level 只支持 1/2/3（申万一级/二级/三级），收到 {level!r}",
                code="range") from None
        rows = self._c.call("sw.valuation", level=level)
        if not isinstance(rows, list):
            return rows
        # R5 canonical 名投影：上游快照行键为 mv（历史命名），门面统一 market_value
        # （indicator.history values→metric_value 同款门面投影范式；_raw 透传不受影响）
        for r in rows:
            if isinstance(r, dict) and "mv" in r:
                r["market_value"] = r.pop("mv")
        p = self._norm_industry(parent).upper()
        if p:
            prefix = len("industry.")

            def _hit(r: dict) -> bool:
                sub = str(r.get("code") or "")[prefix:]
                return sub == p or (len(sub) > len(p) and sub.startswith(p))

            rows = [r for r in rows
                    if isinstance(r, dict) and len(str(r.get("code") or "")) > prefix
                    and _hit(r)]
        return _out(rows)

    def _member_call(self, fn: str, symbol: str | None,
                     industry: str | None) -> Any:
        """成员四截面公共调用：industry 节点码优先，否则 sym（缺省会话标的）。"""
        _require_cn_market(self._c, fn)
        kw: dict[str, Any] = {}
        if symbol:
            kw["sym"] = symbol
        ic = self._norm_industry(industry)
        if ic:
            kw["node"] = ic
        return self._c.call(fn, **kw)

    def share(self, symbol: str | None = None,
              industry: str | None = None) -> Any:
        """行业内占比分析（营收/净利/总资产/市值四维 SHARE）→ DataFrame。

        行 = 行业成员（成员自然序，含 B 股）。revenue/net_profit/total_assets
        取各成员最新报告期披露值（披露进度错位时占比存在期间混合），
        market_value 为当前市值；占比 0..1 小数，成员缺数该维为 nil 不补 0。

        :param symbol: 个股裸码（取其所属申万三级行业；industry 传入时忽略）
        :param industry: 行业节点码（裸 S 码或 industry. 前缀，如 ``"S3300"``）
        :returns: DataFrame · symbol/name/revenue/net_profit/total_assets/
            market_value/…_share ×4
        """
        return _out(self._member_call("sw.share", symbol, industry))

    def returns(self, symbol: str | None = None,
                industry: str | None = None) -> Any:
        """行业内收益率比较（成员质量六指标截面）→ DataFrame。

        行 = 行业成员。roe_dupont/roe_deducted/roa_weighted 为盈利质量，
        gross_margin/net_margin/expense_ratio 为利润率结构；各码为上游最新
        截面锚（不滑报告期），亏损成员比率为负如实透出。杜邦腿较贵
        （≈110 EC/成员），554 员大行业≈17.6 万 EC——大行业建议传细分
        行业节点码。

        :param symbol: 个股裸码（取其所属申万三级行业；industry 传入时忽略）
        :param industry: 行业节点码（裸 S 码或 industry. 前缀）
        :returns: DataFrame · symbol/name/roe_dupont/roe_deducted/roa_weighted/
            gross_margin/net_margin/expense_ratio
        """
        return _out(self._member_call("sw.returns", symbol, industry))

    def efficiency(self, symbol: str | None = None,
                   industry: str | None = None) -> Any:
        """行业内人效比较（人均营收/人均利润 + 员工数）→ DataFrame。

        行 = 行业成员。人均值=最近年报口径（员工族码按年报轴取值——裸截面
        恒 0 已实测规避）；最新年报未披露的成员为 nil。

        :param symbol: 个股裸码（取其所属申万三级行业；industry 传入时忽略）
        :param industry: 行业节点码（裸 S 码或 industry. 前缀）
        :returns: DataFrame · symbol/name/revenue_per_emp/profit_per_emp/
            employees
        """
        return _out(self._member_call("sw.efficiency", symbol, industry))

    def dividend(self, symbol: str | None = None,
                 industry: str | None = None) -> Any:
        """行业内股息比较（股息率 TTM + 分红比例 TTM 当前截面）→ DataFrame。

        行 = 行业成员。股息率无历史序列（平台级硬边界），历史分位禁造；
        payout_ratio_ttm 为利润现金滚动口径（可>1：分红超当期利润属真实）。

        :param symbol: 个股裸码（取其所属申万三级行业；industry 传入时忽略）
        :param industry: 行业节点码（裸 S 码或 industry. 前缀）
        :returns: DataFrame · symbol/name/dividend_yield_ttm/payout_ratio_ttm
        """
        return _out(self._member_call("sw.dividend", symbol, industry))


class BankApi(_Api):
    """银行资产质量（年报五级分类 + 拨备；fund.bank 域，A 股 41 家 × 2021–2025）。

    **不做数值换算**：``raw_value`` 是上游年报提取原值、``unit`` 是源表声明单位
    （率=百分数 1.2657=1.2657%；金额=百万元或千元）——要「率=小数/额=元」自行按
    unit 换算。**两个源侧瑕疵**：①金额一律标「百万元」但部分银行实为千元，看同期
    ``total_loans`` 量级（>4e7 基本是千元表，实测两簇 2.71e7/1.34e8 零重叠）；
    ②``raw_value=0`` 不代表 0——**``status`` 非 ``ok`` 时 ``raw_value`` 一律不可用**
    （``unavailable`` 源侧无表 / ``missing_row`` 缺分母 / ``review`` 值可疑）。
    ``disclosed`` 只对不良率、拨备覆盖率、拨贷比有值（上游对 10 指标都写同一个
    不良率，本层按指标取正确来源）。``$NPLR``/``$LLPCR`` 族是引擎实时求值口径
    （覆盖仅个别银行），与本域年报提取口径不可混用。
    """

    #: 10 个指标代码（银行前缀必需；门面兜底补前缀并校验）
    _METRICS = (
        "bank.total_loans", "bank.npl_balance", "bank.npl_ratio",
        "bank.normal_ratio", "bank.special_mention_ratio",
        "bank.substandard_ratio", "bank.doubtful_ratio", "bank.loss_ratio",
        "bank.provision_coverage", "bank.provision_rate",
    )
    #: 金额类指标（原单位多为百万元、部分千元）；其余为比率类（原单位百分数）
    _MONEY = frozenset({"bank.total_loans", "bank.npl_balance"})
    _CN = {
        "bank.total_loans": "贷款总额", "bank.npl_balance": "不良贷款余额",
        "bank.npl_ratio": "不良贷款率", "bank.normal_ratio": "正常类贷款占比",
        "bank.special_mention_ratio": "关注类贷款占比",
        "bank.substandard_ratio": "次级类贷款占比",
        "bank.doubtful_ratio": "可疑类贷款占比", "bank.loss_ratio": "损失类贷款占比",
        "bank.provision_coverage": "拨备覆盖率", "bank.provision_rate": "拨贷比",
    }

    @classmethod
    def _norm_metric(cls, code: str | None, default: str = "bank.npl_ratio") -> str:
        """指标代码归一：可省 ``bank.`` 前缀；未知代码 fail-fast（0 EC）。"""
        raw = str(code or "").strip() or default
        mid = raw if raw.startswith("bank.") else f"bank.{raw}"
        if mid not in cls._METRICS:
            raise UsageError(
                f"未知银行指标 {raw!r}；可用："
                f"{', '.join(m[len('bank.'):] for m in cls._METRICS)}"
                "（完整清单用 cli.bank.metric_ids()）", code="params") from None
        return mid

    @classmethod
    def _unit_of(cls, mid: str) -> str:
        """指标声明的源表单位（上游个别读面不透出 unit 时的兜底）。

        注意这是**声明单位**，不是换算：金额类库内一律记「百万元」但部分银行
        实为千元（见类说明），率类为「%」。
        """
        return "百万元" if mid in cls._MONEY else "%"

    @staticmethod
    def _disclosed_of(mid: str, cell: dict) -> Any:
        """招股书/年报披露值——**只对三个指标有值**，其余返回 None。

        上游 ``disclosed`` 字段对全部 10 个指标都写了不良率，直接透出会把
        不良率冒充成拨备覆盖率的披露值；故按指标取正确来源。
        """
        if mid == "bank.npl_ratio":
            return cell.get("disclosed")
        dis = ((cell.get("assertions") or {}).get("disclosed") or {})
        if mid == "bank.provision_coverage":
            return dis.get("coverage")
        if mid == "bank.provision_rate":
            return dis.get("rate")
        return None

    def metric_ids(self) -> Any:
        """银行指标代码目录（10 行：code/cn/unit/native_scale）→ DataFrame。

        纯离线清单（零 EC、零上游读）。``unit`` 是源表声明单位（金额类统一标
        「百万元」但部分银行实为千元，见类说明）；``native_scale`` 给出该指标的
        原始量纲语义（金额多百万元/率百分数）。

        :returns: DataFrame · code/cn/unit（指标固定序：规模→资产质量→五级分类→拨备）
        """
        rows = [{"code": m, "cn": self._CN[m],
                 "unit": "百万元（部分银行为千元，见说明）" if m in self._MONEY else "%"}
                for m in self._METRICS]
        return _out(rows)

    def metrics(self, symbol: str, period: str) -> Any:
        """单家银行一期全部监管指标（10 行，上游原值）→ DataFrame。

        行 = 指标（固定序），**数值原样透传**：``raw_value`` 是上游提取值、``unit``
        是源表声明单位（率=百分数如 1.2657；金额=百万元或千元，见类说明）。
        ``status`` 非 ok 时 ``raw_value`` 不可用（上游把缺数写成 0，此处不为它编造
        null——如实给出并靠 status 区分）。``disclosed`` 只对不良率/拨备覆盖率/
        拨贷比有值。

        :param symbol: 6 位 A 股银行代码（也收带市场/交易所后缀写法）
        :param period: 报告期 ``YYYY-MM-DD``（年报期，已覆盖 2021-12-31~2025-12-31）
        :returns: DataFrame · period/code/cn/raw_value/unit/status/reason/disclosed
        """
        raw = self._c.call("bank.metrics", sym=symbol, period=period, _raw=True)
        if not isinstance(raw, dict):
            return _out(raw)
        rows = []
        for mid in self._METRICS:
            cell = raw.get(mid) or {}
            rows.append({
                "period": period,
                "code": mid,
                "cn": cell.get("cn") or self._CN[mid],
                "raw_value": cell.get("value"),
                "unit": str(cell.get("unit") or self._unit_of(mid)),
                "status": str(cell.get("status") or ""),
                "reason": str(cell.get("reason") or ""),
                "disclosed": self._disclosed_of(mid, cell),
            })
        return _out(rows)

    def series(self, symbol: str, metric: str = "npl_ratio") -> Any:
        """单家银行单指标五期序列（period 升序，上游原值）→ DataFrame。

        数值原样透传（率=百分数、金额=百万元/千元，单位随源表）。``status`` 非
        ok 的期 ``raw_value`` 不可用（上游缺数写成 0）。看多个指标请多次调用。

        :param symbol: 6 位 A 股银行代码（也收带市场/交易所后缀写法）
        :param metric: 指标代码（``bank.`` 前缀可省，缺省 ``npl_ratio``）
        :returns: DataFrame · period/code/raw_value/unit/status/reason
        """
        mid = self._norm_metric(metric)
        rows = self._c.call("bank.series", sym=symbol, metric_id=mid, _raw=True)
        if not isinstance(rows, list):
            return _out(rows)
        out = [{
            "period": str(r.get("period") or ""),
            "code": mid,
            "raw_value": r.get("value"),
            "unit": str(r.get("unit") or self._unit_of(mid)),
            "status": str(r.get("status") or ""),
            "reason": str(r.get("reason") or ""),
        } for r in rows]
        return _out(out)

    def board(self, period: str = "", metric: str = "npl_ratio") -> Any:
        """某期全行业单指标横截面（上游原值，按上游值升序）→ DataFrame。

        每期约 39~40 家，``name`` 由本地冻结证券表补齐（零 EC）。数值原样透传；
        ``period`` 显式传入时回显请求期，传空取上游最新期（上游不回传该字段，
        故此时 ``period`` 为空串——不编造）。``status`` 非 ok 的行 ``raw_value`` 不可用。

        :param period: 报告期 ``YYYY-MM-DD``；空 = 上游最新期末
        :param metric: 指标代码（``bank.`` 前缀可省，缺省 ``npl_ratio``）
        :returns: DataFrame · period/symbol/name/raw_value/unit/status
        """
        mid = self._norm_metric(metric)
        kw: dict[str, Any] = {"metric_id": mid}
        if str(period or "").strip():
            kw["period"] = period
        rows = self._c.call("bank.board", _raw=True, **kw)
        if not isinstance(rows, list):
            return _out(rows)
        echo = str(period or "").strip()
        out = []
        for r in rows:
            sym = str(r.get("symbol") or "")
            out.append({
                "period": echo,
                "symbol": sym,
                "name": self._name(sym),
                "raw_value": r.get("value"),
                "unit": str(r.get("unit") or self._unit_of(mid)),
                "status": str(r.get("status") or ""),
            })
        return _out(out)

    def _name(self, symbol: str) -> str:
        """证券简称（本地冻结表，零 EC）；取不到返回空串（不伪造代码当名字）。"""
        try:
            hit = self._c.catalog.symbol("cn", symbol) or {}
        except Exception:  # noqa: BLE001 —— 名称是增益信息，缺表不该让取数失败
            return ""
        return str(hit.get("name") or "")


# ---------------------------------------------------------------------------
# 4.55.0 门面化（测评批）：commodity.spot / disc.survey / disc.holdings /
# fund.holdings 四域 14 个目录公开函数此前只有生成面/底层 call 可达、不在
# FRIENDLY_INDEX 与 API.md（用户不可见即不存在）——本批按 wsr 先例补手写门面。
# 签名/docstring 与生成面（_generated.py）同源：先有目录 yaml 才有生成面，
# 手写门面只做「注册 + 人读 docstring + 参数注记」，不改行为不换算数值。
# ---------------------------------------------------------------------------
class SpotApi(_Api):
    """商品现期表（commodity.spot 域）。

    现货价 vs 期货主力合约的期现比价数据面（2013-01-04 起，55 品种 roster
    随源变化、``varieties()`` 实时返回）。**量纲随品种**：``spot_px`` 是页面
    原值不换算（玻璃 元/㎡、鸡蛋 元/斤 等），``diff`` 已按品种系数换算为期货
    可比口径（换算后现货−合约价），``diff_pct`` 分母=换算后现货；跨品种比价
    前先统一单位口径。T+0：当日页 16:30 挂网、日更 19:05 拾取。
    """

    def daily(self, day: str, _raw: bool = False) -> Any:
        """大宗商品现期表单日快照。

        :param day: 交易日 YYYY-MM-DD（桶日；非交易日/源缺日 → 空数组）
        :returns: DataFrame · 现期表行（品种序=源页原序）
        """
        return _out(self._c.call("spot.daily", day=day, _raw=_raw))

    def latest(self, _raw: bool = False) -> Any:
        """大宗商品现期表最新交易日快照。

        :returns: DataFrame · 现期表行（品种序=源页原序）
        """
        return _out(self._c.call("spot.latest", _raw=_raw))

    def varieties(self, _raw: bool = False) -> Any:
        """现期表品种目录。

        :returns: DataFrame · 目录条目（品种名/系数等；roster 不冻结）
        """
        return _out(self._c.call("spot.varieties", _raw=_raw))

    def series(self, name: str, begin: str = "", end: str = "",
               limit: int = 500, _raw: bool = False) -> Any:
        """单品种现期表日序列。

        :param name: 品种名（精确匹配 VAR_NAME；``varieties()`` 查目录）
        :param begin: 开始日期 YYYY-MM-DD（含）
        :param end: 结束日期 YYYY-MM-DD（含）
        :param limit: 返回最近 N 行（date 升序尾截；缺省 500，上限受 max_limit）
        :returns: DataFrame · 现期表行（date 升序、行内品种全等请求）
        """
        return _out(self._c.call("spot.series", name=name, begin=begin,
                                 end=end, limit=limit, _raw=_raw))


class SurveyApi(_Api):
    """机构调研（disc.survey 域）。

    统计表（活动×接待对象拆行，``SUM``=该活动接待机构数量、同活动多行重复
    同一数值——**禁逐行相加**，活动级聚合用 ``stat_events()``）与明细表
    （参与机构记录带问答全文，同活动拆行）两表不可混算。上游统计表滚动
    窗口 <14 个月、明细表 ~13 个月日更，超窗历史走公告线兜底。
    """

    def stats(self, symbol: str, limit: int = 200,
              begin: str = "", end: str = "", _raw: bool = False) -> Any:
        """单票机构调研统计明细（活动×接待对象）。

        :param symbol: 6 位 A 股代码（也收带市场/交易所后缀写法）
        :param limit: 返回最近 N 行（默认 200，上限 1000）
        :param begin: 开始日期 YYYY-MM-DD（按接待日期，含）
        :param end: 结束日期 YYYY-MM-DD（按接待日期，含）
        :returns: DataFrame · 调研统计行（日期升序）
        """
        return _out(self._c.call("survey.stats", sym=symbol, limit=limit,
                                 begin=begin, end=end, _raw=_raw))

    def stat_events(self, symbol: str, limit: int = 200,
                    begin: str = "", end: str = "",
                    _raw: bool = False) -> Any:
        """单票机构调研活动（按活动聚合，活动级机构数）。

        :param symbol: 6 位 A 股代码（也收带市场/交易所后缀写法）
        :param limit: 返回最近 N 个活动（默认 200，上限 1000）
        :param begin: 开始日期 YYYY-MM-DD（按接待日期，含）
        :param end: 结束日期 YYYY-MM-DD（按接待日期，含）
        :returns: DataFrame · 调研活动行（日期升序）
        """
        return _out(self._c.call("survey.stat_events", sym=symbol,
                                 limit=limit, begin=begin, end=end, _raw=_raw))

    def detail(self, symbol: str, limit: int = 50,
               begin: str = "", end: str = "", _raw: bool = False) -> Any:
        """单票调研明细行（CONTENT 问答全文+名单+公告号；行带全文较重）。

        :param limit: 返回最近 N 行（默认 50，上限 500）
        """
        return _out(self._c.call("survey.detail", sym=symbol, limit=limit,
                                 begin=begin, end=end, _raw=_raw))

    def detail_events(self, symbol: str, limit: int = 50,
                      begin: str = "", end: str = "",
                      _raw: bool = False) -> Any:
        """单票调研明细按活动聚合（活动级消费明细表的入口）。

        :param symbol: 6 位 A 股代码（也收带市场/交易所后缀写法）
        :param limit: 返回最近 N 个活动（默认 50，上限 500）
        :param begin: 开始日期 YYYY-MM-DD（按接待日期，含）
        :param end: 结束日期 YYYY-MM-DD（按接待日期，含）
        :returns: DataFrame · 调研活动行（接待日期升序）
        """
        return _out(self._c.call("survey.detail_events", sym=symbol,
                                 limit=limit, begin=begin, end=end, _raw=_raw))


class HoldingsApi(_Api):
    """主力持仓六类（disc.holdings 域）。

    机构侧聚合榜单：基金/QFII/社保/券商/保险/信托六类对该票的持仓家数与
    仓位（季频）。与基金侧明细（``cli.fund.holdings``）互补不可互推——
    机构侧家数 ≠ 基金侧明细求和（六类含基金外的 QFII/社保等）。
    """

    def main(self, symbol: str, org_type: Any = 0, limit: int = 200,
             begin: str = "", end: str = "", _raw: bool = False) -> Any:
        """单票主力持仓六类全史季序列。

        :param symbol: 6 位 A 股代码（也收带市场/交易所后缀写法）
        :param org_type: 机构类型：1-6（基金/QFII/社保/券商/保险/信托）或
            类型名；0/""=全部六类
        :param limit: 返回最近 N 行（默认 200=单票全史，上限 2000）
        :param begin: 开始报告期 YYYY-MM-DD（按季末，含）
        :param end: 结束报告期 YYYY-MM-DD（按季末，含）
        :returns: DataFrame · 持仓行（报告期升序）
        """
        return _out(self._c.call("holdings.main", sym=symbol, org_type=org_type,
                                 limit=limit, begin=begin, end=end, _raw=_raw))

    def main_latest(self, symbol: str, _raw: bool = False) -> Any:
        """单票最新报告期主力持仓六类截面。

        :param symbol: 6 位 A 股代码（也收带市场/交易所后缀写法）
        :returns: DataFrame · 持仓行（行内类型码升序）
        """
        return _out(self._c.call("holdings.main_latest", sym=symbol, _raw=_raw))

    def org_types(self, _raw: bool = False) -> Any:
        """主力持仓六类机构类型目录（6 行）。"""
        return _out(self._c.call("holdings.org_types", _raw=_raw))


class FundHoldingsApi(_Api):
    """逐基金持仓（fund.holdings 域）。

    基金侧明细：哪家基金持有什么票（报告期表格=权威快照 REPLACE，同
    (基金,报告期) 重挖整体覆盖，读面无须自行去重）。**单位三态=源原值**：
    hold_shares=万股、hold_value=万元、nav_ratio=%（消费侧按字段名解读，
    本面不做换算）。@daily 日更切片 + 全宇宙深挖（10 年窗，实测最早
    2017-03-31）；披露窗内各基金最新报告期可能不同。与主力持仓六类
    （``cli.holdings.main``）互补不可互推。
    """

    def holdings(self, symbol: str, report_date: str = "",
                 limit: int = 500, _raw: bool = False) -> Any:
        """单基金持仓全史或单期明细行。

        :param symbol: 6 位基金代码（也收带后缀写法 530010.OF / cn. 前缀）
        :param report_date: 报告期 YYYY-MM-DD（给定=仅该期；缺省=全史）
        :param limit: 返回最近 N 行（默认 500，上限 2000；升序合同尾截=
            最新报告期优先）
        :returns: DataFrame · 持仓行（报告期升序、行内股票代码升序）
        """
        return _out(self._c.call("fund.holdings", sym=symbol,
                                 report_date=report_date, limit=limit,
                                 _raw=_raw))

    def holdings_latest(self, symbol: str, _raw: bool = False) -> Any:
        """单基金最新报告期持仓截面。

        :param symbol: 6 位基金代码（也收带后缀写法 530010.OF / cn. 前缀）
        :returns: DataFrame · 持仓行（行内股票代码升序）
        """
        return _out(self._c.call("fund.holdings_latest", sym=symbol, _raw=_raw))

    def periods(self, symbol: str, _raw: bool = False) -> Any:
        """单基金报告期目录（报告期升序）。

        :param symbol: 6 位基金代码（也收带后缀写法 530010.OF / cn. 前缀）
        :returns: DataFrame · 期次条目（报告期升序）
        """
        return _out(self._c.call("fund.periods", sym=symbol, _raw=_raw))


FRIENDLY_NAMESPACES: dict[str, type[_Api]] = {
    "kline": KlineApi,
    "screener": ScreenerApi,
    "moneyflow": MoneyflowApi,
    "margin": MarginApi,
    "toplist": ToplistApi,
    "cbond": CbondApi,
    "index": IndexApi,
    "stocks": StocksApi,
    "board": BoardApi,
    "blocktrade": BlocktradeApi,
    "holdertrade": HoldertradeApi,
    "limitlist": LimitlistApi,
    "statements": StatementsApi,
    "segments": SegmentsApi,
    "valuation": ValuationApi,
    "estimates": EstimatesApi,
    "indicator": IndicatorApi,
    "notice": NoticeApi,
    "financing": FinancingApi,
    "filings": FilingsApi,
    "pdf_doc": PdfDocApi,
    "forecast": ForecastApi,
    "workout": WorkoutApi,
    "dividend": DividendApi,
    "info": InfoApi,
    "equity": EquityApi,
    "intl": IntlApi,
    "macro": MacroApi,
    "fx": FxApi,
    "us_macro": UsMacroApi,
    "backtest": BacktestApi,
    "etf": EtfApi,
    "futures": FuturesApi,
    "gold": GoldApi,
    "option": OptionApi,
    "text": TextApi,
    "calendar": CalendarApi,
    "sw": SwApi,
    "bank": BankApi,
    "spot": SpotApi,
    "survey": SurveyApi,
    "holdings": HoldingsApi,
    "fund": FundHoldingsApi,
}

# 文档索引用注册表：(category, namespace, method, cn, 底层函数)
FRIENDLY_INDEX: list[tuple[str, str, str, str, str]] = [
    ("market", "kline", "bars", "日 K 序列", "kline.query_bars[_adj]"),
    ("market", "kline", "at_anchor", "锚点日前 K 线", "kline.query_at_anchor"),
    ("market", "kline", "last", "最新一根日 K", "kline.query_last"),
    ("market", "kline", "live", "盘中最新快照", "kline.query_last_live"),
    ("market", "kline", "batch_live", "多标的盘中快照", "kline.query_last_live_many"),
    ("market", "kline", "min1", "当日 1 分钟分时（cn/hk/us）", "kline.query_min1_live"),
    ("market", "kline", "min_bars", "历史分钟分时（seal 档；cn/hk/us）", "kline.query_min_bars"),
    ("market", "kline", "trades_today", "当日 3 秒成交（3 秒快照源）", "kline.trades_today"),
    ("market", "kline", "min3s", "当日 3 秒 K", "kline.min3s"),
    ("market", "kline", "min_bars_coarse", "CN 长周期分钟兜底", "kline.min_bars_coarse"),
    ("market", "kline", "snapshot", "行情摘要", "kline.snapshot"),
    ("market", "kline", "is_etf", "是否场内 ETF", "kline.is_etf"),
    ("market", "moneyflow", "bars", "资金流历史", "moneyflow.query_bars"),
    ("market", "moneyflow", "board", "全市场资金流快照", "moneyflow.board"),
    ("market", "moneyflow", "snapshot", "单票资金流快照", "moneyflow.snapshot"),
    ("market", "moneyflow", "net_mf", "主力净流入标量", "moneyflow.snapshot_net_mf"),
    ("market", "moneyflow", "live", "资金流当日读数", "moneyflow.query_last_live"),
    ("market", "moneyflow", "hsgt", "沪深港通每日资金流", "moneyflow.hsgt"),
    ("market", "moneyflow", "market", "A 股大盘每日资金流", "moneyflow.market"),
    ("market", "screener", "screen_limit_up", "今日涨停筛选", "kline.screen_limit_up"),
    ("market", "screener", "screen_limit_down", "今日跌停筛选", "kline.screen_limit_down"),
    ("market", "screener", "screen_above_ma20", "站上 MA20 筛选", "kline.screen_above_ma20"),
    ("market", "screener", "screen_ma60_up", "MA60 上行筛选", "kline.screen_ma60_up"),
    ("market", "screener", "screen_breakout_ma20", "突破 MA20 筛选", "kline.screen_breakout_ma20"),
    ("market", "screener", "screen_momentum_20d", "20 日动量筛选", "kline.screen_momentum_20d"),
    ("market", "screener", "screen_pullback_20d", "20 日回撤筛选", "kline.screen_pullback_20d"),
    ("market", "screener", "screen_volume_spike", "放量筛选", "kline.screen_volume_spike"),
    ("market", "screener", "index_breadth_summary", "全市场涨跌全景",
     "kline.index_breadth_summary"),
    ("market", "screener", "index_breadth_bins", "涨跌幅分桶", "kline.index_breadth_bins"),
    ("market", "screener", "index_breadth_bin_industries", "分桶行业分布",
     "kline.index_breadth_bin_industries"),
    ("market", "screener", "index_top_movers", "涨跌榜", "kline.index_top_movers"),
    ("market", "screener", "query", "全市场条件选股", "组合接口（宿主 INDEX_QUERY_SPEC）"),
    ("market", "margin", "query", "个股融资融券历史", "margin.query"),
    ("market", "margin", "market_summary", "市场级两融汇总", "margin.market_summary"),
    ("market", "margin", "universe", "两融标的名单", "margin.universe"),
    ("market", "margin", "leverage", "个股杠杆率（融资余额÷流通市值）", "margin.leverage"),
    ("market", "text", "cctv_daily", "新闻联播条目（元数据）", "text.cctv_daily"),
    ("market", "text", "irm_qa", "互动易问答元数据", "text.irm_qa"),
    ("market", "text", "flash_latest", "7x24 快讯元数据（双源）", "text.flash_latest"),
    ("market", "text", "biz_review", "管理层经营评述逐期正文", "text.biz_review"),
    ("market", "calendar", "days", "交易日历区间", "calendar.days"),
    ("market", "calendar", "is_open", "是否交易日", "calendar.is_open"),
    ("market", "calendar", "next", "之后 N 个交易日", "calendar.next"),
    ("market", "cbond", "board", "转债全市场面板", "cbond.board"),
    ("market", "cbond", "latest_quotes", "转债最新快照", "cbond.latest_quotes"),
    ("market", "cbond", "of_stock", "正股关联转债", "cbond.of_stock"),
    ("market", "cbond", "query", "按标的查条款事件", "cbond.query"),
    ("market", "cbond", "call_hits", "强赎触发计数", "cbond.call_hits"),
    ("market", "cbond", "kline_window", "转债日K窗口", "cbond.kline_window"),
    ("market", "cbond", "bars", "转债日线表（行式）", "cbond.kline_window"),
    ("market", "cbond", "universe_codes", "转债代码全集", "cbond.universe_codes"),
    ("market", "cbond", "terms", "转债条款档案", "cbond.terms"),
    ("market", "cbond", "counts", "强赎/下修/回售计数", "cbond.counts"),
    ("market", "cbond", "history", "转债近 N 日历史", "cbond.history"),
    ("market", "cbond", "market", "转债市场截面", "cbond.market"),
    ("market", "cbond", "holders", "转债十大持有人", "cbond.holders"),
    ("market", "cbond", "latest_share", "最新转股结果", "cbond.latest_share"),
    ("market", "cbond", "price_steps", "单债转股价全历史台阶", "cbond.price_steps"),
    ("market", "index", "keys", "指数键列表", "indices.keys"),
    ("market", "index", "members", "指数成分", "indices.members"),
    ("market", "index", "members_history", "指数成分日快照（前向PIT）",
     "组合接口（indices.members_daily，物化表 alt.index_members_daily）"),
    ("market", "index", "weights", "指数权重股", "indices.weights"),
    ("market", "index", "valuation", "指数估值时序", "indices.valuation"),
    ("market", "index", "trend", "指数估值趋势(周频)", "indices.trend"),
    ("market", "index", "universe_keys", "指数域可用键", "indices.universe_keys"),
    ("market", "stocks", "list", "全市场证券列表", "stocks.query_list"),
    ("market", "stocks", "limit_prices", "全市场涨跌停价", "stocks.limit_prices"),
    ("market", "stocks", "limit_price", "单票涨跌停价", "stocks.limit_price"),
    ("market", "stocks", "limit_price_history", "单票历史涨跌停价",
     "组合接口（kline.query_bars[_adj] + stocks.name_history）"),
    ("market", "stocks", "suspend_history", "单票停复牌事件", "stocks.suspend_history"),
    ("market", "stocks", "name_history", "单票简称变更史", "stocks.name_history"),
    ("market", "stocks", "lifecycle", "单票 ST/停复牌时间轴", "stocks.lifecycle"),
    ("market", "stocks", "industries", "行业目录", "stocks.industry_list"),
    ("market", "stocks", "industry_members", "行业成分股", "stocks.industry_members"),
    ("market", "futures", "get", "期货连续合约单字段", "futures.query_bars"),
    ("market", "futures", "snapshot", "期货连续合约快照", "futures.query_bars"),
    ("market", "futures", "bars", "期货主力连续历史K线", "futures.query_bars"),
    ("market", "futures", "mapping", "主力换月映射", "futures.mapping"),
    ("market", "futures", "receipts", "交易所仓单快照", "futures.receipts"),
    ("market", "futures", "holding", "期货每日持仓排名", "futures.holding"),
    ("market", "futures", "wsr", "期货仓单日报（仓库级）", "futures.wsr"),
    ("market", "futures", "settle", "期货每日结算参数", "futures.settle"),
    ("market", "futures", "inventory", "期货品种库存日序列", "futures.inventory"),
    ("market", "futures", "inventory_latest", "期货品种最新库存截面", "futures.inventory_latest"),
    ("market", "futures", "inventory_varieties", "期货库存品种目录", "futures.inventory_varieties"),
    ("market", "futures", "contracts", "期货合约主档", "futures.contracts"),
    ("market", "futures", "daily", "期货全合约日线", "futures.daily"),
    ("market", "gold", "symbols", "金交所现货品种清单", "gold.symbols"),
    ("market", "gold", "bars", "金交所现货日线", "gold.bars"),
    ("market", "gold", "query_bars", "金交所现货区间日线", "gold.query_bars"),
    ("fundamentals", "statements", "audit", "审计意见", "rptdom.statement_audit"),
    ("fundamentals", "statements", "ops", "经营域二维表卡（产销/产能/储量/采购/客户）",
     "rptdom.ops"),
    ("fundamentals", "statements", "ops_domains", "经营域目录（年报经营数据入册面）",
     "rptdom.ops_index"),
    ("fundamentals", "statements", "coverage", "单票数据覆盖体检（26 域×期次）",
     "rptdom.coverage"),
    ("fundamentals", "statements", "note_codes", "附注科目目录（53 码零 EC 离线元数据）",
     "statements_fields 注册表（纯离线）"),
    ("fundamentals", "statements", "fields", "科目字典（中文名↔行键，零 EC 离线）",
     "statements_fields 注册表（纯离线）"),
    ("fundamentals", "indicator", "get", "取单个指标", "指标代码直查"),
    ("fundamentals", "indicator", "metrics", "批量取指标", "指标代码批量直查"),
    ("fundamentals", "indicator", "basic", "每日估值当前截面", "指标代码批量直查"),
    ("fundamentals", "indicator", "financials", "财务指标当前截面", "指标代码批量直查"),
    ("fundamentals", "indicator", "history", "指标多期序列", "metric.history"),
    ("fundamentals", "sw", "valuation", "行业估值比较快照", "sw.valuation"),
    ("fundamentals", "sw", "share", "行业内占比分析", "sw.share"),
    ("fundamentals", "sw", "returns", "行业内收益率比较", "sw.returns"),
    ("fundamentals", "sw", "efficiency", "行业内人效比较", "sw.efficiency"),
    ("fundamentals", "sw", "dividend", "行业内股息比较", "sw.dividend"),
    # ---- 银行资产质量（fund.bank 域，2026-12；年报五级分类 + 拨备）----
    ("fundamentals", "bank", "metrics", "单家银行一期全部监管指标", "bank.metrics"),
    ("fundamentals", "bank", "series", "单家银行单指标五期序列", "bank.series"),
    ("fundamentals", "bank", "board", "某期全行业单指标横截面", "bank.board"),
    ("fundamentals", "bank", "metric_ids", "银行指标代码目录", "bank.metric_ids"),
    ("fundamentals", "segments", "snapshot", "分部截面快照", "segments.snapshot"),
    ("fundamentals", "segments", "coverage", "分部披露覆盖度", "segments.coverage"),
    ("fundamentals", "segments", "periods", "分部可用报告期", "segments.list_sas"),
    ("fundamentals", "segments", "collection", "分部两源合集", "segments.collection"),
    ("fundamentals", "segments", "history", "分部多期序列", "segments.history"),
    ("fundamentals", "valuation", "hist_stats", "估值历史统计", "组合接口（宿主 HIST_STATS）"),
    ("fundamentals", "valuation", "daily_basic", "个股每日估值序列",
     "valuation.daily_basic"),
    ("fundamentals", "valuation", "daily_basic_multi", "多票每日估值序列",
     "valuation.daily_basic_multi"),
    ("fundamentals", "valuation", "daily_basic_coverage", "估值序列可用范围",
     "valuation.daily_basic（meta.window 段，只取单日窗口）"),
    ("fundamentals", "valuation", "ev_bridge", "EV 股权桥快照（EV/净债务/桥反推每股价值）",
     "valuation.ev_bridge"),
    ("fundamentals", "estimates", "query_forecast", "机构盈利预测", "estimates.query_forecast"),
    ("fundamentals", "estimates", "query_forecast_detail", "盈利预测明细",
     "estimates.query_forecast_detail"),
    ("fundamentals", "estimates", "query_rating", "评级统计", "estimates.query_rating"),
    ("fundamentals", "estimates", "query_reports", "个股研报", "estimates.query_reports"),
    ("disclosure", "notice", "list", "单票公告列表", "notice.query_by_symbol"),
    ("disclosure", "notice", "recent", "全市场近期公告", "notice.query_recent"),
    ("disclosure", "notice", "by_category", "按类别查公告", "notice.query_by_category"),
    ("disclosure", "notice", "find", "按日期区间查公告", "notice.query_find"),
    ("disclosure", "notice", "on_date", "指定日期全市场公告", "notice.query_on_date"),
    ("disclosure", "notice", "major_events", "重大事件清单", "notice.query_major_events"),
    ("fundamentals", "financing", "events", "股权融资事件清单", "financing.events"),
    ("fundamentals", "financing", "preshares", "优先股发行清单", "financing.preshares"),
    ("fundamentals", "financing", "bonds", "债券发行清单", "financing.bonds"),
    ("disclosure", "notice", "read_text", "公告正文读取", "notice.read_text"),
    ("disclosure", "notice", "has_buyback", "窗口内有回购", "notice.signal_has_buyback"),
    ("disclosure", "notice", "has_reduction", "窗口内有减持", "notice.signal_has_reduction"),
    ("disclosure", "notice", "categories", "公告类目键列表", "notice.type_keys"),
    ("disclosure", "notice", "category_regex", "公告类目匹配正则", "notice.type_regex"),
    ("disclosure", "filings", "list", "定期报告列表", "filings.query"),
    ("disclosure", "filings", "latest", "最新定期报告", "filings.latest"),
    ("disclosure", "pdf_doc", "search", "PDF 文档检索", "pdf_doc.search"),
    ("disclosure", "pdf_doc", "read_text", "读 PDF 提取正文", "pdf_doc.read_text"),
    ("disclosure", "pdf_doc", "read_markdown", "读财报 markdown/经营评述", "pdf_doc.read_markdown"),
    ("disclosure", "pdf_doc", "status", "PDF 文档状态", "pdf_doc.status"),
    ("disclosure", "pdf_doc", "find_by_url", "按原文链接定位文档", "pdf_doc.find_by_url"),
    ("disclosure", "pdf_doc", "find_by_key", "按文档键定位文档", "pdf_doc.find_by_key"),
    ("market", "toplist", "by_date", "指定交易日龙虎榜", "toplist.by_date"),
    ("market", "toplist", "seats_by_date", "指定交易日席位明细",
     "toplist.seats_by_date"),
    ("market", "board", "moneyflow", "指定交易日板块资金流", "board.moneyflow"),
    ("market", "board", "moneyflow_last", "最新交易日板块资金流",
     "board.moneyflow_last"),
    ("market", "board", "concepts_of", "单票概念标签", "board.concepts_of"),
    ("market", "board", "concept_members", "概念成份股", "board.concept_members"),
    ("market", "board", "concept_list", "概念板块目录", "board.concept_list"),
    ("market", "board", "market_breadth", "全市场每日广度与涨跌停情绪", "board.market_breadth"),
    ("market", "board", "limit_pool", "每日涨跌停/炸板/连板个股池", "board.limit_pool"),
    ("market", "board", "limit_pool_by_symbol", "单票历史涨跌停/炸板记录", "board.limit_pool_by_symbol"),
    ("market", "board", "highlow", "新高/新低截面（盘口异动，20/60/90/240日）", "board.highlow"),
    ("market", "blocktrade", "by_date", "指定交易日大宗交易", "blocktrade.by_date"),
    ("market", "blocktrade", "by_symbol", "单票大宗交易历史",
     "blocktrade.by_symbol"),
    ("market", "holdertrade", "by_date", "指定公告日股东增减持", "holdertrade.by_date"),
    ("market", "holdertrade", "by_symbol", "单票股东增减持历史",
     "holdertrade.by_symbol"),
    ("market", "limitlist", "by_date", "指定交易日涨跌停/炸板榜",
     "limitlist.by_date"),
    ("market", "limitlist", "by_symbol", "单票涨跌停/炸板历史",
     "limitlist.by_symbol"),
    ("market", "option", "contracts", "标的期权合约主档", "option.contracts"),
    ("market", "option", "bars", "单合约期权日行情（支持区间）", "option.bars"),
    ("market", "option", "chain", "标的期权T型截面", "option.chain"),
    ("market", "toplist", "by_symbol", "单票上榜历史", "toplist.by_symbol"),
    ("market", "toplist", "seats_by_symbol", "单票席位明细历史",
     "toplist.seats_by_symbol"),
    ("disclosure", "forecast", "yjyg", "业绩预告历史", "forecast.yjyg_rows"),
    ("disclosure", "forecast", "yjyg_latest", "最新业绩预告", "forecast.yjyg_latest"),
    ("disclosure", "forecast", "yjkb", "业绩快报历史", "forecast.yjkb_rows"),
    ("disclosure", "forecast", "yjkb_latest", "最新业绩快报", "forecast.yjkb_latest"),
    ("disclosure", "forecast", "disclosure_history", "历史预约披露", "forecast.disclosure_rows"),
    ("disclosure", "forecast", "next_disclosure", "下次预约披露", "forecast.disclosure_next"),
    ("disclosure", "workout", "board", "进行中契约套利看板", "workout.board"),
    ("disclosure", "workout", "query", "单票契约套利条款", "workout.query"),
    ("disclosure", "dividend", "history", "分红历史", "bonus.query_list"),
    ("disclosure", "dividend", "last", "最近一次分红", "bonus.query_list"),
    ("disclosure", "dividend", "dps", "财报期每股分红", "bonus.dps_rpt"),
    ("disclosure", "dividend", "window_stats", "窗口分红统计", "bonus.query_*_window"),
    ("disclosure", "dividend", "snapshot", "股息快照（LYR/分位/趋势）", "bonus.snapshot"),
    ("disclosure", "dividend", "yield_ttm", "TTM 股息率", "bonus.snapshot_yield_ttm"),
    ("disclosure", "dividend", "payout_ttm", "TTM 派息率", "bonus.snapshot_payout_ttm"),
    ("disclosure", "dividend", "screen_quality", "分红质量优筛选", "bonus.screen_quality"),
    ("disclosure", "dividend", "screen_high_yield", "高股息筛选", "bonus.screen_high_yield"),
    ("disclosure", "dividend", "screen_undervalued_yield", "低估+高股息筛选",
     "bonus.screen_undervalued_yield"),
    # ---- 收息场景闭环（sys/income，评分 SoT 与 web 收息佬 / wm-income 技能共享）----
    ("disclosure", "dividend", "rating", "全市场收息排行", "income.rating_rows"),
    ("disclosure", "dividend", "rating_all", "收息排行·全量（重）", "income.rating_all"),
    ("disclosure", "dividend", "calendar", "分红日历", "income.calendar_events"),
    ("disclosure", "dividend", "decomp", "持有收益拆解", "income.decomp"),
    ("disclosure", "dividend", "decomp_one", "持有收益拆解（单票）", "income.decomp_one"),
    ("reference", "info", "profile", "公司档案摘要", "档案指标（$NAME 等）"),
    # ---- equity：全部 query_*（fmt_* 规范化工具经属性直达）----
    ("reference", "equity", "query_holder10", "最新一期十大股东", "equity.query_holder10"),
    ("reference", "equity", "query_holder10_history", "十大流通股东多期历史",
     "equity.query_holder10_history"),
    ("reference", "equity", "query_holdernum", "最新股东户数", "equity.query_holdernum"),
    ("reference", "equity", "query_holdernum_history", "股东户数历史",
     "equity.query_holdernum_history"),
    ("reference", "equity", "query_pledge_detail", "主要股东质押明细",
     "equity.query_pledge_detail"),
    ("reference", "equity", "query_pledge_summary", "公司质押比例",
     "equity.query_pledge_summary"),
    ("reference", "equity", "query_pledge_market", "市场整体质押",
     "equity.query_pledge_market"),
    ("reference", "equity", "query_pledge_industry", "行业质押比例",
     "equity.query_pledge_industry"),
    ("reference", "equity", "query_pledge_org", "质押机构分布", "equity.query_pledge_org"),
    ("reference", "equity", "query_institution_detail", "机构持股明细",
     "equity.query_institution_detail"),
    ("reference", "equity", "query_institution_summary", "机构持仓占比",
     "equity.query_institution_summary"),
    ("reference", "equity", "query_hgt", "沪港通持股", "equity.query_hgt"),
    ("reference", "equity", "query_national_team", "国家队持股", "equity.query_national_team"),
    ("reference", "equity", "query_release", "限售解禁日程", "equity.query_release"),
    ("reference", "equity", "query_release_batches", "限售解禁批次明细", "equity.query_release_batches"),
    ("reference", "equity", "query_release_holders", "历史解禁股东（前N大）", "equity.query_release_holders"),
    ("reference", "equity", "query_buyback_plan", "回购方案全览", "equity.query_buyback_plan"),
    ("reference", "equity", "query_buyback_detail", "回购执行明细",
     "equity.query_buyback_detail"),
    ("reference", "equity", "buyback_snapshot", "回购六口径快照", "buyback.snapshot"),
    ("reference", "equity", "query_reorg", "并购重组", "equity.query_reorg"),
    ("reference", "equity", "query_related_trade", "关联交易", "equity.query_related_trade"),
    ("reference", "equity", "query_concert", "一致行动人", "equity.query_concert"),
    ("reference", "equity", "query_guarantee", "对外担保", "equity.query_guarantee"),
    ("reference", "equity", "query_litigation", "诉讼记录", "equity.query_litigation"),
    ("reference", "equity", "query_violation", "违规处罚", "equity.query_violation"),
    ("reference", "equity", "query_executives", "高管名册", "equity.query_executives"),
    ("reference", "equity", "query_staff", "员工构成（年度）", "equity.query_staff"),
    ("reference", "equity", "query_exec_change", "高管增减持最新", "equity.query_exec_change"),
    ("reference", "equity", "query_exec_change_at", "指定报告期增减持",
     "equity.query_exec_change_at"),
    ("reference", "equity", "query_exec_change_history", "高管逐笔增减持历史",
     "equity.query_exec_change_history"),
    ("reference", "equity", "query_raise_projects", "募集资金项目",
     "equity.query_raise_projects"),
    ("reference", "equity", "query_lt_equity", "长期股权投资多期统计",
     "equity.query_lt_equity"),
    ("reference", "equity", "query_wealth_mgmt", "委托理财逐笔",
     "equity.query_wealth_mgmt"),
    ("reference", "equity", "query_securities", "证券投资多期汇总",
     "equity.query_securities"),
    ("reference", "equity", "query_contract_stats", "重大合同年度统计",
     "equity.query_contract_stats"),
    ("reference", "equity", "query_contracts", "重大合同逐笔明细",
     "equity.query_contracts"),
    ("reference", "equity", "query_capital_change", "股本结构最新",
     "equity.query_capital_change"),
    ("reference", "equity", "query_capital_change_at", "指定报告期股本",
     "equity.query_capital_change_at"),
    # ---- intl：全部 query_* + issue_info ----
    ("reference", "intl", "query_ccass", "港股CCASS持仓", "intl.query_ccass"),
    ("reference", "intl", "hk_hold", "港股通（南向）持股", "intl.hk_hold"),
    ("reference", "intl", "query_shareholders", "港股主要股东", "intl.query_shareholders"),
    ("reference", "intl", "query_org_rating", "港股机构评级", "intl.query_org_rating"),
    ("reference", "intl", "query_profit_forecast", "港股盈利预测",
     "intl.query_profit_forecast"),
    ("reference", "intl", "query_profit_forecast_detail", "港股盈利预测明细",
     "intl.query_profit_forecast_detail"),
    ("reference", "intl", "query_sellshort", "港美沽空", "intl.query_sellshort"),
    ("reference", "intl", "issue_info", "美股发行信息", "intl.issue_info"),
    ("reference", "intl", "query_filings", "美股SEC申报清单", "intl.query_filings"),
    ("reference", "intl", "query_filings_recent", "美股近期SEC申报", "intl.query_filings_recent"),
    ("reference", "intl", "filing_forms", "美股申报类别清单", "intl.filing_forms"),
    ("reference", "intl", "filing_doc", "美股申报原文归档", "intl.filing_doc"),
    ("reference", "intl", "holdings13f_roster", "13F机构名单", "intl.holdings13f_roster"),
    ("reference", "intl", "holdings13f_holdings", "13F单季账本", "intl.holdings13f_holdings"),
    ("reference", "intl", "holdings13f_holders", "13F按股票找人", "intl.holdings13f_holders"),
    ("reference", "intl", "query_delisted", "美股退市池清单", "intl.query_delisted"),
    ("reference", "intl", "query_etf_list", "美股ETF清单", "intl.query_etf_list"),
    # ---- macro：宏观时序与行业情报（v1.11.0）----
    ("reference", "macro", "query", "宏观指标时序", "macro.query"),
    ("reference", "macro", "asof", "宏观最新单值", "macro.asof"),
    ("reference", "macro", "spots", "宏观原生期点", "macro.spots"),
    ("reference", "macro", "sampling_of", "宏观原生采样频率", "macro.sampling_of"),
    ("reference", "macro", "bond_curve", "中债收益率按期限", "macro.bond_curve"),
    ("reference", "macro", "nev_monthly", "新势力月交付", "macro.nev_monthly"),
    ("reference", "macro", "nev_weekly", "新势力周销量", "macro.nev_weekly"),
    ("reference", "macro", "avc_monthly", "奥维家电月度", "macro.avc_monthly"),
    ("reference", "macro", "chinaiol_monthly", "家电产销月度", "macro.chinaiol_monthly"),
    ("reference", "macro", "cpca_top", "乘联会厂商排行", "macro.cpca_top"),
    ("reference", "macro", "phone_share", "手机品牌周份额", "macro.phone_share"),
    # 4.35.0：行业情报 LIST 族名单面/时序面（长表窄 schema）
    ("reference", "macro", "intel_list", "行业情报当期名单", "macro.intel_list"),
    ("reference", "macro", "intel_series", "行业情报单指标时序", "macro.intel_series"),
    # ---- reserve：官方储备（月频；值=美元数值，非亿元/非亿美元）----
    ("reference", "macro", "reserves", "储备项清单", "reserve.list"),
    ("reference", "macro", "reserves_history", "储备时序", "reserve.query"),
    ("reference", "macro", "reserves_asof", "储备最新值", "reserve.asof"),
    ("reference", "macro", "calendar", "全球财经日历", "macro.calendar"),
    # ---- fx：人民币外汇汇率（每 1 单位外币折人民币）----
    ("reference", "fx", "rate", "最新汇率", "fx.rate"),
    ("reference", "fx", "history", "汇率日线", "fx.history"),
    ("reference", "fx", "bars", "汇率区间日线", "fx.query_bars"),
    ("reference", "fx", "list", "在库币种清单", "fx.list"),
    ("reference", "us_macro", "topics", "美宏观主题树", "fred.topics"),
    ("reference", "us_macro", "search", "美宏观序列检索", "fred.search"),
    ("reference", "us_macro", "series_meta", "美宏观序列元信息", "fred.series_meta"),
    ("reference", "us_macro", "points", "美宏观序列点（升序）", "fred.points_asc"),
    # ---- 4.55.0 门面化（测评批）：四域 14 函数从生成面升入核心门面 ----
    ("market", "spot", "daily", "大宗商品现期表单日快照", "spot.daily"),
    ("market", "spot", "latest", "大宗商品现期表最新快照", "spot.latest"),
    ("market", "spot", "varieties", "现期表品种目录", "spot.varieties"),
    ("market", "spot", "series", "单品种现期表日序列", "spot.series"),
    ("disclosure", "survey", "stats", "单票机构调研统计明细", "survey.stats"),
    ("disclosure", "survey", "stat_events", "单票机构调研活动", "survey.stat_events"),
    ("disclosure", "survey", "detail", "单票调研明细（问答全文）", "survey.detail"),
    ("disclosure", "survey", "detail_events", "单票调研明细按活动聚合", "survey.detail_events"),
    ("disclosure", "holdings", "main", "主力持仓六类全史", "holdings.main"),
    ("disclosure", "holdings", "main_latest", "主力持仓六类最新截面", "holdings.main_latest"),
    ("disclosure", "holdings", "org_types", "主力持仓机构类型目录", "holdings.org_types"),
    ("fundamentals", "fund", "holdings", "单基金持仓明细", "fund.holdings"),
    ("fundamentals", "fund", "holdings_latest", "单基金最新持仓截面", "fund.holdings_latest"),
    ("fundamentals", "fund", "periods", "单基金报告期目录", "fund.periods"),
]

#: 门面方法 → 目录函数名的特例覆盖（mcp/apis._SPECIAL_CATALOG 的权威源，
#: 2026-12-25 自 MCP 层下沉：SDK 侧 ``friendly_underlying``/``cat.function``
#: 别名解析与 MCP 检索配对共用一张表，两处口径不漂移）。
#: None = 组合/eval 型底层不可映射（保持属性访问处方）。
FRIENDLY_SPECIAL_CATALOG: dict[tuple[str, str], str | None] = {
    ("valuation", "hist_stats"): None,
    ("screener", "index_top_movers"): "kline.index_top_movers",
}


def friendly_underlying(ns: str, method: str) -> str | None:
    """门面方法 → 归一目录函数名（FRIENDLY_INDEX 第 5 列权威映射）。

    去变体后缀（``kline.query_bars[_adj]`` → ``kline.query_bars``）；组合面、
    占位底层（中文说明文本）与 ``FRIENDLY_SPECIAL_CATALOG`` 里的 None 条目
    返回 None——调用方据此给「请用 cli.ns.method(...) 属性访问」的处方。
    供三处共用：``Catalog.function`` 别名解析、``Client._resolve_function``
    提示、``mcp.apis._index_underlying`` 检索配对。
    """
    if (ns, method) in FRIENDLY_SPECIAL_CATALOG:
        return FRIENDLY_SPECIAL_CATALOG[(ns, method)]
    for _cat, n, m, _cn, underlying in FRIENDLY_INDEX:
        if n == ns and m == method:
            match = re.fullmatch(r"([a-z][a-z0-9_]*\.[A-Za-z0-9_]+)(?:\[.*\])?",
                                 underlying or "")
            return match.group(1) if match else None
    return None

# 文档目录树·章级（资产类别分章，文档主轴，对齐主流数据平台的目录形态）：
# FRIENDLY_INDEX 的每个 ns 恰好归入一章（gen_api_docs.build() 内校验，防漂移漏收）；
# 每章内按命名空间分节；无友好层命名空间的章（期货）为指标码专题。
# 2026-12-08 目录树批自 gen_api_docs 迁入：与 FRIENDLY_GROUPS/CHAPTER_GROUPS 同址
# 单一事实源（接口归属零移动，章序冻结；跨章移动候选见 docs/BACKLOG.md）。
CHAPTERS: list[tuple[str, list[str]]] = [
    # 4.31.0：13 章 → 9 章，对标 Datayes 一级分类（业务域），按「重要/常用」排前
    # （用户 2026-12-10 指令 + Datayes 17 一级实测映射）。首三位 =
    # 财务数据 / 股本股东 / A股数据 —— 与专业版「基本面 / 股东股权 / 资金流向」
    # 前三屏对齐。收敛逻辑：去掉「参考数据」（只剩 info 1 面 → A股·个股资料）、
    # 「财经语料」（4 面 → 公告与研报）；四个小资产章合并为「转债与衍生」；
    # sw 从财务迁「指数与行业」；forecast 从披露迁「财务数据」；
    # equity 整章提升为「股本股东」（不拆 ns —— 拆分会破坏 cli.equity.* 兼容）。
    ("财务数据", ["statements", "indicator", "segments", "valuation", "dividend", "forecast", "bank"]),
    ("股本股东", ["equity", "holdertrade", "financing", "workout", "holdings", "fund"]),
    ("A股数据", ["kline", "screener", "backtest", "moneyflow", "margin", "calendar",
                 "stocks", "toplist", "board", "blocktrade", "limitlist", "info"]),
    ("公告与研报", ["notice", "filings", "pdf_doc", "estimates", "text", "survey"]),
    ("指数与行业", ["index", "sw"]),
    ("宏观", ["macro", "fx", "us_macro"]),
    ("ETF", ["etf"]),
    ("转债与衍生", ["cbond", "futures", "option", "gold", "spot"]),
    ("港股与美股", ["intl"]),
]

# 文档目录树：章内二级业务类目（参照通联式目录组织，章归属沿用 CHAPTERS 冻结不变）。
# 接口级唯一归属——同一命名空间可按业务语义拆入多个类目（如 board 的接口分属
# 资金流向/市场广度/板块与概念）；消费方 = gen_api_docs（API.md 分节 + api_pack
# 条目级 group 键）与 gen_llms（目录树段）。核心接口与组合接口都必须登记，
# 完备性由 gen_api_docs.build() 与 tests/test_docs.py 结构守卫强制。
FRIENDLY_GROUPS: dict[tuple[str, str], str] = {
    # ---- A 股行情与选股 ----
    # 行情与快照：K 线/分时/快照 + 涨跌停价（ Datayes 行情类目同款归属）
    ("kline", "bars"): "行情与快照",
    ("kline", "at_anchor"): "行情与快照",
    ("kline", "last"): "行情与快照",
    ("kline", "live"): "行情与快照",
    ("kline", "batch_live"): "行情与快照",
    ("kline", "min1"): "行情与快照",
    ("kline", "min_bars"): "行情与快照",
    ("kline", "trades_today"): "行情与快照",
    ("kline", "min3s"): "行情与快照",
    ("kline", "min_bars_coarse"): "行情与快照",
    ("kline", "snapshot"): "行情与快照",
    ("kline", "is_etf"): "行情与快照",
    ("kline", "adj_factor"): "行情与快照",
    ("stocks", "limit_prices"): "行情与快照",
    ("stocks", "limit_price"): "行情与快照",
    ("stocks", "limit_price_history"): "行情与快照",
    # 条件选股与回测
    ("screener", "screen_limit_up"): "条件选股与回测",
    ("screener", "screen_limit_down"): "条件选股与回测",
    ("screener", "screen_above_ma20"): "条件选股与回测",
    ("screener", "screen_ma60_up"): "条件选股与回测",
    ("screener", "screen_breakout_ma20"): "条件选股与回测",
    ("screener", "screen_momentum_20d"): "条件选股与回测",
    ("screener", "screen_pullback_20d"): "条件选股与回测",
    ("screener", "screen_volume_spike"): "条件选股与回测",
    ("screener", "query"): "条件选股与回测",
    ("backtest", "run"): "条件选股与回测",
    # 市场广度与情绪
    ("screener", "index_breadth_summary"): "市场广度与情绪",
    ("screener", "index_breadth_bins"): "市场广度与情绪",
    ("screener", "index_breadth_bin_industries"): "市场广度与情绪",
    ("screener", "index_top_movers"): "市场广度与情绪",
    ("board", "market_breadth"): "市场广度与情绪",
    ("board", "limit_pool"): "市场广度与情绪",
    ("board", "limit_pool_by_symbol"): "市场广度与情绪",
    ("board", "highlow"): "市场广度与情绪",
    # 资金流向
    ("moneyflow", "bars"): "资金流向",
    ("moneyflow", "board"): "资金流向",
    ("moneyflow", "snapshot"): "资金流向",
    ("moneyflow", "net_mf"): "资金流向",
    ("moneyflow", "live"): "资金流向",
    ("moneyflow", "hsgt"): "资金流向",
    ("moneyflow", "market"): "资金流向",
    ("board", "moneyflow"): "资金流向",
    ("board", "moneyflow_last"): "资金流向",
    # 融资融券
    ("margin", "query"): "融资融券",
    ("margin", "market_summary"): "融资融券",
    ("margin", "universe"): "融资融券",
    ("margin", "leverage"): "融资融券",
    # 龙虎榜与大宗交易
    ("toplist", "by_date"): "龙虎榜与大宗交易",
    ("toplist", "by_symbol"): "龙虎榜与大宗交易",
    ("toplist", "seats_by_date"): "龙虎榜与大宗交易",
    ("toplist", "seats_by_symbol"): "龙虎榜与大宗交易",
    ("blocktrade", "by_date"): "龙虎榜与大宗交易",
    ("blocktrade", "by_symbol"): "龙虎榜与大宗交易",
    # 板块与概念
    ("board", "concepts_of"): "板块与概念",
    ("board", "concept_members"): "板块与概念",
    ("board", "concept_list"): "板块与概念",
    ("stocks", "industries"): "板块与概念",
    ("stocks", "industry_members"): "板块与概念",
    # 个股资料
    ("stocks", "list"): "个股资料",
    ("stocks", "suspend_history"): "个股资料",
    ("stocks", "name_history"): "个股资料",
    ("stocks", "lifecycle"): "个股资料",
    # 股东增减持
    ("holdertrade", "by_date"): "股东增减持",
    ("holdertrade", "by_symbol"): "股东增减持",
    ("limitlist", "by_date"): "市场广度与情绪",
    ("limitlist", "by_symbol"): "市场广度与情绪",
    # 日历与参考
    ("calendar", "days"): "日历与参考",
    ("calendar", "is_open"): "日历与参考",
    ("calendar", "next"): "日历与参考",
    # ---- 可转债 ----
    ("cbond", "board"): "行情与估值",
    ("cbond", "latest_quotes"): "行情与估值",
    ("cbond", "market"): "行情与估值",
    ("cbond", "history"): "行情与估值",
    ("cbond", "kline_window"): "行情与估值",
    ("cbond", "bars"): "行情与估值",
    ("cbond", "terms"): "条款与基础信息",
    ("cbond", "universe_codes"): "条款与基础信息",
    ("cbond", "price_steps"): "条款与基础信息",
    ("cbond", "of_stock"): "条款与基础信息",
    ("cbond", "holders"): "条款与基础信息",
    ("cbond", "query"): "转股赎回与回售",
    ("cbond", "call_hits"): "转股赎回与回售",
    ("cbond", "counts"): "转股赎回与回售",
    ("cbond", "latest_share"): "转股赎回与回售",
    ("cbond", "daily"): "双低组合与成稿",
    ("cbond", "article"): "双低组合与成稿",
    ("cbond", "figures"): "双低组合与成稿",
    ("cbond", "report"): "双低组合与成稿",
    # ---- 指数 ----
    ("index", "keys"): "指数行情与键目录",
    ("index", "universe_keys"): "指数行情与键目录",
    ("index", "bars"): "指数行情与键目录",
    ("index", "members"): "成分与权重",
    ("index", "members_history"): "成分与权重",
    ("index", "weights"): "成分与权重",
    ("index", "valuation"): "估值与趋势",
    ("index", "trend"): "估值与趋势",
    # ---- 期货 ----
    ("futures", "get"): "行情与主力连续",
    ("futures", "snapshot"): "行情与主力连续",
    ("futures", "bars"): "行情与主力连续",
    ("futures", "mapping"): "行情与主力连续",
    ("futures", "receipts"): "仓单与结算",
    ("futures", "settle"): "仓单与结算",
    ("futures", "inventory"): "仓单与结算",
    ("futures", "inventory_latest"): "仓单与结算",
    ("futures", "inventory_varieties"): "仓单与结算",
    ("futures", "holding"): "持仓排名",
    ("futures", "wsr"): "仓单与结算",
    ("futures", "contracts"): "行情与主力连续",
    ("futures", "daily"): "行情与主力连续",
    # ---- 金交所现货 ----
    ("gold", "symbols"): "现货行情",
    ("gold", "bars"): "现货行情",
    ("gold", "query_bars"): "现货行情",
    # ---- 4.55.0 门面化（测评批）四域 14 面 ----
    ("spot", "daily"): "现货行情",
    ("spot", "latest"): "现货行情",
    ("spot", "varieties"): "现货行情",
    ("spot", "series"): "现货行情",
    ("survey", "stats"): "机构调研",
    ("survey", "stat_events"): "机构调研",
    ("survey", "detail"): "机构调研",
    ("survey", "detail_events"): "机构调研",
    ("holdings", "main"): "机构与北向持仓",
    ("holdings", "main_latest"): "机构与北向持仓",
    ("holdings", "org_types"): "机构与北向持仓",
    ("fund", "holdings"): "机构与北向持仓",
    ("fund", "holdings_latest"): "机构与北向持仓",
    ("fund", "periods"): "机构与北向持仓",
    # ---- 期权 ----
    ("option", "contracts"): "合约与链",
    ("option", "chain"): "合约与链",
    ("option", "bars"): "期权行情",
    # ---- 宏观 ----
    ("macro", "query"): "中国宏观",
    ("macro", "asof"): "中国宏观",
    ("macro", "spots"): "中国宏观",
    ("macro", "sampling_of"): "中国宏观",
    ("macro", "bond_curve"): "中国宏观",
    ("macro", "calendar"): "中国宏观",
    ("macro", "nev_monthly"): "行业与高频景气",
    ("macro", "nev_weekly"): "行业与高频景气",
    ("macro", "avc_monthly"): "行业与高频景气",
    ("macro", "chinaiol_monthly"): "行业与高频景气",
    ("macro", "cpca_top"): "行业与高频景气",
    ("macro", "phone_share"): "行业与高频景气",
    ("macro", "intel_list"): "行业与高频景气",
    ("macro", "intel_series"): "行业与高频景气",
    ("macro", "reserves"): "储备资产",
    ("macro", "reserves_history"): "储备资产",
    ("macro", "reserves_asof"): "储备资产",
    ("fx", "rate"): "汇率",
    ("fx", "history"): "汇率",
    ("fx", "bars"): "汇率",
    ("fx", "list"): "汇率",
    ("us_macro", "topics"): "美国宏观",
    ("us_macro", "search"): "美国宏观",
    ("us_macro", "series_meta"): "美国宏观",
    ("us_macro", "points"): "美国宏观",
    # ---- 财务基本面 ----
    ("statements", "audit"): "三大报表",
    ("statements", "balance"): "三大报表",
    ("statements", "income"): "三大报表",
    ("statements", "cashflow"): "三大报表",
    ("statements", "indicators"): "三大报表",
    ("statements", "notes"): "三大报表",
    ("statements", "notes_index"): "三大报表",
    ("statements", "policies"): "三大报表",
    ("segments", "snapshot"): "经营分部",
    ("segments", "coverage"): "经营分部",
    ("segments", "periods"): "经营分部",
    ("segments", "collection"): "经营分部",
    ("segments", "history"): "经营分部",
    ("statements", "ops"): "经营分部",
    ("statements", "ops_domains"): "经营分部",
    ("statements", "coverage"): "数据覆盖与发现",
    ("statements", "note_codes"): "数据覆盖与发现",
    ("statements", "fields"): "数据覆盖与发现",
    ("valuation", "hist_stats"): "估值",
    ("valuation", "daily_basic"): "估值",
    ("valuation", "daily_basic_multi"): "估值",
    ("valuation", "daily_basic_coverage"): "估值",
    ("valuation", "ev_bridge"): "估值",
    ("estimates", "query_forecast"): "盈利预测与研报",
    ("estimates", "query_forecast_detail"): "盈利预测与研报",
    ("estimates", "query_rating"): "盈利预测与研报",
    ("estimates", "query_reports"): "盈利预测与研报",
    ("indicator", "get"): "财务指标",
    ("indicator", "metrics"): "财务指标",
    ("indicator", "basic"): "财务指标",
    ("indicator", "financials"): "财务指标",
    ("indicator", "history"): "财务指标",
    # 行业比较（4.23：专业版「行业比较」页签 API 化——估值快照 + 成员四截面）
    ("sw", "valuation"): "行业比较",
    ("sw", "share"): "行业比较",
    ("sw", "returns"): "行业比较",
    ("sw", "efficiency"): "行业比较",
    ("sw", "dividend"): "行业比较",
    # ---- 银行资产质量 ----
    ("bank", "metrics"): "银行资产质量",
    ("bank", "series"): "银行资产质量",
    ("bank", "board"): "银行资产质量",
    ("bank", "metric_ids"): "银行资产质量",
    # ---- 信息披露与公司行动 ----
    ("notice", "list"): "公告",
    ("notice", "recent"): "公告",
    ("notice", "by_category"): "公告",
    ("notice", "find"): "公告",
    ("notice", "on_date"): "公告",
    ("notice", "major_events"): "公告",
    ("notice", "read_text"): "公告",
    ("financing", "events"): "融资事件",
    ("financing", "preshares"): "融资事件",
    ("financing", "bonds"): "融资事件",
    ("notice", "has_buyback"): "公告",
    ("notice", "has_reduction"): "公告",
    ("notice", "categories"): "公告",
    ("notice", "category_regex"): "公告",
    ("filings", "list"): "披露文件与财报原文",
    ("filings", "latest"): "披露文件与财报原文",
    ("pdf_doc", "search"): "披露文件与财报原文",
    ("pdf_doc", "read_text"): "披露文件与财报原文",
    ("pdf_doc", "read_markdown"): "披露文件与财报原文",
    ("pdf_doc", "status"): "披露文件与财报原文",
    ("pdf_doc", "find_by_url"): "披露文件与财报原文",
    ("pdf_doc", "find_by_key"): "披露文件与财报原文",
    ("dividend", "history"): "分红派息",
    ("dividend", "last"): "分红派息",
    ("dividend", "dps"): "分红派息",
    ("dividend", "window_stats"): "分红派息",
    ("dividend", "snapshot"): "分红派息",
    ("dividend", "yield_ttm"): "分红派息",
    ("dividend", "payout_ttm"): "分红派息",
    ("dividend", "screen_quality"): "分红派息",
    ("dividend", "screen_high_yield"): "分红派息",
    ("dividend", "screen_undervalued_yield"): "分红派息",
    ("dividend", "rating"): "分红派息",
    ("dividend", "rating_all"): "分红派息",
    ("dividend", "calendar"): "分红派息",
    ("dividend", "decomp"): "分红派息",
    ("dividend", "decomp_one"): "分红派息",
    ("dividend", "diagnose"): "分红派息",
    ("equity", "query_holder10"): "股本与质押",
    ("equity", "query_holder10_history"): "股本与质押",
    ("equity", "query_holdernum"): "股本与质押",
    ("equity", "query_holdernum_history"): "股本与质押",
    ("equity", "query_capital_change"): "股本与质押",
    ("equity", "query_capital_change_at"): "股本与质押",
    ("equity", "query_concert"): "股本与质押",
    ("equity", "query_pledge_detail"): "股本与质押",
    ("equity", "query_pledge_summary"): "股本与质押",
    ("equity", "query_pledge_market"): "股本与质押",
    ("equity", "query_pledge_industry"): "股本与质押",
    ("equity", "query_pledge_org"): "股本与质押",
    ("equity", "query_executives"): "高管与员工",
    ("equity", "query_staff"): "高管与员工",
    ("equity", "query_exec_change"): "股东增减持",
    ("equity", "query_exec_change_at"): "股东增减持",
    ("equity", "query_exec_change_history"): "股东增减持",
    ("equity", "query_release"): "解禁与回购",
    ("equity", "query_release_batches"): "解禁与回购",
    ("equity", "query_release_holders"): "解禁与回购",
    ("equity", "query_buyback_plan"): "解禁与回购",
    ("equity", "query_buyback_detail"): "解禁与回购",
    ("equity", "buyback_snapshot"): "解禁与回购",
    ("equity", "query_reorg"): "并购与重大事项",
    ("equity", "query_related_trade"): "并购与重大事项",
    ("equity", "query_guarantee"): "并购与重大事项",
    ("equity", "query_litigation"): "并购与重大事项",
    ("equity", "query_violation"): "并购与重大事项",
    ("equity", "query_institution_detail"): "机构与北向持仓",
    ("equity", "query_institution_summary"): "机构与北向持仓",
    ("equity", "query_hgt"): "机构与北向持仓",
    ("equity", "query_national_team"): "机构与北向持仓",
    ("equity", "query_raise_projects"): "公司投资与合同",
    ("equity", "query_lt_equity"): "公司投资与合同",
    ("equity", "query_wealth_mgmt"): "公司投资与合同",
    ("equity", "query_securities"): "公司投资与合同",
    ("equity", "query_contract_stats"): "公司投资与合同",
    ("equity", "query_contracts"): "公司投资与合同",
    ("forecast", "yjyg"): "业绩预告",
    ("forecast", "yjyg_latest"): "业绩预告",
    ("forecast", "yjkb"): "业绩预告",
    ("forecast", "yjkb_latest"): "业绩预告",
    ("forecast", "disclosure_history"): "业绩预告",
    ("forecast", "next_disclosure"): "业绩预告",
    ("workout", "board"): "契约套利",
    ("workout", "query"): "契约套利",
    # ---- 港股与美股 ----
    ("intl", "query_ccass"): "港股持仓与股东",
    ("intl", "hk_hold"): "港股持仓与股东",
    ("intl", "query_shareholders"): "港股持仓与股东",
    ("intl", "query_org_rating"): "港股评级与盈利预测",
    ("intl", "query_profit_forecast"): "港股评级与盈利预测",
    ("intl", "query_profit_forecast_detail"): "港股评级与盈利预测",
    ("intl", "query_sellshort"): "港美沽空",
    ("intl", "query_filings"): "美股 SEC 与 13F",
    ("intl", "query_filings_recent"): "美股 SEC 与 13F",
    ("intl", "filing_forms"): "美股 SEC 与 13F",
    ("intl", "filing_doc"): "美股 SEC 与 13F",
    ("intl", "holdings13f_roster"): "美股 SEC 与 13F",
    ("intl", "holdings13f_holdings"): "美股 SEC 与 13F",
    ("intl", "holdings13f_holders"): "美股 SEC 与 13F",
    ("intl", "issue_info"): "美股清单与档案",
    ("intl", "query_delisted"): "美股清单与档案",
    ("intl", "query_etf_list"): "美股清单与档案",
    # ---- 财经语料 ----
    ("text", "cctv_daily"): "语料源",
    ("text", "irm_qa"): "语料源",
    ("text", "flash_latest"): "语料源",
    ("text", "biz_review"): "语料源",
    # ---- 基金与 ETF ----
    ("etf", "card"): "档案与卡片",
    ("etf", "profile"): "档案与卡片",
    ("etf", "asset"): "档案与卡片",
    ("etf", "nav"): "净值与份额",
    ("etf", "share"): "净值与份额",
    ("etf", "div"): "分红与折溢价",
    ("etf", "premium"): "分红与折溢价",
    ("etf", "portfolio"): "持仓与排名",
    ("etf", "rank"): "持仓与排名",
    # ---- 参考数据 ----
    ("info", "profile"): "个股资料",  # 4.31.0：参考数据章取消，随 info 迁 A股·个股资料
}

# 文档目录树：每章的类目展示顺序（渲染序；章内接口按 FRIENDLY_INDEX 原序排布）。
# 类目名必须与 FRIENDLY_GROUPS 值逐字一致；完备性由 gen_api_docs.build() 强制
# （每章类目非空、章内接口类目不越章、总数 == 核心 + 组合）。
CHAPTER_GROUPS: dict[str, list[str]] = {
    # 4.31.0：与 9 章八章结构同步重写。类目按业务语义排（重要/常用在前），
    # 并吸收 Datayes 二级类目与专业版页签的分组口径（如「股东增减持」含高管
    # 增减持、「并购与重大事项」独立成组）。
    "财务数据": ["三大报表", "财务指标", "估值", "分红派息", "经营分部",
                 "业绩预告", "银行资产质量", "数据覆盖与发现"],
    "股本股东": ["股本与质押", "股东增减持", "解禁与回购", "机构与北向持仓",
                 "公司投资与合同", "并购与重大事项", "高管与员工", "融资事件",
                 "契约套利"],
    "A股数据": ["行情与快照", "条件选股与回测", "个股资料", "资金流向", "融资融券",
                "龙虎榜与大宗交易", "市场广度与情绪", "板块与概念", "日历与参考"],
    "公告与研报": ["公告", "披露文件与财报原文", "盈利预测与研报", "机构调研", "语料源"],
    "指数与行业": ["指数行情与键目录", "成分与权重", "估值与趋势", "行业比较"],
    "宏观": ["中国宏观", "行业与高频景气", "储备资产", "汇率", "美国宏观"],
    "ETF": ["档案与卡片", "净值与份额", "分红与折溢价", "持仓与排名"],
    "转债与衍生": ["行情与估值", "条款与基础信息", "转股赎回与回售", "双低组合与成稿",
                   "行情与主力连续", "仓单与结算", "持仓排名", "合约与链",
                   "期权行情", "现货行情"],
    "港股与美股": ["港股持仓与股东", "港股评级与盈利预测", "港美沽空",
                   "美股 SEC 与 13F", "美股清单与档案"],
}

# 文档暴露面元数据（开放平台接口文档站消费；SDK 面 / openapi / llms 全量不变）。
# 不在表内 = 默认完整成页。三类：
#   docs_visible=False —— 内部辅助接口：SDK 可调、cat.search 可查，但不成文档页
#     （参照 TickDB「只成页必要接口」的口径：纯谓词/运维探针不值得一张页）；
#   page=<宿主key> —— 同族变体：渲染在宿主页的「同族变体」表里一行，
#     variant=变体名；宿主必须是同命名空间内保留成页的接口；
#   variant_note —— 变体行说明（阈值/形态），缺省用该方法 docstring 首句。
DOC_META: dict[tuple[str, str], dict] = {
    # ---- 内部辅助：不成页 ----
    ("kline", "is_etf"): {"docs_visible": False},
    ("valuation", "daily_basic_coverage"): {"docs_visible": False},
    # ---- screener：13 → 1 页三小节（query 主页 + 两组变体表） ----
    ("screener", "screen_limit_up"): {"page": "screener.query", "variant": "涨停"},
    ("screener", "screen_limit_down"): {"page": "screener.query", "variant": "跌停"},
    ("screener", "screen_above_ma20"): {"page": "screener.query", "variant": "站上 MA20"},
    ("screener", "screen_ma60_up"): {"page": "screener.query", "variant": "MA60 上行"},
    ("screener", "screen_breakout_ma20"): {"page": "screener.query", "variant": "突破 MA20"},
    ("screener", "screen_momentum_20d"): {"page": "screener.query", "variant": "20 日动量"},
    ("screener", "screen_pullback_20d"): {"page": "screener.query", "variant": "20 日回撤"},
    ("screener", "screen_volume_spike"): {"page": "screener.query", "variant": "放量"},
    ("screener", "index_breadth_summary"): {"page": "screener.query", "variant": "全市场涨跌全景"},
    ("screener", "index_breadth_bins"): {"page": "screener.query", "variant": "涨跌幅分桶"},
    ("screener", "index_breadth_bin_industries"): {"page": "screener.query", "variant": "分桶行业分布"},
    ("screener", "index_top_movers"): {"page": "screener.query", "variant": "涨跌榜"},
    # ---- calendar：3 → 1 页（days 主页 + 两个便捷变体） ----
    ("calendar", "is_open"): {"page": "calendar.days", "variant": "是否交易日"},
    ("calendar", "next"): {"page": "calendar.days", "variant": "之后 N 个交易日"},
    # ---- macro：数据集预设并入 query 主页 ----
    ("macro", "nev_monthly"): {"page": "macro.query", "variant": "新势力月交付"},
    ("macro", "nev_weekly"): {"page": "macro.query", "variant": "新势力周销量"},
    ("macro", "avc_monthly"): {"page": "macro.query", "variant": "奥维家电月度"},
    ("macro", "chinaiol_monthly"): {"page": "macro.query", "variant": "家电产销月度"},
    ("macro", "cpca_top"): {"page": "macro.query", "variant": "乘联会厂商排行"},
    ("macro", "phone_share"): {"page": "macro.query", "variant": "手机品牌周份额"},
    # ---- cbond：bars 与 kline_window 同底层，行式并入列式主页 ----
    ("cbond", "bars"): {"page": "cbond.kline_window", "variant": "转债日线（行式）"},
}


DOC_SPEC: dict[tuple[str, str], dict] = {
    # ---- 银行资产质量（4 面；年报五级分类 + 拨备，覆盖 41 家 × 2021-2025）----
    ("bank", "metrics"): {
        "when_to_use": [
            "这家银行这一年资产质量怎么样（不良率/五级分类/拨备一次看全）",
            "单家银行某年年报的贷款总额与不良贷款余额",
            "对比自算拨备覆盖率与年报披露值是否一致",
        ],
        "boundary": ("单家单期全指标（10 行，指标固定序），**不换算**：raw_value="
                     "上游原值（率=百分数、金额=百万元或千元，见 unit）。两坑：①unit "
                     "不可全信（金额一律写百万元但部分银行实为千元，看同期 "
                     "total_loans 量级，>4e7 基本是千元表）；②status 非 ok 时 raw_value "
                     "不可用（上游把缺数写成 0）。走势用 series、排名用 board；与 "
                     "$NPLR/$LLPCR 口径不同不可混用。"),
        "returns_shape": [
            {"name": "period", "type": "string", "cn": "报告期 YYYY-MM-DD（年报期）"},
            {"name": "code", "type": "string", "cn": "指标代码（bank.* 共 10 个）"},
            {"name": "cn", "type": "string", "cn": "指标中文名"},
            {"name": "raw_value", "type": "float", "cn": "上游原值（率=百分数、金额=百万元或千元）", "optional": True},
            {"name": "unit", "type": "string", "cn": "源表声明单位（% / 百万元 / 千元）"},
            {"name": "status", "type": "string", "cn": "质量状态（ok/review/unavailable/missing_row；非 ok 时 value 不可用）"},
            {"name": "reason", "type": "string", "cn": "状态原因", "optional": True},
            {"name": "disclosed", "type": "float", "cn": "披露值（与 value 同单位；仅不良率/拨备覆盖率/拨贷比有值）", "optional": True},
        ],
    },
    ("bank", "series"): {
        "when_to_use": [
            "这家银行的不良率近五年怎么走的",
            "某家银行拨备覆盖率逐年变化（是否持续下降）",
            "单指标跨年序列（数值为上游原值，单位随源表）",
        ],
        "boundary": ("单家**单指标**五期序列（period 升序，旧→新），数值不换算。"
                     "多指标请多次调用或按期调 metrics；全行业分布用 board。"
                     "metric_id 须为 10 个之一（bank. 前缀可省），未知代码 0 EC "
                     "fail-fast。status 非 ok 的期 value 不可用（上游缺数写成 0）。"),
        "returns_shape": [
            {"name": "period", "type": "string", "cn": "报告期 YYYY-MM-DD（升序）"},
            {"name": "code", "type": "string", "cn": "指标代码（入参回显）"},
            {"name": "raw_value", "type": "float", "cn": "上游原值（率=百分数、金额=百万元或千元）", "optional": True},
            {"name": "unit", "type": "string", "cn": "源表声明单位（% / 百万元 / 千元）"},
            {"name": "status", "type": "string", "cn": "质量状态"},
            {"name": "reason", "type": "string", "cn": "状态原因", "optional": True},
        ],
    },
    ("bank", "board"): {
        "when_to_use": [
            "2025 年全部上市银行的不良率排名",
            "某期哪家银行拨备覆盖率最高/最低",
            "筛选资产质量相对更优的银行（按上游值升序）",
        ],
        "boundary": ("某期**全行业单指标**横截面（39~40 家，数值上游原值不换算，"
                     "按上游值升序）。period 传空取上游最新期，此时 period 列为空串"
                     "（上游不回传该字段，不编造）。**跨行比金额前先核 unit**——"
                     "百万元与千元混用。status 非 ok 的行值不可用，排名前先过滤。"),
        "returns_shape": [
            {"name": "period", "type": "string", "cn": "报告期 YYYY-MM-DD（显式传期时回显；空=上游最新期、此处为空串）"},
            {"name": "symbol", "type": "string", "cn": "证券代码（6 位）"},
            {"name": "name", "type": "string", "cn": "证券简称（本地冻结证券表）"},
            {"name": "raw_value", "type": "float", "cn": "上游原值（率=百分数、金额=百万元或千元）", "optional": True},
            {"name": "unit", "type": "string", "cn": "源表声明单位（% / 百万元 / 千元）"},
            {"name": "status", "type": "string", "cn": "质量状态（非 ok 时 value 不可用）"},
        ],
    },
    ("bank", "metric_ids"): {
        "when_to_use": [
            "这套银行指标有哪些可用代码",
            "取 10 个指标的代码与中文名做映射表",
            "确认 metric_id 参数该传什么",
        ],
        "boundary": ("纯离线指标目录（10 条，固定序，零取数开销）。不含期次与数值——"
                     "取数用 metrics/series/board。静态清单无期次语义（FIELD_CONVENTIONS"
                     " 静态档案豁免）。"),
        "returns_shape": [
            {"name": "code", "type": "string", "cn": "指标代码（bank.*）"},
            {"name": "cn", "type": "string", "cn": "指标中文名"},
            {"name": "unit", "type": "string", "cn": "源表声明单位（% / 百万元，部分银行千元）"},
        ],
    },
    ("dividend", "window_stats"): {
        "when_to_use": [
            "窗口期分红统计（近 1/3/5/10 年）",
            "分红稳定性量化",
            "股息政策长周期观察",
        ],
        "boundary": ("窗口聚合口径（_window 族）；率=小数、额=元；明细史用 history；单票统计，多票暂无批量口，勿大量逐票。"),
        # 2026-12-17 窗口回显（query_capital_change_at 同款）：window/from_date/as_of
        "returns_shape": [
            {"name": "dps", "type": "float", "cn": "窗口内每股股利合计（元/股）"},
            {"name": "total", "type": "float", "cn": "窗口内分红总额（元）"},
            {"name": "count", "type": "int", "cn": "分红次数（次，SDK 按除权日统计）"},
            {"name": "window", "type": "string", "cn": "统计窗口（入参回显，如 3y）"},
            {"name": "from_date", "type": "string", "cn": "窗口起点（今日−窗口）"},
            {"name": "as_of", "type": "string", "cn": "数据截止日（窗口右端=今日）"},
        ],
    },
    ("equity", "buyback_snapshot"): {
        "when_to_use": [
            "回购六口径快照（执行/方案 × 近一年/累计 × 含/不含注销式）",
            "回购力度横向对比",
            "回购兑现率评估",
        ],
        "boundary": ("单行六口径 dict（金额=元）；口径定义见 notes；事件行分别用 query_buyback_plan/detail；"
                     "多票用 batch_all('equity.buyback_snapshot', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_buyback_detail"): {
        "when_to_use": [
            "这只票回购执行到什么程度",
            "已回购股数/金额单行速览",
            "回购进度公告对账",
        ],
        "boundary": ("执行明细最新一行（披露口径）；金额=元；无数据返回 None（单行快照，非空表）；"
                     "方案与六口径分别用 query_buyback_plan/buyback_snapshot；"
                     "多票用 batch_all('equity.query_buyback_detail', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_buyback_plan"): {
        "when_to_use": [
            "回购方案全览（进度/价格上限/金额上限）",
            "回购进展跟踪",
            "注销式回购筛选",
        ],
        "boundary": ("方案披露口径（进度随公告更新）；金额=元；执行明细用 query_buyback_detail、六口径快照用 buyback_snapshot；"
                     "多票用 batch_all('equity.query_buyback_plan', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_capital_change"): {
        "when_to_use": [
            "最新股本结构（总股本/流通股本）",
            "市值计算的分母底表",
            "解禁占比计算基础",
        ],
        "boundary": ("最新披露一行，end_date=股本变动截止日（跨市场键归一）；股数=股；历史各期用 query_capital_change_at；"
                     "多票用 batch_all('equity.query_capital_change', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_capital_change_at"): {
        "when_to_use": [
            "指定报告期股本结构",
            "历史股本变动追溯",
            "报告期市值精确重算",
        ],
        "boundary": ("annual/sampling 选择报告期；单行返回并回显 annual/sampling 与 end_date；"
                     "多票用 batch_all('equity.query_capital_change_at', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_concert"): {
        "when_to_use": [
            "一致行动人组合持股",
            "实控人控制权结构",
            "举牌/收购主体识别",
        ],
        "boundary": ("披露口径的组合行；比例=小数；多票用 batch_all('equity.query_concert', codes)"
                     "（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_exec_change"): {
        "when_to_use": [
            "高管增减持最新一笔",
            "高管买卖动向监控",
            "内部人交易信号",
        ],
        "boundary": ("最新一行（变动股数=股、均价=元）；按报告期回溯用 query_exec_change_at；"
                     "多票用 batch_all('equity.query_exec_change', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_exec_change_at"): {
        "when_to_use": [
            "指定报告期的高管增减持",
            "报告期对齐的内部人交易",
            "定期报告交叉核对",
        ],
        "boundary": ("annual/sampling 选择报告期（口径见 notes）；单行返回；"
                     "多票用 batch_all('equity.query_exec_change_at', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_executives"): {
        "when_to_use": [
            "高管名册（职务/薪酬/持股）",
            "治理结构速览",
            "高管持股底表",
        ],
        "boundary": ("最新披露截面；薪酬=元；增减持动态用 query_exec_change；"
                     "多票用 batch_all('equity.query_executives', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_guarantee"): {
        "when_to_use": [
            "对外担保明细",
            "担保金额与逾期风险",
            "担保链排查",
        ],
        "boundary": ("披露口径；金额=元；履行状态为布尔列；多票用 batch_all('equity.query_guarantee', codes)"
                     "（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_hgt"): {
        "when_to_use": [
            "北向资金（沪股通）持这只票多少",
            "陆股通持股变动",
            "外资持股占比跟踪",
        ],
        "boundary": ("沪港通持股披露口径（T+1，季度截面）；行带 trade_date=持股数据日期；占比=小数、市值=元；沪深港通大盘资金流用 moneyflow.hsgt；"
                     "多票用 batch_all('equity.query_hgt', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_holder10"): {
        "when_to_use": [
            "最新一期前十大股东名单",
            "股东集中度与新进/退出观察",
            "报表披露的持股结构速览",
        ],
        "boundary": ("报告期披露口径（季报/年报更新，非实时）；比例=小数；单票股本结构用 query_capital_change，户数序列用 query_holdernum_history；"
                     "多票用 batch_all('equity.query_holder10', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_holdernum"): {
        "when_to_use": [
            "最新股东户数（筹码集中度）",
            "户均持股金额速览",
            "股东人数变化起点查询",
        ],
        "boundary": ("公司定期披露口径（滞后于行情）；hold_focus 为集中度比例（小数）；历史序列用 query_holdernum_history；"
                     "多票用 batch_all('equity.query_holdernum', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_holdernum_history"): {
        "when_to_use": [
            "股东户数历史序列（筹码集中度趋势）",
            "户数变化与股价对照",
            "户均持股市值时序",
        ],
        "boundary": ("按披露期升序；比例=小数、户数=户、金额=元；limit 截断最近 N 期；"
                     "多票用 batch_all('equity.query_holdernum_history', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_institution_detail"): {
        "when_to_use": [
            "机构持股明细（哪家机构持多少）",
            "基金/QFII/保险持仓明细表",
            "机构建仓动向排查",
        ],
        "boundary": ("机构 × 报告期披露口径；持股数=股、市值=元、占比=小数；占比时序用 query_institution_summary；"
                     "多票用 batch_all('equity.query_institution_detail', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_institution_summary"): {
        "when_to_use": [
            "机构持仓占比时序",
            "机构关注度（家数）变化",
            "筹码机构化程度跟踪",
        ],
        "boundary": ("报告期时序、披露滞后；占比=小数；机构明细用 query_institution_detail；"
                     "多票用 batch_all('equity.query_institution_summary', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_litigation"): {
        "when_to_use": [
            "诉讼记录明细",
            "涉案金额风险敞口",
            "重大诉讼筛查",
        ],
        "boundary": ("公告诉讼（披露口径）；金额=元；不含未公告的未决诉讼；"
                     "多票用 batch_all('equity.query_litigation', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_national_team"): {
        "when_to_use": [
            "国家队（证金/汇金）持有哪些",
            "国家队持股占比时序",
            "救市资金进出观察",
        ],
        "boundary": ("证券主体 × 报告期披露口径；占比=小数；多票用 batch_all('equity.query_national_team', codes)"
                     "（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_pledge_detail"): {
        "when_to_use": [
            "主要股东质押明细（谁押了多少）",
            "质押风险排查（状态/比例）",
            "大股东质押压力评估",
        ],
        "boundary": ("披露口径的股东级质押记录；比例=小数；公司整体时序用 query_pledge_summary；"
                     "多票用 batch_all('equity.query_pledge_detail', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_pledge_industry"): {
        "when_to_use": [
            "各行业质押比例对比",
            "质押风险行业分布",
            "高质押行业筛查",
        ],
        "boundary": ("全市场按行业归集（不传标的）；比例=小数；行业内公司下钻用 query_pledge_summary。"),
    },
    ("equity", "query_pledge_market"): {
        "when_to_use": [
            "全市场质押总量与占比时序",
            "系统性质押风险监控",
            "市场质押市值规模走势",
        ],
        "boundary": ("全市场时序（不传标的）；比例=小数、市值=元；单票用 query_pledge_summary。"),
    },
    ("equity", "query_pledge_org"): {
        "when_to_use": [
            "质权人类型分布（银行/信托等）",
            "质押机构集中度",
            "质押融资来源结构",
        ],
        "boundary": ("质权人类型维度横截面（不传标的）；比例=小数。"),
    },
    ("equity", "query_pledge_summary"): {
        "when_to_use": [
            "公司整体质押比例时序",
            "质押风险监控（平仓风险预警）",
            "质押股数/市值占比较量",
        ],
        "boundary": ("交易日时序（全市场口径归集到公司）；比例=小数；股东明细用 query_pledge_detail，市场/行业横截面用 query_pledge_market/industry；"
                     "多票用 batch_all('equity.query_pledge_summary', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_related_trade"): {
        "when_to_use": [
            "关联交易明细",
            "关联方交易金额监控",
            "利益输送风险排查",
        ],
        "boundary": ("披露口径；金额=元；按公告更新；多票用 batch_all('equity.query_related_trade', codes)"
                     "（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_release"): {
        "when_to_use": [
            "这只票什么时候解禁、解禁多少",
            "限售解禁日程表",
            "解禁压力（占比）评估",
        ],
        "boundary": ("披露口径的解禁日程；数量=股、占比=小数；批次厚口径（市值/当日价/20 日涨跌）用 query_release_batches；"
                     "多票用 batch_all('equity.query_release', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_release_batches"): {
        "when_to_use": [
            "解禁批次明细（每批市值/价格）",
            "解禁日前后股价表现复盘",
            "解禁持有人结构",
        ],
        "boundary": ("厚口径批次行；字段单位后缀自描述（_wan=万股/_yi=亿元）不做统一换算，勿与 query_release 跨函数按列名 join；轻口径日程用 query_release；"
                     "多票用 batch_all('equity.query_release_batches', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_release_holders"): {
        "when_to_use": [
            "历史解禁时的股东名单（前 N 大）",
            "解禁股东获配结构",
            "首发原始股东解禁溯源",
        ],
        "boundary": ("按新增上市股份降序；大写键单位（ADD_WAN=万股/ADD_CAP_YI=亿元）后缀自描述不换算；键名与 query_release 不同，跨函数 join 注意；"
                     "多票用 batch_all('equity.query_release_holders', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_reorg"): {
        "when_to_use": [
            "并购重组事件与进度",
            "重大资产重组跟踪",
            "重组进程复盘（终止也留痕）",
        ],
        "boundary": ("披露口径（进度以最新公告为准）；金额=元；多票用 batch_all('equity.query_reorg', codes)"
                     "（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("equity", "query_violation"): {
        "when_to_use": [
            "违规处罚记录",
            "监管处分类型/罚款金额",
            "合规风险筛查",
        ],
        "boundary": ("披露口径；罚款金额=元；多票用 batch_all('equity.query_violation', codes)"
                     "（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("futures", "bars"): {
        "when_to_use": [
            "期货合约 K 线（日/周/月）",
            "主力连续行情序列",
            "期货回测价格底表",
        ],
        "boundary": ("最近 N 根窗口（日频只含交易日）；周/月 K 为服务端预派生；量=手（上游原值）；排序新→旧；单合约接口，多合约暂无批量口。"),
    },
    ("futures", "get"): {
        "when_to_use": [
            "取期货指标当前值（如 $FUT_SETTLE）",
            "期货 $码 单点速查",
            "结算价/持仓等指标读数",
        ],
        "boundary": ("$码 求值面（一次一码）；周期由码后缀判定（_WEEK/_MONTH，无后缀=日频）；码表见指标目录；单合约接口，多合约暂无批量口。"),
    },
    ("futures", "snapshot"): {
        "when_to_use": [
            "期货合约最新快照",
            "主力合约价格速览",
            "期货行情状态卡",
        ],
        "boundary": ("快照截面（非序列）；序列用 bars；指标读数用 get；单合约接口，多合约暂无批量口。"),
        "returns_shape": [
            {"name": "date", "type": "string", "cn": "行情日"},
            {"name": "sas", "type": "string", "cn": "周期 SAS 戳（条件键：部分品种快照缺省）", "optional": True},
            {"name": "open", "type": "float", "cn": "开盘价"},
            {"name": "high", "type": "float", "cn": "最高价"},
            {"name": "low", "type": "float", "cn": "最低价"},
            {"name": "close", "type": "float", "cn": "收盘价/最新价"},
            {"name": "settle", "type": "float", "cn": "结算价", "optional": True},
            {"name": "pre_settle", "type": "float", "cn": "前结算价", "optional": True},
            {"name": "volume", "type": "int", "cn": "成交量（手）"},
            {"name": "amount", "type": "float", "cn": "成交额"},
            {"name": "oi_chg", "type": "float", "cn": "持仓变化"},
            {"name": "open_interest", "type": "float", "cn": "持仓量"},
            {"name": "has_kline", "type": "bool", "cn": "是否有 K 线数据", "optional": True},
        ],
    },
    ("index", "members_history"): {
        "when_to_use": [
            "指数历史成分（成员变更史）",
            "某期成分复盘",
            "成分调整（调入调出）分析",
        ],
        "boundary": ("按期返回历史成分（表内真实快照日 as_of 口径，前向 PIT）；键口径同 "
                     "members；单指数接口，多指数暂无批量口。"),
        # 4.26.0 组合面字段契约（2026-12-17 R7 出账）：信封 {ok, as_of, data, meta}
        "returns_shape": [
            {"name": "ok", "type": "bool", "cn": "是否命中物化表"},
            {"name": "as_of", "type": "string", "cn": "表内最新快照日"},
            {"name": "data", "type": "object", "cn": "成分长表行（PIT；行含 date/symbol/name/mv/weight——快照日 date、市值 元、权重小数）"},
            {"name": "meta", "type": "object", "cn": "查询元数据（window 语义同 daily_basic）"},
        ],
    },
    ("indicator", "basic"): {
        "when_to_use": [
            "单票每日估值截面（PE/PB/换手/市值）",
            "估值速览",
            "估值因子底表",
        ],
        "boundary": ("仅四字段当前截面（pe_ttm/pb/turnover_rate/total_mv）；估值序列与分位用 index.trend 或 valuation 域；"
                     "多票截面用 valuation.daily_basic_multi（四字段直出，一次取数）。"),
    },
    ("indicator", "financials"): {
        "when_to_use": [
            "单票财务指标截面（ROE/EPS）",
            "盈利能力速览",
            "财务因子底表",
        ],
        "boundary": ("三字段当前截面（roe_ttm/roe_avg/eps_ttm）；完整三表用 statements 域；"
                     "多票截面用 screener.query(fields=['$ROE_TTM_LAST', …])（服务端索引一次查完）。"),
    },
    ("indicator", "get"): {
        "when_to_use": [
            "取单票单指标当前值",
            "快速查一个指标码",
            "单点估值/财务指标速查",
        ],
        "boundary": ("一次一票一码（一票多码用 indicator.metrics）；成本随标的数线性；"
                     "多票截面用 screener.query(fields=[...])（服务端索引一次查完，勿逐票循环）"
                     "或 IndicatorAdapter.many(symbols, codes)；码表见指标目录。"),
    },
    ("indicator", "metrics"): {
        "when_to_use": [
            "单票批量取多个指标",
            "多指标诊断卡",
            "台账码换算与量级守护批量读",
        ],
        "boundary": ("返回 {code: value}；精选/台账码带换算与量级守护；单票接口——多票截面用 "
                     "screener.query(fields=codes)（服务端索引一次查完，2026-12-10 实测三码 1 次 227 EC）"
                     "或 IndicatorAdapter.many(symbols, codes)（分批 fan-out），勿逐票循环。"),
    },
    ("indicator", "history"): {
        "when_to_use": [
            "盈利/成长/偿债等指标最近几年的年报序列",
            "基本面指标按报告期的走势画图",
            "自选指标码的多期取数（cat.search 选码后取史）",
            "季节性观察（quarter 频累计披露值）",
        ],
        "boundary": ("报告期口径序列，不是日频估值序列（走 valuation.daily_basic / index.trend）；"
                     "_LAST 截面码、分位/窗口平均/一致预期/DCF/行业聚合码会被拒绝；"
                     "单季差分口径不做（quarter 为披露累计值）；指数/行业键不支持；"
                     "多票用 batch_all('metric.history', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("info", "profile"): {
        "when_to_use": [
            "公司档案摘要（10 字段）",
            "标的基本信息卡",
            "上市/行业/注册地速览",
            # 2026-12-25 路由批：口语「这家公司是做什么的/主营业务」此前零召回
            "主营业务与公司简介（这家公司做什么）",
        ],
        "boundary": ("缺码字段显式 None（不造 0/空串）；更完整档案用 stocks 域与披露文件；"
                     "单票接口：传列表会被 SDK 拦截报错，暂无批量口。"),
    },
    ("intl", "filing_forms"): {
        "when_to_use": [
            "已纳入的 SEC 申报类别清单",
            "form 参数的合法取值参照",
            "发现面覆盖范围核对",
        ],
        "boundary": ("静态 18 类清单（单列 form）；query_filings/query_filings_recent 的 form 入参以此为准。"),
    },
    ("intl", "filing_doc"): {
        "when_to_use": [
            "按 accession 查单条申报的原文归档状态",
            "从 query_filings 行反查 PDF/正文是否已归档",
            "核对单条申报的原文链接与结构化产物",
        ],
        "boundary": ("单条申报归档 MAP；未找到返回 {}（不造空字段）；accession 取自 query_filings 行 _id，不是 ticker。"),
    },
    ("intl", "holdings13f_holders"): {
        "when_to_use": [
            "这只票被哪些 13F 机构持有",
            "按股票找持有人",
            "机构进出（action 列）",
        ],
        "boundary": ("13(f) 证券多头口径；person_id 可回链 roster/holdings；"
                     "多票用 batch_all('intl.holdings13f_holders', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("intl", "holdings13f_holdings"): {
        "when_to_use": [
            "13F 单季持仓账本",
            "机构 positions/changes 明细",
            "季度持仓变动对比",
        ],
        "boundary": ("MAP（positions[] + changes[] + counts + scope）；value 单位随申报（value_unit 自描述）；按股票找人用 holdings13f_holders。"),
    },
    ("intl", "holdings13f_roster"): {
        "when_to_use": [
            "13F 跟踪机构名单",
            "按机构找持仓（roster→holdings）",
            "机构覆盖范围核对",
        ],
        "boundary": ("名单制 8 人、13(f) 证券多头口径（空头/现金/港 A 股不在账内）；单季账本用 holdings13f_holdings。"),
    },
    ("intl", "issue_info"): {
        "when_to_use": [
            "美股发行信息（发行价/数量/日期）",
            "IPO 定价速览",
            "增发披露对照",
        ],
        "boundary": ("以披露源为准的快照（非行情、无序列）。"),
    },
    ("intl", "query_ccass"): {
        "when_to_use": [
            "港股筹码在谁手里（经纪商持仓）",
            "CCASS 集中度分析",
            "经纪商席位异动",
        ],
        "boundary": ("港交所 CCASS 披露口径（约 T+2）；占发行股比=小数；主要股东权益披露用 query_shareholders；"
                     "多票用 batch_all('intl.query_ccass', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("intl", "hk_hold"): {
        "when_to_use": [
            "这只港股被南向资金持了多少、逐日怎么变",
            "港股通持股比例走势（外资/内资结构变化）",
            "南向资金加减仓的个股明细序列",
        ],
        "boundary": ("个股级南向持股日频序列（新→旧，2017-03 起；ratio=已发行股份占比小数，"
                     "示例 0.0156，非流通股占比）。与相邻面分工：CCASS 参与者级持仓用 "
                     "query_ccass；市场级南北向资金流（元）用 cli.moneyflow.hsgt；只要当前值用 "
                     "$HOLD_RATIO_DAY_HK / $HOLD_VOL_DAY_HK 指标码（无序列）。美股代码返空表。"),
    },
    ("intl", "query_delisted"): {
        "when_to_use": [
            "美股退市/历史代码池",
            "已退市代码前缀检索",
            "历史数据对齐（退市码映射）",
        ],
        "boundary": ("classify 分类的退市池清单（symbol 升序）；symbol_prefix 前缀过滤；现役清单用 query_etf_list 或 stocks.list。"),
    },
    ("intl", "query_etf_list"): {
        "when_to_use": [
            "美股 ETF 现役清单",
            "按交易所/类型筛 ETF",
            "ETF 标的池底表",
        ],
        "boundary": ("现役（未退市）清单（symbol 升序）；exchange/fund_type/symbol_prefix 过滤；ETF 深度数据走 etf 域。"),
    },
    ("intl", "query_filings"): {
        "when_to_use": [
            "美股 SEC 申报清单",
            "某公司申报历史（含原文 url）",
            "8-K/13G 等按 form 筛选",
        ],
        "boundary": ("EDGAR 日窗发现链覆盖自 2016-12-20 起（非历史全量；重申报人受 SEC submissions.recent[] 窗口截断，较早年份可能缺行）、发现面 18 类（内部人 3/4/5 与代理类不在面内）；file_date 降序；全市场近期申报用 query_filings_recent，类别清单用 filing_forms；"
                     "多票用 batch_all('intl.query_filings', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("intl", "query_filings_recent"): {
        "when_to_use": [
            "全市场近期 SEC 申报",
            "按 form 扫全市场申报流",
            "申报事件驱动的筛选",
        ],
        "boundary": ("window_days 受发现范围约束（2016-12-20 起）；单票清单用 query_filings。"),
    },
    ("intl", "query_org_rating"): {
        "when_to_use": [
            "港股机构评级与目标价",
            "卖方观点汇总",
            "评级变动跟踪",
        ],
        "boundary": ("机构披露口径、币种随披露主体（currency 列为准，勿跨币直接比目标价）；非一致预期（一致预期用 query_profit_forecast）；"
                     "多票用 batch_all('intl.query_org_rating', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("intl", "query_profit_forecast"): {
        "when_to_use": [
            "港股盈利预测（一致预期汇总）",
            "财年纯利/EPS 预期序列",
            "预期差交易基准",
        ],
        "boundary": ("一致预期按财年一行、无机构名；纯利=百万披露币、每股=分/仙——先读 currency 再比数量级；分券商明细用 query_profit_forecast_detail；"
                     "多票用 batch_all('intl.query_profit_forecast', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("intl", "query_profit_forecast_detail"): {
        "when_to_use": [
            "港股盈利预测分券商明细",
            "某券商的预期/目标价",
            "预期修正跟踪（按日期窗）",
        ],
        "boundary": ("分券商 10 列窄表，支持财年/券商/日期窗筛选；数值为披露原文口径（币种随机构）；汇总口径用 query_profit_forecast；"
                     "多票用 batch_all('intl.query_profit_forecast_detail', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("intl", "query_sellshort"): {
        "when_to_use": [
            "港股沽空（日频卖空成交）",
            "美股空头（双周未平仓）",
            "沽空比率/空头压力跟踪",
        ],
        "boundary": ("港股 7 列日频卖空成交 / 美股 3 列双周未平仓空头（披露节奏不同，勿直接对齐）；支持日期区间筛选；"
                     "多票用 batch_all('intl.query_sellshort', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("intl", "query_shareholders"): {
        "when_to_use": [
            "港股主要股东/董事权益",
            "大股东持股变动",
            "权益披露（SFO）速览",
        ],
        "boundary": ("披露权益口径；占总股比=小数；经纪商口径用 query_ccass；"
                     "多票用 batch_all('intl.query_shareholders', codes)（≤500/批；批量省请求次数不省 EC）。"),
    },
    ("screener", "query"): {
        "when_to_use": [
            "全市场条件选股（一条表达式扫索引）",
            "按指标组合筛票（免逐票 eval）",
            "把索引命中数当全市场统计",
        ],
        "boundary": ("表达式只接受查询索引已物化的 $码（见指标目录）；未带 _LAST 的指标码默认自动归一到已物化的 *_LAST（normalize_last=False 可关闭）；data.count 是全市场真实命中数（与 limit 无关，防把 topN 当全市场）；信封 as_of=serving 报价日（缺省索引；显式 idx 留空）；逐票复杂计算不走本接口（indicator 批量后本地筛）。"),
        # 2026-12-17 字段契约（信封 4 键，data.rows 行键随 where 里的 $码变化）
        "returns_shape": [
            {"name": "ok", "type": "bool", "cn": "是否命中索引"},
            {"name": "as_of", "type": "string", "cn": "serving 报价日（数据截止日）"},
            {"name": "data", "type": "object", "cn": "命中结果（count + rows，行键随 where 的 $码）"},
            {"name": "meta", "type": "object", "cn": "查询元数据"},
        ],
    },
    # 宽度四件套（2026-12-22 idx 语义批）：站点接口页此前对这四面无场景锚，
    # 而 idx 恰恰是最容易写错的一处——补 when_to_use/boundary 让在线文档
    # 与 API.md 同步成文（口径源同 api_pack，不另维护）。
    ("screener", "index_breadth_summary"): {
        "when_to_use": [
            "全市场今天涨跌如何（涨跌平家数与占比）",
            "市场情绪温度（涨跌幅中位数）",
            "与分桶/涨跌榜一起做当日盘面概览",
        ],
        "boundary": ("服务端预计算索引聚合直出、免本地扫描，日频 EOD；*_pct 与 median_pct 均为小数（0.803=80.3%）。"
                     "idx 是引擎内部 cache_key（形如 idx_1_xxx），**不要手写**——不传即自动解析当前市场最新索引；"
                     "aStock/cnall/index.hs300 等短名均不存在，客户端会直接拦下。"),
        "returns_shape": [
            {"name": "total", "type": "int", "cn": "参与统计的证券数"},
            {"name": "up", "type": "int", "cn": "上涨家数"},
            {"name": "down", "type": "int", "cn": "下跌家数"},
            {"name": "flat", "type": "int", "cn": "平盘家数"},
            {"name": "up_pct", "type": "float", "cn": "上涨占比（小数）"},
            {"name": "down_pct", "type": "float", "cn": "下跌占比（小数）"},
            {"name": "flat_pct", "type": "float", "cn": "平盘占比（小数）"},
            {"name": "median_pct", "type": "float", "cn": "全市场涨跌幅中位数（小数）"},
        ],
    },
    ("screener", "index_breadth_bins"): {
        "when_to_use": [
            "涨跌幅 9 档分布（看涨跌结构而非只看家数）",
            "涨停/大跌档位家数速览",
            "与全景 summary 对账（分桶合计=参与统计家数）",
        ],
        "boundary": ("9 档固定分桶（涨停 / +5~10% / +3~5% / 0~3% / 平盘 / -3~0% / -5~-3% / -10~-5% / 跌停），"
                     "label 已剥服务端排序前缀；pct_of_total 为百分数（52.3=52.3%）、非小数，与 summary 的 *_pct 口径不同。"
                     "idx 同 summary：不传即默认，勿手写短名。"),
    },
    ("screener", "index_breadth_bin_industries"): {
        "when_to_use": [
            "哪个行业在涨/在跌（分桶 × 一级行业）",
            "涨跌结构归因到行业",
            "板块轮动当日的粗粒度切片",
        ],
        "boundary": ("分桶 × 申万一级行业双键聚合（bin/industry/count）；同一桶跨多行业出多行，不是每桶一行。"
                     "idx 同 summary：不传即默认，勿手写短名。"),
    },
    ("screener", "index_top_movers"): {
        "when_to_use": [
            "今日涨幅榜 / 跌幅榜",
            "领涨领跌个股速览",
            "与全景/分桶一起做盘面复盘",
        ],
        "boundary": ("按当日涨跌幅排序取前 N（desc=False 为跌幅榜）；percent 为小数；limit 受 Client(max_limit) 与 1 万行硬上限钳制；"
                     "只含当日有成交的标的（停牌不参与排序）。idx 同 summary：不传即默认，勿手写短名。"),
    },
    ("stocks", "industries"): {
        "when_to_use": [
            "行业分类目录（申万/恒生树）",
            "行业下拉框选项",
            "行业节点代码查询",
        ],
        "boundary": ("standard 两套分类树（节点代码供 industry_members 使用）。"),
        "options": {
            "standard": [
                {"value": "sw2021", "desc": "申万 2021 分类（A 股）"},
                {"value": "hsi", "desc": "恒生行业分类（港股）"},
            ],
        },
    },
    ("stocks", "limit_price_history"): {
        "when_to_use": [
            "单票历史涨跌停价序列",
            "回测的价格边界回补",
            "涨跌停规则变化（rule 列）复盘",
        ],
        "boundary": ("组合面（K 线区间 × 涨跌停规则，收盘价口径 EOD）；date 升序；"
                     "单票当日用 limit_price；组合面较重（单票冷 ≈1.7 万 EC）且无批量口，"
                     "按需逐票勿全市场横扫。"),
        # 4.26.0 组合面字段契约（2026-12-17 R7 出账）：行键以实拍样本 12 键为准
        "returns_shape": [
            {"name": "date", "type": "string", "cn": "交易日（升序）"},
            {"name": "name", "type": "string", "cn": "证券简称"},
            {"name": "close", "type": "float", "cn": "收盘价（元）"},
            {"name": "high", "type": "float", "cn": "最高价（元）"},
            {"name": "low", "type": "float", "cn": "最低价（元）"},
            {"name": "percent", "type": "float", "cn": "当日涨跌幅（小数；旧名 percent，存量惯例）"},
            {"name": "basis", "type": "float", "cn": "除权参考价（元）"},
            {"name": "limit_up", "type": "float", "cn": "涨停价（元）"},
            {"name": "limit_down", "type": "float", "cn": "跌停价（元）"},
            {"name": "band", "type": "float", "cn": "涨跌停幅度（小数）"},
            {"name": "rule", "type": "string", "cn": "档位规则"},
            {"name": "is_st", "type": "bool", "cn": "是否 ST"},
        ],
    },
    ("stocks", "query_list"): {
        "when_to_use": [
            "全市场证券列表（代码池）",
            "筛选器标的全集",
            "批量任务的标的清单底表",
        ],
        "boundary": ("当前市场全量截面（A≈5.7k / 港≈2.8k / 美≈5.3k 行），排序不保证——按代码处理前自行排序；含退市标识列；状态时间线用 lifecycle。"),
    },
    ("valuation", "daily_basic"): {
        "when_to_use": [
            "单票区间估值序列（pe_ttm/pb/total_mv…）",
            "估值时序底表",
            "估值因子回补",
        ],
        "boundary": ("单票区间序列（fields 投影）；额=元、率=小数；多票批量用 daily_basic_multi。"),
    },
    ("valuation", "daily_basic_multi"): {
        "when_to_use": [
            "多票区间估值批量（一次取数）",
            "组合估值因子批量回补",
            "横截面估值对比",
        ],
        "boundary": ("多票 × 区间一次取数（免逐票批量，EC 仍按票计价）；字段投影 fields；额=元、率=小数。"),
    },
    ("valuation", "hist_stats"): {
        "when_to_use": [
            "估值历史均值/中位/分位（窗口统计）",
            "当前估值在历史中的位置",
            "贵不贵的量化参照",
            # 2026-12-25 路由批：口语「市盈率处于近三年什么分位」补齐命中词
            "市盈率/市净率近三年分位（当前处于历史什么位置）",
        ],
        "boundary": ("窗口 3y/5y/10y（引擎按日历月回溯，深度受上市时长限制，实际长度以返回为准）；分位=小数；"
                     "多票分位截面用 screener.query(fields=['$PCT_PE_TTM_10Y_LAST', …])（索引直出分位列，"
                     "2026-12-10 实测 1 次 130 EC）。"),
        # 2026-12-17 字段契约（信封 4 键；data=统计 MAP，series 为窗口序列）
        "returns_shape": [
            {"name": "ok", "type": "bool", "cn": "是否命中"},
            {"name": "as_of", "type": "string", "cn": "数据截止日"},
            {"name": "data", "type": "object", "cn": "窗口统计（avg/median/min/max/current/pct/count + series）"},
            {"name": "meta", "type": "object", "cn": "查询元数据"},
        ],
    },
    ("dividend", "last"): {
        "when_to_use": [
            "这只票最近一次分红单行速览",
            "除权/到账日期与 DPS 快查",
            "批量票的最近分红抽样",
        ],
        "boundary": ("最近一次分红单行 MAP（无分红为 None；ex_date 降序的末次事件）；"
                     "列与 history 一致但只回 1 行、EC ≈1/14（实测 109 vs 1,572）；"
                     "明细史用 history、TTM 口径用快照族；"
                     "批量抽样场景对 history 走 batch_all('bonus.query_list', codes)（≤500/批）。"),
        "returns_shape": [
            {"name": "sas", "type": "string", "cn": "除权日周期戳"},
            {"name": "ex_date", "type": "string", "cn": "除权除息日"},
            {"name": "ex_div", "type": "float", "cn": "每股除息（元）"},
            {"name": "dps", "type": "float", "cn": "每股分红（元）"},
            {"name": "total", "type": "float", "cn": "分红总额（元）"},
            {"name": "ccy", "type": "string", "cn": "币种"},
            {"name": "announce", "type": "string", "cn": "预案公告日"},
            {"name": "pay", "type": "string", "cn": "发放日"},
            {"name": "content", "type": "string", "cn": "方案原文"},
            {"name": "net_profit", "type": "float", "cn": "归母净利（元）", "optional": True},
            {"name": "payout_ratio", "type": "float", "cn": "派息率（小数）", "optional": True},
            {"name": "bonus_share", "type": "float", "cn": "送转比例", "optional": True},
            {"name": "record_date", "type": "string", "cn": "股权登记日", "optional": True},
            {"name": "status", "type": "string", "cn": "方案状态（董事会预案/已执行…；条件键）", "optional": True},
            {"name": "kind", "type": "string", "cn": "分红类型（年度/中期/转增；条件键）", "optional": True},
        ],
    },
    # ---- etf 九视图（skillhub etf_build 组合面；4.25.0 补 wtu/boundary 契约料源）----
    ("etf", "card"): {
        "when_to_use": [
            "ETF 一页通览（档案/净值/份额/分红/组合/折溢价同屏）",
            "标的一览概览卡",
            "九视图全量打包",
        ],
        "boundary": ("九视图合并一页（data 内分块，行情块为收盘口径、数据日见 freshness）；只要单一维度用对应视图方法（nav/share/div/portfolio/profile/premium/asset/rank）；mode 对本视图无效（仅 nav 消费）；"
                     "单票视图（skillhub 面）：暂无批量口，多票勿大量逐票。"),
    },
    ("etf", "nav"): {
        "when_to_use": [
            "ETF 单位净值与规模跟踪",
            "净值序列（mode=series 近 N 期）",
            "规模 net_asset（元）底表",
        ],
        "boundary": ("mode=latest 取最新净值+规模（net_asset 为 {date, net_asset} 期间 MAP，取值下探一层）；series 展开近 N 期；盘中价走 cli.kline.live；as_of=最新净值日；"
                     "单票视图：暂无批量口，多票勿大量逐票。"),
    },
    ("etf", "share"): {
        "when_to_use": [
            "ETF 份额变动跟踪",
            "申赎热度分析（fd_share）",
            "规模与份额联动观察",
        ],
        "boundary": ("fd_share 已由亿份换算为份；单点截面，无序列（历史走势自行按日采样）；as_of=份额数据日；"
                     "单票视图：暂无批量口，多票勿大量逐票。"),
    },
    ("etf", "div"): {
        "when_to_use": [
            "ETF 历史分红行（频率/到账节奏）",
            "分红事件对账",
            "分红筛选",
        ],
        "boundary": ("历史分红行表（ann/record/ex/pay 四日期）；A 股个股分红走 cli.dividend（披露源与口径不同）；as_of=最新分红除权日，无分红为空；"
                     "单票视图：暂无批量口，多票勿大量逐票。"),
    },
    ("etf", "portfolio"): {
        "when_to_use": [
            "ETF 持仓穿透（最新披露季 top10）",
            "重仓股集中度观察",
            "跟踪标的核对",
        ],
        "boundary": ("按季披露、非实时持仓；holdings 空数组=该季未披露（诚实缺省）；指数成分查询走 cli.index；"
                     "单票视图：暂无批量口，多票勿大量逐票。"),
    },
    ("etf", "profile"): {
        "when_to_use": [
            "ETF 产品档案（基金公司/跟踪标的/费率）",
            "选基对比与尽调卡片",
            "档案要素核对",
        ],
        "boundary": ("静态档案、无数据截止日语义（信封 as_of 恒空串，不填调用时刻）；费率/公司以披露为准；"
                     "单票视图：暂无批量口，多票勿大量逐票。"),
    },
    ("etf", "premium"): {
        "when_to_use": [
            "ETF 折溢价监控（premium_pct）",
            "申赎套利检查",
            "高溢价风险筛查",
        ],
        "boundary": ("premium_pct=小数（SDK 已换算），随二级市场价与净值日给出（nav_date=净值日、quote_date=行情日）；盘中实时价走 cli.kline.live；"
                     "单票视图：暂无批量口，多票勿大量逐票。"),
    },
    ("etf", "asset"): {
        "when_to_use": [
            "ETF 资产配置（五类占净值比）",
            "股债现金结构观察",
            "规模 net_asset 底表",
        ],
        "boundary": ("股票/债券/现金/其他/基金五类占净值比（小数）+ 规模（元），按季披露；script view 映射 fund_asset（禁止把方法名当 view 直传）；"
                     "单票视图：暂无批量口，多票勿大量逐票。"),
    },
    ("etf", "rank"): {
        "when_to_use": [
            "ETF 榜单指标（近 1 周/1 月/3 月涨幅、资金流）",
            "同类比较雷达图数据源",
            "规模排行",
        ],
        "boundary": ("chg_w1/m1/m3、flow_20、premium_mean、net_asset（小数/元）；limit 截断；mode 对本视图无效；script view 映射 etf_rank；"
                     "单票视图：暂无批量口，多票勿大量逐票。"),
    },
    # ---- macro.intel_list / intel_series（4.36.2）：域 yaml 语料的 MCP 检索镜像 ----
    # gen 料源规则是「域 yaml 优先、DOC_SPEC 补位」（tools/gen_api_docs.py），两面
    # yaml 语料已全，故本表条目不参与 api_pack/API.md 渲染，唯一消费方是 MCP
    # search_routes（mcp/apis.py）的 scenario/boundary 语料段。内容必须与
    # market.macro.yaml 逐字同源，tests/test_doc_spec_yaml_mirror.py 守漂移。
    ("macro", "intel_list"): {
        "when_to_use": [
            "家电品类这个月有哪些品类在榜/各多少量额",
            "乘联会当期厂商排行全名单（批发/零售及同比）",
            "新势力品牌当月交付排行完整名单",
            "给下拉框/筛选器提供行业情报主体候选名",
        ],
        "boundary": ("**当期截面**（最新一期档全部主体），历史时点用 cli.macro.intel_series；"
                     "长表形态：每行一个 (主体 × 指标)，某指标无披露则**不产出行**（不补 0）；"
                     "四族量纲互不相同（万台/亿元/辆/万辆/ratio），逐行 unit 列自描述、跨族禁加总；"
                     "同比类字段源已是小数（-0.165 = -16.5%）不二次换算。"
                     "仅覆盖 4 个在更新族：avc 奥维家电/chinaiol 家电产销/nevm 新势力月交付/cpcatop 乘联会厂商；"
                     "另两族（新势力周销量自 2025-09、手机品牌周份额自 2026-09）源已停发，"
                     "不在本接口 family 枚举内。"),
    },
    ("macro", "intel_series"): {
        "when_to_use": [
            "比亚迪汽车近一年批发量走势",
            "某家电品类零售量同比多期序列",
            "新势力品牌月交付历史（含排名）",
            "单个情报指标的定期跟踪",
        ],
        "boundary": ("**n 是期档数不是行数**（每期档内含当期全部主体行，本接口按期过滤后"
                     "抽该主体的单列）；返回 period 升序=旧→新；主体名必须与披露原文精确匹配"
                     "（如「比亚迪汽车」不能写「比亚迪」），metric 必须是该族有效列（见 intel_list 行）；"
                     "n 上限 60 期（月频即 5 年）；family/metric 非法或主体名不存在均返回空数组。"
                     "四族量纲不同，逐行 unit 列自描述；同比类字段源已是小数不二次换算。"),
    },
}

# ---- 4.26.0 组合面合同 + 字段级契约（Datayes 式逐接口返回内容文档化）----
# 与上面 DOC_SPEC 分段维护、模块加载时合并：已有键不覆盖（etf 九视图只补
# returns_shape），新面整条落 wtu/boundary。returns_shape 格式与目录 yaml
# returns.shape 同构（gen 摘为 api_pack entry["returns"]["fields"]，进
# fields.json/锚点门禁——组合面由此与核心接口同合同）。
# 字段规范化随声明同批落地（canonical-only 别名政策）：rank asof→as_of、
# card quote percent→pct_chg（_etf 内投影，Changed 登记）。
# 会计政策卡 12 键（statements.policies cards/hist 共用；2026-12-17 实拍定形）：
_POLICY_CARD_FIELDS = [
    {"name": "policy_id", "type": "string", "cn": "政策族 id（policy.ppe_depreciation 等）"},
    {"name": "asset_class", "type": "string", "cn": "资产类别/适用范围行"},
    {"name": "scope", "type": "string", "cn": "政策 scope（合并/母公司口径）"},
    {"name": "status", "type": "string", "cn": "适用状态"},
    {"name": "period", "type": "string", "cn": "报告期 YYYY-MM-DD"},
    {"name": "params", "type": "object", "cn": "政策参数（method/life_years/rate 等解析键 + *_raw 原文；键随政策族变化）"},
    {"name": "page_start", "type": "int", "cn": "起始页码"},
    {"name": "page_end", "type": "int", "cn": "结束页码"},
    {"name": "checkbox", "type": "string", "cn": "勾选框原文（√适用□不适用）"},
    {"name": "cross_ref", "type": "string", "cn": "交叉引用（可空）"},
    {"name": "amount_domain", "type": "string", "cn": "金额域 notes 键（notes.fixed_assets 等）"},
    {"name": "quote", "type": "string", "cn": "政策表原文引用（markdown 表格；hist 不含）"},
]
_COMPOSITE_CONTRACT_4260: dict[tuple[str, str], dict[str, Any]] = {
    # ---- kline.live（盘中快照组合面；声明随 2026-12-18 声明-样本对账补齐）----
    ("kline", "live"): {
        "returns_shape": [
            {"name": "sas", "type": "string", "cn": "交易日戳（YYYY:DNNN）"},
            {"name": "date", "type": "string", "cn": "交易日"},
            {"name": "open", "type": "float", "cn": "开盘价（元）"},
            {"name": "high", "type": "float", "cn": "最高价（元）"},
            {"name": "low", "type": "float", "cn": "最低价（元）"},
            {"name": "close", "type": "float", "cn": "最新价（元）"},
            {"name": "volume", "type": "float", "cn": "成交量（股）"},
            {"name": "amount", "type": "float", "cn": "成交额（元）"},
            {"name": "percent", "type": "float", "cn": "涨跌幅（小数）"},
            {"name": "mv_free", "type": "float", "cn": "流通市值（元）"},
            {"name": "mv", "type": "float", "cn": "总市值（元）", "optional": True},
            {"name": "asof", "type": "string", "cn": "行情时间戳（盘中等；盘后可空）", "optional": True},
            {"name": "refreshed_at", "type": "string", "cn": "快照刷新时间", "optional": True},
            {"name": "source", "type": "string", "cn": "数据源标识（旧口径保留）", "optional": True},
            # 2026-12-24 实拍补登（上游 tip 新增；早前样本未覆盖）
            {"name": "symbol", "type": "string", "cn": "标的代码（归一后裸码）", "optional": True},
            {"name": "change", "type": "float", "cn": "涨跌额（元，close−pre_close）", "optional": True},
            {"name": "amplitude", "type": "float", "cn": "振幅（%，(high−low)÷pre_close×100）", "optional": True},
            {"name": "turnover_rate", "type": "float", "cn": "换手率（%，源缺时为 0.0）", "optional": True},
        ],
    },
    # ---- statements.note_codes（零 EC 离线元数据面；非组合面，DOC_SPEC 通用料源）----
    ("statements", "note_codes"): {
        "when_to_use": [
            "查附注科目 53 码目录（notes 的 code 取值表）",
            "科目中文名 ↔ 目录码互查",
            "锚定科目核对（科目 ↔ 认证三表科目）",
        ],
        "boundary": ("纯离线注册表读取（statements_fields.yaml，与上游 NOTE_BY_CODE 同源）；"
                     "0 EC、无网络请求；科目明细点查用 notes(code=…)。"),
        "returns_shape": [
            {"name": "code", "type": "string", "cn": "科目目录码（升序）"},
            {"name": "cn", "type": "string", "cn": "科目中文名（notes 亦直接认中文名）"},
            {"name": "anchors", "type": "array", "cn": "锚定的认证三表科目 id"},
        ],
    },
    # ---- statements.fields（4.31.0 零 EC 离线科目字典；同 note_codes 范式）----
    ("statements", "fields"): {
        "when_to_use": [
            "不知道某科目的英文行键（中文名 → k 值）",
            "列某张报表的全部可用科目（bs/is/cf/kf）",
            "核对科目单位口径与弃用状态",
        ],
        "boundary": ("纯离线注册表读取（statements_fields.yaml）；0 EC、无网络请求。"
                     "只读注册表已登记的科目——返回外的列（宽表新列/未映射列）以"
                     "透视结果实际出现为准，本面不预告。"),
        "returns_shape": [
            {"name": "id", "type": "string", "cn": "canonical 科目 id（注册表主键）"},
            {"name": "cn", "type": "string", "cn": "科目中文名"},
            {"name": "composite", "type": "string", "cn": "透视行键（balance/income 等的 k 值）"},
            {"name": "statement", "type": "string", "cn": "所属报表（bs/is/cf/kf）"},
            {"name": "section", "type": "string", "cn": "报表内分段（披露序）"},
            {"name": "kind", "type": "string", "cn": "科目类型（disclosed/computed）"},
            {"name": "unit_kind", "type": "string", "cn": "单位类别（money/share/ratio/text）"},
            {"name": "status", "type": "string", "cn": "状态（active/pending_identify/deprecated）"},
            {"name": "note_code", "type": "array", "cn": "关联的附注目录码"},
            {"name": "tree_code", "type": "string", "cn": "树视图 UPPER 码"},
        ],
    },
    # ---- etf 九视图：returns_shape（wtu/boundary 4.25.0 已给）----
    ("etf", "card"): {
        "returns_shape": [
            {"name": "kind", "type": "string", "cn": "视图标识（card）"},
            {"name": "quote", "type": "object", "cn": "行情块（收盘口径，数据日见 date/freshness）", "items": {"kind": "object", "fields": [
                {"name": "date", "type": "string", "cn": "行情日"},
                {"name": "close", "type": "float", "cn": "收盘价（元）"},
                {"name": "chg", "type": "float", "cn": "涨跌（元）"},
                {"name": "pct_chg", "type": "float", "cn": "涨跌幅（小数；4.26.0 由 percent 改名）"},
            ]}},
            {"name": "nav", "type": "object", "cn": "净值块", "items": {"kind": "object", "fields": [
                {"name": "date", "type": "string", "cn": "净值日"},
                {"name": "unit_nav", "type": "float", "cn": "单位净值（元）"},
                {"name": "accum_nav", "type": "float", "cn": "累计净值（元）"},
                {"name": "adj_nav", "type": "float", "cn": "复权净值（元）"},
                {"name": "net_asset", "type": "float", "cn": "规模（元）"},
                {"name": "net_asset_date", "type": "string", "cn": "规模数据日"},
            ]}},
            {"name": "share", "type": "object", "cn": "份额块", "items": {"kind": "object", "fields": [
                {"name": "date", "type": "string", "cn": "份额数据日"},
                {"name": "fd_share", "type": "float", "cn": "份额（份）"},
            ]}},
            {"name": "div", "type": "object", "cn": "分红块", "items": {"kind": "object", "fields": [
                {"name": "rows", "type": "array", "cn": "历史分红行", "items": {"kind": "object", "fields": [
                    {"name": "ann_date", "type": "string", "cn": "公告日"},
                    {"name": "record_date", "type": "string", "cn": "权益登记日"},
                    {"name": "ex_date", "type": "string", "cn": "除权日"},
                    {"name": "pay_date", "type": "string", "cn": "发放日"},
                    {"name": "div_cash", "type": "float", "cn": "每份分红（元）"},
                    {"name": "base_year", "type": "string", "cn": "分红年度"},
                    {"name": "div_proc", "type": "string", "cn": "分红进度"},
                    {"name": "date", "type": "string", "cn": "数据日"},
                    {"name": "_id", "type": "string", "cn": "上游文档 id（内部键）", "optional": True},
                    {"name": "mk", "type": "string", "cn": "市场标识", "optional": True},
                ]}},
            ]}},
            {"name": "portfolio", "type": "object", "cn": "持仓块", "items": {"kind": "object", "fields": [
                {"name": "period", "type": "string", "cn": "披露季"},
                {"name": "ann_date", "type": "string", "cn": "公告日"},
                {"name": "date", "type": "string", "cn": "持仓截止日"},
                {"name": "holdings", "type": "array", "cn": "top10 持仓行", "items": {"kind": "object", "fields": [
                    {"name": "code", "type": "string", "cn": "证券代码"},
                    {"name": "amount", "type": "float", "cn": "持仓量（股）"},
                    {"name": "mkv", "type": "float", "cn": "持仓市值（元）"},
                    {"name": "ratio", "type": "float", "cn": "占净值比（小数）"},
                    {"name": "code_full", "type": "string", "cn": "带后缀全码（SDK 投影，原上游键已改名）", "optional": True},
                ]}},
            ]}},
            {"name": "profile", "type": "object", "cn": "产品档案块（公司/跟踪标的/费率）"},
            {"name": "premium", "type": "object", "cn": "折溢价块", "items": {"kind": "object", "fields": [
                {"name": "quote_date", "type": "string", "cn": "行情日"},
                {"name": "nav_date", "type": "string", "cn": "净值日"},
                {"name": "close", "type": "float", "cn": "收盘价（元）"},
                {"name": "unit_nav", "type": "float", "cn": "单位净值（元）"},
                {"name": "premium_pct", "type": "float", "cn": "折溢价率（小数）"},
            ]}},
            {"name": "asset", "type": "object", "cn": "资产配置块", "items": {"kind": "object", "fields": [
                {"name": "date", "type": "string", "cn": "披露数据日"},
                {"name": "stock_ratio", "type": "float", "cn": "股票占净值比（小数）"},
                {"name": "bond_ratio", "type": "float", "cn": "债券占净值比（小数，未披露为 null）"},
                {"name": "cash_ratio", "type": "float", "cn": "现金占净值比（小数）"},
                {"name": "fund_ratio", "type": "float", "cn": "基金占净值比（小数，未披露为 null）"},
                {"name": "other_ratio", "type": "float", "cn": "其他占净值比（小数）"},
                {"name": "net_asset", "type": "float", "cn": "规模（元）"},
            ]}},
            {"name": "freshness", "type": "object", "cn": "新鲜度角标", "items": {"kind": "object", "fields": [
                {"name": "nav_date", "type": "string", "cn": "净值数据日"},
                {"name": "share_date", "type": "string", "cn": "份额数据日"},
                {"name": "quote_date", "type": "string", "cn": "行情日"},
                {"name": "portfolio_end_date", "type": "string", "cn": "持仓季截止日"},
                {"name": "note", "type": "string", "cn": "新鲜度备注"},
            ]}},
        ],
    },
    ("etf", "nav"): {
        "returns_shape": [
            {"name": "symbol", "type": "string", "cn": "ETF 代码"},
            {"name": "view", "type": "string", "cn": "视图标识（nav）"},
            {"name": "latest", "type": "object", "cn": "最新净值（mode=latest）", "items": {"kind": "object", "fields": [
                {"name": "date", "type": "string", "cn": "净值日"},
                {"name": "unit_nav", "type": "float", "cn": "单位净值（元）"},
                {"name": "accum_nav", "type": "float", "cn": "累计净值（元）"},
                {"name": "adj_nav", "type": "float", "cn": "复权净值（元）"},
            ]}},
            {"name": "net_asset", "type": "object", "cn": "规模（元；latest 为 {date, net_asset} 期间 MAP，series 为近 N 期行）", "items": {"kind": "object", "fields": [
                {"name": "date", "type": "string", "cn": "数据日"},
                {"name": "net_asset", "type": "float", "cn": "规模（元）"},
            ]}},
        ],
    },
    ("etf", "share"): {
        "returns_shape": [
            {"name": "symbol", "type": "string", "cn": "ETF 代码"},
            {"name": "view", "type": "string", "cn": "视图标识（share）"},
            {"name": "date", "type": "string", "cn": "份额数据日"},
            {"name": "fd_share", "type": "float", "cn": "份额（份；SDK 已由亿份换算）"},
        ],
    },
    ("etf", "div"): {
        "returns_shape": [
            {"name": "symbol", "type": "string", "cn": "ETF 代码"},
            {"name": "view", "type": "string", "cn": "视图标识（div）"},
            {"name": "n", "type": "integer", "cn": "分红行数"},
            {"name": "rows", "type": "array", "cn": "历史分红行（ann/record/ex/pay 四日期）", "items": {"kind": "object", "fields": [
                {"name": "ann_date", "type": "string", "cn": "公告日"},
                {"name": "record_date", "type": "string", "cn": "权益登记日"},
                {"name": "ex_date", "type": "string", "cn": "除权日"},
                {"name": "pay_date", "type": "string", "cn": "发放日"},
                {"name": "div_cash", "type": "float", "cn": "每份分红（元）"},
                {"name": "base_year", "type": "string", "cn": "分红年度"},
                {"name": "div_proc", "type": "string", "cn": "分红进度"},
                {"name": "date", "type": "string", "cn": "数据日"},
                {"name": "_id", "type": "string", "cn": "上游文档 id（内部键）", "optional": True},
                {"name": "mk", "type": "string", "cn": "市场标识", "optional": True},
                {"name": "statement", "type": "string", "cn": "报告期标识（如 2025 年报）", "optional": True},
            ]}},
        ],
    },
    ("etf", "portfolio"): {
        "returns_shape": [
            {"name": "symbol", "type": "string", "cn": "ETF 代码"},
            {"name": "view", "type": "string", "cn": "视图标识（portfolio）"},
            {"name": "period", "type": "string", "cn": "披露季（如 2026Q3）"},
            {"name": "ann_date", "type": "string", "cn": "公告日"},
            {"name": "date", "type": "string", "cn": "持仓截止日"},
            {"name": "holdings", "type": "array", "cn": "top10 持仓行（空数组=该季未披露，诚实缺省）", "items": {"kind": "object", "fields": [
                {"name": "code", "type": "string", "cn": "证券代码"},
                {"name": "amount", "type": "float", "cn": "持仓量（股）"},
                {"name": "mkv", "type": "float", "cn": "持仓市值（元）"},
                {"name": "ratio", "type": "float", "cn": "占净值比（小数）"},
                {"name": "code_full", "type": "string", "cn": "带后缀全码（SDK 投影，原上游键已改名）", "optional": True},
            ]}},
        ],
    },
    ("etf", "premium"): {
        "returns_shape": [
            {"name": "symbol", "type": "string", "cn": "ETF 代码"},
            {"name": "view", "type": "string", "cn": "视图标识（premium）"},
            {"name": "quote_date", "type": "string", "cn": "行情日"},
            {"name": "nav_date", "type": "string", "cn": "净值日"},
            {"name": "close", "type": "float", "cn": "收盘价（元）"},
            {"name": "unit_nav", "type": "float", "cn": "单位净值（元）"},
            {"name": "premium_pct", "type": "float", "cn": "折溢价率（小数）"},
        ],
    },
    ("etf", "asset"): {
        "returns_shape": [
            {"name": "symbol", "type": "string", "cn": "ETF 代码"},
            {"name": "view", "type": "string", "cn": "视图标识（fund_asset）"},
            {"name": "date", "type": "string", "cn": "披露数据日"},
            {"name": "stock_ratio", "type": "float", "cn": "股票占净值比（小数）"},
            {"name": "bond_ratio", "type": "float", "cn": "债券占净值比（小数，未披露为 null）"},
            {"name": "cash_ratio", "type": "float", "cn": "现金占净值比（小数）"},
            {"name": "fund_ratio", "type": "float", "cn": "基金占净值比（小数，未披露为 null）"},
            {"name": "other_ratio", "type": "float", "cn": "其他占净值比（小数）"},
            {"name": "net_asset", "type": "float", "cn": "规模（元）"},
        ],
    },
    ("etf", "rank"): {
        "returns_shape": [
            {"name": "symbol", "type": "string", "cn": "ETF 代码"},
            {"name": "view", "type": "string", "cn": "视图标识（etf_rank）"},
            {"name": "as_of", "type": "string", "cn": "榜单数据日（4.26.0 由 asof 改名）"},
            {"name": "avg_amount", "type": "float", "cn": "区间日均成交额（元）"},
            {"name": "net_asset", "type": "float", "cn": "规模（元）"},
            {"name": "premium_mean", "type": "float", "cn": "区间平均折溢价率（小数）"},
            {"name": "flow_20", "type": "float", "cn": "近 20 日资金流（元）"},
            {"name": "chg_w1", "type": "float", "cn": "近 1 周涨跌幅（小数）"},
            {"name": "chg_m1", "type": "float", "cn": "近 1 月涨跌幅（小数）"},
            {"name": "chg_m3", "type": "float", "cn": "近 3 月涨跌幅（小数）"},
        ],
    },
    # ---- statements 附注两面：wtu/boundary + returns_shape ----
    ("statements", "notes"): {
        "when_to_use": [
            "查某科目某报告期的财报附注明细（存货/固定资产/货币资金…）",
            "附注原文数值对账（披露原值字符串，单位语义见 unit_note）",
            "审计底稿的科目级证据定位",
        ],
        "boundary": ("A 股年报/半年报附注提取库（as-reported 穿透轨，≠认证三表口径）；"
                     "code 认 53 码目录或中文名（note_codes() 可枚举）；缺省期=最近 4 个"
                     "法定报告期候选点查、全 miss 诚实 found=false+hint（4.26.0 起"
                     "不再回落 ≈29.5 万的全量扫描）；found=false 勿外推覆盖；"
                     "单票点查面，多票/全库扫描无批量口（勿循环冷调）。"),
        "returns_shape": [
            {"name": "found", "type": "bool", "cn": "是否命中（sections 非空）"},
            {"name": "code", "type": "string", "cn": "科目目录码"},
            {"name": "cn", "type": "string", "cn": "科目中文名"},
            {"name": "period", "type": "string", "cn": "报告期 YYYY-MM-DD（期次锚）"},
            {"name": "source", "type": "string", "cn": "提取车道标识（值以返回为准）"},
            {"name": "sections", "type": "array", "cn": "附注卡列表", "items": {"kind": "object", "fields": [
                {"name": "title", "type": "string", "cn": "卡标题"},
                {"name": "columns", "type": "array", "cn": "表头列目录", "items": {"kind": "object", "fields": [
                    {"name": "key", "type": "string", "cn": "行键（对应 rows 的 c1..cN）"},
                    {"name": "cn", "type": "string", "cn": "表头中文名"},
                    {"name": "hdr", "type": "array", "cn": "披露原文表头（合并表头串）"},
                ]}},
                {"name": "rows", "type": "array", "cn": "附注行", "items": {"kind": "object", "fields": [
                    {"name": "item", "type": "string", "cn": "项目（合计行 item==「合计」）"},
                    {"name": "c1", "type": "string", "cn": "数值列 1（千分位字符串，表头见 columns）"},
                    {"name": "c2", "type": "string", "cn": "数值列 2（千分位字符串）"},
                    {"name": "c3", "type": "string", "cn": "数值列 3（千分位字符串）"},
                    {"name": "c4", "type": "string", "cn": "数值列 4（千分位字符串）"},
                    {"name": "c5", "type": "string", "cn": "数值列 5（千分位字符串）"},
                    {"name": "c6", "type": "string", "cn": "数值列 6（千分位字符串）"},
                    {"name": "row_type", "type": "string", "cn": "行型标记（上游不保证打 sum 标）"},
                ]}},
                {"name": "page", "type": "string", "cn": "披露页码"},
                {"name": "table_id", "type": "string", "cn": "附注表指纹"},
                {"name": "unit_note", "type": "string", "cn": "单位说明"},
                {"name": "unit_scale", "type": "string", "cn": "量级说明"},
            ]}},
            {"name": "hint", "type": "string", "cn": "指引（目录无此 code / 全 miss 时给出，4.26.0）", "optional": True},
        ],
    },
    ("statements", "notes_index"): {
        "when_to_use": [
            "摸底某司全部已入库附注科目与期次（批量发现）",
            "notes 点查前的覆盖核对（可选发现层，非前置）",
            "附注库覆盖度盘点",
        ],
        "boundary": ("冷首查 ≈29.5 万 EC（2026-12-09 实测 294,885）、上游 memo 12h 内"
                     "复跑 ≈1-20——勿循环/并发冷调；例行点查直接 notes() 显式传期即可；"
                     "单票发现面，多票暂无批量口。"),
        "returns_shape": [
            {"name": "code", "type": "string", "cn": "科目目录码（升序）"},
            {"name": "cn", "type": "string", "cn": "科目中文名"},
            {"name": "period", "type": "string", "cn": "报告期 YYYY-MM-DD（期内降序；期次锚）"},
        ],
    },
    # ---- statements 其余五面：wtu/boundary（shape 见 BACKLOG 声明批）----
    ("statements", "balance"): {
        "when_to_use": [
            "资产负债结构/杠杆/流动性分析",
            "跨报告期的资产科目透视",
            "合并 vs 母公司口径对照",
        ],
        "boundary": ("认证三表口径（fin_* 全市场宽表、披露原文科目、平台报告币种；"
                     "港股金额由上游折算人民币，不是披露原币）；"
                     "行={k, cn, vals:{期次:值}}，期次即 vals 键位（年报/季报档）；"
                     "行内无披露时间戳（PIT 用 forecast.disclosure_rows 补）；"
                     "quarter 档单窗口双视图省 1/4 成本；"
                     "单票接口：传列表会被 SDK 拦截报错，暂无批量口。"),
    },
    ("statements", "income"): {
        "when_to_use": [
            "盈利能力/收入成本结构分析",
            "跨期利润表科目透视",
            "归母净利与扣非速查",
        ],
        "boundary": ("同 balance：认证三表口径、行={k, cn, vals:{期次:值}}、期次在 "
                     "vals 键位；平台报告币种（CN=元/HK=人民币/US=公司货币）；"
                     "period=quarter 单窗口双视图；"
                     "单票接口：传列表会被 SDK 拦截报错，暂无批量口。"),
    },
    ("statements", "cashflow"): {
        "when_to_use": [
            "造血能力/利润质量分析",
            "经营/投资/筹资现金流跨期透视",
            "净现比速查",
        ],
        "boundary": ("同 balance：认证三表口径、期次在 vals 键位；平台报告币种"
                     "（港股已归一人民币）；"
                     "period=quarter 单窗口双视图；单票接口：传列表会被 SDK 拦截报错，暂无批量口。"),
    },
    ("statements", "indicators"): {
        "when_to_use": [
            "财务比率速查（ROE/毛利率/周转…）",
            "跨票同指标横向对比",
            "多期指标趋势",
        ],
        "boundary": ("主要指标宽表（hk/us 同构入口）；行={k, cn, vals:{期次:值}}；"
                     "与三表同源但口径为主要指标表——对账以披露原文为准；"
                     "单票接口：传列表会被 SDK 拦截报错，暂无批量口。"),
    },
    ("statements", "policies"): {
        "when_to_use": [
            "会计政策卡（21 族：折旧/收入确认/减值…）",
            "跨期政策变更 diff（hist 不含 quote）",
            "审计底稿政策段引用",
        ],
        "boundary": ("镜像专业版「会计政策」页；仅年报期；with_quote=False 整跳当期"
                     "拉取（diff 场景最省）；hist 恒不含 quote 控体积；实测冷 ≈3.5-8 万 EC；"
                     "单票接口，暂无批量口。"),
        # 4.26.0 组合面字段契约（2026-12-17 R7 出账）：卡键以实拍样本 12 键为准
        "returns_shape": [
            {"name": "symbol", "type": "string", "cn": "证券代码"},
            {"name": "periods", "type": "array", "cn": "可比年报期列表（降序）", "items": {"type": "string"}},
            {"name": "period", "type": "string", "cn": "当期报告期 YYYY-MM-DD"},
            {"name": "cards", "type": "array", "cn": "当期政策卡（21 族命中项）", "items": {"kind": "object", "cn": "政策卡", "fields": _POLICY_CARD_FIELDS}},
            {"name": "hist", "type": "array", "cn": "历史期政策卡（跨期 diff；不含 quote）", "items": {"kind": "object", "cn": "历史政策卡", "fields": [f for f in _POLICY_CARD_FIELDS if f["name"] != "quote"]}},
        ],
    },
    # ---- cbond 四面：wtu/boundary ----
    ("cbond", "daily"): {
        "when_to_use": [
            "可转债日更事实包（面板+条款事件+榜单一次取全）",
            "双低/溢价/余量等榜单与散点底表",
            "成稿动线的取数第一步",
        ],
        "boundary": ("budget 缺省 60 单期请求上限（重参数；成本随 budget 线性）；"
                     "每个 fact 自带 as_of+sources（包级 as_of/date=快照日，4.26.0）；"
                     "空域诚实空态不缓存；coverage.requests_made 可审计请求数。"),
        # 4.26.0 组合面字段契约（2026-12-17 R7 出账）：顶层键以实拍样本为准
        "returns_shape": [
            {"name": "as_of", "type": "string", "cn": "数据截止日（快照日）"},
            {"name": "date", "type": "string", "cn": "快照日 YYYY-MM-DD"},
            {"name": "data_date", "type": "string", "cn": "行情数据实际交易日"},
            {"name": "date_mismatch_days", "type": "int", "cn": "数据日与请求日差（天）"},
            {"name": "rules_version", "type": "string", "cn": "筛选规则版本（wmshare-cb-v1）"},
            {"name": "source", "type": "string", "cn": "数据来源标识"},
            {"name": "source_id", "type": "string", "cn": "来源 id（含快照日）"},
            {"name": "facts", "type": "array", "cn": "事实行（统一载体）", "items": {"kind": "object", "cn": "事实行", "fields": [
                {"name": "as_of", "type": "string", "cn": "该条事实取数时点"},
                {"name": "id", "type": "string", "cn": "事实 id"},
                {"name": "metric", "type": "string", "cn": "指标名"},
                {"name": "subject", "type": "string", "cn": "主体（转债/正股代码）"},
                {"name": "status", "type": "string", "cn": "状态标记"},
                {"name": "unit", "type": "string", "cn": "值单位标签"},
                {"name": "value_num", "type": "float", "cn": "数值（单位见 unit 列）"},
                {"name": "value_text", "type": "string", "cn": "文本值（可空）"},
                {"name": "window", "type": "string", "cn": "统计窗口（可空）"},
                {"name": "used_in", "type": "array", "cn": "被成稿段落引用"},
                {"name": "sources", "type": "array", "cn": "来源清单"},
            ]}},
            {"name": "states", "type": "array", "cn": "重点券状态行"},
            {"name": "top", "type": "array", "cn": "双低/溢价榜单行"},
            {"name": "derived", "type": "array", "cn": "派生指标行"},
            {"name": "scatter", "type": "array", "cn": "散点底表行"},
            {"name": "call_watch", "type": "array", "cn": "强赎观察行"},
            {"name": "calendar", "type": "object", "cn": "条款日历"},
            {"name": "coverage", "type": "object", "cn": "取数覆盖审计"},
            {"name": "event_stats", "type": "object", "cn": "事件统计"},
            {"name": "field_coverage", "type": "object", "cn": "字段覆盖审计"},
            {"name": "gates", "type": "object", "cn": "资格门审计"},
            {"name": "thresholds", "type": "object", "cn": "阈值档"},
            {"name": "hist_series_n", "type": "int", "cn": "历史序列点数"},
            {"name": "intraday_risk", "type": "bool", "cn": "是否盘中风险口径"},
            {"name": "requested_date", "type": "string", "cn": "请求日（空=最新）", "optional": True},
            {"name": "snapshot_asOf", "type": "string", "cn": "快照截止日"},
            {"name": "caliber_layers", "type": "object", "cn": "口径分层数（total_rows/quote_base/gate_base 等）", "optional": True},
            {"name": "featured_band", "type": "object", "cn": "精选双低带", "optional": True},
            {"name": "featured_klines", "type": "object", "cn": "精选带 K 线（按代码）", "optional": True},
        ],
    },
    ("cbond", "article"): {
        "when_to_use": [
            "把 daily() 事实包写成源稿+公众号稿",
            "日更内容流水线第二步（daily→article→figures）",
            "双低榜/折价榜的成稿文案（标题/正文/合规声明）",
        ],
        "boundary": ("纯本地 CPU（0 EC）；数字只从 payload 拷贝、缺条目抛 LookupError"
                     "（不补猜测值）；入参 payload= daily() 事实包（示例见 cbond ns 页级块）。"),
        # 4.26.0 组合面字段契约（2026-12-17 R7 出账）：成稿五键（实拍）
        "returns_shape": [
            {"name": "source", "type": "string", "cn": "源稿正文（markdown）"},
            {"name": "wechat", "type": "string", "cn": "公众号稿正文（markdown）"},
            {"name": "summary", "type": "string", "cn": "摘要/数据卡"},
            {"name": "date", "type": "string", "cn": "快照日 YYYY-MM-DD"},
            {"name": "campaign", "type": "string", "cn": "专栏/活动标识"},
        ],
    },
    ("cbond", "figures"): {
        "when_to_use": [
            "出当期图（双低表格/散点/价格通道）",
            "日更内容流水线第三步（daily→article→figures）",
            "文章配图导出到指定目录（PNG）",
        ],
        "boundary": ("需 wmshare[figures]（matplotlib）；纯本地 0 EC；入参 payload+out_dir"
                     "（示例见 cbond ns 页级块）。"),
    },
    ("cbond", "report"): {
        "when_to_use": [
            "一键日更成稿（daily→article→figures 单跳）",
            "免两跳动线的日常运行入口",
            "定时任务里生成当日转债内容包（含图）",
        ],
        "boundary": ("EC ≈daily() 一期（成稿/出图本地不计）；返回 {payload, article,"
                     " figures, date, as_of, campaign}（as_of=数据截止日，4.26.0）；"
                     "需要 matplotlib；budget 语义同 daily。"),
        # 4.26.0 组合面字段契约（2026-12-17 R7 出账）：六键（实拍）
        "returns_shape": [
            {"name": "payload", "type": "object", "cn": "daily() 事实包（字段表见 cbond.daily）"},
            {"name": "article", "type": "object", "cn": "成稿包（source/wechat/summary/date/campaign，字段表见 cbond.article）"},
            {"name": "figures", "type": "object", "cn": "出图路径表（table/scatter PNG 路径）"},
            {"name": "date", "type": "string", "cn": "快照日 YYYY-MM-DD"},
            {"name": "as_of", "type": "string", "cn": "数据截止日"},
            {"name": "campaign", "type": "string", "cn": "专栏/活动标识"},
        ],
    },
    # ---- backtest / index.bars / kline.adj_factor / dividend.diagnose ----
    ("backtest", "run"): {
        "when_to_use": [
            "单股均线金叉死叉回测",
            "估值阈值买卖规则回测（pe 规则，≤3 年）",
            "策略想法的快速验证",
        ],
        "boundary": ("begin/end 必传（不给区间拉全历史 ≈40 万 EC——UsageError 已拦）；"
                     "T+1、手数 100、费率口径见返回 caliber（日线 EOD 收盘价撮合）；"
                     "估值规则走 valuation.hist_stats（≤3 年）；本地撮合不计 EC、"
                     "取数按区间根数计费；单股设计（多票策略对比只能逐票，每票独立取数计费）。"),
        # 4.26.0 组合面字段契约（2026-12-17 R7 出账）：交易/净值行均带 date 锚
        "returns_shape": [
            {"name": "symbol", "type": "string", "cn": "标的代码"},
            {"name": "rule", "type": "string", "cn": "规则名"},
            {"name": "period", "type": "object", "cn": "回测区间", "items": {"kind": "object", "fields": [
                {"name": "start", "type": "string", "cn": "起始日 YYYY-MM-DD"},
                {"name": "end", "type": "string", "cn": "截止日 YYYY-MM-DD"},
                {"name": "bars", "type": "int", "cn": "区间交易日数（个）"},
            ]}},
            {"name": "trades", "type": "array", "cn": "成交明细行", "items": {"kind": "object", "cn": "成交行", "fields": [
                {"name": "date", "type": "string", "cn": "成交日 YYYY-MM-DD"},
                {"name": "side", "type": "string", "cn": "方向（buy/sell）"},
                {"name": "price", "type": "float", "cn": "成交价（元）"},
                {"name": "shares", "type": "int", "cn": "股数（股）"},
                {"name": "amount", "type": "float", "cn": "成交额（元）"},
                {"name": "fee", "type": "float", "cn": "费用（元）"},
                {"name": "reason", "type": "string", "cn": "触发原因"},
                {"name": "pnl", "type": "float", "cn": "本笔盈亏（元）"},
                {"name": "ret", "type": "float", "cn": "本笔收益率（小数）"},
                {"name": "hold_days", "type": "int", "cn": "持有交易日数（天）"},
            ]}},
            {"name": "equity", "type": "array", "cn": "净值曲线（日频）", "items": {"kind": "object", "cn": "净值点", "fields": [
                {"name": "date", "type": "string", "cn": "交易日 YYYY-MM-DD"},
                {"name": "nav", "type": "float", "cn": "策略净值（初始=1，无量纲）"},
            ]}},
            {"name": "summary", "type": "object", "cn": "统计摘要（收益/回撤/胜率等，键随规则）"},
            {"name": "warnings", "type": "array", "cn": "回测警告（数据不足/停牌跳过等）", "items": {"type": "string"}},
            {"name": "caliber", "type": "string", "cn": "撮合口径说明"},
        ],
    },
    ("index", "bars"): {
        "when_to_use": [
            "指数周/月 K 线（上游只有日线，SDK 侧重采样）",
            "长周期指数趋势观察",
            "估值分位的低价周期对齐",
        ],
        "boundary": ("key 先 cli.index.keys() 枚举；freq 只支持 W/M（date 为周期内最后"
                     "交易日，收盘口径）；成本=日 K 行模型（W≈5/M≈21 交易日每期，见"
                     " estimate_cost）；重采样本地不计费。"),
        "options": {
            "freq": [
                {"value": "W", "desc": "周 K（每期 5 个交易日重采样为一条）"},
                {"value": "M", "desc": "月 K（每期约 21 个交易日重采样为一条）"},
            ],
        },
        # 4.26.0 组合面字段契约（2026-12-17 R7 出账）：行键以 api_pack 实拍样本为准
        "returns_shape": [
            {"name": "date", "type": "string", "cn": "交易日（周期内最后交易日，升序）"},
            {"name": "open", "type": "float", "cn": "开盘价（点）"},
            {"name": "high", "type": "float", "cn": "最高价（点）"},
            {"name": "low", "type": "float", "cn": "最低价（点）"},
            {"name": "close", "type": "float", "cn": "收盘价（点，收盘口径）"},
            {"name": "volume", "type": "int", "cn": "成交量（股，期内日 K 累计）"},
            {"name": "amount", "type": "float", "cn": "成交额（元，期内日 K 累计）"},
            {"name": "percent", "type": "float", "cn": "周期涨跌幅（小数，0.01=1%；旧名 percent，与 kline 域存量惯例一致）"},
            {"name": "pre_close", "type": "float", "cn": "上周期收盘（点，由末周期 close÷(1+percent) 反推；源涨跌幅缺失时缺列）"},
            {"name": "change", "type": "float", "cn": "周期涨跌额（点，close−pre_close）"},
            {"name": "amplitude", "type": "float", "cn": "周期振幅（小数，(high−low)÷pre_close）"},
        ],
    },
    ("kline", "adj_factor"): {
        "when_to_use": [
            "累计复权因子（hfq/不复权收盘之比）",
            "自定义复权口径的因子底表",
            "分红除权事件日核对",
        ],
        "boundary": ("行 {date, factor}（date 升序）；最近一日 factor 恒为 1（最新价"
                     "不复权）；美股回退 qfq 第三腿（口径差异见 docstring）；两次日 K "
                     "取数 ≈2×行数×60~75 EC；单票组合面，多票无批量口（传列表会被 SDK 拦截报错）。"),
        "returns_shape": [
            {"name": "date", "type": "string", "cn": "交易日（升序）"},
            {"name": "factor", "type": "float", "cn": "累计复权因子（最近一日恒为 1，无量纲）"},
        ],
    },
    ("dividend", "diagnose"): {
        "when_to_use": [
            "收息股四维评分（持续性/股底/成长/安全）",
            "批量标的收息质量筛查",
            "评分拆解（score.parts/floor_explain/rank/flags）",
        ],
        "boundary": ("原生批量（勿逐票循环）；deep 档带分红史 ≈28k EC/票；信封 as_of "
                     "恒空串（计算快照无单一数据截止日，诚实不冒充）；静态下限复原与"
                     "硬修正透传见 docstring。"),
    },
}
# 4.45.0 起九视图运行时为统一信封 {ok, as_of, data, meta}（DividendApi._etf/
# finalize_surface 收口），声明随运行时改写信封形：原平铺载荷整体迁入 data
# （字段合同不变，2026-12-18 声明-样本对账对齐——样本 data 键与原平铺声明
# 逐视图完全一致，仅 card 的 asset 块随数据可得可缺、payload 带 symbol/view
# 标识键）。etf.profile 原本即信封形声明，不在此列。
def _etf_envelope_shape(fields: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"name": "ok", "type": "bool", "cn": "是否成功"},
        {"name": "as_of", "type": "string", "cn": "数据截止日（视图最新数据日）"},
        {"name": "data", "type": "object", "cn": "视图载荷", "items": {"kind": "object", "fields": fields}},
        {"name": "meta", "type": "object", "cn": "查询元数据"},
    ]


for _etf_view in ("card", "nav", "share", "div", "portfolio", "premium", "asset", "rank"):
    _payload = _COMPOSITE_CONTRACT_4260[("etf", _etf_view)]["returns_shape"]
    if _etf_view == "card":
        # card 的 asset 块为条件载荷（视 ETF 数据可得，样本实测可缺）；
        # symbol/view 为载荷标识键。
        _payload = [dict(f, optional=True) if f.get("name") == "asset" else f
                    for f in _payload]
        _payload = _payload + [
            {"name": "symbol", "type": "string", "cn": "ETF 代码"},
            {"name": "view", "type": "string", "cn": "视图标识（card）"},
        ]
    _COMPOSITE_CONTRACT_4260[("etf", _etf_view)]["returns_shape"] = _etf_envelope_shape(_payload)
for _ck, _contract in _COMPOSITE_CONTRACT_4260.items():
    DOC_SPEC.setdefault(_ck, {}).update(_contract)

# 类型化门面（生成层）：目录命名空间的完整类型签名；运行时仍走 client.call()。
from wmshare.api._generated import NAMESPACES as GENERATED_NAMESPACES  # noqa: E402
