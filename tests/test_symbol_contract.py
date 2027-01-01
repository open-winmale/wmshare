"""symbol/market 单一解析器契约：形态 × 会话矩阵 + 全入口接线 + 完整性门禁。

解析优先级（docs/INTERFACE_SPEC.md §2.2 铁律 5 / wmshare.symbols）：
显式 market= > 显式标记/形态推断 > 会话默认（shape > session）。
"""
from __future__ import annotations

import copy
import inspect

import pytest

from wmshare.api import (
    COMPOSITE_METHODS,
    FRIENDLY_INDEX,
    FRIENDLY_NAMESPACES,
    GENERATED_NAMESPACES,
)
from wmshare.catalog import load
from wmshare.client import Client
from wmshare.errors import UsageError
from wmshare.mcp import tools
from wmshare.mcp.constants import TOOL_NAMES
from wmshare.mcp.core import MCPRuntime
from wmshare.symbols import infer_symbol_market, resolve_symbol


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


def _client(market="cn", session=None):
    return Client(base_url="https://t.example", client_id="i", client_secret="s",
                  catalog=load(), session=session or FakeSession(), market=market)


def _last_eval(c):
    return [x for x in c.session.calls if x["url"].endswith("/xs/eval")][-1]["json"]


# ---------------------------------------------------------------- 解析器矩阵
SHAPES = [
    # raw, expected_market, expected_symbol
    ("600519", "cn", "600519"),
    ("sh.600519", "cn", "600519"),
    ("cn.600519", "cn", "600519"),
    ("SH600519", "cn", "600519"),
    ("600519.SH", "cn", "600519"),
    ("000001.SZ", "cn", "000001"),
    ("SH000001", "cn", "000001.INDEX"),
    ("399001.SZ", "cn", "399001.INDEX"),
    ("000300.INDEX", "cn", "399300.INDEX"),
    (" 600519 ", "cn", "600519"),
    ("00700", "hk", "00700"),
    ("00700.HK", "hk", "00700"),
    ("hk.700", "hk", "00700"),
    ("700.HK", "hk", "00700"),
    ("00005", "hk", "00005"),
    ("HSI", "hk", "HSI"),
    ("恒生指数", "hk", "恒生指数"),
    ("AAPL", "us", "AAPL"),
    ("aapl", "us", "AAPL"),
    ("AAPL.O", "us", "AAPL"),
    ("aapl.n", "us", "AAPL"),
    ("BRK.B", "us", "BRK_B"),
    ("BRK-B", "us", "BRK_B"),
    ("brk.b", "us", "BRK_B"),
    ("BRK_B", "us", "BRK_B"),
    ("us.AAPL", "us", "AAPL"),
    ("O", "us", "O"),
    ("ZZZZ.O", "us", "ZZZZ.O"),
    ("index.hs300", "cn", "INDEX.HS300"),
    ("industry.S48", "cn", "INDUSTRY.S48"),
    ("上证50", "cn", "上证50"),
    ("700", "cn", "700"),
]


@pytest.mark.parametrize("raw,market,symbol", SHAPES)
def test_resolve_symbol_shape_matrix(raw, market, symbol):
    res = resolve_symbol(raw, session_market="cn", catalog=load())
    assert (res.market, res.symbol) == (market, symbol)


@pytest.mark.parametrize("session", ["cn", "hk", "us"])
def test_shape_inference_beats_session_unless_ambiguous(session):
    """形态明确的代码跨会话按形态路由；歧义形态（1-4 位裸码/选择器/中文名）回落会话。"""
    assert resolve_symbol("600519", session_market=session).market == "cn"
    assert resolve_symbol("AAPL", session_market=session).market == "us"
    assert resolve_symbol("00700", session_market=session).market == "hk"
    assert resolve_symbol("BRK.B", session_market=session, catalog=load()).symbol == "BRK_B"
    assert resolve_symbol("index.hs300", session_market=session).market == session
    assert resolve_symbol("700", session_market=session).market == session
    assert resolve_symbol("上证50", session_market=session).market == session


def test_explicit_market_wins_and_validates():
    res = resolve_symbol("600519", explicit_market="hk", session_market="cn")
    assert res.market == "hk" and res.source == "explicit_market"
    assert resolve_symbol("600519", explicit_market="US").market == "us"
    with pytest.raises(UsageError) as ei:
        resolve_symbol("600519", explicit_market="jp")
    assert ei.value.code == "market"


def test_infer_symbol_market_compatibility():
    assert infer_symbol_market("00700") == "hk"
    assert infer_symbol_market("AAPL") == "us"
    assert infer_symbol_market("index.hs300", default="cn") == "cn"
    assert infer_symbol_market("700", default="hk") == "hk"
    assert infer_symbol_market("Au99.99", default="cn", namespace="gold") == "cn"


