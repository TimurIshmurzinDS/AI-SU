"""Acquire public Shiny hydrology history; retain administrative versus drainage scope."""
from __future__ import annotations
import argparse,asyncio,csv,hashlib,json,math,sys,uuid
from collections import Counter
from datetime import date,datetime,timezone
from pathlib import Path
import websockets

ROOT=Path(__file__).resolve().parents[1]
RAW=ROOT/'AI-For-Energy-parser/storage/evidence/kazhydromet_hydro_20261117'
OUT=ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-hydro'
URL='http://ecodata.kz:3838/app_hydro/'

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def read(path):return json.loads(path.read_text(encoding='utf8'))
def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.partial')
    tmp.write_text(json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf8');tmp.replace(path)

def decode_frame(raw):
    if not raw.startswith('a'):return []
    return [json.loads(t.split('|m|',1)[1]) for t in json.loads(raw[1:]) if '|m|' in t]

def decode_columns(columns,code,parameter):
    if not columns:return []
    if len(columns)<3 or len({len(c) for c in columns})!=1:raise ValueError('Unequal source columns')
    rows=[]
    for values in zip(*columns):
        if str(values[0])!=str(code):raise ValueError('Source station mismatch')
        day=date.fromisoformat(values[1]).isoformat();raw=values[2]
        try:value=float(raw) if raw not in (None,'','NA','NaN') else None
        except (ValueError,TypeError):value=None
        if value is not None and not math.isfinite(value):value=None
        rows.append({'station_code':str(code),'date':day,'parameter':parameter,'value':value,
                     'source_value':raw,'source_flag':values[3] if len(values)>3 else None,
                     'unit':'cm' if parameter=='water_level' else 'm3/s',
                     'datum':'local_station_zero' if parameter=='water_level' else None})
    return rows

async def receive(w,expected):
    frames=[];values={};errors={}
    while not expected.issubset(set(values)|set(errors)):
        raw=await asyncio.wait_for(w.recv(),60);frames.append(raw)
        for message in decode_frame(raw):
            values.update(message.get('values',{}));errors.update(message.get('errors',{}))
    return frames,values,errors

async def acquire(registry):
    uri='ws://ecodata.kz:3838/app_hydro/__sockjs__/123/'+uuid.uuid4().hex+'/websocket'
    async with websockets.connect(uri,origin='http://ecodata.kz:3838',proxy=None,max_size=32*1024*1024,open_timeout=20) as w:
        await w.recv();await w.send(json.dumps(['0|o|']))
        data={'basin_1':'BALHASH-ALAKOL','basin_2':'BALHASH-ALAKOL','basin_3':'BALHASH-ALAKOL',
              'dates_1:shiny.date':['1994-01-01','2024-12-31'],'dates_2:shiny.date':['1994-01-01','2024-12-31']}
        for name in ['table_1','table_2','moreControl_1','moreControl_2']:data['.clientdata_output_'+name+'_hidden']=False
        for index,row in enumerate(registry):
            code=str(row[4]);path=RAW/'station-history'/f'{code}.json'
            if path.exists():continue
            request={'method':'init' if not hasattr(acquire,'initialized') else 'update','data':dict(data,site_1=code,site_2=code) if not hasattr(acquire,'initialized') else {'site_1':code,'site_2':code}}
            await w.send(json.dumps(['0|m|'+json.dumps(request)]));acquire.initialized=True
            frames,values,errors=await receive(w,{'table_1','table_2'})
            save(path,{'source_url':URL,'retrieved_at':datetime.now(timezone.utc).isoformat(),'request':request,'station_code':code,'frames':frames,'errors':errors})
            counts={name:len(v.get('x',{}).get('data',[[]])[0]) for name,v in values.items() if name.startswith('table') and v}
            print(json.dumps({'station':code,'index':index+1,'of':len(registry),'rows':counts}),flush=True)

def normalize(registry):
    scopepath=ROOT/'data/assessment_context/ili-balkhash-full-scope.json';scope=read(scopepath)
    members={m['entity_id']:m for m in scope['canonical_members']};codes={};identities={}
    entities=ROOT/'AI-For-Energy-parser/storage/canonical/entities.jsonl'
    for line in entities.open(encoding='utf8'):
        entity=json.loads(line);code=entity.get('metadata',{}).get('post_code')
        if entity.get('entity_type')=='hydrological_station' and code:
            if str(code) in identities and identities[str(code)]!=entity['entity_id']:raise ValueError('Ambiguous provider station code')
            identities[str(code)]=entity['entity_id']
            if entity['entity_id'] in members:codes[str(code)]=members[entity['entity_id']]
    OUT.mkdir(parents=True,exist_ok=True);stations=[];allcounts=Counter();incounts=Counter();validcounts=Counter();connectedvalid=Counter();dates=[];sources=[];missing=[]
    fields=['station_code','date','parameter','value','source_value','source_flag','unit','datum','scope_status','canonical_entity_id','raw_response_sha256']
    with (OUT/'observations.csv').open('w',newline='',encoding='utf8') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for row in registry:
            code=str(row[4]);member=codes.get(code);status='REVIEWED_CONNECTED_DRAINAGE' if member else 'ADMINISTRATIVE_BASIN_MEMBERSHIP_ONLY_UNRESOLVED'
            station={'station_code':code,'source_basin':row[0],'water_object':row[1],'water_object_code':str(row[2]),'station_name':row[3],
                     'scope_status':status,'canonical_entity_id':identities.get(code),'identity_match_method':'EXACT_UNIQUE_PROVIDER_POST_CODE' if code in identities else None,'series':{}}
            path=RAW/'station-history'/f'{code}.json'
            if not path.exists():missing.append(code);stations.append(station);continue
            digest=sha(path);raw=read(path);values={};errors={}
            for frame in raw['frames']:
                for message in decode_frame(frame):values.update(message.get('values',{}));errors.update(message.get('errors',{}))
            sources.append({'station_code':code,'path':path.relative_to(ROOT).as_posix(),'sha256':digest,'source_url':URL})
            for table,parameter in [('table_1','water_level'),('table_2','discharge')]:
                widget=values.get(table) or {};records=decode_columns(widget.get('x',{}).get('data',[]),code,parameter)
                station['series'][parameter]={'rows':len(records),'first_date':min((r['date'] for r in records),default=None),'last_date':max((r['date'] for r in records),default=None),'source_error':errors.get(table)}
                for record in records:
                    record.update(scope_status=status,canonical_entity_id=station['canonical_entity_id'],raw_response_sha256=digest)
                    writer.writerow(record);allcounts[parameter]+=1;dates.append(record['date'])
                    if record['value'] is not None:validcounts[parameter]+=1
                    if member:
                        incounts[parameter]+=1
                        if record['value'] is not None:connectedvalid[parameter]+=1
            stations.append(station)
    features=[]
    for station in stations:
        member=codes.get(station['station_code']);evidence=member.get('evidence',{}) if member else {}
        if evidence.get('longitude') is not None and evidence.get('latitude') is not None:
            features.append({'type':'Feature','geometry':{'type':'Point','coordinates':[evidence['longitude'],evidence['latitude']]},'properties':dict(station,coordinate_provenance=evidence)})
    save(OUT/'stations.json',stations);save(OUT/'stations.geojson',{'type':'FeatureCollection','features':features})
    manifest={'schema_version':'kazhydromet-public-hydro-history/v1','generated_at':datetime.now(timezone.utc).isoformat(),'source_url':URL,
              'status':'COMPLETE_PUBLISHED_ADMINISTRATIVE_STATION_REQUESTS' if not missing else 'PARTIAL_ACQUISITION',
              'boundary_sha256':scope['boundary']['sha256'],'requested_period':['1994-01-01','2024-12-31'],
              'actual_period':[min(dates),max(dates)] if dates else [],'registry_stations':len(registry),'acquired_station_responses':len(sources),
              'reviewed_connected_station_codes':sum(s['scope_status']=='REVIEWED_CONNECTED_DRAINAGE' for s in stations),
              'stations_with_source_coordinates':len(features),'administrative_observation_counts':dict(allcounts),'connected_observation_counts':dict(incounts),
              'administrative_nonnull_observation_counts':dict(validcounts),'connected_nonnull_observation_counts':dict(connectedvalid),
              'unique_canonical_station_code_matches':sum(s['canonical_entity_id'] is not None for s in stations),
              'stations_without_any_published_records':[s['station_code'] for s in stations if s['series'] and not any(v['rows'] for v in s['series'].values())],
              'missing_station_requests':missing,'raw_sources':sources,'registry_source':{'path':(RAW/'table_3-probe.json').relative_to(ROOT).as_posix(),'sha256':sha(RAW/'table_3-probe.json')},
              'provenance_inputs':[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'role':role} for p,role in [(scopepath,'reviewed_drainage_membership'),(entities,'unique_canonical_provider_codes'),(RAW/'app_hydro.html','public_archive_units_and_methodology'),(RAW/'database_hydro.html','new_database_login_gate')]],
              'artifacts':[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'role':role} for p,role in [(OUT/'observations.csv','historical_observation_rows'),(OUT/'stations.json','all_station_outcome_ledger'),(OUT/'stations.geojson','reviewed_connected_station_geometry')]],
              'limitations':['Administrative BALHASH-ALAKOL includes separate drainages; only exact reviewed canonical station-code memberships count as connected basin.','Unmatched station histories remain explicitly unresolved rather than assigned by name.','Water levels are centimetres above local station zero, not absolute altitude.','Daily discharge is hydrologically processed source data, not necessarily an independently gauged flow each day.','Source flags retained; absent or nonnumeric values remain null; no temporal gap filling.','China-side gauges are not supplied by this Kazakhstan archive.','New meteo.kazhydromet.kz/database_hydro requires registration; no authenticated data was accessed.']}
    save(OUT/'manifest.json',manifest);print(json.dumps({k:v for k,v in manifest.items() if k not in ['raw_sources','artifacts','limitations']}),flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--acquire',action='store_true');args=parser.parse_args()
    registry=read(RAW/'table_3-probe.json')['data']
    if args.acquire:asyncio.run(acquire(registry))
    normalize(registry)

if __name__=='__main__':main()
