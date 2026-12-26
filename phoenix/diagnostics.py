"""Diagnostics collection with strict credential and token redaction."""

from pathlib import Path
import platform
import re
import sys

from phoenix.constants import APP_NAME, APP_VERSION, SING_BOX_VERSION

_SENSITIVE_PATTERNS = [
    # Key=value or JSON-style secrets
    re.compile(
        r'(?i)(["\']?(?:password|passwd|proxy_password|proxy_username|session_auth_hash|'
        r'client_auth_hash|secure_token|captcha_solution|2fa_code|token|secret)["\']?'
        r'\s*[:=]\s*["\']?)([^"\'\s,}&]+)(["\']?)'
    ),
    # HTTP Authorization headers
    re.compile(r"(?i)(Authorization\s*:\s*(?:Bearer|Basic)\s+)([^\s]+)"),
    # Proxy/HTTP URLs with embedded credentials: https://user:pass@host
    re.compile(r"(https?://)([^:\s/@]+:[^@\s/]+)(@)"),
]


def redact_secrets(text: str) -> str:
    """Remove credentials, passwords, and session tokens from diagnostic text."""
    redacted = text
    for pattern in _SENSITIVE_PATTERNS:
        if pattern.groups == 3:
            redacted = pattern.sub(r"\1[REDACTED]\3", redacted)
        elif pattern.groups == 2:
            redacted = pattern.sub(r"\1[REDACTED]", redacted)
    return redacted


def build_diagnostics_report(
    status: str,
    public_ip: str | None,
    selected_location: str | None,
    app_log_path: Path,
    engine_log_path: Path,
    max_log_chars: int = 4000,
) -> str:
    """Assemble a redacted diagnostics summary for troubleshooting."""
    app_log = (
        app_log_path.read_text(encoding="utf-8", errors="replace")[-max_log_chars:]
        if app_log_path.exists()
        else "No application logs."
    )
    engine_log = (
        engine_log_path.read_text(encoding="utf-8", errors="replace")[-max_log_chars:]
        if engine_log_path.exists()
        else "No engine logs."
    )

    report = (
        f"=== {APP_NAME} Diagnostics ===\n"
        f"App Version: {APP_VERSION}\n"
        f"sing-box Version: {SING_BOX_VERSION}\n"
        f"OS: {platform.platform()} ({sys.platform})\n"
        f"Python: {platform.python_version()}\n"
        f"Connection Status: {status}\n"
        f"Public IP: {public_ip or 'N/A'}\n"
        f"Selected Location: {selected_location or 'None'}\n\n"
        f"--- App Log (tail) ---\n{app_log}\n\n"
        f"--- Engine Log (tail) ---\n{engine_log}\n"
    )
    return redact_secrets(report)
