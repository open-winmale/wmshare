"""API 设计新增能力：标的归一、批量调用、错误分类、目录检索、会话生命周期。"""
from __future__ import annotations

import re

import pytest

import wmshare
from wmshare.catalog import load
from wmshare.client import BatchResult, Client, normalize_symbol
from wmshare.errors import (
    ApiError,
    AuthError,
    CatalogError,
    LimitError,
    TransportError,
    UsageError,
    WmshareError,
)


class FakeSession:
    def __init__(self, result=None):
        self.calls = []
        self.result = result if result is not None else [{"ok": True}]
        self.closed = False

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json})
        outer = self

        class R:
            status_code = 200
            text = "{}"
            headers = {}

            def raise_for_status(self):
                pass

            def json(self):
                if url.endswith("/v1/oauth/token"):
                    return {"data": {"access_token": "tok", "expires_in": 3600}}
                return {"success": True, "data": {"result": outer.result}}
        return R()

    def close(self):
        self.closed = True


@pytest.fixture()
def cli():
    return Client(base_url="https://t", client_id="i", client_secret="s",
                  catalog=load(), session=FakeSession())


def last_ev(cli) -> dict:
    return [x for x in cli.session.calls if x["url"].endswith("/xs/eval")][-1]["json"]


# ---------------------------------------------------------------- 标的归一
@pytest.mark.parametrize("raw,expected", [
    ("600519", "600519"),
    ("sh.600519", "600519"),
    ("cn.600519", "600519"),
    ("sz.000001", "000001"),
    ("bj.430047", "430047"),
    ("600519.SH", "600519"),
    ("000001.SZ", "000001"),
    ("830799.BJ", "830799"),
    ("sh.600519.SH", "600519"),
    ("SH600519", "600519"),
    ("SH000001", "000001.INDEX"),
    ("sh000922", "000922.INDEX"),
    ("SZ399001", "399001.INDEX"),
    ("399001.SZ", "399001.INDEX"),
    ("SH000300", "399300.INDEX"),
    (" 600519 ", "600519"),
    ("aapl", "AAPL"),
])
def test_normalize_symbol(raw, expected):
    assert normalize_symbol(raw) == expected


@pytest.mark.parametrize(("raw", "expected"), [
    # 美股裸代码（上游注册表形态）：原样
    ("AAPL", "AAPL"),
    ("aapl", "AAPL"),
    ("BRK_B", "BRK_B"),
    # 交易所后缀 → 裸代码（否则上游按宏观序列处理，symbol 未绑定）
    ("AAPL.O", "AAPL"),
    ("aapl.n", "AAPL"),
    ("AAPL.N", "AAPL"),
    # 类别股分隔符 → 注册表下划线写法
    ("BRK.B", "BRK_B"),
    ("BRK-B", "BRK_B"),
    ("BRK.A", "BRK_A"),
    # 代码表未命中：不改写（不猜）
    ("ZZZZ.O", "ZZZZ.O"),
    # 裸代码 "O"（Realty Income）不受后缀规则影响
    ("O", "O"),
])
def test_normalize_symbol_us(raw, expected):
    assert normalize_symbol(raw, market="us", catalog=load()) == expected


def test_normalize_symbol_non_us_keeps_suffix():
    """非 us 市场不套用美股规则（港股/ A 股后缀由各自链路处理）。"""
    assert normalize_symbol("AAPL.O", market="hk", catalog=load()) == "AAPL.O"


@pytest.mark.parametrize("raw,market,expected", [
    ("00700.HK", "cn", "00700"),
    ("hk.00700", "cn", "00700"),
    ("700.HK", "cn", "00700"),
    ("hk.700", "cn", "00700"),
    ("700", "hk", "00700"),
    ("us.AAPL", "cn", "AAPL"),
    ("us.BRK.B", "cn", "BRK_B"),
])
def test_normalize_symbol_hk_and_us_explicit_markers(raw, market, expected):
    assert normalize_symbol(raw, market=market, catalog=load()) == expected


def test_call_limit_non_positive_fail_fast(cli):
    """limit/n <= 0 客户端 0 EC 前置拦截（board.concept_list default=0 除外）。"""
    with pytest.raises(UsageError) as exc:
        cli.call("kline.query_bars", sym="600519", limit=0)
    assert exc.value.code == "params"
    with pytest.raises(UsageError) as exc2:
        cli.call("intl.query_sellshort", sym="00700", limit=-5)
    assert exc2.value.code == "params"
    # 0 网关请求
    assert not [x for x in cli.session.calls if x["url"].endswith("/xs/eval")]


