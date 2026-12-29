/**
 * @file Painel `Veo Studio` para geração de prompts 9:16 e montagem Cinema 3D.
 *
 * Permite escolher um episódio, compilar prompts otimizados para Google Flow
 * (Veo 3.1, 2 personagens por cena em ordem de prioridade), enviar os clipes
 * `.mp4` na ordem desejada, configurar BGM/legendas/card e visualizar o preview.
 */

import { useEffect, useState } from "react";
import type { ChangeEvent } from "react";
import {
  ArrowDown,
  ArrowUp,
  Check,
  Clapperboard,
  Copy,
  Download,
  RotateCcw,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";

import {
  assembleVeoEpisode,
  generateEpisodeVeoShots,
  getEpisodeDetail,
  getVeoJobStatus,
  retryVeoJob,
} from "../api/client";
import type {
  EpisodeDetail,
  EpisodeItem,
  VeoAssembleResponse,
  VeoJobStatusResponse,
} from "../types";
import styles from "./VeoStudioPanel.module.css";

/** Props esperadas pelo painel `VeoStudioPanel`. */
export type VeoStudioPanelProps = {
  /** Lista de episódios recentes disponíveis para seleção. */
  episodes: EpisodeItem[];
  /** Callback acionado após montagem concluída para atualizar a fila/overview. */
  onAssembled: () => Promise<void>;
};

const BGM_OPTIONS = [
  { value: "studio_groove", label: "Studio Groove (Rhodes suave)" },
  { value: "tense_comedic", label: "Tense Comedic (debate quente)" },
  { value: "upbeat_satire", label: "Upbeat Satire (irônico/leve)" },
];

/** Exibe nome legível da persona respeitando o idioma do episódio. */
function formatSpeakerName(speaker: string, locale: string): string {
  const isPt = locale.toLowerCase().startsWith("pt");
  if (speaker === "intelectual") {
    return isPt ? "Enzo" : "Brad";
  }
  if (speaker === "ira") {
    return isPt ? "Sol" : "River";
  }
  if (speaker === "caotico") {
    return isPt ? "Carlão" : "Steve";
  }
  return speaker;
}

/** Formata duração em milissegundos como `XX.Xs`. */
function formatSeconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)}s`;
}

/** Painel operacional do fluxo híbrido Google Flow (Veo 3.1) + Remotion Cinema 3D. */
export function VeoStudioPanel({ episodes, onAssembled }: VeoStudioPanelProps) {
  const [selectedKey, setSelectedKey] = useState(
    () => episodes[0]?.episode_key ?? ""
  );
  const effectiveKey = selectedKey || episodes[0]?.episode_key || "";
  const [episodeDetail, setEpisodeDetail] = useState<EpisodeDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [generatingShots, setGeneratingShots] = useState(false);
  const [copiedShot, setCopiedShot] = useState<number | null>(null);

  const [clips, setClips] = useState<File[]>([]);
  const [bgmMood, setBgmMood] = useState("studio_groove");
  const [partNumber, setPartNumber] = useState("");
  const [includeBgm, setIncludeBgm] = useState(true);
  const [showHeadlineCard, setShowHeadlineCard] = useState(true);
  const [showSubtitles, setShowSubtitles] = useState(true);
  const [autoTrimSilence, setAutoTrimSilence] = useState(true);
  const [submitForApproval, setSubmitForApproval] = useState(true);

  const [assembling, setAssembling] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [jobStatus, setJobStatus] = useState<VeoJobStatusResponse | null>(null);
  const [assembleResult, setAssembleResult] = useState<VeoAssembleResponse | null>(null);
  const [previewTimestamp, setPreviewTimestamp] = useState<number>(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!effectiveKey) {
      return;
    }
    let active = true;
    Promise.all([getEpisodeDetail(effectiveKey), getVeoJobStatus(effectiveKey)])
      .then(([detail, currentJob]) => {
        if (!active) {
          return;
        }
        setEpisodeDetail(detail);
        setJobStatus(currentJob);
        setError(null);
        setAssembleResult(currentJob.status === "DONE" ? currentJob.result : null);
        if (currentJob.status === "DONE" && currentJob.result) {
          setPreviewTimestamp(Date.now());
        } else if (currentJob.status === "FAILED" && currentJob.error) {
          setError(currentJob.error);
        }
        if (detail.bgm_mood) {
          setBgmMood(detail.bgm_mood);
        } else if (detail.script_json?.bgm_mood) {
          setBgmMood(detail.script_json.bgm_mood);
        }
        if (detail.script_json?.part_number) {
          setPartNumber(String(detail.script_json.part_number));
        } else {
          setPartNumber("");
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Falha ao carregar episódio.");
        }
      })
      .finally(() => {
        if (active) {
          setLoadingDetail(false);
        }
      });
    return () => {
      active = false;
    };
  }, [effectiveKey]);

  const activeJobStatus =
    jobStatus?.episode_key === effectiveKey ? jobStatus.status : "IDLE";
  const isJobRunning =
    activeJobStatus === "QUEUED" || activeJobStatus === "PROCESSING";

  useEffect(() => {
    if (!effectiveKey || !isJobRunning) {
      return;
    }
    let active = true;
    const intervalId = window.setInterval(() => {
      getVeoJobStatus(effectiveKey)
        .then((nextJob) => {
          if (!active) {
            return;
          }
          setJobStatus(nextJob);
          if (nextJob.status === "DONE" && nextJob.result) {
            setAssembleResult(nextJob.result);
            setEpisodeDetail(nextJob.result.episode);
            setPreviewTimestamp(Date.now());
            void onAssembled();
          } else if (nextJob.status === "FAILED") {
            setError(nextJob.error ?? "Falha no processamento do vídeo no worker.");
          }
        })
        .catch((err) => {
          if (active) {
            setError(
              err instanceof Error ? err.message : "Falha ao consultar status do job."
            );
          }
        });
    }, 4000);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, [effectiveKey, isJobRunning, onAssembled]);

  const activeDetail =
    episodeDetail?.episode_key === effectiveKey ? episodeDetail : null;
  const shots = activeDetail?.script_json?.veo_shots ?? [];
  const locationPrompt = activeDetail?.script_json?.veo_location_prompt ?? null;
  const totalEstimatedSeconds = shots.reduce(
    (sum, shot) => sum + shot.duration_seconds,
    0
  );
  const locale = activeDetail?.locale ?? "pt-BR";
  const activePreviewUrl = assembleResult
    ? `${assembleResult.preview_url}?t=${previewTimestamp}`
    : activeDetail?.render_path
      ? `/veo/episode/${activeDetail.episode_key}/preview`
      : null;

  function handleEpisodeChange(nextKey: string): void {
    setSelectedKey(nextKey);
    setLoadingDetail(Boolean(nextKey));
    setJobStatus(null);
    setError(null);
    setAssembleResult(null);
  }

  async function handleGenerateShots(): Promise<void> {
    if (!effectiveKey) {
      return;
    }
    setGeneratingShots(true);
    setError(null);
    try {
      const updated = await generateEpisodeVeoShots(effectiveKey);
      setEpisodeDetail(updated);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Falha ao compilar prompts Veo 3."
      );
    } finally {
      setGeneratingShots(false);
    }
  }

  async function handleCopyPrompt(shotIndex: number, text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedShot(shotIndex);
      window.setTimeout(() => {
        setCopiedShot((current) => (current === shotIndex ? null : current));
      }, 2000);
    } catch {
      setError("Não foi possível copiar para a área de transferência.");
    }
  }

  function handleClipUpload(event: ChangeEvent<HTMLInputElement>): void {
    const selected = Array.from(event.target.files ?? []);
    if (selected.length > 0) {
      setClips((prev) => [...prev, ...selected]);
    }
    event.target.value = "";
  }

  function moveClip(index: number, delta: -1 | 1): void {
    setClips((prev) => {
      const target = index + delta;
      if (target < 0 || target >= prev.length) {
        return prev;
      }
      const next = [...prev];
      const temp = next[index];
      next[index] = next[target];
      next[target] = temp;
      return next;
    });
  }

  function removeClip(index: number): void {
    setClips((prev) => prev.filter((_, idx) => idx !== index));
  }

  async function handleRetryJob(): Promise<void> {
    if (!effectiveKey) {
      return;
    }
    setRetrying(true);
    setError(null);
    try {
      const next = await retryVeoJob(effectiveKey);
      setJobStatus(next);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Falha ao reenfileirar o job Veo."
      );
    } finally {
      setRetrying(false);
    }
  }

  async function handleAssemble(): Promise<void> {
    if (!effectiveKey || clips.length === 0) {
      return;
    }
    setAssembling(true);
    setError(null);
    setAssembleResult(null);

    const formData = new FormData();
    for (const file of clips) {
      formData.append("clips", file);
    }
    formData.append("bgm_mood", bgmMood);
    formData.append("include_bgm", String(includeBgm));
    formData.append("show_headline_card", String(showHeadlineCard));
    formData.append("show_subtitles", String(showSubtitles));
    formData.append("auto_trim_silence", String(autoTrimSilence));
    formData.append("submit_for_approval", String(submitForApproval));
    if (partNumber === "1" || partNumber === "2") {
      formData.append("part_number", partNumber);
    }

    try {
      const response = await assembleVeoEpisode(effectiveKey, formData);
      setJobStatus(response);
      if (response.status === "DONE" && response.result) {
        setAssembleResult(response.result);
        setEpisodeDetail(response.result.episode);
        setPreviewTimestamp(Date.now());
        await onAssembled();
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Falha ao enviar clipes Veo para a fila."
      );
    } finally {
      setAssembling(false);
    }
  }

  if (episodes.length === 0) {
    return (
      <section className="panel empty-state">
        Nenhum episódio disponível ainda. Gere um roteiro primeiro para usar o Veo Studio.
      </section>
    );
  }

  return (
    <section className="panel">
      <div className={styles.toolbar}>
        <div className={styles.selectorWrap}>
          <label className={styles.fieldLabel} htmlFor="veo-episode-select">
            Episódio
          </label>
          <select
            id="veo-episode-select"
            className={styles.control}
            value={effectiveKey}
            onChange={(event) => handleEpisodeChange(event.target.value)}
          >
            {episodes.map((ep) => (
              <option key={ep.episode_key} value={ep.episode_key}>
                [{ep.locale}] {ep.headline_card ?? ep.episode_key} ({ep.status})
              </option>
            ))}
          </select>
        </div>

        <button
          type="button"
          className="btn"
          disabled={!effectiveKey || generatingShots || loadingDetail}
          onClick={() => void handleGenerateShots()}
        >
          <Sparkles size={15} />
          {generatingShots ? "Compilando..." : "Gerar Prompts Veo 3"}
        </button>
      </div>

      {error && <div className="alert-error">{error}</div>}

      <div className={styles.workspaceGrid}>
        <div>
          <div className={styles.sectionHeader}>
            <h2 className={styles.sectionTitle}>Prompts Veo 3.1 (2 pessoas em ordem)</h2>
            <div className={styles.badgeRow}>
              {shots.length > 0 && (
                <span
                  className={
                    totalEstimatedSeconds >= 60 ? styles.badgeOk : styles.badgeWarn
                  }
                >
                  {shots.length} shots · ~{totalEstimatedSeconds}s{" "}
                  {totalEstimatedSeconds >= 60 ? "TikTok 60s+ OK" : "(< 60s)"}
                </span>
              )}
            </div>
          </div>

          {loadingDetail ? (
            <div className="empty-state">Carregando tomadas do episódio...</div>
          ) : shots.length === 0 ? (
            <div className="empty-state">
              Nenhum prompt Veo compilado ainda. Clique em{" "}
              <strong>Gerar Prompts Veo 3</strong>.
            </div>
          ) : (
            <div className={styles.shotList}>
              {locationPrompt && (
                <article className={styles.shotCard}>
                  <div className={styles.shotHeader}>
                    <div className={styles.shotMeta}>
                      <span className={styles.shotIndex}>Passo 0</span>
                      <span>Location Plate vazio (Ingrediente 3)</span>
                    </div>
                    <button
                      type="button"
                      className="btn"
                      onClick={() => void handleCopyPrompt(-1, locationPrompt)}
                    >
                      {copiedShot === -1 ? (
                        <>
                          <Check size={14} /> Copiado!
                        </>
                      ) : (
                        <>
                          <Copy size={14} /> Copiar
                        </>
                      )}
                    </button>
                  </div>
                  <pre className={styles.promptBox}>{locationPrompt}</pre>
                </article>
              )}
              {shots.map((shot) => (
                <article key={shot.shot_index} className={styles.shotCard}>
                  <div className={styles.shotHeader}>
                    <div className={styles.shotMeta}>
                      <span className={styles.shotIndex}>
                        Shot {shot.shot_index + 1}
                      </span>
                      <span>{formatSpeakerName(shot.speaker, locale)}</span>
                      <span>· {shot.duration_seconds}s</span>
                      <span>· {shot.transition_type}</span>
                    </div>
                    <button
                      type="button"
                      className="btn"
                      onClick={() =>
                        void handleCopyPrompt(shot.shot_index, shot.veo_prompt)
                      }
                    >
                      {copiedShot === shot.shot_index ? (
                        <>
                          <Check size={14} /> Copiado!
                        </>
                      ) : (
                        <>
                          <Copy size={14} /> Copiar
                        </>
                      )}
                    </button>
                  </div>

                  <div className={styles.ingredientList}>
                    {shot.reference_ingredients.map((ing, idx) => (
                      <span key={`${shot.shot_index}-${ing}`} className={styles.ingredientPill}>
                        {idx + 1}: {formatSpeakerName(ing, locale)}{" "}
                        {idx === 0 ? "(Falante)" : "(Ouvinte)"}
                      </span>
                    ))}
                  </div>

                  <p className={styles.dialogueQuote}>“{shot.spoken_dialogue}”</p>
                  <pre className={styles.promptBox}>{shot.veo_prompt}</pre>
                </article>
              ))}
            </div>
          )}
        </div>

        <div>
          <div className={styles.sectionHeader}>
            <h2 className={styles.sectionTitle}>Montador Cinema 3D (.mp4 → final.mp4)</h2>
          </div>

          <div className={styles.uploadBar}>
            <div>
              <strong>Clipes do Google Flow</strong>
              <div className="brand-sub">
                Envie os `.mp4` na ordem das tomadas (você pode reordenar abaixo).
              </div>
            </div>
            <label className="btn" style={{ cursor: "pointer" }}>
              <Upload size={15} /> Adicionar clipes
              <input
                type="file"
                accept="video/mp4,video/*"
                multiple
                hidden
                onChange={handleClipUpload}
              />
            </label>
          </div>

          {clips.length > 0 && (
            <div className={styles.clipList}>
              {clips.map((file, idx) => (
                <div key={`${file.name}-${idx}`} className={styles.clipRow}>
                  <span className={styles.clipName}>
                    <strong>{idx + 1}.</strong> {file.name} (
                    {(file.size / (1024 * 1024)).toFixed(1)} MB)
                  </span>
                  <div className={styles.clipActions}>
                    <button
                      type="button"
                      className={styles.iconBtn}
                      aria-label="Mover para cima"
                      disabled={idx === 0}
                      onClick={() => moveClip(idx, -1)}
                    >
                      <ArrowUp size={14} />
                    </button>
                    <button
                      type="button"
                      className={styles.iconBtn}
                      aria-label="Mover para baixo"
                      disabled={idx === clips.length - 1}
                      onClick={() => moveClip(idx, 1)}
                    >
                      <ArrowDown size={14} />
                    </button>
                    <button
                      type="button"
                      className={styles.iconBtn}
                      aria-label="Remover clipe"
                      onClick={() => removeClip(idx)}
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
                value={bgmMood}
                onChange={(event) => setBgmMood(event.target.value)}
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
                value={partNumber}
                onChange={(event) => setPartNumber(event.target.value)}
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
                checked={includeBgm}
                onChange={(event) => setIncludeBgm(event.target.checked)}
              />
              Incluir BGM + ducking
            </label>
            <label className={styles.toggleItem}>
              <input
                type="checkbox"
                checked={showHeadlineCard}
                onChange={(event) => setShowHeadlineCard(event.target.checked)}
              />
              Exibir card da notícia
            </label>
            <label className={styles.toggleItem}>
              <input
                type="checkbox"
                checked={showSubtitles}
                onChange={(event) => setShowSubtitles(event.target.checked)}
              />
              Legendas karaokê
            </label>
            <label className={styles.toggleItem}>
              <input
                type="checkbox"
                checked={autoTrimSilence}
                onChange={(event) => setAutoTrimSilence(event.target.checked)}
              />
              Cortar silêncio final
            </label>
            <label className={styles.toggleItem}>
              <input
                type="checkbox"
                checked={submitForApproval}
                onChange={(event) => setSubmitForApproval(event.target.checked)}
              />
              Enviar para aprovação
            </label>
          </div>

          <button
            type="button"
            className={`btn btn-active ${styles.submitBtn}`}
            disabled={!effectiveKey || clips.length === 0 || assembling || isJobRunning}
            onClick={() => void handleAssemble()}
          >
            <Clapperboard size={16} />
            {assembling
              ? "Enviando clipes..."
              : isJobRunning
                ? activeJobStatus === "PROCESSING"
                  ? "Renderizando no worker..."
                  : "Na fila do worker..."
                : `Montar Vídeo Cinema 3D (${clips.length} clipe${clips.length === 1 ? "" : "s"})`}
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
                onClick={() => void handleRetryJob()}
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
      </div>
    </section>
  );
}