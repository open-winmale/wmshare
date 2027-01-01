"""Tool implementations.  Protocol serialization lives in ``server.py``."""

from __future__ import annotations

import contextvars
import hashlib
import math
import os
import re
import statistics
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, NotRequired, TypedDict

import wmshare
from wmshare._credentials import read_credentials_file
from wmshare.client import BatchResult, Client
from wmshare.contract import ROW_TABLE_KEYS
from wmshare.errors import (
    AuthError,
    CatalogError,
    LimitError,
    UsageError,
    WmshareError,
)
from wmshare.mcp.constants import (
    CONSOLE_URL,
    CREDENTIAL_PATH,
    DEFAULT_MARKET,
    DOCS_URL,
    MARKETS,
    MAX_ROWS,
    SOURCE,
)

#: MCP 工具统一返回信封——wire 级 outputSchema 的单一事实源。``server.protocol``
#: 就地覆写工具返回注解为本类后，FastMCP（mcp≥1.10）据此生成字段级 outputSchema，
#: LLM 无须猜信封结构。两个 SDK 行为约束（mcp/server/fastmcp/utilities/func_metadata.py）：
#: ① 本模块有 ``from __future__ import annotations``，类体内注解会变 ForwardRef，
#:    CPython 对 ForwardRef 不做 NotRequired 可选键探测（__required_keys__ 全 required，
#:    2026-11-27 spike 实证）——故必须用函数式 TypedDict 让表达式即时求值；
#: ② NotRequired 键缺席时 ``model_dump`` 会显式输出 null（无 exclude_unset），
#:    故可选键一律 ``Any``（空 schema 对 null 宽容，``NotRequired[str]`` 会被
#:    jsonschema 第二层拒绝）。data/error 二选一，由 ok 判定。
Envelope = TypedDict(
    "Envelope",
    {
        "ok": bool,
        # 4.9.5 顶层重新引入：与 SDK 组合面 {ok,as_of,data,meta} 同层同义；
        # 无截止日为空串（与门面 str(as_of or "") 一致）。meta 内仍无 as_of
        # （3.0.0 移除的 meta 溯源键不恢复）。
        "as_of": str,
        "meta": dict[str, Any],
        "links": dict[str, str],
        "data": NotRequired[Any],
        "error": NotRequired[Any],
    },
)


