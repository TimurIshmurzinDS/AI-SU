"""Immutable, source-cell climate-cadastre normalization. No DWH or KG writes.

Numeric lexical values are not automatically physical observations. Unknown units,
date components and row dimensions remain typed source cells pending interpretation.
"""
from __future__ import annotations
import argparse
import calendar
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from bs4 import BeautifulSoup
from shapely.geometry import Point, shape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.build_basin_climate_normals import name_key
from scripts.basin_analysis_scope import load_analysis_scope

BASE = ROOT / 'output/ecodata-kazhydromet-closure-20261118/climate'
DEST = BASE.parent / 'cleaning-20261119/persona'
FOLDERS = ('persona', 'persona-annual-regions', 'persona-annual-other-regions', 'persona-historical-regions')


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''): h.update(block)
    return h.hexdigest()


def canonical_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def header_paths(html):
    grid = {}
    for y, row in enumerate(BeautifulSoup(html or '', 'html.parser').select('thead > tr')):
        x = 0
        for cell in row.find_all(['th', 'td'], recursive=False):
            while (y, x) in grid: x += 1
            text = ' '.join(cell.get_text(' ', strip=True).split())
            width, height = int(cell.get('colspan', 1)), int(cell.get('rowspan', 1))
            for dy in range(height):
                for dx in range(width):
                    if (y + dy, x + dx) in grid: raise ValueError('Overlapping header spans')
                    grid[y + dy, x + dx] = text
            x += width
    if not grid: return []
    columns = []
    for x in range(max(x for _, x in grid) + 1):
        values = []
        for y in range(max(y for y, _ in grid) + 1):
            text = grid.get((y, x))
            if text and (not values or values[-1] != text): values.append(text)
        columns.append(values)
    return columns


def typed_cell(raw, header):
    text = '' if raw is None else str(raw).strip()
    label = ' '.join(header).casefold()
    missing = raw is None or text in ('', '-', '—', '–', 'NA', 'N/A', 'NaN', 'null')
    kind, unit = 'unclassified_numeric', None
    if re.search(r'шифр|\bкод\b|форма обла|погода ww|w1w2', label): kind = 'categorical_code'
    elif re.search(r'\bдат[аы]\b|\bсрок\b|числ[оа] наступления|год[ыа]? наблюден', label): kind = 'date_component'
    elif re.search(r'числ[оа] дней|количество дней|суток|\bдни\b|\bдней\b', label): kind, unit = 'count_or_statistic', 'day'
    elif re.search(r'м/с|м / с', label): kind, unit = 'physical_numeric', 'm/s'
    elif 'гпа' in label: kind, unit = 'physical_numeric', 'hPa'
    elif '%' in label: kind, unit = 'physical_numeric', 'percent'
    elif re.search(r'\bмм\b', label): kind, unit = 'physical_numeric', 'mm'
    elif re.search(r'\bсм\b', label): kind, unit = 'physical_numeric', 'cm'
    elif ('температур' in label and ('град' in label or '°' in label)): kind, unit = 'physical_numeric', 'degC'
    elif 'направлен' in label and 'град' in label: kind, unit = 'physical_numeric', 'degree'
    numeric = None
    if not missing and re.fullmatch(r'[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)', text):
        try:
            value = Decimal(text.replace(',', '.'))
            if value.is_finite(): numeric = float(value)
        except InvalidOperation: pass
    if missing: kind = 'missing'
    elif numeric is None and kind not in ('categorical_code', 'date_component'): kind = 'source_text'
    eligible = numeric is not None and kind in ('physical_numeric', 'count_or_statistic')
    return {'raw_value': raw, 'value_kind': kind,
            'value_numeric': numeric if kind not in ('categorical_code', 'date_component') else None,
            'value_text': text if not missing else None, 'unit': unit,
            'missing': missing, 'loader_eligible': eligible}


