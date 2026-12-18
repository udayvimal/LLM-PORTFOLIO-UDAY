"""Streamlit console for the Cognitive Process Automation project.

Run:  streamlit run app.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st
import yaml

from cpa import PROCESS_DIR, build_platform
from cpa.agent_assist import AgentAssist
from cpa.user_assist import Session

ROOT = Path(__file__).resolve().parent
PAGES = ["Process Designer", "User Assist", "Agent Assist", "Skills and Results"]
MODE_COLOUR = {"automated": "#2E7D32", "cognitive": "#6A1B9A", "human": "#C62828"}

st.set_page_config(page_title="Cognitive Process Automation", layout="wide")


@st.cache_resource
def platform():
    return build_platform(today=date.today())


P = platform()
params = st.query_params
default_page = PAGES.index(params.get("view")) if params.get("view") in PAGES else 0

with st.sidebar:
    st.title("Cognitive Process Automation")
    st.caption("Process definitions in, User Assist and Agent Assist out.")
    page = st.radio("View", PAGES, index=default_page)
    st.divider()
    st.markdown(f"**Model provider:** {P.provider.name}")
    st.markdown(f"**Processes loaded:** {len(P.processes)}")
    st.markdown(f"**Skills in catalog:** {len(P.skills.specs)}")
    st.caption("Set WATSONX_URL, WATSONX_APIKEY and WATSONX_PROJECT_ID to use watsonx.ai. "
               "Without them, summaries come from local rules.")


def flow_dot(proc) -> str:
    lines = ["digraph G {", "rankdir=TB; node [shape=box, style=\"rounded,filled\", fontname=Helvetica, fontsize=10];"]
    for sid in proc.order:
        s = proc.steps[sid]
        colour = MODE_COLOUR[s.mode]
        label = f"{sid}\\n({s.type})"
        lines.append(f'"{sid}" [label="{label}", fillcolor="{colour}22", color="{colour}"];')
        for i, nxt in enumerate(proc.edges.get(sid, [])):
            tag = ""
            if s.type == "decision":
                rules = s.raw.get("rules", [])
                tag = rules[i]["when"] if i < len(rules) else "otherwise"
            lines.append(f'"{sid}" -> "{nxt}" [label="{tag}", fontsize=8];')
    lines.append("}")
    return "\n".join(lines)


# ------------------------------------------------------------------ designer
if page == "Process Designer":
    st.header("Process Designer")
    st.write("Each business process is a YAML definition. The compiler validates it, merges questions, "
             "marks every step as automated, cognitive or human, and estimates the time saved.")
    names = {p.name: pid for pid, p in P.processes.items()}
    chosen = st.selectbox("Process", list(names), index=list(names).index("Motor claim intake"))
    proc = P.processes[names[chosen]]
    rep = proc.report()
    c = st.columns(5)
    c[0].metric("Automation coverage", f"{rep['automation_coverage']}%")
    c[1].metric("Steps", rep["steps"])
    c[2].metric("Questions", f"{rep['questions_before']} → {rep['turns_after_merge']} turns")
    c[3].metric("Manual minutes per case", rep["manual_minutes_per_case"])
    c[4].metric("Compile status", "Valid" if proc.ok else "Errors")
    st.caption(proc.description)
    left, right = st.columns([1.1, 1])
    with left:
        st.subheader("Compiled flow")
        dot = flow_dot(proc)
        if shutil.which("dot"):  # render on the server when Graphviz is installed
            png = subprocess.run(["dot", "-Tpng", "-Gdpi=110"], input=dot.encode(), capture_output=True).stdout
            st.image(png)
        else:
            st.graphviz_chart(dot)
    with right:
        st.subheader("Steps")
        rows = [{"step": sid, "type": proc.steps[sid].type, "mode": proc.steps[sid].mode,
                 "next": ", ".join(proc.edges.get(sid, [])) or "end",
                 "manual min": proc.steps[sid].manual_minutes} for sid in proc.order]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.markdown("**Merged question turns:** " + " | ".join(" + ".join(g) for g in proc.question_groups))
        if rep["warnings"]:
            st.warning("\n".join(rep["warnings"]))
        with st.expander("Process definition (YAML)"):
            st.code((PROCESS_DIR / f"{proc.id}.yaml").read_text(encoding="utf-8"), language="yaml")

# ------------------------------------------------------------------ user assist
elif page == "User Assist":
    st.header("User Assist: self service assistant")
    if "session" not in st.session_state or params.get("demo") == "1" and not st.session_state.get("demo_done"):
        st.session_state.session = Session(P)
        st.session_state.chat = []
        if params.get("demo") == "1":
            for msg in ["My car got hit yesterday, policy POL-104233, need to raise a claim",
                        "small scratch on the rear door, estimate Rs 8,000"]:
                st.session_state.chat.append(("user", msg))
                for r in st.session_state.session.handle(msg):
                    st.session_state.chat.append(("assistant", r))
            st.session_state.demo_done = True
    s: Session = st.session_state.session
    chat_col, trace_col = st.columns([1.3, 1])
    with chat_col:
        if st.button("Start a new conversation"):
            st.session_state.session = Session(P)
            st.session_state.chat = []
            st.rerun()
        for role, text in st.session_state.chat:
            with st.chat_message(role):
                st.write(text)
        prompt = st.chat_input("Try: I had an accident yesterday, policy POL-208871")
        if prompt:
            st.session_state.chat.append(("user", prompt))
            for r in s.handle(prompt):
                st.session_state.chat.append(("assistant", r))
            st.rerun()
    with trace_col:
        st.subheader("What the automation did")
        status_colour = {"open": "blue", "completed": "green", "handoff": "red"}[s.status]
        st.markdown(f"Status: :{status_colour}[**{s.status}**]  {s.outcome}")
        if s.trace:
            st.dataframe(pd.DataFrame([{"step": e.step, "mode": e.mode, "detail": e.detail} for e in s.trace]),
                         hide_index=True, width="stretch")
        shown = {k: v for k, v in s.context.items() if not k.endswith("_confidence")}
        if shown:
            st.json(shown, expanded=False)
        if s.summary:
            st.info("Summary for the advisor: " + s.summary)

# ------------------------------------------------------------------ agent assist
elif page == "Agent Assist":
    st.header("Agent Assist: live guidance for a human agent")
    sample = ("Customer: Hi, I want to cancel my policy and get a refund, this is the third time I am calling\n"
              "Agent: Sorry about that. Can you share your policy number and card number?\n"
              "Customer: It is POL-412290")
    text = st.text_area("Live transcript (one line per turn, starting with Customer: or Agent:)", sample, height=130)
    turns = [(line.split(":", 1)[0].strip(), line.split(":", 1)[1].strip()) for line in text.splitlines() if ":" in line]
    g = AgentAssist(P).analyse(turns)
    c = st.columns(3)
    c[0].metric("Detected intent", g.intent.replace("_", " "), f"{g.confidence:.0%} confidence")
    c[1].metric("Matching process", g.process or "none")
    c[2].metric("Details captured", len([k for k in g.captured if not k.endswith("_confidence")]))
    st.success("**Next best action:** " + g.next_best_action)
    for alert in g.alerts:
        st.error(alert)
    left, right = st.columns(2)
    with left:
        st.subheader("Compliance checklist")
        for item, ok in g.checklist:
            st.markdown(("✅ " if ok else "⬜ ") + item)
        st.subheader("Call summary")
        st.write(g.summary)
    with right:
        st.subheader("Knowledge articles")
        for a in g.articles:
            with st.expander(f"{a['title']} (match {a['score']:.2f})", expanded=True):
                st.write(a["text"])

# ------------------------------------------------------------------ skills and results
else:
    st.header("Skill catalog and evaluation")
    st.dataframe(pd.DataFrame([{"skill": s.name, "description": s.description, "inputs": ", ".join(s.inputs),
                                "outputs": ", ".join(s.outputs)} for s in P.skills.specs.values()]),
                 hide_index=True, width="stretch")
    res_path = ROOT / "eval" / "results.json"
    if res_path.exists():
        r = json.loads(res_path.read_text())
        st.subheader("Evaluation on synthetic data")
        c = st.columns(4)
        c[0].metric("Intent accuracy (unseen phrasing)", f"{r['models']['intent_accuracy']:.0%}")
        c[1].metric("Routed to correct process", f"{r['simulation']['routed_to_correct_process']:.0%}")
        merged, unmerged = r["simulation"]["avg_questions_with_merging"], r["simulation"]["avg_questions_without_merging"]
        c[2].metric("Questions per journey", f"{merged}", f"{merged - unmerged:+.2f} vs asking one at a time",
                    delta_color="inverse")
        c[3].metric("Est. handling time saved", f"{r['simulation']['handling_time_saved_pct']}%")
        st.bar_chart(pd.DataFrame(r["simulation"]["outcomes_by_process"]).T.fillna(0))
        st.caption("Outcomes of 300 simulated customer journeys by process. Handoffs come from business rules "
                   "(free look window, surveyor rule, lapsed policies), each with a summary for the advisor.")
    else:
        st.info("Run `python -m eval.run_eval` to generate results.")
