"""三市场标的代码归一与市场解析的单一事实源。

解析优先级（SDK / MCP / CLI / 目录统一）：

1. 显式 ``market=``（校验 cn/hk/us；非法直接 UsageError(code="market")）
2. 标的显式标记（前缀/后缀、交易所指数码、港美指数别名、美股类别股/后缀）
3. 形态推断（6 位=cn、5 位=hk、字母票=us；``index.``/``industry.``/``*.index``/
   非 ASCII 回落会话；macro/gold/futures/cbond 域的字母码不猜 us）
4. 会话默认（``Client(market=...)`` / MCP runtime）

「形态推断优先于会话」：显式 hk/us 会话收到形态明确的异地代码（如 us 会话传
600519、cn 会话传 AAPL）同样按形态路由；只有歧义形态（1–4 位港股裸码、
选择器键、中文名、非证券码）才回落会话。归一先于路由：A 股前后缀/指数码、
港股按 hk 补零、美股大写并在离线代码表内确认后缀/类别股改写（未命中不猜）。
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, NamedTuple

from wmshare.errors import UsageError

if TYPE_CHECKING:  # pragma: no cover
    from wmshare.catalog import Catalog

SUPPORTED_MARKETS = ("cn", "hk", "us")

_SYM_PREFIX = re.compile(r"^(?:cn|sh|sz|bj)\.", re.IGNORECASE)
_SYM_SUFFIX = re.compile(r"\.(?:SH|SS|SZ|BJ)$", re.IGNORECASE)
# 不带点的交易所前缀（SH600519 / SZ000001）：A 股常见写法；6 位数字限定，
# 不会误伤 SHW / SHOP 等美股 ticker。
_CN_EXCH_CODE_PREFIX = re.compile(r"^(?:sh|sz|bj)(\d{6})$", re.IGNORECASE)
_CN_EXCH_CODE = re.compile(r"^(sh|sz|bj)\.?(\d{6})$", re.IGNORECASE)
_CN_CODE_EXCH = re.compile(r"^(\d{6})\.(sh|ss|sz|bj)$", re.IGNORECASE)
_HK_PREFIX = re.compile(r"^hk\.", re.IGNORECASE)
_HK_SUFFIX = re.compile(r"\.HK$", re.IGNORECASE)
_US_PREFIX = re.compile(r"^us\.", re.IGNORECASE)
# 美股类别股分隔符（BRK.B / BRK-B → 注册表下划线写法 BRK_B）。
_US_CLASS_SEP = re.compile(r"^(?P<base>[A-Z][A-Z0-9]*)[.\-](?P<cls>[A-Z])$")
# 美股：交易所后缀（AAPL.O=纳斯达克、BRK.N=纽交所 …）。
# 上游 symbol 注册表只有裸代码（AAPL、BRK_B）：带后缀的代码会被网关当作宏观序列
# （SYMBOL_TYPE_MACRO），跳过 SETCURSOR，指标脚本里的 symbol 变量因此未绑定——
# _LAST 族 500、分位族静默返 0（2026-10-30 实测 AAPL.O；AAPL 正常）。
_US_EXCH_SUFFIX = re.compile(r"^(?P<base>[A-Z][A-Z0-9]*)[.\-](?:O|N|A|K|P|OQ|NQ|US)$")

# 指数别名 → 市场：SDK 不携带完整 index_alias 表（服务端负责键归一），只保留
# 港/美指数的少量别名，避免 HSI / SPX 这类字母码被「非纯数字 → us」误判。
# 中文 A 股指数名不在此列：落到会话默认市场（cn 客户端即 cn）。
_HK_INDEX_ALIASES = frozenset({
    "hsi", "hsi.index", "hsi.sh", "hsi.sz", "shhsi", "szhsi", "恒生",
    "恒生指数", "hscei", "hscei.index", "hscei.sh", "hscei.sz", "shhscei",
    "szhscei", "恒生中国企业指数", "h股指数", "hscgsi", "hscgsi.index",
    "hscgsi.sh", "hscgsi.sz", "shhscgsi", "szhscgsi", "恒生消费", "hstech",
    "恒生科技", "恒生科技指数", "hkmsmall", "香港中小", "sphcmshp",
    "sphcmshp.index", "shsphcmshp", "szsphcmshp",
})
_US_INDEX_ALIASES = frozenset({
    "spx", "s&p500", "sp500", "sp500.index", "sp500.sh", "sp500.sz",
    "shsp500", "szsp500", "标普", "标普500", "ndx", "ndx.index", "ndx.sh",
    "ndx.sz", "shndx", "szndx", "纳斯达克100", "dji", "djs", "dji.index",
    "道指", "道琼斯", ".inx", ".inx.index", ".dji", ".dji.index", ".ndx",
    ".ndx.index",
})

# 字母码不推断成美股的域：macro 的 code 是宏观指标码、gold 是品种码
# （Au99.99 / Au(T+D)）、futures 是合约码（IF2401 / global.CL）、cbond 是
# 债券码（字母占位不构成美股）。
ALPHA_MARKET_EXCLUDE = frozenset({"macro", "gold", "futures", "cbond"})
# 这些域的代码大小写敏感，归一时必须原样保留（gold: Au99.99 / Au(T+D)）。
RAW_SYMBOL_NAMESPACES = frozenset({"gold"})
# 这些域的 code 参数不是证券代码（macro: $CPI/$GDP…）。
NON_SECURITY_CODE_NAMESPACES = frozenset({"macro"})


def is_selector_symbol(value: str) -> bool:
    """是否为服务端选择器键（index.*/industry.*/*.index/非 ASCII 名称），不是证券码。"""
    low = str(value or "").strip().lower()
    if not low:
        return False
    return (low.startswith(("index.", "industry."))
            or low.endswith(".index") or not low.isascii())


def normalize_market(value: str | None, *, default: str = "cn") -> str:
    """规范化并校验市场名；空值回落 default，非法值抛 UsageError(code='market')。"""
    raw = str(value or "").strip().lower()
    if not raw:
        raw = default
    if raw not in SUPPORTED_MARKETS:
        raise UsageError(
            f"market 只支持 cn/hk/us，收到 {value!r}", code="market") from None
    return raw


def us_class_alias(code: str) -> str | None:
    """``BRK.B`` / ``BRK-B`` → ``BRK_B``；非类别股写法返回 None（不猜）。"""
    m = _US_CLASS_SEP.match(str(code or "").strip().upper())
    return f"{m.group('base')}_{m.group('cls')}" if m else None


def cn_index_code(symbol: str) -> str:
    """识别无歧义的 A 股指数交易所写法，返回 6 位裸码；个股/歧义码返回 ""。

    只认「交易所 + 指数号段」组合：``SH000xxx`` / ``SZ399xxx`` / ``BJ899xxx``
    （含 ``SH.000001``、``000001.SH`` 变体）。``600519.SH``（贵州茅台）、
    ``000001.SZ``（平安银行）等个股写法不在此列；裸 ``000001`` 因同时是
    上证指数与平安银行，仍按股票处理。
    """
    s = str(symbol or "").strip()
    m = _CN_EXCH_CODE.match(s)
    if m:
        exch, code = m.group(1).upper(), m.group(2)
    else:
        m = _CN_CODE_EXCH.match(s)
        if not m:
            return ""
        code, exch = m.group(1), m.group(2).upper()
        if exch == "SS":
            exch = "SH"
    if exch == "SH" and code.startswith("000"):
        return code
    if exch == "SZ" and code.startswith("399"):
        return code
    if exch == "BJ" and code.startswith("899"):
        return code
    return ""


def normalize_us_code(s: str, catalog: "Catalog | None") -> str:
    """美股代码归一：仅在离线代码表能确认时改写，避免误伤真实代码（如 ``O``）。"""
    if not s or catalog is None:
        return s
    try:
        universe = catalog.symbols_set("us")
    except Exception:  # 代码表缺失/损坏时不改写，交由上游报错
        return s
    if not universe or s in universe:
        return s
    candidate = us_class_alias(s)
    if candidate and candidate in universe:
        return candidate
    m = _US_EXCH_SUFFIX.match(s)
    if m and m.group("base") in universe:
        return m.group("base")
    return s


def _marker_market(raw: str) -> str | None:
    """显式标记/别名给出的市场；无标记返回 None。"""
    low = raw.lower()
    if low in _HK_INDEX_ALIASES:
        return "hk"
    if low in _US_INDEX_ALIASES:
        return "us"
    if cn_index_code(raw):
        return "cn"
    if _HK_PREFIX.match(raw) or _HK_SUFFIX.search(raw):
        return "hk"
    if _US_PREFIX.match(raw):
        return "us"
    if _SYM_PREFIX.match(raw) or _SYM_SUFFIX.search(raw) or _CN_EXCH_CODE_PREFIX.match(raw):
        return "cn"
    if low.endswith(".index"):
        base = low[:-6]
        if base.isdigit() and len(base) == 6:
            # 000001.INDEX 等 SDK 规范指数键；非 6 位（.inx.index 等）交给别名/会话
            return "cn"
    return None


def _shape_market(raw: str, *, namespace: str | None = None) -> str | None:
    """按代码形态推断市场；歧义形态/选择器/排除域返回 None（回落会话）。"""
    low = raw.lower()
    if low.startswith(("index.", "industry.")):
        return None
    if low.endswith(".index"):
        base = low[:-6]
        if base.isdigit() and len(base) == 6:
            return "cn"
        return None
    s = _SYM_SUFFIX.sub("", _SYM_PREFIX.sub("", raw)).upper()
    if not s:
        return None
    if s.isdigit():
        if len(s) == 6:
            return "cn"
        if len(s) == 5:
            return "hk"
        # 1–4 位数字（700 等）歧义：需显式市场或 hk. 标记
        return None
    if namespace and str(namespace).split(".", 1)[0].lower() in ALPHA_MARKET_EXCLUDE:
        return None
    if not s.isascii():
        return None
    return "us"


class SymbolResolution(NamedTuple):
    symbol: str
    market: str
    source: str  # explicit_market | marker | shape | session


def resolve_symbol(
    raw: str,
    *,
    explicit_market: str | None = None,
    session_market: str | None = "cn",
    catalog: "Catalog | None" = None,
    namespace: str | None = None,
) -> SymbolResolution:
    """解析标的的规范代码与市场（唯一入口；见模块 docstring 的优先级）。"""
    session = normalize_market(session_market)
    raw_s = str(raw if raw is not None else "").strip()

    explicit = bool(str(explicit_market or "").strip()) if explicit_market is not None else False
    if explicit:
        market = normalize_market(explicit_market)
        source = "explicit_market"
    else:
        marker = _marker_market(raw_s)
        if marker:
            market, source = marker, "marker"
        else:
            shape = _shape_market(raw_s, namespace=namespace)
            if shape:
                market, source = shape, "shape"
            else:
                market, source = session, "session"

    symbol = _normalize_code(raw_s, market=market, catalog=catalog, namespace=namespace)
    return SymbolResolution(symbol=symbol, market=market, source=source)


def _normalize_code(raw: str, *, market: str, catalog: "Catalog | None",
                    namespace: str | None = None) -> str:
    s = raw.strip()
    if namespace and str(namespace).split(".", 1)[0] in RAW_SYMBOL_NAMESPACES:
        return s
    if s.lower() == "000300.index":
        return "399300.INDEX"
    idx = cn_index_code(s)
    if idx:
        # 000300.INDEX 是停更的旧爬虫档；平台新鲜键是 399300.INDEX
        return ("399300" if idx == "000300" else idx) + ".INDEX"
    m = _CN_EXCH_CODE_PREFIX.match(s)
    if m:
        return m.group(1)
    is_hk_explicit = bool(_HK_PREFIX.match(s) or _HK_SUFFIX.search(s))
    is_us_explicit = bool(_US_PREFIX.match(s))
    s = _SYM_PREFIX.sub("", s)
    s = _SYM_SUFFIX.sub("", s)
    if is_hk_explicit:
        s = _HK_PREFIX.sub("", s)
        s = _HK_SUFFIX.sub("", s)
    if is_us_explicit:
        s = _US_PREFIX.sub("", s)
    s = s.upper()
    mkt = str(market or "").lower()
    if (is_hk_explicit or mkt == "hk") and s.isdigit() and 1 <= len(s) <= 4:
        s = s.zfill(5)
    if mkt == "us" or is_us_explicit:
        s = normalize_us_code(s, catalog)
    return s


def normalize_symbol(symbol: str, *, market: str | None = None,
                     catalog: "Catalog | None" = None) -> str:
    """三市场对称标的代码归一（兼容入口；市场解析由 resolve_symbol 统一）。"""
    if catalog is None:
        # 公开便捷入口没有显式目录时也必须确认美股别名，避免 BRK.B/AAPL.O
        # 与 SDK/MCP/CLI 行为分叉；load() 进程内缓存，零网络。
        from wmshare.catalog import load as _load_catalog
        catalog = _load_catalog()
    if market is not None:
        res = resolve_symbol(symbol, explicit_market=market, session_market="cn",
                             catalog=catalog)
    else:
        # 未显式给 market：沿用旧语义「无会话上下文时以 cn 为底、保留显式标记」
        res = resolve_symbol(symbol, session_market="cn", catalog=catalog)
    return res.symbol


def infer_symbol_market(symbol: str, *, default: str = "cn",
                        namespace: str | None = None) -> str:
    """按标的形态/显式标记推断市场（未命中回落 default；不归一代码）。"""
    raw = str(symbol or "").strip()
    if not raw:
        return default
    return resolve_symbol(raw, session_market=default, namespace=namespace).market
