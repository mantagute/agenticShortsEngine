-- Agentic Shorts Engine (v0.1) - PostgreSQL 16 Schema

-- 1. Enumerador e tabela de pautas (TopicBrief)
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

-- 2. Enumerador, tabela de episodios e trilha de eventos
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
    id                      BIGSERIAL PRIMARY KEY,
    episode_key             CHAR(36)        NOT NULL UNIQUE,
    topic_id                BIGINT          NOT NULL REFERENCES topic(id),
    locale                  VARCHAR(10)     NOT NULL,
    part_number             SMALLINT        NOT NULL DEFAULT 1,
    parent_episode_id       BIGINT          REFERENCES episode(id),
    continuation_direction  TEXT,
    status_id               INTEGER         NOT NULL REFERENCES episode_status(id),
    headline_card           VARCHAR(160),
    bgm_mood                VARCHAR(64),
    script_json             JSONB,
    prompt_version          VARCHAR(32),
    persona_hash            CHAR(64),
    llm_model_id            VARCHAR(128),
    tts_provider            VARCHAR(64),
    visual_renderer         VARCHAR(64),
    render_path             TEXT,
    youtube_video_id        VARCHAR(32),
    attempts                INTEGER         NOT NULL DEFAULT 0,
    max_attempts            INTEGER         NOT NULL DEFAULT 3,
    lease_until             TIMESTAMPTZ,
    last_error              TEXT,
    total_cost_micros       BIGINT          NOT NULL DEFAULT 0,
    created_at              TIMESTAMPTZ     NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT episode_locale_valido CHECK (locale IN ('pt-BR', 'en-US')),
    CONSTRAINT episode_topic_locale_part_unico UNIQUE (topic_id, locale, part_number),
    CONSTRAINT episode_part_number_valido CHECK (part_number IN (1, 2)),
    CONSTRAINT episode_parent_coerente CHECK (
        (part_number = 1 AND parent_episode_id IS NULL)
        OR (part_number = 2 AND parent_episode_id IS NOT NULL)
    ),
    CONSTRAINT episode_attempts_nao_negativo CHECK (attempts >= 0),
    CONSTRAINT episode_max_attempts_positivo CHECK (max_attempts > 0),
    CONSTRAINT episode_cost_nao_negativo CHECK (total_cost_micros >= 0)
);

CREATE INDEX idx_episode_worker_queue
    ON episode (status_id, lease_until, created_at);

CREATE INDEX idx_episode_parent_id
    ON episode (parent_episode_id)
    WHERE parent_episode_id IS NOT NULL;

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

-- 3. Assets por turno (enderecados por hash SHA-256)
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

-- 4. Revisoes HITL (Estagio 1 SCRIPT e Estagio 2 VIDEO)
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

-- 5. Memoria anti-fadiga (1:1 com episode)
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

-- 6. Capacidades, Circuit Breaker (provider_health) e FinOps (budget_ledger)
CREATE TABLE provider_capability (
    id          SERIAL PRIMARY KEY,
    enumerator  VARCHAR(32) NOT NULL UNIQUE
);

INSERT INTO provider_capability (enumerator) VALUES
    ('LLM'), ('EMBEDDING'), ('INGESTION'), ('TTS'), ('ASR'), ('VISUAL'), ('PUBLISH');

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

-- 7. Retroalimentacao semanal (YouTube Analytics)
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

-- 8. Publicacoes multi-plataforma idempotentes (YouTube Shorts, Instagram Reels, TikTok)
CREATE TABLE episode_publication (
    id                  BIGSERIAL PRIMARY KEY,
    publication_key     CHAR(36)        NOT NULL UNIQUE,
    episode_id          BIGINT          NOT NULL REFERENCES episode(id),
    platform            VARCHAR(32)     NOT NULL,
    status              VARCHAR(16)     NOT NULL DEFAULT 'PENDING',
    external_video_id   VARCHAR(128),
    external_url        TEXT,
    last_error          TEXT,
    published_at        TIMESTAMPTZ,
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT episode_platform_unico UNIQUE (episode_id, platform),
    CONSTRAINT publication_platform_valida CHECK (platform IN ('youtube', 'instagram', 'tiktok', 'facebook')),
    CONSTRAINT publication_status_valido CHECK (status IN ('PENDING', 'PUBLISHED', 'FAILED'))
);

CREATE INDEX idx_episode_publication_episode
    ON episode_publication (episode_id);

-- 9. Snapshots detalhados de metricas por episodio e plataforma (retencao, trafego, comentarios)
CREATE TABLE platform_metrics_snapshot (
    id                      BIGSERIAL PRIMARY KEY,
    snapshot_key            CHAR(36)        NOT NULL UNIQUE,
    episode_id              BIGINT          NOT NULL REFERENCES episode(id),
    platform                VARCHAR(32)     NOT NULL,
    external_video_id       VARCHAR(128)    NOT NULL,
    captured_at             TIMESTAMPTZ     NOT NULL DEFAULT now(),
    views                   BIGINT          NOT NULL DEFAULT 0,
    reach                   BIGINT          NOT NULL DEFAULT 0,
    likes                   BIGINT          NOT NULL DEFAULT 0,
    comments                BIGINT          NOT NULL DEFAULT 0,
    shares                  BIGINT          NOT NULL DEFAULT 0,
    saves                   BIGINT          NOT NULL DEFAULT 0,
    avg_watch_ms            INTEGER         NOT NULL DEFAULT 0,
    avg_view_pct            NUMERIC(6,2)    NOT NULL DEFAULT 0.00,
    subs_gained             INTEGER         NOT NULL DEFAULT 0,
    retention_curve_json    JSONB           NOT NULL DEFAULT '[]'::jsonb,
    traffic_sources_json    JSONB           NOT NULL DEFAULT '{}'::jsonb,
    top_comments_json       JSONB           NOT NULL DEFAULT '[]'::jsonb,
    CONSTRAINT pms_platform_valida CHECK (platform IN ('youtube', 'instagram', 'tiktok', 'facebook')),
    CONSTRAINT pms_views_nao_negativo CHECK (views >= 0),
    CONSTRAINT pms_avg_watch_nao_negativo CHECK (avg_watch_ms >= 0)
);

CREATE INDEX idx_pms_episode_platform_captured
    ON platform_metrics_snapshot (episode_id, platform, captured_at DESC);

-- 10. Snapshots de demografia de publico por canal (pais, idade/genero, seguidores)
CREATE TABLE channel_audience_snapshot (
    id                  BIGSERIAL PRIMARY KEY,
    snapshot_key        CHAR(36)        NOT NULL UNIQUE,
    locale              VARCHAR(10)     NOT NULL,
    platform            VARCHAR(32)     NOT NULL,
    captured_at         TIMESTAMPTZ     NOT NULL DEFAULT now(),
    followers_count     BIGINT          NOT NULL DEFAULT 0,
    country_json        JSONB           NOT NULL DEFAULT '{}'::jsonb,
    age_gender_json     JSONB           NOT NULL DEFAULT '{}'::jsonb,
    CONSTRAINT cas_locale_valido CHECK (locale IN ('pt-BR', 'en-US')),
    CONSTRAINT cas_platform_valida CHECK (platform IN ('youtube', 'instagram', 'tiktok', 'facebook')),
    CONSTRAINT cas_followers_nao_negativo CHECK (followers_count >= 0)
);

CREATE INDEX idx_cas_locale_platform_captured
    ON channel_audience_snapshot (locale, platform, captured_at DESC);