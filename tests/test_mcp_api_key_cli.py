"""wmshare-mcp 单 Key（API Key v2）setup / doctor / credential_status 测试。"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from wmshare.mcp.cli import main


def _clean_cred_env(monkeypatch: pytest.MonkeyPatch, cred_path: Path) -> None:
    for key in ("WMSHARE_API_KEY", "WMSHARE_CLIENT_ID", "WMSHARE_CLIENT_SECRET",
                "OPEN_PLATFORM_CLIENT_ID", "OPEN_PLATFORM_CLIENT_SECRET", "WMSHARE_MARKET"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("WMSHARE_CREDENTIALS", str(cred_path))


def test_setup_accepts_api_key_from_stdin(tmp_path: Path, monkeypatch, capsys) -> None:
    path = tmp_path / "credentials.env"
    monkeypatch.setattr("sys.stdin", io.StringIO("opaque-test-key\n"))
    rc = main(["setup", "--api-key-stdin", "--market", "hk", "--credentials-path", str(path)])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert out == {"ok": True, "path": str(path), "market": "hk", "credential_written": True}
    assert path.read_text(encoding="utf-8") == (
        "WMSHARE_API_KEY=opaque-test-key\n"
        "WMSHARE_MARKET=hk\n"
    )
    assert path.stat().st_mode & 0o777 == 0o600


def test_setup_api_key_replaces_old_pair_and_preserves_other_settings(tmp_path: Path, capsys) -> None:
    path = tmp_path / "credentials.env"
    path.write_text(
        "# local settings\n"
        "WMSHARE_CLIENT_ID=old-id\n"
        "WMSHARE_CLIENT_SECRET=old-secret\n"
        "OTHER_SETTING=keep\n",
        encoding="utf-8",
    )
    rc = main(["setup", "--api-key", "new-api-key-9999", "--market", "cn",
               "--credentials-path", str(path)])
    assert rc == 0
    text = path.read_text(encoding="utf-8")
    assert "# local settings" in text
    assert "OTHER_SETTING=keep" in text
    assert "new-api-key-9999" in text
    assert "old-id" not in text and "old-secret" not in text
    assert "new-api-key-9999" not in capsys.readouterr().out


def test_setup_pair_replaces_old_api_key(tmp_path: Path) -> None:
    path = tmp_path / "credentials.env"
    path.write_text("WMSHARE_API_KEY=old-key\nOTHER_SETTING=keep\n", encoding="utf-8")
    rc = main(["setup", "--client-id", "new-id", "--client-secret", "new-secret",
               "--market", "cn", "--credentials-path", str(path)])
    assert rc == 0
    text = path.read_text(encoding="utf-8")
    assert "WMSHARE_API_KEY" not in text
    assert "WMSHARE_CLIENT_ID=new-id" in text and "WMSHARE_CLIENT_SECRET=new-secret" in text
    assert "OTHER_SETTING=keep" in text


def test_setup_rejects_mixing_api_key_and_client_pair(tmp_path: Path, capsys) -> None:
    rc = main(["setup", "--api-key-stdin", "--client-id", "id", "--client-secret", "sec",
               "--credentials-path", str(tmp_path / "credentials.env")])
    assert rc == 2
    assert "mutually exclusive" in capsys.readouterr().err
    rc = main(["setup", "--api-key", "k", "--client-secret-stdin",
               "--credentials-path", str(tmp_path / "credentials.env")])
    assert rc == 2
    assert "mutually exclusive" in capsys.readouterr().err


def test_credential_status_reads_api_key_from_env(tmp_path: Path, monkeypatch) -> None:
    from wmshare.mcp.core import credential_status

    _clean_cred_env(monkeypatch, tmp_path / "absent.env")
    monkeypatch.setenv("WMSHARE_API_KEY", "opaque-key-wxyz")
    status = credential_status()
    assert status["has_api_key"] is True
    assert status["has_client_id"] is False and status["has_client_secret"] is False
    assert status["configured"] is True
    assert status["credential_mode"] == "api_key"
    assert status["api_key_hint"] == "••••wxyz"


def test_credential_status_reads_api_key_from_file(tmp_path: Path, monkeypatch) -> None:
    from wmshare.mcp.core import credential_status

    path = tmp_path / "credentials.env"
    path.write_text("WMSHARE_API_KEY=file-key-4321\n", encoding="utf-8")
    _clean_cred_env(monkeypatch, path)
    status = credential_status()
    assert status["configured"] is True
    assert status["credential_mode"] == "api_key"
    assert status["api_key_hint"] == "••••4321"


def test_credential_status_pair_mode_unchanged(tmp_path: Path, monkeypatch) -> None:
    from wmshare.mcp.core import credential_status

    _clean_cred_env(monkeypatch, tmp_path / "absent.env")
    monkeypatch.setenv("WMSHARE_CLIENT_ID", "id")
    monkeypatch.setenv("WMSHARE_CLIENT_SECRET", "sec")
    status = credential_status()
    assert status["configured"] is True
    assert status["credential_mode"] == "client_pair"
    assert status["has_api_key"] is False


def test_doctor_reports_api_key_mode_without_echoing_key(tmp_path: Path, monkeypatch, capsys) -> None:
    _clean_cred_env(monkeypatch, tmp_path / "absent.env")
    monkeypatch.setenv("WMSHARE_API_KEY", "opaque-key-9876")
    rc = main(["--market", "cn", "doctor"])
    captured = capsys.readouterr().out
    payload = json.loads(captured)
    assert rc == 0
    assert payload["ok"] is True
    assert payload["credentials"]["configured"] is True
    assert payload["credentials"]["has_api_key"] is True
    assert payload["credentials"]["credential_mode"] == "api_key"
    assert payload["credentials"]["api_key_hint"] == "••••9876"
    assert "opaque-key-9876" not in captured
