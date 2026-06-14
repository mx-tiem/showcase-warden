# Dojo Warden

PC lockdown application for gaming/internet cafés. Part of the Dojo system (Rails API backend + Angular frontend).

## What it does

- **Locks the PC** on boot with a fullscreen overlay preventing any desktop interaction.
- **Login screen** — users authenticate with username/password; the app verifies with the Rails API that the user has an active reservation for *this* PC.
- **Unlocks on success** — overlay is dismissed and the user can use the PC normally.
- **Re-locks on reservation end** — the Rails API pushes an HTTP request to dojo-warden when the reservation is over, and the lock screen reappears. A local timer also acts as a fallback.

## Setup

1. Copy `config/settings.example.json` → `config/settings.json` and fill in:
   - `pc_id` / `machine_id` — must match the machine record in the Rails API.
   - `api_base_url` — URL of the Rails API.
   - `callback_port` — port dojo-warden listens on for lock commands.
   - `callback_secret` — shared secret the Rails API includes when pushing lock commands.
   - `admin_password_hash` — SHA-256 hash of the offline admin password (see below).
   - `boot_lockdown_enabled` — `true` to lock on boot, `false` to skip lockdown.

2. Install dependencies:
   ```
   pip install -e .
   ```

3. Run:
   ```
   python -m src.main
   ```

4. (Optional) Register for auto-start on boot:
   ```
   python scripts/install_startup.py
   ```

## Kill Switches

### Offline Admin Account

When the Rails API is unreachable, an admin can still unlock the PC using a local password:

1. Set the admin password:
   ```
   python scripts/set_admin_password.py
   ```
2. On the lock screen, log in with username `admin` and the password you set.
3. This bypasses the API entirely — no reservation needed.

### Boot Lockdown Toggle

Control whether dojo-warden locks the PC on boot:

```
python scripts/toggle_lockdown.py status    # check current state
python scripts/toggle_lockdown.py enable    # enable lockdown + register startup
python scripts/toggle_lockdown.py disable   # disable lockdown + remove startup
```

When disabled, `main.py` exits immediately on launch and the Windows startup entry is removed.

## API Contract

| Direction | Endpoint | Method | Purpose |
|-----------|----------|--------|---------|
| Warden → Rails | `/warden-login` | POST | Authenticate user + get reservation |
| Rails → Warden | `http://{pc_ip}:{callback_port}/lock` | POST | Lock PC when reservation ends |
