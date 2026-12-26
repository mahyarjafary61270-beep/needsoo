"""Unit tests for Windscribe API (mocked), sing-box config, and engine lifecycle."""

import json
from pathlib import Path

import httpx
import pytest

from phoenix.config_builder import TUN_INTERFACE_NAME, build_sing_box_config
from phoenix.engine import MAX_RESTART_ATTEMPTS, SingBoxEngine
from phoenix.secrets_store import SessionData
from phoenix.windscribe_api import (
    CaptchaRequiredError,
    ProxyLocation,
    TwoFactorRequiredError,
    WindscribeApiError,
    WindscribeClient,
)


def _mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_login_success_and_locations() -> None:
    """Verify single-account login and server list parsing with mocked API."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/AuthToken/login"):
            return httpx.Response(200, json={"data": {"token": "tok-123"}})
        if request.url.path.endswith("/Session"):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "username": "alice",
                        "session_auth_hash": "sess-xyz",
                        "loc_hash": "lh-1",
                        "is_premium": 1,
                    }
                },
            )
        if request.url.path.endswith("/ServerCredentials"):
            return httpx.Response(
                200,
                json={"data": {"username": "proxy-u", "password": "proxy-p"}},
            )
        if "/serverlist/mob-v2/" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "name": "Germany",
                            "country_code": "DE",
                            "premium_only": 0,
                            "groups": [
                                {
                                    "id": 10,
                                    "city": "Frankfurt",
                                    "pro": 0,
                                    "nodes": [{"hostname": "de-fra.example.net"}],
                                }
                            ],
                        }
                    ]
                },
            )
        return httpx.Response(404)

    client = WindscribeClient(http_client=_mock_client(handler))
    session = client.login("alice", "secret-pass")
    assert session.username == "alice"
    assert session.session_auth_hash == "sess-xyz"
    assert session.proxy_username == "proxy-u"
    assert session.proxy_password == "proxy-p"

    locations = client.get_locations(session)
    assert len(locations) == 1
    assert locations[0].hostname == "de-fra.example.net"
    assert locations[0].port == 443


def test_login_2fa_and_captcha_errors() -> None:
    """Verify 2FA and manual captcha errors are raised cleanly."""

    def handler_2fa(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/AuthToken/login"):
            return httpx.Response(200, json={"data": {"token": "tok"}})
        return httpx.Response(
            200,
            json={"errorCode": 1340, "errorMessage": "2FA required"},
        )

    client_2fa = WindscribeClient(http_client=_mock_client(handler_2fa))
    with pytest.raises(TwoFactorRequiredError):
        client_2fa.login("alice", "pw")

    def handler_captcha(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {
                    "token": "tok-cap",
                    "captcha": {"background": "bg", "slider": "sl", "top": 42},
                }
            },
        )

    client_cap = WindscribeClient(http_client=_mock_client(handler_captcha))
    with pytest.raises(CaptchaRequiredError) as exc_info:
        client_cap.login("alice", "pw")
    assert exc_info.value.challenge.secure_token == "tok-cap"
    assert exc_info.value.challenge.top == 42


def test_login_invalid_credentials() -> None:
    """Verify readable error on invalid username/password."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/AuthToken/login"):
            return httpx.Response(200, json={"data": {"token": "tok"}})
        return httpx.Response(200, json={"errorCode": 701, "errorMessage": "Bad creds"})

    client = WindscribeClient(http_client=_mock_client(handler))
    with pytest.raises(WindscribeApiError, match="Invalid username or password"):
        client.login("alice", "wrong")


def test_build_sing_box_config_prevents_leaks() -> None:
    """Verify port 443 TLS proxy, DNS DoH, IPv6 TUN, UDP block, and LAN bypass."""
    loc = ProxyLocation(
        location_id="DE-10",
        name="Germany — Frankfurt",
        country_code="DE",
        city="Frankfurt",
        hostname="de-fra.example.net",
        port=443,
    )
    sess = SessionData(
        username="alice",
        session_auth_hash="hash",
        proxy_username="pu",
        proxy_password="pp",
    )
    cfg = build_sing_box_config(loc, sess)
    assert cfg["inbounds"][0]["interface_name"] == TUN_INTERFACE_NAME
    assert len(cfg["inbounds"][0]["address"]) == 2
    assert cfg["outbounds"][0]["server_port"] == 443
    assert cfg["outbounds"][0]["tls"]["enabled"] is True
    assert cfg["dns"]["servers"][0]["detour"] == "proxy"
    assert {"network": "udp", "outbound": "block"} in cfg["route"]["rules"]
    assert {"ip_is_private": True, "outbound": "direct"} in cfg["route"]["rules"]


def test_engine_unexpected_stop_triggers_limited_restarts(
    monkeypatch, tmp_path: Path
) -> None:
    """Verify engine calls on_unexpected_stop and stops after MAX_RESTART_ATTEMPTS."""
    fake_bin = tmp_path / "sing-box.exe"
    fake_bin.write_bytes(b"")
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({}), encoding="utf-8")

    stops: list[tuple[int, int]] = []
    exhausted = []

    class DeadProc:
        def poll(self):
            return 1

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 1

    monkeypatch.setattr("phoenix.engine.reset_network", lambda: [])
    monkeypatch.setattr("phoenix.engine.time.sleep", lambda _: None)

    engine = SingBoxEngine(
        binary_path=fake_bin,
        on_unexpected_stop=lambda a, m: stops.append((a, m)),
        on_restart_exhausted=lambda: exhausted.append(True),
    )
    monkeypatch.setattr(engine, "_spawn", lambda _: DeadProc())
    engine.start(cfg)
    engine._monitor_thread.join(timeout=2)

    assert len(stops) == MAX_RESTART_ATTEMPTS + 1
    assert exhausted == [True]
