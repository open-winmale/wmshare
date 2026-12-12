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
# 须同步本常量并复核 content_hash。
REPLAY_DATA_SHA256 = (
    "2b38edde9e774cf341f605792858c5f9bd9a5de0e3ce8fe041c5c07689142275"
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
    # segments 是整域未拍摄命名空间：任意方法可点出、调用即显式报错
    # （cbond/intl 已于 4.36.4 挂已拍方法，迁出 _UNBACKED_NAMESPACES）
    with pytest.raises(UsageError) as ei:
        cli.segments.collection("600519")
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

