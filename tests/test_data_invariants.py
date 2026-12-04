"""四个行级不变量 checker 的正反例单测（hsgt_identity / mf_market_identity /
breadth_alive / price_step_change，2026-12-04 逐接口质量审计新增）。"""
from __future__ import annotations

import pytest

from wmshare.errors import DataError
from wmshare.units import _check_breadth_alive, _check_hsgt_identity
from wmshare.units import _check_mf_market_identity, _check_price_step_change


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
