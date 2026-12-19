-- =====================================================================
-- S&F Progress Optimizer - schemat MVP (SQLite 3.38+)
-- Wersja schematu: 1
--
-- Zasady przenośności na PostgreSQL:
--   * klucze główne: TEXT (UUID generowany w aplikacji) -> w PG typ UUID
--   * kolumny *_json: TEXT z json_valid() -> w PG typ JSONB (CHECK usuwamy)
--   * czas: TEXT w ISO 8601 UTC -> w PG TIMESTAMPTZ
--   * BOOLEAN: INTEGER 0/1 -> w PG BOOLEAN
--   * ENUM: CHECK (... IN (...)) -> w PG CREATE TYPE ... AS ENUM lub zostawić CHECK
-- Nazwy kolumn po angielsku (ASCII); mapowanie z dokumentu v0.2:
--   zrodlo -> source, wartosc_json -> value_json, wariant -> variant itd.
-- Poza zakresem tego pliku (kolejne fazy): event, pet_path, known_bug,
-- recommendation, progress_metric, metric_methodology.
-- Brak tabeli app_user: MVP jest jednoosobowe, character.owner_id jest
-- nullable i zarezerwowane na przyszłe konta.
-- =====================================================================

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_version (
    version     INTEGER PRIMARY KEY,
    applied_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

-- ---------------------------------------------------------------------
-- Wiedza o grze
-- ---------------------------------------------------------------------

CREATE TABLE game_version (
    id            TEXT PRIMARY KEY,
    patch         TEXT NOT NULL UNIQUE,            -- np. 'v30.7'
    released_on   TEXT,                            -- data wydania (YYYY-MM-DD), może być NULL
    is_active     INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0,1)),
    notes         TEXT
);
-- Najwyżej jedna aktywna wersja gry:
CREATE UNIQUE INDEX ux_game_version_single_active
    ON game_version(is_active) WHERE is_active = 1;

CREATE TABLE knowledge_fact (
    id               TEXT PRIMARY KEY,
    key              TEXT NOT NULL,                -- np. 'unlock.dungeon_1.min_level'
    value_json       TEXT NOT NULL CHECK (json_valid(value_json)),
    source_type      TEXT NOT NULL
                     CHECK (source_type IN ('official','community','in_game','user','other')),
    source_url       TEXT,
    source_note      TEXT,                         -- np. 'zrzut z Discorda, bez daty'
    verified_at      TEXT,                         -- NULL = nigdy nie zweryfikowano
    game_version_id  TEXT REFERENCES game_version(id),
    status           TEXT NOT NULL DEFAULT 'unverified'
                     CHECK (status IN ('confirmed','community','unverified','outdated')),
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE (key, game_version_id)
);
CREATE INDEX ix_knowledge_fact_key    ON knowledge_fact(key);
CREATE INDEX ix_knowledge_fact_status ON knowledge_fact(status);

CREATE TABLE unlock (
    id                     TEXT PRIMARY KEY,
    mechanic               TEXT NOT NULL,          -- np. 'dungeon_1', 'fortress'
    label                  TEXT NOT NULL,          -- nazwa wyświetlana (PL)
    min_level              INTEGER NOT NULL CHECK (min_level >= 1),
    extra_conditions_json  TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(extra_conditions_json)),
                           -- np. [{"type":"scrapbook_items","min":1000}]
    fact_id                TEXT NOT NULL REFERENCES knowledge_fact(id),
    UNIQUE (mechanic, fact_id)
);
CREATE INDEX ix_unlock_level ON unlock(min_level);

CREATE TABLE class_def (
    id        TEXT PRIMARY KEY,
    code      TEXT NOT NULL UNIQUE,                -- np. 'class_x' (kod techniczny)
    name      TEXT NOT NULL,
    pve_tier  TEXT CHECK (pve_tier IN ('A','B','C')),
    notes     TEXT,
    fact_id   TEXT REFERENCES knowledge_fact(id)   -- skąd pochodzi tier
);

-- ---------------------------------------------------------------------
-- Poradniki
-- ---------------------------------------------------------------------

CREATE TABLE guide_stage (
    id             TEXT PRIMARY KEY,
    code           TEXT NOT NULL UNIQUE,           -- np. 'stage_01_10'
    name           TEXT NOT NULL,
    min_level      INTEGER NOT NULL CHECK (min_level >= 1),
    max_level      INTEGER NOT NULL CHECK (max_level >= min_level),
    sort_order     INTEGER NOT NULL,
    next_stage_id  TEXT REFERENCES guide_stage(id),
    status         TEXT NOT NULL DEFAULT 'unverified'
                   CHECK (status IN ('confirmed','community','unverified','outdated'))
);

