"""港股盈利预测双口径：一致预期汇总 + 分券商明细（抄作业）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）；建议 hk 客户端
运行：python examples/40_hk_profit_forecast.py
学到：query_profit_forecast（一致预期，无机构名）与 query_profit_forecast_detail
（证券商/评级/目标价）的分工、披露币种（currency=CNY/HKD/USD）与单位换算
文档：docs/GUIDE.md（多市场与港美专项）、docs/API.md·港股与美股

关键边界（照抄前先读）：
  - 一致预期口径是「市场汇总」（按财政年度一行），要机构名称/目标价走明细接口；
  - 数值为披露原文口径不换算：纯利=百万披露币、每股盈利/派息=分或仙、目标价=港元；
    如 00700 披露币种为 CNY、00005 为 USD——先读 currency 再做数量级换算。
"""
from __future__ import annotations

import wmshare


def main(cli=None) -> None:
    if cli is None:
        cli = wmshare.Client.from_env(market="hk")

    sym = "00700"  # CNY 披露主体，对照换算最容易出错

    # ---- 1) 一致预期汇总（逐年一行，无机构名称） ----
    print(f"[1] {sym} 一致预期汇总（cli.intl.query_profit_forecast）：")
    df = cli.intl.query_profit_forecast(sym, limit=10)
    if df is None or len(df) == 0:
        print("    无覆盖数据（部分港股无券商覆盖，返回空）")
        return
    cur = str(df.iloc[0].get("currency") or "")
    unit_note = {"CNY": "百万元人民币 / 分", "HKD": "百万港元 / 港仙",
                 "USD": "百万美元 / 美仙"}.get(cur, f"披露币种={cur or '未知'}")
    print(f"    披露币种 currency={cur}（纯利单位：{unit_note}）")
    for _, r in df.iterrows():
        fy = r.get("fiscal_year")
        np_ = r.get("net_profit")
        eps = r.get("eps")
        print(f"    FY{fy}: 纯利={np_}（百万，披露币） 每股盈利={eps}（分/仙）")
    # 换算示例（仅演示数量级）：每股 2493.55 分 = 24.94 元人民币
    eps0 = df.iloc[0].get("eps")
    if cur == "CNY" and eps0 is not None:
        print(f"    换算示范：每股盈利 {eps0} 分 = {eps0 / 100:.2f} 元人民币")

    # ---- 2) 分券商明细（证券商/评级/目标价/更新日期） ----
    print(f"\n[2] {sym} 分券商明细（cli.intl.query_profit_forecast_detail）：")
    dd = cli.intl.query_profit_forecast_detail(sym, limit=10)
    if dd is None or len(dd) == 0:
        print("    无明细数据（明细面随采集上线逐步覆盖）")
        return
    for _, r in dd.iterrows():
        rating = r.get("rating_name") or "-"
        tp = r.get("target_price")
        # 缺失目标是 NaN（不是 None）；NaN != NaN，用它判空不误印「nan 港元」
        tp_txt = (f"{tp:g} 港元"
                  if isinstance(tp, (int, float)) and not isinstance(tp, bool) and tp == tp
                  else "-")
        print(f"    {r.get('org_name')}（FY{r.get('fiscal_year')}） 评级={rating} "
              f"目标价={tp_txt} 更新={r.get('publish_date')}")
    print("\n    评级流水（只有评级/目标价、无盈利预测数值）另见 cli.intl.query_org_rating")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 — 错误消息自带修复步骤，打印原文
        print(f"取数失败：{exc}")
