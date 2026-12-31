"""Live 冒烟（默认跳过）：FRIENDLY_INDEX 全部核心接口真实调用 + 数值合理性断言。

运行：
  WMSHARE_LIVE=1 WMSHARE_BASE_URL=... WMSHARE_CLIENT_ID=... WMSHARE_CLIENT_SECRET=... \
    pytest tests/test_live.py

覆盖：友好层 FRIENDLY_INDEX 的每个核心接口至少一条真实调用；K 线/资金流额外做
多标的（沪深主板 + 创业板）校验，断言数值口径而非仅类型。单位口径守护为**关系型
不变量**并参数化跑样本宇宙（不同板块/行业/规模 + 一只 ETF），不绑定任何单一公司
的绝对量级。

历史已知问题（2026-10-22 发现，2026-10-26 上游 a9bce960 修复）：kline.live/min1/
is_etf/query_bars_live 曾因 is_etf 的命名空间缓存写被 OpenAPI 沙箱以 403 POLICY_DENIED
拒绝。`_call_or_xfail` 保留为非 strict 容忍，防间歇性策略拒绝造成假红。
"""
import datetime
import os
from pathlib import Path

import pandas as pd
import pytest

from wmshare.api import FRIENDLY_INDEX
from wmshare.client import Client
from wmshare.errors import UsageError

pytestmark = pytest.mark.skipif(
    os.environ.get("WMSHARE_LIVE") != "1", reason="WMSHARE_LIVE!=1")

SYMBOLS = ["600519", "000001", "300750"]
MAIN = SYMBOLS[0]

# 单位审计样本宇宙：大市值消费 / 金融 / 创业板制造 / 科创板 / 高杠杆周期 + ETF
UNIVERSE = ["600519", "601318", "300750", "688981", "601857"]
ETF = "510300"

BLOCKED_REASON = ("间歇性 403 POLICY_DENIED：策略拒绝非 SDK 问题；"
                  "is_etf 缓存写根因已于上游修复（a9bce960），此路径仅兜底偶发")


def _call_or_xfail(fn, *args, **kwargs):
    """已知服务端策略拒绝：命中即 xfail（非 strict，避免间歇性 403 造成假红）。"""
    from wmshare.client import WmshareError
    try:
        return fn(*args, **kwargs)
    except WmshareError as e:
        msg = str(e)
        if "403" in msg and "POLICY_DENIED" in msg:
            pytest.xfail(BLOCKED_REASON)
        raise

CORE_COUNT = len(FRIENDLY_INDEX)


@pytest.fixture(scope="module")
def cli():
    return Client.from_env()


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _rows(x):
    """2.0 门面默认 DataFrame；断言统一转行数组（信封/单对象原样返回）。"""
    if hasattr(x, "to_dict"):
        return x.to_dict("records")
    return list(x) if x is not None else []


# ---------------------------------------------------------------- 行情 market
@pytest.mark.parametrize("symbol", SYMBOLS)
def test_kline_bars_multi_symbol(cli, symbol):
    bars = cli.kline.bars(symbol, n=5)  # 2.0：门面默认 DataFrame
    assert len(bars) == 5
    for _, bar in bars.iterrows():
        assert {"date", "close", "open", "high", "low"} <= set(bars.columns)
        assert _is_num(bar["close"]) and bar["close"] > 0
        assert bar["low"] <= bar["high"]
    dates = [str(d) for d in bars["date"]]
    assert dates == sorted(dates), "日 K 应按日期升序（2.0：旧→新）"


def test_kline_bars_adj_variants(cli):
    nr = cli.kline.bars(MAIN, n=3)
    qfq = cli.kline.bars(MAIN, n=3, adj="qfq")
    assert list(nr["date"]) == list(qfq["date"])
    assert all(_is_num(v) and v > 0 for v in qfq["close"])


def test_kline_bars_date_range(cli):
    rows = cli.kline.bars(MAIN, begin="2026-09-01", end="2026-09-30")
    assert rows is not None and len(rows) > 0
    assert all("2026-09-01" <= str(d) <= "2026-09-30" for d in rows["date"])
    money = cli.moneyflow.bars(MAIN, begin="2026-09-01", end="2026-09-30")
    assert all("2026-09-01" <= str(d) <= "2026-09-30" for d in money["date"])


def test_kline_last(cli):
    bar = cli.kline.last(MAIN)
    assert isinstance(bar, dict)
    assert bar.get("date"), "last() 应与 bars() 同字段（含 date）"
    assert _is_num(bar["close"]) and bar["close"] > 0
    assert _is_num(bar["volume"]) and bar["volume"] >= 0


def test_kline_at_anchor(cli):
    bars = cli.kline.at_anchor(MAIN, n=5, anchor_date="2026-09-30")
    assert len(bars) == 5
    dates = [str(d) for d in bars["date"]]
    assert dates == sorted(dates), "锚点窗口也应升序（2.0：旧→新）"
    assert all(d <= "2026-09-30" for d in dates), "全部行应 ≤ 锚点日"


def test_dividend_snapshot(cli):
    snap = cli.dividend.snapshot(MAIN)
    assert isinstance(snap, dict)
    assert _is_num(snap["yield_ttm"]) and 0 <= snap["yield_ttm"] <= 0.5
    assert _is_num(snap["payout_ttm"]) and snap["payout_ttm"] >= 0


def test_valuation_ev_bridge(cli):
    snap = cli.valuation.ev_bridge(MAIN)
    assert isinstance(snap, dict)
    assert _is_num(snap["total_mv"]) and snap["total_mv"] > 0
    assert snap["target"] is None or (_is_num(snap["target"]) and snap["target"] > 0)
    assert snap["restricted_cash"] is None or _is_num(snap["restricted_cash"])


def test_kline_live(cli):
    bar = _call_or_xfail(cli.kline.live, MAIN)
    assert bar is None or (isinstance(bar, dict) and _is_num(bar["close"]))


def test_kline_is_etf(cli):
    assert isinstance(_call_or_xfail(cli.kline.is_etf, MAIN), bool)


# ---- ETF 九视图组合门面（W3 护栏 5：每 view 一个 live 调用点）----
ETF = "510300"  # 沪深300ETF，真实宽基，九视图均有采集


@pytest.mark.parametrize("view", [
    "card", "nav", "share", "div", "portfolio", "profile", "premium", "asset", "rank",
])
def test_etf_views(cli, view):
    """九视图 live 冒烟：返回 MAP、view 字段与请求一致、数值锚点合理。

    组合门面不进 FRIENDLY_INDEX（不触发 CORE_COUNT 提醒），故在此显式全覆盖，
    由 tests/test_live_coverage.py 的静态扫描守护不被删。
    """
    got = _call_or_xfail(getattr(cli.etf, view), ETF)
    assert isinstance(got, dict), got
    assert got.get("ok") is True, got                    # 未就绪/非 ETF 由门面抛 DataError
    expected_view = view                                 # meta.view 记 SDK 方法名
    # 2.0 信封：业务字段在 data，view/mode 在 meta（顶层不再有 view）
    assert (got.get("meta") or {}).get("view") == expected_view, (view, got.get("meta"))
    data = got.get("data") or {}
    # 数值锚点：至少有一个该 view 的特征数值字段且量级合理（防 0.25→25 量级错）
    if view == "asset":
        vals = [data[k] for k in ("stock_ratio", "bond_ratio", "cash_ratio",
                                  "other_ratio", "fund_ratio") if data.get(k) is not None]
        assert vals and all(0 <= v <= 100 for v in vals), data
    elif view == "rank":
        for key in ("chg_w1", "chg_m1", "chg_m3"):
            if data.get(key) is not None:
                assert -100 <= data[key] <= 1000, (key, data[key])
    elif view == "premium":
        if data.get("premium_pct") is not None:
            assert -100 <= data["premium_pct"] <= 1000, data["premium_pct"]
    elif view == "nav":
        na = data.get("net_asset")
        if isinstance(na, dict):                          # nav 返回 {date, net_asset}
            na = na.get("net_asset")
        if na is not None:
            assert na >= 0, na                            # 亿元非负
    elif view == "card":
        q = data.get("quote") or {}                       # card 顶层无 net_asset
        if q.get("close") is not None:
            assert q["close"] > 0, q["close"]


def test_kline_snapshot(cli):
    snap = cli.kline.snapshot(MAIN)
    assert isinstance(snap, dict)
    assert _is_num(snap["close"]) and snap["close"] > 0


def test_kline_min1(cli):
    pkg = _call_or_xfail(cli.kline.min1, MAIN)
    assert isinstance(pkg, dict)
    assert "trading_day" in pkg and isinstance(pkg.get("bars"), list)


def test_kline_batch_live(cli):
    out = _call_or_xfail(cli.kline.batch_live, [MAIN, "000001"])
    assert isinstance(out, dict) and {MAIN, "000001"} <= set(out)


def test_moneyflow_bars(cli):
    rows = cli.moneyflow.bars(MAIN, n=5)
    assert len(rows) == 5
    assert {"date", "net_mf"} <= set(rows.columns)
    assert all(_is_num(v) for v in rows["net_mf"])
    dates = [str(d) for d in rows["date"]]
    assert dates == sorted(dates), "资金流应按日期升序（2.0：旧→新）"


def test_moneyflow_last_and_live(cli):
    # moneyflow.last 已于 4.25.0 移除：最新一行改取 bars(n=1) 末行
    bars = cli.moneyflow.bars(MAIN, n=1)
    assert len(bars) <= 1
    if len(bars):
        assert _is_num(bars.tail(1)["net_mf"].iloc[0])
    live = cli.moneyflow.live(MAIN)
    assert live is None or (isinstance(live, dict) and _is_num(live["net_mf"]))


def test_moneyflow_board(cli):
    """全市场资金流快照：服务端一次直出，行按净流入降序。"""
    rows = _rows(_call_or_xfail(lambda: cli.moneyflow.board()))
    assert len(rows) > 100
    assert {"symbol", "name", "net_mf"} <= set(rows[0])
    vals = [r["net_mf"] for r in rows if _is_num(r.get("net_mf"))]
    # 上游把零净流入行（停牌/无成交）统一追加在尾部；先剥掉零尾再断言降序
    trim = len(vals)
    while trim and vals[trim - 1] == 0:
        trim -= 1
    assert all(v == 0 for v in vals[trim:]), "零净流入行应集中在尾部"
    assert vals[:trim] == sorted(vals[:trim], reverse=True), "board 非零行应按净流入降序"


def test_moneyflow_snapshot(cli):
    """单票资金流快照：16 字段 dict（当日五档 + 5/10/20 日累计 + 趋势 + 占比）。"""
    snap = _call_or_xfail(lambda: cli.moneyflow.snapshot(MAIN))
    if snap is None:
        pytest.skip("该票无资金流快照记录")
    assert isinstance(snap, dict)
    assert {"symbol", "net_mf", "net_5d", "net_10d", "net_20d",
            "net_mv_ratio", "trend_5d", "trend_20d"} <= set(snap)
    assert _is_num(snap["net_mf"])
    # 累计口径：20 日窗口量级不应显著小于 5 日（同向时成立，取绝对值兜反向）
    if _is_num(snap["net_5d"]) and _is_num(snap["net_20d"]):
        assert abs(snap["net_20d"]) >= abs(snap["net_5d"]) * 0.5, "20 日累计量级异常"
    # 占比为小数口径（不是百分数）
    if _is_num(snap["net_mv_ratio"]):
        assert -0.5 <= snap["net_mv_ratio"] <= 0.5, "net_mv_ratio 应为小数"


def test_moneyflow_valid_removed_stub(cli):
    """4.31.0 重叠收缩：moneyflow.valid 调用即抛 removed 并给替代写法。"""
    from wmshare.errors import UsageError

    with pytest.raises(UsageError) as ei:
        cli.moneyflow.valid(MAIN, limit=5)
    assert ei.value.code == "removed"
    assert "moneyflow.bars" in str(ei.value)


def test_moneyflow_net_mf(cli):
    """主力净流入标量：单值轻量读数（实测固定 16 EC）。"""
    v = cli.moneyflow.net_mf(MAIN)
    assert v is None or _is_num(v), "net_mf 应为数值标量或 None（无记录）"


# ---------------------------------------------------------------- 财务 fundamentals
@pytest.mark.parametrize("method", ["balance", "income", "cashflow"])
def test_statements_three_tables(cli, method):
    rows = _rows(getattr(cli.statements, method)(MAIN, years=2))
    assert len(rows) > 5
    assert all({"k", "cn", "vals"} <= set(r) for r in rows)
    assert all(len(r["vals"]) <= 2 for r in rows)  # years=2 → 至多 2 期列


def test_statements_audit(cli):
    doc = cli.statements.audit(MAIN)
    assert isinstance(doc, dict) and doc
    assert all(str(k).isdigit() for k in doc)


def test_statements_notes(cli):
    card = cli.statements.notes(MAIN, "MFNS")
    assert isinstance(card, dict)
    assert {"found", "code", "cn", "period", "source", "sections"} <= set(card)
    if card["found"]:
        sec = card["sections"][0]
        assert {"title", "rows"} <= set(sec)


def test_statements_notes_cn_name(cli):
    # 中文名走脚本内目录双匹配，与目录码同形
    card = cli.statements.notes(MAIN, "货币资金")
    assert isinstance(card, dict) and {"found", "sections"} <= set(card)


def test_statements_note_codes(cli):
    """零 EC 离线科目目录：53 码 + 中文名（无网络请求也能过）。"""
    rows = cli.statements.note_codes()
    if hasattr(rows, "columns"):  # DataFrame
        assert {"code", "cn"} <= set(rows.columns)
        records = rows.to_dict("records")
    else:
        records = rows
    assert isinstance(records, list) and len(records) >= 50
    assert {"code", "cn"} <= set(records[0])


def test_statements_fields(cli):
    """零 EC 离线科目字典：中文名 ↔ 行键（4.31.0；无网络请求也能过）。"""
    rows = cli.statements.fields()
    records = rows.to_dict("records") if hasattr(rows, "columns") else rows
    assert isinstance(records, list) and len(records) >= 400
    assert {"id", "cn", "composite", "statement"} <= set(records[0])
    # 中文反查：用户拿中文名来找出英文行键的主路径
    hit = cli.statements.fields(keyword="应交税费")
    hrows = hit.to_dict("records") if hasattr(hit, "columns") else hit
    assert hrows and any("taxPayable" in str(r.get("composite")) for r in hrows)


def test_statements_notes_index(cli):
    rows = cli.statements.notes_index(MAIN)
    if hasattr(rows, "columns"):  # DataFrame
        assert {"code", "cn", "period"} <= set(rows.columns)
        records = rows.to_dict("records")
    else:
        records = rows
    assert isinstance(records, list)
    if records:
        assert {"code", "cn", "period"} <= set(records[0])


def test_statements_ops_domains(cli):
    """经营域目录：白名单入册面（4.17.0，实测 ≈8k EC）。"""
    rows = cli.statements.ops_domains()
    assert isinstance(rows, list) and rows, "ops_domains 应返回非空目录"
    assert {"id", "cn", "cols"} <= set(rows[0])
    ids = {r["id"] for r in rows}
    assert any(i.startswith("ops.") for i in ids), "目录应含 ops.* 域"


def test_statements_ops(cli):
    """经营域二维表卡：储量域锚点股（4.17.0，实测 ≈8.4k EC）。

    锚值=600497 2024 驰宏锌锗合计/铅 资源量 1,760,558 吨（生产 rpt_dom
    装配值，2026-12-05 逐分核真——单位门+reject_pct 双防线后净态）。"""
    card = cli.statements.ops("600497", "ops.reserves", years=[2024])
    assert card.get("error") != "NO_ROWS", "600497 储量已入册，不应诚实空态"
    assert {"sym", "domain", "cn", "periods", "columns", "rows"} <= set(card)
    assert card["sym"] == "600497" and card["domain"] == "ops.reserves"
    by_raw = {r.get("product_raw"): r for r in card["rows"]}
    anchor = by_raw.get("驰宏锌锗合计/铅") or {}
    assert anchor.get("resource") == 1760558, f"储量锚值漂移: {anchor}"
    assert anchor.get("reserve") == 720114, f"储量锚值漂移: {anchor}"


def test_statements_coverage(cli):
    """单票数据覆盖体检（4.18.0，实测 ≈1-3k EC/票冷）。

    2026-12-09「茅台×ops.reserves 空卡被误读为接口故障」事故的发现前置：
    先体检后点查。双锚：600519 产销域有数据+储量域诚实空；600497 储量有数据。"""
    cov = cli.statements.coverage("600519")
    assert cov.get("sym") == "600519"
    assert len(cov.get("domains", [])) == 26, "26 域全量"
    assert cov.get("has_data_count", 0) > 0, "600519 覆盖丰富，不应全空"
    by_dom = {d["domain"]: d for d in cov["domains"]}
    assert by_dom["ops.production_sales"]["has_data"] is True
    assert by_dom["ops.reserves"]["has_data"] is False, "茅台无矿区储量披露（诚实空态正向锚）"
    cov497 = cli.statements.coverage("600497")
    by_dom497 = {d["domain"]: d for d in cov497["domains"]}
    assert by_dom497["ops.reserves"]["has_data"] is True, "驰宏储量域有数据"


def test_statements_policies(cli):
    doc = cli.statements.policies(MAIN)
    assert isinstance(doc, dict)
    assert {"periods", "period", "cards", "hist"} <= set(doc)
    if doc["period"]:
        assert doc["period"].endswith("12-31")  # 政策卡仅年报期
    if doc["cards"]:
        assert {"policy_id", "params"} <= set(doc["cards"][0])
    if doc["hist"]:
        assert "quote" not in doc["hist"][0]  # hist 不带 quote（体积控制）



def test_indicator_get_and_metrics(cli):
    pe = cli.indicator.get(MAIN, "$PE_TTM_LAST")
    assert _is_num(pe) and pe > 0
    # $PB_LAST 已随目录对齐上游剔除（script 仅注释残留），改用 $PB_TTM_LAST
    batch = cli.indicator.metrics(MAIN, ["$PE_TTM_LAST", "$ROE_TTM_LAST", "$PB_TTM_LAST"])
    assert set(batch) == {"$PE_TTM_LAST", "$ROE_TTM_LAST", "$PB_TTM_LAST"}
    assert _is_num(batch["$PE_TTM_LAST"]) and batch["$PE_TTM_LAST"] > 0
    # 指标层比率是小数（0.332 = 33.2%），不是 0.332 个百分点
    assert _is_num(batch["$ROE_TTM_LAST"]) and 0 < batch["$ROE_TTM_LAST"] < 2


def test_indicator_basic(cli):
    """估值截面：字段齐全、PE/PB 为正、换手率小数、市值元量级。"""
    v = _call_or_xfail(cli.indicator.basic, MAIN)
    assert set(v) == {"pe_ttm", "pb", "turnover_rate", "total_mv"}
    assert _is_num(v["pe_ttm"]) and v["pe_ttm"] > 0
    assert _is_num(v["pb"]) and v["pb"] > 0
    tr = v["turnover_rate"]
    assert tr is None or (0 <= tr <= 1), f"换手率应为小数，实际 {tr}"
    mv = v["total_mv"]
    assert mv is None or mv > 1e8, f"市值应为元量级（个股），实际 {mv}"


def test_indicator_history_live(cli):
    """指标多期序列：期次升序 / units 口径 / ROE 小数量级 / 拒绝语义（2026-12-07）。"""
    frame = _call_or_xfail(lambda: cli.indicator.history(
        "600519", ["$ROE_TTM", "$GM", "$TR_TTM"], freq="annual", periods=5))
    assert not frame.empty, "600519 年报序列不应为空"
    assert list(frame["period"]) == sorted(frame["period"]), "period 应升序"
    assert set(frame["code"]) == {"$ROE_TTM", "$GM", "$TR_TTM"}, frame["code"].unique()
    assert frame["end_date"].notna().all(), "缺报告日"
    # units 口径列：三码的 units 各自恒定且在已知标签域内
    for code, group in frame.groupby("code"):
        assert group["units"].nunique() == 1, f"{code} units 漂移"
        assert group["units"].iloc[0] in {"ratio", "money", "native"}, code
    roe = frame[frame["code"] == "$ROE_TTM"]["metric_value"]
    assert roe.between(-1, 2).all(), f"ROE_TTM 应为小数量级：{roe.tolist()}"
    tr = frame[frame["code"] == "$TR_TTM"]["metric_value"]
    assert (tr > 1e9).all(), "TR_TTM 应为元量级（茅台千亿）"
    # 拒绝语义：_LAST 截面码 fail-fast（0 EC）
    with pytest.raises(Exception, match="_LAST"):
        cli.indicator.history("600519", ["$PE_TTM_LAST"], freq="annual", periods=3)


def test_sw_valuation_live(cli):
    """行业估值快照：L2 行数/键形/分位界/币值量级 + mv→market_value 投影（2026-12-08）。"""
    frame = _call_or_xfail(cli.sw.valuation, 2)
    if frame.empty:
        pytest.skip("镜像未写暖（cron 工作日 09:35/16:35）；冷算禁用属预期行为")
    assert len(frame) == 134, f"申万二级应为 134 行：{len(frame)}"
    assert set(["code", "name", "level", "members", "market_value",
                "pe", "pb", "ps", "pcf", "pe_pct_3y"]).issubset(frame.columns)
    assert (frame["level"] == 2).all()
    pct_cols = [c for c in frame.columns if str(c).endswith("_pct_3y")]
    for c in pct_cols:
        assert frame[c].dropna().between(0, 1).all(), f"{c} 分位应 0..1"
    assert (frame["market_value"].dropna() > 1e9).all(), "行业总市值应元量级（千亿+）"
    # 兄弟行业过滤：S11 农林牧渔下的 L2 行码都应带 S11 前缀
    sub = cli.sw.valuation(2, parent="S11")
    assert 0 < len(sub) < len(frame)
    assert sub["code"].str.startswith("industry.S11").all()


def test_sw_member_faces_live(cli):
    """成员四截面（白酒三级行业 21 员）：行数/码形/占比与率的小数界（2026-12-08）。"""
    share = _call_or_xfail(cli.sw.share, "600519")
    assert not share.empty and 10 <= len(share) <= 40, f"白酒三级行业约 21 员：{len(share)}"
    assert share["symbol"].str.fullmatch(r"\d{6}").all(), "成员码应 6 位"
    for c in ("revenue_share", "market_value_share"):
        assert share[c].dropna().between(0, 1).all(), f"{c} 占比应 0..1 小数"
    total = share["revenue_share"].dropna().sum()
    assert 0.9 <= total <= 1.1, f"营收占比合计应≈1（nil 缺数容忍）：{total}"

    ret = _call_or_xfail(cli.sw.returns, "600519")
    assert len(ret) == len(share), "quality 与 share 成员集应一致"
    assert ret["gross_margin"].dropna().between(-2, 2).all()

    eff = _call_or_xfail(cli.sw.efficiency, "600519")
    assert set(["revenue_per_emp", "profit_per_emp", "employees"]).issubset(eff.columns)
    assert eff["employees"].dropna().between(1, 1e6).all(), "员工数应人量级"

    div = _call_or_xfail(cli.sw.dividend, "600519")
    assert div["dividend_yield_ttm"].dropna().between(0, 1).all(), "股息率应小数 0..1"
    assert (div["payout_ratio_ttm"].dropna() >= 0).all()


