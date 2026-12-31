import { useEffect, useState, type FormEvent } from "react";
import { updateSettings } from "../services/api";
import type { SettingsResponse } from "../types/system";

interface SettingsPageProps {
  settingsData: SettingsResponse | null;
  onUpdated: () => void;
}

export function SettingsPage({ settingsData, onUpdated }: SettingsPageProps) {
  const [defaultRuntime, setDefaultRuntime] = useState<"llama_cpp" | "ollama">("llama_cpp");
  const [contextLength, setContextLength] = useState<string>("8192");
  const [parallelSlots, setParallelSlots] = useState<string>("1");
  const [saving, setSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!settingsData) {
      return;
    }
    const persisted = settingsData.persisted;
    const runtimeVal = persisted["defaults.runtime"];
    const ctxVal = persisted["defaults.context_length"];
    const slotsVal = persisted["defaults.parallel_slots"];

    setDefaultRuntime(
      runtimeVal === "ollama" || runtimeVal === "llama_cpp"
        ? runtimeVal
        : settingsData.config.defaults.runtime,
    );
    setContextLength(
      typeof ctxVal === "number" ? String(ctxVal) : String(settingsData.config.defaults.context_length),
    );
    setParallelSlots(
      typeof slotsVal === "number"
        ? String(slotsVal)
        : String(settingsData.config.defaults.parallel_slots),
    );
  }, [settingsData]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setStatusMessage(null);
    setErrorMessage(null);

    const parsedCtx = Number.parseInt(contextLength, 10);
    const parsedSlots = Number.parseInt(parallelSlots, 10);
    if (!Number.isFinite(parsedCtx) || parsedCtx < 256) {
      setErrorMessage("Context length must be at least 256 tokens.");
      return;
    }
    if (!Number.isFinite(parsedSlots) || parsedSlots < 1 || parsedSlots > 64) {
      setErrorMessage("Parallel slots must be between 1 and 64.");
      return;
    }

    setSaving(true);
    try {
      await updateSettings({
        "defaults.runtime": defaultRuntime,
        "defaults.context_length": parsedCtx,
        "defaults.parallel_slots": parsedSlots,
      });
      setStatusMessage("Settings saved to local SQLite database.");
      onUpdated();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <header className="border-b border-[#e2dfd7] pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-[#16181d]">Settings</h1>
        <p className="mt-1 text-sm text-[#5a606b]">
          Runtime defaults persisted locally in SQLite alongside YAML configuration.
        </p>
      </header>

      {!settingsData ? (
        <p className="text-sm text-[#5a606b]">Loading configuration...</p>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <form
            onSubmit={handleSubmit}
            className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4"
          >
            <h2 className="text-sm font-semibold text-[#16181d]">Persisted Runtime Defaults</h2>

            <div>
              <label htmlFor="default-runtime" className="block text-sm font-medium text-[#2d323b]">
                Default Runtime
              </label>
              <select
                id="default-runtime"
                value={defaultRuntime}
                onChange={(e) => setDefaultRuntime(e.target.value as "llama_cpp" | "ollama")}
                className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 text-sm text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
              >
                <option value="llama_cpp">llama.cpp</option>
                <option value="ollama">Ollama</option>
              </select>
            </div>

            <div>
              <label htmlFor="context-length" className="block text-sm font-medium text-[#2d323b]">
                Default Context Length
              </label>
              <input
                id="context-length"
                type="number"
                min={256}
                max={1048576}
                value={contextLength}
                onChange={(e) => setContextLength(e.target.value)}
                className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
              />
            </div>

            <div>
              <label htmlFor="parallel-slots" className="block text-sm font-medium text-[#2d323b]">
                Parallel Inference Slots
              </label>
              <input
                id="parallel-slots"
                type="number"
                min={1}
                max={64}
                value={parallelSlots}
                onChange={(e) => setParallelSlots(e.target.value)}
                className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
              />
            </div>

            {statusMessage ? (
              <p className="text-sm text-[#0f766e]" role="status">
                {statusMessage}
              </p>
            ) : null}
            {errorMessage ? (
              <p className="text-sm text-[#9f2d20]" role="alert">
                {errorMessage}
              </p>
            ) : null}

            <button
              type="submit"
              disabled={saving}
              className="rounded bg-[#0f766e] px-4 py-2 text-sm font-medium text-white hover:bg-[#0d625b] disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0f766e]"
            >
              {saving ? "Saving..." : "Save defaults"}
            </button>
          </form>

          <article className="rounded border border-[#e2dfd7] bg-white p-5 space-y-3">
            <h2 className="text-sm font-semibold text-[#16181d]">Resolved Storage & Security</h2>
            <dl className="space-y-2.5 text-sm">
              <div>
                <dt className="text-xs text-[#666d78]">SQLite Database</dt>
                <dd className="font-mono text-xs text-[#16181d] break-all">
                  {settingsData.config.storage.database}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-[#666d78]">Models Directory</dt>
                <dd className="font-mono text-xs text-[#16181d] break-all">
                  {settingsData.config.storage.models_directory}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-[#666d78]">Logs Directory</dt>
                <dd className="font-mono text-xs text-[#16181d] break-all">
                  {settingsData.config.storage.logs_directory}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-[#666d78]">Network Binding</dt>
                <dd className="font-mono text-xs text-[#16181d]">
                  external_access={String(settingsData.config.security.external_access)} (
                  {settingsData.config.security.external_access ? "lan/custom" : "127.0.0.1 only"})
                </dd>
              </div>
            </dl>
          </article>
        </div>
      )}
    </div>
  );
}
