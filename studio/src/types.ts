/**
 * @file Contratos de tipagem estrita do Studio Web (`studio/`).
 *
 * Espelha os payloads JSON expostos pela Control Plane API (`/analytics/*` e
 * `/episodes`). Mantém exclusivamente definições de tipo (zero lógica de
 * runtime ou constantes de estilo, que vivem em `theme.ts`).
 */

/** Filtro de idioma suportado pelo painel e pela API. */
export type LocaleFilter = "all" | "pt-BR" | "en-US";

/** Abas principais de navegação do Studio Web. */
export type StudioTab = "overview" | "episode" | "queue" | "import" | "veo";

/** Payload de entrada para `POST /analytics/import` (TikTok / manual / CSV). */
export type ImportMetricsPayload = {
  /** Identificador público UUIDv4 do episódio. */
  episode_key: string;
  /** Plataforma de origem dos dados. */
  platform: "tiktok" | "instagram" | "facebook" | "youtube";
  /** ID externo opcional do vídeo (padrão `manual`). */
  external_video_id?: string;
  /** Link público opcional do vídeo (ex.: TikTok URL) para vínculo automático. */
  external_url?: string;
  /** Total de visualizações. */
  views: number;
  /** Alcance único (quando disponível). */
  reach?: number;
  /** Total de curtidas. */
  likes: number;
  /** Total de comentários. */
  comments: number;
  /** Total de compartilhamentos. */
  shares: number;
  /** Total de salvamentos. */
  saves: number;
  /** Tempo médio assistido em segundos. */
  avg_watch_seconds: number;
  /** Retenção média percentual opcional (`0-500`). */
  avg_view_pct?: number;
  /** Novos seguidores ganhos com o vídeo. */
  subs_gained?: number;
  /** Comentários reais coletados da rede para Grounding Social. */
  top_comments?: string[];
};

/** Origem da sugestão de vínculo automático entre linha do CSV e episódio. */
export type CsvMatchReason = "external_id" | "text_match" | "unmatched";

/** Linha normalizada retornada por `POST /analytics/import/csv/preview`. */
export type CsvPreviewRow = {
  row_index: number;
  video_title: string;
  video_link: string;
  external_video_id: string;
  post_time: string;
  views: number;
  reach: number;
  likes: number;
  comments: number;
  shares: number;
  saves: number;
  avg_watch_seconds: number;
  avg_view_pct: number | null;
  matched_episode_key: string | null;
  matched_episode_headline: string | null;
  matched_episode_locale: string | null;
  match_reason: CsvMatchReason;
  match_confidence: number;
};

/** Resposta de `POST /analytics/import/csv/preview`. */
export type CsvPreviewResponse = {
  filename: string;
  platform: ImportMetricsPayload["platform"];
  is_channel_overview: boolean;
  warning: string | null;
  total_rows: number;
  matched_rows: number;
  unmatched_rows: number;
  rows: CsvPreviewRow[];
};

/** Resposta de `POST /analytics/import/batch`. */
export type BatchImportResponse = {
  imported_count: number;
  snapshots: Array<{
    snapshot_key: string;
    episode_key: string;
    platform: string;
  }>;
};

/** Agregado de métricas de uma plataforma dentro de um idioma. */
export type PlatformAggregate = {
  /** Quantidade de episódios com snapshot nessa rede. */
  episodes_tracked: number;
  /** Visualizações somadas nos snapshots mais recentes. */
  views: number;
  /** Alcance único acumulado (quando fornecido pela rede). */
  reach: number;
  /** Curtidas somadas. */
  likes: number;
  /** Comentários somados. */
  comments: number;
  /** Compartilhamentos somados. */
  shares: number;
  /** Salvamentos somados (Instagram Reels). */
  saves: number;
  /** Novos inscritos atribuídos aos vídeos (YouTube). */
  subs_gained: number;
  /** Porcentagem média de visualização entre episódios com retenção > 0. */
  avg_view_pct: number;
};