@dataclass
class MCPRuntime:
    """Process-local runtime.  Clients are created lazily and reused.

    credential_source 两种模式：
    - ``env``（默认，本地 stdio）：Client.from_env 按市场缓存一个客户端；
    - ``request``（官方托管 streamable-http）：反代校验 MCP Token 后把 Bearer 注入
      request_bearer contextvar，客户端按 (market, token 指纹) 键控缓存（LRU 上限
      REQUEST_CLIENT_CAP，防多租户连接风暴），以 access_token 直透调数、不需要
      appkey/secret；无 Bearer 时走匿名公共池（_public_pool，与匿名 SDK/SkillHub
      同一套规则），并把反代签名透传的访客标识带给接口，按来源 IP 限流/计量。
    """

    market: str = DEFAULT_MARKET
    # 单次 MCP 调用的 EC 事后上限。不是 LLM 可传参数，只能由部署方通过
    # WMSHARE_MCP_MAX_EC 收紧/放宽；超限时抛 LimitError(code="ec_budget")。
    max_ec_per_call: int = 200_000
    credential_source: str = "env"
    _clients: OrderedDict[tuple[str, str], Client | Any] | None = None

    def __post_init__(self) -> None:
        self.market = _market(self.market)
        if self.credential_source not in ("env", "request"):
            raise ValueError(f"Invalid credential_source: {self.credential_source!r} (expected env|request)")
        raw = os.getenv("WMSHARE_MCP_MAX_EC", "").strip()
        if raw:
            try:
                self.max_ec_per_call = max(1, int(raw))
            except ValueError:
                pass  # 非法配置沿用默认值，不因环境变量让 MCP 起不来
        self._clients = OrderedDict()

    def client(self, market: str | None = None) -> Client | Any:
        market = _market(market or self.market)
        assert self._clients is not None
        if self.credential_source == "request":
            bearer = request_bearer.get()
            visitor = request_visitor_ip.get()
            # 托管部署可用 WMSHARE_BASE_URL 指到 test-api（或其它白名单 host）；
            # 缺省沿用 Client 默认 prod base。合法 host 由 Client 构造期 validate_base_url 校验。
            base = (os.getenv("WMSHARE_BASE_URL")
                    or os.getenv("OPEN_PLATFORM_BASE_URL") or "").strip() or None
            if bearer:
                key = (market, _cred_fingerprint(bearer))
                cached = self._clients.get(key)
                if cached is None:
                    client = Client(access_token=bearer, market=market, base_url=base)
                    cached = self._decorate(client)
                    self._clients[key] = cached
                else:
                    self._clients.move_to_end(key)
                while len(self._clients) > REQUEST_CLIENT_CAP:  # LRU：挤掉最久未用
                    self._clients.popitem(last=False)
                return cached
            # 匿名：走公共池（与匿名 SDK / SkillHub 同规则）；只认反代签名的访客标识，
            # 避免直连 sidecar 时所有匿名流量挤进服务器出口 IP 的同一份额度。
            if not visitor:
                raise AuthError(
                    "Anonymous MCP request is missing the gateway-injected visitor identity; access through the /v1/mcp endpoint, "
                    "or sign in at open.winmale.com/mcp to generate an MCP Token",
                    code="visitor_ip_missing",
                )
            key = (market, "public:" + _cred_fingerprint(visitor))
            cached = self._clients.get(key)
            if cached is None:
                client = Client(_public_pool=True, market=market, base_url=base)
                cached = self._decorate(client, visitor=visitor)
                self._clients[key] = cached
            else:
                self._clients.move_to_end(key)
            while len(self._clients) > REQUEST_CLIENT_CAP:
                self._clients.popitem(last=False)
            return cached
        env_key = (market, "")  # env 模式单用户，指纹位恒空串
        if env_key not in self._clients:
            client = Client.from_env(market=market)
            self._clients[env_key] = self._decorate(client)
        return self._clients[env_key]

    def _decorate(self, client: Client | Any, visitor: str | None = None) -> Client | Any:
        headers = getattr(client.session, "headers", None)
        if headers is not None:
            headers["User-Agent"] = f"wmshare-mcp/{wmshare.__version__}"
            headers["X-WM-Client"] = f"wmshare-mcp/{wmshare.__version__}"
            if visitor:
                headers["X-WM-MCP-Client-IP"] = visitor
        return client


# 托管模式多租户客户端缓存上限：防每请求新建连接风暴（R4），也防 token 种类无限增长。
REQUEST_CLIENT_CAP = 64

# 反代（winmale /mcp）校验 MCP Token 后把 Bearer 放进 contextvar，工具线程经
# client() 直透调数。只在本进程内存流转，不落盘不进日志。
request_bearer: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "wmshare_mcp_request_bearer", default=None
)

# 反代（winmale /mcp）为无 Token 请求注入的访客标识（HMAC 签名串，原样透传给数据接口）。
request_visitor_ip: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "wmshare_mcp_request_visitor_ip", default=None
)


def _cred_fingerprint(token: str) -> str:
    """token 指纹（SHA-256 前 16 位）——只作缓存键，不还原凭证。"""
    return hashlib.sha256(token.encode()).hexdigest()[:16]


def _market(value: str | None) -> str:
    market = str(value or DEFAULT_MARKET).strip().lower()
    if market not in MARKETS:
        raise ValueError(f"market must be one of cn/hk/us, got {market!r}")
    return market


def _links() -> dict[str, str]:
    return {"console": CONSOLE_URL, "docs": DOCS_URL}


