"""Create a new Kazakhstan-only evidence GeoPackage from checked scope and DWH."""
import argparse,json,sys,math
from pathlib import Path
from datetime import datetime,timezone
import geopandas as gpd
from shapely.geometry import shape,Point,MultiPolygon,MultiLineString
from sqlalchemy import text,bindparam
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.basin_analysis_scope import load_analysis_scope
from scripts.package_basin_dwh_snapshot import package_database,export_rows,canonical,EXCLUDED
from scripts.scoped_water_energy_catalog import checked_path,sha,SCOPE,BASE

def read(path):return json.loads(Path(path).read_text(encoding='utf8'))
def coordinate_equal(a,b):
    def promote(g):
        if g.geom_type=='Polygon':return MultiPolygon([g])
        if g.geom_type=='LineString':return MultiLineString([g])
        return g
    return promote(a).equals_exact(promote(b),0)
def member_point(row,basin):
    evidence=row.get('evidence')or{};old=evidence.get('original_point_evidence')or{}
    coords=evidence.get('coordinates')
    if coords is None and old.get('longitude')is not None and old.get('latitude')is not None:coords=[old['longitude'],old['latitude']]
    if not isinstance(coords,(tuple,list))or len(coords)!=2:return None
    if any(isinstance(v,bool)or not isinstance(v,(int,float))or not math.isfinite(v)for v in coords):raise ValueError('Invalid reviewed point coordinates')
    if not -180<=coords[0]<=180 or not -90<=coords[1]<=90:raise ValueError('Invalid longitude/latitude order or range')
    point=Point(coords)
    return point if basin.covers(point)else None
