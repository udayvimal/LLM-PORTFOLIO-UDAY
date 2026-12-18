"""Agent Assist: real time guidance for a human agent during a live call.

Given the conversation so far, it works out what the customer wants, what has
already been captured, the next best action in the matching process, the
knowledge articles to read, compliance checks and an end of call summary.
Only read only skills (lookups and eligibility checks) run automatically;
anything that changes a record is suggested to the agent, never executed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from . import Platform, expr
from .nlu import UNKNOWN, extract_entities

READ_ONLY_SKILLS = {"lookup_policy", "check_refund_eligibility"}
FRUSTRATION = re.compile(r"\b(angry|frustrat\w*|ridiculous|worst|again and again|third time|useless|complain\w*|unacceptable)\b", re.I)
SENSITIVE_ASK = re.compile(r"\b(card number|cvv|otp|pin|bank account number|net ?banking password)\b", re.I)
NEXT_STEPS_TOLD = re.compile(r"\b(claim id|reference|working days|within \d+|will call|track)\b", re.I)


@dataclass
class Guidance:
    intent: str
    confidence: float
    process: str | None
    captured: dict[str, Any]
    next_best_action: str
    articles: list[dict[str, Any]]
    checklist: list[tuple[str, bool]]
    alerts: list[str] = field(default_factory=list)
    summary: str = ""


class AgentAssist:
    def __init__(self, platform: Platform, today: date | None = None):
        self.platform = platform
        self.today = today

    def analyse(self, turns: list[tuple[str, str]]) -> Guidance:
        customer = [t for s, t in turns if s.lower().startswith("c")]
        agent = [t for s, t in turns if s.lower().startswith("a")]
        nlu = self.platform.nlu

        # Judge intent on everything the customer has said, since short replies
        # such as "It is POL-412290" carry no intent of their own.
        pred = nlu.intent(" ".join(customer)) if customer else None
        intent, conf = (pred.label, pred.confidence) if pred else (UNKNOWN, 0.0)
        context: dict[str, Any] = {}
        for text in customer:
            for k, v in extract_entities(text, self.today).items():
                context.setdefault(k, v)

        process = self.platform.by_intent(intent)
        nba = "Ask how you can help: claim, refund, address change or a policy question."
        if process:
            if "description" in {s.raw.get("entity") for s in process.steps.values()} and len(customer) > 1:
                context.setdefault("description", " ".join(customer[1:]))
            nba = self._next_action(process, context)
        elif intent == "speak_to_human":
            nba = "Customer wants a person. Introduce yourself and confirm the policy number."

        query = " ".join(customer[-2:]) + " " + intent.replace("_", " ")
        articles = [{"title": a.title, "score": s, "text": a.body} for a, s in self.platform.kb.search(query, k=2)]

        all_agent = " ".join(agent)
        checklist = [
            ("Policy verified", bool(context.get("policy_found"))),
            ("Key details captured", process is not None and self._missing(process, context) == []),
            ("No card, OTP or bank details requested", not SENSITIVE_ASK.search(all_agent)),
            ("Customer told the next steps", bool(NEXT_STEPS_TOLD.search(all_agent))),
        ]
        alerts = []
        if any(FRUSTRATION.search(t) for t in customer):
            alerts.append("Customer sounds frustrated: acknowledge it and offer a callback or escalation.")
        if SENSITIVE_ASK.search(all_agent):
            alerts.append("Compliance: never ask for card numbers, CVV, OTP or bank passwords on a call.")
        if context.get("policy_found") and not context.get("policy_active"):
            alerts.append("Policy is not active: a claim cannot be registered.")

        facts = {**context, "intent": intent}
        summary = self.platform.provider.summarise(facts, [f"{s}: {t}" for s, t in turns])
        return Guidance(intent, conf, process.name if process else None, context, nba, articles, checklist, alerts, summary)

    # ------------------------------------------------------------------------
    def _missing(self, process, context) -> list[str]:
        return [s.raw["entity"] for s in process.steps.values()
                if s.type == "collect" and s.raw["entity"] not in context]

    def _next_action(self, process, context: dict[str, Any]) -> str:
        sid = process.start
        visited = 0
        while sid and visited < 50:
            visited += 1
            s = process.steps[sid]
            if s.type == "collect":
                if s.raw["entity"] not in context:
                    missing = [process.steps[g].raw["entity"].replace("_", " ")
                               for g in process.group_of(sid) if process.steps[g].raw["entity"] not in context]
                    return "Ask for: " + ", ".join(missing) + "."
            elif s.type == "skill":
                name = s.raw["skill"]
                if name not in READ_ONLY_SKILLS:
                    return f"All details captured. Run '{name}' ({self.platform.skills.specs[name].description.lower()})."
                context.update(self.platform.skills.run(name, context))
            elif s.type == "classify":
                pred = self.platform.nlu.classify(s.raw["model"], str(context.get(s.raw["input"], "")))
                context[s.raw["output"]] = pred.label
            elif s.type == "decision":
                target = s.raw.get("default")
                for rule in s.raw.get("rules", []):
                    try:
                        if expr.evaluate(rule["when"], context):
                            target = rule["goto"]
                            break
                    except expr.RuleError:
                        return "Capture the remaining details before deciding the route."
                sid = target
                continue
            elif s.type == "human":
                return f"Transfer to {s.raw['queue'].replace('_', ' ')}: {s.raw.get('reason', '')}"
            elif s.type == "respond":
                return "Close the request and tell the customer: " + s.raw["message"].split(".")[0] + "."
            sid = process.next_step(sid)
        return "Confirm the request with the customer."
