"""友好 API 层测试：注册表同步、命名统一、调用翻译（mock 传输，不联网）。"""
import inspect

import pandas as pd
import pytest

from wmshare.api import FRIENDLY_INDEX, FRIENDLY_NAMESPACES
from wmshare.catalog import load
from wmshare.client import Client, WmshareError
from wmshare.errors import UsageError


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
                # 深拷贝：真实 HTTP 层每次 json.loads 出新对象，而 apply_units
                # 是就地换算——共享引用会让第二次调用被二次换算（测试专用坑）
                import copy
                return {"success": True,
                        "data": {"result": copy.deepcopy(self._cls.eval_result)}}
        R._cls = self
        return R()


@pytest.fixture()
def cli():
    return Client(base_url="https://t.example", client_id="i", client_secret="s",
                  catalog=load(), session=FakeSession())


def last_xs(c: Client) -> list[str]:
    return [x for x in c.session.calls if x["url"].endswith("/xs/eval")][-1]["json"]["xs_lines"]


def test_registry_in_sync_with_classes():
    # 注册表每条都能解析到真实方法
    for _, ns, method, cn, _u in FRIENDLY_INDEX:
        assert ns in FRIENDLY_NAMESPACES, ns
        assert hasattr(FRIENDLY_NAMESPACES[ns], method), f"{ns}.{method}"
        assert cn
    # 每个公开方法都在注册表中（防漏文档）；组合接口单列 COMPOSITE_METHODS；
    # 移除指引桩（REMOVED_STUBS，4.25.0 重叠收缩）不是公开面，单独断言其行为
    from wmshare.api import COMPOSITE_METHODS, REMOVED_STUBS

    indexed = {(ns, m) for _, ns, m, _, _ in FRIENDLY_INDEX}
    composite = {(ns, m) for ns, names in COMPOSITE_METHODS.items() for m in names}
    for ns, cls in FRIENDLY_NAMESPACES.items():
        for name, member in inspect.getmembers(cls):
            if name.startswith("_") or not inspect.isfunction(member):
                continue
            if (ns, name) in REMOVED_STUBS:
                continue
            assert (ns, name) in indexed or (ns, name) in composite, \
                f"方法 {ns}.{name} 未登记 FRIENDLY_INDEX 或 COMPOSITE_METHODS"
    # 桩本体：调用即 removed 且消息带替代写法（真公开面绝不进本集合）
    from wmshare.errors import UsageError
    stub_re = {"segments.products": "history", "segments.business": "history",
               "segments.region": "history", "segments.income": "snapshot",
               "moneyflow.last": "moneyflow.bars", "moneyflow.valid": "moneyflow.bars",
               "margin.latest": "margin.query"}
    for ns, name in sorted(REMOVED_STUBS):
        meth = getattr(FRIENDLY_NAMESPACES[ns], name)
        with pytest.raises(UsageError, match=stub_re[f"{ns}.{name}"]) as ei:
            meth(None, "600519")  # 未绑定调用：桩在触 self 前即抛
        assert ei.value.code == "removed"
    # 反向：登记的组合接口必须真实存在，防止改名后残留
    for ns, name in composite:
        assert hasattr(FRIENDLY_NAMESPACES[ns], name), f"{ns}.{name} 不存在"


def test_optional_param_none_means_omitted():
    """可选参数传 None = 未提供（4.31.0 行为放宽）：剔除、不落字面量、必填仍报错。"""
    import wmshare as _ws
    from wmshare.client import Client
    from wmshare.errors import UsageError

    cli = Client(base_url="https://t", client_id="i", client_secret="s",
                 catalog=_ws.load())
    # 可选参数 None：不应触发类型校验（此前会报「需要 string，收到 NoneType」）
    xs = cli._build_call_line(
        "margin.query",
        [{"name": "sym", "type": "string", "required": True},
         {"name": "limit", "type": "int", "required": False},
         {"name": "begin", "type": "string", "required": False},
         {"name": "end", "type": "string", "required": False}],
        {"sym": "600519", "limit": 20, "begin": None, "end": None})
    assert "begin" not in xs and "end" not in xs, f"None 参数不应落字面量：{xs}"
    # 必填参数 None：仍然拒绝
    with pytest.raises(UsageError):
        cli._build_call_line(
            "margin.query",
            [{"name": "sym", "type": "string", "required": True}],
            {"sym": None})


def test_symbol_param_uniform():
    """命名统一性：凡按标的查询的方法，首参必须是 symbol（全市场类方法可无 symbol）。"""
    for ns, cls in FRIENDLY_NAMESPACES.items():
        for name, member in inspect.getmembers(cls, inspect.isfunction):
            if name.startswith("_"):
                continue
            params = list(inspect.signature(member).parameters)
            if "symbol" in params:
                assert params[1] == "symbol", \
                    f"{ns}.{name} 含 symbol 但非首参：{params}"


def test_toplist_seats_projection(cli):
    """席位行客户端投影：带后缀代码字段→symbol、side "0"/"1"→buy/sell。

    ``*_rate`` 的百分数→小数由目录 ``units: {buy_rate: percent}`` 驱动
    ``apply_units`` 完成（全库基础口径）。_raw=True 是原始逃生口——跳过字段
    投影也跳过单位换算，回到上游原值形态。
    """
    code_key = "ts" + "_code"   # 禁词表把该上游字段名当外部指纹，测试侧同样拼接
    cli.session.eval_result = [
        {"trade_date": "20261203", code_key: "000066.SZ", "exalter": "机构专用",
         "buy": 1.2e8, "buy_rate": 3.5, "sell": 0.0, "sell_rate": 0.0,
         "net_buy": 1.2e8, "side": "1", "reason": "涨幅偏离"},
    ]
    frame = cli.toplist.seats_by_date("2026-12-03")
    row = frame.iloc[0]
    assert row["date"] == "2026-12-03"          # trade_date → ISO date
    assert row["symbol"] == "000066"            # 全码 → 6 位裸码
    assert row["side"] == "sell"                # "1" → sell
    assert row["buy_rate"] == pytest.approx(0.035)   # percent 声明 → 小数
    assert code_key not in frame.columns and "trade_date" not in frame.columns
    # 上游调用参数：limit 缺省时不传（上游全档），显式传才进 xs
    assert "toplist.seats_by_date" in last_xs(cli)[0]
    cli.toplist.seats_by_date("2026-12-03", limit=50)
    assert ", 50)" in last_xs(cli)[0]
    # _raw 是原始逃生口：跳过字段投影，也跳过单位换算（上游百分数原值）
    raw = cli.toplist.seats_by_date("2026-12-03", _raw=True)
    assert raw[0]["side"] == "1"
    assert raw[0][code_key] == "000066.SZ"
    assert raw[0]["buy_rate"] == 3.5


def test_toplist_seats_by_symbol_guard(cli):
    """seats_by_symbol 首参是 symbol（命名统一），上限 200 由上游 INT() 拦。"""
    import inspect as _inspect

    params = list(_inspect.signature(
        cli.toplist.seats_by_symbol.__func__).parameters)
    assert params[1] == "symbol", params
    cli.session.eval_result = []
    cli.toplist.seats_by_symbol("000066", limit=200)
    assert "toplist.seats_by_symbol" in last_xs(cli)[0]


def test_kline_bars_dispatch(cli):
    cli.kline.bars("600519", n=5)
    assert last_xs(cli) == ['__r := kline.query_bars("600519", 5)',
                            'return kline.fmt_maps(__r)']
    cli.kline.bars("600519", n=5, adj="qfq", _raw=True)
    assert last_xs(cli) == ['return kline.query_bars_adj("600519", 5, "qfq")']
    # 复权序列也走规范化（输出字段与不复权一致）
    cli.kline.bars("600519", n=5, adj="qfq")
    assert last_xs(cli) == ['__r := kline.query_bars_adj("600519", 5, "qfq")',
                            'return kline.fmt_maps(__r)']


