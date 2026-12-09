"""segments.history（分部多期序列）的目录/门面/契约离线守卫。

live 取数（分源对拍、EC 实测、样本）属 4.24.0 段 A 的验证阶段，不在本文件；
这里只守「声明与实现一致」——行字段完整性、判别列、门面签名三层对齐、
MCP action 登记、期次升序收口。防的是「目录声明漂移」与「判别列被删」这类
静默退化（同类缺陷的历史根因见 docs/BACKLOG 期次锚点清欠）。
"""
from __future__ import annotations

from wmshare.api import (
    FRIENDLY_INDEX,
    SegmentsApi,
    _neg_tr_key,
    _sort_rows_by_date,
)
from wmshare.catalog import load
from wmshare.mcp.constants import SEGMENT_ACTIONS

_HISTORY = "segments.history"
_ROW_FIELDS = [
    "period", "end_date", "report_type", "dimension", "source",
    "name", "tr_text", "tr", "cost", "margin", "ratio", "total",
]


def test_history_declared_in_catalog():
    fn = load().function(_HISTORY)
    assert fn["domain"] == "fund.segments"
    assert fn["kind"] == "raw" and fn["layer"] == "L0"
    assert fn["when_to_use"] and fn["boundary"], "when_to_use/boundary 是硬门禁"
    assert [p["name"] for p in fn["params"]] == [
        "sym", "dim", "n", "years", "sampling", "limit",
    ]


def test_history_row_fields_complete():
    """行字段必须齐 11 个——缺任一个都会让消费方无法自证期次/口径。"""
    fn = load().function(_HISTORY)
    fields = [f["name"] for f in fn["returns"]["shape"]["items"]["fields"]]
    assert fields == _ROW_FIELDS, fields


def test_history_has_discriminator_columns():
    """多口径行必带判别列（INTERFACE_SPEC §2.5）：source 区分 clean/raw，
    report_type 区分年报/中报；两者缺失会让混源/混期数据不可自证。"""
    fn = load().function(_HISTORY)
    fields = {f["name"]: f for f in fn["returns"]["shape"]["items"]["fields"]}
    for col in ("source", "report_type", "period", "end_date"):
        assert col in fields, f"缺判别/锚点列 {col}"
    # 金额/比率单位声明不得缺失（指标层标签写「亿」但值是元，目录必须显式声明）
    assert "元" in fields["tr"]["cn"] and "元" in fields["total"]["cn"]
    assert "小数" in fields["ratio"]["cn"] and "小数" in fields["margin"]["cn"]


def test_history_boundary_declares_scope_and_non_overlap():
    """boundary 必须写清三维范围、income 维无历史、与 statements.ops 的分工。"""
    fn = load().function(_HISTORY)
    b = fn["boundary"]
    for kw in ("income", "statements.ops", "source", "负值", "跨期"):
        assert kw in b, f"boundary 缺关键声明：{kw}"


def test_history_facade_signature_matches_catalog():
    sig = __import__("inspect").signature(SegmentsApi.history)
    params = [p for p in sig.parameters if p != "self"]
    assert params == ["symbol", "dimension", "n", "years", "sampling", "limit"], params
    assert sig.parameters["dimension"].default == "business"
    assert sig.parameters["n"].default == 11
    assert sig.parameters["sampling"].default == "annual"
    # 门面首参必须是 symbol（命名契约：禁止暴露 sym）
    assert "sym" not in params


def test_history_in_friendly_index():
    hits = [e for e in FRIENDLY_INDEX if e[1] == "segments" and e[2] == "history"]
    assert len(hits) == 1, hits
    assert hits[0][4] == _HISTORY


def test_history_in_mcp_actions():
    assert "history" in SEGMENT_ACTIONS


def test_history_rows_sorted_by_end_date_ascending():
    """门面按 end_date 升序收口（script 侧已升序，此处双保险 + 锁死方向）。"""
    rows = [
        {"end_date": "2025-12-31", "name": "c"},
        {"end_date": "2023-12-31", "name": "a"},
        {"end_date": "2024-12-31", "name": "b"},
    ]
    out = _sort_rows_by_date(rows, "end_date")
    assert [r["name"] for r in out] == ["a", "b", "c"]


def test_history_stable_within_period():
    """同期多行保持原序（稳定排序）——期内收入降序不得被日期排序打乱。"""
    rows = [
        {"end_date": "2025-12-31", "name": "big", "tr": 3.0},
        {"end_date": "2025-12-31", "name": "small", "tr": 1.0},
        {"end_date": "2024-12-31", "name": "old", "tr": 2.0},
    ]
    out = _sort_rows_by_date(rows, "end_date")
    assert [r["name"] for r in out] == ["old", "big", "small"]


def test_history_rejects_out_of_contract_params():
    """越界不静默回落：脚本侧会吞非法 dim/sampling 并夹取 n/limit，门面必须拒绝。"""
    import pytest

    from wmshare.errors import UsageError

    class _Boom:
        def call(self, *args: object, **kwargs: object) -> None:
            raise RuntimeError("reached-call")

    api = SegmentsApi(_Boom())  # type: ignore[arg-type]
    cases = [
        (dict(dimension="income"), "dimension"),
        (dict(dimension="bogus"), "dimension"),
        (dict(sampling="monthly"), "sampling"),
        (dict(n=0), "n"),
        (dict(n=29), "n"),
        (dict(limit=0), "limit"),
        (dict(limit=2001), "limit"),
    ]
    for kwargs, word in cases:
        with pytest.raises(UsageError, match=word):
            api.history("600519", **kwargs)
    # years 显式时忽略 n：n 越界不再拦截（由脚本按 years 过滤）
    with pytest.raises(RuntimeError, match="reached-call"):
        api.history("600519", n=0, years=[2024])


def test_history_period_ascending_and_revenue_descending():
    """收口排序契约：期次升序 × 期内收入降序（负值行参与排序）。"""
    rows = [
        {"end_date": "2025-12-31", "name": "mid", "tr": 5.0},
        {"end_date": "2025-12-31", "name": "bad", "tr": -2.0},
        {"end_date": "2025-12-31", "name": "big", "tr": 9.0},
        {"end_date": "2024-12-31", "name": "old", "tr": 1.0},
    ]
    out = sorted(rows, key=_neg_tr_key)
    assert [r["name"] for r in out] == ["old", "big", "mid", "bad"]
