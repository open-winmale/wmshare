"""批量指路批（2026-12-10）：单票门面传列表必须响亮报错并指路批量口。

此前两类静默隐患：直连 eval 门面把列表 str() 进脚本、infer_market(list) 误判
us（损坏请求烧 EC）；布尔门面把 BatchResult 包成恒 True（静默错值）。守卫
``_require_single_symbol`` 在任何网络/客户端访问之前拦截，故用 ``__new__``
构造门面即可测（不需要真实或回放客户端）。
"""
from __future__ import annotations

import pytest

from wmshare.api import IndicatorApi, InfoApi, KlineApi, NoticeApi, ScreenerApi, StatementsApi, ValuationApi
from wmshare.errors import UsageError


def _api(cls):
    """守卫在访问 self._c 之前抛出——裸实例 + ``_c=None`` 桩即可离线测。

    不能只 ``__new__``：``_Api.__getattr__`` 会访问 ``self._c``，缺失属性触发
    递归；显式置 ``None`` 让守卫后的首个客户端访问以 AttributeError 告终。
    """
    api = cls.__new__(cls)
    api._c = None
    return api


def test_indicator_metrics_rejects_list_with_screener_hint():
    with pytest.raises(UsageError, match="screener.query"):
        _api(IndicatorApi).metrics(["600519", "000001"], ["$PE_TTM_LAST"])


def test_indicator_get_rejects_list_with_screener_hint():
    with pytest.raises(UsageError, match="screener.query"):
        _api(IndicatorApi).get(["600519"], "$PE_TTM_LAST")


def test_indicator_metrics_single_symbol_passes_guard():
    # 单票标量必须穿过守卫（后续才轮到客户端访问——这里以 AttributeError 证伪守卫误拦）
    api = _api(IndicatorApi)
    with pytest.raises(AttributeError):
        api.metrics("600519", ["$PE_TTM_LAST"])


def test_statement_rejects_list():
    with pytest.raises(UsageError, match="单票接口"):
        _api(StatementsApi).balance(["600519", "000001"])


def test_info_profile_rejects_list():
    with pytest.raises(UsageError, match="单票接口"):
        _api(InfoApi).profile(["600519"])


def test_hist_stats_rejects_list_with_screener_hint():
    with pytest.raises(UsageError, match=r"\$PCT_PE_TTM"):
        _api(ValuationApi).hist_stats(["600519"])


def test_notice_find_rejects_list_with_recent_hint():
    with pytest.raises(UsageError, match="notice.recent"):
        _api(NoticeApi).find(["600519"], "2026-01-01", "2026-01-31")


def test_boolean_traps_reject_list_with_call_batch_hint():
    cases = [
        (KlineApi, "is_etf", {}),
        (ScreenerApi, "screen_limit_up", {}),
        (ScreenerApi, "screen_limit_down", {}),
        (ScreenerApi, "screen_above_ma20", {}),
        (ScreenerApi, "screen_ma60_up", {}),
        (ScreenerApi, "screen_breakout_ma20", {}),
        (ScreenerApi, "screen_momentum_20d", {}),
        (ScreenerApi, "screen_pullback_20d", {}),
        (ScreenerApi, "screen_volume_spike", {}),
        (NoticeApi, "has_buyback", {}),
        (NoticeApi, "has_reduction", {}),
    ]
    for cls, method, kw in cases:
        with pytest.raises(UsageError, match="call_batch") as ei:
            getattr(_api(cls), method)(["600519", "000001"], **kw)
        assert cls.__name__ and method  # 定位用：失败时经 -v 看 cases 序号
        assert "call_batch" in str(ei.value)


def test_boolean_single_symbol_passes_guard():
    # 布尔门面单票标量必须穿过守卫（后续才轮到客户端访问）
    with pytest.raises(AttributeError):
        _api(ScreenerApi).screen_above_ma20("600519")
