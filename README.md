# Agentic Shorts Engine (v0.1)

Pipeline agêntico multi-canal, **free-first com cadeias de fallback**, para geração automatizada de vídeos curtos verticais (YouTube Shorts, Instagram Reels e TikTok) no formato de **mesa de debate satírica**, com adaptação cultural nativa para **PT-BR** e **EN (US)**.

* **Meta de operação:** **4 vídeos/dia** (2 PT-BR + 2 EN-US), com rampa controlada (`1+1/dia` → `2+2/dia`).
* **Custo alvo:** **US\$ 0–15/mês** (operável em **US\$ 0** no tier gratuito + processamento local/Oracle Free Tier).

---

## 1. Tese de Produto & Elenco

O objetivo não é gerar conteúdo genérico de IA (*AI slop*), mas operar um **elenco recorrente de personagens originais** reagindo a *trending topics* diários.

Cada personagem é construído em **3 camadas** (definidas via `persona.yaml`):

1. **Chassi de Camaradagem:** Arquétipos complementares que se provocam, mas mantêm dinâmica de grupo/resenha (retenção e comunidade).
2. **Lente Intelectual:** Visão de mundo e fundamento próprio para que o debate tenha substância além do humor.
3. **Falha Dominante (Pecado):** Viés cognitivo e ponto cego explícito que gera atrito, hipocrisia e comentários.

### Elenco Inicial (v0 — Trio)

| ID | Arquétipo (PT-BR) | Adaptação (EN / US) | Falha Dominante | Visual Base (3D Pixar) |
| :--- | :--- | :--- | :--- | :--- |
| `intelectual` | Faria Limer / Pseudo-Intelectual | Tech Bro / Wall Street | **Soberba & Cinismo** | Colete puffer, óculos de armação grossa, copo de café caro, expressão de desprezo. |
| `ira` | Indignado Profissional / Militante | Twitter Activist / Doomer | **Ira** | Camiseta vermelha, olheiras, dedo em riste, expressão de revolta constante. |
| `caotico` | Brasileiro Médio / Sobrevivente | Gen-Z Doomscroller | **Preguiça & Hype** | Moletom largo/camiseta amassada, fone no pescoço, humor absurdo e prático. |

### Estrutura do Episódio (45–55s | 120–160 palavras | 6–10 turnos | 15–22 palavras/turno)

* **0s–3s (Hook + Card de Contexto):** Entrada no meio do conflito com a frase mais provocativa do episódio + card visual da manchete/tweet para contextualizar a briga imediatamente.
* **3s–45s (Escalada):** Troca rápida de falas expondo a hipocrisia dos personagens sobre a pauta do dia, com sobreposições de áudio (`interrupt_prev_ms`) e cortes curtos de reação (`reaction_cutaway`).
* **45s–55s (Corte Seco):** Encerramento sem moral da história, no pico de uma contradição ou interrupção, induzindo comentários.

### Memória Anti-Fadiga

Além da deduplicação semântica de notícias via embeddings, o banco mantém uma tabela `episode_memory` com os ganchos, bordões e ângulos dos últimos **10–15 episódios**. O roteirista recebe automaticamente um bloco **"Não Repetir"** (evitando que o personagem repita a mesma piada todo dia) e pode usar um campo opcional de **callback** para criar continuidade e piadas internas recorrentes.

---

## 2. Direção Visual (3D Híbrido Free-First)

Para atingir alta retenção no feed sem o custo proibitivo de vídeo generativo completo (*Text/Image-to-Video*):

* **Asset Pack Fixo (Consistência Travada):** Retratos em estilo **3D estilizado (pegada Pixar)** sobre fundos fotográficos reais desfocados (café, mesa de bar, estúdio), com **5 expressões base** (`neutro`, `falando`, `indignado`, `desprezo`, `chocado`) × **3 estados de boca** (`fechada`, `meio_aberta`, `aberta`). Enquadramento, iluminação e altura da linha dos olhos são travados entre variações para evitar "pulos" nos cortes secos.
* **`VisualRenderer` Plugável (Fallback por episódio inteiro):**
  * **Tier 1 (Opcional — GPU local ou cota gratuita):** Modelos leves de *Audio-to-LipSync* (LivePortrait / MuseTalk) aplicados **apenas no falante ativo**, usando loops ociosos de 3s pré-renderizados e cacheados (piscada, revirar de olhos, respiração) para os ouvintes.
  * **Tier 2 (Base garantida US\$ 0 na v0):** **Sprite 3D Reativo ("PNGTuber 3D")** em FFmpeg/OpenCV guiado pelo envelope RMS do áudio (~60ms por quadro) + piscada automática + leve *squash-and-stretch* / tremor na fala indignada.