def write_layer(target,name,features,key):
    ids=[str(key(f,i))for i,f in enumerate(features)]
    if len(set(ids))!=len(ids):raise ValueError('Duplicate packaged geometry ID')
    frame=gpd.GeoDataFrame({'source_id':ids,'properties_json':[canonical(f.get('properties')or{})for f in features]},geometry=[shape(f['geometry'])for f in features],crs=4326)
    if not frame.geometry.is_valid.all():raise ValueError('Invalid source geometry in '+name)
    frame.to_file(target,layer=name,driver='GPKG')
    actual=gpd.read_file(target,layer=name)
    if list(actual.source_id)!=ids or list(actual.properties_json)!=list(frame.properties_json)or any(not coordinate_equal(a,b)for a,b in zip(frame.geometry,actual.geometry)):raise ValueError('Exact geometry/properties readback differs: '+name)
    return {'features':len(frame),'coordinate_exact_readback':True,'properties_exact_readback':True}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--scope-manifest',type=Path,required=True);p.add_argument('--catalog',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--evidence',type=Path,action='append',default=[]);p.add_argument('--allow-partial',action='store_true');a=p.parse_args()
    scope=load_analysis_scope(a.scope_manifest);catalog=read(a.catalog);target=checked_path(a.output)
    if scope['scope_id']!=SCOPE or catalog['scope_id']!=SCOPE or catalog['boundary_sha256']!=scope['boundary_sha256']:raise ValueError('Wrong package scope')
    if not target.is_relative_to(ROOT/BASE)or target.exists():raise ValueError('New package path under new scope output required')
    pending=[r['id']for r in catalog['pipelines']if r['missing']]
    if pending and not a.allow_partial:raise ValueError('Pending source artifacts: '+str(pending))
    proofs=[catalog['scope_manifest'],*catalog['static_and_reference_evidence'],*[p for r in catalog['pipelines']for p in r['artifacts']]]
    for proof in proofs:
        if sha(checked_path(proof['path']))!=proof['sha256']:raise ValueError('Pinned package evidence changed: '+proof['path'])
    target.parent.mkdir(parents=True,exist_ok=True);temporary=target.with_suffix('.partial.gpkg')
    if temporary.exists():raise ValueError('Inspect existing partial package before retry')
    result={'scope_id':SCOPE,'boundary_sha256':scope['boundary_sha256'],'catalog_sha256':sha(a.catalog),'pending':pending,
        'geometry_layers':{},'tables':{},'source_proofs':list({r['path']:r for r in proofs}.values()),
        'limitations':['Kazakhstan-only research-derived management boundary, not a certified legal vector.',
            'Source routing is not observed flow or engineering connectivity.','Point geometry is emitted only from explicit reviewed coordinates inside this scope.',
            'Unknown station coordinates remain in canonical membership attributes; no invented locations.',
            'Rasters and instrument archives remain source-linked files; this package embeds context and provenance, not every raw pixel or time-series record.',
            'Verified package integrity does not certify complete history, universal valid pixels, or hydropower potential.']}
    result['geometry_layers']['basin_boundary']=write_layer(temporary,'basin_boundary',read(scope['boundary_path'])['features'],lambda f,i:SCOPE)
    result['geometry_layers']['analysis_zones']=write_layer(temporary,'analysis_zones',read(scope['zones_path'])['features'],lambda f,i:f['properties'][scope['zone_id_field']])
    for spec in scope['manifest']['references']:
        name=('subbasins_l'+str(spec['level']))if spec['source_name']=='HydroBASINS'else 'river_reaches'if spec['source_name']=='HydroRIVERS'else 'lake_polygons'
        path=checked_path(spec['path'])
        if sha(path)!=spec['sha256']:raise ValueError('Reference source changed')
        result['geometry_layers'][name]=write_layer(temporary,name,read(path)['features'],lambda f,i,k=spec['feature_id_field']:f['properties'][k])
    osm_folder=ROOT/BASE/'osm';osm=read(osm_folder/'manifest.json');osm_path=osm_folder/'basin-osm-context.geojson'
    if osm['boundary_sha256']!=scope['boundary_sha256']or not osm['water_energy_only']or sha(osm_path)!=osm['geojson_sha256']:raise ValueError('OSM scope/source proof mismatch')
    osm_features=read(osm_path)['features']
    if len(osm_features)!=osm['basin_features']or any(not scope['basin'].buffer(1e-9).covers(shape(f['geometry']))for f in osm_features):raise ValueError('OSM geometry outside scope')
    supported={'Point','LineString','MultiLineString','Polygon','MultiPolygon'}
    if any(f['geometry']['type']not in supported for f in osm_features):raise ValueError('Unsupported OSM geometry must be explicitly reviewed; no silent omissions')
    for kind,types in [('points',{'Point'}),('lines',{'LineString','MultiLineString'}),('polygons',{'Polygon','MultiPolygon'})]:
        features=[f for f in osm_features if f['geometry']['type']in types]
        if features:result['geometry_layers']['osm_water_energy_'+kind]=write_layer(temporary,'osm_water_energy_'+kind,features,lambda f,i:f['properties']['osm_ref'])
    result['osm_license']={'attribution':'© OpenStreetMap contributors','license':'ODbL-1.0','url':'https://www.openstreetmap.org/copyright','source_features':len(osm_features),'census_completeness':None}
    from backend.analytics.service import engine
    db=engine()
    try:
      with db.connect().execution_options(isolation_level='REPEATABLE READ')as live:
        live.execute(text('SET TRANSACTION READ ONLY'))
        memberships=[dict(r)for r in live.execute(text('SELECT * FROM bridge_basin_scope_entity WHERE scope_id=:scope ORDER BY entity_id'),{'scope':SCOPE}).mappings()]
        points=[];unknown=[]
        for row in memberships:
            if row['boundary_sha256']!=scope['boundary_sha256']:raise ValueError('Membership boundary mismatch')
            if (row.get('metadata')or{}).get('entity_type')not in ('hydropower_plant','hydrological_station','meteorological_station'):continue
            point=member_point(row,scope['basin'])
            if point is None:unknown.append(row['entity_id']);continue
            from shapely.geometry import mapping
            points.append({'type':'Feature','geometry':mapping(point),'properties':row})
        if points:result['geometry_layers']['reviewed_point_assets']=write_layer(temporary,'reviewed_point_assets',points,lambda f,i:f['properties']['entity_id'])
        result['point_assets_without_supported_geometry']=unknown
        with package_database(temporary)as out:
            def export(name,sql,key,params=None):result['tables'][name]=export_rows(out,name,live.execute(text(sql),params or {'scope':SCOPE}).mappings(),key)
            context_sql="SELECT * FROM fact_basin_geoai_context WHERE scope_id=:scope AND metric NOT IN ('intersecting_building_footprints','overture_place_count') ORDER BY reference_feature_id,asset_id,metric"
            expected={('HydroBASINS:'+z if z.isdigit()else z)for z in scope['zone_ids']}
            actual=live.execute(text('SELECT DISTINCT reference_feature_id,boundary_sha256 FROM fact_basin_geoai_context WHERE scope_id=:scope'),{'scope':SCOPE}).all()
            if {r[0]for r in actual}!=expected or {r[1]for r in actual}!={scope['boundary_sha256']}:raise ValueError('Exact 218-zone context identity mismatch')
            export('water_energy_context',context_sql,lambda r:json.dumps([r['reference_feature_id'],r['asset_id'],r['metric']]))
            export('context_source_documents','SELECT d.* FROM dim_document d WHERE EXISTS (SELECT 1 FROM fact_basin_geoai_context c WHERE c.scope_id=:scope AND c.asset_id=d.asset_id) ORDER BY d.asset_id',lambda r:r['asset_id'])
            result['tables']['reviewed_basin_membership']=export_rows(out,'reviewed_basin_membership',memberships,lambda r:r['entity_id'])
            for name,key in [('dim_entity','entity_id'),('dim_energy_facility','entity_id'),('fact_basin_water_resource','evidence_id')]:
                export(name,f'SELECT t.* FROM {name} t WHERE EXISTS (SELECT 1 FROM bridge_basin_scope_entity b WHERE b.scope_id=:scope AND b.entity_id=t.entity_id) ORDER BY t.{key}',lambda r,k=key:r[k])
            export('basin_water_source','SELECT s.* FROM basin_water_source s WHERE EXISTS (SELECT 1 FROM fact_basin_water_resource f JOIN bridge_basin_scope_entity b ON b.entity_id=f.entity_id WHERE f.source_id=s.source_id AND b.scope_id=:scope) ORDER BY s.source_id',lambda r:r['source_id'])
            export('source_reference_topology','SELECT * FROM bridge_reviewed_basin_topology WHERE scope_id=:scope ORDER BY subject_id,predicate,object_id',lambda r:r['edge_sha256'])
            export('reviewed_source_references','SELECT * FROM reviewed_basin_reference_feature WHERE scope_id=:scope ORDER BY reference_feature_id',lambda r:r['reference_feature_id'])
            export('jrc_zone_months','SELECT * FROM reviewed_basin_jrc_month WHERE scope_id=:scope ORDER BY zone_id,month,dataset_version',lambda r:json.dumps([r['zone_id'],r['month'],r['dataset_version']]))
            export('jrc_waterbody_months','SELECT * FROM reviewed_basin_jrc_waterbody WHERE scope_id=:scope ORDER BY reference_feature_id,month,dataset_version',lambda r:json.dumps([r['reference_feature_id'],r['month'],r['dataset_version']]))
            evidence={str(checked_path(p['path']))for p in proofs}|{str(checked_path(a.catalog)),*[str(checked_path(p))for p in a.evidence]}
            rows=[{'path':Path(p).relative_to(ROOT).as_posix(),'sha256':sha(p),'payload':read(p)}for p in sorted(evidence)]
            result['tables']['source_and_scope_audits']=export_rows(out,'source_and_scope_audits',rows,lambda r:r['path'])
            rdf=[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'format':'application/n-triples','content':p.read_text(encoding='utf8')}for p in sorted((ROOT/BASE/'ontology').glob('*/projection.nt'))]
            result['tables']['ontology_publications']=export_rows(out,'ontology_publications',rdf,lambda r:r['path'])
            result['fact_observation_count']=live.scalar(text('SELECT count(*) FROM fact_observation'))
            if out.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('Package integrity failed')
            out.commit()
      temporary.replace(target)
      result.update(status='PARTIAL_PACKAGE_VERIFIED'if pending else 'BOUNDED_PACKAGE_VERIFIED',generated_at=datetime.now(timezone.utc).isoformat(),geopackage={'path':target.relative_to(ROOT).as_posix(),'sha256':sha(target),'bytes':target.stat().st_size})
      target.with_suffix('.manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(result))
    finally:db.dispose()

if __name__=='__main__':main()
