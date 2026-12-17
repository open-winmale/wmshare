"""三大报表/主要指标/财报附注/会计政策的读取脚本构建。

三表默认路径（4.25+）走 ``build_statement_call_xs``：客户端只发
``ARGS(..., xs.call("sys/statements/read.xs"))``，由平台 ``sys`` 脚本在
trusted catalog 求值域内读取 ``fin_*`` 宽表并透视，外部不再直接发
``store.query``。旧 ``build_statement_xs`` / ``build_statement_both_xs``
保留作离线回放/兼容参考：一次 ``store.query(window)`` 取回全部期次文档，
年/季档过滤后按「披露科目原文 × 期次」透视成行式
（``{"k", "cn", "vals": {期次: 值}}``, 期降序，n 截断）。数据源 =
fin_income / fin_balance / fin_cashflow / fin_indicator 宽表（cn/hk/us
全市场，季度粒度、披露原币）；``cn`` 中文名由 SDK 门面按注册表回填
（4.32.0 起，未登记科目保持键名回显）。

附注/会计政策部分（cn 限）：附注走 ``sys/rptdom`` 域函数
（``note_index``/``notes_for``，目录键 + 中文名双匹配、period 缺省在脚本
内解析最新期）；会计政策以 ``ARGS`` + ``xs.call`` 转调专业版
「经营分析·会计政策」页读面（assets/pages/cn/company/会计政策/read.xs）
——2026-12-09 起原始库对用户面封闭，SDK 不再内联直读提取库。
"""

from __future__ import annotations

import json
import re

_MAX_PERIODS = 12
"""期数上限，与专业版前端默认窗口（n=12）对齐。"""

_META_COLS = (
    "CreatedAt", "UpdatedAt", "catalog", "midx", "monthNum", "orgCode",
    "orgType", "orgTypeName", "quoteName", "report", "samplingTs",
    "samplingType", "samplingName", "samplingStart", "securityCode",
    "securityNameAbbr", "settleDate", "statuses", "symbol", "tip",
    "secucode", "accountingStandard",
    "exchange", "fiscalYear", "annual", "sampling",
    "opinionType", "samplingEnd", "reportDate",
    "reportType", "reportDateName", "listingState", "securityTypeCode",
)
"""宽表簿记列（非科目行），透视时剔除。

2026-12-17 移出 updateDate/noticeDate/currency/currencyName：与上游
sys/statements/read.xs 同步——三表面的公告日/更新日与披露币种是 PIT
消费锚，透出为 meta 行；annual/sampling/reportDate 等期间轴键保留剔除。
"""


_CN_EXCH_CODE = re.compile(r"^(sh|sz|bj)\.?(\d{6})$", re.IGNORECASE)
_CN_CODE_EXCH = re.compile(r"^(\d{6})\.(sh|ss|sz|bj)$", re.IGNORECASE)


def cn_index_code(symbol: str) -> str:
    """识别无歧义的 A 股指数交易所写法，返回 6 位裸码；个股/歧义码返回 ""。

    只认「交易所 + 指数号段」组合：``SH000xxx`` / ``SZ399xxx`` / ``BJ899xxx``
    （含 ``SH.000001``、``000001.SH`` 变体）。``600519.SH``（贵州茅台）、
    ``000001.SZ``（平安银行）等个股写法不在此列；裸 ``000001`` 因同时是
    上证指数与平安银行，仍按股票处理。
    """
    s = str(symbol or "").strip()
    m = _CN_EXCH_CODE.match(s)
    if m:
        exch, code = m.group(1).upper(), m.group(2)
    else:
        m = _CN_CODE_EXCH.match(s)
        if not m:
            return ""
        code, exch = m.group(1), m.group(2).upper()
        if exch == "SS":
            exch = "SH"
    if exch == "SH" and code.startswith("000"):
        return code
    if exch == "SZ" and code.startswith("399"):
        return code
    if exch == "BJ" and code.startswith("899"):
        return code
    return ""