* **Montagem e Ritmo:** Card de manchete nos 0–3s (Pillow ou HTML→PNG), `reaction_cutaway` silencioso (0,6–0,8s), zoom suave (*Ken Burns*) e legendas dinâmicas `.ass` **coloridas por personagem** renderizadas via **FFmpeg** em **1080×1920 (9:16)**.

---

## 3. Arquitetura Técnica & Resiliência

O pipeline opera como uma **máquina de estados idempotente** persistida em SQLite, separando chamadas de API (*I/O-bound*) da renderização (*CPU-bound*) e isolando falhas via `ProviderChain`.

```text
[Fontes: Trends / News / Reddit / RSS]
                  │
                  ▼
    [Agente Curador + fastembed Dedup] ──► Ancoragem Factual (source_urls, max_age_hours)
                  │                        Filtros: brand_safety, friction_score, global_appeal
                  ▼
         [TopicBrief Agnóstico]
           ├──► Branch PT-BR (LocaleConfig BR)
           └──► Branch EN-US (LocaleConfig US)
                  │
                  ▼
    [Sala de Roteiro (3 Passos)] ──► Beat Sheet ─► Draft ─► Crítico/Punch-Up (Pydantic)
                  │
                  ▼
    [HITL Estágio 1: Aprovação de Roteiro] ──► Bot Telegram (configurável, < US$ 0,01)
                  │
                  ▼
    [Áudio por Turno + Alinhamento PRÉ-MIX] ──► Trim, Whisper por turno, Offsets .ass, -14 LUFS
                  │
                  ▼
    [VisualRenderer + Montagem FFmpeg] ──► Lip-Sync ou Sprite 3D Reativo ─► MP4 1080x1920 (9:16)
                  │
                  ▼
    [HITL Estágio 2: Aprovação Final + FinOps] ──► Bot Telegram (1 clique) ─► [YouTube Data API v3]
                  │
                  ▼
    [Job Semanal de Métricas] ──► views / retenção / comentários ─► Retroalimenta Curador
```

### Máquina de Estados Idempotente (SQLite em WAL Mode)

* **Estados do Episódio:**
  `IDEA_FETCHED` → `SCRIPTED` → `SCRIPT_APPROVED` → `AUDIO_READY` → `VISUALS_READY` → `RENDERED` → `AWAITING_APPROVAL` → `PUBLISHED`
  *(além de `REJECTED` e `FAILED` com retomada a partir do último asset válido salvo)*.
* **Concorrência e Rastreabilidade:**
  * SQLite configurado com `PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;` para acesso simultâneo seguro entre workers de Cron e o bot do Telegram.
  * Colunas operacionais: `attempts`, `max_attempts`, `last_error`, `lease_until` (trava para um Cron não atropelar outro durante renderização), `prompt_version`, `persona_hash` e `model_id`.
* **Assets Endereçados por Hash de Conteúdo:**
  Arquivos salvos como `episodes/{episode_id}/turns/{idx:02d}_{speaker}_{hash}.wav` (hash de `speaker + emotion + text + voice_id`). Se uma fala for editada na revisão, apenas aquele turno é re-sintetizado e re-renderizado.

### Engenharia de Áudio (Ordem Crítica para Não Corromper Legendas)

Aplicar `interrupt_prev_ms` antes de rodar o Whisper corrompe os timestamps na sobreposição de vozes. O pipeline segue obrigatoriamente esta ordem:

1. **TTS por turno** (Edge-TTS com perfil acústico de `rate`/`pitch` por persona/emoção).
2. **Trim de silêncio** (>140ms) e normalização individual de cada turno.
3. **Alinhamento palavra-a-palavra** (Groq Whisper / `faster-whisper`) **em cada turno isolado ANTES de mixar**.
4. **Cálculo determinístico dos offsets** da timeline (`start_ms[i] = end_ms[i-1] - interrupt_prev_ms[i]`) e deslocamento dos timestamps de cada turno para montar o `.ass` **colorido por personagem** e os pontos exatos de corte no FFmpeg.
5. **Mixagem:** *ducking* da trilha BGM (`-22 dB` sob a voz) + limitador de picos nos SFX (`vine_boom`, suspiro, corte).
6. **Master final:** `-14 LUFS` integrados com *true peak* em `-1 dBTP`.

---

## 4. Stack Free-First & Cadeia de Fallback (`ProviderChain`)

| Camada | Primário (Grátis) | Fallback 1 (Grátis) | Fallback 2 (Local / Infinito) | Granularidade do Fallback |
| :--- | :--- | :--- | :--- | :--- |
| **LLM (Curador + Roteiro)** | Gemini Flash (AI Studio free tier) | Groq (`llama-3.3-70b` / Qwen free) | OpenRouter `:free` / Mistral free | Por chamada |
| **Embeddings (Dedup)** | `fastembed` / MiniLM local (CPU, ~120MB RAM) | Gemini Embedding free | TF-IDF + fuzzy match local | Por chamada |
| **Ingestão de Pautas** | Google Trends RSS + Google News RSS | Reddit `.json` / RSS | Feeds RSS diretos (G1, UOL, Verge, TechCrunch, HN) | Por fonte (degradação parcial) |
| **TTS (Vozes)** | Edge-TTS (`rate`/`pitch` por emoção) | Kokoro-82M (local CPU) | Piper TTS (local CPU, PT-BR/EN) | **Por episódio/personagem** ⚠️ |
| **Alinhamento (`.ass`)** | Groq Whisper (`whisper-large-v3-turbo`) | `faster-whisper` local (`small`/`base` int8 CPU) | Alinhamento proporcional por duração | Por turno |
| **Visual / Animação** | Lip-Sync leve (GPU local ou cota gratuita) | **Sprite 3D Reativo ("PNGTuber 3D")** no FFmpeg | — | **Por episódio inteiro** ⚠️ |
| **Infra & Storage** | Oracle Cloud Free Tier (ARM 4 vCPU / 24GB RAM) ou máquina local | Cloudflare R2 Free Tier (10 GB, sem taxa de egresso) | Disco local com limpeza pós-publicação | — |
| **HITL & Distribuição** | Telegram Bot API (grátis) | YouTube Data API v3 (grátis, 10k units/dia por projeto GCP) | — | — |

### Regras de Ouro do `ProviderChain` & FinOps

1. **Consistência de voz e visual:** Nunca trocar de provedor de TTS ou de `VisualRenderer` *no meio* de um episódio. Se falhar no turno 4, a troca vale para o episódio/personagem inteiro (evitando mudança de timbre ou estética na mesma cena).
2. **Circuit Breaker (`provider_health`):** Todo erro `429` ou `5xx` é registrado no SQLite. Após 3 falhas seguidas ou estouro de cota diária, o provedor recebe `cooldown_until` (ex.: +15 min ou até 00:00 UTC), roteando os próximos jobs direto para o Fallback 1.
3. **Disjuntor de Orçamento (`budget_ledger`):** Verificado **antes** de qualquer chamada potencialmente paga; se o teto diário/mensal for atingido, o pipeline trava automaticamente para impedir loops de retry caros.

---

## 5. Contratos de Dados (Pydantic & SQLite)

### Contrato `TopicBrief` (Curador → Roteiristas)

Exige ancoragem factual e frescor para evitar sátira de boato ou assunto morto:

