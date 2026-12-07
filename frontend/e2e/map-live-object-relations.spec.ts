import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';

test('live named HPP relation evidence and distinct spatial neighbours',async({page})=>{
  test.skip(process.env.LIVE_BASIN_VERIFICATION!=='1','Explicit local live verification required');
  test.setTimeout(180000);
  const email=`relation-verification-${randomUUID()}@example.com`,password=`Verify-${randomUUID()}-aA1!`;
  const registration=await page.request.post('/api/auth/register',{data:{email,password,full_name:'Local relation verification'}});
  expect(registration.status()).toBe(201);expect((await registration.json()).role).toBe('user');
  await page.goto('/login');await page.locator('input[type="email"]').fill(email);await page.locator('input[type="password"]').fill(password);
  await page.locator('button[type="submit"]').click();await expect(page).not.toHaveURL(/\/login/,{timeout:30000});
  const catalogResponse=await page.request.get('/api/analytics/map/features');expect(catalogResponse.status()).toBe(200);
  const features=(await catalogResponse.json()).data.features;
  const canonical='ent_7c4a2757383a577a86a6c6ec538a3570';
  const plant=features.find((f:any)=>f.canonical_entity_id===canonical||f.id===canonical||f.iri?.endsWith('/'+canonical));
  expect(plant,'Exact reviewed Moynak canonical entity must be present').toBeTruthy();
  const response=await page.request.get(`/api/analytics/map/object-relations?entity_id=${canonical}&radius_m=1500&limit=20`);
  expect(response.status()).toBe(200);const data=(await response.json()).data;
  const documentary=data.relations.find((r:any)=>r.relation_type==='LOCATED_ON_RIVER');
  expect(documentary).toBeTruthy();expect(documentary.target_label).toBeTruthy();
  expect(documentary.provenance.source_url).toMatch(/^https?:\/\//);
  expect(documentary.causal_inference_allowed).toBe(false);
  await page.setViewportSize({width:1440,height:960});await page.goto('/map');
  await page.locator('.energy-map-search input').fill(plant.label);
  await page.locator('.energy-map-search-results button',{hasText:plant.label}).first().click();
  const confirmed=page.getByTestId('confirmed-object-relations');
  await expect(confirmed).toContainText(documentary.target_label,{timeout:45000});
  await expect(confirmed).toContainText('Расположен на реке — документальная связь');
  await expect(confirmed.locator(`a[href="${documentary.provenance.source_url}"]`).first()).toBeVisible();
  await expect(confirmed).not.toContainText('Приток выше по течению');
  const shared=data.relations.filter((r:any)=>r.relation_type==='SHARED_SOURCE_BACKED_CANONICAL_RIVER');
  expect(shared.length,'Moynak has a reviewed shared-river station association').toBeGreaterThan(0);
  for(const relation of shared){await expect(confirmed).toContainText(relation.target_label);}
  if(shared.length)await expect(confirmed).toContainText('не подтверждение притока к ГЭС');
  const spatial=page.getByTestId('spatial-object-neighbors');
  expect(data.spatial_neighbors.length,'Known Moynak geometry has spatial neighbors').toBeGreaterThan(0);
  await expect(spatial).toContainText('не подтверждают направление стока');
  for(const neighbor of data.spatial_neighbors){
    await expect(spatial).toContainText(neighbor.label);
    expect(neighbor.distance_m).toBeGreaterThanOrEqual(0);
    await expect(spatial).toContainText(neighbor.relation_type==='SPATIAL_INTERSECTION'?'Пересечение геометрий':neighbor.distance_m>=1000?`${(neighbor.distance_m/1000).toFixed(2)} км`:`${Math.round(neighbor.distance_m)} м`);
  }
  const out=resolve(process.env.SATELLITE_E2E_OUTPUT??'../output/basin-coverage/balkhash-alakol-kz-20261118/live-map-relations');
  await mkdir(out,{recursive:true});
  await confirmed.scrollIntoViewIfNeeded();
  await page.screenshot({path:resolve(out,'moynak-source-relations.png'),fullPage:true});
  await spatial.scrollIntoViewIfNeeded();
  await page.screenshot({path:resolve(out,'moynak-spatial-neighbors.png'),fullPage:true});
  await writeFile(resolve(out,'receipt.json'),JSON.stringify({status:'PASS',authentication:'ordinary role user registration and UI login',api_mocks:false,canonical_entity_id:canonical,documentary_relation:documentary,shared_river_associations:shared,spatial_neighbors:data.spatial_neighbors,original_card_layout:true,hydraulic_causality_inferred:false},null,2));
});
