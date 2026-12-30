/**
 * @file Painel orquestrador `Veo Studio` para fluxo híbrido Veo 3.1 + Cinema 3D.
 *
 * Gerencia filtro de fila Veo manual, troca de trilha, carregamento do episódio,
 * polling de 4s na fila assíncrona, slots persistidos e delega a UI para
 * `VeoPromptList` e `VeoClipAssembler`.
 */

import { useEffect, useMemo, useState } from "react";
import type { ChangeEvent } from "react";
import { ArrowLeftRight, Sparkles } from "lucide-react";

import {
  assembleVeoEpisode,
  deleteVeoSlot,
  generateEpisodeVeoShots,
  getEpisodeDetail,
  getVeoJobStatus,
  getVeoSlots,
  retryVeoJob,
  setEpisodeProductionTrack,
  uploadVeoSlot,
} from "../api/client";
import type {
  EpisodeDetail,
  EpisodeItem,
  ProductionTrack,
  VeoAssembleResponse,
  VeoJobStatusResponse,
  VeoSlotItem,
  VeoSlotsSummary,
} from "../types";
import { VeoClipAssembler } from "./VeoClipAssembler";
import type { VeoAssemblyOptions } from "./VeoClipAssembler";
import { VeoPromptList } from "./VeoPromptList";
import styles from "./VeoStudioPanel.module.css";

/** Props esperadas pelo painel `VeoStudioPanel`. */
export type VeoStudioPanelProps = {
  /** Lista de episódios recentes disponíveis para seleção. */
  episodes: EpisodeItem[];
  /** Episódio pré-selecionado opcional vindo da aba Production Queue. */
  initialEpisodeKey?: string | null;
  /** Callback acionado após montagem ou troca de trilha para atualizar a fila/overview. */
  onAssembled: () => Promise<void>;
};

const DEFAULT_OPTIONS: VeoAssemblyOptions = {
  bgmMood: "studio_groove",
  partNumber: "",
  includeBgm: true,
  showHeadlineCard: true,
  showSubtitles: true,
  autoTrimSilence: true,
  submitForApproval: true,
};

/** Verifica se o episódio pertence à fila operacional Veo manual. */
function isVeoQueueEpisode(ep: EpisodeItem): boolean {
  return ep.status === "SCRIPT_APPROVED" && ep.visual_renderer === "veo_manual";
}

/** Traduz `visual_renderer` para badge legível de trilha. */
function formatTrackLabel(visualRenderer: string | null | undefined): string {
  if (visualRenderer === "veo_manual") {
    return "Trilha: Veo Manual";
  }
  if (visualRenderer === "remotion_2d") {
    return "Trilha: 2D Auto";
  }
  if (visualRenderer === "veo_remotion_cinema_3d") {
    return "Veo Cinema 3D";
  }
  return visualRenderer ? `Renderer: ${visualRenderer}` : "Trilha: padrão";
}

