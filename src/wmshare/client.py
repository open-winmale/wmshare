"""OpenAPI 客户端：OAuth(client_credentials) + /v1/analysis/xs/eval（mode=call）。

  POST {base}/v1/oauth/token        form: grant_type/client_id/client_secret[+scope]
  POST {base}/v1/analysis/xs/eval   JSON: {symbol, xs_lines, args, script_files, market?, mode}
                                    Bearer token；mode=call → 顶层 return 值在 data.result

免注册访问（``_public_pool``，3.3.0 起取代匿名凭据申领）：不换令牌，xs/eval 不带
Authorization，服务端按来源网络记账；接口、返回形态与凭证模式完全一致。
"""
from __future__ import annotations

import datetime as _dt
import json
import math
import os
import re
import threading
import time
import warnings
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterator, NoReturn

import requests

if TYPE_CHECKING:  # 前向引用：运行时惰性导入，避免潜在环
    from wmshare.notice_stream import NoticePoller

from wmshare._credentials import DEFAULT_CREDENTIAL_PATH, read_credentials_file
from wmshare._endpoints import validate_base_url
from wmshare._stmt_xs import infer_market
from wmshare.catalog import Catalog, load
from wmshare.errors import (
    APPID_GUIDANCE,
    QUOTA_CODES,
    QUOTA_GUIDANCE,
    ApiError,
    AuthError,
    CatalogError,
    LimitError,
    QuotaError,
    ServerError,
    TransportError,
    UsageError,
    WmshareError,
)
from wmshare.units import apply_units

DEFAULT_BASE_URL = "https://api.winmale.com"
SDK_VERSION = version("wmshare")

# 网关若回显请求体，异常消息会把 client_secret 带进 traceback / MCP 信封。
# 所有错误出口统一走 _redact，且必须「先脱敏后截断」——否则落在 [:300]
# 边界之外的 secret 仍会泄漏。
_REDACT_PAIRS = re.compile(
    r"(?i)\b(client_secret|client_id|access_token|refresh_token)\b"
    r"(\s*[=:]\s*)(['\"]?)([^\s,}\]'\"&]+)"
)
_REDACT_BEARER = re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/\-=]+")


def _redact(text: str, *secrets: str) -> str:
    """把已知凭证值与常见凭证字段从任意上游文本中抹掉。"""
    out = str(text or "")
    for secret in secrets:
        if secret and len(secret) >= 4:
            out = out.replace(secret, "***")
    out = _REDACT_BEARER.sub(lambda m: m.group(1) + "***", out)
    out = _REDACT_PAIRS.sub(
        lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}***", out)
    return out

# 无标的参数函数的求值锚点：网关按注册表校验 symbol 与 market 匹配，
# 固定 A 股锚点在 hk/us 客户端会 MARKET_MISMATCH（400）。
DEFAULT_SYMBOLS = {"cn": "600519", "hk": "00700", "us": "AAPL"}


_SYM_PREFIX = re.compile(r"^(?:cn|sh|sz|bj)\.", re.IGNORECASE)
_SYM_SUFFIX = re.compile(r"\.(?:SH|SZ|BJ)$", re.IGNORECASE)
_HK_PREFIX = re.compile(r"^hk\.", re.IGNORECASE)
_HK_SUFFIX = re.compile(r"\.HK$", re.IGNORECASE)
_US_PREFIX = re.compile(r"^us\.", re.IGNORECASE)
# 美股：交易所后缀（AAPL.O=纳斯达克、BRK.N=纽交所 …）与类别股分隔符。
# 上游 symbol 注册表只有裸代码（AAPL、BRK_B）：带后缀的代码会被网关当作宏观序列
# （SYMBOL_TYPE_MACRO），跳过 SETCURSOR，指标脚本里的 symbol 变量因此未绑定——
# _LAST 族 500、分位族静默返 0（2026-10-30 实测 AAPL.O；AAPL 正常）。
_US_EXCH_SUFFIX = re.compile(r"^(?P<base>[A-Z][A-Z0-9]*)[.\-](?:O|N|A|K|P|OQ|NQ|US)$")
_US_CLASS_SEP = re.compile(r"^(?P<base>[A-Z][A-Z0-9]*)[.\-](?P<cls>[A-Z])$")


def _normalize_us(s: str, catalog: "Catalog | None") -> str:
    """美股代码归一：仅在离线代码表能确认时改写，避免误伤真实代码（如 ``O``）。"""
    if not s or catalog is None:
        return s
    try:
        universe = catalog.symbols_set("us")
    except Exception:  # 代码表缺失/损坏时不改写，交由上游报错
        return s
    if not universe or s in universe:
        return s
    # 类别股优先：BRK.B / BRK-B → BRK_B（注册表用下划线分类别）
    m = _US_CLASS_SEP.match(s)
    if m:
        candidate = f"{m.group('base')}_{m.group('cls')}"
        if candidate in universe:
            return candidate
    # 交易所后缀：AAPL.O / AAPL.N → AAPL
    m = _US_EXCH_SUFFIX.match(s)
    if m and m.group("base") in universe:
        return m.group("base")
    return s


def normalize_symbol(symbol: str, *, market: str | None = None,
                     catalog: "Catalog | None" = None) -> str:
    """三市场对称标的代码归一：
    - A 股：去 ``cn./sh./sz./bj.`` 前缀与 ``.SH/.SZ/.BJ`` 后缀；
    - 港股：去 ``hk.`` 前缀与 ``.HK`` 后缀，港股语境或显式 HK 标记下 1–4 位数字左补零至 5 位（``700.HK``/``hk.700`` → ``00700``）；
    - 美股：去 ``us.`` 前缀，在 ``market="us"`` 或显式美股后缀/类别写法下按代码表消解（``AAPL.O`` → ``AAPL``、``BRK.B``/``BRK-B`` → ``BRK_B``）。

    例：``sh.600519.SH`` → ``600519``；``00700.HK`` → ``00700``；``aapl`` → ``AAPL``。
    """
    s = str(symbol).strip()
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
        s = _normalize_us(s, catalog)
    return s


@dataclass
class BatchResult:
    """批量调用结果：成功项与错误（票级或批级，视调用入口而定）。

    requests 记录本次共发出多少次 HTTP 请求——批量解决 429 的关键指标
    （429 按请求次数限流，免费档 500 次/小时、5000 次/日）。
    ec_cost 是各批 EC 消耗合计（网关按计算量计费，批量省请求次数不省 EC；
    网关未回传时为 0）。
    """

    results: dict[str, Any] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    requests: int = 0
    requested: int = 0
    error_details: dict[str, "BatchError"] = field(default_factory=dict)
    ec_cost: int = 0
    truncated: bool = False
    """结果是否未覆盖全部请求标的（True 时 ``results`` 是请求集的子集）。

    触发场景：批量原生接口的准全市场空参捷径（``NATIVE_FULL_MARKET_MIN``）
    下服务端只返回「非停牌全市场」，停牌/ETF/索引外标的静默缺席；拼接路径
    缺票会直接抛 ``batch_missing``，不会静默截断。调用方据此判断是否需要
    用单票接口补齐名单。
    """

    def to_df(self) -> Any:
        """转长表 DataFrame：每标的一行（值为 MAP 时字段展平，symbol 列在最前）。

        errors 中的失败标的不进表；results 为空时返回空表。
        """
        rows = []
        for sym, v in self.results.items():
            rows.append({"symbol": sym, **v} if isinstance(v, dict)
                        else {"symbol": sym, "value": v})
        return _to_dataframe(rows)


@dataclass(frozen=True)
class BatchError:
    """Structured metadata for a failed symbol or batch key in BatchResult."""

    key: str
    message: str
    code: str = ""
    status: int | None = None
    retryable: bool = False


def _chunked(seq: list[Any], size: int) -> Iterator[list[Any]]:
    """把序列切成 size 大小的连续片（保序）。"""
    for i in range(0, len(seq), size):
        yield seq[i:i + size]


# ---- 服务端版本提示（X-WM-SDK-Upgrade）----
# 网关按 X-WM-Client 判定版本落后时在响应上挂：
#   X-WM-SDK-Upgrade: latest=4.9.1; min=1.22.2; client=wmshare-py/1.19.0
# 本进程内同一 (client, latest, min) 只警告一次——老用户每天跑批量任务，
# 每次都刷一条警告会把真正的错误盖掉。
_UPGRADE_HINT_LOCK = threading.Lock()
_UPGRADE_HINT_SEEN: set[tuple[str, str, str]] = set()
_UPGRADE_HEADER_RE = re.compile(
    r"(?i)\b(latest|min|client)\s*=\s*([^;]+)")


def _parse_sdk_upgrade_header(raw: str) -> tuple[str, str, str] | None:
    """解析 X-WM-SDK-Upgrade；缺 client 视为无效（无法判断是否需要提示）。"""
    parts = {k.lower(): v.strip() for k, v in _UPGRADE_HEADER_RE.findall(raw or "")}
    client = parts.get("client", "")
    if not client:
        return None
    return parts.get("latest", ""), parts.get("min", ""), client


def _semver_tuple(v: str) -> tuple[int, int, int]:
    """x.y.z → (x, y, z)，缺位补 0，非法/空串返回 (0,0,0)。

    也接受 ``wmshare-py/1.19.0`` 这种「族/版本」写法：取最后一个 ``/`` 之后的部分。
    只用于「是否低于最低支持版」的粗判：解析失败时按 0 处理（等同「未知」，
    因为服务端已经判定落后才会下发这个头，这里只决定文案措辞）。
    """
    text = str(v or "").strip()
    if "/" in text:
        text = text.rsplit("/", 1)[-1]
    out: list[int] = []
    for part in text.lstrip("vV").split("-")[0].split("+")[0].split(".")[:3]:
        digits = ""
        for ch in part:
            if not ch.isdigit():
                break
            digits += ch
        out.append(int(digits) if digits else 0)
    while len(out) < 3:
        out.append(0)
    return out[0], out[1], out[2]


def _xs_literal(v: Any) -> str:
    """Python 值 → XS 字面量。

    XS 的空值是 ``nil``（不接受 JSON 的 ``null``），因此 None 必须单独映射；
    其余 string/number/bool/array/map 与 JSON 字面量一致。
    """
    if v is None:
        return "nil"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return json.dumps(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_xs_literal(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_xs_literal(str(k))}: {_xs_literal(x)}"
                               for k, x in v.items()) + "}"
    return json.dumps(v, ensure_ascii=False)


# kline.snapshot 23 字段（目录顺序）与 snapshot_batch 索引 $指标 的映射。
# (None, 字段) = 索引未物化（$KLINE_* 为 cursor 侧指标），适配时置 None。
_SNAPSHOT_BATCH_FIELDS: tuple[tuple[str | None, str], ...] = (
    ("$SYMBOL", "symbol"), ("$NAME", "name"), ("$CLOSE_LAST", "close"),
    ("$PERCENT_LAST", "percent"), ("$VOLUME_LAST", "volume"),
    ("$AMOUNT_LAST", "amount"), ("$MV_LAST", "mv"), ("$MV_FREE_LAST", "mv_free"),
    (None, "kline_date"), (None, "kline_sas"),
    ("$MA_CLOSE_20_LAST", "ma20"), ("$MA_CLOSE_60_LAST", "ma60"),
    ("$MA120_LAST", "ma120"), ("$CHG_5D_LAST", "chg_5d"),
    ("$CHG_10D_LAST", "chg_10d"), ("$CHG_20D_LAST", "chg_20d"),
    ("$CHG_90D_LAST", "chg_90d"), ("$ROI_NERAST_1", "roi_1y"),
    ("$VOL_RATIO_5_LAST", "vol_ratio_5"), ("$MA60_UP_LAST", "ma60_up"),
    ("$INDUSTRY_CUR_1", "industry"), ("$IS_SUSPEND", "is_suspend"),
    ("$IS_ST", "is_st"),
)


def _adapt_snapshot_batch(rows: Any, syms: list[str], name: str,
                          *, allow_missing: bool = False) -> dict[str, dict]:
    """kline.snapshot_batch 原始行 [{row, values}] → {标的: snapshot 23 字段 MAP}。

    values 的 $指标键平化为 snapshot 的扁平字段名（均线/涨跌类逐值一致，2026-11-16
    实测）；kline_date/kline_sas 索引未物化，置 None。请求了但索引无行的标的按
    call_batch 同口径抛 batch_missing。
    """
    out: dict[str, dict] = {}
    for row in rows or []:
        v = (row or {}).get("values") or {}
        sym = str(v.get("$SYMBOL") or "")
        if not sym:
            continue
        out[sym] = {flat: (None if k is None else v.get(k))
                    for k, flat in _SNAPSHOT_BATCH_FIELDS}
    if allow_missing:
        # 捷径模式下服务端返回全市场，只保留请求集合内的标的
        out = {s: out[s] for s in syms if s in out}
    missing = [s for s in syms if s not in out]
    if missing and not allow_missing:
        raise ApiError(
            f"{name}: 批量返回缺少 {len(missing)} 个标的：{missing[:10]}"
            + (f" 等 {len(missing)} 个" if len(missing) > 10 else ""),
            code="batch_missing",
        )
    return out


# 逐票拼接 → 批量原生接口自动路由表：值 = (批量实现名, 适配器)。
# 命中时列表入参不再拼 N 次单票调用，而是一次 eval 调批量实现再整形回逐票合同——
# EC 从 N×单票首算（snapshot 均线 10,250/票）降为按量（snapshot_batch ≈58 EC/票）。
BATCH_NATIVE_ROUTES: dict[str, tuple[str, Any]] = {
    "kline.snapshot": ("kline.snapshot_batch", _adapt_snapshot_batch),
}
# 达到此票数的清单视为「准全市场」：批量原生调用改传空数组（服务端全市场
# 一次投影 + 客户端过滤），避免数组字面量按 AST 逐元素计费。
# 阈值与服务端对齐（2026-11-18）：上游 snapshot_batch 对去重 ≥2000 的清单
# 本来就走全市场无过滤扫描（5,693 行 ≈14.8 万 EC，与空参捷径冷启动同价），
# 而空参捷径按自然日 memo（复跑 ≈28 EC）——SDK 阈值高于服务端只会白白错过复跑折扣。
# 代价：捷径语义=非停牌全市场，大清单里的停牌标的会进 truncated——
# 用小清单（<阈值）补拉即可（逐票按量路径含停牌行，≈58 EC/票）。
NATIVE_FULL_MARKET_MIN = 2000
# 逐票拼接告警阈值：非原生路由接口 ≥ 该票数时提示 EC 线性放大（仅告警不阻断）。
SPLICE_WARN_MIN = 200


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


