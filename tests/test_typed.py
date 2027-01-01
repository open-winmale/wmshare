"""类型化门面（生成层）测试：注册表完整性、防编造、委托翻译、默认值与上限（mock 传输）。"""
import inspect

import pytest

from wmshare.api import FRIENDLY_NAMESPACES, GENERATED_NAMESPACES
from wmshare.catalog import INTERNAL_CATALOG_NS, load
from wmshare.client import Client, WmshareError


class FakeSession:
    def __init__(self):
        self.calls = []
        self.token_count = 0
        self.eval_result = {"ok": True}

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json})
        class R:
            status_code = 200
            text = "{}"
            def raise_for_status(self):
                pass
            def json(self):
                if url.endswith("/v1/oauth/token"):
                    self._cls.token_count += 1
                    return {"data": {"access_token": "tok-1", "expires_in": 3600}}
                return {"success": True, "data": {"result": self._cls.eval_result}}
        R._cls = self
        return R()


@pytest.fixture()
def cli():
    return Client(base_url="https://t.example", client_id="i", client_secret="s",
                  catalog=load(), session=FakeSession())


def last_xs(c: Client) -> list[str]:
    return [x for x in c.session.calls if x["url"].endswith("/xs/eval")][-1]["json"]["xs_lines"]


def _all_catalog_fns() -> set[str]:
    cat = load()
    return {n for names in cat.functions_by_domain().values() for n in names}


def test_namespaces_cover_catalog():
    cat = load()
    for ns in cat.namespaces():
        if ns in INTERNAL_CATALOG_NS:
            # 内部命名空间整域不进类型化门面（实现细节，只经友好门面暴露）
            assert ns not in GENERATED_NAMESPACES, f"内部命名空间 {ns} 不该有门面"
            continue
        assert ns in GENERATED_NAMESPACES, f"命名空间 {ns} 缺少类型化门面"


def test_methods_match_catalog_both_ways():
    fns = _all_catalog_fns()
    for ns, cls in GENERATED_NAMESPACES.items():
        for name, _m in inspect.getmembers(cls, inspect.isfunction):
            if name.startswith("_"):
                continue
            assert f"{ns}.{name}" in fns, f"生成方法 {ns}.{name} 不在目录中（防编造）"
    for full in fns:
        ns, short = full.split(".", 1)
        if ns in FRIENDLY_NAMESPACES:
            continue  # 友好层接管，生成层仍生成但被遮蔽
        if ns in INTERNAL_CATALOG_NS:
            # 内部命名空间整域不进类型化门面（实现细节，经友好门面/cli.call 用）
            assert ns not in GENERATED_NAMESPACES, f"内部命名空间 {ns} 不该生成门面"
            continue
        if load().function(full).get("internal"):
            assert not hasattr(GENERATED_NAMESPACES[ns], short), f"{full} 应退出类型化门面"
            continue
        assert hasattr(GENERATED_NAMESPACES[ns], short), f"目录函数 {full} 缺少生成方法"


def test_typed_dispatch(cli):
    cli.bonus.snapshot_yield_ttm(sym="600519")
    assert last_xs(cli) == ['return bonus.snapshot_yield_ttm("600519")']
    # rptdom 公开化（2026-12-09）：属性直达类型化门面；底层直调仍生成正确的
    # require + 调用。口径区分（非认证三大报表）由目录 boundary/治理文档承担
    cli.call("rptdom.statement", sym="600519", domain="fin.income_statement", opts={"n": 5})
    xs = last_xs(cli)
    assert xs[0] == 'xs.require("sys/rptdom/init.xs")'
    assert xs[-1] == 'return rptdom.statement("600519", "fin.income_statement", {"n": 5})'
    assert hasattr(GENERATED_NAMESPACES.get("rptdom"), "statement"), \
        "rptdom 公开化后应进类型化门面"
    cli.rptdom.statement(sym="600519", domain="fin.income_statement")
    assert last_xs(cli)[0] == 'xs.require("sys/rptdom/init.xs")'


def test_typed_optional_param_omitted(cli):
    cli.bonus.query_list(sym="600519")
    assert last_xs(cli) == ['__r := bonus.query_list("600519")',
                            "return bonus.fmt_maps(__r)"]  # 规范化输出扁平行
    cli.bonus.query_list(sym="600519", limit=5)
    assert last_xs(cli) == ['__r := bonus.query_list("600519", 5)',
                            "return bonus.fmt_maps(__r)"]


def test_typed_uses_curated_defaults_and_normalize(cli):
    # kline 被友好层遮蔽，直接实例化生成类验证：目录默认 limit=120 与 normalize_with 均生效
    ns = GENERATED_NAMESPACES["kline"](cli)
    ns.query_bars(sym="600519")
    assert last_xs(cli) == ['__r := kline.query_bars("600519", 120)',
                            "return kline.fmt_maps(__r)"]


def test_typed_raw_passthrough(cli):
    cli.bonus.query_list(sym="600519", limit=5, _raw=True)
    assert last_xs(cli) == ['return bonus.query_list("600519", 5)']


def test_typed_max_limit_guard(cli):
    with pytest.raises(WmshareError, match="exceeds the per-request limit 500"):
        cli.bonus.query_list(sym="600519", limit=9999)


