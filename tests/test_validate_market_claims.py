"""声明-能力一致性校验工具的判据测试。

工具的价值全在**判据准**：误报多则被无视，漏报则形同不存在。本测试用合成
域 YAML 逐条锁定「该报」与「不该报」两类，防止后续调整正则时悄悄放松。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "validate_market_claims.py"


def _load():
    spec = importlib.util.spec_from_file_location("validate_market_claims", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write(tmp_path: Path, doc: dict) -> Path:
    d = tmp_path / "domains"
    d.mkdir(exist_ok=True)
    (d / "demo.yaml").write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    return d


def _fn(**kw):
    base = {"name": "demo.f", "cn": "演示", "layer": "L0"}
    base.update(kw)
    return base


# ---- 该报：声明含 hk/us 但描述写 A 股专属 ----

def test_flags_cn_only_desc_with_hkus_markets(tmp_path):
    mod = _load()
    d = _write(tmp_path, {
        "id": "demo", "cn": "演示", "markets": ["cn", "hk", "us"],
        "functions": [_fn(params=[{"name": "sym", "desc": "6 位裸码（A 股年报经营数据提取库）"}])],
    })
    res = mod.collect(d)
    assert res["errors"] >= 1
    assert any("A 股专属" in f["reason"] for f in res["findings"])


# ---- 该报：描述写港/美专属但 markets 不含该市场（被误拦）----

def test_flags_hk_claim_with_cn_only_markets(tmp_path):
    mod = _load()
    d = _write(tmp_path, {
        "id": "demo", "cn": "演示", "markets": ["cn"],
        "functions": [_fn(params=[{"name": "sym", "desc": "6 位裸码；港股 5 位需 market=hk 客户端"}])],
    })
    res = mod.collect(d)
    assert any("被误拦" in f["reason"] for f in res["findings"])


# ---- 该报：market 参数 desc 漏了声明市场且含返空表述 ----

def test_flags_market_param_missing_declared_market(tmp_path):
    mod = _load()
    d = _write(tmp_path, {
        "id": "demo", "cn": "演示", "markets": ["cn", "hk", "us"],
        "functions": [_fn(params=[{
            "name": "market", "desc": "缺省按 sym 推断（6 位=cn / 5 位=hk）；不支持的市场返空",
        }])],
    })
    res = mod.collect(d)
    assert any("market 参数" in f["reason"] for f in res["findings"])


# ---- 该报：market 参数 enum 缺声明市场（最硬证据）----

def test_flags_market_param_enum_missing(tmp_path):
    mod = _load()
    d = _write(tmp_path, {
        "id": "demo", "cn": "演示", "markets": ["cn", "hk", "us"],
        "functions": [_fn(params=[{"name": "market", "enum": ["cn", "hk"], "desc": "市场"}])],
    })
    res = mod.collect(d)
    assert any("枚举" in f["reason"] for f in res["findings"])


# ---- 该报：域 notes 自述仅 A 股但声明含 hk/us ----

def test_flags_availability_note_contradiction(tmp_path):
    mod = _load()
    d = _write(tmp_path, {
        "id": "demo", "cn": "演示", "markets": ["cn", "hk", "us"],
        "notes": ["可用性：中国内地宏观口径"],
        "functions": [],
    })
    res = mod.collect(d)
    assert any("中国内地" in f["reason"] for f in res["findings"])


# ---- 不该报：否定语境（在说明该市场没有）----

def test_no_false_positive_on_negative_context(tmp_path):
    mod = _load()
    d = _write(tmp_path, {
        "id": "demo", "cn": "演示", "markets": ["cn"],
        "functions": [_fn(boundary="港股没有「十大流通股东」同口径数据")],
    })
    assert mod.collect(d)["errors"] == 0


# ---- 不该报：逐市场口径并列写法 CN=…HK=…US=… ----

def test_no_false_positive_on_per_market_caliber(tmp_path):
    mod = _load()
    d = _write(tmp_path, {
        "id": "demo", "cn": "演示", "markets": ["cn", "hk", "us"],
        "functions": [_fn(boundary="CN=董监高（沪深披露）；HK=董事；US=SEC 申报口径")],
    })
    assert mod.collect(d)["errors"] == 0


# ---- 不该报：港股通是业务名（南北向资金流），不是港股标的 ----

def test_no_false_positive_on_hk_connect_business(tmp_path):
    mod = _load()
    d = _write(tmp_path, {
        "id": "demo", "cn": "演示", "markets": ["cn"],
        "functions": [_fn(boundary="2016-12-05 前深股通/港股通（深）未开通，对应列返回 nil 不补 0")],
    })
    assert mod.collect(d)["errors"] == 0


# ---- 不该报：多市场接口的 sym 写「6 位裸码」是形态说明，非市场约束 ----

def test_no_false_positive_on_bare_code_shape(tmp_path):
    mod = _load()
    d = _write(tmp_path, {
        "id": "demo", "cn": "演示", "markets": ["cn", "hk", "us"],
        "functions": [_fn(params=[{"name": "sym", "desc": "6 位裸码"}])],
    })
    assert mod.collect(d)["errors"] == 0


# ---- strict 模式退出码 ----

def test_strict_exit_code(tmp_path):
    mod = _load()
    d = _write(tmp_path, {
        "id": "demo", "cn": "演示", "markets": ["cn"],
        "functions": [_fn(params=[{"name": "sym", "desc": "6 位裸码；港股 5 位需 market=hk"}])],
    })
    assert mod.main(["--domains", str(d), "--strict"]) == 1
    assert mod.main(["--domains", str(d)]) == 0  # WARN 模式不拦


# ---- 真实仓文件：已修项不得回归 + 判据不得放松 ----

def test_real_repo_has_no_market_claim_gaps():
    """真实仓声明-能力一致性清零（2026-12-17 收尾）。

    已修（不得回归）：`buyback.snapshot` 港股误导描述、`market.macro` 中国内地口径
    声明三市场、`disc.notice` 声明含 us 但无美股公告库、`rptdom.*` 12 函数
    （现函数级 `[cn]`）、`notice` 三个 A 股专用工具面。
    """
    mod = _load()
    res = mod.collect(mod.DEFAULT_DOMAINS)
    found = {f.get("function") or f.get("domain") for f in res["findings"]}
    assert "buyback.snapshot" not in found, "buyback 港股误导描述回归"
    assert "market.macro" not in found, "macro 中国内地口径声明三市场回归"
    assert not any("notice." in (f.get("function") or "") for f in res["findings"]), \
        "disc.notice 声明含 us 的错配回归"
    assert not any("rptdom." in (f.get("function") or "") for f in res["findings"]), \
        "rptdom 函数级 [cn] 声明回归"
    assert res["errors"] == 0, f"声明-能力仍有错配：{res['findings']}"
