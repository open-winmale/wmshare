"""Wave 1 底座读面（board.market_breadth / macro.calendar）门面契约与参数守卫单测。"""
from __future__ import annotations

from unittest.mock import MagicMock

import pandas as pd
import pytest

from wmshare import Client
from wmshare.errors import LimitError, UsageError


def _fake_client(market: str = "cn", return_value=None) -> Client:
    cli = Client(base_url="https://example.invalid", client_id="id",
                 client_secret="sec", market=market)
    cli.call = MagicMock(return_value=return_value if return_value is not None else [])
    return cli


class TestBoardMarketBreadth:
    def test_sorts_date_ascending_and_preserves_none(self):
        rows = [
            {"date": "2026-12-03", "alive": 5576, "up_ratio": 0.634,
             "amount": 1.62827e12, "limit_up": 92, "promotion_rate": 0.157},
            {"date": "2025-04-15", "alive": 5380, "up_ratio": 0.512,
             "amount": 1.1e12, "limit_up": 65, "promotion_rate": None},
        ]
        cli = _fake_client("cn", rows)
        df = cli.board.market_breadth(limit=10)
        assert isinstance(df, pd.DataFrame)
        assert list(df["date"]) == ["2025-04-15", "2026-12-03"]
        assert pd.isna(df.iloc[0]["promotion_rate"])
        cli.call.assert_called_once_with(
            "board.market_breadth", begin="", end="", limit=10)

    def test_raw_preserves_server_order(self):
        rows = [{"date": "2026-12-03"}, {"date": "2026-12-02"}]
        cli = _fake_client("cn", rows)
        out = cli.board.market_breadth(limit=2, _raw=True)
        assert isinstance(out, list)
        assert [r["date"] for r in out] == ["2026-12-03", "2026-12-02"]

    def test_rejects_non_cn_market(self):
        cli = _fake_client("hk")
        with pytest.raises(UsageError) as exc:
            cli.board.market_breadth()
        assert exc.value.code == "market"
        cli.call.assert_not_called()

    def test_rejects_bad_date_order_and_limit(self):
        cli = _fake_client("cn")
        with pytest.raises(UsageError):
            cli.board.market_breadth(begin="2026-12-05", end="2026-12-01")
        with pytest.raises(LimitError):
            cli.board.market_breadth(limit=1001)
        with pytest.raises(LimitError):
            cli.board.market_breadth(limit=0)
        cli.call.assert_not_called()


class TestMacroCalendar:
    def test_sorts_date_ascending_and_passes_filters(self):
        rows = [
            {"date": "2026-12-02", "record_type": "economic", "country": "美国",
             "importance": 3, "actual": -119.1, "forecast": -41.0, "unit": "万桶"},
            {"date": "2026-12-01", "record_type": "economic", "country": "美国",
             "importance": 3, "actual": 1031.58, "forecast": None, "unit": "吨"},
        ]
        cli = _fake_client("cn", rows)
        df = cli.macro.calendar(
            begin="2026-12-01", end="2026-12-02", country="美国",
            importance=3, record_type="economic", limit=50,
        )
        assert isinstance(df, pd.DataFrame)
        assert list(df["date"]) == ["2026-12-01", "2026-12-02"]
        assert pd.isna(df.iloc[0]["forecast"])
        cli.call.assert_called_once_with(
            "macro.calendar", begin="2026-12-01", end="2026-12-02",
            country="美国", importance=3, record_type="economic", limit=50,
        )

    def test_rejects_invalid_filters_and_limit_zero_ec(self):
        cli = _fake_client("cn")
        with pytest.raises(UsageError):
            cli.macro.calendar(record_type="bogus")
        with pytest.raises(UsageError):
            cli.macro.calendar(importance=4)
        with pytest.raises(UsageError):
            cli.macro.calendar(importance=-1)
        with pytest.raises(UsageError):
            cli.macro.calendar(begin="2026-12-05", end="2026-12-01")
        with pytest.raises(LimitError):
            cli.macro.calendar(limit=501)
        with pytest.raises(LimitError):
            cli.macro.calendar(limit=0)
        cli.call.assert_not_called()


