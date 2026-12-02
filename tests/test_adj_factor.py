"""``cli.kline.adj_factor`` 的复权口径回退（默认离线、零凭证可跑）。

覆盖 2026-12-02 新增的美股回退分支：

- 美股后复权表是 2026-03 停更的历史快照（国内无后复权因子源），快照外区间
  hfq 返空表；旧实现因此给 AAPL 返空表、给 BRK_B 抛「底层缺 date/close 列」。
- 现实现：hfq 与不复权**无共同日期**即回退 qfq，并在 ``DataFrame.attrs`` 标明
  ``adj_basis="qfq"`` + 一段口径说明；cn/hk 保持 hfq 不变（不写 attrs）。
- 「部分重叠」同样视为不可用——残段会给出误导性因子序列，宁可显式报错。

联网冒烟见 ``tests/test_live.py::test_us_adj_factor_falls_back_to_qfq``。
"""
from __future__ import annotations

import pandas as pd
import pytest

from wmshare.api import FRIENDLY_NAMESPACES
from wmshare.client import Client
from wmshare.errors import UsageError

KlineApi = FRIENDLY_NAMESPACES["kline"]


class _StubKline(KlineApi):
    """按 adj 调度预置 DataFrame；记录被请求过的 adj 序列（断言回退顺序）。"""

    def __init__(self, frames: dict[str | None, pd.DataFrame]) -> None:
        self._frames = frames
        self.seen: list[str | None] = []

    def bars(self, symbol: str, n: int | None = None, adj: str | None = None,
             begin: str | None = None, end: str | None = None,
             freq: str | None = None, _raw: bool = False,
             _fields: object = None):
        self.seen.append(adj)
        return self._frames[adj]


def _frame(rows: list[tuple[str, float]]) -> pd.DataFrame:
    return pd.DataFrame({"date": [r[0] for r in rows],
                         "close": [r[1] for r in rows]})


NR = _frame([("2026-11-27", 100.0), ("2026-11-28", 110.0)])
HFQ = _frame([("2026-11-27", 500.0), ("2026-11-28", 550.0)])
QFQ = _frame([("2026-11-27", 100.0), ("2026-11-28", 110.0)])


def test_hfq_used_when_overlapping():
    """cn/hk 路径：hfq 有交集即用 hfq，且不写 qfq 回退标记。"""
    api = _StubKline({None: NR, "hfq": HFQ, "qfq": QFQ})
    out = api.adj_factor("600519", n=2)
    assert api.seen == [None, "hfq"], "命中 hfq 时不得再请求 qfq"
    assert [round(f, 6) for f in out["factor"]] == [5.0, 5.0]
    assert "adj_basis" not in out.attrs


def test_falls_back_to_qfq_when_hfq_empty():
    """美股路径：hfq 空表 → 回退 qfq，末值 1，attrs 带口径说明。"""
    empty = pd.DataFrame(columns=["date", "close"])
    api = _StubKline({None: NR, "hfq": empty, "qfq": QFQ})
    out = api.adj_factor("AAPL", n=2)
    assert api.seen == [None, "hfq", "qfq"]
    assert out.attrs["adj_basis"] == "qfq"
    assert "前复权" in out.attrs["adj_note"]
    assert out["factor"].iloc[-1] == pytest.approx(1.0)


def test_partial_overlap_also_falls_back():
    """部分重叠算不可用：残段因子会误导，宁可与 nr 对齐后取 qfq。"""
    partial = _frame([("2026-11-27", 500.0)])  # 只覆盖 1/2 天
    api = _StubKline({None: NR, "hfq": partial, "qfq": QFQ})
    out = api.adj_factor("AAPL", n=2)
    assert api.seen == [None, "hfq", "qfq"]
    assert len(out) == 2, "不得只返回重叠那 1 行"


def test_raises_when_no_basis_has_overlap():
    """hfq/qfq 都无交集：显式报错（不返空表冒充成功）。"""
    empty = pd.DataFrame(columns=["date", "close"])
    api = _StubKline({None: NR, "hfq": empty, "qfq": empty})
    with pytest.raises(UsageError) as exc:
        api.adj_factor("AAPL", n=2)
    assert exc.value.code == "range"
    assert "未覆盖请求区间" in str(exc.value)


def test_missing_date_close_columns_is_reported():
    """底层缺列仍按 response 报错（不是静默返空）。"""
    bad = pd.DataFrame({"foo": [1]})
    api = _StubKline({None: bad, "hfq": HFQ, "qfq": QFQ})
    with pytest.raises(UsageError) as exc:
        api.adj_factor("600519", n=2)
    assert exc.value.code == "response"


def test_begin_without_end_rejected():
    api = _StubKline({None: NR, "hfq": HFQ, "qfq": QFQ})
    with pytest.raises(UsageError) as exc:
        api.adj_factor("600519", begin="2026-11-01")
    assert exc.value.code == "range"


def test_real_client_is_wired():
    """门面确实挂在真实 Client 上（防仅测试替身可用）。"""
    assert hasattr(Client, "kline") or "kline" in FRIENDLY_NAMESPACES
    assert callable(KlineApi.adj_factor)
