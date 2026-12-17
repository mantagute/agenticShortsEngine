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
import { STAGE_PALETTE } from "./theme";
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

  return (
    <AbsoluteFill style={{ transform: `translate(${offsetX}px, ${offsetY}px)` }}>
      {props.masterAudioFile ? (
        <Audio src={staticFile(props.masterAudioFile)} />
      ) : null}

      <BackgroundStage activeSpeaker={activeTurn.speaker} />
      <CharacterStage
        activeTurn={activeTurn}
        previousSpeaker={previousTurn ? previousTurn.speaker : null}
        currentMs={currentMs}
      />
      <HeadlineCard headline={props.headlineCard} locale={props.locale} />
      <KaraokeSubtitles activeTurn={activeTurn} currentMs={currentMs} />
    </AbsoluteFill>
  );
};
