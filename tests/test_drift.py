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


def test_server_json_no_drift():
    """server.json 由 gen_server.py 从 __version__ 单源生成（2026-12-26 补锁）。

    check_version 六处互校跑的是 tmp 副本，能抓「版本值改错」，抓不住
    「server.json 其它字段（如 description 里的 3,056 计数）与生成器输出
    漂移」——与其他 gen_* 同范式补进 drift 门禁。
    """
    r = _run(["tools/gen_server.py", "--check"])
    assert r.returncode == 0, r.stdout + r.stderr


def test_publish_facts_no_drift():
    """对外发布事实快照（R7）：skillhub 三卡事实门禁的真源，目录变更须重烤。"""
    r = _run(["tools/gen_publish_facts.py", "--check"])
    assert r.returncode == 0, r.stdout + r.stderr


def test_mcp_no_hardcoded_version():
    """MCP 包源码不得硬编码版本字面量（全部走 wmshare.__version__）。

    mcp/core.py 出站头 `wmshare-mcp/{wmshare.__version__}` 是版本唯一出口；
    硬编码副本会让升级漏改处静默上报旧版本（D3，2026-12-26 锁）。
    """
    import re

    src = (REPO / "src" / "wmshare" / "mcp")
    hits = []
    for py in sorted(src.glob("*.py")):
        m = re.search(r"wmshare-mcp/\d", py.read_text(encoding="utf-8"))
        if m:
            hits.append(f"{py.name}:{m.start()}")
    assert not hits, f"mcp 包发现硬编码版本字面量（应引用 wmshare.__version__）：{hits}"
