"""涨跌停/炸板榜：连板梯队与封板强度的全市场日榜取数动线。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）；cn 客户端
运行：python examples/50_limitlist.py
学到：U=涨停/D=跌停/Z=炸板随行区分的全榜行合同；榜别字段系统性缺失的诚实
缺列（首末封板时间/封单额仅特定榜别有）；与 board.limit_pool 的分工边界
文档：docs/API.md·A 股行情与选股章、docs/GUIDE.md·按需取数

关键边界（照抄前先读）：
  - **一次调用即全榜**：榜别 limit 列随行（U/D/Z），不做榜别参数拆分；
  - **率=小数**（pct_chg 0.1002=+10.02%）、**额=元**（amount/limit_amount/
    fd_amount/双市值）、时间=HHMMSS 字符串原样；
  - 榜别字段分布：first_time 仅 U/Z、last_time 仅 D/U、limit_amount 仅 D、
    fd_amount/limit_times 仅 D/U、up_stat 仅 U/Z、industry 个别行缺——
    缺失键=该榜别不适用，**不是 0**；
  - 覆盖期 2020-06-01 起（连板梯队回测可用）；与 board.limit_pool（2025-04
    起、status 枚举参数、streak 连板数）互为补充；
  - by_symbol 上限 200（逐行收集按长度计费），更长历史用 by_date 按交易日取。
"""
from __future__ import annotations

import wmshare

DATE = "2026-12-09"
SYMBOL = "000066"  # 中国长城：近期连板样本


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    rows = cli.limitlist.by_date(DATE, 200)
    print(f"== {DATE} 全市场涨跌停/炸板榜（{len(rows)} 行）==")
    for tag, label in (("U", "涨停"), ("D", "跌停"), ("Z", "炸板")):
        sub = rows[rows["limit"] == tag] if len(rows) else rows
        print(f"  {label}({tag})={len(sub)}")
    if len(rows):
        ladder = (rows[(rows["limit"] == "U")]
                  .sort_values("limit_times", ascending=False))
        cols = ["symbol", "name", "limit_times", "up_stat",
                "first_time", "open_times", "industry"]
        have = [c for c in cols if c in ladder.columns]
        print(ladder[have].head(5).to_string(index=False))

    hist = cli.limitlist.by_symbol(SYMBOL, 20)
    print(f"\n== {SYMBOL} 涨跌停/炸板历史（最近 {len(hist)} 条，date 升序）==")
    if len(hist):
        cols = ["date", "limit", "pct_chg", "open_times", "limit_times"]
        print(hist[[c for c in cols if c in hist.columns]].to_string(index=False))


if __name__ == "__main__":
    main()
