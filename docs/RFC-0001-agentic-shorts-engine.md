# RFC-0001: Agentic Shorts Engine (v0.1)

| Metadado | Valor |
| :--- | :--- |
| **Documento** | `RFC-0001` |
| **Status** | Em Revisão (Proposta) |
| **Autor** | Engenharia — `agenticShortsEngine` |
| **Data** | `2026-12-09` |
| **Versão Alvo** | `v0.1` |
| **Repositório** | `agenticShortsEngine` |
| **Padrão de Construção** | Arquitetura em Camadas `base-service` (FastAPI + PostgreSQL 16 + Docker Compose + `pytest`) |

---

## 0. Contexto, Ecossistema e a Parte Difícil

### 0.1 Contexto e Objetivo do Produto

O **Agentic Shorts Engine** é um pipeline agêntico multi-canal, **free-first com cadeias de fallback**, que transforma *trending topics* diários em vídeos curtos verticais `9:16` (`1080x1920`) para YouTube Shorts, Instagram Reels e TikTok no formato de **mesa de debate satírica**, com adaptação cultural nativa para **PT-BR** e **EN-US**.

Em vez de produzir conteúdo genérico de IA (*AI slop*), o sistema opera um **elenco recorrente de 3 personagens originais** definidos em `config/personas/*.yaml` sob 3 camadas: (1) **Chassi de Camaradagem** (dinâmica de grupo), (2) **Lente Intelectual** (fundamento do argumento) e (3) **Falha Dominante / Pecado** (ponto cego que gera atrito e comentários):

| ID | Arquétipo (`pt-BR`) | Adaptação (`en-US`) | Falha Dominante | Visual Base (3D Pixar) |
| :--- | :--- | :--- | :--- | :--- |
| `intelectual` | Faria Limer / Pseudo-Intelectual | Tech Bro / Wall Street | **Soberba & Cinismo** | Colete puffer, óculos de armação grossa, copo de café caro, expressão de desprezo. |
| `ira` | Indignado Profissional / Militante | Twitter Activist / Doomer | **Ira** | Camiseta vermelha, olheiras, dedo em riste, expressão de revolta constante. |
| `caotico` | Brasileiro Médio / Sobrevivente | Gen-Z Doomscroller | **Preguiça & Hype** | Moletom largo/camiseta amassada, fone no pescoço, humor absurdo e prático. |

Cada episódio segue estrutura rígida de retenção (`45–55s`, `120–160` palavras totais, `6–10` turnos, `<= 22` palavras por turno):
* **`0s–3s` (Hook + Card de Contexto):** entrada direta no pico do conflito + card visual da manchete/fato para situar o espectador imediatamente.
* **`3s–45s` (Escalada):** troca rápida de falas expondo a hipocrisia do elenco sobre a pauta do dia, com sobreposição de áudio (`interrupt_prev_ms`) e cortes curtos de reação (`reaction_cutaway`).
* **`45s–55s` (Corte Seco):** encerramento sem moral da história, no auge de uma contradição, induzindo comentários.

A meta operacional é publicar **4 vídeos/dia** (**2 PT-BR + 2 EN-US**), entrando em rampa controlada (**1 PT-BR + 1 EN-US/dia** nas Semanas 1–2; **2 + 2/dia** a partir da Semana 3) dentro de um orçamento-alvo de **USD 0–15/mês** (operável em **USD 0/mês** no tier gratuito + processamento local ou Oracle Cloud Free Tier).

### 0.2 A Parte Difícil (Onde Sistemas Similares Quebram)

1. **Concorrência e idempotência entre mídia CPU-bound e HITL assíncrono:** sem trava transacional de fila (*lease*) e endereçamento de assets por hash de conteúdo, dois disparos de Cron ou um clique duplo no Telegram duplicam sínteses de TTS, sobrescrevem arquivos e desperdiçam cota diária de API.
2. **Dessincronia entre sobreposição de falas e legendas `.ass`:** aplicar `interrupt_prev_ms` (150–250ms de sobreposição entre turnos) *antes* do alinhamento no Whisper faz o ASR misturar palavras entre personagens e corromper os timestamps das legendas e dos cortes de câmera.
3. **Unidade econômica em 120 vídeos/mês (~100 min/mês de vídeo, ~180 mil caracteres TTS, ~600 chamadas LLM):** nenhuma API comercial de *lip-sync* ou TTS oferece esse volume gratuitamente. Além disso, trocar de provedor de TTS ou de motor visual *no meio* de um episódio destrói a continuidade da cena.
4. **Cota, auditoria e isolamento de canal na YouTube Data API v3:** cada `videos.insert` consome `1.600` unidades das `10.000/dia` gratuitas por projeto GCP (4 vídeos = `6.400/dia`), deixando margem estreita se houver métricas e retentativas em um único projeto. Projetos não auditados ficam travados em `private` por padrão.

### 0.3 Ecossistema do Sistema

Esta RFC propõe decompor o ecossistema em **5 peças explícitas** com fronteiras rígidas:

```mermaid
flowchart LR
    Ingest["Coletores RSS/Trends/Reddit"] -->|"Pautas brutas"| Worker["Pipeline Worker (src/workers/pipeline_worker.py)"]
    Bot["Telegram HITL Bot (src/workers/telegram_bot.py)"] -->|"HTTP + INTERNAL-TOKEN"| API["Control Plane API (src/app.py - FastAPI)"]
    Worker -->|"Controllers e Repositorios"| DB[("PostgreSQL 16 (database/database.sql)")]
    API -->|"Controllers e Repositorios"| DB
    Worker -->|"Connectors (TIMEOUT + Circuit Breaker)"| Ext["APIs Externas (Gemini / Groq / OpenRouter / Edge-TTS / YouTube)"]
    Worker -->|"Engines CPU (FFmpeg / Pillow / fastembed)"| Storage[("Storage de Assets (storage/ ou Cloudflare R2)")]
```

| Componente | Papel no Ecossistema | O que NÃO faz |
| :--- | :--- | :--- |
| **Control Plane API** (`src/app.py`) | Única porta HTTP do sistema. Gerencia pautas, episódios, edições de turno, aprovações HITL, saúde de provedores, orçamento e métricas. | Não executa FFmpeg pesado nem mantém estado fora do Postgres. |
| **Pipeline Worker** (`src/workers/pipeline_worker.py`) | Processo assíncrono/cron que adquire *lease* no Postgres (`FOR UPDATE SKIP LOCKED`) e executa Curadoria, Roteiro, Áudio, Visual/FFmpeg, Publicação e Métricas Semanais reutilizando os mesmos `controllers/`, `repositories/`, `connectors/` e `engines/`. | Não expõe servidor HTTP nem aceita comandos diretos do Telegram sem passar pela API. |
| **Telegram HITL Bot** (`src/workers/telegram_bot.py`) | Interface de aprovação em 2 estágios (`SCRIPT` e `VIDEO`). Atua exclusivamente como **cliente HTTP** da Control Plane API enviando `INTERNAL-TOKEN`. | Nunca abre conexão com o banco de dados nem lê/grava SQL diretamente. |
| **PostgreSQL 16** (`database/database.sql`) | Fonte única de verdade transacional (ACID) para estados, trilha de auditoria, leases, memória anti-fadiga, saúde de provedores e FinOps. | Não armazena binários de áudio/vídeo (guarda apenas paths e hashes). |
| **Storage de Assets** (`storage/` / Cloudflare R2) | Armazena `.wav` por turno, `.ass`, sprites renderizados e `.mp4` finais `1080x1920`, endereçados por hash SHA-256. | Não decide estado de negócio nem substitui registro no banco. |

---

## 1. Banco de Dados (PostgreSQL 16 · `database/database.sql`)

Seguindo a ordem arquitetural QI Tech, **o modelo relacional nasce antes dos contratos HTTP**. As rotas da Seção 2 derivam diretamente das entidades, chaves e restrições definidas aqui.

### 1.1 Convenções Estruturais

1. **Duas chaves, dois trabalhos (`id` interno vs. `..._key` externo):** toda tabela de entidade possui `id` (`SERIAL`/`BIGSERIAL PRIMARY KEY`) usado exclusivamente em chaves estrangeiras e `JOIN`s internos, e uma coluna `..._key` (`CHAR(36) NOT NULL UNIQUE`) contendo UUIDv4 gerado no `repository.create()` (nunca pelo cliente e nunca pelo `DEFAULT` do banco). Apenas `..._key` sai nas URLs e DTOs.
2. **Enumeradores como tabelas no banco:** listas de estados e capacidades (`topic_status`, `episode_status`, `review_stage`, `provider_capability`) vivem em tabelas próprias. O Postgres recusa estados inexistentes via `FOREIGN KEY`, sem depender de `if` espalhado em código.
3. **Histórico append-only de transições (`episode_status_event`):** `episode.status_id` responde *onde* o episódio está agora; `episode_status_event` registra *de onde veio*, *para onde foi*, *quando*, *por quem* e *por quê*.
4. **Valores monetários FinOps como inteiros (`BIGINT`):** custos em `budget_ledger` e `episode` usam `cost_micros` (`1 USD = 1_000_000 micros`) com `CHECK (cost_micros >= 0)`, eliminando erros de ponto flutuante.

