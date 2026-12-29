/**
 * @file Legendas karaokê palavra-a-palavra sincronizadas via ASR pré-mix.
 *
 * Exibe blocos curtos (`3` palavras por padrão) com selo da persona falando e
 * destaque dinâmico de cor e escala sobre a palavra exata em pronúncia.
 */

import React from "react";
import {
  FONT_STACKS,
  resolveSpeakerBadge,
  SPEAKER_THEME,
  STAGE_PALETTE,
  TIMING_CONSTANTS,
} from "../theme";
import { SpeakerId, TurnProp } from "../types";
import { findActiveWordChunk } from "../utils/timeline";

/** Atraso perceptual aplicado para o destaque vermelho cair exatamente sobre a voz. */
const SUBTITLE_SYNC_DELAY_MS = 110;
/** Cauda curta que mantém a palavra ativa destacada durante a transição vocal. */
const WORD_HOLD_TAIL_MS = 90;

/** Propriedades esperadas pelo componente `KaraokeSubtitles`. */
type KaraokeSubtitlesProps = {
  /** Turno em exibição contendo a lista de palavras alinhadas no relógio global. */
  activeTurn: TurnProp;
  /** Idioma do episódio usado como fallback caso `speakerDisplayNames` falte. */
  locale: string;
  /** Nomes canônicos do elenco vindos de `config/personas/*.yaml`. */
  speakerDisplayNames: Record<SpeakerId, string> | null;
  /** Relógio absoluto atual da composição em milissegundos. */
  currentMs: number;
  /** Ativa o modo flutuante para vídeo 3D tela cheia (sem bancada opaca). */
  floatingCinema?: boolean;
};

/**
 * Renderiza o bloco karaokê ativo e o rótulo da persona na zona segura inferior.
 *
 * @param props Turno ativo, idioma, nomes canônicos, timestamp e modo cinema opcional.
 */
export const KaraokeSubtitles: React.FC<KaraokeSubtitlesProps> = ({
  activeTurn,
  locale,
  speakerDisplayNames,
  currentMs,
  floatingCinema = false,
}) => {
  const syncedMs = Math.max(0, currentMs - SUBTITLE_SYNC_DELAY_MS);
  const activeChunk = findActiveWordChunk(
    activeTurn.words,
    syncedMs,
    TIMING_CONSTANTS.wordsPerSubtitleChunk,
  );
  if (activeChunk.length === 0) {
    return null;
  }

  const activeTheme = SPEAKER_THEME[activeTurn.speaker];
  const displayName = (
    speakerDisplayNames?.[activeTurn.speaker] ??
    resolveSpeakerBadge(activeTurn.speaker, locale).name
  ).toUpperCase();

  const containerStyle: React.CSSProperties = floatingCinema
    ? {
        position: "absolute",
        bottom: 290,
        left: 72,
        right: 72,
        zIndex: 20,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 14,
      }
    : {
        position: "absolute",
        top: 1422,
        left: 84,
        right: 84,
        zIndex: 20,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 14,
      };

  const pillStyle: React.CSSProperties = floatingCinema
    ? {
        fontFamily: FONT_STACKS.primary,
        fontSize: 22,
        fontWeight: 900,
        letterSpacing: 1.8,
        color: activeTheme.accent,
        backgroundColor: "rgba(8, 10, 16, 0.74)",
        border: `2px solid ${activeTheme.accent}`,
        boxShadow: "0 8px 24px rgba(0, 0, 0, 0.45)",
        padding: "6px 20px",
        borderRadius: 999,
      }
    : {
        fontFamily: FONT_STACKS.primary,
        fontSize: 23,
        fontWeight: 900,
        letterSpacing: 1.8,
        color: STAGE_PALETTE.backdropBase,
        backgroundColor: activeTheme.accent,
        padding: "6px 20px",
        borderRadius: 999,
      };

  return (
    <div style={containerStyle}>
      {/* Crachá limpo apenas com o nome; os apelidos aparecem na zoação do diálogo */}
      <div style={pillStyle}>{displayName}</div>

      {/* Bloco karaokê com `paintOrder: stroke fill` evitando contorno interno e colisão */}
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          gap: "8px 22px",
          textAlign: "center",
        }}
      >
        {activeChunk.map((alignedWord, wordIndex) => {
          const isCurrentWord =
            syncedMs >= alignedWord.startMs &&
            syncedMs <= alignedWord.endMs + WORD_HOLD_TAIL_MS;
          return (
            <span
              key={`${alignedWord.word}-${wordIndex}`}
              style={{
                display: "inline-block",
                fontFamily: FONT_STACKS.subtitles,
                fontSize: floatingCinema ? 60 : 56,
                fontWeight: 900,
                lineHeight: 1.1,
                textTransform: "uppercase",
                color: isCurrentWord ? activeTheme.accent : STAGE_PALETTE.textPrimary,
                transform: isCurrentWord
                  ? `scale(${floatingCinema ? 1.08 : 1.06})`
                  : "scale(1.0)",
                paintOrder: "stroke fill",
                WebkitTextStroke: `${floatingCinema ? 11 : 10}px ${STAGE_PALETTE.subtitleStrokeColor}`,
                textShadow: `0 10px 26px ${STAGE_PALETTE.subtitleShadowColor}`,
              }}
            >
              {alignedWord.word}
            </span>
          );
        })}
      </div>
    </div>
  );
};
