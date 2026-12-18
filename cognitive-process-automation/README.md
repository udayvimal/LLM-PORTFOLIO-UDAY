# Cognitive Process Automation: User Assist and Agent Assist for Insurance Service

Turn a business process written in plain YAML into two working cognitive solutions:

- **User Assist**: a self service assistant that understands the customer, fills in what they already said, asks only what is missing, calls business systems and hands over to a human with a summary when the rules say so.
- **Agent Assist**: live guidance for a human agent during a call: detected intent, next best action, knowledge articles, a compliance checklist and an end of call summary.

The domain is motor insurance customer service: claim intake, address changes and premium refunds.

![Process Designer](docs/screenshots/1_process_designer.png)

## Why this project

Contact centres run the same processes thousands of times a day. A motor claim call takes an agent about 18 minutes of verifying the policy, typing incident details and deciding whether a surveyor is needed. Most of that work follows written rules. This project converts those written process definitions into automation, keeps the judgement calls (claim severity, intent) with machine learning models, and keeps humans in charge of anything risky.

## Results (synthetic data)

Measured with `python -m eval.run_eval` on held out data and 300 simulated customer journeys. All data is synthetic, so these numbers show how the method behaves, not production results.

| Metric | Value |
|---|---|
| Intent accuracy on held out phrasings (unseen templates) | **95.0%** (macro F1 0.935) |
| Claim severity accuracy on unseen descriptions | 80.0% |
| Entity extraction exact match (policy, date, amount, pincode, phone) | 100% on 17 checks |
| Knowledge article top 1 accuracy | 90% on 10 questions |
| Journeys routed to the correct process | **92.3%** |
| Questions per journey, merged vs one at a time | **1.36 vs 2.0** (32% fewer turns) |
| Estimated agent handling time saved vs the manual baseline | **80.1%** |
| Address changes resolved with no human | 100% |

Most handoffs come from business rules, not from the AI: refunds outside the 15 day free look window, major damage that needs a surveyor, and lapsed policies. Every handoff carries a summary so the customer never repeats themselves.

## How it works

```mermaid
flowchart LR
    A[Process definition<br/>YAML] --> B[Compiler]
    B -->|validate, merge questions,<br/>tag automated / cognitive / human| C[Compiled process]
    C --> D[User Assist<br/>self service]
    C --> E[Agent Assist<br/>live agent guidance]
    F[NLU<br/>intent, entities, severity] --> D
    F --> E
    G[Skill catalog<br/>policy, claims, payments] --> D
    G --> E
    H[Knowledge base] --> D
    H --> E
    I[LLM provider<br/>watsonx.ai or local rules] --> D
    I --> E
```

1. **Process definitions** (`processes/*.yaml`) describe steps in business terms: `collect` a detail, call a `skill`, `classify` with a model, apply a `decision` rule, `respond`, or hand over to a `human` queue. Each step carries the manual minutes it costs today.
2. **The compiler** (`cpa/process.py`) checks the definition before it reaches a customer: unknown skills or models, steps pointing nowhere, unreachable steps, and data used before any step collects it on every path. It then optimises the flow: back to back questions are merged into one turn, and every step is tagged automated, cognitive or human so the automation coverage and time saved are known up front.
3. **Decision rules** such as `severity == 'major' or amount > 50000` are parsed into a syntax tree and evaluated against a whitelist, so a process file can never execute code (`cpa/expr.py`).
4. **NLU** (`cpa/nlu.py`) uses scikit learn models with word and character n gram TF IDF features for intent and claim severity, plus rule based entity extraction for policy numbers, dates, amounts, pincodes and phone numbers. Train and test data are split by template, so accuracy reflects phrasing the model has never seen.
5. **The skill catalog** (`cpa/skills.py`) registers each business action with a name, description, inputs and outputs, the same shape an orchestration catalog uses. Skills run against an in memory SQLite database standing in for the policy, claims and payments systems, and every call is logged.
6. **User Assist** (`cpa/user_assist.py`) runs a compiled process conversation by conversation: prefills anything the first message already contains, asks merged questions, retries politely, and hands over after two failed attempts.
7. **Agent Assist** (`cpa/agent_assist.py`) reads a live transcript and walks the matching process. It runs only read only skills (lookups and eligibility checks) and suggests, never executes, anything that changes a record. It also flags frustration and compliance risks such as an agent asking for a card number.
8. **LLM provider** (`cpa/llm.py`) writes summaries with a watsonx.ai foundation model through the official `ibm-watsonx-ai` SDK when credentials are set, and falls back to a template summary that never invents facts if the model is unavailable or fails.

## How the pieces map to an IBM Cognitive Process Automation stack

| This project | Role in an IBM delivery |
|---|---|
| YAML process definition and compiler | The process definition an automation team converts into a cognitive solution |
| Skill catalog with typed inputs and outputs | Skills that watsonx Orchestrate calls |
| User Assist | A watsonx Assistant style self service assistant |
| Agent Assist | An Agent Assist accelerator that guides a live agent |
| `WatsonxProvider` with rule based fallback | watsonx.ai foundation model (Granite by default) for summaries |

This is an independent learning project and is not affiliated with IBM. The watsonx.ai provider needs your own IBM Cloud credentials. All tests and the evaluation run on the local provider, so they need no account.

## Screenshots

| User Assist | Agent Assist |
|---|---|
| ![User Assist](docs/screenshots/2_user_assist.png) | ![Agent Assist](docs/screenshots/3_agent_assist.png) |

![Skills and results](docs/screenshots/4_skills_results.png)

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py              # console with all four views
python -m pytest -q               # 15 tests
python -m eval.run_eval           # writes eval/results.json and eval/results.md
```

To use watsonx.ai for summaries, copy `.env.example`, fill in your IBM Cloud API key, project ID and region URL, and export the variables before starting the app. The sidebar shows which provider is active. Graphviz (`dot`) is optional and renders the flow diagram on the server.

## Project structure

```
cpa/
  process.py       process definitions and the compiler
  expr.py          safe decision rule evaluation
  nlu.py           intent and severity models, entity extraction
  skills.py        skill catalog backed by SQLite
  user_assist.py   self service conversation engine
  agent_assist.py  live guidance for human agents
  knowledge.py     knowledge base search
  llm.py           watsonx.ai provider with rule based fallback
processes/         three insurance processes in YAML
data/              synthetic training templates and knowledge articles
eval/              evaluation and simulation
tests/             pytest suite
app.py             Streamlit console
```

## Design decisions

- **Rules stay in YAML, not code.** A business analyst can change a threshold such as the Rs 50,000 surveyor limit without a developer, and the compiler catches mistakes before deployment.
- **Agent Assist never writes to a system.** Suggesting a refund is safe. Issuing one without the agent is not.
- **Every AI call has a fallback.** If watsonx.ai times out, the customer still gets a correct summary from rules.
- **Honest evaluation.** Splitting by template instead of by sentence stops the model from being graded on sentences it memorised.

## Limitations and next steps

- Training data is synthetic. With real transcripts the intent model should be retrained and re evaluated.
- Export the skill catalog as OpenAPI so the same skills can be imported into watsonx Orchestrate.
- Replace the SQLite stand in with real policy, claims and payments APIs, keeping the read only rule for Agent Assist.
- Add speech to text so Agent Assist can listen to live calls instead of reading a transcript.
