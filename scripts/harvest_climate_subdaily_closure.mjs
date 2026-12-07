// Same public export interface as harvest_basin_climate_refresh; separate 3h raw namespace.
import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {readFile,writeFile,mkdir,link,unlink} from 'node:fs/promises';
import {createHash} from 'node:crypto';import path from 'node:path';
const ROOT=path.resolve(import.meta.dirname,'..'),BASE=path.join(ROOT,'output/ecodata-kazhydromet-closure-20261118/climate');
const OUT=path.resolve(process.argv[2]||path.join(BASE,'subdaily-sample'));
if(!OUT.startsWith(BASE+path.sep))throw Error('Outside closure namespace');
const plan=JSON.parse(await readFile(path.join(OUT,'request-plan.json'))),URL='http://ecodata.kz:3838/dm_climat_ru/';
const sha=b=>createHash('sha256').update(b).digest('hex');
async function immutable(file,b){b=Buffer.from(b);try{if(!(await readFile(file)).equals(b))throw Error('Immutable conflict');return;}catch(e){if(e.code!=='ENOENT')throw e;}const t=file+'.'+process.pid+'.partial';await writeFile(t,b,{flag:'wx'});try{await link(t,file);}finally{await unlink(t);}}
await mkdir(path.join(OUT,'raw'),{recursive:true});
const browser=await chromium.launch({executablePath:process.env.CLIMATE_BROWSER_EXECUTABLE||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
try{
 const page=await browser.newPage();await page.goto(URL,{waitUntil:'domcontentloaded',timeout:60000});
 await page.locator('a[data-value="vyborka"]').evaluate(e=>e.click());await page.waitForFunction(()=>document.querySelector('#stn_vb')?.selectize,{timeout:60000});
 await page.locator('#allreg_vb').click();await page.waitForFunction(()=>Object.keys(document.querySelector('#stn_vb').selectize.options).length>200);
 await page.evaluate(()=>Shiny.setInputValue('vb_type','3h'));await page.waitForFunction(()=>Object.keys(document.querySelector('#vb_params').selectize.options).includes('temp_3h_air'));
 const parameters=await page.evaluate(()=>document.querySelector('#vb_params').selectize.options);
 await immutable(path.join(OUT,'parameter-controls.json'),JSON.stringify(parameters,null,2));
 for(const station of plan.stations){
  const target=path.join(OUT,'raw',station.station_id+'-3h-all.xlsx'),proofFile=target+'.proof.json';
  try{const p=JSON.parse(await readFile(proofFile));if(sha(await readFile(target))!==p.sha256||JSON.stringify(p.dates)!==JSON.stringify([plan.requested_start,plan.requested_end]))throw Error('Cache mismatch');console.log(JSON.stringify({cached:station.station_id}));continue;}catch(e){if(e.code!=='ENOENT')throw e;}
  await page.evaluate(({station,plan})=>{document.querySelector('#stn_vb').selectize.setValue([station.station_id]);document.querySelector('#vb_params').selectize.setValue(Object.keys(document.querySelector('#vb_params').selectize.options));Shiny.setInputValue('date_vb:shiny.date',[plan.requested_start,plan.requested_end]);},{station,plan});
  await page.locator('#vb_go').click();await page.waitForTimeout(1500);await page.waitForFunction(()=>!document.documentElement.classList.contains('shiny-busy'),{timeout:300000});
  const state=await page.evaluate(()=>({href:document.querySelector('#dl_vb').getAttribute('href'),station:Shiny.shinyapp.$inputValues.stn_vb,dates:Shiny.shinyapp.$inputValues['date_vb:shiny.date'],type:Shiny.shinyapp.$inputValues.vb_type,parameters:Shiny.shinyapp.$inputValues.vb_params}));
  if(state.type!=='3h'||JSON.stringify(state.station)!==JSON.stringify([station.station_id])||JSON.stringify(state.dates)!==JSON.stringify([plan.requested_start,plan.requested_end])||JSON.stringify([...state.parameters].sort())!==JSON.stringify(Object.keys(parameters).sort()))throw Error('Request mismatch');
  const response=await page.request.get(new globalThis.URL(state.href,URL).href,{timeout:300000});if(!response.ok())throw Error('HTTP '+response.status());
  const bytes=await response.body();await immutable(target,bytes);if(bytes.length<1000||bytes.length>200000000||bytes[0]!==80||bytes[1]!==75)throw Error('Unexpected XLSX');
  await immutable(proofFile,JSON.stringify({source_url:URL,station_id:station.station_id,dates:state.dates,type:state.type,parameters:state.parameters,bytes:bytes.length,sha256:sha(bytes),retrieved_at:new Date().toISOString(),status:'RAW_ACQUIRED_NOT_NORMALIZED'},null,2));
  console.log(JSON.stringify({downloaded:station.station_id,bytes:bytes.length}));
 }
}finally{await browser.close();}

