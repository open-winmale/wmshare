"""返回形态契约门禁：信封内行表统一 DataFrame + 路径类型断言 + 完整性扫描。

规则见 docs/INTERFACE_SPEC.md §2.3：
  - 统一信封顶层恒为 {ok, as_of, data, meta}；
  - 信封内行表/长表字段（data / data.rows / data.series / data.points /
    data.deals / data.events / data.items / data.holdings …）恒为 DataFrame；
  - 结构化嵌套子对象（score / monthly / yearly / quotes 映射）保持 dict/list。
"""
from __future__ import annotations

import copy
import inspect

import pandas as pd
import pytest

from wmshare.api import COMPOSITE_METHODS, FRIENDLY_INDEX, FRIENDLY_NAMESPACES
from wmshare.catalog import load
from wmshare.client import Client
from wmshare.errors import LimitError, UsageError


class FakeSession:
    def __init__(self, result=None):
        self.calls = []
        self.eval_result = {"ok": True} if result is None else result

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": copy.deepcopy(json)})
        outer = self

        class R:
            status_code = 200
            text = "{}"

            def raise_for_status(self):
                pass

            def json(self):
                if url.endswith("/v1/oauth/token"):
                    return {"data": {"access_token": "tok", "expires_in": 3600}}
                return {"success": True,
                        "data": {"result": copy.deepcopy(outer.eval_result)}}

        return R()


def _client(result=None):
    return Client(base_url="https://t.example", client_id="i", client_secret="s",
                  catalog=load(), session=FakeSession(result))


def _assert_envelope(env):
    assert isinstance(env, dict)
    assert {"ok", "as_of", "data", "meta"} <= set(env)
    assert isinstance(env["ok"], bool)
    assert isinstance(env["as_of"], str)
    assert isinstance(env["meta"], dict)


# ---------------------------------------------------------------- dividend
def test_dividend_row_tables_are_dataframes():
    c = _client({"ok": True, "asof": "2026-01-05",
                 "rows": [{"symbol": "600519", "score": {"total": 80}}]})
    env = c.dividend.rating()
    _assert_envelope(env)
    assert isinstance(env["data"]["rows"], pd.DataFrame)
    assert env["data"]["rows"].iloc[0]["symbol"] == "600519"
    assert isinstance(env["data"]["rows"].iloc[0]["score"], dict)

    all_env = c.dividend.rating_all()
    assert isinstance(all_env["rows"], pd.DataFrame)
    assert all_env["as_of"] == "2026-01-05"

    c = _client({"ok": True, "count": 1,
                 "items": [{"symbol": "600519", "score": {"total": 80},
                            "floor_explain": {}, "rank": {}}]})
    env = c.dividend.diagnose(["600519"])
    _assert_envelope(env)
    assert isinstance(env["data"]["items"], pd.DataFrame)

    c = _client({"ok": True, "count": 1,
                 "events": [{"announce_date": "2026-01-02", "symbol": "600519"}],
                 "stocks": {"600519": {"name": "贵州茅台"}}})
    env = c.dividend.calendar()
    _assert_envelope(env)
    assert isinstance(env["data"]["events"], pd.DataFrame)
    assert isinstance(env["data"]["stocks"], dict)

    c = _client({"ok": True, "count": 1, "years": 10, "mode": "single",
                 "items": [{"symbol": "600519", "end_date": "2026-01-02",
                            "monthly": [{"m": "2025-12", "ret": 0.01}],
                            "yearly": []}]})
    env = c.dividend.decomp(["600519"])
    _assert_envelope(env)
    assert isinstance(env["data"]["items"], pd.DataFrame)
    assert isinstance(env["data"]["items"].iloc[0]["monthly"], list)


def test_dividend_non_map_upstream_returns_failure_envelope():
    c = _client(["not", "a", "map"])
    for env in (c.dividend.rating(), c.dividend.calendar(),
                c.dividend.diagnose(["600519"]), c.dividend.decomp(["600519"])):
        _assert_envelope(env)
        assert env["ok"] is False and env["data"] == {}