@lru_cache(maxsize=1)
def _source_rev() -> str:
    """随包目录锚定的上游脚本仓 rev（Agent 据此定位数据快照版本）。

    模块级缓存：upstream_rev 在包内是常量，避免每次工具调用都读 inventory.json。
    目录不可用时返回空串，不让信封构造失败。
    """
    try:
        return str(wmshare.load().stats().get("upstream_rev") or "")
    except Exception:  # pragma: no cover - 目录损坏时降级，不阻断工具
        return ""


#: 数据截止日相对取数当天的"新鲜"上限（自然日）。超过则标 stale，
#: 让 LLM 不会把旧快照当实时数据。可用 WMSHARE_MCP_STALE_DAYS 部署方覆盖。
#: 2026-12-26 A2：判定实现下沉 ``wmshare.contract``（门面 attrs 与 MCP 信封同源），
#: 本模块只保留同名别名以兼容既有导入面与测试。
from wmshare.contract import STALE_AFTER_DAYS as STALE_AFTER_DAYS  # noqa: E402
from wmshare.contract import extract_as_of as _extract_as_of_shared  # noqa: E402
from wmshare.contract import stale_after_days as _stale_after_days  # noqa: E402

_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")


def _extract_as_of(data: Any, depth: int = 0) -> str:
    """历史名保留（实现见 ``wmshare.contract.extract_as_of``）。"""
    return _extract_as_of_shared(data, depth)


def _provenance(runtime: MCPRuntime | None, data: Any = None) -> dict[str, Any]:
    """溯源：取数时刻 + 数据截止日 + 新鲜度分级。

    data_freshness 三态：unknown（无 runtime/无法判日期）、live（截止日在窗口内）、
    stale（截止日超出窗口）。旧调用点不传 data 时保持 live/unknown 原语义，
    仅在能解析出截止日时才新增分级与 data_as_of 键——对既有信封是纯增量。
    """
    now = datetime.now(timezone.utc)
    out: dict[str, Any] = {"retrieved_at": now.isoformat(timespec="seconds")}
    if runtime is None:
        out["data_freshness"] = "unknown"
        return out
    as_of = _extract_as_of(data)
    if not as_of:
        out["data_freshness"] = "live"
        return out
    matched = _ISO_DATE.match(as_of)
    assert matched is not None
    try:
        # 数据日期是无时区自然日（披露/交易日），由同一时刻快照 now 换算本地自然日：
        # 与调用端 date.today() 同口径且与 retrieved_at 共享单次取时钟，避免 UTC 与
        # 本地跨日时段（如 UTC+8 00:00-08:00）差 1 天或跨午夜竞态。
        age_days = (now.astimezone().date()
                    - date(*(int(g) for g in matched.groups()))).days
    except ValueError:  # 非法日期（如 2026-13-40）不伪造新鲜度
        out["data_freshness"] = "unknown"
        return out
    limit = _stale_after_days()
    out["data_freshness"] = "stale" if age_days > limit else "live"
    out["data_as_of"] = as_of
    out["data_age_days"] = max(0, age_days)
    out["freshness_window_days"] = limit
    return out


def _meta(
    runtime: MCPRuntime,
    *,
    units: str = "base",
    row_count: int = 0,
    rows_total: int = 0,
    truncated: bool = False,
    next_action: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "market": runtime.market,
        "source": SOURCE,
        "source_rev": _source_rev(),
        "units": units,
        "row_count": row_count,
        "rows_total": rows_total,
        "truncated": truncated,
        "next_action": next_action,
    }
    out.update(_provenance(runtime, extra.pop("_freshness_data", None)))
    out.update(extra)
    # 守护关闭必须在信封里可见：raw=True 跳过规范化与单位换算，units=native
    # 保留脚本原值。LLM 不能把这类诊断结果当已守护数据做数值结论。
    # 只在关闭时新增键，正常路径的信封保持字节级兼容。
    if bool(out.get("raw", False)) or out.get("units") == "native":
        out["guards_off"] = True
        out["guard_note"] = (
            "raw=True / units=native disabled SDK unit conversion, magnitude checks, and invariant checks; "
            "results are for caliber diagnostics only—do not use them for numeric conclusions or cross-unit comparisons"
        )
    return out


