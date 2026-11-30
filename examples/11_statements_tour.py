"""财务报表：三大报表多期科目行（cn/hk/us 全市场宽表）+ 审计意见。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）
运行：python examples/11_statements_tour.py
学到：报表行结构（k 科目键=披露科目原文/cn 同列名/vals 各期值，金额=披露原币）；period="quarter" 取季报全档；period="both" 双视图一次拉取（4.9.0，替代两次调用约省 1/4）；审计意见按年报
文档：docs/GUIDE.md（单票菜谱·三大报表）
"""
import wmshare
from wmshare.errors import UsageError

SYMBOL = "600519"


def main(cli=None) -> None:
    if cli is None:
        cli = wmshare.Client.from_env()

    # ---- 三大报表：科目行 {k 科目键, cn 同列名, vals:{年份: 值}}，金额=披露原币 ----
    for kind, title in (("income", "利润表"), ("balance", "资产负债表"),
                        ("cashflow", "现金流量表")):
        df = getattr(cli.statements, kind)(SYMBOL, years=1)
        first = next(r for r in df.to_dict("records") if r.get("vals"))
        y, v = next(iter(first["vals"].items()))
        print(f"{title}：{len(df)} 行科目；如「{first['k']}」（{y}）= {v:,.0f}")

    # ---- 季报全档：period="quarter"，期次键 "2026-Q1" 形式（2.0 连字符口径） ----
    q_rows = cli.statements.income(SYMBOL, years=1, period="quarter")
    q_first = next((r for r in q_rows.to_dict("records") if r.get("vals")), None)
    if q_first:
        qk = sorted(q_first["vals"], reverse=True)[:3]
        print(f"季报档（近 3 期）：{qk}")

    # ---- 双视图一次拉取（4.9.0）：period="both" 返回 {"annual", "quarter"} 两个 DF ----
    # 同一批季度文档只付一遍 store 读取钱——要年报+季报两个视图时替代调两次，约省 1/4
    try:
        views = cli.statements.income(SYMBOL, years=3, period="both")
        a_first = next((r for r in views["annual"].to_dict("records") if r.get("vals")), None)
        q_view = next((r for r in views["quarter"].to_dict("records") if r.get("vals")), None)
        if a_first and q_view:
            print(f"双视图：年报键 {sorted(a_first['vals'], reverse=True)[:2]}；"
                  f"季报键 {sorted(q_view['vals'], reverse=True)[:2]}")
    except UsageError as e:
        if getattr(e, "code", "") == "replay_unsupported":
            print("双视图 period=\"both\"：离线回放未拍摄（4.9.0 新面），live 环境一次窗口返回两视图")
        else:
            raise

    # ---- 审计意见（按年报，cn）----
    audit = cli.statements.audit(SYMBOL)
    for y in sorted(audit, reverse=True)[:2]:
        print(f"{y} 年审计意见：{audit[y]}")


if __name__ == "__main__":
    main()
