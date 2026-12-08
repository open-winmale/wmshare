"""P0 期次锚点（4.24.0 段 B）的目录/门面契约守卫（离线）。

live 值真实性在 tests/test_live.py 的 anchors 冒烟里；本文件只锁声明与签名，
防「字段被悄悄删掉」或「with_asof 默认形态变化」。
"""
from __future__ import annotations

import inspect

from wmshare.api import EquityApi, IndicatorApi, _period_from_sas
from wmshare.catalog import load


def _fields(fn: str) -> dict[str, dict]:
    shape = load().function(fn)["returns_shape"]
    top = shape.get("items") if isinstance(shape.get("items"), dict) else shape
    return {f["name"]: f for f in top.get("fields") or []}


def test_sw_anchor_fields_declared():
    assert "as_of" in _fields("sw.valuation")
    for fn in ("sw.share", "sw.returns", "sw.efficiency", "sw.dividend"):
        f = _fields(fn)
        assert "report_period" in f, fn
        assert f["period_mixed"]["type"] == "bool", fn


def test_segment_anchor_ranges_allow_negative_offsets():
    """分部 cost/margin/ratio 的抵销负值必须放行（601398 region 实测）。"""
    fn = load().function("segments.history")
    r = fn["ranges"]
    assert r["cost"][0] <= -1.0e13 and r["margin"][0] <= -10 and r["ratio"][0] <= -10


def test_equity_anchors_declared():
    assert "trade_date" in _fields("equity.query_hgt")
    assert "end_date" in _fields("equity.query_capital_change")
    at = _fields("equity.query_capital_change_at")
    assert {"end_date", "annual", "sampling"} <= set(at)


def test_board_concept_trade_date_declared():
    assert "trade_date" in _fields("board.concept_members")


def test_indicator_with_asof_default_is_off():
    for name in ("get", "metrics", "basic", "financials"):
        sig = inspect.signature(getattr(IndicatorApi, name))
        p = sig.parameters["with_asof"]
        assert p.default is False and p.kind is inspect.Parameter.KEYWORD_ONLY


def test_period_from_sas():
    assert _period_from_sas("600519:2026:Q3") == "2026-Q3"
    assert _period_from_sas("") == ""
    assert _period_from_sas("garbage") == ""


def test_capital_change_at_echoes_request():
    class _Fake:
        def call(self, *a, **k):
            return {"total_shares": 1.0, "free_shares": 1.0, "end_date": "2025-12-31"}

    out = EquityApi(_Fake()).query_capital_change_at("000002", 2025, "Q4")  # type: ignore[arg-type]
    assert out["annual"] == 2025 and out["sampling"] == "Q4"
    assert out["end_date"] == "2025-12-31"
