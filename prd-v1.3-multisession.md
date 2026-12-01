# LinkText — Dashboard & Daily Review PRD

**Version:** 1.2<br>
**Date:** 2026-11-30<br>
**Status:** Product decisions confirmed; Dashboard design created in Figma

## 0. Confirmed decisions

| Item | Decision |
|---|---|
| Default Daily Review session size | 10 knowledge points maximum |
| Review feedback | Forgot / Difficult / Remembered |
| Unfinished session | Resume the existing session before creating a new one |
| Concurrent sessions | At most one In Progress Daily Review session per user |
| Remaining due items | Preserve their original due dates |
| Knowledge module | Long-term knowledge database; not a direct review entry |
| Article Review | Remains in Reading and shares knowledge state with Daily Review |
| Daily Review question UI | Reuse the existing post-reading Review question, feedback, and completion UI |

After a session is completed, the user may explicitly start another batch. Completing all due items is never mandatory.

## 1. Product overview

LinkText turns reading questions and discoveries into reusable, structured knowledge. The product separates three user-facing responsibilities:

- **Reading:** acquire and understand knowledge in article context.
- **Knowledge:** store, search, inspect, and connect accumulated knowledge.
- **Daily Review:** retrieve knowledge from memory according to its review schedule.

Article Review already exists after reading and can also be revisited independently. Daily Review is a cross-article review workflow; it does not replace Article Review.

### Goals

1. Make Dashboard the daily learning hub.
2. Help users resume unfinished reading.
3. Surface recommended articles and user-uploaded unread articles.
4. Schedule cross-article knowledge review based on memory state.
5. Keep Knowledge a database, not an overwhelming “review everything” screen.
6. Share one user knowledge state across Article Review and Daily Review.

### Non-goals for V1

- Full FSRS implementation or trained personalized forgetting curves.
- Review All / Review Now from Knowledge.
- Generating a new AI question on every session.
- Streaks, leaderboards, social learning, or elaborate gamification.
- Advanced review analytics.

## 2. Information architecture

Top-level navigation remains:

1. Home
2. Reading
3. Knowledge

Daily Review is entered from Dashboard; it is not a new top-level navigation item.

### Home / Dashboard

Daily Learning Hub containing:

1. Continue Reading
2. Daily Review
3. Explore Reading

### Reading

Article lifecycle:

- Preview
- Reading
- Review
- Article History

Article Review remains article-based.

### Knowledge

Personal Knowledge Database:

- Grammar
- Vocabulary
- Search and filters
- Knowledge detail
- Source context and occurrences
- Knowledge relationships
- Review history and state metadata

Do not add Review All or Review Now. Knowledge detail may show last reviewed and next review dates.

### Review Engine

Backend service shared by Article Review and Daily Review:

- User Knowledge State
- Review Event history
- Spaced-repetition scheduling
- Daily queue selection
- Review Session persistence

## 3. Dashboard page specification

### 3.1 Page hierarchy

Use this fixed order:

1. Page Header
2. Continue Reading
3. Daily Review
4. Explore Reading

Keep the order stable. When review is due, give Daily Review clear visual prominence without making the dashboard a KPI-heavy page.

### 3.2 Page Header

Content:
- Greeting, e.g. “Good morning!”
- Supporting line, e.g. “Your learning space.”
- Current date is optional.

Avoid unnecessary statistics such as total learning days or streaks.

### 3.3 Continue Reading

Purpose: reduce the effort required to resume an unfinished article.

Visibility:
- Show when at least one unfinished article exists.
- Feature the most recently opened unfinished article.
- If multiple unfinished articles exist, optionally show a View all link to Reading / In Progress.

Card content:
- Article title and cover (if available)
- Language and level
- Last opened
- Current stage
- Reading progress (when meaningful)
- Continue CTA

CTA mapping:

| Article stage | CTA |
|---|---|
| Preview | Continue Preview |
| Reading | Continue Reading |
| Review | Continue Review |

Clicking the card must resume the saved stage and position, not restart the article. Mark the most recently opened item as “Last opened”.

