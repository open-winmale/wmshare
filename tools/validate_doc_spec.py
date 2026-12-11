#!/usr/bin/env python3
"""文档规范门禁：docs_visible 接口必须符合分节文档规范（对后续新增接口强制）。

规则（对 ``docs/api_pack.json`` 的 docs_visible 接口逐个检查）：

  1. when_to_use 必填：非空 list 且 ≥3 条（应用场景 bullet，datayes 式分节料源）
  2. boundary 必填：非空字符串（口径与边界一句话）
  3. options↔门面一致性：``params[].options[].value`` 必须出现在门面方法源码中
     （拦死值——yaml 枚举与代码白名单漂移即红）
  4. 门面白名单↔options 反向对拍（WARNING）：方法源码里的 ``not in ("a","b")``
     短字面量白名单，若没有任何参数的 options 覆盖 → 提示补 options
     （先警告后硬化；误报源=非签名参数的内部白名单）

用法：``python3 tools/validate_doc_spec.py``；FAIL 即退出码 1（挂 AGENTS 门禁
清单与 ci.yml，随文档结构化批次收尾启用）。
"""
from __future__ import annotations

import inspect
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PACK = REPO / "docs" / "api_pack.json"

sys.path.insert(0, str(REPO / "src"))

# 门面白名单模式：`xxx not in ("a", "b", ...)` / `xxx in ("a", "b", ...)`
_WHITELIST = re.compile(
    r"(\w+)\s+not\s+in\s*\(([^)]*)\)", re.S)
_STR_LIT = re.compile(r"[\"']([A-Za-z0-9_.\-/]{1,24})[\"']")


def _facade_source(ns: str, method: str) -> str:
    from wmshare.api import FRIENDLY_NAMESPACES
    try:
        return inspect.getsource(getattr(FRIENDLY_NAMESPACES[ns], method))
    except (OSError, TypeError):
        return ""


def _whitelist_literals(src: str) -> dict[str, set[str]]:
    """方法源码里 `x not in ("a","b")` 形态的白名单 → 变量名→字面量集合。"""
    out: dict[str, set[str]] = {}
    for m in _WHITELIST.finditer(src):
        vals = set(_STR_LIT.findall(m.group(2)))
        if len(vals) >= 2:  # 单值 if 判断不算枚举
            out.setdefault(m.group(1), set()).update(vals)
    return out


def main() -> int:
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    # 4.36.0：组合面（COMPOSITE_METHODS，24 面）此前完全不进门禁——只扫
    # `interfaces` 让「新组合面漏 when_to_use/boundary」静默通过。组合面与核心
    # 接口在 INTERFACE_SPEC §1.4 是同一套合同（「组合面与核心接口同合同」），
    # 故一并纳入（docs_visible 过滤相同）。
    entries = [e for ns in pack["namespaces"]
               for e in (*(ns.get("interfaces") or []), *(ns.get("composites") or []))
               if e.get("docs_visible")]

    fails: list[str] = []
    warns: list[str] = []
    for e in entries:
        key = e["key"]
        wtu = e.get("when_to_use") or []
        bnd = e.get("boundary") or ""
        if not isinstance(wtu, list) or len(wtu) < 3:
            fails.append(f"{key}: when_to_use 需 ≥3 条应用场景（现 {len(wtu) if isinstance(wtu, list) else '非列表'}）")
        if not (isinstance(bnd, str) and bnd.strip()):
            fails.append(f"{key}: boundary 缺失（口径与边界一句话）")

        # 规则 5（4.27.0）：coverage_start 声明形态。
        # 只校验「写了就必须合法」——没写的接口由存量棘轮看住（见下方 baseline），
        # 因为一次性给 ~250 个接口补起点不现实，且不少接口确实无稳定起点。
        cov = e.get("coverage_start")
        if cov is not None:
            if not isinstance(cov, dict):
                fails.append(f"{key}: coverage_start 必须是对象 {{date, note}}")
            else:
                day = cov.get("date")
                note = str(cov.get("note") or "").strip()
                if day is not None and not (
                        isinstance(day, str) and len(day) == 10
                        and day[4] == "-" and day[7] == "-"
                        and day.replace("-", "").isdigit()):
                    fails.append(f"{key}: coverage_start.date 需 YYYY-MM-DD 或 null（现 {day!r}）")
                if day is None and len(note) < 8:
                    fails.append(
                        f"{key}: coverage_start.date=null 时 note 必须写明为何无稳定起点"
                        f"（现 {note!r}）——「没查过」不是理由")

        src = _facade_source(e["ns"], e["method"])
        # 规则 3：options 值必须在门面源码中出现（拦死值）
        for p in e.get("params") or []:
            for o in p.get("options") or []:
                v = str(o.get("value") or "")
                if v and v not in src:
                    fails.append(f"{key}: 参数 {p['name']} options 值 {v!r} 未在门面源码出现（死值/漂移）")
        # 规则 4（WARNING）：源码白名单未被任何 options 覆盖 → 提示补枚举罗列
        if src:
            covered: set[str] = set()
            for p in e.get("params") or []:
                for o in p.get("options") or []:
                    covered.add(str(o.get("value") or ""))
            for _var, vals in _whitelist_literals(src).items():
                # 字面量本身在源码必然出现——只报「未被 options 罗列」的
                miss_doc = sorted(v for v in vals if v not in covered)
                if miss_doc and len(miss_doc) >= 2:
                    warns.append(f"{key}: 源码白名单 {miss_doc} 未被任何参数 options 罗列（建议补枚举）")

    print(f"docs_visible 接口 {len(entries)}：FAIL {len(fails)} / WARN {len(warns)}")
    if warns:
        print("\nWARN（建议补 options，不拦）:")
        for w in warns[:40]:
            print(f"  ~ {w}")
        if len(warns) > 40:
            print(f"  …另有 {len(warns) - 40} 条")
    if fails:
        print("\nFAIL:", file=sys.stderr)
        for f in fails[:60]:
            print(f"  - {f}", file=sys.stderr)
        if len(fails) > 60:
            print(f"  …另有 {len(fails) - 60} 条", file=sys.stderr)
        return 1
    print("doc spec valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
