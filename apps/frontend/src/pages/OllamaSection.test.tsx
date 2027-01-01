import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OllamaSection } from "./OllamaSection";
import type { ModelItem, RuntimeItem } from "../types/system";

const ollamaRuntime: RuntimeItem = {
  id: "rt-ollama",
  name: "Ollama",
  type: "ollama",
  version: "0.6.5",
  build: null,
  executable_path: null,
  endpoint: "http://127.0.0.1:11434",
  status: "discovered",
  managed: false,
  available: true,
  devices: [],
  backends: ["ollama"],
  active_instance: null,
  recent_instances: [],
};

const ollamaModel: ModelItem = {
  id: "m-ollama-1",
  name: "qwen2.5-coder:7b",
  provider: "ollama",
  repository: null,
  filename: "qwen2.5-coder:7b",
  local_path: null,
  mmproj_path: null,
  file_exists: false,
  format: "Ollama",
  quantization: "Q4_K_M",
  architecture: "qwen2",
  parameters: "7.6B",
  context_length: null,
  file_size_bytes: 4683087332,
  license: null,
  download_status: "completed",
  created_at: "2027-01-01T00:00:00Z",
  updated_at: "2027-01-01T00:00:00Z",
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("OllamaSection", () => {
  it("syncs pulled models and connects the selected Ollama model", async () => {
    const onRefresh = vi.fn().mockResolvedValue(undefined);
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/runtimes/ollama/sync-models" && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            endpoint: "http://127.0.0.1:11434",
            synced_count: 1,
            models: [{ id: "m-ollama-1", name: "qwen2.5-coder:7b" }],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/runtimes/rt-ollama/start" && init?.method === "POST") {
        return new Response(JSON.stringify({ instance: { id: "inst-o1", status: "ready" } }), {
          status: 200,
        });
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <OllamaSection
        runtimes={[ollamaRuntime]}
        models={[ollamaModel]}
        onRefresh={onRefresh}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Sync Ollama models" }));
    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(
        "Synced 1 Ollama model(s) from http://127.0.0.1:11434.",
      );
    });

    fireEvent.click(screen.getByRole("button", { name: "Connect Ollama" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/runtimes/rt-ollama/start",
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("shows offline guidance when Ollama is not running", () => {
    render(
      <OllamaSection
        runtimes={[{ ...ollamaRuntime, available: false, version: null, status: "unavailable" }]}
        models={[]}
        onRefresh={vi.fn()}
      />,
    );
    expect(screen.getByText("not running")).toBeInTheDocument();
    expect(screen.getByText("ollama serve")).toBeInTheDocument();
  });
});