/** Snapshot mais recente de seguidores e demografia de um canal. */
export type AudienceChannel = {
  /** Idioma do canal (`pt-BR` ou `en-US`). */
  locale: string;
  /** Plataforma social (`youtube`, `instagram`, `facebook`). */
  platform: string;
  /** Total atual de seguidores/inscritos. */
  followers_count: number;
  /** Distribuição de audiência por código de país. */
  country_breakdown: Record<string, number>;
  /** Distribuição de audiência por faixa etária e gênero. */
  age_gender_breakdown: Record<string, number>;
  /** Timestamp ISO-8601 da última captura. */
  captured_at: string;
};

/** Resumo de desempenho de um episódio dentro do ranking geral. */
export type TopEpisodeRow = {
  /** Identificador público UUIDv4 do episódio. */
  episode_key: string;
  /** Idioma do episódio. */
  locale: string;
  /** Manchete curta exibida no card do vídeo. */
  headline_card: string | null;
  /** Soma de views entre todas as plataformas capturadas. */
  total_views: number;
  /** Métricas individuais por plataforma. */
  by_platform: Record<
    string,
    {
      views: number;
      likes: number;
      comments: number;
      shares: number;
      saves: number;
      avg_view_pct: number;
    }
  >;
};

/** Resposta completa de `GET /analytics/overview`. */
export type AnalyticsOverview = {
  /** Filtro de idioma aplicado (ou `null` para todos). */
  locale_filter: string | null;
  /** Quantidade de episódios `PUBLISHED` avaliados. */
  published_episodes_analyzed: number;
  /** Totais agrupados por `locale -> platform`. */
  by_locale_platform: Record<string, Record<string, PlatformAggregate>>;
  /** Lista de canais com seguidores e demografia mais recentes. */
  audience: AudienceChannel[];
  /** Ranking dos episódios com maior volume de views. */
  top_episodes: TopEpisodeRow[];
};

/** Retenção calculada para um turno específico do roteiro. */
export type TurnRetentionPoint = {
  /** Índice 0-based do turno no roteiro. */
  turn_index: number;
  /** Identificador da persona (`intelectual`, `ira`, `caotico`). */
  speaker: string;
  /** Emoção utilizada na síntese e animação do turno. */
  emotion: string;
  /** Texto falado no turno. */
  text: string;
  /** Início do turno em segundos. */
  start_s: number;
  /** Fim do turno em segundos. */
  end_s: number;
  /** Porcentagem de audiência assistindo no início do turno. */
  start_watch_pct: number;
  /** Porcentagem de audiência assistindo ao fim do turno. */
  end_watch_pct: number;
  /** Queda percentual sofrida durante o turno (`start - end`). */
  drop_pct: number;
  /** Desempenho relativo médio comparado a vídeos de duração similar. */
  relative_performance: number;
};

/** Snapshot detalhado de uma plataforma em `GET /analytics/episode/{key}`. */
export type EpisodePlatformSnapshot = {
  /** Plataforma social. */
  platform: string;
  /** ID externo do vídeo na rede. */
  external_video_id: string;
  /** Visualizações acumuladas. */
  views: number;
  /** Alcance único. */
  reach: number;
  /** Curtidas acumuladas. */
  likes: number;
  /** Contagem de comentários. */
  comments: number;
  /** Compartilhamentos acumulados. */
  shares: number;
  /** Salvamentos acumulados. */
  saves: number;
  /** Tempo médio assistido em milissegundos. */
  avg_watch_ms: number;
  /** Porcentagem média assistida do vídeo. */
  avg_view_pct: number;
  /** Inscritos ganhos. */
  subs_gained: number;
  /** Quantidade de pontos na curva de retenção. */
  curve_points: number;
  /** Origens de tráfego (ex.: `SHORTS`, `YT_SEARCH`). */
  traffic_sources: Record<string, number>;
  /** Comentários reais mais relevantes para Grounding Social. */
  top_comments: string[];
  /** Timestamp ISO-8601 da captura. */
  captured_at: string;
};

