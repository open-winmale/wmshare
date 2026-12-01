"""cli.backtest.run：取数、切片、参数校验与注册（mock 传输，不联网）。"""
from __future__ import annotations

import copy
import datetime as dt
import re

import pytest

from wmshare import DataError, UsageError
from wmshare.api import (
    BacktestApi,
    COMPOSITE_METHODS,
    FRIENDLY_INDEX,
    FRIENDLY_NAMESPACES,
)
from wmshare.catalog import load
from wmshare.client import Client

CLOSES = [10.0] * 6 + [12.0, 12.0] + [8.0] * 4


def _rows(closes=None):
    closes = CLOSES if closes is None else closes
    day = dt.date(2024, 1, 1)
    return [{"date": (day + dt.timedelta(days=i)).isoformat(), "open": c, "high": c + 1,
             "low": c - 1, "close": c, "volume": 100_000.0}
            for i, c in enumerate(closes)]


class FakeSession:
    """按请求内容路由预置结果：含 HIST_STATS 的请求回估值序列（dict），其余回 K 线。

    2026-11-24 起回测改「区间锚点分页」会多次取 K 线，按调用顺序喂数据会错位；
    内容路由 + 深拷贝（单位换算就地修改，同一对象复用会重复 ×100）更贴近真实网关。
    """

    def __init__(self, results):
        self.calls = []
        self.results = list(results)

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json})

        class R:
            status_code = 200
            text = "{}"
            headers = {}

            def raise_for_status(self):
                pass

            def json(self):
                if url.endswith("/v1/oauth/token"):
                    return {"data": {"access_token": "tok", "expires_in": 3600}}
                xs = " ".join((json or {}).get("xs_lines") or [])
                lists = [r for r in self._results if isinstance(r, list)]
                dicts = [r for r in self._results if not isinstance(r, list)]
                if "HIST_STATS" in xs and dicts:
                    result = dicts[0]
                elif lists:
                    result = lists[0]
                else:
                    result = dicts[0] if dicts else []
                return {"success": True,
                        "data": {"result": copy.deepcopy(result)}}

        R._results = self.results
        return R()


def _client(*results, **kw):
    session = FakeSession(results or (_rows(),))
    return Client(base_url="https://t.example", client_id="i", client_secret="s",
                  catalog=load(), session=session, **kw)


def _eval_calls(cli):
    return [c["json"] for c in cli.session.calls if c["url"].endswith("/xs/eval")]


def _last_json(cli):
    return _eval_calls(cli)[-1]


