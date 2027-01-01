# Chassis

Run coding agents on free cloud GPUs (Colab/Kaggle) or local models (llama.cpp/Ollama) through one OpenAI-compatible gateway. No mandatory subscription, no paid cloud GPU provisioning, no payment methods, and no telemetry.

Chassis runs a control plane (`http://127.0.0.1:8787`) and a unified OpenAI-compatible gateway (`http://127.0.0.1:4000/v1`) on your machine so coding agents stay pointed at one endpoint while you switch between cloud GPU notebooks, Hugging Face Router, `llama.cpp`, and Ollama. Colab and Kaggle notebook helpers are experimental and user-launched; free GPU availability is not guaranteed, and both platforms restrict persistent hosting on free runtimes.

## Quick Start

**Prerequisites:** Python 3.12+ (`uv` recommended), Node.js 20+ and npm. Optional: `llama-server` (`llama.cpp`) for local inference.

```bash
git clone https://github.com/janigaurav/chassis.git
cd chassis

uv sync --directory apps/backend --extra dev
npm --prefix apps/frontend install
npm --prefix apps/frontend run build

uv run --directory apps/backend chassis
```

Open `http://127.0.0.1:8787` in your browser. Press `Ctrl+C` to stop.

*(On Windows PowerShell, use `npm.cmd` if script execution policy blocks `npm.ps1`.)*

## Features

- **Unified OpenAI gateway (`:4000/v1`):** Model aliases with single-hop pre-stream fallback routing, readiness-gated switching, SSE streaming, payload sanitization, and rotatable local API keys (`ch_local_*`).
- **Model management & Hugging Face downloads:** Search GGUF repos on Hugging Face, inspect quantization, size, and license metadata, check free disk space, and download with pause/resume and GGUF header validation.
- **Local `llama.cpp` management:** Binary discovery, GGUF import (with `mmproj` pairing and shard detection), `models.ini` preset import, supervised start/stop/restart, health checks, and logs.
- **Local Ollama adapter:** Detects a running Ollama server (`http://127.0.0.1:11434`), syncs pulled models, connects them through the same `:4000/v1` gateway, and never starts or kills your Ollama daemon.
- **Remote OpenAI endpoints & experimental notebook helpers:** Register any OpenAI-compatible HTTPS endpoint (including a one-click **Hugging Face Router** preset) with server-side Bearer key injection, or generate an **experimental** one-cell Google Colab or Kaggle `.ipynb` notebook.
- **Local dashboard:** `Overview`, `Models`, `Runtimes` (with collapsible local hardware details), `API & Integrations` (OpenCode & curl), `Monitoring` (TTFT, `tok/s`, latency chart, error rate, toggleable host stats), `Settings` (with manual check & backup-safe self-update), and `Logs`.
- **Privacy by default:** Localhost-only binding, zero telemetry, redacted logs, and in-memory request metrics with no prompts or completions stored.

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
