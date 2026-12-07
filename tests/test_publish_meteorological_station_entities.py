import pytest
from rdflib import Dataset,URIRef
from scripts.publish_meteorological_station_entities import station_triples,additive_update

def station():
    return {'station_id':'4278020','canonical_entity_id':'ent_kazhydromet_meteo_4278020','entity_iri':'https://aiforenergy.kz/id/entity/ent_kazhydromet_meteo_4278020','entity_type':'meteorological_station','ontology_class':'https://aiforenergy.kz/ontology/MeteorologicalStation','canonical_name':'Station','coordinates':[80.18,42.73],'source_namespace':'kazhydromet-public-daily-meteorology','zone_id':'4070354530'}

def test_additive_projection_preserves_graph_and_exact_identity():
    ds=Dataset();g=ds.graph(URIRef('https://aiforenergy.kz/graph/semantic'))
    original=(URIRef('urn:old'),URIRef('urn:p'),URIRef('urn:o'));g.add(original)
    triples=station_triples([station()],[{'path':'source.json','sha256':'a'*64}], 'b'*64)
    update=additive_update(str(g.identifier),triples);ds.update(update)
    assert original in g
    assert (URIRef(station()['entity_iri']),URIRef('http://www.w3.org/1999/02/22-rdf-syntax-ns#type'),URIRef(station()['ontology_class'])) in g
    assert len(list(g.objects(URIRef(station()['entity_iri']),URIRef('http://www.w3.org/ns/prov#wasDerivedFrom'))))==1
    assert list(g.objects(URIRef(station()['entity_iri']),URIRef('http://www.w3.org/2003/01/geo/wgs84_pos#lat')))[0].toPython()==42.73
    before=set(g);ds.update(update);assert set(g)==before

def test_projection_rejects_identity_substitution_and_bad_coordinates():
    row=station();row['entity_iri']='https://example.org/guessed'
    with pytest.raises(ValueError):station_triples([row],[],'b'*64)
    row=station();row['coordinates']=[80,190]
    with pytest.raises(ValueError):station_triples([row],[],'b'*64)
