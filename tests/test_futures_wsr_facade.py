"""futures.wsr 门面测试：仓库级仓单日报合同（mock 传输，不联网）。"""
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


def _row(warehouse, vol, **kw):
    row = {"date": "20261222", "symbol": "CU", "fut_name": "铜",
           "warehouse": warehouse, "wh_id": "W001", "pre_vol": vol,
           "vol": vol, "vol_chg": 0, "area": "上海", "year": "", "grade": "",
           "brand": "", "place": "", "pd": 0, "is_ct": "0", "unit": "吨",
           "exchange": "SHFE", "fore_vol": ""}
    row.update(kw)
    return row


def _xs(cli: Client) -> str:
    return [c for c in cli.session.calls
            if c["url"].endswith("/xs/eval")][-1]["json"]["xs_lines"][0]


def test_wsr_payload_emits_catalog_order():
    cli = _client()
    cli.session.result = [_row("上海裕强", 4960)]
    cli.futures.wsr(symbol="CU", date="20261222", exchange="SHFE",
                    limit=500, offset=10)
    # 目录参数序 [symbol, date, limit, exchange, offset]（symbol 首位——平台
    # 命名合同；数值参数后置——位置实参安全）
    assert _xs(cli) == 'return futures.wsr("CU", "20261222", 500, "SHFE", 10)'
    cli.futures.wsr()
    assert _xs(cli) == 'return futures.wsr("", "", 200, "", 0)'


def test_wsr_positional_backcompat_free_shape():
    # 位置实参序与目录序一致（批 1 门面序错位教训同类预防）
    cli = _client()
    cli.session.result = [_row("上海裕强", 4960)]
    cli.futures.wsr("CU")
    assert _xs(cli) == 'return futures.wsr("CU", "", 200, "", 0)'
    cli.futures.wsr("CU", "20261222", 10, "SHFE")
    assert _xs(cli) == 'return futures.wsr("CU", "20261222", 10, "SHFE", 0)'


def test_wsr_row_shape_18_columns_and_attrs():
    cli = _client()
    cli.session.result = [_row("上海裕强", 4960), _row("中储吴淞", 0)]
    df = cli.futures.wsr(symbol="CU", limit=200)
    assert list(df.columns) == ["date", "symbol", "fut_name", "warehouse",
                                "wh_id", "pre_vol", "vol", "vol_chg", "area",
                                "year", "grade", "brand", "place", "pd",
                                "is_ct", "unit", "exchange", "fore_vol"]
    assert df.attrs["truncated"] is False and df.attrs["offset"] == 0


def test_wsr_keeps_upstream_order_no_sort():
    # 排序合同：仓库行无自然全序——保持上游仓库名序（不做 SDK 排序）
    cli = _client()
    cli.session.result = [_row("浙江康运", 25), _row("上海裕强", 4960),
                          _row("中储吴淞", 0)]
    df = cli.futures.wsr(symbol="ZN")
    assert list(df["warehouse"]) == ["浙江康运", "上海裕强", "中储吴淞"]


def test_wsr_truncated_flag():
    cli = _client()
    cli.session.result = [_row(f"仓{i}", i) for i in range(200)]
    df = cli.futures.wsr(symbol="CU", limit=200)
    assert df.attrs["truncated"] is True
    df2 = cli.futures.wsr(symbol="CU", limit=500)
    assert df2.attrs["truncated"] is False