def infer_market(symbol: str) -> str:
    """按代码形态推市场：交易所标记/6 位数字=cn、5 位数字=hk、其余=us。

    4.37.1 修正：``SH000001`` / ``000001.SH`` 这类交易所标记的 A 股指数代码
    此前按「非纯数字 → 美股」误判，网关读 body.market=us 后报
    ``market mismatch for 000001: request=us registry=MARKET_CN``。
    """
    s = str(symbol or "").strip()
    if cn_index_code(s):
        return "cn"
    low = s.lower()
    if low.startswith(("sh.", "sz.", "bj.", "cn.")) or low.endswith((".sh", ".ss", ".sz", ".bj")):
        return "cn"
    if low.startswith("hk.") or low.endswith(".hk"):
        return "hk"
    if low.startswith("us."):
        return "us"
    if low.endswith(".index"):
        # 6 位数字基码（000001.INDEX 等）是 A 股指数；.INX.INDEX 等点前缀码走 us。
        base = low[:-6]
        return "cn" if base.isdigit() and len(base) == 6 else "us"
    if low.isdigit():
        return "cn" if len(low) == 6 else "hk"
    return "us"


def _cn_map_lines(cn_map: dict[str, str] | None) -> list[str]:
    """科目键 → 中文名的 XS 字面量行（保留给离线/回放路径的旧透视模板）。

    4.32.0 起主路径是 ``build_statement_call_xs``（平台脚本读取），中文名
    改在 SDK 响应后处理侧注入（``api._apply_statement_cn``）——平台脚本产出
    的 ``cn`` 仍是键名回显，SDK 用注册表把它换成真中文名。本函数只服务
    ``build_statement_xs``/``build_statement_both_xs`` 的离线回放参考实现。
    """
    if not cn_map:
        return ["CN := {}"]
    pairs = ", ".join(
        f'{_xs_str(k)}: {_xs_str(v)}' for k, v in sorted(cn_map.items()) if v)
    return [f"CN := {{{pairs}}}"]


def _xs_str(s: str) -> str:
    """Python 串 → XS 双引号字面量（转义反斜杠与双引号）。"""
    return '"' + str(s).replace('\\', '\\\\').replace('"', '\\"') + '"'


def build_statement_call_xs(statement: str, symbol: str, years: int, period: str) -> list[str]:
    """生成调用平台 ``sys/statements/read.xs`` 的 XS 行。

    这是 4.25 起的默认路径：外部 SDK 不再直接发 ``store.query``，
    而是把参数交给平台脚本，由 trusted catalog 求值域读取。
    平台脚本返回 ``{ok, annual[], quarter[], source}``。
    """
    stmt = str(statement).strip().lower()
    # SDK API uses plural `indicators`; platform script uses singular `indicator`.
    stmt = {"indicators": "indicator"}.get(stmt, stmt)
    payload = {
        "symbol": str(symbol).strip(),
        "statement": stmt,
        "years": max(1, int(years)),
        "period": str(period).strip().lower(),
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(", ", ": "))
    return [f'return ARGS({body}, xs.call("sys/statements/read.xs"))']


