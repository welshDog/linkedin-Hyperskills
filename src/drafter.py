from __future__ import annotations

from typing import Callable, Dict, List

from src.brand_memory import BrandProfile
from src.gate import PLATFORM_LIMITS, redact
from src.models import Idea

# An LLM is any function prompt -> text. Variants are separated by a line containing only '---'.
LLM = Callable[[str], str]
SEPARATOR = "\n---\n"


class StubLLM:
    """Deterministic offline stand-in: echoes the idea as a short post. Used until a real model is wired."""

    def __call__(self, prompt: str) -> str:
        idea = prompt.split("IDEA:\n", 1)[1].split("\n\nLIMIT:", 1)[0].strip()
        limit = int(prompt.rsplit("LIMIT:", 1)[1].split()[0])
        first = " ".join(idea.split())
        return (first if len(first) <= limit else first[: limit - 1].rstrip() + "…")


class Drafter:
    def __init__(self, llm: LLM, profile: BrandProfile, variants: int = 2) -> None:
        self.llm = llm
        self.profile = profile
        self.variants = variants

    def build_prompt(self, idea: Idea, platform: str) -> str:
        p = self.profile
        limit = PLATFORM_LIMITS.get(platform, 500)
        return (
            f"You write social posts for {p.name}. Audience: {p.audience}.\n"
            f"Positioning: {p.positioning}\nTone: {p.tone}\n"
            f"Values: {', '.join(p.values)}\n"
            f"Never use: {', '.join(p.banned_phrases + p.weak_signals)}\n"
            f"Only state facts present in the IDEA. Do not invent numbers, results or quotes.\n"
            f"Write {self.variants} variants for {platform}, separated by a line containing only ---.\n\n"
            f"IDEA:\n{redact(idea.text)}\n\nLIMIT: {limit} characters each."
        )

    def draft(self, idea: Idea, platforms: List[str]) -> Dict[str, List[str]]:
        out: Dict[str, List[str]] = {}
        for platform in platforms:
            raw = self.llm(self.build_prompt(idea, platform))
            variants = [v.strip() for v in raw.split(SEPARATOR) if v.strip()]
            out[platform] = variants[: self.variants]
        return out


__all__ = ["Drafter", "LLM", "StubLLM"]
