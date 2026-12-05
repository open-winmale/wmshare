"""盘口异动轮询：60 日新高/新低截面（抄作业）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）；cn 客户端
运行：python examples/41_board_highlow.py
学到：cli.board.highlow 的 hi60/lo60 两榜分工、信封字段（as_of/total/pages）
与轮询判断、52 周（hi52w/lo52w）显式拒绝的语义
文档：docs/GUIDE.md §2.6/§2.7（全市场速查）、API·行情与选股章（board.highlow）、docs/LIMITS.md §1

关键边界（照抄前先读）：
  - 口径是收盘价在 60 日高低区间的位置（≥0.99 新高 / ≤0.01 新低，与市场广度
    hi60/lo60 家数同口径）——EOD 截面：盘中轮询返回上一交易日收盘选样，
    不是盘中最高价突破；当日 17:30 后 range_position 盖回为当日收盘口径；
  - 52 周（一年）新高/新低本期不提供：hi52w/lo52w 直接 UsageError，勿拿
    90 日口径替代；
  - 成本 ≈1.9k EC/页（size=20，2026-12-04 实测）——轮询建议 ≥5 分钟间隔。
"""
from __future__ import annotations

import time

import wmshare


def _rows(res) -> list[dict]:
    df = res["data"]["rows"]
    return df.to_dict("records") if hasattr(df, "to_dict") else list(df)


def main(cli=None) -> None:
    if cli is None:
        cli = wmshare.Client.from_env(market="cn")

    # ---- 1) 60 日新高榜（hi60，缺省 range_position 降序=最强在前） ----
    print("[1] 60 日新高榜（cli.board.highlow('hi60')）：")
    hi = cli.board.highlow("hi60", size=10)
    data = hi["data"]
    print(f"    as_of={hi['as_of']}  全市场命中 total={data['total']}  "
          f"pages={data['pages']}（本页 {len(data['rows'])} 行）")
    for r in _rows(hi):
        pct = r.get("pct_chg")
        pct_txt = f"{pct * 100:+.2f}%" if isinstance(pct, (int, float)) else "-"
        print(f"    {r['symbol']} {r['name']:<6} {r.get('industry') or '-':<8} "
              f"last_price={r.get('last_price')}  pct_chg={pct_txt}  "
              f"range_position={r.get('range_position')}")

    # ---- 2) 60 日新低榜（lo60，缺省 range_position 升序=最弱在前） ----
    print("\n[2] 60 日新低榜（cli.board.highlow('lo60')）：")
    lo = cli.board.highlow("lo60", size=5, min_amount=5.0e7)
    for r in _rows(lo):
        print(f"    {r['symbol']} {r['name']:<6} range_position={r.get('range_position')} "
              f"turnover_rate={r.get('turnover_rate')}")

    # ---- 3) 52 周（hi52w/lo52w）本期不提供：显式报错而非半成品 ----
    print("\n[3] 52 周窗口（hi52w）：")
    try:
        cli.board.highlow("hi52w")
    except wmshare.UsageError as e:
        print(f"    UsageError(code=params)：{e}")

    # ---- 4) 轮询姿势：按 as_of/total/rows 判断变化（示例单次演示） ----
    print("\n[4] 轮询判断（生产建议 ≥5 分钟间隔，EOD 选样盘中不变）：")
    again = cli.board.highlow("hi60", size=10)
    changed = (again["as_of"] != hi["as_of"]
               or again["data"]["total"] != data["total"]
               or [r["symbol"] for r in _rows(again)] != [r["symbol"] for r in _rows(hi)])
    print(f"    as_of {hi['as_of']} → {again['as_of']}  变化={changed}"
          f"（盘中 EOD 选样通常 False；17:30 后盖回当日收盘口径）")
    if changed:
        print("    榜单有变化——按 rows 增删出异动提示")
    time.sleep(0)  # 实际轮询在此 sleep(300) 等待下一轮


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e}")
