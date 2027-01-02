import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { IntegrationsPage } from "./IntegrationsPage";
import type { ModelItem, RuntimeItem } from "../types/system";

const modelB: ModelItem = {
  id: "m-2",
  name: "Qwen3-4B-Q4_K_M",
  provider: "local_filesystem",
  repository: null,
  filename: "Qwen3-4B-Q4_K_M.gguf",
  local_path: "C:\\Models\\Qwen3-4B-Q4_K_M.gguf",
  mmproj_path: null,
  file_exists: true,
  format: "GGUF",
  quantization: "Q4_K_M",
  architecture: null,
  parameters: "4B",
  context_length: null,
  file_size_bytes: 2500000000,
  license: null,
  download_status: "completed",
  created_at: "2027-01-01T00:00:00Z",
  updated_at: "2027-01-01T00:00:00Z",
};

const runtimeWithActiveB: RuntimeItem = {
  id: "rt-1",
  name: "llama.cpp",
  type: "llama.cpp",
  version: "1.2.0",
  build: null,
  executable_path: "llama-server.exe",
  endpoint: null,
  status: "discovered",
  managed: true,
  available: true,
  devices: [],
  backends: ["cpu"],
  active_instance: {
    id: "inst-b",
    runtime_id: "rt-1",
    model_id: "m-2",
    model_name: "Qwen3-4B-Q4_K_M",
    pid: 1234,
    port: 8081,
    endpoint: "http://127.0.0.1:8081",
    status: "ready",
    config: { ctx_size: 8192 },
    started_at: "2027-01-01T00:00:00Z",
    last_health_check: "2027-01-01T00:00:01Z",
    last_error: null,
    log_path: null,
  },
  recent_instances: [],
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("IntegrationsPage", () => {
  it("shows chassis-default target, configures OpenCode, and switches to curl snippet", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/settings/integrations/opencode" && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            path: "C:\\demo\\opencode.json",
            backup_path: null,
            updated_existing: false,
            alias: "chassis-default",
            model: "chassis/chassis-default",
            gateway_url: "http://127.0.0.1:4000/v1",
          }),
          { status: 200 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <IntegrationsPage
        models={[modelB]}
        runtimes={[runtimeWithActiveB]}
        apiKeyInfo={null}
        onApiKeyUpdated={vi.fn()}
      />,
    );

    expect(screen.getByText("Gateway Model Target")).toBeInTheDocument();
    expect(screen.getByText("Qwen3-4B-Q4_K_M (llama.cpp)")).toBeInTheDocument();
    expect(screen.getByText(/"model": "chassis\/chassis-default"/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Configure OpenCode" }));
    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(
        "OpenCode configured at C:\\demo\\opencode.json.",
      );
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/settings/integrations/opencode",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          scope: "global",
          alias: "chassis-default",
          context_limit: 8192,
          output_limit: 2048,
          set_default_model: true,
        }),
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "curl" }));
    expect(screen.getByText(/"model":"chassis-default"/)).toBeInTheDocument();

    const helpBtn = screen.getByRole("button", { name: "Help: Gateway Model Target" });
    fireEvent.click(helpBtn);
    expect(screen.getByRole("tooltip")).toHaveTextContent(/chassis-default/i);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });

  it("shows unloaded state when no runtime is active", () => {
    render(
      <IntegrationsPage
        models={[modelB]}
        runtimes={[{ ...runtimeWithActiveB, active_instance: null }]}
        apiKeyInfo={null}
        onApiKeyUpdated={vi.fn()}
      />,
    );
    expect(screen.getByText("unloaded")).toBeInTheDocument();
    expect(screen.getByText("No model loaded (start one on Runtimes)")).toBeInTheDocument();
  });
});
