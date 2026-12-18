"""Phase 2 守护修正的回归测试（2026-12-16）。

覆盖三项行为变更：
1. `metric_meta()` 现在带 `note`（此前被 catalog 装载器静默丢弃）；
2. `finish_metric(native=True)` 跳过量级守护（此前只清 unit 不清 bounds）；
3. `valuation_params` 组的四码进精选守护，且 `$WACC` unit_kind 为 ratio。

每条都锁定「实际行为」而非「声明存在」——历史上 range/ranges 声明存在但
从未生效的坑（长表 ranges 永不命中）说明只断言存在等于没测。
"""
from __future__ import annotations

import pytest

from wmshare import catalog as _catalog
from wmshare.errors import DataError
from wmshare.units import finish_metric, metric_unit_kind


@pytest.fixture(scope="module")
def cat():
    return _catalog.load()


# ---- 1. note 不再被丢弃 ----

def test_metric_meta_carries_note(cat):
    """精选组的 note 必须进 metric_meta（此前 catalog.py 只复制 unit/range）。"""
    meta = cat.metric_meta("$WACC")
    assert meta is not None
    note = meta.get("note") or ""
    assert note, "$WACC 的 note 丢失——catalog._load_domains 未读 note"
    # note 应说明负值成因，这是用户判断负 WACC 是否可信的唯一线索
    assert "负" in note
    assert "TAXR" in note


def test_metric_meta_carries_note_for_valuation_params(cat):
    """估值参数 note 必须说明非逐票口径，否则用户会把 8.2% 当个股权益成本。

    2026-12-17 平台 wacc_params 下沉后：CN $RF=中债 10Y 动态、$ERP=6.5% 常量、
    $BETA=1.0 市场中性（逐票回归挂账）——「全市场同值」仍真但不再是固定常数，
    断言改为按码校验口径来源与非逐票警示。
    """
    for code in ("$RF", "$RM", "$BETA", "$RSE"):
        meta = cat.metric_meta(code)
        assert meta is not None, f"{code} 未进精选组"
        assert meta.get("range"), f"{code} 缺 range"
        note = meta.get("note") or ""
        if code == "$RF":
            assert "中债" in note, "$RF note 未说明中债 10Y 动态口径"
        elif code == "$RM":
            assert "$RF+$ERP" in note, "$RM note 未说明组合口径"
        else:
            assert "个股" in note, f"{code} note 未含非逐票警示"


# ---- 2. native=True 真的跳过守护 ----

def test_native_true_skips_bounds():
    """native=True 必须跳过 range 校验（文档承诺），否则手/股差 100 倍会误报。"""
    meta = {"unit": None, "range": [0, 1.0e+14]}
    # 基础单位口径下 2e14 越界 → 应抛
    with pytest.raises(DataError) as ei:
        finish_metric(2.0e14, meta, code="$FAKE", validate=True, native=False)
    assert "range" in str(getattr(ei.value, "code", "")) or "范围" in str(ei.value)
    # native=True 下同一值不校验（原值口径的界不适用）
    assert finish_metric(2.0e14, meta, code="$FAKE", validate=True, native=True) == 2.0e14


def test_native_true_still_converts_nothing():
    """native 不接受换算：声明 percent 的码在 native 下应返回原值。"""
    meta = {"unit": "percent", "range": None}
    assert finish_metric(15.0, meta, code="$FAKE", validate=True, native=False) == pytest.approx(0.15)
    assert finish_metric(15.0, meta, code="$FAKE", validate=True, native=True) == 15.0


def _taxonomy_rows() -> dict:
    """读 sidecar 的 unit_kind（metric_unit_kind 的第二入参就是它）。"""
    import json

    from wmshare import catalog as _c

    path = _c.catalog_dir() / "generated" / "metric_taxonomy.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    return {r["code"]: r for r in doc["metrics"]}


# ---- 3. $WACC 分类与守护 ----

def test_wacc_unit_kind_is_ratio():
    """$WACC 是小数比率（0.07=7%），启发式曾按 solvency 组的「倍」误判 multiple。"""
    kind = metric_unit_kind("$WACC", _taxonomy_rows().get("$WACC"))
    assert kind == "ratio", f"$WACC unit_kind={kind}，应为 ratio"


def test_valuation_params_unit_kind_ratio():
    rows = _taxonomy_rows()
    for code in ("$RF", "$RM", "$BETA", "$RSE"):
        assert metric_unit_kind(code, rows.get(code)) == "ratio", code


def test_wacc_range_still_blocks_absurd():
    """$WACC range 保持 [-1,1]：它拦的是 |WACC|>1 的真离谱值（全市场 208 票）。

    注意：**不能**收紧到 [0, 0.5]——实测 23% 的票为负（$TAXR<0 导致），
    收紧会让它们取数抛 DataError，属破坏性变更而非修正。
    """
    meta = {"unit": None, "range": [-1, 1]}
    with pytest.raises(DataError):
        finish_metric(2.5, meta, code="$WACC", validate=True)
    # 负值必须放行（公式固有行为，不是脏数据）
    assert finish_metric(-0.1905, meta, code="$WACC", validate=True) == pytest.approx(-0.1905)


# ---- 4. 精选组计数与分组 ----

def test_curated_group_count(cat):
    groups = cat.metric_groups()
    assert len(groups) == 12
    assert any(g["id"] == "valuation_params" for g in groups)
    # metric_groups() 是摘要视图，明细从 metrics_in_group 取
    total = sum(len(cat.metrics_in_group(g["id"])) for g in groups)
    # 12-18 清欠批：valuation_params 补 $ERP + WACC 链 11 码（随平台 714dbdd4
    # 参数下沉），精选 82→94
    assert total == 94


def test_valuation_params_group_in_catalog(cat):
    ms = cat.metrics_in_group("valuation_params")
    codes = {m["code"] for m in ms}
    assert codes == {"$RF", "$ERP", "$RM", "$BETA", "$RSE",
                     "$WACC_WE", "$WACC_WD", "$WACC_WD_RAW", "$WACC_KD",
                     "$WACC_TAX", "$WACC_IE", "$WACC_INT", "$WACC_INT_TTM",
                     "$WACC_IBD", "$WACC_IBD_CHG", "$WACC_DEBT_OK"}
