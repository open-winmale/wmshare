"""返回形态契约与兼容层。

职责：
  - ``CompatDataFrame``：2.0 的 DataFrame 返回值，同时兼容旧代码常用的行访问
    ``rows[0]`` / ``rows[-1]`` / ``rows[0]["field"]``；其余行为保持标准 pandas
    DataFrame。列表遍历/拼接/整体相等/直接 json.dumps 不做伪装，迁移到
    ``.to_dict("records")`` / ``.iloc`` / wire 序列化。
  - 行表/信封路径识别的公共名单（MCP/export/CLI 共享，避免各自写死）。
  - ``SURFACES`` 公开面路径级契约 + 共享信封构造器（``build``）：同一语义面的
    friendly 门面与生成层门面（``cli.indices.trend`` 等）走同一构造函数，
    返回形态由构造保证一致，不再各写一份重排逻辑。

本模块只依赖标准库与延迟导入的 pandas/numpy（pandas 是可选依赖）。
"""
from __future__ import annotations

import numbers
import os
import re
from dataclasses import dataclass
from typing import Any, Callable

# 公开信封/组合面里常见的“行表”键。消费层（MCP 截断、export 解包）共享此名单，
# 避免 data.rows / data.items / data.series 等只在一处被识别。
ROW_TABLE_KEYS: tuple[str, ...] = (
    "rows", "items", "events", "series", "points", "deals", "holdings",
    "positions", "members", "bars", "div", "blocks",
)


@dataclass(frozen=True)
class SurfaceContract:
    """公开面（friendly / composite / generated）的返回契约声明。"""

    kind: str                      # envelope | map | table | legacy
    row_paths: tuple[str, ...] = ()  # 以点分隔的行表路径（含嵌套）
    passthrough_non_map: bool = False
    # 信封构造器（envelope/map 可选）：raw wire 值 → 目标信封/MAP。同一语义面的
    # friendly 与生成层门面共用同一构造函数（单一来源），形态由构造保证一致。
    build: Callable[[Any], Any] | None = None


# ---------------------------------------------------------------------------
# 共享信封构造器（friendly 门面与生成层门面同源；纯值变换，不触 client）。
# 约定：非 MAP 输入 → 统一失败信封；行表先转 CompatDataFrame 再入信封
# （finalize_surface 声明路径上的二次转换对 DF 是无害跳过）。
# ---------------------------------------------------------------------------

def _mk_envelope(ok: bool, data: Any, as_of: str = "", **meta: Any) -> dict[str, Any]:
    """2.0 组合面统一信封（与 ``api._envelope`` 同一形状，契约层单一事实）。"""
    if not ok:
        return {"ok": False, "as_of": str(as_of or ""), "data": {}, "meta": meta}
    return {"ok": True, "as_of": str(as_of or ""), "data": data, "meta": meta}


def sort_rows_by_date(rows: Any, key: str = "date", *,
                      desc: bool = False) -> Any:
    """序列方向标准化（2.0）：按日期键稳定排序，缺省升序（旧→新）。

    上游 store 窗口/查询返回新→旧（cursor.ds 顺序），透传给用户是全局
    footgun；时间序列行表统一在此翻转。非行数组原样；``desc=True`` 供
    事件流（「最新在前」语义）。
    """
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        return sorted(rows, key=lambda r: str(r.get(key) or ""), reverse=desc)
    return rows


def build_income_rating(value: Any) -> Any:
    """收息排行 → 信封 ``{ok, as_of, data:{rows,...}, meta}``。

    friendly ``dividend.rating`` 与生成层 ``income.rating_rows`` 共用。
    COLD_CACHE（榜单 cron 未就绪）→ 显式 ``ok=False`` miss，绝不静默给空榜、
    也不现场重算全市场评分。
    """
    if not isinstance(value, dict):
        return _mk_envelope(False, {}, note="上游返回非 MAP")
    if value.get("error") == "COLD_CACHE":
        return _mk_envelope(False, {}, as_of=str(value.get("asof") or ""),
                            cache="miss", error="COLD_CACHE",
                            message=value.get("message"), note=value.get("note"))
    res = dict(value)
    if isinstance(res.get("rows"), list):
        res["rows"] = to_output_frame(res["rows"])
    return _mk_envelope(
        bool(res.get("ok")), res,
        as_of=str(res.get("asof") or ""),
        universe=res.get("universe"), after_filter=res.get("after_filter"),
        missing_slices=res.get("missing_slices"),
        floor_degraded=res.get("floor_degraded"),
        filters=res.get("filters"), note=res.get("note"))


def build_income_rating_all(value: Any) -> Any:
    """全量收息排行 → 原生 MAP（不套信封），``asof``→``as_of`` 归一。

    friendly ``dividend.rating_all`` 与生成层 ``income.rating_all`` 共用；
    行表 ``rows`` 由 finalize_surface 按声明路径转 CompatDataFrame。
    """
    if not isinstance(value, dict):
        return value
    res = dict(value)
    if "asof" in res:
        # canonical-only 别名政策（etf rank asof→as_of 同款，Changed 登记）：
        # 收息榜两姊妹面键制统一为蛇形 as_of。
        res["as_of"] = res.pop("asof")
    return res


