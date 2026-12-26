# Phoenix

An unofficial Windows 10/11 (x64) desktop client created by **Mahyar** that routes whole-PC traffic through Windscribe HTTPS proxy servers (port 443) using **sing-box**.

> **Disclaimer:** Phoenix is an independent, unofficial project. It is **not** affiliated with, endorsed by, or associated with **Windscribe** or **sing-box**. It communicates with a private Windscribe API that may change at any time without notice, and Windscribe's Terms of Service may restrict unofficial clients.

---

## Features

- **Whole-PC HTTPS Proxy Routing:** Routes system-wide Windows TCP traffic over port `443` via `sing-box` (`1.11.14`).
- **Single-Account Sign-In:** Sign in with your own Windscribe account, including **2FA** and manual **captcha** solving when prompted.
- **Encrypted Session Storage:** Session data is encrypted per Windows user account using Windows DPAPI (`%APPDATA%\Phoenix\session.bin`). Your password is never stored, and signing out deletes the session.
- **Searchable Location Picker:** Search locations, mark **Favorites**, and automatically remember your **last used** location.
- **TCP Latency Test:** Measure TCP connect time (`ms`) to proxy servers and sort by fastest or name.
- **Leak Prevention:** Routes DNS over HTTPS (`1.1.1.1`) through the proxy, handles IPv6 on the TUN interface, and blocks UDP while connected.
- **Connection Verification:** Displays `Protected` only after verifying both DNS resolution and public IP through the tunnel.
- **Fail-Safe Engine Handling:** If `sing-box` stops unexpectedly, Phoenix restores direct traffic so your internet keeps working, shows a clear `Not protected` warning, and attempts a limited number of restarts.
- **System Tray & Single Instance:** Minimize to tray, quick connect/disconnect, and single-instance lock.
- **Troubleshooting Tools:** Built-in **Reset Network** button and a Logs page with **Copy Diagnostics** (automatically redacts passwords, tokens, and credentials).

---

## Download & Installation

1. Go to the [**Releases**](../../releases) page (or the latest **Actions** workflow run on `main`).
2. Download `Phoenix-windows-x64.zip` (and `Phoenix-windows-x64.zip.sha256` on Releases).
3. Verify the checksum in PowerShell (optional, recommended):
   ```powershell
   Get-FileHash .\Phoenix-windows-x64.zip -Algorithm SHA256
   ```
4. Extract the ZIP archive and run `Phoenix.exe` (accept the UAC Administrator prompt required to create the TUN adapter and system routes).

Everything required—including `sing-box.exe`—is bundled in the package. Nothing is downloaded on first run.

---

## Screenshots

<!-- Add real screenshots after running the packaged app on Windows -->
*Screenshots coming soon:*
- `docs/screenshots/signin.png` — Sign-in screen
- `docs/screenshots/connected.png` — Main view (`Protected` state)
- `docs/screenshots/logs.png` — Logs & diagnostics view

---

## Known Limitations

- **Unsigned Executable:** `Phoenix.exe` is not code-signed; Windows SmartScreen or antivirus software may display warnings.
- **Administrator Rights Required:** Creating a system-wide TUN interface and routes on Windows requires UAC elevation on startup.
- **UDP Blocked While Connected:** Because Windscribe HTTPS proxies carry TCP only, UDP traffic is blocked while connected to prevent leaks.
- **Direct Fallback on Engine Stop:** To keep your internet working, if `sing-box.exe` stops unexpectedly, traffic falls back to direct and Phoenix displays a `Not protected` warning.

---

## Credits

- [**WindBro**](https://github.com/rasool-mrr/windbro) by `rasool-mrr` — Reference architecture and core feature inspiration.
- [**access**](https://github.com/acylicide/access) by `acylicide` — Original unofficial Windscribe HTTPS proxy client concept.
- [**sing-box**](https://github.com/SagerNet/sing-box) — Core tunneling engine.
- [**Flet**](https://flet.dev) — Python UI framework.

---

## License

Licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)**. See [LICENSE](LICENSE) and [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) for details.
