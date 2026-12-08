"""财经语料三面：新闻联播 / 互动易问答 / 7x24 快讯（元数据行）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）；cn 客户端
运行：python examples/43_text_corpus.py
学到：cli.text.cctv_daily 单日联播条目（历史不可变、按日缓存）、cli.text.irm_qa
最新流与按提问日过滤、cli.text.flash_latest 双源合并快讯流（source 取值与
窗口语义）、诚实空态处理
文档：docs/API.md·财经语料章（text.cctv_daily/irm_qa/flash_latest）、
docs/DATA_CALENDAR.md（22:30/20:30/*/5 更新时点）

关键边界（照抄前先读）：
  - 三面只透**元数据行**：联播 content、互动易问答正文、快讯 summary/rich_text
    均在 raw 层留存、读面不透出（版权与合规拍板前）——拿正文的需求当前无源；
  - 联播 2016-02 起有档（个别日期空档跳过），date 支持 YYYY-MM-DD/YYYYMMDD，
    无档日期返回空 DataFrame（诚实空，不是报错）；
  - 快讯是「最新流」语义：只覆盖最近 ≈15 分钟滚动窗，limit 调大不增加回看深度；
    源 B 腿行仅时间骨架（title/symbol 为空串）；source="sl"/"em"/""（双源合并）；
  - 成本：联播 memo 命中 ≈65、诚实空 ≈96、冷首查 ≈0.8~1.6k EC（随 raw 信封集
    规模增长）；互动易 memo 热 ≈30 EC（冷首查可达 ≈2~3 万 EC，按 (date,limit)
    缓存 1h）、快讯 memo 热 ≈30 EC——详见 cli.cost_estimate。
"""
from __future__ import annotations

import wmshare


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    # 1) 联播：指定日条目清单（date/title/url 元数据；门面默认 DataFrame）
    rows = cli.text.cctv_daily("2026-12-05", limit=10)
    print(f"2026-12-05 新闻联播 {len(rows)} 条：")
    for _, r in rows.head(5).iterrows():
        print(f"  {r['date']}  {r['title']}")
        print(f"    {r['url']}")
    if rows.empty:
        print("  （该日无档——诚实空态，2016-02 前未回补）")

    # 2) 互动易：投资者正在问什么（最新 5 条问答元数据）
    qa = cli.text.irm_qa(limit=5)
    print(f"\n互动易最新 {len(qa)} 条：")
    for _, r in qa.head(3).iterrows():
        print(f"  {r['pub_date']}  {r['symbol']} {r['company']}"
              f"（{r['industry']}/{r['board']}）状态={r['qa_status']}")

    # 3) 快讯：此刻市场在传什么（双源合并，time 降序）
    flash = cli.text.flash_latest(limit=10)
    print(f"\n7x24 快讯最新 {len(flash)} 条：")
    for _, r in flash.head(5).iterrows():
        tag = r["source"]
        title = r["title"] or "（源 B 骨架行：仅时间戳）"
        sym = f" → {r['symbol']}" if r["symbol"] else ""
        print(f"  [{tag}] {r['time']}  {title}{sym}")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