def test_call_market_guard_returns_empty_with_note_and_autoroutes_symbolless(cli):
    """目录 markets 单一源：错市场标的不发请求，返回空 + last_market_note 提示。"""
    # A 股专属 margin 传港股 00700 → 空结果 + 提示（不抛、不发请求）
    with pytest.warns(RuntimeWarning):
        out = cli.margin.query("00700")
    assert len(out) == 0
    assert cli.last_market_note["code"] == "market_unsupported"
    assert cli.last_market_note["supported_markets"] == ["cn"]
    assert cli.last_market_note["resolved_market"] == "hk"
    # 港股专属 query_profit_forecast 传 A 股 600519 → 空结果 + 提示
    with pytest.warns(RuntimeWarning):
        out2 = cli.intl.query_profit_forecast("600519")
    assert len(out2) == 0
    assert cli.last_market_note["supported_markets"] == ["hk"]
    assert not [x for x in cli.session.calls if x["url"].endswith("/xs/eval")]
    # 用户例子：A 股股东增减持传美股代码 → 空结果 + 提示，不绕过守卫
    with pytest.warns(RuntimeWarning):
        out3 = cli.holdertrade.by_symbol("AAPL")
    assert len(out3) == 0
    assert cli.last_market_note["resolved_market"] == "us"
    assert cli.last_market_note["function"] == "holdertrade.by_symbol"
    assert not [x for x in cli.session.calls if x["url"].endswith("/xs/eval")]
    # 无标的美股面在 cn 默认客户端自动路由到 market="us"
    cli.intl.filing_forms()
    assert last_ev(cli)["market"] == "us"
    assert cli.last_market_note is None


def test_date_order_fail_fast_across_range_methods(cli):
    """begin > end 客户端 0 EC 拦截（覆盖 7 个补齐后的区间接口）。"""
    for call in (
        lambda: cli.stocks.suspend_history("600519", begin="2026-06-01", end="2026-01-01"),
        lambda: cli.index.members_history("index.hs300", begin="2026-06-01", end="2026-01-01"),
        lambda: cli.intl.query_filings("AAPL", begin="2026-06-01", end="2026-01-01"),
        lambda: cli.fx.bars("USD", begin="2026-06-01", end="2026-01-01"),
        lambda: cli.us_macro.points("DGS10", begin="2026-06-01", end="2026-01-01"),
        lambda: cli.valuation.daily_basic("600519", begin="2026-06-01", end="2026-01-01"),
        lambda: cli.intl.query_sellshort("00700", begin="2026-06-01", end="2026-01-01"),
        lambda: cli.intl.query_profit_forecast_detail("00700", begin="2026-06-01", end="2026-01-01"),
    ):
        with pytest.raises(UsageError) as exc:
            call()
        assert exc.value.code == "range"
    assert not [x for x in cli.session.calls if x["url"].endswith("/xs/eval")]


def test_intl_filtered_routing_and_narrow_normalizers(cli):
    """intl 按需筛选自动路由到独立窄 Schema 函数且保持旧调用兼容。"""
    cli.intl.query_profit_forecast_detail("00700", limit=5)
    ev1 = last_ev(cli)
    assert 'intl.fmt_profit_forecast_detail(__r)' in ev1["xs_lines"][-1]
    assert 'intl.query_profit_forecast_detail("00700", 5)' in ev1["xs_lines"][0]

    cli.intl.query_profit_forecast_detail("00700", fiscal_year=2026, org_name="美银", begin="2026-10-01", limit=10)
    ev2 = last_ev(cli)
    assert 'intl.query_profit_forecast_detail_filtered("00700", 2026, "美银", "2026-10-01", "", 10)' in ev2["xs_lines"][0]
    assert 'intl.fmt_profit_forecast_detail(__r)' in ev2["xs_lines"][-1]

    cli.intl.query_sellshort("00700", begin="2026-11-01", end="2026-12-02", limit=10)
    ev3 = last_ev(cli)
    assert 'intl.query_hk_sellshort("00700", "2026-11-01", "2026-12-02", 10)' in ev3["xs_lines"][0]
    assert 'intl.fmt_hk_sellshort(__r)' in ev3["xs_lines"][-1]

    cli.intl.query_sellshort("BRK_B", begin="2025-01-01", end="2026-12-01", limit=10)
    ev4 = last_ev(cli)
    assert 'intl.query_us_short_interest("BRK_B", "2025-01-01", "2026-12-01", 10)' in ev4["xs_lines"][0]
    assert 'intl.fmt_us_short_interest(__r)' in ev4["xs_lines"][-1]


def test_call_normalizes_symbol_everywhere(cli):
    cli.call("kline.query_bars", sym="sh.600519.SH", limit=1)
    ev = last_ev(cli)
    assert ev["symbol"] == "600519"
    assert 'kline.query_bars("600519", 1)' in ev["xs_lines"][0]


