from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.db import connect_db, get_db_path


def test_get_db_path_uses_env_var(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    custom = tmp_path / "custom.db"
    monkeypatch.setenv("SF_DB_PATH", str(custom))
    assert get_db_path() == custom


def test_get_progress_empty(client: TestClient) -> None:
    resp = client.get("/progress", params={"stage_code": "stage_01_10", "variant": "eco"})
    assert resp.status_code == 200
    assert resp.json() == {
        "profile_id": "default",
        "stage_code": "stage_01_10",
        "variant": "eco",
        "items": {},
    }


def test_post_progress_true_sets_done_manual(client: TestClient, test_db_path: Path) -> None:
    resp = client.post(
        "/progress",
        json={
            "stage_code": "stage_01_10",
            "variant": "eco",
            "task_code": "t01_class_and_stats",
            "completed": True,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["completed"] is True
    assert data["profile_id"] == "default"

    conn = connect_db(test_db_path)
    try:
        row = conn.execute(
            "SELECT status FROM task_progress WHERE character_id = 'default' AND task_id = 'stage_01_10_t01_class_and_stats_eco'"
        ).fetchone()
        assert row is not None
        assert row["status"] == "done_manual"
    finally:
        conn.close()


def test_post_progress_false_sets_todo(client: TestClient, test_db_path: Path) -> None:
    client.post(
        "/progress",
        json={
            "stage_code": "stage_01_10",
            "variant": "eco",
            "task_code": "t01_class_and_stats",
            "completed": True,
        },
    )
    resp = client.post(
        "/progress",
        json={
            "stage_code": "stage_01_10",
            "variant": "eco",
            "task_code": "t01_class_and_stats",
            "completed": False,
        },
    )
    assert resp.status_code == 200
    assert resp.json()["completed"] is False

    conn = connect_db(test_db_path)
    try:
        row = conn.execute(
            "SELECT status FROM task_progress WHERE character_id = 'default' AND task_id = 'stage_01_10_t01_class_and_stats_eco'"
        ).fetchone()
        assert row is not None
        assert row["status"] == "todo"
    finally:
        conn.close()


def test_done_auto_maps_to_completed_true(client: TestClient, test_db_path: Path) -> None:
    conn = connect_db(test_db_path)
    try:
        conn.execute(
            """
            INSERT INTO task_progress (character_id, task_id, status, updated_at)
            VALUES ('default', 'stage_01_10_t02_tavern_quests_eco', 'done_auto', '2026-12-19T12:00:00+00:00')
            """
        )
        conn.commit()
    finally:
        conn.close()

    resp = client.get("/progress", params={"stage_code": "stage_01_10", "variant": "eco"})
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert items["t02_tavern_quests"]["completed"] is True


def test_post_progress_unknown_task_returns_404(client: TestClient) -> None:
    resp = client.post(
        "/progress",
        json={
            "stage_code": "stage_01_10",
            "variant": "eco",
            "task_code": "does_not_exist",
            "completed": True,
        },
    )
    assert resp.status_code == 404


def test_foreign_keys_enforced(test_db_path: Path) -> None:
    conn = connect_db(test_db_path)
    try:
        fk_enabled = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk_enabled == 1
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO task_progress (character_id, task_id, status)
                VALUES ('nonexistent_char', 'nonexistent_task', 'done_manual')
                """
            )
    finally:
        conn.close()


def test_flat_db_fallback_no_500(flat_client: TestClient) -> None:
    get_empty = flat_client.get(
        "/progress", params={"stage_code": "stage_01_10", "variant": "eco"}
    )
    assert get_empty.status_code == 200
    assert get_empty.json()["items"] == {}

    post_resp = flat_client.post(
        "/progress",
        json={
            "stage_code": "stage_01_10",
            "variant": "eco",
            "task_code": "any_task",
            "completed": True,
        },
    )
    assert post_resp.status_code == 200
    assert post_resp.json()["completed"] is True

    get_after = flat_client.get(
        "/progress", params={"stage_code": "stage_01_10", "variant": "eco"}
    )
    assert get_after.status_code == 200
    assert get_after.json()["items"]["any_task"]["completed"] is True


def test_repeated_post_does_not_create_duplicates(
    client: TestClient, test_db_path: Path
) -> None:
    payload = {
        "stage_code": "stage_01_10",
        "variant": "f2p",
        "task_code": "t01_class_and_stats",
        "completed": True,
    }
    assert client.post("/progress", json=payload).status_code == 200
    assert client.post("/progress", json=payload).status_code == 200
    payload["completed"] = False
    assert client.post("/progress", json=payload).status_code == 200

    conn = connect_db(test_db_path)
    try:
        count = conn.execute(
            """
            SELECT COUNT(*) FROM task_progress
            WHERE character_id = 'default' AND task_id = 'stage_01_10_t01_class_and_stats_f2p'
            """
        ).fetchone()[0]
        assert count == 1
    finally:
        conn.close()
