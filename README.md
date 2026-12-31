# Chassis

Local LLM orchestrator and OpenAI-compatible gateway for coding agents. It runs on your own machine with no required cloud account or subscription.

## What is working (Phase 0)

- FastAPI control plane at `http://127.0.0.1:8787`
- Health and readiness endpoints (`/health`, `/ready`, `/api/v1/system/health`, `/api/v1/system/info`)
- SQLite metadata storage with SQLAlchemy and Alembic migrations (`data/chassis.db`)
- YAML configuration with environment variable overrides (`CHASSIS_*`)
- File and console logging with bearer token redaction, plus PID and port checks (`chassis start`, `chassis stop`, `chassis status`)
- Local React, TypeScript, Vite, and Tailwind CSS dashboard shell

Later phases add `llama.cpp` process management, the unified `127.0.0.1:4000/v1` OpenAI-compatible gateway, Ollama support, model downloads, and agent setup guides. See [docs/PRD.md](docs/PRD.md) for the full specification and [docs/client-compatibility-notes.md](docs/client-compatibility-notes.md) for early coding-agent payload notes.

## Prerequisites

- Python 3.12+ (`uv` or `venv`)
- Node.js 20+ and npm (to build or develop the dashboard)

## Quick Start

1. Install backend dependencies:

```powershell
cd apps/backend
uv sync --extra dev
```

2. Build the dashboard:

```powershell
cd apps/frontend
npm install
npm run build
```

3. Start Chassis from the repository root:

```powershell
.\scripts\start.ps1
```

Or run the CLI directly from `apps/backend`:

```powershell
uv run chassis start
```

Open `http://127.0.0.1:8787` in your browser.

## Configuration

Default settings live in [config/default.yaml](config/default.yaml). Override them with a custom YAML file via `CHASSIS_CONFIG` (or `config/local.yaml`), or with environment variables such as `CHASSIS_APP_PORT`, `CHASSIS_LOG_LEVEL`, and `CHASSIS_DATABASE`.

Chassis binds to `127.0.0.1` by default and collects no telemetry.

## Testing

Backend:

```powershell
cd apps/backend
uv run ruff check app tests
uv run pytest
```

Frontend:

```powershell
cd apps/frontend
npm run typecheck
npm test
npm run build
```

## License

Apache License 2.0. See [LICENSE](LICENSE).
