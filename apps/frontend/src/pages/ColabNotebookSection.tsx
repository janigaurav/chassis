import { useState, type FormEvent } from "react";
import { InfoTip } from "../components/InfoTip";
import {
  generateColabNotebook,
  type ColabNotebookResponse,
  type ColabSourceType,
  type GenerateColabNotebookPayload,
  type NotebookTarget,
} from "../services/api";

export interface GeneratedColabNotebook {
  apiKey: string;
  modelName: string;
}

interface ColabNotebookSectionProps {
  onGenerated: (info: GeneratedColabNotebook) => void;
}

const T4_PRESETS = [
  {
    id: "balanced",
    label: "Qwen3.5-4B Q4_K_M: balanced, ~61 tok/s on T4 (recommended)",
    hfRepo: "unsloth/Qwen3.5-4B-GGUF",
    hfQuant: "Q4_K_M",
  },
  {
    id: "fast",
    label: "Qwen3.5-2B Q4_K_M: faster, lighter quality",
    hfRepo: "unsloth/Qwen3.5-2B-GGUF",
    hfQuant: "Q4_K_M",
  },
] as const;

type T4PresetId = (typeof T4_PRESETS)[number]["id"] | "custom";

function downloadNotebookFile(filename: string, contents: string) {
  const blob = new Blob([contents], { type: "application/x-ipynb+json" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.style.display = "none";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

export function ColabNotebookSection({ onGenerated }: ColabNotebookSectionProps) {
  const [target, setTarget] = useState<NotebookTarget>("colab");
  const [sourceType, setSourceType] = useState<ColabSourceType>("hf_repo");
  const [presetId, setPresetId] = useState<T4PresetId>(T4_PRESETS[0].id);
  const [hfRepo, setHfRepo] = useState<string>(T4_PRESETS[0].hfRepo);
  const [hfQuant, setHfQuant] = useState<string>(T4_PRESETS[0].hfQuant);
  const [ggufUrl, setGgufUrl] = useState("");
  const [ggufFilename, setGgufFilename] = useState("");
  const [hfToken, setHfToken] = useState("");
  const [modelName, setModelName] = useState("");
  const [ctxSize, setCtxSize] = useState("8192");
  const [parallel, setParallel] = useState("2");
  const [maxSessionMinutes, setMaxSessionMinutes] = useState("180");
  const [idleTimeoutMinutes, setIdleTimeoutMinutes] = useState("60");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ColabNotebookResponse | null>(null);

  function handlePresetChange(value: string) {
    const preset = T4_PRESETS.find((item) => item.id === value);
    if (!preset) {
      return;
    }
    setPresetId(preset.id);
    setHfRepo(preset.hfRepo);
    setHfQuant(preset.hfQuant);
    setError(null);
  }

  async function handleGenerate(event: FormEvent) {
    event.preventDefault();
    const trimmedRepo = hfRepo.trim();
    const trimmedQuant = hfQuant.trim();
    const trimmedUrl = ggufUrl.trim();

    if (sourceType === "hf_repo" && (!trimmedRepo || !trimmedQuant)) {
      setError("Hugging Face repository and quantization are required.");
      return;
    }
    if (sourceType === "gguf_url" && !trimmedUrl) {
      setError("GGUF URL is required.");
      return;
    }

    setError(null);
    setResult(null);
    setBusy(true);
    try {
      const payload: GenerateColabNotebookPayload = {
        source_type: sourceType,
        ...(target !== "colab" ? { target } : {}),
        ctx_size: Number.parseInt(ctxSize, 10) || 8192,
        parallel: Number.parseInt(parallel, 10) || 2,
        max_session_minutes:
          maxSessionMinutes.trim() === ""
            ? 180
            : Number.parseInt(maxSessionMinutes, 10),
        idle_timeout_minutes:
          idleTimeoutMinutes.trim() === ""
            ? 60
            : Number.parseInt(idleTimeoutMinutes, 10),
      };
      if (sourceType === "hf_repo") {
        payload.hf_repo = trimmedRepo;
        payload.hf_quant = trimmedQuant;
      } else {
        payload.gguf_url = trimmedUrl;
        if (ggufFilename.trim()) {
          payload.gguf_filename = ggufFilename.trim();
        }
      }
      if (hfToken.trim()) {
        payload.hf_token = hfToken.trim();
      }
      if (modelName.trim()) {
        payload.model_name = modelName.trim();
      }

      const generated = await generateColabNotebook(payload);
      downloadNotebookFile(generated.filename, generated.notebook_json);
      setResult(generated);
      onGenerated({ apiKey: generated.api_key, modelName: generated.model_name });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate Colab notebook.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rounded border border-[#e2dfd7] bg-white p-5 space-y-4">
      <div className="space-y-2 border-b border-[#f0ede6] pb-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-semibold text-[#16181d]">
              {target === "kaggle" ? "Kaggle Free GPU" : "Google Colab Free GPU"}
            </h2>
            <span className="rounded border border-[#d6d2c9] bg-[#f7f6f2] px-2 py-0.5 font-mono text-[11px] font-medium text-[#5a606b]">
              Experimental
            </span>
            <InfoTip
              label="Cloud GPU Notebooks"
              text="Generates a self-contained notebook that runs llama-server on a temporary Colab or Kaggle GPU and exposes it over a Cloudflare Quick Tunnel."
            />
          </div>
          <div
            role="group"
            aria-label="Notebook platform"
            className="inline-flex rounded border border-[#d6d2c9] bg-[#f7f6f2] p-0.5 shrink-0"
          >
            <button
              type="button"
              aria-pressed={target === "colab"}
              onClick={() => {
                setTarget("colab");
                setError(null);
              }}
              className={`rounded px-3 py-1 text-xs font-medium ${
                target === "colab"
                  ? "bg-white text-[#16181d] border border-[#d6d2c9]"
                  : "border border-transparent text-[#5a606b] hover:text-[#16181d]"
              }`}
            >
              Google Colab
            </button>
            <button
              type="button"
              aria-pressed={target === "kaggle"}
              onClick={() => {
                setTarget("kaggle");
                setError(null);
              }}
              className={`rounded px-3 py-1 text-xs font-medium ${
                target === "kaggle"
                  ? "bg-white text-[#16181d] border border-[#d6d2c9]"
                  : "border border-transparent text-[#5a606b] hover:text-[#16181d]"
              }`}
            >
              Kaggle
            </button>
          </div>
        </div>
        <p className="text-sm text-[#5a606b]">
          {target === "kaggle"
            ? "Generates a one-cell Kaggle notebook that installs llama.cpp, downloads a GGUF model, opens a free Cloudflare Quick Tunnel, and prints the endpoint to paste into Remote OpenAI Endpoints below."
            : "Generates a one-cell Colab notebook that installs llama.cpp, downloads a GGUF model, opens a free Cloudflare Quick Tunnel, and prints the endpoint to paste into Remote OpenAI Endpoints below."}
        </p>
      </div>

      <div className="rounded border border-[#cfe0dc] bg-[#f4f9f7] px-4 py-3 text-xs text-[#2d4a44] space-y-1.5">
        <p className="text-sm font-medium text-[#0f766e]">
          {target === "kaggle"
            ? "Recommended for free Kaggle (GPU T4 x2 / P100)"
            : "Recommended for free Colab (Tesla T4)"}
        </p>
        <p>
          {target === "kaggle" ? (
            <>
              Kaggle offers <strong>GPU T4 x2</strong> (2x 16 GB) or <strong>P100</strong> (16 GB)
              accelerators for notebook sessions. Enable <strong>Settings &gt; Accelerator</strong>{" "}
              and turn <strong>Internet</strong> on before running. Assignment and weekly quotas
              vary by account.
            </>
          ) : (
            <>
              Free Colab typically assigns an <strong>NVIDIA Tesla T4</strong>: 16 GB GDDR6 VRAM,
              320+ GB/s memory bandwidth, 2,560 CUDA cores, and 70 W, usually paired with about
              12.7 GB system RAM and 2 vCPUs. Assignment is not guaranteed and varies with demand.
            </>
          )}
        </p>
        <p>
          Default: <span className="font-mono">Qwen3.5-4B-GGUF Q4_K_M</span> (~2.74 GB). A real T4
          llama.cpp benchmark at 16k context measured ~61 tok/s warm output (llama.cpp issue
          #29513). Use the 2B preset if you want a lighter, faster model with lower quality. The
          notebook warms up the model and prints measured{" "}
          <span className="font-mono">CHASSIS_WARM_OUTPUT_TPS</span>.
        </p>
      </div>

      <div className="rounded border border-[#ead9b5] bg-[#fdf7e8] px-3 py-2 text-xs text-[#8a5a12]">
        {target === "kaggle"
          ? "Kaggle policy warning: Kaggle documents free GPU access (T4 x2 / P100) for notebook workloads and has warned against running persistent LLM serving APIs on free notebooks. Sessions can stop without notice and account restrictions are possible. Enable Settings > Accelerator (GPU) and Internet in the Kaggle editor before running."
          : "Free Colab caveats: sessions can disconnect or be reclaimed without warning, and GPU assignment/hours are not guaranteed. Google's Colab FAQ restricts remote-control and web-service use on free managed runtimes without compute units; use this for personal interactive work and stop the cell when done. Traffic passes through a public Cloudflare Quick Tunnel protected by the generated API key."}
      </div>

      {error ? (
        <div
          role="alert"
          className="rounded border border-[#e7c6c2] bg-[#fdf2f0] px-4 py-3 text-sm text-[#8a2318]"
        >
          {error}
        </div>
      ) : null}

      {result ? (
        <div
          role="status"
          className="space-y-1 rounded border border-[#b9dfd6] bg-[#eef7f5] px-4 py-2.5 text-sm text-[#0f766e]"
        >
          <p>
            Notebook <span className="font-mono">{result.filename}</span> downloaded for model ID{" "}
            <span className="font-mono">{result.model_name}</span>.
          </p>
          <p className="text-xs">
            {result.target === "kaggle" ? (
              <>
                Upload it in Kaggle, enable GPU and Internet in Settings, and run the code cell.
                Then paste the printed <span className="font-mono">CHASSIS_ENDPOINT</span> into
                Endpoint URL below. The generated API key has been prefilled.
              </>
            ) : (
              <>
                Upload it in Colab, select a GPU runtime, and run the code cell. Then paste the
                printed <span className="font-mono">CHASSIS_ENDPOINT</span> into Endpoint URL
                below. The generated API key has been prefilled.
              </>
            )}
          </p>
        </div>
      ) : null}

      <form onSubmit={handleGenerate} className="space-y-4">
        {sourceType === "hf_repo" ? (
          <div>
            <label htmlFor="colab-t4-preset" className="block text-sm font-medium text-[#2d323b]">
              T4 Model Preset
            </label>
            <select
              id="colab-t4-preset"
              value={presetId}
              onChange={(e) => handlePresetChange(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 text-sm text-[#16181d]"
            >
              {T4_PRESETS.map((preset) => (
                <option key={preset.id} value={preset.id}>
                  {preset.label}
                </option>
              ))}
              {presetId === "custom" ? <option value="custom">Custom</option> : null}
            </select>
          </div>
        ) : null}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label htmlFor="colab-source-type" className="block text-sm font-medium text-[#2d323b]">
              Model Source
            </label>
            <select
              id="colab-source-type"
              value={sourceType}
              onChange={(e) => {
                setSourceType(e.target.value as ColabSourceType);
                setError(null);
              }}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 text-sm text-[#16181d]"
            >
              <option value="hf_repo">Hugging Face repo + quant</option>
              <option value="gguf_url">Direct GGUF URL</option>
            </select>
          </div>

          {sourceType === "hf_repo" ? (
            <div className="grid grid-cols-1 sm:grid-cols-[2fr_1fr] gap-3">
              <div>
                <label htmlFor="colab-hf-repo" className="block text-sm font-medium text-[#2d323b]">
                  Hugging Face Repository
                </label>
                <input
                  id="colab-hf-repo"
                  type="text"
                  placeholder="unsloth/Qwen3.5-4B-GGUF"
                  value={hfRepo}
                  onChange={(e) => {
                    setHfRepo(e.target.value);
                    setPresetId("custom");
                  }}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
                />
              </div>
              <div>
                <label htmlFor="colab-hf-quant" className="block text-sm font-medium text-[#2d323b]">
                  Quantization
                </label>
                <input
                  id="colab-hf-quant"
                  type="text"
                  placeholder="Q4_K_M"
                  value={hfQuant}
                  onChange={(e) => {
                    setHfQuant(e.target.value);
                    setPresetId("custom");
                  }}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
                />
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-[2fr_1fr] gap-3">
              <div>
                <label htmlFor="colab-gguf-url" className="block text-sm font-medium text-[#2d323b]">
                  GGUF URL
                </label>
                <input
                  id="colab-gguf-url"
                  type="url"
                  placeholder="https://huggingface.co/.../model.gguf"
                  value={ggufUrl}
                  onChange={(e) => setGgufUrl(e.target.value)}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
                />
              </div>
              <div>
                <label
                  htmlFor="colab-gguf-filename"
                  className="block text-sm font-medium text-[#2d323b]"
                >
                  GGUF Filename (optional)
                </label>
                <input
                  id="colab-gguf-filename"
                  type="text"
                  placeholder="model.gguf"
                  value={ggufFilename}
                  onChange={(e) => setGgufFilename(e.target.value)}
                  className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
                />
              </div>
            </div>
          )}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label htmlFor="colab-model-name" className="block text-sm font-medium text-[#2d323b]">
              Remote Model ID (optional)
            </label>
            <input
              id="colab-model-name"
              type="text"
              placeholder={
                sourceType === "hf_repo"
                  ? "Auto from repo + quant"
                  : "Auto from GGUF filename"
              }
              value={modelName}
              onChange={(e) => setModelName(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
            />
          </div>
          <div>
            <label htmlFor="colab-hf-token" className="block text-sm font-medium text-[#2d323b]">
              Hugging Face Token (optional)
            </label>
            <input
              id="colab-hf-token"
              type="password"
              autoComplete="off"
              placeholder="Only needed for gated repositories"
              value={hfToken}
              onChange={(e) => setHfToken(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div>
            <label htmlFor="colab-ctx" className="block text-sm font-medium text-[#2d323b]">
              Colab Context Size
            </label>
            <input
              id="colab-ctx"
              type="number"
              min={512}
              max={131072}
              step={512}
              value={ctxSize}
              onChange={(e) => setCtxSize(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
            />
          </div>
          <div>
            <label htmlFor="colab-parallel" className="block text-sm font-medium text-[#2d323b]">
              Colab Parallel Slots
            </label>
            <input
              id="colab-parallel"
              type="number"
              min={1}
              max={8}
              value={parallel}
              onChange={(e) => setParallel(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
            />
          </div>
          <div>
            <label htmlFor="colab-max-session" className="block text-sm font-medium text-[#2d323b]">
              Max Session Minutes
            </label>
            <input
              id="colab-max-session"
              type="number"
              min={0}
              max={720}
              value={maxSessionMinutes}
              onChange={(e) => setMaxSessionMinutes(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
            />
          </div>
          <div>
            <label htmlFor="colab-idle-timeout" className="block text-sm font-medium text-[#2d323b]">
              Idle Timeout Minutes
            </label>
            <input
              id="colab-idle-timeout"
              type="number"
              min={0}
              max={720}
              value={idleTimeoutMinutes}
              onChange={(e) => setIdleTimeoutMinutes(e.target.value)}
              className="mt-1 w-full rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d]"
            />
          </div>
        </div>
        <div className="rounded border border-[#e2dfd7] bg-[#faf9f6] p-3 space-y-2">
          <p className="text-xs font-medium text-[#2d323b]">Typical GPU VRAM Fit Guide</p>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#e2dfd7] text-[#5a606b]">
                <tr>
                  <th className="py-1 pr-3 font-medium">GPU (VRAM)</th>
                  <th className="py-1 pr-3 font-medium">Model Guidance</th>
                  <th className="py-1 font-medium">Typical Context</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#efede7] font-mono text-[#2d323b]">
                <tr>
                  <td className="py-1 pr-3">T4 (16 GB) fast</td>
                  <td className="py-1 pr-3">Qwen3.5-4B Q4_K_M (~2.7 GB)</td>
                  <td className="py-1">8k to 16k</td>
                </tr>
                <tr>
                  <td className="py-1 pr-3">T4 (16 GB) larger</td>
                  <td className="py-1 pr-3">7B to 14B Q4_K_M (~4.7 to 9 GB)</td>
                  <td className="py-1">8k to 16k</td>
                </tr>
                <tr>
                  <td className="py-1 pr-3">L4 (24 GB)</td>
                  <td className="py-1 pr-3">14B Q4_K_M to Q5_K_M</td>
                  <td className="py-1">16k to 32k</td>
                </tr>
                <tr>
                  <td className="py-1 pr-3">A100 (40 GB)</td>
                  <td className="py-1 pr-3">30B Q4_K_M class</td>
                  <td className="py-1">32k+</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <p className="text-xs text-[#5a606b]">
          Use 0 minutes to disable the session limit or idle timeout. Max session minutes must
          otherwise be between 15 and 720. The generated notebook embeds the API key and optional
          Hugging Face token, so treat the downloaded file as a secret.
        </p>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="submit"
            disabled={busy}
            className="rounded bg-[#0f766e] px-4 py-2 text-sm font-medium text-white hover:bg-[#0d625b] disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0f766e]"
          >
            {busy
              ? "Generating..."
              : target === "kaggle"
                ? "Generate Kaggle notebook"
                : "Generate Colab notebook"}
          </button>
          <a
            href={
              target === "kaggle"
                ? "https://www.kaggle.com/code"
                : "https://colab.research.google.com/#create=true"
            }
            target="_blank"
            rel="noreferrer"
            className="rounded border border-[#d6d2c9] bg-white px-4 py-2 text-sm font-medium text-[#16181d] hover:bg-[#f2f0ea] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0f766e]"
          >
            {target === "kaggle" ? "Open Kaggle" : "Open Google Colab"}
          </a>
        </div>
      </form>
    </section>
  );
}
