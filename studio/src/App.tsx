/**
 * @file Componente raiz do Agentic Shorts Engine Studio Web (`studio/`).
 *
 * Gerencia o estado de sessão `HttpOnly`, o filtro global de idioma e a
 * navegação entre Overview, Raio-X de Retenção e Fila de Produção.
 */

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  BarChart3,
  Clapperboard,
  Layers,
  LogOut,
  RefreshCw,
  Upload,
} from "lucide-react";

import {
  checkStudioSession,
  getAnalyticsOverview,
  getEpisodeAnalytics,
  listEpisodes,
  logoutStudio,
  requeueFailedEpisode,
  StudioApiError,
} from "./api/client";
import { ImportPanel } from "./components/ImportPanel";
import { LoginGate } from "./components/LoginGate";
import { OverviewPanel } from "./components/OverviewPanel";
import { QueuePanel } from "./components/QueuePanel";
import { RetentionXRayPanel } from "./components/RetentionXRayPanel";
import { VeoStudioPanel } from "./components/VeoStudioPanel";
import type {
  AnalyticsOverview,
  EpisodeAnalytics,
  EpisodeItem,
  LocaleFilter,
  StudioTab,
} from "./types";

const LOCALE_OPTIONS: Array<{ value: LocaleFilter; label: string }> = [
  { value: "all", label: "All" },
  { value: "pt-BR", label: "pt-BR" },
  { value: "en-US", label: "en-US" },
];

/** Aplicação principal do Studio Web autenticada via cookie `HttpOnly`. */
export default function App() {
  const [authChecked, setAuthChecked] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);

  const [tab, setTab] = useState<StudioTab>("overview");
  const [locale, setLocale] = useState<LocaleFilter>("all");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [episodes, setEpisodes] = useState<EpisodeItem[]>([]);
  const [selectedEpisode, setSelectedEpisode] = useState<EpisodeAnalytics | null>(null);
  const [veoEpisodeKey, setVeoEpisodeKey] = useState<string | null>(null);

  const loadDashboardData = useCallback(async (targetLocale: LocaleFilter) => {
    setLoading(true);
    setError(null);
    try {
      const [overviewData, episodeList] = await Promise.all([
        getAnalyticsOverview(targetLocale, 30),
        listEpisodes(targetLocale, undefined, 40),
      ]);
      setOverview(overviewData);
      setEpisodes(episodeList);
    } catch (err) {
      if (err instanceof StudioApiError && err.status === 403) {
        setAuthenticated(false);
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load studio data.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    checkStudioSession()
      .then(async () => {
        if (!active) {
          return;
        }
        setAuthenticated(true);
        const [overviewData, episodeList] = await Promise.all([
          getAnalyticsOverview("all", 30),
          listEpisodes("all", undefined, 40),
        ]);
        if (active) {
          setOverview(overviewData);
          setEpisodes(episodeList);
        }
      })
      .catch(() => {
        if (active) {
          setAuthenticated(false);
        }
      })
      .finally(() => {
        if (active) {
          setAuthChecked(true);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  function handleLocaleChange(nextLocale: LocaleFilter): void {
    setLocale(nextLocale);
    if (authenticated) {
      void loadDashboardData(nextLocale);
    }
  }

  async function handleSelectEpisode(episodeKey: string): Promise<void> {
    setTab("episode");
    setLoading(true);
    setError(null);
    try {
      const data = await getEpisodeAnalytics(episodeKey);
      setSelectedEpisode(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load episode analytics.");
    } finally {
      setLoading(false);
    }
  }

  async function handleRequeue(episodeKey: string): Promise<void> {
    setError(null);
    try {
      await requeueFailedEpisode(episodeKey);
      await loadDashboardData(locale);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to requeue episode.");
    }
  }

  async function handleLogout(): Promise<void> {
    await logoutStudio();
    setAuthenticated(false);
    setOverview(null);
    setEpisodes([]);
    setSelectedEpisode(null);
  }

  if (!authChecked) {
    return <div className="studio-shell empty-state">Checking session...</div>;
  }

  if (!authenticated) {
    return (
      <LoginGate
        onAuthenticated={() => {
          setAuthenticated(true);
          void loadDashboardData(locale);
        }}
      />
    );
  }

  return (
    <div className="studio-shell">
      <header className="topbar">
        <div className="brand">
          <BarChart3 size={24} color="#38bdf8" />
          <div>
            <h1>ASE Studio</h1>
            <p className="brand-sub">Mesa do Caos · Headline Chaos</p>
          </div>
        </div>

        <div className="controls">
          <div className="segmented" role="group" aria-label="Locale filter">
            {LOCALE_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                className={locale === opt.value ? "active" : ""}
                onClick={() => handleLocaleChange(opt.value)}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            className="btn"
            disabled={loading}
            onClick={() => void loadDashboardData(locale)}
          >
            <RefreshCw size={15} />
            {loading ? "Refreshing..." : "Refresh"}
          </button>

          <button type="button" className="btn" onClick={() => void handleLogout()}>
            <LogOut size={15} /> Logout
          </button>
        </div>
      </header>

      <nav className="tab-bar" aria-label="Studio views">
        <button
          type="button"
          className={`btn ${tab === "overview" ? "btn-active" : ""}`}
          onClick={() => setTab("overview")}
        >
          <BarChart3 size={15} /> Overview
        </button>
        <button
          type="button"
          className={`btn ${tab === "episode" ? "btn-active" : ""}`}
          onClick={() => setTab("episode")}
        >
          <Activity size={15} /> Retention X-Ray
        </button>
        <button
          type="button"
          className={`btn ${tab === "queue" ? "btn-active" : ""}`}
          onClick={() => setTab("queue")}
        >
          <Layers size={15} /> Production Queue
        </button>
        <button
          type="button"
          className={`btn ${tab === "import" ? "btn-active" : ""}`}
          onClick={() => setTab("import")}
        >
          <Upload size={15} /> Import Data
        </button>
        <button
          type="button"
          className={`btn ${tab === "veo" ? "btn-active" : ""}`}
          onClick={() => setTab("veo")}
        >
          <Clapperboard size={15} /> Veo Studio
        </button>
      </nav>

      {error && <div className="alert-error">{error}</div>}

      {tab === "overview" && (
        <OverviewPanel
          overview={overview}
          loading={loading}
          onSelectEpisode={(key) => void handleSelectEpisode(key)}
        />
      )}

      {tab === "episode" && (
        <RetentionXRayPanel
          analysis={selectedEpisode}
          loading={loading}
          onBack={() => setTab("overview")}
        />
      )}

      {tab === "queue" && (
        <QueuePanel
          episodes={episodes}
          loading={loading}
          onSelectEpisode={(key) => void handleSelectEpisode(key)}
          onRequeue={handleRequeue}
          onOpenInVeo={(key) => {
            setVeoEpisodeKey(key);
            setTab("veo");
          }}
        />
      )}

      {tab === "import" && (
        <ImportPanel
          episodes={episodes}
          onImported={() => loadDashboardData(locale)}
        />
      )}

      {tab === "veo" && (
        <VeoStudioPanel
          key={veoEpisodeKey ?? "default"}
          episodes={episodes}
          initialEpisodeKey={veoEpisodeKey}
          onAssembled={() => loadDashboardData(locale)}
        />
      )}
    </div>
  );
}
