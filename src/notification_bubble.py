"""
notification_bubble.py – Floating notification bubble for reservation warnings.

Shows timed alerts before a reservation ends and a final 10-second countdown.
Appears at the top-centre of the primary screen and auto-dismisses.

If an exclusive-fullscreen application is detected (e.g. certain games), the
visual overlay is skipped to avoid stealing focus — a sound alert is played
instead.  The overlay works normally for windowed/borderless games.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QScreen
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QLabel,
    QVBoxLayout,
    QWidget,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_fullscreen_app_running() -> bool:
    """Return True if an exclusive-fullscreen (D3D) app has the foreground.

    Uses SHQueryUserNotificationState which returns QUNS_RUNNING_D3D_FULL_SCREEN (3)
    or QUNS_BUSY (2) when a fullscreen app is active.
    """
    if sys.platform != "win32":
        return False
    try:
        state = ctypes.c_int(0)
        ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
        # 3 = QUNS_RUNNING_D3D_FULL_SCREEN (exclusive fullscreen only)
        return state.value == 3
    except Exception:
        return False


def _play_alert_sound() -> None:
    """Play the Windows exclamation sound (audible even in exclusive fullscreen)."""
    if sys.platform != "win32":
        return
    try:
        import winsound
        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------------

_BG = "#16213e"
_TEXT = "#e0e0e0"
_ACCENT = "#f0a500"
_URGENT = "#ff4444"


class NotificationBubble(QWidget):
    """Top-centre floating notification that warns the user about time remaining.

    Signals
    -------
    countdown_finished
        Emitted when the final 10→0 countdown reaches zero.
    """

    countdown_finished = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setFixedWidth(420)

        # ── card container ──
        self._card = QWidget()
        self._card.setObjectName("bubbleCard")

        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(20, 16, 20, 16)
        card_layout.setSpacing(6)

        # Title row
        self._title_label = QLabel()
        self._title_label.setObjectName("bubbleTitle")
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self._title_label)

        # Message row
        self._message_label = QLabel()
        self._message_label.setObjectName("bubbleMessage")
        self._message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message_label.setWordWrap(True)
        card_layout.addWidget(self._message_label)

        # Outer layout
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._card)
        self.setStyleSheet(f"background-color: {_BG}; border-radius: 14px;")

        # Drop shadow
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(30)
        shadow.setOffset(0, 4)
        shadow.setColor(Qt.GlobalColor.black)
        self.setGraphicsEffect(shadow)

        # Auto-dismiss timer
        self._dismiss_timer = QTimer(self)
        self._dismiss_timer.setSingleShot(True)
        self._dismiss_timer.timeout.connect(self.hide)

        # Countdown timer (ticks every 1 s during final countdown)
        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._tick_countdown)
        self._countdown_value: int = 0

        self._apply_style(_ACCENT)

    # -- public -----------------------------------------------------------

    def show_warning(self, minutes_left: int) -> None:
        """Display a reservation warning (e.g. '5 minutes remaining').

        If an exclusive-fullscreen app is running, the visual overlay is
        skipped (to avoid stealing focus) and only a sound alert is played.
        """
        self._countdown_timer.stop()
        self._dismiss_timer.stop()

        # Always play a sound — audible even in fullscreen
        _play_alert_sound()

        if _is_fullscreen_app_running():
            logger.info(
                "Fullscreen app detected – skipping visual for %d-min warning",
                minutes_left,
            )
            return

        self._apply_style(_ACCENT if minutes_left > 3 else _URGENT)

        self._title_label.setText("⏰  Session Ending Soon")
        self._message_label.setText(
            f"{minutes_left} minute{'s' if minutes_left != 1 else ''} remaining"
        )

        self._position_on_screen()
        self.show()
        self.raise_()

        # Auto-dismiss after 8 seconds (or 5 for the very early ones)
        dismiss_ms = 5000 if minutes_left >= 10 else 8000
        self._dismiss_timer.start(dismiss_ms)

    def show_countdown(self, seconds: int = 10) -> None:
        """Start the final countdown from *seconds* down to 0.

        This *intentionally* interrupts the user — the session is ending.
        """
        self._dismiss_timer.stop()
        self._countdown_timer.stop()

        self._countdown_value = seconds
        self._apply_style(_URGENT)
        self._title_label.setText("🔒  Session Ending NOW")
        self._message_label.setText(f"Locking in {seconds}…")

        self._position_on_screen()
        self.show()
        self.raise_()
        self._countdown_timer.start()

    def dismiss(self) -> None:
        """Immediately hide the bubble and stop all timers."""
        self._dismiss_timer.stop()
        self._countdown_timer.stop()
        self.hide()

    # -- private ----------------------------------------------------------

    def _apply_style(self, accent: str) -> None:
        self._card.setStyleSheet(
            f"QWidget#bubbleCard {{"
            f"  background-color: {_BG};"
            f"  border: 2px solid {accent};"
            f"  border-radius: 14px;"
            f"}}"
        )
        self._title_label.setStyleSheet(
            f"QLabel#bubbleTitle {{"
            f"  color: {accent};"
            f"  font-size: 16px;"
            f"  font-weight: bold;"
            f"  background: transparent;"
            f"  border: none;"
            f"}}"
        )
        self._message_label.setStyleSheet(
            f"QLabel#bubbleMessage {{"
            f"  color: {_TEXT};"
            f"  font-size: 22px;"
            f"  font-weight: bold;"
            f"  background: transparent;"
            f"  border: none;"
            f"}}"
        )

    def _position_on_screen(self) -> None:
        """Centre horizontally at the top of the primary screen."""
        screen: QScreen = QApplication.primaryScreen()
        geo = screen.availableGeometry()
        self.adjustSize()
        x = geo.x() + (geo.width() - self.width()) // 2
        y = geo.y() + 32
        self.move(x, y)

    @Slot()
    def _tick_countdown(self) -> None:
        self._countdown_value -= 1
        if self._countdown_value <= 0:
            self._countdown_timer.stop()
            self._message_label.setText("Locking now!")
            self.countdown_finished.emit()
            # Hide after a brief moment
            self._dismiss_timer.start(1500)
        else:
            self._message_label.setText(f"Locking in {self._countdown_value}…")
