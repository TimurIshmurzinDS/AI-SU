"""Streaming, source-time-preserving cleaning of reviewed Kazhydromet 3h exports.

No DWH or graph writes. Parquet retains wide source rows; SQLite indexes duplicate
keys on disk. Conflicting whole rows are quarantined, never arbitrarily resolved.
"""
from __future__ import annotations
import argparse, hashlib, json, math, re, sqlite3, sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
PARAMETERS=[dict(code=c,source_header=h,source_unit=u,categorical=cat) for c,h,u,cat in [
 ('temp_3h_air','Температура воздуха, °C','°C',False),
 ('temp_3h_soil','Температура пов. почвы, °C','°C',False),
 ('temp_3h_dew','Температура точки росы, °C','°C',False),
 ('pressure_3h','Парциальное давление, гПа','гПа',False),
 ('humidity_3h','Относительная влажность, %','%',False),
 ('saturation_3h','Дефицит насыщения, гПа','гПа',False),
 ('atm_3h_st','Давление на ур. станции, гПа','гПа',False),
 ('atm_3h_sea','Давление на ур. моря, гПа','гПа',False),
 ('bar_tend','Бар. тенденция, вид кривой',None,True),
 ('bar_tend2','Бар. тенденция, гПа','гПа',False),
 ('visibility_3h','Видимость, шифр',None,True),
 ('amount_o','Облачность общая, баллы','баллы',True),
 ('amount_n','Облачность нижняя, баллы','баллы',True),
 ('form_ci','Форма Ci, Cc, Cs',None,True),('form_ac','Форма Ac, As',None,True),
 ('form_cu','Форма Cu, Cb',None,True),('form_st','Форма St, Sc',None,True),
 ('form_f','Форма Frnb',None,True),('weather_w','Погода WW',None,True),
 ('weather_ww','Погода W1W2',None,True),('wind_dir','Направление ветра, град','град',False),
 ('wind_speed','Скорость ветра, м/с','м/с',False),('rrr','Осадки, мм','мм',False)]]
CELL=pa.struct([('numeric_value',pa.float64()),('category_code',pa.string()),('raw_value',pa.string()),
                ('source_cell_type',pa.string()),('status',pa.string())])
SCHEMA=pa.schema([('row_identity',pa.string()),('station_code',pa.string()),('canonical_entity_id',pa.string()),
 ('source_station_name',pa.string()),('source_date',pa.string()),('source_term_hour',pa.int16()),
 ('time_basis',pa.string()),('source_sha256',pa.string()),('source_sheet',pa.string()),('source_row',pa.int64()),
 ('raw_cells_json',pa.string()),('row_issue',pa.string()),('payload_sha256',pa.string())]+
 [(p['code'],CELL) for p in PARAMETERS])
RANGES={'humidity_3h':(0,100),'wind_dir':(0,360),'pressure_3h':(0,None),
        'atm_3h_st':(0,None),'atm_3h_sea':(0,None),'saturation_3h':(0,None),
        'wind_speed':(0,None),'rrr':(0,None)}

