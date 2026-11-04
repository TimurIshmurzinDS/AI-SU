"""Offline immutable plans for bounded national open-water campaigns.

Planning never starts archive jobs or contacts a provider. Output estimates are
not network-transfer estimates or independently validated river areas.
"""
from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path

from .aoi_registry import job_provenance
from .full_extent import plan_full_extent
from .national_registry import ENTITY, SCHEMA as REGISTRY_SCHEMA, build_national_registry
from . import archive_jobs

SCHEMA = 'ai-su-national-open-water-campaign/v1'


def _encoded(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')


def _checksum(value):
    return hashlib.sha256(_encoded(value)).hexdigest()


def _validated_registry(registry):
    if not isinstance(registry,dict) or registry.get('schema') != REGISTRY_SCHEMA:
        raise ValueError('NATIONAL_REGISTRY_SCHEMA_INVALID')
    expected = build_national_registry(registry.get('records'),country_boundary=registry.get('country_boundary'),
                                       version=registry.get('registry_version'))
    if _encoded(expected) != _encoded(registry):
        raise ValueError('NATIONAL_REGISTRY_CHECKSUM_MISMATCH')
    return expected


def _months(first, last):
    cursor, result = first.replace(day=1), []
    while cursor <= last:
        result.append(cursor.strftime('%Y-%m'))
        cursor = date(cursor.year+(cursor.month == 12),cursor.month%12+1,1)
    return result


def plan_campaign(registry: dict, *, entity_ids: list[str], start: str, end: str,
                  max_output_bytes: int = 4_000_000_000, resolution_m: int = 10,
                  tile_pixels: int = 600) -> dict:
    registry = _validated_registry(registry)
    if (not isinstance(entity_ids,list) or not entity_ids
            or any(not isinstance(value,str) or not ENTITY.fullmatch(value) for value in entity_ids)
            or len(set(entity_ids)) != len(entity_ids)):
        raise ValueError('NATIONAL_CAMPAIGN_ENTITY_IDS_INVALID')
    if len(entity_ids) > 3:
        raise ValueError('NATIONAL_CAMPAIGN_OBJECT_LIMIT')
    if (type(max_output_bytes) is not int or not 1 <= max_output_bytes <= 4_000_000_000
            or type(resolution_m) is not int or not 10 <= resolution_m <= 100
            or type(tile_pixels) is not int or not 1 <= tile_pixels <= 1200):
        raise ValueError('NATIONAL_CAMPAIGN_BUDGET_OR_GRID_INVALID')
    try:
        first,last = date.fromisoformat(start),date.fromisoformat(end)
    except (TypeError,ValueError):
        raise ValueError('NATIONAL_CAMPAIGN_PERIOD_INVALID') from None
    if last < first or (last-first).days > 366*5 or last > date.today():
        raise ValueError('NATIONAL_CAMPAIGN_PERIOD_INVALID')
    months, jobs, blockers = _months(first,last), [], set()
    by_id = {row['entity_id']:row for row in registry['records']}
    if any(identity not in by_id for identity in entity_ids):
        raise ValueError('NATIONAL_CAMPAIGN_ENTITY_NOT_REGISTERED')
    for identity in sorted(entity_ids):
        row = by_id[identity]
        suitability = row['resolution_suitability']['status']
        if suitability != 'SUPPORTED_WITH_LIMITATIONS':
            blockers.add('INSUFFICIENT_SPATIAL_RESOLUTION' if suitability == 'INSUFFICIENT_SPATIAL_RESOLUTION'
                         else 'RESOLUTION_SUITABILITY_UNASSESSED')
        analysis_components = [c for c in row['components']
                               if c['geometry_role'] in {'SEARCH_ENVELOPE','ANALYTICAL_BOUNDARY'}]
        if not analysis_components:
            blockers.add('NO_REGISTERED_ANALYSIS_AOI')
        for component in analysis_components:
            policy = component.get('analysis_policy') or {'target_association':'ALL_CLASSIFIED_WATER_WITHIN_AOI'}
            if policy.get('target_association') != 'ALL_CLASSIFIED_WATER_WITHIN_AOI':
                blockers.add('REFERENCE_ASSOCIATION_REQUIRES_EXPLICIT_PLAN_SUPPORT')
            grid = plan_full_extent(component['geometry'],resolution_m=resolution_m,tile_pixels=tile_pixels)
            estimate = len(months)*(sum(t['width']*t['height']*5+1_000_000 for t in grid['tiles'])+500*40_000)
            provenance = job_provenance(component) | {
                'canonical_entity_id':identity, 'registry_schema':registry['schema'],
                'registry_sha256':registry['payload_sha256'],
                'country_boundary_sha256':registry['country_boundary']['geometry_sha256'],
                'resolution_suitability':row['resolution_suitability'],
            }
            jobs.append({'component_id':component['component_id'],'grid':grid,'provenance':provenance,
                         'estimated_output_bytes':estimate,'total_tile_tasks':len(months)*grid['tile_count']})
    # All generated plans/manifests/status files share the same campaign quota.
    # Reserve metadata in addition to archive_jobs' per-tile/month estimates.
    estimate = sum(job['estimated_output_bytes'] for job in jobs)+len(_encoded(jobs))*3+1_000_000
    if estimate > max_output_bytes:
        raise ValueError('NATIONAL_CAMPAIGN_OUTPUT_BUDGET_EXCEEDED')
    result = {
        'schema':SCHEMA,'registry_sha256':registry['payload_sha256'],
        'entity_ids':sorted(entity_ids),'start':start,'end':end,'months':months,'jobs':jobs,
        'max_output_bytes':max_output_bytes,'estimated_output_bytes':estimate,
        'resolution_m':resolution_m,'tile_pixels':tile_pixels,
        'max_tiles_per_run':20,'workers':1,'processing_jobs_started':0,
        'execution_state':'BLOCKED' if blockers else 'PLANNED',
        'execution_blockers':sorted(blockers),'scientific_validation':'COMPUTED_UNVALIDATED',
        'disk_accounting':{
            'scope':'ALL_FILES_UNDER_ISOLATED_CAMPAIGN_ROOT_INCLUDING_METADATA_AND_REFERENCES',
            'estimate_not_a_hard_storage_reservation':True,
            'source_cache':'GDAL_HTTP_RANGE_IN_MEMORY; NO_FULL_BAND_DISK_CACHE',
            'network_transfer_bytes':'UNKNOWN_NOT_INCLUDED_IN_OUTPUT_ESTIMATE',
        },
    }
    return result | {'plan_sha256':_checksum(result)}


def save_campaign(plan: dict, root: Path) -> Path:
    if not isinstance(plan,dict) or plan.get('schema') != SCHEMA:
        raise ValueError('NATIONAL_CAMPAIGN_SCHEMA_INVALID')
    checksum = plan.get('plan_sha256')
    if checksum != _checksum({k:v for k,v in plan.items() if k != 'plan_sha256'}):
        raise ValueError('NATIONAL_CAMPAIGN_CHECKSUM_MISMATCH')
    path = Path(root)/('national-s2-'+checksum[:24])
    target = path/'campaign.json'
    if path.exists():
        if (path.is_symlink() or target.is_symlink() or not target.is_file()
                or _encoded(json.loads(target.read_text(encoding='utf-8'))) != _encoded(plan)):
            raise ValueError('NATIONAL_CAMPAIGN_EXISTING_PLAN_MISMATCH')
        return path
    path.mkdir(parents=True,exist_ok=False)
    with target.open('xb') as stream:
        stream.write(_encoded(plan))
    return path


def _load_campaign(path):
    path = Path(path)
    target = path/'campaign.json'
    if path.is_symlink() or target.is_symlink() or target.stat().st_size > 32_000_000:
        raise ValueError('NATIONAL_CAMPAIGN_FILE_INVALID')
    plan = json.loads(target.read_text(encoding='utf-8'))
    checksum = plan.get('plan_sha256')
    if (plan.get('schema') != SCHEMA
            or checksum != _checksum({k:v for k,v in plan.items() if k != 'plan_sha256'})
            or path.name != 'national-s2-'+checksum[:24]):
        raise ValueError('NATIONAL_CAMPAIGN_CHECKSUM_MISMATCH')
    return plan


def _occupied(path):
    total = 0
    for entry in Path(path).rglob('*'):
        if entry.is_symlink():
            raise ValueError('NATIONAL_CAMPAIGN_SYMLINK_INVALID')
        if entry.is_file(): total += entry.stat().st_size
    return total


def _job_paths(path, plan):
    """Bind each on-disk job to an immutable campaign component, not scope."""
    expected = {j['component_id']:j for j in plan['jobs']}
    found = {}
    for folder in sorted((Path(path)/'jobs').glob('open-s2-*')):
        job = archive_jobs._load(folder/'plan.json')
        component = (job.get('provenance') or {}).get('component_id')
        item = expected.get(component)
        if (item is None or component in found
                or _encoded(job['provenance']) != _encoded(item['provenance'])
                or _encoded(job['grid']) != _encoded(item['grid'])
                or job['start'] != plan['start'] or job['end'] != plan['end']
                or job.get('threshold') != 0 or job.get('minimum_coverage') != .95
                or job.get('max_output_bytes') != plan['max_output_bytes']
                or job.get('max_scenes_per_month') != 500
                or job.get('target_association') != 'ALL_CLASSIFIED_WATER_WITHIN_AOI'
                or job.get('reference_seed') is not None):
            raise ValueError('NATIONAL_CAMPAIGN_JOB_BINDING_MISMATCH')
        found[component] = folder
    return found


def campaign_status(path: Path) -> dict:
    path = Path(path)
    plan = _load_campaign(path)
    jobs = [archive_jobs.job_status(folder) for folder in _job_paths(path,plan).values()]
    state = plan['execution_state']
    if (path/'status.json').exists():
        state = archive_jobs._load(path/'status.json')['state']
    if (path/'cancel.json').exists():
        archive_jobs._load(path/'cancel.json')
        state = 'CANCELLED'
    return {'state':state,'campaign_id':path.name,'plan_sha256':plan['plan_sha256'],
            'jobs':jobs,'completed_tile_tasks':sum(j['completed_tile_tasks'] for j in jobs),
            'total_tile_tasks':sum(j['total_tile_tasks'] for j in plan['jobs']),
            'occupied_output_bytes':_occupied(path),'max_output_bytes':plan['max_output_bytes'],
            'execution_blockers':plan['execution_blockers'],'scientific_validation':'COMPUTED_UNVALIDATED'}


def _status(path, state, plan):
    # A small separate reserve allows recording a quota pause without crossing
    # the overall quota. All data/job writes use the smaller budget below.
    with archive_jobs.output_budget(path,max_bytes=plan['max_output_bytes']):
        archive_jobs._atomic_json(Path(path)/'status.json',{'state':state})
    return campaign_status(path)


def cancel_campaign(path: Path) -> dict:
    path = Path(path)
    plan = _load_campaign(path)
    with archive_jobs.output_budget(path,max_bytes=plan['max_output_bytes']):
        archive_jobs._atomic_json(path/'cancel.json',{'requested':True})
    return campaign_status(path)


def run_campaign(path: Path, *, max_tiles: int = 20, workers: int = 1,
                 archive=None, reader=None, resume_cancelled=False) -> dict:
    path = Path(path)
    plan = _load_campaign(path)
    if (type(max_tiles) is not int or not 1 <= max_tiles <= 20 or type(workers) is not int
            or workers != 1 or type(resume_cancelled) is not bool):
        raise ValueError('NATIONAL_CAMPAIGN_EXECUTION_BUDGET_INVALID')
    with archive_jobs.job_lock(path):
        if plan['execution_blockers']:
            return _status(path,'BLOCKED',plan)
        if (path/'cancel.json').exists():
            archive_jobs._load(path/'cancel.json')
            if not resume_cancelled: return campaign_status(path)
            (path/'cancel.json').unlink()
        data_budget = plan['max_output_bytes']-1_000_000
        if _occupied(path) >= data_budget:
            return _status(path,'PAUSED_DISK_BUDGET',plan)
        executed = 0
        try:
            with archive_jobs.output_budget(path,max_bytes=data_budget):
                existing = _job_paths(path,plan)
                for item in plan['jobs']:
                    if (path/'cancel.json').exists(): return campaign_status(path)
                    folder = existing.get(item['component_id'])
                    if folder is None:
                        folder = archive_jobs.create_job(path/'jobs',geometry=item['grid']['geometry'],
                            start=plan['start'],end=plan['end'],provenance=item['provenance'],
                            resolution_m=plan['resolution_m'],tile_pixels=plan['tile_pixels'],
                            max_output_bytes=plan['max_output_bytes'])
                    while True:
                        before = archive_jobs.job_status(folder)
                        if before['state'] in {'COMPLETE','COMPLETED_WITH_GAPS'}: break
                        if executed >= max_tiles:
                            # Leave the guarded data context before recording state.
                            return _status(path,'PAUSED_BUDGET',plan)
                        if (path/'cancel.json').exists(): return campaign_status(path)
                        kwargs = {'archive':archive,'max_tiles':1,'workers':1}
                        if reader is not None: kwargs['reader'] = reader
                        after = archive_jobs.run_job(folder,**kwargs)
                        delta = after['completed_tile_tasks']-before['completed_tile_tasks']
                        executed += max(0,delta)
                        if after['state'] == 'PAUSED_DISK_BUDGET':
                            return _status(path,'PAUSED_DISK_BUDGET',plan)
                        if delta <= 0 and after['state'] not in {'COMPLETE','COMPLETED_WITH_GAPS'}:
                            return _status(path,after['state'],plan)
            statuses = [archive_jobs.job_status(folder) for folder in _job_paths(path,plan).values()]
            state = 'COMPLETE' if all(s['state']=='COMPLETE' for s in statuses) else 'COMPLETED_WITH_GAPS'
            return _status(path,state,plan)
        except ValueError as exc:
            if 'OUTPUT_BUDGET' in str(exc):
                return _status(path,'PAUSED_DISK_BUDGET',plan)
            _status(path,'FAILED_RESUMABLE',plan)
            raise
        except Exception:
            _status(path,'FAILED_RESUMABLE',plan)
            raise


def publish_campaign(path: Path) -> dict:
    path = Path(path)
    plan = _load_campaign(path)
    with archive_jobs.job_lock(path):
        folders = _job_paths(path,plan)
        if len(folders) != len(plan['jobs']) or plan['execution_blockers'] or (path/'cancel.json').exists():
            raise ValueError('NATIONAL_CAMPAIGN_INCOMPLETE')
        # Verify every existing product before republishing any manifest.
        for folder in folders.values():
            archive_jobs.load_published_result(folder,verify_masks=True)
        with archive_jobs.output_budget(path,max_bytes=plan['max_output_bytes']-1_000_000):
            for folder in folders.values(): archive_jobs.publish_job(folder)
        return campaign_status(path)
