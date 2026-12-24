/**
 * @file Tokens centralizados de design, tipografia, dimensões e temporização.
 *
 * Isola decisões estéticas da lógica dos componentes React, garantindo um ponto
 * único de manutenção quando o visual do canal evoluir.
 */

import { SpeakerBadgeIdentity, SpeakerId, SpeakerVisualTheme } from "./types";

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
  /** Duração total de exibição do recorte de notícia hero (`0–4,9s`). */
  headlineDurationSeconds: 4.9,
  /** Instante em que o fade-out suave do recorte de notícia inicia (`4,5s`). */
  headlineFadeStartSeconds: 4.5,
  /** Instante em que o banner compacto fixo inicia o fade-in (`4,9s`, sem sobrepor o hero). */
  pinnedFadeStartSeconds: 4.9,
  /** Instante em que o banner compacto fixo atinge opacidade total (`5,25s`). */
  pinnedFadeEndSeconds: 5.25,
  /** Duração do micro tremor de câmera em turnos com SFX de impacto (`240ms`). */
  impactShakeDurationMs: 240,
  /** Quantidade máxima de palavras exibidas simultaneamente por bloco karaokê. */
  wordsPerSubtitleChunk: 3,
} as const;

/** Nomes e apelidos satíricos localizados por idioma para o crachá do elenco. */
export const SPEAKER_CAST_BY_LOCALE: Record<
  "pt-BR" | "en-US",
  Record<SpeakerId, SpeakerBadgeIdentity>
> = {
  "pt-BR": {
    intelectual: { name: "ENZO", nickname: "CEO DE MEI" },
    ira: { name: "SOL", nickname: "ELU/DELU" },
    caotico: { name: "CARLÃO", nickname: "CLT" },
  },
  "en-US": {
    intelectual: { name: "BRAD", nickname: "FOUNDER" },
    ira: { name: "RIVER", nickname: "THEY/THEM" },
    caotico: { name: "STEVE", nickname: "9-TO-5" },
  },
};

/**
 * Resolve nome e apelido localizados do elenco.
 *
 * O crachá da legenda exibe apenas `name` (`ENZO`, `SOL`, `CARLÃO` / `BRAD`,
 * `RIVER`, `STEVE`), enquanto os apelidos satíricos surgem organicamente nas
 * provocações entre os personagens durante o diálogo.
 *
 * @param speaker Identificador interno estável da persona.
 * @param locale Idioma do episódio (`pt-BR` ou `en-US`).
 * @returns Par `{ name, nickname }` correspondente ao idioma.
 */
export function resolveSpeakerBadge(
  speaker: SpeakerId,
  locale: string,
): SpeakerBadgeIdentity {
  const targetLocale = locale.toLowerCase().startsWith("pt") ? "pt-BR" : "en-US";
  return SPEAKER_CAST_BY_LOCALE[targetLocale][speaker];
}

/** Identidade cromática por persona (cor de destaque e halo). */
export const SPEAKER_THEME: Record<SpeakerId, SpeakerVisualTheme> = {
  intelectual: {
    accent: "#F5C542",
    glow: "rgba(245, 197, 66, 0.30)",
  },
  ira: {
    accent: "#FF4D4F",
    glow: "rgba(255, 77, 79, 0.34)",
  },
  caotico: {
    accent: "#55EFC4",
    glow: "rgba(85, 239, 196, 0.30)",
  },
};
