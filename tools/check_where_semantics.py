#!/usr/bin/env python3
"""where 表达式语义门禁：拦住「能跑通但结果错」的两类写法。

这两类错误的共同点是**服务端不报错**——离线回放直接 `replay_unsupported` 跳过，
live 冒烟看到 count 是数字就通过，所以只能静态识别表达式形态：

1. **中文名等值行业字段**：`$INDUSTRY_CUR_1` 存的是行业键 `industry.S48`；
   写 `== "银行"` 静默命中 0 行（2026-12-26 live 实测 0 行 vs `industry.S48` 的 42 行）。
   该错误曾在 `examples/04_screener.py` 存活并进入用户脚本。
2. **CONTAINS 用在数组标签字段**：`CONTAINS($INDUSTRY_TAGS, "电力")` 是
   「拼接后子串匹配」——跨层级误伤（404 行 vs `HAS` 的 106 行）且不在
   kernel 下推白名单（单条件 50,421 EC vs 70 EC，约 720 倍）。

扫描范围：examples/*.py 字符串字面量 + docs/**/*.md 的 ```python 代码块。
文档里的 ❌ 反例行按物理行豁免（教学需要写出坏样例）。

判定逻辑唯一实现：`tests/test_where_semantics.py` 导入本模块，不复制实现。
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples"
DOCS = REPO / "docs"

# 存行业键（industry.SXX）的字段——等值时右侧必须是键，不能是中文名
INDUSTRY_KEY_FIELDS = (
    "$INDUSTRY_CUR_1", "$INDUSTRY_CUR_2", "$INDUSTRY_CUR_3", "$INDUSTRY_CUR",
    "$ORG_INDUSTRY_CODE", "$ORG_INDUSTRY_INDEX",
)

# 数组型标签字段——只允许 HAS/IN，禁止 CONTAINS
TAG_ARRAY_FIELDS = (
    "$INDUSTRY_TAGS", "$CSRC_INDUSTRY_TAGS", "$CONCEPT_TAGS",
    "$INDEX_MEMBERSHIP_TAGS", "$HOLDER_TYPE_TAGS", "$HOLDER_TYPE_TAGS_LAST",
    "$PRODUCT_NAME_TAGS", "$EM2016_TAGS",
)

_CJK = re.compile(r"[\u4e00-\u9fff]")
# 文档里要讲清「错误写法长什么样」就必须能写出坏样例；反例行以 ❌ 标注，
# 按物理行豁免——不整块跳过，否则真错误会搭便车藏进反例段落。
NEGATIVE_MARK = "❌"


def _alt(fields: tuple[str, ...]) -> str:
    return "|".join(re.escape(f) for f in fields)


def _example_strings() -> list[tuple[Path, int, str]]:
    """examples/*.py 里所有字符串字面量（where 表达式的载体）。"""
    out: list[tuple[Path, int, str]] = []
    if not EXAMPLES.is_dir():
        return out
    for path in sorted(EXAMPLES.glob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                out.append((path, node.lineno, node.value))
    return out


def _doc_strings() -> list[tuple[Path, int, str]]:
    """docs/**/*.md 里 ```python 代码块的字符串字面量（❌ 行豁免）。"""
    out: list[tuple[Path, int, str]] = []
    if not DOCS.is_dir():
        return out
    block = re.compile(r"```python\n(.*?)```", re.S)
    for path in sorted(DOCS.rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        for m in block.finditer(text):
            line0 = text[: m.start(1)].count("\n") + 1
            try:
                tree = ast.parse(m.group(1))
            except SyntaxError:
                continue  # 文档片段常带省略号/占位，不是可解析 Python——跳过
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                    continue
                abs_line = line0 + node.lineno - 1
                src = lines[abs_line - 1] if 0 < abs_line <= len(lines) else ""
                if NEGATIVE_MARK in src:
                    continue
                out.append((path, abs_line, node.value))
    return out


def all_strings() -> list[tuple[Path, int, str]]:
    return _example_strings() + _doc_strings()


def industry_name_equalities() -> list[str]:
    """`$INDUSTRY_CUR_* == "中文"` 形态（静默 0 行）。"""
    bad: list[str] = []
    pat = re.compile(
        r"(" + _alt(INDUSTRY_KEY_FIELDS) + r")\s*==\s*\"([^\"]*)\""
    )
    for path, line, text in all_strings():
        for m in pat.finditer(text):
            rhs = m.group(2)
            if _CJK.search(rhs) and not rhs.startswith("industry."):
                bad.append(f"{_rel(path)}:{line}  {m.group(0)}")
    return bad


def contains_on_tag_arrays() -> list[str]:
    """`CONTAINS($数组标签字段, ...)` 形态（子串误伤 + 无法下推）。"""
    bad: list[str] = []
    pat = re.compile(r"CONTAINS\(\s*(" + _alt(TAG_ARRAY_FIELDS) + r")\s*,")
    for path, line, text in all_strings():
        for m in pat.finditer(text):
            bad.append(f"{_rel(path)}:{line}  {m.group(0)}…)")
    return bad


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list", action="store_true", help="逐条列出违规")
    args = ap.parse_args()

    fails: list[tuple[str, list[str]]] = []
    for name, bad in (
        ("行业键字段与中文名等值（静默命中 0 行）", industry_name_equalities()),
        ("CONTAINS 用于数组标签字段（子串误伤 + 无法下推）", contains_on_tag_arrays()),
    ):
        if bad:
            fails.append((name, bad))

    if not fails:
        print("where semantics ok：无行业名等值 / 无 CONTAINS 数组子串匹配")
        return 0

    for name, bad in fails:
        print(f"FAIL {name}：{len(bad)} 处")
        for b in (bad if args.list else bad[:10]):
            print(f"  {b}")
    print("\n修法：行业字段用 industry 前缀键（cli.stocks.industries(1) 取 symbol 再拼）；"
          "数组标签字段用 HAS()/IN()。详见 docs/GUIDE.md §4.0")
    return 1


if __name__ == "__main__":
    sys.exit(main())