def period_metadata(table, inputs):
    year, month = inputs.get('syear_' + table), inputs.get('smonth_' + table)
    if year:
        year = int(year)
        start = date(year, int(month) if month else 1, 1)
        end_month = int(month) if month else 12
        end = date(year, end_month, calendar.monthrange(year, end_month)[1])
        return {'temporal_grain': 'calendar_month' if month else 'calendar_year',
                'period_start': start.isoformat(), 'period_end': end.isoformat(),
                'reference_period': None, 'period_basis': 'EXACT_SOURCE_REQUEST_CONTROLS'}
    known = table.startswith(('spr_temp_', 'spr_precip_'))
    return {'temporal_grain': 'historical_reference', 'period_start': None, 'period_end': None,
            'reference_period': 'STATION_OPENING_THROUGH_2020_VARIABLE_HISTORY' if known else None,
            'period_basis': 'SOURCE_CHAPTER_METHODOLOGY' if known else 'UNKNOWN_NOT_INFERRED'}


def resolve_station(raw_name, region, stations, names, regions):
    candidates = set(names.get(name_key(str(raw_name)), set()))
    if region != 'ALL': candidates &= set(regions.get(region, {}))
    if len(candidates) != 1: return None, 'AMBIGUOUS_SOURCE_NAME' if candidates else 'UNRESOLVED_SOURCE_NAME'
    code = next(iter(candidates))
    if code not in stations: return None, 'OUTSIDE_REVIEWED_BASIN_OR_UNREVIEWED_IDENTITY'
    return code, 'EXACT_PROVIDER_NAME_AND_REGION' if region != 'ALL' else 'GLOBALLY_UNIQUE_REVIEWED_PROVIDER_NAME'


def physical_spec(table, header, column):
    """Reviewed narrow table adapters; never infer a variable from arbitrary numbers."""
    if table in ('spr_temp_01', 'spr_precip_2_1'):
        periods = [f'month_{i:02}' for i in range(1, 13)] + ['annual']
        if table == 'spr_precip_2_1': periods += ['cold_season_Nov_Mar', 'warm_season_Apr_Oct']
        if not 1 <= column <= len(periods): return None
        return {'parameter_id': 'air_temperature_climatological_mean' if table == 'spr_temp_01' else 'precipitation_climatological_mean_sum',
                'unit': 'degC' if table == 'spr_temp_01' else 'mm', 'aggregation_period': periods[column-1],
                'semantics_basis': 'REUSED_REVIEWED_BUILD_BASIN_CLIMATE_NORMALS_TABLE_CONTRACT'}
    if table not in ('01', '07', 'ej_01', 'ej_07'): return None
    label = ' '.join(header).casefold(); leaf = header[-1].strip().casefold() if header else ''
    if table in ('01', 'ej_01'):
        if 'температур' not in label or 'градус' not in label: return None
        medium = 'air' if 'воздуха' in label else 'surface_soil' if 'поверхности почвы' in label else None
        if not medium: return None
        statistic = {'сред.': 'mean', 'абс. макс.': 'absolute_maximum', 'абс. мин.': 'absolute_minimum'}.get(leaf)
        if leaf in ('макс.', 'мин.') and 'средняя' in label:
            statistic = 'mean_maximum' if leaf == 'макс.' else 'mean_minimum'
        if not statistic: return None
        return {'parameter_id': f'{medium}_temperature_{statistic}', 'unit': 'degC',
                'aggregation_period': 'calendar_period', 'semantics_basis': 'EXACT_TEMPERATURE_HEADER_WITH_DEGREE_UNIT'}
    if not header or 'количество осадков, мм' not in header[0].casefold(): return None
    statistic = {'ночь': 'night_sum', 'день': 'day_sum', 'сумма': 'sum', 'макс. за сут': 'maximum_daily', 'макс.': 'source_maximum'}.get(leaf)
    if not statistic: return None
    return {'parameter_id': 'precipitation_' + statistic, 'unit': 'mm', 'aggregation_period': 'calendar_period',
            'semantics_basis': 'EXACT_PRECIPITATION_HEADER_WITH_MM_UNIT'}


