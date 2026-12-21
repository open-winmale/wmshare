"""盈利预测四面：一致预期 / 分券商明细 / 评级统计 / 研报列表。

前提：凭证可选——无凭证自动免注册免费试用；四个接口均按单票查
运行：python examples/55_estimates.py
学到：query_forecast 一致预期 ≠ query_forecast_detail 分券商明细；评级统计看
      多空家数、reports 是研报元数据（title/rating/report_url）；EPS=元/股
文档：docs/API.md「公告与研报」章、docs/GUIDE.md（核心概念）
"""
from __future__ import annotations

import wmshare

SYM = "600519"


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    fc = cli.estimates.query_forecast(SYM, limit=10)
    print(f"① query_forecast（一致预期）→ {len(fc)} 行")
    if len(fc):
        r = fc.iloc[0]
        print(f"   {r.get('org_name')}  {r.get('publish_date')}"
              f"  EPS1={r.get('eps1')} 元/股  PE1={r.get('pe1')} 倍")
        print(f"   列：{list(fc.columns)[:8]}")

    detail = cli.estimates.query_forecast_detail(SYM, limit=10)
    print(f"\n② query_forecast_detail（分券商明细）→ {len(detail)} 行")
    if len(detail):
        r = detail.iloc[0]
        print(f"   {r.get('org_name')} / 研究员 {r.get('researcher')}"
              f" / 评级 {r.get('rating')} / EPS1={r.get('eps1')} 元/股")

    rating = cli.estimates.query_rating(SYM, limit=10)
    print(f"\n③ query_rating（评级统计）→ {len(rating)} 行")
    if len(rating):
        r = rating.iloc[0]
        print(f"   {r.get('security_name')} {r.get('date_type')} 综合评级={r.get('compre_rating')}"
              f" 机构数={r.get('rating_org_num')} 买入={r.get('rating_buy_num')}")

    reports = cli.estimates.query_reports(SYM, limit=10)
    print(f"\n④ query_reports（研报元数据）→ {len(reports)} 行")
    if len(reports):
        r = reports.iloc[0]
        print(f"   {r.get('publish_date')} {r.get('org_sname')} {r.get('rating')}"
              f"：{r.get('title')}")
        print(f"   report_url={str(r.get('report_url'))[:60]}…")

    print("\n口径：EPS=元/股、PE=倍；一致预期是汇总行，机构名称/评级明细在 detail。")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