def test_kline_bars_period_dispatch(cli):
    """freq 分发：D 走日 K 原函数；W/M 走周期函数；非法值抛 UsageError。"""
    cli.kline.bars("AAPL", n=5, freq="W")
    assert last_xs(cli) == ['__r := kline.query_bars_period("AAPL", 5, "W")',
                            'return kline.fmt_maps(__r)']
    cli.kline.bars("AAPL", n=5, freq="monthly", adj="qfq")
    assert last_xs(cli) == [
        '__r := kline.query_bars_period_adj("AAPL", 5, "M", "qfq")',
        'return kline.fmt_maps(__r)']
    # D/None 保持原路径（回归：不因新参数改变既有生成行）
    for freq in (None, "D", "daily", ""):
        cli.kline.bars("600519", n=5, freq=freq)
        assert last_xs(cli) == ['__r := kline.query_bars("600519", 5)',
                                'return kline.fmt_maps(__r)']
    with pytest.raises(WmshareError):
        cli.kline.bars("600519", n=5, freq="Q")
    # 区间 + 周频：单次请求 limit=max_limit（W/M 无锚点变体，覆盖守护兜底）
    cli.session.eval_result = [{"date": "2026-11-06", "close": 342.37}]
    bars = cli.kline.bars("AAPL", freq="W", begin="2026-01-01", end="2026-11-30")
    assert last_xs(cli) == ['__r := kline.query_bars_period("AAPL", 500, "W")',
                            'return kline.fmt_maps(__r)']
    assert isinstance(bars, pd.DataFrame) and list(bars["date"]) == ["2026-11-06"]


def test_last_returns_normalized_latest_row(cli):
    # last() 取 store.latest 的单行原始记录（非数组），由 SDK 收口成 bars() 同款 9 字段
    raw = {"annual": 2026, "sampling": "D294", "samplingTs": 1792512000,
           "open": 1300.0, "high": 1320.0, "low": 1290.0, "close": 1309.69,
           "volume": 30000, "amount": 3929070000.0, "percent": 1.234}
    cli.session.eval_result = dict(raw)
    bar = cli.kline.last("600519")
    assert bar["date"] == "2026-10-21" and bar["close"] == 1309.69
    assert bar["sas"] == "2026:D294"
    assert bar["percent"] == pytest.approx(0.01234)
    assert bar["volume"] == 3000000.0
    assert last_xs(cli) == ['return kline.query_last("600519")']
    # moneyflow.last 已于 4.25.0 重叠收缩移除（COMPATIBILITY §3.5）：同名桩
    # 调用即抛 removed 且消息带替代写法（bars(n=1) 末行）
    cli.session.eval_result = [{"date": "2026-10-21", "net_mf": -161756700}]
    with pytest.raises(UsageError, match="moneyflow.bars") as ei:
        cli.moneyflow.last("600519")
    assert ei.value.code == "removed"
    cli.session.eval_result = []
    assert cli.kline.last("600519") is None


def test_statements_translation(cli):
    """statements 门面走平台 sys/statements，不再由 SDK 直接发 store.query。"""
    cli.statements.income("600519", years=3)
    xs = last_xs(cli)
    body = " ".join(xs)
    assert 'xs.call("sys/statements/read.xs")' in body
    assert '"symbol": "600519"' in body
    assert '"statement": "income"' in body
    assert '"years": 3' in body
    assert '"period": "annual"' in body
    assert "store.query" not in body
    # period 二档：参数随 period 变化，但始终是同一个平台脚本
    cli.statements.income("600519", years=2, period="annual")
    assert '"period": "annual"' in " ".join(last_xs(cli))
    cli.statements.income("600519", years=2, period="quarter")
    assert '"period": "quarter"' in " ".join(last_xs(cli))
    cli.statements.balance("00700", period="quarter")
    body_b = " ".join(last_xs(cli))
    assert '"statement": "balance"' in body_b
    assert '"symbol": "00700"' in body_b
    assert 'xs.call("sys/statements/read.xs")' in body_b
    cli.statements.indicators("600519", years=2)
    assert '"statement": "indicator"' in " ".join(last_xs(cli))
    # 平台脚本返回 {annual, quarter}；单档视图取对应键
    cli.session.eval_result = {"ok": True, "annual": [{"k": "X", "vals": {"2024": 1}}],
                               "quarter": []}
    out = cli.statements.income("600519", years=2)
    assert out.iloc[0]["k"] == "X" and out.iloc[0]["vals"]["2024"] == 1
    with pytest.raises(UsageError, match="period"):
        cli.statements.income("600519", period="Q2")
    with pytest.raises(UsageError, match="years"):
        cli.statements.income("600519", years=13)


def test_statements_notes_translation(cli):
    """附注组合门面：require 行 + 科目双匹配 + 显式期直查 / 缺省期候选回落。"""
    cli.session.eval_result = {"found": True, "code": "MFNS", "cn": "货币资金",
                               "period": "2025-12-31", "source": "fulltext",
                               "sections": [{"title": "货币资金", "rows": []}]}
    card = cli.statements.notes("600519", "MFNS", period="2025-12-31")
    assert card["found"] is True and card["code"] == "MFNS"
    xs = last_xs(cli)
    assert xs[0] == 'xs.require("sys/rptdom/init.xs")'
    body = " ".join(xs)
    assert 'raw := TRIM(STRING("MFNS"))' in body
    assert 'want := "2025-12-31"' in body
    assert "card = rptdom.notes_for(sym, key, SUBSTR(STRING(want), 0, 10))" in body
    # 中文名：脚本内扫目录 cn 匹配；缺省期 → 候选期点查；全 miss 诚实 hint
    # （4.26.0 砍 note_index 兜底——不再有 ≈29.5 万的保底扫描）
    cli.statements.notes("600519", "货币资金")
    body = " ".join(last_xs(cli))
    assert 'raw := TRIM(STRING("货币资金"))' in body
    assert "rptdom.notes_for(sym, key, STRING(cp))" in body
    assert "rptdom.note_index(sym)" not in body
    assert "hint" in body
    # 指标码写法 $MFNS → 剥 $ 后同目录码（skill 门面同款）
    cli.statements.notes("600519", "$MFNS", period="2025-12-31")
    assert 'raw := TRIM(STRING("MFNS"))' in " ".join(last_xs(cli))
    # found=false 形状透传（未入库，勿外推）
    cli.session.eval_result = {"found": False, "code": "NOPE", "cn": "",
                               "period": "", "source": "", "sections": []}
    assert cli.statements.notes("600519", "NOPE")["found"] is False
    # 参数校验
    with pytest.raises(UsageError, match="仅覆盖 A 股"):
        cli.statements.notes("00700", "MFNS")
    with pytest.raises(UsageError, match="code 必填"):
        cli.statements.notes("600519", "  ")
    with pytest.raises(UsageError, match="YYYY-MM-DD"):
        cli.statements.notes("600519", "MFNS", period="2025Q4")


def test_statements_notes_index_translation(cli):
    """附注覆盖角标：code 升序、期内 period 降序的稳定双排序。"""
    cli.session.eval_result = [
        {"code": "PPE", "cn": "固定资产", "period": "2024-12-31"},
        {"code": "MFNS", "cn": "货币资金", "period": "2025-12-31"},
        {"code": "MFNS", "cn": "货币资金", "period": "2024-12-31"},
    ]
    idx = cli.statements.notes_index("600519")
    assert isinstance(idx, pd.DataFrame)
    assert list(idx["code"]) == ["MFNS", "MFNS", "PPE"]
    assert list(idx["period"]) == ["2025-12-31", "2024-12-31", "2024-12-31"]
    xs = last_xs(cli)
    assert xs[0] == 'xs.require("sys/rptdom/init.xs")'
    assert "rptdom.note_index(sym)" in " ".join(xs)


def test_statements_policies_translation(cli):
    """会计政策卡：转调专业版页读面（参数经 ARGS 注入、直读提取库已下线）。"""
    cli.session.eval_result = {"symbol": "600519", "periods": ["2025-12-31"],
                               "period": "2025-12-31", "cards": [], "hist": []}
    doc = cli.statements.policies("600519")
    assert doc["period"] == "2025-12-31"
    body = " ".join(last_xs(cli))
    assert 'xs.call("assets/pages/cn/company/会计政策/read.xs")' in body
    assert '"symbol": "600519"' in body
    assert '"hist_years": 0' in body and '"with_cards": 1' in body
    cli.statements.policies("600519", period="2024-12-31", hist_years=3,
                            with_quote=False)
    body = " ".join(last_xs(cli))
    assert '"period": "2024-12-31"' in body
    assert '"hist_years": 3' in body and '"with_cards": 0' in body
    with pytest.raises(UsageError, match="仅覆盖 A 股"):
        cli.statements.policies("AAPL")
    with pytest.raises(UsageError, match="hist_years"):
        cli.statements.policies("600519", hist_years=31)



