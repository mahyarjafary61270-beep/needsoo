"""Minimal entry point for Phoenix (Stage b packaged build verification)."""

import asyncio
import ctypes
import multiprocessing
import sys
import traceback

import flet as ft

from phoenix.constants import (
    APP_NAME,
    APP_VERSION,
    ICON_FILE_NAME,
    SING_BOX_VERSION,
    get_app_root,
    get_asset_path,
    get_sing_box_path,
)

_SINGLE_INSTANCE_MUTEX_NAME = "Local\\PhoenixVPN_SingleInstance_Mutex"
_ERROR_ALREADY_EXISTS = 183
_mutex_handle = None


def acquire_single_instance_lock() -> bool:
    """Acquire a Windows named mutex to ensure only one Phoenix instance runs."""
    global _mutex_handle
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, _SINGLE_INSTANCE_MUTEX_NAME)
    if not handle:
        return True
    last_error = kernel32.GetLastError()
    if last_error == _ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return False
    _mutex_handle = handle
    return True


def release_single_instance_lock() -> None:
    """Release the Windows named mutex on exit."""
    global _mutex_handle
    if sys.platform == "win32" and _mutex_handle:
        ctypes.windll.kernel32.CloseHandle(_mutex_handle)
        _mutex_handle = None


def main(page: ft.Page) -> None:
    """Initialize the minimal Phoenix Flet window."""
    page.title = APP_NAME
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#0E0E12"
    page.window.width = 460
    page.window.height = 380
    page.window.resizable = False

    icon_path = get_asset_path(ICON_FILE_NAME)
    if icon_path.exists():
        page.window.icon = str(icon_path)

    sing_box_path = get_sing_box_path()
    engine_ready = sing_box_path.exists()
    engine_status = (
        f"sing-box v{SING_BOX_VERSION} bundled"
        if engine_ready
        else f"sing-box.exe not found at {sing_box_path}"
    )

    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER

    page.add(
        ft.Container(
            padding=28,
            border_radius=16,
            bgcolor="#17171F",
            border=ft.border.all(1, "#FF6A2A44"),
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=12,
                controls=[
                    ft.Icon(ft.Icons.LOCAL_FIRE_DEPARTMENT, color="#FF6A2A", size=48),
                    ft.Text(
                        f"{APP_NAME} v{APP_VERSION}",
                        size=24,
                        weight=ft.FontWeight.BOLD,
                        color="#FFFFFF",
                    ),
                    ft.Text(
                        "Minimal packaged build ready.",
                        size=14,
                        color="#B8B8C7",
                    ),
                    ft.Container(
                        padding=ft.padding.symmetric(horizontal=12, vertical=6),
                        border_radius=8,
                        bgcolor="#1F242D" if engine_ready else "#2D1B1E",
                        content=ft.Text(
                            engine_status,
                            size=12,
                            color="#4ADE80" if engine_ready else "#F87171",
                        ),
                    ),
                    ft.ElevatedButton(
                        "Quit",
                        bgcolor="#FF5A1F",
                        color="#FFFFFF",
                        on_click=lambda _: page.window.close(),
                    ),
                ],
            ),
        )
    )


def _report_startup_error(exc: BaseException) -> None:
    """Write startup tracebacks to logs/startup_error.log and show a dialog."""
    details = traceback.format_exc()
    try:
        log_dir = get_app_root() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / "startup_error.log").write_text(details, encoding="utf-8")
    except OSError:
        pass

    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(
            0,
            f"Phoenix failed to start:\n\n{exc}\n\nSee logs\\startup_error.log for details.",
            "Phoenix Startup Error",
            0x10,
        )


def run_app() -> None:
    """Run Phoenix with freeze_support and single-instance protection."""
    multiprocessing.freeze_support()

    if not acquire_single_instance_lock():
        sys.exit(0)

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    try:
        ft.app(target=main)
    except Exception as err:
        _report_startup_error(err)
        sys.exit(1)
    finally:
        release_single_instance_lock()


if __name__ == "__main__":
    run_app()
