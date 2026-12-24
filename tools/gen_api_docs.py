#!/usr/bin/env python3
"""Render docs/API.md from the packaged catalog + friendly API registry.

按资产类别分章的核心参考：每章（行情/可转债/指数/期货/宏观/财务/披露/港美/参考）
内按命名空间分节，每个核心接口一个独立小节（说明/输入参数表/输出字段表/示例），
对齐主流数据平台逐接口文档形态；底层函数目录收进文末折叠附录
（索引/内部辅助面不列入，仍可经 cli.call 调用）。
Deterministic; `--check` verifies the on-disk doc matches (drift gate).

Usage:
  python3 tools/gen_api_docs.py          # write docs/API.md
  python3 tools/gen_api_docs.py --check  # exit 1 on drift
"""
from __future__ import annotations

import argparse
import inspect
import json
import math
import re
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _introspect import (  # noqa: E402
    COMPOSITE_EXAMPLE_METHODS,
    COMPOSITE_EXAMPLES,
    COMPOSITE_NOTES,
    EXAMPLE_VALUES,
    FALLBACK_RETURNS,
    METHOD_EXAMPLE_VALUES,
    RETURNS_OVERRIDES,
    SYMBOL_EXAMPLES,
    field_cn,
    is_internal_catalog_name,
    method_doc,
    method_example,
    method_params,
    return_shape_for,
    underlying_fn,
)

from wmshare.api import (  # noqa: E402
    CHAPTER_GROUPS,
    CHAPTERS,
    COMPOSITE_METHODS,
    DOC_META,
    DOC_SPEC,
    FRIENDLY_GROUPS,
    FRIENDLY_INDEX,
    FRIENDLY_NAMESPACES,
)
from wmshare.catalog import catalog_dir, load  # noqa: E402

DOMAINS = catalog_dir() / "domains"
INVENTORY = json.loads((catalog_dir() / "generated" / "inventory.json").read_text(encoding="utf-8"))
INV = {f["name"]: f for f in INVENTORY["functions"]}
CAT = load()
OUT = REPO / "docs" / "API.md"

KIND_CN = {"raw": "原始数据", "computed": "指标", "mixed": "混合"}
CATEGORY_CN = {"market": "市场行情", "fundamentals": "财务基本面",
               "disclosure": "信息披露", "reference": "参考数据"}
CATEGORY_ORDER = ["market", "fundamentals", "disclosure", "reference"]

# 资产类别分章：表体（CHAPTERS）迁至 wmshare.api，与 FRIENDLY_GROUPS /
# CHAPTER_GROUPS 同址单一事实源，gen_llms 目录树段同源消费；此处仅保留
# 渲染专属的指标组挂靠章。
# 指标组挂靠章：该 category 的域（fund.indicators）指标组渲染在章内接口之后
# 4.31.0 章名改「财务数据」——此键必须以章名字符串精确匹配，改名漏改会静默丢指标组
CHAPTER_METRIC_CATEGORIES: dict[str, list[str]] = {"财务数据": ["fundamentals"]}

# 友好层参数说明兜底表（docstring 未写 :param 的高频参数；其余落「—」）
PARAM_DOCS: dict[str, str] = {
    "symbol": "6 位裸码（自动归一前缀/后缀；港股 5 位、美股字母码）",
    "n": "根数",
    "limit": "返回条数上限",
    "begin": "开始日期 YYYY-MM-DD（含端点）",
    "end": "结束日期 YYYY-MM-DD（含端点）",
    "window": "窗口（\"7d\"/\"1m\"/…/\"5y\" 或天数）",
    "keyword": "标题/类型正则（可空）",
    "top_n": "只取前 N 条",
    "sort_by": "排序字段",
    "years": "最近 N 个报告期",
    "idx": "查询索引 cache_key（引擎内部，形如 idx_1_xxx；勿手写，不传=自动解析）",
    "points": "采样点数",
    "mode": "返回模式（\"latest\"=最新一条 / \"series\"=序列；ETF 九视图共用）",
    "kind": "报告类型（all | annual | semi | quarter）",
    "date": "日期 YYYY-MM-DD（也接受 YYYYMMDD 与 date/datetime）",
    "category": "公告类别（如 \"回购\"/\"减持\"）",
    "min_yield": "股息率门槛（小数，0.04=4%）",
    "min_pct": "估值分位门槛（0~1 小数）",
    "fut_symbol": "期货连续合约键（如 \"cn.RB.SHF\"；$FUT_* 需要）",
    "native": "True=保留上游原生单位（默认换算基础单位）",
    "codes": "指标码列表（$ 开头）",
    "skip": "翻页跳过条数",
    "url": "公告 PDF 原文链接（与 file_key 至少给一个）",
    "file_key": "文档键（search 返回行的 file_key 字段）",
    "source_url": "原文链接（与 file_key 至少给一个）",
}

# 按 ns 覆写兜底表：仅 A 股数据的门面，symbol 不得宣传港美（真多市场门面
# kline/notice/intl/stocks/info/indicator 不在表内——indicator 明确支持美股
# 标的与 $FUT_* 期货码；etf 为 A 股场内基金，statements/valuation 为 A 股报表
# 与每日估值）。
PARAM_DOCS_CN_ONLY: dict[str, dict[str, str]] = {
    ns: {"symbol": "6 位 A 股裸码（自动归一前缀/后缀）"}
    for ns in ("margin", "moneyflow", "screener", "dividend", "equity",
               "filings", "forecast", "segments", "estimates", "workout",
               "cbond", "backtest", "index", "macro",
               "etf", "valuation", "statements")
}


def esc(s: object) -> str:
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ")


def gh_slug(title: str) -> str:
    """GitHub 风格标题锚点：小写、去标点（保留连字符/空格/CJK）、空格转连字符。"""
    import re
    return re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")


TYPE_SHORT = {"float64": "float", "int64": "int"}
UNIT_CN = {"percent": "百分数→小数", "yi_yuan": "亿元→元", "lot": "手→股"}
def fmt_guards(fn: dict) -> str:
    """单位换算与守护声明的紧凑渲染（无声明时为 —）。"""
    parts = [f"`{f}`:{UNIT_CN[u]}" for f, u in (fn.get("units") or {}).items()]
    rng = fn.get("ranges") or {}
    if rng:
        parts.append("量级界 " + "、".join(f"`{f}`" for f in rng))
    checks = [f"`{c}`" for c in fn.get("checks") or []]
    if checks:
        parts.append("不变量 " + "、".join(checks))
    return "；".join(parts) if parts else "—"


def fmt_params(fn: dict, inv: dict) -> str:
    params = fn.get("params")
    if not params:
        sig = inv.get("params") or []
        if not sig:
            return "—"
        return " · ".join(f"`{p['name']}:{p.get('type', 'any')}`" for p in sig) + "（签名）"
    parts = []
    for p in params:
        s = f"{p['name']}:{p['type']}"
        if not p.get("required") and "default" not in p:
            s += "?"
        if "default" in p:
            s += f"={json.dumps(p['default'], ensure_ascii=False)}"
        part = f"`{s}`"
        if p.get("desc"):
            part += f" — {esc(p['desc'])}"
        parts.append(part)
    return " · ".join(parts)


def fmt_returns(fn: dict, inv: dict, shape: dict | None = None) -> str:
    ret = fn.get("returns") or {}
    desc = ret.get("desc") or inv.get("returns") or "—"
    if shape is None and ret.get("shape_ref") == "inventory":
        shape = inv.get("returns_shape")
    if shape and shape.get("kind") == "object":
        desc = "MAP · " + (shape.get("cn") or "结果")
    if shape:
        fields = (shape.get("items") or shape).get("fields") or []
        if fields:
            detail = " / ".join(
                f"{f['name']}:{TYPE_SHORT.get(f.get('type', 'any'), f.get('type', 'any'))}"
                + ("?" if f.get("optional") else "")
                + (f"（{field_cn(f)}）" if field_cn(f) else "")
                for f in fields)
            desc += "；字段 " + detail
    return esc(desc)


def doc_hidden(fn: dict) -> bool:
    """脚本专用/内部辅助函数不进公开文档（保留在目录中，cli.call 仍可调）。"""
    if fn.get("status") == "internal":
        return True
    name = fn["name"]
    if is_internal_catalog_name(name):
        return True  # 内部命名空间（INTERNAL_CATALOG_NS，现为空集合）不进公开文档
    short = name.split(".", 1)[-1]
    return short.startswith(("index_where_", "index_field")) or short.endswith("_bin_expr")


def _split_top_args(s: str) -> list[str] | None:
    """按顶层逗号切分参数串；引号/括号不平衡时返回 None。"""
    args: list[str] = []
    depth, cur, quote = 0, "", ""
    for ch in s:
        if quote:
            cur += ch
            if ch == quote:
                quote = ""
            continue
        if ch in "\"'":
            quote = ch
            cur += ch
        elif ch in "([{":
            depth += 1
            cur += ch
        elif ch in ")]}":
            depth -= 1
            cur += ch
        elif ch == "," and depth == 0:
            args.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if depth != 0 or quote:
        return None
    if cur.strip():
        args.append(cur.strip())
    return args


def _py_literal(js: str) -> object | None:
    """目录示例里的 JS 风格字面量 → Python 值；含标识符/调用（如 LatestIndexKey()）时返回 None。"""
    import ast
    import re
    t = js.strip()
    if not t:
        return None
    relaxed = re.sub(r"\btrue\b", "True", re.sub(r"\bfalse\b", "False",
                     re.sub(r"\b(?:nil|null)\b", "None", t)))
    for candidate in (t, relaxed):
        try:
            return ast.literal_eval(candidate)
        except (ValueError, SyntaxError):
            continue
    return None


def sdk_example(fn: dict, inv: dict) -> str:
    """把目录示例机械转写为 cli.call kwargs 形式；参数含非字面量时宁缺毋编（返回空串）。"""
    ex = fn.get("example") or inv.get("example") or ""
    if not ex or "(" not in ex or not ex.endswith(")"):
        return ""
    name, _, argstr = ex[:-1].partition("(")
    if name.strip() != fn["name"]:
        return ""
    args = _split_top_args(argstr)
    if args is None:
        return ""
    sig = fn.get("params") or inv.get("params") or []
    names = [p["name"] for p in sig]
    if len(args) > len(names):
        return ""
    vals = [_py_literal(a) for a in args]
    if not all(v is not None for v in vals):
        return ""
    kw = ", ".join(f"{n}={v!r}" for n, v in zip(names, vals, strict=False))
    return f'cli.call("{fn["name"]}"{", " + kw if kw else ""})'


def ns_title(ns: str) -> str:
    """命名空间标题：取类 docstring 首句（到句号/括号/冒号为止），防编造。"""
    import inspect
    import re as _re
    doc = inspect.getdoc(FRIENDLY_NAMESPACES[ns]) or ""
    head = _re.split(r"[。：（(:]", doc.strip(), maxsplit=1)[0].strip()
    return head or ns


def _short_cn(text: str, method: str) -> str:
    """组合接口短名：docstring 首句截到第一个括号/箭头/冒号/句号为止，防编造。

    组合接口 desc = docstring 首行整句（签名式），cn 若同句则站内标题与
    正文整段重复——cn 截短名，desc 保留完整签名。
    """
    head = re.split(r"[（(→：:。,，]", text or "", maxsplit=1)[0].strip()
    return head or method


def _doc_paragraphs(doc: str) -> list[str]:
    """docstring 正文 → 段落串列表（去首行摘要与 reST 字段区；空行分段、段内并一行）。

    ``- `` 条目行各自成段（条目续行并入该段，79 列硬换行不打碎条目）。
    命名空间节头注记（API.md）与 api_pack 接口 intro 同用此解析——生成器
    单一事实源，两处口径不会漂移。遇到 ``:param`` / ``:returns:`` 等 reST
    字段行进入字段区（字段区续行不属叙述文案，曾泄漏进 intro——
    valuation.daily_basic_multi 的「日文档 ≈2~2.6 万 EC/票）计费」残段）；
    字段区后的首个**空行**即字段区结束、恢复正文收集——字段区之后的收尾段
    （返回口径/成本/注意事项）不再静默丢弃（曾致 board.highlow
    「返回统一信封…」整段在文档页不可见）。``.. note::`` 指令前缀剥离。
    """
    paras: list[str] = []
    buf: list[str] = []
    in_bullet = False  # 上一弹点是否待续行（硬换行的条目内容并入该弹点）
    in_fields = False  # 进入 reST 字段区（:param/:returns/…）
    for ln in doc.strip().splitlines()[1:]:
        t = ln.strip()
        if in_fields:
            if not t:  # 字段区后的首个空行 = 字段区结束，恢复正文
                in_fields = False
            continue
        if not t:
            if buf:
                paras.append(" ".join(buf))
                buf = []
            in_bullet = False
            continue
        if t.startswith(":"):
            if buf:
                paras.append(" ".join(buf))
                buf = []
            in_bullet = False
            in_fields = True
            continue
        if t.startswith("- "):  # 条目行各自成弹点（边界/约定清单）
            if buf:
                paras.append(" ".join(buf))
                buf = []
            paras.append(t[2:])
            in_bullet = True
            continue
        if in_bullet and paras:
            paras[-1] += t  # 条目续行（docstring 79 列硬换行）
            continue
        buf.append(re.sub(r"^\.\. note::\s*", "", t))
    if buf:
        paras.append(" ".join(buf))
    return [re.sub(r"``([^`]+)``", r"`\1`", p) for p in paras]


