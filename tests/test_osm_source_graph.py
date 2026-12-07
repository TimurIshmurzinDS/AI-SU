from scripts.publish_scoped_osm_references import project
from scripts.publish_balkhash_alakol_graph import term,reference_iri
from rdflib import URIRef,Literal

def test_osm_graph_asserts_only_reviewed_source_reference_identity():
    row={'scope_id':'balkhash-alakol-kz-v1','reference_feature_id':'OSM:node/1','source_name':'OpenStreetMap water-energy context','source_feature_id':'node/1','feature_type':'osm_water_energy_context','source_sha256':'raw','boundary_sha256':'boundary','geometry':{'type':'Point','coordinates':[80,45]},'properties':{'source_url':'https://www.openstreetmap.org/node/1','osm_version':2,'osm_timestamp':'2024-01-01T00:00:00Z','license':'ODbL-1.0','provenance':{}}}
    graph=project({'scope_id':'balkhash-alakol-kz-v1','references':[row]})
    node=reference_iri('OSM:node/1')
    assert (node,term('sourceVersion'),Literal(2)) in graph
    assert (node,term('sourceReferenceUrl'),URIRef(row['properties']['source_url'])) in graph
    assert not any(str(p).endswith(('sameAs','sourceNextDown','observes','monitors','usesWaterFrom')) for _,p,_ in graph)
