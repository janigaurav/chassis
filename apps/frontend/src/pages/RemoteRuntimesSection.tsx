import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  checkRuntimeHealth,
  deleteRuntime,
  registerRemoteRuntime,
  restartRuntime,
  startRuntime,
  stopRuntime,
  testRuntimeCompletion,
  type RegisterRemoteRuntimePayload,
} from "../services/api";
import type { ModelItem, RuntimeItem } from "../types/system";
import type { GeneratedColabNotebook } from "./ColabNotebookSection";

interface RemoteRuntimesSectionProps {
  runtimes: RuntimeItem[];
  models: ModelItem[];
  onRefresh: () => Promise<void>;
  colabPrefill?: GeneratedColabNotebook | null;
}

function isInsecureRemoteEndpoint(raw: string | null | undefined): boolean {
  const cleaned = (raw ?? "").trim();
  if (!/^http:\/\//i.test(cleaned)) {
    return false;
  }
  try {
    const host = new URL(cleaned).hostname.toLowerCase().replace(/^\[|\]$/g, "");
    if (host === "localhost" || host === "::1" || /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(host)) {
      return false;
    }
    return true;
  } catch {
    return false;
  }
}

function statusBadgeClass(status: string): string {
  if (status === "ready") {
    return "border-[#b9dfd6] bg-[#eef7f5] text-[#0f766e]";
  }
  if (status === "failed") {
    return "border-[#e7c6c2] bg-[#fdf2f0] text-[#8a2318]";
  }
  if (status === "unhealthy") {
    return "border-[#ead9b5] bg-[#fdf7e8] text-[#8a5a12]";
  }
  return "border-[#d6d2c9] bg-[#f7f6f2] text-[#5a606b]";
}

