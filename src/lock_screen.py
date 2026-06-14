"""
lock_screen.py – Fullscreen PySide6 overlay that blocks desktop access until login.
"""

from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QFont, QScreen
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.api_client import ApiClient, LoginResult

logger = logging.getLogger(__name__)

# Sentinel username for the offline admin account
ADMIN_USERNAME = "admin"


class LockScreen(QWidget):
    """Fullscreen, always-on-top overlay with a login form.

    Signals
    -------
    login_success(LoginResult)
        Emitted when the user logs in successfully.
    """

    login_success = Signal(object)  # carries a LoginResult
    admin_unlock = Signal()  # emitted when offline admin logs in

    # -- colours & styling ------------------------------------------------

    BACKGROUND = "#1a1a2e"
    CARD_BG = "#16213e"
    ACCENT = "#0f3460"
    TEXT = "#e0e0e0"
    ERROR_TEXT = "#ff6b6b"
    BUTTON_BG = "#0f3460"
    BUTTON_HOVER = "#1a4a8a"
    INPUT_BG = "#0f3460"
    INPUT_BORDER = "#1a4a8a"

    STYLESHEET = f"""
        QWidget#lockscreen {{
            background-color: {BACKGROUND};
        }}
        QWidget#card {{
            background-color: {CARD_BG};
            border-radius: 16px;
        }}
        QLabel#title {{
            color: {TEXT};
            font-size: 28px;
            font-weight: bold;
        }}
        QLabel#subtitle {{
            color: {TEXT};
            font-size: 14px;
        }}
        QLabel#error {{
            color: {ERROR_TEXT};
            font-size: 13px;
        }}
        QLineEdit {{
            background-color: {INPUT_BG};
            color: {TEXT};
            border: 1px solid {INPUT_BORDER};
            border-radius: 8px;
            padding: 10px 14px;
            font-size: 14px;
        }}
        QLineEdit:focus {{
            border: 1px solid #4ea8de;
        }}
        QPushButton#loginBtn {{
            background-color: {BUTTON_BG};
            color: {TEXT};
            border: none;
            border-radius: 8px;
            padding: 12px;
            font-size: 15px;
            font-weight: bold;
        }}
        QPushButton#loginBtn:hover {{
            background-color: {BUTTON_HOVER};
        }}
        QPushButton#loginBtn:disabled {{
            background-color: #333;
            color: #666;
        }}
    """

    def __init__(self, api_client: ApiClient, admin_password_hash: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._api_client = api_client
        self._admin_password_hash = admin_password_hash
        self._build_ui()

    # -- UI construction --------------------------------------------------

    def _build_ui(self) -> None:
        self.setObjectName("lockscreen")
        self.setWindowTitle("Dojo Warden")
        self.setStyleSheet(self.STYLESHEET)

        # Fullscreen, frameless, always-on-top
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool  # hides from taskbar
        )

        # --- Card container (centred on screen) ---
        card = QWidget()
        card.setObjectName("card")
        card.setFixedSize(400, 380)

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(36, 32, 36, 32)
        card_layout.setSpacing(16)

        # Title
        title = QLabel("Dojo Warden")
        title.setObjectName("title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(title)

        # Subtitle
        subtitle = QLabel("Log in with your reservation credentials")
        subtitle.setObjectName("subtitle")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(subtitle)

        # Username
        self._username_input = QLineEdit()
        self._username_input.setPlaceholderText("Username")
        card_layout.addWidget(self._username_input)

        # Password
        self._password_input = QLineEdit()
        self._password_input.setPlaceholderText("Password")
        self._password_input.setEchoMode(QLineEdit.EchoMode.Password)
        card_layout.addWidget(self._password_input)

        # Error label (hidden by default)
        self._error_label = QLabel("")
        self._error_label.setObjectName("error")
        self._error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._error_label.setWordWrap(True)
        self._error_label.hide()
        card_layout.addWidget(self._error_label)

        # Login button
        self._login_btn = QPushButton("Log In")
        self._login_btn.setObjectName("loginBtn")
        self._login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._login_btn.clicked.connect(self._on_login_clicked)
        card_layout.addWidget(self._login_btn)

        # Enter key triggers login from either field
        self._username_input.returnPressed.connect(self._on_login_clicked)
        self._password_input.returnPressed.connect(self._on_login_clicked)

        # --- Outer layout to centre the card ---
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(card, alignment=Qt.AlignmentFlag.AlignCenter)

    # -- public -----------------------------------------------------------

    def activate(self) -> None:
        """Show the lock screen fullscreen on the primary display."""
        screen: QScreen = QApplication.primaryScreen()
        geometry = screen.geometry()
        self.setGeometry(geometry)
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self._clear_form()
        logger.info("Lock screen activated")

    def deactivate(self) -> None:
        """Hide the lock screen so the user can use the desktop."""
        self.hide()
        logger.info("Lock screen deactivated")

    # -- slots ------------------------------------------------------------

    @Slot()
    def _on_login_clicked(self) -> None:
        username = self._username_input.text().strip()
        password = self._password_input.text().strip()

        if not username or not password:
            self._show_error("Please enter both username and password.")
            return

        self._login_btn.setEnabled(False)
        self._login_btn.setText("Logging in…")
        self._error_label.hide()

        # Force UI repaint before the blocking HTTP call
        QApplication.processEvents()

        # --- Offline admin account ---
        if username.lower() == ADMIN_USERNAME and self._admin_password_hash:
            import hashlib
            entered_hash = hashlib.sha256(password.encode()).hexdigest()
            self._login_btn.setEnabled(True)
            self._login_btn.setText("Log In")
            if entered_hash == self._admin_password_hash:
                logger.info("Offline admin login successful")
                self.admin_unlock.emit()
            else:
                self._show_error("Invalid admin password.")
            return

        result: LoginResult = self._api_client.authenticate(username, password)

        self._login_btn.setEnabled(True)
        self._login_btn.setText("Log In")

        if result.success:
            logger.info("Login successful for '%s'", username)
            self.login_success.emit(result)
        else:
            self._show_error(result.error or "Login failed.")

    # -- helpers ----------------------------------------------------------

    def _show_error(self, message: str) -> None:
        self._error_label.setText(message)
        self._error_label.show()

    def _clear_form(self) -> None:
        self._username_input.clear()
        self._password_input.clear()
        self._error_label.hide()
        self._username_input.setFocus()

    # -- event overrides --------------------------------------------------

    def closeEvent(self, event) -> None:  # noqa: N802
        """Prevent closing the lock screen via Alt+F4 or programmatic close."""
        event.ignore()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        """Swallow Escape key so the overlay cannot be dismissed."""
        if event.key() == Qt.Key.Key_Escape:
            event.ignore()
            return
        super().keyPressEvent(event)
