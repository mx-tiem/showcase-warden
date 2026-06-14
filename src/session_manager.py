"""
session_manager.py – Tracks the active user session and reservation lifecycle.
"""

from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import QObject, Signal

from src.api_client import Reservation, User

logger = logging.getLogger(__name__)


class SessionManager(QObject):
    """Manages the lifecycle of a single user session (login → lock).

    Signals
    -------
    session_started
        Emitted when the user successfully logs in.
    session_ended
        Emitted when the API signals that the reservation has ended.
    """

    session_started = Signal()
    session_ended = Signal()

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)

        self._logged_in: bool = False
        self._reservation: Optional[Reservation] = None
        self._user: Optional[User] = None
        self._token: Optional[str] = None

    # -- public -----------------------------------------------------------

    @property
    def is_logged_in(self) -> bool:
        return self._logged_in

    @property
    def reservation(self) -> Optional[Reservation]:
        return self._reservation

    @property
    def user(self) -> Optional[User]:
        return self._user

    def start_session(self, reservation: Reservation, token: str, user: Optional[User] = None) -> None:
        """Begin a user session after successful login."""
        self._logged_in = True
        self._reservation = reservation
        self._user = user
        self._token = token

        logger.info(
            "Session started – reservation %s, ends at %s",
            reservation.id,
            reservation.end_time,
        )
        self.session_started.emit()

    def start_admin_session(self, user: Optional[User] = None) -> None:
        """Track an admin login (no reservation)."""
        self._logged_in = True
        self._user = user
        self._reservation = None
        self._token = None
        logger.info("Admin session started – user: %s", user.username if user else "offline-admin")
        self.session_started.emit()

    def end_session(self, emit_signal: bool = True) -> None:
        """End the current session and request a lock.

        Parameters
        ----------
        emit_signal:
            Set to ``False`` when the caller already handles re-locking
            (e.g. admin logout) to avoid duplicate signal processing.
        """
        if not self._logged_in:
            return

        self._logged_in = False
        self._reservation = None
        self._user = None
        self._token = None

        logger.info("Session ended – locking PC")
        if emit_signal:
            self.session_ended.emit()

    def update_end_time(self, new_end_time: str) -> None:
        """Update the reservation end time after a session extension."""
        if self._reservation is not None:
            self._reservation.end_time = new_end_time
            logger.info("Reservation end_time updated to %s", new_end_time)