def test_text_biz_review_live(cli):
    """经营评述：报告期升序 / CN 全文万字节级 / char_count 与 content 自洽（2026-12-08）。"""
    frame = _call_or_xfail(cli.text.biz_review, "600519")
    assert not frame.empty, "600519 应有经营评述"
    assert list(frame["period"]) == sorted(frame["period"]), "period 应升序"
    lens = frame["content"].str.len()
    assert (lens > 1000).all(), f"正文应千字节级：{lens.tolist()}"
    for _, r in frame.iterrows():
        if "char_count" in frame.columns and pd.notna(r.get("char_count")):
            assert abs(int(r["char_count"]) - len(str(r["content"]))) < 200, \
                "char_count 应与 content 长度自洽"
    # 未披露族诚实空态：新上市无评述史标的（上市即披露的除外，取 ETF 桩）
    empty = _call_or_xfail(cli.text.biz_review, "510300")
    assert isinstance(empty, pd.DataFrame) and empty.empty, "无评述族应空表"


def test_indicator_financials(cli):
    """财务截面：ROE 小数量级、近3年平均 ROE 与 TTM 同量级、EPS 元。"""
    v = _call_or_xfail(cli.indicator.financials, MAIN)
    assert set(v) == {"roe_ttm", "roe_avg", "eps_ttm"}
    for key in ("roe_ttm", "roe_avg"):
        x = v[key]
        assert x is None or -20 < x < 20, f"{key} 应为小数量级，实际 {x}"
    eps = v["eps_ttm"]
    assert eps is None or abs(eps) > 0, f"EPS 应为元量级，实际 {eps}"


def test_volume_codes_are_lot_denominated(cli):
    """指标层成交量是「手」（与 kline 的「股」差 100 倍）——单位台账的机器锚点。"""
    m = _call_or_xfail(cli.indicator.metrics, MAIN,
                       ["$VOLUME_DAY", "$EQUITY_FREE_SHARES", "$TURNOVER_RATE"])
    vol, free, turnover = m["$VOLUME_DAY"], m["$EQUITY_FREE_SHARES"], m["$TURNOVER_RATE"]
    if _is_num(vol) and _is_num(free) and _is_num(turnover):
        # 2.0：SDK 已按台账把手换算为股（base_unit=shares），不再 ×100
        assert vol / free == pytest.approx(turnover, rel=1e-6), \
            "成交量为股时，vol/流通股本 应等于换手率；否则上游单位又变了"


# ---------------------------------------------------------------- 披露 disclosure
def test_notice_list(cli):
    rows = _rows(cli.notice.list(MAIN, window="1y", limit=5))
    assert rows
    assert all({"date", "title", "code", "type"} <= set(r) for r in rows), \
        "notice.list() 应为扁平规范化行"


def test_notice_by_category(cli):
    rows = _rows(cli.notice.by_category("回购", window="1m", limit=5))
    assert all({"date", "title"} <= set(r) for r in rows)


def test_notice_find(cli):
    rows = _rows(cli.notice.find(MAIN, "2026-01-01", "2026-06-30", limit=5))
    assert rows
    assert all({"date", "title"} <= set(r) for r in rows)


def test_notice_signals(cli):
    assert isinstance(cli.notice.has_buyback(MAIN, window="1y"), bool)
    assert isinstance(cli.notice.has_reduction(MAIN, window="1y"), bool)


def test_notice_recent_and_on_date(cli):
    recent = _rows(cli.notice.recent("7d", limit=3))
    assert recent
    assert all({"date", "title"} <= set(r) for r in recent)
    on = _rows(cli.notice.on_date("2026-10-21", limit=3))
    assert all({"date", "title"} <= set(r) for r in on)


def test_notice_categories_and_regex(cli):
    keys = cli.notice.categories()
    assert isinstance(keys, list) and "buyback" in keys
    assert "回购" in cli.notice.category_regex("buyback")
    # 未知键原样透传（自定义正则入口）
    assert cli.notice.category_regex("业绩说明") == "业绩说明"


def test_equity_buyback_snapshot(cli):
    snap = _call_or_xfail(lambda: cli.equity.buyback_snapshot("600519"))
    assert isinstance(snap, dict)
    assert {"exec_1y", "exec_total", "plan_1y", "plan_total",
            "plan_1y_cancel", "plan_total_cancel"} <= set(snap)
    exec_total = snap.get("exec_total")
    assert exec_total is None or exec_total >= 0


def test_pdf_doc_read_surfaces(cli):
    """pdf_doc 纯读面：检索/状态/正文/markdown/定位（正文就绪与否不作断言）。"""
    df = _call_or_xfail(lambda: cli.pdf_doc.search(stock_code=MAIN, limit=3))
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    assert rows, "检索应有结果"
    file_key = rows[0].get("file_key") if rows and isinstance(rows[0], dict) else ""
    st = _call_or_xfail(lambda: cli.pdf_doc.status(file_key or "no-such-key"))
    assert isinstance(st, dict) and "status" in st
    body = _call_or_xfail(lambda: cli.pdf_doc.read_text(file_key or "no-such-key"))
    assert isinstance(body, dict) and "ok" in body
    md = _call_or_xfail(lambda: cli.pdf_doc.read_markdown(stock_code=MAIN, period="2024"))
    assert isinstance(md, dict)
    assert not cli.pdf_doc.find_by_key("no-such-key")
    assert not cli.pdf_doc.find_by_url("https://")


def test_toplist_by_date_and_symbol(cli):
    """龙虎榜：单日榜单 + 单票事件（行合同与守护声明）"""
    rows = _rows(_call_or_xfail(lambda: cli.toplist.by_date("2026-11-18", 10)))
    assert rows
    r0 = rows[0]
    assert {"date", "symbol", "name", "close", "pct_chg", "net_amount",
            "reason"} <= set(r0), "toplist 行合同 15 字段"
    assert -1 <= r0["pct_chg"] <= 1, "涨跌幅应为小数"
    hits = _rows(_call_or_xfail(lambda: cli.toplist.by_symbol("000530", 10)))
    assert hits
    assert all(h["symbol"] == "000530" for h in hits)


def test_toplist_seats_by_date_and_symbol(cli):
    """龙虎榜席位明细：单日全档 + 单票历史（4.26.2 新收编面）。

    数值锚：率=小数（0..1）、成交额非负、side 只两种取值；行是「一席位一侧」，
    故同席位可同时出现 buy 与 sell 行——不要把单行当该席位净额。
    """
    day = _rows(_call_or_xfail(
        lambda: cli.toplist.seats_by_date("2026-11-18", 30)))
    assert day, "2026-11-18 应有席位明细（榜单日）"
    r0 = day[0]
    assert {"date", "symbol", "exalter", "side", "buy", "sell", "net_buy",
            "buy_rate", "sell_rate", "reason"} <= set(r0), "席位行合同 10 字段"
    assert r0["side"] in ("buy", "sell")
    assert 0 <= r0["buy_rate"] <= 1 and 0 <= r0["sell_rate"] <= 1, "率应为小数"
    assert (r0["buy"] or 0) >= 0 and (r0["sell"] or 0) >= 0, "成交额非负"
    net = [r["net_buy"] for r in day if r["net_buy"] is not None]
    assert net and net == sorted(net, reverse=True), "席位行应按 net_buy 降序"
    # _raw 回到上游形态（带后缀代码字段 + side "0"/"1"）
    raw = cli.toplist.seats_by_date("2026-11-18", 2, _raw=True)
    assert raw and raw[0]["side"] in ("0", "1"), "_raw 应为上游 side 原值"

    sym_rows = _rows(_call_or_xfail(
        lambda: cli.toplist.seats_by_symbol("000530", 20)))
    assert sym_rows, "000530 应有席位明细历史"
    assert all(r["symbol"] == "000530" for r in sym_rows)
    with pytest.raises(Exception, match="200|上限"):
        cli.toplist.seats_by_symbol("000530", 201)


def test_notice_major_events_and_financing_faces(cli):
    """重大事件 + 融资事件两读面（4.29.0 专业版补口第二期）。

    数值锚：major_events 行合同 7 字段（含 major 中文大类）；financing 金额=元、
    率=小数；覆盖边界（采样档行数≠融资史）只在 boundary 声明，不做行数硬断言。
    """
    me = _rows(_call_or_xfail(lambda: cli.notice.major_events("600519", 10)))
    assert me, "600519 应有重大事件"
    r0 = me[0]
    assert {"date", "major", "event_type", "specific_event_type", "level1",
            "level2", "info_code"} <= set(r0), "重大事件行合同 7 字段"
    assert r0["major"], "major（中文大类）不应为空"
    dates = [r["date"] for r in me if r["date"]]
    assert dates == sorted(dates, reverse=True), "date 应新→旧"
    with pytest.raises(Exception, match="500|上限"):
        cli.notice.major_events("600519", 501)

    ev = _rows(_call_or_xfail(lambda: cli.financing.events("000858", 10)))
    assert ev, "000858 应有股权融资事件（增发/配股）"
    e0 = ev[0]
    assert set(e0) == {"date", "kind", "amount"}, "股权融资行合同恰 3 字段（无并集宽表）"
    assert e0["kind"], "kind 不应为空"
    amounts = [float(r["amount"]) for r in ev if r["amount"] is not None]
    assert all(a >= 0 for a in amounts), "募资金额非负"

    pre = _rows(_call_or_xfail(lambda: cli.financing.preshares("600036", 10)))
    if pre:
        assert set(pre[0]) == {"name", "amount", "num", "issue_price", "dividend_rate",
                               "purpose"}, "优先股行合同恰 6 字段"

    bd = _rows(_call_or_xfail(lambda: cli.financing.bonds("600036", 10)))
    assert bd, "600036 应有债券发行（招行转债）"
    b0 = bd[0]
    assert {"name", "kind", "scale", "coupon_ir", "notice_date", "value_date",
            "expire_date", "transfer_start", "transfer_end", "transfer_price",
            "state"} <= set(b0), "债券发行行合同 11 字段"
    ir = b0["coupon_ir"]
    assert ir is None or 0 <= float(ir) <= 0.3, "票面利率应为小数"


def test_futures_mapping(cli):
    """期货换月映射：RB.SHF 全历史行合同（date/symbol/mapping_symbol 升序）"""
    df = _call_or_xfail(lambda: cli.futures.mapping("RB.SHF"))
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    assert rows
    dates = [str(r["date"]) for r in rows]
    assert dates == sorted(dates), "mapping 应为 date 升序"
    assert all(r["symbol"] == "RB.SHF" and r["mapping_symbol"] for r in rows)
    win = _call_or_xfail(
        lambda: cli.futures.mapping("RB.SHF", "2026-11-01", "2026-11-18"))
    assert len(win) <= len(rows), "窗口行数不超过全历史"


def test_futures_bars(cli):
    """期货主力连续历史K线（store 直读）：月频聚合/日频交易日行/快照一致。"""
    df = _call_or_xfail(lambda: cli.futures.bars("AL.SHF", n=6, freq="m"))
    assert len(df) == 6
    assert list(df["date"]) == sorted(df["date"]), "bars 应为 date 升序"
    assert {"date", "sas", "open", "high", "low", "close", "settle",
            "volume", "open_interest", "has_kline"} <= set(df.columns)
    assert all(str(d).endswith("-01") for d in df["date"]), "月频 date=当月 1 日"
    assert bool((df["high"] >= df["low"]).all()) and bool((df["volume"] > 0).all())
    win = _call_or_xfail(
        lambda: cli.futures.bars("AL.SHF", begin="2026-11-01", end="2026-11-20"))
    assert len(win) >= 1 and list(win["date"]) == sorted(win["date"])
    # 日频只含交易日（无周末占位行）
    daily = _call_or_xfail(lambda: cli.futures.bars("AL.SHF", n=10, freq="d"))
    assert len(daily) == 10
    for value in daily["date"]:
        dt = datetime.date.fromisoformat(str(value))
        assert dt.weekday() < 5, f"日线出现非交易日行 {value}"
    # 快照与日线末根同源（date/close 一致）
    snap = _call_or_xfail(lambda: cli.futures.snapshot("AL.SHF"))
    assert snap["date"] == str(daily["date"].iloc[-1])
    assert snap["close"] == daily["close"].iloc[-1]
    # 外盘同路径可寻址（曾因 GLOBAL 前缀切错而全不可用）
    assert isinstance(
        _call_or_xfail(lambda: cli.futures.get("global.CL", "close")),
        (int, float))


def test_fx_rate_and_history(cli):
    """外汇：美元中间价量级归一（每 1 单位≈7.1，非每 100 外币≈700）+ 日线升序"""
    snap = _call_or_xfail(lambda: cli.fx.rate("USD"))
    assert snap and snap.get("middle") is not None
    # 硬断言：USD/CNY 必在 5~10 区间；若退化成每 100 外币原值（≈700）立即暴露
    assert 5.0 <= float(snap["middle"]) <= 10.0, f"USD 中间价量级异常：{snap['middle']}"
    assert len(str(snap.get("date", ""))) == 10, "date 应为 ISO YYYY-MM-DD"

    df = _call_or_xfail(lambda: cli.fx.history("USD", n=10))
    assert len(df) >= 1
    assert list(df["date"]) == sorted(df["date"]), "history 应为 date 升序"
    assert {"date", "ccy", "middle", "buy"} <= set(df.columns)
    vals = [v for v in df["middle"].tolist() if v is not None]
    assert vals and all(5.0 <= float(v) <= 10.0 for v in vals), "USD 日线全量级异常"

    win = _call_or_xfail(
        lambda: cli.fx.bars("USD", begin="2026-11-01", end="2026-11-21"))
    assert list(win["date"]) == sorted(win["date"])

    lst = _call_or_xfail(lambda: cli.fx.list())
    assert len(lst) >= 3 and "USD" in set(lst["ccy"])


def test_macro_reserves(cli):
    """储备：值=美元数值（外汇≈3e12、黄金≈3e11 量级），SDR 无生产者返回 None"""
    items = _call_or_xfail(lambda: cli.macro.reserves())
    assert {"kind", "label", "available", "value"} <= set(items.columns)
    kinds = set(items["kind"])
    assert {"forex", "gold", "sdr"} <= kinds
    avail = {row["kind"]: row["available"] for row in items.to_dict("records")}
    assert avail["forex"] is True and avail["gold"] is True
    assert avail["sdr"] is False, "SDR 上游无生产者，应如实标 False"

    snap = _call_or_xfail(lambda: cli.macro.reserves_asof("forex"))
    # 硬断言：外汇储备约 3~4 万亿美元 = 3~4e12；若变成 亿美元(≈3e4) 或 元(≈2e13+) 立即暴露
    assert 2.5e12 <= float(snap["value"]) <= 5.0e12, f"外汇储备量级异常：{snap['value']}"
    assert len(str(snap.get("date", ""))) == 7, "储备期次应为 YYYY-MM"

    hist = _call_or_xfail(lambda: cli.macro.reserves_history("forex", n=6))
    assert len(hist) >= 1 and list(hist["date"]) == sorted(hist["date"])

    assert cli.macro.reserves_asof("sdr") is None, "SDR 无数据应返回 None（不返回 0）"


def test_us_macro_series(cli):
    """美宏观：升序合同 + 单位随序列而变 + 需授权序列如实无数据。

    量纲硬断言（本域最易错处）：GDP 是十亿美元口径（≈3e4），UNRATE 是百分数
    （0~30）。若有人把单位当元来归一，GDP 会掉到 3e4 以外的量级立即暴露。
    """
    topics = _call_or_xfail(lambda: cli.us_macro.topics())
    assert len(topics) == 11, f"精选主题应 11 个，实际 {len(topics)}"
    assert {"topic", "name", "series"} <= set(topics.columns)
    total_series = sum(len(list(s)) for s in topics["series"])
    assert total_series == 88, f"精选序列应 88 条，实际 {total_series}"

    hits = _call_or_xfail(lambda: cli.us_macro.search("GDP", 5))
    assert len(hits) >= 1 and "GDP" in set(hits["id"])
    assert all(hits["title_zh"]), "精选中文名应齐（88 条均有中文名）"

    meta = _call_or_xfail(lambda: cli.us_macro.series_meta("GDP"))
    assert meta["units"] == "Billions of Dollars", f"GDP 单位应为十亿美元：{meta['units']}"
    assert meta["has_data"] is True
    assert meta["citation"].startswith("FRED"), "引用字段原文应保留"

    pts = _call_or_xfail(lambda: cli.us_macro.points("GDP", limit=20))
    assert len(pts) >= 1
    assert list(pts["date"]) == sorted(pts["date"]), "点序列应 date 升序（旧→新）"
    assert {"id", "date", "value"} <= set(pts.columns)
    last = float(pts["value"].iloc[-1])
    # 十亿美元口径：名义 GDP 万亿美元级 → 2e4~4e4；若误当元/百万分立即暴露
    assert 1e3 <= last <= 1e5, f"GDP 末值量级异常（应为十亿美元）：{last}"

    # 百分数序列：不同单位必须共存于同一读面（证明无统一换算）
    unrate = _call_or_xfail(lambda: cli.us_macro.points("UNRATE", limit=10))
    if len(unrate) >= 1:
        v = float(unrate["value"].iloc[-1])
        assert 0.0 <= v <= 30.0, f"UNRATE 应为百分数（0~30），实际 {v}"

    # 需授权序列：如实标 has_data=False，不伪造数据
    locked = _call_or_xfail(lambda: cli.us_macro.series_meta("CSUSHPINSA"))
    if locked and locked.get("status") == "pre_approval_required":
        assert locked["has_data"] is False, "需授权序列不应有数据"

    # 参数健壮性：非法日期曾使 DATE() 抛宿主异常（HTTP 500）。现应视为未提供该端。
    bad = _call_or_xfail(lambda: cli.us_macro.points("GDP", begin="not-a-date",
                                                     end="also-bad", limit=5))
    assert len(bad) >= 1, "非法日期应退化为「不设窗口」而不是抛异常或空集"

    # 单次硬顶：Client 默认 max_limit=500 会先拦（LimitError）；显式放开后
    # 请求 12000 仍须被服务端 store 硬顶钳到 ≤10000，不得静默超领
    big_cli = Client.from_env(max_limit=None)
    big = _call_or_xfail(lambda: big_cli.us_macro.points("DGS10", limit=12000))
    assert len(big) <= 10_000, f"store 单次硬顶 10000 行，实际返回 {len(big)}"


def test_notice_read_text(cli):
    """公告正文读取：取一条有 PDF 的公告，预览路径应返回纯读 MAP。

    覆盖四个锚点：① 预览 text_chars<=4000 且 text_truncated 与之一致；
    ② status/title/source_url 等 11 字段齐全；③ 纯读不触发入队（ok=false 时
    status 为 not_ready/no_pdf_url 等非 ready 态）；④ 港股 5 位码定位路径。
    """
    FIELDS = {"ok", "status", "text", "text_chars", "text_truncated", "file_key",
              "source_url", "announce_date", "title", "error", "note"}
    rows = _rows(cli.notice.list(MAIN, window="1y", limit=20))
    assert rows
    picked = None
    for r in rows:
        url = r.get("pdf_url") or r.get("url")
        if url:
            picked = r
            break
    assert picked, "近一年公告里应有带 PDF 链接的行"
    date = str(picked.get("date", ""))[:10]
    got = cli.notice.read_text(MAIN, date, picked.get("pdf_url") or picked.get("url", ""),
                               full=False)
    assert isinstance(got, dict) and FIELDS <= set(got), (FIELDS - set(got), got)
    assert isinstance(got["text_chars"], int) and got["text_chars"] >= 0
    if got["ok"]:
        assert got["text_chars"] <= 4000 and got["text_truncated"] in (True, False)
        assert len(got["text"]) == got["text_chars"]
    # 全量路径：正文应包含预览或更长（同一文档，不张冠李戴）
    full = cli.notice.read_text(MAIN, date, picked.get("pdf_url") or picked.get("url", ""),
                                full=True)
    assert isinstance(full, dict) and full["source_url"] == got["source_url"]


def test_notice_read_text_empty_date_returns_business_failure(cli):
    """review P1-1 回归：date 为空串（契约允许）不得抛 ServerError。

    script 侧修复前，空串切片在远程沙箱返回 null，使 `_date != ""` 守卫失效，
    query_find → DATE(null) 触发 HTTP 500；修复后应直接返回可预期的
    no_pdf_url 业务失败包，且 announce_date 为 str 空串。

    该用例依赖 script 修复已发布；未发布时会如实失败，不用 xfail 吞掉 500。
    """
    got = cli.notice.read_text(MAIN, "", "", full=False)
    assert isinstance(got, dict)
    assert got.get("ok") is False, got
    assert got.get("status") == "no_pdf_url", got
    assert got.get("error") == "no_pdf_url", got
    assert isinstance(got.get("announce_date"), str), got
    assert got.get("announce_date") == "", got


def test_filings_list_and_latest(cli):
    rows = _rows(cli.filings.list(MAIN, kind="annual", limit=3))
    assert rows
    assert all({"report_date", "title"} <= set(r) for r in rows)
    latest = cli.filings.latest(MAIN, kind="annual")
    assert isinstance(latest, dict) and latest.get("report_date")


def _assert_nonempty_rows_no_shells(obj, label: str, *, required: set[str] | None = None, allow_empty: bool = False):
    """通用语义断言：拒绝全空壳行；默认要求非空并可校验必填键。"""
    rows = _rows(obj)
    if not allow_empty:
        assert rows, f"{label}: 期望非空行表，实得空"
    for idx, r in enumerate(rows):
        assert isinstance(r, dict) and r, f"{label}[{idx}]: 非 dict 或空 dict"
        assert any(v not in (None, "", [], {}) for v in r.values()), (
            f"{label}[{idx}]: 全空壳行 {r}"
        )
        if required:
            assert required <= set(r), f"{label}[{idx}]: 缺少字段 {required - set(r)}"
    return rows


def test_forecast_yjyg(cli):
    rows = _assert_nonempty_rows_no_shells(
        cli.forecast.yjyg(MAIN, limit=3), "forecast.yjyg", allow_empty=True,
    )
    latest = cli.forecast.yjyg_latest(MAIN)
    if rows:
        assert isinstance(latest, dict) and any(v not in (None, "") for v in latest.values())
    else:
        assert latest is None or (isinstance(latest, dict) and bool(latest))


