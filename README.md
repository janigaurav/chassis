# Chassis

Local LLM orchestrator and OpenAI-compatible gateway for coding agents. It runs on your own machine with no required cloud account or subscription.

## What is working

- FastAPI control plane at `http://127.0.0.1:8787` and OpenAI-compatible gateway at `http://127.0.0.1:4000/v1`
- Health, readiness, hardware, local metrics, request history, and log endpoints (`/health`, `/ready`, `/api/v1/system/health`, `/api/v1/system/info`, `/api/v1/system/metrics`, `/api/v1/system/logs`, `/api/v1/system/requests`)
- SQLite metadata storage with SQLAlchemy and Alembic migrations (`data/chassis.db`)
- YAML configuration with environment variable overrides (`CHASSIS_*`)
- File and console logging with bearer token redaction, plus PID and port checks (`chassis start`, `chassis stop`, `chassis status`)
- Local GGUF validation and directory import (`/api/v1/models/import`), including multimodal `mmproj` pairing, multi-part shard detection, and `llama.cpp` `models.ini` per-model preset import (`/api/v1/models/import-presets`)
- `llama.cpp` (`llama-server`) discovery, version and device probing, supervised start/stop/restart, health checks, and runtime logs (`/api/v1/runtimes`)
- Remote OpenAI-compatible endpoints (`remote_openai`) for Colab, Kaggle, or Hugging Face tunnels: register an endpoint and optional API key (`POST /api/v1/runtimes/remote`), probe `/v1/models`, and let the gateway inject upstream bearer authentication without returning the key to clients
- Google Colab free-GPU notebook generator (`POST /api/v1/runtimes/colab/notebook`): build a downloadable one-cell `.ipynb` that installs `llama.cpp`, downloads a GGUF model from a Hugging Face repo+quant or direct GGUF URL, starts `llama-server` with an API key, opens a free Cloudflare Quick Tunnel, and prints the endpoint for Chassis
- Model alias CRUD and readiness-gated activation (`/api/v1/aliases`), SSE streaming and non-streaming `/v1/chat/completions`, payload sanitization, and rotatable local API key auth (`/api/v1/settings/api-key`)
- Local React, TypeScript, Vite, and Tailwind CSS dashboard (`Overview`, `Models`, `Runtimes`, `API & Integrations`, `Hardware`, `Monitoring`, `Settings`, `Logs`)

Still planned: Hugging Face model search and resumable GGUF downloads (Phase 4), optional Ollama adapter (Phase 3), automatic crash recovery and backoff (Phase 6), and packaged installers (Phase 7). See [docs/client-compatibility-notes.md](docs/client-compatibility-notes.md) for coding-agent payload notes, [CONTRIBUTING.md](CONTRIBUTING.md) for contributor setup, and [SECURITY.md](SECURITY.md) for our local-first security posture.

### Untested Client Integrations (TODO)

Only **OpenCode** and **curl** are verified and shown in the dashboard right now. These clients are still untested:

- Aider
- Continue
- Cline / Roo Code
- Claude Code (requires Anthropic `/v1/messages` compatibility)

## Connecting OpenCode

1. Start Chassis (`uv run --directory apps/backend chassis`) and open `http://127.0.0.1:8787`.
2. Start a local `llama.cpp` model or connect a remote/Colab endpoint in **Runtimes**.
3. Open **API & Integrations**, create a model alias (or use an existing one), and click **Activate** until it shows `ready`.
4. Click **Reveal** on **Local API Key** so the OpenCode snippet includes your local key.
5. Copy the generated JSON and save it as `opencode.json` in your project directory (or `~/.config/opencode/opencode.json` for global use).
6. Run `opencode` in that directory (or `opencode run --model chassis/<alias> --title test "your prompt"` for headless CLI runs).

Note: When using Google Colab `llama-server`, keep `parallel` at `2` (the default) because OpenCode sends a session-title request and the main turn in parallel at startup.

## Free Google Colab GPU (MVP)

Chassis can prepare a Google Colab free-GPU worker notebook. Colab has no provisioning API, so Chassis generates the self-contained bundle and you run it manually:

