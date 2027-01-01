"""代码层兼容 + 同类问题闭环门禁。

覆盖四条此前反复漏检的链路：
1. ``CompatDataFrame``：DataFrame 契约 + 旧 list 行访问兼容边界；
2. 嵌套信封行表在 MCP / CLI / export 的统一消费路径；
3. 信封失败分支 ``ok=False, data={}``；
4. symbol/market 批量与数组入口不再丢 namespace / market / raw 大小写。
"""
from __future__ import annotations

import copy
import json
from typing import Any

import pytest

pd = pytest.importorskip("pandas")

from wmshare.catalog import load  # noqa: E402
from wmshare.client import Client  # noqa: E402
from wmshare.contract import finalize_surface  # noqa: E402
from wmshare.errors import UsageError, WmshareError  # noqa: E402
from wmshare.export import _unwrap  # noqa: E402
from wmshare.mcp import tools  # noqa: E402
from wmshare.mcp.core import MCPRuntime, success  # noqa: E402


class FakeSession:
    def __init__(self, result: Any = None):
        self.calls: list[dict[str, Any]] = []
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


def client(market: str = "cn", result: Any = None,
           session: FakeSession | None = None) -> Client:
    return Client(base_url="https://t.example", client_id="i", client_secret="s",
                  catalog=load(), session=session or FakeSession(result),
                  market=market)


def last_eval(c: Client) -> dict[str, Any]:
    return [x for x in c.session.calls if x["url"].endswith("/xs/eval")][-1]["json"]


# ---------------------------------------------------------------- CompatDataFrame
def test_compat_dataframe_preserves_pandas_and_old_row_access() -> None:
    from wmshare.client import to_output_frame

    frame = to_output_frame([{"a": 1, "b": "x"}, {"a": 2, "b": "y"}])
    assert isinstance(frame, pd.DataFrame)
    assert len(frame) == 2
    # 旧 list 语义的常用行访问仍可用；新 DataFrame 语义完全保留。
    assert frame[0] == {"a": 1, "b": "x"}
    assert frame[-1] == {"a": 2, "b": "y"}
    assert frame[0]["a"] == 1 and frame[-1].get("b") == "y"
    assert frame.iloc[0]["a"] == 1
    assert list(frame.columns) == ["a", "b"]
    assert frame.head(1)[0] == {"a": 1, "b": "x"}
    assert frame.to_dict("records") == [{"a": 1, "b": "x"}, {"a": 2, "b": "y"}]

    empty = to_output_frame([])
    assert empty.attrs.get("empty_reason") == "no_data"
    with pytest.raises(IndexError):
        _ = empty[0]

    # 真整数列优先走 pandas 原生列语义，不吞用户列名
    from wmshare.contract import dataframe_from_records
    by_int_col = dataframe_from_records([{0: "v"}])
    assert list(by_int_col[0]) == ["v"]


def test_compat_dataframe_reaches_batch_results() -> None:
    from wmshare.client import BatchResult, to_output_frame

    batch = to_output_frame(BatchResult(results={"600519": [{"close": 1.0}]},
                                        requests=1, requested=1))
    assert isinstance(batch.results["600519"], pd.DataFrame)
    assert batch.results["600519"][0] == {"close": 1.0}


# ---------------------------------------------------------------- 消费层路径
def test_cli_json_serializes_nested_envelope_dataframe() -> None:
    from wmshare.cli import _j

    env = {"ok": True, "as_of": "2026-01-02",
           "data": {"frequency": "month",
                    "series": pd.DataFrame([{"sas": "2025-12", "value": 1.0}])},
           "meta": {}}
    safe = _j(env)
    assert json.dumps(safe, ensure_ascii=False, allow_nan=False)
    assert safe["data"]["series"] == [{"sas": "2025-12", "value": 1.0}]


