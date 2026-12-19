from __future__ import annotations

import copy
import json
import os
import sqlite3
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = ROOT / "sf.db"
UNLOCKS_PATH = ROOT / "data" / "knowledge" / "unlocks.yaml"
FACTS_PATH = ROOT / "data" / "knowledge" / "facts.yaml"
GUIDES_DIR = ROOT / "data" / "guides"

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


def _get_or_create_game_version(
    conn: sqlite3.Connection, patch: str | None
) -> str:
    if not patch or patch == "unknown":
        gv_patch = "unknown"
        gv_id = "gv_unknown"
        is_active = 0
    else:
        gv_patch = patch
        gv_id = f"gv_{patch}"
        is_active = 1

    conn.execute(
        """
        INSERT INTO game_version (id, patch, is_active)
        VALUES (?, ?, ?)
        ON CONFLICT(patch) DO UPDATE SET
            is_active = CASE WHEN excluded.patch = 'unknown' THEN game_version.is_active ELSE excluded.is_active END
        """,
        (gv_id, gv_patch, is_active),
    )
    row = conn.execute(
        "SELECT id FROM game_version WHERE patch = ?", (gv_patch,)
    ).fetchone()
    if row is None:
        raise RuntimeError(f"Nie udało się pobrać game_version dla patch={gv_patch}")
    return row[0]


def _upsert_fact(
    conn: sqlite3.Connection,
    *,
    fact_id: str,
    fact_key: str,
    value_json: str,
    source_type: str,
    source_url: str | None,
    source_note: str | None,
    verified_at: str | None,
    game_version_id: str,
    status: str,
) -> str:
    existing_by_key = conn.execute(
        """
        SELECT id FROM knowledge_fact
        WHERE key = ? AND game_version_id = ?
        """,
        (fact_key, game_version_id),
    ).fetchone()
    if existing_by_key is not None:
        target_id = existing_by_key[0]
    else:
        existing_by_id = conn.execute(
            "SELECT game_version_id FROM knowledge_fact WHERE id = ?",
            (fact_id,),
        ).fetchone()
        if existing_by_id is not None and existing_by_id[0] != game_version_id:
            target_id = f"{fact_id}__{game_version_id}"
        else:
            target_id = fact_id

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
            target_id,
            fact_key,
            value_json,
            source_type,
            source_url,
            source_note,
            verified_at,
            game_version_id,
            status,
        ),
    )
    row = conn.execute(
        """
        SELECT id FROM knowledge_fact
        WHERE key = ? AND game_version_id = ?
        """,
        (fact_key, game_version_id),
    ).fetchone()
    if row is None:
        raise RuntimeError(f"Brak knowledge_fact dla klucza: {fact_key}")
    return row[0]


