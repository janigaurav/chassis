# Contributing to Chassis

Thanks for helping improve Chassis. It is an open-source, single-user, locally operated LLM orchestrator and OpenAI-compatible gateway under the Apache License 2.0.

## Local Setup

Requirements:

- Python 3.12+ (`uv` recommended)
- Node.js 20+ and npm
- Optional: `llama-server` (`llama.cpp`) for live local inference tests

Install dependencies:

```bash
uv sync --directory apps/backend --extra dev
npm --prefix apps/frontend install
```

On Windows PowerShell, use `npm.cmd` if script execution policy blocks `npm.ps1`.

## Running Locally

```bash
npm --prefix apps/frontend run build
uv run --directory apps/backend chassis
```

Open `http://127.0.0.1:8787` (OpenAI-compatible gateway at `http://127.0.0.1:4000/v1`). Press `Ctrl+C` to stop.

Machine-specific overrides go in `config/local.yaml` (ignored by Git). Never commit `data/`, `logs/`, `models/`, `.local_api_key`, `.gguf` files, or API keys.

## Checks Before Opening a Pull Request

The GitHub Actions workflow in `.github/workflows/ci.yml` is manual-only (`workflow_dispatch`) to avoid consuming free-tier minutes automatically, so run checks locally before opening a PR:

```bash
uv run --directory apps/backend ruff check app tests
uv run --directory apps/backend pytest
npm --prefix apps/frontend run typecheck
npm --prefix apps/frontend test
npm --prefix apps/frontend run build
```

## Guidelines

- Keep changes focused and minimal; avoid introducing extra infrastructure (Redis, Docker, Postgres) for single-user local flows.
- Never use `shell=True` when spawning subprocesses; pass structured argument lists.
- Keep default network bindings strictly local (`127.0.0.1`, `localhost`, or `::1`).
- Do not add analytics, telemetry, or external CDN dependencies.
- Add or update unit tests for backend services and frontend components you change.
- Contributions are licensed under the Apache License 2.0.
