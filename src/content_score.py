from __future__ import annotations

from typing import Dict

CLICHE_WORDS = ("leverage", "delve", "unlock", "foster", "fundamentally")
HOOK_PHRASES = ("why", "because", "here’s the truth", "here's the truth", "what changed")


class DraftScorer:
    """Rough strategic quality score (0-100) for a draft."""

    def score(self, text: str) -> Dict:
        cleaned = text.strip()
        lowered = cleaned.lower()
        sentences = [s for s in cleaned.split(".") if s.strip()]
        words = cleaned.split()

        score = 70
        if len(words) < 60:
            score -= 10
        if len(words) > 500:
            score -= 5
        if len(sentences) > 8:
            score += 5
        if any(t in lowered for t in CLICHE_WORDS):
            score -= 10
        if any(t in lowered for t in HOOK_PHRASES):
            score += 5

        score = max(0, min(score, 100))
        return {"score": score, "summary": "A rough strategic quality score for the draft."}


__all__ = ["DraftScorer"]
