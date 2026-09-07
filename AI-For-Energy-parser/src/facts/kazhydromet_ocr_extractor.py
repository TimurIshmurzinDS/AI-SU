from __future__ import annotations

import re

from src.extraction.evidence_models import EvidenceUnit
from src.facts.models import CandidateFact, FactEvidenceRef
from src.ingestion.models import SourceAsset


RESERVOIR_NAME_RE = re.compile(
    r"(?P<name>"
    r"[A-Za-zА-Яа-яЁёӘәІіҢңҒғҮүҰұҚқӨөҺһ0-9()«»\"'‐‑–—\-\s]{2,100}?"
    r"(?:су\s+қоймасы|водохранилищ(?:е|а))"
    r")\s*[:\-–—]?",
    re.IGNORECASE,
)

INFLOW_RE = re.compile(
    r"(?:"
    r"келіп\s+түскен(?:\s+бүйірлік)?\s+су\s+өтімі"
    r"|келіп\s+түскен\s+су"
    r"|приток(?:\s+воды)?"
    r")"
    r"(?:\s*\([^\n)]{1,80}\))?"
    r"\s*[-–—:=]?\s*"
    r"(?P<value>\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)

RELEASE_RE = re.compile(
    r"(?:"
    r"жиынтық\s+су\s+тасталымы"
    r"|су\s+тасталымы"
    r"|сброс(?:\s+воды)?"
    r")"
    r"\s*[-–—:=]?\s*"
    r"(?P<value>\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)


def _norm(text: str) -> str:
    text = str(text or "").replace("\xa0", " ")
    return " ".join(text.split()).strip(" |;,:.-–—")


def _entity_key(value: str | None) -> str | None:
    if not value:
        return None
    return " ".join(value.casefold().split()) or None


def _number(raw: str) -> float:
    return float(raw.replace(",", "."))


def _evidence_ref(unit: EvidenceUnit) -> list[FactEvidenceRef]:
    return [
        FactEvidenceRef(
            evidence_id=unit.evidence_id,
            kind=unit.kind,
            locator=unit.locator,
        )
    ]


def _fact(
    *,
    asset: SourceAsset,
    unit: EvidenceUnit,
    domain: str,
    entity_type: str,
    entity_raw: str,
    parameter: str,
    value: float,
) -> CandidateFact:
    return CandidateFact(
        asset_id=asset.asset_id,
        domain=domain,
        entity_type=entity_type,
        entity_raw=entity_raw,
        entity_key=_entity_key(entity_raw),
        parameter=parameter,
        value=value,
        value_text=str(value),
        unit="m3/s",
        observation_date=asset.publication_date,
        region=asset.region_hint,
        confidence=0.93,
        extraction_method="kazhydromet_ocr_semantic_fallback",
        evidence=_evidence_ref(unit),
        quality_flags=[],
        metadata={
            "source_evidence_kind": unit.kind,
            "semantic_unit_normalization": "flow_parameter_implies_m3/s",
        },
    )


def _preferred_units(
    evidence: list[EvidenceUnit],
) -> list[EvidenceUnit]:
    reconstructed = [
        unit
        for unit in evidence
        if unit.kind == "reconstructed_text_block"
        and (unit.text or "").strip()
    ]
    if reconstructed:
        return reconstructed

    return [
        unit
        for unit in evidence
        if unit.kind == "ocr_text_block"
        and (unit.text or "").strip()
    ]


def _reservoir_segments(text: str):
    matches = list(RESERVOIR_NAME_RE.finditer(text))

    for index, match in enumerate(matches):
        start = match.end()
        end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else min(len(text), start + 700)
        )
        name = _norm(match.group("name"))
        segment = text[start:end]
        if name and segment:
            yield name, segment


class KazhydrometOCRFactExtractor:
    """Conservative OCR fallback for scanned Kazhydromet bulletins."""

    def extract(
        self,
        asset: SourceAsset,
        evidence: list[EvidenceUnit],
    ) -> list[CandidateFact]:
        if asset.publication_date is None:
            return []

        facts: list[CandidateFact] = []
        seen: set[tuple] = set()

        for unit in _preferred_units(evidence):
            text = str(unit.text or "")
            if not text.strip():
                continue

            for entity_raw, segment in _reservoir_segments(text):
                for parameter, pattern in (
                    ("inflow", INFLOW_RE),
                    ("release", RELEASE_RE),
                ):
                    for match in pattern.finditer(segment):
                        value = _number(match.group("value"))
                        key = (
                            "reservoir",
                            _entity_key(entity_raw),
                            parameter,
                            round(value, 6),
                            asset.publication_date,
                        )
                        if key in seen:
                            continue

                        seen.add(key)
                        facts.append(
                            _fact(
                                asset=asset,
                                unit=unit,
                                domain="reservoir",
                                entity_type="reservoir",
                                entity_raw=entity_raw,
                                parameter=parameter,
                                value=value,
                            )
                        )

        return facts