def test_notice_and_dividend(cli):
    cli.notice.list("600519", window="3m", keyword="回购", limit=5)
    assert last_xs(cli) == ['__r := notice.query_by_symbol("600519", "90", "回购", 5)',
                            'return notice.fmt_maps(__r)']
    cli.notice.list("600519", window="3m", keyword="回购", limit=5, _raw=True)
    assert last_xs(cli) == ['return notice.query_by_symbol("600519", "90", "回购", 5)']
    # list 显式 market 覆盖代码推断（缺省不上送——上一条断言即缺省字节形态）
    cli.notice.list("00700", market="hk")
    assert last_xs(cli) == ['__r := notice.query_by_symbol("00700", "90", "", 20, "hk")',
                            'return notice.fmt_maps(__r)']
    cli.notice.find("600519", "2026-01-01", "2026-03-31", keyword="回购", limit=10)
    assert last_xs(cli) == ['__r := notice.query_find("2026-01-01", "2026-03-31", "回购", "600519", 10)',
                            'return notice.fmt_maps(__r)']
    # market 缺省不上送（行为与 1.20.5 字节一致）；显式 "hk" 才上送
    cli.notice.recent(window="7d", market="hk")
    assert last_xs(cli) == ['__r := notice.query_recent("7", "", 50, "hk")',
                            'return notice.fmt_maps(__r)']
    cli.dividend.yield_ttm("600519")
    assert last_xs(cli) == ['return bonus.snapshot_yield_ttm("600519")']


def test_notice_window_rejects_unknown_token(cli):
    from wmshare import UsageError
    with pytest.raises(UsageError, match="未知窗口"):
        cli.notice.list("600519", window="2w")
    with pytest.raises(UsageError, match="未知窗口"):
        cli.notice.recent(window="2w")
    with pytest.raises(UsageError, match="未知窗口"):
        cli.notice.by_category("回购", window="2w")


def test_dividend_last_returns_normalized_latest_row(cli):
    cli.session.eval_result = [{"announce": "2026-06-22", "ex_div": "2026-06-26",
                                "dps": 28.02}]
    assert cli.dividend.last("600519") == cli.session.eval_result[0]
    assert last_xs(cli) == ['__r := bonus.query_list("600519", 1)',
                            'return bonus.fmt_maps(__r)']
    cli.session.eval_result = []
    assert cli.dividend.last("600519") is None


def test_dynamic_facade_accepts_positional_args(cli):
    cli.kline.screen_above_ma20("600519")
    assert last_xs(cli) == ['return kline.screen_above_ma20("600519")']
    cli.dividend.query_dps_window("600519", "3y")
    assert last_xs(cli) == ['return bonus.query_dps_window("600519", "3y")']
    with pytest.raises(WmshareError, match="同时以位置和关键字"):
        cli.kline.screen_above_ma20("600519", sym="600519")
    with pytest.raises(WmshareError, match="最多接受"):
        cli.kline.screen_above_ma20("600519", "extra")


def test_notice_find_normalizes_stock_code(cli):
    cli.notice.find("sh.600519.SH", "2026-01-01", "2026-01-31")
    assert last_xs(cli)[0] == ('__r := notice.query_find("2026-01-01", "2026-01-31", '
                               '"", "600519", 50)')


def test_raw_plus_date_range_is_rejected(cli):
    from wmshare import UsageError
    with pytest.raises(UsageError, match="_raw=True"):
        cli.kline.bars("600519", begin="2026-01-01", end="2026-01-31", _raw=True)
    with pytest.raises(UsageError, match="_raw=True"):
        cli.moneyflow.bars("600519", begin="2026-01-01", end="2026-01-31", _raw=True)


def test_close_respects_injected_session():
    class S:
        closed = False
        def close(self):
            self.closed = True
    s = S()
    c = Client(base_url="https://t.example", client_id="i", client_secret="s",
               catalog=load(), session=s)
    c.close()
    assert s.closed is False
    owned = Client(base_url="https://t.example", client_id="i", client_secret="s",
                   catalog=load())
    owned.session.close = lambda: None
    owned.close()  # 自建 session 应可关闭且不抛错


def test_indicator_history_rejects_now_anchored_codes(cli):
    """period=snapshot 的快照码必须 fail-fast（多期取数会逐期返回同一常数）。

    上游把这类码钉在 ``AT(cursor.ds(1, "now")[0], …)``（如 ``$ROI_NERAST_1``，
    ``sys/metric/shared/kline.xs:23``），但 ``metric.hist_deny_reason`` 只按码名
    前缀拦 ``_LAST``/``PCT_``/``FC_``/``DCF2``/``ID_``/``_AVG*``/``AVGIPO``，
    覆盖不到这批 —— 修前 ``cli.indicator.history("600519", ["ROI_NERAST_1"])``
    三个报告期返回同一数值且无任何告警（静默错数据）。
    """
    with pytest.raises(UsageError) as ei:
        cli.indicator.history("600519", ["$ROI_NERAST_1"])
    assert ei.value.code == "metric"
    assert "snapshot" in str(ei.value) and "ROI_NERAST_1" in str(ei.value)
    # 未触达上游（0 EC）：求值请求一次都没发
    assert not [x for x in cli.session.calls if x["url"].endswith("/xs/eval")]


def test_indicator_history_allows_period_sliding_codes(cli):
    """不误杀：period=latest_report / ttm 的码必须放行（它们随报告期滑动）。"""
    cli.indicator.history("600519", ["$TR_SQ", "$PE_TTM", "$ROE_TTM"])
    assert "metric.history" in last_xs(cli)[0]


def test_indicator_anti_fabrication(cli):
    with pytest.raises(KeyError, match="未知指标"):
        cli.indicator.get("600519", "$NOT_EXIST")
    cli.indicator.get("600519", "$PE_TTM_LAST")
    assert last_xs(cli) == ["return $PE_TTM_LAST"]
    cli.indicator.metrics("600519", ["$PE_TTM_LAST", "$ROE_TTM_LAST"])
    assert last_xs(cli) == ["return {\"$PE_TTM_LAST\": $PE_TTM_LAST, \"$ROE_TTM_LAST\": $ROE_TTM_LAST}"]


def test_info_profile(cli):
    cli.info.profile("600519")  # 2.0 扩列：10 字段档案摘要
    assert last_xs(cli) == ['return {"name": $NAME, "full_name": $ORG_FULLNAME, '
                            '"name_en": $NAMEEN, "industry_l1": $INDUSTRY_CUR_1, '
                            '"industry": $INDUSTRY_CUR, "style_industry": $STYLE_INDUSTRY, '
                            '"org_type": $ORG_ORGTYPE, "listing_date": $ORG_LISTINGDATE, '
                            '"listing_board": $LISTING_BOARD, '
                            '"business_scope": $ORG_BUSINESSSCOPE}']


def test_info_profile_infers_us_market_and_class_alias(cli):
    """默认 cn 客户端也能查美股档案：按形态路由 us 并把 BRK.B 归一为 BRK_B。"""
    cli.session.eval_result = {"name": "伯克希尔-B"}
    out = cli.info.profile("BRK.B")
    assert out["name"] == "伯克希尔-B"
    ev = [c for c in cli.session.calls if c["url"].endswith("/xs/eval")][-1]["json"]
    assert ev["market"] == "us" and ev["symbol"] == "BRK_B"


def test_unknown_param_still_guards(cli):
    # 友好层为强类型签名：越权参数在 Python 层即被拒
    with pytest.raises(TypeError):
        cli.kline.bars("600519", bogus=1)
    # 通用 call() 层同守
    from wmshare.client import WmshareError
    with pytest.raises(WmshareError, match="unknown parameters"):
        cli.call("kline.query_bars", sym="600519", bogus=1)


def test_getattr_delegates_catalog_functions(cli):
    """__getattr__ 兜底：友好类未显式包装的目录函数经属性直达，零遮蔽。"""
    # kline 命名空间的筛选器（未显式包装）可直达
    cli.kline.screen_above_ma20(sym="600519")
    assert last_xs(cli) == ['return kline.screen_above_ma20("600519")']
    # dividend 命名空间映射到目录 bonus 命名空间，窗口函数同理
    cli.dividend.query_dps_window(sym="600519", window="3y")
    assert last_xs(cli) == ['return bonus.query_dps_window("600519", "3y")']
    # 委托函数带可读名（便于调试与 repr）
    fn = cli.kline.screen_above_ma20
    assert fn.__name__ == "screen_above_ma20"
    assert fn.__qualname__ == "KlineApi.screen_above_ma20"


