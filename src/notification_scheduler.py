"""
notification_scheduler.py – Schedules reservation-ending warnings.

Uses QTimers to fire NotificationBubble.show_warning() at 15, 10, 5, 3, 2,
and 1 minute(s) before the reservation end time.  The final 10-second
countdown is triggered externally (by the /reservation-ended callback).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from PySide6.QtCore import QObject, QTimer

from src.notification_bubble import NotificationBubble

logger = logging.getLogger(__name__)

# Minutes before end time at which to show a warning
_WARNING_MINUTES = [15, 10, 5, 3, 2, 1]


class NotificationScheduler(QObject):
    """Schedules timed warning notifications for a reservation."""

    def __init__(self, bubble: NotificationBubble, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._bubble = bubble
        self._timers: list[QTimer] = []

    def start(self, end_time_iso: str) -> None:
        """Parse *end_time_iso* and schedule warning popups before it."""
        self.stop()

        try:
            end_dt = datetime.fromisoformat(end_time_iso.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            logger.warning("Could not parse end_time '%s'; notifications disabled", end_time_iso)
            return

        now = datetime.now(timezone.utc)

        for minutes in _WARNING_MINUTES:
            remaining_ms = int((end_dt - now).total_seconds() * 1000) - minutes * 60_000
            if remaining_ms <= 0:
                # Already past this threshold — skip
                continue

            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(remaining_ms)
            timer.timeout.connect(lambda m=minutes: self._bubble.show_warning(m))
            timer.start()
            self._timers.append(timer)
            logger.info("Notification scheduled: %d min warning in %d ms", minutes, remaining_ms)

    def stop(self) -> None:
        """Cancel all pending warning timers and dismiss the bubble."""
        for timer in self._timers:
            timer.stop()
            timer.deleteLater()
        self._timers.clear()
        self._bubble.dismiss()

    def show_final_countdown(self) -> None:
        """Trigger the 10→0 countdown (called when /reservation-ended arrives)."""
        # Cancel any remaining warning timers
        for timer in self._timers:
            timer.stop()
            timer.deleteLater()
        self._timers.clear()

        self._bubble.show_countdown(10)