def _ts(day: str) -> int:
    """日期 → 交易所本地零点（+08:00）的 unix 秒，与 hist_stats 的 series 同口径。"""
    return int(dt.datetime.fromisoformat(day).replace(
        tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp())


def test_begin_required():
    """按需取数（2026-12-01）：不传 begin 显式报错，不回拉全历史。"""
    cli = _client(max_limit=None)
    with pytest.raises(UsageError, match="begin 必传"):
        cli.backtest.run("600519", fast=2, slow=3)


def test_run_fetches_span_and_returns_trades():
    cli = _client(max_limit=None)
    res = cli.backtest.run("600519", fast=2, slow=3, begin="1991-01-01")
    lines = _last_json(cli)["xs_lines"]
    # 全历史走区间锚点分页（2026-11-24：单次窗口上限 1000，全历史必须分页）
    assert any("kline.query_at_anchor_adj" in ln for ln in lines)
    assert any("qfq" in ln for ln in lines)
    # 每片根数不超过服务端上限 1000
    nums = [int(m) for ln in lines
            for m in re.findall(r"query_at_anchor_adj\([^,]+, (\d+)", ln)]
    assert nums and max(nums) <= 1000
    assert _last_json(cli)["symbol"] == "600519"
    assert res["symbol"] == "600519"
    assert res["trades"] and res["trades"][0]["side"] == "buy"
    assert res["summary"]["n_trades"] >= 1
    assert set(res) == {"symbol", "rule", "period", "trades", "summary", "equity",
                        "caliber", "warnings"}


def test_begin_end_sliced_locally():
    rows = _rows()
    cli = _client(rows, max_limit=None)
    res = cli.backtest.run("600519", fast=2, slow=3,
                           begin=rows[2]["date"], end=rows[9]["date"])
    assert res["period"]["start"] == rows[2]["date"]
    assert res["period"]["end"] == rows[9]["date"]
    assert res["period"]["bars"] == 8
    # 仍然只发一次取数请求（区间在本地切，不用 begin/end 参数）
    assert len([c for c in cli.session.calls if c["url"].endswith("/xs/eval")]) == 1


def test_window_reduces_fetch_size():
    """给区间只取区间内的行（EC 按请求行数计费）：请求的窗口边界与区间一致。"""
    rows = _rows()
    cli = _client(rows, max_limit=None)
    cli.backtest.run("600519", fast=2, slow=3, begin=rows[0]["date"], end=rows[-1]["date"])
    line = next(ln for ln in _last_json(cli)["xs_lines"]
                if "kline.query_at_anchor_adj" in ln)
    assert rows[-1]["date"] in line          # 右端锚在区间 end
    match = re.search(r"query_at_anchor_adj\([^,]+, (\d+)", line)
    assert match and int(match.group(1)) <= 1000


def test_long_span_works_with_default_max_limit():
    """默认 max_limit=500 也能取长区间（2026-11-24 起不再需要 max_limit=None）：
    每片 ≤500，多片拼接。"""
    rows = _rows()
    cli = _client(rows)                       # 默认 max_limit=500
    res = cli.backtest.run("600519", fast=2, slow=3, begin="1991-01-01")
    assert res["symbol"] == "600519"
    evals = _eval_calls(cli)
    assert len(evals) > 1                     # 全历史分多片
    for ev in evals:
        for ln in ev["xs_lines"]:
            m = re.search(r"query_at_anchor_adj\([^,]+, (\d+)", ln)
            if m:
                assert int(m.group(1)) <= 500


def test_empty_rows_raise_data_error():
    cli = _client([], max_limit=None)
    with pytest.raises(DataError, match="没有日 K"):
        cli.backtest.run("600519", begin="1991-01-01")


def test_short_window_error():
    rows = _rows()
    cli = _client(rows, max_limit=None)
    with pytest.raises(UsageError, match="至少需要"):
        cli.backtest.run("600519", fast=2, slow=3,
                         begin=rows[0]["date"], end=rows[3]["date"])


def test_invalid_params():
    cli = _client(max_limit=None)
    with pytest.raises(UsageError, match="周期不合法"):
        cli.backtest.run("600519", fast=20, slow=5, begin="1991-01-01")
    with pytest.raises(UsageError, match="begin 必传"):
        cli.backtest.run("600519", fast=2, slow=3)
    with pytest.raises(UsageError, match="YYYY-MM-DD"):
        cli.backtest.run("600519", begin="2024/01/01", end="2024-02-01")


def test_unadjusted_warns():
    cli = _client(max_limit=None)
    res = cli.backtest.run("600519", fast=2, slow=3, adj=None, begin="1991-01-01")
    assert any("未复权" in w for w in res["warnings"])


def test_registered_as_composite():
    assert COMPOSITE_METHODS["backtest"] == {"run"}
    assert "backtest" in FRIENDLY_NAMESPACES
    assert not [row for row in FRIENDLY_INDEX if row[1] == "backtest"]


def test_pe_rule_fetches_hist_stats_and_trades():
    rows = _rows()
    series = [[_ts(r["date"]), 18.0 if i < 3 else 45.0] for i, r in enumerate(rows)]
    cli = _client(rows, {"series": series}, max_limit=None)
    res = cli.backtest.run("600519", rule="pe", buy=20, sell=40, begin="1991-01-01")
    calls = _eval_calls(cli)
    hist = [c for c in calls
            if any('HIST_STATS("3y", "pe")' in ln for ln in c["xs_lines"])]
    assert len(hist) == 1 and calls[-1] is hist[0]   # 估值序列只取一次且在最后
    assert res["rule"] == "pe(buy=20, sell=40)"
    assert res["caliber"]["valuation"] == {"metric": "pe", "window": "3y"}
    assert [t["side"] for t in res["trades"]] == ["buy", "sell"]
    assert res["trades"][0]["reason"] == "买点" and res["trades"][1]["reason"] == "卖点"


def test_pe_rule_trims_bars_before_valuation():
    rows = _rows()
    series = [[_ts(r["date"]), 18.0] for r in rows[4:]]
    cli = _client(rows, {"series": series}, max_limit=None)
    res = cli.backtest.run("600519", rule="pe", buy=20, sell=40, begin="1991-01-01")
    assert res["period"]["start"] == rows[4]["date"]
    assert any("更早的 4 根已剔除" in w for w in res["warnings"])


def test_pe_rule_requires_thresholds():
    cli = _client(max_limit=None)
    with pytest.raises(UsageError, match="需要 buy/sell"):
        cli.backtest.run("600519", rule="pe", buy=20, begin="1991-01-01")
    with pytest.raises(UsageError, match="0 < buy < sell"):
        cli.backtest.run("600519", rule="pe", buy=40, sell=20, begin="1991-01-01")


def test_pe_rule_without_overlap():
    series = [[_ts("2030-01-02"), 18.0]]
    cli = _client(_rows(), {"series": series}, max_limit=None)
    with pytest.raises(DataError, match="没有重叠"):
        cli.backtest.run("600519", rule="pe", buy=20, sell=40, begin="1991-01-01")


def test_pe_rule_empty_series():
    cli = _client(_rows(), {"series": []}, max_limit=None)
    with pytest.raises(DataError, match="没有 PE 历史序列"):
        cli.backtest.run("600519", rule="pe", buy=20, sell=40, begin="1991-01-01")


def test_bad_rule_and_ma_alias():
    cli = _client(max_limit=None)
    with pytest.raises(UsageError, match="rule 只支持"):
        cli.backtest.run("600519", rule="roe", begin="1991-01-01")
    res = cli.backtest.run("600519", rule="ma", fast=2, slow=3, begin="1991-01-01")
    assert res["rule"] == "ma_cross(fast=2, slow=3)"


def test_public_surface_is_cli_facade():
    """公开入口是 cli.backtest 门面（1.16.0 注册），wmshare.backtest 只是纯计算内核。"""
    import inspect

    import wmshare
    import wmshare.backtest as kernel

    from replay_client import replay_client
    cli = replay_client()
    assert "backtest" in dir(cli), "cli 命名空间缺 backtest（门面未暴露）"
    sig = inspect.signature(BacktestApi.run)
    assert {"rule", "buy", "sell", "fast", "slow", "begin", "end", "cash", "adj"} <= \
        set(sig.parameters), "BacktestApi.run 签名与文档不一致"
    for name in ("run_backtest", "ma_cross_signals", "valuation_signals",
                 "valuation_by_date"):
        assert callable(getattr(kernel, name)), f"纯内核缺 {name}"