1. In **Runtimes → Google Colab Free GPU**, use the default T4 preset (**Hugging Face repo + quant**: `unsloth/Qwen3.5-4B-GGUF` + `Q4_K_M`), pick the faster `Qwen3.5-2B` preset, choose your own **Hugging Face repo + quant**, or use a **Direct GGUF URL**. Optionally adjust context/session limits, then click **Generate Colab notebook**.
2. Open [Google Colab](https://colab.research.google.com/), select a GPU runtime via **Runtime → Change runtime type → Hardware accelerator: T4 GPU → Save**, then reconnect/disconnect the old CPU runtime, upload the downloaded `.ipynb`, and run its single code cell. If the cell still reports no GPU, free GPU capacity was not assigned; wait and retry later.
3. The cell installs `llama.cpp` (official CUDA prebuilt when host glibc is 2.38+; Colab's Ubuntu 22.04 uses glibc 2.35, so it automatically compiles `llama.cpp` from source for the detected GPU architecture, which takes a few extra minutes on the first run), downloads the model, starts `llama-server` with an API key, warms up and benchmarks the model, opens a free Cloudflare Quick Tunnel, health-checks the public endpoint, and prints `CHASSIS_ENDPOINT`, `CHASSIS_API_KEY`, `CHASSIS_MODEL_ID`, and measured `CHASSIS_WARM_OUTPUT_TPS`. `llama-server` and `cloudflared` logs are written to `/content/chassis-colab/logs/`, and the tail of `llama-server.log` is printed in the cell if the server exits early.
4. Paste `CHASSIS_ENDPOINT` into **Remote OpenAI Endpoints** below (the generated API key is prefilled), save the runtime, connect your registered model using the printed remote model ID, and verify with **Check health** / **Quick Completion Check**.

Free Colab GPU hardware and model choice:

- Free Colab typically assigns a **Tesla T4** (Turing, 16 GB GDDR6 VRAM, 320+ GB/s memory bandwidth, 2,560 CUDA cores, 70 W), usually paired with ~12.7 GB system RAM and 2 vCPUs. Assignment is dynamic and not guaranteed; Colab's FAQ says GPU availability, idle/max lifetime, and usage limits vary over time (free notebooks run at most 12 hours when available).
- Default recommendation: **`unsloth/Qwen3.5-4B-GGUF` `Q4_K_M`** (~2.74 GB). A real T4 `llama.cpp` benchmark (`ggml-org/llama.cpp` issue #29513, 16k context, CUDA, q8_0 KV cache) measured **~61 tok/s warm output** — comfortably above 40 tok/s and close to a ~70 tok/s target.
- Faster/lighter option: **`unsloth/Qwen3.5-2B-GGUF` `Q4_K_M`** (~1.28 GB). Smaller models trade some quality for more speed; 8B-class models land around ~49 tok/s on T4.
- The generated notebook warms up with two short completions and prints the measured speed as `CHASSIS_WARM_OUTPUT_TPS`, so you can verify throughput on your actual assigned GPU.

The notebook supports an optional Hugging Face token for gated repositories, configurable context size and parallel slots (default 2, so OpenCode's session-title and main turns do not block each other), a max session auto-stop timer (default 180 minutes), and an idle auto-stop timer (default 60 minutes; `0` disables either timer).

Free Colab caveats: sessions can disconnect or be reclaimed without warning, GPU availability and hours are not guaranteed, and traffic passes through a public Cloudflare Quick Tunnel protected by the generated API key. Google's Colab FAQ prohibits remote-control (SSH/remote desktop) and web-service/file-hosting use on free managed runtimes without compute units, and notes those runtimes may be terminated without warning; use this only for personal interactive work, comply with Colab's terms, and stop the Colab cell when done. Chassis does not auto-provision or auto-stop Colab sessions.

Direct API: `POST /api/v1/runtimes/colab/notebook`.

## Prerequisites

- Python 3.12+ (`uv` or `venv`)
- Node.js 20+ and npm (to build or develop the dashboard)

## Quick Start

1. Install backend dependencies:

```bash
cd apps/backend
uv sync --extra dev
```

2. Build the dashboard:

```bash
cd apps/frontend
npm install
npm run build
```

3. Start Chassis (press `Ctrl+C` to stop):

```bash
uv run --directory apps/backend chassis
```

Or install the `chassis` command globally in editable mode once:

```bash
uv tool install --editable ./apps/backend
chassis
```

Open `http://127.0.0.1:8787` in your browser (OpenAI-compatible gateway at `http://127.0.0.1:4000/v1`).

*(On Windows PowerShell, use `npm.cmd` if ExecutionPolicy blocks `npm.ps1`.)*

## Configuration

Default settings live in [config/default.yaml](config/default.yaml). Override them with a custom YAML file via `CHASSIS_CONFIG` (or `config/local.yaml`), or with environment variables such as `CHASSIS_APP_PORT`, `CHASSIS_LOG_LEVEL`, and `CHASSIS_DATABASE`.

Chassis binds to `127.0.0.1` by default and collects no telemetry.

## Updating

In the dashboard under **Settings → Updates & Backup**, click **Check for updates** (Chassis never checks GitHub automatically on startup). If updates are available, click **Update now**. Before pulling, Chassis backs up `data/chassis.db`, `config/local.yaml`, and `data/.local_api_key` into `data/backups/update-<timestamp>/`, verifies they remain intact after `git pull --ff-only`, rebuilds `apps/frontend/dist`, syncs backend dependencies, and runs DB migrations.

To update while Chassis is stopped (recommended on Windows so `chassis.exe` is not locked):

```powershell
# Windows PowerShell
.\scripts\update.ps1
```

```bash
# macOS / Linux
./scripts/update.sh
```

## Testing

Backend (macOS, Linux, or Windows):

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

## License

Apache License 2.0. See [LICENSE](LICENSE).
