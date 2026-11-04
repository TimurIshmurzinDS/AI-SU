"""Extract full connected HydroSHEDS scope from immutable original archives."""
from pathlib import Path
import argparse
import hashlib
import json
import sys
import pyogrio
from shapely.geometry import shape
from sqlalchemy import text

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def digest(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def main(apply=False):
    scope=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf8'))
    boundary_path=ROOT/scope['boundary']['path']
    assert digest(boundary_path)==scope['boundary']['sha256']
    boundary=shape(json.loads(boundary_path.read_text(encoding='utf8'))['features'][0]['geometry'])
    output=ROOT/'output/basin-coverage';frames=[];publications=[]
    manifests={}
    for p in (ROOT/'AI-For-Energy-parser/storage/bronze/derived/hydro_wave1').glob('*bbox_subset.json'):
        m=json.loads(p.read_text(encoding='utf8'));manifests[(m['source_name'],m.get('hydrobasins_level'))]=m
    specs=[('HydroBASINS',7,'hybas_as_lev07_v1c.shp'),('HydroBASINS',12,'hybas_as_lev12_v1c.shp'),
        ('HydroRIVERS',None,'HydroRIVERS_v10_as_shp/HydroRIVERS_v10_as.shp'),
        ('HydroLAKES',None,'HydroLAKES_polys_v10_shp/HydroLAKES_polys_v10.shp')]
    l12ids=set()
    for source,level,layer in specs:
        m=manifests[source,level];sha=m['source_sha256']
        archive=ROOT/f'AI-For-Energy-parser/storage/bronze/objects/{sha[:2]}/{sha}/original.zip'
        if digest(archive)!=sha:raise ValueError('Raw archive checksum changed')
        uri='/vsizip/'+archive.as_posix()+'/'+layer
        if source=='HydroBASINS':
            sink=int(f'4{level:02d}0050230')
            frame=pyogrio.read_dataframe(uri,where=f'NEXT_SINK = {sink} AND MAIN_BAS = {sink}')
            method='EXACT_CONNECTED_NEXT_SINK_NO_VIRTUAL_LINKS'
            if level==12:l12ids={int(v) for v in frame.HYBAS_ID}
        else:
            frame=pyogrio.read_dataframe(uri,bbox=boundary.bounds)
            if source=='HydroRIVERS':
                frame=frame[frame.HYBAS_L12.isin(l12ids)].copy()
                method='EXACT_HYBAS_L12_MEMBERSHIP_IN_CONNECTED_DRAINAGE'
            else:
                # Keep original polygon, use positive-area intersection only.
                frame=frame[frame.geometry.apply(lambda geometry: geometry.intersection(boundary).area>1e-12)].copy()
                method='SOURCE_POLYGON_POSITIVE_AREA_INTERSECTION_NOT_FLOW_CONNECTIVITY'
        key=source.lower()+(f'-l{level}' if level else '')
        target=output/(key+'-full-connected.geojson')
        frame.to_file(target,driver='GeoJSON')
        artifact={'source_name':source,'level':level,'count':len(frame),'path':target.relative_to(ROOT).as_posix(),
            'sha256':digest(target),'source_url':m['source_url'],'source_sha256':sha,
            'source_asset_id':m['source_asset_id'],'feature_id_field':m['feature_id_field'],'membership_method':method}
        publications.append(artifact);frames.append((artifact,frame))
        print(json.dumps({'source':key,'count':len(frame)}),flush=True)
    if apply:
        from backend.analytics.service import engine
        db=engine()
        with db.begin() as c:
            c.execute(text('''CREATE TABLE IF NOT EXISTS reviewed_basin_reference_feature (
                scope_id TEXT NOT NULL,reference_feature_id TEXT NOT NULL,source_name TEXT NOT NULL,
                source_feature_id TEXT NOT NULL,feature_type TEXT NOT NULL,geometry JSONB NOT NULL,
                properties JSONB NOT NULL,source_asset_id TEXT NOT NULL,source_sha256 TEXT NOT NULL,
                boundary_sha256 TEXT NOT NULL,membership_method TEXT NOT NULL,
                PRIMARY KEY(scope_id,reference_feature_id))'''))
            insert=text('''INSERT INTO reviewed_basin_reference_feature
                (scope_id,reference_feature_id,source_name,source_feature_id,feature_type,geometry,properties,
                 source_asset_id,source_sha256,boundary_sha256,membership_method)
                VALUES (:scope_id,:reference_feature_id,:source_name,:source_feature_id,:feature_type,
                    CAST(:geometry AS JSONB),CAST(:properties AS JSONB),:source_asset_id,:source_sha256,
                    :boundary_sha256,:membership_method) ON CONFLICT DO NOTHING''')
            for artifact,frame in frames:
                conflicts=c.execute(text('''SELECT count(*) FROM reviewed_basin_reference_feature
                    WHERE scope_id=:scope AND source_asset_id=:source AND
                    (source_sha256<>:source_sha OR boundary_sha256<>:boundary_sha)'''),
                    {'scope':'ili-balkhash-connected-v1','source':artifact['source_asset_id'],
                     'source_sha':artifact['source_sha256'],'boundary_sha':scope['boundary']['sha256']}).scalar_one()
                if conflicts:
                    raise ValueError('Existing reviewed scope has different source/boundary fingerprints')
                payload=json.loads(frame.to_json())['features'];batch=[]
                for feature in payload:
                    source=artifact['source_name'];props=feature['properties'];identifier=str(props[artifact['feature_id_field']])
                    kind=f"subbasin_l{artifact['level']}" if source=='HydroBASINS' else 'river_reach' if source=='HydroRIVERS' else 'reservoir_polygon' if props.get('Lake_type')==2 else 'lake_polygon'
                    batch.append({'scope_id':'ili-balkhash-connected-v1','reference_feature_id':source+':'+identifier,
                        'source_name':source,'source_feature_id':identifier,'feature_type':kind,
                        'geometry':json.dumps(feature['geometry']),'properties':json.dumps(props),
                        'source_asset_id':artifact['source_asset_id'],'source_sha256':artifact['source_sha256'],
                        'boundary_sha256':scope['boundary']['sha256'],'membership_method':artifact['membership_method']})
                for i in range(0,len(batch),500):c.execute(insert,batch[i:i+500])
        db.dispose()
    report={'scope_id':'ili-balkhash-connected-v1','boundary_sha256':scope['boundary']['sha256'],
        'status':'COMPLETE_ORIGINAL_ARCHIVE_SELECTION','applied':apply,'artifacts':publications,
        'limitations':['HydroRIVERS discharge attributes are reference model estimates, not observations.',
            'Lake polygon intersection does not establish drainage connectivity or canonical identity.',
            'Original geometry is preserved, not clipped; no canonical entity merges or original table updates.']}
    (ROOT/'data/assessment_context/ili-balkhash-full-reference.json').write_text(json.dumps(report,indent=2),encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');main(parser.parse_args().apply)