function formatRecordedTime(value: string | null): string | null {
  if (!value) {
    return null;
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export function RemoteRuntimesSection({
  runtimes,
  models,
  onRefresh,
  colabPrefill = null,
}: RemoteRuntimesSectionProps) {
  const remoteRuntimes = runtimes.filter((rt) => rt.type === "remote_openai");

  const [name, setName] = useState("");
  const [endpoint, setEndpoint] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [presetHint, setPresetHint] = useState<string | null>(null);
  const [editingRuntimeId, setEditingRuntimeId] = useState<string | null>(null);
  const [removeStoredKey, setRemoveStoredKey] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [selectedModels, setSelectedModels] = useState<Record<string, string>>({});
  const [remoteModelNames, setRemoteModelNames] = useState<Record<string, string>>({});
  const [probePrompt, setProbePrompt] = useState("Reply with OK.");
  const [probeReplies, setProbeReplies] = useState<Record<string, string>>({});
  const busy = busyKey !== null;
  const isEditing = editingRuntimeId !== null;
  const insecureEndpoint = isInsecureRemoteEndpoint(endpoint);
  const lastAppliedPrefillRef = useRef<GeneratedColabNotebook | null>(null);

  useEffect(() => {
    if (!colabPrefill || isEditing || lastAppliedPrefillRef.current === colabPrefill) {
      return;
    }
    lastAppliedPrefillRef.current = colabPrefill;
    setApiKey(colabPrefill.apiKey);
    setRemoveStoredKey(false);
  }, [colabPrefill, isEditing]);

  function resetForm() {
    setName("");
    setEndpoint("");
    setApiKey("");
    setPresetHint(null);
    setEditingRuntimeId(null);
    setRemoveStoredKey(false);
  }

  function applyQuickPreset(preset: "custom" | "tunnel" | "huggingface") {
    setError(null);
    setNotice(null);
    setEditingRuntimeId(null);
    setRemoveStoredKey(false);
    if (preset === "huggingface") {
      setName("Hugging Face Router");
      setEndpoint("https://router.huggingface.co/v1");
      setApiKey("");
      setPresetHint(
        "Requires a fine-grained HF token with Inference Providers permission. Note: free HF " +
          "accounts get $0/month in router credits (HTTP 402) unless you add prepaid credits, " +
          "subscribe to HF PRO, or attach your own provider key (BYOK, e.g. Groq or DeepInfra). " +
          "Set Remote model ID to a router model such as Qwen/Qwen2.5-Coder-7B-Instruct.",
      );
      return;
    }
    if (preset === "custom") {
      setName("Cloud API");
      setEndpoint("");
      setApiKey("");
      setPresetHint(
        "Connect any paid or free OpenAI-compatible endpoint (such as a cloud GPU vLLM/SGLang " +
          "server or hosted inference API). Enter the base URL and your provider API key.",
      );
      return;
    }
    setName("Colab GPU");
    setEndpoint("");
    setPresetHint(null);
  }

  function handleEdit(rt: RuntimeItem) {
    setEditingRuntimeId(rt.id);
    setName(rt.name);
    setEndpoint(rt.endpoint ?? "");
    setApiKey("");
    setPresetHint(null);
    setRemoveStoredKey(false);
    setError(null);
    setNotice(null);
  }

  async function withBusy(key: string, action: () => Promise<void>) {
    setError(null);
    setNotice(null);
    setBusyKey(key);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Remote runtime request failed.");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleRegister(event: FormEvent) {
    event.preventDefault();
    const trimmedName = name.trim();
    const trimmedEndpoint = endpoint.trim();
    if (!trimmedName || !trimmedEndpoint) {
      setError("Runtime name and endpoint URL are required.");
      return;
    }
    await withBusy("register", async () => {
      const trimmedKey = apiKey.trim();
      const payload: RegisterRemoteRuntimePayload = {
        name: trimmedName,
        endpoint: trimmedEndpoint,
        ...(removeStoredKey ? { api_key: "" } : trimmedKey ? { api_key: trimmedKey } : {}),
      };
      await registerRemoteRuntime(payload);
      let message = `Remote runtime '${trimmedName}' saved.`;
      if (isEditing) {
        if (removeStoredKey) {
          message = `Updated remote runtime '${trimmedName}' and removed its stored API key.`;
        } else if (trimmedKey) {
          message = `Updated remote runtime '${trimmedName}' with a new API key.`;
        } else {
          message = `Updated remote runtime '${trimmedName}'.`;
        }
        resetForm();
      } else {
        setApiKey("");
      }
      setNotice(message);
      await onRefresh();
    });
  }

  async function handleStart(rt: RuntimeItem, event: FormEvent) {
    event.preventDefault();
    const modelId = selectedModels[rt.id] ?? (models[0]?.id ?? "");
    const model = modelId ? models.find((item) => item.id === modelId) : undefined;
    const remoteName = (
      remoteModelNames[rt.id] ??
      colabPrefill?.modelName ??
      model?.name ??
      ""
    ).trim();
    if (!modelId && !remoteName) {
      setError("Select a registered model or enter a Remote model ID.");
      return;
    }
    await withBusy(`start-${rt.id}`, async () => {
      await startRuntime(rt.id, {
        ...(modelId ? { model_id: modelId } : {}),
        remote_model_name: remoteName || undefined,
      });
      setProbeReplies((prev) => {
        const next = { ...prev };
        delete next[rt.id];
        return next;
      });
      setNotice(`Connected to '${rt.name}'.`);
      await onRefresh();
    });
  }

  async function handleHealth(rt: RuntimeItem, instanceId: string) {
    await withBusy(`health-${rt.id}`, async () => {
      const res = await checkRuntimeHealth(rt.id, instanceId);
      setNotice(`Health check for '${rt.name}': ${res.state}${res.detail ? ` — ${res.detail}` : ""}`);
      await onRefresh();
    });
  }

  async function handleRestart(rt: RuntimeItem, instanceId: string) {
    await withBusy(`restart-${rt.id}`, async () => {
      await restartRuntime(rt.id, instanceId);
      setProbeReplies((prev) => {
        const next = { ...prev };
        delete next[rt.id];
        return next;
      });
      setNotice(`Reconnected '${rt.name}'.`);
      await onRefresh();
    });
  }

  async function handleStop(rt: RuntimeItem, instanceId: string) {
    await withBusy(`stop-${rt.id}`, async () => {
      await stopRuntime(rt.id, instanceId);
      setProbeReplies((prev) => {
        const next = { ...prev };
        delete next[rt.id];
        return next;
      });
      setNotice(`Disconnected '${rt.name}' (cloud worker was not terminated).`);
      await onRefresh();
    });
  }

  async function handleDelete(rt: RuntimeItem) {
    await withBusy(`delete-${rt.id}`, async () => {
      await deleteRuntime(rt.id);
      if (editingRuntimeId === rt.id) {
        resetForm();
      }
      setNotice(`Removed remote runtime '${rt.name}'.`);
      await onRefresh();
    });
  }

  async function handleProbe(rt: RuntimeItem, event: FormEvent) {
    event.preventDefault();
    if (!probePrompt.trim()) {
      return;
    }
    await withBusy(`probe-${rt.id}`, async () => {
      const res = await testRuntimeCompletion(rt.id, probePrompt.trim(), 64);
      setProbeReplies((prev) => ({ ...prev, [rt.id]: res.content || "(empty response)" }));
    });
  }

  return (
    <section className="space-y-4">
      <div>
        <h2 className="text-sm font-semibold text-[#16181d]">Remote OpenAI Endpoints</h2>
        <p className="mt-1 text-sm text-[#5a606b]">
          Connect any OpenAI-compatible HTTP(S) endpoint, such as a paid or free cloud GPU server,
          hosted inference API, Hugging Face Router, or Colab/Kaggle tunnel. Chassis forwards
          requests to that endpoint with server-side Bearer key injection.
        </p>
      </div>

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

      <form
        onSubmit={handleRegister}
        className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-[#16181d]">
            {isEditing ? "Edit Remote Runtime" : "Register Remote Runtime"}
          </h3>
          {!isEditing ? (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-[#5a606b]">Preset:</span>
              <button
                type="button"
                onClick={() => applyQuickPreset("custom")}
                className="rounded border border-[#d6d2c9] bg-[#f7f6f2] px-2.5 py-1 text-xs font-medium text-[#16181d] hover:bg-[#efede7]"
              >
                Cloud / Custom API
              </button>
              <button
                type="button"
                onClick={() => applyQuickPreset("tunnel")}
                className="rounded border border-[#d6d2c9] bg-[#f7f6f2] px-2.5 py-1 text-xs font-medium text-[#16181d] hover:bg-[#efede7]"
              >
                Colab / Kaggle Tunnel
              </button>
              <button
                type="button"
                onClick={() => applyQuickPreset("huggingface")}
                className="rounded border border-[#d6d2c9] bg-[#f7f6f2] px-2.5 py-1 text-xs font-medium text-[#16181d] hover:bg-[#efede7]"
              >
                Hugging Face Router
              </button>
            </div>
          ) : null}
        </div>
        {presetHint ? (
          <p className="rounded border border-[#cfe0dc] bg-[#f4f9f7] px-3 py-2 text-xs text-[#2d4a44]">
            {presetHint}
          </p>
        ) : null}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label htmlFor="remote-name" className="block text-sm font-medium text-[#2d323b]">
              Runtime Name
            </label>
            <input
              id="remote-name"
              type="text"
              placeholder="e.g. RunPod vLLM, OpenRouter, or Colab GPU"
              value={name}
              disabled={isEditing}
              onChange={(e) => setName(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 text-sm text-[#16181d] disabled:bg-[#f7f6f2] disabled:opacity-60"
            />
          </div>
          <div>
            <label htmlFor="remote-endpoint" className="block text-sm font-medium text-[#2d323b]">
              Endpoint URL
            </label>
            <input
              id="remote-endpoint"
              type="url"
              placeholder="https://your-tunnel.example.com/v1"
              value={endpoint}
              onChange={(e) => setEndpoint(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
            />
          </div>
          <div>
            <label htmlFor="remote-api-key" className="block text-sm font-medium text-[#2d323b]">
              API Key (optional)
            </label>
            <input
              id="remote-api-key"
              type="password"
              autoComplete="off"
              value={apiKey}
              disabled={removeStoredKey}
              placeholder={isEditing ? "Leave blank to keep stored key" : ""}
              onChange={(e) => setApiKey(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d] disabled:bg-[#f7f6f2] disabled:opacity-60"
            />
          </div>
        </div>
        {insecureEndpoint ? (
          <p
            role="note"
            className="rounded border border-[#ead9b5] bg-[#fdf7e8] px-3 py-2 text-xs text-[#8a5a12]"
          >
            Warning: this endpoint uses unencrypted HTTP. Prompts and API keys will be sent in
            plaintext. Use HTTPS unless this is a local endpoint.
          </p>
        ) : null}
        <p className="text-xs text-[#5a606b]">
          {isEditing
            ? "Changing the endpoint or API key disconnects any active instance on this runtime. Leave the API key blank to keep the stored key, or enter a new key to replace it."
            : "Saving an existing name updates its endpoint. Leave the API key blank when updating to keep the stored key."}
        </p>
        {colabPrefill && apiKey === colabPrefill.apiKey ? (
          <p className="text-xs text-[#0f766e]">
            Generated Colab API key prefilled. Keep it in sync with the key printed by your
            notebook.
          </p>
        ) : null}
        {isEditing ? (
          <label className="flex items-center gap-2 text-xs text-[#424852]">
            <input
              type="checkbox"
              checked={removeStoredKey}
              onChange={(e) => {
                setRemoveStoredKey(e.target.checked);
                if (e.target.checked) {
                  setApiKey("");
                }
              }}
              className="h-4 w-4 rounded border-[#d6d2c9]"
            />
            Remove stored API key
          </label>
        ) : null}
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="submit"
            disabled={busy}
            className="rounded bg-[#0f766e] px-4 py-2 text-sm font-medium text-white hover:bg-[#0d625b] disabled:opacity-60"
          >
            {busyKey === "register"
              ? "Saving..."
              : isEditing
                ? "Save changes"
                : "Save remote runtime"}
          </button>
          {isEditing ? (
            <button
              type="button"
              disabled={busy}
              onClick={resetForm}
              className="rounded border border-[#d6d2c9] bg-white px-4 py-2 text-sm font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60"
            >
              Cancel edit
            </button>
          ) : null}
        </div>
      </form>

      {remoteRuntimes.length === 0 ? (
        <p className="text-sm text-[#5a606b]">
          No remote runtimes registered yet. Enter any OpenAI-compatible provider or cloud GPU
          endpoint URL above to connect.
        </p>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {remoteRuntimes.map((rt) => {
            const active = rt.active_instance;
            const selectedModelId = selectedModels[rt.id] ?? models[0]?.id ?? "";
            const selectedModel = models.find((item) => item.id === selectedModelId);
            const remoteModelName =
              remoteModelNames[rt.id] ??
              colabPrefill?.modelName ??
              selectedModel?.name ??
              "";
            const probeReply = probeReplies[rt.id];
            const recentInstances = rt.recent_instances
              .filter((inst) => inst.id !== active?.id)
              .slice(0, 4);
            const insecureRuntimeEndpoint = isInsecureRemoteEndpoint(rt.endpoint);
            return (
              <article
                key={rt.id}
                className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4"
              >
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-[#16181d]">{rt.name}</h3>
                  <span className="rounded border border-[#d6d2c9] bg-[#f7f6f2] px-2 py-0.5 font-mono text-xs text-[#16181d]">
                    remote_openai
                  </span>
                </div>

                <dl className="space-y-2 text-sm">
                  <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-b border-[#f0ede6] pb-1.5">
                    <dt className="text-[#5a606b]">Endpoint</dt>
                    <dd className="min-w-0 font-mono text-xs text-right text-[#16181d] break-all">
                      {rt.endpoint ?? "N/A"}
                    </dd>
                  </div>
                  <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-b border-[#f0ede6] pb-1.5">
                    <dt className="text-[#5a606b]">Status</dt>
                    <dd className="min-w-0 font-mono text-xs text-right text-[#16181d]">
                      {active ? active.status : rt.available ? "configured" : "not configured"}
                    </dd>
                  </div>
                  {active ? (
                    <>
                      <div className="flex flex-wrap justify-between gap-x-4 gap-y-1">
                        <dt className="text-[#5a606b]">Model</dt>
                        <dd className="min-w-0 font-mono text-xs text-right text-[#16181d] break-all">
                          {active.model_name ?? active.model_id}
                        </dd>
                      </div>
                      <div className="flex flex-wrap justify-between gap-x-4 gap-y-1">
                        <dt className="text-[#5a606b]">Remote model ID</dt>
                        <dd className="min-w-0 font-mono text-xs text-right text-[#16181d] break-all">
                          {String(active.config.remote_model_name ?? active.model_name ?? "")}
                        </dd>
                      </div>
                    </>
                  ) : null}
                </dl>

                {insecureRuntimeEndpoint ? (
                  <p
                    role="note"
                    className="rounded border border-[#ead9b5] bg-[#fdf7e8] px-3 py-2 text-xs text-[#8a5a12]"
                  >
                    Unencrypted HTTP endpoint: prompts and API keys travel without TLS.
                  </p>
                ) : null}

                {active?.last_error ? (
                  <p className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-3 py-2 text-xs text-[#8a2318]">
                    {active.last_error}
                  </p>
                ) : null}

                {active ? (
                  <div className="space-y-3">
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleHealth(rt, active.id)}
                        className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60"
                      >
                        {busyKey === `health-${rt.id}` ? "Checking..." : "Check health"}
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleRestart(rt, active.id)}
                        className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60"
                      >
                        {busyKey === `restart-${rt.id}` ? "Reconnecting..." : "Restart"}
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => handleEdit(rt)}
                        aria-label={`Edit ${rt.name}`}
                        className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60"
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleStop(rt, active.id)}
                        className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-3 py-1.5 text-xs font-medium text-[#9f2d20] hover:bg-[#fae4e0] disabled:opacity-60"
                      >
                        {busyKey === `stop-${rt.id}` ? "Disconnecting..." : "Stop"}
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleDelete(rt)}
                        className="rounded border border-[#e7c6c2] bg-white px-3 py-1.5 text-xs font-medium text-[#9f2d20] hover:bg-[#fae4e0] disabled:opacity-60"
                      >
                        Delete
                      </button>
                    </div>

                    {active.status === "ready" ? (
                      <form onSubmit={(e) => void handleProbe(rt, e)} className="border-t border-[#f0ede6] pt-3 space-y-2">
                        <label
                          htmlFor={`remote-probe-${rt.id}`}
                          className="block text-xs font-medium text-[#424852]"
                        >
                          Quick Completion Check
                        </label>
                        <div className="flex flex-col sm:flex-row gap-2">
                          <input
                            id={`remote-probe-${rt.id}`}
                            type="text"
                            value={probePrompt}
                            onChange={(e) => setProbePrompt(e.target.value)}
                            className="min-w-0 flex-1 rounded border border-[#d6d2c9] px-2.5 py-2 sm:py-1.5 text-xs text-[#16181d]"
                          />
                          <button
                            type="submit"
                            disabled={busy}
                            className="rounded bg-[#0f766e] px-3 py-2 sm:py-1.5 text-xs font-medium text-white hover:bg-[#0d625b] disabled:opacity-60 shrink-0"
                          >
                            {busyKey === `probe-${rt.id}` ? "Running..." : "Send"}
                          </button>
                        </div>
                        {probeReply ? (
                          <pre className="rounded border border-[#e2dfd7] bg-[#f7f6f2] p-2.5 text-xs whitespace-pre-wrap text-[#16181d]">
                            {probeReply}
                          </pre>
                        ) : null}
                      </form>
                    ) : null}
                  </div>
                ) : (
                  <div className="space-y-3">
                    <form onSubmit={(e) => void handleStart(rt, e)} className="space-y-3 border-t border-[#f0ede6] pt-3">
                      <div>
                        <label
                          htmlFor={`remote-model-${rt.id}`}
                          className="block text-xs font-medium text-[#424852]"
                        >
                          Model (optional if Remote model ID is set)
                        </label>
                        <select
                          id={`remote-model-${rt.id}`}
                          value={selectedModelId}
                          onChange={(e) =>
                            setSelectedModels((prev) => ({ ...prev, [rt.id]: e.target.value }))
                          }
                          className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 text-sm text-[#16181d]"
                        >
                          <option value="">Register from Remote model ID</option>
                          {models.map((m) => (
                            <option key={m.id} value={m.id}>
                              {m.name}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label
                          htmlFor={`remote-model-name-${rt.id}`}
                          className="block text-xs font-medium text-[#424852]"
                        >
                          Remote model ID
                        </label>
                        <input
                          id={`remote-model-name-${rt.id}`}
                          type="text"
                          placeholder="e.g. Qwen/Qwen2.5-Coder-7B-Instruct"
                          value={remoteModelName}
                          onChange={(e) =>
                            setRemoteModelNames((prev) => ({ ...prev, [rt.id]: e.target.value }))
                          }
                          className="mt-1 w-full rounded border border-[#d6d2c9] px-3 py-2 font-mono text-sm text-[#16181d]"
                        />
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="submit"
                          disabled={busy || (!selectedModelId && !remoteModelName.trim())}
                          className="rounded bg-[#0f766e] px-4 py-2 text-sm font-medium text-white hover:bg-[#0d625b] disabled:opacity-60"
                        >
                          {busyKey === `start-${rt.id}` ? "Connecting..." : "Connect model"}
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleEdit(rt)}
                          aria-label={`Edit ${rt.name}`}
                          className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60"
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleDelete(rt)}
                          className="rounded border border-[#e7c6c2] bg-white px-3 py-1.5 text-xs font-medium text-[#9f2d20] hover:bg-[#fae4e0] disabled:opacity-60"
                        >
                          Delete
                        </button>
                      </div>
                    </form>
                  </div>
                )}

                {recentInstances.length > 0 ? (
                  <div className="space-y-2 border-t border-[#f0ede6] pt-3">
                    <h4 className="text-xs font-semibold text-[#424852]">Recent activity</h4>
                    <ul className="space-y-2">
                      {recentInstances.map((inst) => {
                        const recordedTime = formatRecordedTime(inst.started_at);
                        return (
                          <li
                            key={inst.id}
                            className="rounded border border-[#f0ede6] bg-[#faf9f6] px-3 py-2 text-xs"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span
                                className={`rounded border px-1.5 py-0.5 font-mono ${statusBadgeClass(
                                  inst.status,
                                )}`}
                              >
                                {inst.status}
                              </span>
                              <span className="min-w-0 font-mono text-[#16181d] break-all">
                                {inst.model_name ?? inst.model_id}
                              </span>
                              {recordedTime ? (
                                <span className="text-[#666d78]">{recordedTime}</span>
                              ) : null}
                            </div>
                            {inst.last_error ? (
                              <p className="mt-1.5 text-[#8a2318]">{inst.last_error}</p>
                            ) : null}
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                ) : null}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
