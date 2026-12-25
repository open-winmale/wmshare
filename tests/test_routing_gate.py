"""路由门禁测试：意图→路由电池 + 结构完备性（tools/validate_routing.py）。

棘轮基线（只增不减，2026-12-25 首批）：
  ROUTE_CASES_MIN = 30（tests/fixtures/routing_cases.json 用例数下限）
  SKILL_TREE_MIN_ROWS = 40（SKILL.md §4 决策树数据行数下限）
收紧/新增接口时同步本文件常量并在注释里写日期与理由（test_guard_baseline 惯例）。
"""
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests" / "fixtures" / "routing_cases.json"
SKILL = REPO / "src" / "wmshare" / "skills" / "wmshare" / "SKILL.md"

ROUTE_CASES_MIN = 30  # 2026-12-25 首批 30 条
SKILL_TREE_MIN_ROWS = 40  # 2026-12-25 补 9 行后实测 40 行


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *cmd], cwd=REPO,
                          capture_output=True, text=True)


def test_validate_routing_green():
    r = _run(["tools/validate_routing.py"])
    assert r.returncode == 0, r.stdout + r.stderr


def test_routing_fixture_shape_and_ratchet():
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    cases = doc.get("cases") or []
    assert len(cases) >= ROUTE_CASES_MIN, (
        f"路由电池 {len(cases)} 条 < 棘轮下限 {ROUTE_CASES_MIN}；"
        "新增接口须同步补用例（只增不减）")
    for case in cases:
        assert case.get("intent"), case
        assert case.get("expect"), case


def test_skill_decision_tree_ratchet():
    """SKILL.md §4 决策树行数棘轮：新意图可加行，存量行不得删。"""
    text = SKILL.read_text(encoding="utf-8")
    section = text.split("## 4. 意图 → 接口决策树", 1)[-1]
    section = section.split("## 5.", 1)[0]
    rows = [ln for ln in section.splitlines()
            if ln.startswith("| ") and not ln.startswith("| 用户意图")
            and "---" not in ln]
    assert len(rows) >= SKILL_TREE_MIN_ROWS, (
        f"决策树 {len(rows)} 行 < 棘轮下限 {SKILL_TREE_MIN_ROWS}")


def test_routing_expected_names_exist():
    """夹具 expect 的目录函数名/门面名必须真实存在（防夹具腐化）。"""
    sys.path.insert(0, str(REPO / "src"))
    import wmshare  # noqa: PLC0415
    from wmshare.api import COMPOSITE_METHODS, FRIENDLY_INDEX, friendly_underlying  # noqa: PLC0415

    cat = wmshare.load()
    known_api = {f"{ns}.{m}" for _c, ns, m, _cn, _u in FRIENDLY_INDEX}
    known_api |= {f"{ns}.{m}" for ns, ms in COMPOSITE_METHODS.items() for m in ms}
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for case in doc["cases"]:
        for expect in case["expect"]:
            if expect.startswith(("metric:", "field:")):
                continue
            if expect.count(".") == 1:
                ns, _, method = expect.partition(".")
                if expect in known_api:
                    continue
                try:
                    cat.function(expect)
                except Exception as e:
                    u = friendly_underlying(ns, method)
                    raise AssertionError(
                        f"夹具 {case['intent']} expect {expect!r} 不存在"
                        f"（underlying={u!r}）: {e}") from e
