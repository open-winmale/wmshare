"""漂移门禁测试：generated 与 scripts SoT 一致；domains 通过合同校验。

scripts 仓不存在时跳过 extractor --check（CI 外环境）。
"""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *cmd], cwd=REPO,
                          capture_output=True, text=True)


def test_validate_catalog_green():
    r = _run(["tools/validate_catalog.py"])
    assert r.returncode == 0, r.stdout + r.stderr


def test_api_docs_no_drift():
    r = _run(["tools/gen_api_docs.py", "--check"])
    assert r.returncode == 0, r.stdout + r.stderr


def test_typed_api_no_drift():
    r = _run(["tools/gen_typed_api.py", "--check"])
    assert r.returncode == 0, r.stdout + r.stderr


def test_openapi_no_drift():
    r = _run(["tools/gen_openapi.py", "--check"])
    assert r.returncode == 0, r.stdout + r.stderr


def test_llms_no_drift():
    r = _run(["tools/gen_llms.py", "--check"])
    assert r.returncode == 0, r.stdout + r.stderr


def test_indicators_no_drift():
    r = _run(["tools/gen_indicators.py", "--check"])
    assert r.returncode == 0, r.stdout + r.stderr


def test_extractor_check_no_drift():
    r = _run(["tools/extract_from_scripts.py", "--check"])
    out = r.stdout + r.stderr
    # 按退出码哨兵判定，不再靠 "not found"+"upstream" 子串启发式：
    # 后者在本机上游可见但产物真漂移时会误判为 FAIL(1) 而非可识别的漂移。
    # 真漂移仍然是 FAIL —— generated/* 需维护者执行
    # `python tools/extract_from_scripts.py` 从上游同步（见 CONTRIBUTING.md）。
    if r.returncode == 2 and "UPSTREAM_UNAVAILABLE" in out:
        import pytest
        pytest.skip("upstream 不可见（维护者本机才有），跳过 extractor 漂移检查")
    assert r.returncode == 0, out


def test_inventory_anchor_is_self_consistent():
    """无上游树时的**兜底防线**：锚点与产物内部必须自洽。

    背景（BACKLOG「extractor drift 在无 ../script 树的 CI 中自动 SKIP」）：
    CI 永远看不到 `../script`，`test_extractor_check_no_drift` 于是恒 skip——
    「inventory 里的 `upstream_rev` 停在三周前、而上游又改了 20 个函数」这种
    腐化在 CI 是完全不可见的。上游可见性无法在 CI 解决（跨仓权限），但**锚点
    自身的自洽性**可以：锚点必须是非空 commit 短 SHA、且与 inventory 声明的
    函数总数一致。这样至少阻止「手改了 inventory 却忘了升锚点」「锚点被清空
    但仍声称已同步」两类腐化。

    真漂移（上游改了函数但锚点没动）仍需维护者本地跑 extractor——已登记
    BACKLOG，本测试只是把「完全无防线」提到「至少自洽」。
    """
    import json
    import re
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    inv = json.loads(
        (repo / "src/wmshare/_catalog/generated/inventory.json").read_text(encoding="utf-8"))

    rev = str(inv.get("upstream_rev") or "")
    assert re.fullmatch(r"[0-9a-f]{7,40}", rev), (
        f"inventory.upstream_rev 不是合法 commit 短 SHA：{rev!r}"
        "（锚点缺失时无法判断产物对应哪一版上游）")

    # 函数清单与计数自洽（extract 生成时的 function_count 若与实测不符，
    # 说明文件被手改或只同步了一半）
    fns = inv.get("functions") or []
    declared = inv.get("function_count")
    if isinstance(declared, int):
        assert declared == len(fns), (
            f"inventory.function_count={declared} 与实测函数数 {len(fns)} 不符"
            "（疑似手改生成物或只同步了一半）")

    # 目录消费面必须能全部回查到 inventory（防「目录引用了不存在的函数」——
    # 这是 validate_catalog 的防编造闸，但 CI 里 inventory 若被手改就绕过了）
    import sys
    sys.path.insert(0, str(repo / "src"))
    from wmshare.catalog import load

    cat = load()
    inv_names = {f.get("name") for f in fns if isinstance(f, dict)}
    catalog_names = {n for names in cat.functions_by_domain().values() for n in names}
    orphan = sorted(catalog_names - inv_names)
    assert not orphan, (
        f"目录声明了 inventory 里不存在的函数（防编造闸被绕过）：{orphan[:10]}")


def test_metric_taxonomy_sidecar_no_drift():
    r = _run(["tools/extract_metric_taxonomy.py", "--check"])
    assert r.returncode == 0, r.stdout + r.stderr


def test_metric_taxonomy_contract():
    r = _run(["tools/validate_metric_taxonomy.py"])
    assert r.returncode == 0, r.stdout + r.stderr