### 3.4 Daily Review card

Purpose: communicate the current review workload and provide Start / Resume.

When due items exist, show:
- Total due count
- Number selected for the current session
- Grammar and Vocabulary counts for the selected session
- Estimated duration
- Start Review CTA

Example:
- 24 knowledge points due
- 10 selected for this session
- Grammar 4 · Vocabulary 6
- Approximately 5–8 min

If an unfinished session exists:
- Show Active / In progress.
- Show completed / total and remaining count.
- CTA becomes “Resume review”.
- The existing session always takes precedence over queue regeneration.

If no due items exist:
- Show “You’re all caught up!”
- Explain that no knowledge points are due today.
- Optionally show the next scheduled review date.
- Offer Explore Reading.
- Do not pull forward not-yet-due knowledge just to fill the card.

If more than 10 items are due:
- Show total due count and 10 selected.
- Show the remaining count.
- Explain that remaining items stay due and can be reviewed in another session.
- Do not reset their due dates.

### 3.5 Explore Reading

Two distinct sources:

**Recommended**
- System-recommended new articles.
- Cover, title, language, difficulty, estimated reading time, short description, Start Reading.

**Your Library**
- User-uploaded articles not yet started.
- Title, language, upload date, status, Open / Start Reading.

Visually distinguish system recommendations from user uploads. Hide an empty subsection or show a lightweight upload/browse entry point.

### 3.6 Empty and exceptional states

| Scenario | Behavior |
|---|---|
| No in-progress article | Hide Continue Reading or show a lightweight prompt |
| No due review | Show “You’re all caught up” |
| No recommended article | Show upload or browse entry |
| No uploaded unread article | Hide subsection or show Upload CTA |
| All sections empty | Give a clear first learning action |
| Active session exists | Show Resume, not Start |
| Due count exceeds 10 | Show selected and remaining counts |

## 4. Figma specification

Figma destination: `LinktextDesignSystem` → page `Analyze Text — Redesign`.

Dashboard frames created:
1. `Home / Dashboard — Default (Due Review)`
2. `Home / Dashboard — Empty Review`
3. `Home / Dashboard — Active Session`
4. `Home / Dashboard — Overloaded Review`

The existing Review flow remains the interaction reference:
- `04 Review / Question`
- `04 Review / Correct feedback`
- `04 Review / Incorrect feedback`
- `04 Review / Complete`

Daily Review reuses those question and feedback patterns. Dashboard owns only the entry card, queue summary, active-session progress, and resume/start action. Do not create a second visual question system.

Desktop target: 1440 px wide. Preserve the existing top navigation, Inter typography, semantic colors, spacing, border, and radius tokens. Continue using existing article-card components and existing button patterns. Mobile should collapse to one column in the same section order.

## 5. Knowledge data architecture

Keep these concepts separate:

### 5.1 Knowledge Entity

The reusable knowledge concept itself.

Grammar:
- Continue using the existing Grammar Canonical Key: `language::category::subtype`.
- One canonical key should resolve to one knowledge entity.

Vocabulary:
- Use `lemma + sense`.
- Distinct meanings of the same lemma are distinct learning units when the existing model identifies them as separate senses.

### 5.2 Knowledge Occurrence

A particular appearance of an entity in an article.

Suggested fields:
- `knowledge_entity_id`
- `article_id`
- `sentence_id`
- token / text range
- source sentence
- surrounding context

One entity may have many occurrences across articles.

### 5.3 User Knowledge State

One user-specific memory state per entity.

Suggested fields:
- `user_id`
- `knowledge_entity_id`
- `review_state`
- `first_seen_at`
- `last_reviewed_at`
- `next_review_at`
- `interval_days`
- `consecutive_successes`
- `review_count`
- `lapse_count`
- `last_rating`
- `created_at`, `updated_at`

Unique constraint: `(user_id, knowledge_entity_id)`.

Do not create multiple memory states because an entity appears in multiple articles.

## 6. Knowledge review states

Use four core states:

