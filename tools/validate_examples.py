#!/usr/bin/env python3
"""示例与样本一致性硬门禁（FIELD_CONVENTIONS §0 维度④；CI 硬失败）。

规范见 ``docs/FIELD_CONVENTIONS.md``。数据源：docs/api_pack.json（接口/参数/
returns 形状）+ docs/api_pack_samples.json（真实拍摄样本）。

规则（FAIL）：
  E1 docs_visible 接口缺 example
  E2 example 参数违规：无法解析 / 参数名未知 / 位置参数超参 /
     枚举参数取值不在 options（含旧名取值——sort="position" 类）
  E3 样本拍摄失败（error 挂在样本上）
  E4 样本形状漂移：拍摄时 shape_fp ≠ 当前声明形状指纹（字段改名/增删后
     旧样本还在展示旧键——board.highlow 站点 v1 样本事故形态）
  E5 legacy 样本：无 shape_fp（fp 上线前拍摄，待重拍升级）
  E6 样本陈旧：captured_at 距今 > STALE_DAYS
  E7 docs_visible 接口无样本
  E8 孤儿样本：样本 key 不在 api_pack 全量 key 集（接口已移除仍残留）

存量允许清单：``tools/examples_allowlist.json``（{key: 原因}）。清单只降不增：
新增违规一律失败；已合规条目提示可清理。
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
ALLOWLIST_PATH = REPO / "tools" / "examples_allowlist.json"
SAMPLES_PATH = REPO / "docs" / "api_pack_samples.json"
PACK_PATH = REPO / "docs" / "api_pack.json"
STALE_DAYS = 90

sys.path.insert(0, str(REPO / "tools"))
from generate_api_pack_samples import shape_fp  # noqa: E402


def _load_interfaces() -> tuple[list[dict], set[str]]:
    if not PACK_PATH.is_file():
        print("FAIL: docs/api_pack.json 缺失（先跑 gen_api_docs.py）")
        sys.exit(1)
    pack = json.loads(PACK_PATH.read_text(encoding="utf-8"))
    out = []
    pack_keys: set[str] = set()
    for ns in pack.get("namespaces") or []:
        for e in (*(ns.get("interfaces") or []), *(ns.get("composites") or [])):
            pack_keys.add(e["key"])  # 全量 key（含 docs_visible=False 的变体面）
            if e.get("docs_visible"):
                out.append(e)
    return out, pack_keys


_TOKEN_TRUE = re.compile(r"\btrue\b")
_TOKEN_FALSE = re.compile(r"\bfalse\b")
_TOKEN_NONE = re.compile(r"\bnull\b")


def _parse_example(example: str, key: str) -> tuple[dict | None, str]:
    """解析 example 的调用参数 → {"#pos": [位置值], name: kwargs值}。

    兼容 ``cli.ns.method(...)`` 与 ``ns.method(...)`` 两种前缀；XS 风格
    true/false/null 归一为 Python 字面量。ast.parse 整体调用后逐参数
    literal_eval（嵌套调用/复合字面量如实报不可解析）。返回 (kwargs, err)。
    """
    s = str(example or "").strip()
    m = re.match(r"^(?:cli\.)?[A-Za-z_][\w.]*\((.*)\)\s*$", s, re.S)
    if not m:
        return None, "无法解析（非 fn(...) 形态）"
    body = _TOKEN_NONE.sub("None", _TOKEN_FALSE.sub("False", _TOKEN_TRUE.sub("True", m.group(1))))
    if not body.strip():
        return {"#pos": []}, ""
    try:
        call = ast.parse(f"_f({body})").body[0].value
        pos = [ast.literal_eval(a) for a in call.args]
        kw = {k.arg: ast.literal_eval(k.value) for k in call.keywords}
    except (ValueError, SyntaxError):
        return None, "参数无法字面量化（嵌套调用/复合字面量）"
    kw["#pos"] = pos
    return kw, ""


def _check_example(e: dict) -> list[str]:
    """E2：example 参数名/枚举/个数静态校验。返回违规消息列表。"""
    example = str(e.get("example") or "").strip()
    if not example:
        return []
    kwargs, err = _parse_example(example, e["key"])
    if kwargs is None:
        return [f"E2 example 无法解析：{err}（example={example[:60]}）"]
    pos = kwargs.pop("#pos", [])
    params = e.get("params") or []
    pnames = [p.get("name") for p in params]
    msgs: list[str] = []
    if len(pos) > len(params):
        msgs.append(f"E2 位置参数 {len(pos)} 超过参数表 {len(params)}")
    for i, v in enumerate(pos):
        if i < len(params):
            kwargs[pnames[i]] = v
    by_name = {p.get("name"): p for p in params}
    for name, v in kwargs.items():
        if name not in by_name:
            msgs.append(f"E2 未知参数名 {name!r}")
            continue
        p = by_name[name]
        opts = p.get("options") or []
        if opts:
            allowed = {str(o.get("value")) for o in opts}
            if str(v) not in allowed:
                msgs.append(f"E2 参数 {name}={v!r} 不在枚举 {sorted(allowed)}（旧名取值？）")
    return msgs


def _required_names(fields: list[dict]) -> set[str]:
    return {str(f.get("name")) for f in fields or []
            if isinstance(f, dict) and f.get("name") and not f.get("optional")}


def _declared_names(fields: list[dict]) -> set[str]:
    return {str(f.get("name")) for f in fields or []
            if isinstance(f, dict) and f.get("name")}


def _object_shape_gaps(result: dict, fields: list[dict],
                       path: str = "") -> list[tuple[str, str]]:
    """E9 object 面双向对账的缺口清单（required 缺标 ``path*``，extra 原样）。

    递归嵌套 object 子层；声明 optional 键缺失不算缺（条件键语义）；array
    子层的行键归 G6，不在此查。

    **空壳跳过**（对齐 ``tests/test_metadata_claims.py:345`` 既有语义）：``{}``
    是「上游本就没有数据」的诚实样本，无断言信号；对它要求声明键齐全等于
    逼人降格声明或写 allowlist，那种债务是门禁自己制造的。非空但对账不上
    （如 ``{"ok": false}``）仍照常报——那是真漂移。
    """
    if not result:
        return []
    gaps: list[tuple[str, str]] = []
    dec = _declared_names(fields)
    dec_by_name = {str(f.get("name")): f for f in fields or []
                   if isinstance(f, dict) and f.get("name")}
    for nm, f in dec_by_name.items():
        if nm not in result and not f.get("optional"):
            gaps.append((path, nm + "*"))
    for k in result:
        if k not in dec:
            gaps.append((path, str(k)))
    for nm, f in dec_by_name.items():
        sub = f.get("fields")
        child = result.get(nm)
        if sub and isinstance(child, dict):
            gaps += _object_shape_gaps(child, sub, f"{path}{nm}.")
    return gaps


def _actual_matches_declared_shape(result: Any, fields: list[dict]) -> bool:
    """实拍结构是否已符合当前路径声明（信封修正后无需联网重拍）。

    shape_fp 定格的是拍摄时声明；只改“声明从 flat 修正为 envelope”时，
    旧 result 本来就是新结构。

    2026-12-26 批 A-1①语义修正：**双向对账**（G6「幻影字段」同一语义）——
    ① 声明必填 ⊆ 样本键（声明有/样本无 = A 类真漂移，不放行）；
    ② 样本键 ⊆ 声明全集（含 optional；样本有/声明无 = C 类幻影键，不放行——
       样本展示运行时键而声明没写，用户对着 JSON 猜字段，即 FIELD_CONVENTIONS
       反例③形态）。嵌套 object 子层同规则。动态键面（fields 不固定的财报
       科目族等）走 examples_allowlist 豁免登记，不在此放行。
    """
    if not isinstance(result, dict) or not fields:
        return False
    if not _required_names(fields) <= set(result):
        return False
    if not set(result) <= _declared_names(fields):
        return False
    for field in fields:
        if not isinstance(field, dict):
            continue
        sub = field.get("fields")
        if not sub:
            continue
        child = result.get(str(field.get("name") or ""))
        if isinstance(child, dict):
            if not _required_names(sub) <= set(child):
                return False
            if not set(child) <= _declared_names(sub):
                return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="全量逐条输出")
    ap.add_argument("--write-allowlist", action="store_true", help="冻结当前违规为 allowlist")
    args = ap.parse_args()

    ifaces, pack_keys = _load_interfaces()
    allow = json.loads(ALLOWLIST_PATH.read_text(encoding="utf-8")) if ALLOWLIST_PATH.is_file() else {}
    samples: dict[str, dict] = {}
    if SAMPLES_PATH.is_file():
        doc = json.loads(SAMPLES_PATH.read_text(encoding="utf-8"))
        samples = {s["key"]: s for s in doc.get("samples") or []}
    today = date.today()

    fails: list[str] = []
    warns: list[str] = []
    used_allow: set[str] = set()

    def _issue(key: str, msg: str) -> None:
        reason = allow.get(key)
        if reason:
            used_allow.add(key)
            warns.append(f"ALLOW {key}: {msg}")
        else:
            fails.append(f"FAIL {key}: {msg}")

    for e in ifaces:
        key = e["key"]
        # E1/E2 example
        if not str(e.get("example") or "").strip():
            _issue(f"{key}:example_missing", "E1 docs_visible 接口缺 example")
        else:
            for msg in _check_example(e):
                _issue(f"{key}:example", msg)
        # E3–E7 sample
        s = samples.get(key)
        if s is None:
            _issue(f"{key}:sample_missing", "E7 docs_visible 接口无拍摄样本")
            continue
        if "error" in s and "result" not in s:
            _issue(f"{key}:sample_error", f"E3 样本拍摄失败：{str(s.get('error'))[:80]}")
            continue
        fp = s.get("shape_fp")
        cur = shape_fp(e)
        if not fp:
            _issue(f"{key}:sample_legacy", "E5 legacy 样本无 shape_fp（待重拍升级）")
        elif fp != cur and not _actual_matches_declared_shape(
                s.get("result"), (e.get("returns") or {}).get("fields") or []):
            _issue(f"{key}:sample_drift", "E4 样本形状漂移（shape_fp ≠ 当前声明）→ --reshoot")
        ca = s.get("captured_at")
        if not ca:
            pass  # 无日期已并入 E5；不重复计
        else:
            try:
                age = (today - datetime.strptime(str(ca), "%Y-%m-%d").date()).days
                if age > STALE_DAYS:
                    _issue(f"{key}:sample_stale", f"E6 样本已 {age} 天未重拍（>{STALE_DAYS}）")
            except ValueError:
                _issue(f"{key}:sample_date", f"E6 captured_at 非法：{ca!r}")
        # E9 object 面双向对账（2026-12-26 批 A-1，常驻——E4 只查 fp 漂移面，
        # fp 未变的声明/样本错位此前无人拦）。dict 样本 × 声明 returns.fields：
        # ①声明 required ⊄ 样本键（声明幻影/空表样本）②样本键 ⊄ 声明全集
        # （运行时键未声明=用户对着 JSON 猜字段）；嵌套 object 子层同规则。
        # 行数组样本（result 为 list）归 G6 行面棘轮，此处不重复。
        r9 = s.get("result")
        f9 = (e.get("returns") or {}).get("fields") or []
        if isinstance(r9, dict) and f9:
            for pth, nm in _object_shape_gaps(r9, f9):
                kind = "声明必填缺失" if pth.endswith("*") else "样本键未声明"
                _issue(f"{key}:object_shape",
                       f"E9 object 面双向对账 {kind}：{pth}{nm}（声明或样本改齐；"
                       "空表样本等豁免走 allowlist）")

    # E8 孤儿样本：反方向核查（样本 → 接口已不存在）。E1–E7 只查
    # 「docs_visible 接口 → 样本」，§3.5 移除接口的残留样本此前无人拦
    # （重拍脚本现在加载时自动剪枝，此门禁兜底防旧文件回流）。
    for k in sorted(set(samples) - pack_keys):
        _issue(f"{k}:sample_orphan",
               "E8 孤儿样本：key 不在 api_pack（接口已移除）"
               "→ generate_api_pack_samples --prune 剪除")
    stale = sorted(set(allow) - used_allow)
    print(f"docs_visible 接口 {len(ifaces)}：FAIL {len(fails)} / ALLOW 命中 {len(used_allow)} / "
          f"样本 {len(samples)} / 可清理 {len(stale)}")
    if args.list or fails:
        for line in (fails + warns) if args.list else fails:
            print("  " + line)
    if stale:
        print("  （allowlist 中以下条目已不再违规，可删除）")
        for s2 in stale[:20]:
            print("    - " + s2)
    if args.write_allowlist:
        merged = {k: v for k, v in allow.items() if k in used_allow}
        for line in fails:
            k = line.split(" ", 2)[1].rstrip(":")
            merged[k] = "示例/样本存量冻结（清欠后删除；validate_examples）"
        ALLOWLIST_PATH.write_text(
            json.dumps(merged, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"已写入 {ALLOWLIST_PATH.relative_to(REPO)}（{len(merged)} 条）")
    if fails:
        print("examples INVALID")
        return 1
    print("examples valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