### 1.2 Diagrama Entidade-Relacionamento (ER)

```mermaid
erDiagram
    topic_status ||--o{ topic : "classifica"
    topic ||--o{ episode : "gera (pt-BR / en-US)"
    episode_status ||--o{ episode : "estado atual"
    episode ||--o{ episode_status_event : "registra historico"
    episode_status ||--o{ episode_status_event : "from / to"
    episode ||--o{ episode_turn_asset : "possui turnos"
    episode ||--o{ episode_review : "recebe decisoes HITL"
    episode ||--o| episode_memory : "consolida memoria"
    episode ||--o{ budget_ledger : "contabiliza custo"
    episode ||--o{ metrics_snapshot : "acumula metricas"
    provider_capability ||--o{ provider_health : "agrupa"
    provider_capability ||--o{ budget_ledger : "classifica gasto"
```

### 1.3 DDL Completo (`database/database.sql`)

```sql
-- database/database.sql — executado uma vez na inicializacao do PostgreSQL 16

CREATE TABLE topic_status (
    id          SERIAL PRIMARY KEY,
    enumerator  VARCHAR(32) NOT NULL UNIQUE
);

INSERT INTO topic_status (enumerator) VALUES
    ('FETCHED'),
    ('QUALIFIED'),
    ('DISCARDED'),
    ('EXPIRED');

CREATE TABLE topic (
    id                  BIGSERIAL PRIMARY KEY,
    topic_key           CHAR(36)        NOT NULL UNIQUE,
    title               VARCHAR(280)    NOT NULL,
    summary             TEXT            NOT NULL,
    source_urls         JSONB           NOT NULL,
    verified_facts      JSONB           NOT NULL,
    published_at        TIMESTAMPTZ     NOT NULL,
    max_age_hours       INTEGER         NOT NULL DEFAULT 36,
    brand_safety_score  NUMERIC(4,3)    NOT NULL,
    friction_score      NUMERIC(4,3)    NOT NULL,
    global_appeal       BOOLEAN         NOT NULL DEFAULT TRUE,
    dedup_fingerprint   CHAR(64)        NOT NULL UNIQUE,
    status_id           INTEGER         NOT NULL REFERENCES topic_status(id),
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT topic_max_age_valido CHECK (max_age_hours > 0 AND max_age_hours <= 72),
    CONSTRAINT topic_brand_safety_faixa CHECK (brand_safety_score >= 0 AND brand_safety_score <= 1),
    CONSTRAINT topic_friction_faixa CHECK (friction_score >= 0 AND friction_score <= 1),
    CONSTRAINT topic_sources_nao_vazio CHECK (jsonb_array_length(source_urls) >= 1),
    CONSTRAINT topic_facts_nao_vazio CHECK (jsonb_array_length(verified_facts) >= 1)
);

CREATE TABLE episode_status (
    id          SERIAL PRIMARY KEY,
    enumerator  VARCHAR(32) NOT NULL UNIQUE
);

INSERT INTO episode_status (enumerator) VALUES
    ('IDEA_FETCHED'),
    ('SCRIPTED'),
    ('SCRIPT_APPROVED'),
    ('AUDIO_READY'),
    ('VISUALS_READY'),
    ('RENDERED'),
    ('AWAITING_APPROVAL'),
    ('PUBLISHED'),
    ('REJECTED'),
    ('FAILED');

CREATE TABLE episode (
    id                  BIGSERIAL PRIMARY KEY,
    episode_key         CHAR(36)        NOT NULL UNIQUE,
    topic_id            BIGINT          NOT NULL REFERENCES topic(id),
    locale              VARCHAR(10)     NOT NULL,
    status_id           INTEGER         NOT NULL REFERENCES episode_status(id),
    headline_card       VARCHAR(160),
    bgm_mood            VARCHAR(64),
    script_json         JSONB,
    prompt_version      VARCHAR(32),
    persona_hash        CHAR(64),
    llm_model_id        VARCHAR(128),
    tts_provider        VARCHAR(64),
    visual_renderer     VARCHAR(64),
    render_path         TEXT,
    youtube_video_id    VARCHAR(32),
    attempts            INTEGER         NOT NULL DEFAULT 0,
    max_attempts        INTEGER         NOT NULL DEFAULT 3,
    lease_until         TIMESTAMPTZ,
    last_error          TEXT,
    total_cost_micros   BIGINT          NOT NULL DEFAULT 0,
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT episode_locale_valido CHECK (locale IN ('pt-BR', 'en-US')),
    CONSTRAINT episode_topic_locale_unico UNIQUE (topic_id, locale),
    CONSTRAINT episode_attempts_nao_negativo CHECK (attempts >= 0),
    CONSTRAINT episode_max_attempts_positivo CHECK (max_attempts > 0),
    CONSTRAINT episode_cost_nao_negativo CHECK (total_cost_micros >= 0)
);

CREATE INDEX idx_episode_worker_queue
    ON episode (status_id, lease_until, created_at);

CREATE TABLE episode_status_event (
    id              BIGSERIAL PRIMARY KEY,
    episode_id      BIGINT          NOT NULL REFERENCES episode(id),
    from_status_id  INTEGER         REFERENCES episode_status(id), -- nulo no nascimento
    to_status_id    INTEGER         NOT NULL REFERENCES episode_status(id),
    reason          VARCHAR(255)    NOT NULL,
    actor           VARCHAR(64)     NOT NULL,
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT now()
);

CREATE INDEX idx_episode_status_event_ep
    ON episode_status_event (episode_id, created_at);

CREATE TABLE episode_turn_asset (
    id              BIGSERIAL PRIMARY KEY,
    turn_asset_key  CHAR(36)        NOT NULL UNIQUE,
    episode_id      BIGINT          NOT NULL REFERENCES episode(id),
    turn_index      INTEGER         NOT NULL,
    speaker         VARCHAR(32)     NOT NULL,
    emotion         VARCHAR(32)     NOT NULL,
    content_hash    CHAR(64)        NOT NULL,
    audio_path      TEXT,
    alignment_json  JSONB,
    visual_path     TEXT,
    duration_ms     INTEGER,
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT turn_index_nao_negativo CHECK (turn_index >= 0),
    CONSTRAINT turn_speaker_valido CHECK (speaker IN ('intelectual', 'ira', 'caotico')),
    CONSTRAINT turn_duration_positiva CHECK (duration_ms IS NULL OR duration_ms > 0),
    CONSTRAINT turn_episode_index_unico UNIQUE (episode_id, turn_index)
);

CREATE TABLE review_stage (
    id          SERIAL PRIMARY KEY,
    enumerator  VARCHAR(32) NOT NULL UNIQUE
);

INSERT INTO review_stage (enumerator) VALUES ('SCRIPT'), ('VIDEO');

CREATE TABLE episode_review (
    id          BIGSERIAL PRIMARY KEY,
    review_key  CHAR(36)        NOT NULL UNIQUE,
    episode_id  BIGINT          NOT NULL REFERENCES episode(id),
    stage_id    INTEGER         NOT NULL REFERENCES review_stage(id),
    decision    VARCHAR(16)     NOT NULL,
    reviewer    VARCHAR(64)     NOT NULL,
    notes       TEXT,
    created_at  TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT review_decision_valida CHECK (decision IN ('APPROVED', 'REJECTED'))
);

CREATE TABLE episode_memory (
    id                  BIGSERIAL PRIMARY KEY,
    memory_key          CHAR(36)        NOT NULL UNIQUE,
    episode_id          BIGINT          NOT NULL UNIQUE REFERENCES episode(id),
    locale              VARCHAR(10)     NOT NULL,
    hook_text           TEXT            NOT NULL,
    catchphrases_used   JSONB           NOT NULL DEFAULT '[]'::jsonb,
    callback_ref        VARCHAR(160),
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT memory_locale_valido CHECK (locale IN ('pt-BR', 'en-US'))
);

CREATE INDEX idx_episode_memory_recent
    ON episode_memory (locale, created_at DESC);

CREATE TABLE provider_capability (
    id          SERIAL PRIMARY KEY,
    enumerator  VARCHAR(32) NOT NULL UNIQUE
);

INSERT INTO provider_capability (enumerator) VALUES
    ('LLM'), ('EMBEDDING'), ('INGESTION'), ('TTS'), ('ASR'), ('VISUAL');

CREATE TABLE provider_health (
    id                      SERIAL PRIMARY KEY,
    provider_name           VARCHAR(64)     NOT NULL,
    capability_id           INTEGER         NOT NULL REFERENCES provider_capability(id),
    consecutive_failures    INTEGER         NOT NULL DEFAULT 0,
    cooldown_until          TIMESTAMPTZ,
    daily_calls             INTEGER         NOT NULL DEFAULT 0,
    last_error              TEXT,
    updated_at              TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT provider_cap_unico UNIQUE (provider_name, capability_id),
    CONSTRAINT provider_failures_nao_negativo CHECK (consecutive_failures >= 0),
    CONSTRAINT provider_calls_nao_negativo CHECK (daily_calls >= 0)
);

CREATE TABLE budget_ledger (
    id              BIGSERIAL PRIMARY KEY,
    ledger_key      CHAR(36)        NOT NULL UNIQUE,
    episode_id      BIGINT          REFERENCES episode(id),
    provider_name   VARCHAR(64)     NOT NULL,
    capability_id   INTEGER         NOT NULL REFERENCES provider_capability(id),
    units_consumed  BIGINT          NOT NULL,
    unit_type       VARCHAR(32)     NOT NULL,
    cost_micros     BIGINT          NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT budget_units_nao_negativo CHECK (units_consumed >= 0),
    CONSTRAINT budget_cost_nao_negativo CHECK (cost_micros >= 0)
);

CREATE INDEX idx_budget_ledger_created_at
    ON budget_ledger (created_at);

CREATE TABLE metrics_snapshot (
    id                      BIGSERIAL PRIMARY KEY,
    snapshot_key            CHAR(36)        NOT NULL UNIQUE,
    episode_id              BIGINT          NOT NULL REFERENCES episode(id),
    youtube_video_id        VARCHAR(32)     NOT NULL,
    captured_at             TIMESTAMPTZ     NOT NULL DEFAULT now(),
    views                   BIGINT          NOT NULL DEFAULT 0,
    average_view_percentage NUMERIC(5,2)    NOT NULL DEFAULT 0.00,
    comment_count           BIGINT          NOT NULL DEFAULT 0,
    CONSTRAINT metrics_views_nao_negativo CHECK (views >= 0),
    CONSTRAINT metrics_retention_faixa CHECK (average_view_percentage >= 0 AND average_view_percentage <= 100),
    CONSTRAINT metrics_comments_nao_negativo CHECK (comment_count >= 0)
);
```

