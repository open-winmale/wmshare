"""认证财报的金额口径与历史时点边界。"""

from __future__ import annotations

import pandas as pd

from wmshare.api import StatementsApi
from wmshare.contract import statement_amount_meta
from wmshare.mcp import tools
from wmshare.mcp.core import MCPRuntime


def test_hk_amount_basis_is_normalized_and_source_currency_is_not_guessed():
    assert statement_amount_meta("hk") == {
        "amount_basis": "normalized",
        "source_currency": None,
        "temporal_coverage": "current_snapshot",
        "pit_supported": False,
    }
    assert statement_amount_meta("cn")["amount_basis"] == "as_reported"
    assert statement_amount_meta("us")["amount_basis"] == "as_reported"


def test_statement_frames_carry_execution_metadata_without_changing_rows():
    annual = pd.DataFrame([{"k": "totalAsset", "vals": {"2025": 1.0}}])
    quarter = pd.DataFrame([{"k": "totalAsset", "vals": {"2025-Q4": 1.0}}])
    out = StatementsApi._attach_statement_meta(
        {"annual": annual, "quarter": quarter}, "hk")
    for frame in out.values():
        assert frame.attrs["amount_basis"] == "normalized"
        assert frame.attrs["pit_supported"] is False
        assert frame.attrs["source_currency"] is None
        assert frame.shape == (1, 2)


def test_mcp_statement_meta_uses_the_same_amount_and_temporal_contract():
    class _Statements:
        def income(self, symbol, years):
            assert symbol == "00700" and years == 5
            return pd.DataFrame([{"k": "totalAsset", "vals": {"2025": 1.0}}])

    class _Client:
        statements = _Statements()

    rt = MCPRuntime()
    rt._clients[("hk", "")] = _Client()
    result = tools.statement(rt, "income", symbol="00700")
    assert result["meta"]["amount_basis"] == "normalized"
    assert result["meta"]["source_currency"] is None
    assert result["meta"]["temporal_coverage"] == "current_snapshot"
    assert result["meta"]["pit_supported"] is False
