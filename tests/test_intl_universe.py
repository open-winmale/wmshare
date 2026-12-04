"""美股 universe 两清单（intl.query_delisted / query_etf_list）门面契约单测。

N+1b（2026-12-04）：周更单文档快照直读面——参数透传、服务端序保持、
None 归一空串、DataFrame 收口。EC/新鲜度语义见 live 测试与 yaml notes。
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pandas as pd

from wmshare import Client


def _fake_client(return_value=None) -> Client:
    cli = Client(base_url="https://example.invalid", client_id="id",
                 client_secret="sec", market="us")
    cli.call = MagicMock(return_value=return_value if return_value is not None else [])
    return cli


_DELISTED = [
    {"symbol": "A", "name": "安捷伦科技", "enname": "AGILENT TECHNOLOGIES, INC.",
     "classify": "EQ", "list_date": "1999-11-18"},
    {"symbol": "AA", "name": "美国铝业", "enname": "ALCOA CORPORATION",
     "classify": "EQ", "list_date": "1951-06-11"},
]

_ETF = [
    {"symbol": "AAA", "name": "Alternative Access First Priority CLO Bond ETF",
     "exchange": "NYSEARCA", "mkt": "107", "list_date": "",
     "fund_type": "债券型", "invest_field": "Fixed Income"},
    {"symbol": "AAAC", "name": "Columbia AAA CLO ETF",
     "exchange": "NYSEARCA", "mkt": "107", "list_date": "2025-12-11",
     "fund_type": "债券型", "invest_field": "Fixed Income"},
]


class TestQueryDelisted:
    def test_passes_params_and_returns_dataframe(self):
        cli = _fake_client(_DELISTED)
        df = cli.intl.query_delisted(classify="EQ", symbol_prefix="A", limit=50)
        assert isinstance(df, pd.DataFrame)
        # 服务端原生序保持（symbol 升序），客户端不重排
        assert list(df["symbol"]) == ["A", "AA"]
        cli.call.assert_called_once_with(
            "intl.query_delisted", classify="EQ", prefix="A", limit=50)

    def test_none_becomes_empty_string_and_defaults(self):
        cli = _fake_client([])
        cli.intl.query_delisted()
        cli.call.assert_called_once_with(
            "intl.query_delisted", classify="", prefix="", limit=200)

    def test_raw_passthrough(self):
        cli = _fake_client(_DELISTED)
        out = cli.intl.query_delisted(limit=2, _raw=True)
        assert isinstance(out, list)
        assert out[0]["classify"] == "EQ"

    def test_empty_result_still_dataframe(self):
        cli = _fake_client([])
        df = cli.intl.query_delisted(classify="NOPE")
        assert isinstance(df, pd.DataFrame)
        assert df.empty


class TestQueryEtfList:
    def test_passes_params_and_returns_dataframe(self):
        cli = _fake_client(_ETF)
        df = cli.intl.query_etf_list(exchange="NYSEARCA", fund_type="债券型",
                                     symbol_prefix="AA", limit=10)
        assert isinstance(df, pd.DataFrame)
        assert list(df["symbol"]) == ["AAA", "AAAC"]
        assert list(df["list_date"]) == ["", "2025-12-11"]  # 空串原样不补
        cli.call.assert_called_once_with(
            "intl.query_etf_list", exchange="NYSEARCA", fund_type="债券型",
            prefix="AA", limit=10)

    def test_none_becomes_empty_string_and_defaults(self):
        cli = _fake_client([])
        cli.intl.query_etf_list()
        cli.call.assert_called_once_with(
            "intl.query_etf_list", exchange="", fund_type="", prefix="",
            limit=200)

    def test_raw_passthrough(self):
        cli = _fake_client(_ETF)
        out = cli.intl.query_etf_list(_raw=True)
        assert isinstance(out, list)
        assert out[1]["mkt"] == "107"
