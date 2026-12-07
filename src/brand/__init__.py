from __future__ import annotations

from src.brand_memory import BrandProfile


def default_profile() -> BrandProfile:
    """Starter HyperCode/BROski voice. Edit freely: the gate and drafter both read this."""
    return BrandProfile(
        name="HyperCode / BROski",
        audience="neurodivergent builders, devs and makers",
        positioning="Hyperfocus-friendly tools and agents built in the open",
        tone="warm, direct, playful, plain-spoken; short sentences; no corporate fluff",
        values=["build in public", "honesty over hype", "neurodivergent-first"],
        banned_phrases=[
            "game-changer",
            "revolutionary",
            "synergy",
            "in today's fast-paced world",
            "excited to announce",
            "thrilled to",
        ],
        proof_points=[],
        strong_hooks=["Shipped:", "Today I fixed", "Small win:"],
        weak_signals=["leverage", "delve", "unlock"],
    )


__all__ = ["default_profile"]
