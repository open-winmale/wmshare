"""沪深300 PE 均值回归：绝对 PE 估值带、三档分批买卖，固定 10 年 510300 回测（方法演示）。

前提：凭证可选——无凭证自动免注册免费试用（联网）；周 K 600 根 + 指数趋势缓存约 4 万 EC
运行：python examples/65_pe_reversion.py
学到：index.trend 服务端预计算整体法 PE/PB/股息率与 3/5/10 年分位（免逐票抓三表）；
      PE ≤10.4/10.1/9.8 分三档买 30%/30%/40%、PE ≥14.2/14.7/15.2 逐档卖；
      周线信号、次周开盘成交、整手、佣金与滑点计入，并附买入持有对照；
      历史回测不代表未来，仅方法演示，不构成投资建议
文档：docs/GUIDE.md（核心概念）、docs/API.md「指数与行业」章
"""
from __future__ import annotations

import math
from datetime import date
from typing import Any

import wmshare
from wmshare import WmshareError

INDEX_KEY = "index.hs300"
ETF = "510300"
WINDOW_START = "2016-12-29"        # 固定 10 年窗口起点（首个周线信号 2017-01-01）
BUY_PE = (10.4, 10.1, 9.8)         # 三档买入阈值（越跌越买）
BUY_WEIGHTS = (0.30, 0.30, 0.40)   # 总权益比例 30/30/40
SELL_PE = (14.2, 14.7, 15.2)       # 三档卖出阈值（越高越卖）
INITIAL = 100_000.0
FEE_RATE = 0.0003                  # 佣金 0.03%
MIN_FEE = 5.0                      # 单笔最低 5 元
SLIPPAGE = 0.0002                  # 单边滑点 0.02%
LOT = 100                          # 100 股整手


def _rows(frame: Any) -> list[dict[str, Any]]:
    """DataFrame / list[dict] 统一成 list[dict]（回放/桩注入时形态一致）。"""
    if hasattr(frame, "to_dict"):
        return list(frame.to_dict("records"))
    return [dict(r) for r in frame]


def _pe_on_dates(points: list[dict[str, Any]], days: list[str]) -> list[float | None]:
    """每个日期取「当日或之前最近一个」trend PE（只用当时已知数据，避免前视）。"""
    ordered = sorted(
        (str(p["date"])[:10], float(p["pe"]))
        for p in points if p.get("pe") is not None
    )
    out: list[float | None] = []
    j = -1
    for day in days:
        while j + 1 < len(ordered) and ordered[j + 1][0] <= day:
            j += 1
        out.append(ordered[j][1] if j >= 0 else None)
    return out


def _fee(amount: float) -> float:
    return max(amount * FEE_RATE, MIN_FEE)


def _sharpe(rets: list[float]) -> float:
    """周收益年化夏普（无风险利率取 0；分母为总体标准差）。"""
    n = len(rets)
    if n < 2:
        return 0.0
    mean = sum(rets) / n
    var = sum((r - mean) ** 2 for r in rets) / n
    return mean / math.sqrt(var) * math.sqrt(52) if var > 0 else 0.0


def _curve_stats(nav: list[tuple[str, float]], initial: float = INITIAL) -> dict[str, Any]:
    """由净值曲线汇总总收益 / 几何年化 / 夏普 / 最大回撤及其峰谷日期。"""
    values = [float(v) for _, v in nav]
    years = (date.fromisoformat(nav[-1][0]) - date.fromisoformat(nav[0][0])).days / 365.25
    total = values[-1] / initial - 1
    cagr = (values[-1] / initial) ** (1 / years) - 1 if years > 0 else 0.0
    rets: list[float] = []
    prev = initial
    for v in values:
        rets.append(v / prev - 1)
        prev = v
    peak, peak_date, mdd = initial, nav[0][0], 0.0
    trough_date = nav[0][0]
    peak_at_mdd = nav[0][0]
    for d, v in nav:
        if v > peak:
            peak, peak_date = v, d
        dd = v / peak - 1
        if dd < mdd:
            mdd, trough_date, peak_at_mdd = dd, d, peak_date
    return {
        "start": nav[0][0], "end": nav[-1][0], "years": years,
        "final": values[-1], "total_return": total, "cagr": cagr,
        "sharpe": _sharpe(rets), "max_drawdown": mdd,
        "drawdown_peak": peak_at_mdd, "drawdown_trough": trough_date,
    }