# ---------------------------------------------------------------- etf
def test_etf_inner_rows_are_dataframes():
    c = _client({"ok": True, "view": "div", "n": 1,
                 "rows": [{"ex_date": "2026-01-02", "amount": 0.05}]})
    env = c.etf.div("510300")
    _assert_envelope(env)
    assert isinstance(env["data"]["rows"], pd.DataFrame)

    c = _client({"ok": True, "view": "portfolio", "date": "2026-09-30",
                 "holdings": [{"code": "600519", "ratio": 3.66}]})
    env = c.etf.portfolio("510300")
    assert isinstance(env["data"]["holdings"], pd.DataFrame)
    assert env["data"]["holdings"].iloc[0]["ratio"] == pytest.approx(0.0366)

    c = _client({"ok": True, "view": "card",
                 "quote": {"close": 3.87, "percent": 1.0},
                 "div": [{"ex_date": "2026-01-02", "amount": 0.05}],
                 "portfolio": {"holdings": [{"code": "600519"}]},
                 "freshness": {"nav_date": "20260102"}})
    env = c.etf.card("510300")
    assert isinstance(env["data"]["div"], pd.DataFrame)
    assert isinstance(env["data"]["portfolio"]["holdings"], pd.DataFrame)
    assert isinstance(env["data"]["quote"], dict)


# ---------------------------------------------------------------- index / macro / workout
def test_index_and_macro_series_always_dataframe():
    c = _client({"series": [], "current": {}})
    env = c.index.valuation("index.hs300")
    assert isinstance(env["data"]["series"], pd.DataFrame)

    c = _client({"ok": True, "asof": "2026-01-02",
                 "base": [["2026-01-02", 10.0, 1.0], ["2026-01-01", 9.0, 1.0]],
                 "med": [["2026-01-02", 10.0]], "pct": {}})
    env = c.index.trend("index.hs300")
    assert env["ok"] is True
    assert isinstance(env["data"]["points"], pd.DataFrame)
    assert isinstance(env["data"]["med"], pd.DataFrame)
    assert list(env["data"]["points"]["date"]) == ["2026-01-01", "2026-01-02"]

    c = _client({"frequency": "month", "periods": 0, "latest": None, "series": []})
    env = c.macro.query("$CPI")
    assert isinstance(env["data"]["series"], pd.DataFrame)

    c = _client({"as_of": "2026-11-17", "deals": [{"deal": "a"}],
                 "quotes": {"600001": 9.9}})
    env = c.workout.board()
    assert isinstance(env["data"]["deals"], pd.DataFrame)
    assert isinstance(env["data"]["quotes"], dict)


