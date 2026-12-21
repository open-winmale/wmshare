"""历史分钟分时：cli.kline.min_bars（seal 档，cn/hk/us 三市场）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）
运行：python examples/38_minute_bars.py
学到：分时语义=分钟收盘+量额（2026-12-08 起 seal 档带采样 OHLC，quality=sampled；
      更早档无 OHLC，不做 OHLC 伪造）；bars 的 volume/amount
      为当日**累计**，分钟增量=相邻行差分（本例演示一行 diff）；收盘档桶数
      CN 241 / HK ≈331（半日市减半）/ US ≈391（跨北京午夜）；滚动保留近期
      交易日，day 缺省=最新已 seal 交易日；当日实时另见 cli.kline.min1；ETF
      （510300）与港股（00700，5 位补零）/美股（AAPL）同入口，从上线日起累积
文档：docs/GUIDE.md「行情」节 · API.md「行情K线」章
"""

from __future__ import annotations

from typing import Any

import wmshare
from wmshare.errors import WmshareError


def main(cli: Any = None) -> None:
    if cli is None:
        cli = wmshare.Client.from_env()

    print("== 1. 指定交易日的分时包（600519 @ 2026-11-27） ==")
    pack = cli.kline.min_bars("600519", "2026-11-27")
    if not isinstance(pack, dict) or not pack.get("bars"):
        print("  该日无 seal 档（未 seal/停牌/非交易日）——缺省 day 取最新已 seal 交易日")
        pack = cli.kline.min_bars("600519")
    if not isinstance(pack, dict) or not pack.get("bars"):
        print("  尚无分时档（累积路线 2026-11-28 起每日 seal）")
        return
    bars = pack["bars"]
    print(f"  交易日={pack['trading_day']}  桶数={pack['bar_n']}  seal 时刻={pack['updated_at']}")

    print("== 2. 分时桶（前 3 行；volume/amount 为当日累计） ==")
    for b in bars[:3]:
        print(f"  {b.get('t')}  close={b.get('close')}  累计量={b.get('volume')}"
              f"  累计额={b.get('amount'):.0f}  ticks={b.get('n')}")

    print("== 3. 分钟增量 = 相邻行差分（客户端一行 diff，零 EC） ==")
    vols = [float(b.get("volume") or 0) for b in bars]
    deltas = [round(vols[i] - vols[i - 1], 3) for i in range(1, len(vols))]
    print(f"  首 3 个分钟增量（手）: {deltas[:3]}")
    print(f"  全天总量 = 末行累计 {vols[-1]:.0f}（股，SDK units 已 ×100 换算）")

    print("== 4. ETF 同入口（510300；ETF 档从上线日起累积） ==")
    etf = cli.kline.min_bars("510300")
    if not isinstance(etf, dict) or not etf.get("bars"):
        print("  ETF 尚无分时档（上线后首个交易日 15:40 起累积；与股票同一 raw/V2 集合）")
    else:
        print(f"  交易日={etf['trading_day']}  桶数={etf['bar_n']}（与股票同一 raw/V2 集合）")

    print("== 5. 港股/美股同入口（00700 5 位补零 / AAPL ticker；2026-12 三市场） ==")
    for sym in ("00700", "AAPL"):
        pack_x = cli.kline.min_bars(sym)
        if not isinstance(pack_x, dict) or not pack_x.get("bars"):
            print(f"  {sym} 尚无分时档（hk/us seal 自 2026-12 上线起累积）")
        else:
            print(f"  {sym} 交易日={pack_x['trading_day']}  桶数={pack_x['bar_n']}"
                  f"（hk/seal 16:40 / us 凌晨 05:40 落档）")


if __name__ == "__main__":
    try:
        main()
    except WmshareError as e:
        print(f"取数失败：{e}")
