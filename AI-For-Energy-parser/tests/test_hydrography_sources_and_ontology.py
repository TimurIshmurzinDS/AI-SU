from src.graph import vocab
from src.graph.ontology_schema import ontology_triples
from src.hydrography.geonames_kazakhstan import _kind
from src.graph.ntriples import triple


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


def test_weather_station_class_does_not_infer_hydrological_station():
    triples=ontology_triples()
    weather=vocab.ENTITY_CLASS_BY_TYPE['meteorological_station']
    monitor=vocab.BASE+'MonitoringStation'
    hydro=vocab.ENTITY_CLASS_BY_TYPE['hydrological_station']
    assert triple(weather,vocab.TYPE,'http://www.w3.org/2002/07/owl#Class') in triples
    assert triple(weather,vocab.RDFS+'subClassOf',monitor) in triples
    assert triple(hydro,vocab.RDFS+'subClassOf',monitor) in triples
    assert triple(monitor,vocab.RDFS+'subClassOf',vocab.CANONICAL_ENTITY) in triples
    assert triple(vocab.BASE+'observes',vocab.RDFS+'domain',monitor) in triples
    assert triple(vocab.BASE+'observes',vocab.RDFS+'domain',hydro) not in triples
    assert triple(weather,vocab.RDFS+'subClassOf',hydro) not in triples
