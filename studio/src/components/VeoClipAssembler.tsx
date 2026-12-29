/**
 * @file Coluna direita do `Veo Studio`: medidor de slots, lote, opções e preview 9:16.
 *
 * Isola o formulário do Montador Cinema 3D, progresso real acumulado (`>= 60s`),
 * envio em lote para slots vazios, controles de pós-produção, retry de jobs
 * `FAILED` e o player vertical final.
 */

import type { ChangeEvent } from "react";
import { Clapperboard, Download, RotateCcw, Trash2, Upload } from "lucide-react";

import type {
  VeoAssembleResponse,
  VeoJobStatus,
  VeoSlotsSummary,
} from "../types";
import styles from "./VeoStudioPanel.module.css";

const BGM_OPTIONS = [
  { value: "studio_groove", label: "Studio Groove (Rhodes suave)" },
  { value: "tense_comedic", label: "Tense Comedic (debate quente)" },
  { value: "upbeat_satire", label: "Upbeat Satire (irônico/leve)" },
];

/** Opções controladas do pipeline de pós-produção Cinema 3D. */
export type VeoAssemblyOptions = {
  bgmMood: string;
  partNumber: string;
  includeBgm: boolean;
  showHeadlineCard: boolean;
  showSubtitles: boolean;
  autoTrimSilence: boolean;
  submitForApproval: boolean;
};

/** Props esperadas pelo componente `VeoClipAssembler`. */
export type VeoClipAssemblerProps = {
  hasEpisode: boolean;
  slotsSummary: VeoSlotsSummary | null;
  expectedShots: number;
  uploadingSlot: number | null;
  batchUploading: boolean;
  options: VeoAssemblyOptions;
  assembling: boolean;
  retrying: boolean;
  activeJobStatus: VeoJobStatus;
  assembleResult: VeoAssembleResponse | null;
  activePreviewUrl: string | null;
  onBatchUpload: (event: ChangeEvent<HTMLInputElement>) => void;
  onDeleteSlot: (shotIndex: number) => void;
  onOptionChange: <K extends keyof VeoAssemblyOptions>(
    key: K,
    value: VeoAssemblyOptions[K]
  ) => void;
  onAssemble: () => void;
  onRetryJob: () => void;
};