def test_macro_query_truncated_distinguishes_cap_from_short_coverage():
    """截断有两类，meta 必须区分（2026-12-31 期数上限分级配套）。

    旧判据只有 periods<n：当 n 恰等于上限时 periods==n，「被上限截断」不可见
    ——$CCTD_SPOT 请求 48 期拿 48 天（库内实有 1834 期）就是这么被藏住的。
    服务端起回传 requested/cap 后，两类截断给不同 note。
    """
    rows = [{"sas": f"600519:2026:M0{i}", "annual": 2026, "sampling": f"M0{i}",
             "value": 100.0 + i} for i in (1, 2, 3)]

    # ① 请求超服务端上限 → 标注 cap 与真实上限
    #    预检线（client._FACADE_LIMIT_RAISE）已抬到 2000，2500 会在客户端被拦；
    #    这里用 1500（> 服务端 1000 cap、< 预检线 3000）验证服务端截断语义能穿过。
    c = _client({"frequency": "day", "periods": 1000, "latest": rows[-1],
                 "series": rows, "requested": 1500, "cap": 1000})
    env = c.macro.query("$CCTD_SPOT", n=1500)
    assert env["meta"].get("truncated") is True
    assert env["meta"].get("cap") == 1000
    assert "上限" in env["meta"].get("note", "")

    # ①b 超预检线（>2000）仍被客户端拦：保险丝没被拆掉
    c = _client({"frequency": "day", "periods": 2000, "latest": rows[-1],
                 "series": rows, "requested": 9000, "cap": 3000})
    with pytest.raises(LimitError):
        c.macro.query("$CCTD_SPOT", n=9000)

    # ② 请求未超上限但数据不足 → 标注覆盖期数
    c = _client({"frequency": "month", "periods": 3, "latest": rows[-1],
                 "series": rows, "requested": 24, "cap": 600})
    env = c.macro.query("$CPI", n=24)
    assert env["meta"].get("truncated") is True
    assert "数据覆盖仅 3 期" in env["meta"].get("note", "")

    # ③ 请求量与数据量都够 → 不标 truncated（旧实现此处恒为空，正例回归）
    c = _client({"frequency": "month", "periods": 3, "latest": rows[-1],
                 "series": rows, "requested": 3, "cap": 600})
    env = c.macro.query("$CPI", n=3)
    assert not env["meta"].get("truncated")


def test_macro_query_note_states_real_periods_when_cap_and_coverage_both_bind():
    """两类截断可同时发生：note 必须给出**实际返回期数**，不能只说「按上限」。

    2026-12-31 生产实证：`$CPI` n=700（月频帽 600、库内仅 213 期）实际返回 213 期，
    而 note 声称「已按上限返回」——上限是 600 不是 213，用户会按 600 规划下游。
    根因：旧实现 `if over_cap: ... elif short: ...` 一命中就短路，覆盖量被 cap 分支吞掉。
    """
    rows = [{"sas": f"600519:2026:M{i:02d}", "annual": 2026,
             "sampling": f"M{i:02d}", "value": 100.0 + i} for i in range(1, 4)]
    c = _client({"frequency": "month", "periods": 213, "latest": rows[-1],
                 "series": rows, "requested": 700, "cap": 600})
    env = c.macro.query("$CPI", n=700)
    note = env["meta"].get("note", "")
    assert env["meta"].get("truncated") is True
    assert env["meta"].get("cap") == 600
    assert "213" in note, f"note 必须给出实际返回期数：{note!r}"
    assert "600" in note, f"note 必须给出上限：{note!r}"
    assert "仅覆盖" in note, f"两类截断同时成立时都要说明：{note!r}"


def test_macro_query_note_states_real_periods_when_cap_alone_binds():
    """只超上限（库内够）时 note 也要给实际期数，别让用户去数 data.periods。

    用 n=1500 / cap=1000：n 必须 ≤ 客户端预检线 3000，否则先被 LimitError 拦下，
    测不到 note 分支。
    """
    rows = [{"sas": "600519:2026:M01", "annual": 2026,
             "sampling": "M01", "value": 1.0}]
    c = _client({"frequency": "day", "periods": 1000, "latest": rows[-1],
                 "series": rows, "requested": 1500, "cap": 1000})
    env = c.macro.query("$CCTD_SPOT", n=1500)
    note = env["meta"].get("note", "")
    assert env["meta"].get("truncated") is True
    assert "1000" in note, note
    assert "返回 1000 期" in note, f"应给出实际返回期数：{note!r}"


