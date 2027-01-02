import { useCallback, useEffect, useState } from "react";
import { InfoTip } from "../components/InfoTip";
import { fetchSystemMetrics } from "../services/api";
import type { GatewayRequestItem, SystemMetrics } from "../types/system";
import { formatBytes, formatUptime } from "../utils/format";

function formatMs(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "N/A";
  }
  if (value >= 1000) {
    return `${(value / 1000).toFixed(2)} s`;
  }
  return `${value.toFixed(0)} ms`;
}

function formatTps(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "N/A";
  }
  return `${value.toFixed(1)} tok/s`;
}

function LatencyBars({ requests }: { requests: GatewayRequestItem[] }) {
  const series = requests.slice(0, 24).reverse();
  if (series.length === 0) {
    return (
      <p className="py-8 text-center text-sm text-[#5a606b]">
        No gateway requests recorded yet. Send traffic to `/v1/chat/completions` to populate
        latency bars.
      </p>
    );
  }

  const maxMs = Math.max(...series.map((item) => item.duration_ms), 1);
  const width = 640;
  const height = 140;
  const gap = 4;
  const barWidth = Math.max(8, (width - gap * (series.length - 1)) / series.length);

  return (
    <div className="space-y-2">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full h-36"
        role="img"
        aria-label="Recent gateway request latency chart"
      >
        <line x1={0} y1={height - 4} x2={width} y2={height - 4} stroke="#e2dfd7" strokeWidth={1} />
        <line
          x1={0}
          y1={Math.round((height - 20) / 2) + 12}
          x2={width}
          y2={Math.round((height - 20) / 2) + 12}
          stroke="#efede7"
          strokeWidth={1}
          strokeDasharray="3 3"
        />
        {series.map((item, idx) => {
          const barHeight = Math.max(4, (item.duration_ms / maxMs) * (height - 20));
          const x = idx * (barWidth + gap);
          const y = height - barHeight - 4;
          const isError = item.status_code >= 400 && item.status_code !== 499;
          const isCancelled = item.status_code === 499;
          const fill = isError ? "#b42318" : isCancelled ? "#a16207" : "#0f766e";
          return (
            <rect
              key={item.request_id}
              x={x}
              y={y}
              width={barWidth}
              height={barHeight}
              rx={2}
              fill={fill}
            >
              <title>{`${item.model || "(missing)"} | HTTP ${item.status_code} | ${formatMs(item.duration_ms)}${item.tokens_per_second ? ` | ${formatTps(item.tokens_per_second)}` : ""}`}</title>
            </rect>
          );
        })}
      </svg>
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono text-[#5a606b]">
        <span>Oldest ({series.length} requests)</span>
        <span>Peak: {formatMs(maxMs)}</span>
      </div>
    </div>
  );
}

export function MonitoringPage() {
  const [metrics, setMetrics] = useState<SystemMetrics | null>(null);
  const [loading, setLoading] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [showHostResources, setShowHostResources] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadMetrics = useCallback(async () => {
    setLoading(true);
    try {
      const next = await fetchSystemMetrics(50);
      setMetrics(next);
      setLastUpdated(new Date().toLocaleTimeString());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load metrics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMetrics();
  }, [loadMetrics]);

  useEffect(() => {
    if (!autoRefresh) {
      return;
    }
    const timer = setInterval(() => {
      void loadMetrics();
    }, 5000);
    return () => clearInterval(timer);
  }, [autoRefresh, loadMetrics]);

  const summary = metrics?.summary ?? null;
  const host = metrics?.host ?? null;
  const hasLocalActive = Boolean(
    metrics?.runtimes.some(
      (rt) =>
        rt.type === "llama.cpp" &&
        rt.model_name !== null &&
        ["starting", "loading", "ready", "unhealthy"].includes(rt.status),
    ),
  );
  const showHostCard = hasLocalActive || showHostResources;

  return (
    <div className="space-y-6">
      <header className="border-b border-[#e2dfd7] pb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#16181d]">Monitoring</h1>
          <p className="mt-1 text-sm text-[#5a606b]">
            Local inference throughput, latency, error rate, and host resource usage. Request
            metadata stays in memory only with no prompt content retained.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            aria-pressed={autoRefresh}
            onClick={() => setAutoRefresh((prev) => !prev)}
            className={`rounded border px-3 py-1.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e] ${
              autoRefresh
                ? "border-[#0f766e] bg-[#eef7f5] text-[#0f766e]"
                : "border-[#d6d2c9] bg-white text-[#424852] hover:bg-[#f2f0ea]"
            }`}
          >
            {autoRefresh ? "Auto-refresh: On (5s)" : "Auto-refresh: Off"}
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() => void loadMetrics()}
            className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
          >
            {loading ? "Refreshing..." : "Refresh metrics"}
          </button>
          {lastUpdated ? (
            <span className="font-mono text-xs text-[#5a606b]">Updated {lastUpdated}</span>
          ) : null}
        </div>
      </header>

      {error ? (
        <div
          role="alert"
          className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-4 py-3 text-sm text-[#8a2318]"
        >
          {error}
        </div>
      ) : null}

      {!metrics || !summary || !host ? (
        <p className="text-sm text-[#5a606b]">Loading local metrics...</p>
      ) : (
        <>
          <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <article className="rounded border border-[#e2dfd7] bg-white p-4">
              <p className="text-xs text-[#5a606b]">Gateway Requests</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-[#16181d]">
                {summary.total_requests}
              </p>
              <p className="mt-1 text-xs text-[#5a606b]">
                {summary.active_requests ?? 0} in flight | {summary.success_count} ok |{" "}
                {summary.error_count} errors
                {summary.cancelled_count > 0 ? ` | ${summary.cancelled_count} cancelled` : ""}
              </p>
            </article>

            <article className="rounded border border-[#e2dfd7] bg-white p-4">
              <p className="text-xs text-[#5a606b]">Error Rate</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-[#16181d]">
                {summary.error_rate_percent.toFixed(1)}%
              </p>
              <p className="mt-1 text-xs text-[#5a606b]">
                Window: last {summary.window_size ?? 200} requests
              </p>
            </article>

            <article className="rounded border border-[#e2dfd7] bg-white p-4">
              <p className="text-xs text-[#5a606b]">Avg / P95 Latency</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-[#16181d]">
                {formatMs(summary.avg_duration_ms)}
              </p>
              <p className="mt-1 text-xs text-[#5a606b]">
                P95: {formatMs(summary.p95_duration_ms)}
              </p>
            </article>

            <article className="rounded border border-[#e2dfd7] bg-white p-4">
              <div className="flex items-center gap-1.5">
                <p className="text-xs text-[#5a606b]">Avg TTFT (SSE)</p>
                <InfoTip
                  label="Avg TTFT"
                  text="Time to First Token: how long a streamed request waits before the first token arrives."
                />
              </div>
              <p className="mt-1 font-mono text-2xl font-semibold text-[#16181d]">
                {formatMs(summary.avg_ttft_ms)}
              </p>
              <p className="mt-1 text-xs text-[#5a606b]">Time to first streamed token</p>
            </article>

            <article className="rounded border border-[#e2dfd7] bg-white p-4">
              <p className="text-xs text-[#5a606b]">Avg Output Speed</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-[#16181d]">
                {formatTps(summary.avg_tokens_per_second)}
              </p>
              <p className="mt-1 text-xs text-[#5a606b]">From upstream timings / usage</p>
            </article>

            <article className="rounded border border-[#e2dfd7] bg-white p-4">
              <p className="text-xs text-[#5a606b]">Tokens Processed</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-[#16181d]">
                {(summary.total_prompt_tokens + summary.total_completion_tokens).toLocaleString()}
              </p>
              <p className="mt-1 text-xs text-[#5a606b]">
                {summary.total_prompt_tokens.toLocaleString()} in |{" "}
                {summary.total_completion_tokens.toLocaleString()} out
              </p>
            </article>
          </section>

          <section className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <article
              className={`${
                showHostCard ? "lg:col-span-2" : "lg:col-span-3"
              } rounded border border-[#e2dfd7] bg-white p-5 space-y-3`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-[#16181d]">Recent Request Latency</h2>
                <div className="flex items-center gap-3">
                  <span className="font-mono text-xs text-[#5a606b]">
                    Uptime {formatUptime(metrics.uptime_seconds)}
                  </span>
                  {!hasLocalActive ? (
                    <button
                      type="button"
                      aria-expanded={showHostCard}
                      onClick={() => setShowHostResources((prev) => !prev)}
                      className="rounded border border-[#d6d2c9] bg-white px-2.5 py-1 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                    >
                      {showHostResources ? "Hide local resources" : "Show local resources"}
                    </button>
                  ) : null}
                </div>
              </div>
              <LatencyBars requests={metrics.requests} />
            </article>

            {showHostCard ? (
              <article className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4">
              <h2 className="text-sm font-semibold text-[#16181d]">Host Resources</h2>
              <div className="space-y-3 text-xs">
                <div className="space-y-1">
                  <div className="flex justify-between">
                    <span className="text-[#5a606b]">CPU Utilization</span>
                    <span className="font-mono text-[#16181d]">{host.cpu_percent.toFixed(1)}%</span>
                  </div>
                  <div className="h-2 rounded bg-[#efede7] overflow-hidden">
                    <div
                      className="h-full bg-[#0f766e]"
                      style={{ width: `${Math.min(100, Math.max(0, host.cpu_percent))}%` }}
                    />
                  </div>
                </div>

                <div className="space-y-1">
                  <div className="flex justify-between">
                    <span className="text-[#5a606b]">System RAM</span>
                    <span className="font-mono text-[#16181d]">
                      {host.memory_used_percent.toFixed(1)}%
                    </span>
                  </div>
                  <div className="h-2 rounded bg-[#efede7] overflow-hidden">
                    <div
                      className="h-full bg-[#0f766e]"
                      style={{ width: `${Math.min(100, Math.max(0, host.memory_used_percent))}%` }}
                    />
                  </div>
                  <p className="font-mono text-[11px] text-[#5a606b]">
                    {formatBytes(host.memory_used_bytes)} / {formatBytes(host.memory_total_bytes)}
                  </p>
                </div>

                {host.gpus.map((gpu) => {
                  const total = gpu.vram_total_mb ?? 0;
                  const used = gpu.vram_used_mb ?? 0;
                  const pct = total > 0 ? Math.min(100, (used / total) * 100) : 0;
                  return (
                    <div key={`${gpu.vendor}-${gpu.name}`} className="space-y-1 border-t border-[#f0ede6] pt-2">
                      <div className="flex justify-between gap-2">
                        <span className="text-[#5a606b] truncate" title={gpu.name}>
                          {gpu.name}
                        </span>
                        <span className="font-mono text-[#16181d] shrink-0">
                          {total > 0 ? `${pct.toFixed(0)}%` : "N/A"}
                        </span>
                      </div>
                      {total > 0 ? (
                        <>
                          <div className="h-2 rounded bg-[#efede7] overflow-hidden">
                            <div className="h-full bg-[#0f766e]" style={{ width: `${pct}%` }} />
                          </div>
                          <p className="font-mono text-[11px] text-[#5a606b]">
                            {used} MiB / {total} MiB VRAM
                          </p>
                        </>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </article>
            ) : null}
          </section>

          <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <article className="rounded border border-[#e2dfd7] bg-white overflow-hidden">
              <div className="px-5 py-3 border-b border-[#e2dfd7]">
                <h2 className="text-sm font-semibold text-[#16181d]">By Gateway Model</h2>
              </div>
              {summary.by_model.length === 0 ? (
                <p className="p-5 text-sm text-[#5a606b]">No gateway traffic recorded yet.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[#e2dfd7] bg-[#faf9f6] text-[#5a606b]">
                      <tr>
                        <th className="px-4 py-2 font-medium">Model</th>
                        <th className="px-4 py-2 font-medium">Req</th>
                        <th className="px-4 py-2 font-medium">Err</th>
                        <th className="px-4 py-2 font-medium">Avg</th>
                        <th className="px-4 py-2 font-medium">TTFT</th>
                        <th className="px-4 py-2 font-medium">Speed</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#efede7] font-mono">
                      {summary.by_model.map((row) => (
                        <tr key={row.model}>
                          <td className="px-4 py-2 text-[#16181d]">{row.model}</td>
                          <td className="px-4 py-2">{row.requests}</td>
                          <td className="px-4 py-2">{row.errors}</td>
                          <td className="px-4 py-2">{formatMs(row.avg_duration_ms)}</td>
                          <td className="px-4 py-2">{formatMs(row.avg_ttft_ms)}</td>
                          <td className="px-4 py-2">{formatTps(row.avg_tokens_per_second)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </article>

            <article className="rounded border border-[#e2dfd7] bg-white overflow-hidden">
              <div className="px-5 py-3 border-b border-[#e2dfd7]">
                <h2 className="text-sm font-semibold text-[#16181d]">By Runtime Backend</h2>
              </div>
              {summary.by_backend.length === 0 ? (
                <p className="p-5 text-sm text-[#5a606b]">No backend traffic recorded yet.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[#e2dfd7] bg-[#faf9f6] text-[#5a606b]">
                      <tr>
                        <th className="px-4 py-2 font-medium">Backend</th>
                        <th className="px-4 py-2 font-medium">Req</th>
                        <th className="px-4 py-2 font-medium">Err</th>
                        <th className="px-4 py-2 font-medium">Avg</th>
                        <th className="px-4 py-2 font-medium">Speed</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#efede7] font-mono">
                      {summary.by_backend.map((row) => (
                        <tr key={row.backend_type}>
                          <td className="px-4 py-2 text-[#16181d]">{row.backend_type}</td>
                          <td className="px-4 py-2">{row.requests}</td>
                          <td className="px-4 py-2">{row.errors}</td>
                          <td className="px-4 py-2">{formatMs(row.avg_duration_ms)}</td>
                          <td className="px-4 py-2">{formatTps(row.avg_tokens_per_second)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </article>
          </section>

          <section className="rounded border border-[#e2dfd7] bg-white overflow-hidden">
            <div className="px-5 py-3 border-b border-[#e2dfd7]">
              <h2 className="text-sm font-semibold text-[#16181d]">
                Recent Requests ({metrics.requests.length})
              </h2>
            </div>
            {metrics.requests.length === 0 ? (
              <p className="p-5 text-sm text-[#5a606b]">
                No requests captured in the current session yet.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[#e2dfd7] bg-[#faf9f6] text-[#5a606b]">
                    <tr>
                      <th className="px-4 py-2 font-medium">Time</th>
                      <th className="px-4 py-2 font-medium">Model</th>
                      <th className="px-4 py-2 font-medium">Backend</th>
                      <th className="px-4 py-2 font-medium">Mode</th>
                      <th className="px-4 py-2 font-medium">Status</th>
                      <th className="px-4 py-2 font-medium">Latency</th>
                      <th className="px-4 py-2 font-medium">TTFT</th>
                      <th className="px-4 py-2 font-medium">Speed</th>
                      <th className="px-4 py-2 font-medium">Tokens</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#efede7] font-mono">
                    {metrics.requests.slice(0, 25).map((req) => (
                      <tr key={req.request_id}>
                        <td className="px-4 py-2 text-[#5a606b]">
                          {new Date(req.timestamp).toLocaleTimeString()}
                        </td>
                        <td className="px-4 py-2 text-[#16181d]">{req.model || "(missing)"}</td>
                        <td className="px-4 py-2 text-[#5a606b]">{req.backend_type}</td>
                        <td className="px-4 py-2 text-[#5a606b]">
                          {req.stream ? "SSE" : "JSON"}
                        </td>
                        <td
                          className={`px-4 py-2 ${
                            req.status_code >= 400 && req.status_code !== 499
                              ? "text-[#9f2d20]"
                              : req.status_code === 499
                                ? "text-[#854d0e]"
                                : "text-[#0f766e]"
                          }`}
                        >
                          {req.status_code}
                        </td>
                        <td className="px-4 py-2">{formatMs(req.duration_ms)}</td>
                        <td className="px-4 py-2">{formatMs(req.ttft_ms)}</td>
                        <td className="px-4 py-2">{formatTps(req.tokens_per_second)}</td>
                        <td className="px-4 py-2">
                          {req.prompt_tokens !== null &&
                          req.prompt_tokens !== undefined &&
                          req.completion_tokens !== null &&
                          req.completion_tokens !== undefined
                            ? `${req.prompt_tokens}/${req.completion_tokens}`
                            : "N/A"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
