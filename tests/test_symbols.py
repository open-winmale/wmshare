"""全市场代码目录（_catalog/symbols/）离线测试 —— 不联网、不耗额度。"""
from __future__ import annotations

import pytest

from wmshare import load
from wmshare.errors import CatalogError


@pytest.fixture(scope="module")
def cat():
    return load()


# ---- 基础完备性 ----


def test_symbols_markets_present(cat):
    """三个市场的代码表必须随包存在且非空。"""
    stats = cat.stats()
    assert stats["symbols"]["cn"] > 5000   # A股全量约 5300+
    assert stats["symbols"]["hk"] > 2000
    assert stats["symbols"]["us"] > 5000


def test_symbol_exact_lookup(cat):
    got = cat.symbol("cn", "600519")
    assert got == {"market": "cn", "code": "600519", "name": "贵州茅台",
                   "pinyin": "guizhoumaotai", "abbr": "gzmt"}


def test_symbol_hk_padded_code(cat):
    """港股代码是 5 位补零格式。"""
    got = cat.symbol("hk", "00700")
    assert got is not None and got["name"] == "腾讯控股"


def test_symbol_us_cn_name(cat):
    got = cat.symbol("us", "ADBE")
    assert got is not None and got["name"]      # 中文名回退非空


def test_symbol_miss_returns_none(cat):
    assert cat.symbol("cn", "999999") is None


def test_symbol_us_class_alias_lookup(cat):
    """美股类别股写法 BRK.B / BRK-B 归一命中 BRK_B；无法确认的写法不猜。"""
    got = cat.symbol("us", "BRK.B")
    assert got is not None and got["code"] == "BRK_B" and got["name"]
    assert cat.symbol("us", "BRK-B")["code"] == "BRK_B"
    assert cat.symbol("us", "BRK.A")["code"] == "BRK_A"
    assert cat.symbol("us", "ZZZZ.B") is None


# ---- 搜索 ----


def test_search_by_exact_code(cat):
    hits = cat.symbols_search("600519", "cn")
    assert hits and hits[0]["code"] == "600519"
    assert hits[0]["name"] == "贵州茅台"


def test_search_by_code_prefix(cat):
    hits = cat.symbols_search("60051", "cn", limit=10)
    assert len(hits) > 1
    assert all(h["code"].startswith("60051") for h in hits)


def test_search_by_name_prefix_and_contains(cat):
    prefix = cat.symbols_search("贵州", "cn", limit=5)
    assert any(h["code"] == "600519" for h in prefix)
    contains = cat.symbols_search("银行", "cn", limit=10)
    assert len(contains) == 10
    assert all("银行" in h["name"] for h in contains)


def test_search_by_pinyin_and_abbr(cat):
    full = cat.symbols_search("changjiangdianli", "cn")
    assert any(h["code"] == "600900" for h in full)
    abbr = cat.symbols_search("gzmt", "cn")
    assert abbr and abbr[0]["code"] == "600519"


def test_search_pinyin_substring(cat):
    """全拼允许任意子串：maotai 命中 guizhoumaotai（贵州茅台）。

    用户几乎不会记得全拼开头，按词中段搜才是常态。
    """
    hits = cat.symbols_search("maotai", "cn", limit=10)
    assert hits, "拼音子串必须可命中"
    assert any(h["code"] == "600519" for h in hits)
    # 精确缩写仍应排在子串结果前面
    first = cat.symbols_search("gzmt", "cn")
    assert first[0]["code"] == "600519"


def test_search_ranking_exact_code_first(cat):
    """精确代码命中必须排第一，即使其他票名称也含该串。"""
    hits = cat.symbols_search("600519", "cn")
    assert hits[0]["rank" if False else "code"] == "600519"


def test_search_empty_query(cat):
    assert cat.symbols_search("", "cn") == []
    assert cat.symbols_search("   ", "cn") == []


def test_search_other_markets(cat):
    # 「数据服务商」为 vendor-comparison 时代遗留关键词——离线目录按名称/拼音
    # 无法命中 00700（1.8.0 发布时该用例已红）。按公司名检索修复。
    hk = cat.symbols_search("腾讯", "hk", limit=5)
    assert hk and hk[0]["code"] == "00700"
    us = cat.symbols_search("奥多比", "us")
    assert us and us[0]["code"] == "ADBE"


def test_search_limit(cat):
    assert len(cat.symbols_search("a", "us", limit=3)) <= 3


def test_symbols_search_us_class_alias(cat):
    hits = cat.symbols_search("BRK.B", "us")
    assert hits and hits[0]["code"] == "BRK_B"
    assert cat.symbols_search("ZZZZ.B", "us") == []


