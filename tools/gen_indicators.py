"""生成 docs/INDICATORS.md：全量预置指标码导航（按数据类型分类，数据全部取自离线目录）。

背景：服务端已算好的指标码此前只存在于 metrics.json 与运行时目录 API，文档面仅有
精选码的生成表——开发者与 AI 发现不了现成的码就自己 eval 重算（EC 按标的数逐票
计费，代价高）。本页按数据类型（概览/股票行情/股票指标/行业/指数及ETF/宏观/期货/
可转债/港美）给全量码表与 raw 入口指路；分类为启发式（按前缀/主题前缀归类），
最终以 `cat.search` 为准。全部计数与码表由目录渲染，防手写漂移。

用法：
    python3 tools/gen_indicators.py            # 重新生成
    python3 tools/gen_indicators.py --check    # 漂移检查（CI / pytest 拦截手改）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

import wmshare  # noqa: E402
from wmshare.api import SYMS_SESSION_CODES  # noqa: E402  # 拦截清单同源（防漂移）

OUT = REPO / "docs" / "INDICATORS.md"
PAGES_DIR = REPO / "docs" / "indicators"
UNITS_YAML = REPO / "src" / "wmshare" / "_catalog" / "units.yaml"
CATALOG_DIR = REPO / "src" / "wmshare" / "_catalog"

UNIT_CN = {"percent": "百分数→小数", "yi_yuan": "亿元→元", "lot": "手→股"}

# 宏观主题前缀（启发式；ELEC=用电、POPULATION=人口、HOUSE=房地产、CPCA=乘用车产销、CR=汇率）。
# 未识别主题一律落「股票指标码」章——防丢码断言保证每个码必出现在恰一主表。
MACRO_THEMES = {
    "CPI", "GDP", "M1", "M2", "PPI", "PMI", "ELEC", "POPULATION", "HOUSE", "CPCA", "CR",
}

CHAPTER_TITLES = {
    "quotes": "股票行情与筛选",
    "stocks": "股票指标码",
    "industry": "行业数据",
    "index": "指数及 ETF",
    "macro": "宏观数据",
    "futures": "期货",
    "cbond": "可转债",
}

# 场景速查（场景, 指标码, 取数调用）——码与调用均须真实存在，build 内做防编造断言。
SCENES = [
    ("停牌状态与原因（是否停牌/市场/原因/起始日/类型）", "$IS_SUSPEND",
     '`cli.indicator.metrics(sym, ["$IS_SUSPEND", "$SUSPEND_MARKET", "$SUSPEND_REASON", "$SUSPEND_START_DATE", "$SUSPEND_TYPE"])`'),
    ("三年股息率均值 > 3%", "$BONUS_RATE_3Y_AVG_LAST",
     '`cli.indicator.metrics(sym, ["$BONUS_RATE_3Y_AVG_LAST"])`'),
    ("PE(TTM) 十年历史分位", "$PCT_PE_TTM_10Y_LAST",
     '`cli.indicator.get(sym, "$PCT_PE_TTM_10Y_LAST")`'),
    ("行业内 ROE 分位（1=行业最高）", "$CUR_IND_ROE_PCT_LAST",
     '`cli.indicator.get(sym, "$CUR_IND_ROE_PCT_LAST")`'),
    ("滚动归母 ROE", "$ROE_TTM_LAST",
     '`cli.indicator.metrics(sym, ["$ROE_TTM_LAST"])`'),
    ("行业 ROE(TTM) 均值", "$ID_ROE_TTM",
     '`cli.indicator.get(sym, "$ID_ROE_TTM")`'),
    ("沪深300 等权股息率", "$IDW_BONUS_RATE_HM",
     '`cli.indicator.get(sym, "$IDW_BONUS_RATE_HM")`'),
    ("期货主力连续收盘价", "$FUT_CLOSE",
     '`cli.indicator.get("600519", "$FUT_CLOSE", fut_symbol="cn.RB.SHF")`'),
    ("宏观 CPI 时序", "$CPI",
     '`cli.macro.query(...)`（`asof` / `spots` 取历史点列）'),
    # 指数/行业的「历史估值序列」不是指标码，走门面方法（码列填 —）
    ("沪深300 / 申万行业 PE·PB 历史（约 14 年周频）", "—",
     '`cli.index.trend(key, "5y")`（宽基 11 + 申万一级 31 + 红利 14 键）'),
]


def esc(s: object) -> str:
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ")


def gh_slug(title: str) -> str:
    """GitHub 风格标题锚点：小写、去标点（保留连字符/空格/CJK）、空格转连字符。"""
    return re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")


def theme(code: str) -> str:
    body = code[1:]
    return body.split("_", 1)[0] if "_" in body else body


def classify(code: str) -> str:
    """主章归类（首匹配）。防丢码：未匹配一律落 stocks。"""
    if code.startswith("$FUT_"):
        return "futures"
    if code.startswith(("$INDEX_", "$IDW_")):
        return "index"
    if code.startswith(("$ID_", "$CUR_IND_")):
        return "industry"
    if code.startswith("$BOND_"):
        return "cbond"
    if code.startswith(("$MF_", "$VOL_", "$MA_", "$CHG_", "$AMPLITUDE_", "$c", "$x")):
        return "quotes"
    if theme(code) in MACRO_THEMES:
        return "macro"
    return "stocks"


def is_dead(m: dict) -> bool:
    return m.get("cn") == "drop stub"


# R5（2026-12-26 live 复测）：目录在册、但现会话取数静默返 None 的码——逐码页
# 与码表显式警示，不改 taxonomy status（extract --check 硬门禁；上游 status
# 修正随上游提取侧另批）。与 scope=index 的会话拦截（a6b62ff1）是两类问题。
MANUAL_SILENT_NONE = {"$ID_ADP"}


# 值域形态声明（2026-12-26 live 实测）：这些码存的是**行业键/代码**而非中文名，
# 在 screener / INDEX_QUERY_SPEC 的 where 里必须与键等值——写中文名不报错、静默 0 行
# （实测 $INDUSTRY_CUR_1 == "银行" → 0 行；== "industry.S48" → 42 行）。
# 注意与 cli.stocks.industry_members(industry=...) 的区别：那个接口接受中文名。
DOMAIN_KEYS = {
    "$INDUSTRY_CUR_1": "行业键 `industry` + `.SXX`（申万一级，如 `industry.S48`=银行）",
    "$INDUSTRY_CUR_2": "行业键 `industry` + `.SXX`（申万二级）",
    "$INDUSTRY_CUR_3": "行业键 `industry` + `.SXX`（申万三级，如 `industry.S340501`）",
    "$INDUSTRY_CUR": "行业键 `industry` + `.SXX`（申万三级）",
    "$ORG_INDUSTRY_CODE": "纯行业代码（如 `S480301`），不带 `industry.` 前缀",
    "$ORG_INDUSTRY_INDEX": "`industry.SXX` 形态，可直传 `cli.index.trend`",
}

# 数组类标签码的筛选写法声明（2026-12-26 kernel 下推白名单实证）：
# HAS/IN 走索引列下推（实测 ≈70 EC）；CONTAINS 不在下推白名单里，
# 对数组做的是「拼接后子串匹配」——既误伤（"电力" 命中 "电力设备"：404 vs 106 行），
# 又是全表逐行求值（实测 50,421 vs 70 EC）。逐码页必须把这层教清楚。
TAG_ARRAY_CODES = {
    "$INDUSTRY_TAGS": "`HAS($INDUSTRY_TAGS, \"证券\")`；**禁用 `CONTAINS`**（子串误伤 + 无法下推）",
    "$ORG_INDUSTRY_TAGS": "原值是 `-` 拼接的**字符串**；按元素判断请改用数组版 `$INDUSTRY_TAGS` + `HAS`",
    "$CSRC_INDUSTRY_TAGS": "`HAS($CSRC_INDUSTRY_TAGS, \"金融业\")`；**禁用 `CONTAINS`**",
    "$CONCEPT_TAGS": "`HAS($CONCEPT_TAGS, \"人工智能\")`；**禁用 `CONTAINS`**",
    "$INDEX_MEMBERSHIP_TAGS": "`HAS($INDEX_MEMBERSHIP_TAGS, \"沪深300\")`；**禁用 `CONTAINS`**",
    "$HOLDER_TYPE_TAGS": "`HAS($HOLDER_TYPE_TAGS, \"QFII\")`；**禁用 `CONTAINS`**",
    "$HOLDER_TYPE_TAGS_LAST": "`HAS($HOLDER_TYPE_TAGS_LAST, \"QFII\")`；**禁用 `CONTAINS`**",
    "$PRODUCT_NAME_TAGS": "`HAS($PRODUCT_NAME_TAGS, \"白酒\")`；**禁用 `CONTAINS`**",
    "$EM2016_TAGS": "`HAS($EM2016_TAGS, \"金融\")`；**禁用 `CONTAINS`**",
}


# 上游 desc 偶有 XS 表达式残片（如 `$KLINE_DAY`、`$AMPLITUDE`）被当成中文名抽进
# metrics.json。渲染层只清洗显示名、正文保留原文；不碰 metrics.json（extract --check 硬门禁）。
_XS_FRAGMENT_RE = re.compile(r"^\s*[/+*]|STRING\(|m_ref_info\.")
_CN_FRAGMENT = "（上游 cn 为 XS 表达式残片，未登记中文名）"


def display_cn(m: dict) -> str:
    cn = m.get("cn") or ""
    if not cn:
        return "（无中文名）"
    if _XS_FRAGMENT_RE.search(cn):
        return _CN_FRAGMENT
    return cn


def is_xs_fragment(m: dict) -> bool:
    cn = m.get("cn") or ""
    return bool(cn) and bool(_XS_FRAGMENT_RE.search(cn))


def mk_cell(m: dict) -> str:
    if is_dead(m):
        return "⚠️ 死码"
    if m["code"] in MANUAL_SILENT_NONE:
        return "⚠️ 静默 None"
    return "/".join(m.get("markets") or []) or "—"


def code_table(rows: list[dict]) -> list[str]:
    out = ["| 指标代码 | 中文 | 市场 |", "|---|---|---|"]
    for m in sorted(rows, key=lambda m: m["code"]):
        out.append(f"| `{m['code']}` | {esc(display_cn(m))} | {mk_cell(m)} |")
    out.append("")
    return out


def group_block(g: dict) -> list[str]:
    """精选指标组：口径（caliber）+ 依赖 + 量级守护表（样式对齐 API.md 指标组节）。"""
    head = f"#### 指标组 {g['cn']}（{g['id']}）"
    cal = esc(g.get("caliber", ""))
    if g.get("unit"):
        cal += f"（单位：{esc(g['unit'])}）"
    if g.get("depends_on"):
        cal += "；依赖：" + "、".join(f"`{d}`" for d in g["depends_on"])
    lines = [head, "", cal, "", "| 指标代码 | 中文名 | 量级守护 |", "|---|---|---|"]
    for m in g.get("metrics") or []:
        parts = []
        if m.get("unit"):
            parts.append(UNIT_CN.get(m["unit"], m["unit"]))
        if m.get("range"):
            parts.append(f"范围 {m['range'][0]}…{m['range'][1]}")
        lines.append(f"| `{m['code']}` | {esc(display_cn(m))} | {' · '.join(parts) or '—'} |")
    lines.append("")
    return lines


def toc_entry(title: str, anchor_src: str | None = None) -> str:
    return f"- [{title}](#{gh_slug(anchor_src if anchor_src is not None else title)})"


def build() -> str:
    cat = wmshare.load()
    metrics = cat.metrics["metrics"]
    stats = cat.stats()
    from wmshare.api import FRIENDLY_INDEX

    total = len(metrics)
    assert total == stats["metric_catalog_total"], "metrics.json count 与条目数不一致"

    # ---- 分类与防丢码断言 ----
    buckets: dict[str, list[dict]] = {k: [] for k in CHAPTER_TITLES}
    for m in metrics:
        buckets[classify(m["code"])].append(m)
    assigned = [m["code"] for group in buckets.values() for m in group]
    assert len(assigned) == total, "分类出现重复或丢码"

    dead = [m for m in metrics if is_dead(m)]
    dead_codes = sorted(m["code"] for m in dead)

    groups = cat.domain("fund.indicators").get("metric_groups") or []
    g_by_id = {g["id"]: g for g in groups}
    quote_group = g_by_id.get("market_quote")
    stock_groups = [g for g in groups if g["id"] != "market_quote"]

    # 场景速查防编造断言：引用的码必须真实存在（"—" 表示该场景走门面方法、非指标码）
    codes = {m["code"] for m in metrics}
    for _, code, _ in SCENES:
        assert code == "—" or code in codes, f"场景速查引用了目录外的码：{code}"
    syntax_examples = [
        "$PCT_PE_TTM_10Y_LAST", "$ID_ROE_TTM", "$CUR_IND_ROE_PCT_LAST",
        "$GDP", "$IDW_BONUS_RATE_HM", "$FUT_CLOSE",
        "$MF_ELG_NET", "$BOND_ISSUE_COUPON_IR", "$c_accel", "$xNT",
    ]
    for code in syntax_examples:
        assert code in codes, f"命名语法示例引用了目录外的码：{code}"

    # ---- 片段计数（命名语法表） ----
    def cnt(*frags: str) -> int:
        return sum(1 for m in metrics if any(f in m["code"] for f in frags))

    frag_rows = [
        ("`_LAST`", "最新截面值（不带 = 随最新财报期取值）", cnt("_LAST")),
        ("`_3Y` / `_5Y` / `_10Y` / `_3Q`", "回看窗口（年 / 季）", cnt("_3Y", "_5Y", "_10Y", "_3Q")),
        ("`_TTM`", "滚动十二个月口径", cnt("_TTM")),
        ("`_YOY`", "同比", cnt("_YOY")),
        ("`_AVG` / `_MIN` / `_TREND`", "窗口内均值 / 最低 / 趋势", cnt("_AVG", "_MIN", "_TREND")),
    ]
    fam_rows = [
        ("`$PCT_*`", "个股指标历史分位（0=最低 1=最高）", "$PCT_PE_TTM_10Y_LAST"),
        ("`$ID_*`", "行业均值 / 行业聚合", "$ID_ROE_TTM"),
        ("`$CUR_IND_*`", "当前三级行业内相对值 / 分位", "$CUR_IND_ROE_PCT_LAST"),
        ("`$INDEX_*`", "指数层行情与估值", "$INDEX_AMOUNT_DAY"),
        ("`$IDW_*`", "指数加权口径（等权 / 市值加权）", "$IDW_BONUS_RATE_HM"),
        ("`$FUT_*`", "期货主力连续（fut_symbol 指定合约）", "$FUT_CLOSE"),
        ("`$MF_*`", "个股资金流（超大/大/中/小单）", "$MF_ELG_NET"),
        ("`$BOND_*`", "可转债工具属性（条款/发行/转股）", "$BOND_ISSUE_COUPON_IR"),
        ("`$c_*` / `$x_*`", "筛选器条件与展示码", "$c_accel"),
    ]
    fam_lines = ["| 族前缀 | 含义 | 码数 | 示例 |", "|---|---|---|---|"]
    for fam, meaning, example in fam_rows:
        prefix_map = {
            "`$PCT_*`": "$PCT_", "`$ID_*`": "$ID_", "`$CUR_IND_*`": "$CUR_IND_",
            "`$INDEX_*`": "$INDEX_", "`$IDW_*`": "$IDW_", "`$FUT_*`": "$FUT_",
            "`$MF_*`": "$MF_", "`$BOND_*`": "$BOND_",
        }
        n = sum(1 for m in metrics if m["code"].startswith(prefix_map.get(fam, fam)))
        fam_lines.append(f"| {fam} | {meaning} | {n} | `{example}` |")
    fam_lines.append("")

    out: list[str] = [
        "<!-- GENERATED by tools/gen_indicators.py — do not hand-edit -->",
        "",
        "# 指标库导航（按数据类型分类）",
        "",
        f"> 服务端已把 **{total}** 个指标码算好直出：历史分位、多窗口均值/最低/趋势、行业均值与"
        "行业内分位、指数加权、期货主力连续、宏观时序……"
        "**取数前先在本页或 `cat.search` 找码——目录里有的码不要自己算**"
        "（eval 按标的数逐票计费 EC）。单位铁律：比率/涨跌幅/分位一律小数"
        "（0.0396 = 3.96%），金额=元、量=股。精选 "
        f"{stats['curated_metrics']} 码带口径与量级守护（违例抛 `DataError`）；"
        "其余码不做换算与守护，口径以返回值/cn 注释为准。分类为启发式，最终以 `cat.search` 为准。",
        "",
        f"全库：{stats['domains']} 个数据域 · {len(FRIENDLY_INDEX)} 个核心接口 · "
        f"{stats['functions']} 个底层函数 · **{total} 个指标码**"
        f"（精选 {stats['curated_metrics']} · 死码 {len(dead)}）。",
        "",
        "## 目录",
        "",
    ]
    toc_titles = [
        "概览", "命名语法", "股票行情与筛选", "股票指标码", "行业数据",
        "指数及 ETF", "宏观数据", "期货", "可转债", "港股与美股（市场限制视图）",
        "死码警示", "场景速查",
    ]
    for i, t in enumerate(toc_titles):
        # 最后两章的正文标题不带编号（见 :490 / :501），锚点须按原样生成，
        # 否则目录里的 #11-死码警示 / #12-场景速查 是断链；显示文本保留编号。
        out.append(toc_entry(f"{i + 1}. {t}", t if i >= 10 else None))
    out += [""]

    # ================= 1. 概览 =================
    overview_rows = [
        ("概览与检索（本节）", "`wmshare.load()` + `cat.*`（见下）", "—", "—"),
        ("股票行情与筛选", "`cli.kline` / `cli.screener` / `cli.moneyflow` / `cli.margin`",
         "`$MF_*` `$VOL_*` `$MA_*` `$CHG_*` `$AMPLITUDE_*` `$c_*` `$x_*` + market_quote 组",
         len(buckets["quotes"])),
        ("股票指标码", "`cli.indicator` / `cli.valuation` / `cli.dividend`",
         "`$PCT_*` + 其余主题组 + 10 组精选", len(buckets["stocks"])),
        ("行业数据", "`cli.stocks.industries` / `cli.stocks.industry_members`",
         "`$ID_*` `$CUR_IND_*`", len(buckets["industry"])),
        ("指数及 ETF", "`cli.index`；ETF 日 K 走 `cli.kline.bars`",
         "`$INDEX_*` `$IDW_*`", len(buckets["index"])),
        ("宏观数据", "`cli.macro`", "`$CPI_*` `$GDP_*` `$M1_*` `$M2_*` `$PPI_*` `$PMI_*` "
         "`$ELEC_*` `$POPULATION_*` `$HOUSE_*` `$CPCA_*` `$CR_*`", len(buckets["macro"])),
        ("期货", "`cli.indicator.get` + `fut_symbol`", "`$FUT_*`", len(buckets["futures"])),
        ("可转债", "`cli.cbond`", "`$BOND_*`", len(buckets["cbond"])),
        ("财务与预测（指路）", "`cli.statement` / `cli.segments` / `cli.estimates`",
         "码在股票指标码章主题组", "—"),
        ("披露与治理（指路）",
         "`cli.notice` / `cli.dividend` / `cli.equity` / `cli.filings` / `cli.workout`",
         "码在股票指标码章主题组（如 `$BONUS_*`）", "—"),
        ("港股与美股（视图）", "`cli.intl`", "markets 限制码",
         sum(1 for m in metrics if set(m.get("markets") or []) & {"hk", "us"})),
        ("上游死码（勿用）", "—", "`$*_LIVE` 残片", len(dead)),
    ]
    # 防丢码：各章桶之和必须等于全量（死码已含在桶内，「死码警示」节只是标记视图）
    partition = sum(len(v) for v in buckets.values())
    assert partition == total, f"概览总表码数合计 {partition} != {total}"

    out += [
        "## 1. 概览",
        "",
        "| 数据类型 | raw 入口 / 门面 | 指标码族 | 码数 | 详见 |",
        "|---|---|---|---|---|",
    ]
    slug_map = dict(zip(toc_titles, [f"{i + 1}." + t for i, t in enumerate(toc_titles)], strict=False))
    chapter_link = {
        "股票行情与筛选": "股票行情与筛选", "股票指标码": "股票指标码", "行业数据": "行业数据",
        "指数及 ETF": "指数及 ETF", "宏观数据": "宏观数据", "期货": "期货", "可转债": "可转债",
    }
    for name, entry, fam, n in overview_rows:
        if name in chapter_link:
            anchor = gh_slug(f"{list(slug_map).index(chapter_link[name]) + 1}. {chapter_link[name]}")
            cell = f"[{n}](#{anchor})"
        elif name == "港股与美股（视图）":
            anchor = gh_slug("10. 港股与美股（市场限制视图）")
            cell = f"[{n}](#{anchor})"
        elif name == "上游死码（勿用）":
            cell = f"[{n}](#{gh_slug('死码警示')})"
        else:
            cell = str(n)
        out.append(f"| {name} | {entry} | {fam} | {cell} |")
    out += [
        "",
        "### 目录检索索引",
        "",
        "| 需求 | 一行调用 |",
        "|---|---|",
        "| 关键词检索码（中文/英文） | `cat.search(\"股息\")` |",
        "| 指标组总览 | `cat.metric_groups()` |",
        "| 组内全部码 | `cat.metrics_in_group(\"dividend\")` |",
        "| 单码合同（含量级守护） | `cat.metric(\"$BONUS_RATE_3Y_AVG_LAST\")` |",
        "| 函数合同（参数/返回） | `cat.function(\"bonus.snapshot_yield_ttm\")` |",
        "| 域合同 | `cat.domain(\"market.kline\")` |",
        "| 全库统计 | `cat.stats()` |",
        "",
        "```bash",
        "python3 -c \"import wmshare; print(wmshare.load().search('股息'))\"",
        "```",
        "",
    ]

    # ================= 2. 命名语法 =================
    out += ["## 2. 命名语法", "", "码名语法：`$主题 + [窗口] + [统计量] + [后缀]`。", ""]
    out += ["| 片段 | 含义 | 码数 |", "|---|---|---|"]
    for frag, meaning, n in frag_rows:
        out.append(f"| {frag} | {meaning} | {n} |")
    out += ["", "族前缀速查：", ""]
    out += fam_lines

    # ================= 3. 股票行情与筛选 =================
    out += [
        "## 3. 股票行情与筛选",
        "",
        "raw 入口：日 K（三种复权）/ 周月 K / 1 分钟分时 / 历史分时（seal 档）/"
        " 盘中快照走 `cli.kline`；"
        "单票筛选器与全市场宽度走 `cli.screener`；个股资金流走 `cli.moneyflow`"
        "（日频 EOD；全市场一次取数 `cli.moneyflow.board()` 仅 A 股，"
        "`cli.moneyflow.live` 为外部源当日读数、非盘中行情）；两融走 `cli.margin`。"
        "以下为行情与筛选类的预置指标码。",
        "",
    ]
    if quote_group:
        out += group_block(quote_group)
    for fam_prefix, label in [
        ("$MF_", "`$MF_*` 资金流"), ("$VOL_", "`$VOL_*` 量能"), ("$MA_", "`$MA_*` 均线"),
        ("$CHG_", "`$CHG_*` 区间涨跌幅"), ("$AMPLITUDE_", "`$AMPLITUDE_*` 振幅"),
    ]:
        rows = buckets["quotes"]
        sub = [m for m in rows if m["code"].startswith(fam_prefix)]
        out += [f"#### {label}（{len(sub)} 码）", ""]
        out += code_table(sub)
    screen = [m for m in buckets["quotes"] if m["code"].startswith(("$c", "$x"))]
    out += [f"#### 筛选器条件与展示码（`$c_*` / `$x_*`，{len(screen)} 码）", ""]
    out += code_table(screen)

    # ================= 4. 股票指标码 =================
    out += [
        "## 4. 股票指标码",
        "",
        f"基本面与估值主战场：{len(stock_groups)} 组精选码（带口径与量级守护）+ "
        "其余通用码（分位族与主题前缀组）。取数 `cli.indicator.get(sym, code)` 或"
        "一次多码 `cli.indicator.metrics(sym, [code, ...])`。",
        "",
    ]
    for g in stock_groups:
        out += group_block(g)
    pct_rows = [m for m in buckets["stocks"] if m["code"].startswith("$PCT_")]
    out += [f"#### `$PCT_*` 历史分位（{len(pct_rows)} 码）", ""]
    out += code_table(pct_rows)
    routed = {"$PCT_"}
    rest = [m for m in buckets["stocks"] if not any(m["code"].startswith(p) for p in routed)]
    by_theme: dict[str, list[dict]] = {}
    for m in rest:
        by_theme.setdefault(theme(m["code"]), []).append(m)
    out += [f"#### 其余通用码（{len(rest)} 码，按主题前缀）", ""]
    for t in sorted(by_theme):
        rows = by_theme[t]
        out += [f"##### `${t}*`（{len(rows)} 码）", ""]
        out += code_table(rows)

    # ================= 5. 行业数据 =================
    out += [
        "## 5. 行业数据",
        "",
        "raw 入口：`cli.stocks.industries()` 行业目录（申万 sw2021、恒生 hsi）、"
        "`cli.stocks.industry_members()` 行业成分股。指标码两族："
        "`$ID_*` 行业均值/聚合（行业层），`$CUR_IND_*` 个股在当前三级行业内的"
        "相对值与分位（1 = 行业最高）。",
        "",
        "**行业估值的「历史序列」不走指标码，走 `cli.index.trend`**："
        "`keys = cli.index.universe_keys(\"industry\")` 拿到 31 个申万一级键"
        "（`industry.S11` …），再 `cli.index.trend(key, \"5y\")` 取周频整体法 PE/PB"
        "（约 14 年、新→旧）与 3/5/10 年分位。申万二级/L2 未预热（返回 `ok=False`），"
        "中信行业无该数据。注意：`$PCT_PE_TTM_*` 一类分位码按个股 `$SYMBOL` 求值，"
        "**不随指数/行业键切换**，给行业算分位只能用 `index.trend`。",
        "",
    ]
    for fam_prefix, label in [("$ID_", "`$ID_*` 行业均值 / 行业聚合"),
                              ("$CUR_IND_", "`$CUR_IND_*` 行业内相对值 / 分位")]:
        sub = [m for m in buckets["industry"] if m["code"].startswith(fam_prefix)]
        out += [f"#### {label}（{len(sub)} 码）", ""]
        out += code_table(sub)

    # ================= 6. 指数及 ETF =================
    out += [
        "## 6. 指数及 ETF",
        "",
        "raw 入口：`cli.index`（指数键列表、成分股、权重股、**指数与行业估值趋势**）；"
        "场内 ETF 日 K 与个股同构走 `cli.kline.bars(\"510300\", n=30)`，"
        "`cli.kline.is_etf(...)` 判别场内基金；ETF 分钟线走 `cli.kline.min1`/"
        "`min_bars`（与股票同一 seal 链路，min1 含采样 OHLC，min_bars 最近 5 日"
        "回补 OHLC/缺口，从上线日起累积；`live`/`bars_live` 仍拦截）；历史分时 "
        "`min_bars` 三市场同入口（cn/hk/us，读窗口 120 天）。指标码：`$INDEX_*` 指数层行情与估值、"
        "`$IDW_*` 指数加权口径（等权 / 市值加权 / 调和）。",
        "",
        "**指数历史 PE/PB 走 `cli.index.trend(key, window)`**：宽基 11 键 + 申万一级"
        "行业 31 键 + 红利 14 键均有平台预热缓存，周频整体法（`$ID_PE_TTM_TOTAL`），"
        "约 730 点 ≈ 14 年，返回序列（新→旧）与 3/5/10 年分位；`window` 只影响取哪一档"
        "分位，不改变序列长度。`cli.index.valuation(key, points)` 另提供季采样 PE/PB"
        "（≤80 点 ≈ 20 年，可自行算分位）。股息率只有当前值、无历史序列，故无股息率分位。",
        "",
    ]
    for fam_prefix, label in [("$INDEX_", "`$INDEX_*` 指数层"),
                              ("$IDW_", "`$IDW_*` 指数加权口径")]:
        sub = [m for m in buckets["index"] if m["code"].startswith(fam_prefix)]
        out += [f"#### {label}（{len(sub)} 码）", ""]
        out += code_table(sub)

    # ================= 7. 宏观数据 =================
    out += [
        "## 7. 宏观数据",
        "",
        "raw 入口：`cli.macro.query(...)` 检索与取数、`cli.macro.asof(...)` as-of 点、"
        "`cli.macro.spots(...)` 采样点列、`cli.macro.bond_curve(...)` 中债收益率曲线；"
        "行业高频另有 `cli.macro.cpca_top(...)`（乘用车产销）。"
        "以下按主题前缀分表。",
        "",
    ]
    macro_themes = sorted({theme(m["code"]) for m in buckets["macro"]})
    for t in macro_themes:
        rows = [m for m in buckets["macro"] if theme(m["code"]) == t]
        out += [f"#### `${t}*`（{len(rows)} 码）", ""]
        out += code_table(rows)

    # ================= 8. 期货 =================
    out += [
        "## 8. 期货",
        "",
        "主力连续 K 线指标（日/周/月三族），经 `cli.indicator` 取数；"
        "指标实现引用期间上下文，`symbol` 传任意 A 股代码即可，合约键经 `fut_symbol` 指定：",
        "",
        "```python",
        'cli.indicator.get("600519", "$FUT_CLOSE")                          # 缺省合约 cn.SR.ZCE',
        'cli.indicator.get("600519", "$FUT_CLOSE", fut_symbol="cn.RB.SHF")  # 上期所螺纹钢主力',
        'cli.indicator.get("600519", "$FUT_CLOSE", fut_symbol="global.CL")  # 外盘 WTI 原油',
        "```",
        "",
        "量纲：价=报价单位（随品种）、volume/oi=手、amount=万元（原生口径）。",
        "",
    ]
    out += code_table(buckets["futures"])

    # ================= 9. 可转债 =================
    out += [
        "## 9. 可转债",
        "",
        "raw 入口：`cli.cbond`（合约快照、条款事件、正股关联、强赎触发计数、独立日 K "
        "与盘中 1 分钟）；日更管线 `cli.cbond.daily()` → `article()` → `figures()`。"
        "指标码 `$BOND_*` 为转债工具属性（条款/发行/转股）。",
        "",
    ]
    out += code_table(buckets["cbond"])

    # ================= 10. 港股与美股（视图） =================
    hkus = [m for m in metrics if set(m.get("markets") or []) & {"hk", "us"}]
    ch_by_code = {m["code"]: classify(m["code"]) for m in hkus}
    out += [
        "## 10. 港股与美股（市场限制视图）",
        "",
        "以下码带市场限制（markets 含 hk/us），仅在对应用户端可用"
        "（`Client(market=\"hk\"/\"us\")`）；raw 专项（CCASS/沽空/机构评级）走 "
        "`cli.intl`。主表归属见「所在章」列，本节为交叉引用视图。",
        "",
        "| 指标代码 | 中文 | 市场 | 所在章 |",
        "|---|---|---|---|",
    ]
    for m in sorted(hkus, key=lambda m: m["code"]):
        ch = CHAPTER_TITLES[ch_by_code[m["code"]]]
        out.append(f"| `{m['code']}` | {esc(display_cn(m))} | {mk_cell(m)} | {ch} |")
    out += [""]

    # ================= 死码警示 =================
    out += [
        "## 死码警示",
        "",
        f"以下 **{len(dead_codes)}** 个码是上游未注册的死码（cn 为 \"drop stub\"），"
        "混入 `cli.indicator.metrics()` 会整批失败——写死任何码之前先 `cat.metric(code)` 验真：",
        "",
    ]
    for i in range(0, len(dead_codes), 6):
        out.append(" · ".join(f"`{c}`" for c in dead_codes[i:i + 6]))
    out += [""]

    # ================= 场景速查 =================
    out += ["## 场景速查", "", "| 场景 | 指标码 | 取数 |", "|---|---|---|"]
    for scene, code, call in SCENES:
        out.append(f"| {scene} | `{code}` | {call} |")
    out += [
        "",
        "更多取数姿势见 [GUIDE](GUIDE.md) 与 [API 参考](API.md)；"
        "接口级合同见 [API.md](API.md)。",
        "",
    ]
    return "\n".join(out).rstrip() + "\n"


FAMILIES: list[tuple[str, str]] = [
    ("$CUR_IND_", "当前三级行业内相对值 / 分位"),
    ("$INDEX_", "指数层行情与估值"),
    ("$IDW_", "指数加权口径（等权 / 市值加权）"),
    ("$ID_", "行业均值 / 行业聚合"),
    ("$PCT_", "个股指标历史分位（0=最低 1=最高）"),
    ("$FUT_", "期货主力连续（fut_symbol 指定合约）"),
    ("$MF_", "个股资金流（超大/大/中/小单）"),
    ("$BOND_", "可转债工具属性（条款/发行/转股）"),
    ("$c_", "筛选器条件码"),
    ("$x_", "筛选器展示码"),
]


def _family_label(code: str) -> str:
    for prefix, meaning in FAMILIES:
        if code.startswith(prefix):
            return f"`{prefix}*`（{meaning}）"
    return "—"


# taxonomy unit_kind → 单页口径分类提示（推断，非实测）。
# unit_kind 来自上游按码名/主题的启发式分类（57 码 unknown、个别误标），
# 只能当「分类提示」，不可写成单位事实；实测口径以 units.yaml overrides
# 与 cat.metric(native=True) 为准。unknown 与未列类型沿用默认基础单位说明。
_UNIT_KIND_HINT = {
    "usd_amount": "美元金额类（units.yaml 实测登记：值已是美元、本库金额默认元，本码例外）",
    "money": "金额类（推断：值按元；cn 偶带(亿)/(万)属命名遗留）",
    "ratio": "比率类（推断：值按小数，0.332=33.2%）",
    "percentile": "分位类（推断：值按小数 0–1）",
    "multiple": "倍数类（推断：值按倍，如 PE=15）",
    "per_share": "每股类（推断：值按元/股）",
    "price": "价格类（推断：值按元）",
    "index_point": "指数点位类（推断：值按点）",
    "count": "计数类（推断：值按个）",
    "shares": "股数类（推断：值按股）",
    "days": "天数类（推断：值按天）",
    "bool": "布尔类（推断：0/1）",
    "text": "文本类（推断：非数值，不做量级守护）",
}


def _unit_line(code: str, overrides: dict, unit_kind: str | None = None) -> str:
    if code.startswith("$FUT"):
        # 期货原生口径显式豁免全库基础单位（量=手不是股、金额=万元）
        return "—（期货原生口径：价=元、量/持仓=手、额=万元；不做换算）"
    row = overrides.get(code) or {}
    if row:
        label = f"`{row.get('native_unit')}` → `{row.get('base_unit')}`"
        note = row.get("note")
        return f"{label}（{note}）" if note else label
    if unit_kind in _UNIT_KIND_HINT:
        hint = _UNIT_KIND_HINT[unit_kind]
        # usd_amount 是 units.yaml 实测登记，非推断，不重复标注「推断口径」
        tail = "" if unit_kind == "usd_amount" else "；分类为推断，实测以 cat.metric(native=True) 为准"
        return f"—（{hint}{tail}）"
    return "—（默认基础单位：率=小数 / 额=元 / 量=股）"


def build_pages() -> dict[Path, str]:
    """逐指标单页（长尾入口）：code/cn/类型/市场/单位/族前缀/取数示例。

    页面内容全部来自离线目录（metrics.json + units.yaml），确定性生成；
    索引页 README.md 按数据类型分组列出全部码。
    """
    cat = wmshare.load()
    metrics = sorted(cat.metrics["metrics"], key=lambda m: m["code"])
    overrides = (yaml.safe_load(UNITS_YAML.read_text(encoding="utf-8")) or {}).get(
        "overrides") or {}
    # taxonomy 的 unit_kind 补充 units.yaml 未覆盖的计价口径（usd_amount 等）
    try:
        _tax = json.loads(
            (CATALOG_DIR / "generated" / "metric_taxonomy.json").read_text(encoding="utf-8"))
        unit_kinds = {r["code"]: r.get("unit_kind") for r in _tax.get("metrics") or []}
        scopes = {r["code"]: r.get("scope") for r in _tax.get("metrics") or []}
    except (OSError, ValueError, KeyError):
        unit_kinds = {}
        scopes = {}
    pages: dict[Path, str] = {}
    by_chapter: dict[str, list[dict]] = {k: [] for k in CHAPTER_TITLES}
    for m in metrics:
        code = m["code"]
        chapter = classify(code)
        by_chapter[chapter].append(m)
        markets = ", ".join(m.get("markets") or []) or "未声明（以 `cat.search` 为准）"
        gated = ("\n> 受权限/额度门控（`gated=True`），调用前确认账号权限。\n") \
            if m.get("gated") else ""
        # 实测守护：仅 domain YAML 精选码声明了 range（64 码），是目录事实，
        # 不是推断——如实展示；其余码不输出该行，避免伪造守护承诺。
        rng = cat.metric(code).get("range")
        guard_line = (
            f"**量级守护**：`range = {rng[0]} ~ {rng[1]}`"
            "（精选码实测声明，SDK 返回前校验，违例抛 `DataError`）\n"
            if isinstance(rng, list) and len(rng) == 2 else ""
        )
        raw_cn_line = (f"**上游 cn（原样）**：`{esc(m.get('cn') or '')}`\n"
                       if is_xs_fragment(m) else "")
        # R5（2026-12-26）：index 会话码不可经个股 indicator.get 调用（服务端
        # undefine 400；SDK 现本地拦截）——逐码页不再给必炸示例，改指指数门面。
        # 2026-12-30 扩面：SYMS_SESSION_CODES（与 SDK 拦截同源清单）公式体自由
        # 引用 syms，个股会话同样必 400——改指行业面（cli.sw.valuation 含 median）。
        if scopes.get(code) == "index":
            fetch_line = (f"取数：**index 会话码**（scope=index），个股 "
                          f"`indicator.get(\"600519\", \"{code}\")` 不可调用"
                          "（服务端 undefine，SDK 现本地拦截）——经指数门面消费"
                          f"（`cli.index.trend` 等），口径看 `cat.metric(\"{code}\")`")
        elif code in SYMS_SESSION_CODES:
            fetch_line = (f"取数：**行业会话码**（syms 会话），个股 "
                          f"`indicator.get(\"600519\", \"{code}\")` 不可调用"
                          "（服务端 undefine，SDK 现本地拦截）——经行业面消费"
                          "（`cli.sw.valuation`，pe/pb/ps/pcf 口径 dict 含 "
                          "median；限 CN；指数/组合键可经指数门面），口径看 "
                          f"`cat.metric(\"{code}\")`")
        else:
            fetch_line = (f"取数：`cli.indicator.get(\"600519\", \"{code}\")` · "
                          f"多码 `cli.indicator.metrics(\"600519\", [\"{code}\"])`")
        # R5（2026-12-26 live 复测）：目录在册但静默返 None 的码，逐码页显式警示
        silent_line = ("\n> ⚠️ **实测警示（2026-12-26 live）**：该码目录在册但现会话取数"
                       "静默返 `None`，不可用于计算；目录口径修正随上游提取侧。\n") \
            if code in MANUAL_SILENT_NONE else ""
        # 值域形态：写中文名不报错、静默 0 行——必须是键等值（实测 2026-12-26）
        domain_line = (f"\n> **值域形态**：{DOMAIN_KEYS[code]}。在 `screener.query` / "
                       "`INDEX_QUERY_SPEC` 的判据里必须与键等值——写中文名**不报错但"
                       "静默命中 0 行**。\n") if code in DOMAIN_KEYS else ""
        # 数组标签码：HAS 可下推、CONTAINS 子串误伤且全表扫描
        tag_line = (f"\n> **筛选写法**：{TAG_ARRAY_CODES[code]}。数组列用 `HAS`/`IN` "
                    "可走索引列下推；`CONTAINS` 做的是拼接字符串子串匹配，"
                    "会跨层级误伤且退回逐行求值（成本高约 720 倍）。\n") \
            if code in TAG_ARRAY_CODES else ""
        # 三个 blockquote 项：无前导换行、自带尾换行；块前补一个空行
        notes = "".join(
            s.lstrip("\n") for s in (silent_line, domain_line, tag_line) if s
        )
        notes_block = ("\n" + notes.rstrip("\n")) if notes else ""
        pages[PAGES_DIR / f"{code.lstrip('$')}.md"] = f"""# `{code}` — {display_cn(m)}

