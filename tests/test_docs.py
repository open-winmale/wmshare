"""文档-代码一致性门禁：README / API.md / quickstart 与目录、签名必须逐项对得上。

覆盖三类漂移：
  1. 计数与清单：文档里的域数/函数数/接口数/指标数、核心接口表、指标组表、附录函数表
  2. 参数与示例：表格参数 == 方法签名；每个示例真实可执行；README 代码块可运行
  3. 表述与口径：docstring 参数名存在、单位口径（小数/百分数）与目录一致

这些测试独立于生成器实现（直接解析文档文本 + inspect 签名），能抓住生成器本身的 bug。
"""
from __future__ import annotations

import ast
import inspect
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from wmshare.api import (
    _FRIENDLY_NS_TO_CATALOG,
    COMPOSITE_METHODS,
    FRIENDLY_INDEX,
    FRIENDLY_NAMESPACES,
    GENERATED_NAMESPACES,
)
from wmshare.catalog import load

REPO = Path(__file__).resolve().parents[1]
API_MD = (REPO / "docs" / "API.md").read_text(encoding="utf-8")
README = (REPO / "README.md").read_text(encoding="utf-8")
GUIDE_MD = (REPO / "docs" / "GUIDE.md").read_text(encoding="utf-8")
AI_MD = (REPO / "docs" / "AI.md").read_text(encoding="utf-8")
CAT = load()

# 每接口小节（gen_api_docs.interface_block 的输出合同）：
#   #### `cli.ns.method` — 中文名 → 输入参数表 →（输出字段表 | 输出说明行）→ 示例代码块
IFACE_HEAD = re.compile(r"^#### `cli\.(\w+)\.(\w+)` — (.+)$")
PARAM_ROW = re.compile(r"^\| `(\w+)` \| ([\w?]+) \| (是|否) \| (.*?) \| (.*?) \|$")
GROUP_HEAD = re.compile(r"^#### 指标组 (.+?)（([\w.]+)）$")
GROUP_ROW = re.compile(r"^\| `(\$[\w.]+)` \| (.*?) \| (.*?) \|$")
FN_ROW = re.compile(r"^\| `([a-z][\w]*\.[a-z][\w]*)` \| (.*?) \| (?:原始数据|指标) \|")

# 签名注解 → 文档 json 类型（与 gen_api_docs/_introspect 的映射语义一致，独立复刻防同错）
_ANN2JSON = {"str": "string", "int": "integer", "float": "number", "bool": "boolean",
             "list": "array", "list[str]": "array", "dict": "object",
             "dict[str, Any]": "object", "Any": "object"}


def interface_blocks() -> list[dict]:
    """解析 API.md 的每接口小节为结构化块（ns/method/cn/params/ret/example）。"""
    blocks: list[dict] = []
    cur: dict | None = None
    in_example = False
    for line in API_MD.splitlines():
        if line.startswith("#"):  # 任何标题终止当前块（含新接口/指标组/附录域）
            in_example = False
            m = IFACE_HEAD.match(line)
            if m:
                cur = {"ns": m.group(1), "method": m.group(2), "cn": m.group(3),
                       "params": [], "ret": "", "example": None}
                blocks.append(cur)
            else:
                cur = None
            continue
        if cur is None:
            continue
        if in_example:
            if line.strip() == "```":
                in_example = False
            elif cur["example"] is None and line.strip():
                cur["example"] = line
            continue
        if line.strip() == "```python":
            in_example = True
            continue
        if (pm := PARAM_ROW.match(line)):
            cur["params"].append(pm.groups())
        elif line.startswith("**输出**："):
            cur["ret"] = line[len("**输出**："):].strip()
    return blocks


def core_rows() -> list[tuple[str, str, str, str, str]]:
    """兼容旧形态：[(ns, method, params_cell, ret, example)]（params_cell 已弃用为空）。"""
    return [(b["ns"], b["method"],
             "|".join(p[0] for p in b["params"]), b["ret"], b["example"])
            for b in interface_blocks()]


def _expected_params(ns: str, method: str) -> list[tuple[str, str, str, str]]:
    """签名 → (参数, json类型, 必填, 默认) 期望行（默认渲染规则与生成器一致）。"""
    sig = inspect.signature(getattr(FRIENDLY_NAMESPACES[ns], method))
    out = []
    for name, p in sig.parameters.items():
        if name == "self" or name.startswith("_"):
            continue
        ann = p.annotation if isinstance(p.annotation, str) else str(p.annotation)
        base = ann.split("|", 1)[0].strip()
        jt = _ANN2JSON.get(ann.strip()) or _ANN2JSON.get(base, "object")
        has_default = p.default is not inspect.Parameter.empty
        out.append((name, jt, "否" if has_default else "是",
                    repr(p.default) if has_default else "—"))
    return out


class FakeSession:
    """离线传输：token + eval 固定成功，返回列表（覆盖 last() 取首行的形态）。"""

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        class R:
            status_code = 200
            text = "{}"
            headers = {}

            def raise_for_status(self):
                pass

            def json(self):
                if url.endswith("/v1/oauth/token"):
                    return {"data": {"access_token": "tok", "expires_in": 3600}}
                lines = (json or {}).get("xs_lines") or []
                # futures 门面：store 直读行（futures.query_bars）
                if any("futures.query_bars" in ln for ln in lines):
                    return {"success": True, "data": {"result": [{
                        "date": d, "symbol": "cn.AL.SHF",
                        "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5,
                        "settle": 1.4, "pre_settle": 1.3, "volume": 100,
                        "amount": 1.0e6, "oi": 200, "oi_chg": 5,
                        "percent": 0.001,
                    } for d in ("2026-08-31", "2026-09-30", "2026-10-30")]}}
                # futures.bars 组合面：sas/vals 两列点读（存量桩，保留兼容）
                if any("RANGE(pts" in ln for ln in lines):
                    return {"success": True, "data": {"result": {
                        "sas": ["2026:M2", "2026:M1"],
                        "vals": [[1.0] * 8, [2.0] * 8]}}}
                # statements.ops（4.17.0）：经营域二维表卡形态
                if any('rptdom.ops("' in ln for ln in lines):
                    return {"success": True, "data": {"result": {
                        "sym": "600497", "domain": "ops.reserves",
                        "cn": "资源储量", "periods": [2024],
                        "columns": [{"key": "resource", "cn": "资源量", "unit": "吨"}],
                        "rows": [{"period": "2024-12-31",
                                  "product_raw": "驰宏锌锗合计/铅",
                                  "resource": 1760558.0, "reserve": 720114.0}]}}}
                # statements.coverage（4.18.0）：单票覆盖体检卡形态
                if any('rptdom.coverage("' in ln for ln in lines):
                    return {"success": True, "data": {"result": {
                        "sym": "600519", "period": "2025",
                        "domains": [
                            {"domain": "ops.production_sales", "cn": "产销量",
                             "has_data": True, "periods": [2025, 2024]},
                            {"domain": "ops.reserves", "cn": "资源储量",
                             "has_data": False, "periods": []},
                        ],
                        "has_data_count": 1}}}
                # board.highlow 信封：门面校验 ok/total/direction 形态
                if any("board.highlow(" in ln for ln in lines):
                    return {"success": True, "data": {"result": {
                        "ok": True, "schema": "cn-board-highlow/v2",
                        "indicator": "hi60", "window": "60d", "direction": "high",
                        "total": 1, "page": 1, "size": 20, "pages": 1,
                        "sort": "range_position", "desc": True, "as_of": "2026-12-04",
                        "rows": [{"symbol": "600519", "name": "贵州茅台",
                                  "industry": "白酒", "board": "上交所主板",
                                  "last_price": 1500.0, "pct_chg": 0.01,
                                  "amount": 1.0e9, "total_mv": 1.9e12,
                                  "turnover_rate": 0.003,
                                  "range_position": 1.0, "is_st": False}]}}}
                # window_stats 的脚本显式返回 MAP（rows/dps/total）
                if any("bonus.query_list" in ln for ln in lines) and \
                        any('"rows"' in ln for ln in lines):
                    return {"success": True,
                            "data": {"result": {"rows": [], "dps": 0.0, "total": 0.0}}}
                return {"success": True, "data": {"result": [{"ok": True}]}}
        return R()


@pytest.fixture(scope="module")
def cli():
    from wmshare.client import Client
    return Client(base_url="https://t", client_id="i", client_secret="s",
                  catalog=CAT, session=FakeSession())


def test_block_parser_finds_all_interfaces():
    """块解析器必须恰好解析出 FRIENDLY_INDEX 数量的小节（防解析器自身漏块）。"""
    blocks = interface_blocks()
    assert len(blocks) == len(FRIENDLY_INDEX), \
        f"解析出 {len(blocks)} 个接口小节，FRIENDLY_INDEX 有 {len(FRIENDLY_INDEX)} 个"
    keys = [(b["ns"], b["method"]) for b in blocks]
    assert len(set(keys)) == len(keys), "接口小节重复（目录树分节吞块/错位）"


# ---------------------------------------------------------------- 目录树结构守卫
def test_friendly_groups_cover_all_interfaces():
    """目录树类目必须覆盖核心 + 组合接口全集，无缺漏、无幽灵登记。"""
    from wmshare.api import FRIENDLY_GROUPS
    core = {(ns, m) for _, ns, m, _, _ in FRIENDLY_INDEX}
    comp = {(ns, m) for ns, ms in COMPOSITE_METHODS.items() for m in ms}
    keys = set(FRIENDLY_GROUPS)
    assert keys == core | comp, (
        f"FRIENDLY_GROUPS 缺登记：{sorted((core | comp) - keys)}；"
        f"多余登记：{sorted(keys - core - comp)}")


def test_api_md_tree_chapter_category_interface():
    """API.md 必须「章 → 类目 → 接口」三级组织：类目序在册、无 ns 平铺回退、
    接口类目不越章（Datayes 式目录树的防漂移守卫）。"""
    from wmshare.api import CHAPTER_GROUPS, CHAPTERS, FRIENDLY_GROUPS
    core_md = API_MD.split("# 核心接口参考（按资产类别）", 1)[1] \
        .split("## 附录：", 1)[0]
    flat = [ln for ln in core_md.splitlines()
            if ln.startswith("### ") and re.search(r"`cli\.\w+`", ln)]
    assert not flat, f"出现命名空间平铺回退：{flat[:5]}"
    ns_chapter = {ns: title for title, nss in CHAPTERS for ns in nss}
    sections = re.split(r"^## (.+)$", core_md, flags=re.M)
    titles = []
    for i in range(1, len(sections) - 1, 2):
        title, body = sections[i].strip(), sections[i + 1]
        titles.append(title)
        cats = re.findall(r"^### (.+)$", body, flags=re.M)
        assert cats == CHAPTER_GROUPS.get(title), \
            f"章[{title}] 类目序漂移：{cats}"
        owned = {(ns, m) for _, ns, m, _, _ in FRIENDLY_INDEX
                 if ns_chapter.get(ns) == title}
        owned |= {(ns, m) for ns in CHAPTERS[[t for t, _ in CHAPTERS]
                                             .index(title)][1]
                  for m in COMPOSITE_METHODS.get(ns, ())}
        for key in owned:
            assert FRIENDLY_GROUPS[key] in CHAPTER_GROUPS.get(title, []), \
                f"接口 {key} 类目[{FRIENDLY_GROUPS[key]}] 越出章[{title}]"
    assert titles == [t for t, _ in CHAPTERS], f"章序漂移：{titles}"


