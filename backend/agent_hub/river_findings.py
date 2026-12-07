"""Canonical statistical findings presented to AI-Su for selection, not rewriting."""
import calendar


def number(value, signed=False):
    return format(float(value), '+.2f' if signed else '.2f').replace('.', ',')


def build_findings(evidence, metadata):
    stations={r['station_entity_id']:r for r in evidence.get('stations',[])}
    latest={}
    for row in evidence.get('annual_statistics',[]):
        key=(row['entity_id'],row['parameter_name'],row['unit'])
        if key not in latest or row['year']>latest[key]['year']:latest[key]=row
    findings=[]
    def add(kind,statement,station_id=None):
        station=stations.get(station_id,{})
        refs=([station_id] if station_id else [])+([station['relation_id']] if station.get('relation_id') else [])
        findings.append({'id':f'F{len(findings)+1}','kind':kind,'statement':statement,'source_refs':refs or ['source_bound_river_statistics_v1']})
    labels={'discharge':'расход','water_level':'уровень'}
    units={'m3/s':'м³/с','cm':'см'}
    for row in list(latest.values())[:14]:
        station=stations.get(row['entity_id'],{})
        value=number(row['average_value']) if row.get('average_value') is not None else 'нет пригодных значений'
        expected=366 if calendar.isleap(row['year']) else 365
        full=row['valid_days']==expected and row.get('expected_days')==expected
        label=labels.get(row['parameter_name'],row['parameter_name'])
        unit=units.get(row['unit'],row['unit'])
        datum=' относительно местного нуля поста' if row['parameter_name']=='water_level' else ''
        if full:
            statement=f"средний {label} за {row['year']} год — {value} {unit}{datum} (данные за {expected} дней)."
        else:
            statement=(f"средний {label} за доступные дни ({row.get('period_start')} — {row.get('period_end')}) — "
                       f"{value} {unit}{datum}; данные за {row['valid_days']} из {expected} дней года. Это не среднее за полный год.")
        add('complete_year' if full else 'observed_period',f"{station.get('station_name',row['entity_id'])}: {statement}",row['entity_id'])
    for row in (evidence.get('comparisons') or [])[:4]:
        add('complete_year_comparison',f"{row['station_name']}: {labels.get(row['parameter_name'],row['parameter_name'])}, "
            f"полные {row['previous_year']} и {row['year']} годы: {number(row['previous_mean'])} → {number(row['mean'])} {units.get(row['unit'],row['unit'])}; "
            f"изменение {number(row['change'],True)} {units.get(row['unit'],row['unit'])}. Это сравнение двух лет, а не доказательство долгосрочного тренда.",row['entity_id'])
    add('quality',f"Противоречивых суточных групп исключено: {metadata.get('conflicting_daily_groups_excluded',0)}. "
        'Расходы и уровни разных постов не усреднялись между собой.')
    add('unavailable','Подтверждённого ряда площади водного зеркала и объёма воды для этой реки нет в выбранных доказательствах. Расход не преобразован в запас воды.')
    return findings