def test_forecast_yjkb(cli):
    rows = _assert_nonempty_rows_no_shells(
        cli.forecast.yjkb(MAIN, limit=3), "forecast.yjkb", allow_empty=True,
    )
    latest = cli.forecast.yjkb_latest(MAIN)
    if rows:
        assert isinstance(latest, dict) and any(v not in (None, "") for v in latest.values())
    else:
        assert latest is None or (isinstance(latest, dict) and bool(latest))


def test_forecast_next_disclosure(cli):
    row = cli.forecast.next_disclosure(MAIN)
    assert row is None or (isinstance(row, dict) and "report_date" in row)


def test_forecast_disclosure_history(cli):
    rows = _rows(cli.forecast.disclosure_history(MAIN, limit=3))
    assert rows
    assert all({"report_date", "report_type_name"} <= set(r) for r in rows)


def test_dividend_history_and_last(cli):
    rows = _rows(cli.dividend.history(MAIN, limit=5))
    assert rows
    last = cli.dividend.last(MAIN)
    assert isinstance(last, dict)
    assert {"announce", "ex_div", "dps", "total"} <= set(last)
    assert last == _rows(cli.dividend.history(MAIN, limit=1))[0]


def test_dividend_dps_and_ratios(cli):
    dps = cli.dividend.dps(MAIN)
    assert _is_num(dps) and dps > 0            # 元/股
    y = cli.dividend.yield_ttm(MAIN)
    p = cli.dividend.payout_ttm(MAIN)
    assert _is_num(y) and 0 < y < 1            # 小数口径：0.0396 = 3.96%
    assert p is None or (_is_num(p) and p >= 0)


def test_dividend_window_stats(cli):
    st = cli.dividend.window_stats(MAIN, "3y")
    assert set(st) == {"dps", "total", "count"}
    assert _is_num(st["dps"]) and st["dps"] > 0
    assert _is_num(st["total"]) and st["total"] > 0
    assert isinstance(st["count"], int) and st["count"] >= 1


def test_dividend_screeners(cli):
    assert isinstance(_call_or_xfail(cli.dividend.screen_quality, MAIN), bool)
    assert isinstance(_call_or_xfail(cli.dividend.screen_high_yield, MAIN), bool)
    assert isinstance(_call_or_xfail(cli.dividend.screen_undervalued_yield, MAIN), bool)


def test_dividend_history_fields_and_range(cli):
    rows = _rows(cli.dividend.history(MAIN, limit=5))
    assert rows
    assert {"dps", "total", "ex_div", "announce"} <= set(rows[0]), \
        "history() 应为扁平规范化行（不再 props 嵌套）"
    ranged = _rows(cli.dividend.history(MAIN, begin="2024-01-01", end="2026-10-22"))
    assert all("2024-01-01" <= str(r.get("ex_div"))[:10] <= "2026-10-22" for r in ranged)


# ---- 2.5 收息场景闭环（sys/income：榜单 memo 直读 / 原生批量诊断 / 日历 / 拆解）----

def test_income_rating_smoke(cli):
    env = cli.dividend.rating(top_n=3)
    if not env.get("ok"):
        assert env.get("meta", {}).get("error") == "COLD_CACHE"
        pytest.skip("收息榜 memo 未就绪（cron 未跑），稍后重试")
    rows = env["data"]["rows"]
    assert rows and rows[0]["rank"] == 1
    top = rows[0]
    assert isinstance(top["score"]["total"], int) and top["score"]["grade"] in (
        "strong", "good", "watch", "avoid")
    assert isinstance(top["gate_pass"], bool)
    # 批量档对账：同一 memo 下 batch 诊断的评分口径与榜单行一致（found 票必有档位）
    assert isinstance(env["meta"].get("universe"), int) and env["meta"]["universe"] > 0


def test_income_diagnose_batch_smoke(cli):
    env = cli.dividend.diagnose([MAIN, "600900"])
    assert env.get("ok") is True
    items = env["data"]["items"]
    assert len(items) == 2
    for it in items:
        assert it.get("found") is True
        sc = it.get("score") or {}
        assert isinstance(sc.get("total"), int)
        assert set(sc.get("flags") or []) <= {
            "payout_danger", "decaying_high_yield", "verify_data", "floor_blind"}


def test_income_calendar_smoke(cli):
    today = datetime.date.today()
    env = cli.dividend.calendar(today.strftime("%Y-%m-01"), today.strftime("%Y-%m-%d"))
    assert env.get("ok") is True
    assert isinstance(env["data"].get("count"), int)


def test_income_decomp_smoke(cli):
    env = cli.dividend.decomp(MAIN, years=3)
    assert env.get("ok") is True
    item = env["data"]["items"][0]
    assert item.get("ok") is True
    for key in ("total_return", "price_return", "dividend_return"):
        v = item.get(key)
        assert v is None or -1 <= v <= 50


def test_income_rating_all_smoke(cli):
    """全量收息榜（无 top_n 上限）：用 grade 过滤控制成本（全量触 1M 封顶）。"""
    env = cli.dividend.rating_all(grade="strong")
    if not env.get("ok"):
        assert env.get("error") == "COLD_CACHE"
        pytest.skip("收息榜 memo 未就绪（cron 未跑），稍后重试")
    rows = env.get("rows") or []
    assert rows and rows[0]["rank"] == 1
    assert isinstance(env.get("universe"), int) and env["universe"] > 0


def test_income_decomp_one_smoke(cli):
    """单票拆解原生 MAP（19 键）：口径与 decomp 一致、不套信封。"""
    pkg = cli.dividend.decomp_one(MAIN, years=3)
    assert isinstance(pkg, dict) and pkg.get("ok") is True
    for key in ("total_return", "price_return", "dividend_return"):
        v = pkg.get(key)
        assert v is None or -1 <= v <= 50
    assert isinstance(pkg.get("monthly"), list) and pkg.get("monthly")


def test_index_members_history_smoke(cli):
    # 2.5 并发会话新面（indices.members_daily 前向 PIT）：上游刚部署，宽松冒烟
    env = _call_or_xfail(cli.index.members_history, "index.hs300", begin="2026-11-01")
    if isinstance(env, dict) and "ok" in env:
        assert env.get("ok") is True


def test_kline_query_bars_live(cli):
    rows = _call_or_xfail(cli.call, "kline.query_bars_live", sym=MAIN, limit=3)
    assert isinstance(rows, list)


# ---------------------------------------------------------------- 选股 screener
def test_screener_predicates(cli):
    """单票筛选器恒返回 bool（涨停/跌停/均线/动量/回撤/放量各抽一；未命中 False 合法）。"""
    assert isinstance(_call_or_xfail(cli.screener.screen_limit_up, MAIN), bool)
    assert isinstance(_call_or_xfail(cli.screener.screen_limit_down, MAIN), bool)
    assert isinstance(_call_or_xfail(cli.screener.screen_above_ma20, MAIN), bool)
    assert isinstance(_call_or_xfail(cli.screener.screen_ma60_up, MAIN), bool)
    assert isinstance(_call_or_xfail(cli.screener.screen_breakout_ma20, MAIN), bool)
    assert isinstance(_call_or_xfail(cli.screener.screen_momentum_20d, MAIN), bool)
    assert isinstance(_call_or_xfail(cli.screener.screen_pullback_20d, MAIN), bool)
    assert isinstance(_call_or_xfail(cli.screener.screen_volume_spike, MAIN), bool)


def test_screener_breadth_summary(cli):
    """涨跌全景：家数守恒；*_pct 为小数（2.0 契约，0.803=80.3%），median_pct 同口径。"""
    s = _call_or_xfail(lambda: cli.screener.index_breadth_summary())
    assert {"total", "up", "down", "flat", "up_pct", "down_pct", "median_pct"} <= set(s)
    assert s["up"] + s["down"] + s["flat"] == s["total"] and s["total"] > 1000
    assert 0 <= s["up_pct"] <= 1 and 0 <= s["down_pct"] <= 1
    assert -0.5 <= s["median_pct"] <= 0.5


def test_screener_breadth_bins(cli):
    """涨跌幅分桶：档位行齐全、家数合计与全景同量级。"""
    bins = _rows(_call_or_xfail(lambda: cli.screener.index_breadth_bins()))
    assert len(bins) >= 5
    assert {"label", "count", "pct_of_total"} <= set(bins[0])
    assert sum(b["count"] for b in bins) > 1000


def test_screener_bin_industries(cli):
    """分桶行业分布：行含 bin/industry/count（industry 为行业代码）。"""
    rows = _rows(_call_or_xfail(lambda: cli.screener.index_breadth_bin_industries()))
    assert rows
    assert {"bin", "industry", "count"} <= set(rows[0])


def test_screener_top_movers(cli):
    """涨跌榜：新合同行含 symbol/name/percent（小数）且按涨跌幅降序。

    服务端跑的是已部署脚本副本：本地上游 7615b7ea 的字段投影未部署前为
    values.$XXX 旧形态，此时 xfail（部署后自动转正）。
    """
    rows = _rows(_call_or_xfail(cli.screener.index_top_movers, 5))
    assert len(rows) == 5
    if "symbol" not in rows[0]:
        pytest.xfail("上游部署未含 7615b7ea 的 top_movers 字段投影（旧形态 values.$XXX）")
    assert {"symbol", "name", "percent"} <= set(rows[0])
    percents = [r["percent"] for r in rows]
    assert percents == sorted(percents, reverse=True), "涨幅榜应按涨跌幅降序"


def test_screener_query_market(cli):
    """全市场条件选股：一条表达式出 count + 行；count 与 limit 无关（防 topN 当全市场）。"""
    where = "$ROE_TTM_LAST > 0.30 && !$IS_SUSPEND"
    res = _call_or_xfail(lambda: cli.screener.query(where, limit=5))
    data = res.get("data") or {}
    assert data["count"] >= len(data["rows"]) and len(data["rows"]) <= 5
    row = _rows(data["rows"])[0]
    assert {"symbol", "name", "$ROE_TTM_LAST"} <= set(row)
    assert row["$ROE_TTM_LAST"] > 0.30
    only = _call_or_xfail(lambda: cli.screener.query(where, limit=0))
    only_data = only.get("data") or {}
    assert len(only_data["rows"]) == 0 and only_data["count"] == data["count"]


# ---------------------------------------------------------------- 参考 reference
def test_info_profile(cli):
    prof = cli.info.profile(MAIN)
    assert isinstance(prof, dict)
    assert prof.get("name") == "贵州茅台"
    assert prof.get("industry")


# ---------------------------------------------------------------- 单位口径：样本宇宙关系型不变量
@pytest.mark.parametrize("symbol", [*UNIVERSE, ETF])
def test_universe_invariants(cli, symbol):
    """每家样本公司一组调用（3 次 HTTP），全部关系型断言——不绑定任何单一公司量级：

    - volume(股)×close ≈ amount(元)（ETF 与个股同口径）
    - $MV_FREE_LAST ≤ $MV_LAST；分位 [0,1]；ROE 小数量级
    - $AMOUNT_LAST 与日 K amount 同量级（同为中心元，容时间戳差）
    - dividend.yield_ttm == $BONUS_RATE_TTM_LAST（分红公司跨接口恒等）
    运行时量级守护（声明 range）已内置于这些调用，未抛 DataError 本身即一项通过。
    """
    metrics_only = symbol == ETF
    codes = ["$MV_LAST", "$MV_FREE_LAST", "$AMOUNT_LAST", "$BONUS_RATE_TTM_LAST",
             "$PCT_PE_TTM_10Y_LAST", "$ROE_TTM_LAST"]
    m = {} if metrics_only else cli.indicator.metrics(symbol, codes)

    bars = _rows(cli.kline.bars(symbol, n=3))
    bar = bars[-1]
    v, c, a = bar["volume"], bar["close"], bar["amount"]
    assert v * c / a == pytest.approx(1.0, abs=1.5), \
        f"{symbol}: volume×close/amount={v * c / a:.4f}（volume 应为股、amount 应为元）"

    if metrics_only:
        return
    if _is_num(m.get("$MV_FREE_LAST")) and _is_num(m.get("$MV_LAST")):
        assert m["$MV_FREE_LAST"] <= m["$MV_LAST"] * 1.01, f"{symbol}: 流通市值 > 总市值"
    pct = m.get("$PCT_PE_TTM_10Y_LAST")
    if _is_num(pct):
        assert 0 <= pct <= 1, f"{symbol}: 10 年分位应为 [0,1] 小数，实际 {pct}"
    roe = m.get("$ROE_TTM_LAST")
    if _is_num(roe):
        assert -20 < roe < 20, f"{symbol}: ROE 应为小数量级，实际 {roe}"
    scale = m["$AMOUNT_LAST"] / a
    assert 0.02 < scale < 50, f"{symbol}: $AMOUNT_LAST/bars.amount={scale:.3g}，量级不一致"
    rate = m.get("$BONUS_RATE_TTM_LAST")
    if _is_num(rate) and rate > 0:  # 未分红公司跳过恒等式
        y = cli.dividend.yield_ttm(symbol)
        assert y == pytest.approx(rate, abs=1e-9), \
            f"{symbol}: yield_ttm={y} != $BONUS_RATE_TTM_LAST={rate}"


def test_forecast_amp_is_decimal(cli):
    """预告幅度已由 SDK 换算为小数：|amp| 远小于百分数口径（预增 153.6% → 1.536）。"""
    rows = _rows(cli.forecast.yjyg("688008", limit=2))  # 样本期内有预告的标的
    amps = [r[k] for r in rows for k in ("np_amp_lower", "np_amp_upper")
            if _is_num(r.get(k))]
    assert amps, "样本应包含预告幅度字段"
    assert all(abs(a) < 20 for a in amps), f"预告幅度应为小数口径，实际 {amps}"


def test_yjkb_yoy_matches_underlying(cli):
    """快报同比为小数且与行内金额自洽：np_yoy ≈ netprofit/netprofit_ly - 1。"""
    rows = _rows(cli.forecast.yjkb("603092", limit=1))
    assert rows
    r = rows[0]
    if _is_num(r.get("np_yoy")) and r.get("netprofit") and r.get("netprofit_ly"):
        expected = r["netprofit"] / r["netprofit_ly"] - 1
        assert r["np_yoy"] == pytest.approx(expected, rel=0.01), \
            f"np_yoy={r['np_yoy']} 与金额同比 {expected:.4f} 不一致"


def test_kline_volume_native_escape(cli):
    """逃生口语义：_units="native" 返回脚本原生单位（手），与默认（股）差 ×100。"""
    base = _rows(cli.kline.bars(MAIN, n=1))[0]
    native = cli.call("kline.query_bars", sym=MAIN, limit=1, _units="native")
    row = native[0] if isinstance(native, list) else native
    assert row["volume"] * 100 == pytest.approx(base["volume"], rel=1e-9), \
        "native 应为手原值、默认应为股（×100）"


# ---------------------------------------------------------------- 经营分部
def test_segments_business_and_income(cli):
    """分部行：期内收入降序、金额元量级、毛利率小数；标签维占比求和≈1。

    segments.business 已于 4.25.0、segments.income 已于 4.29.0 移除（重叠收缩）：
    业务线单期截面取 history(dimension="business", n=1, sampling="quarter") 最新期行；
    主营标签行改从 snapshot() 的 income 块取（单维 income 面已移除）。
    """
    rows = _rows(cli.segments.history(MAIN, dimension="business", n=1,
                                      sampling="quarter"))
    assert rows, "茅台应有业务线分部（茅台酒/系列酒）"
    trs = [r["tr"] for r in rows]
    assert trs == sorted(trs, reverse=True), "分部行应按收入降序"
    assert all(0 < r["tr"] < 1e13 for r in rows), "收入应为元量级"
    assert {r["period"] for r in rows}, "history 行应带期次锚点"
    for r in rows:
        if r["margin"] is not None:
            assert -5 < r["margin"] <= 1, f"毛利率应为小数：{r['name']}={r['margin']}"

    snap = cli.segments.snapshot(MAIN)
    inc = _rows(snap.get("income") or [])
    total = sum(r["ratio"] for r in inc)
    assert total == pytest.approx(1.0, abs=0.01), f"主营标签占比求和应≈1，实际 {total}"


def test_segments_collection_live(cli):
    """两源合集（4.34.0 收编）：rows 两源混排、clean 行带 dimension/source，
    rptdom 行带 domain（ops.product_revenue/cost_analysis），双源同键行带勾稽组。"""
    card = cli.segments.collection(MAIN)
    rows = _rows(card.get("rows") or [])
    assert rows, "茅台两源合集应有行"
    assert card.get("symbol") == MAIN, "合集应回带 symbol"
    assert card.get("completeness"), "应带分源覆盖块"
    srcs = {str(r.get("source") or "") for r in rows}
    assert "rptdom" in srcs, f"应含 rptdom 源行：{srcs}"
    assert "clean" in srcs, f"应含 clean 源行：{srcs}"
    for r in rows:
        if r.get("dimension"):  # clean 行
            assert r.get("source"), f"clean 行应带 source：{r}"
        if r.get("cross_source"):
            assert r.get("xg"), f"双源同键行应带勾稽组：{r}"


def test_segments_region_and_coverage(cli):
    """分地区明细：行带期次锚点、金额元量级；coverage 布尔自洽。

    segments.region 已于 4.29.0 移除（单期境内外聚合随面收缩）：分地区改取
    history(dimension="region", n=1, sampling="quarter") 明细行，境内外占比
    由调用方按披露名目归桶。
    """
    rows = _rows(cli.segments.history(MAIN, dimension="region", n=1,
                                      sampling="quarter"))
    assert rows, "茅台应有分地区明细行"
    assert {r["period"] for r in rows}, "region 明细行应带期次锚点"
    assert all(0 < r["tr"] < 1e13 for r in rows), "收入应为元量级"
    assert {r["source"] for r in rows} <= {"clean", "raw"}, "行内 source 判别列"

    cov = cli.segments.coverage(MAIN)
    assert isinstance(cov.get("has_business"), bool)


def test_segments_products_varies_by_company(cli):
    """products 维因公司披露而异：制造业有值、无披露公司为空表（不报错）。

    segments.products 已于 4.25.0 移除（重叠收缩）：单期截面改取
    history(dimension="products", n=1, sampling="quarter")。
    """
    rows = _rows(cli.segments.history("000333", dimension="products", n=1,
                                      sampling="quarter"))
    assert rows, "美的应有产品分部"
    assert all(0 < r["tr"] < 1e13 for r in rows)
    empty = _rows(cli.segments.history("600519", dimension="products", n=1,
                                       sampling="quarter"))  # 茅台产品维为空（走业务维）
    assert empty == []


def test_segments_periods_and_snapshot(cli):
    periods = cli.segments.periods(MAIN)
    assert isinstance(periods, dict) and periods.get("clean_last")
    snap = cli.segments.snapshot(MAIN)
    assert isinstance(snap, dict) and "business" in snap and "coverage" in snap


def test_segments_history_multi_period(cli):
    """history：行带期次/口径判别列、end_date 升序、ratio 分母（total）自洽。"""
    rows = _rows(cli.segments.history("000333", dimension="business", n=3))
    assert rows, "美的业务线多期应有数据"
    need = {"period", "end_date", "report_type", "dimension", "source", "name",
            "tr", "cost", "margin", "ratio", "total"}
    assert need <= set(rows[0]), sorted(set(rows[0]))
    assert {r["source"] for r in rows} <= {"clean", "raw"}
    dates = [r["end_date"] for r in rows]
    assert dates == sorted(dates), "期次必须升序"
    by_period: dict[str, float] = {}
    for r in rows:
        by_period[r["period"]] = by_period.get(r["period"], 0.0) + r["tr"]
    for r in rows:
        assert r["total"] == pytest.approx(by_period[r["period"]], rel=1e-9)
        assert r["ratio"] == pytest.approx(r["tr"] / r["total"], rel=1e-9)


def test_period_anchors_p0_smoke(cli):
    """P0 期次锚点 live 冒烟：11 个有真实来源的面逐个自证。"""
    hgt = _rows(cli.equity.query_hgt(MAIN, limit=2))
    assert hgt and hgt[0].get("trade_date"), "hgt 行缺 trade_date"
    cap = cli.equity.query_capital_change(MAIN)
    assert isinstance(cap, dict) and cap.get("end_date"), "股本行缺 end_date"
    at = cli.equity.query_capital_change_at("000002", 2025, "Q4")
    if at:
        assert at.get("annual") == 2025 and at.get("sampling") == "Q4"
        assert at.get("end_date")
    val = _rows(cli.sw.valuation(2))
    assert val and val[0].get("as_of"), "sw.valuation 行缺 as_of"
    sh = _rows(cli.sw.share(MAIN))
    assert sh and sh[0].get("report_period") and "period_mixed" in sh[0]
    b = _rows(cli.board.concept_members("白酒", 2))
    assert b and b[0].get("trade_date"), "概念成份行缺 trade_date"
    got = cli.indicator.get(MAIN, "$PE_TTM_LAST", with_asof=True)
    assert got.get("as_of") and got.get("period"), got
    sc = cli.screener.query("$ROE_TTM_LAST > 0.15", limit=2)
    assert sc.get("as_of"), "选股信封 as_of 为空"


# ---------------------------------------------------------------- 估值历史统计
def test_valuation_hist_stats_live(cli):
    """600900 PB 3y：字段齐全、序列升序且与 count 一致、分位在 [0,1]。"""
    r = cli.valuation.hist_stats("600900", metric="pb", window="3y")
    assert r.get("ok") is True, r
    d = r["data"]
    assert {"avg", "current", "median", "min", "max", "pct", "count", "series"} <= set(d)
    assert d["count"] > 100 and len(d["series"]) == d["count"]
    assert 0 <= d["pct"] <= 1
    assert d["min"] <= d["median"] <= d["max"]
    dates = [str(pt["date"]) for pt in d["series"].to_dict("records")]
    assert dates == sorted(dates), "估值序列应按时间升序"


# ---------------------------------------------------------------- 每日估值宽表
def test_valuation_daily_basic_live(cli):
    """600519 近 60 日：信封形 + 长表字段合法 + as_of 新鲜（服务端物化表就绪后转真）。"""
    r = _call_or_xfail(
        lambda: cli.valuation.daily_basic("600519", begin="2026-09-01", end="2026-11-16",
                                          fields=["pe_ttm", "total_mv"]))
    assert r.get("ok") is True and hasattr(r.get("data"), "to_dict")
    assert r.get("as_of"), "缺 as_of（表内最新行日期）"
    for row in r["data"].to_dict("records"):
        assert row["symbol"] == "600519" and row["field"] in ("pe_ttm", "total_mv")
        assert isinstance(row["value"], (int, float))
    # 2026-11-19 新增：meta.window 段暴露读窗口截断（BACKLOG 缺口闭环）
    win = (r.get("meta") or {}).get("window") or {}
    assert win.get("scan_limit"), "缺 meta.window.scan_limit"
    assert isinstance(win.get("truncated"), bool), "缺 meta.window.truncated"
    # 2026-11-24：服务端按日期降序返回，门面必须归一为 (date, field) 升序
    pairs = [(row["date"], row["field"]) for row in r["data"].to_dict("records")]
    assert pairs == sorted(pairs), "长表应按 (date, field) 升序"


