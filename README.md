# Agentic Shorts Engine (v0.2)

Pipeline agêntico multi-canal, **free-first com cadeias de fallback**, para geração e distribuição automatizada de vídeos curtos verticais (`1080×1920`, **YouTube Shorts, Instagram Reels, Facebook Reels e TikTok**) no formato **Cinema 3D "Novela Fundamentada 60s+"** (com fallback 2D legado), com adaptação cultural nativa para **`pt-BR`** e **`en-US`**.

- **Meta operacional:** **4 vídeos/dia** (`2 pt-BR + 2 en-US`), com rampa controlada (`1+1/dia` → `2+2/dia`).
- **Custo alvo:** **US$ 0–15/mês** (operável com Google AI Pro já existente + cotas gratuitas + VPS Linux).
- **Arquitetura:** FastAPI Control Plane + PostgreSQL 16 + Arquitetura Hexagonal (`ports/` ↔ `connectors/`/`engines/`) + Google Flow / Veo 3.1 Lite + Remotion 4 (React/TypeScript) + ASE Studio Web (`studio/`) + Telegram HITL 2 estágios + GitHub Actions CI/CD.
- **RFCs:** [RFC-0001](docs/RFC-0001-agentic-shorts-engine.md) (Fundação) · [RFC-0002](docs/RFC-0002-cinema-3d-veo-studio.md) (Cinema 3D Veo Studio & Fila Assíncrona).

---

## 1. Elenco & Formato (`writers_room_v5.0`)

Em vez de *AI slop* genérico, o motor opera um **elenco recorrente em 3 camadas** (definido em `config/personas/*.yaml`, com `persona_hash` SHA-256 salvo por episódio):

| ID interno | `pt-BR` | `en-US` | Arquétipo & Falha Dominante | Provocações implícitas no diálogo |
| :--- | :--- | :--- | :--- | :--- |
| `intelectual` | **ENZO** | **BRAD** | Tech Bro / Faria Limer (**soberba e cinismo**) | *"CEO de MEI"*, *"playboy de colete"* / *"trust-fund founder"* |
| `ira` | **SOL** | **RIVER** | Ativista cult cético (**ira constante**) | *"militante de ecobag"*, *"esquisito de humanas"* / *"tote-bag activist"* |
| `caotico` | **CARLÃO** | **STEVE** | Trabalhador comum pragmático (**preguiça e hype**) | *"afegão médio"*, *"CLT cansado"* / *"average Joe"*, *"9-to-5 NPC"* |

*Modo Cinema 3D (`shared_location` padrão):* 1 cenário contínuo por episódio, 2 personagens por cena (`[1: Falante, 2: Ouvinte]`), Character Sheets 2×2 na `Memory` do Google Flow, posturas variadas de boca fechada, props mínimos, `64s+` (monetizável no TikTok Creator Rewards) e gancho `PARTE 1`.

---

## 2. Fluxo Ponta a Ponta (v0.2)

```text
[Feeds RSS US/BR] ──► [CuratorController + Dedup Semântico]
                                │
                    ┌───────────┴───────────┐
                    ▼                       ▼
              [Branch pt-BR]          [Branch en-US]
                    └───────────┬───────────┘
                                ▼
  [Writers' Room v5.0: Roteiro + Location Plate (Passo 0) + Prompts Veo 3.1]
                                │
                                ▼
  [HITL Estágio 1 (Telegram): 🎬 Aprovar Veo | ⚡ Aprovar 2D | ✏️ Editar]
      │ (veo_manual — isolado do worker 2D)
      ▼
  [ASE Studio → Veo Studio: fichas + slots persistidos (veo_slots/shot_XX.mp4)]
                                │
                                ▼
  [POST /veo/episode/{key}/assemble (202 Accepted, fila em disco)]
                                │
                                ▼
  [pipeline-worker: Whisper → Auto-Trim → 40ms fades → BGM Ducking -14 LUFS]
                                │
                                ▼
  [Remotion 4 Cinema 3D (9:16, 900s timeout): Card CNBC/G1 + PARTE 1 + Karaokê]
                                │
                                ▼
  [HITL Estágio 2 (Telegram / Studio): Preview .mp4 + Aprovar / Rejeitar]
                                │
                                ▼
  [PublishController: YouTube / IG Reels / FB Reels / TikTok (janelas de pico)]
                                │
                                ▼
  [MetricsController + Import CSV TikTok → Overview & Retention X-Ray]
```

