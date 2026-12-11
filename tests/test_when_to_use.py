"""函数级 when_to_use / boundary 管线（M 批，2026-12-04）。

三件事用测试锁死：
1. schema 允许两键（未登记则 validate_catalog 会拒，这里直接对 schema 断言）
2. 已填接口在两消费方（fields.json / api_pack.json）都能读回，且与该接口 yaml 一致
3. 未填接口不产空数组/空串噪音（只在有值时落键）
"""
from __future__ import annotations

import json
from pathlib import Path

import wmshare

REPO = Path(__file__).resolve().parents[1]
FILLED = {
    "kline.snapshot", "kline.query_bars", "kline.query_at_anchor",
    "moneyflow.query_bars", "notice.query_find",
    "bonus.snapshot", "indices.trend", "indices.valuation", "cbond.kline_window",
    # M-2（2026-12-04）：生产 Top 剩余高用量接口（kline.query_last_live 21.1 万/30 天）
    "kline.query_last_live", "kline.query_last_live_many",
    "kline.query_min1_live", "kline.query_min_bars", "kline.query_min1_live_meta",
    "equity.query_institution_detail", "estimates.query_forecast",
    "notice.query_by_symbol", "cbond.call_hits",
    # 4.16.0（2026-12-04）：盘口异动收编批
    "board.highlow",
    # 4.16.2（2026-12-05）：接口收尾批——moneyflow 有效口径/标量 + income 单票拆解/全量榜
    # （moneyflow.query_valid 已于 4.31.0 移除，退出本集合）
    "moneyflow.snapshot_net_mf",
    "income.decomp_one", "income.rating_all",
}


def _schema() -> dict:
    return json.loads(
        (REPO / "src/wmshare/_catalog/schema/domain.schema.json").read_text(encoding="utf-8"))


def test_schema_declares_both_fields():
    fn_props = _schema()["$defs"]["function"]["properties"]
    assert "when_to_use" in fn_props, "schema 必须声明 when_to_use（否则 validate_catalog 拒）"
    assert fn_props["when_to_use"]["type"] == "array"
    assert fn_props["when_to_use"]["minItems"] == 1
    assert "boundary" in fn_props, "schema 必须声明 boundary"
    assert fn_props["boundary"]["type"] == "string"


def test_catalog_exposes_fields_on_filled_interfaces():
    cat = wmshare.load()
    for name in FILLED:
        meta = cat.function(name) or {}
        assert meta.get("when_to_use"), f"{name} 应带 when_to_use"
        assert 3 <= len(meta["when_to_use"]) <= 8, f"{name} 问法数量应在 3-8 条"
        assert meta.get("boundary"), f"{name} 应带 boundary"


def test_fields_json_carries_filled_only():
    data = json.loads((REPO / "docs/fields.json").read_text(encoding="utf-8"))
    got = {}
    for domain in data["domains"]:
        for fn in domain.get("functions") or []:
            if "when_to_use" in fn or "boundary" in fn:
                got[fn["name"]] = fn
    # 文档规范批（2026-12-05）起 when_to_use/boundary 推广为全量料源（260
    # docs_visible 全覆盖=236 核心 + 24 组合，validate_doc_spec 硬门禁）——本测试退守两条不变式：
    # M 批首批集合必须仍在（防回退），且全量形状合法。
    assert FILLED <= set(got), f"fields.json 缺 M 批首批：{FILLED - set(got)}"
    for name, fn in got.items():
        assert isinstance(fn["when_to_use"], list) and fn["when_to_use"], name
        assert isinstance(fn["boundary"], str) and fn["boundary"], name


# api_pack 的 key 是门面方法名（FRIENDLY_INDEX 口径），与目录函数名不同名——
# 例：目录 kline.query_bars ↔ 门面 kline.bars；此处按门面名断言。
FILLED_FACADE = {
    "kline.snapshot", "kline.bars", "kline.at_anchor",
    "moneyflow.bars", "notice.find",
    "dividend.snapshot", "index.trend", "index.valuation", "cbond.kline_window",
    # M-2：8 个有门面的接口（kline.query_min1_live_meta 不在 FRIENDLY_INDEX，
    # 只进 fields.json，不进 api_pack）
    "kline.live", "kline.batch_live", "kline.min1", "kline.min_bars",
    "equity.query_institution_detail", "estimates.query_forecast",
    "notice.list", "cbond.call_hits",
    "board.highlow",
    # 4.16.2（2026-12-05）：接口收尾批
    # （moneyflow.valid 已于 4.31.0 移除，退出本集合）
    "moneyflow.net_mf",
    "dividend.rating_all", "dividend.decomp_one",
}

