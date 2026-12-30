"""P1 #6/#10 防回归基线：覆盖率、发现项与零守护域清单不得恶化。

**不刷覆盖率**：零守护域多为公告/文本类，补 ranges 必须有实测分布
（test_unit_meta 规则 2：range 界须以实测分布为准，不凭空猜界）。
本测试把现状冻结成下限：后续合同化批次只能让数字变好，不能悄悄变差。
"""
from __future__ import annotations

import importlib.util
import io
import json
from contextlib import redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GUARD_TOOL = REPO / "tools" / "guard_coverage.py"
AUDIT_TOOL = REPO / "tools" / "audit_units.py"
AUDIT_REPORT = REPO / ".internal" / "UNIT_AUDIT.md"

# 实测（2026-11-18 收紧）：5 个有函数但 guarded=0 的域；fund.indicators 为 0 函数域，不计。
# 此前基线含 disc.bonus/market.margin/market.moneyflow——三者已补 ranges，从基线移除，
# 回退为零守护即红（2026-11-18 数据质量收紧）。
# market.futures：query_bars 补 ranges/checks（2026-11-23），按预告从基线移除——
# mapping 行仍是字符串字段无数值语义，但域已不再零守护。
# market.macro：储备三函数带 ranges（2026-11-23），同样移除（基线不得登记不实项）。
ZERO_GUARD_BASELINE = {
    "disc.filings", "disc.notice", "disc.workout",
    # fund.indicators：唯一函数 metric.history 的 values 是动态键容器（键随 codes
    # 变化），数值守护在门面逐码 finish_metric（curated range + 台账缩放），
    # 域级 ranges 声明不适用（2026-12-07）。
    "fund.indicators",
}
DRIFT_WARN_BASELINE = 0


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_guard_coverage_cannot_regress():
    mod = _load(GUARD_TOOL, "guard_coverage_baseline")
    result = mod.collect(mod.DEFAULT_DOMAINS)
    assert result["functions"] == 494  # +1 valuation.ev_bridge（4.61.0 批4 段三）；12-24 ts-140 仓单日报 +2；12-22 银行四面 +4；8.3 收编 intl.filing_doc +1；4.43.0 +5（fund 三面+survey 明细两面）；4.41.0 +4；4.40.0 +3
    assert result["guarded"] >= 94
    # 分子 87 = 83（板块资金流）+ blocktrade.by_date/by_symbol（价格/量/额 ranges）
    # + holdertrade.by_date/by_symbol（量/率/价 ranges，2026-11-28）。
    # 分母 355 的稀释项均为无数值守护语义的检索/工具函数（批次1 9 条 + mapping/
    # fmt_maps/notice 类目等——audit_units 的函数级 units 仅接受换算词
    # lot/percent/yi_yuan，字符串返回值无 ranges 语义）。
    assert result["ratio"] >= 0.25  # 持仓/结算后 92/368=0.25（只许变好；此前 90/364=0.24725）
    zero = {name for name, stat in result["per_domain"].items()
            if stat["functions"] > 0 and stat["guarded"] == 0}
    assert zero <= ZERO_GUARD_BASELINE, f"新增零守护域：{sorted(zero - ZERO_GUARD_BASELINE)}"


def test_drift_errors_stay_zero_and_warnings_cannot_grow(capsys):
    mod = _load(AUDIT_TOOL, "audit_units_baseline")
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert mod.main(["drift", "--json"]) == 0
    result = json.loads(buf.getvalue())
    assert result["errors"] == []
    assert len(result["warnings"]) <= DRIFT_WARN_BASELINE, (
        "shape 声明滞后项变多，说明新声明未同步 returns.shape")


def test_audit_report_has_no_wrong_declarations():
    """审计发现项：WRONG-DECL 必须为零；FIX-PERCENT 棘轮 ≤5。

    2026-12-04 矩阵扩面 9→22 节后 FIX-PERCENT 1→5，构成已逐项定性：
    hold_ratio_cn（raw 视图独有、fmt 剥离，登记即悬空）、
    modifiedDuration ×2（分类器误报：修正久期单位是「年」不是 %，
    禁补 percent，live 实测 0.015~7.14 年）——3 项已判定不修；
    addRate ×2 本批已收口（units percent 声明，live 1,047 只坐实百分数），
    下次 matrix 重跑后应回落至 3，届时收紧阈值。
    """
    if not AUDIT_REPORT.is_file():
        return  # 报告由联网 matrix 生成，CI 外可能缺失
    text = AUDIT_REPORT.read_text(encoding="utf-8")
    summary = text.split("## 汇总")[-1]
    assert "WRONG-DECL" not in summary
    # FIX-PERCENT 上限 5；2026-12-17 分类器根修（duration 排除词/金额量级抢占/
    # cn 小数守卫）后清零——汇总字典不含零值键，行缺席 = 0，同样通过
    fix_line = next((line for line in summary.splitlines() if "FIX-PERCENT" in line), "")
    assert (not fix_line) or int(fix_line.split(":")[-1].strip()) <= 5
