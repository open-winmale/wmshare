"""每日估值序列：单票 daily_basic / 多票 daily_basic_multi / hist_stats 分位。

前提：凭证可选——无凭证自动免注册免费试用；valuation_daily 表仅 CN
运行：python examples/57_valuation_daily.py
学到：daily_basic 返回信封，data=长表 DataFrame（列 date/symbol/field/value，
      率=小数、额=元、量=股）；daily_basic_multi 行合同相同、一次多票；
      hist_stats 一步给当前值/分位/中位数（分位=小数 pct=0.68 → 68%）；未知字段诚实报告
文档：docs/API.md「A股数据」章、docs/GUIDE.md（核心概念·单位铁律）
"""
from __future__ import annotations

import wmshare

SYM = "600519"


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    db = cli.valuation.daily_basic(SYM, begin="2026-01-01", end="2026-03-31")
    rows = db["data"]
    print(f"① daily_basic → {len(rows)} 行，meta.count={db.get('meta', {}).get('count')}")
    print(f"   fields={sorted(set(rows['field']))[:8]}")
    pe = rows[rows["field"] == "pe_ttm"].sort_values("date")
    if len(pe):
        last = pe.iloc[-1]
        print(f"   pe_ttm 最新 {last.get('date')} = {last.get('value')} 倍（date 升序）")
    print(f"   requested_unknown={db.get('meta', {}).get('requested_unknown')}")

    multi = cli.valuation.daily_basic_multi(
        symbols=["600519", "000001"], begin="2026-11-01", end="2026-11-18",
        fields=["pe_ttm"])
    md = multi["data"]
    print(f"\n② daily_basic_multi → {len(md)} 行，symbols={multi.get('meta', {}).get('symbols')}")
    print(f"   每票行数={md['symbol'].value_counts().to_dict()}")
    first = md.iloc[0]
    print(f"   第一行 {first.get('symbol')} {first.get('date')} {first.get('field')}"
          f"={first.get('value')} 倍")

    hs = cli.valuation.hist_stats(SYM, metric="pe", window="3y")
    d = hs["data"]
    print(f"\n③ hist_stats pe 3y：current={d.get('current')} 倍"
          f" 分位={d.get('pct')}（{d.get('pct'):.0%}）count={d.get('count')}")
    print(f"   series {len(d.get('series'))} 行 date 升序；窗口 {hs.get('meta')}")

    print("\n提示：要先探可用范围不拉序列，可调 cli.valuation.daily_basic_coverage(symbol, begin=, end=)。")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