def estimate_cost(name: str, params: dict[str, Any] | None = None, *,
                  native_batch_min: int = 3) -> dict:
    """EC 消耗区间估算（纯离线，发不发请求都在此返回）。

    ``Client.cost_estimate`` 的模型本体；没有成本模型的接口如实
    返回 ``ec_lo=ec_hi=None``（绝不编造数字）。
    """
    orig_name = name
    name = _COST_FRIENDLY_ALIASES.get(name, name)
    out: dict[str, Any] = {"name": orig_name, "requests": 1,
                           "ec_lo": None, "ec_hi": None, "model": "", "note": ""}
    p = params or {}
    # 2026-12-03 实测高耗与面板校准档（来自 metering.ec_cost 实拍）：
    if name == "calendar.days":
        out.update(ec_lo=40, ec_hi=200, model="measured",
                   note="交易日历区间点查（2026-12-03 实测 ≈50~150 EC，热缓存恒低）")
        return out
    if name in ("workout.board", "workout.query"):
        out.update(ec_lo=1_100, ec_hi=80_000, model="measured",
                   note="全市场要约事件表：当日冷首查 ≈75,000 EC，复跑走 m_workout_open:v1 "
                        "memo 仅 ≈1,150 EC（2026-12-03 实测 board 1,128 / query 1,151）")
        return out
    if name == "statements.notes_index":
        out.update(ec_lo=200_000, ec_hi=350_000, model="measured",
                   note="红线高耗：全量年报附注索引扫描（2026-12-03 实测 294,951 EC，"
                        "单次即超 MCP 默认预算帽，按需调用勿循环）")
        return out
    if name == "cbond.board":
        out.update(ec_lo=50_000, ec_hi=80_000, model="measured",
                   note="全市场可转债面板（2026-12-03 实测 64,403 EC，按日更新一次取全量）")
        return out
    if name == "option.chain" and not p.get("date"):
        out.update(ec_lo=50_000, ec_hi=1_000_000, model="measured",
                   note="未传 date 时可能触发大窗全链扫描（2026-12-03 实测触 1,000,000 EC 封顶）；"
                        "强烈建议显式传近期 date=YYYY-MM-DD")
        return out
    # 2026-12-04 实测档（2026-12-02~04 新增面，来自 api_pack 实拍与直呼 probe 的
    # metering 计费；单点实测标区间两端同值，参数变化按比例外推仅供参考）：
    if name == "intl.query_filings":
        out.update(ec_lo=700, ec_hi=1_500, model="measured",
                   note="EDGAR 申报清单（2026-12-03 实拍 730 EC @limit=20；随 limit 线性增长）")
        return out
    if name == "intl.query_filings_recent":
        out.update(ec_lo=1_000, ec_hi=2_000, model="measured",
                   note="全市场近期申报日窗发现链（2026-12-03 实拍 1,228 EC @limit=10）")
        return out
    if name == "intl.filing_forms":
        out.update(ec_lo=4, ec_hi=8, model="measured",
                   note="恒 18 类静态枚举（2026-12-03 实拍 4 EC）")
        return out
    if name == "intl.holdings13f_roster":
        out.update(ec_lo=500, ec_hi=600, model="measured",
                   note="13F 名单制 8 位投资者（2026-12-03 实拍 524 EC）")
        return out
    if name == "intl.holdings13f_holdings":
        out.update(ec_lo=70, ec_hi=120, model="measured",
                   note="单机构单季账本（2026-12-03 实拍 75 EC @period 缺省最新季）")
        return out
    if name == "intl.holdings13f_holders":
        out.update(ec_lo=5_000, ec_hi=6_500, model="measured",
                   note="单标的持牌机构反查（2026-12-03 实拍 5,755 EC @AAPL；热度越高越贵）")
        return out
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
        return out
    if name == "intl.query_profit_forecast_detail":
        out.update(ec_lo=2_500, ec_hi=3_200, model="measured",
                   note="港股逐券商盈利预测明细（2026-12-03 实拍 2,813 EC @00700 limit=20）")
        return out
    if name in ("intl.query_hk_sellshort", "intl.query_us_short_interest",
                "intl.query_sellshort"):
        out.update(ec_lo=1_400, ec_hi=3_700, model="measured",
                   note="港美沽空窄表（2026-12-04 实测 HK 3,619 / US 1,403 EC @limit=20；"
                        "合并面按行内市场分发同档）")
        return out
    if name == "intl.query_delisted":
        out.update(ec_lo=350, ec_hi=280_000, model="measured",
                   note="退市池清单（2026-12-04 直呼 probe 实测：小 limit 浏览 336~436 冷/"
                        "≈54 热；limit=500 常用类 EQ ≈23,000；稀有类×大 limit 冷全扫"
                        " 22,717 行 ≈277,000——12h 结果缓存内仅付一次，稀有类建议"
                        "配 prefix 限定扫描段")
        return out
    if name == "intl.query_etf_list":
        out.update(ec_lo=350, ec_hi=60_000, model="measured",
                   note="ETF 现役清单（2026-12-04 直呼 probe 实测：小 limit 592 冷/"
                        "≈63 热；limit=500 全扫 4,702 行 ≈28,000；12h 结果缓存）")
        return out
    if name == "equity.query_release_batches":
        out.update(ec_lo=150, ec_hi=250, model="measured",
                   note="解禁批次厚口径（2026-12-03 实拍 181 EC @001389 limit=40）")
        return out
    if name == "equity.query_release_holders":
        out.update(ec_lo=50, ec_hi=150, model="measured",
                   note="历史解禁前 N 大（2026-12-03 实拍 55 EC @300910 limit=40）")
        return out
    if name == "cbond.terms":
        out.update(ec_lo=350, ec_hi=500, model="measured",
                   note="转债条款档案（2026-12-03 实拍 403 EC）")
        return out
    if name == "cbond.counts":
        out.update(ec_lo=5_000, ec_hi=8_000, model="measured",
                   note="强赎/下修/回售计数需读正股窗口序列（2026-12-03 实拍 6,451 EC）")
        return out
    if name == "cbond.history":
        out.update(ec_lo=250_000, ec_hi=400_000, model="measured",
                   note="红线高耗：近 N 日历史逐日快照+债 K 合成（2026-12-03 实拍 376,223 EC "
                        "@n=60；N 越大越贵，单次近 MCP 预算帽，勿循环调用）")
        return out
    if name == "text.cctv_daily":
        out.update(ec_lo=65, ec_hi=1_600, model="measured",
                   note="单日联播条目（2026-12-08 深回补 3.6k 信封后 live 复测：memo 命中 65、"
                        "诚实空 96、冷首查 821~1,517 EC——点查成本随 raw 信封集规模线性增长，"
                        "未建 result.data.date 索引（建索引=v2 候选）；memo 720h 按日缓存）")
        return out
    if name == "text.irm_qa":
        out.update(ec_lo=30, ec_hi=29_000, model="measured",
                   note="互动易问答元数据（2026-12-07 live 实测：memo 热 ≈30~32 EC；冷看形态——"
                        "date 空=最新 N 条走最近 200 信封窗 ≈18,000；date 指定日走信封点查但"
                        "命中全库回补大信封 22,800~28,900；按 (date,limit) memo 1h。"
                        "冷高耗根因=信封携带问答全文，读面剥离发生在展平后；"
                        "回补信封按月分片为 v2 候选）")
        return out
    if name == "text.flash_latest":
        out.update(ec_lo=30, ec_hi=16_000, model="measured",
                   note="7x24 快讯最新流（2026-12-07 live 实测：memo 热 ≈29~30 EC；冷 ≈13,600~"
                        "15,400——双腿最近 3 信封全文展平；memo 10m。返回行数受最近 ≈15 分钟"
                        "窗口约束，limit>50 不增加扫描深度）")
        return out
    if name == "cbond.market":
        out.update(ec_lo=100_000, ec_hi=130_000, model="measured",
                   note="全市场转债截面（2026-12-03 实拍 118,206 EC，按日更新一次取全量）")
        return out
    if name in ("cbond.holders", "cbond.latest_share"):
        out.update(ec_lo=250, ec_hi=350, model="measured",
                   note="转债持有人/转股结果单债点查（2026-12-03 实拍 284 EC；"
                        "查无披露返空对象照常计费）")
        return out
    if name == "moneyflow.snapshot":
        out.update(ec_lo=120, ec_hi=180, model="measured",
                   note="单票资金流快照 16 字段（2026-12-03 实拍 141 EC）")
        return out
    if name in ("dividend.snapshot", "bonus.snapshot"):
        out.update(ec_lo=170, ec_hi=2200, model="measured",
                   note="单票股息 MAP 快照 19 字段：memo 热 173~278 EC、"
                        "首算冷 ≈2,155 EC（2026-12-04 live，600519/000001；"
                        "按票缓存，逐票循环按票数线性）")
        return out
    if name in ("board.highlow", "board.highlow_page"):
        out.update(ec_lo=1_500, ec_hi=8_000, model="measured",
                   note="盘口异动新高/新低截面单页（20/60/90/240 日窗口；2026-12-04 live 实测 "
                        "1,932 EC @hi60 size=20；查询路径零 memo 恒价，"
                        "成本随 size 缓增 ≈60 EC/行，全量翻页按页数乘）")
        return out
    limit = p.get("limit") or p.get("n") or p.get("lim")
    rows = None
    try:
        rows = int(limit) if limit is not None else None
    except (TypeError, ValueError):
        rows = None
    if name == "kline.at_anchor":
        # 锚点日前 K 线单页直读（2026-12-04 live 实测，600519）：冷读 ≈48 EC/根
        # 线性（120 根 5,795 EC、5 根 253 EC），memo 热 ≈238/页（eval 网关底价，
        # 与 anchor_page 家族口径一致）。区间全史勿逐页手撸：
        # cli.kline.bars(begin=, end=) 自动锚点分页、计费 ≈ 区间实际根数。
        _n = rows if (rows and rows > 0) else 120
        out.update(ec_lo=240, ec_hi=max(6000, _n * 50), model="measured",
                   note=f"n={_n}：冷读 ≈50 EC/根（120 根实测 5,795 EC）、"
                        "memo 热 ≈238/页；区间全史用 cli.kline.bars(begin=, end=)")
        return out
    if name == "moneyflow.last":
        # 实现口径=资金流日更序列取最新一行（query_bars limit=1）；此前别名指向
        # moneyflow.query_last（上游单 MAP 缺陷口径、无档）与实现脱节，2026-12-05 修正。
        out.update(ec_lo=EC_PER_ROW[0], ec_hi=EC_PER_ROW[1], model="rows",
                   note="按 1 行估算（query_bars limit=1 实现口径）× "
                        f"{EC_PER_ROW} EC/行；多字段单票快照用 moneyflow.snapshot")
        return out
    if name in ("moneyflow.valid", "moneyflow.query_valid"):
        # 实测（2026-12-05 live，600519）：20 行 396 / 120 行 2,096——≈17.5 EC/行线性。
        _n = rows if (rows and rows > 0) else 20
        out.update(ec_lo=400, ec_hi=max(2_100, _n * 18), model="measured",
                   note=f"limit={_n}：过滤空行的资金流行 ≈17.5 EC/行（20 行实测 396、"
                        "120 行 2,096）；单次上限 500，长历史走 "
                        "cli.moneyflow.bars(begin=, end=) 锚点分页")
        return out
    if name in ("moneyflow.net_mf", "moneyflow.snapshot_net_mf"):
        # 实测（2026-12-05 live，600519）：16 EC 固定标量读。
        out.update(ec_lo=16, ec_hi=16, model="measured",
                   note="固定标量读（2026-12-05 实测 16 EC）：只取主力净流入一个数；"
                        "多字段单票快照用 moneyflow.snapshot（≈120~180 EC）")
        return out
    if name in ("dividend.rating_all", "income.rating_all"):
        # 实测（2026-12-05 live）：grade=strong（267 行）160,379；无过滤全量 1,687
        #   行触单次 1M 封顶——append ≈600 EC/行 主导，过滤只省 append 不省扫描。
        out.update(ec_lo=160_000, ec_hi=1_000_000, model="measured",
                   note="全量收息榜 append ≈600 EC/行（2026-12-05 实测：grade=strong "
                        "267 行 160k；无过滤全量触单次 1M 封顶）。整表浏览/导出用本面；"
                        "常规取数一律 cli.dividend.rating（够数即停 ≈15k~70k）。"
                        "COLD_CACHE 显式失败不重算")
        return out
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
        return out
    if name in ("index.members_history", "indices.members_daily"):
        # 实测（2026-12-05 live）：hs300 1 个月与 12 个月窗口同价 54,994——固定整表读。
        out.update(ec_lo=54_994, ec_hi=54_994, model="measured",
                   note="固定整表读（2026-12-05 实测 54,994 EC，1 个月与 12 个月窗口"
                        "同价；过滤区间不影响计费，as_of=表内最新快照日）。"
                        "现时点成分清单用 cli.index.members")
        return out
    if name in ("index.trend", "indices.trend"):
        # 实测（2026-12-05 live，hs300 5y 窗）：v2 命中 139,063 / v1 回退命中 91,307——
        # memo 缓存命中不降本，服务端分位现算主导；窗口参数不影响计费。
        out.update(ec_lo=91_307, ec_hi=139_063, model="measured",
                   note="单键序列+服务端分位现算（2026-12-05 实测：v2 含 dy 分位 "
                        "139,063 EC、v1 回退 91,307 EC，缓存命中不显著降本，窗口"
                        "不影响计费）。批量取多键指数估值序列请逐键调用并先 "
                        "cost_estimate 评估预算")
        return out
    if name.startswith(("kline.query_bars", "moneyflow.query_bars",
                        "kline.bars", "moneyflow.bars",
                        "bonus.query_list", "cbond.query")):
        if p.get("begin") and p.get("end") and not name.startswith(("bonus.", "cbond.")):
            # 日 K/资金流区间查询走锚点分页：服务端窗口右端锚在 anchor，只物化
            # ≤end 的行、覆盖 begin 即停——计费 ≈ 区间实际根数（不客户端砍量、
            # 不静默截断）。估算用自然日跨度的交易日密度区间，不是承诺。
            # 门面名（cli.kline.bars）与目录名（kline.query_bars）都在匹配面里：
            # 4.9.0 前只认目录名，而目录合同并不接受 begin/end——区间唯一可达
            # 入口是友好门面，按门面名估算却落空。
            days = max(1, abs(_days_between(p["begin"], p["end"])) + 1)
            lo = int(days * 0.6) + 5
            out.update(ec_lo=lo * EC_PER_ROW[0], ec_hi=days * EC_PER_ROW[1],
                       model="range_rows",
                       note=f"区间 {p['begin']}~{p['end']} 计费 ≈区间内实际根数"
                            f"（交易日密度经验区间 0.6~1.0 根/自然日，上界 {days} 自然日）"
                            f"× {EC_PER_ROW} EC/行；SDK 锚点切片补齐，每片 ≤ max_limit 行")
            return out
        if p.get("begin") and p.get("end"):
            # 分红/转债条款等区间单次请求 limit（Client 默认 max_limit=500）；
            # 区间超出单次上限时门面显式报错（不静默截断）
            n = rows if (rows and rows > 0) else 500
            out.update(ec_lo=n * EC_PER_ROW[0], ec_hi=n * EC_PER_ROW[1],
                       model="rows",
                       note=f"区间查询单次请求 {n} 行（Client 默认 max_limit=500，"
                            f"超出会显式报错）× {EC_PER_ROW} EC/行")
            return out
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
            return out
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
                         "（≈区间实际根数×60~75 EC）或 cli.kline.snapshot(codes)"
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
        out.update(ec_lo=100, ec_hi=200, model="measured",
                   note="单票单交易日一档直读实测 123 EC（2026-11-30，冷热同价："
                        "历史档不可变+memo 永久缓存）；无 OHLC、量额为当日累计；"
                        "无多日循环口，全市场遍历按票数 ×123 EC 量级线性；"
                        "hk/us 同链路（2026-12）按同档首发，以 live 探针复核")
    elif name in ("kline.query_min1_live", "kline.min1"):
        # 当日 1 分钟分时（live memo 读面）：241 桶逐行构造，实测单票单次
        # 63,726 EC（2026-12-01 live，600519；与指数分时 ~6.4 万 EC 同档）。
        # 全市场遍历按票数线性放大（1,638 ETF ≈ 1.04 亿 EC）——批量/全市场
        # 勿用 min1；历史档用 min_bars（≈123 EC/票/日），盘中单票按需读。
        out.update(ec_lo=60000, ec_hi=70000, model="measured",
                   note="单票单次实测 63,726 EC（2026-12-01 live，241 桶逐行构造）；"
                        "全市场遍历按票数线性放大（1,638 ETF ≈ 1.04 亿 EC），"
                        "批量/全市场勿用；历史档用 min_bars（≈123 EC/票/日）")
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
            return out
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
                       note="轻列 70~1,000 EC；重列物化另计（count-only 更低）")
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
    elif name == "equity.query_holdernum_history":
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
        measured = {"sw.share": (3_500, (150, 200)),
               "sw.returns": (7_310, (300, 400)),
               "sw.efficiency": (2_220, (90, 130)),
               "sw.dividend": (1_302, (50, 90))}[name]
        anchor = measured[0]
        lo_rate, hi_rate = measured[1]
        out.update(ec_lo=20 * lo_rate, ec_hi=554 * hi_rate, model="measured",
                   note=f"按行业成员数线性（客户端未知成员数，给实测带）：21 员白酒行业 "
                        f"整面实测 {anchor} EC（含码/名解析与行组装开销，高于裸 CONOF "
                        f"探针）；一级最大 554 员按每成员 {lo_rate}~{hi_rate} EC 推上界；"
                        "传细分行业节点码可显著降本")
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
    elif name == "statements.notes":
        # 实测（2026-11-26 test-api，600519）：显式期 ≈13.8k EC；缺省期需先跑
        # 全量角标解析（note_index 对全域初步表做 4000 档扫描+聚合）≈68 万 EC；
        # 未入库科目（目录无此 code）地板 ≈810 EC。
        if p.get("period"):
            out.update(ec_lo=8_000, ec_hi=30_000, model="measured",
                       note="显式期实测 ≈1.4 万 EC（2026-11-26 test-api）；幅度随"
                            "科目的域数（每域一次 80 档初步表扫描+卡片组装）")
        else:
            out.update(ec_lo=650_000, ec_hi=1_000_000, model="measured",
                       note="缺省期=脚本内先跑附注角标解析 ≈68 万 EC（2026-11-26 "
                            "test-api 实测）；**强烈建议显式传 period**（降至 ≈1.4 万）")
    elif name == "statements.notes_index":
        out.update(ec_lo=900_000, ec_hi=1_000_000, model="measured",
                   note="全量角标一次扫描聚合 ≈97 万 EC（2026-11-26 test-api 实测"
                        " 600519=742 行）；接近沙箱计算上限，勿并发/循环调用")
    elif name == "rptdom.notes_for":
        # 4.5 放行的目录直调面（组合面 cli.statements.notes 同源）。实测
        # （2026-11-26 test-api，600519/MFNS 显式期）单域 ≈4.2k EC；域多的
        # 科目按域数放大（每域一次 80 档初步表扫描+卡片组装）。
        out.update(ec_lo=3_000, ec_hi=30_000, model="measured",
                   note="显式期直调 ≈4.2k EC 起（2026-11-26 test-api 实测），"
                        "幅度随科目的域数线性放大")
    elif name == "rptdom.note_index":
        out.update(ec_lo=650_000, ec_hi=1_000_000, model="measured",
                   note="全量角标一次扫描聚合 ≈68 万 EC（2026-11-26 test-api 实测"
                        " 600519=45 科目）；接近沙箱计算上限，勿并发/循环调用")
    elif name == "rptdom.note_stmt_values":
        out.update(ec_lo=4_000, ec_hi=12_000, model="measured",
                   note="派生集合单档读取 ≈5.4k EC（2026-11-26 test-api 实测 "
                        "600519/2025-12-31，anchors 全科目值一次返回）")
    elif name in ("statements.ops", "rptdom.ops"):
        out.update(ec_lo=5_000, ec_hi=15_000, model="measured",
                   note="经营域单卡直读 ≈7.2k~8.4k EC（2026-12-05 实测 "
                        "600519 采购 4 行=7,198 / 600497 储量 20 行=8,392），"
                        "幅度随行数缓增（rows limit 缺省 200 封顶）")
    elif name in ("statements.ops_domains", "rptdom.ops_index"):
        out.update(ec_lo=5_000, ec_hi=12_000, model="measured",
                   note="域目录一次聚合 ≈8k EC（2026-12-05 实测 7,987，"
                        "18 域白名单）")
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
        else:
            out.update(ec_lo=185, ec_hi=1_600, model="measured",
                       note="单票上榜历史：冷态 ≈1,600 EC（逐 doc 扫全市场行）、"
                            "复跑走数据版本键缓存 ≈185 EC；limit 越小冷态越省")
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
        out.update(ec_lo=200, ec_hi=85_000, model="measured",
                   note="索引全表扫描：冷 ≈8.1 万 EC、当日复跑走 memo ≈200 EC；"
                        "limit 只影响返回行数不影响冷态成本")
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

    elif name == "blocktrade.by_date":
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
                        "复跑走版本键 memo ≈236 EC")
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
    elif name == "futures.settle":
        _ct = str(p.get("contract") or "").strip()
        if _ct:
            out.update(ec_lo=200, ec_hi=8_000, model="estimate",
                       note="按合约代码前缀先过滤再规范化（前缀为空才规范化全量）")
        else:
            out.update(ec_lo=2_000, ec_hi=90_000, model="measured",
                       note="全市场单日 874 行规范化 ≈8.2 万 EC（2026-11-24 live）；"
                            "传 contract/品种前缀可降到数千 EC")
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



    elif name.startswith("indices.trend"):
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
    return out