def test_export_unwraps_declared_nested_row_tables() -> None:
    series = pd.DataFrame([{"sas": "2025-11", "value": 1.0},
                           {"sas": "2025-12", "value": 2.0}])
    rows, as_of = _unwrap({"ok": True, "as_of": "2025-12",
                           "data": {"frequency": "month", "series": series},
                           "meta": {}})
    assert isinstance(rows, pd.DataFrame) and len(rows) == 2
    assert as_of == "2025-12"

    holdings = pd.DataFrame([{"code": "600519", "ratio": 0.03}])
    rows2, _ = _unwrap({"ok": True, "as_of": "",
                        "data": {"portfolio": {"holdings": holdings}}, "meta": {}})
    assert isinstance(rows2, pd.DataFrame)
    assert rows2.iloc[0]["code"] == "600519"


def test_mcp_counts_and_truncates_nested_envelope_tables() -> None:
    dates = [f"2026-01-{day:02d}" for day in range(1, 6)]
    frame = pd.DataFrame({"date": dates, "value": range(5)})
    env = success(MCPRuntime(market="cn"),
                  {"ok": True, "as_of": dates[-1],
                   "data": {"series": frame}, "meta": {}},
                  max_rows=2)
    assert env["meta"]["rows_total"] == 5
    assert env["meta"]["row_count"] == 2
    assert env["meta"]["truncated"] is True
    # MCP success 的 data 是 SDK 信封再包一层 wire 信封；嵌套采样序列
    # 保留尾部最新点，不是头部旧点。
    assert [row["date"] for row in env["data"]["data"]["series"]] == dates[-2:]

    summary = success(MCPRuntime(market="cn"),
                      {"ok": True, "as_of": dates[-1],
                       "data": {"series": frame}, "meta": {}},
                      output="summary")
    assert summary["data"]["columns"] == ["date", "value"]
    assert summary["meta"]["rows_total"] == 5

    # 顶层普通行数组保持既有头部截断语义（不是所有 list 都是时间序列）
    plain = [{"date": dates[0], "value": 0}, {"date": dates[1], "value": 1},
             {"date": dates[2], "value": 2}]
    env2 = success(MCPRuntime(market="cn"), plain, max_rows=2)
    assert [row["date"] for row in env2["data"]] == dates[:2]


# ---------------------------------------------------------------- 失败信封
@pytest.mark.parametrize("method", [
    lambda c: c.macro.query("$CPI"),
    lambda c: c.workout.board(),
    lambda c: c.index.valuation("index.hs300"),
    lambda c: c.index.members_history("index.hs300"),
])
def test_envelope_upstream_non_map_returns_failure(method) -> None:
    env = method(client("cn", ["not", "a", "map"]))
    assert env["ok"] is False and env["data"] == {}
    assert isinstance(env["as_of"], str) and isinstance(env["meta"], dict)


def test_daily_basic_failure_envelope_keeps_data_empty() -> None:
    c = client("cn", {"ok": False, "as_of": "2026-01-02",
                      "data": [{"bad": True}], "meta": {"reason": "no table"}})
    env = c.valuation.daily_basic("600519", begin="2026-01-01")
    assert env["ok"] is False and env["data"] == {}
    assert env["meta"]["reason"] == "no table"

    cov = c.valuation.daily_basic_coverage("600519")
    assert cov["ok"] is False and cov["data"] == {}


def test_finalize_surface_converts_only_declared_paths() -> None:
    value = {"ok": True, "as_of": "", "meta": {},
             "data": {"deals": [{"a": 1}], "quotes": {"600519": 1.0}}}
    out = finalize_surface("workout.board", value)
    assert isinstance(out["data"]["deals"], pd.DataFrame)
    assert out["data"]["quotes"] == {"600519": 1.0}
    assert out["data"]["deals"][0] == {"a": 1}

    legacy = {"ok": True, "rows": [{"a": 1}]}
    assert finalize_surface("dividend.rating_all", legacy)["rows"][0] == {"a": 1}
    assert finalize_surface("unknown.surface", legacy) is legacy