def test_cn_index_alias_routes_cn_not_us(cli):
    """中文指数名/别名不是美股 ticker：market 回落会话默认 cn，交给服务端别名表解析。"""
    cli.call("kline.query_bars", sym="上证50", limit=1)
    ev = last_ev(cli)
    assert ev["market"] == "cn"
    assert ev["symbol"] == "上证50"


def test_hk_us_index_alias_routes_market(cli):
    """港/美指数别名显式路由市场；中文 A 股指数名回落会话默认 cn。"""
    cli.call("kline.query_bars", sym="HSI", limit=1)
    assert last_ev(cli)["market"] == "hk"

    cli.call("kline.query_bars", sym="恒生指数", limit=1)
    assert last_ev(cli)["market"] == "hk"

    cli.call("kline.query_bars", sym="标普500", limit=1)
    assert last_ev(cli)["market"] == "us"


def test_cn_exchange_index_routes_cn_not_us(cli):
    """SH000001 等交易所标记的 A 股指数：market=cn + 指数键归一（4.37.1 修）。"""
    cli.call("kline.query_bars", sym="SH000001", limit=5)
    ev = last_ev(cli)
    assert ev["market"] == "cn"
    assert ev["symbol"] == "000001.INDEX"
    assert 'kline.query_bars("000001.INDEX", 5)' in ev["xs_lines"][0]

    # 显式美股会话下也必须走 cn：不能因「非纯数字」回落成 us
    us_cli = Client(base_url="https://t", client_id="i", client_secret="s",
                    market="us", catalog=load(), session=FakeSession())
    us_cli.call("kline.query_bars", sym="SZ399001", limit=1)
    ev_us = last_ev(us_cli)
    assert ev_us["market"] == "cn"
    assert ev_us["symbol"] == "399001.INDEX"


def test_friendly_layer_normalizes_symbol(cli):
    cli.kline.bars("cn.600519", n=1)
    ev = last_ev(cli)
    assert ev["symbol"] == "600519"
    assert 'kline.query_bars("600519", 1)' in ev["xs_lines"][0]


# ---------------------------------------------------------------- 批量调用
def test_call_batch_single_http_map(cli):
    cli.session.result = {"600519": [{"close": 1}], "000001": [{"close": 2}]}
    out = cli.call_batch("kline.query_bars", ["sh.600519", "000001", "600519"], limit=5)
    assert isinstance(out, BatchResult) and not out.errors
    assert set(out.results) == {"600519", "000001"}
    evals = [x for x in cli.session.calls if x["url"].endswith("/xs/eval")]
    assert len(evals) == 1, "批量应合并为单次 HTTP"
    xs = evals[0]["json"]["xs_lines"][-1]
    assert '"600519": kline.fmt_maps(kline.query_bars("600519", 5))' in xs
    assert '"000001": kline.fmt_maps(kline.query_bars("000001", 5))' in xs
    assert xs.count("kline.query_bars") == 2  # 去重


def test_call_batch_applies_normalizer(cli):
    cli.session.result = {"600519": [{"close": 1}]}
    cli.call_batch("kline.query_bars", ["600519"])
    xs = last_ev(cli)["xs_lines"][-1]
    assert "kline.fmt_maps(kline.query_bars" in xs


def test_call_batch_skip_mode_isolates_errors(cli):
    calls = {"n": 0}

    class Flaky(FakeSession):
        def post(self, url, json=None, data=None, headers=None, timeout=None):
            if url.endswith("/xs/eval"):
                calls["n"] += 1
                if any('"000001"' in ln for ln in json["xs_lines"]):
                    class R:
                        status_code = 500
                        text = "boom"
                        headers = {}
                        def json(self):
                            return {}
                    return R()
            return super().post(url, json=json, data=data, headers=headers, timeout=timeout)

    c = Client(base_url="https://t", client_id="i", client_secret="s",
               catalog=load(), session=Flaky(), retries=0)
    out = c.call_batch("kline.query_bars", ["600519", "000001"], on_error="skip", limit=1)
    assert "600519" in out.results and "000001" in out.errors
    assert calls["n"] == 2


def test_call_batch_guards(cli):
    with pytest.raises(UsageError, match="no symbol parameter"):
        cli.call_batch("notice.query_recent", ["600519"])
    with pytest.raises(UsageError, match="in kwargs"):
        cli.call_batch("kline.query_bars", ["600519"], sym="600519")
    with pytest.raises(UsageError, match="on_error"):
        cli.call_batch("kline.query_bars", ["600519"], on_error="bogus")
    with pytest.raises(LimitError, match="exceeds the limit"):
        c = Client(base_url="https://t", client_id="i", client_secret="s",
                   catalog=load(), session=FakeSession(), max_limit=1)
        c.call_batch("kline.query_bars", ["600519", "000001"])
    assert cli.call_batch("kline.query_bars", []) == BatchResult()


