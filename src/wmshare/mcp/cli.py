"""Command-line entry point for the local MCP server."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

import wmshare
from wmshare.mcp.constants import MARKETS


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        prog="wmshare-mcp",
        description="Local wmshare MCP server and setup/self-check tool",
    )
    result.add_argument("--check", action="store_true", help="Validate installation and tool registration, then exit")
    result.add_argument("--market", choices=MARKETS, help="Default market")
    result.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default="stdio",
        help="stdio=local subprocess (default); streamable-http=hosted mode (reverse proxy injects credentials)",
    )
    result.add_argument("--host", default="127.0.0.1", help="Hosted-mode listen address (should bind to loopback only)")
    result.add_argument("--port", type=int, default=8765, help="Hosted-mode listen port")
    result.add_argument("--stateless", action="store_true", help="Hosted mode: stateless server sessions, horizontally scalable across instances")
    result.add_argument(
        "--json-response", action="store_true", help="Hosted mode: POST JSON responses (avoids nginx SSE buffering)"
    )
    sub = result.add_subparsers(dest="command")
    setup_parser = sub.add_parser("setup", help="Securely write open-platform credentials")
    # 单 Key v2（推荐）：WMSHARE_API_KEY；旧版双 Key（--client-id + --client-secret-stdin）保持可用。
    setup_parser.add_argument("--api-key", help="Not recommended: leaks into shell history/process list")
    setup_parser.add_argument(
        "--api-key-stdin",
        action="store_true",
        help="Read the API Key v2 from stdin (recommended, single key)",
    )
    setup_parser.add_argument("--client-id")
    setup_parser.add_argument("--client-secret", help="Not recommended: leaks into shell history/process list")
    setup_parser.add_argument(
        "--client-secret-stdin",
        action="store_true",
        help="Read the Client Secret from stdin (legacy key pair)",
    )
    setup_parser.add_argument("--market", choices=MARKETS, default="cn")
    setup_parser.add_argument(
        "--credentials-path",
        help="Defaults to WMSHARE_CREDENTIALS or ~/.wmshare/credentials.env",
    )
    sub.add_parser("doctor", help="Check credentials, catalog, and market configuration")
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "setup":
            return _setup(args)
        if args.command == "doctor":
            return _doctor(args)
        if args.check:
            return _check(args)
        return _serve(args)
    except (ValueError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
              file=sys.stderr)
        return 2


def _serve(args: argparse.Namespace) -> int:
    from wmshare.mcp.core import MCPRuntime, credential_values
    from wmshare.mcp.server import build_server

    market = args.market or credential_values()["WMSHARE_MARKET"] or "cn"
    if args.transport == "stdio":
        server = build_server(MCPRuntime(market=market))
        server.run("stdio")
        return 0
    return _serve_http(args, market)


def _build_http_app(market: str, *, stateless: bool, json_response: bool) -> Any:
    """组装托管模式 ASGI app（可独立测试）：/healthz + 凭证中间件 + FastMCP。"""
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Mount, Route

    from wmshare.mcp.core import MCPRuntime, request_bearer, request_visitor_ip
    from wmshare.mcp.server import build_server

    runtime = MCPRuntime(market=market, credential_source="request")
    server = build_server(runtime, stateless_http=stateless, json_response=json_response)
    mcp_app = server.streamable_http_app()

    class CredentialMiddleware:
        """纯 ASGI：在本协程上下文设 contextvar，下游（FastMCP 处理器）直接可读。"""

        def __init__(self, app: Any) -> None:
            self.app = app

        async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
            if scope["type"] == "http":
                headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
                auth = headers.get("authorization", "")
                bearer = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
                request_bearer.set(bearer or None)
                request_visitor_ip.set(headers.get("x-wm-mcp-client-ip", "").strip() or None)
            await self.app(scope, receive, send)

    async def healthz(request: Any) -> JSONResponse:  # 探针：进程与目录自检，不触网
        import wmshare as _w

        return JSONResponse(
            {"ok": True, "version": _w.__version__, "transport": "streamable-http",
             "credential_source": "request", "market": market}
        )

    def _propagate_lifespan(_app: Any) -> Any:  # Mount(app=纯 ASGI 包装) 不传播子应用 lifespan
        return mcp_app.router.lifespan_context(mcp_app)

    return Starlette(
        routes=[
            Route("/healthz", healthz, methods=["GET"]),
            Mount("/", app=CredentialMiddleware(mcp_app)),
        ],
        # session manager 必须显式接到根 app（否则首个请求即 "Task group is not initialized"）
        lifespan=_propagate_lifespan,  # type: ignore[arg-type]
    )


def _serve_http(args: argparse.Namespace, market: str) -> int:
    """官方托管模式：streamable-http sidecar（只绑回环，随 winmale 伴生托管）。

    反代（winmale /v1/mcp）负责：有 Bearer 时校验 MCP Token 并归属到应用；
    无 Bearer 时按访客 IP 签出 X-WM-MCP-Client-IP 透传，本进程走匿名公共池，
    由数据接口沿用现有公共池规则（按来源 IP 限流/计量/封禁），不新增配额体系。
    Bearer 与访客标识都只在本进程内存流转，不落盘不进日志。
    """
    import uvicorn

    root = _build_http_app(market, stateless=args.stateless, json_response=args.json_response)
    uvicorn.run(root, host=args.host, port=args.port, log_level="info")
    return 0


def _check(args: argparse.Namespace) -> int:
    from wmshare.mcp.constants import TOOL_NAMES
    from wmshare.mcp.core import MCPRuntime, credential_status, credential_values
    from wmshare.mcp.server import build_server

    wmshare.load()
    market = args.market or credential_values()["WMSHARE_MARKET"] or "cn"
    server = build_server(MCPRuntime(market=market))

    async def listed() -> list[str]:
        response = await server.list_tools()
        return [item.name for item in response]

    names = asyncio.run(listed())
    if set(names) != set(TOOL_NAMES):
        missing = sorted(set(TOOL_NAMES) - set(names))
        extra = sorted(set(names) - set(TOOL_NAMES))
        raise RuntimeError(f"MCP tools do not match the contract: missing={missing} extra={extra}")
    payload: dict[str, Any] = {
        "ok": True,
        "version": wmshare.__version__,
        "python": sys.version.split()[0],
        "market": market,
        "tools": sorted(names),
        "credentials_configured": bool(credential_status()["configured"]),
    }
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0


def _doctor(args: argparse.Namespace) -> int:
    from wmshare.client import Client
    from wmshare.mcp.core import credential_status, credential_values

    creds = credential_status()
    market = args.market or credential_values()["WMSHARE_MARKET"] or "cn"
    if market not in MARKETS:
        raise ValueError(f"WMSHARE_MARKET must be one of {'/'.join(MARKETS)}, got {market!r}")
    catalog = wmshare.load().stats()
    client_ok = True
    client_error: str | None = None
    if creds["configured"]:
        try:
            Client.from_env(market=market)
        except Exception as exc:
            client_ok = False
            client_error = str(exc)
    ok = bool(creds.get("configured") and client_ok)
    payload: dict[str, Any] = {
        "ok": ok,
        "version": wmshare.__version__,
        "python": sys.version.split()[0],
        "market": market,
        "credentials": {
            "has_api_key": bool(creds.get("has_api_key")),
            "has_client_id": bool(creds.get("has_client_id")),
            "has_client_secret": bool(creds.get("has_client_secret")),
            "configured": bool(creds.get("configured")),
            "credential_mode": creds.get("credential_mode", ""),
            "api_key_hint": creds.get("api_key_hint", ""),
        },
        "credential_path": creds["credential_path"],
        "catalog": catalog,
        "client_constructed": client_ok,
        "client_error": client_error,
    }
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0 if ok else 1


def _setup(args: argparse.Namespace) -> int:
    api_key_stdin = bool(getattr(args, "api_key_stdin", False))
    api_key_inline = getattr(args, "api_key", None)
    has_client_flags = bool(args.client_id) or bool(args.client_secret) or bool(args.client_secret_stdin)
    drop_keys: tuple[str, ...]
    if api_key_stdin or api_key_inline:
        if api_key_stdin and api_key_inline:
            raise ValueError("--api-key-stdin and --api-key are mutually exclusive")
        if has_client_flags:
            raise ValueError("--api-key-stdin/--api-key and client_id/client_secret credentials are mutually exclusive")
        api_key = api_key_inline if api_key_inline else sys.stdin.readline().strip()
        if not api_key.strip():
            raise ValueError("api_key cannot be empty")
        updates = {
            "WMSHARE_API_KEY": api_key.strip(),
            "WMSHARE_MARKET": args.market,
        }
        drop_keys = ("WMSHARE_CLIENT_ID", "WMSHARE_CLIENT_SECRET")
    else:
        if args.client_secret_stdin and args.client_secret:
            raise ValueError("--client-secret-stdin and --client-secret are mutually exclusive")
        if not args.client_secret_stdin and not args.client_secret:
            raise ValueError("client_secret is required: --client-secret-stdin is recommended")
        client_secret = args.client_secret
        if args.client_secret_stdin:
            client_secret = sys.stdin.readline().strip()
        if not (args.client_id or "").strip() or not client_secret:
            raise ValueError("client_id and client_secret cannot be empty")
        updates = {
            "WMSHARE_CLIENT_ID": args.client_id.strip(),
            "WMSHARE_CLIENT_SECRET": client_secret.strip(),
            "WMSHARE_MARKET": args.market,
        }
        drop_keys = ("WMSHARE_API_KEY",)
    path = Path(
        args.credentials_path
        or os.getenv("WMSHARE_CREDENTIALS")
        or "~/.wmshare/credentials.env"
    ).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, str] = {}
    order: list[str] = []
    comments: list[str] = []
    if path.is_file():
        for raw in path.read_text(encoding="utf-8").splitlines():
            clean = raw.strip().removeprefix("export ").strip()
            if not clean or clean.startswith("#"):
                comments.append(raw)
                continue
            if "=" not in clean:
                comments.append(raw)
                continue
            key, _, value = clean.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key in drop_keys:
                continue
            if key in ("WMSHARE_API_KEY", "WMSHARE_CLIENT_ID", "WMSHARE_CLIENT_SECRET", "WMSHARE_MARKET"):
                if key not in order:
                    order.append(key)
                existing[key] = value
            else:
                if key not in order:
                    order.append(key)
                existing[key] = raw
    for key, value in updates.items():
        if key not in order:
            order.append(key)
        existing[key] = value
    lines = list(comments)
    for key in order:
        raw_value = existing[key]
        if key in updates:
            lines.append(f"{key}={raw_value}")
        else:
            lines.append(raw_value)
    content = "\n".join(lines).rstrip() + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    print(json.dumps({
        "ok": True,
        "path": str(path),
        "market": args.market,
        "credential_written": True,
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