/** Formata duração em milissegundos como `XX.Xs`. */
function formatSeconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)}s`;
}

/** Renderiza medidor de slots, lote, flags de pós-produção, fila e preview 9:16. */
export function VeoClipAssembler({
  hasEpisode,
  slotsSummary,
  expectedShots,
  uploadingSlot,
  batchUploading,
  options,
  assembling,
  retrying,
  activeJobStatus,
  assembleResult,
  activePreviewUrl,
  onBatchUpload,
  onDeleteSlot,
  onOptionChange,
  onAssemble,
  onRetryJob,
}: VeoClipAssemblerProps) {
  const isJobRunning =
    activeJobStatus === "QUEUED" || activeJobStatus === "PROCESSING";
  const uploadedCount = slotsSummary?.uploaded_count ?? 0;
  const totalRealMs = slotsSummary?.total_duration_ms ?? 0;
  const progressPct =
    expectedShots > 0 ? Math.min(100, Math.round((uploadedCount / expectedShots) * 100)) : 0;

  return (
    <div>
      <div className={styles.sectionHeader}>
        <h2 className={styles.sectionTitle}>Montador Cinema 3D (slots → final.mp4)</h2>
      </div>

      <div className={styles.meterCard}>
        <div className={styles.meterHeader}>
          <strong>
            {uploadedCount}/{expectedShots || uploadedCount} shots enviados
          </strong>
          <span
            className={
              slotsSummary?.tiktok_monetizable ? styles.badgeOk : styles.badgeWarn
            }
          >
            {formatSeconds(totalRealMs)}{" "}
            {slotsSummary?.tiktok_monetizable ? "· TikTok 60s+ OK" : "/ meta 60s+"}
          </span>
        </div>
        <div className={styles.progressTrack} aria-hidden="true">
          <div className={styles.progressFill} style={{ width: `${progressPct}%` }} />
        </div>
        {slotsSummary && slotsSummary.missing_shot_indices.length > 0 && (
          <div className={styles.missingNote}>
            Faltam shots:{" "}
            {slotsSummary.missing_shot_indices.map((idx) => idx + 1).join(", ")}
          </div>
        )}
        <div className={styles.persistNote}>
          Cada clipe fica salvo no servidor em `veo_slots/`. Você pode fechar a aba,
          trocar só 1 shot com defeito e remontar sem reenviar o resto.
        </div>
      </div>

      <div className={styles.uploadBar}>
        <div>
          <strong>Preencher slots em lote</strong>
          <div className="brand-sub">
            Seleciona vários `.mp4` e preenche os próximos slots vazios na ordem.
          </div>
        </div>
        <label className="btn" style={{ cursor: "pointer" }}>
          <Upload size={15} />
          {batchUploading ? "Enviando lote..." : "Enviar em lote"}
          <input
            type="file"
            accept="video/mp4,video/*"
            multiple
            hidden
            disabled={!hasEpisode || batchUploading || isJobRunning}
            onChange={onBatchUpload}
          />
        </label>
      </div>

      {slotsSummary && slotsSummary.slots.length > 0 && (
        <div className={styles.clipList}>
          {slotsSummary.slots.map((slot) => (
            <div key={slot.shot_index} className={styles.clipRow}>
              <span className={styles.clipName}>
                <strong>Shot {slot.shot_index + 1}.</strong> {slot.original_filename} (
                {slot.duration_ms !== null ? formatSeconds(slot.duration_ms) : "duração n/d"}{" "}
                · {(slot.size_bytes / (1024 * 1024)).toFixed(1)} MB)
              </span>
              <div className={styles.clipActions}>
                <button
                  type="button"
                  className={styles.iconBtn}
                  aria-label={`Remover Shot ${slot.shot_index + 1}`}
                  disabled={uploadingSlot === slot.shot_index || batchUploading || isJobRunning}
                  onClick={() => onDeleteSlot(slot.shot_index)}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className={styles.optionsRow}>
        <div>
          <label className={styles.fieldLabel} htmlFor="veo-bgm-select">
            Trilha BGM (royalty-free)
          </label>
          <select
            id="veo-bgm-select"
            className={styles.control}
            value={options.bgmMood}
            onChange={(event) => onOptionChange("bgmMood", event.target.value)}
          >
            {BGM_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className={styles.fieldLabel} htmlFor="veo-part-select">
            Selo de Parte
          </label>
          <select
            id="veo-part-select"
            className={styles.control}
            value={options.partNumber}
            onChange={(event) => onOptionChange("partNumber", event.target.value)}
          >
            <option value="">Sem selo</option>
            <option value="1">PARTE 1</option>
            <option value="2">PARTE 2</option>
          </select>
        </div>
      </div>

      <div className={styles.toggleGrid}>
        <label className={styles.toggleItem}>
          <input
            type="checkbox"
            checked={options.includeBgm}
            onChange={(event) => onOptionChange("includeBgm", event.target.checked)}
          />
          Incluir BGM + ducking
        </label>
        <label className={styles.toggleItem}>
          <input
            type="checkbox"
            checked={options.showHeadlineCard}
            onChange={(event) =>
              onOptionChange("showHeadlineCard", event.target.checked)
            }
          />
          Exibir card da notícia
        </label>
        <label className={styles.toggleItem}>
          <input
            type="checkbox"
            checked={options.showSubtitles}
            onChange={(event) =>
              onOptionChange("showSubtitles", event.target.checked)
            }
          />
          Legendas karaokê
        </label>
        <label className={styles.toggleItem}>
          <input
            type="checkbox"
            checked={options.autoTrimSilence}
            onChange={(event) =>
              onOptionChange("autoTrimSilence", event.target.checked)
            }
          />
          Cortar silêncio final
        </label>
        <label className={styles.toggleItem}>
          <input
            type="checkbox"
            checked={options.submitForApproval}
            onChange={(event) =>
              onOptionChange("submitForApproval", event.target.checked)
            }
          />
          Enviar para aprovação
        </label>
      </div>

      <button
        type="button"
        className={`btn btn-active ${styles.submitBtn}`}
        disabled={
          !hasEpisode ||
          uploadedCount === 0 ||
          assembling ||
          batchUploading ||
          isJobRunning
        }
        onClick={onAssemble}
      >
        <Clapperboard size={16} />
        {assembling
          ? "Enfileirando montagem..."
          : isJobRunning
            ? activeJobStatus === "PROCESSING"
              ? "Renderizando no worker..."
              : "Na fila do worker..."
            : `Montar Vídeo Cinema 3D (${uploadedCount} slot${uploadedCount === 1 ? "" : "s"})`}
      </button>

      {isJobRunning && (
        <div className={styles.previewWrap}>
          <div className={styles.badgeRow}>
            <span className={styles.badgeWarn}>
              {activeJobStatus === "PROCESSING"
                ? "Processando ffmpeg + Remotion no worker..."
                : "Na fila do worker — renderizando Cinema 3D em background..."}
            </span>
          </div>
        </div>
      )}

      {activeJobStatus === "FAILED" && (
        <div className={styles.previewWrap}>
          <button
            type="button"
            className={`btn ${styles.submitBtn}`}
            disabled={retrying}
            onClick={onRetryJob}
          >
            <RotateCcw size={15} />
            {retrying
              ? "Reenfileirando..."
              : "Tentar novamente (sem reenviar clipes)"}
          </button>
        </div>
      )}

      {assembleResult && (
        <div className={styles.previewWrap}>
          <div className={styles.successBanner}>
            Vídeo montado com sucesso ({assembleResult.clips_count} clipes ·{" "}
            {formatSeconds(assembleResult.duration_ms)} · ASR:{" "}
            {assembleResult.asr_provider}).
          </div>
          <div className={styles.badgeRow}>
            <span
              className={
                assembleResult.tiktok_monetizable
                  ? styles.badgeOk
                  : styles.badgeWarn
              }
            >
              {assembleResult.tiktok_monetizable
                ? "TikTok 60s+ monetizável"
                : "Abaixo de 60s"}
            </span>
          </div>
        </div>
      )}

      {activePreviewUrl && (
        <div className={styles.previewWrap}>
          <video
            key={activePreviewUrl}
            className={styles.previewVideo}
            src={activePreviewUrl}
            controls
            playsInline
          />
          <div className={styles.previewMeta}>
            <span>Preview vertical 9:16 (1080×1920 @ 30fps)</span>
            <a className="btn" href={activePreviewUrl} download>
              <Download size={14} /> Baixar MP4
            </a>
          </div>
        </div>
      )}
    </div>
  );
}