# ---------------------------------------------------------------- Catalog 归一
def test_catalog_normalizes_aliases_and_us_case():
    cat = load()
    assert cat.symbol("cn", "sh.600519")["code"] == "600519"
    assert cat.symbol("hk", "700")["code"] == "00700"
    assert cat.symbol("us", "aapl")["code"] == "AAPL"
    assert cat.symbol("us", "BRK.B")["code"] == "BRK_B"
    assert cat.symbols_search("AAPL", "us")[0]["code"] == "AAPL"
    assert cat.symbols_search("aapl", "us")[0]["code"] == "AAPL"
    assert cat.symbols_search("sh.600519", "cn")[0]["code"] == "600519"
    assert cat.symbols_search("700", "hk")[0]["code"] == "00700"


# ---------------------------------------------------------------- Client.call / batch
def test_cn_session_canonicalizes_foreign_symbol_in_xs_and_anchor():
    c = _client("cn")
    c.call("kline.query_bars", sym="BRK.B", limit=1)
    body = _last_eval(c)
    assert body["market"] == "us" and body["symbol"] == "BRK_B"
    assert 'kline.query_bars("BRK_B", 1)' in body["xs_lines"][0]

    c.call("kline.query_bars", sym="AAPL.O", limit=1)
    body = _last_eval(c)
    assert body["market"] == "us" and body["symbol"] == "AAPL"
    assert 'kline.query_bars("AAPL", 1)' in body["xs_lines"][0]

    c.call("kline.query_bars", sym="00700.HK", limit=1)
    body = _last_eval(c)
    assert body["market"] == "hk" and body["symbol"] == "00700"
    assert 'kline.query_bars("00700", 1)' in body["xs_lines"][0]


def test_explicit_session_shape_priority_in_call():
    us = _client("us")
    us.call("kline.query_bars", sym="600519", limit=1)
    body = _last_eval(us)
    assert body["market"] == "cn" and body["symbol"] == "600519"


def test_array_symbol_params_are_normalized():
    c = _client("cn")
    c.call("kline.query_last_live_many", syms=["sh.600519", "000001"])
    xs = "\n".join(_last_eval(c)["xs_lines"])
    assert '"600519"' in xs and '"000001"' in xs
    assert "sh.600519" not in xs


def test_batch_rejects_class_alias_and_marker_bypass():
    c = _client("cn")
    for bad in (["600519", "BRK.B"], ["600519", "BRK_B"], ["600519", "00700.HK"]):
        with pytest.raises(UsageError, match="do not belong to the current market") as ei:
            c.call_batch("kline.snapshot", bad)
        assert ei.value.code == "market"


def test_direct_eval_families_route_shape_and_market():
    # statements：BRK.B 归一进脚本 payload 且 market=us
    s = FakeSession({"ok": True, "annual": [], "quarter": []})
    c = _client("cn", s)
    c.statements.income("BRK.B", years=1)
    body = _last_eval(c)
    assert body["market"] == "us" and body["symbol"] == "BRK_B"
    assert "BRK_B" in " ".join(body["xs_lines"])
    assert "BRK.B" not in " ".join(body["xs_lines"])

    # indicator.metrics：cn 会话传 00700 → hk
    s2 = FakeSession({"$PE_TTM_LAST": 10.0})
    c2 = _client("cn", s2)
    c2.indicator.metrics("00700", ["$PE_TTM_LAST"])
    body2 = _last_eval(c2)
    assert body2["market"] == "hk" and body2["symbol"] == "00700"

    # valuation.hist_stats：cn 会话传 BRK.B → us/BRK_B
    s3 = FakeSession({"series": []})
    c3 = _client("cn", s3)
    c3.valuation.hist_stats("BRK.B")
    body3 = _last_eval(c3)
    assert body3["market"] == "us" and body3["symbol"] == "BRK_B"

    # dividend.window_stats：cn 会话传 00700 → hk，脚本里是规范码
    s4 = FakeSession({"rows": [], "dps": 0, "total": 0})
    c4 = _client("cn", s4)
    c4.dividend.window_stats("00700")
    body4 = _last_eval(c4)
    assert body4["market"] == "hk" and body4["symbol"] == "00700"
    assert '"00700"' in " ".join(body4["xs_lines"])


def test_notes_accepts_suffixed_cn_symbol():
    s = FakeSession({"found": False})
    c = _client("cn", s)
    c.statements.notes("600519.SH", "MFNS", period="2025-12-31")
    body = _last_eval(c)
    assert body["symbol"] == "600519" and body["market"] == "cn"


# ---------------------------------------------------------------- MCP 入口
def _runtime(market="cn", session=None):
    session = session or FakeSession({"close": 1.0})
    rt = MCPRuntime(market=market, credential_source="env")
    for mk in ("cn", "hk", "us"):
        rt._clients[(mk, "")] = _client(mk, session)
    return rt, session


