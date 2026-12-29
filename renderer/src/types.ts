/**
 * @file Contratos de tipagem estrita da engine visual Remotion (`renderer/`).
 *
 * Espelha os contratos Python definidos em `src/ports/visual_port.py` e
 * `src/schemas/script_schema.py`. Todos os timestamps da timeline chegam já
 * convertidos para milissegundos absolutos na linha do tempo do episódio.
 *
 * Mantém exclusivamente definições de tipo (zero estado ou constantes de estilo
 * em runtime, que vivem centralizadas em `theme.ts`).
 */

/** Identificador fixo de cada persona do elenco recorrente. */
export type SpeakerId = "intelectual" | "ira" | "caotico";

/** Emoções permitidas para seleção no Asset Pack 3D (5 expressões por persona). */
export type EmotionId = "neutro" | "falando" | "indignado" | "desprezo" | "chocado";

/** Estados discretos de abertura bucal extraídos do envelope RMS (`60ms`). */
export type MouthState = "closed" | "half" | "open";

/** Enquadramentos suportados pelo compositor vertical 9:16. */
export type CameraShot = "closeup" | "medium" | "split";

/** Efeitos sonoros pontuais suportados pelo roteiro para acionar impacto visual. */
export type SfxId = "vine_boom" | "sigh" | "record_scratch" | "coffee_sip";

/** Janela temporal absoluta (em `ms`) contendo estado de boca e piscada. */
export type MouthKeyframeProp = {
  /** Início absoluto da janela em milissegundos. */
  startMs: number;
  /** Fim absoluto da janela em milissegundos. */
  endMs: number;
  /** Abertura bucal quantizada via DSP RMS. */
  mouthState: MouthState;
  /** Indica se os olhos piscam durante esta janela. */
  isBlinking: boolean;
};

/** Palavra alinhada em tempo absoluto (Groq Whisper pré-mix ou fallback local). */
export type AlignedWordProp = {
  /** Token de texto exibido na legenda karaokê. */
  word: string;
  /** Início absoluto da pronúncia da palavra em milissegundos. */
  startMs: number;
  /** Fim absoluto da pronúncia da palavra em milissegundos. */
  endMs: number;
};

/** Corte visual silencioso para mostrar reação de outro personagem ao final do turno. */
export type ReactionCutawayProp = {
  /** Personagem ouvinte que reage ao turno atual. */
  speaker: SpeakerId;
  /** Expressão facial exibida no corte de reação. */
  emotion: EmotionId;
  /** Duração do corte antes do término do turno (em milissegundos). */
  durationMs: number;
};

/** Turno completo posicionado na linha do tempo absoluta do episódio. */
export type TurnProp = {
  /** Índice sequencial 0-based do turno no roteiro. */
  turnIndex: number;
  /** Personagem falando neste turno. */
  speaker: SpeakerId;
  /** Emoção selecionada para o sprite principal do turno. */
  emotion: EmotionId;
  /** Início absoluto do turno após cálculo determinístico de sobreposições (`ms`). */
  startMs: number;
  /** Término absoluto do turno na timeline do episódio (`ms`). */
  endMs: number;
  /** Enquadramento de câmera deste turno. */
  cameraShot: CameraShot;
  /** Efeito sonoro associado ao turno (dispara micro tremor em impactos). */
  sfx: SfxId | null;
  /** Reação silenciosa opcional nos últimos milissegundos do turno. */
  reactionCutaway: ReactionCutawayProp | null;
  /** Curva discreta de keyframes de boca gerada a partir do WAV isolado. */
  mouthKeyframes: MouthKeyframeProp[];
  /** Palavras deslocadas para o relógio absoluto do episódio para legendagem. */
  words: AlignedWordProp[];
  /** Caminho relativo opcional em `public/` para clipe Veo 3 9:16 do turno. */
  videoClipFile?: string | null;
};

/** Dados do recorte editorial de notícia real exibido no topo da composição. */
export type NewsCardProp = {
  /** Nome legível do veículo (ex.: `TechCrunch`, `G1`, `Kidscreen`). */
  sourceName: string;
  /** Domínio normalizado exibido no cabeçalho do recorte. */
  sourceDomain: string;
  /** Manchete original da matéria para ancoragem factual. */
  originalTitle: string;
  /** Data de publicação já localizada para o idioma do episódio. */
  publishedLabel: string;
  /** Caminho relativo em `public/` para a imagem `og:image`, se disponível. */
  previewImageFile: string | null;
};

