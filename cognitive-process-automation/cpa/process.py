"""Process definitions and the compiler that turns them into cognitive solutions.

A process definition is a YAML file written in business terms: which details to
collect from the customer, which systems to call, which rules decide the route,
and when a human must take over. The compiler checks the definition, works out
how the flow runs, and applies optimisations before anything reaches a customer:

* merge back to back questions into one conversational turn
* mark which steps are automated, cognitive (model driven) or human
* estimate the handling minutes saved per case against the manual process
* reject definitions with unreachable steps, unknown skills or missing data
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import expr

STEP_TYPES = {"collect", "skill", "classify", "decision", "human", "respond"}
TERMINAL_TYPES = {"human", "respond"}


@dataclass
class Step:
    id: str
    type: str
    raw: dict[str, Any]
    manual_minutes: float = 0.0

    @property
    def produces(self) -> list[str]:
        if self.type == "collect":
            return [self.raw["entity"]]
        if self.type == "skill":
            return list(self.raw.get("outputs", []))
        if self.type == "classify":
            return [self.raw["output"]]
        return []

    @property
    def consumes(self) -> list[str]:
        if self.type == "skill":
            return list(self.raw.get("inputs", []))
        if self.type == "classify":
            return [self.raw["input"]]
        if self.type == "decision":
            names: set[str] = set()
            for rule in self.raw.get("rules", []):
                names |= expr.names_in(rule["when"])
            return sorted(names)
        return []

    @property
    def mode(self) -> str:
        """How the step runs once automated."""
        return {
            "collect": "automated",
            "skill": "automated",
            "decision": "automated",
            "respond": "automated",
            "classify": "cognitive",
            "human": "human",
        }[self.type]


@dataclass
class CompiledProcess:
    id: str
    name: str
    intent: str
    description: str
    steps: dict[str, Step]
    order: list[str]
    edges: dict[str, list[str]]
    question_groups: list[list[str]]
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    manual_minutes_total: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def start(self) -> str:
        return self.order[0]

    def next_step(self, step_id: str) -> str | None:
        nxt = self.edges.get(step_id, [])
        return nxt[0] if nxt else None

    def group_of(self, step_id: str) -> list[str]:
        for group in self.question_groups:
            if step_id in group:
                return group
        return [step_id]

    def report(self) -> dict[str, Any]:
        """Optimisation report shown in the Process Designer."""
        counts = {"automated": 0, "cognitive": 0, "human": 0}
        for s in self.steps.values():
            counts[s.mode] += 1
        automated_minutes = sum(s.manual_minutes for s in self.steps.values() if s.mode != "human")
        questions = [s for s in self.steps.values() if s.type == "collect"]
        return {
            "steps": len(self.steps),
            "automated_steps": counts["automated"],
            "cognitive_steps": counts["cognitive"],
            "human_steps": counts["human"],
            "automation_coverage": round(100 * (counts["automated"] + counts["cognitive"]) / len(self.steps), 1),
            "questions_before": len(questions),
            "turns_after_merge": len(self.question_groups),
            "manual_minutes_per_case": self.manual_minutes_total,
            "minutes_saved_when_automated": automated_minutes,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }


def load_definition(path: str | Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def compile_process(defn: dict[str, Any], known_skills: set[str], known_models: set[str]) -> CompiledProcess:
    errors: list[str] = []
    warnings: list[str] = []
    for key in ("id", "name", "intent", "steps"):
        if key not in defn:
            errors.append(f"missing top level field '{key}'")
    raw_steps = defn.get("steps", [])
    steps: dict[str, Step] = {}
    order: list[str] = []
    for raw in raw_steps:
        sid, stype = raw.get("id"), raw.get("type")
        if not sid or stype not in STEP_TYPES:
            errors.append(f"step {raw!r} needs an id and a type in {sorted(STEP_TYPES)}")
            continue
        if sid in steps:
            errors.append(f"duplicate step id '{sid}'")
            continue
        steps[sid] = Step(sid, stype, raw, float(raw.get("manual_minutes", 0)))
        order.append(sid)

    # Edges: decisions jump, terminal steps stop, everything else falls through.
    edges: dict[str, list[str]] = {}
    for i, sid in enumerate(order):
        step = steps[sid]
        if step.type == "decision":
            targets = [r["goto"] for r in step.raw.get("rules", [])] + [step.raw.get("default")]
            edges[sid] = [t for t in targets if t]
        elif step.type in TERMINAL_TYPES:
            edges[sid] = []
        elif "next" in step.raw:
            edges[sid] = [step.raw["next"]]
        else:
            edges[sid] = [order[i + 1]] if i + 1 < len(order) else []
        for target in edges[sid]:
            if target not in steps:
                errors.append(f"step '{sid}' points to unknown step '{target}'")

    for step in steps.values():
        if step.type == "skill" and step.raw.get("skill") not in known_skills:
            errors.append(f"step '{step.id}' uses unknown skill '{step.raw.get('skill')}'")
        if step.type == "classify" and step.raw.get("model") not in known_models:
            errors.append(f"step '{step.id}' uses unknown model '{step.raw.get('model')}'")
        if step.type == "decision":
            for rule in step.raw.get("rules", []):
                try:
                    expr.names_in(rule["when"])
                except SyntaxError:
                    errors.append(f"step '{step.id}' has an invalid rule: {rule['when']}")

    if order and not errors:
        _check_reachability(order, edges, warnings)
        _check_data_flow(order[0], steps, edges, errors)

    groups = _merge_questions(order, steps, edges)
    return CompiledProcess(
        id=defn.get("id", "?"),
        name=defn.get("name", "?"),
        intent=defn.get("intent", "?"),
        description=defn.get("description", ""),
        steps=steps,
        order=order,
        edges=edges,
        question_groups=groups,
        errors=errors,
        warnings=warnings,
        manual_minutes_total=float(defn.get("manual_handling_minutes", sum(s.manual_minutes for s in steps.values()))),
    )


def _check_reachability(order: list[str], edges: dict[str, list[str]], warnings: list[str]) -> None:
    seen, stack = set(), [order[0]]
    while stack:
        sid = stack.pop()
        if sid in seen:
            continue
        seen.add(sid)
        stack.extend(edges.get(sid, []))
    for sid in order:
        if sid not in seen:
            warnings.append(f"step '{sid}' can never be reached and will be skipped")


def _check_data_flow(start: str, steps: dict[str, Step], edges: dict[str, list[str]], errors: list[str]) -> None:
    """Walk every path and make sure each step's inputs exist by the time it runs."""
    reported: set[tuple[str, str]] = set()

    def walk(sid: str, available: frozenset[str], visited: frozenset[str]) -> None:
        if sid in visited:
            return
        step = steps[sid]
        for need in step.consumes:
            if need not in available and (sid, need) not in reported:
                reported.add((sid, need))
                errors.append(f"step '{sid}' needs '{need}' but no earlier step provides it on every path")
        now = available | set(step.produces)
        for nxt in edges.get(sid, []):
            walk(nxt, now, visited | {sid})

    walk(start, frozenset(), frozenset())


def _merge_questions(order: list[str], steps: dict[str, Step], edges: dict[str, list[str]]) -> list[list[str]]:
    """Group consecutive collect steps so the assistant asks for them in one turn."""
    groups: list[list[str]] = []
    current: list[str] = []
    for sid in order:
        step = steps[sid]
        if step.type == "collect" and step.raw.get("ask_alone"):
            if current:
                groups.append(current)
                current = []
            groups.append([sid])
            continue
        follows_previous = bool(current) and edges.get(current[-1]) == [sid]
        if step.type == "collect" and (not current or follows_previous):
            current.append(sid)
            continue
        if current:
            groups.append(current)
            current = []
        if step.type == "collect":
            current = [sid]
    if current:
        groups.append(current)
    return groups
