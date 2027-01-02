import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ModelsPage } from "./ModelsPage";

afterEach(() => {
  vi.useRealTimers();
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

  it("imports from default models folder when Local GGUF File or Folder is left blank", async () => {
    const onRefresh = vi.fn();
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.startsWith("/api/v1/models/downloads")) {
        return new Response(JSON.stringify({ downloads: [] }), { status: 200 });
      }
      if (url === "/api/v1/models/import" && init?.method === "POST") {
        return new Response(
          JSON.stringify({ imported_count: 1, presets: null, models: [] }),
          { status: 200 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <ModelsPage
        models={[]}
        defaultModelsDir={"D:\\Projects\\chassis\\models"}
        defaultPresetsFile=""
        onRefresh={onRefresh}
        onLoadModel={vi.fn()}
      />,
    );

    const input = screen.getByLabelText("Local GGUF File or Folder") as HTMLInputElement;
    expect(input.value).toBe("D:\\Projects\\chassis\\models");

    fireEvent.change(input, { target: { value: "   " } });
    fireEvent.click(screen.getByRole("button", { name: "Import GGUF" }));

    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent("Imported 1 GGUF model(s).");
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/models/import",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ path: "D:\\Projects\\chassis\\models", recursive: true }),
      }),
    );
    expect(onRefresh).toHaveBeenCalled();
  });

  it("clears failed download entries and deletes downloaded model files with confirmation", async () => {
    const onRefresh = vi.fn();
    let downloadsList = [
      {
        id: "job-failed",
        model_id: "m-fail",
        model_name: "Failed-Q4",
        repository: "Qwen/Failed-GGUF",
        filename: "Failed-Q4.gguf",
        source_url: "https://huggingface.co/...",
        destination_path: "C:\\Models\\Qwen\\Failed-GGUF\\Failed-Q4.gguf",
        total_bytes: 1000,
        downloaded_bytes: 200,
        progress_percent: 20,
        status: "failed",
        error: "Network dropped.",
        resumable: true,
      },
    ];

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.startsWith("/api/v1/models/downloads?limit=")) {
        return new Response(JSON.stringify({ downloads: downloadsList }), { status: 200 });
      }
      if (
        url === "/api/v1/models/downloads/job-failed?delete_partial=true&remove=true" &&
        init?.method === "DELETE"
      ) {
        downloadsList = [];
        return new Response(
          JSON.stringify({
            job: { id: "job-failed", status: "failed" },
            removed: true,
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/models/m-dl?delete_file=true" && init?.method === "DELETE") {
        return new Response(
          JSON.stringify({ deleted: true, id: "m-dl", file_deleted: true }),
          { status: 200 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <ModelsPage
        models={[
          {
            id: "m-dl",
            name: "Qwen3-4B-Q4_K_M",
            provider: "huggingface",
            repository: "Qwen/Qwen3-4B-GGUF",
            filename: "Qwen3-4B-Q4_K_M.gguf",
            local_path: "C:\\Models\\Qwen\\Qwen3-4B-GGUF\\Qwen3-4B-Q4_K_M.gguf",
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
        defaultModelsDir={"C:\\Models"}
        defaultPresetsFile=""
        onRefresh={onRefresh}
        onLoadModel={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("failed")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Remove Failed-Q4.gguf from downloads" }));
    await waitFor(() => {
      expect(screen.queryByText("failed")).not.toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/models/downloads/job-failed?delete_partial=true&remove=true",
      expect.objectContaining({ method: "DELETE" }),
    );

    expect(screen.queryByRole("button", { name: /Unregister/i })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Delete file Qwen3-4B-Q4_K_M" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm delete file Qwen3-4B-Q4_K_M" }));

    await waitFor(() => {
      expect(screen.getByText("Model and file deleted from disk.")).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/models/m-dl?delete_file=true",
      expect.objectContaining({ method: "DELETE" }),
    );
  });

  it("shows download complete toast only (no completed card) and counts 10s only while window is active", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let focused = true;
    vi.spyOn(document, "hasFocus").mockImplementation(() => focused);

    let pollStep = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.startsWith("/api/v1/models/downloads?limit=")) {
        pollStep += 1;
        return new Response(
          JSON.stringify({
            downloads: [
              {
                id: "job-1",
                model_id: "m-1",
                model_name: "Qwen3-4B-Q4_K_M",
                repository: "Qwen/Qwen3-4B-GGUF",
                filename: "Qwen3-4B-Q4_K_M.gguf",
                source_url: "https://huggingface.co/...",
                destination_path: "C:\\Models\\Qwen\\Qwen3-4B-GGUF\\Qwen3-4B-Q4_K_M.gguf",
                total_bytes: 1000,
                downloaded_bytes: pollStep === 1 ? 500 : 1000,
                progress_percent: pollStep === 1 ? 50 : 100,
                status: pollStep === 1 ? "downloading" : "completed",
                error: null,
                resumable: false,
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
        models={[]}
        defaultModelsDir={"C:\\Models"}
        defaultPresetsFile=""
        onRefresh={vi.fn()}
        onLoadModel={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("downloading")).toBeInTheDocument();
    });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });

    await waitFor(() => {
      expect(screen.getByText("Download complete")).toBeInTheDocument();
    });
    expect(screen.queryByText("completed")).not.toBeInTheDocument();
    expect(screen.queryByText(/Downloads \(/)).not.toBeInTheDocument();

    // Count 4s while window is active -> toast still visible (6s left)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4000);
    });
    expect(screen.getByText("Download complete")).toBeInTheDocument();

    // Blur window -> timer pauses; even 30s later toast must remain visible
    focused = false;
    act(() => {
      window.dispatchEvent(new Event("blur"));
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30000);
    });
    expect(screen.getByText("Download complete")).toBeInTheDocument();

    // Focus window -> remaining 6s count down and toast disappears
    focused = true;
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5500);
    });
    expect(screen.getByText("Download complete")).toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(600);
    });
    expect(screen.queryByText("Download complete")).not.toBeInTheDocument();
  });

  it("stacks multiple completed download toasts at top-right", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(document, "hasFocus").mockReturnValue(true);

    let pollStep = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.startsWith("/api/v1/models/downloads?limit=")) {
        pollStep += 1;
        const status = pollStep === 1 ? "downloading" : "completed";
        return new Response(
          JSON.stringify({
            downloads: [
              {
                id: "job-a",
                model_id: "m-a",
                model_name: "Model-A",
                repository: "org/a",
                filename: "Model-A.gguf",
                source_url: "https://huggingface.co/...",
                destination_path: "C:\\Models\\org\\a\\Model-A.gguf",
                total_bytes: 1000,
                downloaded_bytes: status === "completed" ? 1000 : 500,
                progress_percent: status === "completed" ? 100 : 50,
                status,
                error: null,
                resumable: false,
              },
              {
                id: "job-b",
                model_id: "m-b",
                model_name: "Model-B",
                repository: "org/b",
                filename: "Model-B.gguf",
                source_url: "https://huggingface.co/...",
                destination_path: "C:\\Models\\org\\b\\Model-B.gguf",
                total_bytes: 1000,
                downloaded_bytes: status === "completed" ? 1000 : 500,
                progress_percent: status === "completed" ? 100 : 50,
                status,
                error: null,
                resumable: false,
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
        models={[]}
        defaultModelsDir={"C:\\Models"}
        defaultPresetsFile=""
        onRefresh={vi.fn()}
        onLoadModel={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("downloading")).toHaveLength(2);
    });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });

    await waitFor(() => {
      expect(screen.getByText("Model-A.gguf")).toBeInTheDocument();
      expect(screen.getByText("Model-B.gguf")).toBeInTheDocument();
    });
    const toasts = screen.getAllByRole("status");
    expect(toasts).toHaveLength(2);
    expect(toasts[0].parentElement?.className).toContain("top-4");
    expect(toasts[0].parentElement?.className).toContain("right-4");
    expect(toasts[0].parentElement?.className).toContain("flex-col");
  });

  it("shows deletion failed error toast in top-right with distinct color and auto-dismisses after 10s when active", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let focused = true;
    vi.spyOn(document, "hasFocus").mockImplementation(() => focused);

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.startsWith("/api/v1/models/downloads?limit=")) {
        return new Response(JSON.stringify({ downloads: [] }), { status: 200 });
      }
      if (url === "/api/v1/models/m-active?delete_file=true" && init?.method === "DELETE") {
        return new Response(
          JSON.stringify({
            detail: "Stop the active runtime instance for this model before removing it.",
          }),
          { status: 409 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <ModelsPage
        models={[
          {
            id: "m-active",
            name: "Active-Model-Q4",
            provider: "huggingface",
            repository: "Qwen/Active-GGUF",
            filename: "Active-Model-Q4.gguf",
            local_path: "C:\\Models\\Qwen\\Active-GGUF\\Active-Model-Q4.gguf",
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
        defaultModelsDir={"C:\\Models"}
        defaultPresetsFile=""
        onRefresh={vi.fn()}
        onLoadModel={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Delete file Active-Model-Q4" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm delete file Active-Model-Q4" }));

    await waitFor(() => {
      expect(screen.getByText("Deletion failed (Active-Model-Q4)")).toBeInTheDocument();
    });

    const toast = screen.getByRole("alert");
    expect(toast).toHaveTextContent(
      "Stop the active runtime instance for this model before removing it.",
    );
    expect(toast.className).toContain("bg-[#fff1f0]");
    expect(toast.className).toContain("border-l-[#c83228]");
    expect(toast.parentElement?.className).toContain("top-4");
    expect(toast.parentElement?.className).toContain("right-4");

    focused = false;
    act(() => {
      window.dispatchEvent(new Event("blur"));
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(20000);
    });
    expect(screen.getByRole("alert")).toBeInTheDocument();

    focused = true;
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10100);
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows download failed toast when active download transitions to failed", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(document, "hasFocus").mockReturnValue(true);

    let pollStep = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.startsWith("/api/v1/models/downloads?limit=")) {
        pollStep += 1;
        return new Response(
          JSON.stringify({
            downloads: [
              {
                id: "job-err",
                model_id: "m-err",
                model_name: "Broken-Q4",
                repository: "org/broken",
                filename: "Broken-Q4.gguf",
                source_url: "https://huggingface.co/...",
                destination_path: "C:\\Models\\org\\broken\\Broken-Q4.gguf",
                total_bytes: 1000,
                downloaded_bytes: 200,
                progress_percent: 20,
                status: pollStep === 1 ? "downloading" : "failed",
                error: pollStep === 1 ? null : "Disk full",
                resumable: true,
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
        models={[]}
        defaultModelsDir={"C:\\Models"}
        defaultPresetsFile=""
        onRefresh={vi.fn()}
        onLoadModel={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("downloading")).toBeInTheDocument();
    });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });

    await waitFor(() => {
      expect(screen.getByText("Download failed")).toBeInTheDocument();
    });
    const errorToasts = screen
      .getAllByRole("alert")
      .filter((el) => el.textContent?.includes("Download failed"));
    expect(errorToasts).toHaveLength(1);
    expect(errorToasts[0]).toHaveTextContent("Broken-Q4.gguf: Disk full");
    expect(errorToasts[0].className).toContain("bg-[#fff1f0]");
  });

  it("caps stacked toasts at 4 visible notifications to avoid screen flooding", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(document, "hasFocus").mockReturnValue(true);

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.startsWith("/api/v1/models/downloads?limit=")) {
        return new Response(JSON.stringify({ downloads: [] }), { status: 200 });
      }
      if (url.startsWith("/api/v1/models/") && init?.method === "DELETE") {
        return new Response(
          JSON.stringify({
            detail: "Stop the active runtime instance for this model before removing it.",
          }),
          { status: 409 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    const sixModels = [1, 2, 3, 4, 5, 6].map((idx) => ({
      id: `m-${idx}`,
      name: `Model-${idx}`,
      provider: "huggingface" as const,
      repository: `org/repo-${idx}`,
      filename: `Model-${idx}.gguf`,
      local_path: `C:\\Models\\org\\repo-${idx}\\Model-${idx}.gguf`,
      mmproj_path: null,
      file_exists: true,
      format: "GGUF",
      quantization: "Q4_K_M",
      architecture: null,
      parameters: "4B",
      context_length: null,
      file_size_bytes: 1000,
      license: "apache-2.0",
      download_status: "completed" as const,
      created_at: "2027-01-01T00:00:00Z",
      updated_at: "2027-01-01T00:00:00Z",
    }));

    render(
      <ModelsPage
        models={sixModels}
        defaultModelsDir={"C:\\Models"}
        defaultPresetsFile=""
        onRefresh={vi.fn()}
        onLoadModel={vi.fn()}
      />,
    );

    for (const idx of [1, 2, 3, 4, 5, 6]) {
      fireEvent.click(screen.getByRole("button", { name: `Delete file Model-${idx}` }));
      fireEvent.click(screen.getByRole("button", { name: `Confirm delete file Model-${idx}` }));
      await waitFor(() => {
        expect(screen.getByText(`Deletion failed (Model-${idx})`)).toBeInTheDocument();
      });
    }

    const visibleAlerts = screen.getAllByRole("alert");
    expect(visibleAlerts).toHaveLength(4);
    expect(screen.queryByText("Deletion failed (Model-1)")).not.toBeInTheDocument();
    expect(screen.queryByText("Deletion failed (Model-2)")).not.toBeInTheDocument();
    expect(screen.getByText("Deletion failed (Model-6)")).toBeInTheDocument();
  });
});
