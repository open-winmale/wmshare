"""futures.holding 门面测试：exchange/offset 扩列与排序合同（mock 传输，不联网）。"""
import pytest

from wmshare.catalog import load
from wmshare.client import Client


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
                return {"success": True,
                        "data": {"result": self._cls.result}}

        R._cls = self
        return R()


def _client():
    return Client(base_url="https://t.example", client_id="i", client_secret="s",
                  market="cn", catalog=load(), session=FakeSession())


def _row(day, contract, broker, vol, exchange="SHFE", **kw):
    row = {"date": day, "contract": contract, "exchange": exchange,
           "broker": broker, "vol": vol, "vol_chg": 1, "long_hld": 10,
           "long_chg": 0, "short_hld": 8, "short_chg": -1}
    row.update(kw)
    return row


def _xs(cli: Client) -> str:
    return [c for c in cli.session.calls
            if c["url"].endswith("/xs/eval")][-1]["json"]["xs_lines"][0]


def test_holding_payload_emits_catalog_order():
    cli = _client()
    cli.session.result = [_row("20250106", "A2701", "会员A", 100)]
    cli.futures.holding(date="20250106", contract="A2701", exchange="DCE",
                        limit=500, offset=10)
    # 目录参数序 [date, contract, limit, exchange, offset]——旧 3 位置调用兼容
    assert _xs(cli) == 'return futures.holding("20250106", "A2701", 500, "DCE", 10)'
    cli.futures.holding()
    # 缺省串参按 "" 发射（脚本侧 holding_date("")/DEFAULT 合同兜底）
    assert _xs(cli) == 'return futures.holding("", "", 200, "", 0)'


def test_holding_exchange_column_and_attrs():
    cli = _client()
    cli.session.result = [_row("20250106", "A2701", "会员A", 100),
                          _row("20250106", "A2701", "会员B", 90)]
    df = cli.futures.holding(contract="A2701", limit=200, offset=0)
    assert list(df.columns) == ["date", "contract", "exchange", "broker", "vol",
                                "vol_chg", "long_hld", "long_chg", "short_hld",
                                "short_chg"]
    assert df.attrs["truncated"] is False and df.attrs["offset"] == 0
    # 给 contract：服务端 vol 降序原样返回（SDK 不重排）
    assert list(df["broker"]) == ["会员A", "会员B"]


def test_holding_sdk_sorts_contract_vol_when_unfiltered():
    cli = _client()
    # 上游顺序故意乱：全市场（不给 contract）由 SDK 按 (contract asc, vol desc) 稳定排序
    cli.session.result = [
        _row("20250106", "RB2510", "会员X", 500, exchange="SHFE"),
        _row("20250106", "A2701", "会员A", 100, exchange="DCE"),
        _row("20250106", "RB2510", "会员Y", 700, exchange="SHFE"),
    ]
    df = cli.futures.holding(limit=200)
    assert list(df["contract"]) == ["A2701", "RB2510", "RB2510"]
    assert list(df["broker"]) == ["会员A", "会员Y", "会员X"]
    assert df.attrs["offset"] == 0


def test_holding_truncated_flag():
    cli = _client()
    cli.session.result = [_row("20250106", "A2701", f"会员{i}", i) for i in range(200)]
    df = cli.futures.holding(contract="A2701", limit=200)
    assert df.attrs["truncated"] is True
    df2 = cli.futures.holding(contract="A2701", limit=500)
    assert df2.attrs["truncated"] is False


def test_holding_positional_backcompat():
    # 旧 3 位置调用 holding(date, contract, limit)：limit 必须绑第 3 位（生产 §5
    # 验收实证曾因门面序 exchange 第 3 位而错位——修正为与目录/服务端同序）
    cli = _client()
    cli.session.result = [_row("20250106", "A2701", "会员A", 100)]
    cli.futures.holding("20250106", "A2701", 20)
    assert _xs(cli) == 'return futures.holding("20250106", "A2701", 20, "", 0)'
    cli.futures.holding("20250106", "A2701", 20, "DCE")
    assert _xs(cli) == 'return futures.holding("20250106", "A2701", 20, "DCE", 0)'
