import { useCallback, useEffect, useState } from "react";
import { Layout } from "./components/Layout";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { LogsPage } from "./pages/LogsPage";
import { ModelsPage } from "./pages/ModelsPage";
import { MonitoringPage } from "./pages/MonitoringPage";
import { OverviewPage } from "./pages/OverviewPage";
import { RuntimesPage } from "./pages/RuntimesPage";
import { SettingsPage } from "./pages/SettingsPage";
import {
  fetchAliases,
  fetchApiKeyInfo,
  fetchModels,
  fetchPresets,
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
  LlamaPresetItem,
  ModelItem,
  RuntimeItem,
  SettingsResponse,
  SystemHealth,
  SystemInfo,
} from "./types/system";
import type { NavSection } from "./utils/format";

const VALID_SECTIONS: ReadonlySet<string> = new Set([
  "overview",
  "models",
  "runtimes",
  "integrations",
  "monitoring",
  "settings",
  "logs",
]);

function readSectionFromHash(): NavSection {
  if (typeof window === "undefined") {
    return "overview";
  }
  const raw = window.location.hash.replace(/^#\/?/, "").trim();
  return VALID_SECTIONS.has(raw) ? (raw as NavSection) : "overview";
}

export function App() {
  const [activeSection, setActiveSection] = useState<NavSection>(() => readSectionFromHash());
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [info, setInfo] = useState<SystemInfo | null>(null);
  const [settingsData, setSettingsData] = useState<SettingsResponse | null>(null);
  const [models, setModels] = useState<ModelItem[]>([]);
  const [presets, setPresets] = useState<LlamaPresetItem[]>([]);
  const [runtimes, setRuntimes] = useState<RuntimeItem[]>([]);
  const [aliases, setAliases] = useState<AliasItem[]>([]);
  const [apiKeyInfo, setApiKeyInfo] = useState<ApiKeyInfo | null>(null);
  const [recentRequests, setRecentRequests] = useState<GatewayRequestItem[]>([]);
  const [preselectedModelId, setPreselectedModelId] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setRefreshing(true);
    try {
      const [
        healthRes,
        infoRes,
        settingsRes,
        modelsRes,
        presetsRes,
        runtimesRes,
        aliasesRes,
        keyRes,
        reqsRes,
      ] = await Promise.all([
        fetchSystemHealth(),
        fetchSystemInfo(),
        fetchSettings(),
        fetchModels(),
        fetchPresets(),
        fetchRuntimes(),
        fetchAliases(),
        fetchApiKeyInfo(false),
        fetchRecentRequests(15),
      ]);
      setHealth(healthRes);
      setInfo(infoRes);
      setSettingsData(settingsRes);
      setModels(modelsRes.models);
      setPresets(presetsRes.presets);
      setRuntimes(runtimesRes.runtimes);
      setAliases(aliasesRes.aliases);
      setApiKeyInfo(keyRes);
      setRecentRequests(reqsRes.requests);
      setLastUpdated(new Date().toLocaleTimeString());
      setError(null);
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect to Chassis backend.");
      return false;
    } finally {
      setRefreshing(false);
    }
  }, []);

  const refreshAll = useCallback(async () => {
    await loadData();
  }, [loadData]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    function handleHashChange() {
      setActiveSection(readSectionFromHash());
    }
    window.addEventListener("hashchange", handleHashChange);
    return () => window.removeEventListener("hashchange", handleHashChange);
  }, []);

  const selectSection = useCallback((section: NavSection) => {
    setActiveSection(section);
    if (typeof window !== "undefined") {
      const nextHash = `#${section}`;
      if (window.location.hash !== nextHash) {
        window.history.pushState(null, "", nextHash);
      }
    }
  }, []);

  const refreshRuntimesOnly = useCallback(async () => {
    try {
      const [runtimesRes, aliasesRes, healthRes] = await Promise.all([
        fetchRuntimes(),
        fetchAliases(),
        fetchSystemHealth(),
      ]);
      setRuntimes(runtimesRes.runtimes);
      setAliases(aliasesRes.aliases);
      setHealth(healthRes);
    } catch {
      // Keep existing state on transient poll failure; full refresh surfaces errors.
    }
  }, []);

  const persistedCtx = settingsData?.persisted["defaults.context_length"];
  const persistedSlots = settingsData?.persisted["defaults.parallel_slots"];
  const defaultContextLength =
    typeof persistedCtx === "number"
      ? persistedCtx
      : (settingsData?.config.defaults.context_length ?? 8192);
  const defaultParallelSlots =
    typeof persistedSlots === "number"
      ? persistedSlots
      : (settingsData?.config.defaults.parallel_slots ?? 1);
  const gatewayUrl = apiKeyInfo?.gateway_url ?? "http://127.0.0.1:4000/v1";

  function handleLoadModelInRuntime(modelId: string) {
    setPreselectedModelId(modelId);
    selectSection("runtimes");
  }

  const handleConsumePreselectedModel = useCallback(() => {
    setPreselectedModelId(null);
  }, []);

  const isHealthy = health?.status === "ok" && !error;
  const statusLabel = error ? "Offline" : health?.status === "ok" ? "Ready" : "Starting";
  const controlPlaneAddress = health
    ? `${health.control_plane.host}:${health.control_plane.port}`
    : "127.0.0.1:8787";
  const externalAccess = Boolean(health?.privacy.external_access);

  return (
    <Layout
      activeSection={activeSection}
      onSelectSection={selectSection}
      statusLabel={statusLabel}
      isHealthy={isHealthy}
      controlPlaneAddress={controlPlaneAddress}
      externalAccess={externalAccess}
      connectionError={error}
    >
      {activeSection === "overview" ? (
        <OverviewPage
          health={health}
          info={info}
          runtimes={runtimes}
          recentRequests={recentRequests}
          gatewayUrl={gatewayUrl}
          refreshing={refreshing}
          lastUpdated={lastUpdated}
          error={error}
          onRefresh={loadData}
        />
      ) : null}

      {activeSection === "models" ? (
        <ModelsPage
          models={models}
          defaultModelsDir={settingsData?.config.storage.models_directory ?? "models"}
          defaultPresetsFile={settingsData?.config.runtimes.llama_cpp.presets_file ?? ""}
          onRefresh={refreshAll}
          onLoadModel={handleLoadModelInRuntime}
        />
      ) : null}

      {activeSection === "runtimes" ? (
        <RuntimesPage
          runtimes={runtimes}
          models={models}
          presets={presets}
          info={info}
          preselectedModelId={preselectedModelId}
          onConsumePreselectedModel={handleConsumePreselectedModel}
          defaultContextLength={defaultContextLength}
          defaultParallelSlots={defaultParallelSlots}
          onPoll={refreshRuntimesOnly}
          onRefresh={refreshAll}
          onOpenLogs={() => selectSection("logs")}
        />
      ) : null}

      {activeSection === "integrations" ? (
        <IntegrationsPage
          aliases={aliases}
          models={models}
          runtimes={runtimes}
          defaultContextLength={defaultContextLength}
          apiKeyInfo={apiKeyInfo}
          onRefresh={() => loadData()}
          onApiKeyUpdated={(next) => setApiKeyInfo(next)}
        />
      ) : null}

      {activeSection === "settings" ? (
        <SettingsPage settingsData={settingsData} onUpdated={() => loadData()} />
      ) : null}

      {activeSection === "logs" ? <LogsPage runtimes={runtimes} /> : null}

      {activeSection === "monitoring" ? <MonitoringPage /> : null}
    </Layout>
  );
}

export default App;
