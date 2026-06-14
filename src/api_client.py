"""
api_client.py – Communicates with the Dojo Rails API.
"""

from __future__ import annotations

import logging
import socket
from dataclasses import dataclass
from typing import Optional

import requests

logger = logging.getLogger(__name__)


def _get_local_ip() -> str:
    """Return the LAN IP address of this machine."""
    try:
        # Connect to a public DNS to determine the outbound interface
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def _get_global_ip() -> str:
    """Return the public/global IP address by querying an external service."""
    for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
        try:
            resp = requests.get(url, timeout=5)
            if resp.ok:
                return resp.text.strip()
        except Exception:
            continue
    return "unknown"


@dataclass
class User:
    """Holds user data returned by the API."""

    id: int
    email: str
    username: str
    role: str


@dataclass
class Reservation:
    """Holds reservation data returned by the API."""

    id: int
    machine_id: int
    start_time: str
    end_time: str
    status: str


@dataclass
class LoginResult:
    """Result of a login attempt."""

    success: bool
    token: Optional[str] = None
    user: Optional[User] = None
    reservation: Optional[Reservation] = None
    error: Optional[str] = None

    @property
    def is_admin(self) -> bool:
        return self.user is not None and self.user.role == "admin"


class ApiClient:
    """Thin wrapper around the Dojo Rails API."""

    def __init__(self, base_url: str, machine_id: int, dojo_api_secret: str = "") -> None:
        self._base_url = base_url.rstrip("/")
        self._machine_id = machine_id
        self._token: Optional[str] = None

        # Persistent session – carries X-Dojo-Warden-Secret on every request
        self._session = requests.Session()
        self._session.headers.update({
            "Content-Type": "application/json",
            "X-Dojo-Warden-Secret": dojo_api_secret,
        })

    # -- public -----------------------------------------------------------

    def authenticate(self, login: str, password: str) -> LoginResult:
        """POST /warden-login and return a LoginResult.

        Validates that the reservation belongs to this machine.
        """
        url = f"{self._base_url}/warden-login"
        payload = {"user": {"login": login, "password": password}}

        try:
            resp = self._session.post(url, json=payload, timeout=10)
        except requests.ConnectionError:
            logger.exception("Cannot reach API at %s", url)
            return LoginResult(success=False, error="Cannot reach the server. Please try again.")
        except requests.Timeout:
            logger.warning("API request timed out")
            return LoginResult(success=False, error="Server took too long to respond.")

        try:
            data = resp.json()
        except ValueError:
            return LoginResult(success=False, error="Invalid response from server.")

        status_block = data.get("status", {})
        code = status_block.get("code", resp.status_code)

        if code != 200:
            message = status_block.get("message", "Login failed.")
            return LoginResult(success=False, error=message)

        # Extract token
        token = status_block.get("token")

        # Extract user
        user_data = status_block.get("user", {})
        user = User(
            id=user_data.get("id", 0),
            email=user_data.get("email", ""),
            username=user_data.get("username", ""),
            role=user_data.get("role", "user"),
        )

        # Extract reservation (may be null for admins without a reservation)
        res_data = status_block.get("reservation")
        reservation: Optional[Reservation] = None
        if res_data:
            reservation = Reservation(
                id=res_data.get("id", 0),
                machine_id=res_data.get("machine_id", 0),
                start_time=res_data.get("start_time", ""),
                end_time=res_data.get("end_time", ""),
                status=res_data.get("status", ""),
            )

        # Admins get full access – skip machine check
        if user.role == "admin":
            logger.info("Online admin login – skipping machine_id check")
            self._token = token
            return LoginResult(success=True, token=token, user=user, reservation=reservation)

        # Regular user – must have a reservation
        if reservation is None:
            return LoginResult(success=False, error="No active reservation found.")

        # Regular user – verify the reservation is for THIS machine
        if reservation.machine_id != self._machine_id:
            logger.warning(
                "Reservation machine_id %s does not match local machine_id %s",
                reservation.machine_id,
                self._machine_id,
            )
            return LoginResult(
                success=False,
                error="Your reservation is not for this PC.",
            )

        self._token = token
        return LoginResult(success=True, token=token, user=user, reservation=reservation)

    def report_self(self, callback_port: int, callback_secret: str) -> bool:
        """POST /warden-report to register this warden instance with the API."""
        url = f"{self._base_url}/warden-report"
        payload = {
            "report": {
                "machine_id": self._machine_id,
                "warden_global_ip": _get_global_ip(),
                "warden_local_ip": _get_local_ip(),
                "warden_callback_port": callback_port,
                "warden_callback_secret": callback_secret,
            }
        }
        try:
            resp = self._session.post(url, json=payload, timeout=10)
            if resp.ok:
                logger.info("Warden reported to API successfully")
                return True
            logger.warning("Warden report failed (HTTP %s): %s", resp.status_code, resp.text)
            return False
        except requests.ConnectionError:
            logger.warning("Cannot reach API for warden-report at %s", url)
            return False
        except requests.Timeout:
            logger.warning("Warden report timed out")
            return False

    def start_gameplay(self, user_id: int, game_identifier: str) -> Optional[dict]:
        """POST /warden-start-gameplay to notify the API a user started a game.

        Returns the gameplay record ``{"id": ..., "user_id": ..., "game_id": ...}``
        on success, or ``None`` on failure.
        """
        url = f"{self._base_url}/warden-start-gameplay"
        payload = {
            "user_id": user_id,
            "game_identifier": game_identifier,
            "machine_id": self._machine_id,
        }
        try:
            resp = self._session.post(url, json=payload, timeout=10)
            if resp.ok:
                data = resp.json()
                logger.info("Reported gameplay start: user=%s game=%s response=%s",
                            user_id, game_identifier, data)
                return data
            logger.warning("start_gameplay failed (HTTP %s): %s", resp.status_code, resp.text)
            return None
        except requests.ConnectionError:
            logger.warning("Cannot reach API for start_gameplay at %s", url)
            return None
        except requests.Timeout:
            logger.warning("start_gameplay request timed out")
            return None

    def end_gameplay(self, game_play_id: int, user_id: int) -> bool:
        """POST /warden-end-gameplay to notify the API a gameplay session ended."""
        url = f"{self._base_url}/warden-end-gameplay"
        payload = {
            "game_play_id": game_play_id,
            "user_id": user_id,
        }
        try:
            resp = self._session.post(url, json=payload, timeout=10)
            if resp.ok:
                logger.info("Reported gameplay end: game_play_id=%s user=%s", game_play_id, user_id)
                return True
            logger.warning("end_gameplay failed (HTTP %s): %s", resp.status_code, resp.text)
            return False
        except requests.ConnectionError:
            logger.warning("Cannot reach API for end_gameplay at %s", url)
            return False
        except requests.Timeout:
            logger.warning("end_gameplay request timed out")
            return False

    def notify_user_logged_out(self) -> bool:
        """POST /warden-user-logged-out to inform the API the user has been locked out."""
        url = f"{self._base_url}/warden-user-logged-out"
        payload = {"machine_id": self._machine_id}
        try:
            resp = self._session.post(url, json=payload, timeout=10)
            if resp.ok:
                logger.info("Notified API: user logged out (machine_id=%s)", self._machine_id)
                return True
            logger.warning("warden-user-logged-out failed (HTTP %s): %s", resp.status_code, resp.text)
            return False
        except requests.ConnectionError:
            logger.warning("Cannot reach API for warden-user-logged-out at %s", url)
            return False
        except requests.Timeout:
            logger.warning("warden-user-logged-out request timed out")
            return False

    @property
    def token(self) -> Optional[str]:
        return self._token

    def clear_token(self) -> None:
        self._token = None
