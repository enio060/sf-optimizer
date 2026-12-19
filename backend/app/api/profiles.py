from __future__ import annotations

import sqlite3
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.db import get_db

router = APIRouter(prefix="/profiles", tags=["profiles"])


class ProfileCreate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    server: str
    name: str
    class_code: str | None = Field(default=None, alias="class")


@router.get("")
def list_profiles(conn: sqlite3.Connection = Depends(get_db)) -> dict:
    rows = conn.execute(
        """
        SELECT c.id, c.server, c.name, c.class_id, cd.code AS class_code, c.created_at
        FROM character c
        LEFT JOIN class_def cd ON cd.id = c.class_id
        ORDER BY c.created_at ASC, c.id ASC
        """
    ).fetchall()
    return {
        "profiles": [
            {
                "id": r["id"],
                "server": r["server"],
                "name": r["name"],
                "class_id": r["class_id"],
                "class_code": r["class_code"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_profile(
    payload: ProfileCreate,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    server = payload.server.strip()
    name = payload.name.strip()
    if not server or not name:
        raise HTTPException(
            status_code=422, detail="Pola server i name nie mogą być puste."
        )

    class_id: str | None = None
    class_code: str | None = None
    if payload.class_code and payload.class_code.strip():
        class_code = payload.class_code.strip()
        existing_class = conn.execute(
            "SELECT id FROM class_def WHERE code = ?",
            (class_code,),
        ).fetchone()
        if existing_class is not None:
            class_id = existing_class["id"]
        else:
            class_id = f"class_{class_code}"
            conn.execute(
                "INSERT INTO class_def (id, code, name) VALUES (?, ?, ?)",
                (class_id, class_code, class_code),
            )

    profile_id = str(uuid.uuid4())
    try:
        conn.execute(
            """
            INSERT INTO character (id, server, name, class_id)
            VALUES (?, ?, ?, ?)
            """,
            (profile_id, server, name, class_id),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Profil już istnieje dla server='{server}', name='{name}'.",
        ) from exc

    row = conn.execute(
        """
        SELECT c.id, c.server, c.name, c.class_id, cd.code AS class_code, c.created_at
        FROM character c
        LEFT JOIN class_def cd ON cd.id = c.class_id
        WHERE c.id = ?
        """,
        (profile_id,),
    ).fetchone()
    return {
        "id": row["id"],
        "server": row["server"],
        "name": row["name"],
        "class_id": row["class_id"],
        "class_code": row["class_code"],
        "created_at": row["created_at"],
    }
