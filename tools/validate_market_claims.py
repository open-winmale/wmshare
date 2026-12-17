#!/usr/bin/env python3
"""校验目录声明的 markets 与实际能力是否自洽（声明-能力一致性）。

背景：``validate_catalog.py`` 只校验 markets 枚举值合法性，不校验「声明覆盖
⊆ 参数/边界/上游能力」。历史上多次出现声明写 ``[cn, hk, us]`` 而函数参数
描述写「仅 A 股」「6 位裸码」、或 notes 自述「中国内地宏观口径」的错配——
错市场调用时不是返回空，而是**真发请求**，比返空更糟。本工具把这类错配
变成可见的机器报告。

只读工具：不写文件、不联网、不 import wmshare 运行时模块，只依赖 PyYAML。

模式：
- 默认 WARN：只打印报告，退出码 0（存量错配多，先建可见性）
- ``--strict``：有 ERROR 即退出码 1（存量清完后再接 CI）

退出码：0 通过（或 WARN 模式）/ 1 strict 下有 ERROR / 2 输入错误。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[1]
DEFAULT_DOMAINS = REPO / "src" / "wmshare" / "_catalog" / "domains"

_ALL_MARKETS = ("cn", "hk", "us")

# A 股专属措辞：只认**明确的市场边界声明**。
# 排除两类高频误报：
#   1. `sym: 6 位裸码` —— 多市场接口的 sym 常见写法（符号形态说明，非市场约束），
#      除非文本**同时**没提港美形态才可疑，故不单列判据；
#   2. 「港股通/深股通」—— 是业务名（南北向资金流），不是港股标的接口。
_CN_ONLY_PATTERNS = (
    (re.compile(r"仅\s*A\s*股|仅覆盖\s*A\s*股|A\s*股专项|A\s*股年报"), "A 股专属措辞"),
)

# 港/美专属措辞：`needs` 直接写死该措辞要求 markets 含哪个市场，不用字符串猜。
# 「港股通」是业务名（沪深港通资金流，标的仍在 cn），与「港股标的」不同，排除。
_HK_US_PATTERNS = (
    (re.compile(r"(?<!通)港股(?!通)|恒生|港交所|CCASS"), "hk", "港股专属措辞"),
    (re.compile(r"美股|SEC|EDGAR|10-K|13F"), "us", "美股专属措辞"),
)

# 否定语境：文本在**说明该市场没有**（而非声称支持），或是在解释“域 markets
# 是子函数并集”的混合覆盖。命中则不算矛盾。
_NEGATIVE_CONTEXT = re.compile(
    r"没有|无同口径|无此|不支持|返空|返回空|仅\s*A\s*股|仅覆盖\s*A\s*股|"
    r"不支持的市场|无数据源|无源|无公告库|无库|未开通|无历史|"
    r"域 markets 为子函数并集"
)

# 逐市场口径说明：`CN=…HK=…US=…` 这类并列写法是**正确的**多市场声明。
_PER_MARKET_CALIBER = re.compile(r"(?:CN|HK|US)\s*[=＝]")

# 域级 notes 里自述的可用性边界。
_AVAILABILITY = re.compile(r"可用性[:：]\s*(.+)")


def _iter_text(obj: Any, prefix: str = "") -> list[tuple[str, str]]:
    """递归收集所有字符串叶子及其路径。"""
    out: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.extend(_iter_text(v, f"{prefix}.{k}" if prefix else str(k)))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.extend(_iter_text(v, f"{prefix}[{i}]"))
    elif isinstance(obj, str):
        out.append((prefix, obj))
    return out


def _markets_of(fn: dict[str, Any], domain: dict[str, Any]) -> list[str]:
    """函数级 markets 优先，缺省继承域级（与 catalog._merge_with_inventory 同规则）。"""
    return fn.get("markets") or domain.get("markets") or []


def _scan_cn_only_claims(name: str, markets: list[str],
                         texts: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """声明含 hk/us，但描述里写 A 股专属 → ERROR（会真发请求）。

    两类**不算**矛盾，必须排除，否则工具满是误报等于没有：
    1. 否定语境：文本在说明该市场**没有/不支持**（这是正确的边界说明）；
    2. 逐市场口径：`CN=…HK=…US=…` 并列写法，本身就是三市场声明。
    """
    if not any(m in markets for m in ("hk", "us")):
        return []
    hits = []
    for path, text in texts:
        if _NEGATIVE_CONTEXT.search(text) or _PER_MARKET_CALIBER.search(text):
            continue
        for pat, label in _CN_ONLY_PATTERNS:
            m = pat.search(text)
            if m:
                hits.append({
                    "level": "ERROR",
                    "function": name,
                    "markets": markets,
                    "path": path,
                    "reason": f"声明含 hk/us，但描述含{label}「{m.group(0)}」",
                    "text": text[:160],
                })
    return hits


def _scan_hkus_claims(name: str, markets: list[str],
                      texts: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """描述里写港/美专属，但 markets 不含对应市场 → ERROR（被误拦）。

    同样排除否定语境：「港股无同口径」是在说明缺失，不是声称支持。
    """
    hits = []
    for path, text in texts:
        if _NEGATIVE_CONTEXT.search(text):
            continue
        for pat, needs, label in _HK_US_PATTERNS:
            m = pat.search(text)
            if not m:
                continue
            if needs in markets:
                continue
            hits.append({
                "level": "ERROR",
                "function": name,
                "markets": markets,
                "path": path,
                "reason": f"描述含{label}「{m.group(0)}」，但 markets 不含 {needs}（被误拦）",
                "text": text[:160],
            })
    return hits


def _scan_market_param(domain_id: str, fn: dict[str, Any],
                       markets: list[str]) -> list[dict[str, Any]]:
    """函数有 ``market`` 参数但其 desc/enum 不支持声明里的市场 → 声明超出能力。

    真实案例：``disc.notice`` 域声明 ``[cn, hk, us]``，但 ``market`` 参数的
    desc 写「缺省按 sym 推断（6 位=cn / 5 位=hk）… 不支持的市场返空」，
    完全没有 us——美股公告库不存在，声明含 us 会让美股调用真发请求。
    """
    if "us" not in markets and "hk" not in markets:
        return []
    for p in fn.get("params") or []:
        if not isinstance(p, dict) or p.get("name") != "market":
            continue
        # enum 是最硬证据：枚举里没有的市场就是真不支持
        enum = p.get("enum") or []
        if isinstance(enum, list) and enum:
            missing = [m for m in markets if m in _ALL_MARKETS and m not in enum]
            if missing:
                return [{
                    "level": "ERROR",
                    "function": fn.get("name") or domain_id,
                    "markets": markets,
                    "path": "params.market.enum",
                    "reason": f"market 参数枚举 {enum} 缺少声明市场 {missing}",
                    "text": str(p.get("desc") or "")[:160],
                }]
            return []
        desc = str(p.get("desc") or "")
        if not desc:
            return []
        # enum 缺失时看 desc 是否显式列出声明市场
        missing = [m for m in ("hk", "us")
                   if m in markets and m not in desc.lower()]
        if missing and _NEGATIVE_CONTEXT.search(desc):
            return [{
                "level": "ERROR",
                "function": fn.get("name") or domain_id,
                "markets": markets,
                "path": "params.market.desc",
                "reason": f"market 参数 desc 未提 {missing} 且含返空/不支持表述",
                "text": desc[:160],
            }]
        return []
    return []


def _scan_availability(domain: dict[str, Any]) -> list[dict[str, Any]]:
    """域级 notes 的「可用性：X」与域 markets 声明是否矛盾。"""
    declared = domain.get("markets") or []
    hits = []
    for note in domain.get("notes") or []:
        if not isinstance(note, str):
            continue
        m = _AVAILABILITY.search(note)
        if not m:
            continue
        said = m.group(1)
        if _NEGATIVE_CONTEXT.search(said):
            continue
        says_cn_only = bool(re.search(r"仅\s*A\s*股|中国内地|沪深", said))
        if says_cn_only and any(x in declared for x in ("hk", "us")):
            hits.append({
                "level": "ERROR",
                "domain": domain.get("id"),
                "markets": declared,
                "path": "notes.可用性",
                "reason": f"域声明 {declared}，但 notes 自述「{said[:80]}」",
                "text": note[:160],
            })
    return hits


def collect(domains_dir: Path) -> dict[str, Any]:
    """扫描全部域 YAML，返回声明-能力一致性问题清单。"""
    if not domains_dir.is_dir():
        raise ValueError(f"域目录不存在：{domains_dir}")
    findings: list[dict[str, Any]] = []
    scanned = 0
    for path in sorted(domains_dir.glob("*.yaml")):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:  # 语法错由 validate_catalog 拦，这里跳过
            findings.append({"level": "ERROR", "domain": path.stem,
                             "reason": f"YAML 解析失败：{exc}"})
            continue
        if not isinstance(doc, dict):
            continue
        scanned += 1
        findings.extend(_scan_availability(doc))
        d_markets = list(doc.get("markets") or [])
        d_texts = _iter_text(doc.get("description") or "", "description")
        d_texts += _iter_text(doc.get("cn") or "", "cn")
        if d_markets:
            findings.extend(_scan_cn_only_claims(str(doc.get("id") or path.stem),
                                                d_markets, d_texts))
            findings.extend(_scan_hkus_claims(str(doc.get("id") or path.stem),
                                              d_markets, d_texts))
        fn_union: set[str] = set()
        for fn in doc.get("functions") or []:
            if not isinstance(fn, dict) or not fn.get("name"):
                continue
            name = fn["name"]
            markets = _markets_of(fn, doc)
            fn_union.update(markets)
            # 扫 params / returns / boundary / notes / cn / when_to_use；
            # 不扫 example（示例标的天然单一市场）
            texts = _iter_text(fn.get("params") or [], "params")
            texts += _iter_text(fn.get("returns") or {}, "returns")
            texts += [(p, t) for p, t in _iter_text(fn.get("boundary") or "", "boundary")]
            texts += [(p, t) for p, t in _iter_text(fn.get("notes") or [], "notes")]
            texts += [(p, t) for p, t in _iter_text(fn.get("cn") or "", "cn")]
            texts += [(p, t) for p, t in _iter_text(fn.get("when_to_use") or [], "when_to_use")]
            findings.extend(_scan_market_param(doc.get("id", ""), fn, markets))
            findings.extend(_scan_cn_only_claims(name, markets, texts))
            findings.extend(_scan_hkus_claims(name, markets, texts))
            # 函数覆盖不得超出域声明：错市场声明会让调用真发请求或被误拦。
            missing_domain = [m for m in markets if m not in d_markets]
            if missing_domain:
                findings.append({
                    "level": "ERROR",
                    "domain": doc.get("id"),
                    "function": name,
                    "markets": markets,
                    "path": "markets",
                    "reason": f"函数 markets 含 {missing_domain}，但域 markets={d_markets} 未声明",
                    "text": str(fn.get("cn") or "")[:160],
                })
        # 域级 markets 应等于子函数 markets 并集；域超出并集需有显式组合面/门面说明
        extra = [m for m in d_markets if m not in fn_union]
        if extra and fn_union:
            blob = " ".join(str(x) for x in (
                [doc.get("description") or ""] + list(doc.get("notes") or [])))
            if not re.search(r"组合面|门面", blob):
                findings.append({
                    "level": "ERROR",
                    "domain": doc.get("id"),
                    "markets": d_markets,
                    "path": "markets",
                    "reason": f"域 markets 含 {extra} 但无子函数覆盖，且 notes 未显式说明组合面/门面",
                    "text": blob[:160],
                })
    errors = [f for f in findings if f["level"] == "ERROR"]
    return {
        "domains_scanned": scanned,
        "findings": findings,
        "errors": len(errors),
        "by_function": sorted({f.get("function") or f.get("domain") for f in errors}),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="声明-能力一致性校验（markets vs 参数/边界描述）")
    ap.add_argument("--domains", type=Path, default=DEFAULT_DOMAINS)
    ap.add_argument("--strict", action="store_true",
                    help="有 ERROR 即退出码 1（存量清完后再接 CI）")
    ap.add_argument("--json", action="store_true", help="输出 JSON 而非文本报告")
    args = ap.parse_args(argv)

    try:
        result = collect(args.domains)
    except ValueError as exc:
        print(f"输入错误：{exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"扫描域：{result['domains_scanned']}  问题：{result['errors']}")
        for f in result["findings"]:
            who = f.get("function") or f.get("domain")
            print(f"  [{f['level']}] {who}  markets={f.get('markets')}")
            print(f"        {f['reason']}")
            if f.get("text"):
                print(f"        > {f['text']}")
        if not result["findings"]:
            print("  无问题")

    if args.strict and result["errors"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
