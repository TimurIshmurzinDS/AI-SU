// Public Shiny Excel exports, one reviewed basin station at a time.
import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {createHash} from 'node:crypto';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import path from 'node:path';
import {parseArgs} from 'node:util';
import {validateInputs} from './climate_export_identity.mjs';
const ROOT=path.resolve(import.meta.dirname,'..');
const {values:args}=parseArgs({options:{output:{type:'string'},raw:{type:'string'},'allow-download':{type:'boolean',default:false}}});
const OUT=args.output?path.resolve(args.output):path.join(ROOT,'output/basin-coverage/geoai-20261117/kazhydromet-climate');
const RAW=args.raw?path.resolve(args.raw):path.join(ROOT,'AI-For-Energy-parser/storage/evidence/kazhydromet_climate');
if(args.output&&(!args.raw||!args['allow-download']||OUT===path.join(ROOT,'output/basin-coverage/geoai-20261117/kazhydromet-climate')||RAW===path.join(ROOT,'AI-For-Energy-parser/storage/evidence/kazhydromet_climate')))throw new Error('New scope needs isolated output/raw and explicit download');
const SOURCE_URL='http://ecodata.kz:3838/dm_climat_ru/';
const plan=JSON.parse(await readFile(path.join(OUT,'station-request-plan.json'),'utf8'));
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
await mkdir(RAW,{recursive:true});
let receipts={downloads:[]};
try{receipts=JSON.parse(await readFile(path.join(OUT,'download-receipts.json'),'utf8'));}catch(e){if(e.code!=='ENOENT')throw e;}
const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
try{
 const page=await browser.newPage();
 await page.goto(SOURCE_URL,{waitUntil:'domcontentloaded',timeout:60000});
 await page.locator('a[data-value="vyborka"]').evaluate(e=>e.click());
 await page.waitForFunction(()=>document.querySelector('#stn_vb')?.selectize,{timeout:60000});
 await page.locator('#allreg_vb').click();
 await page.waitForFunction(()=>Object.keys(document.querySelector('#stn_vb').selectize.options).length>200);
 if(args.output)await writeFile(path.join(OUT,'current-official-station-options.json'),JSON.stringify(await page.evaluate(()=>document.querySelector('#stn_vb').selectize.options),null,2),{flag:'wx'}).catch(e=>{if(e.code!=='EEXIST')throw e;});
 await page.evaluate(()=>Shiny.setInputValue('vb_type','dd'));
 await page.waitForFunction(()=>Object.keys(document.querySelector('#vb_params').selectize.options).includes('snow_dd'));
 const parameters=await page.evaluate(()=>document.querySelector('#vb_params').selectize.options);
 await writeFile(path.join(OUT,'daily-parameter-controls.json'),JSON.stringify(parameters,null,2));
 for(const station of plan.stations){
  const filename=station.station_id+'-daily-all.xlsx';const target=path.join(RAW,filename);
  const cached=receipts.downloads.find(x=>x.station_id===station.station_id);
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
  let response;
  for(let attempt=0;attempt<2;attempt++){
   try{response=await page.request.get(new URL(state.href,SOURCE_URL).href,{timeout:300000,headers:{'Accept-Encoding':'identity'}});break;}
   catch{if(attempt===1)throw new Error('Bounded public station export failed: '+station.station_id);console.log(JSON.stringify({retry:station.station_id,attempt:attempt+1}));}
  }
  if(!response.ok())throw new Error('Source HTTP '+response.status());
  const bytes=await response.body();
  if(bytes.length<1000||bytes.length>200_000_000||bytes[0]!==80||bytes[1]!==75)throw new Error('Unexpected Excel payload');
  await writeFile(target,bytes,{flag:'wx'});
  receipts.downloads.push({station_id:station.station_id,station_name:station.archive_name,
      source_url:SOURCE_URL,export_handler:'dl_vb',retrieved_at:new Date().toISOString(),requested_inputs:state.inputs,
      sha256:sha(bytes),bytes:bytes.length,local_path:path.relative(ROOT,target).replaceAll('\\','/')});
  await writeFile(path.join(OUT,'download-receipts.json'),JSON.stringify(receipts,null,2));
  console.log(JSON.stringify({downloaded:station.station_id,bytes:bytes.length,count:receipts.downloads.length,total:plan.stations.length}));
 }
}finally{await browser.close();}
