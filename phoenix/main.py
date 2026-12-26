"""Main entry point for Phoenix desktop application."""

import asyncio
import ctypes
import multiprocessing
import sys
import traceback

import flet as ft

from phoenix.constants import get_app_root
from phoenix.net_utils import is_admin, relaunch_as_admin, reset_network
from phoenix.ui import PhoenixApp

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
    if kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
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
    """Initialize the Phoenix UI controller."""
    PhoenixApp(page)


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
    """Run Phoenix with freeze_support, UAC elevation, and single-instance protection."""
    multiprocessing.freeze_support()

    if not acquire_single_instance_lock():
        sys.exit(0)

    if sys.platform == "win32" and not is_admin():
        release_single_instance_lock()
        relaunch_as_admin()
        sys.exit(0)

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    try:
        ft.app(target=main)
    except Exception as err:
        reset_network()
        _report_startup_error(err)
        sys.exit(1)
    finally:
        release_single_instance_lock()


if __name__ == "__main__":
    run_app()
