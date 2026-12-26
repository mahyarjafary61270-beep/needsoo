"""Windscribe private client API integration (single-account, mocked in CI)."""

from dataclasses import dataclass
import hashlib
import time
from typing import Any

import httpx

from phoenix.secrets_store import SessionData

API_BASE_URL = "https://api.windscribe.com"
ASSETS_BASE_URL = "https://assets.windscribe.com"
CLIENT_AUTH_SECRET = "952b4412f002315aa50751032fcaab03"
PLATFORM = "windows"
APP_VERSION = "2.12.7"


class WindscribeApiError(Exception):
    """Readable error raised when Windscribe API authentication or requests fail."""

    def __init__(self, message: str, error_code: int | None = None) -> None:
        super().__init__(message)
        self.error_code = error_code


class TwoFactorRequiredError(WindscribeApiError):
    """Raised when the account requires a 2FA code."""


@dataclass
class CaptchaChallenge:
    """Manual captcha challenge returned by Windscribe during sign-in."""

    secure_token: str
    background_b64: str
    slider_b64: str
    top: int
    ascii_art: str = ""


class CaptchaRequiredError(WindscribeApiError):
    """Raised when the user must manually solve a captcha challenge."""

    def __init__(self, message: str, challenge: CaptchaChallenge) -> None:
        super().__init__(message)
        self.challenge = challenge


@dataclass
class ProxyLocation:
    """A Windscribe HTTPS proxy location/datacenter."""

    location_id: str
    name: str
    country_code: str
    city: str
    hostname: str
    port: int = 443
    premium_only: bool = False
    latency_ms: int | None = None


def _build_client_auth_hash(unix_time: int) -> str:
    raw = f"{CLIENT_AUTH_SECRET}{unix_time}".encode("utf-8")
    return hashlib.md5(raw).hexdigest()


