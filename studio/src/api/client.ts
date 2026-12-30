/**
 * @file Cliente HTTP tipado da Control Plane API para o Studio Web (`studio/`).
 *
 * Usa exclusivamente sessão por cookie `HttpOnly; SameSite=Strict` enviada
 * automaticamente pelo navegador (`credentials: "same-origin"`), sem armazenar
 * nenhum segredo em `localStorage` ou memória acessível via JavaScript.
 */

import type {
  AnalyticsOverview,
  BatchImportResponse,
  CsvPreviewResponse,
  EpisodeAnalytics,
  EpisodeDetail,
  EpisodeItem,
  ImportMetricsPayload,
  LocaleFilter,
  ProductionTrack,
  VeoJobStatusResponse,
  VeoSlotsSummary,
} from "../types";

/** Erro tipado preservando `status`, `code` e mensagem amigável da API. */
export class StudioApiError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "StudioApiError";
    this.status = status;
    this.code = code;
  }
}

/** Executa chamada HTTP autenticada via cookie `HttpOnly` e valida o status. */
async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    let code = `HTTP_${response.status}`;
    let message = `Request failed (${response.status})`;
    try {
      const payload = (await response.json()) as {
        code?: string;
        translation?: string;
        description?: string;
      };
      code = payload.code ?? code;
      message = payload.translation ?? payload.description ?? message;
    } catch {
      // Mantém a mensagem padrão caso a resposta não seja JSON.
    }
    throw new StudioApiError(response.status, code, message);
  }

  return (await response.json()) as T;
}

/** Autentica o operador e grava o cookie `HttpOnly` de sessão (12h). */
export function loginStudio(token: string): Promise<{ authenticated: boolean }> {
  return apiFetch<{ authenticated: boolean }>("/studio/auth/login", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

/** Revoga o cookie `HttpOnly` de sessão no servidor. */
export function logoutStudio(): Promise<{ authenticated: boolean }> {
  return apiFetch<{ authenticated: boolean }>("/studio/auth/logout", {
    method: "POST",
  });
}

/** Verifica se o navegador já possui uma sessão `HttpOnly` ativa. */
export function checkStudioSession(): Promise<{ authenticated: boolean }> {
  return apiFetch<{ authenticated: boolean }>("/studio/auth/me");
}

/** Consulta `GET /analytics/overview` com filtro opcional de idioma. */
export function getAnalyticsOverview(
  locale: LocaleFilter = "all",
  limit = 30
): Promise<AnalyticsOverview> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (locale !== "all") {
    params.set("locale", locale);
  }
  return apiFetch<AnalyticsOverview>(`/analytics/overview?${params.toString()}`);
}

/** Consulta `GET /analytics/episode/{episodeKey}` com análise de retenção. */
export function getEpisodeAnalytics(episodeKey: string): Promise<EpisodeAnalytics> {
  return apiFetch<EpisodeAnalytics>(`/analytics/episode/${episodeKey}`);
}

/** Lista episódios recentes via `GET /episodes` com filtros opcionais. */
export function listEpisodes(
  locale: LocaleFilter = "all",
  status?: string,
  limit = 40
): Promise<EpisodeItem[]> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (locale !== "all") {
    params.set("locale", locale);
  }
  if (status) {
    params.set("status", status);
  }
  return apiFetch<EpisodeItem[]>(`/episodes?${params.toString()}`);
}

/** Re-enfileira um episódio em `FAILED` via `PATCH /episode/{episodeKey}`. */
export function requeueFailedEpisode(episodeKey: string): Promise<EpisodeItem> {
  return apiFetch<EpisodeItem>(`/episode/${episodeKey}`, {
    method: "PATCH",
    body: JSON.stringify({
      action: "REQUEUE",
      reason: "Manual requeue triggered from Studio Web",
      actor: "studio_web",
    }),
  });
}

