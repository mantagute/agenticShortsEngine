/**
 * @file Palco dos 3 personagens 100% opacos ancorados na bancada com câmera real.
 *
 * Mantém o trio sempre junto lado a lado (`intelectual | ira | caotico`) com a base
 * dos bustos posicionada atrás da bancada frontal (`ShortsEpisode.tsx`). Os planos
 * `medium`, `split`, `closeup` e `cutaway` são feitos via zoom + pan horizontal
 * real da câmera — eliminando bustos flutuando e fantasmas translúcidos.
 */

import React from "react";
import { AbsoluteFill, Img, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { ALL_SPEAKERS, SPEAKER_THEME } from "../theme";
import { CameraTransform, TurnProp } from "../types";
import {
  buildSpriteAssetPath,
  computeCameraTransform,
  computeCameraTransformForTurnEnd,
  isInReactionCutaway,
  resolveMouthState,
  STAGE_SPRITE_SIZE,
} from "../utils/timeline";

/** Propriedades esperadas pelo componente `CharacterStage`. */
type CharacterStageProps = {
  /** Turno em exibição no instante atual. */
  activeTurn: TurnProp;
  /** Turno imediatamente anterior para interpolação contínua da câmera. */
  previousTurn: TurnProp | null;
  /** Relógio absoluto atual da composição em milissegundos. */
  currentMs: number;
};

/**
 * Renderiza o trio sempre opaco atrás da linha da bancada com zoom/pan contínuo.
 *
 * @param props Estado temporal atual, turno ativo e turno anterior.
 */
export const CharacterStage: React.FC<CharacterStageProps> = ({
  activeTurn,
  previousTurn,
  currentMs,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const inCutaway =
    isInReactionCutaway(activeTurn, currentMs) && activeTurn.reactionCutaway !== null;
  const targetCamera = computeCameraTransform(activeTurn, currentMs);

  let fromCamera: CameraTransform;
  let transitionStartFrame: number;

  if (inCutaway && activeTurn.reactionCutaway !== null) {
    const cutawayStartMs = activeTurn.endMs - activeTurn.reactionCutaway.durationMs;
    transitionStartFrame = Math.floor((cutawayStartMs / 1000) * fps);
    fromCamera = computeCameraTransform(activeTurn, activeTurn.startMs);
  } else if (previousTurn !== null) {
    transitionStartFrame = Math.floor((activeTurn.startMs / 1000) * fps);
    fromCamera = computeCameraTransformForTurnEnd(previousTurn);
  } else {
    transitionStartFrame = Math.floor((activeTurn.startMs / 1000) * fps);
    fromCamera = { ...targetCamera, scale: targetCamera.scale - 0.06 };
  }

  const localFrame = Math.max(0, frame - transitionStartFrame);
  const cameraSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 18, stiffness: 140, mass: 0.9 },
  });

  const currentScale = fromCamera.scale + (targetCamera.scale - fromCamera.scale) * cameraSpring;
  const currentPanX = fromCamera.panX + (targetCamera.panX - fromCamera.panX) * cameraSpring;
  const currentPitch = fromCamera.pitch + (targetCamera.pitch - fromCamera.pitch) * cameraSpring;
  const memberMarginPx = -(STAGE_SPRITE_SIZE - currentPitch) / 2;

  const spotlightSpeaker =
    inCutaway && activeTurn.reactionCutaway !== null
      ? activeTurn.reactionCutaway.speaker
      : activeTurn.speaker;
  const { mouthState, isBlinking } = resolveMouthState(activeTurn, currentMs);

  return (
    <AbsoluteFill
      style={{
        justifyContent: "flex-end",
        alignItems: "center",
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          position: "absolute",
          bottom: 475,
          display: "flex",
          flexDirection: "row",
          justifyContent: "center",
          alignItems: "flex-end",
          transformOrigin: "50% 100%",
          transform: `scale(${currentScale}) translateX(${currentPanX}px)`,
        }}
      >
        {ALL_SPEAKERS.map((speakerId) => {
          const isSpotlight = speakerId === spotlightSpeaker;
          const isSpeakingNow = isSpotlight && !inCutaway;

          const spriteEmotion = isSpotlight
            ? inCutaway && activeTurn.reactionCutaway !== null
              ? activeTurn.reactionCutaway.emotion
              : activeTurn.emotion
            : "neutro";
          const spriteMouth = isSpeakingNow ? mouthState : "closed";
          const spritePath = buildSpriteAssetPath(speakerId, spriteEmotion, spriteMouth);

          const vocalBouncePx = isSpeakingNow
            ? mouthState === "open"
              ? -7
              : mouthState === "half"
                ? -3
                : 0
            : 0;
          const blinkScaleY = isSpeakingNow && isBlinking ? 0.985 : 1.0;
          const memberScale = isSpotlight ? 1.04 : 0.96;

          return (
            <div
              key={speakerId}
              style={{
                marginLeft: memberMarginPx,
                marginRight: memberMarginPx,
                zIndex: isSpotlight ? 5 : 2,
                transformOrigin: "50% 100%",
                transform: `translateY(${vocalBouncePx}px) scale(${memberScale}) scaleY(${blinkScaleY})`,
                filter: isSpotlight
                  ? `drop-shadow(0 0 28px ${SPEAKER_THEME[speakerId].glow}) drop-shadow(0 18px 34px rgba(0, 0, 0, 0.62))`
                  : "brightness(0.76) saturate(0.82)",
              }}
            >
              <Img
                src={staticFile(spritePath)}
                style={{
                  width: STAGE_SPRITE_SIZE,
                  height: STAGE_SPRITE_SIZE,
                  objectFit: "contain",
                  display: "block",
                }}
              />
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