/** Diagnóstico de curva de retenção cruzada com a timeline de turnos. */
export type RetentionAnalysis = {
  /** Indica se já existe curva de retenção populada pela API. */
  has_curve: boolean;
  /** Plataforma de origem da curva (ex.: `youtube`). */
  source_platform: string | null;
  /** Duração total somada dos turnos em milissegundos. */
  total_duration_ms: number;
  /** Porcentagem retida nos primeiros 3 segundos (Hook Hold). */
  hook_hold_3s_pct: number | null;
  /** Retenção aos 25% do vídeo. */
  retention_25_pct: number | null;
  /** Retenção aos 50% do vídeo. */
  retention_50_pct: number | null;
  /** Retenção aos 75% do vídeo. */
  retention_75_pct: number | null;
  /** Retenção ao final (~98%) do vídeo. */
  retention_end_pct: number | null;
  /** Turno responsável pela maior queda percentual positiva. */
  biggest_dropoff_turn: TurnRetentionPoint | null;
  /** Série completa de retenção turno a turno. */
  turn_retention: TurnRetentionPoint[];
  /** Classificação objetiva (`pending_data`, `hook_weak`, `sharp_turn_dropoff`, etc.). */
  diagnosis: string;
};

/** Resposta completa de `GET /analytics/episode/{episode_key}`. */
export type EpisodeAnalytics = {
  /** Identificador público UUIDv4 do episódio. */
  episode_key: string;
  /** Idioma do episódio. */
  locale: string;
  /** Manchete exibida no card superior. */
  headline_card: string | null;
  /** Título otimizado para YouTube Shorts (se definido no roteiro). */
  youtube_title: string | null;
  /** Snapshots mais recentes indexados por plataforma. */
  platforms: Record<string, EpisodePlatformSnapshot>;
  /** Análise de retenção cruzada com os turnos. */
  retention_analysis: RetentionAnalysis;
};

/** Registro de publicação de um episódio em uma rede social. */
export type EpisodePublicationItem = {
  /** Plataforma alvo (`youtube`, `instagram`, `facebook`, `tiktok`). */
  platform: string;
  /** Estado da publicação (`PENDING`, `PUBLISHED`, `FAILED`). */
  status: string;
  /** Link público do vídeo quando publicado. */
  external_url: string | null;
  /** Último erro registrado em caso de falha. */
  last_error: string | null;
};

/** Resumo operacional de um episódio retornado por `GET /episodes`. */
export type EpisodeItem = {
  /** Identificador público UUIDv4 do episódio. */
  episode_key: string;
  /** Idioma do episódio. */
  locale: string;
  /** Estado atual na máquina de estados (`SCRIPTED`, `PUBLISHED`, `FAILED`, etc.). */
  status: string;
  /** Manchete curta do episódio. */
  headline_card: string | null;
  /** Versão do prompt utilizada na geração (ex.: `writers_room_v4.4`). */
  prompt_version: string | null;
  /** Motor visual utilizado na renderização. */
  visual_renderer: string | null;
  /** Número de tentativas de processamento já consumidas. */
  attempts: number;
  /** Última mensagem de erro (quando houver falha). */
  last_error: string | null;
  /** Custo acumulado FinOps em dólares. */
  total_cost_usd: number;
  /** Timestamp ISO-8601 da última atualização. */
  updated_at: string;
  /** Publicações multi-plataforma associadas ao episódio. */
  publications?: EpisodePublicationItem[];
};

/** Tomada cinematográfica 9:16 gerada pelo compilador Veo 3. */
export type VeoShotItem = {
  /** Índice sequencial da tomada (0-based). */
  shot_index: number;
  /** Índice do turno correspondente no roteiro. */
  turn_index: number;
  /** Persona principal que fala na tomada. */
  speaker: string;
  /** Duração estimada do clipe em segundos. */
  duration_seconds: number;
  /** Proporção alvo (`9:16`). */
  aspect_ratio: string;
  /** Tipo de corte/transição planejado para a tomada. */
  transition_type: string;
  /** Ordem de prioridade dos `Ingredients` no Google Flow (`[falante, ouvinte]`). */
  reference_ingredients: string[];
  /** Descrição curta do cenário físico contínuo. */
  scene_setting: string;
  /** Ação física principal da tomada. */
  physical_action: string;
  /** Fala exata esperada do falante. */
  spoken_dialogue: string;
  /** Prompt final pronto para colar no Google Flow / Veo 3.1. */
  veo_prompt: string;
};

