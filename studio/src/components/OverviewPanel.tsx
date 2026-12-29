/**
 * @file Painel principal de visão geral multi-plataforma do Studio Web.
 *
 * Exibe KPIs consolidados, gráfico comparativo YouTube × Instagram × Facebook,
 * seguidores por canal/idioma e ranking clicável de episódios para abrir o
 * Raio-X de retenção por turno.
 */

import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { PLATFORM_META, STUDIO_COLORS } from "../theme";
import type { AnalyticsOverview } from "../types";
import {
  buildPlatformChartRows,
  computeOverviewTotals,
  formatInt,
  formatPct,
  formatTimestamp,
} from "../utils/formatters";
import styles from "./OverviewPanel.module.css";

/** Props esperadas pelo painel `OverviewPanel`. */
export type OverviewPanelProps = {
  /** Dados consolidados retornados por `GET /analytics/overview`. */
  overview: AnalyticsOverview | null;
  /** Indica carregamento ativo dos dados. */
  loading: boolean;
  /** Callback disparado ao clicar em um episódio do ranking. */
  onSelectEpisode: (episodeKey: string) => void;
};

/** Visão consolidada de desempenho multi-plataforma e audiência. */
export function OverviewPanel({
  overview,
  loading,
  onSelectEpisode,
}: OverviewPanelProps) {
  if (loading && !overview) {
    return <div className="card empty-state">Loading multi-platform metrics...</div>;
  }

  if (!overview) {
    return <div className="card empty-state">No analytics data available yet.</div>;
  }

  const totals = computeOverviewTotals(overview);
  const chartRows = buildPlatformChartRows(overview);

  return (
    <div>
      <section className={styles.kpiGrid} aria-label="Key performance indicators">
        <div className="card">
          <p className={styles.kpiLabel}>Total Views</p>
          <p className={styles.kpiValue}>{formatInt(totals.views)}</p>
        </div>
        <div className="card">
          <p className={styles.kpiLabel}>Total Likes</p>
          <p className={styles.kpiValue}>{formatInt(totals.likes)}</p>
        </div>
        <div className="card">
          <p className={styles.kpiLabel}>Comments</p>
          <p className={styles.kpiValue}>{formatInt(totals.comments)}</p>
        </div>
        <div className="card">
          <p className={styles.kpiLabel}>Shares + Saves</p>
          <p className={styles.kpiValue}>{formatInt(totals.sharesAndSaves)}</p>
        </div>
        <div className="card">
          <p className={styles.kpiLabel}>Avg Retention</p>
          <p className={styles.kpiValue}>{formatPct(totals.avgRetentionPct)}</p>
        </div>
        <div className="card">
          <p className={styles.kpiLabel}>Total Followers</p>
          <p className={styles.kpiValue}>{formatInt(totals.followers)}</p>
        </div>
      </section>

      <section className={styles.gridTwo}>
        <div className="card">
          <h2 className="card-title">
            Views by Platform
            <span className="mono">{overview.published_episodes_analyzed} episodes</span>
          </h2>
          {chartRows.length === 0 ? (
            <div className="empty-state">No platform snapshots captured yet.</div>
          ) : (
            <div className={styles.chartWrap}>
              <ResponsiveContainer>
                <BarChart data={chartRows}>
                  <CartesianGrid strokeDasharray="3 3" stroke={STUDIO_COLORS.border} />
                  <XAxis dataKey="platform" stroke={STUDIO_COLORS.muted} />
                  <YAxis stroke={STUDIO_COLORS.muted} />
                  <Tooltip
                    contentStyle={{
                      background: STUDIO_COLORS.surfaceAlt,
                      border: `1px solid ${STUDIO_COLORS.border}`,
                      borderRadius: 8,
                    }}
                  />
                  <Bar dataKey="views" radius={[6, 6, 0, 0]}>
                    {chartRows.map((entry) => {
                      const key = entry.platform.toLowerCase();
                      const color = PLATFORM_META[key]?.color ?? STUDIO_COLORS.accent;
                      return <Cell key={entry.platform} fill={color} />;
                    })}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="card">
          <h2 className="card-title">Audience Snapshots</h2>
          {overview.audience.length === 0 ? (
            <div className="empty-state">No audience snapshots yet.</div>
          ) : (
            <div className={styles.audienceList}>
              {overview.audience.map((item) => {
                const meta = PLATFORM_META[item.platform] ?? {
                  label: item.platform,
                  color: STUDIO_COLORS.muted,
                };
                return (
                  <div
                    className={styles.audienceRow}
                    key={`${item.locale}-${item.platform}`}
                  >
                    <div>
                      <strong style={{ color: meta.color }}>{meta.label}</strong>{" "}
                      <span className="mono">{item.locale}</span>
                      <div className="mono">{formatTimestamp(item.captured_at)}</div>
                    </div>
                    <div className={styles.audienceRight}>
                      <strong>{formatInt(item.followers_count)}</strong>
                      <div className="mono">followers</div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </section>

      <section className="card">
        <h2 className="card-title">
          Top Episodes
          <span className="mono">Click any row for Retention X-Ray</span>
        </h2>
        {overview.top_episodes.length === 0 ? (
          <div className="empty-state">No published episodes ranked yet.</div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Locale</th>
                  <th>Headline</th>
                  <th>Total Views</th>
                  <th>YouTube</th>
                  <th>Instagram</th>
                  <th>Facebook</th>
                  <th>TikTok</th>
                </tr>
              </thead>
              <tbody>
                {overview.top_episodes.map((ep) => (
                  <tr
                    key={ep.episode_key}
                    className="clickable"
                    onClick={() => onSelectEpisode(ep.episode_key)}
                  >
                    <td>
                      <span className="mono">{ep.locale}</span>
                    </td>
                    <td>
                      <div>{ep.headline_card ?? "(untitled)"}</div>
                      <div className="mono">{ep.episode_key.slice(0, 8)}</div>
                    </td>
                    <td>
                      <strong>{formatInt(ep.total_views)}</strong>
                    </td>
                    <td>
                      {formatInt(ep.by_platform.youtube?.views ?? 0)}{" "}
                      <span className="mono">
                        ({formatPct(ep.by_platform.youtube?.avg_view_pct || null)})
                      </span>
                    </td>
                    <td>
                      {formatInt(ep.by_platform.instagram?.views ?? 0)}{" "}
                      <span className="mono">
                        ({formatPct(ep.by_platform.instagram?.avg_view_pct || null)})
                      </span>
                    </td>
                    <td>
                      {formatInt(ep.by_platform.facebook?.views ?? 0)}{" "}
                      <span className="mono">
                        ({formatPct(ep.by_platform.facebook?.avg_view_pct || null)})
                      </span>
                    </td>
                    <td>
                      {formatInt(ep.by_platform.tiktok?.views ?? 0)}{" "}
                      <span className="mono">
                        ({formatPct(ep.by_platform.tiktok?.avg_view_pct || null)})
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}