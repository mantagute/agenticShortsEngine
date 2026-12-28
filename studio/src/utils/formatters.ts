/**
 * @file Funções puras de formatação numérica, temporal e agregação para a UI.
 *
 * Isola regras de apresentação fora dos componentes React para manter renderização
 * previsível e fácil de testar.
 */

import type { AnalyticsOverview } from "../types";

/** Formata inteiros grandes de forma legível (`1234` -> `1,234`). */
export function formatInt(value: number): string {
  return Math.round(value).toLocaleString("en-US");
}

/** Formata porcentagens com 1 casa decimal (`null` -> `—`). */
export function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  return `${value.toFixed(1)}%`;
}

/** Formata valores em dólar (`0.012` -> `$0.0120`). */
export function formatUsd(value: number): string {
  return `$${value.toFixed(4)}`;
}

/** Formata timestamp ISO em data/hora curta no fuso local do navegador. */
export function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleString("en-US", {
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Soma KPIs consolidados entre todos os idiomas e plataformas do overview. */
export function computeOverviewTotals(overview: AnalyticsOverview): {
  views: number;
  likes: number;
  comments: number;
  sharesAndSaves: number;
  followers: number;
  avgRetentionPct: number | null;
} {
  let views = 0;
  let likes = 0;
  let comments = 0;
  let sharesAndSaves = 0;
  let retSum = 0;
  let retCount = 0;

  for (const platforms of Object.values(overview.by_locale_platform)) {
    for (const stats of Object.values(platforms)) {
      views += stats.views;
      likes += stats.likes;
      comments += stats.comments;
      sharesAndSaves += stats.shares + stats.saves;
      if (stats.avg_view_pct > 0) {
        retSum += stats.avg_view_pct;
        retCount += 1;
      }
    }
  }

  const followers = overview.audience.reduce(
    (acc, item) => acc + item.followers_count,
    0
  );

  return {
    views,
    likes,
    comments,
    sharesAndSaves,
    followers,
    avgRetentionPct: retCount > 0 ? retSum / retCount : null,
  };
}

/** Constrói série comparativa por plataforma para o gráfico de barras. */
export function buildPlatformChartRows(overview: AnalyticsOverview): Array<{
  platform: string;
  views: number;
  likes: number;
  comments: number;
  shares: number;
  saves: number;
}> {
  const buckets = new Map<
    string,
    { platform: string; views: number; likes: number; comments: number; shares: number; saves: number }
  >();

  for (const platforms of Object.values(overview.by_locale_platform)) {
    for (const [platform, stats] of Object.entries(platforms)) {
      const current = buckets.get(platform) ?? {
        platform: platform.toUpperCase(),
        views: 0,
        likes: 0,
        comments: 0,
        shares: 0,
        saves: 0,
      };
      current.views += stats.views;
      current.likes += stats.likes;
      current.comments += stats.comments;
      current.shares += stats.shares;
      current.saves += stats.saves;
      buckets.set(platform, current);
    }
  }

  return Array.from(buckets.values()).sort((a, b) => b.views - a.views);
}