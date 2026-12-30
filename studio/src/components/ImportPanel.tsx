/**
 * @file Painel plug-and-play de importação CSV (`Content.csv` do TikTok Studio) e manual.
 *
 * No modo padrão (`CSV Auto-Import`), basta arrastar o CSV exportado do TikTok Studio:
 * o backend faz parse por vídeo, extrai o ID da URL, cruza automaticamente com o episódio
 * correspondente (ID salvo -> similaridade CTA/roteiro) e permite importar tudo em 1 clique.
 */

import { useState } from "react";
import type { ChangeEvent, DragEvent, FormEvent } from "react";
import { Check, ExternalLink, Upload } from "lucide-react";

import {
  importPlatformMetrics,
  importPlatformMetricsBatch,
  previewAnalyticsCsv,
} from "../api/client";
import type {
  CsvPreviewResponse,
  EpisodeItem,
  ImportMetricsPayload,
} from "../types";
import styles from "./ImportPanel.module.css";

/** Props esperadas pelo painel `ImportPanel`. */
export type ImportPanelProps = {
  /** Lista de episódios disponíveis para associação das métricas. */
  episodes: EpisodeItem[];
  /** Callback acionado após importação bem-sucedida para atualizar o painel. */
  onImported: () => Promise<void>;
};

/** Estado local editável de seleção e episódio vinculado para cada linha do CSV. */
type RowSelection = {
  selected: boolean;
  episodeKey: string;
};

