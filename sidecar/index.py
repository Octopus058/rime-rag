"""Fast in-memory Pinyin + alias terminology index for millisecond Rime lookup."""
from __future__ import annotations

import itertools
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

from pypinyin import Style, pinyin

from sidecar.sources.base import TermEntry

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_ASCII_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SPLIT_MIXED_RE = re.compile(r"[\u4e00-\u9fff]|[a-zA-Z0-9]+")


@dataclass(frozen=True)
class _PinyinVariant:
    full: str
    initials: str
    syllables: tuple[str, ...]


@dataclass
class _IndexedTerm:
    entry: TermEntry
    term_lower: str
    aliases: tuple[str, ...]
    variants: tuple[_PinyinVariant, ...]


def _extract_variants(term: str, max_variants: int = 8) -> tuple[_PinyinVariant, ...]:
    """Build bounded full-pinyin, initials, and syllable tuples for a term (CJK or mixed)."""
    tokens = _SPLIT_MIXED_RE.findall(term)
    if not tokens:
        return ()

    token_choices: list[list[str]] = []
    for tok in tokens:
        if _CJK_RE.fullmatch(tok):
            raw_choices = pinyin(tok, style=Style.NORMAL, heteronym=True, errors="ignore")
            choices: list[str] = []
            if raw_choices and raw_choices[0]:
                for py in raw_choices[0]:
                    clean = re.sub(r"[^a-z]", "", py.lower())
                    if clean and clean not in choices:
                        choices.append(clean)
            if choices:
                # Cap per-character heteronyms so long terms never explode combinatorially.
                token_choices.append(choices[:2])
        else:
            clean = tok.lower()
            if clean:
                token_choices.append([clean])

    if not token_choices:
        return ()

    seen: set[tuple[str, ...]] = set()
    variants: list[_PinyinVariant] = []
    for combo in itertools.product(*token_choices):
        if combo in seen:
            continue
        seen.add(combo)
        full = "".join(combo)
        initials = "".join(s[0] for s in combo if s)
        variants.append(_PinyinVariant(full=full, initials=initials, syllables=combo))
        if len(variants) >= max_variants:
            break

    return tuple(variants)


def _match_mixed_syllables(query: str, syllables: tuple[str, ...]) -> tuple[bool, int]:
    """Check if query matches a prefix sequence of syllables (each syllable matched by prefix).

    Example: query='fanxcb' matches ('fan', 'xiang', 'chuan', 'bo').
    Returns (matched, syllables_consumed).
    """
    q_len = len(query)
    s_len = len(syllables)

    @lru_cache(maxsize=None)
    def dfs(qi: int, si: int) -> int:
        if qi == q_len:
            return si
        if si == s_len:
            return -1
        syl = syllables[si]
        max_take = min(len(syl), q_len - qi)
        # Prefer consuming more characters of the current syllable first.
        for take in range(max_take, 0, -1):
            if query[qi : qi + take] == syl[:take]:
                res = dfs(qi + take, si + 1)
                if res != -1:
                    return res
        return -1

    consumed = dfs(0, 0)
    return (consumed != -1, consumed)


def _is_subsequence(query: str, target: str) -> bool:
    it = iter(target)
    return all(ch in it for ch in query)


