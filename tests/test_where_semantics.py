"""where 表达式语义门禁（测试壳）。

判定逻辑唯一实现在 `tools/check_where_semantics.py`，本文件只负责：
1. 把扫描结果变成 pytest 断言；
2. 反橡皮图章——把已知坏样例真写进临时目录，验证扫描器抓得到（不是自测正则）。

为什么需要这层门禁：这两类写法服务端都不报错，离线回放直接 `replay_unsupported`
跳过、live 冒烟看到 count 是数字就过，常规门禁全部抓不到。2026-12-26
`examples/04_screener.py` 的 `$INDUSTRY_CUR_1 == "银行"` 就是靠这一层才拦住回潮。
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
_TOOL = REPO / "tools" / "check_where_semantics.py"


def _load_tool():
    spec = importlib.util.spec_from_file_location("check_where_semantics", _TOOL)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("check_where_semantics", mod)
    spec.loader.exec_module(mod)
    return mod


where = _load_tool()


def test_no_industry_name_equality() -> None:
    """行业键字段不许与中文名等值——写错了不报错，静默空集。"""
    bad = where.industry_name_equalities()
    assert not bad, (
        "行业字段存的是行业键（industry.SXX），与中文名等值会静默命中 0 行。\n"
        "正确写法：先用 cli.stocks.industries(1) 取 symbol，拼 'industry.' + symbol。\n"
        + "\n".join(bad)
    )


def test_no_contains_on_tag_arrays() -> None:
    """数组型标签字段必须用 HAS/IN，不许用 CONTAINS。"""
    bad = where.contains_on_tag_arrays()
    assert not bad, (
        "数组标签字段请用 HAS(field, \"值\")——CONTAINS 是拼接后子串匹配，"
        "会跨层级误伤（电力 → 电力设备）且无法走索引下推（约 720 倍成本）。\n"
        + "\n".join(bad)
    )


@pytest.mark.parametrize(
    "scanner,bad_sample",
    [
        (where.industry_name_equalities, '$INDUSTRY_CUR_1 == "银行"'),
        (where.contains_on_tag_arrays, 'CONTAINS($INDUSTRY_TAGS, "证券")'),
    ],
)
def test_scanners_have_teeth(scanner, bad_sample, tmp_path, monkeypatch) -> None:
    """反橡皮图章：扫描器必须能抓到已知坏样例，否则门禁是假绿。

    把坏样例真写进临时目录再跑同一套扫描逻辑——不复制正则、不复制判定，
    走的是被测代码本身。
    """
    (tmp_path / "bad_example.py").write_text(f"WHERE = {bad_sample!r}\n", encoding="utf-8")
    monkeypatch.setattr(where, "REPO", tmp_path)
    monkeypatch.setattr(where, "EXAMPLES", tmp_path)
    monkeypatch.setattr(where, "DOCS", tmp_path / "no_docs")
    assert scanner(), f"扫描器对已知坏样例失明：{bad_sample}"


def test_negative_marker_exempts_doc_example(tmp_path, monkeypatch) -> None:
    """文档 ❌ 反例必须被豁免，否则 GUIDE 教不了「别这么写」。"""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "guide.md").write_text(
        "```python\n"
        'ok = (\'$INDUSTRY_CUR_1 == "industry.S48"\')\n'
        'bad = (\'$INDUSTRY_CUR_1 == "银行"\')   # ❌\n'
        "```\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(where, "REPO", tmp_path)
    monkeypatch.setattr(where, "EXAMPLES", tmp_path / "no_examples")
    monkeypatch.setattr(where, "DOCS", docs)
    assert not where.industry_name_equalities(), "❌ 标注的反例不应计入违规"
