"""Generic term-file knowledge source supporting JSON and TSV/TXT glossaries."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sidecar.protocol import expand_path
from sidecar.sources.base import BaseKnowledgeSource, TermEntry


class TermFileSource(BaseKnowledgeSource):
    """Loads terms from a JSON array/object or TSV/TXT glossary file (supports relative paths)."""

    def __init__(
        self,
        source_id: str,
        display_name: str,
        config: dict[str, Any],
        base_dir: Path | None = None,
    ) -> None:
        super().__init__(source_id, display_name, config, base_dir=base_dir)
        self.file_path: Path = expand_path(str(config["path"]), base_dir=base_dir)

    def fingerprint(self) -> str:
        if not self.file_path.exists():
            return "missing"
        stat = self.file_path.stat()
        return f"{stat.st_mtime_ns}:{stat.st_size}"

    def load_terms(self) -> list[TermEntry]:
        if not self.file_path.exists():
            raise FileNotFoundError(f"Term file not found: {self.file_path}")

        suffix = self.file_path.suffix.lower()
        if suffix == ".json":
            return self._load_json()
        return self._load_tsv()

    def _load_json(self) -> list[TermEntry]:
        raw = json.loads(self.file_path.read_text(encoding="utf-8"))
        records = raw.get("terms", []) if isinstance(raw, dict) else raw
        entries: list[TermEntry] = []
        for item in records:
            if isinstance(item, str):
                term = item.strip()
                if term:
                    entries.append(TermEntry(term=term))
            elif isinstance(item, dict) and item.get("term"):
                entries.append(TermEntry.from_dict(item))
        return entries

    def _load_tsv(self) -> list[TermEntry]:
        entries: list[TermEntry] = []
        for line in self.file_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            term = parts[0].strip()
            if not term:
                continue
            weight = float(parts[1]) if len(parts) > 1 and parts[1].strip() else 1.0
            aliases = (
                [a.strip() for a in parts[2].split(",") if a.strip()]
                if len(parts) > 2 and parts[2].strip()
                else []
            )
            comment = parts[3].strip() if len(parts) > 3 and parts[3].strip() else ""
            entries.append(TermEntry(term=term, aliases=aliases, weight=weight, comment=comment))
        return entries
