# Local Coding-Agent Payload Notes

Notes covering how Chassis validates and adapts OpenAI `/v1/chat/completions` payloads from coding agents such as OpenCode, Cline, Roo Code, and Continue.

## Request Quirks Observed in Coding Agents

Coding agents send `/v1/chat/completions` payloads with fields that stricter OpenAI-compatible servers sometimes reject:

- `stream: true` paired with `stream_options: {"include_usage": true}`: some backends reject `stream_options` when `stream` is `false` or when unknown subkeys are included.
- `max_completion_tokens` instead of `max_tokens` for newer model identifiers.
- `tools`, `tool_choice`, and multi-turn `tool_calls` / `role: "tool"` messages.
- Auxiliary fields such as `store`, `metadata`, `parallel_tool_calls`, `service_tier`, `logit_bias`, and `messages[].name`.

## Gateway Validation & Rejections

Chassis explicitly rejects unsupported parameters with HTTP `400` (`error.code: "unsupported_feature"`) instead of silently ignoring them:

- `n` values other than `1`
- `audio`
- `modalities`
- `prediction`
- `web_search_options`

## Backend Sanitization Matrix

| Backend | Status | Default Endpoint | Streaming & Tool Calling Notes | Fields Stripped or Translated |
|---|---|---|---|---|
| `llama-server` (`llama.cpp`) | Shipped | `http://127.0.0.1:8081` (managed) | OpenAI SSE supported; tool calling depends on model chat template and `--jinja` | Strip `store`, `metadata`, `parallel_tool_calls`, `service_tier`, and non-stream `stream_options`; translate `max_completion_tokens` to `max_tokens` |
| `remote_openai` (cloud GPU, provider API, or Colab/Kaggle) | Shipped | User-supplied HTTPS URL | Gateway injects upstream Bearer key without returning it; streaming and tool calling depend on the remote server (use `parallel=2` for self-hosted `llama-server`) | Reject unsupported params above; strip non-stream `stream_options` |
| `ollama` | Shipped | `http://127.0.0.1:11434` (external daemon) | Connects to a running local Ollama server via `/v1/chat/completions` without starting or stopping it | Strip `store`, `metadata`, `parallel_tool_calls`, `service_tier`, and non-stream `stream_options`; translate `max_completion_tokens` to `max_tokens` |

## OpenCode Tips

- Point `baseURL` at `http://127.0.0.1:4000/v1` and use `chassis/chassis-default` (which routes automatically to whichever runtime is currently active and `ready`).
- OpenCode sends a session-title request and the main agent turn in parallel at startup. Use `parallel=2` on Colab/remote `llama-server` or pass `--title` in headless CLI runs.
- Large global MCP servers (dozens of tool schemas) can consume a small local/Colab model's context window quickly.
