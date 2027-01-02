import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiHttpError,
  fetchRuntimeLogs,
  fetchSystemLogs,
  getRuntimeLogsStreamUrl,
  getSystemLogsStreamUrl,
  streamLogs,
} from "../services/api";
import type { LogsResponse, RuntimeItem } from "../types/system";

interface LogsPageProps {
  runtimes: RuntimeItem[];
}

const STREAM_INITIAL_LINES = 150;
const MAX_DISPLAY_LINES = 500;
const RECONNECT_DELAY_MS = 2000;
const AUTO_SCROLL_BOTTOM_THRESHOLD_PX = 24;

export function LogsPage({ runtimes }: LogsPageProps) {
  const defaultRuntime = runtimes.find((rt) => rt.type === "llama.cpp") ?? runtimes[0] ?? null;
  const [selectedRuntimeId, setSelectedRuntimeId] = useState<string>(defaultRuntime?.id ?? "");
  const [source, setSource] = useState<"runtime" | "system">("runtime");
  const [logs, setLogs] = useState<LogsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [live, setLive] = useState(true);
  const [followTail, setFollowTail] = useState(true);
  const [streamEpoch, setStreamEpoch] = useState(0);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestSeqRef = useRef(0);
  const lastSourceKeyRef = useRef<string>("");
  const logViewportRef = useRef<HTMLPreElement | null>(null);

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
  const activeRuntimeId = activeRuntime?.id ?? "";
  const sourceKey = source === "runtime" ? `runtime:${activeRuntimeId}` : "system";
  const hasTarget = source === "system" || Boolean(activeRuntimeId);

  const loadSnapshot = useCallback(async () => {
    if (source === "runtime" && !activeRuntimeId) {
      requestSeqRef.current += 1;
      setLoading(false);
      setLogs(null);
      setError(
        "No runtime discovered yet. Run Re-detect on Runtimes or switch to Control Plane Logs.",
      );
      return;
    }

    const seq = ++requestSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const res =
        source === "runtime"
          ? await fetchRuntimeLogs(activeRuntimeId, STREAM_INITIAL_LINES)
          : await fetchSystemLogs(STREAM_INITIAL_LINES);
      if (seq !== requestSeqRef.current) {
        return;
      }
      setLogs(res);
      setLastUpdated(new Date().toLocaleTimeString());
    } catch (err) {
      if (seq !== requestSeqRef.current) {
        return;
      }
      setLogs(null);
      setError(err instanceof Error ? err.message : "No logs available yet.");
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [source, activeRuntimeId]);

  useEffect(() => {
    if (lastSourceKeyRef.current !== sourceKey) {
      lastSourceKeyRef.current = sourceKey;
      setLogs(null);
      setError(null);
      setFollowTail(true);
    }
  }, [sourceKey]);

  useEffect(() => {
    if (!hasTarget) {
      setLoading(false);
      setLogs(null);
      setError(
        "No runtime discovered yet. Run Re-detect on Runtimes or switch to Control Plane Logs.",
      );
      return;
    }

    if (!live) {
      return;
    }

    const controller = new AbortController();
    const seq = ++requestSeqRef.current;
    let reconnectTimer: number | null = null;
    const streamUrl =
      source === "runtime"
        ? getRuntimeLogsStreamUrl(activeRuntimeId, STREAM_INITIAL_LINES)
        : getSystemLogsStreamUrl(STREAM_INITIAL_LINES);

    const connect = async () => {
      if (controller.signal.aborted || seq !== requestSeqRef.current) {
        return;
      }
      setLoading(true);
      try {
        await streamLogs(streamUrl, controller.signal, (event) => {
          if (controller.signal.aborted || seq !== requestSeqRef.current) {
            return;
          }
          setLoading(false);
          setError(null);
          setLastUpdated(new Date().toLocaleTimeString());

          if (event.type === "snapshot") {
            setLogs({
              ...event.payload,
              lines: event.payload.lines.slice(-MAX_DISPLAY_LINES),
            });
            return;
          }

          if (event.payload.lines.length > 0) {
            setLogs((prev) => {
              if (!prev || prev.log_path !== event.payload.log_path) {
                return {
                  ...event.payload,
                  lines: event.payload.lines.slice(-MAX_DISPLAY_LINES),
                };
              }
              return {
                ...event.payload,
                lines: [...prev.lines, ...event.payload.lines].slice(-MAX_DISPLAY_LINES),
              };
            });
          }
        });

        if (!controller.signal.aborted && seq === requestSeqRef.current) {
          reconnectTimer = window.setTimeout(() => {
            void connect();
          }, RECONNECT_DELAY_MS);
        }
      } catch (err) {
        if (controller.signal.aborted || seq !== requestSeqRef.current) {
          return;
        }
        setLoading(false);
        setError(err instanceof Error ? err.message : "No logs available yet.");
        if (err instanceof ApiHttpError && err.status === 404) {
          setLogs(null);
          return;
        }
        reconnectTimer = window.setTimeout(() => {
          void connect();
        }, RECONNECT_DELAY_MS);
      }
    };

    void connect();

    return () => {
      controller.abort();
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
      }
    };
  }, [hasTarget, live, source, activeRuntimeId, streamEpoch]);

  useEffect(() => {
    if (!followTail || !logs) {
      return;
    }
    const el = logViewportRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [followTail, logs]);

  function handleLogScroll() {
    const el = logViewportRef.current;
    if (!el) {
      return;
    }
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    const atBottom = distanceFromBottom <= AUTO_SCROLL_BOTTOM_THRESHOLD_PX;
    setFollowTail((prev) => (prev === atBottom ? prev : atBottom));
  }

  function handleRefresh() {
    if (live) {
      setStreamEpoch((prev) => prev + 1);
    } else {
      void loadSnapshot();
    }
  }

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
              className="w-full sm:w-auto max-w-full rounded border border-[#d6d2c9] bg-white px-2.5 py-2 sm:py-1.5 text-xs text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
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
            aria-pressed={live}
            onClick={() => setLive((prev) => !prev)}
            className={`rounded border px-3 py-1.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e] ${
              live
                ? "border-[#0f766e] bg-[#eef7f5] text-[#0f766e]"
                : "border-[#d6d2c9] bg-white text-[#424852] hover:bg-[#f2f0ea]"
            }`}
          >
            {live ? "Live: On" : "Live: Off"}
          </button>
          <button
            type="button"
            aria-pressed={followTail}
            onClick={() => setFollowTail((prev) => !prev)}
            className={`rounded border px-3 py-1.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e] ${
              followTail
                ? "border-[#0f766e] bg-[#eef7f5] text-[#0f766e]"
                : "border-[#d6d2c9] bg-white text-[#424852] hover:bg-[#f2f0ea]"
            }`}
          >
            {followTail ? "Follow: On" : "Follow: Off"}
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={handleRefresh}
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
          <pre
            ref={logViewportRef}
            onScroll={handleLogScroll}
            className="p-4 max-h-[65vh] md:max-h-[520px] overflow-auto font-mono text-xs leading-5 text-[#16181d] bg-[#faf9f6]"
          >
            {logs.lines.length > 0 ? logs.lines.join("\n") : "(empty log file)"}
          </pre>
        </section>
      ) : null}
    </div>
  );
}