def ns_notes(ns: str) -> list[str]:
    """命名空间节头注记：类 docstring 正文（去首句标题行与 :param 行）。

    边界/可用性说明写在类 docstring 里即自动流进正文节头——生成器单一事实
    源，正文与附录（域 yaml notes）两处口径同源。docstring 硬换行按段并行。
    """
    return _doc_paragraphs(inspect.getdoc(FRIENDLY_NAMESPACES[ns]) or "")


# ---------------------------------------------------------------- 每接口小节
# 友好层参数名 → 目录合同参数名的别名（目录里多为 sym/stk/code/stock_code，
# 名字对不上会让目录真值永远输给通用兜底——曾致「港股 5 位、美股字母码」
# 一句兜底文案铺满仅 A 股门面的系统性误导）。
_PARAM_ALIASES: dict[str, tuple[str, ...]] = {
    "symbol": ("sym", "stk", "code", "stock_code"),
    # 4.36.0：segments.history 的门面参数叫 dimension，目录 yaml 叫 dim——不登记
    # 别名时 yaml 的 options（business/products/region）与 desc 全丢，api_pack
    # 参数表只剩通用兜底，validate_doc_spec 规则 4 报「源码白名单未被 options
    # 罗列」。凡门面改名目录参数都必须在此登记，否则 options/desc 静默丢失。
    "dimension": ("dim",),
    # 4.36.1：filings.list/latest 的门面参数叫 kind，目录 yaml 叫 type_key——不登记
    # 别名时 `disc.filings.yaml:29` 里**全库唯一的 enum:** 在 api_pack 静默丢失
    # （options 为空、desc 退化到通用兜底），开放平台参数表变成散文枚举。
    "kind": ("type_key",),
}


def _param_desc(ns: str, method: str, p, fn: dict) -> str:
    """参数说明：友好层 docstring :param → 目录同名（含别名）参数 desc → 按 ns 覆写兜底 → 通用兜底表 → —。"""
    if getattr(p, "desc", ""):
        return esc(p.desc)
    names = (p.name,) + _PARAM_ALIASES.get(p.name, ())
    for cp in fn.get("params") or []:
        if cp.get("name") in names and cp.get("desc"):
            return esc(cp["desc"])
    ov = PARAM_DOCS_CN_ONLY.get(ns, {}).get(p.name)
    if ov:
        return ov
    return PARAM_DOCS.get(p.name, "—")


# 单位 token → 中文口径（与 units.yaml CONVERSIONS 词表一致；新增 token 由
# validate_units 在前置门禁拦截，本表只负责渲染）。
UNIT_CN: dict[str, str] = {
    "percent": "百分数→小数",
    "yi_yuan": "亿元→元",
    "lot": "手→股",
}


def _field_unit(fn: dict, name: str) -> str:
    disp = (fn.get("field_units") or {}).get(name)
    if disp:
        return esc(disp)
    tok = (fn.get("units") or {}).get(name)
    return UNIT_CN.get(tok, esc(tok)) if tok else "—"


def _field_range(fn: dict, name: str) -> str:
    rng = (fn.get("ranges") or {}).get(name)
    if not isinstance(rng, (list, tuple)) or len(rng) != 2:
        return "—"
    return f"[{rng[0]:g}, {rng[1]:g}]"


def interface_block(ns: str, method: str, cn: str, underlying: str,
                    merged: dict[str, dict],
                    variants_by_host: dict[tuple[str, str], list[tuple[str, str, str]]] | None = None,
                    group_peers: list[tuple[str, str]] | None = None) -> list[str]:
    """单接口小节：标题 + 一句话说明 + 输入参数表 + 输出 + 示例代码块。

    结构即测试合同（tests/test_docs.py 的解析正则与本函数同步演化）。
    小节顺序（api_info 式）：desc → 适用场景 → 边界 → 输入参数 → 输出字段 →
    示例 → 使用说明 → 同族变体 → 相关接口。成本行待目录合同出现机器可读
    EC 声明字段后再启用（当前仅 docstring 散文，无料源不渲染）。
    """
    cls = FRIENDLY_NAMESPACES[ns]
    params = method_params(cls, method)
    fn_key = underlying_fn(underlying)
    fn = merged.get(fn_key, {}) if fn_key else {}
    inv = INV.get(fn_key, {}) if fn_key else {}
    desc = method_doc(cls, method)[0] or cn
    spec = DOC_SPEC.get((ns, method)) or {}

    out = [f"#### `cli.{ns}.{method}` — {esc(cn)}", "", esc(desc), ""]

    # 场景锚点（2026-12-04 M 批）：问法列表 + 边界一句话，紧跟 desc；
    # 料源与 api_pack 同合同：域 yaml 优先、DOC_SPEC 补位（yaml 已给的键
    # 不覆盖）——消除 API.md 与站点接口页的场景锚覆盖漂移
    wtu = fn.get("when_to_use") or spec.get("when_to_use") or []
    bnd = fn.get("boundary") or spec.get("boundary") or ""
    cov = fn.get("coverage_start") or spec.get("coverage_start") or None
    if wtu:
        out += ["**适用场景**", ""]
        out += [f"- {esc(str(w))}" for w in wtu]
        out += [""]
    if bnd:
        out += [f"**边界**：{esc(str(bnd))}", ""]
    if isinstance(cov, dict) and "date" in cov:
        # 覆盖起点（4.27.0）：结构化字段，回答「我这个日期查得到吗」。
        # 此前散落 boundary/notes 散文里，AI 与人都要靠读中文猜。
        # 单行输出：llms-full 有 755K 硬预算，不为这个字段另起三行。
        day = cov.get("date")
        label = "源头无稳定起点" if day is None else esc(str(day))
        note = str(cov.get("note") or "").strip()
        out += [f"**覆盖起点**：{label}" + (f"（{esc(note)}）" if note else "")]

    # 输入参数表
    if params:
        out += ["**输入参数**", "",
                "| 参数 | 类型 | 必填 | 默认 | 说明 |", "|---|---|---|---|---|"]
        for p in params:
            req = "是" if p.required else "否"
            dflt = f"`{p.default}`" if p.default is not None else "—"
            out.append(f"| `{p.name}` | {p.json_type} | {req} | {dflt} "
                       f"| {_param_desc(ns, method, p, fn)}"
                       f"{_param_options_md(fn, p.name)} |")
        out.append("")
    else:
        out += ["**输入参数**：无。", ""]

    # 输出：shape 字段表优先，退化为说明行
    shape = return_shape_for(CAT, ns, method, underlying) if fn_key else None
    if fn_key:
        ret = fmt_returns(fn, inv, shape=shape)
        ret = RETURNS_OVERRIDES.get((ns, method), ret)
    else:
        ret = FALLBACK_RETURNS.get((ns, method), "—")
    fields = []
    if shape:
        fields = (shape.get("items") or shape).get("fields") or []
    if not fields:
        # 4.26.0 组合面/离线面回落：DOC_SPEC returns_shape 料源（与 api_pack
        # entry["returns"]["fields"] 同源），防「输出：—」空合同页。
        fields = (DOC_SPEC.get((ns, method)) or {}).get("returns_shape") or []
    if fields and (ns, method) not in RETURNS_OVERRIDES:
        guarded = bool(fn.get("units") or fn.get("ranges")
                       or fn.get("field_units"))
        if guarded:
            out += ["**输出字段**", "",
                    "| 字段 | 类型 | 单位/换算 | 守护范围 | 说明 |",
                    "|---|---|---|---|---|"]
        else:
            out += ["**输出字段**", "",
                    "| 字段 | 类型 | 说明 |", "|---|---|---|"]
        def _md_rows(f: dict, depth: int = 0) -> list[str]:
            """单字段 → 表格行；数组字段的嵌套行字段以 `name[].child` 追加（缩进 ↳）。"""
            rows = []
            t = TYPE_SHORT.get(f.get("type", "any"), f.get("type", "any"))
            if f.get("optional"):
                t += "?"
            label = ("↳ " * depth) + f"`{f['name']}`" if depth else f"`{f['name']}`"
            if guarded:
                rows.append(f"| {label} | {t} | {_field_unit(fn, f['name'])} "
                            f"| {_field_range(fn, f['name'])} "
                            f"| {esc(field_cn(f)) or '—'} |")
            else:
                rows.append(f"| {label} | {t} | {esc(field_cn(f)) or '—'} |")
            if depth < 1:
                # API.md 只展开一层行字段；对象二级字段由 fields.json/api_pack
                # 机器合同承载，避免 llms-full 直读面的字段表膨胀破预算。
                for c in _child_fields(f):
                    rows.extend(_md_rows(c, depth + 1))
            return rows

        for f in fields:
            out.extend(_md_rows(f))
        out.append("")
    else:
        out += [f"**输出**：{ret}", ""]

    ex = method_example(ns, method, params)
    out += ["**示例**", "", "```python", ex, "```", ""]
    # 使用说明（坑位/口径注记，与 api_pack notes 同源；组合接口无目录函数不渲染）
    notes = fn.get("notes") or []
    if notes:
        out += ["**使用说明**", ""]
        out += [f"- {esc(str(n))}" for n in notes]
        out += [""]
    # 同族变体（DOC_META page= 宿主聚合，与站点接口页 variants 表同源）
    _variants = (variants_by_host or {}).get((ns, method)) or []
    if _variants:
        items = " · ".join(f"`cli.{vns}.{vm}`（{esc(vn)}）" for vns, vm, vn in _variants)
        out += [f"**同族变体**：{items}", ""]
    # 相关接口（DOC_SPEC related 手写优先；缺省同类目同 ns 优先兜底 3 条；
    # 变体宿主页排除自己的变体——它们已在「同族变体」行列出）
    rel = list(spec.get("related") or [])
    if not rel and group_peers:
        _variant_keys = {(v[0], v[1]) for v in _variants}
        peers = [k for k in group_peers
                 if k != (ns, method) and k not in _variant_keys]
        peers.sort(key=lambda k: k[0] != ns)  # 稳定排序：同命名空间优先
        rel = [f"{a}.{b}" for a, b in peers[:3]]
    if rel:
        items = " · ".join(f"`cli.{r}`" for r in rel)
        out += [f"**相关接口**：{items}", ""]
    return out


def docstring_body(cls: type, method: str) -> list[str]:
    """方法 docstring 的正文段落：去首行摘要与 :param，按空行分段、段内并成一行。

    docstring 的硬换行只受 79 列约束，直接逐行输出会把一句话切成几个段落。
    """
    doc = inspect.getdoc(getattr(cls, method)) or ""
    paras: list[str] = []
    buf: list[str] = []
    for ln in doc.strip().splitlines()[1:]:
        t = ln.strip()
        if not t or t.startswith(":param"):
            if buf:
                paras.append(" ".join(buf))
                buf = []
            continue
        buf.append(t)
    if buf:
        paras.append(" ".join(buf))
    # docstring 里常用 reST 的双反引号标行内代码，Markdown 用单反引号
    return [re.sub(r"``([^`]+)``", r"`\1`", p) for p in paras]


def composite_section(ns: str, methods: list[str] | None = None,
                      with_examples: bool = True) -> list[str]:
    """组合接口小节：跨目录函数的研究级封装（不回溯单一底层函数）。

    刻意用表 + 示例，而不是 ``#### `cli.ns.method` `` 小节——后者是
    「核心接口 ↔ 底层目录函数」一一映射的文档形态，被 tests/test_docs.py
    按 FRIENDLY_INDEX 逐条校验；组合接口没有对应的底层目录函数。
    ``methods`` 缺省渲染该 ns 全部组合接口；目录树分节时传该类目子集；
    ``with_examples=False`` 抑制示例（同一 ns 的示例只在其首个出现的类目渲染）。
    """
    all_methods = sorted(COMPOSITE_METHODS.get(ns, ()))
    methods = all_methods if methods is None else [m for m in all_methods if m in methods]
    if not methods:
        return []
    cls = FRIENDLY_NAMESPACES[ns]
    out = ["#### 组合接口（研究级封装）", "",
           "以下方法同样是 `cli.<命名空间>.<方法>()` 门面，**可直接调用**；区别只在于底层"
           "不是单一目录函数，而是跨多个接口 + 本地计算串成一条链路。**取数仍走客户端**"
           "（请求次数与 EC 照常计，EC 按请求行数），本地只负责规则与汇总。", ""]
    note = COMPOSITE_NOTES.get(ns)
    if note:
        out += [note, ""]
    out += ["| 方法 | 签名 | 输出 |", "|---|---|---|"]
    for method in methods:
        params = method_params(cls, method)
        sig = ", ".join(f"{p.name}={p.default}" if p.default else p.name for p in params)
        ret = FALLBACK_RETURNS.get((ns, method), "—")
        out.append(f"| `cli.{ns}.{method}` | `{method}({esc(sig)})` | {esc(ret)} |")
    out.append("")
    for method in methods:
        summary, _ = method_doc(cls, method)
        out += [f"**`cli.{ns}.{method}`** — {esc(summary)}", ""]
        # parse_docstring 会把多行正文用「、」串起来（那是给一句话摘要用的），
        # 组合接口的正文是多段说明，这里直接按原文分行渲染。
        for line in docstring_body(cls, method):
            out += [esc(line) if not line.startswith("``") else line, ""]
        # 4.36.1：场景锚点与边界（DOC_SPEC 料源）——此前只在 api_pack 里落，
        # API.md 的组合小节完全不渲染，24 个组合面的 when_to_use/boundary 在
        # HTML 文档里静默丢失（核心接口 237 处 vs 组合面 0 处）。料源同一份，
        # 这里不编造、只补渲染。
        spec = DOC_SPEC.get((ns, method)) or {}
        wtu = spec.get("when_to_use") or []
        if wtu:
            out += ["**适用场景**", ""]
            out += [f"- {esc(q)}" for q in wtu]
            out.append("")
        if spec.get("boundary"):
            out += ["**边界**：" + esc(str(spec["boundary"])), ""]
        params = method_params(cls, method)
        if params:
            out += ["| 参数 | 类型 | 必填 | 默认 | 说明 |", "|---|---|---|---|---|"]
            for p in params:
                dflt = f"`{p.default}`" if p.default is not None else "—"
                # 组合接口同样不许参数说明落 `—`（PARAM_DOCS 兜底与核心接口一致）
                desc = esc(p.desc) or PARAM_DOCS.get(p.name, "—")
                out.append(f"| `{p.name}` | {p.json_type} | "
                           f"{'是' if p.required else '否'} | {dflt} | {desc} |")
            out.append("")
    examples = (COMPOSITE_EXAMPLES.get(ns) or []) if with_examples else []
    if examples:
        out += ["**示例**", "", "```python"]
        out += examples
        out += ["```", ""]
    return out


