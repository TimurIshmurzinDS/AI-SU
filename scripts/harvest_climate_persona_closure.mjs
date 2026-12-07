// Extends the existing Shiny/DataTables acquisition used by harvest_basin_climate_normals.
// Raw all-region tables are archived before any station/parameter normalization.
import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {readFile,writeFile,mkdir,link,unlink,appendFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import path from 'node:path';
import {personaRequests,assertInputs} from './climate_closure_requests.mjs';
const ROOT=path.resolve(import.meta.dirname,'..');
const historicalRegions=process.argv.includes('--historical-regions');
const otherRegions=process.argv.includes('--annual-other-regions');
const annualOnly=process.argv.includes('--annual-regions')||otherRegions;
const OUT=path.join(ROOT,'output/ecodata-kazhydromet-closure-20261118/climate',historicalRegions?'persona-historical-regions':otherRegions?'persona-annual-other-regions':annualOnly?'persona-annual-regions':'persona');
const URL='http://ecodata.kz:3838/app_persona/';
const sha=b=>createHash('sha256').update(b).digest('hex');
async function immutable(p,b){b=Buffer.from(b);try{if(!(await readFile(p)).equals(b))throw Error('Immutable conflict');return;}catch(e){if(e.code!=='ENOENT')throw e;}
 const t=p+'.'+process.pid+'.partial';await writeFile(t,b,{flag:'wx'});try{await link(t,p);}finally{await unlink(t);}}
await mkdir(path.join(OUT,'raw'),{recursive:true});
const invBytes=await readFile(path.join(OUT,'../inventory/app_persona.json'));
const inventory=JSON.parse(invBytes);let requests=personaRequests(inventory,'2026-11-18',otherRegions);
if(historicalRegions){
 const controls=Object.fromEntries(inventory.controls.map(c=>[c.id,c]));
 requests=requests.filter(r=>r.table==='spr_temp_17').flatMap(r=>['KZ-ABA','KZ-ALM','KZ-KAR','KZ-ZHA','KZ-ZHE'].filter(region=>Object.hasOwn(controls['region_'+r.table].options,region)).map(region=>({...r,id:r.table+'-'+region,inputs:{...r.inputs,['region_'+r.table]:region}})));
}
if(annualOnly)requests=requests.filter(r=>r.table.startsWith('ej_'));
if(otherRegions)requests=requests.filter(r=>!['KZ-ABA','KZ-ALM','KZ-KAR','KZ-ZHA','KZ-ZHE'].includes(r.inputs['region_'+r.table]));
else {
 // Resume the original snapshot exactly; the separate annual-regions run corrects provider ALL failures.
 try{requests=JSON.parse(await readFile(path.join(OUT,'request-plan.json'))).requests;}catch(e){if(e.code!=='ENOENT')throw e;}
}
// Historical tables first expose the reference definitions quickly; annual then monthly.
requests.sort((a,b)=>(a.table.startsWith('spr')?0:a.table.startsWith('ej')?1:2)-(b.table.startsWith('spr')?0:b.table.startsWith('ej')?1:2));
await immutable(path.join(OUT,'request-plan.json'),JSON.stringify({source_url:URL,inventory_sha256:sha(invBytes),requests},null,2));
const browser=await chromium.launch({executablePath:process.env.CLIMATE_BROWSER_EXECUTABLE||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
try{
 const page=await browser.newPage();await page.goto(URL,{waitUntil:'domcontentloaded',timeout:60000});
 await page.waitForFunction(()=>window.Shiny?.shinyapp?.$socket?.readyState===1,{timeout:60000});
 const docs=await page.evaluate(()=>Object.fromEntries([...document.querySelectorAll('.tab-pane')].filter(e=>!e.id.startsWith('shiny-tab-tab_')).map(e=>[e.id,{text:e.textContent,html:e.innerHTML}])));
 // Snapshot once; subsequent raw acquisitions preserve it rather than overwrite.
 try{await readFile(path.join(OUT,'methodology-and-station-lists.json'));}catch(e){if(e.code!=='ENOENT')throw e;await immutable(path.join(OUT,'methodology-and-station-lists.json'),JSON.stringify(docs,null,2));}
 for(const request of requests){
  const target=path.join(OUT,'raw',request.id+'.json'),proofPath=target+'.proof.json';
  try{const proof=JSON.parse(await readFile(proofPath));if(sha(await readFile(target))!==proof.sha256)throw Error('Cache SHA mismatch');assertInputs(request.inputs,proof.requested_inputs);console.log(JSON.stringify({cached:request.id}));continue;}catch(e){if(e.code!=='ENOENT')throw e;}
  try{
   await page.locator('a[data-value="'+request.tab+'"]').evaluate(e=>e.click());
   await page.evaluate(inputs=>{for(const [k,v] of Object.entries(inputs)){const e=document.getElementById(k);if(e?.selectize)e.selectize.setValue(v);else Shiny.setInputValue(k,v);}},request.inputs);
   await page.waitForTimeout(1200);
   await page.waitForFunction(()=>!document.documentElement.classList.contains('shiny-busy'),{timeout:90000});
   await page.waitForFunction(k=>window.jQuery?.fn?.dataTable?.settings&&Array.from(jQuery.fn.dataTable.settings).some(s=>document.getElementById('table_'+k)?.contains(s.nTable)),request.table,{timeout:30000});
   await page.evaluate(k=>{const s=Array.from(jQuery.fn.dataTable.settings).find(s=>document.getElementById('table_'+k)?.contains(s.nTable));jQuery(s.nTable).DataTable().page.len(-1).draw();},request.table);
   await page.waitForFunction(k=>{const s=Array.from(jQuery.fn.dataTable.settings).find(s=>document.getElementById('table_'+k)?.contains(s.nTable));if(!s)return false;const info=jQuery(s.nTable).DataTable().page.info();return info&&info.end===info.recordsDisplay},request.table,{timeout:60000});
   const result=await page.evaluate(({table,inputs})=>{const wrapper=document.getElementById('table_'+table),s=Array.from(jQuery.fn.dataTable.settings).find(s=>wrapper.contains(s.nTable)),el=s.nTable,dt=jQuery(el).DataTable();return{caption:wrapper.querySelector('caption')?.textContent,header_html:(el.querySelector('thead')||wrapper.querySelector('thead'))?.outerHTML,rows:dt.data().toArray(),info:dt.page.info(),source_inputs:Object.fromEntries(Object.keys(inputs).map(k=>[k,Shiny.shinyapp.$inputValues[k]])),tab_text:document.querySelector('#shiny-tab-tab_'+table)?.textContent};},request);
   assertInputs(request.inputs,result.source_inputs);if(result.rows.length!==result.info.recordsDisplay)throw Error('Incomplete table');
   const bytes=Buffer.from(JSON.stringify(result,null,2));await immutable(target,bytes);
   await immutable(proofPath,JSON.stringify({source_url:URL,request,requested_inputs:result.source_inputs,sha256:sha(bytes),bytes:bytes.length,rows:result.rows.length,retrieved_at:new Date().toISOString(),status:result.rows.length?'RAW_ACQUIRED_NOT_NORMALIZED':'EMPTY_RESPONSE_NOT_ABSENCE_PROOF'},null,2));
   console.log(JSON.stringify({downloaded:request.id,rows:result.rows.length,bytes:bytes.length}));
  }catch(e){await appendFile(path.join(OUT,'failures.jsonl'),JSON.stringify({request_id:request.id,error_type:e.name,error_message:e.message,at:new Date().toISOString()})+'\n');console.log(JSON.stringify({failed:request.id,error_type:e.name,error_message:e.message}));}
 }
}finally{await browser.close();}
