"""生成 llms.txt / llms-full.txt：AI 友好文档索引与全文拼接（llmstxt.org 规范）。

落地 ROADMAP M4.1：H1 + 摘要块引 + Docs/Key Concepts + 按域索引（单行语义锚点，
随目录自动更新）+「何时不要用」负向节。链接用 GitHub raw URL，AI 可直接抓
markdown 原文；llms-full.txt 按 教程→skill→指南→AI→参考 顺序全文拼接。

用法：
    python3 tools/gen_llms.py            # 重新生成
    python3 tools/gen_llms.py --check    # 漂移检查（CI / pytest 拦截手改）
"""
from __future__ import annotations

import argparse
import inspect
import json
import math
import posixpath
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _introspect import is_internal_catalog_name  # noqa: E402

RAW = "https://raw.githubusercontent.com/open-winmale/wmshare/main"

FULL_PARTS = [
    "README.md",
    "src/wmshare/skills/wmshare/SKILL.md",
    "docs/GUIDE.md",
    "docs/SOLUTIONS.md",   # 三大方案的完整流程（成稿类需求直接读它，不必翻 API 逐接口拼）
    "docs/AI.md",
    "docs/API.md",
]

# docs/INDICATORS.md 约 219 KiB（生成器动态读取实际体积），内联会让 llms-full.txt 大幅膨胀，
# 超出大上下文 agent 的实用预算。改为头部指标族摘要 + 链接，并把预算写成硬断言。
# 2026-11-16 批 C：fmt 行规范化 shape 合同化（+20 KB 文档合同），预算 320K→350K；
# 2026-11-16 W3：etf 九视图组合门面文档（+4 KB），预算 350K→360K；
# 2026-11-19 批次1：pdf_doc 域 + 回购快照/公告类目（+2 KB），预算 360K→399K；
# 2026-11-19 批次3：market.toplist + market.futures 域（+3 KB），预算 399K→406K；
# 真内联 INDICATORS 全文仍会到 ~540 KB，守护语义不变。
# 2026-11-23：futures.bars 历史K线门面（API.md 小节 + GUIDE 期货段 + 计数位），预算 424.6K→426.6K；
# 2026-11-23：futures.query_bars 目录注册（API.md 附录行 + guard manifest 行 + 计数位），预算 426.6K→429K；
# 2026-11-23：外汇(4)+储备(3) 双域（API.md 新章节 + 附录 7 行 + 信封文档），预算 429K→445K；
# 2026-11-23：户数历史（equity.query_holdernum_history）把全文推到 455,468 B，超出上一档 468 B。
# 已先压缩该接口 notes（API.md 不含 notes，无收益）；按先例提预算，一次留出 P2 余量——
# 后续 ⑥⑦⑧⑨ 每个接口在 API.md 约 0.5-0.8 KB，462K 可覆盖 M1+M2。
# 2026-11-23 修正：板块资金流域（19 字段 × 2 接口 + 章节）实际 13.4 KB，465,621 B 再破 462K。
# 2026-11-23 结构化压缩（M2 定案）：API.md 的「附录：全量底层函数目录」占 150 KB+，
# 从 llms-full 中剥掉（保留指向 docs/API.md 的指针）——接口章节仍是全文，长尾目录
# 按需查 API.md。全文回落到 ~310 KB，M2（⑧⑨⑦-B）新增接口有充足余量。
# 2026-12-02：港股盈利预测双口径（query_profit_forecast 口径改写 + 分券商明细
# query_profit_forecast_detail 新接口章节）实测 470,376 B，按先例提预算留余量。
# 2026-12-03：补齐 hk_short 7 字段进 intl.fmt_maps 及 segments.list_sas 字段表后
# 实测 477,105 B（待第二战拆解超级宽表后将显著回落）；按先例微调至 482K。
# 2026-12-04：Wave 1 底座变现（board.market_breadth + macro.calendar，后续衔接 W1-1 /
# W2-1 / W2-2）；实测已达 477.8K，真内联 INDICATORS (226K) 或 API 附录 (186K)
# 会破 660K+，按先例提预算至 520K，守护「不内联 INDICATORS 与 API 附录」语义不变。
# 2026-12-05 文档规范批：when_to_use/boundary/options 全量料源（~150 接口，API.md 内联节
# 相应增长）实测 578,647 B，按先例同步提预算与硬帽至 600K；守护语义不变（不内联
# INDICATORS 全文——test 仍断言其独有 H2 不在文中）。
# 2026-12-07 B1 语料批前置提额：当前 593,992 B 余量 1,008 B，cli.text 三新面 ≈+6~12KB
# 必穿；按先例提预算至 610K、硬帽 615K；守护语义不变。
# 2026-12-07 高管/股东批：610K→614K（实测 610,303 B），硬顶 615K 不变。
# 2026-12-08 行业比较批：五面入册 + 目录树段随动，实测 710,903 B；按先例提预算至
# 720K；守护语义不变（不内联 INDICATORS 全文）。
# 2026-12-08 目录树批：API.md 章内类目分节 + 条目新增使用说明/同族变体/相关接口三小节
# （适用场景料源补齐 DOC_SPEC 回退后 161→219 与 api_pack 对齐），实测 695,117 B；
# 按先例提预算至 700K；守护语义不变（不内联 INDICATORS 全文）。
# 2026-12-08 4.24.0 分部多期批：segments.history（11 行字段 + boundary）入册后
# 实测 725,237 B；724K→732K（须 <733K，见 tests/test_llms_budget.py），并为段 B
# 期次锚点 P0 清欠（14 接口补锚点字段声明）预留约 4–6KB。
# 2026-12-08 字段契约清欠批（D4-A）：R3 容器行字段补齐（decomp monthly/yearly、
# 13F positions/changes、分红日历 events、macro series、statements.ops rows 等）
# 随 API.md 入册，实测 723,703 B；720K→724K（须 <725K，见 tests/test_llms_budget.py），
# 守护语义不变（不内联 INDICATORS 全文）。
# 2026-12-09 4.26.2 专业版补口批：toplist 席位两面入册后实测 756,086 B，
# 穿上一档 755K；4.27.0 coverage_start 另有 +7 接口的覆盖起点说明。两批合并后
# 按先例提预算至 770K、硬顶 772K（须 <774K，见 tests/test_llms_budget.py），
# 守护语义不变（不内联 INDICATORS 全文）。
# 2026-12-21 futures.contracts 文档入册后实测 822,560B，预算 820K→824K；守护语义不变。
# 2026-12-22 idx 语义批：宽度四件套补 when_to_use/boundary/returns_shape + idx 参数说明
# 纠正（勿手写短名），实测 828,186B；预算 824K→833K、硬顶 835K；守护语义不变。
FULL_SIZE_BUDGET = 910_000  # bytes（UTF-8）；硬顶随提额同步（910K：12-31 catchup 批——NAS 快进后 harvest 欠账补齐，+37 码 INDICATORS 摘要/逐码页引用 + SANXIA/EIA 四码 + indices.total_mv 字段表/boundary，实测 900,223，2026-12-31；900K 维持：12-30 4.61.0 批4 段三——valuation.ev_bridge 接口节（字段表+wtu/boundary+示例+相关接口）+ 域表/FRIENDLY 守护行 + 计数 285/309→286/310，实测 900,365，2026-12-30；890K→900K：12-25 4.57.0 AI 路由批——SKILL 决策树 9 行/检索拆词节/北交所口径改写 + GUIDE 2.7 六行 + AI.md 错误对照 3 行 + kline 区间计费文案四处，实测 890,621；856K→890K：12-24 4.55.0 测评批——四域 14 面门面化入册（spot/survey/holdings/fund 接口节+域表/守护行）+ kline 推导三列/holder10 六列扩列 + 批 1 四面声明文案，实测 879,507；852K→856K：12-24 ts-140 仓单日报 futures.wsr 入册——接口节（18 列字段表+wtu/boundary+示例+相关接口）+ 域表/FRIENDLY 守护行，实测 852,498，2026-12-24；833K→845K：12-22 银行资产质量四面收编——4 接口节（字段表+wtu/boundary+示例+相关接口）净增 ≈7.3K + 域表/类 docstring/守护行 ≈3.7K，实测 839,461，2026-12-22；824K→833K：12-22 idx 语义批——宽度四面场景锚+字段表+idx 说明纠正，实测 828,186，2026-12-22；818K→820K：12-19 intl.filing_doc 归档读面收编，实测 818,487，2026-12-19；814K→818K：12-18 宏观时点口径声明批——market.macro/fund.indicators 双接口语义差异 note，实测 815,256，2026-12-18；812K→814K：12-18 港美指数估值暴露批——market.index 覆盖/口径分级 note 增补 +1,065 B，实测 812,774，2026-12-18；…800K→810K：4.43.0 合并后实测 803,268，2026-12-17；810K→812K：12-18 清欠批——etf 八视图声明信封化 + 30 面声明-样本对账补键 + WACC 链入精选组，实测 811,635，2026-12-18）…724K→732K：分部多期；732K→745K：分钟/Tick；745K→747K：4.24.2 锚点/门禁；747K→755K：rptdom 公开化；755K→760K：4.27.0 coverage_start；760K→770K：4.26.2 toplist 席位两面；770K→775K：4.29.0 融资三面+重大事件，实测 770,685；775K→780K：fund 域三面+survey 明细两面，实测 777,374；780K→800K：D-2 锚点批组合面字段表 + 审计 2c 守护扩面 19 函数合同行，实测 793,960；800K→810K：4.43.0 合并后实测 803,268，2026-12-17）

