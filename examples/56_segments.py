"""经营分部：先体检覆盖（snapshot/coverage），再按 multi-view 与 history 下钻。

前提：凭证可选——无凭证自动免注册免费试用；A 股经营分部披露按年报/季报
运行：python examples/56_segments.py
学到：segments.snapshot 一次看 business/region/products/income；coverage 的
      has_* 为 false=没有披露；history 多期轴给「哪一期披露了什么」；
      ratio=小数、金额=元（见 rows.tr/ratio）；空表=该维度未披露
文档：docs/API.md「财务数据」章、docs/GUIDE.md（核心概念·单位铁律）
"""
from __future__ import annotations

import wmshare

SYM = "600519"


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v:.2%}"


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()
    snap = cli.segments.snapshot(SYM)
    cov = snap.get("coverage") or {}
    print(f"① snapshot {snap.get('name')} 报告期 {cov.get('report_sas')}"
          f" has_business={cov.get('has_business')} has_products={cov.get('has_products')}")
    biz = snap.get("business") or []
    print(f"   business {len(biz)} 行：", ", ".join(x.get("name", "") for x in biz[:3]))
    inc = snap.get("income") or []
    if inc:
        # 合同写明 ratio 只在 income 维填充；business/region 的 0 是占位值，
        # 不是「占比 0%」，不要拿来算集中度。
        print(f"   income 首行 {inc[0].get('name')} ratio={_pct(inc[0].get('ratio'))}"
              "（business 的 ratio 未填充，不能当 0% 用）")
    elif biz:
        print(f"   首行 {biz[0].get('name')} ratio 未填充")

    c = cli.segments.coverage(SYM)
    print(f"\n② coverage has_income={c.get('has_income')} has_region={c.get('has_region')}"
          f" has_business={c.get('has_business')} goods_sas={c.get('goods_sas')}")

    per = cli.segments.periods(SYM)
    print(f"\n③ periods clean_last={per.get('clean_last')} clean_last_q4={per.get('clean_last_q4')}")

    coll = cli.segments.collection(SYM)
    rows = coll.get("rows") or []
    comp = coll.get("completeness") or {}
    print(f"\n④ collection {len(rows)} 行；completeness={str(comp)[:90]}")
    dims = sorted({r.get("dimension") for r in rows})
    print(f"   dimension 取值：{dims}")

    hist = cli.segments.history("000333", n=3, sampling="annual", limit=2)
    print(f"\n⑤ history 000333 → {len(hist)} 行（sampling=annual, n=3）")
    if len(hist):
        h = hist.iloc[0]
        print(f"   {h.get('period')} {h.get('dimension')} {h.get('name')}"
              f" ratio={_pct(h.get('ratio'))} tr={h.get('tr')} 元")
        print(f"   columns: {list(hist.columns)}")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