/**
 * Payload raiz recebido pelo Remotion via `--props` (`render_props.json`).
 *
 * Declarado como `type` (e não `interface`) para satisfazer a restrição
 * `Record<string, unknown>` exigida pelo componente `<Composition>` do Remotion v4.
 */
export type RenderEpisodeProps = {
  /** Identificador UUID externo do episódio para rastreabilidade. */
  episodeKey: string;
  /** Locale do canal (`pt-BR` ou `en-US`). */
  locale: string;
  /** Manchete editorial exibida nos primeiros 3 segundos (gancho visual). */
  headlineCard: string;
  /** Caminho relativo em `public/` para a trilha masterizada (`-14 LUFS`). */
  masterAudioFile: string;
  /** Metadados do recorte jornalístico real exibido no gancho inicial. */
  newsCard: NewsCardProp | null;
  /** Nomes de exibição do elenco vindos de `config/personas/*.yaml`. */
  speakerDisplayNames: Record<SpeakerId, string> | null;
  /** Quantidade total de frames calculada a partir de `masterDurationMs` e `fps`. */
  durationInFrames: number;
  /** Taxa de quadros da composição (`30` fps padrão). */
  fps: number;
  /** Largura da composição vertical (`1080` px). */
  width: number;
  /** Altura da composição vertical (`1920` px). */
  height: number;
  /** Lista ordenada de turnos sincronizados com o áudio master. */
  turns: TurnProp[];
  /** Caminho relativo opcional em `public/` para vídeo Veo 3 já concatenado (9:16). */
  fullVideoFile?: string | null;
  /** Caminho relativo opcional em `public/` para imagem trio usada em fallback/cutaway. */
  trioSceneImageFile?: string | null;
  /** Número da parte serializada (`1` ou `2`) para selo discreto no topo direito. */
  partNumber?: 1 | 2 | null;
  /** Exibe ou oculta o card editorial de manchete (padrão `true`). */
  showHeadlineCard?: boolean;
  /** Exibe ou oculta as legendas karaokê (padrão `true`). */
  showSubtitles?: boolean;
};

/** Identidade localizada (nome e apelido de bio) exibida no crachá da legenda. */
export type SpeakerBadgeIdentity = {
  /** Nome próprio de cena da persona no idioma do episódio. */
  name: string;
  /** Apelido/estereótipo curto exibido ao lado do nome. */
  nickname: string;
};

/** Tokens visuais associados a uma persona no palco e nas legendas. */
export type SpeakerVisualTheme = {
  /** Cor primária de destaque, barra de progresso e palavra ativa. */
  accent: string;
  /** Cor de brilho/halo projetado no fundo e ao redor do sprite. */
  glow: string;
};

/** Resultado da resolução do turno ativo para um instante `currentMs`. */
export type ActiveTurnResolution = {
  /** Turno em exibição no instante consultado, ou `null` se lista vazia. */
  activeTurn: TurnProp | null;
  /** Turno imediatamente anterior (usado para escolher o ouvinte em modo `split`). */
  previousTurn: TurnProp | null;
};

/** Estado facial instantâneo de um personagem falante em `currentMs`. */
export type MouthVisualState = {
  /** Abertura da boca neste instante. */
  mouthState: MouthState;
  /** Indica se os olhos estão piscando neste instante. */
  isBlinking: boolean;
};

/** Deslocamento em pixels aplicado ao palco durante micro tremor de impacto. */
export type ScreenShakeOffset = {
  /** Deslocamento horizontal em pixels. */
  offsetX: number;
  /** Deslocamento vertical em pixels. */
  offsetY: number;
};

/** Transformação de câmera (zoom + pan horizontal) aplicada ao palco do trio. */
export type CameraTransform = {
  /** Fator de zoom sobre o grupo dos 3 personagens (`1.0` aberto a `1.50` cutaway). */
  scale: number;
  /** Deslocamento horizontal em pixels para enquadrar o falante ou par ativo. */
  panX: number;
  /** Distância horizontal (px locais, antes do `scale`) entre os centros do trio. */
  pitch: number;
};
