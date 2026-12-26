"""sing-box subprocess lifecycle manager with crash detection and limited restarts."""

import atexit
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Callable

from phoenix.constants import get_sing_box_path
from phoenix.net_utils import reset_network

MAX_RESTART_ATTEMPTS = 3


class SingBoxEngine:
    """Controls the sing-box.exe process and monitors unexpected termination."""

    def __init__(
        self,
        binary_path: Path | None = None,
        on_unexpected_stop: Callable[[int, int], None] | None = None,
        on_restart_success: Callable[[], None] | None = None,
        on_restart_exhausted: Callable[[], None] | None = None,
    ) -> None:
        self._binary_path = binary_path or get_sing_box_path()
        self._on_unexpected_stop = on_unexpected_stop
        self._on_restart_success = on_restart_success
        self._on_restart_exhausted = on_restart_exhausted

        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._config_path: Path | None = None
        self._stopping = False
        self._monitor_thread: threading.Thread | None = None
        atexit.register(self.stop)

    @property
    def is_running(self) -> bool:
        """Return True if the sing-box process is currently alive."""
        with self._lock:
            return self._process is not None and self._process.poll() is None

    def start(self, config_path: Path) -> None:
        """Start sing-box with the given configuration file."""
        if not self._binary_path.exists():
            raise FileNotFoundError(f"sing-box binary not found at {self._binary_path}")

        self.stop()
        with self._lock:
            self._stopping = False
            self._config_path = config_path
            self._process = self._spawn(config_path)
            self._monitor_thread = threading.Thread(
                target=self._monitor_loop,
                daemon=True,
            )
            self._monitor_thread.start()

    def _spawn(self, config_path: Path) -> subprocess.Popen:
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return subprocess.Popen(
            [str(self._binary_path), "run", "-c", str(config_path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags if sys.platform == "win32" else 0,
        )

    def _monitor_loop(self) -> None:
        attempts = 0
        while True:
            with self._lock:
                proc = self._process
                stopping = self._stopping
                cfg = self._config_path

            if stopping or proc is None:
                return

            ret = proc.poll()
            if ret is not None:
                # Engine stopped unexpectedly: ensure network is clean so traffic goes direct.
                reset_network()
                attempts += 1
                if self._on_unexpected_stop:
                    self._on_unexpected_stop(attempts, MAX_RESTART_ATTEMPTS)

                if attempts > MAX_RESTART_ATTEMPTS or cfg is None:
                    if self._on_restart_exhausted:
                        self._on_restart_exhausted()
                    return

                time.sleep(min(2.0 * attempts, 5.0))
                with self._lock:
                    if self._stopping:
                        return
                    try:
                        self._process = self._spawn(cfg)
                    except OSError:
                        if self._on_restart_exhausted:
                            self._on_restart_exhausted()
                        return

                time.sleep(1.5)
                if self.is_running and self._on_restart_success:
                    self._on_restart_success()
                    attempts = 0
                continue

            time.sleep(0.5)

    def stop(self) -> None:
        """Stop sing-box gracefully and clean up network state."""
        with self._lock:
            self._stopping = True
            proc = self._process
            self._process = None

        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)

        reset_network()
