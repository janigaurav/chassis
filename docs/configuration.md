# Configuration, Updating & Testing

## Configuration

Default settings live in [config/default.yaml](../config/default.yaml). Chassis binds to `127.0.0.1` by default and collects no telemetry.

Override defaults with:

- `config/local.yaml` (ignored by Git) for machine-specific paths and presets
- `CHASSIS_CONFIG` pointing to a custom YAML file
- Environment variables:
  - `CHASSIS_HOME`
  - `CHASSIS_APP_HOST`, `CHASSIS_APP_PORT`, `CHASSIS_LOG_LEVEL`
  - `CHASSIS_GATEWAY_HOST`, `CHASSIS_GATEWAY_PORT`
  - `CHASSIS_DATABASE`, `CHASSIS_MODELS_DIR`, `CHASSIS_LOGS_DIR`

Persisted runtime defaults (`defaults.context_length`, `defaults.parallel_slots`, `runtimes.llama_cpp.enabled`) can also be edited in **Settings** and are stored in SQLite (`data/chassis.db`).

## Updating

Chassis never checks GitHub automatically on startup.

### From the dashboard

1. Open **Settings -> Updates & Backup**.
2. Click **Check for updates** to fetch `origin/<branch>` and inspect pending commits.
3. Click **Update now**.

Before pulling, Chassis creates a backup under `data/backups/update-<timestamp>/` containing:

- `chassis.db` (consistent SQLite snapshot)
- `config/local.yaml` (if present)
- `.local_api_key` (if present)

It then runs `git pull --ff-only`, restores any missing user file from the backup, rebuilds `apps/frontend/dist`, runs `uv sync`, and executes Alembic migrations. If local tracked files have uncommitted edits or the branch is detached, the update aborts safely.

### Offline scripts (recommended on Windows)

On Windows, a running `chassis.exe` locks `.venv/Scripts/chassis.exe` during `uv sync`. Stop Chassis with `Ctrl+C` and run:

```powershell
# Windows PowerShell
.\scripts\update.ps1
```

```bash
# macOS / Linux
./scripts/update.sh
```

## CLI Commands

```bash
uv run --directory apps/backend chassis          # start (default; Ctrl+C to stop)
uv run --directory apps/backend chassis status   # check running instance health
uv run --directory apps/backend chassis stop     # stop an instance started elsewhere
uv run --directory apps/backend chassis version  # print version
```

For a single global command (editable install):

```bash
uv tool install --editable ./apps/backend
chassis
```

## Testing

Backend:

```bash
cd apps/backend
uv run ruff check app tests
uv run pytest
```

Frontend (use `npm.cmd` on Windows PowerShell if `npm.ps1` is blocked):

```bash
cd apps/frontend
npm run typecheck
npm test
npm run build
```

If Chassis is running on Windows while you run `uv run`, pass `--no-sync` to avoid hitting the lock on `chassis.exe`.
