from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class PublishAsset:
    """A media attachment (image/video) referenced by path or URL."""

    kind: str = "image"
    path: Optional[str] = None
    url: Optional[str] = None
    alt_text: str = ""


@dataclass
class PublishRequest:
    """One piece of approved content, routed to one or more platforms."""

    content: str
    title: str = ""
    tags: List[str] = field(default_factory=list)
    platform_ids: Optional[List[str]] = None
    scheduled_for: Optional[str] = None
    assets: List[PublishAsset] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PlatformResult:
    platform_id: str
    status: str  # draft_ready | published | failed | unsupported
    message: str = ""
    payload: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PlatformAdapter:
    """Base class for a publishing channel. Subclasses override `publish`."""

    platform_id: str = ""
    display_name: str = ""

    def build_payload(self, request: PublishRequest) -> Dict[str, Any]:
        return {
            "platform_id": self.platform_id,
            "title": request.title,
            "content": request.content,
            "tags": list(request.tags),
            "scheduled_for": request.scheduled_for,
            "assets": [a.__dict__.copy() for a in request.assets],
        }

    def publish(self, request: PublishRequest) -> PlatformResult:
        raise NotImplementedError(f"{type(self).__name__}.publish is not implemented")


class PlatformRegistry:
    def __init__(self) -> None:
        self._adapters: Dict[str, PlatformAdapter] = {}

    def register(self, adapter: PlatformAdapter) -> None:
        if not adapter.platform_id:
            raise ValueError("adapter.platform_id must be set")
        self._adapters[adapter.platform_id] = adapter

    def get(self, platform_id: str) -> Optional[PlatformAdapter]:
        return self._adapters.get(platform_id)

    def list_platforms(self) -> List[str]:
        return list(self._adapters)


__all__ = [
    "PlatformAdapter",
    "PlatformRegistry",
    "PlatformResult",
    "PublishAsset",
    "PublishRequest",
]
