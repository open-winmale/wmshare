"""财报科目映射适配层（可选工具）。

设计边界（与 :class:`~wmshare.indicator_adapter.IndicatorAdapter` 同款）:
- 只读 ``_catalog/statements_fields.yaml`` 科目注册表（人工维护源），
  不修改 Catalog / Client / MCP，不发起任何网络请求（纯元数据层）。
- 契约与口径见 ``docs/STATEMENTS_GOVERNANCE.md``；键名本身不改动，
  映射与单位以注册表为唯一事实源。

三个用途::

    from wmshare.statements_adapter import StatementsAdapter

    sa = StatementsAdapter()
    # 1) composite 键反查：cli.statements 行键 → 科目/单位/口径
    #    （cn/hk/us 三市场键同索引；hk 盘点后镜像键 bs/kf 同键并存，
    #    歧义键不带 statement 反查返回 None，消费侧带 statement）
    sa.by_composite("totalAsset", "bs")      # → {id: total_assets, unit_kind: money, ...}
    sa.by_composite("operateIncome", "is")   # → {id: total_revenue, ...}
    # 2) 附注目录码 / 树视图码反查
    sa.by_note_code("IO")                    # → 存货 + 锚定科目
    sa.by_tree_code("TA")                    # → 资产总计
    # 3) 科目发现
    sa.items(statement="bs", section="bs_eq")
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from wmshare.catalog import Catalog, load
from wmshare.errors import CatalogError

_STATEMENTS = ("bs", "is", "cf", "kf")
_CN_OF = {"bs": "资产负债表", "is": "利润表", "cf": "现金流量表", "kf": "主要指标"}


class StatementsAdapter:
    """在科目注册表之上做财报提取面的键名映射与科目发现（纯元数据）。"""

    def __init__(self, catalog: Catalog | None = None) -> None:
        self.catalog = catalog or load()
        self._registry = _load_registry(self.catalog)
        self._items: list[dict[str, Any]] = list(self._registry.get("items") or [])
        self._by_id = {str(row.get("id")): row for row in self._items if row.get("id")}
        self._by_composite: dict[tuple[str, str], dict[str, Any]] = {}
        self._by_tree: dict[tuple[str, str], dict[str, Any]] = {}
        for row in self._items:
            # composite/composite_hk/composite_us 同索引（键按 statement 作用域隔离；
            # 市场字段=hk/us 市场键别名，消费面反查不区分市场）
            for field in ("composite", "composite_hk", "composite_us"):
                v = row.get(field)
                for comp in ([v] if isinstance(v, str) else (v or [])):
                    self._by_composite[(str(row.get("statement")), comp)] = row
            tree = row.get("tree_code")
            if tree:
                self._by_tree[(str(row.get("statement")), str(tree))] = row
        self._note_codes: dict[str, dict[str, Any]] = {
            str(nc.get("code")): nc for nc in (self._registry.get("note_codes") or [])
            if nc.get("code")
        }
        # 中文名索引（4.31.0）：中文名 → 条目（「应交税费」→ taxPayable 族）。
        # 同名跨表并存时按命中顺序全部保留，反查返回列表而非单条。
        self._by_cn: dict[str, list[dict[str, Any]]] = {}
        for row in self._items:
            cn = str(row.get("cn") or "").strip()
            if cn:
                self._by_cn.setdefault(cn, []).append(row)

    # ------------------------------------------------------------ 摘要
    def statements(self) -> list[dict[str, Any]]:
        """报表维度摘要：条目数 / active / pending / deprecated 计数。

        2026-12-04 起 deprecated 单独成档——此前并入 active 会让弃用键
        在摘要里显得可用。三档互斥，合计 = items。
        """
        counts: dict[str, dict[str, int]] = {}
        for row in self._items:
            st = str(row.get("statement"))
            slot = counts.setdefault(
                st, {"items": 0, "active": 0, "pending": 0, "deprecated": 0})
            slot["items"] += 1
            status = row.get("status", "active")
            if status == "pending_identify":
                slot["pending"] += 1
            elif status == "deprecated":
                slot["deprecated"] += 1
            else:
                slot["active"] += 1
        return [{"statement": st, "cn": _CN_OF.get(st, st), **counts[st]}
                for st in _STATEMENTS if st in counts]

    def sections(self, statement: str | None = None) -> list[dict[str, Any]]:
        """展示层级摘要；可按 statement 过滤。"""
        labels = {str(k): str(v) for k, v in (self._registry.get("sections") or {}).items()}
        counts: dict[str, int] = {}
        for row in self._items:
            sec = str(row.get("section"))
            if statement is not None and row.get("statement") != statement:
                continue
            counts[sec] = counts.get(sec, 0) + 1
        order = [s for s in labels if s in counts]
        order += [s for s in counts if s not in labels]
        return [{"section": s, "cn": labels.get(s, s), "count": counts[s]}
                for s in order]

    # ------------------------------------------------------------ 发现
    def items(self, statement: str | None = None, section: str | None = None,
              kind: str | None = None, status: str = "active") -> list[dict[str, Any]]:
        """按报表/层级/kind/状态筛选科目条目（``status="all"`` 不过滤）。"""
        out: list[dict[str, Any]] = []
        for row in self._items:
            if statement is not None and row.get("statement") != statement:
                continue
            if section is not None and row.get("section") != section:
                continue
            if kind is not None and row.get("kind", "disclosed") != kind:
                continue
            if status != "all" and row.get("status", "active") != status:
                continue
            out.append(dict(row))
        return sorted(out, key=lambda r: str(r.get("id")))

    def item(self, item_id: str) -> dict[str, Any] | None:
        """按 canonical id 取单条（如 ``total_assets``）。"""
        row = self._by_id.get(item_id)
        return dict(row) if row else None

    # ------------------------------------------------------------ 反查（主用例）
    def by_composite(self, key: str, statement: str | None = None) -> dict[str, Any] | None:
        """composite 行键反查（``cli.statements`` 的 ``k`` 值 → 科目条目）。

        键按 statement 作用域隔离（``financeExpense`` 在利润表与现金流量表
        各有语义）；不传 ``statement`` 时同键跨表唯一则返回，歧义返回 None。
        """
        if statement is not None:
            return _copy(self._by_composite.get((statement, key)))
        hits = [row for (st, k), row in self._by_composite.items() if k == key]
        return _copy(hits[0]) if len(hits) == 1 else None

    def by_tree_code(self, code: str, statement: str | None = None) -> dict[str, Any] | None:
        """树视图 UPPER 码反查（``rptdom.statement_tree`` 的 ``k`` 值 → 科目条目）。"""
        if statement is not None:
            return _copy(self._by_tree.get((statement, code)))
        hits = [row for (st, c), row in self._by_tree.items() if c == code]
        return _copy(hits[0]) if len(hits) == 1 else None

    def by_note_code(self, code: str) -> dict[str, Any] | None:
        """附注目录码反查（``notes_for`` 的 ``code`` → 码表条目 + 锚定科目）。"""
        nc = self._note_codes.get(code)
        if not nc:
            return None
        return {"code": code, "cn": nc.get("cn", ""),
                "anchors": [dict(self._by_id[a]) for a in (nc.get("anchors") or [])
                            if a in self._by_id]}

    def by_cn(self, name: str, statement: str | None = None) -> list[dict[str, Any]]:
        """中文科目名反查（「应交税费」→ 全部同名的科目条目）。

        消费侧的痛点路径：知道中文科目却不知道 ``cli.statements`` 行键。
        同名可跨表并存（如「其他」类），故返回列表；``statement`` 给了就过滤。
        """
        rows = self._by_cn.get(str(name or "").strip(), [])
        if statement is not None:
            rows = [r for r in rows if r.get("statement") == statement]
        return [dict(r) for r in rows]

    def composite_cn_map(self, statement: str) -> dict[str, str]:
        """该表全部 ``composite 键 → 中文名``（4.31.0 透视 cn 列的料源）。

        只收 active 且带 cn 的条目；同一 composite 键若在另一条目上重复出现，
        以先登记者为准（注册表按披露序维护，顺序即权威序）。
        """
        out: dict[str, str] = {}
        for row in self._items:
            if str(row.get("statement")) != statement:
                continue
            if row.get("status", "active") != "active":
                continue
            cn = str(row.get("cn") or "").strip()
            if not cn:
                continue
            v = row.get("composite")
            for comp in ([v] if isinstance(v, str) else (v or [])):
                key = str(comp).strip()
                if key and key not in out:
                    out[key] = cn
            # hk/us 市场键同索引（消费面反查不区分市场，透视列名同理）
            for field in ("composite_hk", "composite_us"):
                v2 = row.get(field)
                for comp in ([v2] if isinstance(v2, str) else (v2 or [])):
                    key = str(comp).strip()
                    if key and key not in out:
                        out[key] = cn
        return out

    def note_codes(self) -> list[dict[str, Any]]:
        """附注目录码全集（53 码，与上游 NOTE_BY_CODE 同源）。"""
        return [{"code": code, "cn": nc.get("cn", ""), "anchors": list(nc.get("anchors") or [])}
                for code, nc in sorted(self._note_codes.items())]

    def policy_card(self) -> dict[str, Any]:
        """会计政策卡结构契约（字段词表 + 21 族枚举真源指针）。"""
        return dict(self._registry.get("policy_card") or {})


def _copy(row: dict[str, Any] | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _load_registry(catalog: Catalog) -> dict[str, Any]:
    path = Path(catalog.root) / "statements_fields.yaml"
    if not path.is_file():
        raise CatalogError(
            f"财报科目注册表缺少 {path}；请升级/重新安装 wmshare",
            code="taxonomy",
        )
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise CatalogError(f"科目注册表无法读取：{path}：{exc}", code="taxonomy") from exc
    if doc.get("schema_version") != 1 or not isinstance(doc.get("items"), list):
        raise CatalogError(f"科目注册表结构不兼容：{path}", code="taxonomy")
    return doc
