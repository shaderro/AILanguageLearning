# Standalone Analyze Text

Open `http://localhost:5173/analyze-text.html`. This is a separate static entry served by Vite and copied to `dist` by the normal build. Main Assistant React routes and styles are unchanged.

The entry uses `public/analyze-text/styles.css` for the Figma design tokens and shared visual primitives, `engine.js` for the existing reading API adapters and review state, and `flow.js` for the independent upload → preview → reading → review → results renderers.

## Live flow

Sign in through the embedded Analyze Text Account page on the same origin for database persistence; it reuses the existing account and magic-link flow. The independent page uses the existing bearer token or session cookie and reading APIs. Paste and TXT/MD imports run in the browser; URL/PDF extraction uses `/api/v2/german-reading/import` endpoints. Limits are 800 words / 12,000 characters and 10 MB for PDF files. The interface only advertises formats supported by the backend.

Paragraph mode uses sentence segmentation; line mode preserves nonempty source lines. Both use paragraph knowledge analysis. Preview saves mastered/learning flags, reading highlights each expression, and ordinary review excludes mastered points. Selecting an answer confirms it; correct answers advance after one second, while incorrect answers show feedback and wait for continuation. Mistake review keeps the original score.

The sample link (`?sample=1`) provides a clearly labeled, local three-sentence interaction walkthrough. It does not call AI or write data. Live AI analysis and question generation require configured model credentials. Guests keep local articles; signed-in users use database-backed articles and checkpoints.

## Article study persistence

`database-store.js` selects the authenticated database adapter or guest local adapter. Legacy local articles, analysis snapshots, question sets and study checkpoints are imported once per source ID into their first account without new AI calls. Old article URLs are mapped to database IDs. Imports and pending writes are scoped to the account; local originals are retained as a backup.

`user_reading_studies` stores one row per user/article. No row means `not_started`; `in_progress` stores a checkpoint, while terminal `completed` stores only completion metadata and clears the checkpoint. PUT `/api/v2/german-reading/articles/{id}/study` uses revisions for checkpoint writes, and completion cannot be downgraded by replay actions or delayed writes. Analysis completion and vocabulary mastery remain independent.

`library-session.js` saves unfinished preview/reading/review cursors and necessary review state. Completed Start Over and Review Questions always start from the beginning and retain no replay checkpoints. `completed-reading.js` displays all sentences for finished articles and lets users select a sentence for knowledge, translation and audio. This full reading mode is used from every entry into a finished article's reader.

The new table is created by the existing `Base.metadata.create_all()` startup initialization on SQLite and PostgreSQL. No existing tables or article IDs are deleted. Browser legacy IDs are explicitly mapped to server IDs during import.

## Content identity at creation

Fresh analysis requests first reuse an owned article with the same normalized body and content language, independently of its title, level, reading mode or UI language. Existing analyses and study states remain authoritative; reuse opens the saved session rather than resetting preview progress. NFC, line-ending and horizontal-space differences are normalized, while case, punctuation and internal line breaks remain significant.

`reading_article_keys` is an additive table with a unique per-user content hash. Competing database writers converge on one article; failed analyses retry the same ID, with the request key fencing late workers. Legacy matching prefers a finished article and is indexed lazily. Browser guests use an in-flight request map, an origin-scoped Web Lock and a final storage check. Historical copies and their study data are retained; this does not perform a destructive historical merge.

## Verification

- Vite production build passes; existing bundle-size and duplicate-attribute warnings remain outside this change.
- Browser checks cover paste import status, vocabulary/grammar preview, known-point filtering, translation, sentence advancement, wrong-answer feedback, results and mistake review.
- Desktop layout checked at 1440 px; mobile layout checked at the browser's narrow default size.
- JavaScript syntax, Python compilation and a line-segmentation check pass.
- Live backend health and registration of reading import routes verified. No authenticated live AI submission was performed.

## Reading quality fixes (2026-12-01)

- Explanation requests use the account UI language, independently of learning
  language. A per-call system contract covers definitions, context notes and
  grammar occurrence explanations without mutating shared assistant prompts.
  The UI language at generation time determines the explanation language.
  Changing UI language affects only subsequently generated explanations. Existing
  definitions and context explanations keep their original language; reopening or
  reuploading the same article reuses those stored explanations. Do not add
  per-UI-language explanation regeneration or translation on language switches.
