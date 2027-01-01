import type {
  AliasItem,
  ApiKeyInfo,
  DownloadJobItem,
  GatewayRequestItem,
  HfModelSearchItem,
  HfRepoFilesResponse,
  LlamaPresetItem,
  LocalVersionInfo,
  LogsResponse,
  ModelItem,
  RuntimeInstanceItem,
  RuntimeItem,
  SettingsResponse,
  SystemHealth,
  SystemInfo,
  SystemMetrics,
  UpdateApplyResponse,
  UpdateCheckResponse,
} from "../types/system";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
    },
    ...init,
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const data = (await response.json()) as {
        detail?: string | Array<{ msg?: string; loc?: Array<string | number> }>;
      };
      if (typeof data.detail === "string" && data.detail.trim()) {
        message = data.detail;
      } else if (Array.isArray(data.detail) && data.detail.length > 0) {
        const formatted = data.detail
          .map((item) => {
            const loc = Array.isArray(item.loc) ? item.loc.join(".") : "";
            return loc && item.msg ? `${loc}: ${item.msg}` : (item.msg ?? "");
          })
          .filter(Boolean);
        if (formatted.length > 0) {
          message = formatted.join("; ");
        }
      }
    } catch {
      // Keep status message fallback when error body is not JSON.
    }
    throw new Error(message);
  }

  return (await response.json()) as T;
}

export function fetchSystemHealth(): Promise<SystemHealth> {
  return requestJson<SystemHealth>("/api/v1/system/health");
}

export function fetchSystemInfo(): Promise<SystemInfo> {
  return requestJson<SystemInfo>("/api/v1/system/info");
}

export function fetchSystemMetrics(limit = 50): Promise<SystemMetrics> {
  return requestJson<SystemMetrics>(`/api/v1/system/metrics?limit=${limit}`);
}

export function fetchLocalVersion(): Promise<LocalVersionInfo> {
  return requestJson<LocalVersionInfo>("/api/v1/system/update");
}

export function checkForUpdates(): Promise<UpdateCheckResponse> {
  return requestJson<UpdateCheckResponse>("/api/v1/system/update/check");
}

export function applyUpdate(): Promise<UpdateApplyResponse> {
  return requestJson<UpdateApplyResponse>("/api/v1/system/update/apply", {
    method: "POST",
  });
}

export function fetchSystemLogs(lines = 120): Promise<LogsResponse> {
  return requestJson<LogsResponse>(`/api/v1/system/logs?lines=${lines}`);
}

export function fetchSettings(): Promise<SettingsResponse> {
  return requestJson<SettingsResponse>("/api/v1/settings");
}

export function updateSettings(
  settings: Record<string, unknown>,
): Promise<{ persisted: Record<string, unknown> }> {
  return requestJson<{ persisted: Record<string, unknown> }>("/api/v1/settings", {
    method: "PUT",
    body: JSON.stringify({ settings }),
  });
}

export function fetchModels(): Promise<{ models: ModelItem[] }> {
  return requestJson<{ models: ModelItem[] }>("/api/v1/models");
}

export function importModels(
  path: string,
  recursive = true,
): Promise<{
  imported_count: number;
  presets?: { presets_imported: number; models_matched: number } | null;
  models: ModelItem[];
}> {
  return requestJson<{
    imported_count: number;
    presets?: { presets_imported: number; models_matched: number } | null;
    models: ModelItem[];
  }>("/api/v1/models/import", {
    method: "POST",
    body: JSON.stringify({ path, recursive }),
  });
}

export function fetchPresets(modelId?: string): Promise<{ presets: LlamaPresetItem[] }> {
  const qs = modelId ? `?model_id=${encodeURIComponent(modelId)}` : "";
  return requestJson<{ presets: LlamaPresetItem[] }>(`/api/v1/models/presets${qs}`);
}

export function importPresets(
  path?: string,
): Promise<{ presets_file: string; presets_imported: number; models_matched: number }> {
  return requestJson<{ presets_file: string; presets_imported: number; models_matched: number }>(
    "/api/v1/models/import-presets",
    {
      method: "POST",
      body: JSON.stringify({ path: path ?? null }),
    },
  );
}

export function deleteModel(modelId: string): Promise<{ deleted: boolean; id: string }> {
  return requestJson<{ deleted: boolean; id: string }>(`/api/v1/models/${modelId}`, {
    method: "DELETE",
  });
}

export function searchHfModels(
  query: string,
  limit = 12,
  hfToken?: string,
): Promise<{ results: HfModelSearchItem[] }> {
  return requestJson<{ results: HfModelSearchItem[] }>("/api/v1/models/search", {
    method: "POST",
    body: JSON.stringify({ query, limit, hf_token: hfToken?.trim() || null }),
  });
}

export function fetchHfRepoFiles(
  repoId: string,
  hfToken?: string,
): Promise<HfRepoFilesResponse> {
  const encodedRepo = repoId
    .split("/")
    .map((part) => encodeURIComponent(part))
    .join("/");
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (hfToken?.trim()) {
    headers["X-HF-Token"] = hfToken.trim();
  }
  return requestJson<HfRepoFilesResponse>(`/api/v1/models/hf/${encodedRepo}/files`, {
    headers,
  });
}

