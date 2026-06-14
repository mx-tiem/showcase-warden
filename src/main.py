"""
main.py – Entry point for Dojo Warden.

Boots the PySide6 application, shows the lock screen, starts the hotkey
blocker, and launches the callback HTTP server.

Run with:  python -m src.main
"""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import Slot
from PySide6.QtWidgets import QApplication

from src.admin_panel import AdminPanel
from src.api_client import ApiClient, LoginResult, User
from src.callback_server import CallbackServer
from src.game_monitor import GameMonitor
from src.hotkey_blocker import HotkeyBlocker
from src.lock_screen import LockScreen
from src.notification_bubble import NotificationBubble
from src.notification_scheduler import NotificationScheduler
from src.session_manager import SessionManager

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "settings.json"


def _load_config() -> dict:
    """Load settings.json from the config/ directory next to the project root."""
    if not _CONFIG_PATH.exists():
        print(
            f"[dojo-warden] ERROR: Config not found at {_CONFIG_PATH}\n"
            "  Copy config/settings.example.json → config/settings.json and edit it.",
            file=sys.stderr,
        )
        sys.exit(1)

    logger.info("Loading config from %s", _CONFIG_PATH)
    with open(_CONFIG_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def _save_config(config: dict) -> None:
    """Write config back to settings.json."""
    with open(_CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(config, fh, indent=4, ensure_ascii=False)
        fh.write("\n")


def _prompt_admin_password(config: dict) -> None:
    """If admin_password_hash is empty, prompt the user to set one (first-run setup)."""
    import getpass
    import hashlib

    print("\n" + "=" * 60)
    print("  DOJO WARDEN — First-time setup")
    print("=" * 60)
    print("\n  No offline admin password has been configured.")
    print("  This password lets you unlock PCs when the API is down.\n")

    while True:
        password = getpass.getpass("  Enter admin password: ")
        if not password:
            print("  Password cannot be empty. Try again.\n")
            continue
        confirm = getpass.getpass("  Confirm admin password: ")
        if password != confirm:
            print("  Passwords do not match. Try again.\n")
            continue
        break

    pw_hash = hashlib.sha256(password.encode()).hexdigest()
    config["admin_password_hash"] = pw_hash
    _save_config(config)
    print(f"\n  [+] Admin password saved (hash: {pw_hash[:16]}…)")
    print("=" * 60 + "\n")


# ---------------------------------------------------------------------------
# Application wiring
# ---------------------------------------------------------------------------

class WardenApp:
    """Wires together all components and manages the lock/unlock lifecycle."""

    def __init__(self, config: dict) -> None:
        self._config = config

        # Core components
        self._api_client = ApiClient(
            base_url=config["api_base_url"],
            machine_id=config["machine_id"],
            dojo_api_secret=config.get("dojo_api_secret", ""),
        )
        self._session_mgr = SessionManager()
        self._hotkey_blocker = HotkeyBlocker()
        self._lock_screen = LockScreen(
            api_client=self._api_client,
            admin_password_hash=config.get("admin_password_hash", ""),
        )
        self._callback_server = CallbackServer(
            port=config["callback_port"],
            secret=config["callback_secret"],
            session_manager=self._session_mgr,
        )
        self._game_monitor = GameMonitor(api_client=self._api_client)
        self._notification_bubble = NotificationBubble()
        self._notification_scheduler = NotificationScheduler(self._notification_bubble)
        self._admin_panel = AdminPanel()

        # Connect signals
        self._lock_screen.login_success.connect(self._on_login_success)
        self._lock_screen.admin_unlock.connect(self._on_admin_unlock)
        self._session_mgr.session_ended.connect(self._on_session_ended)
        self._callback_server.bridge.lock_requested.connect(self._on_lock_requested)
        self._callback_server.bridge.reservation_ended.connect(self._on_reservation_ended)
        self._callback_server.bridge.session_extended.connect(self._on_session_extended)
        self._callback_server.bridge.shutdown_requested.connect(self._on_remote_shutdown)
        self._callback_server.bridge.restart_requested.connect(self._on_remote_restart)
        self._admin_panel.shutdown_requested.connect(self._on_shutdown_requested)
        self._admin_panel.logout_requested.connect(self._on_logout_requested)
        self._notification_bubble.countdown_finished.connect(self._on_countdown_finished)

    # -- public -----------------------------------------------------------

    def start(self) -> None:
        """Activate the lock screen and start background services."""
        self._lock_screen.activate()
        self._hotkey_blocker.install()
        self._hotkey_blocker.hide_taskbar()
        self._callback_server.start()

        # Report this warden instance to the API
        self._api_client.report_self(
            callback_port=self._config["callback_port"],
            callback_secret=self._config["callback_secret"],
        )

    # -- slots ------------------------------------------------------------

    @Slot(object)
    def _on_login_success(self, result: LoginResult) -> None:
        """User authenticated successfully — unlock the desktop."""
        self._lock_screen.deactivate()
        self._hotkey_blocker.uninstall()
        self._hotkey_blocker.show_taskbar()

        if result.is_admin:
            # Online admin — no restrictions, no reservation session
            logger.info("Online admin '%s' – unlocking with full privileges", result.user.username)
            self._session_mgr.start_admin_session(result.user)
            self._game_monitor.start(result.user.id)
            self._admin_panel.show_panel()
            return

        self._session_mgr.start_session(result.reservation, result.token, result.user)
        self._game_monitor.start(result.user.id)
        self._notification_scheduler.start(result.reservation.end_time)

    @Slot()
    def _on_session_ended(self) -> None:
        """Session over — re-lock the desktop."""
        self._notification_scheduler.stop()
        self._game_monitor.stop()
        self._api_client.notify_user_logged_out()
        self._api_client.clear_token()
        self._admin_panel.hide_panel()
        self._lock_screen.activate()
        self._hotkey_blocker.install()
        self._hotkey_blocker.hide_taskbar()

    @Slot()
    def _on_admin_unlock(self) -> None:
        """Offline admin authenticated — unlock without a reservation."""
        logger.info("Admin override – unlocking PC (no reservation)")
        self._lock_screen.deactivate()
        self._hotkey_blocker.uninstall()
        self._hotkey_blocker.show_taskbar()
        user = User(id=0, email="", username="offline-admin", role="admin")
        self._session_mgr.start_admin_session(user)
        self._game_monitor.start(user.id)
        self._admin_panel.show_panel()

    @Slot()
    def _on_lock_requested(self) -> None:
        """API pushed a lock command — end any session and re-lock the desktop."""
        logger.info("Lock command received from API")
        self._notification_scheduler.stop()
        self._game_monitor.stop()
        self._session_mgr.end_session()
        self._api_client.notify_user_logged_out()
        self._api_client.clear_token()
        self._admin_panel.hide_panel()
        self._lock_screen.activate()
        self._hotkey_blocker.install()
        self._hotkey_blocker.hide_taskbar()

    @Slot()
    def _on_reservation_ended(self) -> None:
        """API signalled that the reservation has ended — show countdown, then lock."""
        logger.info("Reservation ended – starting final countdown")
        self._notification_scheduler.show_final_countdown()

    @Slot(str)
    def _on_session_extended(self, new_end_time: str) -> None:
        """API signalled that the session was extended — reschedule notifications."""
        logger.info("Session extended – new end_time: %s", new_end_time)
        self._session_mgr.update_end_time(new_end_time)
        self._notification_scheduler.start(new_end_time)

    @Slot()
    def _on_countdown_finished(self) -> None:
        """Final 10→0 countdown reached zero — kill games and lock out."""
        logger.info("Countdown finished – terminating all games and locking PC")
        self._game_monitor.terminate_all_games()
        self._game_monitor.stop()
        self._session_mgr.end_session()
        self._api_client.notify_user_logged_out()
        self._api_client.clear_token()
        self._admin_panel.hide_panel()
        self._lock_screen.activate()
        self._hotkey_blocker.install()
        self._hotkey_blocker.hide_taskbar()

    @Slot()
    def _on_logout_requested(self) -> None:
        """Admin clicked 'Log Out' \u2014 re-lock the desktop."""
        logger.info("Logout requested by admin")
        self._notification_scheduler.stop()
        self._game_monitor.stop()
        self._session_mgr.end_session(emit_signal=False)
        self._api_client.notify_user_logged_out()
        self._admin_panel.hide_panel()
        self._lock_screen.activate()
        self._hotkey_blocker.install()
        self._hotkey_blocker.hide_taskbar()

    @Slot()
    def _on_shutdown_requested(self) -> None:
        """Admin clicked 'Turn Off Application' — quit cleanly."""
        logger.info("Shutdown requested by admin")
        self._admin_panel.hide_panel()
        self._hotkey_blocker.uninstall()
        self._hotkey_blocker.show_taskbar()
        QApplication.quit()

    @Slot()
    def _on_remote_shutdown(self) -> None:
        """API pushed a shutdown command — shut down the PC."""
        logger.info("Remote shutdown command received from API")
        os.system("shutdown /s /t 5 /c \"Dojo Warden: Shutdown requested by admin.\"")

    @Slot()
    def _on_remote_restart(self) -> None:
        """API pushed a restart command — restart the PC."""
        logger.info("Remote restart command received from API")
        os.system("shutdown /r /t 5 /c \"Dojo Warden: Restart requested by admin.\"")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    config = _load_config()

    # --- First-run: prompt for admin password if not yet configured ---
    if not config.get("admin_password_hash"):
        _prompt_admin_password(config)

    # --- Boot lockdown toggle ---
    if not config.get("boot_lockdown_enabled", True):
        logger.info("boot_lockdown_enabled is False – skipping startup registration, but continuing.")

    logger.info(
        "Starting Dojo Warden – PC %s (machine_id=%s), API=%s, callback port=%s",
        config["pc_id"],
        config["machine_id"],
        config["api_base_url"],
        config["callback_port"],
    )

    app = QApplication(sys.argv)
    warden = WardenApp(config)
    warden.start()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
