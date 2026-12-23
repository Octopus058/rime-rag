"""Abstract interface for pluggable RAG / knowledge base term sources."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class TermEntry:
    """Normalized terminology entry consumed by the PinyinTermIndex."""

    term: str
    aliases: list[str] = field(default_factory=list)
    weight: float = 1.0
    comment: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "term": self.term,
            "aliases": list(self.aliases),
            "weight": float(self.weight),
            "comment": self.comment,
            "meta": dict(self.meta),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TermEntry":
        raw_aliases = data.get("aliases") or []
        if isinstance(raw_aliases, str):
            aliases = [a.strip() for a in raw_aliases.split(",") if a.strip()]
        else:
            aliases = [str(a).strip() for a in raw_aliases if str(a).strip()]
        return cls(
            term=str(data["term"]).strip(),
            aliases=aliases,
            weight=float(data.get("weight", 1.0)),
            comment=str(data.get("comment", "")),
            meta=dict(data.get("meta") or {}),
        )


class BaseKnowledgeSource(ABC):
    """Unified adapter contract so any external RAG/KB can plug into rime_rag."""

    def __init__(
        self,
        source_id: str,
        display_name: str,
        config: dict[str, Any],
        base_dir: Path | None = None,
    ) -> None:
        self.source_id = source_id
        self.display_name = display_name or source_id
        self.config = config
        self.base_dir = base_dir

    @abstractmethod
    def load_terms(self) -> list[TermEntry]:
        """Extract or load terminology entries from the underlying knowledge source."""

    def fingerprint(self) -> str:
        """Return a lightweight fingerprint for cache invalidation (override if needed)."""
        return ""

    def rerank(
        self,
        query: str,
        scored_items: list[tuple[TermEntry, float]],
        context: str = "",
    ) -> list[tuple[TermEntry, float]]:
        """Optional hook for future context-aware RAG reranking."""
        return scored_items
