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
    telemetry: boolean;
  };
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
  gpus: unknown[];
  available_backends: string[];
  hardware_detection_note: string;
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
      telemetry: boolean;
    };
  };
  persisted: Record<string, unknown>;
}
