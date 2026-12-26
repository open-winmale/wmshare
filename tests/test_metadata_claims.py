"""元数据声明真实性门禁：样本区间 / 标签量级 / 指标公式码 / coverage_start。

把「人工抽查发现一笔修一笔」变成离线全量对拍：
  - fields.json 声明的 ranges 与 api_pack 实拍样本（含信封内行表）全量比对；
  - 计数名词标签 + 巨额量级交叉校验（防 label「笔数」配 1e10 量级）；
  - 盈利预测 high/low 不得标成价格；
  - metric_groups.caliber/note 引用的指标码必须存在于 metrics.json；
  - coverage_start 必须进入 fields.json 与公开文档。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
PACK = json.loads((REPO / "docs" / "fields.json").read_text(encoding="utf-8"))
SAMPLES = json.loads((REPO / "docs" / "api_pack_samples.json").read_text(encoding="utf-8"))
METRICS = json.loads((REPO / "src" / "wmshare" / "_catalog" / "generated" / "metrics.json").read_text(encoding="utf-8"))

ROW_KEYS = ("rows", "series", "points", "deals", "events", "items", "holdings")


def _range_maps() -> dict[str, dict[str, list[float]]]:
    """函数级 ranges 展平到叶子字段（嵌套 rows[].x / series[].x 不再丢失）。"""
    out: dict[str, dict[str, list[float]]] = {}

    def _walk(fields, rm: dict[str, list[float]]) -> None:
        for f in fields or []:
            if not isinstance(f, dict):
                continue
            rng = f.get("range")
            if isinstance(rng, list) and len(rng) == 2:
                name = str(f.get("name"))
                if name in rm and rm[name] != rng:
                    raise AssertionError(
                        f"同名叶子字段 ranges 冲突：{name}: {rm[name]} vs {rng}")
                rm[name] = rng
            _walk(f.get("fields") or [], rm)

    for dom in PACK.get("domains", []):
        for fn in dom.get("functions", []):
            rm: dict[str, list[float]] = {}
            _walk(fn.get("fields") or [], rm)
            if rm:
                out[fn["name"]] = rm
    return out


def _row_tables(result) -> list[tuple[str, list[dict]]]:
    """从 plain list 或信封/嵌套 MAP 中抽取行表（与运行时契约同路径）。"""
    out: list[tuple[str, list[dict]]] = []
    if isinstance(result, list):
        if result and all(isinstance(r, dict) for r in result):
            out.append(("$", result))
    elif isinstance(result, dict):
        for key in ROW_KEYS:
            v = result.get(key)
            if isinstance(v, list) and v and all(isinstance(r, dict) for r in v):
                out.append((key, v))
        data = result.get("data")
        if isinstance(data, list):
            if data and all(isinstance(r, dict) for r in data):
                out.append(("data", data))
        elif isinstance(data, dict):
            for key in ROW_KEYS:
                v = data.get(key)
                if isinstance(v, list) and v and all(isinstance(r, dict) for r in v):
                    out.append((f"data.{key}", v))
    return out


def test_sample_numeric_values_within_ranges_envelope_aware():
    """信封内行表也参与 ranges 对拍；当前零越界（覆盖数只增不减）。"""
    ranges = _range_maps()
    violations: list[str] = []
    checked = 0
    for sample in SAMPLES.get("samples") or []:
        key = sample.get("key")
        rmap = ranges.get(key)
        if not rmap:
            continue
        for path, rows in _row_tables(sample.get("result")):
            keys = set().union(*(set(r) for r in rows))
            hit = False
            for fname, (lo, hi) in rmap.items():
                if fname not in keys:
                    continue
                hit = True
                for row in rows:
                    val = row.get(fname)
                    if isinstance(val, (int, float)) and not isinstance(val, bool):
                        if not (lo <= val <= hi):
                            violations.append(f"{key}@{path}.{fname}={val} not in [{lo},{hi}]")
                            break
            if hit:
                checked += 1
    assert not violations, f"样本数值越过 ranges：{violations[:20]}"
    assert checked >= 90, f"样本区间对拍覆盖缩水：{checked} < 90"


def _walk_fields(fields, path):
    for f in fields or []:
        if not isinstance(f, dict):
            continue
        yield path, f
        yield from _walk_fields(f.get("fields") or [], path + "." + str(f.get("name")))
        items = f.get("items")
        if isinstance(items, dict):
            yield from _walk_fields(items.get("fields") or [],
                                    path + "." + str(f.get("name")) + "[]")


def test_count_noun_labels_with_huge_magnitudes_are_flagged():
    """标签含「笔数/家数/户数」且实拍样本 >1e8、又无 range/单位豁免 → 红。"""
    pack = json.loads((REPO / "docs" / "api_pack.json").read_text(encoding="utf-8"))
    samples = {s["key"]: s.get("result") for s in SAMPLES.get("samples") or []}
    count_re = re.compile(r"(笔数|家数|户数)")
    violations: list[str] = []
    for ns in pack.get("namespaces", []):
        for it in ns.get("interfaces", []) + ns.get("composites", []):
            key = it["key"]
            res = samples.get(key)
            if res is None:
                continue
            tables = _row_tables(res)
            if not tables:
                continue
            for _, f in _walk_fields((it.get("returns") or {}).get("fields"), key):
                cn = str(f.get("cn") or "")
                if not count_re.search(cn) or "单位" in cn:
                    continue
                fname = str(f.get("name") or "")
                if f.get("range"):
                    continue
                mx = None
                for _, rows in tables:
                    for r in rows:
                        v = r.get(fname)
                        if isinstance(v, (int, float)) and not isinstance(v, bool):
                            mx = v if mx is None else max(mx, v)
                if mx is not None and mx > 1e8:
                    violations.append(f"{key}.{fname} label={cn!r} max={mx}")
    assert not violations, ("计数名词标签出现巨额量级（疑似单位/语义错标，请补 range 或更正标签）："
                            + "; ".join(violations))


def test_forecast_high_low_labels_not_price():
    dom = yaml.safe_load((REPO / "src/wmshare/_catalog/domains/market.intl.yaml").read_text())
    fn = next(f for f in dom["functions"] if f["name"] == "intl.query_profit_forecast")
    shape = (fn.get("returns") or {}).get("shape") or {}
    fields = {f["name"]: f for f in ((shape.get("items") or {}).get("fields") or [])}
    for key in ("high", "low"):
        cn = str(fields[key].get("cn") or "")
        assert "价" not in cn, f"{key} 是纯利一致预期，不得标成价格：{cn}"
        assert "最高" in cn or "最低" in cn, cn


def test_caliber_metric_code_references_exist():
    doc = yaml.safe_load((REPO / "src/wmshare/_catalog/domains/fund.indicators.yaml").read_text())
    codes = {m["code"] for m in METRICS["metrics"]}
    tree_codes = set()
    registry = yaml.safe_load((REPO / "src/wmshare/_catalog/statements_fields.yaml").read_text()) or {}
    for row in registry.get("items") or []:
        if isinstance(row, dict) and row.get("tree_code"):
            tree_codes.add(str(row["tree_code"]))
    bare_metric_codes = {code.lstrip("$") for code in codes}
    # 财务/金融惯用缩写不是字段码；公式中的字段码必须能落到 metrics/tree_code。
    # 2026-12-26 增补：数据源机构名/序列 id（FRED 及其序列 DGS10、HKMA 及其曲线族
    # EFBN）与股票代码（AAPL 等）同属惯用缩写——它们出现在口径注记里是溯源信息，
    # 不是指标码（9f5f1efa 把 US RF 溯源写进 $RF/$WACC note 后此存量红暴露）。
    concept_tokens = {
        "TTM", "YOY", "QOQ", "PE", "PB", "PS", "PEG", "ROE", "ROA", "ROIC",
        "EPS", "DPS", "WACC", "CAPM", "FCFF", "FCFE", "DCF", "EV", "EBITDA",
        "CCC", "NP", "NPTS", "TR", "FCF", "ROI_N",
        "FRED", "DGS10", "HKMA", "EFBN", "AAPL",
    }
    missing: set[tuple[str, str]] = set()
    for group in doc.get("metric_groups") or []:
        texts = [str(group.get("caliber") or "")]
        texts += [str(n) for n in group.get("notes") or []]
        texts += [str(m.get("note") or "") for m in group.get("metrics") or []]
        for text in texts:
            for token in re.findall(r"\$[A-Za-z0-9_]+", text):
                if token not in codes:
                    missing.add((str(group.get("id")), token))
            for token in re.findall(r"(?<![A-Za-z0-9_$])[A-Z][A-Z0-9_]{2,}(?![A-Za-z0-9_])", text):
                if (token not in bare_metric_codes and token not in tree_codes
                        and token not in concept_tokens):
                    missing.add((str(group.get("id")), token))
    assert not missing, f"caliber/note 引用了不存在的指标/科目码：{sorted(missing)}"


def test_coverage_start_reaches_fields_json():
    fields_names = set()
    for dom in PACK.get("domains", []):
        for fn in dom.get("functions", []):
            if isinstance(fn.get("coverage_start"), dict):
                fields_names.add(fn["name"])
    yaml_names = set()
    for path in sorted((REPO / "src/wmshare/_catalog/domains").glob("*.yaml")):
        doc = yaml.safe_load(path.read_text()) or {}
        for fn in doc.get("functions") or []:
            if isinstance(fn.get("coverage_start"), dict):
                yaml_names.add(fn["name"])
    assert yaml_names <= fields_names, f"coverage_start 未进入 fields.json：{sorted(yaml_names - fields_names)}"
    for key in ("board.limit_pool_by_symbol", "equity.query_holdernum_history",
                "holdertrade.by_date", "option.contracts", "kline.query_bars"):
        assert key in yaml_names, f"{key} 缺 coverage_start"


def test_docs_have_no_stale_coverage_claims():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    quick = (REPO / "docs" / "QUICKSTART_EN.md").read_text(encoding="utf-8")
    assert "1991" not in readme and "1991" not in quick, "README/QUICKSTART 不得再声称深至 1991"
    api_md = (REPO / "docs" / "API.md").read_text(encoding="utf-8")
    if "覆盖起点见接口页" in readme:
        # 声明覆盖起点的承诺必须在 API.md 有真实渲染行
        section = api_md.split("#### `cli.kline.bars`", 1)[-1].split("####", 1)[0]
        assert "覆盖起点" in section, "README 指向 kline 接口页覆盖起点，但 API.md 未渲染该行"


def test_income_rating_mv_unit_consistent():
    doc = yaml.safe_load((REPO / "src/wmshare/_catalog/domains/disc.income.yaml").read_text())
    fn = next(f for f in doc["functions"] if f["name"] == "income.rating_rows")
    assert "亿元" not in str(fn.get("boundary") or ""), "mv 口径单位不得在 boundary 写亿元"
    assert doc.get("units", {}).get("mv", "").startswith("元")


NESTED_FIELD_MISMATCH_ALLOW = {
    ("statements.ops", "rows"),
    ("segments.collection", "rows"),
    # decomp items 的 reason 仅失败行（ok=false，K 线覆盖不足）携带，成功样本无此键
    ("dividend.decomp", "data.items"),
}


def test_display_units_and_nested_metadata_reach_fields_json():
    """field_units、对象嵌套字段与嵌套 ranges 必须进入机器合同，不能只渲染 API.md。"""
    by_fn = {fn["name"]: fn for dom in PACK.get("domains", [])
             for fn in dom.get("functions", [])}

    kline = by_fn["kline.query_bars"]
    assert kline.get("field_units", {}).get("open") == "元"
    kfields = {f["name"]: f for f in kline.get("fields") or []}
    assert kfields["open"].get("unit") == "元"
    assert kfields["volume"].get("unit") == "手→股"

    board = by_fn["board.highlow"]
    data = next(f for f in board.get("fields") or [] if f["name"] == "data")
    rows = next(f for f in data.get("fields") or [] if f["name"] == "rows")
    row_fields = {f["name"]: f for f in rows.get("fields") or []}
    assert row_fields["range_position"].get("range") == [0, 1]

    rating = by_fn["income.rating_rows"]
    rating_data = next(f for f in rating.get("fields") or [] if f["name"] == "data")
    rows = next(f for f in rating_data.get("fields") or [] if f["name"] == "rows")
    row_names = {f["name"] for f in rows.get("fields") or []}
    assert {"yield_ttm", "score"} <= row_names
    score = next(f for f in rows.get("fields") or [] if f["name"] == "score")
    assert {"total", "grade"} <= {f["name"] for f in score.get("fields") or []}

    valuation = by_fn["indices.valuation"]
    data = next(f for f in valuation.get("fields") or [] if f["name"] == "data")
    series = next(f for f in data.get("fields") or [] if f["name"] == "series")
    pe = next(f for f in series.get("fields") or [] if f["name"] == "pe")
    assert pe.get("range") == [-10000, 10000]


FIELD_SPEC_ALLOW_BASELINE = 50
EXAMPLES_ALLOW_BASELINE = 49


def test_debt_allowlists_only_shrink():
    """字段契约/示例债务豁免必须精确登记且只降不增（防 --write-allowlist 静默膨胀）。"""
    field_spec = json.loads((REPO / "tools/field_spec_allowlist.json").read_text())
    examples = json.loads((REPO / "tools/examples_allowlist.json").read_text())
    assert len(field_spec) <= FIELD_SPEC_ALLOW_BASELINE, \
        f"field_spec allowlist 膨胀：{len(field_spec)} > {FIELD_SPEC_ALLOW_BASELINE}"
    assert len(examples) <= EXAMPLES_ALLOW_BASELINE, \
        f"examples allowlist 膨胀：{len(examples)} > {EXAMPLES_ALLOW_BASELINE}"


def test_nested_declared_row_fields_match_samples():
    """信封/嵌套行表声明的子字段必须与实拍样本行键集一致（存量 2 项登记豁免）。"""
    pack = json.loads((REPO / "docs" / "api_pack.json").read_text(encoding="utf-8"))
    samples = {s["key"]: s.get("result") for s in SAMPLES.get("samples") or []}
    row_keys = ROW_KEYS + ("data",)

    def _tables(res):
        out = {}
        if isinstance(res, list) and res and all(isinstance(r, dict) for r in res):
            out["$"] = res
        if isinstance(res, dict):
            for k in ROW_KEYS:
                v = res.get(k)
                if isinstance(v, list) and v and all(isinstance(r, dict) for r in v):
                    out[k] = v
            d = res.get("data")
            if isinstance(d, list) and d and all(isinstance(r, dict) for r in d):
                out["data"] = d
            if isinstance(d, dict):
                for k in ROW_KEYS:
                    v = d.get(k)
                    if isinstance(v, list) and v and all(isinstance(r, dict) for r in v):
                        out[f"data.{k}"] = v
        return out

    def _declared(fields, prefix=""):
        out = {}
        for f in fields or []:
            if not isinstance(f, dict):
                continue
            name = f.get("name")
            items = f.get("items")
            sub = f.get("fields") or (items.get("fields") if isinstance(items, dict) else None)
            if sub and name in row_keys:
                out[f"{prefix}.{name}" if prefix else str(name)] = {
                    x["name"] for x in sub if isinstance(x, dict) and x.get("name")}
            if sub:
                out.update(_declared(sub, f"{prefix}.{name}" if prefix else str(name)))
        return out

    mismatches = set()
    for ns in pack.get("namespaces", []):
        for it in ns.get("interfaces", []) + ns.get("composites", []):
            key = it["key"]
            res = samples.get(key)
            if res is None:
                continue
            tables = _tables(res)
            for path, declared in _declared((it.get("returns") or {}).get("fields")).items():
                rows = tables.get(path) or (tables.get("$") if path == "data" else None)
                if not rows:
                    continue
                runtime = set().union(*(set(r) for r in rows))
                if declared != runtime:
                    mismatches.add((key, path))
    unexpected = mismatches - NESTED_FIELD_MISMATCH_ALLOW
    assert not unexpected, f"嵌套行字段声明与样本不一致：{sorted(unexpected)}"


def test_envelope_object_declared_fields_match_samples():
    """object 形样本顶层信封声明对账（2026-12-18 清欠批补的洞）。

    此前嵌套对账只查行表、平面对账只查 list 结果、E4 被全 optional 声明放行，
    「object 形样本顶层键集 ≠ 声明」这一类零覆盖（审计批 38 面）。语义：
    - 声明必填（非 optional）⊆ 样本键——成功路径承诺的键必须出现；
    - 样本键 ⊆ 声明全集——运行时不得偷带未声明键；
    - 空壳样本（{} 或非 dict）无断言信号，跳过（如 cbond.holders 上游未回补）。
    条件键（失败分支/冷缓存等）声明为 optional 即合法——严格集合相等会误报。
    """
    mismatches = []
    pack = json.loads((REPO / "docs" / "api_pack.json").read_text(encoding="utf-8"))
    samples = {sv["key"]: sv.get("result")
               for sv in SAMPLES.get("samples") or []}
    for ns in pack.get("namespaces", []):
        for it in ns.get("interfaces", []) + ns.get("composites", []):
            key = it["key"]
            res = samples.get(key)
            fields = (it.get("returns") or {}).get("fields") or []
            if not isinstance(res, dict) or not fields:
                continue
            declared_all = {f["name"] for f in fields
                            if isinstance(f, dict) and f.get("name")}
            declared_req = {f["name"] for f in fields
                            if isinstance(f, dict) and f.get("name")
                            and not f.get("optional")}
            actual = set(res.keys())
            if not actual:  # 空壳样本：无数据即无信号
                continue
            miss = declared_req - actual
            extra = actual - declared_all
            if miss or extra:
                mismatches.append((key, sorted(miss), sorted(extra)))
    assert not mismatches, (
        "顶层信封声明与样本不一致（必填缺 | 样本多出）："
        + "; ".join(f"{k} 缺{m} 多{e}" for k, m, e in mismatches))
