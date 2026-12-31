# Chassis (Local LLM Orchestrator)
## Product Requirements Document (PRD), High-Level Design (HLD), Low-Level Design (LLD) & Engineering Roadmap

**Project Name:** Chassis  
**Document Version:** 1.0  
**Status:** Proposed (Phase 0 In Progress)  
**Product Type:** Open-source, non-profit, local-first developer infrastructure  
**Deployment:** Self-hosted on the user's machine (`127.0.0.1` only)  
**Primary Objective:** Zero mandatory subscription cost for coding-agent inference  
**License:** Apache 2.0  
**Architecture Principle:** Local-first, modular, provider-independent runtime architecture

---

# 1. Executive Summary

## 1.1 Product Vision

**Chassis** is an open-source, non-profit platform that allows individual developers to run AI coding agents without depending on paid AI inference subscriptions or hosted LLM APIs.

Users clone the repository, install the application, start the local server (`chassis start`), and access a local dashboard to configure inference engines, download models, manage model configurations, and monitor resource consumption.

Chassis exposes a unified OpenAI-compatible API endpoint that can be connected to existing coding agents and AI applications.

The platform abstracts away the complexity of managing local LLM infrastructure.

Users should not need to understand llama.cpp command-line arguments, model quantization, GPU offloading, inference server configuration, context allocation, or API routing to get started.

## 1.2 Core Value Proposition

A developer should be able to:

1. Clone the repository.
2. Install and start Chassis (`chassis start`).
3. Open the local WebUI dashboard.
4. Discover or download compatible models.
5. Start an inference runtime.
6. Connect OpenCode, Claude Code (where supported through a compatible provider configuration), Aider, Continue, Roo Code, Cline, or another compatible client.
7. Use the same local endpoint regardless of which inference backend is running.

Chassis makes model management and inference configuration accessible through one interface.

## 1.3 Product Principles

- Local-first: All orchestration and management happen on the user's machine.
- Zero mandatory subscription: No paid inference API is required.
- Open-source and non-profit: Users can inspect, modify, and self-host everything under Apache 2.0.
- OpenAI compatibility: Standard API access for supported clients.
- Runtime independence: Avoid coupling the application to one inference engine.
- Hardware awareness: Adapt configurations to available CPU, RAM, GPU and VRAM.
- Privacy: No conversation data or source code leaves the machine by default.
- Transparency: Clearly show what model is running, where it is running, and how resources are being used.
- Extensibility: Additional inference engines and integrations should be possible without redesigning the core.

---

# 2. Scope and Product Boundaries

## 2.1 In Scope

### Core platform

- Local server and application lifecycle (`chassis start`, `chassis stop`, `chassis status`).
- Web-based management dashboard.
- OpenAI-compatible inference endpoint.
- Model discovery and management.
- Model download and storage management.
- Local inference runtime management.
- Runtime configuration.
- Model aliases and routing.
- Hardware detection.
- Resource monitoring.
- Logs and diagnostics.
- API key management for local clients.
- Configuration persistence.
- Automatic startup and graceful shutdown.

### Initial inference engines

1. llama.cpp
2. Ollama

### Initial model formats

- GGUF for llama.cpp.
- Ollama-managed model artifacts.

### Initial use cases

- Coding agents.
- General-purpose chat.
- Text generation.
- Streaming completions.
- Supported tool/function calling.
- Embeddings as a later capability.

## 2.2 Explicitly Out of Scope for V1

- Automatic cloud GPU provisioning and provider-specific worker orchestration (the opt-in remote runtime and downloadable Google Colab free-GPU notebook bundle are described below).
- Paid hosted inference services.
- User accounts and authentication servers.
- Multi-user remote hosting.
- Kubernetes.
- Distributed inference.
- Model training or fine-tuning.
- Agent execution and terminal management.
- RAG pipelines.
- Vector databases.
- Billing and subscription management.
- Cloud synchronization.
- Mandatory Docker deployment.

Chassis provides inference infrastructure for the local user. Coding agents remain responsible for their own agent loops, file access, terminal execution, and development workflows.

## 2.3 Important Cost Clarification

Chassis itself is free, open-source, and non-profit.

However, free software does not mean every model is unrestricted or every workload is cost-free.

Users may need to consider:

- Electricity.
- Hardware requirements.
- Disk space.
- Model-specific licenses.
- Download bandwidth.
- Model usage restrictions.

The application must not imply that all downloadable models are commercially unrestricted.

---

# 3. Target Users and Use Cases

## 3.1 Primary User

An individual developer who wants to use AI coding agents locally without purchasing recurring inference subscriptions.

Typical environment:

- Windows 11.
- macOS.
- Linux.
- 8–32 GB system RAM.
- Integrated graphics or dedicated GPU.
- NVIDIA, AMD or Apple Silicon hardware.

## 3.2 Main User Stories

**US-01: First-time installation**

As a developer, I want to install Chassis with minimal setup so that I can start using local LLMs quickly.

**US-02: Hardware detection**

As a developer, I want Chassis to detect my available hardware so that it can suggest appropriate models and runtime configurations.

**US-03: Model management**

As a developer, I want to search, download, update, delete and organize models from the dashboard.

**US-04: Runtime management**

As a developer, I want to start, stop and restart inference engines without manually managing terminal processes.

**US-05: Unified API**

As a developer, I want a consistent OpenAI-compatible endpoint regardless of the underlying inference engine.

**US-06: Coding agent integration**

As a developer, I want to connect my preferred coding agent using a local API URL and model name.

**US-07: Model switching**

As a developer, I want to change the active model without changing the endpoint configured in my coding agent.

**US-08: Resource monitoring**

As a developer, I want to monitor token generation speed, memory usage, GPU utilization, and runtime health.

**US-09: Privacy**

As a developer, I want all inference requests and application data to remain on my machine.

**US-10: Recovery**

As a developer, I want Chassis to recover gracefully if a model crashes or an inference runtime becomes unavailable.

---

# 4. Functional Requirements

## 4.1 Application Lifecycle

