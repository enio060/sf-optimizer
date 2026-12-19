from __future__ import annotations

import json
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

        confirmed_keys = (
            "class.pve_tier",
            "guild.bonus_rules",
            "guild.open_slots_rules",
            "shop.refresh_rules",
            "equipment.upgrade_value",
            "unlock.dungeon_1.min_level",
            "unlock.dungeon_2.min_level",
            "unlock.fortress.min_level",
            "fortress.priority_rules",
        )
        confirmed_rows = conn.execute(
            f"""
            SELECT key, value_json, status, verified_at
            FROM knowledge_fact
            WHERE key IN ({",".join("?" for _ in confirmed_keys)})
            """,
            confirmed_keys,
        ).fetchall()
        assert len(confirmed_rows) == len(confirmed_keys)
        for row in confirmed_rows:
            assert row["status"] == "confirmed"
            assert row["verified_at"] == "2026-12-19"

        by_key = {r["key"]: json.loads(r["value_json"]) for r in confirmed_rows}
        assert by_key["unlock.dungeon_1.min_level"] == 10
        assert by_key["unlock.dungeon_2.min_level"] == 20
        assert by_key["unlock.fortress.min_level"] == 25

        unverified_keys = (
            "class.main_stats",
            "tavern.quest_rules",
        )
        unverified_rows = conn.execute(
            f"""
            SELECT key, value_json, status, source_url
            FROM knowledge_fact
            WHERE key IN ({",".join("?" for _ in unverified_keys)})
            """,
            unverified_keys,
        ).fetchall()
        assert len(unverified_rows) == len(unverified_keys)
        for row in unverified_rows:
            assert json.loads(row["value_json"]) is None
            assert row["status"] == "unverified"
        main_stats_row = next(r for r in unverified_rows if r["key"] == "class.main_stats")
        assert main_stats_row["source_url"] == "https://sfporadnik.pl/character.php"
    finally:
        conn.close()


def test_check_facts_reports_zero_missing_after_seed(tmp_path: Path) -> None:
    db_path = tmp_path / "facts_test.db"
    _create_empty_schema_db(db_path)
    seed_database(db_path)

    report = check_facts(db_path)
    assert report["missing"] == []
    assert report["outdated"] == []
    assert set(report["confirmed"]) == {
        "class.pve_tier",
        "guild.bonus_rules",
        "guild.open_slots_rules",
        "shop.refresh_rules",
        "equipment.upgrade_value",
        "unlock.dungeon_1.min_level",
        "unlock.dungeon_2.min_level",
        "unlock.fortress.min_level",
        "fortress.priority_rules",
    }
    assert set(report["unverified"]) == {
        "class.main_stats",
        "tavern.quest_rules",
    }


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
    # class.pve_tier jest już confirmed, więc tylko class.main_stats jest unverified
    assert t01["unverified"] == ["class.main_stats"]
