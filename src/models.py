from __future__ import annotations

import hashlib
from dataclasses import dataclass


@dataclass
class Idea:
    """A grounded thing worth posting about: a build event or a note."""

    text: str
    source: str = "note"  # note | git | release | milestone
    ref: str = ""  # commit sha, PR url, file name...
    id: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            digest = hashlib.sha1(f"{self.source}|{self.ref}|{self.text}".encode()).hexdigest()
            self.id = digest[:12]


__all__ = ["Idea"]