/** Importa snapshot manual ou CSV (ex.: TikTok Studio) via `POST /analytics/import`. */
export function importPlatformMetrics(
  payload: ImportMetricsPayload
): Promise<{ snapshot_key: string; episode_key: string; platform: string }> {
  return apiFetch<{ snapshot_key: string; episode_key: string; platform: string }>(
    "/analytics/import",
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

/** Envia CSV do TikTok Studio para parse por vídeo e auto-match de episódios. */
export async function previewAnalyticsCsv(
  file: File,
  platform: ImportMetricsPayload["platform"] = "tiktok"
): Promise<CsvPreviewResponse> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("platform", platform);
  const response = await fetch("/analytics/import/csv/preview", {
    method: "POST",
    credentials: "same-origin",
    body: formData,
  });

  if (!response.ok) {
    let code = `HTTP_${response.status}`;
    let message = `Request failed (${response.status})`;
    try {
      const payload = (await response.json()) as {
        code?: string;
        translation?: string;
        description?: string;
      };
      code = payload.code ?? code;
      message = payload.translation ?? payload.description ?? message;
    } catch {
      // Mantém a mensagem padrão caso a resposta não seja JSON.
    }
    throw new StudioApiError(response.status, code, message);
  }

  return (await response.json()) as CsvPreviewResponse;
}

/** Persiste múltiplas linhas de CSV em uma única transação via `POST /analytics/import/batch`. */
export function importPlatformMetricsBatch(
  items: ImportMetricsPayload[]
): Promise<BatchImportResponse> {
  return apiFetch<BatchImportResponse>("/analytics/import/batch", {
    method: "POST",
    body: JSON.stringify({ items }),
  });
}

/** Busca o detalhe completo de um episódio (`script_json` + `veo_shots`). */
export function getEpisodeDetail(episodeKey: string): Promise<EpisodeDetail> {
  return apiFetch<EpisodeDetail>(`/episode/${episodeKey}`);
}

/** Compila prompts Veo 3.1 para um episódio via `POST /episode/{episodeKey}/veo-shots`. */
export function generateEpisodeVeoShots(episodeKey: string): Promise<EpisodeDetail> {
  return apiFetch<EpisodeDetail>(`/episode/${episodeKey}/veo-shots`, {
    method: "POST",
  });
}

/** Envia clipes `.mp4` (multipart) para a fila assíncrona de montagem Veo (`202`). */
export async function assembleVeoEpisode(
  episodeKey: string,
  formData: FormData
): Promise<VeoJobStatusResponse> {
  // Não definir Content-Type manualmente para o navegador incluir o boundary multipart.
  const response = await fetch(`/veo/episode/${episodeKey}/assemble`, {
    method: "POST",
    credentials: "same-origin",
    body: formData,
  });

  if (!response.ok) {
    let code = `HTTP_${response.status}`;
    let message = `Request failed (${response.status})`;
    try {
      const payload = (await response.json()) as {
        code?: string;
        translation?: string;
        description?: string;
      };
      code = payload.code ?? code;
      message = payload.translation ?? payload.description ?? message;
    } catch {
      // Mantém a mensagem padrão caso a resposta não seja JSON.
    }
    throw new StudioApiError(response.status, code, message);
  }

  return (await response.json()) as VeoJobStatusResponse;
}

/** Consulta o status atual da montagem Veo via `GET /veo/episode/{key}/status`. */
export function getVeoJobStatus(episodeKey: string): Promise<VeoJobStatusResponse> {
  return apiFetch<VeoJobStatusResponse>(`/veo/episode/${episodeKey}/status`);
}

/** Reenfileira um job Veo `FAILED` sem reenviar os clipes já salvos em disco. */
export function retryVeoJob(episodeKey: string): Promise<VeoJobStatusResponse> {
  return apiFetch<VeoJobStatusResponse>(`/veo/episode/${episodeKey}/retry`, {
    method: "POST",
  });
}

/** Alterna a trilha visual (`veo_manual` / `remotion_2d`) via `PATCH /episode/{key}`. */
export function setEpisodeProductionTrack(
  episodeKey: string,
  productionTrack: ProductionTrack
): Promise<EpisodeDetail> {
  return apiFetch<EpisodeDetail>(`/episode/${episodeKey}`, {
    method: "PATCH",
    body: JSON.stringify({
      action: "SET_TRACK",
      production_track: productionTrack,
      reason: "Track switched from Studio Web",
      actor: "studio_web",
    }),
  });
}

/** Lista slots persistidos e duração real somada via `GET /veo/episode/{key}/slots`. */
export function getVeoSlots(episodeKey: string): Promise<VeoSlotsSummary> {
  return apiFetch<VeoSlotsSummary>(`/veo/episode/${episodeKey}/slots`);
}

/** Salva ou substitui o clipe MP4 de um slot específico (`PUT .../slots/{shotIndex}`). */
export async function uploadVeoSlot(
  episodeKey: string,
  shotIndex: number,
  file: File
): Promise<VeoSlotsSummary> {
  const formData = new FormData();
  formData.append("clip", file);
  const response = await fetch(`/veo/episode/${episodeKey}/slots/${shotIndex}`, {
    method: "PUT",
    credentials: "same-origin",
    body: formData,
  });

  if (!response.ok) {
    let code = `HTTP_${response.status}`;
    let message = `Request failed (${response.status})`;
    try {
      const payload = (await response.json()) as {
        code?: string;
        translation?: string;
        description?: string;
      };
      code = payload.code ?? code;
      message = payload.translation ?? payload.description ?? message;
    } catch {
      // Mantém a mensagem padrão caso a resposta não seja JSON.
    }
    throw new StudioApiError(response.status, code, message);
  }

  return (await response.json()) as VeoSlotsSummary;
}

/** Remove um slot persistido via `DELETE /veo/episode/{key}/slots/{shotIndex}`. */
export function deleteVeoSlot(
  episodeKey: string,
  shotIndex: number
): Promise<VeoSlotsSummary> {
  return apiFetch<VeoSlotsSummary>(`/veo/episode/${episodeKey}/slots/${shotIndex}`, {
    method: "DELETE",
  });
}

