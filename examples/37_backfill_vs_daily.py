"""K 线回补 vs 日更：两种负载两种取法（烧钱反模式逐段对照）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）
运行：python examples/37_backfill_vs_daily.py
学到：日更=snapshot_batch（批量 ≈60~90 EC/票）/ last（单票）；缺口补齐=bars(begin,end)（计费≈区间实际根数）；query_at_anchor 是 bars 区间分页的底层切片原语（anchor_date 缺省=今天），拿它做逐日更新=千根大页 2.3万~7.2万 EC/天的反模式
文档：docs/GUIDE.md §5.5、docs/LIMITS.md §1/§4
"""
from __future__ import annotations

import wmshare
from wmshare.errors import UsageError

CODES = ["600519", "000858", "601088"]


def _offline_note(e: UsageError) -> bool:
    """离线回放未拍摄的面：如实标注而不是静默跳过（live 环境才会真正执行）。"""
    return getattr(e, "code", "") == "replay_unsupported"


def main(cli=None) -> None:
    if cli is None:
        cli = wmshare.Client.from_env()

    # ---- 日更：只要最新一根/最新快照，永远不要重拉大窗口 ----
    # 多票：snapshot 列表 ≥3 票自动走批量原生路由，一次请求 ≈60~90 EC/票；
    # 单票日更用 cli.kline.last(sym)。对照：逐日重拉 1000 根大页单票 ≈2.3万 EC/天。
    res = cli.kline.snapshot(CODES)
    results = getattr(res, "results", None) or (res.get("results", {}) if isinstance(res, dict) else {})
    first = results.get(CODES[0], {})
    print(f"日更（批量快照一次请求）：{len(CODES)} 票 ≈60~90 EC/票；"
          f"{CODES[0]} close={first.get('close')}（全市场底座还可用 snapshot_batch() 空参一次投影）")

    # ---- 补区间缺口（漏采/停牌恢复）：bars(begin=, end=) 计费只算区间内实际根数 ----
    try:
        rows = cli.kline.bars("600519", begin="2026-11-20", end="2026-11-24")
        print(f"缺口补齐：取回 {len(rows)} 根；计费 ≈区间实际根数×60~75 EC（SDK 锚点切片自动分页）")
    except UsageError as e:
        if _offline_note(e):
            print("缺口补齐：离线回放未拍摄区间分页面（replay_unsupported）；"
                  "live 环境此调用计费 ≈区间实际根数×60~75 EC")
        else:
            raise

    # ---- 反面教材：query_at_anchor 是回补分页原语，不是日更接口 ----
    # cost_estimate 对它如实返回 None（冷/热差 300 倍不编造数字），note 是生产实测口径。
    est = cli.cost_estimate("kline.query_at_anchor", sym="600519", limit=1000)
    print(f"反面教材 kline.query_at_anchor（1000 根/页）：model={est['model']}；"
          "千根页冷读 2.3万~7.2万 EC（anchor_date 缺省=今天，逐日调用=每天全量重付）——"
          "日更请回到上面两段")


if __name__ == "__main__":
    main()
