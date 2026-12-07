"""Source-bound river statistics, never an inventory or a basin-wide average."""
from __future__ import annotations

import calendar
import json
import re
import unicodedata
from datetime import date
from sqlalchemy import text

SCOPE = 'balkhash-alakol-kz-v1'


def normalized(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).casefold().replace('ё', 'е').split())


def has_explicit_water_context(question):
    q = normalized(question)
    return any(x in q for x in ('рек', 'river', 'расход', 'уровень', 'водн', 'гидролог'))


def matches_water_statistics(question):
    q = normalized(question)
    water = has_explicit_water_context(question)
    measure = any(x in q for x in ('статист', 'расход', 'уров', 'динамик', 'измен', 'менял', 'объем', 'площад',
                                  'показател', 'оцен', 'анализ', 'аналит', 'discharge', 'water level', 'indicator', 'assess'))
    # Tables/charts are output formats, and listing monthly values is analysis.
    # Only explicit inventories of entities, storage tables or records veto it.
    inventory = bool(re.search(
        r'список\s+рек|перечисл\w*\s+(?:все\s+)?реки|'
        r'(?:количеств\w*|сколько)\s+(?:объект\w*|запис\w*|таблиц\w*)|'
        r'(?:список|перечисл\w*|какие)\s+таблиц\w*|'
        r'инвентаризац|\binventory\b|\bschema\b|\blist\s+(?:database\s+)?tables\b', q))
    # A named-river request need not repeat "river" or "water". Resolve its
    # source-backed identity before allowing the general planner to aggregate.
    statistical = any(x in q for x in ('статист', 'средн', 'average', 'statistics'))
    return ((water and measure) or statistical) and not inventory


def resolve_exact_river(question, rows):
    q = normalized(question)
    hits = []
    for row in rows:
        for name in (row.get('canonical_name'), row.get('alias')):
            name = normalized(name)
            if len(name) >= 3 and re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', q):
                hits.append((name, row))
    # A source name of a branch wins over the shorter parent name within it.
    hits = [(n, r) for n, r in hits if not any(n != longer and n in longer for longer, _ in hits)]
    unique = {r['entity_id']: r for _, r in hits}
    return next(iter(unique.values())) if len(unique) == 1 else None


def period_bounds(question, time_range):
    if time_range:
        start = date.fromisoformat(time_range['start']) if time_range.get('start') else None
        end = date.fromisoformat(time_range['end']) if time_range.get('end') else None
    else:
        dates = [date.fromisoformat(d) for d in re.findall(r'\b(?:19|20)\d{2}-\d{2}-\d{2}\b', question)]
        if dates:
            start, end = min(dates), max(dates)
        else:
            years = [int(y) for y in re.findall(r'\b(?:19|20)\d{2}\b', question)]
            start, end = (date(min(years), 1, 1), date(max(years), 12, 31)) if years else (None, None)
    if start and end and start > end:
        raise ValueError('Period start exceeds end')
    return start, end


def annual_comparison(rows):
    complete = sorted((r for r in rows if r['valid_days'] == r['expected_days']), key=lambda r: r['year'])
    for previous, current in reversed(list(zip(complete, complete[1:]))):
        if current['year'] != previous['year'] + 1:
            continue
        old, new = float(previous['average_value']), float(current['average_value'])
        return {'previous_year': previous['year'], 'year': current['year'],
                'previous_mean': old, 'mean': new, 'change': new - old,
                'change_percent': (new - old) / old * 100 if old else None,
                'comparison_basis': 'TWO_COMPLETE_CALENDAR_YEARS_SAME_STATION_PARAMETER_UNIT'}
    return None