def build_income_diagnose(value: Any) -> Any:
    """收息诊断 → 信封 ``{ok, as_of, data:{items,...}, meta}``。

    诊断为收息质量模型的计算快照、无单一数据截止日，信封 ``as_of`` 恒为
    空串（不填调用时刻冒充数据日）。
    """
    if not isinstance(value, dict):
        return _mk_envelope(False, {}, note="上游返回非 MAP")
    res = dict(value)
    if isinstance(res.get("items"), list):
        res["items"] = to_output_frame(res["items"])
    return _mk_envelope(
        bool(res.get("ok")), res,
        count=res.get("count"), include_history=res.get("include_history"),
        note=res.get("note"))


def build_income_calendar(value: Any) -> Any:
    """分红日历 → 信封 ``{ok, as_of, data:{events,stocks,...}, meta}``。

    ``as_of``=窗口内最新公告日（日历是「已披露预案/实施」事件集合，公告日
    即数据截止的真实锚）；events 空则诚实留空，不填调用时刻。
    """
    if not isinstance(value, dict):
        return _mk_envelope(False, {}, note="上游返回非 MAP")
    events = value.get("events") if isinstance(value.get("events"), list) else []
    anns = [str(e.get("announce_date") or "") for e in (events or [])
            if isinstance(e, dict) and e.get("announce_date")]
    res = dict(value)
    if isinstance(res.get("events"), list):
        res["events"] = to_output_frame(res["events"])
    return _mk_envelope(
        bool(res.get("ok")), res,
        as_of=max(anns) if anns else "",
        count=res.get("count"), schema=res.get("schema"), note=res.get("note"))


def build_income_decomp(value: Any) -> Any:
    """N 年持有收益拆解 → 信封 ``{ok, as_of, data:{items,...}, meta}``。

    ``as_of``=各票拆解窗口的最末日（收益拆解 K 线样本的真实截止）；全失败
    留空。
    """
    if not isinstance(value, dict):
        return _mk_envelope(False, {}, note="上游返回非 MAP")
    items = value.get("items") if isinstance(value.get("items"), list) else []
    ends = [str(i.get("end_date") or "") for i in (items or [])
            if isinstance(i, dict) and i.get("end_date")]
    res = dict(value)
    if isinstance(res.get("items"), list):
        res["items"] = to_output_frame(res["items"])
    return _mk_envelope(
        bool(res.get("ok")), res,
        as_of=max(ends) if ends else "",
        years=res.get("years"), count=res.get("count"),
        mode=res.get("mode"), truncated=res.get("truncated"),
        note=res.get("note"))


def build_index_valuation(value: Any) -> Any:
    """宽基估值时序 → 信封 ``{ok, as_of, data:{series,...}, meta}``。

    friendly ``index.valuation`` 与生成层 ``indices.valuation`` 共用；上游扁平
    ``{ok, series[]}``（series 新→旧），此处按 ``d`` 升序翻转、``as_of``=最新
    采样点日期（上游无 asof 键时由行推导）。
    """
    if not isinstance(value, dict):
        return _mk_envelope(False, {}, note="上游返回非 MAP")
    res = dict(value)
    ok = bool(res.get("ok", True))
    series = res.get("series")
    asof = str(res.get("asof") or "")
    if isinstance(series, list) and series and isinstance(series[0], dict):
        series = sort_rows_by_date(series, key="d")
        asof = str(series[-1].get("d") or asof)
    elif not isinstance(series, list):
        series = []
    if not ok:
        return _mk_envelope(False, {}, as_of=asof)
    # 信封内行表恒为 DataFrame（空序列也给空 DF，不再泄漏 list）
    res["series"] = to_output_frame(series)
    res["quality"] = index_quality(res)
    return _mk_envelope(True, res, as_of=asof)


_INDEX_COMPONENT_QUALITY = frozenset({
    "official", "fund_holdings_proxy", "unknown",
})
_INDEX_WEIGHT_QUALITY = frozenset({"official", "missing", "unknown"})
_INDEX_METRIC_COMPARABILITY = frozenset({
    "comparable", "relative_only", "unknown",
})


def index_quality(value: Any) -> dict[str, Any]:
    """规范化指数估值质量；缺失或非法值一律降为 unknown。

    质量事实由数据服务随原始结果提供。README/目录中的说明不能反推出运行值，
    SDK 也不按指数键维护第二份名单。该块只描述可比范围，不删除近似序列：
    相对历史分位仍可使用，绝对跨指数比较须看 metrics。
    """
    raw = value.get("quality") if isinstance(value, dict) else None
    raw = raw if isinstance(raw, dict) else {}

    def choice(key: str, allowed: frozenset[str], default: str) -> str:
        candidate = str(raw.get(key) or default).strip().lower()
        return candidate if candidate in allowed else default

    fx = raw.get("fx_normalized")
    metrics_raw = raw.get("metrics")
    metrics_raw = metrics_raw if isinstance(metrics_raw, dict) else {}
    metrics: dict[str, str] = {}
    for metric in ("pe", "pb"):
        candidate = str(metrics_raw.get(metric) or "unknown").strip().lower()
        metrics[metric] = (
            candidate if candidate in _INDEX_METRIC_COMPARABILITY else "unknown"
        )
    return {
        "components": choice(
            "components", _INDEX_COMPONENT_QUALITY, "unknown"),
        "weights": choice("weights", _INDEX_WEIGHT_QUALITY, "unknown"),
        "fx_normalized": fx if isinstance(fx, bool) else None,
        "metrics": metrics,
    }