API_APPENDIX_HEADING = "## 附录：底层函数目录"


def _strip_api_appendix(text: str) -> str:
    """剥掉 API.md 的全量函数附录（约 150 KB），换成指向原文的指针。

    llms-full 是「大上下文 agent 直读」物；接口章节（参数/字段/示例）保留全文，
    长尾目录函数表体积大且可用 cat.search / docs/API.md 按需查。
    """
    idx = text.find(API_APPENDIX_HEADING)
    if idx < 0:
        return text
    return (text[:idx].rstrip()
            + "\n\n> 附录「底层函数目录」未内联（约 150 KB）：完整表见 "
            f"[API.md]({RAW}/docs/API.md)，或运行时用 cat.search / cat.function 查询。\n")


_MD_LINK_RE = re.compile(r"(\]\()([^)\s]+)(\))")
_REL_SKIP_PREFIXES = ("http://", "https://", "mailto:", "data:", "#", "/")


def _rewrite_relative_links(body: str, rel: str) -> str:
    """把文档内相对链接重写为 RAW 绝对 URL；锚点/外链/代码块原样保留。

    llms-full.txt 是拼接后的单文件，源文档里的 `API.md` / `../README.md`
    在拼接位置无法解析；统一改写成 llms.txt 已在用的 raw.githubusercontent.com
    前缀，AI 抓取后可直接打开。
    """
    base = Path(rel).parent

    def repl(match: re.Match[str]) -> str:
        target = match.group(2)
        if target.startswith(_REL_SKIP_PREFIXES):
            return match.group(0)
        path, sep, frag = target.partition("#")
        if not path:
            return match.group(0)
        resolved = posixpath.normpath(posixpath.join(str(base), path))
        if resolved == ".." or resolved.startswith("../"):
            return match.group(0)  # 仓库外链接不猜
        absolute = f"{RAW}/{resolved}" + (f"#{frag}" if sep else "")
        return match.group(1) + absolute + match.group(3)

    out: list[str] = []
    in_fence = False
    for line in body.splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            out.append(line)
            continue
        out.append(line if in_fence else _MD_LINK_RE.sub(repl, line))
    return "".join(out)


