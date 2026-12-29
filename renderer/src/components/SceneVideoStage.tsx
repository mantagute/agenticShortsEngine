/**
 * @file Palco de vídeo tela cheia 9:16 para episódios gerados no Veo 3 / Google Flow.
 *
 * Suporta tanto um único arquivo `.mp4` concatenado (`fullVideoFile`) quanto
 * clipes individuais por turno (`turn.videoClipFile`) com fallback opcional em
 * `trioSceneImageFile` durante cutaways de reação ou turnos sem clipe.
 */

import React from "react";
import {
  AbsoluteFill,
  Img,
  OffthreadVideo,
  Sequence,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { TurnProp } from "../types";
import { isInReactionCutaway } from "../utils/timeline";

/** Propriedades esperadas pelo componente `SceneVideoStage`. */
type SceneVideoStageProps = {
  /** Vídeo 9:16 completo já concatenado em `public/`, se disponível. */
  fullVideoFile?: string | null;
  /** Turnos da timeline contendo referências opcionais a `videoClipFile`. */
  turns: TurnProp[];
  /** Turno em exibição no instante atual. */
  activeTurn: TurnProp;
  /** Relógio absoluto atual da composição em milissegundos. */
  currentMs: number;
  /** Imagem estática opcional do trio usada como fallback ou reação. */
  trioSceneImageFile?: string | null;
};

/**
 * Renderiza o vídeo 3D tela cheia sincronizado ao relógio do episódio (sem áudio próprio).
 *
 * @param props Vídeo completo ou clipes por turno, estado temporal e imagem fallback.
 */
export const SceneVideoStage: React.FC<SceneVideoStageProps> = ({
  fullVideoFile = null,
  turns,
  activeTurn,
  currentMs,
  trioSceneImageFile = null,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  if (fullVideoFile) {
    return (
      <AbsoluteFill style={{ backgroundColor: "#06080D", overflow: "hidden" }}>
        <OffthreadVideo
          muted
          src={staticFile(fullVideoFile)}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "cover",
          }}
        />
      </AbsoluteFill>
    );
  }

  const showTrioOverlay =
    Boolean(trioSceneImageFile) &&
    (isInReactionCutaway(activeTurn, currentMs) || !activeTurn.videoClipFile);

  const zoomScale = interpolate(
    frame,
    [0, Math.max(1, durationInFrames)],
    [1.0, 1.05],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );

  return (
    <AbsoluteFill style={{ backgroundColor: "#06080D", overflow: "hidden" }}>
      {turns.map((turn) => {
        if (!turn.videoClipFile) {
          return null;
        }
        const fromFrame = Math.max(0, Math.floor((turn.startMs / 1000) * fps));
        const endFrame = Math.max(fromFrame + 1, Math.ceil((turn.endMs / 1000) * fps));
        const clipDurationFrames = endFrame - fromFrame;

        return (
          <Sequence
            key={`veo-turn-${turn.turnIndex}`}
            from={fromFrame}
            durationInFrames={clipDurationFrames}
          >
            <OffthreadVideo
              muted
              src={staticFile(turn.videoClipFile)}
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
              }}
            />
          </Sequence>
        );
      })}

      {showTrioOverlay && trioSceneImageFile ? (
        <AbsoluteFill style={{ overflow: "hidden" }}>
          <Img
            src={staticFile(trioSceneImageFile)}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              transform: `scale(${zoomScale})`,
            }}
          />
        </AbsoluteFill>
      ) : null}
    </AbsoluteFill>
  );
};
