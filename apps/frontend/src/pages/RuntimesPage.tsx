import { useEffect, useRef, useState, type FormEvent } from "react";
import { InfoTip } from "../components/InfoTip";
import {
  checkRuntimeHealth,
  detectRuntimes,
  restartRuntime,
  startRuntime,
  stopRuntime,
  testRuntimeCompletion,
} from "../services/api";
import type {
  LlamaPresetItem,
  ModelItem,
  ModelRuntimeProfile,
  RuntimeItem,
  SystemInfo,
} from "../types/system";
import { ColabNotebookSection, type GeneratedColabNotebook } from "./ColabNotebookSection";
import { HardwarePage } from "./HardwarePage";
import { OllamaSection } from "./OllamaSection";
import { RemoteRuntimesSection } from "./RemoteRuntimesSection";

interface RuntimesPageProps {
  runtimes: RuntimeItem[];
  models: ModelItem[];
  presets: LlamaPresetItem[];
  info?: SystemInfo | null;
  preselectedModelId: string | null;
  onConsumePreselectedModel?: () => void;
  defaultContextLength?: number;
  defaultParallelSlots?: number;
  onPoll?: () => Promise<void>;
  onRefresh: () => Promise<void>;
  onOpenLogs: () => void;
}

const KNOWN_KV_TYPES = ["q8_0", "f16", "q4_0"];

