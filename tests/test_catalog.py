"""数据目录装载/查询测试（不联网）。"""
import wmshare
from wmshare.catalog import load


def test_load_and_stats():
    cat = load()
    s = cat.stats()
    assert s["domains"] == 41, s  # +fund.bank（银行资产质量，12-22）；+fund.holdings（逐基金持仓，4.43.0）；+commodity.spot（商品现期表，4.41.0）；+disc.holdings（4.40.0）；+market.limitlist（4.30.0）
    assert s["functions"] == 494, s  # +1 valuation.ev_bridge（4.61.0 批4 段三）；12-24 ts-140 仓单日报 +2（wsr/wsr_dates）；12-22 银行四面 +4；8.3 收编 intl.filing_doc +1；4.43.0 +5（fund 三面+survey 明细两面）；4.41.0 +4；4.40.0 +3；4.37.0 +2；4.35.0 +2
    assert s["raw"] == 383 and s["computed"] == 111, s  # +1 valuation.ev_bridge computed（4.61.0 批4 段三）；12-24 ts-140 仓单日报 +2 raw（wsr/wsr_dates）；12-22 银行四面 +4 raw；8.3 收编 intl.filing_doc raw +1；4.43.0 +5 raw（fund 三面+survey 明细两面）；4.40.0 +3 raw（holdings 三面）；4.37.0 +2 raw；4.35.0 +2 raw；4.34.0 +1 raw；4.31.0 -1 raw  # 4.26.2 +2 raw（席位）；4.25.0 收缩 -3；4.18.0 +coverage（raw）；+公司投资/合同 6 读面 + 6 fmt；+industry 五面全 computed；+segments.history
    assert s["metric_catalog_total"] == 3109, s  # 3072：12-29 批4 段二 EV 股权桥 +6（$LEASE_LIAB/$RESTRICTED_CASH/$DILUTED_SHARES/$NET_DEBT/$EV_MARKET/$TARGET）；3066：12-28 收割器点目录排除修复后重烤
    assert s["upstream_rev"], "inventory 应锚定 upstream rev"


def test_macro_domain_contract():
    """v1.11.0 宏观域：11 函数全 L0、params 精修齐、预加载。"""
    cat = load()
    dom = cat.domain("market.macro")
    assert dom["kind"] == "raw" and dom["category"] == "reference"
    assert len(dom["functions"]) == 18  # +2 intel_list/intel_series（4.35.0）+3 reserve（2026-11-23）+2 calendar/fmt_calendar（2026-12-04）
    fn = cat.function("macro.query")
    assert [p["name"] for p in fn["params"]] == ["code", "n"]
    assert fn["params"][1]["default"] == 6  # 与 MacroApi.query / MCP 三层对齐（2026-12-03）
    assert "macro" in cat.inventory["preloaded_libs"]


def test_fut_metric_market_scope():
    """$FUT_* 共享路径指标码必须带 markets=["cn"]（用错市场客户端必 500）。"""
    cat = load()
    row = cat.metric("$FUT_CLOSE")
    assert row is not None and row.get("markets") == ["cn"], row
    fut = [m for m in cat.metrics["metrics"] if m["code"].startswith("$FUT")]
    assert len(fut) == 27
    assert all(m.get("markets") == ["cn"] for m in fut)


def test_function_contract():
    fn = load().function("kline.query_bars")
    assert fn["domain"] == "market.kline"
    assert [p["name"] for p in fn["params"]] == ["sym", "limit"]
    limit = fn["params"][1]
    assert limit["type"] == "int" and limit["default"] == 120
    assert fn["returns_shape"], "query_bars 应有字段级 returns_shape"
    fields = {f["name"] for f in fn["returns_shape"]["items"]["fields"]}
    assert {"date", "open", "close", "volume", "percent"} <= fields
    assert fn["inventory_example"].startswith("kline.query_bars(")


def test_raw_vs_computed_distinction():
    cat = load()
    # 原始：披露/直采
    assert cat.function("kline.query_bars")["kind"] == "raw"
    assert cat.function("bonus.query_list")["kind"] == "raw"
    assert cat.function("forecast.yjyg_rows")["kind"] == "raw"
    # 自产：计算派生
    assert cat.function("bonus.snapshot_yield_ttm")["kind"] == "computed"
    assert cat.function("kline.index_breadth_summary")["kind"] == "computed"
    # 域缺省：指标域=computed，报表域=raw
    assert cat.domain("fund.indicators")["kind"] == "computed"
    assert cat.domain("fund.statements")["kind"] == "raw"


