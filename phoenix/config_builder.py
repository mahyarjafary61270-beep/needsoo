"""Builds sing-box configuration for whole-PC HTTPS proxy routing on Windows."""

import json
from pathlib import Path
from typing import Any

from phoenix.secrets_store import SessionData
from phoenix.windscribe_api import ProxyLocation

TUN_INTERFACE_NAME = "phoenix-tun"


def build_sing_box_config(
    location: ProxyLocation,
    session: SessionData,
    log_path: Path | None = None,
) -> dict[str, Any]:
    """Generate a sing-box 1.11.x configuration for whole-PC routing via port 443."""
    config: dict[str, Any] = {
        "log": {
            "level": "info",
            "timestamp": True,
        },
        "dns": {
            "servers": [
                {
                    "tag": "proxy-dns",
                    "address": "https://1.1.1.1/dns-query",
                    "detour": "proxy",
                },
                {
                    "tag": "local-dns",
                    "address": "local",
                    "detour": "direct",
                },
            ],
            "rules": [
                {
                    "outbound": "any",
                    "server": "local-dns",
                }
            ],
            "strategy": "ipv4_only",
            "independent_cache": True,
        },
        "inbounds": [
            {
                "type": "tun",
                "tag": "tun-in",
                "interface_name": TUN_INTERFACE_NAME,
                "address": [
                    "172.19.0.1/30",
                    "fdfe:dcba:9876::1/126",
                ],
                "mtu": 1500,
                "auto_route": True,
                "strict_route": True,
                "stack": "mixed",
                "sniff": True,
            }
        ],
        "outbounds": [
            {
                "type": "http",
                "tag": "proxy",
                "server": location.hostname,
                "server_port": location.port,
                "username": session.proxy_username,
                "password": session.proxy_password,
                "tls": {
                    "enabled": True,
                    "server_name": location.hostname,
                },
            },
            {
                "type": "direct",
                "tag": "direct",
            },
            {
                "type": "block",
                "tag": "block",
            },
        ],
        "route": {
            "auto_detect_interface": True,
            "rules": [
                {
                    "protocol": "dns",
                    "action": "hijack-dns",
                },
                {
                    "ip_is_private": True,
                    "outbound": "direct",
                },
                {
                    "network": "udp",
                    "outbound": "block",
                },
            ],
            "final": "proxy",
        },
    }

    if log_path is not None:
        config["log"]["output"] = str(log_path)

    return config


def write_sing_box_config(
    config: dict[str, Any],
    destination: Path,
) -> Path:
    """Write the sing-box config JSON to disk."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return destination
