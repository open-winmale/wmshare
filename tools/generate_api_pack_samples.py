#!/usr/bin/env python3
"""对真实网关逐接口拍摄响应样本 → docs/api_pack_samples.json。

消费方：build_api_pack 把样本合并进 api_pack 条目的 ``sample`` 字段，开放平台
接口文档站的「示例响应」优先展示真实拍摄（演示快照降级为离线兜底）——用户在
页面看到的响应与点「在线测试」会得到的响应同源。

- 凭证：``Client.from_env()``（~/.wmshare/credentials.env / WMSHARE_*），
  无凭证时自动走免注册免费试用（按来源网络限流）；维护者联网运行。
- 参数：复用 gen_api_docs 的示例参数表（与页面「示例参数」、test payload 一致）；
  先用完整示例参数，失败回落最小必填参数。
- 断点续拍：已有样本文件里 result 非空的 key 跳过（``--force`` 全量重拍）；
  ``--reshoot`` 定向重拍已拍键（G6 债务销账：旧样本 nil 缺列/口径过期时刷新指定面，
  与 ``--only`` 同为子串匹配，命中且已拍的键替换旧样本并重计 EC）。
- 孤儿剪枝：加载时自动剔除 key 已不在当前 pack 的残留样本（接口按
  COMPATIBILITY §3.5 移除后旧样本不得续命；validate_examples E8 同口径）；
  ``--prune`` 只剪枝回写文件，不联网零 EC（与 ``--force`` 互斥）。
- 成本：每次调用真实计 EC（汇总写 provenance.total_ec）；逐条间隔 0.3s 防 429。

用法：.venv/bin/python tools/generate_api_pack_samples.py [--force] [--only key subs] [--reshoot key subs] [--prune]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

from gen_api_docs import (  # noqa: E402
    API_PACK_OUT,
    API_PACK_SAMPLES,
    SAMPLE_ROW_CAP,
    SAMPLE_TEXT_CAP,
    _attempt_kwargs_list,
    _json_safe,
)

from wmshare.client import Client  # noqa: E402

CALL_GAP_SEC = 0.3


def _detect_sandbox_failure(err_text: str) -> str | None:
    """识别标准计算沙箱策略拒绝或算力超限错误，避免不可用接口静默过检。"""
    low = (err_text or "").lower()
    if "policy_denied" in low or "策略拒绝" in err_text:
        return "policy_denied"
    if "execution calculation limit exceeded" in low or "xs-vm fuel" in low:
        return "calc_limit_exceeded"
    return None


def shape_fp(iface: dict) -> str:
    """声明形状指纹（name+type 排序序化后 sha1 前 12 位）。

    拍摄时定格「当时目录的返回形状」；validate_examples 比对当前形状——
    漂移即样本过期（字段改名/增删后旧样本还在展示旧键，正是 4.19.0
    board.highlow 站点 v1 样本事故的形态）。desc/unit 措辞变更不算漂移。
    """
    r = iface.get("returns") or {}
    payload = json.dumps({
        "kind": r.get("kind"),
        "fields": sorted([f.get("name"), f.get("type")] for f in r.get("fields") or []),
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def build_client(market: str = "cn") -> tuple[Client, str]:
    """from_env：有凭证用维护者自己的应用，无凭证走免注册访问（auth_mode 判别来源）。"""
    cli = Client.from_env(market=market)
    return cli, ("anonymous" if cli.auth_mode == "public_pool" else "maintainer")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="忽略已有样本全量重拍")
    ap.add_argument("--only", action="append", default=[],
                    help="只拍 key 含该子串的接口（可多次）")
    ap.add_argument("--reshoot", action="append", default=[],
                    help="定向重拍已拍键（子串匹配，可多次；替换旧样本重计 EC）")
    ap.add_argument("--backfill-fp", action="store_true",
                    help="离线结构复核回填 shape_fp（零 EC；与 --force 互斥）")
    ap.add_argument("--prune", action="store_true",
                    help="只按当前 pack 剪掉孤儿样本并回写文件（不联网零 EC；与 --force 互斥）")
    ap.add_argument("--strict-sandbox", action="store_true",
                    help="若存在沙箱拒绝/算力超限接口（sandbox_ready=false）返回非零退出码")
    args = ap.parse_args()
    if args.prune and args.force:
        ap.error("--prune 与 --force 互斥（force 丢弃存量，无从剪枝）")
    if args.backfill_fp and (args.force or args.prune):
        ap.error("--backfill-fp 与 --force/--prune 互斥（独立离线回写）")

    pack = json.loads(API_PACK_OUT.read_text(encoding="utf-8"))
    ifaces = [i for n in pack["namespaces"]
              for i in (*n["interfaces"], *n["composites"])]

    prev: dict = {}
    if API_PACK_SAMPLES.is_file() and not args.force:
        prev = json.loads(API_PACK_SAMPLES.read_text(encoding="utf-8"))
    prev_map = {s["key"]: s for s in prev.get("samples") or []}
    # 孤儿剪枝：接口已从合同移除（COMPATIBILITY §3.5）后，旧样本不得随续拍
    # 永久续命——key 不在当前 pack 即孤儿（validate_examples E8 同口径），
    # 否则站点会拿残留样本给已下线接口当「示例响应」。
    orphans = sorted(set(prev_map) - {i["key"] for i in ifaces})
    for k in orphans:
        del prev_map[k]
    if orphans:
        print(f"[samples] pruned {len(orphans)} orphan key(s) not in pack: "
              + ", ".join(orphans))
    # 续拍语义：只保留上次成功的（result 键存在，值可以是 None=标的真实无数据）；
    # 上次 error 的无条件重试
    samples = [s for s in prev_map.values() if "result" in s]
    if args.reshoot:
        # 定向重拍：先摘掉命中键的旧样本（重拍成功后按新样本入账；失败按 error 重试语义）
        samples = [s for s in samples
                   if not any(pat in s["key"] for pat in args.reshoot)]
    done = {s["key"] for s in samples}
    total_ec = float(prev.get("provenance", {}).get("total_ec") or 0)
    # 存量样本回填捕获日（文件级 provenance 即其拍摄日）；shape_fp 不回填——
    # 无 fp = legacy 样本，validate_examples 单独标记「待重拍升级」，不得伪造
    prev_date = prev.get("provenance", {}).get("captured_at") or ""
    for s in samples:
        if not s.get("captured_at"):
            s["captured_at"] = prev_date

    if args.backfill_fp:
        # 离线结构复核回填 shape_fp（零 EC）：样本键集与当前声明双向一致
        # （声明必填⊆样本键⊆声明全集，嵌套一层下探）才回填——不是伪造 fp，
        # 是「该样本与当前声明结构一致」的程序化取证；不一致者保持 legacy
        # （validate_examples E5 继续 counts），定性后走定向重拍。
        # （此前注释「shape_fp 不回填不得伪造」针对的是无取证盲回填。）
        entry_map = {i["key"]: i for i in ifaces}

        def _matches(res, fields):
            declared = [f for f in fields if isinstance(f, dict) and f.get("name")]
            all_names = {f["name"] for f in declared}
            req = {f["name"] for f in declared if not f.get("optional")}
            chunks = res if isinstance(res, list) else [res]
            if isinstance(res, list) and not res:
                return False
            for ch in chunks:
                if not isinstance(ch, dict):
                    return False
                k = set(ch.keys())
                if not k or not req <= k or not k <= all_names:
                    return False
            for f in declared:
                items = f.get("items")
                sub = items.get("fields") if isinstance(items, dict) else None
                if not sub:
                    continue
                sub_all = {x["name"] for x in sub if isinstance(x, dict) and x.get("name")}
                sub_req = {x["name"] for x in sub if isinstance(x, dict)
                           and x.get("name") and not x.get("optional")}
                vals = (res.get(f["name"]) if isinstance(res, dict) else None)
                vals = vals if isinstance(vals, list) else [vals]
                for ch in vals:
                    if not isinstance(ch, dict):
                        continue
                    ck = set(ch.keys())
                    if not sub_req <= ck or not ck <= sub_all:
                        return False
            return True

        filled = 0
        kept_legacy = []
        for smp in prev_map.values():
            if smp.get("shape_fp") or "result" not in smp:
                continue
            iface = entry_map.get(smp["key"])
            if not iface:
                continue
            if _matches(smp.get("result"), (iface.get("returns") or {}).get("fields") or []):
                smp["shape_fp"] = shape_fp(iface)
                filled += 1
            else:
                kept_legacy.append(smp["key"])
        entries = list(prev_map.values())
        ok = sum(1 for x in entries if "result" in x)
        doc = {
            "schema_version": 1,
            "generated_by": "tools/generate_api_pack_samples.py",
            "provenance": {
                "credentials": prev.get("provenance", {}).get("credentials", "maintainer"),
                "captured_at": prev.get("provenance", {}).get("captured_at", ""),
                "ok": ok,
                "total": len(entries),
                "total_ec": prev.get("provenance", {}).get("total_ec", 0),
                "note": "shape_fp 经 --backfill-fp 离线结构复核回填（零 EC）",
            },
            "samples": entries,
        }
        API_PACK_SAMPLES.write_text(
            json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"[backfill-fp] 回填 {filled} 个；保持 legacy {len(kept_legacy)} 个"
              + (": " + ", ".join(sorted(kept_legacy)) if kept_legacy else ""))
        return 0

    if args.prune:
        # 只回写剪枝结果（不联网零 EC）：ok/total 按现存条目重算；total_ec 是
        # 历史累计花费不回退；error 条目原样保留（下轮续拍无条件重试）。
        entries = list(prev_map.values())
        ok = sum(1 for s in entries if "result" in s)
        doc = {
            "schema_version": 1,
            "generated_by": "tools/generate_api_pack_samples.py",
            "provenance": {
                "captured_at": prev_date or time.strftime("%Y-%m-%d"),
                "credentials": prev.get("provenance", {}).get("credentials", "unknown"),
                "total_ec": total_ec,
                "ok": ok,
                "total": len(entries),
                "sandbox_blocked": sum(
                    1 for s in entries if s.get("sandbox_ready") is False),
            },
            "samples": entries,
        }
        API_PACK_SAMPLES.write_text(
            json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
        print(f"[samples] prune-only wrote {API_PACK_SAMPLES.relative_to(Path.cwd())}: "
              f"{ok}/{len(entries)} ok, total_ec={total_ec:.0f}")
        return 0

    cli, cred = build_client()
    cli_hk, _ = build_client(market="hk")
    cli_us, _ = build_client(market="us")
    # namespace → 采样客户端。intl 横跨港美两面：老六个是港股面（CCASS/股东/
    # 评级/预测/沽空/发行），新六个是美股面（SEC 申报/13F）——按 namespace 一刀切
    # 会把美股面发成 market=hk、必报 MARKET_MISMATCH。美股面用 `_market` 标注识别。
    from _introspect import METHOD_EXAMPLE_VALUES as _MEV
    by_market = {"cn": cli, "hk": cli_hk, "us": cli_us}
    print(f"[samples] client={cred} base={cli.base_url} "
          f"interfaces={len(ifaces)} already={len(done)}")

    for i in ifaces:
        key = i["key"]
        reshoot = bool(args.reshoot) and any(pat in key for pat in args.reshoot)
        if key in done and not reshoot:
            continue
        if (args.only and not any(pat in key for pat in args.only)) and not reshoot:
            continue
        if not i["docs_visible"] and not i.get("page") and not args.force:
            continue  # 完全隐藏的接口不成页（变体会出现在宿主变体表，要拍）

        ns, method = i["ns"], i["method"]
        # 采样客户端：方法级 `_market` 标注优先（美股披露面没有 symbol 参数，
        # 拿不到形态线索）；其次 intl 默认港股市面；其余用 cn 会话。
        _hint = (_MEV.get((ns, method)) or {}).get("_market")
        if _hint in by_market:
            use_cli = by_market[_hint]
        else:
            use_cli = cli_hk if ns == "intl" else cli
        fn = getattr(getattr(use_cli, ns), method, None)
        if fn is None:
            samples.append({"key": key, "error": "facade absent"})
            continue

        from types import SimpleNamespace
        params = [SimpleNamespace(name=p["name"], required=p["required"])
                  for p in i["params"]]
        got = None
        for kw in _attempt_kwargs_list(ns, method, params):
            # etf 九视图必须场内 ETF 代码；茅台不是 ETF（NOT_ETF 拒）
            if ns == "etf":
                kw = {**kw, "symbol": "510300"}
            try:
                result = fn(**kw)
                ec = float(getattr(use_cli, "last_ec_cost", 0) or 0)
                # result=None 是合法真实响应（标的在该面无数据），照常入样本
                got = {"key": key, "kwargs": kw, "ec": ec,
                       "captured_at": time.strftime("%Y-%m-%d"),
                       "shape_fp": shape_fp(i),
                       "result": _json_safe(result, row_cap=SAMPLE_ROW_CAP,
                                            text_cap=SAMPLE_TEXT_CAP)}
                total_ec += ec
                break
            except Exception as e:  # 换下一组参数；两组都失败记 error
                last_err = f"{type(e).__name__}: {e}"
        if got is None:
            got = {"key": key, "error": last_err}
            sb_reason = _detect_sandbox_failure(last_err)
            if sb_reason:
                got["sandbox_ready"] = False
                got["sandbox_reason"] = sb_reason
        samples.append(got)
        if "result" in got:
            status = "ok"
        elif got.get("sandbox_ready") is False:
            status = f"SANDBOX_FAIL({got.get('sandbox_reason')}): {got.get('error', '')[:80]}"
        else:
            status = f"error: {got.get('error', '')[:80]}"
        print(f"[samples] {key:<40} {status}  ec={got.get('ec', '—')}")
        time.sleep(CALL_GAP_SEC)

    # ---- 特殊重试：参数依赖前置结果或客户端构造差异的接口 ----
    # 常规两轮参数都失败的，按接口语义解析出真实参数再试一次；仍失败则如实留 error。
    def _special_retry() -> None:
        nonlocal total_ec
        pending = [s for s in samples if "result" not in s]
        if not pending:
            return
        lazy: dict[str, Client] = {}

        def client_of(kind: str) -> Client:
            if kind not in lazy:
                kw = {"max_limit": None} if kind == "nolimit" \
                    else {"validate": False} if kind == "novalidate" else {}
                lazy[kind] = Client.from_env(**kw)
            return lazy[kind]

        for s in pending:
            key = s["key"]
            try:
                if key == "backtest.run":  # 全历史回测超过默认 max_limit=500
                    cli2 = client_of("nolimit")
                    kw = {"symbol": "600519"}
                    r = cli2.backtest.run(**kw)
                elif key == "statements.ops":  # 域参数机器推不出（白名单语义）
                    cli2 = client_of("nolimit")
                    r = cli2.statements.ops("600497", "ops.reserves")
                    kw = {"symbol": "600497", "domain": "ops.reserves"}
                elif key == "etf.nav":  # 真实上游值触发量级守护 → 关校验取原始值
                    cli2 = client_of("novalidate")
                    r = cli2.etf.nav(symbol="510300")
                    kw = {"symbol": "510300"}
                elif key == "cbond.article":  # payload = cbond.daily 的完整产出
                    cli2 = client_of("nolimit")
                    payload = cli2.cbond.daily()
                    r = cli2.cbond.article(payload)
                    kw = {"payload": "<cbond.daily() 产出>"}
                elif key == "cbond.figures":
                    import tempfile
                    cli2 = client_of("nolimit")
                    payload = cli2.cbond.daily()
                    out_dir = tempfile.mkdtemp(prefix="wmshare-figures-")
                    r = cli2.cbond.figures(payload, out_dir)
                    kw = {"payload": "<cbond.daily() 产出>", "out_dir": out_dir}
                elif key in ("pdf_doc.find_by_url", "pdf_doc.find_by_key"):
                    # search 输出可能含超巨型 PDF 行（守护会拒 text_chars 超限行），
                    # 搜索本身用关校验客户端；逐行试定位到成功
                    cli2 = client_of("novalidate")
                    rows = cli2.pdf_doc.search(limit=5)
                    records = (rows.to_dict("records") if hasattr(rows, "to_dict")
                               else list(rows))
                    r = None
                    for row in records:
                        try:
                            if key == "pdf_doc.find_by_url":
                                r = cli2.pdf_doc.find_by_url(row["url"])
                            else:
                                r = cli2.pdf_doc.find_by_key(row["file_key"])
                            break
                        except Exception:
                            continue
                    if r is None:
                        raise RuntimeError("search 前 5 行均定位失败")
                    kw = {("url" if key.endswith("url") else "file_key"):
                          "<pdf_doc.search 行字段>"}
                else:
                    continue
                ec = float(getattr(cli2, "last_ec_cost", 0) or 0)
                total_ec += ec
                iface = next((x for n2 in pack["namespaces"]
                              for x in (*n2["interfaces"], *n2["composites"])
                              if x["key"] == key), {})
                s.clear()
                s.update({"key": key, "kwargs": kw, "ec": ec,
                          "captured_at": time.strftime("%Y-%m-%d"),
                          "shape_fp": shape_fp(iface),
                          "result": _json_safe(r, row_cap=SAMPLE_ROW_CAP,
                                               text_cap=SAMPLE_TEXT_CAP)})
                print(f"[samples] {key:<40} ok(special)  ec={ec}")
                time.sleep(CALL_GAP_SEC)
            except Exception as e:
                s["error"] = f"{type(e).__name__}: {e}"[:160]
                sb_reason = _detect_sandbox_failure(s["error"])
                if sb_reason:
                    s["sandbox_ready"] = False
                    s["sandbox_reason"] = sb_reason
                print(f"[samples] {key:<40} error(special): {s['error'][:70]}")

    _special_retry()

    ok = sum(1 for s in samples if "result" in s)
    sandbox_blocked = [s for s in samples if s.get("sandbox_ready") is False]
    doc = {
        "schema_version": 1,
        "generated_by": "tools/generate_api_pack_samples.py",
        "provenance": {
            "captured_at": time.strftime("%Y-%m-%d"),
            "credentials": cred,
            "total_ec": total_ec,
            "ok": ok,
            "total": len(samples),
            "sandbox_blocked": len(sandbox_blocked),
        },
        "samples": samples,
    }
    API_PACK_SAMPLES.write_text(
        json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    print(f"[samples] wrote {API_PACK_SAMPLES.relative_to(Path.cwd())}: "
          f"{ok}/{len(samples)} ok, total_ec={total_ec:.0f}")
    if sandbox_blocked:
        print(
            f"[samples] WARNING: {len(sandbox_blocked)} interface(s) failed sandbox check "
            f"(marked sandbox_ready=false): "
            + ", ".join(f"{s['key']}({s.get('sandbox_reason')})" for s in sandbox_blocked),
            file=sys.stderr,
        )
        if args.strict_sandbox:
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