DAILY_SQL = """
WITH raw AS (
 SELECT f.entity_id, p.parameter_name, f.unit, f.observation_date,
        CASE WHEN f.value_numeric::text NOT IN ('NaN','Infinity','-Infinity')
             AND NOT (p.parameter_name='discharge' AND f.value_numeric<0)
             THEN f.value_numeric END value_numeric,
        f.canonical_metadata
 FROM fact_observation f JOIN dim_parameter p USING(parameter_id)
 WHERE f.entity_id = ANY(:station_ids)
   AND f.domain='hydrology'
   AND f.canonical_metadata->>'source_name'='kazhydromet-public-hydro-history'
   AND p.parameter_name IN ('discharge','water_level')
   AND (CAST(:start AS date) IS NULL OR f.observation_date >= CAST(:start AS date))
   AND (CAST(:end AS date) IS NULL OR f.observation_date <= CAST(:end AS date))
), daily AS (
 SELECT entity_id,parameter_name,unit,observation_date,
        count(*) raw_records, count(value_numeric) numeric_records,
        count(DISTINCT value_numeric) distinct_values,
        CASE WHEN count(DISTINCT value_numeric)=1 THEN min(value_numeric) END accepted_value
 FROM raw GROUP BY entity_id,parameter_name,unit,observation_date
)
SELECT entity_id,parameter_name,unit,extract(year FROM observation_date)::int AS year,
       extract(month FROM observation_date)::int AS month,
       min(observation_date) period_start,max(observation_date) period_end,
       sum(raw_records)::bigint raw_records, count(accepted_value)::int valid_days,
       count(*) FILTER(WHERE distinct_values>1)::int conflicting_days,
       count(*) FILTER(WHERE distinct_values=0)::int missing_days,
       sum(raw_records-numeric_records)::bigint missing_or_invalid_records,
       sum(greatest(numeric_records-distinct_values,0))::bigint duplicate_numeric_records,
       sum(accepted_value) value_sum,min(accepted_value) minimum_value,max(accepted_value) maximum_value
FROM daily GROUP BY entity_id,parameter_name,unit,year,month ORDER BY entity_id,parameter_name,unit,year,month
"""


def summarize_months(months):
    annual = {}
    for row in months:
        key = (row['entity_id'], row['parameter_name'], row['unit'], row['year'])
        item = annual.setdefault(key, {k: row[k] for k in ('entity_id','parameter_name','unit','year')})
        for k in ('raw_records','valid_days','conflicting_days','missing_days','missing_or_invalid_records','duplicate_numeric_records'):
            item[k] = item.get(k, 0) + int(row[k] or 0)
        item['value_sum'] = item.get('value_sum', 0) + float(row['value_sum'] or 0)
        for k, fn in [('period_start', min), ('period_end', max), ('minimum_value', min), ('maximum_value', max)]:
            if row[k] is not None:
                item[k] = fn(item[k], row[k]) if k in item else row[k]
        row['average_value'] = float(row['value_sum']) / row['valid_days'] if row['valid_days'] else None
        row['expected_days'] = calendar.monthrange(row['year'], row['month'])[1]
    for row in annual.values():
        row['expected_days'] = 366 if calendar.isleap(row['year']) else 365
        row['average_value'] = row['value_sum'] / row['valid_days'] if row['valid_days'] else None
        row['calendar_coverage_fraction'] = row['valid_days'] / row['expected_days']
    return list(annual.values())


def readable_overview(river_name, annual, station_count, start, end):
    period = f'за {start.year} год' if start and end and start == date(start.year,1,1) and end == date(start.year,12,31) else f'за период {start or "начала наблюдений"} — {end or "последних доступных данных"}'
    lines = [f'{river_name}: расход и уровень воды {period}.',
             f'В анализ включены только гидропосты с подтверждённой связью с этой рекой: {station_count}. Единого среднего для всей реки нет: расход меняется вдоль русла, а уровень каждый пост измеряет от своего нуля.']
    if start and end and start.year == end.year:
        flows = [r for r in annual if r['parameter_name']=='discharge']
        complete = sum(r['valid_days']==r['expected_days'] for r in flows)
        if flows:
            coverage = f'Полный год расхода есть у {complete} из {len(flows)} постов с данными о расходе.'
            if complete<len(flows):
                coverage += ' Остальные средние рассчитаны по неполным рядам и могут быть смещены из-за пропусков.'
            lines.append(coverage)
    return '\n\n'.join(lines)


