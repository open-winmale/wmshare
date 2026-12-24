"""R1 / M5：llms-full 有指标族摘要、不内联 INDICATORS 全文、体积受预算约束。"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "gen_llms.py"


def _load():
    spec = importlib.util.spec_from_file_location("gen_llms_under_test", TOOL)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_full_text_has_brief_and_respects_budget():
    mod = _load()
    content = mod.build_llms_full_txt()
    size = len(content.encode("utf-8"))
    assert size < mod.FULL_SIZE_BUDGET
    assert "指标族摘要" in content and "未内联进本文件" in content
    # 摘要按目录生成，族 id 不能写死在生成器里
    import wmshare
    for group in wmshare.load().metric_groups():
        assert f"`{group['id']}`" in content


def test_indicators_full_text_is_not_inlined():
    mod = _load()
    assert "docs/INDICATORS.md" not in mod.FULL_PARTS
    assert mod.FULL_SIZE_BUDGET < 857_000  # 见 tools/gen_llms.py 同步注释（12-24 ts-140 wsr 入册 852K→856K）  # 内联 226 KB 会直接击穿（硬顶随预算提额同步：…4.29.0 融资三面+重大事件 775K；4.43.0 fund 域三面+survey 明细两面 780K；D-2 锚点批 778K；审计 2c 守护扩面 19 函数合同行 800K；合并后 810K；12-18 清欠批 812K；12-18 港美指数估值暴露批 814K；12-18 宏观口径声明批 818K；12-19 intl.filing_doc 收编 820K；12-21 futures.contracts 824K；12-22 idx 语义批 833K；12-22 银行资产质量四面 845K；12-24 ts-140 wsr 856K）
    content = mod.build_llms_full_txt()
    assert "## 4. 股票指标码" not in content  # INDICATORS 全文的独有 H2


def test_llms_txt_optional_section_states_not_inlined():
    mod = _load()
    text = mod.build_llms_txt()
    assert "## Optional" in text
    assert "**未内联**进 llms-full.txt" in text
    assert "指标族摘要" in text


def test_budget_is_a_hard_assertion(monkeypatch):
    mod = _load()
    monkeypatch.setattr(mod, "FULL_SIZE_BUDGET", 1000)
    with pytest.raises(ValueError, match="超过预算"):
        mod.build_llms_full_txt()


def test_rewrite_relative_links_unit():
    mod = _load()
    sample = ("```\n[C](CODE.md)\n```\n见 [API](API.md)、[R](../README.md)、[A](#x)、"
              "[E](https://example.com)")
    out = mod._rewrite_relative_links(sample, "docs/GUIDE.md")
    assert "](API.md)" not in out and "](../README.md)" not in out
    assert f"]({mod.RAW}/docs/API.md)" in out
    assert f"]({mod.RAW}/README.md)" in out
    assert "](#x)" in out and "](https://example.com)" in out
    assert "](CODE.md)" in out  # 代码块内原样保留


def test_llms_full_has_no_relative_links():
    mod = _load()
    content = mod.build_llms_full_txt()
    leftovers = [t for t in re.findall(r"\]\(([^)]+)\)", content)
                 if not t.startswith(("http://", "https://", "mailto:", "data:", "#", "/"))]
    assert not leftovers, leftovers[:10]
    # 反空跑：源文档仍含相对链接，证明重写器真被走到
    assert "](../README.md)" in (REPO / "docs/GUIDE.md").read_text(encoding="utf-8")
