import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

const mockHealth = {
  status: "ok",
  version: "0.1.0",
  uptime_seconds: 1.5,
  database: { status: "connected", path: "data/chassis.db", error: null },
  control_plane: { host: "127.0.0.1", port: 8787 },
  gateway: { host: "127.0.0.1", port: 4000, status: "online" },
  privacy: { external_access: false, api_key_required: true },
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
  devices: [
    {
      id: "Vulkan1",
      name: "NVIDIA GeForce GTX 1650",
      backend: "vulkan",
      vram_total_mb: 4149,
      vram_free_mb: 3558,
    },
  ],
  available_backends: ["cpu", "vulkan"],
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
    security: { external_access: false },
  },
  persisted: {},
};

const mockModels = {
  models: [
    {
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
    },
  ],
};

const mockRuntimes = {
  runtimes: [
    {
      id: "rt-1",
      name: "llama.cpp",
      type: "llama.cpp",
      version: "1.2.0-dev",
      build: "13709",
      executable_path: "C:\\llama-server.exe",
      status: "discovered",
      managed: true,
      available: true,
      devices: mockInfo.devices,
      backends: ["cpu", "vulkan"],
      active_instance: null,
      recent_instances: [],
    },
  ],
};

const mockAliases = {
  aliases: [
    {
      id: "alias-1",
      alias: "coding-fast",
      model_id: "model-1",
      model_name: "Qwen3-4B-Q4_K_M",
      runtime_instance_id: null,
      runtime_type: null,
      runtime_status: "unloaded",
      endpoint: null,
      ready: false,
      enabled: true,
      priority: 100,
      created_at: "2026-12-31T00:00:00Z",
    },
  ],
};

