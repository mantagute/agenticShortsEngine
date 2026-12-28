/**
 * @file Painel Raio-X de retenção por turno (`GET /analytics/episode/{key}`).
 *
 * Cruza a curva de retenção com cada turno do roteiro, destacando o Hook 0-3s,
 * o `biggest_dropoff_turn`, métricas por rede social, fontes de tráfego e
 * comentários reais coletados para Grounding Social.
 */

import { ArrowLeft } from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { DIAGNOSIS_META, PLATFORM_META, SPEAKER_COLORS, STUDIO_COLORS } from "../theme";
import type { EpisodeAnalytics } from "../types";
import { formatInt, formatPct } from "../utils/formatters";
import styles from "./RetentionXRayPanel.module.css";

/** Props esperadas pelo painel `RetentionXRayPanel`. */
export type RetentionXRayPanelProps = {
  /** Dados detalhados do episódio selecionado. */
  analysis: EpisodeAnalytics | null;
  /** Indica carregamento em andamento. */
  loading: boolean;
  /** Callback para voltar à aba de visão geral. */
  onBack: () => void;
};

/** Raio-X completo de retenção, turnos e Grounding Social de um episódio. */
export function RetentionXRayPanel({
  analysis,
  loading,
  onBack,
}: RetentionXRayPanelProps) {
  if (loading && !analysis) {
    return <div className="card empty-state">Loading episode retention X-ray...</div>;
  }

  if (!analysis) {
    return (
      <div className="card empty-state">
        Select an episode from Overview or Production Queue to inspect its retention curve.
      </div>
    );
  }

  const retention = analysis.retention_analysis;
  const diag = DIAGNOSIS_META[retention.diagnosis] ?? {
    label: retention.diagnosis,
    color: STUDIO_COLORS.muted,
  };
  const dropIdx = retention.biggest_dropoff_turn?.turn_index ?? -1;

  const chartData = retention.turn_retention.map((turn) => ({
    label: `T${turn.turn_index} (${turn.start_s}s)`,
    retentionPct: turn.end_watch_pct,
    dropPct: turn.drop_pct,
  }));

  const allComments = Array.from(
    new Set(
      Object.values(analysis.platforms).flatMap((snap) => snap.top_comments)
    )
  );

  return (
    <div>
      <div className={styles.headerRow}>
        <div className={styles.titleGroup}>
          <h2>{analysis.youtube_title ?? analysis.headline_card ?? "(untitled)"}</h2>
          <div className="mono">
            {analysis.locale} · {analysis.episode_key}
          </div>
        </div>
        <div className="controls">
          <span
            className="badge"
            style={{
              color: diag.color,
              borderColor: diag.color,
              background: `${diag.color}1a`,
            }}
          >
            {diag.label}
          </span>
          <button type="button" className="btn" onClick={onBack}>
            <ArrowLeft size={15} /> Back to Overview
          </button>
        </div>
      </div>

      <section className={styles.checkpoints}>
        <div className="card">
          <p className={styles.checkpointLabel}>Hook Hold (0-3s)</p>
          <p className={styles.checkpointValue}>{formatPct(retention.hook_hold_3s_pct)}</p>
        </div>
        <div className="card">
          <p className={styles.checkpointLabel}>At 25%</p>
          <p className={styles.checkpointValue}>{formatPct(retention.retention_25_pct)}</p>
        </div>
        <div className="card">
          <p className={styles.checkpointLabel}>At 50%</p>
          <p className={styles.checkpointValue}>{formatPct(retention.retention_50_pct)}</p>
        </div>
        <div className="card">
          <p className={styles.checkpointLabel}>At 75%</p>
          <p className={styles.checkpointValue}>{formatPct(retention.retention_75_pct)}</p>
        </div>
        <div className="card">
          <p className={styles.checkpointLabel}>End (~98%)</p>
          <p className={styles.checkpointValue}>{formatPct(retention.retention_end_pct)}</p>
        </div>
      </section>

      <section className="card">
        <h3 className="card-title">
          Retention Curve by Turn
          <span className="mono">
            Source: {(retention.source_platform ?? "pending").toUpperCase()}
          </span>
        </h3>
        {!retention.has_curve || chartData.length === 0 ? (
          <div className="empty-state">
            Retention curve pending (YouTube Analytics populates 1%-100% curves after ~50-100 views).
          </div>
        ) : (
          <div className={styles.chartWrap}>
            <ResponsiveContainer>
              <AreaChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke={STUDIO_COLORS.border} />
                <XAxis dataKey="label" stroke={STUDIO_COLORS.muted} />
                <YAxis domain={[0, 100]} stroke={STUDIO_COLORS.muted} />
                <Tooltip
                  contentStyle={{
                    background: STUDIO_COLORS.surfaceAlt,
                    border: `1px solid ${STUDIO_COLORS.border}`,
                    borderRadius: 8,
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="retentionPct"
                  stroke={STUDIO_COLORS.accent}
                  fill={`${STUDIO_COLORS.accent}33`}
                  strokeWidth={2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </section>

      <section className={styles.gridTwo}>
        <div className="card">
          <h3 className="card-title">Script Turn Timeline</h3>
          {retention.turn_retention.length === 0 ? (
            <div className="empty-state">No turn retention mapping yet.</div>
          ) : (
            <div className={styles.turnList}>
              {retention.turn_retention.map((turn) => {
                const isDropoff = turn.turn_index === dropIdx;
                const spColor = SPEAKER_COLORS[turn.speaker] ?? STUDIO_COLORS.accent;
                return (
                  <div
                    key={turn.turn_index}
                    className={`${styles.turnRow} ${isDropoff ? styles.turnDropoff : ""}`}
                  >
                    <div className={styles.turnHead}>
                      <span>
                        <strong style={{ color: spColor }}>
                          T{turn.turn_index} {turn.speaker.toUpperCase()}
                        </strong>{" "}
                        <span className="mono">
                          ({turn.emotion}) · {turn.start_s}s–{turn.end_s}s
                        </span>
                      </span>
                      <span className="mono">
                        {formatPct(turn.start_watch_pct)} → {formatPct(turn.end_watch_pct)}{" "}
                        <strong>
                          ({turn.drop_pct > 0 ? `-${turn.drop_pct}%` : `+${Math.abs(turn.drop_pct)}%`})
                        </strong>
                      </span>
                    </div>
                    <p className={styles.turnText}>{turn.text}</p>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className={styles.sideStack}>
          <div className="card">
            <h3 className="card-title">Platform Breakdown</h3>
            {Object.keys(analysis.platforms).length === 0 ? (
              <div className="empty-state">No platform snapshots yet.</div>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Platform</th>
                      <th>Views</th>
                      <th>Likes</th>
                      <th>Ret %</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.values(analysis.platforms).map((snap) => {
                      const meta = PLATFORM_META[snap.platform] ?? {
                        label: snap.platform,
                        color: STUDIO_COLORS.muted,
                      };
                      return (
                        <tr key={snap.platform}>
                          <td>
                            <strong style={{ color: meta.color }}>{meta.label}</strong>
                          </td>
                          <td>{formatInt(snap.views)}</td>
                          <td>{formatInt(snap.likes)}</td>
                          <td>{formatPct(snap.avg_view_pct || null)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="card">
            <h3 className="card-title">Top Comments (Social Grounding)</h3>
            {allComments.length === 0 ? (
              <div className="empty-state">No audience comments captured yet.</div>
            ) : (
              <ul className={styles.commentList}>
                {allComments.slice(0, 8).map((comment, idx) => (
                  <li key={`${idx}-${comment.slice(0, 16)}`}>{comment}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
