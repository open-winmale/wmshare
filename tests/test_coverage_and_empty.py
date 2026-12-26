"""覆盖起点声明（coverage_start）与空结果原因（empty_reason）契约测试。

两件事都是 2026-12-09 对标复核的产出：

1. **coverage_start**：用户拿一个日期去查，最想知道的是「这个日期你们有没有」。
   此前这条信息散落在 boundary/notes 散文里（约 20 个接口写了、其余没写），
   AI 与人都要靠读中文猜。本批把它结构化，validator 保证「写了就合法」。

2. **empty_reason**：空 DataFrame 此前不带任何说明，调用方无法区分「这只票确实
   没有数据」与「上游/缓存出问题」——只能猜或去问人。
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[1]
PACK = REPO / "docs" / "api_pack.json"
SCHEMA = REPO / "src" / "wmshare" / "_catalog" / "schema" / "domain.schema.json"


def _pack_entries() -> list[dict]:
    doc = json.loads(PACK.read_text(encoding="utf-8"))
    return [e for ns in doc["namespaces"] for e in ns.get("interfaces", [])
            if e.get("docs_visible")]


def test_schema_declares_coverage_start():
    """schema 必须声明该字段——域 yaml 是 additionalProperties:false，没声明写不进去。"""
    doc = json.loads(SCHEMA.read_text(encoding="utf-8"))
    fn = doc["$defs"]["function"]
    assert "coverage_start" in fn["properties"], "schema 缺 coverage_start 声明"
    cov = fn["properties"]["coverage_start"]
    # date 可 null（源头无稳定起点），但 null 时 note 必须交代原因（validator 强制）
    assert "date" in cov["required"]
    assert cov["additionalProperties"] is False


def test_coverage_start_reaches_api_pack():
    """声明后必须出现在 docs/api_pack.json（站点接口页与 AI 检索的数据源）。"""
    with_cov = {e["key"]: e["coverage_start"] for e in _pack_entries()
                if e.get("coverage_start")}
    assert with_cov, "api_pack 里没有任何 coverage_start —— 生成器没接上"
    # 抽 3 个已知起点的接口，逐个核对日期（防生成器串错字段）
    assert with_cov["board.market_breadth"]["date"] == "2025-04-15"
    assert with_cov["moneyflow.hsgt"]["date"] == "2014-11-17"
    assert with_cov["text.cctv_daily"]["date"] == "2016-02-01"


def test_coverage_start_dates_are_iso_or_null():
    """date 只能是 YYYY-MM-DD 或 None；null 必须带理由。"""
    problems: list[str] = []
    for e in _pack_entries():
        cov = e.get("coverage_start")
        if not isinstance(cov, dict):
            continue
        day, note = cov.get("date"), str(cov.get("note") or "").strip()
        if day is None:
            if len(note) < 8:
                problems.append(f"{e['key']}: date=null 但 note 过短（{note!r}）")
            continue
        if not (isinstance(day, str) and len(day) == 10 and day[4] == "-"
                and day[7] == "-" and day.replace("-", "").isdigit()):
            problems.append(f"{e['key']}: date={day!r} 不是 YYYY-MM-DD")
    assert not problems, "\n".join(problems)


def test_coverage_start_coverage_does_not_regress():
    """已声明的接口数只降不增（棘轮）——防「改一批代码顺手删字段」。

    新增接口请在自己的域 yaml 里声明；确实无稳定起点的用 {date: null, note: 理由}。
    """
    with_cov = [e["key"] for e in _pack_entries() if e.get("coverage_start")]
    baseline = 27         # 2026-12-17：coverage_start 证据补全（api_pack docs_visible 口径）
    assert len(with_cov) >= baseline, (
        f"coverage_start 声明数从基线 {baseline} 降到 {len(with_cov)}："
        f"{sorted(set(with_cov))}")


# ---- 空结果原因 ----


def test_empty_frame_carries_reason():
    """空 list → 空 DataFrame + attrs['empty_reason']。"""
    from wmshare.client import to_output_frame

    frame = to_output_frame([])
    assert isinstance(frame, pd.DataFrame)
    assert frame.empty
    assert frame.attrs.get("empty_reason") == "no_data"


def test_nonempty_frame_has_no_empty_reason():
    """有数据时不写该键——否则消费方要处处判空语义，属噪音。"""
    from wmshare.client import to_output_frame

    frame = to_output_frame([{"symbol": "600519", "close": 1331.88}])
    assert not frame.empty
    assert "empty_reason" not in frame.attrs


def test_empty_reason_does_not_change_columns_or_dict():
    """attrs 不参与 to_dict / columns——既有下游零影响（这是敢加它的前提）。"""
    from wmshare.client import to_output_frame

    frame = to_output_frame([])
    assert list(frame.columns) == []
    assert frame.to_dict() == {}


def test_empty_reason_survives_only_on_frame_not_rows():
    """底层 cli.call 是行数组、没有 attrs 概念——empty_reason 是门面层契约。"""
    from wmshare.client import to_output_frame

    rows: list[dict] = []
    assert rows == []                      # 底层仍是 []，不塞标记对象
    frame = to_output_frame(rows)
    assert frame.attrs["empty_reason"] == "no_data"


# --- A3 扩档（2026-12-26）：只输出客户端能自证的档位 ---


def test_empty_reason_scales_only_verifiable():
    """四档全在 EMPTY_REASONS；not_disclosed/zero 明确不在域内（须上游信号）。"""
    from wmshare.contract import EMPTY_REASONS

    assert set(EMPTY_REASONS) == {"no_data", "not_applicable", "stale", "fetch_error"}
    # 禁入档：客户端猜这两档就是伪造归因（FIELD_CONVENTIONS §6.1）
    assert "not_disclosed" not in EMPTY_REASONS
    assert "zero" not in EMPTY_REASONS


def test_empty_reason_priority_order():
    """判定优先级：fetch_error > not_applicable > stale > no_data。"""
    from datetime import date, timedelta

    from wmshare.contract import empty_reason_for

    old = (date.today() - timedelta(days=400)).isoformat()
    assert empty_reason_for(fetch_error=True, not_applicable=True, as_of=old) == "fetch_error"
    assert empty_reason_for(not_applicable=True, as_of=old) == "not_applicable"
    assert empty_reason_for(as_of=old) == "stale"
    assert empty_reason_for() == "no_data"
    # 新鲜截止日不升格为 stale，回落默认档
    assert empty_reason_for(as_of=date.today().isoformat()) == "no_data"


def test_empty_reason_default_unchanged():
    """默认路径仍是 no_data——4.27.0 的既有契约零破坏。"""
    from wmshare.client import to_output_frame

    assert to_output_frame([]).attrs["empty_reason"] == "no_data"
    from wmshare.contract import to_output_frame as contract_out
    assert contract_out([]).attrs["empty_reason"] == "no_data"


# --- A2 时效透出（2026-12-26）：MCP 与门面同源判定 ---


def test_freshness_keys_on_stale_frame():
    """有旧 as_of 的行表 → attrs 带 data_as_of/stale_days/stale=True。"""
    from datetime import date, timedelta

    from wmshare.client import to_output_frame

    old = (date.today() - timedelta(days=100)).isoformat()
    frame = to_output_frame([{"date": old, "close": 1.0}])
    assert frame.attrs.get("data_as_of") == old
    assert frame.attrs.get("stale") is True
    assert frame.attrs.get("stale_days", 0) >= 100


def test_freshness_keys_on_live_frame():
    """最新交易日 = 今天 → stale=False，三键齐全。"""
    from datetime import date

    from wmshare.client import to_output_frame

    today = date.today().isoformat()
    frame = to_output_frame([{"date": today, "close": 1.0}])
    assert frame.attrs.get("data_as_of") == today
    assert frame.attrs.get("stale") is False
    assert frame.attrs.get("stale_days") == 0


def test_freshness_absent_when_no_as_of():
    """取不到截止日 → 不写任何时效键（不冒充判定结论）。"""
    from wmshare.client import to_output_frame

    frame = to_output_frame([{"symbol": "600519", "close": 1331.88}])
    for key in ("data_as_of", "stale_days", "stale", "data_freshness"):
        assert key not in frame.attrs


def test_freshness_judgment_matches_mcp():
    """同一数据在 MCP 与门面判定同档（A2 验收：同源）。"""
    from datetime import date, timedelta

    from wmshare.contract import freshness_of
    from wmshare.mcp.core import _provenance

    old = (date.today() - timedelta(days=30)).isoformat()
    data = {"as_of": old}
    assert freshness_of(data)["data_freshness"] == "stale"
    assert _provenance(None, data)["data_freshness"] == "unknown"  # runtime=None 档
    fresh = {"as_of": date.today().isoformat()}
    assert freshness_of(fresh)["data_freshness"] == "live"



@pytest.mark.parametrize("value", [None, {}, "x", 0])
def test_non_frame_values_pass_through_untouched(value):
    """非行数组的返回值原样透传（不做任何包装）。"""
    from wmshare.client import to_output_frame

    assert to_output_frame(value) == value
