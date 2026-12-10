"""estimate_cost 档位覆盖棘轮（2026-12-04 接口交付质量制度化）。

规则：FRIENDLY_INDEX 全量核心接口中 ``estimate_cost`` 返回 ``ec_lo=None``
（诚实「暂无成本模型」）的接口必须 ∈ ``_COST_NONE_DEBT``（现状冻结快照）。

**新增接口不实测补档位即红**——逼着每个新接口随批按 INTERFACE_SPEC §4.3.2
先生产 probe 实测再写 ``client.estimate_cost`` 分支（``model="measured"``），
不允许「新增接口成本黑箱」。削减 None 面时同步从 debt 移除（只减不增，
对齐 ``test_sample_data_quality`` 的 DEBT 棘轮范式与
``test_live_coverage`` 的锚点棘轮范式）。

注意口径：裸 ``estimate_cost(key)``（无参数）判定——参数依赖档（如
``kline.bars`` 区间分支）在无参时也可能落 None，这类接口在 debt 里的含义
是「无参数化成本模型」；补档时一并把参数档补齐再移出。
"""

from __future__ import annotations

import pytest

from wmshare.api import FRIENDLY_INDEX
from wmshare.client import estimate_cost

# 2026-12-04 快照：裸调用 123 个 None 面（4.12.0 之前的存量欠账；
# 2026-12-02~04 新增的 18 面已全部有 measured 档，不在本清单）。
# 2026-12-05 收尾批摘除 2 面（moneyflow.last / index.members_history 补实测档）。
_COST_NONE_DEBT = frozenset({
    "kline.last", "kline.live", "kline.batch_live", "kline.is_etf", "moneyflow.board",
    "moneyflow.live", "screener.screen_limit_up", "screener.screen_limit_down", "screener.screen_above_ma20", "screener.screen_ma60_up", "screener.screen_breakout_ma20",
    "screener.screen_momentum_20d", "screener.screen_pullback_20d", "screener.screen_volume_spike", "screener.index_breadth_summary", "screener.index_breadth_bins", "screener.index_breadth_bin_industries",
    "screener.index_top_movers", "margin.query",
    # 4.32.0 margin.leverage 已实测补档（20 行 9,908 / 60 行 18,831 EC），出账
    "calendar.is_open", "calendar.next", "cbond.latest_quotes",
    "cbond.of_stock", "cbond.call_hits", "cbond.kline_window", "cbond.bars", "cbond.universe_codes", "index.keys",
    "index.members", "index.weights", "index.valuation", "index.universe_keys", "stocks.list",
    "stocks.industries", "stocks.industry_members", "gold.symbols", "gold.bars", "gold.query_bars", "statements.audit",
    "indicator.get", "indicator.metrics", "indicator.basic", "indicator.financials",
    # margin.latest / segments.products / segments.business 已于 4.25.0、
    # segments.region / segments.income 已于 4.29.0 移除
    # （重叠收缩，COMPATIBILITY §3.5），随删出账
    "segments.snapshot", "segments.coverage", "segments.periods", "estimates.query_forecast",
    "estimates.query_forecast_detail", "estimates.query_rating", "notice.list", "notice.recent", "notice.by_category",
    "notice.find", "notice.on_date", "notice.read_text", "notice.has_buyback", "notice.has_reduction", "filings.list",
    "filings.latest", "forecast.yjyg", "forecast.yjyg_latest", "forecast.yjkb", "forecast.yjkb_latest", "forecast.disclosure_history",
    "forecast.next_disclosure", "dividend.last", "dividend.dps", "dividend.window_stats", "dividend.yield_ttm", "dividend.payout_ttm",
    "dividend.screen_quality", "dividend.screen_high_yield", "dividend.screen_undervalued_yield", "info.profile", "equity.query_holder10", "equity.query_holdernum",
    "equity.query_pledge_detail", "equity.query_pledge_summary", "equity.query_pledge_market", "equity.query_pledge_industry", "equity.query_pledge_org", "equity.query_institution_detail",
    "equity.query_institution_summary", "equity.query_hgt", "equity.query_national_team", "equity.query_release", "equity.query_buyback_plan", "equity.query_buyback_detail",
    "equity.query_reorg", "equity.query_related_trade", "equity.query_concert", "equity.query_guarantee", "equity.query_litigation", "equity.query_violation",
    "equity.query_executives", "equity.query_exec_change", "equity.query_exec_change_at", "equity.query_capital_change", "equity.query_capital_change_at", "intl.query_ccass",
    "intl.query_shareholders", "intl.query_org_rating", "intl.query_profit_forecast", "intl.issue_info", "macro.query", "macro.asof",
    "macro.spots", "macro.sampling_of", "macro.bond_curve", "macro.nev_monthly", "macro.nev_weekly", "macro.avc_monthly",
    # 4.31.0：statements.note_codes / statements.fields 已给显式 0 EC 实测档
    # （离线注册表读取），从 NONE 账本出账
    "macro.chinaiol_monthly", "macro.cpca_top", "macro.phone_share",
})


