from datetime import date

import pytest

from cpa import build_platform, expr
from cpa.agent_assist import AgentAssist
from cpa.llm import LocalProvider
from cpa.nlu import extract_entities
from cpa.process import compile_process
from cpa.user_assist import Session

TODAY = date(2026, 12, 18)


@pytest.fixture(scope="module")
def platform():
    return build_platform(today=TODAY)


# ---------------------------------------------------------------- rules
def test_rule_evaluation():
    ctx = {"severity": "minor", "amount": 60000}
    assert expr.evaluate("severity == 'major' or amount > 50000", ctx) is True
    assert expr.names_in("refund_eligible and refund_amount <= 20000") == {"refund_eligible", "refund_amount"}


def test_rules_reject_code_execution():
    with pytest.raises(expr.RuleError):
        expr.evaluate("__import__('os').system('ls')", {})


# ---------------------------------------------------------------- compiler
def _defn(steps):
    return {"id": "t", "name": "t", "intent": "t", "steps": steps}


def test_compiler_catches_unknown_skill_and_missing_data():
    bad = _defn([
        {"id": "route", "type": "decision", "rules": [{"when": "amount > 10", "goto": "pay"}], "default": "pay"},
        {"id": "pay", "type": "skill", "skill": "does_not_exist", "inputs": []},
    ])
    compiled = compile_process(bad, known_skills={"lookup_policy"}, known_models=set())
    assert not compiled.ok
    assert any("unknown skill" in e for e in compiled.errors)


def test_compiler_flags_data_used_before_collected():
    bad = _defn([
        {"id": "route", "type": "decision", "rules": [{"when": "amount > 10", "goto": "done"}], "default": "done"},
        {"id": "done", "type": "respond", "message": "ok"},
    ])
    compiled = compile_process(bad, known_skills=set(), known_models=set())
    assert any("needs 'amount'" in e for e in compiled.errors)


def test_compiler_merges_questions_and_warns_unreachable():
    defn = _defn([
        {"id": "a", "type": "collect", "entity": "x", "prompt": "x?"},
        {"id": "b", "type": "collect", "entity": "y", "prompt": "y?"},
        {"id": "done", "type": "respond", "message": "ok"},
        {"id": "orphan", "type": "respond", "message": "never"},
    ])
    compiled = compile_process(defn, known_skills=set(), known_models=set())
    assert compiled.question_groups == [["a", "b"]]
    assert any("orphan" in w for w in compiled.warnings)


def test_shipped_processes_compile(platform):
    assert {p.intent for p in platform.processes.values()} == {"file_claim", "change_address", "request_refund"}
    for p in platform.processes.values():
        assert p.ok and p.report()["automation_coverage"] >= 80


# ---------------------------------------------------------------- NLU
def test_entities():
    got = extract_entities("pol 208871, it happened yesterday, cost ₹45,500", TODAY)
    assert got == {"policy_number": "POL-208871", "incident_date": "2026-12-17", "amount": 45500}


def test_intents(platform):
    assert platform.nlu.intent("my car was hit, need to claim").label == "file_claim"
    assert platform.nlu.intent("please change my address").label == "change_address"


# ---------------------------------------------------------------- User Assist
def test_minor_claim_is_registered_without_a_human(platform):
    s = Session(platform, today=TODAY)
    s.handle("My car got hit yesterday, policy POL-104233, need to raise a claim")
    reply = s.handle("small scratch on the rear door, estimate Rs 8,000")
    assert s.status == "completed" and "CLM-" in reply[0]
    assert {"policy_number", "incident_date"} <= set(s.prefilled)


def test_major_claim_goes_to_adjuster_with_summary(platform):
    s = Session(platform, today=TODAY)
    s.handle("I had an accident and want to claim")
    s.handle("POL-208871")
    s.handle("03/12/2026, vehicle caught fire, Rs 1,20,000")
    assert s.status == "handoff" and s.queue == "claims_adjuster"
    assert "POL-208871" in s.summary


def test_refund_outside_free_look_goes_to_advisor(platform):
    s = Session(platform, today=TODAY)
    s.handle("cancel my policy and refund the money")
    s.handle("POL-330912")
    assert s.queue == "policy_servicing"


def test_question_is_answered_from_knowledge_base(platform):
    s = Session(platform, today=TODAY)
    reply = s.handle("what documents do I need for a claim")
    assert "driving licence" in reply[0] and s.process is None


def test_repeated_confusion_hands_over(platform):
    s = Session(platform, today=TODAY)
    s.handle("blah blah")
    s.handle("asdf qwer")
    assert s.status == "handoff"


# ---------------------------------------------------------------- Agent Assist
def test_agent_assist_suggests_action_and_flags_compliance(platform):
    g = AgentAssist(platform, today=TODAY).analyse([
        ("Customer", "I want to cancel and get a refund, this is the third time I am calling"),
        ("Agent", "Sure, please share your card number and policy number"),
        ("Customer", "POL-412290"),
    ])
    assert g.intent == "request_refund"
    assert "issue_refund" in g.next_best_action
    assert any("Compliance" in a for a in g.alerts)
    assert any("frustrated" in a for a in g.alerts)


def test_local_provider_never_invents_values():
    text = LocalProvider().summarise({"intent": "file_claim", "policy_number": "POL-1"}, ["a", "b"])
    assert "POL-1" in text and "2 messages" in text
