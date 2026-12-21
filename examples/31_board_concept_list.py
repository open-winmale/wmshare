"""概念板块目录：cli.board.concept_list（3.5 新面）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）
运行：python examples/31_board_concept_list.py
学到：概念目录来自日更物化档（读当日 memo，不做索引扫描）；行形
      name/count/members，成员数降序；与 concept_members/concepts_of
      同源（上游概念标签口径，含指数/风格标签不分流）；当前截面无 PIT
      历史，不能回测历史成份；概念名是上游原文（个别含尾随空格）
文档：docs/API.md「A股数据」章 · estimate_cost('board.concept_list')
"""

from __future__ import annotations

from typing import Any

import wmshare
from wmshare.errors import WmshareError


def main(cli: Any = None) -> None:
    if cli is None:
        cli = wmshare.Client.from_env()

    print("== 1. 先估成本（日更物化档点查；未实测档如实返回 None） ==")
    est = cli.cost_estimate("board.concept_list")
    if est["ec_lo"] is None:
        print(f"  无成本模型（如实返回 None）：{est['note']}")
    else:
        print(f"  {est['ec_lo']}~{est['ec_hi']} EC（{est['model']}）")

    print("== 2. 成员数最多的 10 个概念 ==")
    df = cli.board.concept_list(20)
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    for r in rows[:10]:
        sample = "、".join(r["members"][:3])
        print(f"  {r['name']}: {r['count']} 只（如 {sample}…）")

    print("== 3. 定向看一个概念的成份：concept_members('白酒') ==")
    members = cli.board.concept_members("白酒", 10)
    mrows = members.to_dict("records") if hasattr(members, "to_dict") else list(members)
    for r in mrows[:5]:
        print(f"  {r['symbol']} {r['name']:<6} close={r['close']} "
              f"涨跌={r['percent']} as_of={r['trade_date']}")
    print("  目录行的 members 与这里同源（用 count 看成员总数）")

    print("== 4. 自检：members 升序、count 是成员总数 ==")
    r0 = rows[0]
    assert r0["members"] == sorted(r0["members"]), "members 应代码升序"
    assert r0["count"] >= len(r0["members"]), "count 应不小于本次返回的 members 数"
    counts = [r["count"] for r in rows]
    assert counts == sorted(counts, reverse=True), "应按成员数降序"
    print(f"  本次返回 {len(rows)} 个概念，排序/自检通过")


if __name__ == "__main__":
    try:
        main()
    except WmshareError as exc:  # 消息自带修复步骤，原样打印
        print(exc)
        raise SystemExit(1) from exc
