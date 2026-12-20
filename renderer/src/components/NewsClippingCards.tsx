/**
 * @file Subcomponentes de apresentação do recorte jornalístico (`Hero` e `Pinned`).
 *
 * Isola o layout visual de papel/recorte da orquestração temporal em `HeadlineCard.tsx`,
 * mantendo ambos os componentes pequenos, reutilizáveis e fáceis de evoluir.
 */

import React from "react";
import { Img, staticFile } from "remotion";
import { FONT_STACKS } from "../theme";

/** Propriedades compartilhadas pelos cards de recorte editorial. */
type BaseNewsCardProps = {
  /** Nome legível do veículo (ex.: `TechCrunch`, `G1`). */
  sourceName: string;
  /** Data de publicação já formatada no idioma do episódio. */
  publishedLabel: string;
  /** Caminho relativo em `public/` para a imagem `og:image`, se existir. */
  previewImageFile: string | null;
  /** Manchete curta em destaque no card. */
  headline: string;
  /** Opacidade atual animada pelo componente pai (`0..1`). */
  opacity: number;
};

/** Propriedades do print hero exibido nos primeiros `5,2s`. */
export type HeroNewsClippingProps = BaseNewsCardProps & {
  /** Domínio normalizado do portal exibido no cabeçalho. */
  sourceDomain: string;
  /** Título original da matéria para ancoragem factual. */
  originalTitle: string;
  /** Indica se o título original difere da manchete e deve ser exibido. */
  showOriginalTitle: boolean;
  /** Deslocamento vertical animado em pixels (`slide-in`). */
  translateY: number;
  /** Percentual (`0..100`) do marca-texto amarelo animado. */
  highlightPercent: number;
};

/**
 * Renderiza o recorte jornalístico principal inclinado nos primeiros segundos.
 *
 * @param props Metadados da notícia e valores já interpolados da animação.
 */