def test_holdertrade_by_symbol_facade_cap(cli):
    """受控帽低于通用预检线的门面（_FACADE_LIMIT_CAPS）客户端先行拦下。

    holdertrade.by_symbol 服务端帽 200 < 通用线 500——200~500 区间此前直达服务端
    撞 INT 受控拒绝（网关映射 500 INTERNAL_ERROR），2026-11-30 生产实证会诱发
    平台 agent 短窗重试。帽内放行、显式关闭通用线（max_limit=None）不拦。
    """
    with pytest.raises(LimitError, match="exceeds the per-request cap 200"):
        cli.holdertrade.by_symbol("600519", limit=201)
    with pytest.raises(LimitError, match="holdertrade.by_date"):
        cli.holdertrade.by_symbol("600519", limit=500)  # 通用线不触发（500 不>500），帽拦
    n_before = len([x for x in cli.session.calls if not x["url"].endswith("/v1/oauth/token")])
    cli.holdertrade.by_symbol("600519", limit=200)  # 帽值放行，请求照发
    n_after = len([x for x in cli.session.calls if not x["url"].endswith("/v1/oauth/token")])
    assert n_after == n_before + 1
    c = Client(base_url="https://t", client_id="i", client_secret="s",
               catalog=load(), session=FakeSession(), max_limit=None)
    c.holdertrade.by_symbol("600519", limit=201)  # 显式关闭通用线：沿用服务端受控报错
    assert len([x for x in c.session.calls if not x["url"].endswith("/v1/oauth/token")]) == 1


# ---------------------------------------------------------------- 错误体系
def test_catalog_error_message_has_no_keyerror_quotes():
    err = CatalogError("未知函数 'x'", code="function")
    assert str(err) == "未知函数 'x'"



def test_error_hierarchy_and_exports():
    for cls in (AuthError, UsageError, LimitError, TransportError, ApiError, CatalogError):
        assert issubclass(cls, WmshareError)
        assert getattr(wmshare, cls.__name__) is cls
    assert issubclass(CatalogError, KeyError)   # 兼容既有 except KeyError
    assert issubclass(LimitError, WmshareError)


def test_error_codes(cli):
    with pytest.raises(LimitError) as ei:
        cli.call("kline.query_bars", sym="600519", limit=10_000)
    assert ei.value.code == "limit"
    with pytest.raises(UsageError) as ei:
        cli.call("kline.query_bars", sym="600519", bogus=1)
    assert ei.value.code == "params"
    with pytest.raises(CatalogError) as ei:
        cli.call("no.such_fn")
    assert ei.value.code == "function"
    with pytest.raises(CatalogError):
        cli.indicator.get("600519", "$NOT_REAL")


def test_indicator_syms_session_codes_local_intercept(cli):
    """syms 会话码（SYMS_SESSION_CODES）个股会话本地拦截，0 EC（2026-12-30 扩面）。

    公式体自由引用引擎内建 syms 变量的码（$ID_*_MEDIAN 族/$ID_NAME/$SYMS）
    经个股 eval 会话必服务端 400 EVAL_FAILED——本地 UsageError(code=scope_syms)
    前置拦截；get/metrics/with_asof 全路径覆盖，index 族既有 code 不变。
    """
    for code in ("$ID_PE_TTM_MEDIAN_LAST", "$ID_PB_TTM_MEDIAN", "$ID_NAME",
                 "$SYMS"):
        with pytest.raises(UsageError) as exc:
            cli.indicator.get("000568", code, with_asof=True)
        assert exc.value.code == "scope_syms"
        assert "syms 会话" in str(exc.value)
    # with_asof=False 同样拦（截图事故路径是 with_asof 模板，但 guard 在出网前）
    with pytest.raises(UsageError) as exc_plain:
        cli.indicator.get("000568", "$ID_PS_TTM_MEDIAN")
    assert exc_plain.value.code == "scope_syms"
    # 批量混搭：整包本地拦（服务端此形态单个 undefined 变量拖死整包）
    with pytest.raises(UsageError) as exc_batch:
        cli.indicator.metrics("000568", ["$PE_TTM_LAST", "$ID_PB_TTM_MEDIAN"])
    assert exc_batch.value.code == "scope_syms"
    assert "$ID_PB_TTM_MEDIAN" in str(exc_batch.value)
    # R5 既有面不变：index 族 code 保持 scope_index（不并入 syms 文案）
    with pytest.raises(UsageError) as exc_index:
        cli.indicator.get("000568", "$INDEX_AMOUNT_LAST")
    assert exc_index.value.code == "scope_index"
    assert "指数会话码" in str(exc_index.value)
    # 全程 0 网关请求
    assert not [x for x in cli.session.calls if x["url"].endswith("/xs/eval")]


def test_auth_error_for_partial_credentials():
    with pytest.raises(AuthError) as ei:
        Client(client_id="only")
    assert ei.value.code == "config"