### Destaques técnicos implementados
- **Control Plane blindada (`src/app.py`):** 4 middlewares LIFO (`context → logger → internal_token → session_manager`), sessão `HttpOnly` pro Studio Web, validação estrita `additionalProperties: false`, envelopes de erro `ASE...` e FinOps em `cost_micros BIGINT`.
- **Pipeline Veo 3.1 + Fila Assíncrona (`api` ↔ `pipeline-worker`):**
  - `src/engines/veo_prompt_compiler.py`: aplica as 6 leis validadas do Veo 3.1 (2 personagens em ordem, `plain bare ceiling`, 4 posturas naturais do ouvinte, áudio em 3 camadas sem música).
  - `src/engines/veo_slot_store.py`: armazenamento persistido por shot em `storage/episodes/{key}/veo_slots/` com cálculo de duração ISO BMFF pure-Python (imagem leve `api`), substituição individual, medidor `60s+` e download seguro das `character_sheets`.
  - `src/engines/veo_job_queue.py`: fila atômica em `storage/veo_jobs/{episode_key}.json` compartilhada via volume `./storage:/app/storage`, mantendo o container `api` leve (sem `PIL`/`ffmpeg`/Chromium) e permitindo `POST /veo/episode/{key}/retry` sem reenviar clipes.
  - `src/engines/veo_assembler.py`: `ffmpeg`/`ffprobe` (`1080×1920 @ 30fps`, corte de silêncio final, fades de `20ms` in/out nas emendas com `0ms` de drift labial, BGM royalty-free contínua com `sidechaincompress` + `-14 LUFS`).
  - `src/engines/remotion_renderer.py`: modo Cinema 3D tela cheia (`SceneVideoStage` + `KaraokeSubtitles` com atraso perceptual `110ms` e `gap: 30px` + `HeadlineCard` compacto) com timeout de `900s`.
- **ASE Studio Web (`studio/`):** Vite + React 19 + TypeScript strict + CSS Modules, com 5 abas (`Overview`, `Retention X-Ray`, `Production Queue`, `Import Data` CSV TikTok e `Veo Studio` modularizado em `VeoStudioPanel`, `VeoPromptList` e `VeoClipAssembler`).
- **HITL Telegram Estágios 1 e 2 (`src/workers/telegram_bot.py`):** segurança *fail-closed*, `/pending`, `/videos`, `/publications`, `/edit`, push automático de links publicados e agenda às `09:00`/`21:00` BRT.
- **Publicação & Métricas:** `YouTubePublisher`, `InstagramReelsPublisher`, `FacebookReelsPublisher`, `TikTokPublisher`, `R2MediaUploader`/`SupabaseMediaUploader`, captura diária de métricas às `08:00` BRT + Grounding Social.

---

## 3. Estrutura do Repositório

