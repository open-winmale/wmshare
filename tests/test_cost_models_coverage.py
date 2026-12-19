"""estimate_cost 档位覆盖棘轮（2026-12-04 接口交付质量制度化）。

规则：**全部用户面接口**（`FRIENDLY_INDEX` 核心 + `COMPOSITE_METHODS` 组合）中
``estimate_cost`` 返回 ``ec_lo=None``（诚实「暂无成本模型」）的接口必须 ∈ 对应
debt 账本（现状冻结快照）。

2026-12-04 首版只扫 `FRIENDLY_INDEX`——24 个组合面完全在棘轮之外，实测 18 面
（etf 九视图 / statements 四表 / cbond 四面 / kline.adj_factor）零模型落「暂无
该接口的成本模型」兜底，直接违反 INTERFACE_SPEC §1.5 六条门槛⑥「EC 成本模型
登记」。4.36.0 起两本账合并成一张扫描面，组合面新接口漏档同样立即红。

**新增接口不实测补档位即红**——逼着每个新接口随批按 INTERFACE_SPEC §4.3.2
先生产 probe 实测再写 ``estimate_cost`` 分支（``model="measured"``），
不允许「新增接口成本黑箱」。削减 None 面时同步从 debt 移除（只减不增，
且账本与实测**精确相等**——补了档不销账也红）。

注意口径：裸 ``estimate_cost(key)``（无参数）判定——参数依赖档（如
``kline.bars`` 区间分支）在无参时也可能落 None，这类接口在 debt 里的含义
是「无参数化成本模型」；补档时一并把参数档补齐再移出。
"""

from __future__ import annotations

import pytest

from wmshare.api import COMPOSITE_METHODS, FRIENDLY_INDEX
from wmshare.client import estimate_cost


def user_facing_keys() -> set[str]:
    """全部用户面接口键：核心（FRIENDLY_INDEX）+ 组合（COMPOSITE_METHODS）。"""
    keys = {f"{ns}.{method}" for _mkt, ns, method, _cn, _u in FRIENDLY_INDEX}
    keys |= {f"{ns}.{method}" for ns, methods in COMPOSITE_METHODS.items()
             for method in methods}
    return keys


# 2026-12-04 快照：裸调用 123 个 None 面（4.12.0 之前的存量欠账）。
# 代际收缩：12-05 摘 2（moneyflow.last / index.members_history）、4.31.0 摘 2
# （statements.note_codes / statements.fields 给显式 0 EC 离线档）、
# 4.32.0 摘 1（margin.leverage 实测补档）→ 115 面。
# **4.36.0 质量债清偿批：115 面全部用 api_pack_samples 的实拍 ec 回填
# （零新增 EC，样本 ec 即生产计费值），核心账清零。**
_COST_NONE_DEBT_CORE: frozenset[str] = frozenset()

# 组合面 2026-12-04 起完全未进棘轮（首个组合面档位是 2026-11-20 的
# dividend.diagnose，属历史遗留而非制度化覆盖）。4.36.0 首批冻结 18 面，
# **同批全部回填**（etf 九视图 / statements 四表 / cbond 四面 / kline.adj_factor），
# 账本清零——此后新增组合面漏档即红。
_COST_NONE_DEBT_COMPOSITE: frozenset[str] = frozenset()


def _none_now() -> set[str]:
    out = set()
    for key in user_facing_keys():
        r = estimate_cost(key)
        if r is None or r.get("ec_lo") is None:
            out.add(key)
    return out


def test_estimate_cost_none_only_shrinks():
    """新接口必须有实测成本档位（裸调用落 None 即视为缺档）。"""
    none_now = _none_now()
    debt = _COST_NONE_DEBT_CORE | _COST_NONE_DEBT_COMPOSITE
    unexpected = none_now - debt
    assert not unexpected, (
        f"新接口缺成本档位（先生产 probe 实测再补 client.estimate_cost 分支，"
        f"model=measured；确认无参数化模型也应给出点档）：{sorted(unexpected)}"
    )


def test_none_debt_ledger_is_exact():
    """账本与实测精确相等：补了档不销账同样红（防账本虚挂）。"""
    none_now = _none_now()
    debt = _COST_NONE_DEBT_CORE | _COST_NONE_DEBT_COMPOSITE
    cleared = debt - none_now
    assert not cleared, (
        f"以下接口已补成本档但仍在 debt 账本：{sorted(cleared)}；"
        "请同步从 tests/test_cost_models_coverage.py 的 debt 集合移除"
    )


def test_composite_faces_are_in_the_ratchet():
    """组合面必须在扫描面内（防再次整类失守）。

    2026-12-04~4.35.0 的实况：`COMPOSITE_METHODS` 24 面完全不进棘轮，
    `_cost_models.py` 里连 `etf.card` / `statements.balance` 的分支都没有。
    """
    keys = user_facing_keys()
    # 组合面一个都不能少（COMPOSITE_METHODS 是唯一真相源）
    comp = {f"{ns}.{m}" for ns, ms in COMPOSITE_METHODS.items() for m in ms}
    assert comp <= keys, f"组合面未进扫描面：{sorted(comp - keys)}"
    assert len(comp) >= 24, f"组合面数量异常：{len(comp)}"


@pytest.mark.parametrize(
    "key",
    [
        # 4.36.0 首批补档组合面代表（etf / statements / cbond / kline 四族各一）
        "etf.card",
        "statements.balance",
        "statements.income",
        "cbond.daily",
        "kline.adj_factor",
    ],
)
def test_key_composite_faces_have_measured_tiers(key):
    """组合面成本档必须落在实拍样本值上（不是编的区间）。"""
    r = estimate_cost(key)
    assert r and r["model"] == "measured", f"{key} 必须是实测档：{r}"
    assert r["ec_lo"] is not None and r["ec_hi"] >= r["ec_lo"]
    assert "实拍样本档" in r["note"], f"{key} 档位来源必须是实拍样本：{r['note'][:60]}"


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
    for key in user_facing_keys():
        r = estimate_cost(key)
        if r is not None and r.get("ec_lo") is not None:
            checked += 1
            assert r["model"], f"{key} 有档位但缺 model 口径"
            assert r["ec_hi"] >= r["ec_lo"], f"{key} 区间倒挂：{r['ec_lo']}>{r['ec_hi']}"
    assert checked >= 240, f"有档接口数异常：{checked}"


@pytest.mark.parametrize(
    "key,lo,hi",
    [
        # 2026-12-04 批次实测点档（2026-12-02~04 新增面，源=api_pack 实拍与直呼 probe）
        ("intl.query_filings", 700, 1500),
        ("intl.filing_forms", 4, 8),
        ("intl.filing_doc", 50, 200),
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
