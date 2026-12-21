"""全市场资金流快照：一次请求拿全市场逐票主力资金，三个入门分析。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）
运行：python examples/51_moneyflow_board.py
学到：moneyflow.board 服务端索引一次取数（免逐票批量，勿与全市场扫描混用）；
  额=元、net_mv_ratio=小数（主力净流入/市值）；榜单天然按主力净流入降序；
  「绝对额榜」与「占市值比榜」是两个问题——大盘股霸榜时用 ratio 看相对强度
文档：docs/GUIDE.md（§2.7 全市场速查、§5 一站式快照）+ docs/API.md（A股数据：moneyflow）
"""
from typing import Any

import wmshare
from wmshare import WmshareError


def main(cli: Any = None) -> None:
    if cli is None:
        cli = wmshare.Client.from_env()

    df = cli.moneyflow.board()
    print(f"\n== 全市场资金流快照：{len(df)} 只（服务端一次取数，按主力净流入降序）==")

    # ① 主力净流入 Top10（绝对额榜：net_mf 单位=元）
    top = df.head(10)[["symbol", "name", "net_mf", "net_mv_ratio"]]
    print("\n-- ① 主力净流入 Top10（net_mf=元）--")
    print(top.to_string(index=False))

    # ② 主力净流出 Top5（绝对额；nsmallest 不依赖排序方向，比 tail 更稳）
    bottom = df.nsmallest(5, "net_mf")[["symbol", "name", "net_mf"]]
    print("\n-- ② 主力净流出 Top5（net_mf=元）--")
    print(bottom.to_string(index=False))

    # ③ 相对强度榜：主力净流入/市值（小数），过滤掉绝对额噪声
    #    大盘股 1 亿净流入只占市值 0.1%，小盘股同样净额可能占比 5%——
    #    找「资金相对本身体量最强」的票要看 ratio 不是绝对额。
    strong = df[df["net_mf"] > 0].nlargest(5, "net_mv_ratio")[
        ["symbol", "name", "net_mf", "net_mv_ratio"]]
    print("\n-- ③ 主力净流入/市值 Top5（net_mv_ratio=小数，只看净流入为正的票）--")
    print(strong.to_string(index=False))

    # 行业聚合：industry 为行业码，均值/合计都能粗看资金去向（展示用途；
    # 要行业名与规范口径走 cli.industry 域或 cli.screener 索引面）
    by_ind = (df.groupby("industry")["net_mf"].sum().sort_values(ascending=False))
    print(f"\n-- 行业主力净流入合计 Top5（industry=行业码，{df['industry'].nunique()} 个行业）--")
    print(by_ind.head(5).to_string())
    inflow_cnt = int((df["net_mf"] > 0).sum())
    print(f"\n全市场净流入/净流出家数：{inflow_cnt} / {len(df) - inflow_cnt}")


if __name__ == "__main__":
    try:
        main()
    except WmshareError as e:
        # 消息自带修复步骤（限流/凭证/参数），原样打印
        print(e)
