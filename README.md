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
2. Uzupełnij `data/knowledge/unlocks.yaml` oraz `data/knowledge/facts.yaml` (źródła, daty, wersja gry, status) oraz `null`/`TODO_VERIFY` w `data/guides/stage_01_10.yaml` i `data/guides/stage_10_25.yaml`.
3. Seed bazy (idempotentny, obsługuje wszystkie pliki `data/guides/stage_*.yaml`, wspiera zmienną `SF_DB_PATH`):
   ```powershell
   py backend\scripts\seed.py
   ```
4. Raport faktów (`exit 1` tylko przy `missing`):
   ```powershell
   py backend\scripts\check_facts.py
   ```
5. Uruchomienie backendu i frontendu:
   ```powershell
   # Backend (127.0.0.1:8000)
   uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

   # Frontend (localhost:3000)
   cd frontend
   npm run dev
   ```
6. Testy backendu i weryfikacja typów/buildu:
   ```powershell
   cd backend
   py -m pip install -e ".[dev]"
   py -m pytest -q

   cd ..\frontend
   npx tsc --noEmit
   npm run build
   ```

## Główne endpointy API

- `GET /guides?stage=stage_01_10&variant=eco|f2p|premium` (bez `stage` zwraca pierwszy etap; zwraca także listę `stages` i `warnings_summary` z rozróżnieniem `missing` / `unverified` / `outdated`)
- `GET /guides/{stage_code}?variant=eco|f2p|premium`
- `GET /profiles` oraz `POST /profiles` (`server`, `name`, opcjonalnie `class`; `409` dla duplikatu)
- `GET /progress?stage_code=...&variant=eco|f2p|premium&profile_id=default`
- `POST /progress` (opcjonalnie `profile_id`; brak = `default` tworzony przy pierwszym użyciu)
- `DELETE /progress?profile_id=...&variant=...` (bez `variant` usuwa cały postęp profilu; `404` dla nieistniejącego profilu)

Zmienna środowiskowa `SF_DB_PATH` pozwala wskazać inną ścieżkę do pliku SQLite (domyślnie `sf.db` w katalogu głównym repozytorium).

## Uwagi do migracji na PostgreSQL

- Tabela `character`: w PostgreSQL warto ją cytować (`"character"`) lub nazwać `game_character`.
- `*_json` -> `JSONB`, czas -> `TIMESTAMPTZ`, UUID -> `UUID`, `CHECK (json_valid(...))` usunąć.
- Indeksy częściowe (`WHERE is_active = 1`) działają w PostgreSQL po zmianie warunku na `WHERE is_active`.
