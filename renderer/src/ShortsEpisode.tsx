/**
 * @file Composição raiz de um episódio vertical 9:16 no Remotion.
 *
 * Orquestra o áudio master (`-14 LUFS`), palco animado 2D (estúdio escuro + trio
 * reativo) ou palco Cinema 3D tela cheia (vídeos Veo 3 / Google Flow), cartão de
 * manchete, selo opcional `PARTE 1/2` e legendas karaokê a partir de `currentMs`.
 */

import React from "react";
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { BackgroundStage } from "./components/BackgroundStage";
import { CharacterStage } from "./components/CharacterStage";
import { HeadlineCard } from "./components/HeadlineCard";
import { KaraokeSubtitles } from "./components/KaraokeSubtitles";
import { SceneVideoStage } from "./components/SceneVideoStage";
import { FONT_STACKS, SPEAKER_THEME, STAGE_PALETTE } from "./theme";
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

  const isCinema3D =
    Boolean(props.fullVideoFile) ||
    props.turns.some((turn) => Boolean(turn.videoClipFile));
  const { offsetX, offsetY } = isCinema3D
    ? { offsetX: 0, offsetY: 0 }
    : computeImpactShakeOffset(activeTurn, currentMs, frame);
  const activeAccent = SPEAKER_THEME[activeTurn.speaker].accent;
  const showHeadlineCard = props.showHeadlineCard !== false;
  const showSubtitles = props.showSubtitles !== false;
  const partLabel =
    props.partNumber === 1 || props.partNumber === 2
      ? props.locale.toLowerCase().startsWith("pt")
        ? `PARTE ${props.partNumber}`
        : `PART ${props.partNumber}`
      : null;

  return (
    <AbsoluteFill style={{ transform: `translate(${offsetX}px, ${offsetY}px)` }}>
      {props.masterAudioFile ? (
        <Audio src={staticFile(props.masterAudioFile)} />
      ) : null}

      {isCinema3D ? (
        <>
          <div style={{ position: "absolute", inset: 0, zIndex: 1 }}>
            <SceneVideoStage
              fullVideoFile={props.fullVideoFile ?? null}
              turns={props.turns}
              activeTurn={activeTurn}
              currentMs={currentMs}
              trioSceneImageFile={props.trioSceneImageFile ?? null}
            />
          </div>

          {/* Degradê suave inferior para leitura das legendas sem bloco preto */}
          <div
            style={{
              position: "absolute",
              bottom: 0,
              left: 0,
              right: 0,
              height: 440,
              zIndex: 10,
              pointerEvents: "none",
              background:
                "linear-gradient(to top, rgba(4, 6, 12, 0.76) 0%, rgba(4, 6, 12, 0.30) 52%, transparent 100%)",
            }}
          />

          {/* Barra fina de progresso de retenção fixada na borda superior */}
          <div
            style={{
              position: "absolute",
              top: 0,
              left: 0,
              right: 0,
              height: 5,
              zIndex: 30,
              backgroundColor: "rgba(255, 255, 255, 0.16)",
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
        </>
      ) : (
        <>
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
        </>
      )}

      {partLabel ? (
        <div
          style={{
            position: "absolute",
            top: 18,
            right: 32,
            zIndex: 28,
            fontFamily: FONT_STACKS.primary,
            fontSize: 20,
            fontWeight: 900,
            letterSpacing: 1.6,
            color: STAGE_PALETTE.textPrimary,
            backgroundColor: "rgba(8, 10, 16, 0.72)",
            border: `2px solid ${activeAccent}`,
            borderRadius: 999,
            padding: "5px 16px",
            boxShadow: "0 8px 20px rgba(0, 0, 0, 0.40)",
          }}
        >
          {partLabel}
        </div>
      ) : null}

      {showSubtitles ? (
        <KaraokeSubtitles
          activeTurn={activeTurn}
          locale={props.locale}
          speakerDisplayNames={props.speakerDisplayNames}
          currentMs={currentMs}
          floatingCinema={isCinema3D}
        />
      ) : null}

      {showHeadlineCard ? (
        <HeadlineCard
          headline={props.headlineCard}
          locale={props.locale}
          newsCard={props.newsCard}
        />
      ) : null}
    </AbsoluteFill>
  );
};
