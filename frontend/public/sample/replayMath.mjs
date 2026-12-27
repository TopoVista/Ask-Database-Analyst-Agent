// Shared exact arithmetic for both the fixed sample and editable local review.
// Inputs are integer amounts in the caller's chosen unit. Symmetric allocation
// may contain half of that unit, so no floating point arithmetic is used.
export function decompose(a,b,c,d) {
 const data=c-a, definition=b-a, interaction=d-c-b+a, total=d-a;
 const dataTwice=data+d-b, definitionTwice=definition+d-c;
 const half=n=>n%2n===0n?String(n/2n):((n<0n?"-":"")+String((n<0n?-n:n)/2n)+".5");
 return {data_effect:String(data),definition_effect:String(definition),interaction_effect:String(interaction),
  total_change:String(total),data_contribution:half(dataTwice),definition_contribution:half(definitionTwice),
  reconciles:data+definition+interaction===total&&dataTwice+definitionTwice===2n*total};
}