def statement_amount_meta(market: str) -> dict[str, Any]:
    """认证三表的金额/时点机制说明；不推测未提供的原始币种或修订版本。"""
    return {
        "amount_basis": "normalized" if market == "hk" else "as_reported",
        "source_currency": None,
        "temporal_coverage": "current_snapshot",
        "pit_supported": False,
    }


def build_index_trend(value: Any, window: str = "") -> Any:
    """指数估值趋势 → 信封 ``{ok, as_of, data:{points,med,pct,...}, meta}``。

    friendly ``index.trend`` 与生成层 ``indices.trend`` 共用。raw ``base``/
    ``med`` 是点阵 ``list[list]``（服务端**新→旧**），此处重排为 date/pe/pb[/
    dy] 命名列行表并由 finalize 按声明路径转 CompatDataFrame（升序旧→新出口）。
    分位按窗口取档（3y→p3/5y→p5/10y→p10——服务端 ``p`` 恒为 5 年分位，直接
    读 ``p`` 会把 3 年窗口静默当 5 年用）；分位双缺时本地按 rank0/(n-1) 补算
    并标 ``pct_source="client"``，窗口盖不住显式 ``win_trunc``，绝不拿短窗口
    冒充长窗口。取档窗口以 ``window`` 入参（调用方请求，friendly 已校验归一）
    为准，缺省回退 raw 回显——线上服务端回显可能停在默认档（实测桩形
    ``window:"5y"`` 而请求 3y），按回显取档会把 3 年窗口静默当 5 年用。
    """
    if not isinstance(value, dict):
        # 预热缓存未命中：显式降级（ok=False + meta.cache="miss"），不静默给错值
        return _mk_envelope(False, {}, as_of="", cache="miss", pct_source="client")
    raw = value
    w = str(window or raw.get("window") or "5y").lower()
    if w not in ("3y", "5y", "10y"):
        w = "5y"
    base = raw.get("base") or []
    pts: list[dict[str, Any]] = []
    for p in base:
        if not isinstance(p, (list, tuple)) or len(p) < 3:
            continue
        row: dict[str, Any] = {"date": str(p[0])[:10], "pe": p[1], "pb": p[2]}
        # 2026-12-05 v2：第 4 列 dy（股息率TTM 小数；0 合法=成分当期无分红）。
        # v1 期缓存行无此列，len 守卫兼容（过渡期 dy 缺列→None）。
        if len(p) > 3:
            row["dy"] = p[3]
        pts.append(row)
    server_pct = raw.get("pct") or {}
    # 服务端 base 是「新→旧」：当前值就是 pts[0]。
    # 这里曾经写成 reversed(pts)，取到的是**最旧点**，把 2020 年的分位当今天用。
    last_pe = next((p["pe"] for p in pts
                    if isinstance(p.get("pe"), (int, float)) and p["pe"] > 0), None)
    last_pb = next((p["pb"] for p in pts
                    if isinstance(p.get("pb"), (int, float)) and p["pb"] > 0), None)
    # dy 当期值：与 pe/pb 不同，**不做 >0 过滤**——0（成分当期无分红）是合法读数，
    # None 才是缺失（v1 缓存缺列/断供）；最新点缺失与否用 dy_missing 区分。
    last_dy = next((p["dy"] for p in pts
                    if isinstance(p.get("dy"), (int, float))), None)

    def _pct(cur: float | None, vals: list[float]) -> float | None:
        """本地分位（服务端未部署 pct 时的兜底）：rank0/(n-1)，并列取中点。"""
        if cur is None or len(vals) < 60:
            return None
        ordered = sorted(vals)
        lo = sum(1 for v in ordered if v < cur)
        eq = sum(1 for v in ordered if v == cur)
        if eq <= 0 or len(ordered) < 2:
            return None
        return (lo + lo + eq - 1) / 2 / (len(ordered) - 1)

    def _cut(asof: str, years: int) -> str:
        """窗口下界：asof 回退 years 年（与前端 cutoffIso 同口径）。"""
        head = str(asof)[:4]
        if len(str(asof)) < 10 or not head.isdigit():
            return ""
        return f"{int(head) - years}{str(asof)[4:10]}"

    def _win(col: str, years: int) -> tuple[float | None, int, bool]:
        """按窗口取样本：返回 (最新点分位, 样本数, 是否因序列过短而截断)。

        序列盖不住窗口时返回 (None, n, True)——**不拿短窗口冒充长窗口**，
        与 XS 侧 ``indices.pct_window`` 的 trunc→nil 语义一致。
        """
        cur = last_pb if col == "pb" else last_pe
        cut = _cut(str(raw.get("asof") or ""), years)
        rows = [p for p in pts if p["date"] >= cut] if cut else list(pts)
        vals = [p[col] for p in rows
                if isinstance(p.get(col), (int, float)) and p[col] > 0]
        earliest = min((p["date"] for p in pts if p["date"]), default="")
        trunc = bool(cut) and earliest > cut
        return (None if trunc else _pct(cur, vals)), len(vals), trunc

    # 服务端的 ``pct.<col>.p`` **恒为 5 年分位**（pct_bundle 里 "p": w5["p"]），
    # 与入参 window 无关。直接读 p 会让 trend(k, "3y") 静默返回 5 年分位
    # （实测 hs300：p=0.7671 而 p3=0.6119，差 15.5 个百分点）。因此按窗口取档：
    # 3y→p3、5y→p5、10y→p10。
    _field = {"3y": "p3", "5y": "p5", "10y": "p10"}
    _trunc = {"10y": "trunc10"}

    def _pick(col: str) -> float | None:
        """按 window 取该档分位；该档截断或缺失时返回 None。"""
        node = server_pct.get(col)
        if not isinstance(node, dict):
            return None
        if node.get(_trunc.get(w, "")):
            return None
        val = node.get(_field[w])
        return val if isinstance(val, (int, float)) else None

    pe_pct = _pick("pe")
    pb_pct = _pick("pb")
    # 实际生效窗口：拿到分位才等于入参 window（截断时为 None）
    eff_win = w if (pe_pct is not None or pb_pct is not None) else None
    # 分位为 None 的两种原因必须可区分，否则调用方无法判断「窗口不够」还是
    # 「该主体当前无 PE」：整体法下行业近期整体亏损时 ΣNPTS_TTM ≤ 0，价格侧指标
    # 返回 nil（实测 industry.S11 最新 PE=None 但 PB 有值），此时无 PE 分位是正常
    # 结果，不是数据缺失。注意判断的是**最新点** pts[0]，而 last_pe 取的是「最近的
    # 正值点」（供本地分位兜底用），二者不能混用。
    head = pts[0] if pts else {}
    pe_missing = not (isinstance(head.get("pe"), (int, float)) and head["pe"] > 0)
    pb_missing = not (isinstance(head.get("pb"), (int, float)) and head["pb"] > 0)
    # dy 最新点缺失判定：0 是合法值不算缺失；None（v1 缺列/断供）才算。
    dy_missing = not isinstance(head.get("dy"), (int, float))
    source = "server"
    win_n = int(raw.get("win_n") or 0)
    win_trunc = bool(raw.get("win_trunc", False))
    if pe_pct is None and pb_pct is None:
        # 旧服务端没有 pct/窗口：本地按同一口径补算，并如实标记截断
        years = int(w[:-1]) if w[:-1].isdigit() else 5
        pe_pct, pe_n, pe_trunc = _win("pe", years)
        pb_pct, pb_n, pb_trunc = _win("pb", years)
        win_n, win_trunc, source = max(pe_n, pb_n), (pe_trunc or pb_trunc), "client"
        eff_win = None if win_trunc else w
    # 2.0 契约：points/med 统一升序（旧→新）输出——服务端 base 是新→旧
    # （cursor.ds 顺序），1.x 直接透传是全局方向 footgun。分位计算内部仍按
    # 降序进行（head=pts[0] 是最新点），只在出口翻转，两套语义不再混淆。
    pts_asc = list(reversed(pts))
    med = raw.get("med") or []
    if isinstance(med, list) and med and isinstance(med[0], (list, tuple)):
        med = list(reversed(med))
        med_rows = [{"date": str(m[0])[:10], "pe_med": m[1]}
                    for m in med if isinstance(m, (list, tuple)) and len(m) >= 2]
    elif isinstance(med, list):
        med_rows = med
    else:
        med_rows = med
    # dy 分位只走服务端路径（pct.dy，0 值参与是服务端 min_v=-1e-9 语义）；
    # 本地兜底路径（source=client，旧服务端无 pct）不给 dy_pct——诚实 None，
    # 避免客户端再实现一套「0 参与」分位口径造成双源漂移。
    dy_pct = _pick("dy")
    _data: dict[str, Any] = {"ok": bool(raw.get("ok", False)),
                             "key": str(raw.get("key") or ""),
                             "density": str(raw.get("density") or "weekly"),
                             "n": len(pts), "points": pts_asc,
                             "pe_pct": pe_pct, "pb_pct": pb_pct, "dy_pct": dy_pct,
                             # ``window`` is the caller's normalized request.  Live
                             # caches can echo an older default window; expose that
                             # raw value only as a diagnostic instead of letting it
                             # contradict the p3/p5/p10 actually selected below.
                             "requested_window": w,
                             "effective_window": eff_win,
                             "service_window": str(raw.get("window") or "") or None,
                             "pe_pct_window": eff_win,
                             "pe_missing": pe_missing, "pb_missing": pb_missing,
                             "dy_missing": dy_missing,
                             "dy": last_dy,
                             "med": med_rows,
                             "pct": server_pct,
                             "window": w,
                             "quality": index_quality(raw),
                             "win_start": str(raw.get("win_start") or ""),
                             "win_n": win_n,
                             "win_trunc": win_trunc}
    _cv = raw.get("cache_v")
    if isinstance(_cv, int):
        # 缓存版本（2=v2 含 dy 腿；1=v2 未预热回退 v1 旧缓存，dy 系列为空）。
        # 服务端 2026-12-05 起提供；旧服务端缺省不出现。
        _data["cache_v"] = _cv
    return _mk_envelope(
        bool(raw.get("ok", True)),
        _data,
        as_of=str(raw.get("asof") or ""),
        pct_source=source, dv_has_history=bool(raw.get("dv_has_history", False)))


