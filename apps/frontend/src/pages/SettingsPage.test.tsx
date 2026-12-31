import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SettingsPage } from "./SettingsPage";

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
    defaults: { runtime: "llama_cpp" as const, context_length: 8192, parallel_slots: 1 },
    security: { external_access: false },
  },
  persisted: {},
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("SettingsPage updates", () => {
  it("checks for updates and applies them while displaying backup info", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/system/update") {
        return new Response(
          JSON.stringify({
            version: "0.1.0",
            supported: true,
            reason: null,
            branch: "main",
            current_commit: "aaa1111",
            dirty: false,
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/system/update/check") {
        return new Response(
          JSON.stringify({
            version: "0.1.0",
            supported: true,
            reason: null,
            branch: "main",
            current_commit: "aaa1111",
            latest_commit: "bbb2222",
            dirty: false,
            commits_behind: 1,
            update_available: true,
            commits: [{ sha: "bbb2222", subject: "fix: speed up polling", date: "2026-12-31" }],
            checked_at: "2026-12-31T15:00:00Z",
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/system/update/apply") {
        return new Response(
          JSON.stringify({
            updated: true,
            previous_commit: "aaa1111",
            current_commit: "bbb2222",
            branch: "main",
            backup_path: "D:/Projects/chassis/data/backups/update-20261231",
            restored_files: [],
            frontend_rebuilt: true,
            backend_synced: true,
            restart_required: true,
            steps: [
              { step: "backup", status: "ok", detail: "Saved backup" },
              { step: "git_pull", status: "ok", detail: "Updated aaa1111 -> bbb2222" },
            ],
          }),
          { status: 200 },
        );
      }
      return new Response("Not found", { status: 404 });
    });

    const onUpdated = vi.fn();
    render(<SettingsPage settingsData={mockSettings} onUpdated={onUpdated} />);

    await waitFor(() => {
      expect(screen.getByText(/aaa1111/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Check for updates" }));
    await waitFor(() => {
      expect(screen.getByText(/1 update\(s\) available/)).toBeInTheDocument();
    });
    expect(screen.getByText(/fix: speed up polling/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Update now" }));
    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent("Updated aaa1111 -> bbb2222");
    });
    expect(screen.getByText(/Restart Chassis/)).toBeInTheDocument();
    expect(screen.getByText(/update-20261231/)).toBeInTheDocument();
    expect(onUpdated).toHaveBeenCalledTimes(1);
  });
});
