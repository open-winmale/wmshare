"""期权：cli.option.contracts / bars / chain（2026-11 新面，仅金融期权起步）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）
运行：python examples/36_option.py
学到：仅金融期权三所（ETF 期权+股指期权；商品期权登记不做）；价=元、量=张
      （1 手=1 张）；标的代码必须带 .SH/.SZ 后缀（CFFEX 指数期权的标的是
      .SH 结尾，合约码却是 .CFX——标的所属所由读面自动命中）；主档为
      「曾存在」全集含已摘牌；IV/希腊字母为派生层不提供
文档：docs/GUIDE.md「行情」节 · docs/API.md「转债与衍生」章
"""

from __future__ import annotations

from typing import Any

import wmshare
from wmshare.errors import WmshareError


def main(cli: Any = None) -> None:
    if cli is None:
        cli = wmshare.Client.from_env()

    print("== 1. 标的合约主档（510050.SH，前 5 行） ==")
    rows = cli.option.contracts("510050.SH")
    recs = rows.to_dict("records") if hasattr(rows, "to_dict") else list(rows)
    if not recs:
        print("  暂无数据（采集上线回补后可用）")
    for r in recs[:5]:
        print(f"  {r['code']} {r['cp'] or r.get('call_put', '')} "
              f"行权 {r['exercise_price']} 到期 {r['maturity_date']}")

    print("== 2. 单合约日行情（第一只合约最近 5 日，date 升序） ==")
    if recs:
        code = recs[0]["code"]
        bars = cli.option.bars(code, 5)
        bar_rows = bars.to_dict("records") if hasattr(bars, "to_dict") else list(bars)
        for b in bar_rows:
            print(f"  {b['date']} close={b['close']} vol={b.get('vol')}张 "
                  f"oi={b.get('oi')}张")

    print("== 3. T 型截面（510050.SH 前 6 行，行权价升序 C/P 分组） ==")
    chain = cli.option.chain("510050.SH", limit=6)
    chain_rows = chain.to_dict("records") if hasattr(chain, "to_dict") else list(chain)
    for c in chain_rows:
        print(f"  {c['code']} 行权 {c['exercise_price']} close={c.get('close')} "
              f"vol={c.get('vol')}张")

    print("== 4. 自检：截面行权价升序 ==")
    strikes = [float(c["exercise_price"]) for c in chain_rows]
    print(f"  strikes 升序={strikes == sorted(strikes)}（{strikes}）")


if __name__ == "__main__":
    try:
        main()
    except WmshareError as exc:  # 消息自带修复步骤，原样打印
        print(exc)
        raise SystemExit(1) from exc
