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
  const { fps, durationInFrames } = useVideoConfig();
  const currentMs = (frame / fps) * 1000;
  const progressPercent = Math.min(
    100,
    (frame / Math.max(1, durationInFrames)) * 100,
  );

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
        <BackgroundStage
          activeSpeaker={activeTurn.speaker}
          episodeKey={props.episodeKey}
          previewImageFile={props.newsCard?.previewImageFile ?? null}
        />
      </div>

      <div style={{ position: "absolute", inset: 0, zIndex: 5 }}>
        <CharacterStage
          activeTurn={activeTurn}
          previousTurn={previousTurn}
          currentMs={currentMs}
        />
      </div>

      {/* Bancada frontal 100% opaca cobrindo a base reta dos bustos */}
      <div
        style={{
          position: "absolute",
          bottom: 0,
          left: 0,
          right: 0,
          height: 530,
          zIndex: 10,
          background: "linear-gradient(to bottom, #100D12 0%, #08080C 100%)",
          boxShadow: "0 -14px 36px rgba(15, 23, 42, 0.22)",
        }}
      >
        {/* Barra de progresso de retenção integrada à borda superior da bancada */}
        <div
          style={{
            position: "absolute",
            top: 0,
            left: 0,
            right: 0,
            height: 5,
            backgroundColor: "rgba(255, 255, 255, 0.14)",
          }}
        >
          <div
            style={{
              height: "100%",
              width: `${progressPercent}%`,
              backgroundColor: activeAccent,
              boxShadow: `0 0 14px ${activeAccent}`,
            }}
          />
        </div>
      </div>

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
