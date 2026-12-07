"""Lake ice phases with source season and unresolved partial dates retained."""
import re
from .kazhydromet_annual_daily import grouped_lines,parse_cell,normalized_label
VERSION='annual-lake-phenology-native-v2'
def extract_page(page,year,registry):
    text=page.get_text();lines=grouped_lines(page.get_text('words'))
    heading=re.search(r'Таблица\s+(2\.(?:8|10))\b',text[:400],re.I)
    if not heading or 'Ледовые явления'not in text[:500]:raise ValueError('NOT_LAKE_PHENOLOGY_TABLE')
    header=None
    for y,ws in lines:
        nums=[w for w in ws if re.fullmatch(r'\d+',w[4])]
        if [w[4]for w in nums]==list(map(str,range(1,11))):header=y,nums;break
    grid_basis='PRINTED_TEN_COLUMN_NUMBERS'
    if header is None:
        first_station=next((y for y,ws in lines if re.match(r'^[ОO0]?\d+[IІ]?\.\s*(?:оз\.|вдхр)',' '.join(w[4]for w in ws),re.I)),None)
        if first_station is not None:
            for y,ws in lines:
                if y>first_station and len(ws)==10 and all(re.fullmatch(r'(?:\d+(?:\.\d+)?|нб|[-–—])',w[4],re.I)for w in ws):
                    header=first_station-1,ws;grid_basis='TEN_ALIGNED_SOURCE_VALUE_COLUMNS_WITH_PRINTED_SEMANTIC_HEADER';break
    if header is None:raise ValueError('UNNUMBERED_OR_UNSUPPORTED_GRID')
    hy,cols=header;before=' '.join(w[4]for y,ws in lines if y<hy for w in ws)
    seasons=re.findall(r'((?:19|20)\d{2})\s*[-–]\s*((?:19|20)\d{2})',before)
    if seasons:
        if len(seasons)!=1 or int(seasons[0][1])!=year:raise ValueError('EXPLICIT_SEASON_UNCONFIRMED')
        season='-'.join(seasons[0])
    else:
        if set(re.findall(r'(?<!\d)(?:19|20)\d{2}(?!\d)',before))!={str(year)}:raise ValueError('SOURCE_YEAR_UNCONFIRMED')
        season=None
    centers=[(w[0]+w[2])/2 for w in cols];bounds=[0]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[page.rect.width]
    stations=[]
    for y,ws in lines:
        if y<=hy:continue
        line=' '.join(w[4]for w in ws);m=re.match(r'^[ОO0]?(\d+)[IІ]?\.\s*(.+)',line)
        if m and re.match(r'(?:оз\.|вдхр)',m[2],re.I):
            proof=registry.get(str(int(m[1])))
            if not proof:raise ValueError('NO_SAME_BOOK_STATION_IDENTITY')
            identity_exact=normalized_label(m[2])==normalized_label(proof['station_label'])
            stations.append((y,line,proof,identity_exact))
    if not stations:raise ValueError('NO_STATION_ROWS')
    rows=[]
    for i,(top,label,proof,identity_exact)in enumerate(stations):
        bottom=stations[i+1][0]if i+1<len(stations)else page.rect.height
        words=[w for y,ws in lines if top<y<bottom for w in ws]
        cells=[' '.join(w[4]for w in words if bounds[n]<=(w[0]+w[2])/2<bounds[n+1])for n in range(10)]
        if any(parse_cell(cells[n])['status']=='UNPARSED_TOKEN'for n in [2,3,7,8,9]):raise ValueError('AMBIGUOUS_DURATION_GRID')
        rows.append({'source_table':heading[1],'station_code':proof['station_code']if identity_exact else None,'source_registry_candidate_code':proof['station_code'],'source_identity_status':'EXACT_SAME_BOOK_CODE_AND_LABEL'if identity_exact else'SOURCE_LABEL_REVIEW_REQUIRED','station_identity_proof':proof,'station_label':label,'source_year':year,'source_season':season,'grid_basis':grid_basis,'grid_column_centers':centers,'source_cells':cells,'ice_formation_date_raw':cells[0],'ice_cover_start_date_raw':cells[1],'autumn_ice_duration_days':parse_cell(cells[2]),'ice_cover_duration_days':parse_cell(cells[3]),'ice_breakup_start_date_raw':cells[4],'ice_cover_end_date_raw':cells[5],'ice_free_date_raw':cells[6],'spring_ice_duration_days':parse_cell(cells[7]),'all_ice_duration_days':parse_cell(cells[8]),'ice_free_duration_days':parse_cell(cells[9]),'duration_unit':'day','date':None,'date_status':'SOURCE_PARTIAL_DATES_NO_INVENTED_DATE','season_status':'EXPLICIT_PRINTED_SEASON'if season else'PUBLICATION_YEAR_ONLY_SEASON_UNRESOLVED','canonical_entity_id':None,'dwh_eligible':False})
    return rows
