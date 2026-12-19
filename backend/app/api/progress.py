from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.core.db import get_db

router = APIRouter(prefix="/progress", tags=["progress"])

Variant = Literal["eco", "f2p", "premium"]


class ProgressUpdate(BaseModel):
    stage_code: str
    variant: Variant
    task_code: str
    completed: bool
    profile_id: str = "default"


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {r["name"] for r in rows}


def _ensure_table(conn: sqlite3.Connection) -> str:
    cols = _table_columns(conn, "task_progress")
    if {"character_id", "task_id", "status"}.issubset(cols):
        return "relational"
    if {"profile_id", "stage_code", "variant", "task_code", "completed"}.issubset(cols):
        return "flat"
    if not cols:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS task_progress (
                profile_id TEXT NOT NULL,
                stage_code TEXT NOT NULL,
                variant TEXT NOT NULL,
                task_code TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (profile_id, stage_code, variant, task_code)
            )
            """
        )
        conn.commit()
        return "flat"
    raise HTTPException(
        status_code=500,
        detail=f"Nieobsługiwany schemat tabeli task_progress: {sorted(cols)}",
    )


def _ensure_character(conn: sqlite3.Connection, profile_id: str) -> None:
    exists = conn.execute(
        "SELECT 1 FROM character WHERE id = ?",
        (profile_id,),
    ).fetchone()
    if exists is not None:
        return
    conn.execute(
        """
        INSERT INTO character (id, server, name)
        VALUES (?, ?, ?)
        """,
        (profile_id, "local", profile_id),
    )


@router.get("")
def get_progress(
    stage_code: str = Query(...),
    variant: Variant = Query(default="eco"),
    profile_id: str = Query(default="default"),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    mode = _ensure_table(conn)
    if mode == "relational":
        rows = conn.execute(
            """
            SELECT gt.task_code,
                   tp.status,
                   tp.updated_at
            FROM task_progress tp
            JOIN guide_task gt ON gt.id = tp.task_id
            JOIN guide_stage gs ON gs.id = gt.stage_id
            WHERE tp.character_id = ? AND gs.code = ? AND gt.variant = ?
            """,
            (profile_id, stage_code, variant),
        ).fetchall()
        items = {
            r["task_code"]: {
                "completed": r["status"] in ("done_manual", "done_auto"),
                "updated_at": r["updated_at"],
            }
            for r in rows
        }
    else:
        rows = conn.execute(
            """
            SELECT task_code, completed, updated_at
            FROM task_progress
            WHERE profile_id = ? AND stage_code = ? AND variant = ?
            """,
            (profile_id, stage_code, variant),
        ).fetchall()
        items = {
            r["task_code"]: {
                "completed": bool(r["completed"]),
                "updated_at": r["updated_at"],
            }
            for r in rows
        }

    return {
        "profile_id": profile_id,
        "stage_code": stage_code,
        "variant": variant,
        "items": items,
    }


@router.post("")
def upsert_progress(
    payload: ProgressUpdate,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    mode = _ensure_table(conn)
    if mode == "relational":
        task_row = conn.execute(
            """
            SELECT gt.id
            FROM guide_task gt
            JOIN guide_stage gs ON gs.id = gt.stage_id
            WHERE gs.code = ? AND gt.variant = ? AND gt.task_code = ?
            """,
            (payload.stage_code, payload.variant, payload.task_code),
        ).fetchone()
        if task_row is None:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Task not found: stage_code={payload.stage_code}, "
                    f"variant={payload.variant}, task_code={payload.task_code}"
                ),
            )
        _ensure_character(conn, payload.profile_id)
        status = "done_manual" if payload.completed else "todo"
        conn.execute(
            """
            INSERT INTO task_progress (character_id, task_id, status, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(character_id, task_id)
            DO UPDATE SET
                status = excluded.status,
                updated_at = excluded.updated_at
            """,
            (payload.profile_id, task_row["id"], status, now),
        )
    else:
        conn.execute(
            """
            INSERT INTO task_progress (
                profile_id, stage_code, variant, task_code, completed, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(profile_id, stage_code, variant, task_code)
            DO UPDATE SET
                completed = excluded.completed,
                updated_at = excluded.updated_at
            """,
            (
                payload.profile_id,
                payload.stage_code,
                payload.variant,
                payload.task_code,
                1 if payload.completed else 0,
                now,
            ),
        )
    conn.commit()

    return {
        "ok": True,
        "profile_id": payload.profile_id,
        "stage_code": payload.stage_code,
        "variant": payload.variant,
        "task_code": payload.task_code,
        "completed": payload.completed,
        "updated_at": now,
    }


@router.delete("")
def delete_progress(
    profile_id: str = Query(default="default"),
    variant: Variant | None = Query(default=None),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    mode = _ensure_table(conn)
    if mode == "relational":
        exists = conn.execute(
            "SELECT 1 FROM character WHERE id = ?",
            (profile_id,),
        ).fetchone()
        if exists is None:
            raise HTTPException(
                status_code=404,
                detail=f"Profile not found: {profile_id}",
            )
        if variant is not None:
            cur = conn.execute(
                """
                DELETE FROM task_progress
                WHERE character_id = ?
                  AND task_id IN (SELECT id FROM guide_task WHERE variant = ?)
                """,
                (profile_id, variant),
            )
        else:
            cur = conn.execute(
                "DELETE FROM task_progress WHERE character_id = ?",
                (profile_id,),
            )
    else:
        if variant is not None:
            cur = conn.execute(
                "DELETE FROM task_progress WHERE profile_id = ? AND variant = ?",
                (profile_id, variant),
            )
        else:
            cur = conn.execute(
                "DELETE FROM task_progress WHERE profile_id = ?",
                (profile_id,),
            )

    conn.commit()
    return {
        "ok": True,
        "profile_id": profile_id,
        "variant": variant,
        "deleted": cur.rowcount,
    }
