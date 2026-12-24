#!/usr/bin/env python3
"""Generate docs/coverage.json — 数据覆盖边界单源快照（生成物，禁止手改）。

三个声明性来源，不手写任何能力边界：
1. `_catalog/domains/*.yaml`：每域 id/cn/kind/category/priority/markets/description
2. `docs/LIMITS.md` §6 已知缺口表（自动跳过 ~~已闭环~~ 划线行）
3. 兄弟仓 `../airflow/data_monitor/stats_config.py` 的 STATS_CHECKS
   （复用 gen_data_calendar 的 AST 解析，不 import airflow；兄弟仓缺失时
   calendar 置空并标 `source_missing: true`，显式不静默）

`--check` 重生成逐字节比对，漂移即退出 1（登记进 AGENTS.md 门禁清单）。
对外展示：open-platform 站点 `/coverage` 页消费本文件。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml  # noqa: E402
from gen_data_calendar import SIBLING, _parse_checks, _safe  # noqa: E402

OUT = REPO / "docs" / "coverage.json"
DOMAINS_DIR = REPO / "src" / "wmshare" / "_catalog" / "domains"
LIMITS = REPO / "docs" / "LIMITS.md"

# DATA_CALENDAR 的刷新阈值口径（与 gen_data_calendar 保持一致）
FREQ_CN = {
    "daily": "日",
    "monthly": "月",
    "quarterly_cn": "季（A 股）",
    "quarterly_hk": "季（港股）",
    "event_driven": "事件驱动",
    "timestamp": "时间戳",
}


def load_domains() -> list[dict]:
    domains = []
    for path in sorted(DOMAINS_DIR.glob("*.yaml")):
        meta = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        domains.append(
            {
                "id": meta.get("id") or path.stem,
                "cn": meta.get("cn", ""),
                "kind": meta.get("kind", ""),
                "category": meta.get("category", ""),
                "priority": meta.get("priority", ""),
                "markets": list(meta.get("markets") or []),
                # description 去折叠换行（yaml 折叠标量），保留单段
                "description": _safe(re.sub(r"\s+", " ", str(meta.get("description", "")))).strip(),
            }
        )
    domains.sort(key=lambda d: d["id"])
    return domains


def load_gaps() -> list[dict]:
    """解析 LIMITS §6 表；~~划线~~ 行视为已闭环，跳过。"""
    text = LIMITS.read_text(encoding="utf-8")
    m = re.search(r"## 6\. 已知口径/单位缺口.*?\n(.*?)\n## 7\.", text, re.S)
    if not m:  # 标题措辞变化时不静默吞：显式报错
        raise SystemExit("[gen-coverage] LIMITS.md §6 标题未匹配到，请同步本解析器")
    rows: list[dict] = []
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line.startswith("|") or set(line) <= {"|", "-", " ", ":"}:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 4 or cells[0] in ("面", "---", ""):
            continue
        if "~~" in line:  # 已闭环条目不进覆盖边界
            continue
        rows.append(
            {
                "face": _safe(cells[0]),
                "gap": _safe(cells[1]),
                "sdk_behavior": _safe(cells[2]),
                "caller_guidance": _safe(cells[3]),
            }
        )
    return rows


def load_calendar() -> dict:
    if not SIBLING.exists():
        return {"source_missing": True, "anchor": None, "datasets": []}
    checks = [c for c in _parse_checks(SIBLING) if c.get("_call") == "StatsCheck"]
    datasets = []
    for c in sorted(checks, key=lambda x: (str(x.get("group", "")), str(x.get("label", "")))):
        warn = c.get("warn_days")
        datasets.append(
            {
                "group": _safe(c.get("group", "")),
                "label": _safe(c.get("label", "")),
                "market": _safe(c.get("market", "")),
                "collection": _safe(c.get("collection", "")),
                "frequency": FREQ_CN.get(str(c.get("update_frequency", "")), str(c.get("update_frequency", ""))),
                "stale_days": int(c.get("staleness_days") or 0),
                "warn_days": int(warn) if warn is not None else None,
                "priority": f"P{int(c.get('priority', 2))}",
            }
        )
    digest = hashlib.sha256(SIBLING.read_bytes()).hexdigest()[:12]
    return {"source_missing": False, "anchor": f"STATS_CHECKS@{digest}", "datasets": datasets}


def build_doc() -> str:
    doc = {
        "schema_version": 1,
        "domains": load_domains(),
        "known_gaps": load_gaps(),
        "update_calendar": load_calendar(),
        "sources": {
            "domains_dir": "src/wmshare/_catalog/domains/*.yaml",
            "gaps": "docs/LIMITS.md §6",
            "calendar": "../airflow/data_monitor/stats_config.py STATS_CHECKS",
            "note": "本文件为生成物（tools/gen_coverage.py），禁止手改；能力边界以目录声明与 LIMITS.md 为权威",
        },
    }
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def _comparable(doc: dict, *, with_calendar: bool) -> dict:
    """漂移比对用的可比投影；兄弟仓缺失时剔除 calendar 段（否则 CI 恒红）。"""
    out = {k: doc.get(k) for k in ("schema_version", "domains", "known_gaps", "sources")}
    if with_calendar:
        out["update_calendar"] = doc.get("update_calendar")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="重生成并与 docs/coverage.json 逐字节比对")
    args = ap.parse_args()
    content = build_doc()
    if args.check:
        if not OUT.exists():
            print(f"[gen-coverage] drift: {OUT.name} 不存在（重跑 python tools/gen_coverage.py 更新）")
            return 1
        with_calendar = SIBLING.exists()
        expect = _comparable(json.loads(content), with_calendar=with_calendar)
        actual = _comparable(json.loads(OUT.read_text(encoding="utf-8")), with_calendar=with_calendar)
        if actual != expect:
            print("[gen-coverage] drift: coverage.json 与声明源不一致（重跑 python tools/gen_coverage.py 更新）")
            return 1
        if not with_calendar:
            # G1（2026-12-24）：兄弟仓缺失但 committed 产物含真实日历 = 重烤即塌缩，
            # 必须给出可判读信号（曾静默假删 1,797 行，防坑 12）；warn-only 不改退出码。
            try:
                committed = json.loads(OUT.read_text(encoding="utf-8")).get("update_calendar") or {}
            except (OSError, ValueError):
                committed = {}
            if committed and not committed.get("source_missing"):
                print(
                    f"[gen-coverage] WARN: 兄弟仓缺失但 committed coverage.json 含真实 "
                    f"update_calendar（{len(committed.get('datasets') or [])} 数据集）——"
                    "此状态下重烤会把它塌缩为占位（曾静默假删 1,797 行，防坑 12）；"
                    "请在主检出或带正确上游路径重烤",
                    file=sys.stderr)
            print(f"[gen-coverage] partial: 兄弟仓缺失（{SIBLING}），仅校验 domains/known_gaps/sources")
            return 0
        print("[gen-coverage] ok: coverage.json 与声明源一致")
        return 0
    _prev_cal = None
    if OUT.exists():
        try:
            _prev_cal = json.loads(OUT.read_text(encoding="utf-8")).get("update_calendar") or None
        except (OSError, ValueError):
            _prev_cal = None
    OUT.write_text(content, encoding="utf-8")
    doc = json.loads(content)
    if doc["update_calendar"].get("source_missing"):
        if _prev_cal and not _prev_cal.get("source_missing"):
            print(
                f"[gen-coverage] WARN: 本次兄弟仓缺失，update_calendar 由真实日历"
                f"（{len(_prev_cal.get('datasets') or [])} 数据集）塌缩为占位"
                "（曾静默假删 1,797 行，防坑 12）——请在主检出或带正确上游路径重烤后再次运行",
                file=sys.stderr)
        else:
            print("[gen-coverage] WARN: 兄弟仓缺失，update_calendar 为占位（本次未生成日历）",
                  file=sys.stderr)
    n_cal = "missing" if doc["update_calendar"]["source_missing"] else len(doc["update_calendar"]["datasets"])
    print(
        f"wrote docs/coverage.json（{len(content.encode('utf-8'))} bytes）："
        f"{len(doc['domains'])} 域 / {len(doc['known_gaps'])} 缺口 / 日历 {n_cal} 数据集"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
