"""option.bars 门面测试：begin/end 区间扩参与旧位置调用兼容（mock 传输，不联网）。

批 4（2026-12-24）：begin/end 追加在 limit 之后（keyword 兼容，旧 2 位置调用
零破坏——批 1 门面序教训）；行增 pre_close/exchange（additive，投影侧透出）。
"""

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


def _row(day, close=100.0, **kw):
    # 模拟服务端 fmt_bars 输出形态（date=ISO；存储新→旧由门面翻旧→新）
    row = {"date": f"{day[:4]}-{day[4:6]}-{day[6:]}", "open": close,
           "high": close, "low": close, "close": close, "pre_settle": close,
           "settle": close, "vol": 10, "amount": 1_000.0, "oi": 20,
           "pre_close": close, "exchange": "SSE"}
    row.update(kw)
    return row


def _xs(cli: Client) -> str:
    # option 域非预载（init.xs require 先行）；调用行形态 `__r := option.bars(...)`，
    # 缺省参（begin/end 为 ""）整体省略不发射
    lines: list[str] = []
    for c in cli.session.calls:
        if c["url"].endswith("/xs/eval"):
            lines.extend(c["json"].get("xs_lines") or [])
    return [x for x in lines if "__r := option.bars" in x][-1]


def test_bars_payload_emits_catalog_order():
    cli = _client()
    cli.session.result = [_row("20260331"), _row("20260105")]
    cli.option.bars("10004567.SH", limit=20, begin="2026-01-01",
                    end="2026-03-31")
    # 目录参数序 [contract, limit, begin, end]——区间随位置发射
    assert _xs(cli) == ('__r := option.bars("10004567.SH", 20, '
                        '"2026-01-01", "2026-03-31")')


def test_bars_old_positional_untouched():
    cli = _client()
    cli.session.result = [_row("20260105")]
    cli.option.bars("10004567.SH", 20)
    # 旧 2 位置调用兼容：缺省 begin/end 按 "" 占位发射（同 holding 缺省串参合同）
    assert _xs(cli) == '__r := option.bars("10004567.SH", 20, "", "")'
    cli.option.bars("m2405-C-3000.DCE")
    assert _xs(cli) == '__r := option.bars("m2405-C-3000.DCE", 120, "", "")'


def test_bars_rows_sorted_and_new_columns():
    cli = _client()
    cli.session.result = [_row("20260331"), _row("20260105")]
    df = cli.option.bars("10004567.SH", limit=20)
    assert list(df["date"]) == ["2026-01-05", "2026-03-31"]  # 门面统一 date 升序
    assert "pre_close" in df.columns and "exchange" in df.columns
    assert df["exchange"].iloc[0] == "SSE"


def test_bars_catalog_params_declared():
    cat = load()
    fn = cat.function("option.bars")
    names = [p["name"] for p in fn["params"]]
    assert names == ["contract", "limit", "begin", "end"]
    assert fn["ranges"]["pre_close"] == [0, 1.0e5]