# ---------------------------------------------------------------- 计数与清单
def test_api_md_counts_match_catalog():
    groups = sum(len(d.get("metric_groups") or []) for d in CAT.domains.values())
    metrics = CAT.metrics["count"]
    assert f"共 **{len(CAT.domains)}** 个数据域" in API_MD
    assert f"**{len(FRIENDLY_INDEX)}** 个核心接口" in API_MD
    assert f"**{groups}** 个指标组" in API_MD
    assert f"{metrics} 个指标代码" in API_MD
    assert f"底层函数全量 {CAT.stats()['functions']} 个" in API_MD
    assert "文末折叠附录收录" in API_MD  # 附录只收录可见面（doc_hidden 过滤），头部必须带收录数


def test_readme_counts_match_catalog():
    stats = CAT.stats()
    groups = sum(len(d.get("metric_groups") or []) for d in CAT.domains.values())
    curated = sum(len(g.get("metrics") or []) for d in CAT.domains.values()
                  for g in d.get("metric_groups") or [])
    assert f"{stats['functions']} 个底层函数" in README
    assert f"{len(FRIENDLY_INDEX)} 个核心接口" in README
    assert f"{stats['metric_catalog_total']} 个指标代码" in README
    assert f"{len(CAT.domains)} 个数据域" in README
    assert f"{groups} 个指标组" in README
    assert f"{curated} 个精选常用指标代码" in README


def test_examples_count_matches_dir():
    """示例数按目录真值动态互校（README 与课程表都必须等于实际脚本数）。"""
    n = len(list((REPO / "examples").glob("[0-9][0-9]_*.py")))
    assert f"{n} 个编号示例" in README
    assert f"{n} 个示例" in (REPO / "examples" / "README.md").read_text(encoding="utf-8")


def test_readme_documents_mcp_stdio():
    """MCP 只走 stdio：文档必须写明，且不得出现本地端口号。"""
    assert "stdio" in README
    assert "stdio" in AI_MD
    assert "8765" not in README


def test_api_md_batch_example_uses_native_route():
    """API.md 的批量示例必须写 1 次（kline.snapshot 原生路由），不能回退到 11。"""
    assert "原生批量路由 1 次" in API_MD
    assert "5375 1" in API_MD


def test_readme_documents_inventory_reconciliation():
    """用户文档必须解释 inventory 与 catalog 的函数数差额（内部 helper / 待收编）。

    差额由两类构成且都须显式登记（tools/validate_catalog.py 的
    INTERNAL_HELPERS / DEFERRED_SURFACES）——README 用一句话交代总数即可，
    但总数必须与 inventory 对得上，防「上游加了函数文档还停在旧数」。
    """
    inv = json.loads((REPO / "src" / "wmshare" / "_catalog" / "generated"
                      / "inventory.json").read_text(encoding="utf-8"))
    stats = CAT.stats()
    gap = inv["function_count"] - stats["functions"]
    head = f"inventory {inv['function_count']} = {stats['functions']} 对外"
    assert head in README, f"README 缺少对账串「{head}」"
    line = next(ln for ln in README.splitlines() if head in ln)
    # 只取「对外」之后、右括号之前那段（后面还有「249 个核心接口」，不能混进来）
    tail = line.split("对外", 1)[1].split("）", 1)[0]
    parts = [int(n) for n in re.findall(r"(\d+) 个", tail)]
    assert sum(parts) == gap, f"README 差额 {parts} 之和 {sum(parts)} != {gap}：{line}"


def test_docs_no_stale_counts():
    """防回归：过时计数/日期口径不得重现（127 曾滞后两个版本、2,639 滞后一个目录代际）。

    2026-11-19 扩围：扫描面此前只含 README/GUIDE/AI/docs-README，漏掉
    QUICKSTART_EN、METRIC_ADAPTER、examples/README 与 server.json——而这三类
    恰好是对外推广最先被引用的地方（server.json 是 MCP Registry 的机器可读描述）。
    """
    stale = ("2,639", "2639", "2197", "116 个核心接口",
             "127 个 friendly", "12 个编号示例", "129 个核心接口",
             "2,752", "2752", "316 个", "150 个核心接口", "167 个",
             # 2026-11-23：GUIDE FAQ 的「328 个函数」滞后于目录真实值（345），
             # 且 GUIDE 的计数不受 test_counts 动态互校覆盖——只能靠黑名单兜。
             "328 个",
             # 2026-11-24：示例数（22/29）、两处无门禁函数计数（331/298）
             # 与 kline.snapshot 批量请求数（11）已清除。
             "22 个示例", "29 个示例", "331 函数", "298 个公开函数",
             "5,375 11", "5375 11", "109 个数据集",
             # 2026-12-03：DATA_CALENDAR 增「市场广度」后为 154；127 长期未门禁拦下。
             "127 个数据集", "153 个数据集")
    docs = {
        "README.md": README,
        "docs/GUIDE.md": GUIDE_MD,
        "docs/AI.md": AI_MD,
        "docs/README.md": (REPO / "docs" / "README.md").read_text(encoding="utf-8"),
        "docs/QUICKSTART_EN.md": (REPO / "docs" / "QUICKSTART_EN.md").read_text(
            encoding="utf-8"),
        "docs/METRIC_ADAPTER.md": (REPO / "docs" / "METRIC_ADAPTER.md").read_text(
            encoding="utf-8"),
        "examples/README.md": (REPO / "examples" / "README.md").read_text(encoding="utf-8"),
        "server.json": (REPO / "server.json").read_text(encoding="utf-8"),
    }
    for name, text in docs.items():
        hit = [s for s in stale if s in text]
        assert not hit, f"{name} 残留过时计数：{hit}"

    # 快照日期：只拦「当成当前快照发布日期」的写法。带日期的历史实测引用
    #（如「实测（2026-10-30，免费档，当时全市场 5,691 家）」）是允许的——那类
    # 记录的是当时的事实，抹掉日期反而更糟。
    stale_snapshot = re.compile(
        r"(?:快照[^。\n]{0,12}2026-10-30|captured 2026-10-30|"
        r"2026-10-30[^。\n]{0,6}(?:固定快照|快照))")
    for name, text in docs.items():
        m = stale_snapshot.search(text)
        assert m is None, f"{name} 仍把 2026-10-30 写成当前快照日：{m.group(0)!r}"


def test_api_module_docstring_counts_match_catalog():
    """门面模块 docstring 的底层函数计数必须与目录一致（曾停留 155 而目录已 164）。"""
    src = (REPO / "src" / "wmshare" / "api" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r"(\d+) 个底层函数零遮蔽", src)
    assert m, "模块 docstring 缺少底层函数计数"
    assert int(m.group(1)) == CAT.stats()["functions"], \
        "api/__init__.py 模块 docstring 的函数计数与目录漂移"


def test_api_md_core_interfaces_exact():
    blocks = interface_blocks()
    got = [(b["ns"], b["method"]) for b in blocks]
    want = [(ns, m) for _, ns, m, _, _ in FRIENDLY_INDEX]
    assert sorted(got) == sorted(want), "核心接口小节与 FRIENDLY_INDEX 不一致"
    assert len(got) == len(set(got)), "核心接口小节存在重复"


def test_api_md_params_match_signatures():
    for b in interface_blocks():
        expected = _expected_params(b["ns"], b["method"])
        got = [(p[0], p[1], p[2], p[3].strip("`")) for p in b["params"]]
        assert got == expected, \
            f"{b['ns']}.{b['method']} 文档参数表 {got} != 签名 {expected}"


def test_api_md_last_rows_are_map():
    """last() 包装返回单行/None，输出必须是字段表（MAP 形态），不得沿用底层数组。"""
    # moneyflow.last 已于 4.25.0 移除（重叠收缩）：MAP 形态期望集只余 kline/dividend
    wanted = {("kline", "last"), ("dividend", "last")}
    seen = set()
    for b in interface_blocks():
        key = (b["ns"], b["method"])
        if key in wanted:
            seen.add(key)
            block = _block_text(b)
            assert "**输出字段**" in block, f"{key}: 期望字段表形态"
            assert "**输出**：ARR" not in block, f"{key}: 不得是数组说明"
    assert seen == wanted


def _block_text(block: dict) -> str:
    """块起止之间的原文（用于形态断言）：从接口标题到下一个标题。"""
    lines = API_MD.splitlines()
    start = None
    for i, ln in enumerate(lines):
        if ln.startswith(f"#### `cli.{block['ns']}.{block['method']}`"):
            start = i
            break
    assert start is not None
    out = []
    for ln in lines[start + 1:]:
        if ln.startswith("#"):
            break
        out.append(ln)
    return "\n".join(out)


def test_indicator_units_documented_as_decimal():
    """比率=小数（0.332 = 33.2%）必须在 README 或 GUIDE 成文，且不得出现百分数反例。

    2026-12-02 店面化：README 删掉「单位与数据守护」节（细则归 GUIDE §2.3 与接口页），
    但比值口径是用户第一次看输出就会撞上的事（0.0396 还是 39.6），所以至少在一个
    店面级文档里保留一处逐字示例；两处都不许留「15.0 = 15%」这种 1.x 反例。
    """
    assert "0.332 = 33.2%" in README or "0.332 = 33.2%" in GUIDE_MD
    assert "0.332 = 33.2%" in API_MD
    assert "15.0 = 15%" not in README and "15.0 = 15%" not in GUIDE_MD
    assert "15.0 = 15%" not in API_MD
    assert "指标层比率统一为小数" in API_MD


