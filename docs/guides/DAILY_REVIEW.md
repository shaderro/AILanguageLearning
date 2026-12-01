# Daily Review implementation

Implemented against `prd-v1.3-multisession.md`. On 2026-11-30 the user additionally
confirmed **random review after clearing all due items, with ratings updating the
schedule**. This overrides the PRD's V1 Practice Ahead exclusion for that explicit
random mode; it never silently adds ahead-of-time items to a normal due session.

## Data and enrollment

- `knowledge_entities` identifies reusable concepts; `knowledge_point_entities`
  maps the existing article knowledge-point IDs without replacing them.
- Grammar reuses the established normalized `language::category::subtype` key.
  Historical grammar without canonical metadata has a kind/language/exact-title
  fallback. There is no language-specific title keyword matching.
- Vocabulary and expressions share the Vocabulary review category. Identity uses
  the existing language, NFC lemma, POS, and explicit sense key. Different senses
  or languages are not merged.
- `knowledge_occurrences` preserves article-local sentence IDs, ranges, and context.
  A reusable entity never substitutes another article's example sentence.
- `user_knowledge_states` has one row per user/entity. Initial state is New,
  interval 1, and first due = first exposure + 24 hours.
- Extraction, Preview, opening Knowledge, Dashboard, and migration do not enroll
  points. The reading client reports only an actually visible knowledge card for
  the active/selected sentence. An unselected full-article view enrolls nothing.
- A valid entity-specific Article Review answer is also an explicit encounter
  within the Reading workflow. This supports old articles without fabricated
  historical exposure logs. Correct = Remembered; incorrect = Forgot.
- General/ambiguous article comprehension questions update no memory states.
- Legacy Learning/Mastered filters remain independent display preferences. They
  are not permanent SRS states and are not used to infer historical exposure.
- New guest encounters can migrate on account import with their actual recorded
  times; old article completion/mastery alone never creates a memory state.

## Scheduling

`backend/services/review_scheduler.py` owns the pure algorithm. All new review
timestamps persist in UTC and serialize with `Z`; the client displays local time.
Days are 24-hour durations. Fractional days use **ROUND_HALF_UP** and cap at 90.

- Forgot: interval 1, reset successes, add a lapse. Review/Relearning becomes
  Relearning; New/Learning becomes Learning.
- Difficult: New gets 2 days; Learning/Relearning gets max(2, interval × 1.5);
  Review gets max(1, interval × 1.2).
- Remembered: New gets 3 days; other states get max(3, interval × 2).
- Both successful ratings increment consecutive successes. The first success
  from Relearning returns to Learning. Learning reaches Review after the second
  consecutive success. Review remains eligible for later forgetting/relearning.
- The next date is calculated from the current assessment time, including random
  review. Revisiting a sentence does not postpone an existing schedule.
- Every scored assessment appends a Review Event with before/after state,
  interval, due dates, rating, source, and UTC time. No API edits history; ORM
  updates of existing events are rejected.

## Queue, sessions, and concurrency

- A normal queue includes exposed, accessible, non-archived, non-excluded states
  with `next_review_at <= now`.
- Order: oldest exact due timestamp; ties prefer Relearning, Learning, New,
  Review; then higher lapse count and stable entity ID.
- Up to 10 distinct entities per session; no daily item/session cap.
- An existing In Progress session in the selected learning language takes
  precedence over a new mode or newly due items. Languages have independent
  sessions; persisted order never changes.
- A per-user transactional write lock serializes mutations in SQLite and
  PostgreSQL. A partial unique index additionally prevents two active sessions for the
  same user and content language.
- Questions are durable snapshots from accessible, entity-specific cached
  Article Review questions. If absent, a deterministic recall prompt reveals the
  existing definition and validated source. Session creation makes no AI call.
- Only the current unanswered item can be revealed or rated. Rating before
  reveal is rejected. A revealed answer survives reload.
- Answer/event/state/progress/completion persist in one transaction. Repeating
  the same item/rating is idempotent; changing its rating is rejected.
- The final answer completes the session. Completion cannot skip pending items.
  Completed sessions are never reopened or silently replaced.
- Unselected due dates remain unchanged. Explicitly starting another session is
  required after completion; viewing Dashboard does not create one.
- Random review is available only with zero due items and no unfinished session.
  It selects up to 10 encountered entities, preferring items outside the previous
  batch and filling from that batch only when the collection is too small.
- Article Review submissions use a durable attempt ID and server-side answer
  correctness. Offline retry reuses the same ID rather than scoring twice.

## HTTP integration

All endpoints require the current authenticated account.

- `GET /api/dashboard`: read-only reading cards and Daily Review summary.
- `GET /api/review/daily/summary`: due/selected/remaining counts, Grammar and
  Vocabulary counts, 30–45 seconds/item estimate, active and latest completed
  sessions, next due time, and random availability.
- `POST /api/review/daily/sessions`: `{ "mode": "due" | "random",
  "ui_language": "English" | "Chinese" }`; create or resume, return current item.
