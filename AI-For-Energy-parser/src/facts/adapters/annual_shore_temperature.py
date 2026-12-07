"""Shore temperature source grids, exact lake identity and explicit data year."""
import calendar,re
from .kazhydromet_annual_daily import grouped_lines
from .annual_water_temperature import temperature_cell
from .annual_ice_snow import identity
VERSION='annual-shore-temperature-native-v3'

def waterbody_alias(label,aliases):
    parts=re.split(r'(\s+[–—-]\s+)',label,maxsplit=1)
    for alias in aliases:
        parts[0]=re.sub(r'\b'+re.escape(alias['source_token'])+r'\b',alias['canonical_token'],parts[0])
    return ''.join(parts)

def shore_identity(label,year,table,registry,aliases=()):
    adjusted={k:dict(v,station_label=waterbody_alias(v['station_label'],aliases))for k,v in registry.items()}
    code,proof=identity(waterbody_alias(label,aliases),year,table,{},adjusted)
    ordinal=next(k for k,v in adjusted.items()if v==proof['registry'])
    proof['registry']=registry[ordinal];proof['original_section_label']=label
    if aliases:proof['reviewed_waterbody_aliases']=list(aliases)
    return code,proof

def shore_site_status(proof,provider,aliases=()):
    from .annual_lake_levels import canonical_site_status
    if provider is None or proof['station_code']=='14911':return canonical_site_status(proof,provider)
    return canonical_site_status(dict(proof,station_label=waterbody_alias(proof['station_label'],aliases)),dict(provider,water_object=waterbody_alias(provider.get('water_object',''),aliases)))

def section_year(label,header_year):
    years=re.findall(r'\b(?:19|20)\d{2}\b',label)
    if not years:return label,header_year
    match=re.search(r'\s*[,;(]?\s*((?:19|20)\d{2})\s*г\.?\s*\)?\s*$',label)
    if len(years)!=1 or not match:raise ValueError('SECTION_YEAR_AMBIGUOUS')
    return label[:match.start()].rstrip(),int(match[1])

def extract_page(page,publication_year,registry,*,table_family_proof=None,aliases=()):
    text=page.get_text();words=page.get_text('words');lines=grouped_lines(words)
    heading=re.search(r'таблица\s+(2\.5|2\.6)\b',text[:300],re.I)
    if not heading or not re.search(r'температура\s+воды',text[:350],re.I):raise ValueError('NOT_SHORE_TEMPERATURE_TABLE')
    if not re.search(r'температура\s+воды\s+у\s+берега',text[:350],re.I):
        if not table_family_proof or table_family_proof['source_table']!=heading[1] or table_family_proof['publication_year']!=publication_year or not re.search(r'температура\s+воды\s+у\s+берега',table_family_proof['native_header_text'],re.I):raise ValueError('NOT_SHORE_TEMPERATURE_TABLE_WITHOUT_SAME_BOOK_PROOF')
    if not re.search(r'(?:°|0|\uf0b0)\s*[СC]',text[:350]):raise ValueError('CELSIUS_UNIT_UNCONFIRMED')
    header=None
    for y,ws in lines:
        ns=[w for w in ws if w[4].isdigit()]
        if [w[4]for w in ns]==list(map(str,range(1,13))):header=(y,ns);break
    if not header:raise ValueError('EXACT_MONTH_AXIS_MISSING')
    hy,columns=header;centers=[(w[0]+w[2])/2 for w in columns]
    if min(b-a for a,b in zip(centers,centers[1:]))<5:raise ValueError('AMBIGUOUS_MONTH_COLUMNS')
    bounds=[centers[0]-(centers[1]-centers[0])/2]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[centers[-1]+(centers[-1]-centers[-2])/2]
    labels=[]
    for y,ws in lines:
        label=' '.join(w[4]for w in ws)
        if re.match(r"^[ОOо0]\d{1,2}\s*['′ΙIІ]?\s*\.",label) and re.search(r'\b(?:оз\.|вдхр)',label,re.I):labels.append((y,label))
    if not labels:raise ValueError('LAKE_SECTION_LABELS_MISSING')
    top='\n'.join(' '.join(w[4]for w in ws)for y,ws in lines if y<min(hy,labels[0][0]))
    years=set(re.findall(r'(?<![\d.,])(?:19|20)\d{2}(?![\d.,])',top))
    if len(years)!=1:raise ValueError('PRINTED_HEADER_YEAR_AMBIGUOUS_OR_MISSING')
    header_year=int(next(iter(years)));blocks=[];bad=[]
    for pos,(sy,label) in enumerate(labels):
        ey=labels[pos+1][0]if pos+1<len(labels)else page.rect.height
        native='\n'.join(' '.join(w[4]for w in ws)for y,ws in lines if sy<=y<ey)
        try:
            cleanlabel,data_year=section_year(label,header_year)
            cleanlabel=re.sub(r"^([ОOо0]\d{1,2})\s+([IΙІ'′])\s*\.",r'\1\2.',cleanlabel)
            code,proof=shore_identity(cleanlabel,publication_year,heading[1],registry,aliases)
            rows=[]
            for y,ws in lines:
                if not max(sy,hy)<y<ey:continue
                left=' '.join(w[4]for w in ws if w[2]<bounds[0]).strip().casefold()
                if re.fullmatch(r'\d{1,2}|средн\.',left):rows.append((y,left))
            numbered=[r for r in rows if r[1].isdigit()]
            selected=[]
            if [r[1]for r in numbered[:31]]==list(map(str,range(1,32))):
                selected=[(y,'daily',int(d))for y,d in numbered[:31]]
                trailing=[r for r in rows if r[0]>numbered[30][0]]
                if [r[1]for r in trailing]==['1','2','3','средн.']:selected.extend((y,'monthly'if d=='средн.'else'decadal',None if d=='средн.'else int(d))for y,d in trailing)
            elif [r[1]for r in rows]==['1','2','3','средн.']:selected=[(y,'monthly'if d=='средн.'else'decadal',None if d=='средн.'else int(d))for y,d in rows]
            else:raise ValueError('UNSUPPORTED_OR_AMBIGUOUS_ROW_AXIS')
            records=[]
            for y,grain,number in selected:
                for month in range(1,13):
                    cell=sorted([w for w in words if sy<w[1]<ey and abs(w[1]-y)<=2 and bounds[month-1]<=(w[0]+w[2])/2<bounds[month]],key=lambda w:w[0]);raw=' '.join(w[4]for w in cell)
                    last=calendar.monthrange(data_year,month)[1]
                    if grain=='daily' and number>last:
                        if raw:raise ValueError('NONEMPTY_IMPOSSIBLE_DATE')
                        continue
                    start=number if grain=='daily'else(1 if grain=='monthly'else(number-1)*10+1)
                    finish=number if grain=='daily'else(last if grain=='monthly'or number==3 else number*10)
                    records.append({'period_start':f'{data_year}-{month:02}-{start:02}','period_end':f'{data_year}-{month:02}-{finish:02}','temporal_grain':grain,'statistic':'SOURCE_REPORTED_MEAN','cell_bbox':[bounds[month-1],y-2,bounds[month],y+10],**temperature_cell(raw)})
            blocks.append({'station_code':code,'identity_proof':proof,'source_table':heading[1],'source_section_label':label,'publication_year':publication_year,'printed_header_year':header_year,'data_year':data_year,'table_family_proof':table_family_proof,'native_block_text':native,'records':records})
        except ValueError as exc:bad.append({'reason':str(exc),'source_section_label':label,'native_block_text':native})
    return blocks,bad