def futures_section() -> list[str]:
    """期货章：cli.futures 门面（store 直读）+ $FUT_* 指标码专题。"""
    rows = [m for m in CAT.metrics["metrics"] if m["code"].startswith("$FUT")]
    out = [
        "**2.0 新面** `cli.futures`：连续合约 read 面（store 直读 `futures.query_bars`；"
        "须 cn 客户端；量=手、金额=万元为期货原生口径）。日频只含交易日，最新一根随"
        "上游日更；周/月线为上游周期 bar（成交量为周期合计），SDK 不做二次聚合；"
        "外盘仅日线：",
        "",
        "```python",
        'cli.futures.snapshot("RB.SHF")                 # 最新日频 11 字段 + date',
        'cli.futures.get("global.CL", "close")          # 外盘 WTI 收盘价',
        'cli.futures.bars("AL.SHF", n=6, freq="m")      # 月K（date=每月 1 日）',
        "```",
        "",
        "指标码层（FUT 前缀码）适合自建 eval 序列；**标量求值继承 A 股锚点的报告期"
        "上下文，会锚到锚点股最新财报期末而不是今天**——取当前值请用上面的门面：",
        "",
        "```python",
        'cli.indicator.get("600519", "$FUT_CLOSE")                          # 缺省合约 cn.SR.ZCE',
        'cli.indicator.get("600519", "$FUT_CLOSE", fut_symbol="cn.RB.SHF")  # 上期所螺纹钢主力',
        "```",
        "",
        "| 指标代码 | 中文 | 市场 |", "|---|---|---|",
    ]
    for m in rows:
        out.append(f"| `{m['code']}` | {esc(m.get('cn', ''))} | "
                   f"{'/'.join(m.get('markets') or []) or '—'} |")
    out += ["", "量纲：价=报价单位（元/吨等随品种）、volume/oi=手、amount=万元（原生口径）。", ""]
    return out


def etf_note() -> list[str]:
    """行情与快照类目尾注：场内 ETF（日 K 与个股同构；分钟线走 min1/min_bars）。"""
    return [
        "**场内 ETF 说明**：ETF 日 K 与个股同构：`cli.kline.bars(\"510300\", n=30)`；"
        "`cli.kline.is_etf(...)` 判别场内基金。ETF 分钟线与股票同一 seal 链路："
        "`cli.kline.min1(\"510300\")`（盘中当日，含采样 OHLC）与 "
        "`cli.kline.min_bars(\"510300\", day)`（历史，最近 5 日回补 OHLC/缺口；从上线日起累积）。"
        "`live`/`bars_live` 仍拦截（ETF 日 K warm 未做）。",
        "",
    ]


def metric_groups_lines(doc: dict) -> list[str]:
    curated = sum(len(g.get("metrics") or []) for g in doc.get("metric_groups") or [])
    lines: list[str] = [
        f"> 指标码全量 {CAT.stats()['metric_catalog_total']} 个：按数据类型分章的全量导航见"
        f" [INDICATORS.md](INDICATORS.md)（生成物）；本节为精选 {curated} 码。",
        "",
    ]
    for g in doc.get("metric_groups") or []:
        lines.append(f"#### 指标组 {g['cn']}（{g['id']}）")
        lines.append(f"{esc(g['caliber'])}" + (f"（单位 {esc(g['unit'])}）" if g.get("unit") else ""))
        lines.append("")
        lines += ["| 指标代码 | 中文名 | 量级守护 |", "|---|---|---|"]
        for m in g.get("metrics") or []:
            guard = ""
            if m.get("unit") or m.get("range"):
                unit = UNIT_CN.get(m.get("unit", ""), "")
                rng = f"范围 {m['range'][0]}…{m['range'][1]}" if m.get("range") else ""
                guard = " · ".join(x for x in (unit, rng) if x)
            lines.append(f"| `{m['code']}` | {esc(m.get('cn', ''))} | {guard} |")
        lines.append("")
    return lines


def render_domain(doc: dict) -> list[str]:
    """附录域节：域合同（描述/单位/notes）+ 底层函数表（不含指标组，其在文档主体）。

    整域内部（函数命名空间落在 ``INTERNAL_CATALOG_NS``）时连域级 notes 一起
    略去：notes 常写「domain 取值 fin.xxx」这类内部参数契约，函数表已隐藏，
    留着 notes 只会让读者记住用不上的参数名（当前集合为空，rptdom 已公开）。
    """
    kind = doc["kind"]
    internal_domain = any(is_internal_catalog_name(f.get("name", ""))
                          for f in doc.get("functions") or [])
    lines = [
        f"#### {doc['cn']}（`{doc['id']}`）",
        "",
        f"**性质**：{KIND_CN.get(kind, kind)} · **版本**：{doc['version']}  ",
        f"{esc(doc['description']).strip()}",
    ]
    if doc.get("data_origin"):
        lines.append(f"数据来源：{'、'.join(doc['data_origin'])}。")
    if doc.get("units"):
        lines.append("单位口径：" + "；".join(f"{k}={esc(v)}" for k, v in doc["units"].items()) + "。")
    if not internal_domain:
        for n in doc.get("notes") or []:
            lines.append(f"- {esc(n)}")
    lines.append("")

    fns = [f for f in (doc.get("functions") or []) if not doc_hidden(f)]
    if fns:
        lines += ["| 函数 | 中文 | 性质 | 层 | 参数 | 返回 | 单位与守护 |",
                  "|---|---|---|---|---|---|---|"]
        for fn in fns:
            inv = INV.get(fn["name"], {})
            k = fn.get("kind") or kind
            ex = sdk_example(fn, inv)
            shape = None
            # 附录只对规范化函数与显式 shape_ref 展开字段，避免无关大 shape 膨胀。
            if fn.get("normalize_with") or (fn.get("returns") or {}).get("shape_ref") == "inventory":
                try:
                    shape = CAT.function(fn["name"]).get("returns_shape")
                except Exception:
                    shape = None
            status = f" ({fn['status']})" if fn.get("status") and fn["status"] != "stable" else ""
            lines.append(
                f"| `{fn['name']}` | {esc(fn['cn'])} | {KIND_CN.get(k, k)} | {fn['layer']}{status} | "
                f"{fmt_params(fn, inv)} | {fmt_returns(fn, inv, shape=shape)} | {fmt_guards(fn)} |"
                + (f" 例：`{esc(ex)}`" if ex else ""))
        lines.append("")
        hidden_n = len(doc.get("functions") or []) - len(fns)
        if hidden_n:
            lines.append(f"> 另有 {hidden_n} 个索引/内部辅助函数未列入本文档，仍可经 `cli.call(...)` 调用。")
            lines.append("")
    return lines


def client_batch_section(total_fn: int) -> list[str]:
    """Client 批量方法章：签名随源码实时取，天然不漂移。"""
    import inspect

    import wmshare
    from wmshare.client import Client

    # 全市场代码池随包增长：批量请求数动态派生，杜绝「5,691 家 / 12 次」硬编码漂移。
    n_cn = wmshare.load().stats()["symbols"]["cn"]
    batches = math.ceil(n_cn / 500)

    def sig(name: str) -> str:
        src = inspect.signature(getattr(Client, name))
        parts = []
        for p in list(src.parameters.values())[1:]:  # 跳过 self
            ann = p.annotation if p.annotation is not inspect.Parameter.empty else "any"
            ann = getattr(ann, "__name__", str(ann).replace("typing.", ""))
            piece = f"{p.name}: {ann}"
            if p.default is not inspect.Parameter.empty:
                piece += f" = {p.default!r}"
            parts.append(piece)
        return ", ".join(parts)

    rows = [
        ("`cli.call(name, sym, …)`", "单标的按目录合同调用；symbol 传 list 自动转批量"),
        ("`cli.call_batch(name, symbols, on_error='raise')`",
         "单批（≤500）：一次 HTTP 返回 {symbol: 结果}；on_error 为**票级**，勿做容错"),
        ("`cli.batch_iter(name, symbols, batch_size=500, on_batch_error='raise')`",
         "逐批流式：⌈N/batch_size⌉ 次请求，逐批 yield BatchResult（可进度/中断/落盘）"),
        ("`cli.batch_all(name, symbols, batch_size=500, on_batch_error='raise')`",
         "一站式分批聚合：原生批量路由 1 次，其余 ⌈N/batch_size⌉；to_df() 出带 symbol 列的长表"),
    ]
    out = [
        "## Client 方法（批量取数）",
        "",
        "服务端按**请求次数**限流（免费版 / 基础版 / 专业版档位不同，实时配额与限速以"
        " https://open.winmale.com/benefits 与 https://open.winmale.com/docs?key=rate-limits 为准）：逐票取全市场"
        f"（A 股 {n_cn:,} 家）必撞 429；原生批量路由（`kline.snapshot`）1 次，"
        f"其余接口按 ⌈N/batch_size⌉（A 股 {batches} 次）。",
        "",
        "| 方法 | 说明 |",
        "|---|---|",
    ]
    out += [f"| {m} | {d} |" for m, d in rows]
    out += [
        "",
        "**三原则**：① 批次只能同一市场（跨市场混批 SDK 直接报错）；② 容错用批级"
        '`on_batch_error="skip"`（跳过失败批继续），**不要**用 `call_batch(on_error="skip")`'
        "——它是票级逐票请求，会放大请求数正好制造 429；③ 单批撞 `CALC_LIMIT_EXCEEDED`"
        "（算力超限）减小 `batch_size`，遇 429 停止并按消息里的 `codes[done:]` 续跑。",
        "",
        f"**指标码不是批量 `name`**：`name` 必须是目录函数名（{total_fn} 个，如 `kline.snapshot`），"
        "传 `indicator.get` 会报 CatalogError。一票多码用 `cli.indicator.metrics(sym, codes)`；"
        "多票指标截面用 `cli.screener.query(where=..., fields=codes)`（服务端索引一次查完，"
        "EC 不随标的数放大），少量多票也可用 `IndicatorAdapter.many(symbols, codes)`；勿逐票循环。",
        "",
        "```python",
        f'codes = [r["symbol"] for r in cli.stocks.list()]      # 全市场代码池（A 股 {n_cn:,} 家）',
        f'res = cli.batch_all("kline.snapshot", codes)          # 原生批量路由 1 次，不是 {n_cn} 次',
        f"print(len(res.results), res.requests)                  # {n_cn} 1",
        "",
        'df = cli.batch_all("kline.snapshot", ["600519", "000001"]).to_df()   # 需 pandas',
        "```",
        "",
        "长任务用 `for part in cli.batch_iter(name, codes): …` 逐批落盘；429 时异常消息"
        "自带 `codes[done:]` 续跑位置。各方法完整签名（随源码生成）：",
        "",
    ]
    out += [f"- `{name}({sig(name)})`" for name in
            ("call", "call_batch", "batch_iter", "batch_all")]
    out += ["", "长任务也可用 `cli.notice_poller(...)` 订阅公告变更（见 GUIDE 第 8 章）。", ""]
    return out


def overview_table(docs: list[dict]) -> list[str]:
    """能力总览：数据域｜核心能力（L0 中文名）｜单位口径——全部取自目录，防编造。"""
    out = ["| 数据域 | 核心能力 | 单位口径 |", "|---|---|---|"]
    for d in sorted(docs, key=lambda x: (CATEGORY_ORDER.index(x["category"]), x["id"])):
        l0 = [f["cn"] for f in (d.get("functions") or []) if f.get("layer") == "L0"]
        if l0:
            capability = "、".join(l0[:5]) + ("…" if len(l0) > 5 else "")
        elif d.get("metric_groups"):
            capability = "指标组：" + "、".join(g["cn"] for g in d["metric_groups"][:5]) + "…"
        else:
            # 4.36.1：0 个 L0 函数且无指标组的域（如 market.fund=ETF 九视图全在组合面）
            # 此前一律落写死的「公司档案：名称/行业/组织类型/上市日期」——那是为
            # 静态档案域设计的兜底，套到 ETF 域上就是张冠李戴（与域自身
            # description「产品档案、净值、份额…九视图」直接矛盾）。改用域
            # description 首句，仍属目录真值、不编造。
            first = str(d.get("description") or "").strip().split("。")[0]
            capability = (first[:60] + "…") if len(first) > 60 else (first or "—")
        units = "；".join(f"{k}={v}" for k, v in (d.get("units") or {}).items()) or "—"
        out.append(f"| `{d['id']}`（{d['cn']}） | {esc(capability)} | {esc(units)} |")
    out.append("")
    return out