# 已知路径级契约：friendly / composite / generated 公开面全量登记——同一语义面
# 两条入口共用同一 build（单一来源）；table/legacy 是如实声明（不改运行时形状）。
# 后续新面必须在此登记：tests/test_contract_closure 反查四生成 namespace 全覆盖，
# test_return_shape_contract 反查 friendly 信封/组合面（见各测试 docstring）。
SURFACES: dict[str, SurfaceContract] = {
    # ---- 收息（friendly dividend.* 与生成层 income.* 同源同形）----
    "dividend.rating": SurfaceContract("envelope", ("data.rows",), build=build_income_rating),
    "income.rating_rows": SurfaceContract("envelope", ("data.rows",), build=build_income_rating),
    "dividend.rating_all": SurfaceContract("map", ("rows",), build=build_income_rating_all),
    "income.rating_all": SurfaceContract("map", ("rows",), build=build_income_rating_all),
    "dividend.calendar": SurfaceContract("envelope", ("data.events",), build=build_income_calendar),
    "income.calendar_events": SurfaceContract("envelope", ("data.events",), build=build_income_calendar),
    "dividend.diagnose": SurfaceContract("envelope", ("data.items",), build=build_income_diagnose),
    "income.diagnose": SurfaceContract("envelope", ("data.items",), build=build_income_diagnose),
    "dividend.decomp": SurfaceContract("envelope", ("data.items",), build=build_income_decomp),
    "income.decomp": SurfaceContract("envelope", ("data.items",), build=build_income_decomp),
    # 单票拆解原生 MAP（friendly dividend.decomp_one 同为直通，不套信封）
    "income.decomp_one": SurfaceContract("legacy"),
    "income.gate": SurfaceContract("map"),
    "income.score": SurfaceContract("map"),
    "income.score_explain": SurfaceContract("map"),
    "income.floor_explain": SurfaceContract("map"),
    "income.dividend_score": SurfaceContract("legacy"),   # float 标量
    "income.grade_of": SurfaceContract("legacy"),         # string 档位
    "income.diag_fields": SurfaceContract("table"),       # ARR·字段名（1 列 DF 现状）
    # ---- 指数（friendly index.* 与生成层 indices.* 同源同形）----
    "index.members_history": SurfaceContract("envelope", ("data",)),
    "indices.members_daily": SurfaceContract("envelope", ("data",)),
    "index.valuation": SurfaceContract("envelope", ("data.series",), build=build_index_valuation),
    "indices.valuation": SurfaceContract("envelope", ("data.series",), build=build_index_valuation),
    "index.trend": SurfaceContract("envelope", ("data.points", "data.med"), build=build_index_trend),
    "indices.trend": SurfaceContract("envelope", ("data.points", "data.med"), build=build_index_trend),
    "indices.keys": SurfaceContract("table"),             # ARR·指数键（1 列 DF 现状）
    "indices.members": SurfaceContract("table"),
    "indices.weights": SurfaceContract("table"),
    "indices.universe_keys": SurfaceContract("map"),
    # ---- ETF / 宏观 / 估值 / 板块 / 大宗（2.0 信封组合面）----
    "etf.card": SurfaceContract("envelope", ("data.div", "data.portfolio.holdings")),
    "etf.nav": SurfaceContract("envelope", ("data.series",)),
    "etf.share": SurfaceContract("envelope", ("data.series",)),
    "etf.div": SurfaceContract("envelope", ("data.rows",)),
    "etf.portfolio": SurfaceContract("envelope", ("data.holdings",)),
    "etf.profile": SurfaceContract("envelope"),
    "etf.premium": SurfaceContract("envelope", ("data.series",)),
    "etf.asset": SurfaceContract("envelope", ("data.series",)),
    "etf.rank": SurfaceContract("envelope"),
    "macro.query": SurfaceContract("envelope", ("data.series",)),
    "valuation.daily_basic": SurfaceContract("envelope", ("data",)),
    "valuation.daily_basic_multi": SurfaceContract("envelope", ("data",)),
    "valuation.daily_basic_coverage": SurfaceContract("envelope"),
    "valuation.hist_stats": SurfaceContract("envelope", ("data.series",)),
    # 4.61 批4 段三：EV 股权桥快照（扁平 MAP，无行表路径——与 bonus.snapshot 同形）
    "valuation.ev_bridge": SurfaceContract("map"),
    "board.highlow": SurfaceContract("envelope", ("data.rows",)),
    "workout.board": SurfaceContract("envelope", ("data.deals",)),
    # ---- 分红提取（bonus.*：行表已由 _out 转 DF；标量/布尔/表达式如实 legacy）----
    "bonus.query_list": SurfaceContract("table"),
    "bonus.query_valid": SurfaceContract("table"),
    "bonus.query_last": SurfaceContract("map"),
    "bonus.query_at_sas": SurfaceContract("map"),
    "bonus.snapshot": SurfaceContract("map"),
    "bonus.snapshot_yield_ttm": SurfaceContract("legacy"),   # float
    "bonus.snapshot_payout_ttm": SurfaceContract("legacy"),  # float
    "bonus.dps_rpt": SurfaceContract("legacy"),              # float
    "bonus.dps_rpt_asof": SurfaceContract("legacy"),         # float
    "bonus.query_dps_window": SurfaceContract("legacy"),     # float
    "bonus.query_total_window": SurfaceContract("legacy"),   # float
    "bonus.query_count_window": SurfaceContract("legacy"),   # int
    "bonus.index_field_load": SurfaceContract("map"),
    "bonus.index_field_load_analysis": SurfaceContract("map"),
    "bonus.index_fields_basic": SurfaceContract("table"),    # ARR·字段名
    "bonus.index_fields_analysis": SurfaceContract("table"), # ARR·字段名
    "bonus.index_yield_bin_expr": SurfaceContract("legacy"), # where 表达式串
    # ---- 报表提取（rptdom.*：行表/单票 MAP 如实登记）----
    "rptdom.statement": SurfaceContract("table"),
    "rptdom.statement_compare": SurfaceContract("table"),
    "rptdom.statement_tree": SurfaceContract("table"),
    "rptdom.statement_years": SurfaceContract("table"),      # ARR·年份（1 列 DF 现状）
    "rptdom.statement_periods": SurfaceContract("table"),    # ARR·期档串（1 列 DF 现状）
    "rptdom.ops_index": SurfaceContract("table"),
    "rptdom.ops": SurfaceContract("map", ("rows",)),
    "rptdom.coverage": SurfaceContract("map", ("domains",)),
    "rptdom.statement_audit": SurfaceContract("map"),
    "rptdom.note_index": SurfaceContract("map"),
    "rptdom.notes_for": SurfaceContract("map"),
    "rptdom.note_stmt_values": SurfaceContract("map"),
    # ---- 退出保留（§3.5 遗留直通语义，COMPATIBILITY 登记）----
    "screener.query": SurfaceContract("legacy", passthrough_non_map=True),
}