export const HeroNewsClipping: React.FC<HeroNewsClippingProps> = ({
  sourceName,
  sourceDomain,
  publishedLabel,
  previewImageFile,
  headline,
  originalTitle,
  showOriginalTitle,
  opacity,
  translateY,
  highlightPercent,
}) => {
  return (
    <div
      style={{
        position: "absolute",
        top: 64,
        left: 56,
        right: 56,
        zIndex: 25,
        opacity,
        transform: `translateY(${translateY}px) rotate(-1.1deg)`,
        backgroundColor: "#FFFFFF",
        border: "1px solid rgba(15, 23, 42, 0.12)",
        borderRadius: 22,
        padding: "18px 24px 20px",
        boxShadow:
          "0 28px 60px rgba(15, 23, 42, 0.18), 0 6px 16px rgba(15, 23, 42, 0.08)",
        fontFamily: FONT_STACKS.primary,
      }}
    >
      {/* Cabeçalho estilo recorte de portal */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          paddingBottom: 12,
          borderBottom: "1px solid rgba(15, 23, 42, 0.08)",
          gap: 12,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
          <span
            style={{
              width: 12,
              height: 12,
              borderRadius: 999,
              backgroundColor: "#EF4444",
              flexShrink: 0,
            }}
          />
          <span
            style={{
              fontSize: 22,
              fontWeight: 800,
              color: "#0F172A",
              whiteSpace: "nowrap",
            }}
          >
            {sourceName}
          </span>
          {sourceDomain ? (
            <span
              style={{
                fontSize: 18,
                fontWeight: 500,
                color: "#64748B",
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
              }}
            >
              {sourceDomain}
            </span>
          ) : null}
        </div>
        {publishedLabel ? (
          <span
            style={{
              fontSize: 18,
              fontWeight: 600,
              color: "#64748B",
              whiteSpace: "nowrap",
              flexShrink: 0,
            }}
          >
            {publishedLabel}
          </span>
        ) : null}
      </div>

      {/* Imagem og:image em proporção editorial preservando rostos no topo */}
      {previewImageFile ? (
        <Img
          src={staticFile(previewImageFile)}
          style={{
            width: "100%",
            height: 340,
            objectFit: "cover",
            objectPosition: "50% 20%",
            borderRadius: 14,
            marginTop: 12,
            marginBottom: 12,
            display: "block",
          }}
        />
      ) : (
        <div style={{ height: 14 }} />
      )}

      {/* Manchete com marca-texto amarelo animado */}
      <div
        style={{
          fontSize: 32,
          fontWeight: 900,
          lineHeight: 1.2,
          color: "#0F172A",
        }}
      >
        <span
          style={{
            backgroundImage:
              "linear-gradient(180deg, transparent 58%, rgba(250, 204, 21, 0.55) 58%)",
            backgroundRepeat: "no-repeat",
            backgroundSize: `${highlightPercent}% 100%`,
            boxDecorationBreak: "clone",
            WebkitBoxDecorationBreak: "clone",
            paddingLeft: 2,
            paddingRight: 2,
          }}
        >
          {headline}
        </span>
      </div>

      {/* Título original da matéria como ancoragem factual */}
      {showOriginalTitle ? (
        <div
          style={{
            marginTop: 8,
            fontSize: 18,
            fontWeight: 500,
            lineHeight: 1.3,
            color: "#64748B",
            display: "-webkit-box",
            WebkitLineClamp: 2,
            WebkitBoxOrient: "vertical",
            overflow: "hidden",
          }}
        >
          “{originalTitle}”
        </div>
      ) : null}
    </div>
  );
};

/**
 * Renderiza o card horizontal compacto fixo no topo após o hero sair de cena.
 *
 * @param props Metadados da notícia e opacidade interpolada.
 */
export const PinnedNewsBanner: React.FC<BaseNewsCardProps> = ({
  sourceName,
  publishedLabel,
  previewImageFile,
  headline,
  opacity,
}) => {
  return (
    <div
      style={{
        position: "absolute",
        top: 108,
        left: 52,
        right: 52,
        zIndex: 25,
        display: "flex",
        flexDirection: "row",
        alignItems: "center",
        gap: 18,
        opacity,
        backgroundColor: "#FFFFFF",
        border: "1px solid rgba(15, 23, 42, 0.12)",
        borderRadius: 20,
        padding: "16px 20px",
        boxShadow: "0 18px 40px rgba(15, 23, 42, 0.14)",
        fontFamily: FONT_STACKS.primary,
        pointerEvents: "none",
      }}
    >
      {previewImageFile ? (
        <Img
          src={staticFile(previewImageFile)}
          style={{
            width: 132,
            height: 132,
            borderRadius: 14,
            objectFit: "cover",
            objectPosition: "50% 20%",
            flexShrink: 0,
            display: "block",
          }}
        />
      ) : null}

      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 6,
          minWidth: 0,
          flex: 1,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <span
            style={{
              width: 10,
              height: 10,
              borderRadius: 999,
              backgroundColor: "#EF4444",
              flexShrink: 0,
            }}
          />
          <span
            style={{
              fontSize: 18,
              fontWeight: 900,
              letterSpacing: 1.2,
              textTransform: "uppercase",
              color: "#475569",
              whiteSpace: "nowrap",
            }}
          >
            {sourceName}
          </span>
          {publishedLabel ? (
            <span
              style={{
                fontSize: 17,
                fontWeight: 600,
                color: "#64748B",
                whiteSpace: "nowrap",
              }}
            >
              {publishedLabel}
            </span>
          ) : null}
        </div>
        <div
          style={{
            fontSize: 30,
            fontWeight: 900,
            lineHeight: 1.18,
            color: "#0F172A",
            display: "-webkit-box",
            WebkitLineClamp: 2,
            WebkitBoxOrient: "vertical",
            overflow: "hidden",
          }}
        >
          {headline}
        </div>
      </div>
    </div>
  );
};
