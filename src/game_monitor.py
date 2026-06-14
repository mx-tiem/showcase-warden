"""
game_monitor.py – Polls running processes to detect game launches.

Loads the game catalogue from config/games.json, periodically checks the
Windows process list, and calls the API when a tracked game starts.
"""

from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QTimer, Signal

from src.api_client import ApiClient

logger = logging.getLogger(__name__)

_GAMES_PATH = Path(__file__).resolve().parent.parent / "config" / "games.json"

# How often to scan the process list (milliseconds)
_POLL_INTERVAL_MS = 5_000


class GameMonitor(QObject):
    """Watches for game processes and reports new gameplay sessions to the API.

    Signals
    -------
    game_started(str, str)
        Emitted with (game_id, game_name) when a tracked game is detected.
    game_stopped(str, str)
        Emitted with (game_id, game_name) when a tracked game is no longer running.
    """

    game_started = Signal(str, str)
    game_stopped = Signal(str, str)

    def __init__(self, api_client: ApiClient, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._api_client = api_client
        self._user_id: Optional[int] = None
        self._games: list[dict] = []
        self._active_games: dict[str, Optional[int]] = {}  # game_id -> gameplay record id (or None)

        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_INTERVAL_MS)
        self._timer.timeout.connect(self._poll)

        self._load_games()

    # -- public -----------------------------------------------------------

    def start(self, user_id: int) -> None:
        """Begin polling for game processes for the given user."""
        self._user_id = user_id
        self._active_games.clear()
        self._timer.start()
        logger.info("Game monitor started for user %s (tracking %d games)", user_id, len(self._games))

    def stop(self) -> None:
        """Stop polling and end any active gameplay sessions."""
        self._timer.stop()
        if self._user_id is not None:
            for game_id, gameplay_id in list(self._active_games.items()):
                if gameplay_id is not None:
                    logger.info("Ending gameplay on stop: game=%s gameplay_id=%s", game_id, gameplay_id)
                    self._api_client.end_gameplay(gameplay_id, self._user_id)
        self._active_games.clear()
        self._user_id = None
        logger.info("Game monitor stopped")

    def terminate_all_games(self) -> None:
        """Kill every tracked game process that is currently running."""
        running = self._get_running_processes()
        for game in self._games:
            process_name = game["process_name"].lower()
            if process_name in running:
                logger.info("Terminating process: %s", game["process_name"])
                try:
                    subprocess.call(
                        ["taskkill", "/F", "/IM", game["process_name"]],
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                except Exception:
                    logger.exception("Failed to kill %s", game["process_name"])

    # -- private ----------------------------------------------------------

    def _load_games(self) -> None:
        """Load the game catalogue from config/games.json."""
        if not _GAMES_PATH.exists():
            logger.warning("Games config not found at %s – game monitoring disabled", _GAMES_PATH)
            return
        try:
            with open(_GAMES_PATH, encoding="utf-8") as fh:
                self._games = json.load(fh)
            logger.info("Loaded %d games from %s", len(self._games), _GAMES_PATH)
        except (json.JSONDecodeError, OSError):
            logger.exception("Failed to load games config")
            self._games = []

    def _get_running_processes(self) -> set[str]:
        """Return a set of currently running process names (lowercase)."""
        try:
            output = subprocess.check_output(
                ["tasklist", "/FO", "CSV", "/NH"],
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            names: set[str] = set()
            for line in output.strip().splitlines():
                # Each line: "process.exe","PID","Session Name","Session#","Mem Usage"
                if line.startswith('"'):
                    name = line.split('"')[1]
                    names.add(name.lower())
            return names
        except Exception:
            logger.exception("Failed to enumerate processes")
            return set()

    def _poll(self) -> None:
        """Check running processes against the game catalogue."""
        if self._user_id is None:
            return

        running = self._get_running_processes()

        for game in self._games:
            game_id: str = game["id"]
            process_name: str = game["process_name"].lower()
            game_name: str = game.get("name", game_id)

            is_running = process_name in running
            was_running = game_id in self._active_games

            if is_running and not was_running:
                # New game detected
                logger.info("Game started: %s (%s)", game_name, game_id)
                result = self._api_client.start_gameplay(self._user_id, game_id)
                if result is not None:
                    # API call succeeded — extract gameplay id from response
                    gp = result.get("game_play") or result
                    gameplay_id = gp.get("id")
                    self._active_games[game_id] = gameplay_id
                    self.game_started.emit(game_id, game_name)
                else:
                    # Network / HTTP error — track as active anyway to avoid spam
                    logger.warning("API unreachable for gameplay start %s – tracked locally", game_id)
                    self._active_games[game_id] = None
                    self.game_started.emit(game_id, game_name)

            elif not is_running and was_running:
                # Game stopped
                gameplay_id = self._active_games.pop(game_id)
                logger.info("Game stopped: %s (%s), ending gameplay %s", game_name, game_id, gameplay_id)
                if gameplay_id is not None:
                    self._api_client.end_gameplay(gameplay_id, self._user_id)
                self.game_stopped.emit(game_id, game_name)
