#!/usr/bin/env python3
"""Patch the live life-index-n8n SQLite DB with the media guard from 13-publisher-gated.json.

Per life-index-pipeline.md §2.4, updates BOTH workflow_entity.nodes and the active
workflow_history snapshot so n8n's production schedule runs the updated code.
Creates a timestamped backup before writing.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB = Path("/home/hello1/life-index-n8n/data/database.sqlite")
WORKFLOW_JSON = Path(__file__).resolve().parent.parent / "workflows" / "13-publisher-gated.json"
PATCHED_NODES = ("Pick first publishable", "Build Discord preview")


def patch_database(db_path: Path, workflow_json_path: Path) -> dict:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite DB not found: {db_path}")

    wf = json.loads(workflow_json_path.read_text(encoding="utf-8"))
    desired_code = {
        n["name"]: n["parameters"]["jsCode"]
        for n in wf["nodes"]
        if n["name"] in PATCHED_NODES
    }
    if len(desired_code) != len(PATCHED_NODES):
        raise RuntimeError("Missing expected nodes in 13-publisher-gated.json")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = db_path.with_name(f"{db_path.name}.bak-{stamp}")
    shutil.copy2(db_path, backup)

    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT id, name, activeVersionId, nodes FROM workflow_entity WHERE id LIKE '%0013' OR name LIKE '%publisher%'"
        ).fetchall()
        if len(rows) != 1:
            raise RuntimeError(f"Expected 1 publisher workflow row, found {len(rows)}")
        wf_id, wf_name, active_ver_id, nodes_raw = rows[0]

        def _update_nodes(raw_json: str) -> str:
            nodes = json.loads(raw_json)
            updated = 0
            for node in nodes:
                if node.get("name") in desired_code:
                    node.setdefault("parameters", {})["jsCode"] = desired_code[node["name"]]
                    updated += 1
            if updated != len(PATCHED_NODES):
                raise RuntimeError(f"Only updated {updated}/{len(PATCHED_NODES)} nodes in {wf_name}")
            return json.dumps(nodes, ensure_ascii=False)

        new_entity_nodes = _update_nodes(nodes_raw)
        conn.execute("UPDATE workflow_entity SET nodes = ? WHERE id = ?", (new_entity_nodes, wf_id))

        hist_updated = 0
        if active_ver_id:
            hist_row = conn.execute(
                "SELECT versionId, nodes FROM workflow_history WHERE versionId = ?",
                (active_ver_id,),
            ).fetchone()
            if hist_row:
                new_hist_nodes = _update_nodes(hist_row[1])
                conn.execute(
                    "UPDATE workflow_history SET nodes = ? WHERE versionId = ?",
                    (new_hist_nodes, active_ver_id),
                )
                hist_updated = 1

        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "backup": str(backup),
        "workflow_id": wf_id,
        "workflow_name": wf_name,
        "active_version_updated": bool(hist_updated),
        "next_step": "docker restart life-index-n8n",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply media guard to live life-index-n8n DB.")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Path to database.sqlite")
    args = parser.parse_args(argv)
    try:
        res = patch_database(Path(args.db), WORKFLOW_JSON)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
