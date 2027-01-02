import { useState } from "react";
import { InfoTip } from "../components/InfoTip";
import { configureOpenCode, fetchApiKeyInfo, rotateApiKey } from "../services/api";
import type { ApiKeyInfo, ModelItem, RuntimeItem } from "../types/system";

interface IntegrationsPageProps {
  models: ModelItem[];
  runtimes?: RuntimeItem[];
  defaultContextLength?: number;
  apiKeyInfo: ApiKeyInfo | null;
  onApiKeyUpdated: (next: ApiKeyInfo) => void;
}

type ClientGuide = "opencode" | "curl";

const GATEWAY_MODEL = "chassis-default";

export function IntegrationsPage({
  models,
  runtimes = [],
  defaultContextLength = 8192,
  apiKeyInfo,
  onApiKeyUpdated,
}: IntegrationsPageProps) {
  const [busy, setBusy] = useState(false);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [revealedKey, setRevealedKey] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [guide, setGuide] = useState<ClientGuide>("opencode");
  const [ocScope, setOcScope] = useState<"global" | "project">("global");
  const [ocProjectDir, setOcProjectDir] = useState("");
  const [ocSetDefault, setOcSetDefault] = useState(true);
  const [ocBusy, setOcBusy] = useState(false);

  const gatewayUrl = apiKeyInfo?.gateway_url ?? "http://127.0.0.1:4000/v1";
  const displayKey = revealedKey ?? "<YOUR_LOCAL_API_KEY>";

  const activeInstances = runtimes
    .map((rt) => ({ runtime: rt, instance: rt.active_instance }))
    .filter(
      (
        entry,
      ): entry is {
        runtime: RuntimeItem;
        instance: NonNullable<RuntimeItem["active_instance"]>;
      } => Boolean(entry.instance),
    );
  const readyEntry =
    activeInstances.find((entry) => entry.instance.status === "ready") ??
    activeInstances[0] ??
    null;
  const activeInstance = readyEntry?.instance ?? null;
  const activeModel = activeInstance
    ? models.find((m) => m.id === activeInstance.model_id) ?? null
    : null;
  const activeModelLabel = activeInstance
    ? String(
        activeInstance.config?.remote_model_name ??
          activeInstance.model_name ??
          activeModel?.name ??
          activeInstance.model_id,
      )
    : null;

  const activeCtx = (() => {
    const raw = activeInstance?.config?.ctx_size;
    return typeof raw === "number" && Number.isFinite(raw) && raw >= 256 ? raw : null;
  })();
  const contextLimit =
    activeCtx ??
    activeModel?.profile?.ctx_size ??
    activeModel?.context_length ??
    defaultContextLength;
  const outputLimit = Math.min(4096, Math.max(1024, Math.floor(contextLimit / 4)));

  async function handleRevealKey() {
    setError(null);
    setBusy(true);
    try {
      const info = await fetchApiKeyInfo(true);
      setRevealedKey(info.api_key ?? null);
      onApiKeyUpdated(info);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reveal API key.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRotateKey() {
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const info = await rotateApiKey();
      setRevealedKey(info.api_key ?? null);
      onApiKeyUpdated(info);
      setNotice("Generated a new local API key.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not rotate API key.");
    } finally {
      setBusy(false);
    }
  }

  async function handleConfigureOpenCode() {
    setError(null);
    setNotice(null);
    if (ocScope === "project" && !ocProjectDir.trim()) {
      setError("Enter a project folder path for project scope.");
      return;
    }
    setOcBusy(true);
    try {
      const res = await configureOpenCode({
        scope: ocScope,
        project_dir: ocScope === "project" ? ocProjectDir.trim() : undefined,
        alias: GATEWAY_MODEL,
        context_limit: contextLimit,
        output_limit: outputLimit,
        set_default_model: ocSetDefault,
      });
      const backupNote = res.backup_path ? ` (backup saved to ${res.backup_path})` : "";
      setNotice(`OpenCode configured at ${res.path}${backupNote}. Run 'opencode' to start.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to configure OpenCode.");
    } finally {
      setOcBusy(false);
    }
  }

  async function copyText(text: string, label: string, tag: string) {
    try {
      await navigator.clipboard.writeText(text);
      setNotice(`Copied ${label}.`);
      setCopiedKey(tag);
      setTimeout(() => setCopiedKey((cur) => (cur === tag ? null : cur)), 1500);
    } catch {
      setError("Clipboard copy failed in this browser context.");
    }
  }

  function renderGuideSnippet(): string {
    switch (guide) {
      case "opencode":
        return JSON.stringify(
          {
            $schema: "https://opencode.ai/config.json",
            provider: {
              chassis: {
                npm: "@ai-sdk/openai-compatible",
                name: "Chassis Local",
                options: {
                  baseURL: gatewayUrl,
                  apiKey: displayKey,
                },
                models: {
                  [GATEWAY_MODEL]: {
                    name: GATEWAY_MODEL,
                    limit: {
                      context: contextLimit,
                      output: outputLimit,
                    },
                  },
                },
              },
            },
            model: `chassis/${GATEWAY_MODEL}`,
          },
          null,
          2,
        );
      case "curl":
        return `curl -sS ${gatewayUrl}/chat/completions -H "Content-Type: application/json" -H "Authorization: Bearer ${displayKey}" -d '{"model":"${GATEWAY_MODEL}","messages":[{"role":"user","content":"Write a Python add(a, b) function."}],"stream":true}'`;
    }
  }

  const snippet = renderGuideSnippet();

  return (
    <div className="space-y-6">
      <header className="border-b border-[#e2dfd7] pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-[#16181d]">
          API &amp; Integrations
        </h1>
        <p className="mt-1 text-sm text-[#5a606b]">
          Connect coding agents to one stable local endpoint using{" "}
          <span className="font-mono text-[#16181d]">{GATEWAY_MODEL}</span>. Any model you start on
          Runtimes automatically serves requests sent to it.
        </p>
      </header>

      {error ? (
        <div
          role="alert"
          className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-4 py-3 text-sm text-[#8a2318]"
        >
          {error}
        </div>
      ) : null}
      {notice ? (
        <div
          role="status"
          className="rounded border border-[#b9dfd6] bg-[#eef7f5] px-4 py-2.5 text-sm text-[#0f766e]"
        >
          {notice}
        </div>
      ) : null}

      <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <article className="rounded-lg border border-[#e2dfd7] bg-white p-5 space-y-4">
          <h2 className="text-sm font-semibold text-[#16181d]">Gateway Endpoint &amp; Local Key</h2>

          <div className="space-y-1">
            <p className="text-xs text-[#5a606b]">OpenAI-Compatible Base URL</p>
            <div className="flex flex-wrap sm:flex-nowrap items-center gap-2">
              <code className="min-w-0 flex-1 rounded border border-[#e2dfd7] bg-[#f7f6f2] px-3 py-2 font-mono text-xs text-[#16181d] break-all">
                {gatewayUrl}
              </code>
              <button
                type="button"
                onClick={() => void copyText(gatewayUrl, "Base URL", "url")}
                className="rounded border border-[#d6d2c9] bg-white px-3 py-2 min-h-10 sm:min-h-0 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] shrink-0 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
              >
                {copiedKey === "url" ? "Copied!" : "Copy"}
              </button>
            </div>
          </div>

          <div className="space-y-1">
            <p className="text-xs text-[#5a606b]">
              Local API Key ({apiKeyInfo?.api_key_required ? "Required" : "Optional"})
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <code className="min-w-0 flex-1 basis-44 rounded border border-[#e2dfd7] bg-[#f7f6f2] px-3 py-2 font-mono text-xs text-[#16181d] break-all">
                {revealedKey ?? (apiKeyInfo?.prefix || "Not generated yet")}
              </code>
              {revealedKey ? (
                <button
                  type="button"
                  onClick={() => void copyText(revealedKey, "API key", "key")}
                  className="rounded border border-[#d6d2c9] bg-white px-3 py-2 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                >
                  {copiedKey === "key" ? "Copied!" : "Copy"}
                </button>
              ) : (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleRevealKey()}
                  className="rounded border border-[#d6d2c9] bg-white px-3 py-2 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                >
                  Reveal
                </button>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleRotateKey()}
                className="rounded border border-[#d6d2c9] bg-white px-3 py-2 text-xs font-medium text-[#5a606b] hover:bg-[#f2f0ea] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
              >
                Rotate
              </button>
            </div>
          </div>
        </article>

        <article className="rounded-lg border border-[#e2dfd7] bg-white p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <h2 className="text-sm font-semibold text-[#16181d]">Gateway Model Target</h2>
              <InfoTip
                label="Gateway Model Target"
                text="OpenCode and curl always call chassis-default. Start or switch models on Runtimes without editing your client configuration."
              />
            </div>
            <span
              className={`rounded border px-2 py-0.5 font-mono text-xs ${
                activeInstance?.status === "ready"
                  ? "border-[#b9dfd6] bg-[#eef7f5] text-[#0f766e]"
                  : "border-[#d6d2c9] bg-[#f7f6f2] text-[#5a606b]"
              }`}
            >
              {activeInstance ? activeInstance.status : "unloaded"}
            </span>
          </div>

          <dl className="space-y-2.5 text-sm">
            <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-b border-[#f0ede6] pb-2">
              <dt className="text-[#5a606b]">Gateway Model ID</dt>
              <dd className="font-mono font-semibold text-[#16181d]">{GATEWAY_MODEL}</dd>
            </div>
            <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-b border-[#f0ede6] pb-2">
              <dt className="text-[#5a606b]">Active Runtime Model</dt>
              <dd className="min-w-0 font-mono text-xs text-right text-[#16181d] break-all">
                {activeModelLabel
                  ? `${activeModelLabel} (${readyEntry?.runtime.type ?? "runtime"})`
                  : "No model loaded (start one on Runtimes)"}
              </dd>
            </div>
            <div className="flex flex-wrap justify-between gap-x-4 gap-y-1">
              <dt className="text-[#5a606b]">OpenCode Context / Output</dt>
              <dd className="font-mono text-xs text-[#16181d]">
                {contextLimit.toLocaleString()} / {outputLimit.toLocaleString()} tokens
              </dd>
            </div>
          </dl>
        </article>
      </section>

      <section className="rounded-lg border border-[#e2dfd7] bg-white p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-[#16181d]">Coding Agent Configuration</h2>
          <div className="flex flex-wrap gap-1.5">
            {(
              [
                ["opencode", "OpenCode"],
                ["curl", "curl"],
              ] as [ClientGuide, string][]
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                aria-pressed={guide === id}
                onClick={() => setGuide(id)}
                className={`rounded border px-2.5 py-1 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e] ${
                  guide === id
                    ? "border-[#0f766e] bg-[#eef7f5] text-[#0f766e]"
                    : "border-[#d6d2c9] bg-white text-[#424852]"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {guide === "opencode" ? (
          <div className="space-y-4">
            <div className="rounded border border-[#cfe0dc] bg-[#f4f9f7] p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <h3 className="text-xs font-semibold text-[#0f766e]">One-click OpenCode setup</h3>
                    <InfoTip
                      label="One-click OpenCode setup"
                      text="Safely merges provider.chassis into opencode.json with your local API key while keeping other providers and MCP servers intact."
                    />
                  </div>
                  <p className="text-xs text-[#2d4a44]">
                    Merges <span className="font-mono">provider.chassis</span> and your local API
                    key into <span className="font-mono">opencode.json</span> (saves a{" "}
                    <span className="font-mono">.bak</span> backup if the file exists).
                  </p>
                </div>
                <button
                  type="button"
                  disabled={ocBusy}
                  onClick={() => void handleConfigureOpenCode()}
                  className="rounded bg-[#0f766e] px-3.5 py-1.5 text-xs font-medium text-white hover:bg-[#0d625b] disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0f766e]"
                >
                  {ocBusy ? "Configuring..." : "Configure OpenCode"}
                </button>
              </div>
              <div className="flex flex-wrap items-center gap-4 text-xs text-[#2d323b]">
                <label className="inline-flex items-center gap-1.5">
                  <input
                    type="radio"
                    name="opencode-scope"
                    checked={ocScope === "global"}
                    onChange={() => setOcScope("global")}
                    className="accent-[#0f766e]"
                  />
                  Global (<span className="font-mono">~/.config/opencode/opencode.json</span>)
                </label>
                <label className="inline-flex items-center gap-1.5">
                  <input
                    type="radio"
                    name="opencode-scope"
                    checked={ocScope === "project"}
                    onChange={() => setOcScope("project")}
                    className="accent-[#0f766e]"
                  />
                  Project folder
                </label>
                <label className="inline-flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={ocSetDefault}
                    onChange={(e) => setOcSetDefault(e.target.checked)}
                    className="accent-[#0f766e]"
                  />
                  Set <span className="font-mono">chassis/{GATEWAY_MODEL}</span> as default
                </label>
              </div>
              {ocScope === "project" ? (
                <input
                  type="text"
                  aria-label="OpenCode project folder"
                  value={ocProjectDir}
                  onChange={(e) => setOcProjectDir(e.target.value)}
                  placeholder="D:\Projects\my-app"
                  className="w-full max-w-md rounded border border-[#d6d2c9] bg-white px-3 py-1.5 font-mono text-xs text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                />
              ) : null}
            </div>

            <ol className="list-decimal list-inside space-y-1 text-xs text-[#424852]">
              <li>
                Start a model on <span className="font-medium text-[#16181d]">Runtimes</span> so{" "}
                <span className="font-mono text-[#0f766e]">{GATEWAY_MODEL}</span> shows{" "}
                <span className="font-mono text-[#0f766e]">ready</span>.
              </li>
              <li>
                Click <span className="font-medium text-[#16181d]">Configure OpenCode</span> above
                for one-click setup, or click <span className="font-medium text-[#16181d]">Reveal</span>{" "}
                and copy the snippet manually.
              </li>
              <li>
                Run <span className="font-mono text-[#16181d]">opencode</span> (or{" "}
                <span className="font-mono text-[#16181d]">
                  opencode run --model chassis/{GATEWAY_MODEL} --title test &quot;your prompt&quot;
                </span>
                ).
              </li>
            </ol>
          </div>
        ) : (
          <p className="text-xs text-[#424852]">
            Click <span className="font-medium text-[#16181d]">Reveal</span> above to insert your
            local API key, then run the command in bash, CMD, or PowerShell (use{" "}
            <span className="font-mono text-[#16181d]">curl.exe</span> on Windows PowerShell).
          </p>
        )}

        <pre className="rounded border border-[#e2dfd7] bg-[#faf9f6] p-4 overflow-x-auto font-mono text-xs leading-5 text-[#16181d]">
          {snippet}
        </pre>
        <button
          type="button"
          onClick={() => void copyText(snippet, "configuration snippet", "snippet")}
          className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
        >
          {copiedKey === "snippet" ? "Copied!" : "Copy snippet"}
        </button>
      </section>
    </div>
  );
}
