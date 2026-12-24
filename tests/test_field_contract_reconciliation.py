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

COMPARABLE_MIN = 66
# 2026-12-01 G6 批：22 面债务 22→3，同日批 I 将 cbond.board/latest_quotes 以
# fmt_quote 全键合同（75/100 键=实拍样本逐一命中）清账——账本 3→1。generate_api_pack_samples 新增 --reshoot 定向
# 重拍后， intl×5（row_kind）/margin.market_summary（loan_balance_amt/total_balance）
# 经新鲜样本自证消账；其余 12 面（moneyflow/margin×2/board.moneyflow_last/blocktrade/
# filings 改名/forecast/equity×8）按「上游 fmt 显式投影 + 实拍」补齐 yaml shape；
# stock 域快照族等 42 面因意外扩面首拍入账（--reshoot 无 --only 时未拍键全拍，已修
# 语义）。剩 3 项留账均有归因：cbond.board/latest_quotes=上游注解子集 vs fmt_quote
# 全键（~76/100 键完全体归后续专批）；holdertrade.by_symbol=after_* 缺失/NaN 键缺失
# + 比率>100% 按缺失的 nil-drop 数据窗工件（平台注解声明 optional，合同保留）。
EXACT_BASELINE = frozenset({
    "blocktrade.by_date", "blocktrade.by_symbol", "board.concept_members",
    "board.moneyflow", "board.moneyflow_last", "calendar.days", "calendar.next",
    "equity.query_buyback_plan", "equity.query_concert", "equity.query_executives",
    "equity.query_hgt", "equity.query_holder10", "equity.query_holdernum_history",
    "equity.query_institution_detail", "equity.query_institution_summary",
    "equity.query_pledge_industry", "equity.query_pledge_market",
    "equity.query_pledge_org", "equity.query_pledge_summary",
    "equity.query_related_trade", "equity.query_reorg", "equity.query_violation",
    "estimates.query_forecast", "estimates.query_forecast_detail",
    "estimates.query_rating", "estimates.query_reports",
    "filings.list", "forecast.disclosure_history",
    "forecast.yjkb", "forecast.yjyg", "futures.receipts", "fx.bars", "fx.history",
    "fx.list", "gold.symbols", "holdertrade.by_date", "intl.query_ccass",
    "intl.query_filings", "intl.query_filings_recent",
    "intl.query_org_rating", "intl.query_profit_forecast",
    "intl.query_profit_forecast_detail", "intl.query_sellshort",
    "intl.query_shareholders", "kline.bars", "macro.reserves",
    "margin.market_summary", "margin.query", "margin.universe", "moneyflow.bars",
    "moneyflow.board", "notice.by_category", "notice.find", "notice.on_date",
    "notice.recent", "option.bars", "pdf_doc.search", "screener.index_top_movers",
    # segments.business（4.25.0）/ segments.income（4.29.0）已移除
    # （重叠收缩，COMPATIBILITY §3.5）
    "stocks.industry_members",
    "stocks.lifecycle", "stocks.limit_prices", "stocks.name_history",
    "toplist.by_date", "us_macro.search", "us_macro.topics",
    "cbond.board", "cbond.latest_quotes",
})
KNOWN_MISMATCH = frozenset({
    # 2026-12-24：holdertrade.by_symbol 重拍样本后销账（宽窗有数据，声明↔运行时全等）
    # （moneyflow.valid 于 2026-12-05 销账后，又于 4.31.0 重叠收缩移除，不再在册）
})
# equity.query_guarantee/query_litigation 已于 2026-12-03 销账：corp.equity.yaml
# shape 按 script equity.fmt_guarantee/fmt_litigation 实际输出键集（11/12 键）
# 补齐声明，字段集对账恢复 EXACT（无需 POLYMORPHIC/白名单豁免）。
# 跨市场多态遗留接口（单市场样本只能命中一个分支；两市场各自窄 Schema 见独立函数
# intl.query_hk_sellshort / intl.query_us_short_interest）。2026-12-03 拆除 38 列宽表后，
# HK 样本只返回 7 列港股字段，美股 3 列分支字段在 HK 样本中合法不出现。
POLYMORPHIC_BRANCH_FIELDS: dict[str, frozenset[str]] = {
    "intl.query_sellshort": frozenset({"settle_date", "short_selling_shares", "cover_days"}),
    # 4.49.0 申报行稀疏列：ec_enqueued/PDF_* 仅部分行携带（PDF 层约 9.6% 行、
    # ec_enqueued 仅财报提取入队行）。query_filings 样本窗口恰好命中故无需登记；
    # recent 默认 7 日窗样本可能整窗不命中——登记为分支字段（幻影≠漏列，
    # 先例 equity.query_raise_projects.recovery_period）。
    # 2026-12-24 补登记 dn_enqueued（分红核查入队时间）：与 ec_enqueued 同族
    # 稀疏列，script 侧 sys/intl/filings.xs 零产出、样本恒不出现（存量声明债）。
    "intl.query_filings_recent": frozenset({"dn_enqueued", "ec_enqueued", "PDF_OSS_URL",
                                            "PDF_KIND", "PDF_UPLOADED_AT"}),
    # 专业版批次 2（4.21.0）行级披露差异字段：仅部分行出现（2026-12-08 实拍样本
    # 均不含——委托理财 quota 额度行无逐笔列、重大合同年度统计仅部分年度分拆
    # 境内境外、募投项目仅部分披露回收期、合同逐笔列随合同类型变化），幻影≠漏列。
    "equity.query_raise_projects": frozenset({"recovery_period"}),
    "equity.query_wealth_mgmt": frozenset({"income", "trustee"}),
    "equity.query_contract_stats": frozenset({"domestic_amount", "domestic_count"}),
    "equity.query_contracts": frozenset({"abolished", "amount", "counterparty",
                                         "counterparty_rel", "ratio_to_revenue",
                                         "signatory_rel"}),
    # 4.23.0 经营评述：CN/HK 两族分支形状——CN 行=content/char_count（+
    # extract_partial 仅截断提取时出现），HK 行=business_review/future_expect；
    # 单一样本只能覆盖一族的键子集（幻影≠漏列，2026-12-08）。
    "text.biz_review": frozenset({"business_review", "future_expect",
                                  "extract_partial"}),
    # 4.31.0 科目字典：行构造为稀疏投影（api/__init__.py statements.fields
    # `{k: r.get(k) for k in keep if r.get(k) is not None}`）——note_code/tree_code
    # 仅登记了附注/树码的科目行才携带（幻影≠漏列，2026-12-17）。
    "statements.fields": frozenset({"note_code", "tree_code"}),
    # pdf_doc.search 稀疏运维列（2026-12-24）：archive_policy/raw_backfill_* 等
    # 只在已进入归档/回补流程的行携带，普通已 ready 行无这些键——单一样本
    # 只能覆盖一类行（幻影≠漏列，同 intl.query_filings_recent 先例）。
    "pdf_doc.search": frozenset({"archive_policy", "clean_state", "meta_registered_at",
                                 "pdf_state", "priority", "raw_backfill_adapter",
                                 "raw_backfill_state"}),
    # kline.trades_today 回落分支字段（2026-12-24）：kind 只在逐笔回落源路径
    # 出现（B/S 方向原文），主快照源路径无此键——单一样本只能覆盖一路。
    "kline.trades_today": frozenset({"kind"}),
}
# 守护声明里有 range 且 shape 未声明 optional 的字段按「必填」审计（阈值 0%）。
# optional: true 的字段契约允许 None、运行时 units.walk() 对缺失值也不校验——
# 「有 range=必填」的旧启发式比契约更严，曾误伤 15 个 optional 字段（含 couponIr
# 5/6 非空两处），现已按 shape 声明豁免；REQUIRED_FIELD_WHITELIST 随之清空销账。
# 2026-12-04：cbond.history premiumRatio 补 units/ranges 守护时同步把 shape
# 改 optional: true——当日未 seal 行（K 线腿补齐行）该字段合法为 null，
# 「有 range=必填」审计按 shape optional 自动豁免，白名单保持销账。
REQUIRED_FIELD_WHITELIST = {
    # sw.valuation pe_dppr（扣非市盈率）稀疏列：亏损/缺扣非数据的行业行缺值
    # （live 实测 42/50 行有值；罐头样本部分行 null）——量级界仍对有值行守护
    "sw.valuation": ["pe_dppr"],
}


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
        declared = declared - POLYMORPHIC_BRANCH_FIELDS.get(item["key"], frozenset())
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


