// Derived indicators for the synthetic executive example. Unknown inputs and
// zero denominators are unavailable, not zero. Ratios use integer cents / basis
// points and preserve multiple adjustment requests for the same deliverable.
const nonnegative=(v:number|null|undefined):v is number=>typeof v==="number"&&Number.isSafeInteger(v)&&v>=0;
export function perDelivery(cost:number|null|undefined,deliveries:number|null|undefined):number|null{
 if(!nonnegative(cost)||!nonnegative(deliveries)||deliveries===0)return null;
 return Math.round(cost/deliveries);
}
export function requestsPer100(requests:number|null|undefined,deliveries:number|null|undefined):number|null{
 if(!nonnegative(requests)||!nonnegative(deliveries)||deliveries===0)return null;
 const value=Math.round(requests/deliveries*10000);
 return Number.isSafeInteger(value)?value:null;
}
