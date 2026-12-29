/**
 * @file Painel operacional da fila de produção (`GET /episodes` + Requeue).
 *
 * Substitui consultas manuais via SSH/psql: lista o estado ao vivo dos
 * episódios, `prompt_version`, custo FinOps, links publicados e permite
 * re-enfileirar episódios em `FAILED` com 1 clique.
 */

import { useState } from "react";
import { RotateCcw } from "lucide-react";

import { STATUS_COLORS, STUDIO_COLORS } from "../theme";
import type { EpisodeItem } from "../types";
import { formatTimestamp, formatUsd } from "../utils/formatters";
import styles from "./QueuePanel.module.css";

const STATUS_FILTERS = [
  "ALL",
  "SCRIPTED",
  "AWAITING_APPROVAL",
  "PUBLISHED",
  "FAILED",
] as const;

/** Props esperadas pelo painel `QueuePanel`. */
export type QueuePanelProps = {
  /** Lista de episódios retornada por `GET /episodes`. */
  episodes: EpisodeItem[];
  /** Indica carregamento em andamento. */
  loading: boolean;
  /** Callback para abrir o Raio-X de um episódio. */
  onSelectEpisode: (episodeKey: string) => void;
  /** Callback para re-enfileirar um episódio em `FAILED`. */
  onRequeue: (episodeKey: string) => Promise<void>;
  /** Callback opcional para abrir o episódio diretamente no Veo Studio. */
  onOpenInVeo?: (episodeKey: string) => void;
};

/** Tabela operacional da fila de produção com filtro por status e requeue. */
export function QueuePanel({
  episodes,
  loading,
  onSelectEpisode,
  onRequeue,
  onOpenInVeo,
}: QueuePanelProps) {
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [requeueingKey, setRequeueingKey] = useState<string | null>(null);

  const visible =
    statusFilter === "ALL"
      ? episodes
      : episodes.filter((ep) => ep.status === statusFilter);

  async function handleRequeueClick(episodeKey: string): Promise<void> {
    setRequeueingKey(episodeKey);
    try {
      await onRequeue(episodeKey);
    } finally {
      setRequeueingKey(null);
    }
  }

  return (
    <section className="card">
      <div className="card-title">
        <span>Production Queue (Zero-SSH Ops)</span>
        <span className="mono">{visible.length} episodes</span>
      </div>

      <div className={styles.filterRow}>
        {STATUS_FILTERS.map((st) => (
          <button
            key={st}
            type="button"
            className={`btn ${statusFilter === st ? "btn-active" : ""}`}
            onClick={() => setStatusFilter(st)}
          >
            {st}
          </button>
        ))}
      </div>

      {loading && episodes.length === 0 ? (
        <div className="empty-state">Loading production queue...</div>
      ) : visible.length === 0 ? (
        <div className="empty-state">No episodes match this status filter.</div>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Status</th>
                <th>Locale</th>
                <th>Headline / Prompt</th>
                <th>Publications</th>
                <th>Cost</th>
                <th>Updated</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((ep) => {
                const stColor = STATUS_COLORS[ep.status] ?? STUDIO_COLORS.muted;
                return (
                  <tr key={ep.episode_key}>
                    <td>
                      <div className="link-row">
                        <span
                          className="badge"
                          style={{
                            color: stColor,
                            borderColor: stColor,
                            background: `${stColor}1a`,
                          }}
                        >
                          {ep.status}
                        </span>
                        {ep.visual_renderer === "veo_manual" && (
                          <span
                            className="badge"
                            style={{
                              color: STUDIO_COLORS.accent,
                              borderColor: STUDIO_COLORS.accent,
                              background: `${STUDIO_COLORS.accent}1a`,
                            }}
                          >
                            VEO
                          </span>
                        )}
                        {ep.visual_renderer === "veo_remotion_cinema_3d" && (
                          <span
                            className="badge"
                            style={{
                              color: STUDIO_COLORS.success,
                              borderColor: STUDIO_COLORS.success,
                              background: `${STUDIO_COLORS.success}1a`,
                            }}
                          >
                            VEO 3D
                          </span>
                        )}
                      </div>
                      {ep.attempts > 0 && (
                        <div className="mono">attempts: {ep.attempts}</div>
                      )}
                    </td>
                    <td>
                      <span className="mono">{ep.locale}</span>
                    </td>
                    <td>
                      <div
                        style={{ cursor: "pointer" }}
                        onClick={() => onSelectEpisode(ep.episode_key)}
                      >
                        {ep.headline_card ?? "(generating...)"}
                      </div>
                      <div className="mono">
                        {ep.episode_key.slice(0, 8)} · {ep.prompt_version ?? "—"}
                      </div>
                      {ep.last_error && (
                        <div className={styles.errorCell}>
                          {ep.last_error.slice(0, 120)}
                        </div>
                      )}
                    </td>
                    <td>
                      <div className="link-row">
                        {(ep.publications ?? []).map((pub) =>
                          pub.external_url ? (
                            <a
                              key={pub.platform}
                              className="pub-link"
                              href={pub.external_url}
                              target="_blank"
                              rel="noopener noreferrer"
                            >
                              {pub.platform.toUpperCase()}
                            </a>
                          ) : (
                            <span key={pub.platform} className="mono">
                              {pub.platform.toUpperCase()}:{pub.status}
                            </span>
                          )
                        )}
                      </div>
                    </td>
                    <td className="mono">{formatUsd(ep.total_cost_usd)}</td>
                    <td className="mono">{formatTimestamp(ep.updated_at)}</td>
                    <td>
                      <div className="link-row">
                        {ep.status === "FAILED" ? (
                          <button
                            type="button"
                            className="btn btn-danger"
                            disabled={requeueingKey === ep.episode_key}
                            onClick={() => handleRequeueClick(ep.episode_key)}
                          >
                            <RotateCcw size={14} />
                            {requeueingKey === ep.episode_key ? "..." : "Requeue"}
                          </button>
                        ) : (
                          <>
                            {onOpenInVeo &&
                              ((ep.status === "SCRIPT_APPROVED" &&
                                ep.visual_renderer === "veo_manual") ||
                                ep.status === "SCRIPTED") && (
                                <button
                                  type="button"
                                  className="btn btn-active"
                                  onClick={() => onOpenInVeo(ep.episode_key)}
                                >
                                  Veo Studio
                                </button>
                              )}
                            <button
                              type="button"
                              className="btn"
                              onClick={() => onSelectEpisode(ep.episode_key)}
                            >
                              X-Ray
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
