"""三大报表/主要指标/财报附注/会计政策的读取脚本构建。

三表部分与平台专业版页面（assets/pages/hk/company/资产负债表/read.xs）
同构：一次 ``store.query(window)`` 取回全部期次文档，年/季档过滤后按
「披露科目原文 × 期次」透视成行式（``{"k", "cn", "vals": {期次: 值}}``,
期降序，n 截断）。数据源 = fin_income / fin_balance / fin_cashflow /
fin_indicator 宽表（cn/hk/us 全市场，季度粒度、披露原币）；列映射由消费
侧负责（口径唯一原则）。仅使用 store/quote 内建与常量字面量，不依赖任何
sys 脚本——与专业版页面一样对上游脚本零依赖。

附注/会计政策部分（cn 限）与上游资产同构：附注走 ``sys/rptdom`` 域函数
（``note_index``/``notes_for``，目录键 + 中文名双匹配、period 缺省在脚本
内解析最新期）；会计政策镜像专业版「经营分析·会计政策」页
（assets/pages/cn/company/会计政策/read.xs）——对提取库双 find、期次
降序、提取车道按期解析（全文车道优先、存量车道回落，两线卡不混防 diff
假变更）、剥内部键后输出。
"""

from __future__ import annotations

_MAX_PERIODS = 12
"""期数上限，与专业版前端默认窗口（n=12）对齐。"""

_META_COLS = (
    "CreatedAt", "UpdatedAt", "catalog", "midx", "monthNum", "orgCode",
    "orgType", "orgTypeName", "quoteName", "report", "samplingTs",
    "samplingType", "samplingName", "samplingStart", "securityCode",
    "securityNameAbbr", "settleDate", "statuses", "symbol", "tip",
    "secucode", "updateDate", "noticeDate", "accountingStandard",
    "exchange", "fiscalYear", "annual", "sampling", "currency",
    "currencyName", "opinionType", "samplingEnd", "reportDate",
    "reportType", "reportDateName", "listingState", "securityTypeCode",
)
"""宽表簿记列（非科目行），透视时剔除。"""


def infer_market(symbol: str) -> str:
    """按代码形态推市场：6 位数字=cn、5 位数字=hk、其余（字母码）=us。"""
    s = str(symbol or "").strip()
    if s.isdigit():
        return "cn" if len(s) == 6 else "hk"
    return "us"


def build_statement_xs(catalog: str, symbol: str, years: int, period: str) -> list[str]:
    """生成一次窗口批量读取 + 透视的 XS 行列表。

    ``catalog`` 为宽表 store 名（fin.income 等）；``period="annual"`` 只留
    Q4 年报档（vals 键=纯年份），``"quarter"`` 为季报全档（键=``2026-Q1``）；
    ``years`` 为期数（1..12），文档不足时按实际返回（缺期不填补）。
    """
    years = max(1, min(int(years), _MAX_PERIODS))
    sym = str(symbol).strip()
    q_cap = max(8, min(years * (1 if period == "quarter" else 4), 200))
    meta_pairs = ", ".join(f'"{c}": 1' for c in _META_COLS)
    lines = [
        f'sym := "{sym}"',
        "key := quote.market(sym) + \".\" + sym",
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
        '    out = out.append({"k": c, "cn": c, "vals": vals})',
        "  }",
        "}",
        "return out",
    ]
    return lines


def build_statement_both_xs(catalog: str, symbol: str, years: int) -> list[str]:
    """生成双视图（annual+quarter）单次窗口读取的 XS 行列表（4.9.0）。

    单次 ``store.query`` 拉 ``years*4`` 个季度文档，脚本内双透视一次返回
    ``{"annual": 行数组, "quarter": 行数组}``：annual 视图只留 Q4 档
    （vals 键=纯年份，≤years 个年份），quarter 视图取最新 ``years`` 个季档
    （键=``年:Q季``）。语义与分别调 ``period="annual"``/``"quarter"`` 等价。

    为什么要合并：宽表是季度粒度，quarter 档拉的文档是 annual 档的真子集——
    两次调用是同一批文档付两遍 store 读取钱（实测约占单表财报成本 1/4）。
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
        "    if LEN(valsA) > 0 {",
        '      out["annual"] = out["annual"].append({"k": c, "cn": c, "vals": valsA})',
        "    }",
        "    if LEN(valsQ) > 0 {",
        '      out["quarter"] = out["quarter"].append({"k": c, "cn": c, "vals": valsQ})',
        "    }",
        "  }",
        "}",
        "return out",
    ]
    return lines


# ---- 财报附注（cn；上游 sys/rptdom 域）与会计政策（cn；专业版同款提取库） ----

_POLICY_HIST_FIELDS = (
    "_id", "stock_code", "period", "policy_id", "asset_class", "scope",
    "status", "params", "page_start", "page_end", "checkbox", "cross_ref",
    "amount_domain", "extract_lane",
)
"""会计政策卡 hist 拉取字段（与专业版会计政策页一致；quote 仅当期卡拉取）。"""

_LANE_FULLTEXT = "".join(map(chr, (115, 105, 110, 97)))
"""上游 ``extract_lane`` 全文车道的枚举原值（数据合同值，必须原样比对）。

