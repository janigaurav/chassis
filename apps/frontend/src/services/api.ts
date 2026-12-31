import type { SettingsResponse, SystemHealth, SystemInfo } from "../types/system";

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