def test_catalog_error_on_unknown_domain():
    cat = load()
    with pytest.raises(CatalogError):
        cat.domain("no.such.domain")


# ---------------------------------------------------------------- 目录检索
def test_catalog_search_and_groups():
    cat = load()
    fns = cat.search("query_bars", kind="function")
    assert any(x["name"] == "kline.query_bars" for x in fns)
    metrics = cat.search("市盈率", kind="metric", limit=5)
    assert metrics and all("code" in m for m in metrics)
    assert cat.search("   ") == []
    val = cat.metrics_in_group("valuation")
    # 组条目是 YAML 原始声明（code/cn/range），cat.metric 是「base + meta」合并视图；
    # 断言两者在 code/cn 上一致，而不是整字典相等（meta 还带 group/unit）。
    assert val and cat.metric(val[0]["code"])["code"] == val[0]["code"]
    assert cat.metric(val[0]["code"])["cn"] == val[0]["cn"]
    groups = cat.metric_groups()
    assert {g["id"] for g in groups} >= {"valuation", "dividend", "revenue_mix"}
    assert all(g["count"] > 0 for g in groups)
    with pytest.raises(CatalogError):
        cat.metrics_in_group("no_such_group")


def test_metric_lookup_is_indexed():
    cat = load()
    assert cat._metric_by_code["$PE_TTM_LAST"]["cn"] == "PE(TTM)"
    # 精选码的 metric() 返回 base 合并 meta 的新字典（不是同一个对象）；
    # 这里锁「同一码只索引一次、字段值来自 base」。
    merged = cat.metric("$PE_TTM_LAST")
    assert merged["code"] == cat._metric_by_code["$PE_TTM_LAST"]["code"]
    assert merged["cn"] == cat._metric_by_code["$PE_TTM_LAST"]["cn"]
    # 未进精选组的码：R6（2026-12-26）起合并 taxonomy/units 台账/锚点 →
    # 返回合并新 dict（小常量拷贝，仍是 O(1) 索引查找）；字段值仍来自 base
    bare = "$ACCOUNT_FIRM"
    assert cat.metric_meta(bare) is None
    merged_bare = cat.metric(bare)
    base_bare = cat._metric_by_code[bare]
    assert merged_bare["code"] == base_bare["code"]
    assert merged_bare["cn"] == base_bare["cn"]
    assert merged_bare["scope"] == "stock"
    assert merged_bare["anchor"] == "trade_date"  # period=snapshot → 交易日锚


# ---------------------------------------------------------------- 生命周期与 DataFrame
def test_context_manager_owns_only_internal_session():
    injected = FakeSession()
    with Client(base_url="https://t", client_id="i", client_secret="s",
                catalog=load(), session=injected) as c:
        assert c is not None
    assert injected.closed is False  # 注入 session 由调用方管理

    owned = FakeSession()
    c = Client(base_url="https://t", client_id="i", client_secret="s", catalog=load())
    c.session = owned
    with c:
        pass
    assert owned.closed is True


def test_df_on_list_interfaces(cli):
    """2.0 契约：门面行表默认 DataFrame；_raw=True 才是行数组。"""
    pd = pytest.importorskip("pandas")
    cli.session.result = [{"date": "2026-10-21", "close": 1.0}]
    df = cli.notice.list("600519")
    assert isinstance(df, pd.DataFrame) and list(df.columns) == ["date", "close"]
    raw = cli.notice.list("600519", _raw=True)
    assert isinstance(raw, list) and raw[0]["date"] == "2026-10-21"


# ---------------------------------------------------------------- 日期区间
def test_kline_range_filters_within_bounds(cli):
    cli.session.result = [
        {"date": "2026-09-30", "close": 1.0},
        {"date": "2026-09-01", "close": 2.0},
        {"date": "2026-08-31", "close": 3.0},
    ]
    out = cli.kline.bars("600519", begin="2026-09-01", end="2026-09-30")
    assert list(out["date"]) == ["2026-09-01", "2026-09-30"]  # 2.0 升序
    # 日 K 区间走锚点切片（窗口右端锚在 end），每片 ≤ max_limit（默认 500）
    assert 'kline.query_at_anchor("600519", 500, "2026-09-30")' \
        in last_ev(cli)["xs_lines"][0]


def test_moneyflow_range_filters(cli):
    cli.session.result = [{"date": "2026-09-30", "net_mf": 1},
                          {"date": "2026-08-01", "net_mf": 2}]
    out = cli.moneyflow.bars("600519", begin="2026-09-01", end="2026-09-30")
    assert list(out["date"]) == ["2026-09-30"]
    # 资金流区间与日 K 同款锚点切片（query_bars_anchor，窗口右端锚在 end）
    assert 'moneyflow.query_bars_anchor("600519", 500, "2026-09-30")' \
        in last_ev(cli)["xs_lines"][0]