def test_normalized_function_shapes_follow_fmt_maps():
    """公告/分红规范化后，目录里的 returns_shape 也必须是扁平字段。"""
    cat = load()
    notice = cat.function("notice.query_by_symbol")
    assert notice["normalize_with"] == "notice.fmt_maps"
    notice_fields = {f["name"] for f in notice["returns_shape"]["items"]["fields"]}
    assert {"date", "announce_date", "code", "title", "url"} <= notice_fields

    bonus = cat.function("bonus.query_list")
    assert bonus["normalize_with"] == "bonus.fmt_maps"
    bonus_fields = {f["name"] for f in bonus["returns_shape"]["items"]["fields"]}
    assert {"sas", "announce", "ex_date", "ex_div", "pay", "dps", "total"} <= bonus_fields


def test_namespaces_and_metrics():
    cat = load()
    assert {"kline", "moneyflow", "notice", "filings", "pdf_doc", "forecast",
            "bonus", "rptdom", "segments", "equity", "margin", "estimates",
            "cbond", "workout", "indices", "intl", "stocks", "macro",
            "valuation",
            "calendar", "buyback", "toplist", "futures",
            "income", "fx", "reserve", "fred", "board", "blocktrade",
            "holdertrade", "limitlist", "option",
            "gold",
            "text",
            "bank",
            "metric",
            "sw",
            "financing",
            "survey",
            "holdings",
            "fund",
            "spot"} == cat.namespaces()  # +spot（4.41.0 商品现期表）；+holdings（4.40.0）；+survey（4.38.0）
    m = cat.metric("$PE_TTM_LAST")
    assert m and m["cn"]
    assert cat.metric("$NOT_EXIST") is None


def test_scope_and_categories():
    cat = load()
    cats = {d["category"] for d in cat.domains.values()}
    assert cats == {"market", "fundamentals", "disclosure", "reference"}
    # 财报提取类域不发布
    assert "fin.report" not in cat.domains
    # 股本股东（v1.5 起具备函数面；requires 指向 sys/equity 预载链）
    assert cat.domain("corp.equity")["stores"] == ["biz.equity", "ref.info"]
    assert cat.domain("corp.equity")["requires"]["path"] == "sys/equity/init.xs"
    assert len(cat.domain("corp.equity")["functions"]) == 73  # +高管/员工/股东多期 + 公司投资/合同 6 面 + 6 fmt internal（2026-12-07）


def test_curated_metric_groups_exist():
    cat = load()
    dom = cat.domain("fund.indicators")
    groups = {g["id"] for g in dom["metric_groups"]}
    assert {"valuation", "profitability", "growth", "dividend", "revenue_mix"} <= groups
    for g in dom["metric_groups"]:
        assert g["caliber"], f"指标组 {g['id']} 缺公式口径"
        assert g["depends_on"], f"指标组 {g['id']} 缺依赖域"


def test_package_version():
    assert wmshare.__version__


def test_version_single_source_of_truth():
    """__version__ 必须与 pyproject.toml 一致——双源漂移曾导致 1.9.0 的 wheel
    里 import 出来是 1.8.1（bump pyproject 时漏改 __init__，发布前才发现）。

    2026-11 起 pyproject 改用 ``dynamic = ["version"]``（setuptools 从
    ``wmshare.__version__`` 读取），此时无字面量版本、天然单源；两种形态都要覆盖。
    """
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
    if m is None:
        assert re.search(r'^dynamic\s*=\s*\[[^\]]*"version"[^\]]*\]', text, re.M), \
            "pyproject.toml 既无 version 字面量，也未声明 dynamic version"
        assert re.search(
            r'\[tool\.setuptools\.dynamic\][^\[]*?version\s*=\s*\{\s*attr\s*=\s*'
            r'"wmshare\.__version__"\s*\}', text), \
            "dynamic version 必须指向 wmshare.__version__（否则版本仍可能漂移）"
        return
    assert wmshare.__version__ == m.group(1), (
        f"版本双源漂移：__init__={wmshare.__version__} vs pyproject={m.group(1)}")