def reconcile_physical(records):
    grouped = defaultdict(list)
    for record in records: grouped[record['key']].append(record)
    clean, conflicts = [], []
    for key in sorted(grouped):
        rows = grouped[key]
        values = {canonical_bytes([r['value_numeric'], r['missing']]) for r in rows}
        if len(values) != 1:
            conflicts.extend(rows); continue
        item = dict(rows[0]); item['source_cells'] = [dict(r) for r in rows]
        clean.append(item)
    return clean, conflicts


def proof(path):
    return {'path': Path(path).relative_to(ROOT).as_posix(), 'sha256': sha(path)}


def identity_context():
    scope_path = ROOT / 'data/assessment_context/balkhash-alakol-kz-scope.json'
    scope = load_analysis_scope(scope_path)
    archives = [ROOT / 'output/basin-coverage/geoai-20261117/kazhydromet-climate/basin-meteo-stations.geojson',
                ROOT / 'output/basin-coverage/balkhash-alakol-kz-20261118/kazhydromet-climate-additions/basin-meteo-stations.geojson']
    options_path = ROOT / 'output/basin-coverage/geoai-20261117/climate/all-station-options.json'
    regions_path = options_path.with_name('region-station-options.json')
    stations = {}
    for archive in archives:
        for f in json.loads(archive.read_text(encoding='utf-8'))['features']:
            if not scope['basin'].covers(shape(f['geometry'])): continue
            props = f['properties']; code = props['station_id']
            if code in stations: raise ValueError('Duplicate reviewed station code')
            stations[code] = {**props, 'canonical_entity_id': 'ent_kazhydromet_meteo_' + code,
                              'coordinates': f['geometry']['coordinates']}
    options = next(x['options'] for x in json.loads(options_path.read_text(encoding='utf-8'))['selects'] if x['id'] == 'stn_vb')
    names = defaultdict(set)
    for code, option in options.items(): names[name_key(option['label'])].add(code)
    regions = json.loads(regions_path.read_text(encoding='utf-8'))
    return scope, stations, names, regions, [proof(p) for p in [scope_path, scope['boundary_path'], *archives, options_path, regions_path]]


