"""版本一致性门禁：六处互校、SECURITY 表头、只读契约与负向验证。"""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "check_version.py"
SOURCES = {
    "INIT": "src/wmshare/__init__.py",
    "PYPROJECT": "pyproject.toml",
    "SERVER_JSON": "server.json",
    "OPENAPI": "docs/openapi.json",
    "CHANGELOG": "CHANGELOG.md",
    "SECURITY": "SECURITY.md",
}


def _load():
    spec = importlib.util.spec_from_file_location("check_version_under_test", TOOL)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def tree(tmp_path):
    """把六处声明复制到临时树，让门禁只读写副本，绝不碰仓内文件。"""
    for _attr, rel in SOURCES.items():
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / rel, dest)
    mod = _load()
    for attr, rel in SOURCES.items():
        setattr(mod, attr, tmp_path / rel)
    mod.REPO = tmp_path
    return mod, tmp_path


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"负向测试锚点失效：{path.name} 找不到 {old!r}"
    _write(path, text.replace(old, new, 1))


def test_six_sources_agree_on_current_tree(tree, capsys):
    mod, _ = tree
    assert mod.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert "六处版本声明均为" in out


def test_check_is_read_only(tree):
    mod, root = tree
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert mod.main(["--check"]) == 0
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


def test_default_mode_equals_check(tree, capsys):
    mod, _ = tree
    assert mod.main([]) == 0
    assert "六处版本声明均为" in capsys.readouterr().out


def test_unknown_flag_is_rejected(tree):
    mod, _ = tree
    with pytest.raises(SystemExit) as err:
        mod.main(["--write"])
    assert err.value.code == 2


@pytest.mark.parametrize("attr,old_tmpl,new,marker", [
    ("PYPROJECT", 'attr = "wmshare.__version__"', 'attr = "other.__version__"',
     "pyproject.toml::project.version"),
    ("INIT", '__version__ = "{V}"', '__version__ = "9.9.9"',
     "server.json::version"),
    ("CHANGELOG", "## [{V}]", "## [9.9.9]",
     "CHANGELOG.md::top release"),
])
def test_text_source_mismatch_is_reported(tree, capsys, attr, old_tmpl, new, marker):
    """任一文本声明的版本被改坏时，门禁必须报不一致并点名来源。

    ``old`` 由当前版本模板化——硬编码具体版本号会让这条测试在每次发版后失效。
    PYPROJECT 用例改坏 ``[tool.setuptools.dynamic] version.attr``：pyproject 自
    2026-11 起为 dynamic version（无字面量版本），改坏 attr 指向即「双源漂移」。
    """
    import re

    mod, root = tree
    cur = re.search(r'__version__\s*=\s*"([^"]+)"',
                    (root / SOURCES["INIT"]).read_text(encoding="utf-8")).group(1)
    _replace(root / SOURCES[attr], old_tmpl.format(V=cur), new)
    assert mod.main(["--check"]) == 1
    err = capsys.readouterr().err
    assert "版本声明不一致" in err and marker in err
    # PYPROJECT 用例改坏的是 dynamic attr（错误信息里带 attr 而非版本号数字），
    # 其余用例改坏的是版本字面量本身。
    if attr != "PYPROJECT":
        assert "9.9.9" in err


@pytest.mark.parametrize("which", ["root", "package"])
def test_server_json_mismatch_is_reported(tree, capsys, which):
    mod, root = tree
    path = root / SOURCES["SERVER_JSON"]
    doc = json.loads(path.read_text(encoding="utf-8"))
    if which == "root":
        doc["version"] = "9.9.9"
    else:
        doc["packages"][0]["version"] = "9.9.9"
    _write(path, json.dumps(doc, ensure_ascii=False, indent=2))
    assert mod.main(["--check"]) == 1
    err = capsys.readouterr().err
    assert "server.json::" in err and "9.9.9" in err


def test_openapi_mismatch_is_reported(tree, capsys):
    mod, root = tree
    path = root / SOURCES["OPENAPI"]
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["info"]["version"] = "9.9.9"
    _write(path, json.dumps(doc, ensure_ascii=False))
    assert mod.main(["--check"]) == 1
    assert "docs/openapi.json::info.version" in capsys.readouterr().err


