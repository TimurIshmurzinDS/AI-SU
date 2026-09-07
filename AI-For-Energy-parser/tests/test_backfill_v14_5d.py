from types import SimpleNamespace

from src.backfill.state import BackfillStateStore
from src.graph import vocab
from src.ocr.service import should_ocr_evidence


def _unit(kind: str, text: str | None = None):
    return SimpleNamespace(kind=kind, text=text)


def test_v14_5d_image_only_requires_ocr():
    needed, reason, _stats = should_ocr_evidence([
        _unit("metadata"),
        _unit("image"),
        _unit("image"),
    ])
    assert needed is True
    assert "image_only" in reason


def test_v14_5d_existing_ocr_is_not_repeated():
    needed, reason, _stats = should_ocr_evidence([
        _unit("image"),
        _unit("ocr_text_block", "Қазгидромет"),
    ])
    assert needed is False
    assert reason == "ocr_evidence_already_present"


def test_v14_5d_native_text_can_skip_ocr():
    needed, reason, _stats = should_ocr_evidence([
        _unit("text_block", "Қалыпты гидрологиялық мәтін және өлшемдер."),
    ])
    assert needed is False
    assert reason == "native_extraction_sufficient"


def test_v14_5d_legacy_parsed_state_migrates(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(
        '{"version":"V14.5A","assets":{"abc":{"status":"PARSED","updated_at":"2026-01-01T00:00:00+00:00"}}}',
        encoding="utf-8",
    )
    state = BackfillStateStore(path).load()
    row = state["assets"]["abc"]
    assert state["version"] == "V14.5D"
    assert row["checkpoints"]["parsed"]["status"] == "DONE"


def test_v14_5d_graph_predicates_are_centralized():
    assert vocab.PREDICATE_BY_NAME["DESCRIBES"].endswith("describes")
    assert vocab.PREDICATE_BY_NAME["HAS_REGIONAL_METRIC"].endswith("hasRegionalMetric")
