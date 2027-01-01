-- Migration 001: Suporte a episodios serializados (PARTE 2)
-- Seguro para rodar mais de uma vez (idempotente) em bancos existentes (local e VPS).

ALTER TABLE episode
    ADD COLUMN IF NOT EXISTS part_number SMALLINT NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS parent_episode_id BIGINT REFERENCES episode(id),
    ADD COLUMN IF NOT EXISTS continuation_direction TEXT;

ALTER TABLE episode
    DROP CONSTRAINT IF EXISTS episode_topic_locale_unico;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'episode_topic_locale_part_unico'
    ) THEN
        ALTER TABLE episode
            ADD CONSTRAINT episode_topic_locale_part_unico
            UNIQUE (topic_id, locale, part_number);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'episode_part_number_valido'
    ) THEN
        ALTER TABLE episode
            ADD CONSTRAINT episode_part_number_valido
            CHECK (part_number IN (1, 2));
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'episode_parent_coerente'
    ) THEN
        ALTER TABLE episode
            ADD CONSTRAINT episode_parent_coerente
            CHECK (
                (part_number = 1 AND parent_episode_id IS NULL)
                OR (part_number = 2 AND parent_episode_id IS NOT NULL)
            );
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_episode_parent_id
    ON episode (parent_episode_id)
    WHERE parent_episode_id IS NOT NULL;