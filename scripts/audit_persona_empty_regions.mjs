import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {writeFile} from 'node:fs/promises';
const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
const results=[];
try{
 const p=await browser.newPage();await p.goto('http://ecodata.kz:3838/app_persona/',{waitUntil:'domcontentloaded'});
 for(const table of ['ej_01','01']){
  await p.locator('a[data-value="tab_'+table+'"]').evaluate(e=>e.click());
  for(const region of ['KZ-ALM','KZ-ZHE','ALL']){
   await p.evaluate(({table,region})=>{for(const [k,v] of Object.entries({['region_'+table]:region,['syear_'+table]:'2024',...(table==='01'?{['smonth_'+table]:'6'}:{})})){document.getElementById(k).selectize.setValue(v);}},{table,region});
   await p.waitForTimeout(2500);await p.waitForFunction(()=>!document.documentElement.classList.contains('shiny-busy'),{timeout:60000});
   await p.waitForFunction(t=>document.querySelector('#table_'+t+' table'),table);
   await p.evaluate(t=>new Promise((resolve,reject)=>{const e=jQuery(document.querySelector('#table_'+t+' table'));const timer=setTimeout(()=>reject(Error('Draw timeout')),30000);e.one('draw.dt',()=>{clearTimeout(timer);resolve();});e.DataTable().page.len(-1).draw();}),table);
   results.push(await p.evaluate(({table,region})=>{const e=document.querySelector('#table_'+table+' table'),d=jQuery(e).DataTable();return{table,region,inputs:Shiny.shinyapp.$inputValues['region_'+table],year:Shiny.shinyapp.$inputValues['syear_'+table],info:d.page.info(),rows:d.data().toArray(),header:e.querySelector('thead').outerHTML};},{table,region}));
  }
 }
 await writeFile('output/ecodata-kazhydromet-closure-20261118/climate/persona-empty-region-audit.json',JSON.stringify(results,null,2),{flag:'wx'});
 console.log(JSON.stringify(results.map(x=>({table:x.table,region:x.region,rows:x.rows.length}))));
}finally{await browser.close();}