- `GET /api/review/daily/sessions/{id}`: restore fixed order/current item.
- `POST /api/review/daily/sessions/{id}/items/{item_id}/reveal`: persist reveal,
  return cached answer/explanation/context.
- `POST /api/review/daily/sessions/{id}/items/{item_id}/answer`:
  `{ "rating": "forgot" | "difficult" | "remembered" }`.
- `POST /api/review/daily/sessions/{id}/complete`: idempotent completed summary;
  rejects an unfinished batch.
- `POST /api/v2/german-reading/articles/{id}/exposures`:
  `{ "sentence_id": 1, "knowledge_point_ids": [123] }`.
- `POST /api/v2/german-reading/articles/{id}/review/answers`:
  `{ "question_id": 456, "selected_answer": 0, "attempt_id": "uuid" }`.
  Question ID is the numeric suffix of `rq:456`; selected answer is the original
  option index, unaffected by frontend shuffling.
- `GET /api/review/knowledge/{entity_id}?before_id=...&limit=20`: personal state
  and paginated review history. No direct review action is added to Knowledge.
- `PATCH /api/review/knowledge/{entity_id}`: archive/exclude preferences.

Reading/Knowledge responses include `knowledge_entity_id`, `review_state`, and
`review_memory`. The analyze-text client reports encounters/answers and displays
last/next review times in Knowledge details.

## Dashboard and Daily Review UI

`/analyze-text.html` opens Home. Reading opens the existing article library;
Knowledge opens the existing knowledge database. Article links with `text_id`
still restore the article's own stage and checkpoint.

The dashboard follows Figma `2784:973` with the updated five-state review card in
`2793:943`. It shows up to two Continue Reading cards. Explore combines available
preset recommendations and unread uploads, and is completely omitted if both
collections are empty. No placeholder articles are inserted.

The review card emphasizes the next/current session: Start Session, Resume
Session, Review Next N, or Review N Random Items. The completed badge applies to
a session completed on the user's local calendar day. An empty review collection
does not offer an unavailable random batch. Guests can browse their local
articles and are offered sign-in for account-based Daily Review.

Daily Review composes the same question and feedback renderers/styles as Article
Review. It reveals the cached answer before offering Forgot / Difficult /
Remembered, saves the rating before advancing, and persists a pending write for
safe retry if the connection fails. `?daily_review={session_id}` restores the next
unanswered item. Completion offers another explicit batch or Done for today.
Daily sessions never overwrite an article's Preview/Reading/Review checkpoint.

## Migration and checks

Startup adds the seven new tables for SQLite and PostgreSQL, then idempotently
indexes old article points. Existing article/point IDs, source text, mastery,
article checkpoints, and cached questions are preserved. It infers no past review
events, first-seen dates, or schedules from old extraction/mastery.

Standalone migration (same `ENV`/database settings as the backend):

```powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.migrations.migrate_daily_review
```

Isolated checks:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest scripts.checks.test_daily_review scripts.checks.test_daily_review_api
node scripts/checks/test_review_sync.mjs
node scripts/checks/test_dashboard.mjs
node scripts/checks/test_dashboard_session.mjs
```

These cover all 12 state/rating combinations, rounding/cap/UTC, actual exposure,
shared entities and distinct senses/languages, 27 → 10/10/7 batching, resume,
concurrent starts/answers, immutable completion, account/source isolation,
Article Review integration, random scheduling, import, HTTP validation, and
offline retry, all dashboard states, empty Explore, pending ratings, and tab
conflicts. `scripts/checks/serve_dashboard_fixture.py` serves the real UI/routes
with disposable state fixtures for desktop/mobile visual verification; it never
uses the user's development database. PostgreSQL's partial-index DDL is checked; execution tests use
isolated SQLite rather than a production PostgreSQL database.

## Learning languages (2026-12-01)

- Existing `users.languages_list` and `users.content_language` remain authoritative.
  UI language is independent. Guests use a separate local preference key.
- The supported catalog is `frontend/my-web-ui/public/analyze-text/languages.json`;
  the static app, React account helpers and backend SQL aliases share it.
- Home, articles (before pagination), Knowledge and all Daily Review counts and
  sessions use the selected language. Legacy names and regional tags normalize.
- `review_sessions.content_language` and `uq_review_active_user_language` allow
  paused sessions in several languages. Random eligibility is language-local.
- Startup and `python -m scripts.migrations.migrate_daily_review` run the idempotent
  schema migration. Mixed legacy sessions split by entity language; item IDs,
  snapshots, ratings, timestamps and schedules survive. Review events retain
  their IDs and ratings; only session associations follow moved items.
- Adding/removing a menu language never deletes learning data. Analyze Text
  preference writes use `destination=analyze-text` to avoid seeding legacy-format
  article rows. Existing Analyze Text public preset articles remain available.
- Opening an article or a saved Daily Review link restores its language without
  navigating away. Upload language can differ from current scope; analysis then
  switches to the chosen article language. Switching scopes flushes progress and
  invalidates old async views. Preference failures leave the previous scope active.

Checks: `scripts/checks/test_learning_languages.py`,
`scripts/checks/test_daily_review_api.py`, `scripts/checks/test_learning_languages.mjs`.
