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
            raise CatalogError(
                f"未知函数 {name!r}；目录共 {len(self._functions)} 条", code="function") from None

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

    def metric(self, code: str) -> dict | None:
        """按代码取指标（O(1) 索引，不逐项扫描）。精选组条目带 unit/range 声明。"""
        base = self._metric_by_code.get(code)
        meta = self._metric_meta.get(code)
        if meta and base:
            return {**base, **meta, "cn": base.get("cn") or meta["cn"]}
        return meta or base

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
        """按关键字搜索函数与指标代码（多词空白切分，按匹配质量排序）。

        函数检索语料 = name + cn + when_to_use 各条 + boundary（目录 yaml 已随
        包急切加载进内存，接入零新管道）。单词分级：0 精确名 > 1 名前缀 >
        2 cn 前缀 > 3 name/cn 包含 > 4 when_to_use 词命中 > 5 boundary 词命中；
        多词 OR：按「命中词数降序 → 累计 rank 升序」排序（全词命中排在单词
        命中前，次词罕见时单词结果保留不至于零召回），消除旧版按域插入序截断
        的占坑偏差。返回行新增 ``matched``（最优 rank 的语料类型）与
        ``terms_hit``（命中的查询词），既有键不变。
        内部命名空间（``INTERNAL_CATALOG_NS``）不参与函数检索——它们是实现细节，
        露出来只会让调用方照着调内部函数（对外能力另有友好门面）。
        """
        tokens = [t for t in query.strip().lower().split() if t]
        if not tokens:
            return []
        out: list[dict] = []
        if kind in ("all", "function"):
            scored: list[tuple[int, int, str, dict]] = []
            for name, fn in self._functions.items():
                if is_internal_name(name) or fn.get("internal"):
                    continue
                hit = self._match_terms(name, fn, tokens)
                if hit is None:
                    continue
                coverage, score, matched, terms_hit = hit
                scored.append((-coverage, score, name, {
                    "kind": "function", "name": name,
                    "cn": fn.get("cn", ""), "domain": fn["domain"],
                    "matched": matched, "terms_hit": terms_hit,
                }))
            # scored 已按 (-命中词数, 累计 rank, 名称) 排序
            scored.sort(key=lambda t: (t[0], t[1], t[2]))
            out.extend(row for _, _, _, row in scored)
        if kind in ("all", "field", "metric") and kind != "metric":
            # 4.31.0 字段段：「不知道英文科目名」的发现性根治——中文名/键名
            # 命中返回 statement_field 行，并用 hint 指到离线字典面。
            field_rows: list[tuple[int, int, dict]] = []
            for row in self._statement_fields():
                cn_l = str(row.get("cn") or "").lower()
                comp = row.get("composite")
                comps = [comp] if isinstance(comp, str) else (comp or [])
                id_l = str(row.get("id") or "").lower()
                comps_l = [str(c).lower() for c in comps]
                hits = [t for t in tokens
                        if t in cn_l or t in id_l or any(t in c for c in comps_l)]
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
                field_rows.append((-len(hits), rank, {
                    "kind": "statement_field",
                    "key": comps[0] if comps else id_l,
                    "cn": row.get("cn", ""),
                    "id": row.get("id", ""),
                    "statement": row.get("statement", ""),
                    "unit_kind": row.get("unit_kind"),
                    "terms_hit": hits,
                    "hint": "cli.statements.fields(keyword=...) 查全表；"
                            "行键即 cli.statements.balance/income/... 的 k 值",
                }))
            field_rows.sort(key=lambda t: (t[0], t[1], str(t[2].get("cn") or "")))
            out.extend(row for _, _, row in field_rows)
        if kind in ("all", "metric"):
            metric_rows: list[dict] = []
            for m in self.metrics["metrics"]:
                code_l = m["code"].lower()
                cn_l = (m.get("cn", "") or "").lower()
                hit_tokens = [t for t in tokens if t in code_l or t in cn_l]
                if not hit_tokens:
                    continue
                matched = "code" if any(t in code_l for t in hit_tokens) else "cn"
                metric_rows.append({"kind": "metric", "code": m["code"],
                                    "cn": m.get("cn", ""), "matched": matched,
                                    "terms_hit": hit_tokens})
            # 指标段同款覆盖度优先（命中词数降序 → 码名升序）；只排指标段，
            # 函数段排序（-coverage, score, name）不受影响
            metric_rows.sort(key=lambda r: (-len(r["terms_hit"]), r["code"]))
            out.extend(metric_rows)
        return out[:limit]

    def _match_terms(self, name: str, fn: dict,
                     tokens: list[str]) -> tuple[int, int, str, list[str]] | None:
        """多词逐词对单函数取最优 rank；全部词零命中返回 None（OR 语义）。

        返回 (命中词数, 累计 rank, 最优语料类型, 命中词列表)。
        """
        name_l = name.lower()
        cn_l = (fn.get("cn", "") or "").lower()
        wtu_l = [str(w).lower() for w in (fn.get("when_to_use") or [])]
        bnd_l = str(fn.get("boundary") or "").lower()
        hits: list[tuple[int, str, str]] = []
        for t in tokens:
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
        if not hits:
            return None
        coverage = len(hits)
        score = sum(r for r, _, _ in hits)
        _, best_type, _t = min(hits, key=lambda x: x[0])
        return coverage, score, best_type, [t for _, _, t in hits]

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