/** Painel operacional do fluxo híbrido Google Flow (Veo 3.1) + Remotion Cinema 3D. */
export function VeoStudioPanel({
  episodes,
  initialEpisodeKey,
  onAssembled,
}: VeoStudioPanelProps) {
  const veoQueueEpisodes = useMemo(
    () => episodes.filter(isVeoQueueEpisode),
    [episodes]
  );

  const [queueFilter, setQueueFilter] = useState<"veo_queue" | "all">(() => {
    if (
      initialEpisodeKey &&
      !episodes.some((ep) => ep.episode_key === initialEpisodeKey && isVeoQueueEpisode(ep))
    ) {
      return "all";
    }
    return episodes.some(isVeoQueueEpisode) ? "veo_queue" : "all";
  });

  const [selectedKey, setSelectedKey] = useState(() => {
    if (initialEpisodeKey && episodes.some((ep) => ep.episode_key === initialEpisodeKey)) {
      return initialEpisodeKey;
    }
    const firstQueue = episodes.find(isVeoQueueEpisode);
    return firstQueue?.episode_key ?? episodes[0]?.episode_key ?? "";
  });

  const effectiveFilter: "veo_queue" | "all" =
    queueFilter === "veo_queue" && veoQueueEpisodes.length > 0 ? "veo_queue" : "all";
  const visibleEpisodes = effectiveFilter === "veo_queue" ? veoQueueEpisodes : episodes;
  const effectiveKey = visibleEpisodes.some((ep) => ep.episode_key === selectedKey)
    ? selectedKey
    : (visibleEpisodes[0]?.episode_key ?? episodes[0]?.episode_key ?? "");

  const [episodeDetail, setEpisodeDetail] = useState<EpisodeDetail | null>(null);
  const [loadedKey, setLoadedKey] = useState<string>("");
  const loadingDetail = Boolean(effectiveKey) && loadedKey !== effectiveKey;
  const [generatingShots, setGeneratingShots] = useState(false);
  const [switchingTrack, setSwitchingTrack] = useState(false);
  const [copiedShot, setCopiedShot] = useState<number | null>(null);

  const [slotsSummary, setSlotsSummary] = useState<VeoSlotsSummary | null>(null);
  const [uploadingSlot, setUploadingSlot] = useState<number | null>(null);
  const [batchUploading, setBatchUploading] = useState(false);
  const [previewSlotIndex, setPreviewSlotIndex] = useState<number | null>(null);
  const [slotTimestamp, setSlotTimestamp] = useState<number>(() => Date.now());
  const [brokenSheets, setBrokenSheets] = useState<Record<string, boolean>>({});

  const [options, setOptions] = useState<VeoAssemblyOptions>(DEFAULT_OPTIONS);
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
    Promise.all([
      getEpisodeDetail(effectiveKey),
      getVeoJobStatus(effectiveKey),
      getVeoSlots(effectiveKey),
    ])
      .then(([detail, currentJob, currentSlots]) => {
        if (!active) {
          return;
        }
        setEpisodeDetail(detail);
        setJobStatus(currentJob);
        setSlotsSummary(currentSlots);
        setSlotTimestamp(Date.now());
        setError(null);
        setAssembleResult(currentJob.status === "DONE" ? currentJob.result : null);
        if (currentJob.status === "DONE" && currentJob.result) {
          setPreviewTimestamp(Date.now());
        } else if (currentJob.status === "FAILED" && currentJob.error) {
          setError(currentJob.error);
        }
        setOptions((prev) => ({
          ...prev,
          bgmMood: detail.bgm_mood ?? detail.script_json?.bgm_mood ?? prev.bgmMood,
          partNumber: detail.script_json?.part_number
            ? String(detail.script_json.part_number)
            : "",
        }));
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Falha ao carregar episódio.");
        }
      })
      .finally(() => {
        if (active) {
          setLoadedKey(effectiveKey);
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
  const activeSlots =
    slotsSummary?.episode_key === effectiveKey ? slotsSummary : null;
  const slotsByIndex = useMemo(() => {
    const map = new Map<number, VeoSlotItem>();
    for (const slot of activeSlots?.slots ?? []) {
      map.set(slot.shot_index, slot);
    }
    return map;
  }, [activeSlots]);

  const shots = activeDetail?.script_json?.veo_shots ?? [];
  const locationPrompt = activeDetail?.script_json?.veo_location_prompt ?? null;
  const totalEstimatedSeconds = shots.reduce(
    (sum, shot) => sum + shot.duration_seconds,
    0
  );
  const expectedShots = activeSlots?.expected_shots || shots.length;
  const locale = activeDetail?.locale ?? "pt-BR";
  const activePreviewUrl = assembleResult
    ? `${assembleResult.preview_url}?t=${previewTimestamp}`
    : activeDetail?.render_path
      ? `/veo/episode/${activeDetail.episode_key}/preview`
      : null;

  function handleOptionChange<K extends keyof VeoAssemblyOptions>(
    key: K,
    value: VeoAssemblyOptions[K]
  ): void {
    setOptions((prev) => ({ ...prev, [key]: value }));
  }

  function handleEpisodeChange(nextKey: string): void {
    setSelectedKey(nextKey);
    setJobStatus(null);
    setSlotsSummary(null);
    setPreviewSlotIndex(null);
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
      const refreshedSlots = await getVeoSlots(effectiveKey);
      setSlotsSummary(refreshedSlots);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Falha ao compilar prompts Veo 3."
      );
    } finally {
      setGeneratingShots(false);
    }
  }

  async function handleSwitchTrack(targetTrack: ProductionTrack): Promise<void> {
    if (!effectiveKey) {
      return;
    }
    setSwitchingTrack(true);
    setError(null);
    try {
      const updated = await setEpisodeProductionTrack(effectiveKey, targetTrack);
      setEpisodeDetail(updated);
      await onAssembled();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Falha ao alternar a trilha do episódio."
      );
    } finally {
      setSwitchingTrack(false);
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

  async function handleSingleSlotUpload(
    shotIndex: number,
    event: ChangeEvent<HTMLInputElement>
  ): Promise<void> {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || !effectiveKey) {
      return;
    }
    setUploadingSlot(shotIndex);
    setError(null);
    try {
      const updated = await uploadVeoSlot(effectiveKey, shotIndex, file);
      setSlotsSummary(updated);
      setSlotTimestamp(Date.now());
    } catch (err) {
      setError(
        err instanceof Error ? err.message : `Falha ao enviar Shot ${shotIndex + 1}.`
      );
    } finally {
      setUploadingSlot(null);
    }
  }

  async function handleBatchSlotUpload(
    event: ChangeEvent<HTMLInputElement>
  ): Promise<void> {
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (files.length === 0 || !effectiveKey) {
      return;
    }
    setBatchUploading(true);
    setError(null);
    try {
      const occupied = new Set((activeSlots?.slots ?? []).map((item) => item.shot_index));
      const targetIndices: number[] = [];
      for (let idx = 0; idx < expectedShots && targetIndices.length < files.length; idx += 1) {
        if (!occupied.has(idx)) {
          targetIndices.push(idx);
        }
      }
      let nextIdx = expectedShots;
      while (targetIndices.length < files.length) {
        if (!occupied.has(nextIdx)) {
          targetIndices.push(nextIdx);
        }
        nextIdx += 1;
      }

      for (let i = 0; i < files.length; i += 1) {
        const slotIndex = targetIndices[i];
        setUploadingSlot(slotIndex);
        const latestSummary = await uploadVeoSlot(effectiveKey, slotIndex, files[i]);
        setSlotsSummary(latestSummary);
        setSlotTimestamp(Date.now());
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Falha no envio em lote dos clipes."
      );
    } finally {
      setUploadingSlot(null);
      setBatchUploading(false);
    }
  }

  async function handleDeleteSlot(shotIndex: number): Promise<void> {
    if (!effectiveKey) {
      return;
    }
    setUploadingSlot(shotIndex);
    setError(null);
    try {
      const updated = await deleteVeoSlot(effectiveKey, shotIndex);
      setSlotsSummary(updated);
      if (previewSlotIndex === shotIndex) {
        setPreviewSlotIndex(null);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : `Falha ao remover Shot ${shotIndex + 1}.`
      );
    } finally {
      setUploadingSlot(null);
    }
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
    if (!effectiveKey || (activeSlots?.uploaded_count ?? 0) === 0) {
      return;
    }
    setAssembling(true);
    setError(null);
    setAssembleResult(null);

    const formData = new FormData();
    formData.append("bgm_mood", options.bgmMood);
    formData.append("include_bgm", String(options.includeBgm));
    formData.append("show_headline_card", String(options.showHeadlineCard));
    formData.append("show_subtitles", String(options.showSubtitles));
    formData.append("auto_trim_silence", String(options.autoTrimSilence));
    formData.append("submit_for_approval", String(options.submitForApproval));
    formData.append(
      "part_number",
      options.partNumber === "1" || options.partNumber === "2"
        ? options.partNumber
        : "0"
    );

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
        err instanceof Error ? err.message : "Falha ao enviar montagem Veo para a fila."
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

  const nextTrack: ProductionTrack =
    activeDetail?.visual_renderer === "veo_manual" ? "remotion_2d" : "veo_manual";

  return (
    <section className="panel">
      <div className={styles.filterBar}>
        <div className="segmented" role="group" aria-label="Filtro da fila Veo">
          <button
            type="button"
            className={effectiveFilter === "veo_queue" ? "active" : ""}
            disabled={veoQueueEpisodes.length === 0}
            onClick={() => setQueueFilter("veo_queue")}
          >
            Fila Veo ({veoQueueEpisodes.length})
          </button>
          <button
            type="button"
            className={effectiveFilter === "all" ? "active" : ""}
            onClick={() => setQueueFilter("all")}
          >
            Todos ({episodes.length})
          </button>
        </div>

        {activeDetail && (
          <div className={styles.trackControls}>
            <span className={styles.badgeTrack}>
              {formatTrackLabel(activeDetail.visual_renderer)}
            </span>
            {activeDetail.status === "SCRIPT_APPROVED" && (
              <button
                type="button"
                className="btn"
                disabled={switchingTrack}
                onClick={() => void handleSwitchTrack(nextTrack)}
              >
                <ArrowLeftRight size={14} />
                {switchingTrack
                  ? "Trocando..."
                  : nextTrack === "remotion_2d"
                    ? "Mudar para 2D Auto"
                    : "Mudar para Veo Manual"}
              </button>
            )}
          </div>
        )}
      </div>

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
            {visibleEpisodes.map((ep) => (
              <option key={ep.episode_key} value={ep.episode_key}>
                [{ep.locale}] {ep.headline_card ?? ep.episode_key} ({ep.status}
                {ep.visual_renderer === "veo_manual" ? " · VEO" : ""})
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
        <VeoPromptList
          locale={locale}
          locationPrompt={locationPrompt}
          shots={shots}
          slotsByIndex={slotsByIndex}
          totalEstimatedSeconds={totalEstimatedSeconds}
          loading={loadingDetail}
          copiedShot={copiedShot}
          uploadingSlot={uploadingSlot}
          batchUploading={batchUploading}
          isJobRunning={isJobRunning}
          previewSlotIndex={previewSlotIndex}
          slotTimestamp={slotTimestamp}
          brokenSheets={brokenSheets}
          onSheetError={(personaId) =>
            setBrokenSheets((prev) => ({ ...prev, [personaId]: true }))
          }
          onCopyPrompt={(idx, text) => void handleCopyPrompt(idx, text)}
          onUploadSlot={(idx, event) => void handleSingleSlotUpload(idx, event)}
          onDeleteSlot={(idx) => void handleDeleteSlot(idx)}
          onToggleSlotPreview={(idx) =>
            setPreviewSlotIndex((curr) => (curr === idx ? null : idx))
          }
        />

        <VeoClipAssembler
          hasEpisode={Boolean(effectiveKey)}
          slotsSummary={activeSlots}
          expectedShots={expectedShots}
          uploadingSlot={uploadingSlot}
          batchUploading={batchUploading}
          options={options}
          assembling={assembling}
          retrying={retrying}
          activeJobStatus={activeJobStatus}
          assembleResult={assembleResult}
          activePreviewUrl={activePreviewUrl}
          onBatchUpload={(event) => void handleBatchSlotUpload(event)}
          onDeleteSlot={(idx) => void handleDeleteSlot(idx)}
          onOptionChange={handleOptionChange}
          onAssemble={() => void handleAssemble()}
          onRetryJob={() => void handleRetryJob()}
        />
      </div>
    </section>
  );
}
