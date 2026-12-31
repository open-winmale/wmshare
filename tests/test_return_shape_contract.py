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
from wmshare.errors import LimitError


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
    #    这里用 1500（> 服务端 1000 cap、< 预检线 2000）验证服务端截断语义能穿过。
    c = _client({"frequency": "day", "periods": 1000, "latest": rows[-1],
                 "series": rows, "requested": 1500, "cap": 1000})
    env = c.macro.query("$CCTD_SPOT", n=1500)
    assert env["meta"].get("truncated") is True
    assert env["meta"].get("cap") == 1000
    assert "上限" in env["meta"].get("note", "")

    # ①b 超预检线（>2000）仍被客户端拦：保险丝没被拆掉
    c = _client({"frequency": "day", "periods": 2000, "latest": rows[-1],
                 "series": rows, "requested": 9000, "cap": 2000})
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