# ---------------------------------------------------------------- symbol 批量/数组
def test_public_symbol_helpers_use_catalog_confirmed_aliases() -> None:
    """公开 normalize/search 不因缺 catalog 参数而与 SDK 行为分叉。"""
    import wmshare

    assert wmshare.normalize_symbol("BRK.B") == "BRK_B"
    assert wmshare.normalize_symbol("aapl.O") == "AAPL"
    rows = load().symbols_search("AAPL", market=None)
    assert rows and rows[0]["market"] == "us" and rows[0]["code"] == "AAPL"


def test_gold_anchor_and_batch_preserve_raw_case_and_cn_market() -> None:
    c = client("cn", {"Au99.99": [{"close": 1.0}], "Au(T+D)": [{"close": 2.0}]})
    c.call("gold.bars", code="Au99.99", limit=1)
    body = last_eval(c)
    assert body["market"] == "cn" and body["symbol"] == "Au99.99"
    assert 'gold.bars("Au99.99", 1)' in body["xs_lines"][0]

    c.call_batch("gold.bars", ["Au99.99", "Au(T+D)"])
    body = last_eval(c)
    assert body["market"] == "cn" and body["symbol"] == "Au99.99"
    assert '"Au99.99"' in body["xs_lines"][0] and '"AU99.99"' not in body["xs_lines"][0]


def test_call_symbol_arrays_are_canonical_and_cross_market_guarded() -> None:
    c = client("cn")
    c.call("kline.query_last_live_many", syms=["sh.600519", "000001"])
    body = last_eval(c)
    assert body["market"] == "cn" and body["symbol"] == "600519"
    assert '"600519"' in body["xs_lines"][0] and '"sh.600519"' not in body["xs_lines"][0]

    c.call("income.calendar_events", cal_codes=["600519.SH"])
    xs = "\n".join(last_eval(c)["xs_lines"])
    assert '"600519"' in xs and '"600519.SH"' not in xs

    with pytest.raises(WmshareError) as ei:
        c.call("kline.query_last_live_many", syms=["600519", "00700"])
    assert ei.value.code == "market"


def test_batch_explicit_market_is_used_for_anchor_and_canonical_code() -> None:
    c = client("cn", {"00700": [{"title": "hk notice"}]})
    c.call_batch("notice.query_by_symbol", ["700"], market="hk", limit=1)
    body = last_eval(c)
    assert body["market"] == "hk" and body["symbol"] == "00700"
    assert '"00700"' in body["xs_lines"][0]


# ---------------------------------------------------------------- MCP 入口守卫
def _mcp_runtime(result: Any = None) -> tuple[MCPRuntime, FakeSession]:
    session = FakeSession(result)
    rt = MCPRuntime(market="cn")
    for mk in ("cn", "hk", "us"):
        rt._clients[(mk, "")] = client(mk, session=session)
    return rt, session


def test_mcp_statement_requires_symbol_instead_of_none_coercion() -> None:
    rt, _ = _mcp_runtime()
    with pytest.raises(ValueError, match="requires symbol"):
        tools.statement(rt, "income")


def test_mcp_generic_call_canonicalizes_scalar_and_array_symbols() -> None:
    rt, session = _mcp_runtime({"close": 1.0})
    out = tools.call(rt, "kline.query_bars", {"sym": "BRK.B"}, mode="catalog")
    assert out["meta"]["market"] == "us"
    body = [x for x in session.calls if x["url"].endswith("/xs/eval")][-1]["json"]
    assert body["market"] == "us" and body["symbol"] == "BRK_B"

    rt2, session2 = _mcp_runtime({"close": 1.0})
    out2 = tools.call(rt2, "kline.query_last_live_many",
                      {"syms": ["sh.600519", "000001"]}, mode="catalog")
    assert out2["meta"]["market"] == "cn"
    body2 = [x for x in session2.calls if x["url"].endswith("/xs/eval")][-1]["json"]
    assert '"600519"' in body2["xs_lines"][0]
    assert "sh.600519" not in body2["xs_lines"][0]