-- Jeden wiersz = jedno zadanie w jednym wariancie. Zadanie 'logiczne'
-- (task_code) występuje w trzech wierszach: eco, f2p, premium.
CREATE TABLE guide_task (
    id                TEXT PRIMARY KEY,
    stage_id          TEXT NOT NULL REFERENCES guide_stage(id) ON DELETE CASCADE,
    task_code         TEXT NOT NULL,               -- np. 't03_find_guild'
    variant           TEXT NOT NULL CHECK (variant IN ('eco','f2p','premium')),
    category          TEXT NOT NULL,               -- Gildia / Rozwój / Ekwipunek ...
    name              TEXT NOT NULL,
    description       TEXT NOT NULL,
    priority          INTEGER NOT NULL CHECK (priority >= 1),   -- 1 = najwyższy
    sort_order        INTEGER NOT NULL,
    rationale         TEXT NOT NULL,
    spend_json        TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(spend_json)),
    completion_json   TEXT NOT NULL CHECK (json_valid(completion_json)),
    next_task_code    TEXT,                        -- wskazuje task_code w tym samym etapie
    fact_keys_json    TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(fact_keys_json)),
                      -- klucze knowledge_fact.key, na których opiera się zadanie
    UNIQUE (stage_id, task_code, variant)
);
CREATE INDEX ix_guide_task_stage_variant ON guide_task(stage_id, variant, sort_order);

-- ---------------------------------------------------------------------
-- Postać i strategia
-- ---------------------------------------------------------------------

CREATE TABLE character (
    id          TEXT PRIMARY KEY,
    owner_id    TEXT,                              -- zarezerwowane (przyszłe konta)
    server      TEXT NOT NULL,                     -- np. 's1.sfgame.pl'
    name        TEXT NOT NULL,
    class_id    TEXT REFERENCES class_def(id),
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE (server, name)
);

CREATE TABLE character_snapshot (
    id                   TEXT PRIMARY KEY,
    character_id         TEXT NOT NULL REFERENCES character(id) ON DELETE CASCADE,
    taken_at             TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    source               TEXT NOT NULL
                         CHECK (source IN ('manual','har','sf_tools_playwright','extension')),
    verification_status  TEXT NOT NULL DEFAULT 'unverified'
                         CHECK (verification_status IN ('confirmed','community','unverified')),
    level                INTEGER CHECK (level >= 1),
    stats_json           TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(stats_json)),
    resources_json       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(resources_json)),
    guild_json           TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(guild_json)),
    pets_json            TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(pets_json)),
    dungeons_json        TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(dungeons_json)),
    equipment_json       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(equipment_json)),
    raw_ref              TEXT                       -- opcjonalnie: ścieżka do surowego importu (HAR / zrzut)
);
CREATE INDEX ix_snapshot_char_time ON character_snapshot(character_id, taken_at DESC);

CREATE TABLE strategy_profile (
    id                         TEXT PRIMARY KEY,
    character_id               TEXT NOT NULL REFERENCES character(id) ON DELETE CASCADE,
    preset                     TEXT NOT NULL CHECK (preset IN ('eco','f2p','premium','custom')),
    goal                       TEXT NOT NULL DEFAULT 'balanced'
                               CHECK (goal IN ('exp','gold','pets','dungeons','balanced','custom')),
    mushroom_budget_per_day    INTEGER NOT NULL DEFAULT 0 CHECK (mushroom_budget_per_day >= 0),
    minutes_per_day            INTEGER CHECK (minutes_per_day >= 0),
    allowed_actions_json       TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_actions_json)),
    weights_json               TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(weights_json)),
    preferences_json           TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(preferences_json)),
    is_active                  INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_at                 TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
-- Jedna aktywna strategia na postać:
CREATE UNIQUE INDEX ux_strategy_profile_active
    ON strategy_profile(character_id) WHERE is_active = 1;

CREATE TABLE task_progress (
    character_id  TEXT NOT NULL REFERENCES character(id) ON DELETE CASCADE,
    task_id       TEXT NOT NULL REFERENCES guide_task(id) ON DELETE CASCADE,
    status        TEXT NOT NULL DEFAULT 'todo'
                  CHECK (status IN ('todo','done_manual','done_auto','skipped')),
    updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    snapshot_id   TEXT REFERENCES character_snapshot(id),   -- snapshot, który potwierdził done_auto
    PRIMARY KEY (character_id, task_id)
);

INSERT INTO schema_version(version) VALUES (1);
