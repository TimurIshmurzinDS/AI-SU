// Small synthetic contracts test the verifier, never provide deployment evidence.
import assert from 'node:assert/strict';
import test from 'node:test';
import {validateSavedReport, validateSelectedCsv, canonicalEvidence, validateBaseUrl, expectedMaskUrls, isReadOnlyBrowserRequest, validateCredentialPrivacy} from '../../../../scripts/open_water_ui_contract.mjs';

const now=Date.parse('2026-10-27T05:00:00Z');
const lake='ent_574a2e7e7c6d589ea0162d407a844559',ili='ent_b4e4255bf6645527b05a0e2871dc4520';
function fixture(){
  const series=scope=>({series_id:scope,object_scope:scope,scope:'FULL_REQUESTED_AOI',aoi_checksum:'hash-'+scope,
    method_version:'test-only',monthly:Array.from({length:37},(_,i)=>({
      month:`${2023+Math.floor((9+i)/12)}-${String((9+i)%12+1).padStart(2,'0')}`,
      area_km2:i,full_calendar_month:i!==0&&i!==36,calendar_eligible:i!==0&&i!==36,
      comparative_eligible:i!==0&&i!==36,quality_state:'COMPLETE'})),
    observations:[{scientific_validation:'COMPUTED_UNVALIDATED'}]});
  return {id:12,title:'QA report',generated_at:'2026-10-27T04:50:00Z',content_json:{attachments:[
    {kind:'surface_area_analysis',entity_id:lake,start:'2023-10-21',end:'2026-10-21',warnings:['SCIENTIFIC_VALIDATION_INCOMPLETE'],series:[series('BALKHASH_LAKE')]},
    {kind:'surface_area_analysis',entity_id:ili,start:'2023-10-21',end:'2026-10-21',warnings:['SCIENTIFIC_VALIDATION_INCOMPLETE'],series:[series('ILI_DELTA'),series('ILI_KAZAKHSTAN_RIVER')]},
  ]}};
}

test('requires recent persisted exact-window report with two entities and three independent scopes',()=>{
  const result=validateSavedReport(fixture(),{now});
  assert.equal(result.series.length,3);
  assert.equal(result.monthlyOutcomes,111);
});
for(const problem of ['old','36months','wrong-window','third-entity','duplicate-scope','bounded','promoted','partial-comp']){
  test(`rejects false full-archive acceptance: ${problem}`,()=>{
    const report=fixture(),a=report.content_json.attachments;
    if(problem==='old')report.generated_at='2026-10-23T00:00:00Z';
    if(problem==='36months')a[0].series[0].monthly.pop();
    if(problem==='wrong-window')a[1].start='2024-01-01';
    if(problem==='third-entity')a.push({...structuredClone(a[1]),entity_id:'invented'});
    if(problem==='duplicate-scope')a[1].series[1].object_scope='ILI_DELTA';
    if(problem==='bounded')a[0].series[0].scope='BOUNDED_ANALYSIS_ZONE';
    if(problem==='promoted')a[0].series[0].observations[0].scientific_validation='VALIDATED';
    if(problem==='partial-comp')a[0].series[0].monthly[1].quality_state='PARTIAL';
    assert.throws(()=>validateSavedReport(report,{now}));
  });
}

const label='comma, quote " and\nnewline';
const series={series_id:'s',object_scope:'ILI_DELTA',scope:'FULL_REQUESTED_AOI',aoi_spatial_id:'zone',
  aoi_checksum:'a',method_version:'m',parameters_hash:'p',monthly:[
    {month:'2024-05',area_km2:1.25,area_lower_km2:1,area_upper_km2:2,quality_state:'COMPLETE',sample_count:2,
      product_ids:['a','b'],window_start:'2024-05-01',window_end:'2024-05-31',full_calendar_month:true,comparative_eligible:true,quality_flags:[],unavailable_reason:null},
    {month:'2025-05',area_km2:0,area_lower_km2:0,area_upper_km2:0,quality_state:'PARTIAL',sample_count:1,
      product_ids:['z'],window_start:'2025-05-01',window_end:'2025-05-31',full_calendar_month:true,comparative_eligible:false,quality_flags:['CLOUD_LIMITED'],unavailable_reason:null},
  ]};
