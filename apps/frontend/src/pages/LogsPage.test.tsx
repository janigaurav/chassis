import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RuntimeItem } from "../types/system";
import { LogsPage } from "./LogsPage";

const mockRuntime: RuntimeItem = {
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

function makeSseStream() {
  let controllerRef: ReadableStreamDefaultController<Uint8Array> | null = null;
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controllerRef = controller;
    },
  });
  return {
    stream,
    push(eventName: string, payload: unknown) {
      controllerRef?.enqueue(
        encoder.encode(`event: ${eventName}\ndata: ${JSON.stringify(payload)}\n\n`),
      );
    },
    close() {
      controllerRef?.close();
    },
  };
}

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("LogsPage", () => {
  it("streams real-time appended logs over SSE and supports pausing live mode", async () => {
    const sse = makeSseStream();
    let aborted = false;

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/runtimes/rt-1/logs/stream?lines=150") {
        init?.signal?.addEventListener("abort", () => {
          aborted = true;
        });
        return new Response(sse.stream, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        });
      }
      if (url === "/api/v1/runtimes/rt-1/logs?lines=150") {
        return new Response(
          JSON.stringify({
            instance_id: "inst-1",
            log_path: "logs/runtimes/llama_cpp-inst-1.log",
            lines: ["line 1: server starting", "line 2: model loaded", "line 3: manual snapshot"],
          }),
          { status: 200 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(<LogsPage runtimes={[mockRuntime]} />);

    expect(screen.getByRole("button", { name: "Live: On" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    act(() => {
      sse.push("snapshot", {
        instance_id: "inst-1",
        log_path: "logs/runtimes/llama_cpp-inst-1.log",
        lines: ["line 1: server starting"],
      });
    });

    await waitFor(() => {
      expect(screen.getByText(/line 1: server starting/)).toBeInTheDocument();
    });

    act(() => {
      sse.push("append", {
        instance_id: "inst-1",
        log_path: "logs/runtimes/llama_cpp-inst-1.log",
        lines: ["line 2: model loaded"],
      });
    });

    await waitFor(() => {
      expect(screen.getByText(/line 2: model loaded/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Live: On" }));
    expect(screen.getByRole("button", { name: "Live: Off" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    await waitFor(() => {
      expect(aborted).toBe(true);
    });

    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => {
      expect(screen.getByText(/line 3: manual snapshot/)).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/runtimes/rt-1/logs?lines=150",
      expect.objectContaining({ cache: "no-store" }),
    );
  });

  it("switches to control plane stream and handles 404 without tight retry loop", async () => {
    const sysSse = makeSseStream();

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/runtimes/rt-1/logs/stream?lines=150") {
        return new Response(JSON.stringify({ detail: "No matching runtime instance found." }), {
          status: 404,
        });
      }
      if (url === "/api/v1/system/logs/stream?lines=150") {
        return new Response(sysSse.stream, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        });
      }
      return new Response("Not found", { status: 404 });
    });

    render(<LogsPage runtimes={[mockRuntime]} />);
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("No matching runtime instance found.");
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Control Plane Logs" }));
    act(() => {
      sysSse.push("snapshot", {
        log_path: "logs/chassis.log",
        lines: ["control plane started"],
      });
    });

    await waitFor(() => {
      expect(screen.getByText(/control plane started/)).toBeInTheDocument();
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    sysSse.close();
  });

  it("auto-scrolls to bottom when following tail and pauses follow when user scrolls up", async () => {
    const sse = makeSseStream();

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(sse.stream, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      }),
    );

    const { container } = render(<LogsPage runtimes={[mockRuntime]} />);
    act(() => {
      sse.push("snapshot", {
        instance_id: "inst-1",
        log_path: "logs/runtimes/llama_cpp-inst-1.log",
        lines: ["line 1", "line 2", "line 3"],
      });
    });

    await waitFor(() => {
      expect(screen.getByText(/line 3/)).toBeInTheDocument();
    });

    const pre = container.querySelector("pre");
    expect(pre).not.toBeNull();
    if (!pre) {
      return;
    }

    Object.defineProperty(pre, "scrollHeight", { value: 1000, configurable: true });
    Object.defineProperty(pre, "clientHeight", { value: 400, configurable: true });
    pre.scrollTop = 100;
    fireEvent.scroll(pre);

    expect(screen.getByRole("button", { name: "Follow: Off" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );

    fireEvent.click(screen.getByRole("button", { name: "Follow: Off" }));
    expect(screen.getByRole("button", { name: "Follow: On" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(pre.scrollTop).toBe(1000);
    sse.close();
  });
});
