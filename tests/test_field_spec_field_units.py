"""field_units（字段展示单位）机制：校验器、文档渲染与单位词表。

背景：目录里 `units` 只收换算 token（percent/yi_yuan/lot），字段单位此前只能塞进
cn 文本；27 个 shape_ref=inventory 接口的字段体由上游生成，本地无 cn 落点。
`field_units` 是纯展示声明（不参与换算），由本组用例钉住三条边界：
  1) 门禁认它（R2 可通过），但空值/野词仍拦；
  2) 变体后缀（kline.query_bars[_adj]）必须能解析到目录函数；
  3) schema 允许该键，且只允许字符串值。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
SCHEMA = json.loads(
    (REPO / "src/wmshare/_catalog/schema/domain.schema.json").read_text(encoding="utf-8")
)


@pytest.fixture(scope="module")
def vfs():
    import sys

    sys.path.insert(0, str(REPO / "tools"))
    import validate_field_spec as mod

    return mod


@pytest.fixture(scope="module")
def vunits():
    import sys

    sys.path.insert(0, str(REPO / "tools"))
    import validate_units as mod

    return mod


def test_field_units_satisfies_r2(vfs):
    field = {"name": "open", "type": "float", "cn": "开"}
    assert not vfs._has_unit(field, "open", {}, {})
    assert vfs._has_unit(field, "open", {}, {"open": "元"})


def test_units_conversion_token_still_satisfies_r2(vfs):
    field = {"name": "volume", "type": "float", "cn": "成交量"}
    assert vfs._has_unit(field, "volume", {"volume": "lot"}, {})
    assert not vfs._has_unit(field, "volume", {}, {})


def test_variant_underlying_resolves_fields(vfs):
    """kline.bars 的目录函数名带 [_adj] 变体后缀，剥离后才能取到字段。"""
    import wmshare

    cat = wmshare.load()
    und = vfs.UNDERLYING[("kline", "bars")]
    assert "[" in und
    fd = cat.function(und.split("[")[0])
    assert fd.get("units")
    fields = vfs._resolve_fields(cat, {"key": "kline.bars"}, und, fd)
    assert {f["name"] for f in fields} >= {"open", "close", "volume", "percent"}


def test_shape_ref_branch_still_resolves(vfs):
    """显式 shape 为空时回落到 inventory 生成物（shape_ref 分支不被回归）。"""
    import wmshare

    cat = wmshare.load()
    fields = vfs._resolve_fields(cat, {"key": "kline.bars"},
                                 "kline.query_bars[_adj]", {})
    assert {f["name"] for f in fields} >= {"open", "close", "volume", "percent"}


def test_validate_field_units_accepts_vocab_and_rejects_junk(vunits, tmp_path):
    root = tmp_path / "catalog"
    (root / "domains").mkdir(parents=True)
    good = {"functions": [
        {"name": "demo.ok", "cn": "ok", "layer": "L0",
         "field_units": {"open": "元", "volume": "股", "pct": "小数"}},
    ]}
    bad = {"functions": [
        {"name": "demo.bad", "cn": "bad", "layer": "L0",
         "field_units": {"open": "块钱"}},
    ]}
    (root / "domains" / "demo.yaml").write_text(
        yaml.safe_dump(good, allow_unicode=True), encoding="utf-8")
    assert vunits.validate_field_units(root) == []

    (root / "domains" / "demo.yaml").write_text(
        yaml.safe_dump(bad, allow_unicode=True), encoding="utf-8")
    errors = vunits.validate_field_units(root)
    assert errors and "块钱" in errors[0]


def _validate_fn(payload: dict):
    import jsonschema

    jsonschema.validate(payload, {"$ref": "#/$defs/function",
                                  "$defs": SCHEMA["$defs"]})


def test_schema_accepts_field_units_and_rejects_non_string():
    import jsonschema

    base = {"name": "demo.ok", "cn": "ok", "layer": "L0"}
    _validate_fn({**base, "field_units": {"open": "元"}})
    with pytest.raises(jsonschema.ValidationError):
        _validate_fn({**base, "field_units": {"open": 1}})
