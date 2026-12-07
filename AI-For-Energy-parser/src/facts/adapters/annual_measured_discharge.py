"""Native annual table 1.4, separate spot measurements; no inferred daily means."""
from datetime import date, time
import re
from .kazhydromet_annual_daily import grouped_lines, normalized_label, parse_cell

VERSION='annual-measured-discharge-v2'
FIELDS={4:('water_level','cm'),5:('discharge','m3/s'),6:('cross_section_area','m2'),
        7:('mean_velocity','m/s'),8:('maximum_velocity','m/s'),9:('river_width','m'),
        10:('mean_depth','m'),11:('maximum_depth','m'),12:('water_surface_slope','per_mille'),
        15:('dead_space_area','m2'),16:('submerged_frazil_area','m2'),17:('bridge_support_area','m2')}


def decode_row(cells,year):
    if len(cells)!=18:raise ValueError('NOT_18_COLUMNS')
    if not re.fullmatch(r'\d+[А-Яа-яA-Za-z]?',cells[0]):raise ValueError('MEASUREMENT_ID_INVALID')
    m=re.fullmatch(r'(\d{1,2})\.(\d{2})(?:\s+(\d{1,2}):(\d{2}))?',cells[1])
    if not m:raise ValueError('MEASUREMENT_DATE_UNPARSED')
    try:
        day=date(year,int(m[2]),int(m[1])).isoformat()
        clock=time(int(m[3]),int(m[4])).isoformat(timespec='minutes') if m[3] else None
    except ValueError as e:raise ValueError('MEASUREMENT_CALENDAR_INVALID') from e
    measurements={name:{**parse_cell(cells[i]),'unit':unit,'source_column':i+1} for i,(name,unit) in FIELDS.items()}
    return {'measurement_number':cells[0],'date':day,'time':clock,'timezone':'UNKNOWN_SOURCE_CLOCK',
            'temporal_basis':'SPOT_DISCHARGE_MEASUREMENT','raw_cells':cells,
            'cross_section_location':cells[2],'measurement_conditions':cells[3],
            'measurement_method':cells[13],'calculation_method_or_transition_coefficient':cells[14],
            'water_level_datum':'SOURCE_LOCAL_GAUGE_ZERO','measurements':measurements}


def extract_page(page,year,registry):
    words=page.get_text('words');lines=grouped_lines(words);text=page.get_text()
    if not re.search(r'таблица\s*\.?\s*1\.4\b',text,re.I):raise ValueError('NOT_TABLE_1_4')
    headers=[(y,ws) for y,ws in lines if [w[4] for w in ws]==[str(i) for i in range(1,19)]]
    if len(headers)!=1:raise ValueError('NO_UNIQUE_18_COLUMN_AXIS')
    hy,axis=headers[0];before='\n'.join(' '.join(w[4] for w in ws)for y,ws in lines if y<hy)
    years=set(map(int,re.findall(r'(?<![\d.,])(?:19|20)\d{2}(?![\d.,])',before)))
    if years!={year}:raise ValueError('YEAR_CONFLICT_OR_MISSING')
    compact=re.sub(r'\s+','',before).lower()
    for term in ('измеренныерасходы','м/с','кв.м','глубина','ширина','промил'):
        if term not in compact:raise ValueError('COLUMN_SEMANTICS_UNCONFIRMED:'+term)
    centers=[(w[0]+w[2])/2 for w in axis]
    if min(b-a for a,b in zip(centers,centers[1:]))<8:raise ValueError('OVERLAPPING_COLUMN_AXIS')
    bounds=[centers[0]-(centers[1]-centers[0])/2]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[page.rect.width]
    column_headers=[' '.join(w[4] for w in words if w[1]<hy and bounds[i]<=(w[0]+w[2])/2<bounds[i+1]).lower() for i in range(18)]
    for i,term in ((1,'дата'),(3,'состояние'),(4,'уровень'),(5,'расход'),(6,'площадь'),(9,'ширина'),(12,'уклон'),(13,'измерения'),(14,'метод')):
        if term not in column_headers[i]:raise ValueError('FIELD_ORDER_UNCONFIRMED:'+str(i+1))
    qheader=re.sub(r'\s+','',column_headers[5])
    if not any(unit in qheader for unit in ('куб.м/с','м3/с','м³/с')):raise ValueError('CUBIC_DISCHARGE_UNIT_UNCONFIRMED')
    station=None;identity=None;records=[];rejected=[];station_headers=[]
    for y,ws in lines:
        if y<=hy:continue
        line=' '.join(w[4] for w in ws)
        explicit=re.match(r'^\s*(\d{1,3})\.\s*(\d{5})\.\s*(.+)',line)
        ordinal=re.match(r'^\s*(\d{1,3})\.\s+([^\d].+)',line)
        if explicit:
            station=explicit[2];identity={'basis':'EXPLICIT_PROVIDER_CODE','native_header':line}
            station_headers.append(identity);continue
        if ordinal:
            evidence=registry.get(ordinal[1]);station=None;identity=None
            if evidence and normalized_label(ordinal[2])==normalized_label(evidence['station_label']):
                station=evidence['station_code'];identity={'basis':'SAME_BOOK_ORDINAL_EXACT_LABEL','evidence':evidence,'native_header':line}
            station_headers.append({'native_header':line,'matched':station});continue
        cells=[' '.join(w[4] for w in ws if bounds[i]<=(w[0]+w[2])/2<bounds[i+1]) for i in range(18)]
        # Non-row notes retained in page text; every row-shaped ID is accounted for.
        if not re.fullmatch(r'\d+[А-Яа-яA-Za-z]?',cells[0]):continue
        if not cells[1] and all(not c for c in cells[2:]):continue # printed page number
        try:
            if station is None:raise ValueError('STATION_UNRESOLVED_ON_PAGE')
            r=decode_row(cells,year)
            q,a,v=[r['measurements'][k]['value'] for k in ('discharge','cross_section_area','mean_velocity')]
            r['review_flags']=[]
            if None not in (q,a,v):
                r['discharge_area_velocity_difference']=q-a*v
                # Review flag only: rounded published measurements are never corrected.
                if abs(q-a*v)>max(0.05,abs(q)*0.1):r['review_flags'].append('Q_AREA_VELOCITY_DIFFERENCE_OVER_10_PERCENT_OR_0_05_M3S')
            records.append({**r,'station_code':station,'station_identity_proof':identity,
                            'row_y':y,'column_bounds':bounds,'native_row_text':line})
        except ValueError as e:rejected.append({'reason':str(e),'raw_cells':cells,'row_y':y,'native_row_text':line})
    return {'records':records,'rejected':rejected,'header_text':before,'station_headers':station_headers,'native_page_text':text}
