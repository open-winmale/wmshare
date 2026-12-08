#!/usr/bin/env python3
"""字段契约只读审计：按规则/数据域汇总违规，输出清欠清单（不挂门禁）。

与 ``validate_field_spec.py`` 共用同一套规则实现；差别是本工具**不判失败**，
只输出统计与清单，并支持 ``--write-allowlist`` 生成存量冻结清单。

用法：
  python3 tools/audit_field_spec.py               # 汇总 + Top 清单
  python3 tools/audit_field_spec.py --list        # 全量逐条
  python3 tools/audit_field_spec.py --write-allowlist  # 冻结当前违规为 allowlist
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

import validate_field_spec as vfs  # noqa: E402


def collect() -> list[tuple[str, str, str, str]]:
    """返回 [(interface_key, rule, field_path, message)]。"""
    out: list[tuple[str, str, str, str]] = []
    cat = vfs.wmshare.load()
    entries = vfs._visible_functions(cat)
    for e in entries:
        key = e["key"]
        underlying = vfs.UNDERLYING.get((e.get("ns"), e.get("method")))
        # 与门禁一致：变体后缀（kline.query_bars[_adj]）先剥离再查目录函数。
        lookup = str(underlying).split("[")[0] if underlying else underlying
        try:
            fd = cat.function(lookup) if lookup else {}
        except Exception:
            fd = {}
        fields = vfs._resolve_fields(cat, e, underlying, fd)
        units = fd.get("units") or {}
        field_units = fd.get("field_units") or {}
        boundary = str(fd.get("boundary") or "") or str(e.get("boundary") or "")
        notes = " ".join(str(x) for x in (fd.get("notes") or e.get("notes") or []))
        text = f"{boundary} {notes} {(e.get('returns') or {}).get('desc') or ''}"
        names = {p.split("[")[-1].split(".")[-1] for p, _ in vfs._iter_fields(fields)}
        if names & vfs.QUOTE_FIELDS and not any(w in text for w in vfs.TIMEPOINT_WORDS):
            out.append((key, "R4", "<interface>", "时点未声明"))
        for path, f in vfs._iter_fields(fields):
            leaf = path.split("[")[-1].split(".")[-1]
            cn = str(f.get("cn") or "").strip()
            ftype = str(f.get("type") or "")
            if not cn:
                out.append((key, "R1", path, "说明为空"))
            if ftype in vfs.NUMERIC and not vfs._has_unit(f, leaf, units, field_units):
                kind = ("money" if vfs._is_money_like(leaf) else
                        "share" if vfs._is_share_like(leaf) else
                        "ratio" if vfs._is_ratio_like(leaf) else "")
                if kind:
                    out.append((key, "R2", path, f"{kind} 缺单位"))
            if ftype == "array":
                items = f.get("items") if isinstance(f.get("items"), dict) else {}
                nested = items.get("fields") or f.get("fields")
                scalar = str(items.get("type") or "") in {
                    "string", "float", "int", "bool", "float64", "int64", "number",
                    "array"}
                if not nested and not scalar and (leaf in vfs.CONTAINER_NAMES or items):
                    out.append((key, "R3", path, "容器缺行字段"))
            if leaf in vfs.BLACKLIST:
                out.append((key, "R5", path, f"禁用裸名 {leaf}"))
            elif leaf in vfs.DEPRECATED_NAMES:
                alias_ok = any(w in cn for w in ("别名", "deprecated", "旧名"))
                if not (leaf == "close" and "收盘" in cn) and not alias_ok:
                    out.append((key, "R5", path, f"旧名 {leaf}"))
            if leaf in vfs.DERIVED:
                if not (names & vfs.ANCHORS) and not any(
                        w in f"{boundary} {notes}" for w in ("分母", "区间", "除以", "公式", "÷")):
                    out.append((key, "R6", path, "派生值缺锚点"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="全量逐条输出")
    ap.add_argument("--write-allowlist", action="store_true", help="冻结当前违规为 allowlist")
    args = ap.parse_args()

    rows = collect()
    by_rule = Counter(r[1] for r in rows)
    by_iface = Counter(r[0] for r in rows)
    print(f"违规合计 {len(rows)} | 按规则 {dict(by_rule)} | 涉及接口 {len(by_iface)}")
    print("\nTop 15 接口：")
    for k, n in by_iface.most_common(15):
        rules = Counter(r[1] for r in rows if r[0] == k)
        print(f"  {k:44s} {n:3d}  {dict(rules)}")

    if args.list:
        print("\n全量清单：")
        for key, rule, path, msg in rows:
            print(f"  {rule} {key}.{path}: {msg}")

    if args.write_allowlist:
        allow = {f"{key}.{path}": f"{rule} {msg}（存量冻结，清理后删除）"
                 for key, rule, path, msg in rows}
        vfs.ALLOWLIST.write_text(json.dumps(allow, ensure_ascii=False, indent=1) + "\n",
                                 encoding="utf-8")
        print(f"\n已写入 {vfs.ALLOWLIST.relative_to(REPO)}（{len(allow)} 条）")

    return 0


if __name__ == "__main__":
    sys.exit(main())
