# Chassis

Local-first control plane and OpenAI-compatible inference gateway for coding agents. Switch seamlessly between local runtimes (`llama.cpp`, Ollama), cloud GPUs, and remote provider APIs from one `127.0.0.1` endpoint — zero telemetry and no mandatory cloud dependency.

**[Quick Start](#quick-start) · [Screenshots](#screenshots) · [Features](#features) · [Benchmarks](#benchmarks) · [Docs](#documentation) · [Roadmap](#roadmap--todo) · [Security](SECURITY.md)**

---

Chassis keeps its web dashboard (`http://127.0.0.1:8787`) and OpenAI-compatible gateway (`http://127.0.0.1:4000/v1`) on your own machine, exposing a single `chassis-default` target so coding agents like OpenCode never need config edits when you swap models or backends.

![Chassis System Overview](docs/images/overview.png)

## Quick Start

**Prerequisites:** Python 3.12+ (`uv` recommended), Node.js 20+ and npm. Optional: `llama-server` (`llama.cpp`) or Ollama for local inference.

Everything installs locally inside the repository folder (`.venv/` and `node_modules/`), with nothing installed globally:

```powershell
# Windows PowerShell
git clone https://github.com/janigaurav/chassis.git
cd chassis
.\scripts\run.ps1
```

```bash
# macOS / Linux
git clone https://github.com/janigaurav/chassis.git
cd chassis
./scripts/run.sh
```

Open `http://127.0.0.1:8787` in your browser. Press `Ctrl+C` to stop.

The launcher skips installs and rebuilds when nothing has changed. Pass `-Rebuild` (`--rebuild` on macOS/Linux) to force a clean sync and frontend build, or run the steps manually:

```bash
uv sync --directory apps/backend --extra dev
npm --prefix apps/frontend install
npm --prefix apps/frontend run build
uv run --directory apps/backend chassis
```

## Screenshots

| **Runtimes (`llama.cpp`, Ollama & Remote)** | **Models & Hugging Face Downloads** |
|---|---|
| ![Chassis Runtimes](docs/images/runtimes.png) | ![Chassis Models](docs/images/models.png) |

| **Monitoring & Latency Metrics** | **API & Integrations (OpenCode Setup)** |
|---|---|
| ![Chassis Monitoring](docs/images/monitoring.png) | ![Chassis API and Integrations](docs/images/integrations.png) |

## Features

- **Unified OpenAI gateway (`:4000/v1`):** Single `chassis-default` gateway model that routes directly to your active `ready` runtime (`llama.cpp`, Ollama, or remote endpoint), with SSE streaming, payload sanitization, and rotatable local API keys (`ch_local_*`).
- **Model management and Hugging Face downloads:** Search GGUF repos on Hugging Face, inspect quantization, size, and license metadata, check free disk space, and download with pause/resume/delete and GGUF header checks.
- **Local `llama.cpp` supervision:** Binary discovery, GGUF import (`mmproj` pairing and shard detection), `models.ini` preset sync, supervised start/stop/restart, health checks, and logs.
- **Local Ollama adapter:** Detects a running Ollama server (`http://127.0.0.1:11434`), syncs pulled models, and routes them through `:4000/v1` without starting or stopping your Ollama daemon.
- **Remote OpenAI-compatible providers and notebook helpers:** Connect any OpenAI-compatible HTTP(S) endpoint (paid or free cloud GPU servers, provider APIs, or the Hugging Face Router preset) with server-side Bearer key injection, or generate an experimental Google Colab or Kaggle `.ipynb` notebook.
- **Local dashboard:** `Overview`, `Models`, `Runtimes` (with collapsible local hardware details), `API & Integrations` (one-click `opencode.json` setup and `curl`), `Monitoring` (TTFT, `tok/s`, latency chart, error rate, toggleable host stats), `Settings` (manual check and backup-safe self-update), and `Logs` (real-time SSE streaming).
- **Privacy defaults:** Localhost-only binding, zero telemetry, redacted logs, and in-memory request metrics that don't store prompts or completions.

## Benchmarks

Measured live through the Chassis gateway against a Google Colab **Tesla T4** (16 GB VRAM) running `Qwen3.5-4B` (`Q4_K_M`, 16k context, CUDA, `q8_0` KV cache via Cloudflare Quick Tunnel — see [Free Colab & Kaggle GPU Guide](docs/colab-gpu.md)):

| Metric | Measured Result | Notes |
|---|---|---|
| **Warm Output Speed** | **47 – 56 tok/s** | Live gateway SSE stream through Cloudflare tunnel (~61 tok/s upstream reference) |
| **Time to First Token (TTFT)** | **~1.2 s** | Over public Quick Tunnel from local agent |
| **Gateway Proxy Overhead** | **~1.3%** | Measured streaming overhead in Chassis `:4000/v1` proxy |

> **Note:** Colab and Kaggle notebook helpers are experimental and user-launched; free GPU availability is not guaranteed, and both platforms restrict persistent hosting on free runtimes.

## Documentation

| Guide | What it covers |
|---|---|
| [Connecting OpenCode & curl](docs/opencode-setup.md) | Step-by-step `opencode.json` setup, CLI usage, and common gotchas |
| [Free Google Colab & Kaggle GPU (Experimental)](docs/colab-gpu.md) | One-cell notebook flow, model choices, throughput, and caveats |
| [Configuration, Updating & Testing](docs/configuration.md) | `CHASSIS_*` overrides, safe self-update scripts, backups, and test commands |
| [Client Compatibility Notes](docs/client-compatibility-notes.md) | Payload sanitization, rejected parameters, and backend matrix |
| [Contributing](CONTRIBUTING.md) | Local dev setup, checks, and PR guidelines |
| [Security Policy](SECURITY.md) | Threat model, key handling, and vulnerability reporting |

## Roadmap / TODO

- **Untested client integrations:** Aider, Continue, Cline / Roo Code, and Claude Code (requires Anthropic `/v1/messages` compatibility).
- **Packaging (Phase 7):** Platform installers and desktop packaging.

## License

Apache License 2.0. See [LICENSE](LICENSE).
