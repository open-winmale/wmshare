"""valuation.daily_basic 门面契约（服务端物化 alt.valuation_daily，仅 CN）。

覆盖：字段校验/归一、信封直通、目录注册（units/ranges 可审计）、
estimate_cost cached_eval 档、长表 ranges 运行时守护（2026-12-16）。
"""
from __future__ import annotations

import pandas as pd
import pytest

from wmshare.catalog import load
from wmshare.client import Client, estimate_cost
from wmshare.errors import DataError, UsageError
from wmshare.units import apply_units

ENVELOPE = {
    "ok": True,
    "as_of": "2026-11-16",
    "data": [
        {"date": "2026-11-14", "symbol": "600519", "field": "pe_ttm", "value": 21.4},
        {"date": "2026-11-14", "symbol": "600519", "field": "total_mv", "value": 2.69e12},
    ],
    "meta": {"fields": ["pe_ttm", "total_mv"], "count": 2,
             "requested_unknown": [], "db": "alt.valuation_daily"},
}


class _Resp:
    def __init__(self, body):
        self.status_code = 200
        self._body = body
        self.headers = {}
        self.text = "{}"

    def json(self):
        return self._body


class _CannedSession:
    """eval 每次返回 result 的深拷贝（同 test_units.CannedSession 口径）。"""

    def __init__(self, result):
        self.result = result
        self.calls = []

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json})
        if url.endswith("/v1/oauth/token"):
            return _Resp({"data": {"access_token": "tok", "expires_in": 3600}})
        import copy
        return _Resp({"success": True, "data": {"result": copy.deepcopy(self.result)}})


def make(result, **kw):
    s = _CannedSession(result)
    c = Client(base_url="https://t", client_id="i", client_secret="s",
               catalog=load(), session=s, **kw)
    return c, s


# ---- 目录注册 ----

def test_daily_basic_registered_in_catalog():
    cat = load()
    fn = cat.function("valuation.daily_basic")
    assert fn["name"] == "valuation.daily_basic"
    dom = cat.domains["fund.valuation"]
    assert dom["category"] == "fundamentals"
    # 10 字段全部有量级声明（audit_units / guard_manifest 依赖）
    ranges = (fn.get("ranges") or dom.get("ranges") or {})
    assert set(ranges) >= {
        "pe_ttm", "pb", "ps", "pr", "total_mv", "circ_mv",
        "turnover_rate", "dv_ttm", "total_share", "float_share"}


# ---- 门面：字段校验与调用构造 ----

def test_daily_basic_default_all_fields_passthrough():
    c, s = make(dict(ENVELOPE))
    out = c.valuation.daily_basic("600519", begin="2026-01-01", end="2026-11-16")
    assert out["ok"] is True and out["as_of"] == "2026-11-16"
    assert set(out) == {"ok", "as_of", "data", "meta"}  # 顶层信封不变
    assert isinstance(out["data"], pd.DataFrame)  # 信封内长表统一 DataFrame
    assert out["data"].to_dict("records") == ENVELOPE["data"]
    assert out["meta"] == ENVELOPE["meta"]
    body = s.calls[-1]["json"]["xs_lines"]
    assert body[-1] == ('return valuation.daily_basic("600519", "2026-01-01", "2026-11-16", '
                        '["pe_ttm", "pb", "ps", "pr", "total_mv", "circ_mv", '
                        '"turnover_rate", "dv_ttm", "total_share", "float_share"])')


def test_daily_basic_fields_forms_and_dedup():
    c, s = make(dict(ENVELOPE))
    c.valuation.daily_basic("600519", fields="pe_ttm, total_mv")     # 逗号串 + 空格
    assert '["pe_ttm", "total_mv"]' in s.calls[-1]["json"]["xs_lines"][-1]
    c.valuation.daily_basic("600519", fields=["total_mv", "pe_ttm", "total_mv"])  # list 去重保序
    assert '["total_mv", "pe_ttm"]' in s.calls[-1]["json"]["xs_lines"][-1]
    with pytest.raises(UsageError, match="未知字段"):
        c.valuation.daily_basic("600519", fields="pe_ttm,not_a_field")
    with pytest.raises(UsageError, match="fields"):
        c.valuation.daily_basic("600519", fields=123)


# ---- estimate_cost：实测档（2026-11-19 下推后生产 probe） ----
# 读窗下推（kernel window 锚）改变了成本结构：有 begin/end 时只扫窗口文档，
# 无 begin/end 才全表扫。两个口径分开断言。

