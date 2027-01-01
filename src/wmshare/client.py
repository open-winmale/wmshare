"""OpenAPI 客户端：OAuth(client_credentials / api_key) + /v1/analysis/xs/eval（mode=call）。

  POST {base}/v1/oauth/token        form: grant_type=client_credentials&client_id&client_secret[+scope]
                                          或 grant_type=api_key&api_key[+scope]（单 Key v2，兼容旧双 Key）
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

# 成本常量与模型本体自 _cost_models 拆出；以下名字仍经 client 再导出，
# 供 api/__init__ 与既有第三方代码按 wmshare.client.X 取值（兼容红线）。
from wmshare._cost_models import (  # noqa: F401
    _COST_FRIENDLY_ALIASES,
    BONUS_SERVER_CAP,
    CBOND_KLINE_CAP,
    CBOND_QUERY_CAP,
    EC_HEAVY_SCREENER_TOKENS,
    EC_PER_ROW,
    EC_SCREENER_BASE,
    EC_SCREENER_COLD_NOTE,
    EC_SCREENER_HEAVY,
    KLINE_SERVER_CAP,
    MONEYFLOW_SERVER_CAP,
    NATIVE_FULL_MARKET_MIN,
    apply_cost_model,
)
from wmshare._credentials import DEFAULT_CREDENTIAL_PATH, read_credentials_file
from wmshare._endpoints import validate_base_url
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
from wmshare.symbols import (  # noqa: F401
    ALPHA_MARKET_EXCLUDE,
    NON_SECURITY_CODE_NAMESPACES,
    RAW_SYMBOL_NAMESPACES,
    SymbolResolution,
    infer_symbol_market,
    is_selector_symbol,
    normalize_market,
    normalize_symbol,
    resolve_symbol,
)
from wmshare.units import apply_units

DEFAULT_BASE_URL = "https://api.winmale.com"
_DIST_VERSION = version("wmshare")


def sdk_version() -> str:
    """上报给网关的 SDK 版本：源码自证版本优先，安装元数据只兜底。

    ``importlib.metadata.version("wmshare")`` 读的是**已安装 dist** 的元数据，
    editable 安装或源码直跑时它会落后于代码（2026-12-18 实测：代码
    ``__version__=4.48.1``、dist 元数据 4.24.2）。网关按 ``X-WM-Client`` 判
    版本落后会在成功响应上挂 ``X-WM-SDK-Upgrade`` 并提示走旧版批量路径
    （旧路径按票线性放大 EC），所以版本号必须与实际运行的代码同源。
    """
    import wmshare  # noqa: PLC0415 —— 延迟导入，避免包初始化期循环

    pinned = getattr(wmshare, "__version__", "")
    return pinned if isinstance(pinned, str) and pinned else _DIST_VERSION

# 网关若回显请求体，异常消息会把 client_secret 带进 traceback / MCP 信封。
# 所有错误出口统一走 _redact，且必须「先脱敏后截断」——否则落在 [:300]
# 边界之外的 secret 仍会泄漏。
_REDACT_PAIRS = re.compile(
    r"(?i)\b(client_secret|client_id|api_key|access_token|refresh_token)\b"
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


# 标的归一与市场解析统一由 wmshare.symbols 提供（normalize_symbol /
# infer_symbol_market / resolve_symbol / ALPHA_MARKET_EXCLUDE 等）；本模块
# 保留 import 名兼容既有调用方。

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
            f"{name}: batch response is missing {len(missing)} symbols: {missing[:10]}"
            + (f" and {len(missing)} total" if len(missing) > 10 else ""),
            code="batch_missing",
        )
    return out


# 逐票拼接 → 批量原生接口自动路由表：值 = (批量实现名, 适配器)。
# 命中时列表入参不再拼 N 次单票调用，而是一次 eval 调批量实现再整形回逐票合同——
# EC 从 N×单票首算（snapshot 均线 10,250/票）降为按量（snapshot_batch ≈58 EC/票）。
BATCH_NATIVE_ROUTES: dict[str, tuple[str, Any]] = {
    "kline.snapshot": ("kline.snapshot_batch", _adapt_snapshot_batch),
}

# 逐票拼接告警阈值：非原生路由接口 ≥ 该票数时提示 EC 线性放大（仅告警不阻断）。
SPLICE_WARN_MIN = 200


def estimate_cost(name: str, params: dict[str, Any] | None = None, *,
                  native_batch_min: int = 3) -> dict:
    """EC 消耗区间估算（纯离线，发不发请求都在此返回）。

    ``Client.cost_estimate`` 的模型本体；没有成本模型的接口如实
    返回 ``ec_lo=ec_hi=None``（绝不编造数字）。分支表见 ``_cost_models``。
    """
    orig_name = name
    name = _COST_FRIENDLY_ALIASES.get(name, name)
    out: dict[str, Any] = {"name": orig_name, "requests": 1,
                           "ec_lo": None, "ec_hi": None, "model": "", "note": ""}
    p = params or {}
    return apply_cost_model(name, p, out, native_batch_min=native_batch_min)



def _to_dataframe(result: Any) -> Any:
    from wmshare.contract import dataframe_from_records
    return dataframe_from_records(result)


def to_output_frame(value: Any) -> Any:
    """2.0 门面返回形态收口：行数组（list[dict]）默认转 DataFrame，其余原样。

    这是「查询/序列类默认 DataFrame」规范的唯一收口点：
      - list[dict] → 兼容 DataFrame（列序与行序由门面保证：标识列在前、时间升序；
        整数行访问 ``rows[0]`` 兼容旧 list 用法，pandas API 完整保留）
      - dict（MAP/信封）、标量、None → 原样
      - BatchResult 容器 → 原样，仅把 results 里的行数组逐标的转 DF
    两层契约：门面（``cli.ns.method``）给 DataFrame/dict/信封；底层
    ``cli.call`` / ``cli.call_batch`` 保持规范化行数组（``BatchResult.to_df()``
    出长表）。
    """
    if isinstance(value, list):
        frame = _to_dataframe(value)
        # 4.27.0：空结果写 empty_reason —— 用户拿到空表无法区分「这只票确实没有」
        # 与「上游/缓存出问题」，只能猜。只在空表时写，不改变列结构与 to_dict，
        # 兼容既有下游（DataFrame.attrs 不参与比较与序列化）。
        # 2026-12-26 A2/A3：非空表写时效三键（data_as_of/stale_days/stale），
        # 判定与 MCP 信封同源（wmshare.contract.freshness_of）。
        if value == [] and frame.attrs is not None:
            frame.attrs["empty_reason"] = "no_data"
        else:
            from wmshare.contract import annotate_frame_freshness
            annotate_frame_freshness(frame, value)
        return frame
    if isinstance(value, BatchResult):
        # A2/A3 盲区补口（2026-12-26）：此前 BatchResult 分支只转 DF，既不写
        # empty_reason 也不写时效——多标的一次调用空表时无从判断原因。
        from wmshare.contract import annotate_frame_freshness
        converted: dict[Any, Any] = {}
        for k, v in value.results.items():
            if isinstance(v, list):
                sub = _to_dataframe(v)
                if v == [] and sub.attrs is not None:
                    sub.attrs["empty_reason"] = "no_data"
                else:
                    annotate_frame_freshness(sub, v)
                converted[k] = sub
            else:
                converted[k] = v
        value.results = converted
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
            '_fields accepts only list[str] or a comma-separated string (e.g. "date,close")', code="params")
    if not parts:
        raise UsageError("_fields cannot be empty", code="params")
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
                f"{label}_fields contains unknown fields {missing}; available fields: {sorted(value)}",
                code="params")
        return {f: value[f] for f in req}
    if isinstance(value, list):
        if not value:
            return value
        if any(not isinstance(r, dict) for r in value):
            raise UsageError(
                f"{label}_fields applies only to row/mapping results (non-mapping rows present)", code="params")
        available: set[str] = set()
        for r in value:
            available.update(r)
        missing = [f for f in req if f not in available]
        if missing:
            raise UsageError(
                f"{label}_fields contains unknown fields {missing}; available fields: {sorted(available)}",
                code="params")
        return [{f: r.get(f) for f in req} for r in value]
    raise UsageError(
        f"{label}_fields applies only to row/mapping results (got {type(value).__name__})", code="params")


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
            f"Invalid date {value!r}; expected YYYY-MM-DD (or compact YYYYMMDD)",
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

REGISTER_GUIDANCE = "For an independent, stable quota, sign up for a free account at https://open.winmale.com and configure credentials."
APIKEY_GUIDANCE = (
    "Create or rotate an API Key under open.winmale.com Open Platform -> My Applications -> API Keys (shown only once), "
    "then set WMSHARE_API_KEY or write it to ~/.wmshare/credentials.env. "
    "The legacy client_id / client_secret key pair remains supported."
)
PUBLIC_QUOTA_GUIDANCE = f"The guest quota is shared across all guest users; retrying will not help, try again later; {REGISTER_GUIDANCE}"
PUBLIC_LIMIT_GUIDANCE = (
    "Guest access is rate-limited by source network; retry later (batching reduces request count); "
    "for higher request rates sign up for a free account at https://open.winmale.com and configure credentials."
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
    "limitlist.by_symbol": 200,
}

# 服务端帽**高于**通用预检线（max_limit，默认 500）的门面：这些门面的合法请求
# 会超过 500，需抬升预检线否则合法调用被客户端误拦。
# macro.query/macro.spots 的期数上限按频度分级（日 3000 / 月 600 / 季 240 /
# 年 120，见 script sys/macro/query.xs macro.spots_max）；取日频最大值作预检线，
# 更细的按频度拒绝交给服务端（它知道该码的真实频率）。
# 2026-12-31：$CCTD_SPOT 库内 1834 期，此前服务端硬顶 48 期、客户端又卡 500，
# 两层叠加导致「平台页面能看 3–10 年、SDK 只能看 48 天」。
_FACADE_LIMIT_RAISE: dict[str, int] = {
    "macro.query": 3000,
    "macro.spots": 3000,
}

# 通用预检线缺省值（`Client(max_limit=...)` 的默认）。抬升表只在这个值上生效，
# 用户显式收紧（如 100）或放宽（如 5000）都以用户值优先（2026-12-31）。
_DEFAULT_MAX_LIMIT = 500


class Client:
    def __init__(
        self,
        base_url: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        api_key: str | None = None,
        access_token: str | None = None,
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
                f"market must be one of cn/hk/us, got {market!r}", code="market")
        if base_url is not None and (not isinstance(base_url, str) or not base_url.strip()):
            raise UsageError("base_url must be a non-empty URL", code="config")
        if base_url is not None:
            # 端点策略见 _endpoints.py：默认只放行官方主机与本地回环，
            # 其余需显式 opt-in —— OAuth token 会向该 host 明文 POST client_secret。
            validate_base_url(base_url.strip(), allow_custom_host=allow_custom_host)
        self._allow_custom_host = bool(allow_custom_host)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) \
                or not float(timeout) > 0 or not math.isfinite(float(timeout)):
            raise UsageError("timeout must be a positive finite number of seconds", code="config")
        if isinstance(retries, bool) or not isinstance(retries, int) or retries < 0:
            raise UsageError("retries must be a non-negative integer", code="config")
        if isinstance(backoff, bool) or not isinstance(backoff, (int, float)) \
                or not float(backoff) >= 0 or not math.isfinite(float(backoff)):
            raise UsageError("backoff must be a non-negative finite number of seconds", code="config")
        if max_limit is not None and (isinstance(max_limit, bool)
                                      or not isinstance(max_limit, int) or max_limit <= 0):
            raise UsageError("max_limit must be a positive integer or None", code="config")
        if not isinstance(native_batch, bool):
            raise UsageError("native_batch must be a boolean", code="config")
        if isinstance(native_batch_min, bool) or not isinstance(native_batch_min, int) \
                or native_batch_min < 1:
            raise UsageError("native_batch_min must be a positive integer", code="config")
        if not isinstance(_public_pool, bool):
            raise UsageError("_public_pool must be a boolean", code="config")
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        if api_key is not None and (not isinstance(api_key, str) or not api_key.strip()):
            raise UsageError("api_key must be a non-empty string", code="config")
        self.api_key = api_key.strip() if isinstance(api_key, str) else ""
        self.client_id = client_id or ""
        self.client_secret = client_secret or ""
        self._public_pool = _public_pool
        if self.api_key and (self.client_id or self.client_secret):
            raise UsageError(
                "api_key cannot be combined with client_id/client_secret: choose either the single API Key or the legacy key pair",
                code="config")
        if self._public_pool and (self.api_key or self.client_id or self.client_secret):
            raise UsageError(
                "_public_pool cannot be combined with credentials: guest access carries no credentials; remove _public_pool when credentials are configured",
                code="config")
        if bool(self.client_id) != bool(self.client_secret):
            raise AuthError(
                "client_id and client_secret must be provided as a pair. "
                f"Without credentials you cannot fetch data—{APPID_GUIDANCE}", code="config")
        # 外部注入 access_token（托管 MCP 的 Bearer 直透）时不需要凭证；
        # 参数合法性在下方 access_token 块校验（空串/非字符串 → UsageError）。
        if not self.api_key and not self.client_id and not self._public_pool and access_token is None:
            legacy = _legacy_finpipe_hints()
            raise AuthError(
                "Missing credentials: configure your own open-platform credentials first (single API Key v2: api_key / WMSHARE_API_KEY; "
                "legacy pair: client_id + client_secret / WMSHARE_CLIENT_ID + WMSHARE_CLIENT_SECRET; "
                "or write them to ~/.wmshare/credentials.env)."
                + (f"\nLegacy finpipe configuration detected ({legacy}): this project is now named wmshare, "
                   "and credential configuration moved to WMSHARE_* environment variables / ~/.wmshare/credentials.env; "
                   "old configuration is no longer read—please migrate.\n" if legacy else "\n")
                # 报错即引导：未配置凭证时首选 Client.from_env()——凭据双缺时自动
                # 走免注册免费试用（真实数据、按来源网络限流）。回落被关闭
                # （WMSHARE_DISABLE_ANON=1）时 from_env 也会落到本错误，故文案必须
                # 自解释，不能把「去用 from_env()」当唯一出口。
                + "Without credentials you can use wmshare.Client.from_env(): when both credentials are absent it automatically "
                  "falls back to the free guest trial (real data). If you see this error from inside from_env(), "
                  "WMSHARE_DISABLE_ANON=1 is disabling guest access—configure the credentials above directly.\n"
                + f"{APPID_GUIDANCE}",
                code="config")
        self.market = market
        self.catalog = catalog or load()
        self._owns_session = session is None
        self.session = session or requests.Session()
        session_headers = getattr(self.session, "headers", None)
        if session_headers is not None:
            reported = sdk_version()
            session_headers.setdefault("User-Agent", f"wmshare/{reported}")
            # 来源标记：网关按此头落库 call_log（client 字段），审计可区分
            # SDK/MCP/裸 HTTP。MCP 层会覆写为 wmshare-mcp/<版本>（mcp/core.py）。
            session_headers.setdefault("X-WM-Client", f"wmshare-py/{reported}")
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
            raise UsageError("backoff_jitter must be in [0, 1)", code="config")
        if isinstance(max_retry_after, bool) or not isinstance(max_retry_after, (int, float)) \
                or not float(max_retry_after) >= 0 or not math.isfinite(float(max_retry_after)):
            raise UsageError("max_retry_after must be a non-negative finite number of seconds", code="config")
        if ec_warn_threshold is not None and (
                isinstance(ec_warn_threshold, bool)
                or not isinstance(ec_warn_threshold, int) or ec_warn_threshold <= 0):
            raise UsageError(
                "ec_warn_threshold must be a positive integer (per-eval EC warning threshold) or None (disable warnings)",
                code="config")
        self.backoff_jitter = float(backoff_jitter)
        self.max_retry_after = float(max_retry_after)
        # 开放平台按计算量（EC）计费：批量/多标的脚本按标的数逐票计价，
        # 单次 eval 超过阈值的消耗在响应里直接提示（网关经 meta.metering 回传）。
        self.ec_warn_threshold = ec_warn_threshold
        self.last_ec_cost: int | None = None  # 最近一次成功 eval 的 EC 消耗
        # 最近一次因「函数只覆盖某市场」而返回空结果时的说明（成功返回 None）。
        self.last_market_note: dict[str, Any] | None = None
        # queried index field_exprs cache: (market, idx or "") -> (ts, frozenset)
        # Used by screener.query to normalize bare metric codes to materialized *_LAST.
        self._index_field_exprs_cache: dict[tuple[str, str], tuple[float, frozenset[str]]] = {}
        self._validate = validate  # False=关闭单位量级/不变量校验（换算仍执行）
        if not validate:
            # 构造期只提示一次：这是全局开关，调用期反复告警会淹没日志。
            warnings.warn(
                "Client(validate=False) disabled unit-magnitude and invariant validation; results are for caliber diagnostics only—"
                "do not use them for numeric conclusions. Remove the option to keep guards; MCP responses expose meta.guards_off.",
                RuntimeWarning, stacklevel=2)
        self._sleep = time.sleep  # 测试注入点：不真实等待
        self._uniform = __import__("random").uniform
        self._token_lock = threading.Lock()
        self._token: str = ""
        self._token_exp: float = 0.0
        # 外部注入的 Bearer（托管 MCP：反代校验后的用户 access_token 直透）。
        # 注入模式下不做 OAuth 换票、不做 401 自动刷新——token 失效（如服务端
        # AuthEpoch 轮换/吊销）原样抛 AuthError，由调用方引导重新生成接入 URL。
        if access_token is not None:
            if not isinstance(access_token, str) or not access_token.strip():
                raise UsageError("access_token must be a non-empty string", code="config")
            self._token = access_token.strip()
            self._token_exp = float("inf")

    # ---- 凭证 ----
    @classmethod
    def from_env(cls, env: dict[str, str] | None = None, **kw: Any) -> "Client":
        """从环境解析凭据构造客户端；凭据双缺时走免注册免费试用（无需注册）。

        解析顺序：显式参数 > 环境变量（``WMSHARE_API_KEY`` 单 Key 优先；否则
        ``WMSHARE_CLIENT_ID`` + ``WMSHARE_CLIENT_SECRET``）> 凭据文件
        （``WMSHARE_CREDENTIALS``，同样单 Key 优先）。单 Key v2 与旧版双 Key
        二选一；都缺时构造免注册客户端：不申领、不落盘凭据，请求不带访问令牌，
        由服务端按来源网络记账（3.3.0 起取代匿名凭据申领）。``WMSHARE_DISABLE_ANON=1``
        关闭这一回落，保持「缺少凭证」报错。
        """
        e = dict(os.environ if env is None else env)
        cred_file = Path(e.get("WMSHARE_CREDENTIALS", DEFAULT_CREDENTIAL_PATH))
        # 解析与权限检查统一走 _credentials.py（MCP 侧 credential_values 同用）。
        for k, v in read_credentials_file(cred_file, env=e).items():
            e.setdefault(k, v)
        base = e.get("WMSHARE_BASE_URL") or e.get("OPEN_PLATFORM_BASE_URL")
        if base:
            kw.setdefault("base_url", base)
        # 显式凭证（任何一个）优先于环境/文件；混合单 Key 与双 Key 由 __init__ 拒绝。
        explicit_cred = any(kw.get(k) is not None for k in ("api_key", "client_id", "client_secret"))
        if not explicit_cred:
            api_key = str(e.get("WMSHARE_API_KEY") or "").strip()
            if api_key:
                kw["api_key"] = api_key
            else:
                cid = e.get("WMSHARE_CLIENT_ID") or e.get("OPEN_PLATFORM_CLIENT_ID")
                sec = e.get("WMSHARE_CLIENT_SECRET") or e.get("OPEN_PLATFORM_CLIENT_SECRET")
                # 环境变量只在显式参数缺省时注入；凭证成对性由 __init__ 校验（部分配置报错）
                if cid:
                    kw.setdefault("client_id", cid)
                if sec:
                    kw.setdefault("client_secret", sec)
        # 凭据全缺：走免注册访问（纯本地构造，零网络、零落盘）。回落被关闭
        # （WMSHARE_DISABLE_ANON）或调用方显式给了 _public_pool 时原样交给 __init__，
        # 「缺少凭证」报错只在那条路径上触达。
        has_cred = any(str(kw.get(k) or "").strip() for k in ("api_key", "client_id", "client_secret"))
        if not has_cred and not _public_pool_disabled(e):
            kw.setdefault("_public_pool", True)
        return cls(**kw)

    @property
    def auth_mode(self) -> str:
        """当前访问方式：``"credentials"``（自有应用凭证）或 ``"public_pool"``（免注册访问）。"""
        return "public_pool" if self._public_pool else "credentials"

    @property
    def auth_source(self) -> str:
        """凭证来源：``"api_key"``（v2 单 Key）/ ``"client_pair"``（旧版双 Key）/
        ``"access_token"``（外部注入 Bearer）/ ``"public_pool"``（免注册）。"""
        if self._public_pool:
            return "public_pool"
        if self.api_key:
            return "api_key"
        if self.client_id or self.client_secret:
            return "client_pair"
        return "access_token"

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
                "Client.anonymous(refresh=True) has no effect: since 3.3.0 guest access does not acquire or persist credentials, "
                "and the refresh parameter will be removed in 5.0.0; simply remove the parameter.",
                DeprecationWarning, stacklevel=2)
        has_id = bool(str(kw.get("client_id") or "").strip())
        has_secret = bool(str(kw.get("client_secret") or "").strip())
        has_key = bool(str(kw.get("api_key") or "").strip())
        if has_key:
            return cls(**kw)  # 显式单 Key 凭证优先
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

    def _terminal_5xx(self, resp: requests.Response) -> bool:
        """5xx 响应体是「确定性参数错」时返回 True（重试必然同样失败）。

        上游网关把引擎的索引缺键错误映射成 500 + 原文（winmale
        apperrors/map.go 的 default 分支），这类错误与请求体强相关：同样的
        请求重发只会再错一次。识别后立即终止，交由 _raise_http_error 给
        可执行指引。
        """
        if resp.status_code < 500:
            return False
        _, detail = self._error_detail(resp)
        return self._is_index_miss_detail(detail)

    @staticmethod
    def _is_index_miss_detail(detail: str) -> bool:
        """错误详情是否属于「查询索引 cache_key 不存在」（确定性参数错）。

        子串取自引擎原文（kernel analysis/index_runtime.go 的
        indexResolveArtifact / indexCacheExplainArtifactGetFailure）。写在 client
        而不是 import wmshare.api：后者依赖 client，反向导入会成环。网关侧同义
        分支见 winmale internal/openapigw/apperrors/map.go（两处需同步演进）。
        """
        lowered = (detail or "").lower()
        return ("not in this process runtime map" in lowered
                or 'no meta at "idx:' in lowered)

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
                        f"Network request failed after {self.retries} retries: {e}. "
                        "Check your network connection and proxy settings (configure HTTPS_PROXY if direct connections are unstable).",
                        code="network") from e
                self._sleep_for_retry(i, None)
                continue
            last = resp
            if resp.status_code in self.RETRY_STATUS and i < attempts - 1:
                if self._terminal_429_code(resp):
                    # 终态 429（配额耗尽 / 免注册单 IP 限流 / 池分片停用）：重试只会
                    # 再被拒一次，立即终止本次调用。
                    break
                if self._terminal_5xx(resp):
                    # 500 里的「确定性参数错」（上游把引擎缺键等映射成 500 + 原文）：
                    # 请求体不变结果必然不变，重试纯烧时间（实测 idx 写错时 3 请求
                    # 1.75s），且「稍后重试」的文案会把人引向错误方向。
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
            getattr(self, "api_key", ""),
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
        if self._public_pool:
            return PUBLIC_QUOTA_GUIDANCE
        if self.api_key:
            return f"{QUOTA_GUIDANCE}{APIKEY_GUIDANCE}"
        return f"{QUOTA_GUIDANCE}{APPID_GUIDANCE}"

    def _cred_guidance(self) -> str:
        """当前凭证形态对应的「怎么拿/怎么换」指引。"""
        return APIKEY_GUIDANCE if self.api_key else APPID_GUIDANCE

    def _raise_http_error(self, resp: requests.Response, *, stage: str) -> NoReturn:
        """把 OAuth/eval 的非 200 响应统一映射为 WmshareError，并附 AppID 引导。"""
        status = resp.status_code
        code, detail = self._error_detail(resp)
        label = f"HTTP {status}" + (f", {code}" if code else "")
        suffix = f": {detail}" if detail else ""
        # 索引缺键的原始 detail 会带 Redis namespace / MIDX / 结构体指针等引擎内部
        # 细节（2026-12-22 live 取证），换自述文案时也不能把它拼回信封末尾。
        # 先记标志再清 detail：后续分支要按「缺键」走专属文案，不能靠已清空的串判断。
        index_miss = self._is_index_miss_detail(detail)
        if index_miss:
            detail, suffix = "", ""
        if self._public_pool and status in (401, 403, 429):
            # 免注册访问的拒绝与凭证无关（额度、频次按来源网络共享）：文案不能套用
            # 「检查凭证配置」「换默认应用/等周补」这些自有应用的说法。
            self._raise_public_pool_error(resp, status=status, code=code, label=label, suffix=suffix)
        if status == 429:
            retry_after = resp.headers.get("Retry-After") if hasattr(resp, "headers") else None
            wait = f" (suggest retrying after {retry_after}s)" if retry_after else ""
            if code in QUOTA_CODES:
                # 配额终态透传服务端原串（如 EC_BALANCE_EXHAUSTED），便于程序化
                # except QuotaError 处理；重试已被 _request 抑制。
                raise QuotaError(
                    f"Quota exhausted ({label}){wait}{suffix}. {self._quota_guidance()}",
                    code=code, status=status, retry_after=self._retry_after(resp))
            raise LimitError(
                f"Request rate-limited ({label}){wait}{suffix}. Retry later, or apply for your own AppID to raise your quota. "
                f"{APPID_GUIDANCE}",
                code="rate_limited", status=status, retry_after=self._retry_after(resp))
        if stage == "oauth" and status in (400, 401, 403):
            if self.api_key:
                raise AuthError(
                    f"OAuth authentication failed ({label}){suffix}. "
                    f"The current WMSHARE_API_KEY is invalid (it may have been revoked, expired, or rotated). "
                    f"{APIKEY_GUIDANCE}",
                    code=code or "oauth_denied", status=status)
            raise AuthError(
                f"OAuth authentication failed ({label}){suffix}. "
                f"The current client_id/client_secret is invalid. "
                f"{APPID_GUIDANCE}",
                code=code or "oauth_denied", status=status)
        if status in (401, 403):
            if status == 403 and (code == "POLICY_DENIED" or "策略拒绝" in (detail or "")):
                raise AuthError(
                    f"Server policy denied this call ({label}){suffix}. "
                    f"This is an AppID interface-permission scope restriction, unrelated to quota or credentials; changing AppID will not fix it. "
                    f"Do not retry repeatedly: check application permissions at open.winmale.com Open Platform, "
                    f"or switch to another interface that does not require this permission.",
                    code=code or "policy_denied", status=status)
            raise AuthError(
                f"Authentication or permission denied ({label}){suffix}. "
                f"Check credential configuration; if you have not applied yet, register on the open platform as described above. "
                f"{self._cred_guidance()}",
                code=code or "denied", status=status)
        if status >= 500:
            if index_miss:
                # 网关把引擎缺键映射成 500：本质是参数/状态错，不下「稍后重试」的
                # 误导性结论（原文含 Redis/MIDX 等内部细节，也不再回显）。
                # 两种成因文案不同：门面已把非 cache_key 形态在本地拦掉，能走到
                # 这里还带 idx 的，多半是「键形态对但快照已失效」（索引重建/过期），
                # 此时训「不要手写」是错的——引导改用默认解析或重建即可。
                raise ServerError(
                    f"Index lookup failed ({label}): the server has no snapshot for this query index "
                    f"(the cache_key referenced by idx does not exist; it may have expired or been renamed on rebuild). "
                    f"The simplest fix is to omit idx—breadth interfaces and screener.query automatically "
                    f"resolve the latest index for the current market. If you truly need a fixed index, fetch the current "
                    f"INDEX_KEYS() value again and pass it. "
                    f"{suffix}",
                    code="index_not_found", status=status)
            raise ServerError(
                f"Server error (HTTP {status}){suffix}. Automatic retries still failed; retry later. "
                "If it persists, report the time and request name in the project issues.",
                code=code or "server", status=status)
        if status == 400 and "market mismatch" in (detail or ""):
            # 网关按 (symbol, market) 对注册表校验的拒绝：给出可执行指引，
            # 不再透传英文原串（批量路径 _assert_same_market 有同款指引口径）。
            m = re.search(r"market mismatch for (\S+):\s*request=(\w+)\s+"
                          r"registry=MARKET_(\w+)", detail or "")
            if m:
                reg = m.group(3).lower()
                raise ApiError(
                    f"Symbol market mismatch ({label}): {m.group(1)} belongs to the {reg} registry, "
                    f"but this request was sent with market={m.group(2).lower()}. "
                    f"SDK >=4.9 infers market from symbol shape for 5/6-digit codes; for cases outside inference "
                    f"(letter codes, unusual code lengths) switch the client market with Client(market='{reg}').",
                    code=code or "http", status=status)
        raise ApiError(f"HTTP {status}{suffix}", code=code or "http", status=status)

    def _raise_public_pool_error(self, resp: requests.Response, *, status: int, code: str,
                                 label: str, suffix: str) -> NoReturn:
        """免注册访问下 401/403/429 的映射；code 取自服务端公开池网关的拒绝原因。"""
        retry_after = resp.headers.get("Retry-After") if hasattr(resp, "headers") else None
        wait = f" (suggest retrying after {retry_after}s)" if retry_after else ""
        if status == 429:
            if code in QUOTA_CODES:
                raise QuotaError(
                    f"Guest trial quota exhausted ({label}){wait}{suffix}. {PUBLIC_QUOTA_GUIDANCE}",
                    code=code, status=status, retry_after=self._retry_after(resp))
            if code == "IP_RATE_LIMITED":
                raise LimitError(
                    f"Guest request limit for this network reached ({label}){wait}{suffix}. "
                    f"{PUBLIC_LIMIT_GUIDANCE}",
                    code="ip_rate_limited", status=status, retry_after=self._retry_after(resp))
            if code == "APP_SUSPENDED":
                raise LimitError(
                    f"Guest access temporarily unavailable ({label}){wait}{suffix}: the server suspended the guest quota; "
                    f"retry later. {REGISTER_GUIDANCE}",
                    code="pool_unavailable", status=status, retry_after=self._retry_after(resp))
            raise LimitError(
                f"Request rate-limited ({label}){wait}{suffix}. {PUBLIC_LIMIT_GUIDANCE}",
                code="rate_limited", status=status, retry_after=self._retry_after(resp))
        if status == 403 and code == "IP_BANNED":
            raise AuthError(
                f"Guest access is banned for this network ({label}){suffix}. "
                f"Configuring your own application credentials removes this restriction. {APPID_GUIDANCE}",
                code="ip_banned", status=status)
        raise AuthError(
            f"Guest access denied ({label}){suffix}. "
            f"This call may be outside the guest trial scope, or the server currently does not support guest access; "
            f"sign up for a free account at open.winmale.com, configure credentials, and retry. "
            f"{APPID_GUIDANCE}",
            code=code or "denied", status=status)

    def _get_token(self) -> str:
        if self._token and time.time() < self._token_exp - 60:
            return self._token
        with self._token_lock:
            if self._token and time.time() < self._token_exp - 60:
                return self._token
            if self.api_key:
                form = {"grant_type": "api_key", "api_key": self.api_key}
            else:
                form = {
                    "grant_type": "client_credentials",
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                }
            resp = self._request(
                f"{self.base_url}/v1/oauth/token",
                data=form,
                timeout=self.timeout,
            )
            if resp.status_code != 200:
                self._raise_http_error(resp, stage="oauth")
            try:
                doc = resp.json()
            except ValueError as e:
                raise ApiError(
                    f"OAuth response is not valid JSON (HTTP {resp.status_code}): "
                    f"{self._safe_detail(resp.text, 200)}",
                    code="oauth_response", status=resp.status_code) from e
            if not isinstance(doc, dict):
                raise ApiError(
                    f"Malformed OAuth response: "
                    f"{self._safe_detail(json.dumps(doc, ensure_ascii=False), 300)}",
                    code="oauth_response", status=resp.status_code)
            data = doc.get("data") or doc
            if not isinstance(data, dict):
                data = {}
            token = data.get("access_token")
            if not token:
                raise AuthError(
                    f"OAuth response did not include access_token: "
                    f"{self._safe_detail(json.dumps(doc, ensure_ascii=False), 300)}. "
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
            if self._token_exp == float("inf"):
                # 外部注入 token：没有可换的 secret，401 即令牌失效/被吊销，
                # 原样抛 AuthError 让调用方走「重新生成接入 URL」路径
                raise AuthError(
                    "The injected access_token has expired or been revoked (HTTP 401); "
                    "for hosted MCP, regenerate the endpoint URL in the console",
                    code="oauth", status=401)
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
        if symbol is not None:
            res = resolve_symbol(symbol, explicit_market=market,
                                 session_market=self.market,
                                 catalog=self.catalog)
            mk, anchor = res.market, res.symbol
        else:
            mk = normalize_market(market or self.market or "cn")
            anchor = DEFAULT_SYMBOLS.get(mk, "600519")
        return self._eval_request(lines, anchor=anchor, mk=mk, args=args, mode=mode)

    def _eval_request(self, lines: list[str], *, anchor: str, mk: str,
                      args: dict | None = None, mode: str = "call") -> dict:
        """已解析锚点的 eval 请求本体（call 使用 canonical 锚点，避免二次误判）。"""
        body: dict[str, Any] = {
            "symbol": anchor,
            "xs_lines": lines,
            "args": {"print.plain": True, **(args or {})},
            "script_files": {},
            "mode": mode,
            "market": mk,
        }
        self.last_ec_cost = None  # 每次求值重置：消耗只归因于本次调用
        resp = self._post_authed("/v1/analysis/xs/eval", body)
        if resp.status_code != 200:
            self._raise_http_error(resp, stage="eval")
        try:
            doc = resp.json()
        except ValueError as e:
            raise ApiError(
                f"eval response is not valid JSON (HTTP {resp.status_code}): "
                f"{self._safe_detail(resp.text, 200)}",
                code="response", status=resp.status_code) from e
        if not isinstance(doc, dict):
            raise ApiError(
                f"Malformed eval response: "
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
                    f"eval failed: {code} {message}. {self._quota_guidance()}",
                    code=code, status=resp.status_code)
            if "RATE" in code.upper() or "QUOTA" in code.upper():
                raise LimitError(
                    f"eval failed: {code} {message}. "
                    f"Retry later, or apply for your own AppID to raise your quota. "
                    f"{APPID_GUIDANCE}", code=code, status=resp.status_code)
            raise ApiError(f"eval failed: {code} {message}", code=code,
                           status=resp.status_code)
        self._consume_metering(doc)
        self._consume_upgrade_hint(resp)
        return doc

    def _eval_result_with_anchor(self, xs: list[str], *, anchor: str, mk: str) -> Any:
        doc = self._eval_request(xs, anchor=anchor, mk=mk)
        data = doc.get("data") or {}
        return data.get("result")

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
        head = ("This SDK is below the minimum supported version" if below_min
                else "This SDK is behind the latest release")
        latest_txt = f"latest {latest}" if latest else "latest unknown"
        # latest 缺失（服务端未拉到 PyPI）时不能拼出 "wmshare>=" 这种空约束。
        cmd = (f'pip install -U "wmshare>={latest}"' if latest
               else "pip install -U wmshare")
        warnings.warn(
            f"{head} (client {client}, {latest_txt}"
            + (f", minimum supported {min_ver}" if min_ver else "") + "). "
            f"Upgrade: {cmd}. "
            "Older versions scale EC linearly per symbol for multi-symbol fetches (e.g. kline.snapshot spliced per symbol); "
            "the upgraded SDK routes to the batch interface automatically.",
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
                f"This eval consumed {self.last_ec_cost} EC (warning threshold {self.ec_warn_threshold}). "
                "EC is billed by compute: multi-symbol scripts bill per symbol, and batching saves requests, not EC; "
                "for whole-market snapshot data prefer a single server-side fetch (e.g. cli.moneyflow.board()), "
                "or narrow the symbol set. Client(ec_warn_threshold=None) disables this warning.",
                stacklevel=3)

    def eval_result(self, xs: str | list[str], **kw: Any) -> Any:
        doc = self.eval(xs, **kw)
        data = doc.get("data") or {}
        return data.get("result")

    def _query_index_field_exprs(self, idx: str | None, *, ttl: float = 300.0) -> frozenset[str] | None:
        """查询索引已物化列表达式集合（screener.query 裸码归一用）。

        以 ``INDEX_INFO(LatestIndexKey()|idx).field_exprs`` 为准，按
        ``(market, idx)`` 缓存 ``ttl`` 秒；取不到元数据（旧引擎/显式 idx 不可读）
        返回 ``None``，由调用方决定兜底策略，不阻断原查询。
        """
        key = (str(self.market or "cn").lower(), idx or "")
        now = time.time()
        cached = self._index_field_exprs_cache.get(key)
        if cached is not None and now - cached[0] < ttl:
            return cached[1]
        idx_expr = "LatestIndexKey()" if not idx else json.dumps(idx, ensure_ascii=False)
        lines = [f"idx := {idx_expr}", "return INDEX_INFO(idx)"]
        try:
            info = self.eval_result(lines)
        except WmshareError:
            return None
        raw = info.get("field_exprs") if isinstance(info, dict) else None
        if not isinstance(raw, list):
            return None
        fields = frozenset(
            str(item).strip() for item in raw if isinstance(item, str) and item.strip())
        if fields:
            self._index_field_exprs_cache[key] = (now, fields)
        return fields

    # ---- 目录驱动的调用门面 ----
    def _resolve_symbol(self, symbol: str, *, market: str | None = None,
                        namespace: str | None = None) -> SymbolResolution:
        """调用单一解析器（wmshare.symbols.resolve_symbol）。"""
        return resolve_symbol(symbol, explicit_market=market,
                              session_market=self.market,
                              catalog=self.catalog, namespace=namespace)

    def _canon_symbol(self, symbol: str, *, market: str | None = None,
                      namespace: str | None = None) -> str:
        """标的代码归一（shape > session；显式 market 优先）。"""
        return self._resolve_symbol(symbol, market=market, namespace=namespace).symbol

    # 兼容历史类属性名（测试/外部引用）；单一事实源在 wmshare.symbols。
    _MARKET_INFER_ALPHA_EXCLUDE = ALPHA_MARKET_EXCLUDE

    def _resolve_call_market(self, name: str, sym_value: str | None,
                             kwargs: dict[str, Any]) -> str | None:
        """解析本次调用的 market：显式 kwargs > 标的标记/形态 > None（回落会话默认）。

        与 wmshare.symbols.resolve_symbol 同源（shape > session）。返回 None 仅
        表示「未显式、也未推断出市场」，由调用方回落会话默认。
        """
        explicit = kwargs.get("market")
        if isinstance(explicit, str) and explicit.strip():
            return normalize_market(explicit)
        if not sym_value:
            return None
        res = self._resolve_symbol(str(sym_value), namespace=name.split(".", 1)[0])
        return res.market if res.source != "session" else None

    # 返回形状 → 空结果的零值。目录 shape.kind 以 array/object/scalar 为主，
    # 个别接口写 map/list；未知按标量 None 处理。
    _EMPTY_ARRAY_KINDS = ("array", "list", "dataframe", "timeseries")
    _EMPTY_OBJECT_KINDS = ("object", "map", "dict")

    def _empty_unsupported_market(self, name: str, fn: dict,
                                  allowed: list[str] | tuple[str, ...],
                                  resolved: str, symbol: str) -> Any:
        """函数只覆盖某市场时的「空结果 + 提示」：不发起请求、不计 EC。

        以前这里直接抛 UsageError(code="market")，调用方为了问一句"AAPL 的
        A 股股东增减持"要自己判断市场；现在按目录声明的返回形状给空值，
        并通过 warnings + ``last_market_note``（MCP meta.market_note）提示。
        """
        allowed_list = [str(m) for m in allowed]
        message = (
            f"{name} only covers {'/'.join(allowed_list)} data; symbol {symbol} "
            f"belongs to {resolved}, so an empty result was returned (no request sent, no EC charged). "
            f"For {resolved} data use the corresponding market interface, or switch the symbol to a "
            f"{'/'.join(allowed_list)} security.")
        note = {
            "code": "market_unsupported",
            "message": message,
            "function": name,
            "symbol": symbol,
            "resolved_market": resolved,
            "supported_markets": allowed_list,
            "empty": True,
        }
        self.last_market_note = note
        warnings.warn(message, RuntimeWarning, stacklevel=3)
        returns = fn.get("returns") or {}
        shape = returns.get("shape") or {}
        kind = str(shape.get("kind") or "").lower()
        if kind in self._EMPTY_ARRAY_KINDS:
            return []
        if kind in self._EMPTY_OBJECT_KINDS:
            return {}
        # L1 精简条目没有 shape，只有 desc 首词（ARR · / MAP · / int · …）。
        head = str(returns.get("desc") or "").strip().upper()
        if head.startswith(("ARR", "LIST", "DF", "DATAFRAME", "TIMESERIES")):
            return []
        if head.startswith(("MAP", "DICT", "OBJECT")):
            return {}
        if head.startswith(("INT", "FLOAT", "DOUBLE", "NUMBER", "DECIMAL",
                            "STRING", "BOOL", "SCALAR", "NULL")):
            return None
        # 数据域单票/榜单接口以行数组为主；未知形状按空数组返回。
        return []

    def _resolve_function(self, name: str) -> dict:
        """目录函数查找；把「指标码当函数名」「组合门面名当 cli.call 名」两类
        误用补成可执行的指引。"""
        try:
            return self.catalog.function(name)
        except CatalogError as e:
            if name.split(".", 1)[0] == "indicator":
                raise CatalogError(
                    f"{e}\nHint: call entry points accept only catalog function names (list them with cat.functions_by_domain()); "
                    "metric codes are not function names—for one symbol with many codes use cli.indicator.metrics(sym, codes); "
                    "for a multi-symbol cross-section use cli.screener.query(where=..., fields=[...]) (the server index resolves it in one pass, "
                    "do not loop per symbol), or for a small set use IndicatorAdapter.many(symbols, codes).",
                    code="function") from e
            # 4.9.5：组合门面名（如 "kline.bars"）不是目录函数。estimate_cost
            # 提示、文档示例里常见这类写法，直接报「未知函数」会让人在 cli.call
            # 字符串路径上编造；友好层确有同名方法时指回属性访问。惰性导入
            # wmshare.api 防循环（运行时两模块均已加载，异常兜底不挡原错误）。
            if name.count(".") == 1 and "is a friendly facade method" not in str(e) and "是友好门面方法" not in str(e):
                # catalog.function（2026-12-25）已给「请用 cli.<域>.<方法>()」
                # 处方时原样上抛；仅 FRIENDLY_INDEX 占位底层（组合面直查型）
                # 走旧追加分支补 estimate_cost 指引。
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
                        f"{e}\nHint: {name} is a composite facade (friendly-layer method), not a catalog function—"
                        f"use attribute access cli.{ns}.{method}(...); function names from hints such as estimate_cost "
                        "can be passed directly to cli.call, but composite facade names cannot.",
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
    # 领域例外统一在 wmshare.symbols（此处保留类属性别名，兼容既有引用）。
    RAW_SYMBOL_NAMESPACES = RAW_SYMBOL_NAMESPACES
    NON_SECURITY_CODE_NAMESPACES = NON_SECURITY_CODE_NAMESPACES
    # 通用别名 → 函数实际参数名：用户按目录习惯写 symbol= / sym= 时自动落到该
    # 函数的真实标的名（cbond.of_stock 叫 stk、cbond.call_hits 叫 code）。
    SYMBOL_ALIASES = ("symbol", "sym")

    def _is_symbol_param(self, name: str, param: dict) -> bool:
        """参数是否参与标的识别；macro.code 这类指标码不参与。"""
        if param["name"] not in self.SYMBOL_PARAMS:
            return False
        ns = name.split(".", 1)[0]
        return not (param["name"] == "code" and ns in self.NON_SECURITY_CODE_NAMESPACES)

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
                         sym_param: str | None = None,
                         market: str | None = None) -> str:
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
                    f"{name}: parameter {p['name']} expects {kind}, got {type(value).__name__}",
                    code="params")
            allowed = p.get("enum")
            if allowed is not None and value not in allowed:
                raise UsageError(
                    f"{name}: parameter {p['name']}={value!r} is not in allowed values {allowed}",
                    code="params")

        known = {p["name"] for p in params}
        unknown = set(kwargs) - known
        if unknown:
            raise UsageError(f"{name}: unknown parameters {sorted(unknown)}; valid parameters {sorted(known)}",
                             code="params")
        # None = 「未提供」（2026-12-10）：可选参数（有 default 或非 required）
        # 传 None 直接剔除，不落 XS 字面量、不触发类型校验——门面把可选区间参数
        # 以 begin=None/end=None 形式统一透传的前提。必填参数传 None 仍然报错。
        for p in params:
            nm = p["name"]
            if nm in kwargs and kwargs[nm] is None and not p.get("required"):
                kwargs.pop(nm)
        for p in params:
            provided = p["name"] in kwargs or (sym_override is not None and p["name"] == sym_param)
            if p["name"] in kwargs:
                _validate(p, kwargs[p["name"]])
            if not provided and "default" not in p and p.get("required"):
                raise UsageError(f"{name}: missing required parameter {p['name']}", code="params")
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
                                f"{name}: {p['name']}={v} must be a positive integer (>= 1; "
                                "0 is not supported to mean unlimited)",
                                code="params")
        if self.max_limit is not None:
            # 门面级抬升线（服务端帽**高于**通用 500 的门面，见 _FACADE_LIMIT_RAISE）：
            # 合法请求超 500 时不误拦，交给服务端按该码真实频率判上限。
            # 2026-12-31 二修：抬升只在**处于缺省值**时生效。`max_limit` 是用户自定的
            # 单次请求安全上限，设成 100/1000/3000 都是明确意图——原实现
            # `max(self.max_limit, 抬升值)` 会静默作废收紧意图（实测
            # `Client(max_limit=100)` 下 macro.query(n=1500) 被放行，本应拦下）。
            # 取舍：显式传 500 与缺省 500 无法区分，一律按缺省处理（500 本就是
            # 文档默认值；要硬性 500 请传 499）。
            if self.max_limit == _DEFAULT_MAX_LIMIT:
                _line = max(self.max_limit, _FACADE_LIMIT_RAISE.get(name, 0))
            else:
                _line = self.max_limit
            # "n" 也是窗口根数参数（kline.bars / cbond.bars / cbond.kline_window 都用
            # n）——此前只认 limit/lim，导致 cbond.*(n=10**9) 完全绕过保险丝
            # （2026-11-24 审计实证）。三种命名一视同仁。
            for p in params:
                # type 可能是 "any"（cbond/macro 等 xs 侧 any 签名）——只对真实
                # int 值判定，故放宽类型门不引入误伤。
                if p["name"] in ("limit", "lim", "n") and p["type"] in ("int", "any"):
                    v = kwargs.get(p["name"], p.get("default"))
                    if isinstance(v, int) and not isinstance(v, bool) and v > _line:
                        # 域级引导：kline/moneyflow 的通用熔断线（500）低于其服务端
                        # 域帽，且更长历史有区间分页入口——只劝「解锁更大请求」会
                        # 把用户推向单笔大页（2026-11-30 实锤的日更反模式）。
                        domain = ""
                        if name.startswith("kline."):
                            domain = (f"; kline server-side single-window cap is {KLINE_SERVER_CAP}, "
                                      "for longer history use cli.kline.bars(begin=, end=)"
                                      " (the SDK pages by anchor automatically; ranges bill by scan window, "
                                      "each page <= max_limit rows, narrow ranges with n= are cheaper)")
                        elif name.startswith("moneyflow."):
                            domain = (f"; moneyflow server-side single-request cap is {MONEYFLOW_SERVER_CAP}, "
                                      "for longer history use cli.moneyflow.bars(begin=, end=)")
                        raise LimitError(
                            f"{name}: {p['name']}={v} exceeds the per-request limit {_line}"
                            " (prevents oversized single fetches; adjust via Client(max_limit=...), set None to disable)"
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
                            f"{name}: limit={v} exceeds the per-request cap {cap}"
                            " (public contract cap, enforced client-side at the same value; for longer history use"
                            " holdertrade.by_date by announcement date, or query in segments)",
                            code="limit")
        def _provided(p: dict) -> bool:
            return p["name"] in kwargs or (sym_override is not None and p["name"] == sym_param)

        # 大小写敏感的域（gold 现货品种码）不做裸码归一：见 RAW_SYMBOL_NAMESPACES。
        ns = name.split(".", 1)[0]
        _raw_sym = ns in self.RAW_SYMBOL_NAMESPACES

        def _sym(value: str) -> str:
            return value if _raw_sym else self._canon_symbol(
                value, market=market, namespace=ns)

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
                elif (isinstance(v, (list, tuple))
                      and (p["name"] in ("syms", "symbols")
                           or (name == "kline.snapshot_batch" and p["name"] == "codes"))):
                    v = [_sym(str(x)) if isinstance(x, str) else x for x in v]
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
            raise UsageError('_units must be "base" (default, convert to base units) or "native" (raw script values)',
                             code="units")
        self.last_market_note = None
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
        sym_value = None
        ns = name.split(".", 1)[0]
        # 数组型标的参数（syms/symbols/cal_codes/snapshot codes）同样参与
        # 市场推断与同市场校验；此前只扫单值参数导致 daily_basic_multi 等
        # 锚点落在会话默认标的、跨市场数组混批无拦截。
        array_sym_names = [
            p["name"] for p in params
            if p["name"] in ("syms", "symbols", "cal_codes")
            or (name == "kline.snapshot_batch" and p["name"] == "codes")
        ]
        for p in params:
            if (self._is_symbol_param(name, p) and p["name"] in kwargs
                    and not isinstance(kwargs[p["name"]], (list, tuple))
                    and str(kwargs[p["name"]] or "").strip()):
                sym_value = str(kwargs[p["name"]])
                break
        for pname in array_sym_names:
            val = kwargs.get(pname)
            if isinstance(val, (list, tuple)) and val:
                # 选择器键不作为求值锚点/市场推断依据；锚点仍用会话默认，
                # 逐子树单位换算由返回容器 key 判定（batch_live 混合容器契约）。
                first = next((str(x) for x in val
                              if isinstance(x, str) and x.strip()
                              and not is_selector_symbol(x)), None)
                if first is not None:
                    sym_value = first
                break
        mkt = self._resolve_call_market(name, sym_value, kwargs)
        # 数组标的统一归一（保留 raw-symbol 域的原始大小写）。
        for pname in array_sym_names:
            val = kwargs.get(pname)
            if isinstance(val, (list, tuple)):
                canon = []
                for x in val:
                    if not (isinstance(x, str) and x.strip()):
                        canon.append(x)
                        continue
                    # 选择器键（index.hs300 / industry.S48 / *.index / 中文名）
                    # 是服务端键，不是证券码；保持原样交服务端归一。
                    if is_selector_symbol(x):
                        canon.append(x)
                    else:
                        canon.append(self._resolve_symbol(
                            x, market=mkt, namespace=ns).symbol)
                kwargs[pname] = canon
                if len([x for x in canon if isinstance(x, str) and x]) > 1:
                    self._assert_same_market(name, [str(x) for x in canon if isinstance(x, str)])
        # 先解析 market 再构造 XS：标的一体化归一后的 canonical 代码同时进入
        # xs_lines 与 body.symbol/锚点（CN 会话 BRK.B/AAPL.O 不再原样下发）。
        # 4.57.0 门面名别名：XS 发射名必须用合同权威名——resolved 场景下原始
        # name 是门面名，服务端存在同名但签名不同的域函数（2026-12-26 闭环
        # 实测 kline.bars 直调 500「begin expects string, got int」）。
        emit_name = str(fn.get("name") or name)
        if emit_name != name:
            ns = emit_name.split(".", 1)[0]
        try:
            call_line = self._build_call_line(emit_name, params, kwargs, market=mkt)
        except UsageError as e:
            if fn.get("resolved_from"):
                # 门面名直调形参按目录合同（kline.bars 门面用 symbol/n，
                # 底层 query_bars 用 sym/limit）——报错必须教正确写法
                raise UsageError(
                    f"{e}\nHint: {fn['resolved_from']} is a friendly facade name, resolved to catalog "
                    f"function {emit_name}; parameter names follow the catalog contract—if they differ, call the facade directly via "
                    f"cli.{fn['resolved_from']}(...) attribute access", code="params") from e
            raise
        normalizer = fn.get("normalize_with")
        if normalizer and not _raw:
            lines = [f"__r := {call_line}", f"return {normalizer}(__r)"]
        else:
            lines = [f"return {call_line}"]
        xs = self._require_lines(name) + lines
        symbol = DEFAULT_SYMBOLS.get(str(self.market or "cn").lower(), "600519")
        if sym_value is not None:
            if ns in RAW_SYMBOL_NAMESPACES:
                symbol = str(sym_value).strip()
            else:
                symbol = self._canon_symbol(sym_value, market=mkt, namespace=ns)
        # 目录单一源市场守卫（0 EC Fail-Fast）：
        # - internal L1 辅助函数无市场绑定，跳过；
        # - 无标的参数且未显式传 market= 时（如 intl.holdings13f_roster/filing_forms），
        #   若会话默认市场不在函数允许集合，自动路由到函数首个允许市场（免建多市场客户端）；
        # - 其余情形（错市场标的或显式传了不支持的 market=）返回空结果 + 提示，
        #   不发请求、不计 EC（见 _empty_unsupported_market）。
        allowed_markets = None if fn.get("internal") else fn.get("markets")
        explicit_mkt = kwargs.get("market")
        has_explicit_mkt = isinstance(explicit_mkt, str) and bool(explicit_mkt.strip())
        if allowed_markets:
            if mkt is None and sym_value is None and not has_explicit_mkt:
                if str(self.market or "cn").lower() not in allowed_markets:
                    mkt = allowed_markets[0]
                    if sym_value is None:
                        symbol = DEFAULT_SYMBOLS.get(mkt, symbol)
            effective_market = normalize_market(mkt or self.market)
            if effective_market not in allowed_markets:
                return self._empty_unsupported_market(
                    name, fn, allowed_markets, effective_market,
                    sym_value or symbol)
        else:
            effective_market = normalize_market(mkt or self.market)
        if mkt is not None and sym_value is None:
            # 无标的参数时锚点跟随本次解析市场
            symbol = DEFAULT_SYMBOLS.get(mkt, symbol)
        result = self._eval_result_with_anchor(
            xs, anchor=symbol, mk=effective_market)
        if not _raw and _units == "base":
            # 单位换算跟随本次解析市场（会话 cn + 港/美股标的推断出 hk/us 时，
            # 手→股等 cn 专属换算不得套用到原生为股/份的他市场数据行）；
            # mkt=None 时回落会话默认，行为与 4.8 一致。
            result = apply_units(result, fn, fname=name, validate=self._validate,
                                 market=effective_market, symbol=symbol)
        return project_fields(result, _fields, fname=name)

    def _canon_batch_symbols(self, name: str, symbols: Any,
                             kwargs: dict[str, Any]) -> list[str]:
        """批量标的统一走单一解析器；namespace/显式 market 不再在批量口丢失。

        gold 等 raw-symbol 域保留原始大小写；``market=`` 显式给定时按该市场
        归一，且批量市场校验/eval 锚点跟随同一市场，而不是落回会话默认。
        """
        ns = name.split(".", 1)[0]
        explicit = kwargs.get("market")
        mk = normalize_market(explicit) \
            if isinstance(explicit, str) and explicit.strip() else None
        canon = []
        for value in symbols:
            if ns in RAW_SYMBOL_NAMESPACES:
                canon.append(str(value).strip())
            else:
                canon.append(self._resolve_symbol(
                    str(value), market=mk, namespace=ns).symbol)
        return list(dict.fromkeys(canon))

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
            raise UsageError(f"{impl}: native batch implementation is missing an array parameter", code="params")
        # 与 call_batch 同口径：归一 + 去重（保持首现顺序）；跨市场混批同拒。
        explicit = kwargs.get("market")
        batch_mk = normalize_market(explicit) \
            if isinstance(explicit, str) and explicit.strip() else None
        syms = self._canon_batch_symbols(name, syms, kwargs)
        if not syms:
            return BatchResult(requested=0)
        self._assert_same_market(name, syms, market=batch_mk)
        # 准全市场清单走空参捷径：服务端全市场扫描 + 客户端过滤，
        # 省掉数千元素数组字面量的求值计费（实测 5,693 票 ≈11 万 EC）。
        # 捷径语义 = 服务端「非停牌全市场」，停牌/ETF/无效票静默缺席。
        shortcut = len(syms) >= NATIVE_FULL_MARKET_MIN
        arr_kwargs: dict[str, Any] = {arr_param: [] if shortcut else list(syms)}
        raw = self.call(impl, _raw=True, **arr_kwargs, **kwargs)
        adapted = adapter(raw, syms, name, allow_missing=shortcut)
        if not _raw and _units == "base":
            adapted = apply_units(adapted, self._resolve_function(name), fname=name,
                                  validate=self._validate,
                                  market=batch_mk or self.market,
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
            raise UsageError('on_error must be "raise" or "skip"', code="params")
        if _units not in ("base", "native"):
            raise UsageError('_units must be "base" (default, convert to base units) or "native" (raw script values)',
                             code="units")
        fn = self._resolve_function(name)
        params = fn.get("params") or self.catalog.inventory_params(name)
        sym_param = next((p["name"] for p in params
                          if p["name"] in self.BATCH_SYMBOL_PARAMS), None)
        if sym_param is None:
            raise UsageError(f"{name}: no symbol parameter (sym/symbol/stk/code); batch calls are not supported",
                             code="params")
        if sym_param in kwargs:
            raise UsageError(f"{name}: pass symbols via the symbols argument for batch calls, not {sym_param} in kwargs",
                             code="params")
        explicit = kwargs.get("market")
        batch_mk = normalize_market(explicit) \
            if isinstance(explicit, str) and explicit.strip() else None
        syms = self._canon_batch_symbols(name, symbols, kwargs)
        if not syms:
            return BatchResult()
        requested = len(syms)
        self._assert_same_market(name, syms, market=batch_mk)
        # 批量原生路由（raise 模式）：单次 eval 调批量实现，EC 按量而非 N×单票放大。
        # 置于 max_limit 检查之前——原生路径单次 eval 可承载全市场清单，不受拼接 500 上限。
        route = BATCH_NATIVE_ROUTES.get(name)
        if (on_error == "raise" and self.native_batch and route is not None
                and len(syms) >= self.native_batch_min):
            return self._call_native_batch(name, syms, _raw=_raw, _units=_units,
                                           _fields=_fields)
        if self.max_limit is not None and len(syms) > self.max_limit:
            raise LimitError(
                f"{name}: batch symbol count {len(syms)} exceeds the limit {self.max_limit}"
                f" (split into batches, e.g. codes[i:i+{self.max_limit}]; "
                "or use batch_all() to batch automatically, or batch_iter() to process batch by batch)",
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
                f"{name}: splicing {len(syms)} symbols into one eval scales total EC with symbol count; "
                "if the per-symbol cost is high prefer the native batch interface (e.g. kline.snapshot_batch), "
                "otherwise batch and fetch incrementally.",
                stacklevel=3)
        pairs = []
        emit_name = str(fn.get("name") or name)  # 别名不跨命名空间，ns 沿用原值
        for s in syms:
            line = self._build_call_line(emit_name, params, kwargs, sym_override=s,
                                         sym_param=sym_param, market=batch_mk)
            pairs.append(f'{_xs_literal(s)}: {normalizer}({line})' if normalizer and not _raw
                         else f"{_xs_literal(s)}: {line}")
        xs = self._require_lines(name) + [f"return {{{', '.join(pairs)}}}"]
        result = self._eval_result_with_anchor(
            xs, anchor=syms[0], mk=normalize_market(batch_mk or self.market))
        if not isinstance(result, dict):
            raise ApiError(f"{name}: batch response is not a MAP ({type(result).__name__})", code="batch")
        missing = [sym for sym in syms if sym not in result]
        if missing:
            raise ApiError(
                f"{name}: batch response is missing {len(missing)} symbols: {missing[:10]}"
                + (f" and {len(missing)} total" if len(missing) > 10 else ""),
                code="batch_missing",
            )
        if not _raw and _units == "base":
            for s, v in result.items():
                result[s] = apply_units(v, fn, fname=name, validate=self._validate,
                                        market=batch_mk or self.market, symbol=s)
        # raise 模式把 N 个标的压进一次 eval：1 次请求
        out = BatchResult(results=result, requests=1, requested=requested,
                          ec_cost=self.last_ec_cost or 0)
        return _project_batch(out, _fields, fname=name)

    # ---- 分批执行器（批量绕开 429 的正式入口） ----
    def _assert_same_market(self, name: str, syms: list[str],
                            market: str | None = None) -> None:
        """批量代码必须同属目标市场——跨市场混批会取到错误数据。

        实测（2026-10-29）：cn 客户端批量混入 00700 不报错，但该港股标的的 close/percent
        与 hk 客户端结果不符（387.6 vs 377.6、+0.62% vs -2.58%，连涨跌方向都相反）——
        网关只校验请求锚点（xs_eval_target.go 的 checkMarketMatch），xs_lines 内代码
        不校验，本市场引擎上下文解析他市场符号会走错数据管线。

        仅当代码出现在**其他市场代码表**时报错；代码表里都没有（新股/ETF）放行，
        不误伤。显式 ``market=`` 批量按目标市场校验；常规同市场批量只加载本市场
        代码表（毫秒级、带缓存）。
        """
        mk = normalize_market(market or self.market or "cn")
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
        langs = {"cn": "A-shares", "hk": "HK", "us": "US"}
        sample = ", ".join(f"{c} ({langs[m]})" for c, m in foreign[:5])
        extra = f" and {len(foreign)} total" if len(foreign) > 5 else ""
        raise UsageError(
            f"{name}: symbols {sample}{extra} do not belong to the current market (Client market={mk}). "
            "Mixed-market batches are not supported—the gateway validates only the request anchor, and foreign-market codes "
            "resolve through the wrong data pipeline in this market's engine context, making close/percent values unreliable. "
            f"Call Client(market=\"cn\"/\"hk\"/\"us\") separately per market: "
            "full A-share market 11 batches + HK 6 batches + US 12 batches = 29 requests.",
            code="market")

    def _batch_size(self, batch_size: int | None, name: str) -> int:
        size = int(batch_size) if batch_size is not None else (self.max_limit or 500)
        if size <= 0:
            raise UsageError(f"{name}: batch_size must be a positive integer, got {size}", code="params")
        if self.max_limit is not None and size > self.max_limit:
            raise UsageError(
                f"{name}: batch_size={size} exceeds the per-batch limit {self.max_limit}"
                f" (at most {self.max_limit} symbols per batch; adjust via Client(max_limit=...))",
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
            raise UsageError('on_batch_error must be "raise" or "skip"', code="params")
        if "_df" in kwargs:
            # 2.0 起 call() 已无 _df；批量入口的 results 恒为行数组，
            # 这里显式拦截以防 _df 被当成 XS 参数下发（报错更可读）。
            raise UsageError(
                f"{name}: batch entry points do not support _df (removed in 2.0)—results stay as normalized row arrays; "
                "use BatchResult.to_df() for the long table (one row per symbol); "
                "for facade-level DataFrames take values from results per batch and convert yourself.", code="params")
        size = self._batch_size(batch_size, name)
        syms = self._canon_batch_symbols(name, symbols, kwargs)
        explicit = kwargs.get("market")
        batch_mk = normalize_market(explicit) \
            if isinstance(explicit, str) and explicit.strip() else None
        self._assert_same_market(name, syms, market=batch_mk)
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
                    f"{name}: batch {idx}/{total} quota exhausted ({start} / {len(syms)} symbols completed). "
                    f"{QUOTA_GUIDANCE} "
                    f"Resume after recovery: batch_all({name!r}, codes[{start}:]). "
                    f"Original error: {e}", code=getattr(e, "code", ""), status=429,
                    retry_after=getattr(e, "retry_after", None)) from e
            except LimitError as e:
                if getattr(e, "code", "") == "rate_limited" or getattr(e, "status", None) == 429:
                    raise LimitError(
                        f"{name}: batch {idx}/{total} rate-limited ({start} / {len(syms)} symbols completed). "
                        "The server rate-limits by request count (free tier 500/hour, 5,000/day); "
                        f"resume later: batch_all({name!r}, codes[{start}:]); "
                        "or increase batch_size to reduce request count, or apply for a higher tier. "
                        f"Original error: {e}", code="rate_limited", status=429,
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
            syms = self._canon_batch_symbols(name, symbols, kwargs)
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

        ``INTERNAL_CATALOG_NS`` 中的命名空间不进补全（机制为未来内部域保留；
        2026-12-09 起 ``rptdom`` 已移出该集合对外公开——提取域报表经
        ``cli.rptdom.*`` 直达，与 ``cli.statements`` 认证三表的口径区分见
        fund.statements.yaml 各条目 boundary/when_to_use 与
        docs/STATEMENTS_GOVERNANCE.md）。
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
        # 内部命名空间先拦（机制为未来内部域保留；当前集合为空——rptdom 已于
        # 2026-12-09 公开化，经属性直达 cli.rptdom.*）。底层亦可 cli.call。
        if ns in INTERNAL_CATALOG_NS:
            raise AttributeError(
                f"Namespace {ns!r} is internal and not accessible as an attribute; "
                f"use cli.statements.balance/income/cashflow/indicators/audit for statements and audit; "
                f"for low-level access use cli.call({ns + '.xxx'!r}, ...)")
        cls = FRIENDLY_NAMESPACES.get(ns)
        if cls is not None:
            return cls(self)
        gcls = GENERATED_NAMESPACES.get(ns)
        if gcls is not None:
            return gcls(self)
        if ns not in self.catalog.namespaces():
            raise AttributeError(
                f"Namespace {ns!r} is not in the catalog; available friendly entries "
                f"{sorted(FRIENDLY_NAMESPACES)} or low-level namespaces "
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