# bonus 布尔筛选 / where 表达式族（单票布尔判定与引擎表达式，均非行表/信封）：
# 机械展开登记，kind=legacy（不改型）；新成员加入时同步本表与 catalog。
for _screen in ("screen_active", "screen_has_dividend", "screen_high_yield",
                "screen_ample_payout", "screen_danger_payout", "screen_quality",
                "screen_stable_yield", "screen_improving_yield", "screen_trend_ok",
                "screen_declining_yield", "screen_undervalued_yield"):
    SURFACES[f"bonus.{_screen}"] = SurfaceContract("legacy")
for _where in ("index_where_active", "index_where_no_dividend",
               "index_where_has_dividend", "index_where_high_yield",
               "index_where_high_yield_5", "index_where_ample_payout",
               "index_where_danger_payout", "index_where_quality",
               "index_where_stable", "index_where_improving",
               "index_where_declining", "index_where_trend_up",
               "index_where_undervalued"):
    SURFACES[f"bonus.{_where}"] = SurfaceContract("legacy")


def surface_contract(surface: str) -> SurfaceContract | None:
    return SURFACES.get(surface)


def empty_failure(as_of: str = "", **meta: Any) -> dict[str, Any]:
    """统一失败信封：``ok=False, data={}``；保留调用方给定 meta。"""
    return {"ok": False, "as_of": str(as_of or ""), "data": {}, "meta": dict(meta)}


