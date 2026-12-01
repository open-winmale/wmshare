"""G6 数据质量闭环：离线可跑的字段双向对账 + 必填零缺失 ratchet。

样本来自 docs/api_pack.json 内嵌的 173 份实拍（2026-11-30）。只有「行结果是
list[dict] 且接口声明了 returns.fields」的 46 个接口能定义行字段集；其余样本
是标量/MAP/文本/空表，不伪造对账结论。已知 22 个不匹配接口登记为债务，
只许减少不许增加；任一新增幻影字段/漏列字段立即红。
"""
from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PACK = json.loads((REPO / "docs/api_pack.json").read_text(encoding="utf-8"))
FIELDS = json.loads((REPO / "docs/fields.json").read_text(encoding="utf-8"))

COMPARABLE_MIN = 46
EXACT_BASELINE = frozenset({
    "calendar.days", "calendar.next", "equity.query_hgt", "equity.query_holder10",
    "equity.query_institution_detail", "equity.query_institution_summary",
    "equity.query_pledge_market", "equity.query_reorg", "estimates.query_forecast",
    "estimates.query_forecast_detail", "estimates.query_rating", "forecast.yjkb",
    "forecast.yjyg", "holdertrade.by_date", "kline.bars", "moneyflow.board",
    "notice.by_category", "notice.find", "notice.on_date", "notice.recent",
    "screener.index_top_movers", "segments.business", "segments.income",
    "toplist.by_date",
})
KNOWN_MISMATCH = frozenset({
    "cbond.board", "cbond.latest_quotes", "equity.query_buyback_plan",
    "equity.query_concert", "equity.query_executives",
    "equity.query_pledge_industry", "equity.query_pledge_org",
    "equity.query_pledge_summary", "equity.query_related_trade",
    "equity.query_violation", "filings.list", "forecast.disclosure_history",
    "holdertrade.by_symbol", "intl.query_ccass", "intl.query_org_rating",
    "intl.query_profit_forecast", "intl.query_sellshort", "intl.query_shareholders",
    "margin.market_summary", "margin.query", "margin.universe", "moneyflow.bars",
})
# 守护声明里有 range 且 shape 未声明 optional 的字段按「必填」审计（阈值 0%）。
# optional: true 的字段契约允许 None、运行时 units.walk() 对缺失值也不校验——
# 「有 range=必填」的旧启发式比契约更严，曾误伤 15 个 optional 字段（含 couponIr
# 5/6 非空两处），现已按 shape 声明豁免；REQUIRED_FIELD_WHITELIST 随之清空销账。
REQUIRED_FIELD_WHITELIST = {}


def _entries():
    for namespace in PACK.get("namespaces", []):
        yield from namespace.get("interfaces", [])
        yield from namespace.get("composites", [])


def _reconcilable():
    """可定义行字段集的接口：(key, 声明字段集, 运行时字段集)。"""
    out = []
    for item in _entries():
        result = (item.get("sample") or {}).get("result")
        if not (isinstance(result, list) and result
                and all(isinstance(row, dict) for row in result)):
            continue
        declared = {f["name"] for f in ((item.get("returns") or {}).get("fields") or [])}
        if not declared:
            continue
        runtime = set().union(*(set(row) for row in result))
        out.append((item["key"], declared, runtime))
    return out


def _range_contract():
    out = {}
    for domain in FIELDS.get("domains", []):
        for fn in domain.get("functions", []):
            # 只审计未声明 optional 的 range 字段：optional: true 是 shape 契约
            # 里的显式可空声明，运行时 units.walk() 对缺失值不校验，「有 range
            # =必填」的旧启发式比契约更严（曾误伤 15 个 optional 字段）。
            ranges = {f["name"]: f["range"] for f in fn.get("fields", [])
                      if isinstance(f.get("range"), list) and len(f["range"]) == 2
                      and not f.get("optional")}
            if ranges:
                out[fn["name"]] = ranges
    return out


def _range_violations():
    ranges_by_fn = _range_contract()
    out = set()
    for item in _entries():
        key = item["key"]
        if key not in ranges_by_fn:
            continue
        result = (item.get("sample") or {}).get("result")
        if not (isinstance(result, list) and result
                and all(isinstance(row, dict) for row in result)):
            continue
        n = len(result)
        for field in ranges_by_fn[key]:
            hits = sum(1 for row in result if row.get(field) is not None)
            if hits < n:
                out.add((key, field))
    return out


def test_reconciliation_coverage_only_grows():
    rows = _reconcilable()
    assert len(rows) >= COMPARABLE_MIN, f"可对账接口缩水：{len(rows)}"
    exact = {key for key, declared, runtime in rows if declared == runtime}
    assert EXACT_BASELINE <= exact, f"原已严格的接口回退：{sorted(EXACT_BASELINE - exact)}"


def test_no_new_phantom_fields():
    """声明有、运行时无 = 幻影字段；只允许减少已登记债务。"""
    current = {key for key, declared, runtime in _reconcilable() if declared - runtime}
    assert current <= KNOWN_MISMATCH, f"新增幻影字段接口：{sorted(current - KNOWN_MISMATCH)}"


def test_no_new_runtime_missing_fields():
    """运行时有、声明无 = 漏列字段；只允许减少已登记债务。"""
    current = {key for key, declared, runtime in _reconcilable() if runtime - declared}
    assert current <= KNOWN_MISMATCH, f"新增漏列字段接口：{sorted(current - KNOWN_MISMATCH)}"


def test_known_mismatch_debt_only_shrinks():
    current = {key for key, declared, runtime in _reconcilable()
               if declared != runtime}
    assert current == KNOWN_MISMATCH, (
        f"债务账本与实测不符（新增 {sorted(current - KNOWN_MISMATCH)} / "
        f"已清 {sorted(KNOWN_MISMATCH - current)}）；请显式更新基线")


def test_required_range_fields_zero_missing_except_whitelist():
    violations = _range_violations()
    allowed = {(key, field) for key, fields in REQUIRED_FIELD_WHITELIST.items()
               for field in fields}
    extra = violations - allowed
    assert not extra, f"新增必填字段缺失（阈值 0%）：{sorted(extra)}"
    assert violations <= allowed, "白名单出现未使用的条目，应收紧声明"
