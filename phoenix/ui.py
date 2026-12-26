"""Phoenix Dark UI built with Flet."""

from concurrent.futures import ThreadPoolExecutor
import logging
from pathlib import Path
import threading

import flet as ft

from phoenix.config_builder import build_sing_box_config, write_sing_box_config
from phoenix.constants import (
    APP_NAME,
    APP_VERSION,
    ICON_FILE_NAME,
    get_app_root,
    get_asset_path,
)
from phoenix.diagnostics import build_diagnostics_report
from phoenix.engine import SingBoxEngine
from phoenix.net_utils import measure_tcp_latency, reset_network, verify_connection
from phoenix.secrets_store import SecretsStore, SessionData, get_data_dir
from phoenix.tray import PhoenixTray
from phoenix.windscribe_api import (
    CaptchaChallenge,
    CaptchaRequiredError,
    ProxyLocation,
    TwoFactorRequiredError,
    WindscribeApiError,
    WindscribeClient,
)

BG_CANVAS = "#0B0B0F"
BG_SURFACE = "#14141C"
BORDER_SUBTLE = "#262635"
PHOENIX_ORANGE = "#FF5A1F"
PHOENIX_RED = "#FF3B1F"
TEXT_PRIMARY = "#F9FAFB"
TEXT_MUTED = "#9CA3AF"
STATUS_GREEN = "#22C55E"
STATUS_AMBER = "#F59E0B"
STATUS_RED = "#EF4444"


def _setup_app_logger(log_file: Path) -> logging.Logger:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("phoenix")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        handler = logging.FileHandler(log_file, encoding="utf-8")
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        )
        logger.addHandler(handler)
    return logger