def success(
    runtime: MCPRuntime,
    data: Any,
    *,
    output: str = "sample",
    max_rows: int = MAX_ROWS,
    **meta: Any,
) -> dict[str, Any]:
    output = _output(output)
    max_rows = _max_rows(max_rows)
    tail = _time_series_tail(data)
    tail_keys = _tail_keys(data)
    data = _plain(data)
    rows_total = _row_count(data)
    shown: Any = data
    truncated = False
    if output == "count":
        shown = None
    elif output == "summary":
        shown = _summary(data)
    elif isinstance(data, list) and len(data) > max_rows:
        shown = data[-max_rows:] if tail else data[:max_rows]
        truncated = True
        meta.setdefault(
            "next_action",
            (f"Time series keeps only the latest {max_rows} rows; narrow the query range or use output=summary/count"
             if tail else
             f"Increase max_rows (<= {MAX_ROWS}), narrow the filter, or use output=summary/count"),
        )
    elif isinstance(data, dict):
        shown, dict_truncated = _limit_tree(data, max_rows, tail_keys)
        truncated = dict_truncated
        if truncated:
            # 分时包（bars 走尾部保留）的截断含义与通用情况不同：已保留最新桶，
            # 「缩小 include/查询范围」对定长单日包不可执行。提示须**可执行**并按
            # 上限分档——max_rows 已到 MAX_ROWS 时再劝「提高 max_rows」是无解建议
            # （min_bars 全天桶数 CN 241 / HK ≈331 / US ≈391 > 硬上限 200，MCP
            # 单次永远拿不全，全量只在 SDK 门面侧完整返回）。
            has_tail_series = any(tail_keys.values()) or _has_tail_series(data)
            if has_tail_series:
                tail_action = (
                    f"Kept the latest {max_rows} time-series points; for more increase max_rows"
                    f" (cap {MAX_ROWS}) or use output=summary"
                    if max_rows < MAX_ROWS else
                    f"Kept the latest {max_rows} time-series points (hard per-call cap {MAX_ROWS}); "
                    "this payload is fixed-length and exceeds the hard cap (e.g. min_bars full-day buckets 241–391). "
                    "For the full payload use the SDK facade cli.kline.min_bars(...), or use output=summary for aggregates"
                )
            meta.setdefault(
                "next_action",
                (tail_action if has_tail_series else
                 "Result contains nested lists over the limit; narrow include/query scope or use output=summary/count"),
            )
    row_count = rows_total if output == "count" else _row_count(shown)
    return {
        "ok": True,
        # 顶层 as_of 与 SDK 门面同层同义；从原始 data 取截止日（_plain 后结构不变）。
        "as_of": _extract_as_of(data),
        "data": shown,
        "meta": _meta(runtime, row_count=row_count, rows_total=rows_total,
                      truncated=truncated, _freshness_data=data, **meta),
        "links": _links(),
    }


