"""Strict native PDF annual daily grids; source-qualified staging, no DWH writes."""
import calendar
import re

VERSION='kazhydromet-annual-native-daily-v3'

def normalized_label(label):
    # Typography only: no aliases, transliteration, token deletion, or fuzzy names.
    return re.sub(r'[\W_]+','',label.casefold())

def extract_ordinal_registry(doc,archive_year,source_sha256):
    found={};ambiguous=set()
    for index,page in enumerate(doc):
        text=page.get_text()
        if not re.search(r'Таблица\s+1\.1\s*[.\-–]',text[:250],re.I):continue
        entries=list(re.finditer(r'^\s*(\d{1,3})\.\s+([^\d\n][^\n]*)',text,re.M))
        if not entries:continue
        header=text[:entries[0].start()]
        if set(re.findall(r'\b(?:19|20)\d{2}\b',header))!={str(archive_year)}:continue
        for pos,entry in enumerate(entries):
            block=text[entry.end():entries[pos+1].start()if pos+1<len(entries)else len(text)]
            pairs=list(re.finditer(r'(?<!\d)(\d{8,9})\s+(\d{5})(?!\d)',block))
            if len(pairs)!=1:continue
            pair=pairs[0];ordinal=entry[1]
            label=' '.join((entry[2]+' '+block[:pair.start()]).split())
            evidence={'ordinal':ordinal,'station_code':pair[2],'station_label':label,
                      'waterbody_source_code':pair[1],'source_page':index+1,'source_table':'1.1',
                      'source_year':archive_year,'source_sha256':source_sha256,
                      'native_registry_entry':text[entry.start():entry.end()]+block}
            if ordinal in found:ambiguous.add(ordinal)
            else:found[ordinal]=evidence
    return {key:value for key,value in found.items()if key not in ambiguous}

def parse_cell(raw):
    text=' '.join(raw.split())
    base={'raw_value':raw,'value':None,'flags':''}
    if not text or text in {'-','–','—'}:return base|{'status':'SOURCE_MISSING_OR_REJECTED' if text else 'BLANK_CELL'}
    if text.lower()=='нб':return base|{'status':'SOURCE_SYMBOL_UNINTERPRETED','flags':text}
    # A suffix may be a source hydrological/ice/extreme marker, never a second number.
    match=re.fullmatch(r'([+-]?\d+(?:[.,]\d+)?)([^\d.,/]*?)',text)
    if not match:return base|{'status':'UNPARSED_TOKEN'}
    return base|{'value':float(match[1].replace(',','.')),'flags':match[2].strip(),'status':'NUMERIC_WITH_SOURCE_FLAGS' if match[2].strip() else 'NUMERIC'}

def grouped_lines(words,tolerance=1.5):
    rows=[]
    for word in sorted(words,key=lambda w:(w[1],w[0])):
        row=next((r for r in reversed(rows[-4:]) if abs(r[0]-word[1])<=tolerance),None)
        if row is None:rows.append([word[1],[word]])
        else:row[1].append(word)
    return [(y,sorted(ws,key=lambda w:w[0]))for y,ws in rows]

