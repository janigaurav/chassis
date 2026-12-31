export interface SystemHealth {
  status: string;
  version: string;
  uptime_seconds: number;
  database: {
    status: string;
    path: string;
    error: string | null;
  };
  control_plane: {
    host: string;
    port: number;
  };
  gateway: {
    host: string;
    port: number;
    status: string;
  };
  privacy: {
    external_access: boolean;
    api_key_required?: boolean;
  };
}

export interface GpuDevice {
  name: string;
  vendor: string;
  vram_total_mb: number | null;
  vram_used_mb: number | null;
  backend: string | null;
}

export interface LlamaDevice {
  id: string;
  name: string;
  backend: string;
  vram_total_mb: number | null;
  vram_free_mb: number | null;
}

export interface SystemInfo {
  os: {
    system: string;
    release: string;
    version: string;
    architecture: string;
  };
  cpu: {
    model: string;
    physical_cores: number;
    logical_cores: number;
    usage_percent: number;
  };
  memory: {
    total_bytes: number;
    available_bytes: number;
    used_bytes: number;
    used_percent: number;
  };
  disk: {
    path: string;
    total_bytes: number;
    free_bytes: number;
    used_bytes: number;
  };
  gpus: GpuDevice[];
  devices?: LlamaDevice[];
  available_backends: string[];
  hardware_detection_note: string;
}

export interface ModelRuntimeProfile {
  preset_name?: string;
  device?: string;
  ctx_size?: number;
  n_gpu_layers?: string;
  parallel?: number;
  flash_attn?: "auto" | "on" | "off";
  cache_type_k?: string;
  cache_type_v?: string;
  fit?: "on" | "off";
  fit_target?: number;
  fit_ctx?: number;
  mmproj_offload?: boolean;
  image_max_tokens?: number;
  reasoning?: "on" | "off" | "auto";
  embeddings?: boolean;
  pooling?: string;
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
}

export interface LlamaPresetItem {
  name: string;
  model_id: string | null;
  model_name: string | null;
  source_file: string;
  profile: ModelRuntimeProfile;
}

export interface ModelItem {
  id: string;
  name: string;
  provider: string;
  repository: string | null;
  filename: string | null;
  local_path: string | null;
  mmproj_path: string | null;
  file_exists: boolean;
  format: string;
  quantization: string | null;
  architecture: string | null;
  parameters: string | null;
  context_length: number | null;
  file_size_bytes: number | null;
  license: string | null;
  download_status: string;
  profile?: ModelRuntimeProfile;
  created_at: string;
  updated_at: string;
}

export interface HfModelSearchItem {
  id: string;
  author: string;
  downloads: number;
  likes: number;
  last_modified: string | null;
  pipeline_tag: string | null;
  license: string | null;
  gated: boolean;
}

export interface HfGgufFileItem {
  filename: string;
  size_bytes: number | null;
  quantization: string | null;
  parameters: string | null;
  is_mmproj: boolean;
}

export interface HfRepoFilesResponse {
  repo_id: string;
  license: string | null;
  gated: boolean;
  downloads: number;
  files: HfGgufFileItem[];
  disk: {
    total_bytes: number;
    free_bytes: number;
    used_bytes: number;
  };
}

export interface DownloadJobItem {
  id: string;
  model_id: string;
  model_name: string;
  repository: string | null;
  filename: string | null;
  source_url: string;
  destination_path: string;
  total_bytes: number | null;
  downloaded_bytes: number;
  progress_percent: number | null;
  status: "queued" | "downloading" | "completed" | "cancelled" | "failed" | string;
  error: string | null;
  resumable: boolean;
}

export interface RuntimeInstanceItem {
  id: string;
  runtime_id: string;
  model_id: string;
  model_name: string | null;
  pid: number | null;
  port: number | null;
  endpoint: string | null;
  status: string;
  config: Record<string, unknown>;
  started_at: string | null;
  last_health_check: string | null;
  last_error: string | null;
  log_path: string | null;
}

export interface RuntimeCapabilities {
  streaming: boolean;
  tool_calling: boolean;
  vision: boolean;
  reasoning: boolean;
  embeddings: boolean;
  cancellation: boolean;
  managed_lifecycle: boolean;
}

