import { useCallback, useEffect, useState } from "react";
import { fetchRuntimeLogs, fetchSystemLogs } from "../services/api";
import type { LogsResponse, RuntimeItem } from "../types/system";

interface LogsPageProps {
  runtimes: RuntimeItem[];
}

export function LogsPage({ runtimes }: LogsPageProps) {
  const llama = runtimes.find((rt) => rt.type === "llama.cpp") ?? runtimes[0] ?? null;
  const [source, setSource] = useState<"runtime" | "system">("runtime");
  const [logs, setLogs] = useState<LogsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (source === "runtime") {
        if (!llama) {
          setLogs(null);
          setError("No runtime discovered yet. Run Re-detect on Runtimes or switch to Control Plane Logs.");
          return;
        }
        setLogs(await fetchRuntimeLogs(llama.id, 150));
      } else {
        setLogs(await fetchSystemLogs(150));
      }
      setLastUpdated(new Date().toLocaleTimeString());
    } catch (err) {
      setLogs(null);
      setError(err instanceof Error ? err.message : "No logs available yet.");
    } finally {
      setLoading(false);
    }
  }, [source, llama]);

  useEffect(() => {
    void loadLogs();
  }, [loadLogs]);

  return (
    <div className="space-y-6">
      <header className="border-b border-[#e2dfd7] pb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#16181d]">Logs</h1>
          <p className="mt-1 text-sm text-[#5a606b]">
            Inspect managed llama-server output and local control plane events.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            aria-pressed={source === "runtime"}
            onClick={() => setSource("runtime")}
            className={`rounded border px-3 py-1.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e] ${
              source === "runtime"
                ? "border-[#0f766e] bg-[#eef7f5] text-[#0f766e]"
                : "border-[#d6d2c9] bg-white text-[#424852]"
            }`}
          >
            Runtime Logs
          </button>
          <button
            type="button"
            aria-pressed={source === "system"}
            onClick={() => setSource("system")}
            className={`rounded border px-3 py-1.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e] ${
              source === "system"
                ? "border-[#0f766e] bg-[#eef7f5] text-[#0f766e]"
                : "border-[#d6d2c9] bg-white text-[#424852]"
            }`}
          >
            Control Plane Logs
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() => void loadLogs()}
            className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
          >
            {loading ? "Refreshing..." : "Refresh"}
          </button>
          {lastUpdated ? (
            <span className="font-mono text-xs text-[#666d78]">{lastUpdated}</span>
          ) : null}
        </div>
      </header>

      {error ? (
        <p
          role="alert"
          className="rounded border border-[#e2dfd7] bg-white p-4 text-sm text-[#5a606b]"
        >
          {error}
        </p>
      ) : null}

      {logs ? (
        <section className="rounded border border-[#e2dfd7] bg-white overflow-hidden">
          <div className="px-4 py-2.5 border-b border-[#e2dfd7] font-mono text-xs text-[#5a606b]">
            {logs.log_path}
          </div>
          <pre className="p-4 max-h-[520px] overflow-auto font-mono text-xs leading-5 text-[#16181d] bg-[#faf9f6]">
            {logs.lines.length > 0 ? logs.lines.join("\n") : "(empty log file)"}
          </pre>
        </section>
      ) : null}
    </div>
  );
}
