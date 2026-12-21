"""单票数据覆盖体检：先体检后点查（抄作业）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）；cn 客户端
运行：python examples/47_coverage.py
学到：cli.statements.coverage 单票 26 域×期次覆盖体检（披露依赖型数据的
发现前置）、has_data=false「无此披露」诚实空态与 NO_ROWS 故障的区分、
体检→点查动线（省对无披露域的空跑）
文档：docs/API.md·财务数据（statements.coverage）、docs/LIMITS.md §1、
docs/BACKLOG.md（反查 domain→symbols 未排期登记）

关键边界（照抄前先读）：
  - 披露依赖型数据：公司年报披露什么才有什么——茅台没有矿区储量披露，
    ops("600519","ops.reserves") 的空卡是诚实空态，不是接口故障；
  - has_data=false =该股无此披露（勿当故障/勿当 0）；periods=可用年报年份；
  - 成本 ≈1-3k EC/票冷、memo 热路径 1-20 EC（2026-12-09 实测）——
    对比单卡点查 ≈7.2k~8.4k EC，先体检再点查总成本反而更低。
"""
from __future__ import annotations

import wmshare


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    # 1) 体检：这只股票有哪些年报深研域数据（26 域全量一行清单）
    cov = cli.statements.coverage("600519")
    print(f"600519 覆盖 {cov.get('has_data_count')} 域"
          f"（本次 domains 清单 {len(cov.get('domains', []))} 条）：")
    for d in cov.get("domains", []):
        mark = "✓" if d.get("has_data") else "·"
        periods = ",".join(str(y) for y in d.get("periods", [])[:3])
        print(f"  {mark} {d.get('domain'):32s} {d.get('cn')}"
              + (f"  [{periods}]" if periods else ""))

    # 2) 本次事故教学锚：储量域空 = 无矿区储量披露（诚实空态，非故障）
    reserves = next((d for d in cov.get("domains", [])
                     if d.get("domain") == "ops.reserves"), None)
    if reserves is None:
        print("\n本次返回的 domains 清单未含 ops.reserves（可能被截断）；"
              "以 has_data_count 为准，不能把这当成 has_data=False。")
    elif not reserves.get("has_data"):
        print("\n600519 ops.reserves has_data=False → 茅台无矿区储量披露，"
              "勿调 ops 点查（省 ~8k EC 空跑）")

    # 3) 对比组：驰宏锌锗（矿区企业）储量域有数据 → 可放心点查
    cov497 = cli.statements.coverage("600497")
    by_dom = {d.get("domain"): d for d in cov497.get("domains", [])}
    rd = by_dom.get("ops.reserves")
    if rd and rd.get("has_data"):
        card = cli.statements.ops("600497", "ops.reserves",
                                  years=(rd.get("periods") or [])[:1])
        if card.get("error") != "NO_ROWS":
            print(f"\n600497 ops.reserves {len(card['rows'])} 行（体检后再点查）：")
            for r in card["rows"][:3]:
                print(f"  {r.get('product_raw')}: 资源量={r.get('resource')} 吨, "
                      f"储量={r.get('reserve')} 吨")
    else:
        print("\n本次返回的 domains 清单未含 600497 的 ops.reserves（可能被截断）；"
              "不能据此判定该域无数据。")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
