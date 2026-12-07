from rdflib import Graph,URIRef,RDFS
from scripts.verify_basin_station_ontology import check_station_graph,BASE


def test_requires_all_station_triples_and_only_monitoring_domain():
    meteo=Graph();meteo.add((URIRef('urn:station'),URIRef('urn:type'),URIRef(BASE+'MeteorologicalStation')))
    schema=Graph();schema.add((URIRef(BASE+'observes'),RDFS.domain,URIRef(BASE+'MonitoringStation')))
    actual=meteo+schema
    assert check_station_graph(meteo,schema,actual)['status']=='PERSISTED_VERIFIED'
    actual.add((URIRef(BASE+'observes'),RDFS.domain,URIRef(BASE+'HydrologicalStation')))
    assert check_station_graph(meteo,schema,actual)['status']=='DOMAIN_MISMATCH'
    actual=Graph()+schema
    assert check_station_graph(meteo,schema,actual)['missing_meteorological_triples']==1