def _to_dataframe(result: Any) -> Any:
    try:
        import pandas as pd
    except ImportError as e:  # pragma: no cover
        raise UsageError(
            "DataFrame 返回需要 pandas：pip install pandas", code="pandas") from e
    if isinstance(result, list):
        return pd.DataFrame(result)
    if isinstance(result, dict):
        return pd.DataFrame([result])
    raise UsageError(f"结果类型 {type(result).__name__} 无法转 DataFrame", code="dataframe")


def to_output_frame(value: Any) -> Any:
    """2.0 门面返回形态收口：行数组（list[dict]）默认转 DataFrame，其余原样。

    这是「查询/序列类默认 DataFrame」规范的唯一收口点：
      - list[dict] → DataFrame（列序与行序由门面保证：标识列在前、时间升序）
      - dict（MAP/信封）、标量、None → 原样
      - BatchResult 容器 → 原样，仅把 results 里的行数组逐标的转 DF
    两层契约：门面（``cli.ns.method``）给 DataFrame/dict/信封；底层
    ``cli.call`` / ``cli.call_batch`` 保持规范化行数组（``BatchResult.to_df()``
    出长表）。
    """
    if isinstance(value, list):
        return _to_dataframe(value)
    if isinstance(value, BatchResult):
        value.results = {k: (_to_dataframe(v) if isinstance(v, list) else v)
                         for k, v in value.results.items()}
        return value
    return value


def _normalize_field_list(fields: Any) -> list[str] | None:
    """``_fields`` 入参归一：``None`` / ``"a,b"`` / ``["a", "b"]`` → 去重保序列表。"""
    if fields is None:
        return None
    if isinstance(fields, str):
        parts = [s.strip() for s in fields.split(",") if s.strip()]
    elif isinstance(fields, (list, tuple)):
        parts = [str(s).strip() for s in fields if str(s).strip()]
    else:
        raise UsageError(
            '_fields 只接受 list[str] 或逗号字符串（如 "date,close"）', code="params")
    if not parts:
        raise UsageError("_fields 不能为空", code="params")
    return list(dict.fromkeys(parts))


def project_fields(value: Any, fields: Any, *, fname: str = "") -> Any:
    """列投影：按请求顺序保留行/映射中的字段（客户端通用选项，``_fields=``）。

    - 行数组（``list[dict]``）→ 逐行投影；空数组原样返回（无字段可校验）
    - 映射（``dict``）→ 按键投影
    - 标量/``None`` → ``UsageError``（该结果没有字段可投影）

    未知字段抛 ``UsageError`` 并列出可用字段。投影发生在规范化与单位换算
    **之后**，因此不改变数值口径；也**不降低 EC**（EC 按服务端物化行计），
    只收窄返回体与 DataFrame 列宽。函数自带的 ``fields`` 参数（如
    ``valuation.daily_basic``/``screener.query``）是上游参数，与本选项无关。
    """
    req = _normalize_field_list(fields)
    if req is None:
        return value
    label = f"{fname}: " if fname else ""
    if isinstance(value, dict):
        missing = [f for f in req if f not in value]
        if missing:
            raise UsageError(
                f"{label}_fields 含未知字段 {missing}；可用字段：{sorted(value)}",
                code="params")
        return {f: value[f] for f in req}
    if isinstance(value, list):
        if not value:
            return value
        if any(not isinstance(r, dict) for r in value):
            raise UsageError(
                f"{label}_fields 只适用于行/映射结果（存在非映射行）", code="params")
        available: set[str] = set()
        for r in value:
            available.update(r)
        missing = [f for f in req if f not in available]
        if missing:
            raise UsageError(
                f"{label}_fields 含未知字段 {missing}；可用字段：{sorted(available)}",
                code="params")
        return [{f: r.get(f) for f in req} for r in value]
    raise UsageError(
        f"{label}_fields 只适用于行/映射结果（收到 {type(value).__name__}）", code="params")


def _project_batch(value: "BatchResult", fields: Any, *, fname: str = "") -> "BatchResult":
    """对批量结果逐标的做列投影（标量结果保持原样，不报错）。"""
    if fields is None or not value.results:
        return value
    for key, item in list(value.results.items()):
        if isinstance(item, (dict, list)):
            value.results[key] = project_fields(item, fields, fname=fname)
    return value


def normalize_date(value: Any) -> str:
    """日期入参归一（2.0 全库统一 ISO ``YYYY-MM-DD``）。

    接受 ``date``/``datetime``、``YYYY-MM-DD``、紧凑 ``YYYYMMDD``（含 3.11+
    ``fromisoformat`` 原生支持）；非法输入抛 ``UsageError``（不静默透传）。
    """
    if isinstance(value, _dt.datetime):
        return value.date().isoformat()
    if isinstance(value, _dt.date):
        return value.isoformat()
    s = str(value or "").strip()
    try:
        return _dt.date.fromisoformat(s[:10]).isoformat()
    except ValueError:
        raise UsageError(
            f"日期 {value!r} 不合法；需 YYYY-MM-DD（或 YYYYMMDD 紧凑格式）",
            code="range") from None


def _legacy_finpipe_hints() -> str:
    """检测旧版 finpipe 的配置残留（本项目更名前的 env 前缀与凭证路径）。

    只用于在缺凭证报错时指路迁移，不读取、不映射旧配置（更名即全面切新名）。
    """
    found = [k for k in ("FINPIPE_CLIENT_ID", "FINPIPE_CLIENT_SECRET")
             if os.environ.get(k)]
    legacy_file = Path.home() / ".finpipe" / "credentials.env"
    if legacy_file.is_file():
        found.append(str(legacy_file))
    return "、".join(found)


# 免注册访问的终态 429（服务端码）：持续性拒绝，重试只会再被拒一次。配额耗尽之外，
# 公开池还有两种特有的拒绝——单 IP 限流、分到的池分片被停用。
PUBLIC_LIMIT_CODES = frozenset({"IP_RATE_LIMITED", "APP_SUSPENDED"})
TERMINAL_429_CODES = QUOTA_CODES | PUBLIC_LIMIT_CODES

REGISTER_GUIDANCE = "需要独立、稳定的额度请到 https://open.winmale.com 注册免费账号并配置凭证。"
PUBLIC_QUOTA_GUIDANCE = f"免注册额度由全体免注册用户共享，重试无效，请稍后再试；{REGISTER_GUIDANCE}"
PUBLIC_LIMIT_GUIDANCE = (
    "免注册访问按来源网络限流，请稍后重试（批量取数可减少请求次数）；"
    "需要更高频次请到 https://open.winmale.com 注册免费账号并配置凭证。"
)


def _public_pool_disabled(env: dict[str, str]) -> bool:
    """``WMSHARE_DISABLE_ANON`` 为真值时关闭免注册回落（2.8.0 起的迁移逃生口，语义不变）。"""
    return str(env.get("WMSHARE_DISABLE_ANON", "")).strip().lower() \
        not in ("", "0", "false", "no", "off")


# 服务端受控帽低于通用预检线（max_limit，默认 500）的门面在此逐个登记，键=门面全名、
# 值=服务端帽。此前 200~500 区间的 limit 直达服务端撞 INT 受控拒绝（网关映射 500
# INTERNAL_ERROR），2026-11-30 生产实证会诱发平台 agent 短窗重试——客户端先行拦下，
# 语义与 LimitError 一致、零 EC。帽值以服务端常量为准（holdertrade.MAX_SYMBOL_LIMIT）。
_FACADE_LIMIT_CAPS: dict[str, int] = {
    "holdertrade.by_symbol": 200,
    "equity.query_exec_change_history": 200,
    "equity.query_contracts": 200,
}