def test_api_md_metric_groups_match_catalog():
    doc_groups: dict[str, list[tuple[str, str, str]]] = {}
    current = None
    for line in API_MD.splitlines():
        m = GROUP_HEAD.match(line)
        if m:
            current = m.group(2)
            doc_groups[current] = []
            continue
        if line.startswith("#"):
            current = None
            continue
        if current and (g := GROUP_ROW.match(line)):
            doc_groups[current].append((g.group(1), g.group(2), g.group(3).strip()))

    catalog_groups = {}
    for d in CAT.domains.values():
        for g in d.get("metric_groups") or []:
            catalog_groups[g["id"]] = [(m["code"], m["cn"]) for m in g["metrics"]]

    assert set(doc_groups) == set(catalog_groups), "指标组集合不一致"
    for gid, pairs in catalog_groups.items():
        got = [(c, cn) for c, cn, _ in doc_groups[gid]]
        assert got == pairs, f"指标组 {gid} 的指标代码/中文名与目录不一致"
        # 守护列：目录声明了 range/unit 的指标，文档必须带守护标注（反之不得空穴来风）
        by_code = {m["code"]: m for d in CAT.domains.values()
                   for g in d.get("metric_groups") or [] for m in g.get("metrics") or []}
        for code, _, guard in doc_groups[gid]:
            m = by_code[code]
            if m.get("range") or m.get("unit"):
                assert guard, f"{code} 目录声明了守护，文档守护列为空"
            else:
                assert not guard, f"{code} 目录无守护声明，文档却写了：{guard}"


def visible_catalog_functions(cat) -> list[str]:
    """直接复用 gen_api_docs.doc_hidden，避免两处隐藏规则各自漂移。

    隐藏规则含内部命名空间（用户侧只见 cli.statements.* 等友好门面）与
    索引积木类辅助函数；被隐藏的函数仍留在目录里，cli.call 可调。
    """
    import sys
    sys.path.insert(0, str(REPO / "tools"))
    from gen_api_docs import doc_hidden  # noqa: E402
    out = []
    for names in cat.functions_by_domain().values():
        for name in names:
            if doc_hidden(cat.function(name)):
                continue
            out.append(name)
    return out


def test_api_md_appendix_functions_match_catalog():
    appendix = API_MD.split("附录：底层函数目录", 1)[1]
    doc_fns = [m.group(1) for m in map(FN_ROW.match, appendix.splitlines()) if m]
    assert sorted(doc_fns) == sorted(visible_catalog_functions(CAT)), \
        "附录函数表与目录（可见函数）不一致"


# ---------------------------------------------------------------- 示例可执行
def test_api_md_examples_execute(cli):
    for ns, method, _, _, example in core_rows():
        assert example.startswith(f"cli.{ns}.{method}("), f"{ns}.{method} 示例串不匹配"
        eval(example, {"cli": cli})  # noqa: S307 - 文档内生成的示例，受仓库控制


class _FakeBatch:
    """pandas-free 批结果替身：CI 不装可选依赖，README 块只需验证调用形态不回退。

    真 BatchResult.to_df() 需要 pandas（wmshare[dataframe]）；CI 环境故意不装，
    曾把 test_readme_python_blocks_execute 打红（1.9.2 起 main 常红）。
    """

    def __init__(self, results: dict, requests: int):
        self.results, self.errors, self.requests = results, {}, requests

    def to_df(self):
        return [{"symbol": k, **(v if isinstance(v, dict) else {"value": v})}
                for k, v in self.results.items()]


