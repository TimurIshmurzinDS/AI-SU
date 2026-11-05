"""Expose bounded reviewed project identity warnings without local archive paths."""
import json
from pathlib import Path

REVIEW_PATH=Path(__file__).resolve().parents[2]/'data/assessment_context/hpp_identity_conflicts_20261105.json'
MAX_BYTES=256_000


def append_hpp_identity_review(result,entity_id):
    try:
        with REVIEW_PATH.open('rb') as handle:raw=handle.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:raise ValueError('oversize')
        payload=json.loads(raw.decode('utf-8'))
        if payload.get('schema_version')!='reviewed-hpp-identity-conflicts/v1' or not isinstance(payload.get('conflicts'),list):
            raise ValueError('invalid schema')
    except FileNotFoundError:
        return
    except (OSError,ValueError,TypeError,AttributeError):
        gap={'code':'HPP_IDENTITY_REVIEW_UNAVAILABLE','message':'The local project identity review could not be read safely.'}
        if gap not in result.setdefault('gaps',[]):result['gaps'].append(gap)
        return
    for conflict in payload['conflicts']:
        if entity_id not in (conflict.get('original_entity_id'),conflict.get('new_project_entity_id')):continue
        is_original=entity_id==conflict['original_entity_id']
        public={'original_entity_id':conflict['original_entity_id'],'new_project_entity_id':conflict['new_project_entity_id'],
            'original_coordinate_eligible_for_verified_plant_membership':False,
            'original_source_and_database_records_preserved':True,'causal_inference_allowed':False}
        if is_original:
            code='COORDINATE_PROJECT_IDENTITY_CONFLICT'
            message='The attached coordinate describes a separate planned 18.5 MW project, not this 26 MW registry record; it cannot verify this plant location.'
            public.update(status=code,original_registry_capacity_mw=conflict.get('original_registry_capacity_mw'),
                          original_registry_commissioning_year=conflict.get('original_registry_commissioning_year'))
        else:
            code='PLANNED_PROJECT_NOT_VERIFIED_OPERATIONAL'
            message='This is the separate planned 18.5 MW project reported in 2024, with a 2027 commissioning target; current operation is unverified.'
            public.update(status=code,lifecycle_status='PLANNED_AS_REPORTED_2024',planned_operation_year=2027,
                          operational_status_verified=False)
        proof=conflict.get('project_proof') or {}
        refs=[{'source_url':conflict.get('coordinate_source_url'),'sha256':conflict.get('coordinate_source_sha256'),
               'source_locator':'Official project hearing; station coordinates'},
              {'source_url':proof.get('url'),'sha256':proof.get('sha256'),'source_locator':proof.get('locator')}]
        public['source_proofs']=refs
        result['identity_review']=public
        gap={'code':code,'message':message}
        if gap not in result.setdefault('gaps',[]):result['gaps'].append(gap)
        known={s.get('asset_id') for s in result.setdefault('sources',[])}
        for ref in refs:
            sid='hpp-identity-review:'+str(ref['sha256'])
            if ref['source_url'] and ref['sha256'] and sid not in known:
                result['sources'].append({'asset_id':sid,'source_id':sid,**ref,'metadata_origin':'reviewed_hpp_project_identity'})
                known.add(sid)