def seed_database(
    db_path: Path | None = None,
    *,
    unlocks_path: Path = UNLOCKS_PATH,
    facts_path: Path = FACTS_PATH,
    guides_dir: Path = GUIDES_DIR,
) -> None:
    if db_path is None:
        env_path = os.environ.get("SF_DB_PATH")
        db_path = Path(env_path) if env_path else DEFAULT_DB_PATH

    unlocks_data = yaml.safe_load(unlocks_path.read_text(encoding="utf-8"))
    facts_data = (
        yaml.safe_load(facts_path.read_text(encoding="utf-8"))
        if facts_path.exists()
        else {}
    )
    stage_files = sorted(guides_dir.glob("stage_*.yaml"))
    stages_data = [
        yaml.safe_load(path.read_text(encoding="utf-8")) for path in stage_files
    ]

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")

    try:
        with conn:
            # 1. game_version (UNIQUE(key, game_version_id) nie chroni przy NULL,
            #    dlatego brak wersji mapujemy na patch='unknown', is_active=0)
            unlock_defaults = unlocks_data.get("defaults", {})
            unlock_gv_id = _get_or_create_game_version(
                conn, unlock_defaults.get("game_version")
            )

            # 2. knowledge_fact + unlock (z unlocks.yaml)
            for item in unlocks_data.get("unlocks", []):
                mechanic = item["mechanic"]
                fact_id = f"fact_unlock_{mechanic}"
                fact_key = f"unlock.{mechanic}"
                status = (
                    item.get("status")
                    or unlock_defaults.get("status")
                    or "unverified"
                )
                source_type = (
                    item.get("source_type")
                    or unlock_defaults.get("source_type")
                    or "community"
                )
                source_url = item.get("source_url") or unlock_defaults.get("source_url")
                source_note = item.get("source_note") or unlock_defaults.get(
                    "source_note"
                )
                verified_at = item.get("verified_at") or unlock_defaults.get(
                    "verified_at"
                )
                payload = json.dumps(item, ensure_ascii=False)

                fact_id = _upsert_fact(
                    conn,
                    fact_id=fact_id,
                    fact_key=fact_key,
                    value_json=payload,
                    source_type=source_type,
                    source_url=source_url,
                    source_note=source_note,
                    verified_at=verified_at,
                    game_version_id=unlock_gv_id,
                    status=status,
                )

                unlock_id = f"unlock_{mechanic}"
                existing_unlock = conn.execute(
                    "SELECT id FROM unlock WHERE mechanic = ? AND fact_id = ?",
                    (mechanic, fact_id),
                ).fetchone()
                if existing_unlock is not None:
                    target_unlock_id = existing_unlock[0]
                else:
                    existing_unlock_by_id = conn.execute(
                        "SELECT fact_id FROM unlock WHERE id = ?",
                        (unlock_id,),
                    ).fetchone()
                    if existing_unlock_by_id is not None and existing_unlock_by_id[0] != fact_id:
                        target_unlock_id = f"{unlock_id}__{unlock_gv_id}"
                    else:
                        target_unlock_id = unlock_id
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
                        target_unlock_id,
                        mechanic,
                        item["label"],
                        item["min_level"],
                        json.dumps(item.get("extra", []), ensure_ascii=False),
                        fact_id,
                    ),
                )

            # 3. knowledge_fact (z facts.yaml)
            fact_defaults = facts_data.get("defaults", {})
            fact_gv_id = _get_or_create_game_version(
                conn, fact_defaults.get("game_version")
            )
            for item in facts_data.get("facts", []):
                fact_key = item["key"]
                safe_id = fact_key.replace(".", "_")
                fact_id = f"fact_{safe_id}"
                status = item.get("status") or fact_defaults.get("status") or "unverified"
                source_type = (
                    item.get("source_type")
                    or fact_defaults.get("source_type")
                    or "other"
                )
                source_url = item.get("source_url", fact_defaults.get("source_url"))
                if not source_url and item.get("source_urls"):
                    source_url = item["source_urls"][0]
                source_note = item.get("source_note", fact_defaults.get("source_note"))
                verified_at = item.get("verified_at", fact_defaults.get("verified_at"))
                value_json = json.dumps(item.get("value"), ensure_ascii=False)

                _upsert_fact(
                    conn,
                    fact_id=fact_id,
                    fact_key=fact_key,
                    value_json=value_json,
                    source_type=source_type,
                    source_url=source_url,
                    source_note=source_note,
                    verified_at=verified_at,
                    game_version_id=fact_gv_id,
                    status=status,
                )

            # 4. guide_stage + guide_task (wszystkie pliki stage_*.yaml)
            #    Najpierw NULL w next_stage_id, żeby nie złamać FK niezależnie od kolejności plików.
            next_links: list[tuple[str, str]] = []
            for stage_data in stages_data:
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

                next_code = st.get("next_stage")
                if next_code:
                    next_links.append((stage_id, next_code))

                # 5. guide_task -> 3 wiersze na zadanie (eco / f2p / premium)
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

            # 6. Powiązanie next_stage_id dopiero po zapisaniu wszystkich etapów
            for stage_id, next_code in next_links:
                exists = conn.execute(
                    "SELECT 1 FROM guide_stage WHERE id = ?", (next_code,)
                ).fetchone()
                if exists:
                    conn.execute(
                        "UPDATE guide_stage SET next_stage_id = ? WHERE id = ?",
                        (next_code, stage_id),
                    )
    finally:
        conn.close()


def main() -> None:
    seed_database()
    print("Seed zakończony pomyślnie.")


if __name__ == "__main__":
    main()
