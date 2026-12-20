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
};

/**
 * Renderiza o bloco karaokê ativo e o rótulo da persona na zona segura inferior.
 *
 * @param props Turno ativo, idioma, nomes canônicos e timestamp em milissegundos.
 */
export const KaraokeSubtitles: React.FC<KaraokeSubtitlesProps> = ({
  activeTurn,
  locale,
  speakerDisplayNames,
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
  const displayName = (
    speakerDisplayNames?.[activeTurn.speaker] ??
    resolveSpeakerBadge(activeTurn.speaker, locale).name
  ).toUpperCase();

  return (
    <div
      style={{
        position: "absolute",
        bottom: 240,
        left: 56,
        right: 56,
        zIndex: 20,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 14,
      }}
    >
      {/* Crachá limpo apenas com o nome; os apelidos aparecem na zoação do diálogo */}
      <div
        style={{
          fontFamily: FONT_STACKS.primary,
          fontSize: 25,
          fontWeight: 900,
          letterSpacing: 1.8,
          color: STAGE_PALETTE.backdropBase,
          backgroundColor: activeTheme.accent,
          padding: "7px 22px",
          borderRadius: 999,
        }}
      >
        {displayName}
      </div>

      {/* Bloco karaokê com `paintOrder: stroke fill` evitando contorno interno e colisão */}
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          gap: "14px 28px",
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
                display: "inline-block",
                fontFamily: FONT_STACKS.subtitles,
                fontSize: 62,
                fontWeight: 900,
                lineHeight: 1.12,
                textTransform: "uppercase",
                color: isCurrentWord ? activeTheme.accent : STAGE_PALETTE.textPrimary,
                transform: isCurrentWord ? "scale(1.06)" : "scale(1.0)",
                paintOrder: "stroke fill",
                WebkitTextStroke: `10px ${STAGE_PALETTE.subtitleStrokeColor}`,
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
