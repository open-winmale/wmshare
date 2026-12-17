#!/usr/bin/env python3
"""valuation.daily_basic ranges 实测校准探针（live，公共池）。

背景：2026-12-16 长表 ranges 启用运行时守护时，风险段（次新/亏损/负净资产/
高换手）无仓内样本，按「绝不误伤合法值」先做了防御性量级定界；本探针按
docs/unit_audit_summary.json daily_basic_ranges_probe.probe_plan 补实测，
为收紧 ranges 提供分布依据（INTERFACE_SPEC §3.1.4「绝不拍脑袋猜界」）。

运行（不传参即台账默认样本与窗口）：
  python tools/probe_valuation_ranges.py
输出：逐字段分布统计 JSON（n/min/分位/max/负值数/越现行目录界数），
人工复核后回填 fund.valuation.yaml 两函数 ranges 并同步台账。
"""
from __future__ import annotations

import json
import sys

from wmshare.catalog import load
from wmshare.client import Client

# 台账样本：600519/000001 对照 + 台账风险锚 7 票 + 688/301/300/002 段各若干
SAMPLES = [
    "600519", "000001",                                   # 对照
    "688801", "301558",                                   # 次新锚（688801 自由流通 4.16%）
    "000036", "000096", "000099", "000156", "000400",     # 亏损/负净资产/高换手锚
    "688981", "688111", "688169", "301269",               # 科创/创业次新段
    "300750", "300059", "300274", "300015",               # 300 段
    "002594", "002415", "002714", "002230",               # 002 段
]
BEGIN, END = "2025-12-01", "2026-12-17"  # 近 260 交易日（台账「近 250 交易日」量级）


def _pct(sorted_vals: list[float], q: float) -> float:
    """线性插值分位（q∈[0,1]）；空表返回 None。"""
    if not sorted_vals:
        return None
    k = (len(sorted_vals) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def main() -> int:
    bounds = load().function("valuation.daily_basic")["ranges"]  # 对照界随目录走，不硬编码
    cli = Client.from_env(validate=False)  # 探针必须关守护，否则测不到越界值
    env = cli.valuation.daily_basic_multi(SAMPLES, begin=BEGIN, end=END)
    rows = env.get("data") or []
    by_field: dict[str, list[float]] = {}
    for r in rows:
        v = r.get("value")
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            by_field.setdefault(r.get("field"), []).append(float(v))

    out: dict = {"samples": SAMPLES, "begin": BEGIN, "end": END,
                 "as_of": env.get("as_of"),
                 "rows_total": len(rows),
                 "symbols_with_rows": sorted({r.get("symbol") for r in rows}),
                 "fields": {}}
    for f, vals in sorted(by_field.items()):
        vals.sort()
        lo, hi = bounds.get(f, [None, None])
        out["fields"][f] = {
            "n": len(vals),
            "min": vals[0], "p001": _pct(vals, 0.001), "p01": _pct(vals, 0.01),
            "p50": _pct(vals, 0.5), "p99": _pct(vals, 0.99),
            "p999": _pct(vals, 0.999), "max": vals[-1],
            "n_negative": sum(v < 0 for v in vals),
            "n_out_bounds": sum(not (lo <= v <= hi) for v in vals)
            if lo is not None else None,
            "bounds": [lo, hi],
        }
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