### New
The user has actually encountered the knowledge in Reading, but has not yet completed a valid recall assessment. Initial review is scheduled one day after first exposure.

### Learning
The user is establishing a stable memory. Use relatively short intervals and adjust based on recall feedback.

### Review
The user has achieved repeated successful recall. Intervals grow, but the item remains eligible for long-term maintenance.

### Relearning
An item that was in Review was forgotten. Shorten the interval and rebuild memory. Successful recall returns it to Learning.

State flow:

`New → Learning → Review`

`Review → Relearning → Learning → Review`

“Due” is not a review state. It is derived from `next_review_at`:

- Not Due
- Due
- Overdue

Examples: `Review + Due`, `Learning + Overdue`.

Do not make Mastered a permanent irreversible state. A future display-only label such as “Well Retained” can be derived from Review state, a long interval, and repeated success; it must not replace the scheduling state.

## 7. Daily Review queue and session logic

### 7.1 Eligibility

An item can enter the queue only if:
1. The user has actually encountered it in Reading.
2. A valid User Knowledge State exists.
3. `next_review_at <= now`.
4. It is not archived or excluded.
5. It has not already been answered in the active session.

Knowledge extracted in the background but never presented to the user must not enter the queue.

### 7.2 Session size

Default maximum: **10 knowledge points per session**.

- 0–9 due: select all.
- 10 due: select all.
- More than 10 due: select the 10 highest-priority items.

Estimate 30–45 seconds per item; roughly 5–8 minutes per session.

### 7.3 Queue priority

First sort by how overdue an item is (oldest due first). For comparable due dates, use:
1. Relearning
2. Learning
3. New
4. Review

Then prefer higher `lapse_count`; use `next_review_at` as a stable tie-breaker. Avoid a complex scoring model in V1.

### 7.4 Batches

Example: 24 due → Session 1 selects 10 → 14 remain due.

After completing a session:
- Show completed count.
- Show remaining due count.
- Offer “Review remaining” and “Done for today”.
- Do not force another batch.
- Remaining items retain their original `next_review_at`.

### 7.5 Session persistence — mandatory behavior

- At most one In Progress Daily Review Session per user.
- On Start Review, first check for an existing In Progress session.
- If one exists, resume it; do not generate a new queue.
- Otherwise, query due items, select up to 10, and persist the ordered items.
- Persist each answer immediately.
- On refresh, browser close, or navigation away, preserve the session.
- Completed items remain completed and never reappear in that session.
- Unanswered items retain their original order.
- Resume at the first unanswered item.
- Only after the current session is completed can another session be created.

A completed session is immutable. An unfinished session must not be silently marked complete or regenerated.

## 8. Review interaction and feedback

Daily Review uses retrieval practice:

1. Show the prompt.
2. User attempts recall.
3. Reveal answer.
4. Show explanation and original context.
5. User chooses a rating.
6. Persist the result and update the state.
7. Move to the next item.

Reuse the existing post-reading Review question types and UI.

Grammar question patterns may include:
- Cloze
- Pattern recognition
- Sentence reconstruction
- Rule recall

Vocabulary question patterns may include:
- Word meaning recall
- Contextual meaning recognition
- Context-based recall

Preserve source sentence and context where available. V1 does not require free-text grading or complex spelling input.

Exactly three ratings:

- **Forgot:** could not recall or answer was wrong.
- **Difficult:** recalled, but with significant effort.
- **Remembered:** recalled comfortably.

Rating is submitted after the answer is revealed.

## 9. V1 scheduling algorithm

Keep scheduling in a backend service, separate from API and UI. These are initial, transparent rules, not a claim of a scientifically fitted forgetting curve.

### Initial exposure
- `review_state = New`
- `interval_days = 1`
- `next_review_at = first_seen_at + 1 day`

### Forgot
- interval = 1 day
- `consecutive_successes = 0`
- increment `lapse_count`
- New / Learning → Learning
- Review → Relearning
- Relearning → Relearning
- next due = now + 1 day

