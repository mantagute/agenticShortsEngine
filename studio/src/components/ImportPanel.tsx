/**
 * @file Painel de importação manual e CSV (TikTok Studio / outras redes).
 *
 * Permite preencher métricas de plataformas sem API de analytics completa
 * (como TikTok `draft` / Production) diretamente no banco `platform_metrics_snapshot`,
 * alimentando Overview, Top Episodes, Raio-X e o loop de Grounding Social da LLM.
 */

import { useState } from "react";
import type { ChangeEvent, FormEvent } from "react";
import { Upload } from "lucide-react";

import { importPlatformMetrics } from "../api/client";
import type { EpisodeItem, ImportMetricsPayload } from "../types";
import styles from "./ImportPanel.module.css";

/** Props esperadas pelo painel `ImportPanel`. */
export type ImportPanelProps = {
  /** Lista de episódios disponíveis para associação das métricas. */
  episodes: EpisodeItem[];
  /** Callback acionado após importação bem-sucedida para atualizar o painel. */
  onImported: () => Promise<void>;
};

/** Parse simples de 1 linha CSV do TikTok Studio para pré-preencher os campos. */
function parseCsvMetricRow(rawCsv: string): Partial<{
  views: number;
  likes: number;
  comments: number;
  shares: number;
  saves: number;
  avgWatchSeconds: number;
  avgViewPct: number;
}> {
  const lines = rawCsv
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  if (lines.length < 2) {
    return {};
  }

  const headers = lines[0].split(",").map((h) => h.replace(/"/g, "").trim().toLowerCase());
  const values = lines[1].split(",").map((v) => v.replace(/"/g, "").trim());

  const findNumber = (candidates: string[]): number | undefined => {
    for (const key of candidates) {
      const idx = headers.findIndex((h) => h.includes(key));
      if (idx >= 0 && values[idx]) {
        const cleaned = values[idx].replace(/[%\s,]/g, "");
        const parsed = Number(cleaned);
        if (Number.isFinite(parsed)) {
          return parsed;
        }
      }
    }
    return undefined;
  };

  return {
    views: findNumber(["view", "play"]),
    likes: findNumber(["like"]),
    comments: findNumber(["comment"]),
    shares: findNumber(["share"]),
    saves: findNumber(["save", "bookmark", "favorite"]),
    avgWatchSeconds: findNumber(["average watch", "avg watch", "watch time"]),
    avgViewPct: findNumber(["watched full", "completion", "retention"]),
  };
}

/** Formulário modular para importar métricas de TikTok e outras redes. */
export function ImportPanel({ episodes, onImported }: ImportPanelProps) {
  const published = episodes.filter((ep) => ep.status === "PUBLISHED");
  const selectable = published.length > 0 ? published : episodes;

  const [episodeKey, setEpisodeKey] = useState(selectable[0]?.episode_key ?? "");
  const [platform, setPlatform] = useState<ImportMetricsPayload["platform"]>("tiktok");
  const [externalId, setExternalId] = useState("manual");
  const [views, setViews] = useState("0");
  const [reach, setReach] = useState("0");
  const [likes, setLikes] = useState("0");
  const [comments, setComments] = useState("0");
  const [shares, setShares] = useState("0");
  const [saves, setSaves] = useState("0");
  const [avgWatchSec, setAvgWatchSec] = useState("0");
  const [avgViewPct, setAvgViewPct] = useState("");
  const [topComments, setTopComments] = useState("");

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const activeKey = episodeKey || selectable[0]?.episode_key || "";

  async function handleCsvUpload(event: ChangeEvent<HTMLInputElement>): Promise<void> {
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }
    const content = await file.text();
    const parsed = parseCsvMetricRow(content);
    if (parsed.views !== undefined) setViews(String(parsed.views));
    if (parsed.likes !== undefined) setLikes(String(parsed.likes));
    if (parsed.comments !== undefined) setComments(String(parsed.comments));
    if (parsed.shares !== undefined) setShares(String(parsed.shares));
    if (parsed.saves !== undefined) setSaves(String(parsed.saves));
    if (parsed.avgWatchSeconds !== undefined) setAvgWatchSec(String(parsed.avgWatchSeconds));
    if (parsed.avgViewPct !== undefined) setAvgViewPct(String(parsed.avgViewPct));
    setSuccess(`Pre-filled fields from "${file.name}". Review and click Save Snapshot.`);
    setError(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!activeKey) {
      setError("Select an episode before importing metrics.");
      return;
    }

    setSaving(true);
    setError(null);
    setSuccess(null);
    try {
      const commentLines = topComments
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean);

      const payload: ImportMetricsPayload = {
        episode_key: activeKey,
        platform,
        external_video_id: externalId.trim() || "manual",
        views: Math.max(0, Number(views) || 0),
        reach: Math.max(0, Number(reach) || 0),
        likes: Math.max(0, Number(likes) || 0),
        comments: Math.max(0, Number(comments) || 0),
        shares: Math.max(0, Number(shares) || 0),
        saves: Math.max(0, Number(saves) || 0),
        avg_watch_seconds: Math.max(0, Number(avgWatchSec) || 0),
        top_comments: commentLines,
      };
      if (avgViewPct.trim() !== "") {
        payload.avg_view_pct = Math.max(0, Number(avgViewPct) || 0);
      }

      const saved = await importPlatformMetrics(payload);
      await onImported();
      setSuccess(
        `Saved ${saved.platform.toUpperCase()} snapshot (${saved.snapshot_key.slice(0, 8)}) for episode ${saved.episode_key.slice(0, 8)}.`
      );
      setTopComments("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to import metrics snapshot.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="card">
      <div className="card-title">
        <span>Import Platform Metrics (TikTok Studio / Manual / CSV)</span>
        <span className="mono">Feeds Overview, X-Ray &amp; LLM Grounding</span>
      </div>

      <div className={styles.csvBar}>
        <div>
          <strong>Optional CSV Pre-fill</strong>
          <div className="mono">
            Upload a TikTok Studio CSV export to pre-fill views, likes, shares, and watch time.
          </div>
        </div>
        <label className="btn">
          <Upload size={15} />
          Load CSV
          <input
            type="file"
            accept=".csv,text/csv"
            onChange={(e) => void handleCsvUpload(e)}
            style={{ display: "none" }}
          />
        </label>
      </div>

      {error && <div className="alert-error">{error}</div>}
      {success && <div className={styles.successBanner}>{success}</div>}

      <form onSubmit={(e) => void handleSubmit(e)}>
        <div className={styles.rowTwo}>
          <div>
            <label htmlFor="imp-episode" className={styles.fieldLabel}>
              Episode
            </label>
            <select
              id="imp-episode"
              className={styles.control}
              value={activeKey}
              onChange={(e) => setEpisodeKey(e.target.value)}
            >
              {selectable.length === 0 ? (
                <option value="">No episodes available</option>
              ) : (
                selectable.map((ep) => (
                  <option key={ep.episode_key} value={ep.episode_key}>
                    [{ep.locale}] {ep.headline_card ?? "(untitled)"} ({ep.episode_key.slice(0, 8)})
                  </option>
                ))
              )}
            </select>
          </div>
          <div>
            <label htmlFor="imp-platform" className={styles.fieldLabel}>
              Platform
            </label>
            <select
              id="imp-platform"
              className={styles.control}
              value={platform}
              onChange={(e) =>
                setPlatform(e.target.value as ImportMetricsPayload["platform"])
              }
            >
              <option value="tiktok">TikTok</option>
              <option value="instagram">Instagram</option>
              <option value="facebook">Facebook</option>
              <option value="youtube">YouTube</option>
            </select>
          </div>
        </div>

        <div className={styles.grid}>
          <div>
            <label htmlFor="imp-views" className={styles.fieldLabel}>
              Views
            </label>
            <input
              id="imp-views"
              type="number"
              min="0"
              className={styles.control}
              value={views}
              onChange={(e) => setViews(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="imp-reach" className={styles.fieldLabel}>
              Reach
            </label>
            <input
              id="imp-reach"
              type="number"
              min="0"
              className={styles.control}
              value={reach}
              onChange={(e) => setReach(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="imp-likes" className={styles.fieldLabel}>
              Likes
            </label>
            <input
              id="imp-likes"
              type="number"
              min="0"
              className={styles.control}
              value={likes}
              onChange={(e) => setLikes(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="imp-comments" className={styles.fieldLabel}>
              Comments
            </label>
            <input
              id="imp-comments"
              type="number"
              min="0"
              className={styles.control}
              value={comments}
              onChange={(e) => setComments(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="imp-shares" className={styles.fieldLabel}>
              Shares
            </label>
            <input
              id="imp-shares"
              type="number"
              min="0"
              className={styles.control}
              value={shares}
              onChange={(e) => setShares(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="imp-saves" className={styles.fieldLabel}>
              Saves
            </label>
            <input
              id="imp-saves"
              type="number"
              min="0"
              className={styles.control}
              value={saves}
              onChange={(e) => setSaves(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="imp-watch" className={styles.fieldLabel}>
              Avg Watch Time (seconds)
            </label>
            <input
              id="imp-watch"
              type="number"
              min="0"
              step="0.1"
              className={styles.control}
              value={avgWatchSec}
              onChange={(e) => setAvgWatchSec(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="imp-pct" className={styles.fieldLabel}>
              Avg Retention % (optional)
            </label>
            <input
              id="imp-pct"
              type="number"
              min="0"
              max="500"
              step="0.1"
              placeholder="Auto-computed if empty"
              className={styles.control}
              value={avgViewPct}
              onChange={(e) => setAvgViewPct(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="imp-ext-id" className={styles.fieldLabel}>
              External Video ID (optional)
            </label>
            <input
              id="imp-ext-id"
              type="text"
              className={styles.control}
              value={externalId}
              onChange={(e) => setExternalId(e.target.value)}
            />
          </div>
        </div>

        <div>
          <label htmlFor="imp-top-comments" className={styles.fieldLabel}>
            Top Comments (one per line — feeds Social Grounding)
          </label>
          <textarea
            id="imp-top-comments"
            className={styles.textarea}
            placeholder={"Great episode!\nDo a part 2 about rent prices!"}
            value={topComments}
            onChange={(e) => setTopComments(e.target.value)}
          />
        </div>

        <div className={styles.actions}>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={saving || selectable.length === 0}
          >
            <Upload size={15} />
            {saving ? "Saving..." : "Save Snapshot"}
          </button>
          <span className="mono">
            If Avg Retention % is blank, it is derived from Avg Watch Time ÷ episode duration.
          </span>
        </div>
      </form>
    </section>
  );
}