def test_moneyflow_range_pagination_slices_until_covered():
    """资金流区间不传 n：锚点切片自动补齐（与 kline.bars 同款结构保证）。"""
    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(),
                 session=_SeqSession([
                     # 片1（锚 2026-09-30）：2 根（饱和），最早 06-01 > begin → 续切
                     [{"date": "2026-09-30", "net_mf": 1},
                      {"date": "2026-06-01", "net_mf": 2}],
                     # 片2（锚 2026-06-01）：含锚当日重复行 + 覆盖 begin → 停
                     [{"date": "2026-06-01", "net_mf": 2},
                      {"date": "2026-01-05", "net_mf": 3}],
                 ]), max_limit=2)
    out = cli.moneyflow.bars("600519", begin="2026-01-05", end="2026-09-30")
    assert list(out["date"]) == ["2026-01-05", "2026-06-01", "2026-09-30"]
    evals = [c for c in cli.session.calls if c["url"].endswith("/xs/eval")]
    assert len(evals) == 2
    assert 'moneyflow.query_bars_anchor("600519", 2, "2026-06-01")' \
        in evals[1]["json"]["xs_lines"][0]


def test_moneyflow_n_over_server_cap_raises():
    """moneyflow 单次行数上限 500（2026-11-16 单笔 5.15M EC 事故治理，2026-11-24 起
    script store_limit 无条件拒绝）：门面预检拦截并引导锚点分页，即使 max_limit 放开。"""
    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(), max_limit=None)
    with pytest.raises(LimitError) as ei:
        cli.moneyflow.bars("600519", n=501)
    msg = str(ei.value)
    assert "500" in msg and "begin=" in msg  # 上限值 + 分页引导


def test_moneyflow_range_slice_clamped_to_server_cap():
    """max_limit 调大只增加片数：moneyflow 锚点切片单片钳到服务端上限 500
    （服务端对单片 >500 无条件拒绝，2026-11-24 起）。"""
    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(), max_limit=2000,
                 session=_SeqSession([[{"date": "2026-09-30", "net_mf": 1},
                                       {"date": "2026-01-05", "net_mf": 2}]]))
    cli.session.result = [{"date": "2026-09-30", "net_mf": 1},
                          {"date": "2026-01-05", "net_mf": 2}]  # 不饱和 → 一片即停
    cli.moneyflow.bars("600519", begin="2026-01-05", end="2026-09-30")
    assert 'moneyflow.query_bars_anchor("600519", 500, "2026-09-30")' \
        in last_ev(cli)["xs_lines"][0]


def test_kline_n_over_server_cap_raises():
    """kline 单次窗口上限 1000（2026-11-24 起，script kline.store_window_limit）：
    门面预检拦截并引导 begin/end 区间分页；即使 max_limit=None 也拦。"""
    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(), max_limit=None)
    with pytest.raises(LimitError) as ei:
        cli.kline.bars("600519", n=1001)
    msg = str(ei.value)
    assert "1000" in msg and "begin=" in msg


def test_kline_n_at_cap_passes_precheck():
    """边界值 1000 不拦（放行到服务端）。"""
    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(), max_limit=None, session=FakeSession([]))
    cli.kline.bars("600519", n=1000)
    assert "kline.query_bars(" in last_ev(cli)["xs_lines"][0]


def test_cbond_n_param_is_caught_by_max_limit_fuse():
    """cbond 的 n 参数此前完全绕过通用保险丝（只认 limit/lim）——2026-11-24 修。
    直接走 client.call 验证保险丝本体（门面另有服务端上限预检会先命中）。"""
    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(), session=FakeSession())  # 默认 max_limit=500
    with pytest.raises(LimitError) as ei:
        cli.call("cbond.kline_window", code="113050", n=10**9)
    assert "n=" in str(ei.value) and "500" in str(ei.value)
    # 门面层：超大 n 先被服务端上限预检拦（消息带 1000）
    with pytest.raises(LimitError):
        cli.cbond.bars("113050", n=10**9)
    with pytest.raises(LimitError):
        cli.cbond.kline_window("113050", 10**9)


def test_cbond_n_over_server_cap_raises_even_without_max_limit():
    """cbond 服务端上限 1000：max_limit=None 时门面仍拦。"""
    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(), max_limit=None)
    with pytest.raises(LimitError) as ei:
        cli.cbond.bars("113050", n=1001)
    assert "1000" in str(ei.value)
    with pytest.raises(LimitError):
        cli.cbond.query("113050", limit=501)


def test_dividend_history_limit_over_server_cap_raises():
    """分红历史服务端上限 500（十年≈80 条）：门面预检拦截。"""
    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(), max_limit=None)
    with pytest.raises(LimitError) as ei:
        cli.dividend.history("600519", limit=501)
    assert "500" in str(ei.value)


