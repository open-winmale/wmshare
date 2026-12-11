"""文档渲染完整性棘轮（4.36.1）。

这一组用例防的都是「料源有、渲染层静默丢掉」的同型缺陷——它比「料源缺失」
更隐蔽，因为 api_pack 里数据是全的，只有人读的文档与机器合同缺席：

1. **组合面的 when_to_use/boundary 必须进 API.md**：此前 24 个组合面在
   `composite_section` 里只渲染 docstring 正文，`**适用场景**`/`**边界**` 段
   完全不出现（核心接口 237 处 vs 组合面 0 处），而料源在 DOC_SPEC 里一直是全的。
2. **openapi 必须覆盖全部用户面接口**：此前只遍历 FRIENDLY_INDEX，24 个组合面
   不在机器可读合同里，而 API.md 把 openapi 描述为「机器可读合同」。
3. **有 L0 函数的域，能力总览不得落兜底文案**：`market.fund`（0 个 L0 函数，
   ETF 九视图全在组合面）此前被写成「公司档案：名称/行业/组织类型/上市日期」，
   与域自身 description 直接矛盾。
4. **yaml 的 `enum:` 必须能进 api_pack 的 `options`**：`disc.filings` 的
   `type_key` 全库唯一的 `enum:`，因门面参数改名 `kind` 而无别名映射被静默丢弃。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def pack():
    return json.loads((REPO / "docs/api_pack.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def api_md():
    return (REPO / "docs/API.md").read_text(encoding="utf-8")


def _composite_keys(pack) -> set[str]:
    return {e["key"] for ns in pack["namespaces"] for e in (ns.get("composites") or [])}


def test_composite_wtu_and_boundary_reach_api_md(api_md, pack):
    """24 个组合面的场景锚点与边界必须在 API.md 渲染。

    计数口径：每个组合面各有 1 处 `**适用场景**` 与 1 处 `**边界**：`。
    核心接口的那 236 处是本用例的对照基线——渲染器同一份，不允许组合面单边缺。
    """
    n_wtu = api_md.count("**适用场景**")
    n_bnd = api_md.count("**边界**：")
    # 236 个 docs_visible 核心 + 24 个组合 = 260（API.md 核心小节另含 23 个
    # 变体/隐藏面，它们也渲染场景段，故用 >= 而非 ==）
    assert n_wtu >= 260, f"API.md 适用场景段只有 {n_wtu} 处，组合面可能又丢了渲染"
    assert n_bnd >= 260, f"API.md 边界段只有 {n_bnd} 处"

    # 逐面抽查：组合面的 boundary 原文必须出现在 API.md（不是只有段标题）
    missing = []
    for ns in pack["namespaces"]:
        for e in ns.get("composites") or []:
            bnd = str(e.get("boundary") or "")
            if bnd and bnd[:20] not in api_md:
                missing.append(e["key"])
    assert not missing, f"组合面 boundary 文本未进 API.md：{missing}"


def test_openapi_covers_every_user_facing_interface(pack):
    """openapi 的 path 集合必须覆盖 api_pack 的全部接口 + 网关。

    4.36.1 前：pack 283 / openapi 260，缺的 24 个全是组合面。
    """
    spec = json.loads((REPO / "docs/openapi.json").read_text(encoding="utf-8"))
    pack_keys = {e["key"] for ns in pack["namespaces"]
                 for e in (*(ns.get("interfaces") or []), *(ns.get("composites") or []))}
    spec_keys = {p.lstrip("/").replace("/", ".") for p in spec["paths"]}
    missing = pack_keys - spec_keys
    assert not missing, f"openapi 缺 {len(missing)} 个接口：{sorted(missing)}"
    # 组合面必须带标记位，便于消费方区分「本地编排」与「单目录函数直通」
    for key in _composite_keys(pack):
        ns, _, method = key.partition(".")
        op = spec["paths"][f"/{ns}/{method}"]["post"]
        assert op.get("x-wmshare-composite") is True, f"{key} 缺 x-wmshare-composite 标记"


def test_overview_table_has_no_wrong_domain_fallback(api_md, pack):
    """0 个 L0 函数的域不得落写死的兜底能力文案。

    真实现例：`market.fund` 有 0 个 functions（ETF 九视图全在组合面），此前被
    写成「公司档案：名称/行业/组织类型/上市日期」——那是为静态档案域设计的兜底。
    """
    assert "公司档案：名称/行业/组织类型/上市日期" not in api_md, (
        "能力总览又落回了写死的兜底文案（应为域 description 首句）")


def test_filings_kind_enum_reaches_options(pack):
    """`kind`（目录名 type_key）的 enum 必须进 api_pack options。

    回归锚点：`disc.filings.yaml:29` 是全库唯一的 `enum:` 声明，因门面参数改名
    `kind` 而 `_PARAM_ALIASES` 无映射，被静默丢成散文。
    """
    for ns in pack["namespaces"]:
        for e in ns.get("interfaces") or []:
            if e["key"] != "filings.list":
                continue
            param = next(p for p in e["params"] if p["name"] == "kind")
            opts = {o["value"] for o in (param.get("options") or [])}
            assert opts == {"all", "annual", "semi", "quarter"}, (
                f"filings.list kind options 漂移：{opts}")
            return
    pytest.fail("api_pack 里找不到 filings.list")