def error(exc: Exception, runtime: MCPRuntime | None = None) -> dict[str, Any]:
    """错误信封同样带溯源标记；runtime 缺省可空，兼容所有旧调用点。"""
    kind = type(exc).__name__
    code = str(getattr(exc, "code", "") or kind.lower())
    message = str(exc)
    fix: list[str] = []
    if isinstance(exc, AuthError):
        kind = "AuthError"
        code = "credential_required" if ("Missing credentials" in message or "缺少凭证" in message) else (code or "auth")
        fix = [
            f"Open {_links()['console']} to create/rotate a single API Key v2 (or legacy client_id/client_secret)",
            "Run wmshare-mcp setup --api-key-stdin --market cn (single API Key v2, recommended)",
            "Legacy pair: wmshare-mcp setup --client-id ... --client-secret-stdin --market cn; "
            "or set WMSHARE_API_KEY / WMSHARE_CLIENT_ID + WMSHARE_CLIENT_SECRET",
        ]
    elif isinstance(exc, LimitError):
        kind = "LimitError"
        code = code or "limit"
        retry_after = getattr(exc, "retry_after", None)
        if retry_after is not None:
            fix.append(f"Wait about {retry_after:g} seconds before retrying")
        fix.extend(["Use wmshare_batch for multiple symbols", "Narrow the date range or symbol count"])
    elif isinstance(exc, CatalogError):
        kind = "CatalogError"
        code = code or "catalog"
        fix = ["Call wmshare_search first, then check parameters with wmshare_contract"]
    elif isinstance(exc, UsageError):
        kind = "UsageError"
        code = code or "params"
        fix = ["Invalid parameters: check the parameter contract with wmshare_contract and correct them"]
    elif isinstance(exc, ValueError):
        kind = "UsageError"
        code = "params"
        fix = ["Invalid parameters: check enum values, dates/ranges, and row limits"]
        if getattr(exc, "code", "") == "gateway_policy":
            code = "gateway_policy"
            fix = ["This route is not exposed by the MCP gateway; call the local Python SDK directly "
                   "and control output paths in your own environment"]
    elif isinstance(exc, WmshareError):
        fix = ["Fix parameters according to message; query the parameter contract with wmshare_contract"]
        if type(exc).__name__ == "DataError":
            fix = ["Do not swallow DataError: verify units/magnitude and metric definitions before switching interfaces"]
    else:
        kind = "ToolError"
        code = code or "tool"
        fix = ["Check configuration with wmshare_status first, then narrow the request and retry"]
    return {
        "ok": False,
        # 错误信封无数据可判定截止日，与 SDK 门面失败分支同义（空串）。
        "as_of": "",
        "error": {"kind": kind, "code": code, "message": message, "fix": fix},
        "meta": {
            "source": SOURCE,
            "source_rev": _source_rev(),
            "next_action": fix[0] if fix else None,
            **_provenance(runtime),
        },
        "links": _links(),
    }


def _output(value: str) -> str:
    if value not in ("sample", "count", "summary"):
        raise ValueError("output must be sample/count/summary")
    return value


def _max_rows(value: int) -> int:
    if isinstance(value, bool) or not 1 <= int(value) <= MAX_ROWS:
        raise ValueError(f"max_rows must be between 1 and {MAX_ROWS}")
    return int(value)


def _plain(value: Any) -> Any:
    """把门面返回值收敛为 JSON 安全的行数组/标量。

    门面（``cli.ns.method``）2.0 起默认返回 pandas DataFrame；MCP 边界必须
    先转 records，否则 ``str(DataFrame)`` 会把截断后的 pandas 文本预览塞进
    ``data``（列被折断、row_count 误报 1、max_rows 失效）。
    """
    if isinstance(value, BatchResult):
        return flatten_batch(value)
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        # NaN/Inf 不是合法 JSON；pandas 缺失值在序列化层统一收敛为 null
        return value if math.isfinite(value) else None
    to_records = getattr(value, "to_dict", None)
    if callable(to_records):  # DataFrame → 行数组（Series 等非 records 形态走兜底）
        try:
            return _plain(to_records("records"))
        except (TypeError, ValueError):
            pass
    # pandas NA/NaT 既不是 float 也不能 JSON 序列化
    if type(value).__name__ in {"NAType", "NaTType"}:
        return None
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):  # datetime/date/Timestamp → ISO 字符串
        try:
            return isoformat()
        except (TypeError, ValueError):
            pass
    item = getattr(value, "item", None)  # numpy 标量 → 原生标量
    if callable(item) and not hasattr(value, "index"):
        try:
            return _plain(item())
        except (TypeError, ValueError):
            pass
    return str(value)


