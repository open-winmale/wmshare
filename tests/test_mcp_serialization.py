"""MCP 序列化边界：DataFrame → JSON 安全行数组 + 时间序列尾部截断。

门面（cli.ns.method）默认返回 DataFrame；MCP 若直接 str(df) 会把 pandas
截断文本预览塞进 data，且 row_count/max_rows 全部失效。这里用假客户端
（不联网）锁定结构、空值处理和截断方向。
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

pd = pytest.importorskip("pandas")

from wmshare.mcp import tools  # noqa: E402
from wmshare.mcp.core import MAX_ROWS, MCPRuntime, success  # noqa: E402


class _FrameClient:
    last_ec_cost = 1

    def __init__(self, payload: Any) -> None:
        self._payload = payload
        self.kline = SimpleNamespace(bars=self._bars)
        self.futures = SimpleNamespace(bars=self._bars, mapping=self._bars)

    def _bars(self, *args: Any, **kwargs: Any) -> Any:
        return self._payload


def _runtime(payload: Any) -> MCPRuntime:
    rt = MCPRuntime(market="cn")
    rt._clients = {("cn", ""): _FrameClient(payload)}
    return rt


def _dates(start: str, periods: int) -> list[str]:
    return [item.strftime("%Y-%m-%d")
            for item in pd.date_range(start, periods=periods, freq="D")]


def test_history_dataframe_becomes_rows() -> None:
    frame = pd.DataFrame([
        {"date": "2026-11-19", "close": 100.0, "volume": 1000},
        {"date": "2026-11-20", "close": 101.0, "volume": 1100},
    ])
    env = tools.history(_runtime(frame), "600519", n=2)
    assert env["ok"] is True
    assert isinstance(env["data"], list)
    assert env["data"][0] == {"date": "2026-11-19", "close": 100.0, "volume": 1000}
    assert env["meta"]["row_count"] == 2
    assert env["meta"]["rows_total"] == 2
    assert env["meta"]["truncated"] is False

    counted = tools.history(_runtime(frame), "600519", n=2, output="count")
    assert counted["data"] is None
    assert counted["meta"]["row_count"] == 2


def test_futures_bars_dataframe_is_json_safe() -> None:
    frame = pd.DataFrame([{
        "sas": "M11", "date": "2026-11-01", "open": 21000.0, "high": None,
        "low": float("nan"), "close": 21535.0, "settle": 21500.0,
        "pre_settle": pd.NaT, "volume": 100, "amount": 2.5,
        "open_interest": 300, "oi_chg": 1, "has_kline": True,
    }])
    env = tools.futures(_runtime(frame), "bars", code="AL.SHF", n=1)
    assert env["ok"] is True
    assert isinstance(env["data"], list)
    row = env["data"][0]
    assert row["date"] == "2026-11-01" and row["close"] == 21535.0
    assert row["low"] is None and row["pre_settle"] is None
    # MCP 结果必须能被严格 JSON（禁止 NaN/Inf 字面量）编码
    json.dumps(env, ensure_ascii=False, allow_nan=False)


def test_time_series_truncation_keeps_latest_rows() -> None:
    dates = _dates("2025-01-01", 250)
    frame = pd.DataFrame({"date": dates, "close": range(250)})
    env = tools.history(_runtime(frame), "600519", n=250, max_rows=3)
    assert [row["date"] for row in env["data"]] == dates[-3:]
    assert env["meta"]["rows_total"] == 250
    assert env["meta"]["row_count"] == 3
    assert env["meta"]["truncated"] is True
    assert "latest 3 rows" in env["meta"]["next_action"]


def test_plain_list_truncation_stays_head() -> None:
    rows = [{"date": f"2026-11-{day:02d}", "close": float(day)}
            for day in range(1, 11)]
    env = tools.history(_runtime(rows), "600519", n=10, max_rows=3)
    assert [row["date"] for row in env["data"]] == [
        "2026-11-01", "2026-11-02", "2026-11-03"]
    assert env["meta"]["rows_total"] == 10
    assert env["meta"]["truncated"] is True
    assert "latest" not in env["meta"]["next_action"]


def test_nested_dataframe_in_dict_and_blocks() -> None:
    dates = _dates("2026-10-01", 5)
    frame = pd.DataFrame({"date": dates, "value": range(5)})
    runtime = MCPRuntime()
    env = success(runtime, {"series": frame}, max_rows=2)
    assert [row["date"] for row in env["data"]["series"]] == dates[-2:]
    assert env["meta"]["truncated"] is True

    blocked = success(runtime, {"symbol": "600519", "blocks": {"bars": frame}},
                      max_rows=2)
    assert [row["date"] for row in blocked["data"]["blocks"]["bars"]] == dates[-2:]


def test_call_api_dataframe_route_becomes_rows() -> None:
    frame = pd.DataFrame([
        {"date": "2026-11-19", "close": 100.0},
        {"date": "2026-11-20", "close": 101.0},
    ])
    env = tools.call(_runtime(frame), "kline.bars", {"symbol": "600519"},
                     mode="api")
    assert env["ok"] is True
    assert isinstance(env["data"], list)
    assert env["data"][-1] == {"date": "2026-11-20", "close": 101.0}
    assert env["meta"]["row_count"] == 2


def test_blocks_keep_symbol_at_top_level() -> None:
    """company 形态：symbol 必须留在顶层，blocks 里只有块。

    曾经的缺陷：_limit_tree 用 ``{"symbol": data.get("symbol")}`` 起手装块，
    于是 symbol 被搬进 blocks——_row_count 把它当一行（每次多报 1），
    _summary 的 block_row_counts 里出现伪块 ``symbol``。
    """
    dates = _dates("2026-11-01", 5)
    frame = pd.DataFrame({"date": dates, "value": range(5)})
    env = success(MCPRuntime(), {"symbol": "600519", "blocks": {"bars": frame}},
                  max_rows=2)

    assert env["data"]["symbol"] == "600519"
    assert "symbol" not in env["data"]["blocks"]
    assert [row["date"] for row in env["data"]["blocks"]["bars"]] == dates[-2:]
    # row_count 是「展示行数」：2 行，不是 2 行 + 伪 symbol 行
    assert env["meta"]["row_count"] == 2
    assert env["meta"]["rows_total"] == 5

    summary = success(MCPRuntime(), {"symbol": "600519", "blocks": {"bars": frame}},
                      max_rows=2, output="summary")
    assert "symbol" not in summary["data"]["block_row_counts"]
    assert summary["data"]["block_row_counts"]["bars"] == 5


def test_time_series_tail_survives_nat_tokens() -> None:
    """date 列中间夹 NaT 时仍判为时间序列（尾部截断不退化）。

    NaT 在 str() 下变成字面量 "NaT"，若不过滤会让排序判定失败 →
    静默退回头部截断，即时间序列拿到最旧的一段。
    """
    dates = _dates("2026-11-01", 5)
    dates[2] = None
    frame = pd.DataFrame({"date": dates, "close": range(5)})
    env = tools.history(_runtime(frame), "600519", n=5, max_rows=2)
    shown = [row["date"] for row in env["data"]]
    # 保留最新一段（倒数两行），而不是最旧两行
    assert shown == [dates[-2], dates[-1]]
    assert env["meta"]["truncated"] is True


def _minute_hms() -> list[str]:
    """真实 A 股分时的 241 个分钟标签（0930..1130 + 1301..1500）。"""
    hms = [f"09{m:02d}" for m in range(30, 60)]
    hms += [f"10{m:02d}" for m in range(0, 60)]
    hms += [f"11{m:02d}" for m in range(0, 31)]
    hms += [f"13{m:02d}" for m in range(1, 60)]
    hms += [f"14{m:02d}" for m in range(0, 60)]
    hms.append("1500")
    return hms


def test_min_bars_dict_list_keeps_latest_buckets() -> None:
    """分时包 dict 内的 ``bars`` 是**普通 list**（不走 DataFrame），但必须按时间
    序列尾部保留——241 桶被 MAX_ROWS=200 头部截断会丢掉整个下午（只回
    09:30..13:44），而分时数据的最新时段恰恰是尾盘。

    2026-11-30 修：初版方案想改 ``_time_series_tail`` 认 list，那会波及所有
    dict 内列表（holdertrade.rows 等），属行为回退；改为 ``_TAIL_LIST_KEYS``
    显式键名白名单，精确锁定 ``bars``。
    """
    hms = _minute_hms()
    assert len(hms) == 241
    bars = [{"hm": hm, "close": 10.0, "volume": float(i + 1)}
            for i, hm in enumerate(hms)]
    pkg = {"trading_day": "2026-11-30", "updated_at": "2026-11-30 15:48:24",
           "bar_n": len(bars), "bars": bars}
    env = success(MCPRuntime(), pkg, max_rows=200)
    shown = env["data"]["bars"]
    assert len(shown) == 200
    # 尾部保留：末桶必须是当日收盘 1500，而非 13:44
    assert shown[-1]["hm"] == "1500"
    assert shown[0]["hm"] == hms[-200]
    assert env["meta"]["truncated"] is True
    # 该场景的 next_action 必须**可执行**：对定长单日包「缩小查询范围」无意义；
    # 且默认已在 MAX_ROWS=200，此时再劝「提高 max_rows」是无解建议（241 > 200
    # 硬上限）——必须改指全量的真正出口（SDK 门面）。
    action = env["meta"]["next_action"]
    assert "narrow include" not in action
    assert "increase max_rows" not in action
    assert f"hard per-call cap {MAX_ROWS}" in action
    assert "cli.kline.min_bars" in action


def test_min_bars_next_action_asks_for_more_rows_below_cap() -> None:
    """分档：max_rows 未到上限时仍应给出「提高 max_rows」这一可执行动作。"""
    bars = [{"hm": hm, "close": 10.0} for hm in _minute_hms()]
    pkg = {"trading_day": "2026-11-30", "bar_n": len(bars), "bars": bars}
    env = success(MCPRuntime(), pkg, max_rows=50)
    action = env["meta"]["next_action"]
    assert "increase max_rows" in action
    assert f"cap {MAX_ROWS}" in action
    assert "narrow include" not in action


def test_dict_rows_list_still_head_truncated() -> None:
    """负例：``_TAIL_LIST_KEYS`` 白名单只认 ``bars``——其他 dict 内列表
    （holdertrade/by_date 的行数组、blocktrade 等）必须保持头部截断语义，
    不能被误伤成尾部保留。"""
    rows = [{"stock_code": f"{i:06d}", "change_shares": float(i)}
            for i in range(250)]
    env = success(MCPRuntime(), {"rows": rows}, max_rows=200)
    shown = env["data"]["rows"]
    assert len(shown) == 200
    assert shown[0]["stock_code"] == "000000"
    assert shown[-1]["stock_code"] == "000199"
    assert env["meta"]["truncated"] is True
    assert "narrow include" in env["meta"]["next_action"]


def test_bars_key_under_200_not_truncated() -> None:
    """边界：不超过 max_rows 时不截断、不标 truncated（不被白名单误导）。"""
    bars = [{"hm": f"{900 + i:04d}", "close": 10.0} for i in range(50)]
    env = success(MCPRuntime(), {"bars": bars}, max_rows=200)
    assert len(env["data"]["bars"]) == 50
    assert env["meta"]["truncated"] is False
