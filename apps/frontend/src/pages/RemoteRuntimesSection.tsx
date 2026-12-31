import { useState, type FormEvent } from "react";
import {
  checkRuntimeHealth,
  deleteRuntime,
  registerRemoteRuntime,
  restartRuntime,
  startRuntime,
  stopRuntime,
  testRuntimeCompletion,
} from "../services/api";
import type { ModelItem, RuntimeItem } from "../types/system";

interface RemoteRuntimesSectionProps {
  runtimes: RuntimeItem[];
  models: ModelItem[];
  onRefresh: () => Promise<void>;
}

export function RemoteRuntimesSection({
  runtimes,
  models,
  onRefresh,
}: RemoteRuntimesSectionProps) {
  const remoteRuntimes = runtimes.filter((rt) => rt.type === "remote_openai");

  const [name, setName] = useState("Colab GPU");
  const [endpoint, setEndpoint] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [selectedModels, setSelectedModels] = useState<Record<string, string>>({});
  const [remoteModelNames, setRemoteModelNames] = useState<Record<string, string>>({});
  const [probePrompt, setProbePrompt] = useState("Reply with OK.");
  const [probeReplies, setProbeReplies] = useState<Record<string, string>>({});
  const busy = busyKey !== null;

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
    if (!name.trim() || !endpoint.trim()) {
      setError("Runtime name and endpoint URL are required.");
      return;
    }
    await withBusy("register", async () => {
      const trimmedKey = apiKey.trim();
      await registerRemoteRuntime({
        name: name.trim(),
        endpoint: endpoint.trim(),
        ...(trimmedKey ? { api_key: trimmedKey } : {}),
      });
      setApiKey("");
      setNotice(`Remote runtime '${name.trim()}' saved.`);
      await onRefresh();
    });
  }

  async function handleStart(rt: RuntimeItem, event: FormEvent) {
    event.preventDefault();
    const modelId = selectedModels[rt.id] ?? models[0]?.id ?? "";
    if (!modelId) {
      setError("Import or register a model before connecting a remote instance.");
      return;
    }
    const model = models.find((item) => item.id === modelId);
    const remoteName = (remoteModelNames[rt.id] ?? model?.name ?? "").trim();
    await withBusy(`start-${rt.id}`, async () => {
      await startRuntime(rt.id, {
        model_id: modelId,
        remote_model_name: remoteName || undefined,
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
      setNotice(`Reconnected '${rt.name}'.`);
      await onRefresh();
    });
  }

  async function handleStop(rt: RuntimeItem, instanceId: string) {
    await withBusy(`stop-${rt.id}`, async () => {
      await stopRuntime(rt.id, instanceId);
      setNotice(`Disconnected '${rt.name}' (cloud worker was not terminated).`);
      await onRefresh();
    });
  }

  async function handleDelete(rt: RuntimeItem) {
    await withBusy(`delete-${rt.id}`, async () => {
      await deleteRuntime(rt.id);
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
          Connect any OpenAI-compatible server, such as llama-server on Colab or Kaggle GPUs or a
          Hugging Face Inference Endpoint. Chassis sends your prompts to that endpoint; the cloud
          provider can see them.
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
        <h3 className="text-sm font-semibold text-[#16181d]">Register Remote Runtime</h3>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label htmlFor="remote-name" className="block text-sm font-medium text-[#2d323b]">
              Runtime Name
            </label>
            <input
              id="remote-name"
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 text-sm text-[#16181d]"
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
              onChange={(e) => setApiKey(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
            />
          </div>
        </div>
        <p className="text-xs text-[#5a606b]">
          Saving an existing name updates its endpoint. Leave the API key blank when updating to
          keep the stored key.
        </p>
        <button
          type="submit"
          disabled={busy}
          className="rounded bg-[#0f766e] px-4 py-2 text-sm font-medium text-white hover:bg-[#0d625b] disabled:opacity-60"
        >
          {busyKey === "register" ? "Saving..." : "Save remote runtime"}
        </button>
      </form>

      {remoteRuntimes.length === 0 ? (
        <p className="text-sm text-[#5a606b]">
          No remote runtimes registered yet. Start an OpenAI-compatible server on a cloud GPU,
          expose it over HTTPS (for example with a tunnel), and register its URL above.
        </p>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {remoteRuntimes.map((rt) => {
            const active = rt.active_instance;
            const selectedModelId = selectedModels[rt.id] ?? models[0]?.id ?? "";
            const selectedModel = models.find((item) => item.id === selectedModelId);
            const remoteModelName =
              remoteModelNames[rt.id] ?? selectedModel?.name ?? "";
            const probeReply = probeReplies[rt.id];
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
                  <div className="flex justify-between gap-4 border-b border-[#f0ede6] pb-1.5">
                    <dt className="text-[#5a606b]">Endpoint</dt>
                    <dd className="font-mono text-xs text-right text-[#16181d] break-all">
                      {rt.endpoint ?? "N/A"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-4 border-b border-[#f0ede6] pb-1.5">
                    <dt className="text-[#5a606b]">Status</dt>
                    <dd className="font-mono text-xs text-[#16181d]">
                      {active ? active.status : rt.available ? "configured" : "not configured"}
                    </dd>
                  </div>
                  {active ? (
                    <>
                      <div className="flex justify-between gap-4">
                        <dt className="text-[#5a606b]">Model</dt>
                        <dd className="font-mono text-xs text-[#16181d]">
                          {active.model_name ?? active.model_id}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-4">
                        <dt className="text-[#5a606b]">Remote model ID</dt>
                        <dd className="font-mono text-xs text-[#16181d] break-all">
                          {String(active.config.remote_model_name ?? active.model_name ?? "")}
                        </dd>
                      </div>
                    </>
                  ) : null}
                </dl>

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
                        <div className="flex gap-2">
                          <input
                            id={`remote-probe-${rt.id}`}
                            type="text"
                            value={probePrompt}
                            onChange={(e) => setProbePrompt(e.target.value)}
                            className="flex-1 rounded border border-[#d6d2c9] px-2.5 py-1.5 text-xs text-[#16181d]"
                          />
                          <button
                            type="submit"
                            disabled={busy}
                            className="rounded bg-[#0f766e] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#0d625b] disabled:opacity-60"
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
                          Model
                        </label>
                        <select
                          id={`remote-model-${rt.id}`}
                          value={selectedModelId}
                          onChange={(e) =>
                            setSelectedModels((prev) => ({ ...prev, [rt.id]: e.target.value }))
                          }
                          className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 text-sm text-[#16181d]"
                        >
                          {models.length === 0 ? (
                            <option value="">No registered models</option>
                          ) : null}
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
                          disabled={busy || models.length === 0}
                          className="rounded bg-[#0f766e] px-4 py-2 text-sm font-medium text-white hover:bg-[#0d625b] disabled:opacity-60"
                        >
                          {busyKey === `start-${rt.id}` ? "Connecting..." : "Connect model"}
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
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