def test_daily_basic_estimate_cost_measured():
    est = estimate_cost("valuation.daily_basic")
    assert est["model"] == "measured"
    # 无窗口 = 全表扫（1,500 日文档上限）≈23,414 EC（2026-11-19 实测 727 文档）
    assert 20_000 <= est["ec_lo"] < est["ec_hi"] <= 26_000
    assert "全表扫" in est["note"] and "begin/end" in est["note"]

    # 传窗口：成本随窗口跨度走（下推后不再是全表地板）
    est2 = estimate_cost("valuation.daily_basic",
                         {"begin": "2026-11-01", "end": "2026-11-17"})
    assert est2["model"] == "measured"
    assert est2["ec_hi"] < 2_000, est2       # 17 天窗口远低于全表 2 万量级
    assert "下推" in est2["note"]
    # 单日窗口比 17 天窗口更便宜（按跨度线性）
    one = estimate_cost("valuation.daily_basic",
                        {"begin": "2026-11-18", "end": "2026-11-18"})
    assert one["ec_hi"] < est2["ec_hi"], (one, est2)


# ---- 长表 ranges 运行时守护（2026-12-16 修复） ----
# 此前 apply_units 按行顶层键匹配，长表行 {date, symbol, field, value} 的
# 20 条 ranges 声明永不生效（越界静默放行）。以下用例走真 Client 罐头会话
# （client.call → apply_units 全链路），锁「运行时拦截」而非「声明存在」。

def _bad_envelope(field: str, value: float) -> dict:
    return {
        "ok": True, "as_of": "2026-11-16",
        "data": [{"date": "2026-11-14", "symbol": "600519",
                  "field": field, "value": value}],
        "meta": {"fields": [field], "count": 1, "requested_unknown": []},
    }


def test_daily_basic_long_row_out_of_bounds_raises():
    """越界长表行（pe_ttm=999999，上界 3000 的 ×333 量级错）必须抛 DataError。"""
    c, _ = make(_bad_envelope("pe_ttm", 999999.0))
    with pytest.raises(DataError) as ei:
        c.valuation.daily_basic("600519", begin="2026-11-01", end="2026-11-16")
    assert "value[pe_ttm]" in str(ei.value), ei.value
    assert getattr(ei.value, "code", "") == "range"


def test_daily_basic_long_row_in_bounds_passes():
    """界内值原样通过（ENVELOPE 的 21.4 / 2.69e12 均在声明界内）。"""
    c, _ = make(dict(ENVELOPE))
    out = c.valuation.daily_basic("600519", begin="2026-11-01", end="2026-11-16")
    assert out["ok"] is True and isinstance(out["data"], pd.DataFrame)
    assert out["data"].to_dict("records") == ENVELOPE["data"]


def test_daily_basic_multi_long_row_out_of_bounds_raises():
    """multi 变体同合同：turnover_rate=5555（界 [0,2] 的 ~×2777 量级错）拦截。"""
    c, _ = make(_bad_envelope("turnover_rate", 5555.0))
    with pytest.raises(DataError) as ei:
        c.valuation.daily_basic_multi(["600519", "000001"],
                                      begin="2026-11-01", end="2026-11-16")
    assert "value[turnover_rate]" in str(ei.value), ei.value


def test_daily_basic_validate_false_skips_long_ranges():
    """validate=False 关闭守护（与扁平接口既有语义一致）：越界值放行。"""
    c, _ = make(_bad_envelope("pe_ttm", 999999.0), validate=False)
    out = c.valuation.daily_basic("600519", begin="2026-11-01", end="2026-11-16")
    assert out["data"].iloc[0]["value"] == 999999.0


def test_metric_history_style_rows_not_triggered():
    """反向：metric.history 形态（code/metric_value 长表）不得误触发新分支。"""
    rows = [{"period": "2025", "end_date": "2025-12-31", "code": "ROE_TTM",
             "metric_value": 999999.0, "units": "ratio"}]
    out = apply_units(rows, {"ranges": {"pe_ttm": [0, 3000]}},
                      fname="metric.history")
    assert out[0]["metric_value"] == 999999.0


def test_reserve_value_only_rows_keep_flat_guard():
    """reserve 形态（只有 value 无 field）走原扁平匹配，新分支不得改变其行为。"""
    with pytest.raises(DataError):
        apply_units([{"id": "x", "date": "2026-11-30", "value": 9.49e18}],
                    {"ranges": {"value": [0, 1e15]}}, fname="reserve.list")


