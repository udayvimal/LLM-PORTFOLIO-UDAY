# Pack Artwork Checker and Version Tracker

A web app that checks a pack artwork against the labelling rules and the product master as soon as it is uploaded. It then moves each version through design lead, brand, regulatory, quality and print vendor approvals, keeping a tamper evident history. Every finding names the rule it breaks and is boxed on the artwork. Nothing becomes "ready to print" until all five people have approved it.

![Dashboard](docs/screenshots/dashboard.png)

## The problem

Pack artwork is reviewed over WhatsApp and email. Files get lost, nobody is sure which version is final, people don't know it's their turn, and every label is checked by eye. One missing net quantity, MRP or manufacturer address can stop a printed batch from being sold.

This app answers three questions for every artwork:

1. **Is it safe to print, and if not, what is wrong and where?** An automated check runs in about 1.5 seconds per upload.
2. **Which version is final, and who is it waiting on?** The app shows version history, the current step, the time spent in each step, and every approval or rejection with its comment.
3. **Can the history be trusted?** Each audit event is hash chained to the one before it. Editing or deleting a past event breaks the chain, and the app shows that it is broken.

## Results

These come from `python scripts/generate_check_results.py` on the 13 artworks provided. The full output is in [`output/check_results.csv`](output/check_results.csv).

| Metric | Value |
|---|---|
| Problems reported on A01 to A12 | **17 across 9 artworks** |
| False alarms on the correct artworks (A01, A02_v2, A08, A12) | **0** |
| Findings that cite a rule from `rules.md` | **100%** |
| Check time per artwork | about 1.5 s (Tesseract, CPU only) |
| Tests | **25 passing** (checker on all 13 artworks, workflow, permissions, audit tamper) |

| Artwork | What the checker reports | Rule |
|---|---|---|
| A01 | No problems | |
| A02 | MRP printed as Rs 499, master says Rs 449 (A02_v2 fixes it and passes) | 1.3 |
| A03 | No net quantity on either panel | 1.2 |
| A04 | "Cures hair fall", "100% guaranteed results" | 3.2, 3.3 |
| A05 | Ascorbyl Glucoside missing from the ingredient list | 1.11 |
| A06 | No batch number, no expiry | 1.5, 1.7 |
| A07 | "Niacinamde" in the product name and ingredients, "DIRECTONS" heading | 2.2 |
| A08 | No problems | |
| A09 | Hair oil labelled "200 g" instead of 200 ml | 1.2 |
| A10 | No manufacturer address, licence number or customer care | 1.8, 1.9, 1.10 |
| A11 | MRP printed far smaller than the ingredient text, no "inclusive of all taxes" | 2.1, 1.4 |
| A12 | No problems | |

| Finding boxed on the artwork | Tiny MRP caught (A11) |
|---|---|
| ![Findings](docs/screenshots/artwork_findings.png) | ![Small MRP](docs/screenshots/artwork_small_mrp.png) |

## How it works

```mermaid
flowchart LR
    A[Upload v1, v2 ...] --> B[OCR<br/>Tesseract, per panel]
    B --> C[Rule engine<br/>rules.yaml + product_master.csv]
    C --> D[Findings<br/>rule id, detail, box]
    D --> E[Review workflow<br/>5 steps in order]
    E -->|reject + comment| A
    E -->|all approve| F[Ready to print]
    E --> G[Audit log<br/>SHA-256 hash chain]
    E --> H[Notifications<br/>email or outbox]
```

1. **OCR** (`backend/app/checker/ocr.py`). The artwork is split into front and back panels at the gutter, trimmed inside the dashed border and scaled up 2x. Tesseract then reads it twice: once in paragraph mode to keep line order, and once in sparse mode to pick up isolated text such as "200 ml" on a coloured front. Lines too small to read cleanly are read again at 6x. Each word keeps its box and confidence, so findings can be drawn on the image.
2. **Rule engine** (`backend/app/checker/engine.py`, `backend/rules/rules.yaml`). The engine first identifies the product from the largest text on the front, then checks every rule in `rules.md` against the product master:
   - mandatory declarations 1.1 to 1.12
   - net quantity and MRP size against ingredient text (2.1)
   - spelling of the name, headings and ingredients with fuzzy matching (2.2)
   - ingredient order
   - claims against the approved list, plus banned medical and absolute words (3.1 to 3.3)

   Patterns, thresholds and word lists live in YAML, so they can change without touching code. Any decisive line read with low confidence is flagged `NEEDS_MANUAL_CHECK` instead of being guessed.
