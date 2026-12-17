/**
 * @file Cartão editorial de manchete exibido nos primeiros segundos do Short.
 *
 * Serve como gancho de retenção visual (`0–3,2s`) combinando selo localizado
 * (`DEBATE DO DIA` ou `HOT TAKE`), barra lateral de destaque e fade-out suave.
 */

import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { FONT_STACKS, STAGE_PALETTE, TIMING_CONSTANTS } from "../theme";

/** Propriedades esperadas pelo componente `HeadlineCard`. */
type HeadlineCardProps = {
  /** Texto da manchete curta gerada pelo roteirista. */
  headline: string;
  /** Locale do episódio para selecionar o selo editorial adequado. */
  locale: string;
};

/**
 * Renderiza o cartão de abertura animado durante a janela inicial de gancho.
 *
 * @param props Manchete editorial e idioma do episódio.
 */
export const HeadlineCard: React.FC<HeadlineCardProps> = ({ headline, locale }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const visibleUntilFrame = Math.round(TIMING_CONSTANTS.headlineDurationSeconds * fps);
  if (frame > visibleUntilFrame || !headline.trim()) {
    return null;
  }

  const slideInSpring = spring({
    frame,
    fps,
    config: { damping: 14, stiffness: 160 },
  });
  const fadeOutStartFrame = Math.round(TIMING_CONSTANTS.headlineFadeStartSeconds * fps);
  const opacity = interpolate(
    frame,
    [0, 6, fadeOutStartFrame, visibleUntilFrame],
    [0, 1, 1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );
  const translateY = interpolate(slideInSpring, [0, 1], [-80, 0]);
  const badgeLabel = locale === "pt-BR" ? "DEBATE DO DIA" : "HOT TAKE";

  return (
    <div
      style={{
        position: "absolute",
        top: 120,
        left: 64,
        right: 64,
        opacity,
        transform: `translateY(${translateY}px)`,
        backgroundColor: STAGE_PALETTE.headlineSurface,
        borderLeft: `10px solid ${STAGE_PALETTE.headlineBorderAccent}`,
        borderRadius: 24,
        padding: "26px 32px",
        boxShadow: `0 20px 50px ${STAGE_PALETTE.headlineShadow}`,
      }}
    >
      <div
        style={{
          fontFamily: FONT_STACKS.primary,
          fontSize: 24,
          fontWeight: 800,
          letterSpacing: 3,
          color: STAGE_PALETTE.headlineBorderAccent,
          marginBottom: 10,
        }}
      >
        {badgeLabel}
      </div>
      <div
        style={{
          fontFamily: FONT_STACKS.primary,
          fontSize: 44,
          fontWeight: 900,
          lineHeight: 1.18,
          color: STAGE_PALETTE.textPrimary,
        }}
      >
        {headline}
      </div>
    </div>
  );
};
