#!/usr/bin/env python3
"""字段契约硬门禁：返回字段的命名 / 单位 / 时点 / 容器形状（CI 硬失败）。

规范见 ``docs/FIELD_CONVENTIONS.md``。数据源：目录 yaml（经 ``wmshare.load()``
合并后的 ``returns_shape``），覆盖 docs_visible 的成页接口（变体并入宿主页）。

规则（FAIL）：
  R1 字段 cn 非空（递归含 rows[].xxx）
  R2 数值字段单位可判定：money/share/ratio 类字段必须在 cn、函数 field_units
     （展示单位）或 units（换算 token）中给出单位
  R3 数组容器字段必须有行字段（items.fields）；标量数组与标量元组数组除外
  R4 含行情字段的接口，boundary/notes 必须声明时点（实时/EOD/交易日/收盘/盘中/as_of）
  R5 命名黑名单：price/value/data/info/pos；裸 close（cn 不含「收盘」）、
     裸 pct/percent/turnover/mv/position 仅限 allowlist 存量
  R6 派生字段（position/range_position/quantile/percentile）必须有锚点字段
     （high/low/window_high/window_low）或在 boundary 说明公式

存量允许清单：``tools/field_spec_allowlist.json``（{``ns.method.field``: 原因}）。
清单只降不增：新增违规一律失败；清单条目消失不算错（提示可清理）。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ALLOWLIST = REPO / "tools" / "field_spec_allowlist.json"

_sys_inv_index: dict[str, dict] | None = None


def _inv_shape(name: str) -> dict:
    """inventory 生成物的 returns_shape（shape_ref: inventory 接口的实际字段源）。

    shape_ref 接口（kline.query_bars/board.limit_pool/fx 族等 27 个）在目录里
    只留引用、加载后 returns_shape 无字段——此前整类接口绕过 R1–R6 校验。
    这里跟随引用到 extract_from_scripts 的生成物取真实字段。
    """
    global _sys_inv_index
    if _sys_inv_index is None:
        _sys_inv_index = {}
        inv_path = REPO / "src" / "wmshare" / "_catalog" / "generated" / "inventory.json"
        if inv_path.is_file():
            inv = json.loads(inv_path.read_text(encoding="utf-8"))

            def _walk(o: object) -> None:
                if isinstance(o, dict):
                    n = o.get("name")
                    if isinstance(n, str) and isinstance(o.get("returns_shape"), dict):
                        _sys_inv_index[n] = o["returns_shape"]
                    for v in o.values():
                        _walk(v)
                elif isinstance(o, list):
                    for v in o:
                        _walk(v)

            _walk(inv)
    return _sys_inv_index.get(name) or {}

sys.path.insert(0, str(REPO / "src"))
import wmshare  # noqa: E402
from wmshare.api import FRIENDLY_INDEX  # noqa: E402

# 门面 (ns, method) → 目录函数名（kline.bars ↔ kline.query_bars）
UNDERLYING = {(ns, method): u for _c, ns, method, _cn, u in FRIENDLY_INDEX}

NUMERIC = {"float", "float64", "int", "int64", "number", "double"}
MONEY_WORDS = ("amount", "amt", "mv", "value", "balance", "net", "buy", "sell",
               "income", "profit", "revenue", "cost", "cash", "asset", "liab",
               "bonus", "dividend", "money", "cap", "price", "close", "open", "high", "low")
SHARE_WORDS = ("volume", "vol", "share", "shares", "num", "qty", "seat", "strk", "streak")
RATIO_WORDS = ("rate", "ratio", "pct", "percent", "position", "quantile", "percentile")
UNIT_TOKENS = ("元", "亿元", "美元", "港元", "人民币", "本币", "披露币",
               "股", "手", "倍", "天", "日", "年", "月", "小数", "%", "百分",
               "点", "张", "份", "秒", "分钟", "个", "家", "条", "期", "次",
               "板", "户", "笔", "克", "千克", "吨", "人",
               "0–1", "0-1", "0~1")
BLACKLIST = {"price", "value", "data", "info", "pos"}
DEPRECATED_NAMES = {"close", "pct", "percent", "turnover", "mv", "position"}
DERIVED = {"position", "range_position", "quantile", "percentile"}
ANCHORS = {"high", "low", "window_high", "window_low"}
QUOTE_FIELDS = {"last_price", "close", "open", "high", "low", "pct_chg", "pct",
                "percent", "amount", "turnover_rate", "turnover", "volume", "mv",
                "total_mv", "float_mv"}
CONTAINER_NAMES = {"rows", "items", "bars", "series", "data", "list", "records",
                   "details", "members", "events", "points"}
# 「收盘」收紧为复合词：裸词会因子串命中「前收盘」造成假阳性
# （stocks.limit_prices 活例），不再把「前收盘」当 EOD 声明。
TIMEPOINT_WORDS = ("实时", "EOD", "交易日", "收盘后", "收盘价",
                   "收盘口径", "盘中", "as_of", "asof")


def _iter_fields(fields, prefix=""):
    """遍历目录 returns_shape 字段（yaml 口径：嵌套在 field.items.fields）。"""
    for f in fields or []:
        name = str(f.get("name") or "")
        yield f"{prefix}{name}", f
        kids = (f.get("items") or {}).get("fields") if isinstance(f.get("items"), dict) else None
        yield from _iter_fields(kids, f"{prefix}{name}[].")


def _has_unit(field: dict, name: str, units: dict,
              field_units: dict | None = None) -> bool:
    cn = str(field.get("cn") or "")
    if any(t in cn for t in UNIT_TOKENS):
        return True
    if "单位见" in cn or "单位随" in cn:
        return True  # 单位指向可判定来源（如 fred.series_meta.units / unit 字段）
    if any(w in cn for w in ("别名", "deprecated", "旧名")):
        return True  # 旧名别名沿用 canonical 字段的单位说明
    leaf = name.split(".")[-1]
    return leaf in (units or {}) or leaf in (field_units or {})


def _is_money_like(name: str) -> bool:
    n = name.lower()
    return any(w in n for w in MONEY_WORDS) and not any(w in n for w in RATIO_WORDS)


def _is_share_like(name: str) -> bool:
    n = name.lower()
    return any(w in n for w in SHARE_WORDS) and not any(w in n for w in RATIO_WORDS)


def _is_ratio_like(name: str) -> bool:
    n = name.lower()
    return any(w in n for w in RATIO_WORDS)


def _visible_functions(cat) -> list[dict]:
    """docs_visible 成页接口（与站点一致：FRIENDLY_INDEX 口径由 api_pack 提供）。"""
    pack_path = REPO / "docs" / "api_pack.json"
    if not pack_path.is_file():
        print("FAIL: docs/api_pack.json 缺失（先跑 gen_api_docs.py）")
        sys.exit(1)
    pack = json.loads(pack_path.read_text(encoding="utf-8"))
    out = []
    for ns in pack.get("namespaces") or []:
        for e in ns.get("interfaces") or []:
            if e.get("docs_visible"):
                out.append(e)
        for e in ns.get("composites") or []:
            if e.get("docs_visible"):
                out.append(e)
    return out


def _resolve_fields(cat, e: dict, underlying: str | None, fd: dict) -> list:
    """接口的行字段源：目录 returns_shape → 空（shape_ref: inventory）时跟随生成物。"""
    sh = (fd.get("returns_shape") or {})
    top = sh.get("items") if isinstance(sh.get("items"), dict) else sh
    fields = (top or {}).get("fields") or []
    if not fields and underlying:
        # shape_ref 接口（kline.query_bars/board.limit_pool/fx 族等）目录里只留
        # 引用，加载后无字段——此前整类绕过 R1–R6；underlying 带变体后缀
        # （如 kline.query_bars[_adj]），剥离后查 inventory。
        sh2 = _inv_shape(str(underlying).split("[")[0])
        top2 = sh2.get("items") if isinstance(sh2.get("items"), dict) else sh2
        fields = (top2 or {}).get("fields") or []
    if not fields:
        # 4.26.0 组合面（无目录 underlying）：字段契约由 gen 落在 api_pack
        # entry["returns"]["fields"]（DOC_SPEC returns_shape 料源）——组合面
        # 由此进入锚点/字段门禁，与核心接口同合同。api_pack 行结构只带
        # desc（站点消费口径），此处递归归一为门禁用的 cn。
        # 2026-12-17 去 `and not underlying` 限定：B 类「组合接口（…）」
        # FRIENDLY_INDEX 行（screener.query/index.members_history/
        # stocks.limit_price_history/valuation.hist_stats）第 5 列是自由文本，
        #UNDERLYING 存原字符串为真值、第二分支必落空——原条件使第三分支对
        # 它们永不触发，声明写得再满也出不了 R7 账（黑洞）。去掉限定后仅
        # 这 4 行新增读本分支（其 api_pack fields 声明前为空、无行为变化）；
        # 有真 underlying 的面第一/二分支已取到字段，不受影响。
        def _with_cn(f: dict) -> dict:
            out = dict(f, cn=f.get("cn") or f.get("desc") or "")
            items = f.get("items")
            if isinstance(items, dict) and items.get("fields"):
                out["items"] = dict(items, fields=[_with_cn(k) for k in items["fields"]])
            return out
        fields = [_with_cn(f) for f in ((e.get("returns") or {}).get("fields") or [])]
    return fields


def main() -> int:
    cat = wmshare.load()
    entries = _visible_functions(cat)
    allow = json.loads(ALLOWLIST.read_text(encoding="utf-8")) if ALLOWLIST.is_file() else {}
    fails: list[str] = []
    warns: list[str] = []
    used_allow: set[str] = set()

    for e in entries:
        key = e["key"]
        underlying = UNDERLYING.get((e.get("ns"), e.get("method")))
        # 变体后缀（kline.query_bars[_adj]）不是目录函数名：剥离后再查，
        # 否则 units/boundary/field_units 全丢，整类字段被误判缺声明。
        lookup = str(underlying).split("[")[0] if underlying else underlying
        try:
            fd = cat.function(lookup) if lookup else {}
        except Exception:
            fd = {}
        fields = _resolve_fields(cat, e, underlying, fd)
        units = fd.get("units") or {}
        field_units = fd.get("field_units") or {}
        boundary = str((fd.get("boundary") or "")) or str(e.get("boundary") or "")
        notes = " ".join(str(x) for x in (fd.get("notes") or e.get("notes") or []))
        text = f"{boundary} {notes} {(e.get('returns') or {}).get('desc') or ''}"

        field_names = {p.split("[")[-1].split(".")[-1] for p, _ in _iter_fields(fields)}
        has_quote = bool(field_names & QUOTE_FIELDS)

        if has_quote and not any(w in text for w in TIMEPOINT_WORDS):
            _issue(fails, warns, allow, used_allow, key, "<interface>",
                   "R4 时点未声明（boundary/notes 无 实时/EOD/交易日/收盘/盘中/as_of）")

        for path, f in _iter_fields(fields):
            leaf = path.split("[")[-1].split(".")[-1]
            cn = str(f.get("cn") or "").strip()
            ftype = str(f.get("type") or "")
            # R1
            if not cn:
                _issue(fails, warns, allow, used_allow, key, path, "R1 字段说明（cn）为空")
            # R2
            if ftype in NUMERIC and not _has_unit(f, leaf, units, field_units):
                cat_kind = "money" if _is_money_like(leaf) else (
                    "share" if _is_share_like(leaf) else (
                        "ratio" if _is_ratio_like(leaf) else ""))
                if cat_kind:
                    _issue(fails, warns, allow, used_allow, key, path,
                           f"R2 {cat_kind} 类字段缺单位口径（cn 无单位词且 units 未声明）")
            # R3
            if ftype == "array":
                items = f.get("items") if isinstance(f.get("items"), dict) else {}
                nested = items.get("fields") or f.get("fields")
                # 标量数组豁免；items.type=array 是「标量元组数组」
                # （如 index.trend base/med 的 [[date, value], ...]），同样无行字段可声明。
                scalar_items = str(items.get("type") or "") in {"string", "float", "int", "bool",
                                                                 "float64", "int64", "number",
                                                                 "array"}
                if not nested and not scalar_items:
                    if leaf in CONTAINER_NAMES or items:
                        _issue(fails, warns, allow, used_allow, key, path,
                               "R3 数组容器缺行字段说明（items.fields）")
            # R5
            if leaf in BLACKLIST:
                # `data` 是统一信封协议键；有子字段/runtime 声明时语义自明，
                # 不按裸名拦截。裸标量 data（无结构）仍走 allowlist/FAIL。
                if leaf == "data" and (
                    f.get("fields")
                    or (isinstance(f.get("items"), dict) and f["items"].get("fields"))
                    or f.get("runtime")
                ):
                    pass
                else:
                    _issue(fails, warns, allow, used_allow, key, path,
                           f"R5 禁用裸字段名 {leaf!r}（语义不明；见 FIELD_CONVENTIONS §1）")
            elif leaf in DEPRECATED_NAMES:
                if leaf == "close" and "收盘" in cn:
                    pass  # 确为收盘价的 close 合规
                elif any(w in cn for w in ("别名", "deprecated", "旧名")):
                    pass  # 显式登记的 deprecated 别名（COMPATIBILITY）合规
                else:
                    _issue(fails, warns, allow, used_allow, key, path,
                           f"R5 旧名 {leaf!r} 未标 deprecated 别名（新接口应使用 canonical 名）")

        # R6 派生字段锚点
        for path, _f in _iter_fields(fields):
            leaf = path.split("[")[-1].split(".")[-1]
            if leaf in DERIVED:
                if not (field_names & ANCHORS) and not any(
                        w in f"{boundary} {notes}" for w in ("分母", "区间", "除以", "公式", "÷")):
                    _issue(fails, warns, allow, used_allow, key, path,
                           "R6 派生比值缺锚点字段（high/low/window_high/window_low）或公式说明")

        # R9/R10/R11（4.36.0）：规范承诺了但此前零实现的机器可判规则。
        # 三条都基于**实拍样本**判定（零联网），因此只对有样本的面生效。
        sample = e.get("sample") or {}
        _check_sample_rules(key, sample, field_names, text, fails, warns, allow, used_allow)

    stale = sorted(set(allow) - used_allow)
    print(f"docs_visible 接口 {len(entries)}：FAIL {len(fails)} / WARN {len(warns)} / "
          f"allowlist 命中 {len(used_allow)} / 可清理 {len(stale)}")
    for line in fails + warns:
        print("  " + line)
    if stale:
        print("  （allowlist 中以下条目已不再违规，可删除）")
        for s in stale[:20]:
            print("    - " + s)
    if fails:
        print("field spec INVALID")
        return 1
    print("field spec valid")
    return 0


def _issue(fails, warns, allow, used_allow, key, path, msg) -> None:
    full = f"{key}.{path}"
    reason = allow.get(full)
    if reason:
        used_allow.add(full)
        warns.append(f"ALLOW {full}: {msg}")
    else:
        fails.append(f"FAIL {full}: {msg}")


# ---- R9/R10/R11（4.36.0）：FIELD_CONVENTIONS 承诺过但此前零实现的机器规则 ----

_ISO10 = re.compile(r"^\d{4}-\d{2}-\d{2}$")
#: R10 实时价自述词——只有**正向断言自己是实时价**才算自述。
#: 反例（都是误报源，实测过的真实写法）：
#:   「盘中=上一交易日收盘 bar」                     —— 说明盘中拿的是收盘价
#:   「要盘中实时价用 cli.kline.live」                —— 指向别的接口
#:   「盘中实时价走 cli.kline.live」                  —— 同上
#:   「交易日 EOD 收盘后按交易所规则计算（非盘中实时）」—— 明确否定
LIVE_PRICE_PHRASES = ("实时价", "当日实时价", "盘中实时快照", "盘中实时价")
_LIVE_NEGATIONS = ("非盘中", "不是实时", "非实时", "不提供实时")
#: 「指向别的接口」形态：短语后紧跟「用/走 + 接口名」即为边界指引而非自述。
_LIVE_POINTER_RE = re.compile(
    r"(?:实时价|盘中实时价|盘中最新价)\s*(?:用|走)\s*(?:cli\.|query|kline\.)")


def _declares_live_price(text: str) -> bool:
    """接口是否**正向**自述提供实时价（排除否定式与指向别处的提及）。

    「盘中实时价走 cli.kline.live」这类写法是**边界指引**（告诉用户该用谁），
    不是本接口的自述——它是实测中最常见的误报源，必须剔除。
    """
    if any(neg in text for neg in _LIVE_NEGATIONS):
        return False
    # 命中「实时价…用/走 cli.*」形态 → 是指向语，不算自述
    if _LIVE_POINTER_RE.search(text):
        return False
    return any(phrase in text for phrase in LIVE_PRICE_PHRASES)


def _check_sample_rules(key: str, sample: dict, field_names: set[str], text: str,
                        fails: list[str], warns: list[str], allow: dict,
                        used_allow: set[str]) -> None:
    """R9/R10/R11：基于实拍样本的机器判定（零联网）。

    FIELD_CONVENTIONS §2 承诺的三条规则此前**只有散文没有实现**——规范
    「写了但没人查」等于给出一份虚假的保证。三条都需要真实样本才能判定，
    故按 sample 存在与否短路（无样本面由 examples 门禁 E7 另行拦）。
    """
    result = sample.get("result")
    captured = str(sample.get("captured_at") or "")
    if not isinstance(result, dict) or not captured:
        return

    # R9：信封 as_of 非空时必须是合法 ISO 日期且不晚于拍摄日。
    # 规范原文：「EOD 接口 as_of 必须等于最近交易日」——交易日历比较需要联网，
    # 静态门禁退一档做「合法性 + 不许未来日期」：**未来 as_of 一定是错的**
    # （要么伪造、要么把预测/到期日误当时点），空串冒充由 R8 棘轮另行看住。
    as_of = result.get("as_of")
    if isinstance(as_of, str) and as_of.strip():
        if not _ISO10.match(as_of):
            _issue(fails, warns, allow, used_allow, key, "as_of",
                   f"R9 as_of 不是 YYYY-MM-DD（值 {as_of!r}）")
        elif as_of > captured:
            _issue(fails, warns, allow, used_allow, key, "as_of",
                   f"R9 as_of={as_of} 晚于拍摄日 {captured}（未来日期不是数据截止日）")

    # R10：接口**正向自述提供实时价**时，价格类字段不得仍叫 close/open/high/low。
    # 规范原文：「实时字段必须带 last_ 前缀；说明写『盘中实时；收盘后=当日收盘』」。
    # 判据收窄到正向短语（见 _declares_live_price）——只提「盘中」不算自述，
    # 否则「要盘中最新价用 cli.kline.live」这类**指向其他接口**的边界句会被误判。
    if _declares_live_price(text):
        live_semantic = field_names & {"close", "open", "high", "low"}
        if live_semantic and "last_price" not in field_names:
            _issue(fails, warns, allow, used_allow, key, "<interface>",
                   f"R10 自述提供实时价的接口给了收盘口径字段 {sorted(live_semantic)}，"
                   "但无 last_price（实时价须带 last_ 前缀）")

    # R11：分页模板自洽（FIELD_CONVENTIONS §3）。
    # 规范原文：`{ok, as_of, data:{total,page,size,pages,rows}}`，
    # `pages=ceil(total/size)`，`page` 从 1 起。只校验**同时给了 total 与
    # pages/size 的**信封——只给 total 没给分页键的面不算分页面。
    data = result.get("data")
    if isinstance(data, dict) and isinstance(data.get("total"), int):
        total = data["total"]
        page, size, pages = data.get("page"), data.get("size"), data.get("pages")
        if pages is None or size is None:
            _issue(fails, warns, allow, used_allow, key, "data.pages",
                   "R11 信封给了 data.total 但缺 data.pages/data.size（分页模板不完整）")
        else:
            if not isinstance(size, int) or size <= 0:
                _issue(fails, warns, allow, used_allow, key, "data.size",
                       f"R11 data.size 非正整数（值 {size!r}）")
            elif isinstance(pages, int) and pages != -(-total // size):
                _issue(fails, warns, allow, used_allow, key, "data.pages",
                       f"R11 pages={pages} ≠ ceil(total/size)=ceil({total}/{size})="
                       f"{-(-total // size)}")
            if isinstance(page, int) and page < 1:
                _issue(fails, warns, allow, used_allow, key, "data.page",
                       f"R11 data.page 必须从 1 起（值 {page}）")


if __name__ == "__main__":
    sys.exit(main())