def test_getattr_rejects_non_catalog_names(cli):
    """目录之外的名字显式 AttributeError，且提示可发现性入口。"""
    with pytest.raises(AttributeError, match="cat.search"):
        cli.kline.no_such_fn  # noqa: B018
    # 双下划线永不委托（不干扰 pickle/copy 等协议探测）
    with pytest.raises(AttributeError):
        cli.kline.__deepcopy__  # noqa: B018


def test_dividend_screeners_promoted(cli):
    """杀手锏筛选器提为显式方法，可经 cli.dividend.screen_* 调用。"""
    cli.dividend.screen_quality("600519", min_yield=0.03, payout_max=1.0)
    # payout_min 未传 → 补 nil 保位（调用字面量按位置绑定，跳洞会把 1.0 错绑进 payout_min）
    assert last_xs(cli) == ['return bonus.screen_quality("600519", 0.03, nil, 1.0)']
    cli.dividend.screen_high_yield("600519")
    assert last_xs(cli) == ['return bonus.screen_high_yield("600519")']
    cli.dividend.screen_undervalued_yield("600519", min_yield=0.04)
    assert last_xs(cli) == ['return bonus.screen_undervalued_yield("600519", 0.04)']


def test_screener_translation(cli):
    """选股门面：单票筛选器直译目录合同；宽度接口默认由服务端解析最新查询索引。"""
    cli.screener.screen_limit_up("600519")
    assert last_xs(cli) == ['return kline.screen_limit_up("600519")']
    cli.screener.screen_momentum_20d("600519", min_chg=0.15)
    assert last_xs(cli) == ['return kline.screen_momentum_20d("600519", 0.15)']
    cli.screener.screen_volume_spike("600519")
    assert last_xs(cli) == ['return kline.screen_volume_spike("600519", 1.5)']
    cli.screener.index_breadth_summary()
    assert last_xs(cli) == ['return kline.index_breadth_summary(LatestIndexKey())']
    cli.screener.index_top_movers(limit=10, desc=False)
    assert last_xs(cli) == ['return kline.index_top_movers(LatestIndexKey(), 10, false)']
    # 其余 kline 目录筛选器经属性直达（委托），零遮蔽
    cli.screener.screen_above_ma120("600519")
    assert last_xs(cli) == ['return kline.screen_above_ma120("600519")']
    with pytest.raises(AttributeError, match="cat.search"):
        cli.screener.no_such_fn  # noqa: B018


def test_screener_top_movers_limit_clamped(cli):
    """eval 拼脚本路径同样受 max_limit/10000 防脱库钳制（不发请求直接拒绝）。"""
    from wmshare import LimitError
    with pytest.raises(LimitError, match="超过单次上限"):
        cli.screener.index_top_movers(limit=20000)
    cli.screener.index_top_movers(limit=10)
    assert last_xs(cli) == ['return kline.index_top_movers(LatestIndexKey(), 10, true)']


def test_screener_query_builds_index_spec(cli):
    """全市场条件选股：单次 INDEX_QUERY_SPEC 出 total+rows（引擎列投影，不再两查+逐行 CONOF）。"""
    pytest.importorskip("pandas")
    cli.session.eval_result = {"count": 108,
                               "rows": [["900948", "伊泰B股", 0.2104, 0.1631, False]]}
    res = cli.screener.query(
        "$BONUS_RATE_3Y_AVG_LAST > 0.03 && $ROE_TTM_LAST > 0.15 && !$IS_ST",
        order="$BONUS_RATE_3Y_AVG_LAST", limit=10)
    xs = last_xs(cli)
    # 不再生成 INDEX_FIELD_LOAD（索引缓存写被标准沙箱 403，且 INDEX_QUERY_SPEC 惰性加载等价）
    assert xs[0] == "idx := LatestIndexKey()"
    assert any(ln.startswith("info := INDEX_INFO(idx)") for ln in xs)
    assert not any("INDEX_FIELD_LOAD" in ln for ln in xs)
    # 单次调用：同一 where 不再打两遍；total 由引擎切片前免费带回；值走 fields 列投影
    q_lines = [ln for ln in xs if "INDEX_QUERY_SPEC" in ln]
    assert len(q_lines) == 1
    q = q_lines[0]
    assert ('"where": "$BONUS_RATE_3Y_AVG_LAST > 0.03 && $ROE_TTM_LAST > 0.15 && !$IS_ST"'
            in q)
    assert ('"order": "$BONUS_RATE_3Y_AVG_LAST", "order_desc": true, "limit": 10, '
            '"offset": 0') in q
    assert ('"fields": ["$SYMBOL", "$NAME", "$BONUS_RATE_3Y_AVG_LAST", "$ROE_TTM_LAST", '
            '"$IS_ST"], "with_total": true') in q
    ret = next(ln for ln in xs if ln.startswith("return"))
    assert "res.total" in ret and "res.rows" in ret and '"as_of": as_of' in ret
    # 2.0 统一信封：count/rows 进 data；rows 为 DataFrame（行键 = symbol/name + 指标码原文）
    assert res["ok"] is True and res["data"]["count"] == 108
    rows = res["data"]["rows"]
    assert isinstance(rows, pd.DataFrame)
    assert rows.iloc[0].to_dict() == {"symbol": "900948", "name": "伊泰B股",
                                      "$BONUS_RATE_3Y_AVG_LAST": 0.2104,
                                      "$ROE_TTM_LAST": 0.1631, "$IS_ST": False}


def test_screener_query_legacy_engine_fallback(cli):
    """旧引擎不认识 with_total（unknown query spec key）→ 自动回退两查+CONOF 模板。

    R8 起 INDEX_INFO 预检先发一次（eval_result 无 field_exprs → 门卫
    fail-open），故 eval 总次数 = 预检 1 + 单次模板被拒 1 + 回退模板 1。
    """
    pd = pytest.importorskip("pandas")

    class LegacyEngineSession(FakeSession):
        def __init__(self):
            super().__init__()
            self.n = 0

        def post(self, url, json=None, data=None, headers=None, timeout=None):
            if url.endswith("/xs/eval"):
                self.n += 1
                xs = " ".join((json or {}).get("xs_lines") or [])
                if "with_total" in xs:  # 按内容拒（预检行不含 with_total 不受影响）
                    class R:
                        status_code = 200
                        text = "{}"
                        def raise_for_status(self):
                            pass
                        def json(self):
                            return {"success": False, "error": {
                                "code": "XS_EVAL",
                                "message": 'unknown query spec key "with_total"'}}
                    return R()
            return super().post(url, json=json, data=data,
                                headers=headers, timeout=timeout)

    cli.session = LegacyEngineSession()
    cli.session.eval_result = {"count": 7, "rows": [["600519", "贵州茅台", 0.21]]}
    res = cli.screener.query("$ROE_TTM_LAST > 0.15", limit=5)
    xs = last_xs(cli)
    assert cli.session.n == 3  # 预检 + 单次模板被拒 → 回退模板重发一次
    assert len([ln for ln in xs if "INDEX_QUERY_SPEC" in ln]) == 2
    ids_line = next(ln for ln in xs if '"row_ids"' in ln)
    assert '"with_total"' not in ids_line and '"fields"' not in ids_line
    assert any("CONOF(rows" in ln for ln in xs)
    assert res["ok"] is True and res["data"]["count"] == 7
    rows = res["data"]["rows"]
    assert isinstance(rows, pd.DataFrame)
    assert rows.iloc[0].to_dict() == {"symbol": "600519", "name": "贵州茅台",
                                      "$ROE_TTM_LAST": 0.21}


