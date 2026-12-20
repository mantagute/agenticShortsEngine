/**
 * @file Composição raiz de um episódio vertical 9:16 no Remotion.
 *
 * Orquestra o áudio master (`-14 LUFS`), palco animado, elenco 3D reativo,
 * cartão de manchete e legendas karaokê a partir do relógio `currentMs`.
 */

import React from "react";
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { BackgroundStage } from "./components/BackgroundStage";
import { CharacterStage } from "./components/CharacterStage";
import { HeadlineCard } from "./components/HeadlineCard";
import { KaraokeSubtitles } from "./components/KaraokeSubtitles";
import { SPEAKER_THEME, STAGE_PALETTE } from "./theme";
import { RenderEpisodeProps } from "./types";
import { computeImpactShakeOffset, resolveActiveTurn } from "./utils/timeline";

/**
 * Renderiza um frame completo do episódio com sincronia áudio-visual determinística.
 *
 * @param props Props completas serializadas pelo adaptador Python (`render_props.json`).
 */
export const ShortsEpisode: React.FC<RenderEpisodeProps> = (props) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentMs = (frame / fps) * 1000;

  const { activeTurn, previousTurn } = resolveActiveTurn(props.turns, currentMs);
  if (activeTurn === null) {
    return <AbsoluteFill style={{ backgroundColor: STAGE_PALETTE.backdropBase }} />;
  }

  const { offsetX, offsetY } = computeImpactShakeOffset(activeTurn, currentMs, frame);
  const activeAccent = SPEAKER_THEME[activeTurn.speaker].accent;

  return (
    <AbsoluteFill style={{ transform: `translate(${offsetX}px, ${offsetY}px)` }}>
      {props.masterAudioFile ? (
        <Audio src={staticFile(props.masterAudioFile)} />
      ) : null}

      <div style={{ position: "absolute", inset: 0, zIndex: 1 }}>
        <BackgroundStage activeSpeaker={activeTurn.speaker} />
      </div>

      <div style={{ position: "absolute", inset: 0, zIndex: 5 }}>
        <CharacterStage
          activeTurn={activeTurn}
          previousTurn={previousTurn}
          currentMs={currentMs}
        />
      </div>

      {/* Bancada frontal em zIndex superior cobrindo a base reta dos bustos */}
      <div
        style={{
          position: "absolute",
          bottom: 0,
          left: 0,
          right: 0,
          height: 495,
          zIndex: 10,
          background:
            "linear-gradient(to bottom, rgba(16, 13, 18, 0.96) 0%, rgba(8, 8, 12, 1.0) 100%)",
          borderTop: `3px solid ${activeAccent}`,
          boxShadow: "0 -14px 36px rgba(15, 23, 42, 0.22)",
        }}
      />

      <KaraokeSubtitles
        activeTurn={activeTurn}
        locale={props.locale}
        speakerDisplayNames={props.speakerDisplayNames}
        currentMs={currentMs}
      />
      <HeadlineCard
        headline={props.headlineCard}
        locale={props.locale}
        newsCard={props.newsCard}
      />
    </AbsoluteFill>
  );
};
