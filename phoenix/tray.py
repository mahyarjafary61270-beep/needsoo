"""Windows system tray integration for Phoenix."""

import threading
from typing import Callable

from PIL import Image
import pystray

from phoenix.constants import APP_NAME, ICON_FILE_NAME, get_asset_path


class PhoenixTray:
    """Manages the system tray icon and quick-action menu."""

    def __init__(
        self,
        on_show: Callable[[], None],
        on_toggle_connect: Callable[[], None],
        on_reset_network: Callable[[], None],
        on_quit: Callable[[], None],
        get_status: Callable[[], str],
    ) -> None:
        self._on_show = on_show
        self._on_toggle_connect = on_toggle_connect
        self._on_reset_network = on_reset_network
        self._on_quit = on_quit
        self._get_status = get_status
        self._icon: pystray.Icon | None = None

    def start(self) -> None:
        """Start the system tray icon in a background thread."""
        if self._icon is not None:
            return
        icon_path = get_asset_path(ICON_FILE_NAME)
        if not icon_path.exists():
            return
        image = Image.open(icon_path)
        menu = pystray.Menu(
            pystray.MenuItem("Show Phoenix", lambda: self._on_show(), default=True),
            pystray.MenuItem(
                lambda _: f"Status: {self._get_status()}",
                None,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda _: (
                    "Disconnect"
                    if self._get_status() in ("Protected", "Connecting...", "Verifying...")
                    else "Connect"
                ),
                lambda: self._on_toggle_connect(),
            ),
            pystray.MenuItem("Reset Network", lambda: self._on_reset_network()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda: self._on_quit()),
        )
        self._icon = pystray.Icon(APP_NAME, image, APP_NAME, menu)
        threading.Thread(target=self._icon.run, daemon=True).start()

    def refresh(self) -> None:
        """Refresh dynamic tray menu labels."""
        if self._icon is not None:
            try:
                self._icon.update_menu()
            except Exception:
                pass

    def stop(self) -> None:
        """Stop and remove the tray icon."""
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
