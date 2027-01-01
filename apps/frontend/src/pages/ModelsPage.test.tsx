import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ModelsPage } from "./ModelsPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ModelsPage", () => {
  it("searches Hugging Face GGUF repos, inspects files, and starts a download", async () => {
    const onRefresh = vi.fn();
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.startsWith("/api/v1/models/downloads")) {
        return new Response(JSON.stringify({ downloads: [] }), { status: 200 });
      }
      if (url === "/api/v1/models/search" && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            results: [
              {
                id: "Qwen/Qwen3-4B-GGUF",
                author: "Qwen",
                downloads: 50000,
                likes: 1200,
                last_modified: "2026-11-01T00:00:00Z",
                pipeline_tag: "text-generation",
                license: "apache-2.0",
                gated: false,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/models/hf/Qwen/Qwen3-4B-GGUF/files") {
        return new Response(
          JSON.stringify({
            repo_id: "Qwen/Qwen3-4B-GGUF",
            license: "apache-2.0",
            gated: false,
            downloads: 50000,
            disk: {
              total_bytes: 500 * 1024 ** 3,
              free_bytes: 200 * 1024 ** 3,
              used_bytes: 300 * 1024 ** 3,
            },
            files: [
              {
                filename: "Qwen3-4B-Q4_K_M.gguf",
                size_bytes: 2500000000,
                quantization: "Q4_K_M",
                parameters: "4B",
                is_mmproj: false,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/models/download" && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            already_exists: false,
            job: {
              id: "job-1",
              model_id: "m-1",
              model_name: "Qwen3-4B-Q4_K_M",
              repository: "Qwen/Qwen3-4B-GGUF",
              filename: "Qwen3-4B-Q4_K_M.gguf",
              source_url: "https://huggingface.co/...",
              destination_path: "models/Qwen/Qwen3-4B-GGUF/Qwen3-4B-Q4_K_M.gguf",
              total_bytes: 2500000000,
              downloaded_bytes: 0,
              progress_percent: 0,
              status: "queued",
              error: null,
              resumable: false,
            },
          }),
          { status: 202 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <ModelsPage
        models={[]}
        defaultModelsDir="models"
        defaultPresetsFile=""
        onRefresh={onRefresh}
        onLoadModel={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText("Search Hugging Face GGUF Repos"), {
      target: { value: "qwen3" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    await waitFor(() => {
      expect(screen.getByText("Qwen/Qwen3-4B-GGUF")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "View GGUF files" }));

    await waitFor(() => {
      expect(screen.getByText("Qwen3-4B-Q4_K_M.gguf")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Download" }));

    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(
        "Started download for Qwen3-4B-Q4_K_M.gguf.",
      );
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/models/download",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("disables Download and shows Downloaded when the repo file is already on disk", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.startsWith("/api/v1/models/downloads")) {
        return new Response(JSON.stringify({ downloads: [] }), { status: 200 });
      }
      if (url === "/api/v1/models/search" && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            results: [
              {
                id: "Qwen/Qwen3-4B-GGUF",
                author: "Qwen",
                downloads: 50000,
                likes: 1200,
                last_modified: null,
                pipeline_tag: null,
                license: "apache-2.0",
                gated: false,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/models/hf/Qwen/Qwen3-4B-GGUF/files") {
        return new Response(
          JSON.stringify({
            repo_id: "Qwen/Qwen3-4B-GGUF",
            license: "apache-2.0",
            gated: false,
            downloads: 50000,
            disk: { total_bytes: 500 * 1024 ** 3, free_bytes: 200 * 1024 ** 3, used_bytes: 0 },
            files: [
              {
                filename: "Qwen3-4B-Q4_K_M.gguf",
                size_bytes: 2500000000,
                quantization: "Q4_K_M",
                parameters: "4B",
                is_mmproj: false,
              },
            ],
          }),
          { status: 200 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <ModelsPage
        models={[
          {
            id: "m-existing",
            name: "Qwen3-4B-Q4_K_M",
            provider: "huggingface",
            repository: "Qwen/Qwen3-4B-GGUF",
            filename: "Qwen3-4B-Q4_K_M.gguf",
            local_path: "models/Qwen/Qwen3-4B-GGUF/Qwen3-4B-Q4_K_M.gguf",
            mmproj_path: null,
            file_exists: true,
            format: "GGUF",
            quantization: "Q4_K_M",
            architecture: null,
            parameters: "4B",
            context_length: null,
            file_size_bytes: 2500000000,
            license: "apache-2.0",
            download_status: "completed",
            created_at: "2027-01-01T00:00:00Z",
            updated_at: "2027-01-01T00:00:00Z",
          },
        ]}
        defaultModelsDir="models"
        defaultPresetsFile=""
        onRefresh={vi.fn()}
        onLoadModel={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText("Search Hugging Face GGUF Repos"), {
      target: { value: "qwen3" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => {
      expect(screen.getByText("Qwen/Qwen3-4B-GGUF")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "View GGUF files" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Downloaded" })).toBeDisabled();
    });
  });

  it("renders paused download and triggers resume", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.startsWith("/api/v1/models/downloads?limit=")) {
        return new Response(
          JSON.stringify({
            downloads: [
              {
                id: "job-paused",
                model_id: "m-2",
                model_name: "Tiny-Q4",
                repository: "org/tiny-gguf",
                filename: "Tiny-Q4.gguf",
                source_url: "https://huggingface.co/...",
                destination_path: "models/org/tiny-gguf/Tiny-Q4.gguf",
                total_bytes: 1000,
                downloaded_bytes: 500,
                progress_percent: 50,
                status: "cancelled",
                error: "Cancelled by user.",
                resumable: true,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/models/downloads/job-paused/resume" && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            job: {
              id: "job-paused",
              status: "queued",
            },
          }),
          { status: 202 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <ModelsPage
        models={[]}
        defaultModelsDir="models"
        defaultPresetsFile=""
        onRefresh={vi.fn()}
        onLoadModel={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("Tiny-Q4.gguf")).toBeInTheDocument();
    });
    expect(screen.getByText("cancelled")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/models/downloads/job-paused/resume",
        expect.objectContaining({ method: "POST" }),
      );
    });
  });
});
