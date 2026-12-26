"""Encrypted session storage tied to the current Windows user via DPAPI."""

from dataclasses import asdict, dataclass
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def get_data_dir() -> Path:
    """Return the per-user Phoenix application data directory."""
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / ".phoenix"
    data_dir = base / "Phoenix"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def _dpapi_protect(raw: bytes) -> bytes:
    """Encrypt bytes for the current Windows user account using DPAPI."""
    if sys.platform != "win32":
        raise RuntimeError("DPAPI encryption is only supported on Windows.")
    if not raw:
        return b""

    buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    in_blob = _DATA_BLOB(len(raw), buf)
    out_blob = _DATA_BLOB()

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    if not crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "PhoenixSession",
        None,
        None,
        None,
        0,
        ctypes.byref(out_blob),
    ):
        raise ctypes.WinError()

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(cipher: bytes) -> bytes:
    """Decrypt DPAPI-protected bytes for the current Windows user account."""
    if sys.platform != "win32":
        raise RuntimeError("DPAPI decryption is only supported on Windows.")
    if not cipher:
        return b""

    buf = (ctypes.c_ubyte * len(cipher)).from_buffer_copy(cipher)
    in_blob = _DATA_BLOB(len(cipher), buf)
    out_blob = _DATA_BLOB()

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    if not crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(out_blob),
    ):
        raise ctypes.WinError()

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


@dataclass
class SessionData:
    """Authenticated Windscribe session (never includes the user's password)."""

    username: str
    session_auth_hash: str
    proxy_username: str
    proxy_password: str
    loc_hash: str = ""
    is_premium: bool = False


class SecretsStore:
    """Manages encrypted session persistence and user preferences."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self._dir = data_dir or get_data_dir()
        self._dir.mkdir(parents=True, exist_ok=True)
        self._session_path = self._dir / "session.bin"
        self._prefs_path = self._dir / "prefs.json"

    def save_session(self, session: SessionData) -> None:
        """Encrypt and save session data tied to the Windows account."""
        payload = json.dumps(asdict(session)).encode("utf-8")
        encrypted = _dpapi_protect(payload)
        self._session_path.write_bytes(encrypted)

    def load_session(self) -> SessionData | None:
        """Load and decrypt the stored session, returning None if absent/corrupt."""
        if not self._session_path.exists():
            return None
        try:
            encrypted = self._session_path.read_bytes()
            decrypted = _dpapi_unprotect(encrypted)
            data = json.loads(decrypted.decode("utf-8"))
            return SessionData(
                username=data["username"],
                session_auth_hash=data["session_auth_hash"],
                proxy_username=data["proxy_username"],
                proxy_password=data["proxy_password"],
                loc_hash=data.get("loc_hash", ""),
                is_premium=bool(data.get("is_premium", False)),
            )
        except Exception:
            return None

    def clear_session(self) -> None:
        """Delete the stored encrypted session file on sign-out."""
        if self._session_path.exists():
            self._session_path.unlink()

    def load_prefs(self) -> dict:
        """Load non-sensitive UI preferences (favorites, last location)."""
        if not self._prefs_path.exists():
            return {"favorites": [], "last_location_id": None}
        try:
            data = json.loads(self._prefs_path.read_text(encoding="utf-8"))
            return {
                "favorites": list(data.get("favorites", [])),
                "last_location_id": data.get("last_location_id"),
            }
        except Exception:
            return {"favorites": [], "last_location_id": None}

    def save_prefs(self, favorites: list[str], last_location_id: str | None) -> None:
        """Persist non-sensitive UI preferences."""
        payload = {
            "favorites": favorites,
            "last_location_id": last_location_id,
        }
        self._prefs_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
