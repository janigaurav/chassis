# Local Coding-Agent Payload Notes

Notes carried over from early gateway spike testing (`FreeInference/docs/phase0-spike.md`) that apply directly to local `llama-server` and `Ollama` backends in Chassis.

## Request Quirks Observed in Coding Agents

Coding agents such as Cline, Continue, and OpenCode send `/v1/chat/completions` payloads with fields that stricter OpenAI-compatible servers sometimes reject:

- `stream: true` paired with `stream_options: {"include_usage": true}`: some backends reject `stream_options` when `stream` is `false` or when unknown subkeys are included.
- `max_completion_tokens` instead of `max_tokens` for newer model identifiers.
- `tools`, `tool_choice`, and multi-turn `tool_calls` / `role: "tool"` messages.
- Auxiliary fields such as `store`, `metadata`, `parallel_tool_calls`, `logit_bias`, and `messages[].name`.

## Local Backend Sanitization Targets (Phase 2 Reference)

| Backend | Default Local Endpoint | Streaming & Tool Calling Notes | Fields to Strip or Translate |
|---|---|---|---|
| `llama-server` (`llama.cpp`) | `http://127.0.0.1:8080/v1` | OpenAI SSE supported; tool calling depends on model chat template and `--jinja` | Strip `store`, `metadata`, `parallel_tool_calls`, and non-stream `stream_options`; translate `max_completion_tokens` to `max_tokens` |
| `Ollama` | `http://127.0.0.1:11434/v1` | Supports `stream_options.include_usage`; tool calling depends on model | Strip `store`, `metadata`, `parallel_tool_calls`, and non-stream `stream_options`; translate `max_completion_tokens` to `max_tokens` |
