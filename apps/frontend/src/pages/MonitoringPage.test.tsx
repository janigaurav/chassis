import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MonitoringPage } from "./MonitoringPage";

const mockMetrics = {
  timestamp: "2026-12-31T14:00:00Z",
  uptime_seconds: 125,
  summary: {
    window_size: 200,
    active_requests: 1,
    total_requests: 3,
    success_count: 2,
    error_count: 1,
    cancelled_count: 0,
    error_rate_percent: 33.3,
    avg_duration_ms: 1500,
    p95_duration_ms: 2200,
    avg_ttft_ms: 320,
    avg_tokens_per_second: 52.4,
    total_prompt_tokens: 300,
    total_completion_tokens: 180,
    by_model: [
      {
        model: "colab-qwen",
        requests: 2,
        errors: 0,
        avg_duration_ms: 1500,
        avg_ttft_ms: 320,
        avg_tokens_per_second: 52.4,
        completion_tokens: 180,
      },
    ],
    by_backend: [
      {
        backend_type: "remote_openai",
        requests: 2,
        errors: 0,
        avg_duration_ms: 1500,
        avg_tokens_per_second: 52.4,
      },
    ],
  },
  requests: [
    {
      request_id: "req_1",
      timestamp: "2026-12-31T13:59:00Z",
      model: "colab-qwen",
      backend_type: "remote_openai",
      status_code: 200,
      duration_ms: 1500,
      stream: true,
      error_code: null,
      ttft_ms: 320,
      prompt_tokens: 150,
      completion_tokens: 90,
      tokens_per_second: 52.4,
    },
  ],
  host: {
    cpu_percent: 24.5,
    memory_total_bytes: 16 * 1024 ** 3,
    memory_used_bytes: 8 * 1024 ** 3,
    memory_available_bytes: 8 * 1024 ** 3,
    memory_used_percent: 50.0,
    gpus: [
      {
        name: "NVIDIA GeForce GTX 1650",
        vendor: "NVIDIA",
        vram_total_mb: 4096,
        vram_used_mb: 1024,
        backend: "CUDA/Vulkan",
      },
    ],
  },
  runtimes: [],
  privacy: {
    prompts_stored: false,
    local_only: true,
  },
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("MonitoringPage", () => {
  it("renders summary metrics, latency chart, host resources, and refreshes", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => new Response(JSON.stringify(mockMetrics), { status: 200 }));

    render(<MonitoringPage />);

    await waitFor(() => {
      expect(screen.getAllByText("52.4 tok/s").length).toBeGreaterThanOrEqual(1);
    });
    expect(screen.getByText("33.3%")).toBeInTheDocument();
    expect(screen.getByText(/1 in flight/)).toBeInTheDocument();
    expect(screen.getAllByText("colab-qwen").length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByText("NVIDIA GeForce GTX 1650")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show local resources" }));
    expect(screen.getByText("NVIDIA GeForce GTX 1650")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Recent gateway request latency chart" })).toBeInTheDocument();
    expect(screen.getByText("150/90")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Refresh metrics" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(2);
    });
  });

  it("shows empty state when no gateway requests exist", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          ...mockMetrics,
          summary: {
            ...mockMetrics.summary,
            total_requests: 0,
            success_count: 0,
            error_count: 0,
            error_rate_percent: 0,
            avg_duration_ms: null,
            p95_duration_ms: null,
            avg_ttft_ms: null,
            avg_tokens_per_second: null,
            total_prompt_tokens: 0,
            total_completion_tokens: 0,
            by_model: [],
            by_backend: [],
          },
          requests: [],
        }),
        { status: 200 },
      ),
    );

    render(<MonitoringPage />);

    await waitFor(() => {
      expect(screen.getByText(/No gateway requests recorded yet/)).toBeInTheDocument();
    });
    expect(screen.getByText("No gateway traffic recorded yet.")).toBeInTheDocument();
  });

  it("shows error alert when metrics endpoint fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Metrics unavailable"));

    render(<MonitoringPage />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Metrics unavailable");
    });
  });
});
