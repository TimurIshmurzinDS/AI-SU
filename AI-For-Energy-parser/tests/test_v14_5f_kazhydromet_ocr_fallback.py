from datetime import date
from types import SimpleNamespace

from src.facts.kazhydromet_ocr_extractor import KazhydrometOCRFactExtractor


def _asset():
    return SimpleNamespace(
        asset_id='asset_test',
        publication_date=date(2025, 1, 6),
        region_hint='Kazakhstan',
        source_url='https://example.test/bulletin.pdf',
    )


def _unit(text):
    return SimpleNamespace(
        kind='reconstructed_text_block',
        text=text,
        evidence_id='ev_test',
        locator=None,
    )


def test_kazakh_reservoir_inflow_release():
    facts = KazhydrometOCRFactExtractor().extract(
        _asset(),
        [_unit('Бұқтырма су қоймасы: келіп түскен су өтімі- 169 м/с, су тасталымы- 515 м/с.')],
    )
    compact = {(f.entity_raw, f.parameter, float(f.value), f.unit, f.observation_date) for f in facts}
    assert ('Бұқтырма су қоймасы', 'inflow', 169.0, 'm3/s', date(2025, 1, 6)) in compact
    assert ('Бұқтырма су қоймасы', 'release', 515.0, 'm3/s', date(2025, 1, 6)) in compact


def test_multiple_reservoirs_do_not_cross_bind():
    facts = KazhydrometOCRFactExtractor().extract(
        _asset(),
        [_unit('Бұқтырма су қоймасы: келіп түскен су өтімі- 169 м/с, су тасталымы- 515 м/с. Шүлбі су қоймасы: келіп түскен бүйірлік су өтімі - 28.7 м/с, су тасталымы - 620 м//с.')],
    )
    compact = {(f.entity_raw, f.parameter, float(f.value)) for f in facts}
    assert ('Бұқтырма су қоймасы', 'inflow', 169.0) in compact
    assert ('Бұқтырма су қоймасы', 'release', 515.0) in compact
    assert ('Шүлбі су қоймасы', 'inflow', 28.7) in compact
    assert ('Шүлбі су қоймасы', 'release', 620.0) in compact


def test_undated_asset_is_not_projected():
    asset = _asset()
    asset.publication_date = None
    facts = KazhydrometOCRFactExtractor().extract(asset, [_unit('Бұқтырма су қоймасы: келіп түскен су өтімі- 169 м/с.')])
    assert facts == []