| ID | Requirement | Priority |
|---|---|---|
| FR-001 | Start the local server (`chassis start`) | P0 |
| FR-002 | Stop the local server gracefully (`chassis stop`) | P0 |
| FR-003 | Open dashboard automatically | P1 |
| FR-004 | Start configured runtime automatically | P1 |
| FR-005 | Detect existing application instances | P0 |
| FR-006 | Handle port conflicts | P0 |
| FR-007 | Provide health-check endpoint | P0 |
| FR-008 | Support Windows, macOS and Linux | P0 |

## 4.2 Hardware Detection

Detect:

- Operating system.
- CPU model and logical cores.
- Total and available system RAM.
- GPU vendor.
- GPU model.
- GPU VRAM, where available.
- Available GPU backends.
- Available disk space.
- Runtime and driver compatibility.

Hardware detection must be modular.

Do not assume NVIDIA CUDA is available.

Support capability discovery for:

- CUDA.
- Vulkan.
- Metal.
- CPU.
- Other backends supported by the installed inference engine.

For the initial implementation, detection should be best-effort. Unsupported hardware must not prevent Chassis from starting.

## 4.3 Model Management

Required features:

- Model catalog.
- Search by model name.
- Search by provider or repository.
- Model metadata.
- Model architecture.
- Parameter count.
- Quantization.
- Context length.
- File size.
- License information when available.
- Download progress.
- Download cancellation.
- Download resume.
- Model deletion.
- Local model import.
- Model validation.

Model sources should be abstracted behind a provider interface.

Initial sources:

- Hugging Face model repositories.
- Ollama model library.
- User-provided local paths.

For GGUF models, support selection of a compatible quantized file.

Do not assume every Hugging Face repository contains GGUF files.

Do not assume that a model's advertised context length can be allocated on the user's hardware.

## 4.4 Runtime Management

Chassis must support:

- Runtime installation or discovery.
- Runtime version detection.
- Runtime configuration.
- Process startup.
- Process shutdown.
- Process monitoring.
- Restart after unexpected failure.
- Runtime logs.
- Runtime health checks.
- Model loading status.
- Runtime-specific configuration profiles.

The runtime manager must not execute arbitrary shell commands derived from user-controlled model metadata.

Use structured argument arrays rather than shell command strings.

## 4.5 Inference API

Expose:

`http://127.0.0.1:4000/v1`

Required endpoints:

| Endpoint | Purpose |
|---|---|
| GET /v1/models | List available model aliases |
| POST /v1/chat/completions | Chat completion |
| POST /v1/completions | Legacy text completion, if supported |
| POST /v1/embeddings | Future capability |
| GET /health | Gateway health |
| GET /ready | Readiness |
| GET /v1/health | Optional detailed inference health |

The chat endpoint must support:

- JSON requests.
- Streaming responses using SSE.
- Non-streaming responses.
- System, user and assistant messages.
- Supported tool definitions.
- Tool-call responses.
- Temperature.
- Top-p.
- Maximum output tokens.
- Stop sequences.
- Model selection.

Unsupported parameters must be handled explicitly rather than silently producing misleading behavior.

The gateway should preserve OpenAI-compatible response structures and error semantics as far as the selected backends permit.

## 4.6 Model Routing

Users configure stable model aliases.

Example:

| Alias | Runtime | Actual model |
|---|---|---|
| coding-fast | llama.cpp | qwen3.5-4b-q4 |
| coding-smart | llama.cpp | qwen-coder-14b |
| general | Ollama | gemma3:4b |
| embedding | Ollama | nomic-embed-text |

A coding agent only needs to know the alias.

Changing the model behind that alias must not require reconfiguring the coding agent.

Routing policies:

- Explicit model alias.
- Active model selection.
- Runtime availability.
- Model capability matching.
- Optional fallback to another configured model.
- Model loading state awareness.

For V1, implement deterministic routing. Avoid building a complicated AI-based model selector.

---

# 5. Non-Functional Requirements

| Category | Requirement |
|---|---|
| Privacy | No external telemetry by default |
| Security | Bind API to localhost by default |
| Performance | Minimal overhead over direct backend inference |
| Reliability | Graceful handling of runtime crashes |
| Portability | Windows, macOS and Linux |
| Maintainability | Modular runtime adapters |
| Extensibility | Plugin-friendly provider interfaces |
| Observability | Structured logs and health metrics |
| Storage | Persistent local configuration |
| Availability | No internet required after application and models are installed |
| Compatibility | OpenAI-compatible API for supported functionality |

Suggested initial targets:

- Dashboard availability within 5 seconds on a typical development machine.
- Gateway overhead below 100 ms at p95, excluding inference and model loading, under local test conditions.
- No memory leaks during sustained inference testing.
- No loss of downloaded model files after application restart.
- Graceful shutdown without orphaning managed processes.

These are engineering targets, not guarantees across all hardware.

---

# 6. High-Level Architecture (HLD)

## 6.1 Architecture Overview

Chassis uses a modular monolith for the control plane, with separately managed inference runtime processes.

Avoid microservices for V1.

Recommended components:

1. Web Dashboard.
2. Local API Server.
3. Model Registry.
4. Runtime Manager.
5. Hardware Detection Service.
6. Model Download Manager.
7. Configuration Manager.
8. Inference Gateway.
9. llama.cpp Adapter.
10. Ollama Adapter.
11. Remote OpenAI-Compatible Adapter (opt-in remote/cloud GPU endpoints).
12. Monitoring and Logging.

## 6.2 Logical Architecture

```mermaid
flowchart TB
    U["Developer"]
    subgraph Clients["External Local Clients"]
        A["OpenCode"]
        B["Aider"]
        C["Cline / Roo Code"]
        D["Other OpenAI-compatible clients"]
    end

    subgraph App["Chassis (Local Control Plane & Gateway)"]
        UI["Web Dashboard"]
        API["FastAPI Control Plane"]
        REG["Model Registry"]
        CFG["Configuration Manager"]
        HW["Hardware Detector"]
        DL["Download Manager"]
        RM["Runtime Manager"]
        GW["OpenAI-Compatible Gateway"]
        MON["Monitoring & Logs"]
    end

    subgraph Runtime["Local Inference Engines"]
        L["llama.cpp / llama-server"]
        O["Ollama"]
        M["Local Models"]
    end

    U --> UI
    A --> GW
    B --> GW
    C --> GW
    D --> GW
    UI --> API
    API --> REG
    API --> CFG
    API --> HW
    API --> DL
    API --> RM
    RM --> L
    RM --> O
    L --> M
    O --> M
    GW --> L
    GW --> O
    RM --> MON
    GW --> MON
```

