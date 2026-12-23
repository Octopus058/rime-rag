"""IPC protocol schemas and atomic JSON file I/O for rime_rag."""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


def expand_path(raw: str, base_dir: Path | None = None) -> Path:
    """Expand environment variables, user home, and resolve relative paths against base_dir."""
    p = Path(os.path.expandvars(os.path.expanduser(raw)))
    if not p.is_absolute() and base_dir is not None:
        return (base_dir / p).resolve()
    return p


@dataclass
class QueryRequest:
    req_id: int
    query: str
    limit: int = 8
    ts_ms: int = 0
    context: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "QueryRequest":
        return cls(
            req_id=int(data.get("req_id", 0)),
            query=str(data.get("query", "")).strip(),
            limit=max(1, min(int(data.get("limit", 8)), 50)),
            ts_ms=int(data.get("ts_ms", 0)),
            context=str(data.get("context", "")),
        )


@dataclass
class CandidateItem:
    text: str
    comment: str = ""
    score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "comment": self.comment,
            "score": round(float(self.score), 4),
        }


@dataclass
class QueryResponse:
    req_id: int
    kb: str
    query: str = ""
    status: str = "ok"
    elapsed_ms: float = 0.0
    items: list[CandidateItem] = field(default_factory=list)
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "req_id": self.req_id,
            "kb": self.kb,
            "query": self.query,
            "status": self.status,
            "elapsed_ms": round(float(self.elapsed_ms), 2),
            "items": [item.to_dict() for item in self.items],
        }
        if self.error:
            payload["error"] = self.error
        return payload


def read_json_safe(path: Path, retries: int = 5, delay_s: float = 0.003) -> dict[str, Any] | None:
    """Read a JSON file with brief retries to tolerate transient Windows locks."""
    for attempt in range(retries):
        try:
            raw = path.read_text(encoding="utf-8")
            if not raw.strip():
                raise ValueError("empty json file")
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else None
        except FileNotFoundError:
            return None
        except (PermissionError, OSError, json.JSONDecodeError, ValueError):
            if attempt + 1 < retries:
                time.sleep(delay_s * (attempt + 1))
    return None


def write_json_atomic(path: Path, data: dict[str, Any], retries: int = 5, delay_s: float = 0.003) -> None:
    """Atomically write JSON to disk via temp file + os.replace with lock retry."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    serialized = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    tmp_path.write_text(serialized, encoding="utf-8")

    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            os.replace(tmp_path, path)
            return
        except (PermissionError, OSError) as err:
            last_err = err
            time.sleep(delay_s * (attempt + 1))

    try:
        tmp_path.unlink(missing_ok=True)
    except OSError:
        pass
    if last_err is not None:
        raise last_err
