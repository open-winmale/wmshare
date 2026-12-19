"""美股披露面：SEC 申报清单 + 13F 机构持仓（抄作业）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）；建议 us 客户端
运行：python examples/39_us_disclosure.py
学到：intl.query_filings/query_filings_recent/filing_forms/filing_doc 与 holdings13f_* 的口径边界
文档：docs/GUIDE.md（多市场与港美专项）、API·港美股披露章

关键边界（照抄前先读）：
  - SEC 申报来自 EDGAR 日窗发现链，覆盖自 2026-07-31 起，**不是历史申报全量**；
    发现面只 18 类（内部人 3/4/5 与 DEF 14A / SC 13G 代理类不在面内）。
  - 13F 是**名单制**（8 位机构投资者），13(f) 证券多头口径——空头/现金/港股/A 股
    不在账内；value 单位随申报（多数 usd，个别 thousands_usd），跨人比金额前先看
    value_unit。
"""
from __future__ import annotations

import sys

import wmshare


def main(cli=None) -> None:
    if cli is None:
        cli = wmshare.Client.from_env(market="us")

    # ---- 0) 先估成本（示例照抄的第一道纪律） ----
    # 本示例全是小样本读（单票 limit<=5、近期窗口 limit<=5、13F 单人账本），
    # 实测都在百级 EC 量级（filings 33~38 / 13F 账本一次读）。
    print("\n[0] 成本预估（先估再取，避免照抄就烧额度）：")
    for label, target, kw in [
        ("AAPL 申报 5 条", "intl.query_filings", {"sym": "AAPL"}),
        ("13F 单人账本", "intl.holdings13f_holdings", {"who": "buffett"}),
    ]:
        est = cli.cost_estimate(target, **kw)
        if est.get("ec_lo") is None:
            print(f"    {label}: 暂无成本模型——实测百级 EC 量级（见 examples/README 备注）")
        else:
            print(f"    {label}: {est['ec_lo']}~{est['ec_hi']} EC（{est.get('model') or '-'}）")

    # ---- 1) 发现面里有哪 18 类申报 ----
    forms = cli.intl.filing_forms()
    names = list(forms["form"]) if "form" in getattr(forms, "columns", []) else []
    if not names:
        print("\n[!] 上游 intl.filing_forms/query_filings/holdings13f_* 尚未部署"
              "（script sys/intl 变更需走 CI 发布）。本示例的读面在部署后即可跑通；"
              "口径与用法不受影响。")
        return
    print(f"\n[1] 已纳入发现面的申报类别（{len(names)} 类）：")
    print("   ", ", ".join(names))

    # ---- 2) 单票申报清单（含 EDGAR 原文 URL） ----
    print("\n[2] AAPL 最近的申报（全部类别，最多 5 条）：")
    rows = cli.intl.query_filings("AAPL", limit=5)
    for r in rows.to_dict("records"):
        print(f"    {r['file_date']}  {r['form']:<8} {r.get('primary_document') or '-'}")
        print(f"      原文：{r['url']}")

    # ---- 3) 只看年报 ----
    print("\n[3] AAPL 的 10-K（发现链覆盖期内）：")
    tenk = cli.intl.query_filings("AAPL", form="10-K", limit=5)
    for r in tenk.to_dict("records"):
        print(f"    {r['file_date']}  period_ending={r.get('period_ending') or '-'}")
        if r.get("PDF_OSS_URL"):
            print(f"      结构化 PDF：{r['PDF_OSS_URL']}")

    # ---- 3b) 单条申报的原文归档状态 ----
    if len(tenk) > 0:
        acc = str(tenk.to_dict("records")[0].get("_id") or "")
        doc = cli.intl.filing_doc(acc)
        print(f"\n[3b] 申报 {acc} 归档：pdf_state={doc.get('pdf_state') or '-'} "
              f"has_text={doc.get('has_text', False)} oss={doc.get('oss_url') or '-'}")

    # ---- 4) 全市场近期 8-K（事件流视角） ----
    print("\n[4] 最近 7 天全市场的 8-K 前 5 条：")
    recent = cli.intl.query_filings_recent(7, form="8-K", limit=5)
    for r in recent.to_dict("records"):
        ticks = ",".join(r.get("tickers") or [])
        print(f"    {r['file_date']}  {ticks:<12} items={','.join(r.get('items') or []) or '-'}")

    # ---- 5) 13F 名单 ----
    print("\n[5] 13F 跟踪机构（名单制，非全市场）：")
    roster = cli.intl.holdings13f_roster()
    for r in roster.to_dict("records"):
        print(f"    {r['person_id']:<10} {r['name']:<8} 最新季 {r['latest']}"
              f"  {r['position_count']:>3} 只  合计 {r['value_sum']:,.0f} {r['value_unit']}")

    # ---- 6) 某位机构的单季账本 ----
    print("\n[6] 巴菲特最新季账本（前 5 大持仓）：")
    book = cli.intl.holdings13f_holdings("buffett")
    if book.get("ok"):
        pos = sorted(book.get("positions") or [],
                     key=lambda p: float(p.get("value") or 0), reverse=True)
        print(f"    报告期 {book['period']}；仓位 {len(pos)} 只；"
              f"合计 {book['value_sum']:,.0f} {book['value_unit']}")
        print(f"    相对上季：{book.get('counts')}")
        for p in pos[:5]:
            w = float(p.get("weight") or 0)
            print(f"      {p.get('symbol') or '-':<8} {p.get('issuer')[:28]:<28}"
                  f" 权重 {w:>7.2%}  市值 {float(p.get('value') or 0):,.0f}")
        print(f"    口径：{book.get('scope')}")

    # ---- 7) 按股票反查谁在持有 ----
    print("\n[7] AAPL 在名单内机构的持仓动作（最新季）：")
    holders = cli.intl.holdings13f_holders("AAPL")
    if len(holders) == 0:
        print("    （名单内无人持有）")
    for r in holders.to_dict("records"):
        label = {"add": "新建/加仓", "trim": "减持", "hold": "未动", "exit": "清仓"}
        print(f"    {r['name']:<8} {label.get(r['action'], r['action'])}")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
