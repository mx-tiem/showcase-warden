"""
test_notification.py – Visual test for the notification bubble + scheduler.

Run:  python -m scripts.test_notification

Mode 1 (default): Quick demo – cycles through all warning stages then countdown.
Mode 2 (--live):  Schedules real timers for a reservation ending 16 minutes
                   from now, so you see notifications arrive in real time.
"""

import sys
from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from src.notification_bubble import NotificationBubble
from src.notification_scheduler import NotificationScheduler


def _quick_demo(initial_delay_ms: int = 500) -> None:
    """Cycle through toast warnings, then show the countdown overlay."""
    app = QApplication(sys.argv)
    bubble = NotificationBubble()

    # Schedule toast warnings
    gap = 6000
    warnings = [
        (initial_delay_ms, 15),
        (initial_delay_ms + gap * 1, 10),
        (initial_delay_ms + gap * 2, 5),
        (initial_delay_ms + gap * 3, 3),
        (initial_delay_ms + gap * 4, 2),
        (initial_delay_ms + gap * 5, 1),
    ]

    for delay_ms, minutes in warnings:
        QTimer.singleShot(delay_ms, lambda m=minutes: bubble.show_warning(m))

    # Final countdown overlay starts after the last warning
    QTimer.singleShot(initial_delay_ms + gap * 6, bubble.show_countdown)

    # Quit after everything finishes
    bubble.countdown_finished.connect(lambda: QTimer.singleShot(2000, app.quit))

    sys.exit(app.exec())


def _live_demo() -> None:
    """Schedule real timers using NotificationScheduler."""
    app = QApplication(sys.argv)
    bubble = NotificationBubble()
    scheduler = NotificationScheduler(bubble)

    # Fake a reservation ending 16 minutes from now
    end_time = datetime.now(timezone.utc) + timedelta(minutes=16)
    end_iso = end_time.isoformat()
    print(f"Reservation ends at: {end_iso}")
    print("You will see: 15 min, 10 min, 5 min, 3 min, 2 min, 1 min warnings")

    scheduler.start(end_iso)

    sys.exit(app.exec())


def main() -> None:
    if "--live" in sys.argv:
        _live_demo()
    else:
        delay_ms = 500
        for arg in sys.argv[1:]:
            if arg.startswith("--delay="):
                delay_ms = int(arg.split("=", 1)[1]) * 1000
        _quick_demo(initial_delay_ms=delay_ms)


if __name__ == "__main__":
    main()
