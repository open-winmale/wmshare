"""核心接口覆盖面的**静态**守护（不需要凭证、CI 每轮执行）。

`tests/test_live.py` 里同名的检查受 `WMSHARE_LIVE` 模块级 skip 门控，CI 永远
不执行——接口涨到 135 条却没人发现 live 冒烟漏了 5 条。这里只扫源码文本，
把它放进离线集合，新接口漏测会立刻红。
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from wmshare.api import FRIENDLY_INDEX

REPO = Path(__file__).resolve().parents[1]
LIVE = REPO / "tests" / "test_live.py"
VERBATIM_GROUPS = {
    ("statements", "balance"): '["balance", "income", "cashflow"]',
    ("statements", "income"): '["balance", "income", "cashflow"]',
    ("statements", "cashflow"): '["balance", "income", "cashflow"]',
}


def test_every_core_interface_has_a_live_call():
    """FRIENDLY_INDEX 的每个核心接口都必须在 live 冒烟里有调用点。"""
    src = LIVE.read_text(encoding="utf-8")
    missing: list[str] = []
    for _, ns, method, _, _ in FRIENDLY_INDEX:
        needle = VERBATIM_GROUPS.get((ns, method))
        if needle is not None:
            if needle not in src:
                missing.append(f"{ns}.{method}")
            continue
        # 直接调用 <client>.ns.method(...) 或以可调用对象传入；
        # 客户端变量名可多样（cli / hk / us）。
        if f".{ns}.{method}(" not in src and f".{ns}.{method}," not in src:
            missing.append(f"{ns}.{method}")
    assert not missing, f"live 冒烟未覆盖：{missing}（共 {len(FRIENDLY_INDEX)} 个核心接口）"


def test_live_file_is_not_the_only_coverage_guard():
    """本文件与 test_live.py 各有一份检查；删掉本文件应是有意的评审决定。"""
    assert LIVE.is_file(), "test_live.py 不见了"
    assert "WMSHARE_LIVE" in LIVE.read_text(encoding="utf-8"), (
        "live 冒烟应仍受凭证门控；若已改为常跑请同步本说明")


# 2026-12-01 G6：离线静态锚点 ratchet。口径是「同一测试函数里既提到该接口、
# 又出现数值断言形态」——只验证断言文本存在，不证明 live 真值成立（live 受门控）。
# 禁止把任意 `assert 1 > 0` 刷进每个测试伪造 100%。
_ANCHOR_BASELINE = frozenset({
    "blocktrade.by_date", "blocktrade.by_symbol", "board.moneyflow",
    "board.moneyflow_last", "calendar.days", "calendar.is_open", "calendar.next",
    "cbond.bars", "cbond.terms", "cbond.counts", "cbond.history",
    "cbond.market", "cbond.holders", "cbond.latest_share",
    "dividend.decomp", "dividend.dps", "dividend.payout_ttm",
    "dividend.rating", "dividend.window_stats", "dividend.yield_ttm",
    "equity.buyback_snapshot", "equity.query_holdernum",
    "equity.query_holdernum_history", "equity.query_release_batches",
    "equity.query_release_holders", "forecast.yjkb", "forecast.yjyg",
    "futures.bars", "futures.get", "futures.receipts", "futures.settle",
    "futures.snapshot", "fx.bars", "fx.history", "fx.list", "fx.rate",
    "gold.bars", "gold.symbols", "holdertrade.by_date", "holdertrade.by_symbol",
    "limitlist.by_date", "limitlist.by_symbol",
    "index.trend", "index.universe_keys", "indicator.basic", "indicator.financials",
    "indicator.get", "indicator.metrics", "intl.issue_info", "intl.query_ccass",
    "intl.query_org_rating", "intl.query_profit_forecast",
    "intl.query_profit_forecast_detail", "intl.query_sellshort",
    "intl.query_shareholders", "intl.query_filings", "intl.query_filings_recent",
    "intl.filing_forms", "intl.filing_doc", "intl.holdings13f_roster",
    "intl.holdings13f_holdings",
    "intl.holdings13f_holders", "kline.bars", "kline.last", "kline.live",
    "kline.min_bars", "kline.snapshot", "macro.asof", "macro.avc_monthly",
    "macro.bond_curve", "macro.calendar", "macro.chinaiol_monthly",
    "macro.cpca_top", "macro.nev_monthly", "macro.nev_weekly",
    "macro.phone_share", "macro.query", "macro.reserves", "macro.reserves_asof",
    "macro.reserves_history", "macro.sampling_of", "macro.spots",
    "margin.market_summary", "margin.universe",
    "board.limit_pool", "board.limit_pool_by_symbol", "board.market_breadth",
    "board.highlow",
    "cbond.price_steps",
    "moneyflow.bars", "moneyflow.board", "moneyflow.hsgt",
    "moneyflow.live", "moneyflow.market", "moneyflow.snapshot",
    "notice.list", "notice.read_text", "screener.index_breadth_bins",
    "screener.index_breadth_summary", "screener.index_top_movers", "screener.query",
    # segments.business/products（4.25.0）与 region/income（4.29.0）已移除
    # （重叠收缩，COMPATIBILITY §3.5）
    "segments.coverage", "stocks.industries",
    "stocks.industry_members", "stocks.lifecycle", "stocks.limit_price",
    "stocks.limit_price_history", "stocks.limit_prices", "stocks.list",
    "stocks.name_history", "stocks.suspend_history", "toplist.by_date",
    "toplist.by_symbol", "toplist.seats_by_date", "toplist.seats_by_symbol",
    "us_macro.points", "us_macro.search",
    "us_macro.series_meta", "us_macro.topics", "valuation.daily_basic_coverage",
    "valuation.hist_stats",
})
_ANCHOR_RE = re.compile(
    r"_is_num\(|pytest\.approx|\babs\(|[<>]=?\s*[-+]?[0-9]|==\s*[-+]?[0-9]"
    r"|[-+]?[0-9.]+(e[+-]?[0-9]+)?\s*[<>]=?")


def _numeric_anchor_interfaces():
    src = LIVE.read_text(encoding="utf-8")
    tree = ast.parse(src)
    found = set()
    for node in tree.body:
        if not (isinstance(node, ast.FunctionDef) and node.name.startswith("test_")):
            continue
        seg = ast.get_source_segment(src, node) or ""
        if not _ANCHOR_RE.search(seg):
            continue
        for _, ns, method, _, _ in FRIENDLY_INDEX:
            needle = f".{ns}.{method}"
            if f"{needle}(" in seg or f"{needle}," in seg:
                found.add(f"{ns}.{method}")
    return found


def test_numeric_anchor_assertions_only_grow():
    """数值断言形态的覆盖面只许增长；这是文本代理，不是 live 真值证明。"""
    found = _numeric_anchor_interfaces()
    lost = _ANCHOR_BASELINE - found
    assert not lost, f"原有数值断言形态消失：{sorted(lost)}"


def test_us_macro_paging_contract():
    """美宏观分页契约（静态守护，不需要凭证）。

    2026-11-23 review 实测：`store.query` 单次内核硬顶 10000 行（DGS10 共 16927、
    DFF 共 26440），而客户端跨段拼接把 17k 行展平需 144M EC（append 深拷贝 O(n²)，
    比按窗口分两段取贵 128 倍）。约束落在源码与目录两处，任何一处回退都要红。
    """
    src = REPO.parent / "script" / "sys" / "fred" / "init.xs"
    if not src.is_file():
        pytest.skip("兄弟仓 ../script 不存在")
    text = src.read_text(encoding="utf-8")
    # ① 上限必须如实是 10000，不得再出现 20000 的 lim 钳位
    assert "if lim > 10000 {" in text, "points_asc 的 limit 上限应为 10000（store 单次硬顶）"
    assert "if lim > 20000 {" not in text, "旧的 20000 钳位会让调用方误以为能取 2 万行"
    # ② 不得再用逐行 append 组装点序列（O(n²)）
    assert "out = out.append({\n      \"id\"" not in text, \
        "点序列组装必须走 CONOF/CONFT 向量化，逐行 append 是 O(n²)（实测 129 倍差）"
    assert "CONOF(asc," in text, "应使用 CONOF 做反转 + 字段投影"
    # ③ 版本键探针必须显式声明 -samplingTs（与 fx/reserve 同范式）
    probe = re.search(r"probe :?= DEFAULT\(store\.query\(\"[^\"]+\", addr, 1,\s*\n?\s*(\{[^}]*\})",
                      text)
    assert probe is not None, "找不到 points_asc 的版本键探针"
    assert "-samplingTs" in probe.group(1), \
        "版本键探针须显式 order=-samplingTs：默认序不是合同，改默认会让键永不换新"
    # ④ 非法日期预校验必须在 DATE() 之前
    assert "fred.iso_date(sd) == false" in text, "begin 须先经 iso_date 校验再传 DATE()"
    assert "fred.iso_date(ed) == false" in text, "end 须先经 iso_date 校验再传 DATE()"


# 2026-12-03 反橡皮图章守卫：历史 9 个测试函数 15 处纯类型 + None 兜底断言已全部升级清零！
# 新接口与旧测试一律禁止再写入此类伪测试（新增即红）。
_RUBBER_STAMP_LIVE_DEBT: dict[str, int] = {}


def _is_is_none(expr: ast.AST) -> bool:
    return (
        isinstance(expr, ast.Compare)
        and len(expr.ops) == 1
        and isinstance(expr.ops[0], ast.Is)
        and len(expr.comparators) == 1
        and isinstance(expr.comparators[0], ast.Constant)
        and expr.comparators[0].value is None
    )


def _is_type_check_call(expr: ast.AST) -> bool:
    return (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Name)
        and expr.func.id in ("isinstance", "hasattr")
    )


def _is_rubber_stamp_assert(stmt: ast.AST) -> bool:
    """判定是否为纯类型 + None 兜底的橡皮图章断言（不含任何值/键/行数检查）。"""
    if not isinstance(stmt, ast.Assert):
        return False
    test = stmt.test
    if not (isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or)):
        return False
    has_none = any(_is_is_none(v) for v in test.values)
    has_type = any(_is_type_check_call(v) for v in test.values)
    all_pure = all(_is_is_none(v) or _is_type_check_call(v) for v in test.values)
    return has_none and has_type and all_pure


def _scan_rubber_stamp_live_asserts(src: str) -> dict[str, int]:
    tree = ast.parse(src)
    counts: dict[str, int] = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            n = sum(1 for sub in ast.walk(node) if _is_rubber_stamp_assert(sub))
            if n:
                counts[node.name] = n
    return counts


def test_no_new_rubber_stamp_live_assertions():
    """禁止在 tests/test_live.py 中新增纯类型 + None 兜底的橡皮图章断言。"""
    current = _scan_rubber_stamp_live_asserts(LIVE.read_text(encoding="utf-8"))
    added = {k: v for k, v in current.items() if v > _RUBBER_STAMP_LIVE_DEBT.get(k, 0)}
    reduced = {k: v for k, v in _RUBBER_STAMP_LIVE_DEBT.items() if current.get(k, 0) < v}
    assert not added, (
        f"tests/test_live.py 新增橡皮图章纯类型断言（请改为非空/主键唯一/数值合理性语义断言）：{added}"
    )
    assert not reduced, (
        f"历史橡皮图章债务已减少，请同步收紧 _RUBBER_STAMP_LIVE_DEBT：{reduced}"
    )


def test_rubber_stamp_detector_catches_pseudo_assert_and_allows_semantic_checks():
    sample = (
        "def test_bad():\n"
        "    assert r is None or hasattr(r, 'columns') or isinstance(r, list)\n"
        "def test_good():\n"
        "    assert len(r) > 0 and r['close'].iloc[-1] > 0\n"
        "    assert r is None or len(r) > 0\n"
    )
    assert _scan_rubber_stamp_live_asserts(sample) == {"test_bad": 1}


# 2026-12-03 组合面 Live 覆盖静态守护：全部 23 个 COMPOSITE_METHODS 已 100% 补齐 Live 用例！
# 4.36.0：cbond.report 已补 live 用例（test_cbond_report_live）→ 债务清零。
# 此后任何组合面缺 live 调用点即红（含新收编的组合面）。
_MISSING_COMPOSITE_LIVE_DEBT: frozenset[str] = frozenset()


def test_composite_interfaces_live_coverage_ratchet():
    """新增组合接口必须在 tests/test_live.py 中有调用点（存量 5 项只许减不许增）。"""
    from wmshare.api import COMPOSITE_METHODS

    src = LIVE.read_text(encoding="utf-8")
    missing: set[str] = set()
    for ns, methods in COMPOSITE_METHODS.items():
        for method in methods:
            needle = VERBATIM_GROUPS.get((ns, method))
            if needle is not None:
                if needle not in src:
                    missing.add(f"{ns}.{method}")
                continue
            if ns == "etf" and f'"{method}"' in src and "etf" in src:
                continue
            if f".{ns}.{method}(" not in src and f".{ns}.{method}," not in src:
                missing.add(f"{ns}.{method}")
    assert missing == _MISSING_COMPOSITE_LIVE_DEBT, (
        f"组合面 Live 覆盖与棘轮不符（新增漏测 {sorted(missing - _MISSING_COMPOSITE_LIVE_DEBT)} / "
        f"已补齐 {sorted(_MISSING_COMPOSITE_LIVE_DEBT - missing)}）"
    )

