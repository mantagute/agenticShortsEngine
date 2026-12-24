/**
 * @file Orquestrador temporal do recorte editorial em dois estágios (`Hero` -> `Pinned`).
 *
 * Calcula curvas de entrada/saída e marca-texto animado no Remotion, delegando
 * a marcação visual para `HeroNewsClipping` e `PinnedNewsBanner`.
 */

import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { TIMING_CONSTANTS } from "../theme";
import { NewsCardProp } from "../types";
import { HeroNewsClipping, PinnedNewsBanner } from "./NewsClippingCards";

/** Propriedades esperadas pelo componente `HeadlineCard`. */
type HeadlineCardProps = {
  /** Manchete curta gerada pelo roteirista para o gancho visual. */
  headline: string;
  /** Locale do episódio (`pt-BR` ou `en-US`). */
  locale: string;
  /** Metadados e imagem `og:image` da notícia original. */
  newsCard: NewsCardProp | null;
};

/**
 * Alterna sequencialmente entre o print hero (`0–4,9s`) e o banner compacto fixo (`4,9s+`) sem sobreposição.
 *
 * @param props Manchete, idioma e metadados opcionais do portal de origem.
 */
export const HeadlineCard: React.FC<HeadlineCardProps> = ({
  headline,
  locale,
  newsCard,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const trimmedHeadline = headline.trim();
  if (!trimmedHeadline) {
    return null;
  }

  const fallbackSource = locale.toLowerCase().startsWith("pt") ? "DEBATE DO DIA" : "HOT TAKE";
  const sourceName = newsCard?.sourceName || fallbackSource;
  const sourceDomain = newsCard?.sourceDomain || "";
  const publishedLabel = newsCard?.publishedLabel || "";
  const previewImageFile = newsCard?.previewImageFile || null;

  const heroEndFrame = Math.round(TIMING_CONSTANTS.headlineDurationSeconds * fps);
  const heroFadeStartFrame = Math.round(TIMING_CONSTANTS.headlineFadeStartSeconds * fps);
  const pinnedFadeStartFrame = Math.max(
    heroEndFrame,
    Math.round(TIMING_CONSTANTS.pinnedFadeStartSeconds * fps),
  );
  const pinnedFadeEndFrame = Math.max(
    pinnedFadeStartFrame + 1,
    Math.round(TIMING_CONSTANTS.pinnedFadeEndSeconds * fps),
  );

  const heroOpacity = interpolate(
    frame,
    [0, 8, heroFadeStartFrame, heroEndFrame],
    [0, 1, 1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );
  const heroSlideSpring = spring({
    frame,
    fps,
    config: { damping: 16, stiffness: 140, mass: 0.9 },
  });
  const heroEnterY = interpolate(heroSlideSpring, [0, 1], [-48, 0]);
  const heroExitY = interpolate(
    frame,
    [heroFadeStartFrame, heroEndFrame],
    [0, -18],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );
  const heroTranslateY = heroEnterY + heroExitY;
  const highlightSpring = spring({
    frame: Math.max(0, frame - 8),
    fps,
    config: { damping: 20, stiffness: 120 },
  });
  const highlightPercent = Math.round(highlightSpring * 100);

  const pinnedOpacity = interpolate(
    frame,
    [pinnedFadeStartFrame, pinnedFadeEndFrame],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );

  return (
    <>
      {frame < heroEndFrame ? (
        <HeroNewsClipping
          sourceName={sourceName}
          sourceDomain={sourceDomain}
          publishedLabel={publishedLabel}
          previewImageFile={previewImageFile}
          headline={trimmedHeadline}
          opacity={heroOpacity}
          translateY={heroTranslateY}
          highlightPercent={highlightPercent}
        />
      ) : null}

      {frame >= pinnedFadeStartFrame ? (
        <PinnedNewsBanner
          sourceName={sourceName}
          publishedLabel={publishedLabel}
          previewImageFile={previewImageFile}
          headline={trimmedHeadline}
          opacity={pinnedOpacity}
        />
      ) : null}
    </>
  );
};
