import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RemoteRuntimesSection } from "./RemoteRuntimesSection";
import type { ModelItem, RuntimeItem } from "../types/system";

const model: ModelItem = {
  id: "model-1",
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
  created_at: "2026-12-31T00:00:00Z",
  updated_at: "2026-12-31T00:00:00Z",
};

const remoteRuntime: RuntimeItem = {
  id: "rt-remote",
  name: "Colab GPU",
  type: "remote_openai",
  version: "remote",
  build: null,
  executable_path: null,
  endpoint: "https://gpu.example.com",
  status: "discovered",
  managed: false,
  available: true,
  devices: [],
  backends: ["remote"],
  active_instance: null,
  recent_instances: [],
};

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), { status });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("RemoteRuntimesSection", () => {
  it("registers a remote runtime with its endpoint and API key", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({ runtime: remoteRuntime }),
    );
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(<RemoteRuntimesSection runtimes={[]} models={[model]} onRefresh={onRefresh} />);

    fireEvent.change(screen.getByLabelText("Runtime Name"), {
      target: { value: "Colab GPU" },
    });
    fireEvent.change(screen.getByLabelText("Endpoint URL"), {
      target: { value: "https://gpu.example.com/v1" },
    });
    fireEvent.change(screen.getByLabelText("API Key (optional)"), {
      target: { value: "hf_secret" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save remote runtime" }));

    await waitFor(() => {
      expect(onRefresh).toHaveBeenCalled();
    });
    expect(screen.getByText("Remote runtime 'Colab GPU' saved.")).toBeInTheDocument();

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/runtimes/remote");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({
      name: "Colab GPU",
      endpoint: "https://gpu.example.com/v1",
      api_key: "hf_secret",
    });
  });

  it("connects a model and controls an active remote instance", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/runtimes/rt-remote/start") {
        return jsonResponse({ instance: { id: "inst-1", status: "ready" } });
      }
      if (url.startsWith("/api/v1/runtimes/rt-remote/health")) {
        return jsonResponse({
          instance_id: "inst-1",
          state: "ready",
          http_status: 200,
          detail: "ready",
          pid: null,
          port: null,
        });
      }
      if (url === "/api/v1/runtimes/rt-remote/restart") {
        return jsonResponse({ instance: { id: "inst-2", status: "ready" } });
      }
      if (url === "/api/v1/runtimes/rt-remote/stop") {
        return jsonResponse({ instance: { id: "inst-1", status: "stopped" } });
      }
      if (url === "/api/v1/runtimes/rt-remote" && init?.method === "DELETE") {
        return jsonResponse({ deleted: true, id: "rt-remote" });
      }
      if (url === "/api/v1/runtimes/rt-remote/test-completion") {
        return jsonResponse({ instance_id: "inst-1", model_id: "model-1", content: "OK" });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    const { rerender } = render(
      <RemoteRuntimesSection
        runtimes={[remoteRuntime]}
        models={[model]}
        onRefresh={onRefresh}
      />,
    );

    fireEvent.change(screen.getByLabelText("Remote model ID"), {
      target: { value: "Qwen/Qwen3-4B-Instruct" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Connect model" }));

    await waitFor(() => {
      const startCall = fetchMock.mock.calls.find(
        ([url]) => url === "/api/v1/runtimes/rt-remote/start",
      );
      expect(startCall).toBeTruthy();
      expect(JSON.parse(String(startCall?.[1]?.body))).toEqual({
        model_id: "model-1",
        remote_model_name: "Qwen/Qwen3-4B-Instruct",
      });
    });

    const activeRuntime: RuntimeItem = {
      ...remoteRuntime,
      active_instance: {
        id: "inst-1",
        runtime_id: "rt-remote",
        model_id: "model-1",
        model_name: "Qwen3-4B-Q4_K_M",
        pid: null,
        port: null,
        endpoint: "https://gpu.example.com",
        status: "ready",
        config: { remote_model_name: "Qwen/Qwen3-4B-Instruct" },
        started_at: "2026-12-31T00:00:00Z",
        last_health_check: "2026-12-31T00:00:01Z",
        last_error: null,
        log_path: null,
      },
    };
    rerender(
      <RemoteRuntimesSection
        runtimes={[activeRuntime]}
        models={[model]}
        onRefresh={onRefresh}
      />,
    );

    expect(screen.getByText("Qwen/Qwen3-4B-Instruct")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Check health" }));
    await waitFor(() => {
      expect(screen.getByText(/Health check for 'Colab GPU': ready/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => {
      expect(screen.getByText("OK")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Restart" }));
    await waitFor(() => {
      expect(screen.getByText("Reconnected 'Colab GPU'.")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => {
      expect(
        screen.getByText("Disconnected 'Colab GPU' (cloud worker was not terminated)."),
      ).toBeInTheDocument();
    });

    fireEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
    await waitFor(() => {
      expect(screen.getByText("Removed remote runtime 'Colab GPU'.")).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/runtimes/rt-remote",
      expect.objectContaining({ method: "DELETE" }),
    );
  });

  it("warns about unencrypted HTTP endpoints except for local addresses", () => {
    render(<RemoteRuntimesSection runtimes={[]} models={[model]} onRefresh={vi.fn()} />);

    const endpointInput = screen.getByLabelText("Endpoint URL");
    fireEvent.change(endpointInput, { target: { value: "http://gpu.example.com/v1" } });
    expect(screen.getByText(/this endpoint uses unencrypted HTTP/i)).toBeInTheDocument();

    fireEvent.change(endpointInput, { target: { value: "http://127.0.0.1:8000" } });
    expect(screen.queryByText(/this endpoint uses unencrypted HTTP/i)).not.toBeInTheDocument();

    fireEvent.change(endpointInput, { target: { value: "http://[::1]:8000" } });
    expect(screen.queryByText(/this endpoint uses unencrypted HTTP/i)).not.toBeInTheDocument();

    fireEvent.change(endpointInput, { target: { value: "https://gpu.example.com" } });
    expect(screen.queryByText(/this endpoint uses unencrypted HTTP/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Hugging Face Router" }));
    expect(screen.getByLabelText("Runtime Name")).toHaveValue("Hugging Face Router");
    expect(endpointInput).toHaveValue("https://router.huggingface.co/v1");
    expect(screen.getByText(/Inference Providers permission/i)).toBeInTheDocument();
    expect(screen.getByText(/HTTP 402/i)).toBeInTheDocument();

    const { rerender } = render(
      <RemoteRuntimesSection runtimes={[]} models={[model]} onRefresh={vi.fn()} />,
    );
    rerender(
      <RemoteRuntimesSection
        runtimes={[{ ...remoteRuntime, endpoint: "http://10.0.0.5:8000" }]}
        models={[model]}
        onRefresh={vi.fn()}
      />,
    );
    expect(
      screen.getByText("Unencrypted HTTP endpoint: prompts and API keys travel without TLS."),
    ).toBeInTheDocument();
  });

  it("shows recent failed connection attempts", () => {
    const runtimeWithFailure: RuntimeItem = {
      ...remoteRuntime,
      recent_instances: [
        {
          id: "inst-failed",
          runtime_id: "rt-remote",
          model_id: "model-1",
          model_name: "Qwen3-4B-Q4_K_M",
          pid: null,
          port: null,
          endpoint: "https://gpu.example.com",
          status: "failed",
          config: { remote_model_name: "Qwen/Qwen3-4B-Instruct" },
          started_at: "2026-12-31T05:00:00Z",
          last_health_check: null,
          last_error: "Remote endpoint rejected the API key.",
          log_path: null,
        },
        {
          id: "inst-stopped",
          runtime_id: "rt-remote",
          model_id: "model-1",
          model_name: "Qwen3-4B-Q4_K_M",
          pid: null,
          port: null,
          endpoint: "https://gpu.example.com",
          status: "stopped",
          config: {},
          started_at: "2026-12-30T05:00:00Z",
          last_health_check: null,
          last_error: null,
          log_path: null,
        },
      ],
    };

    render(
      <RemoteRuntimesSection
        runtimes={[runtimeWithFailure]}
        models={[model]}
        onRefresh={vi.fn()}
      />,
    );

    expect(screen.getByText("Recent activity")).toBeInTheDocument();
    expect(screen.getByText("failed")).toBeInTheDocument();
    expect(screen.getByText("stopped")).toBeInTheDocument();
    expect(screen.getByText("Remote endpoint rejected the API key.")).toBeInTheDocument();
  });

  it("edits a runtime and explicitly replaces or removes its stored API key", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => jsonResponse({ runtime: remoteRuntime }));
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(
      <RemoteRuntimesSection
        runtimes={[remoteRuntime]}
        models={[model]}
        onRefresh={onRefresh}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit Colab GPU" }));
    expect(screen.getByText("Edit Remote Runtime")).toBeInTheDocument();
    expect(screen.getByLabelText("Runtime Name")).toHaveValue("Colab GPU");
    expect(screen.getByLabelText("Endpoint URL")).toHaveValue("https://gpu.example.com");

    fireEvent.change(screen.getByLabelText("API Key (optional)"), {
      target: { value: "hf_new_secret" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => {
      expect(
        screen.getByText("Updated remote runtime 'Colab GPU' with a new API key."),
      ).toBeInTheDocument();
    });
    let registerCall = fetchMock.mock.calls.at(-1);
    expect(registerCall?.[0]).toBe("/api/v1/runtimes/remote");
    expect(JSON.parse(String(registerCall?.[1]?.body))).toEqual({
      name: "Colab GPU",
      endpoint: "https://gpu.example.com",
      api_key: "hf_new_secret",
    });

    fireEvent.click(screen.getByRole("button", { name: "Edit Colab GPU" }));
    const removeKeyCheckbox = screen.getByLabelText("Remove stored API key");
    fireEvent.click(removeKeyCheckbox);
    expect(removeKeyCheckbox).toBeChecked();
    expect(screen.getByLabelText("API Key (optional)")).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => {
      expect(
        screen.getByText("Updated remote runtime 'Colab GPU' and removed its stored API key."),
      ).toBeInTheDocument();
    });
    registerCall = fetchMock.mock.calls.at(-1);
    expect(JSON.parse(String(registerCall?.[1]?.body))).toEqual({
      name: "Colab GPU",
      endpoint: "https://gpu.example.com",
      api_key: "",
    });
  });

  it("connects a remote model by Remote model ID when no local models exist", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/runtimes/rt-remote/start") {
        return jsonResponse({ instance: { id: "inst-remote", status: "ready" } });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(
      <RemoteRuntimesSection
        runtimes={[remoteRuntime]}
        models={[]}
        onRefresh={onRefresh}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Cloud / Custom API" }));
    expect(screen.getByLabelText("Runtime Name")).toHaveValue("Cloud API");

    const connectBtn = screen.getByRole("button", { name: "Connect model" });
    expect(connectBtn).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Remote model ID"), {
      target: { value: "gpt-4o-mini" },
    });
    expect(connectBtn).toBeEnabled();
    fireEvent.click(connectBtn);

    await waitFor(() => {
      const startCall = fetchMock.mock.calls.find(
        ([url]) => url === "/api/v1/runtimes/rt-remote/start",
      );
      expect(startCall).toBeTruthy();
      expect(JSON.parse(String(startCall?.[1]?.body))).toEqual({
        remote_model_name: "gpt-4o-mini",
      });
    });
  });
});
