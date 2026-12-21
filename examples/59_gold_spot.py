"""黄金与现货：上金所 gold.* 门面 + commodity.spot.* 底层函数（要 cli.call）。

前提：凭证可选——无凭证自动免注册免费试用；金交所与现货数据是两个面
运行：python examples/59_gold_spot.py
学到：cli.gold.symbols/bars/query_bars 是金交所现货日线；月/区间用 query_bars；
      spot.varieties/latest/daily/series 是现货市场快照（底层行数组，日期参数
      要传 day）；价=元、量按行读 unit；spot 返回 list 未转 DataFrame
文档：docs/API.md「A股数据」章、docs/GUIDE.md（核心概念）
"""
from __future__ import annotations

import wmshare


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    syms = cli.gold.symbols()
    print(f"① gold.symbols → {len(syms)} 个金交所现货品种")
    if len(syms):
        r = syms.iloc[0]
        print(f"   首行 {r.get('code')} close={r.get('close')} 元 ({r.get('date')})")

    bars = cli.gold.bars("Au99.99", n=30)
    print(f"\n② gold.bars('Au99.99', n=30) → {len(bars)} 根")
    if len(bars):
        r = bars.iloc[-1]
        print(f"   末行 {r.get('date')} close={r.get('close')} 元"
              f" percent={r.get('percent')}（小数）")

    qb = cli.gold.query_bars("Au99.99", begin="2026-01-01", end="2026-03-31", limit=10)
    print(f"\n③ gold.query_bars(区间) → {len(qb)} 行，首行 {qb.iloc[0].get('date') if len(qb) else '—'}")

    varieties = cli.call("spot.varieties")
    print(f"\n④ cli.call('spot.varieties') → {len(varieties)} 个现货品种（底层返回 list）")
    print("   ", ", ".join(str(v.get("name")) for v in varieties[:5]), "…")

    latest = cli.call("spot.latest")
    print(f"\n⑤ cli.call('spot.latest') → {len(latest)} 行")
    if latest:
        r = latest[0]
        print(f"   {r.get('name')}：spot_px={r.get('spot_px')} 元"
              f" near_px={r.get('near_px')} dom_px={r.get('dom_px')}")

    daily = cli.call("spot.daily", day="2026-12-14")
    print(f"\n⑥ cli.call('spot.daily', day='2026-12-14') → {len(daily)} 行")
    if daily:
        print(f"   {daily[0].get('name')} spot_px={daily[0].get('spot_px')} 元")

    series = cli.call("spot.series", name="铜", begin="2026-11-01",
                      end="2026-12-14", limit=2)
    print(f"\n⑦ cli.call('spot.series', name='铜') → {len(series)} 行")
    for r in series[:2]:
        print(f"   {r.get('date')} spot_px={r.get('spot_px')} 元")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
