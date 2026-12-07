import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import path from 'node:path';
const ROOT=path.resolve(import.meta.dirname,'..'),BASE=path.join(ROOT,'output/ecodata-kazhydromet-closure-20261118/climate');
const OUT=path.join(BASE,'persona-station-controls-v2');await mkdir(OUT,{recursive:true});
const invBytes=await readFile(path.join(BASE,'inventory/app_persona.json')),inventory=JSON.parse(invBytes);
const sha=x=>createHash('sha256').update(x).digest('hex');
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
try{
 const page=await browser.newPage();page.setDefaultTimeout(45000);await page.goto('http://ecodata.kz:3838/app_persona/');await page.waitForFunction(()=>window.Shiny?.shinyapp?.$socket?.readyState===1);
 for(const tab of inventory.tabs.filter(x=>x.id.startsWith('tab_'))){
  const target=path.join(OUT,tab.id+'.json');try{await readFile(target);console.log('cached '+tab.id);continue}catch(e){if(e.code!=='ENOENT')throw e}
  await page.locator('a[data-value="'+tab.id+'"]').evaluate(e=>e.click());await page.waitForTimeout(1500);await page.waitForFunction(()=>!document.documentElement.classList.contains('shiny-busy'));
  const snapshot=()=>page.evaluate(tab=>{const pane=document.getElementById('shiny-tab-'+tab);return{tab,pane_present:!!pane,source_link_html:document.querySelector('a[data-value="'+tab+'"]')?.outerHTML,controls:[...(pane?.querySelectorAll('select')||[])].map(e=>({id:e.id,value:e.value,source_value:Shiny.shinyapp.$inputValues[e.id],options:e.selectize?.options||[...e.options].map(o=>({value:o.value,label:o.textContent}))})),output_ids:[...(pane?.querySelectorAll('.shiny-bound-output')||[])].map(e=>e.id)}} ,tab.id);
  const initial=await snapshot(),station=initial.controls.find(c=>/station|stn_/i.test(c.id));const variants=[{requested_region:null,...initial}];
  const region=initial.controls.find(c=>c.id.startsWith('region_'));
  if(station&&region){
   for(const code of ['KZ-ABA','KZ-ALM','KZ-KAR','KZ-ZHA','KZ-ZHE']){
    if(!Object.hasOwn(region.options,code))continue;
    await page.evaluate(({id,code})=>document.getElementById(id).selectize.setValue(code),{id:region.id,code});
    await page.waitForTimeout(1800);await page.waitForFunction(()=>!document.documentElement.classList.contains('shiny-busy'));
    const first=await snapshot();await page.waitForTimeout(800);const second=await snapshot();
    if(JSON.stringify(first.controls)!==JSON.stringify(second.controls))throw Error('Station options did not settle: '+tab.id+' '+code);
    if(second.controls.find(c=>c.id===region.id).source_value!==code)throw Error('Region input mismatch');
    variants.push({requested_region:code,...second});
   }
  }
  const result={source_url:'http://ecodata.kz:3838/app_persona/',retrieved_at:new Date().toISOString(),inventory_sha256:sha(invBytes),has_station_selector:!!station,variants};
  await writeFile(target,JSON.stringify(result,null,2),{flag:'wx'});console.log(JSON.stringify({tab:tab.id,station:station?.id,variants:variants.length}));
 }
}finally{await browser.close()}