def test_valuation_daily_basic_multi_live(cli):
    """多票估值序列：一次 eval 两票，行合同与单票一致 + per_symbol 明细。"""
    r = _call_or_xfail(
        lambda: cli.valuation.daily_basic_multi(
            ["600519", "000001"], begin="2026-10-01", end="2026-11-16",
            fields=["pe_ttm"]))
    assert r.get("ok") is True and hasattr(r.get("data"), "to_dict")
    rows = r["data"].to_dict("records")
    syms = {row["symbol"] for row in rows}
    assert syms == {"600519", "000001"}, syms
    for row in rows:
        assert row["field"] == "pe_ttm"
        assert isinstance(row["value"], (int, float))
    per = (r.get("meta") or {}).get("per_symbol") or []
    assert {p["symbol"] for p in per} == {"600519", "000001"}, per
    for item in per:
        assert isinstance(item.get("count"), int)
        assert isinstance(item.get("truncated"), bool)
    # 2026-11-24：多票长表按 (symbol, date, field) 升序，每票内 date 升序
    keys = [(row["symbol"], row["date"], row["field"]) for row in r["data"].to_dict("records")]
    assert keys == sorted(keys), "多票长表应按 (symbol, date, field) 升序"


def test_valuation_daily_basic_coverage_live(cli):
    """可用范围发现：不拉序列，只回 window 元数据。"""
    r = _call_or_xfail(lambda: cli.valuation.daily_basic_coverage(
        "600519", begin="2023-01-01", end="2026-11-16"))
    assert r.get("ok") is True
    data = r.get("data") or {}
    assert data.get("as_of"), "缺 as_of"
    assert isinstance(data.get("truncated"), bool)
    assert int(data.get("scan_limit") or 0) > 0



# ------------------------------------------------- v1.5.0 七域冒烟（2026-10-27 起上游已部署，转真）


def test_equity_domain_smoke(cli):
    """股东治理域：逐接口真实调用与语义断言（禁橡皮图章）。"""
    # 必有数据的高频面：非空 + 无全空壳行 + 关键字段在场
    for label, fn, req in (
        ("equity.query_holder10", lambda: cli.equity.query_holder10("600519"), {"holder_name"}),
        ("equity.query_pledge_market", lambda: cli.equity.query_pledge_market(5), {"trade_date"}),
        ("equity.query_pledge_industry", lambda: cli.equity.query_pledge_industry(5), {"industry", "trade_date"}),
        ("equity.query_pledge_org", lambda: cli.equity.query_pledge_org(5), {"org_name"}),
        ("equity.query_institution_detail", lambda: cli.equity.query_institution_detail("600519", 5), {"report_date"}),
        ("equity.query_institution_summary", lambda: cli.equity.query_institution_summary("600519", 5), {"report_date"}),
        ("equity.query_hgt", lambda: cli.equity.query_hgt("600519", 5), {"org_name", "hold_shares"}),
        ("equity.query_executives", lambda: cli.equity.query_executives("600519"), {"person_name"}),
        ("equity.query_staff", lambda: cli.equity.query_staff("600519", 5), {"total"}),
        ("equity.query_holder10_history", lambda: cli.equity.query_holder10_history("600900", 3), {"holder_name"}),
        ("equity.query_exec_change_history", lambda: cli.equity.query_exec_change_history("600519", 20), {"holder_name"}),
        # 公司投资/重大合同六面（2026-12-07；600519 募投 1 行、000333 理财/证券、601668 合同）
        ("equity.query_raise_projects", lambda: cli.equity.query_raise_projects("600519", 20), {"item_name"}),
        ("equity.query_lt_equity", lambda: cli.equity.query_lt_equity("600519", 3), {"end_date", "book_value"}),
        ("equity.query_wealth_mgmt", lambda: cli.equity.query_wealth_mgmt("000333", 10), {"kind", "amount"}),
        ("equity.query_securities", lambda: cli.equity.query_securities("000333", 3), {"end_date", "market_value"}),
        ("equity.query_contract_stats", lambda: cli.equity.query_contract_stats("601668", 5), {"year"}),
        ("equity.query_contracts", lambda: cli.equity.query_contracts("601668", 10), {"contract_name"}),
    ):
        frame = _call_or_xfail(fn)
        _assert_nonempty_rows_no_shells(frame, label, required=req)
        # 2026-12-07 新面语义：期次/事件升序、比例小数（复用同一响应，不重复计费）
        if label == "equity.query_staff":
            assert list(frame["year"]) == sorted(frame["year"]), "员工构成应按 year 升序"
        elif label == "equity.query_holder10_history":
            assert list(frame["end_date"]) == sorted(frame["end_date"]), "十大股东多期应按期次升序"
            hkeys = list(zip(frame["end_date"], frame["rank"], strict=False))
            for d in set(frame["end_date"]):
                ranks = [r for dd, r in hkeys if dd == d]
                assert ranks == sorted(ranks), "同一期内 rank 应升序"
            assert frame["hold_ratio"].dropna().between(0, 1).all(), "hold_ratio 应为小数"
        elif label == "equity.query_exec_change_history":
            assert list(frame["end_date"]) == sorted(frame["end_date"]), "逐笔事件应按日期升序"
        elif label == "equity.query_lt_equity" or label == "equity.query_securities":
            assert list(frame["end_date"]) == sorted(frame["end_date"]), f"{label} 应按报告期升序"
        elif label == "equity.query_contract_stats":
            assert list(frame["year"]) == sorted(frame["year"]), "合同统计应按 year 升序"
        elif label == "equity.query_contracts":
            ykeys = list(frame["year"])
            assert ykeys == sorted(ykeys, reverse=True), "合同明细应按年度新→旧"
        elif label == "equity.query_wealth_mgmt":
            assert set(frame["kind"]) <= {"quota", "item"}, "kind 只允许 quota/item"
            assert frame["amount"].dropna().gt(0).all(), "额度/认购金额应为正（元）"

    # 事件稀疏面（600519 未必有质押/解禁/诉讼/违规）：若非空必无空壳行
    for label, fn in (
        ("equity.query_pledge_detail", lambda: cli.equity.query_pledge_detail("600519", 5)),
        ("equity.query_pledge_summary", lambda: cli.equity.query_pledge_summary("600519", 5)),
        ("equity.query_release", lambda: cli.equity.query_release("600519", 5)),
        ("equity.query_national_team", lambda: cli.equity.query_national_team("600519", 5)),
        ("equity.query_buyback_plan", lambda: cli.equity.query_buyback_plan("600519", 5)),
        ("equity.query_reorg", lambda: cli.equity.query_reorg("600519", 5)),
        ("equity.query_related_trade", lambda: cli.equity.query_related_trade("600519", 5)),
        ("equity.query_concert", lambda: cli.equity.query_concert("600519", 5)),
        ("equity.query_guarantee", lambda: cli.equity.query_guarantee("600519", 5)),
        ("equity.query_litigation", lambda: cli.equity.query_litigation("600519", 5)),
        ("equity.query_violation", lambda: cli.equity.query_violation("600519", 5)),
    ):
        _assert_nonempty_rows_no_shells(_call_or_xfail(fn), label, allow_empty=True)

    # 单对象接口：holdernum 必非空且户数 > 0；历史切点非空时须含有效键值
    hn = _call_or_xfail(lambda: cli.equity.query_holdernum("600519"))
    assert isinstance(hn, dict) and int(hn.get("holder_total_num") or 0) > 0, hn
    for label, fn in (
        ("equity.query_buyback_detail", lambda: cli.equity.query_buyback_detail("600519")),
        ("equity.query_exec_change", lambda: cli.equity.query_exec_change("600519")),
        ("equity.query_exec_change_at", lambda: cli.equity.query_exec_change_at("600519", 2024, "Q4")),
        ("equity.query_capital_change", lambda: cli.equity.query_capital_change("600519")),
        ("equity.query_capital_change_at", lambda: cli.equity.query_capital_change_at("600519", 2024, "Q4")),
    ):
        obj = _call_or_xfail(fn)
        assert obj is None or (isinstance(obj, dict) and bool(obj)), f"{label}: {obj!r}"


def test_equity_release_thick_view(cli):
    """解禁厚口径两接口（2026-12-03）：语义断言，禁纯类型+None。

    001389 是实锤有数据的次新股（10 个批次），用它做正例而非 600519（本源为空）。
    """
    # 批次：非空 + 必含日期 + 数量为正 + 占比可换算回总股本
    rows = _call_or_xfail(lambda: cli.equity.query_release_batches("001389", 60))
    records = rows.to_dict("records") if hasattr(rows, "to_dict") else list(rows)
    assert len(records) >= 5, f"001389 应有多个解禁批次，实测 {len(records)}"
    assert any(r.get("able_wan") and float(r["able_wan"]) > 0 for r in records), \
        "至少一批应有正的解禁数量"
    assert all(r.get("date") for r in records), "每批都必须有解禁日期"
    # 占比量级：total_pct 是百分数（不是 0.0057 这类小数）
    pcts = [float(r["total_pct"]) for r in records if r.get("total_pct") is not None]
    assert pcts and max(pcts) > 1.0, (
        f"total_pct 应为百分数量级（如 57.55），实测最大值 {max(pcts) if pcts else None}"
        "——若全是 0.00x 说明 ×100 错标回潮")
    # 用股数/占比反推总股本，各批应互相吻合（口径自洽的最强证据）
    implied = [float(r["able_wan"]) / (float(r["total_pct"]) / 100)
               for r in records
               if r.get("able_wan") and r.get("total_pct")]
    if len(implied) >= 2:
        lo, hi = min(implied), max(implied)
        assert hi / lo < 1.5, f"反推总股本各批应接近（{lo:.0f}~{hi:.0f} 万股），口径不一致"

    # 股东：信封四键齐 + total > shown（300910 实测 6,133 行）
    hold = _call_or_xfail(lambda: cli.equity.query_release_holders("300910", 20))
    assert isinstance(hold, dict) and {"rows", "total", "shown", "truncated"} <= set(hold), hold
    assert int(hold["total"]) > int(hold["shown"]), (
        f"300910 全量股东数应远超切片（total={hold['total']} shown={hold['shown']}）")
    assert bool(hold["truncated"]) is True, "截断时 truncated 必须为 True"
    assert len(hold["rows"]) == int(hold["shown"]), "rows 长度应与 shown 一致"
    assert all(r.get("LIMITED_HOLDER_NAME") for r in hold["rows"]), \
        "每行都应有股东名称（源端字段名原样）"


def test_blocktrade_read_face(cli):
    """大宗交易：单票历史 date 升序、成交额≈价×量；单日榜成交额降序。"""
    out = _call_or_xfail(lambda: cli.blocktrade.by_symbol("000001", 5))
    rows = out.to_dict("records") if hasattr(out, "to_dict") else list(out)
    assert rows, "000001 应有大宗交易历史（2010 至今全量已回补，4,100 个交易日）"
    dates = [str(r["date"]) for r in rows]
    assert dates == sorted(dates), f"单票历史必须 date 升序：{dates}"
    for r in rows:
        assert float(r["volume"]) > 0 and float(r["amount"]) > 0
        implied = float(r["price"]) * float(r["volume"])
        assert abs(float(r["amount"]) - implied) / max(implied, 1) < 0.01, (
            f"amount 与 price×volume 偏离过大：{r}")
    day = _call_or_xfail(lambda: cli.blocktrade.by_date(dates[-1], 5))
    day_rows = day.to_dict("records") if hasattr(day, "to_dict") else list(day)
    assert day_rows, "最新一笔所在交易日应有全市场榜"
    amounts = [float(r["amount"]) for r in day_rows]
    assert amounts == sorted(amounts, reverse=True), "单日榜必须成交额降序"


def test_holdertrade_read_face(cli):
    """股东增减持：单票历史 date 升序、方向枚举合法；单日榜变动股数降序。"""
    out = _call_or_xfail(lambda: cli.holdertrade.by_symbol("600519", 5))
    rows = out.to_dict("records") if hasattr(out, "to_dict") else list(out)
    if not rows:
        pytest.skip("holdertrade 尚未回补（采集部署后解除此跳过）")
    dates = [str(r["date"]) for r in rows]
    assert dates == sorted(dates), f"单票历史必须 date 升序：{dates}"
    for r in rows:
        assert str(r["direction"]) in ("增持", "减持"), r
        assert float(r["change_vol"]) > 0, r
    day = _call_or_xfail(lambda: cli.holdertrade.by_date(dates[-1], 5))
    day_rows = day.to_dict("records") if hasattr(day, "to_dict") else list(day)
    assert day_rows, "最新一笔所在公告日应有全市场榜"
    vols = [float(r["change_vol"]) for r in day_rows]
    assert vols == sorted(vols, reverse=True), "单日榜必须变动股数降序"


def test_limitlist_read_face(cli):
    """涨跌停/炸板榜（4.30.0）：单票历史 date 升序、榜别枚举合法；单日榜全榜随行。"""
    out = _call_or_xfail(lambda: cli.limitlist.by_symbol("000066", 5))
    rows = out.to_dict("records") if hasattr(out, "to_dict") else list(out)
    if not rows:
        pytest.skip("limitlist 回补后样本未落（采集部署后解除此跳过）")
    dates = [str(r["date"]) for r in rows]
    assert dates == sorted(dates), f"单票历史必须 date 升序：{dates}"
    for r in rows:
        assert str(r["limit"]) in ("U", "D", "Z"), r
    day = _call_or_xfail(lambda: cli.limitlist.by_date(dates[-1], 200))
    day_rows = day.to_dict("records") if hasattr(day, "to_dict") else list(day)
    assert day_rows, "最近事件所在交易日应有全市场榜"
    for r in day_rows:
        assert str(r["limit"]) in ("U", "D", "Z"), r
        assert -0.35 <= float(r["pct_chg"]) <= 0.35, r


def test_equity_institution_detail_fund_keys_live(cli):
    """机构明细基金维度（4.33.0）：基金行（fund_code 非空）带 netvalue_ratio 且
    SDK 已归一小数；非基金行两键缺省（NaN/None，不伪造 0 或空串）。"""
    import math

    out = _call_or_xfail(lambda: cli.equity.query_institution_detail("600900", 40))
    rows = out.to_dict("records") if hasattr(out, "to_dict") else list(out)
    assert rows, "600900 机构明细应有数据"

    def _missing(v):
        return v is None or (isinstance(v, float) and math.isnan(v))

    fund = [r for r in rows if not _missing(r.get("fund_code"))]
    if not fund:
        # 基金行是披露事件驱动（进前十大才有），无基金行时诚实跳过而非造红
        pytest.skip("600900 前 40 行无基金行（披露依赖，出现基金行后自动恢复断言）")
    for r in fund:
        assert not _missing(r.get("netvalue_ratio")), r
        assert 0.0 <= float(r["netvalue_ratio"]) <= 1.0, r  # ×100 未换算会在此爆
    for r in rows:
        if _missing(r.get("fund_code")):
            assert _missing(r.get("netvalue_ratio")), f"非基金行不得带占净值比: {r}"
    # begin/end 闭区间含末日整日（4.33.0 上游窗口修复的回归锁）。
    # 口径实证（2026-12-11）：窗口按 store 行 ts（披露/入库日）过滤、**非
    # report_date**——[2026-06-30] 命中的是 report_date=2026-03-31 的更新版本行，
    # raw 行不带 ts，故用自举锚：对无窗口结果的 distinct report_date（新→旧，
    # 最多 4 个）逐个试单日闭区间，至少一个非空。修复前零点截断使任何含行 ts 的
    # 单日闭区间恒空（watcher 10 轮探针实证），该锁对回归恒红。
    candidates = []
    for r in rows:
        d = str(r.get("report_date"))
        if d and d != "nan" and d not in candidates:
            candidates.append(d)
    full_keys = {
        (str(r.get("holder_name")), str(r.get("report_date")), str(r.get("fund_code")))
        for r in rows
    }
    hit = None
    for d in candidates[:4]:
        win = _call_or_xfail(lambda d=d: cli.equity.query_institution_detail(
            "600900", 5, begin=d, end=d))
        win_rows = win.to_dict("records") if hasattr(win, "to_dict") else list(win or [])
        if win_rows:
            hit = (d, win_rows)
            break
    assert hit, f"单日闭区间全空（窗口修复回归？候选：{candidates[:4]}）"
    anchor_day, anchor_rows = hit
    for r in anchor_rows:
        key = (str(r.get("holder_name")), str(r.get("report_date")), str(r.get("fund_code")))
        assert key in full_keys, f"窗口行不在全量结果中（窗口越界？）: {r}"


def test_option_read_face(cli):
    """期权（4.8）：主档合约行权价升序、C/P 枚举合法；bars date 升序、量=张。"""
    out = _call_or_xfail(lambda: cli.option.contracts("510050.SH"))
    rows = out.to_dict("records") if hasattr(out, "to_dict") else list(out)
    if not rows:
        pytest.skip("option 尚未回补（采集部署后解除此跳过）")
    codes = {str(r["code"]) for r in rows}
    assert all(c.endswith((".SH", ".SZ", ".CFX")) for c in codes), codes
    bars = _call_or_xfail(lambda: cli.option.bars(sorted(codes)[0], 5))
    bar_rows = bars.to_dict("records") if hasattr(bars, "to_dict") else list(bars)
    if bar_rows:
        dates = [str(r["date"]) for r in bar_rows]
        assert dates == sorted(dates), f"bars 必须 date 升序：{dates}"
    chain = _call_or_xfail(lambda: cli.option.chain("510050.SH", limit=10))
    chain_rows = chain.to_dict("records") if hasattr(chain, "to_dict") else list(chain)
    if chain_rows:
        strikes = [float(r["exercise_price"]) for r in chain_rows]
        assert strikes == sorted(strikes), "chain 必须行权价升序"


def test_st_lifecycle_read_face(cli):
    """ST/停复牌史：简称段按生效日升序、is_st 与简称一致；时间轴严格升序。"""
    out = _call_or_xfail(lambda: cli.stocks.name_history("000001"))
    rows = out.to_dict("records") if hasattr(out, "to_dict") else list(out)
    if not rows:
        pytest.skip("namechange 尚未回补（采集部署后解除此跳过）")
    starts = [str(r["start_date"]) for r in rows]
    assert starts == sorted(starts), f"简称段必须 start_date 升序：{starts}"
    for r in rows:
        assert bool(r["is_st"]) == ("ST" in str(r["name"]).upper()), r

    susp = _call_or_xfail(
        lambda: cli.stocks.suspend_history("600519", "2026-01-01", "2026-11-23"))
    susp_rows = susp.to_dict("records") if hasattr(susp, "to_dict") else list(susp)
    if susp_rows:
        sdates = [str(r["date"]) for r in susp_rows]
        assert sdates == sorted(sdates), f"停复牌必须 date 升序：{sdates[:3]}…"
        assert {str(r["type"]) for r in susp_rows} <= {"S", "R"}
        for r in susp_rows:
            assert len(str(r["date"])) == 10, r  # ISO YYYY-MM-DD

    lc = _call_or_xfail(lambda: cli.stocks.lifecycle("000001"))
    events = lc.to_dict("records") if hasattr(lc, "to_dict") else list(lc)
    assert events, "时间轴不应为空"
    dates = [str(e["date"]) for e in events]
    assert dates == sorted(dates), f"时间轴必须 date 升序：{dates[:3]}…"
    kinds = {str(e["kind"]) for e in events}
    assert kinds <= {"rename", "st_enter", "st_exit", "suspend", "resume"}, kinds
    assert "rename" in kinds, "000001 应有简称变更事件"


def test_board_concept_tags(cli):
    """概念标签：单票 tags 非空且去 s: 前缀；成份按代码升序。"""
    info = _call_or_xfail(lambda: cli.board.concepts_of("600519"))
    if info is None:
        pytest.skip("概念索引未物化（$CONCEPT_TAGS 为空）")
    tags = info.get("tags") or []
    assert tags, "600519 应有概念标签"
    assert not any(str(t).startswith("s:") for t in tags), f"tags 应去前缀：{tags[:3]}"

    members = _call_or_xfail(lambda: cli.board.concept_members("白酒", 50))
    rows = members.to_dict("records") if hasattr(members, "to_dict") else list(members)
    assert rows, "白酒概念应有成份股"
    syms = [str(r["symbol"]) for r in rows]
    assert syms == sorted(syms), f"成份应代码升序：{syms[:5]}"


def test_board_highlow(cli):
    """盘口异动：4 档窗口（20/60/90/240）position 边界与缺省排序；52 周显式拒绝。"""
    res = _call_or_xfail(lambda: cli.board.highlow("hi60", size=20))
    assert res["ok"] is True and isinstance(res["data"], dict)
    data = res["data"]
    assert data["indicator"] == "hi60" and data["window"] == "60d"
    assert data["direction"] == "high" and data["total"] >= 0
    rows = data["rows"]
    df = rows.to_dict("records") if hasattr(rows, "to_dict") else list(rows)
    assert len(df) <= 20
    for r in df:
        pos = r.get("range_position")
        if pos is not None:
            assert 0.99 <= float(pos) <= 1.0, f"hi60 range_position 越界：{pos}"
    positions = [float(r["range_position"]) for r in df
                 if r.get("range_position") is not None]
    assert positions == sorted(positions, reverse=True), "hi60 缺省应 range_position 降序"

    lo = _call_or_xfail(lambda: cli.board.highlow("lo60", size=5))
    assert lo["data"]["direction"] == "low"
    assert lo["data"]["desc"] is False, "lo60 缺省应升序（最弱在前）"

    # 多窗口批（4.18.0）：20/90/240 三档各验 window 串 + 方向 + position 边界
    for ind, win, direction in (("hi20", "20d", "high"), ("lo90", "90d", "low"),
                                ("hi240", "240d", "high"), ("lo240", "240d", "low")):
        r = _call_or_xfail(lambda ind=ind: cli.board.highlow(ind, size=5))
        assert r["ok"] is True, f"{ind} 应 ok"
        assert r["data"]["window"] == win and r["data"]["direction"] == direction, \
            f"{ind} window/direction 不符：{r['data']['window']}/{r['data']['direction']}"
        rr = r["data"]["rows"]
        rdf = rr.to_dict("records") if hasattr(rr, "to_dict") else list(rr)
        for row in rdf:
            pos = row.get("range_position")
            if pos is None:
                continue
            if direction == "high":
                assert 0.99 <= float(pos) <= 1.0, f"{ind} range_position 越界：{pos}"
            else:
                assert 0.0 <= float(pos) <= 0.01, f"{ind} range_position 越界：{pos}"

    with pytest.raises(Exception) as ei:
        cli.board.highlow("hi52w")
    assert "52 周" in str(ei.value) or "不提供" in str(ei.value), \
        f"52 周应显式拒绝：{ei.value}"