def build_statement_xs(catalog: str, symbol: str, years: int, period: str,
                       cn_map: dict[str, str] | None = None) -> list[str]:
    """生成一次窗口批量读取 + 透视的 XS 行列表。

    ``catalog`` 为宽表 store 名（fin.income 等）；``period="annual"`` 只留
    Q4 年报档（vals 键=纯年份），``"quarter"`` 为季报全档（键=``2026-Q1``）；
    ``years`` 为期数（1..12），文档不足时按实际返回（缺期不填补）。
    ``cn_map`` 科目键→中文名（4.31.0）：给了就产出真中文 ``cn`` 列，未命中
    的列回落键名本身。
    """
    years = max(1, min(int(years), _MAX_PERIODS))
    sym = str(symbol).strip()
    q_cap = max(8, min(years * (1 if period == "quarter" else 4), 200))
    meta_pairs = ", ".join(f'"{c}": 1' for c in _META_COLS)
    lines = [
        f'sym := "{sym}"',
        "key := quote.market(sym) + \".\" + sym",
        *_cn_map_lines(cn_map),
        f'docs := DEFAULT(store.query("{catalog}", key, {q_cap}, '
        '{"window": true, "samplingtype": samplingtype.Quarter}), [])',
        "kept := []",
        "for _, d := range docs {",
        f'  if "{period}" == "annual" && STRING(DEFAULT(d.sampling, "Q4")) != "Q4" {{',
        "    continue",
        "  }",
        "  kept = kept.append(d)",
        "}",
        # 新→旧排序（annual+sampling 拼串比较，等长档位字符串序即时间序）
        "for i := 0; i < LEN(kept); i++ {",
        "  for j := i + 1; j < LEN(kept); j++ {",
        '    ki := STRING(DEFAULT(kept[i].annual, 0)) + STRING(DEFAULT(kept[i].sampling, "Q4"))',
        '    kj := STRING(DEFAULT(kept[j].annual, 0)) + STRING(DEFAULT(kept[j].sampling, "Q4"))',
        "    if ki < kj {",
        "      tmp := kept[i]",
        "      kept[i] = kept[j]",
        "      kept[j] = tmp",
        "    }",
        "  }",
        "}",
        f"if LEN(kept) > {years} {{",
        "    kept2 := []",
        f"    for t := 0; t < {years}; t++ {{",
        "        kept2 = kept2.append(kept[t])",
        "    }",
        "    kept = kept2",
        "}",
        f"META := {{{meta_pairs}}}",
        "out := []",
        "if LEN(kept) > 0 {",
        "  for _, col := range KEYS(kept[0]) {",
        "    c := STRING(col)",
        '    if !ISNIL(META[c]) {',
        "      continue",
        "    }",
        "    vals := {}",
        "    for _, d := range kept {",
        '      y := STRING(DEFAULT(d.annual, ""))',
        '      q := STRING(DEFAULT(d.sampling, "Q4"))',
        f'      kY := IF("{period}" == "annual", y, y + ":" + q)',
        "      v := DEFAULT(d[c], nil)",
        "      if !ISNIL(v) {",
        "        vals[kY] = v",
        "      }",
        "    }",
        "    if LEN(vals) == 0 {",
        "      continue",
        "    }",
        '    cn := DEFAULT(CN[c], c)',
        '    out = out.append({"k": c, "cn": cn, "vals": vals})',
        "  }",
        "}",
        "return out",
    ]
    return lines


