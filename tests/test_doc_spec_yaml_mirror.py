"""DOC_SPEC ↔ 域 yaml 语料镜像守卫（4.36.2）。

背景：gen 料源规则是「域 yaml 优先、DOC_SPEC 补位」（tools/gen_api_docs.py）——
带目录 yaml 的面，DOC_SPEC 条目不参与 api_pack/API.md 渲染，唯一消费方是 MCP
``search_routes``（src/wmshare/mcp/apis.py）的 scenario/boundary 语料段。
`macro.intel_list` / `macro.intel_series`（4.35.0）是首批「yaml 语料镜像进
DOC_SPEC」的面：yaml 语料在 kind='api' 检索里原本为空（设计上由 cat.search
兜底），镜像只为补 MCP 检索语料。

镜像内容必须与域 yaml 逐字同源，否则会出现「检索语料说 A、文档说 B」的双源
漂移——本守卫防的就是这个。比对剥离全部空白：yaml 双引号折叠标量把换行折成
空格，语义以字符序列为准。
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]

# (ns, method, 所在域 yaml)——首镜像批只覆盖 intel 两面；后续照此扩
MIRROR_KEYS = [
    ("macro", "intel_list", "market.macro.yaml"),
    ("macro", "intel_series", "market.macro.yaml"),
]


def _squash(text: str) -> str:
    return "".join(str(text).split())


@pytest.fixture(scope="module")
def domain_fns():
    out: dict[tuple[str, str], dict] = {}
    for _, _, fname in MIRROR_KEYS:
        doc = yaml.safe_load(
            (REPO / "src/wmshare/_catalog/domains" / fname).read_text(encoding="utf-8"))
        for fn in doc.get("functions") or []:
            # 函数名形如 "macro.intel_list"：首段=门面命名空间（域 id market.macro
            # 带 category 前缀，不能拿来当 ns）
            ns, method = str(fn["name"]).split(".", 1)
            out[(ns, method)] = fn
    return out


@pytest.mark.parametrize("key", [k[:2] for k in MIRROR_KEYS])
def test_doc_spec_mirrors_domain_yaml(domain_fns, key):
    from wmshare.api import DOC_SPEC

    spec = DOC_SPEC.get(key)
    assert spec, f"DOC_SPEC 缺 {key} 条目（MCP kind='api' 检索语料会退空）"
    fn = domain_fns.get(key)
    assert fn, f"域 yaml 里找不到 {key}（镜像键与 yaml 漂移）"
    assert [str(w) for w in spec.get("when_to_use") or []] == \
        [str(w) for w in fn.get("when_to_use") or []], f"{key} when_to_use 与 yaml 漂移"
    assert _squash(spec.get("boundary") or "") == _squash(fn.get("boundary") or ""), \
        f"{key} boundary 与 yaml 漂移（改语料须两处同步）"


def test_mirror_corpus_reachable_by_search():
    """镜像的最终目的：kind='api' 场景词检索能命中两面。"""
    from wmshare.mcp.apis import search_routes

    hits = search_routes("行业情报", limit=10)
    targets = {r["target"] for r in hits}
    assert "macro.intel_list" in targets, "intel_list 未被场景词召回"
    assert "macro.intel_series" in targets, "intel_series 未被场景词召回"