### 1.4 Máquina de Estados e Regras de Transição

Os estados existem no banco (`episode_status`), mas **quem decide quais transições são permitidas é exclusivamente o `EpisodeController`**:

```mermaid
stateDiagram-v2
    [*] --> IDEA_FETCHED : "POST /episode"
    IDEA_FETCHED --> SCRIPTED : "Sala de Roteiro OK"
    SCRIPTED --> SCRIPT_APPROVED : "HITL Estagio 1 APPROVED"
    SCRIPTED --> REJECTED : "HITL Estagio 1 REJECTED (final)"
    SCRIPT_APPROVED --> AUDIO_READY : "TTS + Whisper pre-mix + -14 LUFS OK"
    AUDIO_READY --> VISUALS_READY : "VisualRenderer OK"
    VISUALS_READY --> RENDERED : "FFmpeg MP4 9:16 OK"
    RENDERED --> AWAITING_APPROVAL : "Enviado ao Telegram (HITL Estagio 2)"
    AWAITING_APPROVAL --> PUBLISHED : "HITL Estagio 2 APPROVED + YouTube OK (final)"
    AWAITING_APPROVAL --> REJECTED : "HITL Estagio 2 REJECTED (final)"

    IDEA_FETCHED --> FAILED : "Erro apos max_attempts"
    SCRIPT_APPROVED --> FAILED : "Erro apos max_attempts"
    AUDIO_READY --> FAILED : "Erro apos max_attempts"
    VISUALS_READY --> FAILED : "Erro apos max_attempts"
    AWAITING_APPROVAL --> FAILED : "Erro de upload apos max_attempts"
    FAILED --> IDEA_FETCHED : "PATCH /episode (retomada sem script)"
    FAILED --> SCRIPT_APPROVED : "PATCH /episode (retomada com script aprovado)"
    FAILED --> AUDIO_READY : "PATCH /episode (retomada com audio valido)"
    FAILED --> VISUALS_READY : "PATCH /episode (retomada com visual valido)"
```

Regras críticas de estado:
* **Estados finais (`PUBLISHED`, `REJECTED`):** qualquer tentativa de transição, edição de turno (`PATCH /episode/{episode_key}/turn/{turn_index}`) ou nova revisão (`POST /episode/{episode_key}/review`) recebe `409 Conflict` (`ASE002002`).
* **Edição de turno em `SCRIPTED` ou `SCRIPT_APPROVED`:** editar um turno via `PATCH /episode/{episode_key}/turn/{turn_index}` recalcula `content_hash` (`SHA-256(speaker + emotion + text + voice_id)`), limpa apenas `audio_path`/`alignment_json`/`visual_path` daquele `turn_index` e retorna o episódio para `SCRIPT_APPROVED` (se estava em estágio posterior de áudio/visual) sem descartar os turnos vizinhos intactos.
* **Modo `auto` (quando habilitado em `settings.yaml` após validação):** os estágios HITL registram `episode_review` com `reviewer="auto_policy"` para manter a mesma trilha auditável sem quebrar a máquina de estados.

### 1.5 ACID, Isolamento e Concorrência

* **Aquisição de *lease* no Worker (`Isolation`):** para impedir que dois workers de Cron processem o mesmo episódio simultaneamente, o `EpisodeRepository.acquire_next_lease()` executa dentro de uma única transação:
  ```sql
  SELECT e.id
  FROM episode e
  JOIN episode_status s ON s.id = e.status_id
  WHERE s.enumerator IN ('IDEA_FETCHED', 'SCRIPT_APPROVED', 'AUDIO_READY', 'VISUALS_READY', 'RENDERED')
    AND (e.lease_until IS NULL OR e.lease_until < now())
    AND e.attempts < e.max_attempts
  ORDER BY e.created_at ASC
  FOR UPDATE OF e SKIP LOCKED
  LIMIT 1;
  ```
  Em seguida atualiza `lease_until = now() + interval '10 minutes'` e faz `commit` antes de iniciar chamadas de rede ou renderização FFmpeg. Ao final do estágio, a gravação de transição de estado + limpeza de `lease_until = NULL` + evento em `episode_status_event` + débito em `budget_ledger` ocorre em **um único `self.session.commit()`** no `controller`.
* **Disjuntor de Orçamento (`budget_ledger`):** antes de qualquer chamada com custo potencial (`cost_micros > 0`), o `BudgetController` soma os gastos do dia/mês dentro da sessão e compara com o teto configurado (`USD 15/mês = 15_000_000 micros`). Se ultrapassar, recusa antes da chamada externa.
* **Regra do `commit` e Sessão:** o middleware `register_session_manager_middleware` abre a sessão no início da requisição, executa `rollback` em caso de exceção e `close` no `finally` — **nunca `commit`**. Somente a última linha do método do `controller` chama `self.session.commit()`.

---

## 2. Endpoints e Contratos (REST, HTTP RFC 9110, Schemas e DTOs)

### 2.1 Convenções HTTP e REST Escolhidas

* **Nomenclatura de rotas:** substantivos em inglês, **singular para item/criação e plural para listagem**, seguindo diretamente o padrão do `bootcamp-base-api` (ex.: `POST /episode`, `GET /episode/{episode_key}`, `GET /episodes`).
* **Zero verbos na URL:** ações de domínio viram criação ou atualização de recurso substantivo (aprovar/rejeitar no HITL = `POST /episode/{episode_key}/review`; re-enfileirar falha = `PATCH /episode/{episode_key}`).
* **Identificadores e query string:** toda rota de item recebe `..._key` (UUIDv4); filtros, ordenação e paginação viajam exclusivamente na query string (`?locale=pt-BR&status=SCRIPTED&limit=20&page=1`).
* **Autenticação interna:** toda rota exceto `GET /health` exige header `INTERNAL-TOKEN` validado no `register_internal_token_middleware`. Em caso de falha, o middleware **retorna** `qi_exception_to_response(ForbiddenNotInternal())` (`403`) em vez de levantar exceção, pois os *exception handlers* rodam mais para dentro.
* **Contrato único de erro (proibido `200 OK` com erro no corpo):** conforme RFC 9110 e padrão QI Tech, o status HTTP entrega a semântica (`4xx` falha do pedido/regra, `5xx` falha interna/não tratada) e o JSON de erro carrega sempre os mesmos **4 campos** vindos de `src/errors/`:

```json
{
  "title": "Episode Final Status",
  "description": "Episode 3b7e41d0-9f1c-4a04-a028-e9d2c52b84db is in final status PUBLISHED and cannot be modified.",
  "translation": "O episódio já está em estado final (PUBLISHED) e não pode ser alterado.",
  "code": "ASE002002"
}
```

### 2.2 Catálogo de Endpoints

