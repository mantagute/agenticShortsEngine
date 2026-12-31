/**
 * @file Coluna esquerda do `Veo Studio`: fichas de referência, Passo 0 e `Shot 1..N` com slots.
 *
 * Isola a exibição dos prompts compilados pelo `veo_prompt_compiler.py`,
 * atalhos para download das `character_sheets` e upload/preview/substituição
 * individual de cada clipe `.mp4` persistido em `veo_slots/`.
 */

import type { ChangeEvent } from "react";
import { Check, Copy, Download, Eye, EyeOff, Trash2, Upload } from "lucide-react";

import type { VeoShotItem, VeoSlotItem } from "../types";
import styles from "./VeoStudioPanel.module.css";

const CAST_IDS = ["intelectual", "ira", "caotico"] as const;

/** Props esperadas pelo componente `VeoPromptList`. */
export type VeoPromptListProps = {
  /** Idioma do episódio (`pt-BR` ou `en-US`) para nomes canônicos do elenco. */
  locale: string;
  /** Prompt do cenário vazio `9:16` (Ingrediente 3 opcional no Google Flow). */
  locationPrompt: string | null;
  /** Lista ordenada de tomadas Veo 3.1 compiladas para o episódio. */
  shots: VeoShotItem[];
  /** Mapa de slots persistidos indexado por `shot_index`. */
  slotsByIndex: Map<number, VeoSlotItem>;
  /** Soma estimada da duração dos clipes em segundos. */
  totalEstimatedSeconds: number;
  /** Indica se os detalhes do episódio estão carregando. */
  loading: boolean;
  /** Índice do card recém-copiado (`-1` para o Passo 0), ou `null`. */
  copiedShot: number | null;
  /** Índice do slot atualmente em upload/remoção, ou `null`. */
  uploadingSlot: number | null;
  /** Indica se há upload em lote em andamento. */
  batchUploading: boolean;
  /** Trava edição dos slots enquanto o worker renderiza o job atual. */
  isJobRunning: boolean;
  /** Índice do slot com preview inline aberto, ou `null`. */
  previewSlotIndex: number | null;
  /** Cache-buster usado nos previews inline de slot. */
  slotTimestamp: number;
  /** Mapa de fichas cuja miniatura falhou ao carregar. */
  brokenSheets: Record<string, boolean>;
  /** Registra falha de carregamento de miniatura de ficha. */
  onSheetError: (personaId: string) => void;
  /** Callback acionado ao clicar em Copiar em qualquer card. */
  onCopyPrompt: (shotIndex: number, text: string) => void;
  /** Callback acionado ao subir ou substituir o clipe de 1 slot específico. */
  onUploadSlot: (shotIndex: number, event: ChangeEvent<HTMLInputElement>) => void;
  /** Callback acionado ao remover o clipe persistido de 1 slot. */
  onDeleteSlot: (shotIndex: number) => void;
  /** Callback acionado ao alternar o preview inline de 1 slot. */
  onToggleSlotPreview: (shotIndex: number) => void;
};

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

