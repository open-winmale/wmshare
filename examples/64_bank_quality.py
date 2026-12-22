"""银行资产质量：年报五级分类 + 拨备 10 指标，原值透传 + status 自证。

前提：凭证可选——无凭证自动免注册免费试用；覆盖 A 股 41 家上市银行 × 2021-2025
运行：python examples/64_bank_quality.py
学到：bank.* 原样给出上游年报提取值（率=百分数 0.9397=0.94%、金额=百万元或千元，
      单位看 unit 列）**SDK 不换算**；两个坑必须看：status 非 ok 时 value 不可用
      （上游把缺数写成 0），金额单位元/千元混用（同一期 total_loans 量级可辨）
文档：docs/API.md「财务数据」章·银行资产质量、docs/GUIDE.md（核心概念）
"""
from __future__ import annotations

import wmshare

BANK = "600036"       # 招商银行（五级分类与拨备都齐，首屏没有空格）
PERIOD = "2025-12-31"


def _ok(row) -> bool:
    """status=ok 的行才可用（非 ok 时上游 value 不可信）。"""
    return str(row["status"]) == "ok" and row["raw_value"] is not None


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    ids = cli.bank.metric_ids()
    print(f"① metric_ids → {len(ids)} 个指标："
          + ", ".join(f"{r['code'].split('.')[1]}" for _, r in ids.iterrows()))

    one = cli.bank.metrics(BANK, PERIOD)
    print(f"\n② metrics({BANK}, {PERIOD}) → {len(one)} 行（原值，不换算）")
    for _, r in one.iterrows():
        val = "—" if not _ok(r) else f"{r['raw_value']:,.4f} {r['unit']}"
        dis = "" if r["disclosed"] is None else f"，披露 {r['disclosed']}"
        print(f"   {r['cn']:<10} {val:<24} [{r['status']}]{dis}")

    npl = cli.bank.series(BANK, "npl_ratio")
    print(f"\n③ series({BANK}, npl_ratio) → {len(npl)} 期（升序，百分数）："
          + " → ".join(f"{r['period'][:4]}:{r['raw_value']}" if _ok(r) else f"{r['period'][:4]}:—"
                       for _, r in npl.iterrows()))

    board = cli.bank.board(PERIOD, "npl_ratio")
    ok = board[board["status"] == "ok"]
    print(f"\n④ board({PERIOD}, npl_ratio) → {len(board)} 家（status=ok 的 {len(ok)} 家）")
    for _, r in ok.head(5).iterrows():
        print(f"   {r['symbol']} {r['name']:<8} 不良率 {r['raw_value']:.4f}%（原值）")
    print("   …（按上游值升序；想看好质量银行取 head）")

    # 单位陷阱：同一期不同银行金额量级差 1000 倍 = 百万元/千元混用
    loans = cli.bank.board(PERIOD, "total_loans")
    big = loans[loans["raw_value"] > 4e7]
    print(f"\n⑤ 单位辨识：{len(loans)} 家里 {len(big)} 家 total_loans > 4e7"
          f"（这些是千元表，其余是百万元表）——跨行比金额前先统一口径")
    if len(big):
        r = big.iloc[0]
        print(f"   例：{r['symbol']} {r['name']} value={r['raw_value']:,.0f} {r['unit']}"
              f" → 实为 {r['raw_value']/1e6:.0f} 百万元 量级（约 {r['raw_value']/1e8:.2f} 万亿元）")


if __name__ == "__main__":
    main()
