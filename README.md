# Agentic Shorts Engine (v0.1)

Pipeline agêntico multi-canal, **free-first com cadeias de fallback**, para geração e distribuição automatizada de vídeos curtos verticais (`1080×1920`, **YouTube Shorts, Instagram Reels, Facebook Reels e TikTok**) no formato de **mesa de debate satírica**, com adaptação cultural nativa para **`pt-BR`** e **`en-US`**.

- **Meta operacional:** **4 vídeos/dia** (`2 pt-BR + 2 en-US`), com rampa controlada (`1+1/dia` → `2+2/dia`).
- **Custo alvo:** **US$ 0–15/mês** (operável em **US$ 0,00** com cotas gratuitas + Oracle Cloud Always Free).
- **Arquitetura:** FastAPI Control Plane + PostgreSQL 16 + Arquitetura Hexagonal (`ports/` ↔ `connectors/`/`engines/`) + Remotion 4 (React/TypeScript) + Telegram HITL 2 estágios + GitHub Actions CI.

---

## 1. Elenco & Formato (`writers_room_v4.3`)

Em vez de *AI slop* genérico, o motor opera um **elenco recorrente em 3 camadas** (definido em `config/personas/*.yaml`, com `persona_hash` SHA-256 salvo por episódio para rastreabilidade):

| ID interno | `pt-BR` | `en-US` | Arquétipo & Falha Dominante | Provocações implícitas no diálogo |
| :--- | :--- | :--- | :--- | :--- |
| `intelectual` | **ENZO** | **BRAD** | Tech Bro / Faria Limer (**soberba e cinismo**) | *"CEO de MEI"*, *"playboy de colete"* / *"trust-fund founder"* |
| `ira` | **SOL** | **RIVER** | Ativista cult cético (**ira constante**) | *"militante de ecobag"*, *"esquisito de humanas"* / *"tote-bag activist"* |
| `caotico` | **CARLÃO** | **STEVE** | Trabalhador comum pragmático (**preguiça e hype**) | *"afegão médio"*, *"CLT cansado"* / *"average Joe"*, *"9-to-5 NPC"* |

*(Os crachás na tela exibem apenas o nome limpo; os apelidos entram organicamente nas falas pela Sala de Roteiro em 3 passos.)*

---

## 2. Fluxo Ponta a Ponta

```text
[Feeds RSS públicos] ──► [CuratorController + Dedup Semântico]
                                │
                    ┌───────────┴───────────┐
                    ▼                       ▼
              [Branch pt-BR]          [Branch en-US]
                    └───────────┬───────────┘
                                ▼
       [Writers' Room (3 passos + Pydantic neuro-simbólico)]
                                │
                                ▼
       [HITL Estágio 1 — Telegram: Aprovar / Rejeitar / Editar Fala]
                                │
                                ▼
       [Áudio Pré-Mix: Gemini 3.8 TTS -> WAV 48kHz -> Groq Whisper -> -14 LUFS]
                                │
                                ▼
       [Remotion 4 (9:16): Estúdio Dot-Grid + Sprites 3D + og:image Real + Karaokê]
                                │
                                ▼
       [HITL Estágio 2 — Telegram: Preview .mp4 + Publicar / Rejeitar]
                                │
                                ▼
       [PublishController: YouTube / IG Reels / FB Reels / TikTok (opt-in)]
                                │
                                ▼
       [MetricsController: metrics_snapshot + Top Comentários (Grounding Social)]
```

### Destaques técnicos implementados na v0.1
- **Control Plane blindada (`src/app.py`):** 4 middlewares LIFO (`context → logger → internal_token → session_manager`), validação estrita `additionalProperties: false`, envelopes de erro padronizados (`ASE...`), apenas `..._key` UUIDv4 exposto externamente e `cost_micros BIGINT` para FinOps.
- **Áudio Pré-Mix resiliente (`src/connectors/tts_connector.py` + `src/controllers/audio_pipeline_controller.py`):**
  - Cascata gratuita `gemini-3.8-flash-tts → 3.8-flash-lite-tts → 3.1-flash-tts-preview → 2.5-flash-preview-tts` com `speechMetadata.style` (zero vazamento de instruções no áudio) e leitura direta de container `RIFF...WAVE` descartando trailer C2PA/IPTC.
  - Fallback por **episódio inteiro** no TTS (timbre consistente), fallback por **turno** no ASR (`Groq Whisper → alinhamento proporcional local`), *step-level checkpointing* por hash SHA-256 em `episode_turn_asset` e master `-14 LUFS`.
- **Motor Visual Remotion 4 (`renderer/`):**
  - Estúdio editorial claro com grade pontilhada (*dot grid*), sprites 3D RGBA recortados por `src/engines/chroma_key.py` (`assets/README.md`), centralização matemática da câmera com interpolação contínua sem *snap-back*.
  - Recorte jornalístico autêntico extraindo `og:image`, portal e data reais (`NewsPreviewConnector`) em 2 estágios sequenciais sem sobreposição (*Hero Print* `0–4,9s` → *Card Compacto Fixo* `4,9–5,25s`).
  - Nomes do elenco sincronizados diretamente de `config/personas/*.yaml` (*Single Source of Truth*).
- **HITL Telegram Estágios 1 e 2 (`src/workers/telegram_bot.py`):**
  - Arquitetura Hexagonal (`HITLMessenger` + `EpisodeControlPlane`), segurança *fail-closed* (`TELEGRAM_ALLOWED_CHAT_ID`), edição guiada com `ForceReply`, carimbo imutável in-place (`editMessageText` / `editMessageCaption`), envio de `.mp4`, comando `/publications`, exibição de `youtube_title` e `engagement_cta` no cartão `/pending`, **push automático de links de publicação** e **agenda às `09:00` e `21:00` (`America/Sao_Paulo`)**.
