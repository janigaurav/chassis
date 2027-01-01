import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ColabNotebookSection } from "./ColabNotebookSection";
import { RemoteRuntimesSection } from "./RemoteRuntimesSection";
import type { ModelItem, RuntimeItem } from "../types/system";

const notebookResponse = {
  filename: "chassis-colab-my-model.ipynb",
  notebook: { nbformat: 4, cells: [] },
  notebook_json: '{"nbformat": 4, "cells": []}',
  script: "print('hello')",
  api_key: "colab_generated_key",
  model_name: "my-model",
  source_type: "hf_repo" as const,
  source_summary: "HF repo unsloth/Qwen3-4B-GGUF (Q4_K_M)",
  local_port: 8080,
  ctx_size: 4096,
  parallel: 2,
  max_session_minutes: 120,
  idle_timeout_minutes: 30,
};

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

const createObjectUrlMock = vi.fn((_blob: Blob) => "blob:chassis-colab");
const revokeObjectUrlMock = vi.fn((_url: string) => undefined);

beforeEach(() => {
  createObjectUrlMock.mockClear();
  revokeObjectUrlMock.mockClear();
  Object.defineProperty(URL, "createObjectURL", {
    configurable: true,
    writable: true,
    value: createObjectUrlMock,
  });
  Object.defineProperty(URL, "revokeObjectURL", {
    configurable: true,
    writable: true,
    value: revokeObjectUrlMock,
  });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ColabNotebookSection", () => {
  it("defaults to the recommended T4 model and shows hardware guidance", () => {
    render(<ColabNotebookSection onGenerated={vi.fn()} />);

    expect(screen.getByLabelText("Hugging Face Repository")).toHaveValue(
      "unsloth/Qwen3.5-4B-GGUF",
    );
    expect(screen.getByLabelText("Quantization")).toHaveValue("Q4_K_M");
    expect(screen.getByLabelText("T4 Model Preset")).toHaveValue("balanced");
    expect(screen.getByText(/Recommended for free Colab/)).toBeInTheDocument();
    expect(screen.getByText(/16 GB GDDR6 VRAM/)).toBeInTheDocument();
    expect(screen.getByText(/Assignment is not guaranteed/)).toBeInTheDocument();
    expect(screen.getByText(/~61 tok\/s warm output/)).toBeInTheDocument();
    expect(screen.getByText(/CHASSIS_WARM_OUTPUT_TPS/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("T4 Model Preset"), {
      target: { value: "fast" },
    });
    expect(screen.getByLabelText("Hugging Face Repository")).toHaveValue(
      "unsloth/Qwen3.5-2B-GGUF",
    );
    expect(screen.getByLabelText("Quantization")).toHaveValue("Q4_K_M");

    fireEvent.change(screen.getByLabelText("Hugging Face Repository"), {
      target: { value: "acme/demo-GGUF" },
    });
    expect(screen.getByLabelText("T4 Model Preset")).toHaveValue("custom");
    expect(screen.getByLabelText("Hugging Face Repository")).toHaveValue("acme/demo-GGUF");
  });

  it("generates and downloads a Hugging Face Colab notebook bundle", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse(notebookResponse));
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    const onGenerated = vi.fn();

    render(<ColabNotebookSection onGenerated={onGenerated} />);

    fireEvent.change(screen.getByLabelText("Hugging Face Repository"), {
      target: { value: "unsloth/Qwen3-4B-GGUF" },
    });
    fireEvent.change(screen.getByLabelText("Hugging Face Token (optional)"), {
      target: { value: "hf_secret" },
    });
    fireEvent.change(screen.getByLabelText("Remote Model ID (optional)"), {
      target: { value: "my-model" },
    });
    fireEvent.change(screen.getByLabelText("Colab Context Size"), {
      target: { value: "4096" },
    });
    fireEvent.change(screen.getByLabelText("Colab Parallel Slots"), {
      target: { value: "2" },
    });
    fireEvent.change(screen.getByLabelText("Max Session Minutes"), {
      target: { value: "120" },
    });
    fireEvent.change(screen.getByLabelText("Idle Timeout Minutes"), {
      target: { value: "30" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate Colab notebook" }));

    await waitFor(() => {
      expect(onGenerated).toHaveBeenCalledWith({
        apiKey: "colab_generated_key",
        modelName: "my-model",
      });
    });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/runtimes/colab/notebook");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({
      source_type: "hf_repo",
      hf_repo: "unsloth/Qwen3-4B-GGUF",
      hf_quant: "Q4_K_M",
      hf_token: "hf_secret",
      model_name: "my-model",
      ctx_size: 4096,
      parallel: 2,
      max_session_minutes: 120,
      idle_timeout_minutes: 30,
    });

    expect(screen.getByRole("status")).toHaveTextContent(
      "Notebook chassis-colab-my-model.ipynb downloaded for model ID my-model.",
    );
    expect(createObjectUrlMock).toHaveBeenCalledTimes(1);
    const blob = createObjectUrlMock.mock.calls[0]?.[0];
    expect(blob?.type).toBe("application/x-ipynb+json");
    expect(clickSpy).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect(revokeObjectUrlMock).toHaveBeenCalledWith("blob:chassis-colab");
    });
  });

  it("supports direct GGUF URLs and validates required fields", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        jsonResponse({
          ...notebookResponse,
          filename: "chassis-colab-demo.ipynb",
          model_name: "demo",
          source_type: "gguf_url",
          source_summary: "GGUF URL https://example.com/demo.gguf",
        }),
      );
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const onGenerated = vi.fn();

    render(<ColabNotebookSection onGenerated={onGenerated} />);

    fireEvent.change(screen.getByLabelText("Model Source"), {
      target: { value: "gguf_url" },
    });
    expect(screen.getByLabelText("GGUF URL")).toBeInTheDocument();
    expect(screen.queryByLabelText("Hugging Face Repository")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Generate Colab notebook" }));
    expect(screen.getByRole("alert")).toHaveTextContent("GGUF URL is required.");
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("GGUF URL"), {
      target: { value: "https://example.com/demo.gguf" },
    });
    fireEvent.change(screen.getByLabelText("GGUF Filename (optional)"), {
      target: { value: "demo.gguf" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate Colab notebook" }));

    await waitFor(() => {
      expect(onGenerated).toHaveBeenCalledWith({
        apiKey: "colab_generated_key",
        modelName: "demo",
      });
    });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/runtimes/colab/notebook");
    expect(JSON.parse(String(init?.body))).toEqual({
      source_type: "gguf_url",
      gguf_url: "https://example.com/demo.gguf",
      gguf_filename: "demo.gguf",
      ctx_size: 8192,
      parallel: 2,
      max_session_minutes: 180,
      idle_timeout_minutes: 60,
    });
  });

  it("shows backend validation errors without calling onGenerated", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({ detail: "Hugging Face repository must look like 'owner/repo'." }, 400),
    );
    const onGenerated = vi.fn();

    render(<ColabNotebookSection onGenerated={onGenerated} />);
    fireEvent.change(screen.getByLabelText("Hugging Face Repository"), {
      target: { value: "bad repo" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate Colab notebook" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Hugging Face repository must look like 'owner/repo'.",
      );
    });
    expect(onGenerated).not.toHaveBeenCalled();
  });

  it("prefills the remote runtime API key and remote model ID from the generated notebook", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/runtimes/rt-remote/start") {
        return jsonResponse({ instance: { id: "inst-1", status: "ready" } });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(
      <RemoteRuntimesSection
        runtimes={[remoteRuntime]}
        models={[model]}
        onRefresh={onRefresh}
        colabPrefill={{ apiKey: "colab_generated_key", modelName: "Qwen3-4B-GGUF-Q4_K_M" }}
      />,
    );

    expect(screen.getByLabelText("API Key (optional)")).toHaveValue("colab_generated_key");
    expect(screen.getByLabelText("Remote model ID")).toHaveValue("Qwen3-4B-GGUF-Q4_K_M");
    expect(
      screen.getByText(/Generated Colab API key prefilled/),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Connect model" }));
    await waitFor(() => {
      const startCall = fetchMock.mock.calls.find(
        ([url]) => url === "/api/v1/runtimes/rt-remote/start",
      );
      expect(startCall).toBeTruthy();
      expect(JSON.parse(String(startCall?.[1]?.body))).toEqual({
        model_id: "model-1",
        remote_model_name: "Qwen3-4B-GGUF-Q4_K_M",
      });
    });
  });

  it("switches to Kaggle mode, shows policy warning, and generates a Kaggle notebook", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({
        ...notebookResponse,
        target: "kaggle",
        filename: "chassis-kaggle-my-model.ipynb",
        api_key: "kaggle_generated_key",
      }),
    );
    const onGenerated = vi.fn();

    render(<ColabNotebookSection onGenerated={onGenerated} />);
    fireEvent.click(screen.getByRole("button", { name: "Kaggle" }));

    expect(screen.getByText("Kaggle Free GPU")).toBeInTheDocument();
    expect(screen.getByText("Recommended for free Kaggle (GPU T4 x2 / P100)")).toBeInTheDocument();
    expect(screen.getByText(/Kaggle policy warning:/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Generate Kaggle notebook" }));

    await waitFor(() => {
      expect(onGenerated).toHaveBeenCalledWith({
        apiKey: "kaggle_generated_key",
        modelName: "my-model",
      });
    });
    expect(screen.getByText(/Upload it in Kaggle/i)).toBeInTheDocument();
    const body = JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body));
    expect(body.target).toBe("kaggle");
  });
});