def test_estimate_cost_none_only_shrinks():
    """新接口必须有实测成本档位（裸调用落 None 即视为缺档）。"""
    none_now = set()
    for _mkt, ns, method, _cn, _cat in FRIENDLY_INDEX:
        key = f"{ns}.{method}"
        r = estimate_cost(key)
        if r is None or r.get("ec_lo") is None:
            none_now.add(key)
    unexpected = none_now - _COST_NONE_DEBT
    assert not unexpected, (
        f"新接口缺成本档位（先生产 probe 实测再补 client.estimate_cost 分支，"
        f"model=measured；确认无参数化模型也应给出点档）：{sorted(unexpected)}"
    )


def test_margin_leverage_measured_tiers_scale_with_days():
    """4.32.0：margin.leverage 实测档随 days 缩放（20 行实测 9,908 / 60 行 18,831）。"""
    r20 = estimate_cost("margin.leverage", {"days": 20})
    assert r20["model"] == "measured"
    assert r20["ec_lo"] <= 9_908 <= r20["ec_hi"], f"20 行实测值应落在档内：{r20}"
    r60 = estimate_cost("margin.leverage", {"days": 60})
    assert r60["ec_lo"] <= 18_831 <= r60["ec_hi"], f"60 行实测值应落在档内：{r60}"
    # 必须随 days 单调增（不是常数档）
    assert r60["ec_lo"] > r20["ec_lo"] and r60["ec_hi"] > r20["ec_hi"]


def test_measured_tiers_are_honest():
    """已声明的实测档必须有数字与口径注记，不允许空档冒充 measured。"""
    checked = 0
    for _mkt, ns, method, _cn, _cat in FRIENDLY_INDEX:
        key = f"{ns}.{method}"
        r = estimate_cost(key)
        if r is not None and r.get("ec_lo") is not None:
            checked += 1
            assert r["model"], f"{key} 有档位但缺 model 口径"
            assert r["ec_hi"] >= r["ec_lo"], f"{key} 区间倒挂：{r['ec_lo']}>{r['ec_hi']}"
    assert checked >= 90, f"有档接口数异常：{checked}"


@pytest.mark.parametrize(
    "key,lo,hi",
    [
        # 2026-12-04 批次实测点档（2026-12-02~04 新增面，源=api_pack 实拍与直呼 probe）
        ("intl.query_filings", 700, 1500),
        ("intl.filing_forms", 4, 8),
        ("intl.holdings13f_holders", 5000, 6500),
        ("intl.query_profit_forecast_detail", 2500, 3200),
        ("intl.query_hk_sellshort", 1400, 3700),
        ("equity.query_release_batches", 150, 250),
        ("cbond.history", 250000, 400000),
        ("cbond.market", 100000, 130000),
        ("cbond.holders", 250, 350),
        ("moneyflow.snapshot", 120, 180),
        # 2026-12-05 收尾批实测点档（本批 5 面；decomp_one 经 income.decomp* 共享档；
        # moneyflow.last 已于 4.25.0 移除、moneyflow.valid 已于 4.31.0 移除，点档撤销）
        ("moneyflow.net_mf", 16, 16),
        ("dividend.rating_all", 160000, 1000000),
        ("dividend.decomp_one", 8000, 720000),
        ("index.members_history", 54994, 54994),
    ],
)
def test_recent_batch_tiers(key, lo, hi):
    r = estimate_cost(key)
    assert r and r["model"] == "measured", f"{key} 必须是实测档"
    assert r["ec_lo"] == lo and r["ec_hi"] == hi, f"{key} 档位漂移：{r}"
