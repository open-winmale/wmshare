#!/usr/bin/env python3
"""wmshare 示例质量门禁（quality + coverage ratchet）。

    python tools/audit_examples.py --check

`--check` 校验（任一不满足即非零退出）：
  - 每个示例 docstring 有 前提/运行/学到/文档 四行元信息，运行命令指向自身；
  - 文档锚点（GUIDE 节名 / API 章节名）真实存在；不再出现已纠正的 2026-07-31 旧边界；
  - 每个示例至少在 tests/test_examples.py 有名字引用（防漏测）；
  - 覆盖棘轮：有示例的数据域 ≥ RATCHET["domains_covered"]，
    docs_visible 接口被示例用到 ≥ RATCHET["docs_visible_used"]。
`python tools/audit_examples.py` 不带 --check 只打印摘要（不落盘，不改仓库）。
"""
from __future__ import annotations

import argparse
import ast
import collections
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import wmshare  # noqa: E402
from wmshare.api import FRIENDLY_INDEX  # noqa: E402
from wmshare.mcp.apis import route_catalog_fn  # noqa: E402

EXAMPLES = ROOT / "examples"
API_PACK = json.loads((ROOT / "docs" / "api_pack.json").read_text(encoding="utf-8"))

DOC_KEYS = ("前提：", "运行：", "学到：", "文档：")
GUIDE_HEADINGS = ("安装与凭证", "核心概念", "单票菜谱", "全市场与行业", "批量取数",
                  "多市场与港美专项", "pandas", "公告变更订阅", "故障排查",
                  "配额与性能实测", "用 AI 学会并用好", "FAQ")
API_CHAPTERS = ("财务数据", "股本股东", "A股数据", "公告与研报", "指数与行业",
                "宏观", "ETF", "转债与衍生", "港股与美股", "附录")


def _docstring(path: Path) -> str:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return ast.get_docstring(tree) or ""


