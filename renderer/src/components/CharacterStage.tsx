/**
 * @file Palco dos personagens 3D reativos (`closeup`, `medium`, `split` e `cutaway`).
 *
 * Aplica física `spring()` na troca de turnos, bounce vertical proporcional ao
 * envelope RMS, micro escala de piscada e escurecimento do ouvinte em planos divididos.
 */

import React from "react";
import { AbsoluteFill, Img, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { SPEAKER_THEME } from "../theme";
import { SpeakerId, TurnProp } from "../types";
import {
  buildSpriteAssetPath,
  isInReactionCutaway,
  resolveListenerSpeaker,
  resolveMouthState,
} from "../utils/timeline";

/** Propriedades esperadas pelo componente `CharacterStage`. */
type CharacterStageProps = {
  /** Turno em exibição no instante atual. */
  activeTurn: TurnProp;
  /** Persona do turno anterior (priorizada como ouvinte no plano `split`). */
  previousSpeaker: SpeakerId | null;
  /** Relógio absoluto atual da composição em milissegundos. */
  currentMs: number;
};

/**
 * Renderiza o elenco reativo de acordo com câmera, cutaway e estado bucal.
 *
 * @param props Estado temporal atual e turno ativo.
 */
export const CharacterStage: React.FC<CharacterStageProps> = ({
  activeTurn,
  previousSpeaker,
  currentMs,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const turnStartFrame = Math.floor((activeTurn.startMs / 1000) * fps);
  const localFrame = Math.max(0, frame - turnStartFrame);
  const entranceSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 14, stiffness: 180, mass: 0.7 },
  });

  if (isInReactionCutaway(activeTurn, currentMs) && activeTurn.reactionCutaway !== null) {
    const cutaway = activeTurn.reactionCutaway;
    const cutawayTheme = SPEAKER_THEME[cutaway.speaker];
    const cutawayPath = buildSpriteAssetPath(cutaway.speaker, cutaway.emotion, "closed");

    return (
      <AbsoluteFill
        style={{ justifyContent: "center", alignItems: "center", paddingBottom: 160 }}
      >
        <div
          style={{
            transform: `scale(${1.06 + entranceSpring * 0.04})`,
            filter: `drop-shadow(0 28px 48px ${cutawayTheme.glow})`,
          }}
        >
          <Img
            src={staticFile(cutawayPath)}
            style={{ width: 780, height: 780, objectFit: "contain" }}
          />
        </div>
      </AbsoluteFill>
    );
  }

  const { mouthState, isBlinking } = resolveMouthState(activeTurn, currentMs);
  const vocalBouncePx = mouthState === "open" ? -10 : mouthState === "half" ? -4 : 0;
  const blinkScaleY = isBlinking ? 0.985 : 1.0;
  const speakerTheme = SPEAKER_THEME[activeTurn.speaker];
  const activeSpritePath = buildSpriteAssetPath(
    activeTurn.speaker,
    activeTurn.emotion,
    mouthState,
  );

  if (activeTurn.cameraShot === "split") {
    const listenerSpeaker = resolveListenerSpeaker(activeTurn.speaker, previousSpeaker);
    const listenerSpritePath = buildSpriteAssetPath(listenerSpeaker, "neutro", "closed");

    return (
      <AbsoluteFill
        style={{
          flexDirection: "row",
          justifyContent: "space-around",
          alignItems: "center",
          paddingLeft: 24,
          paddingRight: 24,
          paddingBottom: 140,
        }}
      >
        <div
          style={{
            transform:
              `translateY(${vocalBouncePx}px) scale(${0.96 + entranceSpring * 0.08}) ` +
              `scaleY(${blinkScaleY})`,
            filter: `drop-shadow(0 20px 40px ${speakerTheme.glow})`,
          }}
        >
          <Img
            src={staticFile(activeSpritePath)}
            style={{ width: 520, height: 520, objectFit: "contain" }}
          />
        </div>
        <div style={{ transform: "scale(0.86)", filter: "brightness(0.55)" }}>
          <Img
            src={staticFile(listenerSpritePath)}
            style={{ width: 480, height: 480, objectFit: "contain" }}
          />
        </div>
      </AbsoluteFill>
    );
  }

  const baseScale = activeTurn.cameraShot === "closeup" ? 1.04 : 0.92;
  return (
    <AbsoluteFill
      style={{ justifyContent: "center", alignItems: "center", paddingBottom: 150 }}
    >
      <div
        style={{
          transform:
            `translateY(${vocalBouncePx}px) scale(${baseScale + entranceSpring * 0.04}) ` +
            `scaleY(${blinkScaleY})`,
          filter: `drop-shadow(0 28px 54px ${speakerTheme.glow})`,
        }}
      >
        <Img
          src={staticFile(activeSpritePath)}
          style={{ width: 760, height: 760, objectFit: "contain" }}
        />
      </div>
    </AbsoluteFill>
  );
};
