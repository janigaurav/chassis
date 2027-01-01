import { useCallback, useEffect, useRef, useState } from "react";
import { fetchRuntimeLogs, fetchSystemLogs } from "../services/api";
import type { LogsResponse, RuntimeItem } from "../types/system";

interface LogsPageProps {
  runtimes: RuntimeItem[];
}

export function LogsPage({ runtimes }: LogsPageProps) {
  const defaultRuntime = runtimes.find((rt) => rt.type === "llama.cpp") ?? runtimes[0] ?? null;
  const [selectedRuntimeId, setSelectedRuntimeId] = useState<string>(defaultRuntime?.id ?? "");
  const [source, setSource] = useState<"runtime" | "system">("runtime");
  const [logs, setLogs] = useState<LogsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestSeqRef = useRef(0);

  useEffect(() => {
    if (runtimes.length === 0) {
      if (selectedRuntimeId) {
        setSelectedRuntimeId("");
      }
      return;
    }
    if (!selectedRuntimeId || !runtimes.some((rt) => rt.id === selectedRuntimeId)) {
      const preferred = runtimes.find((rt) => rt.type === "llama.cpp") ?? runtimes[0];
      setSelectedRuntimeId(preferred.id);
    }
  }, [runtimes, selectedRuntimeId]);

  const activeRuntime = runtimes.find((rt) => rt.id === selectedRuntimeId) ?? defaultRuntime;

  const loadLogs = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      if (source === "runtime") {
        if (!activeRuntime) {
          if (seq === requestSeqRef.current) {
            setLogs(null);
            setError(
              "No runtime discovered yet. Run Re-detect on Runtimes or switch to Control Plane Logs.",
            );
          }
          return;
        }
        const res = await fetchRuntimeLogs(activeRuntime.id, 150);
        if (seq === requestSeqRef.current) {
          setLogs(res);
        }
      } else {
        const res = await fetchSystemLogs(150);
        if (seq === requestSeqRef.current) {
          setLogs(res);
        }
      }
      if (seq === requestSeqRef.current) {
        setLastUpdated(new Date().toLocaleTimeString());
      }
    } catch (err) {
      if (seq === requestSeqRef.current) {
        setLogs(null);
        setError(err instanceof Error ? err.message : "No logs available yet.");
      }
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [source, activeRuntime]);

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

        <div className="flex flex-wrap items-center gap-2">
          {source === "runtime" && runtimes.length > 1 ? (
            <select
              aria-label="Select runtime for logs"
              value={activeRuntime?.id ?? ""}
              onChange={(e) => setSelectedRuntimeId(e.target.value)}
              className="rounded border border-[#d6d2c9] bg-white px-2.5 py-1.5 text-xs text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
            >
              {runtimes.map((rt) => (
                <option key={rt.id} value={rt.id}>
                  {rt.name} ({rt.type})
                </option>
              ))}
            </select>
          ) : null}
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