class _SeqSession(FakeSession):
    """按调用次序依次返回不同结果（锚点切片用）。"""

    def __init__(self, results):
        super().__init__()
        self._results = list(results)

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        resp = super().post(url, json=json, data=data, headers=headers,
                            timeout=timeout)
        if url.endswith("/xs/eval"):
            self.result = self._results.pop(0) if self._results else self.result
        return resp


def test_kline_range_pagination_slices_until_covered():
    """区间不传 n：锚点切片自动补齐——覆盖 begin 即停、跨片去重、升序完整。"""
    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(),
                 session=_SeqSession([
                     # 片1（锚 2026-09-30）：2 根（饱和），最早 09-29 > begin → 续切
                     [{"date": "2026-09-30", "close": 1.0},
                      {"date": "2026-09-29", "close": 2.0}],
                     # 片2（锚 2026-09-29）：含锚当日重复行 + 已覆盖 begin → 停
                     [{"date": "2026-09-29", "close": 2.0},
                      {"date": "2026-08-01", "close": 3.0}],
                 ]), max_limit=2)
    out = cli.kline.bars("600519", begin="2026-08-01", end="2026-09-30")
    assert list(out["date"]) == ["2026-08-01", "2026-09-29", "2026-09-30"]
    evals = [c for c in cli.session.calls if c["url"].endswith("/xs/eval")]
    assert len(evals) == 2  # 两片，锚点前移
    assert 'kline.query_at_anchor("600519", 2, "2026-09-30")' \
        in evals[0]["json"]["xs_lines"][0]
    assert 'kline.query_at_anchor("600519", 2, "2026-09-29")' \
        in evals[1]["json"]["xs_lines"][0]


def test_kline_range_explicit_n_keeps_single_call(cli):
    """显式传 n=「区间内最近 n 根」语义：单次 query_bars，不补页（覆盖守护兜底）。"""
    cli.session.result = [{"date": "2026-09-30", "close": 1.0},
                          {"date": "2026-06-01", "close": 2.0}]
    out = cli.kline.bars("600519", n=2, begin="2026-07-01", end="2026-09-30")
    assert list(out["date"]) == ["2026-09-30"]  # 区间内最近 2 根 → 过滤后 1 根
    assert 'kline.query_bars("600519", 2)' in last_ev(cli)["xs_lines"][0]


def test_range_guards(cli):
    with pytest.raises(UsageError, match="同时提供"):
        cli.kline.bars("600519", begin="2026-01-01")
    with pytest.raises(UsageError, match="不能晚于"):
        cli.kline.bars("600519", begin="2026-09-30", end="2026-09-01")
    with pytest.raises(UsageError, match="YYYY-MM-DD"):
        cli.kline.bars("600519", begin="bad", end="2026-01-01")


def test_range_coverage_error_when_truncated(cli):
    cli.session.result = [{"date": "2026-09-30"}, {"date": "2026-09-29"}]
    with pytest.raises(LimitError, match="区间未被覆盖"):
        cli.kline.bars("600519", n=2, begin="2026-01-01", end="2026-09-30")


def test_dividend_history_normalized_and_ranged(cli):
    cli.session.result = [
        {"ex_div": "2026-06-26", "dps": 28.0, "total": 1, "announce": "2026-06-22"},
        {"ex_div": "2023-06-26", "dps": 20.0, "total": 1, "announce": "2023-06-22"},
    ]
    out = cli.dividend.history("600519", begin="2025-01-01", end="2026-12-31")
    assert len(out) == 1 and list(out["ex_div"]) == ["2026-06-26"]
    with pytest.raises(UsageError, match="_raw=True"):
        cli.dividend.history("600519", begin="2025-01-01", end="2026-01-01", _raw=True)


# ---------------------------------------------------------------- 窗口统计
def test_window_stats_counts_rows_by_ex_div(cli):
    from datetime import date, timedelta
    recent = (date.today() - timedelta(days=10)).isoformat()
    old = (date.today() - timedelta(days=2000)).isoformat()
    cli.session.result = {
        "rows": [{"ex_div": recent}, {"ex_div": old}, {"ex_div": recent}],
        "dps": 10.0, "total": 100.0,
    }
    st = cli.dividend.window_stats("600519", "3y")
    assert st["dps"] == 10.0 and st["total"] == 100.0 and st["count"] == 2
    # 窗口回显三键（2026-12-17）：window=入参、from_date=窗口起点、as_of=今日
    assert st["window"] == "3y"
    assert st["from_date"] == (date.today() - timedelta(days=1095)).isoformat()
    assert st["as_of"] == date.today().isoformat()


