"""数据目录装载与查询。

目录随包分发（wheel 内置，离线可用；运行时不依赖任何外部仓库，
唯一外部依赖是 OpenAPI 凭证 appid/client_secret）：
  _catalog/domains/*.yaml     域目录（合同见 _catalog/schema/domain.schema.json）
  _catalog/generated/*.json   机器清单（inventory=函数合同, metrics=$CODE 指标）

本模块只读目录，不做网络请求。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import yaml

from wmshare.errors import CatalogError
from wmshare.symbols import normalize_symbol, us_class_alias
from wmshare.units import _metric_meta_valid, validate_meta


def _catalog_market(market: str) -> str:
    """目录查询的市场校验（与 _symbols_market 同错型：CatalogError）。"""
    mk = str(market or "").strip().lower()
    if mk not in SUPPORTED_SYMBOL_MARKETS:
        raise CatalogError(
            f"未知市场 {market!r}；支持：{list(SUPPORTED_SYMBOL_MARKETS)}",
            code="market")
    return mk

_PACKAGE_CATALOG = Path(__file__).resolve().parent / "_catalog"
SUPPORTED_SCHEMA_VERSION = 2

#: 内部目录命名空间：函数名留在随包目录里，但以底层名字出现在目录检索
#: （``search``）、属性直达（``cli.<ns>.*``）、IDE 补全（``dir(cli)``）、
#: 文档与 llms 生成物时按内部实现处理。底层仍可 ``cli.call("<ns>.xxx", ...)``
#: 调用（内部依赖与调试需要）。新增内部命名空间须同步此处与
#: ``tests/test_internal_ns_visibility.py`` 门禁。
#:
#: 2026-12-09 起 ``rptdom`` 移出本集合（用户决策「rptdom 对外暴露」）：
#: 提取域宽表/附注/经营域成为公开目录面（``cli.rptdom.*`` 属性直达、
#: cat.search 可见、文档收录）；与 ``cli.statements``（认证三表宽表）的
#: 口径区分由 fund.statements.yaml 各条目 boundary/when_to_use 双向互指
#: 与 docs/STATEMENTS_GOVERNANCE.md 承担。本集合保留为空，供未来内部域复用。
INTERNAL_CATALOG_NS: frozenset = frozenset()


def is_internal_name(name: str) -> bool:
    """目录函数名是否属于内部命名空间（按 ``ns.func`` 的点前缀判定）。"""
    return name.partition(".")[0] in INTERNAL_CATALOG_NS


def tokenize_for_search(query: str) -> tuple[list[str], list[str]]:
    """检索分词：返回 ``(words, frags)``。

    words = 空白切分的原词（走 rank 0-5 精确语义，决定 coverage）；frags =
    词内 CJK 连续段切出的匹配单元——段长 2 直接用、段长 ≥3 切相邻二字
    （bigram），非 CJK 字符打断且单字段丢弃。「北向资金净买入」→
    ``words=["北向资金净买入"]``、``frags=["北向","向资","资金","金净","净买","买入"]``；
    「沪深300成分股」→ ``words=["沪深300成分股"]``、``frags=["沪深","成分","分股"]``。

    整句/复合词查询靠 frags 兜召回（IDF 加权排序，只进排序不占 coverage，
    见 ``Catalog.search`` 与 ``Catalog._match_terms``）。目录检索与 MCP
    ``search_routes`` 共用本函数，两处切词语义不漂移。
    """
    words: list[str] = []
    frags: list[str] = []
    seen: set[str] = set()
    for tok in str(query).strip().lower().split():
        if not tok:
            continue
        words.append(tok)
        segs: list[str] = []
        run = ""
        for ch in tok:
            if "\u4e00" <= ch <= "\u9fff":
                run += ch
            elif run:
                segs.append(run)
                run = ""
        if run:
            segs.append(run)
        for seg in segs:
            if len(seg) == 2:
                cand = [seg]
            elif len(seg) > 2:
                cand = [seg[i:i + 2] for i in range(len(seg) - 1)]
            else:
                cand = []
            for f in cand:
                if f not in seen:
                    seen.add(f)
                    frags.append(f)
    return words, frags


def _cjk_units_from_text(text: str) -> set[str]:
    """语料文本里的 CJK 匹配单元集（df 统计用，语义同 tokenize 的 frags）。"""
    out: set[str] = set()
    run: list[str] = []

    def _flush() -> None:
        if run:
            seg = "".join(run)
            if len(seg) == 2:
                out.add(seg)
            elif len(seg) > 2:
                out.update(seg[i:i + 2] for i in range(len(seg) - 1))
            run.clear()

    for ch in str(text or ""):
        if "\u4e00" <= ch <= "\u9fff":
            run.append(ch)
        else:
            _flush()
    _flush()
    return out


#: 随包分发的全市场代码目录（companies.<market>.json，来自上游同步冻结）
SYMBOLS_DIR = "symbols"
SUPPORTED_SYMBOL_MARKETS = ("cn", "hk", "us")

#: 美股类别股写法（us_class_alias）与代码归一统一由 wmshare.symbols 提供，
#: 此处保留导入名供既有调用方（catalog 历史公开面）继续引用。
__all__ = ["Catalog", "load", "us_class_alias"]


def _check_schema(doc: dict, filename: str) -> None:
    version = doc.get("schema_version")
    if version != SUPPORTED_SCHEMA_VERSION:
        raise CatalogError(
            f"{filename}: schema_version={version} 与当前 SDK 支持的 "
            f"{SUPPORTED_SCHEMA_VERSION} 不兼容；请升级 wmshare 或重新安装",
            code="schema")


ALLOW_CUSTOM_CATALOG_ENV = "WMSHARE_ALLOW_CUSTOM_CATALOG"


def catalog_dir() -> Path:
    """定位随包分发的目录；自定义目录需显式开启双开关（见 SECURITY.md）。

    域 YAML 里的 ``normalize_with`` / ``xs.require`` 会被拼进服务端 XS 脚本，
    所以「换一个目录」不是加载配置，而是**替换待执行脚本**。默认拒绝，避免
    LLM 或环境变量被诱导指向任意目录造成 XS 注入。
    """
    env = os.environ.get("WMSHARE_CATALOG_DIR")
    if env:
        if os.environ.get(ALLOW_CUSTOM_CATALOG_ENV, "").strip().lower() \
                not in {"1", "true", "yes", "on"}:
            raise CatalogError(
                f"WMSHARE_CATALOG_DIR 需配合 {ALLOW_CUSTOM_CATALOG_ENV}=1 显式开启；"
                "自定义目录会改变服务端 XS 脚本内容，默认拒绝以防注入",
                code="catalog_dir")
        p = Path(env).expanduser().resolve()
        if not (p / "domains").is_dir():
            raise FileNotFoundError(f"WMSHARE_CATALOG_DIR={env} 下没有 domains/")
        for name in ("inventory.json", "metrics.json"):
            if not (p / "generated" / name).is_file():
                raise FileNotFoundError(
                    f"WMSHARE_CATALOG_DIR={env} 缺少 generated/{name}；"
                    "自定义目录必须包含与 domains 匹配的冻结目录")
        return p
    if (_PACKAGE_CATALOG / "domains").is_dir():
        return _PACKAGE_CATALOG
    raise FileNotFoundError(
        "包内 _catalog/ 缺失（安装损坏？）；或设置 WMSHARE_CATALOG_DIR 指向有效目录"
        f"并同时设置 {ALLOW_CUSTOM_CATALOG_ENV}=1")


class Catalog:
    def __init__(self, root: Path):
        self.root = root
        self.domains: dict[str, dict] = {}
        self._functions: dict[str, dict] = {}      # qualified name -> merged entry
        self._fn_domain: dict[str, dict] = {}      # qualified name -> domain doc
        self._tax_index: dict[str, dict] | None = None   # R6: taxonomy sidecar（惰性）
        self._units_meta: dict[str, dict] | None = None  # R6: units.yaml 台账（惰性）
        self._catalog_dir = root
        self.inventory: dict = json.loads(
            (root / "generated" / "inventory.json").read_text(encoding="utf-8"))
        self.metrics: dict = json.loads(
            (root / "generated" / "metrics.json").read_text(encoding="utf-8"))
        _check_schema(self.inventory, "generated/inventory.json")
        _check_schema(self.metrics, "generated/metrics.json")
        self._inv_functions = {f["name"]: f for f in self.inventory["functions"]}
        self._metric_by_code = {m["code"]: m for m in self.metrics["metrics"]}
        self._load_domains()

    # ---- 装载 ----
    def _load_domains(self) -> None:
        docs = []
        self._yaml_functions: dict[str, dict] = {}
        for path in sorted((self.root / "domains").glob("*.yaml")):
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
            self.domains[doc["id"]] = doc
            docs.append(doc)
            for fn in doc.get("functions") or []:
                self._yaml_functions[fn["name"]] = fn
        # 两阶段：先收集全部 YAML 函数，再合并；这样 normalize_with 可以
        # 读取到同域内尚未合并的格式化函数 shape。
        self._metric_meta: dict[str, dict] = {}
        for doc in docs:
            for g in doc.get("metric_groups") or []:
                for m in g.get("metrics") or []:
                    # note 也要收：精选组常用 note 记录「平台固定假设」「负值成因」等
                    # 消费侧必须知道的警示，此前被静默丢弃，cat.metric_meta() 看不到。
                    if m.get("unit") or m.get("range") or m.get("note"):
                        meta = {"unit": m.get("unit"), "range": m.get("range"),
                                "group": g["id"], "cn": m.get("cn", ""),
                                "note": m.get("note")}
                        _metric_meta_valid(meta, m["code"])
                        self._metric_meta[m["code"]] = meta
        for doc in docs:
            for fn in doc.get("functions") or []:
                meta = {"units": fn.get("units"), "ranges": fn.get("ranges"),
                        "checks": fn.get("checks")}
                if any(meta.values()):
                    validate_meta(meta, fn["name"])
                merged = self._merge_with_inventory(fn, doc["id"])
                self._functions[fn["name"]] = merged
                self._fn_domain[fn["name"]] = doc

    def _normalizer_shape(self, name: str | None) -> dict | None:
        if not name:
            return None
        yaml_fn = self._yaml_functions.get(name) or {}
        ret = yaml_fn.get("returns") or {}
        if isinstance(ret.get("shape"), dict):
            return ret["shape"]
        inv = self._inv_functions.get(name) or {}
        return inv.get("returns_shape")

    def _merge_with_inventory(self, fn: dict, domain_id: str) -> dict:
        """精修条目 + inventory 原始合同（示例/returns_shape/min_args）合并视图。

        returns_shape 优先级：YAML returns.shape → normalize_with 目标函数的 shape
        → 当前函数 inventory shape。这样规范化后的公告/分红行在目录里也是扁平字段。
        """
        inv = self._inv_functions.get(fn["name"], {})
        ret = fn.get("returns") or {}
        shape = ret.get("shape") if isinstance(ret.get("shape"), dict) else None
        if shape is None:
            shape = self._normalizer_shape(fn.get("normalize_with"))
        return {
            **fn,
            "domain": domain_id,
            "markets": fn.get("markets") or self.domains[domain_id].get("markets"),
            "inventory_example": inv.get("example", ""),
            "returns_shape": shape or inv.get("returns_shape"),
            "min_args": inv.get("min_args"),
            # R6（2026-12-26）：inventory 真源带上游脚本签名 params（含 type），
            # 此前合并视图不投影 → cat.function 对 159/391 函数看不到形参合同。
            # YAML 全量条目自身的 params（若声明）优先，L1 紧凑条目回落 inventory。
            "params": fn.get("params") or inv.get("params"),
            "sources": inv.get("sources", []),
        }

    def domain(self, domain_id: str) -> dict:
        try:
            return self.domains[domain_id]
        except KeyError:
            raise CatalogError(
                f"未知域 {domain_id!r}；已有：{sorted(self.domains)}", code="domain") from None

    def function(self, name: str) -> dict:
        try:
            return self._functions[name]
        except KeyError:
            hint = None
            if str(name).count(".") == 1:
                # 目录查无此名时认一次门面名：kline.bars → 权威底层
                # kline.query_bars 的合同（AI 实测最高频踩坑：两套名字双轨）。
                # 组合面无目录合同，给属性访问处方。
                try:
                    from wmshare.api import (  # noqa: PLC0415 方法内惰性导入防循环
                        COMPOSITE_METHODS,
                        FRIENDLY_INDEX,
                        friendly_underlying,
                    )
                except Exception:
                    COMPOSITE_METHODS = FRIENDLY_INDEX = None  # type: ignore[assignment]
                    friendly_underlying = None  # type: ignore[assignment]
                if friendly_underlying is not None and FRIENDLY_INDEX is not None:
                    ns, _, method = str(name).partition(".")
                    try:
                        u = friendly_underlying(ns, method)
                    except Exception:
                        u = None
                    if u and u in self._functions:
                        out = dict(self._functions[u])
                        out["resolved_from"] = name
                        return out
                    is_composite = bool(COMPOSITE_METHODS
                                        and method in COMPOSITE_METHODS.get(ns, set()))
                    is_friendly = any(len(e) > 2 and e[1] == ns and e[2] == method
                                      for e in FRIENDLY_INDEX)
                    if is_composite or is_friendly:
                        hint = (f"{name} 是友好门面方法，不是目录函数——"
                                f"请用 cli.{ns}.{method}(...) 属性访问；"
                                f"参数合同可内省该门面方法（inspect.signature / help）")
            raise CatalogError(
                hint or f"未知函数 {name!r}；目录共 {len(self._functions)} 条",
                code="function") from None

    def guard_manifest(self) -> dict[str, dict]:
        """全部带单位/量级/不变量声明的函数（SDK 侧机器可读出口）。

        inventory.json 是上游脚本抽取的 SoT，其 functions 只带示例/签名/返回形状，
        不含域 YAML 的 ``units`` / ``ranges`` / ``checks``；这些声明此前只在
        :meth:`function` 的合并视图里逐条可见。本方法一次给出全量**非空**声明，
        供 openapi / llms 生成器、MCP 与单位审计工具共用，避免各自重复遍历 domains。
        返回按键排序的普通 dict，可直接 JSON 序列化。
        """
        out: dict[str, dict] = {}
        for name, fn in self._functions.items():
            guards = {k: fn[k] for k in ("units", "ranges", "checks") if fn.get(k)}
            if guards:
                out[name] = guards
        return dict(sorted(out.items()))

    def _taxonomy_index(self) -> dict[str, dict]:
        """metric_taxonomy.json sidecar → {code: {scope/topic/period/…}}（惰性，进程内缓存）。

        R6（2026-12-26）：sidecar 随 wheel 分发、全量 3056 码，此前只有
        indicator_adapter 消费；cat.metric() 现合并其元数据，让 AI/调用方
        不必翻文件就知道每个码的 scope/期段/单位类别。
        """
        if self._tax_index is None:
            path = self._catalog_dir / "generated" / "metric_taxonomy.json"
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
                self._tax_index = {m["code"]: m for m in doc.get("metrics") or []}
            except Exception:  # noqa: BLE001 - sidecar 缺失/损坏降级为无元数据
                self._tax_index = {}
        return self._tax_index

    def _units_ledger_meta(self) -> dict[str, dict]:
        """units.yaml overrides 台账 → {code: {native_unit/base_unit/note}}（惰性）。

        与 units.py 的换算消费不同源重复读取：这里只要**声明**字段供
        cat.metric() 回显（换算仍走 units.ledger_convert 单一实现）。
        """
        if self._units_meta is None:
            path = self._catalog_dir / "units.yaml"
            out: dict[str, dict] = {}
            try:
                doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                for code, spec in (doc.get("overrides") or {}).items():
                    spec = spec or {}
                    keep = {k: spec[k] for k in ("native_unit", "base_unit", "note")
                            if spec.get(k)}
                    if keep:
                        out[str(code)] = keep
            except Exception:  # noqa: BLE001 - 台账异常降级为无声明
                out = {}
            self._units_meta = out
        return self._units_meta

    @staticmethod
    def _anchor_of(tax: dict) -> str | None:
        """taxonomy period → 机器可读锚点语义（R6c）。

        财报腿（latest_report/ttm/quarterly/annual/multi_year）=值随最近报告期变；
        snapshot（行情腿）=值随交易日变；daily/weekly/monthly（宏观序列）=采样日。
        判不出的诚实省略，不硬造。
        """
        period = str(tax.get("period") or "")
        if period == "snapshot":
            return "trade_date"
        if period in {"latest_report", "ttm", "quarterly", "annual", "multi_year"}:
            return "report_period"
        if period in {"daily", "weekly", "monthly"}:
            return "sampling_date"
        return None

    def metric(self, code: str) -> dict | None:
        """按代码取指标（O(1) 索引，不逐项扫描）。

        合并四源：metrics.json 基础（code/cn/markets）+ 精选组 meta
        （unit/range/note，R6 前唯一来源）+ taxonomy sidecar
        （scope/topic/period/unit_kind/status/anchor）+ units.yaml 台账
        （native_unit/base_unit/note）。
        """
        base = self._metric_by_code.get(code)
        meta = self._metric_meta.get(code)
        if meta and base:
            out = {**base, **meta, "cn": base.get("cn") or meta["cn"]}
        else:
            out = dict(meta or base or {})
        tax = self._taxonomy_index().get(code)
        if tax:
            for k in ("scope", "topic", "period", "window", "unit_kind", "status"):
                if tax.get(k) is not None:
                    out[k] = tax[k]
            anchor = self._anchor_of(tax)
            if anchor:
                out["anchor"] = anchor
        led = self._units_ledger_meta().get(code)
        if led:
            out.update(led)
        return out or None

    def metric_meta(self, code: str) -> dict | None:
        """精选指标的单位/范围声明（unit/range/group），非精选代码返回 None。"""
        return self._metric_meta.get(code)

    def metrics_in_group(self, group_id: str) -> list[dict]:
        """某指标组的全部指标（code/cn），如 metrics_in_group("valuation")。"""
        for d in self.domains.values():
            for g in d.get("metric_groups") or []:
                if g["id"] == group_id:
                    return list(g.get("metrics") or [])
        raise CatalogError(f"未知指标组 {group_id!r}", code="group")

    def metric_groups(self) -> list[dict]:
        """全部指标组摘要（id/cn/domain/count）。"""
        out = []
        for d in self.domains.values():
            for g in d.get("metric_groups") or []:
                out.append({"id": g["id"], "cn": g["cn"], "domain": d["id"],
                            "count": len(g.get("metrics") or [])})
        return out

    def _statement_fields(self) -> list[dict]:
        """财报科目注册表条目（懒加载 ``statements_fields.yaml``；缺失返回空）。

        只给 ``search()`` 的字段段用——注册表 528 条，切词索引开销可忽略，
        但只在真检索时读一次（不在 Catalog 构造期增加 IO）。
        """
        cached = getattr(self, "_stmt_fields_cache", None)
        if cached is not None:
            return cached
        rows: list[dict] = []
        path = Path(self.root) / "statements_fields.yaml"
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            rows = [r for r in (doc.get("items") or [])
                    if r.get("status", "active") == "active"]
        except Exception:
            rows = []
        self._stmt_fields_cache: list[dict] = rows
        return rows

    def search(self, query: str, *, kind: str = "all", limit: int = 20) -> list[dict]:
        """按关键字搜索函数 / friendly 门面 / 财报科目 / 指标码。

        函数检索语料 = name + cn + when_to_use 各条 + boundary（目录 yaml 已随
        包急切加载进内存，接入零新管道）。分词由 ``tokenize_for_search`` 承担：
        words（空白切分原词）走精确分级 0 精确名 > 1 名前缀 > 2 cn 前缀 >
        3 name/cn 包含 > 4 when_to_use 词命中 > 5 boundary 词命中并决定
        coverage；frags（CJK bigram）只兜整句/复合词的召回——以 IDF 加权进
        排序键 ``(-coverage, score, -frag_score, name)``，**不占 coverage**：
        泛 bigram（如「资金」「买入」）挤不掉词级精确命中，零词命中行之间按
        frag 稀有度分胜负（2026-12-25 原型实测：frag 占 coverage 16/18 且噪声
        不可控、纯 score 3/18、IDF 17/18）。

        ``kind="api"``（或 all）时附 friendly 门面段（FRIENDLY_INDEX ∪
        COMPOSITE_METHODS 共 309 条，语料 = target + cn + DOC_SPEC
        when_to_use/boundary）——组合接口此前对目录检索全盲，只能靠 MCP
        api 索引；本段让裸 SDK 的「目录先行」也能路由到
        ``statements.income`` 等组合面。门面行**不写** ``self._functions``：
        functions 计数 / contract / guard_manifest 不受影响。
        内部命名空间（``INTERNAL_CATALOG_NS``）不参与检索。
        零命中时用 ``search_suggest(query)`` 取换词建议。
        """
        words, frags = tokenize_for_search(query)
        if not words:
            return []
        frag_idf = self._frag_idf()
        fn_rows: list[tuple[tuple, dict]] = []
        api_rows: list[tuple[tuple, dict]] = []
        field_rows: list[tuple[tuple, dict]] = []
        metric_rows: list[tuple[tuple, dict]] = []
        if kind in ("all", "function"):
            for name, fn in self._functions.items():
                if is_internal_name(name) or fn.get("internal"):
                    continue
                hit = self._match_terms(name, fn, words, frags, frag_idf)
                if hit is None:
                    continue
                coverage, score, matched, terms_hit, frag_score, frag_hits = hit
                row = {
                    "kind": "function", "name": name,
                    "cn": fn.get("cn", ""), "domain": fn["domain"],
                    "matched": matched, "terms_hit": terms_hit,
                }
                if frag_hits:
                    row["frag_hits"] = frag_hits
                fn_rows.append(((-coverage, score, -frag_score, name), row))
        if kind in ("all", "api"):
            # 门面段（FRIENDLY_INDEX ∪ COMPOSITE_METHODS）：组合接口此前对
            # 目录检索全盲，只能靠 MCP api 索引；本段让裸 SDK 的「目录先行」
            # 也能路由到 statements.income / cbond.daily 等组合面。
            api_rows = self._match_api_rows(words, frags, frag_idf)
        if kind in ("all", "field", "metric") and kind != "metric":
            # 4.31.0 字段段：「不知道英文科目名」的发现性根治——中文名/键名
            # 命中返回 statement_field 行，并用 hint 指到离线字典面。
            for row in self._statement_fields():
                cn_l = str(row.get("cn") or "").lower()
                comp = row.get("composite")
                comps = [comp] if isinstance(comp, str) else (comp or [])
                id_l = str(row.get("id") or "").lower()
                comps_l = [str(c).lower() for c in comps]
                hits = [t for t in words
                        if t in cn_l or t in id_l or any(t in c for c in comps_l)]
                if not hits and frags:
                    # 整句/复合词 frags 兜召回（与函数段同语义）
                    hits = [f for f in frags
                            if f in cn_l or f in id_l or any(f in c for c in comps_l)]
                if not hits:
                    continue
                # rank：中文前缀 0 < 中文包含 1 < composite 命中 2 < id 命中 3
                if any(cn_l.startswith(t) for t in hits):
                    rank = 0
                elif hits and all(t in cn_l or t in id_l or any(t in c for c in comps_l)
                                  for t in hits):
                    rank = 1 if any(t in cn_l for t in hits) else 2
                else:
                    rank = 3
                fscore = round(sum(frag_idf.get(t, 1.0) for t in hits), 4)
                field_rows.append(((-len(hits), rank, -fscore, str(row.get("cn") or "")), {
                    "kind": "statement_field",
                    "name": comps[0] if comps else id_l,
                    "key": comps[0] if comps else id_l,
                    "cn": row.get("cn", ""),
                    "id": row.get("id", ""),
                    "statement": row.get("statement", ""),
                    "unit_kind": row.get("unit_kind"),
                    "terms_hit": hits,
                    "hint": "cli.statements.fields(keyword=...) 查全表；"
                            "行键即 cli.statements.balance/income/... 的 k 值",
                }))
        if kind in ("all", "metric"):
            for m in self.metrics["metrics"]:
                code_l = m["code"].lower()
                cn_l = (m.get("cn", "") or "").lower()
                hit_tokens = [t for t in words if t in code_l or t in cn_l]
                if not hit_tokens and frags:
                    hit_tokens = [f for f in frags if f in code_l or f in cn_l]
                if not hit_tokens:
                    continue
                matched = "code" if any(t in code_l for t in hit_tokens) else "cn"
                # code 直击视为 rank 0（最精确），cn 命中 rank 2
                score = 0 if matched == "code" else 2
                fscore = round(sum(frag_idf.get(t, 1.0) for t in hit_tokens), 4)
                metric_rows.append(((-len(hit_tokens), score, -fscore, m["code"]), {
                    "kind": "metric", "name": m["code"], "code": m["code"],
                    "cn": m.get("cn", ""), "matched": matched,
                    "terms_hit": hit_tokens,
                }))
        for lst in (fn_rows, api_rows, field_rows, metric_rows):
            lst.sort(key=lambda t: t[0])
        # 构图（跨段键不可比，按段配额合成）：函数段独占前半窗（词级精确命中
        # 的头部位置不动摇），门面/科目/指标三段按同键竞逐余窗——此前「尾部
        # 追加」会被函数段泛 frag 行挤满 limit 窗口，双低→cbond.daily、
        # 社融→$TSF_* 永远不可见（2026-12-25 实测）。
        if kind == "function":
            return [r for _, r in fn_rows[:limit]]
        # 函数段窗口 = limit-3（不足时自然让位），余窗给门面/科目/指标三段
        # 轮询（api→field→metric 各保底一名次）：三段排序键不可比（科目 rank
        # 与指标 score 语义不同），轮询保证每段命中都可见——「社融最新值」的
        # $TSF_* 不再被科目段的泛「最新」快照行挤掉（2026-12-25 实测）
        head_n = max(1, limit - 3) if fn_rows else 0
        head = [r for _, r in fn_rows[:head_n]]
        pools = [[r for _, r in api_rows],
                 [r for _, r in field_rows],
                 [r for _, r in metric_rows]]
        tail: list[dict] = []
        budget = max(0, limit - len(head))
        idx = 0
        while len(tail) < budget and any(pools):
            pool = pools[idx % 3]
            if pool:
                tail.append(pool.pop(0))
            idx += 1
        return head + tail

    def _match_terms(self, name: str, fn: dict, words: list[str],
                     frags: list[str],
                     frag_idf: dict[str, float]) -> tuple | None:
        """多词逐词对单函数取最优 rank；全部词与 frag 零命中返回 None。

        words 走 rank 0-5 并决定 coverage；frags 只进 ``frag_score``（IDF
        加权）参与排序键第 3 位（-coverage, score, -frag_score, name），
        不占 coverage。返回 ``(coverage, score, matched, terms_hit,
        frag_score, frag_hits)``。
        """
        name_l = name.lower()
        cn_l = (fn.get("cn", "") or "").lower()
        wtu_l = [str(w).lower() for w in (fn.get("when_to_use") or [])]
        bnd_l = str(fn.get("boundary") or "").lower()
        hits: list[tuple[int, str, str]] = []
        for t in words:
            if name_l == t:
                hits.append((0, "name", t))
            elif name_l.startswith(t):
                hits.append((1, "name", t))
            elif cn_l.startswith(t):
                hits.append((2, "cn", t))
            elif t in name_l or t in cn_l:
                hits.append((3, "name" if t in name_l else "cn", t))
            elif any(t in w for w in wtu_l):
                hits.append((4, "scenario", t))
            elif t in bnd_l:
                hits.append((5, "boundary", t))
        frag_score = 0.0
        frag_hits: list[str] = []
        for f in frags:
            if f in cn_l or any(f in w for w in wtu_l) or f in bnd_l:
                frag_hits.append(f)
                frag_score += frag_idf.get(f, 1.0)
        frag_score = round(frag_score, 4)
        if not hits:
            if not frag_hits:
                return None
            return 0, 0.0, "cnfrag", frag_hits, frag_score, frag_hits
        coverage = len(hits)
        score = sum(r for r, _, _ in hits)
        _, best_type, _t = min(hits, key=lambda x: x[0])
        return coverage, score, best_type, [t for _, _, t in hits], frag_score, frag_hits

    def _api_search_rows(self) -> list[dict]:
        """friendly 门面检索行（FRIENDLY_INDEX ∪ COMPOSITE_METHODS；懒构建缓存）。

        语料 = target + cn（FRIENDLY_INDEX 第 4 列；组合面取 DOC_SPEC
        when_to_use 首条）+ DOC_SPEC when_to_use/boundary。只服务
        ``search(kind="api")``，不触碰 ``self._functions``。
        """
        cached = getattr(self, "_api_rows_cache", None)
        if cached is not None:
            return cached
        self._api_rows_cache: list[dict] = []
        rows: list[dict] = []
        try:
            from wmshare.api import (  # noqa: PLC0415 方法内惰性导入防循环
                COMPOSITE_METHODS,
                DOC_SPEC,
                FRIENDLY_GROUPS,
                FRIENDLY_INDEX,
            )
        except Exception:
            self._api_rows_cache = []
            return self._api_rows_cache
        seen: set[str] = set()
        for cat_, ns, method, cn, _u in FRIENDLY_INDEX:
            tgt = f"{ns}.{method}"
            if tgt in seen:
                continue
            seen.add(tgt)
            spec = DOC_SPEC.get((ns, method)) or {}
            rows.append({
                "target": tgt, "cn": str(cn or "").strip(),
                "wtu": " ".join(str(w) for w in (spec.get("when_to_use") or [])),
                "boundary": str(spec.get("boundary") or ""),
                "group": FRIENDLY_GROUPS.get((ns, method)) or cat_,
                "composite": False,
            })
        for ns, methods in COMPOSITE_METHODS.items():
            for method in sorted(methods):
                tgt = f"{ns}.{method}"
                if tgt in seen:
                    continue
                seen.add(tgt)
                spec = DOC_SPEC.get((ns, method)) or {}
                wtu = [str(w) for w in (spec.get("when_to_use") or [])]
                rows.append({
                    "target": tgt, "cn": wtu[0] if wtu else "",
                    "wtu": " ".join(wtu),
                    "boundary": str(spec.get("boundary") or ""),
                    "group": FRIENDLY_GROUPS.get((ns, method)) or ns,
                    "composite": True,
                })
        self._api_rows_cache = rows
        return rows

    def _match_api_rows(self, words: list[str], frags: list[str],
                        frag_idf: dict[str, float]) -> list[tuple[tuple, dict]]:
        """friendly 门面段检索（rank 语义与函数段一致；返回 (排序键, 行) 供混排）。"""
        scored: list[tuple[tuple, dict]] = []
        for row in self._api_search_rows():
            tgt_l = row["target"].casefold()
            cn_l = row["cn"].casefold()
            wtu_l = row["wtu"].casefold()
            bnd_l = row["boundary"].casefold()
            hits: list[tuple[int, str, str]] = []
            for w in words:
                if tgt_l == w:
                    hits.append((0, "target", w))
                elif tgt_l.startswith(w):
                    hits.append((1, "target", w))
                elif cn_l.startswith(w):
                    hits.append((2, "cn", w))
                elif w in tgt_l or w in cn_l:
                    hits.append((3, "target" if w in tgt_l else "cn", w))
                elif w in wtu_l:
                    hits.append((4, "scenario", w))
                elif w in bnd_l:
                    hits.append((5, "boundary", w))
            frag_score = 0.0
            frag_hits: list[str] = []
            for f in frags:
                if f in cn_l or f in wtu_l or f in bnd_l:
                    frag_hits.append(f)
                    frag_score += frag_idf.get(f, 1.0)
            if not hits and not frag_hits:
                continue
            coverage = len(hits)
            score = sum(r for r, _, _ in hits)
            if hits:
                _, best_type, _t = min(hits, key=lambda x: x[0])
                terms_hit = [t for _, _, t in hits]
            else:
                best_type, terms_hit = "cnfrag", frag_hits
            frag_score = round(frag_score, 4)
            ns, _, method = row["target"].partition(".")
            out_row = {
                "kind": "api", "name": row["target"], "target": row["target"],
                "domain": ns, "method": method,
                "cn": row["cn"], "group": row["group"],
                "composite": row["composite"],
                "matched": best_type, "terms_hit": terms_hit,
            }
            if frag_hits:
                out_row["frag_hits"] = frag_hits
            scored.append(((-coverage, score, -frag_score, row["target"]), out_row))
        return scored

    def _frag_stats(self) -> tuple[dict[str, int], int]:
        """frags 的语料文档频次 df 与语料行数（函数 + 门面两段；懒构建一次）。"""
        cached = getattr(self, "_frag_df_cache", None)
        if cached is not None:
            return cached
        df: dict[str, int] = {}
        blobs: list[str] = []
        for name, fn in self._functions.items():
            if is_internal_name(name) or fn.get("internal"):
                continue
            blobs.append(" ".join([
                str(fn.get("cn") or ""),
                " ".join(str(w) for w in (fn.get("when_to_use") or [])),
                str(fn.get("boundary") or ""),
            ]))
        for row in self._api_search_rows():
            blobs.append(" ".join([row["cn"], row["wtu"], row["boundary"]]))
        for blob in blobs:
            for f in _cjk_units_from_text(blob):
                df[f] = df.get(f, 0) + 1
        self._frag_df_cache: tuple[dict[str, int], int] = (df, len(blobs))
        return self._frag_df_cache

    def _frag_idf(self) -> dict[str, float]:
        import math  # noqa: PLC0415 局部使用

        df, n = self._frag_stats()
        return {f: math.log(1 + n / (1 + c)) for f, c in df.items()}

    def search_suggest(self, query: str, k: int = 3) -> list[str]:
        """零命中换词建议：挑查询 frags 里语料 df 最低（最 selective）的 k 个。

        「北向资金净买入」→ ``["北向", ...]``——给 CLI 空结果提示与 MCP
        ``wmshare_search`` 空结果的 ``meta.hint`` 共用，替代静默空成功。
        """

        _, frags = tokenize_for_search(query)
        if not frags:
            return []
        df, _n = self._frag_stats()
        candidates = sorted({f for f in frags if df.get(f)},
                            key=lambda f: (df[f], f))
        return candidates[:max(1, int(k))]

    def functions_by_domain(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for name, fn in self._functions.items():
            out.setdefault(fn["domain"], []).append(name)
        return {k: sorted(v) for k, v in out.items()}

    def namespaces(self) -> set[str]:
        """目录覆盖的 XS 命名空间（如 kline / notice / rptdom）。"""
        return {name.split(".", 1)[0] for name in self._functions}

    def inventory_params(self, name: str) -> list[dict]:
        """inventory 签名参数（L1 精简条目回退用）。

        xs:catalog 带 min_args 时前 min_args 个必填、其余可选；签名兜底条目全部必填。
        """
        inv = self._inv_functions.get(name) or {}
        params = inv.get("params") or []
        min_args = inv.get("min_args")
        out = []
        for i, p in enumerate(params):
            required = True if min_args is None else i < int(min_args)
            out.append({"name": p["name"], "type": p.get("type", "any"), "required": required})
        return out

    def stats(self) -> dict[str, Any]:
        kinds = {"raw": 0, "computed": 0}
        for fn in self._functions.values():
            k = fn.get("kind") or self.domains[fn["domain"]]["kind"]
            if k in kinds:
                kinds[k] += 1
        metric_total = sum(
            len(g.get("metrics") or []) for d in self.domains.values()
            for g in d.get("metric_groups") or [])
        return {
            "domains": len(self.domains),
            "functions": len(self._functions),
            "raw": kinds["raw"],
            "computed": kinds["computed"],
            "curated_metrics": metric_total,
            "metric_catalog_total": self.metrics.get("count", 0),
            "upstream_rev": self.inventory.get("upstream_rev"),
            "symbols": {m: self.symbols_count(m) for m in SUPPORTED_SYMBOL_MARKETS},
        }

    # ---- 装载辅助：_load_domains 时设置当前域 id ----
    def _set_loading(self, domain_id: str) -> None:
        self._loading_domain = domain_id

    # ---- 全市场代码目录（离线，随包分发）----
    def symbols_freshness(self, market: str | None = None) -> dict:
        """代码目录的数据新鲜度。

        返回 {"as_of": "2026-06-10", "markets": {"cn": "2026-06-10", ...}}；
        market 指定时只返回该市场的日期字符串（无 manifest 时 as_of 为 None）。
        名单为冻结快照，新股/更名可能滞后，精确性以运行时取数为准。
        """
        path = self.root / SYMBOLS_DIR / "manifest.json"
        markets: dict[str, str] = {}
        if path.exists():
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
                for mk, info in (doc.get("markets") or {}).items():
                    if isinstance(info, dict) and info.get("as_of"):
                        markets[mk] = str(info["as_of"])
            except (json.JSONDecodeError, OSError):
                pass
        if market is not None:
            market = market.strip().lower()
            if market not in SUPPORTED_SYMBOL_MARKETS:
                raise CatalogError(
                    f"未知市场 {market!r}；支持：{list(SUPPORTED_SYMBOL_MARKETS)}",
                    code="market")
            return {"as_of": markets.get(market)}
        latest = sorted(markets.values())[-1] if markets else None
        return {"as_of": latest, "markets": markets}

    def _symbols_market(self, market: str) -> list[list[str]]:
        """读取某市场代码表并做轻量规范化缓存。行格式 [code, name, pinyin, abbr]。"""
        market = market.strip().lower()
        if market not in SUPPORTED_SYMBOL_MARKETS:
            raise CatalogError(
                f"未知市场 {market!r}；支持：{list(SUPPORTED_SYMBOL_MARKETS)}",
                code="market")
        cache: dict[str, list[list[str]]] = getattr(
            self, "_symbols_cache", None) or {}
        self._symbols_cache = cache
        if market not in cache:
            path = self.root / SYMBOLS_DIR / f"companies.{market}.json"
            if not path.exists():
                raise CatalogError(
                    f"代码目录缺失：{path}（安装损坏？本包版本可能不含 symbols/）",
                    code="symbols")
            rows = json.loads(path.read_text(encoding="utf-8"))
            if market == "us":
                # us 行为 [code, cn_name, pinyin, abbr]，中文名可能为空 → 回退代码本身
                cache[market] = [
                    [str(r[0]), (str(r[1]).strip() or str(r[0])),
                     str(r[2] or ""), str(r[3] or "")]
                    for r in rows if r and str(r[0]).strip()
                ]
            else:
                cache[market] = [
                    [str(r[0]), str(r[1]).strip(), str(r[2] or ""), str(r[3] or "")]
                    for r in rows if r and str(r[0]).strip() and str(r[1]).strip()
                ]
        return cache[market]

    def symbols_set(self, market: str) -> set[str]:
        """某市场代码集合（用于批量前的跨市场校验；带缓存）。"""
        cache: dict[str, set[str]] = getattr(self, "_symbols_set_cache", None) or {}
        self._symbols_set_cache = cache
        key = market.strip().lower()
        if key not in cache:
            cache[key] = {row[0] for row in self._symbols_market(key)}
        return cache[key]

    def symbols_count(self, market: str = "cn") -> int:
        """某市场代码表条数（cn/hk/us）。"""
        return len(self._symbols_market(market))

    def _symbol_merges(self, market: str) -> dict[str, str]:
        """某市场的换码对照（旧码 → canonical 新码）。

        当前只有 cn 有：北交所 2025-10 起 43/83/87xxx → 92xxxx（247 对，
        映射**非算法规则**，如 831167→920267，不能按尾 4 位推测）。
        数据源与生产同源（``ref_info.data.acode``），由维护者同步。

        为什么需要它：``companies.cn.json`` 是与生产 asdk 同源的**冻结快照兜底**
        （有意保留旧码行），所以离线检索会命中已被上游弃用的旧码；把旧码原样
        喂给 ``kline.query_bars`` 这类数据参数会读到换码前的冻结档且**不报错**
        （网关只归一锚点 ``req.Symbol.Code``，不归一脚本里的代码字面量）。
        返回 canonical 让调用方拿到可用于取数的码。

        映射文件缺失/损坏时返回空 dict（降级为「不提供 canonical」），不报错——
        它是增益信息，不该让目录加载失败。
        """
        market = market.strip().lower()
        cache: dict[str, dict[str, str]] = getattr(self, "_merges_cache", None) or {}
        self._merges_cache = cache
        if market in cache:
            return cache[market]
        path = self.root / SYMBOLS_DIR / f"merged.{market}.json"
        merges: dict[str, str] = {}
        if path.exists():
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
                raw = doc.get("merges") or {}
                if isinstance(raw, dict):
                    merges = {str(k): str(v) for k, v in raw.items() if k and v}
            except (json.JSONDecodeError, OSError):
                merges = {}
        cache[market] = merges
        return merges

    def symbol(self, market: str, code: str) -> dict | None:
        """按代码精确查一条（A股6位/港股5位/美股字母代码）。未命中返回 None。

        与 SDK/MCP 共用 symbols.resolve_symbol 的写法归一（前后缀、HK 补零、
        美股大小写与类别股）；命中旧码时额外返回 ``canonical``（现行新码）与
        ``merged_into``（同值，语义化别名）；未换码的标的两键都不出现。
        """
        mk = _catalog_market(market)
        norm = normalize_symbol(code, market=mk, catalog=self)
        for row in self._symbols_market(mk):
            if row[0] == norm:
                hit = {"market": mk, "code": row[0], "name": row[1],
                       "pinyin": row[2], "abbr": row[3]}
                return self._with_canonical(mk, hit)
        return None

    def _with_canonical(self, market: str, row: dict) -> dict:
        """给检索结果补 canonical（仅当命中旧码时；新码/未换码标的原样返回）。"""
        canonical = self._symbol_merges(market).get(str(row.get("code") or ""))
        if canonical:
            row["canonical"] = canonical
        return row

    def symbols_search(self, query: str, market: str | None = "cn",
                       limit: int = 20) -> list[dict]:
        """按 代码/名称/全拼/拼音首字母 搜索标的（大小写不敏感，按匹配质量排序）。

        匹配优先级：精确代码 > 代码前缀 > 名称前缀 > 名称包含 > 缩写包含
        > 全拼包含。全拼允许任意子串（如 "maotai" 命中 guizhoumaotai）——
        用户很少记得全拼开头，按词中段搜才是常态。
        离线可用、零网络零额度；名单为随包冻结快照，新股可能有滞后。
        ``market=None`` 时按标的形态/显式标记推断（AAPL→us、00700.HK→hk），
        与 SDK/MCP 取数入口同一 resolver；缺省 ``cn`` 保持既有行为。

        命中已换码标的（北交所 43/83/87xxx → 92xxxx）时，结果行多一个
        ``canonical``（现行新码）：冻结快照里仍是旧码，直接用旧码取数会读到
        换码前的冻结档且不报错。**取数请优先用 canonical**。
        """
        query = (query or "").strip()
        if not query:
            return []
        if market is None:
            from wmshare.symbols import resolve_symbol
            mk = resolve_symbol(query, catalog=self).market
        else:
            mk = _catalog_market(market)
        q = query.casefold()
        # 与 SDK/MCP 共用写法规一（前后缀/HK 补零/美股大小写与类别股）
        nq = normalize_symbol(query, market=mk, catalog=self).casefold()
        merges = self._symbol_merges(mk)
        scored: list[tuple[int, dict]] = []
        for code, name, pinyin, abbr in self._symbols_market(mk):
            code_cf = code.casefold()
            name_cf = name.casefold()
            abbr_cf = str(abbr or "").casefold()
            pinyin_cf = str(pinyin or "").casefold()
            if code_cf == q or code_cf == nq:
                rank = 0
            elif code_cf.startswith(q) or (nq and code_cf.startswith(nq)):
                rank = 1
            elif name_cf.startswith(q):
                rank = 2
            elif q in name_cf:
                rank = 3
            elif abbr_cf and q in abbr_cf:
                rank = 4
            elif pinyin_cf and q in pinyin_cf:
                rank = 5
            else:
                continue
            row = {"market": mk, "code": code, "name": name,
                   "pinyin": pinyin, "abbr": abbr}
            canonical = merges.get(code)
            if canonical:
                row["canonical"] = canonical
            scored.append((rank, row))
        scored.sort(key=lambda t: (t[0], t[1]["code"]))
        return [item for _, item in scored[:limit]]


_loaded_cache: dict[str, Catalog] = {}


def load(path: str | os.PathLike | None = None) -> Catalog:
    """装载目录。默认自动定位；可传 catalog 目录或仓根。

    同一路径进程内缓存单例（目录随包只读，重复解析 1MB JSON/YAML 纯浪费）；
    需要独立实例时直接构造 `Catalog(dir)`。
    """
    p = Path(path).expanduser().resolve() if path else catalog_dir()
    if (p / "domains").is_dir():
        target = p
    elif (p / "catalog" / "domains").is_dir():
        target = p / "catalog"
    else:
        raise FileNotFoundError(f"{p} 下未找到 domains/")
    cat = _loaded_cache.get(str(target))
    if cat is None:
        cat = _loaded_cache[str(target)] = Catalog(target)
    return cat
