"""R7/R8 期次锚点棘轮：新接口缺锚点 / 信封 as_of 空串立即红。

口径（用户 2026-12-08 拍板）：**新接口硬门禁 + 存量只 audit**。
存量清单冻结在 ``tools/period_anchor_baseline.json``（只降不增）：
- R7：docs_visible 接口的声明字段里无任何期次/日期锚点（period/end_date/
  report_date/trade_date/as_of/sas/year/date…）；
- R8：实拍样本是信封 MAP 但 ``as_of`` 为空串（数据截止日不可自证）。

新增接口违规 → 本测试红；补上锚点后需同步收紧基线（否则「已清」也会红）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "src"))

from audit_field_spec import (  # noqa: E402
    R7_STATIC_ARCHIVE_EXEMPTIONS,
    collect_anchors,
    collect_asof,
)

BASELINE = json.loads(
    (REPO / "tools" / "period_anchor_baseline.json").read_text(encoding="utf-8"))


def test_static_archive_exemptions_are_exact_and_justified():
    """静态档案豁免必须逐条写明理由且真实命中未锚点接口（防空挂/防滥用）。"""
    raw = set(collect_anchors(include_exempt=True))
    exempt = set(R7_STATIC_ARCHIVE_EXEMPTIONS)
    assert all(str(reason).strip() for reason in R7_STATIC_ARCHIVE_EXEMPTIONS.values())
    assert exempt <= raw, f"豁免已无必要或不属于无锚点接口：{sorted(exempt - raw)}"
    assert raw - exempt == set(collect_anchors())




def test_no_new_unanchored_interfaces():
    current = set(collect_anchors())
    debt = set(BASELINE["r7_missing"])
    assert current <= debt, (
        "新增无期次锚点接口（补 period/end_date/trade_date/as_of 等字段，"
        f"或按流程登记豁免）：{sorted(current - debt)}")


def test_r7_debt_ledger_is_exact():
    """已补锚点的接口必须从基线移除（只降不增，防账本虚挂）。"""
    current = set(collect_anchors())
    debt = set(BASELINE["r7_missing"])
    assert current == debt, (
        f"R7 账本与实测不符（新增 {sorted(current - debt)} / 已清 {sorted(debt - current)}）；"
        "请同步 tools/period_anchor_baseline.json")


def test_no_new_empty_asof_envelopes():
    current = set(collect_asof())
    debt = set(BASELINE["r8_empty_asof"])
    assert current <= debt, (
        f"新增信封 as_of 空串接口（必须回填真实数据截止日）：{sorted(current - debt)}")


def test_r8_debt_ledger_is_exact():
    current = set(collect_asof())
    debt = set(BASELINE["r8_empty_asof"])
    assert current == debt, (
        f"R8 账本与实测不符（新增 {sorted(current - debt)} / 已清 {sorted(debt - current)}）；"
        "请同步 tools/period_anchor_baseline.json")
