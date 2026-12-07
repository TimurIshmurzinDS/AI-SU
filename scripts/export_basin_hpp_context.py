"""Export existing validated HPP geometries intersecting the reviewed basin."""
import json
import sys
import argparse
from pathlib import Path
from datetime import datetime,timezone
from shapely.geometry import shape
from shapely.ops import unary_union

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.analytics.map_service import map_features,SPATIAL_STORE
from scripts.ingest_basin_geoai_context import digest


def select_hpp(features,boundary,root=ROOT):
    result=[];skipped=[];proofs=[]
    for f in features:
        if f.get('category')!='hpp':continue
        entity=f.get('canonical_entity_id')
        if not entity or not f.get('geometry') or f.get('geometry_role')!='PHYSICAL_GEOMETRY':
            skipped.append({'id':f.get('id'),'reason':'NO_CANONICAL_VALIDATED_GEOMETRY'});continue
        geometry=shape(f['geometry'])
        if geometry.is_empty or not geometry.is_valid or not boundary.intersects(geometry):continue
        spatial_id=next((p['value'] for p in f.get('properties',[]) if p.get('key')=='spatial_id'),None)
        source=SPATIAL_STORE/f'{spatial_id}.json'
        if not spatial_id or not source.is_file():
            skipped.append({'id':f.get('id'),'reason':'NO_TRACEABLE_SPATIAL_RECORD'});continue
        record=json.loads(source.read_text(encoding='utf-8'))
        if record.get('validation_status')!='VALIDATED' or record.get('canonical_entity_iri')!='https://aiforenergy.kz/id/entity/'+entity or not shape(record['geometry']).equals_exact(geometry,0):
            raise ValueError('Map HPP no longer matches validated canonical spatial record')
        proof={'path':source.relative_to(root).as_posix(),'sha256':digest(source)}
        proofs.append(proof)
        result.append({'type':'Feature','id':entity,'geometry':record['geometry'],'properties':{
            'canonical_entity_id':entity,'canonical_entity_iri':record['canonical_entity_iri'],'name':f['label'],
            'entity_type':'hpp','geometry_role':record['geometry_role'],'geometry_semantics':'Source facility location; point is not a plant footprint' if geometry.geom_type=='Point' else 'Validated source geometry',
            'source_dataset':record['source_dataset'],'source_asset_id':record['source_asset_id'],
            'source_feature_id':record['source_feature_id'],'source_checksum':record['source_checksum'],
            'mapping_method':record['mapping_method'],'identity_basis':record['identity_basis'],
            'spatial_record_path':proof['path'],'spatial_record_sha256':proof['sha256'],
            'membership_method':'INTERSECTS_REVIEWED_FULL_BASIN_GEOMETRY'}})
    ids=[f['id'] for f in result]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate canonical HPP geometry; explicit multipart handling needed')
    return result,proofs,skipped


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder',type=Path,default=ROOT/'output/basin-coverage/geoai-20261117/water-energy')
    folder=parser.parse_args().folder.resolve()
    if not folder.is_relative_to(ROOT):raise ValueError('Export folder outside project')
    boundary_path=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson'
    scope=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf-8'))
    sha=digest(boundary_path)
    if sha!=scope['boundary']['sha256']:raise ValueError('Boundary mismatch')
    boundary=unary_union([shape(f['geometry']) for f in json.loads(boundary_path.read_text(encoding='utf-8'))['features']])
    response=map_features(10000)
    if response['source_errors']:raise ValueError('Map sources incomplete')
    features,proofs,skipped=select_hpp(response['features'],boundary)
    if not features:raise ValueError('No validated HPP geometries')
    folder.mkdir(exist_ok=True)
    target=folder/'canonical-hpp.geojson'
    target.write_text(json.dumps({'type':'FeatureCollection','features':features},ensure_ascii=False,indent=2),encoding='utf-8')
    receipt={'verified_at':datetime.now(timezone.utc).isoformat(),'path':target.relative_to(ROOT).as_posix(),'sha256':digest(target),'count':len(features),'boundary_sha256':sha,'sources':proofs,'skipped':skipped,'method':'Existing map service objects matched exactly to VALIDATED source registry geometry and canonical ID; true basin intersection; no generated locations','completeness':'Existing validated canonical inventory only, not complete transboundary HPP census','no_observations_written':True}
    (folder/'canonical-hpp-verification.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'count':len(features),'path':str(target),'excluded_unqualified':len(skipped)}))


if __name__=='__main__':main()
