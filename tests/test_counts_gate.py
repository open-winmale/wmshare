"""对外计数门禁自身的行为守护（离线，不联网）。

**为什么测门禁本身**：`tools/check_counts.py` 是「对外报错数」这条历史事故线
（127 → 2,639 → 2,752 → 站点 36 → 跨仓 42/43/47）的唯一正向防线。门禁如果被
删掉、扫描面被砍短、或匹配器被放宽，事故会静默复发且没人发现——这正是
`seoAssets.test.ts` 黑名单假绿一周的教训。所以这里锁三件事：

  1. **存在性与扫描面**：脚本在、扫描面覆盖全部公开计数文件，一个都不能少；
  2. **捕获能力自证**：故意注入陈旧值（含换数字 / 插 HTML 标签 / 换名词三种
     历史事故形态）必须被捕获，不能靠「恰好当前文档都对」蒙混；
  3. **真源真实性**：真源取自目录运行时值，不是硬编码常量（改目录即变）。

全部离线执行，不依赖 git 与网络。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GATE = REPO / "tools" / "check_counts.py"


def _load_gate():
    """以模块方式加载 tools/check_counts.py（tools/ 不是包）。"""
    spec = importlib.util.spec_from_file_location("check_counts", GATE)
    assert spec and spec.loader, f"无法加载门禁：{GATE}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_gate_script_exists():
    assert GATE.is_file(), "tools/check_counts.py 缺失——计数门禁被删除即事故复发"


def test_scan_surface_covers_all_public_count_files():
    """扫描面不得缩水：这些文件都载有对外计数，少一个就留一个漂移口。"""
    gate = _load_gate()
    required = {
        "README.md",
        "docs/GUIDE.md",
        "docs/AI.md",
        "docs/README.md",
        "docs/QUICKSTART_EN.md",
        "docs/API.md",
        "llms.txt",
        "llms-full.txt",
        "server.json",
        "src/wmshare/skills/wmshare/SKILL.md",
    }
    missing = required - set(gate.SCAN_FILES)
    assert not missing, f"计数门禁扫描面缺失：{sorted(missing)}"


def test_truth_is_live_not_hardcoded():
    """真源必须是运行时读目录得到的，与硬编码常量脱钩。"""
    gate = _load_gate()
    truth = gate._truth()

    from wmshare.api import FRIENDLY_INDEX, FRIENDLY_NAMESPACES
    from wmshare.catalog import load

    cat = load()
    assert truth["domains"] == len(cat.domains)
    assert truth["functions"] == int(cat.stats()["functions"])
    assert truth["core"] == len(FRIENDLY_INDEX)
    assert truth["namespaces"] == len(FRIENDLY_NAMESPACES)
    assert truth["metric_total"] == int(cat.metrics["count"])
    assert truth["standardized"] == truth["core"] + truth["composite"]


def test_noun_table_covers_documented_count_nouns():
    """名词表必须覆盖所有真实出现过的计数名词，否则那些短语等于没被检查。"""
    gate = _load_gate()
    for noun in ("数据域", "底层函数", "核心接口", "组合接口", "标准化接口",
                 "命名空间", "指标代码", "指标码", "指标组"):
        assert noun in gate.NOUN_TO_KEY, f"名词「{noun}」未纳入真源映射"


class TestCatchesStaleForms:
    """自证：三种历史事故形态都必须被捕获。

    这些用例直接跑 ``scan`` 的匹配逻辑（不写磁盘），保证「换数字 / 插标签 /
    换名词」三条路径都不漏。
    """

    def _scan_text(self, tmp_path: Path, text: str):
        gate = _load_gate()
        target = tmp_path / "probe.md"
        target.write_text(text, encoding="utf-8")
        # 用绝对路径绕过 REPO 拼接：临时改 SCAN_FILES 的解析根
        orig = gate.REPO
        gate.REPO = tmp_path
        try:
            return gate.scan(("probe.md",))
        finally:
            gate.REPO = orig

    def test_catches_wrong_number(self, tmp_path):
        found = self._scan_text(tmp_path, "共 36 个数据域\n")
        assert found == [("probe.md", 1, "数据域", 36)]

    def test_catches_html_tag_separated(self, tmp_path):
        """站点事故形态：<strong>36</strong>个数据域 —— 标签不能挡住识别。"""
        found = self._scan_text(tmp_path, "<li><strong>36</strong>个数据域</li>\n")
        assert found == [("probe.md", 1, "数据域", 36)]

    def test_catches_markdown_table_cell(self, tmp_path):
        """站点事故形态：| 数据域 | 36 | —— 数字在表格单元格不能漏。"""
        found = self._scan_text(tmp_path, "| 指标码 | 2,979（站点目录） |\n")
        assert found and found[0][2] == "指标码" and found[0][3] == 2979

    def test_catches_bare_function_noun(self, tmp_path):
        """GUIDE 事故形态：468 个函数（省略「底层」）也要按 functions 校验。"""
        found = self._scan_text(tmp_path, "本地只提供可查询的接口清单（468 个函数/3056 个指标码）\n")
        assert any(n == "底层函数" and v == 468 for _, _, n, v in found), found

    def test_ignores_version_fragments(self, tmp_path):
        """`v1.1.0 函数前缀…` 里的 1 不是计数，不能误报。"""
        found = self._scan_text(tmp_path, "- v1.1.0 函数前缀 index.* → indices.*\n")
        assert not any(n == "底层函数" for _, _, n, _ in found), found

    def test_ignores_local_subset_stats(self, tmp_path):
        """域内子集（`disc.bonus 域 45 个函数`）是局部统计，不该逼成全库值。"""
        found = self._scan_text(tmp_path, "| `cli.dividend`（`disc.bonus` 域 45 个函数） |\n")
        assert not any(n == "底层函数" for _, _, n, _ in found), found

    def test_ignores_declaration_subset(self, tmp_path):
        """`共 190 个函数带 units 声明` 是覆盖率子集，不是全库函数数。"""
        found = self._scan_text(tmp_path, "> 共 190 个函数带 units / ranges / checks 声明\n")
        assert not any(n == "底层函数" for _, _, n, _ in found), found


def test_current_repo_is_clean():
    """当前仓库必须干净通过——否则门禁挂了却没人修，等于没门禁。"""
    gate = _load_gate()
    assert gate.main([]) == 0


def test_cross_repo_nouns_require_skillhub_traceability():
    """跨仓技能/Role 数不校验数值，但必须可溯源到 SkillHub。"""
    gate = _load_gate()
    hits = gate.scan_cross_repo()
    for rel, lineno, noun, num in hits:
        line = (REPO / rel).read_text(encoding="utf-8").splitlines()[lineno - 1]
        assert "SkillHub" in line or "skillhub" in line, (
            f"{rel}:{lineno}「{num} {noun}」缺 SkillHub 溯源"
        )
