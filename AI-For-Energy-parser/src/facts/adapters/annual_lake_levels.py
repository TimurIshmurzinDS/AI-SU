"""Native annual table 2.3: exact same-book lake-post identity, no inferred elevations."""
import calendar,re
from .kazhydromet_annual_daily import grouped_lines,normalized_label,parse_cell
VERSION='annual-lake-level-native-v4'

def canonical_site_status(proof,provider):
    if provider is None:return 'UNMAPPED_PROVIDER_STATION'
    # Code 14911 is explicitly attached to different sites in different books.
    if proof['station_code']=='14911':return 'IDENTITY_REVIEW_REQUIRED'
    parts=re.split(r'\s+[–—-]\s+',proof['station_label'],maxsplit=1)
    if len(parts)!=2:return 'IDENTITY_REVIEW_REQUIRED'
    water_code=str(provider.get('water_object_code')or'').strip()
    if water_code:
        if water_code!=proof['waterbody_source_code']:return 'IDENTITY_REVIEW_REQUIRED'
    elif normalized_label(parts[0])!=normalized_label(provider.get('water_object','')):return 'IDENTITY_REVIEW_REQUIRED'
    if normalized_label(parts[1])!=normalized_label(provider['station_name']):return 'IDENTITY_REVIEW_REQUIRED'
    return 'EXACT_CODE_WATERBODY_AND_SITE'

def lake_registry(doc,year,sha):
    found={};duplicates=set()
    for index,page in enumerate(doc):
        text=page.get_text()
        if not re.search(r'Таблица\s+2\.1\b',text[:250],re.I):continue
        entries=list(re.finditer(r'^\s*[ОOо0](\d{1,2})\s*\.\s+([^\n]+)',text,re.M))
        if not entries:continue
        if set(re.findall(r'\b(?:19|20)\d{2}\b',text[:entries[0].start()]))!={str(year)}:continue
        for pos,entry in enumerate(entries):
            block=text[entry.end():entries[pos+1].start()if pos+1<len(entries)else len(text)]
            pairs=list(re.finditer(r'(?<!\d)(\d{8,9})\s+(\d{5})(?!\d)',block))
            if len(pairs)!=1:continue
            pair=pairs[0];key=str(int(entry[1]));label=' '.join((entry[2]+' '+block[:pair.start()]).split())
            if key in found:duplicates.add(key)
            found[key]={'ordinal':key,'station_code':pair[2],'station_label':label,'waterbody_source_code':pair[1],
                'source_page':index+1,'source_table':'2.1','source_year':year,'source_sha256':sha,
                'native_registry_entry':text[entry.start():entry.end()]+block}
    return {k:v for k,v in found.items()if k not in duplicates}

def extract_page(page,year,registry):
    text=page.get_text();words=page.get_text('words');lines=grouped_lines(words)
    if not re.search(r'Таблица\s+2\.3\b',text[:300],re.I):raise ValueError('NOT_TABLE_2_3')
    header=None
    for y,ws in lines:
        nums=[w for w in ws if re.fullmatch(r'\d+',w[4])]
        if [w[4]for w in nums]==[str(i)for i in range(1,13)]:header=(y,nums);break
    if header is None:raise ValueError('NO_EXACT_MONTH_HEADER')
    hy,columns=header;before='\n'.join(' '.join(w[4]for w in ws)for y,ws in lines if y<hy)
    years=set(re.findall(r'(?<![\d.,])(?:19|20)\d{2}(?![\d.,])',before))
    if years!={str(year)}:raise ValueError('YEAR_CONFLICT_OR_MISSING')
    if not re.search(r'\bсм\b',before,re.I):raise ValueError('UNIT_UNCONFIRMED')
    identities=[re.fullmatch(r'\s*[ОOо0](\d{1,2})(?:[IІ])?\s*\.(?:\s*\d)?\s+(.+)',line)for line in before.splitlines()]
    identities=[v for v in identities if v]
    if len(identities)!=1:raise ValueError('ORDINAL_HEADER_AMBIGUOUS_OR_MISSING')
    match=identities[0];proof=registry.get(str(int(match[1])))
    if not proof or proof['source_year']!=year:raise ValueError('NO_SAME_BOOK_REGISTRY')
    label=match[2];explicit_code=re.match(r'(\d{5})\.\s+(.+)',label)
    if explicit_code:
        if explicit_code[1]!=proof['station_code']:raise ValueError('PROVIDER_CODE_CONFLICT')
        label=explicit_code[2]
    if normalized_label(label)!=normalized_label(proof['station_label']):raise ValueError('STATION_LABEL_MISMATCH')
    datum=re.search(r'Отметка\s+нуля\s+поста\s*([+-]?\d+(?:[.,]\d+)?)\s*м\s+(БС|усл\.?)(?:\s|$)',before,re.I)
    if not datum:raise ValueError('DATUM_UNCONFIRMED')
    centers=[(w[0]+w[2])/2 for w in columns]
    if min(b-a for a,b in zip(centers,centers[1:]))<10:raise ValueError('AMBIGUOUS_COLUMNS')
    bounds=[centers[0]-(centers[1]-centers[0])/2]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[centers[-1]+(centers[-1]-centers[-2])/2]
    anchors=[]
    for y,ws in lines:
        if y<=hy:continue
        ds=[w for w in ws if w[2]<bounds[0] and re.fullmatch(r'\d{1,2}',w[4])]
        if ds and int(ds[0][4])==len(anchors)+1:anchors.append(y)
        if len(anchors)==31:break
    if len(anchors)!=31:raise ValueError('INCOMPLETE_DAY_AXIS')
    spacing=min(b-a for a,b in zip(anchors,anchors[1:]))
    if spacing<4:raise ValueError('AMBIGUOUS_DAY_AXIS')
    tol=min(3,spacing*.3);records=[];excluded=0
    for day,y in enumerate(anchors,1):
        for month in range(1,13):
            cell=sorted([w for w in words if abs(w[1]-y)<=tol and bounds[month-1]<=(w[0]+w[2])/2<bounds[month]],key=lambda w:w[0]);raw=' '.join(w[4]for w in cell)
            if day>calendar.monthrange(year,month)[1]:
                if raw:raise ValueError('NONEMPTY_IMPOSSIBLE_DATE')
                excluded+=1;continue
            records.append({'date':f'{year}-{month:02}-{day:02}',**parse_cell(raw),'cell_bbox':[bounds[month-1],y-tol,bounds[month],y+10]})
    return {'station_code':proof['station_code'],'station_identity_proof':proof,'unit':'cm','parameter':'water_level',
            'datum_zero_m':float(datum[1].replace(',','.')),'datum_system':datum[2],
            'datum_basis':'LEVEL_RELATIVE_TO_SOURCE_POST_ZERO_NO_ELEVATION_CONVERSION','header_text':before,
            'temporal_basis':'SOURCE_REPORTED_DAILY_LEVEL','methodology_review_required':True,
            'records':records,'invalid_calendar_blank_cells':excluded}
