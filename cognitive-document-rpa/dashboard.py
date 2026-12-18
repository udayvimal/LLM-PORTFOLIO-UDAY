"""Operations dashboard: what the bot did, and the human review queue.

Run after `python -m idp.run`:  streamlit run dashboard.py
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="Claims Document Automation", layout="wide")

decisions = json.loads((ROOT / "data" / "decisions.json").read_text())
bots = {b["packet"]: b for b in json.loads((ROOT / "data" / "bot_results.json").read_text())}
results = json.loads((ROOT / "eval" / "results.json").read_text())

st.title("Claims Document Automation: operations view")
st.caption("Inbox of claim packets → document classification → field extraction → business rules → RPA bot or human review")

c = st.columns(5)
c[0].metric("Claim packets", results["packets"])
c[1].metric("Straight through", f"{results['straight_through_rate']:.0%}")
c[2].metric("Bot entry success", f"{results['bot_success_rate']:.0%}", f"{results['bot_claims_attempted']} claims")
c[3].metric("Bot time per claim", f"{results['bot_avg_seconds_per_claim']} s")
c[4].metric("Risky claims auto entered", results["risky_claims_auto_entered"])

left, right = st.columns([1, 1.2])
with left:
    st.subheader("Exceptions by reason")
    st.bar_chart(pd.Series(results["exceptions_by_reason"]).sort_values(ascending=False))
    st.subheader("Accuracy on known answers")
    st.dataframe(pd.DataFrame([
        ("Document classification (inbox)", f"{results['classification_accuracy_inbox']:.1%}"),
        ("Field extraction, seen layouts", f"{results['field_accuracy_seen_layouts']:.1%}"),
        ("Field extraction, unseen layout", f"{results['field_accuracy_unseen_layout']:.1%}"),
        ("Routing accuracy", f"{results['routing_accuracy']:.1%}"),
        ("Rule breaking claims caught", results["exceptions_caught"]),
    ], columns=["Check", "Result"]), hide_index=True, width="stretch")
with right:
    st.subheader("Human review queue")
    queue = [d for d in decisions if d["reasons"]]
    st.dataframe(pd.DataFrame([{
        "packet": d["packet"], "reason": ", ".join(d["reasons"]),
        "policy": d["fields"].get("policy_number", "?"), "amount": d["fields"].get("claim_amount", "?"),
        "type": d["fields"].get("damage_type", "?"),
    } for d in queue]), hide_index=True, width="stretch", height=330)
    pick = st.selectbox("Open a case", [d["packet"] for d in queue])
    case = next(d for d in queue if d["packet"] == pick)
    st.write(f"**Why it stopped:** {', '.join(case['reasons'])}")
    st.json({"fields": case["fields"], "documents": case["documents"], "estimate": case["estimate"]}, expanded=False)

st.subheader("Bot run log")
st.dataframe(pd.DataFrame([{"packet": p, "reference": b["reference"], "seconds": b["seconds"], "attempts": b["attempts"],
                            "status": "entered" if b["ok"] else b["error"]} for p, b in bots.items()]).head(12),
             hide_index=True, width="stretch")
shots = ROOT / "docs" / "screenshots"
if (shots / "bot_filled_form.png").exists():
    a, b = st.columns(2)
    a.image(str(shots / "bot_filled_form.png"), caption="Bot filling the legacy claims screen")
    b.image(str(shots / "bot_confirmation.png"), caption="Reference number read back as evidence")