```text
agenticShortsEngine/
├── .github/workflows/
│   ├── ci.yml                      # CI: Ruff + pytest (Postgres 16) + tsc --noEmit
│   └── cd.yml                      # CD: deploy automático na VPS após CI verde na main
├── assets/
│   ├── README.md                   # Guia dos sprites 3D locais
│   └── scenes_3d/                  # Referências e Character Sheets 2×2 (Google Flow)
├── config/
│   ├── settings.yaml               # Cadência, HITL, FinOps e cadeia LLM
│   ├── locales/                    # pt_br.yaml, en_us.yaml
│   └── personas/                   # intelectual.yaml, ira.yaml, caotico.yaml
├── database/database.sql           # DDL PostgreSQL 16 completo
├── docs/
│   ├── RFC-0001-agentic-shorts-engine.md
│   ├── RFC-0002-cinema-3d-veo-studio.md
│   └── DEPLOY-AND-PLATFORMS.md     # Runbook VPS + Plataformas + Studio via SSH
├── renderer/                       # Remotion 4 + React 19 + TypeScript (strict)
│   └── src/components/             # SceneVideoStage, KaraokeSubtitles, NewsClippingCards...
├── studio/                         # ASE Studio Web (Vite + React + TS + CSS Modules)
│   └── src/components/             # Overview, X-Ray, Queue, Import, VeoStudioPanel/PromptList/ClipAssembler
├── scripts/
│   ├── tiktok_oauth_token.py       # OAuth2 local do TikTok
│   └── youtube_oauth_token.py      # OAuth2 local do YouTube
├── src/
│   ├── app.py                      # Control Plane API (FastAPI) + static /studio
│   ├── config.py                   # Configuração 12-Factor (Pydantic Settings)
│   ├── ports/                      # Contratos Protocol (LLM, TTS, ASR, Visual, HITL, Publish, MediaUploader)
│   ├── connectors/                 # Gemini, Groq, RSS, NewsPreview, Telegram, YouTube, Meta, TikTok, R2, Supabase
│   ├── engines/                    # FFmpeg, VeoAssembler, VeoPromptCompiler, VeoJobQueue, Remotion, SoundDesign...
│   ├── controllers/                # Regras de negócio (WritersRoom, VeoController, RenderController, Metrics...)
│   ├── repositories/               # Queries SQLAlchemy e geração de UUIDv4
│   ├── models/                     # Espelhos das tabelas PostgreSQL 16
│   ├── dtos/                       # Serialização plana e presenters HITL
│   ├── middlewares/                # 4 middlewares LIFO
│   ├── resources/                  # Rotas REST (inclui /veo/* e /studio/auth/*)
│   ├── schemas/                    # Contratos Pydantic (inclui VeoShotSchema)
│   └── workers/
│       ├── pipeline_worker.py      # Worker 24/7 (inclui fila assíncrona Veo)
│       └── telegram_bot.py         # Bot HITL
├── tests/                          # Testes unitários, integração e API
├── Dockerfile                      # Multi-stage: 'studio-build', 'api' (leve) e 'worker'
└── docker-compose.yaml             # Dev (postgres) e Prod (--profile prod: 4 serviços)
```

---

## 4. Quickstart Local

```bash
# 1. Ambiente e variáveis
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-worker.txt
cp .env.example .env  # Preencha GEMINI_API_KEY, GROQ_API_KEY, INTERNAL_TOKEN e TELEGRAM_*

# 2. Subir PostgreSQL 16
docker compose up -d postgres

# 3. Buildar Remotion e Studio Web
cd renderer && npm ci && cd ..
cd studio && npm ci && npm run build && cd ..

# 4. Rodar API + Studio + Worker (em terminais separados)
uvicorn src.app:app --reload --port 8000
python -m src.workers.pipeline_worker --no-curate
```

### Qualidade & Testes

```bash
ruff check src/ tests/
cd renderer && npx tsc --noEmit && cd ..
cd studio && npx tsc --noEmit && npm run build && npx oxlint src && cd ..
pytest tests/unit/test_veo_assembler.py tests/unit/test_veo_prompt_compiler.py tests/unit/test_script_schema.py tests/unit/test_remotion_renderer.py tests/unit/test_visual_foundation.py
```

### Deploy em VPS (Produção 24/7)

Consulte o passo a passo completo em **[docs/DEPLOY-AND-PLATFORMS.md](docs/DEPLOY-AND-PLATFORMS.md)** (`docker compose --profile prod up -d --build`).

---

## 5. Roadmap v0.3 (Próximas Evoluções)

- **Motor de `PARTE 2` Serializada:** botão **"Gerar Parte 2"** encadeado via `parent_episode_key`, resgatando roteiro + `cliffhanger_hook` da Parte 1 para desenrolar a novela (gambiarra do Carlão / reviravolta / atualização da notícia).
- **Bloco 6 (Alertas & Segurança):** push no Telegram quando um job Veo terminar (`DONE`/`FAILED`), tokens Meta via header `Authorization: Bearer` e `chmod 0600` nos arquivos OAuth do TikTok.
- **Automação Total de Vídeo:** `VeoApiConnector` plugável para substituir o upload manual do Google Flow após monetização.
- **Multi-Brand (`config/brands/<brand>/`):** múltiplos canais na mesma VPS (ex.: canal feminino *"Vale o hype ou é golpe?"*).
