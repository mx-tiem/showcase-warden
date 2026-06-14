"""
callback_server.py – Lightweight Flask HTTP server that listens for
commands pushed from the Rails API (lock, shutdown, restart).

Runs in a daemon thread so it doesn't block the PySide6 event loop.
Communicates back to the Qt main thread via a thread-safe signal bridge.
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Optional

from flask import Flask, Response, jsonify, request
from PySide6.QtCore import QObject, Signal

if TYPE_CHECKING:
    from src.session_manager import SessionManager

logger = logging.getLogger(__name__)


class _SignalBridge(QObject):
    """Thread-safe bridge: Flask thread emits signals, Qt main thread receives them."""

    lock_requested = Signal()
    shutdown_requested = Signal()
    restart_requested = Signal()
    reservation_ended = Signal()
    session_extended = Signal(str)  # new end_time ISO string


class CallbackServer:
    """Wraps a Flask app that exposes callback endpoints for the Rails API."""

    def __init__(self, port: int, secret: str, session_manager: "SessionManager | None" = None) -> None:
        self._port = port
        self._secret = secret
        self._session_manager = session_manager
        self._thread: Optional[threading.Thread] = None

        # Qt signal bridge (must live in the main thread's event loop)
        self.bridge = _SignalBridge()

        # Build the Flask app
        self._app = Flask("dojo_warden_callback")
        self._register_routes()

    # -- public -----------------------------------------------------------

    def start(self) -> None:
        """Start the Flask server in a background daemon thread."""
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        logger.info("Callback server starting on port %d", self._port)

    # -- private ----------------------------------------------------------

    def _verify_secret(self) -> bool:
        """Check the X-Warden-Secret header against the configured secret."""
        return request.headers.get("X-Warden-Secret", "") == self._secret

    def _run(self) -> None:
        # Suppress Flask/Werkzeug request logging to keep console clean
        werkzeug_logger = logging.getLogger("werkzeug")
        werkzeug_logger.setLevel(logging.WARNING)

        self._app.run(host="0.0.0.0", port=self._port, threaded=True)

    def _register_routes(self) -> None:
        @self._app.route("/lock", methods=["POST"])
        def lock_endpoint() -> tuple[Response, int]:
            if not self._verify_secret():
                logger.warning("Rejected /lock request – invalid secret")
                return jsonify({"error": "Forbidden"}), 403

            logger.info("Received /lock command from API")
            self.bridge.lock_requested.emit()
            return jsonify({"status": "ok"}), 200

        @self._app.route("/shutdown", methods=["POST"])
        def shutdown_endpoint() -> tuple[Response, int]:
            if not self._verify_secret():
                logger.warning("Rejected /shutdown request – invalid secret")
                return jsonify({"error": "Forbidden"}), 403

            logger.info("Received /shutdown command from API")
            self.bridge.shutdown_requested.emit()
            return jsonify({"status": "ok"}), 200

        @self._app.route("/restart", methods=["POST"])
        def restart_endpoint() -> tuple[Response, int]:
            if not self._verify_secret():
                logger.warning("Rejected /restart request – invalid secret")
                return jsonify({"error": "Forbidden"}), 403

            logger.info("Received /restart command from API")
            self.bridge.restart_requested.emit()
            return jsonify({"status": "ok"}), 200

        @self._app.route("/session-extended", methods=["POST"])
        def session_extended_endpoint() -> tuple[Response, int]:
            if not self._verify_secret():
                logger.warning("Rejected /session-extended request – invalid secret")
                return jsonify({"error": "Forbidden"}), 403

            data = request.get_json(silent=True) or {}
            new_end_time = data.get("end_time")
            if not new_end_time:
                return jsonify({"error": "Missing end_time"}), 400

            logger.info("Received /session-extended command from API – new end_time: %s", new_end_time)
            self.bridge.session_extended.emit(new_end_time)
            return jsonify({"status": "ok"}), 200

        @self._app.route("/reservation-ended", methods=["POST"])
        def reservation_ended_endpoint() -> tuple[Response, int]:
            if not self._verify_secret():
                logger.warning("Rejected /reservation-ended request – invalid secret")
                return jsonify({"error": "Forbidden"}), 403

            logger.info("Received /reservation-ended command from API")
            self.bridge.reservation_ended.emit()
            return jsonify({"status": "ok"}), 200

        @self._app.route("/health", methods=["GET"])
        def health() -> tuple[Response, int]:
            return jsonify({"status": "running"}), 200

        @self._app.route("/status", methods=["GET"])
        def status_endpoint() -> tuple[Response, int]:
            if not self._verify_secret():
                logger.warning("Rejected /status request \u2013 invalid secret")
                return jsonify({"error": "Forbidden"}), 403

            if self._session_manager is None:
                return jsonify({"error": "Session manager not available"}), 500

            if self._session_manager.is_logged_in:
                user = self._session_manager.user
                reservation = self._session_manager.reservation
                data: dict = {
                    "status": "active",
                    "user": {
                        "id": user.id,
                        "email": user.email,
                        "username": user.username,
                        "role": user.role,
                    } if user else None,
                    "reservation": {
                        "id": reservation.id,
                        "machine_id": reservation.machine_id,
                        "start_time": reservation.start_time,
                        "end_time": reservation.end_time,
                        "status": reservation.status,
                    } if reservation else None,
                }
            else:
                data = {"status": "ready"}

            return jsonify(data), 200
