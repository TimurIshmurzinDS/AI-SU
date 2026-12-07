"""Read-only exact comparison of original and optimized basin observation SQL."""
import ast
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sqlalchemy import bindparam,text

OLD='''SELECT parameter_id,unit,count(*) AS records,
 count(DISTINCT entity_id) AS entities,min(observation_date) AS first_date,max(observation_date) AS last_date
 FROM fact_observation WHERE entity_id IN :ids GROUP BY parameter_id,unit ORDER BY parameter_id,unit LIMIT :limit'''


def production_sql():
    source=ROOT/'backend/analytics/basin_coverage.py'
    tree=ast.parse(source.read_text(encoding='utf8'))
    for node in ast.walk(tree):
        if isinstance(node,ast.Call) and len(node.args)>=2 and isinstance(node.args[0],ast.Constant) and node.args[0].value=='basin_observations':
            return ast.literal_eval(node.args[1])
    raise ValueError('Cannot locate production aggregation')


def main():
    from backend.analytics.service import engine
    source=ROOT/'backend/analytics/basin_coverage.py';new=production_sql();db=engine();timings=[];results={}
    boundary=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf8'))['boundary']['sha256']
    try:
        with db.connect().execution_options(isolation_level='REPEATABLE READ') as connection:
            connection.execute(text('SET TRANSACTION READ ONLY'))
            connection.execute(text("SET LOCAL statement_timeout='120000ms'"))
            ids=list(connection.execute(text('SELECT entity_id FROM bridge_basin_scope_entity WHERE scope_id=:scope AND boundary_sha256=:sha ORDER BY entity_id'),{'scope':'ili-balkhash-connected-v1','sha':boundary}).scalars())
            if not ids:raise ValueError('Empty reviewed membership')
            for name,sql in [('old',OLD),('new',new),('new',new),('old',OLD)]:
                started=time.perf_counter()
                rows=[dict(r)for r in connection.execute(text(sql).bindparams(bindparam('ids',expanding=True)),{'ids':ids,'limit':100000}).mappings()]
                timings.append({'query':name,'seconds':round(time.perf_counter()-started,6),'groups':len(rows)})
                if name in results and results[name]!=rows:raise ValueError('Results changed within consistent snapshot')
                results[name]=rows
            if results['old']!=results['new']:raise ValueError('Aggregation results differ')
            if not all(type(r['records'])is int and type(r['entities'])is int for r in results['new']):raise ValueError('Integer API count types changed')
            plan=connection.execute(text('EXPLAIN (FORMAT JSON) '+new).bindparams(bindparam('ids',expanding=True)),{'ids':ids,'limit':201}).scalar_one()
            connection.rollback()
    finally:db.dispose()
    result={'status':'EXACTLY_EQUIVALENT','read_only':True,'consistent_snapshot':'REPEATABLE READ',
        'membership_count':len(ids),'boundary_sha256':boundary,'group_count':len(results['new']),
        'total_observation_rows':sum(r['records']for r in results['new']),
        'integer_count_types_preserved':True,'timings':timings,
        'timing_limitations':'One local idle-database comparison; order old/new/new/old reduces but does not eliminate cache effects. Not a concurrency or worst-case latency guarantee.',
        'production_file_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'old_sql_sha256':hashlib.sha256(OLD.encode()).hexdigest(),'new_sql_sha256':hashlib.sha256(new.encode()).hexdigest(),
        'new_plan':plan,'exact_rows':results['new']}
    folder=ROOT/'output/basin-coverage/continuation-20261118/query-performance';folder.mkdir(parents=True,exist_ok=True)
    (folder/'basin-observations.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf8')
    print(json.dumps({k:v for k,v in result.items()if k not in ('new_plan','exact_rows')}))


if __name__=='__main__':main()
