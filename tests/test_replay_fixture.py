"""离线回放夹具完整性合同：数据字节锚、加载校验、显式不支持语义。

demo 模式已于 3.0.0 移除；tests/fixtures/replay_data.json 是冻结的测试夹具，
字节级锚定防止无意改动（夹具坏了 CI 会假绿，宁红勿假）。
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import pytest
from replay_client import load_replay_snapshot, replay_client

from wmshare.errors import UsageError

REPO = Path(__file__).resolve().parents[1]

# 字节级锚：CI 是干净 checkout，快照数据被改动即红；若确为有意更新，
# 须同步本常量并复核 content_hash。（2026-12-17：valuation.daily_basic/_multi
# 罐头回填——api_pack_samples 2026-12-05 真实拍摄转存，见 _valuation_daily_basic）
REPLAY_DATA_SHA256 = (
    "d44f045d450f96fb27f9e5114478006f3a6c11dcb4aaf857c01d9ce124a2e3c9"
)


def test_replay_data_file_is_untouched():
    rel = "tests/fixtures/replay_data.json"
    digest = hashlib.sha256((REPO / rel).read_bytes()).hexdigest()
    assert digest == REPLAY_DATA_SHA256, (
        "回放夹具数据字节发生变化；若确为有意更新，须同步本常量并复核 content_hash")


def test_load_replay_snapshot_passes_validation():
    doc = load_replay_snapshot()
    assert doc["as_of"] == "2026-11-19"
    assert doc["market"] == "cn"
    assert doc["data"]["universe"]


def test_unbacked_call_raises_replay_unsupported():
    cli = replay_client()
    # 4.51.0 起 segments 等命名空间已有实拍罐头；没有拍到的门面方法仍必须
    # 可点出并显式报错（同签名垫片），不能退化成 AttributeError 或空结果。
    with pytest.raises(UsageError) as ei:
        cli.segments.not_a_real_method("600519")
    assert ei.value.code == "replay_unsupported"
    assert "functions_by_domain" in str(ei.value)
    assert "Client.from_env()" in str(ei.value)


def test_unknown_symbol_raises_replay_symbol():
    cli = replay_client()
    with pytest.raises(UsageError) as ei:
        cli.kline.bars("999999", n=5)
    assert ei.value.code == "replay_symbol"


def test_repr_shows_snapshot_provenance():
    text = repr(replay_client())
    assert "非实时行情" in text
    assert "Client.from_env()" in text
    assert len(text.splitlines()) >= 2


def test_text_facades_mirror_live_dataframe_contract():
    """财经语料三面：live 门面默认 DataFrame（_raw=True 行数组），夹具必须同形。

    2026-12-07 实证：夹具曾返回 list、示例按 list 写，live 实跑 TypeError；
    此测试锁住返回形态，防再次漂移。
    """
    cli = replay_client()
    for call in (
        lambda: cli.text.cctv_daily("2026-12-05", 3),
        lambda: cli.text.irm_qa(limit=3),
        lambda: cli.text.flash_latest(limit=3),
    ):
        frame = call()
        assert isinstance(frame, pd.DataFrame)
        assert len(frame) > 0
    # 快讯夹具 time 必须降序（新→旧），与 live 门面同向——2026-12-09 修复
    # 底层 SORTBY 取负号 bug 后同步夹具；防坑清单 #4「夹具与 live 必须同向」。
    flash = cli.text.flash_latest(limit=3)
    times = list(flash["time"])
    assert times == sorted(times, reverse=True), "快讯夹具 time 应降序（最新在前）"

    raw = cli.text.cctv_daily("2026-12-05", 3, _raw=True)
    assert isinstance(raw, list) and raw


def test_daily_basic_replay_envelope():
    """daily_basic 罐头（2026-12-05 转存）：信封同形 + (date, field) 升序 + fields 过滤。"""
    cli = replay_client()
    env = cli.valuation.daily_basic("600519", begin="2026-01-01", end="2026-03-31")
    assert env["ok"] is True and env["as_of"] == "2026-12-01"
    rows = env["data"].to_dict("records")
    dates = [(r["date"], r["field"]) for r in rows]
    assert dates == sorted(dates)
    assert env["meta"]["count"] == len(rows) > 0
    assert env["meta"]["window"]["truncated"] is False

    sub = cli.valuation.daily_basic("600519", begin="2026-01-01", end="2026-03-31",
                                    fields="total_mv")
    assert {r["field"] for r in sub["data"].to_dict("records")} == {"total_mv"}
    assert sub["meta"]["fields"] == ["total_mv"]
    with pytest.raises(UsageError) as ei:
        cli.valuation.daily_basic("600519", fields="not_a_field")
    assert ei.value.code == "params"


def test_daily_basic_multi_replay_per_symbol():
    """multi 罐头：per_symbol 按过滤后行数如实计；begin 必传与 live 同契约。

    罐头 data 数组系文档拍摄时截断（只保留 000001 的 6 行）——600519 计数 0
    是罐头实况，回放逐字转存不补行（2.0 不伪造纪律）。
    """
    cli = replay_client()
    env = cli.valuation.daily_basic_multi(["600519", "000001"], begin="2026-11-01",
                                          end="2026-11-18", fields=["pe_ttm"])
    assert env["ok"] is True and env["as_of"] == "2026-11-18"
    counts = {p["symbol"]: p["count"] for p in env["meta"]["per_symbol"]}
    assert counts == {"600519": 0, "000001": 6}
    assert env["meta"]["fields"] == ["pe_ttm"]
    with pytest.raises(UsageError) as ei:
        cli.valuation.daily_basic_multi(["600519"])
    assert ei.value.code == "params"


def test_daily_basic_coverage_replay_derived():
    """coverage 与门面同构：从 daily_basic 罐头 meta.window 派生（2026-12-05 形态）。"""
    cli = replay_client()
    env = cli.valuation.daily_basic_coverage("600519", begin="2026-01-01",
                                             end="2026-03-31")
    d = env["data"]
    assert d["as_of"] == "2026-12-01"
    assert d["oldest_scanned"] == "2025-12-03"
    assert d["scan_days"] == 77 and d["scan_limit"] == 76
    assert d["truncated"] is False and d["pages"] == 1

