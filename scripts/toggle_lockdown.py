"""
toggle_lockdown.py – Enable or disable Dojo Warden boot lockdown.

Usage:
    python scripts/toggle_lockdown.py status          # show current state
    python scripts/toggle_lockdown.py enable          # enable lockdown + register startup
    python scripts/toggle_lockdown.py disable         # disable lockdown + remove startup

When disabled:
  - Sets boot_lockdown_enabled=false in settings.json
  - Removes the Windows startup registry entry (if present)

When enabled:
  - Sets boot_lockdown_enabled=true in settings.json
  - Registers the Windows startup registry entry
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "settings.json"


def _load_config() -> dict:
    with open(_CONFIG_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def _save_config(config: dict) -> None:
    with open(_CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(config, fh, indent=4, ensure_ascii=False)
        fh.write("\n")


def _set_startup(enabled: bool) -> None:
    """Register or remove the Windows startup entry."""
    if sys.platform != "win32":
        print("  (Startup registry only applies to Windows – skipped)")
        return

    from scripts.install_startup import install, uninstall

    if enabled:
        install()
    else:
        uninstall()


def status() -> None:
    config = _load_config()
    enabled = config.get("boot_lockdown_enabled", True)
    state = "ENABLED" if enabled else "DISABLED"
    print(f"Boot lockdown is currently: {state}")


def enable() -> None:
    config = _load_config()
    config["boot_lockdown_enabled"] = True
    _save_config(config)
    print("[+] boot_lockdown_enabled set to true")
    _set_startup(True)


def disable() -> None:
    config = _load_config()
    config["boot_lockdown_enabled"] = False
    _save_config(config)
    print("[-] boot_lockdown_enabled set to false")
    _set_startup(False)


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("status", "enable", "disable"):
        print("Usage: python scripts/toggle_lockdown.py {status|enable|disable}")
        sys.exit(1)

    action = sys.argv[1]
    {"status": status, "enable": enable, "disable": disable}[action]()


if __name__ == "__main__":
    main()
