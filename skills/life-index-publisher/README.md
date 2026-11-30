# Life Index Publisher — n8n Skill

Production-tested n8n automation that turns a weekly content idea queue into
approved, published posts on Facebook Pages and Threads, with a human approval
gate, publish locks, and video support.

## What's in this skill

| File | What it is |
|---|---|
| `workflows/10-bootstrap-data-tables.json` | One-shot: creates the n8n Data Table queue |
| `workflows/11-idea-intake-held-queue.json` | Idea intake -> draft -> held queue (publish locked) |
| `workflows/12-human-review-decision.json` | Human review: approve / edit / reject via webhook |
| `workflows/13-publisher-gated.json` | Scheduled publisher: FB photo + Threads TEXT/IMAGE/**VIDEO** |
| `docs/SETUP.md` | Full setup guide (imports, credentials, locks) |
| `docs/TESTING.md` | Test matrix + live run evidence |

## Design principles (what makes this safe to share)

1. **Publish lock by default.** Every queue row starts `publish_locked=1`. Nothing
   goes out without an explicit human approve action (workflow 12).
2. **No credentials in the files.** All workflow JSONs have credential references
   stripped. You wire your own after import.
3. **Video never publishes blind.** The Threads VIDEO branch waits for container
   status FINISHED before publishing. Errors or timeout dead-end — never publish.
4. **Idempotent scheduling.** The publisher picks one unlocked row per run and
   marks `publish_attempted`, so a retry storm can't double-post.

## Status

- 4 workflows, 103 nodes total
- Threads VIDEO branch proven end-to-end 2026-11-30 against the live Threads API
  (container create -> poll -> FINISHED, no publish)
- 10 most recent production executions: 7 success / 3 error
  (163, 161, 160 — investigated, see TESTING.md)

## Who this is for

Anyone running a personal "weekly content" pipeline: idea -> draft -> human
review -> multi-platform publish (Facebook Page + Threads), with optional
talking-head / demo video posts (9:16 with burned-in captions).