/** Renderiza fichas do elenco, Passo 0 (`Location Plate`) e `Shot 1..N` com slots. */
export function VeoPromptList({
  locale,
  locationPrompt,
  shots,
  slotsByIndex,
  totalEstimatedSeconds,
  loading,
  copiedShot,
  uploadingSlot,
  batchUploading,
  isJobRunning,
  previewSlotIndex,
  slotTimestamp,
  brokenSheets,
  onSheetError,
  onCopyPrompt,
  onUploadSlot,
  onDeleteSlot,
  onToggleSlotPreview,
}: VeoPromptListProps) {
  return (
    <div>
      <div className={styles.sectionHeader}>
        <h2 className={styles.sectionTitle}>Prompts Veo 3.1 + Slots Persistidos</h2>
        <div className={styles.badgeRow}>
          {shots.length > 0 && (
            <span
              className={
                totalEstimatedSeconds >= 60 ? styles.badgeOk : styles.badgeWarn
              }
            >
              {shots.length} shots · ~{totalEstimatedSeconds}s{" "}
              {totalEstimatedSeconds >= 60 ? "estimado 60s+" : "(< 60s)"}
            </span>
          )}
        </div>
      </div>

      <div className={styles.sheetsBar} aria-label="Fichas de referência do elenco">
        {CAST_IDS.map((personaId) => {
          const displayName = formatSpeakerName(personaId, locale);
          const sheetUrl = `/veo/character-sheets/${personaId}`;
          return (
            <div key={personaId} className={styles.sheetCard}>
              <div className={styles.sheetIdentity}>
                {!brokenSheets[personaId] && (
                  <img
                    src={sheetUrl}
                    alt={`Ficha ${displayName}`}
                    className={styles.sheetThumb}
                    onError={() => onSheetError(personaId)}
                  />
                )}
                <div>
                  <div className={styles.sheetName}>{displayName}</div>
                  <div className="brand-sub">{personaId}</div>
                </div>
              </div>
              <a
                className={styles.slotBtn}
                href={sheetUrl}
                download={`${personaId}.jpeg`}
                title={`Baixar ficha de ${displayName}`}
              >
                <Download size={13} /> Ficha
              </a>
            </div>
          );
        })}
      </div>

      {loading ? (
        <div className="empty-state">Carregando tomadas e slots do episódio...</div>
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
                  onClick={() => onCopyPrompt(-1, locationPrompt)}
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
          {shots.map((shot) => {
            const slot = slotsByIndex.get(shot.shot_index) ?? null;
            const isUploadingThis = uploadingSlot === shot.shot_index;
            const isPreviewOpen = previewSlotIndex === shot.shot_index;
            return (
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
                    onClick={() => onCopyPrompt(shot.shot_index, shot.veo_prompt)}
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
                    <span
                      key={`${shot.shot_index}-${ing}`}
                      className={styles.ingredientPill}
                    >
                      <a
                        className={styles.ingredientLink}
                        href={`/veo/character-sheets/${ing}`}
                        download={`${ing}.jpeg`}
                        title="Baixar ficha de referência"
                      >
                        {idx + 1}: {formatSpeakerName(ing, locale)}{" "}
                        {idx === 0 ? "(Falante)" : "(Ouvinte)"}
                        <Download size={11} />
                      </a>
                    </span>
                  ))}
                  {shot.reference_ingredients.length === 2 && (
                    <span className={styles.ingredientPill}>
                      3: Cenário (Passo 0)
                    </span>
                  )}
                </div>

                <p className={styles.dialogueQuote}>“{shot.spoken_dialogue}”</p>
                <pre className={styles.promptBox}>{shot.veo_prompt}</pre>

                <div className={styles.slotFooter}>
                  <div className={styles.slotInfo}>
                    {slot ? (
                      <>
                        <span className={styles.badgeOk}>
                          <Check size={12} />{" "}
                          {slot.duration_ms !== null
                            ? formatSeconds(slot.duration_ms)
                            : "salvo"}
                        </span>
                        <span
                          className={styles.slotFileName}
                          title={slot.original_filename}
                        >
                          {slot.original_filename}
                        </span>
                      </>
                    ) : (
                      <span className={styles.badgeEmpty}>Sem clipe</span>
                    )}
                  </div>

                  <div className={styles.slotActions}>
                    {slot && (
                      <button
                        type="button"
                        className={styles.slotBtn}
                        onClick={() => onToggleSlotPreview(shot.shot_index)}
                      >
                        {isPreviewOpen ? <EyeOff size={13} /> : <Eye size={13} />}
                        {isPreviewOpen ? "Ocultar" : "Preview"}
                      </button>
                    )}
                    <label className={styles.slotBtn}>
                      <Upload size={13} />
                      {isUploadingThis
                        ? "Enviando..."
                        : slot
                          ? "Substituir"
                          : `Subir Shot ${shot.shot_index + 1}`}
                      <input
                        type="file"
                        accept="video/mp4,video/*"
                        hidden
                        disabled={isUploadingThis || batchUploading || isJobRunning}
                        onChange={(event) => onUploadSlot(shot.shot_index, event)}
                      />
                    </label>
                    {slot && (
                      <button
                        type="button"
                        className={styles.iconBtn}
                        aria-label={`Remover Shot ${shot.shot_index + 1}`}
                        disabled={isUploadingThis || batchUploading || isJobRunning}
                        onClick={() => onDeleteSlot(shot.shot_index)}
                      >
                        <Trash2 size={13} />
                      </button>
                    )}
                  </div>
                </div>

                {slot && isPreviewOpen && (
                  <video
                    key={`${slot.preview_url}-${slotTimestamp}`}
                    className={styles.slotPreview}
                    src={`${slot.preview_url}?t=${slotTimestamp}`}
                    controls
                    playsInline
                  />
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