def test_friendly_still_wins(cli):
    # 友好层优先：kline 命名空间解析到手写类
    assert type(cli.kline).__name__ == "KlineApi"
    # 非友好命名空间解析到生成类
    assert type(cli.bonus).__name__ == "BonusNS"


def test_kline_adj_family_limit_defaults_aligned():
    """4.9.5：query_bars_adj/_props/_props_adj/query_valid_adj/_at_anchor[_adj]
    此前回退 inventory 签名（limit 必填），与同族 query_bars 的 default 120
    两源不一致。显式 params 后六者 limit 缺省齐平=120（与上游 script
    DEFAULT(limit, kline.DEFAULT_LIMIT=120) 逐字一致）。"""
    from wmshare.api._generated import KlineNS
    family = ("query_bars_adj", "query_bars_props", "query_bars_props_adj",
              "query_valid_adj", "query_at_anchor", "query_at_anchor_adj")
    for short in family:
        sig = inspect.signature(getattr(KlineNS, short))
        p = sig.parameters["limit"]
        assert p.default == 120, f"{short}.limit 缺省应齐平 120"
        assert p.kind is not inspect.Parameter.KEYWORD_ONLY
    # required 落在带缺省参数之后 → keyword-only 边界（Python 语法要求），
    # 合同顺序保持目录原序
    assert (inspect.signature(KlineNS.query_bars_props).parameters["props"].kind
            is inspect.Parameter.KEYWORD_ONLY)
    assert (inspect.signature(KlineNS.query_at_anchor_adj)
            .parameters["anchor_date"].kind is inspect.Parameter.KEYWORD_ONLY)
    # 同族老条目 query_bars 不受影响
    assert inspect.signature(KlineNS.query_bars).parameters["limit"].default == 120


def test_object_kind_methods_carry_typeddict_return():
    """4.9.5 P1-3：object-kind 含字段方法返回 XxxRow | dict[str, Any]；
    array/无 shape 方法维持 -> Any（默认 DataFrame，不伪造 TypedDict）。"""
    import wmshare.api._generated as gen

    # 函数式 TypedDict 已定义且唯一命名
    assert hasattr(gen, "BonusSnapshotRow")
    assert gen.BonusSnapshotRow.__required_keys__ >= {"symbol", "yield_ttm"}
    # NotRequired 被正确识别（类体写法在此处会因 ForwardRef 全 required）
    assert gen.EquityQuery_buyback_detailRow.__required_keys__ == frozenset()
    assert gen.EquityQuery_buyback_detailRow.__optional_keys__ >= {"repurchase_shares"}

    # 方法注解指向该 TypedDict
    import typing
    hint = typing.get_type_hints(gen.BonusNS.snapshot)["return"]
    assert gen.BonusSnapshotRow in typing.get_args(hint)

    # array/无 shape 方法保持 Any（Kline.query_bars 默认 DataFrame）
    assert typing.get_type_hints(gen.KlineNS.query_bars)["return"] is typing.Any

    # 覆盖率：object 方法强类型，其余保持 Any（G5-A-1 +8: 42→50；G5-A-2 +2:
    # pdf_doc.find_by_url / stocks.limit_price → 52；G5-A-3 +5: cbond
    # one_quote/terms/latest_share/projects/market → 57；G5-A-3 批 2 +6:
    # indices members/weights/trend + cbond query/counts/min1_meta + kline
    # min_bars 等 → 63；G5-A-3 批 3 +11: income rating_rows/rating_all/
    # diagnose/calendar/decomp/decomp_one + stocks.query_list +
    # indices.members_daily + kline.query_min1_live + cbond holders/institution
    # + forecast.disclosure_next → 74；新增面随目录 fields 逐批增）
    typed = 0
    for cls in gen.NAMESPACES.values():
        for nm, fn in vars(cls).items():
            if not callable(fn) or nm == "__init__":
                continue
            rt = typing.get_type_hints(fn).get("return")
            if rt is not typing.Any:
                typed += 1
    assert typed == 84, f"强类型方法应 84 个，实测 {typed}"  # +1 valuation.ev_bridge（4.61.0）；4.50.0 +1（intl.filing_doc）；4.34.0 +1（segments.collection object-kind）；4.29.0 +4 后 §3.5 收缩 -1；+intl/+board 先例


def test_typed_ns_docstring_carries_domain_notes():
    """4.9.5：typed 命名空间类 docstring 注入域 yaml notes——成本语义/冷缓存
    行为/入口分工此前只在域 notes 与 GUIDE，类 docstring 只有一句话标题。"""
    from wmshare.api._generated import KlineNS
    doc = KlineNS.__doc__ or ""
    assert "域备注" in doc
    assert "seal" in doc          # kline notes 含 min_bars seal 档分工
    assert "docs/GUIDE.md" in doc
    # 现有 32 个域全部有 notes → 每个 NS 类 docstring 都带域备注节；
    # 生成器对空 notes 的分支（保持单行）由 gen_typed_api 源码路径保证
    from wmshare.api._generated import NAMESPACES as Namespaces
    assert Namespaces
    for cls in Namespaces.values():
        assert "域备注" in (cls.__doc__ or ""), f"{cls.__name__} 缺域备注节"
