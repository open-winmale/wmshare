"""四个行级不变量 checker 的正反例单测（hsgt_identity / mf_market_identity /
breadth_alive / price_step_change，2026-12-04 逐接口质量审计新增）。"""
from __future__ import annotations

import pytest

from wmshare.errors import DataError
from wmshare.units import (
    _check_breadth_alive,
    _check_futures_change,
    _check_hsgt_identity,
    _check_mf_market_identity,
    _check_price_step_change,
)


class TestHsgtIdentity:
    def test_valid_row_passes(self):
        row = {"north_money": 2.0882887e11, "hgt": 1.0110459e11, "sgt": 1.0772428e11,
               "south_money": 5.536435e10, "ggt_ss": 3.258342e10, "ggt_sz": 2.278093e10}
        _check_hsgt_identity(row, "moneyflow.hsgt", "")

    def test_missing_parts_skipped(self):
        # 2014-2016 深股通未开通：sgt/ggt_sz 缺失 → 不校验不误杀
        _check_hsgt_identity({"north_money": 1.3e10, "hgt": 1.3e10, "sgt": None}, "moneyflow.hsgt", "")

    def test_violation_raises(self):
        # 2024-07-08 上游形态：north 与 hgt+sgt 差 2,018.62 百万 → 应拦
        row = {"north_money": -3_209.23e6, "hgt": -2_199.92e6, "sgt": 1_009.31e6}
        with pytest.raises(DataError) as exc:
            _check_hsgt_identity(row, "moneyflow.hsgt", "")
        assert exc.value.code == "invariant"

    def test_rounding_residual_within_tolerance(self):
        # 0.01 百万 = 1 万元舍入残差（106/2,297 天实测形态）应放行
        row = {"south_money": 39_642.6e6, "ggt_ss": 22_181.05e6, "ggt_sz": 17_461.56e6}
        _check_hsgt_identity(row, "moneyflow.hsgt", "")


class TestMfMarketIdentity:
    def test_valid_row_passes(self):
        _check_mf_market_identity(
            {"net_amount": -25_210_150_912.0, "elg_net": -6_892_552_192.0,
             "lg_net": -18_317_598_720.0}, "moneyflow.market", "")

    def test_missing_skipped(self):
        _check_mf_market_identity({"net_amount": -1.0}, "moneyflow.market", "")

    def test_violation_raises(self):
        with pytest.raises(DataError):
            _check_mf_market_identity(
                {"net_amount": -25_210_150_912.0, "elg_net": -6_892_552_192.0,
                 "lg_net": -18_317_598_720.0 + 5.0}, "moneyflow.market", "")


class TestBreadthAlive:
    def test_valid_row_passes(self):
        _check_breadth_alive({"alive": 5575, "up": 3533, "down": 1866, "flat": 176},
                             "board.market_breadth", "")

    def test_violation_raises(self):
        with pytest.raises(DataError):
            _check_breadth_alive({"alive": 5000, "up": 3533, "down": 1866, "flat": 176},
                                 "board.market_breadth", "")


class TestPriceStepChange:
    def test_valid_step_passes(self):
        _check_price_step_change({"price": 55.45, "prev": 55.67, "change": -0.0039518591701095535},
                                 "cbond.price_steps", "")

    def test_first_row_missing_change_skipped(self):
        _check_price_step_change({"price": 58.36, "prev": None, "change": None},
                                 "cbond.price_steps", "")

    def test_violation_raises(self):
        with pytest.raises(DataError):
            _check_price_step_change({"price": 36.0, "prev": 99.09, "change": -0.5},
                                     "cbond.price_steps", "")


class TestFuturesChange:
    """期货涨跌双不变量（G2，2026-12-24）：change1≈close−pre_settle、
    change2≈settle−pre_settle；容差 0.05 元（上游 1 位小数中间值实证 1 例）。"""

    def test_valid_row_passes(self):
        # 2026-12-24 生产实测行（CU2606.SHF 首日族形态，元级两位小数）
        _check_futures_change(
            {"pre_settle": 3121.6, "close": 3158.2, "change1": 36.6,
             "settle": 3157.74, "change2": 36.14}, "futures.daily", "")

    def test_true_zero_passes(self):
        # 真 0：收/结算==昨结算（涨跌停平收形态）是合法解
        _check_futures_change(
            {"pre_settle": 3000.0, "close": 3000.0, "change1": 0.0,
             "settle": 3000.0, "change2": 0.0}, "futures.daily", "")

    def test_rounding_artifact_within_tolerance(self):
        # 2026-12-24 全量扫描唯一一例：上游以 1 位小数中间值算 change2（36.14→36.1）
        _check_futures_change(
            {"pre_settle": 3121.6, "close": 3158.2, "change1": 36.6,
             "settle": 3157.74, "change2": 36.1}, "futures.daily", "")

    def test_missing_baseline_skipped(self):
        # pre_settle 缺失/哨兵 0：基准缺失跳过（防坑 13）
        _check_futures_change({"pre_settle": None, "close": 10.0, "change1": 0.0},
                              "futures.daily", "")
        _check_futures_change({"pre_settle": 0.0, "close": 10.0, "change1": 5.0},
                              "futures.daily", "")

    def test_missing_side_skipped(self):
        # 源空值保留 null：close 空 12.4 万行/settle 空 26 行形态不误杀
        _check_futures_change({"pre_settle": 3121.6, "close": None, "change1": None,
                               "settle": None, "change2": None}, "futures.daily", "")

    def test_sentinel_price_skipped(self):
        # 价列 ≤0 哨兵不入判定
        _check_futures_change({"pre_settle": 3121.6, "close": 0.0, "change1": 0.0},
                              "futures.bars", "")

    def test_violation_raises_change1(self):
        with pytest.raises(DataError) as exc:
            _check_futures_change(
                {"pre_settle": 3121.6, "close": 3158.2, "change1": 30.0},
                "futures.daily", "")
        assert exc.value.code == "invariant"

    def test_violation_raises_change2(self):
        # 真口径漂移形态：settle−pre_settle 与 change2 差 >0.05 元
        with pytest.raises(DataError):
            _check_futures_change(
                {"pre_settle": 3121.6, "settle": 3160.0, "change2": 30.0},
                "futures.bars", "")

    def test_registered(self):
        from wmshare.units import CHECKS
        assert "futures_change" in CHECKS