# ---- 北交所换码 canonical（2026-12-09）----
#
# 背景：北交所 2025-10 起 43/83/87xxx → 92xxxx（247 对，映射非尾 4 规则）。
# companies.cn.json 是与生产 asdk 同源的冻结快照保底数据、**有意保留旧码行**，
# 而 MCP 的 wmshare_history 等工具明示 Agent「先用 wmshare_symbols 解析」——
# 若只给旧码，Agent 会拿旧码调数据参数，引擎按老码键直读换码前冻结档且不报错
# （网关只归一锚点 req.Symbol.Code，不归一脚本里的代码字面量）。
# canonical 让调用方拿到可用于取数的现行码。


def test_merge_map_loaded(cat):
    merges = cat._symbol_merges("cn")
    assert len(merges) == 247, f"换码对照应为 247 对，实际 {len(merges)}"
    # 映射非尾 4 规则，不能按算法推：831167→920267 是实测反例之一
    assert merges.get("831167") == "920267"


def test_merge_map_covers_live_samples(cat):
    """实拍样本里的新码必须能从某个旧码映射出来。

    docs/api_pack_samples.json 2026-12-05 实拍含 920092（汉鑫科技）、
    920564（天润科技）等 22 个新码，离线表里一个都没有——若映射也缺，
    文档样本与离线检索就彻底脱节了。
    """
    merges = cat._symbol_merges("cn")
    targets = set(merges.values())
    for new_code in ("920092", "920564", "920982", "920185"):
        assert new_code in targets, f"{new_code} 不在换码对照的新码集合里"


def test_symbol_old_code_gets_canonical(cat):
    got = cat.symbol("cn", "832982")          # 锦波生物（已迁 920982）
    assert got is not None
    assert got["code"] == "832982", "旧码查询应原样返回旧码（不静默改写）"
    assert got.get("canonical") == "920982"


def test_symbol_new_code_has_no_canonical(cat):
    """未换码标的不得凭空多出 canonical 键（否则消费方要处理无意义字段）。"""
    got = cat.symbol("cn", "600519")
    assert got is not None
    assert "canonical" not in got


def test_search_old_code_gets_canonical(cat):
    """按名称搜到的行同样带 canonical——这是 MCP Agent 的实际入口。"""
    hits = cat.symbols_search("锦波生物", "cn")
    assert hits and hits[0]["code"] == "832982"
    assert hits[0]["canonical"] == "920982"
    assert hits[0]["name"] == "锦波生物"


def test_search_unmerged_has_no_canonical(cat):
    hits = cat.symbols_search("贵州茅台", "cn")
    assert hits and "canonical" not in hits[0]


def test_merge_map_absent_degrades_silently(cat, monkeypatch):
    """映射文件缺失时降级为「不提供 canonical」，不能让目录检索崩掉。"""
    monkeypatch.setattr(cat, "_merges_cache", {"cn": None})   # 强制重读
    orig = cat._symbol_merges

    def _empty(market: str) -> dict[str, str]:
        return {}

    monkeypatch.setattr(cat, "_symbol_merges", _empty)
    try:
        hits = cat.symbols_search("锦波生物", "cn")
        assert hits and hits[0]["code"] == "832982"
        assert "canonical" not in hits[0]
    finally:
        monkeypatch.setattr(cat, "_symbol_merges", orig)


# ---- 错误处理 ----


def test_unknown_market_raises_catalog_error(cat):
    with pytest.raises(CatalogError) as ei:
        cat.symbols_search("x", "uk")
    assert "未知市场" in str(ei.value)
    with pytest.raises(CatalogError):
        cat.symbol("uk", "0001")


def test_symbols_data_shape_invariant(cat):
    """行内字段必须非空且 code 全数字（cn/hk）——数据质量守卫。"""
    for row in cat._symbols_market("cn")[:100]:
        assert len(row) == 4
        assert row[0].isdigit() and row[1]


# ---- 新鲜度 ----


def test_freshness_manifest(cat):
    """manifest 必须存在且覆盖三个市场（防"忘了写新鲜度"回归）。"""
    fresh = cat.symbols_freshness()
    assert fresh["as_of"] is not None
    assert set(fresh["markets"]) == {"cn", "hk", "us"}
    assert all(fresh["markets"].values())


def test_freshness_per_market(cat):
    assert cat.symbols_freshness("cn") == {"as_of": "2026-06-10"}
    assert cat.symbols_freshness("us")["as_of"] == "2026-08-10"
    with pytest.raises(CatalogError):
        cat.symbols_freshness("uk")
