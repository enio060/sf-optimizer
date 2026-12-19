# S&F Progress Optimizer – szkielet projektu (MVP)

Status: szkielet po dokumentacji v0.2. Treści w `data/` mają status `unverified`, dopóki nie zostaną zweryfikowane podczas seedowania.

## Struktura katalogów

```
sf-optimizer/
├─ README.md
├─ db/
│  ├─ schema.sql                  # schemat MVP (SQLite, gotowy do migracji na PostgreSQL)
│  └─ migrations/                 # kolejne migracje (Alembic po przejściu na PostgreSQL)
├─ data/
│  ├─ knowledge/unlocks.yaml      # kandydaci odblokowań (unverified)
│  └─ guides/stage_01_10.yaml     # poradnik etapu 1-10 w wariantach eco/f2p/premium
├─ backend/                       # Python + FastAPI
│  ├─ pyproject.toml
│  ├─ app/
│  │  ├─ main.py                  # tworzenie aplikacji FastAPI
│  │  ├─ api/                     # routery: guides, characters, strategy
│  │  ├─ core/                    # config, połączenie z bazą
│  │  ├─ knowledge/               # Game Knowledge Engine (jedyne źródło faktów gry)
│  │  ├─ collectors/              # base.py, manual.py, har_import.py, sf_tools_playwright.py
│  │  ├─ analyzer/                # Character Analyzer
│  │  ├─ economy/                 # Economy Optimizer (czyste funkcje, bez I/O)
│  │  ├─ strategy/                # Strategy Engine
│  │  ├─ guides/                  # Guide Generator + templates/*.md.j2
│  │  ├─ tracker/                 # Progress Tracker
│  │  └─ schemas/                 # CharacterSnapshot i modele API
│  ├─ scripts/seed.py             # wczytanie data/*.yaml do bazy
│  └─ tests/
├─ frontend/                      # Next.js + TypeScript (utwórz przez create-next-app)
└─ docs/                          # link do dokumentu architektury v0.2
```

## Zasady, które szkielet wymusza

- Strategy Engine importuje tylko `schemas.CharacterSnapshot`, nigdy `collectors/*`.
- Fakty gry czyta wyłącznie `knowledge/`; reszta kodu nie ma na stałe wpisanych liczb gry.
- Każdy adapter w `collectors/` ustawia `source` (`manual`, `har`, `sf_tools_playwright`) oraz `verification_status`.
- `collectors/sf_tools_playwright.py` jest opcjonalny i domyślnie wyłączony (flaga w `core/config.py`).
- `economy/` nie wykonuje I/O, dzięki czemu wzory da się testować jednostkowo.

## Pierwsze kroki

1. `sqlite3 sf.db < db/schema.sql`
2. Uzupełnij `data/knowledge/unlocks.yaml` (źródła, daty, wersja gry, status) oraz `null`/TODO w `data/guides/stage_01_10.yaml`.
3. Napisz `backend/scripts/seed.py`: wczytuje `game_version`, `knowledge_fact` + `unlock`, potem `guide_stage` + `guide_task`.
   Seed rozwija każde zadanie z YAML na 3 wiersze (po jednym na wariant) i podstawia `params` w `completion`.
4. Endpoint `GET /guides/{stage}?variant=eco|f2p|premium` i frontend z checklistą.

## Uwagi do migracji na PostgreSQL

- Tabela `character`: w PostgreSQL warto ją cytować (`"character"`) lub nazwać `game_character`.
- `*_json` -> `JSONB`, czas -> `TIMESTAMPTZ`, UUID -> `UUID`, `CHECK (json_valid(...))` usunąć.
- Indeksy częściowe (`WHERE is_active = 1`) działają w PostgreSQL po zmianie warunku na `WHERE is_active`.
