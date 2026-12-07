"""Published waterbody/sector mean and dated absolute levels; never post averages."""
import calendar,re
from .kazhydromet_annual_daily import grouped_lines,parse_cell
VERSION='annual-lake-mean-native-v4'
def extract_page(page,year):
    text=page.get_text();lines=grouped_lines(page.get_text('words'))
    heading=re.search(r'Таблица\s+(2\.[45])\b',text[:300],re.I)
    if not heading or not re.search(r'Средний\s+уровень\s+водоема',text[:450],re.I):raise ValueError('NOT_PUBLISHED_MEAN_LEVEL')
    header=None
    for y,ws in lines:
        numbers=[w for w in ws if re.fullmatch(r'\d+',w[4])]
        if [w[4]for w in numbers]==[str(n)for n in range(1,13)]:header=(y,numbers);break
    if not header:raise ValueError('NO_EXACT_MONTH_HEADER')
    hy,cols=header;before=' '.join(w[4]for y,ws in lines if y<hy for w in ws)
    if set(re.findall(r'(?<!\d)(?:19|20)\d{2}(?!\d)',before))!={str(year)}:raise ValueError('YEAR_CONFLICT_OR_MISSING')
    header_unit=bool(re.search(r'\bм\s+БС\b',before,re.I))
    centers=[(w[0]+w[2])/2 for w in cols]
    dec31=[w for y,ws in lines if y<=hy+3 for w in ws if w[4]=='31.12']
    if len(dec31)!=1:raise ValueError('YEAR_END_COLUMN_UNCONFIRMED')
    centers.append((dec31[0][0]+dec31[0][2])/2)
    if min(b-a for a,b in zip(centers,centers[1:]))<10:raise ValueError('AMBIGUOUS_COLUMNS')
    bounds=[centers[0]-(centers[1]-centers[0])/2]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[centers[-1]+(centers[-1]-centers[-2])/2]
    waterbody=None;mode=None;records=[]
    for y,ws in lines:
        if y<=hy:continue
        line=' '.join(w[4]for w in ws)
        if re.match(r'^(?:оз\.?|озеро|вдхр\.?|водохранилище)\s+\D',line,re.I):waterbody=line;mode=None;continue
        if re.search('Среднемесячный уровень',line,re.I):
            if not header_unit and not re.search(r'\bм\s+БС\b',line,re.I):raise ValueError('UNIT_OR_DATUM_UNCONFIRMED')
            mode='MONTHLY_MEAN';continue
        if re.search(r'Уровень воды на (?:первое|1-ое|1-е) число',line,re.I):
            if not header_unit and not re.search(r'\bм\s+БС\b',line,re.I):raise ValueError('UNIT_OR_DATUM_UNCONFIRMED')
            mode='MONTH_START';continue
        label=' '.join(w[4]for w in ws if (w[0]+w[2])/2<bounds[0])
        if not waterbody or not mode or not label:continue
        if not any(re.search(r'\d',w[4])for w in ws if (w[0]+w[2])/2>=bounds[0]):continue
        if not re.match(r'^(?:Запад|Восток|Весь|Север|Юг)',label,re.I):raise ValueError('UNRECOGNIZED_SECTOR_ROW')
        cells=[' '.join(w[4]for w in ws if bounds[n]<=(w[0]+w[2])/2<bounds[n+1])for n in range(13)]
        if mode=='MONTHLY_MEAN' and cells[12] not in ('','-','–','—'):raise ValueError('NONEMPTY_YEAR_END_FOR_MONTHLY_MEAN')
        for n,raw in enumerate(cells[:12]if mode=='MONTHLY_MEAN'else cells,1):
            section_years=re.findall(r'(?<!\d)(?:19|20)\d{2}(?!\d)',waterbody)
            if len(set(section_years))>1:raise ValueError('AMBIGUOUS_SECTION_YEAR')
            data_year=int(section_years[0])if section_years else year
            value=parse_cell(raw);stat=mode if n<=12 else'YEAR_END';date=f'{data_year}-{n:02}-01'if n<=12 else f'{data_year}-12-31'
            records.append({**value,'source_table':heading[1],'source_waterbody_label':waterbody,'sector_label':label,'statistic':stat,
                            'data_year':data_year,'year_basis':'EXPLICIT_WATERBODY_SECTION_YEAR'if section_years else'PRINTED_TABLE_HEADER_YEAR',
                            'period_start':date if mode=='MONTHLY_MEAN'else None,'period_end':f'{data_year}-{n:02}-{calendar.monthrange(data_year,n)[1]:02}'if mode=='MONTHLY_MEAN'else None,
                            'date':None if mode=='MONTHLY_MEAN'else date,'parameter':'water_level','unit':'m','vertical_datum':'SOURCE_BALTIC_SYSTEM',
                            'measurement_class':'SOURCE_PUBLISHED_SPATIAL_AGGREGATE_NOT_RECOMPUTED','cell_bbox':[bounds[n-1],y-2,bounds[n],y+12]})
    if not records:raise ValueError('NO_RECOGNIZED_DATA_ROWS')
    keys=[(r['source_waterbody_label'],r['sector_label'],r['statistic'],r['date'],r['period_start'])for r in records]
    if len(set(keys))!=len(keys):raise ValueError('DUPLICATE_WATERBODY_SECTOR_PERIOD')
    return records
