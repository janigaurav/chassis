import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RuntimesPage } from "./RuntimesPage";

const baseModel = {
  id: "m-1",
  name: "Qwen3-4B",
  provider: "local_filesystem",
  repository: null,
  filename: "Qwen3-4B.gguf",
  local_path: "C:\\Models\\Qwen3-4B.gguf",
  mmproj_path: null,
  file_exists: true,
  format: "GGUF",
  quantization: "Q4_K_M",
  architecture: null,
  parameters: "4B",
  context_length: null,
  file_size_bytes: 2_500_000_000,
  license: null,
  download_status: "completed",
  profile: {},
  created_at: "2026-12-31T00:00:00Z",
  updated_at: "2026-12-31T00:00:00Z",
};

const baseRuntime = {
  id: "rt-1",
  name: "llama.cpp",
  type: "llama.cpp",
  version: "1.2.0-dev",
  build: "13709",
  executable_path: "C:\\llama-server.exe",
  endpoint: null,
  status: "discovered",
  managed: true,
  available: true,
  devices: [],
  backends: ["cpu", "vulkan"],
  active_instance: null,
  recent_instances: [],
};

describe("RuntimesPage polish", () => {
  it("shows last launch error when no active instance is running", () => {
    render(
      <RuntimesPage
        runtimes={[
          {
            ...baseRuntime,
            recent_instances: [
              {
                id: "inst-fail",
                runtime_id: "rt-1",
                model_id: "m-1",
                model_name: "Qwen3-4B",
                pid: 999,
                port: 8081,
                endpoint: null,
                status: "failed",
                config: {},
                started_at: "2026-12-31T00:00:00Z",
                last_health_check: null,
                last_error: "CUDA out of memory while loading model",
                log_path: null,
              },
            ],
          },
        ]}
        models={[baseModel]}
        presets={[]}
        preselectedModelId={null}
        onRefresh={async () => {}}
        onOpenLogs={() => {}}
      />,
    );

    expect(screen.getByRole("alert")).toHaveTextContent("CUDA out of memory while loading model");
    expect(screen.getByRole("button", { name: "Show local hardware" })).toBeInTheDocument();
  });

  it("expands folded local hardware details on demand", () => {
    render(
      <RuntimesPage
        runtimes={[baseRuntime]}
        models={[baseModel]}
        presets={[]}
        info={{
          os: { system: "Windows", release: "11", version: "10.0", architecture: "AMD64" },
          cpu: { model: "Ryzen Test CPU", physical_cores: 6, logical_cores: 12, usage_percent: 10 },
          memory: {
            total_bytes: 16 * 1024 ** 3,
            available_bytes: 8 * 1024 ** 3,
            used_bytes: 8 * 1024 ** 3,
            used_percent: 50,
          },
          disk: {
            path: "models",
            total_bytes: 500 * 1024 ** 3,
            free_bytes: 200 * 1024 ** 3,
            used_bytes: 300 * 1024 ** 3,
          },
          gpus: [],
          devices: [],
          available_backends: ["cpu", "vulkan"],
          hardware_detection_note: "Baseline",
        }}
        preselectedModelId={null}
        onRefresh={async () => {}}
        onOpenLogs={() => {}}
      />,
    );

    expect(screen.queryByText("Ryzen Test CPU")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show local hardware" }));
    expect(screen.getByText("Ryzen Test CPU")).toBeInTheDocument();
  });

  it("uses persisted default context/parallel and validates invalid context size", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    render(
      <RuntimesPage
        runtimes={[baseRuntime]}
        models={[baseModel]}
        presets={[
          {
            name: "fast-preset",
            model_id: "m-1",
            model_name: "Qwen3-4B",
            source_file: "models.ini",
            profile: { cache_type_k: "q4_1", cache_type_v: "q8_0" },
          },
        ]}
        preselectedModelId={null}
        defaultContextLength={16384}
        defaultParallelSlots={2}
        onRefresh={async () => {}}
        onOpenLogs={() => {}}
      />,
    );

    const ctxSelect = screen.getByLabelText("Context Size") as HTMLSelectElement;
    const parallelInput = screen.getByLabelText("Parallel Slots") as HTMLInputElement;
    expect(ctxSelect.value).toBe("16384");
    expect(parallelInput.value).toBe("2");

    expect(screen.getByRole("option", { name: "Custom / saved model profile" })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("models.ini Preset"), {
      target: { value: "fast-preset" },
    });
    expect((screen.getByLabelText("KV Cache Type (K)") as HTMLSelectElement).value).toBe("q4_1");
    expect((screen.getByLabelText("KV Cache Type (V)") as HTMLSelectElement).value).toBe("q8_0");

    fireEvent.change(ctxSelect, { target: { value: "custom" } });
    const ctxInput = screen.getByLabelText("Context Size") as HTMLInputElement;
    fireEvent.change(ctxInput, { target: { value: "128" } });
    fireEvent.submit(ctxInput.closest("form")!);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Context size must be between 256 and 1,048,576 tokens.",
      );
    });
    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });
});
