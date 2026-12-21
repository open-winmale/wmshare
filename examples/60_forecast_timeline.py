"""业绩披露事件线：预告 / 快报（历史+最新）与预约披露历史 / 下次预约。

前提：凭证可选——无凭证自动免注册免费试用；A 股定期报告披露事件
运行：python examples/60_forecast_timeline.py
学到：forecast.yjyg/yjkb 是历史序列，yjyg_latest/yjkb_latest 是最新一条（dict）；
      disclosure_history 配 next_disclosure 看预约排期；next_disclosure 无记录
      返回 None（诚实空态，不是异常）；np_amp_*=同比小数
文档：docs/API.md「公告与研报」章、docs/GUIDE.md（核心概念）
"""
from __future__ import annotations

import wmshare

SYM = "600519"


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    yjyg = cli.forecast.yjyg(SYM, limit=10)
    print(f"① yjyg（业绩预告历史）→ {len(yjyg)} 行")
    if len(yjyg):
        r = yjyg.iloc[0]
        print(f"   {r.get('report_date')} {r.get('predict_type')}"
              f" np_amp_lower={r.get('np_amp_lower')}（同比小数）")

    yjyg_latest = cli.forecast.yjyg_latest(SYM)
    print(f"\n② yjyg_latest → {yjyg_latest.get('report_date') if yjyg_latest else '—'}"
          f" {yjyg_latest.get('predict_type') if yjyg_latest else ''}")

    yjkb = cli.forecast.yjkb(SYM, limit=10)
    print(f"\n③ yjkb（业绩快报历史）→ {len(yjkb)} 行")
    if len(yjkb):
        r = yjkb.iloc[0]
        print(f"   {r.get('report_date')} 净利={r.get('netprofit')} 元"
              f" np_yoy={r.get('np_yoy')}（小数）")

    yjkb_latest = cli.forecast.yjkb_latest(SYM)
    if yjkb_latest:
        print(f"\n④ yjkb_latest → {yjkb_latest.get('report_date')}"
              f" 净利={yjkb_latest.get('netprofit')} 元")
    else:
        print("\n④ yjkb_latest → None（暂无快报）")

    hist = cli.forecast.disclosure_history(SYM, limit=10)
    print(f"\n⑤ disclosure_history（预约披露历史）→ {len(hist)} 行")
    if len(hist):
        r = hist.iloc[0]
        print(f"   {r.get('report_date')} {r.get('report_type_name')}"
              f" 最新预约={r.get('latest_appoint_date')} 实际={r.get('actual_publish_date')}")

    nxt = cli.forecast.next_disclosure(SYM)
    print(f"\n⑥ next_disclosure → {nxt if nxt is not None else 'None（暂无下次预约披露）'}")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
