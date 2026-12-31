# Connecting OpenCode & curl

Chassis exposes a single OpenAI-compatible gateway at `http://127.0.0.1:4000/v1` so coding agents can switch between local `llama.cpp` models and remote/Colab endpoints without editing agent config.

## OpenCode Setup

1. Start Chassis:
   ```bash
   uv run --directory apps/backend chassis
   ```
2. Open the dashboard at `http://127.0.0.1:8787`.
3. In **Runtimes**, start a local `llama.cpp` model or connect a remote/Colab endpoint.
4. In **API & Integrations**, create a model alias (or pick an existing one) and click **Activate** until it shows `ready`.
5. Click **Reveal** on **Local API Key** so your local key (`ch_local_...`) fills into the generated snippet.
6. Save the JSON snippet as `opencode.json` in your project directory (or `~/.config/opencode/opencode.json` for global use):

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
        "coding-fast": {
          "name": "coding-fast"
        }
      }
    }
  },
  "model": "chassis/coding-fast"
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

- **Use the Chassis local URL (`http://127.0.0.1:4000/v1`), not a Colab Cloudflare URL.** Put the `trycloudflare.com` URL and `colab_...` key inside Chassis under **Runtimes -> Remote OpenAI Endpoints**. Chassis injects the upstream key server-side and records local metrics.
- **Parallel slots on Colab:** OpenCode sends a session-title request and the main turn simultaneously at startup. Keep `parallel` at `2` (the default) when generating Colab notebooks, or pass `--title` in CLI runs.
- **MCP context overhead:** Large global MCP servers (dozens of tool schemas) consume a small 4B model's context window quickly. Disable unneeded MCP servers when targeting small local or Colab models.
- **Qwen3.5 thinking mode:** Qwen3.5 enables thinking (`reasoning_content`) by default. For short non-streaming `max_tokens` budgets, pass `chat_template_kwargs: {"enable_thinking": false}` or give a larger output token budget.

## Testing with curl

Replace `<YOUR_LOCAL_API_KEY>` and `<alias>` (use `curl.exe` in Windows PowerShell):

```bash
curl -sS http://127.0.0.1:4000/v1/chat/completions -H "Content-Type: application/json" -H "Authorization: Bearer <YOUR_LOCAL_API_KEY>" -d '{"model":"<alias>","messages":[{"role":"user","content":"Write a Python add(a, b) function."}],"stream":true}'
```
