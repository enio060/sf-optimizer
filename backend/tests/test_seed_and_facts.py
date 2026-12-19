from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.db import connect_db, get_db
from app.main import app
from scripts.check_facts import check_facts
from scripts.seed import seed_database

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "db" / "schema.sql"


def _create_empty_schema_db(db_path: Path) -> None:
    conn = connect_db(db_path)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def _counts(db_path: Path) -> dict[str, int]:
    conn = connect_db(db_path)
    try:
        tables = ("game_version", "knowledge_fact", "unlock", "guide_stage", "guide_task")
        return {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables
        }
    finally:
        conn.close()


def test_seed_is_idempotent_and_uses_unknown_version(tmp_path: Path) -> None:
    db_path = tmp_path / "seed_test.db"
    _create_empty_schema_db(db_path)

    seed_database(db_path)
    first_counts = _counts(db_path)

    seed_database(db_path)
    second_counts = _counts(db_path)

    assert first_counts == second_counts
    assert first_counts["game_version"] == 1

    conn = connect_db(db_path)
    try:
        gv = conn.execute("SELECT patch, is_active FROM game_version").fetchone()
        assert gv["patch"] == "unknown"
        assert gv["is_active"] == 0

        dungeon_fact = conn.execute(
            "SELECT value_json, status FROM knowledge_fact WHERE key = 'unlock.dungeon_1.min_level'"
        ).fetchone()
        assert dungeon_fact is not None
        assert json.loads(dungeon_fact["value_json"]) == 10
        assert dungeon_fact["status"] == "unverified"

        null_facts = conn.execute(
            """
            SELECT key, value_json, status
            FROM knowledge_fact
            WHERE key IN ('class.pve_tier', 'class.main_stats', 'tavern.quest_rules',
                          'guild.bonus_rules', 'guild.open_slots_rules',
                          'shop.refresh_rules', 'equipment.upgrade_value')
            """
        ).fetchall()
        assert len(null_facts) == 7
        for row in null_facts:
            assert json.loads(row["value_json"]) is None
            assert row["status"] == "unverified"
    finally:
        conn.close()


def test_check_facts_reports_zero_missing_after_seed(tmp_path: Path) -> None:
    db_path = tmp_path / "facts_test.db"
    _create_empty_schema_db(db_path)
    seed_database(db_path)

    report = check_facts(db_path)
    assert report["missing"] == []
    assert len(report["unverified"]) >= 8


def test_guides_distinguishes_missing_and_unverified(tmp_path: Path) -> None:
    db_path = tmp_path / "guides_warn.db"
    _create_empty_schema_db(db_path)
    seed_database(db_path)

    # Usuń jeden fakt, żeby sprawdzić rozróżnienie missing vs unverified
    conn = connect_db(db_path)
    try:
        conn.execute("DELETE FROM knowledge_fact WHERE key = 'tavern.quest_rules'")
        conn.commit()
    finally:
        conn.close()

    def _override_get_db():
        c = connect_db(db_path)
        try:
            yield c
        finally:
            c.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as tc:
            resp = tc.get("/guides/stage_01_10", params={"variant": "eco"})
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["warnings_summary"]["missing"] == 1
    assert body["warnings_summary"]["unverified"] >= 1

    t02 = next(w for w in body["warnings"] if w["task_code"] == "t02_tavern_quests")
    assert t02["missing"] == ["tavern.quest_rules"]
    assert t02["unverified"] == []

    t01 = next(w for w in body["warnings"] if w["task_code"] == "t01_class_and_stats")
    assert t01["missing"] == []
    assert set(t01["unverified"]) == {"class.pve_tier", "class.main_stats"}