def _get_path(obj: Any, path: str) -> tuple[bool, Any]:
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False, None
        cur = cur[part]
    return True, cur


def _set_path(obj: Any, path: str, value: Any) -> None:
    parts = path.split(".")
    cur = obj
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            return
        cur = nxt
    cur[parts[-1]] = value


def finalize_surface(surface: str, value: Any, *, raw: bool = False,
                     **build_kwargs: Any) -> Any:
    """按公开面契约做路径级收口（不改变 legacy 面的既有类型）。

    - ``build``：登记了共享构造器的面先构造（friendly 与生成层入口同源），
      再走下方通用归一；``build_kwargs`` 转发给构造器（如 trend 的调用方
      请求窗口——服务端回显可能停在默认档，取档必须以请求为准）。
    - ``envelope``：非 dict → 失败信封；``ok=False`` → ``data={}``；
      声明的行表路径上 list → CompatDataFrame（空 list → 空 DF）。
    - ``map``：只转换声明路径上的行表。
    - ``legacy``/未登记：原样返回（由契约测试单独锁定类型，不改运行时形状）。
    """
    if raw:
        return value
    contract = surface_contract(surface)
    if contract is None or contract.kind not in ("envelope", "map"):
        return value
    if contract.build is not None:
        value = contract.build(value, **build_kwargs)
    if contract.kind == "envelope":
        if not isinstance(value, dict):
            if contract.passthrough_non_map:
                return value
            return empty_failure(note="上游返回非 MAP")
        if value.get("ok") is False:
            out = dict(value)
            out["data"] = {}
            out.setdefault("as_of", "")
            if not isinstance(out.get("meta"), dict):
                out["meta"] = {}
            return out
    for path in contract.row_paths:
        found, current = _get_path(value, path)
        if not found:
            continue
        if isinstance(current, list):
            _set_path(value, path, to_output_frame(current))
        elif current is None:
            # 空行表也给出空 DataFrame（声明为行表的路径）
            _set_path(value, path, to_output_frame([]))
    return value

