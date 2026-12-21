"""ETF 九视图：身世与规模、净值/溢价/份额、持仓与分红。

前提：凭证可选——无凭证自动免注册免费试用；ETF 九视图是门面组合接口，按单票调用
运行：python examples/54_etf_views.py
学到：cli.etf.asset/card/div/nav/portfolio/premium/profile/rank/share 的返回
      形态；占净值比=小数、金额=元、份额=份；单票视图勿批量逐票
文档：docs/API.md「ETF」章、docs/GUIDE.md（核心概念·单位铁律）
"""
from __future__ import annotations

import wmshare

ETF = "510300"


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v:.2%}"


def _num(v: float | None) -> str:
    return "—" if v is None else f"{v:,.0f}"


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()
    est = cli.cost_estimate("etf.card", symbol=ETF)
    print(f"先问价：etf.card 预估 {est.get('ec_lo')}~{est.get('ec_hi')} EC（model={est.get('model')}）")

    a = cli.etf.asset(ETF)["data"]
    print(f"\n① asset 资产配置（占净值比=小数，net_asset=元）  {a.get('date')}")
    print(f"   股票 {_pct(a.get('stock_ratio'))} / 债券 {_pct(a.get('bond_ratio'))}"
          f" / 现金 {_pct(a.get('cash_ratio'))} / 其他 {_pct(a.get('other_ratio'))}")
    print(f"   net_asset={_num(a.get('net_asset'))} 元")

    card = cli.etf.card(ETF)["data"]
    print("\n② card 一页看全：")
    print(f"   nav={card['nav'].get('unit_nav')} ({card['nav'].get('date')})"
          f"  溢价率={_pct(card['premium'].get('premium_pct'))}"
          f"  close={card['quote'].get('close')} 元")
    print(f"   持仓 {len(card['portfolio'].get('holdings') or [])} 行"
          f"  份额={_num(card['share'].get('fd_share'))} 份  分红 {len(card['div'] or [])} 条")

    d = cli.etf.div(ETF)["data"]
    rows = d.get("rows") or []
    print(f"\n③ div 分红 {d.get('n')} 条；首条 {rows[0].get('date')} 每份现金 {rows[0].get('div_cash')} 元")

    n = cli.etf.nav(ETF)["data"]["latest"]
    print(f"\n④ nav 最新单位净值 {n.get('unit_nav')} ({n.get('date')})，累计 {n.get('accum_nav')}")

    p = cli.etf.portfolio(ETF)["data"]
    hs = p.get("holdings") or []
    print(f"\n⑤ portfolio 报告期 {p.get('date')}，前 3 大权重（ratio=小数）")
    for h in sorted(hs, key=lambda x: x.get("ratio") or 0, reverse=True)[:3]:
        print(f"   {h.get('code')} ratio={_pct(h.get('ratio'))} mkv={h.get('mkv')} 亿元")

    pr = cli.etf.premium(ETF)["data"]
    print(f"\n⑥ premium 溢价率={_pct(pr.get('premium_pct'))} close={pr.get('close')} 元"
          f" nav_date={pr.get('nav_date')}")

    prof = cli.etf.profile(ETF)["data"]["profile"]
    print(f"\n⑦ profile {prof.get('short_name')} / {prof.get('fund_type')}"
          f" / 管理 {prof.get('management')} / 费率 {prof.get('m_fee')}%")

    rk = cli.etf.rank(ETF, limit=10)["data"]
    print(f"\n⑧ rank as_of={rk.get('as_of')} 近1月涨跌={_pct(rk.get('chg_m1'))}"
          f" 20日净流入={rk.get('flow_20')} 亿元 日均成交额={rk.get('avg_amount')} 亿元")

    sh = cli.etf.share(ETF)["data"]
    print(f"\n⑨ share {sh.get('date')} 总份额={_num(sh.get('fd_share'))} 份")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