const header='entity_id,label,series_id,object_scope,scope,aoi_spatial_id,aoi_checksum,method_version,parameters_hash,month,area_km2,area_lower_km2,area_upper_km2,quality_state,sample_count,product_ids,window_start,window_end,full_calendar_month,comparative_eligible,quality_flags,unavailable_reason';
function csvFor(patches={},omitted=[]){
  const names=header.split(',').filter(name=>!omitted.includes(name));
  const records=[
    [ili,label,'s','ILI_DELTA','FULL_REQUESTED_AOI','zone','a','m','p','2024-05','1.25','1','2','COMPLETE','2','a;b','2024-05-01','2024-05-31','true','true','',''],
    [ili,label,'s','ILI_DELTA','FULL_REQUESTED_AOI','zone','a','m','p','2025-05','0','0','0','PARTIAL','1','z','2025-05-01','2025-05-31','true','false','CLOUD_LIMITED',''],
  ].map(row=>Object.fromEntries(header.split(',').map((name,index)=>[name,row[index]])));
  Object.assign(records[0],patches);
  return '\uFEFF'+names.join(',')+'\r\n'+records.map(row=>names.map(name=>'"'+String(row[name]).replaceAll('"','""')+'"').join(',')).join('\r\n');
}
const csv=csvFor();
test('selected CSV parses quoted multiline fields and preserves real zero',()=>{
  const rows=validateSelectedCsv(csv,{entityId:ili,label,series,months:['2024-05','2025-05']});
  assert.equal(rows.length,2);
  assert.equal(rows[0].label,'comma, quote " and\nnewline');
});
for(const problem of ['extra','duplicate','other-scope','wrong-value','malformed','missing-value']){
  test(`selected CSV cannot pass with ${problem}`,()=>{
    let value=csv;
    if(problem==='extra')value+='\r\n'+value.split('\r\n')[1];
    if(problem==='duplicate')value=value.replace('2025-05','2024-05');
    if(problem==='other-scope')value=value.replace('ILI_DELTA','BALKHASH_LAKE');
    if(problem==='wrong-value')value=value.replace('1.25','12.5');
    if(problem==='malformed')value+='"';
    if(problem==='missing-value')value=csvFor({area_km2:''});
    assert.throws(()=>validateSelectedCsv(value,{entityId:ili,label,series,months:['2024-05','2025-05']}));
  });
}
for(const field of ['scope','aoi_spatial_id','parameters_hash','area_lower_km2','area_upper_km2','quality_state',
  'sample_count','product_ids','window_start','window_end','full_calendar_month','comparative_eligible','quality_flags','unavailable_reason']){
  test(`CSV preserves ${field}, including its required column`,()=>{
    for(const value of [csvFor({[field]:'CORRUPTED'}),csvFor({},[field])])assert.throws(()=>
      validateSelectedCsv(value,{entityId:ili,label,series,months:['2024-05','2025-05']}));
  });
}

