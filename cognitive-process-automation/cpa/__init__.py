"""Cognitive Process Automation: turn process definitions into User Assist and Agent Assist solutions."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .knowledge import KnowledgeBase
from .llm import Provider, get_provider
from .nlu import NLU
from .process import CompiledProcess, compile_process, load_definition
from .skills import SkillCatalog

PROCESS_DIR = Path(__file__).resolve().parent.parent / "processes"


@dataclass
class Platform:
    """Everything a session needs, built once and shared."""

    processes: dict[str, CompiledProcess]
    nlu: NLU
    skills: SkillCatalog
    kb: KnowledgeBase
    provider: Provider

    def by_intent(self, intent: str) -> CompiledProcess | None:
        for p in self.processes.values():
            if p.intent == intent:
                return p
        return None


def build_platform(today: date | None = None, process_dir: Path = PROCESS_DIR) -> Platform:
    skills = SkillCatalog(today=today)
    nlu = NLU()
    processes = {}
    for path in sorted(process_dir.glob("*.yaml")):
        compiled = compile_process(load_definition(path), skills.names(), nlu.models())
        if not compiled.ok:
            raise ValueError(f"{path.name} failed to compile: {compiled.errors}")
        processes[compiled.id] = compiled
    return Platform(processes, nlu, skills, KnowledgeBase(), get_provider())
