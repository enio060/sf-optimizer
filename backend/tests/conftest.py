from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.db import connect_db, get_db
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "db" / "schema.sql"


@pytest.fixture
def test_db_path(tmp_path: Path) -> Path:
    db_path = tmp_path / "test_sf.db"
    conn = connect_db(db_path)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO game_version (id, patch, is_active) VALUES ('gv_test', 'unknown', 0)"
        )
        conn.execute(
            """
            INSERT INTO guide_stage (id, code, name, min_level, max_level, sort_order, status)
            VALUES ('stage_01_10', 'stage_01_10', 'Start: poziomy 1-10', 1, 10, 1, 'unverified')
            """
        )
        for task_code, sort_order in (
            ("t01_class_and_stats", 1),
            ("t02_tavern_quests", 2),
        ):
            for variant in ("eco", "f2p", "premium"):
                conn.execute(
                    """
                    INSERT INTO guide_task (
                        id, stage_id, task_code, variant, category, name, description,
                        priority, sort_order, rationale, spend_json, completion_json,
                        next_task_code, fact_keys_json
                    )
                    VALUES (?, 'stage_01_10', ?, ?, 'Rozwój', ?, 'Opis', 1, ?, 'Uzasadnienie', '{}', '{}', NULL, '[]')
                    """,
                    (
                        f"stage_01_10_{task_code}_{variant}",
                        task_code,
                        variant,
                        f"Zadanie {task_code}",
                        sort_order,
                    ),
                )
        conn.execute(
            "INSERT INTO character (id, server, name) VALUES ('default', 'local', 'default')"
        )
        conn.commit()
    finally:
        conn.close()
    return db_path


@pytest.fixture
def flat_db_path(tmp_path: Path) -> Path:
    db_path = tmp_path / "flat_sf.db"
    conn = connect_db(db_path)
    conn.close()
    return db_path


@pytest.fixture
def client(test_db_path: Path) -> Iterator[TestClient]:
    def _override_get_db() -> Iterator[sqlite3.Connection]:
        conn = connect_db(test_db_path)
        try:
            yield conn
        finally:
            conn.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as tc:
            yield tc
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def flat_client(flat_db_path: Path) -> Iterator[TestClient]:
    def _override_get_db() -> Iterator[sqlite3.Connection]:
        conn = connect_db(flat_db_path)
        try:
            yield conn
        finally:
            conn.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as tc:
            yield tc
    finally:
        app.dependency_overrides.clear()
