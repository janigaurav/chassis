# Connecting OpenCode & curl

Chassis exposes a single OpenAI-compatible gateway at `http://127.0.0.1:4000/v1` so coding agents can switch between local runtimes (`llama.cpp`, Ollama) and remote OpenAI-compatible endpoints (cloud GPUs, provider APIs, or Colab/Kaggle) without editing agent config.

## OpenCode Setup

1. Start Chassis:
   ```bash
   uv run --directory apps/backend chassis
   ```
2. Open the dashboard at `http://127.0.0.1:8787`.
3. In **Runtimes**, start a local `llama.cpp` model, connect an Ollama model, or connect a remote OpenAI-compatible endpoint.
4. In **API & Integrations**, create a model alias (or pick an existing one) and click **Activate** until it shows `ready`.
5. In **API & Integrations -> Coding Agent Configuration**, click **Configure OpenCode** for one-click setup. Chassis writes `~/.config/opencode/opencode.json` (or a chosen project folder), inserts your real local API key automatically, and saves a `.chassis.bak` backup when updating an existing file.
6. If you prefer manual setup, click **Reveal** on **Local API Key** and save the JSON snippet as `opencode.json`:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "provider": {
    "chassis": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "Chassis Local",
      "options": {
        "baseURL": "http://127.0.0.1:4000/v1",
        "apiKey": "<YOUR_LOCAL_API_KEY>"
      },
      "models": {
        "chassis-default": {
          "name": "chassis-default"
        }
      }
    }
  },
  "model": "chassis/chassis-default"
}
```

7. Run OpenCode in that directory:
   ```bash
   opencode
   ```
   Or run a single headless task:
   ```bash
   opencode run --model chassis/<alias> --title test "your prompt"
   ```

## Common Gotchas

- Put the `trycloudflare.com` URL and `colab_...` key inside Chassis under **Runtimes -> Remote OpenAI Endpoints**, and point OpenCode at `http://127.0.0.1:4000/v1`. Chassis injects the upstream key server-side and tracks local metrics.
- OpenCode sends a session-title request and the main turn at the same time on startup. Keep `parallel` at `2` (the default) when generating Colab or Kaggle notebooks, or pass `--title` in CLI runs.
- Large global MCP servers (dozens of tool schemas) fill up a 4B model's context window fast. Disable extra MCP servers when running small local or Colab models.
- Qwen3.5 turns on thinking (`reasoning_content`) by default. For short non-streaming `max_tokens` budgets, pass `chat_template_kwargs: {"enable_thinking": false}` or raise the token budget.

## Testing with curl

Replace `<YOUR_LOCAL_API_KEY>` and `<alias>` (use `curl.exe` in Windows PowerShell):

```bash
curl -sS http://127.0.0.1:4000/v1/chat/completions -H "Content-Type: application/json" -H "Authorization: Bearer <YOUR_LOCAL_API_KEY>" -d '{"model":"<alias>","messages":[{"role":"user","content":"Write a Python add(a, b) function."}],"stream":true}'
```

## Using Ollama Through Chassis

1. Start Ollama locally (`ollama serve`) and pull a model (for example `ollama pull qwen2.5-coder:7b`).
2. In **Runtimes -> Ollama (Local Server)**, click **Sync Ollama models**.
3. Pick the model and click **Connect Ollama**. Chassis connects to `http://127.0.0.1:11434` without starting or stopping your Ollama process.
4. Create and activate an alias in **API & Integrations**. OpenCode keeps using `http://127.0.0.1:4000/v1`.

## Using Hugging Face Inference Router

1. In **Runtimes -> Remote OpenAI Endpoints**, click the **Hugging Face Router** preset (prefills `https://router.huggingface.co/v1`).
2. Paste a fine-grained Hugging Face token with **Inference Providers** permission and save. Free HF accounts get $0/month in router credits (`HTTP 402`), so you need prepaid credits, HF PRO, or a third-party provider key (BYOK) attached in Hugging Face.
3. Connect any registered model and set **Remote model ID** to a router model such as `Qwen/Qwen2.5-Coder-7B-Instruct`.
4. Bind an alias and use `chassis/<alias>` in OpenCode.

## Pre-Stream Fallback Aliases

In **API & Integrations**, each alias has an optional **Fallback alias** dropdown. If the primary alias is unloaded, unreachable, or times out before the first response byte, Chassis routes once to the fallback alias and sets the `X-Chassis-Fallback` response header while keeping the requested alias name in `"model"`. Fallback never runs mid-stream.
