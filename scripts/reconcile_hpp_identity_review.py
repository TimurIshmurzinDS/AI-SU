"""Reconcile reviewed scope identities without changing source or database records."""
import argparse
from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
import re

from bs4 import BeautifulSoup
from shapely.geometry import Point,shape
from shapely.ops import unary_union

ROOT=Path(__file__).resolve().parents[1]
CONFLICT='data/assessment_context/hpp_identity_conflicts_20261105.json'
ENTITIES='output/assessment-evidence/kora-planned-project-entities-20261105.json'
FACTS='output/assessment-evidence/kora-planned-project-facts-20261105.json'


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()


def archived_text(proof,root):
    path=(root/proof['local_path']).resolve()
    if not path.is_relative_to(root) or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=proof['sha256']:
        raise ValueError('Identity source archive checksum/path mismatch')
    if path.suffix.lower()=='.pdf':
        import pymupdf
        with pymupdf.open(path) as doc:raw=' '.join(page.get_text() for page in doc)
    else:raw=BeautifulSoup(path.read_bytes(),'html.parser').get_text(' ',strip=True)
    return ' '.join(raw.split())


def reconcile_scope(publication,conflicts,entities,facts,boundary,*,root=ROOT):
    root=Path(root).resolve();boundary=Path(boundary).resolve()
    if not boundary.is_relative_to(root) or hashlib.sha256(boundary.read_bytes()).hexdigest()!=publication['boundary']['sha256']:
        raise ValueError('Reviewed boundary checksum mismatch')
    geometry=json.loads(boundary.read_text(encoding='utf-8'))
    polygon=unary_union([shape(f['geometry']) for f in geometry['features']]) if geometry['type']=='FeatureCollection' else shape(geometry.get('geometry',geometry))
    if conflicts.get('schema_version')!='reviewed-hpp-identity-conflicts/v1':raise ValueError('Invalid identity review schema')
    sources={s['source_id']:s for s in facts['sources']}
    texts={sid:archived_text(s,root) for sid,s in sources.items()}
    by_sha={s['sha256']:texts[sid] for sid,s in sources.items()}
    result=copy.deepcopy(publication);members={m['entity_id']:m for m in result['canonical_members']}
    exclusions={m['entity_id']:m for m in result.setdefault('exclusions',{}).setdefault('canonical_entities',[])}
    reviewed=[]
    for conflict in conflicts['conflicts']:
        old,new=conflict['original_entity_id'],conflict['new_project_entity_id']
        if old==new:raise ValueError('Different project identities required')
        candidates=[e for e in entities['entities'] if e['entity_id']==new]
        if len(candidates)!=1:raise ValueError('Unique reviewed project identity required')
        entity=candidates[0]
        for proof in entity['proofs']:
            if ' '.join(proof['quote'].split()) not in archived_text(proof,root):raise ValueError('Identity quote missing')
        original=conflict.get('original_coordinate_archive')
        if original:archived_text(original,root)
        project=conflict['project_proof'];document=by_sha.get(project['sha256'])
        if not document or not any(s['sha256']==project['sha256'] and s['url']==project['url'] for s in sources.values()):raise ValueError('Project screening proof missing')
        quote=' '.join(conflict.get('coordinate_quote','').split())
        if not quote or quote not in document:raise ValueError('Exact screening coordinate quote missing')
        dms=re.findall(r'(\d+)°\s*(\d+)\s*[\'′]\s*(\d+(?:\.\d+)?)\s*["″]',quote)
        if len(dms)!=2:raise ValueError('Two explicit DMS coordinates required')
        latitude,longitude=[float(d)+float(m)/60+float(s)/3600 for d,m,s in dms]
        coordinate=conflict['offending_coordinate']
        if abs(latitude-coordinate['latitude'])>1e-9 or abs(longitude-coordinate['longitude'])>1e-9:
            raise ValueError('Source coordinate conversion mismatch')
        if not polygon.covers(Point(longitude,latitude)):raise ValueError('Planned project outside verified drainage')
        scope=entity['scope_evidence'][0]
        if scope.get('planned_operation_year')!=2027 or abs(scope['latitude']-latitude)>1e-9 or abs(scope['longitude']-longitude)>1e-9:
            raise ValueError('Project scope identity mismatch')
        numeric=[f for f in facts['facts'] if f['entity_id']==new]
        if not numeric or not any(f['metric']=='installed_capacity_mw' and f['value_numeric']==18.5 for f in numeric):raise ValueError('Project18.5MW design evidence required')
        for fact in numeric:
            q=' '.join(fact.get('metadata',{}).get('quoted_value_locator','').split())
            if fact['temporal_basis']!='DESIGN_PARAMETER' or not q or q not in texts.get(fact['source_id'],''):
                raise ValueError('Design fact source/basis mismatch')
        rejected=members.pop(old,None)
        previous=exclusions.get(old,{})
        exclusions[old]={'entity_id':old,'entity_type':'hydropower_plant','reason':'COORDINATE_PROJECT_IDENTITY_CONFLICT',
            'new_project_entity_id':new,'rejected_membership':rejected or previous.get('rejected_membership'),
            'original_source_and_database_records_preserved':True}
        members[new]={'entity_id':new,'entity_type':'hydropower_plant','canonical_name':entity['canonical_name'],
            'facility_scope':'INDIVIDUAL_PLANT','lifecycle_status':'PLANNED_AS_REPORTED_2024','planned_operation_year':2027,
            'reference_layer_only':False,'country':'Kazakhstan','membership_basis':'REVIEWED_PROJECT_SOURCE_COORDINATE_IN_CONNECTED_DRAINAGE',
            'evidence':{'longitude':longitude,'latitude':latitude,'boundary_sha256':publication['boundary']['sha256'],
                'coordinate_basis':'EXACT_SCREENING_PROJECT_DMS','source_proofs':[{'url':project['url'],'sha256':project['sha256'],
                'locator':project['locator'],'quote':quote}]},
            'limitation':'Planned project as reported2024;2027 target is not verified commissioning. Not equivalent to26MW registry operator record.'}
        exclusions.pop(new,None)
        reviewed.append({'original_entity_id':old,'new_project_entity_id':new,'status':'COORDINATE_PROJECT_IDENTITY_CONFLICT',
                         'original_coordinate_eligible_for_verified_plant_membership':False,'project_proof':project})
    result['canonical_members']=sorted(members.values(),key=lambda m:m['entity_id'])
    result['exclusions']['canonical_entities']=sorted(exclusions.values(),key=lambda m:m['entity_id'])
    result['canonical_member_counts']=dict(Counter(m['entity_type'] for m in result['canonical_members']))
    result['identity_review']={'schema_version':'hpp-scope-identity-review/v1','conflicts':reviewed,
        'input_sha256':{'conflicts':digest(conflicts),'entities':digest(entities),'facts':digest(facts)},
        'original_source_and_database_records_modified':False,'physical_operating_plant_count_asserted':False}
    return result


def apply_local_review(publication,root=ROOT):
    root=Path(root)
    paths=[root/p for p in (CONFLICT,ENTITIES,FACTS)]
    if not paths[0].exists():return publication
    if not all(p.exists() for p in paths):raise ValueError('Identity review inputs missing; refusing publication')
    payloads=[json.loads(p.read_text(encoding='utf-8')) for p in paths]
    return reconcile_scope(publication,*payloads,root/publication['boundary']['path'],root=root)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    target=ROOT/'data/assessment_context/ili-balkhash-full-scope.json'
    before=json.loads(target.read_text(encoding='utf-8'));after=apply_local_review(before)
    audit={'applied':args.apply,'before_sha256':digest(before),'after_sha256':digest(after),
           'canonical_member_counts':after['canonical_member_counts'],'identity_review':after['identity_review']}
    if args.apply:target.write_text(json.dumps(after,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (ROOT/'output/assessment-evidence/hpp-identity-reconciliation-20261105.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'applied':args.apply,'canonical_member_counts':after['canonical_member_counts']}))
