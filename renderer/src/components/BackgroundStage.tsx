/**
 * @file Palco visual editorial escuro com paleta dinâmica por episódio.
 *
 * Alterna 6 paletas de estúdio broadcast escuras a partir do hash de `episodeKey`
 * para evitar thumbnails idênticas no grid do Instagram/TikTok, mesclando
 * opcionalmente a imagem da notícia desfocada, halo da persona ativa e vinheta.
 */

import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import { SPEAKER_THEME } from "../theme";
import { SpeakerId } from "../types";

/** Paleta de iluminação do estúdio broadcast escuro. */
type StudioPalette = {
  base: string;
  mid: string;
  accentA: string;
  accentB: string;
};

/** 6 paletas escuras curadas para variar cada episódio no feed vertical. */
const STUDIO_PALETTES: readonly StudioPalette[] = [
  { base: "#080B14", mid: "#131C33", accentA: "#3B82F6", accentB: "#F59E0B" },
  { base: "#0F0814", mid: "#241230", accentA: "#EC4899", accentB: "#8B5CF6" },
  { base: "#071211", mid: "#0E2926", accentA: "#10B981", accentB: "#06B6D4" },
  { base: "#14090A", mid: "#2D1418", accentA: "#EF4444", accentB: "#F97316" },
  { base: "#0D0E18", mid: "#1C1F38", accentA: "#6366F1", accentB: "#22D3EE" },
  { base: "#120F08", mid: "#2B2210", accentA: "#F5C542", accentB: "#F43F5E" },
];

/** Calcula um hash determinístico estável (djb2) para selecionar a paleta. */
function pickStudioPalette(episodeKey?: string): StudioPalette {
  if (!episodeKey) {
    return STUDIO_PALETTES[0];
  }
  let hash = 5381;
  for (let i = 0; i < episodeKey.length; i += 1) {
    hash = (hash * 33) ^ episodeKey.charCodeAt(i);
  }
  const index = Math.abs(hash) % STUDIO_PALETTES.length;
  return STUDIO_PALETTES[index];
}

/** Propriedades esperadas pelo componente `BackgroundStage`. */
type BackgroundStageProps = {
  /** Persona falando no frame atual para tingir o halo de destaque. */
  activeSpeaker: SpeakerId;
  /** Identificador do episódio usado para variar a paleta de estúdio. */
  episodeKey?: string;
  /** Caminho relativo em `public/` da imagem `og:image` da notícia, se houver. */
  previewImageFile?: string | null;
};

/**
 * Renderiza o estúdio broadcast escuro com variação cromática por episódio.
 *
 * @param props Persona ativa, chave do episódio e imagem atmosférica opcional.
 */
export const BackgroundStage: React.FC<BackgroundStageProps> = ({
  activeSpeaker,
  episodeKey,
  previewImageFile = null,
}) => {
  const activeTheme = SPEAKER_THEME[activeSpeaker];
  const palette = pickStudioPalette(episodeKey);

  return (
    <AbsoluteFill style={{ backgroundColor: palette.base, overflow: "hidden" }}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 50% 30%, ${palette.mid} 0%, ${palette.base} 70%)`,
        }}
      />

      {/* Acentos cromáticos assimétricos para dar profundidade e identidade única */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 18% 22%, ${palette.accentA} 0%, transparent 48%), radial-gradient(circle at 84% 36%, ${palette.accentB} 0%, transparent 50%)`,
          opacity: 0.24,
        }}
      />

      {/* Imagem editorial da notícia desfocada como textura atmosférica de fundo */}
      {previewImageFile ? (
        <AbsoluteFill style={{ opacity: 0.22, overflow: "hidden" }}>
          <Img
            src={staticFile(previewImageFile)}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              transform: "scale(1.14)",
              filter: "blur(18px) saturate(1.25)",
            }}
          />
        </AbsoluteFill>
      ) : null}

      {/* Grade técnica sutil de estúdio broadcast */}
      <AbsoluteFill
        style={{
          backgroundImage:
            "radial-gradient(rgba(255, 255, 255, 0.085) 1.5px, transparent 1.5px)",
          backgroundSize: "30px 30px",
        }}
      />

      {/* Halo de recorte na cor da persona ativa */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 50% 46%, ${activeTheme.glow} 0%, transparent 56%)`,
          opacity: 0.34,
        }}
      />

      {/* Vinheta de borda para focar o olhar no trio central */}
      <AbsoluteFill
        style={{
          background:
            "radial-gradient(circle at 50% 44%, transparent 38%, rgba(4, 6, 12, 0.72) 100%)",
        }}
      />

      {/* Sombra de ancoragem acima da bancada */}
      <div
        style={{
          position: "absolute",
          bottom: 495,
          left: 0,
          right: 0,
          height: 90,
          background: "linear-gradient(to top, rgba(4, 6, 12, 0.65), transparent)",
        }}
      />
    </AbsoluteFill>
  );
};