class PhoenixApp:
    """Main Flet controller for Phoenix."""

    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.store = SecretsStore()
        self.api = WindscribeClient()

        log_dir = get_app_root() / "logs"
        self.app_log_path = log_dir / "phoenix.log"
        self.engine_log_path = log_dir / "engine.log"
        self.logger = _setup_app_logger(self.app_log_path)

        prefs = self.store.load_prefs()
        self.favorites: set[str] = set(prefs.get("favorites", []))
        self.last_location_id: str | None = prefs.get("last_location_id")

        self.session: SessionData | None = self.store.load_session()
        self.locations: list[ProxyLocation] = []
        self.selected_location: ProxyLocation | None = None
        self.search_query = ""
        self.filter_mode = "all"  # "all" | "favorites"
        self.sort_mode = "latency"  # "latency" | "name"
        self.testing_latency = False
        self.status = "Disconnected"
        self.public_ip: str | None = None
        self.warning_text: str | None = None
        self.current_tab = "home"
        self._quitting = False

        self.engine = SingBoxEngine(
            on_unexpected_stop=self._handle_engine_unexpected_stop,
            on_restart_success=self._handle_engine_restart_success,
            on_restart_exhausted=self._handle_engine_restart_exhausted,
        )

        self.tray = PhoenixTray(
            on_show=self._show_from_tray,
            on_toggle_connect=self._toggle_connection,
            on_reset_network=self._on_reset_network,
            on_quit=self._quit_from_tray,
            get_status=lambda: self.status,
        )

        self._configure_page()
        self._build_layout()
        self.tray.start()
        self.render()

        if self.session is not None:
            threading.Thread(target=self._load_locations_async, daemon=True).start()

    def _configure_page(self) -> None:
        self.page.title = APP_NAME
        self.page.theme_mode = ft.ThemeMode.DARK
        self.page.bgcolor = BG_CANVAS
        self.page.window.width = 460
        self.page.window.height = 720
        self.page.window.resizable = False
        self.page.window.prevent_close = True
        self.page.padding = 16
        self.page.on_window_event = self._on_window_event

        icon_path = get_asset_path(ICON_FILE_NAME)
        if icon_path.exists():
            self.page.window.icon = str(icon_path)

    def _on_window_event(self, e: ft.WindowEvent) -> None:
        if e.data == "close":
            if self._quitting:
                self.shutdown()
            else:
                self.page.window.visible = False
                self._safe_update()

    def _show_from_tray(self) -> None:
        self.page.window.visible = True
        self.page.window.minimized = False
        self.page.window.to_front()
        self._safe_update()

    def _quit_from_tray(self) -> None:
        self._quitting = True
        self.shutdown()
        self.page.window.prevent_close = False
        self.page.window.close()

    def shutdown(self) -> None:
        """Disconnect cleanly and release tray/engine/API resources."""
        self.logger.info("Shutting down Phoenix...")
        self.engine.stop()
        self.tray.stop()
        self.api.close()

    def _build_layout(self) -> None:
        self.root_container = ft.Column(expand=True, spacing=12)
        self.page.add(self.root_container)

    def _safe_update(self) -> None:
        try:
            self.page.update()
        except Exception:
            pass

    def render(self) -> None:
        """Re-render the active view based on authentication and tab state."""
        self.root_container.controls.clear()
        if self.session is None:
            self.root_container.controls.append(self._build_login_view())
        else:
            self.root_container.controls.append(self._build_header())
            if self.current_tab == "logs":
                self.root_container.controls.append(self._build_logs_view())
            else:
                self.root_container.controls.append(self._build_main_view())
        self.tray.refresh()
        self._safe_update()

    def _build_header(self) -> ft.Control:
        return ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Row(
                    spacing=8,
                    controls=[
                        ft.Icon(
                            ft.Icons.LOCAL_FIRE_DEPARTMENT,
                            color=PHOENIX_ORANGE,
                            size=24,
                        ),
                        ft.Text(
                            APP_NAME,
                            size=18,
                            weight=ft.FontWeight.BOLD,
                            color=TEXT_PRIMARY,
                        ),
                    ],
                ),
                ft.Row(
                    spacing=4,
                    controls=[
                        ft.TextButton("Home", on_click=lambda _: self._switch_tab("home")),
                        ft.TextButton("Logs", on_click=lambda _: self._switch_tab("logs")),
                        ft.TextButton("Sign out", on_click=lambda _: self._sign_out()),
                        ft.IconButton(
                            ft.Icons.POWER_SETTINGS_NEW,
                            tooltip="Quit Phoenix",
                            icon_color=TEXT_MUTED,
                            on_click=lambda _: self._quit_from_tray(),
                        ),
                    ],
                ),
            ],
        )

    def _switch_tab(self, tab: str) -> None:
        self.current_tab = tab
        self.render()

    def _build_login_view(self) -> ft.Control:
        self.username_field = ft.TextField(
            label="Username",
            border_color=BORDER_SUBTLE,
            focused_border_color=PHOENIX_ORANGE,
        )
        self.password_field = ft.TextField(
            label="Password",
            password=True,
            can_reveal_password=True,
            border_color=BORDER_SUBTLE,
            focused_border_color=PHOENIX_ORANGE,
        )
        self.twofa_field = ft.TextField(
            label="2FA Code (optional)",
            border_color=BORDER_SUBTLE,
            focused_border_color=PHOENIX_ORANGE,
        )
        self.login_error = ft.Text("", color=STATUS_RED, size=12, visible=False)
        self.login_btn = ft.ElevatedButton(
            "Sign In",
            bgcolor=PHOENIX_ORANGE,
            color="#FFFFFF",
            height=44,
            width=float("inf"),
            on_click=lambda _: self._on_login_click(),
        )

        return ft.Container(
            expand=True,
            alignment=ft.alignment.center,
            content=ft.Container(
                padding=24,
                border_radius=16,
                bgcolor=BG_SURFACE,
                border=ft.border.all(1, BORDER_SUBTLE),
                content=ft.Column(
                    tight=True,
                    spacing=12,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Icon(
                            ft.Icons.LOCAL_FIRE_DEPARTMENT,
                            color=PHOENIX_ORANGE,
                            size=42,
                        ),
                        ft.Text(
                            "Sign in to Windscribe",
                            size=20,
                            weight=ft.FontWeight.BOLD,
                            color=TEXT_PRIMARY,
                        ),
                        ft.Text(
                            "Use your own Windscribe account. Your password is never saved.",
                            size=12,
                            color=TEXT_MUTED,
                            text_align=ft.TextAlign.CENTER,
                        ),
                        self.username_field,
                        self.password_field,
                        self.twofa_field,
                        self.login_error,
                        self.login_btn,
                    ],
                ),
            ),
        )

    def _on_login_click(
        self,
        secure_token: str | None = None,
        captcha_solution: str | None = None,
    ) -> None:
        username = self.username_field.value or ""
        password = self.password_field.value or ""
        twofa = self.twofa_field.value or ""

        self.login_error.visible = False
        self.login_btn.disabled = True
        self._safe_update()

        def worker() -> None:
            try:
                session = self.api.login(
                    username=username,
                    password=password,
                    two_fa=twofa or None,
                    secure_token=secure_token,
                    captcha_solution=captcha_solution,
                )
                self.store.save_session(session)
                self.session = session
                self.logger.info("Signed in as %s", session.username)
                self._load_locations_async()
                self.render()
            except CaptchaRequiredError as err:
                self._show_captcha_dialog(err.challenge)
            except TwoFactorRequiredError as err:
                self._show_login_error(str(err))
            except WindscribeApiError as err:
                self._show_login_error(str(err))
            except Exception as err:
                self._show_login_error(f"Connection error: {err}")
            finally:
                self.login_btn.disabled = False
                self._safe_update()

        threading.Thread(target=worker, daemon=True).start()

    def _show_login_error(self, message: str) -> None:
        self.login_error.value = message
        self.login_error.visible = True
        self._safe_update()

    def _show_captcha_dialog(self, challenge: CaptchaChallenge) -> None:
        solution_field = ft.TextField(
            label="Captcha slider offset / solution",
            hint_text="Enter the numeric offset shown by the puzzle",
        )
        controls: list[ft.Control] = [
            ft.Text("Please solve the Windscribe captcha manually:", size=12),
        ]
        if challenge.background_b64:
            controls.append(
                ft.Image(src_base64=challenge.background_b64, width=280, fit=ft.ImageFit.CONTAIN)
            )
        if challenge.slider_b64:
            controls.append(
                ft.Image(src_base64=challenge.slider_b64, width=60, fit=ft.ImageFit.CONTAIN)
            )
        controls.append(solution_field)

        def submit(_: ft.ControlEvent) -> None:
            dlg.open = False
            self._safe_update()
            self._on_login_click(
                secure_token=challenge.secure_token,
                captcha_solution=(solution_field.value or "").strip(),
            )

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Manual Captcha Required"),
            content=ft.Column(tight=True, spacing=8, controls=controls),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: self._close_dialog(dlg)),
                ft.ElevatedButton("Submit", bgcolor=PHOENIX_ORANGE, color="#FFFFFF", on_click=submit),
            ],
        )
        self.page.overlay.append(dlg)
        dlg.open = True
        self._safe_update()

    def _close_dialog(self, dlg: ft.AlertDialog) -> None:
        dlg.open = False
        self._safe_update()

    def _sign_out(self) -> None:
        self.engine.stop()
        self.store.clear_session()
        self.session = None
        self.locations = []
        self.selected_location = None
        self.status = "Disconnected"
        self.public_ip = None
        self.warning_text = None
        self.logger.info("Signed out.")
        self.render()

    def _load_locations_async(self) -> None:
        if self.session is None:
            return
        try:
            locs = self.api.get_locations(self.session)
            self.locations = locs
            if self.last_location_id:
                match = next(
                    (l for l in locs if l.location_id == self.last_location_id),
                    None,
                )
                if match:
                    self.selected_location = match
            if locs and self.selected_location is None:
                self.selected_location = locs[0]
            self.render()
            self._run_latency_tests_async()
        except Exception as exc:
            self.logger.warning("Failed to load locations: %s", exc)

    def _run_latency_tests_async(self) -> None:
        if self.testing_latency or not self.locations:
            return
        self.testing_latency = True
        self.render()

        def worker() -> None:
            def probe(loc: ProxyLocation) -> None:
                loc.latency_ms = measure_tcp_latency(loc.hostname, loc.port, timeout=1.5)

            with ThreadPoolExecutor(max_workers=12) as pool:
                list(pool.map(probe, self.locations))
            self.testing_latency = False
            self.render()

        threading.Thread(target=worker, daemon=True).start()

    def _get_visible_locations(self) -> list[ProxyLocation]:
        items = list(self.locations)
        if self.filter_mode == "favorites":
            items = [l for l in items if l.location_id in self.favorites]
        if self.search_query:
            q = self.search_query.lower()
            items = [l for l in items if q in l.name.lower()]
        if self.sort_mode == "latency":
            items.sort(key=lambda l: (l.latency_ms is None, l.latency_ms or 999999, l.name))
        else:
            items.sort(key=lambda l: l.name)
        return items

    def _toggle_favorite(self, location_id: str) -> None:
        if location_id in self.favorites:
            self.favorites.remove(location_id)
        else:
            self.favorites.add(location_id)
        self.store.save_prefs(sorted(self.favorites), self.last_location_id)
        self.render()

    def _build_main_view(self) -> ft.Control:
        status_color = {
            "Protected": STATUS_GREEN,
            "Connecting...": STATUS_AMBER,
            "Verifying...": STATUS_AMBER,
            "Not protected": STATUS_RED,
        }.get(self.status, TEXT_MUTED)

        is_active = self.status in ("Protected", "Connecting...", "Verifying...")
        btn_gradient = ft.LinearGradient(
            begin=ft.alignment.top_left,
            end=ft.alignment.bottom_right,
            colors=[PHOENIX_RED, PHOENIX_ORANGE] if not is_active else [STATUS_GREEN, "#16A34A"],
        )

        controls: list[ft.Control] = []

        if self.warning_text:
            controls.append(
                ft.Container(
                    padding=10,
                    border_radius=10,
                    bgcolor="#3B1219",
                    border=ft.border.all(1, STATUS_RED),
                    content=ft.Row(
                        spacing=8,
                        controls=[
                            ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color=STATUS_RED, size=18),
                            ft.Text(self.warning_text, color="#FCA5A5", size=12, expand=True),
                        ],
                    ),
                )
            )

        hero = ft.Container(
            padding=16,
            border_radius=16,
            bgcolor=BG_SURFACE,
            border=ft.border.all(1, BORDER_SUBTLE),
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=8,
                controls=[
                    ft.Text(self.status, size=18, weight=ft.FontWeight.BOLD, color=status_color),
                    ft.Container(
                        width=104,
                        height=104,
                        border_radius=52,
                        gradient=btn_gradient,
                        animate=ft.Animation(300, ft.AnimationCurve.EASE_OUT),
                        shadow=ft.BoxShadow(
                            spread_radius=2,
                            blur_radius=18,
                            color="#FF5A1F55" if not is_active else "#22C55E55",
                        ),
                        alignment=ft.alignment.center,
                        on_click=lambda _: self._toggle_connection(),
                        content=ft.Column(
                            tight=True,
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=[
                                ft.Icon(ft.Icons.POWER_SETTINGS_NEW, color="#FFFFFF", size=32),
                                ft.Text(
                                    "Disconnect" if is_active else "Connect",
                                    color="#FFFFFF",
                                    size=12,
                                    weight=ft.FontWeight.BOLD,
                                ),
                            ],
                        ),
                    ),
                    ft.Text(
                        f"Public IP: {self.public_ip or 'Not verified'}",
                        size=12,
                        color=TEXT_PRIMARY if self.public_ip else TEXT_MUTED,
                    ),
                    ft.Text(
                        f"Server: {self.selected_location.name if self.selected_location else 'None selected'}",
                        size=12,
                        color=TEXT_MUTED,
                    ),
                ],
            ),
        )
        controls.append(hero)

        controls.append(
            ft.TextField(
                hint_text="Search locations...",
                value=self.search_query,
                dense=True,
                border_color=BORDER_SUBTLE,
                focused_border_color=PHOENIX_ORANGE,
                on_change=self._on_search_change,
            )
        )

        controls.append(
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Row(
                        spacing=4,
                        controls=[
                            ft.TextButton(
                                "All",
                                on_click=lambda _: self._set_filter("all"),
                            ),
                            ft.TextButton(
                                f"Favorites ({len(self.favorites)})",
                                on_click=lambda _: self._set_filter("favorites"),
                            ),
                        ],
                    ),
                    ft.Row(
                        spacing=4,
                        controls=[
                            ft.TextButton(
                                "Sort: Fastest" if self.sort_mode == "latency" else "Sort: A-Z",
                                on_click=lambda _: self._toggle_sort(),
                            ),
                            ft.IconButton(
                                ft.Icons.SPEED,
                                tooltip="Test Latency",
                                icon_color=PHOENIX_ORANGE if not self.testing_latency else TEXT_MUTED,
                                disabled=self.testing_latency,
                                on_click=lambda _: self._run_latency_tests_async(),
                            ),
                        ],
                    ),
                ],
            )
        )

        loc_list = ft.ListView(expand=True, spacing=6)
        for loc in self._get_visible_locations():
            selected = self.selected_location and self.selected_location.location_id == loc.location_id
            is_fav = loc.location_id in self.favorites
            is_last = loc.location_id == self.last_location_id

            if loc.latency_ms is None:
                lat_text, lat_color = "--", TEXT_MUTED
            elif loc.latency_ms < 120:
                lat_text, lat_color = f"{loc.latency_ms} ms", STATUS_GREEN
            elif loc.latency_ms < 250:
                lat_text, lat_color = f"{loc.latency_ms} ms", STATUS_AMBER
            else:
                lat_text, lat_color = f"{loc.latency_ms} ms", STATUS_RED

            loc_list.controls.append(
                ft.Container(
                    padding=ft.padding.symmetric(horizontal=10, vertical=8),
                    border_radius=10,
                    bgcolor="#1E1E2B" if selected else BG_SURFACE,
                    border=ft.border.all(1, PHOENIX_ORANGE if selected else BORDER_SUBTLE),
                    on_click=lambda _, l=loc: self._select_location(l),
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Row(
                                spacing=6,
                                expand=True,
                                controls=[
                                    ft.IconButton(
                                        ft.Icons.STAR if is_fav else ft.Icons.STAR_BORDER,
                                        icon_color=PHOENIX_ORANGE if is_fav else TEXT_MUTED,
                                        icon_size=18,
                                        on_click=lambda _, lid=loc.location_id: self._toggle_favorite(lid),
                                    ),
                                    ft.Text(loc.name, size=13, color=TEXT_PRIMARY, expand=True),
                                    ft.Text(
                                        "Last" if is_last else "",
                                        size=10,
                                        color=PHOENIX_ORANGE,
                                    ),
                                ],
                            ),
                            ft.Text(lat_text, size=11, color=lat_color),
                        ],
                    ),
                )
            )

        controls.append(ft.Container(expand=True, content=loc_list))
        controls.append(
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.OutlinedButton(
                        "Reset Network",
                        icon=ft.Icons.REFRESH,
                        on_click=lambda _: self._on_reset_network(),
                    ),
                    ft.Text(f"v{APP_VERSION}", size=11, color=TEXT_MUTED),
                ],
            )
        )
        return ft.Column(expand=True, spacing=8, controls=controls)

    def _set_filter(self, mode: str) -> None:
        self.filter_mode = mode
        self.render()

    def _toggle_sort(self) -> None:
        self.sort_mode = "name" if self.sort_mode == "latency" else "latency"
        self.render()

    def _on_search_change(self, e: ft.ControlEvent) -> None:
        self.search_query = e.control.value or ""
        self.render()

    def _select_location(self, loc: ProxyLocation) -> None:
        self.selected_location = loc
        self.last_location_id = loc.location_id
        self.store.save_prefs(sorted(self.favorites), self.last_location_id)
        self.render()

    def _toggle_connection(self) -> None:
        if self.status in ("Protected", "Connecting...", "Verifying..."):
            self.engine.stop()
            self.status = "Disconnected"
            self.public_ip = None
            self.warning_text = None
            self.logger.info("Disconnected by user.")
            self.render()
            return

        if not self.selected_location or not self.session:
            self.warning_text = "Please select a location before connecting."
            self.render()
            return

        self.warning_text = None
        self.status = "Connecting..."
        self.public_ip = None
        self.render()

        loc = self.selected_location
        session = self.session

        def worker() -> None:
            try:
                cfg = build_sing_box_config(loc, session, log_path=self.engine_log_path)
                cfg_path = write_sing_box_config(cfg, get_data_dir() / "sing-box.json")
                self.engine.start(cfg_path)

                self.status = "Verifying..."
                self.render()

                result = verify_connection()
                if result.verified:
                    self.status = "Protected"
                    self.public_ip = result.public_ip
                    self.last_location_id = loc.location_id
                    self.store.save_prefs(sorted(self.favorites), self.last_location_id)
                    self.logger.info("Connected & verified (%s): %s", loc.name, result.public_ip)
                else:
                    self.engine.stop()
                    self.status = "Not protected"
                    self.warning_text = result.error or "Connection could not be verified."
                    self.logger.warning("Verification failed: %s", self.warning_text)
            except Exception as exc:
                self.engine.stop()
                self.status = "Not protected"
                self.warning_text = f"Failed to start engine: {exc}"
                self.logger.error("Connect error: %s", exc)
            self.render()

        threading.Thread(target=worker, daemon=True).start()

    def _handle_engine_unexpected_stop(self, attempt: int, max_attempts: int) -> None:
        self.status = "Not protected"
        self.public_ip = None
        self.warning_text = (
            f"Not protected — Engine stopped. Traffic is going direct. "
            f"(Restarting {attempt}/{max_attempts}...)"
        )
        self.logger.warning(self.warning_text)
        self.render()

    def _handle_engine_restart_success(self) -> None:
        result = verify_connection()
        if result.verified:
            self.status = "Protected"
            self.public_ip = result.public_ip
            self.warning_text = None
            self.logger.info("Engine recovered and verified: %s", result.public_ip)
        else:
            self.status = "Not protected"
            self.warning_text = "Engine restarted, but verification failed."
        self.render()

    def _handle_engine_restart_exhausted(self) -> None:
        self.status = "Not protected"
        self.public_ip = None
        self.warning_text = (
            "Not protected — Engine stopped and automatic restarts failed. "
            "Traffic is going direct."
        )
        self.logger.error(self.warning_text)
        self.render()

    def _on_reset_network(self) -> None:
        self.engine.stop()
        actions = reset_network()
        self.status = "Disconnected"
        self.public_ip = None
        self.warning_text = None
        self.logger.info("Network reset: %s", "; ".join(actions))
        self.render()

    def _copy_diagnostics(self) -> None:
        report = build_diagnostics_report(
            status=self.status,
            public_ip=self.public_ip,
            selected_location=self.selected_location.name if self.selected_location else None,
            app_log_path=self.app_log_path,
            engine_log_path=self.engine_log_path,
        )
        self.page.set_clipboard(report)
        self.page.open(
            ft.SnackBar(ft.Text("Diagnostics copied to clipboard (credentials redacted)."))
        )

    def _build_logs_view(self) -> ft.Control:
        app_text = (
            self.app_log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
            if self.app_log_path.exists()
            else "No application logs yet."
        )
        engine_text = (
            self.engine_log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
            if self.engine_log_path.exists()
            else "No engine logs yet."
        )
        return ft.Column(
            expand=True,
            spacing=10,
            controls=[
                ft.Row(
                    wrap=True,
                    spacing=8,
                    controls=[
                        ft.ElevatedButton(
                            "Copy Diagnostics",
                            icon=ft.Icons.COPY,
                            bgcolor=PHOENIX_ORANGE,
                            color="#FFFFFF",
                            on_click=lambda _: self._copy_diagnostics(),
                        ),
                        ft.OutlinedButton(
                            "Reset Network",
                            icon=ft.Icons.REFRESH,
                            on_click=lambda _: self._on_reset_network(),
                        ),
                        ft.OutlinedButton(
                            "Refresh",
                            on_click=lambda _: self.render(),
                        ),
                    ],
                ),
                ft.Text("App Log", size=13, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                ft.Container(
                    expand=True,
                    padding=10,
                    border_radius=10,
                    bgcolor=BG_SURFACE,
                    border=ft.border.all(1, BORDER_SUBTLE),
                    content=ft.ListView(
                        controls=[ft.Text(app_text, size=11, selectable=True, font_family="monospace")]
                    ),
                ),
                ft.Text("Engine Log", size=13, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                ft.Container(
                    expand=True,
                    padding=10,
                    border_radius=10,
                    bgcolor=BG_SURFACE,
                    border=ft.border.all(1, BORDER_SUBTLE),
                    content=ft.ListView(
                        controls=[ft.Text(engine_text, size=11, selectable=True, font_family="monospace")]
                    ),
                ),
            ],
        )
