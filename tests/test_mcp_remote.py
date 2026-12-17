"""托管 MCP（streamable-http）的行为契约：凭证注入、匿名公共池、LRU 缓存、错误分支。

本地 stdio 路径的回归由 test_mcp_apis.py 覆盖；这里只测托管面——
有 Bearer 用 MCP Token 归属应用；无 Bearer 需带网关注入的访客标识并走匿名公共池
（_public_pool，与匿名 SDK / SkillHub 同一套规则）；客户端按凭证/访客指纹 LRU 键控；
/healthz 与 MCP 端点在无会话态下可用。
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from starlette.testclient import TestClient

import wmshare
from wmshare.errors import AuthError
from wmshare.mcp import core as mcp_core
from wmshare.mcp.cli import _build_http_app
from wmshare.mcp.core import MCPRuntime, request_bearer


class _StubClient:
    """离线桩：只验证构造参数与实例身份，不触网。"""

    instances: list["_StubClient"] = []

    def __init__(self, base_url=None, client_id=None, client_secret=None, market="cn",
                 _public_pool: bool = False, **_: Any):
        self.base_url = base_url
        self.client_id = client_id
        self.client_secret = client_secret
        self.market = market
        self._public_pool = _public_pool
        self.session = SimpleNamespace(headers={})
        _StubClient.instances.append(self)


@pytest.fixture(autouse=True)
def _reset_state():
    _StubClient.instances.clear()
    request_bearer.set(None)
    mcp_core.request_visitor_ip.set(None)
    yield
    request_bearer.set(None)
    mcp_core.request_visitor_ip.set(None)


def test_request_mode_missing_bearer_requires_signed_visitor_ip():
    """无 Bearer 不能裸落公共池：缺网关注入的访客标识时显式报错，不触网。"""
    rt = MCPRuntime(credential_source="request")
    with pytest.raises(AuthError) as exc:
        rt.client()
    assert exc.value.code == "visitor_ip_missing"


def test_request_mode_missing_bearer_uses_public_pool_with_visitor(monkeypatch):
    """无 Bearer 且带网关签名访客标识：走 _public_pool，并把标识原样透传给数据接口。"""
    monkeypatch.setattr(mcp_core, "Client", _StubClient)
    rt = MCPRuntime(credential_source="request")
    mcp_core.request_visitor_ip.set("203.0.113.9|signed")
    c = rt.client()
    assert c._public_pool is True
    assert c.client_id is None and c.client_secret is None
    assert c.session.headers["X-WM-MCP-Client-IP"] == "203.0.113.9|signed"
    assert rt.client() is c  # 同访客标识命中缓存

    mcp_core.request_visitor_ip.set("198.51.100.7|other")
    c2 = rt.client()
    assert c2 is not c and c2._public_pool is True
    assert c2.session.headers["X-WM-MCP-Client-IP"] == "198.51.100.7|other"


def test_request_mode_clients_cached_by_fingerprint(monkeypatch):
    """同凭证复用同一客户端；不同凭证各自缓存（LRU 键=市场+指纹）。"""
    monkeypatch.setattr(mcp_core, "Client", _StubClient)
    rt = MCPRuntime(credential_source="request")

    request_bearer.set("tok_a")
    c1 = rt.client()
    c2 = rt.client()
    assert c1 is c2  # 同 token 指纹命中缓存
    assert c1.client_id is None and c1.market == "cn"
    assert c1._public_pool is False

    request_bearer.set("tok_b")
    c3 = rt.client()
    assert c3 is not c1 and c3.client_id is None

    request_bearer.set("tok_a")
    assert rt.client() is c1  # 指纹键控：A/B 来回切换互不串号
    assert len(_StubClient.instances) == 2


def test_request_mode_reads_base_url_env(monkeypatch):
    """托管部署靠 WMSHARE_BASE_URL 指到 test-api（缺省保持 Client 默认 prod base）。"""
    monkeypatch.setattr(mcp_core, "Client", _StubClient)
    monkeypatch.delenv("WMSHARE_BASE_URL", raising=False)
    monkeypatch.delenv("OPEN_PLATFORM_BASE_URL", raising=False)

    request_bearer.set("tok_default")
    assert MCPRuntime(credential_source="request").client().base_url is None

    monkeypatch.setenv("WMSHARE_BASE_URL", "https://test-api.winmale.com")
    request_bearer.set("tok_test")
    assert MCPRuntime(credential_source="request").client().base_url == "https://test-api.winmale.com"


def test_real_client_accepts_injected_access_token():
    """D-1 回归缺口：注入 access_token 的真实 Client 构造不得被「缺少凭证」拦截。"""
    from wmshare.client import Client
    from wmshare.errors import UsageError

    client = Client(access_token="tok_injected", market="cn")
    assert client._get_token() == "tok_injected"
    with pytest.raises(UsageError):
        Client(access_token="", market="cn")


def test_env_mode_keying_unchanged(monkeypatch):
    """本地 stdio 路径回归：按市场缓存、from_env 构造，行为不变。"""
    monkeypatch.setattr(
        mcp_core.Client, "from_env", classmethod(lambda cls, market="cn": _StubClient(market=market))
    )
    rt = MCPRuntime()
    assert rt.client() is rt.client()
    assert len(_StubClient.instances) == 1


def _rpc(method: str, params: dict | None = None, id_: int = 1) -> dict:
    payload: dict[str, Any] = {"jsonrpc": "2.0", "id": id_, "method": method}
    if params is not None:
        payload["params"] = params
    return payload


def test_http_app_healthz_and_missing_cred_tool_call():
    """/healthz 探针可用；stateless 端点 tools/call 在无凭证时返回显式错误信封。"""
    app = _build_http_app("cn", stateless=True, json_response=True)
    # Host 必须带端口：FastMCP 对 localhost 自动开 DNS-rebinding 防护（白名单 127.0.0.1:*），
    # 不带端口被 421；with 形式触发 lifespan（FastMCP streamable session manager 必须）
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        res = client.get("/healthz")
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is True and body["version"] == wmshare.__version__
        assert body["credential_source"] == "request"

        init = client.post(
            "/mcp",
            json=_rpc(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "contract-test", "version": "0"},
                },
            ),
            headers={"Accept": "application/json, text/event-stream"},
        )
        assert init.status_code == 200
        assert "serverInfo" in json.dumps(init.json())

        call = client.post(
            "/mcp",
            json=_rpc("tools/call", {"name": "wmshare_status", "arguments": {}}),
            headers={"Accept": "application/json, text/event-stream"},
        )
        assert call.status_code == 200
        status_text = json.dumps(call.json())
        # status 在托管模式如实反映「本次请求」凭证状态，绝不把服务器 env 凭证报给用户
        assert '"configured": false' in status_text
        assert '"source": "request"' in status_text

        # 无 Bearer 且无网关签名访客标识：显式错误信封，绝不裸落公共池/触网
        data_call = client.post(
            "/mcp",
            json=_rpc(
                "tools/call",
                {"name": "wmshare_call", "arguments": {"target": "kline.snapshot",
                                                       "arguments": {"symbol": "600519"},
                                                       "mode": "api"}},
            ),
            headers={"Accept": "application/json, text/event-stream"},
        )
        assert data_call.status_code == 200
        assert "visitor_ip_missing" in json.dumps(data_call.json())


def test_http_app_anonymous_visitor_header_reaches_public_pool_client(monkeypatch):
    """带网关签名访客标识的匿名 tools/call：构造 _public_pool 客户端并透传标识（桩不触网）。"""
    monkeypatch.setattr(mcp_core, "Client", _StubClient)
    app = _build_http_app("cn", stateless=True, json_response=True)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        res = client.post(
            "/mcp",
            json=_rpc(
                "tools/call",
                {"name": "wmshare_call", "arguments": {"target": "kline.snapshot",
                                                       "arguments": {"symbol": "600519"},
                                                       "mode": "api"}},
            ),
            headers={
                "Accept": "application/json, text/event-stream",
                "X-WM-MCP-Client-IP": "203.0.113.9|signed",
            },
        )
        assert res.status_code == 200
    assert _StubClient.instances, "匿名工具调用应构造公共池客户端"
    c = _StubClient.instances[-1]
    assert c._public_pool is True
    assert c.session.headers["X-WM-MCP-Client-IP"] == "203.0.113.9|signed"


def test_http_app_tools_list_matches_contract():
    """目录自检：托管端点 tools 列表与 TOOL_NAMES 合同一致（与 stdio 同源）。"""
    from wmshare.mcp.constants import TOOL_NAMES

    app = _build_http_app("cn", stateless=True, json_response=True)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        res = client.post(
            "/mcp",
            json=_rpc("tools/list"),
            headers={"Accept": "application/json, text/event-stream"},
        )
        assert res.status_code == 200
        names = {t["name"] for t in res.json()["result"]["tools"]}
        assert names == set(TOOL_NAMES)


def test_http_app_honors_bearer_header_per_request():
    """CredentialMiddleware：Authorization: Bearer 注入 request context；非 Bearer 视为无凭证。"""
    app = _build_http_app("cn", stateless=True, json_response=True)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        call = client.post(
            "/mcp",
            json=_rpc("tools/call", {"name": "wmshare_status", "arguments": {}}),
            headers={
                "Accept": "application/json, text/event-stream",
                "Authorization": "Bearer tok_header",
            },
        )
        assert call.status_code == 200
        text = json.dumps(call.json())
        assert '"configured": true' in text
        assert '"source": "request"' in text

        call_basic = client.post(
            "/mcp",
            json=_rpc("tools/call", {"name": "wmshare_status", "arguments": {}}),
            headers={
                "Accept": "application/json, text/event-stream",
                "Authorization": "Basic not-bearer",
            },
        )
        assert call_basic.status_code == 200
        assert '"configured": false' in json.dumps(call_basic.json())


def test_request_mode_client_cache_lru_eviction(monkeypatch):
    """request 模式客户端按凭证指纹 LRU 缓存，上限生效且最近使用不被淘汰。"""
    monkeypatch.setattr(mcp_core, "Client", _StubClient)
    monkeypatch.setattr(mcp_core, "REQUEST_CLIENT_CAP", 2)
    rt = MCPRuntime(credential_source="request")

    request_bearer.set("tok_a")
    c_a = rt.client()
    request_bearer.set("tok_b")
    c_b = rt.client()
    request_bearer.set("tok_a")
    assert rt.client() is c_a  # 访问 A 使其成为最近使用
    request_bearer.set("tok_c")
    rt.client()  # 淘汰 B
    request_bearer.set("tok_a")
    assert rt.client() is c_a  # A 仍在缓存
    request_bearer.set("tok_b")
    c_b2 = rt.client()  # B 已被淘汰，需重建
    assert c_b2 is not c_b
    assert len(rt._clients) == 2
    assert len(_StubClient.instances) == 4
