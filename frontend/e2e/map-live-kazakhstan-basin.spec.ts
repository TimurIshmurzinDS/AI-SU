import {test,expect} from '@playwright/test';
import {randomUUID,createHash} from 'node:crypto';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';

test('live Kazakhstan basin: reviewed 218 zones and original geometry inspector',async({page})=>{
  test.skip(process.env.LIVE_BASIN_VERIFICATION!=='1','Explicit local live verification required');
  test.setTimeout(240000);
  const scope='balkhash-alakol-kz-v1';
  const manifest=JSON.parse(await readFile(resolve('../data/assessment_context/balkhash-alakol-kz-scope.json'),'utf8'));
  const zoneBytes=await readFile(resolve('..',manifest.zones.path));
  expect(createHash('sha256').update(zoneBytes).digest('hex')).toBe(manifest.zones.sha256);
  const localZones=JSON.parse(zoneBytes.toString('utf8')).features;
  const email=`basin-verification-${randomUUID()}@example.com`,password=`Verify-${randomUUID()}-aA1!`;
  const registered=await page.request.post('/api/auth/register',{data:{email,password,full_name:'Local Kazakhstan basin verification fixture'}});
  expect(registered.status()).toBe(201);expect((await registered.json()).role).toBe('user');
  await page.goto('/login');await page.locator('input[type="email"]').fill(email);await page.locator('input[type="password"]').fill(password);
  await page.locator('button[type="submit"]').click();await expect(page).not.toHaveURL(/\/login/,{timeout:30000});
  const me=await page.request.get('/api/auth/me');expect(me.status()).toBe(200);expect((await me.json()).role).toBe('user');
  const zones:any[]=[];
  for(const offset of [0,100,200]){
    const response=await page.request.get(`/api/analytics/assessment/basin-reference?feature_type=analysis_zone&limit=100&offset=${offset}&scope_id=${scope}`);
    expect(response.status()).toBe(200);const body=await response.json();expect(body.status).toBe('ok');zones.push(...body.features);
  }
  expect(zones).toHaveLength(218);
  for(const local of localZones){
    const id=String(local.properties.zone_id),ref=/^\d+$/.test(id)?`HydroBASINS:${id}`:id;
    const matches=zones.filter(z=>z.properties.reference_feature_id===ref);expect(matches).toHaveLength(1);
    expect(matches[0].geometry).toEqual(local.geometry);expect(matches[0].properties.boundary_sha256).toBe(manifest.boundary.sha256);
  }
  expect(zones.some(z=>z.properties.reference_feature_id===`${scope}:management-residual`)).toBe(true);
  const inventoryResponse=await page.request.get(`/api/analytics/assessment/inventory?scope=${scope}`);
  expect(inventoryResponse.status()).toBe(200);const inventory=(await inventoryResponse.json()).data;
  expect(inventory.scope_code).toBe(scope);expect(inventory.membership_storage_origin).toBe('DWH_REVIEWED_MEMBERSHIP');
  expect(inventory.coverage.unavailable_sections).toEqual([]);
  const payload=JSON.parse(await readFile(resolve('../output/basin-coverage/balkhash-alakol-kz-20261118/dwh-scope/payload-v2.json'),'utf8'));
  const expectedIds=payload.members.filter((m:any)=>m.metadata.entity_type==='hydropower_plant').map((m:any)=>m.entity_id).sort();
  expect(inventory.entities.map((m:any)=>m.entity_id).sort()).toEqual(expectedIds);
  expect(inventory.entities.filter((m:any)=>m.country_code==='CN'||m.country==='China')).toHaveLength(0);
  const network:any[]=[];
  page.on('response',async r=>{if(r.url().includes('/api/analytics/map/features/v2'))network.push({url:r.url(),status:r.status(),body:await r.json().catch(()=>null)});});
  const pointCatalogResponse=page.waitForResponse(r=>r.url().includes('/api/analytics/map/features?')&&r.request().method()==='GET',{timeout:120000});
  await page.setViewportSize({width:1440,height:1000});await page.goto('/map');
  await expect(page.locator('.operational-layer-rail')).toBeVisible();
  await expect(page.locator('.ai-su-catchment')).toHaveCount(0);await expect(page.getByTestId('catchment-inspector')).toHaveCount(0);
  await expect(page.locator('.leaflet-energy-country-mask-pane')).toHaveCSS('z-index','800');
  await expect(page.locator('.leaflet-energy-country-mask-pane')).toHaveCSS('pointer-events','none');
  await page.getByRole('button',{name:/Показать только бассейн.*Балхаш/}).click();
  const canvas=page.locator('.leaflet-energy-reference-hydro-pane canvas');
  try{await expect(canvas).toHaveCount(1);}catch(error){const folder=resolve(process.env.SATELLITE_E2E_OUTPUT!);await mkdir(folder,{recursive:true});await writeFile(resolve(folder,'hydro-network-diagnostic.json'),JSON.stringify(network,null,2));throw error;}
  const paintedPoint=async(kind:'river'|'water')=>canvas.evaluate((element,kind)=>{
    const image=element as HTMLCanvasElement,rect=image.getBoundingClientRect(),map=document.querySelector('.leaflet-map')!.getBoundingClientRect();
    const data=image.getContext('2d')!.getImageData(0,0,image.width,image.height).data;
    for(let y=0;y<image.height;y+=2)for(let x=0;x<image.width;x+=2){
      const i=(y*image.width+x)*4,px=rect.x+x*rect.width/image.width,py=rect.y+y*rect.height/image.height;
      const rgb=Math.abs(data[i]-3)<4&&Math.abs(data[i+1]-(kind==='river'?105:132))<4&&Math.abs(data[i+2]-(kind==='river'?161:199))<4;
      const alpha=kind==='river'?data[i+3]>150:data[i+3]>=45&&data[i+3]<=90;
      // A translucent anti-aliased river edge can have the same RGB as water fill.
      // Require a broad uniform 9x9 interior patch, not a one-pixel color match.
      let interior=true;
      if(kind==='water')for(let dy=-4;dy<=4;dy++)for(let dx=-4;dx<=4;dx++){
        if(x+dx<0||y+dy<0||x+dx>=image.width||y+dy>=image.height){interior=false;continue;}
        const j=((y+dy)*image.width+x+dx)*4;
        if(Math.abs(data[j]-data[i])>3||Math.abs(data[j+1]-data[i+1])>3||Math.abs(data[j+2]-data[i+2])>3||Math.abs(data[j+3]-data[i+3])>2)interior=false;
      }
      if(rgb&&alpha&&interior&&px>map.x+map.width*.35&&px<map.right-80&&py>map.top+80&&py<map.bottom-80&&document.elementFromPoint(px,py)===image)return{x:px,y:py};
    }return null;
  },kind);
  await expect.poll(()=>paintedPoint('river'),{timeout:45000}).not.toBeNull();
  const riverPoint=(await paintedPoint('river'))!;
  const riverResponse=page.waitForResponse(r=>r.url().includes('/api/analytics/map/river-at-point?')&&r.request().method()==='GET');
  await page.mouse.click(riverPoint.x,riverPoint.y);const selectedRiver=await riverResponse;expect(selectedRiver.status()).toBe(200);
  const referenceId=new URL(selectedRiver.url()).searchParams.get('reference_feature_id');expect(referenceId).toBeTruthy();
  await expect(page.getByTestId('river-inspector')).toBeVisible();await expect(page.locator('.object-inspector-status.is-error')).toHaveCount(0);
  const riverEntityId=await page.getByTestId('river-inspector').locator('details code').first().textContent();
  const riverBody=(await selectedRiver.json()).data;
  expect([referenceId,riverBody.canonical_entity_id]).toContain(riverEntityId);
  const out=resolve(process.env.SATELLITE_E2E_OUTPUT??'../output/basin-coverage/balkhash-alakol-kz-20261118/live-map');await mkdir(out,{recursive:true});
  await page.screenshot({path:resolve(out,'river-selection.png'),fullPage:true});
  await expect.poll(()=>paintedPoint('water'),{timeout:30000}).not.toBeNull();
  const waterPoint=(await paintedPoint('water'))!;await page.mouse.click(waterPoint.x,waterPoint.y);
  await expect(page.getByTestId('river-inspector')).toBeVisible();
  await expect(page.getByTestId('river-inspector').locator('.river-profile dd')).toContainText([/Озеро|Водохранилище/]);
  const waterEntityId=await page.getByTestId('river-inspector').locator('details code').first().textContent();
  expect(waterEntityId).toBeTruthy();expect(waterEntityId).not.toBe(riverEntityId);
  await expect(page.locator('.object-inspector-status.is-error')).toHaveCount(0);
  const pointResponse=await pointCatalogResponse;expect(pointResponse.status()).toBe(200);
  const points=(await pointResponse.json()).data.features;
  expect(points.filter((f:any)=>f.category==='hpp').length).toBeGreaterThan(0);
  expect(points.filter((f:any)=>f.type==='meteorological_station')).toHaveLength(42);
  await expect(page.getByText('Загрузка объектов…',{exact:true})).toHaveCount(0);
  if(process.env.LIVE_NAMED_WATER_ONLY==='1'){
    const hydro=network.flatMap(r=>r.body?.data?.features??[]);
    expect(hydro.length).toBeGreaterThan(0);
    const named=(name:unknown)=>typeof name==='string'&&name.trim().length>0&&!/название.*не установлено|без названия|unnamed|unknown|^Hydro(RIVERS|LAKES)[:\s-]*\d/i.test(name.trim());
    expect(hydro.every((f:any)=>named(f.properties.feature_name))).toBe(true);
    const waterTypes=new Set(['river','river_point','lake','reservoir','waterbody']);
    expect(points.filter((f:any)=>waterTypes.has(f.type)).every((f:any)=>named(f.label))).toBe(true);
    await expect(page.getByText('Название в источниках не установлено',{exact:false})).toHaveCount(0);
  }
  await page.screenshot({path:resolve(out,'water-polygon-selection.png'),fullPage:true});
  await writeFile(resolve(out,'live-http-catalog-verification.json'),JSON.stringify({status:'PASS',named_water_only:process.env.LIVE_NAMED_WATER_ONLY==='1',point_catalog_http_status:pointResponse.status(),point_features:points.length,meteorological_stations:42,selected_water_entity:waterEntityId,selected_river_entity:riverEntityId,hydrography_requests:network.map(r=>({url:r.url,status:r.status,count:r.body?.data?.count,scope_counts:r.body?.data?.metadata?.scope_counts}))},null,2));
  await writeFile(resolve(out,'receipt.json'),JSON.stringify({status:'PASS',scope_id:scope,boundary_sha256:manifest.boundary.sha256,zone_count:zones.length,zone_geometry_exact:true,residual_explicit:true,hpp_ids:expectedIds,china_hpp_count:0,authentication:'ordinary registration and UI login; role user',api_mocks:false,catchment_redesign_absent:true,actual_canvas_pointer_clicks:{river:{...riverPoint,reference_feature_id:referenceId},water:waterPoint},limitations:['External basemap tile availability is independent of verified source geometry.','Inventory membership is not a complete historical observation census.']},null,2));
});
