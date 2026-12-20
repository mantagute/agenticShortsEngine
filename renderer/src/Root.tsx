/**
 * @file Registro das composições Remotion e resolução dinâmica de metadados.
 *
 * Permite tanto abrir um preview padrão no Remotion Studio (`npm run studio`)
 * quanto receber props reais de duração/FPS/dimensões via CLI `remotion render`.
 */

import React from "react";
import { Composition } from "remotion";
import { ShortsEpisode } from "./ShortsEpisode";
import { COMPOSITION_DEFAULTS } from "./theme";
import { RenderEpisodeProps } from "./types";

const DEFAULT_PREVIEW_PROPS: RenderEpisodeProps = {
  episodeKey: "preview",
  locale: "pt-BR",
  headlineCard: "Vikings de IA e o Pânico do Boleto",
  masterAudioFile: "",
  newsCard: {
    sourceName: "TechCrunch",
    sourceDomain: "techcrunch.com",
    originalTitle: "There's more to the AI viking slop circulating the internet",
    publishedLabel: "13 dez 2026",
    previewImageFile: null,
  },
  speakerDisplayNames: {
    intelectual: "ENZO",
    ira: "SOL",
    caotico: "CARLÃO",
  },
  durationInFrames: 150,
  fps: COMPOSITION_DEFAULTS.fps,
  width: COMPOSITION_DEFAULTS.width,
  height: COMPOSITION_DEFAULTS.height,
  turns: [],
};

/** Registra a composição principal `ShortsEpisode` no catálogo do Remotion. */
export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="ShortsEpisode"
      component={ShortsEpisode}
      width={COMPOSITION_DEFAULTS.width}
      height={COMPOSITION_DEFAULTS.height}
      fps={COMPOSITION_DEFAULTS.fps}
      durationInFrames={150}
      defaultProps={DEFAULT_PREVIEW_PROPS}
      calculateMetadata={({ props }) => ({
        durationInFrames: Math.max(
          COMPOSITION_DEFAULTS.minDurationInFrames,
          Number(props.durationInFrames) || COMPOSITION_DEFAULTS.minDurationInFrames,
        ),
        fps: Number(props.fps) || COMPOSITION_DEFAULTS.fps,
        width: Number(props.width) || COMPOSITION_DEFAULTS.width,
        height: Number(props.height) || COMPOSITION_DEFAULTS.height,
      })}
    />
  );
};