# 同一底层目录函数的第二个门面（FRIENDLY_INDEX 双行）会随目录 when_to_use
# 一起进 api_pack：cbond.bars ↔ cbond.kline_window（moneyflow.last 已于
# 4.25.0 重叠收缩移除，不再有双行）。
PACK_ALSO = {"cbond.bars"}


def test_api_pack_carries_filled_only():
    """文档规范批（2026-12-05）起升级为全量不变式：docs_visible 接口全部带
    when_to_use/boundary（新增接口缺料源由 validate_doc_spec 拦，此处双保险）。
    M 批的精确集合断言退守为 FILLED_FACADE ⊆ got（首批防回退）。"""
    data = json.loads((REPO / "docs/api_pack.json").read_text(encoding="utf-8"))
    got = set()
    visible = set()
    for ns in data["namespaces"]:
        for entry in ns.get("interfaces") or []:
            if not entry.get("docs_visible"):
                continue
            visible.add(entry["key"])
            if entry.get("when_to_use"):
                got.add(entry["key"])
                assert entry.get("boundary"), f"{entry['key']} 有问法却无 boundary"
    assert got == visible, (
        f"api_pack 覆盖漂移：多 {got - visible} / 缺 {visible - got}")
    assert FILLED_FACADE <= got, f"M 批首批缺：{FILLED_FACADE - got}"


def test_api_md_renders_scenario_blocks():
    text = (REPO / "docs/API.md").read_text(encoding="utf-8")
    # API.md 只渲染 FRIENDLY_INDEX 里的接口；kline.query_min1_live_meta 无门面
    # （只进 fields.json），故以 FILLED_FACADE 为基数而非 FILLED。
    assert text.count("**适用场景**") >= len(FILLED_FACADE)
    assert text.count("**边界**：") >= len(FILLED_FACADE)


def test_llms_has_both_via_inlined_api_md():
    """llms-full 内联 API.md 全文 → 两字段随 API.md 一起进入（含问法列表）。

    原本计划「问法不进 llms-full」以省预算；实测 llms-full 是内联 API.md 的，
    无法只摘 boundary——好在实测增量仅 3.4KB（501,598→505,033 B，预算 520,000），
    完全在余量内，故两字段一并进入（对 Agent 更有用）。此测试锁死该事实与预算。
    """
    text = (REPO / "llms-full.txt").read_text(encoding="utf-8")
    assert "**边界**：" in text, "llms-full 应带 boundary（经 API.md 内联）"
    assert "算某票的近 20 日均线" in text, "llms-full 经 API.md 内联带问法"
    size = len(text.encode("utf-8"))
    import importlib.util as _iu
    spec = _iu.spec_from_file_location("gl", REPO / "tools/gen_llms.py")
    mod = _iu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert size <= mod.FULL_SIZE_BUDGET, f"llms-full {size} 超预算 {mod.FULL_SIZE_BUDGET}"


def test_when_to_use_recallable_by_search():
    """目录树消费闭环（2026-12-08）：每条已填 when_to_use 的函数，其首条原文
    问法必须能被 cat.search 召回自身——场景锚不许是「写完不进检索的死数据」。

    语料在域 yaml 随包急切加载（零新管道）；检索 OR 语义下，原文整句/其词根
    均应命中自身。
    """
    from wmshare.catalog import is_internal_name

    cat = wmshare.load()
    checked = 0
    misses: list[str] = []
    for name, fn in cat._functions.items():
        # 可检索面 = 搜索自身的排除口径（internal helper + 内部命名空间 rptdom
        # 不参与检索；rptdom 的对外面是 statements.* 组合接口，语料在 DOC_SPEC）
        if fn.get("internal") or is_internal_name(name):
            continue
        wtu = fn.get("when_to_use") or []
        if not wtu:
            continue
        checked += 1
        question = str(wtu[0]).strip()
        rows = cat.search(question, kind="function", limit=50)
        if name not in {r["name"] for r in rows}:
            misses.append(f"{name} :: {question!r}")
    assert checked > 100, f"语料覆盖异常：仅 {checked} 条可检"
    assert not misses, f"场景锚检索不可达（{len(misses)} 条）：{misses[:10]}"
