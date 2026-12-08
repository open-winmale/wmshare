"""经营域二维表：年报经营数据第五张表（抄作业）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）；cn 客户端
运行：python examples/42_statements_ops.py
学到：cli.statements.ops_domains 目录枚举（白名单入册面）、cli.statements.ops
单域二维表卡（columns 列目录含声明族键 unit）、NO_ROWS 诚实空态处理、
rows null（未披露/未过单位门）与 0 的区分
文档：docs/API.md·财务章（statements.ops/ops_domains）、docs/LIMITS.md、
docs/BACKLOG.md（域覆盖现状）

关键边界（照抄前先读）：
  - domain 只认白名单（ops_domains() 枚举；fin.* 与未知域上游拒绝）；
  - rows 里的 null 是「未披露或未过单位门」（诚实空），不是 0——
    储量域单位元数据污染的表整表 0 行（上游台账登记），勿当 0 消费；
  - 成本 ≈7.2k~8.4k EC/卡（2026-12-05 实测，随行数缓增）——目录面
    ops_domains ≈8k EC，先枚举后点查。
"""
from __future__ import annotations

import wmshare


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    # 1) 目录：当前入册面（随上游域扩张自动增长）
    domains = cli.statements.ops_domains()
    print(f"入册域 {len(domains)} 个：")
    for d in domains:
        cols = "、".join(c.get("cn", "") for c in d.get("cols", []))
        print(f"  {d['id']:<28} {d['cn']}  列: {cols or '（占位，投影待跑）'}")

    # 2) 储量域二维表卡（600497 驰宏锌锗：矿区×矿种 行 × 资源量/储量 列）
    card = cli.statements.ops("600497", "ops.reserves")
    if card.get("error") == "NO_ROWS":  # 诚实空态：域未投影/无行，不是异常
        print("\nops.reserves：该司暂无入册行（NO_ROWS 空态合同）")
        return
    print(f"\n600497 ops.reserves 期次 {card['periods']}，{len(card['rows'])} 行")
    print("列目录:", [(c["key"], c.get("unit")) for c in card["columns"]])
    for r in card["rows"][:5]:
        # null=未披露或未过单位门（诚实空），勿当 0
        print(f"  {r.get('product_raw')}: 资源量={r.get('resource')} 吨, "
              f"储量={r.get('reserve')} 吨")

    # 3) 采购结构卡（2025 年报：供应商×金额×占比）
    proc = cli.statements.ops("600519", "ops.procurement_structure", years=[2025])
    if proc.get("error") != "NO_ROWS":
        print(f"\n600519 ops.procurement_structure {len(proc['rows'])} 行：")
        for r in proc["rows"][:4]:
            print(f"  {r.get('product_raw')}: 采购 {r.get('amount_current')} 元, "
                  f"占比 {r.get('share_pct')}")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
