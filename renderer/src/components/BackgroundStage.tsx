/**
 * @file Palco visual editorial claro (ciclorama pérola + grade pontilhada).
 *
 * Fornece fundo limpo de estúdio com iluminação sutil na cor da persona ativa
 * e sombra suave de chão acima da bancada.
 */

import React from "react";
import { AbsoluteFill } from "remotion";
import { SPEAKER_THEME } from "../theme";
import { SpeakerId } from "../types";

/** Propriedades esperadas pelo componente `BackgroundStage`. */
type BackgroundStageProps = {
  /** Persona falando no frame atual para tingir o halo sutil de fundo. */
  activeSpeaker: SpeakerId;
};

/**
 * Renderiza o ciclorama editorial claro e a grade arquitetônica pontilhada.
 *
 * @param props Identificador da persona em destaque no frame atual.
 */
export const BackgroundStage: React.FC<BackgroundStageProps> = ({ activeSpeaker }) => {
  const activeTheme = SPEAKER_THEME[activeSpeaker];

  return (
    <AbsoluteFill style={{ backgroundColor: "#F4F5F8", overflow: "hidden" }}>
      <AbsoluteFill
        style={{
          background:
            "radial-gradient(circle at 50% 34%, #FFFFFF 0%, #F4F5F8 58%, #E4E8F0 100%)",
        }}
      />
      <AbsoluteFill
        style={{
          backgroundImage:
            "radial-gradient(rgba(15, 23, 42, 0.085) 1.5px, transparent 1.5px)",
          backgroundSize: "28px 28px",
        }}
      />
      <div
        style={{
          position: "absolute",
          bottom: 495,
          left: 0,
          right: 0,
          height: 70,
          background:
            "linear-gradient(to top, rgba(15, 23, 42, 0.07), transparent)",
        }}
      />

      {/* Halo sutil na cor da persona ativa */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 50% 44%, ${activeTheme.glow} 0%, transparent 56%)`,
          opacity: 0.16,
        }}
      />
    </AbsoluteFill>
  );
};
