from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = ROOT / "sf.db"


def check_facts(db_path: Path | None = None) -> dict[str, list[str]]:
    if db_path is None:
        env_path = os.environ.get("SF_DB_PATH")
        db_path = Path(env_path) if env_path else DEFAULT_DB_PATH

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        task_rows = conn.execute("SELECT fact_keys_json FROM guide_task").fetchall()
        referenced_keys: set[str] = set()
        for row in task_rows:
            for key in json.loads(row["fact_keys_json"]):
                referenced_keys.add(key)

        fact_rows = conn.execute(
            """
            SELECT kf.key, kf.status
            FROM knowledge_fact kf
            LEFT JOIN game_version gv ON gv.id = kf.game_version_id
            ORDER BY CASE WHEN gv.patch = 'unknown' THEN 1 ELSE 0 END ASC
            """
        ).fetchall()
        status_by_key: dict[str, str] = {}
        for row in fact_rows:
            status_by_key[row["key"]] = row["status"]
    finally:
        conn.close()

    report: dict[str, list[str]] = {
        "missing": [],
        "unverified": [],
        "outdated": [],
        "confirmed": [],
    }
    for key in sorted(referenced_keys):
        status = status_by_key.get(key)
        if status is None:
            report["missing"].append(key)
        elif status == "confirmed":
            report["confirmed"].append(key)
        elif status == "outdated":
            report["outdated"].append(key)
        else:
            report["unverified"].append(key)

    return report


def main() -> int:
    report = check_facts()
    print("Raport faktów używanych w poradnikach:")
    for bucket in ("missing", "unverified", "outdated", "confirmed"):
        keys = report[bucket]
        print(f"  {bucket} ({len(keys)}):")
        for k in keys:
            print(f"    - {k}")
    return 1 if report["missing"] else 0


if __name__ == "__main__":
    sys.exit(main())