def _time_series_tail(value: Any) -> bool:
    """是否为升序时间序列 DataFrame（超限时保留最新行）。

    只认 ``date`` / ``sas`` 列且字符串升序；排名类 DataFrame（如龙虎榜）
    不含这两列，仍走头部截断。裸 list[dict] 不在此泛化——顶层普通列表
    （history 行数组等）保持既有“头部截断”语义，嵌套键方向由 `_tail_keys`
    的上下文键判定（data.series / data.points / bars）。
    """
    to_records = getattr(value, "to_dict", None)
    columns = getattr(value, "columns", None)
    if not callable(to_records) or columns is None:
        return False
    names = {str(name) for name in columns}
    key = "date" if "date" in names else "sas" if "sas" in names else None
    if key is None:
        return False
    try:
        raw_values = value[key].tolist()
    except (AttributeError, KeyError, TypeError, ValueError):
        return False
    values: list[str] = []
    for item in raw_values:
        if item is None:
            continue
        token = str(item)
        # 缺失值在 str() 下会变成 "nan"/"NaT"/"None" 这类字面量；夹在中间会
        # 让排序判定失败，时间序列静默退回头部截断（保留最旧而非最新）。
        if token in {"nan", "NaT", "None", ""}:
            continue
        values.append(token)
    return bool(values) and values == sorted(values)


# dict 内这些 list 键按时间序列处理（超限保留尾部最新行）。只放**升序分时/序列
# 包**的键名：min_bars/min1 的 bars 是 {hm: {...}} 展平后的升序桶数组，被
# MAX_ROWS=200 头部截断会丢掉整个下午（241 桶只回 09:30..13:44）。白名单精确到
# 键名，绝不泛化成「任意 list」——holdertrade.rows / blocktrade 行数组等要保持
# 头部截断语义（2026-11-30 修正：初版方案想改 _time_series_tail 认 list，
# 那会波及所有 dict 内列表，属行为回退）。
_TAIL_LIST_KEYS = frozenset({"bars"})


#: 嵌套信封中明确按时间序列/采样点处理的键；rows/items/events/deals 等榜单
#: 行表仍保持头部截断。顶层裸 list 不在此泛化，避免普通行数组被误当时间序列。
_TAIL_NESTED_KEYS = frozenset({"series", "points", "data"})


def _list_ascending_by_time(value: Any) -> bool:
    """list[dict] 是否按 date/sas 升序（只用于明确的嵌套时间序列键）。"""
    if not isinstance(value, list) or not value \
            or not all(isinstance(row, dict) for row in value):
        return False
    names = {str(k) for row in value[:20] for k in row.keys()}
    key = "date" if "date" in names else "sas" if "sas" in names else None
    if key is None:
        return False
    values: list[str] = []
    for row in value:
        item = row.get(key)
        if item is None:
            continue
        token = str(item)
        if token in {"nan", "NaT", "None", ""}:
            continue
        values.append(token)
    return bool(values) and values == sorted(values)


def _tail_keys(data: Any) -> dict[str, bool]:
    """dict/blocks 中值为时间序列的键（须在 _plain 前判定）。

    DataFrame 带 date/sas 列且升序按尾部保留；``bars`` 等显式分时键、
    嵌套信封里的 ``data.series`` / ``data.points`` / 升序 ``data`` 长表
    也按尾部保留；其余行表/榜单仍头部截断。
    """
    if not isinstance(data, dict):
        return {}
    blocks = data.get("blocks")
    target = blocks if isinstance(blocks, dict) else data
    out: dict[str, bool] = {}
    for key, value in target.items():
        name = str(key)
        out[name] = (
            (isinstance(value, list) and name in _TAIL_LIST_KEYS)
            or _time_series_tail(value)
            or (name in _TAIL_NESTED_KEYS
                and isinstance(value, list)
                and _list_ascending_by_time(value))
        )
    return out


