#!/usr/bin/env python3
"""字段契约只读审计：按规则/数据域汇总违规，输出清欠清单（不挂门禁）。

与 ``validate_field_spec.py`` 共用同一套规则实现；差别是本工具**不判失败**，
只输出统计与清单，并支持 ``--write-allowlist`` 生成存量冻结清单。

用法：
  python3 tools/audit_field_spec.py               # 汇总 + Top 清单
  python3 tools/audit_field_spec.py --list        # 全量逐条
  python3 tools/audit_field_spec.py --write-allowlist  # 冻结当前违规为 allowlist
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

import validate_field_spec as vfs  # noqa: E402

# R7 期次锚点白名单（行字段/信封字段任一命中即视为可自证期次）。
# 锚点三分法（FIELD_CONVENTIONS §2，4.26.0）：数据日锚 / 报告期锚 / 事件日锚
# / 豁免类（静态档案/纯布尔预检，诚实留空登记）。
ANCHOR_FIELDS = {
    "period", "end_date", "report_date", "report_period", "filing_period",
    "trade_date", "as_of", "sas", "year", "query_date", "quote_date", "date",
    # sas 系期次键（segments 家族）：report_sas=报告期 SAS 键、goods_sas=商品维
    # 报告期锚、clean_last/clean_last_q4=清洗口径最新可用期（值形如 "2026:Q3"）——
    # 本质就是期次锚点，2026-12-09 增补（region/snapshot/periods 出 R7 账）
    "report_sas", "goods_sas", "clean_last", "clean_last_q4",
    # 分钟/Tick 面：time=逐笔/桶时间、day=日粒度时间戳（kline.min3s/
    # trades_today/min_bars_coarse 的行级时间锚）；d=点序列日期轴
    # （indices.valuation series[].d 报告期，单字母键与 t/day 同族先例）
    "time", "t", "day", "d",
    # 事件日锚（4.26.0 三分法收编）：事件清单面的行=事件，事件时间坐标即该行
    # 数据的业务锚点——公告（announce_date/ann_date/notice_date/pub_date/
    # publish_date）、申报（file_date）、解禁生效（lift_date）、分红除权/登记/
    # 发放（ex_date/record_date/pay_date）
    "announce_date", "ann_date", "notice_date", "pub_date", "publish_date",
    "file_date", "lift_date", "ex_date", "record_date", "pay_date",
    # 诉讼事件日（equity.query_litigation 行=诉讼事件：起诉受理日/判决日，
    # 事件日锚同族，2026-12-17 实证收编）
    "fi_prosecute_date", "fi_judgment_date",
    # 13F 名单报告期界（intl.holdings13f_roster：latest=最新报告期/
    # oldest=最早报告期，值=真实期末日，名单面的唯一定位坐标）
    "latest", "oldest",
    # 列式窗口数据日（cbond.kline_window 列式 MAP 的 samplingName=逐根 ISO
    # 交易日数组；time/day 分钟面先例同族——列式窗口的行级时间坐标）
    "samplingName",
    # 上游驼峰变体系（cbond 面 2026-12-17 实证：值即真实日期，语义与蛇形
    # 收编键一一对应——公告/会议/股权登记等事件日与档案日；camelCase 为
    # 上游源键原样，跨仓改名另批，先收编语义）
    "asOf", "endDate", "reportDate", "announceDate", "meetingDate",
    "recordDate",
    # 快照行数据日（kline.snapshot 行的 kline_date=所据 K 线交易日，
    # 2026-12-17 实拍全市场快照行实证）
    "kline_date",
    # 财年报告期（intl.query_profit_forecast 行=按财政年度的一致预期汇总，
    # fiscal_year 为行的时间坐标；1f 实拍 00700 全列实证）
    "fiscal_year",
    # 期权合约到期日（option.contracts 行=合约，到期日为合约行时间坐标；
    # list_date/delist_date 是档案生命周期属性、不收编）
    "maturity_date",
}
# R8：信封 as_of 为空即视为「数据截止日不可自证」
SAMPLE_DOC = REPO / "docs" / "api_pack_samples.json"
ANCHOR_BASELINE = REPO / "tools" / "period_anchor_baseline.json"

# 新增静态档案的诚实豁免：档案没有「数据截止日」，不能用调用时刻或生命周期
# 起止日冒充 as_of。新增接口只有在这里写明静态语义理由才免于 R7 欠账；
# 本表不是放任新增无锚接口——每条都必须仍在 collect_anchors(raw) 中命中，
# 日后补上真实锚点后须删掉本条（test_period_anchor_ratchet 守护）。
R7_STATIC_ARCHIVE_EXEMPTIONS = {
    "futures.contracts": (
        "静态生命周期主档：契约标识/上市退市日/交割月是标的自有属性，"
        "无数据截止日语义；不填 as_of，读面按固定 10 年窗口验收"
    ),
    "bank.metric_ids": (
        "纯离线指标目录（10 条函数字面量，零取数、无缓存）：只有 code/cn/units，"
        "不含任何期次或数值，无数据截止日语义；取数面 metrics/series/board 均带 period 锚"
    ),
    "spot.varieties": (
        "现期表品种目录（纯枚举：品种名/代码，随源页增减）：行内无日期/期次语义，"
        "取数面 spot.daily/series 均带 day/date 锚"
    ),
    "holdings.org_types": (
        "主力持仓机构类型枚举（org_type ↔ 中文名映射，纯静态表）："
        "无期次与数值，取数面 holdings.main/main_latest 均带 end_date 锚"
    ),
}


def _iface_fields(cat, e):
    """与门禁同口径解析接口字段（变体后缀剥离 + normalizer/inventory 形状）。"""
    underlying = vfs.UNDERLYING.get((e.get("ns"), e.get("method")))
    lookup = str(underlying).split("[")[0] if underlying else underlying
    try:
        fd = cat.function(lookup) if lookup else {}
    except Exception:
        fd = {}
    return vfs._resolve_fields(cat, e, underlying, fd)


def collect_anchors(*, include_exempt: bool = False) -> list[str]:
    """R7 audit：无任何期次/日期锚点字段的 docs_visible 接口（存量冻结）。

    ``include_exempt=True`` 返回未应用静态档案豁免的原始清单，供豁免台账
    精确对账；默认应用诚实豁免，避免把已登记静态档案误记为逾期欠账。
    """
    cat = vfs.wmshare.load()
    out: list[str] = []
    for e in vfs._visible_functions(cat):
        fields = _iface_fields(cat, e)
        names = {p.split("[")[-1].split(".")[-1] for p, _ in vfs._iter_fields(fields)}
        if not (names & ANCHOR_FIELDS):
            if not include_exempt and e["key"] in R7_STATIC_ARCHIVE_EXEMPTIONS:
                continue
            out.append(e["key"])
    return sorted(out)


def collect_asof() -> list[str]:
    """R8 audit：样本为信封 MAP 且 as_of 为空串的接口（存量冻结）。"""
    if not SAMPLE_DOC.is_file():
        return []
    doc = json.loads(SAMPLE_DOC.read_text(encoding="utf-8"))
    out = []
    for s in doc.get("samples") or []:
        res = s.get("result")
        if isinstance(res, dict) and "as_of" in res and not str(res.get("as_of") or "").strip():
            out.append(str(s.get("key") or ""))
    return sorted(x for x in out if x)


def collect() -> list[tuple[str, str, str, str]]:
    """返回 [(interface_key, rule, field_path, message)]。"""
    out: list[tuple[str, str, str, str]] = []
    cat = vfs.wmshare.load()
    entries = vfs._visible_functions(cat)
    for e in entries:
        key = e["key"]
        underlying = vfs.UNDERLYING.get((e.get("ns"), e.get("method")))
        # 与门禁一致：变体后缀（kline.query_bars[_adj]）先剥离再查目录函数。
        lookup = str(underlying).split("[")[0] if underlying else underlying
        try:
            fd = cat.function(lookup) if lookup else {}
        except Exception:
            fd = {}
        fields = vfs._resolve_fields(cat, e, underlying, fd)
        units = fd.get("units") or {}
        field_units = fd.get("field_units") or {}
        boundary = str(fd.get("boundary") or "") or str(e.get("boundary") or "")
        notes = " ".join(str(x) for x in (fd.get("notes") or e.get("notes") or []))
        text = f"{boundary} {notes} {(e.get('returns') or {}).get('desc') or ''}"
        names = {p.split("[")[-1].split(".")[-1] for p, _ in vfs._iter_fields(fields)}
        if names & vfs.QUOTE_FIELDS and not any(w in text for w in vfs.TIMEPOINT_WORDS):
            out.append((key, "R4", "<interface>", "时点未声明"))
        for path, f in vfs._iter_fields(fields):
            leaf = path.split("[")[-1].split(".")[-1]
            cn = str(f.get("cn") or "").strip()
            ftype = str(f.get("type") or "")
            if not cn:
                out.append((key, "R1", path, "说明为空"))
            if ftype in vfs.NUMERIC and not vfs._has_unit(f, leaf, units, field_units):
                kind = ("money" if vfs._is_money_like(leaf) else
                        "share" if vfs._is_share_like(leaf) else
                        "ratio" if vfs._is_ratio_like(leaf) else "")
                if kind:
                    out.append((key, "R2", path, f"{kind} 缺单位"))
            if ftype == "array":
                items = f.get("items") if isinstance(f.get("items"), dict) else {}
                nested = items.get("fields") or f.get("fields")
                scalar = str(items.get("type") or "") in {
                    "string", "float", "int", "bool", "float64", "int64", "number",
                    "array"}
                if not nested and not scalar and (leaf in vfs.CONTAINER_NAMES or items):
                    out.append((key, "R3", path, "容器缺行字段"))
            if leaf in vfs.BLACKLIST:
                out.append((key, "R5", path, f"禁用裸名 {leaf}"))
            elif leaf in vfs.DEPRECATED_NAMES:
                alias_ok = any(w in cn for w in ("别名", "deprecated", "旧名"))
                if not (leaf == "close" and "收盘" in cn) and not alias_ok:
                    out.append((key, "R5", path, f"旧名 {leaf}"))
            if leaf in vfs.DERIVED:
                if not (names & vfs.ANCHORS) and not any(
                        w in f"{boundary} {notes}" for w in ("分母", "区间", "除以", "公式", "÷")):
                    out.append((key, "R6", path, "派生值缺锚点"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="全量逐条输出")
    ap.add_argument("--review", action="store_true",
                    help="R7/R8 按域分组输出（接口重审底稿；三分法分类见 docs/INTERFACE_REVIEW.md）")
    ap.add_argument("--write-allowlist", action="store_true", help="冻结当前违规为 allowlist")
    ap.add_argument("--write-anchor-baseline", action="store_true",
                    help="冻结 R7/R8 存量清单（period_anchor_baseline.json，只降不增）")
    args = ap.parse_args()

    rows = collect()
    anchors = collect_anchors()
    asof = collect_asof()
    by_rule = Counter(r[1] for r in rows)
    print(f"R7 无期次锚点接口 {len(anchors)}（存量冻结） | R8 信封 as_of 空串 {len(asof)}（存量冻结）")

    if args.review:
        by_dom: dict[str, list[str]] = {}
        for key in anchors:
            by_dom.setdefault(key.split(".")[0], []).append(key)
        print("\nR7 按域分布（锚点三分法重审底稿）：")
        for dom, keys in sorted(by_dom.items(), key=lambda kv: -len(kv[1])):
            print(f"  {dom:12s} {len(keys):3d}  {' '.join(sorted(keys))}")
        print(f"\nR8 明细：{', '.join(sorted(asof))}")
        print("分类口径（FIELD_CONVENTIONS §2）：数据日锚 / 报告期锚 / 事件日锚 / "
              "豁免类（静态档案·纯布尔预检·无截止日语义）——逐条定性见 docs/INTERFACE_REVIEW.md D1")
    by_iface = Counter(r[0] for r in rows)
    print(f"违规合计 {len(rows)} | 按规则 {dict(by_rule)} | 涉及接口 {len(by_iface)}")
    print("\nTop 15 接口：")
    for k, n in by_iface.most_common(15):
        rules = Counter(r[1] for r in rows if r[0] == k)
        print(f"  {k:44s} {n:3d}  {dict(rules)}")

    if args.list:
        print("\n全量清单：")
        for key, rule, path, msg in rows:
            print(f"  {rule} {key}.{path}: {msg}")

    if args.write_anchor_baseline:
        ANCHOR_BASELINE.write_text(
            json.dumps({"r7_missing": anchors, "r8_empty_asof": asof},
                       ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"\n已写入 {ANCHOR_BASELINE.relative_to(REPO)}"
              f"（R7 {len(anchors)} / R8 {len(asof)}）")

    if args.write_allowlist:
        allow = {f"{key}.{path}": f"{rule} {msg}（存量冻结，清理后删除）"
                 for key, rule, path, msg in rows}
        vfs.ALLOWLIST.write_text(json.dumps(allow, ensure_ascii=False, indent=1) + "\n",
                                 encoding="utf-8")
        print(f"\n已写入 {vfs.ALLOWLIST.relative_to(REPO)}（{len(allow)} 条）")

    return 0


if __name__ == "__main__":
    sys.exit(main())
