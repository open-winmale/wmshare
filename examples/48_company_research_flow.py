"""公司基本面研究动线：按「估值位置 → 盈利质量 → 成长 → 同业坐标 → 资金面」走一遍。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）；cn 客户端
运行：python examples/48_company_research_flow.py
学到：一只票的研究动线怎么用现有接口拼——分位锚定与序列锚定的区别、单季
序列只认四个流量码、行业内分位不用自己算、龙虎榜榜单面与席位面的分工
文档：docs/GUIDE.md·单票菜谱、docs/GUIDE.md「两个会误导的口径：PEG 与 DCF」、
docs/INDICATORS.md（选码纪律）、docs/API.md·龙虎榜章

关键边界（照抄前先读）：
  - **率一律是小数**（0.332 = 33.2%），金额=元、量=股；不要自己再 /100；
  - 分位类指标码锚定**当前时点**（period=snapshot/percentile），只能取当下值；
    要历史序列得走 `indicator.history` 的报告期轴或 kline/valuation 的日期轴；
  - `indicator.history` 拒绝「滑期恒定」的码（`_LAST` 结尾的截面码、窗口均值码、
    当前时点快照码 period=snapshot）——它们多期取数会逐期返回同一个数；
  - 单季序列只有四个流量码有现成实现（`_SQ` 结尾族），比率码不可差分、不要自算；
  - 目录里已有的码不要自己算（eval 按标的数逐票计费 EC，自算口径必然漂移）；
  - 龙虎榜榜单面给席位买卖**汇总额**，席位面给**逐营业部明细**，两者不可互推；
    席位面一行=一席位一侧（同席位买卖各一行），要看单席位净额需按 exalter 聚合。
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


def _yi(value: object) -> str:
    """元 → 亿元（展示层换算；接口返回一律是元）。"""
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "—"
    if math.isnan(number):
        return "—"
    return f"{number / 1e8:,.2f}"


SYM = "600519"
# 龙虎榜是事件表：蓝筹常年不上榜，换一只活跃股才看得到席位明细。
HOT_SYM = "000530"


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    # ---- 第 1 步：估值位置——不是「PE 多少」，而是「在历史上什么水位」 ----
    # 分位码锚定当前时点（period=snapshot/percentile），只能取当下值。
    pos = cli.indicator.metrics(SYM, [
        "$PE_TTM_LAST", "$PCT_PE_TTM_10Y_LAST", "$ROE_TTM_LAST",
    ])
    pe = pos.get("$PE_TTM_LAST")
    pct = pos.get("$PCT_PE_TTM_10Y_LAST")
    print(f"【1】{SYM} 估值位置")
    print(f"  PE(TTM) {_num(pe)} 倍；近 10 年 PE 分位 {_pct(pct)}"
          f"（{'低于' if (pct or 1) < 0.5 else '高于'}历史中位）")
    print(f"  ROE(TTM) {_pct(pos.get('$ROE_TTM_LAST'))}")

    # ---- 第 2 步：盈利质量与成长——用报告期轴拿多年序列（不是分位） ----
    # history 的 period 升序（旧→新）；值为 nil 的期不出行（缺行=该期无值）。
    hist = cli.indicator.history(SYM, ["$ROE_TTM", "$GM", "$TR_TTM"],
                                 freq="annual", periods=5)
    print("\n【2】盈利质量与成长（近 5 个年报期）")
    periods = sorted(hist["period"].unique())
    for period in periods:
        seg = hist[hist["period"] == period].set_index("code")["metric_value"]
        print(f"  {period}  营收 {_yi(seg.get('$TR_TTM'))} 亿  "
              f"毛利率 {_pct(seg.get('$GM'))}  ROE {_pct(seg.get('$ROE_TTM'))}")
    if len(periods) >= 2:
        first = hist[(hist["period"] == periods[0]) & (hist["code"] == "$TR_TTM")]
        last = hist[(hist["period"] == periods[-1]) & (hist["code"] == "$TR_TTM")]
        if len(first) and len(last):
            a = float(first["metric_value"].iloc[0])
            b = float(last["metric_value"].iloc[0])
            spans = len(periods) - 1
            if a > 0 and b > 0 and spans > 0:
                cagr = (b / a) ** (1 / spans) - 1
                print(f"  营收 {spans} 年复合增速 {_pct(cagr)}"
                      f"（{periods[0]}→{periods[-1]}，非单年同比）")

    # ---- 第 3 步：季报轴（累计口径）——注意 TTM/累计 ≠ 单季 ----
    # 季报轴上的 $TR_TTM 是「截至该季报期的滚动十二个月」，不是单季营收。
    # 要真正的单季序列用 _SQ 结尾的族码（营收/净利/经营现金流/扣非净利四个
    # 流量码有现成实现）；比率类码不可差分，不要自己算单季。
    try:
        q = cli.indicator.history(SYM, ["$TR_TTM"], freq="quarter", periods=4)
        print("\n【3】季报轴营收（TTM 滚动口径，近 4 期）")
        for _, r in q.iterrows():
            print(f"  {r['period']}  {_yi(r['metric_value'])} 亿"
                  f"  [units={r['units']}]")
        print("  说明：这是 TTM 滚动值；单季值要走 TR_SQ 族的 freq='quarter'")
    except wmshare.WmshareError as exc:
        print(f"\n【3】季报轴营收：{exc}")

    # ---- 第 4 步：同业坐标——行业内分位由服务端算好（1=行业最高） ----
    ind = cli.indicator.get(SYM, "$CUR_IND_ROE_PCT_LAST")
    print("\n【4】同业坐标")
    print(f"  ROE 行业内分位 {_pct(ind)}"
          f"（1=行业最高；行业横截面明细走 cli.sw 五面）")

    # ---- 第 5 步：资金面——榜单面给汇总额，席位面给逐营业部明细 ----
    # 用活跃股演示：蓝筹多数交易日不上榜（事件表，无行=当天没上）。
    events = cli.toplist.by_symbol(HOT_SYM, limit=5)
    print(f"\n【5】资金面：龙虎榜（{HOT_SYM}）")
    if events.empty:
        print("  近 5 次无上榜记录（事件表：未上榜无行，不是补零序列）")
    else:
        for _, r in events.head(3).iterrows():
            print(f"  {r['date']}  涨跌 {_pct(r['pct_chg'])}  "
                  f"换手 {_num(r['turnover_rate'])}  "
                  f"榜单席位净买 {_yi(r['net_amount'])} 亿  [{r['reason']}]")
        # 席位面：谁在买。行=一席位一侧，按 net_buy 降序（净买在前）。
        seats = cli.toplist.seats_by_symbol(HOT_SYM, limit=20)
        if seats.empty:
            print("  （该票无席位明细——榜单存在但明细未覆盖）")
        else:
            buys = seats[seats["side"] == "buy"].head(3)
            print("  席位买入前列（行是单侧成交，单席位净额需按 exalter 自聚合）：")
            for _, r in buys.iterrows():
                print(f"    {r['date']}  {r['exalter']}  "
                      f"买入 {_yi(r['buy'])} 亿 / 卖出 {_yi(r['sell'])} 亿 / "
                      f"净 {_yi(r['net_buy'])} 亿")

    print("\n提示：第 1 步的分位码是当前时点值，不能当历史序列用；"
          "PEG/DCF 码口径特殊（见 GUIDE），不要用于跨期对比。")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as exc:  # 消息自带修复步骤
        print(exc)
