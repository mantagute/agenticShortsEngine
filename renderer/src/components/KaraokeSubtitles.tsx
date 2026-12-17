/**
 * @file Legendas karaokê palavra-a-palavra sincronizadas via ASR pré-mix.
 *
 * Exibe blocos curtos (`3` palavras por padrão) com selo da persona falando e
 * destaque dinâmico de cor e escala sobre a palavra exata em pronúncia.
 */

import React from "react";
import { FONT_STACKS, SPEAKER_THEME, STAGE_PALETTE, TIMING_CONSTANTS } from "../theme";
import { TurnProp } from "../types";
import { findActiveWordChunk } from "../utils/timeline";

/** Propriedades esperadas pelo componente `KaraokeSubtitles`. */
type KaraokeSubtitlesProps = {
  /** Turno em exibição contendo a lista de palavras alinhadas no relógio global. */
  activeTurn: TurnProp;
  /** Relógio absoluto atual da composição em milissegundos. */
  currentMs: number;
};

/**
 * Renderiza o bloco karaokê ativo e o rótulo da persona na zona segura inferior.
 *
 * @param props Turno ativo e timestamp atual em milissegundos.
 */
export const KaraokeSubtitles: React.FC<KaraokeSubtitlesProps> = ({
  activeTurn,
  currentMs,
}) => {
  const activeChunk = findActiveWordChunk(
    activeTurn.words,
    currentMs,
    TIMING_CONSTANTS.wordsPerSubtitleChunk,
  );
  if (activeChunk.length === 0) {
    return null;
  }

  const activeTheme = SPEAKER_THEME[activeTurn.speaker];

  return (
    <div
      style={{
        position: "absolute",
        bottom: 290,
        left: 56,
        right: 56,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 14,
      }}
    >
      {/* Rótulo identificador da persona falando */}
      <div
        style={{
          fontFamily: FONT_STACKS.primary,
          fontSize: 26,
          fontWeight: 900,
          letterSpacing: 2,
          color: STAGE_PALETTE.backdropBase,
          backgroundColor: activeTheme.accent,
          padding: "6px 20px",
          borderRadius: 999,
        }}
      >
        {activeTheme.label}
      </div>

      {/* Bloco karaokê com destaque de cor e escala na palavra em pronúncia */}
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          gap: "12px 18px",
          textAlign: "center",
        }}
      >
        {activeChunk.map((alignedWord, wordIndex) => {
          const isCurrentWord =
            currentMs >= alignedWord.startMs && currentMs <= alignedWord.endMs;
          return (
            <span
              key={`${alignedWord.word}-${wordIndex}`}
              style={{
                fontFamily: FONT_STACKS.subtitles,
                fontSize: 70,
                fontWeight: 900,
                lineHeight: 1.08,
                textTransform: "uppercase",
                color: isCurrentWord ? activeTheme.accent : STAGE_PALETTE.textPrimary,
                transform: isCurrentWord ? "scale(1.10)" : "scale(1.0)",
                WebkitTextStroke: `4px ${STAGE_PALETTE.subtitleStrokeColor}`,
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
