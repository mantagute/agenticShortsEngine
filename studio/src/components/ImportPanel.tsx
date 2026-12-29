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

/** Resultado estruturado do parse de CSV do TikTok Studio ou exportações similares. */
type ParsedCsvMetrics = {
  views?: number;
  reach?: number;
  likes?: number;
  comments?: number;
  shares?: number;
  saves?: number;
  avgWatchSeconds?: number;
  avgViewPct?: number;
  /** Quantidade de linhas de dados lidas (exclui cabeçalho). */
  rowCount: number;
  /** Quantidade de colunas de métrica reconhecidas no cabeçalho. */
  matchedColumns: number;
  /** Verdadeiro quando o arquivo parece uma série diária de canal (`Overview.csv`). */
  isDailyOverview: boolean;
};

/** Divide uma linha CSV respeitando aspas RFC-4180 e escapes `""`. */
function splitCsvLine(line: string, delimiter: string): string[] {
  const fields: string[] = [];
  let current = "";
  let inQuotes = false;

  for (let i = 0; i < line.length; i += 1) {
    const char = line[i];
    if (char === '"') {
      if (inQuotes && line[i + 1] === '"') {
        current += '"';
        i += 1;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (char === delimiter && !inQuotes) {
      fields.push(current.trim());
      current = "";
    } else {
      current += char;
    }
  }
  fields.push(current.trim());
  return fields;
}

/** Converte valores numéricos (int, float, `%`, `s`, `mm:ss`, `,` decimal/milhar). */
function parseMetricNumber(raw: string): number | undefined {
  const trimmed = raw.trim();
  if (!trimmed || trimmed === "-" || trimmed === "—") {
    return undefined;
  }

  const timeMatch = trimmed.match(/^(\d+):(\d{1,2})(?::(\d{1,2}))?$/);
  if (timeMatch) {
    if (timeMatch[3] !== undefined) {
      return Number(timeMatch[1]) * 3600 + Number(timeMatch[2]) * 60 + Number(timeMatch[3]);
    }
    return Number(timeMatch[1]) * 60 + Number(timeMatch[2]);
  }

  let normalized = trimmed.replace(/\s+/g, "").replace(/%$/, "").replace(/s$/i, "");
  const hasComma = normalized.includes(",");
  const hasDot = normalized.includes(".");

  if (hasComma && hasDot) {
    if (normalized.lastIndexOf(",") > normalized.lastIndexOf(".")) {
      normalized = normalized.replace(/\./g, "").replace(",", ".");
    } else {
      normalized = normalized.replace(/,/g, "");
    }
  } else if (hasComma) {
    const commaParts = normalized.split(",");
    if (commaParts.length === 2 && commaParts[1].length <= 2) {
      normalized = `${commaParts[0]}.${commaParts[1]}`;
    } else {
      normalized = normalized.replace(/,/g, "");
    }
  }

  const parsed = Number(normalized);
  return Number.isFinite(parsed) ? parsed : undefined;
}

/** Parse de CSV do TikTok Studio (EN/PT-BR) com suporte a BOM, aspas e múltiplas linhas. */
function parseCsvMetrics(rawCsv: string): ParsedCsvMetrics {
  const cleaned = rawCsv.replace(/^\uFEFF/, "");
  const lines = cleaned
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);

  if (lines.length < 2) {
    return { rowCount: 0, matchedColumns: 0, isDailyOverview: false };
  }

  const headerLine = lines[0];
  const commaCount = (headerLine.match(/,/g) ?? []).length;
  const semiCount = (headerLine.match(/;/g) ?? []).length;
  const delimiter = semiCount > commaCount ? ";" : ",";

  const headers = splitCsvLine(headerLine, delimiter).map((h) => h.toLowerCase());
  const dataRows = lines.slice(1).map((line) => splitCsvLine(line, delimiter));

  const findColumnIndex = (candidates: string[], exclude: string[] = []): number => {
    for (const candidate of candidates) {
      const idx = headers.findIndex(
        (h) => h.includes(candidate) && !exclude.some((ex) => h.includes(ex))
      );
      if (idx >= 0) {
        return idx;
      }
    }
    return -1;
  };

  let viewsIdx = findColumnIndex([
    "video view",
    "visualizações de vídeo",
    "visualizacoes de video",
    "total play",
    "reproduções",
    "reproducoes",
  ]);
  if (viewsIdx < 0) {
    viewsIdx = findColumnIndex(["view", "play"], ["profile", "perfil"]);
  }

  const colMap = {
    views: viewsIdx,
    reach: findColumnIndex(["reached audience", "reach", "alcance", "unique viewer"]),
    likes: findColumnIndex(["like", "curtida"]),
    comments: findColumnIndex(["comment", "comentário", "comentario"]),
    shares: findColumnIndex(["share", "compartilhamento"]),
    saves: findColumnIndex(["save", "bookmark", "favorite", "salvo"]),
    avgWatchSeconds: findColumnIndex([
      "average watch",
      "avg watch",
      "watch time",
      "tempo médio",
      "tempo medio",
    ]),
    avgViewPct: findColumnIndex([
      "watched full",
      "completion",
      "retention",
      "vídeo completo",
      "video completo",
    ]),
  };

  const sumColumn = (idx: number): number | undefined => {
    if (idx < 0) return undefined;
    let total = 0;
    let foundAny = false;
    for (const row of dataRows) {
      const val = row[idx] !== undefined ? parseMetricNumber(row[idx]) : undefined;
      if (val !== undefined) {
        total += val;
        foundAny = true;
      }
    }
    return foundAny ? Math.round(total * 100) / 100 : undefined;
  };

  const avgNonZeroColumn = (idx: number): number | undefined => {
    if (idx < 0) return undefined;
    let total = 0;
    let count = 0;
    let foundZero = false;
    for (const row of dataRows) {
      const val = row[idx] !== undefined ? parseMetricNumber(row[idx]) : undefined;
      if (val === undefined) continue;
      if (val > 0) {
        total += val;
        count += 1;
      } else {
        foundZero = true;
      }
    }
    if (count > 0) {
      return Math.round((total / count) * 100) / 100;
    }
    return foundZero ? 0 : undefined;
  };

  const matchedColumns = Object.values(colMap).filter((idx) => idx >= 0).length;
  const isDailyOverview =
    headers.some((h) => h === "date" || h === "data") && dataRows.length > 1;

  return {
    views: sumColumn(colMap.views),
    reach: sumColumn(colMap.reach),
    likes: sumColumn(colMap.likes),
    comments: sumColumn(colMap.comments),
    shares: sumColumn(colMap.shares),
    saves: sumColumn(colMap.saves),
    avgWatchSeconds: avgNonZeroColumn(colMap.avgWatchSeconds),
    avgViewPct: avgNonZeroColumn(colMap.avgViewPct),
    rowCount: dataRows.length,
    matchedColumns,
    isDailyOverview,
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
    event.target.value = "";
    if (!file) {
      return;
    }

    const content = await file.text();
    const parsed = parseCsvMetrics(content);

    if (parsed.rowCount === 0 || parsed.matchedColumns === 0) {
      setSuccess(null);
      setError(
        `Could not recognize any metric columns in "${file.name}". Export a valid TikTok Studio CSV or enter the numbers manually.`
      );
      return;
    }

    if (parsed.views !== undefined) setViews(String(parsed.views));
    if (parsed.reach !== undefined) setReach(String(parsed.reach));
    if (parsed.likes !== undefined) setLikes(String(parsed.likes));
    if (parsed.comments !== undefined) setComments(String(parsed.comments));
    if (parsed.shares !== undefined) setShares(String(parsed.shares));
    if (parsed.saves !== undefined) setSaves(String(parsed.saves));
    if (parsed.avgWatchSeconds !== undefined) setAvgWatchSec(String(parsed.avgWatchSeconds));
    if (parsed.avgViewPct !== undefined) setAvgViewPct(String(parsed.avgViewPct));

    const numericValues = [
      parsed.views,
      parsed.reach,
      parsed.likes,
      parsed.comments,
      parsed.shares,
      parsed.saves,
      parsed.avgWatchSeconds,
      parsed.avgViewPct,
    ].filter((v): v is number => v !== undefined);
    const allZero = numericValues.length > 0 && numericValues.every((v) => v === 0);

    setError(null);
    if (allZero) {
      setSuccess(
        `Parsed ${parsed.rowCount} rows from "${file.name}", but all values in the file are 0. Note: Overview.csv only contains channel-level totals — for per-video watch time/retention, export from TikTok Studio → Content → Video analytics or enter values manually.`
      );
    } else if (parsed.isDailyOverview) {
      setSuccess(
        `Summed ${parsed.rowCount} daily rows from "${file.name}" (views: ${parsed.views ?? 0}, likes: ${parsed.likes ?? 0}). Note: Overview.csv is channel-level — review before saving to a single episode.`
      );
    } else {
      setSuccess(
        `Pre-filled fields from "${file.name}" (${parsed.rowCount} ${parsed.rowCount === 1 ? "row" : "rows"}). Review and click Save Snapshot.`
      );
    }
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