# ---- statements 组合面样本级交叉（哨兵级，非全量覆盖）----
# 组合面（cli.statements.*）的返回字段不进 fields.json（rptdom 内部命名空间被
# build_fields_json 排除），全量键集覆盖由 tests/test_statement_fields.py 的
# CN/HK/US 冻结键集棘轮承担。本测试只保证：api_pack 样本重拍后若出现新键，
# 注册表未登记即红（样本受 SAMPLE_ROW_CAP=6 截断，故只覆盖样本内 6 键/面）。
_STATEMENT_SCOPES = {"statements.balance": "bs", "statements.income": "is",
                     "statements.cashflow": "cf", "statements.indicators": "kf"}


def test_statements_sample_keys_claimed_by_registry():
    import yaml

    reg = yaml.safe_load((REPO / "src/wmshare/_catalog/statements_fields.yaml")
                         .read_text(encoding="utf-8"))
    claimed: dict[str, set[str]] = {}
    for it in reg["items"]:
        for field in ("composite", "composite_hk", "composite_us"):
            v = it.get(field)
            for c in ([v] if isinstance(v, str) else (v or [])):
                claimed.setdefault(it["statement"], set()).add(c)
    checked = 0
    for ns in PACK.get("namespaces", []):
        for item in (*ns.get("interfaces", []), *ns.get("composites", [])):
            scope = _STATEMENT_SCOPES.get(item.get("key"))
            if not scope:
                continue
            result = (item.get("sample") or {}).get("result")
            if not isinstance(result, list):
                continue
            keys = {r.get("k") for r in result
                    if isinstance(r, dict) and r.get("k")}
            missing = sorted(keys - claimed.get(scope, set()))
            assert not missing, (
                f"{item['key']} 样本键未在注册表登记（先补 statements_fields.yaml）: "
                f"{missing}")
            checked += 1
    assert checked >= 4, f"statements 样本应覆盖 4 面，实测 {checked}"
