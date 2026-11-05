"""Build an offline, self-contained scientific evidence explorer from local publications.

Generated data/HTML belong only in ignored output/basin-coverage/explorer.
No network calls, fabricated coordinates or inferred causal links.
"""
from __future__ import annotations
import hashlib
import json
import math
from datetime import datetime,timezone
from pathlib import Path
from shapely.geometry import shape,Point

ROOT=Path(__file__).resolve().parents[1]


def safe_json(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')


def public(value):
    if isinstance(value,dict):return {k:public(v) for k,v in value.items() if k not in {'local_path','archive_path','path','text_path','reader_windows'}}
    if isinstance(value,list):return [public(v) for v in value]
    return value


def project(lon,lat):return ((lon-72.25)*74,(49.5-lat)*102)


def member_point(member,conflicts):
    if any(c.get('original_entity_id')==member['entity_id'] for c in conflicts):return None
    e=member.get('evidence') or {};lon=e.get('longitude');lat=e.get('latitude')
    if (isinstance(lon,(int,float)) and isinstance(lat,(int,float)) and math.isfinite(lon)
            and math.isfinite(lat) and -180<=lon<=180 and -90<=lat<=90):return Point(lon,lat)
    return None


def path_data(geometry):
    kind=geometry['type'];coords=geometry.get('coordinates',[])
    def line(points,closed=False):
        return 'M'+'L'.join(f'{x:.2f},{y:.2f}' for x,y in (project(*p[:2]) for p in points))+('Z' if closed else '') if points else ''
    if kind=='Polygon':return ''.join(line(r,True) for r in coords)
    if kind=='MultiPolygon':return ''.join(line(r,True) for p in coords for r in p)
    if kind=='LineString':return line(coords)
    if kind=='MultiLineString':return ''.join(line(p) for p in coords)
    return ''


def build(root=ROOT):
    root=Path(root);inputs={}
    def read(name,default=None):
        p=root/name
        if not p.exists():return default
        raw=p.read_bytes();inputs[name]=hashlib.sha256(raw).hexdigest();return json.loads(raw)
    scope=read('data/assessment_context/ili-balkhash-full-scope.json',{})
    sub=read('output/basin-coverage/hydrobasins-l7-full-connected.geojson',{'features':[]})
    rivers=read('output/basin-coverage/hydrorivers-full-connected.geojson',{'features':[]})
    lakes=read('output/basin-coverage/hydrolakes-full-connected.geojson',{'features':[]})
    topology=read('output/basin-coverage/topology.json',{})
    climate=read('data/assessment_context/ili_balkhash_precipitation.json',{})
    satellite=read('data/assessment_context/ili_balkhash_basin_satellite_manifest.json',{})
    legacy=read('data/assessment_context/ili_balkhash_satellite_manifest.json',{})
    water=read('data/assessment_context/ili_balkhash_water_resources.json',{})
    dossiers=read('output/assessment-evidence/dossiers.json',[])
    hpp_sources=read('data/assessment_context/ili_balkhash_hpp_sources.json',{})
    conflicts=read('data/assessment_context/hpp_identity_conflicts_20261105.json',{}).get('conflicts',[])
    population=read('data/assessment_context/ili_balkhash_population_manifest.json',None)
    if population and population.get('boundary_sha256')!=scope.get('boundary',{}).get('sha256'):
        population={'status':'GEOMETRY_MISMATCH','records':[],'sources':[]}
    jrc_water=read('data/assessment_context/ili_balkhash_jrc_waterbodies.json',None)
    if jrc_water and jrc_water.get('boundary_sha256')!=scope.get('boundary',{}).get('sha256'):
        jrc_water={'status':'GEOMETRY_MISMATCH','records':[],'sources':[]}
    jrc=read('data/assessment_context/ili_balkhash_jrc_manifest.json',None)
    if jrc is None:
        partial=[read(p.relative_to(root).as_posix()) for p in sorted((root/'data/assessment_context/jrc_v15').glob('????-??.json'))]
        if partial:
            jrc={'status':'PARTIAL_LOCAL_MONTHS','observations':[r for m in partial for r in m.get('records',[])],
                'sources':[{**s,'month':m.get('month')} for m in partial for s in m.get('sources',[])],
                'method':partial[0].get('method'),'boundary_sha256':partial[0].get('boundary_sha256')}
    if jrc and jrc.get('boundary_sha256')!=scope.get('boundary',{}).get('sha256'):
        jrc={'status':'GEOMETRY_MISMATCH','observations':[],'sources':[]}
    subs=[]
    for f in sub['features']:
        p=f['properties'];g=shape(f['geometry'])
        subs.append({'id':str(p['HYBAS_ID']),'next':str(p['NEXT_DOWN']),'area':p['SUB_AREA'],
            'path':path_data(g.simplify(.006,preserve_topology=True).__geo_interface__)})
    hpps=[]
    for m in scope.get('canonical_members',[]):
        if m['entity_type']!='hydropower_plant':continue
        e=m.get('evidence') or {};longitude=e.get('longitude');latitude=e.get('latitude')
        point=member_point(m,conflicts)
        basin_id=next((str(f['properties']['HYBAS_ID']) for f in sub['features'] if shape(f['geometry']).covers(point)),None) if point else None
        hpps.append({'id':m['entity_id'],'name':m['canonical_name'],'country':m.get('country'),
            'point':project(longitude,latitude) if point else None,'subbasin':basin_id,
            'facility_scope':m.get('facility_scope'),'proof':public(e),'membership_basis':m.get('membership_basis')})
        hpps[-1]['planned']=m.get('facility_scope')=='PLANNED_PROJECT' or any(c.get('new_project_entity_id')==m['entity_id'] for c in conflicts)
    river_paths={'major':[],'minor':[]}
    for f in rivers['features']:
        target='major' if f['properties'].get('ORD_STRA',0)>=4 else 'minor'
        river_paths[target].append(path_data(shape(f['geometry']).simplify(.004,preserve_topology=True).__geo_interface__))
    lake_rows=[{'id':'HydroLAKES:'+str(f['properties']['Hylak_id']),'name':f['properties'].get('Lake_name'),
        'path':path_data(shape(f['geometry']).simplify(.002,preserve_topology=True).__geo_interface__)} for f in lakes['features']]
    docs={}
    for d in dossiers if isinstance(dossiers,list) else dossiers.get('dossiers',[]):
        entity=d.get('entity') or {};identifier=entity.get('entity_id') or d.get('entity_id')
        if identifier:docs[identifier]={'relations':public(d.get('relations',[])),'sources':public(d.get('sources',[])),
            'gaps':public(d.get('gaps',[])),'records':[public(r) for r in d.get('records',[]) if r.get('metric')!='satellite_water_area']}
    source_index={s['source_id']:public(s) for s in hpp_sources.get('sources',[])}
    for f in hpp_sources.get('facts',[]):
        identifier=f.get('entity_id')
        if identifier:
            d=docs.setdefault(identifier,{'relations':[],'sources':[],'gaps':[],'records':[]})
            d['records'].append(public(f));s=source_index.get(f.get('source_id'))
            if s and s not in d['sources']:d['sources'].append(s)
    return {'generated_at':datetime.now(timezone.utc).isoformat(),'inputs':inputs,'scope':public(scope.get('boundary',{})),
        'subs':subs,'rivers':{k:''.join(v) for k,v in river_paths.items()},'river_count':len(rivers['features']),
        'lakes':lake_rows,'hpps':hpps,'edges':public([e for e in topology.get('edges',[]) if e['subject_id'].startswith('ent_') or e['object_id'].startswith('ent_')]),
        'topology_counts':topology.get('counts',{}),'climate':public(climate),'satellite':public(satellite),
        'legacy':public(legacy),'water':public(water),'dossiers':docs,'jrc':public(jrc),
        'population':public(population),'identity_conflicts':public(conflicts),'jrc_water':public(jrc_water),
        'limitations':['Reference topology is not measured flow or causality.','Satellite water area is not reservoir storage or hydropower.',
            'Map geometry is simplified for display; all scientific source hashes are retained.']}


HTML=r'''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Или–Балхаш · Атлас доказательств</title>
<style>
:root{color-scheme:dark;--bg:#0B0C0A;--panel:#151610;--line:#35372d;--ink:#eeeee5;--muted:#a3a69a;--signal:#FFB800}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:13px/1.5 'IBM Plex Mono','Consolas',monospace;font-variant-numeric:tabular-nums}button,select,input{font:inherit;color:inherit;background:var(--panel);border:1px solid var(--line);padding:8px;cursor:pointer}button:hover,button:focus-visible,select:focus-visible{border-color:var(--signal);outline:1px solid var(--signal)}a{color:var(--signal);overflow-wrap:anywhere}header{padding:24px 30px 18px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;gap:25px;align-items:end}h1{font-size:32px;line-height:1.1;margin:5px 0 10px;font-weight:500;letter-spacing:-1.3px}h2{font-size:20px;font-weight:500;line-height:1.3;margin:4px 0 15px}h3{font-size:13px;font-weight:500;color:var(--signal);margin:23px 0 9px}.eyebrow,.muted{color:var(--muted)}.eyebrow{font-size:11px;letter-spacing:1.5px}.stats{display:flex;gap:26px}.stat strong{display:block;font-size:28px;font-weight:500}.stat span{font-size:11px;color:var(--muted)}.workspace{display:grid;grid-template-columns:minmax(0,1fr) 370px;min-height:750px}main{position:relative;border-right:1px solid var(--line)}.tools{display:flex;flex-wrap:wrap;gap:12px;align-items:center;padding:14px 22px;border-bottom:1px solid var(--line);font-size:11px}.tools label{display:flex;gap:5px;align-items:center}.tools input{accent-color:var(--signal)}#map{display:block;width:100%;height:580px;background:var(--bg);touch-action:none;cursor:grab}#map.dragging{cursor:grabbing}.sub{fill:#24261c;stroke:#5a5d4b;stroke-width:.6;vector-effect:non-scaling-stroke;cursor:pointer}.sub:hover,.sub.selected{stroke:var(--signal);stroke-width:2}.river{fill:none;stroke:#969b7d;stroke-width:.65;opacity:.65;vector-effect:non-scaling-stroke;pointer-events:none}.river.minor{stroke-width:.32;opacity:.4;display:none}.lake{fill:#bbbda9;stroke:#d7d9ca;stroke-width:.5;vector-effect:non-scaling-stroke;cursor:pointer}.hpp{fill:var(--bg);stroke:var(--signal);stroke-width:2;vector-effect:non-scaling-stroke;cursor:pointer}.hpp:hover{fill:var(--signal)}.mapnote{padding:10px 22px;border-top:1px solid var(--line);color:var(--muted);font-size:11px;display:flex;justify-content:space-between;gap:12px}.zoom{position:absolute;right:20px;top:85px;display:flex;gap:4px}.timeline{padding:20px 22px;border-top:1px solid var(--line)}#chart{width:100%;height:90px;display:block}aside{padding:22px;max-height:900px;overflow:auto}aside select{width:100%;margin:10px 0 20px}p{margin:8px 0}.tag{display:inline-block;border:1px solid var(--line);padding:3px 6px;color:var(--muted);font-size:10px;margin:3px 4px 3px 0}.evidence{border-left:2px solid var(--signal);padding:0 0 0 12px;margin:15px 0}.hash{font-size:10px;overflow-wrap:anywhere;color:var(--muted)}.gap{border:1px dashed #72765d;padding:12px;color:var(--muted);margin:12px 0}details{margin:9px 0;border-bottom:1px solid var(--line);padding-bottom:9px}summary{cursor:pointer}.source{margin:8px 0}.small{font-size:11px}footer{border-top:1px solid var(--line);padding:15px 30px;color:var(--muted);font-size:11px}.layerlist{display:grid;grid-template-columns:repeat(4,1fr);border-bottom:1px solid var(--line)}.layerlist div{padding:14px 22px;border-right:1px solid var(--line)}.layerlist b{font-weight:500;display:block;margin-bottom:4px}.layerlist span{font-size:10px;color:var(--muted)}@media(max-width:950px){header{display:block}.stats{margin-top:20px}.workspace{grid-template-columns:1fr}aside{max-height:none;border-top:1px solid var(--line)}main{border:0}#map{height:470px}.layerlist{grid-template-columns:repeat(2,1fr)}h1{font-size:27px}}@media(prefers-reduced-motion:no-preference){.sub{transition:fill .15s}}
</style><header><div><div class="eyebrow">ТРАНСГРАНИЧНЫЙ ВОДОСБОР · ЛОКАЛЬНЫЙ АТЛАС</div><h1>Или–Балхаш</h1><div class="muted">От географии к наблюдению. Каждая связь — с источником.</div></div><div class="stats" id="stats"></div></header>
<div class="layerlist"><div><b>Референсная география</b><span>HydroBASINS / HydroRIVERS / HydroLAKES</span></div><div><b>История водной поверхности</b><span id="jrcStatus">JRC · проверка публикации</span></div><div><b>Спутниковые участки</b><span>Sentinel-2 · рассчитано, не валидировано</span></div><div><b>Осадки</b><span>CHIRPS · оценка, не речной сток</span></div></div>
<div class="workspace"><main><div class="tools"><label><input id="riverToggle" type="checkbox" checked>Речная сеть</label><label><input id="hppToggle" type="checkbox" checked>ГЭС</label><label><input id="rainToggle" type="checkbox">Осадки на карте</label><label>Месяц <select id="month"></select></label></div><svg id="map" viewBox="0 0 970 765" role="img" aria-label="Интерактивная карта водосбора Или–Балхаш"><g id="viewport"><g id="subbasins"></g><g id="rivers"></g><g id="lakes"></g><g id="hpps"></g></g></svg><div class="zoom"><button id="zoomIn" aria-label="Приблизить">+</button><button id="zoomOut" aria-label="Отдалить">−</button><button id="reset">Весь бассейн</button></div><div class="mapnote"><span>Нажмите на подбассейн, водоём или ГЭС. Масштаб: колесо; перемещение: перетаскивание.</span><span>Границы стран не заменяют водосбор</span></div><div class="timeline"><div id="chartTitle">Осадки по всему бассейну · мм / месяц</div><svg id="chart" viewBox="0 0 840 90" aria-label="Временной ряд осадков"></svg><div class="muted small" id="period"></div></div></main><aside><div class="eyebrow">ОБЪЕКТ И ЕГО ДОКАЗАТЕЛЬСТВА</div><select id="objects" aria-label="Выбрать ГЭС или водоём"></select><div id="panel"></div></aside></div><footer><span id="generated"></span> · Работает без сети. Внешние ссылки открываются только по нажатию. Спутниковая площадь воды не равна объёму, расходу или выработке.</footer>
<script id="data" type="application/json">__DATA__</script><script>
const D=JSON.parse(document.getElementById('data').textContent),$=id=>document.getElementById(id),NS='http://www.w3.org/2000/svg';
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=x=>typeof x==='number'?x.toLocaleString('ru-RU',{maximumFractionDigits:2}):'нет данных';
const link=u=>typeof u==='string'&&/^https?:\/\//.test(u)?`<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">Открыть источник</a>`:'';
function node(tag,attr,parent){const n=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(attr))n.setAttribute(k,v);parent.append(n);return n}
function source(s){return `<div class="source">${esc(s.document_title||s.original_filename||s.source_id||s.publisher||'Источник')}<br>${link(s.url||s.source_url)}<div class="hash">SHA256 ${esc(s.sha256||s.source_sha256||'не опубликован')}</div></div>`}
let selected='all',zone='ili-balkhash-full-basin',scale=1,tx=0,ty=0;const maxMonth=(D.climate.sources||[]).map(s=>s.month).sort();
$('stats').innerHTML=[[D.subs.length,'подбассейна L7'],[D.river_count,'речных участков'],[D.hpps.length,'записей ГЭС']].map(([n,t])=>`<div class="stat"><strong>${fmt(n)}</strong><span>${t}</span></div>`).join('');
$('jrcStatus').textContent=D.jrc?'JRC · локальная публикация доступна':'JRC · данные ещё не опубликованы';
$('generated').textContent='Собрано '+D.generated_at.slice(0,16).replace('T',' ')+' UTC';
$('month').innerHTML=maxMonth.map(m=>`<option>${m}</option>`).join('');$('month').value=maxMonth.at(-1)||'';
for(const s of D.subs){let n=node('path',{d:s.path,class:'sub','data-id':s.id,tabindex:0,'aria-label':'Подбассейн '+s.id},$('subbasins'));n.onclick=()=>select('sub:'+s.id);n.onkeydown=e=>{if(e.key==='Enter')select('sub:'+s.id)}}
node('path',{d:D.rivers.minor,class:'river minor'},$('rivers'));node('path',{d:D.rivers.major,class:'river'},$('rivers'));
for(const l of D.lakes){let n=node('path',{d:l.path,class:'lake','fill-rule':'evenodd',tabindex:0,'aria-label':l.name||l.id},$('lakes'));n.onclick=()=>select(l.id);n.onkeydown=e=>{if(e.key==='Enter')select(l.id)}}
for(const h of D.hpps)if(h.point){let n=node('circle',{cx:h.point[0],cy:h.point[1],r:4,class:'hpp',tabindex:0,'aria-label':h.name},$('hpps'));node('title',{},n).textContent=h.name;n.onclick=()=>select(h.id);n.onkeydown=e=>{if(e.key==='Enter')select(h.id)}}
$('objects').innerHTML='<option value="all">Весь связанный водосбор</option><optgroup label="Гидроэнергетические объекты">'+D.hpps.map(h=>`<option value="${esc(h.id)}">${esc(h.name)}${h.point?'':' · без координат'}</option>`).join('')+'</optgroup><optgroup label="Водоёмы со спутниковыми наблюдениями">'+[...new Set((D.satellite.jobs||[]).map(j=>j.reference_feature_id))].map(id=>`<option value="${esc(id)}">${esc(D.lakes.find(l=>l.id===id)?.name||id)}</option>`).join('')+'</optgroup>';
function chart(){let rows=(D.climate.observations||[]).filter(r=>r.zone_id===zone).sort((a,b)=>a.month.localeCompare(b.month));const max=Math.max(1,...rows.map(r=>r.precipitation_mm||0));$('chart').replaceChildren();rows.forEach((r,i)=>{const w=820/rows.length,x=10+i*w,y=75-(r.precipitation_mm||0)/max*65;let b=node('rect',{x,y,width:w-3,height:75-y,fill:r.month===$('month').value?'#FFB800':'#62674e'},$('chart'));node('title',{},b).textContent=r.month+': '+fmt(r.precipitation_mm)+' мм';b.onclick=()=>{$('month').value=r.month;refresh()}});$('chartTitle').textContent='Осадки · '+(zone==='ili-balkhash-full-basin'?'весь бассейн':'подбассейн '+zone)+' · мм / месяц';$('period').textContent=rows.length?rows[0].month+' — '+rows.at(-1).month+' · '+rows.length+' месяцев · CHIRPS: спутниковая и станционная оценка':'Для выбранной геометрии временной ряд не опубликован'}
function refresh(){const rows=(D.climate.observations||[]).filter(r=>r.month===$('month').value),max=Math.max(1,...rows.map(r=>r.precipitation_mm||0));for(const n of $('subbasins').children){const r=rows.find(r=>r.zone_id===n.dataset.id);n.style.fill=$('rainToggle').checked&&r?`rgb(${Math.round(35+180*(r.precipitation_mm||0)/max)},${Math.round(37+110*(r.precipitation_mm||0)/max)},25)`:'#24261c';n.classList.toggle('selected',selected==='sub:'+n.dataset.id)}chart()}
function satellitePanel(id){const rows=(D.satellite.jobs||[]).filter(j=>j.reference_feature_id===id||j.canonical_entity_id===id);if(!rows.length)return '<div class="gap">Нет опубликованного спутникового ряда, привязанного к этому точному ID. Близость на карте не создаёт связь.</div>';return '<h3>Объект → точный референс → наблюдение</h3>'+rows.map(j=>{const m=j.published_month||{};return `<details><summary>${esc(j.month)} · ${fmt(m.water_area_km2)} км²</summary><p class="small">${esc(j.reference_feature_id)}<br>Наблюдаемая доля: ${fmt((m.valid_pixel_fraction||0)*100)}%<br>Интервал площади: ${fmt(m.water_area_lower_km2)}–${fmt(m.water_area_upper_km2)} км²</p><span class="tag">COMPUTED_UNVALIDATED</span><p class="small">Месячная композиция доступных съёмок; не среднее по каждому дню месяца.</p><div class="hash">Результат ${esc(j.result_sha256)}<br>Геометрия ${esc(j.source_geometry_sha256)}</div>${(j.selected_sources||[]).map(s=>`<div class="evidence"><p>${esc(s.scene_id)}<br><span class="small">${fmt(s.selected_pixels)} выбранных пикселей</span></p>${source(s)}</div>`).join('')}</details>`}).join('')}
function select(id){selected=id;zone='ili-balkhash-full-basin';$('objects').value=[...$('objects').options].some(o=>o.value===id)?id:'all';let html='';if(id==='all'){const unlocated=D.hpps.filter(h=>!h.point);html=`<h2>Один водосбор.<br>Разная полнота данных.</h2><p>Связность определена HydroBASINS NEXT_SINK. Казахстан и Китай включены в общую геометрию.</p><div class="tag">${fmt(D.scope.subbasin_area_sum_km2)} км² · сумма референсных полигонов</div><h3>Что уже связано</h3><p>${D.subs.length} подбассейна; ${fmt(D.river_count)} речных участков; ${D.lakes.length} водоёмов.</p><p>${(D.satellite.jobs||[]).length} новых спутниковых месяцев / объектов. Исторические JRC и CHIRPS показываются отдельно.</p><div class="gap">${unlocated.length} записей ГЭС без подтверждённых координат. Они доступны в списке, но не размещены на карте.</div><details><summary>Объекты без координат</summary>${unlocated.map(h=>`<p>${esc(h.name)}</p>`).join('')}</details><div class="gap">Полнота географического справочника не означает полноту наблюдений. Нет причинной модели влияния ГЭС.</div><h3>Происхождение границы</h3>${source({url:D.scope.source,sha256:D.scope.sha256,document_title:'HydroBASINS · связанный водосбор'})}`}
else if(id.startsWith('sub:')){let s=D.subs.find(s=>s.id===id.slice(4));zone=s.id;let inside=D.hpps.filter(h=>h.subbasin===s.id);html=`<h2>Подбассейн<br>${esc(s.id)}</h2><p>${fmt(s.area)} км² · референсная площадь</p><div class="evidence">HydroBASINS:${esc(s.id)}<br>↓ NEXT_DOWN<br>${s.next==='0'?'Конечный водоём':esc(s.next)}</div><p class="small">Это направление справочной сети, не измерение расхода.</p><h3>ГЭС: координаты внутри полигона</h3>${inside.length?inside.map(h=>`<p><button class="jump" data-id="${esc(h.id)}">${esc(h.name)}</button></p>`).join(''):'<p class="muted">Нет подтверждённых точек ГЭС в этом полигоне.</p>'}<h3>JRC · историческая вода</h3>${jrcPanel(s.id)}<div class="gap">Пересечение координат не доказывает гидрологическое влияние объекта.</div>`}
else if(id.startsWith('HydroLAKES:')){let l=D.lakes.find(l=>l.id===id);html=`<h2>${esc(l?.name||id)}</h2><span class="tag">${esc(id)}</span>`+satellitePanel(id);let edges=D.edges.filter(e=>e.object_id===id);html+='<h3>Проверенная связь с каноническим объектом</h3>'+(edges.length?edges.map(e=>`<div class="evidence">${esc(e.subject_id)}<br>${esc(e.predicate)}<br>${esc(e.object_id)}<div class="hash">${esc(e.edge_sha256)}</div></div>`).join(''):'<div class="gap">Каноническая привязка не установлена.</div>');for(const edge of edges){const levels=(D.water.facts||[]).filter(f=>f.entity_id===edge.subject_id&&f.metric==='water_level'&&f.spatial_scope==='WHOLE_WATERBODY');if(levels.length)html+='<h3>Уровень воды · м Балтийской системы</h3>'+levels.map(f=>`<p class="small">${esc(f.period_start.slice(0,7))} · ${fmt(f.value_numeric)} м</p>`).join('')+'<p class="muted small">Среднемесячный уровень; не станционные относительные сантиметры. Совпадение месяца с EO не даёт формулы объёма.</p>'}}
else {const h=D.hpps.find(h=>h.id===id);if(!h)return;zone=h.subbasin||zone;const d=D.dossiers[id]||{};html=`<h2>${esc(h.name)}</h2><span class="tag">${esc(h.country||'Страна не указана')}</span><span class="tag">${esc(h.facility_scope||'Тип записи не уточнён')}</span><p class="small">${esc(h.id)}</p>${h.point?'':'<div class="gap">Подтверждённая точка отсутствует. Координаты не подставлялись.</div>'}<h3>Данные объекта</h3>${(d.records||[]).slice(0,15).map(r=>`<p class="small">${esc(r.metric)}: ${esc(r.value??r.value_numeric??'нет значения')} ${esc(r.unit||'единица не установлена')}</p>`).join('')||'<p class="muted">Извлечённые показатели для этого ID не опубликованы.</p>'}<h3>Связи с водой</h3>${(d.relations||[]).length?(d.relations||[]).slice(0,8).map(r=>`<div class="evidence small">${esc(r.subject_id)}<br>${esc(r.predicate)}<br>${esc(r.object_id)}<br>${esc(r.verification_status||r.kind||'Статус не указан')}</div>`).join(''):'<div class="gap">Нет опубликованной точной связи ГЭС → река / водохранилище. Она не выводится из соседства.</div>'}${satellitePanel(id)}<h3>Источники</h3>${(d.sources||[]).slice(0,10).map(source).join('')}${(h.proof.source_proofs||[]).map(source).join('')}${h.proof.coordinate_source?source({url:h.proof.coordinate_source,document_title:'Источник координаты'}):''}`}
$('panel').innerHTML=html;for(const n of $('panel').querySelectorAll('.jump'))n.onclick=()=>select(n.dataset.id);refresh()}
function jrcPanel(id){if(!D.jrc)return '<p class="muted">JRC ещё не опубликован в локальном наборе.</p>';const rows=(D.jrc.observations||D.jrc.records||[]).filter(r=>String(r.zone_id||r.subbasin_id||r.reference_feature_id).replace('HydroBASINS:','')===id);return rows.length?rows.map(r=>`<details><summary>${esc(r.month||r.period_start||'Период')} · JRC</summary><pre class="small" style="white-space:pre-wrap">${esc(JSON.stringify(r,null,2))}</pre></details>`).join(''):'<p class="muted">JRC-манифест доступен; наблюдения для этого точного ID не найдены.</p>'}
function transformView(){$('viewport').setAttribute('transform',`translate(${tx} ${ty}) scale(${scale})`);document.querySelector('.river.minor').style.display=scale>=2?'block':'none'}
function zoom(f){const prev=scale;scale=Math.min(7,Math.max(1,scale*f));tx=485-(485-tx)*scale/prev;ty=382-(382-ty)*scale/prev;transformView()}
$('zoomIn').onclick=()=>zoom(1.5);$('zoomOut').onclick=()=>zoom(1/1.5);$('reset').onclick=()=>{scale=1;tx=ty=0;transformView();select('all')};$('map').onwheel=e=>{e.preventDefault();zoom(e.deltaY<0?1.15:1/1.15)};
let drag=null;$('map').onpointerdown=e=>{if(e.target===$('map')){drag=[e.clientX,e.clientY,tx,ty];$('map').setPointerCapture(e.pointerId);$('map').classList.add('dragging')}};$('map').onpointermove=e=>{if(drag){let ratio=970/$('map').getBoundingClientRect().width;tx=drag[2]+(e.clientX-drag[0])*ratio;ty=drag[3]+(e.clientY-drag[1])*ratio;transformView()}};$('map').onpointerup=()=>{drag=null;$('map').classList.remove('dragging')};
$('objects').onchange=()=>select($('objects').value);$('month').onchange=refresh;$('rainToggle').onchange=refresh;$('riverToggle').onchange=()=>{$('rivers').style.display=$('riverToggle').checked?'':'none'};$('hppToggle').onchange=()=>{$('hpps').style.display=$('hppToggle').checked?'':'none'};select('all');
</script></html>'''


JRC_SCRIPT=r'''
const jrcRows=(D.jrc?.observations||D.jrc?.records||[]),jrcMonths=[...new Set(jrcRows.map(r=>r.month))].sort();
const jrcControl=document.createElement('label');jrcControl.innerHTML='<input id="jrcToggle" type="checkbox">JRC: вода <select id="jrcMonth" aria-label="Исторический месяц JRC"></select>';document.querySelector('.tools').append(jrcControl);
$('jrcMonth').innerHTML=jrcMonths.map(m=>`<option>${esc(m)}</option>`).join('');$('jrcMonth').value=jrcMonths.at(-1)||'';$('jrcToggle').disabled=!jrcMonths.length;$('jrcMonth').disabled=!jrcMonths.length;
$('jrcStatus').textContent=jrcMonths.length?'JRC · '+jrcMonths.length+' опубликованных месяцев · '+(String(D.jrc.status||'').startsWith('PARTIAL')?'неполный ряд':'исторические наблюдения'):'JRC · нет проверенного ряда для этой геометрии';
function jrcPanel(id){const rows=jrcRows.filter(r=>String(r.zone_id).replace('HydroBASINS:','')===id).sort((a,b)=>a.month.localeCompare(b.month));if(!rows.length)return '<p class="muted">Нет опубликованного JRC-ряда для этого точного ID.</p>';let sources=D.jrc.sources||[];if(!Array.isArray(sources))sources=Object.values(sources).flat();return '<p class="small">Историческая классификация Landsat/JRC. Только площадь в наблюдавшихся пикселях; облачные и отсутствующие наблюдения не считаются сухими.</p>'+rows.map(r=>`<p class="small">${esc(r.month)} · ${r.observed_water_area_km2==null?'нет наблюдений':fmt(r.observed_water_area_km2)+' км² воды'}<br><span class="muted">Наблюдалось ${fmt(r.observed_area_fraction*100)}% площади</span></p>`).join('')+'<details><summary>Метод и источники JRC</summary><p class="small">'+esc(typeof D.jrc.method==='string'?D.jrc.method:JSON.stringify(D.jrc.method||{}))+'</p>'+sources.slice(0,8).map(source).join('')+'</details>'}
const originalChart=chart;chart=function(){if(!$('jrcToggle').checked)return originalChart();const rows=jrcRows.filter(r=>String(r.zone_id)===zone).sort((a,b)=>a.month.localeCompare(b.month));$('chart').replaceChildren();let max=Math.max(1,...rows.map(r=>r.observed_water_area_km2||0));rows.forEach((r,i)=>{let w=820/rows.length,x=10+i*w,y=75-(r.observed_water_area_km2||0)/max*65;const b=node('rect',{x,y:r.observed_water_area_km2==null?70:y,width:Math.max(2,w-3),height:r.observed_water_area_km2==null?5:75-y,fill:r.observed_water_area_km2==null?'none':r.month===$('jrcMonth').value?'#FFB800':'#62674e',stroke:r.observed_water_area_km2==null?'#a3a69a':'none','stroke-dasharray':r.observed_water_area_km2==null?'3 2':'none'},$('chart'));node('title',{},b).textContent=r.month+': '+(r.observed_water_area_km2==null?'нет наблюдений':fmt(r.observed_water_area_km2)+' км²');b.onclick=()=>{$('jrcMonth').value=r.month;refresh()}});$('chartTitle').textContent='JRC · наблюдаемая площадь воды · '+(zone==='ili-balkhash-full-basin'?'весь бассейн':zone)+' · км²';$('period').textContent=rows.length?rows[0].month+' — '+rows.at(-1).month+' · '+rows.length+' опубликованных месяцев. Пунктир: нет наблюдений, не нулевая площадь.':'Нет наблюдений для выбранной геометрии'};
const originalRefresh=refresh;refresh=function(){originalRefresh();$('lakes').style.display=$('jrcToggle').checked?'none':'';if(!$('jrcToggle').checked)return;let rows=jrcRows.filter(r=>r.month===$('jrcMonth').value);for(const n of $('subbasins').children){const r=rows.find(r=>String(r.zone_id)===n.dataset.id);let fraction=r&&r.observed_area_km2>0?r.observed_water_area_km2/r.observed_area_km2:null;n.style.fill=fraction===null?'#171812':`rgb(${Math.round(50+180*Math.sqrt(fraction))},${Math.round(52+120*Math.sqrt(fraction))},25)`;n.style.strokeDasharray=fraction===null?'3 2':''}};
function clearJrcStroke(){for(const n of $('subbasins').children)n.style.strokeDasharray=''}
$('jrcToggle').onchange=()=>{if($('jrcToggle').checked)$('rainToggle').checked=false;clearJrcStroke();refresh()};$('jrcMonth').onchange=refresh;$('rainToggle').onchange=()=>{if($('rainToggle').checked)$('jrcToggle').checked=false;clearJrcStroke();refresh()};select('all');
'''


POPULATION_SCRIPT=r'''
const populationRows=D.population?.records||[],populationYears=[...new Set(populationRows.map(r=>r.year))].sort();
const populationControl=document.createElement('label');populationControl.innerHTML='<input id="populationToggle" type="checkbox">Население <select id="populationYear" aria-label="Год модели населения"></select>';document.querySelector('.tools').append(populationControl);
$('populationYear').innerHTML=populationYears.map(y=>`<option>${y}</option>`).join('');$('populationYear').value=String(populationYears.at(-1)||'');$('populationToggle').disabled=!populationYears.length;$('populationYear').disabled=!populationYears.length;
const popLayer=document.createElement('div');popLayer.innerHTML='<b>Население · историческая модель</b><span>WorldPop · 2010 / 2020 · не воздействие ГЭС</span>';document.querySelector('.layerlist').append(popLayer);document.querySelector('.layerlist').style.gridTemplateColumns='repeat(auto-fit,minmax(200px,1fr))';
function populationPanel(zoneId){const rows=populationRows.filter(r=>String(r.zone_id)===zoneId).sort((a,b)=>a.year-b.year);if(!rows.length)return '<div class="gap">Для этой геометрии модель населения не опубликована.</div>';return '<h3>Население · историческая модель WorldPop</h3><p class="small">1 км, UN-adjusted. Сумма оценок в доступных ячейках, не численность по переписи и не население, затронутое ГЭС.</p>'+rows.map(r=>`<p>${esc(r.year)} · ${r.estimated_population==null?'нет данных':fmt(r.estimated_population)+' человек'}<br><span class="muted small">Растр покрывает ${fmt(r.observed_area_fraction*100)}% площади. Остальная площадь: нет данных, не нулевое население.</span></p>`).join('')+'<details><summary>Метод и источники WorldPop</summary><p class="small">'+esc(typeof D.population.method==='string'?D.population.method:JSON.stringify(D.population.method||{}))+'</p>'+(D.population.sources||[]).map(source).join('')+'</details>'}
function conflictsPanel(id){return (D.identity_conflicts||[]).filter(c=>id==='all'||c.original_entity_id===id||c.new_project_entity_id===id).map(c=>`<div class="gap"><b>Конфликт идентичности</b><p class="small">Координата источника относится к другому, планируемому проекту. Исходная запись ${esc(c.original_registry_capacity_mw)} МВт сохранена без этой точки.</p><div class="hash">Исходный ID: ${esc(c.original_entity_id)}<br>Отдельный проект: ${esc(c.new_project_entity_id)}</div>${source({url:c.coordinate_source_url,sha256:c.coordinate_source_sha256,document_title:'Источник спорной координаты'})}${source({...c.project_proof,document_title:'Документ отдельного проекта'})}</div>`).join('')}
function waterbodyHistory(id){const rows=(D.jrc_water?.records||[]).filter(r=>r.reference_feature_id===id);if(!rows.length)return '';return '<h3>JRC · история внутри референсного полигона</h3><p class="small">Только внутри исторической геометрии HydroLAKES. Это не вся современная акватория. Полигоны водоёмов могут перекрываться и не суммируются.</p>'+rows.map(r=>`<p class="small">${esc(r.month)} · ${r.observed_water_area_km2==null?'нет наблюдений':fmt(r.observed_water_area_km2)+' км² воды'}<br><span class="muted">Наблюдалось ${fmt(r.observed_area_fraction*100)}%</span><span class="hash"> Геометрия ${esc(r.geometry_sha256)}</span></p>`).join('')+'<details><summary>Источники исторической воды</summary>'+(D.jrc_water.sources||[]).map(source).join('')+'</details>'}
const selectBeforePopulation=select;select=function(id){selectBeforePopulation(id);if(id==='all'||id.startsWith('sub:'))$('panel').insertAdjacentHTML('beforeend',populationPanel(id==='all'?'ili-balkhash-full-basin':id.slice(4)));if(id.startsWith('HydroLAKES:'))$('panel').insertAdjacentHTML('beforeend',waterbodyHistory(id));let h=D.hpps.find(h=>h.id===id);if(h?.planned)$('panel').insertAdjacentHTML('afterbegin','<div class="gap"><b>ПЛАНИРУЕМЫЙ ПРОЕКТ</b><p>Не подтверждён как действующая электростанция.</p></div>');if(!h&&id!=='all'&&(D.identity_conflicts||[]).some(c=>c.original_entity_id===id))$('panel').innerHTML='<h2>Исходная запись ГЭС</h2><div class="gap">Координата исключена из подтверждённой географии. Принадлежность этого исходного объекта водосбору по спорной точке не утверждается.</div>'; $('panel').insertAdjacentHTML('beforeend',conflictsPanel(id))};
for(const h of D.hpps.filter(h=>h.planned)){const option=[...$('objects').options].find(o=>o.value===h.id);if(option)option.textContent+=' · ПЛАНИРУЕТСЯ';for(const n of $('hpps').children)if(n.getAttribute('aria-label')===h.name){n.setAttribute('stroke-dasharray','2 1');n.setAttribute('r','6')}}
for(const c of D.identity_conflicts||[])if(!D.hpps.some(h=>h.id===c.original_entity_id)){const o=document.createElement('option');o.value=c.original_entity_id;o.textContent='Конфликт: исходная запись '+c.original_registry_capacity_mw+' МВт · координата исключена';$('objects').append(o)}
const chartBeforePopulation=chart;chart=function(){if(!$('populationToggle').checked)return chartBeforePopulation();let rows=populationRows.filter(r=>String(r.zone_id)===zone).sort((a,b)=>a.year-b.year);$('chart').replaceChildren();let max=Math.max(1,...rows.map(r=>r.estimated_population||0));rows.forEach((r,i)=>{let x=80+i*380,y=75-(r.estimated_population||0)/max*65;const b=node('rect',{x,y,width:250,height:75-y,fill:String(r.year)===$('populationYear').value?'#FFB800':'#62674e'},$('chart'));node('title',{},b).textContent=r.year+': '+fmt(r.estimated_population)+' человек, покрытие '+fmt(r.observed_area_fraction*100)+'%';b.onclick=()=>{$('populationYear').value=String(r.year);refresh()}});$('chartTitle').textContent='WorldPop · оценка населения · '+(zone==='ili-balkhash-full-basin'?'весь бассейн':zone);$('period').textContent='2010 / 2020 · историческая модель 1 км в доступных ячейках. Не показатель воздействия ГЭС.'};
const refreshBeforePopulation=refresh;refresh=function(){refreshBeforePopulation();if(!$('populationToggle').checked)return;let rows=populationRows.filter(r=>String(r.year)===$('populationYear').value),max=Math.max(1,...rows.filter(r=>r.zone_id!=='ili-balkhash-full-basin').map(r=>r.estimated_population||0));$('lakes').style.display='none';for(const n of $('subbasins').children){const r=rows.find(r=>String(r.zone_id)===n.dataset.id),fraction=r&&r.estimated_population!=null?r.estimated_population/max:null;n.style.fill=fraction===null?'#171812':`rgb(${Math.round(40+190*Math.sqrt(fraction))},${Math.round(42+125*Math.sqrt(fraction))},25)`;n.style.strokeDasharray=!r||r.observed_area_fraction<.999?'3 2':''}};
function monthlyBundle(id){const month=$('jrcMonth').value,w=jrcRows.find(r=>String(r.zone_id)===id&&r.month===month),rain=D.climate.geometry_sha256===D.scope.sha256?(D.climate.observations||[]).find(r=>String(r.zone_id)===id&&r.month===month):null,pop=populationRows.find(r=>String(r.zone_id)===id&&r.year===2020);return `<section class="evidence"><h3>Связанные данные месяца · ${esc(month)}</h3><p class="small">Один ID HydroBASINS:${esc(id)} и календарный месяц.</p><p>JRC: ${w?.observed_water_area_km2==null?'нет наблюдаемой площади воды':fmt(w.observed_water_area_km2)+' км² воды'}<br><span class="muted small">Наблюдаемая доля: ${w?fmt(w.observed_area_fraction*100)+'%':'нет данных'}</span></p><p>CHIRPS: ${rain?.precipitation_mm==null?'нет данных за этот месяц':fmt(rain.precipitation_mm)+' мм'}${rain?'':'<br><span class="muted small">Историческое расширение не опубликовано: HTTP 429. Другой месяц не подставляется.</span>'}</p><p>WorldPop 2020: ${pop?.estimated_population==null?'нет данных':fmt(pop.estimated_population)+' человек'}<br><span class="muted small">Историческая модель другого года; не затронутое ГЭС население. Покрытие: ${pop?fmt(pop.observed_area_fraction*100)+'%':'нет данных'}.</span></p><p class="muted small">Совместное место и период не доказывают причинность и не определяют турбинный расход, напор или выработку.</p></section>`}
const selectBeforeBundle=select;select=function(id){selectBeforeBundle(id);if(id.startsWith('sub:'))$('panel').querySelector('h2')?.insertAdjacentHTML('afterend',monthlyBundle(id.slice(4)))};
function chooseLayer(name){if($(name).checked)for(const other of ['rainToggle','jrcToggle','populationToggle'])if(other!==name)$(other).checked=false;clearJrcStroke();refresh()}
$('populationToggle').onchange=()=>chooseLayer('populationToggle');$('jrcToggle').onchange=()=>chooseLayer('jrcToggle');$('rainToggle').onchange=()=>chooseLayer('rainToggle');$('populationYear').onchange=refresh;$('jrcMonth').onchange=()=>{refresh();select(selected)};select('all');
'''


def main():
    data=build();out=ROOT/'output/basin-coverage/explorer';out.mkdir(parents=True,exist_ok=True)
    html=HTML.replace('__DATA__',safe_json(data)).replace('</script></html>',JRC_SCRIPT+POPULATION_SCRIPT+'</script></html>');(out/'index.html').write_text(html,encoding='utf-8')
    report={'generated_at':data['generated_at'],'subbasins':len(data['subs']),'river_reaches':data['river_count'],
        'hpp_records':len(data['hpps']),'hpp_with_coordinates':sum(h['point'] is not None for h in data['hpps']),
        'satellite_months':len(data['satellite'].get('jobs',[])),'jrc_present':data['jrc'] is not None,
        'jrc_months':sorted({r['month'] for r in (data['jrc'] or {}).get('observations',[])}),
        'population_years':sorted({r['year'] for r in (data['population'] or {}).get('records',[])}),
        'source_sha256':data['inputs'],'html_sha256':hashlib.sha256(html.encode()).hexdigest()}
    (out/'build-manifest.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    (out/'README.md').write_text('''# Ili–Balkhash offline evidence explorer

Open `index.html` in a modern browser. It is self-contained and makes no network requests; source links open only when clicked.

Select a subbasin, waterbody or HPP; choose precipitation or historical JRC months; zoom to reveal minor river reaches. HPP records lacking verified coordinates remain in the selector and are never placed on the map.

Reference geometries are simplified for display. JRC shading is a subbasin water fraction, not a current shoreline. Missing observations remain missing; a dashed chart segment means no observation, not zero water. Sentinel-2 observations are unvalidated monthly pixel composites. Neither a source-network edge nor map proximity establishes causal impact, turbine flow, head, storage or energy generation.

Rebuild after new data publications with `python scripts/build_basin_evidence_explorer.py`. The build manifest records all input SHA256 hashes. This directory contains data and must remain outside GitHub; publish through the private data release only.
''',encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='source_sha256'}))


if __name__=='__main__':main()
