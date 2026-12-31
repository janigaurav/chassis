# Security Policy

Chassis is designed as a single-user, local-first control plane and OpenAI-compatible gateway. Security and privacy matter because coding agents may send private source code through the gateway.

## Security Model

- **Localhost binding by default:** The control plane (`:8787`), OpenAI gateway (`:4000`), and managed `llama-server` instances bind to `127.0.0.1` unless `security.external_access` is explicitly enabled.
- **No telemetry:** Chassis sends no analytics, crash reports, or external phone-home requests.
- **Gateway authentication:** A random local API key (`ch_local_*`) is generated on first run. Only its SHA-256 hash is stored in SQLite; the plaintext copy in `data/.local_api_key` uses restrictive file permissions (`0600` on POSIX, user-only ACL via `icacls` best effort on Windows).
- **Control plane trust boundary:** Control plane endpoints on `:8787` (including key reveal/rotation and runtime management) have no separate login and assume only the local user can reach localhost. Do not expose `:8787` to untrusted networks.
- **Log hygiene:** Request metrics stay in memory with no prompt or completion text stored. Log filters scrub `Bearer` tokens and bare `ch_local_*` keys from log messages, args, and tracebacks.
- **Remote / Colab caveat:** When you connect a `remote_openai` endpoint (such as a Google Colab Cloudflare Quick Tunnel), inference prompts leave your machine over HTTPS to that endpoint. Chassis injects the upstream Bearer key server-side and never returns it to gateway clients.

## Reporting a Vulnerability

Please do **not** open a public GitHub issue for security vulnerabilities.

Instead, report vulnerabilities privately through GitHub Security Advisories on this repository (`https://github.com/janigaurav/chassis/security/advisories/new`).

Include:

1. A concise description of the issue and potential impact.
2. Steps to reproduce (without sharing personal API keys or proprietary code).
3. Your OS, Python version, and Chassis commit or version.

I will acknowledge reports as quickly as possible and coordinate a fix before public disclosure.
