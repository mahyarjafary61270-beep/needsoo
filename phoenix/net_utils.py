"""Windows networking, UAC elevation, connection verification, and cleanup helpers."""

from dataclasses import dataclass
import ctypes
import os
import socket
import subprocess
import sys
import time

import httpx


@dataclass
class VerificationResult:
    """Result of verifying public IP and DNS resolution through the active tunnel."""

    verified: bool
    public_ip: str | None = None
    dns_ok: bool = False
    error: str | None = None


def is_admin() -> bool:
    """Return True if the current process has Windows Administrator privileges."""
    if sys.platform != "win32":
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> bool:
    """Trigger a UAC prompt to relaunch Phoenix as Administrator."""
    if sys.platform != "win32":
        return False
    exe = sys.executable
    params = " ".join(f'"{arg}"' for arg in sys.argv) if not getattr(sys, "frozen", False) else ""
    result = ctypes.windll.shell32.ShellExecuteW(
        None,
        "runas",
        exe,
        params,
        None,
        1,
    )
    return int(result) > 32


def measure_tcp_latency(hostname: str, port: int = 443, timeout: float = 2.0) -> int | None:
    """Measure TCP connect time in milliseconds, or None on timeout/error."""
    start = time.perf_counter()
    try:
        with socket.create_connection((hostname, port), timeout=timeout):
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            return max(1, elapsed_ms)
    except OSError:
        return None


def verify_connection(timeout: float = 8.0) -> VerificationResult:
    """Verify both DNS resolution and public IP through the active tunnel."""
    try:
        socket.getaddrinfo("api.ipify.org", 443)
        dns_ok = True
    except OSError as exc:
        return VerificationResult(
            verified=False,
            dns_ok=False,
            error=f"DNS resolution check failed: {exc}",
        )

    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get("https://api.ipify.org?format=json")
            resp.raise_for_status()
            ip = resp.json().get("ip")
            if not ip:
                return VerificationResult(
                    verified=False,
                    dns_ok=dns_ok,
                    error="Public IP check returned an empty response.",
                )
            return VerificationResult(verified=True, public_ip=ip, dns_ok=dns_ok)
    except Exception as exc:
        return VerificationResult(
            verified=False,
            dns_ok=dns_ok,
            error=f"Public IP verification failed: {exc}",
        )


def reset_network() -> list[str]:
    """Terminate stray sing-box processes and restore clean Windows DNS/routing."""
    actions: list[str] = []
    if sys.platform != "win32":
        return ["Skipped Windows network reset on non-Windows platform."]

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    commands = [
        (["taskkill", "/F", "/IM", "sing-box.exe", "/T"], "Stopped any stray sing-box processes"),
        (["ipconfig", "/flushdns"], "Flushed Windows DNS cache"),
    ]
    for cmd, label in commands:
        try:
            subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=creation_flags,
            )
            actions.append(label)
        except Exception as exc:
            actions.append(f"{label} (warning: {exc})")

    return actions