class Client:
    def __init__(
        self,
        base_url: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        market: str = "cn",
        catalog: Catalog | None = None,
        session: requests.Session | None = None,
        timeout: float = 30.0,
        max_limit: int | None = 500,
        retries: int = 2,
        backoff: float = 0.5,
        backoff_jitter: float = 0.1,
        max_retry_after: float = 10.0,
        validate: bool = True,
        ec_warn_threshold: int | None = 100_000,
        allow_custom_host: bool = False,
        native_batch: bool = True,
        native_batch_min: int = 3,
        _public_pool: bool = False,
    ):
        market = str(market or "cn").strip().lower()
        if market not in ("cn", "hk", "us"):
            raise UsageError(
                f"market 只支持 cn/hk/us，收到 {market!r}", code="market")
        if base_url is not None and (not isinstance(base_url, str) or not base_url.strip()):
            raise UsageError("base_url 必须是非空 URL", code="config")
        if base_url is not None:
            # 端点策略见 _endpoints.py：默认只放行官方主机与本地回环，
            # 其余需显式 opt-in —— OAuth token 会向该 host 明文 POST client_secret。
            validate_base_url(base_url.strip(), allow_custom_host=allow_custom_host)
        self._allow_custom_host = bool(allow_custom_host)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) \
                or not float(timeout) > 0 or not math.isfinite(float(timeout)):
            raise UsageError("timeout 必须为正有限秒数", code="config")
        if isinstance(retries, bool) or not isinstance(retries, int) or retries < 0:
            raise UsageError("retries 必须为非负整数", code="config")
        if isinstance(backoff, bool) or not isinstance(backoff, (int, float)) \
                or not float(backoff) >= 0 or not math.isfinite(float(backoff)):
            raise UsageError("backoff 必须为非负有限秒数", code="config")
        if max_limit is not None and (isinstance(max_limit, bool)
                                      or not isinstance(max_limit, int) or max_limit <= 0):
            raise UsageError("max_limit 必须为正整数或 None", code="config")
        if not isinstance(native_batch, bool):
            raise UsageError("native_batch 必须是布尔值", code="config")
        if isinstance(native_batch_min, bool) or not isinstance(native_batch_min, int) \
                or native_batch_min < 1:
            raise UsageError("native_batch_min 必须是正整数", code="config")
        if not isinstance(_public_pool, bool):
            raise UsageError("_public_pool 必须是布尔值", code="config")
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.client_id = client_id or ""
        self.client_secret = client_secret or ""
        self._public_pool = _public_pool
        if self._public_pool and (self.client_id or self.client_secret):
            raise UsageError(
                "_public_pool 与 client_id/client_secret 不能同时提供："
                "免注册访问不带凭证；配置了凭证请去掉 _public_pool", code="config")
        if bool(self.client_id) != bool(self.client_secret):
            raise AuthError(
                "client_id 与 client_secret 需成对提供。"
                f"不配置则无法取数——{APPID_GUIDANCE}", code="config")
        if not self.client_id and not self._public_pool:
            legacy = _legacy_finpipe_hints()
            raise AuthError(
                "缺少凭证：请先配置自己的开放平台凭证"
                "（构造参数 / WMSHARE_* 环境变量 / ~/.wmshare/credentials.env 任一）。"
                + (f"\n检测到旧版 finpipe 配置（{legacy}）：本项目已更名 wmshare，"
                   "凭证配置同步改为 WMSHARE_* 环境变量 / ~/.wmshare/credentials.env，"
                   "旧配置不再被读取，请迁移。\n" if legacy else "\n")
                # 报错即引导：未配置凭证时首选 Client.from_env()——凭据双缺时自动
                # 走免注册免费试用（真实数据、按来源网络限流）。回落被关闭
                # （WMSHARE_DISABLE_ANON=1）时 from_env 也会落到本错误，故文案必须
                # 自解释，不能把「去用 from_env()」当唯一出口。
                + "未配置凭证可改用 wmshare.Client.from_env()：凭据双缺时自动免注册"
                  "免费试用（真实数据）。若已在 from_env() 中仍见本错误，说明设置了"
                  " WMSHARE_DISABLE_ANON=1 关闭免注册访问，请直接配置上述凭证。\n"
                + f"{APPID_GUIDANCE}",
                code="config")
        self.market = market
        self.catalog = catalog or load()
        self._owns_session = session is None
        self.session = session or requests.Session()
        session_headers = getattr(self.session, "headers", None)
        if session_headers is not None:
            session_headers.setdefault("User-Agent", f"wmshare/{SDK_VERSION}")
            # 来源标记：网关按此头落库 call_log（client 字段），审计可区分
            # SDK/MCP/裸 HTTP。MCP 层会覆写为 wmshare-mcp/<版本>（mcp/core.py）。
            session_headers.setdefault("X-WM-Client", f"wmshare-py/{SDK_VERSION}")
        self.timeout = timeout
        self.max_limit = max_limit
        # 批量原生路由开关：命中 BATCH_NATIVE_ROUTES 的接口收列表时自动改走
        # 批量实现（如 kline.snapshot → kline.snapshot_batch，EC 按量而非 N×单票）。
        # native_batch_min 以下的列表仍走拼接——极小列表首触更便宜，且保留逐票语义。
        self.native_batch = native_batch
        self.native_batch_min = native_batch_min
        self.retries = max(0, int(retries))
        self.backoff = backoff
        if isinstance(backoff_jitter, bool) or not isinstance(backoff_jitter, (int, float)) \
                or not 0 <= float(backoff_jitter) < 1 \
                or not math.isfinite(float(backoff_jitter)):
            raise UsageError("backoff_jitter 需在 [0, 1)", code="config")
        if isinstance(max_retry_after, bool) or not isinstance(max_retry_after, (int, float)) \
                or not float(max_retry_after) >= 0 or not math.isfinite(float(max_retry_after)):
            raise UsageError("max_retry_after 必须为非负有限秒数", code="config")
        if ec_warn_threshold is not None and (
                isinstance(ec_warn_threshold, bool)
                or not isinstance(ec_warn_threshold, int) or ec_warn_threshold <= 0):
            raise UsageError(
                "ec_warn_threshold 必须为正整数（单次 eval EC 提示阈值）或 None（关闭提示）",
                code="config")
        self.backoff_jitter = float(backoff_jitter)
        self.max_retry_after = float(max_retry_after)
        # 开放平台按计算量（EC）计费：批量/多标的脚本按标的数逐票计价，
        # 单次 eval 超过阈值的消耗在响应里直接提示（网关经 meta.metering 回传）。
        self.ec_warn_threshold = ec_warn_threshold
        self.last_ec_cost: int | None = None  # 最近一次成功 eval 的 EC 消耗
        self._validate = validate  # False=关闭单位量级/不变量校验（换算仍执行）
        if not validate:
            # 构造期只提示一次：这是全局开关，调用期反复告警会淹没日志。
            warnings.warn(
                "Client(validate=False) 已关闭单位量级与不变量校验；结果仅供口径诊断，"
                "禁止直接用于数值结论。保留守护请去掉该参数；MCP 侧可查 meta.guards_off。",
                RuntimeWarning, stacklevel=2)
        self._sleep = time.sleep  # 测试注入点：不真实等待
        self._uniform = __import__("random").uniform
        self._token_lock = threading.Lock()
        self._token: str = ""
        self._token_exp: float = 0.0

    # ---- 凭证 ----
    @classmethod
    def from_env(cls, env: dict[str, str] | None = None, **kw: Any) -> "Client":
        """从环境解析凭据构造客户端；凭据双缺时走免注册免费试用（无需注册）。

        解析顺序：显式参数 > 环境变量（``WMSHARE_*``）> 凭据文件（``WMSHARE_CREDENTIALS``）。
        双缺时构造免注册客户端：不申领、不落盘凭据，请求不带访问令牌，由服务端按
        来源网络记账（3.3.0 起取代匿名凭据申领）。``WMSHARE_DISABLE_ANON=1`` 关闭
        这一回落，保持「缺少凭证」报错。
        """
        e = dict(os.environ if env is None else env)
        cred_file = Path(e.get("WMSHARE_CREDENTIALS", DEFAULT_CREDENTIAL_PATH))
        # 解析与权限检查统一走 _credentials.py（MCP 侧 credential_values 同用）。
        for k, v in read_credentials_file(cred_file, env=e).items():
            e.setdefault(k, v)
        base = e.get("WMSHARE_BASE_URL") or e.get("OPEN_PLATFORM_BASE_URL")
        cid = e.get("WMSHARE_CLIENT_ID") or e.get("OPEN_PLATFORM_CLIENT_ID")
        sec = e.get("WMSHARE_CLIENT_SECRET") or e.get("OPEN_PLATFORM_CLIENT_SECRET")
        # 环境变量只在显式参数缺省时注入；凭证成对性由 __init__ 校验（部分配置报错）
        if base:
            kw.setdefault("base_url", base)
        if cid:
            kw.setdefault("client_id", cid)
        if sec:
            kw.setdefault("client_secret", sec)
        # 凭据双缺：走免注册访问（纯本地构造，零网络、零落盘）。回落被关闭
        # （WMSHARE_DISABLE_ANON）或调用方显式给了 _public_pool 时原样交给 __init__，
        # 「缺少凭证」报错只在那条路径上触达。
        if not str(kw.get("client_id") or "").strip() \
                and not str(kw.get("client_secret") or "").strip() \
                and not _public_pool_disabled(e):
            kw.setdefault("_public_pool", True)
        return cls(**kw)

    @property
    def auth_mode(self) -> str:
        """当前访问方式：``"credentials"``（自有应用凭证）或 ``"public_pool"``（免注册访问）。"""
        return "public_pool" if self._public_pool else "credentials"

    @classmethod
    def anonymous(cls, *, refresh: bool = False, **kw: Any) -> "Client":
        """强制用免注册方式构造客户端（忽略环境里已配置的凭证）。

        未配置凭证时 ``Client.from_env()`` 本就走同一条路，通常无需显式调用；
        本方法的用途是「已配置凭证、但这一次仍要免注册」。

        3.3.0 起免注册访问不再申领、落盘凭据：请求不带访问令牌，服务端按来源网络
        记账，额度与频次由全体免注册用户共享。显式传入成对的 ``client_id`` /
        ``client_secret`` 时仍按凭证构造（旧语义不变）。

        :param refresh: 已无意义，仅为兼容旧调用保留。
        .. deprecated:: 3.3.0
           ``refresh``——免注册访问不再落盘凭据，无可刷新之物；将在 5.0.0
           移除（4.0.0 为历史基线重置，未含移除），调用方删掉该参数即可。

        :raises AuthError: ``client_id`` / ``client_secret`` 只给了一个（需成对提供）。
        """
        if refresh:
            warnings.warn(
                "Client.anonymous(refresh=True) 已无意义：3.3.0 起免注册访问不再申领、"
                "落盘凭据，refresh 参数将在 5.0.0 移除；直接删掉该参数即可。",
                DeprecationWarning, stacklevel=2)
        has_id = bool(str(kw.get("client_id") or "").strip())
        has_secret = bool(str(kw.get("client_secret") or "").strip())
        if has_id != has_secret:
            return cls(**kw)  # 只给了一半：交给 __init__ 报「需成对提供」
        if has_id:
            return cls(**kw)  # 显式凭证优先（旧语义）
        kw["_public_pool"] = True
        return cls(**kw)

    # ---- 传输 ----
    RETRY_STATUS = frozenset({429, 500, 502, 503, 504})

    def _terminal_429_code(self, resp: requests.Response) -> str:
        """429 响应体里的服务端 error.code 若属终态（重试无意义）则原样返回，否则空串。"""
        if resp.status_code != 429:
            return ""
        code, _ = self._error_detail(resp)
        return code if code in TERMINAL_429_CODES else ""

    def _retry_after(self, resp: requests.Response | None) -> float | None:
        if resp is None or not hasattr(resp, "headers"):
            return None
        raw = resp.headers.get("Retry-After")
        if not raw:
            return None
        try:
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            return None

    def _delay(self, attempt: int, resp: requests.Response | None) -> float:
        """退避秒数：优先 Retry-After，其次指数退避；可配置对称 jitter。"""
        retry_after = self._retry_after(resp)
        if retry_after is not None:
            base = min(self.max_retry_after, retry_after)
        else:
            base = min(self.max_retry_after, self.backoff * (2 ** attempt))
        if self.backoff_jitter:
            base *= 1.0 + self._uniform(-self.backoff_jitter, self.backoff_jitter)
        return base

    def _sleep_for_retry(self, attempt: int, resp: requests.Response | None) -> None:
        retry_after = self._retry_after(resp)
        if retry_after is not None and retry_after > self.max_retry_after:
            assert resp is not None  # Retry-After 只会来自响应
            self._raise_http_error(resp, stage="request")
        self._sleep(self._delay(attempt, resp))

    def _post(self, url: str, **kw: Any) -> requests.Response:
        """统一 POST 出口：对真实 requests.Session 关闭自动重定向。

        requests 对 307/308 会携带原 POST body 重放到 Location 指向的新 host；
        OAuth 请求体含 client_secret，构造期 host 白名单拦不住这一步，必须在
        传输层关掉。测试替身（FakeSession）没有 allow_redirects 参数，按能力
        探测，避免为了一个安全修复去改全部测试夹具。
        """
        if isinstance(self.session, requests.Session):
            return self.session.post(url, allow_redirects=False, **kw)
        return self.session.post(url, **kw)

    def _request(self, url: str, **kw: Any) -> requests.Response:
        """POST + 429/5xx 指数退避重试；网络异常同样重试并在耗尽后转 WmshareError。"""
        attempts = self.retries + 1
        last: requests.Response | None = None
        for i in range(attempts):
            try:
                resp = self._post(url, **kw)
            except requests.RequestException as e:
                if i == attempts - 1:
                    raise TransportError(
                        f"网络请求失败（已重试 {self.retries} 次）：{e}。"
                        "请检查网络连接与代理设置（国内直连不稳定时可配置 HTTPS_PROXY）。",
                        code="network") from e
                self._sleep_for_retry(i, None)
                continue
            last = resp
            if resp.status_code in self.RETRY_STATUS and i < attempts - 1:
                if self._terminal_429_code(resp):
                    # 终态 429（配额耗尽 / 免注册单 IP 限流 / 池分片停用）：重试只会
                    # 再被拒一次，立即终止本次调用。
                    break
                self._sleep_for_retry(i, resp)
                continue
            return resp
        assert last is not None  # 循环必然 return 或 raise
        return last

    def _safe_detail(self, text: str, limit: int = 300) -> str:
        """上游原文先整体脱敏再截断（顺序不可换）。"""
        return _redact(
            text, self.client_id, self.client_secret,
            getattr(self, "_token", ""),
        )[:limit]

    def _error_detail(self, resp: requests.Response) -> tuple[str, str]:
        """从错误响应中尽力提取服务端 code/message（OAuth 与网关两种格式）。

        上游若回显请求体，code/message 里可能含 client_secret；所有分支统一
        脱敏，避免凭证随异常进入 traceback 与 MCP 的 error 信封。
        """
        raw = resp.text or ""
        try:
            doc = resp.json()
        except ValueError:
            return "", self._safe_detail(raw)
        if not isinstance(doc, dict):
            return "", self._safe_detail(raw)
        err = doc.get("error")
        if isinstance(err, dict):
            code = str(err.get("code") or "")
            msg = str(err.get("message") or err.get("error_description") or "")
            if code or msg:
                return self._safe_detail(code, 120), self._safe_detail(msg)
        # OAuth 规范风格：{"error": "invalid_client", "error_description": "..."}
        if isinstance(err, str):
            return (
                self._safe_detail(err, 120),
                self._safe_detail(
                    str(doc.get("error_description") or doc.get("message") or "")),
            )
        return "", self._safe_detail(raw)

    def _quota_guidance(self) -> str:
        """配额耗尽后的下一步：免注册访问没有「默认应用/周补」可换，只给注册路径。"""
        return PUBLIC_QUOTA_GUIDANCE if self._public_pool else f"{QUOTA_GUIDANCE}{APPID_GUIDANCE}"

    def _raise_http_error(self, resp: requests.Response, *, stage: str) -> NoReturn:
        """把 OAuth/eval 的非 200 响应统一映射为 WmshareError，并附 AppID 引导。"""
        status = resp.status_code
        code, detail = self._error_detail(resp)
        label = f"HTTP {status}" + (f"，{code}" if code else "")
        suffix = f"：{detail}" if detail else ""
        if self._public_pool and status in (401, 403, 429):
            # 免注册访问的拒绝与凭证无关（额度、频次按来源网络共享）：文案不能套用
            # 「检查凭证配置」「换默认应用/等周补」这些自有应用的说法。
            self._raise_public_pool_error(resp, status=status, code=code, label=label, suffix=suffix)
        if status == 429:
            retry_after = resp.headers.get("Retry-After") if hasattr(resp, "headers") else None
            wait = f"（建议 {retry_after} 秒后重试）" if retry_after else ""
            if code in QUOTA_CODES:
                # 配额终态透传服务端原串（如 EC_BALANCE_EXHAUSTED），便于程序化
                # except QuotaError 处理；重试已被 _request 抑制。
                raise QuotaError(
                    f"配额耗尽（{label}）{wait}{suffix}。{self._quota_guidance()}",
                    code=code, status=status, retry_after=self._retry_after(resp))
            raise LimitError(
                f"请求被限流（{label}）{wait}{suffix}。请稍后重试，或申请自己的 AppID 提升额度。"
                f"{APPID_GUIDANCE}",
                code="rate_limited", status=status, retry_after=self._retry_after(resp))
        if stage == "oauth" and status in (400, 401, 403):
            raise AuthError(
                f"OAuth 认证失败（{label}）{suffix}。"
                f"当前 client_id/client_secret 无效。"
                f"{APPID_GUIDANCE}",
                code=code or "oauth_denied", status=status)
        if status in (401, 403):
            if status == 403 and (code == "POLICY_DENIED" or "策略拒绝" in (detail or "")):
                raise AuthError(
                    f"服务端策略拒绝该调用（{label}）{suffix}。"
                    f"这是 AppID 的接口权限范围限制，与额度/凭证无关，换 AppID 不解决，"
                    f"勿反复重试：请到 open.winmale.com 开放平台检查应用权限，"
                    f"或改用无此权限要求的其他接口。",
                    code=code or "policy_denied", status=status)
            raise AuthError(
                f"认证或权限被拒绝（{label}）{suffix}。"
                f"请检查凭证配置；如未申请，按上方指引注册开放平台领取。"
                f"{APPID_GUIDANCE}",
                code=code or "denied", status=status)
        if status >= 500:
            raise ServerError(
                f"服务端错误（HTTP {status}）{suffix}。已自动重试仍失败，请稍后重试；"
                "若持续出现请携带时间与请求名到项目 issues 反馈。",
                code=code or "server", status=status)
        if status == 400 and "market mismatch" in (detail or ""):
            # 网关按 (symbol, market) 对注册表校验的拒绝：给出可执行的中文指引，
            # 不再透传英文原串（批量路径 _assert_same_market 有同款指引口径）。
            m = re.search(r"market mismatch for (\S+):\s*request=(\w+)\s+"
                          r"registry=MARKET_(\w+)", detail or "")
            if m:
                reg = m.group(3).lower()
                raise ApiError(
                    f"标的市场不匹配（{label}）：{m.group(1)} 属于 {reg} 注册表，"
                    f"本次请求却以 market={m.group(2).lower()} 发出。"
                    f"SDK ≥4.9 对 5/6 位代码自动按形态推断市场；推断外的情形"
                    f"（字母码、特殊码长）请 Client(market='{reg}') 换会话市场。",
                    code=code or "http", status=status)
        raise ApiError(f"HTTP {status}{suffix}", code=code or "http", status=status)

    def _raise_public_pool_error(self, resp: requests.Response, *, status: int, code: str,
                                 label: str, suffix: str) -> NoReturn:
        """免注册访问下 401/403/429 的映射；code 取自服务端公开池网关的拒绝原因。"""
        retry_after = resp.headers.get("Retry-After") if hasattr(resp, "headers") else None
        wait = f"（建议 {retry_after} 秒后重试）" if retry_after else ""
        if status == 429:
            if code in QUOTA_CODES:
                raise QuotaError(
                    f"免注册试用额度已用完（{label}）{wait}{suffix}。{PUBLIC_QUOTA_GUIDANCE}",
                    code=code, status=status, retry_after=self._retry_after(resp))
            if code == "IP_RATE_LIMITED":
                raise LimitError(
                    f"本网络的免注册请求次数已达上限（{label}）{wait}{suffix}。"
                    f"{PUBLIC_LIMIT_GUIDANCE}",
                    code="ip_rate_limited", status=status, retry_after=self._retry_after(resp))
            if code == "APP_SUSPENDED":
                raise LimitError(
                    f"免注册访问暂不可用（{label}）{wait}{suffix}：服务端暂停了免注册额度，"
                    f"请稍后重试。{REGISTER_GUIDANCE}",
                    code="pool_unavailable", status=status, retry_after=self._retry_after(resp))
            raise LimitError(
                f"请求被限流（{label}）{wait}{suffix}。{PUBLIC_LIMIT_GUIDANCE}",
                code="rate_limited", status=status, retry_after=self._retry_after(resp))
        if status == 403 and code == "IP_BANNED":
            raise AuthError(
                f"本网络已被禁止免注册访问（{label}）{suffix}。"
                f"配置自有应用凭证后不受此限制。{APPID_GUIDANCE}",
                code="ip_banned", status=status)
        raise AuthError(
            f"免注册访问被拒绝（{label}）{suffix}。"
            f"该调用可能不在免注册试用范围内，或当前服务端不支持免注册访问；"
            f"请到 open.winmale.com 注册免费账号并配置凭证后重试。"
            f"{APPID_GUIDANCE}",
            code=code or "denied", status=status)

    def _get_token(self) -> str:
        if self._token and time.time() < self._token_exp - 60:
            return self._token
        with self._token_lock:
            if self._token and time.time() < self._token_exp - 60:
                return self._token
            resp = self._request(
                f"{self.base_url}/v1/oauth/token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                },
                timeout=self.timeout,
            )
            if resp.status_code != 200:
                self._raise_http_error(resp, stage="oauth")
            try:
                doc = resp.json()
            except ValueError as e:
                raise ApiError(
                    f"OAuth 响应不是合法 JSON（HTTP {resp.status_code}）："
                f"{self._safe_detail(resp.text, 200)}",
                    code="oauth_response", status=resp.status_code) from e
            if not isinstance(doc, dict):
                raise ApiError(
                    f"OAuth 响应格式异常："
                    f"{self._safe_detail(json.dumps(doc, ensure_ascii=False), 300)}",
                    code="oauth_response", status=resp.status_code)
            data = doc.get("data") or doc
            if not isinstance(data, dict):
                data = {}
            token = data.get("access_token")
            if not token:
                raise AuthError(
                    f"OAuth 未返回 access_token："
                    f"{self._safe_detail(json.dumps(doc, ensure_ascii=False), 300)}。"
                    f"{APPID_GUIDANCE}",
                    code="oauth", status=resp.status_code)
            self._token = token
            self._token_exp = time.time() + float(data.get("expires_in", 3600))
            return token

    def _post_authed(self, path: str, body: dict[str, Any]) -> requests.Response:
        """带 OAuth Bearer 的 POST；401 清令牌刷新后重试一次（仅一次，避免环路）。

        免注册访问不带 ``Authorization``：没有令牌可换、可刷新，401 不重试，原样
        交给错误映射（当前服务端不支持免注册访问时会走到这里）。
        """
        url = f"{self.base_url}{path}"
        if self._public_pool:
            return self._request(url, json=body, timeout=self.timeout)

        def call_once() -> requests.Response:
            return self._request(url, json=body, timeout=self.timeout,
                                 headers={"Authorization": f"Bearer {self._get_token()}"})

        resp = call_once()
        if resp.status_code == 401:
            # 令牌可能已失效：清缓存强制刷新后重试一次（仅一次，避免环路）
            self._token = ""
            self._token_exp = 0.0
            resp = call_once()
        return resp

    # ---- eval ----
    def eval(self, xs: str | list[str], *, symbol: str | None = None,
             args: dict | None = None, market: str | None = None,
             mode: str = "call") -> dict:
        """执行 XS，返回完整响应 doc（成功时 data.result 为顶层 return 值）。

        symbol 为求值锚点代码；None 时按客户端市场取默认锚点
        （cn=600519 / hk=00700 / us=AAPL，防 MARKET_MISMATCH）。

        .. warning:: 低层逃生口，不做语法解析、不做白名单，``xs`` 会原样进入
           服务端脚本。**禁止把 LLM 生成或来自不可信输入的字符串传入**；
           Agent 场景请走 ``call()`` / friendly API / MCP 网关（见 SECURITY.md）。
        """
        lines = xs if isinstance(xs, list) else [ln for ln in xs.splitlines() if ln.strip()]
        mk = str(market or self.market or "cn").lower()
        anchor = normalize_symbol(symbol, market=mk, catalog=self.catalog) \
            if symbol is not None else DEFAULT_SYMBOLS.get(mk, "600519")
        body: dict[str, Any] = {
            "symbol": anchor,
            "xs_lines": lines,
            "args": {"print.plain": True, **(args or {})},
            "script_files": {},
            "mode": mode,
        }
        if market := (market or self.market):
            body["market"] = market
        self.last_ec_cost = None  # 每次求值重置：消耗只归因于本次调用
        resp = self._post_authed("/v1/analysis/xs/eval", body)
        if resp.status_code != 200:
            self._raise_http_error(resp, stage="eval")
        try:
            doc = resp.json()
        except ValueError as e:
            raise ApiError(
                f"eval 响应不是合法 JSON（HTTP {resp.status_code}）："
                f"{self._safe_detail(resp.text, 200)}",
                code="response", status=resp.status_code) from e
        if not isinstance(doc, dict):
            raise ApiError(
                f"eval 响应格式异常："
                f"{self._safe_detail(json.dumps(doc, ensure_ascii=False), 300)}",
                code="response", status=resp.status_code)
        if not doc.get("success", True):
            err = doc.get("error") or {}
            code = str(err.get("code") or "eval")
            message = str(err.get("message") or self._safe_detail(
                json.dumps(doc, ensure_ascii=False), 200))
            if code.upper() in QUOTA_CODES:
                # HTTP 200 信封里的配额终态：同样不重试、透传原串。
                raise QuotaError(
                    f"eval 失败：{code} {message}。{self._quota_guidance()}",
                    code=code, status=resp.status_code)
            if "RATE" in code.upper() or "QUOTA" in code.upper():
                raise LimitError(
                    f"eval 失败：{code} {message}。"
                    f"请稍后重试，或申请自己的 AppID 提升额度。"
                    f"{APPID_GUIDANCE}", code=code, status=resp.status_code)
            raise ApiError(f"eval 失败: {code} {message}", code=code,
                           status=resp.status_code)
        self._consume_metering(doc)
        self._consume_upgrade_hint(resp)
        return doc

    def _consume_upgrade_hint(self, resp: requests.Response) -> None:
        """读取服务端版本提示头 X-WM-SDK-Upgrade，本进程内每族只提示一次。

        网关按 X-WM-Client 判定版本，落后时在成功响应上挂
        ``X-WM-SDK-Upgrade: latest=x.y.z; min=x.y.z; client=wmshare-py/1.2.3``。
        这里读它并转成 Python 警告——否则升级提示只活在 HTTP 头里，用户永远看不到。

        只警告一次（按 family+version），避免每次取数都刷屏；``Client(ec_warn_threshold=...)``
        之外**不新增开关**：想安静用 ``warnings.simplefilter`` 压，符合标准库语义。
        """
        headers = getattr(resp, "headers", None) or {}
        raw = headers.get("X-WM-SDK-Upgrade") or headers.get("x-wm-sdk-upgrade")
        if not raw:
            return
        parsed = _parse_sdk_upgrade_header(raw)
        if parsed is None:
            return
        latest, min_ver, client = parsed
        marker = (client, latest, min_ver)
        with _UPGRADE_HINT_LOCK:
            if marker in _UPGRADE_HINT_SEEN:
                return
            _UPGRADE_HINT_SEEN.add(marker)
        below_min = bool(min_ver) and _semver_tuple(client) < _semver_tuple(min_ver)
        head = ("当前 SDK 低于最低支持版本" if below_min
                else "当前 SDK 落后于最新版")
        latest_txt = f"最新 {latest}" if latest else "最新版未知"
        # latest 缺失（服务端未拉到 PyPI）时不能拼出 "wmshare>=" 这种空约束。
        cmd = (f'pip install -U "wmshare>={latest}"' if latest
               else "pip install -U wmshare")
        warnings.warn(
            f"{head}（客户端 {client}，{latest_txt}"
            + (f"，最低支持 {min_ver}" if min_ver else "") + "）。"
            f"升级：{cmd}。"
            "旧版在批量取数上会按票线性放大 EC（如 kline.snapshot 逐票拼接），"
            "升级后自动路由批量接口。",
            RuntimeWarning, stacklevel=4)

    def _consume_metering(self, doc: dict) -> None:
        """读取网关回传的 EC 消耗（meta.metering["analysis.ec_cost"]），超阈值告警。

        EC 是开放平台的计算量计费单位：多标的脚本按标的数逐票计价，
        批量省的是请求次数不是 EC——大消耗必须当场可见，否则配额会被静默打穿。
        """
        metering = (doc.get("meta") or {}).get("metering") or {}
        ec = metering.get("analysis.ec_cost")
        if not isinstance(ec, (int, float)) or isinstance(ec, bool) or ec <= 0:
            return
        self.last_ec_cost = int(ec)
        if self.ec_warn_threshold is not None and self.last_ec_cost >= self.ec_warn_threshold:
            warnings.warn(
                f"本次 eval 消耗 {self.last_ec_cost} EC（提示阈值 {self.ec_warn_threshold}）。"
                "EC 按计算量计费：多标的脚本按标的数逐票计价，批量省请求次数不省 EC；"
                "全市场快照类数据优先用服务端一次取数接口（如 cli.moneyflow.board()），"
                "或缩小标的范围。Client(ec_warn_threshold=None) 可关闭本提示。",
                stacklevel=3)

    def eval_result(self, xs: str | list[str], **kw: Any) -> Any:
        doc = self.eval(xs, **kw)
        data = doc.get("data") or {}
        return data.get("result")

    # ---- 目录驱动的调用门面 ----
    def _canon_symbol(self, symbol: str) -> str:
        """标的代码归一：按客户端市场消解美股交易所后缀与类别股写法（见 normalize_symbol）。"""
        return normalize_symbol(symbol, market=self.market, catalog=self.catalog)

    # 市场推断白名单域：字母码 ticker 只在这些域推断为 us——其余域的字母参数可能是
    # 指标码/宏观码/品种码（macro、"Au99.99"），猜市场会把请求误路由到错误注册表。
    _MARKET_INFER_ALPHA_PREFIXES = ("kline.", "notice.", "intl.")

    def _resolve_call_market(self, name: str, sym_value: str | None,
                             kwargs: dict[str, Any]) -> str | None:
        """解析本次调用的 market：显式 kwargs > 标的显式前后缀/形态推断 > None（回落会话默认）。

        4.9.0 行为修正：此前 ``call()`` 从不向 eval 传 market，body.market 恒为
        会话默认（默认 "cn"）——5 位港股码在 cn 客户端发出必报 MARKET_MISMATCH；
        notice 族显式传的 market= 只是目录参数、落到 XS 脚本层，到不了网关路由
        读的 body 层（两层 market 互不校验）。推断与 ``_stmt_xs.infer_market``
        同表（6 位=cn / 5 位=hk / 字母=us），支持 ``00700.HK``/``hk.700``/``us.AAPL``
        显式标记；显式 kwargs market 优先（不 pop，目录参数仍需它进脚本行）。
        """
        explicit = kwargs.get("market")
        if isinstance(explicit, str) and explicit.strip():
            return explicit.strip().lower()
        if sym_value:
            raw_s = str(sym_value).strip()
            if _HK_PREFIX.match(raw_s) or _HK_SUFFIX.search(raw_s):
                return "hk"
            if _US_PREFIX.match(raw_s):
                return "us"
            if _SYM_PREFIX.match(raw_s) or _SYM_SUFFIX.search(raw_s):
                return "cn"
            s = self._canon_symbol(raw_s)
            if s.isdigit() and len(s) in (5, 6):
                return infer_market(s)
            if not s.isdigit() and name.startswith(self._MARKET_INFER_ALPHA_PREFIXES):
                # 指数/行业选择器键不是美股 ticker：index.hs300 / industry.S11 /
                # 399300.INDEX 的市场由会话（或显式 market）决定。此前一律猜 us，
                # 把 cn 指数查到 us 库 → index.bars/kline.bars(index.*) 全空
                # （2026-12-03 生产实证）。
                low = raw_s.lower()
                if low.startswith(("index.", "industry.")) or low.endswith(".index"):
                    return None
                return "us"
        return None

    def _resolve_function(self, name: str) -> dict:
        """目录函数查找；把「指标码当函数名」「组合门面名当 cli.call 名」两类
        误用补成可执行的指引。"""
        try:
            return self.catalog.function(name)
        except CatalogError as e:
            if name.split(".", 1)[0] == "indicator":
                raise CatalogError(
                    f"{e}\n提示：调用入口只接受目录函数名（cat.functions_by_domain() 可查）；"
                    "指标码不是函数名——一票多码用 cli.indicator.metrics(sym, codes)，"
                    "全市场指标请逐票调用。", code="function") from e
            # 4.9.5：组合门面名（如 "kline.bars"）不是目录函数。estimate_cost
            # 提示、文档示例里常见这类写法，直接报「未知函数」会让人在 cli.call
            # 字符串路径上编造；友好层确有同名方法时指回属性访问。惰性导入
            # wmshare.api 防循环（运行时两模块均已加载，异常兜底不挡原错误）。
            if name.count(".") == 1:
                ns, _, method = name.partition(".")
                try:
                    from wmshare.api import FRIENDLY_INDEX  # noqa: PLC0415
                except Exception:  # noqa: BLE001 —— 导入失败退回原错误
                    friendly: list = []
                else:
                    friendly = FRIENDLY_INDEX
                if any(len(e) > 2 and e[1] == ns and e[2] == method
                       for e in friendly):
                    raise CatalogError(
                        f"{e}\n提示：{name} 是组合门面（友好层方法），不是目录函数——"
                        f"请用 cli.{ns}.{method}(...) 属性访问；estimate_cost 等"
                        "提示里的函数名可直接传给 cli.call，组合门面名不行。",
                        code="function") from e
            raise

    def _require_lines(self, name: str) -> list[str]:
        """函数命名空间不在 sys/init 预载链时，自动补 xs.require（幂等）。"""
        ns = name.split(".", 1)[0]
        inv = self.catalog.inventory
        if ns in (inv.get("preloaded_libs") or []):
            return []
        entry = (inv.get("domains") or {}).get(ns, {}).get("entry")
        return [f'xs.require("{entry}")'] if entry else []

    # 标的参数自动归一；stock_code 用于 notice.query_find 等底层函数。
    # 批量识别只用 BATCH_SYMBOL_PARAMS，避免把 stock_code 误当成可批量首个参数。
    # code 是 cbond/macro 域对标的参数的叫法（cbond.call_hits(code, trig)），
    # 与 sym/stk 同义，同样归一代码写法。
    SYMBOL_PARAMS = ("sym", "symbol", "stk", "stock_code", "code")
    BATCH_SYMBOL_PARAMS = ("sym", "symbol", "stk", "code")
    # 大小写敏感、不能做裸码归一的域（2026-11-25 实测踩过）：
    # gold 的品种码形如 Au99.99 / Au(T+D)，而 V2 存储键同名大小写敏感；
    # normalize_symbol 会把它拼上 .SGE 再转大写（AU99.99.SGE），查不到任何行。
    # 这些域的 code 原样下发，归一由脚本侧 gold.norm_code 负责（只剥前后缀）。
    RAW_SYMBOL_NAMESPACES = frozenset({"gold"})
    # 通用别名 → 函数实际参数名：用户按目录习惯写 symbol= / sym= 时自动落到该
    # 函数的真实标的名（cbond.of_stock 叫 stk、cbond.call_hits 叫 code）。
    SYMBOL_ALIASES = ("symbol", "sym")

    def _resolve_symbol_alias(self, name: str, params: list[dict],
                              kwargs: dict[str, Any]) -> dict[str, Any]:
        """把通用的 symbol= / sym= 落到该函数真实的标的名上。

        目录里标的参数叫法不统一（kline 用 sym、cbond.of_stock 用 stk、
        cbond.call_hits 用 code）。用户不该为此记三套名字，故：
        函数有唯一标的名、且该名未被传、且恰好传了一个别名时，改名。
        歧义（同时传 sym= 与 symbol=）或函数没有标的名时不动，交给常规校验报错。
        """
        sym_names = [p["name"] for p in params if p["name"] in self.SYMBOL_PARAMS]
        if len(sym_names) != 1:
            return kwargs
        real = sym_names[0]
        if real in kwargs:
            return kwargs
        given = [a for a in self.SYMBOL_ALIASES if a in kwargs]
        if len(given) != 1 or given[0] == real:
            return kwargs
        out = dict(kwargs)
        out[real] = out.pop(given[0])
        return out

    def _build_call_line(self, name: str, params: list[dict], kwargs: dict[str, Any],
                         *, sym_override: str | None = None,
                         sym_param: str | None = None) -> str:
        """校验参数并生成单次调用字面量（含标的一体化归一）。"""
        def _validate(p: dict, value: Any) -> None:
            kind = p.get("type", "any")
            valid = True
            if kind == "string":
                valid = isinstance(value, str)
            elif kind == "int":
                valid = isinstance(value, int) and not isinstance(value, bool)
            elif kind == "float":
                valid = (isinstance(value, (int, float)) and not isinstance(value, bool)
                         and math.isfinite(float(value)))
            elif kind == "bool":
                valid = isinstance(value, bool)
            elif kind == "array":
                valid = isinstance(value, (list, tuple))
            elif kind == "object":
                valid = isinstance(value, dict)
            if not valid:
                raise UsageError(
                    f"{name}: 参数 {p['name']} 需要 {kind}，收到 {type(value).__name__}",
                    code="params")
            allowed = p.get("enum")
            if allowed is not None and value not in allowed:
                raise UsageError(
                    f"{name}: 参数 {p['name']}={value!r} 不在允许值 {allowed} 内",
                    code="params")

        known = {p["name"] for p in params}
        unknown = set(kwargs) - known
        if unknown:
            raise UsageError(f"{name}: 未知参数 {sorted(unknown)}；合法参数 {sorted(known)}",
                             code="params")
        for p in params:
            provided = p["name"] in kwargs or (sym_override is not None and p["name"] == sym_param)
            if p["name"] in kwargs:
                _validate(p, kwargs[p["name"]])
            if not provided and "default" not in p and p.get("required"):
                raise UsageError(f"{name}: 缺少必填参数 {p['name']}", code="params")
        # 下界 Fail-Fast（0 EC）：limit/lim/n <= 0 不得穿透到服务端静默回落默认条数
        # 或内核默认 200 行（docs/INTERFACE_SPEC.md §2.2 规则 3）；
        # 目录显式声明 default=0 的受控枚举面（如 board.concept_list limit=0 全量）放行 0。
        for p in params:
            if p["name"] in ("limit", "lim", "n") and p["type"] in ("int", "any"):
                if p["name"] in kwargs:
                    v = kwargs[p["name"]]
                    if isinstance(v, int) and not isinstance(v, bool):
                        if v < 0 or (v == 0 and p.get("default") != 0):
                            raise UsageError(
                                f"{name}: {p['name']}={v} 必须为正整数（>= 1；"
                                "不支持传 0 表示不限条数）",
                                code="params")
        if self.max_limit is not None:
            # "n" 也是窗口根数参数（kline.bars / cbond.bars / cbond.kline_window 都用
            # n）——此前只认 limit/lim，导致 cbond.*(n=10**9) 完全绕过保险丝
            # （2026-11-24 审计实证）。三种命名一视同仁。
            for p in params:
                # type 可能是 "any"（cbond/macro 等 xs 侧 any 签名）——只对真实
                # int 值判定，故放宽类型门不引入误伤。
                if p["name"] in ("limit", "lim", "n") and p["type"] in ("int", "any"):
                    v = kwargs.get(p["name"], p.get("default"))
                    if isinstance(v, int) and not isinstance(v, bool) and v > self.max_limit:
                        # 域级引导：kline/moneyflow 的通用熔断线（500）低于其服务端
                        # 域帽，且更长历史有区间分页入口——只劝「解锁更大请求」会
                        # 把用户推向单笔大页（2026-11-30 实锤的日更反模式）。
                        domain = ""
                        if name.startswith("kline."):
                            domain = (f"；kline 服务端单次窗口上限 {KLINE_SERVER_CAP}，"
                                      "更长历史请用 cli.kline.bars(begin=, end=)"
                                      "（SDK 自动锚点分页、计费≈区间实际根数）")
                        elif name.startswith("moneyflow."):
                            domain = (f"；moneyflow 服务端单次上限 {MONEYFLOW_SERVER_CAP}，"
                                      "更长历史请用 cli.moneyflow.bars(begin=, end=)")
                        raise LimitError(
                            f"{name}: {p['name']}={v} 超过单次请求上限 {self.max_limit}"
                            "（防止单次拉取过大；可在 Client(max_limit=...) 调整，设 None 关闭）"
                            f"{domain}",
                            code="limit")
        # 受控帽低于通用预检线的门面（_FACADE_LIMIT_CAPS）：同样只拦 int 实值，
        # 放行 None/默认值；与上一段同守 max_limit 开关（显式关闭通用线者沿用服务端受控报错）
        cap = _FACADE_LIMIT_CAPS.get(name)
        if cap is not None and self.max_limit is not None:
            for p in params:
                if p["name"] == "limit" and p["type"] in ("int", "any"):
                    v = kwargs.get(p["name"], p.get("default"))
                    if isinstance(v, int) and not isinstance(v, bool) and v > cap:
                        raise LimitError(
                            f"{name}: limit={v} 超过单次上限 {cap}"
                            "（公开合同帽，SDK 同帽预检；更长历史请用"
                            " holdertrade.by_date 按公告日取，或分段查询）",
                            code="limit")
        def _provided(p: dict) -> bool:
            return p["name"] in kwargs or (sym_override is not None and p["name"] == sym_param)

        # 大小写敏感的域（gold 现货品种码）不做裸码归一：见 RAW_SYMBOL_NAMESPACES。
        _raw_sym = name.split(".", 1)[0] in self.RAW_SYMBOL_NAMESPACES

        def _sym(value: str) -> str:
            return value if _raw_sym else self._canon_symbol(value)

        last_provided = max((i for i, p in enumerate(params) if _provided(p)), default=-1)
        args = []
        for i, p in enumerate(params):
            if sym_override is not None and p["name"] == sym_param:
                args.append(_xs_literal(_sym(sym_override)))
            elif p["name"] in kwargs:
                v = kwargs[p["name"]]
                # 标的参数不论目录声明为 string 还是 any 都要归一：
                # cbond.* / macro.* 的标的名在 xs 侧是 any 类型，
                # 只按 type=="string" 判断会漏掉，导致 "601009.SH" 原样下发。
                if p["name"] in self.SYMBOL_PARAMS and isinstance(v, str):
                    v = _sym(v)
                args.append(_xs_literal(v))
            elif "default" in p:
                args.append(_xs_literal(p["default"]))
            elif i < last_provided:
                # 中段未传且无目录 default：补 nil 保位。调用字面量按位置绑定，
                # 跳过中段参数会把后值错绑到前槽（曾把 payout_max 绑进 payout_min）。
                args.append("nil")
        return f"{name}({', '.join(args)})"

    def call(self, name: str, /, _raw: bool = False,
             _units: str = "base", _fields: Any = None, **kwargs: Any) -> Any:
        """按目录合同调用目录内函数：校验参数 → 生成 XS（自动 require + 规范化）→ eval(call)。

        底层入口保持**规范化行数组**（list[dict]/dict/标量）；DataFrame 默认
        转换在门面层（``cli.ns.method`` → ``to_output_frame``）完成，2.0 起
        本方法不再提供 ``_df``。选项以下划线开头，避免与 XS 参数名冲突：
          _raw=True        跳过 normalize_with 与单位换算，返回 store 原始 Unit
          _units="native"  保留脚本输出的原有单位（字段名仍规范化）；默认 "base" 把
                           目录声明的非基础单位换算为小数/元/股，并做量级与不变量校验
          _fields=...      列投影：只保留指定字段（list 或逗号串），按请求顺序输出；
                           未知字段报 UsageError。在换算之后执行，不改变口径、不降 EC
        参数合同：优先用域目录精修 params；L1 精简条目回退到 inventory 的签名参数。
        标的参数（sym/symbol/stk）自动归一：去 cn./sh./sz./bj. 前缀与 .SH/.SZ/.BJ 后缀。
        """
        if _units not in ("base", "native"):
            raise UsageError('_units 只支持 "base"（默认，换算基础单位）或 "native"（脚本原值）',
                             code="units")
        _normalize_field_list(_fields)  # 早失败：格式错误在发请求前就报
        fn = self._resolve_function(name)
        params = fn.get("params") or self.catalog.inventory_params(name)
        kwargs = self._resolve_symbol_alias(name, params, kwargs)
        # 传列表即批量：标的参数收到 list/tuple 自动转批量。
        # 命中 BATCH_NATIVE_ROUTES 且票数达 native_batch_min 时走批量原生实现
        # （单次 eval、EC 按量）；否则转 call_batch 拼接（≤500，超限 LimitError）。
        for p in params:
            v = kwargs.get(p["name"])
            if (p["name"] in self.BATCH_SYMBOL_PARAMS
                    and isinstance(v, (list, tuple))):
                rest = {k: w for k, w in kwargs.items() if k != p["name"]}
                syms = list(v)
                if self.native_batch and name in BATCH_NATIVE_ROUTES \
                        and len(syms) >= self.native_batch_min:
                    return self._call_native_batch(name, syms, _raw=_raw,
                                                   _units=_units,
                                                   _fields=_fields, **rest)
                return self.call_batch(name, syms, _raw=_raw,
                                       _units=_units, _fields=_fields, **rest)
        call_line = self._build_call_line(name, params, kwargs)
        normalizer = fn.get("normalize_with")
        if normalizer and not _raw:
            lines = [f"__r := {call_line}", f"return {normalizer}(__r)"]
        else:
            lines = [f"return {call_line}"]
        xs = self._require_lines(name) + lines
        symbol = DEFAULT_SYMBOLS.get(str(self.market or "cn").lower(), "600519")
        sym_value = None
        for p in params:
            if (p["name"] in kwargs and p["name"] in self.SYMBOL_PARAMS
                    and str(kwargs[p["name"]] or "").strip()):
                sym_value = str(kwargs[p["name"]])
                symbol = self._canon_symbol(sym_value)
                break
        mkt = self._resolve_call_market(name, sym_value, kwargs)
        # 目录单一源市场守卫（0 EC Fail-Fast）：
        # - internal L1 辅助函数无市场绑定，跳过；
        # - 无标的参数且未显式传 market= 时（如 intl.holdings13f_roster/filing_forms），
        #   若会话默认市场不在函数允许集合，自动路由到函数首个允许市场（免建多市场客户端）；
        # - 其余情形（错市场标的或显式传了不支持的 market=）前置抛 UsageError(code="market")。
        allowed_markets = None if fn.get("internal") else fn.get("markets")
        explicit_mkt = kwargs.get("market")
        has_explicit_mkt = isinstance(explicit_mkt, str) and bool(explicit_mkt.strip())
        if allowed_markets:
            if mkt is None and sym_value is None and not has_explicit_mkt:
                if str(self.market or "cn").lower() not in allowed_markets:
                    mkt = allowed_markets[0]
            effective_market = (mkt or str(self.market or "cn")).lower()
            if effective_market not in allowed_markets:
                raise UsageError(
                    f"{name} 仅支持市场 {'/'.join(allowed_markets)}，"
                    f"当前解析为 {effective_market}（标的 {sym_value or symbol}）；"
                    "请切换对应市场标的或改用对应市场接口",
                    code="market")
        if mkt is not None:
            # 锚点跟随本次市场：eval 内按 market 归一锚点、网关按 (symbol, market)
            # 对注册表校验——会话默认锚（如 cn=600519）撞 hk/us 求值必 MARKET_MISMATCH。
            if sym_value is None:
                symbol = DEFAULT_SYMBOLS.get(mkt, symbol)
            else:
                symbol = normalize_symbol(sym_value, market=mkt, catalog=self.catalog)
        result = self.eval_result(xs, symbol=symbol, market=mkt)
        if not _raw and _units == "base":
            # 单位换算跟随本次解析市场（会话 cn + 港/美股标的推断出 hk/us 时，
            # 手→股等 cn 专属换算不得套用到原生为股/份的他市场数据行）；
            # mkt=None 时回落会话默认，行为与 4.8 一致。
            result = apply_units(result, fn, fname=name, validate=self._validate,
                                 market=mkt or self.market, symbol=symbol)
        return project_fields(result, _fields, fname=name)

    def _call_native_batch(self, name: str, syms: list[str], *, _raw: bool = False,
                           _units: str = "base", _fields: Any = None,
                           **kwargs: Any) -> BatchResult:
        """批量原生路由：单次 eval 调批量实现，适配回逐票合同。

        与拼接（call_batch raise 模式）同返回 BatchResult，但 EC 按量计费——
        如 kline.snapshot 拼接是 N×均线首算 10,250 EC/票，snapshot_batch ≈58 EC/票。
        on_error="skip" 不走此路径（原生批量无法逐票隔离错误）。
        _raw=True 跳过单位换算（返回未换算的原始值 MAP，仍为逐票 dict）。
        results 值保持逐票 MAP（2.0 门面层的 ``to_output_frame`` 才做 DF 转换）。
        """
        impl, adapter = BATCH_NATIVE_ROUTES[name]
        impl_fn = self._resolve_function(impl)
        arr_param = next((p["name"] for p in (impl_fn.get("params") or [])
                          if p.get("type") == "array"), None)
        if arr_param is None:
            raise UsageError(f"{impl}: 批量原生实现缺少数组参数", code="params")
        # 与 call_batch 同口径：归一 + 去重（保持首现顺序）；跨市场混批同拒。
        syms = list(dict.fromkeys(self._canon_symbol(s) for s in syms))
        if not syms:
            return BatchResult(requested=0)
        self._assert_same_market(name, syms)
        # 准全市场清单走空参捷径：服务端全市场扫描 + 客户端过滤，
        # 省掉数千元素数组字面量的求值计费（实测 5,693 票 ≈11 万 EC）。
        # 捷径语义 = 服务端「非停牌全市场」，停牌/ETF/无效票静默缺席。
        shortcut = len(syms) >= NATIVE_FULL_MARKET_MIN
        arr_kwargs: dict[str, Any] = {arr_param: [] if shortcut else list(syms)}
        raw = self.call(impl, _raw=True, **arr_kwargs, **kwargs)
        adapted = adapter(raw, syms, name, allow_missing=shortcut)
        if not _raw and _units == "base":
            adapted = apply_units(adapted, self._resolve_function(name), fname=name,
                                  validate=self._validate, market=self.market,
                                  symbol=syms[0])
        missing = [s for s in syms if s not in adapted]
        result = BatchResult(results=adapted, requests=1, requested=len(syms),
                             ec_cost=self.last_ec_cost or 0, truncated=bool(missing))
        return _project_batch(result, _fields, fname=name)

    def call_batch(self, name: str, symbols: list[str], /, on_error: str = "raise",
                   _raw: bool = False, _units: str = "base",
                   _fields: Any = None, **kwargs: Any) -> BatchResult:
        """同一目录函数在多个标的上的批量调用（results 值保持行数组；``to_df()`` 出长表）。

        on_error="raise"（默认）：把所有标的组装成**一次** eval（map 字面量），单次 HTTP；
        任一标的失败则整体抛出（服务端无 try/catch，无法在单次请求内隔离）。
        on_error="skip"：逐标的调用并捕获错误，成功项进 results、失败项进 errors（N 次 HTTP）。
        批量原生路由（BATCH_NATIVE_ROUTES，如 kline.snapshot → kline.snapshot_batch）：
        raise 模式不再拼接，改为单次 eval 调批量实现并适配回逐票合同——EC 按量
        （≈58 EC/票）而非 N×单票首算（10,250/票）；skip 模式恒为逐票拼接。
        _raw/_units 语义与 call() 一致（_units="native" 时跳过单位换算）。
        _fields 语义与 call() 一致：逐标的做列投影（标量结果保持原样）。
        """
        if on_error not in ("raise", "skip"):
            raise UsageError('on_error 只支持 "raise" 或 "skip"', code="params")
        if _units not in ("base", "native"):
            raise UsageError('_units 只支持 "base"（默认，换算基础单位）或 "native"（脚本原值）',
                             code="units")
        fn = self._resolve_function(name)
        params = fn.get("params") or self.catalog.inventory_params(name)
        sym_param = next((p["name"] for p in params
                          if p["name"] in self.BATCH_SYMBOL_PARAMS), None)
        if sym_param is None:
            raise UsageError(f"{name}: 没有标的参数（sym/symbol/stk/code），不支持批量调用",
                             code="params")
        if sym_param in kwargs:
            raise UsageError(f"{name}: 批量调用请用 symbols 指定标的，不要在 kwargs 传 {sym_param}",
                             code="params")
        syms = list(dict.fromkeys(self._canon_symbol(s) for s in symbols))
        if not syms:
            return BatchResult()
        requested = len(syms)
        self._assert_same_market(name, syms)
        # 批量原生路由（raise 模式）：单次 eval 调批量实现，EC 按量而非 N×单票放大。
        # 置于 max_limit 检查之前——原生路径单次 eval 可承载全市场清单，不受拼接 500 上限。
        route = BATCH_NATIVE_ROUTES.get(name)
        if (on_error == "raise" and self.native_batch and route is not None
                and len(syms) >= self.native_batch_min):
            return self._call_native_batch(name, syms, _raw=_raw, _units=_units,
                                           _fields=_fields)
        if self.max_limit is not None and len(syms) > self.max_limit:
            raise LimitError(
                f"{name}: 批量标的数 {len(syms)} 超过上限 {self.max_limit}"
                f"（请分批，如 codes[i:i+{self.max_limit}]；"
                "或直接用 batch_all() 自动分批、batch_iter() 逐批处理）",
                code="limit")
        if on_error == "skip":
            results: dict[str, Any] = {}
            errors: dict[str, str] = {}
            error_details: dict[str, BatchError] = {}
            for s in syms:
                try:
                    results[s] = self.call(name, _raw=_raw, _units=_units,
                                           _fields=_fields, **kwargs,
                                           **{sym_param: s})
                except WmshareError as e:
                    errors[s] = str(e)
                    error_details[s] = BatchError(
                        key=s, message=str(e), code=getattr(e, "code", ""),
                        status=getattr(e, "status", None),
                        retryable=(getattr(e, "status", None) in self.RETRY_STATUS
                                   or isinstance(e, (TransportError, ServerError))),
                    )
            # skip 模式逐票请求：N 个标的 = N 次请求（会快速耗尽限流额度）
            return BatchResult(results=results, errors=errors, requests=len(syms),
                               requested=requested, error_details=error_details)

        normalizer = fn.get("normalize_with")
        if name not in BATCH_NATIVE_ROUTES and len(syms) >= SPLICE_WARN_MIN:
            # 拼接护栏：EC 随票数线性放大（如均线首算类接口 10,250 EC/票 × N）。
            # 仅提示不阻断——数据量驱动型接口（如资金流全历史）本就该批量拉。
            warnings.warn(
                f"{name}: 逐票拼接 {len(syms)} 票进单次 eval，总 EC 按票数放大；"
                "若该接口单票成本高请优先使用批量原生接口（如 kline.snapshot_batch），"
                "否则建议分批 + 增量拉取。",
                stacklevel=3)
        pairs = []
        for s in syms:
            line = self._build_call_line(name, params, kwargs, sym_override=s, sym_param=sym_param)
            pairs.append(f'{_xs_literal(s)}: {normalizer}({line})' if normalizer and not _raw
                         else f"{_xs_literal(s)}: {line}")
        xs = self._require_lines(name) + [f"return {{{', '.join(pairs)}}}"]
        result = self.eval_result(xs, symbol=syms[0])
        if not isinstance(result, dict):
            raise ApiError(f"{name}: 批量返回不是 MAP（{type(result).__name__}）", code="batch")
        missing = [sym for sym in syms if sym not in result]
        if missing:
            raise ApiError(
                f"{name}: 批量返回缺少 {len(missing)} 个标的：{missing[:10]}"
                + (f" 等 {len(missing)} 个" if len(missing) > 10 else ""),
                code="batch_missing",
            )
        if not _raw and _units == "base":
            for s, v in result.items():
                result[s] = apply_units(v, fn, fname=name, validate=self._validate,
                                        market=self.market, symbol=s)
        # raise 模式把 N 个标的压进一次 eval：1 次请求
        out = BatchResult(results=result, requests=1, requested=requested,
                          ec_cost=self.last_ec_cost or 0)
        return _project_batch(out, _fields, fname=name)

    # ---- 分批执行器（批量绕开 429 的正式入口） ----
    def _assert_same_market(self, name: str, syms: list[str]) -> None:
        """批量代码必须同属客户端市场——跨市场混批会取到错误数据。

        实测（2026-10-29）：cn 客户端批量混入 00700 不报错，但该港股标的的 close/percent
        与 hk 客户端结果不符（387.6 vs 377.6、+0.62% vs -2.58%，连涨跌方向都相反）——
        网关只校验请求锚点（xs_eval_target.go 的 checkMarketMatch），xs_lines 内代码
        不校验，本市场引擎上下文解析他市场符号会走错数据管线。

        仅当代码出现在**其他市场代码表**时报错；代码表里都没有（新股/ETF）放行，
        不误伤。常规同市场批量只加载本市场代码表（毫秒级、带缓存）。
        """
        mk = str(self.market or "cn").lower()
        if mk not in ("cn", "hk", "us"):
            return
        try:
            own = self.catalog.symbols_set(mk)
        except CatalogError:
            return
        missing = [s for s in syms if s not in own]
        if not missing:
            return
        foreign: list[tuple[str, str]] = []
        for om in ("cn", "hk", "us"):
            if om == mk:
                continue
            try:
                other = self.catalog.symbols_set(om)
            except CatalogError:
                continue
            foreign.extend((x, om) for x in missing if x in other)
        if not foreign:
            return
        langs = {"cn": "A 股", "hk": "港股", "us": "美股"}
        sample = "、".join(f"{c}（{langs[m]}）" for c, m in foreign[:5])
        extra = f" 等 {len(foreign)} 个" if len(foreign) > 5 else ""
        raise UsageError(
            f"{name}: 代码 {sample}{extra} 不属于当前市场（Client market={mk}）。"
            "批量不支持跨市场混批——网关只校验请求锚点，他市场代码会在本市场引擎上下文"
            "里走错数据管线，返回的 close/涨跌幅等数值不可信。"
            f"请按市场分别调用 Client(market=\"cn\"/\"hk\"/\"us\")："
            "A 股全市场 11 批 + 港股 6 批 + 美股 12 批 = 29 次请求。",
            code="market")

    def _batch_size(self, batch_size: int | None, name: str) -> int:
        size = int(batch_size) if batch_size is not None else (self.max_limit or 500)
        if size <= 0:
            raise UsageError(f"{name}: batch_size 必须为正整数，收到 {size}", code="params")
        if self.max_limit is not None and size > self.max_limit:
            raise UsageError(
                f"{name}: batch_size={size} 超过单批上限 {self.max_limit}"
                f"（单批最大 {self.max_limit} 个标的；可调 Client(max_limit=...)）",
                code="params")
        return size

    def batch_iter(self, name: str, symbols: Any, /, batch_size: int | None = None,
                   on_batch_error: str = "raise", _raw: bool = False,
                   _units: str = "base", _fields: Any = None,
                   **kwargs: Any) -> Iterator[BatchResult]:
        """分批执行器（逐批产出）：N 个标的切成 ⌈N/batch_size⌉ 批，每批一次 HTTP。

        解决 429 的正解——服务端按**请求次数**限流（免费档 500 次/小时、
        5000 次/日），逐票取全市场（A 股 5,375 家）必然撞墙；分批后只需 11 次请求。
        逐批 yield 便于边取边落盘、显示进度、随时中断（``break`` 即可）。

        :param name: 目录函数名（如 ``"kline.snapshot"``），**位置参数**
        :param symbols: 标的代码序列，**位置参数**（如 ``[r["symbol"] for r in cli.stocks.list()]``）。
            必须同属 ``Client(market=...)`` 的市场——跨市场混批会报 ``UsageError``
            （他市场代码在本市场引擎上下文里会取到错误数值）；跨市场请分别建 Client。
        :param batch_size: 每批标的数，默认 ``Client(max_limit=500)``；须 ≤ max_limit
        :param on_batch_error: **批级**容错（与 ``call_batch`` 的票级 ``on_error`` 不同）：
            ``"raise"``（默认）任一批失败即抛；``"skip"`` 跳过失败批继续
            （失败批记进 ``errors``，键形如 ``batch#3[1000:1500]``）。
        :param _raw: 跳过规范化与单位换算，返回上游原始行
        :param _units: ``"base"``（默认，换算基础单位并校验）/ ``"native"``（脚本原值）
        :returns: 逐批 ``BatchResult``（``requests`` 恒为 1）

        限流（HTTP 429）在任何模式下都**停止并给出续跑位置**（消息含已完成标的数与
        ``codes[done:]`` 切片）——配额是时间窗口，继续跑只会连续失败。
        参数错误在**调用时**立即抛出（不等待首次迭代）。
        """
        if on_batch_error not in ("raise", "skip"):
            raise UsageError('on_batch_error 只支持 "raise" 或 "skip"', code="params")
        if "_df" in kwargs:
            # 2.0 起 call() 已无 _df；批量入口的 results 恒为行数组，
            # 这里显式拦截以防 _df 被当成 XS 参数下发（报错更可读）。
            raise UsageError(
                f"{name}: 批量入口不支持 _df（2.0 已移除）——results 保持规范化行数组；"
                "长表用 BatchResult.to_df()（每标的一行），"
                "门面级 DataFrame 请逐批对 results 取值后自转。", code="params")
        size = self._batch_size(batch_size, name)
        syms = list(dict.fromkeys(self._canon_symbol(s) for s in symbols))
        self._assert_same_market(name, syms)
        return self._batch_iter(name, syms, size, on_batch_error,
                                _raw=_raw, _units=_units, _fields=_fields, **kwargs)

    def _batch_iter(self, name: str, syms: list[str], size: int,
                    on_batch_error: str, *, _raw: bool = False,
                    _units: str = "base", _fields: Any = None,
                    **kwargs: Any) -> Iterator[BatchResult]:
        """batch_iter 的生成器实体（参数已在外壳校验，错误早暴露）。"""
        if not syms:
            return
        total = (len(syms) + size - 1) // size
        for idx, chunk in enumerate(_chunked(syms, size), start=1):
            start = (idx - 1) * size
            try:
                # 批内必须是 raise 模式：整批压进一次请求
                part = self.call_batch(name, chunk, on_error="raise",
                                       _raw=_raw, _units=_units,
                                       _fields=_fields, **kwargs)
                part.ec_cost = self.last_ec_cost or part.ec_cost
                yield part
            except QuotaError as e:
                # 配额耗尽（周钱包空/当日到顶）：换默认应用凭证或等周补/充值后，
                # 从断点续跑；限流的「500 次/小时」文案对配额场景是误导。
                raise QuotaError(
                    f"{name}: 第 {idx}/{total} 批配额耗尽（已完成 {start} / {len(syms)} 个标的）。"
                    f"{QUOTA_GUIDANCE}"
                    f"恢复后请续跑：batch_all({name!r}, codes[{start}:])。"
                    f"原始错误：{e}", code=getattr(e, "code", ""), status=429,
                    retry_after=getattr(e, "retry_after", None)) from e
            except LimitError as e:
                if getattr(e, "code", "") == "rate_limited" or getattr(e, "status", None) == 429:
                    raise LimitError(
                        f"{name}: 第 {idx}/{total} 批触发限流（已完成 {start} / {len(syms)} 个标的）。"
                        "服务端按请求次数限流（免费档 500 次/小时、5000 次/日）；"
                        f"请稍后续跑：batch_all({name!r}, codes[{start}:])；"
                        "或调大 batch_size 减少请求次数、申请更高档位。"
                        f"原始错误：{e}", code="rate_limited", status=429,
                        retry_after=getattr(e, "retry_after", None)) from e
                raise
            except WmshareError as e:
                if on_batch_error == "skip":
                    key = f"batch#{idx}[{start}:{start + len(chunk)}]"
                    yield BatchResult(
                        errors={key: str(e)}, requests=1, requested=len(chunk),
                        error_details={key: BatchError(
                            key=key, message=str(e), code=getattr(e, "code", ""),
                            status=getattr(e, "status", None),
                            retryable=(getattr(e, "status", None) in self.RETRY_STATUS
                                       or isinstance(e, (TransportError, ServerError))),
                        )},
                    )
                    continue
                raise

    def batch_all(self, name: str, symbols: Any, /, batch_size: int | None = None,
                  on_batch_error: str = "raise", _raw: bool = False,
                  _units: str = "base", _fields: Any = None,
                  **kwargs: Any) -> BatchResult:
        """一站式分批取数：自动切片并聚合为单个 ``BatchResult``。

        ``cli.batch_all("kline.snapshot", [r["symbol"] for r in cli.stocks.list()])``
        → A 股 5,375 家一次 eval（批量原生路由接口不分批；非路由接口按 500/批，
        如 11 次请求而非 5,375 次），一次跑完不撞限流。

        :param name: 目录函数名，**位置参数**
        :param symbols: 标的代码序列，**位置参数**（须同属客户端市场，跨市场混批报错）
        :param batch_size: 每批标的数，默认 ``Client(max_limit=500)``
        :param on_batch_error: **批级**容错（``"skip"`` 跳过失败批），与 ``batch_iter`` 一致
        :param _raw: 跳过规范化与单位换算
        :param _units: ``"base"``（默认）/ ``"native"``
        :param _fields: 逐标的列投影（语义同 ``call(_fields=...)``）
        :returns: ``BatchResult``——``results`` 聚合全部批次、``errors`` 含失败批、
            ``requests`` 为实际请求次数（可直接对比标的数看省了多少次配额）

        长表用 ``.to_df()``（每标的一行）；多行历史类数据（``bars``/``history``）
        建议改用 ``batch_iter`` 边取边落盘，或读 ``results[代码]``。
        """
        # 批量原生路由接口不分批：单次 eval 可承载全市场清单，切片反而多次点查。
        if self.native_batch and name in BATCH_NATIVE_ROUTES \
                and on_batch_error != "skip":
            syms = list(dict.fromkeys(self._canon_symbol(s) for s in symbols))
            return self.call_batch(name, syms, _raw=_raw, _units=_units,
                                   _fields=_fields)
        out = BatchResult()
        for part in self.batch_iter(name, symbols, batch_size=batch_size,
                                    on_batch_error=on_batch_error, _raw=_raw,
                                    _units=_units, _fields=_fields, **kwargs):
            out.results.update(part.results)
            out.errors.update(part.errors)
            out.requests += part.requests
            out.requested += part.requested
            out.error_details.update(part.error_details)
            out.ec_cost += part.ec_cost
            out.truncated = out.truncated or part.truncated
        return out

    # ---- EC 成本预估（2.0：计费透明度前置；模型本体在模块级 estimate_cost）----
    # 保留类属性别名，避免既有第三方代码按 Client._EC_PER_ROW 取值时断掉。
    _EC_PER_ROW = EC_PER_ROW
    _EC_SCREENER_BASE = EC_SCREENER_BASE
    _EC_SCREENER_HEAVY = EC_SCREENER_HEAVY
    _EC_SCREENER_COLD_NOTE = EC_SCREENER_COLD_NOTE
    _EC_HEAVY_SCREENER_TOKENS = EC_HEAVY_SCREENER_TOKENS

    def cost_estimate(self, name: str, /, **params: Any) -> dict:
        """预估一次调用的 EC 消耗区间（按请求行数/列物化的经验模型）。

        返回 ``{"name", "requests", "ec_lo", "ec_hi", "model", "note"}``；
        没有成本模型的接口如实返回 ``ec_lo=ec_hi=None``（绝不编造数字）。
        估算不含预热缓存的复跑折扣（如 ``kline.snapshot`` 复跑 ≈26 EC）。
        模型本体是模块级 ``estimate_cost``。
        """
        try:
            self._resolve_function(name)  # 目录函数：合同存在性校验
        except CatalogError:
            pass  # 组合接口（backtest.run/screener.query/valuation.hist_stats 等）不在目录
        return estimate_cost(name, params,
                             native_batch_min=getattr(self, "native_batch_min", 3) or 3)

    def notice_poller(self, *, group: str, consumer: str, on_events: Any = None,
                      **kw: Any) -> "NoticePoller":
        """公告变更订阅轮询器：本地定时器轮询探针，有新公告才拉取、回调、确认。

        消费进度按 (group, consumer) 标识存在服务端，ack 前崩溃会重投
        （at-least-once）。详见 ``wmshare.notice_stream.NoticePoller``。
        """
        from wmshare.notice_stream import NoticePoller
        return NoticePoller(self, group=group, consumer=consumer,
                            on_events=on_events, **kw)

    # ---- 生命周期 ----
    def close(self) -> None:
        """关闭底层 HTTP 会话；调用方注入的 session 由调用方自行管理。"""
        if not self._owns_session:
            return
        close = getattr(self.session, "close", None)
        if callable(close):
            close()

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def __dir__(self) -> list[str]:
        """IDE 补全/交互式探索可见全部命名空间：友好门面 + 类型化门面 + 底层目录。

        内部命名空间（``INTERNAL_CATALOG_NS``）不进补全——它们不是用户接口，
        列出来只会把人引到不该调的函数上（历史事故：Agent 搜到 ``rptdom.statement``
        就照着调，而它要求 ``fin.*`` 全名 domain）。
        """
        from wmshare.api import FRIENDLY_NAMESPACES, GENERATED_NAMESPACES
        from wmshare.catalog import INTERNAL_CATALOG_NS
        return sorted({*super().__dir__(), *FRIENDLY_NAMESPACES,
                       *(set(GENERATED_NAMESPACES) - INTERNAL_CATALOG_NS),
                       *(self.catalog.namespaces() - INTERNAL_CATALOG_NS)})

    def __getattr__(self, ns: str) -> Any:
        """client.bonus.query_list(...) —— 友好 API 优先，其次类型化门面，最后通用门面。"""
        if ns.startswith("_"):
            raise AttributeError(ns)
        from wmshare.api import FRIENDLY_NAMESPACES, GENERATED_NAMESPACES
        from wmshare.catalog import INTERNAL_CATALOG_NS
        # 内部命名空间先拦：拦在三条查找之前，否则 _Namespace 兜底（下方最后
        # 一行）照样会放行。底层仍可 cli.call("<ns>.xxx", ...)。
        if ns in INTERNAL_CATALOG_NS:
            raise AttributeError(
                f"命名空间 {ns!r} 是内部实现，不经属性直达；"
                f"三表与审计请用 cli.statements.balance/income/cashflow/indicators/audit；"
                f"确需底层请 cli.call({ns + '.xxx'!r}, ...)")
        cls = FRIENDLY_NAMESPACES.get(ns)
        if cls is not None:
            return cls(self)
        gcls = GENERATED_NAMESPACES.get(ns)
        if gcls is not None:
            return gcls(self)
        if ns not in self.catalog.namespaces():
            raise AttributeError(
                f"命名空间 {ns!r} 不在目录中；可用友好入口 "
                f"{sorted(FRIENDLY_NAMESPACES)} 或底层命名空间 "
                f"{sorted(self.catalog.namespaces() - INTERNAL_CATALOG_NS)}")
        return _Namespace(self, ns)


class _Namespace:
    def __init__(self, client: Client, ns: str):
        self._client = client
        self._ns = ns

    def __getattr__(self, fname: str) -> Any:
        if fname.startswith("_"):
            raise AttributeError(fname)
        return lambda **kw: self._client.call(f"{self._ns}.{fname}", **kw)
