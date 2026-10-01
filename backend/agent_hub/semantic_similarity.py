"""Small local semantic index for bounded recovery.

It deliberately uses deterministic character TF-IDF vectors: no external API,
no mutable model dependency, and cosine scores are only candidate-ranking
signals.  Identity and executable capabilities are still validated elsewhere.
"""
from __future__ import annotations

import math
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Iterable, Mapping


@dataclass(frozen=True)
class SimilarityHit:
    value: str
    cosine_score: float


def _character_ngrams(value: str) -> Counter[str]:
    """Return deterministic word-boundary character n-grams.

    The semantic index is part of the request path, so it must not make the
    Decision Agent depend on an optional scientific Python wheel at runtime.
    This compact implementation preserves TF-IDF/cosine ranking using only the
    standard library.
    """
    normalized = unicodedata.normalize("NFKC", str(value or "")).casefold()
    grams: Counter[str] = Counter()
    for word in normalized.split():
        padded = f" {word} "
        for size in range(2, 6):
            grams.update(padded[index:index + size] for index in range(len(padded) - size + 1))
    return grams


def _cosine_scores(query: str, documents: list[str]) -> list[float]:
    counters = [_character_ngrams(value) for value in [query, *documents]]
    document_count = len(counters)
    frequencies = Counter(gram for counter in counters for gram in counter)

    def vector(counter: Counter[str]) -> dict[str, float]:
        return {
            gram: (1.0 + math.log(count)) * (
                math.log((1.0 + document_count) / (1.0 + frequencies[gram])) + 1.0
            )
            for gram, count in counter.items()
        }

    vectors = [vector(counter) for counter in counters]
    query_vector = vectors[0]
    query_norm = math.sqrt(sum(value * value for value in query_vector.values()))
    scores: list[float] = []
    for candidate in vectors[1:]:
        candidate_norm = math.sqrt(sum(value * value for value in candidate.values()))
        if not query_norm or not candidate_norm:
            scores.append(0.0)
            continue
        dot = sum(value * candidate.get(gram, 0.0) for gram, value in query_vector.items())
        scores.append(max(0.0, min(1.0, dot / (query_norm * candidate_norm))))
    return scores


def cosine_rank(query: str, candidates: Iterable[str], *, top_k: int = 5,
                threshold: float = 0.25) -> list[SimilarityHit]:
    values = list(dict.fromkeys(str(item).strip() for item in candidates if str(item).strip()))
    if not str(query or "").strip() or not values:
        return []
    scores = _cosine_scores(str(query), values)
    ranked = sorted(
        (SimilarityHit(value, round(float(score), 6)) for value, score in zip(values, scores)
         if float(score) >= threshold),
        key=lambda item: (-item.cosine_score, item.value),
    )
    return ranked[:max(1, min(int(top_k), 25))]


def cosine_rank_labels(query: str, labels: Mapping[str, Iterable[str]], *, top_k: int = 5,
                       threshold: float = 0.12) -> list[SimilarityHit]:
    """Rank semantic labels using one vector document per catalog value.

    The returned value is the catalog key, not an executable route.  Callers
    must still validate the selected concept/operation against the catalog.
    """
    documents = {
        str(key): " ".join(str(item).strip() for item in values if str(item).strip())
        for key, values in labels.items()
    }
    keys = list(documents)
    if not str(query or "").strip() or not keys:
        return []
    scores = _cosine_scores(str(query), [documents[key] for key in keys])
    ranked = sorted(
        (SimilarityHit(key, round(float(score), 6)) for key, score in zip(keys, scores)
         if float(score) >= threshold),
        key=lambda item: (-item.cosine_score, item.value),
    )
    return ranked[:max(1, min(int(top_k), 25))]
