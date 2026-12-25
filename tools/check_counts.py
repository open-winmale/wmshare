#!/usr/bin/env python3
"""对外计数一致性门禁（正向断言，反黑名单）。

**为什么要这个门禁**：历史上同一类事故反复发生——README/GUIDE/站点各自手写
「N 个数据域」「N 个指标代码」，改目录后漏刷一处即对外报错数。此前的防线是
「过时值黑名单」（`test_docs_no_stale_counts`、站点 `seoAssets.test.ts`），
但黑名单只能覆盖**已经发现过**的写法：换个数字、加个 HTML 标签、换个名词
（「468 个函数」而非「468 个底层函数」）就整条漏过。实测 2026-12-22：
站点黑名单写 `"36 个数据域"`，实际 HTML 是 `<strong>36</strong>个数据域`，
测试假绿一周。

**本门禁反转方向**：不再枚举坏值，而是枚举**全部计数短语**，要求每一个
要么等于真源值，要么在 EXEMPT 里显式登记理由。新增一个没见过的计数短语
会直接 FAIL，而不是静默放行——这才是「旧值无法回潮」的充分防线。

真源（单一事实源，全部运行时取自目录，不手写）：
  * domains       ← Catalog.domains 数量
  * functions     ← Catalog.stats()["functions"]
  * core          ← len(FRIENDLY_INDEX)
  * composite     ← api_pack.meta["composite"]
  * standardized  ← core + composite
  * namespaces    ← len(FRIENDLY_NAMESPACES)
  * metric_total  ← Catalog.metrics["count"]
  * metric_groups ← 各域 metric_groups 之和
  * curated       ← 各域 metric_groups 内指标条数之和

**双口径（兼容在途开发）**：除工作区真源外，另算一份 ``HEAD 基线真源``
（``git show HEAD:domains/*.yaml`` 重新计数）。某处声明只要等于**任一**口径
即视为 OK——原因是长期存在的正常形态：目录 yaml 先加函数，文档声明面留到
同一提交里刷新，期间工作区必然短暂「不一致」。两个口径都对不上才是真漂移。
CI 在干净检出上跑，两口径天然相同，等于严格校验。

扫描面：对外声明计数的公开文档与机器可读描述（见 SCAN_FILES）；生成物
（docs/API.md、llms*.txt、server.json）由 tools/gen_*.py 写值，同样纳入
校验——生成器口径漂移同样要拦。

用法：
    python3 tools/check_counts.py            # 校验，FAIL 退出码 1
    python3 tools/check_counts.py --list     # 只打印实际发现的计数短语（调试用）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

SCAN_FILES = (
    "README.md",
    "docs/GUIDE.md",
    "docs/AI.md",
    "docs/README.md",
    "docs/QUICKSTART_EN.md",
    "docs/API.md",
    "docs/INTERFACE_SPEC.md",
    "docs/METRIC_ADAPTER.md",
    "docs/INTERFACE_REVIEW.md",
    "docs/INDICATORS.md",
    "docs/AI.md",
    "llms.txt",
    "llms-full.txt",
    "server.json",
    "src/wmshare/skills/wmshare/SKILL.md",
)

# 名词 → 真源键。键必须是 _truth() 返回的键；同义名词归一到同一键。
NOUN_TO_KEY = {
    "数据域": "domains",
    "底层函数": "functions",
    "核心接口": "core",
    "组合接口": "composite",
    "标准化接口": "standardized",
    "命名空间": "namespaces",
    "指标代码": "metric_total",
    "指标码": "metric_total",
    "指标组": "metric_groups",
    "friendly API": "standardized",
    "精选常用指标代码": "curated",
    "精选指标码": "curated",
}

# 「N 个XX」通用形态：数字（可带千分位/小数）+ 可选「个」+ 名词。
# 名词按长优先排列，避免「核心接口」被「接口」类前缀截断（当前无更短前缀，
# 新增名词时须保证长词在前）。
_NOUNS = "|".join(sorted(NOUN_TO_KEY, key=len, reverse=True))

# 数字与名词之间允许的「噪声」：`个`、空白、以及任意 HTML/Markdown 修饰标签。
# 这条是站点假绿事故的直接教训——黑名单写 "36 个数据域" 匹配不到
# "<strong>36</strong>个数据域"，于是线上错了整整一周没人发现。
# 归一化时先把标签抹成空串再做匹配，等价于「标签不参与识别」。
_TAG_RE = re.compile(r"<[^>]{1,40}>")
COUNT_RE = re.compile(r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:个)?\s*(" + _NOUNS + r")")

# Markdown 表格形态：`| 数据域 | 36 |` —— 数字在前一列、名词在另一列。
# 站点 `llms-full.txt` 的核心数字表就是这种排版，事故时「| 数据域 | 36 |」
# 逃过所有黑名单。这里单独识别「名词在左、数字在右」的表行。
_TABLE_ROW_RE = re.compile(r"^\s*\|(.+)\|\s*$")
_TABLE_CELLS_SPLIT = re.compile(r"(?<!\\)\|")

# 裸「函数」形态：`468 个函数` 这类省略名词的写法（不是「底层函数」全称）。
# 历史上 GUIDE FAQ 用它写了 468（真值 490），而按名词表匹配不到 → 静默漂移。
# 单独列一个正则，避免把「N 个函数」误当成「底层函数」以外的其它口径。
BARE_FUNC_RE = re.compile(r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:个)?\s*函数")
# 已带限定词的名词不再走 BARE_FUNC_RE 重复计数（下面用 span 去重）。
QUALIFIED_FUNC_RE = re.compile(r"[0-9][0-9,]*(?:\.[0-9]+)?\s*(?:个)?\s*底层函数")

# 局部子集判据：数字**之前**紧邻（不含空格）出现以下标记，即视为局部统计，
# 不参与全库总数校验。实测来源（2026-12-22）：
#   * `disc.bonus 域 45 个函数`      —— 域内函数数
#   * `共 190 个函数带 units 声明`    —— 声明覆盖率子集
# 注意：判据必须**紧邻**（中间最多一个空格），否则「清单（468 个函数/3056 个
# 指标码）」里的「清单」会被误判为子集限定词——这是本门禁第一版的真实误杀。
_SUBSET_MARKERS_BEFORE = (
    "域", "命名空间", "表", "组", "类", "节", "章", "接口", "方法",
    "共 ", "有 ", "仅 ", "其中", "剩余", "其余", "另 ",
)
# 「N 个函数带…」这类后继限定语（覆盖率子集）
_SUBSET_AFTER_RE = re.compile(r"^个函数(?:带|无|标|已|未|有|缺)")

# 显式豁免：命中即跳过，必须写理由。只登记**确实不是**当前真值口径的用法。
# 典型：规范/事故记录里引用的历史错误值——那些数字必须保留（讲清事故），
# 但绝不能当成当前声明。第三元是归一化后的整数字符串（"2,639" → "2639"）。
EXEMPT: tuple[tuple[str, str, str], ...] = (
    # docs/INTERFACE_SPEC.md §5.5 三次事故记录：故意保留错误值作为反面教材
    # （468 个函数 / 42 个命名空间 / 站点 36 域）。属历史现场取证，非当前口径。
    ("docs/INTERFACE_SPEC.md", "468", "底层函数"),
    ("docs/INTERFACE_SPEC.md", "42", "命名空间"),
    ("docs/INTERFACE_SPEC.md", "36", "数据域"),
    # docs/INTERFACE_REVIEW.md 的 4.26.0 成文快照：重审结论/批次路线图不随接口
    # 增长失效，首段已显式标注「数字基线=4.26.0 快照，当前真值以 api_pack.meta 为准」。
    ("docs/INTERFACE_REVIEW.md", "273", "friendly API"),
)

# 跨仓口径（不在本仓真源内，无法运行时自证）：技能数、Role 数由 SkillHub 仓
# `catalog.json` 的 visibility 决定（public+opt_in），站点 `platformStats.ts` 再
# 按 install 镜像目录计数。三个口径天然不同（53 条目 / 47 公开 / 43 镜像卡），
# 因此**本门禁不校验它们**，但要求这处数字带「SkillHub」字样以便溯源 —— 防止
# 有人把 wmshare 侧的旧值当权威（2026-12-22 实测 README 写 42、站点写 43、
# skillhub 实际公开 47）。
CROSS_REPO_NOUNS = ("官方金融 Skill", "金融 Skill", "官方金融技能")

# 未登记名词告警：`N 个XX` 里 XX 不在真源表内也不在跨仓表内时列出，
# 供人工判断是否漏了真源口径（如新增了「N 个数据表」这类统计）。
# 只告警不失败——避免把自然语言里的「3 个交易日」之类误判成计数声明。
UNREGISTERED_NOUN_RE = re.compile(r"([0-9][0-9,]*)\s*个\s*([\u4e00-\u9fa5A-Za-z]{2,10})")


def _truth() -> dict[str, int]:
    """运行时真源：全部从目录/注册表取，绝不手写数字。"""
    from wmshare.api import FRIENDLY_INDEX, FRIENDLY_NAMESPACES
    from wmshare.catalog import load

    cat = load()
    stats = cat.stats()
    groups = sum(len(d.get("metric_groups") or []) for d in cat.domains.values())
    curated = sum(
        len(g.get("metrics") or [])
        for d in cat.domains.values()
        for g in (d.get("metric_groups") or [])
    )
    pack = json.loads((REPO / "docs" / "api_pack.json").read_text(encoding="utf-8"))
    composite = int((pack.get("meta") or {}).get("composite") or 0)
    core = len(FRIENDLY_INDEX)
    return {
        "domains": len(cat.domains),
        "functions": int(stats["functions"]),
        "core": core,
        "composite": composite,
        "standardized": core + composite,
        "namespaces": len(FRIENDLY_NAMESPACES),
        "metric_total": int(cat.metrics["count"]),
        "metric_groups": groups,
        "curated": curated,
    }


def _head_truth() -> dict[str, int] | None:
    """HEAD 基线真源：从已提交的 domains yaml 重新计数。

    只用于「在途开发」的宽容判定——目录加了函数但文档声明面还没在同一提交里
    刷新时，工作区真源会与文档短暂不一致。git 不可用（如发行包内无 .git）时
    返回 None，此时退化为只校验工作区真源。
    """
    try:
        import subprocess

        import yaml
    except ImportError:
        return None

    def _git_show(rel: str) -> str | None:
        proc = subprocess.run(
            ["git", "show", f"HEAD:{rel}"],
            cwd=REPO, capture_output=True, text=True,
        )
        return proc.stdout if proc.returncode == 0 else None

    tot = {"domains": 0, "functions": 0, "metric_groups": 0, "curated": 0}
    domains_dir = REPO / "src" / "wmshare" / "_catalog" / "domains"
    any_ok = False
    for path in sorted(domains_dir.glob("*.yaml")):
        rel = path.relative_to(REPO).as_posix()
        text = _git_show(rel)
        if text is None:
            # HEAD 里没有这个文件（新增域未提交）：工作区多出来的域不参与基线计数。
            continue
        any_ok = True
        doc = yaml.safe_load(text) or {}
        tot["domains"] += 1
        tot["functions"] += len(doc.get("functions") or [])
        for g in doc.get("metric_groups") or []:
            tot["metric_groups"] += 1
            tot["curated"] += len(g.get("metrics") or [])

    if not any_ok:
        return None

    # 这几项来自代码/生成物，HEAD 基线难以无副作用重算：沿用工作区真源
    # （在途开发几乎不改 core/composite/namespaces/metric_total 这几处）。
    cur = _truth()
    tot.update({
        "core": cur["core"],
        "composite": cur["composite"],
        "standardized": cur["standardized"],
        "namespaces": cur["namespaces"],
        "metric_total": cur["metric_total"],
    })
    return {k: int(v) for k, v in tot.items()}


def _norm_int(raw: str) -> int | None:
    """'3,056' → 3056；'490.0' → 490；非整数返回 None（如版本号 '1.2'）。"""
    s = raw.replace(",", "")
    try:
        val = float(s)
    except ValueError:
        return None
    if val != int(val):
        return None
    return int(val)


def scan(files: tuple[str, ...] = SCAN_FILES) -> list[tuple[str, int, str, int]]:
    """返回 [(文件, 行号, 名词, 实际数字)]，供校验与 --list 共用。

    行内先抹掉 HTML 标签再匹配（站点 HTML 用 ``<strong>36</strong>个数据域``
    这类写法，标签是最常见的漏匹配来源）。裸「函数」形态按真源键「functions」
    统计，且与「底层函数」全称去重。
    """
    found: list[tuple[str, int, str, int]] = []
    for rel in files:
        path = REPO / rel
        if not path.is_file():
            continue
        for lineno, line in enumerate(
            path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1
        ):
            plain = _TAG_RE.sub("", line)
            seen_spans: list[tuple[int, int]] = []
            for m in COUNT_RE.finditer(plain):
                num = _norm_int(m.group(1))
                if num is None:
                    continue
                seen_spans.append(m.span())
                found.append((rel, lineno, m.group(2), num))
            # Markdown 表格：`| 数据域 | 36 |`（名词在左、数字在右，同表行）
            # 右侧单元格常带括号说明（`2,979（站点目录）`），故只要求以数字开头。
            row = _TABLE_ROW_RE.match(plain)
            if row:
                cells = [c.strip() for c in _TABLE_CELLS_SPLIT.split(row.group(1))]
                cells = [c for c in cells if c]
                for left, right in zip(cells, cells[1:], strict=False):
                    if left in NOUN_TO_KEY:
                        head = re.match(r"^([0-9][0-9,]*)(?![0-9])", right)
                        if head:
                            num = _norm_int(head.group(1))
                            if num is not None:
                                found.append((rel, lineno, left, num))
            # 裸「函数」：跳过已被「底层函数」全称覆盖的位置，以及局部子集统计
            qualified = [m.span() for m in QUALIFIED_FUNC_RE.finditer(plain)]
            for m in BARE_FUNC_RE.finditer(plain):
                num = _norm_int(m.group(1))
                if num is None:
                    continue
                if any(s <= m.start() < e for s, e in qualified):
                    continue
                if any(s <= m.start() < e for s, e in seen_spans):
                    continue
                # 版本号片段：`v1.1.0 函数前缀…` 里的 `1` 不是计数
                before_ch = plain[m.start() - 1: m.start()] if m.start() else ""
                if before_ch in (".", "v", "V"):
                    continue
                after_num = plain[m.start(1) + len(m.group(1)):][:3]
                if "." in after_num[:2]:
                    continue
                prefix = plain[max(0, m.start() - 12):m.start()]
                # 判据要「紧邻」：只取数字前最后 3 个字符判限定词，避免
                # 「清单（468 个函数…」里的「清单」被当成域级子集标记。
                near = prefix[-3:]
                if any(tok in near for tok in _SUBSET_MARKERS_BEFORE):
                    continue
                if _SUBSET_AFTER_RE.match(plain[m.start(1) + len(m.group(1)):]):
                    continue
                found.append((rel, lineno, "底层函数", num))
    return found


def scan_cross_repo(files: tuple[str, ...] = SCAN_FILES) -> list[tuple[str, int, str, int]]:
    """跨仓口径计数（技能/Role）：不校验数值，只校验可溯源。

    返回 [(文件, 行号, 名词, 数字)]，供 main 检查该行是否带 SkillHub 溯源字样。
    """
    nouns = "|".join(CROSS_REPO_NOUNS)
    pat = re.compile(r"([0-9][0-9,]*)\s*(?:个)?\s*(" + nouns + r")")
    found: list[tuple[str, int, str, int]] = []
    for rel in files:
        path = REPO / rel
        if not path.is_file():
            continue
        for lineno, line in enumerate(
            path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1
        ):
            plain = _TAG_RE.sub("", line)
            for m in pat.finditer(plain):
                num = _norm_int(m.group(1))
                if num is not None:
                    found.append((rel, lineno, m.group(2), num))
    return found


def scan_unregistered(files: tuple[str, ...] = SCAN_FILES) -> list[tuple[str, int, str, int]]:
    """未登记名词告警面：`N 个XX` 里 XX 既不在真源表也不在跨仓表。

    只作提示，不判失败——自然语言里「3 个交易日」「5 个字段」是正常表述。
    作用是让新增的计数口径（如「N 个数据表」）在门禁输出里露头，提醒补真源。
    """
    known = set(NOUN_TO_KEY) | set(CROSS_REPO_NOUNS)
    out: list[tuple[str, int, str, int]] = []
    for rel in files:
        path = REPO / rel
        if not path.is_file():
            continue
        for lineno, line in enumerate(
            path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1
        ):
            plain = _TAG_RE.sub("", line)
            for m in UNREGISTERED_NOUN_RE.finditer(plain):
                noun = m.group(2)
                if noun in known or noun.startswith(("交易日", "字段", "行", "列")):
                    continue
                num = _norm_int(m.group(1))
                if num is not None:
                    out.append((rel, lineno, noun, num))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list", action="store_true", help="只打印发现的计数短语")
    ap.add_argument("--verbose", action="store_true", help="额外列出未登记真源的计数名词")
    args = ap.parse_args(argv)

    truth = _truth()
    head = _head_truth()
    found = scan()

    if args.list:
        for rel, lineno, noun, num in found:
            key = NOUN_TO_KEY[noun]
            ok_work = num == truth[key]
            ok_head = head is not None and num == head.get(key)
            mark = "OK " if (ok_work or ok_head) else "BAD"
            base = f"{truth[key]}" + (f" / HEAD {head[key]}" if head else "")
            print(f"{mark} {rel}:{lineno}  {num} {noun} (真源 {key}={base})")
        print(f"\n工作区真源：{truth}")
        if head:
            print(f"HEAD 真源  ：{head}")
        print(f"共 {len(found)} 处计数短语")
        return 0

    bad: list[str] = []
    for rel, lineno, noun, num in found:
        key = NOUN_TO_KEY[noun]
        expect = truth[key]
        if num == expect:
            continue
        # 双口径：与 HEAD 基线一致也算 OK（在途开发，声明面留到同一提交刷新）。
        if head is not None and num == head.get(key):
            continue
        if (rel, str(num), noun) in EXEMPT:
            continue
        also = f"；HEAD 基线为 {head[key]}" if head and head.get(key) != expect else ""
        bad.append(f"  {rel}:{lineno}  「{num} {noun}」≠ 真源 {key}={expect}{also}")

    if bad:
        print("对外计数与目录真源不一致：\n")
        print("\n".join(bad))
        print(
            "\n工作区真源（运行时取自目录）：\n"
            + "\n".join(f"  {k:14s} {v}" for k, v in truth.items())
            + (
                "\n\nHEAD 基线真源（用于容忍在途开发）：\n"
                + "\n".join(f"  {k:14s} {v}" for k, v in head.items())
                if head else ""
            )
            + "\n\n修法：把上述数字改成对应真源值；若确属其它口径（历史实测引用、"
            "示例代码内的值），在 tools/check_counts.py::EXEMPT 登记 (文件, 数字, 名词)。"
            "\n禁止直接删除本门禁或放宽扫描面绕过。"
        )
        return 1

    print(f"OK：{len(found)} 处计数短语全部与目录真源一致")
    print("  " + " · ".join(f"{k}={v}" for k, v in truth.items()))

    # 跨仓口径：数值不校验（SkillHub 才是真源），只要求同行可溯源。
    untraceable: list[str] = []
    cross = scan_cross_repo()
    for rel, lineno, noun, num in cross:
        line = (REPO / rel).read_text(encoding="utf-8", errors="ignore").splitlines()[lineno - 1]
        if "SkillHub" not in line and "skillhub" not in line:
            untraceable.append(f"  {rel}:{lineno}  「{num} {noun}」未标注 SkillHub 来源")
    if untraceable:
        print("\n跨仓计数缺少溯源（技能/Role 数的权威在 SkillHub 仓，本仓只引用）：\n")
        print("\n".join(untraceable))
        print(
            "\n修法：该句补「SkillHub」字样以便读者溯源；数值本身不在此门禁校验"
            "（口径：catalog.json visibility=public+opt_in）。"
        )
        return 1
    print(f"  · 跨仓口径 {len(cross)} 处（技能/Role）均带 SkillHub 溯源")

    # 未登记名词：只告警
    unreg = scan_unregistered()
    if unreg and "--verbose" in (argv or []):
        print(f"\n提示：{len(unreg)} 处计数名词未登记真源（若属新口径请补 NOUN_TO_KEY）：")
        for rel, lineno, noun, num in unreg[:15]:
            print(f"  {rel}:{lineno}  {num} {noun}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
