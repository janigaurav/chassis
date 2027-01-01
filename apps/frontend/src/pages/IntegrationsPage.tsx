import { useEffect, useState, type FormEvent } from "react";
import { InfoTip } from "../components/InfoTip";
import {
  activateAlias,
  configureOpenCode,
  createAlias,
  deleteAlias,
  fetchApiKeyInfo,
  rotateApiKey,
  updateAlias,
} from "../services/api";
import type { AliasItem, ApiKeyInfo, ModelItem, RuntimeItem } from "../types/system";

interface IntegrationsPageProps {
  aliases: AliasItem[];
  models: ModelItem[];
  runtimes?: RuntimeItem[];
  defaultContextLength?: number;
  apiKeyInfo: ApiKeyInfo | null;
  onRefresh: () => void;
  onApiKeyUpdated: (next: ApiKeyInfo) => void;
}

type ClientGuide = "opencode" | "curl";

export function IntegrationsPage({
  aliases,
  models,
  runtimes = [],
  defaultContextLength = 8192,
  apiKeyInfo,
  onRefresh,
  onApiKeyUpdated,
}: IntegrationsPageProps) {
  const [aliasName, setAliasName] = useState("chassis-default");
  const [selectedModelId, setSelectedModelId] = useState(models[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [activatingId, setActivatingId] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [revealedKey, setRevealedKey] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [guide, setGuide] = useState<ClientGuide>("opencode");
  const [ocScope, setOcScope] = useState<"global" | "project">("global");
  const [ocProjectDir, setOcProjectDir] = useState("");
  const [ocSetDefault, setOcSetDefault] = useState(true);
  const [ocBusy, setOcBusy] = useState(false);

  useEffect(() => {
    if (models.length === 0) {
      if (selectedModelId) {
        setSelectedModelId("");
      }
      return;
    }
    if (!models.some((m) => m.id === selectedModelId)) {
      setSelectedModelId(models[0].id);
    }
  }, [models, selectedModelId]);

  const gatewayUrl = apiKeyInfo?.gateway_url ?? "http://127.0.0.1:4000/v1";
  const displayKey = revealedKey ?? "<YOUR_LOCAL_API_KEY>";
  const primaryAliasItem =
    aliases.find((item) => item.enabled && item.ready) ??
    aliases.find((item) => item.enabled) ??
    aliases[0] ??
    null;
  const primaryAlias = primaryAliasItem?.alias ?? "chassis-default";
  const primaryModel = primaryAliasItem
    ? models.find((m) => m.id === primaryAliasItem.model_id) ?? null
    : null;
  const primaryActiveCtx = (() => {
    if (!primaryAliasItem) {
      return null;
    }
    for (const rt of runtimes) {
      const active = rt.active_instance;
      if (
        active &&
        (active.id === primaryAliasItem.runtime_instance_id ||
          active.model_id === primaryAliasItem.model_id)
      ) {
        const raw = active.config?.ctx_size;
        if (typeof raw === "number" && Number.isFinite(raw) && raw >= 256) {
          return raw;
        }
      }
    }
    return null;
  })();
  const contextLimit =
    primaryActiveCtx ??
    primaryModel?.profile?.ctx_size ??
    primaryModel?.context_length ??
    defaultContextLength;
  const outputLimit = Math.min(4096, Math.max(1024, Math.floor(contextLimit / 4)));

  async function handleCreateAlias(event: FormEvent) {
    event.preventDefault();
    const targetModel = selectedModelId || models[0]?.id || "";
    if (!aliasName.trim() || !targetModel) {
      setError("Enter an alias name and select a registered model.");
      return;
    }
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      await createAlias({ alias: aliasName.trim(), model_id: targetModel });
      setNotice(`Alias '${aliasName.trim()}' created.`);
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create alias.");
    } finally {
      setBusy(false);
    }
  }

  async function handleActivate(aliasId: string) {
    setError(null);
    setNotice(null);
    setBusy(true);
    setActivatingId(aliasId);
    try {
      const res = await activateAlias(aliasId);
      setNotice(`Alias '${res.alias.alias}' is ready on ${res.alias.endpoint ?? "backend"}.`);
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to activate alias.");
    } finally {
      setBusy(false);
      setActivatingId(null);
    }
  }

  async function handleDelete(aliasId: string) {
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      await deleteAlias(aliasId);
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete alias.");
    } finally {
      setBusy(false);
    }
  }

  const readyInstances = runtimes
    .map((rt) => rt.active_instance)
    .filter((inst): inst is NonNullable<typeof inst> => Boolean(inst && inst.status === "ready"));
  const primaryReadyInstance = readyInstances[0] ?? null;

  async function handleModelChange(aliasId: string, modelId: string) {
    setError(null);
    setNotice(null);
    try {
      await updateAlias(aliasId, { model_id: modelId });
      const chosen = models.find((m) => m.id === modelId);
      setNotice(`Updated alias target to '${chosen?.name ?? modelId}'. Click Activate if needed.`);
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to change alias model.");
    }
  }

  async function handleUseActiveModel(aliasId: string, aliasLabel: string) {
    if (!primaryReadyInstance) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await updateAlias(aliasId, {
        model_id: primaryReadyInstance.model_id,
        runtime_instance_id: primaryReadyInstance.id,
      });
      setNotice(
        `Alias '${aliasLabel}' now points to running model '${primaryReadyInstance.model_name ?? primaryReadyInstance.model_id}'.`,
      );
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to bind alias to active model.");
    }
  }

  async function handleFallbackChange(aliasId: string, fallbackAlias: string) {
    setError(null);
    setNotice(null);
    try {
      await updateAlias(aliasId, { fallback_alias: fallbackAlias || null });
      setNotice(
        fallbackAlias
          ? `Updated pre-stream fallback to '${fallbackAlias}'.`
          : "Cleared fallback alias.",
      );
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update fallback alias.");
    }
  }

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
        alias: primaryAlias,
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
                  [primaryAlias]: {
                    name: primaryAlias,
                    limit: {
                      context: contextLimit,
                      output: outputLimit,
                    },
                  },
                },
              },
            },
            model: `chassis/${primaryAlias}`,
          },
          null,
          2,
        );
      case "curl":
        return `curl -sS ${gatewayUrl}/chat/completions -H "Content-Type: application/json" -H "Authorization: Bearer ${displayKey}" -d '{"model":"${primaryAlias}","messages":[{"role":"user","content":"Write a Python add(a, b) function."}],"stream":true}'`;
    }
  }

  const snippet = renderGuideSnippet();

  return (
    <div className="space-y-6">
      <header className="border-b border-[#e2dfd7] pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-[#16181d]">
          API & Integrations
        </h1>
        <p className="mt-1 text-sm text-[#5a606b]">
          Connect coding agents to one stable local endpoint and switch underlying models via
          aliases.
        </p>
      </header>

      {error ? (
        <div role="alert" className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-4 py-3 text-sm text-[#8a2318]">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div role="status" className="rounded border border-[#b9dfd6] bg-[#eef7f5] px-4 py-2.5 text-sm text-[#0f766e]">
          {notice}
        </div>
      ) : null}

      <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <article className="rounded-lg border border-[#e2dfd7] bg-white p-5 space-y-4">
          <h2 className="text-sm font-semibold text-[#16181d]">Gateway Endpoint & Local Key</h2>

          <div className="space-y-1">
            <p className="text-xs text-[#5a606b]">OpenAI-Compatible Base URL</p>
            <div className="flex items-center gap-2">
              <code className="flex-1 rounded border border-[#e2dfd7] bg-[#f7f6f2] px-3 py-2 font-mono text-xs text-[#16181d]">
                {gatewayUrl}
              </code>
              <button
                type="button"
                onClick={() => void copyText(gatewayUrl, "Base URL", "url")}
                className="rounded border border-[#d6d2c9] bg-white px-3 py-2 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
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
              <code className="flex-1 min-w-[180px] rounded border border-[#e2dfd7] bg-[#f7f6f2] px-3 py-2 font-mono text-xs text-[#16181d] break-all">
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

        <form
          onSubmit={handleCreateAlias}
          className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4"
        >
          <div className="flex items-center gap-1.5">
            <h2 className="text-sm font-semibold text-[#16181d]">Create Model Alias</h2>
            <InfoTip
              label="Model Aliases"
              text="Stable model names (like chassis-default) used in OpenCode. Swap or fall back between local and cloud models here without editing agent config."
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="alias-name" className="block text-xs font-medium text-[#2d323b]">
                Alias Name
              </label>
              <input
                id="alias-name"
                type="text"
                value={aliasName}
                onChange={(e) => setAliasName(e.target.value)}
                placeholder="chassis-default"
                className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
              />
            </div>
            <div>
              <label htmlFor="alias-model" className="block text-xs font-medium text-[#2d323b]">
                Target Model
              </label>
              <select
                id="alias-model"
                value={selectedModelId || models[0]?.id || ""}
                onChange={(e) => setSelectedModelId(e.target.value)}
                className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 text-sm text-[#16181d]"
              >
                {models.length === 0 ? (
                  <option value="">Import a model first</option>
                ) : null}
                {models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <button
            type="submit"
            disabled={busy || models.length === 0}
            className="rounded bg-[#0f766e] px-4 py-2 text-sm font-medium text-white hover:bg-[#0d625b] disabled:opacity-50"
          >
            Add alias
          </button>
        </form>
      </section>

      <section className="rounded border border-[#e2dfd7] bg-white overflow-hidden">
        <div className="px-5 py-3 border-b border-[#e2dfd7] flex items-center gap-1.5">
          <h2 className="text-sm font-semibold text-[#16181d]">
            Model Aliases ({aliases.length})
          </h2>
          <InfoTip
            label="Alias Routing & Fallback"
            text="Gateway requests for an alias route to its active model, auto-start eligible local models on demand, or fall back once before streaming if configured."
          />
        </div>
        {aliases.length === 0 ? (
          <p className="p-5 text-sm text-[#5a606b]">
            No aliases configured yet. Create an alias such as chassis-default above so your coding
            agent stays decoupled from specific model filenames.
          </p>
        ) : (
          <div className="divide-y divide-[#efede7]">
            {aliases.map((item) => (
              <div
                key={item.id}
                className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-sm font-semibold text-[#16181d]">
                      {item.alias}
                    </span>
                    <span className="text-xs text-[#5a606b]">-&gt;</span>
                    <select
                      aria-label={`Target model for ${item.alias}`}
                      value={item.model_id}
                      onChange={(e) => void handleModelChange(item.id, e.target.value)}
                      className="rounded border border-[#d6d2c9] bg-white px-2 py-1 text-xs text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                    >
                      {!models.some((m) => m.id === item.model_id) ? (
                        <option value={item.model_id}>{item.model_name ?? item.model_id}</option>
                      ) : null}
                      {models.map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.name}
                        </option>
                      ))}
                    </select>
                    <span
                      className={`rounded border px-2 py-0.5 font-mono text-xs ${
                        item.ready
                          ? "border-[#b9dfd6] bg-[#eef7f5] text-[#0f766e]"
                          : "border-[#d6d2c9] bg-[#f7f6f2] text-[#5a606b]"
                      }`}
                    >
                      {item.ready ? "ready" : item.runtime_status}
                    </span>
                    {item.fallback_alias ? (
                      <span className="font-mono text-xs text-[#5a606b]">
                        · fallback: {item.fallback_alias}
                      </span>
                    ) : null}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {!item.ready &&
                  primaryReadyInstance &&
                  primaryReadyInstance.model_id !== item.model_id ? (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleUseActiveModel(item.id, item.alias)}
                      className="rounded border border-[#d6d2c9] bg-[#f7f6f2] px-2.5 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#efede7] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                    >
                      Use active ({primaryReadyInstance.model_name ?? "running"})
                    </button>
                  ) : null}
                  {aliases.length > 1 ? (
                    <select
                      aria-label={`Fallback alias for ${item.alias}`}
                      value={item.fallback_alias ?? ""}
                      onChange={(e) => void handleFallbackChange(item.id, e.target.value)}
                      className="w-44 truncate rounded border border-[#d6d2c9] bg-white px-2 py-1.5 font-mono text-xs text-[#424852] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                    >
                      <option value="">No fallback</option>
                      {aliases
                        .filter((candidate) => candidate.id !== item.id)
                        .map((candidate) => (
                          <option key={candidate.id} value={candidate.alias}>
                            Fallback: {candidate.alias}
                          </option>
                        ))}
                    </select>
                  ) : null}
                  <button
                    type="button"
                    disabled={busy || item.ready}
                    onClick={() => void handleActivate(item.id)}
                    className={`rounded border px-3 py-1.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e] ${
                      item.ready
                        ? "border-[#b9dfd6] bg-[#eef7f5] text-[#0f766e] opacity-80"
                        : "border-[#0f766e] bg-[#eef7f5] text-[#0f766e] hover:bg-[#dfeeea] disabled:opacity-50"
                    }`}
                  >
                    {activatingId === item.id
                      ? "Activating..."
                      : item.ready
                        ? "Active"
                        : "Activate"}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    aria-label={`Delete alias ${item.alias}`}
                    onClick={() => void handleDelete(item.id)}
                    className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#5a606b] hover:bg-[#f2f0ea] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                  >
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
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
                <div>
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
                  disabled={ocBusy || aliases.length === 0}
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
                  Set <span className="font-mono">chassis/{primaryAlias}</span> as default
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
                Make sure your target alias above shows{" "}
                <span className="font-mono text-[#0f766e]">ready</span> (click{" "}
                <span className="font-medium text-[#16181d]">Activate</span> if needed).
              </li>
              <li>
                Click <span className="font-medium text-[#16181d]">Configure OpenCode</span> above
                for one-click setup, or click <span className="font-medium text-[#16181d]">Reveal</span>{" "}
                and copy the snippet manually.
              </li>
              <li>
                Run <span className="font-mono text-[#16181d]">opencode</span> (or{" "}
                <span className="font-mono text-[#16181d]">
                  opencode run --model chassis/{primaryAlias} --title test &quot;your prompt&quot;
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
