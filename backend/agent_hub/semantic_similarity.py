"""Small local semantic index for bounded recovery.

It deliberately uses deterministic character TF-IDF vectors: no external API,
no mutable model dependency, and cosine scores are only candidate-ranking
signals.  Identity and executable capabilities are still validated elsewhere.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


@dataclass(frozen=True)
class SimilarityHit:
    value: str
    cosine_score: float


def cosine_rank(query: str, candidates: Iterable[str], *, top_k: int = 5,
                threshold: float = 0.25) -> list[SimilarityHit]:
    values = list(dict.fromkeys(str(item).strip() for item in candidates if str(item).strip()))
    if not str(query or "").strip() or not values:
        return []
    corpus = [str(query), *values]
    matrix = TfidfVectorizer(
        analyzer="char_wb", ngram_range=(2, 5), lowercase=True,
        strip_accents="unicode", sublinear_tf=True,
    ).fit_transform(corpus)
    scores = cosine_similarity(matrix[0:1], matrix[1:]).ravel()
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
    matrix = TfidfVectorizer(
        analyzer="char_wb", ngram_range=(2, 5), lowercase=True,
        strip_accents="unicode", sublinear_tf=True,
    ).fit_transform([str(query), *(documents[key] for key in keys)])
    scores = cosine_similarity(matrix[0:1], matrix[1:]).ravel()
    ranked = sorted(
        (SimilarityHit(key, round(float(score), 6)) for key, score in zip(keys, scores)
         if float(score) >= threshold),
        key=lambda item: (-item.cosine_score, item.value),
    )
    return ranked[:max(1, min(int(top_k), 25))]
