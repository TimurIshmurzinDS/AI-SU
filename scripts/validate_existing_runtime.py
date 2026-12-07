"""Adopt an already populated local DWH after read-only schema and service checks.

Does not run migrations, restore snapshots, seed observations or alter GraphDB.
The deployment record is written only after all checks pass.
"""
import hashlib,json,os
from datetime import datetime,timezone
from pathlib import Path
from sqlalchemy import create_engine,inspect,text
from scripts.container_runtime import prepare_storage

REQUIRED_DWH={
 'dim_entity':{'entity_id','entity_type','canonical_name','metadata'},
 'dim_parameter':{'parameter_id','parameter_name','canonical_unit'},
 'dim_source':{'source_id','source_name'},
 'dim_document':{'asset_id','source_id','sha256','source_url'},
 'fact_observation':{'canonical_fact_id','entity_id','parameter_id','observation_date','value_numeric','canonical_metadata'},
 'fact_provenance':{'canonical_fact_id','asset_id','source_id'},
 'reviewed_basin_reference_feature':{'scope_id','reference_feature_id','boundary_sha256'},
 'fact_basin_geoai_context':{'scope_id','reference_feature_id','asset_id','metric'},
 'vw_hpp_hydrology_source_overlap':{'identified_source_count','canonical_fact_ids','resolution_status'},
}

def validate_schema(engine,required):
    inspector=inspect(engine);available=set(inspector.get_table_names())|set(inspector.get_view_names())
    for table,columns in required.items():
        if table not in available:raise ValueError('Existing runtime missing table/view: '+table)
        actual={c['name'] for c in inspector.get_columns(table)}
        if not columns<=actual:raise ValueError('Existing runtime missing columns: '+table+' '+','.join(sorted(columns-actual)))
    return sorted(required)

def validate_legacy_zones(connection):
    zones=connection.execute(text("SELECT count(*) FROM reviewed_basin_reference_feature WHERE feature_type='subbasin_l7' AND scope_id=:scope"),
                             {'scope':'ili-balkhash-connected-v1'}).scalar_one()
    if zones!=193:raise ValueError('Expected preserved connected publication with 193 L7 zones')
    return zones


def validate_active_scope(connection):
    from backend.analytics.basin_scope import load_scope,KAZAKHSTAN_SCOPE
    scope=load_scope(KAZAKHSTAN_SCOPE)
    rows=connection.execute(text("SELECT boundary_sha256,count(*) AS n FROM reviewed_basin_reference_feature WHERE scope_id=:scope AND feature_type IN ('subbasin_l7','management_residual') GROUP BY boundary_sha256"),
                            {'scope':KAZAKHSTAN_SCOPE}).mappings().all()
    if len(rows)!=1 or rows[0]['boundary_sha256']!=scope['boundary']['sha256'] or rows[0]['n']!=scope['zones']['count']:
        raise ValueError('Active Kazakhstan analytical scope differs from reviewed geometry')
    return {'scope_id':KAZAKHSTAN_SCOPE,'analysis_zones':rows[0]['n'],'boundary_sha256':scope['boundary']['sha256']}


def main():
    from backend.database.migrate import Base
    from backend.database.deployment_state import SCHEMA_VERSION,write_deployment_state,state_path
    import requests
    app=create_engine(os.environ['DATABASE_URL'],connect_args={'connect_timeout':8});dwh=create_engine(os.environ['DWH_DATABASE_URL'],connect_args={'connect_timeout':8})
    try:
        app_tables=validate_schema(app,{t.name:set(c.name for c in t.columns) for t in Base.metadata.tables.values()})
        dwh_tables=validate_schema(dwh,REQUIRED_DWH)
        with dwh.connect() as c:
            facts=c.execute(text('select count(*) from fact_observation')).scalar_one()
            if facts<=0:raise ValueError('Expected populated existing DWH')
            zones=validate_legacy_zones(c)
            active_scope=validate_active_scope(c)
        graph=os.environ['GRAPHDB_URL'].rstrip('/')
        response=requests.get(graph+'/rest/repositories',timeout=10);response.raise_for_status()
        if not any(r['id']==os.environ.get('GRAPHDB_REPOSITORY','hydro-kg') for r in response.json()):raise ValueError('Existing ontology repository missing')
        root=Path(os.environ.get('AI_SU_DATA_ROOT','/var/lib/ai-su'));prepare_storage(root)
        previous=state_path(root)
        if previous.is_file():
            content=previous.read_bytes();backup=root/('deployment-state.before-'+hashlib.sha256(content).hexdigest()[:12]+'.json')
            if not backup.exists():backup.write_bytes(content)
        report={'status':'ready','schema_version':SCHEMA_VERSION,'action':'verified_existing_runtime','verification_basis':'READ_ONLY_SCHEMA_POPULATED_DWH_AND_EXISTING_GRAPH_REPOSITORY','app_tables':app_tables,'dwh_tables':dwh_tables,'observations':facts,'subbasins_l7':zones,'graph_repository_verified':True,'completed_at':datetime.now(timezone.utc).isoformat(),'database_mutations':False,'graph_mutations':False}
        report['active_scope']=active_scope
        write_deployment_state(root,report);print(json.dumps(report))
    finally:app.dispose();dwh.dispose()

if __name__=='__main__':main()
