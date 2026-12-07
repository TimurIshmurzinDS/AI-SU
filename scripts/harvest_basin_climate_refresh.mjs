// Public Shiny Excel exports, one reviewed basin station at a time.
import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {createHash} from 'node:crypto';
import {mkdir,readFile,writeFile,link,unlink} from 'node:fs/promises';
import path from 'node:path';
import {validateInputs} from './climate_export_identity.mjs';
const ROOT=path.resolve(import.meta.dirname,'..');
const OUT=path.resolve(process.argv[2]||'');
const allowed=path.join(ROOT,'AI-For-Energy-parser/storage/orchestration/climate-refresh-runs');
if(!OUT.startsWith(allowed+path.sep))throw new Error('Expected versioned climate refresh folder');
const RAW=path.join(OUT,'raw');
async function immutable(file,bytes){
 try{const old=await readFile(file);if(!old.equals(Buffer.from(bytes)))throw new Error('Immutable output conflict');return;}catch(e){if(e.code!=='ENOENT')throw e;}
 const temp=file+'.'+process.pid+'.partial';await writeFile(temp,bytes,{flag:'wx'});
 try{await link(temp,file);}finally{await unlink(temp);}
}
const SOURCE_URL='http://ecodata.kz:3838/dm_climat_ru/';
const plan=JSON.parse(await readFile(path.join(OUT,'request-plan.json'),'utf8'));
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
await mkdir(RAW,{recursive:true});
const browser=await chromium.launch({...(process.env.CLIMATE_BROWSER_EXECUTABLE?{executablePath:process.env.CLIMATE_BROWSER_EXECUTABLE}:process.platform==='win32'?{executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'}:{}),headless:true});
try{
 const page=await browser.newPage();
 await page.goto(SOURCE_URL,{waitUntil:'domcontentloaded',timeout:60000});
 await page.locator('a[data-value="vyborka"]').evaluate(e=>e.click());
 await page.waitForFunction(()=>document.querySelector('#stn_vb')?.selectize,{timeout:60000});
 await page.locator('#allreg_vb').click();
 await page.waitForFunction(()=>Object.keys(document.querySelector('#stn_vb').selectize.options).length>200);
 await page.evaluate(()=>Shiny.setInputValue('vb_type','dd'));
 await page.waitForFunction(()=>Object.keys(document.querySelector('#vb_params').selectize.options).includes('snow_dd'));
 const parameters=await page.evaluate(()=>document.querySelector('#vb_params').selectize.options);
 if(JSON.stringify(Object.keys(parameters).sort())!==JSON.stringify([...plan.request_parameters].sort()))throw new Error('Daily source parameter controls changed');
 await immutable(path.join(OUT,'daily-parameter-controls.json'),JSON.stringify(parameters,null,2));
 for(const station of plan.stations){
  const filename=station.station_id+'-daily-all.xlsx';const target=path.join(RAW,filename);
  let cached;try{cached=JSON.parse(await readFile(path.join(RAW,station.station_id+'.source.json'),'utf8'));}catch(e){if(e.code!=='ENOENT')throw e;}
  if(cached){
   validateInputs(cached.requested_inputs,station.station_id,[plan.requested_start,plan.requested_end],Object.keys(parameters));
   const bytes=await readFile(target);if(sha(bytes)!==cached.sha256||bytes.length!==cached.bytes||cached.source_url!==SOURCE_URL)throw new Error('Cached source identity mismatch');
   console.log(JSON.stringify({cached:station.station_id}));continue;
  }
  await page.evaluate(({station,plan})=>{
   document.querySelector('#stn_vb').selectize.setValue([station.station_id]);
   document.querySelector('#vb_params').selectize.setValue(Object.keys(document.querySelector('#vb_params').selectize.options));
   Shiny.setInputValue('date_vb:shiny.date',[plan.requested_start,plan.requested_end]);
  },{station,plan});
  await page.locator('#vb_go').click();
  await page.waitForTimeout(1000);
  await page.waitForFunction(()=>!document.documentElement.classList.contains('shiny-busy'),{timeout:180000});
  const state=await page.evaluate(()=>({href:document.querySelector('#dl_vb').getAttribute('href'),
      inputs:{station:Shiny.shinyapp.$inputValues.stn_vb,dates:Shiny.shinyapp.$inputValues['date_vb:shiny.date'],parameters:Shiny.shinyapp.$inputValues.vb_params,type:Shiny.shinyapp.$inputValues.vb_type}}));
  if(!state.href||state.inputs.station?.length!==1||state.inputs.station[0]!==station.station_id||state.inputs.type!=='dd')throw new Error('Unexpected export controls');
  validateInputs(state.inputs,station.station_id,[plan.requested_start,plan.requested_end],Object.keys(parameters));
  const response=await page.request.get(new URL(state.href,SOURCE_URL).href,{timeout:180000});
  if(!response.ok())throw new Error('Source HTTP '+response.status());
  const bytes=await response.body();
  await immutable(target,bytes);
  if(bytes.length<1000||bytes.length>200_000_000||bytes[0]!==80||bytes[1]!==75)throw new Error('Unexpected Excel payload');
  // Raw bytes already retained above; only a normalized manifest verifies their schema.
  const proof={station_id:station.station_id,station_name:station.archive_name,
      source_url:SOURCE_URL,export_handler:'dl_vb',retrieved_at:new Date().toISOString(),requested_inputs:state.inputs,
      sha256:sha(bytes),bytes:bytes.length,local_path:path.relative(ROOT,target).replaceAll('\\','/')};
  await immutable(path.join(RAW,station.station_id+'.source.json'),JSON.stringify(proof,null,2));
  console.log(JSON.stringify({downloaded:station.station_id,bytes:bytes.length}));
 }
}finally{await browser.close();}
