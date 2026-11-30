# TESTING

## Test matrix

| # | Case | Expected | Verified |
|---|---|---|---|
| 1 | Locked row in queue | Publisher skips (no-op) | 2026-11-30 manual execute: no phantom execution |
| 2 | IMAGE post (Threads) | container -> publish -> live | post03/post05 production runs |
| 3 | TEXT post (FB) | Graph publish -> live | post04 production run |
| 4 | VIDEO post (Threads) | VIDEO container -> poll -> FINISHED -> publish | e2e 2026-11-30: create HTTP 200, IN_PROGRESS x2 -> FINISHED (~24s), READY_TO_COMMIT; publish withheld by design (no live video post yet) |
| 5 | Video container ERROR/timeout | flow STOPS, never publishes | false branch dead-ends; publish node inbound edges = 2 verified |
| 6 | Demo/test row | never auto-publishes | test row post_video_demo keeps publish_locked=1 permanently |

## Wiring regression check (after ANY graph edit)
Count inbound edges on the publish commit node. Must be exactly 2:
1. Threads container node [image branch]
2. Video FINISHED? node [true branch only]
The false branch of "Video FINISHED?" dead-ends on purpose.

## Production run history (as of 2026-11-30)
- exec 163 (2026-11-30 04:00 scheduled): ERROR at "Facebook Graph API — publish photo".
  Manual re-run 05:43 succeeded; post04 shows published. Root cause pending — treat
  the FB photo path as intermittently flaky until root-caused.
- exec 164-166: manual runs, success.

## Live-fire checklist before enabling schedule on a fresh install
1. Queue row channels=[threads], approved text -> expect Threads TEXT post.
2. Same row with image_url -> expect IMAGE post.
3. Video row while locked -> expect NO post (gate holds).
4. Unlock video row for one scheduled tick -> expect full VIDEO flow.
