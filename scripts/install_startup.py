"""
install_startup.py – Register (or unregister) Dojo Warden in Windows startup.

Usage:
    python scripts/install_startup.py          # install
    python scripts/install_startup.py --remove # uninstall

Adds a registry key under HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
so that dojo-warden launches automatically at login.
"""

from __future__ import annotations

import argparse
import sys

_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_VALUE_NAME = "DojoWarden"


def _get_command() -> str:
    """Build the command string that Windows will execute at startup."""
    from pathlib import Path

    project_root = Path(__file__).resolve().parent.parent
    launcher = project_root / "launcher.pyw"

    # Use pythonw.exe so no console window appears
    pythonw = Path(sys.executable).parent / "pythonw.exe"
    if not pythonw.exists():
        pythonw = Path(sys.executable)  # fall back to python.exe

    return f'"{pythonw}" "{launcher}"'


def install() -> None:
    import winreg

    command = _get_command()

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, _VALUE_NAME, 0, winreg.REG_SZ, command)

    print(f"[+] Registered startup entry: {_VALUE_NAME}")
    print(f"    Command: {command}")


def uninstall() -> None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, _VALUE_NAME)
        print(f"[-] Removed startup entry: {_VALUE_NAME}")
    except FileNotFoundError:
        print(f"[!] No startup entry found for {_VALUE_NAME}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage Dojo Warden Windows startup entry.")
    parser.add_argument("--remove", action="store_true", help="Remove the startup entry instead of adding it.")
    args = parser.parse_args()

    if sys.platform != "win32":
        print("This script only works on Windows.", file=sys.stderr)
        sys.exit(1)

    if args.remove:
        uninstall()
    else:
        install()


if __name__ == "__main__":
    main()