def digest(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def read(path):return json.loads(Path(path).read_text(encoding='utf8'))
def write(path,value):
    path=Path(path)
    if path.exists():raise ValueError('Immutable output already exists: '+str(path))
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')

def raw_value(value):
    if value is None:return None
    if isinstance(value,(date,datetime)):return value.isoformat()
    return str(value)

def clean_cell(value,cell_type,categorical,parameter_code=None):
    raw=raw_value(value)
    result={'numeric_value':None,'category_code':None,'raw_value':raw,'source_cell_type':cell_type,'status':'QUARANTINED_VALUE'}
    if value is None or (isinstance(value,str) and not value.strip()):
        result['status']='MISSING_SOURCE_CELL';return result
    token=str(value).strip()
    if cell_type in ('f','e','b') or isinstance(value,bool):return result
    if categorical:
        if re.fullmatch(r'\d+',token):result.update(category_code=token,status='SOURCE_CATEGORY_CODE_UNVALIDATED')
        elif isinstance(value,(int,float)) and math.isfinite(value) and value>=0 and float(value).is_integer():
            result.update(category_code=str(int(value)),status='SOURCE_CATEGORY_CODE_UNVALIDATED')
    elif re.fullmatch(r'[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?',token):
        number=float(token.replace(',','.'))
        if math.isfinite(number):
            lower,upper=RANGES.get(parameter_code,(None,None))
            if (lower is not None and number<lower) or (upper is not None and number>upper):
                result['status']='QUARANTINED_PHYSICAL_RANGE'
            else:result.update(numeric_value=number,status='SOURCE_NUMERIC_UNVALIDATED')
    return result

def temporal_key(day,term):
    if not isinstance(day,(datetime,date)):raise ValueError('INVALID_SOURCE_DATE')
    if isinstance(day,datetime) and (day.hour or day.minute or day.second or day.microsecond):raise ValueError('NONMIDNIGHT_SOURCE_DATE')
    token=str(term).strip()
    if not re.fullmatch(r'\d{1,2}',token) or int(token) not in range(0,24,3):raise ValueError('INVALID_SOURCE_TERM')
    return day.date().isoformat() if isinstance(day,datetime) else day.isoformat(),int(token)

class Writer:
    def __init__(self,path):
        self.writer=pq.ParquetWriter(path,SCHEMA,compression='zstd');self.rows=[];self.count=0
    def add(self,row):
        self.rows.append(row);self.count+=1
        if len(self.rows)>=2048:self.flush()
    def flush(self):
        if self.rows:self.writer.write_table(pa.Table.from_pylist(self.rows,schema=SCHEMA));self.rows=[]
    def close(self):self.flush();self.writer.close()

def clean_workbook(source,output,station,period):
    source=Path(source);output=Path(output)
    if output.exists():raise ValueError('Immutable station output already exists')
    output.mkdir(parents=True)
    sha=digest(source);db=sqlite3.connect(output/'duplicate-index.sqlite')
    db.execute('CREATE TABLE keys (identity TEXT, payload TEXT, first_row INTEGER, occurrences INTEGER, PRIMARY KEY(identity,payload)) WITHOUT ROWID')
    stage=Writer(output/'typed-source-rows.parquet');book=openpyxl.load_workbook(source,read_only=True,data_only=False)
    counts=Counter();categories={p['code']:Counter() for p in PARAMETERS if p['categorical']};status={p['code']:Counter() for p in PARAMETERS}
    minimum=None;maximum=None;invalid_examples=[]
    try:
        if len(book.worksheets)!=1:raise ValueError('Unexpected workbook sheet count')
        sheet=book.worksheets[0];iterator=sheet.iter_rows()
        headers=[c.value for c in next(iterator)]
        if headers!=['Станция','Дата','Срок']+[p['source_header'] for p in PARAMETERS]:raise ValueError('Source headers differ from reviewed parameter contract')
        for number,cells in enumerate(iterator,2):
            counts['raw_rows']+=1
            values=[c.value for c in cells]
            if len(values)!=26:raise ValueError('Source row column count differs')
            raw=json.dumps([{'type':c.data_type,'value':raw_value(c.value)} for c in cells],ensure_ascii=False,separators=(',',':'))
            payload=hashlib.sha256(raw.encode()).hexdigest();issue=None;day=None;hour=None;identity=None
            try:
                if values[0]!=station['archive_name']:raise ValueError('SOURCE_STATION_NAME_MISMATCH')
                day,hour=temporal_key(values[1],values[2])
                if not period[0]<=day<=period[1]:raise ValueError('OUTSIDE_REQUESTED_PERIOD')
                identity=hashlib.sha256(f"kazhydromet-3h|{station['station_id']}|{day}|{hour}".encode()).hexdigest()
            except ValueError as exc:issue=str(exc)
            row=dict(row_identity=identity,station_code=station['station_id'],canonical_entity_id=station.get('canonical_entity_id'),
                     source_station_name=raw_value(values[0]),source_date=day,source_term_hour=hour,time_basis='UNKNOWN_SOURCE_TIME_BASIS',
                     source_sha256=sha,source_sheet=sheet.title,source_row=number,raw_cells_json=raw,row_issue=issue,payload_sha256=payload)
            for p,cell in zip(PARAMETERS,cells[3:]):
                parsed=clean_cell(cell.value,cell.data_type,p['categorical'],p['code']);row[p['code']]=parsed
                status[p['code']][parsed['status']]+=1
                if parsed['category_code'] is not None:categories[p['code']][parsed['category_code']]+=1
                if parsed['status'].startswith('QUARANTINED_') and len(invalid_examples)<100:
                    invalid_examples.append({'row':number,'parameter':p['code'],'raw':parsed['raw_value'],'cell_type':cell.data_type})
            if identity:
                db.execute('INSERT INTO keys VALUES(?,?,?,1) ON CONFLICT(identity,payload) DO UPDATE SET occurrences=occurrences+1',(identity,payload,number))
                minimum=min(minimum,day) if minimum else day;maximum=max(maximum,day) if maximum else day
            stage.add(row)
    finally:book.close();stage.close();db.commit()
    db.execute('CREATE TABLE classification AS SELECT identity,count(*) variants,min(first_row) first_row,sum(occurrences) occurrences FROM keys GROUP BY identity')
    db.execute('CREATE UNIQUE INDEX classification_key ON classification(identity)');db.commit()
    counts['conflict_keys']=db.execute('SELECT count(*) FROM classification WHERE variants>1').fetchone()[0]
    writers={name:Writer(output/(name+'.parquet')) for name in ['clean','duplicates','quarantine']}
    cell_counts={name:Counter() for name in writers}
    try:
        for batch in pq.ParquetFile(output/'typed-source-rows.parquet').iter_batches(batch_size=2048):
            for row in batch.to_pylist():
                destination='quarantine' if row['row_issue'] else 'clean'
                if row['row_identity']:
                    variants,first=db.execute('SELECT variants,first_row FROM classification WHERE identity=?',(row['row_identity'],)).fetchone()
                    if variants>1:destination='quarantine';row['row_issue']='CONFLICTING_SOURCE_ROWS_SAME_STATION_DATE_TERM'
                    elif row['source_row']!=first:destination='duplicates';row['row_issue']='EXACT_DUPLICATE_SOURCE_ROW'
                for p in PARAMETERS:cell_counts[destination][row[p['code']]['status']]+=1
                writers[destination].add(row)
    finally:
        for w in writers.values():w.close()
        db.close()
    counts.update({name+'_rows':w.count for name,w in writers.items()})
    counts['duplicate_rows']=counts.pop('duplicates_rows')
    assert counts['raw_rows']==counts['clean_rows']+counts['duplicate_rows']+counts['quarantine_rows']
    result={'station_code':station['station_id'],'canonical_entity_id':station.get('canonical_entity_id'),'source_sha256':sha,'source_path':source.as_posix(),
            **counts,'actual_source_date_range':[minimum,maximum],'parameter_status_counts':status,'category_code_counts':categories,
            'cell_status_counts_by_row_partition':cell_counts,
            'quarantined_value_examples':invalid_examples,'artifacts':[{'path':p.as_posix(),'sha256':digest(p),'bytes':p.stat().st_size} for p in output.glob('*.parquet')]}
    write(output/'manifest.json',result);return result

def run(source,output,scope_manifest):
    from shapely.geometry import Point
    from scripts.basin_analysis_scope import load_analysis_scope
    source=Path(source);output=Path(output);scope=load_analysis_scope(scope_manifest);plan=read(source/'request-plan.json')
    if plan['scope_id']!=scope['scope_id'] or plan['scope_manifest_sha256']!=digest(scope_manifest):raise ValueError('Request scope proof mismatch')
    for proof in plan['source_identity_proofs']:
        if digest(ROOT/proof['path'])!=proof['sha256']:raise ValueError('Historical identity request proof changed')
    folders=[ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-climate',ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118/kazhydromet-climate-additions']
    registry={};proofs=[]
    for folder in folders:
        proofpath=folder/'station-provenance-manifest.json';provenance=read(proofpath)
        path=folder/'dwh-station-identity-registry.json'
        proof=next(p for p in provenance['artifacts'] if Path(p['path']).name==path.name)
        if digest(path)!=proof['sha256']:raise ValueError('Canonical station identity proof changed')
        proofs.extend([{'path':path.as_posix(),'sha256':digest(path)},{'path':proofpath.as_posix(),'sha256':digest(proofpath)}])
        for s in read(path):
            if s['station_id'] in registry:raise ValueError('Duplicate canonical provider identity')
            registry[s['station_id']]=s
    codes=[s['station_id'] for s in plan['stations']]
    if len(codes)!=42 or len(set(codes))!=42 or set(codes)!=set(registry):raise ValueError('Expected exactly42 reviewed station codes')
    expected_files={c+'-3h-all.xlsx' for c in codes}
    if {p.name for p in (source/'raw').glob('*.xlsx')}!=expected_files:raise ValueError('Missing or unexpected station export')
    output.mkdir(parents=True,exist_ok=True)
    contract={'schema_version':2,'recipe':'source_time_range_quarantine_v2','source_plan_path':(source/'request-plan.json').as_posix(),
      'source_plan_sha256':digest(source/'request-plan.json'),'script_sha256':digest(__file__),
      'source_parameter_controls':{'path':(source/'parameter-controls.json').as_posix(),'sha256':digest(source/'parameter-controls.json')},
      'physical_ranges_inclusive':{k:list(v) for k,v in RANGES.items()},
      'scope_id':scope['scope_id'],'boundary_sha256':scope['boundary_sha256'],'scope_manifest_sha256':digest(scope_manifest),
      'station_identity_proofs':proofs,'parameters':PARAMETERS,'time_basis':'UNKNOWN_SOURCE_TIME_BASIS',
      'grain':['station_code','source_date','source_term_hour','parameter_code'],
      'loader_contract':{'domain':'meteorology_subdaily_source_time','observation_date':'source_date ONLY; not UTC date',
       'canonical_identity':'namespace + exact provider code + source_date + source_term_hour + parameter code',
       'numeric':'struct.numeric_value only SOURCE_NUMERIC_UNVALIDATED','categorical':'struct.category_code as value_text; never continuous statistic',
       'missing':'explicit source missing status, never zero','quarantine':'Do not load row-quarantine or any struct status starting QUARANTINED_',
       'provenance':'source SHA+sheet+Excel row+parameter column; duplicate lineage remains separate',
       'precipitation':'source amount; accumulation interval unknown, no summation into daily total',
       'timestamp':'Do not construct UTC/local instant until exact source-calendar methodology established'},
      'versions':{'openpyxl':openpyxl.__version__,'pyarrow':pa.__version__},'dwh_or_graph_writes':False}
    contractpath=output/'cleaning-contract.json'
    if contractpath.exists():
        if read(contractpath)!=contract:raise ValueError('Immutable cleaning contract differs')
    else:write(contractpath,contract)
    results=[];raw_proofs=[]
    for station in plan['stations']:
        code=station['station_id'];canonical=registry[code]
        if not scope['basin'].covers(Point(canonical['coordinates'])):raise ValueError('Reviewed station outside current boundary: '+code)
        if canonical['canonical_name']!=station['archive_name']:raise ValueError('Reviewed station name conflict: '+code)
        path=source/'raw'/f'{code}-3h-all.xlsx';proofpath=path.with_suffix('.xlsx.proof.json');proof=read(proofpath)
        if proof['source_url']!='http://ecodata.kz:3838/dm_climat_ru/' or proof['station_id']!=code or proof['type']!='3h' or proof['dates']!=[plan['requested_start'],plan['requested_end']] or proof['parameters']!=[p['code'] for p in PARAMETERS] or proof['sha256']!=digest(path) or proof['bytes']!=path.stat().st_size:raise ValueError('Raw export proof mismatch: '+code)
        raw_proofs.append({'path':path.as_posix(),'sha256':proof['sha256'],'proof_path':proofpath.as_posix(),'proof_sha256':digest(proofpath)})
        destination=output/code;manifest=destination/'manifest.json'
        if manifest.exists():
            result=read(manifest)
            if result['source_sha256']!=proof['sha256']:raise ValueError('Cached cleaned source changed')
            for artifact in result['artifacts']:
                if digest(artifact['path'])!=artifact['sha256']:raise ValueError('Cleaned artifact hash mismatch')
        else:result=clean_workbook(path,destination,{**station,'canonical_entity_id':canonical['canonical_entity_id']},proof['dates'])
        results.append(result);print(json.dumps({'station':code,'index':len(results),'raw_rows':result['raw_rows'],'clean_rows':result['clean_rows'],'quarantine_rows':result['quarantine_rows']}),flush=True)
    cells={partition:Counter() for partition in ['clean','duplicates','quarantine']}
    for result in results:
        for partition,counts in result['cell_status_counts_by_row_partition'].items():cells[partition].update(counts)
    summary={'status':'CLEANED_NO_DWH_OR_GRAPH_WRITES','stations':len(results),'scope_id':scope['scope_id'],
      'raw_source_proofs':raw_proofs,'cell_status_counts_by_row_partition':cells,
      'totals':{key:sum(r.get(key,0) for r in results) for key in ['raw_rows','clean_rows','duplicate_rows','quarantine_rows','conflict_keys']},
      'station_manifests':[{'path':(output/r['station_code']/'manifest.json').as_posix(),'sha256':digest(output/r['station_code']/'manifest.json')} for r in results],
      'contract_sha256':digest(contractpath),'limitations':['Time zone and source calendar remain unresolved; dates and terms preserved separately.','Category dictionaries and physical plausibility not inferred.','Numeric values are parsed source values, not independently quality-validated.']}
    if (output/'manifest.json').exists():
        if read(output/'manifest.json')!=summary:raise ValueError('Final receipt immutable conflict')
    else:write(output/'manifest.json',summary)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/climate/subdaily-all42')
    p.add_argument('--output',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/subdaily/recipe-v2')
    p.add_argument('--scope-manifest',type=Path,default=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json')
    a=p.parse_args();print(json.dumps(run(a.source,a.output,a.scope_manifest)))