### Difficult
- New → Learning, interval = 2 days
- Learning / Relearning: `max(2, previous_interval × 1.5)`
- Review: `max(1, previous_interval × 1.2)`
- increment consecutive successes
- Relearning returns to Learning after successful recall

### Remembered
- New → Learning, interval = 3 days
- Learning / Relearning: `max(3, previous_interval × 2)`
- Review: `max(3, previous_interval × 2)`
- increment consecutive successes
- Relearning returns to Learning after successful recall
- Learning enters Review after two consecutive successful recalls

Cap intervals at 90 days. Round fractional days consistently (document the chosen rounding behavior in code and tests).

Time:
- Persist timestamps in UTC.
- Display in the user's local timezone.
- V1 interval is a 24-hour duration.
- Travel across time zones must not rewrite historical review timestamps.

Every review creates an immutable Review Event containing:
- user and knowledge entity IDs
- source (`daily_review` / `article_review`)
- session ID when applicable
- rating
- previous and new state
- previous and new interval
- reviewed timestamp
- previous and next due timestamp

## 10. Article Review integration

Article Review and Daily Review are distinct experiences but update the same User Knowledge State when the assessment is explicitly tied to a Knowledge Entity.

If an Article Review question maps to a specific entity:
- Correct answer → Remembered.
- Incorrect answer → Forgot.
- Create Review Event and update state.

Do not infer Difficult from response time or AI confidence. Use Difficult only when the user explicitly selects it.

If a question is general article comprehension and not tied to a specific entity, do not update knowledge states. Never apply an overall article score to every knowledge point.

## 11. Backend data model

Inspect and reuse existing tables before adding new ones.

Suggested models:
- `UserKnowledgeState`
- `ReviewEvent`
- `ReviewSession`
- `ReviewSessionItem`

Review Session:
- user ID
- status (`In Progress`, `Completed`)
- total and completed counts
- created / started / completed timestamps

Review Session Item:
- session ID
- knowledge entity ID
- stable order index
- status
- rating
- answered timestamp
- optional question-content snapshot

Add database constraints and indexes for user/entity uniqueness, active session lookup, due-item lookup, and session item uniqueness. Enforce the one-active-session rule transactionally (for example, a partial unique index where supported, or an equivalent database-safe locking strategy).

## 12. API responsibilities

Follow existing FastAPI naming conventions; these are logical endpoints.

### Dashboard
`GET /api/dashboard`

Return:
- latest in-progress article and other count
- active review session summary
- due review count
- selected count
- Grammar / Vocabulary due counts
- estimated duration
- recommended articles
- uploaded unread articles

Dashboard aggregation must not mutate review state or create a session.

### Daily Review summary
`GET /api/review/daily/summary`

Return:
- total due
- selected count
- remaining count
- selected Grammar / Vocabulary counts
- estimated duration
- active session
- next due date

### Create or resume
`POST /api/review/daily/sessions`

- Resume an existing In Progress session if one exists.
- Otherwise create a queue of up to 10 due entities.
- Persist item order.
- Return the first unanswered item.

### Get session
`GET /api/review/daily/sessions/{session_id}`

Return status, progress, current unanswered item, total, and completed count.

### Submit answer
`POST /api/review/daily/sessions/{session_id}/items/{item_id}/answer`

Request rating: `forgot | difficult | remembered`.

Within one transaction:
1. Validate ownership and session/item state.
2. Reject or idempotently handle duplicate submissions.
3. Create Review Event.
4. Update User Knowledge State.
5. Mark Session Item answered.
6. Return next unanswered item or completion state.

### Complete
`POST /api/review/daily/sessions/{session_id}/complete`

Only allow completion when all session items are answered. Return summary and remaining due count.

## 13. Frontend implementation

### Dashboard
- Reuse existing navigation, article cards, buttons, and design tokens.
- Fetch dashboard aggregation using existing React Query patterns.
- Render Continue Reading, Daily Review states, Recommended, and uploaded unread articles.

