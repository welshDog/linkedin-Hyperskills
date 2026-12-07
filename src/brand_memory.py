from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, List


@dataclass
class BrandProfile:
    """Persistent voice and positioning profile used by the drafter and gate."""

    name: str
    audience: str
    positioning: str
    tone: str
    values: List[str] = field(default_factory=list)
    banned_phrases: List[str] = field(default_factory=list)
    proof_points: List[str] = field(default_factory=list)
    strong_hooks: List[str] = field(default_factory=list)
    weak_signals: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return asdict(self)


__all__ = ["BrandProfile"]