export function fetchDownloads(limit = 30): Promise<{ downloads: DownloadJobItem[] }> {
  return requestJson<{ downloads: DownloadJobItem[] }>(`/api/v1/models/downloads?limit=${limit}`);
}

export function startModelDownload(payload: {
  repo_id: string;
  filename: string;
  size_bytes?: number | null;
  license?: string | null;
  hf_token?: string;
}): Promise<{ job: DownloadJobItem; already_exists: boolean }> {
  return requestJson<{ job: DownloadJobItem; already_exists: boolean }>("/api/v1/models/download", {
    method: "POST",
    body: JSON.stringify({
      repo_id: payload.repo_id,
      filename: payload.filename,
      size_bytes: payload.size_bytes ?? null,
      license: payload.license ?? null,
      hf_token: payload.hf_token?.trim() || null,
    }),
  });
}

export function resumeModelDownload(
  jobId: string,
  hfToken?: string,
): Promise<{ job: DownloadJobItem }> {
  return requestJson<{ job: DownloadJobItem }>(`/api/v1/models/downloads/${jobId}/resume`, {
    method: "POST",
    body: JSON.stringify({ hf_token: hfToken?.trim() || null }),
  });
}

export function cancelModelDownload(
  jobId: string,
  deletePartial = false,
): Promise<{ job: DownloadJobItem }> {
  const qs = deletePartial ? "?delete_partial=true" : "";
  return requestJson<{ job: DownloadJobItem }>(`/api/v1/models/downloads/${jobId}${qs}`, {
    method: "DELETE",
  });
}

export function fetchRuntimes(): Promise<{ runtimes: RuntimeItem[] }> {
  return requestJson<{ runtimes: RuntimeItem[] }>("/api/v1/runtimes");
}

export function detectRuntimes(): Promise<{ runtimes: RuntimeItem[] }> {
  return requestJson<{ runtimes: RuntimeItem[] }>("/api/v1/runtimes/detect", {
    method: "POST",
  });
}

export interface OllamaModelInfo {
  name: string;
  size_bytes: number | null;
  quantization: string | null;
  parameters: string | null;
  family: string | null;
}

export function fetchOllamaModels(): Promise<{
  endpoint: string;
  available: boolean;
  version: string | null;
  models: OllamaModelInfo[];
}> {
  return requestJson("/api/v1/runtimes/ollama/models");
}

export function syncOllamaModels(): Promise<{
  endpoint: string;
  synced_count: number;
  models: { id: string; name: string }[];
}> {
  return requestJson("/api/v1/runtimes/ollama/sync-models", {
    method: "POST",
  });
}

export interface RegisterRemoteRuntimePayload {
  name: string;
  endpoint: string;
  api_key?: string;
}