class TestMoneyflowHsgtAndMarket:
    def test_hsgt_sorts_date_asc_and_guards_market(self):
        rows = [
            {"date": "2026-12-03", "north_money": 2.088e11, "south_money": 5.536e10},
            {"date": "2014-11-17", "north_money": 1.3e10, "sgt": None},
        ]
        cli = _fake_client("cn", rows)
        df = cli.moneyflow.hsgt(limit=10)
        assert isinstance(df, pd.DataFrame)
        assert list(df["date"]) == ["2014-11-17", "2026-12-03"]
        assert pd.isna(df.iloc[0]["sgt"])

        hk = _fake_client("hk")
        with pytest.raises(UsageError) as exc:
            hk.moneyflow.hsgt()
        assert exc.value.code == "market"
        hk.call.assert_not_called()

    def test_market_sorts_date_asc_and_guards_limit(self):
        rows = [
            {"date": "2026-12-03", "net_amount": -2.521e10, "net_amount_ratio": -0.0155},
            {"date": "2026-12-02", "net_amount": 1.309e10, "net_amount_ratio": 0.0072},
        ]
        cli = _fake_client("cn", rows)
        df = cli.moneyflow.market(begin="2026-12-01", end="2026-12-03", limit=5)
        assert list(df["date"]) == ["2026-12-02", "2026-12-03"]
        with pytest.raises(LimitError):
            cli.moneyflow.market(limit=1001)
        with pytest.raises(UsageError):
            cli.moneyflow.market(begin="2026-12-05", end="2026-12-01")


class TestBoardLimitPool:
    def test_limit_pool_sorts_by_streak_and_guards(self):
        rows = [
            {"date": "2026-12-03", "symbol": "000158", "name": "常山北明", "board": "main",
             "status": "limit_up", "streak": 6, "close": 22.36, "high": 22.36,
             "pct_chg": 0.0999, "amount": 6.44e9, "turnover_rate": 0.1817},
            {"date": "2026-12-03", "symbol": "000062", "name": "深圳华强", "board": "main",
             "status": "limit_up", "streak": 2, "close": 11.2, "high": 11.2,
             "pct_chg": 0.1002, "amount": 8.1e8, "turnover_rate": 0.09},
        ]
        cli = _fake_client("cn", rows)
        df = cli.board.limit_pool(status="limit_up", limit=50)
        assert isinstance(df, pd.DataFrame)
        assert set(df["status"]) == {"limit_up"}
        assert list(df["streak"]) == [6, 2]
        cli.call.assert_called_once_with("board.limit_pool", trade_date="", status="limit_up", limit=50)

    def test_limit_pool_rejects_bad_status_and_market(self):
        cli = _fake_client("cn")
        with pytest.raises(UsageError):
            cli.board.limit_pool(status="bogus")
        with pytest.raises(LimitError):
            cli.board.limit_pool(limit=1001)
        hk = _fake_client("hk")
        with pytest.raises(UsageError) as exc:
            hk.board.limit_pool()
        assert exc.value.code == "market"
        cli.call.assert_not_called()

    def test_limit_pool_by_symbol_guards_market_and_limit(self):
        cli = _fake_client("cn", [{"date": "2026-12-03", "symbol": "000158",
                                   "status": "limit_up", "streak": 6}])
        df = cli.board.limit_pool_by_symbol("000158", limit=5)
        assert len(df) == 1
        cli.call.assert_called_once_with("board.limit_pool_by_symbol", sym="000158", limit=5)
        with pytest.raises(LimitError):
            cli.board.limit_pool_by_symbol("000158", limit=501)


class TestCbondPriceSteps:
    def test_price_steps_sorts_asc_and_guards_limit(self):
        rows = [
            {"date": "2026-10-23", "price": 55.45, "prev": 55.67, "change": -0.004},
            {"date": "2021-05-11", "price": 58.36, "prev": None, "change": None},
        ]
        cli = _fake_client("cn", rows)
        df = cli.cbond.price_steps("128136", limit=10)
        assert isinstance(df, pd.DataFrame)
        assert list(df["date"]) == ["2021-05-11", "2026-10-23"]
        assert pd.isna(df.iloc[0]["prev"])
        cli.call.assert_called_once_with("cbond.price_steps", code="128136", limit=10)
        with pytest.raises(LimitError):
            cli.cbond.price_steps("128136", limit=501)
        with pytest.raises(LimitError):
            cli.cbond.price_steps("128136", limit=0)
        cli.call.assert_called_once()
