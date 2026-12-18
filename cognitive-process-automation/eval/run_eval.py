"""Measure the solution: model accuracy, entity extraction and simulated journeys.

Run from the project folder:  python -m eval.run_eval
Writes eval/results.json and eval/results.md. All data is synthetic, so these
numbers show how the method behaves, not live production results.
"""
from __future__ import annotations

import json
import random
from collections import Counter
from datetime import date
from pathlib import Path

import yaml
from sklearn.metrics import accuracy_score, f1_score

from cpa import build_platform
from cpa.nlu import DATA, NLU, extract_entities, intent_dataset, severity_dataset, _split
from cpa.user_assist import Session

TODAY = date(2026, 12, 18)
OUT = Path(__file__).resolve().parent
N_JOURNEYS = 300


def model_metrics(nlu: NLU) -> dict:
    _, _, xte, yte = intent_dataset()
    pred = nlu.intent_model.predict(xte)
    _, _, sxte, syte = severity_dataset()
    spred = nlu.severity_model.predict(sxte)
    return {
        "intent_test_utterances": len(xte),
        "intent_accuracy": round(accuracy_score(yte, pred), 4),
        "intent_macro_f1": round(f1_score(yte, pred, average="macro"), 4),
        "severity_test_descriptions": len(sxte),
        "severity_accuracy": round(accuracy_score(syte, spred), 4),
    }


def entity_metrics() -> dict:
    cases = [
        ("claim on POL-104233 for damage on 12/11/2026, estimate Rs 12,000",
         {"policy_number": "POL-104233", "incident_date": "2026-11-12", "amount": 12000}),
        ("policy pol 208871, it happened yesterday, cost ₹45,500",
         {"policy_number": "POL-208871", "incident_date": "2026-12-17", "amount": 45500}),
        ("my number is 9876543210 and new pincode 560034", {"phone": "9876543210", "pincode": "560034"}),
        ("POL-330912 accident today INR 8000",
         {"policy_number": "POL-330912", "incident_date": "2026-12-18", "amount": 8000}),
        ("move my policy POL 412290 to Lucknow 226010", {"policy_number": "POL-412290", "pincode": "226010"}),
        ("refund Rs. 72,000 on pol-517764", {"policy_number": "POL-517764", "amount": 72000}),
        ("it was on 28/10/2026 and the repair is ₹3,200", {"incident_date": "2026-10-28", "amount": 3200}),
        ("no numbers in this sentence at all", {}),
    ]
    total = correct = 0
    for text, expected in cases:
        got = extract_entities(text, TODAY)
        for k, v in expected.items():
            total += 1
            correct += got.get(k) == v
    return {"entity_checks": total, "entity_exact_match": round(correct / total, 4)}


KB_QUERIES = [
    ("what documents do I need for a claim", "claim_documents"),
    ("what is the free look period", "free_look_refund"),
    ("is roadside assistance included", "coverage_basics"),
    ("how long does a refund take", "free_look_refund"),
    ("does my plan cover flood damage", "coverage_basics"),
    ("what is the claim settlement time", "claim_settlement_time"),
    ("I was charged twice for my premium", "duplicate_payment"),
    ("can I claim if my policy expired", "lapsed_policy"),
    ("how do I update my pincode", "address_change"),
    ("when should I talk to a person", "escalation_policy"),
]


def knowledge_metrics(platform) -> dict:
    hits = sum(1 for q, want in KB_QUERIES if (r := platform.kb.search(q, k=1)) and r[0][0].id == want)
    return {"kb_queries": len(KB_QUERIES), "kb_top1_accuracy": round(hits / len(KB_QUERIES), 4)}


