# Build log

## What I built and why this track

Track 3: a pack artwork checker with a version tracker. I picked it because the problem is concrete and testable. There is a rule sheet, a product master and 13 artworks, so I could check every finding against the real images instead of guessing.

## Rules versus AI

**Every check is a fixed rule. OCR is the only machine learning step (Tesseract's LSTM model).**

Reasons:

- **Every finding has to cite a rule, and a reviewer has to trust it.** A regex for "Batch No." or a comparison of MRP 499 against 449 is exact and explainable. It also gives the same answer every time. An LLM saying "looks fine" is none of those things.
- **The rules are mostly lookups.** Net quantity, MRP and ingredient order all come from the product master. Required declarations, banned words and spelling are patterns and string distance. A model would add cost and latency without catching more.
- **No API key, no per check cost, works offline.** The check runs in about 1.5 s on CPU, and the whole thing deploys as one container.
- **The business can change the rules.** Every pattern, threshold and word list is in `backend/rules/rules.yaml`, not in code.

Where AI would genuinely help, and where I'd add it next:

- **Paraphrased claims (rule 3.1).** Today a printed claim passes if it is close to an approved claim (RapidFuzz `token_set_ratio` ≥ 85). Banned medical and absolute words are always caught by word lists. A true rewording such as "adds glow" for "boosts radiance" would be flagged as `UNAPPROVED_CLAIM` for a human to clear. That is the safe direction, but a small embedding or LLM similarity check would reduce those flags. It should only ever downgrade a flag to "probably approved, confirm", never silently pass a claim.
- **Photos of printed packs.** Perspective, glare and curved surfaces need a stronger OCR or vision model than Tesseract.

## OCR decisions (most of the time went here)

The first plain Tesseract run was not usable. I fixed it one artwork at a time:

| Problem seen | Fix |
|---|---|
| Lines from the front and back panels merged into one line | Split the image at the gutter: the widest run of background coloured columns in the middle 30% to 70% |
| Garbage text on the front panels of A05, A06 and A11, and A04's title read out of order | The dashed panel border confused page layout, so each panel is cropped just inside the border |
| Small back panel text misread | Panels are scaled up 2x before OCR |
| "200 ml" on the coloured front was missed | Second pass in sparse text mode (psm 11). Words that don't overlap the first pass and have confidence ≥ 50 are added |
| A11's MRP came out as "NEW 640.00" | It was printed about 4 px tall. Tiny lines are read again at 6x, giving "649.00" and a correct `MRP_TEXT_TOO_SMALL` finding instead of a wrong "MRP missing" |
| Common slips: `!` or `\|` for l, "mi" for ml, "Mig." for Mfg. | A short `ocr_fixes` list in rules.yaml, applied before matching |

**Legibility rule 2.1.** Text height is the median word height of a line. The MRP and net quantity must be at least 0.7x the median ingredient line height. Correct artworks print the MRP at about 9 px against 11 to 12 px for ingredients, which is visibly the same size class. A strict 1.0 ratio raised false alarms on every correct pack. A11 at about 4 px against 12 px is caught clearly.

**Low confidence.** If a line that decides a finding is read at confidence below 60, the app adds a `NEEDS_MANUAL_CHECK` warning instead of trusting it. Warnings show in the app and the per version reports. They are left out of `check_results.csv`, which lists problems only.

## Workflow decisions

- **Order and permissions are enforced on the server**, not by hiding buttons:
  - Reviewing out of turn returns 403.
  - The uploader cannot decide on their own version.
  - Designers cannot review, and reviewers cannot upload.
- **A rejection requires a comment.** Approving a version that failed the automated check also requires a written reason, so overriding the checker leaves a trace.
- **A new version supersedes the one in review** and restarts at the design lead step.
- **When a version becomes ready to print, the previous ready version is marked superseded**, so only one version is ever ready.
- **Timing.** Each version stores when its current step started, and each action stores how long it waited. The dashboard shows time in step, and the history shows "took 3h".

## Trustworthy history

`audit_events` is append only:

- An SQLAlchemy listener raises on any update or delete.
- Each row stores `sha256(previous_hash + canonical JSON of the event)`.
- `GET /api/audit/verify` recomputes the chain.

A test edits a row with raw SQL, bypassing the ORM, and confirms the verify call reports the chain as broken at that row. A database admin could still rewrite the whole chain. The fix for that is to publish the head hash somewhere outside the database, for example in a daily email or object storage with retention. I note it here and did not build it.

## Testing

- `test_checker.py` runs the engine on all 13 artworks and asserts the exact set of error types for each. That gives zero false alarms on A01, A02_v2, A08 and A12. It also checks that every finding has a rule id, that spelling details name the misspelt word, and that the product is identified correctly.
- `test_workflow.py` covers:
  - the full review: v1 rejected by regulatory with a comment, v2 approved through all five steps
  - order enforcement
  - "designer approves own artwork" (403)
  - role checks
  - a single ready version
  - supersede behaviour
  - notifications
  - audit tamper detection
- Manual end to end: an unseen artwork (A01 with the batch line painted out) was uploaded through the API. It was caught as `BATCH_NUMBER_MISSING`, then rejected, fixed in v2 and approved by all five roles, and the audit chain stayed valid.
- `docker compose up` was run against Postgres 16: seed, OCR inside the container, the API and the frontend all worked, and the chain verified after a restart.

## Not finished

- **Login is a demo user picker** that sends an `X-User-Id` header. Roles are enforced on the server, but there is no password or SSO. The next step is OAuth or a magic link login, with the role stored on the user.
- **No database migrations.** Tables are created at startup. Alembic would be added before any real data.
- **No semantic claim matcher** (see above).
- **Only flat digital artwork is supported**, not photos of printed packs.
- **Single tenant**, with no file size or type limits beyond what the image library accepts.

## AI tools used

I used Claude (Anthropic) as a coding assistant for scaffolding, for debugging the OCR cases above, and for drafting these docs. I decided the design, checked every finding against the artworks myself, and wrote the tests from the rule sheet.