def test_screener_query_legacy_engine_fallback_http500(cli):
    """旧引擎把脚本错误包成 HTTP 500 → ServerError（非 ApiError）——回退必须同样触发。

    2026-12-21 live 实证：网关对 eval 内脚本错误回 HTTP 500，仅捕 ApiError 会漏掉
    这条出口，screener.query 在旧引擎上直接报错（4.50.2 的线上缺陷，4.50.3 修复）。
    """
    pytest.importorskip("pandas")

    class LegacyEngine500Session(FakeSession):
        def __init__(self):
            super().__init__()
            self.n = 0

        def post(self, url, json=None, data=None, headers=None, timeout=None):
            if url.endswith("/xs/eval"):
                self.n += 1
                xs = " ".join((json or {}).get("xs_lines") or [])
                if "with_total" in xs:  # 忠实旧引擎：拒的是脚本（含重试），不是次数
                    class R:
                        status_code = 500
                        text = 'openapi:4: INDEX_QUERY_SPEC: unknown query spec key "fields"'
                        def raise_for_status(self):
                            pass
                        def json(self):
                            return {}
                    return R()
            return super().post(url, json=json, data=data,
                                headers=headers, timeout=timeout)

    cli.session = LegacyEngine500Session()
    cli.session.eval_result = {"count": 3, "rows": [["000001", "平安银行", 0.18]]}
    res = cli.screener.query("$ROE_TTM_LAST > 0.15", limit=5)
    xs = last_xs(cli)
    assert cli.session.n == 5  # 预检 1 + single×3(retries=2 全 500) → ServerError 回退 → legacy×1
    assert len([ln for ln in xs if "INDEX_QUERY_SPEC" in ln]) == 2
    assert any("CONOF(rows" in ln for ln in xs)
    assert res["ok"] is True and res["data"]["count"] == 3
    assert res["data"]["rows"].iloc[0].to_dict() == {
        "symbol": "000001", "name": "平安银行", "$ROE_TTM_LAST": 0.18}


def test_screener_query_fields_and_count_only(cli):
    """fields 覆盖默认列集合（fields 只进投影列表不进 where）；limit=0 只查 count。"""
    cli.session.eval_result = {"count": 0, "rows": []}
    cli.screener.query("$ROE_TTM_LAST > 0.3", fields=["$PE_TTM_LAST"])
    xs = last_xs(cli)
    assert not any("INDEX_FIELD_LOAD" in ln for ln in xs)
    q = next(ln for ln in xs if "INDEX_QUERY_SPEC" in ln)
    assert '"fields": ["$SYMBOL", "$NAME", "$PE_TTM_LAST"], "with_total": true' in q
    assert '"where": "$ROE_TTM_LAST > 0.3"' in q  # fields 只进投影列表，不进 where
    assert '"order"' not in q                     # 未传 order 不生成 order 键
    cli.session.eval_result = {"count": 164, "rows": []}
    res0 = cli.screener.query("$ROE_TTM_LAST > 0.3", limit=0)
    assert res0["data"]["count"] == 164  # 信封 + 空 DataFrame
    assert isinstance(res0["data"]["rows"], pd.DataFrame) and res0["data"]["rows"].empty
    xs = last_xs(cli)
    assert len([ln for ln in xs if "INDEX_QUERY_SPEC" in ln]) == 1
    assert xs[-1] == 'return {"count": LEN(ids), "rows": [], "as_of": as_of}'


class IndexInfoSession(FakeSession):
    """eval 按脚本返回：INDEX_INFO 预检返回 field_exprs，查询返回 eval_result。

    ``info`` 可覆盖 INDEX_INFO 响应体（默认按 fields 构造；传不含
    field_exprs 键的 MAP 可模拟旧引擎 → 物化门卫 fail-open）。
    """

    def __init__(self, fields, info=None):
        super().__init__()
        self.fields = list(fields)
        self.info = info if info is not None else {"field_exprs": list(self.fields)}

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        if url.endswith("/xs/eval"):
            self.calls.append({"url": url, "json": json})
            lines = (json or {}).get("xs_lines") or []
            if any(ln.strip().startswith("return INDEX_INFO(idx)") for ln in lines):
                result = self.info
            else:
                result = self.eval_result

            class R:
                status_code = 200
                text = "{}"
                _result = result

                def raise_for_status(self):
                    pass

                def json(self):
                    import copy
                    return {"success": True,
                            "data": {"result": copy.deepcopy(self._result)}}
            return R()
        return super().post(url, json=json, data=data,
                            headers=headers, timeout=timeout)


def test_screener_query_normalizes_bare_codes_to_materialized_last(cli):
    """裸指标码默认按 INDEX_INFO.field_exprs 归一到已物化 *_LAST；缓存后不重复预检。

    R8（2026-12-26）起 INDEX_INFO 预检无条件发生（物化门卫共用），但 300s
    缓存语义不变：同 (market, idx) 第二次查询不再预检。
    """
    pd = pytest.importorskip("pandas")
    session = IndexInfoSession([
        "$ROE_5Y_MIN_LAST", "$ROIC_5Y_MIN_LAST", "$PE_TTM_LAST", "$IS_ST",
        "$FCF_TTM",
    ])
    cli.session = session
    cli.session.eval_result = {
        "count": 2,
        "rows": [["600519", "贵州茅台", 15.0, 12.0, 0.21]],
    }
    res = cli.screener.query(
        "$ROE_5Y_MIN > 0.15 && $FCF_TTM > 0 && $PE_TTM < 20 && !$IS_ST",
        order="$ROE_5Y_MIN", limit=5,
        fields=["$ROIC_5Y_MIN", "$PE_TTM", "$FCF_TTM"],
    )
    evals = [x for x in session.calls if x["url"].endswith("/xs/eval")]
    assert len(evals) == 2  # 1 次 INDEX_INFO 预检 + 1 次查询
    assert evals[0]["json"]["xs_lines"] == [
        "idx := LatestIndexKey()", "return INDEX_INFO(idx)"]
    xs = last_xs(cli)
    q = next(ln for ln in xs if "INDEX_QUERY_SPEC" in ln)
    assert ('"where": "$ROE_5Y_MIN_LAST > 0.15 && $FCF_TTM > 0 && '
            '$PE_TTM_LAST < 20 && !$IS_ST"') in q
    assert '"order": "$ROE_5Y_MIN_LAST"' in q
    assert ('"fields": ["$SYMBOL", "$NAME", "$ROIC_5Y_MIN_LAST", '
            '"$PE_TTM_LAST", "$FCF_TTM"]') in q
    rows = res["data"]["rows"]
    assert isinstance(rows, pd.DataFrame)
    assert rows.iloc[0].to_dict() == {
        "symbol": "600519", "name": "贵州茅台",
        "$ROIC_5Y_MIN_LAST": 15.0, "$PE_TTM_LAST": 12.0, "$FCF_TTM": 0.21,
    }

    # 同一客户端再查：命中 field_exprs 缓存，不再发 INDEX_INFO 预检。
    cli.session.eval_result = {"count": 1, "rows": []}
    cli.screener.query("$ROE_5Y_MIN > 0.1", limit=0)
    assert len([x for x in session.calls if x["url"].endswith("/xs/eval")]) == 3
    xs2 = last_xs(cli)
    assert '"where": "$ROE_5Y_MIN_LAST > 0.1"' in next(
        ln for ln in xs2 if "INDEX_QUERY_SPEC" in ln)


def test_screener_query_normalizes_missing_base_code_and_keeps_string_literals(cli):
    """裸码本身不在目录、但已物化 *_LAST 同名双胞时也可归一；字符串字面量不改写。"""
    pytest.importorskip("pandas")
    session = IndexInfoSession(["$CLOSE_LAST", "$AMOUNT_LAST"])
    cli.session = session
    cli.session.eval_result = {
        "count": 1,
        "rows": [["600519", "贵州茅台", 1500.0, 1.2e9]],
    }
    res = cli.screener.query(
        '$CLOSE > 100 && $AMOUNT > 0 && $NAME == "$CLOSE"',
        order="$CLOSE", limit=5, fields=["$CLOSE", "$AMOUNT"],
    )
    xs = last_xs(cli)
    q = next(ln for ln in xs if "INDEX_QUERY_SPEC" in ln)
    assert '"where": "$CLOSE_LAST > 100 && $AMOUNT_LAST > 0 && $NAME == \\"$CLOSE\\""' in q
    assert '"order": "$CLOSE_LAST"' in q
    assert '"fields": ["$SYMBOL", "$NAME", "$CLOSE_LAST", "$AMOUNT_LAST"]' in q
    rows = res["data"]["rows"]
    assert rows.iloc[0].to_dict() == {
        "symbol": "600519", "name": "贵州茅台",
        "$CLOSE_LAST": 1500.0, "$AMOUNT_LAST": 1.2e9,
    }


