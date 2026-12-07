"""Form A river ice phases: source column semantics, season and multiple-event cells."""
import re
from .kazhydromet_annual_daily import grouped_lines,parse_cell
VERSION='annual-river-phenology-native-v2'
FIELDS=['autumn_ice_onset','autumn_frazil_onset','autumn_ice_drift_onset','ice_cover_onset','spring_ice_onset','spring_ice_drift_onset','spring_frazil_onset','spring_ice_drift_max_level_date','spring_ice_drift_max_level','ice_end','frazil_jam_onset','frazil_jam_max_level_date','frazil_jam_max_level','frazil_jam_duration','ice_jam_onset','ice_jam_max_level_date','ice_jam_max_level','ice_jam_duration','autumn_frazil_duration','autumn_ice_drift_duration','spring_ice_drift_duration','spring_frazil_duration','ice_cover_duration','all_ice_duration']
FIELDS_B=['ice_onset','ice_onset_level','ice_end','ice_end_level','frazil_total_duration','frazil_single_duration','ice_drift_total_duration','ice_drift_single_duration','ice_cover_duration','all_ice_duration']
FIELDS_C=['ice_onset','ice_onset_level','frazil_onset','frazil_onset_level','frazil_max_level_date','frazil_max_level','frazil_end','frazil_end_level','ice_end','ice_end_level','all_ice_duration','frazil_total_duration','frazil_single_duration','ice_cover_duration','frazil_jam_onset','frazil_jam_max_level_date','frazil_jam_max_level','frazil_jam_duration']
def extract_page(page,year):
    text=page.get_text();lines=grouped_lines(page.get_text('words'))
    if not re.search(r'ТАБЛИЦА\s+1\.9',text[:400],re.I):raise ValueError('NOT_RIVER_PHENOLOGY')
    form=re.search(r'ФОРМА\s+([АAБВB])\b',text[:400],re.I)
    if not form:raise ValueError('NO_RECOGNIZED_FORM')
    form='A'if form[1].upper()in ('А','A')else('B'if form[1].upper()=='Б'else'C')
    fields,ncols={'A':(FIELDS,26),'B':(FIELDS_B,12),'C':(FIELDS_C,21)}[form]
    header=None
    for y,ws in lines:
        nums=[w for w in ws if re.fullmatch(r'\d+',w[4])]
        if [w[4]for w in nums]==list(map(str,range(1,ncols+1))):header=y,nums;break
    if header is None:raise ValueError('NO_EXACT_FORM_COLUMN_HEADER')
    seasons=re.findall(r'((?:19|20)\d{2})\s*[-–]\s*((?:19|20)\d{2})',text)
    if seasons:
        if len(seasons)!=1 or int(seasons[0][1])!=year:raise ValueError('EXPLICIT_SEASON_UNCONFIRMED')
        season='-'.join(seasons[0])
    else:
        if set(re.findall(r'(?<!\d)(?:19|20)\d{2}(?!\d)',text))!={str(year)}:raise ValueError('SOURCE_YEAR_CONFLICT')
        season=None
    hy,cols=header;centers=[(w[0]+w[2])/2 for w in cols[2:]]
    bounds=[centers[0]-(centers[1]-centers[0])/2]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[centers[-1]+(centers[-1]-centers[-2])/2]
    stations=[]
    for y,ws in lines:
        if y<=hy:continue
        prefix=[w for w in ws if(w[0]+w[2])/2<bounds[0]]
        raw=' '.join(w[4]for w in prefix)
        match=re.match(r'^(\d+)\s+(\d{5})\.',raw)
        if match:stations.append((y,match[2]))
    if not stations:raise ValueError('NO_EXPLICIT_PROVIDER_ROWS')
    rows=[]
    for i,(top,code)in enumerate(stations):
        bottom=stations[i+1][0]if i+1<len(stations)else page.rect.height
        ws=[w for y,words in lines if top<=y<bottom for w in words];typed={}
        for n,name in enumerate(fields):
            raw=' '.join(w[4]for w in ws if bounds[n]<=(w[0]+w[2])/2<bounds[n+1])
            date_field=not(name.endswith('_duration')or name.endswith('_level'))
            value={'value':None,'raw_value':raw,'status':'SOURCE_PARTIAL_DATE_OR_SYMBOL','flags':''}if date_field else parse_cell(raw)
            typed[name]={**value,'source_column':n+3,'unit':None if date_field else('cm'if name.endswith('_level')else'day'),'semantic_type':'PARTIAL_DATE_EXPRESSION'if date_field else('SOURCE_REPORTED_EVENT_LEVEL'if name.endswith('_level')else'DURATION')}
        label=' '.join(w[4]for w in ws if(w[0]+w[2])/2<bounds[0])
        rows.append({'station_code':code,'station_label':label,'source_year':year,'source_season':season,'season_status':'EXPLICIT_PRINTED_SEASON'if season else'PUBLICATION_YEAR_ONLY_SEASON_UNRESOLVED','source_table':'1.9','source_form':form,'fields':typed,'date':None,'canonical_entity_id':None,'dwh_eligible':False,'datum_status':'SOURCE_POST_LEVEL_CM_DATUM_NOT_LINKED','multiple_events_policy':'Compound source cells remain raw and nonnumeric; not averaged or flattened.'})
    return rows
