#!/usr/bin/env node
// Read-only acceptance of a fresh report already created/saved by its owner.
// Login is the only POST. No mocks, report mutations, container or data changes.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {parseArgs} from 'node:util';
import {validateSavedReport,validateSelectedCsv,canonicalEvidence,validateBaseUrl,expectedMaskUrls,isReadOnlyBrowserRequest,validateCredentialPrivacy} from './open_water_ui_contract.mjs';

const {values}=parseArgs({options:{'base-url':{type:'string'},'report-id':{type:'string'},
  'credentials-file':{type:'string'},output:{type:'string'},'frontend-dir':{type:'string'},
  'browser-channel':{type:'string'},'max-report-age-minutes':{type:'string',default:'120'},help:{type:'boolean'}}});
if(values.help){
  console.log('node scripts/verify_open_water_ui.mjs --base-url https://aisu.kaznu.kz --report-id ID --credentials-file /secure/qa.json --output NEW_DIRECTORY\n'+
    'Requires a fresh, uniquely titled, already saved report for 2023-10-21 through 2026-10-21.\n'+
    'Read-only except login; never creates, deletes or edits reports. Optional: --frontend-dir PATH --browser-channel chrome --max-report-age-minutes 120');
}else{
  try{await main();}catch(error){console.error(`OPEN_WATER_UI_ACCEPTANCE_FAILED: ${error.message}`);process.exitCode=1;}
}

