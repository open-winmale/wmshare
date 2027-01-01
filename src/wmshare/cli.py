"""``wmshare`` 主命令：一次调用 → 一份带口径的成品文件，不用写 Python。

安装即得（与 ``wmshare-mcp`` 并列的 console script）。四个任务动词把
「结论级接口」压成一条 shell，``call`` 透传其余目录函数；
``setup``/``doctor`` 复用 MCP CLI 同款实现（同一份凭证文件）。

::

    wmshare screen --where "$ROE_TTM_LAST > 0.15" --out roe.xlsx
    wmshare income --top-n 20 --out ./income/
    wmshare index trend --keys index.hs300,index.csi500 --out trend.md
    wmshare cbond daily --out ./cb/
    wmshare call kline.query_bars sym=600519 limit=30 --json

客户端构造顺序（首个成功者生效）：``--anonymous`` 强制免注册（忽略已配置的凭证）→
``from_env``（配置了凭证用自有应用凭证；无凭证时 SDK 内部自动走免注册免费试用，
按来源网络限流，``WMSHARE_DISABLE_ANON=1`` 可关闭）。本命令**不砍量**——只对
``screen --fields`` 这类首跑物化消耗很大的用法打成本警告。
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import wmshare
from wmshare import export as _export

__all__ = ["main", "parser"]

_REGISTER_HINT = "[wmshare] sign up for a free account at https://open.winmale.com for a stable quota"

# 免注册访问被服务端拒绝的终态码：报错之外再补一行注册指引。
_REGISTER_HINT_CODES = frozenset({"ip_rate_limited", "ip_banned", "pool_unavailable"})


def _common_flags(target: argparse.ArgumentParser, *, top: bool) -> argparse.ArgumentParser:
    """任务动词共享的全局旗标（顶层与子命令层各挂一份）。

    子命令层一律 ``default=argparse.SUPPRESS``：argparse 的子 parser 复用顶层
    namespace 并先填充全部 defaults——非 SUPPRESS 的 store_true 隐含 False，
    会把顶层解析出的旗标覆盖回 False（实测踩过：旗标放在子命令前却走了
    付费凭据客户端）。SUPPRESS 让「子位置未给出」时不写该属性。
    """
    anon: dict[str, Any] = dict(action="store_true",
                                help="Force the free guest trial (ignore configured credentials)")
    market: dict[str, Any] = dict(help="Market cn/hk/us (default cn)")
    js: dict[str, Any] = dict(action="store_true",
                              help="Print the raw result (JSON); with --out, file output still happens")
    if not top:
        for kw in (anon, js):
            kw["default"] = argparse.SUPPRESS
        market["default"] = argparse.SUPPRESS
    target.add_argument("--anonymous", **anon)
    target.add_argument("--market", **market)
    target.add_argument("--json", **js)
    return target


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="wmshare",
        description="wmshare financial-data CLI: one call produces a finished file (md/csv/xlsx/png)")
    _common_flags(p, top=True)          # 顶层（子命令前）
    sub = p.add_subparsers(dest="command")

    def task(name: str, help: str) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help, parents=[_common_flags(
            argparse.ArgumentParser(add_help=False), top=False)])
        return sp

    sp = task("screen", "Whole-market conditional screening (screener.query)")
    sp.add_argument("--where", required=True,
                    help="XS boolean expression; $codes must exist in the catalog (check with cat.search)")
    sp.add_argument("--order", default=None, help="Ordering metric code")
    sp.add_argument("--limit", type=int, default=50)
    sp.add_argument("--offset", type=int, default=0)
    sp.add_argument("--fields", default=None, help="Extra columns (comma-separated $codes)")
    sp.add_argument("--no-normalize-last", action="store_true",
                    help="Disable automatic normalization of materialized metric codes without _LAST to *_LAST")
    sp.add_argument("--asc", action="store_true", help="Ascending order (default descending)")
    sp.add_argument("--out", default=None, help="Output path (.md/.csv/.xlsx)")

    ip = task("income", "Income ranking/diagnostics/calendar/decomposition (dividend.*)")
    ip.add_argument("--top-n", type=int, default=20, help="Number of ranking rows")
    ip.add_argument("--grade", default=None, help="Rating filter (strong/mid/weak)")
    ip.add_argument("--industry", default=None, help="Industry filter")
    ip.add_argument("--min-yield", type=float, default=None, help="Minimum dividend yield (decimal)")
    ip.add_argument("--diagnose", default=None, help="Symbols to diagnose (comma-separated)")
    ip.add_argument("--calendar", nargs=2, metavar=("FROM", "TO"), default=None,
                    help="Dividend calendar range: YYYY-MM-DD YYYY-MM-DD")
    ip.add_argument("--decomp", default=None, help="Symbols for holding-return decomposition (comma-separated, <=10)")
    ip.add_argument("--years", type=int, default=5, choices=(3, 5, 10), help="Decomposition horizon in years")
    ip.add_argument("--out", default=None, help="Output directory (write_bundle + manifest.json)")

    xp = task("index", "Index valuation")
    xsub = xp.add_subparsers(dest="index_command", required=True)
    xt = xsub.add_parser("trend", help="PE/PB historical percentiles (index.trend)",
                         parents=[_common_flags(
                             argparse.ArgumentParser(add_help=False), top=False)])
    xt.add_argument("--keys", default=None, help="Index keys (comma-separated; defaults to the whole --group)")
    xt.add_argument("--group", default="broad",
                    choices=("broad", "industry", "dividend", "hk", "all"),
                    help="Default key group (hk=Hang Seng/Stock Connect group, 7 keys)")
    xt.add_argument("--window", default="5y", choices=("3y", "5y", "10y"))
    xt.add_argument("--out", default=None, help="Output path (.md/.csv/.xlsx)")

    cp = task("cbond", "Convertible-bond daily finished-document pipeline")
    csub = cp.add_subparsers(dest="cbond_command", required=True)
    cd = csub.add_parser("daily", help="Daily -> article -> figures pipeline",
                         parents=[_common_flags(
                             argparse.ArgumentParser(add_help=False), top=False)])
    cd.add_argument("--top-n", type=int, default=20)
    cd.add_argument("--no-article", action="store_true", help="Only emit the facts-pack summary, no article")
    cd.add_argument("--no-figures", action="store_true", help="Skip figure generation")
    cd.add_argument("--out", required=True, help="Output directory")

    tp = task("call", "Pass through a catalog function: wmshare call kline.query_bars sym=600519")
    tp.add_argument("target", help="Catalog function name (look up with cat.function)")
    tp.add_argument("params", nargs="*", help="Parameters as k=v (types normalized per catalog declaration)")
    tp.add_argument("--out", default=None, help="Output path (.md/.csv/.xlsx)")
    sp = task("search", "Offline search over catalog functions/facades/metric codes (no network, no credentials)")
    sp.add_argument("query", help="Keywords; full Chinese sentences fall back to bigram recall, split keywords are more precise (e.g. \"dividend history\")")
    sp.add_argument("--kind", default="all", choices=["all", "function", "metric", "api"],
                    help="Search kind (api=all friendly facades incl. composite surfaces; default all)")
    sp.add_argument("--limit", type=int, default=20, help="Maximum number of results (default 20)")

    setup_p = sub.add_parser("setup", help="Write credentials (same file and permissions as wmshare-mcp setup)")
    setup_p.add_argument("--api-key", help="Not recommended: leaks into shell history")
    setup_p.add_argument("--api-key-stdin", action="store_true",
                         help="Read the API Key v2 from stdin (recommended, single key)")
    setup_p.add_argument("--client-id")
    setup_p.add_argument("--client-secret", help="Not recommended: leaks into shell history")
    setup_p.add_argument("--client-secret-stdin", action="store_true",
                         help="Read the Client Secret from stdin (legacy key pair)")
    setup_p.add_argument("--market", default="cn")
    setup_p.add_argument("--credentials-path", default=None)

    sub.add_parser("doctor", help="Self-check credentials/catalog/client")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "setup":
            return _setup(args)
        if args.command == "doctor":
            from wmshare.mcp.cli import _doctor
            return _doctor(args)  # type: ignore[arg-type]
        if args.command is None:
            parser().print_help()
            return 0
        if args.command == "search":
            return _cmd_search(args)  # 离线发现入口：零网络、免凭证
        cli, source = _build_client(args)
        print(f"[wmshare] client: {source}", file=sys.stderr)
        handlers = {
            "screen": _cmd_screen, "income": _cmd_income,
            "index": _cmd_index, "cbond": _cmd_cbond, "call": _cmd_call,
        }
        return handlers[args.command](cli, args)
    except wmshare.WmshareError as e:
        print(f"[wmshare] {type(e).__name__} ({e.code}): {e}", file=sys.stderr)
        if e.code in _REGISTER_HINT_CODES:
            print(_REGISTER_HINT, file=sys.stderr)
        return 2
    except (ValueError, OSError) as e:
        print(f"[wmshare] {e}", file=sys.stderr)
        return 2


# ---- 客户端构造：--anonymous 强制免注册 → from_env（无凭据时内部自动走免注册） ----

def _build_client(args: argparse.Namespace) -> tuple[Any, str]:
    if args.anonymous:
        cli = wmshare.Client.anonymous(market=args.market)
        return cli, "public_pool (forced guest mode, ignoring configured credentials)"
    # 免注册回落只有 SDK 一条实现（2.7.0 的 CLI 曾自建回退分支：语义漂移，且绕过
    # WMSHARE_DISABLE_ANON）。这里只读结果，不复制判断。
    cli = wmshare.Client.from_env(market=args.market)
    if _is_public(cli):
        print("[wmshare] No credentials configured; using the free guest trial automatically "
              "(rate-limited by source network; sign up for a free account and configure credentials for an independent quota)",
              file=sys.stderr)
        return cli, "public_pool (automatic guest trial)"
    return cli, "credentials (own application credentials)"


def _is_public(cli: Any) -> bool:
    return getattr(cli, "auth_mode", "credentials") == "public_pool"


# ---- 动词实现 ----

def _cmd_screen(cli: Any, args: argparse.Namespace) -> int:
    from wmshare.api import _rows

    fields = [f.strip() for f in args.fields.split(",")] if args.fields else None
    if fields and _is_public(cli):
        print("[wmshare] Warning: guest access is active and the trial quota is shared across all guest users; "
              "wide fields projections can consume a lot on the first run and may exhaust the available quota "
              "(sign up for a free account and rerun if this matters)", file=sys.stderr)
    res = cli.screener.query(args.where, order=args.order, desc=not args.asc,
                             limit=args.limit, offset=args.offset, fields=fields,
                             normalize_last=not args.no_normalize_last)
    data = _unwrap(res) or {}
    rows = _rows(data.get("rows")) if isinstance(data, dict) else _rows(res)
    count = data.get("count") if isinstance(data, dict) else None
    if count is not None:
        print(f"Whole-market hits: {count} (showing first {len(rows)} rows)")
    return _emit(cli, res, args, title="Whole-market conditional screen")


def _cmd_income(cli: Any, args: argparse.Namespace) -> int:
    res = cli.dividend.rating(top_n=args.top_n, grade=args.grade,
                              industry=args.industry, min_yield=args.min_yield)
    if isinstance(res, dict) and res.get("ok") is False:
        print(f"[wmshare] Ranking not ready yet (materialized by cron at 16:50/19:40; retry later, do not recompute): "
              f"{json.dumps(res.get('meta') or {}, ensure_ascii=False)}", file=sys.stderr)
    reports: dict[str, Any] = {"rating.md": res}
    if args.diagnose:
        syms = [s.strip() for s in args.diagnose.split(",") if s.strip()]
        reports["diagnose.md"] = cli.dividend.diagnose(syms)
    if args.calendar:
        reports["calendar.md"] = cli.dividend.calendar(args.calendar[0], args.calendar[1])
    if args.decomp:
        syms = [s.strip() for s in args.decomp.split(",") if s.strip()]
        reports["decomp.md"] = cli.dividend.decomp(syms, years=args.years)
    if not args.out:
        _print_table(res, "Income ranking (dividend.rating)")
        return 0
    written = _export.write_bundle(reports, args.out)
    print(f"Wrote {len(written)} files -> {args.out} (including manifest.json)")
    return 0


def _cmd_index(cli: Any, args: argparse.Namespace) -> int:
    from wmshare.api import _rows

    keys = ([k.strip() for k in args.keys.split(",") if k.strip()]
            if args.keys else list(cli.index.universe_keys(args.group)))
    rows_out: list[dict] = []
    for key in keys:
        t = cli.index.trend(key, args.window)
        if isinstance(t, dict) and t.get("ok") is False:
            print(f"[wmshare] {key}: cache miss, retry later (values are not fabricated)", file=sys.stderr)
            continue
        data = _unwrap(t)
        if not isinstance(data, dict):
            continue
        points = _rows(data.get("points"))
        last = points[-1] if isinstance(points, list) and points else {}
        row: dict[str, Any] = {"key": key, "as_of": data.get("as_of")}
        row.update({k: data.get(k) for k in ("pe", "pb", "pe_pct", "pb_pct",
                                             "pe_pct_window", "pe_missing")})
        if isinstance(last, dict) and last.get("date"):
            row["last_date"] = last.get("date")
        rows_out.append(row)
    if not rows_out:
        print("[wmshare] No usable keys (all cache misses or not in the replay snapshot)", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(rows_out, ensure_ascii=False))
    return _emit(cli, rows_out, args,
                 title=f"Index valuation percentiles (window={args.window})")


def _cmd_cbond(cli: Any, args: argparse.Namespace) -> int:
    payload = cli.cbond.daily(top_n=args.top_n)
    cov = payload.get("coverage") or {}
    print(f"Snapshot date {payload.get('data_date')} · requests {cov.get('requests_made')}/"
          f"{cov.get('budget')} · passed gate {len(payload.get('top') or [])}")
    items: dict[str, Any] = {"facts.md": _facts_summary(payload)}
    if not args.no_article:
        art = cli.cbond.article(payload)
        items[f"day{payload.get('data_date')}_cb_article.md"] = art["source"]
        print(f"Article: {len(art['source'])} chars")
    if not args.no_figures:
        figs = cli.cbond.figures(payload, args.out)
        print(f"Figures: {len(figs)} ({', '.join(sorted(figs))})")
    written = _export.write_bundle(items, args.out)
    print(f"Wrote {len(written)} files -> {args.out} (including manifest.json)")
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    """离线检索目录函数/门面/指标码：cat.search 的 CLI 出口（零网络、免凭证）。"""
    cat = wmshare.load()
    rows = cat.search(args.query, kind=args.kind, limit=max(1, args.limit))
    if not rows:
        suggest = cat.search_suggest(args.query)
        tip = f"; try splitting into keywords (try: {' / '.join(suggest)})" if suggest \
            else "; try a more general term or split into multiple words (e.g. 'dividend history')"
        print(f"No hits: {args.query!r} (kind={args.kind}){tip}.")
        return 0
    heads = ["match", "kind", "name", "cn name", "domain/group", "scenario terms"]
    lines = ["| " + " | ".join(heads) + " |", "|" + "---|" * len(heads)]
    for r in rows:
        if r["kind"] == "metric":
            name, cn, dom = r["code"], r.get("cn", "") or "", "metric code"
        elif r["kind"] == "statement_field":
            # 4.31.0：财报科目段（中文名 ↔ 行键）；域列显示所属报表
            name = r.get("key") or r.get("id") or ""
            cn = r.get("cn", "") or ""
            dom = f"statement item · {r.get('statement', '')}"
        elif r["kind"] == "api":
            # 2026-12-25：friendly 门面段（组合面自此可被目录检索路由到）
            name = r["target"]
            cn = (r.get("cn", "") or "") + (" (composite API)" if r.get("composite") else "")
            dom = r.get("group", "") or ""
        else:
            name, cn = r["name"], r.get("cn", "") or ""
            dom = r.get("domain", "") or ""
        lines.append(f"| {r.get('matched', '')} | {r['kind']} | `{name}` | {cn} "
                     f"| {dom} | {', '.join(r.get('terms_hit') or [])} |")
    print(f"Search '{args.query}' ({len(rows)} rows, sorted by match quality):\n")
    print("\n".join(lines))
    print("\nCall entry points: `cli.<ns>.<method>()` (catalog contract `cat.function(name)`; "
          "friendly facade `cli.call` / MCP `wmshare_call`).")
    return 0


def _cmd_call(cli: Any, args: argparse.Namespace) -> int:
    from wmshare.errors import UsageError

    kv: dict[str, str] = {}
    for item in args.params:
        if "=" not in item:
            raise UsageError(f"Parameters must be in k=v form, got {item!r}", code="params")
        key, _, v = item.partition("=")
        kv[key.strip()] = v
    meta = wmshare.load().function(args.target)
    kwargs = _cast_params(meta.get("params") or [], kv)
    res = cli.call(args.target, **kwargs)
    if args.json:
        print(json.dumps(_j(res), ensure_ascii=False))
    return _emit(cli, res, args, title=args.target)


# ---- setup：复用 mcp.cli._setup（同一凭证文件、同一 0600 原子写） ----

def _setup(args: argparse.Namespace) -> int:
    from wmshare.mcp.cli import _setup as mcp_setup
    from wmshare.mcp.constants import MARKETS

    api_key_stdin = bool(getattr(args, "api_key_stdin", False))
    api_key_inline = getattr(args, "api_key", None)
    if api_key_stdin and api_key_inline:
        raise ValueError("--api-key-stdin and --api-key are mutually exclusive")
    if (api_key_stdin or api_key_inline) and (
            args.client_id or args.client_secret or args.client_secret_stdin):
        raise ValueError("--api-key-stdin/--api-key and client_id/client_secret credentials are mutually exclusive")
    if args.client_secret_stdin and args.client_secret:
        raise ValueError("--client-secret-stdin and --client-secret are mutually exclusive")
    market = args.market or "cn"
    if market not in MARKETS:
        raise ValueError(f"market must be one of {'/'.join(MARKETS)}")
    args.market = market
    return mcp_setup(args)  # type: ignore[arg-type]  # 字段与 mcp.cli 同名同义


# ---- 参数归一与输出 ----

def _cast_params(decl: list[dict], kv: dict[str, str]) -> dict[str, Any]:
    from wmshare.errors import UsageError

    types_by_name = {p["name"]: str(p.get("type") or "string").lower() for p in decl}
    unknown = sorted(set(kv) - set(types_by_name))
    if unknown:
        raise UsageError(f"Unknown parameters {unknown}; valid parameters for this function {sorted(types_by_name)}",
                         code="params")
    out: dict[str, Any] = {}
    for name, raw in kv.items():
        t = types_by_name[name]
        try:
            if t in ("array", "list"):
                # CLI 约定逗号分隔；空串/空白 = 空数组，不当作字面量字符串下发
                out[name] = [item.strip() for item in raw.split(",") if item.strip()]
            elif t in ("int", "integer", "long"):
                out[name] = int(raw)
            elif t in ("float", "number", "double", "decimal"):
                out[name] = float(raw)
            elif t in ("bool", "boolean"):
                out[name] = raw.strip().lower() in ("1", "true", "yes", "on")
            else:
                out[name] = raw
        except ValueError:
            raise UsageError(f"Parameter {name} should have type {t}, got {raw!r}",
                             code="params") from None
    return out


def _unwrap(res: Any) -> Any:
    if isinstance(res, dict) and {"ok", "data"} <= set(res):
        return res.get("data")
    return res


def _facts_summary(payload: dict[str, Any]) -> str:
    import pandas as pd

    pool = (payload.get("facts") or []) + (payload.get("derived") or [])
    rows = [{"id": f.get("id"), "metric": f.get("metric"),
             "value": f.get("value_text"), "unit": f.get("unit"),
             "as_of": f.get("as_of")} for f in pool]
    return _export.to_markdown(
        pd.DataFrame(rows),
        title=f"Convertible-bond facts pack ({payload.get('data_date')})",
        notes=["Facts merge two buckets: facts=headline, derived=derived; each value can be recomputed from sources"])


def _print_table(res: Any, title: str) -> None:
    print(_export.to_markdown(res, title=title, max_rows=20))


def _emit(cli: Any, res: Any, args: argparse.Namespace, *, title: str) -> int:
    """统一出口：--out 落盘；否则（未 --json 时）打印带口径的 Markdown 表。"""
    if args.out:
        path = _export.write(res, args.out, title=title)
        print(f"Wrote {path}")
        return 0
    if not args.json:
        _print_table(res, title)
    return 0


def _j(value: Any) -> Any:
    """DataFrame/行数组/信封 → 可 JSON 序列化（递归处理嵌套 DataFrame）。"""
    from wmshare.client import BatchResult

    if isinstance(value, BatchResult):
        return {k: _j(v) for k, v in value.results.items()}
    if isinstance(value, dict):
        return {str(k): _j(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_j(v) for v in value]
    to_records = getattr(value, "to_dict", None)
    if callable(to_records):
        try:
            return value.to_dict("records")
        except TypeError:
            pass
    return value


if __name__ == "__main__":
    raise SystemExit(main())