def _facade_covered_catalog_fns() -> frozenset[str]:
    """FRIENDLY_INDEX 门面所承载的底层目录函数名集合。

    这些函数的 notes/boundary 已随门面接口节内联进本文件（API.md 的
    interface_block 渲染底层料源），digest 再列一遍是纯重复——4.27.0 实测
    188 行 / 76KB 全是重复（12-10 减负批）。组合面（无底层名）由 DOC_SPEC
    承载、不在 digest 遍历范围，互不影响。
    """
    from wmshare.api import FRIENDLY_INDEX
    covered: set[str] = set()
    for row in FRIENDLY_INDEX:
        underlying = row[4] if len(row) > 4 else ""
        for tok in re.findall(r"[a-z][a-z0-9_]*\.[A-Za-z0-9_]+", underlying):
            covered.add(re.sub(r"\[_adj\]$", "", tok))
    return frozenset(covered)


def _function_notes_digest(cat) -> str:
    """附录未内联时保留「函数级注意事项」摘要（坑位不能因体积被藏起来）。

    只列有 notes 的目录函数（函数名 + 中文名 + notes 原文），不带宽表。
    门面承载的函数跳过：其接口节已内联同样的料源（12-10 减负批，-76KB）；
    非门面公开函数（raw/computed 无门面）与域级 notes 是本段独有信息，保留。
    """
    rows: list[str] = []
    covered = _facade_covered_catalog_fns()
    for domain in cat.domains.values():
        # 整域内部（如 fund.statements / rptdom）连 notes 一起略去：域级 notes
        # 常写「domain 取值 fin.xxx」这类内部参数契约，对 Agent 是误导而非指引
        # （它读不到函数，却记住了参数名）。
        if any(is_internal_catalog_name(f.get("name", ""))
               for f in domain.get("functions") or []):
            continue
        dnotes = domain.get("notes") or []
        if dnotes:
            rows.append(f"- **{domain.get('cn') or domain.get('id')} 域**："
                        + "；".join(dnotes))
        for fn in domain.get("functions") or []:
            name = fn.get("name")
            if not name or is_internal_catalog_name(name):
                continue
            if name in covered:
                continue
            # 目录函数合同里的 notes 是 yaml 与上游 inventory 注解的合并结果
            # （indices.weights 等坑位只在 inventory 侧），必须走 cat.function。
            meta = cat.function(name) or {}
            notes = meta.get("notes") or fn.get("notes") or []
            # boundary（2026-12-04 M 批）：只渲染这一行短文本——when_to_use 问法列表
            # 不进 llms-full（问法属检索面，见 fields.json/openapi）
            bnd = str((meta.get("boundary") or fn.get("boundary") or "")).strip()
            if bnd and notes:
                rows.append(f"- `{name}`（{fn.get('cn') or ''}）：" + "；".join(notes)
                            + f"｜**边界**：{bnd}")
                continue
            if bnd:
                rows.append(f"- `{name}`（{fn.get('cn') or ''}）：**边界**：{bnd}")
                continue
            if not notes:
                continue
            rows.append(f"- `{name}`（{fn.get('cn') or ''}）：" + "；".join(notes))
    if not rows:
        return ""
    return ("## 函数级注意事项（全量函数附录未内联，坑位摘要）\n\n"
            + "\n".join(rows))