const mockKeyMasked = {
  configured: true,
  prefix: "ch_local_test...",
  api_key_required: true,
  gateway_url: "http://127.0.0.1:4000/v1",
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("App", () => {
  it("renders overview, models, runtimes, integrations, and persists settings", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/system/health") {
        return new Response(JSON.stringify(mockHealth), { status: 200 });
      }
      if (url === "/api/v1/system/info") {
        return new Response(JSON.stringify(mockInfo), { status: 200 });
      }
      if (url === "/api/v1/models") {
        return new Response(JSON.stringify(mockModels), { status: 200 });
      }
      if (url === "/api/v1/models/presets") {
        return new Response(JSON.stringify({ presets: [] }), { status: 200 });
      }
      if (url.startsWith("/api/v1/models/downloads")) {
        return new Response(JSON.stringify({ downloads: [] }), { status: 200 });
      }
      if (url === "/api/v1/runtimes") {
        return new Response(JSON.stringify(mockRuntimes), { status: 200 });
      }
      if (url === "/api/v1/aliases" && (!init?.method || init.method === "GET")) {
        return new Response(JSON.stringify(mockAliases), { status: 200 });
      }
      if (url === "/api/v1/settings/api-key?reveal=false") {
        return new Response(JSON.stringify(mockKeyMasked), { status: 200 });
      }
      if (url === "/api/v1/settings/api-key?reveal=true") {
        return new Response(
          JSON.stringify({ ...mockKeyMasked, api_key: "ch_local_revealed_secret" }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/system/requests")) {
        return new Response(JSON.stringify({ requests: [] }), { status: 200 });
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

    fireEvent.click(screen.getByRole("button", { name: "Refresh status" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Refreshed" })).toBeInTheDocument();
    });
    expect(screen.getByText(/^Updated /)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^API & Integrations$/i }));
    await waitFor(() => {
      expect(screen.getByText("Gateway Endpoint & Local Key")).toBeInTheDocument();
    });
    expect(screen.getByText("coding-fast")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Reveal" }));
    await waitFor(() => {
      expect(screen.getByText("ch_local_revealed_secret")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Models$/i }));
    await waitFor(() => {
      expect(screen.getByText("Qwen3-4B-Q4_K_M")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Runtimes$/i }));
    await waitFor(() => {
      expect(screen.getByText("llama.cpp Installation")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Start llama-server" })).toBeInTheDocument();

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

  it("shows running restart state when selected model is already active", async () => {
    const activeRuntimes = {
      runtimes: [
        {
          ...mockRuntimes.runtimes[0],
          active_instance: {
            id: "inst-1",
            runtime_id: "rt-1",
            model_id: "model-1",
            model_name: "Qwen3-4B-Q4_K_M",
            pid: 1234,
            port: 8081,
            endpoint: "http://127.0.0.1:8081",
            status: "ready",
            config: {},
            started_at: "2026-12-31T00:00:00Z",
            last_health_check: "2026-12-31T00:00:01Z",
            last_error: null,
            log_path: null,
          },
        },
      ],
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/system/health") {
        return new Response(JSON.stringify(mockHealth), { status: 200 });
      }
      if (url === "/api/v1/system/info") {
        return new Response(JSON.stringify(mockInfo), { status: 200 });
      }
      if (url === "/api/v1/models") {
        return new Response(JSON.stringify(mockModels), { status: 200 });
      }
      if (url === "/api/v1/models/presets") {
        return new Response(JSON.stringify({ presets: [] }), { status: 200 });
      }
      if (url.startsWith("/api/v1/models/downloads")) {
        return new Response(JSON.stringify({ downloads: [] }), { status: 200 });
      }
      if (url === "/api/v1/runtimes") {
        return new Response(JSON.stringify(activeRuntimes), { status: 200 });
      }
      if (url === "/api/v1/aliases") {
        return new Response(JSON.stringify(mockAliases), { status: 200 });
      }
      if (url.startsWith("/api/v1/settings/api-key")) {
        return new Response(JSON.stringify(mockKeyMasked), { status: 200 });
      }
      if (url.startsWith("/api/v1/system/requests")) {
        return new Response(JSON.stringify({ requests: [] }), { status: 200 });
      }
      if (url === "/api/v1/settings") {
        return new Response(JSON.stringify(mockSettings), { status: 200 });
      }
      return new Response("Not found", { status: 404 });
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Ready")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /^Runtimes$/i }));
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "Running (Restart with settings)" }),
      ).toBeInTheDocument();
    });
  });

  it("displays offline alert when backend is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Connection refused"));

    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Connection refused");
    });
    expect(screen.getByText("Offline")).toBeInTheDocument();
  });

  it("prefers a ready enabled alias in the OpenCode snippet on Integrations", async () => {
    const mixedAliases = {
      aliases: [
        mockAliases.aliases[0],
        {
          ...mockAliases.aliases[0],
          id: "alias-2",
          alias: "colab-qwen",
          runtime_type: "remote_openai",
          runtime_status: "ready",
          endpoint: "https://example.trycloudflare.com",
          ready: true,
        },
      ],
    };

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/system/health") {
        return new Response(JSON.stringify(mockHealth), { status: 200 });
      }
      if (url === "/api/v1/system/info") {
        return new Response(JSON.stringify(mockInfo), { status: 200 });
      }
      if (url === "/api/v1/models") {
        return new Response(JSON.stringify(mockModels), { status: 200 });
      }
      if (url === "/api/v1/models/presets") {
        return new Response(JSON.stringify({ presets: [] }), { status: 200 });
      }
      if (url.startsWith("/api/v1/models/downloads")) {
        return new Response(JSON.stringify({ downloads: [] }), { status: 200 });
      }
      if (url === "/api/v1/runtimes") {
        return new Response(JSON.stringify(mockRuntimes), { status: 200 });
      }
      if (url === "/api/v1/aliases" && (!init?.method || init.method === "GET")) {
        return new Response(JSON.stringify(mixedAliases), { status: 200 });
      }
      if (url === "/api/v1/aliases/alias-1" && init?.method === "PUT") {
        return new Response(
          JSON.stringify({
            alias: { ...mockAliases.aliases[0], fallback_alias: "colab-qwen" },
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/settings/integrations/opencode" && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            path: "C:\\demo\\opencode.json",
            backup_path: "C:\\demo\\opencode.json.chassis.bak",
            updated_existing: true,
            alias: "colab-qwen",
            model: "chassis/colab-qwen",
            gateway_url: "http://127.0.0.1:4000/v1",
          }),
          { status: 200 },
        );
      }
      if (url.startsWith("/api/v1/settings/api-key")) {
        return new Response(JSON.stringify(mockKeyMasked), { status: 200 });
      }
      if (url.startsWith("/api/v1/system/requests")) {
        return new Response(JSON.stringify({ requests: [] }), { status: 200 });
      }
      if (url === "/api/v1/settings") {
        return new Response(JSON.stringify(mockSettings), { status: 200 });
      }
      return new Response("Not found", { status: 404 });
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Ready")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /^API & Integrations$/i }));
    await waitFor(() => {
      expect(screen.getByText(/"model": "chassis\/colab-qwen"/)).toBeInTheDocument();
    });
    expect(screen.getByText(/"context": 8192/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "OpenCode" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "curl" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aider" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Continue" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cline / Roo Code" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Claude Code" })).not.toBeInTheDocument();
    expect(screen.getByText("opencode.json")).toBeInTheDocument();

    const fallbackSelect = screen.getByLabelText("Fallback alias for coding-fast");
    fireEvent.change(fallbackSelect, { target: { value: "colab-qwen" } });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/aliases/alias-1",
        expect.objectContaining({
          method: "PUT",
          body: JSON.stringify({ fallback_alias: "colab-qwen" }),
        }),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: "Configure OpenCode" }));
    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(
        "OpenCode configured at C:\\demo\\opencode.json (backup saved to C:\\demo\\opencode.json.chassis.bak).",
      );
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/settings/integrations/opencode",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          scope: "global",
          alias: "colab-qwen",
          context_limit: 8192,
          output_limit: 2048,
          set_default_model: true,
        }),
      }),
    );
  });
});
