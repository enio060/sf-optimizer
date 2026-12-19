from __future__ import annotations

import copy
import json
import sqlite3
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "sf.db"
UNLOCKS_PATH = ROOT / "data" / "knowledge" / "unlocks.yaml"
STAGE_PATH = ROOT / "data" / "guides" / "stage_01_10.yaml"

VARIANTS = ("eco", "f2p", "premium")


def render_params(obj, params: dict):
    """Rekurencyjnie podstawia {{params.x}} w stringach, listach i słownikach."""
    if isinstance(obj, str):
        for k, v in params.items():
            token = f"{{{{params.{k}}}}}"
            if obj == token:
                return v
            obj = obj.replace(token, str(v))
        return obj
    if isinstance(obj, list):
        return [render_params(x, params) for x in obj]
    if isinstance(obj, dict):
        return {k: render_params(v, params) for k, v in obj.items()}
    return obj


def main() -> None:
    unlocks_data = yaml.safe_load(UNLOCKS_PATH.read_text(encoding="utf-8"))
    stage_data = yaml.safe_load(STAGE_PATH.read_text(encoding="utf-8"))

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")

    with conn:
        # 1. game_version
        defaults = unlocks_data.get("defaults", {})
        patch = defaults.get("game_version") or "unversioned-mvp"
        gv_id = f"gv_{patch}"

        conn.execute(
            """
            INSERT INTO game_version (id, patch, is_active)
            VALUES (?, ?, 1)
            ON CONFLICT(patch) DO UPDATE SET is_active = 1
            """,
            (gv_id, patch),
        )
        row = conn.execute(
            "SELECT id FROM game_version WHERE patch = ?", (patch,)
        ).fetchone()
        if row is None:
            raise RuntimeError(f"Nie udało się pobrać game_version dla patch={patch}")
        gv_id = row[0]

        # 2. knowledge_fact + unlock
        for item in unlocks_data.get("unlocks", []):
            mechanic = item["mechanic"]
            fact_id = f"fact_unlock_{mechanic}"
            fact_key = f"unlock.{mechanic}"
            status = item.get("status") or defaults.get("status") or "unverified"
            source_type = (
                item.get("source_type") or defaults.get("source_type") or "community"
            )
            source_url = item.get("source_url") or defaults.get("source_url")
            source_note = item.get("source_note") or defaults.get("source_note")
            verified_at = item.get("verified_at") or defaults.get("verified_at")
            payload = json.dumps(item, ensure_ascii=False)

            conn.execute(
                """
                INSERT INTO knowledge_fact (
                    id, key, value_json, source_type, source_url, source_note,
                    verified_at, game_version_id, status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(key, game_version_id) DO UPDATE SET
                    value_json = excluded.value_json,
                    source_type = excluded.source_type,
                    source_url = COALESCE(excluded.source_url, knowledge_fact.source_url),
                    source_note = COALESCE(excluded.source_note, knowledge_fact.source_note),
                    verified_at = COALESCE(excluded.verified_at, knowledge_fact.verified_at),
                    status = excluded.status
                """,
                (
                    fact_id,
                    fact_key,
                    payload,
                    source_type,
                    source_url,
                    source_note,
                    verified_at,
                    gv_id,
                    status,
                ),
            )
            row = conn.execute(
                """
                SELECT id FROM knowledge_fact
                WHERE key = ? AND (game_version_id = ? OR (? IS NULL AND game_version_id IS NULL))
                """,
                (fact_key, gv_id, gv_id),
            ).fetchone()
            if row is None:
                raise RuntimeError(f"Brak knowledge_fact dla klucza: {fact_key}")
            fact_id = row[0]

            unlock_id = f"unlock_{mechanic}"
            conn.execute(
                """
                INSERT INTO unlock (
                    id, mechanic, label, min_level, extra_conditions_json, fact_id
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(mechanic, fact_id) DO UPDATE SET
                    label = excluded.label,
                    min_level = excluded.min_level,
                    extra_conditions_json = excluded.extra_conditions_json
                """,
                (
                    unlock_id,
                    mechanic,
                    item["label"],
                    item["min_level"],
                    json.dumps(item.get("extra", []), ensure_ascii=False),
                    fact_id,
                ),
            )

        # 3. guide_stage (najpierw NULL w next_stage_id, żeby nie złamać FK)
        st = stage_data["stage"]
        stage_id = st["code"]
        stage_sort_order = int(st.get("sort_order", st["min_level"]))

        conn.execute(
            """
            INSERT INTO guide_stage (
                id, code, name, min_level, max_level, sort_order, next_stage_id, status
            )
            VALUES (?, ?, ?, ?, ?, ?, NULL, ?)
            ON CONFLICT(code) DO UPDATE SET
                name = excluded.name,
                min_level = excluded.min_level,
                max_level = excluded.max_level,
                sort_order = excluded.sort_order,
                status = excluded.status
            """,
            (
                stage_id,
                st["code"],
                st["name"],
                st["min_level"],
                st["max_level"],
                stage_sort_order,
                st.get("status", "unverified"),
            ),
        )
        row = conn.execute(
            "SELECT id FROM guide_stage WHERE code = ?", (st["code"],)
        ).fetchone()
        if row is None:
            raise RuntimeError(f"Brak guide_stage dla code={st['code']}")
        stage_id = row[0]

        # 4. guide_task -> 3 wiersze na zadanie (eco / f2p / premium)
        for task in stage_data.get("tasks", []):
            params = task.get("params") or {}
            variants = task.get("variants") or {}
            for var in VARIANTS:
                vdata = variants.get(var)
                if not vdata:
                    continue
                completion = render_params(
                    copy.deepcopy(vdata.get("completion")), params
                )
                task_id = f"{st['code']}_{task['code']}_{var}"
                conn.execute(
                    """
                    INSERT INTO guide_task (
                        id, stage_id, task_code, variant, category, name, description,
                        priority, sort_order, rationale, spend_json, completion_json,
                        next_task_code, fact_keys_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(stage_id, task_code, variant) DO UPDATE SET
                        category = excluded.category,
                        name = excluded.name,
                        description = excluded.description,
                        priority = excluded.priority,
                        sort_order = excluded.sort_order,
                        rationale = excluded.rationale,
                        spend_json = excluded.spend_json,
                        completion_json = excluded.completion_json,
                        next_task_code = excluded.next_task_code,
                        fact_keys_json = excluded.fact_keys_json
                    """,
                    (
                        task_id,
                        stage_id,
                        task["code"],
                        var,
                        task["category"],
                        task["name"],
                        task["description"],
                        vdata.get("priority", 1),
                        vdata.get("order", 0),
                        vdata.get("rationale", ""),
                        json.dumps(vdata.get("spend", {}), ensure_ascii=False),
                        json.dumps(completion, ensure_ascii=False),
                        vdata.get("next"),
                        json.dumps(task.get("facts", []), ensure_ascii=False),
                    ),
                )

        # 5. Powiązanie next_stage_id dopiero po upewnieniu się, że etap docelowy istnieje
        next_code = st.get("next_stage")
        if next_code:
            exists = conn.execute(
                "SELECT 1 FROM guide_stage WHERE id = ?", (next_code,)
            ).fetchone()
            if exists:
                conn.execute(
                    "UPDATE guide_stage SET next_stage_id = ? WHERE id = ?",
                    (next_code, stage_id),
                )

    conn.close()
    print("Seed zakończony pomyślnie.")


if __name__ == "__main__":
    main()