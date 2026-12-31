import { useEffect, useState, type FormEvent } from "react";
import { deleteModel, importModels } from "../services/api";
import type { ModelItem } from "../types/system";
import { formatBytes } from "../utils/format";

interface ModelsPageProps {
  models: ModelItem[];
  defaultModelsDir: string;
  onRefresh: () => void;
  onLoadModel: (modelId: string) => void;
}

export function ModelsPage({
  models,
  defaultModelsDir,
  onRefresh,
  onLoadModel,
}: ModelsPageProps) {
  const [importPath, setImportPath] = useState(defaultModelsDir || "C:\\Models");
  const [pathEdited, setPathEdited] = useState(false);

  useEffect(() => {
    if (!pathEdited && defaultModelsDir) {
      setImportPath(defaultModelsDir);
    }
  }, [defaultModelsDir, pathEdited]);
  const [recursive, setRecursive] = useState(true);
  const [busy, setBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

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
      setStatusMessage(`Imported ${res.imported_count} GGUF model(s).`);
      onRefresh();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to import models.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRemove(modelId: string) {
    setStatusMessage(null);
    setErrorMessage(null);
    try {
      await deleteModel(modelId);
      setStatusMessage("Model removed from registry (file on disk kept intact).");
      onRefresh();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to remove model.");
    }
  }

  return (
    <div className="space-y-6">
      <header className="border-b border-[#e2dfd7] pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-[#16181d]">Models</h1>
        <p className="mt-1 text-sm text-[#5a606b]">
          Import local GGUF files or scan a directory (for example C:\Models) into the Chassis
          registry.
        </p>
      </header>

      <form
        onSubmit={handleImport}
        className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4"
      >
        <div className="flex flex-col md:flex-row gap-3 md:items-end">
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
              placeholder="C:\Models"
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
      </form>

      <section className="rounded border border-[#e2dfd7] bg-white overflow-hidden">
        <div className="px-5 py-3 border-b border-[#e2dfd7] flex items-center justify-between">
          <h2 className="text-sm font-semibold text-[#16181d]">
            Registered Models ({models.length})
          </h2>
        </div>
        {models.length === 0 ? (
          <p className="p-5 text-sm text-[#5a606b]">
            No models registered yet. Enter a local GGUF folder above to import existing weights.
          </p>
        ) : (
          <div className="divide-y divide-[#efede7]">
            {models.map((model) => (
              <div
                key={model.id}
                className="p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-3"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-sm text-[#16181d]">{model.name}</span>
                    {model.quantization ? (
                      <span className="rounded border border-[#d6d2c9] bg-[#f7f6f2] px-1.5 py-0.5 font-mono text-xs text-[#424852]">
                        {model.quantization}
                      </span>
                    ) : null}
                    {model.parameters ? (
                      <span className="rounded border border-[#d6d2c9] bg-[#f7f6f2] px-1.5 py-0.5 font-mono text-xs text-[#424852]">
                        {model.parameters}
                      </span>
                    ) : null}
                    {model.mmproj_path ? (
                      <span className="rounded border border-[#b9dfd6] bg-[#eef7f5] px-1.5 py-0.5 font-mono text-xs text-[#0f766e]">
                        MMProj
                      </span>
                    ) : null}
                    {!model.file_exists ? (
                      <span className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-1.5 py-0.5 font-mono text-xs text-[#9f2d20]">
                        Missing on disk
                      </span>
                    ) : null}
                  </div>
                  <p className="truncate font-mono text-xs text-[#5a606b]" title={model.local_path ?? ""}>
                    {model.local_path} ({formatBytes(model.file_size_bytes ?? 0)})
                  </p>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    disabled={!model.file_exists}
                    onClick={() => onLoadModel(model.id)}
                    className="rounded border border-[#0f766e] bg-[#eef7f5] px-3 py-1.5 text-xs font-medium text-[#0f766e] hover:bg-[#dfeeea] disabled:opacity-50"
                  >
                    Load in llama.cpp
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleRemove(model.id)}
                    className="rounded border border-[#d6d2c9] bg-white px-3 py-1.5 text-xs font-medium text-[#5a606b] hover:bg-[#f2f0ea]"
                  >
                    Unregister
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
