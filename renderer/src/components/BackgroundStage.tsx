/**
 * @file Palco visual animado de fundo e barra de progresso superior.
 *
 * Aplica movimento Ken Burns contínuo, halo radial colorido na identidade da
 * persona ativa, grade discreta de estúdio e vinheta nas bordas do quadro 9:16.
 */

import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { SPEAKER_THEME, STAGE_PALETTE } from "../theme";
import { SpeakerId } from "../types";

/** Propriedades esperadas pelo componente `BackgroundStage`. */
type BackgroundStageProps = {
  /** Persona falando no frame atual para tingir o halo luminoso e a barra de topo. */
  activeSpeaker: SpeakerId;
};

/**
 * Renderiza o cenário de fundo dinâmico e a barra de retenção no topo do vídeo.
 *
 * @param props Propriedades contendo a persona ativa no momento atual.
 */
export const BackgroundStage: React.FC<BackgroundStageProps> = ({ activeSpeaker }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const activeTheme = SPEAKER_THEME[activeSpeaker];

  const kenBurnsScale = interpolate(frame, [0, durationInFrames], [1.0, 1.07], {
    extrapolateRight: "clamp",
  });
  const progressPercent = Math.min(
    100,
    (frame / Math.max(1, durationInFrames)) * 100,
  );

  return (
    <AbsoluteFill
      style={{ backgroundColor: STAGE_PALETTE.backdropBase, overflow: "hidden" }}
    >
      {/* Fundo estúdio com gradiente + halo na cor da persona ativa */}
      <AbsoluteFill
        style={{
          transform: `scale(${kenBurnsScale})`,
          background:
            `radial-gradient(circle at 50% 42%, ${activeTheme.glow} 0%, ` +
            `${STAGE_PALETTE.stageMidGradient} 48%, ${STAGE_PALETTE.stageOuterGradient} 100%)`,
        }}
      />

      {/* Grade sutil de estúdio ao fundo para profundidade */}
      <AbsoluteFill
        style={{
          opacity: 0.08,
          backgroundImage:
            "linear-gradient(to right, #ffffff 1px, transparent 1px), " +
            "linear-gradient(to bottom, #ffffff 1px, transparent 1px)",
          backgroundSize: "72px 72px",
        }}
      />

      {/* Vinheta cinematográfica nas bordas */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse at center, transparent 52%, ${STAGE_PALETTE.vignetteShadow} 100%)`,
        }}
      />

      {/* Barra de progresso de retenção no topo */}
      <div
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          height: 10,
          width: `${progressPercent}%`,
          backgroundColor: activeTheme.accent,
          boxShadow: `0 0 18px ${activeTheme.accent}`,
        }}
      />
    </AbsoluteFill>
  );
};
