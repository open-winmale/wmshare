"""申万行业五面：估值 / 营收占比 / 盈利质量 / 人均效率 / 股息。

前提：凭证可选——无凭证自动免注册免费试用；行业口径以申万二级为默认
运行：python examples/58_sw_industry.py
学到：sw.valuation 给行业内 PE/PB 分位（分位=小数）；sw.share/returns/
      efficiency/dividend 是同行公司对照横断面；roe/pct/占比=小数
文档：docs/API.md「指数与行业」章、docs/GUIDE.md（全市场与行业）
"""
from __future__ import annotations

import wmshare

SYM = "600519"


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v:.2%}"


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    v = cli.sw.valuation(level=2)
    print(f"① sw.valuation(level=2) → {len(v)} 行（申万二级）")
    if len(v):
        r = v.iloc[0]
        pe = r.get("pe") or {}
        print(f"   {r.get('name')}：PE={pe.get('median')} 倍"
              f" 5年分位={_pct(r.get('pe_pct_5y'))} 股息率={_pct(r.get('div'))}")
        print(f"   列：{list(v.columns)[:10]}")

    s = cli.sw.share(SYM)
    print(f"\n② sw.share → {len(s)} 行（行业营收/净利/市值占比=小数）")
    if len(s):
        r = s.iloc[0]
        print(f"   {r.get('name')} 营收占比={_pct(r.get('revenue_share'))}"
              f" 净利占比={_pct(r.get('net_profit_share'))} 报告期={r.get('report_period')}")

    ret = cli.sw.returns(SYM)
    print(f"\n③ sw.returns → {len(ret)} 行（利润率=小数）")
    if len(ret):
        r = ret.iloc[0]
        print(f"   {r.get('name')} ROE(杜邦)={_pct(r.get('roe_dupont'))}"
              f" 毛利率={_pct(r.get('gross_margin'))} 净利率={_pct(r.get('net_margin'))}")

    eff = cli.sw.efficiency(SYM)
    print(f"\n④ sw.efficiency → {len(eff)} 行")
    if len(eff):
        r = eff.iloc[0]
        print(f"   {r.get('name')} 员工={r.get('employees')} 人"
              f" 人均创收={r.get('revenue_per_emp')} 元 人均创利={r.get('profit_per_emp')} 元")

    div = cli.sw.dividend(SYM)
    print(f"\n⑤ sw.dividend → {len(div)} 行")
    if len(div):
        r = div.iloc[0]
        print(f"   {r.get('name')} 股息率(TTM)={_pct(r.get('dividend_yield_ttm'))}"
              f" 分红率(TTM)={_pct(r.get('payout_ratio_ttm'))}")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