test('every selected observation needs its own dated same-job raster set',()=>{
  const row=date=>({date,mask_tiles:[{url:`/api/eo/full-extent/jobs/job/months/${date.slice(0,7)}/tiles/tile.png`,sha256:'a'.repeat(64)}]});
  const a=row('2024-05-01'),b=row('2025-05-01');
  assert.equal(expectedMaskUrls([{row:a,palette:'orange'},{row:b,palette:'cyan'}],'https://aisu.kaznu.kz','job').length,2);
  const urls=expectedMaskUrls([{row:a,palette:'cyan'}],'https://aisu.kaznu.kz','job');
  assert.equal(new URL(urls[0]).searchParams.get('sha256'),'a'.repeat(64));
  assert.throws(()=>expectedMaskUrls([{row:a,palette:'orange'},{row:{date:b.date,mask_tiles:[]},palette:'cyan'}],'https://aisu.kaznu.kz','job'));
  assert.throws(()=>expectedMaskUrls([{row:a,palette:'orange'},{row:{...b,mask_tiles:a.mask_tiles},palette:'cyan'}],'https://aisu.kaznu.kz','job'));
});
test('browser guard allows reads, never mutating requests, even a browser login POST',()=>{
  assert.equal(isReadOnlyBrowserRequest('GET'),true);
  assert.equal(isReadOnlyBrowserRequest('HEAD'),true);
  for(const method of ['POST','PATCH','DELETE','PUT'])assert.equal(isReadOnlyBrowserRequest(method),false);
});
test('credential transport fails closed without supported POSIX file privacy',()=>{
  assert.doesNotThrow(()=>validateCredentialPrivacy('linux',0o100600));
  assert.throws(()=>validateCredentialPrivacy('linux',0o100644));
  assert.throws(()=>validateCredentialPrivacy('win32',0o100600));
});
test('evidence comparison ignores key order, not changed scientific or numeric content',()=>{
  assert.equal(canonicalEvidence({a:1,b:{d:2,c:3}}),canonicalEvidence({b:{c:3,d:2},a:1}));
  assert.notEqual(canonicalEvidence({value:0}),canonicalEvidence({value:null}));
});
test('credentials may only be sent to explicit HTTPS or loopback origins',()=>{
  assert.equal(validateBaseUrl('https://aisu.kaznu.kz/'),'https://aisu.kaznu.kz');
  assert.equal(validateBaseUrl('http://127.0.0.1:18084'),'http://127.0.0.1:18084');
  for(const url of ['http://aisu.kaznu.kz','https://user:pass@aisu.kaznu.kz','https://aisu.kaznu.kz/path','https://aisu.kaznu.kz/?x=1']){
    assert.throws(()=>validateBaseUrl(url));
  }
});

test('portable runner help and missing-argument refusal need no server or credentials',async()=>{
  const {spawnSync}=await import('node:child_process');
  const runner=new URL('../../../../scripts/verify_open_water_ui.mjs',import.meta.url);
  const help=spawnSync(process.execPath,[runner.pathname.replace(/^\/(\w:)/,'$1'),'--help'],{encoding:'utf8'});
  assert.equal(help.status,0,help.stderr);
  assert.match(help.stdout,/--report-id/);
  assert.match(help.stdout,/--credentials-file/);
  const missing=spawnSync(process.execPath,[runner.pathname.replace(/^\/(\w:)/,'$1')],{encoding:'utf8'});
  assert.notEqual(missing.status,0);
  assert.match(missing.stderr,/REQUIRED_OPTIONS/);
});

test('malformed credential JSON never echoes password content to logs',async()=>{
  const {spawnSync}=await import('node:child_process');
  const fs=await import('node:fs/promises');
  const {fileURLToPath}=await import('node:url');
  const folder=await fs.mkdtemp(fileURLToPath(new URL('../../../../.tmp/ui-verifier-secret-',import.meta.url)));
  const secret='NEVER_LOG_THIS_PASSWORD';
  const privatePath=folder+'/private.json';
  await fs.writeFile(privatePath,'{"email":"qa@example.invalid","password":"'+secret+'"BROKEN}',{mode:0o600});
  const runner=fileURLToPath(new URL('../../../../scripts/verify_open_water_ui.mjs',import.meta.url));
  const result=spawnSync(process.execPath,[runner,'--base-url','https://aisu.kaznu.kz','--report-id','1',
    '--credentials-file',privatePath,'--output',folder+'/out'],{encoding:'utf8'});
  assert.notEqual(result.status,0);
  assert.doesNotMatch(result.stderr,new RegExp(secret));
  assert.match(result.stderr,/CREDENTIAL_FILE_JSON_INVALID|LINUX_PRIVATE_CREDENTIAL_FILE_REQUIRED/);
  await fs.unlink(privatePath);
  await fs.rmdir(folder);
});