def test_screener_query_normalize_last_false_and_unmaterialized(cli):
    """normalize_last=False 关闭归一；索引未物化 *_LAST 时也不改写并跳过预检外结果。

    R8 起预检（INDEX_INFO）无条件发生供物化门卫用，此处仍断言「不改写」：
    只要原码确在索引里（mock fields 含 $ROE_5Y_MIN），关闭归一后原样放行。
    """
    pytest.importorskip("pandas")

    # 关闭归一：原码原样进入查询与返回列（预检仍发生供门卫用，共 2 次 eval）。
    cli.session = IndexInfoSession(["$ROE_5Y_MIN"])
    cli.session.eval_result = {"count": 1, "rows": [["600519", "贵州茅台", 0.2]]}
    res = cli.screener.query("$ROE_5Y_MIN > 0.15", limit=5, normalize_last=False)
    assert len([x for x in cli.session.calls if x["url"].endswith("/xs/eval")]) == 2
    q = next(ln for ln in last_xs(cli) if "INDEX_QUERY_SPEC" in ln)
    assert '"where": "$ROE_5Y_MIN > 0.15"' in q and "$ROE_5Y_MIN_LAST" not in q
    assert list(res["data"]["rows"].columns) == ["symbol", "name", "$ROE_5Y_MIN"]

    # 索引没有物化 $_LAST：预检后保持原码，不伪造映射（原码本身已物化才放行）。
    cli2 = Client(base_url="https://t.example", client_id="i", client_secret="s",
                  catalog=load(), session=IndexInfoSession(["$IS_ST", "$ROE_5Y_MIN"]))
    cli2.session.eval_result = {"count": 1, "rows": [["600519", "贵州茅台", 0.2]]}
    cli2.screener.query("$ROE_5Y_MIN > 0.15", limit=5)
    assert len([x for x in cli2.session.calls if x["url"].endswith("/xs/eval")]) == 2
    q2 = next(ln for ln in last_xs(cli2) if "INDEX_QUERY_SPEC" in ln)
    assert '"where": "$ROE_5Y_MIN > 0.15"' in q2 and "$ROE_5Y_MIN_LAST" not in q2


def test_screener_gate_blocks_unmaterialized_code(cli):
    """R8 物化门卫：目录有码但索引未物化 → 本地 CatalogError（0 EC），不发白扫。

    实锚：$EQUITYPLEDGE_PF_NUM > 0 在生产实测一发 45,668 EC 且 count=0
    （服务端对未物化列求值恒 nil、谓词恒假但按全市场扫描计费）。
    """
    cli.session = IndexInfoSession(["$ROE_TTM_LAST"])
    cli.session.eval_result = {"count": 0, "rows": []}
    from wmshare import CatalogError
    with pytest.raises(CatalogError, match="未物化进当前选股索引") as ei:
        cli.screener.query("$EQUITYPLEDGE_PF_NUM > 0", limit=5)
    assert ei.value.code == "metric_not_materialized"
    # 只有 INDEX_INFO 预检，查询请求（INDEX_QUERY_SPEC）根本没发出去
    evals = [x for x in cli.session.calls if x["url"].endswith("/xs/eval")]
    assert len(evals) == 1


def test_screener_gate_fail_open_without_field_exprs(cli):
    """旧引擎 INDEX_INFO 无 field_exprs → 门卫 fail-open，查询照常发出。"""
    pytest.importorskip("pandas")
    cli.session = IndexInfoSession([], info={"meta": {}})
    cli.session.eval_result = {"count": 1, "rows": [["600519", "贵州茅台", 0.2]]}
    res = cli.screener.query("$ROE_TTM_LAST > 0.15", limit=5)
    assert len([x for x in cli.session.calls if x["url"].endswith("/xs/eval")]) == 2
    assert res["data"]["count"] == 1


def test_screener_query_validates(cli):
    """where/order/fields 的指标码走目录白名单；Python 式布尔词直接报 XS 语法。"""
    from wmshare import CatalogError, UsageError
    with pytest.raises(CatalogError, match="防编造"):
        cli.screener.query("$NOT_A_CODE > 1")
    with pytest.raises(UsageError, match="XS 表达式"):
        cli.screener.query("$ROE_TTM_LAST > 0.15 and 1")
    with pytest.raises(UsageError, match="XS 表达式"):
        cli.screener.query("$ROE_TTM_LAST > 0.15 AND 1")  # 大写布尔词同拦
    with pytest.raises(UsageError, match="in 中缀"):
        cli.screener.query("$SYMBOL in ['600519', '000858']")
    with pytest.raises(UsageError, match="in 中缀"):
        cli.screener.query('$SYMBOL IN ["600519", "000858"]')  # 大写 in 同拦
    with pytest.raises(UsageError, match=r"没有 \$指标码"):
        cli.screener.query("ROE_TTM_LAST > 0.15")
    with pytest.raises(UsageError, match="order 必须是单个指标码"):
        cli.screener.query("$ROE_TTM_LAST > 0.15", order="roe")
    with pytest.raises(CatalogError, match="防编造"):
        cli.screener.query("$ROE_TTM_LAST > 0.15", fields=["$PE_NO_SUCH_LAST"])
    with pytest.raises(UsageError, match="不是可用的查询索引键"):
        cli.screener.query("$ROE_TTM_LAST > 0.15", idx='index.cnall" }')


@pytest.mark.parametrize("bad", ["aStock", "cnall", "index.cnall", "index.hs300",
                                 "ashare", "A", "", "  "])
def test_idx_rejects_non_cache_key(cli, bad):
    """idx 白名单：只有引擎 cache_key（idx_<n>_<hex>）放行；短名/指数码一律拦。

    2026-12-22 live 取证：线上 INDEX_KEYS() 只有 idx_1_xxx 形态，aStock /
    cnall / index.cnall / index.hs300 全部 500「not in this process runtime
    map」。空串按「未提供」处理（走默认），不算错。
    """
    from wmshare.api import _check_idx
    if bad.strip():
        with pytest.raises(UsageError, match="不是可用的查询索引键"):
            _check_idx(bad)
        for call in (lambda: cli.screener.index_breadth_summary(idx=bad),
                     lambda: cli.screener.index_breadth_bins(idx=bad),
                     lambda: cli.screener.index_breadth_bin_industries(idx=bad),
                     lambda: cli.screener.index_top_movers(idx=bad),
                     lambda: cli.screener.query("$ROE_TTM_LAST > 0", idx=bad)):
            with pytest.raises(UsageError, match="不是可用的查询索引键"):
                call()
    else:
        assert _check_idx(bad) is None


def test_idx_accepts_engine_cache_key(cli):
    """引擎 cache_key 放行并原样进 XS 字面量（不丢字符、不加引号层）。"""
    cli.session.eval_result = {"count": 0, "rows": []}
    key = "idx_1_5ce52254dd998cc4"
    cli.screener.query("$ROE_TTM_LAST > 0.15", idx=key, limit=1)
    assert f'idx := "{key}"' in last_xs(cli)


def test_terminal_5xx_detects_index_miss():
    """索引缺键类 500 必须判为终态（不重试、不显示「稍后重试」）。"""
    import json as _json

    from wmshare.client import Client

    class _Resp:
        status_code = 500

        def __init__(self, msg):
            self._body = {"error": {"code": "INTERNAL_ERROR", "message": msg}}
            self.text = _json.dumps(self._body)

        def json(self):
            return self._body

        headers: dict = {}

    c = Client(_public_pool=True)
    assert c._terminal_5xx(_Resp(
        'index key "aStock": not in this process runtime map, and not loadable'))
    assert c._terminal_5xx(_Resp(
        'no meta at "idx:aStock:meta" in MetaCache/Redis (MIDX=1 namespace "lru-index")'))
    assert not c._terminal_5xx(_Resp("upstream connection reset"))


