"""示例冒烟（全量覆盖）：离线示例真实执行；其余示例用共享 FakeClient 端到端跑。

签名正确性由 test_interface_quality 的签名门禁全量把关；本文件保证每个示例在
回放夹具（或打桩数据）上真的跑得完、关键输出（含单位口径注释）不回退。
demo 模式已随 3.0.0 移除——示例统一 `main(cli=None)`，无凭证时 from_env 自动免注册免费试用。
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest
from fake_client import fake_client
from replay_client import load_replay_snapshot, replay_client

import wmshare

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
EXAMPLES = REPO / "examples"


@pytest.fixture(scope="module")
def snapshot():
    return load_replay_snapshot()


def _run_example(name: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(SRC), **(extra_env or {})}
    command = [sys.executable, str(EXAMPLES / name)]
    return subprocess.run(command, capture_output=True, text=True, env=env, timeout=60)


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"wmshare_example_{name[:-3]}",
                                                  EXAMPLES / name)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---- 离线示例：子进程真实执行（不联网、零凭证） ----

def _catalog_counts_needles() -> list[str]:
    """02 示例计数从目录动态派生（2.0 起新域随上游增减，不再手写死数）。"""
    from wmshare.catalog import load
    s = load().stats()
    return [f"数据域：{s['domains']}", "指标代码：精选 ",
            f"/ 目录全量 {s['metric_catalog_total']}"]


@pytest.mark.parametrize("name,needles", [
    # 计数从目录派生（精选码数会随 curated 组增减），只锁结构不锁数字。
    ("02_catalog_tour.py", _catalog_counts_needles()),
    ("03_error_handling.py", ["[auth]", "[limit]", "open.winmale.com",
                              "WMSHARE_CLIENT_ID"]),
    ("09_ai_skill_setup.py", ["skill 位置", "skill 自检", "cat.search"]),
    ("12_mcp_server.py", ["wmshare-mcp 位置", "wmshare-mcp doctor", "mcpServers"]),
])
def test_offline_example_runs(name, needles):
    result = _run_example(name)
    assert result.returncode == 0, result.stderr
    for needle in needles:
        assert needle in result.stdout, f"{name} 缺输出 {needle!r}"
    if name == "02_catalog_tour.py":
        # 精选码数必须与目录实际值一致（防示例打印写死数字）
        curated = sum(len(g.get("metrics") or [])
                      for d in wmshare.load().domains.values()
                      for g in d.get("metric_groups") or [])
        assert f"精选 {curated} /" in result.stdout


# ---- 数据示例：注入共享 FakeClient（回放夹具），端到端跑 main() ----

def test_01_quickstart(snapshot, capsys):
    _load("01_quickstart.py").main(fake_client())
    out = capsys.readouterr().out
    roe = snapshot["data"]["indicators"]["$ROE_TTM_LAST"]
    dps = snapshot["data"]["dividend"]["last"]["600519"]["dps"]
    notice = snapshot["data"]["notice_event"]
    assert f"ROE(TTM)={roe:.2%}" in out
    assert f"DPS {dps:.5f}" in out
    assert notice["title"] in out
    assert "DataFrame" not in out
    # 批量段落：必须展示「家数 → 请求数」对比（新手动线，防回退成逐票循环）
    assert "全市场 10 家：1 次请求" in out
    assert "逐票需 10 次" in out


def test_04_screener(snapshot, capsys):
    # market_clients={} 阻断港美段的自动构造——否则离线测试会对 hk/us 发真实请求
    # （本机有凭证时真计费、CI 无凭证时打匿名池）。三市场段离线降级为「跳过」。
    _load("04_screener.py").main(fake_client(), market_clients={})
    out = capsys.readouterr().out
    assert "站上MA20=True" in out
    summary = snapshot["data"]["screener"]["breadth_summary"]
    assert f"总数={summary['total']}" in out
    assert "涨幅榜 Top5 / 跌幅榜 Top3" in out
    mover = snapshot["data"]["screener"]["top_movers_up"][0]["percent"]
    assert f"{mover:+.2%}" in out
    # 2.0 契约：*_pct 是小数，示例必须 .2% 格式化展示（0.119 → "11.90%"）；
    # 不许把 0.119 直接拼成 "0.119%"（差 100 倍的 few-shot 污染，2026-11-27 修）。
    assert f"{summary['up_pct']:.2%}" in out
    assert f"{summary['up_pct']}%" not in out


def test_05_dividend_screener(snapshot, capsys):
    _load("05_dividend_screener.py").main(fake_client())
    out = capsys.readouterr().out
    expected = snapshot["data"]["dividend"]["yield_ttm"]["600519"]
    assert f"TTM股息率={expected:.4f}" in out
    assert "筛选表达式" in out


def test_14_cbond_double_low_needs_credentials(capsys):
    """示例 14 端到端：4.36.4 起 cbond 四面接罐头（board/daily/article/event_list），
    回放夹具即可跑完整管线（figures 仍可选依赖跳过）。"""
    _load("14_cbond_double_low.py").main(fake_client())
    out = capsys.readouterr().out
    assert "事实样例 mean_dl" in out
    assert "cli.cbond.article()" in out


def _cb_stub_row(code="110001", **kw):
    """最小可用转债面板行（与 tests/test_cb_daily.py 的 _row 同构）。"""
    row = {
        "bondCode": code, "bondName": f"债{code}", "stockCode": "600000",
        "stockName": "浦发银行", "bondPrice": 100.0, "premiumRatio": 0.05,
        "remainSize": 5.0e9, "issueScale": 6.0e9, "expireDate": "2029-11-06",
        "redeemTrig": 13.0, "stockPrice": 10.0, "convertPrice": 10.0,
        "redeemValue": 110.0, "couponIr": 0.015, "asOf": "2026-11-06",
    }
    row.update(kw)
    return row


def test_14_cbond_double_low_with_facade_shaped_stub(capsys):
    """示例 14 管线段端到端：桩按 2.0 门面形态（DataFrame 面板）出数。

    曾用 ``rows.get("rows", [])`` 兜底——对 DataFrame 恒得 []，示例静默 0 行
    而测试不红。此用例把「cbond 成品链在门面收口下仍可用」锁进 CI。
    """
    pytest.importorskip("pandas")
    import pandas as pd

    from wmshare.api import CbondApi
    from wmshare.cb import DailyConfig, run_daily

    rows = [_cb_stub_row("110001"), _cb_stub_row("110002")]

    class _StubCli:
        """最小客户端桩：board 返回 DataFrame（复刻真实门面收口形态）。"""

        def __init__(self):
            self.macro = types.SimpleNamespace(bond_curve=lambda name, tenor: 0.02)
            self._api = CbondApi(self)        # article/figures 是纯计算，不用 self._c

        def call_batch(self, name, symbols, **kw):
            class _R:
                results: dict[str, dict] = {}
            return _R()

        @property
        def cbond(self):
            outer = self

            class _Ns:
                board = staticmethod(lambda: pd.DataFrame(rows))
                event_list = staticmethod(lambda: [])
                kline_window = staticmethod(
                    lambda code, n: {"samplingName": ["2026-11-06"], "close": [100.0]})
                daily = staticmethod(
                    lambda top_n=20: run_daily(
                        outer, config=DailyConfig(top_n=top_n, enrich=False, curves=False)))
                article = outer._api.article
                figures = outer._api.figures

            return _Ns()

    _load("14_cbond_double_low.py").main(_StubCli())
    out = capsys.readouterr().out
    assert "board 全表 2 行 · 在市 2 只" in out
    assert "债110001" in out and "双低=" in out
    assert "快照日 2026-11-06" in out                    # 管线段跑通（非「返回空」降级）
    assert "cli.cbond.article()" in out                 # 成稿段也跑通


def test_15_backtest_ma(snapshot, capsys):
    """单股回测示例：回放数据 120 根跑出成交明细 + 汇总，不回退成空结果。"""
    _load("15_backtest_ma.py").main(fake_client())
    out = capsys.readouterr().out
    assert "ma_cross(fast=5, slow=20)" in out
    assert "成交明细" in out and "金叉" in out
    assert "最大回撤" in out
    assert "'replay': True" in out               # 口径提示必须出现（回放数据标记）


def test_12_futures_macro(capsys):
    _load("13_futures_macro.py").main(fake_client())
    out = capsys.readouterr().out
    assert "郑糖主力收盘 = 5354.0" in out
    assert "外盘 WTI = 5354.0" in out
    assert "$CPI 频率=month" in out               # 时序结构：frequency 字段
    assert "（价格指数点，上年同期=100）" in out    # 原生口径注释（非小数比率）
    assert "107.1 万亿元" in out                   # GDP 原值=元
    assert "0.016822（小数，即 1.68%）" in out     # 中债收益率小数口径


def test_06_indicator_tour(snapshot, capsys):
    _load("06_indicator_tour.py").main(fake_client())
    out = capsys.readouterr().out
    assert "指标组 12 个" in out                  # cat.metric_groups() 真目录
                                                  # （2026-12-16 新增 valuation_params 组）
    expected = snapshot["data"]["dividend"]["yield_ttm"]["600519"]
    assert f"TTM 股息率 = {expected:.4f}（{expected:.2%}）" in out
    assert "（" in out


def test_07_stocks_industry_batch(capsys):
    pytest.importorskip("pandas")  # call_batch(...).to_df() 需要可选依赖
    _load("07_stocks_industry_batch.py").main(fake_client())
    out = capsys.readouterr().out
    assert "全市场共 10 家" in out
    assert "批量 1 次请求" in out
    assert "省 10 倍配额" in out
    assert "第 1 批 10 家" in out
    assert "「银行」20 行快照" in out


def test_08_pandas_analysis(capsys):
    pytest.importorskip("pandas")
    _load("08_pandas_analysis.py").main(fake_client())
    out = capsys.readouterr().out
    assert "站上 MA20：True" in out
    assert "近 20 日主力净流入合计：" in out
    assert "近 10 次分红" in out


def test_10_notice_monitor(snapshot, capsys):
    _load("10_notice_monitor.py").main(fake_client())
    out = capsys.readouterr().out
    event = snapshot["data"]["notice_event"]
    title = event["title"]
    date = event["date"]
    assert f"[cn] 600519 贵州茅台｜{title}（{date}）" in out
    assert "本轮交付 1 条" in out
    assert "本轮交付 0 条" in out                # ack 后不重投（at-least-once 语义）
    assert "seek_oldest('cn')" in out


def test_11_statements_tour(capsys):
    _load("11_statements_tour.py").main(fake_client())
    out = capsys.readouterr().out
    assert "利润表：" in out and "审计意见" in out   # 三表 + 审计意见
    assert "资产负债表：" in out and "行科目；如「" in out
    assert "季报档" in out                       # period=quarter 季报全档
    assert "2024 年审计意见：标准无保留意见" in out


def test_16_metric_adapter(snapshot, capsys):
    """适配层示例：分类发现 + 长表 + 多标的小列表，不改变旧接口。"""
    _load("16_metric_adapter.py").main(fake_client())
    out = capsys.readouterr().out
    assert "指标 scope：" in out
    assert "valuation：可组合组" in out
    assert "适配长表（4 行）" in out
    assert "多标的小列表：2 标的" in out
    assert "screener.query(fields=codes" in out


# ---- 17：罐头行随 demo 移除迁入测试——桩出 screener 与 hist_stats，锁死漏斗数学 ----

_PRR_ROWS = [
    dict(symbol="600519", name="贵州茅台", **{"$PR_LAST": 0.55, "$BONUS_RATE_3Y_AVG_LAST": 0.062,
         "$BONUS_TTM_RATE_LAST": 0.52, "$NCFO_TTM_LAST": 9.2e10, "$BONUS_TTM": 3.4e10,
         "$IBD_RATE_LAST": 0.12, "$CSRC_INDUSTRY_NAME": "制造业-酒、饮料和精制茶制造业"}),
    dict(symbol="000333", name="美的集团", **{"$PR_LAST": 0.75, "$BONUS_RATE_3Y_AVG_LAST": 0.055,
         "$BONUS_TTM_RATE_LAST": 0.48, "$NCFO_TTM_LAST": 4.0e10, "$BONUS_TTM": 1.8e10,
         "$IBD_RATE_LAST": 0.20, "$CSRC_INDUSTRY_NAME": "制造业-电气机械和器材制造业"}),
    dict(symbol="601088", name="中国神华", **{"$PR_LAST": 0.90, "$BONUS_RATE_3Y_AVG_LAST": 0.058,
         "$BONUS_TTM_RATE_LAST": 0.62, "$NCFO_TTM_LAST": 8.0e10, "$BONUS_TTM": 5.0e10,
         "$IBD_RATE_LAST": 0.18, "$CSRC_INDUSTRY_NAME": "采矿业-煤炭开采和洗选业"}),
    dict(symbol="600036", name="招商银行", **{"$PR_LAST": 0.60, "$BONUS_RATE_3Y_AVG_LAST": 0.060,
         "$BONUS_TTM_RATE_LAST": 0.35, "$NCFO_TTM_LAST": 1.0e11, "$BONUS_TTM": 3.0e10,
         "$IBD_RATE_LAST": 0.50, "$CSRC_INDUSTRY_NAME": "金融业-货币金融服务"}),
    dict(symbol="601318", name="中国平安", **{"$PR_LAST": 0.50, "$BONUS_RATE_3Y_AVG_LAST": 0.055,
         "$BONUS_TTM_RATE_LAST": 0.45, "$NCFO_TTM_LAST": 5.0e10, "$BONUS_TTM": 2.0e10,
         "$IBD_RATE_LAST": 0.40, "$CSRC_INDUSTRY_NAME": "金融业-保险业"}),
    dict(symbol="000651", name="格力电器", **{"$PR_LAST": 0.70, "$BONUS_RATE_3Y_AVG_LAST": 0.072,
         "$BONUS_TTM_RATE_LAST": 0.55, "$NCFO_TTM_LAST": 2.0e10, "$BONUS_TTM": 2.5e10,
         "$IBD_RATE_LAST": 0.30, "$CSRC_INDUSTRY_NAME": "制造业-电气机械和器材制造业"}),
    dict(symbol="600276", name="恒瑞医药", **{"$PR_LAST": 0.85, "$BONUS_RATE_3Y_AVG_LAST": 0.050,
         "$BONUS_TTM_RATE_LAST": 0.50, "$NCFO_TTM_LAST": 7.0e10, "$BONUS_TTM": 3.0e10,
         "$IBD_RATE_LAST": 0.10, "$CSRC_INDUSTRY_NAME": "制造业-医药制造业"}),
]
_PRR_PCT = {"600519": 0.22, "000333": 0.35, "601088": 0.48, "600036": 0.30,
            "601318": 0.15, "000651": 0.40, "600276": 0.81}


class _PrrStubCli:
    """17 号示例的桩：screener.query 返回罐头行；hist_stats 按标的返回罐头分位。"""

    class screener:  # noqa: N999 - 与示例调用面同构
        @staticmethod
        def query(where, **kw):
            return {"data": {"rows": [dict(r) for r in _PRR_ROWS], "count": len(_PRR_ROWS)}}

    class valuation:  # noqa: N999
        @staticmethod
        def hist_stats(symbol, metric="pr", window="3y"):
            return {"pct": _PRR_PCT[symbol]}


def test_17_prr_dividend_screen(capsys):
    """红利排雷：桩数据走通本地三步，方向与 live 一致（PRR 越低/覆盖越高得分越高）。"""
    _load("17_prr_dividend_screen.py").main(_PrrStubCli())
    out = capsys.readouterr().out
    assert "全市场命中 7 只" in out
    assert "-2 只 → 5" in out and "-1 只 → 4" in out and "-1 只 → 3" in out
    # 方向锁死（AGENTS.md 防坑 4）：PRR 最低、覆盖最高的罐头票必须排第一且 CHI=1.00
    top = [line for line in out.splitlines() if "600519" in line]
    assert top and "1.00" in top[0]
    assert "取数失败跳过 0 只" in out          # 失败显式计数，不静默


def test_18_calendar_margin(capsys):
    """2.0 新面：FakeClient 注入端到端。"""
    _load("18_calendar_margin.py").main(fake_client())
    out = capsys.readouterr().out
    assert "交易日历" in out


def test_19_income_rating(capsys):
    """收息四接口：回放夹具未拍摄收息面 → 显式降级输出，不崩溃不伪造。"""
    _load("19_income_rating.py").main(fake_client())
    out = capsys.readouterr().out
    assert "== 1. 发现" in out
    assert "[跳过]" in out


def test_21_cli_export(capsys):
    """成品出口：回放罐头 trend → md/csv/xlsx/bundle 全链路落盘。"""
    pytest.importorskip("pandas")
    _load("21_cli_export.py").main(fake_client())
    out = capsys.readouterr().out
    assert "to_markdown：指数估值分位" in out
    assert "trend.md" in out
    assert "落盘" in out and "manifest" in out


def test_22_futures_bars_replay_end_to_end(capsys):
    """期货历史K线：沪铝月K回放罐头端到端跑通（成本预估段也执行）。"""
    _load("22_futures_bars.py").main(fake_client())
    out = capsys.readouterr().out
    assert "先估成本" in out and "沪铝" in out
    assert "2026-06-01" in out


def test_23_fx_reserves_replay_end_to_end(capsys):
    """外汇/储备：fx.list 与 reserves_asof 罐头回放，不再以 replay_unsupported 收场。"""
    _load("23_fx_reserves.py").main(fake_client())
    out = capsys.readouterr().out
    assert "先估成本" in out and "外汇" in out
    assert "USD" in out and "6.7078" in out


def test_24_us_macro_replay_end_to_end(capsys):
    """美宏观：主题树/元信息/DGS10 点序列罐头跑通。"""
    _load("24_us_macro.py").main(fake_client())
    out = capsys.readouterr().out
    assert "先估成本" in out and "主题树" in out
    assert "DGS10" in out and "GDP" in out


def test_25_limit_price_replay_end_to_end(capsys):
    """涨跌停价：单票与全市场快照罐头端到端跑通。"""
    _load("25_limit_price.py").main(fake_client())
    out = capsys.readouterr().out
    assert "先估成本" in out and "涨停" in out
    assert "600519" in out


def test_26_board_moneyflow_replay_end_to_end(capsys):
    """板块资金流：ths_concept 最新/单日两面罐头回放，按元口径展示。"""
    _load("26_board_moneyflow.py").main(fake_client())
    out = capsys.readouterr().out
    assert "先估成本" in out and "ths_concept" in out
    assert "信创" in out and "净流入" in out


def test_27_block_trade_replay_end_to_end(capsys):
    """大宗交易：单票历史与单日全市场罐头端到端跑通。"""
    _load("27_block_trade.py").main(fake_client())
    out = capsys.readouterr().out
    assert "先估成本" in out and "大宗" in out
    assert "单票大宗历史" in out


def test_30_limit_price_history_replay_end_to_end(capsys):
    """历史涨跌停价：600519 逐日规则价罐头回放。"""
    _load("30_limit_price_history.py").main(fake_client())
    out = capsys.readouterr().out
    assert "先估成本" in out and "600519" in out
    assert "rule=main10" in out


def test_32_futures_receipts_replay_end_to_end(capsys):
    """仓单快照：按月快照罐头回放（尿素等品种）。"""
    _load("32_futures_receipts.py").main(fake_client())
    out = capsys.readouterr().out
    assert "先估成本" in out and "仓单" in out
    assert "尿素" in out


def test_33_futures_holding_replay_end_to_end(capsys):
    """持仓排名/结算参数：CU 合约罐头端到端跑通。"""
    _load("33_futures_holding.py").main(fake_client())
    out = capsys.readouterr().out
    assert "先估成本" in out and "CU" in out
    assert "持仓" in out


def test_31_board_concept_list_replay_end_to_end(capsys):
    """概念板块目录/成员：概念列表与白酒成员罐头端到端跑通。"""
    _load("31_board_concept_list.py").main(fake_client())
    out = capsys.readouterr().out
    assert "先估成本" in out and "概念" in out
    assert "白酒" in out


def test_34_financial_notes_policy_replay_end_to_end(capsys):
    """附注/会计政策：statements 域已回放（notes/notes_index/policies 罐头），端到端跑通。"""
    mod = _load("34_financial_notes_policy.py")
    mod.main(fake_client())
    out = capsys.readouterr().out
    assert "附注覆盖角标" in out
    assert "IO" in out and "货币资金" in out
    assert "会计政策卡" in out and "hist" in out


_NO_CREDENTIAL_KEYS = ("WMSHARE_CLIENT_ID", "WMSHARE_CLIENT_SECRET",
                      "OPEN_PLATFORM_CLIENT_ID", "OPEN_PLATFORM_CLIENT_SECRET")


def test_20_free_trial_degrades_gracefully(tmp_path):
    """免注册示例在回落被关闭时打印注册指引并正常退出（不抛异常、不联网）。

    用 WMSHARE_DISABLE_ANON=1 走确定性的降级路径：CI 无外网不会失败，有网的
    开发机上也不会真的去请求服务端（免注册访问不需要凭证，光清空凭证拦不住）。
    """
    env = {"WMSHARE_CREDENTIALS": str(tmp_path / "absent.env"), "WMSHARE_DISABLE_ANON": "1"}
    for key in _NO_CREDENTIAL_KEYS:
        env[key] = ""
    result = _run_example("20_free_trial.py", env)
    assert result.returncode == 0, result.stderr
    assert "免注册试用不可用" in result.stdout
    assert "open.winmale.com" in result.stdout


def test_20_free_trial_reports_access_mode(capsys):
    """注入免注册客户端：打印访问方式与取数结果，并说明免注册访问的边界。"""
    def last(sym):
        return {"date": "2026-11-23", "close": 1439.0}

    stub = types.SimpleNamespace(auth_mode="public_pool",
                                 kline=types.SimpleNamespace(last=last),
                                 dividend=types.SimpleNamespace(yield_ttm=lambda sym: 0.0361))
    _load("20_free_trial.py").main(stub)
    out = capsys.readouterr().out
    assert "public_pool" in out and "1439.0" in out and "3.61%" in out
    assert "WMSHARE_DISABLE_ANON=1" in out


def test_20_free_trial_shows_terminal_rejection_code(capsys):
    """免注册被拒（终态码）：示例打印 code 与服务端消息，不崩溃。"""
    from wmshare.errors import LimitError

    def limited(sym):
        raise LimitError("本网络的免注册请求次数已达上限", code="ip_rate_limited", status=429)

    stub = types.SimpleNamespace(auth_mode="public_pool",
                                 kline=types.SimpleNamespace(last=limited))
    _load("20_free_trial.py").main(stub)
    out = capsys.readouterr().out
    assert "取数被拒（ip_rate_limited）" in out


def test_examples_index_covers_dir():
    """examples/README.md 课程表必须与目录逐项一致（计数从 glob 算，不写死数字）。"""
    index = (EXAMPLES / "README.md").read_text(encoding="utf-8")
    scripts = sorted(p.name for p in EXAMPLES.glob("*.py"))
    table = []
    for line in index.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if (len(cells) >= 2 and cells[0].isdigit()
                and cells[1].startswith("`") and cells[1].endswith(".py`")):
            table.append(cells[1].strip("`"))
    assert sorted(table) == scripts, (
        f"examples/README.md 课程表与目录不一致：表内 {len(table)} 行 / 目录 {len(scripts)} 个")
    for name in scripts:
        assert f"`{name}`" in index, f"examples/README.md 缺 {name} 的索引行"


def test_37_backfill_vs_daily(snapshot, capsys):
    _load("37_backfill_vs_daily.py").main(fake_client())
    out = capsys.readouterr().out
    assert "日更（批量快照一次请求）" in out
    assert "≈60~90 EC/票" in out
    assert "缺口补齐" in out and "replay_unsupported" in out  # 离线未拍摄面如实标注
    assert "反面教材 kline.query_at_anchor" in out and "anchor_page" in out
    assert "勿当日更" in out or "日更请回到" in out


def test_38_minute_bars_replay_end_to_end(capsys):
    """历史分钟分时：600519 最新已 seal 分时包罐头端到端跑通（241 桶）。"""
    _load("38_minute_bars.py").main(fake_client())
    out = capsys.readouterr().out
    assert "分时" in out and "600519" in out
    assert "241" in out


def test_39_us_disclosure_replay_runs(capsys):
    """美股 SEC 申报 + 13F：intl 罐头已回放（申报清单/10-K/13F 单人账本）——离线端到端跑通。"""
    _load("39_us_disclosure.py").main(fake_client())
    out = capsys.readouterr().out
    assert "AAPL" in out and "10-K" in out
    assert "13F" in out


def test_40_hk_profit_forecast_replay_runs(capsys):
    """港股盈利预测双口径：intl 一致预期/预测明细罐头离线端到端跑通。"""
    _load("40_hk_profit_forecast.py").main(fake_client())
    out = capsys.readouterr().out
    assert "00700" in out and "盈利预测" in out


def test_41_board_highlow_replay_runs(capsys):
    """盘口异动：board.highlow 60 日新高榜罐头端到端跑通。"""
    _load("41_board_highlow.py").main(fake_client())
    out = capsys.readouterr().out
    assert "hi60" in out and "range_position" in out


def test_42_statements_ops_replay_runs(capsys):
    """经营域二维表：statements.ops_domains 与 ops 罐头端到端跑通。"""
    _load("42_statements_ops.py").main(fake_client())
    out = capsys.readouterr().out
    assert "ops.reserves" in out and "600497" in out


def test_43_text_corpus_replay_runs():
    """财经语料三面：text 域已回放（元数据罐头）——离线端到端跑通。"""
    _load("43_text_corpus.py").main(fake_client())


def test_44_exec_staff_holders_replay_runs():
    """高管逐笔/员工构成/十大股东多期：equity_pro 罐头——离线端到端跑通。"""
    _load("44_exec_staff_holders.py").main(fake_client())


def test_49_financing_events_replay_runs(capsys):
    """融资事件盘点：events/bonds/major_events 三面回放罐头离线跑通。

    断言：① 融资事件行产出（600036 配股/优先股样本）；② 债券发行行产出
    （招行转债含转股条款）；③ 重大事件大类分布产出（600036 同一标的贯穿）。
    """
    _load("49_financing_events.py").main(fake_client())
    out = capsys.readouterr().out
    assert "融资事件" in out and "600036" in out
    assert "债券发行" in out and "招行转债" in out
    assert "重大事件近 10 条" in out
    assert "业绩披露" in out, "重大事件大类分布应产出"


def test_48_company_research_flow_replay_runs(capsys):
    """公司研究动线：分位面/历史面/龙虎榜两面全部已回放——离线端到端跑通。

    断言三件事：① 分位码只当当下值用（不误当序列）；② history 的报告期轴
    升序；③ 龙虎榜榜单面与席位面都产出（席位面来自本轮新收编的
    toplist.seats_by_symbol 回放罐头）。
    """
    _load("48_company_research_flow.py").main(fake_client())
    out = capsys.readouterr().out
    assert "估值位置" in out and "PE 分位" in out
    assert "盈利质量与成长" in out
    assert "季报轴营收" in out and "TTM 滚动口径" in out
    assert "同业坐标" in out
    assert "资金面：龙虎榜" in out
    assert "席位买入前列" in out, "席位面应产出逐营业部明细"
    assert "exalter 自聚合" in out, "必须提示席位行是单侧成交"


def test_51_moneyflow_board(snapshot, capsys):
    """全市场资金流快照：一次取数三视角（绝对额/流出/相对强度），额=元、率=小数。"""
    _load("51_moneyflow_board.py").main(fake_client())
    out = capsys.readouterr().out
    assert "服务端一次取数" in out and "① 主力净流入 Top10" in out
    assert "② 主力净流出 Top5" in out
    assert "③ 主力净流入/市值 Top5" in out and "net_mv_ratio=小数" in out
    assert "净流入/净流出家数" in out
    # ③ 榜只含净流入为正的票（罐头里 net_mv_ratio 全 0，nlargest 退化为稳定序，
    # 但过滤条件必须真实生效——净流出票不得出现在 ③ 榜）
    assert "-252235000" not in out.split("③")[1].split("--")[1]


def test_52_industry_intel(snapshot, capsys):
    """行业情报两面：当期名单 + 单指标时序（罐头=2026-12-11 cpcatop 实拍）。"""
    _load("52_industry_intel.py").main(replay_client())
    out = capsys.readouterr().out
    assert "① 乘联会当期厂商排行" in out and "wholesale=万辆" in out
    assert "wholesale_yoy=小数" in out, "同比列必须按小数口径注释"
    assert "比亚迪汽车" in out and "吉利汽车" in out
    # n 是期档数：罐头 6 期、n=12 实得 6 期（不补空档）
    assert "实得 6 期" in out
    assert "2025-09-01" in out and "2026-10-01" in out, "period 升序（旧→新）"
    # 跨族禁加总演示段：nevm 罐头未拍 → 空表降级提示（不伪造数据）
    assert "④ 新势力月交付当期榜" in out and "当期无档" in out


def test_examples_audit_gate(capsys):
    """示例质量棘轮：docstring 契约 / 文档锚点 / 每例有测试 / 域与接口覆盖。

    底数由 ``python tools/audit_examples.py --check`` 同源计算（见该工具文档）。
    """
    from tools import audit_examples

    assert audit_examples.main(check=True) == 0, "示例审计门禁未通过（见 stdout 的 AUDIT FAIL）"
    capsys.readouterr()  # 别让审计摘要淹掉 -q 输出


# ---- 4.51 新增 53-63：覆盖零示例域与组合面（回放罐头端到端） ----

def test_53_discover_then_fetch_replay_runs(capsys):
    """发现动线：cat.search → cat.function/params → guard → symbols → cost → 小样本。"""
    _load("53_discover_then_fetch.py").main(fake_client())
    out = capsys.readouterr().out
    assert "cat.search('股息'" in out and "cat.function(" in out
    assert "guard_manifest(" in out and "symbols_search(" in out
    assert "cost_estimate('statements.coverage'" in out
    assert "statements.coverage" in out and "has_data=" in out


def test_54_etf_views_replay_runs(capsys):
    """ETF 九个组合面：asset/card/div/nav/portfolio/premium/profile/rank/share。"""
    _load("54_etf_views.py").main(fake_client())
    out = capsys.readouterr().out
    assert "① asset" in out and "② card" in out and "⑨ share" in out
    assert "etf.card" in out
    assert "溢价率" in out


def test_55_estimates_replay_runs(capsys):
    """一致预期：汇总 / 分券商明细 / 评级统计 / 研报元数据。"""
    _load("55_estimates.py").main(fake_client())
    out = capsys.readouterr().out
    assert "query_forecast（一致预期）" in out
    assert "query_forecast_detail（分券商明细）" in out
    assert "query_rating（评级统计）" in out
    assert "query_reports（研报元数据）" in out
    assert "EPS1=" in out and "PE1=" in out


def test_56_segments_replay_runs(capsys):
    """分部数据：snapshot/coverage/periods/collection/history 全链路。"""
    _load("56_segments.py").main(fake_client())
    out = capsys.readouterr().out
    assert "① snapshot" in out and "② coverage" in out
    assert "③ periods" in out and "⑤ history" in out
    assert "茅台酒" in out


def test_57_valuation_daily_replay_runs(capsys):
    """估值日度：daily_basic / multi / hist_stats（date 升序）。"""
    _load("57_valuation_daily.py").main(fake_client())
    out = capsys.readouterr().out
    assert "① daily_basic" in out and "② daily_basic_multi" in out
    assert "③ hist_stats" in out and "date 升序" in out
    assert "pe_ttm" in out


def test_58_sw_industry_replay_runs(capsys):
    """申万行业：valuation/share/returns/efficiency/dividend。"""
    _load("58_sw_industry.py").main(fake_client())
    out = capsys.readouterr().out
    assert "① sw.valuation(level=2)" in out and "② sw.share" in out
    assert "③ sw.returns" in out and "④ sw.efficiency" in out
    assert "⑤ sw.dividend" in out


def test_59_gold_spot_replay_runs(capsys):
    """黄金与现货：gold.symbols/bars/query_bars + spot.varieties/latest/daily/series。"""
    _load("59_gold_spot.py").main(fake_client())
    out = capsys.readouterr().out
    assert "① gold.symbols" in out and "② gold.bars" in out
    assert "④ cli.call('spot.varieties')" in out and "⑦ cli.call('spot.series'" in out
    assert "Au99.99" in out


def test_60_forecast_timeline_replay_runs(capsys):
    """业绩预告/快报/预约披露：yjyg/yjkb/disclosure_history/next_disclosure。"""
    _load("60_forecast_timeline.py").main(fake_client())
    out = capsys.readouterr().out
    assert "① yjyg" in out and "③ yjkb" in out
    assert "⑤ disclosure_history" in out and "⑥ next_disclosure" in out


def test_61_filings_workout_replay_runs(capsys):
    """公告与要约：filings.list/latest + workout.board/query。"""
    _load("61_filings_workout.py").main(fake_client())
    out = capsys.readouterr().out
    assert "① filings.list" in out and "② filings.latest" in out
    assert "③ workout.board" in out and "④ workout.query" in out
    assert "贵州茅台" in out


def test_62_pdf_doc_flow_replay_runs(capsys):
    """PDF 文本链路：search → read_text → read_markdown → status → find_by_url。"""
    _load("62_pdf_doc_flow.py").main(fake_client())
    out = capsys.readouterr().out
    assert "① pdf_doc.search" in out and "② read_text" in out
    assert "③ read_markdown" in out and "④ status" in out and "⑤ find_by_url" in out
    assert "超募资金" in out


def test_63_holder_survey_fund_replay_runs(capsys):
    """持仓/调研/基金：holdings、survey 与 fund.holdings 系列。"""
    _load("63_holder_survey_fund.py").main(fake_client())
    out = capsys.readouterr().out
    assert "① holdings.org_types" in out and "④ survey.stats" in out
    assert "⑧ fund.periods" in out and "⑨ fund.holdings_latest" in out
    assert "⑩ fund.holdings" in out


# ---- 补上此前无测试引用的 8 个示例（28/29/35/36/45/46/47/50） ----

def test_28_stock_lifecycle_replay_runs(capsys):
    """股票生命周期：简称变更/停复牌/上市状态罐头端到端跑通。"""
    _load("28_stock_lifecycle.py").main(fake_client())
    out = capsys.readouterr().out
    assert "简称变更史" in out and "贵州茅台" in out
    assert "stocks.lifecycle" in out


def test_29_concept_tags_replay_runs(capsys):
    """概念标签：单票概念与概念成员两面罐头回放。"""
    _load("29_concept_tags.py").main(fake_client())
    out = capsys.readouterr().out
    assert "单票概念标签" in out and "贵州茅台" in out


def test_35_holder_trade_replay_runs(capsys):
    """股东增减持历史：600519 变动记录罐头端到端跑通。"""
    _load("35_holder_trade.py").main(fake_client())
    out = capsys.readouterr().out
    assert "2026-07-30" in out and "减持" in out
    assert "600519" in out


def test_36_option_replay_runs(capsys):
    """期权：合约主档/chain/bars 罐头端到端跑通。"""
    _load("36_option.py").main(fake_client())
    out = capsys.readouterr().out
    assert "标的合约主档" in out and "510050" in out
    assert "认沽" in out


def test_45_indicator_history_replay_runs(capsys):
    """指标多期序列：盈利指标年报 + 营收 TTM 长表。"""
    _load("45_indicator_history.py").main(fake_client())
    out = capsys.readouterr().out
    assert "盈利指标" in out and "ROE" in out and "年报序列" in out
    assert "营收" in out


def test_46_company_investment_replay_runs(capsys):
    """公司投资四页 + 重大合同：募集资金/证券投资/委托理财。"""
    _load("46_company_investment.py").main(fake_client())
    out = capsys.readouterr().out
    assert "募集资金项目" in out and "证券投资" in out
    assert "委托理财" in out


def test_47_coverage_replay_runs(capsys):
    """单票覆盖体检：statements.coverage 罐头端到端跑通。"""
    _load("47_coverage.py").main(fake_client())
    out = capsys.readouterr().out
    assert "覆盖" in out and "fin.balance_sheet" in out
    assert "600519" in out


def test_50_limitlist_replay_runs(capsys):
    """涨跌停/炸板榜：limitlist.by_date 罐头端到端跑通。"""
    _load("50_limitlist.py").main(fake_client())
    out = capsys.readouterr().out
    assert "涨跌停" in out and "涨停" in out
    assert "炸板" in out


def test_64_bank_quality_replay_runs(capsys):
    """银行资产质量：四面（metric_ids/metrics/series/board）罐头端到端跑通。"""
    _load("64_bank_quality.py").main(replay_client())
    out = capsys.readouterr().out
    assert "① metric_ids" in out and "② metrics" in out
    assert "③ series" in out and "④ board" in out
    # 指标中文名 + 真实数值口径（率=小数）+ 横截面行自证
    assert "贷款总额" in out and "不良贷款率" in out and "拨备覆盖率" in out
    # 原值透传：金额带百万元单位、率是百分数（不是小数）
    assert "7,258,058.0000 百万元" in out and "0.9397 %" in out
    assert "兰州银行" in out and "不良率 1.8231%" in out
    # 单位混用提示（百万元/千元两簇）
    assert "千元表" in out


# ---- 65：沪深300 PE 均值回归（本地桩：估值趋势 + 周K + 最新日线） ----

def _pe_reversion_stub():
    """合成周线：2019-01 三档买满 → 2021-01 三档清仓 → 2022-10 买两档 → 2025-10 卖两档。"""
    from datetime import date, timedelta
    from types import SimpleNamespace

    d0 = date(2018, 11, 4)  # 周日
    dates = [(d0 + timedelta(days=7 * i)).isoformat()
             for i in range((date(2026, 12, 27) - d0).days // 7 + 1)]

    def pe_at(day: str) -> float:
        if day < "2019-01-06":
            return 10.0
        if day == "2019-01-06":
            return 9.6
        if "2021-01-03" <= day <= "2021-01-17":
            return {"2021-01-03": 14.3, "2021-01-10": 14.8, "2021-01-17": 15.3}[day]
        if "2022-10-23" <= day <= "2022-11-06":
            return {"2022-10-23": 10.35, "2022-10-30": 10.05, "2022-11-06": 10.3}[day]
        if day in ("2025-10-05", "2025-10-12"):
            return {"2025-10-05": 14.3, "2025-10-12": 14.8}[day]
        if day > "2025-10-19":
            return 13.3
        return 11.0

    points = [{"date": d, "pe": pe_at(d), "pb": 1.2, "dy": 0.022} for d in dates]
    points.append({"date": "2026-12-29", "pe": 13.3, "pb": 1.23, "dy": 0.0226})
    bars = [{"date": d, "open": 2.5 + 0.006 * i, "close": (2.5 + 0.006 * i) * 1.002,
             "high": 2.7 + 0.006 * i, "low": 2.4 + 0.006 * i, "volume": 1e8}
            for i, d in enumerate(dates)]
    recent = [{"date": f"2026-12-{d:02d}", "open": 4.0, "close": 4.0,
               "high": 4.02, "low": 3.98, "volume": 1e8} for d in (25, 26, 27, 28, 29)]

    class _Stub:
        def cost_estimate(self, name, **kw):
            return {"ec_lo": 36000, "ec_hi": 45000}

        def __init__(self):
            self.index = SimpleNamespace(
                trend=lambda key, window="10y": {
                    "ok": True, "as_of": "2026-12-29",
                    "data": {"ok": True, "points": points, "pe_pct": 0.787,
                             "pb_pct": 0.315, "dy": 0.0226, "dy_pct": 0.156},
                })
            self.kline = SimpleNamespace(
                bars=lambda symbol, n=None, freq=None, adj=None, **kw: (
                    list(bars) if freq == "W" else list(recent)
                ))
    return _Stub()


def test_65_csi300_pe_mean_reversion_runs(capsys):
    """PE 均值回归：绝对 PE 估值带 + 周线信号 + 次周开盘成交（合成罐头端到端）。"""
    _load("65_pe_reversion.py").main(_pe_reversion_stub())
    out = capsys.readouterr().out
    assert "index.trend('index.hs300', window='10y')" in out
    assert "最新 PE 13.30 倍 · 10 年分位 78.7%" in out
    assert "PE ≤10.4/10.1/9.8 分三档买 30%/30%/40%；PE ≥14.2/14.7/15.2 逐档卖" in out
    assert "成交 10 次（5 买 / 5 卖）" in out
    # 三档买满 → 三档清仓 → 买两档 → 两档清仓 = 2 轮完整买卖
    assert "2019-01-13 buy 第1档" in out and "2019-01-13 buy 第3档" in out
    assert "2021-01-24 sell 第3档" in out
    assert "2022-10-30 buy 第1档" in out and "2022-11-06 buy 第2档" in out
    assert "2025-10-19 sell 第2档" in out
    assert "成交 10 次（5 买 / 5 卖，2 轮完整买卖）" in out
    assert "买入持有：" in out and "历史回测不代表未来" in out
