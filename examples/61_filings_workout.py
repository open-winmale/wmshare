"""定期报告清单 + 契约套利：filings.list/latest 与 workout.board/query。

前提：凭证可选——无凭证自动免注册免费试用；filings 按 report_date 报告期，
      workout 是进行中要约收购/吸收合并等「契约」事件板
运行：python examples/61_filings_workout.py
学到：filings.list 返回 DataFrame（title/pdf_url/report_date）；workout.board
      是信封 {ok,as_of,data:{deals,quotes}}，quotes 是 code→价字典（元）；
      workout.query 单票条款是 DataFrame（offerPrice=元、exchangeRatio=小数）；
      dealType=contract/tender/merger 以行内值为准
文档：docs/API.md「公告与研报」章、docs/GUIDE.md（核心概念）
"""
from __future__ import annotations

import wmshare

SYM = "600519"
WORKOUT_SYM = "600567"


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    reports = cli.filings.list(SYM, kind="annual", limit=10)
    print(f"① filings.list → {len(reports)} 条年报")
    if len(reports):
        r = reports.iloc[0]
        print(f"   {r.get('notice_date')} {r.get('notice_type')} {r.get('title')}")

    latest = cli.filings.latest(SYM, kind="annual")
    print(f"\n② filings.latest → {latest.get('report_date') if latest else '—'}"
          f" {latest.get('title') if latest else ''}")

    board = cli.workout.board()
    data = board.get("data") or {}
    deals = data.get("deals") or []
    quotes = data.get("quotes") or {}
    print(f"\n③ workout.board as_of={board.get('as_of')} deals={len(deals)}"
          f" quotes={len(quotes)} 只（价=元）")
    for d in deals[:2]:
        print(f"   {d.get('targetName')} {d.get('dealType')} 要约价={d.get('offerPrice')} 元"
              f" 公告={d.get('announceDate')}")

    terms = cli.workout.query(WORKOUT_SYM)
    print(f"\n④ workout.query({WORKOUT_SYM}) → {len(terms)} 条条款")
    if len(terms):
        r = terms.iloc[0]
        print(f"   {r.get('targetName')} {r.get('dealType')} offerPrice={r.get('offerPrice')} 元"
              f" exchangeRatio={r.get('exchangeRatio')} 可算={r.get('computable')}")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