### Daily Review
- Route can follow existing routing conventions, e.g. `/review/daily/:sessionId`.
- Reuse the existing Article Review question, answer feedback, and completion components.
- Do not duplicate the question UI.
- Fetch the session from the backend on entry and resume the first unanswered item.

### Knowledge
- Add review-state label, last reviewed, next review, and history if not already available.
- Do not add direct review actions.

Frontend must not independently calculate SRS intervals or queue priority.

## 14. Development sequence for Codex

### Phase 0 — Audit only
Inspect:
- FastAPI structure
- SQLAlchemy models and migrations
- Knowledge extraction and deduplication
- Grammar canonical keys and Vocabulary lemma/sense
- Article Review question/result schema
- Reading states
- React routes, components, React Query patterns
- Existing Figma-aligned design tokens

Deliver a technical plan before editing. Do not change code in this phase.

### Phase 1 — Knowledge state foundation
- Reuse or adapt Entity and Occurrence.
- Add User Knowledge State and Review Event.
- Initialize state only on actual exposure.
- Add migration, uniqueness constraints, and indexes.
- Test entity deduplication across articles and user isolation.

### Phase 2 — Scheduler
Create a dedicated scheduler service with:
- initialize state
- calculate next review
- update state
- derive due status

Unit-test every state/rating combination, interval boundaries, rounding, and timestamps.

### Phase 3 — Daily Review backend
Implement due query, priority ordering, session creation/resume, answer submission, completion, and remaining count.

Test 0, 1, 10, 11, and 24 due items; session resume; stable ordering; duplicate submission; concurrent session creation; transactional consistency.

### Phase 4 — Article Review integration
Map only entity-specific question outcomes to shared state. Preserve existing Article Review history and behavior.

### Phase 5 — Dashboard API
Aggregate in-progress article, active session, due summary, recommendations, and uploaded unread articles. Do not create sessions in this endpoint.

### Phase 6 — Frontend
Implement Dashboard and its states, then Daily Review entry/resume and completion using existing Review UI. Add Knowledge state metadata.

### Phase 7 — QA
Verify deduplication, shared state, queue priority, session persistence, idempotency, empty/overloaded states, timezone behavior, and query performance.

## 15. Product acceptance flows

### A. Learn new knowledge
1. User opens an article.
2. Preview filters known items.
3. Reading presents unknown items.
4. System records actual exposure.
5. Article Review runs.
6. Entity-specific assessment updates the entity state.
7. New items enter their first review schedule.

### B. Daily Review
1. Dashboard displays due count.
2. User starts review.
3. System creates or resumes a session of up to 10.
4. User recalls, reveals, and rates each item.
5. Each result is persisted immediately.
6. Session summary shows completed and remaining due items.

### C. Resume
1. User starts 10-item session.
2. Completes 4 items.
3. Leaves the page.
4. Returns to Dashboard.
5. Sees 4 / 10 completed.
6. Resumes at item 5 with the original order.

### D. Overloaded queue
1. 24 items are due.
2. Dashboard shows 24 due / 10 selected.
3. User completes 10.
4. Remaining 14 retain original due dates.
5. User may start another batch or finish for today.

### E. Knowledge database
User can search, inspect details, see source articles, status, and review history, but cannot trigger a bulk review from Knowledge.

## 16. Future considerations

- Replace the rule-based scheduler with FSRS when enough reliable review history exists.
- Personalized retention models by knowledge type and question type.
- Cross-article Knowledge Network.
- Review analytics based on real events.

## 17. Codex implementation brief

Implement incrementally in the existing repository. Known stack: FastAPI, PostgreSQL, SQLAlchemy, React, Vite, Tailwind, React Query. Confirm actual conventions before editing.

Fixed constraints:
1. 10 items maximum per session.
2. Exactly Forgot / Difficult / Remembered.
3. Resume unfinished session before creating another.
4. At most one active session per user.
5. Completed items never reappear in that session.
6. Unanswered items keep their original order.
7. Unselected items keep original due dates.
8. Knowledge remains a database.
9. Article Review and Daily Review share User Knowledge State.
10. Reuse existing Article Review UI and preserve existing modules.

