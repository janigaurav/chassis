# Chassis

Local LLM orchestrator and OpenAI-compatible gateway for coding agents. It runs on your own machine with no required cloud account or subscription.

## What is working (Phase 0 to Phase 2)

- FastAPI control plane at `http://127.0.0.1:8787` and OpenAI-compatible gateway at `http://127.0.0.1:4000/v1`
- Health, readiness, hardware, request history, and log endpoints (`/health`, `/ready`, `/api/v1/system/health`, `/api/v1/system/info`, `/api/v1/system/logs`, `/api/v1/system/requests`)
- SQLite metadata storage with SQLAlchemy and Alembic migrations (`data/chassis.db`)
- YAML configuration with environment variable overrides (`CHASSIS_*`)
- File and console logging with bearer token redaction, plus PID and port checks (`chassis start`, `chassis stop`, `chassis status`)
- Local GGUF validation and directory import (`/api/v1/models/import`), including multimodal `mmproj` pairing and multi-part shard detection
- `llama.cpp` (`llama-server`) discovery, version and device probing, supervised start/stop/restart, health checks, and runtime logs (`/api/v1/runtimes`)
- Model alias CRUD and readiness-gated activation (`/api/v1/aliases`), SSE streaming and non-streaming `/v1/chat/completions`, payload sanitization, and rotatable local API key auth (`/api/v1/settings/api-key`)
- Local React, TypeScript, Vite, and Tailwind CSS dashboard (`Overview`, `Models`, `Runtimes`, `API & Integrations`, `Hardware`, `Settings`, `Logs`)

Later phases add Ollama support, model catalog downloads, monitoring metrics, and packaged installers. See [docs/PRD.md](docs/PRD.md) for the full specification and [docs/client-compatibility-notes.md](docs/client-compatibility-notes.md) for early coding-agent payload notes.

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
uv run --directory apps/backend chassis start
```

Stop or check status from the repository root:

```powershell
uv run --directory apps/backend chassis stop
uv run --directory apps/backend chassis status
```

Or install it globally in editable mode (`uv tool install -e ./apps/backend`) so `chassis start`, `chassis stop`, and `chassis status` work from any directory.

Open `http://127.0.0.1:8787` in your browser (OpenAI-compatible gateway at `http://127.0.0.1:4000/v1`).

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