_COMPAT_FRAME_CLS: Any = None


def _compat_frame_cls() -> Any:
    global _COMPAT_FRAME_CLS
    if _COMPAT_FRAME_CLS is not None:
        return _COMPAT_FRAME_CLS
    try:
        import pandas as pd
    except ImportError as e:  # pragma: no cover - 环境缺 pandas
        from wmshare.errors import UsageError
        raise UsageError(
            "DataFrame 返回需要 pandas：pip install pandas", code="pandas") from e

    class CompatDataFrame(pd.DataFrame):
        """兼容旧 ``rows[0]`` 行访问的 pandas DataFrame 子类（内部实现）。

        整数键且不是真实列名时返回该行 ``dict``；列名存在时遵循 pandas 原生
        语义。``_constructor`` 保持子类，pandas 切片/运算后兼容性不丢失。
        """

        @property
        def _constructor(self):  # noqa: N802 - pandas 约定
            return CompatDataFrame

        def __getitem__(self, key: Any) -> Any:
            if (isinstance(key, numbers.Integral)
                    and not isinstance(key, bool)
                    and key not in self.columns):
                return self.iloc[int(key)].to_dict()
            return super().__getitem__(key)

    _COMPAT_FRAME_CLS = CompatDataFrame
    return CompatDataFrame


def dataframe_from_records(result: Any) -> Any:
    """行数组/dict → ``CompatDataFrame``；其它类型抛 ``UsageError(code="dataframe")``。"""
    from wmshare.errors import UsageError

    cls = _compat_frame_cls()
    if isinstance(result, list):
        return cls(result)
    if isinstance(result, dict):
        return cls([result])
    raise UsageError(
        f"结果类型 {type(result).__name__} 无法转 DataFrame", code="dataframe")


# ---------------------------------------------------------------------------
# 时效判定（2026-12-26 A2）：MCP 信封与门面 attrs 共用的唯一实现。
#
# 下沉缘由：``mcp/core.py`` 的 ``_extract_as_of``/``_provenance`` 是此前唯一
# 的时效判定实现，门面侧看不到时效（用户拿到停更三月的行情无从判断）。A2 要求
# 「复用既有语义、不新建第二套 stale 定义」——故把判定下沉本模块，MCP 改为
# re-export，门面 attrs 走同一函数。判定口径（三态 + 7 天窗）与 MCP 完全一致。
# ---------------------------------------------------------------------------
STALE_AFTER_DAYS = 7
#: 截止日候选键（信封标量键）。**不含裸 ``date``**：升序序列首行是最旧点，
#: 拿它当截止日会把整条序列误标 stale（AGENTS.md 防坑 3；MCP 守护用例
#: ``test_data_freshness_ignores_plain_date_column_on_series`` 锁此语义）。
_AS_OF_KEYS = ("as_of", "asof", "data_as_of", "updated_at", "kline_date", "trading_day")
#: 门面行表的**最新**日期列（取末行，与上面取首行的信封语义互补）。
_ROW_DATE_KEYS = ("trade_date", "date")
_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")


def stale_after_days() -> int:
    """时效窗口天数（默认 7；``WMSHARE_MCP_STALE_DAYS`` 可覆盖，与 MCP 同源）。"""
    raw = os.getenv("WMSHARE_MCP_STALE_DAYS", "").strip()
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    return STALE_AFTER_DAYS


def extract_as_of(data: Any, depth: int = 0) -> str:
    """从结果中取数据截止日（ISO 前缀），取不到返回空串。

    门面/服务端各处命名不一（as_of/asof/updated_at/kline_date/trading_day），
    统一在此收口。递归下钻 dict 的 data/rows/result 容器与行数组首行，深度限 4
    防止异常结构造成长递归；命中任一约定键即返回，不猜非日期字段。

    **只认信封显式截止键，不认行表裸日期列**——升序行表首行是最旧点
    （防坑 3）。行表最新日期走 :func:`extract_row_latest_date`。
    """
    if depth > 4:
        return ""
    if isinstance(data, dict):
        for key in _AS_OF_KEYS:
            value = data.get(key)
            if isinstance(value, str) and _ISO_DATE.match(value):
                return value[:10]
        for key in ("data", "rows", "result"):
            if key in data:
                found = extract_as_of(data[key], depth + 1)
                if found:
                    return found
        return ""
    if isinstance(data, (list, tuple)) and data:
        return extract_as_of(data[0], depth + 1)
    return ""


