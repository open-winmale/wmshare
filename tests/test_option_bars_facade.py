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


def test_bars_czce_pre_close_sentinel_resolved():
    """批 4E P3-2：CZCE 域 pre_close 0.0 哨兵读侧消解为 None；其余所真 0 保留。"""
    cli = _client()
    cli.session.result = [_row("20260331", pre_close=0.0, exchange="CZCE")]
    df = cli.option.bars("UR705P1920.CZCE", limit=20)
    import pandas as pd

    assert df["pre_close"].iloc[0] is None or pd.isna(df["pre_close"].iloc[0])
    # 其余所 pre_close=0.0 是真值（库内与哨兵同形），不消解
    cli2 = _client()
    cli2.session.result = [_row("20260331", pre_close=0.0, exchange="SSE")]
    df2 = cli2.option.bars("10004567.SH", limit=20)
    assert df2["pre_close"].iloc[0] == 0.0
    # 非负真值同样保留
    cli3 = _client()
    cli3.session.result = [_row("20260331", pre_close=12.5, exchange="CZCE")]
    df3 = cli3.option.bars("UR705P1920.CZCE", limit=20)
    assert df3["pre_close"].iloc[0] == 12.5
    # _raw 原始口径不受守卫影响（哨兵如实透出）
    cli4 = _client()
    cli4.session.result = [_row("20260331", pre_close=0.0, exchange="CZCE")]
    raw = cli4.option.bars("UR705P1920.CZCE", limit=20, _raw=True)
    assert raw[0]["pre_close"] == 0.0


def test_bars_single_sided_range_rejected():
    """D4②/P3-1（2026-12-26）：begin/end 须成对——单边前置 Fail-Fast 零 EC。

    目录 yaml 早已声明「begin 须与 end 成对」，此前 SDK 与 script 都没实现，
    服务端把单边当开区间静默执行且读放大 2 倍。此处锁客户端前置守卫。
    """
    import pytest

    from wmshare.errors import UsageError

    cli = _client()
    with pytest.raises(UsageError) as exc:
        cli.option.bars("10004567.SH", limit=20, begin="2026-01-01")
    assert exc.value.code == "range"
    with pytest.raises(UsageError) as exc2:
        cli.option.bars("10004567.SH", limit=20, end="2026-03-31")
    assert exc2.value.code == "range"
    # 零请求：守卫在发请求前（无 /xs/eval 调用）
    assert not any(c["url"].endswith("/xs/eval") for c in cli.session.calls)
    # 成对/全缺省均放行
    cli.session.result = [_row("20260105")]
    cli.option.bars("10004567.SH", limit=20, begin="2026-01-01", end="2026-03-31")
    cli.option.bars("10004567.SH", limit=20)

