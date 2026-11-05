"""Add exact source topology in a separate scope table; originals are immutable."""
from pathlib import Path
import argparse
from collections import Counter
import hashlib
import json
import sys
from sqlalchemy import event,text
from shapely.geometry import shape

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
SCOPE='ili-balkhash-connected-v1'


def build_topology(rows, canonical_bridges=()):
    by_id={};rivers={};l12={};parents={};edges=[];issues=[]
    counts=Counter({key:0 for key in ('outlets','unresolved_next_down','unresolved_l12',
        'unresolved_l7','excluded_non_id_canonical_bridges','unresolved_canonical_bridges')})
    for row in rows:
        key=row['reference_feature_id']
        if key in by_id:raise ValueError('Duplicate source identity')
        by_id[key]=row
        props=row['properties']
        if isinstance(props,str):props=json.loads(props);row['properties']=props
        identifier=str(row['source_feature_id'])
        if row['feature_type']=='river_reach':rivers[identifier]=row
        elif row['feature_type']=='subbasin_l12':l12[identifier]=row
        elif row['feature_type']=='subbasin_l7':
            pfaf=str(props['PFAF_ID'])
            if len(pfaf)!=7 or pfaf in parents:raise ValueError('Invalid or ambiguous PFAF parent')
            parents[pfaf]=row
    def link(subject,predicate,target,field,value):
        proof={k:subject[k] for k in ('source_name','source_feature_id','source_asset_id','source_sha256','boundary_sha256')}
        proof.update(source_field=field,source_value=value,target_source_sha256=target['source_sha256'],
                     semantics='SOURCE_REFERENCE_TOPOLOGY_NOT_OBSERVED_FLOW_OR_CAUSAL_EFFECT')
        edges.append(dict(subject_id=subject['reference_feature_id'],predicate=predicate,
                          object_id=target['reference_feature_id'],evidence=proof))
    downstream={}
    for identifier,row in sorted(rivers.items()):
        p=row['properties'];target=str(p.get('NEXT_DOWN') or 0)
        if target=='0':counts['outlets']+=1
        elif target in rivers:
            downstream[identifier]=target
            predicate='SOURCE_VIRTUAL_DOWNSTREAM' if p.get('ENDORHEIC')==2 else 'SOURCE_NEXT_DOWN'
            link(row,predicate,rivers[target],'NEXT_DOWN',target)
        else:counts['unresolved_next_down']+=1;issues.append({'subject_id':row['reference_feature_id'],'field':'NEXT_DOWN','unresolved_source_id':target})
        parent=str(p.get('HYBAS_L12'))
        if parent in l12:link(row,'SOURCE_SUBBASIN_L12',l12[parent],'HYBAS_L12',parent)
        else:counts['unresolved_l12']+=1;issues.append({'subject_id':row['reference_feature_id'],'field':'HYBAS_L12','unresolved_source_id':parent})
    done=set()
    for start in downstream:
        seen=set();node=start
        while node in downstream and node not in done:
            if node in seen:raise ValueError('Source downstream cycle detected')
            seen.add(node);node=downstream[node]
        done.update(seen)
    for row in l12.values():
        pfaf=str(row['properties'].get('PFAF_ID'))
        if len(pfaf)==12 and pfaf[:7] in parents:
            parent=parents[pfaf[:7]]
            if row.get('geometry') and parent.get('geometry'):
                child_shape=shape(row['geometry']);parent_shape=shape(parent['geometry'])
                outside=child_shape.difference(parent_shape).area/child_shape.area
                if outside>1e-6:raise ValueError('PFAF hierarchy contradicts source geometry')
            else:outside=None
            link(row,'SOURCE_PFAF_PARENT_L7',parent,'PFAF_ID',pfaf)
            edges[-1]['evidence']['source_geometry_outside_parent_fraction']=outside
        else:counts['unresolved_l7']+=1;issues.append({'subject_id':row['reference_feature_id'],'field':'PFAF_ID','unresolved_source_id':pfaf})
    for bridge in canonical_bridges:
        if bridge['match_method']!='STABLE_HYDROLAKES_ID' or bridge['validation_status']!='VALIDATED':
            counts['excluded_non_id_canonical_bridges']+=1;continue
        target=by_id.get(bridge['target_reference_id'])
        if not target:counts['unresolved_canonical_bridges']+=1;continue
        edges.append({'subject_id':bridge['entity_id'],'predicate':'SOURCE_ID_HAS_REFERENCE_GEOMETRY',
            'object_id':target['reference_feature_id'],'evidence':{**{k:target[k] for k in ('source_name','source_feature_id','source_asset_id','source_sha256','boundary_sha256')},
            'match_method':bridge['match_method'],'original_bridge_evidence':bridge.get('evidence'),
            'semantics':'EXISTING_VALIDATED_STABLE_SOURCE_ID_NOT_NAME_MATCH'}})
    for edge in edges:
        edge['edge_sha256']=hashlib.sha256(json.dumps(edge,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    nodes=[{k:r[k] for k in ('reference_feature_id','feature_type','source_name','source_feature_id',
        'source_asset_id','source_sha256','boundary_sha256')} for r in rows]
    for identifier in sorted({e['subject_id'] for e in edges if e['predicate']=='SOURCE_ID_HAS_REFERENCE_GEOMETRY'}):
        nodes.append({'entity_id':identifier,'feature_type':'canonical_entity'})
    counts.update(nodes=len(nodes),edges=len(edges),cycles=0)
    return {'scope_id':SCOPE,'causal_inference_allowed':False,'counts':dict(counts),
        'predicates':dict(Counter(e['predicate'] for e in edges)),'nodes':nodes,'edges':edges,'unresolved':issues,
        'limitations':['Source topology does not establish measured water transfer or HPP impacts.',
            'Outlets are source NEXT_DOWN=0; missing references are unresolved, not outlets.',
            'Canonical bridges require existing validated stable HydroLAKES IDs.']}


def offline_rows():
    manifest=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-reference.json').read_text())
    rows=[]
    for artifact in manifest['artifacts']:
        path=ROOT/artifact['path'];raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=artifact['sha256']:raise ValueError('Source artifact hash mismatch')
        for f in json.loads(raw)['features']:
            props=f['properties'];source=artifact['source_name'];identifier=str(props[artifact['feature_id_field']])
            kind=f"subbasin_l{artifact['level']}" if source=='HydroBASINS' else 'river_reach' if source=='HydroRIVERS' else 'lake_polygon'
            rows.append(dict(reference_feature_id=source+':'+identifier,source_feature_id=identifier,source_name=source,
                feature_type=kind,properties=props,geometry=f['geometry'] if source=='HydroBASINS' else None,source_asset_id=artifact['source_asset_id'],
                source_sha256=artifact['source_sha256'],boundary_sha256=manifest['boundary_sha256']))
    return rows


def run(offline=False,apply=False):
    if offline and apply:raise ValueError('Offline graphs cannot be applied')
    db=None;bridges=[]
    if offline:rows=offline_rows()
    else:
        from backend.analytics.service import engine
        db=engine()
        @event.listens_for(db,'do_connect')
        def bounded_connect(dialect,record,args,params):params['connect_timeout']=8
        with db.connect() as c:
            c.execute(text("SET statement_timeout='15000ms'"))
            rows=[dict(r) for r in c.execute(text('''SELECT reference_feature_id,source_feature_id,source_name,
                feature_type,properties,source_asset_id,source_sha256,boundary_sha256,
                CASE WHEN feature_type IN ('subbasin_l7','subbasin_l12') THEN geometry ELSE NULL END AS geometry
                FROM reviewed_basin_reference_feature WHERE scope_id=:scope
                ORDER BY reference_feature_id LIMIT 30001'''),{'scope':SCOPE}).mappings()]
            if not rows or len(rows)>30000:raise ValueError('Empty or oversized reviewed source scope')
            bridges=[dict(r) for r in c.execute(text('''SELECT b.entity_id,b.match_method,b.validation_status,b.evidence,
                r.reference_feature_id AS target_reference_id FROM bridge_canonical_hydro_reference b
                JOIN dim_basin_reference_feature old ON old.reference_feature_id=b.reference_feature_id
                JOIN reviewed_basin_reference_feature r ON r.source_name=old.source_name
                  AND r.source_feature_id=old.source_feature_id AND r.scope_id=:scope
                ORDER BY b.entity_id,r.reference_feature_id LIMIT 10001'''),{'scope':SCOPE}).mappings()]
            if len(bridges)>10000:raise ValueError('Canonical bridge limit exceeded')
    result=build_topology(rows,bridges);result['canonical_bridge_audit']='UNAVAILABLE_OFFLINE' if offline else 'LIVE_EXACT_SOURCE_ID_REVIEW'
    result['applied']=False
    if apply:
        with db.begin() as c:
            c.execute(text("SET statement_timeout='15000ms'"))
            c.execute(text('''CREATE TABLE IF NOT EXISTS bridge_reviewed_basin_topology (
                scope_id TEXT NOT NULL,subject_id TEXT NOT NULL,predicate TEXT NOT NULL,object_id TEXT NOT NULL,
                evidence_json JSONB NOT NULL,edge_sha256 TEXT NOT NULL,
                PRIMARY KEY(scope_id,subject_id,predicate,object_id))'''))
            old={tuple(r[:3]):r[3] for r in c.execute(text('SELECT subject_id,predicate,object_id,edge_sha256 FROM bridge_reviewed_basin_topology WHERE scope_id=:s'),{'s':SCOPE})}
            batch=[]
            for e in result['edges']:
                key=e['subject_id'],e['predicate'],e['object_id']
                if key in old and old[key]!=e['edge_sha256']:raise ValueError('Existing topology fingerprint conflict')
                if key not in old:batch.append({**e,'scope_id':SCOPE,'evidence_json':json.dumps(e['evidence'],ensure_ascii=False)})
            for i in range(0,len(batch),1000):
                c.execute(text('''INSERT INTO bridge_reviewed_basin_topology VALUES
                    (:scope_id,:subject_id,:predicate,:object_id,CAST(:evidence_json AS JSONB),:edge_sha256)'''),batch[i:i+1000])
            result['inserted']=len(batch);result['applied']=True
    if db:db.dispose()
    output=ROOT/'output/basin-coverage';output.mkdir(parents=True,exist_ok=True)
    target=output/('topology-offline.json' if offline else 'topology.json')
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('nodes','edges','unresolved')}))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--offline',action='store_true');parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();run(args.offline,args.apply)
