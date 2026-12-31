import { useCallback, useEffect, useState } from "react";
import { Layout } from "./components/Layout";
import { HardwarePage } from "./pages/HardwarePage";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { LogsPage } from "./pages/LogsPage";
import { ModelsPage } from "./pages/ModelsPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PlaceholderPage } from "./pages/PlaceholderPage";
import { RuntimesPage } from "./pages/RuntimesPage";
import { SettingsPage } from "./pages/SettingsPage";
import {
  fetchAliases,
  fetchApiKeyInfo,
  fetchModels,
  fetchRecentRequests,
  fetchRuntimes,
  fetchSettings,
  fetchSystemHealth,
  fetchSystemInfo,
} from "./services/api";
import type {
  AliasItem,
  ApiKeyInfo,
  GatewayRequestItem,
  ModelItem,
  RuntimeItem,
  SettingsResponse,
  SystemHealth,
  SystemInfo,
} from "./types/system";
import type { NavSection } from "./utils/format";

export function App() {
  const [activeSection, setActiveSection] = useState<NavSection>("overview");
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [info, setInfo] = useState<SystemInfo | null>(null);
  const [settingsData, setSettingsData] = useState<SettingsResponse | null>(null);
  const [models, setModels] = useState<ModelItem[]>([]);
  const [runtimes, setRuntimes] = useState<RuntimeItem[]>([]);
  const [aliases, setAliases] = useState<AliasItem[]>([]);
  const [apiKeyInfo, setApiKeyInfo] = useState<ApiKeyInfo | null>(null);
  const [recentRequests, setRecentRequests] = useState<GatewayRequestItem[]>([]);
  const [preselectedModelId, setPreselectedModelId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const [
        healthRes,
        infoRes,
        settingsRes,
        modelsRes,
        runtimesRes,
        aliasesRes,
        keyRes,
        reqsRes,
      ] = await Promise.all([
        fetchSystemHealth(),
        fetchSystemInfo(),
        fetchSettings(),
        fetchModels(),
        fetchRuntimes(),
        fetchAliases(),
        fetchApiKeyInfo(false),
        fetchRecentRequests(15),
      ]);
      setHealth(healthRes);
      setInfo(infoRes);
      setSettingsData(settingsRes);
      setModels(modelsRes.models);
      setRuntimes(runtimesRes.runtimes);
      setAliases(aliasesRes.aliases);
      setApiKeyInfo(keyRes);
      setRecentRequests(reqsRes.requests);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect to Chassis backend.");
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  function handleLoadModelInRuntime(modelId: string) {
    setPreselectedModelId(modelId);
    setActiveSection("runtimes");
  }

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
        <OverviewPage
          health={health}
          info={info}
          runtimes={runtimes}
          recentRequests={recentRequests}
          error={error}
          onRefresh={() => void loadData()}
        />
      ) : null}

      {activeSection === "models" ? (
        <ModelsPage
          models={models}
          defaultModelsDir={settingsData?.config.storage.models_directory ?? "models"}
          onRefresh={() => void loadData()}
          onLoadModel={handleLoadModelInRuntime}
        />
      ) : null}

      {activeSection === "runtimes" ? (
        <RuntimesPage
          runtimes={runtimes}
          models={models}
          preselectedModelId={preselectedModelId}
          onRefresh={() => void loadData()}
          onOpenLogs={() => setActiveSection("logs")}
        />
      ) : null}

      {activeSection === "integrations" ? (
        <IntegrationsPage
          aliases={aliases}
          models={models}
          apiKeyInfo={apiKeyInfo}
          onRefresh={() => void loadData()}
          onApiKeyUpdated={(next) => setApiKeyInfo(next)}
        />
      ) : null}

      {activeSection === "hardware" ? <HardwarePage info={info} /> : null}

      {activeSection === "settings" ? (
        <SettingsPage settingsData={settingsData} onUpdated={() => void loadData()} />
      ) : null}

      {activeSection === "logs" ? <LogsPage runtimes={runtimes} /> : null}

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
    </Layout>
  );
}

export default App;
