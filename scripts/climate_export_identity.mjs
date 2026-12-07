export function validateInputs(inputs,station,dates,parameters){
 const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 if(inputs.type!=='dd'||!same(inputs.station,[station])||!same(inputs.dates,dates)||!same([...inputs.parameters].sort(),[...parameters].sort()))throw new Error('Export request identity differs');
}