def _indicators_brief(cat) -> str:
    """llms-full 头部：按目录生成指标族导航，不内联 INDICATORS 全文。"""
    groups = cat.metric_groups()
    total = sum(g["count"] for g in groups)
    lines = [
        "## 指标族摘要（全量指标码见 INDICATORS.md，未内联进本文件）",
        "",
        f"目录声明 {len(groups)} 个指标族 / {total} 个精选指标码；"
        f"全量指标码共 {cat.stats()['metric_catalog_total']} 个。"
        f"按 [INDICATORS]({RAW}/docs/INDICATORS.md) 查码，禁止自算已有指标。",
        "",
    ]
    lines += [f"- `{g['id']}` {g['cn']}（{g['domain']}）：{g['count']} 个"
              for g in groups]
    return "\n".join(lines)


def _guard_manifest_lines(cat) -> str:
    """单位/守护声明的机器可读段（SDK 侧出口，不依赖上游 inventory）。

    llms.txt / llms-full.txt 是 agent 直读的上下文；此前单位口径只有自然语言描述，
    逐函数声明藏在 cat.function() 里。这里按 JSON 逐条列出，agent 可在取数前解析。
    """
    # 内部命名空间（如 rptdom）不对外露出底层函数名：其友好接口的单位声明
    # 已在 openapi.json 的 x-wmshare-guards 中按 operation 给出，此处不重复列。
    manifest = {k: v for k, v in cat.guard_manifest().items()
                if not is_internal_catalog_name(k)}
    lines = [
        "## 单位与守护声明（机器可读）",
        "",
        f"> 共 {len(manifest)} 个函数带 units / ranges / checks 声明；"
        "每行 `` `函数名`: JSON ``，键为 units（换算）/ ranges（量级界）/ checks（不变量）。"
        "SDK 在返回前按声明换算并校验，违例抛 DataError；原生口径用 `_units=\"native\"`。"
        "内部命名空间的函数声明见 openapi.json 的 `x-wmshare-guards`（按友好接口）。",
        "",
    ]
    lines += [f"- `{name}`: {json.dumps(guards, ensure_ascii=False, sort_keys=True)}"
              for name, guards in manifest.items()]
    lines.append("")
    return "\n".join(lines)


