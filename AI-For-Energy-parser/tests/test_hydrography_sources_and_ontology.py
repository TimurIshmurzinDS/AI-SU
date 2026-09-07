from src.graph import vocab
from src.graph.ontology_schema import ontology_triples
from src.hydrography.geonames_kazakhstan import _kind


def test_geonames_hydro_feature_classification():
    assert _kind("STM") == "river"
    assert _kind("STMI") == "river"
    assert _kind("LK") == "lake"
    assert _kind("LKS") == "lake"
    assert _kind("RSV") == "reservoir"
    assert _kind("RSVI") == "reservoir"
    assert _kind("CNL") is None


def test_ontology_declares_hydro_classes_and_relation_constraints():
    triples = ontology_triples()
    assert any(
        f"<{vocab.BASE}River>" in item
        and "subClassOf" in item
        and f"<{vocab.BASE}WaterBody>" in item
        for item in triples
    )
    assert any(
        f"<{vocab.BASE}WaterBody>" in item
        and "subClassOf" in item
        and f"<{vocab.BASE}HydrologicalFeature>" in item
        for item in triples
    )
    assert any(vocab.FLOWS_INTO in item and "domain" in item for item in triples)
    assert any(vocab.TRIBUTARY_OF in item and "inverseOf" in item for item in triples)