def normalize(output=DEST):
    output = Path(output).resolve()
    if not output.is_relative_to(BASE.parent / 'cleaning-20261119'): raise ValueError('Require isolated cleaning namespace')
    output.parent.mkdir(parents=True, exist_ok=True)
    scope, stations, names, regions, identity_proofs = identity_context()
    counts = Counter(); schemas = {}; source_proofs = [proof(p) for p in [
        BASE / 'inventory/app_persona.json', BASE / 'persona/methodology-and-station-lists.json',
        ROOT / 'scripts/build_basin_climate_normals.py', Path(__file__).resolve()]]
    matched = set(); physical_candidates = []
    with tempfile.TemporaryDirectory(prefix='persona-', dir=output.parent) as tmp:
        temp = Path(tmp)
        with (temp / 'cells.jsonl').open('wb') as cells, (temp / 'quarantine.jsonl').open('wb') as quarantine, (temp / 'request-audit.jsonl').open('wb') as audit:
            for folder_name in FOLDERS:
                folder = BASE / folder_name; plan_path = folder / 'request-plan.json'
                plan = json.loads(plan_path.read_text(encoding='utf-8')); source_proofs.append(proof(plan_path))
                if sha(BASE / 'inventory/app_persona.json') != plan['inventory_sha256']: raise ValueError('Inventory SHA mismatch')
                for request in plan['requests']:
                    path = folder / 'raw' / (request['id'] + '.json'); receipt_path = path.with_name(path.name + '.proof.json')
                    receipt = json.loads(receipt_path.read_text(encoding='utf-8')); data = path.read_bytes(); raw = json.loads(data)
                    if hashlib.sha256(data).hexdigest() != receipt['sha256'] or len(data) != receipt['bytes']: raise ValueError('Raw SHA/size mismatch')
                    if receipt['request'] != request or receipt['requested_inputs'] != request['inputs'] or raw['source_inputs'] != request['inputs']: raise ValueError('Request identity mismatch')
                    if len(raw['rows']) != receipt['rows'] or len(raw['rows']) != raw['info']['recordsDisplay']: raise ValueError('Incomplete raw response')
                    source_proofs.extend([proof(path), proof(receipt_path)])
                    table = request['table']; paths = header_paths(raw.get('header_html')); period = period_metadata(table, request['inputs'])
                    schema = {'table': table, 'caption': raw.get('caption'), 'header_html': raw.get('header_html'), 'columns': paths}
                    schema_id = hashlib.sha256(canonical_bytes(schema)).hexdigest(); schemas[schema_id] = schema
                    region = request['inputs'].get('region_' + table, 'ALL')
                    counts['requests'] += 1; counts['raw_rows'] += len(raw['rows'])
                    if not raw['rows']: counts['empty_responses_not_absence'] += 1
                    audit.write(canonical_bytes({'source_path': path.relative_to(ROOT).as_posix(), 'source_sha256': receipt['sha256'], 'request': request,
                        'schema_id': schema_id, 'period': period, 'raw_rows': len(raw['rows']), 'status': 'EMPTY_RESPONSE_NOT_ABSENCE_PROOF' if not raw['rows'] else 'RAW_NORMALIZED_OR_QUARANTINED'}) + b'\n')
                    for row_index, row in enumerate(raw['rows']):
                        if not isinstance(row, list) or len(row) != len(paths) or not paths:
                            status = 'HEADER_ROW_WIDTH_MISMATCH'; code = None
                        else:
                            compact = re.sub(r'\s+', '', ' '.join(paths[0])).casefold()
                            if not any(label in compact for label in ('станци', 'station')): code, status = None, 'FIRST_COLUMN_NOT_CONFIRMED_STATION'
                            else: code, status = resolve_station(row[0], region, stations, names, regions)
                        if code is None:
                            counts['quarantine_rows'] += 1; counts['quarantine_' + status] += 1
                            quarantine.write(canonical_bytes({'source_sha256': receipt['sha256'], 'source_path': path.relative_to(ROOT).as_posix(), 'row_index': row_index,
                                'reason': status, 'raw_row': row, 'schema_id': schema_id}) + b'\n'); continue
                        matched.add(code); counts['matched_rows'] += 1
                        # Keep row qualifiers intact: threshold/year/season columns must not be mistaken for independent observations.
                        row_context = [{'column_index': i, 'header': paths[i], 'raw_value': value} for i, value in enumerate(row[1:], 1)
                                       if typed_cell(value, paths[i])['value_kind'] in ('date_component', 'categorical_code', 'source_text', 'unclassified_numeric')]
                        for column_index, value in enumerate(row[1:], 1):
                            cell = typed_cell(value, paths[column_index]); counts['cell_' + cell['value_kind']] += 1
                            cell.update({'source_cell_id': hashlib.sha256(canonical_bytes([receipt['sha256'], row_index, column_index])).hexdigest(),
                                'station_id': code, 'entity_id': stations[code]['canonical_entity_id'], 'scope_id': scope['scope_id'],
                                'source_station_name': row[0], 'identity_basis': status, 'table_id': table, 'schema_id': schema_id,
                                'source_header': paths[column_index], 'row_index': row_index, 'column_index': column_index,
                                'row_context': row_context, 'period': period, 'source_sha256': receipt['sha256'],
                                'source_request_current_partial_period': request.get('current_partial_period', False),
                                'completeness': 'NOT_ESTABLISHED_BY_SOURCE_TABLE_VALUE',
                                'source_path': path.relative_to(ROOT).as_posix(),
                                'observation_date': None, 'domain': 'meteorology_source_statistics',
                                'loader_eligible': False})
                            counts['cells'] += 1
                            cells.write(canonical_bytes(cell) + b'\n')
                            spec = physical_spec(table, paths[column_index], column_index)
                            if spec and (cell['missing'] or cell['value_numeric'] is not None):
                                # Historical headers often give months only; the exact reused adapter supplies units.
                                if not cell['missing'] and cell['value_numeric'] is None: continue
                                candidate = {**cell, **spec, 'row_context': [], 'domain': 'meteorology_climatology' if table.startswith('spr_') else 'meteorology_period_statistics'}
                                candidate['key'] = hashlib.sha256(canonical_bytes([code, spec['parameter_id'], period, spec['aggregation_period']])).hexdigest()
                                if spec['unit'] == 'mm' and candidate['value_numeric'] is not None and candidate['value_numeric'] < 0:
                                    counts['physical_negative_precipitation_rejected'] += 1
                                else: physical_candidates.append(candidate)
        clean, conflicts = reconcile_physical(physical_candidates)
        counts['physical_candidate_cells'] = len(physical_candidates)
        counts['physical_conflicting_cells_excluded'] = len(conflicts)
        counts['physical_observations'] = len(clean)
        counts['physical_numeric_observations'] = sum(r['value_numeric'] is not None for r in clean)
        counts['physical_missing_observations'] = sum(r['missing'] for r in clean)
        counts['physical_equivalent_duplicate_cells'] = len(physical_candidates) - len(conflicts) - len(clean)
        with (temp / 'physical-observations.jsonl').open('wb') as f:
            for record in clean:
                record['loader_eligible'] = True
                f.write(canonical_bytes(record) + b'\n')
        for filename, value in [('schemas.json', schemas), ('station-identities.json', stations), ('conflicts.json', conflicts)]:
            (temp / filename).write_bytes(canonical_bytes(value))
        artifacts = [{'name': p.name, 'sha256': sha(p), 'bytes': p.stat().st_size} for p in sorted(temp.iterdir())]
        manifest = {'schema_version': 1, 'status': 'NORMALIZED_SOURCE_CELLS_NOT_DWH_LOADED', 'scope_id': scope['scope_id'],
                    'boundary_sha256': scope['boundary_sha256'], 'station_count': len(matched), 'counts': dict(sorted(counts.items())),
                    'identity_proofs': identity_proofs, 'source_proofs': source_proofs, 'artifacts': artifacts,
                    'loader_contract': {'grain': 'source_table_cell', 'canonical_daily_observations': False,
                        'eligible_requires': ['known explicit unit/statistic', 'source-backed unique station', 'known source period', 'no row-dimension ambiguity', 'no conflicting candidate key'],
                        'physical_subset': 'physical-observations.jsonl: reviewed tables01/07/ej_01/ej_07/spr_temp_01/spr_precip_2_1; all conflicting keys removed; identical values consolidated with every source cell',
                        'conflict_policy': 'ALL conflicting physical candidate keys excluded before final output; cells.jsonl is a source-cell archive only and never loader-eligible',
                        'unknown_unit_policy': 'Typed source cell only; no fabricated physical parameter',
                        'historical_period': 'Variable station opening through2020 only for source temperature/precipitation chapters; no invented daily dates'},
                    'limitations': ['Empty responses do not prove source absence.', 'Source row dimensions retained; no inferred threshold/year/date combinations.',
                        'Global homonyms quarantined unless official regional selector resolves identity.', 'No DWH or KG writes.', 'Physical parameter catalog needs table-specific scientific review before ingestion.']}
        (temp / 'manifest.json').write_bytes(canonical_bytes(manifest))
        if output.exists():
            if {p.name: sha(p) for p in output.iterdir()} != {p.name: sha(p) for p in temp.iterdir()}: raise ValueError('Immutable normalization conflict')
            replay = True
        else:
            os.rename(temp, output); replay = False
        print(json.dumps({'output': str(output.relative_to(ROOT)), 'replay': replay, 'counts': manifest['counts'], 'stations': len(matched), 'manifest_sha256': sha(output / 'manifest.json')}))
        return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--output', type=Path, default=DEST)
    normalize(parser.parse_args().output)
