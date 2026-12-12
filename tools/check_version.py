#!/usr/bin/env python3
"""版本一致性门禁（发版 / CI 必跑）：六处声明必须同指一个版本号。

锁死的六处（任一处腐化即失败，并逐处列出实际值）：
  1. src/wmshare/__init__.py::__version__          （基准，单一事实源）
  2. pyproject.toml::project.version               （static）或 dynamic→wmshare.__version__
  3. server.json::version
  4. server.json::packages[0].version
  5. docs/openapi.json::info.version
  6. CHANGELOG.md 顶部 release 段（跳过 [Unreleased]）

pyproject 支持两种声明：
  - static：project.version = "x.y.z"（旧写法，仍校验值相等）
  - dynamic：project.dynamic 含 "version" 且 tool.setuptools.dynamic.version.attr
    == "wmshare.__version__"（M3 起推荐：构建时由 __init__ 注入，零重复硬编码）

另锁 SECURITY.md：当前 minor 线表头 == 基准 major.minor，
Last reviewed 的 as_of == 基准完整版本号。

全程只读；不依赖 wmshare 运行时与第三方包（tomllib 为 3.11+ 标准库，
项目 requires-python 同为 >=3.11），便于在门禁环境独立执行。

``--apply``：发版辅助——按当前 ``__version__`` 滚动 SECURITY.md 支持版本表
（✅ 只保留当前/上一两条 minor 线，其余已知 minor 行降为 ❌ 更早；「及更早/
其余」兜底行原样保留；表内历史遗留空行一并愈合）并把 Last reviewed 的日期
推到今天、as_of 推到基准版本。只在文件有实际变化时写入；幂等。

Usage: python3 tools/check_version.py [--check] [--apply]
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
INIT = REPO / "src" / "wmshare" / "__init__.py"
PYPROJECT = REPO / "pyproject.toml"
SERVER_JSON = REPO / "server.json"
OPENAPI = REPO / "docs" / "openapi.json"
CHANGELOG = REPO / "CHANGELOG.md"
SECURITY = REPO / "SECURITY.md"

MISSING = "（缺失）"
EXPECTED_DYNAMIC_ATTR = "wmshare.__version__"


def _match(pattern: str, text: str) -> str:
    m = re.search(pattern, text, re.M)
    if not m:
        return MISSING
    return m.group(1)


def _pyproject_version(baseline: str) -> tuple[str, bool]:
    """返回 (报告值, 是否与基准一致)。兼容 static 与 dynamic 两种声明。"""
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    proj = data.get("project", {}) or {}
    if "version" in proj:  # static：直接比对值
        val = str(proj["version"])
        return val, val == baseline
    dyn = proj.get("dynamic", []) or []
    if "version" in dyn:  # dynamic：校验 attr 指向基准模块
        tool = data.get("tool", {}) or {}
        st = tool.get("setuptools", {}) or {}
        attr = (st.get("dynamic", {}) or {}).get("version", {}) or {}
        attr = attr.get("attr")
        if attr != EXPECTED_DYNAMIC_ATTR:
            return f"dynamic→{attr}", False
        # attr 指向基准模块，构建时由 __init__ 注入，必然与基准一致。
        return f"dynamic→{EXPECTED_DYNAMIC_ATTR}", True
    return MISSING, False


def collect() -> tuple[str, dict[str, tuple[str, bool]], dict[str, str]]:
    """Return (baseline, six sources as (value, ok), security checks)."""
    init = INIT.read_text(encoding="utf-8")
    baseline = _match(r'__version__\s*=\s*"([^"]+)"', init)
    if baseline == MISSING:
        raise ValueError(f"{INIT} 里找不到 __version__，无法作为互校基准")

    server = json.loads(SERVER_JSON.read_text(encoding="utf-8"))
    packages = server.get("packages") or [{}]
    openapi_ver = str(
        json.loads(OPENAPI.read_text(encoding="utf-8")).get("info", {}).get("version")
        or MISSING)
    changelog_ver = _match(
        r"^##\s*\[(\d+\.\d+\.\d+[^\]]*)\]", CHANGELOG.read_text(encoding="utf-8"))

    pyproj_val, pyproj_ok = _pyproject_version(baseline)

    sources = {
        "src/wmshare/__init__.py::__version__": (baseline, True),
        "pyproject.toml::project.version": (pyproj_val, pyproj_ok),
        "server.json::version": (str(server.get("version") or MISSING),
                                 str(server.get("version")) == baseline),
        "server.json::packages[0].version": (str(packages[0].get("version") or MISSING),
                                             str(packages[0].get("version")) == baseline),
        "docs/openapi.json::info.version": (openapi_ver, openapi_ver == baseline),
        "CHANGELOG.md::top release": (changelog_ver, changelog_ver == baseline),
    }

    sec_text = SECURITY.read_text(encoding="utf-8")
    minor = ".".join(baseline.split(".")[:2])
    security = {
        "SECURITY.md::当前 minor 线": _match(
            r"^\|\s*(\d+\.\d+)\.x\s*\|\s*✅（当前 minor 线）", sec_text),
        "SECURITY.md::Last reviewed as_of": _match(r"as_of\s*`([^`]+)`", sec_text),
    }
    return baseline, sources, {"minor": minor, **security}


def _apply_security(baseline: str) -> list[str]:
    """按基准版本滚动 SECURITY.md 支持版本表与 Last reviewed/as_of。

    外科手术语义：只修正「标注错位」的行——基准 top-2（当前/上一 minor）行的
    标注必须精确；窗口外行仅当仍标 ✅当前/✅上一（过期标注）时降级为 ❌ 更早，
    其余行（如手工维护的「更早，安全修复仅关键项」与「及更早」兜底行）连同
    格式原样保留。返回变更描述列表（空列表 = 文件已符合基准，未写入）。
    """
    minor = ".".join(baseline.split(".")[:2])
    major, minor_num = minor.split(".")
    prev_minor = f"{major}.{int(minor_num) - 1}"
    cur_row = f"| {minor}.x  | ✅（当前 minor 线） |"
    prev_row = f"| {prev_minor}.x  | ✅（上一 minor 线） |"

    text = SECURITY.read_text(encoding="utf-8")
    lines = text.splitlines()

    hdr_idx = next(
        (i for i, ln in enumerate(lines) if ln.startswith("| Version |")), None)
    if hdr_idx is None:
        raise ValueError("SECURITY.md 找不到支持版本表（| Version | Supported |）")
    body_start = hdr_idx + 2  # 跳过表头与分隔行

    tail_idx = body_start
    new_rows: list[str] = []
    table_changed = False
    while tail_idx < len(lines):
        line = lines[tail_idx]
        if not line.startswith("|"):
            break
        m = re.match(r"^\|\s*(\d+\.\d+)\.x\s*\|\s*(.+?)\s*\|\s*$", line)
        if m:
            row_minor, marker = m.group(1), m.group(2)
            if row_minor == minor and line != cur_row:
                new_rows.append(cur_row)
                table_changed = True
            elif row_minor == prev_minor and line != prev_row:
                new_rows.append(prev_row)
                table_changed = True
            elif row_minor not in (minor, prev_minor) and \
                    marker.startswith(("✅（当前", "✅（上一")):
                # 过期的窗口标注（上一轮滚动没跟上）→ 降级
                new_rows.append(
                    f"| {row_minor}.x  | ❌（更早 minor 线，请升级到当前线） |")
                table_changed = True
            else:
                new_rows.append(line)
        else:
            new_rows.append(line)  # 「及更早/其余」兜底行原样保留
        tail_idx += 1

    # 基准窗口行缺失则补插到表体最前（次序：当前、上一）
    have = {m.group(1) for row in new_rows
            if (m := re.match(r"^\|\s*(\d+\.\d+)\.x\s*\|", row))}
    insert: list[str] = []
    if minor not in have:
        insert.append(cur_row)
        table_changed = True
    if prev_minor not in have:
        insert.append(prev_row)
        table_changed = True
    if insert:
        new_rows = insert + new_rows

    changes: list[str] = []
    if table_changed:
        changes.append(f"支持版本表对齐基准窗口 ✅ {minor}.x / {prev_minor}.x"
                       f"（过期窗口标注降级，其余行原样保留）")

    today = datetime.date.today().isoformat()
    new_text = "\n".join(
        lines[:body_start] + new_rows + lines[tail_idx:]) + \
        ("" if text.endswith("\n") else "\n")
    as_of_m = re.search(r"Last reviewed: \S+?（as_of `([^`]+)`）", text)
    if as_of_m is None:
        raise ValueError("SECURITY.md 找不到 Last reviewed（as_of `…`）行")
    as_of_old = as_of_m.group(1)
    if as_of_old != baseline:
        # 日期随版本推进（不单独因日期重写，保证跨天幂等：--check 只锁 as_of）
        today_line = f"Last reviewed: {today}（as_of `{baseline}`）"
        new_text = re.sub(r"Last reviewed: \S+?（as_of `[^`]+`）", today_line,
                          new_text, count=1)
        changes.append(f"Last reviewed → {today}（as_of `{baseline}`）")

    if not changes:
        return []
    SECURITY.write_text(new_text, encoding="utf-8")
    return changes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="只读互校（默认行为；显式给出便于 CI 声明意图）")
    ap.add_argument("--apply", action="store_true",
                    help="按 __version__ 滚动 SECURITY.md 支持版本表与 as_of"
                         "（写入后自动复跑互校）")
    args = ap.parse_args(argv)

    try:
        baseline, sources, security = collect()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"check_version: 读取版本声明失败：{exc}", file=sys.stderr)
        return 2

    if args.apply:
        try:
            changes = _apply_security(baseline)
        except (OSError, ValueError) as exc:
            print(f"check_version apply 失败：{exc}", file=sys.stderr)
            return 2
        if changes:
            for c in changes:
                print(f"check_version apply：{c}")
        else:
            print("check_version apply：SECURITY.md 已符合基准，无需改动")
        try:
            baseline, sources, security = collect()
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"check_version: apply 后复跑读取失败：{exc}", file=sys.stderr)
            return 2

    security_rows = [
        ("SECURITY.md::当前 minor 线",
         security["SECURITY.md::当前 minor 线"], security["minor"]),
        ("SECURITY.md::Last reviewed as_of",
         security["SECURITY.md::Last reviewed as_of"], baseline),
    ]
    mismatches = [(where, got) for where, (got, ok) in sources.items() if not ok]
    mismatches += [(where, got) for where, got, expected in security_rows if got != expected]

    if mismatches:
        bad = {where for where, _ in mismatches}
        print("check_version FAIL：版本声明不一致（逐处实际值如下）", file=sys.stderr)
        for where, (got, _ok) in sources.items():
            print(f"  {'✗' if where in bad else '·'} {where}: {got}", file=sys.stderr)
        for where, got, expected in security_rows:
            print(f"  {'✗' if where in bad else '·'} {where}: {got}（应为 {expected}）",
                  file=sys.stderr)
        print(f"  基准 = src/wmshare/__init__.py::__version__ = {baseline}", file=sys.stderr)
        return 1

    print(f"check_version ok：六处版本声明均为 {baseline}"
          f"（SECURITY.md 当前 minor 线 {security['minor']}.x / as_of {baseline}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
