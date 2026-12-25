#!/usr/bin/env python3
"""路由门禁（2026-12-25 AI 亲和性路由批新增）——意图→路由电池 + 结构完备性。

三组规则（FAIL 任一即 exit 1；豁免表 ALLOWLIST 只降不增，须写理由）：
  R1 结构完备性（「路由覆盖所有数据」的机器化）：
     a) FRIENDLY_INDEX ∪ COMPOSITE_METHODS 的每个门面方法：可经
        friendly_underlying 解析到权威目录函数（该函数必须在目录里），
        或本身是组合面（给属性访问处方）。309 = core + composite 不变量。
     b) 每个公开目录函数 cn 非空，且 ``cat.search(cn 全串)`` 能召回自身
        （test_when_to_use 首条不变式的全量推广；豁免表兜漏网）。
  R2 意图电池：tests/fixtures/routing_cases.json 全量离线重放——
     cat.search(整句, limit=8) 须命中 expect（零 EC、零网络）。
  R3 棘轮：电池用例数 ≥ ROUTE_CASES_MIN（只增不减；新增接口须同步补用例，
     见 AGENTS.md「新接口验收模板」路由同步步）。

用法：python tools/validate_routing.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import wmshare  # noqa: E402
from wmshare.api import COMPOSITE_METHODS, FRIENDLY_INDEX, friendly_underlying  # noqa: E402
from wmshare.errors import CatalogError  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "routing_cases.json"

#: R2 电池用例数下限（只增不减；2026-12-25 首批 30 条）
ROUTE_CASES_MIN = 30

#: R1b 召回豁免（目录函数名列表）——cn 全串检索召回不了自身的漏网条目。
#: 只降不增；新增条目须附理由与日期。
ALLOWLIST_RECALL: dict[str, str] = {}


def rule1_structure(fails: list[str]) -> None:
    cat = wmshare.load()
    friendly_pairs = {(ns, method) for _c, ns, method, _cn, _u in FRIENDLY_INDEX}
    composite_pairs = {(ns, m) for ns, ms in COMPOSITE_METHODS.items() for m in ms}
    for ns, method in sorted(friendly_pairs | composite_pairs):
        u = friendly_underlying(ns, method)
        if u is None:
            # 组合面/FRIENDLY_INDEX 占位底层：属性访问处方是合法终态
            continue
        try:
            cat.function(u)
        except CatalogError:
            fails.append(f"R1a: 门面 {ns}.{method} 映射到目录不存在的函数 {u}")
    total = len(friendly_pairs | composite_pairs)
    print(f"R1a: {total} 个门面方法解析/处方检查完成（core={len(friendly_pairs)} composite={len(composite_pairs)}）")

    missing_cn: list[str] = []
    unrecalled: list[str] = []
    all_names: list[str] = [n for fns in cat.functions_by_domain().values() for n in fns]
    for name in all_names:
        fn = cat.function(name)
        if fn.get("internal"):
            continue  # 内部辅助（fmt_* 等）不经公开路由，见 AGENTS.md 内部函数约定
        cn = str(fn.get("cn") or "").strip()
        if not cn:
            missing_cn.append(name)
            continue
        if name in ALLOWLIST_RECALL:
            continue
        rows = cat.search(cn, limit=60)
        names = {r.get("name") for r in rows if r.get("kind") == "function"}
        if name not in names:
            unrecalled.append(name)
    if missing_cn:
        fails.append(f"R1b: {len(missing_cn)} 个公开函数缺 cn：{missing_cn[:8]}")
    unrecalled = [n for n in unrecalled if n not in ALLOWLIST_RECALL]
    if unrecalled:
        fails.append(f"R1b: {len(unrecalled)} 个公开函数 cn 全串检索不召回自身："
                     f"{unrecalled[:8]}（修语料或进 ALLOWLIST_RECALL 并写理由）")
    print(f"R1b: 公开函数 cn 非空 + 全串召回检查完成（豁免 {len(ALLOWLIST_RECALL)}）")


def _row_key(row: dict) -> str:
    return str(row.get("name") or row.get("target") or row.get("code") or "")


def _hit(row: dict, expect: str, cat) -> bool:
    kind = row.get("kind")
    if expect.startswith("metric:"):
        code = _row_key(row)
        return kind == "metric" and code.startswith(expect[len("metric:"):])
    if expect.startswith("field:"):
        want = expect[len("field:"):]
        return kind == "statement_field" and want in str(row.get("cn") or "")
    key = _row_key(row)
    if key == expect:
        return True
    if kind == "api" and row.get("target") == expect:
        return True
    # 门面名 → 权威底层名等价匹配
    if expect.count(".") == 1:
        ns, _, method = expect.partition(".")
        u = friendly_underlying(ns, method)
        if u and key == u:
            return True
    return False


def rule2_battery(fails: list[str]) -> int:
    cat = wmshare.load()
    cases = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]
    missed: list[str] = []
    for case in cases:
        rows = cat.search(case["intent"], limit=8)
        if not any(_hit(r, e, cat) for r in rows for e in case["expect"]):
            got = [f"{r.get('kind')}:{_row_key(r)}" for r in rows[:4]]
            missed.append(f"{case['intent']}（期望 {'/'.join(case['expect'])}；实得 {got}）")
    if missed:
        fails.append(f"R2: 意图电池 {len(missed)}/{len(cases)} 未命中：{missed[:4]}")
    print(f"R2: 意图电池 {len(cases) - len(missed)}/{len(cases)} 命中")
    return len(cases)


def main() -> int:
    fails: list[str] = []
    rule1_structure(fails)
    n_cases = rule2_battery(fails)
    if n_cases < ROUTE_CASES_MIN:
        fails.append(f"R3: 意图电池 {n_cases} 条 < 棘轮下限 {ROUTE_CASES_MIN}"
                     "（新增接口须同步补用例，只增不减）")
    else:
        print(f"R3: 棘轮 {n_cases} ≥ {ROUTE_CASES_MIN} OK")
    if fails:
        print("\n== validate_routing FAIL ==")
        for f in fails:
            print(" -", f)
        return 1
    print("\nvalidate_routing: 全部通过（R1 结构完备 / R2 电池 / R3 棘轮）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
