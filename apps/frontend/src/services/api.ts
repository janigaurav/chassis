import type {
  LogsResponse,
  ModelItem,
  RuntimeInstanceItem,
  RuntimeItem,
  SettingsResponse,
  SystemHealth,
  SystemInfo,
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
      const data = (await response.json()) as { detail?: string };
      if (data.detail) {
        message = data.detail;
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
): Promise<{ imported_count: number; models: ModelItem[] }> {
  return requestJson<{ imported_count: number; models: ModelItem[] }>("/api/v1/models/import", {
    method: "POST",
    body: JSON.stringify({ path, recursive }),
  });
}

export function deleteModel(modelId: string): Promise<{ deleted: boolean; id: string }> {
  return requestJson<{ deleted: boolean; id: string }>(`/api/v1/models/${modelId}`, {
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

export interface StartRuntimePayload {
  model_id: string;
  ctx_size?: number;
  n_gpu_layers?: string;
  parallel?: number;
  flash_attn?: "auto" | "on" | "off";
  cache_type_k?: string;
  cache_type_v?: string;
  device?: string;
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
