"""Source flood-event table columns, preserving ambiguous date expressions."""
import re
from .kazhydromet_annual_daily import grouped_lines,parse_cell
VERSION='annual-flood-native-v3'
def extract_page(page,year,registry):
    text=page.get_text();lines=grouped_lines(page.get_text('words'))
    if not re.search(r'Сведения\s+о\s+половодье\s+и\s+дождевом\s+паводке',text[:500],re.I):raise ValueError('NOT_FLOOD_EVENT_TABLE')
    header=None
    for y,ws in lines:
        nums=[w for w in ws if re.fullmatch(r'\d+',w[4])]
        if [w[4]for w in nums]==list(map(str,range(1,11))):header=y,nums;break
    if header is None:raise ValueError('NO_EXACT_TEN_COLUMN_HEADER')
    hy,cols=header;before=' '.join(w[4]for y,ws in lines if y<hy for w in ws)
    if set(re.findall(r'(?<!\d)(?:19|20)\d{2}(?!\d)',before))!={str(year)}:raise ValueError('YEAR_CONFLICT')
    if not re.search(r'м\s*3\s*/\s*с',before):raise ValueError('DISCHARGE_UNIT_UNCONFIRMED')
    centers=[(w[0]+w[2])/2 for w in cols];bounds=[0]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[page.rect.width]
    stations=[]
    for y,ws in lines:
        if y<=hy:continue
        label=' '.join(w[4]for w in ws)
        match=re.match(r'^(\d+)\.\s+(?:(\d{5})\.\s+)?(.+)',label)
        if match and re.match(r'(?:р\.|руч|кан|лог|сай)',match[3],re.I):
            proof=registry.get(match[1]);code=match[2]or(proof or{}).get('station_code')
            if not code:raise ValueError('NO_EXACT_STATION_CODE')
            if proof and match[2] and proof['station_code']!=code:raise ValueError('STATION_CODE_CONFLICT')
            stations.append((y,code,label,proof))
    if not stations:raise ValueError('NO_STATION_ROWS')
    result=[]
    for i,(top,code,label,proof)in enumerate(stations):
        bottom=stations[i+1][0]if i+1<len(stations)else page.rect.height
        words=[w for y,ws in lines if top<y<bottom for w in ws]
        cells=[' '.join(w[4]for w in words if bounds[n]<=(w[0]+w[2])/2<bounds[n+1])for n in range(10)]
        if not any(cells):raise ValueError('EMPTY_STATION_GRID')
        if any(re.search(r'\b\d{5}\b|\b(?:р|с|г|руч|лог)\.',c,re.I)for c in cells):raise ValueError('UNRECOGNIZED_STATION_HEADER_INSIDE_GRID')
        if any(parse_cell(cells[n])['status']=='UNPARSED_TOKEN'for n in (3,4,8,9)):raise ValueError('AMBIGUOUS_NUMERIC_EVENT_GRID')
        for offset,event in [(0,'SOURCE_SEASONAL_HIGH_WATER'),(5,'RAIN_FLOOD')]:
            c=cells[offset:offset+5]
            result.append({'station_code':code,'station_label':label,'station_identity_proof':proof,'event_type':event,'source_event_label':'Половодье'if offset==0 else'Дождевой паводок','source_cells':c,'start_date_raw':c[0],'peak_date_raw':c[1],'end_date_raw':c[2],'duration_days':parse_cell(c[3]),'peak_discharge':parse_cell(c[4]),'peak_discharge_unit':'m3/s','date':None,'date_status':'SOURCE_DATE_EXPRESSION_PRESERVED_NO_SYNTHETIC_TIMESTAMP','source_year':year,'measurement_class':'SOURCE_EVENT_MAXIMUM_INSTANTANEOUS_NOT_DAILY_MEAN','canonical_entity_id':None,'dwh_eligible':False,'source_typographic_flags_review_required':True})
    return result