def test_facade_limit_raise_does_not_override_tighter_user_max_limit():
    """门面抬升线只在 max_limit 处于缺省 500 时生效，不得作废用户显式收紧。

    2026-12-31 实测缺陷：`Client(max_limit=100)` 下 `macro.query(n=1500)` 被放行
    ——`max(self.max_limit, 抬升值)` 把用户的「单次最多 100」静默作废。
    """
    rows = [{"sas": "600519:2026:M01", "annual": 2026,
             "sampling": "M01", "value": 1.0}]
    payload = {"frequency": "day", "periods": 1500, "latest": rows[0],
               "series": rows, "requested": 1500, "cap": 3000}

    # 缺省 500 → 抬升到 2000，n=1500 放行
    c = _client(payload)
    c.macro.query("$CCTD_SPOT", n=1500)

    # 用户显式收紧到 100 → 必须拦下
    c_tight = _client(payload)
    c_tight.max_limit = 100
    with pytest.raises(LimitError):
        c_tight.macro.query("$CCTD_SPOT", n=1500)

    # 用户显式放宽到 3000 → 用用户值
    c_loose = _client(payload)
    c_loose.max_limit = 3000
    c_loose.macro.query("$CCTD_SPOT", n=2500)


def test_macro_cost_estimate_scales_with_n():
    """成本模型必须随 n 线性：macro.query 27 EC/期、macro.spots 1 EC/期。

    2026-12-31 三档 live 实测（$CCTD_SPOT，复跑同价=无 memo）：
      query 48→1,606 / 500→13,810 / 1,834→49,828 ⇒ ≈310 + 27×n
      spots 48→  227 / 500→  679 / 1,834→ 2,013 ⇒ ≈179 +  1×n
    旧档位样本参数 n=6，线性项缺失 → n=1834 仍估 349~798（低估 62 倍）。
    「放开期数上限」让这个既有误差从边缘变成主路径，故必须有回归锁。
    """
    from wmshare.client import estimate_cost

    small = estimate_cost("macro.query", {"code": "$CPI", "n": 6})
    big = estimate_cost("macro.query", {"code": "$CCTD_SPOT", "n": 1834})
    assert big["ec_lo"] > small["ec_lo"] * 10, (
        f"n=1834 的成本估算必须远高于 n=6：{small} vs {big}")
    assert big["ec_lo"] <= 49_828 <= big["ec_hi"], big

    s_small = estimate_cost("macro.spots", {"code": "$GDP", "n": 4})
    s_big = estimate_cost("macro.spots", {"code": "$CCTD_SPOT", "n": 1834})
    assert s_big["ec_lo"] > s_small["ec_lo"], (s_small, s_big)
    assert s_big["ec_lo"] <= 2_013 <= s_big["ec_hi"], s_big


def test_members_history_failure_envelope_data_empty_dict():
    c = _client(["not", "a", "map"])
    env = c.index.members_history("index.hs300")
    assert env["ok"] is False and env["data"] == {}


def test_daily_basic_coverage_top_level_as_of():
    c = _client({"ok": True, "as_of": "2026-01-02",
                 "data": [{"date": "2026-01-02", "symbol": "600519",
                           "field": "pe_ttm", "value": 12.5}],
                 "meta": {"window": {"oldest_scanned": "2025-12-01",
                                     "scan_days": 10, "scan_limit": 10,
                                     "truncated": False}}})
    env = c.valuation.daily_basic_coverage("600519")
    _assert_envelope(env)
    assert env["as_of"] == "2026-01-02"
    assert env["data"]["as_of"] == "2026-01-02"
    assert isinstance(c.valuation.daily_basic("600519")["data"], pd.DataFrame)


# ---------------------------------------------------------------- 完整性扫描
from wmshare.api._generated import NAMESPACES as _GEN_NAMESPACES  # noqa: E402
from wmshare.contract import SURFACES  # noqa: E402

_ETF_VIEWS = {"etf.card", "etf.nav", "etf.share", "etf.div", "etf.portfolio",
              "etf.profile", "etf.premium", "etf.asset", "etf.rank"}


def _public_methods():
    ids = ({(ns, m) for ns, m in
            ((ns, m) for _, ns, m, _, _ in FRIENDLY_INDEX)}
           | {(ns, m) for ns, names in COMPOSITE_METHODS.items() for m in names}
           # 生成层类型化门面同属公开面（cli.indices.trend 等属性直达）：
           # 契约登记覆盖 friendly/composite/生成层三入口
           | {(ns, m) for ns, cls in _GEN_NAMESPACES.items()
              for m in dir(cls) if not m.startswith("_")})
    return sorted(ids)


