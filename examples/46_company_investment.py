"""公司投资四页 / 重大合同两页（2026-12 专业版数据面）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）；cn 客户端
运行：python examples/46_company_investment.py
学到：cli.equity.query_raise_projects 募投项目、cli.equity.query_lt_equity /
query_securities 长期股权与证券投资多期统计、cli.equity.query_wealth_mgmt
委托理财（额度公告/逐笔两类行）、cli.equity.query_contract_stats /
query_contracts 重大合同年度统计与逐笔明细
文档：docs/API.md·参考数据章（equity.query_raise_projects 等 6 面）、
docs/BACKLOG.md（公司投资批）

关键边界（照抄前先读）：
  - 金额一律=元（页面亿元展示是前端换算）；同比/占比=小数；
  - query_wealth_mgmt 行分两类：kind=quota 额度公告行（受托方空、amount=上限）、
    kind=item 逐笔行；
  - query_contract_stats 当年未披露完 total_amount=None（上年值在 prev_amount
    滚动），nil 不补 0；query_contracts 结构化金额常空（金额嵌 contents 文本）；
  - 六面均为 A 股口径（F10 披露口径），空态诚实返空表。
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


def _text(value: object, fallback: str = "—") -> str:
    if value is None:
        return fallback
    if isinstance(value, float) and math.isnan(value):
        return fallback
    text = str(value)
    return text if text else fallback


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    # 1) 募投项目：计划 vs 实际投入（元）
    raises = cli.equity.query_raise_projects("600519", 10)
    print(f"600519 募集资金项目 {len(raises)} 个：")
    for _, r in raises.iterrows():
        print(f"  {_text(r['notice_date'])}  {_text(r['item_name'])}  "
              f"计划 {_num(r['plan_invest'], 0)} 元 / 实际 {_num(r['actual_invest'], 0)} 元")
    if raises.empty:
        print("  （该票无募投披露——诚实空态）")

    # 2) 证券投资多期：持仓数/期末价值/占总资产比（小数）
    sec = cli.equity.query_securities("000333", 3)
    print(f"\n000333 证券投资 {len(sec)} 期：")
    for _, r in sec.iterrows():
        print(f"  {r['end_date']}  持仓 {_num(r['securities_count'], 0)} 只  "
              f"期末价值 {_num(r['market_value'], 0)} 元"
              f"（占总资产 {_pct(r['asset_ratio'])}）")

    # 3) 委托理财：quota 额度公告行 vs item 逐笔行
    wl = cli.equity.query_wealth_mgmt("000333", 5)
    print(f"\n000333 委托理财 {len(wl)} 行：")
    for _, r in wl.iterrows():
        print(f"  {_text(r['announce_date'])}  [{_text(r['kind'])}] "
              f"{_text(r['product'])}  {_num(r['amount'], 0)} 元")

    # 4) 重大合同：年度统计 + 逐笔明细（601668 重合同票）
    stats = cli.equity.query_contract_stats("601668", 3)
    print(f"\n601668 重大合同年度统计 {len(stats)} 期：")
    for _, r in stats.iterrows():
        print(f"  {int(r['year'])}  总额 {_num(r['total_amount'], 0)} 元 / "
              f"{_num(r['total_count'], 0)} 笔"
              f"（占上年营收 {_pct(r['ratio_to_prev_revenue'])}）")
    contracts = cli.equity.query_contracts("601668", 5)
    print(f"\n601668 重大合同明细 {len(contracts)} 笔（近 5 笔）：")
    for _, r in contracts.iterrows():
        print(f"  {int(r['year'])}  [{_text(r['type_name'])}] "
              f"{_text(r['contract_name'])}")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as exc:  # 消息自带修复步骤
        print(exc)
