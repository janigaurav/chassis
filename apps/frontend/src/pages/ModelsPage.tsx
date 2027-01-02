import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { InfoTip } from "../components/InfoTip";
import {
  cancelModelDownload,
  deleteModel,
  fetchDownloads,
  fetchHfRepoFiles,
  importModels,
  importPresets,
  resumeModelDownload,
  searchHfModels,
  startModelDownload,
} from "../services/api";
import type {
  DownloadJobItem,
  HfModelSearchItem,
  HfRepoFilesResponse,
  ModelItem,
} from "../types/system";
import { formatBytes } from "../utils/format";

interface ModelsPageProps {
  models: ModelItem[];
  defaultModelsDir: string;
  defaultPresetsFile: string;
  onRefresh: () => void;
  onLoadModel: (modelId: string) => void;
}

const ACTIVE_JOB_STATUSES = new Set(["queued", "downloading"]);
const TOAST_DURATION_MS = 10_000;
const MAX_VISIBLE_TOASTS = 4;

interface ModelToastItem {
  id: string;
  title: string;
  detail: string;
  variant: "success" | "error";
}

function isWindowActive(): boolean {
  if (typeof document === "undefined") {
    return true;
  }
  const visible = document.visibilityState !== "hidden";
  const focused = typeof document.hasFocus === "function" ? document.hasFocus() : true;
  return visible && focused;
}

function normalizePathForCompare(raw: string): string {
  const replaced = raw.replace(/\\/g, "/").replace(/\/+$/, "");
  return /^[a-z]:\//i.test(replaced) ? replaced.toLowerCase() : replaced;
}

function isInsideDirectory(filePath: string | null, dirPath: string): boolean {
  if (!filePath || !dirPath) {
    return false;
  }
  const fileNorm = normalizePathForCompare(filePath);
  const dirNorm = normalizePathForCompare(dirPath);
  return fileNorm.startsWith(`${dirNorm}/`);
}

