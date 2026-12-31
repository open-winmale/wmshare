"""离线回放夹具：真实 API 固定快照回放，供 CI 无网络环境驱动测试。

快照日见 ``SNAPSHOT_AS_OF``。数据已冻结（demo 模式于 3.0.0 移除，快照不再重拍），
覆盖离线测试路径：10 只 A 股回放宇宙 + 当日真实全市场 screener。
它不是实时行情，也不承诺覆盖全部目录函数；仅限 tests/ 使用，不是用户功能。
"""
from __future__ import annotations

import copy
import datetime as _dt
import hashlib
import inspect
import json
import math
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import pandas as pd

from wmshare.backtest import (
    VALUATION_RULES,
    ma_cross_signals,
    run_backtest,
    valuation_by_date,
    valuation_signals,
)
from wmshare.client import BatchResult
from wmshare.errors import UsageError
from wmshare.notice_stream import NoticeStreamEvent

_DATA_PATH = Path(__file__).parent / "fixtures" / "replay_data.json"
_SNAPSHOT_SCHEMA_VERSION = 1
_AS_OF = "2026-11-19"
_CATALOG_REV = "26692375"
_SDK_VERSION = "2.3.1"

# 对外溯源常量：显式 SNAPSHOT_ 前缀，避免把「拍快照时的 SDK 版本」误当成当前版本。
# 保留上面的短名供模块内部快照校验使用（数据冻结，不再重拍、不改哈希合同）。
SNAPSHOT_AS_OF = _AS_OF
SNAPSHOT_CATALOG_REV = _CATALOG_REV
SNAPSHOT_SDK_VERSION = _SDK_VERSION
SNAPSHOT_SCHEMA_VERSION = _SNAPSHOT_SCHEMA_VERSION
SNAPSHOT_PROVENANCE = {
    "as_of": SNAPSHOT_AS_OF,
    "schema_version": SNAPSHOT_SCHEMA_VERSION,
    "snapshot_sdk_version": SNAPSHOT_SDK_VERSION,
    "snapshot_catalog_rev": SNAPSHOT_CATALOG_REV,
}

_UNIVERSE = (
    "600519", "000858", "601088", "600900", "601318",
    "000001", "600036", "000333", "300750", "688981",
)
# 港美市场罐头（2026-12-12 夹具补拍批）：各市场只拍文档块用到的标的，
# 港美客户端（market="hk"/"us"）与 cn 客户端同构、标的按市场注册表校验。
_MARKET_SYMBOLS: dict[str, tuple[str, ...]] = {
    "cn": _UNIVERSE,
    "hk": ("00700",),
    "us": ("AAPL",),
}
_MAX_BARS = 120
_MAX_MONEYFLOW_BARS = 30
_MAX_DIVIDEND_HISTORY = 20
_MAX_BANK_MEMBERS = 20
# 期货/宏观罐头（v1.11 后新数据面）：期货已由 2026-11-17 快照覆盖
# （data.futures）；宏观仍为 PROD 活体探针实证值，不在快照采集范围内。
_FUT_CANS: dict[str, float] = {"$FUT_CLOSE": 5354.0, "$FUT_VOLUME": 302888.0}

# 回放侧暴露的全部门面命名空间：已在 __init__ 挂具体实现的会被
# _UnsupportedNamespace 包一层（保留已实现方法），未挂的整域兜底为
# replay_unsupported。与 api.FRIENDLY_NAMESPACES 同集合，由
# tests/test_interface_quality.py 的签名门禁逐项核对。
_REPLAY_NAMESPACE_NAMES = (
    "kline", "screener", "moneyflow", "margin", "toplist", "cbond", "index",
    "stocks", "statements", "segments", "valuation", "estimates", "indicator",
    "notice", "filings", "pdf_doc", "forecast", "workout", "dividend", "info",
    "equity", "intl", "macro", "backtest", "etf", "futures", "calendar",
    # 3.0 外汇（sys/fx）：快照未拍 → 整域 replay_unsupported，签名由
    # _UnsupportedNamespace 兜底（参数表由门禁逐项核对 live 定义）
    "fx",
    # 3.1 美宏观（sys/fred）：同上，未拍摄 → 整域 replay_unsupported
    "us_macro",
    # 3.1 板块资金流（sys/board）：同上，未拍摄 → 整域 replay_unsupported
    "board",
    # 3.3 大宗交易（sys/blocktrade）：同上，未拍摄 → 整域 replay_unsupported
    "blocktrade",
    # 4.7 股东增减持（sys/holdertrade）：同上，未拍摄 → 整域 replay_unsupported
    "holdertrade",
    # 4.30 涨跌停/炸板榜（sys/limitlist）：同上，未拍摄 → 整域 replay_unsupported
    "limitlist",
    # 3.6 金交所现货（sys/gold）：同上，未拍摄 → 整域 replay_unsupported
    "gold",
    # 4.8 期权（sys/option）：同上，未拍摄 → 整域 replay_unsupported
    "option",
    # 4.23 行业比较（sys/industry，库名 sw）：快照未拍 → 整域 replay_unsupported
    "sw",
    # 4.52 银行资产质量（sys/bank）：**已挂罐头**（replay_examples_ext.json 的
    # bank.* 四条 = 2026-12-22 live 实拍值按新出口口径换算），canned 命中即返回
    # 真数据；未拍参数组合仍落 replay_unsupported。
    "bank",
    # 4.55 门面化（测评批）：spot/survey/holdings/fund 四域 14 面快照未拍 →
    # 整域 replay_unsupported（签名由门禁逐项核对 live 定义）
    "spot",
    "survey",
    "holdings",
    "fund",
)


class _ReplayFiguresUnavailable(UsageError, ImportError):
    """回放 figures 专用双形态异常。

    UsageError 腿：CLI/门面按 WmshareError 闸收口（exit 2 + replay_unsupported）；
    ImportError 腿：示例按「可选依赖缺失」跳过分支接住——live 的
    ``cbond.figures`` 在 ``wmshare[figures]`` 未安装时正抛 ImportError，
    回放侧恒等价于「出图能力不可用」，两形态同真。
    """


def _unsupported(name: str, kind: str = "底层函数") -> UsageError:
    """未回放的函数一律显式报错，绝不返回空结果冒充成功（与真实 Client.call 同向）。"""
    return UsageError(
        f"回放快照不提供{kind} {name!r} 的回放数据；"
        "用 wmshare.load().functions_by_domain() 查可用目录函数，"
        "或改用 Client.from_env() 接真实数据（回放夹具只回放固定快照，不伪造空结果）",
        code="replay_unsupported",
    )

_SNAPSHOT: dict[str, Any] | None = None


