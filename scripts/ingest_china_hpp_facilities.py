"""Project new source-reviewed HPP identities into the existing energy dimension."""
from pathlib import Path
import json
import sys
from sqlalchemy import MetaData,Table,select,text

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.ingest_china_hydropower import prepare,OUT,save


def facility_rows(records):
    rows=[]
    for item in records:
        if item['mode']!='NEW':continue
        entity=item['row'];m=entity['metadata'];ready=m['map_ready'] and m['location_accuracy_source']=='exact'
        lon,lat=m['coordinate_candidate']['coordinates']
        rows.append({'entity_id':entity['entity_id'],'facility_type':'hydropower_plant','source_type':'gem_manual_snapshot',
                     'gem_location_id':m['gem_location_id'],'capacity_mw':m['capacity_mw_source_snapshot'],
                     'facility_status':m['status_source_snapshot'],'technology':m['technology_source_snapshot'],
                     'latitude':lat if ready else None,'longitude':lon if ready else None,
                     'coordinate_crs':'EPSG:4326' if ready else None,
                     'coordinate_mode':'provider_exact_facility_point' if ready else 'approximate_candidate_not_published',
                     'location_accuracy':m['location_accuracy_source'],'map_ready':ready,
                     'local_area':m['local_area_source_snapshot'],'wiki_url':m['source_wiki_url'],
                     'metadata':{**m,'source_name':'GEM Global Hydropower Tracker','source_row':m['source_excel_row'],
                                 'canonical_registration_status':'SOURCE_IDENTITY_REVIEWED',
                                 'capacity_semantics':'Reported provider specification at source research date; announced capacity is planned, not operating capacity',
                                 'unit':'MW'}})
    return rows


def apply_rows(rows,db):
    with db.begin()as c:
        table=Table('dim_energy_facility',MetaData(),autoload_with=c);pending=[]
        for row in rows:
            old=c.execute(select(table).where(table.c.entity_id==row['entity_id'])).mappings().first()
            if old:
                for k,v in row.items():
                    previous=json.loads(old[k]) if isinstance(v,dict) and isinstance(old[k],str) else old[k]
                    if previous!=v:raise ValueError('Existing energy dimension differs; no overwrite permitted')
            else:pending.append(row)
        if pending:c.execute(table.insert(),pending)
        return len(pending)


def main():
    from backend.analytics.service import engine
    db=engine()
    try:
        _,records,_=prepare(db);rows=facility_rows(records)
        with db.connect()as c:
            before=set(c.execute(text('select row_to_json(f)::text from dim_energy_facility f')).scalars())
            observations=c.execute(text('select count(*) from fact_observation')).scalar_one()
        first=apply_rows(rows,db);repeat=apply_rows(rows,db)
        with db.connect()as c:
            after=set(c.execute(text('select row_to_json(f)::text from dim_energy_facility f')).scalars())
            now=c.execute(text('select count(*) from fact_observation')).scalar_one()
        if not before.issubset(after) or repeat or observations!=now:raise ValueError('Preservation or replay failure')
        save(OUT/'energy-facility-payload.json',rows)
        result={'status':'VERIFIED','inserted_facilities':first,'replay_inserted':repeat,'old_rows_preserved':len(before),
                'facility_total':len(after),'source_capacity_records':len(rows),'observations_unchanged':now,
                'existing_three_capacities_untouched':True,'approximate_coordinates_not_promoted':True}
        save(OUT/'energy-facility-ingestion.json',result);print(json.dumps(result))
    finally:db.dispose()


if __name__=='__main__':main()