export interface RuntimeItem {
  id: string;
  name: string;
  type: string;
  version: string | null;
  build: string | null;
  executable_path: string | null;
  endpoint: string | null;
  status: string;
  managed: boolean;
  available: boolean;
  devices: LlamaDevice[];
  backends: string[];
  capabilities?: RuntimeCapabilities | null;
  active_instance: RuntimeInstanceItem | null;
  recent_instances: RuntimeInstanceItem[];
}

export interface LogsResponse {
  instance_id?: string;
  log_path: string;
  lines: string[];
}

export interface AliasItem {
  id: string;
  alias: string;
  model_id: string;
  model_name: string | null;
  runtime_instance_id: string | null;
  runtime_type: string | null;
  runtime_status: string;
  endpoint: string | null;
  ready: boolean;
  enabled: boolean;
  priority: number;
  fallback_alias?: string | null;
  created_at: string;
}

export interface ApiKeyInfo {
  configured: boolean;
  prefix: string;
  api_key?: string | null;
  api_key_required: boolean;
  gateway_url: string;
}

export interface GatewayRequestItem {
  request_id: string;
  timestamp: string;
  alias: string;
  backend_type: string;
  status_code: number;
  duration_ms: number;
  stream: boolean;
  error_code: string | null;
  ttft_ms?: number | null;
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  tokens_per_second?: number | null;
}

export interface AliasMetricsSummary {
  alias: string;
  requests: number;
  errors: number;
  avg_duration_ms: number | null;
  avg_ttft_ms: number | null;
  avg_tokens_per_second: number | null;
  completion_tokens: number;
}

export interface BackendMetricsSummary {
  backend_type: string;
  requests: number;
  errors: number;
  avg_duration_ms: number | null;
  avg_tokens_per_second: number | null;
}

export interface SystemMetrics {
  timestamp: string;
  uptime_seconds: number;
  summary: {
    window_size: number | null;
    active_requests?: number;
    total_requests: number;
    success_count: number;
    error_count: number;
    cancelled_count: number;
    error_rate_percent: number;
    avg_duration_ms: number | null;
    p95_duration_ms: number | null;
    avg_ttft_ms: number | null;
    avg_tokens_per_second: number | null;
    total_prompt_tokens: number;
    total_completion_tokens: number;
    by_alias: AliasMetricsSummary[];
    by_backend: BackendMetricsSummary[];
  };
  requests: GatewayRequestItem[];
  host: {
    cpu_percent: number;
    memory_total_bytes: number;
    memory_used_bytes: number;
    memory_available_bytes: number;
    memory_used_percent: number;
    gpus: GpuDevice[];
  };
  runtimes: {
    id: string;
    name: string;
    type: string;
    status: string;
    model_name: string | null;
    endpoint: string | null;
  }[];
  privacy: {
    prompts_stored: boolean;
    local_only: boolean;
  };
}

export interface LocalVersionInfo {
  version: string;
  supported: boolean;
  reason: string | null;
  branch: string | null;
  current_commit: string | null;
  dirty: boolean;
}

export interface UpdateCommitItem {
  sha: string;
  subject: string;
  date: string;
}

export interface UpdateCheckResponse extends LocalVersionInfo {
  latest_commit: string | null;
  commits_behind: number;
  update_available: boolean;
  commits: UpdateCommitItem[];
  checked_at: string;
}

export interface UpdateStepResult {
  step: string;
  status: string;
  detail: string;
}

export interface UpdateApplyResponse {
  updated: boolean;
  previous_commit: string | null;
  current_commit: string | null;
  branch: string;
  backup_path: string;
  restored_files: string[];
  frontend_rebuilt: boolean;
  backend_synced: boolean;
  restart_required: boolean;
  steps: UpdateStepResult[];
}

export interface SettingsResponse {
  config: {
    app: {
      host: string;
      port: number;
      log_level: string;
    };
    gateway: {
      host: string;
      port: number;
      api_key_required: boolean;
    };
    storage: {
      database: string;
      models_directory: string;
      logs_directory: string;
    };
    runtimes: {
      llama_cpp: {
        enabled: boolean;
        executable: string;
        default_host: string;
        presets_file?: string | null;
      };
      ollama: {
        enabled: boolean;
        endpoint: string;
      };
    };
    defaults: {
      runtime: "llama_cpp" | "ollama";
      context_length: number;
      parallel_slots: number;
    };
    security: {
      external_access: boolean;
    };
  };
  persisted: Record<string, unknown>;
}