def simulate(platform) -> dict:
    rng = random.Random(42)
    spec = yaml.safe_load((DATA / "training_templates.yaml").read_text(encoding="utf-8"))
    sev = yaml.safe_load((DATA / "severity_templates.yaml").read_text(encoding="utf-8"))
    descriptions = _split(sev["minor"])[1] + _split(sev["major"])[1]
    policies = [r[0] for r in platform.skills.db.execute("select policy_number from policies")]
    intents = ["file_claim", "change_address", "request_refund"]

    results = Counter()
    queues = Counter()
    per_process: dict[str, Counter] = {}
    questions_total = questions_unmerged = minutes_saved = manual_minutes = 0
    prefilled_total = 0
    for _ in range(N_JOURNEYS):
        intent = rng.choice(intents)
        process = platform.by_intent(intent)
        policy = rng.choice(policies)
        template = rng.choice(_split(spec["intents"][intent])[1])
        fills = {k: rng.choice(v) for k, v in spec["fills"].items()}
        fills["policy"] = policy
        first = template.format(**fills)
        answers = {
            "policy_number": policy,
            "incident_date": rng.choice(["yesterday", "02/12/2026", "today"]),
            "description": rng.choice(descriptions),
            "amount": f"Rs {rng.choice([3500, 9000, 18000, 42000, 65000, 140000])}",
            "new_address": f"House {rng.randint(1, 99)}, Sector {rng.randint(1, 60)}, Gurugram {rng.choice(['122001', '122018'])}",
            "pincode": rng.choice(["122001", "122018"]),
        }
        s = Session(platform, today=TODAY)
        s.handle(first)
        guard = 0
        while s.status == "open" and s.pending and guard < 6:
            guard += 1
            asked = [s.process.steps[sid].raw["entity"] for sid in s.pending]
            s.handle(", ".join(str(answers[e]) for e in asked if e != "pincode" or "new_address" not in asked))
        routed = s.process is not None and s.process.intent == intent
        results["routed_correctly"] += routed
        results[s.status] += 1
        if s.status == "handoff":
            queues[s.queue] += 1
        if s.process:
            per_process.setdefault(s.process.name, Counter())[s.status] += 1
        prefilled_total += len(s.prefilled)
        questions_total += s.questions_asked
        if s.process:
            executed = {e.step for e in s.trace}
            collect_asked = sum(1 for st in s.process.steps.values() if st.type == "collect"
                                and st.raw["entity"] in s.context and st.raw["entity"] not in s.prefilled)
            questions_unmerged += collect_asked
            manual_minutes += s.process.manual_minutes_total
            if s.status == "completed":
                minutes_saved += s.process.manual_minutes_total
            else:
                minutes_saved += sum(st.manual_minutes for st in s.process.steps.values()
                                     if st.mode != "human" and (st.id in executed or st.raw.get("entity") in s.context))
    n = N_JOURNEYS
    return {
        "journeys": n,
        "routed_to_correct_process": round(results["routed_correctly"] / n, 4),
        "resolved_without_human": round(results["completed"] / n, 4),
        "handed_to_human": round(results["handoff"] / n, 4),
        "still_open": round(results["open"] / n, 4),
        "handoffs_by_queue": dict(queues),
        "outcomes_by_process": {k: dict(v) for k, v in per_process.items()},
        "avg_questions_with_merging": round(questions_total / n, 2),
        "avg_questions_without_merging": round(questions_unmerged / n, 2),
        "avg_details_prefilled_from_first_message": round(prefilled_total / n, 2),
        "manual_minutes_total": round(manual_minutes, 1),
        "minutes_saved_total": round(minutes_saved, 1),
        "handling_time_saved_pct": round(100 * minutes_saved / manual_minutes, 1) if manual_minutes else 0,
    }


def main() -> None:
    platform = build_platform(today=TODAY)
    results = {
        "models": model_metrics(platform.nlu),
        "entities": entity_metrics(),
        "knowledge": knowledge_metrics(platform),
        "processes": {pid: p.report() for pid, p in platform.processes.items()},
        "simulation": simulate(platform),
    }
    (OUT / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    m, e, sim = results["models"], results["entities"], results["simulation"]
    kb = results["knowledge"]
    md = [
        "# Evaluation results", "",
        "All data is synthetic. Numbers show how the method behaves, not production results.", "",
        "| Metric | Value |", "|---|---|",
        f"| Intent accuracy on {m['intent_test_utterances']} held out utterances (unseen templates) | {m['intent_accuracy']:.1%} |",
        f"| Intent macro F1 | {m['intent_macro_f1']:.3f} |",
        f"| Claim severity accuracy on {m['severity_test_descriptions']} unseen descriptions | {m['severity_accuracy']:.1%} |",
        f"| Entity extraction exact match ({e['entity_checks']} checks) | {e['entity_exact_match']:.1%} |",
        f"| Knowledge article top 1 accuracy ({kb['kb_queries']} questions) | {kb['kb_top1_accuracy']:.0%} |",
        f"| Simulated journeys | {sim['journeys']} |",
        f"| Routed to the correct process | {sim['routed_to_correct_process']:.1%} |",
        f"| Resolved end to end without a human | {sim['resolved_without_human']:.1%} |",
        f"| Handed to a human with a summary | {sim['handed_to_human']:.1%} |",
        f"| Questions per journey, merged vs one at a time | {sim['avg_questions_with_merging']} vs {sim['avg_questions_without_merging']} |",
        f"| Details prefilled from the first message | {sim['avg_details_prefilled_from_first_message']} per journey |",
        f"| Estimated agent handling time saved vs manual baseline | {sim['handling_time_saved_pct']}% |",
        "", f"Handoffs by queue: {sim['handoffs_by_queue']}", "",
        f"Outcomes by process: {sim['outcomes_by_process']}", "",
        "Handling time saved counts the manual minutes of every step the automation ran, using the",
        "minutes in each process definition. A handoff still saves the steps done before it, because",
        "the advisor receives the verified policy and a summary instead of starting again.",
    ]
    (OUT / "results.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
