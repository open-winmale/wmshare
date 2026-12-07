"""高管逐笔增减持 / 员工构成 / 十大流通股东多期（2026-12 专业版数据面）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）；cn 客户端
运行：python examples/44_exec_staff_holders.py
学到：cli.equity.query_exec_change_history 逐笔事件（关联人/交易方式/结存）、
cli.equity.query_staff 年度员工构成与人效、cli.equity.query_holder10_history
多期十大流通股东（加仓/减仓/新进/不变三件套）
文档：docs/API.md·参考数据章（equity.query_exec_change_history/query_staff/
query_holder10_history）、docs/BACKLOG.md（员工口径与 rptdom 边界）

关键边界（照抄前先读）：
  - 逐笔增减持是高管口径（exchangehold，交易截止日 END_DATE、含关联人），
    与股东增减持页 holdertrade.by_symbol（公告日、无关联关系维度）不是同一口径；
  - 员工构成只取 Q4 年报档、金额=元、人效=元/人（源指标标签的「亿/万」是展示值）；
    母子公司/离退休仅源披露时有；缺数 None 不补 0；
  - 十大流通股东多期成本随 limit_periods 线性增长（8 期约 3 万 EC 量级），
    只要最新一期用 cli.equity.query_holder10 更省；hold_ratio/qoq 均为小数。
"""
from __future__ import annotations

import math

import wmshare


def _num(value: object, digits: int = 2) -> str:
    """DataFrame 里的 NaN/None 统一显示为「—」，避免打印出 nan。"""
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "—"
    if math.isnan(number):
        return "—"
    return f"{number:,.{digits}f}"


def _text(value: object, fallback: str = "—") -> str:
    if value is None:
        return fallback
    if isinstance(value, float) and math.isnan(value):
        return fallback
    text = str(value)
    return text if text else fallback


def _pct(value: object, digits: int = 2) -> str:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "—"
    if math.isnan(number):
        return "—"
    return f"{number * 100:.{digits}f}%"


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    # 1) 高管逐笔增减持：全史事件（日期升序，含关联人/交易方式）
    events = cli.equity.query_exec_change_history("600519", 20)
    print(f"600519 高管逐笔增减持 {len(events)} 笔：")
    for _, r in events.tail(3).iterrows():
        relation = _text(r["executive_relation"], "未披露")
        print(f"  {r['end_date']}  {r['executive_name']}（{relation}）"
              f"{_text(r['direction'])} {_num(r['change_num'], 0)} 股"
              f" @ {_num(r['avg_price'])} 元")
    if events.empty:
        print("  （该票暂无逐笔增减持——诚实空态）")

    # 2) 员工构成：年报口径人数/学历/人效（金额元、人效元/人）
    staff = cli.equity.query_staff("600519", 5)
    print(f"\n600519 员工构成 {len(staff)} 个年报期：")
    if not staff.empty:
        latest = staff.iloc[-1]
        print(f"  {int(latest['year'])}：员工 {_num(latest['total'], 0)} 人，"
              f"生产 {_num(latest['production'], 0)} / 技术 {_num(latest['technical'], 0)} /"
              f" 销售 {_num(latest['sales'], 0)}")
        print(f"  人均营收 {_num(latest['revenue_per_head'])} 元/人；"
              f"人均净利 {_num(latest['profit_per_head'])} 元/人；"
              f"人均薪酬 {_num(latest['salary_per_head'])} 元/人")

    # 3) 十大流通股东多期：加仓/减仓/新进/不变 + 占比环比
    holders = cli.equity.query_holder10_history("600900", 2)
    print(f"\n600900 十大流通股东 {len(holders)} 行：")
    if not holders.empty:
        latest_date = holders["end_date"].max()
        top = holders[holders["end_date"] == latest_date].sort_values("rank").iloc[0]
        print(f"  {latest_date} 第 1 名：{top['holder_name']}"
              f" 持股 {_num(top['hold_num'], 0)} 股"
              f"（占流通 {_pct(top['hold_ratio'])}），"
              f"状态={_text(top['hold_state'])}")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as exc:  # 消息自带修复步骤
        print(exc)