- **Publicação Multi-Plataforma & Worker 24/7:**
  - `VideoPublisher` plugável (`YouTubePublisher`, `InstagramReelsPublisher`, `FacebookReelsPublisher`, `TikTokPublisher`) com tabela `episode_publication` (`UNIQUE(episode_id, platform)`) para retry isolado sem duplicar uploads.
  - `PublicMediaUploader` plugável (`R2MediaUploader` / `SupabaseMediaUploader`) com limpeza automática do `.mp4` no Supabase logo após o Reel publicar no Instagram.
  - `PipelineOrchestrator` com `FOR UPDATE OF episode SKIP LOCKED`, cota diária por idioma, prioridade para publicações pendentes, escalada para `FAILED` em `max_attempts`, limpeza segura de `storage/episodes/` e flags CLI `--publish-check` / `--publish`.
- **Métricas & Grounding Social (`src/controllers/metrics_controller.py`):**
  - Coleta `views` e `comment_count` (`metrics_snapshot`) + top comentários reais via `commentThreads.list` para retroalimentar pautas futuras.

---

## 3. Estrutura do Repositório

```text
agenticShortsEngine/
├── .github/workflows/
│   ├── ci.yml                      # CI: Ruff + pytest (Postgres 16) + tsc --noEmit
│   └── cd.yml                      # CD: deploy automático na VPS após CI verde na main
├── assets/README.md                # Guia dos sprites 3D locais (fora do Git)
├── config/
│   ├── settings.yaml               # Cadência, HITL, FinOps e cadeia LLM
│   ├── locales/                    # pt_br.yaml, en_us.yaml
│   └── personas/                   # intelectual.yaml, ira.yaml, caotico.yaml
├── database/database.sql           # DDL PostgreSQL 16 completo
├── docs/
│   ├── RFC-0001-agentic-shorts-engine.md
│   └── DEPLOY-AND-PLATFORMS.md     # Runbook VPS + YouTube + Reels + FB + TikTok
├── renderer/                       # Remotion 4 + React 19 + TypeScript (strict)
├── scripts/
│   └── youtube_oauth_token.py      # Gera refresh_token OAuth2 do YouTube localmente
├── src/
│   ├── app.py                      # Control Plane API (FastAPI)
│   ├── config.py                   # Configuração 12-Factor (Pydantic Settings)
│   ├── ports/                      # Contratos Protocol (LLM, TTS, ASR, Visual, HITL, Publish, MediaUploader)
│   ├── connectors/                 # Gemini, Groq, RSS, NewsPreview, Telegram, YouTube, Meta, TikTok, R2, Supabase
│   ├── engines/                    # FFmpeg, Alinhamento, RMS, Chroma-Key, Remotion, StorageCleanup
│   ├── controllers/                # Regras de negócio, factories e orquestração
│   ├── repositories/               # Queries SQLAlchemy e geração de UUIDv4
│   ├── models/                     # Espelhos das tabelas PostgreSQL 16
│   ├── dtos/                       # Serialização plana e presenters HITL
│   ├── middlewares/                # 4 middlewares LIFO
│   ├── resources/                  # Rotas REST
│   ├── schemas/                    # Contratos Pydantic de entrada e roteiro
│   └── workers/
│       ├── pipeline_worker.py      # Worker 24/7 (--once, --no-curate, --resynth, --rerender, --publish-check, --publish)
│       └── telegram_bot.py         # Bot HITL (--push-now ou agenda 09h/21h BRT + push de publicações)
├── tests/                          # Testes unitários, integração e API
├── Dockerfile                      # Multi-stage: target 'api' vs target 'worker'
└── docker-compose.yaml             # Dev (postgres) e Prod (--profile prod: 4 serviços)
```

---

## 4. Quickstart Local

```bash
# 1. Ambiente e variáveis
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-worker.txt
cp .env.example .env  # Preencha GEMINI_API_KEY, GROQ_API_KEY e TELEGRAM_*

# 2. Subir PostgreSQL 16
docker compose up -d

# 3. Instalar dependências do Remotion
cd renderer && npm ci && cd ..

# 4. Rodar API + Bot HITL + Worker (em terminais separados)
uvicorn src.app:app --port 8000
python -m src.workers.telegram_bot --push-now
python -m src.workers.pipeline_worker --once
```

### Qualidade & Testes

```bash
ruff check src/ tests/ scripts/
cd renderer && npx tsc --noEmit && cd ..
pytest -v
```

### Deploy em VPS (Produção 24/7)

Consulte o passo a passo completo em **[docs/DEPLOY-AND-PLATFORMS.md](docs/DEPLOY-AND-PLATFORMS.md)** (`docker compose --profile prod up -d --build`).

---

## 5. Roadmap v0.2 (Próximas Evoluções)

- **Multi-Brand (`config/brands/<brand>/`):** rodar múltiplos canais na mesma VPS (ex.: canal feminino *"Vale o hype ou é golpe?"* — Valentina/Lívia/Bia & Chloe/Maya/Jess com afiliados Shopee/TikTok Shop/Amazon).
- **Grounding Social na Entrada:** integrar comentários reais do YouTube e Reddit diretamente na curadoria.
- **Upgrade Visual:** adaptador *Talking-Head* por turno (LivePortrait/MuseTalk) ou avatares 3D `.glb` em `@remotion/three`, além de **React Web Studio** opcional.