```json
{
  "topic_id": "top_20261209_01",
  "title": "Empresa anuncia substituição de júniores por agentes de IA até 2027",
  "summary": "CEO afirmou em entrevista que não contratará devs júniores no próximo ano.",
  "source_urls": [
    "https://exemplo.com/noticia-1",
    "https://exemplo.com/noticia-2"
  ],
  "verified_facts": [
    "Declaração dada em conferência em 08/12/2026.",
    "Corte previsto para novas vagas de entrada a partir de Q1."
  ],
  "published_at": "2026-12-08T18:30:00Z",
  "max_age_hours": 36,
  "brand_safety_score": 0.92,
  "friction_score": 0.88,
  "global_appeal": true
}
```

### Contrato `EpisodeScript` / `Turn`

Validadores Pydantic travam ritmo de Shorts (`120 <= total_words <= 160`, `max_words_per_turn <= 22`, `estimated_duration_s` entre `42` e `58`):

```json
{
  "episode_id": "ep_001",
  "locale": "pt-BR",
  "headline_card": "Empresa zera vagas júnior por causa de IA",
  "bgm_mood": "tense_comedic",
  "turns": [
    {
      "index": 0,
      "speaker": "intelectual",
      "emotion": "desprezo",
      "tts_style": "esnobe, calmo, condescendente",
      "text": "É fascinante ver a massa em pânico com algo que só substitui mediocridade.",
      "interrupt_prev_ms": 0,
      "camera_shot": "closeup",
      "reaction_cutaway": {
        "speaker": "ira",
        "emotion": "indignado",
        "duration_ms": 650
      },
      "sfx": null
    },
    {
      "index": 1,
      "speaker": "ira",
      "emotion": "indignado",
      "tts_style": "revoltado, acelerado, incisivo",
      "text": "Fala isso porque você não paga boleto nem foi cortado em reestruturação, né irmão?!",
      "interrupt_prev_ms": 180,
      "camera_shot": "closeup",
      "reaction_cutaway": null,
      "sfx": "vine_boom"
    }
  ]
}
```

### Tabelas SQLite Principais

* `episodes`: estado atual, `locale`, `topic_id`, `lease_until`, `attempts`, `max_attempts`, `last_error`, `prompt_version`, `persona_hash`, `model_id`, `youtube_video_id`.
* `turn_assets`: `episode_id`, `turn_index`, `content_hash`, `audio_path`, `alignment_json`, `visual_path`, `duration_ms`.
* `provider_health`: `provider_name`, `capability`, `consecutive_failures`, `cooldown_until`, `last_error`.
* `budget_ledger`: registro pré/pós chamada de tokens, caracteres TTS e custo estimado (US\$) por episódio e por dia.
* `episode_memory`: `locale`, `episode_id`, `hook_text`, `catchphrases_used`, `created_at`.
* `metrics_snapshots`: `episode_id`, `youtube_video_id`, `captured_at`, `views`, `average_view_percentage`, `comment_count`.

---

## 6. Cadência, HITL e Distribuição

* **Cadência e Rampa:**
  * **Semanas 1–2 (Aquecimento e Calibração):** **1 PT-BR + 1 EN-US/dia** para validar retenção, humor e aquecer contas novas/reativadas longe de filtros anti-spam.
  * **Semana 3+ (Escala):** **4 vídeos/dia** (**2 PT-BR + 2 EN-US/dia**, ex.: 12h e 19h no fuso de cada público), sempre com *jitter* aleatório nos horários de publicação.
* **Isolamento de Canais e Cota YouTube:**
  * Canais 100% separados por idioma (nunca misturar PT-BR e EN-US no mesmo canal).
  * **1 projeto GCP por idioma:** cada projeto possui **10.000 unidades/dia gratuitas**. Como 1 upload (`videos.insert`) consome 1.600 unidades, 2 projetos entregam **20.000 unidades/dia** grátis (4 uploads = 6.400 unidades/dia no total, com folga para métricas e retentativas).
* **HITL em 2 Estágios (`hitl_mode: script_and_video | video_only | auto`):**
  * **Estágio 1 (Roteiro):** o Telegram envia o roteiro antes do áudio/vídeo para aprovar, editar ou regenerar em segundos (custo < US\$ 0,01).
  * **Estágio 2 (Vídeo + FinOps):** após renderizar, o bot envia o `.mp4` final + custo discriminado por episódio para aprovação em 1 clique.
