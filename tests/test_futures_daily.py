"""futures.daily 友好 API 的离线契约测试（mock 传输，不联网）。"""
import pandas as pd

from wmshare.api import FuturesApi
from wmshare.catalog import load
from wmshare.client import Client

_COLS = list(FuturesApi._DAILY_COLUMNS)


class FakeSession:
    def __init__(self):
        self.calls = []
        self.result = []

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json})

        class R:
            status_code = 200
            text = "{}"

            def raise_for_status(self):
                pass

            def json(self):
                if url.endswith("/v1/oauth/token"):
                    return {"data": {"access_token": "tok-1", "expires_in": 3600}}
                return {"success": True, "data": {"result": self._cls.result}}

        R._cls = self
        return R()


def _client():
    return Client(base_url="https://t.example", client_id="i", client_secret="s",
                  catalog=load(), session=FakeSession())


def _row(code="CU1811.SHF", day="2018-11-13"):
    return {
        "contract_code": code, "trade_date": day, "pre_close": 48900.0,
        "pre_settle": 49030.0, "open": 48910.0, "high": 49040.0, "low": 48700.0,
        "close": 49030.0, "settle": 48830.0, "change1": 0.0, "change2": -200.0,
        "volume": 17270.0, "amount": 421721.7, "open_interest": 16110.0,
        "oi_chg": -6830.0,
    }


def _xs(cli: Client) -> str:
    return [c for c in cli.session.calls
            if c["url"].endswith("/xs/eval")][-1]["json"]["xs_lines"][0]


def test_daily_dataframe_columns_sorted_and_attrs():
    cli = _client()
    cli.session.result = [
        _row("RB1901.SHF", "2018-11-14"), _row("CU1811.SHF", "2018-11-14"),
        _row("CU1811.SHF", "2018-11-13"),
    ]
    df = cli.futures.daily(limit=3, offset=0)
    assert list(df.columns) == _COLS
    # 门面按 (trade_date, contract_code) 稳定排序
    assert list(df["trade_date"]) == ["2018-11-13", "2018-11-14", "2018-11-14"]
    assert list(df["contract_code"]) == ["CU1811.SHF", "CU1811.SHF", "RB1901.SHF"]
    assert df.attrs["truncated"] is True
    assert df.attrs["offset"] == 0


def test_daily_raw_and_empty_frame():
    cli = _client()
    cli.session.result = [_row()]
    raw = cli.futures.daily(contract_code="CU1811.SHF", limit=1, _raw=True)
    assert raw == [_row()]
    assert isinstance(raw, list)

    cli.session.result = []
    empty = cli.futures.daily(trade_date="2018-11-13", limit=5, offset=10)
    assert isinstance(empty, pd.DataFrame)
    assert empty.empty
    assert list(empty.columns) == _COLS
    assert empty.attrs["truncated"] is False
    assert empty.attrs["offset"] == 10


def test_daily_call_payload_passthrough():
    cli = _client()
    cli.session.result = []
    cli.futures.daily(contract_code="CU1811.SHF", trade_date="2018-11-13",
                      exchange="SHFE", limit=2, offset=3)
    xs = _xs(cli)
    assert xs.startswith('return futures.daily("CU1811.SHF", "2018-11-13", "SHFE"')
    assert "2, 3)" in xs