def test_envelope_method_surface_is_registered():
    """任何公开方法源码出现 _envelope(/finalize_surface( 或走 _etf( 都必须在契约清单内。"""
    found = set()
    for ns, method in _public_methods():
        cls = FRIENDLY_NAMESPACES.get(ns)
        fn = getattr(cls, method, None) if cls else None
        if fn is None:
            continue
        try:
            src = inspect.getsource(fn)
        except (OSError, TypeError):
            continue
        if "_envelope(" in src or "finalize_surface(" in src:
            found.add(f"{ns}.{method}")
        if "self._etf(" in src and method != "_etf":
            found.add(f"{ns}.{method}")
    registered = {key for key, contract in SURFACES.items()
                  if contract.kind in ("envelope", "map", "legacy")}
    assert found <= registered, f"未登记的信封/组合面方法：{sorted(found - registered)}"
    # 反向孤儿契约：登记了 friendly/composite 面，但公开方法已不存在。
    public = {f"{ns}.{method}" for ns, method in _public_methods()}
    orphan = registered - _ETF_VIEWS - public
    assert not orphan, f"契约登记了不存在的公开面：{sorted(orphan)}"


def test_generated_legacy_namespaces_fully_registered():
    """生成层旧 raw 面四 namespace（indices/income/bonus/rptdom）契约登记 100%。

    收敛政策（COMPATIBILITY §4）：生成层与 friendly 同语义面共用同一 build
    （形态一致），行表/标量/布尔面如实登记 table/legacy。新加目录函数落在
    这四个 namespace 而不登记 → 本测试红（同类问题闭环的入闸口）。
    """
    cat = load()
    for dom_id in sorted(cat.domains):
        for fn in cat.domains[dom_id].get("functions") or []:
            if fn.get("internal"):
                continue
            name = fn["name"]
            if name.split(".", 1)[0] not in ("indices", "income", "bonus", "rptdom"):
                continue
            assert name in SURFACES, f"生成层面未登记契约：{name}"


# ------------------------------------------------- 单实体快照（kind=object）形态统一
# 2026-12-31：`equity.query_buyback_detail` 被实测发现「有数据 dict / 无数据 list」
# 类型漂移（4.3.0 加的 `[]` 兜底），是 44 个 object 面里唯一的例外，也违背
# INTERFACE_SPEC「单实体快照 → dict；查无数据 → None，绝不伪装成空壳 dict」。
# 只改这一处等于没闭环——下列门禁用**假客户端回 None** 逐个打穿全部 object 面，
# 锁死「无数据时不得出现 list（空或非空）」，新增面自动入闸。
_UNSET = object()


class _NullSession:
    """eval 结果恒为 JSON null（模拟「这只票没有该数据」）。"""

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        class R:
            status_code = 200
            text = "{}"

            def raise_for_status(self):
                pass

            def json(self):
                if url.endswith("/v1/oauth/token"):
                    return {"data": {"access_token": "tok", "expires_in": 3600}}
                return {"success": True, "data": {"result": None}}

        return R()


def _null_client():
    return Client(base_url="https://t.example", client_id="i", client_secret="s",
                  catalog=load(), session=_NullSession())