def _cli_calls(path: Path) -> list[tuple[str, int]]:
    """`cli.<ns>.<method>` 引用（friendly 面），带行号。

    既覆盖 `cli.ns.method(...)` 直接调用，也覆盖把方法当回调传入
    （例 19 的 `_safe(cli.dividend.rating, ...)`）。字符串/注释不计。
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Attribute)
                and isinstance(node.value.value, ast.Name)
                and node.value.value.id == "cli"):
            out.append((f"{node.value.attr}.{node.attr}", node.lineno))
        # 底层面调用：cli.call("spot.daily", ...) —— 第一个参数是目录 key 字面量
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "cli" and node.func.attr == "call"
                and node.args and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)):
            out.append((node.args[0].value, node.lineno))
    return out


def _cat_calls(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "cat"):
            out.append(node.func.attr)
    return out


def _dotted_call_names(tree: ast.AST) -> set[str]:
    """All dotted call targets in an AST, e.g. {"cat.search", "cli.cost_estimate"}."""
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            parts = [node.func.attr]
            cur = node.func.value
            while isinstance(cur, ast.Attribute):
                parts.append(cur.attr)
                cur = cur.value
            if isinstance(cur, ast.Name):
                parts.append(cur.id)
            out.add(".".join(reversed(parts)))
    return out


def _classify_tests() -> tuple[dict[str, set[str]], dict[str, str]]:
    """从 tests/test_examples.py 的 AST 归纳每个示例的测试类型。

    类型: offline（离线跑 main）/ e2e（注入 FakeClient 跑 main）/
          raises_only（只断言 replay_unsupported 抛错）/ none。
    """
    src = (ROOT / "tests" / "test_examples.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    by_example: dict[str, set[str]] = collections.defaultdict(set)
    kinds: dict[str, str] = {}
    offline_names = ["02_catalog_tour.py", "03_error_handling.py",
                     "09_ai_skill_setup.py", "12_mcp_server.py"]
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.name.startswith("test_"):
            continue
        body = ast.get_source_segment(src, node) or ""
        if node.name == "test_offline_example_runs":
            for n in offline_names:
                by_example[n].add(node.name)
                kinds[node.name] = "offline"
            continue
        nums = re.findall(r"test_(\d\d)_", node.name)
        if node.name == "test_12_futures_macro":
            nums = ["13"]
        if not nums:
            continue
        if "raises" in node.name:
            kind = "raises_only"
        elif ".main(" in body:
            kind = "e2e"
        elif "pytest.raises" in body:
            kind = "raises_only"
        else:
            kind = "other"
        kinds[node.name] = kind
        for n in nums:
            matches = sorted(EXAMPLES.glob(f"{n}_*.py"))
            if matches:
                by_example[matches[0].name].add(node.name)
    return by_example, kinds


def main(json_out: str | None = None, check: bool = False) -> int:
    cat = wmshare.load()
    stats = cat.stats()

    # ---- friendly 面（api_pack 的 docs_visible） ----
    friendly = {}
    for ns in API_PACK["namespaces"]:
        for e in (ns.get("interfaces") or []) + (ns.get("composites") or []):
            friendly[e["key"]] = e
    visible = {k: e for k, e in friendly.items() if e.get("docs_visible")}
    friendly_keys = set(friendly)

    # ---- catalog 函数 -> domain ----
    fn2domain = {}
    for did, dd in cat.domains.items():
        for fn in dd.get("functions") or []:
            fn2domain[fn["name"]] = did

    def _domain_of(key: str) -> str | None:
        ns, _, method = key.partition(".")
        fn = route_catalog_fn(ns, method)
        if fn and fn in fn2domain:
            return fn2domain[fn]
        if fn and fn in friendly:  # generated 直通：key 本身可能就是目录函数名
            return fn2domain.get(key)
        if key.startswith("etf."):
            # ETF 九视图是组合接口（非目录 raw 函数），归属域在 api_pack 的 domain 字段为 None；
            # 按目录域声明挂到 market.fund（唯一语义对应的数据域）。
            return "market.fund"
        if key.startswith("valuation."):
            # valuation.hist_stats 是组合面，route_catalog_fn 无映射；同域另有 daily_basic raw 函数。
            return "fund.valuation"
        return fn2domain.get(key)

    # ---- 示例扫描 ----
    files = sorted(EXAMPLES.glob("[0-9][0-9]_*.py"))
    per_example = []
    used_friendly: set[str] = set()
    used_all: set[str] = set()
    examples_by_domain: dict[str, set[str]] = collections.defaultdict(set)
    unresolved: set[str] = set()
    for path in files:
        text = path.read_text(encoding="utf-8")
        doc = _docstring(path)
        calls = _cli_calls(path)
        tree = ast.parse(text)
        dotted = _dotted_call_names(tree)
        helper_names = [
            "cost_estimate", "cat.search", "cat.function", "cat.domain",
            "metric_groups", "metrics_in_group", "statements.coverage",
            "symbols_search", "symbols_count", "symbols_freshness",
            "universe_keys", "ops_domains", "filing_forms", "guard_manifest",
            "daily_basic_coverage",
        ]
        helpers = [h for h in helper_names if any(d == h or d.endswith("." + h) for d in dotted)]
        if "DATA_CALENDAR" in text:
            helpers.append("DATA_CALENDAR")
        names = sorted({n for n, _ in calls})
        used_all.update(names)
        for n in names:
            if n in friendly_keys:
                used_friendly.add(n)
            d = _domain_of(n)
            if d:
                examples_by_domain[d].add(path.name[:2])
            else:
                unresolved.add(n)
        run_line = next((ln for ln in doc.splitlines() if ln.startswith("运行：")), "")
        doc_line = next((ln for ln in doc.splitlines() if ln.startswith("文档：")), "")
        guide_miss = []
        for m in re.finditer(r"docs/GUIDE\.md（([^）]*)）", doc_line):
            for tok in m.group(1).split("、"):
                tok = tok.strip()
                if not tok or "§" in tok:
                    continue
                if tok.split("·")[0].strip() not in (ROOT / "docs" / "GUIDE.md").read_text(encoding="utf-8"):
                    guide_miss.append(tok)
        for m in re.finditer(r"docs/GUIDE\.md「([^」]+)」", doc_line):
            if m.group(1) not in (ROOT / "docs" / "GUIDE.md").read_text(encoding="utf-8"):
                guide_miss.append(m.group(1))
        api_anchor = "API" in doc_line
        api_chapter_ok = any(h in doc_line for h in API_CHAPTERS) if api_anchor else None
        per_example.append({
            "file": path.name,
            "title": doc.splitlines()[0][:120] if doc else "",
            "lines": text.count("\n") + 1,
            "metadata_complete": all(k in doc for k in DOC_KEYS),
            "run_cmd_ok": path.name in run_line,
            "guide_anchor_missing": guide_miss,
            "api_anchor": api_anchor,
            "api_anchor_matches_chapter_heading": api_chapter_ok,
            "friendly_calls": names,
            "n_friendly_calls": len(names),
            "cat_calls": sorted(set(_cat_calls(path))),
            "cost_estimate": "cost_estimate" in helpers,
            "mentions_cost_estimate": "cost_estimate" in text,
            "cat_usage": bool(_cat_calls(path)),
            "wmshare_error_caught": bool(re.search(r"except\s+(?:wmshare\.)?WmshareError", text)),
            "mentions_ec": "EC" in text,
            "mentions_unit": "单位" in text,
            "mentions_boundary": bool(re.search(r"覆盖|边界|coverage|coverage_start", text)),
            "stale_2026_07_31": "2026-07-31" in text,
            "helpers": sorted(helpers),
        })

    # ---- 测试 ----
    by_example, kinds = _classify_tests()
    type_of: dict[str, str] = {}
    for f in files:
        tests = by_example.get(f.name, set())
        if not tests:
            type_of[f.name] = "none"
        else:
            ks = {kinds[t] for t in tests}
            if "offline" in ks:
                type_of[f.name] = "offline"
            elif "e2e" in ks:
                type_of[f.name] = "e2e"
            elif "raises_only" in ks:
                type_of[f.name] = "raises_only"
            else:
                type_of[f.name] = "other"
    test_counts = collections.Counter(type_of.values())
    for row in per_example:
        row["test_type"] = type_of[row["file"]]
        row["tests"] = sorted(by_example.get(row["file"], set()))

    # ---- 覆盖 ----
    def _ns_of(key: str) -> str:
        return key.split(".")[0]

    ns_stats = {}
    for ns in API_PACK["namespaces"]:
        items = (ns.get("interfaces") or []) + (ns.get("composites") or [])
        keys = {e["key"] for e in items}
        vis = {k for k in keys if friendly.get(k, {}).get("docs_visible")}
        ns_stats[ns["ns"]] = {
            "cn": ns.get("cn"),
            "domain": ns.get("domain"),
            "interfaces": len(items),
            "docs_visible": len(vis),
            "used": len(keys & used_all),
            "used_docs_visible": len(vis & used_friendly),
            "used_keys": sorted(keys & used_all),
        }

    dom_rows = []
    for did, dd in cat.domains.items():
        vis_here = [k for k in visible if _domain_of(k) == did]
        used_here = [k for k in vis_here if k in used_friendly]
        dom_rows.append({
            "domain": did,
            "cn": dd.get("cn"),
            "category": dd.get("category"),
            "priority": dd.get("priority"),
            "functions": len(dd.get("functions") or []),
            "friendly_docs_visible": len(vis_here),
            "friendly_used": len(used_here),
            "examples": sorted(examples_by_domain.get(did, set())),
            "used_keys": sorted(used_here),
        })
    covered_domains = [d["domain"] for d in dom_rows if d["examples"]]
    uncovered_domains = [d["domain"] for d in dom_rows if not d["examples"]]

    try:
        exact_tag = subprocess.check_output(
            ["git", "describe", "--tags", "--exact-match", "HEAD"], cwd=ROOT, text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except subprocess.CalledProcessError:
        exact_tag = None  # 未打 tag 的提交（开发分支/CI PR）也要能跑审计

    data = {
        "generated_for": "wmshare 示例质量与数据覆盖审计",
        "date": "2026-12-21",
        "repo": {
            "version": wmshare.__version__,
            "head": subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip(),
            "tag": exact_tag,
        },
        "catalog": {
            "domains": stats["domains"],
            "functions": stats["functions"],
            "raw_functions": stats["raw"],
            "computed_functions": stats["computed"],
            "curated_metrics": stats["curated_metrics"],
            "metric_catalog_total": stats["metric_catalog_total"],
            "upstream_rev": stats.get("upstream_rev"),
            "symbols": stats.get("symbols"),
        },
        "api_pack": {
            "interfaces": sum(1 for e in friendly.values() if not e.get("composite")),
            "composites": sum(1 for e in friendly.values() if e.get("composite")),
            "docs_visible": len(visible),
            "docs_visible_interfaces": sum(1 for e in visible.values() if not e.get("composite")),
            "docs_visible_composites": sum(1 for e in visible.values() if e.get("composite")),
            "friendly_index_rows": len(FRIENDLY_INDEX),
        },
        "examples": {
            "count": len(files),
            "metadata_complete": sum(1 for r in per_example if r["metadata_complete"]),
            "run_cmd_ok": sum(1 for r in per_example if r["run_cmd_ok"]),
            "with_cost_estimate": sum(1 for r in per_example if r["cost_estimate"]),
            "mentions_cost_estimate": sum(1 for r in per_example if r["mentions_cost_estimate"]),
            "with_cat_usage": sum(1 for r in per_example if r["cat_usage"]),
            "with_wmshare_error_caught": sum(1 for r in per_example if r["wmshare_error_caught"]),
            "mentions_ec": sum(1 for r in per_example if r["mentions_ec"]),
            "mentions_unit": sum(1 for r in per_example if r["mentions_unit"]),
            "mentions_boundary": sum(1 for r in per_example if r["mentions_boundary"]),
            "stale_2026_07_31": [r["file"] for r in per_example if r["stale_2026_07_31"]],
            "guide_anchor_missing": [{"file": r["file"], "tokens": r["guide_anchor_missing"]}
                                     for r in per_example if r["guide_anchor_missing"]],
            "api_anchor_not_chapter": [r["file"] for r in per_example
                                       if r["api_anchor"] and not r["api_anchor_matches_chapter_heading"]],
            "per_example": per_example,
        },
        "tests": {
            "test_functions": len(kinds),
            "by_type": dict(test_counts),
            "by_example": {r["file"]: r["test_type"] for r in per_example},
            "examples_without_any_test": [r["file"] for r in per_example if r["test_type"] == "none"],
            "examples_raises_only": [r["file"] for r in per_example if r["test_type"] == "raises_only"],
        },
        "coverage": {
            "friendly_used": len(used_friendly),
            "friendly_total": len(friendly),
            "friendly_used_pct": round(100 * len(used_friendly) / len(friendly), 1),
            "docs_visible_used": len(used_friendly & set(visible)),
            "docs_visible_total": len(visible),
            "docs_visible_used_pct": round(100 * len(used_friendly & set(visible)) / len(visible), 1),
            "core_docs_visible_used": len([k for k in used_friendly & set(visible) if not friendly[k].get("composite")]),
            "core_docs_visible_total": sum(1 for e in visible.values() if not e.get("composite")),
            "composite_used": len([k for k in used_friendly if friendly[k].get("composite")]),
            "composite_total": sum(1 for e in friendly.values() if e.get("composite")),
            "domains_covered": len(covered_domains),
            "domains_total": len(dom_rows),
            "uncovered_domains": uncovered_domains,
            "unresolved_friendly_calls": sorted(unresolved),
            "namespaces": ns_stats,
            "domains": dom_rows,
            "uncovered_friendly": sorted(set(visible) - used_friendly),
            "uncovered_friendly_by_ns": dict(collections.Counter(_ns_of(k) for k in set(visible) - used_friendly)),
            "used_friendly": sorted(used_friendly),
        },
    }
    if json_out:
        Path(json_out).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "catalog": data["catalog"],
        "examples": {k: v for k, v in data["examples"].items()
                     if k not in ("per_example", "stale_2026_07_31", "guide_anchor_missing",
                                  "api_anchor_not_chapter")},
        "tests": {k: v for k, v in data["tests"].items() if k != "by_example"},
        "coverage": {k: data["coverage"][k] for k in
                     ("friendly_used", "friendly_total", "friendly_used_pct",
                      "docs_visible_used", "docs_visible_total", "docs_visible_used_pct",
                      "core_docs_visible_used", "core_docs_visible_total",
                      "composite_used", "composite_total", "domains_covered",
                      "domains_total", "uncovered_domains")},
    }, ensure_ascii=False, indent=2))
    if check:
        problems = _check(data)
        for problem in problems:
            print("AUDIT FAIL: " + problem)
        return 1 if problems else 0
    return 0


# 覆盖棘轮：只升不降。提升时同步改这里（并说明是哪批示例带来的提升）。
# 2026-12-22 4.52.0：examples/64_bank_quality.py 覆盖 fund.bank 域四面
# （domains 40→41、docs_visible_used 153→157）。
RATCHET = {"domains_covered": 41, "docs_visible_used": 157}


def _check(data: dict) -> list[str]:
    """返回所有不满足的门禁项（空列表 = 通过）。"""
    probs: list[str] = []
    ex, tests, cov = data["examples"], data["tests"], data["coverage"]
    if ex["metadata_complete"] != ex["count"]:
        probs.append(f"docstring 四行元信息不全：{ex['count'] - ex['metadata_complete']} 个")
    if ex["run_cmd_ok"] != ex["count"]:
        probs.append(f"运行命令未指向自身：{ex['count'] - ex['run_cmd_ok']} 个")
    if ex["stale_2026_07_31"]:
        probs.append(f"仍有 2026-07-31 旧边界：{ex['stale_2026_07_31']}")
    if ex["guide_anchor_missing"]:
        probs.append(f"GUIDE 锚点不存在：{ex['guide_anchor_missing']}")
    if ex["api_anchor_not_chapter"]:
        probs.append(f"API 章节名不是真实标题：{ex['api_anchor_not_chapter']}")
    if tests["examples_without_any_test"]:
        probs.append(f"无测试引用的示例：{tests['examples_without_any_test']}")
    if tests["examples_raises_only"]:
        probs.append(f"只有 raises-only 测试的示例：{tests['examples_raises_only']}")
    for key, floor in RATCHET.items():
        if cov[key] < floor:
            probs.append(f"覆盖棘轮 {key}={cov[key]} < 下限 {floor}")
    return probs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="按棘轮/质量门禁判定退出码")
    parser.add_argument("--json-out", default="", help="可选：把完整底数写入 JSON 文件")
    args = parser.parse_args()
    sys.exit(main(json_out=args.json_out or None, check=args.check))
