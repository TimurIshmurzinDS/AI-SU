import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {writeFile} from 'node:fs/promises';
const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
const results=[];
try{
 const p=await browser.newPage();await p.goto('http://ecodata.kz:3838/app_persona/',{waitUntil:'domcontentloaded'});
 for(const [tab,table,regionId] of [['spisok','spisok',null],['spisok_temp','table_spr_temp_spisok','region_spr_temp_spisok'],['spisok_temp_02','table_spr_temp_spisok_02','region_spr_temp_spisok_02']]){
  await p.locator('a[data-value="'+tab+'"]').evaluate(e=>e.click());
  if(regionId)await p.evaluate(k=>document.getElementById(k).selectize.setValue('ALL'),regionId);
  await p.waitForTimeout(2000);await p.waitForFunction(()=>!document.documentElement.classList.contains('shiny-busy'),{timeout:60000});
  await p.waitForFunction(t=>document.querySelector('#'+t+' table'),table);
  await p.evaluate(t=>new Promise((resolve,reject)=>{const e=jQuery(document.querySelector('#'+t+' table'));const timer=setTimeout(()=>reject(Error('Draw timeout')),30000);e.one('draw.dt',()=>{clearTimeout(timer);resolve();});e.DataTable().page.len(-1).draw();}),table);
  results.push(await p.evaluate(({table,tab,regionId})=>{const e=document.querySelector('#'+table+' table'),d=jQuery(e).DataTable();return{table,tab,region:regionId?Shiny.shinyapp.$inputValues[regionId]:null,info:d.page.info(),rows:d.data().toArray(),header_html:e.querySelector('thead').outerHTML};},{table,tab,regionId}));
 }
 await writeFile('output/ecodata-kazhydromet-closure-20261118/climate/persona-station-lists.json',JSON.stringify({source_url:'http://ecodata.kz:3838/app_persona/',retrieved_at:new Date().toISOString(),results},null,2),{flag:'wx'});
 console.log(JSON.stringify(results.map(x=>({table:x.table,rows:x.rows.length}))));
}finally{await browser.close();}
