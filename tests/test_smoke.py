"""Smoke tests for the minimal Phoenix package."""

from pathlib import Path
import sys

from phoenix import __version__
from phoenix.constants import (
    APP_NAME,
    ICON_FILE_NAME,
    SING_BOX_SHA256,
    SING_BOX_VERSION,
    get_app_root,
    get_asset_path,
    get_sing_box_path,
)


def test_metadata_and_pins() -> None:
    """Verify application metadata and pinned sing-box constants."""
    assert APP_NAME == "Phoenix"
    assert __version__ == "0.1.0"
    assert SING_BOX_VERSION == "1.11.14"
    assert len(SING_BOX_SHA256) == 64


def test_icon_exists_in_repo_root() -> None:
    """Ensure phoenix.ico is present in the project root."""
    icon_path = get_asset_path(ICON_FILE_NAME)
    assert icon_path.exists()
    assert icon_path.name == "phoenix.ico"


def test_frozen_path_resolution(monkeypatch, tmp_path: Path) -> None:
    """Verify path helpers resolve relative to sys.executable when frozen."""
    fake_exe = tmp_path / "Phoenix.exe"
    fake_exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))

    assert get_app_root() == tmp_path.resolve()
    assert get_sing_box_path() == tmp_path.resolve() / "sing-box.exe"