## 6.3 Component Responsibilities

### A. Web Dashboard

Responsibilities:

- Display system status.
- Show hardware information.
- Manage models.
- Manage runtime instances.
- Configure model aliases.
- Configure inference settings.
- Show logs and metrics.
- Display API integration instructions.

Technology:

- React.
- TypeScript.
- Vite.
- Tailwind CSS.

The dashboard is served locally by Chassis. It must not require an external hosted frontend or external font/asset CDNs.

### B. Control Plane

Technology:

- Python 3.12+.
- FastAPI.
- Pydantic.
- SQLAlchemy.
- SQLite.

Responsibilities:

- Application lifecycle.
- Model management APIs.
- Runtime lifecycle.
- Hardware detection.
- Configuration management.
- Process supervision.
- Health checks.
- Dashboard API.

### C. Inference Gateway

Recommended approach:

Use LiteLLM Proxy or a thin replaceable OpenAI-compatible HTTP/SSE router behind a dedicated gateway interface.

Responsibilities:

- Model alias resolution.
- OpenAI-compatible API.
- Streaming.
- Request validation.
- Backend selection.
- Error translation.
- Basic fallback configuration.

The control plane manages gateway configuration and backend availability.

Do not make the gateway the owner of model lifecycle or hardware detection.

Keep the gateway replaceable through a dedicated interface.

### D. Runtime Adapters

Each inference engine implements a common interface.

Initial implementations:

- LlamaCppAdapter.
- OllamaAdapter.

Responsibilities:

- Detect runtime installation.
- Check runtime version.
- Prepare model configuration.
- Start process or service.
- Stop process or service.
- Check health.
- Discover loaded models.
- Return backend connection details.

### E. Model Registry

Responsibilities:

- Model metadata.
- Model file locations.
- Runtime compatibility.
- Model aliases.
- Download state.
- Model capabilities.
- Context limits.
- Quantization details.

### F. Hardware Detection

Responsibilities:

- CPU detection.
- Memory detection.
- GPU detection.
- VRAM detection.
- Backend availability.
- Runtime capability assessment.

Hardware detection must not be tightly coupled to the inference gateway.

### Remote OpenAI-Compatible Endpoints and Google Colab Free GPU (Opt-in)

Chassis remains local-first and does not require a cloud account. As an explicit opt-in, users may register an externally hosted OpenAI-compatible server (for example `llama-server` running on a Colab or Kaggle GPU exposed through a tunnel, or a Hugging Face Inference Endpoint) as a `remote_openai` runtime.

- Registration stores the normalized `http(s)` base URL on `runtimes.endpoint` and, when supplied, the upstream API key in the hidden setting `runtime_secret.<runtime_id>`. Secrets are never returned by runtime or settings APIs.
- Starting a remote instance probes the endpoint's `/v1/models` with bearer authentication when a key is configured. Chassis does not provision, start, or terminate remote cloud workers.
- The gateway rewrites the alias to the configured remote model name and injects `Authorization: Bearer <api_key>` upstream for both streaming and non-streaming requests. Clients only ever see the local Chassis API key.
- Persisted active remote instances are reattached after a control-plane restart instead of being terminated. The user can still stop (disconnect) the instance from Chassis.
- Requests routed to a remote endpoint leave the local machine; this behavior applies only to models explicitly routed there.

#### Google Colab Free GPU Notebook (MVP)

Google Colab has no API for programmatically creating or starting notebook sessions, so the MVP integration is a self-contained notebook bundle generator rather than an automated runtime adapter:

- `POST /api/v1/runtimes/colab/notebook` generates a downloadable `.ipynb` and matching bootstrap script for a chosen model source: Hugging Face repo + quant (for example `unsloth/Qwen3-4B-GGUF` + `Q4_K_M`) or a direct HTTPS GGUF URL. Optional Hugging Face token supports gated repositories.
- The single code cell checks for an NVIDIA GPU, installs a CUDA `llama.cpp` server (official prebuilt release when host glibc is 2.38+ and the binary runs; otherwise builds from source for the detected GPU compute capability, which is required on Colab's Ubuntu 22.04/glibc 2.35), downloads the GGUF model, launches `llama-server` on the Colab GPU with an API key and model alias, warms up and benchmarks the model, starts a free Cloudflare Quick Tunnel, verifies `/v1/models` through the public URL, and prints `CHASSIS_ENDPOINT`, `CHASSIS_API_KEY`, `CHASSIS_MODEL_ID`, and measured `CHASSIS_WARM_OUTPUT_TPS`. Server/tunnel logs are written under `/content/chassis-colab/logs/`, and the cell prints a `llama-server.log` tail if the server exits early.
- The dashboard defaults to the recommended free-T4 model: `unsloth/Qwen3.5-4B-GGUF` with `Q4_K_M` (~2.74 GB, measured ~61 tok/s warm output on a T4 at 16k context), with a faster `unsloth/Qwen3.5-2B-GGUF` `Q4_K_M` preset. Free Colab's typical T4 (16 GB VRAM, 320+ GB/s) is not guaranteed; see the README for hardware and Colab-policy caveats.
- The notebook embeds configurable context size, parallel slots, a max session auto-stop timer (default 180 minutes), and an idle auto-stop timer (default 60 minutes; `0` disables either).
- The dashboard exposes this flow under Runtimes → Google Colab Free GPU, downloads the `.ipynb`, and prefills the generated API key (and suggested remote model ID) in the Remote OpenAI Endpoints registration form. The user uploads/runs the notebook in Colab, then pastes the printed endpoint into Chassis.
- Free Colab caveats are surfaced in the UI and docs: sessions can be interrupted without warning, GPU time is not guaranteed, traffic leaves the local machine through a public Cloudflare Quick Tunnel protected by the generated API key, and Chassis cannot automatically stop the Colab session.

Full cloud worker provisioning APIs and provider-specific lifecycle management remain out of scope for this phase; the Colab notebook bundle is generated locally and started manually by the user.

---

# 7. Technology Stack

| Layer | Recommended technology |
|---|---|
| Frontend | React + TypeScript |
| Build tooling | Vite |
| Styling | Tailwind CSS |
| Backend | Python + FastAPI |
| Validation | Pydantic |
| Database | SQLite |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Inference gateway | LiteLLM Proxy (behind gateway interface) or thin local router |
| Local runtime 1 | llama.cpp |
| Local runtime 2 | Ollama |
| Hardware detection | psutil + platform-specific adapters |
| Logging | Python logging / structlog |
| API documentation | OpenAPI |
| Testing | pytest |
| Frontend testing | Vitest + Playwright |
| Packaging | Platform-specific installer/scripts initially |
| API schema | OpenAI-compatible |

Do not introduce Redis, PostgreSQL, Kubernetes, Celery or a message broker for V1.

Chassis is a single-user local application. SQLite is sufficient.

---

# 8. Low-Level Design (LLD)

## 8.1 Application Startup Sequence

Expected startup:

1. User executes `chassis start`.
2. Application checks whether another instance is running.
3. Configuration is loaded (`config/default.yaml` + overrides).
4. Database is initialized and migrations are verified.
5. Hardware detection runs.
6. Runtime installations are discovered.
7. Previously configured models are loaded into the registry.
8. Runtime manager checks configured startup policies.
9. Inference gateway starts.
10. Control plane becomes ready.
11. Dashboard becomes accessible.
12. Application reports the local API endpoint.

Startup must be resilient.

If Ollama is unavailable, llama.cpp should still work.

If no inference runtime is installed, the dashboard should still start and provide setup instructions.

## 8.2 Process Management

The control plane supervises child processes.

Maintain:

- Process ID.
- Runtime type.
- Model ID.
- Start timestamp.
- Command arguments.
- Working directory.
- Backend URL.
- Health status.
- Exit code.
- Last error.

Use operating-system process APIs.

On shutdown:

1. Stop accepting new runtime-management operations.
2. Stop managed inference processes gracefully.
3. Wait for configured shutdown timeout.
4. Force terminate remaining managed processes if necessary.
5. Persist state.
6. Shut down the API server.

Never terminate unrelated Ollama or llama.cpp processes.

For externally managed services, only connect or disconnect. Do not terminate them unless the user explicitly enables application ownership.

## 8.3 Runtime Adapter Interface

Define an abstract base class:

```python
class RuntimeAdapter:

    def detect(self) -> RuntimeInfo:
        ...

    def get_version(self) -> str:
        ...

    def list_models(self) -> list[RuntimeModel]:
        ...

    def start(self, config: RuntimeConfig) -> RuntimeInstance:
        ...

    def stop(self, instance_id: str) -> bool:
        ...

    def health(self, instance_id: str) -> HealthStatus:
        ...

    def get_endpoint(self, instance_id: str) -> str:
        ...
```

Each adapter must implement the same contract.

### LlamaCppAdapter

Responsibilities:

- Locate llama-server executable.
- Validate GGUF model path.
- Validate optional multimodal projector.
- Build structured startup arguments.
- Select GPU backend.
- Configure GPU layers.
- Configure context size.
- Configure parallel slots.
- Configure flash attention where supported.
- Configure KV cache types where supported.
- Start and monitor llama-server.
- Discover model health.
- Stop the managed process.

Example command:

```powershell
llama-server `
  --model "C:\Models\model.gguf" `
  --host 127.0.0.1 `
  --port 8081 `
  -c 8192 `
  -ngl 99 `
  --parallel 1
```

The command is illustrative. Actual arguments must be validated against the installed llama.cpp version.

Chassis must not assume every llama.cpp build supports the same flags.

### OllamaAdapter

Responsibilities:

- Detect Ollama installation.
- Connect to an existing local Ollama service.
- Discover available models.
- Pull models when requested.
- Start or stop models through supported Ollama mechanisms.
- Query model metadata.
- Monitor runtime health.

Default endpoint:

```text
http://127.0.0.1:11434
```

Prefer using Ollama's documented APIs instead of spawning additional Ollama server instances.

## 8.4 Runtime State Machine

```mermaid
stateDiagram-v2
    [*] --> Discovered
    Discovered --> Configured
    Configured --> Starting
    Starting --> Loading
    Loading --> Ready
    Starting --> Failed
    Loading --> Failed
    Ready --> Stopping
    Ready --> Unhealthy
    Unhealthy --> Restarting
    Restarting --> Ready
    Restarting --> Failed
    Stopping --> Stopped
    Failed --> Starting
    Stopped --> [*]
```

State definitions:

- Discovered: Runtime detected.
- Configured: Runtime configuration validated.
- Starting: Process startup initiated.
- Loading: Model loading in progress.
- Ready: Backend health check successful.
- Unhealthy: Backend unavailable or not responding.
- Restarting: Recovery operation in progress.
- Stopping: Graceful shutdown initiated.
- Stopped: Runtime no longer active.
- Failed: Startup or recovery failed.

Avoid treating a running process as equivalent to a ready model.

## 8.5 Model Registry Schema

Use SQLite (`data/chassis.db`).

### Table: models

| Column | Type | Description |
|---|---|---|
| id | UUID | Primary key |
| name | TEXT | Model display name |
| provider | TEXT | Model source |
| repository | TEXT | Source repository |
| filename | TEXT | Model file |
| local_path | TEXT | Local model path |
| format | TEXT | GGUF / Ollama |
| quantization | TEXT | Q4_K_M, Q5_K_M etc. |
| architecture | TEXT | Model architecture |
| parameters | TEXT | Parameter count |
| context_length | INTEGER | Advertised context |
| file_size_bytes | INTEGER | Model size |
| license | TEXT | License identifier |
| download_status | TEXT | Download state |
| created_at | DATETIME | Creation timestamp |
| updated_at | DATETIME | Last update |

### Table: runtimes

| Column | Type | Description |
|---|---|---|
| id | UUID | Primary key |
| name | TEXT | Runtime name |
| type | TEXT | llama.cpp / Ollama / remote_openai |
| version | TEXT | Runtime version |
| executable_path | TEXT | Binary path |
| endpoint | TEXT | Backend endpoint |
| status | TEXT | Current state |
| managed | BOOLEAN | Application-owned |
| created_at | DATETIME | Creation timestamp |

### Table: runtime_instances

| Column | Type | Description |
|---|---|---|
| id | UUID | Instance identifier |
| runtime_id | UUID | Runtime reference |
| model_id | UUID | Model reference |
| pid | INTEGER | Process ID |
| port | INTEGER | Backend port |
| status | TEXT | Runtime state |
| config_json | JSON | Runtime configuration |
| started_at | DATETIME | Start time |
| last_health_check | DATETIME | Last health check |
| last_error | TEXT | Error details |

### Table: model_aliases

| Column | Type | Description |
|---|---|---|
| id | UUID | Primary key |
| alias | TEXT | Public API model name |
| model_id | UUID | Model reference |
| runtime_instance_id | UUID | Active runtime |
| enabled | BOOLEAN | Availability |
| priority | INTEGER | Routing priority |
| created_at | DATETIME | Creation timestamp |

### Table: settings

| Column | Type | Description |
|---|---|---|
| key | TEXT | Setting identifier |
| value_json | JSON | Setting value |
| updated_at | DATETIME | Update timestamp |

### Table: download_jobs

| Column | Type | Description |
|---|---|---|
| id | UUID | Download identifier |
| model_id | UUID | Model reference |
| source_url | TEXT | Download URL |
| destination_path | TEXT | Destination |
| total_bytes | INTEGER | Expected size |
| downloaded_bytes | INTEGER | Downloaded size |
| status | TEXT | Job state |
| error | TEXT | Error details |

Use foreign keys, appropriate indexes, and migrations.

Store large model artifacts outside SQLite.

## 8.6 Configuration Management

Suggested configuration (`config/default.yaml`):

```yaml
app:
  host: 127.0.0.1
  port: 8787
  log_level: INFO

gateway:
  host: 127.0.0.1
  port: 4000
  api_key_required: true

storage:
  database: data/chassis.db
  models_directory: models
  logs_directory: logs

runtimes:
  llama_cpp:
    enabled: true
    executable: auto
    default_host: 127.0.0.1

  ollama:
    enabled: true
    endpoint: http://127.0.0.1:11434

defaults:
  runtime: llama_cpp
  context_length: 8192
  parallel_slots: 1

security:
  external_access: false
  telemetry: false
```

Configuration requirements:

- Validate on startup.
- Provide sensible defaults.
- Support environment variable overrides (`CHASSIS_*`).
- Never store secrets in source control.
- Support configuration backup and restore.
- Document configuration migrations.

## 8.7 Hardware Detection Design

Create a hardware abstraction layer.

```python
class HardwareDetector:

    def get_system_info(self):
        ...

    def get_cpu_info(self):
        ...

    def get_memory_info(self):
        ...

    def get_gpu_info(self):
        ...

    def get_available_backends(self):
        ...

    def get_disk_info(self):
        ...
```

Suggested integrations:

- psutil for CPU and memory.
- pynvml or nvidia-smi for NVIDIA GPUs.
- Metal/system profiling for macOS.
- Vulkan device discovery where available.
- Platform-specific APIs for AMD and Intel GPUs.

GPU detection should be independent of runtime availability.

If a GPU cannot be detected, fall back to CPU information.

### Hardware-aware recommendations

The recommendation engine should consider:

- Model parameter count.
- Quantization.
- Model file size.
- Runtime overhead.
- Context size.
- KV cache allocation.
- GPU VRAM.
- System RAM.
- Available disk space.

Do not recommend a model based only on its GGUF file size.

A model that fits on disk may not fit in memory.

The initial recommendation system should be conservative and explain its assumptions.

---

# 9. API Design

## 9.1 Control Plane API

Base URL:

`http://127.0.0.1:8787/api/v1`

### System

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /system/info | Hardware information |
| GET | /system/health | Application health |
| GET | /system/metrics | Resource metrics |
| GET | /system/diagnostics | Diagnostic information |

### Models

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /models | List models |
| GET | /models/{id} | Model details |
| POST | /models/search | Search catalog |
| POST | /models/download | Start download |
| GET | /models/downloads | List downloads |
| GET | /models/downloads/{id} | Download status |
| DELETE | /models/downloads/{id} | Cancel download |
| DELETE | /models/{id} | Delete model |
| POST | /models/import | Import local model |

### Runtimes

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /runtimes | List runtimes |
| POST | /runtimes/detect | Detect installations |
| POST | /runtimes/remote | Register or update a remote OpenAI-compatible runtime |
| POST | /runtimes/colab/notebook | Generate a Google Colab free-GPU notebook bundle |
| GET | /runtimes/{id} | Runtime details |
| DELETE | /runtimes/{id} | Delete a remote runtime registration |
| POST | /runtimes/{id}/start | Start runtime / connect remote instance |
| POST | /runtimes/{id}/stop | Stop runtime / disconnect remote instance |
| POST | /runtimes/{id}/restart | Restart runtime / reconnect remote instance |
| GET | /runtimes/{id}/health | Health check |
| GET | /runtimes/{id}/logs | Runtime logs |
| POST | /runtimes/{id}/test-completion | Direct completion probe |

### Aliases

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /aliases | List model aliases |
| POST | /aliases | Create alias |
| PUT | /aliases/{id} | Update alias |
| DELETE | /aliases/{id} | Delete alias |
| POST | /aliases/{id}/activate | Activate model |

### Configuration

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /settings | Read settings |
| PUT | /settings | Update settings |
| POST | /settings/backup | Export settings |
| POST | /settings/restore | Restore settings |

## 9.2 OpenAI-Compatible API

Base URL:

`http://127.0.0.1:4000/v1`

Example model discovery:

```bash
curl http://127.0.0.1:4000/v1/models \
  -H "Authorization: Bearer local-token"
```

Example chat request:

```bash
curl http://127.0.0.1:4000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer local-token" \
  -d '{
    "model": "coding-fast",
    "messages": [
      {
        "role": "user",
        "content": "Explain this Python function."
      }
    ],
    "stream": true
  }'
```

The gateway preserves streaming chunks and the final termination signal.

Tool-call support must be validated against each runtime and model. Do not assume every open-weight model implements reliable tool calling.

## 9.3 API Error Handling

Standardize errors for:

- Unknown model.
- Model not loaded.
- Runtime unavailable.
- Invalid request.
- Unsupported feature.
- Backend timeout.
- Backend process crash.
- Out-of-memory failure.
- Context length exceeded.

Include a stable error code, meaningful message, and request ID.

Never expose internal filesystem paths, API credentials, or arbitrary subprocess output to API clients.

---

# 10. Model Management and Download Architecture

## 10.1 Provider Abstraction

Create a common interface:

```python
class ModelProvider:

    def search(self, query: str):
        ...

    def get_details(self, model_id: str):
        ...

    def list_files(self, model_id: str):
        ...

    def download(self, model_id: str, file_id: str):
        ...
```

Implement:

- HuggingFaceProvider.
- OllamaLibraryProvider.
- LocalFilesystemProvider.

## 10.2 Download Requirements

- Resumable downloads where the source supports range requests.
- Progress reporting.
- Download cancellation.
- Partial-file cleanup.
- File integrity verification.
- Disk-space checks.
- Duplicate model detection.
- Safe path validation.
- Atomic finalization after successful download.

Never trust arbitrary URLs or archive contents without validation.

## 10.3 Model Compatibility Metadata

Track:

- Model architecture.
- Required tokenizer.
- Model format.
- Quantization.
- Supported runtime.
- Context window.
- Vision capability.
- Tool-calling capability.
- Embedding capability.
- License.

Capability metadata should distinguish verified support from repository-provided claims.

---

# 11. Dashboard UX Specification

The dashboard is a central part of Chassis.

It should feel like a developer infrastructure control panel rather than a generic chatbot interface.

## 11.1 Navigation

Sidebar:

1. Overview.
2. Models.
3. Runtimes.
4. API & Integrations.
5. Hardware.
6. Monitoring.
7. Settings.
8. Logs.

## 11.2 Overview Page

Display:

- Application status.
- Gateway status.
- Active runtime.
- Active model.
- GPU utilization.
- VRAM usage.
- RAM usage.
- CPU usage.
- Tokens per second.
- Recent inference requests.
- Runtime errors.

## 11.3 Models Page

Display:

- Installed models.
- Available catalog.
- Model size.
- Quantization.
- Context capacity.
- Runtime compatibility.
- Capabilities.
- Download status.

Actions:

- Search.
- Download.
- Import.
- Delete.
- Load.
- Unload.
- Set alias.

## 11.4 Runtime Page

Display:

- Runtime name.
- Version.
- Executable path.
- Backend type.
- Running status.
- Port.
- Loaded model.
- Runtime configuration.
- Recent logs.

Actions:

- Start.
- Stop.
- Restart.
- Configure.
- View logs.

## 11.5 API & Integrations Page

Display:

- Base URL.
- API key.
- Available model aliases.
- Copyable connection details.
- Example curl requests.
- Client-specific configuration examples.

Include setup guides for:

- OpenCode.
- Aider.
- Continue.
- Cline.
- Roo Code.
- Claude Code, subject to supported API configuration and feature compatibility.

Do not claim universal compatibility merely because a client accepts an OpenAI-compatible URL.

## 11.6 Monitoring Page

Display:

- Inference request count.
- Average response time.
- TTFT.
- Tokens per second.
- Model load duration.
- GPU utilization.
- VRAM usage.
- RAM usage.
- Backend error rate.

Metrics should be collected locally.

---

# 12. Security and Privacy

Security is a core requirement because coding agents may send proprietary source code to the inference endpoint.

## 12.1 Network Security

Default binding:

- Control plane: 127.0.0.1.
- Gateway: 127.0.0.1.
- llama.cpp: 127.0.0.1.
- Ollama: local interface.

No public network exposure by default.

## 12.2 API Authentication

Generate a random local API key during initial setup.

Requirements:

- Store a secure hash where practical.
- Display the key only when explicitly requested.
- Allow rotation.
- Never log authorization headers.
- Never commit keys to configuration files.
- Support an explicitly configured unauthenticated localhost mode only if needed.

## 12.3 Process Security

- Avoid `shell=True`.
- Use structured process arguments.
- Validate executable paths.
- Restrict model paths to approved directories or explicitly approved imports.
- Avoid arbitrary executable downloads.
- Validate downloaded artifacts.
- Apply process termination safeguards.

## 12.4 Privacy Requirements

Default behavior:

- No analytics.
- No telemetry.
- No cloud synchronization.
- No remote logging.
- No automatic external inference.
- No conversation persistence by Chassis.

Model catalog and download access may use external services when requested by the user.

All external network interactions must be clearly identifiable.

---

# 13. Reliability and Resilience

## 13.1 Runtime Failure

If a runtime crashes:

1. Detect process exit.
2. Mark runtime unhealthy.
3. Record diagnostic information.
4. Check whether the model has an alternate configured runtime.
5. Apply configured recovery policy.
6. Update dashboard status.

Do not blindly restart indefinitely.

Use bounded restart attempts and backoff.

## 13.2 Model Switching

Model switching must be explicit.

Recommended sequence:

1. Validate target model.
2. Validate runtime compatibility.
3. Validate available memory.
4. Check active requests.
5. Apply configured drain or cancellation policy.
6. Unload current model if required.
7. Start target model.
8. Wait for readiness.
9. Update alias routing.
10. Report success.

Never update the active alias before the new model is ready.

If model loading fails, preserve the previous working configuration where possible.

## 13.3 Concurrent Requests

Initial configuration:

- One active model per llama.cpp runtime instance.
- One inference slot by default on memory-constrained hardware.
- Configurable parallelism.
- Bounded request queue.
- Request timeout.
- Graceful cancellation.

Do not promise unlimited parallel inference.

---

# 14. Coding Agent Compatibility

The primary product experience is the ability to connect existing coding agents.

## 14.1 OpenCode

Provide a documented OpenAI-compatible provider configuration referencing the local base URL, local API key, and selected model alias. Validate using an actual OpenCode installation.

## 14.2 Aider

Provide an example using its OpenAI-compatible model configuration and local endpoint. Validate basic completion, streaming, repository context, multi-file changes, and long responses.

## 14.3 Continue

Provide an example model configuration using the local OpenAI-compatible provider. Validate model discovery and completion behavior.

## 14.4 Cline and Roo Code

Provide configuration guidance using their supported custom OpenAI-compatible provider settings. Test normal completions, tool-call behavior, JSON arguments, and multi-step agent operations.

## 14.5 Claude Code

Treat compatibility as conditional. Claude Code may require an Anthropic-compatible interface (`/v1/messages`) or specific provider configuration. Investigate supported environment variables and API semantics before claiming support, and consider an optional Anthropic-to-OpenAI translation adapter if needed.

## 14.6 Compatibility Matrix

| Client | Basic chat | Streaming | Tool calling | Status |
|---|---|---|---|---|
| OpenCode | Test | Test | Test | Pending |
| Aider | Test | Test | Test | Pending |
| Continue | Test | Test | Test | Pending |
| Cline | Test | Test | Test | Pending |
| Roo Code | Test | Test | Test | Pending |
| Claude Code | Conditional | Conditional | Conditional | Pending |

---

# 15. Repository Structure

```text
chassis/
│
├── apps/
│   ├── backend/
│   │   ├── app/
│   │   │   ├── api/
│   │   │   │   └── v1/
│   │   │   │       ├── system.py
│   │   │   │       ├── models.py
│   │   │   │       ├── runtimes.py
│   │   │   │       ├── aliases.py
│   │   │   │       └── settings.py
│   │   │   │
│   │   │   ├── core/
│   │   │   │   ├── config.py
│   │   │   │   ├── security.py
│   │   │   │   ├── logging.py
│   │   │   │   └── exceptions.py
│   │   │   │
│   │   │   ├── models/
│   │   │   │   ├── database.py
│   │   │   │   ├── model.py
│   │   │   │   ├── runtime.py
│   │   │   │   └── alias.py
│   │   │   │
│   │   │   ├── services/
│   │   │   │   ├── model_service.py
│   │   │   │   ├── runtime_service.py
│   │   │   │   ├── download_service.py
│   │   │   │   ├── routing_service.py
│   │   │   │   └── hardware_service.py
│   │   │   │
│   │   │   ├── runtimes/
│   │   │   │   ├── base.py
│   │   │   │   ├── llama_cpp.py
│   │   │   │   └── ollama.py
│   │   │   │
│   │   │   ├── providers/
│   │   │   │   ├── base.py
│   │   │   │   ├── huggingface.py
│   │   │   │   ├── ollama_library.py
│   │   │   │   └── filesystem.py
│   │   │   │
│   │   │   ├── hardware/
│   │   │   │   ├── base.py
│   │   │   │   ├── cpu.py
│   │   │   │   ├── memory.py
│   │   │   │   ├── nvidia.py
│   │   │   │   ├── amd.py
│   │   │   │   └── apple.py
│   │   │   │
│   │   │   ├── gateway/
│   │   │   │   ├── manager.py
│   │   │   │   └── config_generator.py
│   │   │   │
│   │   │   ├── monitoring/
│   │   │   ├── cli.py
│   │   │   └── main.py
│   │   │
│   │   ├── migrations/
│   │   ├── tests/
│   │   └── pyproject.toml
│   │
│   └── frontend/
│       ├── src/
│       │   ├── components/
│       │   ├── pages/
│       │   ├── hooks/
│       │   ├── services/
│       │   ├── stores/
│       │   ├── types/
│       │   └── App.tsx
│       ├── public/
│       └── package.json
│
├── config/
│   ├── default.yaml
│   └── example.yaml
│
├── scripts/
│   ├── install.ps1
│   └── install.sh
│
├── docs/
│   ├── PRD.md
│   ├── HLD.md
│   ├── LLD.md
│   ├── API.md
│   ├── INSTALLATION.md
│   ├── DEVELOPMENT.md
│   ├── TESTING.md
│   └── SECURITY.md
│
├── tests/
│   ├── integration/
│   └── e2e/
│
├── data/
├── models/
├── logs/
├── .gitignore
├── README.md
├── LICENSE
└── pyproject.toml
```

The runtime data directories (`data/`, `models/`, `logs/`) must be configurable and must never be committed to Git.

---

# 16. Testing Strategy

Testing is a first-class engineering requirement.

## 16.1 Unit Testing

Backend: Configuration validation, model registry, alias management, runtime adapters, hardware detection, download management, process supervision, gateway configuration generation, error translation.

Frontend: Component rendering, API service behavior, form validation, runtime status, model state transitions, error handling.

## 16.2 Integration Testing

1. Control plane with SQLite.
2. Control plane with mocked runtime.
3. llama.cpp startup and shutdown.
4. Ollama connectivity.
5. Model alias resolution.
6. Gateway-to-runtime connectivity.
7. Streaming responses.
8. Runtime crash recovery.
9. Model switching.
10. Configuration persistence.

## 16.3 API Contract Testing

Verify `/v1/models`, `/v1/chat/completions`, non-streaming & streaming responses, invalid model/parameters, unauthorized requests, backend unavailable, and tool-call response structure.

## 16.4 End-to-End Testing (Playwright)

- **E2E-001:** First startup & dashboard health.
- **E2E-002:** Hardware discovery.
- **E2E-003:** Model management & import.
- **E2E-004:** Runtime startup & readiness.
- **E2E-005:** Inference & streaming.
- **E2E-006:** Real coding agent integration.
- **E2E-007:** Model switching.
- **E2E-008:** Runtime crash recovery.
- **E2E-009:** Restart persistence.
- **E2E-010:** Privacy (no unexpected outbound calls, no telemetry, no leaked API keys).

## 16.5 Performance Testing

Benchmark direct `llama.cpp` inference against gateway-routed inference for gateway overhead, TTFT, tokens/sec, memory consumption, GPU utilization, and model load duration.

---

# 17. Implementation Roadmap

Recommended development schedule: 8 weeks.

## Phase 0: Foundation (Week 1)

Objectives: Repository initialization, project structure, development environment, backend foundation, frontend foundation, database initialization, logging, configuration management, health endpoints.

Deliverables: Working backend, working frontend, SQLite persistence, local application startup (`chassis start`).

Acceptance criteria: Application starts on Windows, macOS and Linux where supported; dashboard loads; backend health check succeeds; configuration survives restart.

## Phase 1: llama.cpp Integration (Week 2)

Objectives: llama.cpp discovery, version detection, GGUF import, runtime configuration, process lifecycle, health checks, logs.

## Phase 2: Inference Gateway (Week 3)

Objectives: OpenAI-compatible gateway (`127.0.0.1:4000/v1`), model aliases, llama.cpp connection, streaming, authentication.

## Phase 3: Ollama Integration (Week 4)

Objectives: Ollama adapter, existing service discovery, model discovery, model loading, backend selection, alias routing.

## Phase 4: Model Management (Week 5)

Objectives: Hugging Face integration, search, metadata, resumable downloads, cancellation, local import, disk management.

## Phase 5: Dashboard and Monitoring (Week 6)

Objectives: Overview dashboard, hardware page, runtime page, model page, logs, metrics, configuration editor.

## Phase 6: Reliability and Security (Week 7)

Objectives: Process supervision, failure recovery, API key management, port conflict handling, request timeouts, model switching, security testing.

## Phase 7: Packaging and Release (Week 8)

Objectives: Installation scripts, documentation, compatibility testing, CI pipeline, release packaging.

---

# 18. CI/CD and Quality Gates

Use GitHub Actions for backend linting (`ruff`), type checking (`mypy`/`pyright`), unit tests (`pytest`), frontend lint/typecheck/tests (`Vitest`/`Playwright`), dependency checks, and cross-platform smoke tests. GPU-dependent integration tests must be separately labeled.

---

# 19. Architectural Decisions (ADRs)

- ADR-001 (Local-first deployment): All control services run locally for privacy and simplicity.
- ADR-002 (Modular monolith): Single FastAPI control plane; no microservices for V1.
- ADR-003 (Replaceable OpenAI-compatible gateway): Keep the inference gateway behind an internal interface (LiteLLM Proxy or a thin local HTTP/SSE router).
- ADR-004 (Multiple runtime adapters): Support `llama.cpp` and `Ollama` through a common interface.
- ADR-005 (SQLite): Persist metadata in SQLite without requiring an external database server.
- ADR-006 (No mandatory Docker): Native local execution for direct GPU and hardware access.
- ADR-007 (Local model storage): Store model artifacts in a configurable local disk directory.
- ADR-008 (OpenAI compatibility): Expose a stable OpenAI-compatible API endpoint.
- ADR-009 (No built-in coding agent): Focus on local inference infrastructure rather than competing with coding agents.

---

# 20. Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Hardware incompatibility | High | Hardware abstraction and CPU fallback |
| GPU memory exhaustion | High | Conservative resource estimation |
| Runtime version differences | Medium | Runtime capability detection |
| Model incompatibility | High | Model metadata validation |
| Tool-calling inconsistency | High | Per-model capability testing |
| Gateway overhead | Medium | Benchmark against direct inference |
| Runtime process leaks | High | Process supervision |
| Download interruptions | Medium | Resume and integrity verification |
| API incompatibility | High | Client-specific integration tests |
| Cross-platform issues | High | OS-specific integration tests |
| Model license restrictions | Medium | Display license and source metadata |
| Malicious model downloads | High | Trusted source controls and safe file handling |

---

# 21. Release Definition

- V0.1 (Developer Preview): FastAPI control plane, SQLite, `llama.cpp` integration, basic model import, gateway, OpenAI-compatible chat endpoint, basic dashboard.
- V0.2 (Multi-Runtime): Ollama integration, model aliases, runtime switching, model catalog, hardware detection, improved dashboard.
- V0.3 (Developer Experience): OpenCode, Aider, Cline, and Roo Code integrations, monitoring, error handling, installation scripts.
- V1.0 (Stable Release): Windows, macOS, and Linux support, full documentation, stable runtime management, secure local API, download management, model switching, automated tests.

---

# 22. Definition of Done

- [ ] Fresh installation works.
- [ ] Application starts locally.
- [ ] Dashboard loads without external hosting.
- [ ] Hardware detection works or degrades gracefully.
- [ ] llama.cpp can be discovered and managed.
- [ ] Ollama can be discovered and managed.
- [ ] GGUF models can be imported.
- [ ] Model downloads work.
- [ ] Model aliases work.
- [ ] Gateway exposes `/v1/models`.
- [ ] Chat completions work.
- [ ] Streaming works.
- [ ] Authentication works.
- [ ] At least one real coding agent completes a coding task.
- [ ] Model switching works.
- [ ] Runtime crashes are handled.
- [ ] Application restart preserves settings.
- [ ] No unexpected external inference calls occur.
- [ ] No managed child processes are orphaned.
- [ ] Documentation covers installation and troubleshooting.
- [ ] CI passes.

---

# 23. Engineering Contract

- Work incrementally; verify each phase with unit/integration tests, documentation, and working commits.
- Keep runtime adapters independent, use typed Python and strict TypeScript, avoid `shell=True`, never commit downloaded models or API keys, and never silently ignore unsupported inference parameters.
- **Core promise:** *Bring your own hardware. Run your own models. Use your preferred coding agent. Pay no mandatory inference subscription.*
