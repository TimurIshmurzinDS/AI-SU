"""Publish a reproducible connected drainage scope without changing legacy scopes."""
from pathlib import Path
import hashlib
import json
import sys
from collections import Counter

import pyogrio
from shapely.geometry import Point, mapping, shape
from shapely.ops import unary_union
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
SINK = 4070050230
SHA = '3ad218066cc141afe1fceb9bcf64005c1a70ad739c438ef82bebac76f52ea2d7'
SOURCE = 'https://data.hydrosheds.org/file/hydrobasins/standard/hybas_as_lev07_v1c.zip'


def connected_selection(frame):
    """NEXT_SINK stops at virtual connections; MAIN_BAS does not."""
    return frame[(frame.MAIN_BAS == SINK) & (frame.NEXT_SINK == SINK)].copy()


def contains_coordinate(boundary, longitude, latitude):
    try:
        x,y=float(longitude),float(latitude)
        return -180<=x<=180 and -90<=y<=90 and boundary.covers(Point(x,y))
    except (TypeError,ValueError):
        return False


def publish():
    from backend.analytics.service import engine
    archive=ROOT/f'AI-For-Energy-parser/storage/bronze/objects/3a/{SHA}/original.zip'
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=SHA:
        raise ValueError('Original HydroBASINS archive fingerprint mismatch')
    frame=pyogrio.read_dataframe('/vsizip/'+archive.as_posix()+'/hybas_as_lev07_v1c.shp',where=f'MAIN_BAS = {SINK}')
    selected=connected_selection(frame)
    boundary=unary_union(selected.geometry)
    if boundary.is_empty or not boundary.is_valid:
        raise ValueError('Invalid connected drainage geometry')
    output=ROOT/'output/basin-coverage';output.mkdir(parents=True,exist_ok=True)
    path=output/'ili-balkhash-connected-basin.geojson'
    path.write_text(json.dumps({'type':'FeatureCollection','features':[{'type':'Feature','properties':{
        'scope':'Ili-Balkhash connected drainage — transboundary','NEXT_SINK':SINK,
        'method':'HydroBASINS v1c L7 NEXT_SINK; virtual endorheic sinks excluded'},'geometry':mapping(boundary)}]},ensure_ascii=False),encoding='utf-8')
    durable=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson'
    durable.write_bytes(path.read_bytes())
    selected.to_file(output/'ili-balkhash-connected-subbasins-l7.geojson',driver='GeoJSON')
    members=[];excluded=[];reference_counts=Counter();db=engine()
    with db.connect() as c:
        rows=c.execute(text('''SELECT e.entity_id,e.entity_type,e.canonical_name,e.metadata,
            s.latitude AS station_lat,s.longitude AS station_lon,s.coordinate_source,
            f.latitude AS facility_lat,f.longitude AS facility_lon,f.coordinate_mode,
            f.map_ready,f.coordinate_variants,f.metadata AS facility_metadata
            FROM dim_entity e LEFT JOIN dim_hydrological_station s ON s.station_entity_id=e.entity_id
            LEFT JOIN dim_energy_facility f ON f.entity_id=e.entity_id
            WHERE e.entity_type IN ('river','lake','reservoir','hydrological_station','hydropower_plant')
            ORDER BY e.entity_id''')).mappings()
        for row in rows:
            meta=row['metadata'] or {};coords=[]
            if row['station_lat'] is not None and row['coordinate_source']:
                coords.append((row['station_lon'],row['station_lat'],'station_source_coordinate',row['coordinate_source']))
            if row['facility_lat'] is not None and row['map_ready']:
                coords.append((row['facility_lon'],row['facility_lat'],'facility_registry_coordinate',row['coordinate_mode']))
            facility=row['facility_metadata'] or {}
            variants=row['coordinate_variants'] or []
            if variants and all(contains_coordinate(boundary,v.get('longitude'),v.get('latitude')) for v in variants):
                if all(v.get('source_url') or (facility.get('source_name') and facility.get('source_row')) for v in variants):
                    coords.append((variants[0]['longitude'],variants[0]['latitude'],
                        'all_source_coordinate_variants_inside',{'variants':[{k:v.get(k) for k in (
                            'longitude','latitude','source_url','source_sha256','coordinate_role')} for v in variants],
                            'source_name':facility.get('source_name'),'source_row':facility.get('source_row'),
                            'source_sheet':facility.get('source_sheet')}))
            if meta.get('source_backed') and meta.get('source_url'):
                coords.append((meta.get('longitude'),meta.get('latitude'),'source_metadata_coordinate',meta['source_url']))
            accepted=next((p for p in coords if contains_coordinate(boundary,p[0],p[1])),None)
            if accepted:
                x,y,basis,source=accepted
                members.append({'entity_id':row['entity_id'],'entity_type':row['entity_type'],
                    'canonical_name':row['canonical_name'],'membership_basis':'SOURCE_COORDINATE_IN_CONNECTED_DRAINAGE',
                    'reference_layer_only':bool(meta.get('reference_layer_only')),
                    'country':meta.get('country'),'facility_scope':meta.get('facility_scope'),
                    'evidence':{'coordinate_basis':basis,'coordinate_source':source,'longitude':x,'latitude':y,
                    'boundary_sha256':hashlib.sha256(path.read_bytes()).hexdigest()},
                    'limitation':'Point membership does not assert whole river geometry or flow connectivity.'})
            else:
                excluded.append({'entity_id':row['entity_id'],'entity_type':row['entity_type'],
                    'reason':'OUTSIDE_CONNECTED_DRAINAGE' if coords else 'SOURCE_COORDINATE_UNAVAILABLE'})
        for r in c.execute(text('SELECT feature_type,geometry FROM dim_basin_reference_feature')).mappings():
            if boundary.intersects(shape(r['geometry'])):reference_counts[r['feature_type']]+=1
    db.dispose()
    # Two archived primary documents identify the cascade water source and
    # explicitly place that named river in Lake Balkhash's drainage basin.
    hpp_manifest=ROOT/'data/assessment_context/ili_balkhash_reviewed_hpp_entities.json'
    report=ROOT/'AI-For-Energy-parser/storage/evidence/full_basin_scope/kazakhstan-environment-report.pdf'
    report_sha='08cc8bdbd77ea65ca01c08c5d831f083c31db362a35cd1551039c014918726c2'
    if hpp_manifest.exists() and report.exists() and hashlib.sha256(report.read_bytes()).hexdigest()==report_sha:
        cascade=next((e for e in json.loads(hpp_manifest.read_text(encoding='utf8'))['entities']
            if e['entity_id']=='ent_607fffaa175b87a1859441bb3c581589'),None)
        if cascade and all(hashlib.sha256((ROOT/p['local_path']).read_bytes()).hexdigest()==p['sha256'] for p in cascade['proofs']):
            members.append({'entity_id':cascade['entity_id'],'entity_type':'hydropower_plant',
                'canonical_name':cascade['canonical_name'],'facility_scope':'CASCADE_AGGREGATE',
                'reference_layer_only':False,'country':'Kazakhstan',
                'membership_basis':'TWO_PRIMARY_SOURCES_EXPLICIT_WATER_SOURCE_AND_DRAINAGE',
                'evidence':{'source_proofs':[{k:p[k] for k in ('url','sha256','quote','locator')} for p in cascade['proofs']]+[{
                    'url':'https://www.gov.kz/uploads/2021/7/29/cd879b137d966182bf4dd31059b7f9d2_original.28683179.pdf',
                    'sha256':report_sha,'locator':'PDF page474, printed473, section12.16 Almaty, water resources',
                    'statement':'Big Almatinka, Small Almatinka and Esentai listed; all rivers drain to Lake Balkhash.'}]},
                'limitation':'Cascade aggregate; no individual station coordinates or count inferred.'})
            excluded=[e for e in excluded if e['entity_id']!=cascade['entity_id']]
    if hpp_manifest.exists():
        china_ids={'ent_9ee23bea5f388b402b2708a92bd4ae9a','ent_6361c14470e6b252d430d0869f9e6ba3',
                   'ent_4dfdfecab9a90186042b414da8d827b1'}
        for entity in json.loads(hpp_manifest.read_text(encoding='utf8'))['entities']:
            if entity['entity_id'] not in china_ids:continue
            proofs=entity['proofs']
            if not any(p['sha256']=='f513b56219ed8793a87ffc64877426bce6fa641f28056d2606cc0bd16cd5d130' for p in proofs):
                raise ValueError('Reviewed Kashi-Ili-Balkhash source chain missing')
            if not all(hashlib.sha256((ROOT/p['local_path']).read_bytes()).hexdigest()==p['sha256'] for p in proofs):
                raise ValueError('Reviewed Chinese HPP source fingerprint mismatch')
            members.append({'entity_id':entity['entity_id'],'entity_type':'hydropower_plant',
                'canonical_name':entity['canonical_name'],'facility_scope':entity.get('facility_scope'),
                'reference_layer_only':False,'country':'China',
                'membership_basis':'PRIMARY_SOURCES_EXPLICIT_PLANT_KASHI_ILI_BALKHASH_CHAIN',
                'evidence':{'source_proofs':[{k:p[k] for k in ('url','sha256','quote','locator')} for p in proofs]},
                'limitation':'Explicit source river chain; no coordinates inferred or Kazakhstan scope assigned.'})
            excluded=[e for e in excluded if e['entity_id']!=entity['entity_id']]
    publication={'schema_version':'reviewed-full-basin-scope-v1',
        'scope_name':'Ili-Balkhash connected drainage — transboundary','status':'REVIEWED_SOURCE_GEOMETRY',
        'boundary':{'path':durable.relative_to(ROOT).as_posix(),'sha256':hashlib.sha256(durable.read_bytes()).hexdigest(),
            'source':SOURCE,'source_sha256':SHA,'method':'MAIN_BAS=4070050230 AND NEXT_SINK=4070050230; full Asia source, no bbox clipping',
            'bbox':list(boundary.bounds),'subbasin_count':len(selected),'subbasin_area_sum_km2':float(selected.SUB_AREA.sum()),
            'sink_up_area_km2':float(selected.loc[selected.HYBAS_ID==SINK,'UP_AREA'].iloc[0]),
            'documentation':'https://data.hydrosheds.org/file/technical-documentation/HydroBASINS_TechDoc_v1c.pdf'},
        'canonical_members':members,'canonical_member_counts':dict(Counter(m['entity_type'] for m in members)),
        'reference_counts':dict(reference_counts),'reference_coverage':'Existing local reference geometries intersecting reviewed drainage; incomplete outside legacy extraction.',
        'exclusions':{'virtual_sink_ids':[int(v) for v in frame.loc[frame.NEXT_SINK!=SINK,'HYBAS_ID']],
            'virtual_sink_area_km2':float(frame.loc[frame.NEXT_SINK!=SINK,'SUB_AREA'].sum()),
            'separate_basins':['Alakol','Sasykkol','Ebinur'],'canonical_entities':excluded},
        'limitations':['HydroBASINS model drainage, not administrative water management boundaries.',
            'Canonical source records are not deduplicated physical objects.',
            'No name-only membership, inferred Chinese identity, or virtual flow connection is added.']}
    target=ROOT/'data/assessment_context/ili-balkhash-full-scope.json'
    full_reference=ROOT/'data/assessment_context/ili-balkhash-full-reference.json'
    if full_reference.exists():
        reference=json.loads(full_reference.read_text(encoding='utf8'))
        if reference['boundary_sha256']==publication['boundary']['sha256']:
            publication['legacy_reference_counts']=publication['reference_counts']
            publication['reference_counts']={
                (f"subbasin_l{a['level']}" if a['source_name']=='HydroBASINS' else
                 'river_reach' if a['source_name']=='HydroRIVERS' else 'lake_and_reservoir_polygons'):a['count']
                for a in reference['artifacts']}
            publication['reference_coverage']=reference['status']
            publication['reference_manifest']='data/assessment_context/ili-balkhash-full-reference.json'
    from scripts.reconcile_hpp_identity_review import apply_local_review
    publication=apply_local_review(publication,ROOT)
    target.write_text(json.dumps(publication,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'boundary':publication['boundary'],'canonical_member_counts':publication['canonical_member_counts'],'reference_counts':dict(reference_counts)}))


if __name__=='__main__':publish()
