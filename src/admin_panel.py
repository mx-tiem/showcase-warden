"""
admin_panel.py – Floating admin toolbar with settings menu.

Appears at the top-right corner of the primary screen when an admin
(online or offline) logs in.  Provides:
  - Turn off application
  - Enable / disable boot lockdown (startup on boot)
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Optional

from math import cos, pi, sin

from PySide6.QtCore import Qt, QSize, Signal, Slot
from PySide6.QtGui import QBrush, QColor, QCursor, QPainter, QPainterPath, QPen, QPixmap, QIcon, QScreen
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

logger = logging.getLogger(__name__)

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "settings.json"


def _load_config() -> dict:
    with open(_CONFIG_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def _save_config(config: dict) -> None:
    with open(_CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(config, fh, indent=4, ensure_ascii=False)
        fh.write("\n")


# ---------------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------------

_PANEL_BG = "#16213e"
_TEXT = "#e0e0e0"
_BUTTON_BG = "#0f3460"
_BUTTON_HOVER = "#1a4a8a"
_DANGER_BG = "#8b0000"
_DANGER_HOVER = "#a52a2a"
_TOGGLE_ON = "#2e7d32"
_TOGGLE_OFF = "#8b0000"

_BTN_SIZE = 44


def _gear_icon(size: int = 64, color: str = "#ffffff") -> QIcon:
    """Return a gear QIcon painted via QPainter (no font needed)."""
    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0, 0))  # transparent background

    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(Qt.PenStyle.NoPen))
    p.setBrush(QBrush(QColor(color)))

    cx = cy = size / 2.0
    outer = size * 0.44
    inner = size * 0.30
    teeth = 8

    # Star-shaped gear body
    path = QPainterPath()
    n = teeth * 2
    for i in range(n):
        angle = 2.0 * pi * i / n - pi / 2.0
        r = outer if i % 2 == 0 else inner
        x = cx + r * cos(angle)
        y = cy + r * sin(angle)
        if i == 0:
            path.moveTo(x, y)
        else:
            path.lineTo(x, y)
    path.closeSubpath()

    # Centre hole
    hole = QPainterPath()
    hr = size * 0.14
    hole.addEllipse(cx - hr, cy - hr, hr * 2, hr * 2)
    path = path.subtracted(hole)

    p.drawPath(path)
    p.end()
    return QIcon(pix)


# ── Dropdown menu (separate top-level window) ─────────────────────────────

class _SettingsMenu(QWidget):
    """Popup dropdown that appears below the gear button."""

    shutdown_requested = Signal()
    lockdown_toggled = Signal(bool)
    logout_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._lockdown_enabled: bool = _load_config().get("boot_lockdown_enabled", True)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setFixedWidth(260)
        self.setStyleSheet(
            f"QWidget#menuCard {{ background-color: {_PANEL_BG}; border-radius: 12px; }}"
        )

        card = QWidget()
        card.setObjectName("menuCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 16, 20, 16)
        card_layout.setSpacing(12)

        title = QLabel("Admin Settings")
        title.setStyleSheet(f"color: {_TEXT}; font-size: 14px; font-weight: bold;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(title)

        self._lockdown_btn = QPushButton()
        self._lockdown_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lockdown_btn.clicked.connect(self._on_lockdown_toggled)
        self._refresh_lockdown_label()
        card_layout.addWidget(self._lockdown_btn)

        logout_btn = QPushButton("Log Out")
        logout_btn.setStyleSheet(
            f"QPushButton {{ background-color: {_BUTTON_BG}; color: {_TEXT}; "
            f"border: none; border-radius: 8px; padding: 10px 16px; "
            f"font-size: 13px; font-weight: bold; }}"
            f"QPushButton:hover {{ background-color: {_BUTTON_HOVER}; }}"
        )
        logout_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        logout_btn.clicked.connect(self._on_logout_clicked)
        card_layout.addWidget(logout_btn)

        shutdown_btn = QPushButton("Turn Off Application")
        shutdown_btn.setStyleSheet(
            f"QPushButton {{ background-color: {_DANGER_BG}; color: {_TEXT}; "
            f"border: none; border-radius: 8px; padding: 10px 16px; "
            f"font-size: 13px; font-weight: bold; }}"
            f"QPushButton:hover {{ background-color: {_DANGER_HOVER}; }}"
        )
        shutdown_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        shutdown_btn.clicked.connect(self._on_shutdown_clicked)
        card_layout.addWidget(shutdown_btn)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(20)
        shadow.setOffset(0, 4)
        shadow.setColor(Qt.GlobalColor.black)
        self.setGraphicsEffect(shadow)

    def refresh_and_show(self, anchor_x: int, anchor_y: int) -> None:
        """Reload config, position below *anchor*, and show."""
        self._lockdown_enabled = _load_config().get("boot_lockdown_enabled", True)
        self._refresh_lockdown_label()
        self.adjustSize()
        # Align right edge with anchor_x, top at anchor_y
        x = anchor_x - self.width()
        self.move(x, anchor_y)
        self.show()
        self.raise_()

    # -- slots ------------------------------------------------------------

    @Slot()
    def _on_lockdown_toggled(self) -> None:
        self._lockdown_enabled = not self._lockdown_enabled
        config = _load_config()
        config["boot_lockdown_enabled"] = self._lockdown_enabled
        _save_config(config)
        self._set_startup(self._lockdown_enabled)
        self._refresh_lockdown_label()
        self.lockdown_toggled.emit(self._lockdown_enabled)
        logger.info("Boot lockdown %s by admin",
                     "enabled" if self._lockdown_enabled else "disabled")

    @Slot()
    def _on_logout_clicked(self) -> None:
        logger.info("Admin requested logout")
        self.logout_requested.emit()

    @Slot()
    def _on_shutdown_clicked(self) -> None:
        logger.info("Admin requested application shutdown")
        self.shutdown_requested.emit()

    # -- helpers ----------------------------------------------------------

    def _refresh_lockdown_label(self) -> None:
        on = self._lockdown_enabled
        self._lockdown_btn.setText(f"Boot Lockdown: {'ON' if on else 'OFF'}")
        bg = _TOGGLE_ON if on else _TOGGLE_OFF
        self._lockdown_btn.setStyleSheet(
            f"QPushButton {{ background-color: {bg}; color: {_TEXT}; "
            f"border: none; border-radius: 8px; padding: 10px 16px; "
            f"font-size: 13px; font-weight: bold; }}"
        )

    @staticmethod
    def _set_startup(enabled: bool) -> None:
        if sys.platform != "win32":
            return
        try:
            from scripts.install_startup import install, uninstall
            (install if enabled else uninstall)()
        except Exception:
            logger.exception("Failed to update startup registry entry")


# ── Main button (its own small top-level window) ──────────────────────────

class AdminPanel(QPushButton):
    """44 × 44 red settings button that lives at the top-right of the screen.

    Signals
    -------
    shutdown_requested
        Emitted when the admin clicks "Turn Off Application".
    lockdown_toggled(bool)
        Emitted when boot lockdown is toggled (True = enabled).
    """

    shutdown_requested = Signal()
    lockdown_toggled = Signal(bool)
    logout_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._menu_visible = False

        # ── window config ──
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setFixedSize(_BTN_SIZE, _BTN_SIZE)
        self.setIcon(_gear_icon(64, "#ffffff"))
        self.setIconSize(QSize(28, 28))
        self.setStyleSheet(
            "QPushButton { background-color: #cc0000; "
            "border: none; border-radius: 22px; }"
            "QPushButton:hover { background-color: #ff2222; }"
        )
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Admin Settings")
        self.clicked.connect(self._toggle_menu)

        # ── dropdown menu (separate window) ──
        self._menu = _SettingsMenu()
        self._menu.shutdown_requested.connect(self.shutdown_requested)
        self._menu.lockdown_toggled.connect(self.lockdown_toggled)
        self._menu.logout_requested.connect(self.logout_requested)

    # -- public -----------------------------------------------------------

    def show_panel(self) -> None:
        """Position at top-right of the primary screen and show."""
        screen: QScreen = QApplication.primaryScreen()
        geo = screen.availableGeometry()
        margin = 16
        x = geo.right() - _BTN_SIZE - margin
        y = geo.top() + margin
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
        logger.info("Admin panel shown at (%d, %d)", x, y)

    def hide_panel(self) -> None:
        """Hide the button and the dropdown menu."""
        self._menu.hide()
        self._menu_visible = False
        self.hide()

    # -- slots ------------------------------------------------------------

    @Slot()
    def _toggle_menu(self) -> None:
        self._menu_visible = not self._menu_visible
        if self._menu_visible:
            # Position menu below the button, right-aligned
            btn_geo = self.geometry()
            anchor_x = btn_geo.right() + 1
            anchor_y = btn_geo.bottom() + 8
            self._menu.refresh_and_show(anchor_x, anchor_y)
        else:
            self._menu.hide()
