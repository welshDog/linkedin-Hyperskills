from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import List, Optional

from src.brand_memory import BrandProfile
from src.claim_safety import ClaimSafetyChecker
from src.content_score import DraftScorer

from .secrets import find_secrets, redact

# Character limits. len() approximates graphemes, which is fine for a safety limit.
PLATFORM_LIMITS = {"bluesky": 300, "mastodon": 500, "linkedin": 3000, "discord": 2000}
DEFAULT_LIMIT = 500

LOW_SCORE = 55
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_THREAD_MARKER = re.compile(r"\b\d+\s*/\s*\d+\b")


@dataclass
class GateResult:
    passed: bool
    blocks: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    risk: str = "low"
    score: int = 0

    def to_json(self) -> str:
        return json.dumps(self.__dict__)

    @classmethod
    def from_json(cls, raw: str) -> "GateResult":
        return cls(**json.loads(raw))


def _numbers(text: str) -> set:
    return {n.replace(",", "") for n in _NUMBER.findall(_THREAD_MARKER.sub("", text))}


def run_gate(
    text: str,
    platform: str,
    idea_text: str = "",
    profile: Optional[BrandProfile] = None,
) -> GateResult:
    """Decide whether a draft may be shown for approval. Any block is final."""
    blocks: List[str] = []
    warnings: List[str] = []

    if not text.strip():
        blocks.append("empty_draft")

    for kind in find_secrets(text):
        blocks.append(f"secret_leak:{kind}")

    limit = PLATFORM_LIMITS.get(platform, DEFAULT_LIMIT)
    if len(text) > limit:
        blocks.append(f"too_long:{len(text)}>{limit}")

    claims = ClaimSafetyChecker().evaluate(text)
    if claims["risk"] == "high":
        blocks.append("claim_risk:high")
    elif claims["risk"] == "medium":
        warnings.append("claim_risk:medium:" + ",".join(claims["hits"]))

    # Every number in the post must trace back to the source idea.
    unsupported = sorted(_numbers(text) - _numbers(idea_text))
    if unsupported:
        blocks.append("unsupported_metric:" + ",".join(unsupported))

    if profile:
        lowered = text.lower()
        for phrase in profile.banned_phrases:
            if phrase.lower() in lowered:
                blocks.append(f"banned_phrase:{phrase}")

    score = DraftScorer().score(text)["score"]
    if score < LOW_SCORE:
        warnings.append(f"low_score:{score}")

    return GateResult(passed=not blocks, blocks=blocks, warnings=warnings, risk=claims["risk"], score=score)


__all__ = ["GateResult", "PLATFORM_LIMITS", "run_gate", "find_secrets", "redact"]