def test_futures_receipts(cli):
    """交易所仓单快照：行形齐、unit 非空、title 基本唯一（按月口径，非逐日历史）。"""
    df = _call_or_xfail(lambda: cli.futures.receipts())
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    if not rows:
        pytest.skip("该月无仓单档（上游按月 REPLACE，月初可能未抓取）")
    assert all(r["unit"] for r in rows), "每行应有 unit（吨/张）"
    titles = [r["title"] for r in rows]
    # 郑商所仓单表对红枣CJ/花生PK 会把同一行输出两遍（qty=0，2026-11-23 档实测），
    # 属上游原样数据；除这两项外重复即说明读面拼档出错。
    dup = {t for t in titles if titles.count(t) > 1}
    assert dup <= {"CZCE.红枣CJ", "CZCE.花生PK", "CZCE.菜籽RS"}, \
        f"非预期重复 title：{sorted(dup)}"
    assert {str(r["exchange"]) for r in rows} <= {"SHFE", "CZCE", "GFEX", "DCE"}


def test_futures_holding(cli):
    """每日持仓排名：按合约返回会员排名，vol 降序、合约一致。"""
    dates = _call_or_xfail(lambda: cli.call("futures.holding_dates"))
    if not dates:
        pytest.skip("无持仓排名档（采集器未跑）")
    probe = _call_or_xfail(lambda: cli.futures.holding(limit=1))
    rows0 = probe.to_dict("records") if hasattr(probe, "to_dict") else list(probe)
    if not rows0:
        pytest.skip("最新交易日无持仓行")
    contract = str(rows0[0]["contract"])
    df = _call_or_xfail(lambda: cli.futures.holding(contract=contract, limit=10))
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    assert rows, f"{contract} 应有会员排名行"
    assert all(str(r["contract"]) == contract for r in rows)
    vols = [float(r["vol"]) for r in rows]
    assert vols == sorted(vols, reverse=True), "应按成交量降序"
    assert {"broker", "long_hld", "short_hld"} <= set(rows[0])


def test_futures_wsr(cli):
    """仓单日报（仓库级）：品种过滤生效、18 列齐全、上游仓库名序（不排序）。"""
    dates = _call_or_xfail(lambda: cli.call("futures.wsr_dates"))
    if not dates:
        pytest.skip("无仓单日报档（采集器未跑）")
    probe = _call_or_xfail(lambda: cli.futures.wsr(limit=1))
    rows0 = probe.to_dict("records") if hasattr(probe, "to_dict") else list(probe)
    if not rows0:
        pytest.skip("最新交易日无仓单行")
    symbol = str(rows0[0]["symbol"])
    df = _call_or_xfail(lambda: cli.futures.wsr(symbol=symbol, limit=10))
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    assert rows, f"{symbol} 应有仓单行"
    assert all(str(r["symbol"]) == symbol for r in rows)
    assert {"warehouse", "vol", "unit", "exchange"} <= set(rows[0])
    assert len(df.columns) == 18, f"仓单行应 18 列，实际 {len(df.columns)}"


def test_futures_settle(cli):
    """每日结算参数：品种前缀过滤生效、合约升序、结算价为正。"""
    dates = _call_or_xfail(lambda: cli.call("futures.settle_dates"))
    if not dates:
        pytest.skip("无结算参数档（采集器未跑）")
    df = _call_or_xfail(lambda: cli.futures.settle(contract="CU"))
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    if not rows:
        pytest.skip("最新交易日无 CU 结算参数")
    contracts = [str(r["contract"]) for r in rows]
    assert all(c.startswith("CU") for c in contracts), "品种前缀过滤应生效"
    assert contracts == sorted(contracts), "应按合约升序"
    assert all(float(r["settle"]) > 0 for r in rows)


def test_futures_inventory(cli):
    """期货品种库存：日序列升序、增减自洽、单位随品种、截面与单品种同源、品种目录 79。"""
    rows = _call_or_xfail(lambda: cli.futures.inventory("RB", limit=50))
    recs = rows.to_dict("records") if hasattr(rows, "to_dict") else list(rows)
    if not recs:
        pytest.skip("期货库存无 RB 数据（采集器未跑）")
    dates = [str(r["date"]) for r in recs]
    assert dates == sorted(dates), "库存日序列应 date 升序"
    assert all(len(d) == 10 for d in dates), "date 应为 ISO YYYY-MM-DD"
    assert {str(r["symbol"]) for r in recs} == {"RB.SHF"}, "symbol 应归一为 RB.SHF"
    assert {str(r["unit"]) for r in recs} == {"吨"}, "RB 单位为吨"
    for prev, cur in zip(recs, recs[1:], strict=False):
        if cur.get("change") is not None:
            assert abs(float(prev["inventory"]) + float(cur["change"])
                       - float(cur["inventory"])) < 0.001, "change 应与相邻库存差自洽"
    last = recs[-1]
    assert float(last["inventory"]) >= 0, "库存量非负"
    # 截面与单品种同源（RB 最新一行 == inventory("RB", 1) 末行）
    one = _call_or_xfail(lambda: cli.futures.inventory("RB", limit=1))
    one_rows = one.to_dict("records") if hasattr(one, "to_dict") else list(one)
    assert one_rows and str(one_rows[-1]["date"]) == str(last["date"])
    assert float(one_rows[-1]["inventory"]) == float(last["inventory"])
    latest = _call_or_xfail(lambda: cli.futures.inventory_latest(exchange="SHFE"))
    latt = latest.to_dict("records") if hasattr(latest, "to_dict") else list(latest)
    assert len(latt) == 20, "SHFE 库存截面应为 20 品种"
    assert {str(x["exchange"]) for x in latt} == {"SHFE"}
    rb_lat = next((x for x in latt if str(x["variety_code"]) == "RB"), None)
    assert rb_lat is not None and str(rb_lat["date"]) == str(last["date"])
    assert float(rb_lat["inventory"]) == float(last["inventory"])
    vars_df = _call_or_xfail(lambda: cli.futures.inventory_varieties())
    vars_rows = vars_df.to_dict("records") if hasattr(vars_df, "to_dict") else list(vars_df)
    assert len(vars_rows) == 79, "品种目录应为 79 品种"
    assert {"code", "symbol", "name", "exchange", "unit"} <= set(vars_rows[0])


def test_futures_contracts(cli):
    """期货合约主档：精确代码单条可取，16 列 DATE 为 ISO，字段不泄漏内部键。"""
    df = _call_or_xfail(lambda: cli.futures.contracts("A1701.DCE", limit=1))
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    assert len(rows) == 1 and rows[0]["contract_code"] == "A1701.DCE"
    assert len(df.columns) == 16 and {"contract_code", "delist_date", "d_month"} <= set(df.columns)
    assert rows[0]["list_date"] == "2015-07-15"
    assert rows[0]["delist_date"] == "2017-01-16"
    assert rows[0]["d_month"] == "201701"


def test_futures_daily(cli):
    """期货全合约日线：单合约可取，15 列为合约日线字段，日期为 ISO。"""
    df = _call_or_xfail(lambda: cli.futures.daily("CU1811.SHF", limit=5))
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    assert rows, "CU1811.SHF 应有历史日线"
    assert len(df.columns) == 15
    assert {"contract_code", "trade_date", "pre_close", "pre_settle",
            "change1", "change2", "volume", "amount", "open_interest",
            "oi_chg"} <= set(df.columns)
    assert rows[0]["contract_code"] == "CU1811.SHF"
    assert len(str(rows[0]["trade_date"])) == 10


def test_gold_symbols(cli):
    """金交所现货品种清单：键带 .SGE 后缀、日期为 ISO、有成交的品种收盘为正。"""
    df = _call_or_xfail(lambda: cli.gold.symbols())
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    if not rows:
        pytest.skip("金交所现货无数据（采集器未跑）")
    assert all(str(r["symbol"]).endswith(".SGE") for r in rows)
    assert all(len(str(r["date"])) == 10 for r in rows)
    # 部分品种当期无成交（如 Au99.95/Au100g 停做），上游 close=0 → 不作正数断言，
    # 但至少要有一半品种有真实报价（否则说明读面整体取错）
    closes = [float(r["close"]) for r in rows if r.get("close") is not None]
    positive = [c for c in closes if c > 0]
    assert len(positive) >= max(len(closes) // 2, 1), closes
    # 主力品种必须有价：Au99.99 是探针基准（gold.symbols 的版本键就是它）
    assert any(str(r["code"]) == "Au99.99" and float(r["close"] or 0) > 0
               for r in rows), rows


def test_gold_bars(cli):
    """金交所现货日线：三品种口径自洽（vol×1000×close ≈ amount）、date 升序。"""
    df = _call_or_xfail(lambda: cli.gold.bars("Au99.99", n=10))
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    if not rows:
        pytest.skip("Au99.99 无日线（采集器未跑）")
    dates = [str(r["date"]) for r in rows]
    assert dates == sorted(dates), "date 应升序（旧→新）"
    assert all(str(r["symbol"]).endswith(".SGE") for r in rows)
    # 口径实证：价=元/克、量=千克、额=元 → vol×1000×close ≈ amount（容差 5%）
    checked = 0
    for r in rows:
        vol, close, amt = r.get("volume"), r.get("close"), r.get("amount")
        if not (vol and close and amt):
            continue
        checked += 1
        ratio = float(vol) * 1000.0 * float(close) / float(amt)
        assert 0.5 < ratio < 2.0, f"{r['date']} vol×1000×close/amount={ratio:.3f}"
    assert checked, "至少应有一行齐备 volume/close/amount"
    # percent 由 change1 派生：非空时应在合理带内，且不得全为 None
    pcts = [r["percent"] for r in rows if r.get("percent") is not None]
    if pcts:
        assert all(abs(float(p)) < 0.3 for p in pcts), pcts


def test_gold_query_bars(cli):
    """金交所现货区间日线：begin/end 下推生效、区间内日期单调。"""
    latest = _call_or_xfail(lambda: cli.gold.bars("Au99.99", n=1))
    rows0 = latest.to_dict("records") if hasattr(latest, "to_dict") else list(latest)
    if not rows0:
        pytest.skip("Au99.99 无日线（采集器未跑）")
    end = str(rows0[-1]["date"])
    df = _call_or_xfail(lambda: cli.gold.query_bars("Au99.99", "2026-11-01", end, 50))
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    if not rows:
        pytest.skip("区间内无数据")
    dates = [str(r["date"]) for r in rows]
    assert dates == sorted(dates)
    assert dates[0] >= "2026-11-01" and dates[-1] <= end


def test_kline_adj_factor(cli):
    """累计复权因子：hfq/nr 比值，除权间隔内恒定，非复权日应等于 hfq/nr 直比。"""
    df = _call_or_xfail(lambda: cli.kline.adj_factor("600519", n=5))
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    assert len(rows) == 5, rows
    factors = [float(r["factor"]) for r in rows]
    assert all(f > 0 for f in factors), factors
    # 600519 近 5 个交易日无除权（2026-11-24 实测 8.6469 恒定）
    assert len(set(round(f, 4) for f in factors)) == 1, factors
    # 与两次直取互证
    nr = cli.kline.bars("600519", n=1)
    hfq = cli.kline.bars("600519", n=1, adj="hfq")
    last_nr = float(nr["close"].iloc[-1])
    last_hfq = float(hfq["close"].iloc[-1])
    assert abs(factors[-1] - last_hfq / last_nr) < 1e-6
    # cn/hk 走 hfq（累计因子，长期递增），不得带 qfq 回退标记
    assert df.attrs.get("adj_basis") != "qfq", df.attrs


def test_us_adj_factor_falls_back_to_qfq():
    """美股 hfq 表 2026-03 停更 → adj_factor 必须回退前复权并显式标注口径。

    2026-12-02 部署后实测：此前 AAPL 返空表、BRK_B 因空表缺列直接抛
    ``adj_factor: 底层缺 date/close 列``（比文档写的「返空表」更糟）。
    回退后口径= ``qfq_close / nr_close``，末值恒 1（qfq 以最新价锚定）。
    """
    us = Client.from_env(market="us")
    for sym in ("AAPL", "BRK_B"):
        df = _call_or_xfail(lambda s=sym: us.kline.adj_factor(s, n=20))
        rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
        assert len(rows) == 20, f"{sym} 应返 20 行，实际 {len(rows)}"
        assert df.attrs.get("adj_basis") == "qfq", f"{sym} 未标注回退口径：{df.attrs}"
        assert "前复权" in (df.attrs.get("adj_note") or ""), df.attrs
        factors = [float(r["factor"]) for r in rows]
        assert all(f > 0 for f in factors), f"{sym} 因子非正：{factors}"
        # 前复权因子末值恒 1（qfq 锚在最新价）
        assert abs(factors[-1] - 1.0) < 1e-9, f"{sym} 末值应=1，实际 {factors[-1]}"
        # 与两次直取互证（逐行，不是抽样）
        nr = us.kline.bars(sym, n=20)
        qfq = us.kline.bars(sym, n=20, adj="qfq")
        merged = nr[["date", "close"]].merge(
            qfq[["date", "close"]], on="date", suffixes=("_nr", "_qfq"))
        expect = (merged["close_qfq"].astype(float)
                  / merged["close_nr"].astype(float)).tolist()
        assert len(expect) == len(factors)
        for got, want in zip(factors, expect, strict=True):
            assert abs(got - want) < 1e-12, f"{sym} 因子与直比不符：{got} vs {want}"


def test_index_bars_weekly(cli):
    """指数周线（SDK 聚合）：date 为周期末交易日、OHLC 关系成立、末值对齐日线。"""
    df = _call_or_xfail(lambda: cli.index.bars("index.hs300", freq="W", n=5))
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    assert len(rows) == 5, rows
    dates = [str(r["date"]) for r in rows]
    assert dates == sorted(dates)
    for r in rows:
        hi, lo = float(r["high"]), float(r["low"])
        assert hi >= max(float(r["open"]), float(r["close"])) - 1e-6
        assert lo <= min(float(r["open"]), float(r["close"])) + 1e-6
    # 末个周线 close == 最新交易日日线 close（周线含未走完的当前周）
    daily = cli.kline.bars("index.hs300", n=1)
    assert abs(float(rows[-1]["close"]) - float(daily["close"].iloc[-1])) < 1e-6


def test_board_concept_list(cli):
    """概念板块目录（日更物化档）：行形 name/count/members；count 降序、
    members 升序；与 concept_members 同源互证。"""
    df = _call_or_xfail(lambda: cli.board.concept_list())
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    assert rows, "概念目录应为非空（未物化会受控报错而非空表）"
    counts = [int(r["count"]) for r in rows]
    assert counts == sorted(counts, reverse=True), "应按成员数降序"
    top = rows[0]
    assert top["members"] == sorted(top["members"]), "members 应代码升序"
    assert int(top["count"]) == len(top["members"]), "count 应等于成员数"
    # 同源互证：任取一个真实概念名，concept_members 的代码应落在目录并集内
    probe = next((r for r in rows if r["name"].strip() == "白酒"), None)
    if probe is not None:
        ms = _call_or_xfail(lambda: cli.board.concept_members("白酒", 300))
        mrows = ms.to_dict("records") if hasattr(ms, "to_dict") else list(ms)
        in_list = {str(r["symbol"]) for r in mrows} & set(probe["members"])
        assert in_list, "concept_members 成员应与目录同源"



def test_board_moneyflow_three_sources(cli):
    """板块资金流：三源同口径（额=元、率=小数），指定日与最新日逐行一致。"""
    for src, _ in (("ths_concept", 300), ("ths_industry", 80), ("dc", 900)):
        out = _call_or_xfail(lambda src=src: cli.board.moneyflow_last(src, 5))
        rows = out.to_dict("records") if hasattr(out, "to_dict") else list(out)
        assert len(rows) == 5, f"{src} 应返回 5 行，实际 {len(rows)}"
        first = rows[0]
        assert first["source"] == src
        assert abs(float(first["net_amount"])) > 1e6, f"{src} 净额应为元量级"
        assert -1 < float(first["pct_change"]) < 1, f"{src} 涨跌幅应为小数"
    # 指定交易日回查与最新榜一致（同排序、同截断）
    last = _call_or_xfail(lambda: cli.board.moneyflow_last("ths_concept", 5))
    rows = last.to_dict("records") if hasattr(last, "to_dict") else list(last)
    day = rows[0]["date"]
    back = _call_or_xfail(lambda: cli.board.moneyflow("ths_concept", day, 5))
    back_rows = back.to_dict("records") if hasattr(back, "to_dict") else list(back)
    assert [r["code"] for r in rows] == [r["code"] for r in back_rows]


def test_limit_prices_snapshot(cli):
    """每日涨跌停价：全市场快照的规则价必须与当日封板收盘精确相等。"""
    out = _call_or_xfail(lambda: cli.stocks.limit_prices())
    rows = out.to_dict("records") if hasattr(out, "to_dict") else list(out)
    assert len(rows) > 4000, f"非停牌全市场应 >4000 行，实际 {len(rows)}"

    def band(sym: str) -> float:
        p2 = str(sym)[:2]
        if p2 in ("30", "68"):
            return 0.20
        if p2 in ("43", "83", "87", "88", "92"):
            return 0.30
        return 0.10

    near = mism = 0
    for r in rows:
        if r["rule"] not in ("main10", "gem20", "star20", "bse30"):
            continue
        pct = float(r["percent"] or 0)
        if abs(pct) >= band(r["symbol"]) - 0.001:
            near += 1
            want = r["limit_up"] if pct >= 0 else r["limit_down"]
            # 规则价与封板收盘允许 1 分钱舍入差（价格按分取整；29.97% 等
            # 未真正封板的样本不应进入 mismatch 统计）
            if want is not None and abs(float(want) - float(r["close"])) > 0.011:
                mism += 1
    assert near > 0, "当日应存在贴近涨跌停的样本"
    assert mism == 0, f"规则价与封板收盘不等：{mism}/{near}"

    one = _call_or_xfail(lambda: cli.stocks.limit_price("600519"))
    assert one is not None
    if one["limit_up"] is not None:
        assert float(one["limit_up"]) > float(one["limit_down"]) > 0


def test_limit_price_history_series(cli):
    """历史涨跌停价：逐日规则价、ST 5%、创业板改革、IPO 与除权参考价。"""
    out = _call_or_xfail(lambda: cli.stocks.limit_price_history("600519", n=60))
    rows = out.to_dict("records") if hasattr(out, "to_dict") else list(out)
    assert len(rows) >= 20, f"600519 近 60 日应返回足量行，实际 {len(rows)}"
    dates = [str(r["date"]) for r in rows]
    assert dates == sorted(dates), f"date 必须升序：{dates[:3]}…"
    for r in rows:
        if r["rule"] in {"main10", "main5", "gem10", "gem5",
                         "gem20", "star20", "bse30"}:
            assert float(r["limit_up"]) > float(r["limit_down"]) > 0

    # 主板 ST 5%：*ST天龙 2003-05-12/13 连续跌停（不是 10%）
    st = _call_or_xfail(lambda: cli.stocks.limit_price_history(
        "600234", begin="2003-05-12", end="2003-05-13"))
    st_rows = st.to_dict("records") if hasattr(st, "to_dict") else list(st)
    assert [r["rule"] for r in st_rows] == ["main5", "main5"]
    assert float(st_rows[0]["close"]) == float(st_rows[0]["limit_down"])
    assert float(st_rows[0]["low"]) == float(st_rows[0]["close"])

    # 主板 ST 制度切换：2026-05-06 起 5% → 10%（603021 ST华鹏/*ST华鹏）
    cut = _call_or_xfail(lambda: cli.stocks.limit_price_history(
        "603021", begin="2026-04-29", end="2026-05-08"))
    cut_rows = cut.to_dict("records") if hasattr(cut, "to_dict") else list(cut)
    pre = [r for r in cut_rows if str(r["date"]) < "2026-05-06"]
    post = [r for r in cut_rows if str(r["date"]) >= "2026-05-06"]
    assert pre and post, f"603021 应同时有 5/6 前后行：{cut_rows}"
    assert all(r["band"] == 0.05 and r["rule"] == "main5" for r in pre)
    assert all(r["band"] == 0.10 and r["rule"] == "main10" for r in post)

    # 创业板改革：2020-08-24 起 10% → 20%
    gem = _call_or_xfail(lambda: cli.stocks.limit_price_history(
        "300750", begin="2020-08-21", end="2020-08-24"))
    gem_rows = gem.to_dict("records") if hasattr(gem, "to_dict") else list(gem)
    assert [r["band"] for r in gem_rows] == [0.10, 0.20]
    assert float(gem_rows[-1]["basis"]) == 192.23

    # 科创板 IPO 前 5 个交易日无涨跌幅（rule=ipo，价格为空）
    ipo = _call_or_xfail(lambda: cli.stocks.limit_price_history(
        "688981", begin="2020-07-16", end="2020-07-24"))
    ipo_rows = ipo.to_dict("records") if hasattr(ipo, "to_dict") else list(ipo)
    assert [r["rule"] for r in ipo_rows[:5]] == ["ipo"] * 5
    assert all(r["limit_up"] is None or r["limit_up"] != r["limit_up"]
               for r in ipo_rows[:5])

    # 除权参考价：600519 2024-06-19 除息 30.876 元，前收 1490.62（非 1521.5）
    ex = _call_or_xfail(lambda: cli.stocks.limit_price_history(
        "600519", begin="2024-06-19", end="2024-06-19"))
    ex_rows = ex.to_dict("records") if hasattr(ex, "to_dict") else list(ex)
    assert len(ex_rows) == 1 and str(ex_rows[0]["date"]) == "2024-06-19"
    assert abs(float(ex_rows[0]["basis"]) - 1490.62) < 0.01
    assert float(ex_rows[0]["limit_up"]) == 1639.68


def test_holdernum_history_series(cli):
    """股东户数历史（raw 多期档）：日期升序、末期与快照同值、比例=小数。"""
    out = _call_or_xfail(lambda: cli.equity.query_holdernum_history("600519", 8))
    rows = out.to_dict("records") if hasattr(out, "to_dict") else out
    assert rows, "600519 应有股东户数历史"
    dates = [str(r["end_date"]) for r in rows]
    assert dates == sorted(dates), f"end_date 必须升序：{dates[:3]}…"
    assert len(set(dates)) == len(dates), "end_date 不得重复"
    last = rows[-1]
    assert int(last["holder_total_num"]) > 0
    assert 0 <= float(last["hold_ratio_total"]) <= 1, "比例必须已归一为小数"
    snap = _call_or_xfail(lambda: cli.equity.query_holdernum("600519"))
    assert snap is not None
    assert str(snap["end_date"])[:10] == str(last["end_date"])
    assert int(snap["holder_total_num"]) == int(last["holder_total_num"])


def test_margin_domain_smoke(cli):
    rows = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.margin.query("600519", 5)),
        "margin.query",
        required={"trade_date", "fin_balance"},
    )
    dates = [str(r["trade_date"]) for r in rows]
    assert dates == sorted(dates), f"margin.query 须按日期升序：{dates}"
    assert float(rows[-1]["fin_balance"]) > 0
    # margin.latest 已于 4.25.0 移除：单行快查=query(limit=1) 末行（同一断言口径）
    one = _call_or_xfail(lambda: cli.margin.query("600519", 1))
    assert len(one) == 1 and float(one.iloc[0]["fin_balance"]) > 0
    # 4.31.0 margin.leverage（融资余额 ÷ 流通市值）：杠杆率=小数、date 升序
    lev = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.margin.leverage("600900", days=20)),
        "margin.leverage",
        required={"date", "fin_balance", "float_mv", "leverage_ratio"},
    )
    assert [str(r["date"]) for r in lev] == sorted(str(r["date"]) for r in lev)
    ratios = [float(r["leverage_ratio"]) for r in lev
              if _is_num(r.get("leverage_ratio"))]
    assert ratios and all(0 < v < 1 for v in ratios), \
        f"杠杆率应为小数（0~1），实得 {ratios[:3]}"