class WindscribeClient:
    """HTTP client for Windscribe's private session and server-list endpoints."""

    def __init__(
        self,
        http_client: httpx.Client | None = None,
        base_url: str = API_BASE_URL,
        assets_url: str = ASSETS_BASE_URL,
    ) -> None:
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(timeout=20.0)
        self._base_url = base_url.rstrip("/")
        self._assets_url = assets_url.rstrip("/")

    def close(self) -> None:
        """Close the underlying HTTP client if owned by this instance."""
        if self._owns_client:
            self._client.close()

    def _auth_params(self) -> dict[str, str]:
        now = int(time.time())
        return {
            "client_auth_hash": _build_client_auth_hash(now),
            "time": str(now),
            "platform": PLATFORM,
            "version": APP_VERSION,
        }

    def request_auth_token(self, username: str) -> dict[str, Any]:
        """Request a pre-auth token (and optional captcha) from /AuthToken/login."""
        resp = self._client.post(
            f"{self._base_url}/AuthToken/login",
            data={
                **self._auth_params(),
                "username": username,
            },
        )
        payload = resp.json()
        if "errorCode" in payload:
            raise WindscribeApiError(
                payload.get("errorMessage", "Unable to start sign-in."),
                payload.get("errorCode"),
            )
        return payload.get("data", {})

    def login(
        self,
        username: str,
        password: str,
        two_fa: str | None = None,
        secure_token: str | None = None,
        captcha_solution: str | None = None,
    ) -> SessionData:
        """Sign in with a single Windscribe account and return SessionData."""
        if not username.strip() or not password:
            raise WindscribeApiError("Please enter both your username and password.")

        if not secure_token:
            token_data = self.request_auth_token(username.strip())
            secure_token = token_data.get("token")
            captcha = token_data.get("captcha")
            if captcha:
                challenge = CaptchaChallenge(
                    secure_token=secure_token or "",
                    background_b64=captcha.get("background", ""),
                    slider_b64=captcha.get("slider", ""),
                    top=int(captcha.get("top", 0) or 0),
                    ascii_art=captcha.get("ascii_art", ""),
                )
                raise CaptchaRequiredError(
                    "Please solve the captcha to continue signing in.",
                    challenge,
                )

        form_data: dict[str, str] = {
            **self._auth_params(),
            "username": username.strip(),
            "password": password,
            "session_type_id": "4",
        }
        if secure_token:
            form_data["secure_token"] = secure_token
        if captcha_solution is not None:
            form_data["captcha_solution"] = captcha_solution
        if two_fa and two_fa.strip():
            form_data["2fa_code"] = two_fa.strip()

        resp = self._client.post(f"{self._base_url}/Session", data=form_data)
        payload = resp.json()

        if "errorCode" in payload:
            code = int(payload["errorCode"])
            msg = payload.get("errorMessage", "Sign-in failed.")
            if code in (1340, 1341):
                raise TwoFactorRequiredError(
                    "Two-factor authentication code is required or invalid.",
                    code,
                )
            if code == 701:
                raise WindscribeApiError(
                    "Invalid username or password. Please check your credentials.",
                    code,
                )
            raise WindscribeApiError(msg, code)

        data = payload.get("data", {})
        session_hash = data.get("session_auth_hash")
        if not session_hash:
            raise WindscribeApiError("Windscribe API did not return a session token.")

        proxy_creds = self._fetch_proxy_credentials(session_hash)
        return SessionData(
            username=data.get("username", username.strip()),
            session_auth_hash=session_hash,
            proxy_username=proxy_creds["username"],
            proxy_password=proxy_creds["password"],
            loc_hash=data.get("loc_hash", ""),
            is_premium=bool(data.get("is_premium", 0)),
        )

    def _fetch_proxy_credentials(self, session_auth_hash: str) -> dict[str, str]:
        """Fetch dedicated HTTPS proxy credentials for the authenticated session."""
        resp = self._client.get(
            f"{self._base_url}/ServerCredentials",
            params={
                **self._auth_params(),
                "session_auth_hash": session_auth_hash,
                "type": "wg",
            },
        )
        payload = resp.json()
        if "errorCode" in payload:
            raise WindscribeApiError(
                payload.get("errorMessage", "Failed to fetch proxy credentials."),
                payload.get("errorCode"),
            )
        data = payload.get("data", {})
        username = data.get("username")
        password = data.get("password")
        if not username or not password:
            raise WindscribeApiError("Proxy credentials were missing in API response.")
        return {"username": username, "password": password}

    def get_locations(self, session: SessionData) -> list[ProxyLocation]:
        """Fetch available Windscribe HTTPS proxy locations."""
        loc_hash = session.loc_hash or "0"
        url = f"{self._assets_url}/serverlist/mob-v2/{'1' if session.is_premium else '0'}/{loc_hash}"
        resp = self._client.get(url)
        payload = resp.json()
        raw_locations = payload.get("data", [])

        locations: list[ProxyLocation] = []
        for country in raw_locations:
            country_name = country.get("name", "Unknown")
            country_code = country.get("country_code", "")
            premium_country = bool(country.get("premium_only", 0))
            if premium_country and not session.is_premium:
                continue

            for group in country.get("groups", []):
                city = group.get("city", "")
                pro_group = bool(group.get("pro", 0))
                if pro_group and not session.is_premium:
                    continue

                nodes = group.get("nodes", [])
                if not nodes:
                    continue
                node = nodes[0]
                hostname = node.get("hostname") or node.get("dns_hostname")
                if not hostname:
                    continue

                loc_id = f"{country_code}-{group.get('id', hostname)}"
                display_name = f"{country_name} — {city}" if city else country_name
                locations.append(
                    ProxyLocation(
                        location_id=str(loc_id),
                        name=display_name,
                        country_code=country_code,
                        city=city,
                        hostname=hostname,
                        port=443,
                        premium_only=pro_group,
                    )
                )

        return locations