def test_mcp_tools_resolve_and_report_market():
    rt, s = _runtime("cn")
    out = tools.symbols(rt, "AAPL")
    assert out["meta"]["market"] == "us"
    assert out["data"] and out["data"][0]["code"] == "AAPL"

    out = tools.symbols(rt, "700", market="hk")
    assert out["meta"]["market"] == "hk"

    rt2, s2 = _runtime("cn", FakeSession({"close": 1.0, "name": "Apple"}))
    out = tools.quote(rt2, ["AAPL"])
    assert out["meta"]["market"] == "us"
    body = _last_eval_from_session(s2)
    assert body["market"] == "us" and body["symbol"] == "AAPL"

    rt3, s3 = _runtime("cn", FakeSession({"ok": True}))
    out = tools.history(rt3, "00700")
    assert out["meta"]["market"] == "hk"
    body = _last_eval_from_session(s3)
    assert body["market"] == "hk" and body["symbol"] == "00700"

    rt4, s4 = _runtime("cn", FakeSession({"$PE_TTM_LAST": 10.0}))
    out = tools.metrics(rt4, "BRK.B", ["$PE_TTM_LAST"])
    assert out["meta"]["market"] == "us"
    body = _last_eval_from_session(s4)
    assert body["market"] == "us" and body["symbol"] == "BRK_B"


def _last_eval_from_session(session):
    return [x for x in session.calls if x["url"].endswith("/xs/eval")][-1]["json"]


def test_mcp_search_symbol_kind_infers_market():
    rt, _ = _runtime("cn")
    out = tools.search(rt, "BRK.B", kind="symbol")
    syms = [r for r in out["data"] if r.get("kind") == "symbol"]
    assert syms and syms[0]["code"] == "BRK_B" and syms[0]["market"] == "us"


# ---------------------------------------------------------------- 完整性门禁
DIRECT_EVAL_METHODS = {
    "info.profile",
    "statements.income", "statements.balance", "statements.cashflow",
    "statements.indicators", "statements.notes", "statements.notes_index",
    "statements.policies", "statements.ops", "statements.ops_domains",
    "statements.coverage",
    "indicator.get", "indicator.metrics", "indicator.basic",
    "indicator.financials",
    "valuation.hist_stats",
    "dividend.window_stats",
    "etf.card", "etf.nav", "etf.share", "etf.div", "etf.portfolio",
    "etf.profile", "etf.premium", "etf.asset", "etf.rank",
}


def _public_symbol_methods():
    out = []
    indexed = {(ns, m) for _, ns, m, _, _ in FRIENDLY_INDEX}
    composite = {(ns, m) for ns, names in COMPOSITE_METHODS.items() for m in names}
    all_ids = indexed | composite
    for ns, method in sorted(all_ids):
        cls = FRIENDLY_NAMESPACES.get(ns)
        if cls is None:
            continue
        fn = getattr(cls, method, None)
        if fn is None:
            continue
        try:
            sig = inspect.signature(fn)
        except (TypeError, ValueError):
            continue
        if "symbol" in sig.parameters:
            out.append((ns, method, fn))
    return out


def test_direct_eval_methods_are_all_registered():
    """新增直调 eval_result 的公开方法必须登记（否则漏走解析器）。"""
    missing = []
    for ns, method, fn in _public_symbol_methods():
        try:
            src = inspect.getsource(fn)
        except (OSError, TypeError):
            continue
        if ".eval_result(" in src and f"{ns}.{method}" not in DIRECT_EVAL_METHODS:
            missing.append(f"{ns}.{method}")
    assert not missing, f"直调 eval_result 未登记解析器契约：{missing}"


def test_generated_symbol_methods_delegate_to_resolver_backed_call():
    """生成层不得自带解析/直拼请求；所有公开方法必须经 Client.call 收口。

    ``Client.call`` 是 namespace-aware resolver 的唯一入口；生成层若直接
    ``eval_result`` / 自己改码，就会绕过 shape > session、raw-symbol 与
    数组归一规则。
    """
    checked = 0
    for ns, cls in GENERATED_NAMESPACES.items():
        for method, fn in inspect.getmembers(cls, inspect.isfunction):
            if method.startswith("_"):
                continue
            try:
                src = inspect.getsource(fn)
            except (OSError, TypeError):
                continue
            assert "self._client.call(" in src, \
                f"{ns}.{method} 绕过 Client.call（解析器收口）"
            assert ".eval_result(" not in src, \
                f"{ns}.{method} 直调 eval_result（绕过 Client.call）"
            checked += 1
    assert checked >= 300, f"生成层方法扫描缩水：{checked}"


def test_mcp_symbol_market_tools_are_covered():
    """所有带 symbol/market/symbols 参数的 MCP 工具均已纳入解析器接线。"""
    covered = {
        "search", "symbols", "quote", "history", "metrics", "company",
        "disclosures", "batch", "call", "statement", "segments", "dividend",
        "estimates", "corporate", "market", "notice", "intl",
    }
    # 仅 A 股工具（显式硬编码 cn client，不接受跨市场标的）：登记为契约例外
    cn_only = {"screen", "income", "valuation", "etf", "backtest",
               "toplist", "futures"}
    missing = []
    for name in sorted(TOOL_NAMES):
        fn_name = name[8:] if name.startswith("wmshare_") else name
        fn = getattr(tools, fn_name, None)
        if fn is None:
            missing.append(name)
            continue
        sig = inspect.signature(fn)
        if ({"symbol", "symbols", "market"} & set(sig.parameters)
                and fn_name not in covered and fn_name not in cn_only):
            missing.append(fn_name)
    assert not missing, f"MCP 工具未登记 market/symbol 解析契约：{missing}"