* **Auditoria da YouTube Data API v3:**
  Projetos GCP não auditados têm uploads via API travados como `private` por padrão. O pedido de auditoria deve ser aberto já na **Semana 1**; enquanto não sai, a v0 opera com upload automático em `private`/`unlisted` e publicação em 1 toque pelo YouTube Studio.
* **Higiene de Plataforma & Loop de Feedback:**
  Marcar declaração de conteúdo alterado/sintético quando aplicável, rotacionar fundos/BGM e rodar um job semanal puxando `views`, `averageViewPercentage` e `commentCount` para retroalimentar o Curador e o Diretor com os ganchos vencedores.

---

## 7. Estrutura Sugerida do Repositório

```text
agentic-shorts-engine/
├── config/
│   ├── settings.yaml             # Cadência, hitl_mode, tetos FinOps e cadeias de fallback
│   ├── locales/
│   │   ├── pt_br.yaml            # Referências culturais, vozes e canais BR
│   │   └── en_us.yaml            # Referências culturais, vozes e canais US
│   └── personas/
│       ├── intelectual.yaml
│       ├── ira.yaml
│       └── caotico.yaml
├── assets/
│   ├── sprites_3d/               # 5 expressões x 3 estados de boca (enquadramento travado)
│   ├── backgrounds/              # Fundos fotográficos desfocados rotativos
│   ├── sfx/                      # Efeitos sonoros pontuais
│   └── bgm/                      # Trilhas de fundo rotativas
├── src/
│   ├── providers/                # ProviderChain, Circuit Breaker e abstrações
│   │   ├── router.py
│   │   ├── llm.py
│   │   ├── tts.py
│   │   ├── asr.py
│   │   └── visual.py
│   ├── ingestion/                # Coletores multi-fonte + fastembed + Curador
│   ├── scripting/                # Sala de Roteiro (3 passos) + schemas Pydantic
│   ├── audio/                    # TTS por turno, alinhamento pré-mix, .ass e -14 LUFS
│   ├── video/                    # VisualRenderer (Sprite 3D / Lip-Sync) + FFmpeg
│   ├── distribution/             # Bot Telegram (HITL 2 estágios) + YouTube Data API v3
│   ├── metrics/                  # Coleta semanal de desempenho e retroalimentação
│   └── db/                       # SQLite WAL + máquina de estados + FinOps
├── docker-compose.yml
├── requirements.txt
└── README.md
```

---

## 8. Roadmap de Execução (4 Semanas — v0.1)

* **Semana 1 — Cérebro, Dados & Fallback:** Setup do repo + SQLite WAL (`episodes`, `turn_assets`, `provider_health`, `budget_ledger`, `episode_memory`) + `ProviderChain` de LLM (Gemini → Groq → OpenRouter) + coletores multi-fonte + `fastembed` + Sala de Roteiro em 3 passos com Pydantic + **criação dos 2 projetos GCP e início da auditoria da YouTube Data API**.
* **Semana 2 — Engenharia de Áudio & Alinhamento:** `TTSProvider` (Edge-TTS com perfis de `rate`/`pitch` + fallback Kokoro/Piper) + trim/normalização por turno + alinhamento Whisper **pré-mix** (Groq → `faster-whisper`) + offsets determinísticos + `.ass` colorido por personagem + master `-14 LUFS` + HITL Estágio 1 (aprovação de roteiro no Telegram).
* **Semana 3 — Motor Visual Free-First:** Geração do Asset Pack 3D (5 expressões × 3 bocas com enquadramento travado) + `VisualRenderer` com **Sprite 3D Reativo FFmpeg** + card de manchete (0–3s) + `reaction_cutaway` + interface plugável pronta para Lip-Sync futuro.
* **Semana 4 — HITL Completo, Go-Live em Rampa & Métricas:** HITL Estágio 2 no Telegram + upload YouTube Data API v3 + deploy em Oracle Cloud Free Tier / máquina local + go-live em **1 PT-BR + 1 EN-US/dia** (subindo para **2 + 2/dia** após validação inicial de retenção) + job semanal de métricas.