def test_estimates_domain_smoke(cli):
    fc = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.estimates.query_forecast("600519", 5)),
        "estimates.query_forecast",
        required={"security_code", "eps1"},
    )
    assert any(_is_num(r.get("eps1")) and float(r["eps1"]) > 0 for r in fc)
    _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.estimates.query_forecast_detail("600519", 5)),
        "estimates.query_forecast_detail",
        required={"org_name", "eps1"},
    )
    rat = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.estimates.query_rating("600519", 5)),
        "estimates.query_rating",
        required={"security_code", "date_type", "compre_rating"},
    )
    assert len(rat[0]) == 12, f"estimates.query_rating 应为 12 列窄表，实得 {len(rat[0])}"
    rep = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.estimates.query_reports("600519", 5)),
        "estimates.query_reports",
        required={"security_code", "publish_date", "title", "org_sname"},
    )
    assert len(rep[0]) == 8, f"estimates.query_reports 应为 8 列窄表，实得 {len(rep[0])}"
    assert str(rep[0]["security_code"]) == "600519"
    assert len(str(rep[0]["publish_date"])) == 10 and "-" in str(rep[0]["publish_date"])


def test_cbond_domain_smoke(cli):
    quotes = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.cbond.latest_quotes()), "cbond.latest_quotes",
    )
    assert len(quotes) >= 50
    board = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.cbond.board()), "cbond.board",
    )
    assert len(board) >= 50
    _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.cbond.of_stock("300181")), "cbond.of_stock",
    )
    _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.cbond.query("123291")), "cbond.query", allow_empty=True,
    )
    hits = _call_or_xfail(lambda: cli.cbond.call_hits("123291", 130))
    assert isinstance(hits, (int, dict, list))
    kw = _call_or_xfail(lambda: cli.cbond.kline_window("123291", 30))
    assert isinstance(kw, dict) and bool(kw)
    _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.cbond.bars("123291", n=5)), "cbond.bars",
        required={"date", "close"},
    )
    codes = _call_or_xfail(lambda: cli.cbond.universe_codes())
    assert codes is not None and len(codes) >= 50


def test_cbond_terms_and_counts(cli):
    """条款档案与触发计数：terms 15 键、counts 三类窗口与计数。"""
    terms = _call_or_xfail(lambda: cli.cbond.terms("127119"))
    assert isinstance(terms, dict)
    assert {"bondCode", "bondName", "asOf"} <= set(terms)
    assert "resetClause" in terms and "callClause" in terms

    counts = _call_or_xfail(lambda: cli.cbond.counts("127119"))
    assert isinstance(counts, dict)
    assert {"callNeed", "callWindow", "resetNeed", "resetWindow"} <= set(counts)
    # 触发需天数应为正（窗口也是），计数非负
    assert counts["callNeed"] > 0 and counts["callWindow"] > 0
    for k in ("callHits", "resetHits", "putHits"):
        if k in counts and _is_num(counts[k]):
            assert counts[k] >= 0


def test_cbond_history_market_holders_share(cli):
    """近 N 日历史 / 市场截面 / 十大持有人 / 最新转股结果。"""
    hist = _call_or_xfail(lambda: cli.cbond.history("127119", 30))
    hist_rows = _rows(hist)
    assert len(hist_rows) > 0
    assert {"date", "close"} <= set(hist_rows[0])
    dates = [str(r["date"]) for r in hist_rows]
    assert dates == sorted(dates), "转债历史应按日期升序（旧→新）"

    mkt = _call_or_xfail(lambda: cli.cbond.market())
    assert isinstance(mkt, dict)
    assert {"n", "priceMedian", "premiumMedian", "discountN"} <= set(mkt)
    assert mkt["n"] > 50, "全市场转债只数应在百级"
    # 价格中位数应在面值 100 附近的合理区间
    if _is_num(mkt["priceMedian"]):
        assert 20 <= mkt["priceMedian"] <= 500

    holders = _call_or_xfail(lambda: cli.cbond.holders("127119"))
    # 十大持有人：契约是 dict 或行数组；两者都要求非空且有可识别的持有人键
    assert holders, "cbond.holders 返回空——报告未跑或该债无披露"
    if isinstance(holders, dict):
        assert any("holder" in str(k).lower() or "name" in str(k).lower()
                   for k in holders), f"持有人字段缺失：{sorted(holders)[:8]}"
    else:
        assert len(holders) > 0 and any(
            "holder" in str(k).lower() or "name" in str(k).lower()
            for k in holders[0]), "持有人行缺 name/holder 字段"

    share = _call_or_xfail(lambda: cli.cbond.latest_share("127119"))
    assert share, "cbond.latest_share 返回空——该债无转股结果披露"
    assert any(k in share for k in ("convertPrice", "convert_price", "remainSize",
                                    "remain_size", "convertedRatio")), (
        f"转股结果缺关键字段：{sorted(share)[:8]}")


def test_cbond_bars_row_shape(cli):
    """转债日线表：列转行后字段齐全、日期升序（2.0）、OHLC 关系成立、无缺失结构。"""
    rows = _call_or_xfail(cli.cbond.bars, "113050", n=5)
    if rows is None or len(rows) == 0:
        pytest.xfail("样本转债该窗口无数据")
    assert {"date", "open", "high", "low", "close"} <= set(rows.columns)
    dates = [str(d) for d in rows["date"]]
    assert dates == sorted(dates), "转债日线应按日期升序（2.0：旧→新）"
    for _, r in rows.iterrows():
        if all(_is_num(r.get(k)) for k in ("open", "high", "low", "close")):
            assert r["low"] <= min(r["open"], r["close"])
            assert r["high"] >= max(r["open"], r["close"])


def test_workout_index_intl_domain_smoke(cli):
    wb = _call_or_xfail(lambda: cli.workout.board())
    assert isinstance(wb, dict) and wb.get("ok") is True and wb.get("as_of")
    assert isinstance(wb.get("data"), dict) and "deals" in wb["data"]
    wq = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.workout.query("600567")),
        "workout.query", allow_empty=True,
    )
    assert isinstance(wq, list)
    assert _rows(_call_or_xfail(lambda: cli.index.keys()))
    members = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.index.members("index.hs300", "mv", 5)),
        "index.members",
    )
    assert len(members) == 5
    weights = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.index.weights("index.hs300", 5)),
        "index.weights",
    )
    assert len(weights) == 5
    v = _call_or_xfail(lambda: cli.index.valuation("index.hs300", 8))
    assert isinstance(v, dict) and bool(v)


def test_index_trend_long_history_and_industries(cli):
    """指数/行业历史 PE：周频整体法序列 + 按 window 取档的分位（真实服务端）。

    覆盖此前在 test_live 里完全没有的 ``index.trend`` / ``index.universe_keys``：
    静态覆盖面守护 ``test_all_core_interfaces_are_exercised_here`` 要求它们出现，
    但该守护本身受 ``WMSHARE_LIVE`` 门控，CI 从不执行，等于无契约。
    """
    # ① 宽基：序列应覆盖 10 年以上（周频约 700+ 点）；分位必须按窗口取档
    t3 = _call_or_xfail(lambda: cli.index.trend("index.hs300", "3y"))
    assert isinstance(t3, dict) and t3.get("ok") is True, "hs300 应有预热缓存"
    points = t3["data"]["points"]
    assert len(points) >= 500, f"宽基估值序列应覆盖 10 年（周频），实际 {len(points)} 点"
    dates = [str(d) for d in points["date"]]
    assert dates == sorted(dates), "points 必须升序（2.0：旧→新）"
    node = t3["data"]["pct"]["pe"]
    assert t3["data"]["pe_pct"] == pytest.approx(node["p3"]), \
        "3y 分位必须取 p3（服务端 p 恒为 5y，读 p 会静默错值）"
    t5 = _call_or_xfail(lambda: cli.index.trend("index.hs300", "5y"))
    assert t5["data"]["pe_pct"] == pytest.approx(t5["data"]["pct"]["pe"]["p5"])
    assert t3["data"]["pe_pct"] != pytest.approx(t5["data"]["pe_pct"]), \
        "3y 与 5y 分位不应相同（相同说明没按窗口取档）"

    # ② 申万一级行业：31 键都必须能取到历史
    keys = _call_or_xfail(lambda: cli.index.universe_keys("industry"))
    assert isinstance(keys, list) and len(keys) >= 20, f"行业键应约 31 个，实际 {keys}"
    bad = []
    for k in keys:
        r = _call_or_xfail(lambda k=k: cli.index.trend(k, "5y"))
        if not (isinstance(r, dict) and r.get("ok") and r.get("data", {}).get("n", 0) > 100):
            bad.append(k)
    assert not bad, f"以下行业键取不到估值历史（缓存未预热？）：{bad}"

    # ③ 红利键
    div = _call_or_xfail(lambda: cli.index.universe_keys("dividend"))
    assert isinstance(div, list) and div
    # intl 按市场路由：港股窄表 + 美股沽空/发行双市场语义断言
    hk = Client.from_env(market="hk")
    us = Client.from_env(market="us")
    ccass = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: hk.intl.query_ccass("00700", 5)),
        "intl.query_ccass", required={"query_date", "participant_id", "shareholding"},
    )
    assert len(ccass[0]) == 5
    sh = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: hk.intl.query_shareholders("00700", 5)),
        "intl.query_shareholders", required={"holder_name", "total_shares"},
    )
    assert len(sh[0]) == 8
    # 南向持股（4.37.0）：date/vol/ratio 三字段，日频序列
    hh = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: hk.intl.hk_hold("00700", 5)),
        "intl.hk_hold", required={"date", "vol", "ratio"},
    )
    assert len(hh[0]) >= 1
    rat = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: hk.intl.query_org_rating("00700", 5)),
        "intl.query_org_rating", required={"publish_date", "org_name"},
    )
    assert len(rat[0]) == 6
    pf = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: hk.intl.query_profit_forecast("00700", 5)),
        "intl.query_profit_forecast", required={"fiscal_year", "currency", "net_profit"},
    )
    assert len(pf[0]) == 8 and isinstance(pf[0]["fiscal_year"], int)
    pfd = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: hk.intl.query_profit_forecast_detail("00700", 5)),
        "intl.query_profit_forecast_detail",
        required={"publish_date", "org_name", "fiscal_year", "currency", "target_price_currency"},
    )
    assert len(pfd[0]) == 10
    pfd_dates = [str(r["publish_date"]) for r in pfd]
    assert pfd_dates == sorted(pfd_dates, reverse=True), (
        f"盈利预测明细应按更新日期降序：{pfd_dates}"
    )
    hk_ss = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: hk.intl.query_sellshort("00700", 5)),
        "intl.query_sellshort(hk)",
        required={"trade_date", "short_vol", "short_amt", "short_to_tot_rate"},
    )
    assert len(hk_ss[0]) == 7
    hk_dates = [str(r["trade_date"]) for r in hk_ss]
    assert len(hk_dates) == len(set(hk_dates)), f"港股沽空按交易日主键应唯一：{hk_dates}"
    assert float(hk_ss[0]["short_vol"]) > 0 and 0 <= float(hk_ss[0]["short_to_tot_rate"]) <= 1
    us_ss = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: us.intl.query_sellshort("BRK_B", 5)),
        "intl.query_sellshort(us)",
        required={"settle_date", "short_selling_shares"},
    )
    assert len(us_ss[0]) == 3 and float(us_ss[0]["short_selling_shares"]) > 0
    # begin/end 路由分支（→ 底层 intl.query_hk_sellshort / query_us_short_interest，
    # 2026-12-04 补：两窄面此前 live/样本双缺，守护网圈外）
    today = datetime.date.today()
    win_end = today.strftime("%Y-%m-%d")
    win_begin = (today - datetime.timedelta(days=90)).strftime("%Y-%m-%d")
    hk_ss_win = _assert_nonempty_rows_no_shells(
        _call_or_xfail(
            lambda: hk.intl.query_sellshort("00700", 5, begin=win_begin, end=win_end)
        ),
        "intl.query_hk_sellshort(经 begin/end 路由)",
        required={"trade_date", "short_vol", "short_amt"},
    )
    assert len(hk_ss_win[0]) == 7, "港股窄面恒 7 列"
    win_dates = [str(r["trade_date"]) for r in hk_ss_win]
    assert all(win_begin <= d <= win_end for d in win_dates), "日期滤窗必须生效"
    us_si_win = _assert_nonempty_rows_no_shells(
        _call_or_xfail(
            lambda: us.intl.query_sellshort("BRK_B", 5, begin=win_begin, end=win_end)
        ),
        "intl.query_us_short_interest(经 begin/end 路由)",
        required={"settle_date", "short_selling_shares"},
    )
    assert len(us_si_win[0]) == 3, "美股窄面恒 3 列"
    info = _call_or_xfail(lambda: us.intl.issue_info("BRK_B"))
    assert isinstance(info, dict) and bool(info)


def test_us_sec_filings_and_13f_smoke():
    """美股披露新面（2026-12）：SEC 申报清单 + 13F 三件套。

    口径契约（不是「有数据」那么简单）：
    - filings 行必须带可拼出的 EDGAR 原文 url，且 file_date 降序；
    - filing_forms 恒 18 类；
    - 13F roster 是**名单制 8 人**、holdings 的单季账本 positions 非空、
      holders 反查结果只含 roster 内 person_id。
    """
    us = Client.from_env(market="us")
    # 门面按 2.0 契约返回 DataFrame（_out 收口），断言前统一转 records——
    # 同文件其余 live 用例一律 `to_dict("records") if hasattr(...)`；这里此前
    # 写死 isinstance(list) 是测试缺陷（2026-12-02 部署后首跑抓到）。
    def _records(x):
        return x.to_dict("records") if hasattr(x, "to_dict") else list(x)

    forms = _records(_call_or_xfail(lambda: us.intl.filing_forms()))
    assert len(forms) == 18, f"发现面应 18 类，实际 {len(forms)}"
    assert all(r.get("form") for r in forms), f"类别行不得有空值：{forms}"

    doc = _call_or_xfail(lambda: us.intl.filing_doc("0001493152-26-050599"))
    assert isinstance(doc, dict), f"filing_doc 应返回 MAP：{doc!r}"
    assert doc.get("accession") == "0001493152-26-050599"
    assert doc.get("pdf_state") == "fetched" and doc.get("has_text") is True
    assert doc.get("file_key") and str(doc.get("oss_url", "")).startswith("https://")

    rows = _records(_call_or_xfail(lambda: us.intl.query_filings("AAPL", limit=10)))
    assert rows, "AAPL 应有申报行（发现链覆盖自 2016-12-20 起）"
    dates = [r.get("file_date") for r in rows]
    assert dates == sorted(dates, reverse=True), "file_date 必须降序（新→旧）"
    u = rows[0].get("url") or ""
    assert u.startswith("https://www.sec.gov/Archives/edgar/data/"), f"原文 url 异常：{u}"
    assert rows[0].get("file_date", "") >= "2016-12-20", "不得早于覆盖起点"

    tenk = _records(_call_or_xfail(
        lambda: us.intl.query_filings("AAPL", form="10-K", limit=5)))
    assert all(r.get("form") == "10-K" for r in tenk)

    recent = _records(_call_or_xfail(
        lambda: us.intl.query_filings_recent(7, form="8-K", limit=5)))
    assert recent
    assert all(r.get("form") == "8-K" for r in recent)
    recent_dates = [r.get("file_date") for r in recent]
    assert recent_dates == sorted(recent_dates, reverse=True), (
        f"近期申报必须按 file_date 降序：{recent_dates}"
    )
    week_floor = (datetime.date.today() - datetime.timedelta(days=8)).strftime("%Y-%m-%d")
    assert recent_dates[0] >= week_floor, (
        f"days=7 窗口下界必须生效（最新行 {recent_dates[0]} < {week_floor}）"
    )

    roster = _records(_call_or_xfail(lambda: us.intl.holdings13f_roster()))
    assert len(roster) == 8, f"13F 名单制应 8 人，实际 {len(roster)}"
    pids = {r["person_id"] for r in roster}
    assert "buffett" in pids
    for r in roster:
        assert {"person_id", "name", "latest", "position_count"} <= set(r)

    book = _call_or_xfail(lambda: us.intl.holdings13f_holdings("buffett"))
    assert isinstance(book, dict) and book.get("ok") is True
    pos = book.get("positions") or []
    assert pos, "最新季账本应有持仓行"
    assert {"cusip", "issuer", "shares", "value", "weight"} <= set(pos[0])
    assert book.get("scope"), "必须带口径说明字段"

    holders = _records(_call_or_xfail(lambda: us.intl.holdings13f_holders("AAPL")))
    assert {h["person_id"] for h in holders} <= pids, "反查结果必须落在名单内"
    assert all(h.get("action") in ("add", "trim", "hold", "exit") for h in holders)


def test_stocks_universe_industry_batch(cli):
    """v1.9.0 证券基础库：全市场列表 / 行业目录 / 行业成分 / 批量 500 长表。"""
    rows = _rows(_call_or_xfail(lambda: cli.stocks.list()))
    assert len(rows) > 5000
    assert {"symbol", "name", "industry", "industry_name", "listed"} <= set(rows[0].keys())
    l1 = _rows(_call_or_xfail(lambda: cli.stocks.industries(1)))
    assert len(l1) >= 20  # 申万一级 31 个
    banks = _rows(_call_or_xfail(lambda: cli.stocks.industry_members("银行")))
    assert 30 <= len(banks) <= 60
    assert all(str(r.get("industry", "")).startswith("industry.S48") for r in banks)
    codes = [r["symbol"] for r in rows[:500]]
    res = _call_or_xfail(lambda: cli.call_batch("kline.snapshot", codes))
    assert not res.errors and len(res.results) == 500
    df = res.to_df()
    assert len(df) == 500 and "symbol" in df.columns


def test_stocks_universe_hk_us_markets():
    hk = Client.from_env(market="hk")
    us = Client.from_env(market="us")
    hk_rows = _rows(_call_or_xfail(lambda: hk.stocks.list()))
    us_rows = _rows(_call_or_xfail(lambda: us.stocks.list()))
    assert len(hk_rows) > 2000 and len(us_rows) > 5000
    assert {"symbol", "name", "listed"} <= set(hk_rows[0].keys())
    l1 = _rows(_call_or_xfail(lambda: hk.stocks.industries(1)))
    assert l1  # hsi 一级 12 个；美股目录树暂缺不在此断言


def test_macro_domain_smoke(cli):
    """v1.11.0 宏观域：时序结构 + 原生口径数值型断言（业务值随发布漂移不绑死）。"""
    q = _call_or_xfail(lambda: cli.macro.query("$CPI", 3))
    assert isinstance(q, dict) and q.get("ok") is True
    qd = q["data"]
    assert qd.get("frequency") == "month" and qd.get("periods") == 3
    assert hasattr(qd.get("series"), "columns") and len(qd["series"]) == 3
    assert {"sas", "annual", "sampling", "value"} <= set(qd["latest"].keys())
    asof = _call_or_xfail(lambda: cli.macro.asof("$CPI"))
    assert _is_num(asof)  # 价格指数点（上年同期=100），原生口径
    assert _call_or_xfail(lambda: cli.macro.sampling_of("$GDP")) == "quarter"
    spots = _call_or_xfail(lambda: cli.macro.spots("$GDP", 3))
    assert isinstance(spots, list) and len(spots) == 3
    curve = _call_or_xfail(lambda: cli.macro.bond_curve("中债国债收益率曲线", "10年"))
    assert _is_num(curve)  # 小数口径（0.0168 = 1.68%）
    # 行业情报按披露名单精确匹配；掉榜/名单为空合法返回 None——只断言类型契约
    for r in (
        _call_or_xfail(lambda: cli.macro.nev_monthly("零跑", "sales")),
        _call_or_xfail(lambda: cli.macro.nev_weekly("零跑", "sales")),
        _call_or_xfail(lambda: cli.macro.avc_monthly("消费级摄像头", "volume")),
        _call_or_xfail(lambda: cli.macro.chinaiol_monthly("洗衣机", "volume")),
        _call_or_xfail(lambda: cli.macro.cpca_top("比亚迪汽车", "wholesale")),
        _call_or_xfail(lambda: cli.macro.phone_share("小米", "share")),
    ):
        assert r is None or _is_num(r)


def test_futures_metric_posture(cli):
    """$FUT_* 期货指标码姿势：symbol 绑任意 A 股代码（供 annual/sampling 上下文），
    合约键经 fut_symbol 经 ARGS 透传（国内 cn.SR.ZCE、外盘 global.CL）。"""
    v = _call_or_xfail(lambda: cli.indicator.get("600519", "$FUT_CLOSE"))
    assert _is_num(v), f"期货主力连续收盘应返数值，got {v!r}"
    batch = _call_or_xfail(lambda: cli.indicator.metrics(
        "600519", ["$FUT_CLOSE", "$FUT_VOLUME"], fut_symbol="global.CL"))
    assert isinstance(batch, dict) and _is_num(batch.get("$FUT_CLOSE"))
    has = _call_or_xfail(lambda: cli.indicator.get("600519", "$FUT_HAS"))
    assert has is True


