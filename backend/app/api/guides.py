from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.db import get_db

router = APIRouter(prefix="/guides", tags=["guides"])

Variant = Literal["eco", "f2p", "premium"]


def _list_stages(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, code, name, min_level, max_level, sort_order, next_stage_id, status
        FROM guide_stage
        ORDER BY sort_order ASC, min_level ASC, code ASC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def _build_guide_response(
    conn: sqlite3.Connection,
    stage_code: str,
    variant: Variant,
) -> dict:
    stage = conn.execute(
        "SELECT * FROM guide_stage WHERE code = ?",
        (stage_code,),
    ).fetchone()
    if stage is None:
        raise HTTPException(status_code=404, detail=f"Stage not found: {stage_code}")

    tasks_rows = conn.execute(
        """
        SELECT * FROM guide_task
        WHERE stage_id = ? AND variant = ?
        ORDER BY sort_order ASC, task_code ASC
        """,
        (stage["id"], variant),
    ).fetchall()

    fact_rows = conn.execute(
        """
        SELECT kf.key, kf.status, kf.source_url, kf.verified_at
        FROM knowledge_fact kf
        LEFT JOIN game_version gv ON gv.id = kf.game_version_id
        ORDER BY CASE WHEN gv.patch = 'unknown' THEN 1 ELSE 0 END ASC
        """
    ).fetchall()
    facts_map = {r["key"]: dict(r) for r in fact_rows}

    tasks = []
    stage_warnings = []
    warnings_summary = {"missing": 0, "unverified": 0, "outdated": 0}
    for row in tasks_rows:
        fact_keys = json.loads(row["fact_keys_json"])
        task_facts = []
        for k in fact_keys:
            if k in facts_map:
                task_facts.append(facts_map[k])
            elif k.endswith(".min_level"):
                base_key = k.removesuffix(".min_level")
                base_fact = facts_map.get(base_key)
                if base_fact:
                    task_facts.append(
                        {**base_fact, "key": k, "derived_from": base_key}
                    )
                else:
                    task_facts.append({"key": k, "status": "missing"})
            else:
                task_facts.append({"key": k, "status": "missing"})

        missing_keys = [f["key"] for f in task_facts if f.get("status") == "missing"]
        outdated_keys = [f["key"] for f in task_facts if f.get("status") == "outdated"]
        unverified_keys = [
            f["key"]
            for f in task_facts
            if f.get("status") not in ("confirmed", "missing", "outdated")
        ]
        all_warn_keys = missing_keys + unverified_keys + outdated_keys
        if all_warn_keys:
            warnings_summary["missing"] += len(missing_keys)
            warnings_summary["unverified"] += len(unverified_keys)
            warnings_summary["outdated"] += len(outdated_keys)
            stage_warnings.append(
                {
                    "task_code": row["task_code"],
                    "facts": all_warn_keys,
                    "missing": missing_keys,
                    "unverified": unverified_keys,
                    "outdated": outdated_keys,
                }
            )

        tasks.append(
            {
                "id": row["id"],
                "task_code": row["task_code"],
                "variant": row["variant"],
                "category": row["category"],
                "name": row["name"],
                "description": row["description"],
                "priority": row["priority"],
                "sort_order": row["sort_order"],
                "rationale": row["rationale"],
                "spend": json.loads(row["spend_json"]),
                "completion": json.loads(row["completion_json"]),
                "next_task_code": row["next_task_code"],
                "facts": task_facts,
            }
        )

    return {
        "stage": {
            "id": stage["id"],
            "code": stage["code"],
            "name": stage["name"],
            "min_level": stage["min_level"],
            "max_level": stage["max_level"],
            "next_stage_id": stage["next_stage_id"],
            "status": stage["status"],
        },
        "stages": _list_stages(conn),
        "variant": variant,
        "tasks_count": len(tasks),
        "warnings": stage_warnings,
        "warnings_summary": warnings_summary,
        "tasks": tasks,
    }


@router.get("")
def get_guide_default_or_selected(
    stage: str | None = Query(default=None),
    variant: Variant = Query(default="eco"),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    if stage is None:
        stages = _list_stages(conn)
        if not stages:
            raise HTTPException(status_code=404, detail="No guide stages found")
        stage = stages[0]["code"]
    return _build_guide_response(conn, stage, variant)


@router.get("/{stage_code}")
def get_guide(
    stage_code: str,
    variant: Variant = Query(default="eco"),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    return _build_guide_response(conn, stage_code, variant)