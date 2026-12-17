/**
 * @file Tokens centralizados de design, tipografia, dimensões e temporização.
 *
 * Isola decisões estéticas da lógica dos componentes React, garantindo um ponto
 * único de manutenção quando o visual do canal evoluir.
 */

import { SpeakerId, SpeakerVisualTheme } from "./types";

/** Ordem canônica do elenco usada como fallback ao escolher ouvinte em planos divididos. */
export const ALL_SPEAKERS: readonly SpeakerId[] = ["intelectual", "ira", "caotico"];

/** Dimensões, taxa de quadros e piso de segurança da composição vertical 9:16. */
export const COMPOSITION_DEFAULTS = {
  width: 1080,
  height: 1920,
  fps: 30,
  minDurationInFrames: 30,
} as const;

/** Paleta base do estúdio, cartão de manchete e contornos de legenda. */
export const STAGE_PALETTE = {
  backdropBase: "#0B0D14",
  stageMidGradient: "#121624",
  stageOuterGradient: "#07090F",
  vignetteShadow: "rgba(0, 0, 0, 0.72)",
  headlineSurface: "rgba(15, 19, 30, 0.90)",
  headlineBorderAccent: "#F5C542",
  headlineShadow: "rgba(0, 0, 0, 0.65)",
  textPrimary: "#FFFFFF",
  subtitleStrokeColor: "#080A10",
  subtitleShadowColor: "rgba(0, 0, 0, 0.90)",
} as const;

/** Pilhas tipográficas do sistema para máxima legibilidade sem dependência externa. */
export const FONT_STACKS = {
  primary: "system-ui, -apple-system, BlinkMacSystemFont, sans-serif",
  subtitles: "system-ui, -apple-system, Impact, sans-serif",
} as const;

/** Constantes de temporização visual sincronizadas com o fluxo de retenção em Shorts. */
export const TIMING_CONSTANTS = {
  /** Duração total de exibição do cartão de manchete no início do vídeo (`0–3,2s`). */
  headlineDurationSeconds: 3.2,
  /** Instante em que o fade-out suave do cartão de manchete inicia (`2,6s`). */
  headlineFadeStartSeconds: 2.6,
  /** Duração do micro tremor de câmera em turnos com SFX de impacto (`240ms`). */
  impactShakeDurationMs: 240,
  /** Quantidade máxima de palavras exibidas simultaneamente por bloco karaokê. */
  wordsPerSubtitleChunk: 3,
} as const;

/** Identidade visual por persona (cor de destaque, halo e crachá da legenda). */
export const SPEAKER_THEME: Record<SpeakerId, SpeakerVisualTheme> = {
  intelectual: {
    accent: "#F5C542",
    glow: "rgba(245, 197, 66, 0.30)",
    label: "INTELECTUAL",
  },
  ira: {
    accent: "#FF4D4F",
    glow: "rgba(255, 77, 79, 0.34)",
    label: "IRA",
  },
  caotico: {
    accent: "#55EFC4",
    glow: "rgba(85, 239, 196, 0.30)",
    label: "CAÓTICO",
  },
};
