#!/usr/bin/env python3
"""校验财报提取科目注册表（statements_fields.yaml）的内部一致性。

三轴治理的科目轴合同（docs/STATEMENTS_GOVERNANCE.md）。检查:
  1. 顶层结构与 schema_version / registry_version 必填
  2. 条目枚举合法性：statement / section（与 statement 匹配）/ kind /
     unit_kind（复用 validate_units.UNIT_VOCAB）/ caliber（复用 taxonomy.yaml
     calibers）/ status
  3. id 全局唯一；composite 键（含 composite_hk/composite_us 市场字段）在同一
     statement 作用域内唯一（跨表同名键合法，如 financeExpense 同现于利润表与
     现金流量表；同条目 CN 标量与市场字段重复键合法，如 us shareCapital）
  4. note_code 双向引用闭合：条目引用的目录码必须登记；目录码 anchors 必须
     指回已登记条目（join 源=上游 gen_note_links_xs.py anchor_id）
  5. kind 语义：derived 必须带 formula；total 标记只允许 disclosed；active 条目
     cn 必填，pending_identify 必须 note 说明悬而未决点
  6. metric_code（如登记）必须存在于 metrics.json（本批恒空：报告期科目与
     $TTM 指标码分属口径轴，机械映射=口径混淆）
  7. policy_card.fields 词表合法且必须带 note 或挂 enum_ssot

用法:
  python tools/validate_statement_fields.py
  python tools/validate_statement_fields.py --json
（CI 执行经由 tests/test_statement_fields.py 进程内调用；不改 ci.yml/AGENTS.md）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[1]
CATALOG = REPO / "src" / "wmshare" / "_catalog"
REGISTRY = CATALOG / "statements_fields.yaml"
METRICS = CATALOG / "generated" / "metrics.json"
TAXONOMY = CATALOG / "taxonomy.yaml"

STATEMENTS = ("bs", "is", "cf", "kf")
SECTION_PREFIX = {"bs_ca": "bs", "bs_nca": "bs", "bs_cl": "bs", "bs_ncl": "bs",
                  "bs_eq": "bs", "is_op": "is", "is_nonop": "is", "is_net": "is",
                  "cf_op": "cf", "cf_inv": "cf", "cf_fin": "cf", "cf_end": "cf",
                  "kf_headline": "kf"}
KINDS = ("disclosed", "derived", "meta")
STATUSES = ("active", "pending_identify", "deprecated")

# 弃用作用域（2026-12-04 引入）：弃列常只对某个市场/年段成立——
# 跨市场红线（operateExpense/claimExpense/insuranceReserveProvision/
# otherOperatingExpense/gainsLossesfromChangesinFairValue 在 hk/us 活跃消费）
# 必须用 cn 前缀限定，严禁全市场同键弃用。
DEPRECATED_SCOPES = (
    "all",          # 全市场弃用（三面键都不再可用）
    "cn",           # 仅 A 股弃用（hk/us 同键仍活跃）
    "cn_pre2023",   # A 股 2023+ 新准则无行（年段保留语义）
    "rptdom",       # 仅 rptdom 面弃用
    "note",         # 仅附注面弃用
)


def _unit_vocab() -> set[str]:
    """复用单位台账词表，不造新词（直连 validate_units 单一源）。"""
    try:
        from tools.validate_units import UNIT_VOCAB
    except ImportError:  # 直接 python tools/… 运行时 tools 不在 sys.path
        sys.path.insert(0, str(REPO))
        from tools.validate_units import UNIT_VOCAB
    return set(UNIT_VOCAB)


def _metrics_codes(metrics: dict) -> set[str]:
    """metrics.json 兼容取码（顶层码表 / metrics / codes 任一形态）。"""
    codes: set[str] = set()
    src = metrics.get("metrics") or metrics.get("codes") or metrics
    if isinstance(src, dict):
        for k, v in src.items():
            if isinstance(k, str) and k.startswith("$"):
                codes.add(k)
            elif isinstance(v, dict) and isinstance(v.get("code"), str):
                codes.add(v["code"])
    elif isinstance(src, list):
        for x in src:
            if isinstance(x, str) and x.startswith("$"):
                codes.add(x)
            elif isinstance(x, dict) and isinstance(x.get("code"), str):
                codes.add(x["code"])
    return codes


def _taxonomy_calibers(taxonomy: dict) -> set[str]:
    return set((taxonomy.get("calibers") or {}).keys())


def _check_item(idx: int, item: dict, *, calibers: set[str],
                vocab: set[str], metric_codes: set[str]) -> list[str]:
    where = f"items[{idx}]"
    if item.get("id") is None:
        return [f"{where}: 缺 id"]
    ident = f"items[{item['id']}]"
    errs: list[str] = []

    statement = item.get("statement")
    if statement not in STATEMENTS:
        errs.append(f"{ident}: statement {statement!r} 非法")
    section = item.get("section")
    if section not in SECTION_PREFIX:
        errs.append(f"{ident}: section {section!r} 非法")
    elif statement in STATEMENTS and SECTION_PREFIX[section] != statement:
        errs.append(f"{ident}: section {section!r} 与 statement {statement!r} 不匹配")

    kind = item.get("kind", "disclosed")
    if kind not in KINDS:
        errs.append(f"{ident}: kind {kind!r} 非法")
    if kind == "derived" and not item.get("formula"):
        errs.append(f"{ident}: derived 条目必须带 formula")
    if item.get("total") and kind != "disclosed":
        errs.append(f"{ident}: total 标记只允许 disclosed 条目")

    unit_kind = item.get("unit_kind")
    if unit_kind not in vocab:
        errs.append(f"{ident}: unit_kind {unit_kind!r} 不在 UNIT_VOCAB")

    bad_cal = set(item.get("caliber") or []) - calibers
    if bad_cal:
        errs.append(f"{ident}: caliber {sorted(bad_cal)} 不在 taxonomy calibers")

    status = item.get("status", "active")
    if status not in STATUSES:
        errs.append(f"{ident}: status {status!r} 非法")
    elif status == "active" and not item.get("cn"):
        errs.append(f"{ident}: active 条目 cn 必填（语义未定请标 pending_identify）")
    elif status == "pending_identify" and not item.get("note"):
        errs.append(f"{ident}: pending_identify 条目必须用 note 说明悬而未决点")
    elif status == "deprecated":
        # 弃用态（2026-12-04 引入）：上游确认无源/不可得，按 COMPATIBILITY 走弃用窗口。
        # note 必填（留弃列依据）；deprecated_scope 限定作用域（缺省=全市场，
        # 跨市场红线键必须显式标 CN 年段——hk/us 同键仍活跃，严禁全量弃用）。
        if not item.get("note"):
            errs.append(f"{ident}: deprecated 条目必须用 note 记录弃列依据")
        scope = item.get("deprecated_scope")
        if scope is not None:
            if scope not in DEPRECATED_SCOPES:
                errs.append(
                    f"{ident}: deprecated_scope {scope!r} 非法（可选 {DEPRECATED_SCOPES}）")
            elif scope.startswith("cn") and not item.get("deprecated_since"):
                errs.append(
                    f"{ident}: CN 限定弃用必须写 deprecated_since（生效年段/版本）")

    metric_code = item.get("metric_code")
    if metric_code and metric_code not in metric_codes:
        errs.append(f"{ident}: metric_code {metric_code!r} 不在 metrics.json")

    if kind == "disclosed" and statement != "kf" and not item.get("composite") \
            and not item.get("composite_hk") and not item.get("composite_us") \
            and status == "active" and not item.get("note"):
        errs.append(f"{ident}: composite 键缺省且无 note 说明（未观察≠不存在，须注明）")
    return errs


def _composite_keys(item: dict) -> list[tuple[str, str]]:
    """条目全部 composite 键（CN 标量 + hk/us 市场字段，标量或列表兼容）。"""
    out: list[tuple[str, str]] = []
    for field in ("composite", "composite_hk", "composite_us"):
        v = item.get(field)
        for key in ([v] if isinstance(v, str) else (v or [])):
            out.append((field, key))
    return out


def validate(registry: dict, metrics: dict, taxonomy: dict) -> list[str]:
    errors: list[str] = []

    for key in ("schema_version", "registry_version", "sections", "items",
                "note_codes", "policy_card"):
        if key not in registry:
            errors.append(f"顶层缺必填键: {key}")
    if errors:
        return errors

    calibers = _taxonomy_calibers(taxonomy)
    vocab = _unit_vocab()
    metric_codes = _metrics_codes(metrics)

    items = registry["items"]
    ids: set[str] = set()
    composite_seen: dict[tuple[str, str], str] = {}
    for idx, item in enumerate(items):
        errs = _check_item(idx, item, calibers=calibers, vocab=vocab,
                           metric_codes=metric_codes)
        errors.extend(errs)
        ident = item.get("id")
        if ident:
            if ident in ids:
                errors.append(f"items[{ident}]: id 重复")
            ids.add(ident)
            # composite 键按 statement 作用域唯一（composite/composite_hk/composite_us
            # 联合扫描；同条目 CN 标量与市场字段重复键合法，如 us shareCapital=CN 同名键）
            for _field, key in _composite_keys(item):
                scope = (item.get("statement") or "?", key)
                seen_id = composite_seen.get(scope)
                if seen_id is not None and seen_id != ident:
                    errors.append(
                        f"items[{ident}]: composite 键 {key!r} 在 "
                        f"statement={scope[0]} 内与 {seen_id} 重复")
                composite_seen[scope] = ident

    note_codes = registry["note_codes"]
    code_seen: set[str] = set()
    for idx, nc in enumerate(note_codes):
        code = nc.get("code")
        if not code:
            errors.append(f"note_codes[{idx}]: 缺 code")
            continue
        if code in code_seen:
            errors.append(f"note_codes[{code}]: code 重复")
        code_seen.add(code)
        anchors = nc.get("anchors") or []
        if not anchors:
            errors.append(f"note_codes[{code}]: anchors 为空（目录码必须锚到科目条目）")
        for a in anchors:
            if a not in ids:
                errors.append(f"note_codes[{code}]: anchor {a!r} 不是已登记条目")

    for idx, item in enumerate(items):
        for c in item.get("note_code") or []:
            if c not in code_seen:
                errors.append(f"items[{item.get('id')}]: note_code {c!r} 未登记")

    card = registry["policy_card"]
    for fname, spec in (card.get("fields") or {}).items():
        if spec.get("unit_kind") not in vocab:
            errors.append(f"policy_card.fields.{fname}: unit_kind 不在 UNIT_VOCAB")
        if not (spec.get("note") or card.get("enum_ssot")):
            errors.append(f"policy_card.fields.{fname}: 需 note 或 enum_ssot")
    if not card.get("enum_ssot"):
        errors.append("policy_card: 缺 enum_ssot（21 族枚举真源指针必填）")

    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--registry", type=Path, default=REGISTRY)
    ap.add_argument("--metrics", type=Path, default=METRICS)
    ap.add_argument("--taxonomy", type=Path, default=TAXONOMY)
    args = ap.parse_args(argv)
    try:
        registry = yaml.safe_load(args.registry.read_text(encoding="utf-8"))
        metrics = json.loads(args.metrics.read_text(encoding="utf-8"))
        taxonomy = yaml.safe_load(args.taxonomy.read_text(encoding="utf-8"))
        errors = validate(registry, metrics, taxonomy)
    except (OSError, ValueError, KeyError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    n_items = len(registry.get("items") or [])
    if args.json:
        print(json.dumps({"ok": not errors, "errors": errors,
                          "items": n_items}, ensure_ascii=False))
    elif errors:
        for e in errors:
            print(f"FAIL: {e}", file=sys.stderr)
    else:
        print(f"OK: {args.registry} ({n_items} items)")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