/** Estrutura relevante do campo `script_json` consumida pelo Veo Studio. */
export type EpisodeScriptData = {
  /** Manchete curta exibida no card superior opcional. */
  headline_card?: string;
  /** Preset/clima musical sugerido para BGM royalty-free. */
  bgm_mood?: string;
  /** Modo narrativo (`shared_location` ou `parallel_worlds`). */
  narrative_mode?: string | null;
  /** Número da parte serializada (`1`, `2` ou `null` sem selo). */
  part_number?: 1 | 2 | null;
  /** Gancho de suspense para a Parte 2. */
  cliffhanger_hook?: string | null;
  /** Lista de tomadas Veo 3 compiladas para o episódio. */
  veo_shots?: VeoShotItem[];
/** Prompt do cenário vazio 9:16 (Ingrediente 3 no Google Flow). */
  veo_location_prompt?: string | null;
};

/** Detalhe completo de um episódio retornado por `GET /episode/{key}` ou `/veo-shots`. */
export type EpisodeDetail = EpisodeItem & {
  /** Humor de trilha sonora associado ao episódio. */
  bgm_mood: string | null;
  /** Caminho local do MP4 renderizado (quando disponível). */
  render_path: string | null;
  /** Roteiro validado contendo `veo_shots` (quando gerado). */
  script_json: EpisodeScriptData | null;
};

/** Resposta de `POST /veo/episode/{episodeKey}/assemble`. */
export type VeoAssembleResponse = {
  /** Episódio atualizado após montagem e transição de status. */
  episode: EpisodeDetail;
  /** Caminho salvo do `final.mp4` no servidor. */
  video_path: string;
  /** Duração total final em milissegundos. */
  duration_ms: number;
  /** Indica se atingiu a trava de 60s+ para monetização no TikTok. */
  tiktok_monetizable: boolean;
  /** Quantidade de clipes concatenados. */
  clips_count: number;
  /** Provedor ASR usado no alinhamento das legendas. */
  asr_provider: string;
  /** URL relativa de streaming/download do vídeo final. */
  preview_url: string;
};

/** Estado da fila assíncrona de montagem Veo no worker. */
export type VeoJobStatus = "IDLE" | "QUEUED" | "PROCESSING" | "DONE" | "FAILED";

/** Trilha de produção visual selecionada na aprovação do roteiro. */
export type ProductionTrack = "veo_manual" | "remotion_2d";

/** Metadados de um clipe MP4 persistido por slot em `veo_slots/`. */
export type VeoSlotItem = {
  /** Índice 0-based do shot/turno correspondente. */
  shot_index: number;
  /** Nome original do arquivo enviado pelo operador. */
  original_filename: string;
  /** Tamanho do arquivo em bytes. */
  size_bytes: number;
  /** Duração real medida em ms (ou `null` se não pôde ser lida). */
  duration_ms: number | null;
  /** Timestamp ISO-8601 do último upload deste slot. */
  uploaded_at: string | null;
  /** URL relativa para preview inline do clipe persistido. */
  preview_url: string;
};

/** Resumo de preenchimento e duração real dos slots Veo do episódio. */
export type VeoSlotsSummary = {
  /** Identificador público UUIDv4 do episódio. */
  episode_key: string;
  /** Quantidade esperada de shots segundo o roteiro. */
  expected_shots: number;
  /** Quantidade de slots já enviados e presentes em disco. */
  uploaded_count: number;
  /** Soma das durações reais conhecidas em ms. */
  total_duration_ms: number;
  /** Indica se a duração somada atinge >= 60s (monetização TikTok). */
  tiktok_monetizable: boolean;
  /** Índices 0-based ainda sem clipe enviado. */
  missing_shot_indices: number[];
  /** Slots presentes em disco ordenados por `shot_index`. */
  slots: VeoSlotItem[];
};

/** Resposta de `POST /veo/episode/{key}/assemble` e `GET /veo/episode/{key}/status`. */
export type VeoJobStatusResponse = {
  /** ID curto do job na fila (ausente quando `IDLE`). */
  job_id?: string | null;
  /** Identificador público UUIDv4 do episódio. */
  episode_key: string;
  /** Estado atual do processamento em background. */
  status: VeoJobStatus;
  /** Quantidade de clipes enviados no job. */
  clips_count?: number;
  /** Resultado final quando `status === "DONE"`. */
  result: VeoAssembleResponse | null;
  /** Mensagem de erro quando `status === "FAILED"`. */
  error: string | null;
  /** URL relativa para polling de status (retornada em `202 Accepted`). */
  status_url?: string;
};