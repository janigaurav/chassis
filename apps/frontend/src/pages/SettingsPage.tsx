import { useEffect, useState, type FormEvent } from "react";
import {
  applyUpdate,
  checkForUpdates,
  fetchLocalVersion,
  updateSettings,
} from "../services/api";
import type {
  LocalVersionInfo,
  SettingsResponse,
  UpdateApplyResponse,
  UpdateCheckResponse,
} from "../types/system";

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

  const [versionInfo, setVersionInfo] = useState<LocalVersionInfo | null>(null);
  const [updateCheck, setUpdateCheck] = useState<UpdateCheckResponse | null>(null);
  const [updateResult, setUpdateResult] = useState<UpdateApplyResponse | null>(null);
  const [checkingUpdates, setCheckingUpdates] = useState(false);
  const [applyingUpdate, setApplyingUpdate] = useState(false);
  const [updateError, setUpdateError] = useState<string | null>(null);

  useEffect(() => {
    void fetchLocalVersion()
      .then(setVersionInfo)
      .catch(() => {
        // Keep page functional even if version probe fails.
      });
  }, []);

  async function handleCheckUpdates() {
    setUpdateError(null);
    setUpdateResult(null);
    setCheckingUpdates(true);
    try {
      const res = await checkForUpdates();
      setUpdateCheck(res);
      setVersionInfo(res);
    } catch (err) {
      setUpdateError(err instanceof Error ? err.message : "Failed to check for updates.");
    } finally {
      setCheckingUpdates(false);
    }
  }

  async function handleApplyUpdate() {
    setUpdateError(null);
    setUpdateResult(null);
    setApplyingUpdate(true);
    try {
      const res = await applyUpdate();
      setUpdateResult(res);
      setUpdateCheck((prev) =>
        prev
          ? {
              ...prev,
              current_commit: res.current_commit,
              latest_commit: res.current_commit,
              commits_behind: 0,
              update_available: false,
              commits: [],
            }
          : prev,
      );
      setVersionInfo((prev) =>
        prev ? { ...prev, current_commit: res.current_commit, branch: res.branch } : prev,
      );
      onUpdated();
    } catch (err) {
      setUpdateError(err instanceof Error ? err.message : "Update failed.");
    } finally {
      setApplyingUpdate(false);
    }
  }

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

          <article className="lg:col-span-2 rounded border border-[#e2dfd7] bg-white p-5 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-[#16181d]">Updates &amp; Backup</h2>
                <p className="mt-1 text-xs text-[#5a606b]">
                  Checks GitHub only when you click the button. Updates save a backup of your
                  database, <span className="font-mono">config/local.yaml</span>, and local API key
                  under <span className="font-mono">data/backups/</span> before pulling.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={checkingUpdates || applyingUpdate}
                  onClick={() => void handleCheckUpdates()}
                  className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#16181d] hover:bg-[#f2f0ea] disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
                >
                  {checkingUpdates ? "Checking..." : "Check for updates"}
                </button>
                <button
                  type="button"
                  disabled={
                    applyingUpdate ||
                    checkingUpdates ||
                    !updateCheck?.update_available ||
                    Boolean(versionInfo?.dirty)
                  }
                  onClick={() => void handleApplyUpdate()}
                  className="rounded bg-[#0f766e] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#0d625b] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0f766e]"
                >
                  {applyingUpdate ? "Updating..." : "Update now"}
                </button>
              </div>
            </div>

            {versionInfo ? (
              <p className="font-mono text-xs text-[#424852]">
                Version {versionInfo.version}
                {versionInfo.branch ? ` | ${versionInfo.branch}` : ""}
                {versionInfo.current_commit ? ` (${versionInfo.current_commit})` : ""}
                {versionInfo.dirty ? " | local uncommitted changes detected" : ""}
              </p>
            ) : null}

            {versionInfo && !versionInfo.supported && versionInfo.reason ? (
              <p className="text-xs text-[#5a606b]">{versionInfo.reason}</p>
            ) : null}

            {updateError ? (
              <p className="text-sm text-[#9f2d20]" role="alert">
                {updateError}
              </p>
            ) : null}

            {updateCheck && !updateCheck.update_available && !updateResult ? (
              <p className="text-sm text-[#0f766e]" role="status">
                You are up to date ({updateCheck.current_commit ?? versionInfo?.version}).
              </p>
            ) : null}

            {updateCheck?.update_available ? (
              <div className="rounded border border-[#b9dfd6] bg-[#eef7f5] p-3 space-y-2">
                <p className="text-sm font-medium text-[#0f766e]" role="status">
                  {updateCheck.commits_behind} update(s) available (
                  {updateCheck.current_commit} -&gt; {updateCheck.latest_commit})
                </p>
                {updateCheck.dirty ? (
                  <p className="text-xs text-[#9f2d20]">
                    Commit or stash local edits to tracked files before updating.
                  </p>
                ) : null}
                {updateCheck.commits.length > 0 ? (
                  <ul className="space-y-1 font-mono text-xs text-[#2d323b]">
                    {updateCheck.commits.map((c) => (
                      <li key={c.sha}>
                        {c.sha} ({c.date}): {c.subject}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : null}

            {updateResult ? (
              <div className="rounded border border-[#e2dfd7] bg-[#faf9f6] p-3 space-y-2 text-xs">
                <p className="font-medium text-[#0f766e]" role="status">
                  {updateResult.updated
                    ? `Updated ${updateResult.previous_commit} -> ${updateResult.current_commit}.`
                    : "Already up to date."}{" "}
                  {updateResult.restart_required
                    ? "Restart Chassis to load updated backend code."
                    : ""}
                </p>
                <p className="font-mono text-[#5a606b] break-all">
                  Backup: {updateResult.backup_path}
                </p>
                <ul className="space-y-1 text-[#424852]">
                  {updateResult.steps.map((s) => (
                    <li key={s.step} className="font-mono">
                      [{s.status}] {s.step}: {s.detail}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            <p className="text-xs text-[#5a606b]">
              To update while Chassis is stopped (recommended on Windows so{" "}
              <span className="font-mono">chassis.exe</span> is not locked), run{" "}
              <span className="font-mono">.\scripts\update.ps1</span> or{" "}
              <span className="font-mono">./scripts/update.sh</span>.
            </p>
          </article>
        </div>
      )}
    </div>
  );
}
