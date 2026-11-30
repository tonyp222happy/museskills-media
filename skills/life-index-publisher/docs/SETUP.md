# SETUP

## Prerequisites
- n8n (self-hosted, any recent version with Data Tables feature)
- A Facebook Page + Meta Graph API access token with pages_manage_posts
- Threads account linked to a Meta app with threads_basic threads_content_publish

## 1. Import workflows
In n8n: Workflows -> Import from File, for each JSON in workflows/.
Do NOT start the publisher until step 3 is done.

## 2. Create the queue table
Run workflow 10-bootstrap-data-tables once. It creates the Data Table queue with columns:
source_id, draft_version, draft_hash, queue_state, publish_attempted, publish_locked,
channels, approved_text, is_example, lock_reason, image_url.
(The table name in the original deployment is deployment-specific; update the table
references inside workflows 11/12/13 after import.)

## 3. Wire credentials
- Workflow 13, Facebook Graph API nodes -> your Page access token credential.
- Workflow 13, Threads HTTP nodes -> your Threads access token credential.
  (Credential JSON shape: {"name": "access_token", "value": "<long-lived token>"}.)
- Workflow 12 webhook -> keep it POST-only; protect the review URL.
- Workflow 13 also has a "Discord — post preview" HTTP node that posts a preview
  message to your own Discord channel. Its Authorization header is a placeholder
  `Bot $DISCORD_BOT_TOKEN` — replace with your Discord bot token, or delete the
  node entirely if you don't want Discord previews.

## 4. Understand the safety gates
- New rows are born with publish_locked=1; the publisher only considers
  queue_state=approved AND publish_locked=0 AND publish_attempted=0.
- Approving = workflow 12 setting those fields. No approve, no post. Ever.

## 5. Video posts (optional)
- Host the MP4 at a publicly fetchable URL (raw.githubusercontent.com confirmed
  working; Meta fetches server-side).
- Put the URL in VIDEO_MAP inside workflow 13's "Parse approved payload" node,
  keyed by source_id (example key in this repo: post_video_demo).
- The Threads container must reach FINISHED (~16-24s for a 4.3MB 1080x1920 clip)
  before the publish node fires. Errors/timeouts stop the flow — never publish blind.

## 6. Schedule
Workflow 13's Schedule trigger runs daily 00:00 in the original deployment — change to taste.
