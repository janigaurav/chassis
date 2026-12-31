import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

const mockHealth = {
  status: "ok",
  version: "0.1.0",
  uptime_seconds: 1.5,
  database: { status: "connected", path: "data/chassis.db", error: null },
  control_plane: { host: "127.0.0.1", port: 8787 },
  gateway: { host: "127.0.0.1", port: 4000, status: "planned_phase_2" },
  privacy: { external_access: false, telemetry: false },
};

const mockInfo = {
  os: { system: "Windows", release: "11", version: "10.0", architecture: "AMD64" },
  cpu: { model: "Test CPU", physical_cores: 8, logical_cores: 16, usage_percent: 12.0 },
  memory: {
    total_bytes: 16 * 1024 ** 3,
    available_bytes: 10 * 1024 ** 3,
    used_bytes: 6 * 1024 ** 3,
    used_percent: 37.5,
  },
  disk: {
    path: "models",
    total_bytes: 500 * 1024 ** 3,
    free_bytes: 250 * 1024 ** 3,
    used_bytes: 250 * 1024 ** 3,
  },
  gpus: [],
  available_backends: ["cpu"],
  hardware_detection_note: "Baseline metrics active.",
};

const mockSettings = {
  config: {
    app: { host: "127.0.0.1", port: 8787, log_level: "INFO" },
    gateway: { host: "127.0.0.1", port: 4000, api_key_required: true },
    storage: {
      database: "data/chassis.db",
      models_directory: "models",
      logs_directory: "logs",
    },
    runtimes: {
      llama_cpp: { enabled: true, executable: "auto", default_host: "127.0.0.1" },
      ollama: { enabled: true, endpoint: "http://127.0.0.1:11434" },
    },
    defaults: { runtime: "llama_cpp", context_length: 8192, parallel_slots: 1 },
    security: { external_access: false, telemetry: false },
  },
  persisted: {},
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("App", () => {
  it("renders system overview and updates persisted settings", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/system/health") {
        return new Response(JSON.stringify(mockHealth), { status: 200 });
      }
      if (url === "/api/v1/system/info") {
        return new Response(JSON.stringify(mockInfo), { status: 200 });
      }
      if (url === "/api/v1/settings" && (!init?.method || init.method === "GET")) {
        return new Response(JSON.stringify(mockSettings), { status: 200 });
      }
      if (url === "/api/v1/settings" && init?.method === "PUT") {
        return new Response(
          JSON.stringify({ persisted: { "defaults.context_length": 16384 } }),
          { status: 200 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Ready")).toBeInTheDocument();
    });
    expect(screen.getByText("System Overview")).toBeInTheDocument();
    expect(screen.getByText("Localhost Only")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Settings/i }));
    await waitFor(() => {
      expect(screen.getByText("Persisted Runtime Defaults")).toBeInTheDocument();
    });

    const ctxInput = screen.getByLabelText("Default Context Length");
    fireEvent.change(ctxInput, { target: { value: "16384" } });
    fireEvent.click(screen.getByRole("button", { name: "Save defaults" }));

    await waitFor(() => {
      expect(screen.getByText("Settings saved to local SQLite database.")).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/settings",
      expect.objectContaining({ method: "PUT" }),
    );
  });

  it("displays offline alert when backend is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Connection refused"));

    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Connection refused");
    });
    expect(screen.getByText("Offline")).toBeInTheDocument();
  });
});