export function RuntimesPage({
  runtimes,
  models,
  presets,
  info = null,
  preselectedModelId,
  onConsumePreselectedModel,
  defaultContextLength = 8192,
  defaultParallelSlots = 1,
  onPoll,
  onRefresh,
  onOpenLogs,
}: RuntimesPageProps) {
  const llama = runtimes.find((rt) => rt.type === "llama.cpp") ?? null;
  const ggufModels = models.filter(
    (m) => m.provider !== "ollama" && m.format.toUpperCase() === "GGUF",
  );

  const [selectedModelId, setSelectedModelId] = useState<string>("");
  const [selectedPresetName, setSelectedPresetName] = useState<string>("");
  const [device, setDevice] = useState<string>("auto");
  const [ctxSize, setCtxSize] = useState<string>(String(defaultContextLength));
  const [parallel, setParallel] = useState<string>(String(defaultParallelSlots));
  const [gpuLayers, setGpuLayers] = useState<string>("auto");
  const [flashAttn, setFlashAttn] = useState<"auto" | "on" | "off">("auto");
  const [cacheTypeK, setCacheTypeK] = useState<string>("q8_0");
  const [cacheTypeV, setCacheTypeV] = useState<string>("q8_0");
  const [reasoning, setReasoning] = useState<"" | "on" | "off" | "auto">("");
  const [saveProfile, setSaveProfile] = useState<boolean>(false);

  const [busyAction, setBusyAction] = useState<string | null>(null);
  const busy = busyAction !== null;
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [probePrompt, setProbePrompt] = useState("Reply with OK and a 1-line greeting.");
  const [probeReply, setProbeReply] = useState<string | null>(null);
  const [probing, setProbing] = useState(false);
  const [showHardware, setShowHardware] = useState(false);
  const [colabPrefill, setColabPrefill] = useState<GeneratedColabNotebook | null>(null);

  function applyProfileToForm(profile: ModelRuntimeProfile | undefined) {
    setDevice(profile?.device ?? "auto");
    setCtxSize(String(profile?.ctx_size ?? defaultContextLength));
    setParallel(String(profile?.parallel ?? defaultParallelSlots));
    setGpuLayers(profile?.n_gpu_layers ?? "auto");
    setFlashAttn(profile?.flash_attn ?? "auto");
    setCacheTypeK(profile?.cache_type_k ?? "q8_0");
    setCacheTypeV(profile?.cache_type_v ?? profile?.cache_type_k ?? "q8_0");
    setReasoning(profile?.reasoning ?? "");
  }

  useEffect(() => {
    if (preselectedModelId) {
      setSelectedModelId(preselectedModelId);
      if (ggufModels.some((m) => m.id === preselectedModelId)) {
        onConsumePreselectedModel?.();
      }
    } else if (
      ggufModels.length > 0 &&
      (!selectedModelId || !ggufModels.some((m) => m.id === selectedModelId))
    ) {
      setSelectedModelId(ggufModels[0].id);
    } else if (ggufModels.length === 0 && selectedModelId) {
      setSelectedModelId("");
    }
  }, [preselectedModelId, onConsumePreselectedModel, ggufModels, selectedModelId]);

  const modelPresets = presets.filter((p) => p.model_id === selectedModelId);

  const lastAppliedModelIdRef = useRef<string>("");

  useEffect(() => {
    const model = models.find((m) => m.id === selectedModelId);
    if (!model || lastAppliedModelIdRef.current === selectedModelId) {
      return;
    }
    lastAppliedModelIdRef.current = selectedModelId;
    const matching = presets.filter((p) => p.model_id === model.id);
    const defaultPreset = model.profile?.preset_name ?? matching[0]?.name ?? "";
    setSelectedPresetName(defaultPreset);
    applyProfileToForm(model.profile);
  }, [selectedModelId, models, presets]);

  function handlePresetChange(presetName: string) {
    setSelectedPresetName(presetName);
    const found = presets.find((p) => p.name === presetName);
    if (found) {
      applyProfileToForm(found.profile);
    }
  }

  const active = llama?.active_instance ?? null;
  const isSameModelActive = Boolean(active && active.model_id === selectedModelId);
  const isTransitioning = Boolean(
    active && (active.status === "starting" || active.status === "loading"),
  );

  function getLaunchButtonLabel(): string {
    if (busyAction === "start") {
      return active ? "Switching..." : "Starting...";
    }
    if (isSameModelActive && active) {
      if (active.status === "starting") {
        return "Model starting...";
      }
      if (active.status === "loading") {
        return "Model loading...";
      }
      return "Running (Restart with settings)";
    }
    if (active) {
      return "Switch model (stops active)";
    }
    return "Start llama-server";
  }

  useEffect(() => {
    if (!active || !llama) {
      return;
    }
    if (active.status === "starting" || active.status === "loading") {
      const pollFn = onPoll ?? onRefresh;
      const timer = setInterval(() => {
        void pollFn();
      }, 1500);
      return () => clearInterval(timer);
    }
  }, [active, llama, onPoll, onRefresh]);

  async function handleDetect() {
    setError(null);
    setNotice(null);
    setBusyAction("detect");
    try {
      const res = await detectRuntimes();
      const detected = res.runtimes.find((rt) => rt.type === "llama.cpp");
      setNotice(
        detected?.available
          ? `Detected llama.cpp ${detected.version ?? ""} (${detected.devices.length} device(s)).`
          : "Detection finished: llama-server not found on PATH.",
      );
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to detect runtimes.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleCheckHealth() {
    if (!llama || !active) {
      return;
    }
    setError(null);
    setNotice(null);
    setBusyAction("health");
    try {
      const res = await checkRuntimeHealth(llama.id, active.id);
      await onRefresh();
      setNotice(
        `Health check: ${res.state}${res.pid ? ` (PID ${res.pid})` : ""}${
          res.detail && res.detail !== res.state ? `: ${res.detail}` : ""
        }`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Health check failed.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleStart(event: FormEvent) {
    event.preventDefault();
    if (!llama) {
      return;
    }
    if (!selectedModelId) {
      setError("Select or import a GGUF model first.");
      return;
    }
    const parsedCtx = Number.parseInt(ctxSize, 10);
    if (!Number.isFinite(parsedCtx) || parsedCtx < 256 || parsedCtx > 1048576) {
      setError("Context size must be between 256 and 1,048,576 tokens.");
      return;
    }
    const parsedParallel = Number.parseInt(parallel, 10);
    if (!Number.isFinite(parsedParallel) || parsedParallel < 1 || parsedParallel > 64) {
      setError("Parallel slots must be between 1 and 64.");
      return;
    }
    setError(null);
    setNotice(null);
    setProbeReply(null);
    setBusyAction("start");
    try {
      await startRuntime(llama.id, {
        model_id: selectedModelId,
        preset_name: selectedPresetName || undefined,
        ctx_size: parsedCtx,
        n_gpu_layers: gpuLayers.trim() || "auto",
        parallel: parsedParallel,
        flash_attn: flashAttn,
        cache_type_k: cacheTypeK,
        cache_type_v: cacheTypeV,
        device,
        reasoning: reasoning || undefined,
        save_profile: saveProfile,
      });
      setNotice("llama-server launch initiated.");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start runtime.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleStop() {
    if (!llama || !active) {
      return;
    }
    setError(null);
    setNotice(null);
    setBusyAction("stop");
    try {
      await stopRuntime(llama.id, active.id);
      setNotice("Runtime stopped cleanly.");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to stop runtime.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRestart() {
    if (!llama || !active) {
      return;
    }
    setError(null);
    setNotice(null);
    setBusyAction("restart");
    try {
      await restartRuntime(llama.id, active.id);
      setNotice("Runtime restarting.");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to restart runtime.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleProbe(event: FormEvent) {
    event.preventDefault();
    if (!llama || !probePrompt.trim()) {
      return;
    }
    setError(null);
    setProbeReply(null);
    setProbing(true);
    try {
      const res = await testRuntimeCompletion(llama.id, probePrompt.trim(), 96);
      setProbeReply(res.content || "(empty response)");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Completion probe failed.");
    } finally {
      setProbing(false);
    }
  }

  return (
    <div className="space-y-6">
      <header className="border-b border-[#e2dfd7] pb-4 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#16181d]">Runtimes</h1>
          <p className="mt-1 text-sm text-[#5a606b]">
            Discover local inference binaries, start GGUF models with saved models.ini presets, and
            monitor readiness.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void handleDetect()}
          disabled={busy}
          className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-sm font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60"
        >
          {busyAction === "detect" ? "Detecting..." : "Re-detect runtimes"}
        </button>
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

      {!llama ? (
        <p className="text-sm text-[#5a606b]">Loading runtime status...</p>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <section className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[#16181d]">llama.cpp Installation</h2>
              <span
                className={`rounded border px-2 py-0.5 font-mono text-xs ${
                  llama.available
                    ? "border-[#b9dfd6] bg-[#eef7f5] text-[#0f766e]"
                    : "border-[#e7c6c2] bg-[#fdf2f0] text-[#9f2d20]"
                }`}
              >
                {llama.available ? "Detected" : "Not Found"}
              </span>
            </div>

            <dl className="space-y-2 text-sm">
              <div className="flex justify-between gap-4 border-b border-[#f0ede6] pb-1.5">
                <dt className="text-[#5a606b]">Version</dt>
                <dd className="font-mono text-[#16181d]">
                  {llama.version ?? "N/A"} {llama.build ? `(${llama.build})` : ""}
                </dd>
              </div>
              <div className="flex justify-between gap-4 border-b border-[#f0ede6] pb-1.5">
                <dt className="text-[#5a606b]">Executable</dt>
                <dd className="font-mono text-xs text-right text-[#16181d] break-all">
                  {llama.executable_path ?? "Not found on PATH"}
                </dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-[#5a606b]">Backends</dt>
                <dd className="font-mono text-xs text-[#16181d]">{llama.backends.join(", ")}</dd>
              </div>
            </dl>

            <div className="border-t border-[#e2dfd7] pt-4 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-[#16181d]">Active Instance</h3>
                {active ? (
                  <span className="rounded border border-[#d6d2c9] bg-[#f7f6f2] px-2 py-0.5 font-mono text-xs text-[#16181d]">
                    {active.status}
                  </span>
                ) : null}
              </div>

              {active ? (
                <div className="space-y-3">
                  <dl className="space-y-1.5 text-xs">
                    <div className="flex justify-between">
                      <dt className="text-[#5a606b]">Model</dt>
                      <dd className="font-mono text-[#16181d]">{active.model_name ?? active.model_id}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-[#5a606b]">PID / Endpoint</dt>
                      <dd className="font-mono text-[#16181d]">
                        {active.pid} | {active.endpoint}
                      </dd>
                    </div>
                  </dl>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleCheckHealth()}
                      className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60"
                    >
                      {busyAction === "health" ? "Checking..." : "Check health"}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleRestart()}
                      className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60"
                    >
                      {busyAction === "restart" ? "Restarting..." : "Restart"}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleStop()}
                      className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-3 py-1.5 text-xs font-medium text-[#9f2d20] hover:bg-[#fae4e0] disabled:opacity-60"
                    >
                      {busyAction === "stop" ? "Stopping..." : "Stop"}
                    </button>
                    <button
                      type="button"
                      onClick={onOpenLogs}
                      className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#424852] hover:bg-[#f2f0ea]"
                    >
                      View logs
                    </button>
                  </div>

                  {active.status === "ready" ? (
                    <form onSubmit={handleProbe} className="border-t border-[#f0ede6] pt-3 space-y-2">
                      <label htmlFor="probe-prompt" className="block text-xs font-medium text-[#424852]">
                        Quick Completion Check
                      </label>
                      <div className="flex gap-2">
                        <input
                          id="probe-prompt"
                          type="text"
                          value={probePrompt}
                          onChange={(e) => setProbePrompt(e.target.value)}
                          className="flex-1 rounded border border-[#d6d2c9] px-2.5 py-1.5 text-xs text-[#16181d]"
                        />
                        <button
                          type="submit"
                          disabled={probing}
                          className="rounded bg-[#0f766e] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#0d625b] disabled:opacity-60"
                        >
                          {probing ? "Running..." : "Send"}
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
                <div className="space-y-2.5">
                  <p className="text-sm text-[#5a606b]">No active llama-server process.</p>
                  {llama.recent_instances[0]?.last_error ? (
                    <div
                      role="alert"
                      className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-3 py-2 text-xs text-[#8a2318] space-y-1"
                    >
                      <p className="font-medium">
                        Last launch failed ({llama.recent_instances[0].model_name ?? llama.recent_instances[0].model_id})
                      </p>
                      <pre className="whitespace-pre-wrap font-mono text-[11px]">
                        {llama.recent_instances[0].last_error}
                      </pre>
                    </div>
                  ) : null}
                </div>
              )}
            </div>
          </section>

          <form
            onSubmit={handleStart}
            className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4"
          >
            <h2 className="text-sm font-semibold text-[#16181d]">Launch GGUF Model</h2>

            <div>
              <label htmlFor="launch-model" className="block text-sm font-medium text-[#2d323b]">
                Model
              </label>
              <select
                id="launch-model"
                value={selectedModelId}
                onChange={(e) => setSelectedModelId(e.target.value)}
                className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 text-sm text-[#16181d]"
              >
                {ggufModels.length === 0 ? (
                  <option value="">No GGUF models (import on Models page)</option>
                ) : null}
                {ggufModels.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} {m.quantization ? `(${m.quantization})` : ""}
                  </option>
                ))}
              </select>
            </div>

            {modelPresets.length > 0 || Boolean(selectedPresetName) ? (
              <div>
                <label htmlFor="launch-preset" className="block text-sm font-medium text-[#2d323b]">
                  models.ini Preset
                </label>
                <select
                  id="launch-preset"
                  value={selectedPresetName}
                  onChange={(e) => handlePresetChange(e.target.value)}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                >
                  <option value="">Custom / saved model profile</option>
                  {selectedPresetName &&
                  !modelPresets.some((preset) => preset.name === selectedPresetName) ? (
                    <option value={selectedPresetName}>{selectedPresetName}</option>
                  ) : null}
                  {modelPresets.map((preset) => (
                    <option key={preset.name} value={preset.name}>
                      {preset.name}
                    </option>
                  ))}
                </select>
              </div>
            ) : null}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="launch-device" className="block text-sm font-medium text-[#2d323b]">
                  Device
                </label>
                <select
                  id="launch-device"
                  value={device}
                  onChange={(e) => setDevice(e.target.value)}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
                >
                  <option value="auto">auto</option>
                  {device !== "auto" && !llama.devices.some((dev) => dev.id === device) ? (
                    <option value={device}>{device}</option>
                  ) : null}
                  {llama.devices.map((dev) => (
                    <option key={dev.id} value={dev.id}>
                      {dev.id}: {dev.name}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <div className="flex items-center gap-1.5">
                  <label htmlFor="launch-ctx" className="block text-sm font-medium text-[#2d323b]">
                    Context Size
                  </label>
                  <InfoTip
                    label="Context Size"
                    text="Maximum prompt + reply token window (-c). Larger values use more VRAM; 8192 to 16384 is typical for 4 GB GPUs."
                  />
                </div>
                <input
                  id="launch-ctx"
                  type="number"
                  min={256}
                  max={1048576}
                  value={ctxSize}
                  onChange={(e) => setCtxSize(e.target.value)}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
                />
              </div>

              <div>
                <div className="flex items-center gap-1.5">
                  <label htmlFor="launch-parallel" className="block text-sm font-medium text-[#2d323b]">
                    Parallel Slots
                  </label>
                  <InfoTip
                    label="Parallel Slots"
                    text="Concurrent request slots (-np) sharing the context window. Use 2 for OpenCode so background title requests do not wait."
                  />
                </div>
                <input
                  id="launch-parallel"
                  type="number"
                  min={1}
                  max={64}
                  value={parallel}
                  onChange={(e) => setParallel(e.target.value)}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
                />
              </div>

              <div>
                <label htmlFor="launch-ngl" className="block text-sm font-medium text-[#2d323b]">
                  GPU Layers (-ngl)
                </label>
                <input
                  id="launch-ngl"
                  type="text"
                  value={gpuLayers}
                  onChange={(e) => setGpuLayers(e.target.value)}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
                />
              </div>

              <div>
                <label htmlFor="launch-fa" className="block text-sm font-medium text-[#2d323b]">
                  Flash Attention
                </label>
                <select
                  id="launch-fa"
                  value={flashAttn}
                  onChange={(e) => setFlashAttn(e.target.value as "auto" | "on" | "off")}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
                >
                  <option value="auto">auto</option>
                  <option value="on">on</option>
                  <option value="off">off</option>
                </select>
              </div>

              <div>
                <label htmlFor="launch-kv" className="block text-sm font-medium text-[#2d323b]">
                  KV Cache Type (K)
                </label>
                <select
                  id="launch-kv"
                  value={cacheTypeK}
                  onChange={(e) => {
                    const next = e.target.value;
                    if (cacheTypeV === cacheTypeK) {
                      setCacheTypeV(next);
                    }
                    setCacheTypeK(next);
                  }}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                >
                  {KNOWN_KV_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                  {!KNOWN_KV_TYPES.includes(cacheTypeK) ? (
                    <option value={cacheTypeK}>{cacheTypeK}</option>
                  ) : null}
                </select>
              </div>

              <div>
                <label htmlFor="launch-kv-v" className="block text-sm font-medium text-[#2d323b]">
                  KV Cache Type (V)
                </label>
                <select
                  id="launch-kv-v"
                  value={cacheTypeV}
                  onChange={(e) => setCacheTypeV(e.target.value)}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                >
                  {KNOWN_KV_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                  {!KNOWN_KV_TYPES.includes(cacheTypeV) ? (
                    <option value={cacheTypeV}>{cacheTypeV}</option>
                  ) : null}
                </select>
              </div>

              <div>
                <label
                  htmlFor="launch-reasoning"
                  className="block text-sm font-medium text-[#2d323b]"
                >
                  Reasoning Mode
                </label>
                <select
                  id="launch-reasoning"
                  value={reasoning}
                  onChange={(e) => setReasoning(e.target.value as "" | "on" | "off" | "auto")}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
                >
                  <option value="">model default</option>
                  <option value="auto">auto</option>
                  <option value="on">on</option>
                  <option value="off">off</option>
                </select>
              </div>
            </div>

            <label className="inline-flex items-center gap-2 text-xs text-[#424852]">
              <input
                type="checkbox"
                checked={saveProfile}
                onChange={(e) => setSaveProfile(e.target.checked)}
                className="h-4 w-4 accent-[#0f766e]"
              />
              Save form values as default profile for this model
            </label>

            <div className="space-y-2">
              <button
                type="submit"
                disabled={
                  busy ||
                  !llama.available ||
                  ggufModels.length === 0 ||
                  (isSameModelActive && isTransitioning)
                }
                className="rounded bg-[#0f766e] px-4 py-2 text-sm font-medium text-white hover:bg-[#0d625b] disabled:opacity-50"
              >
                {getLaunchButtonLabel()}
              </button>
              {active ? (
                <p className="text-xs text-[#5a606b]">
                  Only one llama-server runs at a time. Starting a different model stops the active
                  instance first.
                </p>
              ) : null}
            </div>
          </form>
        </div>
      )}

      <OllamaSection runtimes={runtimes} models={models} onRefresh={onRefresh} />

      <ColabNotebookSection onGenerated={setColabPrefill} />

      <RemoteRuntimesSection
        runtimes={runtimes}
        models={models}
        onRefresh={onRefresh}
        colabPrefill={colabPrefill}
      />

      <section className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-[#16181d]">Local Hardware Details</h2>
            <p className="mt-0.5 text-xs text-[#5a606b]">
              Only needed when running local llama.cpp models on this machine.
            </p>
          </div>
          {!active ? (
            <button
              type="button"
              aria-expanded={showHardware}
              onClick={() => setShowHardware((prev) => !prev)}
              className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
            >
              {showHardware ? "Hide local hardware" : "Show local hardware"}
            </button>
          ) : null}
        </div>
        {active || showHardware ? <HardwarePage info={info} /> : null}
      </section>
    </div>
  );
}
