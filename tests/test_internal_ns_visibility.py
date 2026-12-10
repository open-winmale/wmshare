"""目录命名空间可见性门禁（2026-12-09 政策：rptdom 公开化）。

历史（2026-11-14～2026-12-08）：目录命名空间 ``rptdom`` 曾整域收归内部
（``INTERNAL_CATALOG_NS``）——friendly 门面靠 ``catalog.function()`` 目录感知
委托工作，但 cat.search/属性直达/docs 一律隐藏。

2026-12-09 用户决策「rptdom 对外暴露」：提取域宽表/附注/经营域成为公开目录面
（``cli.rptdom.*`` 属性直达、cat.search 可见、docs 收录）；与 ``cli.statements``
（认证三表宽表）的口径区分由 fund.statements.yaml 各条目 boundary/when_to_use
双向互指与 docs/STATEMENTS_GOVERNANCE.md 承担。``INTERNAL_CATALOG_NS`` 保留为
空集合，作为未来内部域的机制位。

本测试钉住新政策：
  1. 集合为空 = 当前无内部命名空间（防止不同步治理文档偷偷往回加）；
  2. rptdom 公开可见性：属性直达 / dir / cat.search / doc_hidden 全通；
  3. 友好 statements 门面仍然存在且每个方法都能回溯到目录契约；
  4. 函数级 ``internal:true`` 拦截不受影响（fmt_* 等辅助仍不属性直达/不进网关）。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

import wmshare
from wmshare.api import _FRIENDLY_NS_TO_CATALOG, COMPOSITE_METHODS, FRIENDLY_INDEX

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))


def _introspect():
    # 必须走正常 import：模块内有 @dataclass，importlib 手工 exec 时
    # sys.modules 缺项会让 dataclasses 解析 cls.__module__ 失败。
    import _introspect
    return _introspect


def test_internal_ns_set_is_empty_policy_pin():
    """政策钉：当前无内部命名空间（rptdom 已公开化）。往回加须同步治理文档。"""
    ext = _introspect()
    assert ext.INTERNAL_CATALOG_NS == frozenset(), \
        "重新收归内部命名空间须同步 STATEMENTS_GOVERNANCE.md 与本门禁"


def test_rptdom_is_publicly_reachable():
    """公开面四通：属性直达 / dir / cat.search / doc_hidden。"""
    from wmshare.client import Client

    cat = wmshare.load()  # ext 已随 4.25.0 前的编辑失去使用点（F841）；_introspect 无副作用，直呼行删除
    cli = Client(base_url="https://t", client_id="cid", client_secret="sec",
                 catalog=cat, allow_custom_host=True)

    # 1) 属性直达（catalog._Namespace 目录感知委托）
    assert getattr(cli, "rptdom", None) is not None, "cli.rptdom 属性不可达"
    # 2) IDE 补全
    assert "rptdom" in dir(cli), "dir(cli) 缺 rptdom"
    # 3) 目录检索（MCP wmshare_search 直接透传此函数）
    hits = {str(h.get("name") or "") for h in cat.search("报表", limit=50)}
    assert "rptdom.statement" in hits, "cat.search('报表') 未命中 rptdom.statement"
    # 4) 文档可见性
    from gen_api_docs import doc_hidden  # noqa: E402
    assert not doc_hidden({"name": "rptdom.statement"})
    assert not doc_hidden({"name": "rptdom.note_index"})


def test_friendly_statements_facade_is_intact():
    """公开化不得以牺牲 cli.statements.* 为代价（组合门面：三加一 +
    audit + 4.4 附注/会计政策三面）。"""
    docs = (REPO / "docs" / "API.md").read_text(encoding="utf-8")
    spec = (REPO / "docs" / "openapi.json").read_text(encoding="utf-8")
    composite = COMPOSITE_METHODS.get("statements", set())
    assert composite == {"balance", "income", "cashflow", "indicators",
                         "notes", "notes_index", "policies"}
    # 4.17 经营域两面（ops/ops_domains）按「核心接口↔目录函数」登记
    # FRIENDLY_INDEX，不入 composite（单函数直调非组合；双登记破坏
    # route_count == FRIENDLY + composite 不重叠不变量）
    assert _FRIENDLY_NS_TO_CATALOG.get("statements") == "rptdom"
    for method in sorted(composite | {"audit"}):
        assert f"cli.statements.{method}" in docs, f"docs/API.md 缺少 {method}"
    assert "statements_audit" in spec, "openapi 缺少 statements 友好 operation"


def test_catalog_contract_still_backs_every_facade_method():
    """门面委托的每个 underlying 在随包目录里必须可查（rptdom 前缀）。"""
    cat = wmshare.load()
    ext = _introspect()
    # 纯离线元数据面（无目录底层）：4.26.0 note_codes + 4.31.0 fields
    offline_faces = {("statements", "note_codes"), ("statements", "fields")}
    for _, ns, method, _, underlying in FRIENDLY_INDEX:
        if ns != "statements":
            continue
        if (ns, method) in offline_faces:
            continue
        fn_key = ext.underlying_fn(underlying)
        assert fn_key, f"{ns}.{method} 缺少底层函数名"
        assert fn_key.startswith("rptdom."), \
            f"{ns}.{method} 的底层函数漂移出 rptdom：{fn_key}"
        meta = cat.function(fn_key)
        assert meta.get("name") == fn_key


def test_rptdom_inventory_intact():
    """公开化 ≠ 删能力：RPTDOM_KEEP 的 10 个用户价值面必须留在随包目录。"""
    cat = wmshare.load()
    names = {f["name"] for f in cat.inventory["functions"]}
    expected = {
        "rptdom.statement", "rptdom.statement_years", "rptdom.statement_compare",
        "rptdom.statement_tree", "rptdom.statement_audit", "rptdom.note_index",
        "rptdom.notes_for", "rptdom.note_stmt_values", "rptdom.ops",
        "rptdom.ops_index",
    }
    missing = expected - names
    assert not missing, f"rptdom 公开面缺目录条目：{sorted(missing)}"


def test_doc_hidden_rule_still_covers_internal_flag():
    """函数级 internal/status 标记仍隐藏（机制不受 rptdom 公开化影响）。"""
    import sys
    sys.path.insert(0, str(REPO / "tools"))
    from gen_api_docs import doc_hidden  # noqa: E402

    assert not doc_hidden({"name": "kline.query_bars"})
    assert not doc_hidden({"name": "cbond.card"})
    # doc_hidden 认 status 旗标；internal 旗标在 api_pack/fields 过滤层拦截
    assert doc_hidden({"name": "equity.fmt_holder10", "status": "internal"})


def test_gateway_still_refuses_internal_flag_but_allows_rptdom():
    """通用网关拦截：internal:true 函数仍拒（offline 断言）；rptdom 放行。

    rptdom 放行不真发网络——只断言拦截器不再把它当内部名（is_internal_name
    单一事实源 + call 入口不再抛「内部实现」CatalogError）。
    """
    from wmshare.catalog import is_internal_name
    from wmshare.errors import CatalogError
    from wmshare.mcp import tools as mcp_tools
    from wmshare.mcp.core import MCPRuntime

    assert not is_internal_name("rptdom.statement"), \
        "rptdom 已公开化，不应再被 is_internal_name 拦截"
    rt = MCPRuntime()
    # internal:true 函数级拦截仍在（call 在 runtime.client() 之前拦，离线可测）
    with pytest.raises(CatalogError):
        mcp_tools.call(rt, target="equity.fmt_holder10", mode="catalog")