def build() -> str:
    docs = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(DOMAINS.glob("*.yaml"))]
    total_fn = sum(len(d.get("functions") or []) for d in docs)
    # 附录只收录 doc_hidden 过滤后的可见面（与 render_domain 同口径）；
    # 头部/附录若声称「全量见附录」而实渲染的是过滤集，即口径自相矛盾。
    visible_fn = sum(1 for d in docs for fn in (d.get("functions") or [])
                     if not doc_hidden(fn))
    total_groups = sum(len(d.get("metric_groups") or []) for d in docs)
    metric_count = json.loads(
        (catalog_dir() / "generated" / "metrics.json").read_text(encoding="utf-8"))["count"]
    by_cat = {cat: sorted((x for x in docs if x["category"] == cat), key=lambda x: x["id"])
              for cat in CATEGORY_ORDER}
    merged = {fn["name"]: fn for d in docs for fn in (d.get("functions") or [])}

    # 同族变体反查表：DOC_META page=宿主 → 宿主 (ns, method) → [(变体ns, method, 名)]，
    # 与 api_pack 的 variants 聚合同源（build_api_pack 变体归组段同语义）
    variants_by_host: dict[tuple[str, str], list[tuple[str, str, str]]] = {}
    for (v_ns, v_m), meta in DOC_META.items():
        host = meta.get("page")
        if not host:
            continue
        h_ns, h_m = host.split(".", 1)
        variants_by_host.setdefault((h_ns, h_m), []).append(
            (v_ns, v_m, str(meta.get("variant") or v_m)))
    # 相关接口的同类目 peers（核心按 FRIENDLY_INDEX 序、组合按字典序追加 = 渲染序）
    group_peers: dict[str, list[tuple[str, str]]] = {}
    for _, ns_, m_, _, _ in FRIENDLY_INDEX:
        group_peers.setdefault(FRIENDLY_GROUPS[(ns_, m_)], []).append((ns_, m_))
    for ns_, ms in COMPOSITE_METHODS.items():
        for m_ in sorted(ms):
            group_peers.setdefault(FRIENDLY_GROUPS[(ns_, m_)], []).append((ns_, m_))

    # 分章完备性：FRIENDLY_INDEX 每个 ns 恰好归入一章，防漂移漏收；
    # 纯组合命名空间（无核心接口，如 backtest）允许只挂在组合小节。
    chapter_ns = [ns for _, nss in CHAPTERS for ns in nss]
    index_ns = {ns for _, ns, _, _, _ in FRIENDLY_INDEX}
    composite_ns = {ns for ns, methods in COMPOSITE_METHODS.items() if methods}
    assert len(chapter_ns) == len(set(chapter_ns)), "CHAPTERS 命名空间重复"
    assert index_ns <= set(chapter_ns), f"未归章命名空间：{sorted(index_ns - set(chapter_ns))}"
    assert set(chapter_ns) - index_ns <= composite_ns, \
        f"章节含无核心接口的命名空间：{sorted(set(chapter_ns) - index_ns - composite_ns)}"
    by_chapter: dict[str, list[tuple]] = {title: [] for title, _ in CHAPTERS}
    ns_chapter = {ns: title for title, nss in CHAPTERS for ns in nss}
    for r in FRIENDLY_INDEX:
        by_chapter[ns_chapter[r[1]]].append(r)

    out = [
        "# API 参考",
        "",
        "<!-- GENERATED by tools/gen_api_docs.py — do not hand-edit -->",
        "",
        f"共 **{len(docs)}** 个数据域 · **{len(FRIENDLY_INDEX)}** 个核心接口 · "
        f"**{total_groups}** 个指标组（指标目录全量 {metric_count} 个指标代码）；"
        f"底层函数全量 {total_fn} 个，文末折叠附录收录 {visible_fn} 个"
        "（其余为索引/内部辅助面，仍可经 `cli.call` 调用）。核心接口按资产类别分章、"
        "章内按业务类目分组（接口级唯一归属，同命名空间可跨类目），"
        "每接口一节（输入参数 / 输出字段 / 示例）。",
        "",
        "## 能力总览",
        "",
        "- **额度**：免费版 / 基础版 / 专业版三档，价格、周 EC 补给、日硬顶、调用限速与单次上限以"
        "开放平台会员权益页（https://open.winmale.com/benefits）与公开价格接口"
        "（https://api.winmale.com/v1/public/pricing）实时快照为准。",
        "- **凭证即用**：在开放平台获取 client_id/api-key，"
        "构造参数 / `WMSHARE_*` 环境变量 / `~/.wmshare/credentials.env` 任一配置即可调用核心接口。",
        "- **认证与限流**：401/403 抛 `AuthError`，429 抛 `LimitError(code=\"rate_limited\")`；"
        "错误消息即完整指引——附有申请自己的 AppID 的步骤与配置方法。",
        "- **目录随包、离线可查**：全部函数与指标代码随 wheel 分发；命名空间带类型签名"
        "（`py.typed`），IDE 直接补全。",
        "- **单位统一 + 数据守护**：返回值统一基础单位（比率/涨跌幅=小数、金额/市值=元、"
        "A 股成交量=股）；每次返回前按目录声明做量级守护与关系不变量校验，违例抛 "
        "`DataError` 而非交给你错误量级的数据。取原始口径：`_raw=True`（上游原始行）、"
        "`_units=\"native\"`（保留上游原单位）、`Client(validate=False)`（关校验留换算）。",
        "- **字段表口径**：输出字段说明中的量/市值一律按 SDK 换算后口径（量=股、市值=元）；"
        "上游原生口径只在 `_units=\"native\"` / `_raw=True` 下可见。"
        "逐函数声明见函数合同的「单位与守护声明」列，机器可读版见 "
        "[fields.json](fields.json)（字段/类型/单位/守护范围）与 "
        "[openapi.json](openapi.json) 的 `x-wmshare-guards`。",
        "- **指标码中文名**：指标清单里的「期货持仓量(手)」等是上游原生口径的**命名**，"
        "不代表 SDK 返回值单位；返回值一律以上述基础单位与逐函数声明为准。",
        "",
    ]
    out += overview_table(docs)
    out += [
        "性质标注：**原始数据** = 披露/直采数据（含外部源算好的）；**指标** = 平台公式计算的派生指标。",
        "",
        "参数统一 `symbol`（6 位裸码）。机器可读合同：[openapi.json](openapi.json) · "
        "交互浏览：[swagger.html](swagger.html) · 完整优势与口径说明见 "
        "[README](../README.md)。",
        "",
        "| 分类 | 数据域 |", "|---|---|",
    ]
    for cat in CATEGORY_ORDER:
        cells = ", ".join(f"`{d['id']}`（{d['cn']}）" for d in by_cat[cat])
        out.append(f"| **{CATEGORY_CN[cat]}** | {cells} |")
    out += [
        "",
        "## 数据目录（离线）",
        "",
        "目录随包分发、纯本地读取（零网络）：",
        "",
        "```python",
        "import wmshare",
        "",
        "cat = wmshare.load()          # 数据目录对象（离线，不产生任何请求）",
        "hits = cat.search(\"股息\")     # 跨函数 + 指标代码混合检索（默认返回 ≤20 条）",
        "cat.function(\"bonus.snapshot_yield_ttm\")[\"params\"]   # 函数合同：参数/返回/示例",
        "```",
        "",
        "| 方法 | 说明 |", "|---|---|",
        "| `cat.function(name)` | 函数合同：params / returns_shape / 单位与守护声明 / 示例 |",
        "| `cat.domain(id)` | 域合同：描述 / 单位口径 / notes |",
        "| `cat.metric(code)` | 指标条目（精选组带单位与守护声明） |",
        "| `cat.metric_meta(code)` | 精选指标的单位换算 / 量级守护声明 |",
        "| `cat.metric_groups()` | 全部指标组摘要（id / cn / 数量） |",
        "| `cat.metrics_in_group(group)` | 组内全部精选指标 |",
        "| `cat.search(query, kind=, limit=)` | 函数 + 指标混合检索（kind: all/function/metric） |",
        "| `cat.functions_by_domain()` | 域 → 函数名清单 |",
        "| `cat.namespaces()` | 全部 XS 命名空间 |",
        "| `cat.inventory_params(name)` | 底层签名参数（L1 精简条目兜底） |",
        "| `cat.stats()` | 域 / 函数 / 指标计数与 upstream rev |",
        "",
    ]
    out += client_batch_section(total_fn)
    out += [
        "---",
        "",
        "# 核心接口参考（按资产类别）",
        "",
    ]

    # 章内类目树守卫（Datayes 式二级业务类目）：核心 + 组合接口必须全部登记
    # 且不越章（group 必须出现在该章 CHAPTER_GROUPS 列表里），防归属漂移漏收。
    core_keys = [(ns, m) for _, ns, m, _, _ in FRIENDLY_INDEX]
    comp_keys = [(ns, m) for ns, ms in COMPOSITE_METHODS.items() for m in ms]
    _missing = [k for k in (*core_keys, *comp_keys) if k not in FRIENDLY_GROUPS]
    assert not _missing, f"FRIENDLY_GROUPS 缺登记：{_missing}"
    _extra = [k for k in FRIENDLY_GROUPS if k not in set(core_keys) | set(comp_keys)]
    assert not _extra, f"FRIENDLY_GROUPS 登记了不存在的接口：{_extra}"

    for title, nss in CHAPTERS:
        out.append(f"## {title}")
        out.append("")
        if title == "期货":
            out += futures_section()
        # 章首口径注记：命名空间级说明（类 docstring 正文）聚合于章首，
        # 类目分节后不再按 ns 重复铺开
        _preamble = False
        for ns in nss:
            notes = ns_notes(ns)
            if not notes:
                continue
            out.append(f"- **`cli.{ns}`**：{notes[0]}")
            for extra_note in notes[1:]:
                out.append(f"  - {extra_note}")
            _preamble = True
        if _preamble:
            out.append("")
        rendered = 0
        for group in CHAPTER_GROUPS[title]:
            rows = [r for r in by_chapter[title]
                    if FRIENDLY_GROUPS[(r[1], r[2])] == group]
            if not rows and not any(FRIENDLY_GROUPS[(ns, m)] == group
                                    for ns in nss
                                    for m in COMPOSITE_METHODS.get(ns, ())):
                raise AssertionError(f"章[{title}] 类目[{group}] 为空（归属漂移）")
            out += [f"### {group}", ""]
            for _, ns_, method, cn, underlying in rows:
                out += interface_block(ns_, method, cn, underlying, merged,
                                       variants_by_host,
                                       group_peers.get(group, []))
                rendered += 1
            for ns in nss:
                methods = [m for m in sorted(COMPOSITE_METHODS.get(ns, ()))
                           if FRIENDLY_GROUPS[(ns, m)] == group]
                if not methods:
                    continue
                # 同一 ns 的组合接口示例只在其字典序首个方法所在的类目渲染一次
                first = sorted(COMPOSITE_METHODS[ns])[0]
                out += composite_section(ns, methods=methods,
                                         with_examples=(first in methods))
                rendered += len(methods)
            if title == "A股数据" and group == "行情与快照":
                out += etf_note()
        expected = len(by_chapter[title]) + sum(
            len(COMPOSITE_METHODS.get(ns, ())) for ns in nss)
        assert rendered == expected, \
            f"章[{title}] 渲染 {rendered} != 期望 {expected}（FRIENDLY_GROUPS 越章漏收）"
        if title == "港股与美股":
            out += [
                "**多市场切换**：`Client(market=\"cn\" | \"hk\" | \"us\")` 决定数据市场："
                "A 股 6 位裸码、港股 5 位、美股裸字母码（`AAPL.O` 等交易所后缀自动归一）；"
                "跨市场混批显式报错。港美股行情（K 线/快照/盘中）走 `cli.kline`，本页 "
                "intl 为港美**专域披露**（CCASS/沽空/评级等）。",
                "",
            ]
        metric_cats = CHAPTER_METRIC_CATEGORIES.get(title)
        if metric_cats:
            groups = [d for d in docs if d.get("category") in metric_cats and d.get("metric_groups")]
            if groups:
                out += ["---", ""]
                for d in groups:
                    out += metric_groups_lines(d)

    out += [
        "## 附录：底层函数目录（进阶）",
        "",
        "底层函数经 `cli.call(\"ns.fn\", ...)` 调用（友好层未覆盖的命名空间有类型化门面，"
        f"如 `cli.bonus.query_list(...)`）；单位口径与域说明随域列出。目录全量 {total_fn} 个，"
        f"此处收录 {visible_fn} 个——其余为索引/内部辅助面（`index_where_*` / `index_field*` / "
        "`*_bin_expr` / status:internal），仍可经 `cli.call` 调用。",
        "",
        "<details>",
        "<summary><b>展开底层函数目录</b></summary>",
        "",
    ]
    for cat in CATEGORY_ORDER:
        out.append(f"### {CATEGORY_CN[cat]}")
        out.append("")
        for d in by_cat[cat]:
            out += render_domain(d)
    out += ["</details>", ""]
    return "\n".join(out).rstrip() + "\n"


