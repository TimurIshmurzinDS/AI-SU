"""Immutable additive import of mask-verified basin waterbody composites; dry run by default."""
from __future__ import annotations
import argparse
import calendar
from datetime import date
import hashlib
import json
from pathlib import Path
import sys
from sqlalchemy import inspect,text
from shapely.geometry import shape
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.eo import archive_jobs
from scripts.build_basin_satellite_plan import geometry_hash,verified_crosswalk
SCOPE='ili-balkhash-connected-v1'


def unpack(value):return json.loads(value) if isinstance(value,str) else value
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def encoded(value):return json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False)


def verified_selected_sources(proofs,inventory):
    """Bind positive-pixel lineage to the exact archived STAC metadata bytes."""
    selected=[]
    if len({p['scene_id'] for p in proofs})!=len(proofs):raise ValueError('Duplicate scene identity')
    for proof in proofs:
        if proof['scene_id'] not in inventory:raise ValueError('Composite source absent from catalogue')
        pixels=proof.get('selected_pixels',0)
        if isinstance(pixels,bool) or not isinstance(pixels,int) or pixels<0:raise ValueError('Invalid selected pixel count')
        if not pixels:continue
        scene=inventory[proof['scene_id']]
        raw=scene.get('raw_metadata')
        if not isinstance(raw,dict):raise ValueError('Selected scene raw metadata required')
        checksum=hashlib.sha256(json.dumps(raw,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
        if checksum!=scene.get('metadata_sha256') or checksum!=proof.get('metadata_sha256'):
            raise ValueError('Selected scene metadata checksum mismatch')
        collection=raw.get('collection');identifier=raw.get('id')
        expected_url=f'https://earth-search.aws.element84.com/v1/collections/{collection}/items/{identifier}'
        if (collection not in {'sentinel-2-l2a','sentinel-2-c1-l2a'}
                or identifier!=proof['scene_id'] or scene.get('scene_id')!=identifier
                or scene.get('source_url')!=expected_url or scene.get('provider')!='earth_search_open'
                or not (raw.get('properties') or {}).get('datetime')
                or scene.get('acquisition_datetime')!=raw['properties']['datetime']):
            raise ValueError('Selected scene public identity differs from archived metadata')
        selected.append({**{k:scene.get(k) for k in ('scene_id','source_url','provider','acquisition_datetime')},
                         'selected_pixels':pixels,'metadata_sha256':checksum})
    return selected


def validate_reference(c,provenance,geometry):
    identifier=str(provenance['source_feature_id']);ref='HydroLAKES:'+identifier
    if provenance.get('reference_object_id')!='hydrolakes:'+identifier:raise ValueError('Reference feature identity mismatch')
    row=c.execute(text('''SELECT * FROM reviewed_basin_reference_feature WHERE scope_id=:scope
        AND reference_feature_id=:ref AND source_name='HydroLAKES' AND source_feature_id=:id'''),
        {'scope':SCOPE,'ref':ref,'id':identifier}).mappings().one_or_none()
    if row is None:raise ValueError('Reference feature absent from reviewed basin scope')
    expected=provenance.get('source_geometry_sha256')
    if geometry_hash(geometry)!=expected or geometry_hash(unpack(row['geometry']))!=expected:
        raise ValueError('Source geometry checksum mismatch')
    entity=provenance.get('canonical_entity_id')
    if entity is not None:
        bridge=c.execute(text('''SELECT subject_id,predicate,object_id,evidence_json,edge_sha256
            FROM bridge_reviewed_basin_topology WHERE scope_id=:scope AND subject_id=:entity
            AND predicate='SOURCE_ID_HAS_REFERENCE_GEOMETRY' AND object_id=:ref'''),
            {'scope':SCOPE,'entity':entity,'ref':ref}).mappings().one_or_none()
        bridge=dict(bridge) if bridge else None
        if bridge:bridge['evidence_json']=unpack(bridge['evidence_json'])
        if (not verified_crosswalk(bridge,entity,identifier,row['boundary_sha256'])
                or bridge['evidence_json'].get('source_sha256')!=row['source_sha256']):
            raise ValueError('Exact canonical stable-source-ID bridge required')
        supplied=provenance.get('entity_crosswalk_evidence') or {}
        if supplied.get('edge_sha256')!=bridge['edge_sha256']:raise ValueError('Canonical bridge proof changed')
        if not c.execute(text('SELECT entity_id FROM dim_entity WHERE entity_id=:id'),{'id':entity}).first():raise ValueError('Canonical entity missing')
    return dict(row)


def store_rows(rows,db,*,apply=False):
    if not rows or len({(r['job_id'],r['month']) for r in rows})!=len(rows):raise ValueError('Distinct published months required')
    pending=[]
    with db.begin() as c:
        exists=inspect(c).has_table('reviewed_basin_satellite_month')
        for row in rows:
            old=c.execute(text('SELECT * FROM reviewed_basin_satellite_month WHERE job_id=:job_id AND month=:month'),row).mappings().one_or_none() if exists else None
            if old is not None and dict(old)!=row:raise ValueError('Published basin satellite month is immutable')
            if old is None:pending.append(row)
        if apply:
            c.execute(text('''CREATE TABLE IF NOT EXISTS reviewed_basin_satellite_month (
                scope_id TEXT NOT NULL,reference_feature_id TEXT NOT NULL,job_id TEXT NOT NULL,month TEXT NOT NULL,
                canonical_entity_id TEXT REFERENCES dim_entity(entity_id),metadata_json TEXT NOT NULL,
                PRIMARY KEY(job_id,month))'''))
            if pending:c.execute(text('''INSERT INTO reviewed_basin_satellite_month
                (scope_id,reference_feature_id,job_id,month,canonical_entity_id,metadata_json)
                VALUES (:scope_id,:reference_feature_id,:job_id,:month,:canonical_entity_id,:metadata_json)'''),pending)
            c.execute(text('CREATE INDEX IF NOT EXISTS idx_basin_satellite_entity ON reviewed_basin_satellite_month(canonical_entity_id,month)'))
    return {'applied':apply,'months':len(rows),'inserted':len(pending) if apply else 0,'original_tables_modified':False}


def ingest_archive(paths,db,*,apply=False,root=ROOT):
    rows=[]
    for item in paths:
        path=Path(item).resolve();result=archive_jobs.load_published_result(path,verify_masks=True)
        plan=archive_jobs._load(path/'plan.json');p=plan['provenance'];seed=plan.get('reference_seed') or {}
        if (p.get('scope')!='REVIEWED_BASIN_WATERBODY' or result.get('state') not in {'COMPLETE','COMPLETED_WITH_GAPS'}
                or result.get('job_id')!=path.name or result.get('geometry_sha256')!=plan['grid']['geometry_sha256']
                or seed.get('geometry_sha256')!=p.get('source_geometry_sha256')
                or seed.get('component_id')!=p.get('reference_object_id')):raise ValueError('Invalid published basin job identity')
        if (plan.get('target_association')!='CONNECTED_TO_REFERENCE_SEED'
                or not shape(plan['grid']['geometry']).covers(shape(seed['geometry']))):
            raise ValueError('Reference seed must be contained in the connected-association AOI')
        source=(Path(root)/p['source_path']).resolve()
        if not source.is_relative_to(Path(root).resolve()) or not source.is_file() or sha(source)!=p['source_file_sha256']:raise ValueError('Source geometry file checksum/path mismatch')
        with db.connect() as c:reference=validate_reference(c,p,seed['geometry'])
        for month in result['monthly']:
            name=month['month'];year,number=map(int,name.split('-'))
            first=max(date(year,number,1),date.fromisoformat(plan['start']))
            last=min(date(year,number,calendar.monthrange(year,number)[1]),date.fromisoformat(plan['end']))
            if first>last or name not in plan['months']:raise ValueError('Month outside source plan')
            catalogue_path=path/'months'/name/'catalogue.json';catalogue=archive_jobs._load(catalogue_path)
            inventory={s['scene_id']:s for s in catalogue['scenes']}
            proofs=month.get('sources',[])
            if len(inventory)!=len(catalogue['scenes']) or len({s['scene_id'] for s in proofs})!=len(proofs):raise ValueError('Duplicate scene identity')
            selected=verified_selected_sources(proofs,inventory)
            metadata={'published_month':month,'selected_sources':selected,'catalogue_scene_count':len(inventory),
                'period_start':first.isoformat(),'period_end':last.isoformat(),'plan_sha256':sha(path/'plan.json'),
                'result_sha256':sha(path/'result.json'),'publication_sha256':sha(path/'publication.json'),
                'catalogue_sha256':sha(catalogue_path),'source_geometry_sha256':p['source_geometry_sha256'],
                'source_file_sha256':p['source_file_sha256'],'source_asset_id':reference.get('source_asset_id'),
                'reference_source_sha256':reference['source_sha256'],'boundary_sha256':reference['boundary_sha256'],
                'crosswalk_proof':p.get('entity_crosswalk_evidence'),'scientific_validation':'COMPUTED_UNVALIDATED',
                'spatial_semantics':'REFERENCE_SEED_CONNECTED_WATER_WITHIN_BUFFERED_AOI',
                'temporal_semantics':'TIME_WINDOW_COMPOSITE_NOT_SINGLE_DATE','method_version':result.get('method_version')}
            rows.append({'scope_id':SCOPE,'reference_feature_id':reference['reference_feature_id'],'job_id':path.name,
                'month':name,'canonical_entity_id':p.get('canonical_entity_id'),'metadata_json':encoded(metadata)})
    return store_rows(rows,db,apply=apply)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('job_paths',nargs='+',type=Path);parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    from backend.analytics.service import engine
    db=engine()
    try:print(encoded(ingest_archive(args.job_paths,db,apply=args.apply)))
    finally:db.dispose()
