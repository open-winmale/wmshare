"""S5 遗留项：CI 覆盖率策略的机器锚点。

只校验**覆盖率 step 的 run 命令行本身**。不锚定注释文本：注释里出现
`--cov-branch` 字样会让「删掉 run 里的 --cov-branch」这类改动假绿，
而改写注释措辞又会误拒合法输入——两种都是不可信的门禁。
"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CI = REPO / ".github" / "workflows" / "ci.yml"
PYPROJECT = REPO / "pyproject.toml"


def _coverage_run_line() -> str:
    """只返回覆盖率 step 的 run: 命令行，不含上方注释。"""
    for line in CI.read_text(encoding="utf-8").splitlines():
        if re.match(r"^\s*run:\s*pytest\s", line):
            return line.strip()
    raise AssertionError("ci.yml 找不到覆盖率 step 的 run 命令")


def test_ci_coverage_step_enables_branch_coverage():
    run = _coverage_run_line()
    assert "--cov=wmshare" in run
    assert "--cov-branch" in run
    assert "--cov-fail-under=85" in run


def test_fail_under_matches_pyproject_baseline():
    text = PYPROJECT.read_text(encoding="utf-8")
    m = re.search(r"^fail_under\s*=\s*(\d+)$", text, re.M)
    assert m and int(m.group(1)) == 85
    assert "--cov-fail-under=85" in _coverage_run_line()


def test_branch_mode_always_keeps_explicit_floor():
    """开分支口径必须同时带显式阈值，防止只加 --cov-branch 让门禁空转。"""
    run = _coverage_run_line()
    if "--cov-branch" in run:
        assert re.search(r"--cov-fail-under=\d+", run), (
            "启用 --cov-branch 时必须显式给出 --cov-fail-under")


def test_coverage_step_runs_after_install():
    """覆盖率 step 必须在依赖安装之后，避免未装依赖时的假绿/假红。"""
    lines = CI.read_text(encoding="utf-8").splitlines()
    install = next(i for i, line in enumerate(lines)
                   if re.match(r"^\s*run: pip install", line))
    coverage = next(i for i, line in enumerate(lines)
                    if re.match(r"^\s*run: pytest", line))
    assert install < coverage


def test_agents_gate_list_subset_of_ci_steps():
    """AGENTS.md 里登记的**生成物漂移门禁**（`--check` 族）都必须真出现在 ci.yml。

    2026-12-16 实锤：`gen_coverage.py --check` 写进 AGENTS.md 门禁清单（9280b2b）
    但 ci.yml 未接（当批备注「另批征求」），随后 T3 加 commodity.spot 新域时
    coverage.json 未再生、门禁在 main 上恒红而 CI 全绿——登记≠执行的口子。
    本测试把「AGENTS 漂移门禁 ⊆ CI step」变成机器锚点。

    只约束 `--check` 族：只读审计工具（audit_field_spec 等，docstring 明确
    「不挂门禁」）与 floor 类非确定性命令不在本锚点范围。
    """
    agents = REPO / "AGENTS.md"
    ci = CI.read_text(encoding="utf-8")
    declared = set()
    for line in agents.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*(?:python\s+)?(tools/\w+\.py)\b", line)
        if m and "--check" in line:
            declared.add(m.group(1))
    assert declared, "AGENTS.md 漂移门禁清单解析为空（格式变了？）"
    missing = sorted(t for t in declared if t not in ci)
    assert not missing, f"AGENTS.md 登记但 ci.yml 未接的漂移门禁：{missing}"
