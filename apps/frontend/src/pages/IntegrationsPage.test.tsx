import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { IntegrationsPage } from "./IntegrationsPage";
import type { AliasItem, ModelItem, RuntimeItem } from "../types/system";

const modelA: ModelItem = {
  id: "m-1",
  name: "Qwen3-4B-Instruct",
  provider: "local_filesystem",
  repository: null,
  filename: "Qwen3-4B-Instruct.gguf",
  local_path: "C:\\Models\\Qwen3-4B-Instruct.gguf",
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

const modelB: ModelItem = {
  ...modelA,
  id: "m-2",
  name: "Qwen3-4B-Q4_K_M",
  filename: "Qwen3-4B-Q4_K_M.gguf",
  local_path: "C:\\Models\\Qwen3-4B-Q4_K_M.gguf",
};

const aliasUnready: AliasItem = {
  id: "a-1",
  alias: "coding-fast",
  model_id: "m-1",
  model_name: "Qwen3-4B-Instruct",
  runtime_instance_id: null,
  runtime_type: "llama.cpp",
  runtime_status: "stopped",
  endpoint: null,
  ready: false,
  enabled: true,
  priority: 100,
  created_at: "2027-01-01T00:00:00Z",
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

describe("IntegrationsPage alias switching", () => {
  it("changes alias target inline and binds to the active running model in one click", async () => {
    const onRefresh = vi.fn();
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/aliases/a-1" && init?.method === "PUT") {
        return new Response(
          JSON.stringify({ alias: { ...aliasUnready, model_id: "m-2", ready: true } }),
          { status: 200 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <IntegrationsPage
        aliases={[aliasUnready]}
        models={[modelA, modelB]}
        runtimes={[runtimeWithActiveB]}
        apiKeyInfo={null}
        onRefresh={onRefresh}
        onApiKeyUpdated={vi.fn()}
      />,
    );

    const targetSelect = screen.getByLabelText("Target model for coding-fast");
    fireEvent.change(targetSelect, { target: { value: "m-2" } });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/aliases/a-1",
        expect.objectContaining({
          method: "PUT",
          body: JSON.stringify({ model_id: "m-2" }),
        }),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: "Use active (Qwen3-4B-Q4_K_M)" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/aliases/a-1",
        expect.objectContaining({
          method: "PUT",
          body: JSON.stringify({ model_id: "m-2", runtime_instance_id: "inst-b" }),
        }),
      );
    });
    expect(onRefresh).toHaveBeenCalledTimes(2);

    const helpBtn = screen.getByRole("button", { name: "Help: Model Aliases" });
    fireEvent.click(helpBtn);
    expect(screen.getByRole("tooltip")).toHaveTextContent(/Stable model names/i);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });

  it("shows disabled Active state on already-ready aliases", () => {
    render(
      <IntegrationsPage
        aliases={[{ ...aliasUnready, ready: true, runtime_status: "ready" }]}
        models={[modelA]}
        runtimes={[runtimeWithActiveB]}
        apiKeyInfo={null}
        onRefresh={vi.fn()}
        onApiKeyUpdated={vi.fn()}
      />,
    );
    const activeBtn = screen.getByRole("button", { name: "Active" });
    expect(activeBtn).toBeDisabled();
  });
});