# 探针实参表：本门禁只关心「无数据时返回什么类型」，实参只需**语法合法**，
# 不必真能取到数据（_NullSession 让上游恒 null，实参本身不参与断言）。
# 新增 object 面若引入本表未覆盖的必填形参，会被记入 _UNSET 并在覆盖率断言里
# 暴露出来（而不是静默跳过）。表内键=形参名，值=探针取值。
_PROBE_ARGS: dict[str, object] = {
    # 标的类
    "sym": "600519", "symbol": "600519", "stock_code": "600519",
    "syms": ["600519"], "symbols": ["600519"],
    # 指标码 / 报告期类
    "code": "$CPI", "annual": 2024, "sampling": "Q4", "period": "Q4",
    # 指数/板块键
    "key": "index.hs300", "idx": "index.hs300", "indicator": "hi60",
    # 日期类
    "begin": "2026-01-01", "end": "2026-12-31", "day": "2026-12-30",
    "date": "2026-12-30",
    # 文档/申报类
    "file_key": "probe", "url": "https://example.com/probe.pdf",
    "source_url": "https://example.com/probe.pdf",
    "accession": "0000320193-26-000026", "title": "probe",
}


def _object_faces():
    """目录里所有公开的 kind=object 单实体快照面（含 L1 规范化函数外的 L0/L1）。"""
    cat = load()
    out = {}
    for dom_id in sorted(cat.domains):
        for fn in cat.domains[dom_id].get("functions") or []:
            if fn.get("internal"):
                continue
            shape = ((fn.get("returns") or {}).get("shape") or {})
            if shape.get("kind") == "object":
                out[fn["name"]] = fn
    return out


def _resolve_entry(c, ns, method):
    """取该面的可调用入口：friendly 类 → 生成层类 → None。

    多数 object 面在 friendly 类上并无显式方法，只能经 ``_Api.__getattr__``
    目录委托拿到（``hasattr(type(inst), m)`` 为 False）——首版门禁用类属性
    判断，整批被跳过成假绿。这里必须真取属性以触发委托。
    """
    from wmshare.api._generated import NAMESPACES as _GEN

    for factory in (lambda: FRIENDLY_NAMESPACES.get(ns) and
                    getattr(FRIENDLY_NAMESPACES[ns](c), method, None),
                    lambda: ns in _GEN and getattr(_GEN[ns](c), method, None)):
        try:
            fn = factory()
        except (AttributeError, UsageError):
            fn = None
        if fn is not None:
            return fn
    return None


def _call_friendly_no_data(c, ns, method, fn_meta):
    """用「上游恒 null」的客户端调门面；调用不了就返回 _UNSET。

    实参按**入口自身签名**的必填形参从 `_PROBE_ARGS` 补（门面用 ``symbol``、
    目录合同用 ``sym``，两者不同名）。返回 `(out, reason)`：reason 非空表示
    该面本次未纳入断言及原因，由覆盖率断言统一暴露，不静默吞掉。

    **只有「本门禁无法构造合法调用」才算跳过**（签名不可 introspect、实参表
    未覆盖某必填形参、入口根本不存在）。**门面自己抛 UsageError 不算跳过**
    ——2026-12-31 复核发现旧版把两者混为一谈，`board.highlow`（上游拒绝）与
    `valuation.daily_basic_multi`（begin 必传，防百万 EC）被记成"跳过"，
    实际是调用成功路径外的正常拒绝，其返回形态另有专项测试锁定。
    """
    bound = _resolve_entry(c, ns, method)
    if bound is None:
        return _UNSET, "入口不可达（friendly/生成层均无该方法）"
    try:
        params = inspect.signature(bound).parameters
    except (TypeError, ValueError):
        return _UNSET, "签名不可 introspect"
    # `*args/**kwargs` 面（目录委托，如 kline.query_min_bars / notice.query_major_events）
    # 自身签名看不出必填项——改读**目录合同**的 required params 补参。
    _delegated = any(p.kind in (inspect.Parameter.VAR_POSITIONAL,
                                inspect.Parameter.VAR_KEYWORD)
                     for p in params.values())
    if _delegated:
        names = [p.get("name") for p in (fn_meta.get("params") or [])
                 if p.get("required")]
    else:
        names = [n for n, p in params.items()
                 if not n.startswith("_")
                 and p.default is inspect.Parameter.empty
                 and p.kind not in (inspect.Parameter.VAR_POSITIONAL,
                                    inspect.Parameter.VAR_KEYWORD)]
    kwargs = {}
    for name in names:
        if name not in _PROBE_ARGS:
            return _UNSET, f"必填形参 {name!r} 未在 _PROBE_ARGS 表内"
        kwargs[name] = _PROBE_ARGS[name]
    # pdf_doc.* 系列可选参数是「file_key / source_url / stock_code 至少给一个」
    # 的互斥守卫：全给默认值（空串）会被守卫拒。按位置补一个合法值——
    # 上面 names 只收集 required，这几个面三个参数全都 optional，故在此兜底。
    if not kwargs and any(k in params for k in ("file_key", "source_url")):
        kwargs = {"file_key": _PROBE_ARGS["file_key"],
                  "source_url": _PROBE_ARGS["url"]}
    # valuation.daily_basic_multi 的 begin 是「条件必传」（缺省=全窗口回拉，
    # 单次可烧百万 EC，故 SDK 前置拒绝）。它不是 required 但必须给。
    if "begin" in params and "begin" not in kwargs and "symbols" in params:
        kwargs["begin"] = _PROBE_ARGS["begin"]
    try:
        return bound(**kwargs), ""
    except (TypeError, LimitError, UsageError) as e:
        return _UNSET, f"{type(e).__name__}: {str(e)[:70]}"


