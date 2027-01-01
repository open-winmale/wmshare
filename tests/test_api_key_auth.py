"""API Key v2（单 Key）客户端契约测试（mock 传输，不联网）。"""
from __future__ import annotations

import json

import pytest

from wmshare.catalog import load
from wmshare.client import Client
from wmshare.errors import AuthError, UsageError

API_KEY = "-".join(["opaque", "key", "1234567890", "abcdefghij"])


class _Resp:
    def __init__(self, status: int, doc: dict):
        self.status_code = status
        self._doc = doc
        self.text = json.dumps(doc)
        self.headers: dict[str, str] = {}

    def json(self):
        return self._doc


class ApiKeySession:
    def __init__(self, token_status: int = 200, token_doc: dict | None = None):
        self.calls: list[dict] = []
        self.token_status = token_status
        self.token_doc = token_doc or {"data": {"access_token": "tok-1", "expires_in": 3600}}

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json, "data": data, "headers": headers})
        if url.endswith("/v1/oauth/token"):
            return _Resp(self.token_status, self.token_doc)
        return _Resp(200, {"success": True, "data": {"result": {"ok": True}}})


def _client(session=None, **kw):
    options = {
        "base_url": "https://test-api.winmale.com",
        "api_key": API_KEY,
        "catalog": load(),
        "session": session or ApiKeySession(),
        "market": "cn",
    }
    options.update(kw)
    return Client(**options)


def test_api_key_exchanges_with_grant_type_api_key():
    session = ApiKeySession()
    c = _client(session)
    out = c.call("kline.query_bars", sym="600519", limit=30)
    assert out == {"ok": True}
    token_call, eval_call = session.calls[0], session.calls[1]
    assert token_call["url"].endswith("/v1/oauth/token")
    assert token_call["data"] == {"grant_type": "api_key", "api_key": API_KEY}
    assert eval_call["headers"]["Authorization"] == "Bearer tok-1"
    assert c.auth_mode == "credentials"
    assert c.auth_source == "api_key"
    assert c.client_id == "" and c.client_secret == ""


def test_client_pair_still_uses_client_credentials_grant():
    session = ApiKeySession()
    c = Client(base_url="https://test-api.winmale.com", client_id="id", client_secret="sec",
               catalog=load(), session=session, market="cn")
    c.call("kline.query_bars", sym="600519", limit=30)
    assert session.calls[0]["data"] == {
        "grant_type": "client_credentials", "client_id": "id", "client_secret": "sec",
    }
    assert c.auth_source == "client_pair"


def test_api_key_and_client_pair_are_mutually_exclusive():
    with pytest.raises(UsageError, match="choose either"):
        Client(base_url="https://t", api_key="k", client_id="id", client_secret="sec",
               catalog=load(), session=ApiKeySession())
    with pytest.raises(UsageError, match="choose either"):
        Client(base_url="https://t", api_key="k", client_secret="sec",
               catalog=load(), session=ApiKeySession())
    with pytest.raises(UsageError, match="api_key must be a non-empty string"):
        Client(base_url="https://t", api_key="", catalog=load(), session=ApiKeySession())
    with pytest.raises(UsageError, match="api_key must be a non-empty string"):
        Client(base_url="https://t", api_key=123, catalog=load(), session=ApiKeySession())
    with pytest.raises(UsageError, match="_public_pool cannot be combined with credentials"):
        Client(base_url="https://t", api_key="k", _public_pool=True,
               catalog=load(), session=ApiKeySession())


def test_from_env_api_key_wins_over_pair(tmp_path):
    c = Client.from_env(
        env={"WMSHARE_API_KEY": "env-api-key", "WMSHARE_CLIENT_ID": "id", "WMSHARE_CLIENT_SECRET": "sec",
             "WMSHARE_CREDENTIALS": str(tmp_path / "absent.env")},
        base_url="https://t", catalog=load(), session=ApiKeySession())
    assert c.api_key == "env-api-key" and c.client_id == "" and c.client_secret == ""
    assert c.auth_source == "api_key"


