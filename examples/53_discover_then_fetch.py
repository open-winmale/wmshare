"""发现动线：目录 → 合同 → 守卫 → 代码/新鲜度 → 成本 → 小样本取数。

前提：目录查询完全离线（cat.* / symbols_search 零网络）；最后一步取数才需要 cli
运行：python examples/53_discover_then_fetch.py
学到：先 cat.search 找接口、cat.function / inventory_params 看合同、guard_manifest
      查守卫，再 symbols_search + freshness 定 universe，cost_estimate 先算 EC
文档：docs/GUIDE.md（核心概念·目录先行、按需取数）、docs/AI.md（防臆造纪律）
"""
from __future__ import annotations

import wmshare


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()
    cat = wmshare.load()

    stats = cat.stats()
    print(f"目录：{stats['domains']} 个数据域 / {stats['functions']} 个底层函数")
    hits = cat.search("股息", limit=5)
    print(f"\n① cat.search('股息', limit=5) → {len(hits)} 条")
    for h in hits:
        where = h.get("name") or h.get("code") or h.get("id")
        print(f"   [{h.get('kind')}] {where}  {h.get('cn', '')}")

    name = "bonus.snapshot_yield_ttm"  # 逐字来自上面 cat.search 的 function 命中
    fn = cat.function(name)
    print(f"\n② cat.function({name!r}) → {fn.get('cn')}")
    print(f"   when_to_use: {str(fn.get('when_to_use', ''))[:70]}")
    print(f"   boundary: {str(fn.get('boundary', ''))[:70]}")
    for p in cat.inventory_params(name):
        req = "必填" if p.get("required") else "可选"
        print(f"   :param {p['name']} ({p.get('type', 'any')}, {req})")

    guard = cat.guard_manifest().get(name, {})
    print(f"\n③ guard_manifest({name!r}) → {list(guard) or '无声明'}")

    symhits = cat.symbols_search("茅台", market="cn", limit=3)
    print(f"\n④ symbols_search('茅台', market='cn') → {len(symhits)} 条")
    for s in symhits[:3]:
        print(f"   {s.get('market')}.{s.get('code')} {s.get('name')}")
    print(f"   symbols_freshness(cn).as_of = {cat.symbols_freshness('cn').get('as_of')}")

    code = symhits[0]["code"] if symhits else "600519"
    est = cli.cost_estimate("statements.coverage", symbol=code)
    print(f"\n⑤ 先问价 cost_estimate('statements.coverage', symbol={code!r})")
    print(f"   EC 预估 {est.get('ec_lo')}~{est.get('ec_hi')}（model={est.get('model')}）")
    cov = cli.call("statements.coverage", symbol=code)
    print(f"\n⑥ cli.call('statements.coverage', symbol={code!r}) 底层行数组")
    domains = cov.get("domains") or []
    covered = sum(1 for d in domains if d.get("has_data"))
    print(f"   has_data_count={cov.get('has_data_count')}（有数据的域数；"
          f"本次返回的 domains {len(domains)} 条，其中 has_data=True {covered} 条）")
    # 逐域明细才带 has_data；顶层并没有这个键，别用 cov.get('has_data')。


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
