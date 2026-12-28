/**
 * @file Tokens centralizados de paleta e rótulos visuais do Studio Web (`studio/`).
 *
 * Mantém cores de plataformas, personas, diagnósticos e estados da máquina
 * de episódios em um único lugar, evitando strings de estilo espalhadas pelos
 * componentes React.
 */

/** Paleta de superfície, texto e destaque usada em todo o Studio Web (dark mode). */
export const STUDIO_COLORS = {
  bg: "#090d16",
  surface: "#111827",
  surfaceAlt: "#172033",
  border: "#233046",
  text: "#f1f5f9",
  muted: "#94a3b8",
  accent: "#38bdf8",
  success: "#22c55e",
  warning: "#f59e0b",
  danger: "#ef4444",
} as const;

/** Cor e rótulo exibidos para cada plataforma social. */
export const PLATFORM_META: Record<string, { label: string; color: string }> = {
  youtube: { label: "YouTube", color: "#ef4444" },
  instagram: { label: "Instagram", color: "#e879f9" },
  facebook: { label: "Facebook", color: "#3b82f6" },
  tiktok: { label: "TikTok", color: "#2dd4bf" },
};

/** Cor associada a cada persona do elenco na timeline de retenção. */
export const SPEAKER_COLORS: Record<string, string> = {
  intelectual: "#38bdf8",
  ira: "#f97316",
  caotico: "#a855f7",
};

/** Rótulo e cor semântica dos diagnósticos retornados pelo `RetentionAnalyzer`. */
export const DIAGNOSIS_META: Record<string, { label: string; color: string }> = {
  strong_retention: { label: "Strong Retention", color: "#22c55e" },
  moderate_retention: { label: "Moderate Retention", color: "#38bdf8" },
  sharp_turn_dropoff: { label: "Sharp Turn Drop-off", color: "#f59e0b" },
  hook_weak: { label: "Weak Hook (0-3s)", color: "#ef4444" },
  pending_data: { label: "Pending Curve Data", color: "#94a3b8" },
};

/** Cor semântica para cada estado da máquina de episódios. */
export const STATUS_COLORS: Record<string, string> = {
  PUBLISHED: "#22c55e",
  AWAITING_APPROVAL: "#f59e0b",
  SCRIPTED: "#38bdf8",
  SCRIPT_APPROVED: "#60a5fa",
  AUDIO_READY: "#818cf8",
  VISUALS_READY: "#a78bfa",
  RENDERED: "#c084fc",
  IDEA_FETCHED: "#94a3b8",
  REJECTED: "#64748b",
  FAILED: "#ef4444",
};