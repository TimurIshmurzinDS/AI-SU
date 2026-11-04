"""Register explicitly reviewed source identities without fuzzy matching or merging.

Defaults to dry-run. Source archives and quoted identity evidence are mandatory.
No facility coordinates, operational telemetry or physical-plant counts inferred.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from sqlalchemy import text

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))


def stable_entity_id(identity_key):
    return 'ent_'+hashlib.sha256(('reviewed-pilot-hpp/v1:'+identity_key).encode()).hexdigest()[:32]


def register_entities(payload,db,*,root=ROOT,apply=False):
    if payload.get('schema_version')!='reviewed-pilot-hpp-entities/v1':raise ValueError('Unsupported identity schema')
    root=Path(root).resolve();rows=[];seen=set()
    for item in payload['entities']:
        if (item['entity_id']!=stable_entity_id(item['identity_key']) or item['entity_id'] in seen
                or item['entity_type']!='hydropower_plant' or item['facility_scope'] not in {'CASCADE_AGGREGATE','INDIVIDUAL_PLANT'}
                or item.get('country_code','KZ') not in {'KZ','CN'}):
            raise ValueError('Invalid reviewed identity')
        seen.add(item['entity_id'])
        if not item['proofs']:raise ValueError('Identity proof required')
        for proof in item['proofs']:
            path=(root/proof['local_path']).resolve()
            if Path(proof['local_path']).is_absolute() or not path.is_relative_to(root):raise ValueError('Invalid source path')
            if urlparse(proof['url']).scheme not in {'http','https'}:raise ValueError('Public source URL required')
            if hashlib.sha256(path.read_bytes()).hexdigest()!=proof['sha256']:raise ValueError('Source checksum mismatch')
            original=' '.join(BeautifulSoup(path.read_bytes(),'html.parser').get_text(' ',strip=True).split())
            if not proof['quote'] or ' '.join(proof['quote'].split()) not in original:raise ValueError('Identity quote not found')
        metadata={'identity_key':item['identity_key'],'facility_scope':item['facility_scope'],
                  'identity_proof':item['proofs'],'scope_evidence':item.get('scope_evidence',[]),
                  'physical_plant_count':None,'coordinates_status':'NOT_INFERRED',
                  'identity_status':'MANUALLY_REVIEWED_PRIMARY_SOURCE'}
        if 'country_code' in item:metadata['country_code']=item['country_code']
        rows.append({'entity_id':item['entity_id'],'entity_type':item['entity_type'],'canonical_name':item['canonical_name'],
                     'normalized_name':item['canonical_name'].casefold(),'metadata':json.dumps(metadata,ensure_ascii=False,sort_keys=True)})
    with db.begin() as c:
        for row in rows:
            old=c.execute(text('SELECT entity_type,canonical_name,metadata FROM dim_entity WHERE entity_id=:entity_id'),row).mappings().first()
            if old:
                old_metadata=json.loads(old['metadata']) if isinstance(old['metadata'],str) else old['metadata']
                if old['entity_type']!=row['entity_type'] or old['canonical_name']!=row['canonical_name'] or old_metadata!=json.loads(row['metadata']):
                    raise ValueError('Existing entity identity conflict')
        if apply:
            metadata_value='CAST(:metadata AS JSONB)' if db.dialect.name=='postgresql' else ':metadata'
            for row in rows:
                c.execute(text('INSERT INTO dim_entity(entity_id,entity_type,canonical_name,normalized_name,metadata) '
                    f'VALUES (:entity_id,:entity_type,:canonical_name,:normalized_name,{metadata_value}) ON CONFLICT(entity_id) DO NOTHING'),row)
    return {'applied':apply,'reviewed_entity_count':len(rows),'entity_ids':[r['entity_id'] for r in rows],
            'physical_plant_count':None,'existing_identities_modified':False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=ROOT/'data/assessment_context/ili_balkhash_reviewed_hpp_entities.json')
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    from backend.analytics.service import engine
    db=engine()
    try:print(json.dumps(register_entities(json.loads(args.source.read_text(encoding='utf-8')),db,apply=args.apply)))
    finally:db.dispose()


if __name__=='__main__':main()