FIELDS_OUT = REPO / "docs" / "fields.json"


def _shape_fields(name: str) -> list[dict]:
    """合并目录 returns_shape → 字段字典行（无 shape 返回空表）。

    与 API.md 字段表 / api_pack 同源（`_introspect.return_shape_for` 同口径）：
    域 yaml L0 显式 shape 优先，normalize_with 继承与 inventory 回退由合并层
    处理——此前只读 INV，yaml 侧已审计 shape（如 corp.equity 经 fmt 继承的
    10 字段、kline.snapshot 23 字段）对 fields.json 不可见，与 API.md 自相矛盾。
    """
    try:
        sh = (CAT.function(name) or {}).get("returns_shape") or {}
    except Exception:
        return {}
    items = sh.get("items") if isinstance(sh.get("items"), dict) else sh
    out: list[dict] = []
    def _row(f: dict, depth: int = 0) -> dict:
        row = {
            "name": f["name"],
            "type": f.get("type", "any"),
            "optional": bool(f.get("optional")),
            "desc": field_cn(f) or "",
        }
        if depth < 3:
            # 信封形声明（data→rows→score）比扁平形多一层，2 层会把 score.fields
            # 这类三级嵌套从 fields.json/api_pack 挤掉（与 API.md 同源断链）。
            kids = [_row(c, depth + 1) for c in _child_fields(f)]
            if kids:
                row["fields"] = kids
        return row

    for f in (items or {}).get("fields") or []:
        if not f.get("name"):
            continue
        out.append(_row(f))
    return out


def _apply_flat_metadata(fields: list[dict], units: dict, ranges: dict) -> None:
    """把顶层 units/ranges 应用到递归字段树（同名唯一时命中）。"""

    def _walk(rows: list[dict]) -> None:
        for row in rows:
            name = row.get("name")
            if name in units:
                tok = units[name]
                row["unit"] = UNIT_CN.get(tok, tok)
            if name in ranges:
                rng = ranges[name]
                if isinstance(rng, (list, tuple)) and len(rng) == 2:
                    row["range"] = [rng[0], rng[1]]
            _walk(row.get("fields") or [])

    _walk(fields)