def extract_page(page,archive_year,*,ordinal_registry=None):
    words=page.get_text('words');lines=grouped_lines(words)
    text=page.get_text();heading=re.search(r'ТАБЛИЦА\s+(1\.[23])(?:[а-яa-z])?(?:\b|\.)',text,re.I)
    if not heading:raise ValueError('NOT_SUPPORTED_DAILY_TABLE')
    kind=heading[1];parameter,unit=('water_level','cm')if kind=='1.2'else('discharge','m3/s')
    header=None
    for y,ws in lines:
        numerals=[w for w in ws if re.fullmatch(r'\d+',w[4])]
        if [w[4]for w in numerals]==[str(i)for i in range(1,13)]:header=(y,numerals);break
    if header is None:raise ValueError('NO_EXACT_12_MONTH_HEADER')
    hy,columns=header;centers=[(w[0]+w[2])/2 for w in columns]
    if min(b-a for a,b in zip(centers,centers[1:]))<10:raise ValueError('AMBIGUOUS_MONTH_COLUMNS')
    before='\n'.join(' '.join(w[4]for w in ws)for y,ws in lines if y<hy)
    # Decimal gauge-zero elevations (e.g. 2041.89 m) are not years.
    years=set(map(int,re.findall(r'(?<![\d.,])(?:19|20)\d{2}(?![\d.,])',before)))
    if years!={archive_year}:raise ValueError('YEAR_CONFLICT_OR_MISSING:'+','.join(map(str,sorted(years))))
    codes=set(re.findall(r'\b(\d{5})\.',before))
    identity_basis='EXPLICIT_PROVIDER_CODE_IN_DAILY_HEADER';identity_proof=None
    if len(codes)!=1:
        if codes or not ordinal_registry:raise ValueError('STATION_CODE_AMBIGUOUS_OR_MISSING')
        ordinal_lines=[re.fullmatch(r'\s*(\d{1,3})\.(?:\s*\d)?\s+(.+)',line)for line in before.splitlines()]
        ordinal_lines=[match for match in ordinal_lines if match]
        if len(ordinal_lines)!=1:raise ValueError('ORDINAL_HEADER_AMBIGUOUS_OR_MISSING')
        match=ordinal_lines[0];identity_proof=ordinal_registry.get(match[1])
        if not identity_proof:raise ValueError('ORDINAL_NOT_IN_SAME_BOOK_REGISTRY')
        if identity_proof['source_year']!=archive_year:raise ValueError('ORDINAL_REGISTRY_YEAR_MISMATCH')
        if normalized_label(match[2])!=normalized_label(identity_proof['station_label']):raise ValueError('ORDINAL_STATION_LABEL_MISMATCH')
        codes={identity_proof['station_code']};identity_basis='SAME_PDF_TABLE_1_1_ORDINAL_AND_EXACT_LABEL'
    # Require explicit header units; datum is retained verbatim, never converted.
    if kind=='1.2' and not re.search(r'\bСМ\b',before,re.I):raise ValueError('UNIT_UNCONFIRMED')
    if kind=='1.3' and not re.search(r'(?:М/С|М3/С|М³/С|М3 /С)',before,re.I):raise ValueError('UNIT_UNCONFIRMED')
    bounds=[centers[0]-(centers[1]-centers[0])/2]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[centers[-1]+(centers[-1]-centers[-2])/2]
    anchors=[]
    for y,ws in lines:
        if y<=hy:continue
        candidates=[w for w in ws if w[2]<bounds[0] and re.fullmatch(r'\d{1,2}',w[4])]
        if candidates and int(candidates[0][4])==len(anchors)+1:
            anchors.append((y,candidates[0]))
            if len(anchors)==31:break
    if len(anchors)!=31:raise ValueError('INCOMPLETE_31_DAY_AXIS')
    min_spacing=min(b[0]-a[0]for a,b in zip(anchors,anchors[1:]))
    if min_spacing<4:raise ValueError('AMBIGUOUS_DAY_AXIS')
    tolerance=min(3,min_spacing*.3);records=[];invalid_calendar_blank_cells=0
    for day,(y,anchor)in enumerate(anchors,1):
        for month in range(1,13):
            cell=sorted([w for w in words if abs(w[1]-y)<=tolerance and bounds[month-1] <= (w[0]+w[2])/2 < bounds[month]],key=lambda w:w[0])
            raw=' '.join(w[4]for w in cell)
            if day>calendar.monthrange(archive_year,month)[1]:
                if raw:raise ValueError('NONEMPTY_IMPOSSIBLE_DATE')
                invalid_calendar_blank_cells+=1
                continue
            records.append({'date':f'{archive_year}-{month:02}-{day:02}',**parse_cell(raw),'cell_bbox':[round(bounds[month-1],4),round(y-tolerance,4),round(bounds[month],4),round(y+10,4)]})
    return {'station_code':next(iter(codes)),'table':kind,'parameter':parameter,'unit':unit,'year':archive_year,
            'header_text':before,'station_identity_basis':identity_basis,'station_identity_proof':identity_proof,'invalid_calendar_blank_cells':invalid_calendar_blank_cells,'temporal_basis':'SOURCE_REPORTED_DAILY_MEAN','datum_basis':'LOCAL_STATION_ZERO'if kind=='1.2'else'NOT_APPLICABLE','records':records}
