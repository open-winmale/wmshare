"""离线实拍样本 7 维数据质量门禁（零网络，CI 每次执行）。

数据源：`docs/api_pack_samples.json` + `docs/fields.json`（与 G6 字段对账
`tests/test_field_contract_reconciliation.py` 互补，把值正确性与宽表污染检查
从手工脚本固化为 CI 棘轮）：

  1. 全空壳行拦截（反 `intl.query_sellshort` 6/6 全 null/空串类事故）
  2. 超级宽表恒空列污染拦截（列数 >= 8 且 >50% 列全空，禁新增超级并集 fmt_maps）
  3. 实拍运行时值类型 vs `fields.json` 声明 `type` 一致（反 `fiscal_year: string` 实返 `int`）
  4. 序列族（`ASC_CONTRACT_NS`）日期列非降序契约
  5. 数值字段不越目录 `ranges` 守护界
  6. `percent` 字段符合小数语义 `[-1, 30]`
  7. 组合面信封 `ok` 不得为 `False`

原则：所有存量债务用精确棘轮集合登记——新增违规立即红，已销账未删冗余条目亦红。
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SAMPLES = json.loads((REPO / "docs" / "api_pack_samples.json").read_text(encoding="utf-8"))
FIELDS = json.loads((REPO / "docs" / "fields.json").read_text(encoding="utf-8"))

from wmshare.api import FRIENDLY_INDEX  # noqa: E402
from wmshare.contract import ROW_TABLE_KEYS  # noqa: E402

ASC_CONTRACT_NS = frozenset({
    "kline", "moneyflow", "valuation", "index", "macro",
    "margin", "cbond", "indicator",
    # board（2026-12-04 逐接口审计补）：market_breadth 序列升序；moneyflow_last/
    # limit_pool 单日档行日期恒等，天然满足非降序
    "board",
    # 4.24.0：分部多期序列（period 升序，行按 end_date 收口）
    "segments",
})
DATE_KEY_RE = re.compile(r"^(date|trade_date|trading_day|day|time|end_date)$", re.I)
DATE_VALUE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")

# 2026-12-03 第一战清债后基线（只许减不许增；修复后必须从集合中移除对应条目）。
# 1) 全空壳行：2026-12-03 已通过重拍 intl.query_sellshort 清零！
EMPTY_SHELL_DEBT: frozenset[str] = frozenset()

# 2) 超级并集宽表（>=8 列且 >50% 列在全部样本行恒空）：2026-12-03 全部 8 项已通过窄 Schema 专属 normalizer 清零！
WIDE_SPARSE_DEBT: frozenset[str] = frozenset()

# 3) 运行时值类型与 YAML 声明 type 漂移：2026-12-03 修复 fiscal_year→int 后已清零！
TYPE_MISMATCH_DEBT: frozenset[tuple[str, str]] = frozenset()

# 4) 组合面/文本读取信封 ok=False 的存量样本：2026-12-03 补齐 notice.read_text 与 pdf_doc.read_text 活靶后已清零！
ENVELOPE_FAIL_DEBT: frozenset[str] = frozenset()


def _friendly_to_catalog() -> dict[str, str]:
    """样本 key（friendly 面）→ fields.json 函数 key（catalog 面）。

    此前 122/294 样本因 `kline.bars` vs `kline.query_bars`、`dividend.rating`
    vs `income.rating_rows` 这类双命名而静默跳过类型/ranges 对拍。
    """
    out: dict[str, str] = {}
    for _cat, ns, method, _cn, underlying in FRIENDLY_INDEX:
        m = re.fullmatch(r"([a-z][a-z0-9_]*\.[A-Za-z0-9_]+)(?:\[.*\])?", underlying or "")
        if m:
            out[f"{ns}.{method}"] = m.group(1)
    return out


FN_KEY_MAP = _friendly_to_catalog()


def _contract_for(key: str, contracts: dict[str, Any]) -> Any:
    return contracts.get(FN_KEY_MAP.get(key, key), contracts.get(key))


def _field_contracts() -> tuple[dict[str, dict[str, list[float]]], dict[str, dict[str, str]]]:
    ranges_by_fn: dict[str, dict[str, list[float]]] = {}
    types_by_fn: dict[str, dict[str, str]] = {}

    def _walk(fn_name: str, fields: list[dict[str, Any]] | None) -> None:
        for f in fields or []:
            rng = f.get("range")
            if isinstance(rng, list) and len(rng) == 2:
                ranges_by_fn.setdefault(fn_name, {})[f["name"]] = rng
            if f.get("type"):
                types_by_fn.setdefault(fn_name, {})[f["name"]] = str(f["type"])
            _walk(fn_name, f.get("fields") or [])

    for domain in FIELDS.get("domains") or []:
        for fn in domain.get("functions") or []:
            _walk(fn["name"], fn.get("fields") or [])
    return ranges_by_fn, types_by_fn


def _extract_rows(result: Any) -> list[dict[str, Any]] | None:
    if isinstance(result, list) and result and all(isinstance(r, dict) for r in result):
        return result
    if not isinstance(result, dict):
        return None
    if (
        isinstance(result.get("data"), list)
        and result["data"]
        and all(isinstance(r, dict) for r in result["data"])
    ):
        return result["data"]

    def _find(node: Any) -> list[dict[str, Any]] | None:
        if not isinstance(node, dict):
            return None
        for key in ROW_TABLE_KEYS:
            value = node.get(key)
            if isinstance(value, list) and value \
                    and all(isinstance(r, dict) for r in value):
                return value
            if isinstance(value, dict):
                found = _find(value)
                if found is not None:
                    return found
        return None

    return _find(result)


def _is_empty_cell(val: Any) -> bool:
    return val in (None, "", [], {})


def _matches_declared_type(val: Any, decl: str) -> bool:
    if val is None:
        return True
    if decl == "string":
        return isinstance(val, str)
    if decl in ("int", "int64", "integer"):
        if isinstance(val, bool):
            return False
        # pandas DataFrame 含空值的整数列会被提升为 float64（如 15.0），允许精确整值浮点；
        # 字符串（如 '54'/'1972'）或小数（1.5）一律判漂移。
        if isinstance(val, int):
            return True
        return isinstance(val, float) and val.is_integer()
    if decl in ("float", "float64", "number"):
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if decl in ("bool", "boolean"):
        return isinstance(val, bool)
    if decl == "array":
        return isinstance(val, list)
    if decl == "object":
        return isinstance(val, dict)
    return True


def _find_date_column(rows: list[dict[str, Any]]) -> str | None:
    for key in rows[0]:
        if DATE_KEY_RE.match(str(key)):
            hits = sum(1 for r in rows if DATE_VALUE_RE.match(str(r.get(key, ""))))
            if hits >= max(1, len(rows) // 2):
                return str(key)
    return None


def _sample_items() -> list[tuple[str, Any]]:
    return [(s["key"], s["result"]) for s in SAMPLES.get("samples") or [] if "result" in s]


def test_no_new_empty_shell_rows():
    """非空行表样本中严禁出现全 null/空串的空壳行（存量债走精确棘轮）。"""
    found: set[str] = set()
    for key, res in _sample_items():
        rows = _extract_rows(res)
        if not rows:
            continue
        if any(not r or all(_is_empty_cell(v) for v in r.values()) for r in rows):
            found.add(key)
    assert found == EMPTY_SHELL_DEBT, (
        f"全空壳行样本与棘轮基线不符（新增 {sorted(found - EMPTY_SHELL_DEBT)} / "
        f"已清 {sorted(EMPTY_SHELL_DEBT - found)}）"
    )


def test_no_new_wide_sparse_mega_union_tables():
    """严禁新增超级并集宽表（>=8 列且超过一半列在所有样本行恒空）。"""
    found: set[str] = set()
    for key, res in _sample_items():
        rows = _extract_rows(res)
        if not rows:
            continue
        all_cols = set().union(*(r.keys() for r in rows))
        if len(all_cols) < 8:
            continue
        empty_cols = [c for c in all_cols if all(_is_empty_cell(r.get(c)) for r in rows)]
        if len(empty_cols) / len(all_cols) > 0.5:
            found.add(key)
    assert found == WIDE_SPARSE_DEBT, (
        f"宽表恒空污染样本与棘轮基线不符（新增 {sorted(found - WIDE_SPARSE_DEBT)} / "
        f"已清 {sorted(WIDE_SPARSE_DEBT - found)}）"
    )


def test_sample_contract_join_coverage_does_not_regress():
    """样本 key 必须能经 friendly→catalog 映射进入类型/ranges 对拍（只增不减）。"""
    ranges_by_fn, types_by_fn = _field_contracts()
    items = _sample_items()
    mapped = sum(
        1 for key, _res in items
        if _contract_for(key, ranges_by_fn) or _contract_for(key, types_by_fn)
    )
    assert len(FN_KEY_MAP) >= 250, f"friendly→catalog 映射缩水：{len(FN_KEY_MAP)}"
    assert mapped >= 200, f"样本契约对拍覆盖缩水：{mapped}"


def test_sample_runtime_types_match_declared_field_types():
    """实拍样本非空值类型必须与 fields.json 声明的 type 一致（存量债走精确棘轮）。"""
    _, types_by_fn = _field_contracts()
    found: set[tuple[str, str]] = set()
    details: dict[tuple[str, str], str] = {}
    for key, res in _sample_items():
        rows = _extract_rows(res)
        tmap = _contract_for(key, types_by_fn)
        if not rows or not tmap:
            continue
        for fname, decl in tmap.items():
            for row in rows:
                val = row.get(fname)
                if val is not None and not _matches_declared_type(val, decl):
                    found.add((key, fname))
                    details[(key, fname)] = f"declared={decl}, actual={type(val).__name__}({val!r})"
                    break
    assert found == TYPE_MISMATCH_DEBT, (
        f"字段类型漂移与棘轮基线不符："
        f"新增 {[(k, details[k]) for k in sorted(found - TYPE_MISMATCH_DEBT)]} / "
        f"已清 {sorted(TYPE_MISMATCH_DEBT - found)}"
    )


def test_time_series_samples_are_date_ascending():
    """序列族实拍样本的日期列必须严格非降序（契约：旧→新）。"""
    violations: list[str] = []
    for key, res in _sample_items():
        ns = key.split(".", 1)[0]
        if ns not in ASC_CONTRACT_NS:
            continue
        rows = _extract_rows(res)
        if not rows or len(rows) < 2:
            continue
        dcol = _find_date_column(rows)
        if not dcol:
            continue
        dates: list[dt.date] = []
        for row in rows:
            try:
                dates.append(dt.date.fromisoformat(str(row.get(dcol))[:10]))
            except (ValueError, TypeError):
                continue
        if len(dates) >= 2 and any(a > b for a, b in zip(dates, dates[1:], strict=False)):
            violations.append(f"{key}({dcol})")
    assert not violations, f"序列族样本日期非升序：{violations}"


def test_sample_numeric_values_within_declared_ranges():
    """实拍样本数值不得越过 fields.json 声明的 ranges 守护界。"""
    ranges_by_fn, _ = _field_contracts()
    violations: list[str] = []
    for key, res in _sample_items():
        rows = _extract_rows(res)
        rmap = _contract_for(key, ranges_by_fn)
        if not rows or not rmap:
            continue
        for fname, (lo, hi) in rmap.items():
            for row in rows:
                val = row.get(fname)
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    if not (lo <= val <= hi):
                        violations.append(f"{key}.{fname}={val} not in [{lo}, {hi}]")
                        break
    assert not violations, f"样本数值越过目录 ranges 守护界：{violations}"


def test_sample_percent_fields_follow_decimal_contract():
    """实拍样本的 percent 列必须符合小数口径 [-1, 30]（防百分数漏换算）。"""
    violations: list[str] = []
    for key, res in _sample_items():
        rows = _extract_rows(res)
        if not rows or "percent" not in rows[0]:
            continue
        for row in rows:
            val = row.get("percent")
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                if not (-1 <= val <= 30):
                    violations.append(f"{key}.percent={val}")
                    break
    assert not violations, f"percent 字段疑似未换算小数：{violations}"


def test_composite_envelope_samples_are_ok():
    """组合面/信封实拍样本的 ok 不得为 False（存量债走精确棘轮）。"""
    found = {
        key for key, res in _sample_items()
        if isinstance(res, dict) and res.get("ok") is False
    }
    assert found == ENVELOPE_FAIL_DEBT, (
        f"信封 ok=False 样本与棘轮基线不符（新增 {sorted(found - ENVELOPE_FAIL_DEBT)} / "
        f"已清 {sorted(ENVELOPE_FAIL_DEBT - found)}）"
    )


def test_type_matcher_rejects_mismatched_primitives_and_bool_as_int():
    assert _matches_declared_type(None, "string") is True
    assert _matches_declared_type("2026", "string") is True
    assert _matches_declared_type(2026, "string") is False
    assert _matches_declared_type(2026, "integer") is True
    assert _matches_declared_type(True, "integer") is False
    assert _matches_declared_type(1.5, "number") is True
    assert _matches_declared_type(False, "number") is False
    assert _matches_declared_type(True, "boolean") is True
    assert _matches_declared_type([1], "array") is True
    assert _matches_declared_type({"a": 1}, "object") is True