def test_catalog_shipped_inside_package():
    """独立性合同：目录数据必须随包分发（pip 安装后离线可用，不依赖仓库/内部工程）。"""
    from pathlib import Path

    import wmshare.catalog as catmod
    pkg_root = Path(catmod.__file__).resolve().parent
    cdir = catmod.catalog_dir()
    assert cdir == pkg_root / "_catalog"
    assert (cdir / "schema" / "domain.schema.json").is_file()
    assert len(list((cdir / "domains").glob("*.yaml"))) == 41  # +fund.bank（12-22）；+fund.holdings（4.43.0）；+commodity.spot（4.41.0）；+disc.holdings（4.40.0）
    for g in ("inventory.json", "metrics.json"):
        assert (cdir / "generated" / g).is_file()
    # 财报科目注册表：StatementsAdapter 运行时读它，不在包内则装包用户必崩
    # （2026-12-04 发现 package-data 漏登记，此前 CI 无断言覆盖）
    assert (cdir / "statements_fields.yaml").is_file(), \
        "_catalog/statements_fields.yaml 必须随包分发（StatementsAdapter 依赖）"


# ---------------------------------------------------------------- 检索语义（2026-12-08 目录树消费闭环批）
def test_search_multiword_coverage_first():
    """多词 OR：全词命中排在单词命中前；场景语料词可召回（matched=scenario）。"""
    cat = load()
    rows = cat.search("股息率 历史", limit=10)
    names = [r["name"] for r in rows]
    assert "bonus.snapshot" in names and "indices.trend" in names
    full = [i for i, r in enumerate(rows) if len(r["terms_hit"]) == 2]
    partial = [i for i, r in enumerate(rows) if len(r["terms_hit"]) == 1]
    assert full, "应存在双词命中"
    if partial:
        assert min(full) < max(partial), "全词命中必须排在单词命中前"
    assert any(rows[i]["matched"] == "scenario" for i in full)


def test_search_exact_name_rank0():
    """单词精确名 rank 0 优先（名同按字母序），不被 cn/场景命中挤坑。"""
    cat = load()
    rows = cat.search("query_bars", limit=5)
    assert rows, "query_bars 应有命中"
    assert rows[0]["matched"] == "name" and rows[0]["name"].endswith(".query_bars")


def test_search_scenario_recall():
    """场景/边界语料进入检索：强赎 → cbond 强赎计数族。"""
    cat = load()
    names = [r["name"] for r in cat.search("强赎", limit=5)]
    assert "cbond.call_hits" in names or "cbond.counts" in names


def test_search_empty_and_kind_and_new_columns():
    """空 query 零命中；kind=function 只出函数；新列 matched/terms_hit 恒在。"""
    cat = load()
    assert cat.search("", limit=5) == []
    fns = cat.search("分红", kind="function", limit=3)
    assert fns and all(r["kind"] == "function" for r in fns)
    assert all("matched" in r and "terms_hit" in r for r in fns)


def test_function_params_projected_from_inventory():
    """R6b：inventory 真源的 params 进 cat.function 合并视图（此前丢弃）。"""
    cat = load()
    fn = cat.function("equity.query_holder10")
    assert fn.get("params"), "L1 条目应回落 inventory.params"
    assert fn["params"][0]["name"] == "sym"
    # YAML 全量条目自身 params 优先（不被 inventory 覆盖）
    full = [n for n, f in cat._functions.items() if f.get("params") and n != "equity.query_holder10"]
    assert full, "存在自带 params 的全量条目"


def test_metric_merges_taxonomy_units_and_anchor():
    """R6a/c：cat.metric 四源合并（基础+精选组+taxonomy sidecar+units 台账）+ 锚点。"""
    cat = load()
    g = cat.metric("$GDP")
    assert g["scope"] == "macro" and g["unit_kind"] == "money"
    assert g["anchor"] == "report_period"  # quarterly → 财报腿锚
    c = cat.metric("$CLOSE_LAST")
    assert c["anchor"] == "trade_date"     # snapshot → 交易日锚
    roc = cat.metric("$ROC_TTM")
    assert roc["native_unit"] == "percent" and roc["base_unit"] == "ratio"
    assert "176%" in (roc.get("note") or "")
    # 精选组 meta 与 taxonomy 并存；未知码 None 不炸
    assert cat.metric("$PCT_PE_TTM_10Y_LAST")["unit_kind"] == "percentile"
    assert cat.metric("$NO_SUCH_CODE_X") is None


def test_metric_anchor_semantics_coverage():
    """R6c 锚点推导覆盖主流 period 值；判不出的诚实省略。"""
    cat = load()
    seen = {}
    for code in ("$CLOSE_LAST", "$GDP", "$ROE_TTM_LAST", "$INDEX_AMOUNT_DAY"):
        m = cat.metric(code)
        if m:
            seen.setdefault(m.get("anchor"), 0)
            seen[m["anchor"]] += 1
    assert seen.get("trade_date", 0) >= 1 and seen.get("report_period", 0) >= 1