def build_fields_json() -> str:
    """机器可读字段字典：**公开**目录函数 × 返回字段/单位/守护范围。

    内部函数（``internal: true``，如 fmt_*/rptdom.*）不收录——它们不是对外合同，
    且 ``tests/test_internal_ns_visibility`` 会拦截内部命名空间出现在 docs/。
    数据全部来自离线目录（domains/*.yaml + generated/inventory.json），
    与 API.md 的输出字段表同源；供 MCP resource / 文档站点消费。
    """
    docs = [yaml.safe_load(p.read_text(encoding="utf-8"))
            for p in sorted(DOMAINS.glob("*.yaml"))]
    domains: list[dict] = []
    total = 0
    for d in docs:
        fns: list[dict] = []
        for fn in d.get("functions") or []:
            name = fn.get("name")
            if not name:
                continue
            if fn.get("internal") or is_internal_catalog_name(name):
                # 内部函数/内部命名空间（INTERNAL_CATALOG_NS，现为空集合）不进对外资产：
                # tests/test_internal_ns_visibility 会扫 docs/ 全部文件。
                continue
            units = fn.get("units") or {}
            field_units = fn.get("field_units") or {}
            ranges = fn.get("ranges") or {}
            fields = _shape_fields(name)
            _apply_flat_metadata(fields, _unit_sources(fn), ranges)
            for f in fields:
                if f["name"] in units:
                    tok = units[f["name"]]
                    f["unit"] = UNIT_CN.get(tok, tok)
                if f["name"] in ranges:
                    rng = ranges[f["name"]]
                    if isinstance(rng, (list, tuple)) and len(rng) == 2:
                        f["range"] = [rng[0], rng[1]]
            entry_fn = {
                "name": name,
                "cn": fn.get("cn") or "",
                "layer": fn.get("layer") or "",
                "internal": bool(fn.get("internal")),
                "units": units,
                "field_units": field_units,
                "ranges": ranges,
                "checks": fn.get("checks") or [],
                "fields": fields,
            }
            # 场景锚点（2026-12-04 M 批）：仅在有值时落键——未填接口不产生空数组噪音
            if fn.get("when_to_use"):
                entry_fn["when_to_use"] = list(fn["when_to_use"])
            if fn.get("boundary"):
                entry_fn["boundary"] = str(fn["boundary"])
            if isinstance(fn.get("coverage_start"), dict):
                entry_fn["coverage_start"] = fn["coverage_start"]
            fns.append(entry_fn)
            total += 1
        domains.append({
            "id": d.get("id"),
            "kind": d.get("kind"),
            "data_origin": d.get("data_origin") or [],
            "functions": fns,
        })
    payload = {
        "schema_version": 1,
        "generated_by": "tools/gen_api_docs.py",
        "count": total,
        "domains": domains,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


# ---------------------------------------------------------------------------
# api_pack.json：逐接口介绍 + 在线测试物料（供开放平台接口文档站消费）
# ---------------------------------------------------------------------------

API_PACK_OUT = REPO / "docs" / "api_pack.json"
API_PACK_SAMPLES = REPO / "docs" / "api_pack_samples.json"
# 2026-12-18 清欠批：etf 八视图声明信封化（平铺载荷迁 data 嵌套，字段合同双写）
# + 30 面声明-样本对账清欠补键——实测 2,215,265B + fmt 继承 13 键/optional 序列化 ≈73K；etf 行键补齐 + code_full 改名双写 ≈6K；按先例提额 2200K→2310K。
# 2026-12-19 4.49.0：intl 申报读面 5 归档字段（doc_file_key/oss_url/pdf_state/has_text/md_gate）
# 双面重拍实测 2,310,623B——净增全是样本行新列，按先例提额 2310K→2320K。
# 2026-12-24 4.55.0：测评批四域 14 面门面化入册（spot/survey/holdings/fund）+
# kline 推导三列/holder10 六列扩列——实测 2,467,187B，按先例提额 2400K→2500K。
# 2026-12-24 2,500,000→2,650,000：4.55.0 测评批（14 新面实拍 + kline/holder10 扩列 +
# pdf_doc/option/calendar 声明补齐使样本行更丰富），实测 2,511,437B
API_PACK_BUDGET = 2_650_000   # 总量硬预算（字节）：超限即生成失败，防示例响应失控。
# 2026-12-22 4.52.0：银行资产质量四面（fund.bank：metrics/series/board/metric_ids）
# 入册——4 面字段表 + when_to_use/boundary + 参数 options + **实拍样本入册**
# （metrics 10 行 / series 5 期 / board 6 行截断 / metric_ids 10 行），
# 四面条目合计 18.7KB，实测 2,364,303B；按先例提额 2,335,000→2,385,000。
# 2026-12-21 futures.contracts 的 16 字段声明使 pack 净增 8,173B（2,318,270→2,326,443），
# 在保留原 1,730B 缓冲的基础上把硬预算由 2,320,000 上调到 2,335,000（+0.65%）。
# 2026-12-17 2,165,000→2,200,000：D-2 组合面字段契约批（index.bars/statements.policies/
# limit_price_history/members_history/cbond.daily·article·report/backtest.run 八面
# 首份 returns.fields）净增 ≈28KB——增量全是字段声明行，示例响应帽（ROW_CAP/TEXT_CAP）
# 未动。
# 2026-12-11 4.35.0：macro.intel_list/intel_series 两面（长表窄 schema，
# returns_shape 各 6 字段 + family 四枚举 options 双写）——实测 2,111,915B；
# 按先例提额 2115K→2165K（+50K 余量给后续同批补口与样本重拍）。
# 2026-12-09 4.26.0：组合面字段级契约（etf 九视图/notes 两面 returns_shape 进
# api_pack fields）+ 组合面方法级示例 + cbond daily/report as_of——实测
# 2,024,497B（cn/desc 双写后）；按先例提额 1980K→2060K。
# 2026-12-10 4.30.0：limitlist 两面（涨跌停/炸板榜域）+2 接口条目——实测
# 2,060,560B；按先例提额 2060K→2070K。样本实拍后再提 2070K→2075K（实测
# 2,070,398B，limitlist 样本入册）。
# 2026-12-10 4.31.0：时间参数全库补齐——25 个接口新增可选 begin/end（目录
# params 从 52 条区间参数增至 100 条，+48 条 ≈4.8KB）；实测 2,080,013B；按
# 先例提额 2075K→2115K（+40K 余量给后续同批补口）。
# 2026-12-09 notes 样本重拍（VM 腿修复后 found=true）+ cbond.report 事实包样本入册，
# 实测 1,974,253B；按先例提额 1910K→1980K。
# 2026-12-09 rptdom 公开化 + cbond.report：10 提取域函数入公开面 + report 组合面入册，
# 实测 1,900,403B；按先例提额 1900K→1910K。
# 2026-12-08 4.24.0 分钟/Tick 批：+3 接口与 min1/min_bars OHLC 字段入册，实测 1,873,038B；
# 按先例提额 1860K→1900K（为段 B 期次锚点清欠留余量）。
# 2026-12-08 字段契约清欠批（D4-A）：R3 容器行字段补齐——dividend.decomp
# monthly/yearly、13F positions/changes、分红日历 events、macro series、
# statements.ops rows 等约 50 个嵌套字段入册，实测 1,835,089B；按先例 1830K→1840K。
# 2026-12-08 行业比较批：五面（valuation 快照行 26 字段 + 成员四截面）入册后
# 1,801,142B 实测，按先例 1800K→1830K。
# 2026-12-08 4.23.0 收口：sw.valuation 实拍样本 6 行 × 24 字段入册，实测
# 1,845,662B；按先例 1840K→1850K（同时为 4.24.0 段 A segments.history 留余量）。
# 2026-12-08 4.24.0 段 A：segments.history（11 行字段 + boundary）入册后
# 1,853,418B（未含本面样本）；1850K→1860K，余量覆盖样本与段 B 期次锚点声明。
# 2026-12-08 目录树批：264 接口新增条目级 group 键（+10.4KB），按先例 1745K→1760K。
# 1,710,000 → 1,745,000（2026-12-07 指标序列 + 公司投资/合同 7 面入册后 1,734,799B）。
# 2026-12-07：1.70M→1.71M——本批新增 3 接口 + 高管名册 11 字段（实测 1,703,077B）。
# 1.6M 定于结构化文档批前；2026-12-05 文档规范批（when_to_use/boundary/options 全量
# 料源 + 丢段恢复）+4.5KB 预算上探触顶，上调至 1.7M——超限语义不变（失控即失败）。
# 900K 定于示例 826K 时代；2026-12-01 G5-A fields 补齐批为 10 接口新增 returns
# 字段表（真实合同内容 ≈+84KB，样本 ROW/TEXT caps 未动）上调至 1M；同日 G6 批
# cbond board/latest_quotes/of_stock 三面 fmt_quote 全键合同（75/100/75 字段表，
# ≈+100KB）上调至 1.1M；2026-12-02 接口文档对标批：接口 intro（docstring 正文
# 进包）+ 参数 type/default + 字段 type/unit 结构化列（估算 ≈+150KB）上调至 1.4M；
# 2026-12-03 第一战：26 个原空/误参样本重拍出真实数据 + 新增 18 个一键测试 payload
# （实测 1.41M）上调至 1.5M；2026-12-05 接口收尾批：4 个门面行（when_to_use/boundary
# 块 + openapi/typed 同步，实测 1,505,683B）上调至 1.52M；同日 4.17.0 经营域两面
# （statements.ops/ops_domains 合同+样本+intro，实测 1,585,194B）上调至 1.6M。
#: 数据来源供应商名 → 中性指代（公开面红线：与站点 check-public-doc-denylist
#: 词表对齐）。上游运行时 note/boundary 里会出现具体数据商名，公开面一律中性化。
#: 字面量拆开拼接——本文件自身也在泄漏扫描范围内。
_VENDOR_TOKENS: tuple[tuple[str, str], ...] = (
    ("东" + "财", "数据源"),
    ("新" + "浪", "数据源"),
    ("同" + "花" + "顺", "数据源"),
)

#: 内部采集源/库名前缀（公开面红线：不得暴露内部实现标识）：上游部分
#: file_key 以「双下划线 + 源名 + 斜杠」形式携带内部采集标识，样本层中性化。
#: 字面量拆开拼接——本文件自身也在泄漏扫描范围内（check_leak 扫该前缀）。
_INTERNAL_SRC_PREFIX = re.compile("raw" + "__[a-z0-9_]+/")

ROW_CAP = 10              # 每接口示例响应最多保留行数
TEXT_CAP = 400             # 字符串字段截断长度（如公告 PDF 正文）
SAMPLE_ROW_CAP = 6          # 真实拍摄响应保留行数（更紧，控制体积）
SAMPLE_TEXT_CAP = 200


class _CaptureSession:
    """离线传输桩：记录 ``/v1/analysis/xs/eval`` 请求体，响应恒为空结果。

    与 tests/test_docs.FakeSession 同构，但目的不同：这里不是为了执行，
    而是让门面真实走一遍生产编译链（``_build_call_line`` + ``normalize_with``
    + require 头 + symbol 锚点），把**与 SDK 逐字等价**的 eval 请求体捕获进
    api_pack——开放平台接口文档的「一键测试」按钮据此直接打网关。
    """

    def __init__(self) -> None:
        self.headers: dict = {}
        self.eval_bodies: list[dict] = []

    def post(self, url: str, json: dict | None = None, data: object = None,
             headers: dict | None = None, timeout: object = None):  # noqa: A002
        if url.endswith("/v1/oauth/token"):
            payload: dict = {"data": {"access_token": "capture", "expires_in": 3600}}
        else:
            self.eval_bodies.append(dict(json or {}))
            payload = {"success": True, "data": {"result": []}}

        class _Resp:
            status_code = 200
            text = ""
            headers: dict = {}

            def json(self) -> dict:
                return payload

        return _Resp()


_CAPTURE_CLI: object | None = None
_CAPTURE_CLI_US: object | None = None


def _capture_client(market: str = "cn") -> object:
    """构造只用于编译捕获的 Client（哑凭证 + 记录桩，全程不发真实请求）。

    按市场分实例缓存：捕获出的 payload 会带上 ``body.market``（网关按
    (symbol, market) 对注册表校验），美股标的必须用 us 会话捕获，否则站点的
    一键测试 payload 会以 ``market=cn`` 发出、必报 MARKET_MISMATCH。
    """
    global _CAPTURE_CLI, _CAPTURE_CLI_US
    if market == "us":
        if _CAPTURE_CLI_US is None:
            from wmshare.client import Client
            _CAPTURE_CLI_US = Client(client_id="gen", client_secret="gen",
                                     session=_CaptureSession(), max_limit=None,
                                     market="us")
        return _CAPTURE_CLI_US
    if _CAPTURE_CLI is None:
        from wmshare.client import Client
        _CAPTURE_CLI = Client(client_id="gen", client_secret="gen",
                              session=_CaptureSession(), max_limit=None)
    return _CAPTURE_CLI


def _example_kwargs(ns: str, method: str, params: list, minimal: bool) -> dict:
    """按 method_example 同源示例值表构造程序化 kwargs（值经 _py_literal 还原）。

    占位符（``"<…>"``，指向前置查询结果的）与非字面量参数一律省略；省略后
    缺必填参数时由门面调用自然抛错——该尝试按失败计，宁缺毋编。

    ``symbol`` 三级优先：方法级 ``_symbol`` 覆盖 > 命名空间级默认。与
    ``method_example`` 同源（同一个 ``METHOD_EXAMPLE_VALUES`` 表）——否则会出现
    「文档示例写 AAPL、一键测试 payload 却发 00700」的自相矛盾：intl 命名空间
    级默认是港股 00700，而 SEC 申报/13F 是美股面，hk 客户端必 MARKET_MISMATCH。
    """
    overrides = METHOD_EXAMPLE_VALUES.get((ns, method), {})
    values = {**EXAMPLE_VALUES, **overrides}
    skip = overrides.get("_skip") or ()
    sym_raw = values.get("_symbol") or SYMBOL_EXAMPLES.get(ns, '"600519"')
    sym = _py_literal(sym_raw)
    kwargs: dict = {}
    for p in params:
        if p.name in skip:
            continue
        if p.name == "symbol":
            if sym is not None:
                kwargs[p.name] = sym
            continue
        raw = values.get(p.name)
        if raw is None or (minimal and not p.required):
            continue
        v = _py_literal(raw)
        if v is None:
            continue
        if isinstance(v, str) and "<" in v and ">" in v:
            continue  # 占位符不能当真实参数下发
        kwargs[p.name] = v
    return kwargs


def _attempt_kwargs_list(ns: str, method: str, params: list) -> list[dict]:
    """两组尝试参数：完整示例参数 → 最小参数（symbol + 必填）。

    第二组兜底「示例参数里含演示快照不支持的可选项」（如 kline.bars 的
    adj/begin/end）：测试 payload 用完整组，演示快照捕获可落最小组。
    """
    out: list[dict] = []
    seen: set[str] = set()
    for kw in (_example_kwargs(ns, method, params, minimal=False),
               _example_kwargs(ns, method, params, minimal=True)):
        key = json.dumps(kw, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            out.append(kw)
    return out


def _anchor_from_args(body: dict) -> bool:
    """调用行里是否有一个能定位数据的首参（函数名后的第一个实参）。

    ``return intl.query_filings_recent(7, "", 10)`` —— 首参是数字（窗口天数），
    可定位；``return pdf_doc.read_markdown("", …)`` —— 首参空串，无从定位。
    """
    for ln in body.get("xs_lines") or []:
        m = re.search(r"\.[a-z][a-z0-9_]*\(([^,)]*)", ln)
        if m:
            first = m.group(1).strip()
            if first and first != '""':
                return True
    return False


#: 首参空串是**合法缺省语义**（=最新窗口/最新一期）的接口白名单：
#: ``moneyflow.hsgt("", "", 5)`` 的 begin/end 空=全部历史取最新窗口、
#: ``text.irm_qa("", 10)`` 的 date 空=最新流——实测网关正常返行，
#: 不适用「首参空串=无可定位」判废（2026-12-09，用户报告「无法测试」批次）。
_EMPTY_ANCHOR_OK = frozenset({
    ("moneyflow", "hsgt"),
    ("moneyflow", "market"),
    ("text", "irm_qa"),
})


def _payload_usable(body: dict, ns: str = "", method: str = "") -> bool:
    """编译出的 eval 体是否对一键测试有用。

    三类判废（均显式置 null，不做半成品 payload）：
    - 锚点为空 / **全部字符串实参皆空**（``pdf_doc.read_markdown("", "", "")``）：
      发到网关只会报错。注意「含空串」不等于废——可选参数的空串是合法语义
      （``intl.query_filings("AAPL", "")`` 的 form 空串=全部类别，实测正常返行），
      此前按「出现 "" 即废」判会把这些面的一键测试误置 null；
      首参空串但有合法缺省语义的接口见 ``_EMPTY_ANCHOR_OK``；
    - 引用内部目录命名空间（``xs.require("sys/<internal>/init.xs")`` 等）：
      机制为未来内部域保留——2026-12-09 起 ``INTERNAL_CATALOG_NS`` 为空
      （rptdom 公开化），本条当前不拦任何命名空间。
    """
    if not str(body.get("symbol") or "").strip():
        return False
    literals: list[str] = []
    for ln in body.get("xs_lines") or []:
        literals += re.findall(r'"([^"]*)"', ln)
    # 「全部字符串实参皆空」只在**首参也是空串**时才算废：首参是定位锚点
    # （pdf_doc 的 file_key、futures.receipts 的 month），空串就没有可定位的东西；
    # 而 query_filings_recent(7, "", 10) 首参是窗口天数、唯一的字符串实参是可选
    # form=""（=全部类别），实测网关正常返行——此前「出现 "" 即废」会把它误置 null。
    if (ns, method) not in _EMPTY_ANCHOR_OK and \
            literals and not any(s.strip() for s in literals) and not _anchor_from_args(body):
        return False
    for ln in body.get("xs_lines") or []:
        m = re.match(r'xs\.require\("sys/([a-z0-9_]+)/', ln)
        if m and is_internal_catalog_name(f"{m.group(1)}.x"):
            return False
        for name in re.findall(r"\b([a-z][a-z0-9_]*\.[a-z][a-z0-9_]*)\(", ln):
            if is_internal_catalog_name(name):
                return False
    return True


def _looks_like_us_ticker(symbol: object) -> bool:
    """标的串是否是美股字母码（纯数字以外的裸 ticker，如 AAPL / BRK_B）。

    只做捕获期会话选择的启发式——真实的代码→市场校验在网关与
    ``Client._resolve_call_market``，这里猜错只影响文档 payload 用哪个会话编译。
    """
    if not isinstance(symbol, str):
        return False
    s = symbol.strip()
    return bool(s) and not s.isdigit() and s.replace("_", "").isalnum() \
        and s.upper() == s


def _method_market(ns: str, method: str, kwargs: dict) -> str:
    """捕获期市场选择：方法级 ``_market`` 标注 > 标的形态推断 > cn。

    美股面里有一半接口没有 symbol 参数（``filing_forms`` / ``holdings13f_roster``
    / ``holdings13f_holdings``），形态推断拿不到线索，只能靠 ``_market`` 标注。
    """
    hint = (METHOD_EXAMPLE_VALUES.get((ns, method)) or {}).get("_market")
    if hint in ("cn", "hk", "us"):
        return hint
    return "us" if _looks_like_us_ticker(kwargs.get("symbol")) else "cn"


# 多次 eval 或纯离线后处理的组合接口（PlaygroundRun 单次代理不可等价回放）。
# 4.31.0 起分三档：
#   - 多步可回放（steps）：capture 到 2~3 个 eval body 时按顺序回放（kline.adj_factor
#     两次取数、stocks.limit_price_history 三次探针/取数）——不再一刀切置 null；
#   - 结果驱动 / 本机计算面（test=null + test_note + example）：eval 次数随数据
#     变化或含本地出图（cbond.daily/article/figures/report、backtest.run）；
#   - 离线面（kind="offline"）：零 EC 随包元数据（statements.note_codes）。
_MULTI_EVAL_COMPOSITES = frozenset({
    ("cbond", "daily"),
    ("cbond", "article"),
    ("cbond", "figures"),
    # 4.25 report 一跳门面：内部串 daily→article→figures（多次 eval + 本地出图，
    # PlaygroundRun 单次代理不可等价回放）
    ("cbond", "report"),
    ("backtest", "run"),
})

#: 本机计算面的诚实标注（test=null 时必填，页面渲染该说明 + 可复制示例）。
#: 这些面的展开次数随数据规模变化（结果驱动分批），或含本地绘图/打分——
#: 单次 HTTP 代理无法等价回放，硬塞一个 payload 只会给出「看起来能测但结果
#: 与真实调用不同」的假象。
_TEST_OFFLINE_NOTES: dict[tuple[str, str], str] = {
    ("cbond", "daily"): "本机计算面：一次快照 + 条款事件 + 批量日 K（按榜单结果分批，"
                        "批数随数据变化）+ 收益率曲线，在本地合成事实包。下方示例可直接"
                        "复制运行；展开的 eval 次数不是常数，故不提供单次回放。",
    ("cbond", "article"): "本机计算面：基于 daily 事实包生成长文（含本地模板渲染）。"
                          "请先跑 cli.cbond.daily() 得到事实包，再调用本面。",
    ("cbond", "figures"): "本机计算面：基于 daily 事实包在本地绘图（生成图片字节）。"
                          "无网络取数，故无在线测试。",
    ("cbond", "report"): "本机计算面：一跳编排 daily→article→figures（多次 eval + 本地"
                         "出图）。单次 HTTP 代理无法等价回放；请用示例直接本机运行。",
    ("backtest", "run"): "本机计算面：区间取数后本地逐 bar 撮合与指标计算（取数批数随"
                         "区间长度变化）。下方示例可直接运行。",
}

#: 离线元数据面：test 结构 = {"kind": "offline", ...}，页面静态渲染、不发请求。
_TEST_OFFLINE_FACES: frozenset[tuple[str, str]] = frozenset({
    ("statements", "note_codes"),
    ("statements", "fields"),
})

#: 多步回放的步数上限：超过即视为「结果驱动」，交 test_note 诚实标注。
_MAX_REPLAY_STEPS = 3


def _offline_test_payload(ns: str, method: str) -> dict | None:
    """离线元数据面的静态测试体：真跑一遍本地门面，取前若干行做期望样本。

    零 EC、无网络：这些面读的是随包注册表（``_catalog/statements_fields.yaml``
    等），站点无需 POST 任何东西——页面直接展示期望输出 + 一行说明即可。
    """
    if (ns, method) == ("statements", "fields"):
        try:
            from wmshare.statements_adapter import StatementsAdapter

            rows = StatementsAdapter().items(status="active")
        except Exception:
            return None
        keep = ("id", "cn", "composite", "statement", "section", "kind", "unit_kind")
        sample = [{k: r.get(k) for k in keep if r.get(k) is not None}
                  for r in rows[:5]]
        return {
            "kind": "offline",
            "ec": 0,
            "note": "随包元数据面：读 statements_fields.yaml 的科目注册表，"
                    "0 EC、无网络请求。下表是返回的前 5 行实际值——"
                    "中文名 `cn` 与行键 `composite` 的对应关系即本面的核心。",
            "expected": sample,
            "row_count": len(rows),
        }
    if (ns, method) == ("statements", "note_codes"):
        try:
            from wmshare.statements_adapter import StatementsAdapter

            rows = StatementsAdapter().note_codes()
        except Exception:
            return None
        return {
            "kind": "offline",
            "ec": 0,
            "note": "随包元数据面：读 statements_fields.yaml 的附注目录（53 码），"
                    "0 EC、无网络请求。下表是返回的前 5 行实际值。",
            "expected": rows[:5],
            "row_count": len(rows),
        }
    return None


def _capture_eval_payload(ns: str, method: str, attempts: list[dict]) -> dict | None:
    """门面真实编译 → 捕获 eval 请求体；支持 1~3 步顺序回放。

    捕获会话按市场选：payload 里的 ``body.market`` 是站点一键测试实际发的市场，
    用错会话则美股面 payload 会带 ``market=cn``、一键测试必失败。

    4.31.0 起多步面（``kline.adj_factor`` 两次取数、``stocks.limit_price_history``
    三次探针/取数）不再置 null——返回 ``{"steps": [body, ...], "kwargs": {...}}``，
    由站点顺序 POST 并分栏展示。**步数是编译期常数**（与数据无关），因此可安全
    回放；eval 次数随数据变化的面仍由 ``_MULTI_EVAL_COMPOSITES`` 拦在捕获之前。
    """
    for kw in attempts:
        cli = _capture_client(_method_market(ns, method, kw))
        sess = cli.session  # type: ignore[attr-defined]
        sess.eval_bodies.clear()
        fn = getattr(getattr(cli, ns), method)
        try:
            fn(**kw)
        except Exception:
            pass  # 空桩响应下的后续整形可能报错；请求体已捕获即为有效
        n = len(sess.eval_bodies)
        if n == 1:
            body = sess.eval_bodies[0]
            if not _payload_usable(body, ns, method):
                continue
            return {"kwargs": kw, "path": "/v1/analysis/xs/eval", "body": body}
        if 2 <= n <= _MAX_REPLAY_STEPS:
            bodies = list(sess.eval_bodies)
            if not all(_payload_usable(b, ns, method) for b in bodies):
                continue
            return {"kwargs": kw, "path": "/v1/analysis/xs/eval", "steps": bodies}
        if n > _MAX_REPLAY_STEPS:
            break  # 超 3 步：不再假装可回放（交 test_note 诚实标注）
    return None


_SAMPLE_DATE_KEYS = re.compile(
    r"^(d|date|trade_date|trading_day|period|report_date|ann_date|publish_date|"
    r"query_date|as_of|day|month|year|end_date|start_date|ex_date|nav_date|"
    r"holder_date|change_date|file_date|settle_date|notice_date|sas)$", re.I)


def _sample_slice(rows: list, cap: int) -> list:
    """行样本切片：日期升序序列取尾部（最新），其余取头部。

    旧实现一律取尾部——对 date 升序的序列正确，但排名榜（无日期/按净额降序）
    会截到尾部全零行、新→旧披露列表会截到最旧一行，文档示例与新鲜度审计都被
    误导。按首行日期字段判断：可解析且非降序 → 尾部；否则头部。
    """
    if not rows:
        return rows
    first = rows[0]
    if not isinstance(first, dict):
        return rows[-cap:]
    key = next((k for k in first if _SAMPLE_DATE_KEYS.match(str(k))), None)
    if key:
        vals = [str(r.get(key) or "") for r in rows if isinstance(r, dict)]
        vals = [v for v in vals if v]
        # 全同日期是快照/榜单：取头部（榜单首行=最优），不是「升序序列」
        if len(set(vals)) > 1 and vals == sorted(vals):
            return rows[-cap:]
    return rows[:cap]


def _json_safe(v: object, depth: int = 0,
               row_cap: int = ROW_CAP, text_cap: int = TEXT_CAP) -> object:
    """示例响应行 → 可序列化 JSON：NaN/Inf→None、长文本截断、行数封顶。

    行列表按日期方向取样本（`_sample_slice`）：升序时序取最新尾部，排名/
    新→旧列表取头部——文档示例要展示有代表性、且是最新/最高的行。
    """
    if depth > 6:
        return str(v)
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, str) and len(v) > text_cap:
        return v[:text_cap] + f"…(截断，原长 {len(v)})"
    if isinstance(v, str) and _INTERNAL_SRC_PREFIX.search(v):
        # 公开面不得暴露内部采集源/库名前缀（用户红线）：上游某些 file_key/
        # 文档键以「该前缀 + 源名 + 斜杠」形式携带内部实现标识，样本层中性化
        # （2026-12-24 pdf_doc.search 实拍命中；HEAD 时该键走 kind=annual
        # 空表未暴露）。产品语义不变——仍是文档键，只是不带内部前缀。
        return _INTERNAL_SRC_PREFIX.sub("doc/", v)
    if isinstance(v, str):
        out_s = v
        for _tok, _neutral in _VENDOR_TOKENS:
            out_s = out_s.replace(_tok, _neutral)
        if out_s != v:
            return out_s
    if isinstance(v, dict):
        return {str(k): _json_safe(x, depth + 1, row_cap, text_cap) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json_safe(x, depth + 1, row_cap, text_cap)
                for x in _sample_slice(list(v), row_cap)]
    if hasattr(v, "to_dict"):  # DataFrame → 行数组
        return [_json_safe(r, depth + 1, row_cap, text_cap)
                for r in _sample_slice(v.to_dict("records"), row_cap)]
    if hasattr(v, "results"):  # BatchResult → 逐票 MAP
        return _json_safe(dict(v.results), depth + 1, row_cap, text_cap)
    if v is None or isinstance(v, (bool, int, str)):
        return v
    return str(v)


_KIND_PREFIX = {"ARR": "array", "MAP": "object", "标量": "scalar", "数值": "scalar"}


def _child_fields(f: dict) -> list[dict]:
    """嵌套字段：数组行字段（items.fields）与对象子字段（fields）。

    两者此前只取前者，导致 `rows[].score.total`、`items[].score`、
    `current.pe/pb/dv` 这类对象嵌套字段整体从 api_pack/fields.json 消失。
    """
    out: list[dict] = []
    items = f.get("items")
    if isinstance(items, dict):
        out.extend(items.get("fields") or [])
    out.extend(f.get("fields") or [])
    return [c for c in out if isinstance(c, dict) and c.get("name")]


def _unit_sources(fn: dict) -> dict:
    """展示单位 + 运行时换算单位合并视图（换算声明优先）。"""
    return {**(fn.get("field_units") or {}), **(fn.get("units") or {})}


def _nested_field_rows(f: dict, units: dict, depth: int = 0) -> list[dict]:
    """递归展开嵌套行字段（{name,type,unit,desc[,fields]}），深度上限 2 防环。"""
    if depth >= 2:
        return []
    out: list[dict] = []
    for c in _child_fields(f):
        tok = units.get(c["name"])
        t = TYPE_SHORT.get(c.get("type", "any"), c.get("type", "any"))
        row = {
            "name": c["name"],
            "type": t,
            "unit": UNIT_CN.get(tok, tok) if tok else None,
            "desc": field_cn(c) or "—",
        }
        sub = _nested_field_rows(c, units, depth + 1)
        if sub:
            row["fields"] = sub
        out.append(row)
    return out


def _conv_field(f: dict) -> dict:
    """DOC_SPEC 字段行 → api_pack 字段行（name/type/unit/desc/optional/items）。

    ``optional`` 随行保留（12-18 清欠批）：组合面唯一机器合同就是 api_pack，
    声明-样本对账门禁按它判定必填集。
    """
    out = {"name": str(f["name"]), "type": str(f.get("type") or "string"),
           "unit": None, "desc": str(f.get("cn") or "")}
    if f.get("optional"):
        out["optional"] = True
    items = f.get("items")
    if isinstance(items, dict) and items.get("fields"):
        out["items"] = {"kind": str(items.get("kind") or "object"),
                        "fields": [_conv_field(k) for k in items["fields"]]}
    return out


def _pack_fields(fn: dict, fn_key: str) -> list[dict]:
    """返回字段行四字段：字段 | 类型 | 单位 | 说明（列名对齐 API.md 输出字段表）。

    shape 读目录本体（CAT.function），不走 generated/inventory.json——两者在
    returns_shape 上有漂移（inventory 缺新面），目录才是合同事实源。
    类型/单位为结构化字段（单位是换算口径如「手→股」，不再是说明文字后缀）；
    守护范围不进面向用户的文档面（机器合同在 fields.json / openapi
    x-wmshare-guards）；``optional`` 随行保留——组合面唯一机器合同就是
    api_pack（无 fields.json 条目），声明-样本对账门禁按它判定必填集
    （2026-12-18 清欠批）。
    """
    try:
        sh = CAT.function(fn_key).get("returns_shape") or {}
    except Exception:
        sh = {}
    items = sh.get("items") if isinstance(sh.get("items"), dict) else sh
    fields = [f for f in (items or {}).get("fields") or [] if f.get("name")]
    units = _unit_sources(fn)
    out = []
    for f in fields:
        tok = units.get(f["name"])
        t = TYPE_SHORT.get(f.get("type", "any"), f.get("type", "any"))
        row = {
            "name": f["name"],
            "type": t,
            "unit": UNIT_CN.get(tok, tok) if tok else None,
            "desc": field_cn(f) or "—",
            "optional": bool(f.get("optional")),
        }
        nested = _nested_field_rows(f, units)
        if nested:
            # 多行返回：把数组内部行字段一并交付（页面渲染 rows[].xxx 子表）
            row["fields"] = nested
        out.append(row)
    return out


def _split_kind_prefix(desc: str) -> tuple[str, str]:
    """剥掉 FALLBACK_RETURNS 的「ARR · / MAP · / 标量 · / 数值 · 」前缀 → (kind, 余文)。"""
    for token, kind in _KIND_PREFIX.items():
        if desc.startswith(f"{token} · "):
            return kind, desc[len(token) + 3:]
    return "text", desc


def _param_options_md(fn: dict, p_name: str) -> str:
    """参数枚举 → 说明列追加串（取值：`v`—释义、…）；无枚举返回空串。

    料源同 _pack_param：yaml ``options``（value+desc）或存量 ``enum``（纯值）。
    """
    names = (p_name,) + _PARAM_ALIASES.get(p_name, ())
    cp = next((c for c in (fn.get("params") or []) if c.get("name") in names), None)
    opts = (cp or {}).get("options") or []
    if not opts and (cp or {}).get("enum"):
        opts = [{"value": v} for v in cp["enum"]]
    if not opts:
        return ""
    parts = []
    for o in opts:
        v = str(o.get("value", o)) if isinstance(o, dict) else str(o)
        d = str(o.get("desc") or "") if isinstance(o, dict) else ""
        parts.append(f"`{v}`" + (f"—{esc(d)}" if d else ""))
    return "<br>取值：" + "、".join(parts)


def _pack_param(p, ns: str, method: str, fn: dict) -> dict:
    """参数行：参数 | 类型 | 必填 | 默认 | 说明（+枚举 options，有才落键）。

    类型/默认为结构化字段（default 取签名 repr 串，None=无默认值）；说明
    不再把默认值融进文字——列即事实，文案不重复。``options`` 取目录 yaml
    参数的 ``options``（value+desc 对，枚举完整罗列）或存量 ``enum``（纯值
    列表，desc 留空）；取值白名单的事实源在门面校验代码，一致性由
    validate_doc_spec 门禁对拍。
    """
    has_default = p.default is not None and p.default != "None"
    names = (p.name,) + _PARAM_ALIASES.get(p.name, ())
    cp = next((c for c in (fn.get("params") or []) if c.get("name") in names), None)
    row = {
        "name": p.name,
        "type": p.json_type,
        "required": p.required,
        "default": p.default if has_default else None,
        "desc": _param_desc(ns, method, p, fn),
    }
    opts: list[dict] = []
    for o in (cp or {}).get("options") or []:
        if isinstance(o, dict):
            opts.append({"value": str(o.get("value", "")), "desc": str(o.get("desc") or "")})
        else:
            opts.append({"value": str(o), "desc": ""})
    if not opts and (cp or {}).get("enum"):
        opts = [{"value": str(v), "desc": ""} for v in cp["enum"]]
    if opts:
        row["options"] = opts
    return row


def build_api_pack() -> str:
    """逐接口介绍 + 在线测试物料包 ``docs/api_pack.json``。

    开放平台「接口文档（逐接口介绍 + 在线测试）」的数据源，与 API.md 同源
    同口径（目录 yaml + FRIENDLY_INDEX + 运行时内省），不新增手写文案：

    - ``test``：门面真实编译出的 eval 请求体，站点一键测试与 SDK 调用逐字
      等价；组合链路（多次 eval）或参数不可静态确定时显式 ``null``。
    """
    docs = [yaml.safe_load(p.read_text(encoding="utf-8"))
            for p in sorted(DOMAINS.glob("*.yaml"))]
    merged = {fn["name"]: fn for d in docs for fn in (d.get("functions") or [])}
    fn_domain = {fn["name"]: d["id"] for d in docs for fn in (d.get("functions") or [])}
    domain_meta = {d["id"]: d for d in docs}
    ns_chapter = {ns: title for title, nss in CHAPTERS for ns in nss}

    # ns → 域：该 ns 首个核心接口的底层目录函数所属域（与 API.md 域概览同源）；
    # 纯组合命名空间（backtest/etf，无目录函数）domain 显式 null，UI 回退章名。
    ns_domain: dict[str, str | None] = {}
    for _, ns, _, _, underlying in FRIENDLY_INDEX:
        if ns not in ns_domain:
            fk = underlying_fn(underlying)
            ns_domain[ns] = fn_domain.get(fk) if fk else None

    def _entry(ns: str, method: str, cn: str, underlying: str | None,
               composite: bool) -> dict:
        cls = FRIENDLY_NAMESPACES[ns]
        params = method_params(cls, method)
        fn = merged.get(underlying, {}) if underlying else {}
        inv = INV.get(underlying, {}) if underlying else {}
        doc_first = method_doc(cls, method)[0] or ""
        entry: dict = {
            "key": f"{ns}.{method}",
            "ns": ns,
            "method": method,
            # 组合接口 cn=docstring 首句截短名：desc 保留整句签名，防站内标题
            # 与正文整段重复；核心接口 cn 沿用 FRIENDLY_INDEX 手写短名
            "cn": _short_cn(doc_first, method) if composite else cn,
            "composite": composite,
            # 目录树类目（Datayes 式章内二级）：核心与组合接口都必须已登记，
            # KeyError 即归属漂移（完备性另有 build() 守卫）
            "group": FRIENDLY_GROUPS[(ns, method)],
            "desc": doc_first or cn,
            "params": [_pack_param(p, ns, method, fn) for p in params],
        }
        # intro：docstring 正文段落（场景/取数姿势/限制），与 desc 同源——
        # 站点在签名句下方逐段渲染；正文为空则不落键（防老站渲染空块）
        intro = _doc_paragraphs(inspect.getdoc(getattr(cls, method)) or "")
        if intro:
            entry["intro"] = intro
        if underlying:  # 目录函数支撑：shape 字段表 + 目录 notes
            # DOC_SPEC 显式 returns_shape 优先（12-18 清欠批）：组合面的底层
            # 家族继承（如 dividend.last→bonus.query_list、futures.snapshot→
            # query_bars）会把底层行合同整包抄给门面，与门面真实输出（条件键
            # optional 化/键集投影）漂移——显式契约覆盖抄写值（与下方 4.25.0
            # wtu/boundary 覆盖同语义）。
            spec_shape = (DOC_SPEC.get((ns, method)) or {}).get("returns_shape")
            shape = ({"kind": "object", "fields": spec_shape} if spec_shape
                     else return_shape_for(CAT, ns, method, underlying))
            raw_desc = RETURNS_OVERRIDES.get((ns, method)) \
                or fmt_returns(fn, inv, shape=shape)
            kind, stripped = _split_kind_prefix(raw_desc)
            entry["returns"] = {
                # 字段表即返回说明（TickDB 式）；密文 desc 行与「ARR·/MAP·」
                # 形态前缀不上用户面（kind 由前缀或 shape 推导）
                "kind": (shape or {}).get("kind") or (kind if stripped else "array"),
                "desc": None if (shape and (shape.get("items") or shape).get("fields"))
                else (stripped or None),
                "fields": _pack_fields(fn, underlying),
            }
            if spec_shape:
                entry["returns"]["fields"] = [_conv_field(f) for f in spec_shape]
            entry["notes"] = fn.get("notes") or []
            # 场景锚点（2026-12-04 M 批）：AI/检索面用，与 notes（坑位）语义分离
            if fn.get("when_to_use"):
                entry["when_to_use"] = list(fn["when_to_use"])
            if fn.get("boundary"):
                entry["boundary"] = str(fn["boundary"])
            if isinstance(fn.get("coverage_start"), dict):
                entry["coverage_start"] = fn["coverage_start"]
        else:  # eval 型门面（$CODE 求值/宿主 spec 等）与组合接口：无 shape
            kind, rest = _split_kind_prefix(FALLBACK_RETURNS.get((ns, method), ""))
            entry["returns"] = {"kind": kind, "desc": rest or None, "fields": []}
            entry["notes"] = []
            # 4.26.0 组合面字段级契约（DOC_SPEC returns_shape，格式与目录
            # yaml returns.shape 同构）：声明后进 api_pack fields/fields.json/
            # 锚点门禁（R7 组合面出账）——只落显式声明的面，其余保持 desc-only。
            spec_shape = (DOC_SPEC.get((ns, method)) or {}).get("returns_shape")
            if spec_shape:
                entry["returns"]["fields"] = [_conv_field(f) for f in spec_shape]
        meta = DOC_META.get((ns, method)) or {}
        # 文档规范料源第二位：无目录 yaml 的门面（手编译组合面）走 DOC_SPEC
        # （when_to_use/boundary/options，与 yaml 料源同合同）；yaml 已给的键不覆盖。
        # 例外（4.25.0）：快捷门面的底层函数≠门面名（如 dividend.last→bonus.query_list）
        # 会整包抄底层家族合同——DOC_SPEC 显式给出的契约覆盖抄写值，防「两面 wtu/
        # boundary 一字不差」的家族抄写缺陷。
        spec = DOC_SPEC.get((ns, method)) or {}
        family_inherited = bool(underlying) and str(underlying) != f"{ns}.{method}"
        if spec.get("when_to_use") and ("when_to_use" not in entry or family_inherited):
            entry["when_to_use"] = list(spec["when_to_use"])
        if spec.get("boundary") and ("boundary" not in entry or family_inherited):
            entry["boundary"] = str(spec["boundary"])
        if spec.get("options"):
            for row in entry["params"]:
                opts = spec["options"].get(row["name"])
                if opts and "options" not in row:
                    row["options"] = [{"value": str(o.get("value", "")),
                                       "desc": str(o.get("desc") or "")} for o in opts]
        # 变体（page=宿主）不成独立页：渲染在宿主页 variants 表里
        entry["docs_visible"] = bool(meta.get("docs_visible", True)) and "page" not in meta
        if "page" in meta:
            entry["page"] = meta["page"]
            entry["variant"] = meta.get("variant") or cn
        # 4.26.0：组合面方法级示例接线（COMPOSITE_EXAMPLE_METHODS 单行调用
        # 形态，validate_examples E2 参数校验同核心接口）；未登记的组合面
        # 保持 None（payload 型入参无法单行字面量化，页级示例走
        # COMPOSITE_EXAMPLES ns 块）。
        entry["example"] = (
            COMPOSITE_EXAMPLE_METHODS.get((ns, method))
            if composite else method_example(ns, method, params))
        attempts = _attempt_kwargs_list(ns, method, params)
        # 三档（4.31.0）：
        #   1) 离线元数据面（note_codes 等 0 EC 随包表）→ test={"kind":"offline", rows}
        #   2) 本机计算面（eval 次数随数据变化/本地出图）→ test=null + test_note
        #   3) 其余（含 2~3 步定步数组合面）→ 捕获真实 eval payload 顺序回放
        if (ns, method) in _TEST_OFFLINE_FACES:
            entry["test"] = _offline_test_payload(ns, method)
        elif (ns, method) in _MULTI_EVAL_COMPOSITES or \
                (ns, method) in _TEST_OFFLINE_NOTES:
            entry["test"] = None
            note = _TEST_OFFLINE_NOTES.get((ns, method))
            if note:
                entry["test_note"] = note
        else:
            entry["test"] = _capture_eval_payload(ns, method, attempts)
            if entry["test"] is None and entry.get("example"):
                # 捕获失败（空桩下编译不出可用 payload）：诚实标注而不是静默留空，
                # 页面据此渲染「为什么测不了 + 可直接复制的示例」。
                entry["test_note"] = (
                    "本面无法离线编译出可回放的请求体（组合链路依赖前置查询结果）。"
                    "下方示例可直接复制运行。")
        return entry

    namespaces_out: list[dict] = []
    for title, nss in CHAPTERS:
        for ns in nss:
            rows = [r for r in FRIENDLY_INDEX if r[1] == ns]
            comp_methods = sorted(COMPOSITE_METHODS.get(ns, ()))
            if not rows and not comp_methods:
                continue
            # 数据域类别（market/fundamentals/disclosure/reference）：仅供 API.md
            # 附录域分组与前端筛选，**不再决定左树位置**（4.31.0 起左树认
            # chapter）。此前它直接决定站点分桶，调 FRIENDLY_INDEX 顺序会让整章
            # 静默漂移——这是「股东 38 面埋在最后一桶」的根因。
            cat = rows[0][0] if rows else next(
                (r[0] for r in FRIENDLY_INDEX if ns_chapter[r[1]] == title), "market")
            dom_id = ns_domain.get(ns)
            dom = domain_meta.get(dom_id) if dom_id else None
            node: dict = {
                "ns": ns,
                "cn": ns_title(ns),
                "chapter": title,
                "category": cat,
                "domain": dom_id,
                "domain_cn": dom.get("cn") if dom else None,
                "domain_description": (dom.get("description") or "") if dom else None,
                "domain_units": dom.get("units") or {} if dom else None,
                "interfaces": [_entry(ns, m, cn, underlying_fn(u), False)
                               for _, _, m, cn, u in rows],
                "composites": [_entry(ns, m, m, None, True) for m in comp_methods],
            }
            if comp_methods and COMPOSITE_EXAMPLES.get(ns):
                node["composite_examples"] = COMPOSITE_EXAMPLES[ns]
            namespaces_out.append(node)

    # 变体归组：DOC_META 里 page= 指向宿主的条目,挂到宿主页 variants
    by_key = {i["key"]: i for n in namespaces_out
              for i in (*n["interfaces"], *n["composites"])}
    for key, item in by_key.items():
        host_key = item.get("page")
        if not host_key:
            continue
        host = by_key.get(host_key)
        if host is None:
            raise AssertionError(f"DOC_META 变体 {key} 的宿主 {host_key} 不存在")
        host.setdefault("variants", []).append({
            "key": key, "variant": item.get("variant") or key,
            "desc": item["desc"], "params": item["params"],
        })
    # 宿主页自身也可能被标为变体（不可能：宿主必须 docs_visible）——防呆已由上方断言覆盖

    ifaces = [i for n in namespaces_out for i in (*n["interfaces"], *n["composites"])]
    visible = [i for i in ifaces if i["docs_visible"]]

    # 真实拍摄样本（tools/generate_api_pack_samples.py 联网产出；离线缺省）
    samples_doc = None
    if API_PACK_SAMPLES.is_file():
        samples_doc = json.loads(API_PACK_SAMPLES.read_text(encoding="utf-8"))
    sample_map = {s["key"]: s for s in (samples_doc or {}).get("samples") or []}
    sampled = 0
    sandbox_blocked: list[str] = []
    for i in ifaces:
        s = sample_map.get(i["key"])
        if s and "result" in s:  # result=None 也是真实响应（标的无该数据）
            i["sample"] = s
            sampled += 1
        elif s and s.get("sandbox_ready") is False:
            i["sandbox_ready"] = False
            if s.get("sandbox_reason"):
                i["sandbox_reason"] = s["sandbox_reason"]
            sandbox_blocked.append(f"{i['key']}({s.get('sandbox_reason') or 'blocked'})")
    if sandbox_blocked:
        print(
            f"[gen_api_docs] WARNING: {len(sandbox_blocked)} interface(s) marked sandbox_ready=false: "
            + ", ".join(sandbox_blocked),
            file=sys.stderr,
        )

    payload = {
        "schema_version": 2,
        "generated_by": "tools/gen_api_docs.py",
        "meta": {
            "core": len(FRIENDLY_INDEX),
            "composite": sum(len(n["composites"]) for n in namespaces_out),
            "docs_visible": len(visible),
            "variants": sum(1 for i in ifaces if i.get("page")),
            "domains": len(docs),
            # 4.31.0：站点左树改认章（chapter）——categories 由 CHAPTERS 派生
        # （key=章名，与 namespace.chapter 同值），不再用 4 值数据域 category
        # 做导航。数据域 category 仍保留在条目上（gen 内部排序与域 yaml 用）。
        "categories": [{"key": t, "cn": t} for t, _ in CHAPTERS],
            "test_ready": sum(1 for i in ifaces if i.get("test")),
            "sampled": sampled,
            "samples_provenance": (samples_doc or {}).get("provenance"),
        },
        "namespaces": namespaces_out,
    }
    body = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    size = len(body.encode("utf-8"))
    if size > API_PACK_BUDGET:
        raise AssertionError(f"api_pack {size}B 超预算 {API_PACK_BUDGET}B——"
                             "请收紧 ROW_CAP/TEXT_CAP/SAMPLE_ROW_CAP")
    return body


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    body = build()
    fields_body = build_fields_json()
    pack_body = build_api_pack()
    if args.check:
        bad = False
        if not OUT.is_file() or OUT.read_text(encoding="utf-8") != body:
            print("gen_api_docs drift: docs/API.md", file=sys.stderr)
            bad = True
        if not FIELDS_OUT.is_file() or FIELDS_OUT.read_text(encoding="utf-8") != fields_body:
            print("gen_api_docs drift: docs/fields.json", file=sys.stderr)
            bad = True
        if (not API_PACK_OUT.is_file()
                or API_PACK_OUT.read_text(encoding="utf-8") != pack_body):
            print("gen_api_docs drift: docs/api_pack.json", file=sys.stderr)
            bad = True
        if bad:
            return 1
        print("gen_api_docs ok")
        return 0
    OUT.write_text(body, encoding="utf-8")
    FIELDS_OUT.write_text(fields_body, encoding="utf-8")
    API_PACK_OUT.write_text(pack_body, encoding="utf-8")
    print(f"wrote {OUT.relative_to(REPO)} ({len(body)} bytes) + "
          f"{FIELDS_OUT.relative_to(REPO)} ({len(fields_body)} bytes) + "
          f"{API_PACK_OUT.relative_to(REPO)} ({len(pack_body)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
