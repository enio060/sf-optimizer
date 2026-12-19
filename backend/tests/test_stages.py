from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.db import connect_db, get_db
from app.main import app
from scripts.check_facts import check_facts
from scripts.seed import seed_database

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "db" / "schema.sql"


def _setup_seeded_db(db_path: Path) -> None:
    conn = connect_db(db_path)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
    seed_database(db_path)
    seed_database(db_path)


def test_multistage_seed_links_stages_and_has_zero_missing_facts(tmp_path: Path) -> None:
    db_path = tmp_path / "stages.db"
    _setup_seeded_db(db_path)

    conn = connect_db(db_path)
    try:
        stages = conn.execute(
            "SELECT code, min_level, max_level, next_stage_id, status FROM guide_stage ORDER BY sort_order ASC"
        ).fetchall()
        assert [s["code"] for s in stages] == ["stage_01_10", "stage_10_25"]
        assert stages[0]["next_stage_id"] == "stage_10_25"
        assert stages[1]["min_level"] == 10
        assert stages[1]["max_level"] == 25
        assert stages[1]["status"] == "unverified"
    finally:
        conn.close()

    report = check_facts(db_path)
    assert report["missing"] == []


def test_guides_query_default_and_stage_10_25_variants(tmp_path: Path) -> None:
    db_path = tmp_path / "stages_api.db"
    _setup_seeded_db(db_path)

    def _override_get_db():
        c = connect_db(db_path)
        try:
            yield c
        finally:
            c.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as tc:
            default_resp = tc.get("/guides")
            assert default_resp.status_code == 200
            default_data = default_resp.json()
            assert default_data["stage"]["code"] == "stage_01_10"
            assert [s["code"] for s in default_data["stages"]] == [
                "stage_01_10",
                "stage_10_25",
            ]

            eco = tc.get("/guides", params={"stage": "stage_10_25", "variant": "eco"}).json()
            f2p = tc.get("/guides", params={"stage": "stage_10_25", "variant": "f2p"}).json()
            prem = tc.get(
                "/guides", params={"stage": "stage_10_25", "variant": "premium"}
            ).json()

            assert eco["stage"]["code"] == "stage_10_25"
            assert eco["tasks_count"] == 6
            assert f2p["tasks_count"] == 6
            assert prem["tasks_count"] == 6
            assert eco["warnings_summary"]["missing"] == 0

            # Warianty muszą się różnić treścią (rationale / spend / priority)
            eco_r = [t["rationale"] for t in eco["tasks"]]
            f2p_r = [t["rationale"] for t in f2p["tasks"]]
            prem_r = [t["rationale"] for t in prem["tasks"]]
            assert eco_r != f2p_r
            assert eco_r != prem_r
            assert f2p_r != prem_r

            eco_gold = next(
                t for t in eco["tasks"] if t["task_code"] == "s2_t03_gold_and_equipment_policy"
            )["spend"]["gold_policy"]
            f2p_gold = next(
                t for t in f2p["tasks"] if t["task_code"] == "s2_t03_gold_and_equipment_policy"
            )["spend"]["gold_policy"]
            prem_gold = next(
                t for t in prem["tasks"] if t["task_code"] == "s2_t03_gold_and_equipment_policy"
            )["spend"]["gold_policy"]
            assert len({eco_gold, f2p_gold, prem_gold}) == 3
    finally:
        app.dependency_overrides.clear()