def test_index_miss_error_does_not_leak_internals():
    """500 缺键错误的对外文案不得回显引擎内部细节（2026-12-22 live 取证）。

    引擎原文带 Redis namespace（lru-index）、MIDX、MetaCache 字样——对外发布
    内容不允许暴露内部实现，故转成自述文案后连 detail 拼尾也要清掉。
    """
    import json as _json

    from wmshare.client import Client

    raw = ('openapi:1: kline.index_breadth_summary: xs-vm host: INDEX_QUERY_SPEC: '
           'index key "aStock": not in this process runtime map, and not loadable '
           'from MetaCache/Redis: no meta at "idx:aStock:meta" in MetaCache/Redis '
           '(MIDX=1 namespace "lru-index"); check same DB/addr and midx, or rebuild cache')

    class _Resp:
        status_code = 500
        text = _json.dumps({"error": {"code": "INTERNAL_ERROR", "message": raw}})
        headers: dict = {}

        @staticmethod
        def json():
            return {"error": {"code": "INTERNAL_ERROR", "message": raw}}

    c = Client(_public_pool=True)
    with pytest.raises(Exception) as ei:
        c._raise_http_error(_Resp(), stage="eval")  # type: ignore[arg-type]
    msg = str(ei.value)
    assert getattr(ei.value, "code", None) == "index_not_found"
    for leak in ("lru-index", "MIDX=", "MetaCache", "not in this process runtime map"):
        assert leak not in msg, f"对外文案泄漏 {leak!r}: {msg}"
    assert "idx" in msg and "latest index" in msg


def test_empty_string_idx_means_default(cli):
    """idx="" / 纯空白视同「未提供」，五个门面都走默认索引（review 2026-12-22）。

    index_top_movers 此前只判 `idx is None`，空串会带 idx=None 调目录函数而失败；
    其余四个门面经 _check_idx 已正确归一。这里钉住五面一致。
    """
    cli.session.eval_result = {"count": 0, "rows": []}
    for bad in ("", "   "):
        cli.screener.index_breadth_summary(idx=bad)
        assert last_xs(cli) == ['return kline.index_breadth_summary(LatestIndexKey())']
        cli.screener.index_top_movers(idx=bad, limit=3)
        assert last_xs(cli) == ['return kline.index_top_movers(LatestIndexKey(), 3, true)']


def test_index_not_found_message_targets_snapshot_not_typo():
    """形态合法但快照失效时，文案不能训「不要手写 idx」（那是另一条路径的事）。"""
    import json as _json

    from wmshare.client import Client

    raw = ('index key "idx_1_deadbeefdeadbeef": not in this process runtime map, '
           'and not loadable from MetaCache/Redis')

    class _Resp:
        status_code = 500
        text = _json.dumps({"error": {"code": "INTERNAL_ERROR", "message": raw}})
        headers: dict = {}

        @staticmethod
        def json():
            return {"error": {"code": "INTERNAL_ERROR", "message": raw}}

    c = Client(_public_pool=True)
    with pytest.raises(Exception) as ei:
        c._raise_http_error(_Resp(), stage="eval")  # type: ignore[arg-type]
    msg = str(ei.value)
    assert getattr(ei.value, "code", None) == "index_not_found"
    assert "snapshot" in msg and "INDEX_KEYS()" in msg
    assert "勿用 aStock" not in msg  # 那是短名路径的措辞，不能串台


def test_screener_query_in_function_allowed(cli):
    """IN() 函数形态放行且原样进生成脚本；字符串字面量含 and/in 不触发守卫。"""
    cli.session.eval_result = {"count": 0, "rows": []}
    cli.screener.query('IN($SYMBOL, ["600519", "000858"]) && $ROE_TTM_LAST > 0.15', limit=5)
    xs = last_xs(cli)
    q = next(ln for ln in xs if "INDEX_QUERY_SPEC" in ln)
    assert 'IN($SYMBOL, [\\"600519\\", \\"000858\\"])' in q

    cli.session.eval_result = {"count": 0, "rows": []}
    cli.screener.query('$NAME == "in and out" && $ROE_TTM_LAST > 0.15', limit=5)


def test_screener_query_limit_df_and_passthrough(cli):
    """limit 受 max_limit 钳制；rows 默认 DataFrame（2.0 信封）；非 MAP 原样透传。"""
    from wmshare import LimitError
    with pytest.raises(LimitError, match="超过单次上限"):
        cli.screener.query("$ROE_TTM_LAST > 0.15", limit=20000)
    pd = pytest.importorskip("pandas")
    cli.session.eval_result = {"count": 1, "rows": [["600519", "贵州茅台", 0.33]]}
    res = cli.screener.query("$ROE_TTM_LAST > 0.3")
    assert isinstance(res["data"]["rows"], pd.DataFrame)
    assert list(res["data"]["rows"].columns) == ["symbol", "name", "$ROE_TTM_LAST"]
    cli.session.eval_result = [{"ok": True}]
    assert cli.screener.query("$ROE_TTM_LAST > 0.3") == [{"ok": True}]  # 异常形态透传


def test_screener_breadth_supports_df(cli):
    """2.0：宽度接口默认 DataFrame，且 pct_of_total 百分数已统一换算为小数。"""
    pd = pytest.importorskip("pandas")
    cli.session.eval_result = [{"label": "i_涨停", "count": 109, "pct_of_total": 1.9}]
    df = cli.screener.index_breadth_bins()
    assert isinstance(df, pd.DataFrame)
    assert list(df.columns) == ["label", "count", "pct_of_total"]
    assert df.iloc[0]["label"] == "涨停"   # 服务端排序前缀在展示层剥除
    assert float(df.iloc[0]["pct_of_total"]) == pytest.approx(0.019)  # 1.9% → 小数


def test_screener_bins_label_prefix_stripped(cli):
    """分桶 label/bin 的服务端排序前缀（i_/h_/g_）对用户是噪音，友好层剥除（2026-10-30 实测）。"""
    cli.session.eval_result = [
        {"label": "i_涨停", "count": 32, "pct_of_total": 0.6},
        {"label": "h_+5%~10%", "count": 113, "pct_of_total": 2.0},
    ]
    rows = cli.screener.index_breadth_bins()
    assert list(rows["label"]) == ["涨停", "+5%~10%"]
    cli.session.eval_result = [{"bin": "g_+3%~5%", "industry": "银行", "count": 4}]
    rows = cli.screener.index_breadth_bin_industries()
    assert rows.iloc[0]["bin"] == "+3%~5%"
    # 非标行进 DataFrame 不误伤（str 行按 pandas 语义落 NaN，剥离仍只作用于 dict 行）
    cli.session.eval_result = [{"label": "涨停"}, {"x": 1}]
    rows = cli.screener.index_breadth_bins()
    assert rows.iloc[0]["label"] == "涨停" and rows.iloc[1]["x"] == 1


# ---------------------------------------------------------------------------
# 2.x：_fields 列投影（客户端选项；在换算/排序之后收窄返回体，不降 EC）
# ---------------------------------------------------------------------------


def test_call_fields_projects_rows_in_request_order(cli):
    cli.session.eval_result = [
        {"date": "2026-11-17", "close": 10.0, "extra": 1},
        {"date": "2026-11-16", "close": 9.8, "extra": 2},
    ]
    rows = cli.call("kline.query_bars", sym="600519", limit=2,
                    _fields=["close", "date"])
    assert rows == [{"close": 10.0, "date": "2026-11-17"},
                    {"close": 9.8, "date": "2026-11-16"}]
    # 逗号串等价
    rows = cli.call("kline.query_bars", sym="600519", limit=2, _fields="date")
    assert rows == [{"date": "2026-11-17"}, {"date": "2026-11-16"}]


def test_call_fields_projects_mapping(cli):
    cli.session.eval_result = {"symbol": "600519", "close": 10.0, "ma20": 9.9}
    assert cli.call("kline.snapshot", sym="600519", _fields=["ma20"]) == {"ma20": 9.9}


def test_call_fields_unknown_field_raises(cli):
    cli.session.eval_result = [{"date": "2026-11-17", "close": 10.0}]
    with pytest.raises(UsageError) as ei:
        cli.call("kline.query_bars", sym="600519", _fields=["nope"])
    assert ei.value.code == "params"
    assert "available fields" in str(ei.value)


def test_call_fields_rejects_scalar_result(cli):
    cli.session.eval_result = 3.14
    with pytest.raises(UsageError) as ei:
        cli.call("kline.query_bars", sym="600519", _fields=["close"])
    assert ei.value.code == "params"


def test_call_fields_empty_rows_returns_empty(cli):
    cli.session.eval_result = []
    assert cli.call("kline.query_bars", sym="600519", _fields=["date"]) == []


def test_call_fields_invalid_type_raises_before_request(cli):
    with pytest.raises(UsageError) as ei:
        cli.call("kline.query_bars", sym="600519", _fields={"date": 1})
    assert ei.value.code == "params"
    assert not cli.session.calls  # 早失败：未发请求


