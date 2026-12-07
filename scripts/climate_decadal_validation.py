"""Revalidate native source transport and source-calendar applicability."""
import calendar,datetime,hashlib,json
TABLE_LABELS={'dd_2':'Табл.3.1 Средние значения','dd_3':'Табл.3.2 Максимальные значения','dd_4':'Табл.3.3 Минимальные значения'}
def same_inputs(actual,expected):
    if set(actual)!=set(expected):return False
    return all(sorted(actual[k])==sorted(v) if isinstance(v,list)and isinstance(actual[k],list)else actual[k]==v for k,v in expected.items())
def validate_source(data,proof,request):
    if proof['request']!=request:raise ValueError('Receipt request differs from plan')
    expected=request['inputs']
    if not same_inputs(proof['requested_inputs'],expected)or not same_inputs(data['source_inputs'],expected):raise ValueError('Full source inputs differ')
    label=TABLE_LABELS[request['table']]
    if data.get('source_tab_label')!=label or proof.get('source_table_identity')!=label:raise ValueError('Source statistic table label mismatch')
    if proof.get('transport_mode')!='CLIENT_SHINY_EMBEDDED':raise ValueError('Unsupported source transport')
    rows=data['rows'];columns=data['native_shiny_data']
    if not columns or any(len(c)!=len(columns[0])for c in columns)or [list(r)for r in zip(*columns)]!=rows:raise ValueError('Native Shiny columns differ')
    if len(rows)!=data['info']['recordsTotal']or len(rows)!=data['info']['recordsDisplay']:raise ValueError('Incomplete full native rows')
    pair=data['freshness_pair']
    for t in [data['transport'],pair['first_transport']]:
        if t.get('mode')!='CLIENT_SHINY_EMBEDDED'or t.get('server_side')is not False or t.get('ajax')is not None or t['output_generation_after']<=t['output_generation_before']or t['draw_after']<=t['before_draw']:raise ValueError('Stale native generation/draw')
    digest=hashlib.sha256(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    if pair['first_rows_sha256']!=digest or pair['second_rows_sha256']!=digest:raise ValueError('Fresh consecutive rows disagree')
    return True
def calendar_period(year,month,slot,snapshot='2026-11-18'):
    last=calendar.monthrange(year,month)[1]
    if slot=='Мес':first,finish=1,last
    elif slot in ['1д','2д','3д']:
        n=int(slot[0]);first=(n-1)*10+1;finish=n*10 if n<3 else last
    else:raise ValueError('Unknown source slot')
    start=datetime.date(year,month,first);end=datetime.date(year,month,finish);asof=datetime.date.fromisoformat(snapshot)
    state='FUTURE_SOURCE_PERIOD'if start>asof else'PARTIAL_AT_SNAPSHOT'if end>asof else'COMPLETE_CALENDAR_WINDOW_NOT_OBSERVATION_COMPLETENESS'
    return {'source_period_start':str(start),'source_period_end':str(end),'snapshot_date':snapshot,'snapshot_period_status':state,'eligible_as_complete_period':end<=asof}
