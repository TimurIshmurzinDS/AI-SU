from datetime import date
from types import SimpleNamespace

from src.facts.kazhydromet_ocr_extractor import (
    KazhydrometOCRFactExtractor,
)


def _asset():
    return SimpleNamespace(
        asset_id="asset_test",
        publication_date=date(2025, 1, 6),
        region_hint="Kazakhstan",
        source_url="https://example.test/bulletin.pdf",
    )


def _unit(text):
    return SimpleNamespace(
        kind="reconstructed_text_block",
        text=text,
        evidence_id="ev_test",
        locator=None,
    )


def test_parenthetical_inflow_qualifier_is_parsed():
    facts = KazhydrometOCRFactExtractor().extract(
        _asset(),
        [
            _unit(
                "Шүлбі су қоймасы: келіп түскен бүйірлік су өтімі "
                "(Үлбі-Оба) - 28.7 м/с, су тасталымы - 620 м//с."
            )
        ],
    )

    compact = {
        (f.entity_raw, f.parameter, float(f.value), f.unit)
        for f in facts
    }

    assert ("Шүлбі су қоймасы", "inflow", 28.7, "m3/s") in compact
    assert ("Шүлбі су қоймасы", "release", 620.0, "m3/s") in compact


def test_narrative_hydrology_is_not_emitted():
    facts = KazhydrometOCRFactExtractor().extract(
        _asset(),
        [
            _unit(
                "Өткен тәулікте Красноярка өзені (ШҚО) мұз құбылыстары "
                "әсерінен су деңгейі 0. "
                "Бұқтырма су қоймасы: келіп түскен су өтімі- 169 м/с, "
                "су тасталымы- 515 м/с."
            )
        ],
    )

    assert all(f.domain != "hydrology" for f in facts)

    compact = {
        (f.entity_raw, f.parameter, float(f.value))
        for f in facts
    }

    assert ("Бұқтырма су қоймасы", "inflow", 169.0) in compact
    assert ("Бұқтырма су қоймасы", "release", 515.0) in compact
