"""融资事件盘点：一家公司「融过多少资、发过哪些债」的两面取数动线。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）；cn 客户端
运行：python examples/49_financing_events.py
学到：融资事件面与债券发行面的行合同、覆盖边界的诚实解读（行数≠融资史）、
两域分工（financing=发行事件清单视角，cbond=可转债二级行情/条款面）
文档：docs/API.md·财务基本面章、docs/GUIDE.md·按需取数

关键边界（照抄前先读）：
  - **金额=元**（amount 募资金额 / scale 发行规模），**率=小数**（dividend_rate
    票面股息率 / coupon_ir 票面利率）；展示亿/百分号自己换算；
  - `events` 只收股权融资（首发/增发/配股），三字段全必填；优先股独立面
    `preshares`、债券面 `bonds`——三面字段各自完备，无稀疏并集宽表；
  - 数据来自清洗采样档，对老票/旧事件时点覆盖有限——**行数 ≠ 完整融资史**，
    不要据此断言「只融过 N 次」；
  - 可转债上市后的行情/K 线/条款细则走 `cli.cbond`，本面只给「发行事件」清单。
"""
from __future__ import annotations

import wmshare

SYMBOL = "600036"  # 招商银行：历史配股 + 可转债（招行转债），两块都有数据的样本


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    ev = cli.financing.events(SYMBOL)
    print(f"== {SYMBOL} 股权融资事件（{len(ev)} 行，date 降序）==")
    for _, row in ev.iterrows():
        amount = float(row["amount"]) / 1e8 if row["amount"] is not None else None
        amount_s = f"{amount:.2f}亿" if amount else "-"
        print(f"  {row['date'] or '(无日期)':10} {row['kind']:6} 募资 {amount_s}")

    pre = cli.financing.preshares(SYMBOL)
    if len(pre):
        print(f"== 优先股发行（{len(pre)} 行）==")
        for _, row in pre.iterrows():
            amount = float(row["amount"]) / 1e8 if row["amount"] is not None else None
            rate = row["dividend_rate"]
            rate_s = f"{float(rate) * 100:.2f}%" if rate is not None else "-"
            print(f"  {row['name']:14} 募资 {amount:.2f}亿 股息率 {rate_s} 用途 {row['purpose'][:16]}")

    bd = cli.financing.bonds(SYMBOL)
    print(f"== {SYMBOL} 债券发行（{len(bd)} 行，notice_date 降序）==")
    for _, row in bd.iterrows():
        scale = float(row["scale"]) / 1e8 if row["scale"] is not None else None
        scale_s = f"{scale:.0f}亿" if scale else "-"
        coupon = row["coupon_ir"]
        coupon_s = f"{float(coupon) * 100:.2f}%" if coupon is not None else "-"
        print(f"  {row['notice_date'] or '-':10} {row['name']:10} {row['kind']:6} "
              f"规模 {scale_s:8} 票面 {coupon_s}")

    me = cli.notice.major_events(SYMBOL, limit=10)
    print(f"== {SYMBOL} 重大事件近 10 条（事件大类分布）==")
    if hasattr(me, "groupby"):
        counts = me.groupby("major").size().sort_values(ascending=False)
        for major, n in counts.items():
            print(f"  {major}: {n} 条")
        print("  首行:", me.iloc[0][["date", "major", "specific_event_type"]].to_dict())


if __name__ == "__main__":
    main()