async function main(){
  assert(values['base-url']&&values['report-id']&&values['credentials-file']&&values.output,'REQUIRED_OPTIONS_MISSING; use --help');
  const base=validateBaseUrl(values['base-url']),reportId=Number(values['report-id']);
  assert(Number.isInteger(reportId)&&reportId>0,'REPORT_ID_INVALID');
  const maxAgeMinutes=Number(values['max-report-age-minutes']);
  assert(Number.isFinite(maxAgeMinutes)&&maxAgeMinutes>0&&maxAgeMinutes<=1440,'REPORT_AGE_LIMIT_INVALID');
  const privateFile=path.resolve(values['credentials-file']);
  const permissions=await fs.stat(privateFile);
  assert(permissions.isFile(),'CREDENTIAL_FILE_REQUIRED');
  validateCredentialPrivacy(process.platform,permissions.mode);
  let access;
  try{access=JSON.parse(await fs.readFile(privateFile,'utf8'));}
  catch{throw new Error('CREDENTIAL_FILE_JSON_INVALID');}
  assert(typeof access.email==='string'&&access.email&&typeof access.password==='string'&&access.password,'CREDENTIAL_FIELDS_REQUIRED');
  const output=path.resolve(values.output);await fs.mkdir(output,{mode:0o700}); // never overwrite a previous receipt
  const require=createRequire(path.resolve(values['frontend-dir']??fileURLToPath(new URL('../frontend',import.meta.url)),'package.json'));
  let browser,page,stage='BROWSER_START';
  const evidence={state:'FAIL',acceptance_scope:'FRESH_SAVED_FULL_ARCHIVE_REPORT_REAL_UI_THREE_SCOPES',
    generated_at:new Date().toISOString(),base_url:base,report_id:reportId,mocked_api:false,
    report_created_by_runner:false,report_writes_performed:false,checks:[],reopened_checks:[],
    browser_errors:[],scientific_validation:'COMPUTED_UNVALIDATED',
    limitations:['Technical UI acceptance is not independent classification accuracy.',
      'Report creation/save is performed by its owner before this read-only run; persistence and reopening are checked.']};
  try{
    const {chromium,expect}=require('@playwright/test');
    browser=await chromium.launch(values['browser-channel']?{channel:values['browser-channel'],headless:true}:{headless:true});
    const context=await browser.newContext({viewport:{width:1680,height:1080},locale:'ru-RU',acceptDownloads:true,serviceWorkers:'block'});
    evidence.blocked_browser_write_attempts=[];
    await context.route('**/*',route=>{
      const request=route.request();
      if(!isReadOnlyBrowserRequest(request.method())){
        const url=new URL(request.url());
        evidence.blocked_browser_write_attempts.push({method:request.method(),origin:url.origin,path:url.pathname});
        return route.abort('blockedbyclient');
      }
      return route.continue();
    });
    const get=async route=>{
      const response=await context.request.get(base+route,{timeout:180000,maxRedirects:0});
      assert.equal(response.status(),200,`GET_${route.split('?')[0]}_HTTP_${response.status()}`);
      return response.json();
    };
    stage='LOGIN';
    const login=await context.request.post(base+'/api/auth/login',{data:{email:access.email,password:access.password},timeout:60000,maxRedirects:0});
    assert.equal(login.status(),200,`LOGIN_HTTP_${login.status()}`);
    stage='SAVED_REPORT_PREFLIGHT';
    const saved=await get(`/api/agent-hub/reports/${reportId}`);
    const contract=validateSavedReport(saved,{maxAgeMinutes});
    const library=await get('/api/agent-hub/reports?limit=500');
    assert(Array.isArray(library),'REPORT_LIBRARY_INVALID');
    const titled=library.filter(row=>row.title===saved.title);
    assert(titled.length===1&&titled[0].id===reportId,'UNIQUE_QA_REPORT_TITLE_REQUIRED');
    const attachments=canonicalEvidence(contract.attachments);
    await fs.writeFile(path.join(output,'saved-report.json'),JSON.stringify(saved,null,2)+'\n',{mode:0o600});
    stage='READ_ONLY_APIS';
    const jobs=await get('/api/eo/full-extent/jobs');
    for(const {entityId,series} of contract.series){
      const geometry=await get('/api/eo/surface-area-analysis/geometry?'+new URLSearchParams({
        entity_id:entityId,spatial_id:series.aoi_spatial_id,checksum:series.aoi_checksum}));
      assert.equal(geometry.object_scope,series.object_scope,'AOI_SCOPE_MISMATCH');
      assert.equal(geometry.checksum,series.aoi_checksum,'AOI_CHECKSUM_MISMATCH');
      assert(jobs.items?.some(job=>job.job_id===series.job_id),'MATCHING_ARCHIVE_JOB_MISSING');
    }
    evidence.api_preflight=true;
    await context.addInitScript(()=>{for(const key of ['language','i18nextLng'])localStorage.setItem(key,'ru');localStorage.setItem('theme','light');});
    page=await context.newPage();page.on('pageerror',error=>evidence.browser_errors.push(error.message));
    const open=async()=>{
      await page.goto(base+'/agents',{waitUntil:'domcontentloaded'});
      assert.equal(new URL(page.url()).origin,base,'UI_ORIGIN_CHANGED');
      await page.getByText(saved.title,{exact:true}).first().click({timeout:60000});
      const drawer=page.locator('.aw-drawer');await expect(drawer).toBeVisible();
      return drawer;
    };
    const scopeFor=label=>/дельт|delta|атырау/i.test(label)?'ILI_DELTA':/балхаш|балқаш|balkhash/i.test(label)?'BALKHASH_LAKE':/иле|или|іле|ili/i.test(label)?'ILI_KAZAKHSTAN_RIVER':null;
    const imageReady=async(card,observations,jobId)=>{
      const expected=expectedMaskUrls(observations,base,jobId);
      await expect.poll(()=>card.locator('.leaflet-image-layer').evaluateAll(images=>images.map(image=>({src:image.src,loaded:image.complete&&image.naturalWidth>0})))
        .then(images=>images.length===expected.length&&images.every(image=>image.loaded)
          &&JSON.stringify(images.map(image=>image.src).sort())===JSON.stringify(expected)),{timeout:300000}).toBe(true);
    };
    const inspect=async(drawer,reopened)=>{
      const cards=drawer.getByTestId('surface-area-attachment');
      await expect(cards.first()).toBeVisible({timeout:120000});
      const seen=new Set();
      for(let index=0;index<await cards.count();index++){
        const card=cards.nth(index),selector=card.locator(':scope > label select');
        const options=await selector.locator('option').evaluateAll(nodes=>nodes.map(node=>({value:node.value,label:node.textContent})));
        assert(options.length,'SERIES_SELECTOR_MISSING');
        for(const option of options){
          const scope=scopeFor(option.label);assert(scope&&!seen.has(scope),'UI_SCOPE_AMBIGUOUS_OR_DUPLICATED');seen.add(scope);
          const record=contract.series.find(row=>row.series.object_scope===scope);assert(record,'UI_SCOPE_NOT_IN_SAVED_REPORT');
          const {entityId,label,series}=record;
          stage=`${reopened?'REOPENED':'INITIAL'}_${scope}`;
          await selector.selectOption(option.value);
          await expect(card.locator('.sa-workbench__table tbody tr')).toHaveCount(37);
          await expect(card.getByTestId('surface-area-chart').locator('svg').first()).toBeVisible();
          const current=card.locator('.sa-selectors select').first(),baseline=card.locator('.sa-selectors select').nth(1);
          const a=series.observations.find(row=>row.date.startsWith('2024-05')),
            b=series.observations.find(row=>row.date.startsWith('2025-05'));
          assert(a&&b&&a.product_id!==b.product_id,'BOTH_DISTINCT_SELECTED_SAME_SEASON_MONTHS_REQUIRED');
          if(reopened){
            const selectedId=await current.inputValue();
            const selected=series.observations.find(row=>row.product_id===selectedId);
            assert(selected,'REOPENED_OBSERVATION_NOT_IN_SAVED_REPORT');
            await imageReady(card,[{row:selected,palette:'cyan'}],series.job_id);
            evidence.reopened_checks.push({scope,monthly_rows:37,chart_visible:true,mask_loaded:true});
            continue;
          }
          await card.getByRole('checkbox',{name:'Выбрать строку: 2024-05',exact:true}).check();
          await card.getByRole('checkbox',{name:'Выбрать строку: 2025-05',exact:true}).check();
          await card.getByRole('button',{name:'Показать выбранное на карте',exact:true}).click();
          await expect(current).toHaveValue(b.product_id);await expect(baseline).toHaveValue(a.product_id);
          await imageReady(card,[{row:a,palette:'orange'},{row:b,palette:'cyan'}],series.job_id);
          await expect.poll(()=>card.locator('.sa-map img.leaflet-tile').evaluateAll(images=>images.some(image=>image.complete&&image.naturalWidth>0)),{timeout:60000}).toBe(true);
          const [download]=await Promise.all([page.waitForEvent('download',{timeout:60000}),card.getByRole('button',{name:'CSV выбранных',exact:true}).click()]);
          const csvPath=path.join(output,`${scope}-selected.csv`);await download.saveAs(csvPath);
          validateSelectedCsv(await fs.readFile(csvPath,'utf8'),{entityId,label,series,months:['2024-05','2025-05']});
          await card.locator('.sa-map').screenshot({path:path.join(output,`${scope}-map.png`)});
          await card.getByTestId('surface-area-chart').getByRole('button',{name:/^2024-05:/}).click();
          await expect(current).toHaveValue(a.product_id);
          await imageReady(card,[{row:a,palette:'orange'},{row:a,palette:'cyan'}],series.job_id);
          await card.locator('.sa-chart').screenshot({path:path.join(output,`${scope}-chart.png`)});
          evidence.checks.push({scope,entity_id:entityId,monthly_rows:37,selected_months:['2024-05','2025-05'],
            row_selection_changes_date_and_masks:true,all_expected_images_loaded:true,basemap_loaded:true,
            exact_selected_csv_verified:true,chart_click_changes_date_and_masks:true});
        }
      }
      assert.equal(seen.size,3,'THREE_UI_SCOPES_REQUIRED');
    };
    stage='INITIAL_UI';await inspect(await open(),false);
    stage='PERSISTENCE_REOPEN';
    await page.reload({waitUntil:'domcontentloaded'});
    const fetched=await get(`/api/agent-hub/reports/${reportId}`),again=validateSavedReport(fetched,{maxAgeMinutes});
    assert.equal(canonicalEvidence(again.attachments),attachments,'SAVED_ATTACHMENTS_CHANGED');
    await inspect(await open(),true);
    assert.deepEqual(evidence.browser_errors,[],'BROWSER_ERRORS');
    assert.deepEqual(evidence.blocked_browser_write_attempts,[],'BROWSER_ATTEMPTED_MUTATING_REQUEST');
    evidence.state='PASS';evidence.persistence_reopen=true;
  }catch(error){
    evidence.failed_stage=stage;evidence.error=String(error.message).slice(0,3000);
    if(page)await page.screenshot({path:path.join(output,'failure.png'),fullPage:true}).catch(()=>{});
    throw error;
  }finally{
    await fs.writeFile(path.join(output,'acceptance.json'),JSON.stringify(evidence,null,2)+'\n',{mode:0o600});
    if(browser)await browser.close();
  }
  console.log(JSON.stringify({state:evidence.state,report_id:reportId,scopes:evidence.checks.length,output}));
}
