import { useEffect, useState, type FormEvent } from "react";
import {
  checkRuntimeHealth,
  startRuntime,
  stopRuntime,
  syncOllamaModels,
} from "../services/api";
import type { ModelItem, RuntimeItem } from "../types/system";

interface OllamaSectionProps {
  runtimes: RuntimeItem[];
  models: ModelItem[];
  onRefresh: () => Promise<void>;
}

export function OllamaSection({ runtimes, models, onRefresh }: OllamaSectionProps) {
  const ollama = runtimes.find((rt) => rt.type === "ollama") ?? null;
  const ollamaModels = models.filter((item) => item.provider === "ollama");
  const selectableModels = ollamaModels;

  const [selectedModelId, setSelectedModelId] = useState<string>("");
  const [modelTag, setModelTag] = useState<string>("");
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (selectableModels.length === 0) {
      if (selectedModelId) {
        setSelectedModelId("");
      }
      return;
    }
    if (!selectedModelId || !selectableModels.some((m) => m.id === selectedModelId)) {
      setSelectedModelId(selectableModels[0].id);
    }
  }, [selectableModels, selectedModelId]);

  if (!ollama) {
    return null;
  }

  const ollamaId = ollama.id;
  const active = ollama.active_instance;
  const busy = busyKey !== null;

  async function withBusy(key: string, action: () => Promise<void>) {
    setError(null);
    setNotice(null);
    setBusyKey(key);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ollama request failed.");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleSync() {
    await withBusy("sync", async () => {
      const res = await syncOllamaModels();
      setNotice(`Synced ${res.synced_count} Ollama model(s) from ${res.endpoint}.`);
      await onRefresh();
    });
  }

  async function handleConnect(event: FormEvent) {
    event.preventDefault();
    const targetId = selectedModelId || selectableModels[0]?.id || "";
    if (!targetId) {
      setError("Sync pulled Ollama models before connecting.");
      return;
    }
    const chosenModel = models.find((item) => item.id === targetId);
    const chosenTag = modelTag.trim() || chosenModel?.name || "";
    await withBusy("start", async () => {
      await startRuntime(ollamaId, {
        model_id: targetId,
        remote_model_name: chosenTag || undefined,
      });
      setNotice(`Connected Ollama model '${chosenTag || targetId}'.`);
      await onRefresh();
    });
  }

  async function handleHealth() {
    if (!active) {
      return;
    }
    await withBusy("health", async () => {
      const res = await checkRuntimeHealth(ollamaId, active.id);
      setNotice(`Ollama health: ${res.state}${res.detail ? ` (${res.detail})` : ""}`);
      await onRefresh();
    });
  }

  async function handleStop() {
    if (!active) {
      return;
    }
    await withBusy("stop", async () => {
      await stopRuntime(ollamaId, active.id);
      setNotice("Disconnected Ollama model (Ollama server left running).");
      await onRefresh();
    });
  }

  return (
    <section className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-semibold text-[#16181d]">Ollama (Local Server)</h2>
            <span
              className={`rounded border px-2 py-0.5 font-mono text-[11px] ${
                ollama.available
                  ? "border-[#b9dfd6] bg-[#eef7f5] text-[#0f766e]"
                  : "border-[#d6d2c9] bg-[#f7f6f2] text-[#5a606b]"
              }`}
            >
              {active ? active.status : ollama.available ? "running" : "not running"}
            </span>
          </div>
          <p className="mt-1 text-sm text-[#5a606b]">
            Connects to an existing Ollama server at{" "}
            <span className="font-mono text-xs">{ollama.endpoint ?? "http://127.0.0.1:11434"}</span>
            {ollama.version ? ` (v${ollama.version})` : ""}. Chassis does not start or stop Ollama.
          </p>
        </div>
        <button
          type="button"
          disabled={busy || !ollama.available}
          onClick={() => void handleSync()}
          className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-50"
        >
          {busyKey === "sync" ? "Syncing..." : "Sync Ollama models"}
        </button>
      </div>

      {error ? (
        <div
          role="alert"
          className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-4 py-2.5 text-sm text-[#8a2318]"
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

      {active ? (
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#f0ede6] pt-3">
          <div className="min-w-0 text-sm text-[#16181d] break-all">
            Active model:{" "}
            <span className="font-mono text-xs">
              {String(active.config.remote_model_name ?? active.model_name ?? active.model_id)}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleHealth()}
              className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-50"
            >
              {busyKey === "health" ? "Checking..." : "Check health"}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleStop()}
              className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-3 py-1.5 text-xs font-medium text-[#9f2d20] hover:bg-[#fae4e0] disabled:opacity-50"
            >
              {busyKey === "stop" ? "Disconnecting..." : "Disconnect"}
            </button>
          </div>
        </div>
      ) : ollama.available ? (
        <form
          onSubmit={(e) => void handleConnect(e)}
          className="border-t border-[#f0ede6] pt-3 grid grid-cols-1 md:grid-cols-[1fr_1fr_auto] gap-3 md:items-end"
        >
          <div>
            <label htmlFor="ollama-model" className="block text-xs font-medium text-[#424852]">
              Synced Model
            </label>
            <select
              id="ollama-model"
              value={selectedModelId}
              onChange={(e) => setSelectedModelId(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 text-sm text-[#16181d]"
            >
              {selectableModels.length === 0 ? (
                <option value="">No models synced yet</option>
              ) : null}
              {selectableModels.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="ollama-tag" className="block text-xs font-medium text-[#424852]">
              Ollama Model Tag (optional)
            </label>
            <input
              id="ollama-tag"
              type="text"
              value={modelTag}
              onChange={(e) => setModelTag(e.target.value)}
              placeholder="e.g. qwen2.5-coder:7b"
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
            />
          </div>
          <button
            type="submit"
            disabled={busy || selectableModels.length === 0}
            className="rounded bg-[#0f766e] px-4 py-2 text-sm font-medium text-white hover:bg-[#0d625b] disabled:opacity-50"
          >
            {busyKey === "start" ? "Connecting..." : "Connect Ollama"}
          </button>
        </form>
      ) : (
        <p className="text-xs text-[#5a606b] border-t border-[#f0ede6] pt-3">
          Start Ollama locally (<span className="font-mono">ollama serve</span>) and click{" "}
          <strong>Re-detect</strong> above to sync pulled models.
        </p>
      )}
    </section>
  );
}