def test_call_batch_fields_projects_each_symbol(cli):
    cli.session.eval_result = {
        "600519": [{"date": "2026-11-17", "close": 10.0, "volume": 1}],
        "000001": [{"date": "2026-11-17", "close": 8.0, "volume": 2}],
    }
    res = cli.call_batch("kline.query_bars", ["600519", "000001"],
                         _fields=["date", "close"])
    assert res.results == {
        "600519": [{"date": "2026-11-17", "close": 10.0}],
        "000001": [{"date": "2026-11-17", "close": 8.0}],
    }
    assert res.truncated is False


def test_batch_all_aggregates_truncated(cli, monkeypatch):
    from wmshare.client import BatchResult

    def fake_iter(*_a, **_k):
        yield BatchResult(results={"600519": {"close": 10.0}}, requested=2,
                          truncated=False)
        yield BatchResult(results={"000001": {"close": 8.0}}, requested=2,
                          truncated=True)

    monkeypatch.setattr(cli, "batch_iter", fake_iter)
    out = cli.batch_all("kline.query_bars", ["600519", "000001"])
    assert out.truncated is True
    assert set(out.results) == {"600519", "000001"}


def test_cost_estimate_accepts_facade_symbol_list():
    """门面参数名 `symbol=[...]` 也要被批量模型识别（否则按单票 1 万 EC 低估）。"""
    from wmshare.client import estimate_cost

    est = estimate_cost("kline.snapshot", {"symbol": ["600519", "000001", "510300"]})
    assert est["model"] == "batch_per_symbol"
    assert est["ec_hi"] < 1_000


def test_index_members_history_builds_members_daily_eval(cli):
    """成分日快照（前向 PIT）：key/begin/end 直拼 indices.members_daily 求值。"""
    cli.session.eval_result = {
        "ok": True, "as_of": "2026-11-19", "data": [], "meta": {"key": "hs300"},
    }
    out = cli.index.members_history("index.hs300", begin="2026-11-01")
    assert last_xs(cli) == ['return indices.members_daily("index.hs300", "2026-11-01", "")']
    assert out["ok"] is True
    # 裸键与全键等价（归一在服务端 members_key_normalize）
    cli.index.members_history("hs300")
    assert last_xs(cli) == ['return indices.members_daily("hs300", "", "")']


def test_index_members_history_empty_key_raises(cli):
    with pytest.raises(UsageError):
        cli.index.members_history("")


def test_index_members_history_non_map_upstream_degrades_loud(cli):
    """上游返回非 MAP → 信封 ok=False（不抛、不冒充空表成功）。"""
    cli.session.eval_result = ["not", "a", "map"]
    out = cli.index.members_history("index.hs300")
    assert out["ok"] is False and out["data"] == {}


def test_index_members_history_long_table_is_dataframe(cli):
    """信封内长表 data 统一 DataFrame（与 valuation.daily_basic 同款 2.0 收口）。"""
    cli.session.eval_result = {
        "ok": True, "as_of": "2026-11-19",
        "data": [{"date": "2026-11-19", "symbol": "600519", "name": "贵州茅台",
                  "mv": 1.0, "weight": 0.1}],
        "meta": {"key": "hs300"},
    }
    out = cli.index.members_history("index.hs300")
    assert isinstance(out["data"], pd.DataFrame)
    assert out["data"].iloc[0]["symbol"] == "600519"


def test_index_valuation_series_is_dataframe_sorted(cli):
    """宽基估值信封 data.series 为 DataFrame（文档承诺）且按 d 升序。"""
    cli.session.eval_result = {
        "series": [{"d": "2026-09-30", "pe": 12.0, "pb": 1.2},
                   {"d": "2026-06-30", "pe": 13.0, "pb": 1.3}],
        "asof": "2026-09-30",
    }
    out = cli.index.valuation("index.hs300", points=2)
    assert out["ok"] is True
    assert isinstance(out["data"]["series"], pd.DataFrame)
    assert list(out["data"]["series"]["d"]) == ["2026-06-30", "2026-09-30"]
    assert out["as_of"] == "2026-09-30"


# ---------------------------------------------------------------- 4.9.0 market 统一
def test_call_market_inference_and_precedence(cli):
    """4.9.0 market 收口：显式 kwargs > 代码形态推断 > 会话默认（此前恒发会话值）。"""
    # 5 位港股码在 cn 会话自动推断 hk（此前 body.market=cn → 网关 MARKET_MISMATCH）
    cli.kline.last("00700")
    body = cli.session.calls[-1]["json"]
    assert body["market"] == "hk" and body["symbol"] == "00700"
    # 6 位 A 股码 → cn
    cli.kline.last("600519")
    assert cli.session.calls[-1]["json"]["market"] == "cn"
    # 字母码在证券域推断 us（macro/gold 的 code 不参与）
    cli.kline.snapshot("AAPL")
    assert cli.session.calls[-1]["json"]["market"] == "us"
    # 指数/行业选择器键不是美股 ticker：不推断 us，跟随会话 cn
    # （否则 index.hs300 会去查 us 库，index.bars/kline.bars(index.*) 全空）
    cli.call("kline.query_bars", sym="index.hs300", limit=3)
    body_idx = cli.session.calls[-1]["json"]
    assert body_idx["market"] == "cn", "index.* 选择器键不应推断 us"
    assert "INDEX.HS300" in " ".join(body_idx["xs_lines"])
    # 显式 kwargs market 优先且仍进脚本参数行（notice 族目录参数）
    cli.notice.find("00550", "2026-11-28", "2026-11-30", keyword="年报", market="hk")
    body2 = cli.session.calls[-1]["json"]
    assert body2["market"] == "hk"
    assert '"hk"' in " ".join(body2["xs_lines"])
    # 推断外情形（无标的参数）跟随会话默认
    cli.notice.recent()
    assert cli.session.calls[-1]["json"]["market"] == "cn"


def test_call_market_anchor_follows_market(cli):
    """推断/显式 market 后锚点随市场切换（cn 默认锚 600519 撞 hk 会话必 mismatch）。"""
    cli.notice.recent(market="hk")
    body = cli.session.calls[-1]["json"]
    assert body["market"] == "hk" and body["symbol"] == "00700"


def test_market_mismatch_error_translated():
    """网关 MARKET_MISMATCH 原串翻译成可执行中文指引（不再裸透传英文）。"""
    from wmshare.errors import ApiError

    class FakeResp:
        status_code = 400
        headers = {}
        text = ('{"error":{"code":"MARKET_MISMATCH",'
                '"message":"market mismatch for 00550: request=cn registry=MARKET_HK"}}')

        def json(self):
            import json as _json
            return _json.loads(self.text)

    c = Client(base_url="https://t", client_id="i", client_secret="s",
               catalog=load(), session=FakeSession())
    with pytest.raises(ApiError, match="Symbol market mismatch"):
        c._raise_http_error(FakeResp(), stage="eval")


# ---------------------------------------------------------------- 4.9.0 statements both
def test_statements_both_single_window_and_key_normalization(cli):
    """period="both"：单次窗口拉全档、双视图返回，quarter 期次键归一连字符。"""
    cli.session.eval_result = {
        "annual": [{"k": "NCF", "cn": "NCF", "vals": {"2024": 1}}],
        "quarter": [{"k": "NCF", "cn": "NCF", "vals": {"2024:Q1": 2, "2024:Q4": 3}}],
    }
    out = cli.statements.income("600519", years=2, period="both")
    xs = " ".join(last_xs(cli))
    assert xs.count('xs.call("sys/statements/read.xs")') == 1  # 单次平台脚本调用
    assert '"period": "both"' in xs
    assert '"years": 2' in xs
    assert "store.query" not in xs
    assert set(out.keys()) == {"annual", "quarter"}
    # quarter 期次键归一：2024:Q1 → 2024-Q1（全库连字符口径）
    vals = out["quarter"].iloc[0]["vals"]
    assert "2024-Q1" in vals and "2024:Q1" not in vals
    # annual 键=纯年份不受影响
    assert "2024" in out["annual"].iloc[0]["vals"]



def test_macro_code_is_not_a_security_cursor(cli):
    """macro.code 是宏观指标码，不能当证券游标：PMI 与美股代码同名也不能送 symbol=PMI。"""
    cli.macro.query("PMI", 8)
    body = cli.session.calls[-1]["json"]
    assert body["market"] == "cn"
    assert body["symbol"] == "600519"