def test_hk_us_valuation_codes_semantics():
    """港美估值码语义断言（2026-12-16 确权）：真实值、合理量级、防回归。

    此前港美估值只有美股 AAPL 常量实锚（tests/test_units.py），港股零测试。
    本测试锁：三市场倍数非空且在正数合理带（量级守护靠精选 range，这里锁
    语义）；00700 PE 10Y 分位 ∈ [0,1]。外部对拍参照：00700 PE ≈11.3（独立
    数据源 2026-12-16），显著偏离即上游口径变化信号。
    """
    hk = Client.from_env(market="hk")
    pe = _call_or_xfail(lambda: hk.indicator.get("00700", "$PE_TTM_LAST"))
    assert _is_num(pe) and 0 < pe < 1000, f"00700 PE 异常: {pe!r}"
    pct = _call_or_xfail(lambda: hk.indicator.get("00700", "$PCT_PE_TTM_10Y_LAST"))
    assert _is_num(pct) and 0 <= pct <= 1, f"00700 PE 分位异常: {pct!r}"
    us = Client.from_env(market="us")
    for sym, lo, hi in (("AAPL", 5, 200), ("MSFT", 5, 200)):
        v = _call_or_xfail(lambda s=sym: us.indicator.get(s, "$PE_TTM_LAST"))
        assert _is_num(v) and lo < v < hi, f"{sym} PE 异常: {v!r}"


def test_disclosure_currency_ccy_fin_semantics():
    """三市场财报计量货币 $CCY_FIN 语义锚（2026-12-17 实测）+ 港美 $CCY 陷阱钉。

    $CCY_FIN=财报计量货币：CN/HK=CNY（上游港股金额存储层已统一折算人民币）、
    US=公司货币（USD）。$CCY 在港美戳的是**上市货币**（00700=HKD、
    currency.xs 上游注记「不可信」）——两者差异钉死，防消费端把 $CCY 当
    披露币种用。CN 面三表另有逐期 currency/currencyName meta 行（read.xs
    2026-12-17 透出，prod 发布后由 statements 断言覆盖）。
    """
    cn = Client.from_env(market="cn")
    v = _call_or_xfail(lambda: cn.indicator.get("600519", "$CCY_FIN"))
    assert v == "CNY", f"600519 $CCY_FIN 异常: {v!r}"
    hk = Client.from_env(market="hk")
    for sym in ("00700", "00005"):
        fin = _call_or_xfail(lambda s=sym: hk.indicator.get(s, "$CCY_FIN"))
        assert fin == "CNY", f"{sym} $CCY_FIN 应为 CNY（存储折算口径）: {fin!r}"
        ccy = _call_or_xfail(lambda s=sym: hk.indicator.get(s, "$CCY"))
        assert ccy == "HKD", f"{sym} $CCY 应为上市货币 HKD: {ccy!r}"
    us = Client.from_env(market="us")
    fin = _call_or_xfail(lambda: us.indicator.get("AAPL", "$CCY_FIN"))
    assert fin == "USD", f"AAPL $CCY_FIN 异常: {fin!r}"


def test_us_kline_daily_bars():
    """美股日 K（上游 us_kline_daily 管线已落库）：合同级断言。

    调度已转正（2026-11-09 daily DAG 启用 + us_dayk_eod 翻闸）：
    新鲜度门禁收紧为末根 ≥ 今天-5 自然日（容忍长周末），另锁结构与升序（2.0）。
    """
    us = Client.from_env(market="us")
    bars = _call_or_xfail(lambda: us.kline.bars("AAPL", n=5))
    assert len(bars) == 5
    assert {"date", "close", "volume"} <= set(bars.columns)
    dates = [str(d) for d in bars["date"]]
    assert dates == sorted(dates), "bars 应按日期升序（2.0：旧→新）"
    last = datetime.date.fromisoformat(dates[-1])
    assert last >= datetime.date.today() - datetime.timedelta(days=5), (
        f"美股日K末根 {dates[-1]} 落后超过 5 个自然日（调度已转正）"
    )


def test_us_kline_week_month_bars():
    """美股周/月 K（上游日线本地聚合派生）：结构 + 与日 K 的同日收盘一致性。

    周/月 bar 是日线的纯函数：日期=周期末交易日、open=首日开、close=末日收。
    末根新鲜度按周期给宽（周 ≤ 12 天、月 ≤ 45 天，容忍长周末与月结算）。
    """
    us = Client.from_env(market="us")
    weekly = _call_or_xfail(lambda: us.kline.bars("AAPL", n=5, freq="W"))
    monthly = _call_or_xfail(lambda: us.kline.bars("AAPL", n=3, freq="M"))
    assert len(weekly) == 5
    assert len(monthly) == 3
    for bars, span in ((weekly, 12), (monthly, 45)):
        dates = [str(d) for d in bars["date"]]
        assert dates == sorted(dates), "周期 K 应按日期升序（2.0：旧→新）"
        assert {"date", "open", "high", "low", "close", "volume"} <= set(bars.columns)
        assert all(bars["low"] <= bars[["open", "close"]].min(axis=1))
        assert all(bars["high"] >= bars[["open", "close"]].max(axis=1))
        last = datetime.date.fromisoformat(dates[-1])
        assert last >= datetime.date.today() - datetime.timedelta(days=span), (
            f"美股周期K末根 {dates[-1]} 落后超过 {span} 天（派生链未跑或滞后）"
        )
    # 同日一致性：周期末日的 close == 当日日 K 的 close（聚合规则 close=末日收）
    daily = _call_or_xfail(lambda: us.kline.bars("AAPL", n=60))
    close_by_date = dict(zip(daily["date"], daily["close"], strict=False))
    for _, w in weekly.iterrows():
        wdate = str(w["date"])
        if wdate in close_by_date:
            assert abs(float(w["close"]) - float(close_by_date[wdate])) < 1e-6, (
                f"周K {wdate} 收盘 {w['close']} ≠ 日K {close_by_date[wdate]}")


def test_kline_week_month_cn_hk():
    """CN/HK 周/月 K 可读（服务端预派生；CN 来自上游预聚合，HK 来自日线派生）。"""
    cn = Client.from_env(market="cn")
    wk = _rows(_call_or_xfail(lambda: cn.kline.bars("600519", n=3, freq="W")))
    assert wk
    hk = Client.from_env(market="hk")
    hk_wk = _rows(_call_or_xfail(lambda: hk.kline.bars("00700", n=3, freq="W")))
    assert hk_wk


# ---------------------------------------------------------------- 覆盖面守护
def test_all_core_interfaces_are_exercised_here():
    """本文件必须覆盖 FRIENDLY_INDEX 的每个核心接口（防冒烟面回退）。"""
    src = Path(__file__).read_text(encoding="utf-8")
    missing = []
    for _, ns, method, _, _ in FRIENDLY_INDEX:
        if ns == "statements" and method in ("balance", "income", "cashflow"):
            if '["balance", "income", "cashflow"]' not in src:
                missing.append(f"{ns}.{method}")
            continue
        # 直接调用 <客户端>.ns.method(...) 或以可调用对象传入；客户端变量名可多样
        # （cli / hk / us——港美股披露须用对应市场客户端，见 test_workout_index_intl_domain_smoke）
        if f".{ns}.{method}(" not in src and f".{ns}.{method}," not in src:
            missing.append(f"{ns}.{method}")
    assert not missing, f"live 冒烟未覆盖：{missing}（共 {CORE_COUNT} 个核心接口）"


def test_v2_new_faces_smoke(cli):
    """2.0 P1/P2 新面 live 冒烟：calendar / margin 市场面 / futures（语义断言）。"""
    days = _call_or_xfail(lambda: cli.calendar.days("2026-01-01", "2026-03-31"))
    assert days is not None and len(days) > 40
    assert _call_or_xfail(lambda: cli.calendar.is_open("2026-01-05")) is True
    nxt = _call_or_xfail(lambda: cli.calendar.next("2026-01-30", 3))
    assert nxt is not None and len(nxt) == 3
    ms = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.margin.market_summary(5)), "margin.market_summary",
    )
    assert len(ms) >= 1
    univ = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.margin.universe(20)), "margin.universe",
    )
    assert len(univ) >= 1
    px = _call_or_xfail(lambda: cli.futures.get("RB.SHF", "close"))
    assert _is_num(px) and float(px) > 0
    snap = _call_or_xfail(lambda: cli.futures.snapshot("RB.SHF"))
    assert isinstance(snap, dict) and _is_num(snap.get("close")) and float(snap["close"]) > 0


def test_us_calendar_routes_by_market():
    """交易日历按市场路由（目录 1.1.0）：us 走 NYSE 年历、hk 无日历返空。

    修复前的缺陷是**静默错标**——hk/us 客户端拿到的是沪深交易日。所以这里的
    断言重点是「us 的日历与 cn 不同」，而不只是「us 有数据」：

    - 2026-11-26 感恩节：NYSE 休市、A 股开市 → us.is_open=False，cn.is_open=True
      是最锋利的一条判别（同一日期两市场结论相反）；
    - hk 无日历档：days 必须为空且不抛错（返空是如实表达，不是故障）。
    """
    us = Client.from_env(market="us")
    cn = Client.from_env(market="cn")
    hk = Client.from_env(market="hk")

    us_days = us.calendar.days("2026-11-01", "2026-11-30")
    us_rows = us_days.to_dict("records") if hasattr(us_days, "to_dict") else list(us_days)
    assert us_rows, "us 日历应有 2026-11 交易日（NYSE 年历）"
    us_dates = {str(r["date"]) for r in us_rows}
    assert "2026-11-26" not in us_dates, "感恩节（2026-11-26）NYSE 休市，不得出行"
    assert "2026-11-27" in us_dates, "感恩节次日应开市"

    # 同一天两市场结论相反 = 路由真的生效（而不是两边都读 cn 档）
    assert us.calendar.is_open("2026-11-26") is False, "us 感恩节应休市"
    assert cn.calendar.is_open("2026-11-26") is True, "A 股该日开市（未被 us 日历污染）"

    # next 必须跳过休市日
    nxt = us.calendar.next("2026-11-25", 2)
    nxt_rows = nxt.to_dict("records") if hasattr(nxt, "to_dict") else list(nxt)
    assert [str(r["date"]) for r in nxt_rows] == ["2026-11-27", "2026-11-30"], nxt_rows

    # hk：港交所年历（2026-07-01 香港回归纪念日休市，A 股/美股开市）
    hk_days = hk.calendar.days("2026-07-01", "2026-07-10")
    hk_rows = hk_days.to_dict("records") if hasattr(hk_days, "to_dict") else list(hk_days)
    assert hk_rows, "hk 日历应有 2026-07 交易日（港交所年历）"
    hk_dates = {str(r["date"]) for r in hk_rows}
    assert "2026-07-01" not in hk_dates, "香港回归纪念日（2026-07-01）港交所休市"
    assert hk.calendar.is_open("2026-07-01") is False, "hk 07-01 应休市"
    assert cn.calendar.is_open("2026-07-01") is True, "A 股 07-01 开市"
    assert us.calendar.is_open("2026-07-01") is True, "美股 07-01 开市"
    hk_nxt = hk.calendar.next("2026-06-30", 2)
    hk_nxt_rows = hk_nxt.to_dict("records") if hasattr(hk_nxt, "to_dict") else list(hk_nxt)
    assert [str(r["date"]) for r in hk_nxt_rows] == ["2026-07-02", "2026-07-03"], hk_nxt_rows


def test_kline_min_bars(cli):
    """历史 seal 档分时包（2026-11-28 起累积；指定日无档返回 []，缺省=最新档）。

    两条路径都要覆盖：显式 day（历史档）与缺省 day（最新已 seal 交易日）。
    断言加严到字段面——分时语义是「分钟收盘 + 量额累计」，``volume`` 累计
    必须单调不减（客户端差分得分钟增量的前提），首末桶落在交易时段内。
    """

    def _check(pkg, label):
        assert isinstance(pkg, dict), f"{label}: 期望 MAP，实得 {type(pkg).__name__}"
        assert "trading_day" in pkg, f"{label}: 缺 trading_day"
        bars = pkg.get("bars")
        assert isinstance(bars, list) and bars, f"{label}: bars 空"
        assert pkg.get("bar_n") == len(bars), (
            f"{label}: bar_n={pkg.get('bar_n')} != len(bars)={len(bars)}")
        hms = [str(b.get("hm") or "") for b in bars]
        assert hms[0] in ("0930", "0931"), f"{label}: 首桶 {hms[0]} 不在开盘附近"
        assert hms[-1] == "1500", f"{label}: 末桶 {hms[-1]} 不是收盘 1500"
        vols = [float(b.get("volume") or 0) for b in bars]
        assert vols[0] > 0, f"{label}: 首桶 volume 非正"
        assert all(a <= b for a, b in zip(vols, vols[1:], strict=False)), (
            f"{label}: volume 非单调不减——累计语义被破坏（差分增量会为负）")
        return pkg

    # 路径 1：显式交易日
    explicit = _call_or_xfail(cli.kline.min_bars, MAIN, "2026-11-27")
    if isinstance(explicit, dict):
        _check(explicit, "min_bars(day=2026-11-27)")
        # 路径 2：day 缺省 = 最新已 seal 交易日
        latest = _call_or_xfail(cli.kline.min_bars, MAIN)
        if isinstance(latest, dict):
            _check(latest, "min_bars(day=None)")
            assert latest["trading_day"] >= explicit["trading_day"], (
                "缺省应取最新档，实得比显式日更旧")

    # 路径 3：ETF 同入口（510300）；ETF 档从上线日起累积，无档返回 []，
    # 不强制有数据（部署首日前 live 绿不应被空档打红）。
    etf = _call_or_xfail(cli.kline.min_bars, "510300")
    assert isinstance(etf, (dict, list)), (
        f"ETF min_bars 期望 MAP/[]，实得 {type(etf).__name__}")
    if isinstance(etf, dict) and etf.get("bars"):
        _check(etf, "min_bars(510300)")

    # 路径 4：HK/US 同入口（2026-12 三市场；hk 5 位补零 / us ticker）。
    # hk/us 桶数不同（HK≈331/US≈391，US 收盘非 1500），不套 CN 的首末桶断言，
    # 只锁字段面 + 累计单调；无档返回 []（seal 上线首日前 live 绿不被打红）。
    for sym, label in (("00700", "min_bars(00700 hk)"), ("AAPL", "min_bars(AAPL us)")):
        x = _call_or_xfail(cli.kline.min_bars, sym)
        assert isinstance(x, (dict, list)), (
            f"{label} 期望 MAP/[]，实得 {type(x).__name__}")
        if isinstance(x, dict) and x.get("bars"):
            bars_x = x["bars"]
            assert x.get("bar_n") == len(bars_x), f"{label}: bar_n 与 bars 不一致"
            vols_x = [float(b.get("volume") or 0) for b in bars_x]
            assert all(a <= b for a, b in zip(vols_x, vols_x[1:], strict=False)), (
                f"{label}: volume 非单调不减——累计语义被破坏")


def test_kline_trades_min3s_coarse(cli):
    """当日 3 秒快照 / 3s K / CN 长周期兜底（2026-12-08 分钟/Tick 批）。

    三者都是 on-demand 外网面：收盘后/源限流可能返回空表，故只锁字段面，
    不强制有行；真正的数据可用性由 live 探针与成本实测单独守护。
    """
    trades = _call_or_xfail(cli.kline.trades_today, MAIN, 20)
    cols = set(getattr(trades, "columns", []))
    if cols:
        assert {"time", "last_price", "volume", "trades", "side"} <= cols, cols
        times = list(trades["time"])
        assert times == sorted(times), "trades_today 应按 time 升序"

    min3s = _call_or_xfail(cli.kline.min3s, MAIN, 20)
    cols3 = set(getattr(min3s, "columns", []))
    if cols3:
        assert {"time", "open", "high", "low", "close", "volume", "trades"} <= cols3, cols3
        times3 = list(min3s["time"])
        assert times3 == sorted(times3), "min3s 应按 time 升序"

    coarse = _call_or_xfail(cli.kline.min_bars_coarse, MAIN, 15, 20)
    cols_c = set(getattr(coarse, "columns", []))
    if cols_c:
        assert {"time", "open", "high", "low", "close", "volume", "amount"} <= cols_c, cols_c
        times_c = list(coarse["time"])
        assert times_c == sorted(times_c), "min_bars_coarse 应按 time 升序"


def test_composite_backtest_and_statements_indicators(cli):
    """组合面补齐：backtest.run 与 statements.indicators 端到端语义断言。"""
    bt = _call_or_xfail(
        lambda: cli.backtest.run("600519", begin="2025-01-01", end="2025-06-30", fast=5, slow=20),
    )
    assert isinstance(bt, dict) and {"summary", "trades", "equity"} <= set(bt)
    assert isinstance(bt["summary"], dict) and _is_num(bt["summary"].get("max_drawdown"))
    assert float(bt["summary"]["max_drawdown"]) <= 0.0

    ind = _assert_nonempty_rows_no_shells(
        _call_or_xfail(lambda: cli.statements.indicators("600519", years=2)),
        "statements.indicators", required={"k", "vals"},
    )
    assert len(ind) >= 10


def test_composite_cbond_daily_article_figures(cli, tmp_path):
    """组合面补齐：cbond.daily → cbond.article → cbond.figures 全链路闭环验证。"""
    payload = _call_or_xfail(lambda: cli.cbond.daily(top_n=5))
    assert isinstance(payload, dict) and {"facts", "top", "date"} <= set(payload)
    assert payload["top"], "cbond.daily top 不应为空"

    date_str = str(payload.get("data_date") or payload.get("date") or "20261203").replace("-", "")[:8]
    art = cli.cbond.article(payload, date=date_str)
    assert isinstance(art, dict) and {"source", "wechat"} <= set(art)
    assert len(str(art["source"])) > 100 and len(str(art["wechat"])) > 100

    pytest.importorskip("matplotlib")
    figs = cli.cbond.figures(payload, str(tmp_path), date=date_str)
    assert isinstance(figs, dict) and len(figs) >= 2
    for p in figs.values():
        assert Path(p).is_file() and Path(p).stat().st_size > 1000


def test_cbond_report_live(cli):
    """`cbond.report` 组合面 live 锚点（4.36.0 补齐唯一的组合面漏测）。

    `report` = daily → article → figures 一跳串完，此前是
    `test_live_coverage._MISSING_COMPOSITE_LIVE_DEBT` 里唯一剩余的面：
    没有任何 live 调用点，意味着「三连」在真实环境是否真的串得起来无人验证。
    本用例断言信封的六个键与 as_of 自证（不重跑 article/figures 的细节，
    那两项由 `test_composite_cbond_daily_article_figures` 覆盖）。
    """
    pytest.importorskip("matplotlib")
    env = _call_or_xfail(lambda: cli.cbond.report(top_n=5))
    assert isinstance(env, dict)
    assert {"payload", "article", "figures", "date", "as_of", "campaign"} <= set(env), \
        f"cbond.report 信封键缺失：{sorted(env)}"
    # as_of 必须自证数据截止日（YYYY-MM-DD）——组合面信封合同
    as_of = str(env.get("as_of") or "")
    assert len(as_of) == 10 and as_of[4] == "-" and as_of[7] == "-", \
        f"cbond.report as_of 必须是 YYYY-MM-DD：{as_of!r}"
    # payload 是 daily 的事实包（有 content、top 非空）
    payload = env["payload"]
    assert isinstance(payload, dict) and payload.get("top"), "payload.top 不应为空"
    assert len(str(env["article"].get("source") or "")) > 100, "源的正文过短"


def test_board_market_breadth_and_macro_calendar_live(cli):
    """Wave 1 底座读面：市场广度（额=元、率=小数、date 升序）与全球财经日历。"""
    bd = _call_or_xfail(lambda: cli.board.market_breadth(limit=5))
    assert hasattr(bd, "columns") and len(bd) >= 3
    dates = list(bd["date"])
    assert dates == sorted(dates), "market_breadth 必须按 date 升序"
    last = bd.iloc[-1]
    assert 0 <= float(last["up_ratio"]) <= 1, "up_ratio 须为小数口径"
    assert float(last["amount"]) > 1e11, "amount 须为元口径（千亿以上）"
    # 四板块涨停之和必须等于总涨停
    parts = sum(int(last[k]) for k in (
        "limit_up_main", "limit_up_st", "limit_up_chinext",
        "limit_up_star", "limit_up_bse"))
    assert parts == int(last["limit_up"]), (parts, int(last["limit_up"]))
    # 家数三分完备恒等式（SDK checker breadth_alive 同款）
    assert (bd["up"] + bd["down"] + bd["flat"] == bd["alive"]).all(), \
        "alive 必须 == up+down+flat（全行）"

    cal = _call_or_xfail(
        lambda: cli.macro.calendar(importance=3, record_type="economic", limit=5))
    assert hasattr(cal, "columns") and len(cal) >= 1
    assert set(cal["record_type"]) == {"economic"}
    assert all(int(x) >= 3 for x in cal["importance"])
    assert list(cal["date"]) == sorted(cal["date"]), "calendar 必须按 date 升序"
    # 无纲量指数/信心类源端无 unit 属正常语义（约 15.6%）；有 actual 且 title 含
    # 「率/%」的条目应带 unit
    pct_rows = cal[cal["title"].str.contains("%|率", na=False)]
    if len(pct_rows):
        assert pct_rows["unit"].notna().any(), "率类指标应有 unit 列"


def test_moneyflow_hsgt_and_market_live(cli):
    """W1-1 沪深港通与 A 股大盘资金流（额=元、率=小数、date 升序 + 口径切换核验）。"""
    hsgt = _call_or_xfail(lambda: cli.moneyflow.hsgt(limit=5))
    assert hasattr(hsgt, "columns") and len(hsgt) >= 3
    assert list(hsgt["date"]) == sorted(hsgt["date"])
    assert float(hsgt.iloc[-1]["north_money"]) > 1e10, "北向成交总额应为百亿/千亿元量级"
    # 恒等式（SDK checker hsgt_identity 同款；容差 1.5 万元=源端百万元舍入残差；
    # 2024-07-08 上游单日自身不符除外——该日不在近窗样本内）
    full = hsgt.dropna(subset=["north_money", "hgt", "sgt"])
    assert (abs(full["hgt"] + full["sgt"] - full["north_money"]) <= 15000).all(), \
        "north_money 必须 == hgt+sgt（容差 1.5 万）"
    full_s = hsgt.dropna(subset=["south_money", "ggt_ss", "ggt_sz"])
    if len(full_s):
        assert (abs(full_s["ggt_ss"] + full_s["ggt_sz"] - full_s["south_money"]) <= 15000).all()

    sw = _call_or_xfail(
        lambda: cli.moneyflow.hsgt(begin="2024-08-16", end="2024-08-19", limit=5))
    assert len(sw) == 2
    assert float(sw.iloc[0]["north_money"]) < 0, "2024-08-16 应为净流出负值"
    assert float(sw.iloc[1]["north_money"]) > 5e10, "2024-08-19 起改为成交总额"

    mkt = _call_or_xfail(lambda: cli.moneyflow.market(limit=5))
    assert hasattr(mkt, "columns") and len(mkt) >= 3
    assert list(mkt["date"]) == sorted(mkt["date"])
    assert -1.0 <= float(mkt.iloc[-1]["net_amount_ratio"]) <= 1.0
    assert abs(float(mkt.iloc[-1]["net_amount"])) > 1e7, "大盘净额应为元量级"
    # 主力恒等式（SDK checker mf_market_identity 同款：net == elg + lg）
    assert (abs(mkt["elg_net"] + mkt["lg_net"] - mkt["net_amount"]) <= 1.0).all(), \
        "net_amount 必须 == elg_net+lg_net（全行）"


