"""End to end run: inbox to portal, then score everything against ground truth.

Run:  python -m idp.run
Writes data/decisions.json, data/bot_results.json, eval/results.json, eval/results.md
and bot evidence screenshots in docs/screenshots.
"""
from __future__ import annotations

import json
import threading
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from werkzeug.serving import make_server

from .bot import ClaimEntryBot
from .documents import DATA, ROOT, build
from .extract import FIELDS, read_text
from .pipeline import Pipeline, save
from .portal import DB, create_app

PORT = 5055


def start_portal() -> object:
    if DB.exists():
        DB.unlink()
    server = make_server("127.0.0.1", PORT, create_app())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def evaluate(pipe: Pipeline, decisions, bot_results, truth) -> dict:
    gt = {t["packet"]: t for t in truth}
    # document classification on the held out layout and on the real inbox
    held = pipe.classifier.test
    held_acc = sum(pipe.classifier.predict(t)[0] == y for t, y in held) / len(held)
    inbox_total = inbox_ok = 0
    for d in decisions:
        for name, info in d.documents.items():
            inbox_total += 1
            inbox_ok += info["type"] == gt[d.packet]["documents"][name]
    # field extraction, skipping packets where a field was removed on purpose
    seen = Counter(); seen_ok = Counter(); unseen = Counter(); unseen_ok = Counter()
    for d in decisions:
        t = gt[d.packet]
        if t["expected"] == "missing_field":
            continue
        for f in FIELDS:
            bucket, ok_bucket = (unseen, unseen_ok) if t["layout"] == "C" else (seen, seen_ok)
            bucket[f] += 1
            ok_bucket[f] += d.fields.get(f) == t[f]
    # routing
    should_stp = [d for d in decisions if gt[d.packet]["expected"] == "straight_through"]
    should_exc = [d for d in decisions if gt[d.packet]["expected"] != "straight_through"]
    correct = sum(1 for d in decisions if (gt[d.packet]["expected"] == "straight_through" and not d.reasons)
                  or (gt[d.packet]["expected"] != "straight_through" and gt[d.packet]["expected"] in d.reasons))
    missed = [d.packet for d in should_exc if not d.reasons]
    false_exc = [d for d in should_stp if d.reasons]
    ok_bots = [b for b in bot_results if b.ok]
    return {
        "packets": len(decisions),
        "documents": inbox_total,
        "classification_accuracy_inbox": round(inbox_ok / inbox_total, 4),
        "classification_accuracy_unseen_layout": round(held_acc, 4),
        "field_accuracy_seen_layouts": round(sum(seen_ok.values()) / sum(seen.values()), 4),
        "field_accuracy_unseen_layout": round(sum(unseen_ok.values()) / sum(unseen.values()), 4),
        "field_accuracy_by_field": {f: round((seen_ok[f] + unseen_ok[f]) / (seen[f] + unseen[f]), 4) for f in FIELDS},
        "routing_accuracy": round(correct / len(decisions), 4),
        "exceptions_caught": f"{len(should_exc) - len(missed)}/{len(should_exc)}",
        "risky_claims_auto_entered": len(missed),
        "false_exceptions": len(false_exc),
        "false_exception_causes": dict(Counter(gt[d.packet]["noise"] for d in false_exc)),
        "straight_through_rate": round(sum(1 for d in decisions if not d.reasons) / len(decisions), 4),
        "exceptions_by_reason": dict(Counter(d.primary_reason for d in decisions if d.reasons)),
        "bot_claims_attempted": len(bot_results),
        "bot_success_rate": round(len(ok_bots) / len(bot_results), 4) if bot_results else 0,
        "bot_avg_seconds_per_claim": round(sum(b.seconds for b in ok_bots) / len(ok_bots), 2) if ok_bots else 0,
        "bot_retries": sum(1 for b in bot_results if b.attempts > 1),
    }


def main() -> None:
    truth = [json.loads(json.dumps(t.__dict__)) for t in build()]
    server = start_portal()
    pipe = Pipeline()
    decisions = pipe.run()
    save(decisions)
    stp = [(d.packet, d.fields) for d in decisions if not d.reasons]
    shots = ROOT / "docs" / "screenshots"
    shots.mkdir(parents=True, exist_ok=True)
    bot_results = ClaimEntryBot(f"http://127.0.0.1:{PORT}", evidence_dir=shots).submit_all(stp)
    (DATA / "bot_results.json").write_text(json.dumps([asdict(b) for b in bot_results], indent=2), encoding="utf-8")
    results = evaluate(pipe, decisions, bot_results, truth)
    out = ROOT / "eval"
    (out / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    r = results
    md = ["# Evaluation results", "", "Synthetic claim packets with known answers. Layout C was never used to build rules or train models.", "",
          "| Metric | Value |", "|---|---|",
          f"| Claim packets / documents | {r['packets']} / {r['documents']} |",
          f"| Document classification, inbox | {r['classification_accuracy_inbox']:.1%} |",
          f"| Document classification, unseen layout | {r['classification_accuracy_unseen_layout']:.1%} |",
          f"| Field extraction, seen layouts | {r['field_accuracy_seen_layouts']:.1%} |",
          f"| Field extraction, unseen layout | {r['field_accuracy_unseen_layout']:.1%} |",
          f"| Routing accuracy (straight through vs right exception) | {r['routing_accuracy']:.1%} |",
          f"| Rule breaking claims caught | {r['exceptions_caught']} |",
          f"| Risky claims keyed in automatically | {r['risky_claims_auto_entered']} |",
          f"| Good claims sent to a human unnecessarily | {r['false_exceptions']} (causes: {r['false_exception_causes']}) |",
          f"| Straight through rate | {r['straight_through_rate']:.1%} |",
          f"| Bot entry success | {r['bot_success_rate']:.1%} of {r['bot_claims_attempted']} claims, {r['bot_retries']} retries |",
          f"| Bot time per claim | {r['bot_avg_seconds_per_claim']} s |",
          "", f"Exceptions by reason: {r['exceptions_by_reason']}"]
    (out / "results.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    server.shutdown()


if __name__ == "__main__":
    main()
