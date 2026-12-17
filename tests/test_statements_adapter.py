"""财报科目映射适配层（StatementsAdapter）的离线单测。"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from wmshare.errors import CatalogError
from wmshare.statements_adapter import StatementsAdapter


@pytest.fixture(scope="module")
def sa() -> StatementsAdapter:
    return StatementsAdapter()


# ---- 装载与摘要 ----

def test_load_registry_counts(sa: StatementsAdapter) -> None:
    stats = {s["statement"]: s for s in sa.statements()}
    assert set(stats) == {"bs", "is", "cf", "kf"}
    # 528 + 16（2026-12-17 currency/currencyName/noticeDate/updateDate × 4 表 meta 行）
    assert sum(s["items"] for s in stats.values()) == 544
    # 2026-12-04 起三档互斥（deprecated 单独成档，不再并入 active）
    assert all(s["active"] + s["pending"] + s["deprecated"] == s["items"]
               for s in stats.values())
    assert sum(s["deprecated"] for s in stats.values()) == 15


def test_sections_summary(sa: StatementsAdapter) -> None:
    secs = {s["section"] for s in sa.sections("bs")}
    assert {"bs_ca", "bs_nca", "bs_cl", "bs_ncl", "bs_eq"} <= secs


# ---- 反查主用例 ----

def test_by_composite_reverse(sa: StatementsAdapter) -> None:
    row = sa.by_composite("totalAsset", "bs")
    assert row is not None and row["id"] == "total_assets"
    assert row["unit_kind"] == "money" and row["statement"] == "bs"
    inc = sa.by_composite("operateIncome", "is")
    assert inc is not None and inc["id"] == "total_revenue"
    assert inc["note_code"] == ["TR"]


def test_by_composite_hkus_market_aliases(sa: StatementsAdapter) -> None:
    """hk/us 市场键别名（composite_hk/composite_us）与 CN 标量同索引反查。"""
    # hk 别名挂既有条目 / us 别名 / hk·us 专属新条目
    assert sa.by_composite("turnover", "is")["id"] == "total_revenue"
    assert sa.by_composite("capitalSurplus", "bs")["id"] == "capital_reserve"
    assert sa.by_composite("speedRatio", "kf")["id"] == "kf_sd"
    assert sa.by_composite("longtermLiab", "bs")["id"] == "long_term_debt"
    assert sa.by_composite("cashandCashEquivalents", "bs")["id"] == "cash_and_equivalents"
    assert sa.by_composite("loanDeposit", "kf")["unit_kind"] == "percent"


def test_by_composite_mirror_key_ambiguous_unscoped(sa: StatementsAdapter) -> None:
    """hk 盘点后镜像键跨面并存（bs/kf 同键）：不带 statement 反查=歧义返回 None，
    消费侧必须带 statement（契约行为，docs/STATEMENTS_GOVERNANCE.md §hk-us）。"""
    assert sa.by_composite("totalAsset") is None
    assert sa.by_composite("totalAsset", "bs")["id"] == "total_assets"
    assert sa.by_composite("totalAsset", "kf")["id"] == "kf_total_asset"
    # 不受影响的单面键照旧
    assert sa.by_composite("monetaryfunds")["id"] == "monetary_funds"


def test_by_composite_ambiguous_without_scope_returns_none(sa: StatementsAdapter) -> None:
    # financeExpense 同键跨 is/cf 两表——不传 statement 时歧义返回 None
    assert sa.by_composite("financeExpense") is None
    assert sa.by_composite("financeExpense", "is") is not None
    assert sa.by_composite("financeExpense", "cf") is not None


def test_by_composite_unknown_returns_none(sa: StatementsAdapter) -> None:
    assert sa.by_composite("noSuchKey") is None


def test_by_tree_code(sa: StatementsAdapter) -> None:
    assert sa.by_tree_code("TA", "bs")["id"] == "total_assets"
    assert sa.by_tree_code("GM", "is")["id"] == "__gm"
    assert sa.by_tree_code("sec-op", "cf")["kind"] == "meta"
    assert sa.by_tree_code("NOPE") is None


def test_by_note_code(sa: StatementsAdapter) -> None:
    hit = sa.by_note_code("IO")
    assert hit is not None and hit["cn"] == "存货"
    assert [a["id"] for a in hit["anchors"]] == ["inventories"]
    assert sa.by_note_code("NOPE") is None


def test_note_codes_full_set(sa: StatementsAdapter) -> None:
    codes = sa.note_codes()
    assert len(codes) == 53
    assert [c["code"] for c in codes] == sorted(c["code"] for c in codes)


# ---- 发现与过滤 ----

def test_items_filters(sa: StatementsAdapter) -> None:
    pending = sa.items(status="pending_identify")
    assert pending and all(r["status"] == "pending_identify" for r in pending)
    eq = sa.items(statement="bs", section="bs_eq")
    assert {r["id"] for r in eq} >= {"share_capital", "total_parent_equity", "minority_interest"}
    derived = sa.items(kind="derived", statement="is")
    assert {r["id"] for r in derived} >= {"__gm", "__npm", "__exp", "gross_profit"}


def test_item_lookup(sa: StatementsAdapter) -> None:
    row = sa.item("total_assets")
    assert row is not None and row["total"] is True
    assert sa.item("nope") is None


def test_policy_card_contract(sa: StatementsAdapter) -> None:
    card = sa.policy_card()
    assert card.get("enum_ssot")
    for field in ("policy_id", "asset_class", "params", "quote"):
        assert field in (card.get("fields") or {})


# ---- 降级行为 ----

def test_missing_registry_raises(tmp_path) -> None:
    with pytest.raises(CatalogError):
        StatementsAdapter(catalog=SimpleNamespace(root=str(tmp_path)))
