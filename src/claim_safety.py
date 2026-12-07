from __future__ import annotations

from typing import Dict, List

HIGH_RISK_PHRASES = ("guaranteed results", "100% increase", "always wins")


class ClaimSafetyChecker:
    """Early-warning heuristics for risky claims. Not a legal verifier."""

    def __init__(self) -> None:
        self.risky_keywords: List[str] = [
            "guaranteed",
            "#1",
            "best in class",
            "instant",
            "viral",
            "unbeatable",
            "100%",
        ]

    def evaluate(self, text: str) -> Dict:
        lowered = text.lower()
        hits = [k for k in self.risky_keywords if k in lowered]

        risk = "low"
        if hits:
            risk = "medium"
        if any(p in lowered for p in HIGH_RISK_PHRASES):
            risk = "high"

        return {
            "risk": risk,
            "hits": hits,
            "message": "Claim language should be checked against proof and audience context.",
        }


__all__ = ["ClaimSafetyChecker"]