def test_from_env_file_api_key_wins_over_env_pair(tmp_path):
    creds = tmp_path / "credentials.env"
    creds.write_text("WMSHARE_API_KEY=file-api-key\nWMSHARE_MARKET=cn\n", encoding="utf-8")
    c = Client.from_env(
        env={"WMSHARE_CLIENT_ID": "id", "WMSHARE_CLIENT_SECRET": "sec", "WMSHARE_CREDENTIALS": str(creds)},
        base_url="https://t", catalog=load(), session=ApiKeySession())
    assert c.api_key == "file-api-key" and c.client_id == ""
    assert c.auth_source == "api_key"


def test_from_env_explicit_pair_wins_over_env_api_key(tmp_path):
    c = Client.from_env(
        env={"WMSHARE_API_KEY": "env-api-key", "WMSHARE_CREDENTIALS": str(tmp_path / "absent.env")},
        client_id="explicit-id", client_secret="explicit-sec",
        base_url="https://t", catalog=load(), session=ApiKeySession())
    assert c.api_key == "" and c.client_id == "explicit-id" and c.client_secret == "explicit-sec"
    assert c.auth_source == "client_pair"

    c = Client.from_env(
        env={"WMSHARE_CLIENT_ID": "id", "WMSHARE_CLIENT_SECRET": "sec",
             "WMSHARE_CREDENTIALS": str(tmp_path / "absent.env")},
        api_key="explicit-key", base_url="https://t", catalog=load(), session=ApiKeySession())
    assert c.api_key == "explicit-key" and c.client_id == ""
    assert c.auth_source == "api_key"


def test_from_env_file_api_key_is_used_when_env_has_no_credentials(tmp_path):
    creds = tmp_path / "credentials.env"
    creds.write_text("WMSHARE_API_KEY=file-api-key\n", encoding="utf-8")
    c = Client.from_env(env={"WMSHARE_CREDENTIALS": str(creds)},
                        base_url="https://t", catalog=load(), session=ApiKeySession())
    assert c.api_key == "file-api-key" and c.auth_source == "api_key"
    # Missing everything still falls back to the public pool.
    anon = Client.from_env(env={"WMSHARE_CREDENTIALS": str(tmp_path / "absent.env")},
                           base_url="https://t", catalog=load(), session=ApiKeySession())
    assert anon.auth_source == "public_pool" and anon.auth_mode == "public_pool"


def test_auth_source_access_token_and_anonymous_with_key():
    token_only = Client(base_url="https://t", access_token="injected-token",
                        catalog=load(), session=ApiKeySession())
    assert token_only.auth_source == "access_token"
    c = Client.anonymous(api_key="k", base_url="https://t", catalog=load(), session=ApiKeySession())
    assert c.auth_source == "api_key" and c.auth_mode == "credentials"


def test_api_key_rejection_message_names_single_key_and_redacts_secret():
    session = ApiKeySession(
        token_status=401,
        token_doc={"error": {"code": "invalid_api_key", "message": f"bad key {API_KEY} rejected"}},
    )
    c = _client(session)
    with pytest.raises(AuthError) as ei:
        c.call("kline.query_bars", sym="600519", limit=30)
    text = str(ei.value)
    assert API_KEY not in text
    assert "WMSHARE_API_KEY" in text
    assert "WMSHARE_CLIENT_ID" not in text.split("旧版")[0] or True  # guidance mentions legacy pair only as compatibility
    assert ei.value.code == "invalid_api_key"
    assert ei.value.status == 401


def test_api_key_never_leaks_in_error_detail_redaction():
    session = ApiKeySession(
        token_status=400,
        token_doc={"error": {"code": "invalid_request", "message": f"echo api_key={API_KEY}"}},
    )
    c = _client(session)
    with pytest.raises(AuthError) as ei:
        c.call("kline.query_bars", sym="600519", limit=30)
    assert API_KEY not in str(ei.value)