def test_object_faces_never_return_list_when_no_data():
    """单实体快照无数据时不得返回 list —— 统一为 None（或失败信封 / 空 dict）。

    `[]` 让调用方必须先判类型才能取字段，且与同库其余 object 面不同形。
    本门禁按目录自动枚举（新增 object 面自动入闸），不靠白名单。

    覆盖率下限（2026-12-31 补）：只断言「无 offender」会让**跳过**伪装成**通过**
    ——旧版 62 面里 21 面被静默跳过而测试全绿。现同时断言打穿率 ≥90%，
    并打印未覆盖面与原因，使新增面或探针失配立刻可见。
    """
    offenders = []
    seen = []
    skipped: list[tuple[str, str]] = []
    for name, fn_meta in _object_faces().items():
        ns, method = name.split(".", 1)
        out, reason = _call_friendly_no_data(_null_client(), ns, method, fn_meta)
        if out is _UNSET:
            skipped.append((name, reason))
            continue
        seen.append(name)
        if isinstance(out, (list, tuple)):
            offenders.append((name, type(out).__name__, repr(out)[:40]))
    total = len(seen) + len(skipped)
    assert seen, "门禁未覆盖任何 object 面——探针失配，检查 FRIENDLY_NAMESPACES 映射"
    assert not offenders, (
        "单实体快照（kind=object）无数据时返回了 list，应统一为 None："
        + ", ".join(f"{n} -> {t} {v}" for n, t, v in offenders))
    ratio = len(seen) / total if total else 0.0
    detail = "\n".join(f"  - {n}：{r}" for n, r in sorted(skipped))
    assert ratio >= 0.90, (
        f"object 面门禁覆盖率 {len(seen)}/{total} = {ratio:.0%} < 90%："
        f"未覆盖面须补进 _PROBE_ARGS 或说明为何无法构造调用\n{detail}")


def test_buyback_detail_no_data_is_none_like_cli_call():
    """回归锁：query_buyback_detail 三入口（friendly / cli.call / 生成层）同形。

    4.65.0 前 friendly 无数据给 `[]` 而 cli.call 给 None，同一语义面两条入口
    不同形（2026-12-31 实测 000002 有数据 dict、600519 无数据）。
    """
    c = _null_client()
    assert c.equity.query_buyback_detail("600519") is None
    assert c.call("equity.query_buyback_detail", sym="600519") is None
    from wmshare.api._generated import NAMESPACES as _GEN

    if "equity" in _GEN:
        assert _GEN["equity"](c).query_buyback_detail("600519") is None