export function ModelsPage({
  models,
  defaultModelsDir,
  defaultPresetsFile,
  onRefresh,
  onLoadModel,
}: ModelsPageProps) {
  const [importPath, setImportPath] = useState(defaultModelsDir || "models");
  const [pathEdited, setPathEdited] = useState(false);
  const [presetsPath, setPresetsPath] = useState(defaultPresetsFile || "");
  const [presetsEdited, setPresetsEdited] = useState(false);
  const [recursive, setRecursive] = useState(true);
  const [busy, setBusy] = useState(false);
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const [hfQuery, setHfQuery] = useState("");
  const [hfToken, setHfToken] = useState("");
  const [hfSearching, setHfSearching] = useState(false);
  const [hfResults, setHfResults] = useState<HfModelSearchItem[]>([]);
  const [hfSearched, setHfSearched] = useState(false);
  const [hfSearchFailed, setHfSearchFailed] = useState(false);
  const [expandedRepo, setExpandedRepo] = useState<string | null>(null);
  const [repoFilesMap, setRepoFilesMap] = useState<Record<string, HfRepoFilesResponse>>({});
  const [repoLoading, setRepoLoading] = useState<string | null>(null);
  const [downloadingKey, setDownloadingKey] = useState<string | null>(null);

  const [downloads, setDownloads] = useState<DownloadJobItem[]>([]);
  const [jobActionId, setJobActionId] = useState<string | null>(null);
  const [toasts, setToasts] = useState<ModelToastItem[]>([]);
  const [windowActive, setWindowActive] = useState<boolean>(() => isWindowActive());
  const prevActiveIdsRef = useRef<Set<string>>(new Set());
  const toastRemainingRef = useRef<Map<string, number>>(new Map());

  useEffect(() => {
    if (!pathEdited && defaultModelsDir) {
      setImportPath(defaultModelsDir);
    }
  }, [defaultModelsDir, pathEdited]);

  useEffect(() => {
    if (!presetsEdited && defaultPresetsFile) {
      setPresetsPath(defaultPresetsFile);
    }
  }, [defaultPresetsFile, presetsEdited]);

  useEffect(() => {
    const syncWindowState = () => {
      setWindowActive(isWindowActive());
    };
    window.addEventListener("focus", syncWindowState);
    window.addEventListener("blur", syncWindowState);
    document.addEventListener("visibilitychange", syncWindowState);
    return () => {
      window.removeEventListener("focus", syncWindowState);
      window.removeEventListener("blur", syncWindowState);
      document.removeEventListener("visibilitychange", syncWindowState);
    };
  }, []);

  const toastIdsKey = toasts.map((t) => t.id).join(",");

  useEffect(() => {
    if (!windowActive || toasts.length === 0) {
      return;
    }

    let minRemaining = TOAST_DURATION_MS;
    for (const toast of toasts) {
      const rem = toastRemainingRef.current.get(toast.id) ?? TOAST_DURATION_MS;
      if (rem < minRemaining) {
        minRemaining = rem;
      }
    }

    if (minRemaining <= 0) {
      setToasts((prev) =>
        prev.filter((t) => (toastRemainingRef.current.get(t.id) ?? 0) > 0),
      );
      return;
    }

    const startedAt = Date.now();
    const timer = window.setTimeout(() => {
      const elapsed = Math.max(0, Date.now() - startedAt);
      const expiredIds = new Set<string>();
      for (const toast of toasts) {
        const current = toastRemainingRef.current.get(toast.id) ?? TOAST_DURATION_MS;
        const nextRemaining = current - elapsed;
        if (nextRemaining <= 15) {
          toastRemainingRef.current.delete(toast.id);
          expiredIds.add(toast.id);
        } else {
          toastRemainingRef.current.set(toast.id, nextRemaining);
        }
      }
      if (expiredIds.size > 0) {
        setToasts((prev) => prev.filter((t) => !expiredIds.has(t.id)));
      }
    }, minRemaining);

    return () => {
      window.clearTimeout(timer);
      const elapsed = Math.max(0, Date.now() - startedAt);
      for (const toast of toasts) {
        const current = toastRemainingRef.current.get(toast.id);
        if (current !== undefined) {
          toastRemainingRef.current.set(toast.id, Math.max(0, current - elapsed));
        }
      }
    };
  }, [windowActive, toastIdsKey]);

  const pushToast = useCallback((toast: ModelToastItem) => {
    toastRemainingRef.current.set(toast.id, TOAST_DURATION_MS);
    setToasts((prev) => {
      const next = [...prev.filter((item) => item.id !== toast.id), toast];
      if (next.length > MAX_VISIBLE_TOASTS) {
        const evicted = next.slice(0, next.length - MAX_VISIBLE_TOASTS);
        for (const item of evicted) {
          toastRemainingRef.current.delete(item.id);
        }
        return next.slice(-MAX_VISIBLE_TOASTS);
      }
      return next;
    });
  }, []);

  function dismissToast(toastId: string) {
    toastRemainingRef.current.delete(toastId);
    setToasts((prev) => prev.filter((item) => item.id !== toastId));
  }

  const loadDownloads = useCallback(async () => {
    try {
      const res = await fetchDownloads();
      const nextJobs = res.downloads ?? [];
      setDownloads(nextJobs);

      const nextActive = new Set(
        nextJobs.filter((j) => ACTIVE_JOB_STATUSES.has(j.status)).map((j) => j.id),
      );
      const finishedJobs = nextJobs.filter(
        (j) => prevActiveIdsRef.current.has(j.id) && j.status === "completed",
      );
      const failedJobs = nextJobs.filter(
        (j) => prevActiveIdsRef.current.has(j.id) && j.status === "failed",
      );
      prevActiveIdsRef.current = nextActive;
      for (const finished of finishedJobs) {
        pushToast({
          id: finished.id,
          title: "Download complete",
          detail: finished.filename ?? finished.model_name,
          variant: "success",
        });
      }
      for (const failed of failedJobs) {
        const label = failed.filename ?? failed.model_name;
        pushToast({
          id: `${failed.id}-failed`,
          title: "Download failed",
          detail: failed.error ? `${label}: ${failed.error}` : label,
          variant: "error",
        });
      }
      if (finishedJobs.length > 0) {
        onRefresh();
      }
    } catch {
      // Keep local view usable when download polling briefly fails.
    }
  }, [onRefresh, pushToast]);

  useEffect(() => {
    void loadDownloads();
  }, [loadDownloads]);

  const hasActiveDownloads = downloads.some((job) => ACTIVE_JOB_STATUSES.has(job.status));

  useEffect(() => {
    if (!hasActiveDownloads) {
      return;
    }
    const timer = window.setInterval(() => {
      void loadDownloads();
    }, 1500);
    return () => window.clearInterval(timer);
  }, [hasActiveDownloads, loadDownloads]);

  async function handleImport(event: FormEvent) {
    event.preventDefault();

    const targetPath = importPath.trim() || defaultModelsDir || undefined;
    setBusy(true);
    try {
      const res = await importModels(targetPath, recursive);
      const presetNote = res.presets
        ? ` and matched ${res.presets.models_matched} models from models.ini (${res.presets.presets_imported} presets)`
        : "";
      pushToast({
        id: `import-ok-${Date.now()}`,
        title: "Import complete",
        detail: `Imported ${res.imported_count} GGUF model(s)${presetNote}.`,
        variant: "success",
      });
      onRefresh();
    } catch (err) {
      pushToast({
        id: `import-err-${Date.now()}`,
        title: "Import failed",
        detail: err instanceof Error ? err.message : "Failed to import models.",
        variant: "error",
      });
    } finally {
      setBusy(false);
    }
  }

  async function handleImportPresets(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const res = await importPresets(presetsPath.trim() || undefined);
      pushToast({
        id: `presets-ok-${Date.now()}`,
        title: "Presets synced",
        detail: `Loaded ${res.presets_imported} presets from models.ini (matched ${res.models_matched} models).`,
        variant: "success",
      });
      onRefresh();
    } catch (err) {
      pushToast({
        id: `presets-err-${Date.now()}`,
        title: "Preset sync failed",
        detail: err instanceof Error ? err.message : "Failed to import models.ini.",
        variant: "error",
      });
    } finally {
      setBusy(false);
    }
  }

  async function handleRemove(modelId: string, modelName: string, deleteFile = false) {
    setRemovingId(modelId);
    try {
      await deleteModel(modelId, deleteFile);
      setConfirmDeleteId((cur) => (cur === modelId ? null : cur));
      pushToast({
        id: `model-removed-${modelId}-${Date.now()}`,
        title: deleteFile ? `Deletion complete (${modelName})` : `Model removed (${modelName})`,
        detail: deleteFile
          ? "Model and file deleted from disk."
          : "Model removed from registry (file on disk kept intact).",
        variant: "success",
      });
      onRefresh();
      if (deleteFile) {
        await loadDownloads();
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : "Failed to remove model.";
      setConfirmDeleteId((cur) => (cur === modelId ? null : cur));
      pushToast({
        id: `model-remove-error-${modelId}`,
        title: `Deletion failed (${modelName})`,
        detail: message,
        variant: "error",
      });
    } finally {
      setRemovingId(null);
    }
  }

  async function handleHfSearch(event: FormEvent) {
    event.preventDefault();
    const query = hfQuery.trim();
    if (!query) {
      setHfSearchFailed(true);
      pushToast({
        id: "hf-search-empty",
        title: "Search failed",
        detail: "Enter a model name or repository query.",
        variant: "error",
      });
      return;
    }
    setHfSearching(true);
    setHfSearched(true);
    setHfSearchFailed(false);
    setExpandedRepo(null);
    try {
      const res = await searchHfModels(query, 12, hfToken);
      setHfResults(res.results);
    } catch (err) {
      setHfSearchFailed(true);
      pushToast({
        id: `hf-search-err-${Date.now()}`,
        title: "Search failed",
        detail: err instanceof Error ? err.message : "Hugging Face search failed.",
        variant: "error",
      });
    } finally {
      setHfSearching(false);
    }
  }

  async function handleToggleRepoFiles(repoId: string) {
    if (expandedRepo === repoId) {
      setExpandedRepo(null);
      return;
    }
    setExpandedRepo(repoId);
    const cacheKey = `${repoId}::${hfToken.trim()}`;
    if (repoFilesMap[cacheKey]) {
      return;
    }
    setRepoLoading(repoId);
    try {
      const res = await fetchHfRepoFiles(repoId, hfToken);
      setRepoFilesMap((prev) => ({
        ...prev,
        [repoId]: res,
        [cacheKey]: res,
      }));
    } catch (err) {
      pushToast({
        id: `hf-files-err-${repoId}-${Date.now()}`,
        title: "Failed to load files",
        detail: err instanceof Error ? err.message : "Failed to load repository files.",
        variant: "error",
      });
      setExpandedRepo(null);
    } finally {
      setRepoLoading(null);
    }
  }

  async function handleStartDownload(
    repoId: string,
    filename: string,
    sizeBytes: number | null,
    license: string | null,
  ) {
    const key = `${repoId}:${filename}`;
    setDownloadingKey(key);
    try {
      const res = await startModelDownload({
        repo_id: repoId,
        filename,
        size_bytes: sizeBytes,
        license,
        hf_token: hfToken,
      });
      if (res.already_exists) {
        pushToast({
          id: `dl-exists-${key}-${Date.now()}`,
          title: "Already downloaded",
          detail: `${filename} is already downloaded and registered.`,
          variant: "success",
        });
        onRefresh();
      } else {
        pushToast({
          id: `dl-start-${key}-${Date.now()}`,
          title: "Download started",
          detail: `Started download for ${filename}.`,
          variant: "success",
        });
      }
      await loadDownloads();
    } catch (err) {
      pushToast({
        id: `dl-start-err-${key}-${Date.now()}`,
        title: "Download failed",
        detail: err instanceof Error ? err.message : "Failed to start download.",
        variant: "error",
      });
    } finally {
      setDownloadingKey(null);
    }
  }

  async function handleResume(jobId: string) {
    setJobActionId(jobId);
    try {
      await resumeModelDownload(jobId, hfToken);
      pushToast({
        id: `dl-resume-${jobId}-${Date.now()}`,
        title: "Download resumed",
        detail: "Resumed download.",
        variant: "success",
      });
      await loadDownloads();
    } catch (err) {
      pushToast({
        id: `dl-resume-err-${jobId}-${Date.now()}`,
        title: "Resume failed",
        detail: err instanceof Error ? err.message : "Failed to resume download.",
        variant: "error",
      });
    } finally {
      setJobActionId(null);
    }
  }

  async function handleCancel(jobId: string, deletePartial = false, remove = false) {
    setJobActionId(jobId);
    try {
      await cancelModelDownload(jobId, deletePartial, remove);
      pushToast({
        id: `dl-cancel-${jobId}-${Date.now()}`,
        title: remove
          ? "Download removed"
          : deletePartial
            ? "Download discarded"
            : "Download paused",
        detail: remove
          ? "Removed download entry."
          : deletePartial
            ? "Download cancelled and partial file removed."
            : "Download paused.",
        variant: "success",
      });
      await loadDownloads();
      if (remove) {
        onRefresh();
      }
    } catch (err) {
      pushToast({
        id: `dl-cancel-err-${jobId}-${Date.now()}`,
        title: "Download update failed",
        detail: err instanceof Error ? err.message : "Failed to cancel download.",
        variant: "error",
      });
    } finally {
      setJobActionId(null);
    }
  }

  const visibleDownloads = downloads.filter((job) => job.status !== "completed");

  return (
    <div className="space-y-6">
      {toasts.length > 0 ? (
        <div
          aria-live="polite"
          className="pointer-events-none fixed top-4 left-4 right-4 sm:left-auto sm:w-96 z-50 flex flex-col gap-2"
        >
          {toasts.map((toast) => {
            const isError = toast.variant === "error";
            return (
              <div
                key={toast.id}
                role={isError ? "alert" : "status"}
                className={
                  isError
                    ? "pointer-events-auto flex items-start justify-between gap-3 rounded border border-[#f1b4ae] border-l-4 border-l-[#c83228] bg-[#fff1f0] px-4 py-3 text-sm text-[#8c1d18] shadow-md"
                    : "pointer-events-auto flex items-start justify-between gap-3 rounded border border-[#b9dfd6] border-l-4 border-l-[#0f766e] bg-[#eef7f5] px-4 py-3 text-sm text-[#0f766e] shadow-md"
                }
              >
                <div className="min-w-0">
                  <p className="font-medium">{toast.title}</p>
                  <p
                    className={`mt-0.5 text-xs break-words ${
                      isError ? "text-[#731c17]" : "font-mono break-all text-[#2d4a44]"
                    }`}
                  >
                    {toast.detail}
                  </p>
                </div>
                <button
                  type="button"
                  aria-label={`Dismiss notification ${toast.detail}`}
                  onClick={() => dismissToast(toast.id)}
                  className={
                    isError
                      ? "rounded border border-[#f1b4ae] bg-white px-2 py-1 text-xs font-medium text-[#8c1d18] hover:bg-[#ffe4e1] shrink-0 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#c83228]"
                      : "rounded border border-[#b9dfd6] bg-white px-2 py-1 text-xs font-medium text-[#0f766e] hover:bg-[#dfeeea] shrink-0 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                  }
                >
                  Dismiss
                </button>
              </div>
            );
          })}
        </div>
      ) : null}
      <header className="border-b border-[#e2dfd7] pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-[#16181d]">Models</h1>
        <p className="mt-1 text-sm text-[#5a606b]">
          Import local GGUF files or search and download quantized models from Hugging Face into
          your models folder.
        </p>
      </header>

      <div className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4">
        <form onSubmit={handleImport} className="space-y-1.5">
          <div className="flex flex-col md:flex-row gap-3 md:items-end">
            <div className="flex-1 min-w-0">
              <label htmlFor="gguf-import-path" className="block text-sm font-medium text-[#2d323b]">
                Local GGUF File or Folder
              </label>
              <input
                id="gguf-import-path"
                type="text"
                value={importPath}
                onChange={(e) => {
                  setPathEdited(true);
                  setImportPath(e.target.value);
                }}
                placeholder={defaultModelsDir || "models"}
                className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
              />
            </div>
            <label className="inline-flex items-center gap-2 text-sm text-[#424852] pb-2">
              <input
                type="checkbox"
                checked={recursive}
                onChange={(e) => setRecursive(e.target.checked)}
                className="h-4 w-4 accent-[#0f766e]"
              />
              Scan subfolders
            </label>
            <button
              type="submit"
              disabled={busy}
              className="rounded bg-[#0f766e] px-4 py-2 text-sm font-medium text-white hover:bg-[#0d625b] disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0f766e]"
            >
              {busy ? "Scanning..." : "Import GGUF"}
            </button>
          </div>
          <p className="text-xs text-[#5a606b]">
            Defaults to{" "}
            <span className="font-mono break-all">{defaultModelsDir || "models"}</span> if left
            blank.
          </p>
        </form>

        <form
          onSubmit={handleImportPresets}
          className="border-t border-[#f0ede6] pt-4 flex flex-col md:flex-row gap-3 md:items-end"
        >
          <div className="flex-1">
            <div className="flex items-center gap-1.5">
              <label htmlFor="models-ini-path" className="block text-xs font-medium text-[#424852]">
                llama.cpp Presets File (models.ini)
              </label>
              <InfoTip
                label="models.ini Presets"
                text="Optional llama.cpp config file storing per-model flags like context size, GPU layers, KV cache, and sampling defaults."
              />
            </div>
            <input
              id="models-ini-path"
              type="text"
              value={presetsPath}
              onChange={(e) => {
                setPresetsEdited(true);
                setPresetsPath(e.target.value);
              }}
              placeholder="./models/models.ini"
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-1.5 font-mono text-xs text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
            />
          </div>
          <button
            type="submit"
            disabled={busy}
            className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
          >
            Sync models.ini
          </button>
        </form>
      </div>

      <section className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4">
        <div>
          <h2 className="text-sm font-semibold text-[#16181d]">Download from Hugging Face</h2>
          <p className="mt-0.5 text-xs text-[#5a606b]">
            Searches GGUF repositories by download count. Check each model's license and disk
            requirements before downloading.
          </p>
        </div>

        <form onSubmit={handleHfSearch} className="flex flex-col md:flex-row gap-3 md:items-end">
          <div className="flex-1">
            <label htmlFor="hf-search-input" className="block text-xs font-medium text-[#424852]">
              Search Hugging Face GGUF Repos
            </label>
            <input
              id="hf-search-input"
              type="text"
              value={hfQuery}
              onChange={(e) => setHfQuery(e.target.value)}
              placeholder="e.g. qwen3 4b gguf"
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 text-sm text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
            />
          </div>
          <button
            type="submit"
            disabled={hfSearching}
            className="rounded border border-[#0f766e] bg-[#eef7f5] px-4 py-2 text-sm font-medium text-[#0f766e] hover:bg-[#dfeeea] disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0f766e]"
          >
            {hfSearching ? "Searching..." : "Search"}
          </button>
        </form>

        <details className="text-xs text-[#5a606b]">
          <summary className="cursor-pointer font-medium text-[#424852] hover:text-[#16181d]">
            Optional Hugging Face token (for gated models)
          </summary>
          <div className="mt-2 max-w-md">
            <input
              type="password"
              aria-label="Hugging Face token"
              value={hfToken}
              onChange={(e) => setHfToken(e.target.value)}
              placeholder="hf_... (sent only for this request, never stored)"
              className="w-full rounded border border-[#d6d2c9] bg-white px-3 py-1.5 font-mono text-xs text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
            />
          </div>
        </details>

        {hfSearched && hfResults.length === 0 && !hfSearching && !hfSearchFailed ? (
          <p className="text-sm text-[#5a606b]">No GGUF repositories matched that search.</p>
        ) : null}

        {hfResults.length > 0 ? (
          <div className="divide-y divide-[#efede7] rounded border border-[#e2dfd7]">
            {hfResults.map((repo) => {
              const isExpanded = expandedRepo === repo.id;
              const repoFiles = repoFilesMap[repo.id];
              return (
                <div key={repo.id} className="p-3 space-y-2">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-sm font-medium text-[#16181d] break-all">
                          {repo.id}
                        </span>
                        {repo.license ? (
                          <span className="rounded border border-[#d6d2c9] bg-[#f7f6f2] px-1.5 py-0.5 font-mono text-[11px] text-[#424852]">
                            {repo.license}
                          </span>
                        ) : null}
                        {repo.gated ? (
                          <span className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-1.5 py-0.5 font-mono text-[11px] text-[#9f2d20]">
                            gated
                          </span>
                        ) : null}
                      </div>
                      <p className="text-xs text-[#5a606b]">
                        {repo.downloads.toLocaleString()} downloads, {repo.likes.toLocaleString()}{" "}
                        likes
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleToggleRepoFiles(repo.id)}
                      className="rounded border border-[#d6d2c9] bg-white px-3 py-1 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] shrink-0 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                    >
                      {isExpanded ? "Hide files" : "View GGUF files"}
                    </button>
                  </div>

                  {isExpanded ? (
                    <div className="rounded border border-[#efede7] bg-[#f7f6f2] p-3 space-y-2">
                      {repoLoading === repo.id ? (
                        <p className="text-xs text-[#5a606b]">Loading file list...</p>
                      ) : repoFiles && repoFiles.files.length === 0 ? (
                        <p className="text-xs text-[#5a606b]">
                          No .gguf files found in this repository.
                        </p>
                      ) : repoFiles ? (
                        <>
                          <p className="text-[11px] text-[#5a606b]">
                            Free space in models folder: {formatBytes(repoFiles.disk.free_bytes)}
                          </p>
                          <div className="divide-y divide-[#e2dfd7]">
                            {repoFiles.files.map((file) => {
                              const dlKey = `${repo.id}:${file.filename}`;
                              const fileBasename = file.filename.split("/").pop() ?? file.filename;
                              const isQueuedOrActive = downloads.some(
                                (j) =>
                                  ACTIVE_JOB_STATUSES.has(j.status) &&
                                  j.repository === repo.id &&
                                  j.filename === fileBasename,
                              );
                              const isAlreadyDownloaded = models.some(
                                (m) =>
                                  m.repository === repo.id &&
                                  m.filename === fileBasename &&
                                  m.file_exists,
                              );
                              const insufficientSpace =
                                file.size_bytes !== null &&
                                repoFiles.disk.free_bytes < file.size_bytes + 64 * 1024 * 1024;
                              return (
                                <div
                                  key={file.filename}
                                  className="py-2 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                                >
                                  <div className="min-w-0 flex flex-wrap items-center gap-2">
                                    <span className="font-mono text-xs text-[#16181d] break-all">
                                      {file.filename}
                                    </span>
                                    {file.quantization ? (
                                      <span className="rounded border border-[#d6d2c9] bg-white px-1.5 py-0.5 font-mono text-[11px] text-[#424852]">
                                        {file.quantization}
                                      </span>
                                    ) : null}
                                    {file.parameters ? (
                                      <span className="rounded border border-[#d6d2c9] bg-white px-1.5 py-0.5 font-mono text-[11px] text-[#424852]">
                                        {file.parameters}
                                      </span>
                                    ) : null}
                                    {file.is_mmproj ? (
                                      <span className="rounded border border-[#b9dfd6] bg-[#eef7f5] px-1.5 py-0.5 font-mono text-[11px] text-[#0f766e]">
                                        MMProj
                                      </span>
                                    ) : null}
                                    <span className="font-mono text-[11px] text-[#5a606b]">
                                      {file.size_bytes !== null
                                        ? formatBytes(file.size_bytes)
                                        : "size unknown"}
                                    </span>
                                  </div>
                                  <button
                                    type="button"
                                    disabled={
                                      downloadingKey === dlKey ||
                                      isQueuedOrActive ||
                                      isAlreadyDownloaded ||
                                      insufficientSpace
                                    }
                                    onClick={() =>
                                      void handleStartDownload(
                                        repo.id,
                                        file.filename,
                                        file.size_bytes,
                                        repoFiles.license ?? repo.license,
                                      )
                                    }
                                    className="rounded bg-[#0f766e] px-2.5 py-1 text-xs font-medium text-white hover:bg-[#0d625b] disabled:opacity-50 shrink-0 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                                  >
                                    {isAlreadyDownloaded
                                      ? "Downloaded"
                                      : isQueuedOrActive
                                        ? "Downloading..."
                                        : insufficientSpace
                                          ? "Low disk"
                                          : downloadingKey === dlKey
                                            ? "Starting..."
                                            : "Download"}
                                  </button>
                                </div>
                              );
                            })}
                          </div>
                        </>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        ) : null}
      </section>

      {visibleDownloads.length > 0 ? (
        <section className="rounded border border-[#e2dfd7] bg-white overflow-hidden">
          <div className="px-5 py-3 border-b border-[#e2dfd7] flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[#16181d]">
              Downloads ({visibleDownloads.length})
            </h2>
          </div>
          <div className="divide-y divide-[#efede7]">
            {visibleDownloads.map((job) => {
              const isActive = ACTIVE_JOB_STATUSES.has(job.status);
              const pct = job.progress_percent ?? 0;
              return (
                <div key={job.id} className="p-4 space-y-2">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div className="min-w-0 flex flex-wrap items-center gap-2">
                      <span className="font-mono text-sm font-medium text-[#16181d] break-all">
                        {job.filename ?? job.model_name}
                      </span>
                      <span
                        className={`rounded border px-1.5 py-0.5 font-mono text-[11px] ${
                          job.status === "completed"
                            ? "border-[#b9dfd6] bg-[#eef7f5] text-[#0f766e]"
                            : job.status === "failed"
                              ? "border-[#e7c6c2] bg-[#fdf2f0] text-[#9f2d20]"
                              : "border-[#d6d2c9] bg-[#f7f6f2] text-[#424852]"
                        }`}
                      >
                        {job.status}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      {isActive ? (
                        <button
                          type="button"
                          disabled={jobActionId === job.id}
                          onClick={() => void handleCancel(job.id, false)}
                          className="rounded border border-[#d6d2c9] bg-white px-2.5 py-1 text-xs font-medium text-[#424852] hover:bg-[#f2f0ea] disabled:opacity-50"
                        >
                          Pause
                        </button>
                      ) : null}
                      {job.resumable ? (
                        <>
                          <button
                            type="button"
                            disabled={jobActionId === job.id}
                            onClick={() => void handleResume(job.id)}
                            className="rounded border border-[#0f766e] bg-[#eef7f5] px-2.5 py-1 text-xs font-medium text-[#0f766e] hover:bg-[#dfeeea] disabled:opacity-50"
                          >
                            Resume
                          </button>
                          <button
                            type="button"
                            disabled={jobActionId === job.id}
                            onClick={() => void handleCancel(job.id, true, false)}
                            className="rounded border border-[#d6d2c9] bg-white px-2.5 py-1 text-xs font-medium text-[#9f2d20] hover:bg-[#fdf2f0] disabled:opacity-50"
                          >
                            Discard partial
                          </button>
                        </>
                      ) : null}
                      {!isActive ? (
                        <button
                          type="button"
                          disabled={jobActionId === job.id}
                          aria-label={`Remove ${job.filename ?? job.model_name} from downloads`}
                          onClick={() => void handleCancel(job.id, job.resumable, true)}
                          className="rounded border border-[#d6d2c9] bg-white px-2.5 py-1 text-xs font-medium text-[#5a606b] hover:bg-[#f2f0ea] disabled:opacity-50"
                        >
                          Clear
                        </button>
                      ) : null}
                    </div>
                  </div>
                  <div className="h-1.5 w-full rounded bg-[#efede7] overflow-hidden">
                    <div
                      className="h-full bg-[#0f766e]"
                      style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                    />
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#5a606b] font-mono">
                    <span>
                      {formatBytes(job.downloaded_bytes)}
                      {job.total_bytes !== null ? ` / ${formatBytes(job.total_bytes)}` : ""}
                      {job.progress_percent !== null ? ` (${job.progress_percent}%)` : ""}
                    </span>
                    {job.repository ? <span className="break-all">{job.repository}</span> : null}
                  </div>
                  {job.error ? (
                    <p className="text-xs text-[#9f2d20]" role="alert">
                      {job.error}
                    </p>
                  ) : null}
                </div>
              );
            })}
          </div>
        </section>
      ) : null}

      <section className="rounded border border-[#e2dfd7] bg-white overflow-hidden">
        <div className="px-5 py-3 border-b border-[#e2dfd7] flex items-center justify-between">
          <h2 className="text-sm font-semibold text-[#16181d]">
            Registered Models ({models.length})
          </h2>
        </div>
        {models.length === 0 ? (
          <p className="p-5 text-sm text-[#5a606b]">
            No models registered yet. Import a local GGUF folder or download one from Hugging Face
            above.
          </p>
        ) : (
          <div className="divide-y divide-[#efede7]">
            {models.map((model) => {
              const p = model.profile ?? {};
              return (
                <div
                  key={model.id}
                  className="p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-3"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-sm text-[#16181d]">{model.name}</span>
                      {[model.quantization, model.parameters, model.license, p.device, p.ctx_size ? `ctx ${p.ctx_size}` : null, p.embeddings ? "embeddings" : null]
                        .filter(Boolean)
                        .map((meta, idx) => (
                          <span key={idx} className="font-mono text-xs text-[#5a606b]">
                            · {meta}
                          </span>
                        ))}
                      {model.mmproj_path ? (
                        <span className="rounded border border-[#b9dfd6] bg-[#eef7f5] px-1.5 py-0.5 font-mono text-xs text-[#0f766e]">
                          MMProj
                        </span>
                      ) : null}
                      {p.embeddings ? (
                        <span className="rounded border border-[#d6d2c9] bg-[#f7f6f2] px-1.5 py-0.5 font-mono text-xs text-[#424852]">
                          embeddings
                        </span>
                      ) : null}
                      {!model.file_exists &&
                      (model.provider === "local_filesystem" ||
                        (model.provider === "huggingface" &&
                          model.download_status === "completed")) ? (
                        <span className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-1.5 py-0.5 font-mono text-xs text-[#9f2d20]">
                          Missing on disk
                        </span>
                      ) : null}
                    </div>
                    <p
                      className="truncate font-mono text-xs text-[#5a606b]"
                      title={model.local_path ?? ""}
                    >
                      {model.local_path
                        ? `${model.local_path} (${formatBytes(model.file_size_bytes ?? 0)})`
                        : `Provider: ${model.provider}${model.repository ? ` (${model.repository})` : ""}${
                            model.file_size_bytes ? ` (${formatBytes(model.file_size_bytes)})` : ""
                          }`}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    {(model.provider === "local_filesystem" ||
                      model.provider === "huggingface") &&
                    model.format === "GGUF" ? (
                      <button
                        type="button"
                        disabled={!model.file_exists}
                        onClick={() => onLoadModel(model.id)}
                        className="rounded border border-[#0f766e] bg-[#eef7f5] px-3 py-1.5 text-xs font-medium text-[#0f766e] hover:bg-[#dfeeea] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                      >
                        Load in llama.cpp
                      </button>
                    ) : null}
                    {confirmDeleteId === model.id ? (
                      <>
                        <button
                          type="button"
                          disabled={removingId === model.id}
                          aria-label={`Confirm delete file ${model.name}`}
                          onClick={() => void handleRemove(model.id, model.name, true)}
                          className="rounded border border-[#9f2d20] bg-[#9f2d20] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#822419] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#9f2d20]"
                        >
                          {removingId === model.id ? "Deleting..." : "Confirm delete"}
                        </button>
                        <button
                          type="button"
                          disabled={removingId === model.id}
                          onClick={() => setConfirmDeleteId(null)}
                          className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#5a606b] hover:bg-[#f2f0ea] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                        >
                          Cancel
                        </button>
                      </>
                    ) : model.file_exists &&
                      model.local_path &&
                      (model.provider === "huggingface" ||
                        isInsideDirectory(model.local_path, defaultModelsDir)) ? (
                      <button
                        type="button"
                        disabled={removingId === model.id}
                        aria-label={`Delete file ${model.name}`}
                        onClick={() => setConfirmDeleteId(model.id)}
                        className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-3 py-1.5 text-xs font-medium text-[#9f2d20] hover:bg-[#fae4e0] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#9f2d20]"
                      >
                        Delete file
                      </button>
                    ) : (
                      <button
                        type="button"
                        disabled={removingId === model.id}
                        aria-label={`Remove ${model.name}`}
                        onClick={() => void handleRemove(model.id, model.name, false)}
                        className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#5a606b] hover:bg-[#f2f0ea] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                      >
                        {removingId === model.id ? "Removing..." : "Remove"}
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