def _domain_line(domain: dict, facade: list[str]) -> str:
    desc = (domain.get("description") or "").strip()
    head = desc.split("。")[0].strip() if desc else ""
    # 4.31.0：阈值 72 → 200。72 字会把 corp.equity 的「公司投资/回购/解禁」
    # 整段切掉（用户反馈「股东数据/公司投资看不到」的成因之一）；llms.txt
    # 是 AI 检索索引面，截断后半句的能力词等于让 AI 查不到那些接口。
    if len(head) > 200:
        head = head[:199].rstrip("，、：: ") + "…"
    via = f"（cli.{' / cli.'.join(facade)}）" if facade else ""
    return f"- `{domain['id']}`（{domain['cn']}）{via}：{head or '见 API.md'}"


def build_llms_txt() -> str:
    import wmshare
    from wmshare.api import (
        _FRIENDLY_NS_TO_CATALOG,
        CHAPTER_GROUPS,
        CHAPTERS,
        COMPOSITE_METHODS,
        FRIENDLY_GROUPS,
        FRIENDLY_INDEX,
        FRIENDLY_NAMESPACES,
    )

    cat = wmshare.load()
    stats = cat.stats()
    # 全市场代码池随包增长：批量请求数动态派生，杜绝「5,691 家 / 12 次」之类硬编码漂移。
    n_cn = stats["symbols"]["cn"]
    batches = math.ceil(n_cn / 500)
    n_examples = len(list((REPO / "examples").glob("[0-9][0-9]_*.py")))
    composite_total = sum(len(methods) for methods in COMPOSITE_METHODS.values())
    friendly_total = len(FRIENDLY_INDEX) + composite_total
    facade_by_domain: dict[str, list[str]] = {}
    for ns, cat_ns in _FRIENDLY_NS_TO_CATALOG.items():
        for d in cat.domains.values():
            if d["id"] == cat_ns or d["id"].endswith("." + cat_ns):
                facade_by_domain.setdefault(d["id"], []).append(ns)
                break

    out = [
        "# wmshare",
        "",
        f"> 赢麻了个人金融数据库的 Python SDK：覆盖 A 股、港股、美股，{stats['domains']} 个数据域、"
        f"{stats['functions']} 个底层函数、{stats['metric_catalog_total']} 个指标码、"
        f"{len(FRIENDLY_INDEX)} 个核心接口 + {composite_total} 个组合接口"
        f"（共 {friendly_total} 个 friendly API）。BSD-3-Clause 开源；取数需开放平台凭证"
        "（单 Key：环境变量 WMSHARE_API_KEY；旧版双 Key：WMSHARE_CLIENT_ID / WMSHARE_CLIENT_SECRET，见 README）。",
        "",
        "## Docs",
        "",
        f"- [README]({RAW}/README.md)：数据资产标语、三层入口（主站/开放平台/SkillHub）、"
        "12 章数据表（Deep-link 到开放平台逐接口文档）、示例与截图、上手教程、按需取数纪律",
        f"- [English Quickstart]({RAW}/docs/QUICKSTART_EN.md)：英文快速上手（免注册首调 / 长期额度 / 批量与单位契约）",
        f"- [三大方案 SOLUTIONS]({RAW}/docs/SOLUTIONS.md)：财报解读 / 可转债全景 / 股息全景——"
        "数据面 → 分步流程 → 产出物 → EC → 口径坑位 → 可运行示例",
        f"- [示例报告]({RAW}/docs/samples/README.md)：真实产出样例（含数据截止日与一键复现命令）",
        f"- [使用指南 GUIDE]({RAW}/docs/GUIDE.md)：单票菜谱、完整意图表（§2.7）、批量取数、多市场、pandas、故障排查",
        f"- [指标库 INDICATORS]({RAW}/docs/INDICATORS.md)：全量指标码按族导航——命名语法、"
        "11 组精选口径、死码清单与场景速查（先查码，禁止自算已有指标）",
        f"- [指标单页索引]({RAW}/docs/indicators/README.md)：逐码一页（类型/市场/单位/"
        "取数示例），长尾检索与 AI 引用入口",
        f"- [AI 用法]({RAW}/docs/AI.md)：MCP server、skill、文档上下文与报错驱动的 Agent 接入路径",
        f"- [API 参考]({RAW}/docs/API.md)：{len(FRIENDLY_INDEX)} 个核心接口 + "
        f"{composite_total} 个组合接口的参数 / 返回 / 单位口径（字段字典 "
        f"[fields.json]({RAW}/docs/fields.json)）",
        f"- [限制与配额]({RAW}/docs/LIMITS.md)：单次/批量/限流/重试硬限制、"
        "先估后取（`cli.cost_estimate`）与取数配方",
        f"- [错误码]({RAW}/docs/ERRORS.md)：异常层级 + 全部 `code`（含义/可重试/处理）",
        f"- [数据日历]({RAW}/docs/DATA_CALENDAR.md)：各数据集更新频率与过期阈值；"
        f"[兼容政策]({RAW}/docs/COMPATIBILITY.md)：弃用窗口与迁移表",
        f"- [Agent Skill]({RAW}/src/wmshare/skills/wmshare/SKILL.md)：随包分发的 agent 用法合同"
        "（目录先行、单位铁律、决策树、坑位）",
        f"- [可运行示例]({RAW}/examples/README.md)：{n_examples} 个编号示例"
        "（全部支持演示客户端离线试跑），CI 端到端覆盖",
        f"- [CHANGELOG]({RAW}/CHANGELOG.md)：版本历史",
        "",
        "## Key Concepts",
        "",
        "- **单位铁律**：比率/涨跌幅/分位一律小数（0.0396 = 3.96%、0.42 = 42% 分位），"
        "金额=元、量=股，全库无例外（宽度接口 *_pct 1.x 曾为百分数，2.0 起统一小数）；"
        "门面查询/序列默认 DataFrame 且 date 升序（旧→新），面板/时序组合面为 "
        "统一信封 {ok, as_of, data, meta}；底层 cli.call 保持行数组",
        "- **目录先行**：`wmshare.load()` 后 `cat.search(\"中文\")` 检索函数与指标码、"
        '`cat.function(name)["params"]` 查合同；禁止编造指标码（未知名在发请求前即报错）',
        "- **指标码命名**：`$主题+[窗口 3Y/5Y/10Y]+[统计量 TTM/YOY/AVG/MIN/TREND]+[_LAST]`；"
        "族前缀 `$PCT_*` 历史分位、`$ID_*` 行业均值、`$CUR_IND_*` 行业内分位、"
        "`$INDEX_*` 指数层、`$FUT_*` 期货主力——先查 `cat.search`，"
        "禁止自算已有指标（eval 按标的数逐票计费 EC，预置码便宜得多）",
        "- **MCP 优先**：`pip install \"wmshare[mcp]\"` 后先用 `wmshare_search` / "
        "`wmshare_contract`，再用 quote/history/metrics/company/screen/disclosures/batch/call",
        "- **按需取数优先，多标的走批量**：服务端对并发与请求次数有硬限制"
        "（免费版 / 基础版 / 专业版档位不同，实时配额与限速以 https://open.winmale.com/benefits 为准），逐票循环必撞限；"
        f"`cli.batch_all(name, codes)` 把 A 股 {n_cn:,} 家压成 {batches} 次请求，"
        "但**批量只省请求不省 EC**（EC 按服务端物化行计）——先 `cli.cost_estimate` 再取，"
        "K 线按需 `n=` 取小、不要一次拉很长区间；容错用批级 `on_batch_error=\"skip\"`，"
        "勿用票级逐票放大；一个批次只能同一个市场",
        "- **多市场**：`Client(market=\"cn\"/\"hk\"/\"us\")` 缺省 cn；"
        "港美专项（CCASS/沽空/评级）挂在对应市场客户端的 cli.intl 上",
        "- **数据守护**：每次返回做量级与不变量校验，违例抛 DataError（数据在报警，勿吞）",
        "",
        "## Data Domains",
        "",
    ]
    for d in cat.domains.values():
        out.append(_domain_line(d, facade_by_domain.get(d["id"], [])))

    # 目录树（2026-12-08）：章 → 类目两级导航，接口级归属见 FRIENDLY_GROUPS；
    # 与 API.md 章节分节、api_pack 条目级 group 同源（gen_api_docs 同批落地）。
    # 只列两级与接口计数，不展开接口清单（llms.txt 是导航层，接口由
    # API.md / cat.search 承载）；组合接口计在各章总数内。
    ns_chapter = {ns: title for title, nss in CHAPTERS for ns in nss}
    tree: dict[str, dict[str, int]] = {title: {} for title, _ in CHAPTERS}
    for _, ns, method, _, _ in FRIENDLY_INDEX:
        g = FRIENDLY_GROUPS[(ns, method)]
        tree[ns_chapter[ns]][g] = tree[ns_chapter[ns]].get(g, 0) + 1
    for ns, methods in COMPOSITE_METHODS.items():
        for m in methods:
            g = FRIENDLY_GROUPS[(ns, m)]
            tree[ns_chapter[ns]][g] = tree[ns_chapter[ns]].get(g, 0) + 1
    out += [
        "",
        "## Interface Catalog Tree",
        "",
        f"{len(CHAPTERS)} 章 × 章内业务类目；接口级唯一归属（同命名空间可跨类目），"
        "与 [API.md]({RAW}/docs/API.md) 章节分节同源。".replace("{RAW}", RAW),
        "",
    ]
    for title, _ in CHAPTERS:
        cats = [f"{g}({tree[title].get(g, 0)})" for g in CHAPTER_GROUPS[title]
                if tree[title].get(g)]
        total = sum(tree[title].values())
        out.append(f"- **{title}**（{total}）：{' · '.join(cats)}")
    out.append("")

    # 组合接口必须显式列出：它们是 cli.* 门面的一部分（只是底层不是单一目录函数），
    # 只靠按域索引会漏掉，AI 文档挖掘容易误判成「没有这个 cli 接口」。
    if composite_total:
        out += [
            "",
            "## Composite Interfaces",
            "",
            "以下方法同样是 `cli.<命名空间>.<方法>()` 门面，可直接调用；区别只在于底层不是"
            "单一目录函数，而是跨多个接口 + 本地计算串成一条链路。**取数仍走客户端**"
            "（请求次数与 EC 照常计，EC 按请求行数），本地只负责规则与汇总；对应的纯计算"
            "内核在 `wmshare` 的子包里（如 `wmshare.backtest.run_backtest`、"
            "`wmshare.cb.valuation`），自备数据时不联网、不计 EC。",
            "",
        ]
        for ns in sorted(COMPOSITE_METHODS):
            cls = FRIENDLY_NAMESPACES[ns]
            for method in sorted(COMPOSITE_METHODS[ns]):
                fn = getattr(cls, method)
                sig = str(inspect.signature(fn)).replace("(self, ", "(").replace("(self)", "()")
                summary = (inspect.getdoc(fn) or "").strip().splitlines()
                out.append(f"- `cli.{ns}.{method}{sig}`："
                           f"{summary[0] if summary else ''}")
    out += [
        "",
        "## When NOT to use",
        "",
        "- 不是撮合级/组合级回测引擎（单股均线买卖点回测用 `cli.backtest.run`：次日开盘成交、"
        "T+1、整手、固定费用，不复现盘口与分红税），不是数据库（数据经云端 API 运行时获取）",
        "- 场外/LOF/货基基金（仅场内 ETF 九视图）、期权、债券（可转债除外）未覆盖；"
        "期货经 `$FUT_*` 指标码 + `fut_symbol` 覆盖（主力连续日/周/月）",
        "- 美股日 K 已日更（周/月 K 由日线派生）；最新价量用 `cli.kline.live / snapshot`",
        "- 港股十大流通股东与回购上游有管线、SDK 接口待路由（见 CHANGELOG/ROADMAP）",
        "",
        _guard_manifest_lines(cat),
        "## Optional",
        "",
        f"- [openapi.json]({RAW}/docs/openapi.json)：OpenAPI 3.1 机器可读合同",
        f"- [llms-full.txt]({RAW}/llms-full.txt)：本页所列文档拼接（接口章节全文；API 全量函数附录与指标库全文未内联，按需查原文）",
        f"- 指标库全文约 {(REPO / 'docs/INDICATORS.md').stat().st_size // 1024} KiB "
        "**未内联**进 llms-full.txt：头部只给指标族摘要，"
        f"全量指标码按 [INDICATORS]({RAW}/docs/INDICATORS.md) 取原文",
        f"- [CONTRIBUTING]({RAW}/CONTRIBUTING.md)：贡献门禁与内容规范",
        "",
    ]
    return "\n".join(out)


