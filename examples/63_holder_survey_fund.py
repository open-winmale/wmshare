"""机构持仓 / 调研纪要 / 公募基金持仓：三类只有底层函数的域用 cli.call。

前提：凭证可选——无凭证自动免注册免费试用；这三族没有 cli.<ns>.<method> 门面
运行：python examples/63_holder_survey_fund.py
学到：cli.call("<domain>.<fn>", **params) 的返回是原始行数组（list[dict]），
      要自己组织打印；holdings 先看 org_types 枚举再用主表；survey 的 stats
      是统计口径、detail 才是正文；基金用 6 位基金代码
文档：docs/API.md「公告与研报」章、docs/GUIDE.md（核心概念）
"""
from __future__ import annotations

import wmshare

STOCK = "600519"
SURVEY_SYM = "000001"
FUND = "530010"


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    orgs = cli.call("holdings.org_types")
    print(f"① holdings.org_types → {len(orgs)} 类机构："
          + ", ".join(f"{o.get('code')}={o.get('name')}" for o in orgs[:4]))

    latest = cli.call("holdings.main_latest", sym=STOCK)
    print(f"\n② holdings.main_latest({STOCK}) → {len(latest)} 行")
    if latest:
        r = latest[0]
        print(f"   {r.get('date')} {r.get('name')} {r.get('org_type_name')}"
              f" 持股占流通比={r.get('free_ratio')}% 市值={r.get('hold_value')} 元")

    hist = cli.call("holdings.main", sym=STOCK, limit=2)
    print(f"\n③ holdings.main({STOCK}, limit=2) → {len(hist)} 行；"
          f"首行 {hist[0].get('date') if hist else '—'}")

    stats = cli.call("survey.stats", sym=SURVEY_SYM, limit=2)
    print(f"\n④ survey.stats({SURVEY_SYM}) → {len(stats)} 条调研统计")
    if stats:
        r = stats[0]
        print(f"   {r.get('date')} {r.get('way')} 参与={r.get('org_count')}"
              f" 接待人员={r.get('org_name')}")

    stat_events = cli.call("survey.stat_events", sym=SURVEY_SYM, limit=2)
    print(f"\n⑤ survey.stat_events → {len(stat_events)} 条"
          f" 首条 {stat_events[0].get('date') if stat_events else '—'}")

    detail = cli.call("survey.detail", sym=SURVEY_SYM, limit=1)
    print(f"\n⑥ survey.detail → {len(detail)} 行正文")
    if detail:
        print(f"   正文长度 {len(detail[0].get('content') or '')} 字"
              f" 调研日 {detail[0].get('date')}")

    detail_events = cli.call("survey.detail_events", sym=SURVEY_SYM, limit=2)
    print(f"\n⑦ survey.detail_events → {len(detail_events)} 条"
          f" 首条 {detail_events[0].get('date') if detail_events else '—'}")

    periods = cli.call("fund.periods", sym=FUND)
    print(f"\n⑧ fund.periods({FUND}) → {len(periods)} 个报告期（首期 {periods[0].get('date') if periods else '—'}）")

    fund_latest = cli.call("fund.holdings_latest", sym=FUND)
    print(f"\n⑨ fund.holdings_latest → {len(fund_latest)} 只重仓股"
          f" 首只 {fund_latest[0].get('stock_name') if fund_latest else '—'}")
    if fund_latest:
        r = fund_latest[0]
        # fund.* 是原始口径，不做单位换算：nav_ratio 本身就是百分数数值
        # （0.03=0.03%），hold_shares=万股、hold_value=万元（见 docs/API.md 单位口径）。
        print(f"   {r.get('stock_code')} 占净值比={r.get('nav_ratio')}%"
              f" 持股={r.get('hold_shares')} 万股 市值={r.get('hold_value')} 万元")

    held = cli.call("fund.holdings", sym=FUND, report_date="2026-09-30", limit=2)
    print(f"\n⑩ fund.holdings(报告期 2026-09-30) → {len(held)} 行"
          f"{'（该期无披露=空 list，不是报错）' if not held else ''}")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
