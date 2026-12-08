"""validate_catalog 的 Gate 6：inventory 反向差集 allowlist 与计数自洽。"""
from __future__ import annotations

import copy
import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "validate_catalog.py"


def _load():
    spec = importlib.util.spec_from_file_location("validate_catalog_under_test", TOOL)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _real_curated(mod):
    from wmshare.catalog import load
    return {name for names in load().functions_by_domain().values() for name in names}


def test_real_inventory_reverse_diff_is_empty():
    mod = _load()
    assert mod.reverse_diff(mod.INVENTORY, _real_curated(mod)) == []
    # 不硬编码 275 / 6：上游新增 helper/待收编面且已登记 allowlist 是合法演进。
    # 只锁自洽关系：inventory 条目数 == 目录函数数 + 内部 helper 数 + 待收编面数。
    curated = _real_curated(mod)
    assert (len(mod.INVENTORY["functions"])
            == len(curated) + len(mod.INTERNAL_HELPERS) + len(mod.DEFERRED_SURFACES))
    assert mod.INVENTORY["function_count"] == len(mod.INVENTORY["functions"])


def test_upstream_new_helper_without_allowlist_is_rejected():
    mod = _load()
    inventory = copy.deepcopy(mod.INVENTORY)
    inventory["functions"].append({"name": "segments.new_helper", "params": []})
    inventory["function_count"] += 1
    errors = mod.reverse_diff(inventory, _real_curated(mod))
    assert len(errors) == 1 and "segments.new_helper" in errors[0]


def test_stale_allowlist_entry_is_rejected():
    mod = _load()
    errors = mod.reverse_diff(mod.INVENTORY, _real_curated(mod),
                              helpers=mod.INTERNAL_HELPERS | {"segments.gone"})
    assert any("segments.gone" in e for e in errors)


def test_deferred_surface_not_in_inventory_is_rejected():
    """待收编清单必须随 inventory 收敛：已收编/上游删除的名字留在清单即报错。"""
    mod = _load()
    errors = mod.reverse_diff(mod.INVENTORY, _real_curated(mod),
                              deferred=mod.DEFERRED_SURFACES | {"kline.gone"})
    assert any("kline.gone" in e for e in errors)


def test_unregistered_public_surface_is_still_rejected():
    """DEFERRED 不是兜底桶：未登记的新公开面仍要被拦下。"""
    mod = _load()
    inventory = copy.deepcopy(mod.INVENTORY)
    inventory["functions"].append({"name": "kline.brand_new", "params": []})
    inventory["function_count"] += 1
    errors = mod.reverse_diff(inventory, _real_curated(mod))
    assert len(errors) == 1 and "kline.brand_new" in errors[0]


def test_function_count_mismatch_is_rejected():
    mod = _load()
    inventory = dict(mod.INVENTORY)
    inventory["function_count"] = 999
    errors = mod.reverse_diff(inventory, _real_curated(mod))
    assert any("function_count=999" in e for e in errors)


def test_duplicate_yaml_keys_are_rejected():
    import pytest

    mod = _load()
    raw = "id: demo\nfunctions:\n  - name: demo.a\n    ranges:\n      close: [0, 10]\n      close: [0, 20]\n"
    with pytest.raises(ValueError, match="重复键 'close'"):
        mod.load_yaml_unique(raw, "demo.yaml")


def test_all_real_domain_yamls_have_no_duplicate_keys():
    mod = _load()
    files = sorted(mod.DOMAINS.glob("*.yaml"))
    assert files
    for path in files:
        doc = mod.load_yaml_unique(path.read_text(encoding="utf-8"), str(path))
        assert isinstance(doc, dict)

