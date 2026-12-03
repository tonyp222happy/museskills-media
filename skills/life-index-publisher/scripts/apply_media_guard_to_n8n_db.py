#!/usr/bin/env python3
"""Patch the live life-index-n8n SQLite DB with video_url + FB video + media guard.

Per life-index-pipeline.md §2.4:
1. Adds `video_url` column + `data_table_column` metadata row on `life_index_publish_queue` if missing.
2. Updates BOTH `workflow_entity` (nodes + connections) and active `workflow_history` snapshot
   for `...0013` while preserving existing credential bindings from live FB/Threads HTTP nodes.
3. Creates a timestamped backup before writing.
"""

from __future__ import annotations

import argparse
import json
import secrets
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB = Path("/home/hello1/life-index-n8n/data/database.sqlite")
WORKFLOW_JSON = Path(__file__).resolve().parent.parent / "workflows" / "13-publisher-gated.json"
QUEUE_TABLE_ID = "4lvzFwb82fh7BrSW"


def _ensure_video_url_column(conn: sqlite3.Connection) -> bool:
    """Add `video_url` to queue physical table + data_table_column metadata if absent."""
    table_name = f"data_table_user_{QUEUE_TABLE_ID}"
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if table_name not in tables:
        return False

    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}
    added = False
    if "video_url" not in cols:
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN video_url TEXT")
        added = True

    if "data_table_column" in tables:
        meta_cols = {r[1] for r in conn.execute("PRAGMA table_info(data_table_column)").fetchall()}
        existing = conn.execute(
            "SELECT 1 FROM data_table_column WHERE dataTableId = ? AND name = 'video_url'",
            (QUEUE_TABLE_ID,),
        ).fetchone()
        if not existing:
            max_idx_row = conn.execute(
                "SELECT COALESCE(MAX(\"index\"), 0) FROM data_table_column WHERE dataTableId = ?",
                (QUEUE_TABLE_ID,),
            ).fetchone()
            next_idx = int(max_idx_row[0]) + 1 if max_idx_row else 10
            col_id = secrets.token_hex(8)
            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            if {"id", "name", "type", "index", "dataTableId", "createdAt", "updatedAt"}.issubset(meta_cols):
                conn.execute(
                    'INSERT INTO data_table_column (id, name, type, "index", dataTableId, createdAt, updatedAt) '
                    "VALUES (?, 'video_url', 'string', ?, ?, ?, ?)",
                    (col_id, next_idx, QUEUE_TABLE_ID, now_iso, now_iso),
                )
            else:
                conn.execute(
                    'INSERT INTO data_table_column (id, name, type, "index", dataTableId) '
                    "VALUES (?, 'video_url', 'string', ?, ?)",
                    (col_id, next_idx, QUEUE_TABLE_ID),
                )
            added = True
    return added


def _merge_nodes_preserving_credentials(live_nodes_raw: str, template_nodes: list[dict]) -> str:
    """Replace/add nodes from 13-publisher-gated.json while keeping live credentials."""
    live_nodes = json.loads(live_nodes_raw)
    live_by_name = {n.get("name"): n for n in live_nodes}

    fb_cred = None
    th_cred = None
    for n in live_nodes:
        creds = n.get("credentials")
        if not creds:
            continue
        name = n.get("name", "")
        if "Facebook" in name and not fb_cred:
            fb_cred = creds
        if "Threads" in name and not th_cred:
            th_cred = creds

    merged = []
    for tmpl in template_nodes:
        node = json.loads(json.dumps(tmpl))
        name = node.get("name", "")
        existing = live_by_name.get(name)
        if existing and existing.get("credentials"):
            node["credentials"] = existing["credentials"]
        elif "Facebook" in name and fb_cred:
            node["credentials"] = fb_cred
        elif "Threads" in name and th_cred:
            node["credentials"] = th_cred
        merged.append(node)
    return json.dumps(merged, ensure_ascii=False)


def patch_database(db_path: Path, workflow_json_path: Path) -> dict:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite DB not found: {db_path}")

    wf = json.loads(workflow_json_path.read_text(encoding="utf-8"))
    template_nodes = wf["nodes"]
    template_connections = json.dumps(wf["connections"], ensure_ascii=False)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = db_path.with_name(f"{db_path.name}.bak-{stamp}")
    shutil.copy2(db_path, backup)

    conn = sqlite3.connect(str(db_path))
    try:
        video_col_added = _ensure_video_url_column(conn)
        rows = conn.execute(
            "SELECT id, name, activeVersionId, nodes FROM workflow_entity WHERE id LIKE '%0013' OR name LIKE '%publisher%'"
        ).fetchall()
        if len(rows) != 1:
            raise RuntimeError(f"Expected 1 publisher workflow row, found {len(rows)}")
        wf_id, wf_name, active_ver_id, nodes_raw = rows[0]

        new_entity_nodes = _merge_nodes_preserving_credentials(nodes_raw, template_nodes)
        conn.execute(
            "UPDATE workflow_entity SET nodes = ?, connections = ? WHERE id = ?",
            (new_entity_nodes, template_connections, wf_id),
        )

        hist_updated = 0
        if active_ver_id:
            hist_row = conn.execute(
                "SELECT versionId, nodes FROM workflow_history WHERE versionId = ?",
                (active_ver_id,),
            ).fetchone()
            if hist_row:
                new_hist_nodes = _merge_nodes_preserving_credentials(hist_row[1], template_nodes)
                conn.execute(
                    "UPDATE workflow_history SET nodes = ?, connections = ? WHERE versionId = ?",
                    (new_hist_nodes, template_connections, active_ver_id),
                )
                hist_updated = 1

        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "backup": str(backup),
        "video_url_column_added": video_col_added,
        "workflow_id": wf_id,
        "workflow_name": wf_name,
        "active_version_updated": bool(hist_updated),
        "next_step": "docker restart life-index-n8n",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply media guard + video_url + FB video to live life-index-n8n DB.")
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
