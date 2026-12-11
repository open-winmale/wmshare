"""R9/R10/R11（4.36.0）门禁语义：规范承诺的机器规则必须有正负例。

背景：`docs/FIELD_CONVENTIONS.md` §2/§3 从 2026-12-05 起就写着三条规则
（EOD `as_of` 必须自证、实时字段带 `last_` 前缀、分页模板 `pages=ceil(total/size)`
且 `page` 从 1 起），但 `tools/validate_field_spec.py` **一条都没实现**——
「规范写了但没人查」比不写更糟：它给出一份虚假的保证，让评审误以为已经覆盖。

本组用例钉住四条边界：
  1) 三条规则各自的**正例**（合规样本必须放过）；
  2) 各自的**负例**（违规必须报）；
  3) R10 的**指向语/否定式**必须不误报（实测误报源，见 `_declares_live_price`）；
  4) 无样本面必须短路（不拿「没拍到」当作违规）。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def vfs():
    sys.path.insert(0, str(REPO / "tools"))
    import validate_field_spec as mod

    return mod


def _run(vfs, *, result, text="", field_names=None, captured="2026-12-05"):
    """跑 _check_sample_rules，返回 (fails, warns)。"""
    fails: list[str] = []
    warns: list[str] = []
    allow: dict = {}
    used: set = set()
    vfs._check_sample_rules(
        "test.fn",
        {"result": result, "captured_at": captured},
        field_names or set(),
        text,
        fails,
        warns,
        allow,
        used,
    )
    return fails, warns


# ---------------------------------------------------------------- R9 as_of


def test_r9_accepts_valid_iso_as_of(vfs):
    fails, _ = _run(vfs, result={"ok": True, "as_of": "2026-12-04"})
    assert not fails, fails


def test_r9_rejects_non_iso_as_of(vfs):
    """期次标签冒充日期（macro.query 的 '2026:M10' 真实现例）。"""
    fails, _ = _run(vfs, result={"ok": True, "as_of": "2026:M10"})
    assert len(fails) == 1 and "R9" in fails[0], fails


def test_r9_rejects_future_as_of(vfs):
    """未来日期一定是错的：要么伪造，要么把预测/到期日误当时点。"""
    fails, _ = _run(vfs, result={"ok": True, "as_of": "2026-12-20"}, captured="2026-12-05")
    assert len(fails) == 1 and "晚于拍摄日" in fails[0], fails


def test_r9_allows_same_day_as_of(vfs):
    """as_of == 拍摄日 合法（当日盘后拍的样本就该是当天）。"""
    fails, _ = _run(vfs, result={"ok": True, "as_of": "2026-12-05"}, captured="2026-12-05")
    assert not fails, fails


def test_r9_empty_as_of_is_left_to_r8_ratchet(vfs):
    """空串 as_of 归 R8 棘轮（period_anchor_baseline），本规则不重复报。"""
    fails, _ = _run(vfs, result={"ok": True, "as_of": ""})
    assert not fails, fails


# ---------------------------------------------------------------- R10 last_ 前缀


def test_r10_flags_live_facet_with_close(vfs):
    """kline.live 真实现例：自述「含当日实时价」却输出 close。"""
    fails: list[str] = []
    warns: list[str] = []
    vfs._check_sample_rules(
        "kline.live",
        {"result": {"ok": True}, "captured_at": "2026-12-05"},
        {"close", "open", "high", "low"},
        "盘中实时快照（最新一根日K，含当日实时价/量/额；收盘后=当日收盘）",
        fails,
        warns,
        {},
        set(),
    )
    assert len(fails) == 1 and "R10" in fails[0], fails


def test_r10_accepts_last_price(vfs):
    """有 last_price 即合规（字段名自证实时语义）。"""
    fails: list[str] = []
    vfs._check_sample_rules(
        "x.live",
        {"result": {"ok": True}, "captured_at": "2026-12-05"},
        {"last_price", "open", "high", "low"},
        "盘中实时快照，含当日实时价",
        fails,
        [],
        {},
        set(),
    )
    assert not fails, fails


@pytest.mark.parametrize(
    "text",
    [
        # 实测误报源 1：说明「盘中拿的是收盘价」
        "返回最近一根日 K；盘中=上一交易日收盘 bar（当日 bar 收盘后才生成）",
        # 实测误报源 2：指向别的接口
        "要盘中实时价用 query_last_live，要序列用 bars",
        # 实测误报源 3：同上，cl i. 前缀写法
        "盘中实时价走 cli.kline.live；单票视图",
        # 实测误报源 4：明确否定
        "交易日 EOD 收盘后按交易所规则计算（非盘中实时）",
    ],
)
def test_r10_does_not_misfire_on_pointers_and_negations(vfs, text):
    """指向语/否定式不是自述——误报会让门禁失去公信力。"""
    fails: list[str] = []
    vfs._check_sample_rules(
        "x.fn",
        {"result": {"ok": True}, "captured_at": "2026-12-05"},
        {"close", "open", "high", "low"},
        text,
        fails,
        [],
        {},
        set(),
    )
    assert not fails, f"误报：{text!r} → {fails}"


# ---------------------------------------------------------------- R11 分页模板


def test_r11_accepts_consistent_pagination(vfs):
    fails, _ = _run(vfs, result={"ok": True, "as_of": "2026-12-04",
                                 "data": {"total": 100, "page": 1, "size": 20, "pages": 5}})
    assert not fails, fails


def test_r11_rejects_wrong_pages(vfs):
    """pages 与 ceil(total/size) 不符（曾漂移的 17 vs 18 型口径错）。"""
    fails, _ = _run(vfs, result={"ok": True, "as_of": "2026-12-04",
                                 "data": {"total": 101, "page": 1, "size": 20, "pages": 5}})
    assert len(fails) == 1 and "R11" in fails[0], fails
    # 101/20 → ceil = 6
    assert "6" in fails[0], fails


def test_r11_rejects_missing_pages_or_size(vfs):
    fails, _ = _run(vfs, result={"ok": True, "as_of": "2026-12-04",
                                 "data": {"total": 100}})
    assert len(fails) == 1 and "缺 data.pages" in fails[0], fails


def test_r11_rejects_zero_based_page(vfs):
    fails, _ = _run(vfs, result={"ok": True, "as_of": "2026-12-04",
                                 "data": {"total": 10, "page": 0, "size": 5, "pages": 2}})
    assert len(fails) == 1 and "从 1 起" in fails[0], fails


def test_r11_ignores_envelope_without_total(vfs):
    """只给 total 没给分页键才算分页面；普通信封不该被这条规则盯上。"""
    fails, _ = _run(vfs, result={"ok": True, "as_of": "2026-12-04",
                                 "data": {"rows": [{"x": 1}]}})
    assert not fails, fails


# ---------------------------------------------------------------- 短路语义


def test_no_sample_short_circuits(vfs):
    """无实拍样本 → 三条规则都不判（缺样本由 validate_examples E7 另行拦）。"""
    fails: list[str] = []
    vfs._check_sample_rules("x.fn", {}, {"close"}, "盘中实时价", fails, [], {}, set())
    assert not fails, fails


def test_non_dict_result_short_circuits(vfs):
    """行数组/标量结果没有信封，R9/R11 无从判（R10 仍看字段名）。"""
    fails: list[str] = []
    vfs._check_sample_rules(
        "x.fn",
        {"result": [{"close": 1.0}], "captured_at": "2026-12-05"},
        {"close"},
        "",
        fails,
        [],
        {},
        set(),
    )
    assert not fails, fails
