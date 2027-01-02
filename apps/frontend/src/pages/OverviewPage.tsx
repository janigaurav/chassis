import { useEffect, useRef, useState } from "react";
import type { GatewayRequestItem, RuntimeItem, SystemHealth, SystemInfo } from "../types/system";
import { formatBytes } from "../utils/format";

interface OverviewPageProps {
  health: SystemHealth | null;
  info: SystemInfo | null;
  runtimes: RuntimeItem[];
  recentRequests: GatewayRequestItem[];
  gatewayUrl?: string;
  refreshing: boolean;
  lastUpdated: string | null;
  error: string | null;
  onRefresh: () => Promise<boolean | void>;
}

export function OverviewPage({
  health,
  info,
  runtimes,
  recentRequests,
  gatewayUrl = "http://127.0.0.1:4000/v1",
  refreshing,
  lastUpdated,
  error,
  onRefresh,
}: OverviewPageProps) {
  const [justRefreshed, setJustRefreshed] = useState(false);
  const [showLocalHardware, setShowLocalHardware] = useState(false);
  const refreshTimerRef = useRef<number | null>(null);
  const llama = runtimes.find((rt) => rt.type === "llama.cpp") ?? null;
  const active = llama?.active_instance ?? null;
  const ollamaActive =
    runtimes.find((rt) => rt.type === "ollama" && rt.active_instance) ?? null;
  const remoteActive =
    runtimes.find((rt) => rt.type === "remote_openai" && rt.active_instance) ?? null;
  const externalActive = ollamaActive ?? remoteActive;
  const hardwareVisible = Boolean(active) || showLocalHardware;

  useEffect(() => {
    return () => {
      if (refreshTimerRef.current !== null) {
        window.clearTimeout(refreshTimerRef.current);
      }
    };
  }, []);

  async function handleRefresh() {
    setJustRefreshed(false);
    if (refreshTimerRef.current !== null) {
      window.clearTimeout(refreshTimerRef.current);
      refreshTimerRef.current = null;
    }
    const result = await onRefresh();
    if (result === false) {
      return;
    }
    setJustRefreshed(true);
    refreshTimerRef.current = window.setTimeout(() => {
      refreshTimerRef.current = null;
      setJustRefreshed(false);
    }, 1800);
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-[#e2dfd7] pb-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#16181d]">System Overview</h1>
          <p className="mt-1 text-sm text-[#5a606b]">
            Local-first control plane, OpenAI gateway status, active runtime, and host resources.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {lastUpdated ? (
            <span className="font-mono text-xs text-[#666d78]">Updated {lastUpdated}</span>
          ) : null}
          <button
            type="button"
            disabled={refreshing}
            onClick={() => void handleRefresh()}
            className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-sm font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0f766e]"
          >
            {refreshing ? "Refreshing..." : justRefreshed ? "Refreshed" : "Refresh status"}
          </button>
        </div>
      </header>

      {error ? (
        <div
          role="alert"
          className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-4 py-3 text-sm text-[#8a2318]"
        >
          Could not reach local Chassis API: {error}
        </div>
      ) : null}

      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <article className="rounded-lg border border-[#e2dfd7] bg-white p-4">
          <p className="text-xs font-medium text-[#5a606b]">Control plane</p>
          <p className="mt-2 text-lg font-semibold text-[#16181d] tabular-nums">
            {health ? (health.status === "ok" ? "Online" : health.status) : "Checking..."}
          </p>
          <p className="mt-1 font-mono text-xs text-[#5a606b]">
            {health
              ? `http://${health.control_plane.host}:${health.control_plane.port}`
              : "127.0.0.1:8787"}
          </p>
        </article>

        <article className="rounded-lg border border-[#e2dfd7] bg-white p-4">
          <p className="text-xs font-medium text-[#5a606b]">Active runtime</p>
          <p className="mt-2 text-lg font-semibold text-[#16181d]">
            {active
              ? `${llama?.name} (${active.status})`
              : externalActive?.active_instance
                ? `${externalActive.name} (${externalActive.active_instance.status})`
                : llama?.available
                  ? "Idle"
                  : "Unavailable"}
          </p>
          <p className="mt-1 truncate font-mono text-xs text-[#5a606b]">
            {active
              ? active.model_name ?? active.endpoint
              : externalActive?.active_instance
                ? externalActive.active_instance.model_name ?? externalActive.endpoint
                : llama?.version ?? "No binary detected"}
          </p>
        </article>

        <article className="min-w-0 rounded-lg border border-[#e2dfd7] bg-white p-4">
          <p className="text-xs font-medium text-[#5a606b]">Inference gateway</p>
          <p className="mt-2 text-lg font-semibold text-[#16181d]">
            {health?.gateway.status === "online" ? "Online" : health?.gateway.status ?? "Checking..."}
          </p>
          <p className="mt-1 font-mono text-xs text-[#5a606b] break-all">
            {health ? `http://${health.gateway.host}:${health.gateway.port}/v1` : "127.0.0.1:4000/v1"}
          </p>
        </article>

        <article className="rounded-lg border border-[#e2dfd7] bg-white p-4">
          <p className="text-xs font-medium text-[#5a606b]">Network &amp; auth</p>
          <p className="mt-2 text-lg font-semibold text-[#16181d]">
            {health?.privacy.external_access ? "External Enabled" : "Localhost Only"}
          </p>
          <p className="mt-1 text-xs text-[#5a606b]">
            {health?.privacy.api_key_required ? "Bearer API key required" : "Local unauthenticated"}
          </p>
        </article>
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <article className="rounded border border-[#e2dfd7] bg-white p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#16181d]">
              {active
                ? "Host Hardware Baseline"
                : externalActive?.active_instance
                  ? externalActive.type === "ollama"
                    ? "Active Ollama Runtime"
                    : "Active Remote Endpoint"
                  : "Local Hardware"}
            </h2>
            {!active ? (
              <button
                type="button"
                aria-expanded={hardwareVisible}
                onClick={() => setShowLocalHardware((prev) => !prev)}
                className="rounded border border-[#d6d2c9] bg-white px-2.5 py-1 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
              >
                {showLocalHardware ? "Hide local hardware" : "Show local hardware"}
              </button>
            ) : null}
          </div>

          {!active && externalActive?.active_instance ? (
            <dl className="mt-3 space-y-2 text-sm">
              <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-b border-[#f0ede6] pb-2">
                <dt className="text-[#5a606b]">Runtime</dt>
                <dd className="min-w-0 font-mono text-right text-[#16181d] break-all">{externalActive.name}</dd>
              </div>
              <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-b border-[#f0ede6] pb-2">
                <dt className="text-[#5a606b]">Endpoint</dt>
                <dd className="min-w-0 truncate font-mono text-xs text-right text-[#16181d]">
                  {externalActive.active_instance.endpoint ?? externalActive.endpoint}
                </dd>
              </div>
              <div className="flex flex-wrap justify-between gap-x-4 gap-y-1">
                <dt className="text-[#5a606b]">Status</dt>
                <dd className="font-mono text-right text-[#0f766e]">
                  {externalActive.active_instance.status}
                </dd>
              </div>
            </dl>
          ) : !active && !showLocalHardware ? (
            <p className="mt-3 text-sm text-[#5a606b]">
              Local CPU, RAM, and GPU stats are hidden while no local llama.cpp model is active.
            </p>
          ) : null}

          {hardwareVisible ? (
            info ? (
              <dl
                className={`space-y-3 text-sm ${
                  !active && externalActive?.active_instance ? "mt-4 border-t border-[#f0ede6] pt-4" : "mt-4"
                }`}
              >
                <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-b border-[#f0ede6] pb-2">
                  <dt className="text-[#5a606b]">Operating System</dt>
                  <dd className="min-w-0 font-mono text-right text-[#16181d] break-words">
                    {info.os.system} {info.os.release} ({info.os.architecture})
                  </dd>
                </div>
                <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-b border-[#f0ede6] pb-2">
                  <dt className="text-[#5a606b]">Processor</dt>
                  <dd className="min-w-0 font-mono text-right text-[#16181d]">
                    {info.cpu.logical_cores} logical / {info.cpu.physical_cores} physical cores
                  </dd>
                </div>
                <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-b border-[#f0ede6] pb-2">
                  <dt className="text-[#5a606b]">System Memory</dt>
                  <dd className="min-w-0 font-mono text-right text-[#16181d]">
                    {formatBytes(info.memory.available_bytes)} free / {formatBytes(info.memory.total_bytes)}
                  </dd>
                </div>
                <div className="flex flex-wrap justify-between gap-x-4 gap-y-1">
                  <dt className="text-[#5a606b]">Backends</dt>
                  <dd className="min-w-0 font-mono text-right text-[#16181d] break-words">
                    {info.available_backends.join(", ")}
                  </dd>
                </div>
              </dl>
            ) : (
              <p className="mt-3 text-sm text-[#5a606b]">Loading host hardware information...</p>
            )
          ) : null}
        </article>

        <article className="min-w-0 rounded border border-[#e2dfd7] bg-white p-5">
          <h2 className="text-sm font-semibold text-[#16181d]">Recent Gateway Requests</h2>
          {recentRequests.length === 0 ? (
            <p className="mt-3 text-sm text-[#5a606b]">
              No requests routed through {gatewayUrl.replace(/^https?:\/\//, "")} yet. Configure
              OpenCode or copy the snippet in API & Integrations to connect a coding agent.
            </p>
          ) : (
            <div className="mt-3 divide-y divide-[#f0ede6] text-xs">
              {recentRequests.slice(0, 6).map((req) => (
                <div key={req.request_id} className="py-2 flex flex-wrap items-center justify-between gap-2">
                  <span className="min-w-0 font-mono text-[#16181d] break-all">
                    {req.model || "(missing)"} {req.stream ? "[SSE]" : ""}
                  </span>
                  <span className="font-mono text-[#5a606b] shrink-0">
                    HTTP {req.status_code} | {req.duration_ms} ms
                  </span>
                </div>
              ))}
            </div>
          )}
        </article>
      </section>
    </div>
  );
}