def build_statement_both_xs(catalog: str, symbol: str, years: int,
                            cn_map: dict[str, str] | None = None) -> list[str]:
    """生成双视图（annual+quarter）单次窗口读取的 XS 行列表（4.9.0）。

    单次 ``store.query`` 拉 ``years*4`` 个季度文档，脚本内双透视一次返回
    ``{"annual": 行数组, "quarter": 行数组}``：annual 视图只留 Q4 档
    （vals 键=纯年份，≤years 个年份），quarter 视图取最新 ``years`` 个季档
    （键=``年:Q季``）。语义与分别调 ``period="annual"``/``"quarter"`` 等价。
    ``cn_map`` 同 :func:`build_statement_xs`（4.31.0 起注入真中文名）。

    为什么要合并：宽表是季度粒度，quarter 档拉的文档是 annual 档的真子集——
    两次调用是同一批文档付两遍 底层读取成本（实测约占单表财报成本 1/4）。
    annual/quarter 单视图模板（:func:`build_statement_xs`）保持不变，双视图
    只在新入口生效。
    """
    years = max(1, min(int(years), _MAX_PERIODS))
    sym = str(symbol).strip()
    q_cap = max(8, min(years * 4, 200))
    meta_pairs = ", ".join(f'"{c}": 1' for c in _META_COLS)
    lines = [
        f'sym := "{sym}"',
        "key := quote.market(sym) + \".\" + sym",
        *_cn_map_lines(cn_map),
        f'docs := DEFAULT(store.query("{catalog}", key, {q_cap}, '
        '{"window": true, "samplingtype": samplingtype.Quarter}), [])',
        "kept := []",
        "for _, d := range docs {",
        "  kept = kept.append(d)",
        "}",
        # 新→旧排序（annual+sampling 拼串比较，等长档位字符串序即时间序）
        "for i := 0; i < LEN(kept); i++ {",
        "  for j := i + 1; j < LEN(kept); j++ {",
        '    ki := STRING(DEFAULT(kept[i].annual, 0)) + STRING(DEFAULT(kept[i].sampling, "Q4"))',
        '    kj := STRING(DEFAULT(kept[j].annual, 0)) + STRING(DEFAULT(kept[j].sampling, "Q4"))',
        "    if ki < kj {",
        "      tmp := kept[i]",
        "      kept[i] = kept[j]",
        "      kept[j] = tmp",
        "    }",
        "  }",
        "}",
        f"if LEN(kept) > {years * 4} {{",
        "    kept2 := []",
        f"    for t := 0; t < {years * 4}; t++ {{",
        "        kept2 = kept2.append(kept[t])",
        "    }",
        "    kept = kept2",
        "}",
        # quarter 视图只取最新 years 个季档（与单视图 quarter 的 years 语义对齐）
        "keptq := kept",
        f"if LEN(kept) > {years} {{",
        "    keptq2 := []",
        f"    for t := 0; t < {years}; t++ {{",
        "        keptq2 = keptq2.append(kept[t])",
        "    }",
        "    keptq = keptq2",
        "}",
        f"META := {{{meta_pairs}}}",
        'out := {"annual": [], "quarter": []}',
        "if LEN(kept) > 0 {",
        "  for _, col := range KEYS(kept[0]) {",
        "    c := STRING(col)",
        '    if !ISNIL(META[c]) {',
        "      continue",
        "    }",
        "    valsA := {}",
        "    valsQ := {}",
        "    for _, d := range kept {",
        '      y := STRING(DEFAULT(d.annual, ""))',
        '      q := STRING(DEFAULT(d.sampling, "Q4"))',
        "      v := DEFAULT(d[c], nil)",
        "      if ISNIL(v) {",
        "        continue",
        "      }",
        '      if q == "Q4" {',
        "        valsA[y] = v",
        "      }",
        "    }",
        "    for _, d := range keptq {",
        '      y := STRING(DEFAULT(d.annual, ""))',
        '      q := STRING(DEFAULT(d.sampling, "Q4"))',
        "      v := DEFAULT(d[c], nil)",
        "      if ISNIL(v) {",
        "        continue",
        "      }",
        '      valsQ[y + ":" + q] = v',
        "    }",
        "    cn := DEFAULT(CN[c], c)",
        "    if LEN(valsA) > 0 {",
        '      out["annual"] = out["annual"].append({"k": c, "cn": cn, "vals": valsA})',
        "    }",
        "    if LEN(valsQ) > 0 {",
        '      out["quarter"] = out["quarter"].append({"k": c, "cn": cn, "vals": valsQ})',
        "    }",
        "  }",
        "}",
        "return out",
    ]
    return lines


# ---- 财报附注（cn；上游 sys/rptdom 域）与会计政策（cn；专业版页读面转调） ----


