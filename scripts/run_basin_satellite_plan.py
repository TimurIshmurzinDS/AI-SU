"""Execute bounded source-reviewed waterbody requests, without fabricating identity."""
from __future__ import annotations
import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.eo import archive_jobs
from scripts.build_basin_satellite_plan import geometry_hash
from scripts.build_basin_satellite_plan import TO_AREA
from shapely.geometry import shape
from shapely.ops import transform


def prepare_jobs(payload,root):
    rows=payload.get('jobs',[])
    if not rows or len(rows)>24 or len({r['request_id'] for r in rows})!=len(rows):
        raise ValueError('Distinct bounded satellite requests required')
    # Validate the entire batch before creating any job directories.
    for row in rows:
        first,last=date.fromisoformat(row['period_start']),date.fromisoformat(row['period_end'])
        aoi=shape(row['aoi_geometry'])
        actual_area=transform(TO_AREA,aoi).area/1e6
        if (first.strftime('%Y-%m')!=last.strftime('%Y-%m') or last<first
                or not 0<row['aoi_area_km2']<=2500
                or abs(actual_area-row['aoi_area_km2'])>max(1e-6,actual_area*1e-8)
                or not aoi.covers(shape(row['source_geometry']))
                or geometry_hash(row['aoi_geometry'])!=row['aoi_geometry_sha256']
                or geometry_hash(row['source_geometry'])!=row['source_geometry_sha256']
                or row['reference_object_id']!='hydrolakes:'+row['source_feature_id']):
            raise ValueError('Invalid satellite request geometry, period or identity')
    paths=[]
    for row in rows:
        provenance={k:row.get(k) for k in ('request_id','reference_object_id','source_feature_id',
            'source_file_sha256','source_geometry_sha256','source_path','source_url','canonical_entity_id',
            'entity_crosswalk_status','entity_crosswalk_evidence','country','flags','buffer_m','buffer_crs')}
        provenance.update(source=row['source_url'],scope='REVIEWED_BASIN_WATERBODY',
            component_id=row['request_id'].rsplit('-',2)[0]+'-500m-v1',geometry_role='SEARCH_ENVELOPE',
            identity_semantics='Reference waterbody; canonical attachment requires an exact stable-source-ID bridge')
        paths.append(archive_jobs.create_job(root,geometry=row['aoi_geometry'],start=row['period_start'],
            end=row['period_end'],provenance=provenance,max_output_bytes=2_000_000_000,
            max_scenes_per_month=150,resolution_m=30,tile_pixels=600,
            target_association='CONNECTED_TO_REFERENCE_SEED',reference_seed={
                'component_id':row['reference_object_id'],'geometry':row['source_geometry'],
                'geometry_sha256':row['source_geometry_sha256']}))
    return paths


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,default=ROOT/'data/assessment_context/ili_balkhash_satellite_plan.json')
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--workers',type=int,default=3)
    parser.add_argument('--cache-sources',action='store_true',help='Use bounded full-COG cache for slow remote range reads')
    args=parser.parse_args()
    raw=args.plan.read_bytes()
    paths=prepare_jobs(json.loads(raw),ROOT/'AI-For-Energy-parser/storage/eo/full_extent')
    report=[]
    for path in paths:
        print(json.dumps({'job':path.name,'stage':'processing' if args.execute else 'planned'}),flush=True)
        if args.execute:
            parameters={}
            if args.cache_sources:
                from scripts.cached_basin_reader import reader_with_cache
                parameters['reader']=reader_with_cache(ROOT/'AI-For-Energy-parser/storage/evidence/s2_cog_sources')
            status=archive_jobs.run_job_resilient(path,max_tiles=100,workers=args.workers,outage_retries=1,
                outage_backoff_seconds=20,retry_failed_scenes=True,**parameters)
            if status['state'] in {'COMPLETE','COMPLETED_WITH_GAPS'}:
                archive_jobs.publish_job(path)
        else:status=archive_jobs.job_status(path)
        report.append({'job_id':path.name,'path':str(path.relative_to(ROOT)),
            'state':status['state'],'status':status})
        print(json.dumps({'job':path.name,'state':status['state']}),flush=True)
    target=ROOT/'output/basin-coverage'/('satellite-execution-'+args.plan.stem+'.json')
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps({'source_plan_sha256':hashlib.sha256(raw).hexdigest(),
        'jobs':report},indent=2),encoding='utf-8')


if __name__=='__main__':main()