def build_llms_full_txt() -> str:
    import wmshare

    cat = wmshare.load()
    parts = ["# wmshare — Full Documentation\n\n"
             "> 由 tools/gen_llms.py 生成（README + skill + 指南 + AI 用法 + API 参考全文）。"
             "\n\n" + _indicators_brief(cat) + "\n\n"
             + _guard_manifest_lines(cat) + "\n"]
    for rel in FULL_PARTS:
        body = (REPO / rel).read_text(encoding="utf-8")
        body = _rewrite_relative_links(body, rel)
        if rel == "docs/API.md":
            body = _strip_api_appendix(body) + "\n\n" + _function_notes_digest(cat)
        parts.append(f"\n\n---\n\n<!-- 来源：{rel} -->\n\n{body.strip()}")
    content = parts[0] + "".join(parts[1:]) + "\n"
    size = len(content.encode("utf-8"))
    if size > FULL_SIZE_BUDGET:
        raise ValueError(
            f"llms-full.txt 体积 {size} B 超过预算 {FULL_SIZE_BUDGET} B；"
            "不要内联 docs/INDICATORS.md（约 219 KiB，实际体积动态读取），改用指标族摘要 + 链接")
    return content


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="漂移检查：不一致则退出码 1")
    args = ap.parse_args()

    targets = {"llms.txt": build_llms_txt(), "llms-full.txt": build_llms_full_txt()}
    failed = False
    for name, content in targets.items():
        path = REPO / name
        if args.check:
            current = path.read_text(encoding="utf-8") if path.exists() else ""
            if current != content:
                print(f"llms drift: {name}（重跑 python3 tools/gen_llms.py 更新）")
                failed = True
        else:
            path.write_text(content, encoding="utf-8")
            print(f"wrote {name}（{len(content)} bytes）")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