def test_mcp_batch_rejects_cross_market_and_canonicalizes_symbols() -> None:
    rt, session = _mcp_runtime({"600519": [{"close": 1.0}]})
    with pytest.raises(UsageError) as ei:
        tools.batch(rt, "kline.snapshot", ["600519", "00700"])
    assert ei.value.code == "market"

    out = tools.batch(rt, "kline.snapshot", ["sh.600519"])
    assert out["meta"]["market"] == "cn"
    body = [x for x in session.calls if x["url"].endswith("/xs/eval")][-1]["json"]
    assert '"600519"' in body["xs_lines"][0]


# ------------------------------------------------- 生成层与 friendly 同形（contract.build 单一来源）
def test_generated_rating_rows_matches_friendly_envelope() -> None:
    """生成层 income.rating_rows 与 friendly dividend.rating 走同一 build。"""
    c = client(result={"ok": True, "asof": "2026-01-05", "universe": 5000,
                       "rows": [{"symbol": "600519", "score": {"total": 80}}]})
    env = c.income.rating_rows()
    assert {"ok", "as_of", "data", "meta"} <= set(env)
    assert env["as_of"] == "2026-01-05"
    assert isinstance(env["data"]["rows"], pd.DataFrame)
    # 旧 list 行访问兼容：rows[0]["field"]
    assert env["data"]["rows"][0]["symbol"] == "600519"
    assert env["meta"]["universe"] == 5000

    # COLD_CACHE：显式 miss 失败信封，不静默给空榜
    cold = client(result={"error": "COLD_CACHE", "asof": "2026-01-05",
                          "message": "cron 未就绪", "note": "稍后重试"}).income.rating_rows()
    assert cold["ok"] is False and cold["data"] == {}
    assert cold["meta"]["cache"] == "miss" and cold["meta"]["error"] == "COLD_CACHE"

    # _raw=True 透传原始行
    raw = client(result={"ok": True, "rows": [{"symbol": "600519"}]}
                 ).income.rating_rows(_raw=True)
    assert raw == {"ok": True, "rows": [{"symbol": "600519"}]}

    # 上游非 MAP → 失败信封
    bad = client(result=["not", "a", "map"]).income.rating_rows()
    assert bad["ok"] is False and bad["data"] == {}


def test_generated_rating_all_renames_asof_and_dataframe_rows() -> None:
    c = client(result={"ok": True, "asof": "2026-01-05",
                       "rows": [{"symbol": "600519", "div_yield": 0.05}]})
    out = c.income.rating_all()
    assert out["as_of"] == "2026-01-05" and "asof" not in out
    assert isinstance(out["rows"], pd.DataFrame)
    assert out["rows"][-1]["symbol"] == "600519"


def test_generated_income_envelopes_match_friendly() -> None:
    d = client(result={"ok": True, "count": 1, "include_history": False,
                       "items": [{"symbol": "600519", "rank": {}}]}
               ).income.diagnose(["600519"])
    assert d["ok"] is True and d["as_of"] == ""
    assert isinstance(d["data"]["items"], pd.DataFrame)
    assert d["meta"]["count"] == 1

    cal = client(result={"ok": True, "count": 1, "schema": "v1",
                         "events": [{"announce_date": "2026-01-02", "symbol": "600519"},
                                    {"announce_date": "2026-01-08", "symbol": "000001"}],
                         "stocks": {"600519": {"name": "贵州茅台"}}}
                 ).income.calendar_events()
    assert cal["as_of"] == "2026-01-08"  # 窗口内最新公告日
    assert isinstance(cal["data"]["events"], pd.DataFrame)
    assert isinstance(cal["data"]["stocks"], dict)

    dc = client(result={"ok": True, "years": 10, "count": 1, "mode": "single",
                        "truncated": False,
                        "items": [{"symbol": "600519", "end_date": "2026-01-02",
                                   "monthly": [], "yearly": []}]}
                ).income.decomp(["600519"])
    assert dc["as_of"] == "2026-01-02"
    assert isinstance(dc["data"]["items"], pd.DataFrame)
    # 结构化嵌套子对象保持 list（不是行表）
    assert isinstance(dc["data"]["items"].iloc[0]["monthly"], list)


