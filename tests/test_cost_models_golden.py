"""成本模型分段重构的行为守护（2026-12-08）。

``estimate_cost`` 从 client.py 的 954 行单函数拆成 ``_cost_models`` 的
pre / anchor / chain1..5 五段后，本表逐段钉住一个代表档位：任何分段顺序、
首匹配语义或数值被改动都会在这里先红。全量逐键差分（472 名 × 5 组参数 =
2,360 条）在重构当时做过一次性对拍，结果为 0 差异；这里保留可维护的抽样子集。
"""
from __future__ import annotations

import pytest

from wmshare.client import estimate_cost

# (name, params, ec_lo, ec_hi, model)
CASES = [
    # pre_rows 段
    ("calendar.days", {}, 40, 200, "measured"),
    # 同一名字在 chain3 还有一条更晚的分支——首匹配必须仍是 pre_rows 的 20 万档
    ("statements.notes_index", {}, 200_000, 350_000, "measured"),
    ("option.chain", {}, 50_000, 1_000_000, "measured"),
    # rows_anchor 段（moneyflow.valid 已于 4.31.0 移除，点档撤销）
    ("kline.at_anchor", {}, 240, 6_000, "measured"),
    # chain1
    ("kline.query_bars", {"limit": 20}, 1_200, 1_500, "rows"),
    # 4.57.0：区间档改扫描窗语义（每片 ≤max_limit 行，2026-12-25 实测单片
    # 500 行 56,429 EC）——旧「≈区间实际根数」660~750 被实测推翻
    ("kline.query_bars", {"begin": "2024-01-01", "end": "2024-01-10"},
     25_000, 56_500, "range_rows"),
    ("kline.snapshot", {"symbols": ["600519", "000001", "600036"]},
     10_000, 11_000, "first_touch"),
    ("screener.query", {"where": "NPTS_TTM_YOY > 0.1"}, 40_000, 60_000, "screener_heavy"),
    ("backtest.run", {"begin": "2024-01-01", "end": "2024-02-01"},
     3_840, 4_800, "rows"),
    # chain2
    ("equity.query_holdernum_history", {"limit": 8}, 780, 2_160, "measured"),
    ("metric.history", {"codes": ["$PE_TTM"], "periods": 10}, 920, 1_210, "measured"),
    # chain3
    ("statements.notes", {"period": "2024-12-31"}, 5_000, 30_000, "measured"),
    ("board.moneyflow", {"src": "dc"}, 185, 54_000, "measured"),
    # chain4
    ("futures.bars", {"limit": 21}, 135, 2_836, "measured"),
    ("fred.points_asc", {"limit": 500}, 92, 24_500, "measured"),
    ("valuation.daily_basic",
     {"symbols": ["600519", "000001"], "begin": "2024-01-01", "end": "2024-01-18"},
     997, 2_261, "measured"),
    # chain5
    ("indices.trend", {}, 91_307, 139_063, "measured"),
    ("margin.universe", {}, 404_208, 494_032, "rows_per_symbol"),
    ("dividend.decomp", {"symbol": "600519"}, 8_000, 720_000, "measured"),
    # 友好别名必须与目录名同档
    ("index.trend", {}, 91_307, 139_063, "measured"),
]


@pytest.mark.parametrize("name,params,lo,hi,model", CASES)
def test_cost_model_dispatch_is_stable(name, params, lo, hi, model):
    r = estimate_cost(name, params)
    assert (r["ec_lo"], r["ec_hi"], r["model"]) == (lo, hi, model)


def test_unknown_interface_reports_none_without_fabricating():
    r = estimate_cost("no.such.fn")
    assert r["ec_lo"] is None and r["ec_hi"] is None
    assert "暂无该接口的成本模型" in r["note"]


def test_estimate_cost_stays_a_thin_wrapper():
    """防止模型分支回流到 client.py：函数体保持薄封装（≤ 30 行）。"""
    import ast
    from pathlib import Path

    src = Path("src/wmshare/client.py").read_text(encoding="utf-8")
    fn = next(n for n in ast.walk(ast.parse(src))
              if isinstance(n, ast.FunctionDef) and n.name == "estimate_cost")
    assert fn.end_lineno - fn.lineno + 1 <= 30