export function registerRemoteRuntime(
  payload: RegisterRemoteRuntimePayload,
): Promise<{ runtime: RuntimeItem }> {
  return requestJson<{ runtime: RuntimeItem }>("/api/v1/runtimes/remote", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export type ColabSourceType = "hf_repo" | "gguf_url";

export type NotebookTarget = "colab" | "kaggle";

export interface GenerateColabNotebookPayload {
  source_type: ColabSourceType;
  target?: NotebookTarget;
  hf_repo?: string;
  hf_quant?: string;
  gguf_url?: string;
  gguf_filename?: string;
  hf_token?: string;
  model_name?: string;
  ctx_size?: number;
  parallel?: number;
  max_session_minutes?: number;
  idle_timeout_minutes?: number;
}

export interface ColabNotebookResponse {
  target?: NotebookTarget;
  filename: string;
  notebook: Record<string, unknown>;
  notebook_json: string;
  script: string;
  api_key: string;
  model_name: string;
  source_type: ColabSourceType;
  source_summary: string;
  local_port: number;
  ctx_size: number;
  parallel: number;
  max_session_minutes: number;
  idle_timeout_minutes: number;
}

export function generateColabNotebook(
  payload: GenerateColabNotebookPayload,
): Promise<ColabNotebookResponse> {
  return requestJson<ColabNotebookResponse>("/api/v1/runtimes/colab/notebook", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteRuntime(runtimeId: string): Promise<{ deleted: boolean; id: string }> {
  return requestJson<{ deleted: boolean; id: string }>(`/api/v1/runtimes/${runtimeId}`, {
    method: "DELETE",
  });
}

export interface StartRuntimePayload {
  model_id?: string;
  preset_name?: string;
  ctx_size?: number;
  n_gpu_layers?: string;
  parallel?: number;
  flash_attn?: "auto" | "on" | "off";
  cache_type_k?: string;
  cache_type_v?: string;
  device?: string;
  threads?: number;
  fit?: "on" | "off";
  fit_target?: number;
  fit_ctx?: number;
  mmproj_offload?: boolean;
  image_max_tokens?: number;
  reasoning?: "on" | "off" | "auto";
  embeddings?: boolean;
  pooling?: "none" | "mean" | "cls" | "last" | "rank";
  temp?: number;
  top_p?: number;
  top_k?: number;
  min_p?: number;
  presence_penalty?: number;
  repeat_penalty?: number;
  spec_type?: string;
  spec_ngram_mod_n_match?: number;
  spec_ngram_mod_n_min?: number;
  spec_ngram_mod_n_max?: number;
  jinja?: boolean;
  remote_model_name?: string;
  replace_active?: boolean;
  save_profile?: boolean;
}

export function startRuntime(
  runtimeId: string,
  payload: StartRuntimePayload,
): Promise<{ instance: RuntimeInstanceItem }> {
  return requestJson<{ instance: RuntimeInstanceItem }>(`/api/v1/runtimes/${runtimeId}/start`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function stopRuntime(
  runtimeId: string,
  instanceId?: string,
): Promise<{ instance: RuntimeInstanceItem }> {
  return requestJson<{ instance: RuntimeInstanceItem }>(`/api/v1/runtimes/${runtimeId}/stop`, {
    method: "POST",
    body: JSON.stringify({ instance_id: instanceId ?? null }),
  });
}

export function restartRuntime(
  runtimeId: string,
  instanceId?: string,
): Promise<{ instance: RuntimeInstanceItem }> {
  return requestJson<{ instance: RuntimeInstanceItem }>(`/api/v1/runtimes/${runtimeId}/restart`, {
    method: "POST",
    body: JSON.stringify({ instance_id: instanceId ?? null }),
  });
}

export function fetchRuntimeLogs(runtimeId: string, lines = 120): Promise<LogsResponse> {
  return requestJson<LogsResponse>(`/api/v1/runtimes/${runtimeId}/logs?lines=${lines}`);
}

export function checkRuntimeHealth(
  runtimeId: string,
  instanceId?: string,
): Promise<{
  instance_id: string;
  state: string;
  http_status: number | null;
  detail: string | null;
  pid: number | null;
  port: number | null;
}> {
  const qs = instanceId ? `?instance_id=${encodeURIComponent(instanceId)}` : "";
  return requestJson(`/api/v1/runtimes/${runtimeId}/health${qs}`);
}

export function testRuntimeCompletion(
  runtimeId: string,
  prompt: string,
  maxTokens = 64,
): Promise<{ instance_id: string; model_id: string; content: string }> {
  return requestJson<{ instance_id: string; model_id: string; content: string }>(
    `/api/v1/runtimes/${runtimeId}/test-completion`,
    {
      method: "POST",
      body: JSON.stringify({ prompt, max_tokens: maxTokens }),
    },
  );
}

export function fetchAliases(): Promise<{ aliases: AliasItem[] }> {
  return requestJson<{ aliases: AliasItem[] }>("/api/v1/aliases");
}

export function createAlias(payload: {
  alias: string;
  model_id: string;
  priority?: number;
}): Promise<{ alias: AliasItem }> {
  return requestJson<{ alias: AliasItem }>("/api/v1/aliases", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteAlias(aliasId: string): Promise<{ deleted: boolean; id: string }> {
  return requestJson<{ deleted: boolean; id: string }>(`/api/v1/aliases/${aliasId}`, {
    method: "DELETE",
  });
}

export function updateAlias(
  aliasId: string,
  payload: {
    model_id?: string;
    runtime_instance_id?: string;
    fallback_alias?: string | null;
    enabled?: boolean;
    priority?: number;
  },
): Promise<{ alias: AliasItem }> {
  return requestJson<{ alias: AliasItem }>(`/api/v1/aliases/${aliasId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function activateAlias(aliasId: string): Promise<{ alias: AliasItem }> {
  return requestJson<{ alias: AliasItem }>(`/api/v1/aliases/${aliasId}/activate`, {
    method: "POST",
  });
}

export function fetchApiKeyInfo(reveal = false): Promise<ApiKeyInfo> {
  return requestJson<ApiKeyInfo>(`/api/v1/settings/api-key?reveal=${reveal ? "true" : "false"}`);
}

export function rotateApiKey(): Promise<ApiKeyInfo> {
  return requestJson<ApiKeyInfo>("/api/v1/settings/api-key/rotate", {
    method: "POST",
  });
}

export interface ConfigureOpenCodePayload {
  scope: "global" | "project";
  project_dir?: string;
  alias: string;
  context_limit: number;
  output_limit: number;
  set_default_model: boolean;
}

export interface ConfigureOpenCodeResponse {
  path: string;
  backup_path: string | null;
  updated_existing: boolean;
  alias: string;
  model: string;
  gateway_url: string;
}

export function configureOpenCode(
  payload: ConfigureOpenCodePayload,
): Promise<ConfigureOpenCodeResponse> {
  return requestJson<ConfigureOpenCodeResponse>("/api/v1/settings/integrations/opencode", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchRecentRequests(limit = 15): Promise<{ requests: GatewayRequestItem[] }> {
  return requestJson<{ requests: GatewayRequestItem[] }>(`/api/v1/system/requests?limit=${limit}`);
}