def answer_river_water_statistics(question, *, time_range=None):
    if not matches_water_statistics(question):
        return None
    from .retrieval import _dwh_engine
    start, end = period_bounds(question, time_range)
    with _dwh_engine().connect() as conn:
        conn.execute(text('SET TRANSACTION READ ONLY'))
        conn.execute(text("SET LOCAL statement_timeout='90s'"))
        candidates = [dict(r) for r in conn.execute(text("""
          SELECT e.entity_id,e.canonical_name,a.alias FROM dim_entity e
          JOIN bridge_basin_scope_entity b ON b.entity_id=e.entity_id AND b.scope_id=:scope
          LEFT JOIN bridge_entity_alias a ON a.entity_id=e.entity_id WHERE e.entity_type='river'
          UNION
          SELECT e.entity_id,e.canonical_name,s.water_object_name AS alias
          FROM dim_entity e
          JOIN bridge_basin_scope_entity b ON b.entity_id=e.entity_id AND b.scope_id=:scope
          JOIN bridge_energy_relation r ON r.object_entity_id=e.entity_id
             AND r.predicate='LOCATED_ON' AND r.relation_status='ACTIVE'
          JOIN dim_hydrological_station s ON s.station_entity_id=r.subject_entity_id
          WHERE e.entity_type='river' AND
             (r.metadata->>'source_backed'='true' OR r.metadata->>'semantic_origin'='hydropost_registry_explicit')
        """), {'scope': SCOPE}).mappings()]
        river = resolve_exact_river(question, candidates)
        if not river:
            if not has_explicit_water_context(question):
                return None
            return {'report': 'Не удалось однозначно определить реку по подтверждённым названиям. Укажите название реки и период анализа.',
                    'decision_state': 'PARTIAL', 'demand': {'intent':'RIVER_WATER_STATISTICS'}, 'evidence': {},
                    'metadata': {'retrieval':'source_bound_river_statistics_v1','blocker':'RIVER_IDENTITY_UNRESOLVED'}}
        stations = [dict(r) for r in conn.execute(text("""
          SELECT DISTINCT s.station_entity_id,s.station_name,s.post_code,s.water_object_name,
                 r.relation_id,r.metadata AS relation_evidence
          FROM bridge_energy_relation r
          JOIN dim_hydrological_station s ON s.station_entity_id=r.subject_entity_id
          JOIN bridge_basin_scope_entity b ON b.entity_id=s.station_entity_id AND b.scope_id=:scope
          WHERE r.object_entity_id=:river AND r.predicate='LOCATED_ON' AND r.relation_status='ACTIVE'
            AND (r.metadata->>'source_backed'='true' OR r.metadata->>'semantic_origin'='hydropost_registry_explicit')
          ORDER BY s.station_entity_id,r.relation_id
        """), {'scope': SCOPE, 'river':river['entity_id']}).mappings()]
        station_ids = sorted({r['station_entity_id'] for r in stations})
        monthly = [dict(r) for r in conn.execute(text(DAILY_SQL), {'station_ids':station_ids,'start':start,'end':end}).mappings()] if station_ids else []
        sources = [dict(r) for r in conn.execute(text("""
          SELECT DISTINCT f.canonical_metadata->>'source_name' source_name,
                 f.canonical_metadata->>'source_url' source_url,
                 f.canonical_metadata->>'aggregation' aggregation,
                 f.canonical_metadata->>'measurement_basis' measurement_basis
          FROM fact_observation f JOIN dim_parameter p USING(parameter_id)
          WHERE f.entity_id=ANY(:station_ids) AND p.parameter_name IN ('discharge','water_level')
            AND f.domain='hydrology'
            AND f.canonical_metadata->>'source_name'='kazhydromet-public-hydro-history'
            AND (CAST(:start AS date) IS NULL OR f.observation_date>=CAST(:start AS date))
            AND (CAST(:end AS date) IS NULL OR f.observation_date<=CAST(:end AS date))
        """), {'station_ids':station_ids,'start':start,'end':end}).mappings()] if station_ids else []
    annual = summarize_months(monthly)
    names = {r['station_entity_id']:r['station_name'] for r in stations}
    groups = {}
    for row in annual:
        groups.setdefault((row['entity_id'],row['parameter_name'],row['unit']),[]).append(row)
    comparisons = []
    river_name = 'Иле' if normalized(river['canonical_name']) in ('ile','ili','иле','или','іле') else river['canonical_name']
    lines = [readable_overview(river_name,annual,len(station_ids),start,end),
             'Расчёт выполнен по суточному архиву Казгидромета. Срочные замеры и записи с другой периодичностью в среднее не включены.']
    if annual:
        first = min(r['period_start'] for r in annual); last = max(r['period_end'] for r in annual)
        lines += [f'Доступный период выбранных рядов: {first} — {last}. Подтверждённых постов: {len(station_ids)}.',
                  '', '| Гидропост | Показатель | Период | Среднее | Мин.–макс. | Дней с данными |',
                  '|---|---|---:|---:|---:|---:|']
        for key, rows in groups.items():
            row = max(rows,key=lambda r:r['year']); unit = {'m3/s':'м³/с','cm':'см'}.get(row['unit'],row['unit'] or 'единица не указана')
            parameter = 'Расход' if key[1]=='discharge' else 'Уровень (местный ноль поста)'
            fmt = lambda v: f'{float(v):.2f}'.replace('.',',') if v is not None else 'нет данных'
            lines.append(f"| {names[key[0]]} | {parameter}, {unit} | {row['period_start']} — {row['period_end']} | {fmt(row['average_value'])} | {fmt(row.get('minimum_value'))}–{fmt(row.get('maximum_value'))} | {row['valid_days']}/{row['expected_days']} |")
            comparison = annual_comparison(rows)
            if comparison:
                comparisons.append({**comparison,'entity_id':key[0],'station_name':names[key[0]],'parameter_name':key[1],'unit':key[2]})
        if comparisons:
            lines += ['', 'Изменения между последними двумя полными последовательными годами по каждому ряду:']
            for r in comparisons:
                percent = f" ({r['change_percent']:+.1f}%)" if r['parameter_name']=='discharge' and r['change_percent'] is not None else ''
                lines.append(f"- {r['station_name']}, {'расход' if r['parameter_name']=='discharge' else 'уровень'}: {r['previous_year']} → {r['year']}, {r['previous_mean']:.2f} → {r['mean']:.2f} {r['unit']}; изменение {r['change']:+.2f} {r['unit']}{percent}.")
        elif not (start and end and start.year == end.year):
            lines += ['', 'Полных последовательных лет для корректного сравнения нет; разреженные периоды не представлены как годовой тренд.']
        seasonal = []
        for row in annual:
            if row['parameter_name']!='discharge' or row['valid_days']!=row['expected_days']:
                continue
            months = [m for m in monthly if m['entity_id']==row['entity_id'] and m['parameter_name']=='discharge' and m['unit']==row['unit'] and m['year']==row['year'] and m.get('average_value') is not None and m['valid_days']==m['expected_days']]
            if len(months)!=12:
                continue
            high=max(months,key=lambda m:m['average_value']); low=min(months,key=lambda m:m['average_value'])
            month_names=('январь','февраль','март','апрель','май','июнь','июль','август','сентябрь','октябрь','ноябрь','декабрь')
            seasonal.append(f"- {names[row['entity_id']]} ({row['year']}): наибольший среднемесячный расход — {month_names[high['month']-1]}, {high['average_value']:.2f} м³/с; наименьший — {month_names[low['month']-1]}, {low['average_value']:.2f} м³/с.")
        if seasonal:
            lines += ['', 'Сезонные изменения на постах с полным годом:', *seasonal]
    else:
        lines.append('Для выбранного периода нет измерений на постах с подтверждённой связью с этой рекой.')
    conflicts = sum(r['conflicting_days'] for r in annual)
    duplicates = sum(r['duplicate_numeric_records'] for r in annual)
    quality = f'Качество данных: исключено противоречивых значений на одну дату и пост: {conflicts}; одинаковых повторов: {duplicates}. Пропуски не заменялись нулями.' if conflicts or duplicates else 'В выбранных суточных рядах противоречивых значений и повторов не обнаружено. Пропуски не заменялись нулями.'
    lines += ['', quality,
              'Площадь воды: подтверждённого временного ряда именно русла этой реки в выбранной области нет. Площадь бассейна и соседних озёр не подставляется вместо неё.',
              'Объём хранения воды в русле не известен: для него нужны данные о геометрии русла. Расход в м³/с характеризует поток через створ, а не запас воды в реке.',
              'Уровни относятся к местному нулю каждого поста; значения разных постов нельзя сравнивать как абсолютные отметки.']
    urls = sorted({r['source_url'] for r in sources if str(r.get('source_url') or '').startswith(('http://','https://'))})
    if urls:
        lines += ['', 'Источники: ' + ', '.join(f'[архив измерений]({url})' for url in urls)]
    result = {'report':'\n'.join(lines),'decision_state':'PARTIAL',
            'demand':{'intent':'RIVER_WATER_STATISTICS','river_entity_id':river['entity_id'],'period_start':str(start) if start else None,'period_end':str(end) if end else None},
            'evidence':{'river':river,'stations':stations,'annual_statistics':annual,'monthly_statistics':monthly,'comparisons':comparisons,'sources':sources},
            'metadata':{'retrieval':'source_bound_river_statistics_v1','scope_id':SCOPE,'read_only':True,
                        'station_count':len(station_ids),'conflicting_daily_groups_excluded':conflicts,
                        'daily_source_namespace':'kazhydromet-public-hydro-history',
                        'temporal_grain':'SOURCE_PUBLISHED_DAILY_SERIES_ONLY',
                        'missing_metrics':['river_water_area_time_series','verified_water_volume'],
                        'cross_station_averaging':False,'global_inventory_fallback':False}}
    # The decision report persists this evidence in JSON columns, not a Python-only response.
    return json.loads(json.dumps(result, default=lambda value: value.isoformat() if isinstance(value, date) else str(value)))