Required deliverables after implementation:
- Files created and modified
- Database migrations
- API endpoints
- Scheduler implementation
- Unit and integration test results
- Frontend routes and components
- Remaining issues and product decisions

Do not combine all phases into one unreviewable change. Start with Phase 0 audit and report the technical plan before modifying code.


---

# PRD Addendum — Multi-Session Daily Review

**Version:** 1.3<br>
**Date:** 2026-11-30<br>
**Status:** Confirmed product behavior; supersedes any conflicting single-session-per-day interpretation.

## A. Session limit vs. daily limit

The limit of 10 applies to an individual Daily Review Session only.

- Maximum 10 knowledge points per Session.
- No daily Session-count limit.
- No daily review-item limit.
- Users may complete additional Sessions while due items remain.
- A new Session is created only after the previous Session is completed and the user explicitly requests another batch.

Do not interpret “10 items per Session” as “10 items per day”.

## B. Post-session decision

When the current Session is completed, evaluate the current due queue.

### If 10 or more due items remain

Show:
- `Session Completed`
- Number reviewed in the completed Session
- Number of due items remaining
- Primary CTA: `Review Next 10`
- Secondary CTA: `Done for Today`

Clicking `Review Next 10` creates the next Session with up to 10 due knowledge points. Clicking `Done for Today` returns to Dashboard and does not create a Session.

### If 1–9 due items remain

Show:
- `Session Completed`
- Number reviewed in the completed Session
- Number of due items remaining
- Primary CTA: `Review Remaining N`
- Secondary CTA: `Done for Today`

The next Session contains all remaining due items.

### If zero due items remain

Show:
- `You're all caught up!`
- No next-session CTA.
- Offer `Explore Reading` as the next learning action.

## C. Session status terminology

These terms are not interchangeable:

- **Session Completed:** the current batch is fully answered.
- **All Caught Up:** the user's current due queue contains zero eligible items.

Never label a completed 10-item Session as “Daily Review Completed” if other due items remain.

## D. Session creation and resume precedence

On every Start / Resume entry:
1. Check for an existing In Progress Session.
2. If one exists, resume it before considering a new queue.
3. If none exists, a new Session may be created only through an explicit user action.
4. Persist the selected item IDs and order.
5. Completed items remain completed; unanswered items keep their original order.
6. Unselected due items retain their original due timestamps.

The post-completion CTA is the explicit user action that authorizes creation of the next batch. Do not automatically create a new Session when a Session completes.

## E. Dashboard state matrix

| State | Required content | Primary action | Secondary action |
|---|---|---|---|
| Due / Not Started | Total due, up to 10 selected, type breakdown, estimate | Start Review | — |
| In Progress | Completed / total, remaining in active Session | Resume Review | — |
| Session Completed / 10+ remaining | Reviewed count, remaining due count | Review Next 10 | Done for Today |
| Session Completed / 1–9 remaining | Reviewed count, exact remaining count | Review Remaining N | Done for Today |
| All Caught Up | Zero due, next learning suggestion | Explore Reading | — |

## F. V1 exclusions

Do not implement `Practice Ahead` in V1. Reviewing items before their scheduled due date should remain outside the normal spaced-repetition queue, so review history and scheduling data are not distorted.

## G. Engineering acceptance tests

1. 27 due items → first Session has 10; after completion, 17 remain due.
2. User selects `Review Next 10` → second Session contains 10; no Session is created before this click.
3. After second Session completes, 7 remain → CTA reads `Review Remaining 7`.
4. After final Session completes, zero remain → show `You're all caught up!`.
5. User chooses `Done for Today` → no new Session is created.
6. User exits with an active Session → next entry resumes it, even if additional due items have since appeared.
7. A completed Session is not reopened; the next batch is a new Session.
8. Due timestamps for items not selected into a Session are not modified.
9. There is no daily Session-count or item-count cap.
10. `Session Completed` and `All Caught Up` are represented as distinct UI and backend conditions.
