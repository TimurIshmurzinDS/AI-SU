from rdflib import Dataset,URIRef
from scripts.prepare_meteorological_station_ontology import migration_update

def test_migration_removes_old_domain_preserves_abox_and_is_idempotent():
    ds=Dataset();graph=URIRef('https://aiforenergy.kz/graph/semantic');g=ds.graph(graph)
    base='https://aiforenergy.kz/ontology/';domain=URIRef('http://www.w3.org/2000/01/rdf-schema#domain')
    old=(URIRef(base+'observes'),domain,URIRef(base+'HydrologicalStation'))
    unrelated=(URIRef('urn:station'),URIRef('urn:original'),URIRef('urn:value'))
    g.add(old);g.add(unrelated)
    update=migration_update(str(graph));ds.update(update)
    assert old not in g and unrelated in g
    assert (URIRef(base+'observes'),domain,URIRef(base+'MonitoringStation')) in g
    before=set(g);ds.update(update);assert set(g)==before