class ReadmeClient:
    """README 示例执行用的罐头客户端：返回值与示例注释里的预期输出同量级。

    与 test_units.py 的罐头数据同源（真实 probe 样本），保证注释值不腐烂。
    """

    INDICATORS = {"$PCT_PE_TTM_10Y_LAST": 0.42, "$CUR_IND_ROE_PCT_LAST": 1.0,
                  "$PE_TTM_LAST": 25.5}

    def __init__(self):
        import types

        class _IL:
            def __getitem__(self, i):
                return ("2026-10-24", 1331.88)

        class _Pts:
            iloc = _IL()

        self.index = types.SimpleNamespace(
            # 指数节示例罐头：与 GUIDE 同日真实 probe 同量级（5y 分位）
            trend=lambda key, window: {"ok": True, "as_of": "2026-10-24", "data": {
                "points": _Pts(), "n": 5, "pe_pct": 0.42, "pe_pct_window": "5y",
                "pct": {"pe": {"p3": 0.51, "p5": 0.42, "p10": 0.33}}}, "meta": {}},
        )
        self.kline = types.SimpleNamespace(
            bars=lambda *a, **k: [{"date": "2026-10-20", "close": 1331.88,
                                   "volume": 3413500.0, "amount": 4525398959.0,
                                   "percent": 0.005215}],
            screen_above_ma20=lambda *a, **k: True,
            index_breadth_summary=lambda *a, **k: {"up": 3200, "down": 2100},
        )
        self.screener = types.SimpleNamespace(
            screen_limit_up=lambda *a, **k: False,
            screen_above_ma20=lambda *a, **k: True,
            screen_momentum_20d=lambda *a, **k: False,
            screen_volume_spike=lambda *a, **k: True,
            # 数值取自 2026-10-24 真实 probe（A 股全市场截面），2.0 起 *_pct 统一小数：
            # 上游 80.3% → 0.803。罐头必须与文档示例同口径，否则示例写错也能绿。
            index_breadth_summary=lambda *a, **k: {"total": 5685, "up": 4567, "down": 934,
                                                   "flat": 184, "up_pct": 0.803,
                                                   "down_pct": 0.164, "flat_pct": 0.032,
                                                   "median_pct": 0.015363},
            index_breadth_bins=lambda *a, **k: [
                {"label": "涨停", "count": 109, "pct_of_total": 0.019},
                {"label": "+5%~10%", "count": 464, "pct_of_total": 0.082},
                {"label": "+3%~5%", "count": 829, "pct_of_total": 0.146},
            ],
            index_top_movers=lambda *a, **k: [
                {"symbol": "600519", "name": "贵州茅台", "percent": 0.0052},
            ],
            # 全市场条件选股：罐头值取 2026-11-10 真实 probe（命中 108，首行伊泰B股）。
            # 返回形态必须与真实门面**逐层**一致：信封 {ok,as_of,data,meta} 且
            # data.rows 是 DataFrame（api/__init__.py 的 screener.query 文档明写）。
            # 曾两次踩坑：① 返扁平 {count, rows} → 把 res["count"] 旧写法焊绿；
            # ② data.rows 返 list → 把 rows[:5] 后 r["symbol"] 的旧写法焊绿（真实
            # DataFrame 上 df[:5] 切片后 [] 取列、迭代得列名，两处都会炸）。
            query=lambda *a, **k: {"ok": True, "as_of": "2026-11-10",
                                   "data": {"count": 108, "rows": pd.DataFrame([
                {"symbol": "900948", "name": "伊泰B股",
                 "$BONUS_RATE_3Y_AVG_LAST": 0.2104, "$ROE_TTM_LAST": 0.1631},
            ])}, "meta": {}},
        )
        self.dividend = types.SimpleNamespace(
            yield_ttm=lambda *a, **k: 0.0396,
            screen_quality=lambda *a, **k: True,
            history=lambda *a, **k: [],
        )
        self.indicator = types.SimpleNamespace(
            get=lambda sym, code: self.INDICATORS.get(code, 0.5),
            metrics=lambda sym, codes: {c: self.INDICATORS.get(c) for c in codes},
        )
        self.notice = types.SimpleNamespace(
            list=lambda *a, **k: [],
            has_buyback=lambda *a, **k: True,
        )
        self.statements = types.SimpleNamespace(
            income=lambda *a, **k: [], compare=lambda *a, **k: [],
        )
        self.info = types.SimpleNamespace(profile=lambda *a, **k: {})
        self.stocks = types.SimpleNamespace(
            list=lambda *a, **k: [{"symbol": "600519", "name": "贵州茅台",
                                   "exchange": "sh", "industry": "industry.S480301",
                                   "industry_name": "股份制银行", "is_st": False,
                                   "listed": "2001-08-27"}],
            industries=lambda *a, **k: [{"symbol": "S48", "name": "银行",
                                         "level": 1, "standard": "sw2021"}],
            industry_members=lambda *a, **k: [
                {"symbol": "600519", "name": "贵州茅台", "listed": "2001-08-27"}],
        )

    def _payload(self, name, symbols):
        # 首屏「选股实战」块：批量股息率返回小数，走筛选分支；其余保持行情行形状
        if name == "bonus.snapshot_yield_ttm":
            return {s: 0.045 for s in symbols}
        return {s: {"close": 1331.88, "percent": 0.0052} for s in symbols}

    def call_batch(self, name, symbols, **kw):
        return _FakeBatch(self._payload(name, symbols), requests=1)

    def batch_all(self, name, symbols, batch_size=None, **kw):
        # 与真实 Client 一致：原生批量路由（kline.snapshot）不分批，恒 1 次请求。
        native = name in ("kline.snapshot", "kline.snapshot_batch")
        return _FakeBatch(self._payload(name, symbols),
                          requests=1 if native else -(-len(symbols) // 500))

    def batch_iter(self, name, symbols, batch_size=None, **kw):
        step = batch_size or 500
        chunks = [symbols[i:i + step] for i in range(0, len(symbols), step)]
        for chunk in chunks:
            yield _FakeBatch({s: {"close": 1331.88, "percent": 0.0052}
                              for s in chunk}, requests=1)

    @classmethod
    def from_env(cls, *a, **k):
        return cls()

    def cost_estimate(self, name, /, **params):
        # 与真实 Client.cost_estimate(name, /, **params) 同形：README 用它教「先估后取」
        from wmshare.client import estimate_cost

        return estimate_cost(name, params)

    def call(self, name, **kw):
        return []


@pytest.fixture(scope="module")
def readme_cli():
    return ReadmeClient()


def test_readme_python_blocks_execute(readme_cli):
    import textwrap

    import wmshare
    blocks = re.findall(r"```python\n(.*?)```", README, re.S)
    assert blocks, "README 缺少 python 示例"
    original = wmshare.Client
    wmshare.Client = type("PatchedClient", (ReadmeClient,), {})  # from_env/构造都不联网
    try:
        for block in blocks:
            exec(compile(textwrap.dedent(block), "README.md", "exec"),
                 {"__name__": "__readme__"})
    finally:
        wmshare.Client = original


def test_readme_images_exist():
    """README 引用的图片必须真实存在且非空——首屏静态图不进生成物漂移门禁，单独守。"""
    refs = re.findall(r"!\[[^\]]*\]\((docs/img/[^)\s]+)\)", README)
    assert refs, "README 首屏缺少示意图"
    for rel in refs:
        path = REPO / rel
        assert path.is_file(), f"README 引用的图片不存在：{rel}"
        assert path.stat().st_size > 0, f"README 引用的图片为空：{rel}"


def test_readme_example_outputs_documented():
    """示例注释里的预期输出必须与罐头数据同值——注释值从此有测试守护。"""
    pairs = [("yield_ttm", "0.0396"),
             ("$PCT_PE_TTM_10Y_LAST", "0.42"),
             ("$CUR_IND_ROE_PCT_LAST", "1.0")]
    for call, value in pairs:
        line = next((ln for ln in README.splitlines() if call in ln and value in ln), None)
        assert line is not None, f"README 示例缺少 {call} 与预期输出 {value} 的对应注释"


def test_readme_zero_credential_snippet_is_anonymous():
    """首屏「零凭证先试」块必须走 from_env 免注册回落（demo 模式已于 3.0.0 移除）。

    demo 曾是首屏钩子（注释值与快照焊死）；3.0.0 起零凭证体验=``from_env()``
    自动免注册免费试用（真实数据；3.3.0 起由申领匿名凭据改为不带令牌、按来源网络
    记账）。离线环境无法断言真实输出值，这里钉住动线存在性与旧入口清零。
    """
    assert "demo_client" not in README, "README 仍有 demo_client 残留"
    surfaces = {"README.md": README,
                "docs/QUICKSTART_EN.md": (REPO / "docs" / "QUICKSTART_EN.md").read_text(
                    encoding="utf-8")}
    for name, text in surfaces.items():
        assert "wmshare.Client.from_env()" in text, f"{name} 缺少零凭证匿名试跑入口"
        assert "demo_client" not in text, f"{name} 仍有 demo_client 残留"


def test_readme_has_upgrade_notice_on_first_screen():
    """首屏必须提示「先确认版本再取数」——旧版用户结构上读不到响应头提示。

    2026-12-02 实证（UID 1019977，wm_open_1ntvvdcuj5dymkw0）：客户端 1.19.0 把 500 票
    ``kline.snapshot`` 拆成逐票调用，预估 5.12M EC，服务端拦截（EC 0）并回传
    「需 ≥4.9.0；升级 pip install -U」。但 ``X-WM-SDK-Upgrade`` 响应头是 4.9.3 才加的
    ——**落后到读不到这个头的版本，恰恰最需要它**。所以 README 首屏必须自带这段，
    且必须写清「旧版读不到提示」这个死循环，否则读者以为等提示就行。

    位置也守：必须在前 40 行（首屏），不能沉到「上手教程」或「更多」里。
    """
    head = "\n".join(README.splitlines()[:40])
    assert "取数前先确认版本" in head, "首屏缺少升级提示"
    assert "4.9.0" in head, "升级提示必须写明最低支持版本（服务端拦截口径）"
    assert "pip install -U wmshare" in head, "升级提示必须给出升级命令"
    assert "旧版读不到这个提示" in head, \
        "升级提示必须说清「旧版读不到响应头提示」——否则用户会以为等提示即可"
    assert "__version__" in head, "升级提示应给出查版本的一行命令"


def test_readme_tier_links_are_authoritative():
    """档位权益节只给权威入口，不得复述配额数字（2026-12-02 用户要求）。

    起因：用户要 README 引导「买会员而非充 EC」并说明档位差异，同时明确「要给出权威
    链接，避免表格数据过期」。核实发现配额本就不可硬编码：

    - 真值在 `winmale/internal/conf/config.yaml` 的 `membership_quota_profiles` 种子
      + Mongo 集合运行时覆盖（Admin 可改，代码里有多个 `MembershipQuotaRevision*`
      常量，证明已调整过多次）；
    - 开放平台前端 `helpers/tier.ts` 的 `FALLBACK_QUOTAS` 是 `ListPlans` 失败时的
      过期兜底值（免费档写成 starter 窗口数、base/pro 只有真值一半）——不可作为依据；
    - 免费档还有按注册天数的四级衰减，任何静态表格都会写错。

    所以本测试守两件事：① 四个权威入口必须在；② **README 不得出现配额数值**，
    防止将来有人「顺手把数字补上」，把一份必然过期的表格焊进店面。
    """
    for url in (
        "https://winmale.com/profile",                       # 权益对比 + 开通
        "https://open.winmale.com/console",                   # 当前用量与档位
        "https://open.winmale.com/docs?key=rate-limits",      # 配额与限速完整口径
        "https://open.winmale.com/docs?key=appkey",           # AppID / 默认应用 vs 自建
    ):
        assert url in README, f"README 档位节缺少权威入口：{url}"

    # 机制必须说清：默认应用 vs 自建应用、会员 vs 充 EC、匿名访问的算力上限。
    # 2026-12-11 用户精简 README（删掉与 LIMITS 重复的两段）后，口径改为
    # 「README 或 docs/LIMITS.md 至少一处在讲」——防的是这三条机制从公开面彻底消失，
    # 不是逼 README 复述。当前落点：README 留匿名边界与 wm_def_，LIMITS.md 讲全三条。
    mechanism = ("wm_def_", "wm_open_", "会员 ≠ 充 EC", "匿名也能用", "单次算力有上限")
    limits_md = (REPO / "docs" / "LIMITS.md").read_text(encoding="utf-8")
    missing = [kw for kw in mechanism if kw not in README and kw not in limits_md]
    assert not missing, f"三条机制从 README 与 LIMITS.md 双双消失：{missing}"

    # 不存在的前端路由：写进去就是 404（会员购买是 /profile 里的弹层）
    for bad in ("/vip", "/pricing", "winmale.com/member", "winmale.com/upgrade"):
        assert bad not in README, f"README 引用了不存在的路由：{bad}"

    # 配额数值禁令：只拦「万/亿 级 + EC/cu 单位」与千分位大数。
    # 不拦裸长数字——README 里有 QQ 群号 1127142074 这类合法标识。
    quota_like = re.compile(
        r"(?:\d{1,3}(?:,\d{3}){2,}"                      # 20,000,000 这类千分位大数
        r"|\d+(?:\.\d+)?\s*万\s*(?:EC|cu|/周|/日|次)"      # 「2000 万 EC」这类
        r"|\d+(?:\.\d+)?\s*亿\s*(?:EC|cu|/周|/日|次)"      # 「1 亿 EC」这类
        r"|\d[\d,]*\s*(?:EC|cu)\s*(?:/周|/日|每周|每日))",  # 「5,000,000 EC/周」
        re.IGNORECASE)
    hits = quota_like.findall(README)
    assert not hits, (
        f"README 出现配额数值 {hits}——配额由后台配置、会随档位调整，"
        "写死必然过期；请改为链接到 rate-limits 文档")


def test_quickstart_en_matches_runtime():
    """英文 Quickstart 的计数与计费口径必须与运行时/代码一致。

    2026-11-19 实测的三类漂移：指标码写 2,752（实际 2,983）、快照日期写
    2026-10-30（快照已随 3.0.0 移除）、以及最危险的一处——把计费写成
    「billed per request, not per row」，与 EC 按服务端物化行计费相反，
    会直接诱导用户批量跑全市场后超额消耗 EC。
    """
    import wmshare

    text = (REPO / "docs" / "QUICKSTART_EN.md").read_text(encoding="utf-8")
    stats = wmshare.load().stats()
    assert f"{stats['metric_catalog_total']:,} precomputed indicator codes" in text, \
        "QUICKSTART_EN 的指标码计数与运行时目录不符"
    assert f"all {stats['metric_catalog_total']:,} codes" in text, \
        "QUICKSTART_EN 的指标码全量计数与运行时目录不符"
    assert f"({len(FRIENDLY_INDEX)} core endpoints)" in text, \
        "QUICKSTART_EN 的核心接口计数与 FRIENDLY_INDEX 不符"

    # 计费口径：不得再出现「按请求而非按行计费」的相反表述
    flat = " ".join(text.split())
    assert "billed **per request**, not per row" not in flat, \
        "QUICKSTART_EN 仍写着「按请求计费」——EC 按服务端物化行计，批量不省 EC"
    assert "cost_estimate" in text, "QUICKSTART_EN 缺少 cost_estimate 先估后取入口"
    assert "does not cut EC" in flat or "not cut EC" in flat, \
        "QUICKSTART_EN 必须写明批量省请求不省 EC"


def test_pct_example_values_are_decimals():
    """文档/Agent 面里 ``*_pct`` 的示例值与口径表述必须是小数（2.0 契约：0.803 = 80.3%）。

    2026-11-19 实测：README 与 GUIDE 曾把 ``up_pct`` 示例写成 80.3 / 9.5，与
    "全库统一小数" 的 2.0 契约相反；更糟的是 ``test_readme_python_blocks_execute``
    的 FakeClient 直接返回 80.3，把错误示例"焊死"成绿色。两处都要守，否则文档
    会持续教出 100 倍误读。
    2026-11-27 扩面：MCP resource/instructions 与 examples 是直接投喂 LLM 的
    few-shot，同样受本门禁约束——除示例值外，还拦「*_pct 是百分数数值 /
    80.3 表示 / 例外口径」三类 1.x 残留表述（曾从 MCP resource 再次泄漏）。
    """
    pattern = re.compile(r"['\"]?([a-z_]*_pct)['\"]?\s*:\s*(-?[\d.]+)")
    stale_claims = re.compile(
        r"(?:_pct[^\n]{0,80}(?:百分数数值|80\.3\s*表示|例外口径))"
        r"|(?:(?:百分数数值|80\.3\s*表示)[^\n]{0,80}_pct)")
    surfaces = {
        "README.md": README,
        "docs/GUIDE.md": GUIDE_MD,
        "docs/AI.md": AI_MD,
        "src/wmshare/mcp/server.py": (REPO / "src/wmshare/mcp/server.py").read_text(encoding="utf-8"),
        "examples/04_screener.py": (REPO / "examples/04_screener.py").read_text(encoding="utf-8"),
        "examples/README.md": (REPO / "examples/README.md").read_text(encoding="utf-8"),
        "src/wmshare/skills/wmshare/SKILL.md": (REPO / "src/wmshare/skills/wmshare/SKILL.md").read_text(encoding="utf-8"),
        "tests/test_live.py": (REPO / "tests/test_live.py").read_text(encoding="utf-8"),
    }
    violations = []
    for name, text in surfaces.items():
        for lineno, line in enumerate(text.splitlines(), 1):
            for field, raw in pattern.findall(line):
                value = float(raw)
                if abs(value) > 1.0:
                    violations.append(f"{name}:{lineno} {field}={raw}")
            if stale_claims.search(line):
                violations.append(
                    f"{name}:{lineno} 残留百分数口径表述: {line.strip()[:100]}")
    assert not violations, (
        "文档示例把 *_pct 写成百分数（2.0 契约是小数，0.803 = 80.3%）：\n"
        + "\n".join(violations))


def test_readme_units_and_guards_documented():
    """单位/守护/关键口径必须成文——README 只留店面级，细则下沉 GUIDE。

    2026-10-25 二次瘦身定版；2026-11-10 重构「能力一览」→「基本功能」分章。
    2026-12-02 店面化：README 删「单位与数据守护」整节与「基本功能」门面表（改为
    「包含什么数据」的 12 章数据表），守护细则与逃生口迁至 GUIDE §2.3。README 仍须
    保留用户会当场用到的两句：「服务端算好直出」（省掉的计算）与「11 个质量筛选器」；
    其余四串（单位与数据守护 / DataError / _units="native" / validate=False）改查 GUIDE
    ——它们在 GUIDE 里是行动块，删掉就没人教用户怎么关校验了。
    """
    for kw in ("服务端算好直出", "11 个质量筛选器", "包含什么数据"):
        assert kw in README, f"README 缺少关键内容：{kw}"
    for kw in ("单位与数据守护", "DataError", '_units="native"', "validate=False"):
        assert kw in GUIDE_MD, f"GUIDE 缺少关键内容：{kw}"
    assert "量=手" not in README and "volume in lots" not in README, \
        "成交量已统一为股，README 不得再写手"
    # API.md 同步：catalog 章节存在、旧口径文案绝迹
    assert "数据目录（离线）" in API_MD and "cat.search" in API_MD
    assert "差额 / 合并值 × 100" not in API_MD


def test_readme_no_competitor_names():
    """README 零竞品名（2026-10-24 用户定版）：差异化卖点一律自证式表述，防回潮。

    禁词表唯一来源是 tools/check_leak.py 的混淆词表——测试不二次入库字面量。
    """
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "check_leak_gate", REPO / "tools" / "check_leak.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert not mod.thirdparty_pattern().search(README), \
        "README 不得出现竞品名（对比历史留在 CHANGELOG）"


def test_readme_is_lean():
    """店面纪律：README 保持精炼（2026-10-25 二次瘦身 206 行），超限先删内容再提限。

    2026-10-28 提至 250：新增均为上手动线必需（凭证两种配置示例、安装验证命令、
    examples 入口），已按「先删后提限」压缩过一轮。
    2026-10-29 提至 275：批量取数是核心上手动线（429 按请求次数限流，批量是正解），
    新增「批量取数」专章（分批执行器 batch_all/batch_iter、限流续跑、批级容错）；
    已先删「更多」区旧批量 bullet、压缩镜像/生态/示例段落腾出空间。
    2026-10-29 再提至 287：补三接口参数对照表（batch_all/batch_iter/call_batch 的
    用途、请求数、关键参数与默认值），参数语义必须成文——同名不同义是认知陷阱。
    2026-10-29 提至 289：把批量放进「三行上手」动线（新手必经路径不能只有单票示例，
    否则学完首页就写 for 循环逐票取数、正好撞 429）。
    2026-10-29 提至 291：批量章节补「市场边界」——跨市场混批会在本市场引擎里取到
    错误数值（实测同一港股标的 close/percent 均不符），必须成文且有 SDK 侧拦截。
    2026-11-11 提至 306：新增「指数与行业估值历史」节——这是全库计算量最重的数据
    （56 键 × 730 期 × 每期全部成分股汇总，单键重算 3.2M fuel/39s），此前店面只有
    表格一行、接口名完全不出现，用户无从发现。新增含可跑示例与口径摘要；已先压缩
    市场覆盖注记（4→1 行）、许可段批量重复句（3→2 行）、「更多」合并（2→1 行）。
    2026-11-12 提至 330：新增「主站、开放平台与 SkillHub」节——同一套数据的三层入口
    此前在店面完全缺失（投研/SkillHub/主站 0 处），读者无从知道有现成工具站与 AI
    技能库；主站按投资者类型列应用（指数定投/可转债/财报专业版/抄作业等）。
    2026-11-21 提至 339：新增「不写 Python：wmshare 命令行出成品」节（screen/income/
    index/cbond 四动词 + call 透传 + 无凭证匿名回退——命令行是「不折腾 SDK」的关键
    上手动线）+ 意图表补收息排行/ETF 一览 + 更多区补 CLI/export 入口。先删 10 行：
    匿名说明压缩（3→2）、定位段与目录各并 1 行、分工 quote 2→1、主站 bullet 合并
    （7→6）、where 语法段压缩（4→2，删与零凭证节重复的 demo 句）。
    2026-12-02 店面化重排，下调至 250（实测 234 + 16 行缓冲，按「先删后提限」的反向
    执行）：README 从「作者视角的能力清单」改为「作者交付的数据资产店面」——
    ① 删「基本功能」19 行门面表，改为 12 行数据分类表（与开放平台接口文档的 12 章
    1:1，末列深链到逐接口页，由 test_readme_open_platform_links_resolve 守护）；
    ② 删 27 行「我想做 X」意图表 + 常用示例，整节下沉 GUIDE §2.7（成规模扫码表
    不是店面内容，是 how-to）；③ 删「单位与数据守护」整节（细则属接口文档与 GUIDE
    §2.3）；④ 删「市场覆盖」13 行（折成数据表市场列 + 3 行如实注记）、「指数与行业
    估值历史」22 行（与 GUIDE §4.1 重复）；⑤ 删全部「11 次请求绕开限流」表述
    （3 处）——限流不是卖点，改「按需取数」：拉多少付多少、批量省请求不省 EC；
    ⑥ 主站/开放平台/SkillHub 三层入口提到第 1 节；⑦ H1 下加数据资产标语。
    2026-12-02 提至 270：新增「账号档位与权益」节——用户明确要求引导「买会员而非充 EC」
    并给出权威链接。该节**零配额数字**（配额在后端可改，抄进 README 必然过期），
    只给定性档位对照 + 四个权威入口，由 test_readme_tier_links_are_authoritative 守护。
    """
    assert len(README.splitlines()) <= 270, \
        f"README 膨胀到 {len(README.splitlines())} 行（上限 270）；长内容下沉 docs/ 或删除"


def test_readme_tier_table_separates_api_from_pages():
    """档位节必须分清「开放接口」与「主站页面功能」两条产品线（2026-12-11 用户三问）。

    起因：权益页的 FEATURE_GATES（在岗助手/深解/市赚率阶梯/13F/银行 PB）实际是
    winmale.com 主站页面的功能准入，不是开放 API 权限——`hasFeature` 全仓只有
    BenefitsPage 渲染与单测两个消费点，零路由守卫；后端 `membership_sync.go` 的
    会员档同步只写配额字段，不写 scope。README 抄了主站功能清单进 SDK 店面，
    会让读者误以为「买档位才能调接口」，而实际免费档也能调全部数据接口。

    同时锁住匿名行：匿名是真实接入形态（公开池按来源网络记账），但**非全量**——
    策略保存/列出等有状态能力需登录凭证（skillhub_public.go 明写）。
    """
    sec = README[README.index("## 账号档位与权益"):README.index("## 包含什么数据")]
    assert "匿名（不配凭证）" in sec, "档位节缺匿名行——匿名是真实接入形态，不是会员档"
    assert sec.count("全部接口可调") >= 3, "免费/基础/专业三档都须声明接口不分档"
    assert "有状态能力需凭证" in sec, "匿名行须写明非全量（策略保存等需凭证）"
    assert "开放接口" in sec and "主站页面功能" in sec, \
        "档位表须双轴分列：接口可调范围 vs 主站页面功能"
    assert "折合每天" in sec, "付费档须给「每天多少钱」的量级感知"
    # 机制说明的落点见 test_readme_tier_links_are_authoritative：README 或 LIMITS.md 二选一即可，
    # 2026-12-11 用户精简 README 后此处不再强求 README 复述。
    for must in ("wm_def_", "匿名也能用", "单次算力有上限"):
        assert must in sec, f"档位节缺机制说明：{must}"
    assert "随注册天数递减" not in README, "用户明确要求删除该表述，不得回归"


def test_readme_no_stale_trial_promises():
    """1.7.0 起凭证必填（内置体验 AppID 已下线）：公开店面不得残留旧承诺，防回潮。

    起 因：1.7.0 发布时 pyproject 描述 / README 英文 TL;DR / OpenAPI intro 三处仍写
    「开箱即用，内置体验 appid」，用户照店面走第一步就撞缺凭证报错。
    豁免：行内含「不再内置」「已下线」（描述删除本身合法，如 CHANGELOG/SKILL）。
    """
    banned = ("开箱即用", "共享池", "zero-config", "内置体验 appid")
    exempt = ("不再内置", "已下线")
    targets: list[tuple[str, str]] = [
        ("README.md", README),
        ("docs/API.md", API_MD),
        ("docs/openapi.json",
         (REPO / "docs" / "openapi.json").read_text(encoding="utf-8")),
    ]
    for ex in sorted((REPO / "examples").glob("*.py")):
        targets.append((f"examples/{ex.name}", ex.read_text(encoding="utf-8")))
    for name, text in targets:
        for i, line in enumerate(text.splitlines(), 1):
            low = line.lower()
            if any(b in low for b in banned) and not any(e in line for e in exempt):
                raise AssertionError(f"{name}:{i} 残留过期承诺（1.7.0 已凭证必填）：{line.strip()}")


def test_docs_no_ad_diversion_cta():
    """公开文档零导流话术（2026-10-29 Gitee 风控整改）：只讲事实，不写促销 CTA。

    起因：Gitee 镜像仓 README 被判「内容可能含有违规信息」不渲染，风控分类里
    「纯广告导流」是首要嫌疑——「注册…微信扫码，免费、注册即得」这类模板同时命中
    扫码 + 领取 + 免费三连。凭证获取改成中性陈述（去哪里取、取哪两个值）后，
    能力描述与额度事实不变。禁词表按 Gitee 页面分类维护，不含事实性表述
    （如「免费档 500 次/小时」是额度事实，允许）。目标面 = 全部公开文档：
    README、docs/*.md、SKILL、examples/README、AGENTS、llms.txt。
    """
    banned = ("微信扫码", "扫码微信", "扫码登录", "注册即得", "免费领取", "不另收费")
    targets: list[tuple[str, str]] = [
        ("README.md", README),
        ("docs/API.md", API_MD),
        ("docs/GUIDE.md", GUIDE_MD),
        ("docs/AI.md", AI_MD),
        ("docs/INDICATORS.md",
         (REPO / "docs" / "INDICATORS.md").read_text(encoding="utf-8")),
        ("docs/README.md", (REPO / "docs" / "README.md").read_text(encoding="utf-8")),
        ("skills/wmshare/SKILL.md",
         (REPO / "src" / "wmshare" / "skills" / "wmshare" / "SKILL.md").read_text(encoding="utf-8")),
        ("examples/README.md", (REPO / "examples" / "README.md").read_text(encoding="utf-8")),
        ("AGENTS.md", (REPO / "AGENTS.md").read_text(encoding="utf-8")),
        ("llms.txt", (REPO / "llms.txt").read_text(encoding="utf-8")),
    ]
    for name, text in targets:
        for i, line in enumerate(text.splitlines(), 1):
            hit = [b for b in banned if b in line]
            assert not hit, f"{name}:{i} 残留导流话术 {hit}（Gitee 风控判定违规）：{line.strip()}"


def test_readme_catalog_references_valid():
    """行内 `cat.xxx(...)` 引用必须是 Catalog 真实方法（防止文档凭空写方法名）。"""
    from wmshare.catalog import Catalog
    for meth in set(re.findall(r"cat\.(\w+)\(", README)):
        assert meth == "load" or callable(getattr(Catalog, meth, None)), \
            f"README 引用了不存在的目录方法 cat.{meth}()"


def test_example_calls_are_valid():
    """全部 examples/*.py 的 cli.* 调用、$指标码、cat.* 方法必须真实存在（防示例腐烂）。"""
    files = sorted((REPO / "examples").glob("*.py"))
    assert len(files) >= 9, f"示例应不少于 9 个（编号课程），实际 {len(files)}"
    metrics = {m["code"] for m in CAT.metrics["metrics"]}
    total = 0
    for path in files:
        src = path.read_text(encoding="utf-8")
        # 03 故意演示「未知指标在发请求前被拦下」，是唯一允许出现假指标码的示例
        if path.name != "03_error_handling.py":
            codes = set(re.findall(r"\$[A-Za-z_][A-Za-z0-9_]*", src))
            assert codes <= metrics, f"{path.name} 引用了不存在的指标代码：{codes - metrics}"
        for meth in set(re.findall(r"cat\.(\w+)\(", src)):
            assert callable(getattr(CAT, meth, None)), \
                f"{path.name} 引用了不存在的目录方法 cat.{meth}()"
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            if not (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Attribute)
                    and isinstance(f.value.value, ast.Name) and f.value.value.id == "cli"):
                continue
            if f.value.attr == "call":  # cli.call("ns.fn", ...) 走目录级校验
                assert node.args and isinstance(node.args[0], ast.Constant)
                CAT.function(node.args[0].value)
            else:
                cls = FRIENDLY_NAMESPACES.get(f.value.attr) or GENERATED_NAMESPACES.get(f.value.attr)
                assert cls is not None, \
                    f"{path.name} 引用了不存在的命名空间 {f.value.attr}"
                if not hasattr(cls, f.attr):
                    # 与 _Api.__getattr__ 同语义：目录委托函数（如 screener.screen_up_today）
                    catalog_ns = _FRIENDLY_NS_TO_CATALOG.get(f.value.attr, "")
                    assert CAT.function(f"{catalog_ns}.{f.attr}"), \
                        f"{path.name} 引用了不存在的方法 {f.value.attr}.{f.attr}"
                    continue
                sig = inspect.signature(getattr(cls, f.attr))
                kwargs = {kw.arg: None for kw in node.keywords if kw.arg}
                sig.bind(None, *[None] * len(node.args), **kwargs)
            total += 1
    assert total >= 25, f"示例共识别到 {total} 个 cli.* 调用，解析可能失效"


# ---------------------------------------------------------------- 表述与口径
def test_docstring_params_exist_in_signature():
    for _, ns, method, _, _ in FRIENDLY_INDEX:
        fn = getattr(FRIENDLY_NAMESPACES[ns], method)
        doc = inspect.getdoc(fn) or ""
        params = set(re.findall(r"^:param (\w+):", doc, re.M))
        sig = set(inspect.signature(fn).parameters) - {"self"}
        # _raw/_df 等逃生口可以入 doc（2.0 仅剩 _raw）；其余 docstring 参数必须在签名里
        assert params - {"_raw", "_df"} <= sig, \
            f"{ns}.{method} docstring 参数 {params - sig} 不在签名中"
        unknown = params & ({"_df"} - {"_raw"})
        assert not unknown, f"{ns}.{method} docstring 仍引用已废除的 _df"


def test_unit_wording_matches_catalog():
    """目录说小数，文档就不能说百分数（反之亦然）——曾出现过分红率口径事故。"""
    problems = []
    for _, ns, method, _, underlying in FRIENDLY_INDEX:
        fn_key = underlying.split("[")[0].strip()
        if not re.fullmatch(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*", fn_key):
            continue
        try:
            ret = (CAT.function(fn_key).get("returns") or {}).get("desc") or ""
        except KeyError:
            continue
        cls = FRIENDLY_NAMESPACES[ns]
        doc = (inspect.getdoc(getattr(cls, method)) or "") + (inspect.getdoc(cls) or "")
        if "小数" in ret and "百分数" in doc:
            problems.append(f"{ns}.{method}: 目录=小数，文档出现百分数")
        if "百分数" in ret and "小数" in doc:
            problems.append(f"{ns}.{method}: 目录=百分数，文档出现小数")
    assert not problems, problems


def _assert_doc_references(text: str, label: str, cli) -> None:
    """文档引用三件套校验：$指标码 / cli.ns.method / cat.* / 域 id 全部真实存在。"""
    codes = set(re.findall(r"\$[A-Za-z_][A-Za-z0-9_]*", text))
    metrics = {m["code"] for m in CAT.metrics["metrics"]}
    assert codes <= metrics, f"{label} 引用了不存在的指标代码：{codes - metrics}"
    # cli.ns.method 必须运行时可触达：显式方法或目录动态委托（与真实语义一致）
    for ns, method in set(re.findall(r"cli\.(\w+)\.(\w+)\(", text)):
        try:
            getattr(getattr(cli, ns), method)
        except AttributeError:
            raise AssertionError(f"{label} 引用了不存在的接口 {ns}.{method}") from None
    for meth in set(re.findall(r"cat\.(\w+)\(", text)):
        assert meth == "load" or callable(getattr(type(CAT), meth, None)), \
            f"{label} 引用了不存在的目录方法 cat.{meth}()"
    # 反引号里的域 id 必须存在
    for dom in re.findall(r"`([a-z]+\.[a-z_]+)`", text):
        if dom.split(".")[0] in {d.split(".")[0] for d in CAT.domains}:
            assert dom in CAT.domains, f"{label} 引用了不存在的域 {dom}"


def test_readme_references_are_valid(cli):
    _assert_doc_references(README, "README", cli)


def test_guide_references_are_valid(cli):
    """GUIDE 是 how-to 主文档：菜谱里的每个调用与指标码必须真实存在。"""
    _assert_doc_references(GUIDE_MD, "docs/GUIDE.md", cli)


def test_ai_references_are_valid(cli):
    """AI.md 的提示词模板与示例命令同样受引用门禁（AI 照抄即正确）。"""
    _assert_doc_references(AI_MD, "docs/AI.md", cli)


def test_solutions_references_are_valid(cli):
    """SOLUTIONS.md 是成稿方案的唯一事实源：接口、指标码、目录方法必须真实存在。

    方案页教的是「串起来怎么做」，一旦引用了不存在的接口，用户按方案走第一步就崩，
    且比单接口文档更难排查（要跨多步才能发现是第 3 步写错了名字）。
    """
    text = (REPO / "docs" / "SOLUTIONS.md").read_text(encoding="utf-8")
    _assert_doc_references(text, "docs/SOLUTIONS.md", cli)
    # 方案里点名的目录函数（`cat.function("域.函数")`）必须真实存在。
    # 注意：`statements.income` 这类是组合门面，不在目录里——`_assert_doc_references`
    # 已用运行时可达性覆盖 cli.* 面，这里只补目录级点查。
    for name in re.findall(r'cat\.function\("([a-z][\w.]*)"\)', text):
        try:
            CAT.function(name)
        except Exception:
            raise AssertionError(
                f"docs/SOLUTIONS.md 点名的目录函数不存在：{name}"
                "（组合门面走 cli.* 面，不要写成 cat.function 的参数）") from None


def test_readme_open_platform_links_resolve():
    """README 数据表的开放平台深链必须真实成页（章名与 api_pack 一一对应）。

    背景：`test_interface_quality.test_relative_links_exist...` 的 LINK_RE 显式跳过
    http/https，外链写错也全绿。而 README 的 12 章数据表全靠深链落到逐接口文档页，
    写错一个字用户就落到 SPA 总览（静默降级，最难发现）——所以用离线包对拍：
    `/sdk-api/<ns>/<method>` 的 ns/method 必须在 docs/api_pack.json 里存在且 docs_visible。
    """
    import json

    pack = json.loads((REPO / "docs" / "api_pack.json").read_text(encoding="utf-8"))
    visible: dict[str, set[str]] = {}
    chapter_of: dict[str, str] = {}
    for ns in pack["namespaces"]:
        name = ns["ns"]
        entries = list(ns.get("interfaces") or []) + list(ns.get("composites") or [])
        visible[name] = {e["method"] for e in entries if e.get("docs_visible")}
        chapter_of[name] = ns["chapter"]

    links = re.findall(r"https://open\.winmale\.com/sdk-api/(\w+)/(\w+)", README)
    assert len(links) >= 10, f"README 数据表深链只有 {len(links)} 条，疑似被删"
    for ns, method in links:
        assert ns in visible, f"README 深链引用了不存在的命名空间 {ns}"
        assert method in visible[ns], (
            f"README 深链 /sdk-api/{ns}/{method} 不是成页接口"
            f"（可用：{sorted(visible[ns])[:6]}…）")

    # 数据表的章名必须与 api_pack 的章集合相等——README 的分章 = 站点文档的分章
    table = README.split("## 包含什么数据", 1)[1].split("## 示例与截图", 1)[0]
    readme_chapters = set(re.findall(r"\*\*([^*|]+)\*\* \|", table))
    pack_chapters = set(chapter_of.values())
    assert readme_chapters == pack_chapters, (
        "README 数据表的章与开放平台接口文档的章不一致："
        f"缺 {sorted(pack_chapters - readme_chapters)}，"
        f"多 {sorted(readme_chapters - pack_chapters)}")


def test_indicators_references_are_valid(cli):
    """INDICATORS.md（生成物）的码/接口/目录方法引用同样受门禁（防目录演进后引用失真）。

    通配标记（`$ID_*` 族标题、`$c_* / $x_*`）不是码：先剥离再校验，
    其余出现的每个 `$码` 仍须全量真实（场景速查与示例零豁免）。
    """
    text = (REPO / "docs" / "INDICATORS.md").read_text(encoding="utf-8")
    text = re.sub(r"`\$[A-Za-z_][A-Za-z0-9_]*\*`", "", text)
    _assert_doc_references(text, "docs/INDICATORS.md", cli)


def test_openapi_matches_signatures_and_returns():
    spec = json.loads((REPO / "docs" / "openapi.json").read_text(encoding="utf-8"))
    ops = {op["operationId"]: op for item in spec["paths"].values() for op in item.values()}
    type_map = {"str": "string", "int": "integer", "float": "number",
                "bool": "boolean", "list[str]": "array", "dict": "object"}
    for _, ns, method, _, underlying in FRIENDLY_INDEX:
        op = ops[f"{ns}_{method}"]
        fn = getattr(FRIENDLY_NAMESPACES[ns], method)
        params = [p for name, p in inspect.signature(fn).parameters.items()
                  if name != "self" and not name.startswith("_")]
        schema = op["requestBody"]["content"]["application/json"]["schema"]
        assert set(schema["properties"]) == {p.name for p in params}
        assert set(schema.get("required") or []) == {
            p.name for p in params if p.default is inspect.Parameter.empty}
        for p in params:
            ann = p.annotation if isinstance(p.annotation, str) else str(p.annotation)
            expected = type_map.get(ann.split("|")[0].strip(), "object")
            assert schema["properties"][p.name]["type"] == expected, f"{ns}.{method}.{p.name}"

        fn_key = underlying.split("[")[0].strip()
        if not re.fullmatch(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*", fn_key):
            continue
        shape = CAT.function(fn_key).get("returns_shape")
        if not shape:
            continue
        fields = (shape.get("items") or shape).get("fields") or []
        if not fields:
            continue
        resp = op["responses"]["200"]["content"]["application/json"]["schema"]
        expected_container = {
            ("kline", "last"): "object",
            # ("moneyflow", "last") 已于 4.25.0 移除（重叠收缩）
            ("dividend", "last"): "object",
            ("kline", "bars"): "array",
        }
        if (ns, method) in expected_container:
            assert resp.get("type") == expected_container[(ns, method)], \
                f"{ns}.{method} OpenAPI 容器类型错误：{resp.get('type')}"
        if ns == "notice" and method in ("list", "recent", "by_category", "find", "on_date"):
            assert {"date", "title", "url"} <= set(resp.get("items", {}).get("properties") or {}), \
                f"notice.{method} 未记录规范化字段"
        container = resp.get("items", resp) if resp.get("type") == "array" else resp
        assert set(container.get("properties") or {}) == {f["name"] for f in fields}, \
            f"{ns}.{method} 响应字段与目录 returns_shape 不一致"


def test_api_pack_contract():
    """api_pack.json（开放平台接口文档站数据源）合同：覆盖 1:1、参数对签名、物料显式。

    独立复刻生成器口径防同错：键集合与 FRIENDLY_INDEX/COMPOSITE_METHODS 精确
    对齐；test 物料缺省必须是显式 null（防「静默没数据」假文档）。
    DOC_META（api/__init__）决定文档站暴露面：隐藏接口 SDK 仍可调，只是不成页。
    """
    from wmshare.api import DOC_META
    pack = json.loads((REPO / "docs" / "api_pack.json").read_text(encoding="utf-8"))
    assert pack["schema_version"] == 2
    entries = {i["key"]: i
               for n in pack["namespaces"]
               for i in (*n["interfaces"], *n["composites"])}
    # 覆盖 1:1：核心 + 组合，一个不多一个不少（隐藏/变体只是元数据，条目仍在）
    assert set(entries) == ({f"{ns}.{m}" for _, ns, m, _, _ in FRIENDLY_INDEX}
                            | {f"{ns}.{m}" for ns, ms in COMPOSITE_METHODS.items() for m in ms})
    assert pack["meta"]["core"] == len(FRIENDLY_INDEX)
    assert pack["meta"]["composite"] == sum(len(v) for v in COMPOSITE_METHODS.values())
    assert pack["meta"]["domains"] == len(CAT.domains)

    for _, ns, method, _, _ in FRIENDLY_INDEX:
        e = entries[f"{ns}.{method}"]
        assert not e["composite"] and e["example"].startswith(f"cli.{ns}.{method}(")
        sig = [n for n, p in inspect.signature(getattr(FRIENDLY_NAMESPACES[ns], method))
               .parameters.items() if n != "self" and not n.startswith("_")]
        assert [p["name"] for p in e["params"]] == sig, f"{ns}.{method} 参数表漂移"
        for p in e["params"]:
            # 五字段+可选枚举对齐 API.md 输入参数表：name/type/required/default/desc
            # （options=枚举完整罗列，value+desc 对，料源目录 yaml）；
            # 必填 ⇔ 该参数签名无默认值；default 为签名 repr 串或 None
            allowed = {"name", "type", "required", "default", "desc", "options"}
            assert set(p) <= allowed and {"name", "type", "required", "desc"} <= set(p) and p["desc"], \
                f"{ns}.{method}.{p['name']} 参数行结构漂移或缺说明"
            for o in p.get("options") or []:
                assert set(o) == {"value", "desc"} and o["value"], \
                    f"{ns}.{method}.{p['name']} options 行结构漂移"
            assert p["desc"] != "—", f"{ns}.{method}.{p['name']} 参数说明缺失"
            assert isinstance(p["type"], str) and p["type"], \
                f"{ns}.{method}.{p['name']} 参数类型缺失"
        # 字段表对齐 API.md 输出字段表：name/type/unit/desc/fields/optional
        # （类型/单位结构化列；守护范围不上用户面；optional 自 12-18 清欠批
        # 随行进机器合同——组合面唯一机器合同就是 api_pack，声明-样本对账
        # 门禁按它判定必填集）
        def _assert_field(f: dict, owner: str) -> None:
            assert set(f) <= {"name", "type", "unit", "desc", "fields", "optional"}, \
                f"{owner} 返回字段行结构漂移"
            assert isinstance(f["type"], str) and f["type"], f"{owner}.{f['name']} 字段类型缺失"
            kids = f.get("fields")
            if kids is not None:
                # 多行返回的行级字段（rows[].xxx）：非空数组，结构同顶层
                assert isinstance(kids, list) and kids, f"{owner}.{f['name']} 嵌套字段为空"
                for k in kids:
                    _assert_field(k, f"{owner}.{f['name']}[]")

        for f in e["returns"]["fields"]:
            _assert_field(f, f"{ns}.{method}")
        # intro（docstring 正文段落，可选键）：要么缺席要么字符串数组
        intro = e.get("intro")
        if intro is not None:
            assert isinstance(intro, list) and intro \
                and all(isinstance(seg, str) and seg for seg in intro), \
                f"{ns}.{method} intro 结构漂移（应为非空字符串数组）"
        # 返回说明不得泄漏「ARR ·/MAP ·」等内部形态前缀（kind 字段单独表达）
        rd = e["returns"]["desc"] or ""
        assert not rd.startswith(("ARR · ", "MAP · ", "标量 · ", "数值 · ")), \
            f"{ns}.{method} 返回说明泄漏形态前缀"
        t = e["test"]
        if t is not None and t.get("kind") == "offline":
            # 零 EC 离线元数据面（4.31.0）：静态期望表，不发请求
            assert t.get("ec") == 0 and isinstance(t.get("expected"), list) \
                and t.get("expected") and t.get("note"), \
                f"{ns}.{method} offline test 结构漂移"
        elif t is not None:
            assert t["path"] == "/v1/analysis/xs/eval"
            bodies = t.get("steps") or [t["body"]]
            assert 1 <= len(bodies) <= 3, f"{ns}.{method} 回放步数应 1~3"
            for body in bodies:
                assert body.get("symbol") and body.get("xs_lines") \
                    and body.get("mode") == "call"
                assert any(ln.lstrip().startswith("return") for ln in body["xs_lines"]), \
                    f"{ns}.{method} eval payload 缺 return 行"
        assert "demo" not in e, f"{ns}.{method} api_pack 仍有 demo 字段残留"
        # DOC_META 与 pack 条目互证：隐藏/变体标记必须精确一致
        meta = DOC_META.get((ns, method))
        if meta is None:
            assert e["docs_visible"] and "page" not in e, \
                f"{ns}.{method} 不应有隐藏/变体标记"
        elif "page" in meta:
            assert e["docs_visible"] is False and e.get("page") == meta["page"], \
                f"{ns}.{method} 变体归属漂移"
            assert e["key"] in {v["key"] for v in entries[meta["page"]].get("variants", [])}, \
                f"{ns}.{method} 未挂到宿主页 variants"
        else:
            assert e["docs_visible"] is False, f"{ns}.{method} 应隐藏"

    # 多次 eval 不可单次回放的组合接口（2026-12-09 起 statements.notes/notes_index
    # 随 rptdom 公开化解锁单次 eval 一键测试，移出本集合）
    # 4.31.0：kline.adj_factor 移出（定步数 2 步可顺序回放）；剩余五面是
    # 「eval 次数随数据变化 / 本地出图」的本机计算面，显式 null + test_note。
    multi_eval_composites = {
        ("cbond", "daily"), ("cbond", "article"), ("cbond", "figures"),
        ("cbond", "report"),
        ("backtest", "run"),
    }
    # 4.26.0：组合面方法级示例接线——example 与 COMPOSITE_EXAMPLE_METHODS
    # 一致（payload 型入参面未登记、保持 None）；单行示例过 validate_examples
    # E2 参数校验，与核心接口同合同。
    from tools._introspect import COMPOSITE_EXAMPLE_METHODS
    for ns, methods in COMPOSITE_METHODS.items():
        for method in methods:
            e = entries[f"{ns}.{method}"]
            assert e["composite"], f"组合接口 cli.{ns}.{method} 标记异常"
            assert e["example"] == COMPOSITE_EXAMPLE_METHODS.get((ns, method)), \
                f"组合接口 cli.{ns}.{method} example 应与 COMPOSITE_EXAMPLE_METHODS 一致"
            if (ns, method) in multi_eval_composites:
                assert e["test"] is None, \
                    f"本机计算面 cli.{ns}.{method} 不应带单次 eval test"
                # 4.31.0 诚实标注闸：不可在线测试必须给出原因 + 可复制示例，
                # 不允许「一句不支持」或三键全空。
                assert e.get("test_note"), \
                    f"本机计算面 cli.{ns}.{method} 缺 test_note（必须说明为何不可回放）"
                # 可复制代码：方法级单行示例，或该命名空间页级示例块（payload
                # 型入参如 cbond.article/figures 无法单行字面量化，走 ns 块）。
                ns_examples = [x for n2 in pack["namespaces"] if n2["ns"] == ns
                               for x in (n2.get("composite_examples") or [])]
                assert e.get("example") or ns_examples, \
                    f"本机计算面 cli.{ns}.{method} 既无方法级 example 也无 ns 级示例块"
            else:
                t = e["test"]
                assert t is not None and t["path"] == "/v1/analysis/xs/eval", \
                    f"可回放组合接口 cli.{ns}.{method} 应具备一键测试 payload"
                bodies = t.get("steps") or [t["body"]]
                for body in bodies:
                    assert body.get("symbol") and body.get("xs_lines") \
                        and body.get("mode") == "call"
                    assert any(ln.lstrip().startswith("return")
                               for ln in body["xs_lines"]), \
                        f"组合接口 cli.{ns}.{method} eval payload 缺 return 行"
            # cn 必须是 docstring 首句截短名（与 desc 整句重复会让站内标题
            # 和正文两段一模一样——_short_cn 的存在意义）
            assert e["cn"] != e["desc"], \
                f"组合接口 cli.{ns}.{method} cn 与 desc 整句重复"
    # 4.31.0 全量闸（用户口径「所有接口都应该支持测试」）：每个成页接口必须有
    # 一条可用路径——在线一键测试（test）、离线静态期望（test.kind=offline）、
    # 或诚实标注本机计算面（test_note + 可复制示例）。三者全空 = 假文档，拦住。
    for key, e in entries.items():
        if not e["docs_visible"]:
            continue
        t = e.get("test")
        if t is not None:
            continue
        ns = e["ns"]
        ns_examples = [x for n2 in pack["namespaces"] if n2["ns"] == ns
                       for x in (n2.get("composite_examples") or [])]
        assert e.get("test_note") and (e.get("example") or ns_examples), \
            f"{key} 成页却无任何测试路径（test/test_note/example 三空）"
    # meta 计数与实体一致（防计数行拍脑袋）
    assert pack["meta"]["test_ready"] == sum(1 for e in entries.values() if e["test"])
    assert pack["meta"]["docs_visible"] == sum(1 for e in entries.values()
                                               if e["docs_visible"])
    assert pack["meta"]["variants"] == sum(1 for e in entries.values() if e.get("page"))
    # 变体宿主必须自身可见（隐藏接口不能当组页宿主）
    for e in entries.values():
        for v in e.get("variants") or []:
            assert e["docs_visible"], f"{e['key']} 是隐藏接口却挂着变体 {v['key']}"
    # 已拍样本：result 键存在即计入（None 也是真实响应=标的无数据）
    sampled = {i["key"] for i in entries.values() if "result" in (i.get("sample") or {})}
    assert pack["meta"]["sampled"] == len(sampled)


def test_llms_lists_composite_interfaces():
    """llms.txt 必须列出组合接口：AI 文档挖掘只读这份索引，漏列会被误判为「没有该 cli 接口」。

    组合方法不是 FRIENDLY_INDEX 成员（底层不是单一目录函数），按域索引天然覆盖不到，
    所以在 llms.txt 单独成节；这里锁住「每个组合方法都出现 + 头部计数含组合数」。
    """
    llms = (REPO / "llms.txt").read_text(encoding="utf-8")
    total = len(FRIENDLY_INDEX) + sum(len(v) for v in COMPOSITE_METHODS.values())
    assert f"{len(FRIENDLY_INDEX)} 个核心接口" in llms
    assert f"{sum(len(v) for v in COMPOSITE_METHODS.values())} 个组合接口" in llms
    assert f"{total} 个 friendly API" in llms
    for ns, methods in COMPOSITE_METHODS.items():
        for method in methods:
            assert f"`cli.{ns}.{method}(" in llms, f"llms.txt 漏列组合接口 cli.{ns}.{method}"


def test_api_md_composite_section_states_facade_and_ec():
    """组合小节必须写明「同样是 cli 门面、可取数计 EC」——防被读成纯本地模块。"""
    assert "可直接调用" in API_MD and "EC 照常计" in API_MD
    assert "wmshare.backtest" in API_MD          # backtest 纯内核指路


def test_api_pack_test_payload_market_matches_symbol_registry():
    """一键测试 payload 的 body.market 必须与标的所属市场一致。

    2026-12-02 实证缺陷：`_capture_eval_payload` 恒用 cn 会话编译，美股披露面
    （intl.query_filings / holdings13f_*，标的 AAPL）捕获出的 payload 带
    `market=cn`——站点上点「在线测试」必报 MARKET_MISMATCH。同批还暴露两条同源
    问题：`_example_kwargs` 不读方法级 `_symbol`（文档示例写 AAPL、payload 发
    00700）、`_payload_usable` 把「含空串实参」一律判废（可选 form="" 是合法
    语义，实测正常返行，却被置成 test=null）。

    独立判据：payload 里的 market 与 symbol 形态必须自洽（字母码 → us、
    6 位数字 → cn、5 位数字 → hk），不看生成器实现。
    """
    pack = json.loads((REPO / "docs" / "api_pack.json").read_text(encoding="utf-8"))
    bad: list[str] = []
    for n in pack["namespaces"]:
        for i in (*n["interfaces"], *n["composites"]):
            test = i.get("test") or {}
            body = test.get("body") or {}
            sym = str(body.get("symbol") or "")
            mkt = str(body.get("market") or "")
            want = _expected_market_for_symbol(sym)
            if want and mkt and mkt != want:
                bad.append(f"{i['key']}: symbol={sym} 应 {want}，payload 发的是 {mkt}")
    assert not bad, "一键测试 payload 市场不一致：\n  " + "\n  ".join(bad)


def _expected_market_for_symbol(sym: str) -> str | None:
    """按代码形态推断市场（与网关注册表口径一致）：6 位=cn、5 位=hk、字母=us。"""
    s = sym.strip()
    if not s:
        return None
    if s.isdigit():
        return {6: "cn", 5: "hk"}.get(len(s))
    if s.replace("_", "").isalnum() and s.upper() == s:
        return "us"
    return None


def test_api_pack_example_symbol_matches_payload_symbol():
    """文档示例与一键测试 payload 必须用同一个标的。

    先例：intl 命名空间级示例是港股 00700，而 SEC 申报/13F 是美股面——示例按
    方法级 `_symbol` 正确写成 AAPL，payload 却仍从命名空间默认取 00700，
    等于「照示例复制跑不通、点测试也跑不通」，两种失败各不相同。

    只比对**两边都像标的代码**的情形：带上 ``=`` 的首参是关键字参数
    （``limit=10`` / ``begin="…"``），与 symbol 无关，跳过。
    """
    pack = json.loads((REPO / "docs" / "api_pack.json").read_text(encoding="utf-8"))
    bad: list[str] = []
    for n in pack["namespaces"]:
        for i in n["interfaces"]:
            example, test = i.get("example"), i.get("test")
            if not example or not test:
                continue
            m = re.search(rf"cli\.{re.escape(n['ns'])}\.{re.escape(i['method'])}\((.*)\)$",
                          example)
            if not m:
                continue
            first = m.group(1).split(",", 1)[0].strip().strip('"').strip("'")
            if not first or "=" in first or first.startswith("["):
                continue  # 关键字参数/列表实参不是 symbol 位置
            payload_sym = str((test.get("body") or {}).get("symbol") or "")
            if not payload_sym or not _expected_market_for_symbol(first):
                continue  # 首参不是标的代码（窗口天数等）
            if first != payload_sym:
                bad.append(f"{i['key']}: 示例用 {first}，payload 用 {payload_sym}")
    assert not bad, "示例与一键测试标的不一致：\n  " + "\n  ".join(bad)


def test_sample_slice_matches_data_direction():
    """文档样本切片：日期升序取最新尾部；新→旧/榜单/无日期取头部。

    旧实现一律取尾部：排名榜（净流入降序）截到尾部全零行、披露列表（新→旧）
    截到最旧一期，文档示例与新鲜度审计都会被误导（2026-12-03 实证）。
    """
    import sys
    sys.path.insert(0, str(REPO / "tools"))
    from gen_api_docs import _sample_slice  # noqa: E402

    asc = [{"date": f"2026-01-{i:02d}", "v": i} for i in range(1, 9)]
    assert [r["v"] for r in _sample_slice(asc, 3)] == [6, 7, 8]
    desc = list(reversed(asc))
    assert [r["v"] for r in _sample_slice(desc, 3)] == [8, 7, 6]
    # 全同日期=榜单/快照：取头部（首行=最优），不取尾部
    snap = [{"date": "2026-01-01", "rank": i} for i in range(8)]
    assert [r["rank"] for r in _sample_slice(snap, 3)] == [0, 1, 2]
    # 无日期列（如 moneyflow.board）：头部
    board = [{"symbol": str(i), "net_mf": -i} for i in range(8)]
    assert [r["symbol"] for r in _sample_slice(board, 3)] == ["0", "1", "2"]
    # 扩展日期键：file_date 降序取头部、sas 升序取尾部
    filings = [{"file_date": f"2026-11-{d:02d}", "id": d} for d in (25, 20, 15, 10)]
    assert [r["id"] for r in _sample_slice(filings, 2)] == [25, 20]
    sas_asc = [{"sas": f"2026:D{i:03d}", "v": i} for i in (1, 2, 3, 4)]
    assert [r["v"] for r in _sample_slice(sas_asc, 2)] == [3, 4]
    # 标量序列沿用尾部（时序契约）
    assert _sample_slice([1, 2, 3, 4], 2) == [3, 4]


def test_issue_templates_frontmatter_consistent():
    """三个 issue 模板并存且 frontmatter 与 house style 一致（#6）。"""
    tpl_dir = REPO / ".github" / "ISSUE_TEMPLATE"
    tpls = {p.name: p.read_text(encoding="utf-8") for p in sorted(tpl_dir.glob("*.md"))}
    assert set(tpls) == {"bug_report.md", "data_report.md", "feature_request.md"}
    for name, text in tpls.items():
        assert text.startswith("---\n"), f"{name}: frontmatter missing"
        meta, _, body = text[4:].partition("\n---\n")
        fields = dict(
            line.split(": ", 1) for line in meta.splitlines() if ": " in line
        )
        assert set(fields) == {"name", "about", "title", "labels", "assignees"}, (
            f"{name}: frontmatter fields drifted: {sorted(fields)}"
        )
        title = fields["title"].strip('"')
        assert title.startswith("[") and title.endswith(" "), f"{name}: title prefix"
        assert fields["assignees"] == '""'
    # 数据反馈模板的标题前缀与标签（#6 验收）
    data_meta = dict(
        line.split(": ", 1)
        for line in tpls["data_report.md"].splitlines()[1:6]
        if ": " in line
    )
    assert data_meta["title"] == '"[data] "'
    assert data_meta["labels"] == "question"
    # 核对字段齐备：指标码/接口、symbol、日期、期望值、实际值、凭证档位
    body = tpls["data_report.md"]
    for needle in ("指标码 / 接口名", "标的与日期", "期望值", "实际值", "凭证档位", "复现代码"):
        assert needle in body, f"data_report missing section: {needle}"