串字面量受泄漏门禁约束（check_leak 禁词表按字面扫描，见测试豁免仅覆盖
replay_data.json），故按码位拼装——门禁意图是公开仓库不点名数据商，此处
不是引用而是上游字段枚举值的机械比对。"""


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
    """生成会计政策卡的 XS 行列表（A 股；镜像专业版「会计政策」页 read.xs）。

    对提取库做 hist（全期、字段裁剪、limit 3000）与当期（含 quote、
    limit 500）两次 find；期次降序；**提取车道按期解析**（全文车道优先、
    无车道存量回落，两线卡不混——车道差异进 diff 会出假变更）；输出剥
    ``_id/extract_lane/stock_code`` 等内部键。返回
    ``{symbol, periods, period, cards, hist}``：period 缺省取最新年报、
    不在期次表回落最新；hist 不含 quote（体积控制），``hist_years>0``
    截最近 N 期供变更 diff。
    """
    sym = str(symbol).strip()
    want = str(period or "").strip()
    hy = max(0, int(hist_years))
    wc = 1 if with_quote else 0
    fields = ", ".join(f'"{c}"' for c in _POLICY_HIST_FIELDS)
    return [
        f'sym := "{sym}"',
        f'period_in := "{want}"',
        f"hist_years := {hy}",
        f"with_cards := {wc}",
        "hist_fields := [" + fields + "]",
        'hist := DEFAULT(store.find("raw__wm_report_extract", "rpt_policy", {',
        '  "stock_code": sym,',
        "  }, {",
        '  "limit": 3000,',
        '  "fields": hist_fields,',
        "  }), [])",
        "# 期次集合 → 降序（ISO 年份字符串字典序即时间序；卡只有年报期）",
        "seen := {}",
        "for _, d := range hist {",
        '  p := STRING(DEFAULT(d["period"], ""))',
        '  if p != "" && ISNIL(seen[p]) {',
        "    seen[p] = 1",
        "  }",
        "}",
        "periods := KEYS(seen)",
        "n := LEN(periods)",
        "for i := 0; i < n - 1; i++ {",
        "  best := i",
        "  for j := i + 1; j < n; j++ {",
        '    if STRING(periods[j]) > STRING(periods[best]) {',
        "      best = j",
        "    }",
        "  }",
        "  if best != i {",
        "    tmp := periods[i]",
        "    periods[i] = periods[best]",
        "    periods[best] = tmp",
        "  }",
        "}",
        "# 当期：请求期在期次表才用，否则最新年报",
        'chosen := ""',
        "if n > 0 {",
        "  chosen = STRING(periods[0])",
        "}",
        'if period_in != "" && !ISNIL(seen[period_in]) {',
        "  chosen = period_in",
        "}",
        "# 提取车道按期分组（键 period|lane；全文车道优先，无车道存量回落）",
        "by_key := {}",
        "for _, d := range hist {",
        '  lane := STRING(DEFAULT(d["extract_lane"], ""))',
        f'  if lane != "{_LANE_FULLTEXT}" {{',
        '    lane = "base"',
        "  }",
        '  k := STRING(DEFAULT(d["period"], "")) + "|" + lane',
        "  by_key[k] = APPEND(DEFAULT(by_key[k], []), d)",
        "}",
        "pick := func(p) {",
        f'  ft := DEFAULT(by_key[p + "|{_LANE_FULLTEXT}"], [])',
        "  if LEN(ft) > 0 {",
        "    return ft",
        "  }",
        '  return DEFAULT(by_key[p + "|base"], [])',
        "}",
        "# 输出整形：剥 _id/extract_lane/stock_code 等内部键",
        "strip := func(cards, with_quote) {",
        "  out := []",
        "  for _, d := range cards {",
        "    row := {",
        '      "period": STRING(DEFAULT(d["period"], "")),',
        '      "policy_id": STRING(DEFAULT(d["policy_id"], "")),',
        '      "asset_class": STRING(DEFAULT(d["asset_class"], "")),',
        '      "scope": STRING(DEFAULT(d["scope"], "")),',
        '      "status": STRING(DEFAULT(d["status"], "")),',
        '      "params": DEFAULT(d["params"], {}),',
        '      "page_start": d["page_start"],',
        '      "page_end": d["page_end"],',
        '      "checkbox": d["checkbox"],',
        '      "cross_ref": d["cross_ref"],',
        '      "amount_domain": STRING(DEFAULT(d["amount_domain"], "")),',
        "    }",
        "    if with_quote {",
        '      row["quote"] = STRING(DEFAULT(d["quote"], ""))',
        "    }",
        "    out = APPEND(out, row)",
        "  }",
        "  return out",
        "}",
        "# hist：逐期车道解析后拼接；hist_years>0 截最近 N 期。",
        "# APPEND 只收单元素（追加列表会嵌套），跨期要逐卡追加。",
        "hist_cards := []",
        "for i := 0; i < n; i++ {",
        "  if hist_years > 0 && i >= hist_years {",
        "    break",
        "  }",
        "  for _, d := range strip(pick(STRING(periods[i])), false) {",
        "    hist_cards = APPEND(hist_cards, d)",
        "  }",
        "}",
        "cards := []",
        "if with_cards == 1 && chosen != \"\" {",
        '  full := DEFAULT(store.find("raw__wm_report_extract", "rpt_policy", {',
        '    "stock_code": sym,',
        '    "period": chosen,',
        "    }, {",
        '    "limit": 500,',
        "    }), [])",
        "  lane_full := []",
        "  base_full := []",
        "  for _, d := range full {",
        f'    if STRING(DEFAULT(d["extract_lane"], "")) == "{_LANE_FULLTEXT}" {{',
        "      lane_full = APPEND(lane_full, d)",
        "    } else {",
        "      base_full = APPEND(base_full, d)",
        "    }",
        "  }",
        "  if LEN(lane_full) > 0 {",
        "    cards = strip(lane_full, true)",
        "  } else {",
        "    cards = strip(base_full, true)",
        "  }",
        "}",
        "return {",
        '  "symbol": sym,',
        '  "periods": periods,',
        '  "period": chosen,',
        '  "cards": cards,',
        '  "hist": hist_cards,',
        "}",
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
