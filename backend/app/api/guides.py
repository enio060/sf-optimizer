from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/guides", tags=["guides"])

DB_PATH = Path(__file__).resolve().parents[3] / "sf.db"
Variant = Literal["eco", "f2p", "premium"]


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@router.get("/{stage_code}")
def get_guide(
    stage_code: str,
    variant: Variant = Query(default="eco"),
) -> dict:
    with _get_conn() as conn:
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
            "SELECT key, status, source_url, verified_at FROM knowledge_fact"
        ).fetchall()
        facts_map = {r["key"]: dict(r) for r in fact_rows}

        tasks = []
        stage_warnings = []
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

            unverified_keys = [
                f["key"] for f in task_facts if f.get("status") not in ("confirmed",)
            ]
            if unverified_keys:
                stage_warnings.append(
                    {"task_code": row["task_code"], "facts": unverified_keys}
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
            "variant": variant,
            "tasks_count": len(tasks),
            "warnings": stage_warnings,
            "tasks": tasks,
        }