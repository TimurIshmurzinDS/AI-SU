"""Exact reviewed station-name selection; bounded source-native decadal requests."""
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def build(plan,controls,*,years=None,codes=None):
    selected=[s for s in plan['stations'] if codes is None or s['station_id'] in codes]
    if codes is not None and {s['station_id']for s in selected}!=set(codes):raise ValueError('Unknown station code')
    names=[];proofs=[]
    for s in selected:
        matches={s['archive_name'],s['map_name']}&set(controls['stn_dc'])
        if len(matches)!=1:raise ValueError('Ambiguous or missing exact source name')
        name=next(iter(matches))
        if name not in names:names.append(name)
        proofs.append(dict(s,decadal_source_name=name))
    for proof in proofs:
        proof['decadal_identity_status']='AMBIGUOUS_SOURCE_NAME_QUARANTINE' if sum(p['decadal_source_name']==proof['decadal_source_name']for p in proofs)>1 else 'EXACT_REVIEWED_SOURCE_NAME_PENDING_ROW_VALIDATION'
    years=years or list(controls['syear_dc'])
    if not set(years)<=set(controls['syear_dc']):raise ValueError('Unsupported source year')
    requests=[]
    for year in years:
        for table in ['dd_2','dd_3','dd_4']:
            requests.append({'id':f'{year}-{table}','tab':'decad_data','table':table,'inputs':{'region_dc':['KZ-ABA','KZ-ALM','KZ-KAR','KZ-ZHA','KZ-ZHE'],'stn_dc':names,'syear_dc':[year],'smonth_dc':list(controls['smonth_dc'])}})
    return {'stations':proofs,'requests':requests,'source_grain':'PROVIDER_DECADAL_AGGREGATES_NOT_DAILY_OR_SUBDAILY','snapshot_cutoff':'SOURCE_RESPONSE_RETRIEVAL_TIME;2026_NOT_ASSUMED_COMPLETE','national_selector_uniqueness':'REQUIRED_AT_ACQUISITION;SELECTOR_MAY_NOT_EXPOSE_HIDDEN_HOMONYMS'}
def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True,type=Path);p.add_argument('--years',nargs='+');p.add_argument('--codes',nargs='+');a=p.parse_args()
    source=ROOT/'output/ecodata-kazhydromet-closure-20261118/climate/subdaily-all42/request-plan.json';controls=ROOT/'output/ecodata-kazhydromet-closure-20261118/climate/decadal/regional-source-controls.json'
    contract=ROOT/'output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/subdaily/recipe-v2/cleaning-contract.json';c=json.loads(contract.read_text(encoding='utf-8'))
    from scripts.basin_analysis_scope import load_analysis_scope
    from shapely.geometry import Point
    scope=load_analysis_scope(ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json');registry={}
    for proof in c['station_identity_proofs']:
        if sha(proof['path'])!=proof['sha256']:raise ValueError('Reviewed identity SHA changed')
        if Path(proof['path']).name=='dwh-station-identity-registry.json':
            for station in json.loads(Path(proof['path']).read_text(encoding='utf-8')):
                if not scope['basin'].covers(Point(station['coordinates'])):raise ValueError('Station outside current scope')
                registry[station['station_id']]=station
    result=build(json.loads(source.read_text(encoding='utf-8')),json.loads(controls.read_text(encoding='utf-8'))['controls'],years=a.years,codes=a.codes)
    for station in result['stations']:station['reviewed_canonical_identity']=registry[station['station_id']]
    result['source_proofs']=[{'path':str(x),'sha256':sha(x)}for x in [source,controls,contract]]+c['station_identity_proofs'];result['scope_id']=scope['scope_id'];result['boundary_sha256']=scope['boundary_sha256']
    a.output.mkdir(parents=True,exist_ok=False)
    with (a.output/'request-plan.json').open('x',encoding='utf-8')as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({'requests':len(result['requests']),'stations':len(result['stations'])}))
if __name__=='__main__':main()
