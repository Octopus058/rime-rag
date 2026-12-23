"""rime_rag Python Sidecar daemon: manages KB sources, Pinyin index, hot-reload, fallback, and file IPC."""
from __future__ import annotations

import argparse
import json
import logging
import sys
import threading
import time
from pathlib import Path
from typing import Any, Type

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from sidecar.index import PinyinTermIndex
from sidecar.notifier import trigger_f24_wakeup
from sidecar.protocol import (
    CandidateItem,
    QueryRequest,
    QueryResponse,
    expand_path,
    read_json_safe,
    write_json_atomic,
)
from sidecar.single_instance import SingleInstanceLock
from sidecar.sources.base import BaseKnowledgeSource, TermEntry
from sidecar.sources.term_file import TermFileSource

logger = logging.getLogger("rime_rag.sidecar")

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Register pluggable knowledge-base / RAG adapters here.
SOURCE_REGISTRY: dict[str, Type[BaseKnowledgeSource]] = {
    "term_file": TermFileSource,
}


def setup_logging(log_file: Path | None, verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    handlers: list[logging.Handler] = []
    if sys.stdout is not None:
        handlers.append(logging.StreamHandler(sys.stdout))
    if log_file is not None:
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
        except OSError:
            pass
    if not handlers:
        handlers.append(logging.NullHandler())
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def load_config(config_path: Path) -> dict[str, Any]:
    return json.loads(config_path.read_text(encoding="utf-8"))


class RimeRagSidecar:
    """Core runtime tying together active KB source, fallback_kb, Pinyin index, hot-reload, and IPC."""

    def __init__(
        self,
        config: dict[str, Any],
        kb_override: str | None = None,
        config_path: Path | None = None,
    ) -> None:
        self.config_path: Path | None = config_path.resolve() if config_path else None
        self.base_dir: Path = self.config_path.parent if self.config_path else PROJECT_ROOT
        self.kb_override: str | None = kb_override
        self._lock = threading.Lock()
        self._last_req_id: int = -1
        self._last_req_mtime_ns: int = 0
        self._last_config_sig: tuple[int, int] | None = self._stat_config()
        self.source: BaseKnowledgeSource | None = None
        self.loaded_kb_id: str = ""
        self._apply_config(config)

    def _stat_config(self) -> tuple[int, int] | None:
        if not self.config_path or not self.config_path.exists():
            return None
        try:
            st = self.config_path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def _apply_config(self, config: dict[str, Any]) -> None:
        self.config = config
        self.active_kb_id: str = self.kb_override or str(config.get("active_kb", "demo"))
        self.fallback_kb_id: str = str(config.get("fallback_kb", "demo")).strip()

        self.ipc_dir: Path = expand_path(
            str(config.get("ipc_dir", "%LOCALAPPDATA%\\rime_rag\\ipc")),
            base_dir=self.base_dir,
        )
        self.cache_dir: Path = expand_path(
            str(config.get("cache_dir", "%LOCALAPPDATA%\\rime_rag\\cache")),
            base_dir=self.base_dir,
        )
        self.req_path: Path = self.ipc_dir / "req.json"
        self.res_path: Path = self.ipc_dir / "res.json"

        refresh_cfg = config.get("refresh") or {}
        self.enable_f24: bool = bool(refresh_cfg.get("enable_f24_wakeup", True))
        self.debounce_ms: int = int(refresh_cfg.get("debounce_ms", 12))

        search_cfg = config.get("search") or {}
        self.default_limit: int = int(search_cfg.get("default_limit", 8))
        max_variants = int(search_cfg.get("max_polyphone_variants", 8))
        self.candidate_tag: str = str(config.get("candidate_tag", "RAG"))

        self.index = PinyinTermIndex(max_polyphone_variants=max_variants)

    def _build_source(self, kb_id: str) -> BaseKnowledgeSource:
        kbs = self.config.get("knowledge_bases") or {}
        if kb_id not in kbs:
            raise KeyError(
                f"Knowledge base '{kb_id}' not found in config (available: {list(kbs)})"
            )
        kb_cfg = dict(kbs[kb_id])
        src_type = str(kb_cfg.get("type", ""))
        cls = SOURCE_REGISTRY.get(src_type)
        if cls is None:
            raise ValueError(
                f"Unknown knowledge base type '{src_type}' for '{kb_id}' "
                f"(registered: {list(SOURCE_REGISTRY)})"
            )
        display_name = str(kb_cfg.get("display_name", kb_id))
        return cls(
            source_id=kb_id,
            display_name=display_name,
            config=kb_cfg,
            base_dir=self.base_dir,
        )

    def _load_entries_for_kb(self, kb_id: str, force_rebuild: bool) -> tuple[BaseKnowledgeSource, list[TermEntry]]:
        source = self._build_source(kb_id)
        kb_cfg = (self.config.get("knowledge_bases") or {}).get(kb_id, {})
        auto_cache = bool(kb_cfg.get("auto_cache", False))
        cache_path = self.cache_dir / f"{kb_id}.terms.json"
        fp = source.fingerprint()

        if auto_cache and not force_rebuild and cache_path.exists():
            cached = read_json_safe(cache_path)
            if cached and cached.get("fingerprint") == fp and isinstance(cached.get("terms"), list):
                entries = [TermEntry.from_dict(item) for item in cached["terms"]]
                logger.info("Loaded %d cached terms for '%s' (%s)", len(entries), kb_id, cache_path)
                return source, entries

        entries = source.load_terms()
        if auto_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            write_json_atomic(
                cache_path,
                {
                    "kb": kb_id,
                    "fingerprint": fp,
                    "terms": [e.to_dict() for e in entries],
                },
            )
            logger.info("Wrote term cache to %s", cache_path)
        return source, entries

    def load_index(self, force_rebuild: bool = False) -> int:
        """Load active_kb; automatically fall back to fallback_kb when active_kb is unavailable."""
        t0 = time.perf_counter()
        target_kb = self.active_kb_id

        try:
            source, entries = self._load_entries_for_kb(target_kb, force_rebuild=force_rebuild)
            loaded_kb = target_kb
        except Exception as err:
            if self.fallback_kb_id and self.fallback_kb_id != target_kb:
                logger.warning(
                    "Failed to load active_kb '%s' (%s); falling back to '%s'.",
                    target_kb,
                    err,
                    self.fallback_kb_id,
                )
                source, entries = self._load_entries_for_kb(
                    self.fallback_kb_id, force_rebuild=force_rebuild
                )
                loaded_kb = self.fallback_kb_id
            else:
                raise

        self.source = source
        self.loaded_kb_id = loaded_kb
        self.index.build(entries)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        logger.info(
            "Index ready for '%s' (%s): %d unique terms in %.1f ms",
            self.loaded_kb_id,
            self.source.display_name,
            len(self.index),
            elapsed_ms,
        )
        return len(self.index)

    def _write_ready_heartbeat(self) -> None:
        self.ipc_dir.mkdir(parents=True, exist_ok=True)
        kb_name = self.source.display_name if self.source else self.loaded_kb_id
        write_json_atomic(
            self.res_path,
            QueryResponse(req_id=0, kb=kb_name, status="ready", items=[]).to_dict(),
        )

    def maybe_reload_config(self) -> bool:
        """Hot-reload config.json when modified on disk; returns True if reloaded."""
        if not self.config_path:
            return False
        sig = self._stat_config()
        if sig is None or sig == self._last_config_sig:
            return False

        new_cfg = read_json_safe(self.config_path)
        if not new_cfg:
            logger.warning("Skipped config reload: %s is temporarily invalid JSON", self.config_path)
            return False

        with self._lock:
            self._last_config_sig = sig
            old_kb = self.loaded_kb_id
            old_cfg = self.config
            try:
                self._apply_config(new_cfg)
                self.load_index(force_rebuild=False)
                self._write_ready_heartbeat()
                logger.info("Hot-reloaded config (%s -> %s)", old_kb, self.loaded_kb_id)
                return True
            except Exception:
                logger.exception("Failed to hot-reload config; keeping previous state")
                self._apply_config(old_cfg)
                self.load_index(force_rebuild=False)
                return False

    def query(self, req: QueryRequest) -> QueryResponse:
        t0 = time.perf_counter()
        limit = req.limit or self.default_limit
        raw_hits = self.index.search(req.query, limit=limit * 2)
        reranked = (
            self.source.rerank(req.query, raw_hits, context=req.context)[:limit]
            if self.source
            else raw_hits[:limit]
        )
        items = [
            CandidateItem(
                text=entry.term,
                comment=self.candidate_tag if self.candidate_tag else entry.comment,
                score=score,
            )
            for entry, score in reranked
        ]
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        kb_name = self.source.display_name if self.source else self.loaded_kb_id
        return QueryResponse(
            req_id=req.req_id,
            kb=kb_name,
            query=req.query,
            status="ok",
            elapsed_ms=elapsed_ms,
            items=items,
        )

    def process_req_file(self, notify: bool = True) -> bool:
        """Read ipc/req.json if new, execute search, write ipc/res.json, and wake Rime."""
        with self._lock:
            if not self.req_path.exists():
                return False
            try:
                mtime_ns = self.req_path.stat().st_mtime_ns
            except OSError:
                return False

            data = read_json_safe(self.req_path)
            if not data:
                return False

            req = QueryRequest.from_dict(data)
            if req.req_id == self._last_req_id and mtime_ns == self._last_req_mtime_ns:
                return False

            self._last_req_id = req.req_id
            self._last_req_mtime_ns = mtime_ns

            try:
                resp = self.query(req)
            except Exception as exc:
                logger.exception("Error handling query req_id=%s query=%r", req.req_id, req.query)
                kb_name = self.source.display_name if self.source else self.loaded_kb_id
                resp = QueryResponse(
                    req_id=req.req_id,
                    kb=kb_name,
                    query=req.query,
                    status="error",
                    items=[],
                    error=str(exc),
                )

            write_json_atomic(self.res_path, resp.to_dict())
            logger.debug(
                "req_id=%d query=%r -> %d hits (%.2f ms)",
                req.req_id,
                req.query,
                len(resp.items),
                resp.elapsed_ms,
            )

            if notify and self.enable_f24:
                trigger_f24_wakeup()
            return True

    def run_forever(self) -> None:
        """Start watching IPC directory and config file until Ctrl+C."""
        self._write_ready_heartbeat()

        sidecar = self

        class _ReqHandler(FileSystemEventHandler):
            def _maybe_handle(self, path_str: str) -> None:
                if Path(path_str).name.lower() == sidecar.req_path.name.lower():
                    sidecar.process_req_file(notify=True)

            def on_created(self, event: FileSystemEvent) -> None:
                if not event.is_directory:
                    self._maybe_handle(str(event.src_path))

            def on_modified(self, event: FileSystemEvent) -> None:
                if not event.is_directory:
                    self._maybe_handle(str(event.src_path))

            def on_moved(self, event: FileSystemEvent) -> None:
                if not event.is_directory:
                    self._maybe_handle(str(getattr(event, "dest_path", "")))

        observer = Observer()
        observer.schedule(_ReqHandler(), str(self.ipc_dir), recursive=False)
        observer.start()
        logger.info(
            "Sidecar listening on %s (loaded_kb=%s, f24=%s, hot_reload=%s)",
            self.ipc_dir,
            self.loaded_kb_id,
            self.enable_f24,
            bool(self.config_path),
        )

        try:
            self.process_req_file(notify=False)
            tick = 0
            while True:
                time.sleep(0.05)
                self.process_req_file(notify=True)
                tick += 1
                if tick >= 10:
                    tick = 0
                    self.maybe_reload_config()
        except KeyboardInterrupt:
            logger.info("Sidecar shutting down (KeyboardInterrupt)")
        finally:
            observer.stop()
            observer.join(timeout=2.0)


def resolve_default_config_path(explicit_path: Path | None) -> Path:
    if explicit_path is not None:
        return explicit_path
    user_cfg = PROJECT_ROOT / "config.json"
    if user_cfg.exists():
        return user_cfg
    example_cfg = PROJECT_ROOT / "config.example.json"
    if example_cfg.exists():
        return example_cfg
    return user_cfg


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="rime_rag Python Sidecar")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to config.json (falls back to config.example.json if absent)",
    )
    parser.add_argument("--kb", type=str, default=None, help="Override active_kb from config")
    parser.add_argument("--rebuild-cache", action="store_true", help="Force rebuilding term cache")
    parser.add_argument("--once-query", type=str, default=None, help="Run a single query and exit")
    parser.add_argument("--limit", type=int, default=8, help="Result limit for --once-query")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    args = parser.parse_args(argv)

    config_path = resolve_default_config_path(args.config)
    config = load_config(config_path)
    log_raw = config.get("log_file")
    log_file = (
        expand_path(str(log_raw), base_dir=config_path.parent)
        if (log_raw and args.once_query is None)
        else None
    )
    setup_logging(log_file, verbose=args.verbose)

    if args.once_query is not None:
        sidecar = RimeRagSidecar(config=config, kb_override=args.kb, config_path=config_path)
        sidecar.load_index(force_rebuild=args.rebuild_cache)
        resp = sidecar.query(QueryRequest(req_id=1, query=args.once_query, limit=args.limit))
        print(json.dumps(resp.to_dict(), ensure_ascii=False, indent=2))
        return 0

    with SingleInstanceLock() as lock:
        if lock.already_running:
            logger.info("Another rime_rag Sidecar instance is already running; exiting.")
            return 0
        sidecar = RimeRagSidecar(config=config, kb_override=args.kb, config_path=config_path)
        sidecar.load_index(force_rebuild=args.rebuild_cache)
        sidecar.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