def _is_finite_number(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _canonical_data_hash(data: Mapping[str, Any]) -> str:
    payload = json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _norm_day(value: str | None) -> str:
    """日期入参归一（与 live 门面同源 normalize_date；异常回退原值）。"""
    if not value:
        return ""
    try:
        from wmshare.client import normalize_date

        return str(normalize_date(value))
    except Exception:
        return str(value)


def _require_mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{where} 必须是 MAP，收到 {type(value).__name__}")
    return value


def _require_rows(value: Any, where: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise ValueError(f"{where} 必须是 MAP 行数组")
    return value


def _check_finite(value: Any, where: str) -> None:
    if not _is_finite_number(value):
        raise ValueError(f"{where} 必须是有限数字：{value!r}")


def _check_date_not_after(value: Any, where: str) -> None:
    text = str(value or "")[:10]
    if len(text) != 10 or text > _AS_OF:
        raise ValueError(f"{where} 日期非法或晚于 {text}（as_of={_AS_OF}）")


def _check_date_if_present(value: Any, where: str) -> None:
    if value not in (None, ""):
        _check_date_not_after(value, where)


def _check_url(value: Any, where: str) -> None:
    text = str(value or "")
    if text and not text.startswith("https://"):
        raise ValueError(f"{where} 只允许 HTTPS 或空 URL：{text}")


def _validate_snapshot(document: Any) -> dict[str, Any]:
    doc = _require_mapping(document, "replay_data.json")
    if doc.get("schema_version") != _SNAPSHOT_SCHEMA_VERSION:
        raise ValueError(f"replay snapshot schema_version 不兼容：{doc.get('schema_version')!r}")
    if doc.get("as_of") != _AS_OF:
        raise ValueError(f"replay snapshot as_of 应为 {_AS_OF}：{doc.get('as_of')!r}")
    if doc.get("market") != "cn":
        raise ValueError(f"replay snapshot market 应为 cn：{doc.get('market')!r}")
    if doc.get("sdk_version") != _SDK_VERSION:
        raise ValueError(f"replay snapshot sdk_version 不匹配：{doc.get('sdk_version')!r}")
    if doc.get("catalog_rev") != _CATALOG_REV:
        raise ValueError(f"replay snapshot catalog_rev 不匹配：{doc.get('catalog_rev')!r}")
    data = _require_mapping(doc.get("data"), "data")
    if doc.get("content_hash") != _canonical_data_hash(data):
        raise ValueError("replay snapshot content_hash 校验失败")

    universe = data.get("universe")
    if universe != list(_UNIVERSE):
        raise ValueError(f"replay universe 与固定清单不一致：{universe!r}")
    if not isinstance(doc.get("capture_requests"), int) or doc["capture_requests"] < 0:
        raise ValueError("capture_requests 必须是非负整数")
    if not isinstance(doc.get("generated_at"), str) or not doc["generated_at"]:
        raise ValueError("generated_at 必须是非空字符串")

    stocks_rows = _require_rows(data.get("stocks_list"), "stocks_list")
    if [row.get("symbol") for row in stocks_rows] != list(_UNIVERSE):
        raise ValueError("stocks_list 必须按回放宇宙顺序包含 10 只标的")
    industries = _require_rows(data.get("industries"), "industries")
    if not industries:
        raise ValueError("industries 不能为空")
    bank_rows = _require_rows(data.get("industry_members_bank"), "industry_members_bank")
    if not bank_rows or len(bank_rows) > _MAX_BANK_MEMBERS:
        raise ValueError("industry_members_bank 必须包含 1~20 行")

    kline = _require_mapping(data.get("kline_bars"), "kline_bars")
    snapshots = _require_mapping(data.get("kline_snapshot"), "kline_snapshot")
    if set(kline) != set(_UNIVERSE) or not set(_UNIVERSE).issubset(snapshots):
        raise ValueError("K 线必须覆盖回放宇宙；快照必须至少覆盖回放宇宙")
    for sym in _UNIVERSE:
        rows = _require_rows(kline[sym], f"kline_bars[{sym}]")
        if not rows or len(rows) > _MAX_BARS:
            raise ValueError(f"kline_bars[{sym}] 必须有 1~120 行")
        for i, row in enumerate(rows):
            where = f"kline_bars[{sym}][{i}]"
            _check_date_not_after(row.get("date"), f"{where}.date")
            for field in ("close", "volume", "amount", "percent"):
                _check_finite(row.get(field), f"{where}.{field}")
            if float(row["volume"]) < 0 or float(row["amount"]) < 0:
                raise ValueError(f"{where} volume/amount 不能为负")
            if abs(float(row["percent"])) > 1:
                raise ValueError(f"{where}.percent 不是小数口径")
        dates = [str(row.get("date", ""))[:10] for row in rows]
        if dates != sorted(dates):
            raise ValueError(f"kline_bars[{sym}] 不是日期升序（2.0 全库旧→新）")
        snapshot = _require_mapping(snapshots[sym], f"kline_snapshot[{sym}]")
        _check_finite(snapshot.get("close"), f"kline_snapshot[{sym}].close")
        _check_date_not_after(snapshot.get("kline_date"), f"kline_snapshot[{sym}].kline_date")
        # 2.0：快照是拍摄日盘中价（kline_date=拍摄日），日 K 结算面到上一交易日；
        # 升序下最新 bar 在尾行。价格只做同量级校验（盘中必然偏离上一收盘）。
        snap_date = str(snapshot.get("kline_date", ""))[:10]
        last_date = dates[-1]
        if snap_date and snap_date < last_date:
            raise ValueError(f"{sym} snapshot.kline_date 早于最新 bar.date")
        _check_finite(rows[-1].get("close"), f"kline_bars[{sym}][-1].close")
        if not math.isclose(float(snapshot["close"]), float(rows[-1]["close"]),
                            rel_tol=0.20):
            raise ValueError(f"{sym} snapshot.close 与最新 bar.close 相差超 20%")

    for group, max_len in (("moneyflow_bars", _MAX_MONEYFLOW_BARS),
                           ("dividend_history", _MAX_DIVIDEND_HISTORY)):
        source = data["dividend"]["history"] if group == "dividend_history" else data.get(group)
        rows_by_symbol = _require_mapping(source, group)
        if set(rows_by_symbol) != set(_UNIVERSE):
            raise ValueError(f"{group} 必须完整覆盖回放宇宙")
        for sym, rows in rows_by_symbol.items():
            if len(rows) > max_len:
                raise ValueError(f"{group}[{sym}] 超过 {max_len} 行")
            for i, row in enumerate(_require_rows(rows, f"{group}[{sym}]")):
                if "date" in row:
                    _check_date_not_after(row.get("date"), f"{group}[{sym}][{i}].date")
                for field in ("ex_div", "pay"):
                    if field in row:
                        _check_date_if_present(row.get(field), f"{group}[{sym}][{i}].{field}")
                if "net_mf" in row:
                    _check_finite(row.get("net_mf"), f"{group}[{sym}][{i}].net_mf")

    moneyflow_last = _require_mapping(data.get("moneyflow_last"), "moneyflow_last")
    for sym, row in moneyflow_last.items():
        if isinstance(row, dict):
            _check_date_not_after(row.get("date"), f"moneyflow_last[{sym}].date")

    dividend_last = _require_mapping(data["dividend"].get("last"), "dividend.last")
    for sym, row in dividend_last.items():
        if isinstance(row, dict):
            for field in ("ex_div", "pay"):
                _check_date_if_present(row.get(field), f"dividend.last[{sym}].{field}")

    dividend = _require_mapping(data.get("dividend"), "dividend")
    variants = _require_rows(
        dividend.get("screen_quality_by_args"), "dividend.screen_quality_by_args",
    )
    for variant in variants:
        if not isinstance(variant.get("args"), dict) or not isinstance(variant.get("results"), dict):
            raise ValueError("screen_quality_by_args 格式不合法")

    statements = _require_mapping(data.get("statements"), "statements")
    for kind in ("income", "balance", "cashflow"):
        rows = _require_rows(statements.get(kind), f"statements.{kind}")
        if not any(row.get("vals") for row in rows):
            raise ValueError(f"statements.{kind} 缺少非空 vals")

    indicators = _require_mapping(data.get("indicators"), "indicators")
    for code, value in indicators.items():
        _check_finite(value, f"indicators[{code}]")
        if code != "$PE_TTM_LAST" and not 0 <= float(value) <= 1:
            raise ValueError(f"indicators[{code}] 不是小数分位/比率")
    valuation = _require_mapping(data.get("valuation"), "valuation")
    for key in ("current", "median", "min", "max", "pct"):
        _check_finite(valuation.get(key), f"valuation.{key}")
    if not 0 <= float(valuation["pct"]) <= 1:
        raise ValueError("valuation.pct 不是小数口径")

    screener = _require_mapping(data.get("screener"), "screener")
    summary = _require_mapping(screener.get("breadth_summary"), "breadth_summary")
    for key in ("up_pct", "down_pct", "flat_pct"):
        if key in summary:
            _check_finite(summary[key], f"breadth_summary.{key}")
            if float(summary[key]) < 0:
                raise ValueError(f"breadth_summary.{key} 不能为负")
    _check_finite(summary.get("median_pct"), "breadth_summary.median_pct")
    for i, row in enumerate(_require_rows(screener.get("breadth_bins"), "breadth_bins")):
        _check_finite(row.get("pct_of_total"), f"breadth_bins[{i}].pct_of_total")
        if float(row["pct_of_total"]) < 0:
            raise ValueError(f"breadth_bins[{i}].pct_of_total 不能为负")
    for group in ("top_movers_up", "top_movers_down"):
        for i, row in enumerate(_require_rows(screener.get(group), group)):
            _check_finite(row.get("percent"), f"{group}[{i}].percent")
            if abs(float(row["percent"])) > 1:
                raise ValueError(f"{group}[{i}].percent 不是小数口径")

    notices = _require_rows(data.get("notices"), "notices")
    for i, row in enumerate(notices):
        _check_date_not_after(row.get("date"), f"notices[{i}].date")
        _check_date_not_after(row.get("announce_date"), f"notices[{i}].announce_date")
        _check_date_if_present(
            str(row.get("available_at", ""))[:10] or None,
            f"notices[{i}].available_at",
        )
    if not notices:
        raise ValueError("notices 不能为空")
    event = _require_mapping(data.get("notice_event"), "notice_event")
    _check_url(event.get("url"), "notice_event.url")
    _check_url(event.get("pdf_url"), "notice_event.pdf_url")
    if not event.get("url") and not event.get("pdf_url"):
        raise ValueError("notice_event 必须有 URL")
    NoticeStreamEvent.from_dict(event)

    # ---- 2.0 新三面：calendar / margin / futures（2026-11-18 前完全不校验） ----
    calendar = _require_mapping(data.get("calendar"), "calendar")
    seen_cal: list[str] = []
    for i, row in enumerate(_require_rows(calendar.get("days"), "calendar.days")):
        d = str(row.get("date") or "")
        _check_date_not_after(d, f"calendar.days[{i}].date")
        if d in seen_cal:
            raise ValueError(f"calendar.days[{i}] 日期重复：{d}")
        seen_cal.append(d)
    if seen_cal != sorted(seen_cal):
        raise ValueError("calendar.days 必须按日期升序")
    for d, flag in _require_mapping(calendar.get("is_open"), "calendar.is_open").items():
        if not isinstance(flag, bool):
            raise ValueError(f"calendar.is_open[{d}] 必须是 bool")
    for i, row in enumerate(_require_rows(calendar.get("next"), "calendar.next")):
        # next 的日期可以晚于 as_of（未来交易日），只查格式不做 as_of 门控
        d = str(row.get("date") or "")
        if len(d) != 10:
            raise ValueError(f"calendar.next[{i}].date 非法：{d!r}")

    margin = _require_mapping(data.get("margin"), "margin")
    pairs: dict[str, set[str]] = {}
    for i, row in enumerate(_require_rows(margin.get("market_summary"),
                                          "margin.market_summary")):
        d = str(row.get("trade_date") or "")
        ex = str(row.get("exchange") or "")
        _check_date_not_after(d, f"margin.market_summary[{i}].trade_date")
        if ex not in ("SSE", "SZSE"):
            raise ValueError(f"margin.market_summary[{i}].exchange 非法：{ex}")
        if row.get("fin_balance") is not None:
            _check_finite(row.get("fin_balance"),
                          f"margin.market_summary[{i}].fin_balance")
            if float(row["fin_balance"]) <= 0:
                raise ValueError(f"margin.market_summary[{i}].fin_balance 必须为正")
        pairs.setdefault(d, set()).add(ex)
    for d, exs in pairs.items():
        if len(exs) != 2:
            raise ValueError(f"margin.market_summary {d} 沪深不成对：{sorted(exs)}")
    universe_rows = _require_rows(margin.get("universe"), "margin.universe")
    uni_codes = [str(r.get("security_code") or "") for r in universe_rows]
    if len(uni_codes) != len(set(uni_codes)):
        raise ValueError("margin.universe 标的代码重复")
    if not universe_rows or len(universe_rows) > 500:
        raise ValueError("margin.universe 行数不在 [1, 500]")

    futures_book = _require_mapping(data.get("futures"), "futures")
    if not futures_book:
        raise ValueError("futures 快照缺失")
    for fut, snap in futures_book.items():
        row = _require_mapping(snap, f"futures[{fut}]")
        for field in ("close", "settle", "pre_settle"):
            _check_finite(row.get(field), f"futures[{fut}].{field}")
            if float(row[field]) <= 0:
                raise ValueError(f"futures[{fut}].{field} 必须为正")

    # ---- 2.3 新面：回购 / 龙虎榜 / 公告类目 / PDF / 期货映射 ----
    buyback = _require_mapping(data.get("buyback"), "buyback")
    if set(buyback) != set(_UNIVERSE):
        raise ValueError("buyback 必须完整覆盖回放宇宙")
    for sym, snap in buyback.items():
        for field, value in _require_mapping(snap, f"buyback[{sym}]").items():
            if value is None:
                continue  # 无数据源字段如实为 None（不伪造 0）
            _check_finite(value, f"buyback[{sym}].{field}")
            if float(value) < 0:
                raise ValueError(f"buyback[{sym}].{field} 不能为负")

    toplist = _require_mapping(data.get("toplist"), "toplist")
    toplist_date = str(toplist.get("date") or "")
    if len(toplist_date) != 10:
        raise ValueError("toplist.date 必须是 ISO 日期")
    if toplist_date > _AS_OF:
        raise ValueError(f"toplist.date 晚于快照日：{toplist_date}")
    toplist_rows = _require_rows(toplist.get("by_date"), "toplist.by_date")
    for i, row in enumerate(toplist_rows):
        where = f"toplist.by_date[{i}]"
        if str(row.get("date") or "")[:10] != toplist_date:
            raise ValueError(f"{where}.date 与 toplist.date 不一致")
        if len(str(row.get("symbol") or "")) != 6:
            raise ValueError(f"{where}.symbol 必须是 6 位裸码")
        for field in ("close", "pct_chg", "turnover_rate", "amount", "float_mv"):
            _check_finite(row.get(field), f"{where}.{field}")
        # 率高斯上界：amount_ratio 可 >1（小盘高换手）
        for field in ("pct_chg", "turnover_rate", "net_ratio"):
            if abs(float(row.get(field) or 0)) > 1:
                raise ValueError(f"{where}.{field} 不是小数口径")
    toplist_sym = str(toplist.get("symbol") or "")
    if len(toplist_sym) != 6:
        raise ValueError("toplist.symbol 必须是 6 位裸码")
    hist_rows = _require_rows(toplist.get("by_symbol"), "toplist.by_symbol")
    for i, row in enumerate(hist_rows):
        where = f"toplist.by_symbol[{i}]"
        if str(row.get("symbol") or "") != toplist_sym:
            raise ValueError(f"{where}.symbol 不是 {toplist_sym}")
        _check_date_not_after(row.get("date"), f"{where}.date")

    cats = _require_mapping(data.get("notice_categories"), "notice_categories")
    cat_keys = cats.get("keys")
    cat_regex = _require_mapping(cats.get("regex"), "notice_categories.regex")
    if not isinstance(cat_keys, list) or len(cat_keys) < 10:
        raise ValueError("notice_categories.keys 至少 10 类目")
    if set(cat_keys) != set(cat_regex):
        raise ValueError("notice_categories.keys 与 regex 键不一致")
    for key in cat_keys:
        if not str(cat_regex.get(key) or "").strip():
            raise ValueError(f"notice_categories.regex[{key}] 为空")

    pdf = _require_mapping(data.get("pdf_doc"), "pdf_doc")
    pdf_search = _require_rows(pdf.get("search"), "pdf_doc.search")
    pdf_key = str(pdf.get("sample", {}).get("file_key") or "")
    if not pdf_key:
        raise ValueError("pdf_doc.sample.file_key 为空")
    if not any(str(r.get("file_key")) == pdf_key for r in pdf_search):
        raise ValueError("pdf_doc.sample 必须出现在 pdf_doc.search 里")
    for section in ("find_by_key", "status", "read_text", "read_markdown"):
        sec = pdf.get(section)
        if section == "find_by_url" and sec is None:
            continue
        if not isinstance(sec, dict):
            raise ValueError(f"pdf_doc.{section} 必须是 MAP")
    if str(pdf["read_text"].get("file_key")) != pdf_key:
        raise ValueError("pdf_doc.read_text 的 file_key 与 sample 不一致")
    _check_url(pdf["read_text"].get("source_url"), "pdf_doc.read_text.source_url")
    for i, row in enumerate(pdf_search):
        _check_url(row.get("source_url"), f"pdf_doc.search[{i}].source_url")
        _check_url(row.get("oss_url"), f"pdf_doc.search[{i}].oss_url")

    fut_map = _require_mapping(data.get("futures_mapping"), "futures_mapping")
    if not fut_map:
        raise ValueError("futures_mapping 快照缺失")
    for fut, rows in fut_map.items():
        mr_rows = _require_rows(rows, f"futures_mapping[{fut}]")
        dates = []
        for i, row in enumerate(mr_rows):
            where = f"futures_mapping[{fut}][{i}]"
            if str(row.get("symbol") or "") != fut:
                raise ValueError(f"{where}.symbol 不是 {fut}")
            d = str(row.get("date") or "")[:10]
            _check_date_not_after(d, f"{where}.date")
            if not str(row.get("mapping_symbol") or ""):
                raise ValueError(f"{where}.mapping_symbol 为空")
            dates.append(d)
        if dates != sorted(dates):
            raise ValueError(f"futures_mapping[{fut}] 不是日期升序")

    return doc


_VALUATION_DAILY_FIELDS = ("pe_ttm", "pb", "ps", "pr", "total_mv", "circ_mv",
                           "turnover_rate", "dv_ttm", "total_share", "float_share")


def _norm_daily_fields(fields: Any) -> tuple[list[str], list[str]]:
    """与门面 ``ValuationApi._daily_fields`` 同口径：逗号串/list/None → 去重保序。"""
    if fields is None or fields == "":
        return list(_VALUATION_DAILY_FIELDS), []
    if isinstance(fields, str):
        req = [f.strip().lower() for f in fields.split(",") if f.strip()]
    elif isinstance(fields, (list, tuple)):
        req = [str(f).strip().lower() for f in fields]
    else:
        raise UsageError("fields 只接受 list[str] / 逗号字符串 / None", code="params")
    unknown = [f for f in req if f not in _VALUATION_DAILY_FIELDS]
    if unknown:
        raise UsageError(f"fields 含未知字段 {unknown}；只支持 {list(_VALUATION_DAILY_FIELDS)}",
                         code="params")
    return list(dict.fromkeys(req)), []


def load_replay_snapshot() -> dict[str, Any]:
    """加载、校验并返回打包的 回放快照（内部函数，测试和生成器校验可用）。"""
    global _SNAPSHOT
    if _SNAPSHOT is None:
        try:
            raw = _DATA_PATH.read_bytes()
        except OSError as e:
            raise RuntimeError(f"回放快照缺失或不可读：{_DATA_PATH.name}") from e
        if len(raw) > 3 * 1024 * 1024:
            # 768 KiB → 3 MiB（4.36.4 夹具补拍批：三市场 kline.min_bars seal 桶、
            # cbond.board 面板与 event_list 全量、trades_today 100 行等实拍原样
            # 转存；体积闸仍拦「静默膨胀」，提额须在此注明批次）。
            raise RuntimeError("回放快照超过 3 MiB")
        try:
            document = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise RuntimeError("回放快照不是合法 JSON") from e
        _SNAPSHOT = _validate_snapshot(document)
    return _SNAPSHOT


# ---- docs_visible 新面的实拍样例（api_pack_samples 摘录 + 4 个 raw 域补充探针） ----
# 主快照 replay_data.json 冻结（SHA 锚定，不重拍）。新面样例单放在
# replay_examples_ext.json：api_pack_samples 的 maintainer 实拍结果 + 2026-12-21
# 对 holdings/survey/fund.holdings/spot 的 live 小探针。只用于测试与离线回放。
_EXT_SAMPLES_PATH = Path(__file__).parent / "fixtures" / "replay_examples_ext.json"
_EXT_SAMPLES: dict[str, Any] | None = None


def _replay_frame(rows: list[dict[str, Any]]) -> Any:
    from wmshare.client import to_output_frame

    return to_output_frame(rows)


def load_replay_examples_ext() -> dict[str, Any]:
    """加载 docs_visible 新面的离线样例（只读缓存；与主快照分文件）。"""
    global _EXT_SAMPLES
    if _EXT_SAMPLES is None:
        try:
            doc = json.loads(_EXT_SAMPLES_PATH.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise RuntimeError("回放扩展样例缺失或不可读：replay_examples_ext.json") from e
        # 只有 live 门面经 _out() 收口的方法才是 DataFrame；row 列表/字典面保持原样。
        frame_keys = {
            "blocktrade.by_symbol", "board.concept_list", "board.moneyflow_last",
            "estimates.query_forecast", "estimates.query_forecast_detail",
            "estimates.query_rating", "estimates.query_reports", "filings.list",
            "forecast.disclosure_history", "forecast.yjkb", "forecast.yjyg",
            "futures.bars", "futures.holding", "futures.receipts", "futures.wsr", "gold.bars",
            "gold.query_bars", "gold.symbols", "holdertrade.by_symbol",
            "intl.filing_forms", "intl.query_profit_forecast", "limitlist.by_date",
            "option.contracts", "pdf_doc.search", "segments.history",
            "stocks.limit_price_history", "stocks.name_history", "sw.dividend",
            "sw.efficiency", "sw.returns", "sw.share", "sw.valuation",
            "workout.query", "us_macro.points", "stocks.limit_prices",
            "board.moneyflow", "blocktrade.by_date", "futures.settle",
            "intl.query_filings", "intl.query_profit_forecast_detail",
            "stocks.suspend_history", "board.concept_members",
            "holdertrade.by_date", "option.bars", "limitlist.by_symbol",
            "intl.query_filings_recent", "intl.holdings13f_roster", "intl.holdings13f_holders",
            # 4.52 银行资产质量四面（门面经 _out() 收口 → DataFrame）
            "bank.metrics", "bank.series", "bank.board", "bank.metric_ids",
        }
        out: dict[str, Any] = {}
        for key, item in (doc.get("samples") or {}).items():
            result = item.get("result")
            if isinstance(result, list) and key in frame_keys:
                result = _replay_frame(result)
            elif key in ("valuation.daily_basic", "valuation.daily_basic_multi"):
                result = dict(result)
                rows = result.get("data")
                if isinstance(rows, list):
                    rows = sorted(rows, key=lambda r: (str(r.get("date") or ""),
                                                        str(r.get("field") or "")))
                    result["data"] = _replay_frame(rows)
            elif key == "valuation.hist_stats":
                result = dict(result)
                data = dict(result.get("data") or {})
                series = data.get("series")
                if isinstance(series, list):
                    data["series"] = _replay_frame(series)
                result["data"] = data
            out[key] = result
        _EXT_SAMPLES = out
    return _EXT_SAMPLES

def _quality_args_key(min_yield: float | None, payout_min: float | None,
                      payout_max: float | None) -> str:
    return json.dumps(
        {"min_yield": min_yield, "payout_min": payout_min, "payout_max": payout_max},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )


def _slice_years(values: dict[str, Any], years: int) -> dict[str, Any]:
    """Select the latest N reported periods while preserving upstream key order."""
    if years <= 0:
        return {}
    latest = set(sorted(values, key=str, reverse=True)[:years])
    return {key: value for key, value in values.items() if key in latest}


def _slice_statement_rows(rows: list[dict[str, Any]], years: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        if isinstance(item.get("vals"), dict):
            item["vals"] = _slice_years(item["vals"], years)
        for key in ("c", "p", "diff", "diffp"):
            if isinstance(item.get(key), dict):
                item[key] = _slice_years(item[key], years)
        out.append(item)
    return out


def _text_payload(rows: list[dict[str, Any]], limit: int, raw: bool):
    """财经语料夹具：与 live 门面同形——默认 DataFrame，``_raw=True`` 行数组。"""
    rows = rows[: max(0, int(limit))]
    return rows if raw else pd.DataFrame(rows)


class ReplayPoller:
    """零网络公告轮询桩：复刻首轮交付、ack 后不重投与 seek 语义。"""

    def __init__(self, event: dict[str, Any],
                 on_events: Callable[[list[NoticeStreamEvent]], Any] | None = None):
        self._event = NoticeStreamEvent.from_dict(event)
        self._on_events = on_events
        self._acked = False

    def poll_now(self) -> list[NoticeStreamEvent]:
        if self._acked:
            return []
        self._acked = True
        events = [self._event]
        if self._on_events is not None:
            self._on_events(events)
        return events

    def seek_oldest(self, market: str = "cn") -> int:
        if market != "cn":
            raise UsageError("回放快照只支持 cn 市场", code="replay_market")
        self._acked = False
        return self._event.seq

    def start(self) -> None:
        return None

    def stop(self, timeout: float = 5.0) -> None:
        return None

    @property
    def running(self) -> bool:
        return False

    def __enter__(self) -> "ReplayPoller":
        return self

    def __exit__(self, *exc: Any) -> None:
        return None


def _live_facade(ns: str, method: str) -> Any:
    """取真实门面方法（仅用于读取签名）；取不到返回 None。

    延迟导入避免回放夹具 ↔ api 循环依赖：api 模块在 import 期会 import client，
    而 client 侧不 import 回放夹具。
    """
    try:
        from wmshare.api import FRIENDLY_NAMESPACES
    except Exception:  # pragma: no cover - 目录/门面损坏时不该让 回放客户端整体不可用
        return None
    cls = FRIENDLY_NAMESPACES.get(ns)
    return getattr(cls, method, None) if cls is not None else None


class _UnsupportedNamespace(SimpleNamespace):
    """整域未回放的命名空间垫片：任意方法名都返回 replay_unsupported 抛错体。

    README 承诺 ``replay_client()`` 与真实客户端**同签名**，但早期实现直接不给
    未回放的命名空间，用户照抄 ``cli.notice.has_buyback(...)`` 会撞 ``AttributeError``
    ——那是「假装没有这个方法」，与承诺相反，也让调用方无法区分「夹具没拍」和
    「SDK 没这个能力」。垫片把两者分开：属性存在、可调用、调用即抛
    ``UsageError(code="replay_unsupported")``，消息带命名空间/方法名与切换指引。

    dunder 名（``__wrapped__``、``__deepcopy__`` 等）照常抛 ``AttributeError``，
    否则 ``copy``/``inspect``/``repr`` 会拿到假的可调用对象而行为诡异。
    """

    def __init__(self, ns: str, backed: Any = None,
                 canned: Mapping[str, Any] | None = None) -> None:
        if backed is not None:
            super().__init__(**backed.__dict__)
        else:
            super().__init__()
        self._replay_ns = ns
        self._replay_canned = dict(canned or {})
        # 已实现方法遇到「参数组合没拍」的 replay_unsupported 时退回实拍样例；
        # 其它错误（如 replay_symbol）原样抛出，不吞。
        for attr, value in list(self.__dict__.items()):
            if attr.startswith("_") or not callable(value):
                continue
            if f"{ns}.{attr}" in self._replay_canned:
                setattr(self, attr, self._canned_retry(attr, value))

    def _facade_signature(self, name: str) -> Any:
        live = _live_facade(self._replay_ns, name)
        if live is None:
            return None
        try:
            return inspect.signature(live).replace(
                parameters=list(inspect.signature(live).parameters.values())[1:])
        except (TypeError, ValueError):
            return None

    def _canned_retry(self, name: str, orig: Any) -> Any:
        key = f"{self._replay_ns}.{name}"
        canned = self._replay_canned[key]

        def _canned_with_retry(*args: Any, **kwargs: Any) -> Any:
            try:
                return orig(*args, **kwargs)
            except UsageError as e:
                if e.code != "replay_unsupported":
                    raise
                return copy.deepcopy(canned)

        _canned_with_retry.__name__ = getattr(orig, "__name__", name)
        _canned_with_retry.__qualname__ = f"ReplayClient.{self._replay_ns}.{name}"
        sig = self._facade_signature(name)
        if sig is not None:
            _canned_with_retry.__signature__ = sig  # type: ignore[attr-defined]
        return _canned_with_retry

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)

        key = f"{self._replay_ns}.{name}"
        canned = self.__dict__.get("_replay_canned") or {}
        if key in canned:
            def _canned_method(*args: Any, **kwargs: Any) -> Any:
                return copy.deepcopy(canned[key])

            _canned_method.__name__ = name
            _canned_method.__qualname__ = f"ReplayClient.{self._replay_ns}.{name}"
            sig = self._facade_signature(name)
            if sig is not None:
                _canned_method.__signature__ = sig  # type: ignore[attr-defined]
            return _canned_method

        def _unsupported_method(*args: Any, **kwargs: Any) -> Any:
            raise _unsupported(f"{self._replay_ns}.{name}", "门面方法")

        _unsupported_method.__name__ = name
        _unsupported_method.__qualname__ = f"ReplayClient.{self._replay_ns}.{name}"
        live = _live_facade(self._replay_ns, name)
        if live is not None:
            try:
                # 把 live 的形参表（去掉 self）挂上去，让同签名门禁与
                # ``inspect.signature`` 看到真实签名而不是 (*args, **kwargs)。
                _unsupported_method.__signature__ = inspect.signature(live).replace(  # type: ignore[attr-defined]
                    parameters=list(inspect.signature(live).parameters.values())[1:])
            except (TypeError, ValueError):  # 内建/签名不可读时退回泛参
                pass
        return _unsupported_method


class ReplayClient:
    """``wmshare.Client`` 的固定快照替身：覆盖 examples 和公开文档调用面。"""

    def __init__(self, market: str = "cn") -> None:
        document = load_replay_snapshot()
        self._doc = document
        self._data: dict[str, Any] = document["data"]
        self._universe = tuple(self._data["universe"])
        market = str(market or "cn").strip().lower()
        if market not in _MARKET_SYMBOLS:
            raise UsageError(
                f"回放夹具只覆盖市场 {sorted(_MARKET_SYMBOLS)}，收到 {market!r}",
                code="params",
            )
        self._market = market
        self.kline = SimpleNamespace(
            bars=self._kline_bars,
            snapshot=self._kline_snapshot,
            live=self._kline_snapshot,
            last=self._kline_last,
            batch_live=self._kline_batch_live,
            # 4.36.4 夹具补拍：分时/3 秒面接罐头（此前是垫片显式报错）
            min1=self._kline_min1,
            min_bars=self._kline_min_bars,
            trades_today=self._kline_trades_today,
        )
        self.moneyflow = SimpleNamespace(
            last=self._moneyflow_last, bars=self._moneyflow_bars,
            board=self._moneyflow_board, snapshot=self._moneyflow_snapshot,
            hsgt=(
                lambda begin=None, end=None, limit=60, *, _raw=False, _fields=None: (
                    _ for _ in ()).throw(_unsupported("moneyflow.hsgt", "底层函数"))
            ),
            market=(
                lambda begin=None, end=None, limit=60, *, _raw=False, _fields=None: (
                    _ for _ in ()).throw(_unsupported("moneyflow.market", "底层函数"))
            ),
        )
        self.statements = SimpleNamespace(
            income=self._statement("income"),
            balance=self._statement("balance"),
            cashflow=self._statement("cashflow"),
            audit=self._statement_audit,
            notes=self._statement_notes,
            notes_index=self._statement_notes_index,
            policies=self._statement_policies,
        )
        self.indicator = SimpleNamespace(
            get=self._indicator_get,
            metrics=self._indicator_metrics,
            history=self._indicator_history,
        )
        # 宏观域罐头：形状与真实返回同构（series 最新在前、CPI=价格指数点、GDP=元）
        self.macro = SimpleNamespace(
            # 4.36.4 夹具补拍：官方储备三面接罐头（api_pack 样本 + 探针实拍）
            reserves=self._macro_reserves,
            reserves_asof=self._macro_reserves_asof,
            reserves_history=self._macro_reserves_history,
            query=self._macro_query,
            asof=lambda code: 107107120000000,
            spots=lambda code, n=4: ["2026:Q3", "2026:Q2", "2026:Q1", "2025:Q4"][:n],
            sampling_of=lambda code: "quarter",
            bond_curve=lambda curve_name, tenor: 0.016822,
            nev_monthly=lambda brand, field: 40000,
            nev_weekly=lambda brand, field: None,
            avc_monthly=lambda category, field: None,
            chinaiol_monthly=lambda category, field: None,
            cpca_top=lambda manufacturer, field: 45.5113,
            phone_share=lambda brand, field="share": 11,
            # 4.35.0 行业情报名单/时序：4.36.2 起接罐头（api_pack_samples 2026-12-11
            # 实拍原样转存 data.intel，零新增 EC；此前是显式 replay_unsupported 桩）
            intel_list=self._intel_list,
            intel_series=self._intel_series,
            calendar=(
                lambda begin=None, end=None, country="", importance=0,
                record_type="", limit=100, *, _raw=False, _fields=None: (
                    _ for _ in ()).throw(_unsupported("macro.calendar", "底层函数"))
            ),
        )
        self.notice = SimpleNamespace(
            list=self._notice_list,
            categories=self._notice_categories,
            category_regex=self._notice_category_regex,
            major_events=self._notice_major_events,
        )
        # 4.29.0 专业版补口第二期：融资事件两面（000858 events / 600036 bonds）
        self.financing = SimpleNamespace(
            events=self._financing_events,
            preshares=self._financing_preshares,
            bonds=self._financing_bonds,
        )
        # 批次1/3 暴露层：equity/pdf_doc/toplist 快照未拍摄 → 显式 replay_unsupported（签名同形）
        # 解禁厚口径两接口（2026-12-03）：与 live 同形（symbol/limit），未拍摄 → 显式报。
        self.equity = SimpleNamespace(
            buyback_snapshot=self._equity_buyback_snapshot,
            query_exec_change_history=self._equity_query_exec_change_history,
            query_staff=self._equity_query_staff,
            query_holder10_history=self._equity_query_holder10_history,
            query_raise_projects=self._equity_query_raise_projects,
            query_lt_equity=self._equity_query_lt_equity,
            query_wealth_mgmt=self._equity_query_wealth_mgmt,
            query_securities=self._equity_query_securities,
            query_contract_stats=self._equity_query_contract_stats,
            query_contracts=self._equity_query_contracts,
            query_release_batches=lambda symbol, limit=40: (_ for _ in ()).throw(
                _unsupported("equity.query_release_batches", "底层函数")),
            query_release_holders=lambda symbol, limit=40: (_ for _ in ()).throw(
                _unsupported("equity.query_release_holders", "底层函数")),
        )
        self.toplist = SimpleNamespace(
            by_date=self._toplist_by_date,
            by_symbol=self._toplist_by_symbol,
            seats_by_date=self._toplist_seats_by_date,
            seats_by_symbol=self._toplist_seats_by_symbol,
        )
        # 财经语料（2026-12-07 B1）：元数据行罐头，与 live 门面同形——
        # 默认 DataFrame、_raw=True 行数组（2026-12-07 4.20.1 修：此前夹具
        # 返回 list，示例按 list 写，live 是 DataFrame → 示例实跑 TypeError）。
        # 正文列 live 即不透出，夹具天然无 content/main_content/rich_text 键；
        # 最新在前。
        self.text = SimpleNamespace(
            cctv_daily=lambda date, limit=50, *, _raw=False: (
                _text_payload(
                    [
                        {"date": "2026-12-05",
                         "title": "【勇毅前行开新局——2026年中国经济回望】全国统一大市场建设向纵深推进",
                         "url": "https://tv.cctv.com/2026/12/05/VIDEt7d5HeqVWGYDuOQ3PPkS261205.shtml"},
                        {"date": "2026-12-05",
                         "title": "丁薛祥出席2026年郑州—卢森堡“空中丝绸之路”国际合作论坛并会见与会外国领导人",
                         "url": "https://tv.cctv.com/2026/12/05/VIDEhqGVMI6ByZTdR0HQYoLB261205.shtml"},
                        {"date": "2026-12-05",
                         "title": "国内联播快讯",
                         "url": "https://tv.cctv.com/2026/12/05/VIDEmufbSndFN8M6EJJZQSbW261205.shtml"},
                    ],
                    limit,
                    _raw,
                )
                if str(date).strip()
                else ([] if _raw else pd.DataFrame())
            ),
            irm_qa=lambda date="", limit=50, *, _raw=False: _text_payload(
                [
                    {"answer_date": "2026-12-07 12:36:59", "board": "012002",
                     "company": "大华股份", "es_id": "11_2419166743947075584",
                     "industry": "制造业", "pub_date": "2026-12-04 14:01:16",
                     "qa_status": 2, "symbol": "002236"},
                    {"answer_date": "2026-12-07 11:47:24", "board": "012002",
                     "company": "科伦药业", "es_id": "11_2418768834286018560",
                     "industry": "制造业", "pub_date": "2026-12-04 01:09:13",
                     "qa_status": 2, "symbol": "002422"},
                ],
                limit,
                _raw,
            ),
            # time 降序（新→旧）：与 live 门面同向——2026-12-09 修 flash_latest
            # 底层 SORTBY 取负号 bug 后，夹具必须同步降序，否则离线/live 方向漂移。
            flash_latest=lambda limit=50, source="", *, _raw=False: _text_payload(
                [
                    {"id": "202612073948815335", "source": "em",
                     "symbol": "202612073948815335",
                     "time": "2026-12-07 13:28:32",
                     "title": "卓越睿新跌逾60% 近6000万股限售股将解禁"},
                    {"id": "202612073948815154", "source": "em",
                     "symbol": "202612073948815154",
                     "time": "2026-12-07 13:28:10",
                     "title": "澳大利亚标普/ASX 200指数收跌0.2%报9,142.10点"},
                ],
                limit,
                _raw,
            ),
            # 4.23 经营评述：快照未拍摄 → 显式 replay_unsupported（签名同形）
            biz_review=lambda symbol, limit=10, *, _raw=False: (
                _unsupported("text.biz_review", "门面方法") if symbol else None
            ),
        )
        self.pdf_doc = SimpleNamespace(
            search=self._pdf_search,
            read_text=self._pdf_read_text,
            read_markdown=self._pdf_read_markdown,
            status=self._pdf_status,
            find_by_url=self._pdf_find_by_url,
            find_by_key=self._pdf_find_by_key,
        )
        self.dividend = SimpleNamespace(
            last=self._dividend_last,
            yield_ttm=self._dividend_yield,
            history=self._dividend_history,
            screen_quality=self._dividend_screen_quality,
            index_where_high_yield_5=self._dividend_expression,
            # 收息场景闭环（sys/income）：快照未拍摄 → 显式 replay_unsupported（签名同形）
            rating=self._dividend_rating,
            diagnose=self._dividend_diagnose,
            calendar=self._dividend_calendar,
            decomp=self._dividend_decomp,
        )
        self.info = SimpleNamespace(profile=self._profile)
        self.backtest = SimpleNamespace(run=self._backtest_run)
        self.stocks = SimpleNamespace(
            list=self._stocks_list,
            industries=self._industries,
            industry_members=self._industry_members,
        )
        self.screener = SimpleNamespace(
            screen_limit_up=lambda symbol: self._screen(symbol, "limit_up"),
            screen_above_ma20=lambda symbol: self._screen(symbol, "above_ma20"),
            screen_volume_spike=(
                lambda symbol, min_ratio=None: self._screen(symbol, "volume_spike",
                                                           min_ratio=min_ratio)),
            screen_up_today=lambda symbol: self._screen(symbol, "up_today"),
            index_breadth_summary=(
                lambda idx=None: dict(self._data["screener"]["breadth_summary"])),
            index_breadth_bins=lambda idx=None: (lambda rows: (
                __import__("wmshare.client", fromlist=["to_output_frame"]).to_output_frame(rows)))(
                [dict(row) for row in self._data["screener"]["breadth_bins"]]),
            index_top_movers=self._top_movers,
            query=self._screen_query,
        )
        self.valuation = SimpleNamespace(
            hist_stats=self._valuation_hist_stats,
            daily_basic=self._valuation_daily_basic,
            daily_basic_multi=self._valuation_daily_basic_multi,
            daily_basic_coverage=self._valuation_daily_basic_coverage)
        self.index = self._index_ns()
        # 2.0 新面：快照已覆盖（calendar/margin 市场面/futures），逐面回放。
        # 快照是真实 API 固定日拍摄，方向/形态与 live 同构。
        self.futures = SimpleNamespace(
            snapshot=self._futures_snapshot,
            get=self._futures_get,
            bars=self._futures_bars,
            mapping=self._futures_mapping,
            daily=self._futures_daily,
        )
        self.calendar = SimpleNamespace(
            days=self._calendar_days,
            is_open=self._calendar_is_open,
            next=self._calendar_next,
        )
        # 4.36.4 夹具补拍：fx / us_macro / intl / cbond 由整域垫片转为
        # 「已拍方法逐面回放、未拍方法仍由垫片显式报错」。
        self.fx = SimpleNamespace(
            rate=self._fx_rate,
            history=self._fx_history,
            bars=self._fx_bars,
            list=self._fx_list,
        )
        self.us_macro = SimpleNamespace(
            topics=self._us_macro_topics,
            search=self._us_macro_search,
            series_meta=self._us_macro_series_meta,
            points=self._us_macro_points,
        )
        self.intl = SimpleNamespace(
            query_ccass=self._intl_query_ccass,
            hk_hold=self._intl_hk_hold,
            query_shareholders=self._intl_query_shareholders,
            query_sellshort=self._intl_query_sellshort,
        )
        self.cbond = SimpleNamespace(
            daily=self._cbond_daily,
            board=self._cbond_board,
            event_list=self._cbond_event_list,
            article=self._cbond_article,
            figures=self._cbond_figures,
        )
        self.margin = SimpleNamespace(
            # 形参与 live 逐字对齐（symbol/limit/_fields）：未回放要报 replay_unsupported，
            # 不能靠 *a/**kw 让 TypeError/静默吞参数。
            query=lambda symbol, limit=20, begin=None, end=None, _fields=None: (
                _ for _ in ()).throw(_unsupported("margin.query", "底层函数")),
            market_summary=self._margin_market_summary,
            universe=self._margin_universe,
        )
        self.batch_all = self._batch_all
        self.batch_iter = self._batch_iter
        self.call_batch = self._call_batch
        self.notice_poller = self._notice_poller
        self.call = self._call
        self.cost_estimate = self._cost_estimate
        self._wrap_namespaces()

    # ---- 同签名承诺的兜底：缺失方法/整域缺失都要报 replay_unsupported ----
    # README 说 replay_client() 与真实客户端同签名。已实现的命名空间只挂了一部分
    # 方法，未挂的（如 notice.has_buyback）曾经直接 AttributeError；整域未拍的
    # （cbond/etf/...）连属性都没有。这里统一套上 _UnsupportedNamespace，把
    # 「快照没拍」和「SDK 没这个能力」区分开。
    _UNBACKED_NAMESPACES = (
        # cbond/intl 已于 4.36.4 挂已拍方法（daily/board/event_list、
        # query_ccass/shareholders/sellshort），迁出本清单
        "segments", "filings", "forecast", "workout",
        "estimates", "etf",
    )

    def _wrap_namespaces(self) -> None:
        canned = load_replay_examples_ext()
        for name in _REPLAY_NAMESPACE_NAMES:
            current = self.__dict__.get(name)
            if current is None:
                setattr(self, name, _UnsupportedNamespace(name, canned=canned))
            else:
                setattr(self, name, _UnsupportedNamespace(name, backed=current,
                                                          canned=canned))


    def _cost_estimate(self, name: str, /, **params: Any) -> dict:
        """EC 预估与真实客户端同源（模块级 estimate_cost，纯离线零请求）。"""
        from wmshare.client import estimate_cost

        return estimate_cost(name, params)

    # ---- 公告类目表：优先回放快照（与 live 同源），快照缺段时退回内置表 ----
    # 内置表是 2.3.0 手抄的兜底（旧快照不含 notice_categories 段时仍可用），
    # 快照重拍后以快照为准——类目/正则一旦上游变化，回放会自动跟随。

    _NOTICE_CATEGORY_REGEX = {
        "reduction": "减持|減持",
        "insider_buy": "增持|增持",
        "buyback": "回购|購回",
        "equity_incentive": "股权激励|股權激勵",
        "forecast": "业绩预告|业绩快报|業績|中期業績|末期業績|季度業績",
        "dividend": "分配|派息|股息",
        "risk": "处罚|诉讼|风险|ST|退市|异常波动|问询|處罰|訴訟|風險",
        "mna": "重组|并购|收购|要约|重組|併購|收購|要約",
        "contract": "重大合同|重大合約",
        "pledge": "质押|冻结|質押|凍結",
        "issue": "增发|配售|供股",
        "report": "报告全文|報告全文|年報|年报|季报|季報",
        "suspend": "停牌|复牌|停牌|復牌",
        "correct": "更正|延期披露|更正|延期披露",
    }

    def _notice_category_table(self) -> dict[str, str]:
        stored = self._data.get("notice_categories") or {}
        keys = stored.get("keys") or []
        regex = stored.get("regex") or {}
        if keys and regex and len(regex) >= len(keys):
            return {str(k): str(regex.get(k, k)) for k in keys}
        return dict(self._NOTICE_CATEGORY_REGEX)

    def _notice_categories(self) -> list:
        return list(self._notice_category_table())

    def _notice_category_regex(self, key: str) -> str:
        table = self._notice_category_table()
        return str(table.get(key, key))

    def _equity_buyback_snapshot(self, symbol: str) -> Any:
        """2.3：回购六口径快照（回放宇宙 10 票已拍；其余报 replay_symbol）。"""
        sym = self._require_symbol(symbol)
        return dict(self._data["buyback"][sym])

    def _equity_pro_rows(self, key: str, symbol: str) -> list[dict[str, Any]]:
        table = (self._data.get("equity_pro") or {}).get(key) or {}
        sym = str(symbol)
        if sym not in table:
            sym = self._require_symbol(symbol)
        return [dict(r) for r in table.get(sym) or []]

    def _equity_query_exec_change_history(self, symbol: str,
                                          limit: int = 120,
                                          begin: str | None = None,
                                          end: str | None = None) -> Any:
        if isinstance(limit, bool) or not isinstance(limit, int) \
                or not 1 <= limit <= 200:
            raise UsageError(f"limit 只支持 1~200，收到 {limit!r}", code="range")
        rows = self._equity_pro_rows("exec_change_history", symbol)
        return self._df_asc(rows[:int(limit)], "end_date")

    def _equity_query_staff(self, symbol: str, years: int = 10) -> Any:
        if isinstance(years, bool) or not isinstance(years, int) \
                or not 1 <= years <= 30:
            raise UsageError(f"years 只支持 1~30，收到 {years!r}", code="range")
        rows = self._equity_pro_rows("staff", symbol)
        rows = sorted(rows, key=lambda r: int(r.get("year") or 0))
        return self._df_asc(rows[-int(years):], "year")

    def _equity_query_holder10_history(self, symbol: str,
                                       limit_periods: int = 8,
                                       begin: str | None = None,
                                       end: str | None = None) -> Any:
        if isinstance(limit_periods, bool) or not isinstance(limit_periods, int) \
                or not 1 <= limit_periods <= 48:
            raise UsageError(f"limit_periods 只支持 1~48，收到 {limit_periods!r}",
                             code="range")
        rows = self._equity_pro_rows("holder10_history", symbol)
        periods = sorted({str(r.get("end_date") or "") for r in rows})
        keep = set(periods[-int(limit_periods):])
        rows = [r for r in rows if str(r.get("end_date") or "") in keep]
        return self._df_asc(rows, "end_date")

    def _indicator_history(self, symbol: str, codes: list, freq: str = "annual",
                           periods: int | None = None, *,
                           native: bool = False) -> Any:
        """指标多期序列（长表罐头，签名与 live 逐参同形）。"""
        if isinstance(codes, str) or not isinstance(codes, (list, tuple)) \
                or not 1 <= len(codes) <= 40:
            raise UsageError(f"codes 需为 1–40 个指标码的列表，收到 {codes!r}",
                             code="range")
        f = str(freq or "annual").strip().lower()
        if f in ("year", "y"):
            f = "annual"
        if f == "q":
            f = "quarter"
        if f not in ("annual", "quarter"):
            raise UsageError(f"freq 只支持 annual/quarter，收到 {freq!r}", code="range")
        cap = 16 if f == "annual" else 28
        p = (10 if f == "annual" else 12) if periods is None else periods
        if isinstance(p, bool) or not isinstance(p, int) or not 1 <= p <= cap:
            raise UsageError(f"periods 只支持 1~{cap}（{f}），收到 {periods!r}",
                             code="range")
        want = {str(c).strip().upper().lstrip("$") for c in codes}
        rows = self._equity_pro_rows("indicator_history", symbol)
        rows = [r for r in rows if str(r.get("freq")) == f
                and str(r.get("code")).lstrip("$") in want]
        if periods is not None:
            keep = sorted({str(r.get("period")) for r in rows})[-int(p):]
            rows = [r for r in rows if str(r.get("period")) in keep]
        return self._df_asc(rows, "period")

    def _equity_query_raise_projects(self, symbol: str, limit: int = 100,
                                     begin: str | None = None,
                                     end: str | None = None) -> Any:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
            raise UsageError(f"limit 只支持 1~200，收到 {limit!r}", code="range")
        rows = self._equity_pro_rows("raise_projects", symbol)
        return self._df_asc(rows[:int(limit)], "notice_date")

    def _equity_query_lt_equity(self, symbol: str, years: int = 10) -> Any:
        if isinstance(years, bool) or not isinstance(years, int) or not 1 <= years <= 30:
            raise UsageError(f"years 只支持 1~30，收到 {years!r}", code="range")
        rows = self._equity_pro_rows("lt_equity", symbol)
        return self._df_asc(rows[-int(years):], "end_date")

    def _equity_query_wealth_mgmt(self, symbol: str, limit: int = 100,
                                  begin: str | None = None,
                                  end: str | None = None) -> Any:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise UsageError(f"limit 只支持 1~500，收到 {limit!r}", code="range")
        rows = self._equity_pro_rows("wealth_mgmt", symbol)
        return self._df_asc(rows[:int(limit)], "announce_date")

    def _equity_query_securities(self, symbol: str, years: int = 10) -> Any:
        if isinstance(years, bool) or not isinstance(years, int) or not 1 <= years <= 30:
            raise UsageError(f"years 只支持 1~30，收到 {years!r}", code="range")
        rows = self._equity_pro_rows("securities", symbol)
        return self._df_asc(rows[-int(years):], "end_date")

    def _equity_query_contract_stats(self, symbol: str, years: int = 10) -> Any:
        if isinstance(years, bool) or not isinstance(years, int) or not 1 <= years <= 30:
            raise UsageError(f"years 只支持 1~30，收到 {years!r}", code="range")
        rows = self._equity_pro_rows("contract_stats", symbol)
        return self._df_asc(rows[-int(years):], "year")

    def _equity_query_contracts(self, symbol: str, limit: int = 100,
                                year: int | None = None) -> Any:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
            raise UsageError(f"limit 只支持 1~200，收到 {limit!r}", code="range")
        rows = self._equity_pro_rows("contracts", symbol)
        if year:
            rows = [r for r in rows if int(r.get("year") or 0) == int(year)]
        return self._df_asc(rows[:int(limit)], "announce_date")

    # ---- 2.3 pdf_doc：全库检索 / 点查 / 正文预览（快照含检索结果 + 一条正文）----

    def _pdf_search(self, stock_code: str = "", title: str = "",
                    announce_date_from: str = "", announce_date_to: str = "",
                    status: str = "", kind: str = "", limit: int = 20,
                    skip: int = 0, _raw: bool = False) -> Any:
        """按快照里的检索结果做本地过滤（live 是服务端查询）。"""
        rows = [dict(r) for r in self._data["pdf_doc"]["search"]]
        if stock_code:
            rows = [r for r in rows if str(r.get("stock_code")) == str(stock_code)]
        if status:
            rows = [r for r in rows if str(r.get("status")) == str(status)]
        if kind:
            rows = [r for r in rows if str(r.get("kind")) == str(kind)]
        if title:
            rows = [r for r in rows if str(title) in str(r.get("title") or "")]
        if announce_date_from:
            rows = [r for r in rows
                    if str(r.get("announce_date") or "") >= announce_date_from]
        if announce_date_to:
            rows = [r for r in rows
                    if str(r.get("announce_date") or "") <= announce_date_to]
        rows = rows[int(skip):int(skip) + int(limit)]
        if _raw:
            return rows
        return self._df_asc(rows, "updated_at")

    def _pdf_row(self, file_key: str, source_url: str) -> dict[str, Any] | None:
        """在快照的检索结果里找一行（live 是 store 点查）。"""
        for row in self._data["pdf_doc"]["search"]:
            if file_key and str(row.get("file_key")) == str(file_key):
                return dict(row)
            if source_url and str(row.get("source_url")) == str(source_url):
                return dict(row)
        return None

    def _pdf_require_sampled(self, stored: dict[str, Any], file_key: str,
                             source_url: str, what: str) -> None:
        """快照只存一条正文样本；请求的不是它时明确报错（不返错数据）。"""
        row = self._pdf_row(file_key, source_url)
        if row is None or str(row.get("file_key")) != str(stored.get("file_key")):
            raise UsageError(
                f"回放快照只回放一条 PDF {what}（pdf_doc.search() 的首条）；"
                f"收到 file_key={file_key!r} source_url={source_url!r}",
                code="replay_symbol",
            )

    def _pdf_read_text(self, file_key: str = "", source_url: str = "") -> Any:
        stored = self._data["pdf_doc"]["read_text"]
        self._pdf_require_sampled(stored, file_key, source_url, "正文")
        return dict(stored)

    def _pdf_read_markdown(self, file_key: str = "", source_url: str = "",
                           stock_code: str = "", period: str = "") -> Any:
        stored = self._data["pdf_doc"]["read_markdown"]
        if file_key or source_url:
            self._pdf_require_sampled(stored, file_key, source_url, "markdown")
        return dict(stored)

    def _pdf_status(self, file_key: str = "", source_url: str = "") -> Any:
        stored = self._data["pdf_doc"]["status"]
        self._pdf_require_sampled(stored, file_key, source_url, "状态")
        return dict(stored)

    def _pdf_find_by_url(self, url: str) -> Any:
        found = self._data["pdf_doc"].get("find_by_url")
        row = self._pdf_row("", url)
        if row is None:
            return None
        return dict(found) if found else row

    def _pdf_find_by_key(self, file_key: str) -> Any:
        found = self._data["pdf_doc"].get("find_by_key")
        row = self._pdf_row(file_key, "")
        if row is None:
            return None
        return dict(found) if found else row

    # ---- 2.3 toplist：指定日榜单 / 单票上榜历史 ----

    def _toplist_by_date(self, trade_date: str, limit: int = 100,
                         _raw: bool = False) -> Any:
        from wmshare.client import normalize_date

        stored_date = str(self._data["toplist"]["date"])
        if normalize_date(trade_date) != stored_date:
            raise UsageError(
                f"回放快照只含 {stored_date} 的龙虎榜（榜单盘后 T+1 落库）；"
                f"收到 {trade_date!r}", code="replay_symbol",
            )
        rows = [dict(r) for r in self._data["toplist"]["by_date"]]
        rows = rows[:int(limit or len(rows))]
        if _raw:
            return rows
        return self._df_asc(rows, "date")

    def _toplist_by_symbol(self, symbol: str, limit: int = 100,
                           begin: str | None = None, end: str | None = None,
                           _raw: bool = False) -> Any:
        stored_sym = str(self._data["toplist"]["symbol"])
        code = str(symbol)
        for prefix in ("cn.", "sh.", "sz.", "bj."):
            if code.lower().startswith(prefix):
                code = code[len(prefix):]
        for suffix in (".SH", ".SZ", ".BJ"):
            if code.upper().endswith(suffix):
                code = code[:-len(suffix)]
        if code != stored_sym:
            raise UsageError(
                f"回放快照只含 {stored_sym} 的上榜历史；收到 {symbol!r}",
                code="replay_symbol",
            )
        rows = [dict(r) for r in self._data["toplist"]["by_symbol"]]
        # 快照按最新在前（与 live by_symbol 同序）
        rows = rows[:int(limit or len(rows))]
        if _raw:
            return rows
        return self._df_asc(rows, "date")

    # ---- 4.26.2 toplist.seats_*：席位明细（夹具存上游 raw 原值行）----
    # 夹具按上游行合同存（trade_date / 带后缀代码字段 / *_rate 百分数 / side）。
    # 回放直接接门面的真实投影函数，但要与 live 的两层保持同序：
    # ① client.call 的 apply_units 按目录 units 声明换算率字段（percent→小数）
    # ② 门面的 _project_seat_rows 做字段改名/枚举映射
    # _raw=True 跳过 ②，① 是全库基础口径不随 _raw 回退。

    def _notice_major_events(self, symbol: str, limit: int = 200,
                             _raw: bool = False) -> Any:
        stored = str(self._data.get("notice_major_symbol")
                     or next(iter(self._data["notice_major"]), ""))
        code = str(symbol)
        if code != stored:
            raise UsageError(
                f"回放快照只含 {stored} 的重大事件清单；收到 {symbol!r}",
                code="replay_symbol",
            )
        rows = [dict(r) for r in self._data["notice_major"].get(stored, [])]
        if not rows:
            raise _unsupported("notice.query_major_events", "重大事件")
        rows = rows[:int(limit)] if limit else rows
        if _raw:
            return rows
        return self._df_asc(rows, "date")

    def _financing_events(self, symbol: str, limit: int = 100,
                          _raw: bool = False) -> Any:
        stored = str(self._data["financing"]["events_symbol"])
        code = str(symbol)
        if code != stored:
            raise UsageError(
                f"回放快照只含 {stored} 的融资事件清单；收到 {symbol!r}",
                code="replay_symbol",
            )
        rows = [dict(r) for r in self._data["financing"]["events"]]
        if not rows:
            raise _unsupported("financing.events", "融资事件")
        rows = rows[:int(limit)] if limit else rows
        if _raw:
            return rows
        return self._df_asc(rows, "date")

    def _financing_preshares(self, symbol: str, limit: int = 100,
                             _raw: bool = False) -> Any:
        stored = str(self._data["financing"].get("preshares_symbol") or "600036")
        code = str(symbol)
        if code != stored:
            raise UsageError(
                f"回放快照只含 {stored} 的优先股发行清单；收到 {symbol!r}",
                code="replay_symbol",
            )
        rows = [dict(x) for x in self._data["financing"].get("preshares", [])]
        if not rows:
            raise _unsupported("financing.preshares", "优先股发行")
        rows = rows[:int(limit)] if limit else rows
        if _raw:
            return rows
        return self._df_asc(rows, "name")

    def _financing_bonds(self, symbol: str, limit: int = 100,
                         _raw: bool = False) -> Any:
        stored = str(self._data["financing"]["bonds_symbol"])
        code = str(symbol)
        if code != stored:
            raise UsageError(
                f"回放快照只含 {stored} 的债券发行清单；收到 {symbol!r}",
                code="replay_symbol",
            )
        rows = [dict(r) for r in self._data["financing"]["bonds"]]
        if not rows:
            raise _unsupported("financing.bonds", "债券发行")
        rows = rows[:int(limit)] if limit else rows
        if _raw:
            return rows
        return self._df_asc(rows, "notice_date")

    def _toplist_seats_by_date(self, trade_date: str, limit: int | None = None,
                               _raw: bool = False) -> Any:
        from wmshare.api import _project_seat_rows
        from wmshare.client import normalize_date
        from wmshare.units import apply_units

        # 席位面与榜单面不同日有档（live 实测：榜单 2026-11-18 有行，
        # 席位只在 12-03/12-04/12-07 有档），故席位用独立锚 seats_date。
        stored_date = str(self._data["toplist"].get("seats_date")
                          or self._data["toplist"]["date"])
        if normalize_date(trade_date) != stored_date:
            raise UsageError(
                f"回放快照只含 {stored_date} 的龙虎榜席位明细；"
                f"收到 {trade_date!r}", code="replay_symbol",
            )
        rows = [dict(r) for r in self._data["toplist"].get("seats_by_date", [])]
        if not rows:
            raise _unsupported("toplist.seats_by_date", "席位明细")
        # 与 live 同序：单位换算在投影之前
        rows = apply_units(rows, {"units": {"buy_rate": "percent",
                                            "sell_rate": "percent"}},
                           fname="toplist.seats_by_date", validate=False)
        if _raw:
            return rows[:int(limit)] if limit else rows
        projected = _project_seat_rows(rows)
        if limit:
            projected = projected[:int(limit)]
        return self._df_asc(projected, "date")

    def _toplist_seats_by_symbol(self, symbol: str, limit: int = 100,
                                 begin: str | None = None,
                                 end: str | None = None,
                                 _raw: bool = False) -> Any:
        from wmshare.api import _project_seat_rows
        from wmshare.units import apply_units

        if int(limit) > 200:
            raise UsageError(
                f"回放同 live：limit={limit} 超过单次上限 200", code="range")
        stored_sym = str(self._data["toplist"]["symbol"])
        code = str(symbol)
        for prefix in ("cn.", "sh.", "sz.", "bj."):
            if code.lower().startswith(prefix):
                code = code[len(prefix):]
        for suffix in (".SH", ".SZ", ".BJ"):
            if code.upper().endswith(suffix):
                code = code[:-len(suffix)]
        if code != stored_sym:
            raise UsageError(
                f"回放快照只含 {stored_sym} 的席位明细；收到 {symbol!r}",
                code="replay_symbol",
            )
        rows = [dict(r) for r in self._data["toplist"].get("seats_by_symbol", [])]
        if not rows:
            raise _unsupported("toplist.seats_by_symbol", "席位明细")
        rows = apply_units(rows, {"units": {"buy_rate": "percent",
                                            "sell_rate": "percent"}},
                           fname="toplist.seats_by_symbol", validate=False)
        rows = rows[:int(limit or len(rows))]
        if _raw:
            return rows
        return self._df_asc(_project_seat_rows(rows), "date")

    # ---- 2.3 futures.mapping：换月映射（窗口过滤）----

    def _futures_mapping(self, symbol: str, begin: str = "", end: str = "",
                         _raw: bool = False) -> Any:
        from wmshare.client import normalize_date

        code = str(symbol).upper().strip()
        stored = self._data["futures_mapping"].get(code)
        if stored is None:
            raise UsageError(
                f"回放快照只含 {sorted(self._data['futures_mapping'])} 的换月映射；"
                f"收到 {symbol!r}", code="replay_symbol",
            )
        rows = [dict(r) for r in stored]
        if begin:
            b = normalize_date(begin)
            rows = [r for r in rows if str(r.get("date")) >= b]
        if end:
            e = normalize_date(end)
            rows = [r for r in rows if str(r.get("date")) <= e]
        if _raw:
            return rows
        # live 的 mapping 是 date 升序（store 层已 sort）
        return self._df_asc(rows, "date")

    def _futures_daily(self, contract_code: str | None = None,
                       trade_date: str | None = None, exchange: str | None = None,
                       begin: str | None = None, end: str | None = None,
                       limit: int = 500, offset: int = 0,
                       _raw: bool = False) -> Any:
        # 签名与 live 门面逐字对齐（签名门禁 逐参比对）；全合约日线离线快照
        # 未拍摄 → 显式 replay_unsupported（不假装有能力、不静默吞参）。
        raise UsageError(
            "futures.daily：离线回放快照未拍摄（全合约日线）；"
            "请用 live 客户端或 _raw=True 直读", code="replay_unsupported")

    def _df_asc(self, rows: Any, key: str = "date", *,
                desc: bool = False) -> Any:
        """2.0 同形：回放行列表按日期排序 + DataFrame 输出（与 live 门面同形同向）。

        ``desc=True`` 对应事件流（最新在前），与 live 的
        ``_sort_rows_by_date(rows, desc=True)`` 同向——防坑清单 #4「夹具与 live
        必须同向」。
        """
        from wmshare.client import to_output_frame
        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
            rows = sorted(rows, key=lambda r: str(r.get(key) or ""), reverse=desc)
        return to_output_frame(rows)

    def _require_symbol(self, symbol: str) -> str:
        sym = str(symbol)
        allowed = _MARKET_SYMBOLS[self._market]
        if sym not in allowed:
            raise UsageError(
                f"回放快照只支持 {self._market} 市场标的：{', '.join(allowed)}；收到 {sym!r}",
                code="replay_symbol",
            )
        return sym

    def _require_snapshot_symbol(self, symbol: str) -> str:
        sym = str(symbol)
        if self._market == "us" and sym == "AAPL":
            return sym  # 4.36.4 港美补拍：AAPL 快照走 kline_ext 罐头
        if sym not in self._data["kline_snapshot"]:
            raise UsageError(
                f"replay snapshot 只支持回放宇宙与银行成分；收到 {sym!r}", code="replay_symbol",
            )
        return sym

    def _kline_bars(self, symbol: str, n: int | None = None, adj: str | None = None,
                    begin: str | None = None, end: str | None = None,
                    freq: str | None = None, _raw: bool = False,
                    _fields: Any = None) -> Any:
        # 签名与 live 门面逐字对齐：未回放的能力报 replay_unsupported（不是 TypeError）。
        if _raw:
            raise UsageError("回放快照不提供 kline.bars 的 _raw 原始口径",
                             code="replay_unsupported")
        if adj is not None or begin is not None or end is not None or freq:
            # 4.36.4 夹具补拍：区间/周月频/港美组合接罐头（跨市场标的按
            # live 的 symbol 形态路由，不走 cn 宇宙注册表）
            ext_rows = self._kline_bars_ext(symbol, n=n, adj=adj,
                                            begin=begin, end=end, freq=freq)
            if ext_rows is None:
                raise UsageError(
                    "回放快照 kline.bars 补拍组合：600519 区间 2026-01-01..2026-06-30、"
                    "600519 周 K n=20、AAPL 月 K n=12 adj=qfq、AAPL 日/周 K n=5、"
                    "00700 日 K n=6；组合外请用 Client.from_env()",
                    code="replay_unsupported",
                )
            rows = [dict(row) for row in ext_rows]
            if _fields is not None:
                from wmshare.client import project_fields
                rows = project_fields(rows, _fields, fname="kline.bars")
            return self._df_asc(rows)
        count = 120 if n is None else int(n)
        if count <= 0:
            raise UsageError("n 必须为正整数", code="params")
        if count > _MAX_BARS:
            raise UsageError(
                f"回放快照最多保存 {_MAX_BARS} 根日 K，收到 {count}", code="replay_limit",
            )
        sym = str(symbol)
        if sym not in self._data["kline_bars"]:
            # 港美补拍标的（00700/AAPL）：精确罐头匹配；组合外按市场注册表报
            ext_rows = self._kline_bars_ext(symbol, n=count, adj=None,
                                            begin=None, end=None, freq=None)
            if ext_rows is None:
                self._require_symbol(symbol)
                raise UsageError(
                    "回放快照 kline.bars 补拍组合：AAPL 日/周 K n=5、00700 日 K n=6；"
                    "组合外请用 Client.from_env()",
                    code="replay_unsupported",
                )
            rows = [dict(row) for row in ext_rows]
            if _fields is not None:
                from wmshare.client import project_fields
                rows = project_fields(rows, _fields, fname="kline.bars")
            return self._df_asc(rows)
        sym = self._require_symbol(symbol)
        # 快照升序存储（2.0 口径）；n = 最近 n 根 → 取尾部，与 live 语义一致
        rows = [dict(row) for row in self._data["kline_bars"][sym][-count:]]
        if _fields is not None:
            from wmshare.client import project_fields
            rows = project_fields(rows, _fields, fname="kline.bars")
        return self._df_asc(rows)

    def _kline_bars_ext(self, symbol: str, *, n: int | None, adj: str | None,
                        begin: str | None, end: str | None,
                        freq: str | None) -> list[dict[str, Any]] | None:
        """区间/周月频/港美组合的精确罐头匹配（2026-12-12 实拍，见 data.kline_ext）。"""
        ext = self._data.get("kline_ext") or {}
        sym = str(symbol)
        f = str(freq).strip().lower() if freq else ""
        weekly = f in ("w", "week", "weekly")
        monthly = f in ("m", "month", "monthly")
        if (sym == "600519" and adj is None and not f and begin and end
                and _norm_day(begin) == "2026-01-01"
                and _norm_day(end) == "2026-06-30"):
            return ext.get("bars_window_600519_2026h1")
        if sym == "600519" and adj is None and weekly and int(n or 0) == 20:
            return ext.get("bars_w_600519_n20")
        if sym == "AAPL" and monthly and adj == "qfq" and int(n or 0) == 12:
            return ext.get("bars_aapl_m12_qfq")
        if sym == "AAPL" and not f and adj is None and int(n or 0) == 5:
            return ext.get("bars_us_aapl_d5")
        if sym == "AAPL" and weekly and adj is None and int(n or 0) == 5:
            return ext.get("bars_us_aapl_w5")
        if sym == "00700" and not f and adj is None and int(n or 0) == 6:
            return ext.get("bars_hk_00700_n6")
        return None

    def _kline_snapshot(self, symbol: Any, _raw: bool = False,
                        _fields: Any = None) -> Any:
        """单票 MAP；传列表（≥3 票）与 live 同形——一次请求的 BatchResult。

        1.22.1 起 live 的列表入参自动路由批量原生实现（单次 eval、EC 按量），
        回放必须同形同次数，否则示例会教出「批量=12 次请求」的旧口径。
        """
        if isinstance(symbol, (list, tuple)):
            syms = list(dict.fromkeys(str(s) for s in symbol))
            if len(syms) >= 3:
                return BatchResult(results={self._require_snapshot_symbol(s):
                                            self._kline_snapshot(s) for s in syms},
                                   requests=1, requested=len(syms))
            return BatchResult(
                results={self._require_snapshot_symbol(s): self._kline_snapshot(s)
                         for s in syms},
                requests=len(syms), requested=len(syms))
        sym = self._require_snapshot_symbol(symbol)
        if sym == "AAPL" and self._market == "us":
            can = (self._data.get("kline_ext") or {}).get("snapshot_us_aapl")
            if can is not None:
                return dict(can)
        row = dict(self._data["kline_snapshot"][sym])
        if _raw:
            raise UsageError("回放快照不提供 kline.snapshot 的 _raw 原始口径",
                             code="replay_unsupported")
        if _fields is not None:
            from wmshare.client import project_fields
            row = project_fields(row, _fields, fname="kline.snapshot")
        return row

    def _kline_last(self, symbol: str, _raw: bool = False) -> Any:
        """最新一根日 K（与 live `kline.last` 同形：date/open/high/low/close/...）。"""
        if _raw:
            raise UsageError("回放快照不提供 kline.last 的 _raw 原始口径",
                             code="replay_unsupported")
        if str(symbol) == "00700":
            # 4.36.4 港美补拍：00700 从日 K 罐头取末行（与 live 语义一致）
            rows = (self._data.get("kline_ext") or {}).get("bars_hk_00700_n6") or []
            return dict(rows[-1]) if rows else None
        sym = self._require_symbol(symbol)
        rows = self._data["kline_bars"][sym]
        return dict(rows[-1]) if rows else None

    # ---- 4.36.4 夹具补拍：分时/3 秒面（罐头见 data.kline_ext）----
    def _kline_min1(self, symbol: str) -> Any:
        can = (self._data.get("kline_ext") or {}).get("min1_600519")
        if str(symbol) == "600519" and can is not None:
            return dict(can)
        raise _unsupported(f"kline.min1({symbol!r})", "分时快照")

    def _kline_min_bars(self, symbol: str, day: str | None = None) -> Any:
        ext = self._data.get("kline_ext") or {}
        can: dict[str, Any] | None = None
        if str(symbol) == "600519":
            if day is None:
                can = ext.get("min_bars_600519")
            elif _norm_day(day) == "2026-12-01":
                can = ext.get("min_bars_600519_day_2026_12_01")
        elif str(symbol) == "00700" and day is None:
            can = ext.get("min_bars_hk_00700")
        elif str(symbol) == "AAPL" and day is None:
            can = ext.get("min_bars_us_aapl")
        if can is None:
            raise _unsupported(
                f"kline.min_bars({symbol!r}, day={day!r})", "分时 seal 档")
        return dict(can)

    def _kline_trades_today(self, symbol: str, limit: int = 500,
                            _raw: bool = False, _fields: Any = None) -> Any:
        if _raw:
            raise UsageError("回放快照不提供 kline.trades_today 的 _raw 原始口径",
                             code="replay_unsupported")
        rows = (self._data.get("kline_ext") or {}).get("trades_today_600519_100") or []
        count = int(limit)
        if str(symbol) != "600519" or count <= 0 or count > len(rows):
            raise UsageError(
                f"回放快照 trades_today 只拍 600519 最近 {len(rows)} 行，"
                f"收到 {symbol!r} limit={count}",
                code="replay_unsupported" if str(symbol) != "600519" else "replay_limit",
            )
        out = [dict(row) for row in rows[:count]]
        if _fields is not None:
            from wmshare.client import project_fields
            out = project_fields(out, _fields, fname="kline.trades_today")
        from wmshare.client import to_output_frame
        return to_output_frame(out)

    def _kline_batch_live(self, symbols: list[str], _raw: bool = False) -> dict[str, dict[str, Any]]:
        return {self._require_snapshot_symbol(s): dict(self._data["kline_snapshot"][s])
                for s in symbols}

    # ---- 2.0 新面回放（calendar / margin 市场面 / futures）----
    def _calendar_rows(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self._data["calendar"]["days"]]

    def _calendar_days(self, begin: str, end: str, limit: int | None = None) -> Any:
        from wmshare.client import normalize_date

        b, e = normalize_date(begin), normalize_date(end)
        source = self._calendar_rows()
        if self._market == "us":
            # 4.36.4 港美补拍：美历走 data.calendar_us 罐头（2026-11 NYSE）
            source = [dict(r) for r in
                      (self._data.get("calendar_us") or {}).get("days_nov_2026") or []]
        rows = [r for r in source if b <= str(r.get("date")) <= e]
        if limit:
            rows = rows[: int(limit)]
        return self._df_asc(rows, "date")

    def _calendar_is_open(self, date: str) -> bool:
        from wmshare.client import normalize_date

        d = normalize_date(date)
        stored = self._data["calendar"].get("is_open") or {}
        if d in stored:
            return bool(stored[d])
        return any(str(r.get("date")) == d for r in self._calendar_rows())

    def _calendar_next(self, date: str, n: int | None = None) -> Any:
        from wmshare.client import normalize_date

        d = normalize_date(date)
        book = self._data["calendar"]
        if self._market == "us":
            # 4.36.4 港美补拍：美历 next 走 data.calendar_us 罐头（自 2026-11-25）
            book = {"next": (self._data.get("calendar_us") or {}).get("next_from_2026-11-25") or []}
        rows = [dict(r) for r in book["next"]
                if str(r.get("date")) > d]
        cap = int(n or 1)
        return self._df_asc(rows[:cap], "date")

    def _margin_market_summary(self, limit: int | None = None, _fields: Any = None) -> Any:
        rows = [dict(r) for r in self._data["margin"]["market_summary"]]
        rows.sort(key=lambda r: str(r.get("trade_date")))      # 2.0 升序
        if limit:
            rows = rows[-int(limit):]                          # 取最近 N 行
        if _fields is not None:
            from wmshare.client import project_fields
            rows = project_fields(rows, _fields, fname="margin.market_summary")
        return self._df_asc(rows, "trade_date")

    def _margin_universe(self, limit: int | None = None, _fields: Any = None) -> Any:
        rows = [dict(r) for r in self._data["margin"]["universe"]]
        rows.sort(key=lambda r: str(r.get("security_code")))
        if limit:
            rows = rows[: int(limit)]
        if _fields is not None:
            from wmshare.client import project_fields
            rows = project_fields(rows, _fields, fname="margin.universe")
        return self._df_asc(rows, "security_code")

    def _futures_snapshot(self, fut_code: str, freq: str = "d") -> dict[str, Any]:
        code = str(fut_code or "").strip().upper()
        bare = code[3:] if code.startswith("CN.") else code      # RB.SHF / IF.CFX
        f = str(freq or "d").lower()
        if f not in ("d", "day", "daily"):
            # 4.36.4 夹具补拍：m 频快照接罐头（AL.SHF，见 data.futures_m）
            m_book = self._data.get("futures_m") or {}
            snap_m = m_book.get(bare)
            if snap_m is not None and f in ("m", "month", "monthly"):
                return dict(snap_m.get("snapshot") or {})
            raise _unsupported(f"futures.snapshot(freq={freq!r})",
                               "回放快照只回放日频与 AL.SHF 的 m 频")
        book = self._data.get("futures") or {}
        snap = book.get(bare) or book.get(f"cn.{bare}")
        if snap is None:
            raise UsageError(
                f"回放快照未回放 {fut_code}（快照覆盖 {sorted(book)}）",
                code="replay_unsupported")
        out = dict(snap)
        out.setdefault("date", SNAPSHOT_AS_OF)  # 与 live 的 date 键对齐（快照日）
        return out

    def _futures_get(self, fut_code: str, field: str = "close",
                     freq: str | None = None, native: bool = False) -> Any:
        snap = self._futures_snapshot(fut_code, freq or "d")
        text = str(field or "").strip()
        if text.startswith("$"):
            # $码 → 短名（与 live 同口径：日频域内 code→短名 反查）
            from wmshare.api import FuturesApi

            text = FuturesApi._FREQ_CODES["d"].get(text, "")
            if not text:
                raise UsageError(f"未知指标 {field!r}", code="params")
        if text not in snap:
            raise UsageError(f"回放快照 {fut_code} 无字段 {text!r}", code="replay_unsupported")
        return snap[text]

    def _futures_bars(self, fut_code: str, n: int | None = None,
                      begin: str | None = None, end: str | None = None,
                      freq: str | None = None, fields: Any = None,
                      _raw: bool = False) -> Any:
        # 签名与 live 门面逐字对齐（签名门禁 逐参比对）；历史序列
        # 是点读面（点×码计费），离线快照不回放——显式 replay_unsupported。
        # 4.36.4 夹具补拍：AL.SHF m 频 n=6 接罐头（GUIDE 期货块）。
        code = str(fut_code or "").strip().upper()
        bare = code[3:] if code.startswith("CN.") else code
        f = str(freq or "d").lower()
        if (bare == "AL.SHF" and f in ("m", "month", "monthly")
                and begin is None and end is None and int(n or 0) == 6):
            book = self._data.get("futures_m") or {}
            rows = (book.get("AL.SHF") or {}).get("bars_n6") or []
            return self._df_asc([dict(row) for row in rows])
        raise _unsupported("futures.bars", kind="期货历史序列")

    def _moneyflow_last(self, symbol: str, _raw: bool = False) -> Any:
        if _raw:
            raise UsageError("回放快照不提供 _raw 原始口径", code="replay_unsupported")
        sym = self._require_symbol(symbol)
        value = self._data["moneyflow_last"][sym]
        return dict(value) if isinstance(value, dict) else value

    def _moneyflow_bars(self, symbol: str, n: int | None = None,
                        begin: str | None = None, end: str | None = None,
                        _raw: bool = False, _fields: Any = None) -> Any:
        # 签名与 live 门面逐字对齐（含区间参数）：未回放的能力报 replay_unsupported，
        # 不能靠「参数不存在」抛 TypeError 让调用方以为是自己写错了。
        if begin is not None or end is not None or _raw:
            raise UsageError(
                "回放快照只覆盖不带日期区间的 moneyflow.bars(n<=60)",
                code="replay_unsupported",
            )
        count = 20 if n is None else int(n)
        if count <= 0 or count > _MAX_MONEYFLOW_BARS:
            raise UsageError(
                f"回放快照最多保存 {_MAX_MONEYFLOW_BARS} 根资金流，收到 {count}",
                code="replay_limit",
            )
        sym = self._require_symbol(symbol)
        rows = [dict(row) for row in self._data["moneyflow_bars"][sym][-count:]]
        if _fields is not None:
            from wmshare.client import project_fields
            rows = project_fields(rows, _fields, fname="moneyflow.bars")
        return self._df_asc(rows)

    def _moneyflow_board(self) -> Any:
        """回放宇宙（10 只）的全市场快照罐头：由 moneyflow_last 派生、按净流入降序。"""
        rows = []
        for sym, v in self._data["moneyflow_last"].items():
            snap = self._data["kline_snapshot"].get(sym, {})
            rows.append({
                "symbol": sym,
                "name": snap.get("name", ""),
                "net_mf": v.get("net_mf", 0),
                "net_mv_ratio": 0.0,
                "lg_net": v.get("lg_net", 0),
                "elg_net": v.get("elg_net", 0),
                "md_net": v.get("md_net", 0),
                "sm_net": v.get("sm_net", 0),
                "industry": snap.get("industry", ""),
            })
        rows.sort(key=lambda r: r["net_mf"], reverse=True)
        from wmshare.client import to_output_frame
        return to_output_frame(rows)

    def _moneyflow_snapshot(self, symbol: str, _raw: bool = False) -> Any:
        """单票资金流快照罐头：由 moneyflow_last 扩出累计与趋势字段（16 字段）。

        累计口径按当日净额 × N 近似（回放夹具只保证形状与量级，不追求真值）。
        """
        v = self._data["moneyflow_last"].get(symbol)
        if v is None:
            return None
        snap = self._data["kline_snapshot"].get(symbol, {})
        net_mf = v.get("net_mf", 0)
        return {
            "symbol": symbol,
            "name": snap.get("name", ""),
            "industry": snap.get("industry", ""),
            "mf_date": v.get("date", ""),
            "quote_date": v.get("date", ""),
            "source": "replay",
            "net_mf": net_mf,
            "elg_net": v.get("elg_net", 0),
            "lg_net": v.get("lg_net", 0),
            "md_net": v.get("md_net", 0),
            "sm_net": v.get("sm_net", 0),
            "net_5d": net_mf * 5,
            "net_10d": net_mf * 10,
            "net_20d": net_mf * 20,
            "net_mv_ratio": 0.0,
            "trend_5d": "flat",
            "trend_20d": "flat",
        }

    # ---- fundamentals ----
    def _statement(self, kind: str):
        def method(symbol: str, years: int = 5, period: str = "annual",
                   **_kw) -> Any:
            if period == "both":
                # 冻结夹具只有年报档键（无 quarter 键数据）：双视图不造假，
                # 显式标未拍摄面（与 58 对签名门禁同形，仅语义回放不支持）
                raise UsageError("period='both' 未拍摄回放快照（4.9.0 新面）",
                                 code="replay_unsupported")
            if period not in ("annual", "quarter"):
                raise UsageError(f"未知 period={period!r}", code="params")
            if int(years) <= 0:
                raise UsageError("years 必须为正整数", code="params")
            sym = self._require_symbol(symbol)
            if sym != "600519":
                raise UsageError("回放报表快照只覆盖 600519", code="replay_symbol")
            rows = _slice_statement_rows(self._data["statements"][kind], int(years))
            from wmshare.client import to_output_frame
            return to_output_frame(rows)
        return method



    def _statement_audit(self, symbol: str) -> dict[str, str]:
        self._require_symbol(symbol)
        return dict(self._data["statements"]["audit"])

    def _statement_notes(self, symbol: str, code: str,
                         period: str | None = None) -> dict[str, Any]:
        self._require_symbol(symbol)
        sym = str(symbol or "").strip()
        if sym != "600519":
            raise UsageError("回放附注快照只覆盖 600519", code="replay_symbol")
        key = str(code or "").strip()
        book = self._data["statements"].get("notes", {})
        card = book.get(key)
        if card is None:  # 中文名回退（与真实门面脚本内双匹配同语义）
            for _c, v in book.items():
                if str(v.get("cn", "")) == key:
                    card = v
                    break
        if card is None:
            return {"found": False, "code": key, "cn": "",
                    "period": str(period or ""), "source": "", "sections": []}
        out = dict(card)
        if period:
            out["period"] = str(period)
        return out

    def _statement_notes_index(self, symbol: str) -> Any:
        self._require_symbol(symbol)
        sym = str(symbol or "").strip()
        if sym != "600519":
            raise UsageError("回放附注快照只覆盖 600519", code="replay_symbol")
        rows = [dict(r) for r in self._data["statements"].get("notes_index", [])]
        rows.sort(key=lambda r: str(r.get("period", "")), reverse=True)
        rows.sort(key=lambda r: str(r.get("code", "")))
        from wmshare.client import to_output_frame
        return to_output_frame(rows)

    def _statement_policies(self, symbol: str, period: str | None = None,
                            hist_years: int = 0,
                            with_quote: bool = True) -> dict[str, Any]:
        self._require_symbol(symbol)
        sym = str(symbol or "").strip()
        if sym != "600519":
            raise UsageError("回放政策卡快照只覆盖 600519", code="replay_symbol")
        snap = dict(self._data["statements"].get("policies", {}))
        periods = list(snap.get("periods", []))
        if period and period in periods:
            snap["period"] = str(period)
        hy = int(hist_years or 0)
        if hy > 0:
            keep = set(periods[:hy])
            snap["hist"] = [h for h in snap.get("hist", [])
                            if h.get("period") in keep]
        if not with_quote:
            snap["cards"] = [{k: v for k, v in c.items() if k != "quote"}
                             for c in snap.get("cards", [])]
        return snap

    def _indicator_get(self, symbol: str, code: str, fut_symbol: str | None = None,
                       native: bool = False, with_asof: bool = False,
                       **kw: Any) -> Any:
        if with_asof:
            raise UsageError("回放快照不含期次锚点；with_asof 需 live 取数",
                             code="replay_unsupported")
        if code in _FUT_CANS:  # 期货主力连续（合约键仅透传，罐头不随合约变化）
            return _FUT_CANS[code]
        self._require_symbol(symbol)
        try:
            return self._data["indicators"][code]
        except KeyError:
            raise UsageError(
                f"回放快照只保存 indicators：{', '.join(self._data['indicators'])}",
                code="replay_unsupported",
            ) from None

    def _indicator_metrics(self, symbol: str, codes: list[str],
                           fut_symbol: str | None = None, native: bool = False,
                           with_asof: bool = False,
                           **kw: Any) -> dict[str, Any]:
        if with_asof:
            raise UsageError("回放快照不含期次锚点；with_asof 需 live 取数",
                             code="replay_unsupported")
        return {code: self._indicator_get(symbol, code, fut_symbol=fut_symbol,
                                          native=native, **kw) for code in codes}

    # ---- macro 行业情报（4.36.2 罐头：data.intel = api_pack_samples 2026-12-11 实拍）----
    def _intel_list(self, family: str, *, _raw: bool = False, _fields: Any = None) -> Any:
        rows = self._data.get("intel", {}).get("list_cpcatop") or []
        if str(family).strip().lower() != "cpcatop":
            return self._df_asc([], key="period")  # 罐头只拍了 cpcatop；其余族空表（不伪造）
        return self._df_asc([dict(row) for row in rows], key="period")

    def _intel_series(self, family: str, name: str, metric: str, n: int = 24, *,
                      _raw: bool = False, _fields: Any = None) -> Any:
        canned = self._data.get("intel", {}).get("series_cpcatop_byd_wholesale") or []
        if (str(family).strip().lower() != "cpcatop"
                or str(name).strip() != "比亚迪汽车"
                or str(metric).strip() != "wholesale"):
            return self._df_asc([], key="period")  # 罐头只拍了这一组合；其余组合空表
        n = max(1, int(n))
        rows = [dict(row) for row in canned][-n:]  # n 是期档数：取最近 n 期
        return self._df_asc(rows, key="period")

    # ---- disclosure ----
    def _notice_list(self, symbol: str, window: str = "3m", keyword: str = "",
                     limit: int = 20, _raw: bool = False, *,
                     market: str = "") -> Any:
        self._require_symbol(symbol)
        rows = [dict(row) for row in self._data["notices"][:max(0, int(limit))]]
        return self._df_asc(rows)

    def _dividend_last(self, symbol: str, _raw: bool = False) -> Any:
        if _raw:
            raise UsageError("回放快照不提供 _raw 原始口径", code="replay_unsupported")
        sym = self._require_symbol(symbol)
        value = self._data["dividend"]["last"][sym]
        return dict(value) if isinstance(value, dict) else value

    def _dividend_yield(self, symbol: str) -> Any:
        return self._data["dividend"]["yield_ttm"][self._require_symbol(symbol)]

    def _dividend_history(self, symbol: str, limit: int | None = None,
                          begin: str | None = None, end: str | None = None,
                          _raw: bool = False) -> Any:
        if begin is not None or end is not None or _raw:
            raise UsageError("回放分红快照只支持 limit 查询", code="replay_unsupported")
        count = 20 if limit is None else int(limit)
        if count <= 0 or count > _MAX_DIVIDEND_HISTORY:
            raise UsageError(
                f"回放分红快照最多 {_MAX_DIVIDEND_HISTORY} 行，收到 {count}", code="replay_limit",
            )
        sym = self._require_symbol(symbol)
        rows = [dict(row) for row in self._data["dividend"]["history"][sym][:count]]
        return self._df_asc(rows, key="ex_div")

    def _dividend_screen_quality(self, symbol: str, min_yield: float | None = None,
                                 payout_min: float | None = None,
                                 payout_max: float | None = None,
                                 _raw: bool = False) -> bool:
        if _raw:
            raise UsageError("回放夹具的 screen_quality 不提供 _raw 原始口径", code="replay_unsupported")
        sym = self._require_symbol(symbol)
        wanted = _quality_args_key(min_yield, payout_min, payout_max)
        for variant in self._data["dividend"]["screen_quality_by_args"]:
            actual = _quality_args_key(
                variant["args"].get("min_yield"), variant["args"].get("payout_min"),
                variant["args"].get("payout_max"),
            )
            if actual == wanted and sym in variant["results"]:
                return bool(variant["results"][sym])
        raise UsageError(
            "回放快照未捕获该 screen_quality 阈值组合；可先切换真实 Client",
            code="replay_unsupported",
        )

    def _dividend_expression(self) -> str:
        return str(self._data["dividend"]["index_where_high_yield_5"])

    # ---- 收息场景闭环（sys/income）：快照未拍摄，显式 replay_unsupported（签名同形）----
    def _dividend_rating(self, top_n: int = 20, grade: str | None = None,
                         industry: str | None = None,
                         min_yield: float | None = None, gates: bool = True,
                         *, _raw: bool = False) -> Any:
        raise UsageError(
            "回放快照未拍摄收息榜（依赖 cron 物化 memo，离线快照不含）；"
            "切换真实 Client 后调用 cli.dividend.rating(...)",
            code="replay_unsupported",
        )

    def _dividend_diagnose(self, symbols: str | list[str] | tuple[str, ...],
                           include_history: bool = False,
                           *, _raw: bool = False) -> Any:
        raise UsageError(
            "回放快照未拍摄收息诊断（依赖分红查询索引实时评分）；"
            "切换真实 Client 后调用 cli.dividend.diagnose(...)",
            code="replay_unsupported",
        )

    def _dividend_calendar(self, cal_from: str | None = None,
                           cal_to: str | None = None,
                           codes: list[str] | None = None,
                           *, _raw: bool = False) -> Any:
        raise UsageError(
            "回放快照未拍摄分红日历（cn/dividend_calendar 按窗口实时查询）；"
            "切换真实 Client 后调用 cli.dividend.calendar(...)",
            code="replay_unsupported",
        )

    def _dividend_decomp(self, symbols: str | list[str] | tuple[str, ...],
                         years: int = 10, *, _raw: bool = False) -> Any:
        raise UsageError(
            "回放快照未拍摄收益拆解（月 K hfq/nr 双序列实时计算）；"
            "切换真实 Client 后调用 cli.dividend.decomp(...)",
            code="replay_unsupported",
        )

    # ---- 4.36.4 夹具补拍：fx / us_macro / intl / cbond / macro 储备三面 ----
    # 罐头来源：api_pack_samples 原样转存 + 探针实拍组合（capture 2026-12-12），
    # 未拍组合一律显式 replay_unsupported（签名由垫片镜像 live 定义）。

    def _fx_rate(self, ccy: str = "USD", *, _raw: bool = False) -> Any:
        if _raw:
            raise UsageError("回放快照不提供 fx.rate 的 _raw 原始口径",
                             code="replay_unsupported")
        can = (self._data.get("fx_cans") or {}).get("rate_usd")
        if str(ccy).strip().upper() in ("USD",) and can is not None:
            return dict(can)
        raise _unsupported(f"fx.rate({ccy!r})", "汇率快照")

    def _fx_history(self, ccy: str = "USD", n: int = 30, *,
                    _raw: bool = False, _fields: Any = None) -> Any:
        rows = (self._data.get("fx_cans") or {}).get("history_usd_n30") or []
        count = int(n) if int(n) > 0 else 30
        if str(ccy).strip().upper() != "USD" or count > len(rows):
            raise _unsupported(f"fx.history({ccy!r}, n={n})", "汇率日线")
        out = [dict(row) for row in rows[-count:]]
        if _fields is not None:
            from wmshare.client import project_fields
            out = project_fields(out, _fields, fname="fx.history")
        return self._df_asc(out)

    def _fx_bars(self, ccy: str = "USD", begin: str | None = None,
                 end: str | None = None, limit: int = 500,
                 *, _raw: bool = False, _fields: Any = None) -> Any:
        rows = (self._data.get("fx_cans") or {}).get("bars_usd_2026_11") or []
        if (str(ccy).strip().upper() != "USD"
                or _norm_day(begin) != "2026-11-01" or _norm_day(end) != "2026-11-21"
                or int(limit) < len(rows)):
            raise _unsupported(
                f"fx.bars({ccy!r}, begin={begin!r}, end={end!r})", "汇率区间")
        out = [dict(row) for row in rows]
        if _fields is not None:
            from wmshare.client import project_fields
            out = project_fields(out, _fields, fname="fx.bars")
        return self._df_asc(out)

    def _fx_list(self, *, _raw: bool = False, _fields: Any = None) -> Any:
        rows = (self._data.get("fx_cans") or {}).get("list") or []
        out = [dict(row) for row in rows]
        if _fields is not None:
            from wmshare.client import project_fields
            out = project_fields(out, _fields, fname="fx.list")
        from wmshare.client import to_output_frame
        return to_output_frame(out)

    def _us_macro_topics(self, *, _raw: bool = False) -> Any:
        if _raw:
            raise UsageError("回放快照不提供 us_macro.topics 的 _raw 原始口径",
                             code="replay_unsupported")
        rows = (self._data.get("us_macro_cans") or {}).get("topics") or []
        from wmshare.client import to_output_frame
        return to_output_frame([dict(row) for row in rows])

    def _us_macro_search(self, keyword: str = "", limit: int = 20,
                         *, _raw: bool = False, _fields: Any = None) -> Any:
        rows = (self._data.get("us_macro_cans") or {}).get("search_keyword_通胀_limit5") or []
        if "通胀" not in str(keyword) or int(limit) > len(rows):
            raise _unsupported(f"us_macro.search({keyword!r}, {limit})", "序列检索")
        out = [dict(row) for row in rows[: int(limit)]]
        if _fields is not None:
            from wmshare.client import project_fields
            out = project_fields(out, _fields, fname="us_macro.search")
        from wmshare.client import to_output_frame
        return to_output_frame(out)

    def _us_macro_series_meta(self, series_id: str = "GDP", *,
                              _raw: bool = False) -> Any:
        if _raw:
            raise UsageError("回放快照不提供 us_macro.series_meta 的 _raw 原始口径",
                             code="replay_unsupported")
        can = (self._data.get("us_macro_cans") or {}).get("series_meta_gdp")
        if str(series_id).strip().upper() == "GDP" and can is not None:
            return dict(can)
        raise _unsupported(f"us_macro.series_meta({series_id!r})", "序列元数据")

    def _us_macro_points(self, series_id: str = "GDP", begin: str | None = None,
                         end: str | None = None, limit: int = 500,
                         *, _raw: bool = False, _fields: Any = None) -> Any:
        rows = (self._data.get("us_macro_cans") or {}).get("points_gdp_n20") or []
        if (str(series_id).strip().upper() != "GDP"
                or begin is not None or end is not None or int(limit) > len(rows)):
            raise _unsupported(
                f"us_macro.points({series_id!r}, begin={begin!r}, end={end!r}, "
                f"limit={limit})", "点序列")
        out = [dict(row) for row in rows[: int(limit)]]
        if _fields is not None:
            from wmshare.client import project_fields
            out = project_fields(out, _fields, fname="us_macro.points")
        return self._df_asc(out)

    def _macro_query(self, code: str, n: int = 6) -> dict[str, Any]:
        """与 live MacroApi.query 同形：统一信封 + data.series 升序 DataFrame。

        2026-12-31：服务端起回传 requested/cap（期数上限按频度分级，日 2000 /
        月 600 / 季 240 / 年 120），SDK 据此区分「被 cap 截断」与「数据不足」。
        夹具必须同形，否则 offline 永远测不到 truncated 分支。
        """
        raw_series = [
            {"sas": "600519:2026:M09", "annual": 2026, "sampling": "M09",
             "value": 100.9},
            {"sas": "600519:2026:M08", "annual": 2026, "sampling": "M08",
             "value": 100.8},
            {"sas": "600519:2026:M07", "annual": 2026, "sampling": "M07",
             "value": 100.5},
        ][:n]
        series = sorted(raw_series, key=lambda r: str(r.get("sas") or ""))
        latest = raw_series[0] if raw_series else None
        from wmshare.client import to_output_frame
        data = {"frequency": "month", "periods": 3, "latest": latest,
                "series": to_output_frame(series),
                # 月频上限 600，与 sys/macro/query.xs macro.spots_max 对齐
                "requested": n, "cap": 600}
        asof = str(series[-1].get("sas") or "") if series else ""
        return {"ok": True, "as_of": asof, "data": data, "meta": {}}

    def _macro_reserves(self, *, _raw: bool = False, _fields: Any = None) -> Any:
        if _raw:
            raise UsageError("回放快照不提供 macro.reserves 的 _raw 原始口径",
                             code="replay_unsupported")
        rows = (self._data.get("macro_ext") or {}).get("reserves") or []
        out = [dict(row) for row in rows]
        if _fields is not None:
            from wmshare.client import project_fields
            out = project_fields(out, _fields, fname="macro.reserves")
        from wmshare.client import to_output_frame
        return to_output_frame(out)

    def _macro_reserves_asof(self, kind: str = "forex") -> Any:
        can = (self._data.get("macro_ext") or {}).get("reserves_asof_forex")
        if str(kind).strip().lower() == "forex" and can is not None:
            return dict(can)
        raise _unsupported(f"macro.reserves_asof({kind!r})", "储备时点")

    def _macro_reserves_history(self, kind: str = "forex", n: int = 12,
                                *, _raw: bool = False, _fields: Any = None) -> Any:
        rows = (self._data.get("macro_ext") or {}).get("reserves_history_forex_n6") or []
        count = int(n) if int(n) > 0 else 12
        if str(kind).strip().lower() != "forex" or count > len(rows):
            raise _unsupported(f"macro.reserves_history({kind!r}, n={n})", "储备序列")
        out = [dict(row) for row in rows[-count:]]
        if _fields is not None:
            from wmshare.client import project_fields
            out = project_fields(out, _fields, fname="macro.reserves_history")
        return self._df_asc(out)

    def _intl_rows(self, key: str, limit: int) -> Any:
        rows = (self._data.get("intl_ext") or {}).get(key) or []
        from wmshare.client import to_output_frame
        return to_output_frame([dict(row) for row in rows[: max(0, int(limit))]])

    def _intl_query_ccass(self, symbol: str, limit: int = 20) -> Any:
        if str(symbol) == "00700" and (self._data.get("intl_ext") or {}).get("ccass_00700"):
            # 罐头按 limit=10 实拍（实际 6 行）；更大 limit 回放罐头全量并如实截断
            return self._intl_rows("ccass_00700", limit)
        raise _unsupported(f"intl.query_ccass({symbol!r})", "CCASS 筹码")

    def _intl_hk_hold(self, symbol: str, limit: int = 40) -> Any:
        """南向持股：罐头待上游 script 部署后实拍（4.37.0 只交代码与合同）。"""
        if str(symbol) == "00700" and (self._data.get("intl_ext") or {}).get("hk_hold_00700"):
            return self._intl_rows("hk_hold_00700", limit)
        raise _unsupported(
            f"intl.hk_hold({symbol!r})",
            "南向持股（读面代码已随 4.37.0 交付，等待上游部署后实拍样本）",
        )

    def _intl_query_shareholders(self, symbol: str, limit: int = 20) -> Any:
        if str(symbol) == "00700" and (self._data.get("intl_ext") or {}).get("shareholders_00700"):
            return self._intl_rows("shareholders_00700", limit)
        raise _unsupported(f"intl.query_shareholders({symbol!r})", "主要股东")

    def _intl_query_sellshort(self, symbol: str, limit: int = 20,
                              *, begin: str | None = None,
                              end: str | None = None) -> Any:
        if begin is not None or end is not None:
            raise UsageError("回放快照 intl.query_sellshort 不支持 begin/end 区间",
                             code="replay_unsupported")
        key = {"00700": "sellshort_00700", "AAPL": "sellshort_us_aapl"}.get(str(symbol))
        if key and (self._data.get("intl_ext") or {}).get(key):
            return self._intl_rows(key, limit)
        raise _unsupported(f"intl.query_sellshort({symbol!r})", "沽空")

    def _cbond_daily(self, as_of: str | None = None, top_n: int = 20,
                     budget: int = 60) -> dict[str, Any]:
        can = (self._data.get("cbond_cans") or {}).get("daily_top_n20")
        if (as_of is None and int(top_n) == 20 and int(budget) == 60
                and can is not None):
            return dict(can)
        raise _unsupported(
            f"cbond.daily(as_of={as_of!r}, top_n={top_n}, budget={budget})",
            "转债事实包")

    def _cbond_board(self, _raw: bool = False) -> Any:
        if _raw:
            raise UsageError("回放快照不提供 cbond.board 的 _raw 原始口径",
                             code="replay_unsupported")
        rows = (self._data.get("cbond_cans") or {}).get("board") or []
        from wmshare.client import to_output_frame
        return to_output_frame([dict(row) for row in rows])

    def _cbond_event_list(self, _raw: bool = False) -> Any:
        if _raw:
            raise UsageError("回放快照不提供 cbond.event_list 的 _raw 原始口径",
                             code="replay_unsupported")
        rows = (self._data.get("cbond_cans") or {}).get("event_list") or []
        from wmshare.client import to_output_frame
        return to_output_frame([dict(row) for row in rows])

    def _cbond_article(self, payload: dict[str, Any], date: str | None = None,
                       campaign: str | None = None, fig_dir: str = "figs") -> dict[str, str]:
        """成稿罐头：只回放「用 daily_top_n20 罐头信封产出」的那一次实拍。

        成稿内容与事实包一一对应（服务端按 payload 生成）——其他 payload
        或 date/campaign 定制一律显式报，不拿别的成稿冒充。
        """
        can = (self._data.get("cbond_cans") or {}).get("article_of_daily_top_n20") or {}
        result = can.get("result") or {}
        if (isinstance(payload, dict)
                and payload.get("coverage", {}).get("requests_made") == 18
                and str(payload.get("date") or "").replace("-", "")
                == str(result.get("date") or "")
                and date is None and campaign is None):
            return dict(result)
        raise _unsupported("cbond.article", "成稿罐头（只回放 daily_top_n20 配对实拍）")

    def _cbond_figures(self, payload: dict[str, Any], out_dir: str,
                       date: str | None = None,
                       klines: dict[str, Any] | None = None) -> dict[str, str]:
        """回放夹具不出图：双形态异常同时满足两个消费契约。

        live 在 ``wmshare[figures]`` 未安装时抛 ImportError（示例按可选依赖
        跳过）；CLI 的 cbond daily 链按 WmshareError 闸收口（exit 2 +
        replay_unsupported）。回放侧恒等价于「出图能力不可用」，两个消费方
        各按自己的契约接住，消息如实写明是夹具限制。
        """
        raise _ReplayFiguresUnavailable(
            "回放夹具不产出图件（figures 需真实客户端 + wmshare[figures] 可选依赖）",
            code="replay_unsupported",
        )

    # ---- reference ----
    def _profile(self, symbol: str) -> dict[str, Any]:
        self._require_symbol(symbol)
        if symbol != "600519":
            raise UsageError("回放快照 profile 只覆盖 600519", code="replay_symbol")
        return dict(self._data["profile"])

    def _stocks_list(self) -> Any:
        from wmshare.client import to_output_frame
        return to_output_frame([dict(row) for row in self._data["stocks_list"]])

    def _industries(self, level: int | None = None) -> Any:
        if level is not None and int(level) != 1:
            raise UsageError("回放快照只保存一级行业", code="replay_limit")
        from wmshare.client import to_output_frame
        return to_output_frame([dict(row) for row in self._data["industries"]])

    def _industry_members(self, industry: str, top_n: int | None = None) -> Any:
        if str(industry) not in ("银行", "S48"):
            raise UsageError(
                "回放快照只保存「银行」行业成分；可传 银行 或 S48", code="replay_symbol",
            )
        rows = [dict(row) for row in self._data["industry_members_bank"]]
        if top_n is not None:
            rows = rows[:max(0, int(top_n))]
        from wmshare.client import to_output_frame
        return to_output_frame(rows)

    # ---- screener ----
    def _screen(self, symbol: str, key: str, *, min_ratio: float | None = None) -> bool:
        sym = self._require_symbol(symbol)
        ok = bool(self._data["screener"]["screens"][sym][key])
        if min_ratio is not None and key == "volume_spike":
            # 快照只存布尔判定（拍摄时的默认阈值），自定义阈值无法回溯——
            # 报 replay_unsupported 而不是忽略参数返回一个不同的「真值」。
            raise UsageError(
                f"回放快照只回放默认阈值的 volume_spike 判定，不支持 min_ratio={min_ratio}",
                code="replay_unsupported",
            )
        return ok

    def _backtest_run(self, symbol: str, rule: str = "ma_cross", fast: int = 5,
                      slow: int = 20, buy: float | None = None, sell: float | None = None,
                      begin: str | None = None, end: str | None = None,
                      cash: float = 1_000_000.0, adj: str = "qfq") -> Any:
        """文档块组合走实拍信封罐头（2026-12-12）；其余组合用 120 根截面真算。"""
        cans = self._data.get("backtest_cans") or {}
        rule_l = str(rule or "ma_cross").lower()
        if rule_l == "ma":
            rule_l = "ma_cross"
        can_key: str | None = None
        if str(symbol) == "600519" and adj in ("qfq",):
            if (rule_l == "ma_cross" and int(fast) == 5 and int(slow) == 20
                    and _norm_day(begin) == "2024-01-01" and not end):
                can_key = "ma_fast5_slow20_begin2024-01-01"
            elif (rule_l == "pe" and buy is not None and sell is not None
                    and float(buy) == 20.0 and float(sell) == 40.0
                    and _norm_day(begin) == "2023-11-01"
                    and _norm_day(end) == "2026-11-01"):
                can_key = "pe_buy20_sell40_begin2023-11-01_end2026-11-01"
        if can_key is not None and cans.get(can_key) is not None:
            return dict(cans[can_key])
        if adj not in ("qfq", None) or begin is not None or end is not None:
            raise UsageError(
                "回放快照只有近 120 根不复权日 K，不支持自定义区间/复权；"
                "真实回测请用 Client.from_env()（建议 max_limit=None 取全历史）",
                code="replay_unsupported",
            )
        rule = str(rule or "ma_cross").lower()
        if rule == "ma":
            rule = "ma_cross"
        bars = self._kline_bars(symbol, n=120, adj=None)
        rows = bars.to_dict("records") if hasattr(bars, "to_dict") else bars
        rows.sort(key=lambda r: str(r.get("date") or ""))
        warnings: list[str] = []
        if rule in VALUATION_RULES:
            if rule != "pe":
                raise UsageError("回放快照只保存 pe/3y 估值序列", code="replay_unsupported")
            if buy is None or sell is None:
                raise UsageError(f"rule={rule} 需要 buy/sell 阈值（如 buy=20, sell=40）",
                                 code="params")
            buy, sell = float(buy), float(sell)
            if not (0 < buy < sell):
                raise UsageError(f"估值阈值需 0 < buy < sell，收到 buy={buy}, sell={sell}",
                                 code="params")
            # 快照 series 为 [{date, value}]（2.0 口径）；valuation_by_date 收
            # [[unix 秒, 值]]——按交易所本地零点（+08:00）换回 epoch，与 live 同源
            ep = _dt.date(1970, 1, 1)
            pairs = []
            for row in self._data["valuation"]["series"]:
                try:
                    d = _dt.date.fromisoformat(str(row.get("date"))[:10])
                except ValueError:
                    continue
                pairs.append([(d - ep).days * 86400 - 8 * 3600, row.get("value")])
            values = valuation_by_date(pairs)
            first = min(values)
            rows = [r for r in rows if str(r.get("date") or "")[:10] >= first]
            if not rows:
                raise UsageError("演示行情与估值序列没有重叠区间", code="replay_unsupported")
            signals, missing = valuation_signals(rows, values, buy, sell)
            if missing:
                warnings.append(f"{missing} 根没有 PE 估值（亏损期/未覆盖），当日不出信号")
            label = f"{rule}(buy={buy:g}, sell={sell:g})"
        else:
            signals = ma_cross_signals(rows, fast=int(fast), slow=int(slow))
            label = f"ma_cross(fast={int(fast)}, slow={int(slow)})"
        out = run_backtest(rows, signals, cash=float(cash), rule=label)
        out["symbol"] = symbol
        out["caliber"].update({"replay": True, "adj": None})
        if rule in VALUATION_RULES:
            out["caliber"]["valuation"] = {"metric": rule, "window": "3y"}
        out["warnings"] = warnings + out["warnings"] + [
            f"回放快照：120 根不复权日 K（{_AS_OF}，非实时），仅用于验证调用形态"]
        return out

    def _screen_query(self, where: str, order: str | None = None, desc: bool = True,
                      limit: int = 50, offset: int = 0,
                      fields: list[str] | None = None, idx: str | None = None,
                      normalize_last: bool = True) -> Any:
        """全市场查询只回放实拍过的表达式组合（README 三年股息率示例）。

        罐头 = api_pack_samples 实拍信封（where/order/desc/limit 与文档块一致）；
        其余表达式没有全市场索引列可算——不做假筛选，显式报 replay_unsupported。
        """
        import re

        can = (self._data.get("screener") or {}).get("query_full_market")
        kwargs = (self._data.get("screener") or {}).get("query_full_market_kwargs") or {}
        norm = lambda s: re.sub(r"\s+", "", str(s or ""))  # noqa: E731 —— 表达式比对剥空白
        if (can is not None and kwargs
                and norm(where) == norm(kwargs.get("where"))
                and (order is None or norm(order) == norm(kwargs.get("order")))
                and int(limit) == int(kwargs.get("limit") or 0)):
            import copy

            envelope = copy.deepcopy(can)
            rows = (envelope.get("data") or {}).get("rows")
            if isinstance(rows, list):
                from wmshare.client import to_output_frame
                envelope["data"]["rows"] = to_output_frame([dict(r) for r in rows])
            return envelope
        raise UsageError(
            "回放快照不含全市场索引，screener.query 仅回放实拍过的表达式组合，"
            "需真实凭证（Client.from_env()）；"
            "离线可用 index_breadth_summary / index_top_movers / screen_* 演示接口",
            code="replay_unsupported",
        )

    def _top_movers(self, limit: int = 20, desc: bool = True,
                    idx: str | None = None) -> Any:
        if idx is not None:
            raise UsageError("回放快照只保存默认全市场索引", code="replay_unsupported")
        if int(limit) <= 0 or int(limit) > 10:
            raise UsageError("回放快照涨跌榜最多保存 10 行", code="replay_limit")
        key = "top_movers_up" if desc else "top_movers_down"
        rows = [dict(row) for row in self._data["screener"][key][:int(limit)]]
        from wmshare.client import to_output_frame
        return to_output_frame(rows)

    def _valuation_hist_stats(self, symbol: str, metric: str = "pe",
                              window: str = "3y") -> dict[str, Any]:
        """与 live 同形：统一信封 + ``data.series`` 为 DataFrame（date/value 升序）。"""
        if metric != "pe" or window != "3y":
            raise UsageError("回放快照 valuation 只保存 pe/3y", code="replay_unsupported")
        self._require_symbol(symbol)
        snap = self._data["valuation"]
        data = {k: v for k, v in snap.items() if k != "series"}
        data["series"] = self._df_asc([dict(r) for r in snap.get("series") or []], "date")
        return {"ok": True, "as_of": _AS_OF, "data": data,
                "meta": {"metric": metric, "window": window}}

    def _valuation_daily_basic(self, symbol: str, begin: str = "",
                               end: str = "", fields: str = "") -> dict[str, Any]:
        """回放 600519 罐头（docs/api_pack_samples.json 2026-12-05 真实拍摄转存）。

        行合同与 live 同形：长表 {date, symbol, field, value} 按 (date, field)
        升序；fields 过滤与未知字段拒绝同门面口径；begin/end 闭区间过滤；
        meta.window 保留拍摄时原值作快照出处，count 按过滤后行数如实计。
        """
        self._require_symbol(symbol)
        req, _ = _norm_daily_fields(fields)
        snap = self._data["valuation_daily_basic"]
        rows = [dict(r) for r in snap.get("data") or []
                if r.get("symbol") == symbol
                and (not begin or str(r.get("date") or "") >= begin)
                and (not end or str(r.get("date") or "") <= end)
                and r.get("field") in req]
        rows.sort(key=lambda r: (str(r.get("date") or ""), str(r.get("field") or "")))
        meta = dict(snap.get("meta") or {})
        meta["count"] = len(rows)
        meta["fields"] = req
        meta["requested_unknown"] = []
        from wmshare.client import to_output_frame
        return {"ok": True, "as_of": str(snap.get("as_of") or ""),
                "data": to_output_frame(rows), "meta": meta}

    def _valuation_daily_basic_multi(self, symbols: Any, begin: str = "",
                                     end: str = "", fields: Any = None) -> dict[str, Any]:
        """与 live 同合同；罐头 600519/000001（api_pack_samples 2026-12-05 转存）。

        begin 必传与 live 同契约（params）；meta.per_symbol 按过滤后行数如实计，
        oldest_scanned/truncated 保留拍摄时原值。
        """
        if not isinstance(symbols, (list, tuple)) or not symbols:
            raise UsageError("symbols 只接受非空 list/tuple", code="params")
        if not begin:
            raise UsageError(
                "daily_basic_multi: begin 必传（与 live 同契约——缺省开区间按票 × "
                "全窗口回拉计费）", code="params")
        syms = [str(s) for s in symbols]
        for s in syms:
            self._require_symbol(s)
        req, _ = _norm_daily_fields(fields)
        snap = self._data["valuation_daily_basic_multi"]
        rows = [dict(r) for r in snap.get("data") or []
                if r.get("symbol") in syms
                and (not begin or str(r.get("date") or "") >= begin)
                and (not end or str(r.get("date") or "") <= end)
                and r.get("field") in req]
        rows.sort(key=lambda r: (str(r.get("date") or ""), str(r.get("field") or "")))
        canned_ps = {str(p.get("symbol")): p
                     for p in (snap.get("meta") or {}).get("per_symbol") or []}
        per_symbol = []
        for s in dict.fromkeys(syms):
            cp = canned_ps.get(s) or {}
            per_symbol.append({
                "symbol": s,
                "count": sum(1 for r in rows if r.get("symbol") == s),
                "oldest_scanned": str(cp.get("oldest_scanned") or ""),
                "truncated": bool(cp.get("truncated"))})
        meta = {"db": "alt.valuation_daily", "fields": req,
                "requested_unknown": [], "per_symbol": per_symbol,
                "scan_limit": (snap.get("meta") or {}).get("scan_limit") or 1500,
                "symbols": len(syms)}
        from wmshare.client import to_output_frame
        return {"ok": True, "as_of": str(snap.get("as_of") or ""),
                "data": to_output_frame(rows), "meta": meta}

    def _valuation_daily_basic_coverage(self, symbol: str, begin: str = "",
                                        end: str = "") -> dict[str, Any]:
        """可用范围发现：与门面同构——从 daily_basic 罐头的 meta.window 派生。"""
        self._require_symbol(symbol)
        env = self._valuation_daily_basic(symbol, begin, end, fields=["pe_ttm"])
        meta = env.get("meta") or {}
        win = meta.get("window") or {}
        data = {"as_of": str(env.get("as_of") or "")[:10],
                "oldest_scanned": str(win.get("oldest_scanned") or "")[:10],
                "scan_days": int(win.get("scan_days") or 0),
                "scan_limit": int(win.get("scan_limit") or 0),
                "truncated": bool(win.get("truncated")),
                "pages": int(meta.get("pages") or 1)}
        return {"ok": True, "as_of": str(data.get("as_of") or ""),
                "data": data, "meta": {"symbol": symbol}}

    # ---- generic and batch surfaces ----
    def _notice_poller(self, *, group: str, consumer: str,
                       on_events: Callable[[list[NoticeStreamEvent]], Any] | None = None,
                       **kw: Any) -> ReplayPoller:
        if not str(group).strip() or not str(consumer).strip():
            raise UsageError("group 与 consumer 必填", code="params")
        return ReplayPoller(self._data["notice_event"], on_events)

    def _batch(self, name: str, symbols: list[str], **kwargs: Any) -> BatchResult:
        if name == "kline.snapshot":
            results = {self._require_snapshot_symbol(s): self._kline_snapshot(s)
                       for s in symbols}
        elif name == "bonus.snapshot_yield_ttm":
            results = {self._require_symbol(s): self._dividend_yield(s) for s in symbols}
        else:
            raise _unsupported(name, "批量函数")
        return BatchResult(results=results, requests=max(1, -(-len(results) // 500)))

    def _batch_all(self, name: str, symbols: list[str], /, batch_size: int | None = None,
                   on_batch_error: str = "raise", _raw: bool = False,
                   _units: str = "base", **kwargs: Any) -> BatchResult:
        if on_batch_error != "raise":
            raise UsageError("回放批量只支持 on_batch_error='raise'", code="replay_unsupported")
        return self._batch(name, list(symbols))

    def _batch_iter(self, name: str, symbols: list[str], /, batch_size: int | None = None,
                    on_batch_error: str = "raise", _raw: bool = False,
                    _units: str = "base", **kwargs: Any):
        yield self._batch(name, list(symbols))

    def _call_batch(self, name: str, symbols: list[str], /, on_error: str = "raise",
                    _raw: bool = False, _units: str = "base",
                    **kwargs: Any) -> BatchResult:
        if on_error not in ("raise", "skip"):
            raise UsageError("on_error 只支持 raise 或 skip", code="params")
        return self._batch(name, list(symbols))

    def _call(self, name: str, /, _raw: bool = False,
              _units: str = "base", **kwargs: Any) -> Any:
        symbol = kwargs.get("symbol") or kwargs.get("sym") or ""
        if name == "kline.query_bars":
            return self._kline_bars(symbol, n=kwargs.get("n") or kwargs.get("limit") or 120,
                                    _raw=_raw)
        if name == "kline.snapshot":
            return self._kline_snapshot(symbol)
        if name == "bonus.snapshot_yield_ttm":
            return self._dividend_yield(symbol)
        canned = load_replay_examples_ext()
        if name in canned:
            return copy.deepcopy(canned[name])
        raise _unsupported(name)

    def close(self) -> None:
        return None

    def __enter__(self) -> "ReplayClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def __repr__(self) -> str:
        # 函数内惰性导入：模块加载期 wmshare 尚未完成初始化，不能顶层 import。
        import wmshare
        p = SNAPSHOT_PROVENANCE
        return (
            f"wmshare.replay_client()  # 真实 API 固定快照（as_of={self._doc['as_of']}, "
            f"10 只回放宇宙，非实时行情）；接真实数据请 wmshare.Client.from_env()\n"
            f"  # 快照 SDK {p['snapshot_sdk_version']} / catalog_rev "
            f"{p['snapshot_catalog_rev']}\n"
            f"  # 当前 SDK {wmshare.__version__}（夹具数据冻结，不随发版更新）"
        )


    def _index_ns(self) -> SimpleNamespace:
        """指数域罐头：universe_keys/keys/valuation/trend（冻结快照口径）。

        trend 覆盖与 live 同构的三组键：11 宽基 + 申万一级行业（此处取 6 个代表键，
        live 为全部 31 个）+ 2 个红利键——行业路径必须可离线验证，否则
        ``universe_keys("industry")`` 返空会让「行业无估值历史」被误判为平台缺陷。
        """
        uni = ["index.hs300", "index.csi500", "index.sz50", "index.cybz", "index.star50",
               "index.shzs", "index.szcz", "index.zx100", "index.szzzs", "index.gz2000",
               "index.kc200"]
        ind = ["industry.S11", "industry.S22", "industry.S23", "industry.S24",
               "industry.S27", "industry.S28"]
        div = ["index.csidividend", "index.ssedividend"]
        cur = {
            "index.hs300": {"pe": 13.42, "pb": 1.25, "dv": 0.0231},
            "index.csi500": {"pe": 27.62, "pb": 2.01, "dv": 0.0154},
            "index.sz50": {"pe": 11.42, "pb": 1.11, "dv": 0.0267},
            "index.cybz": {"pe": 27.45, "pb": 4.02, "dv": 0.0127},
            "index.star50": {"pe": 91.5, "pb": 6.05, "dv": 0.0026},
            "index.shzs": {"pe": 15.71, "pb": 1.3, "dv": 0.0198},
            "index.szcz": {"pe": 24.1, "pb": 2.26, "dv": 0.0181},
            "index.zx100": {"pe": 21.3, "pb": 2.43, "dv": 0.0151},
            "index.szzzs": {"pe": 33.9, "pb": 2.27, "dv": 0.0149},
            "index.gz2000": {"pe": 46.8, "pb": 2.14, "dv": 0.0118},
            "index.kc200": {"pe": 128.0, "pb": 3.52, "dv": 0.0056},
            # 申万一级行业（整体法 PE/PB，量级与指数同阶）
            "industry.S11": {"pe": 21.6, "pb": 2.35, "dv": 0.0189},
            "industry.S22": {"pe": 14.8, "pb": 1.42, "dv": 0.0246},
            "industry.S23": {"pe": 18.2, "pb": 1.88, "dv": 0.0205},
            "industry.S24": {"pe": 26.4, "pb": 2.91, "dv": 0.0132},
            "industry.S27": {"pe": 29.8, "pb": 3.14, "dv": 0.0117},
            "industry.S28": {"pe": 16.9, "pb": 1.63, "dv": 0.0221},
            # 红利指数
            "index.csidividend": {"pe": 8.42, "pb": 0.86, "dv": 0.0481},
            "index.ssedividend": {"pe": 8.73, "pb": 0.91, "dv": 0.0462},
        }

        def _trend(key: str, window: str = "5y") -> dict:
            # 确定性合成周频序列：每键目标分位按 seed 铺开 5%~95%（分位演示各不相同；
            # 序列形状仍为正弦波，真实数据以 live 为准）。
            # 2.0 方向契约：与 live 一致按**升序**（旧→新）输出，最新点在末行。
            import math
            base = cur.get(key) or {"pe": 20.0, "pb": 2.0}
            seed = sum(ord(c) for c in key) % 11
            n = 120
            amp = 0.12 + 0.012 * seed
            ph = seed * 0.57

            def _series(scale: str, target_pct: float) -> list[float]:
                waves = [base[scale] *
                         (1.0 - amp * math.sin((i / (n - 1)) * 6.28318 + ph))
                         for i in range(n)]
                sv = sorted(waves)
                target = sv[min(n - 1, int((n - 1) * target_pct))]
                c = target - waves[-1]           # 线性倾斜使终点落在目标分位
                return [w + c * (i / (n - 1)) for i, w in enumerate(waves)]

            tgt_pe = 0.05 + (seed / 10) * 0.90
            tgt_pb = 0.05 + (((seed + 5) % 11) / 10) * 0.90
            pe_s = _series("pe", tgt_pe)
            pb_s = _series("pb", tgt_pb)
            pts: list[list[float | str]] = []
            for i in range(n):  # 行=[date, pe, pb]，升序（旧→新，2.0 标准）
                pts.append([_replay_date(i, n), round(pe_s[i], 4), round(pb_s[i], 4)])
            w = str(window or "5y").lower()
            if w not in ("3y", "5y", "10y"):
                w = "5y"

            def _pct(col: int, cur_v: float | None, window_n: int = 0) -> dict:
                """单列分位：rank0/(n-1)，并列取中点（与 live/前端同口径）。

                ``window_n`` 为窗口内的点数（取最近 window_n 个点；0=全序列）。
                pts 是旧→新，故 ``pts[-window_n:]`` 恰是最近的一段。
                """
                rows = pts[len(pts) - window_n:] if window_n else pts
                vals: list[float] = []
                for p in rows:
                    v = p[col]
                    if isinstance(v, (int, float)) and v > 0:
                        vals.append(float(v))
                n_v = len(vals)
                if n_v < 2 or cur_v is None:
                    return {"p": None, "n": n_v}
                ordered = sorted(vals)
                lo = sum(1 for v in ordered if v < cur_v)
                eq = sum(1 for v in ordered if v == cur_v)
                if eq <= 0:
                    return {"p": None, "n": n_v}
                return {"p": (lo + lo + eq - 1) / 2 / (n_v - 1), "n": n_v}

            # 三档按各自窗口取样本（live 亦如此：n3 < n5 < n10）。此前把三档算成
            # 同一个数，导致「pe_pct 恒取 5y」的 bug 在离线测试里完全不可见。
            # 回放序列只有 120 周（≈2.3 年），3y 窗口取后 60%，5y/10y 均覆盖全序列；
            # 与 live 一致地声明 trunc10=True（不拿短序列冒充 10 年）。
            _WIN_ROWS = {"3y": int(n * 0.6), "5y": n, "10y": n}

            def _bundle(col: int, cur_v: float | None) -> dict:
                b3 = _pct(col, cur_v, _WIN_ROWS["3y"])
                b5 = _pct(col, cur_v, _WIN_ROWS["5y"])
                b10 = _pct(col, cur_v, _WIN_ROWS["10y"])
                # live 序列约 9.98 年，服务端 trunc10=True 时把 p10 置 None（不拿
                # 短窗口冒充长窗口）。回放序列只有 2.3 年，必须同构地置 None。
                return {"p": b5["p"], "p3": b3["p"], "p5": b5["p"], "p10": None,
                        "n3": b3["n"], "n5": b5["n"], "n10": b10["n"], "trunc10": True}

            last_pe, last_pb = float(pts[-1][1]), float(pts[-1][2])  # 最新点=末行
            pe_b = _bundle(1, last_pe)
            pb_b = _bundle(2, last_pb)
            # 与 live 同选择逻辑：按 window 取档；10y 因 trunc10 给 None（不降级）
            _FIELD = {"3y": "p3", "5y": "p5", "10y": "p10"}
            _trunc = w == "10y" and bool(pe_b.get("trunc10"))
            pe_sel = None if _trunc else pe_b.get(_FIELD[w])
            pb_sel = None if _trunc else pb_b.get(_FIELD[w])
            eff_win = None if _trunc else w
            from wmshare.client import to_output_frame
            data = {"key": key, "density": "weekly", "n": n,
                    "points": to_output_frame(
                        [{"date": p[0], "pe": p[1], "pb": p[2]} for p in pts]),
                    "pe_pct": pe_sel,
                    "pb_pct": pb_sel, "pe_pct_window": eff_win,
                    "pe_missing": False, "pb_missing": False, "med": [],
                    "window": w, "win_start": pts[0][0], "win_n": n, "win_trunc": True,
                    "pct": {"pe": pe_b, "pb": pb_b, "pe_med": {}}}
            return {"ok": True, "as_of": _AS_OF, "data": data,
                    "meta": {"pct_source": "server", "dv_has_history": False}}

        def _replay_date(i: int, n: int) -> str:
            """第 i 周（0=最旧）的日期，升序生成；落库时整体反转为新→旧。"""
            from datetime import date, timedelta
            return (date(2024, 6, 7) + timedelta(weeks=i)).isoformat()

        def _valuation(key: str, points: int | None = None):
            c = cur.get(key)
            if not c:
                data = {"current": {"pe": None, "pb": None, "dv": None}, "series": []}
                return {"ok": True, "as_of": _AS_OF, "data": data, "meta": {}}
            series = [{"d": _replay_date(i, 8),
                       "pe": round(c["pe"] * (1 - 0.02 * i / 7), 4),
                       "pb": round(c["pb"] * (1 - 0.02 * i / 7), 4)}
                      for i in range(8)]  # 升序（旧→新，2.0 标准）
            from wmshare.client import to_output_frame
            data = {"current": dict(c), "series": to_output_frame(series)}
            return {"ok": True, "as_of": _AS_OF, "data": data, "meta": {}}

        def _members(key: str, sort_by: str = "mv", top_n: int | None = None):
            rows = [
                {"symbol": "600519", "name": "贵州茅台", "mv": 1.82e12, "pe_ttm": 21.5,
                 "pb": 7.8, "ps_ttm": 15.0, "roe_ttm": 0.31, "close": 1450.0, "percent": 0.038},
                {"symbol": "601939", "name": "建设银行", "mv": 3.12e12, "pe_ttm": 8.8,
                 "pb": 0.85, "ps_ttm": 3.8, "roe_ttm": 0.1, "close": 11.9, "percent": 0.021},
            ]
            return rows[: top_n or len(rows)]

        def _weights(key: str, top_n: int | None = None):
            rows = [
                {"symbol": "600519", "name": "贵州茅台", "weight": 0.038, "mv": 1.82e12,
                 "pe_ttm": 21.5, "roe_ttm": 0.31},
                {"symbol": "601939", "name": "建设银行", "weight": 0.021, "mv": 3.12e12,
                 "pe_ttm": 8.8, "roe_ttm": 0.1},
            ]
            return rows[: top_n or len(rows)]

        return SimpleNamespace(
            keys=lambda: list(uni) + list(ind) + list(div),
            universe_keys=lambda group="broad": list({
                "broad": uni, "industry": ind, "dividend": div,
                "all": list(uni) + list(ind) + list(div),
            }.get(str(group or "broad").lower(), [])),
            members=_members,
            weights=_weights,
            valuation=_valuation,
            trend=_trend,
        )


def replay_client(market: str = "cn") -> ReplayClient:
    """创建离线回放夹具客户端（仅 tests/ 使用）。

    快照来自真实 API 的固定日，包含 10 只回放宇宙与当日全市场 screener；
    4.36.4 起支持 market="hk"/"us"（港美文档块罐头，见 _MARKET_SYMBOLS）。
    与真实 Client 不同处：数据冻结不更新、只覆盖既有测试调用面、未知标的报错。
    """
    return ReplayClient(market=market)
