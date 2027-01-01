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
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [hfQuery, setHfQuery] = useState("");
  const [hfToken, setHfToken] = useState("");
  const [hfSearching, setHfSearching] = useState(false);
  const [hfResults, setHfResults] = useState<HfModelSearchItem[]>([]);
  const [hfSearched, setHfSearched] = useState(false);
  const [expandedRepo, setExpandedRepo] = useState<string | null>(null);
  const [repoFilesMap, setRepoFilesMap] = useState<Record<string, HfRepoFilesResponse>>({});
  const [repoLoading, setRepoLoading] = useState<string | null>(null);
  const [downloadingKey, setDownloadingKey] = useState<string | null>(null);
  const [hfMessage, setHfMessage] = useState<string | null>(null);
  const [hfError, setHfError] = useState<string | null>(null);

  const [downloads, setDownloads] = useState<DownloadJobItem[]>([]);
  const [jobActionId, setJobActionId] = useState<string | null>(null);
  const prevActiveIdsRef = useRef<Set<string>>(new Set());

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

  const loadDownloads = useCallback(async () => {
    try {
      const res = await fetchDownloads();
      const nextJobs = res.downloads ?? [];
      setDownloads(nextJobs);

      const nextActive = new Set(
        nextJobs.filter((j) => ACTIVE_JOB_STATUSES.has(j.status)).map((j) => j.id),
      );
      const justFinished = nextJobs.some(
        (j) => prevActiveIdsRef.current.has(j.id) && j.status === "completed",
      );
      prevActiveIdsRef.current = nextActive;
      if (justFinished) {
        onRefresh();
      }
    } catch {
      // Keep local view usable when download polling briefly fails.
    }
  }, [onRefresh]);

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
    setStatusMessage(null);
    setErrorMessage(null);
    if (!importPath.trim()) {
      setErrorMessage("Enter a GGUF file or directory path.");
      return;
    }

    setBusy(true);
    try {
      const res = await importModels(importPath.trim(), recursive);
      const presetNote = res.presets
        ? ` and matched ${res.presets.models_matched} models from models.ini (${res.presets.presets_imported} presets)`
        : "";
      setStatusMessage(`Imported ${res.imported_count} GGUF model(s)${presetNote}.`);
      onRefresh();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to import models.");
    } finally {
      setBusy(false);
    }
  }

  async function handleImportPresets(event: FormEvent) {
    event.preventDefault();
    setStatusMessage(null);
    setErrorMessage(null);
    setBusy(true);
    try {
      const res = await importPresets(presetsPath.trim() || undefined);
      setStatusMessage(
        `Loaded ${res.presets_imported} presets from models.ini (matched ${res.models_matched} models).`,
      );
      onRefresh();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to import models.ini.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRemove(modelId: string) {
    setStatusMessage(null);
    setErrorMessage(null);
    setRemovingId(modelId);
    try {
      await deleteModel(modelId);
      setStatusMessage("Model removed from registry (file on disk kept intact).");
      onRefresh();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to remove model.");
    } finally {
      setRemovingId(null);
    }
  }

  async function handleHfSearch(event: FormEvent) {
    event.preventDefault();
    setHfMessage(null);
    setHfError(null);
    const query = hfQuery.trim();
    if (!query) {
      setHfError("Enter a model name or repository query.");
      return;
    }
    setHfSearching(true);
    setHfSearched(true);
    setExpandedRepo(null);
    try {
      const res = await searchHfModels(query, 12, hfToken);
      setHfResults(res.results);
    } catch (err) {
      setHfError(err instanceof Error ? err.message : "Hugging Face search failed.");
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
    setHfError(null);
    setRepoLoading(repoId);
    try {
      const res = await fetchHfRepoFiles(repoId, hfToken);
      setRepoFilesMap((prev) => ({
        ...prev,
        [repoId]: res,
        [cacheKey]: res,
      }));
    } catch (err) {
      setHfError(err instanceof Error ? err.message : "Failed to load repository files.");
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
    setHfMessage(null);
    setHfError(null);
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
        setHfMessage(`${filename} is already downloaded and registered.`);
        onRefresh();
      } else {
        setHfMessage(`Started download for ${filename}.`);
      }
      await loadDownloads();
    } catch (err) {
      setHfError(err instanceof Error ? err.message : "Failed to start download.");
    } finally {
      setDownloadingKey(null);
    }
  }

  async function handleResume(jobId: string) {
    setHfMessage(null);
    setHfError(null);
    setJobActionId(jobId);
    try {
      await resumeModelDownload(jobId, hfToken);
      setHfMessage("Resumed download.");
      await loadDownloads();
    } catch (err) {
      setHfError(err instanceof Error ? err.message : "Failed to resume download.");
    } finally {
      setJobActionId(null);
    }
  }

  async function handleCancel(jobId: string, deletePartial = false) {
    setHfMessage(null);
    setHfError(null);
    setJobActionId(jobId);
    try {
      await cancelModelDownload(jobId, deletePartial);
      setHfMessage(
        deletePartial ? "Download cancelled and partial file removed." : "Download paused.",
      );
      await loadDownloads();
    } catch (err) {
      setHfError(err instanceof Error ? err.message : "Failed to cancel download.");
    } finally {
      setJobActionId(null);
    }
  }

  return (
    <div className="space-y-6">
      <header className="border-b border-[#e2dfd7] pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-[#16181d]">Models</h1>
        <p className="mt-1 text-sm text-[#5a606b]">
          Import local GGUF files or search and download quantized models from Hugging Face into
          your models folder.
        </p>
      </header>

      <div className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4">
        <form onSubmit={handleImport} className="flex flex-col md:flex-row gap-3 md:items-end">
          <div className="flex-1">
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
              placeholder="./models or C:\Models"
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

        {hfMessage ? (
          <p className="text-sm text-[#0f766e]" role="status">
            {hfMessage}
          </p>
        ) : null}
        {hfError ? (
          <p className="text-sm text-[#9f2d20]" role="alert">
            {hfError}
          </p>
        ) : null}

        {hfSearched && hfResults.length === 0 && !hfSearching && !hfError ? (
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
                        <span className="font-mono text-sm font-medium text-[#16181d]">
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

      {downloads.length > 0 ? (
        <section className="rounded border border-[#e2dfd7] bg-white overflow-hidden">
          <div className="px-5 py-3 border-b border-[#e2dfd7] flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[#16181d]">
              Downloads ({downloads.length})
            </h2>
          </div>
          <div className="divide-y divide-[#efede7]">
            {downloads.map((job) => {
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
                    <div className="flex items-center gap-2 shrink-0">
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
                            onClick={() => void handleCancel(job.id, true)}
                            className="rounded border border-[#d6d2c9] bg-white px-2.5 py-1 text-xs font-medium text-[#9f2d20] hover:bg-[#fdf2f0] disabled:opacity-50"
                          >
                            Discard partial
                          </button>
                        </>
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
                    {job.repository ? <span>{job.repository}</span> : null}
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

                  <div className="flex items-center gap-2 shrink-0">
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
                    <button
                      type="button"
                      disabled={removingId === model.id}
                      aria-label={`Unregister ${model.name}`}
                      onClick={() => void handleRemove(model.id)}
                      className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#5a606b] hover:bg-[#f2f0ea] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                    >
                      {removingId === model.id ? "Removing..." : "Unregister"}
                    </button>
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