def _find_row_table(data: Any) -> list[Any] | None:
    """递归寻找主行表（信封 data / data.rows / items / events / series / points...）。"""
    if isinstance(data, list):
        return data if not data or all(isinstance(r, dict) for r in data) else None
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("data"), (dict, list)):
        found = _find_row_table(data["data"])
        if found is not None:
            return found
    for key in ROW_TABLE_KEYS:
        value = data.get(key)
        if isinstance(value, list):
            if not value or all(isinstance(r, dict) for r in value):
                return value
        elif isinstance(value, dict):
            found = _find_row_table(value)
            if found is not None:
                return found
    return None


def _has_tail_series(data: Any) -> bool:
    if isinstance(data, dict):
        if any(_tail_keys(data).values()):
            return True
        return any(_has_tail_series(v) for v in data.values())
    if isinstance(data, list) and data and all(isinstance(v, dict) for v in data):
        return any(_has_tail_series(v) for v in data)
    return False


def _row_count(data: Any) -> int:
    if data is None:
        return 0
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        if data.get("blocks") and isinstance(data["blocks"], dict):
            return sum(_row_count(v) for v in data["blocks"].values())
        table = _find_row_table(data)
        if table is not None:
            return len(table)
        return 1
    return 1


def _summary(data: Any) -> dict[str, Any]:
    rows = data if isinstance(data, list) else None
    if rows is None and isinstance(data, dict):
        if data.get("blocks") and isinstance(data["blocks"], dict):
            return {
                "block_row_counts": {
                    name: _row_count(value) for name, value in data["blocks"].items()
                }
            }
        rows = _find_row_table(data)
    if rows is None:
        return {"row_count": _row_count(data)}
    numeric: dict[str, list[float]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        for key, value in row.items():
            if key == "symbol" or isinstance(value, bool):
                continue
            if isinstance(value, (int, float)) and math.isfinite(float(value)):
                numeric.setdefault(str(key), []).append(float(value))
    return {
        "columns": sorted({k for row in rows if isinstance(row, dict) for k in row}),
        "numeric_stats": {
            key: {
                "count": len(values),
                "min": min(values),
                "median": statistics.median(values),
                "mean": statistics.fmean(values),
                "max": max(values),
            }
            for key, values in sorted(numeric.items())
        },
    }


def _limit_tree(data: Any, max_rows: int,
                tail_keys: dict[str, bool] | None = None,
                tail: bool = False) -> tuple[Any, bool]:
    """Apply the output cap to list values in dict/block payloads.

    ``tail_keys`` 标记顶层 dict/blocks 中的时间序列键：超限时保留尾部最新行；
    其余列表仍保留头部。更深层列表不追踪类型，维持原语义。
    """
    tail_keys = tail_keys or {}
    if isinstance(data, list) and len(data) > max_rows:
        return (data[-max_rows:] if tail else data[:max_rows]), True
    if isinstance(data, dict) and isinstance(data.get("blocks"), dict):
        blocks = data["blocks"]
        limited: dict[str, Any] = {}
        truncated = False
        for key, value in blocks.items():
            value, value_truncated = _limit_tree(
                value, max_rows, tail=tail_keys.get(str(key), False))
            limited[key] = value
            truncated = truncated or value_truncated
        # blocks 里只放块；其余顶层键（symbol 等）必须留在顶层。此前把 symbol
        # 塞进 blocks 会让 _row_count 把它当一行（wmshare_company 每次多报 1）、
        # _summary 的 block_row_counts 里出现伪块。
        rest = {key: value for key, value in data.items() if key != "blocks"}
        if rest:
            rest, rest_truncated = _limit_tree(rest, max_rows, tail_keys)
            truncated = truncated or rest_truncated
        payload: dict[str, Any] = dict(rest)
        payload["blocks"] = limited
        return payload, truncated
    if isinstance(data, dict):
        out: dict[str, Any] = {}
        truncated = False
        for key, value in data.items():
            if isinstance(value, list) and len(value) > max_rows:
                out[key] = (value[-max_rows:] if tail_keys.get(str(key))
                            else value[:max_rows])
                truncated = True
            elif isinstance(value, dict):
                # 递归时必须带上该层自己的时间序列键（如信封 data.series），
                # 否则嵌套升序序列会被默认头部截断，丢掉最新行。
                out[key], value_truncated = _limit_tree(
                    value, max_rows, _tail_keys(value))
                truncated = truncated or value_truncated
            else:
                out[key] = value
        return out, truncated
    return data, False


def flatten_batch(result: BatchResult) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for symbol, value in result.results.items():
        if isinstance(value, dict):
            rows.append({"symbol": symbol, **value})
        elif isinstance(value, list):
            rows.append({"symbol": symbol, "rows": value})
        else:
            rows.append({"symbol": symbol, "value": value})
    return rows


def batch_meta(result: BatchResult | None = None) -> dict[str, Any]:
    if result is None:
        return {}
    error_items = list(result.errors.items())
    return {
        "requests": result.requests,
        "requested": result.requested,
        "error_count": len(result.errors),
        "errors_truncated": len(result.errors) > MAX_ROWS,
        "errors": dict(error_items[:MAX_ROWS]),
        "error_details_truncated": len(result.error_details) > MAX_ROWS,
        "error_details": [
            {
                "key": item.key,
                "message": item.message,
                "code": item.code,
                "status": item.status,
                "retryable": item.retryable,
            }
            for item in result.error_details.values()
        ][:MAX_ROWS],
    }


def credential_values() -> dict[str, str]:
    """Read exact SDK keys without exposing values; file values fill env gaps."""
    path = Path(os.getenv("WMSHARE_CREDENTIALS", CREDENTIAL_PATH)).expanduser()
    values = {
        "WMSHARE_API_KEY": os.getenv("WMSHARE_API_KEY") or "",
        "WMSHARE_CLIENT_ID": os.getenv("WMSHARE_CLIENT_ID")
        or os.getenv("OPEN_PLATFORM_CLIENT_ID") or "",
        "WMSHARE_CLIENT_SECRET": os.getenv("WMSHARE_CLIENT_SECRET")
        or os.getenv("OPEN_PLATFORM_CLIENT_SECRET") or "",
        "WMSHARE_MARKET": os.getenv("WMSHARE_MARKET") or "",
    }
    # 与 Client.from_env 共用解析 + 权限告警，避免两套实现各自漂移。
    file_values = read_credentials_file(path)
    for key in values:
        if not values[key] and file_values.get(key):
            values[key] = file_values[key]
    return values


def credential_status() -> dict[str, bool | str]:
    values = credential_values()
    api_key = values["WMSHARE_API_KEY"]
    has_api_key = bool(api_key)
    cid = bool(values["WMSHARE_CLIENT_ID"])
    sec = bool(values["WMSHARE_CLIENT_SECRET"])
    pair = cid and sec
    mode = "api_key" if has_api_key else ("client_pair" if pair else "")
    market = values["WMSHARE_MARKET"] or DEFAULT_MARKET
    if market not in MARKETS:
        market = DEFAULT_MARKET
    path = Path(os.getenv("WMSHARE_CREDENTIALS", CREDENTIAL_PATH)).expanduser()
    return {
        "has_api_key": has_api_key,
        "has_client_id": cid,
        "has_client_secret": sec,
        "configured": has_api_key or pair,
        "credential_mode": mode,
        "api_key_hint": ("••••" + api_key[-4:]) if len(api_key) >= 4 else ("••••" if has_api_key else ""),
        "credential_path": str(path),
        "market": market,
    }


def catalog_stats() -> dict[str, Any]:
    return wmshare.load().stats()