**类型/市场**：{CHAPTER_TITLES[chapter]} · {markets}
{raw_cn_line}**单位/换算**：{_unit_line(code, overrides, unit_kinds.get(code))}
**族前缀**：{_family_label(code)}
{guard_line}{gated}
{fetch_line}{notes_block}

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("{code}")` / `cat.function("indicator.get")`。
"""

    lines = [
        "# 指标码单页索引",
        "",
        f"共 **{len(metrics)}** 个预置指标码（按数据类型分组、逐码一页；由 "
        "`tools/gen_indicators.py` 生成，禁止手改）。",
        "",
        "全量表格见 [INDICATORS.md](../INDICATORS.md)；接口合同见 [API.md](../API.md)。",
        "",
    ]
    for chapter, title in CHAPTER_TITLES.items():
        rows = by_chapter[chapter]
        if not rows:
            continue
        lines += [f"## {title}（{len(rows)}）", ""]
        for m in rows:
            lines.append(f"- [`{m['code']}`]({m['code'].lstrip('$')}.md) — "
                         f"{display_cn(m) if m.get('cn') else '—'}")
        lines.append("")
    pages[PAGES_DIR / "README.md"] = "\n".join(lines).rstrip() + "\n"
    return pages


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="漂移检查：不一致则退出码 1")
    args = ap.parse_args()

    body = build()
    pages = build_pages()
    if args.check:
        bad = False
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != body:
            print(f"indicators drift: {OUT.name}（重跑 python3 tools/gen_indicators.py 更新）")
            bad = True
        for path, text in pages.items():
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                print(f"indicators drift: {path.relative_to(REPO)}")
                bad = True
                break
        stale = set(PAGES_DIR.glob("*.md")) - set(pages) if PAGES_DIR.is_dir() else set()
        if stale:
            names = ", ".join(sorted(p.name for p in stale)[:5])
            print(f"indicators stale pages: {len(stale)} 个（如 {names}）")
            bad = True
        if bad:
            return 1
        print(f"indicators ok: {OUT.name} + {len(pages)} pages")
        return 0
    OUT.write_text(body, encoding="utf-8")
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    for path, text in pages.items():
        path.write_text(text, encoding="utf-8")
    for old in set(PAGES_DIR.glob("*.md")) - set(pages):
        old.unlink()
    print(f"wrote {OUT.name}（{len(body)} bytes）+ {len(pages)} 个指标单页")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
