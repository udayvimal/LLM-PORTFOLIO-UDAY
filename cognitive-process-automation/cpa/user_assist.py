"""User Assist: a self service assistant that runs compiled processes.

The assistant detects what the customer wants, prefills anything already said,
asks merged questions, calls skills, applies decision rules and hands over to a
human queue with a summary when the process says so.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from . import Platform, expr
from .nlu import QUESTION, UNKNOWN, extract_entities
from .process import CompiledProcess

TEXT_ENTITIES = {"description", "new_address"}
MAX_RETRIES = 2


@dataclass
class TraceEvent:
    step: str
    type: str
    mode: str
    detail: str


@dataclass
class Session:
    platform: Platform
    today: date | None = None
    context: dict[str, Any] = field(default_factory=dict)
    process: CompiledProcess | None = None
    step: str | None = None
    pending: list[str] = field(default_factory=list)
    status: str = "open"  # open, completed, handoff
    outcome: str = ""
    queue: str = ""
    summary: str = ""
    transcript: list[str] = field(default_factory=list)
    trace: list[TraceEvent] = field(default_factory=list)
    questions_asked: int = 0
    retries: int = 0
    misunderstood: int = 0
    prefilled: list[str] = field(default_factory=list)

    # ------------------------------------------------------------------ public
    def handle(self, message: str) -> list[str]:
        if self.status != "open":
            return ["This conversation is closed. Start a new chat for anything else."]
        self.transcript.append(f"Customer: {message}")
        replies = self._route(message)
        for r in replies:
            self.transcript.append(f"Assistant: {r}")
        return replies

    # ----------------------------------------------------------------- routing
    def _route(self, message: str) -> list[str]:
        entities = extract_entities(message, self.today)
        if self.process is None:
            return self._start(message, entities)
        return self._answer_pending(message, entities)

    def _start(self, message: str, entities: dict[str, Any]) -> list[str]:
        nlu = self.platform.nlu
        pred = nlu.intent(message)
        if QUESTION.match(message) and pred.label != "policy_status":
            hits = self.platform.kb.search(message, k=1)
            if hits and hits[0][1] >= 0.2:
                pred = type(pred)("policy_status", pred.confidence)
        self.context["intent"] = pred.label
        self.context["intent_confidence"] = pred.confidence
        process = self.platform.by_intent(pred.label)
        if process:
            self.process = process
            self.step = process.start
            for key, value in entities.items():
                if key in self._collect_entities():
                    self.context[key] = value
                    self.prefilled.append(key)
            self._trace("intent", "classify", "cognitive", f"{pred.label} ({pred.confidence:.0%}), prefilled {self.prefilled or 'nothing'}")
            return self._advance()
        if pred.label == "policy_status":
            hits = self.platform.kb.search(message, k=1)
            self._trace("knowledge", "search", "cognitive", hits[0][0].title if hits else "no article")
            if hits:
                return [hits[0][0].body, "Is there anything else I can help with, such as a claim, refund or address change?"]
            return ["Let me connect you to an advisor for that question."] + self._handoff("general_support", "No article matched the question.")
        if pred.label == "speak_to_human":
            return self._handoff("general_support", "Customer asked for a human.",
                                 "Sure, I am connecting you to an advisor now.")
        self.misunderstood += 1
        if self.misunderstood >= MAX_RETRIES:
            return self._handoff("general_support", "Assistant could not understand the request twice.",
                                 "Let me connect you to an advisor who can help.")
        return ["I can help you file a motor claim, change your address, get a premium refund or answer policy questions. What would you like to do?"]

    def _answer_pending(self, message: str, entities: dict[str, Any]) -> list[str]:
        steps = self.process.steps
        for sid in self.pending:
            entity = steps[sid].raw["entity"]
            if entity in TEXT_ENTITIES:
                value = message.strip()
            elif entity in entities:
                value = entities[entity]
            elif entity == "amount" and re.fullmatch(r"\s*\d[\d,]*\s*", message):
                value = int(message.replace(",", "").strip())
            else:
                continue
            if self._valid(sid, value):
                self.context[entity] = value
        # Customers often answer more than was asked: keep any extra entities.
        for key, value in entities.items():
            if key in self._collect_entities() and key not in self.context:
                self.context[key] = value
        missing = [sid for sid in self.pending if steps[sid].raw["entity"] not in self.context]
        if missing:
            self.retries += 1
            if self.retries > MAX_RETRIES:
                return self._handoff("general_support", f"Could not capture {', '.join(missing)}.",
                                     "I am having trouble with that, so I am passing you to an advisor with everything so far.")
            self.pending = missing
            return ["Sorry, I did not catch that. " + " ".join(steps[s].raw["prompt"] for s in missing)]
        self.retries = 0
        self.pending = []
        return self._advance()

    # --------------------------------------------------------------- execution
    def _advance(self) -> list[str]:
        p, replies = self.process, []
        while self.step:
            s = p.steps[self.step]
            if s.type == "collect":
                if s.raw["entity"] in self.context:
                    self._trace(s.id, s.type, s.mode, f"already known: {self.context[s.raw['entity']]}")
                    self.step = p.next_step(s.id)
                    continue
                group = [g for g in p.group_of(s.id) if p.steps[g].raw["entity"] not in self.context]
                self.pending = group
                self.questions_asked += 1
                return replies + [" ".join(p.steps[g].raw["prompt"] for g in group)]
            if s.type == "skill":
                out = self.platform.skills.run(s.raw["skill"], self.context)
                self.context.update(out)
                self._trace(s.id, s.type, s.mode, f"{s.raw['skill']} returned {out}")
                self.step = p.next_step(s.id)
            elif s.type == "classify":
                pred = self.platform.nlu.classify(s.raw["model"], str(self.context[s.raw["input"]]))
                self.context[s.raw["output"]] = pred.label
                self.context[s.raw["output"] + "_confidence"] = pred.confidence
                self._trace(s.id, s.type, s.mode, f"{pred.label} ({pred.confidence:.0%})")
                self.step = p.next_step(s.id)
            elif s.type == "decision":
                target = s.raw.get("default")
                for rule in s.raw.get("rules", []):
                    if expr.evaluate(rule["when"], self.context):
                        target = rule["goto"]
                        break
                self._trace(s.id, s.type, s.mode, f"go to {target}")
                self.step = target
            elif s.type == "respond":
                text = self._fill(s.raw["message"])
                self.status, self.outcome = "completed", self._fill(s.raw.get("outcome", "completed"))
                self._trace(s.id, s.type, s.mode, self.outcome)
                self.step = None
                return replies + [text]
            elif s.type == "human":
                return replies + self._handoff(s.raw["queue"], s.raw.get("reason", ""), self._fill(s.raw.get("message", "")))
        return replies

    def _handoff(self, queue: str, reason: str, message: str = "") -> list[str]:
        self.status, self.queue = "handoff", queue
        self.outcome = f"handed to {queue}: {reason}"
        facts = {**self.context, "outcome": self.outcome}
        if message:
            self.transcript.append(f"Assistant: {message}")
        self.summary = self.platform.provider.summarise(facts, self.transcript)
        self._trace("handoff", "human", "human", f"{queue}: {reason}")
        self.step = None
        return [message] if message else []

    # ----------------------------------------------------------------- helpers
    def _collect_entities(self) -> set[str]:
        if not self.process:
            return set()
        return {s.raw["entity"] for s in self.process.steps.values() if s.type == "collect"} - TEXT_ENTITIES

    def _valid(self, sid: str, value: Any) -> bool:
        pattern = self.process.steps[sid].raw.get("validate")
        return not pattern or bool(re.fullmatch(pattern, str(value)))

    def _fill(self, template: str) -> str:
        return template.format_map(defaultdict(lambda: "", self.context))

    def _trace(self, step: str, stype: str, mode: str, detail: str) -> None:
        self.trace.append(TraceEvent(step, stype, mode, detail))
