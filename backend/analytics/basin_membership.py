"""Resolve the full connected basin independently of the legacy Kazakhstan bridge."""
import json
from sqlalchemy import inspect,text
from sqlalchemy.exc import SQLAlchemyError

SCOPE_ID='ili-balkhash-connected-v1'

def resolve_scope(engine,archive,*,scope_id=SCOPE_ID):
    from .basin_scope import config
    config(scope_id)
    owned=engine is None
    if owned:
        from .service import engine as create_engine
        engine=create_engine()
    try:
        with engine.connect() as c:
            if not inspect(c).has_table('bridge_basin_scope_entity'):
                return {**archive,'membership_storage_origin':'REVIEWED_ARCHIVE_FALLBACK'}
            rows=c.execute(text('''SELECT b.entity_id,b.membership_basis,b.evidence,b.metadata,
                e.entity_type,e.canonical_name FROM bridge_basin_scope_entity b
                JOIN dim_entity e ON e.entity_id=b.entity_id
                WHERE b.scope_id=:scope AND b.boundary_sha256=:sha ORDER BY b.entity_id'''),
                {'scope':scope_id,'sha':archive.get('boundary',{}).get('sha256')}).mappings().all()
        members=[]
        for row in rows:
            metadata=json.loads(row['metadata']) if isinstance(row['metadata'],str) else row['metadata']
            evidence=json.loads(row['evidence']) if isinstance(row['evidence'],str) else row['evidence']
            members.append({**metadata,'entity_id':row['entity_id'],'entity_type':row['entity_type'],
                'canonical_name':row['canonical_name'],'membership_basis':row['membership_basis'],'evidence':evidence})
        return {**archive,'canonical_members':members,'membership_storage_origin':
            'DWH_REVIEWED_MEMBERSHIP' if members else 'DWH_BOUNDARY_MISMATCH_OR_EMPTY'}
    except SQLAlchemyError:
        return {**archive,'membership_storage_origin':'REVIEWED_ARCHIVE_FALLBACK_DWH_UNAVAILABLE'}
    finally:
        if owned:engine.dispose()
