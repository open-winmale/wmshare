#!/usr/bin/env python3
"""审计接口文档结构规范符合度（只读报告，不挂门禁）。

对 ``docs/api_pack.json`` 的 docs_visible 接口逐个检查：

  1. when_to_use（应用场景 bullet 列表）缺失
  2. boundary（口径与边界一句话）缺失
  3. intro 单段超长（>200 字，混排候选——应拆段或迁 when_to_use/boundary）
  4. 参数 desc 含散文枚举（「只接受 / 取值 / A/B/C」模式）但无结构化 options
     （枚举罗列应走 params[].options，与门面白名单一致性由 validate_doc_spec 对拍）

用法：``python3 tools/audit_doc_structure.py``（概览 + 全清单）
      ``python3 tools/audit_doc_structure.py --pending``（只列缺 when_to_use/boundary）
"""
from __future__ import annotations

import argparse
import inspect
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PACK = REPO / "docs" / "api_pack.json"

sys.path.insert(0, str(REPO / "src"))
from wmshare.api import FRIENDLY_INDEX, FRIENDLY_NAMESPACES  # noqa: E402

# 散文枚举候选：desc 里出现「只接受/取值/A|B|C 斜杠枚举」模式
ENUM_PROSE = re.compile(r"只接受|取值[:：]|（[a-z0-9_]+(/[a-z0-9_]+){1,}）|^[a-z0-9_]+(/[a-z0-9_]+){1,}（")


def _enum_prose_params(entry: dict) -> list[str]:
    out = []
    for p in entry.get("params") or []:
        if p.get("options"):
            continue
        d = str(p.get("desc") or "")
        if ENUM_PROSE.search(d):
            out.append(p["name"])
    return out


def _lost_tails() -> dict[str, str]:
    """docstring :param 字段区之后有正文、但未以空行与字段区隔开（生成器无法恢复）的接口。

    正常恢复路径：字段区后**空行**即截断字段区、尾段进 intro；本检查抓的是
    「字段行直接接正文行」的写法——正文仍被丢弃，需要手工在 docstring 里补
    空行（或把内容迁进 notes/正文段）。
    """
    lost: dict[str, str] = {}
    for _, ns, method, _cn, _u in FRIENDLY_INDEX:
        doc = inspect.getdoc(getattr(FRIENDLY_NAMESPACES[ns], method)) or ""
        lines = doc.strip().splitlines()[1:]
        seen_field = False
        tail: list[str] = []
        blank_after_fields = False
        for ln in lines:
            t = ln.strip()
            if t.startswith(":"):
                seen_field = True
                continue
            if seen_field:
                if not t:
                    blank_after_fields = True
                    break
                tail.append(t)
        if tail and not blank_after_fields:
            lost[f"{ns}.{method}"] = " ".join(tail)[:80]
    return lost


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pending", action="store_true", help="只列缺 when_to_use/boundary 的接口")
    args = ap.parse_args()

    pack = json.loads(PACK.read_text(encoding="utf-8"))
    entries = [e for ns in pack["namespaces"] for e in ns.get("interfaces", [])
               if e.get("docs_visible")]
    no_wtu = [e["key"] for e in entries if not e.get("when_to_use")]
    no_bnd = [e["key"] for e in entries if not e.get("boundary")]
    long_intro = []
    for e in entries:
        paras = e.get("intro") or []
        bad = [(len(p), p[:50]) for p in paras if len(p) > 200]
        if bad:
            long_intro.append((e["key"], bad[0]))
    enum_prose = []
    for e in entries:
        names = _enum_prose_params(e)
        if names:
            enum_prose.append((e["key"], names))
    lost = _lost_tails()

    print(f"docs_visible 接口 {len(entries)} 个")
    print(f"  缺 when_to_use: {len(no_wtu)}")
    print(f"  缺 boundary:    {len(no_bnd)}")
    print(f"  intro 单段>200字: {len(long_intro)}")
    print(f"  参数散文枚举缺 options: {len(enum_prose)}")
    print(f"  docstring 尾段仍被丢（字段区后无空行）: {len(lost)}")
    if args.pending:
        for k in no_wtu:
            print(f"  PENDING {k}")
        return 0
    for k, (n, head) in long_intro:
        print(f"  LONG-INTRO {k} ({n}字): {head}…")
    for k, names in enum_prose:
        print(f"  ENUM-PROSE {k}: {names}")
    for k, s in lost.items():
        print(f"  LOST-TAIL {k}: {s}…")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