def build_notes_xs(symbol: str, code: str, period: str = "") -> list[str]:
    """生成附注明细点查的 XS 行列表（A 股）。

    ``xs.require("sys/rptdom/init.xs")`` 后先做科目双匹配（目录键直认，
    对不上再扫目录中文名——skill 门面同款语义），再取附注明细；``period``
    缺省（空串）时按「候选期点查」策略（2026-12-09 降本、4.26.0 砍兜底）：
    候选期（构建期按当天日期写入的最近 4 个法定报告期）逐个点查
    ``notes_for``（每次 ≈1.4 万 EC），全部 miss 即诚实 ``found=false`` +
    ``hint`` 指引（显式传 period 点更早期次 / notes_index 摸底覆盖）——
    **不再回落 ``rptdom.note_index`` 全量扫描**（冷 ≈29.5 万 EC，旧兜底
    已删）。单次求值零额外往返。返回
    ``{found, code, cn, period, source, sections[, hint]}``（found=sections
    非空；source 为平台提取车道标识，值以返回为准）。
    """
    sym = str(symbol).strip()
    # 科目输入兼容指标码写法（$MFNS）——skill 门面 statements_note_key 同款剥 $
    key_raw = str(code).strip().lstrip("$").replace('"', "").replace("\\", "")
    want = str(period or "").strip().replace('"', "").replace("\\", "")
    # 用户传 YYYYMMDD 紧凑形归一为 ISO（旧实现 8 位形会误走缺省期解析路径）
    if len(want) == 8 and want.isdigit():
        want = f"{want[:4]}-{want[4:6]}-{want[6:8]}"
    # 候选期（构建期固化为字面量；年报以完整披露年度计，半年报取当年/上年）
    from datetime import date as _date
    _y = _date.today().year
    candidates = [f"{_y - 1}-12-31", f"{_y}-06-30", f"{_y - 2}-12-31", f"{_y - 1}-06-30"]
    cand_literal = "[" + ", ".join(f'"{c}"' for c in candidates) + "]"
    return [
        'xs.require("sys/rptdom/init.xs")',
        f'sym := "{sym}"',
        f'raw := TRIM(STRING("{key_raw}"))',
        "book := DEFAULT(rptdom.NOTE_BY_CODE, {})",
        "key := raw",
        "if !HAS(book, key) {",
        "  for _, c := range KEYS(book) {",
        '    if STRING(DEFAULT(DEFAULT(book[c], {})["cn"], "")) == raw {',
        "      key = c",
        "    }",
        "  }",
        "}",
        'res := {"found": false, "code": key, "cn": "", "period": "",'
        ' "source": "", "sections": [], "hint": "科目目录无此 code：用'
        ' statements.note_codes() 查 53 码目录，或直接传科目中文名"}',
        'if key != "" && HAS(book, key) {',
        f'  want := "{want}"',
        "  card := nil",
        "  if LEN(want) >= 10 {",
        "    card = rptdom.notes_for(sym, key, SUBSTR(STRING(want), 0, 10))",
        "  } else {",
        "    # 缺省期解析（2026-12-09 降本）：候选期逐个点查（每次 ≈1.4 万 EC），",
        "    # 全 miss 才保底跑一次 note_index 全量扫描（≈68 万 EC）——语义与",
        "    # 旧实现一致（找到真实最新有货期），命中路径降本 10-40 倍。",
        f"    for _, cp in {cand_literal} {{",
        "      c := rptdom.notes_for(sym, key, STRING(cp))",
        "      if LEN(DEFAULT(c[\"sections\"], [])) > 0 {",
        "        card = c",
        "        break",
        "      }",
        "    }",
        "    if ISNIL(card) {",
        "      # 4.26.0 起不再回落 note_index 全量扫描（冷 ≈29.5 万 EC）——候选",
        "      # 期已覆盖最近 4 个法定报告期，全 miss 即诚实空态 + 指引；更早期次",
        "      # 请显式传 period，或先用 statements.notes_index 摸底该司覆盖。",
        '      res = {"found": false, "code": key, "cn": "", "period": "",'
        ' "source": "", "sections": [], "hint": "该科目最近 4 个法定报告期均未'
        "入附注库：更早期次请显式传 period（YYYY-MM-DD），或先用 "
        'statements.notes_index(symbol) 摸底该司已入库科目与期次"}',
        "    }",
        "  }",
        "  if !ISNIL(card) {",
        '    secs := DEFAULT(card["sections"], [])',
        "    res = {\"found\": LEN(secs) > 0,"
        ' "code": STRING(DEFAULT(card["code"], key)),'
        ' "cn": STRING(DEFAULT(card["cn"], "")),'
        ' "period": STRING(DEFAULT(card["period"], want)),'
        ' "source": STRING(DEFAULT(card["source"], "")),'
        ' "sections": secs}',
        "  }",
        "}",
        "return res",
    ]


def build_notes_index_xs(symbol: str) -> list[str]:
    """生成附注覆盖角标（该司哪些科目哪些期有货）的 XS 行列表（A 股）。

    ``rptdom.note_index`` 逐科目展平为行 ``{code, cn, period}``（期降序
    并集，双车道并集不过滤车道——上游注释实证按期过滤会误丢存量期）。
    行序由 SDK 侧排定（code 升序、期内 period 降序），此处不排序。
    """
    sym = str(symbol).strip()
    return [
        'xs.require("sys/rptdom/init.xs")',
        f'sym := "{sym}"',
        "idx := rptdom.note_index(sym)",
        "rows := []",
        "for _, c := range KEYS(idx) {",
        "  e := DEFAULT(idx[c], {})",
        '  cn := STRING(DEFAULT(e["cn"], ""))',
        '  for _, p := range DEFAULT(e["periods"], []) {',
        '    rows = rows.append({"code": STRING(c), "cn": cn, "period": STRING(p)})',
        "  }",
        "}",
        "return rows",
    ]


