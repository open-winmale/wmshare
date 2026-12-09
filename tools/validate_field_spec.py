#!/usr/bin/env python3
"""字段契约硬门禁：返回字段的命名 / 单位 / 时点 / 容器形状（CI 硬失败）。

规范见 ``docs/FIELD_CONVENTIONS.md``。数据源：目录 yaml（经 ``wmshare.load()``
合并后的 ``returns_shape``），覆盖 docs_visible 的成页接口（变体并入宿主页）。

规则（FAIL）：
  R1 字段 cn 非空（递归含 rows[].xxx）
  R2 数值字段单位可判定：money/share/ratio 类字段必须在 cn、函数 field_units
     （展示单位）或 units（换算 token）中给出单位
  R3 数组容器字段必须有行字段（items.fields）；标量数组与标量元组数组除外
  R4 含行情字段的接口，boundary/notes 必须声明时点（实时/EOD/交易日/收盘/盘中/as_of）
  R5 命名黑名单：price/value/data/info/pos；裸 close（cn 不含「收盘」）、
     裸 pct/percent/turnover/mv/position 仅限 allowlist 存量
  R6 派生字段（position/range_position/quantile/percentile）必须有锚点字段
     （high/low/window_high/window_low）或在 boundary 说明公式

存量允许清单：``tools/field_spec_allowlist.json``（{``ns.method.field``: 原因}）。
清单只降不增：新增违规一律失败；清单条目消失不算错（提示可清理）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ALLOWLIST = REPO / "tools" / "field_spec_allowlist.json"

_sys_inv_index: dict[str, dict] | None = None


def _inv_shape(name: str) -> dict:
    """inventory 生成物的 returns_shape（shape_ref: inventory 接口的实际字段源）。

    shape_ref 接口（kline.query_bars/board.limit_pool/fx 族等 27 个）在目录里
    只留引用、加载后 returns_shape 无字段——此前整类接口绕过 R1–R6 校验。
    这里跟随引用到 extract_from_scripts 的生成物取真实字段。
    """
    global _sys_inv_index
    if _sys_inv_index is None:
        _sys_inv_index = {}
        inv_path = REPO / "src" / "wmshare" / "_catalog" / "generated" / "inventory.json"
        if inv_path.is_file():
            inv = json.loads(inv_path.read_text(encoding="utf-8"))

            def _walk(o: object) -> None:
                if isinstance(o, dict):
                    n = o.get("name")
                    if isinstance(n, str) and isinstance(o.get("returns_shape"), dict):
                        _sys_inv_index[n] = o["returns_shape"]
                    for v in o.values():
                        _walk(v)
                elif isinstance(o, list):
                    for v in o:
                        _walk(v)

            _walk(inv)
    return _sys_inv_index.get(name) or {}

sys.path.insert(0, str(REPO / "src"))
import wmshare  # noqa: E402
from wmshare.api import FRIENDLY_INDEX  # noqa: E402

# 门面 (ns, method) → 目录函数名（kline.bars ↔ kline.query_bars）
UNDERLYING = {(ns, method): u for _c, ns, method, _cn, u in FRIENDLY_INDEX}

NUMERIC = {"float", "float64", "int", "int64", "number", "double"}
MONEY_WORDS = ("amount", "amt", "mv", "value", "balance", "net", "buy", "sell",
               "income", "profit", "revenue", "cost", "cash", "asset", "liab",
               "bonus", "dividend", "money", "cap", "price", "close", "open", "high", "low")
SHARE_WORDS = ("volume", "vol", "share", "shares", "num", "qty", "seat", "strk", "streak")
RATIO_WORDS = ("rate", "ratio", "pct", "percent", "position", "quantile", "percentile")
UNIT_TOKENS = ("元", "亿元", "美元", "港元", "人民币", "本币", "披露币",
               "股", "手", "倍", "天", "日", "年", "月", "小数", "%", "百分",
               "点", "张", "份", "秒", "分钟", "个", "家", "条", "期", "次",
               "板", "户", "笔", "克", "千克", "吨", "人",
               "0–1", "0-1", "0~1")
BLACKLIST = {"price", "value", "data", "info", "pos"}
DEPRECATED_NAMES = {"close", "pct", "percent", "turnover", "mv", "position"}
DERIVED = {"position", "range_position", "quantile", "percentile"}
ANCHORS = {"high", "low", "window_high", "window_low"}
QUOTE_FIELDS = {"last_price", "close", "open", "high", "low", "pct_chg", "pct",
                "percent", "amount", "turnover_rate", "turnover", "volume", "mv",
                "total_mv", "float_mv"}
CONTAINER_NAMES = {"rows", "items", "bars", "series", "data", "list", "records",
                   "details", "members", "events", "points"}
# 「收盘」收紧为复合词：裸词会因子串命中「前收盘」造成假阳性
# （stocks.limit_prices 活例），不再把「前收盘」当 EOD 声明。
TIMEPOINT_WORDS = ("实时", "EOD", "交易日", "收盘后", "收盘价",
                   "收盘口径", "盘中", "as_of", "asof")


def _iter_fields(fields, prefix=""):
    """遍历目录 returns_shape 字段（yaml 口径：嵌套在 field.items.fields）。"""
    for f in fields or []:
        name = str(f.get("name") or "")
        yield f"{prefix}{name}", f
        kids = (f.get("items") or {}).get("fields") if isinstance(f.get("items"), dict) else None
        yield from _iter_fields(kids, f"{prefix}{name}[].")


def _has_unit(field: dict, name: str, units: dict,
              field_units: dict | None = None) -> bool:
    cn = str(field.get("cn") or "")
    if any(t in cn for t in UNIT_TOKENS):
        return True
    if "单位见" in cn or "单位随" in cn:
        return True  # 单位指向可判定来源（如 fred.series_meta.units / unit 字段）
    if any(w in cn for w in ("别名", "deprecated", "旧名")):
        return True  # 旧名别名沿用 canonical 字段的单位说明
    leaf = name.split(".")[-1]
    return leaf in (units or {}) or leaf in (field_units or {})


def _is_money_like(name: str) -> bool:
    n = name.lower()
    return any(w in n for w in MONEY_WORDS) and not any(w in n for w in RATIO_WORDS)


def _is_share_like(name: str) -> bool:
    n = name.lower()
    return any(w in n for w in SHARE_WORDS) and not any(w in n for w in RATIO_WORDS)


def _is_ratio_like(name: str) -> bool:
    n = name.lower()
    return any(w in n for w in RATIO_WORDS)


def _visible_functions(cat) -> list[dict]:
    """docs_visible 成页接口（与站点一致：FRIENDLY_INDEX 口径由 api_pack 提供）。"""
    pack_path = REPO / "docs" / "api_pack.json"
    if not pack_path.is_file():
        print("FAIL: docs/api_pack.json 缺失（先跑 gen_api_docs.py）")
        sys.exit(1)
    pack = json.loads(pack_path.read_text(encoding="utf-8"))
    out = []
    for ns in pack.get("namespaces") or []:
        for e in ns.get("interfaces") or []:
            if e.get("docs_visible"):
                out.append(e)
        for e in ns.get("composites") or []:
            if e.get("docs_visible"):
                out.append(e)
    return out


def _resolve_fields(cat, e: dict, underlying: str | None, fd: dict) -> list:
    """接口的行字段源：目录 returns_shape → 空（shape_ref: inventory）时跟随生成物。"""
    sh = (fd.get("returns_shape") or {})
    top = sh.get("items") if isinstance(sh.get("items"), dict) else sh
    fields = (top or {}).get("fields") or []
    if not fields and underlying:
        # shape_ref 接口（kline.query_bars/board.limit_pool/fx 族等）目录里只留
        # 引用，加载后无字段——此前整类绕过 R1–R6；underlying 带变体后缀
        # （如 kline.query_bars[_adj]），剥离后查 inventory。
        sh2 = _inv_shape(str(underlying).split("[")[0])
        top2 = sh2.get("items") if isinstance(sh2.get("items"), dict) else sh2
        fields = (top2 or {}).get("fields") or []
    if not fields and not underlying:
        # 4.26.0 组合面（无目录 underlying）：字段契约由 gen 落在 api_pack
        # entry["returns"]["fields"]（DOC_SPEC returns_shape 料源）——组合面
        # 由此进入锚点/字段门禁，与核心接口同合同。api_pack 行结构只带
        # desc（站点消费口径），此处递归归一为门禁用的 cn。
        def _with_cn(f: dict) -> dict:
            out = dict(f, cn=f.get("cn") or f.get("desc") or "")
            items = f.get("items")
            if isinstance(items, dict) and items.get("fields"):
                out["items"] = dict(items, fields=[_with_cn(k) for k in items["fields"]])
            return out
        fields = [_with_cn(f) for f in ((e.get("returns") or {}).get("fields") or [])]
    return fields


def main() -> int:
    cat = wmshare.load()
    entries = _visible_functions(cat)
    allow = json.loads(ALLOWLIST.read_text(encoding="utf-8")) if ALLOWLIST.is_file() else {}
    fails: list[str] = []
    warns: list[str] = []
    used_allow: set[str] = set()

    for e in entries:
        key = e["key"]
        underlying = UNDERLYING.get((e.get("ns"), e.get("method")))
        # 变体后缀（kline.query_bars[_adj]）不是目录函数名：剥离后再查，
        # 否则 units/boundary/field_units 全丢，整类字段被误判缺声明。
        lookup = str(underlying).split("[")[0] if underlying else underlying
        try:
            fd = cat.function(lookup) if lookup else {}
        except Exception:
            fd = {}
        fields = _resolve_fields(cat, e, underlying, fd)
        units = fd.get("units") or {}
        field_units = fd.get("field_units") or {}
        boundary = str((fd.get("boundary") or "")) or str(e.get("boundary") or "")
        notes = " ".join(str(x) for x in (fd.get("notes") or e.get("notes") or []))
        text = f"{boundary} {notes} {(e.get('returns') or {}).get('desc') or ''}"

        field_names = {p.split("[")[-1].split(".")[-1] for p, _ in _iter_fields(fields)}
        has_quote = bool(field_names & QUOTE_FIELDS)

        if has_quote and not any(w in text for w in TIMEPOINT_WORDS):
            _issue(fails, warns, allow, used_allow, key, "<interface>",
                   "R4 时点未声明（boundary/notes 无 实时/EOD/交易日/收盘/盘中/as_of）")

        for path, f in _iter_fields(fields):
            leaf = path.split("[")[-1].split(".")[-1]
            cn = str(f.get("cn") or "").strip()
            ftype = str(f.get("type") or "")
            # R1
            if not cn:
                _issue(fails, warns, allow, used_allow, key, path, "R1 字段说明（cn）为空")
            # R2
            if ftype in NUMERIC and not _has_unit(f, leaf, units, field_units):
                cat_kind = "money" if _is_money_like(leaf) else (
                    "share" if _is_share_like(leaf) else (
                        "ratio" if _is_ratio_like(leaf) else ""))
                if cat_kind:
                    _issue(fails, warns, allow, used_allow, key, path,
                           f"R2 {cat_kind} 类字段缺单位口径（cn 无单位词且 units 未声明）")
            # R3
            if ftype == "array":
                items = f.get("items") if isinstance(f.get("items"), dict) else {}
                nested = items.get("fields") or f.get("fields")
                # 标量数组豁免；items.type=array 是「标量元组数组」
                # （如 index.trend base/med 的 [[date, value], ...]），同样无行字段可声明。
                scalar_items = str(items.get("type") or "") in {"string", "float", "int", "bool",
                                                                 "float64", "int64", "number",
                                                                 "array"}
                if not nested and not scalar_items:
                    if leaf in CONTAINER_NAMES or items:
                        _issue(fails, warns, allow, used_allow, key, path,
                               "R3 数组容器缺行字段说明（items.fields）")
            # R5
            if leaf in BLACKLIST:
                _issue(fails, warns, allow, used_allow, key, path,
                       f"R5 禁用裸字段名 {leaf!r}（语义不明；见 FIELD_CONVENTIONS §1）")
            elif leaf in DEPRECATED_NAMES:
                if leaf == "close" and "收盘" in cn:
                    pass  # 确为收盘价的 close 合规
                elif any(w in cn for w in ("别名", "deprecated", "旧名")):
                    pass  # 显式登记的 deprecated 别名（COMPATIBILITY）合规
                else:
                    _issue(fails, warns, allow, used_allow, key, path,
                           f"R5 旧名 {leaf!r} 未标 deprecated 别名（新接口应使用 canonical 名）")

        # R6 派生字段锚点
        for path, _f in _iter_fields(fields):
            leaf = path.split("[")[-1].split(".")[-1]
            if leaf in DERIVED:
                if not (field_names & ANCHORS) and not any(
                        w in f"{boundary} {notes}" for w in ("分母", "区间", "除以", "公式", "÷")):
                    _issue(fails, warns, allow, used_allow, key, path,
                           "R6 派生比值缺锚点字段（high/low/window_high/window_low）或公式说明")

    stale = sorted(set(allow) - used_allow)
    print(f"docs_visible 接口 {len(entries)}：FAIL {len(fails)} / WARN {len(warns)} / "
          f"allowlist 命中 {len(used_allow)} / 可清理 {len(stale)}")
    for line in fails + warns:
        print("  " + line)
    if stale:
        print("  （allowlist 中以下条目已不再违规，可删除）")
        for s in stale[:20]:
            print("    - " + s)
    if fails:
        print("field spec INVALID")
        return 1
    print("field spec valid")
    return 0


def _issue(fails, warns, allow, used_allow, key, path, msg) -> None:
    full = f"{key}.{path}"
    reason = allow.get(full)
    if reason:
        used_allow.add(full)
        warns.append(f"ALLOW {full}: {msg}")
    else:
        fails.append(f"FAIL {full}: {msg}")


if __name__ == "__main__":
    sys.exit(main())
