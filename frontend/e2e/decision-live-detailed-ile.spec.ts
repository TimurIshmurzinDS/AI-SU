import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';

test('live detailed Ile request retains seven station Q/H charts and source-qualified tables',async({page})=>{
  test.skip(process.env.LIVE_DECISION_VERIFICATION!=='1','Explicit live Decision verification required');
  test.setTimeout(300000);
  const question='дай оценку водных показателей по реке Иле, дай графики, таблицы, подробную аналатическую информацию';
  const email=`decision-verification-${randomUUID()}@example.com`,password=`Verify-${randomUUID()}-aA1!`;
  const registration=await page.request.post('/api/auth/register',{data:{email,password,full_name:'Local detailed Ile verification'}});
  expect(registration.status()).toBe(201);expect((await registration.json()).role).toBe('user');
  await page.goto('/login');await page.locator('input[type="email"]').fill(email);await page.locator('input[type="password"]').fill(password);
  await page.locator('button[type="submit"]').click();await expect(page).not.toHaveURL(/\/login/,{timeout:30000});
  await page.setViewportSize({width:1440,height:1000});await page.goto('/agents');
  await page.locator('.aw-composer textarea').fill(question);
  const responsePromise=page.waitForResponse(r=>r.request().method()==='POST'&&r.url().includes('/decision'),{timeout:240000});
  await page.locator('.aw-composer .aw-primary-button').click();
  const response=await responsePromise;expect(response.status()).toBe(200);const report=await response.json();
  expect(report.status).toBe('completed');expect(report.content_json.question).toBe(question);
  expect(report.content_json.demand.intent).toBe('RIVER_WATER_STATISTICS');
  const evidence=report.content_json.evidence;
  expect(evidence.river.entity_id).toBe('ent_b4e4255bf6645527b05a0e2871dc4520');
  expect(evidence.stations).toHaveLength(7);expect(evidence.sources.length).toBeGreaterThan(0);
  const ids=new Set(evidence.stations.map((r:any)=>r.station_entity_id));expect(ids.size).toBe(7);
  for(const station of evidence.stations){expect(station.relation_evidence.source_backed).toBe(true);expect(station.relation_id).toBeTruthy();}
  for(const row of evidence.monthly_statistics){
    expect(ids.has(row.entity_id)).toBe(true);
    expect(row.unit).toBe(row.parameter_name==='discharge'?'m3/s':'cm');
    expect(row.valid_days).toBeGreaterThanOrEqual(0);
    if(row.valid_days===0)expect(row.average_value).toBeNull();
  }
  const attachment=page.getByTestId('river-statistics').first();await expect(attachment).toBeVisible({timeout:30000});
  const selector=attachment.getByTestId('river-series-select');
  const values=await selector.locator('option').evaluateAll(options=>options.map(o=>(o as HTMLOptionElement).value));
  expect(new Set(values.map(v=>JSON.parse(v)[0])).size).toBe(7);
  const out=resolve(process.env.SATELLITE_E2E_OUTPUT??'../output/decision-agent-debug-20261118/detailed-ile/live-browser');await mkdir(out,{recursive:true});
  for(const [parameter,unit]of [['discharge','м³/с'],['water_level','см']]){
    const value=values.find(v=>JSON.parse(v)[1]===parameter);expect(value).toBeTruthy();await selector.selectOption(value!);
    await expect(attachment).toContainText(unit);await expect(attachment.locator('.recharts-line-curve')).toHaveCount(1);
    if(parameter==='water_level')await expect(attachment).toContainText('местного нуля');
    await attachment.locator('summary').click();await expect(attachment.locator('table')).toBeVisible();
    await expect(attachment.locator('thead')).toContainText('Конфликтных дней');
    await expect(attachment).toContainText('не заменяются нулём');
    await attachment.scrollIntoViewIfNeeded();await page.screenshot({path:resolve(out,`${parameter}-chat.png`),fullPage:true});
    await attachment.locator('summary').click();
  }
  await page.locator('.aw-report-message-header .aw-inline-actions button').first().click();
  const drawer=page.locator('.aw-drawer');await expect(drawer).toBeVisible();
  const drawerChart=drawer.getByTestId('river-statistics');await expect(drawerChart).toBeVisible();
  expect(await drawerChart.getByTestId('river-series-select').locator('option').count()).toBe(values.length);
  await drawerChart.scrollIntoViewIfNeeded();await page.screenshot({path:resolve(out,'detailed-report-drawer.png'),fullPage:true});
  await writeFile(resolve(out,'response.json'),JSON.stringify(report,null,2));
  await writeFile(resolve(out,'receipt.json'),JSON.stringify({status:'PASS',question,report_id:report.id,station_count:7,series_count:values.length,units:['m3/s','cm'],same_station_unit_separation:true,chat_chart:true,drawer_chart:true,monthly_table:true,source_qualified:true,api_mocks:false,authentication:'ordinary user registration and UI login'},null,2));
});
