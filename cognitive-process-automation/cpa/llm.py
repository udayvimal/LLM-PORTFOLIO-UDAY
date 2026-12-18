"""Language model providers with a rule based fallback.

``WatsonxProvider`` calls a foundation model on IBM watsonx.ai through the
official ``ibm-watsonx-ai`` SDK when credentials are set in the environment.
``LocalProvider`` builds the same outputs from templates, so the project runs
offline and every AI call has a safe fallback if the remote model fails.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Protocol

log = logging.getLogger(__name__)


class Provider(Protocol):
    name: str

    def summarise(self, facts: dict[str, Any], transcript: list[str]) -> str: ...


class LocalProvider:
    """Deterministic, template based summaries. Never fails, never invents facts."""

    name = "local rules"

    def summarise(self, facts: dict[str, Any], transcript: list[str]) -> str:
        intent = str(facts.get("intent", "unknown")).replace("_", " ")
        parts = [f"Customer contacted us about: {intent}."]
        if facts.get("customer_name"):
            parts.append(f"Policyholder {facts['customer_name']} ({facts.get('policy_number', 'policy not given')}).")
        elif facts.get("policy_number"):
            parts.append(f"Policy {facts['policy_number']}.")
        detail_keys = ["incident_date", "severity", "amount", "pincode", "refund_amount"]
        details = [f"{k.replace('_', ' ')}: {facts[k]}" for k in detail_keys if facts.get(k) not in (None, "")]
        if details:
            parts.append("Details captured: " + ", ".join(details) + ".")
        outcome = facts.get("outcome")
        if outcome:
            parts.append(f"Outcome: {str(outcome).rstrip('.')}.")
        parts.append(f"Conversation length: {len(transcript)} messages.")
        return " ".join(parts)


class WatsonxProvider:
    """Summaries from a watsonx.ai foundation model, with LocalProvider as fallback."""

    name = "watsonx.ai"

    def __init__(self, model_id: str | None = None):
        from ibm_watsonx_ai import Credentials
        from ibm_watsonx_ai.foundation_models import ModelInference

        self.model = ModelInference(
            model_id=model_id or os.getenv("WATSONX_MODEL_ID", "ibm/granite-3-8b-instruct"),
            credentials=Credentials(url=os.environ["WATSONX_URL"], api_key=os.environ["WATSONX_APIKEY"]),
            project_id=os.environ["WATSONX_PROJECT_ID"],
            params={"max_new_tokens": 200, "temperature": 0},
        )
        self.fallback = LocalProvider()

    def summarise(self, facts: dict[str, Any], transcript: list[str]) -> str:
        prompt = (
            "You write call summaries for an insurance contact centre. Use only the facts given. "
            "Write 3 short sentences: why the customer called, what was done, what happens next.\n\n"
            f"Facts: {facts}\n\nTranscript:\n" + "\n".join(transcript) + "\n\nSummary:"
        )
        try:
            text = self.model.generate_text(prompt=prompt)
            return str(text).strip() or self.fallback.summarise(facts, transcript)
        except Exception as exc:  # network, quota or auth errors fall back to rules
            log.warning("watsonx.ai call failed, using rule based summary: %s", exc)
            return self.fallback.summarise(facts, transcript)


def get_provider() -> Provider:
    needed = ("WATSONX_URL", "WATSONX_APIKEY", "WATSONX_PROJECT_ID")
    if all(os.getenv(k) for k in needed):
        try:
            return WatsonxProvider()
        except Exception as exc:
            log.warning("could not start watsonx.ai provider, using local rules: %s", exc)
    return LocalProvider()