- Sentence splitting consumes terminal punctuation runs and closing quotation
  marks together. Standalone punctuation fragments attach by exact source spans.
  Tiny units are combined within the same original line before Analyze Text
  annotation; poem/line mode remains unchanged. Existing stored sentence IDs are
  not resegmented or migrated.
- HTML extraction prefers semantic article/main content; removes structural
  navigation, hidden blocks, newsletters and related-content wrappers; preserves
  article headings; and avoids duplicate nested list/quotation paragraphs.
  PDF OCR, columns and running-header cleanup remain separate work.
- Translation uses the existing quick-translation endpoint, caches by sentence
  and target language, and grows the current card downward. Browser checks verify
  its top position stays unchanged.
- Auto read is opt-in per account/guest. It reads newly selected sentences in the
  article language, does not replay on knowledge rerenders, and cancels on exit.
  Browser voice availability and autoplay permissions still apply; manual speech
  remains available.
- Dashboard matches desktop Figma dimensions at tall widths and uses compact
  section spacing on short desktops. The full layout with two continue cards and
  three Explore cards fits 1276x604 without clipping. Mobile remains scrollable.
- Validation: 125 backend tests, 21 Node check groups and Vite build passed;
  isolated browser checks cover Daily Review reveal/refresh/resume/completion/
  next batch/random/all ratings, translation positioning and auto-read behavior.
  No paid model request was made in this verification.


## Daily upload policy (2026-12-01)

Analyze Text deliberately has no credit integration at this stage. Signed-in
accounts can create one new article per Beijing calendar day (UTC+08:00, midnight
reset), shared across all learning languages. Guests can use the built-in sample;
real analysis, file/URL imports and generated review calls require authentication.

`reading_upload_days` records an account/day slot. Article creation, attempt
ownership and reservation commit together under the existing per-user DB lock.
Successful analysis consumes the slot in the content transaction; failures release
it. A 15-minute stale attempt can be replaced only after fencing its old worker.
No credit balance or ledger is changed. Retries use the same article ID; completed
content reuse remains allowed after the quota is used. Historical articles from
before deployment are not counted retrospectively. Slots are attributed to the
submission day, including analyses that finish after midnight.

`GET /api/v2/german-reading/upload-quota` returns remaining/status/day/timezone and
an absolute reset timestamp. Excess new submissions return HTTP 429 with
`code=daily_upload_limit`. Existing article access and review endpoints are not
quota gated. Local browser imports follow the same new-article limit and replay
idempotently; when blocked, remaining local articles stay on the device without
blocking account initialization. Deleting an article does not restore a consumed
slot. The additive table is created by normal backend startup.


## Optional AI preparation check

The source page has an unchecked-by-default `AI text check (optional)` toggle.
Off preserves the existing program-only segmentation path (knowledge generation
still uses AI). On calls authenticated `POST /prepare` before tokenization and
knowledge generation. The model returns an ordered, complete candidate partition;
the server maps IDs to exact code-point ranges and validates grouping limits.
No replacement text from the model is used. Merges are capped at three candidates
and 300 characters; blank paragraphs and line-mode boundaries are preserved.

Noise confidence >= 0.8 becomes a *proposed* exclusion, not automatic deletion.
Lower-confidence suggestions are retained and flagged. Every proposal is shown
before analysis; the user chooses checked text, original text, or editing. Model
confidence is not an accuracy guarantee. Failure pauses with the original intact.

`reading_preparations` caches validated results by account/source SHA/language/
reading mode/prompt version. The client submits only `preparation_id`; the server
verifies its owner and source/settings. Changed source or settings cannot reuse
old ranges. Checks neither consume daily article quota nor call credit billing;
formal analysis still atomically acquires the daily slot. Existing article reuse
bypasses rechecking/regeneration. The additive cache table is installed on startup.

Original raw text and the audit plan (including proposed exclusions and warnings)
persist with the analysis snapshot. Tokenization/IDs run on confirmed units;
source anchors still address the untouched original. Article Review generation
uses the approved body so page noise is not reintroduced. Existing explanations
remain in their generation-time UI language.

See root `ANALYZE_TEXT_PROCESS_FLOW.md`, `docs/diagrams/analyze-text-flow.svg`,
synthetic fixtures and live model evidence under `scripts/checks/fixtures` and
`docs/guides/reading-preparation-live*.json`. The initial model report is retained
alongside the revised-prompt result rather than treating the first trial as a pass.
