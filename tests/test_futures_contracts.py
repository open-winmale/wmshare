"""futures.contracts 友好 API 的离线契约测试（mock 传输，不联网）。"""
import pandas as pd

from wmshare.api import FuturesApi
from wmshare.catalog import load
from wmshare.client import Client

_COLS = list(FuturesApi._CONTRACT_COLUMNS)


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


def _row(contract_code="A1701.DCE"):
    return {
        "contract_code": contract_code, "symbol": "DCE.A1701", "exchange": "DCE",
        "name": "豆一1701", "fut_code": "A", "multiplier": 10.0,
        "trade_unit": "吨/手", "per_unit": 1.0, "quote_unit": "元/吨",
        "quote_unit_desc": "元/吨", "d_mode_desc": "实物交割",
        "list_date": "2015-07-15", "delist_date": "2017-01-16",
        "d_month": "201701", "last_ddate": "2017-01-19",
        "trade_time_desc": "夜盘21:00-23:00，日盘9:00-15:00",
    }


def _xs(cli: Client) -> str:
    return [x for x in cli.session.calls
            if x["url"].endswith("/xs/eval")][-1]["json"]["xs_lines"][0]


def test_contracts_dataframe_columns_and_attrs():
    cli = _client()
    cli.session.result = [_row(), {**_row("CU2601.SHF"), "symbol": "SHFE.CU2601"}]
    df = cli.futures.contracts(limit=2, offset=0)
    assert list(df.columns) == _COLS
    assert df["contract_code"].tolist() == ["A1701.DCE", "CU2601.SHF"]
    assert df.attrs["truncated"] is True
    assert df.attrs["offset"] == 0


def test_contracts_raw_and_empty_frame():
    cli = _client()
    cli.session.result = [_row()]
    raw = cli.futures.contracts(contract_code="A1701.DCE", limit=1, _raw=True)
    assert raw == [_row()]
    assert isinstance(raw, list)

    cli.session.result = []
    empty = cli.futures.contracts(limit=5, offset=10)
    assert isinstance(empty, pd.DataFrame)
    assert empty.empty
    assert list(empty.columns) == _COLS
    assert empty.attrs["truncated"] is False
    assert empty.attrs["offset"] == 10


def test_contracts_call_payload_passthrough():
    cli = _client()
    cli.session.result = []
    cli.futures.contracts(contract_code="A1701.DCE", exchange="DCE",
                          active_on="2017-01-16", include_delisted=False,
                          limit=2, offset=3)
    xs = _xs(cli)
    assert xs.startswith('return futures.contracts("A1701.DCE", "DCE", ')
    assert '2017-01-16' in xs and "false, 2, 3" in xs