def run_backtest(bars: list[dict[str, Any]], points: list[dict[str, Any]],
                 spot: float | None = None, spot_date: str | None = None,
                 start_date: str = WINDOW_START, initial: float = INITIAL) -> dict[str, Any]:
    """周线绝对 PE 估值带：信号周末确认 → 次周开盘分三档买卖。

    bars: 周 K（date/open/close，升序；date 为周线标签）
    points: index.trend 的 PE 序列（date/pe）
    每档买入预算 = 次周开盘时总权益 × 档位权重（复投）；卖出逐档清仓。
    """
    bars = sorted(bars, key=lambda r: str(r["date"])[:10])
    if len(bars) < 2:
        raise ValueError("周 K 不足：至少需要 2 根")
    week_dates = [str(b["date"])[:10] for b in bars]
    pe_on = _pe_on_dates(points, week_dates)
    start_i = next((i for i in range(1, len(bars))
                    if week_dates[i - 1] >= start_date and pe_on[i - 1] is not None), None)
    if start_i is None:
        raise ValueError(f"起始信号日 {start_date} 之后没有可用 PE 与周 K")

    start_nav_date = week_dates[start_i - 1]
    cash = initial
    held: list[dict[str, Any] | None] = [None] * len(BUY_PE)
    trades: list[dict[str, Any]] = []
    nav: list[tuple[str, float]] = [(start_nav_date, initial)]
    exposures: list[float] = [0.0]
    held_counts: list[int] = [0]
    cycles = 0
    cycle_active = False

    for i in range(start_i, len(bars)):
        bar = bars[i]
        signal_date = week_dates[i - 1]
        exec_date = week_dates[i]
        pe = pe_on[i - 1]
        if pe is None:
            continue
        exec_open = float(bar["open"])
        exec_close = float(bar["close"])
        equity_open = cash + sum(h["qty"] for h in held if h is not None) * exec_open
        opened_this_week = False
        closed_this_week = False

        for k in range(len(BUY_PE)):
            if held[k] is None and pe <= BUY_PE[k]:
                price = exec_open * (1 + SLIPPAGE)
                budget = min(cash, equity_open * BUY_WEIGHTS[k])
                qty = int(budget // (price * LOT)) * LOT
                amount = qty * price
                fee = _fee(amount)
                if qty > 0 and amount + fee <= cash:
                    cash -= amount + fee
                    cost = amount + fee
                    held[k] = {"qty": qty, "cost": cost, "index": i, "date": exec_date}
                    trades.append({
                        "side": "buy", "date": exec_date, "signal_date": signal_date,
                        "tranche": k + 1, "pe": round(pe, 2), "threshold": BUY_PE[k],
                        "price": round(price, 3), "qty": qty, "amount": round(amount, 2),
                        "fee": round(fee, 2), "weight": BUY_WEIGHTS[k],
                    })
                    opened_this_week = True
            elif held[k] is not None and pe >= SELL_PE[k]:
                pos = held[k]
                assert pos is not None
                price = exec_open * (1 - SLIPPAGE)
                amount = pos["qty"] * price
                fee = _fee(amount)
                cash += amount - fee
                pnl = amount - fee - pos["cost"]
                trades.append({
                    "side": "sell", "date": exec_date, "signal_date": signal_date,
                    "tranche": k + 1, "pe": round(pe, 2), "threshold": SELL_PE[k],
                    "price": round(price, 3), "qty": pos["qty"],
                    "amount": round(amount, 2), "fee": round(fee, 2),
                    "pnl": round(pnl, 2),
                    "ret": round(pnl / pos["cost"], 4) if pos["cost"] else 0.0,
                    "hold_weeks": i - pos["index"],
                })
                held[k] = None
                closed_this_week = True

        if opened_this_week:
            cycle_active = True
        if closed_this_week and cycle_active and all(h is None for h in held):
            cycles += 1
            cycle_active = False

        market_value = sum(h["qty"] for h in held if h is not None) * exec_close
        total = cash + market_value
        nav.append((exec_date, total))
        exposures.append(market_value / total if total > 0 else 0.0)
        held_counts.append(sum(1 for h in held if h is not None))

    last_date = nav[-1][0]
    if spot is not None and spot_date and spot_date > last_date:
        market_value = sum(h["qty"] for h in held if h is not None) * spot
        nav.append((spot_date, cash + market_value))

    stats = _curve_stats(nav, initial)
    sells = [t for t in trades if t["side"] == "sell"]
    stats.update({
        "n_trades": len(trades),
        "n_buys": len(trades) - len(sells),
        "n_sells": len(sells),
        "cycles": cycles,
        "exposure": sum(exposures) / len(exposures) if exposures else 0.0,
        "invested_ratio": (sum(1 for c in held_counts if c > 0) / len(held_counts)
                           if held_counts else 0.0),
        "full_position_ratio": (sum(1 for c in held_counts if c == len(BUY_PE)) / len(held_counts)
                                if held_counts else 0.0),
        "n_weeks": len(held_counts),
    })
    return {"nav": nav, "trades": trades, "summary": stats, "start": start_nav_date}


def buy_and_hold(bars: list[dict[str, Any]], start_date: str,
                 spot: float | None = None, spot_date: str | None = None,
                 initial: float = INITIAL) -> list[tuple[str, float]]:
    """同期买入持有：以起始信号周收盘价买入，前复权价格口径、不含费用。"""
    ordered = sorted(bars, key=lambda r: str(r["date"])[:10])
    start_i = next((i for i, b in enumerate(ordered)
                    if str(b["date"])[:10] >= start_date), None)
    if start_i is None:
        raise ValueError(f"买入持有找不到起始周 {start_date}")
    start_price = float(ordered[start_i]["close"])
    nav = [(str(ordered[start_i]["date"])[:10], initial)]
    for b in ordered[start_i + 1:]:
        nav.append((str(b["date"])[:10], initial * float(b["close"]) / start_price))
    if spot is not None and spot_date and spot_date > nav[-1][0]:
        nav.append((spot_date, initial * spot / start_price))
    return nav


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env(max_limit=None)
    try:
        est = cli.cost_estimate("kline.bars", symbol=ETF, n=600, freq="W", adj="qfq")
        print(f"成本预估（周 K 600 根）：{est.get('ec_lo')}~{est.get('ec_hi')} EC")

        trend = cli.index.trend(INDEX_KEY, window="10y")
        data = trend.get("data") or {}
        if not data.get("ok"):
            print("index.trend 缓存未就绪（显式空态），稍后重试；不拿空数据冒充。")
            return

        points = sorted(_rows(data["points"]), key=lambda r: str(r["date"])[:10])
        bars = sorted(_rows(cli.kline.bars(ETF, n=600, freq="W", adj="qfq")),
                      key=lambda r: str(r["date"])[:10])
        recent = sorted(_rows(cli.kline.bars(ETF, n=5, adj="qfq")),
                        key=lambda r: str(r["date"])[:10])
        if not points or not bars:
            print("估值或周 K 为空：跳过回测。")
            return
        if recent:
            spot, spot_date = float(recent[-1]["close"]), str(recent[-1]["date"])[:10]
        else:
            spot, spot_date = float(bars[-1]["close"]), str(bars[-1]["date"])[:10]

        result = run_backtest(bars, points, spot=spot, spot_date=spot_date)
        summary = result["summary"]
        trades = result["trades"]
        bench_nav = buy_and_hold(bars, result["start"], spot, spot_date)
        bench = _curve_stats(bench_nav)

        latest = points[-1]
        print(f"\n① 指数估值（服务端预计算）：index.trend('{INDEX_KEY}', window='10y')"
              f" → {len(points)} 点，{str(points[0]['date'])[:10]} → {str(latest['date'])[:10]}")
        print(f"   最新 PE {float(latest['pe']):.2f} 倍 · 10 年分位 {float(data['pe_pct']):.1%}"
              f" · PB {float(latest['pb']):.2f} 倍（分位 {float(data['pb_pct']):.1%}）"
              f" · 股息率 {float(data['dy']):.2%}（分位 {float(data['dy_pct']):.1%}）")
        print(f"② ETF：{ETF} 周 K {len(bars)} 根（{str(bars[0]['date'])[:10]} → "
              f"{str(bars[-1]['date'])[:10]}），最新收盘 {spot:.3f}（{spot_date}）")
        print("   规则：PE ≤10.4/10.1/9.8 分三档买 30%/30%/40%；"
              "PE ≥14.2/14.7/15.2 逐档卖；周末信号、次周开盘成交")
        print(f"   成本：整手 {LOT} 股 · 佣金 {FEE_RATE:.2%}（最低 {MIN_FEE:.0f} 元）"
              f" · 单边滑点 {SLIPPAGE:.2%} · 无印花税")
        print(f"   成交 {summary['n_trades']} 次（{summary['n_buys']} 买 / {summary['n_sells']} 卖）：")
        for t in trades:
            if t["side"] == "buy":
                tail = f" 权重 {t['weight']:.0%}"
                op = "≤"
            else:
                tail = f" pnl={t['pnl']:+.2f} ret={t['ret']:+.2%} 持有 {t['hold_weeks']} 周"
                op = "≥"
            print(f"   {t['date']} {t['side']} 第{t['tranche']}档 @ {t['price']:.3f}"
                  f" × {t['qty']} 股  [信号 {t['signal_date']} PE {t['pe']:.2f}"
                  f" {op} {t['threshold']:.2f}]{tail}")

        print(f"\n③ 回测汇总（固定 10 年窗口 {WINDOW_START} → {spot_date}；"
              f"首个周线信号 {summary['start']}；初始 {INITIAL:,.0f} 元，{summary['years']:.2f} 年）")
        print(f"   策略：总收益 {summary['total_return']:+.2%} 年化 {summary['cagr']:+.2%}"
              f" 夏普 {summary['sharpe']:.2f} 最大回撤 {summary['max_drawdown']:.2%}")
        print(f"   买入持有：总收益 {bench['total_return']:+.2%} 年化 {bench['cagr']:+.2%}"
              f" 夏普 {bench['sharpe']:.2f} 最大回撤 {bench['max_drawdown']:.2%}")
        print(f"   成交 {summary['n_trades']} 次（{summary['n_buys']} 买 / {summary['n_sells']} 卖，"
              f"{summary['cycles']} 轮完整买卖）平均仓位 {summary['exposure']:.1%}"
              f" 有持仓时间 {summary['invested_ratio']:.1%}")
        print("   提示：历史回测不代表未来；仅方法演示，不构成投资建议。")
    except WmshareError as exc:
        print(f"取数失败：code={exc.code} {exc}")


if __name__ == "__main__":
    main()
