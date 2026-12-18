# Cognitive Document RPA: Motor Claims from Inbox to Core System

A digital worker that reads incoming motor insurance claim documents, understands them, checks them against business rules and keys the good ones into a legacy claims screen with an RPA bot. Anything risky goes to a human review queue with the reasons and fields already filled in. Every step is also exposed as a skill API with an OpenAPI 3.0 spec, the format used to import custom skills into an orchestrator such as watsonx Orchestrate.

![Operations dashboard](docs/screenshots/dashboard.png)

## The problem

Claims teams receive PDFs and emails in many formats: claim forms, garage estimates, police reports and unrelated mail. A person reads each packet, checks the policy, compares the estimate, and retypes everything into a core system that has no API. That keying work is slow, repetitive and error prone, while the real judgement (is this claim safe to process?) gets squeezed.

## Results

From `python -m idp.run` on 90 synthetic claim packets (203 documents) with known answers. Layout C of every document type was **never** used to write rules or train models, so it measures how the bot handles a format it has not seen.

| Metric | Value |
|---|---|
| Rule breaking claims caught | **40 / 40** |
| Risky claims keyed in automatically | **0** |
| Routing accuracy (straight through vs the right exception) | **96.7%** |
| Field extraction accuracy, seen layouts / unseen layout | **99.1% / 99.4%** |
| Document classification, inbox / unseen layout only | 95.1% / 80.0% |
| Straight through rate | 53.3% |
| Bot entry success | **100% of 48 claims**, 0 retries |
| Bot time per claim | 0.28 seconds |

The only mistakes were 2 good claims sent to a human because the claimant's name was written in capitals, which the name rules do not read yet. The system fails safe: a weak read becomes a human review, never a wrong entry.

## How it works

```mermaid
flowchart LR
    A[Inbox<br/>PDFs and emails] --> B[Document classifier<br/>claim form, estimate, FIR, other]
    B --> C[Field extraction<br/>labels, patterns, Watson NLU]
    C --> D[Business rules<br/>YAML]
    D -->|passes| E[RPA bot<br/>Playwright]
    E --> F[Legacy claims portal<br/>reference read back]
    D -->|fails| G[Human review queue<br/>reasons + fields]
    H[Skills API<br/>OpenAPI 3.0] -.-> C
    H -.-> D
    H -.-> E
```

1. **Document classification** (`idp/extract.py`): a scikit learn model with word and character n gram features sorts every document into claim form, repair estimate, police FIR or other.
2. **Field extraction** in three layers, each with a confidence score:
   - known form labels such as `Policy Number:` (learned from layouts A and B)
   - format patterns that work on any layout: policy numbers (correcting the common scan error of O for 0), dates in four formats, Indian registration numbers, rupee amounts
   - names through the **Watson Natural Language Understanding** API (`ibm-watson` SDK) when credentials are set, otherwise local rules for signatures, "my name is" and labelled names
3. **Business rules** (`rules/claim_rules.yaml`, `idp/pipeline.py`): required fields, minimum confidence, active policy, incident date inside the policy period and not in the future, claim within the sum insured, FIR required for theft, and claim amount within 10% of the garage estimate. Thresholds live in YAML so the business can change them without code.
4. **RPA bot** (`idp/bot.py`): Playwright drives a real browser through the legacy portal (`idp/portal.py`), converts values into what the screen demands (DD/MM/YYYY dates, amounts without commas, capitalised loss types), saves, reads the reference number back, retries once on failure and keeps screenshots as audit evidence.
5. **Skills API** (`idp/service.py`): `extractClaim`, `validateClaim` and `submitClaim` as REST endpoints. `python -m idp.service` exports `orchestrate/openapi.json`.
6. **Operations dashboard** (`dashboard.py`): straight through rate, exceptions by reason, the review queue and the bot run log.

| Bot fills the legacy screen | Reference read back as evidence |
|---|---|
| ![Bot filling the form](docs/screenshots/bot_filled_form.png) | ![Confirmation](docs/screenshots/bot_confirmation.png) |

## Where this fits in a cognitive process automation team

| This project | Role in a delivery |
|---|---|
| Classifier and field extraction | Cognitive document understanding in front of a bot |
| Watson NLU adapter with local fallback | Watson API call with a safe fallback |
| YAML business rules | Process definition owned by the business |
| Playwright bot on a screen with no API | The RPA bot an RPA architect would design |
| OpenAPI skills | Skills an orchestrator imports and chains |
| Review queue with reasons | Human in the loop for exceptions |

This is an independent learning project and is not affiliated with IBM. The Watson NLU adapter needs your own IBM Cloud credentials. All tests and the evaluation run on the local fallback, so they need no account.

## Run it

```bash
pip install -r requirements.txt
python -m playwright install chromium   # skip if Google Chrome is installed
python -m idp.run                        # build documents, run pipeline and bot, score results
streamlit run dashboard.py               # operations view
uvicorn idp.service:app --port 8000      # skills API, docs at /docs
python -m pytest -q                      # 7 tests, including a real browser run
```

To use Watson NLU for names, set `WATSON_NLU_APIKEY` and `WATSON_NLU_URL` (see `.env.example`).

## Project structure

```
idp/
  documents.py   synthetic claim packets with ground truth and realistic noise
  extract.py     document classifier, field extraction, Watson NLU adapter
  pipeline.py    business rules and routing
  portal.py      legacy claims portal stand in (Flask)
  bot.py         Playwright RPA bot
  service.py     skills API and OpenAPI export
  run.py         end to end run and evaluation
rules/           business rules in YAML
orchestrate/     exported OpenAPI 3.0 spec
data/            generated inbox, decisions and bot log
eval/            results
dashboard.py     Streamlit operations view
```

## Limitations and next steps

- Documents are synthetic and text based. Real scans need an OCR step in front of the classifier.
- Names in capitals are not read yet. A title case pass or Watson NLU would fix the 2 false exceptions.
- The portal is a local stand in. A production bot would add login handling, session timeouts and a credential vault.
- Import `orchestrate/openapi.json` into an orchestrator and chain the three skills behind a conversational front end.
