"""
set_admin_password.py – Set the offline admin password for Dojo Warden.

Usage:
    python scripts/set_admin_password.py

Prompts for a password, hashes it with SHA-256, and writes the hash
into config/settings.json under the "admin_password_hash" key.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import sys
from pathlib import Path

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "settings.json"


def main() -> None:
    if not _CONFIG_PATH.exists():
        print(f"ERROR: Config not found at {_CONFIG_PATH}", file=sys.stderr)
        sys.exit(1)

    password = getpass.getpass("Enter new admin password: ")
    confirm = getpass.getpass("Confirm admin password:    ")

    if password != confirm:
        print("Passwords do not match.", file=sys.stderr)
        sys.exit(1)

    if not password:
        print("Password cannot be empty.", file=sys.stderr)
        sys.exit(1)

    pw_hash = hashlib.sha256(password.encode()).hexdigest()

    with open(_CONFIG_PATH, encoding="utf-8") as fh:
        config = json.load(fh)

    config["admin_password_hash"] = pw_hash

    with open(_CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(config, fh, indent=4, ensure_ascii=False)
        fh.write("\n")

    print(f"[+] Admin password hash saved to {_CONFIG_PATH}")
    print(f"    Hash: {pw_hash[:16]}...")


if __name__ == "__main__":
    main()