| Método | Rota | Propósito | Sucesso | Erros Esperados |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/health` | Healthcheck público (liveness + ping DB) | `200` | `503` |
| `POST` | `/topic` | Registra pauta curada com ancoragem factual e dedup | `201` (`topic_key`) | `400`, `403`, `409`, `422` |
| `GET` | `/topic/{topic_key}` | Detalha pauta por chave externa | `200` (`TopicDTO`) | `403`, `404` |
| `GET` | `/topics` | Lista pautas paginadas (`?status=&limit=20&page=1`) | `200` | `400`, `403` |
| `POST` | `/episode` | Cria episódio (`IDEA_FETCHED`) para `topic_key` + `locale` | `201` (`episode_key`) | `400`, `403`, `404`, `409`, `422` |
| `GET` | `/episode/{episode_key}` | Retorna episódio completo (turnos, eventos, custo) | `200` (`EpisodeDTO`) | `403`, `404` |
| `GET` | `/episodes` | Lista episódios paginados (`?locale=&status=&limit=20&page=1`) | `200` | `400`, `403` |
| `PATCH` | `/episode/{episode_key}` | Re-enfileira episódio `FAILED` para retomada idempotente | `200` (`EpisodeDTO`) | `400`, `403`, `404`, `409` |
| `PATCH` | `/episode/{episode_key}/turn/{turn_index}` | Edita 1 turno e invalida apenas seu `content_hash` | `200` (`TurnDTO`) | `400`, `403`, `404`, `409`, `422` |
| `POST` | `/episode/{episode_key}/review` | Registra decisão HITL (`SCRIPT` ou `VIDEO`: `APPROVED`/`REJECTED`) | `201` (`ReviewDTO`) | `400`, `403`, `404`, `409`, `422` |
| `GET` | `/providers/health` | Estado atual dos circuit breakers por provedor/capacidade | `200` | `403` |
| `PATCH` | `/provider/{provider_name}/health` | Reseta manualmente `cooldown_until` de um provedor | `200` | `400`, `403`, `404` |
| `GET` | `/budget/summary` | Consolidado de gastos (`?period=daily\|monthly`) em micro-USD | `200` | `400`, `403` |
| `POST` | `/episode/{episode_key}/metrics_snapshot` | Persiste snapshot semanal do YouTube Analytics | `201` (`snapshot_key`) | `400`, `403`, `404`, `409` |
| `GET` | `/episode/{episode_key}/metrics_snapshots` | Histórico de métricas do episódio (`?limit=20&page=1`) | `200` | `403`, `404` |

### 2.3 Schemas JSON de Entrada (`src/schemas/*.json`)

Todo endpoint de escrita é validado pelo decorator `@SchemaHandler.validate("<arquivo>.json")` **antes** do `controller` rodar, sempre com `"additionalProperties": false`:

**`src/schemas/post_topic.json` (contrato `TopicBrief`):**
```json
{
  "title": "PostTopic",
  "type": "object",
  "properties": {
    "title": { "type": "string", "minLength": 10, "maxLength": 280 },
    "summary": { "type": "string", "minLength": 20, "maxLength": 2000 },
    "source_urls": {
      "type": "array",
      "minItems": 1,
      "maxItems": 5,
      "items": { "type": "string", "pattern": "^https?://.+" }
    },
    "verified_facts": {
      "type": "array",
      "minItems": 1,
      "maxItems": 8,
      "items": { "type": "string", "minLength": 5, "maxLength": 300 }
    },
    "published_at": { "type": "string", "pattern": "^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}Z$" },
    "max_age_hours": { "type": "integer", "minimum": 1, "maximum": 72 },
    "brand_safety_score": { "type": "number", "minimum": 0, "maximum": 1 },
    "friction_score": { "type": "number", "minimum": 0, "maximum": 1 },
    "global_appeal": { "type": "boolean" },
    "dedup_fingerprint": { "type": "string", "pattern": "^[a-f0-9]{64}$" }
  },
  "required": [
    "title", "summary", "source_urls", "verified_facts",
    "published_at", "max_age_hours", "brand_safety_score",
    "friction_score", "global_appeal", "dedup_fingerprint"
  ],
  "additionalProperties": false
}
```

**`src/schemas/post_episode.json`:**
```json
{
  "title": "PostEpisode",
  "type": "object",
  "properties": {
    "topic_key": { "type": "string", "pattern": "^[0-9a-f-]{36}$" },
    "locale": { "type": "string", "enum": ["pt-BR", "en-US"] }
  },
  "required": ["topic_key", "locale"],
  "additionalProperties": false
}
```

**`src/schemas/post_episode_review.json`:**
```json
{
  "title": "PostEpisodeReview",
  "type": "object",
  "properties": {
    "stage": { "type": "string", "enum": ["SCRIPT", "VIDEO"] },
    "decision": { "type": "string", "enum": ["APPROVED", "REJECTED"] },
    "reviewer": { "type": "string", "minLength": 2, "maxLength": 64 },
    "notes": { "type": "string", "maxLength": 500 }
  },
  "required": ["stage", "decision", "reviewer"],
  "additionalProperties": false
}
```

**`src/schemas/patch_episode_turn.json`:**
```json
{
  "title": "PatchEpisodeTurn",
  "type": "object",
  "properties": {
    "text": { "type": "string", "minLength": 3, "maxLength": 220 },
    "emotion": { "type": "string", "enum": ["neutro", "falando", "indignado", "desprezo", "chocado"] },
    "tts_style": { "type": "string", "minLength": 3, "maxLength": 120 },
    "interrupt_prev_ms": { "type": "integer", "minimum": 0, "maximum": 400 },
    "reaction_cutaway": {
      "type": ["object", "null"],
      "properties": {
        "speaker": { "type": "string", "enum": ["intelectual", "ira", "caotico"] },
        "emotion": { "type": "string", "enum": ["neutro", "falando", "indignado", "desprezo", "chocado"] },
        "duration_ms": { "type": "integer", "minimum": 400, "maximum": 1200 }
      },
      "required": ["speaker", "emotion", "duration_ms"],
      "additionalProperties": false
    },
    "sfx": { "type": ["string", "null"], "enum": ["vine_boom", "sigh", "record_scratch", "coffee_sip", null] }
  },
  "minProperties": 1,
  "additionalProperties": false
}
```

### 2.4 Contrato Interno de Roteiro (Pydantic `EpisodeScript`) e DTOs (`src/dtos/`)

O output da Sala de Roteiro (3 passos: *Beat Sheet -> Draft -> Crítico/Punch-Up*) é validado via Pydantic antes de ser persistido em `episode.script_json`:
* `6 <= len(turns) <= 10`
* `120 <= total_words <= 160`
* `words_in_turn <= 22` para todo turno
* `42 <= estimated_duration_s <= 58`

Exemplo de payload interno `script_json`:
```json
{
  "headline_card": "Empresa zera vagas junior por causa de IA",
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
      "reaction_cutaway": { "speaker": "ira", "emotion": "indignado", "duration_ms": 650 },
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

Nos DTOs (`src/dtos/episode_dto.py`), aplicam-se `deepcopy` antes de transformar o `model` e exposição exclusiva de `..._key`:
* `EpisodeDTO.only_obj_key(episode)` → `{"episode_key": "3b7e41d0-..."}` (retorno de `POST /episode`, `201 Created`).
* `EpisodeDTO.obj_to_dict(episode)` → campos planos com `episode_key`, `topic_key`, `locale`, `status` (texto do enumerador `episode.status.enumerator`), `headline_card`, `total_cost_usd` (`round(total_cost_micros / 1_000_000, 6)`), `turns` e `status_events`.

### 2.5 Catálogo de Erros (`src/errors/`)

| Código | HTTP Status | Título (`title`) | Quando o `controller` ou `middleware` retorna |
| :--- | :--- | :--- | :--- |
| `ASE000001` | `400` | `Invalid Request Schema` | Corpo JSON viola `src/schemas/*.json` ou query string inválida. |
| `ASE000002` | `403` | `Forbidden Not Internal` | Header `INTERNAL-TOKEN` ausente ou inválido. |
| `ASE001001` | `404` | `Topic Not Found` | `topic_key` inexistente no banco. |
| `ASE001002` | `409` | `Duplicated Topic` | `dedup_fingerprint` já existe ou similaridade `fastembed >= 0.88`. |
| `ASE001003` | `422` | `Topic Expired Or Unsafe` | Pauta excede `max_age_hours` (36h) ou `brand_safety_score < 0.70`. |
| `ASE002001` | `404` | `Episode Not Found` | `episode_key` inexistente no banco. |
| `ASE002002` | `409` | `Invalid Episode Transition` | Episódio em estado final (`PUBLISHED`/`REJECTED`) ou transição não permitida. |
| `ASE002003` | `409` | `Duplicated Episode Locale` | Já existe episódio para o par `(topic_id, locale)`. |
| `ASE002004` | `422` | `Script Budget Violated` | Edição de turno ou roteiro viola `120–160` palavras ou `> 22` palavras no turno. |
| `ASE002005` | `404` | `Turn Not Found` | `turn_index` inexistente no episódio. |
| `ASE003001` | `422` | `Budget Cap Exceeded` | Teto diário ou mensal no `budget_ledger` atingido antes da chamada paga. |
| `ASE004001` | `502` | `External Provider Unavailable` | Todos os provedores do `ProviderChain` falharam ou estão em `cooldown_until`. |
| `ASE005001` | `503` | `Service Unavailable` | Banco de dados inacessível no `/health`. |

---

## 3. Fluxos (Caminho Feliz, Alternativo e de Erro)

Todos os fluxos abaixo seguem as **6 regras QI Tech**: um verbo por caixa, sequencial, `Sim`/`Não` explícitos nas bifurcações, caminho feliz em eixo direto e alternativas/erros saindo lateralmente, estado da entidade indicado em toda gravação e nomes exatos de rotas e status.

### 3.1 Fluxo 1 — Ingestão, Curadoria e Criação de Episódio (`POST /topic` + `POST /episode`)

```mermaid
flowchart TD
    A["Worker coleta RSS / Trends / Reddit"] --> B["Calcular embedding fastembed e fingerprint"]
    B --> C{"Pauta fresca <= max_age_hours e brand_safety >= 0.70?"}
    C -->|"Nao"| D["Registrar topic status DISCARDED / 422 ASE001003"]
    C -->|"Sim"| E{"Similaridade < 0.88 e fingerprint unico?"}
    E -->|"Nao"| F["Rejeitar duplicata / 409 ASE001002"]
    E -->|"Sim"| G["Gravar topic status QUALIFIED (201 topic_key)"]
    G --> H{"Existe episodio para (topic_id, locale)?"}
    H -->|"Sim"| I["Recusar / 409 ASE002003"]
    H -->|"Nao"| J["Gravar episode status IDEA_FETCHED + evento inicial"]
    J --> K["Retornar 201 EpisodeDTO.only_obj_key"]
```

Visão de sequência HTTP entre Worker/Curador, Control Plane API e PostgreSQL para criação de episódio:

```mermaid
sequenceDiagram
    participant W as "Worker (Curador)"
    participant API as "Control Plane API"
    participant DB as "PostgreSQL 16"
    W->>API: "POST /episode (topic_key, locale) + INTERNAL-TOKEN"
    API->>DB: "SELECT topic WHERE topic_key = ..."
    alt "topic_key nao existe"
        API-->>W: "404 ASE001001 (Topic Not Found)"
    end
    API->>DB: "SELECT episode WHERE topic_id = ... AND locale = ..."
    alt "par (topic_id, locale) ja existe"
        API-->>W: "409 ASE002003 (Duplicated Episode Locale)"
    end
    API->>DB: "INSERT episode (IDEA_FETCHED) + INSERT episode_status_event + COMMIT"
    API-->>W: "201 Created { episode_key }"
```

### 3.2 Fluxo 2 — Sala de Roteiro (3 Passos) e HITL Estágio 1

```mermaid
flowchart TD
    A["Worker adquire lease em IDEA_FETCHED (FOR UPDATE SKIP LOCKED)"] --> B["Consultar ultimos 15 registros de episode_memory"]
    B --> C["Verificar teto no budget_ledger"]
    C -->|"Estourado"| D["Recusar chamada / 422 ASE003001 e liberar lease"]
    C -->|"OK"| E["Executar 3 passos LLM via ProviderChain (Gemini -> Groq -> OpenRouter)"]
    E -->|"Erro 429/5xx em todos"| F["Atualizar provider_health cooldown_until e incrementar attempts"]
    F -->|"attempts >= max_attempts"| G["Gravar episode status FAILED + evento"]
    E -->|"OK"| H{"Pydantic EpisodeScript valido (120-160 palavras, <=22/turno)?"}
    H -->|"Nao"| F
    H -->|"Sim"| I["Gravar script_json + episode status SCRIPTED + episode_memory"]
    I --> J["Bot Telegram envia roteiro ao revisor"]
    J --> K{"Decisao humana?"}
    K -->|"Editar turno"| L["PATCH /episode/{key}/turn/{idx} (recalcula hash, mantem SCRIPTED)"]
    L --> J
    K -->|"REJECTED"| M["POST /review (SCRIPT, REJECTED) -> episode status REJECTED (final)"]
    K -->|"APPROVED"| N["POST /review (SCRIPT, APPROVED) -> episode status SCRIPT_APPROVED"]
```

### 3.3 Fluxo 3 — Engenharia de Áudio Pré-Mix e Renderização Visual

Este fluxo garante a **ordem crítica anti-dessincronia** e a **regra de fallback por episódio inteiro**:

```mermaid
flowchart TD
    A["Worker adquire lease em SCRIPT_APPROVED"] --> B["Para cada turno: verificar content_hash em episode_turn_asset"]
    B -->|"Hash igual e WAV existe"| C["Reaproveitar WAV e alignment_json do cache"]
    B -->|"Novo ou alterado"| D["Sintetizar TTS por turno (Edge-TTS -> Kokoro -> Piper para o episodio inteiro)"]
    D -->|"Falha total"| E["Incrementar attempts / gravar FAILED se esgotar"]
    D -->|"OK"| F["Aplicar trim silencio >140ms e normalizar turno"]
    F --> G["Rodar Whisper por turno ISOLADO antes de mixar (Groq -> faster-whisper -> proporcional)"]
    G --> H["Gravar episode_turn_asset (audio_path, alignment_json, duration_ms)"]
    C --> I["Calcular offsets deterministicos: start_ms[i] = end_ms[i-1] - interrupt_prev_ms[i]"]
    H --> I
    I --> J["Gerar legendas .ass coloridas por personagem"]
    J --> K["Mixar BGM ducking -22dB + SFX limiter -> master -14 LUFS / -1 dBTP"]
    K --> L["Gravar episode status AUDIO_READY + evento"]
    L --> M["Selecionar VisualRenderer para o episodio inteiro (Tier 1 Lip-Sync ou Tier 2 Sprite 3D Reativo)"]
    M --> N["Gerar card manchete (0-3s), cutaways e quadros RMS (~60ms)"]
    N --> O["Gravar episode status VISUALS_READY + evento"]
    O --> P["Compor MP4 1080x1920 9:16 via FFmpeg"]
    P --> Q["Gravar render_path + episode status RENDERED + evento"]
```

### 3.4 Fluxo 4 — HITL Estágio 2, Publicação Multi-Canal e Métricas

```mermaid
flowchart TD
    A["Worker adquire lease em RENDERED"] --> B["Gravar episode status AWAITING_APPROVAL + evento"]
    B --> C["Bot Telegram envia MP4 + resumo FinOps (budget_ledger)"]
    C --> D{"POST /episode/{key}/review (stage=VIDEO)"}
    D -->|"REJECTED"| E["Gravar episode status REJECTED (final) + evento"]
    D -->|"APPROVED"| F["Selecionar projeto GCP isolado do locale (BR ou US) + jitter de horario"]
    F --> G["Enviar video para YouTube Data API v3 (1.600 units, flag sintetico, private/unlisted se pre-auditoria)"]
    G -->|"Erro 429/5xx"| H["Incrementar attempts / gravar FAILED se atingir max_attempts (502 ASE004001)"]
    G -->|"OK"| I["Gravar youtube_video_id + episode status PUBLISHED (final) + evento"]
    I --> J["Job semanal consulta YouTube Analytics -> POST /episode/{key}/metrics_snapshot"]
```

---

## 4. Decisões e Trade-offs

Para cada decisão, documentamos o preço real da alternativa descartada, o cenário em que ela venceria e por que "não fazer nada" não atende o problema.

### 4.1 PostgreSQL 16 (Docker Compose) vs. SQLite WAL vs. Não Fazer Nada

* **Proposta:** adotar **PostgreSQL 16** em container no `docker-compose.yml` com `database/database.sql` como fonte única do schema.
* **Alternativa descartada — SQLite em WAL mode:**
  * *Preço real:* SQLite trava o arquivo inteiro durante escritas simultâneas, não suporta `SELECT ... FOR UPDATE SKIP LOCKED` nativo (exigindo *polling* com *retry* de lock no app), tem tipagem dinâmica (fraca para `NUMERIC`/`TIMESTAMPTZ`) e diverge do padrão de produção `bootcamp-base-api`.
  * *Quando venceria:* em deploy *single-process* em uma VPS minúscula (`< 512 MB` de RAM) sem Docker, onde economizar ~120 MB de RAM do Postgres supera o custo de lock em disco.
* **Por que "não fazer nada" (arquivos JSON locais em pastas de estado) foi descartado:** arquivos JSON não oferecem atomicidade multi-tabela (atualizar status + evento + FinOps juntos) nem isolamento contra dois processos Cron lendo a mesma pasta no mesmo segundo.

### 4.2 Monólito Modular + Worker Especializado vs. Scripts Monolíticos vs. Microsserviços Distribuídos

* **Proposta:** adotar um **Monólito Modular** em camadas (`base-service` + `src/ports/`) com dois *entrypoints* operacionais no mesmo repositório e banco — **Control Plane API** (`api`, leve) e **Pipeline Worker** (`worker`, CPU-bound) — somados ao **Bot Telegram** como cliente HTTP externo com `INTERNAL-TOKEN`, empacotados em um **`Dockerfile` multi-stage** (`target: api` vs. `target: worker`).
* **Esclarecimento arquitetural (por que NÃO é o anti-pattern *Shared Database*):** `api` e `worker` não são serviços de domínios distintos disputando tabelas alheias; são dois pontos de entrada (HTTP síncrono vs. execução assíncrona com *lease*) do **mesmo serviço e do mesmo modelo de domínio**, compartilhando exatamente os mesmos `controllers/`, `repositories/` e `models/`. O único consumidor externo (Telegram Bot) conversa apenas via contrato HTTP, preservando o encapsulamento.
* **Fundamentação e referências:**
  * **Martin Fowler (*MonolithFirst*, *Microservice Premium*):** microsserviços impõem um custo fixo elevado (rede, serialização, observabilidade distribuída, consistência eventual) que só se paga acima de um limiar alto de complexidade; iniciar por um monólito bem modularizado entrega maior velocidade e confiabilidade.
  * **Melvin Conway (Lei de Conway):** arquiteturas espelham a estrutura de comunicação do time; para 1–3 pessoas e 4 vídeos/dia (~1 execução a cada 6h), dividir em múltiplos serviços cria múltiplas implantações para o mesmo time operar.
  * **Simon Brown (*Modular Monoliths*):** fronteiras lógicas claras dentro de um único deploy evitam construir um *Distributed Monolith* (acoplamento alto somado à latência de rede).
  * **Sam Newman (*Building Microservices*):** microsserviços reais exigem *Database per Service*; aqui, uma transição como `SCRIPT_APPROVED → AUDIO_READY` atualiza estado, `episode_status_event`, `episode_turn_asset` e `budget_ledger` em um único `COMMIT` ACID, que em microsserviços exigiria Sagas e *Outbox Pattern*.
  * **Mark Richards & Neal Ford (*Fundamentals of Software Architecture*):** transformar chamadas locais em chamadas distribuídas introduz as falácias de rede e modos de falha parcial sem ganho real neste volume.
* **Alternativa descartada — Scripts Cron monolíticos falando direto com o banco:**
  * *Preço real:* acelera o protótipo inicial, mas duplica regras de transição entre o bot do Telegram e os scripts, impede testes de contrato HTTP via `TestClient` e mistura regra de negócio com SQL.
  * *Quando venceria:* em um experimento descartável de 1 pessoa sem HITL remoto e sem auditoria de contrato HTTP.
* **Alternativa descartada — Microsserviços separados por estágio (`ingestion`, `script`, `audio`, `video`, `publish`) com broker (RabbitMQ/Kafka):**
  * *Preço real:* exige múltiplos bancos/esquemas, *broker* de mensagens, Sagas para consistência, *tracing* distribuído e *contract testing* para atender apenas 4 vídeos/dia, consumindo memória e tempo operacional desproporcionais ao teto de USD 0–15/mês.
  * *Quando venceria:* acima de ~50–100 vídeos/dia com múltiplos times autônomos ou necessidade de *autoscaling* dedicado de GPUs em nuvem para renderização.
* **Por que "não fazer nada" (um único processo síncrono) foi descartado:** executar síntese de TTS, Whisper e FFmpeg (30–90s) dentro da thread HTTP travaria a API e o bot do Telegram durante a renderização.

### 4.3 Alinhamento Whisper Pré-Mix por Turno vs. Pós-Mix no Áudio Completo

* **Proposta:** gerar/trimmar/normalizar cada turno isoladamente, rodar Whisper **por turno antes da mixagem**, calcular offsets determinísticos (`start_ms[i] = end_ms[i-1] - interrupt_prev_ms[i]`) e montar o `.ass` colorido por falante.
* **Alternativa descartada — Whisper no áudio final já mixado:**
  * *Preço real:* durante as sobreposições (`interrupt_prev_ms` de 150–250ms) e com BGM/SFX no fundo, o Whisper funde sílabas de dois personagens e gera timestamps fora de ordem, quebrando o destaque palavra-a-palavra e os cortes de câmera.
  * *Quando venceria:* apenas em monólogos de 1 único locutor sem trilha sonora nem interrupções.
* **Por que "não fazer nada" (estimar timestamps por proporção de caracteres desde o início) foi descartado:** a cadência de fala varia por emoção (`ira` acelerada vs. `intelectual` arrastado), gerando deriva progressiva de >1 segundo no final do Short.

### 4.4 Motor Visual Free-First (`Sprite 3D Reativo` Tier 2 + Interface Plugável) vs. Lip-Sync Comercial vs. Vídeo Generativo

* **Proposta:** `VisualRenderer` plugável com **Tier 2 garantido a USD 0** via **Sprite 3D Reativo ("PNGTuber 3D")** em FFmpeg (5 expressões × 3 estados de boca guiados por RMS a ~60ms + piscada + micro-tremor/zoom, com enquadramento travado) e **Tier 1 opcional** (LivePortrait/MuseTalk apenas no falante ativo com loops ociosos pré-cacheados para ouvintes).
* **Alternativa descartada — API comercial de Lip-Sync (SyncLabs/HeyGen/Hedra):**
  * *Preço real:* a 120 vídeos/mês (~100 min/mês), APIs comerciais custam dezenas a centenas de dólares/mês e não oferecem cota gratuita sustentável, inviabilizando a meta de USD 0–15/mês.
  * *Quando venceria:* após monetização comprovada do canal ou em operação B2B com orçamento dedicado por vídeo.
* **Alternativa descartada — Vídeo Generativo (Image/Text-to-Video):**
  * *Preço real:* além do custo prohibitivo, personagens mudam de rosto/roupa entre cortes, destruindo o ativo principal do produto (elenco recorrente reconhecível).
  * *Quando venceria:* para B-roll abstrato sem personagens recorrentes.
* **Por que "não fazer nada" (imagens estáticas sem animação de boca) foi descartado:** retratos completamente imóveis perdem retenção nos primeiros 3 segundos de feed vertical.

### 4.5 `ProviderChain` com Fallback por Episódio Inteiro e Circuit Breaker (`provider_health`)

* **Proposta:** cadeias gratuitas + fallback local em todas as capacidades, com disjuntor persistido em `provider_health` (após 3 falhas consecutivas ou `429`, grava `cooldown_until` de +15 min ou até `00:00 UTC`). **Regra de ouro:** nunca trocar TTS nem `VisualRenderer` no meio de um episódio; se falhar no turno 4, o fallback recomeça/vale para o episódio inteiro.

| Camada | Primário (Grátis) | Fallback 1 (Grátis) | Fallback 2 (Local / Infinito) | Granularidade |
| :--- | :--- | :--- | :--- | :--- |
| **LLM (Curador + Roteiro)** | Gemini Flash (AI Studio free) | Groq (`llama-3.3-70b` / Qwen free) | OpenRouter `:free` / Mistral free | Por chamada |
| **Embeddings (Dedup)** | `fastembed` / MiniLM local (CPU, ~120MB) | Gemini Embedding free | TF-IDF + fuzzy match local | Por chamada |
| **Ingestão de Pautas** | Google Trends RSS + Google News RSS | Reddit `.json` / RSS | Feeds RSS diretos (G1, UOL, Verge, HN) | Por fonte |
| **TTS (Vozes)** | Gemini Native TTS (`3.8-flash-tts` → `3.8-flash-lite-tts` → `3.1-flash-tts-preview` → `2.5-flash-preview-tts`, pacing + retry 429 RPM) | Qwen3-TTS 0.6B local (`mlx-audio` Apple Silicon, opcional) | Kokoro-82M / Piper local CPU | **Episódio inteiro** |
| **Alinhamento (`.ass`)** | Groq Whisper (`whisper-large-v3-turbo`) | `faster-whisper` local (`small`/`base` int8) | Proporcional por duração do turno | Por turno |
| **Visual / Animação** | Lip-Sync leve (GPU local / cota grátis) | **Sprite 3D Reativo** (FFmpeg CPU, USD 0) | — | **Episódio inteiro** |
| **Infra & Storage** | Oracle Cloud Free Tier (ARM 4 vCPU / 24GB) ou local | Cloudflare R2 Free Tier (10 GB) | Disco local com limpeza pós-publicação | — |

* **Alternativa descartada — Fallback por turno em TTS:**
  * *Preço real:* um personagem mudaria de voz no meio da mesma discussão, quebrando a ilusão de elenco.
  * *Quando venceria:* apenas em vídeos de compilação com narradores distintos por bloco.
* **Alternativa descartada — Edge-TTS como provedor primário:**
  * *Preço real:* nos testes da Semana 2, o Edge-TTS apresentou prosódia robótica e falhou no *code-switching* natural entre português brasileiro e termos técnicos em inglês (*valuation*, *mindset*). Foi substituído pela cascata gratuita `Gemini Native TTS` (`tts_style` com direção de atuação por turno), combinada com *step-level checkpointing* por turno (`episode_turn_asset`), distinção entre `429 RPM` (espera `retryDelay`) e `429 RPD` (abre circuit breaker) e *pacing* cooperativo.
* **Por que "não fazer nada" (provedor único sem circuit breaker) foi descartado:** um `429` estrutural no Gemini ou indisponibilidade externa travaria a fila inteira de 4 vídeos/dia em loop de tentativas.

### 4.6 Isolamento de Canais, 2 Projetos GCP e Rampa de Cadência (`1+1/dia` → `2+2/dia`)

* **Proposta:** canais 100% separados por idioma (`pt-BR` e `en-US`), **1 projeto GCP por idioma** (dobrando a cota gratuita da YouTube Data API v3 de `10.000` para `20.000 units/dia`, onde 4 uploads consomem `6.400 units/dia`), início em `1+1/dia` nas Semanas 1–2 subindo para `2+2/dia` na Semana 3+ com *jitter* aleatório no horário de postagem, e pedido de auditoria da YouTube API aberto na Semana 1 (operando em `private`/`unlisted` + 1 toque no Studio até a aprovação).
* **Alternativa descartada — Canal único bilíngue e 1 projeto GCP desde o dia 1:**
  * *Preço real:* misturar PT-BR e EN-US no mesmo canal confunde o algoritmo de entrega inicial e derruba o CTR dos dois idiomas; 1 único projeto GCP deixa pouca folga para métricas e retentativas em `10.000 units/dia`.
  * *Quando venceria:* nunca para canais de massa multi-idioma; só faria sentido em canal pessoal focado em audiência bilíngue específica.
* **Por que "não fazer nada" (lançar direto com 4 vídeos/dia em conta recém-criada) foi descartado:** contas novas entrando com 2+ uploads automatizados/dia caem com frequência na faixa de distribuição limitada anti-spam (`0–200 views`).

### 4.7 Inversão de Dependência (`src/ports/`) e Arquitetura Evolutiva

* **Proposta:** combinar as camadas do `base-service` com **Ports & Adapters** (Alistair Cockburn, *Arquitetura Hexagonal*; Robert C. Martin, *Clean Architecture*), definindo interfaces `typing.Protocol` em `src/ports/` para todas as capacidades plugáveis (`LLMProvider`, `EmbeddingProvider`, `TTSProvider`, `ASRProvider`, `VisualRenderer`, `HITLMessenger`, `EpisodeControlPlane`), de modo que `controllers/` e `ProviderChain` dependam exclusivamente de abstrações — nunca de `GeminiTTSConnector`, `TelegramConnector` ou SDKs externos.
* **Gatilho objetivo de evolução (*Fitness Functions* — Neal Ford, *Building Evolutionary Architectures*):** esta RFC mantém o Monólito Modular enquanto a carga for de **4 vídeos/dia** em CPU local/Oracle Free Tier. Caso o projeto ultrapasse **50–100 vídeos/dia** ou passe a exigir **GPU em nuvem com *autoscaling*** para *Lip-Sync* neural (Tier 1), o caminho de extração já nasce pronto pelas costuras atuais (`episode_turn_asset`, `content_hash`, estados `SCRIPT_APPROVED → AUDIO_READY → VISUALS_READY → RENDERED` e `src/ports/`): extrai-se **apenas o *Media Render Service*** como worker remoto assíncrono, mantendo todo o Control Plane (`Topic`, `Episode`, HITL, FinOps, `Metrics`) no monólito. Da mesma forma, como o Bot Telegram opera como **cliente HTTP puro** via `INTERNAL-TOKEN`, um **React Web Studio** (Fase 2 / Pós-Go-Live) pode ser acoplado sobre a mesma Control Plane API (`GET /episodes`, `PATCH /episode/{key}/turn/{idx}`, `POST /episode/{key}/review`, preview 9:16 sem limite de 50 MB do Telegram e painel FinOps) sem alterar nenhuma linha do backend nem dos workers.
* **Alternativa descartada — Acoplar os `controllers/` diretamente às classes concretas de `connectors/` e `engines/`:**
  * *Preço real:* exige menos arquivos no início, mas acopla a lógica de negócio a bibliotecas específicas (`edge-tts`, `faster-whisper`, SDKs) e dificulta mocks limpos nos testes unitários.
  * *Quando venceria:* apenas em scripts de automação descartáveis sem requisito de fallback multi-provedor.
* **Por que "não fazer nada" (regras de fallback espalhadas dentro dos *connectors*) foi descartado:** mistura retry/circuit breaker com transporte HTTP, violando a regra de ouro de que `connector` apenas liga para fora, impõe `TIMEOUT` e devolve o payload.

---

## 5. Arquitetura de Código, Padrão de Camadas (`base-service`), Testes e Plano de Implementação

### 5.1 Matriz de Responsabilidades das Camadas

Adotamos estritamente a separação de responsabilidades do `bootcamp-base-api`: a seta anda em um sentido só (`resources -> controllers -> repositories -> models`), com `connectors/` e `engines/` saindo lateralmente a partir do `controller` **através das abstrações definidas em `src/ports/`** (*Inversão de Dependência*).

| Camada | Pergunta que responde | O que NÃO faz |
| :--- | :--- | :--- |
| `src/app.py` | Quais rotas e middlewares existem? | Não contém regra de negócio nem formata resposta. |
| `src/middlewares/` | O que vale para toda requisição? | Não conhece rota específica de negócio (só `BYPASS_ENDPOINTS`). |
| `src/schemas/` | Esse JSON de entrada tem a forma certa? | Não fala com banco nem decide regra de negócio. |
| `src/resources/` | Como isso entra e sai em HTTP (status `200`/`201`)? | Não tem `if` de negócio, nem SQL, nem chama `connector`. |
| `src/controllers/` | **Pode ou não pode?** Qual a ordem do fluxo e quando dar `commit`? | Não escreve SQL bruto, não sabe que existe HTTP e não importa `connector`/`engine` concreto diretamente (usa `ports/`). |
| `src/ports/` | Quais contratos (`Protocol`) as capacidades plugáveis (`LLM`, `Embedding`, `TTS`, `ASR`, `Visual`) precisam cumprir? | Não contém implementação nem dependência de SDK/rede/FFmpeg. |
| `src/repositories/` | Como busco e guardo no banco (e onde nasce o `..._key`)? | Não decide se a operação era permitida nem dá `commit`. |
| `src/models/` | Como a tabela PostgreSQL é espelhada em Python? | Não contém regra de negócio e nunca sai direto na resposta. |
| `src/dtos/` | O que sai na resposta e com qual nome (`deepcopy`)? | Não consulta banco nem decide regra. |
| `src/connectors/` | Como falo com um serviço externo (URL, `TIMEOUT` obrigatório, parse) implementando uma `port`? | Não decide regra de negócio nem toca no nosso banco. |
| `src/engines/` | Como executo processamento CPU local puro (FFmpeg, Pillow, RMS, `fastembed`) implementando uma `port`? | Não conhece HTTP nem SQL; recebe caminhos/dados e devolve artefatos. |
| `src/errors/` | Qual o código `ASE...`, status HTTP e mensagem traduzida de uma falha? | Não contém fluxo de negócio. |
| `src/workers/` | Como o loop de Cron e o Bot Telegram acionam os fluxos? | Bot só chama a API via HTTP; Worker adquire *lease* e chama `controllers`. |

### 5.2 Ordem dos Middlewares ("Cascas de Cebola")

A ordem de registro em `src/app.py` é regra estrutural:

1. `register_request_context_middleware(application)` — gera `request_id` único e contexto da requisição.
2. `register_request_logger_middleware(application)` — registra entrada/saída **antes** da checagem de token, garantindo log inclusive de tentativas recusadas (`403`).
3. `register_internal_token_middleware(application)` — valida `INTERNAL-TOKEN` (exceto `BYPASS_ENDPOINTS` como `/health`). Se inválido, retorna `qi_exception_to_response(ForbiddenNotInternal())` diretamente.
4. `register_session_manager_middleware(application)` — camada mais interna (banco só abre para quem passou pela segurança): injeta a sessão no contexto, executa `rollback()` em exceções e `close()` no `finally`, **nunca `commit()`**.

### 5.3 Estrutura Alvo do Repositório

```text
agenticShortsEngine/
├── docs/
│   └── RFC-0001-agentic-shorts-engine.md
├── database/
│   └── database.sql                  # DDL PostgreSQL 16 (tabelas, constraints, enumeradores, indices)
├── config/
│   ├── settings.yaml                 # Cadencia, hitl_mode, tetos FinOps e cadeias de fallback
│   ├── locales/
│   │   ├── pt_br.yaml                # Referencias culturais, vozes e projeto GCP BR
│   │   └── en_us.yaml                # Referencias culturais, vozes e projeto GCP US
│   └── personas/
│       ├── intelectual.yaml
│       ├── ira.yaml
│       └── caotico.yaml
├── assets/
│   ├── sprites_3d/                   # 5 expressoes x 3 estados de boca (enquadramento travado)
│   ├── backgrounds/                  # Fundos fotograficos desfocados rotativos
│   ├── sfx/                          # Efeitos sonoros pontuais
│   └── bgm/                          # Trilhas de fundo rotativas
├── src/
│   ├── app.py                        # create_app(), registro de middlewares, rotas e exception handlers
│   ├── constants.py
│   ├── database.py                   # Engine SQLAlchemy, Context e SessionLocal
│   ├── middlewares/
│   ├── schemas/                      # JSON Schemas (additionalProperties: false)
│   ├── resources/                    # Portas de entrada HTTP (<= ~5 linhas por metodo)
│   ├── controllers/                  # Regras de negocio, maquina de estados e commit()
│   ├── ports/                        # Contratos typing.Protocol (LLM, Embedding, TTS, ASR, Visual, HITL)
│   ├── repositories/                 # Unica camada com queries SQLAlchemy e geracao de uuid4()
│   ├── models/                       # Espelhos das tabelas (status importado antes das entidades)
│   ├── dtos/                         # Traducao model -> dict plano (deepcopy) e presenters HITL
│   ├── connectors/                   # Clientes HTTP externos (Gemini, Groq, Telegram, ControlPlaneClient)
│   ├── engines/                      # FFmpeg, alinhamento pre-mix, .ass, Sprite 3D, Feature Hashing
│   ├── errors/                       # Excecoes tipadas ASE... (title, description, translation, code)
│   ├── utils/                        # Loaders YAML/Pydantic, logger JSON, hash SHA-256
│   └── workers/
│       ├── week1_runner.py           # Runner E2E da Semana 1 (RSS -> Curador -> Writers' Room)
│       ├── week2_audio_poc.py        # Runner E2E da Semana 2 (TTS -> Whisper/local -> .ass -> -14 LUFS)
│       ├── pipeline_worker.py        # Loop de aquisicao de lease e orquestracao de estagios
│       └── telegram_bot.py           # Composition Root HITL (cliente HTTP puro via INTERNAL-TOKEN)
├── tests/
│   ├── unit/                         # Controllers, Pydantic, offsets, circuit breaker, FinOps
│   ├── integration/                  # Repositories + PostgreSQL real (constraints, SKIP LOCKED)
│   ├── api/                          # TestClient (INTERNAL-TOKEN, schemas, status codes, 4-field errors)
│   └── connectors/                   # Mocks HTTP validando TIMEOUT e fallback em 429/5xx
├── docker-compose.yml                # Servicos: postgres, api (target api), worker (target worker), telegram_bot (target api)
├── Dockerfile                        # Multi-stage: target 'api' leve (~150MB) e target 'worker' (FFmpeg/ML)
├── requirements-api.txt              # Dependencias leves da API e do Bot HTTP
├── requirements-worker.txt           # Extensao com FFmpeg, faster-whisper, fastembed, Pillow, edge-tts
└── README.md
```

### 5.4 Estratégia de Testes (`pytest`), Empacotamento e Execução Padronizada

* **Empacotamento Multi-Stage (`Dockerfile`):** o repositório mantém um único `Dockerfile` com dois *targets* para isolar peso de imagem sem dividir o projeto em múltiplos repositórios:
  * `target: api` (~150 MB): Python + FastAPI + SQLAlchemy + cliente HTTP (`httpx`). Executa os containers `api` e `telegram_bot`.
  * `target: worker`: estende a base adicionando `ffmpeg`, `faster-whisper`, `fastembed`, `Pillow` e `edge-tts`. Executa exclusivamente o container `pipeline_worker`.
* **Subida do ambiente:** `docker compose up --build` sobe PostgreSQL 16 inicializado com `database/database.sql`, Control Plane API, Pipeline Worker e Telegram Bot em máquina Linux/macOS sem configuração manual oculta.
* **Suíte `pytest` cobrindo todas as camadas:**
  1. `tests/unit/`: valida transições permitidas e bloqueio de estados finais (`409`), orçamento Pydantic de `120–160` palavras e `<= 22`/turno, cálculo determinístico de offsets com `interrupt_prev_ms`, disjuntor `budget_ledger` e disparo de `cooldown_until` após 3 falhas.
  2. `tests/integration/`: executa contra PostgreSQL real em container testando `CHECK` constraints (`cost_micros >= 0`, `locale IN (...)`), `UNIQUE (topic_id, locale)`, concorrência de `FOR UPDATE SKIP LOCKED` entre dois workers e `rollback` em falha parcial.
  3. `tests/api/`: valida via FastAPI `TestClient` a recusa `403` sem `INTERNAL-TOKEN`, recusa `400` com campo extra (`additionalProperties: false`), retorno exclusivo de `..._key` (nunca `id` numérico) e envelope de erro de 4 campos em todos os `4xx`.
  4. `tests/connectors/`: simula timeouts, `429` e `5xx` garantindo `TIMEOUT` explícito e acionamento da cadeia de fallback sem quebrar o episódio no meio do TTS/Visual.

### 5.5 Roadmap de Implementação (4 Semanas — v0.1)

* **Semana 1 — Base, Banco, Contratos & Cérebro:** subir `docker-compose.yml` + `database/database.sql` (Postgres 16), camadas base (`app.py`, middlewares, `errors/`, `SchemaHandler`), `TopicController` + `EpisodeController` + `ProviderChain` de LLM (`Gemini → Groq → OpenRouter`) + coletores + `fastembed` + Sala de Roteiro (3 passos + Pydantic) + **abertura dos 2 projetos GCP e início da auditoria da YouTube Data API v3**.
* **Semana 2 — Engenharia de Áudio & HITL Estágio 1 (Concluída):** `GeminiTTSConnector` (cascata gratuita com atuação via `tts_style`, retry `429 RPM`, *pacing* cooperativo e fallback por episódio inteiro), *step-level checkpointing* por `content_hash` SHA-256 em `episode_turn_asset`, trim/WAV 48kHz, alinhamento **pré-mix** (`GroqWhisperASRConnector` → `ProportionalASREngine`), offsets determinísticos, `.ass` colorido, master `-14 LUFS`, e Bot Telegram modular (`HITLMessenger` + `ControlPlaneClient` + `HITLBotController` + `hitl_presenter`) com aprovação/rejeição in-place e edição guiada de turnos (`PATCH /episode/{key}/turn/{idx}`).
* **Semana 3 — Motor Visual Free-First & Preview no Estágio 2:** Asset Pack 3D (5 expressões × 3 bocas com enquadramento travado) + `VisualRenderer` com **Sprite 3D Reativo FFmpeg** (Tier 2 USD 0) + card de manchete (`0–3s`) + `reaction_cutaway` + composição final `1080x1920` + envio do `.mp4` renderizado para visualização e aprovação no Estágio 2 via Telegram (com porta aberta para futuro **React Web Studio** na Fase 2).
* **Semana 4 — HITL Estágio 2, Go-Live em Rampa & Métricas:** aprovação final com resumo FinOps no Telegram + `YouTubeConnector` (2 projetos GCP, `private`/`unlisted` enquanto pré-auditoria) + go-live em **1 PT-BR + 1 EN-US/dia** (subindo para **2 + 2/dia** após validação de retenção) + job semanal de `metrics_snapshot`.

---

## 6. Decisões em Aberto para Revisão

As questões abaixo requerem alinhamento explícito antes de iniciar o código da Semana 1:

| Pergunta | Posição Defendida pelo Autor |
| :--- | :--- |
| **1. Manter PostgreSQL 16 (Docker Compose) como banco único desde o dia 1 ou suportar dual-backend com SQLite WAL?** | **PostgreSQL 16 único.** Evita manter dois DDLs e duas lógicas de lock (`SKIP LOCKED` vs. file lock); o custo de ~120 MB de RAM cabe com folga tanto em desenvolvimento local quanto no Oracle Cloud Free Tier (24 GB RAM). |
| **2. Usar um único recurso `POST /episode/{episode_key}/review` com `stage` (`SCRIPT` \| `VIDEO`) ou duas rotas separadas (`/script_review` e `/video_review`)?** | **Recurso único (`review`) com campo `stage`.** Espelha 1:1 a tabela `episode_review` e evita duplicar controller/repository; quem integra precisa apenas respeitar o enum `stage` no JSON Schema. |
| **3. Registrar o evento inicial `IDEA_FETCHED` (`from_status_id = NULL`) na tabela `episode_status_event` no momento do `POST /episode` ou só na primeira transição?** | **Registrar já no nascimento.** Uma trilha que omite o estado inicial impede medir o tempo real entre `IDEA_FETCHED` e `SCRIPTED` sem fazer `JOIN` com `episode.created_at`. |
| **4. Representar FinOps em `cost_micros BIGINT` (micro-dólares inteiros) ou `NUMERIC(12,6)`?** | **`cost_micros BIGINT`.** Mantém o mesmo padrão de dinheiro em inteiro (equivalente a centavos no domínio bancário) com conversão para USD apenas no DTO de saída. |
| **5. Manter `hitl_mode = script_and_video` fixo nas Semanas 1–2 ou liberar transição automática para `video_only` após N aprovações seguidas?** | **Fixo em `script_and_video` nas Semanas 1–2** com troca manual explícita em `config/settings.yaml` na Semana 3+, evitando que uma mudança automática de política publique humor desalinhado antes da calibração inicial. |
