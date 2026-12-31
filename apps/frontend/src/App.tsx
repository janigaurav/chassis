import { useCallback, useEffect, useState } from "react";
import { Layout } from "./components/Layout";
import { HardwarePage } from "./pages/HardwarePage";
import { OverviewPage } from "./pages/OverviewPage";
import { PlaceholderPage } from "./pages/PlaceholderPage";
import { SettingsPage } from "./pages/SettingsPage";
import { fetchSettings, fetchSystemHealth, fetchSystemInfo } from "./services/api";
import type { SettingsResponse, SystemHealth, SystemInfo } from "./types/system";
import type { NavSection } from "./utils/format";

export function App() {
  const [activeSection, setActiveSection] = useState<NavSection>("overview");
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [info, setInfo] = useState<SystemInfo | null>(null);
  const [settingsData, setSettingsData] = useState<SettingsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const [healthRes, infoRes, settingsRes] = await Promise.all([
        fetchSystemHealth(),
        fetchSystemInfo(),
        fetchSettings(),
      ]);
      setHealth(healthRes);
      setInfo(infoRes);
      setSettingsData(settingsRes);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect to Chassis backend.");
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const isHealthy = health?.status === "ok" && !error;
  const statusLabel = error ? "Offline" : health?.status === "ok" ? "Ready" : "Starting";

  return (
    <Layout
      activeSection={activeSection}
      onSelectSection={setActiveSection}
      statusLabel={statusLabel}
      isHealthy={isHealthy}
    >
      {activeSection === "overview" ? (
        <OverviewPage health={health} info={info} error={error} onRefresh={() => void loadData()} />
      ) : null}

      {activeSection === "hardware" ? <HardwarePage info={info} /> : null}

      {activeSection === "settings" ? (
        <SettingsPage settingsData={settingsData} onUpdated={() => void loadData()} />
      ) : null}

      {activeSection === "models" ? (
        <PlaceholderPage
          title="Models"
          phase="Phase 4"
          description="Local model registry, Hugging Face and Ollama catalog discovery, and resumable downloads."
          deliverables={[
            "Import existing local GGUF files and inspect quantization/context metadata",
            "Search compatible open-weight models and track download progress/resume",
            "Assign stable model aliases (coding-fast, coding-smart) without reconfiguring agents",
          ]}
        />
      ) : null}

      {activeSection === "runtimes" ? (
        <PlaceholderPage
          title="Runtimes"
          phase="Phase 1 - Phase 3"
          description="Supervised lifecycle management for llama.cpp and local Ollama instances."
          deliverables={[
            "Discover local llama-server binaries and Ollama installations automatically",
            "Start, stop, and restart model instances with validated GPU layer and context settings",
            "Track runtime state transitions and bounded crash recovery",
          ]}
        />
      ) : null}

      {activeSection === "integrations" ? (
        <PlaceholderPage
          title="API & Integrations"
          phase="Phase 2"
          description="Unified OpenAI-compatible local gateway and copyable coding-agent setup guides."
          deliverables={[
            "Serve OpenAI-compatible /v1/models and /v1/chat/completions on 127.0.0.1:4000",
            "Generate and rotate local API keys without exposing secrets in logs",
            "Tested configuration templates for OpenCode, Aider, Continue, Cline, and Roo Code",
          ]}
        />
      ) : null}

      {activeSection === "monitoring" ? (
        <PlaceholderPage
          title="Monitoring"
          phase="Phase 5"
          description="Local inference latency, tokens/sec, memory consumption, and error rate metrics."
          deliverables={[
            "Track TTFT, tokens per second, and model load duration locally",
            "Monitor host RAM, CPU, and GPU/VRAM usage during active coding-agent sessions",
          ]}
        />
      ) : null}

      {activeSection === "logs" ? (
        <PlaceholderPage
          title="Logs"
          phase="Phase 1"
          description="Control plane and managed runtime logs with credential redaction."
          deliverables={[
            "Stream structured logs from logs/chassis.log and supervised llama-server processes",
            "Inspect startup diagnostics and runtime exit codes cleanly",
          ]}
        />
      ) : null}
    </Layout>
  );
}

export default App;
