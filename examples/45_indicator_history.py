"""指标多期序列（基本面深度指标通用底座，2026-12 专业版）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）；cn 客户端
运行：python examples/45_indicator_history.py
学到：cli.indicator.history 按报告期轴取任意目录内指标码的多期序列
（年报轴/季报轴、长表 period 升序、逐码 units 口径列、nil 不出行）
文档：docs/API.md·指标层章（indicator.history）、docs/INDICATORS.md（选码）

关键边界（照抄前先读）：
  - 报告期口径序列，不是日频估值序列（估值历史走 cli.valuation.daily_basic /
    cli.index.trend）；
  - _LAST 截面码、分位/窗口平均/一致预期/DCF/行业聚合码（PCT_ 前缀、
    ROE_AVG3 类、FC_ 前缀、DCF2 前缀、行业聚合 scope）会被拒绝——
    滑期恒定=静默错数据，宁拒不放；
  - quarter 是披露累计值（单季差分口径不做：流量码可客户端差分、比率码不可）；
  - 成本 ≈8–13 EC/值（10 码×10 年约 1 千 EC 量级），结果按披露进度缓存。
"""
from __future__ import annotations

import math

import wmshare


def _num(value: object, digits: int = 2) -> str:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "—"
    if math.isnan(number):
        return "—"
    return f"{number:,.{digits}f}"


def _pct(value: object, digits: int = 2) -> str:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "—"
    if math.isnan(number):
        return "—"
    return f"{number * 100:.{digits}f}%"


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    # 1) 年报轴：盈利三件套十年序列（长表：期次 × 码，period 升序）
    hist = cli.indicator.history("600519", ["$ROE_TTM", "$GM", "$OP_RATE"],
                                 freq="annual", periods=10)
    print(f"600519 盈利指标年报序列 {len(hist)} 行（长表）：")
    for code in ("$ROE_TTM", "$GM", "$OP_RATE"):
        one = hist[hist["code"] == code].sort_values("period")
        if one.empty:
            continue
        tail = one.tail(2)
        cells = "  ".join(
            f"{r['period']}: {_pct(r['metric_value'], 2)}" for _, r in tail.iterrows())
        units = one["units"].iloc[0]
        print(f"  {code}（{units}）  {cells}")

    # 2) 季报轴：营收 TTM 近 4 季（披露累计口径）
    q = cli.indicator.history("600519", ["$TR_TTM"], freq="quarter", periods=4)
    print(f"\n600519 营收 TTM 近 4 季（units={q['units'].iloc[0]}）：")
    for _, r in q.sort_values("period").iterrows():
        print(f"  {r['period']}（{r['end_date']}）  {_num(r['metric_value'], 0)} 元")

    # 3) 拒绝语义：_LAST 截面码 fail-fast（0 EC），提示去后缀
    try:
        cli.indicator.history("600519", ["$PE_TTM_LAST"], freq="annual", periods=3)
    except wmshare.WmshareError as exc:
        print(f"\n_LAST 截面码被拒（预期）：{exc}")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as exc:  # 消息自带修复步骤
        print(exc)