class PinyinTermIndex:
    """In-memory bucketed index supporting initials, full pinyin, mixed pinyin, and aliases."""

    def __init__(self, max_polyphone_variants: int = 8) -> None:
        self.max_polyphone_variants = max(1, max_polyphone_variants)
        self._items: list[_IndexedTerm] = []
        self._buckets: dict[str, list[int]] = defaultdict(list)

    def __len__(self) -> int:
        return len(self._items)

    def build(self, entries: list[TermEntry]) -> None:
        """Rebuild the index from a list of TermEntry records (deduplicating by term)."""
        merged: dict[str, TermEntry] = {}
        for entry in entries:
            term = entry.term.strip()
            if not term:
                continue
            existing = merged.get(term)
            if existing is None:
                merged[term] = TermEntry(
                    term=term,
                    aliases=list(dict.fromkeys(a.strip() for a in entry.aliases if a.strip())),
                    weight=float(entry.weight),
                    comment=entry.comment,
                    meta=dict(entry.meta),
                )
            else:
                existing.weight = max(existing.weight, float(entry.weight))
                for alias in entry.aliases:
                    a = alias.strip()
                    if a and a not in existing.aliases:
                        existing.aliases.append(a)
                if not existing.comment and entry.comment:
                    existing.comment = entry.comment

        self._items.clear()
        self._buckets.clear()

        for entry in merged.values():
            term_lower = re.sub(r"\s+", "", entry.term.lower())
            aliases = tuple(
                re.sub(r"[^a-z0-9]", "", a.lower())
                for a in entry.aliases
                if re.sub(r"[^a-z0-9]", "", a.lower())
            )
            variants = _extract_variants(entry.term, max_variants=self.max_polyphone_variants)
            idx = len(self._items)
            self._items.append(
                _IndexedTerm(
                    entry=entry,
                    term_lower=term_lower,
                    aliases=aliases,
                    variants=variants,
                )
            )

            first_chars: set[str] = set()
            if term_lower and term_lower[0].isascii() and term_lower[0].isalnum():
                first_chars.add(term_lower[0])
            for alias in aliases:
                if alias:
                    first_chars.add(alias[0])
            for var in variants:
                if var.initials:
                    first_chars.add(var.initials[0])
                if var.full:
                    first_chars.add(var.full[0])
            for ch in first_chars:
                self._buckets[ch].append(idx)

    def search(self, raw_query: str, limit: int = 8) -> list[tuple[TermEntry, float]]:
        """Search indexed terms by ASCII/pinyin query and return top-N (TermEntry, score)."""
        query = re.sub(r"[^a-z0-9]", "", raw_query.lower())
        if not query:
            return []

        candidate_ids = self._buckets.get(query[0], [])
        if not candidate_ids:
            return []

        scored: list[tuple[float, int, TermEntry]] = []
        for idx in candidate_ids:
            item = self._items[idx]
            score = self._score_item(query, item)
            if score > 0.0:
                scored.append((score, -len(item.entry.term), item.entry))

        scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
        return [(entry, score) for score, _, entry in scored[:limit]]

    def _score_item(self, query: str, item: _IndexedTerm) -> float:
        q_len = len(query)
        weight_bonus = math.log1p(max(0.0, item.entry.weight)) * 8.0
        best = 0.0

        # 1. Alias / exact ASCII term matches
        for alias in item.aliases:
            if query == alias:
                best = max(best, 1000.0 + weight_bonus)
            elif alias.startswith(query):
                coverage = q_len / len(alias)
                best = max(best, 760.0 + coverage * 60.0 + weight_bonus)

        if item.term_lower and _ASCII_TOKEN_RE.fullmatch(item.term_lower):
            if query == item.term_lower:
                best = max(best, 990.0 + weight_bonus)
            elif item.term_lower.startswith(query):
                coverage = q_len / len(item.term_lower)
                best = max(best, 750.0 + coverage * 60.0 + weight_bonus)

        # 2. Pinyin variants
        for var in item.variants:
            if var.initials:
                if query == var.initials:
                    best = max(best, 920.0 + weight_bonus)
                elif var.initials.startswith(query):
                    coverage = q_len / len(var.initials)
                    best = max(best, 820.0 + coverage * 70.0 + weight_bonus)
                elif q_len >= 2 and var.initials[0] == query[0] and _is_subsequence(query, var.initials):
                    coverage = q_len / len(var.initials)
                    best = max(best, 420.0 + coverage * 40.0 + weight_bonus)

            if var.full:
                if query == var.full:
                    best = max(best, 910.0 + weight_bonus)
                elif var.full.startswith(query):
                    coverage = q_len / len(var.full)
                    best = max(best, 720.0 + coverage * 70.0 + weight_bonus)

            if var.syllables and best < 650.0:
                matched, consumed = _match_mixed_syllables(query, var.syllables)
                if matched:
                    coverage = consumed / len(var.syllables)
                    best = max(best, 600.0 + coverage * 60.0 + weight_bonus)

        return best