def build_policy_xs(symbol: str, period: str = "", hist_years: int = 0,
                    with_quote: bool = True) -> list[str]:
    """生成会计政策卡包的 XS 行列表（A 股）——转调专业版页面读面。

    2026-12-09 起原始库对用户面封闭（服务端 raw 隔离），SDK 不再内联
    ``store.find`` 直读提取库；改以 ``ARGS`` + ``xs.call`` 转调专业版
    「经营分析·会计政策」页读面（assets/pages/cn/company/会计政策/read.xs
    ——即本函数原实现的同构上游：双 find、期次降序、提取车道按期解析、
    剥内部键，逐段一致），执行帧在服务端授权表内，天然通过隔离闸。
    回包含页面元键（``api_version/market/source``），消费侧
    :meth:`statements.policies` 投影回本门面既定合同五键。
    """
    sym = str(symbol).strip()
    want = str(period or "").strip()
    hy = max(0, int(hist_years))
    wc = 1 if with_quote else 0
    return [
        "return ARGS({"
        f'"symbol": "{sym}", "period": "{want}", '
        f'"hist_years": {hy}, "with_cards": {wc}'
        '}, xs.call("assets/pages/cn/company/会计政策/read.xs"))',
    ]


def build_ops_domains_xs() -> list[str]:
    """生成经营域目录（rptdom.ops_index）的 XS 行列表（A 股）。

    4.17.0 经营域二维表族：目录=数据面已投影域白名单（OPS_TBL∩DOMAINS
    单点派生，随上游域扩张自动增长），逐域展平为行
    ``{id, cn, cols}``（cols=列目录 [{k, cn, unit}]，unit 为声明族键）。
    行序由上游目录序决定，此处不排序。
    """
    return [
        'xs.require("sys/rptdom/init.xs")',
        "idx := rptdom.ops_index()",
        "rows := []",
        "for _, e := range idx {",
        '  rows = rows.append({"id": STRING(DEFAULT(e["id"], "")),',
        '                      "cn": STRING(DEFAULT(e["cn"], "")),',
        '                      "cols": DEFAULT(e["cols"], [])})',
        "}",
        "return rows",
    ]


def build_ops_xs(symbol: str, domain: str, years: list[int] | None = None,
                 scope: str | None = None, limit: int = 200) -> list[str]:
    """生成经营域二维表卡（rptdom.ops）的 XS 行列表（A 股）。

    ``domain`` 只认白名单（``rptdom.ops_index`` 枚举面，fin.* 与未知域
    上游 VALIDATION_FAILED 拒绝）；``years`` 年份过滤、``scope="母公司"``
    口径过滤、``limit`` 行数上限（上游缺省 200 封顶）。返回卡
    ``{sym, domain, cn, periods, columns, rows}``——rows 为域宽行透传，
    列键见 columns；null=未披露或未过单位门（诚实空）。
    """
    sym = str(symbol).strip()
    dom = str(domain).strip().replace('"', "").replace("\\", "")
    parts = [
        'xs.require("sys/rptdom/init.xs")',
        f'card := rptdom.ops("{sym}", "{dom}", {{',
    ]
    if years:
        ys = ", ".join(str(int(y)) for y in years)
        parts.append(f'  "years": [{ys}],')
    if scope:
        sc = str(scope).replace('"', "").replace("\\", "")
        parts.append(f'  "scope": "{sc}",')
    parts.append(f'  "limit": {max(1, int(limit))},')
    parts += ["})", "return card"]
    return parts


def build_coverage_xs(symbol: str) -> list[str]:
    """生成单票数据覆盖体检卡（rptdom.coverage）的 XS 行列表（A 股）。

    2026-12-09「茅台×ops.reserves 空卡被误读为接口故障」事故的发现前置：
    披露依赖型数据（矿区储量/产销/客户集中度等）逐域探期次档位（26×1 次
    listbs，冷 ≈1-3K EC/票、memo 热 1-20 EC）。返回
    ``{sym, domains: [{domain, cn, has_data, periods}], has_data_count}``；
    has_data=false=该股无此披露（诚实空，勿当故障），不是异常。
    """
    sym = str(symbol).strip()
    return [
        'xs.require("sys/rptdom/init.xs")',
        f'card := rptdom.coverage("{sym}")',
        "return card",
    ]