@pytest.mark.parametrize("old_tmpl,new,marker,needle", [
    ("| {MINOR}.x  | ✅（当前 minor 线）", "| 9.9.x  | ✅（当前 minor 线）",
     "SECURITY.md::当前 minor 线", "9.9"),
    ("as_of `{V}`", "as_of `9.9.9`", "SECURITY.md::Last reviewed as_of", "9.9.9"),
])
def test_security_mismatch_is_reported(tree, capsys, old_tmpl, new, marker, needle):
    """SECURITY.md 表头/as_of 被改坏时必须报错（锚点随当前版本模板化，防发版后失效）。"""
    import re

    mod, root = tree
    cur = re.search(r'__version__\s*=\s*"([^"]+)"',
                    (root / SOURCES["INIT"]).read_text(encoding="utf-8")).group(1)
    minor = ".".join(cur.split(".")[:2])
    _replace(root / SOURCES["SECURITY"],
             old_tmpl.format(V=cur, MINOR=minor), new)
    assert mod.main(["--check"]) == 1
    err = capsys.readouterr().err
    assert marker in err and needle in err and f"✗ {marker}" in err


def test_apply_rolls_table_and_as_of_on_minor_bump(tree, capsys):
    """minor 前进一档：✅ 滚动为当前/上一，旧上一降 ❌，as_of/日期推进，表内空行愈合。"""
    import re

    mod, root = tree
    cur = re.search(r'__version__\s*=\s*"([^"]+)"',
                    (root / SOURCES["INIT"]).read_text(encoding="utf-8")).group(1)
    major, minor, _ = cur.split(".")
    next_minor = f"{major}.{int(minor) + 1}"
    prev_minor = f"{major}.{minor}"
    older_minor = f"{major}.{int(minor) - 1}"
    _replace(root / SOURCES["INIT"], f'__version__ = "{cur}"', f'__version__ = "{next_minor}.0"')
    rc = mod.main(["--apply"])  # 其余五处仍是旧版本 → 整体校验返回 1 属预期
    out = capsys.readouterr().out
    assert rc in (0, 1) and f"对齐基准窗口 ✅ {next_minor}.x / {prev_minor}.x" in out
    assert f"对齐基准窗口 ✅ {next_minor}.x / {prev_minor}.x" in out
    assert f"as_of `{next_minor}.0`" in out

    sec = (root / SOURCES["SECURITY"]).read_text(encoding="utf-8")
    assert f"| {next_minor}.x  | ✅（当前 minor 线） |" in sec
    assert f"| {prev_minor}.x  | ✅（上一 minor 线） |" in sec
    # 旧上一线（过期窗口标注）降级 ❌；手工「更早」档与兜底行原样保留
    assert f"| {older_minor}.x  | ❌（更早 minor 线，请升级到当前线） |" in sec
    assert f"| {older_minor}.x  | ✅" not in sec
    assert "| 4.34.x  | ✅（更早，安全修复仅关键项） |" in sec
    assert "| 4.21.x 及更早 |" in sec and "| 其余旧版本 |" in sec
    assert re.search(rf"Last reviewed: \d{{4}}-\d{{2}}-\d{{2}}（as_of `{re.escape(next_minor)}\.0`）", sec)


def test_apply_patch_bump_only_touches_as_of(tree, capsys):
    """patch 前进：表体不动，仅 as_of/日期推进。"""
    import re

    mod, root = tree
    cur = re.search(r'__version__\s*=\s*"([^"]+)"',
                    (root / SOURCES["INIT"]).read_text(encoding="utf-8")).group(1)
    major, minor, patch = cur.split(".")
    next_patch = f"{major}.{minor}.{int(patch) + 1}"
    prev_minor = f"{major}.{minor}"
    before_table = f"| {prev_minor}.x  | ✅（当前 minor 线） |"
    _replace(root / SOURCES["INIT"], f'__version__ = "{cur}"', f'__version__ = "{next_patch}"')
    rc = mod.main(["--apply"])  # 其余五处未动 → 返回 1 属预期；apply 只管 SECURITY 腿
    out = capsys.readouterr().out
    assert rc in (0, 1) and "支持版本表" not in out and f"as_of `{next_patch}`" in out
    assert before_table in (root / SOURCES["SECURITY"]).read_text(encoding="utf-8")


def test_apply_is_idempotent(tree, capsys):
    """同一基准连跑两次：第二次必须零改动（文件不再变化）。"""
    mod, root = tree
    sec_path = root / SOURCES["SECURITY"]
    assert mod.main(["--apply"]) == 0
    after_first = sec_path.read_bytes()
    assert mod.main(["--apply"]) == 0
    assert "无需改动" in capsys.readouterr().out
    assert sec_path.read_bytes() == after_first


def test_apply_then_check_passes_security_leg(tree, capsys):
    """--apply 后 SECURITY 两条腿必须满足 --check（其余五处不在此测试范围）。"""
    mod, root = tree
    assert mod.main(["--apply"]) == 0
    err = capsys.readouterr().err
    assert "SECURITY.md::" not in err  # SECURITY 两行不再出现在不一致清单