def test_window_stats_clamps_bonus_query_limit_to_server_cap():
    """Client(max_limit=1000) 是通用熔断线，不能透传给 bonus.query_list。

    已发 SDK 的旧 bug：window_stats 直接把 max_limit 塞进本地编排脚本，
    服务端 bonus.query_list 受控帽 500，因此 4.48.3 会在 eval 层报
    INVALID_REQUEST。这里守住编排层最终脚本只发 500。
    """
    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 max_limit=1000, catalog=load(), session=FakeSession({
                     "rows": [], "dps": 0.0, "total": 0.0,
                 }))
    st = cli.dividend.window_stats("600519", "3y")
    assert st["window"] == "3y"
    xs = last_ev(cli)["xs_lines"][0]
    assert 'bonus.query_list("600519", 500)' in xs
    assert "1000" not in xs


def test_window_token_validation(cli):
    with pytest.raises(UsageError, match="未知窗口"):
        cli.dividend.window_stats("600519", "10y")   # 上游会静默退化为 30 天
    with pytest.raises(UsageError, match="未知窗口"):
        cli.dividend.window_stats("600519", "2y")
    with pytest.raises(LimitError, match="超出支持范围"):
        cli.dividend.window_stats("600519", 2000)
    cli.session.result = {"rows": [], "dps": 0.0, "total": 0.0}
    assert cli.dividend.window_stats("600519", 30)["count"] == 0


def test_kline_range_uses_adj_anchor_when_adjusted():
    """复权区间走 query_at_anchor_adj（不带 volume_amount 不变量的同族函数）。"""
    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(), session=_SeqSession([
                     [{"date": "2026-03-02", "close": 10.0}],
                 ]))
    cli.kline.bars("600519", adj="qfq", begin="2026-01-01", end="2026-03-02")
    xs = last_ev(cli)["xs_lines"][0]
    assert 'kline.query_at_anchor_adj("600519", 500, "2026-03-02"' in xs


def test_kline_range_slices_for_index_symbols():
    """指数键同样切片（服务端 index_window_anchor 语义与个股一致）。"""
    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(), session=_SeqSession([
                     [{"date": "2026-09-30", "close": 3800.0},
                      {"date": "2026-09-29", "close": 3810.0}],
                     # 片2 覆盖到 begin 之前一根即停（锚点含当日 → 前移去重）
                     [{"date": "2026-08-03", "close": 3700.0},
                      {"date": "2026-07-30", "close": 3690.0}],
                 ]), max_limit=2)
    out = cli.kline.bars("000300.SH", begin="2026-08-01", end="2026-09-30")
    assert list(out["date"]) == ["2026-08-03", "2026-09-29", "2026-09-30"]
    evals = [c for c in cli.session.calls if c["url"].endswith("/xs/eval")]
    assert len(evals) == 2


def test_kline_range_anchor_stall_fails_fast():
    """服务端不按锚点收窄窗口时必须立刻停，不能重复切片白烧 100 次 EC。"""
    class _Stalled(FakeSession):
        """永远返回同一片（且占满一片）：模拟「anchor_date 被忽略」的病态实现。"""

        def post(self, url, json=None, data=None, headers=None, timeout=None):
            resp = super().post(url, json=json, data=data, headers=headers,
                                timeout=timeout)
            if url.endswith("/xs/eval"):
                self.result = [{"date": "2026-09-30", "close": 1.0},
                               {"date": "2026-09-29", "close": 1.0}]
            return resp

    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(), session=_Stalled(), max_limit=2)
    with pytest.raises(LimitError, match="锚点未前移"):
        cli.kline.bars("600519", begin="2020-01-01", end="2026-09-30")
    # 只在第 2 片就发现并停止（不是打满 100 片）
    assert len([c for c in cli.session.calls if c["url"].endswith("/xs/eval")]) == 2


def test_kline_range_slice_cap_raises_after_max_slices():
    """锚点正常前移但每片都只 1 行时，由片数上限兜底显式报错（不静默截断）。"""

    class _SlowForward(FakeSession):
        """锚点每次只前移一天（合法但不饱和）：100 片走不完 2020 起的区间。"""

        def post(self, url, json=None, data=None, headers=None, timeout=None):
            resp = super().post(url, json=json, data=data, headers=headers,
                                timeout=timeout)
            if url.endswith("/xs/eval"):
                from datetime import date, timedelta
                line = self.calls[-1]["json"]["xs_lines"][0]
                found = re.findall(r"\d{4}-\d{2}-\d{2}", line)
                d = date.fromisoformat(found[-1]) if found else date(2026, 9, 30)
                self.result = [{"date": d.isoformat(), "close": 1.0},
                               {"date": (d - timedelta(days=1)).isoformat(), "close": 1.0}]
            return resp

    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=load(), session=_SlowForward(), max_limit=2)
    with pytest.raises(LimitError, match="切了 100 片"):
        cli.kline.bars("600519", begin="2020-01-01", end="2026-09-30")
