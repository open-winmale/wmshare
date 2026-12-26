#!/usr/bin/env python3
"""生成对外发布事实快照 docs/publish_facts.json（SkillHub 三卡事实门禁的真源）。

背景（R7，2026-12-26）：SkillHub wm-data / wm-xs / wmshare 三张技能卡人工维护、
互不引用且存在事实矛盾（$GDP 单位、龙虎榜 supported 与否、码表总量）。收敛原则
=「事实面挂门禁、内容面不合并」：本工具从目录运行时真源输出一份数值型事实快照，
skillhub 侧 ``ci/check-published-facts.py`` 对拍三卡——卡内声明与本快照矛盾即红。

设计要点：
  - 计数类事实（域/函数/指标码）全部取自 wmshare 目录运行时（与 check_counts
    同一真源），目录变更 → 快照漂移 → --check 拦截强制重烤；
  - 能力类事实（capabilities）是**人工维护的显式声明表**：每条带 entry 与 note，
    改动走代码评审（这是事实判断，不是可推导数据）；
  - 消费方（skillhub 门禁）在兄弟仓缺失时 SKIP，与 extract_from_scripts 惯例同构。

Usage:
    python3 tools/gen_publish_facts.py           # 重烤 docs/publish_facts.json
    python3 tools/gen_publish_facts.py --check   # 仅校验（CI 门禁）
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
FACTS = REPO / "docs" / "publish_facts.json"

#: 能力事实显式声明表（R7 争议点的唯一权威答案；改动必须带实证 note）。
#: - toplist：wm-data 卡曾误标 unsupported——平台有完整实现（按日/按票/席位）。
#: - gdp：上游 cn 名「国内生产总值(万亿)」是展示标签，值单位=元（asof 实测
#:   107107120000000 ≈ 107.1 万亿，见 market.macro.yaml notes）。
CAPABILITIES = {
    "toplist": {
        "supported": True,
        "entry": "cli.toplist.by_date / cli.toplist.by_symbol / "
                 "cli.toplist.seats_by_date / cli.toplist.seats_by_symbol",
        "note": "龙虎榜：按日榜、单票历史、席位/营业部明细（top_inst 2026-12-05 落库）",
    },
    "hsgt": {
        "supported": True,
        "entry": "cli.moneyflow.hsgt",
        "note": "沪深港通资金流：北向 2024-08-19 起交易所停披露净买入、改披露成交总额"
                "（结构性边界非数据缺失）；南向三列 2026-11-20 起疑口径变更核查中（BACKLOG R3）",
    },
    "gdp": {
        "supported": True,
        "entry": 'cli.macro.asof("$GDP") / cli.macro.query("$GDP")',
        "unit": "元",
        "note": "$GDP/$M2 等流量存量=元（上游 cn 名「(万亿)」为展示标签；"
                "asof 实测 107107120000000 ≈ 107.1 万亿元）",
    },
    "screener": {
        "supported": True,
        "entry": "cli.screener.query(where=..., order=..., fields=[...])",
        "note": "全市场条件选股：服务端索引一次查完；仅物化列可查（未物化码 SDK 本地拦截）",
    },
    "index_top_movers": {
        "supported": True,
        "entry": "cli.screener.index_top_movers(...)",
        "note": "指数成分涨跌 Top（combo 处方：kline.index_top_movers）",
    },
}


def build_facts() -> dict:
    import wmshare

    cat = wmshare.load()
    stats = cat.stats()
    # 309 = 285 核心门面（FRIENDLY_INDEX）+ 24 组合面（COMPOSITE_METHODS），
    # 与 tools/validate_routing.py R1 同一真源口径。
    from wmshare.api import COMPOSITE_METHODS, FRIENDLY_INDEX  # noqa: PLC0415
    friendly_routes = (len({(ns, m) for _c, ns, m, _cn, _u in FRIENDLY_INDEX})
                       + sum(len(ms) for ms in COMPOSITE_METHODS.values()))
    return {
        "schema_version": 1,
        "generated_at": datetime.date.today().isoformat(),
        "source": "wmshare tools/gen_publish_facts.py（目录运行时真源；禁止手改）",
        "counts": {
            "domains": stats["domains"],
            "functions": stats["functions"],
            "friendly_routes": friendly_routes,
            "friendly_routes_note": "285 核心门面 + 24 组合面",
            "metric_total": stats["metric_catalog_total"],
            "metric_total_note": "平台全量指标码数——wm-data 卡 builtin_metrics.json "
                                 "的 346 码是投资者精选子集，非全平台码表",
        },
        "capabilities": CAPABILITIES,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="只校验，不写入")
    args = ap.parse_args(argv)

    text = json.dumps(build_facts(), ensure_ascii=False, indent=1) + "\n"
    current = FACTS.read_text(encoding="utf-8") if FACTS.exists() else ""
    if args.check:
        if text != current:
            print("gen_publish_facts FAIL：publish_facts.json 与目录运行时漂移",
                  file=sys.stderr)
            print("  运行 python tools/gen_publish_facts.py 重烤后提交", file=sys.stderr)
            return 1
        print("gen_publish_facts ok：事实快照与目录真源一致")
        return 0
    FACTS.write_text(text, encoding="utf-8")
    print(f"gen_publish_facts：已重烤 {FACTS.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