def test_board_limit_pool_live(cli):
    """W2-1 个股池双视角：单日名单 + 单票历史，streak/小数率/元成交额交叉核验。"""
    lp = _call_or_xfail(lambda: cli.board.limit_pool(status="limit_up", limit=500))
    assert hasattr(lp, "columns") and len(lp) >= 1
    assert set(lp["status"]) == {"limit_up"}
    assert (lp["streak"] >= 1).all(), "涨停行 streak 必须 >= 1"
    assert set(lp["board"]) <= {"main", "main_st", "chinext", "star", "bse"}
    assert (lp["pct_chg"].abs() <= 0.3).all(), "涨停涨幅应为小数口径"

    top = lp.sort_values("streak", ascending=False).iloc[0]
    sym = str(top["symbol"])
    hist = _call_or_xfail(lambda: cli.board.limit_pool_by_symbol(sym, limit=10))
    assert hasattr(hist, "columns") and len(hist) >= 1
    assert set(hist["symbol"]) == {sym}, "单票历史只能含该票自身"
    assert (hist["streak"] >= 1).all(), "该票历史应全为涨停事件"

    # 同源双写对账：个股池涨停总数 == 广度表最新日 limit_up（宁缺毋滥验收项）
    bd = _call_or_xfail(lambda: cli.board.market_breadth(limit=1))
    pool_day = str(lp.iloc[0]["date"])
    if str(bd.iloc[-1]["date"]) == pool_day:
        assert len(lp) == int(bd.iloc[-1]["limit_up"]), \
            (len(lp), int(bd.iloc[-1]["limit_up"]))


def test_cbond_price_steps_live(cli):
    """W2-2 转股价全历史台阶：date 升序、全史首行 prev 为缺失、台阶变化核验。"""
    steps = _call_or_xfail(lambda: cli.cbond.price_steps("128136", limit=500))
    assert hasattr(steps, "columns") and len(steps) >= 20
    assert list(steps["date"]) == sorted(steps["date"]), "price_steps 必须按 date 升序"
    first = steps.iloc[0]
    assert pd.isna(first["prev"]), "全史首行 prev 应为缺失（不补 0）"
    assert pd.isna(first["change"])
    changed = steps.iloc[1:]
    assert (changed["prev"].astype(float) != changed["price"].astype(float)).all(), \
        "非首行 price 必须异于 prev（台阶定义）"
    # change 恒等式（SDK checker price_step_change 同款，相对容差 1e-6）
    ch = changed.dropna(subset=["change"])
    expected = (ch["price"].astype(float) - ch["prev"].astype(float)) / ch["prev"].astype(float)
    assert (abs(ch["change"].astype(float) - expected) <= abs(expected) * 1e-6 + 1e-12).all()
    # v2 双源：src 列存在且枚举合法
    if "src" in steps.columns:
        assert set(steps["src"].dropna()) <= {"A", "B"}




def test_intl_query_delisted_live(cli):
    """N+1b 退市池清单：classify/prefix 过滤、symbol 升序、list_date 空串原样。"""
    df = _call_or_xfail(lambda: cli.intl.query_delisted("EQ", "A", 50))
    assert hasattr(df, "columns") and 1 <= len(df) <= 50
    assert (df["classify"] == "EQ").all(), "classify 过滤必须生效"
    assert all(str(s).startswith("A") for s in df["symbol"]), "prefix 过滤必须生效"
    assert list(df["symbol"]) == sorted(df["symbol"]), "symbol 升序（服务端原生序）"
    non_empty = [d for d in df["list_date"] if str(d)]
    import re as _re
    assert all(_re.match(r"^\d{4}-\d{2}-\d{2}$", str(d)) for d in non_empty), \
        "list_date 非 ISO 形态（上游污染）"
    # 非法枚举回空（不查库不报错，yaml 契约）
    bad = _call_or_xfail(lambda: cli.intl.query_delisted("NOPE", "", 10))
    assert len(bad) == 0


def test_intl_query_etf_list_live(cli):
    """N+1b ETF 现役清单：exchange 过滤、symbol 升序、行合同 7 键。"""
    df = _call_or_xfail(lambda: cli.intl.query_etf_list("NYSEARCA", "", "", 50))
    assert hasattr(df, "columns") and 1 <= len(df) <= 50
    assert (df["exchange"] == "NYSEARCA").all(), "exchange 过滤必须生效"
    assert list(df["symbol"]) == sorted(df["symbol"]), "symbol 升序（服务端原生序）"
    for col in ("symbol", "name", "exchange", "list_date"):
        assert col in df.columns, f"行合同缺列 {col}"
    # 与退市池的池边界核对：ETF 清单不应混入退市票（各自独立快照，抽查首行
    # symbol 在退市池同前缀段中可能同名复用——不做跨池互斥断言，只查面内一致）
    ft = _call_or_xfail(lambda: cli.intl.query_etf_list("", "债券型", "", 20))
    if len(ft):
        assert (ft["fund_type"] == "债券型").all(), "fund_type 过滤必须生效"


def test_estimates_query_reports_three_legs_live(cli):
    """N+2-1 研报三腿：行业腿按行业码取（INDUSTRY_NAME 非空）、策略/宏观 global 桶可读。

    行业码用数据源口径（481=汽车零部件，2026-12-04 生产实测有数据）。
    腿间行形态差异是本测试重点：行业腿 security_code 位是行业码、策略/宏观为空串。
    """
    ind = _call_or_xfail(
        lambda: cli.estimates.query_reports("481", limit=5, report_type="industry"))
    assert hasattr(ind, "columns") and len(ind) >= 1
    row = ind.iloc[0]
    assert str(row["security_code"]) == "481", "行业腿 security_code 位应为行业码"
    assert str(row["industry"]), "行业腿 industry 名不得为空"
    assert str(row["security_name"]), "行业腿 security_name 位应为行业名"
    assert len(str(row["publish_date"])) == 10

    for rt in ("strategy", "macro"):
        df = _call_or_xfail(
            lambda rt=rt: cli.estimates.query_reports(limit=5, report_type=rt))
        assert hasattr(df, "columns"), f"{rt} 腿应返回表"
        if len(df):
            first = df.iloc[0]
            # 策略/宏观无证券/行业语义——留空串而非造假码
            assert str(first["security_code"]) == "", f"{rt} 腿 security_code 应空"
            assert str(first["industry"]) == "", f"{rt} 腿 industry 应空"
            assert str(first["title"]), f"{rt} 腿 title 不得为空"

    # 未知腿回空（不猜不报错）
    bad = _call_or_xfail(
        lambda: cli.estimates.query_reports("000001", limit=3, report_type="nope"))
    assert len(bad) == 0


def test_equity_query_executives_hk_live():
    """N+2-3 港股高管名册：域级 markets:[cn] 曾误拦（script 本就按 sym 分市场）。

    验证 00700 可读、行内必填列非空、HK 源缺失列（nationality/hold_num）为空非 0。
    """
    cli_hk = Client.from_env(market="hk")
    df = _call_or_xfail(lambda: cli_hk.equity.query_executives("00700"))
    assert hasattr(df, "columns") and len(df) >= 5, "00700 高管名册行数异常"
    assert set(df.columns) >= {"person_name", "position"}, "缺必填列"
    assert df["person_name"].notna().all(), "person_name 不得为空"
    # HK 源缺失列：空值而非 0（与 A 股口径差异，yaml notes 已声明）
    if "nationality" in df.columns:
        assert df["nationality"].isna().all() or (df["nationality"] == "").all(), \
            "HK 源 nationality 应全空（缺失≠0）"


# ---------------------------------------------------------------- 财经语料 text（B1 2026-12-07）
def test_text_cctv_daily_live(cli):
    """联播单日元数据行：2016-02 起有档；行=date/title/url 三键、无 content 正文列。"""
    rows = _rows(cli.text.cctv_daily("2026-12-05", limit=5))
    assert rows, "2026-12-05 联播应有档（回补+日更双覆盖）"
    assert all({"date", "title", "url"} <= set(r) for r in rows), "联播行应含元数据三键"
    assert all("content" not in r for r in rows), "正文列不得透出（元数据先行）"
    empty = _rows(cli.text.cctv_daily("1990-01-01", limit=5))
    assert empty == [], "无档日期应诚实空数组"


def test_text_irm_qa_live(cli):
    """互动易问答元数据：最新流非空；行含元数据八键、无问答正文列。"""
    rows = _rows(cli.text.irm_qa("", limit=10))
    assert rows, "最新流应有行（日更+全库回补）"
    keys = {"es_id", "pub_date", "answer_date", "symbol", "company",
            "industry", "board", "qa_status"}
    assert all(keys <= set(r) for r in rows), "互动易行应含元数据全键"
    assert all(not ({"main_content", "attached_content"} & set(r)) for r in rows), \
        "问答正文不得透出"


def test_text_flash_latest_live(cli):
    """7x24 快讯最新流：双源合并 time 降序；行含元数据键、无正文列。"""
    rows = _rows(cli.text.flash_latest(limit=10, source=""))
    assert rows, "快讯最新流应有行（*/5 轮询双源）"
    assert all({"time", "source", "title", "symbol", "id"} <= set(r) for r in rows), \
        "快讯行应含元数据键（源 B 骨架行 title/symbol 为空串）"
    times = [r["time"] for r in rows]
    assert times == sorted(times, reverse=True), "time 应降序（最新在前）"
    assert all(not ({"summary", "rich_text"} & set(r)) for r in rows), "快讯正文不得透出"


def test_macro_intel_list_live(cli):
    """行业情报当期名单（4.35.0）：四族长表结构 + family 枚举守卫 + 跨族禁混。"""
    # family 全覆盖 + 长表六键 + unit 非空 + period 是 ISO 日期
    for fam in ("avc", "chinaiol", "nevm", "cpcatop"):
        rows = _rows(_call_or_xfail(lambda f=fam: cli.macro.intel_list(f)))
        if not rows:
            continue
        keys = {"family", "period", "name", "metric", "metric_value", "unit"}
        assert all(keys <= set(r) for r in rows), f"{fam} 行应含长表全键"
        assert all(str(r["family"]) == fam for r in rows), f"{fam} family 应回显"
        assert all(str(r["unit"]) for r in rows), f"{fam} unit 不得为空"
        assert all(len(str(r["period"])) == 10 for r in rows), f"{fam} period 应为 YYYY-MM-DD"
    # cpcatop 当期必有 Top10 厂商（源侧稳定披露）
    cpca = _rows(_call_or_xfail(lambda: cli.macro.intel_list("cpcatop")))
    assert len(cpca) >= 5, "cpcatop 当期应有多个厂商 × 多指标"
    names = {r["name"] for r in cpca}
    assert len(names) >= 5, "cpcatop 当期主体数应 ≥5"
    # 指标列只应是该族有效列（wholesale/retail/双同比），无跨族污染
    metrics = {r["metric"] for r in cpca}
    assert metrics <= {"wholesale", "wholesale_yoy", "retail", "retail_yoy"}, metrics
    # 非法 family 前置拒绝（0 EC）
    with pytest.raises(UsageError, match="family 只支持"):
        cli.macro.intel_list("bogus")
    with pytest.raises(UsageError, match="停发"):
        cli.macro.intel_list("nevw")


def test_macro_intel_series_live(cli):
    """行业情报单指标时序（4.35.0）：period 升序 + 行数 ≤ n + 参数守卫。"""
    ser = _rows(_call_or_xfail(
        lambda: cli.macro.intel_series("cpcatop", "比亚迪汽车", "wholesale", 12)))
    assert ser, "比亚迪汽车批发量应有历史（源侧稳定 Top10）"
    periods = [str(r["period"]) for r in ser]
    assert periods == sorted(periods), "period 应升序（旧→新）"
    assert len(ser) <= 12, "返回行数不得超过 n（期档数）"
    assert all(str(r["name"]) == "比亚迪汽车" for r in ser), "name 应回显"
    assert all(str(r["metric"]) == "wholesale" for r in ser), "metric 应回显"
    assert all(str(r["unit"]) == "万辆" for r in ser), "wholesale 单位应为万辆"
    assert all(float(r["metric_value"]) > 0 for r in ser), "批发量应为正"
    # 同比列单位 ratio、量级在 ±1 内（源已小数，禁止二次除 100）
    yoy = _rows(_call_or_xfail(
        lambda: cli.macro.intel_series("cpcatop", "比亚迪汽车", "wholesale_yoy", 6)))
    if yoy:
        assert all(str(r["unit"]) == "ratio" for r in yoy), "同比列 unit 应为 ratio"
        assert all(-1.0 <= float(r["metric_value"]) <= 1.0 for r in yoy), \
            "同比应已归一小数（若出现 ±100 量级说明二次换算回归）"
    # 参数守卫：n 越界 / 空 name / 空 metric 全部前置拒绝
    for bad_kwargs in ({"n": 0}, {"n": 61}, {"name": ""}, {"metric": ""}):
        kwargs = {"family": "cpcatop", "name": "比亚迪汽车",
                  "metric": "wholesale", "n": 12, **bad_kwargs}
        with pytest.raises(UsageError):
            cli.macro.intel_series(**kwargs)
    # 主体名不存在 → 空结果（不抛错、不伪造）
    none = _rows(cli.macro.intel_series("cpcatop", "不存在的厂商XYZ", "wholesale", 6))
    assert none == [], "不存在的主体应返回空（nil-not-zero）"


def test_bank_quality_live(cli):
    """银行资产质量（fund.bank）：原值透传 + 标签完整性 + 两个已知瑕疵可辨识。

    反橡皮图章：断言的是能自证的结构关系，不是「有行」——
      ① metric_ids 恒 10 个、code 全带 bank. 前缀、unit 非空；
      ② metrics 招行 2025：值=上游原值（率=百分数 0.9 量级、金额=百万元量级），
         unit 逐行自证；比率原值不得出现小数口径（<0.1 且 status ok 时应是百分数）；
      ③ 五类占比之和 ≈ 1（原值为百分数 → 和 ≈100），不良率 ≈ 后三类之和；
      ④ disclosed 只在 3 个指标有值（其余 null——上游对 10 个都写不良率，
         本层按指标取正确来源）；
      ⑤ status 非 ok 时不为缺数编造值（unavailable 行的 value 不可信，
         且真实缺数出现在大行拨备类）；
      ⑥ board 按上游值升序、39~40 家、unit 非空；显式传期回显 period。
    """
    ids = _call_or_xfail(cli.bank.metric_ids, )
    assert len(ids) == 10, f"应 10 个指标，实测 {len(ids)}"
    assert ids["code"].str.startswith("bank.").all()
    assert (ids["unit"].astype(str).str.len() > 0).all(), "指标目录 unit 不得为空"

    one = _call_or_xfail(cli.bank.metrics, "600036", "2025-12-31")
    assert len(one) == 10
    cells = {r["code"]: r for _, r in one.iterrows()}
    loans = cells["bank.total_loans"]
    assert loans["status"] == "ok" and loans["unit"], "金额行 unity 必须自证"
    assert 1e5 < loans["raw_value"] < 1e9, \
        f"金额应是百万元/千元量级（原值不换算），实测 {loans['value']}"
    ratios = [cells[c] for c in cells if cells[c]["unit"] == "%"]
    assert ratios, "应有比率类指标"
    for r in ratios:
        if r["status"] == "ok" and r["raw_value"] is not None:
            assert 0 <= r["raw_value"] <= 100, \
                f"率应保留百分数原值（0..100），实测 {r['code']}={r['raw_value']}"
    # 五类占比和 ≈100（原值为百分数）
    cats = ("bank.normal_ratio", "bank.special_mention_ratio",
            "bank.substandard_ratio", "bank.doubtful_ratio", "bank.loss_ratio")
    cat_sum = sum(cells[c]["raw_value"] for c in cats
                  if cells[c]["status"] == "ok" and cells[c]["raw_value"] is not None)
    assert abs(cat_sum - 100) <= 2, f"五类占比和应 ≈100（百分数），实测 {cat_sum}"
    npl = cells["bank.npl_ratio"]["value"]
    sub3 = sum(cells[c]["raw_value"] for c in cats[2:]
               if cells[c]["status"] == "ok" and cells[c]["raw_value"] is not None)
    assert abs(npl - sub3) <= 1e-4, f"不良率应等于后三类之和：{npl} vs {sub3}"

    # disclosed 只在三个指标有值
    disclosed = {c for c, r in cells.items() if r["disclosed"] is not None}
    assert disclosed <= {"bank.npl_ratio", "bank.provision_coverage",
                         "bank.provision_rate"}, \
        f"disclosed 只应出现在 3 个指标，实测 {disclosed}"
    assert cells["bank.npl_ratio"]["disclosed"] is not None, "不良率应有披露值"
    # 拨备覆盖率披露值不能等于不良率披露值（早期 bug：全部写不良率）
    cov = cells["bank.provision_coverage"]
    if cov["status"] == "ok" and cov["disclosed"] is not None:
        assert cov["disclosed"] != cells["bank.npl_ratio"]["disclosed"], \
            "拨备覆盖率披露值被写成了不良率（语义串号）"

    # series：升序 + 末期与 metrics 同期一致
    ser = _call_or_xfail(cli.bank.series, "600036", "npl_ratio")
    assert len(ser) == 5
    periods = list(ser["period"])
    assert periods == sorted(periods), f"series 应按期升序：{periods}"
    last = ser.iloc[-1]
    assert last["period"] == "2025-12-31"
    assert abs(float(last["raw_value"]) - float(npl)) <= 1e-9, "series 末期应等于 metrics 同期"

    # board：按值升序、单位自证、显式期回显
    board = _call_or_xfail(cli.bank.board, "2025-12-31", "npl_ratio")
    assert 35 <= len(board) <= 45, f"全行业应 39 家左右，实测 {len(board)}"
    vals = [float(v) for v in board["raw_value"] if v is not None]
    assert vals == sorted(vals), "board 应按上游值升序"
    assert all(0 < v < 20 for v in vals), f"不良率原值应是 0..20（百分数）：{vals[:5]}"
    assert (board["period"] == "2025-12-31").all(), "显式传期应回显 period"
    assert (board["name"].astype(str).str.len() > 0).sum() >= len(board) - 2, \
        "本地证券表应能补齐绝大多数简称"
    assert (board["unit"].astype(str).str.len() > 0).all(), "board unit 不得为空"

    # 缺数不编造：大行拨备类源侧 unavailable（上游把缺数写 0，靠 status 区分）
    icbc = _call_or_xfail(cli.bank.metrics, "601288", "2025-12-31")
    icbc_cells = {r["code"]: r for _, r in icbc.iterrows()}
    prov = [icbc_cells[m] for m in ("bank.provision_coverage", "bank.provision_rate")]
    assert any(r["status"] != "ok" for r in prov), \
        "工行拨备类应至少一项非 ok（源侧限制）；若已修好请更新本断言"


def test_spot_survey_holdings_fund_faces(cli):
    """4.55.0 门面化四域 14 面：live 冒烟（形状/行键/参数语义）。

    覆盖点：spot 四壁（day/name 参数语义）、survey 四壁（无窗口语义、
    sym 是股票代码）、holdings 三壁（org_type 枚举 + 锚点 end_date）、
    fund 三壁（sym 是**基金代码**不是股票代码）。
    """
    # spot：现期表
    d = _call_or_xfail(cli.spot.daily, "2026-12-23")
    assert len(d) >= 30, f"现期表应有 50+ 品种，实测 {len(d)}"
    assert {"date", "name", "spot_px"} <= set(d.columns)

    latest = _call_or_xfail(cli.spot.latest)  # cli.spot.latest()
    assert len(latest) == len(d), "latest 与 daily 同品种数"
    assert float(latest["date"].iloc[0][:4]) >= 2026

    vars_ = _call_or_xfail(cli.spot.varieties)  # cli.spot.varieties()
    assert len(vars_) >= 30 and {"name"} <= set(vars_.columns)

    ser = _call_or_xfail(cli.spot.series, "铜", begin="2026-01-01", limit=30)
    assert len(ser) >= 1 and {"date", "spot_px"} <= set(ser.columns)
    assert list(ser["date"]) == sorted(ser["date"]), "series 应 date 升序"

    # survey：调研面无窗口语义（带窗口会筛空）
    st = _call_or_xfail(cli.survey.stats, "000001", limit=5)
    assert len(st) >= 1, "000001 调研统计应非空"
    ev = _call_or_xfail(cli.survey.stat_events, "000001", limit=5)
    assert len(ev) >= 1
    dt = _call_or_xfail(cli.survey.detail, "000001", limit=3)
    assert len(dt) >= 1
    de = _call_or_xfail(cli.survey.detail_events, "000001", limit=3)
    assert len(de) >= 1

    # holdings：org_type 枚举 + 期次锚
    main = _call_or_xfail(cli.holdings.main, "600519", org_type=1, limit=8)
    assert len(main) >= 1
    assert "end_date" in main.columns, "主力持仓必须带期次锚 end_date"
    ml = _call_or_xfail(cli.holdings.main_latest, "600519")
    assert len(ml) >= 1 and "end_date" in ml.columns
    ot = _call_or_xfail(cli.holdings.org_types)  # cli.holdings.org_types()
    assert len(ot) >= 4, f"机构类型目录应 ≥4 类，实测 {len(ot)}"

    # fund：sym 是基金代码（530010 华夏上证50ETF），股票代码会返回空
    fh = _call_or_xfail(cli.fund.holdings, "530010", limit=10)
    assert len(fh) >= 1, "基金持仓应非空（sym=基金代码 530010）"
    fhl = _call_or_xfail(cli.fund.holdings_latest, "530010")
    assert len(fhl) >= 1
    fp = _call_or_xfail(cli.fund.periods, "530010")
    assert len(fp) >= 1 and "period" in str(fp.columns).lower() + str(fp.columns)
