export function assertInputs(expected,actual){
 for(const [key,value] of Object.entries(expected))if(String(actual[key])!==String(value))throw Error('Source input identity mismatch: '+key);
}
export function personaRequests(inventory,today,allAnnualRegions=false){
 const controls=Object.fromEntries(inventory.controls.map(x=>[x.id,x]));const out=[];
 for(const tab of inventory.tabs){
  if(!tab.id.startsWith('tab_'))continue;
  const table=tab.id.slice(4),region=controls['region_'+table];
  if(!region)continue;
  const regions=allAnnualRegions&&table.startsWith('ej_')?Object.keys(region.options).filter(x=>x!=='ALL'):Object.hasOwn(region.options,'ALL')&&!table.startsWith('ej_')?['ALL']:['KZ-ABA','KZ-ALM','KZ-KAR','KZ-ZHA','KZ-ZHE'].filter(x=>Object.hasOwn(region.options,x));
  const years=Object.keys(controls['syear_'+table]?.options||{}),months=Object.keys(controls['smonth_'+table]?.options||{});
  for(const year of years.length?years:[null])for(const month of months.length?months:[null])for(const reg of regions){
   if(year&&(Number(year)>Number(today.slice(0,4))||(month&&`${year}-${month.padStart(2,'0')}`>today.slice(0,7))))continue;
   const inputs={['region_'+table]:reg};if(year)inputs['syear_'+table]=year;if(month)inputs['smonth_'+table]=month;
   out.push({id:[table,year,month,reg].filter(Boolean).join('-'),table,tab:tab.id,inputs,current_partial_period:year===today.slice(0,4)&&(month?Number(month)===Number(today.slice(5,7)):true)});
  }
 }
 return out;
}