def extract_row_latest_date(rows: Any) -> str:
    """行表（升序）的**最新**日期：取末行的 ``trade_date``/``date``。

    与 :func:`extract_as_of` 互补——信封给的是显式截止键（可能本身就是最新），
    裸行表只能靠末行（门面保证 date 升序，见 AGENTS 合同）。倒序扫 3 行容错
    尾部缺日期列的行，不猜非日期字段。
    """
    if not isinstance(rows, list) or not rows:
        return ""
    for row in reversed(rows[-3:]):
        if not isinstance(row, dict):
            continue
        for key in _ROW_DATE_KEYS:
            value = row.get(key)
            if isinstance(value, str) and _ISO_DATE.match(value):
                return value[:10]
    return ""


def freshness_of(data: Any, *, today: Any = None) -> dict[str, Any]:
    """数据时效三态（纯增量字典；无截止日/非法日期时只给 unknown 档）。

    返回键：``data_freshness``（live/stale/unknown）、``data_as_of``、
    ``data_age_days``、``freshness_window_days``。布局与 MCP ``_provenance``
    的时效部分逐键同名——同一票在 MCP 信封与门面 attrs 判定一致（A2 验收）。

    截止日来源：信封显式键优先，行表（list）回落末行日期列（升序合同）。
    """
    from datetime import date as _date

    as_of = extract_as_of(data) or extract_row_latest_date(data)
    if not as_of:
        return {"data_freshness": "unknown"}
    matched = _ISO_DATE.match(as_of)
    assert matched is not None
    today_d = today or _date.today()
    try:
        age_days = (today_d - _date(*(int(g) for g in matched.groups()))).days
    except ValueError:  # 非法日期（如 2026-13-40）不伪造新鲜度
        return {"data_freshness": "unknown"}
    limit = stale_after_days()
    return {
        "data_freshness": "stale" if age_days > limit else "live",
        "data_as_of": as_of,
        "data_age_days": max(0, age_days),
        "freshness_window_days": limit,
    }


def annotate_frame_freshness(frame: Any, data: Any) -> None:
    """给门面 DataFrame 的 attrs 写时效键（A2，additive、不改行表）。

    ``unknown`` 档不写任何键——「取不到截止日」不该冒充一个判定结论
    （与 MCP 的 unknown 语义一致，但门面侧宁缺勿假）。
    """
    if frame is None or getattr(frame, "attrs", None) is None:
        return
    info = freshness_of(data)
    if info.get("data_freshness") != "live" and info.get("data_freshness") != "stale":
        return
    frame.attrs["data_as_of"] = info["data_as_of"]
    frame.attrs["stale_days"] = info["data_age_days"]
    frame.attrs["stale"] = info["data_freshness"] == "stale"


# ---------------------------------------------------------------------------
# 空表原因档位（2026-12-26 A3）。**只输出客户端能自证的档位**：
#
#   no_data         —— 默认档。空表且无其他信号（保留 4.27.0 原义，不改名）
#   not_applicable  —— 非支持市场/该面不覆盖本市场（与门面 market_note 同源）
#   stale           —— 有数据截止日但已超时效窗（空表通常无 as_of，故少见）
#   fetch_error     —— 调用层已捕获的上游失败（由门面在 except 分支显式标记）
#
# **不输出** ``not_disclosed``（该披露确实没有）与 ``zero``（业务真为零）——
# 这两档需要上游/服务端信号才能准确判定，客户端猜就是伪造归因
# （FIELD_CONVENTIONS §6.1：启发式不得当硬事实）。待上游给出信号后按
# COMPATIBILITY §4 追加取值，属 additive 扩张，不破坏既有消费方。
# ---------------------------------------------------------------------------
EMPTY_REASONS: tuple[str, ...] = ("no_data", "not_applicable", "stale", "fetch_error")


def empty_reason_for(*, as_of: Any = None, not_applicable: bool = False,
                      fetch_error: bool = False) -> str:
    """空表原因判定（优先级：fetch_error > not_applicable > stale > no_data）。"""
    if fetch_error:
        return "fetch_error"
    if not_applicable:
        return "not_applicable"
    if as_of:
        info = freshness_of({"as_of": str(as_of)})
        if info.get("data_freshness") == "stale":
            return "stale"
    return "no_data"


def to_output_frame(value: Any) -> Any:
    """2.0 门面返回形态收口：行数组默认转兼容 DataFrame，其余原样。

    与 ``wmshare.client.to_output_frame`` 同一语义；该函数保留作既有导入面。
    A2 起附带时效标注（``data_as_of``/``stale_days``/``stale``，additive）。
    """
    if isinstance(value, list):
        frame = dataframe_from_records(value)
        if value == [] and frame.attrs is not None:
            frame.attrs["empty_reason"] = "no_data"
        else:
            annotate_frame_freshness(frame, value)
        return frame
    return value