def test_generated_indices_surfaces_match_friendly() -> None:
    # trend：点阵重排升序 + 按窗口取档（3y→p3，不读恒为 5 年的 p）
    tr = client(result={"ok": True, "key": "index.hs300", "window": "3y",
                        "asof": "2026-01-02",
                        "base": [["2026-01-02", 10.0, 1.0], ["2026-01-01", 9.0, 1.0]],
                        "med": [["2026-01-02", 10.0]],
                        "pct": {"pe": {"p3": 0.61, "p5": 0.76}}}).indices.trend("index.hs300")
    assert tr["ok"] is True and tr["as_of"] == "2026-01-02"
    assert isinstance(tr["data"]["points"], pd.DataFrame)
    assert list(tr["data"]["points"]["date"]) == ["2026-01-01", "2026-01-02"]
    assert tr["data"]["pe_pct"] == 0.61  # 3y 窗口取 p3
    assert isinstance(tr["data"]["med"], pd.DataFrame)

    # 预热缓存未命中 → 显式 miss
    miss = client(result="not a map").indices.trend("index.hs300")
    assert miss["ok"] is False and miss["data"] == {}
    assert miss["meta"]["cache"] == "miss"

    # valuation：series 升序 + as_of=最新采样点
    va = client(result={"ok": True, "series": [{"d": "2026-01-01", "pe": 9.0},
                                               {"d": "2026-04-01", "pe": 10.0}],
                        "current": {"pe": 10.0}}).indices.valuation("index.hs300")
    assert va["as_of"] == "2026-04-01"
    assert isinstance(va["data"]["series"], pd.DataFrame)
    assert list(va["data"]["series"]["d"]) == ["2026-01-01", "2026-04-01"]

    # members_daily：data 行表 DataFrame 化
    md = client(result={"ok": True, "as_of": "2026-01-02",
                        "data": [{"date": "2026-01-02", "symbol": "600519",
                                  "weight": 0.01}],
                        "meta": {"window": {}}}).indices.members_daily(
        "index.hs300", "2026-01-01")
    assert isinstance(md["data"], pd.DataFrame)
    assert md["data"][0]["symbol"] == "600519"


def test_generated_map_and_table_surfaces_keep_declared_shape() -> None:
    # 行表 map：rptdom.ops rows → CompatDataFrame；其余键保持原样
    ops = client(result={"sym": "600519", "domain": "ops.production_sales",
                         "columns": [{"k": "vol"}],
                         "rows": [{"year": 2025, "vol": 100.0}]}).rptdom.ops(
        "600519", "ops.production_sales")
    assert isinstance(ops["rows"], pd.DataFrame)
    assert ops["rows"][0]["year"] == 2025
    assert isinstance(ops["columns"], list)

    cov = client(result={"sym": "600519",
                         "domains": [{"domain": "ops.production_sales",
                                      "periods": ["2025:Q4"]}],
                         "has_data_count": 1}).rptdom.coverage("600519")
    assert isinstance(cov["domains"], pd.DataFrame)

    # table/legacy 登记面：运行时形状不变（标量 MAP/单列 DF 现状原样）
    snap = client(result={"symbol": "600519", "yield_ttm": 0.05}
                  ).bonus.snapshot("600519")
    assert snap == {"symbol": "600519", "yield_ttm": 0.05}

    # 未登记面（其他 namespace）保持透传
    raw = client(result={"sas": "2026-01-05", "close": 1.0}).kline.query_last("600519")
    assert raw == {"sas": "2026-01-05", "close": 1.0}
