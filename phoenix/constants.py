"""Application-wide constants and path resolution helpers."""

from pathlib import Path
import sys

APP_NAME = "Phoenix"
APP_AUTHOR = "Mahyar"
APP_VERSION = "0.1.0"

SING_BOX_VERSION = "1.11.14"
SING_BOX_SHA256 = "5C8A8CF4ADA7E8E2A7DD4520AEB36BCE4CD9FCD697E9A53870C6FD5D40F42DAE"
SING_BOX_EXE_NAME = "sing-box.exe"
ICON_FILE_NAME = "phoenix.ico"


def get_app_root() -> Path:
    """Return the directory containing the executable (when frozen) or repo root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bundle_root() -> Path:
    """Return the PyInstaller bundle directory (_MEIPASS) or repo root in dev."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    return Path(__file__).resolve().parent.parent


def get_asset_path(filename: str) -> Path:
    """Resolve an asset path, checking app root first and then bundle root."""
    app_candidate = get_app_root() / filename
    if app_candidate.exists():
        return app_candidate
    return get_bundle_root() / filename


def get_sing_box_path() -> Path:
    """Return the expected path to the bundled sing-box executable."""
    return get_app_root() / SING_BOX_EXE_NAME
