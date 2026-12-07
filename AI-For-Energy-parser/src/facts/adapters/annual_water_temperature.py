"""Native table 1.7 source candidates, separate daily/decadal/monthly grains."""
import calendar
import re
from .kazhydromet_annual_daily import grouped_lines, normalized_label, parse_cell

VERSION='annual-water-temperature-native-v4'

def temperature_cell(raw):
    result=parse_cell(raw)
    # Broad review screen for surface water; never infer a missing decimal.
    if result['value'] is not None and not -10<=result['value']<=100:
        result.update(status='REVIEW_SURFACE_WATER_RANGE',review_flags=['HEURISTIC_SURFACE_WATER_OUTSIDE_MINUS10_TO100_C_NOT_PROOF_OF_ERROR'])
    return result

def resolve_identity(label,year,registry):
    years=set(map(int,re.findall(r'\b(?:19|20)\d{2}\b',label)))
    if years and years!={year}:raise ValueError('BLOCK_YEAR_DIFFERS_FROM_BOOK_REQUIRES_REVIEW')
    codes=set(re.findall(r'\b(\d{5})\.',label))
    if len(codes)==1:return next(iter(codes)),{'basis':'EXPLICIT_PROVIDER_CODE','label':label}
    if codes:raise ValueError('AMBIGUOUS_PROVIDER_CODES')
    match=re.fullmatch(r"\s*(\d{1,3})['′ΙI]?\.\s+(.+)",label)
    if not match or match[1] not in registry:raise ValueError('ORDINAL_NOT_IN_SAME_BOOK_REGISTRY')
    proof=registry[match[1]]
    if proof['source_year']!=year:raise ValueError('REGISTRY_YEAR_MISMATCH')
    if normalized_label(match[2])!=normalized_label(proof['station_label']):raise ValueError('EXACT_STATION_LABEL_MISMATCH')
    return proof['station_code'],{'basis':'SAME_PDF_ORDINAL_EXACT_LABEL','registry':proof,'original_header_with_note_markers':label}

def extract_page(page,year,registry):
    words=page.get_text('words');text=page.get_text();lines=grouped_lines(words)
    if not re.search(r'таблица\s+1\.7\b',text[:250],re.I):raise ValueError('NOT_TABLE_1_7')
    if not re.search(r'(?:°|0|\uf0b0)\s*[СC]',text[:350]):raise ValueError('CELSIUS_UNIT_UNCONFIRMED')
    header=None
    for y,ws in lines:
        ns=[w for w in ws if re.fullmatch(r'\d+',w[4])]
        if [w[4] for w in ns]==list(map(str,range(1,13))):header=(y,ns);break
    if not header:raise ValueError('EXACT_MONTH_AXIS_MISSING')
    hy,columns=header;centers=[(w[0]+w[2])/2 for w in columns]
    if min(b-a for a,b in zip(centers,centers[1:]))<10:raise ValueError('AMBIGUOUS_MONTH_AXIS')
    bounds=[centers[0]-(centers[1]-centers[0])/2]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[centers[-1]+(centers[-1]-centers[-2])/2]
    # Printed year can be in page footer; no inferred archive-year substitution.
    if not re.search(r'(?<![\d.,])'+str(year)+r'(?![\d.,])',text):raise ValueError('PRINTED_BOOK_YEAR_MISSING')
    labels=[]
    for y,ws in lines:
        label=' '.join(w[4] for w in ws)
        if re.match(r"^\d{1,3}['′ΙI]?\.",label) and re.search(r'\b(?:р\.|кан|руч)',label,re.I):labels.append((y,label))
    if not labels:raise ValueError('STATION_BLOCK_HEADERS_MISSING')
    results=[];quarantine=[]
    for pos,(sy,label) in enumerate(labels):
        end=labels[pos+1][0] if pos+1<len(labels) else float(page.rect.height)
        block_words=[w for w in words if sy<=w[1]<end]
        native='\n'.join(' '.join(w[4] for w in ws) for y,ws in lines if sy<=y<end)
        try:
            code,proof=resolve_identity(label,year,registry)
            rows=[]
            for y,ws in lines:
                if not max(sy,hy)<y<end:continue
                left=' '.join(w[4] for w in ws if w[2]<bounds[0]).strip()
                if re.fullmatch(r'\d{1,2}|Средн\.',left,re.I):rows.append((y,left))
            daily=[r for r in rows if r[1].isdigit()]
            if [r[1] for r in daily[:31]]==list(map(str,range(1,32))):
                selected=[(y,'daily',int(d))for y,d in daily[:31]]
                trailing=[r for r in rows if r[0]>daily[30][0]]
                if [r[1].casefold() for r in trailing]==['1','2','3','средн.']:
                    selected.extend((y,'monthly' if d.casefold()=='средн.' else 'decadal',None if d.casefold()=='средн.' else int(d))for y,d in trailing)
            elif [r[1] for r in rows]==['1','2','3','Средн.']:
                selected=[(y,'monthly' if d=='Средн.' else 'decadal',None if d=='Средн.' else int(d))for y,d in rows]
            else:raise ValueError('UNSUPPORTED_OR_AMBIGUOUS_ROW_AXIS')
            records=[]
            for y,grain,number in selected:
                for month in range(1,13):
                    cell=sorted([w for w in block_words if abs(w[1]-y)<=2 and bounds[month-1]<=(w[0]+w[2])/2<bounds[month]],key=lambda w:w[0])
                    raw=' '.join(w[4] for w in cell)
                    last=calendar.monthrange(year,month)[1]
                    if grain=='daily' and number>last:
                        if raw:raise ValueError('NONEMPTY_IMPOSSIBLE_DATE')
                        continue
                    start=number if grain=='daily' else (1 if grain=='monthly' else (number-1)*10+1)
                    finish=number if grain=='daily' else (last if grain=='monthly' or number==3 else number*10)
                    records.append({'period_start':f'{year}-{month:02}-{start:02}','period_end':f'{year}-{month:02}-{finish:02}',
                        'temporal_grain':grain,'statistic':'SOURCE_REPORTED_MEAN','cell_bbox':[bounds[month-1],y-2,bounds[month],y+10],**temperature_cell(raw)})
            results.append({'station_code':code,'identity_proof':proof,'source_block_label':label,'native_block_text':native,'records':records})
        except ValueError as exc:quarantine.append({'reason':str(exc),'source_block_label':label,'native_block_text':native})
    return results,quarantine
