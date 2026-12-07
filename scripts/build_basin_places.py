"""Query public Overture Places by bbox, then exact full-basin polygon membership."""
from pathlib import Path
from datetime import datetime,timezone
from collections import Counter
import json
import sys
import requests
import duckdb
from shapely.geometry import shape,mapping
from shapely.ops import unary_union
from shapely import from_wkb
from shapely.strtree import STRtree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.build_basin_geoai_rasters import digest,save,validate_zones
OUT=ROOT/'output/basin-coverage/geoai-20261117/places'
BASE='https://stac.overturemaps.org'


def assign_zone(point,zones):
    matches=[identifier for identifier,polygon in zones if polygon.covers(point)]
    return min(matches) if matches else None


def fetch(url,path):
    response=requests.get(url,timeout=(20,60));response.raise_for_status()
    payload=response.json();save(path,payload);return payload


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    boundary=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson'
    scope=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf-8'))
    if digest(boundary)!=scope['boundary']['sha256']:raise ValueError('Boundary hash mismatch')
    basin=unary_union([shape(f['geometry']) for f in json.loads(boundary.read_text(encoding='utf-8'))['features']])
    zones_path=ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
    zones=json.loads(zones_path.read_text(encoding='utf-8'))['features'];validate_zones(zones,basin)
    zones=sorted([(str(f['properties']['HYBAS_ID']),shape(f['geometry'])) for f in zones])
    tree=STRtree([g for _,g in zones])
    root=fetch(BASE+'/catalog.json',OUT/'root-catalog.json');release=root['latest']
    fetch(f'{BASE}/{release}/catalog.json',OUT/'release-catalog.json')
    collection_url=f'{BASE}/{release}/places/place/collection.json'
    collection=fetch(collection_url,OUT/'places-collection.json')
    links=[x['href'] for x in collection['links'] if x['rel']=='item']
    if not 0<len(links)<=100:raise ValueError('Unexpected catalog partition count')
    sources=[]
    for i,url in enumerate(links):
        item=fetch(url,OUT/'catalog-items'/f'{i:04d}.json')
        if shape(item['geometry']).intersects(basin):
            asset=item['assets']['aws'];sources.append({'item_id':item['id'],'url':asset['href'],'full_remote_bytes':asset.get('file:size'),'metadata_path':str((OUT/'catalog-items'/f'{i:04d}.json').relative_to(ROOT)),'metadata_sha256':digest(OUT/'catalog-items'/f'{i:04d}.json')})
    if not sources:raise ValueError('No source partitions intersect basin')
    print(json.dumps({'release':release,'regional_partitions':len(sources)}),flush=True)
    connection=duckdb.connect()
    extension_directory=str(ROOT/'.runtime/duckdb_extensions').replace('\\','/')
    connection.execute('SET extension_directory=?',[extension_directory])
    connection.execute('INSTALL httpfs');connection.execute('LOAD httpfs')
    connection.execute("SET memory_limit='2GB'");connection.execute('SET threads=4')
    xmin,ymin,xmax,ymax=basin.bounds
    sql='''SELECT id, ST_AsWKB(geometry) AS geometry_wkb, names, basic_category, taxonomy,
           confidence, operating_status, addresses, sources, version
           FROM read_parquet(?)
           WHERE bbox.xmin <= ? AND bbox.xmax >= ? AND bbox.ymin <= ? AND bbox.ymax >= ?'''
    parameters=[[s['url'] for s in sources],xmax,xmin,ymax,ymin]
    save(OUT/'query.json',{'sql':sql,'parameters':parameters,'duckdb_version':duckdb.__version__,'scope':'bbox prefilter only; exact polygon filter follows'})
    relation=connection.execute(sql,parameters)
    columns=[c[0] for c in relation.description]
    rows=relation.fetchall()
    print(json.dumps({'bbox_rows':len(rows)}),flush=True)
    raw=[];features=[];counts=Counter();categories=Counter();countries=Counter();seen=set()
    for values in rows:
        row=dict(zip(columns,values));geometry=from_wkb(bytes(row.pop('geometry_wkb')))
        raw.append({'geometry':mapping(geometry),'properties':row})
        if geometry.geom_type!='Point':raise ValueError('Expected point feature')
        if not basin.covers(geometry):continue
        if row['id'] in seen:raise ValueError('Duplicate source stable ID')
        seen.add(row['id'])
        candidate_zones=[zones[int(i)] for i in tree.query(geometry,predicate='intersects')]
        zone=assign_zone(geometry,candidate_zones)
        if zone is None:raise ValueError('Basin point has no subbasin membership')
        props={'id':row['id'],'name':(row.get('names') or {}).get('primary'),
            'basic_category':row.get('basic_category'),'taxonomy':row.get('taxonomy'),
            'confidence':row.get('confidence'),'operating_status':row.get('operating_status'),
            'source_version':row.get('version'),'sources':row.get('sources'),
            'zone_id':zone,'countries':sorted({a.get('country') for a in row.get('addresses') or [] if a.get('country')})}
        features.append({'type':'Feature','id':row['id'],'geometry':mapping(geometry),'properties':props})
        counts[zone]+=1;categories[str(props['basic_category'])]+=1;countries.update(props['countries'])
    save(OUT/'bbox-query-rows.json',raw)
    features.sort(key=lambda f:f['id']);save(OUT/'basin-places.geojson',{'type':'FeatureCollection','features':features})
    stats=[{'zone_id':identifier,'place_count':counts[identifier]} for identifier,_ in zones]
    save(OUT/'zone-counts.json',stats)
    manifest={'dataset':'Overture Maps Places','release':release,'retrieved_at':datetime.now(timezone.utc).isoformat(),
        'collection_url':collection_url,'license':collection['license'],'license_url':'https://docs.overturemaps.org/attribution/',
        'boundary_sha256':digest(boundary),'zones_path':str(zones_path.relative_to(ROOT)),'zones_sha256':digest(zones_path),
        'regional_partitions':sources,'bbox_rows':len(rows),'basin_places':len(features),'zone_count':len(zones),
        'category_counts':dict(categories),'address_country_counts':dict(countries),'zone_counts':stats,
        'artifacts':{name:{'path':str((OUT/name).relative_to(ROOT)),'sha256':digest(OUT/name)} for name in ['root-catalog.json','release-catalog.json','places-collection.json','query.json','bbox-query-rows.json','basin-places.geojson','zone-counts.json']},
        'remote_full_files_downloaded':False,'query_method':'DuckDB HTTP GeoParquet bbox predicate pushdown followed by Shapely polygon covers',
        'boundary_tie_rule':'Point on shared subbasin edge assigned to smallest HYBAS_ID',
        'limitations':['Places database is not a census; counts do not imply completeness or absence of unmapped places.',
            'Coverage and source confidence vary geographically, especially across countries.',
            'Address country is source metadata, not inferred country geometry membership.',
            'Source-row extraction hash is not the hash of complete remote GeoParquet files.',
            'No operational status or business details independently verified; contact fields excluded.']}
    save(OUT/'manifest.json',manifest)
    print(json.dumps({'complete':True,'basin_places':len(features),'country_counts':dict(countries)}),flush=True)


if __name__=='__main__':main()
