#!/usr/bin/env python3
"""Validate domain catalog (src/wmshare/_catalog/domains/*.yaml) against schema + generated inventory.

Gates:
  1. domain YAML is valid against _catalog/schema/domain.schema.json
  2. every functions[].name exists in generated/inventory.json (anti-fabrication)
  3. returns.shape_ref=inventory requires the inventory entry to carry returns_shape
  4. metric_groups[].metrics[].code exists in metrics.json
  5. domain id matches filename stem
  6. inventory 反向差集：inventory 里多出来的函数必须在 INTERNAL_HELPERS 或
     DEFERRED_SURFACES 显式登记，且 function_count 与 functions 列表长度一致
     （上游新增面不能静默漏检）

Usage: python3 tools/validate_catalog.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import jsonschema
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wmshare.catalog import catalog_dir  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
DOMAINS = catalog_dir() / "domains"
SCHEMA = json.loads((catalog_dir() / "schema" / "domain.schema.json").read_text(encoding="utf-8"))
INVENTORY = json.loads((catalog_dir() / "generated" / "inventory.json").read_text(encoding="utf-8"))
METRICS = json.loads((catalog_dir() / "generated" / "metrics.json").read_text(encoding="utf-8"))

INV_FUNCS = {f["name"]: f for f in INVENTORY["functions"]}
METRIC_CODES = {m["code"] for m in METRICS["metrics"]}

# 上游 inventory 里的内部 helper 不是可调用目录函数，域 YAML 不收录。
# 显式列出而非「忽略所有差集」：上游新增 helper 必须先在此登记（或补域声明），
# 否则 validate_catalog 报错，避免真实可调用函数被静默漏掉。
INTERNAL_HELPERS = {
    # 2026-12-05 并行批次新上游读面（segments 两源合集）：
    # toplist.seats_by_date/seats_by_symbol 已于 4.26.2 收编进 market.toplist.yaml
    # （席位明细公开面），不再登记为内部 helper。
    # segments.collection 已于 4.34.0 收编进 fund.segments.yaml（两源合集公开面，
    # EC 实测 600519 ≈10.7K/股），迁出本清单。
    # 4.25.0 重叠收缩（COMPATIBILITY §3.5）：segments.products/business SDK 公开面
    # 已移除，script 函数保留（snapshot 产品/业务维内部后端），上游注解标 internal；
    # margin.latest 同批移除（与 margin.query 字段重叠），store_latest 薄壳保留 internal。
    "segments.query_products",
    "segments.query_business",
    # 4.29.0 同款收缩：segments.region/income SDK 公开面移除（境内外聚合随面收缩/
    # 标签快照无期次维度），script 函数保留（snapshot 地区/标签维内部后端），
    # 上游注解标 internal。
    "segments.query_region",
    "segments.query_income",
    # 4.31.0 同款收缩：moneyflow.query_valid SDK 公开面移除（与 moneyflow.bars
    # 返回字段完全相同、无省成本价值），script 函数保留（平台上可能仍有直调），
    # 上游注解随本批标 internal。
    "moneyflow.query_valid",
    "margin.latest",
    "segments.clamp_limit",
    "segments.dim_to_ui_tab",
    "segments.normalize_dim",
    "segments.normalize_source",
    "segments.take_limit",
    "segments.ui_tab_to_dim",
    # 收息榜 memo 物化编排（cron 专用）：写 memo、烧 EC、片/merge 异步纪律由 cron 保证，
    # 不给 SDK 用户直调——故不进 disc.income 公开域，仅登记为内部函数防反向差集误报。
    "income.materialize",
    "income.materialize_merge",
    "income.materialize_slice",
    # 概念板块目录 memo 物化编排（cron 专用，同 income.materialize* 纪律）：
    # 读面只暴露 board.concept_list（只读 memo），编排不进 board 公开域。
    "board.materialize",
    "board.cl_merge",
    "board.cl_slice",
    # 美宏观日期校验：纯字符级判断（DATE()/INT() 遇非法串会抛宿主异常 → HTTP 500），
    # 仅供 fred.points_asc 内部调用，不暴露给 SDK 用户。
    "fred.iso_date",
    # 上游 2026-12-08 pdf_doc 片段寻址配套（inventory 472 批次）：locate 做正文命中
    # 定位、period_from_title 做标题解析报告期，均为 read_text/ensure 内部调用，
    # 非 docs_visible；不进 disc.pdf_doc 公开域，仅登记防反向差集误报。
    "pdf_doc.locate",
    "pdf_doc.period_from_title",
    # 上游 2026-11 新增区间日 K 直调（kline.bars(sym, begin, end)）：与 friendly
    # 组合面 cli.kline.bars 同名，直接进目录会形成「同名双面」（目录直调 vs 组合
    # 门面）歧义——暂以内部函数登记，是否公开待独立评估（含 EC 档位/区间护栏）。
    "kline.bars",
}

# 上游已发布、SDK 尚未收编的公开读面（**不是内部 helper**）：这些函数带
# xs:catalog 注解、可被底层直调，但 SDK 既没有域 yaml 契约（when_to_use/
# boundary/params/returns_shape），也没有成本档位、样本与文档——按「宁缺毋滥」
# 收编需要专批（EC 实测 + 样本 + replay + 结构说明）。
#
# 与 INTERNAL_HELPERS 的区别：后者是「实现细节，不给用户直调」；本清单是
# 「公开面，SDK 主动暂不暴露」。登记在此只为防反向差集静默漏检，不是宣称
# internal；收编进域 yaml 后必须从此处删除（stale 即报错）。
DEFERRED_SURFACES: set[str] = {
    # 2026-12-09 上游新增（upstream_rev 9c08d020→613ceab9，重跑 inventory 时发现）。
    # 两者都有 xs:catalog 注解、是真公开面，但收编需专批（EC 实测 + 样本 +
    # replay + 域 yaml 契约），按「宁缺毋滥」先登记为暂不暴露：
    #   notice.query_major_events  ——已于 4.29.0 收编进 disc.notice 域
    #     （boundary 已写清与 query_by_category 14 类目体系勿混、NOTICE_DATE 事件
    #     日锚、部分老票清洗档时点覆盖有限），不再登记。
    #   pdf_doc.locate_multi       wm_pdf_doc.xs 的多文档定位辅助；先确认它是
    #     「实现细节」还是公开面，再定 internal 还是收编。
    "pdf_doc.locate_multi",
    # 2026-12-11 上游新增（99c45fe3，重跑 inventory 时发现）：Dream 行业指标
    # 历史库读面 sw.metric_catalog/metric_cross/metric_series/metric_series_many
    # （sys/industry/series.xs + 设计/接口文档）。有 xs:catalog 注解、真公开面；
    # 收编需专批（EC 实测 + 样本 + replay + 域 yaml 契约 + units/ranges 台账），
    # 按「宁缺毋滥」先登记为暂不暴露。勿与 sw 域既有 5 面（dividend/efficiency/
    # returns/share/valuation）混同——本批 4 面是指标历史库，不是估值快照。
    "sw.metric_catalog",
    "sw.metric_cross",
    "sw.metric_series",
    "sw.metric_series_many",
    # 2026-12-22：银行指标库四面已收编进 fund.bank 域（bank.metrics/series/
    # board/metric_ids——出口归一：率=小数、额=元、缺数 null、拨备披露值修正）。
    # bank.coverage 仍留待收编：全库扫描式质量看板（单次扫全部 2,000+ 文档），
    # SDK 用户用逐行 status 已能判断缺数，暂不开放（宁缺毋滥）。
    "bank.coverage",
    # 2026-12-19 intl.filing_doc 已随服务端投影同批收编（market.intl 1.10.0）。
    # 2026-12-17：上游新增的 disc.survey 明细两面（survey.detail/detail_events）
    # 已随 4.43.0 收编进 disc.survey 域（域 yaml 契约+样本+replay 同批落），
    # 从待收编清单移除。
    # 2026-12-21 重抽上游 inventory 时发现的存量漂移：intl.fmt_filings 带
    # xs:catalog 注解，是美股申报行整形助手；本次只同步 futures.contracts，
    # 不顺手暴露新公开面，先登记为待收编，后续按专批核字段与回放。
    "intl.fmt_filings",
    # 2026-12-29 上游新增（script 语义化 memo 批 7c4a0240/e5b67256/8eec8efb，
    # 批4 段二重烤 inventory 时发现）：board/limitlist/toplist/margin/option 的
    # *_maps 族格式化面（10 个）。有 xs:catalog 注解、真公开面；收编需专批
    # （EC 实测 + 样本 + replay + 域 yaml 契约），按「宁缺毋滥」先登记为暂不暴露。
    "board.moneyflow_last_maps",
    "board.moneyflow_maps",
    "limitlist.by_date_maps",
    "limitlist.by_symbol_maps",
    "margin.universe_maps",
    "option.bars_maps",
    "option.chain_maps",
    "option.contracts_maps",
    "toplist.by_date_maps",
    "toplist.by_symbol_maps",
    # 2026-12-30 上游新增（重跑 inventory 时发现，upstream_rev 含 kline/moneyflow
    # 锚点窗 *_lines/*_maps 族 12 个）：同 *_maps 家族格式化面，有 xs:catalog 注解、
    # 真公开面；收编需专批（EC 实测 + 样本 + replay + 域 yaml 契约），按
    # 「宁缺毋滥」先登记为暂不暴露。
    "kline.query_at_anchor_adj_lines",
    "kline.query_at_anchor_adj_maps",
    "kline.query_at_anchor_lines",
    "kline.query_at_anchor_maps",
    "kline.query_bars_adj_lines",
    "kline.query_bars_adj_maps",
    "kline.query_bars_lines",
    "kline.query_bars_maps",
    "moneyflow.query_bars_anchor_lines",
    "moneyflow.query_bars_anchor_maps",
    "moneyflow.query_bars_lines",
    "moneyflow.query_bars_maps",
}
# 2026-12-10 limitlist 专批已收编（by_date/by_symbol 进 market.limitlist 域，
# 上游同批补 fmt_maps 规范化；由 DEFERRED 迁出，覆盖期 2020-06-01 起回补后实测）。
# 2026-12-08 分钟/Tick 专批已收编（kline.min3s / min_bars_coarse / trades_today），
# 由 DEFERRED 迁入 market.kline 域。


def reverse_diff(inventory: dict, curated: set[str],
                 helpers: set[str] = INTERNAL_HELPERS,
                 deferred: set[str] = DEFERRED_SURFACES) -> list[str]:
    """Gate 6：inventory 反向差集 + function_count 自洽。纯函数，便于单测。"""
    errors: list[str] = []
    funcs = inventory["functions"]
    if inventory.get("function_count") != len(funcs):
        errors.append(
            f"inventory.function_count={inventory.get('function_count')} "
            f"!= len(functions)={len(funcs)}（生成物不自洽）")
    extra = {f["name"] for f in funcs} - curated
    unexpected = sorted(extra - helpers - deferred)
    stale = sorted(helpers - extra)
    stale_deferred = sorted(deferred - extra)
    if unexpected:
        errors.append(
            f"inventory 有 {len(unexpected)} 个未登记的公开面（上游新增？）："
            f"{unexpected}；请补域 YAML 声明、或登记 INTERNAL_HELPERS / DEFERRED_SURFACES")
    if stale:
        errors.append(
            f"INTERNAL_HELPERS 有 {len(stale)} 个名字已不在反向差集（已被收录或上游删除）："
            f"{stale}；请同步更新白名单")
    if stale_deferred:
        errors.append(
            f"DEFERRED_SURFACES 有 {len(stale_deferred)} 个名字已不在反向差集"
            f"（已收编或上游删除）：{stale_deferred}；请同步更新待收编清单")
    return errors


class _UniqueKeySafeLoader(yaml.SafeLoader):
    """SafeLoader 变体：映射节点出现重复键即抛 ValueError（防 yaml.safe_load 静默覆盖）。"""


def _construct_unique_mapping(
    loader: _UniqueKeySafeLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[Any, Any]:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            line = key_node.start_mark.line + 1
            raise ValueError(f"重复键 {key!r}（第 {line} 行）")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeySafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


def load_yaml_unique(text: str, source: str = "<yaml>") -> Any:
    """解析 YAML 并在出现重复键时抛出带来源标注的 ValueError。"""
    try:
        return yaml.load(text, Loader=_UniqueKeySafeLoader)
    except ValueError as exc:
        raise ValueError(f"{source}: {exc}") from exc


def main() -> int:
    errors: list[str] = []
    curated: set[str] = set()
    files = sorted(DOMAINS.glob("*.yaml"))
    if not files:
        print("no domain files found", file=sys.stderr)
        return 1

    total_fns = raw_fns = computed_fns = 0
    for path in files:
        where = str(path.relative_to(REPO))
        try:
            doc = load_yaml_unique(path.read_text(encoding="utf-8"), where)
        except (ValueError, yaml.YAMLError) as exc:
            errors.append(str(exc))
            continue
        try:
            jsonschema.validate(doc, SCHEMA)
        except jsonschema.ValidationError as e:
            errors.append(f"{where}: schema: {'/'.join(str(p) for p in e.absolute_path)}: {e.message}")
            continue
        if doc["id"] != path.stem:
            errors.append(f"{where}: id {doc['id']!r} != filename stem {path.stem!r}")
        for fn in doc.get("functions") or []:
            total_fns += 1
            kind = fn.get("kind") or doc["kind"]
            if kind == "raw":
                raw_fns += 1
            elif kind == "computed":
                computed_fns += 1
            name = fn["name"]
            curated.add(name)
            inv = INV_FUNCS.get(name)
            if inv is None:
                errors.append(f"{where}: function {name} not in inventory (fabricated or upstream-removed)")
                continue
            ret = fn.get("returns") or {}
            if ret.get("shape_ref") == "inventory" and not inv.get("returns_shape"):
                errors.append(f"{where}: {name} uses shape_ref=inventory but inventory has no returns_shape")
            # curated params must agree with inventory param names (order-insensitive)
            cur = [p["name"] for p in fn.get("params") or []]
            invp = [p["name"] for p in inv.get("params") or []]
            if cur and sorted(cur) != sorted(invp):
                errors.append(f"{where}: {name} params {cur} != inventory {invp}")
        for grp in doc.get("metric_groups") or []:
            for m in grp.get("metrics") or []:
                if m["code"] not in METRIC_CODES:
                    errors.append(f"{where}: metric {m['code']} not in metrics.json")
        print(f"ok   {where}: id={doc['id']} kind={doc['kind']} "
              f"functions={len(doc.get('functions') or [])} "
              f"metric_groups={len(doc.get('metric_groups') or [])}")

    errors.extend(reverse_diff(INVENTORY, curated))
    print(f"\ninventory 反向差集：{len(INV_FUNCS) - len(curated)} 个未收录面"
          f"（内部 helper {len(INTERNAL_HELPERS)} + 待收编公开面 {len(DEFERRED_SURFACES)}），"
          f"function_count={INVENTORY.get('function_count')}")

    if errors:
        print("\nFAIL:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print(f"\ncatalog valid: {len(files)} domains, {total_fns} functions "
          f"(raw={raw_fns}, computed={computed_fns})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