/** Painel com modo `CSV Auto-Import` (plug-and-play) e `Manual Entry`. */
export function ImportPanel({ episodes, onImported }: ImportPanelProps) {
  const published = episodes.filter((ep) => ep.status === "PUBLISHED");
  const selectable = published.length > 0 ? published : episodes;

  const [mode, setMode] = useState<"csv" | "manual">("csv");
  const [platform, setPlatform] = useState<ImportMetricsPayload["platform"]>("tiktok");

  // Estado do fluxo plug-and-play CSV Auto-Import.
  const [dragging, setDragging] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [importingBatch, setImportingBatch] = useState(false);
  const [csvPreview, setCsvPreview] = useState<CsvPreviewResponse | null>(null);
  const [rowSelections, setRowSelections] = useState<Record<number, RowSelection>>({});

  // Estado do formulário manual (comentários / ajustes pontuais).
  const [episodeKey, setEpisodeKey] = useState(selectable[0]?.episode_key ?? "");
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
  const [savingManual, setSavingManual] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const activeKey = episodeKey || selectable[0]?.episode_key || "";

  async function processCsvFile(file: File): Promise<void> {
    setPreviewing(true);
    setError(null);
    setSuccess(null);
    setCsvPreview(null);
    setRowSelections({});
    try {
      const response = await previewAnalyticsCsv(file, platform);
      setCsvPreview(response);
      const initialSelections: Record<number, RowSelection> = {};
      for (const row of response.rows) {
        const matchedKey = row.matched_episode_key ?? "";
        initialSelections[row.row_index] = {
          selected: Boolean(matchedKey),
          episodeKey: matchedKey,
        };
      }
      setRowSelections(initialSelections);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to parse CSV file."
      );
    } finally {
      setPreviewing(false);
    }
  }

  function handleCsvInputChange(event: ChangeEvent<HTMLInputElement>): void {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file) {
      void processCsvFile(file);
    }
  }

  function handleDrop(event: DragEvent<HTMLLabelElement>): void {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files?.[0];
    if (file) {
      void processCsvFile(file);
    }
  }

  function handleRowToggle(rowIndex: number, checked: boolean): void {
    setRowSelections((prev) => {
      const current = prev[rowIndex] ?? { selected: false, episodeKey: "" };
      return {
        ...prev,
        [rowIndex]: {
          ...current,
          selected: checked && Boolean(current.episodeKey),
        },
      };
    });
  }

  function handleRowEpisodeChange(rowIndex: number, nextEpisodeKey: string): void {
    setRowSelections((prev) => ({
      ...prev,
      [rowIndex]: {
        episodeKey: nextEpisodeKey,
        selected: Boolean(nextEpisodeKey),
      },
    }));
  }

  const readyRows = (csvPreview?.rows ?? []).filter((row) => {
    const state = rowSelections[row.row_index];
    return Boolean(state?.selected && state.episodeKey);
  });

  async function handleBatchImport(): Promise<void> {
    if (!csvPreview || readyRows.length === 0) {
      return;
    }
    setImportingBatch(true);
    setError(null);
    setSuccess(null);
    try {
      const items: ImportMetricsPayload[] = readyRows.map((row) => {
        const chosenKey = rowSelections[row.row_index].episodeKey;
        const payload: ImportMetricsPayload = {
          episode_key: chosenKey,
          platform: csvPreview.platform,
          external_video_id: row.external_video_id,
          external_url: row.video_link || undefined,
          views: row.views,
          reach: row.reach,
          likes: row.likes,
          comments: row.comments,
          shares: row.shares,
          saves: row.saves,
          avg_watch_seconds: row.avg_watch_seconds,
          top_comments: [],
        };
        if (row.avg_view_pct !== null) {
          payload.avg_view_pct = row.avg_view_pct;
        }
        return payload;
      });

      const saved = await importPlatformMetricsBatch(items);
      await onImported();
      setSuccess(
        `Imported ${saved.imported_count} ${saved.imported_count === 1 ? "video" : "videos"} from "${csvPreview.filename}". External video IDs are now linked — future CSV uploads will match automatically.`
      );
      setCsvPreview(null);
      setRowSelections({});
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to import CSV batch."
      );
    } finally {
      setImportingBatch(false);
    }
  }

  async function handleManualSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!activeKey) {
      setError("Select an episode before importing metrics.");
      return;
    }

    setSavingManual(true);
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
      setSavingManual(false);
    }
  }

  return (
    <section className="card">
      <div className="card-title">
        <span>Import Platform Metrics</span>
        <span className="mono">Feeds Overview, X-Ray &amp; LLM Grounding</span>
      </div>

      <div className={styles.modeBar}>
        <div className="segmented" role="group" aria-label="Import mode">
          <button
            type="button"
            className={mode === "csv" ? "active" : ""}
            onClick={() => setMode("csv")}
          >
            CSV Auto-Import
          </button>
          <button
            type="button"
            className={mode === "manual" ? "active" : ""}
            onClick={() => setMode("manual")}
          >
            Manual Entry
          </button>
        </div>

        <div className={styles.platformSelect}>
          <select
            aria-label="Platform"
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

      {error && <div className="alert-error">{error}</div>}
      {success && <div className={styles.successBanner}>{success}</div>}

      {mode === "csv" ? (
        <div>
          <label
            className={`${styles.dropzone} ${dragging ? styles.dropzoneActive : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
          >
            <Upload size={22} color="#38bdf8" />
            <span className={styles.dropTitle}>
              {previewing
                ? "Parsing CSV and matching episodes..."
                : "Drop your TikTok Studio Content.csv here (or click to browse)"}
            </span>
            <span className={styles.dropSub}>
              Every video row is parsed individually, linked by URL ID or caption/CTA
              similarity, and imported in 1 click. Future uploads match 100% automatically.
            </span>
            <input
              type="file"
              accept=".csv,text/csv"
              hidden
              disabled={previewing || importingBatch}
              onChange={handleCsvInputChange}
            />
          </label>

          {csvPreview?.warning && (
            <div className={styles.warningBanner}>{csvPreview.warning}</div>
          )}

          {csvPreview && csvPreview.rows.length > 0 && (
            <div>
              <div className={styles.previewMeta}>
                <span>
                  <strong>{csvPreview.filename}</strong> · {csvPreview.total_rows} videos ·{" "}
                  {csvPreview.matched_rows} auto-matched · {csvPreview.unmatched_rows}{" "}
                  unmatched
                </span>
                <span>{readyRows.length} selected to import</span>
              </div>

              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Import</th>
                      <th>Video</th>
                      <th>Metrics</th>
                      <th>Matched Episode</th>
                    </tr>
                  </thead>
                  <tbody>
                    {csvPreview.rows.map((row) => {
                      const selection = rowSelections[row.row_index] ?? {
                        selected: false,
                        episodeKey: "",
                      };
                      const pct = Math.round(row.match_confidence * 100);
                      return (
                        <tr key={row.external_video_id}>
                          <td>
                            <input
                              type="checkbox"
                              checked={selection.selected}
                              disabled={!selection.episodeKey}
                              aria-label={`Select video ${row.external_video_id}`}
                              onChange={(e) =>
                                handleRowToggle(row.row_index, e.target.checked)
                              }
                            />
                          </td>
                          <td className={styles.videoCell}>
                            <div className={styles.videoTitle}>
                              {row.video_title || "(untitled video)"}
                            </div>
                            <div className={styles.videoMeta}>
                              {row.post_time && <span>{row.post_time}</span>}
                              <span className="mono">{row.external_video_id}</span>
                              {row.video_link && (
                                <a
                                  href={row.video_link}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className={styles.videoLink}
                                >
                                  {csvPreview.platform.toUpperCase()}
                                  <ExternalLink size={11} />
                                </a>
                              )}
                            </div>
                          </td>
                          <td>
                            <div className={styles.metricPill}>
                              {row.views} views · {row.likes} likes
                            </div>
                            <div className={styles.videoMeta}>
                              {row.comments} cmt · {row.shares} shr
                              {row.saves > 0 ? ` · ${row.saves} sav` : ""}
                              {row.avg_watch_seconds > 0
                                ? ` · ${row.avg_watch_seconds}s avg`
                                : ""}
                            </div>
                          </td>
                          <td className={styles.matchCell}>
                            {row.match_reason === "external_id" ? (
                              <span className={styles.badgeExact}>
                                <Check size={11} /> Exact ID (100%)
                              </span>
                            ) : row.match_reason === "text_match" ? (
                              <span className={styles.badgeAuto}>
                                Auto Match ({pct}%)
                              </span>
                            ) : (
                              <span className={styles.badgeMissing}>
                                Select episode
                              </span>
                            )}
                            <select
                              aria-label={`Episode for video ${row.external_video_id}`}
                              className={styles.control}
                              value={selection.episodeKey}
                              onChange={(e) =>
                                handleRowEpisodeChange(row.row_index, e.target.value)
                              }
                            >
                              <option value="">-- Choose episode --</option>
                              {selectable.map((ep) => (
                                <option key={ep.episode_key} value={ep.episode_key}>
                                  [{ep.locale}] {ep.headline_card ?? "(untitled)"} (
                                  {ep.episode_key.slice(0, 8)})
                                </option>
                              ))}
                            </select>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div className={styles.actions}>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={importingBatch || readyRows.length === 0}
                  onClick={() => void handleBatchImport()}
                >
                  <Upload size={15} />
                  {importingBatch
                    ? "Importing..."
                    : `Import ${readyRows.length} Selected ${
                        readyRows.length === 1 ? "Video" : "Videos"
                      }`}
                </button>
                <span className="mono">
                  Linking saves the TikTok ID &amp; URL in `episode_publication` for instant
                  matching next time.
                </span>
              </div>
            </div>
          )}
        </div>
      ) : (
        <form onSubmit={(e) => void handleManualSubmit(e)}>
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
                      [{ep.locale}] {ep.headline_card ?? "(untitled)"} (
                      {ep.episode_key.slice(0, 8)})
                    </option>
                  ))
                )}
              </select>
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
              disabled={savingManual || selectable.length === 0}
            >
              <Upload size={15} />
              {savingManual ? "Saving..." : "Save Snapshot"}
            </button>
            <span className="mono">
              If Avg Retention % is blank, it is derived from Avg Watch Time ÷ episode
              duration.
            </span>
          </div>
        </form>
      )}
    </section>
  );
}