3. **Workflow** (`backend/app/workflow.py`). Versions move through the five steps of rules.md section 4 in order:
   - A rejection needs a comment and sends the artwork back to design.
   - A new version supersedes the old one and restarts from step 1.
   - The uploader cannot approve their own version.
   - Only one version can be ready to print at a time.
   - Approving a version that failed the automated check needs a written reason.
   - All of these rules are enforced on the server, not in the UI.
4. **Audit log** (`backend/app/audit.py`). This is an append only table: the ORM refuses updates and deletes, and each row stores `sha256(previous hash + event)`. `GET /api/audit/verify` recomputes the whole chain.
5. **Notifications** (`backend/app/notify.py`). The next reviewer is told when it's their turn, and the designer is told about a rejection. Messages go by SMTP when `SMTP_HOST` is set. Otherwise they appear in the in-app outbox.
6. **Frontend** (`frontend/`). React, TypeScript and Tailwind. It has a dashboard with "waiting on you", artwork review with boxed findings, a step tracker, version history with time per step, upload, the audit log and notifications.

| Version history with who, when and how long | Hash chained audit log |
|---|---|
| ![Version history](docs/screenshots/version_history.png) | ![Audit log](docs/screenshots/audit_log.png) |

## Requirement to feature

| Brief asks for | Where it is |
|---|---|
| Know within minutes if an artwork is safe to print | Check runs on upload; findings boxed on the image with the rule id |
| Export a check report for any artwork | `GET /api/versions/{id}/report.csv` and `.json`, buttons on every version |
| Full version history, who approved or rejected and why | Version tabs and history timeline on each artwork |
| Who it's waiting on and how long each step took | Dashboard "waiting on" and "time in step"; "took 3h" on each action |
| History can be trusted | Hash chained, append only audit log with a verify endpoint |
| Upload an artwork we haven't seen | `POST /api/check` or the Upload page; product is identified from the artwork |
| Designer cannot approve their own artwork | Server returns 403; covered by tests |
| Never ready to print without every human approval | Status changes only after the print vendor approves step 5 |
| Every finding says which rule | `rule_id` is required on every finding; tested on all 13 artworks |

## Run it

Backend (Python 3.11+, with Tesseract installed: `apt install tesseract-ocr` or `brew install tesseract`):

```bash
cd backend
pip install -r requirements.txt
python -m app.seed --reset                  # demo users, 8 products, A01 to A12 with review history
uvicorn app.main:app --port 8000            # API, docs at /docs
python -m pytest -q                         # 25 tests
python scripts/generate_check_results.py    # rewrites output/check_results.csv
```

Frontend:

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api to :8000
npm run build      # or build once; FastAPI then serves it at http://localhost:8000
```

Pick a demo user on the login screen. Each user has one role: designer, design lead, brand manager, regulatory, quality or print vendor. Switch users from the header to walk an artwork through every step. Login is a demo user picker, not real authentication (see BUILD_LOG).

### Docker (app + Postgres)

```bash
docker compose up --build    # http://localhost:8000
```

The image installs Tesseract, builds the frontend and serves both from one container. The demo data is seeded only when the database is empty.

### Deploy

**Railway (recommended, one service).** Push this repo, create a project from it, and add the Postgres plugin. Railway builds the Dockerfile and sets `PORT`. Set:

```
DATABASE_URL=${{Postgres.DATABASE_URL}}
APP_URL=https://<your-app>.up.railway.app
```

The same URL serves the API and the frontend. Add a volume at `/app/backend/storage` so uploads survive redeploys.

**Vercel frontend + Railway backend (optional).** Put the real Railway URL into `frontend/vercel.json`, then import the repo on Vercel with root directory `frontend`. `/api` calls are rewritten to Railway, so no CORS setup is needed.

Environment variables are listed in [`.env.example`](.env.example).

## Project layout

```
backend/
  app/checker/      OCR and rule engine
  app/              API, models, workflow, audit, notifications, seed
  rules/rules.yaml  every pattern, threshold and word list
  data/             rules.md, product_master.csv, the 13 artworks
  tests/            checker and workflow tests
frontend/src/       React app
output/             check_results.csv
docs/               brief and screenshots
```
