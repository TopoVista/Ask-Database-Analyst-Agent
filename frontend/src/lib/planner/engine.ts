// Integer split-allowed order allocation, no network.
export type O={id:string,sku:string,qty:number,created:number,due:number,priority:number,penalty:number,lock:string,locked:number};
export type L={id:string,sku:string,warehouse:string,qty:number,day:number};
export type Lane={order:string,warehouse:string,transit:number,cost:number};
export type Input={orders:O[],stock:L[],lanes:Lane[],start:number};
export type Allocation={order:string,lot:string,qty:number,arrival:number,late:number,cost:number,locked:boolean};
export type Plan={rows:Allocation[],unfilled:{order:string,qty:number}[],total:number,fill:number,onTime:number,lateUnitDays:number,priorityScore:number,cost:number};
export const LIMIT={rows:200,lanes:1000,edges:5000,units:10000,bytes:256000,horizon:366};
export const HEAD={orders:"order_id,sku,quantity,order_date,due_date,priority,late_penalty_cents,locked_lot_id,locked_quantity",stock:"lot_id,sku,warehouse,quantity,available_date",lanes:"order_id,warehouse,transit_days,unit_cost_cents"};
export const SAMPLE={start:"2026-12-28",orders:HEAD.orders+"\nSO-101,VALVE,10,2026-12-26,2026-12-28,3,25,,0\nSO-102,VALVE,10,2026-12-27,2026-12-28,3,25,,0\nSO-103,PUMP,60,2026-12-26,2026-12-29,2,10,,0\nSO-104,PUMP,40,2026-12-27,2026-12-28,4,60,,0\nSO-105,SEAL,3,2026-12-27,2026-12-28,5,20,L-SEAL,2",stock:HEAD.stock+"\nL-V-EAST,VALVE,EAST,10,2026-12-28\nL-V-WEST,VALVE,WEST,10,2026-12-28\nL-P-TODAY,PUMP,EAST,60,2026-12-28\nL-P-TOMORROW,PUMP,EAST,40,2026-12-29\nL-SEAL,SEAL,EAST,2,2026-12-28",lanes:HEAD.lanes+"\nSO-101,EAST,0,0\nSO-101,WEST,0,0\nSO-102,EAST,0,0\nSO-103,EAST,0,0\nSO-104,EAST,0,0\nSO-105,EAST,0,0"};
const DAY=86400000, cmp=(a:string,b:string)=>a<b?-1:a>b?1:0;
const bad=(s:string):never=>{throw new Error(s)};
export function dateText(x:number){return new Date(x*DAY).toISOString().slice(0,10)}
function date(v:string){if(!/^\d{4}-\d{2}-\d{2}$/.test(v))bad("Date must be YYYY-MM-DD");const t=Date.parse(v+"T00:00:00Z")/DAY;if(!Number.isFinite(t)||dateText(t)!==v)bad("Invalid date "+v);return t}
function id(s:string){if(!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(s))bad("Invalid identifier: use letters, digits, underscore or hyphen");return s}
function num(s:string,a:number,b:number){if(!/^\d+$/.test(s)||!Number.isSafeInteger(+s)||+s<a||+s>b)bad("Expected integer "+a+"…"+b);return +s}
function csv(s:string,header:string,cap:number){
 if(s.length>LIMIT.bytes||new TextEncoder().encode(s).length>LIMIT.bytes)bad("CSV exceeds 256 KB");
 const rows:string[][]=[];let row:string[]=[],f="",q=false,closed=false;
 const cell=()=>{row.push(f.trim());f="";closed=false};const line=()=>{cell();if(row.some(Boolean))rows.push(row);row=[];if(rows.length>cap+1)bad("CSV has too many rows")};
 s=s.replace(/^\uFEFF/,"").replace(/\r\n/g,"\n");
 for(let i=0;i<s.length;i++){const c=s[i];if(q){if(c==='"'){if(s[i+1]==='"'){f+='"';i++}else{q=false;closed=true}}else f+=c;continue}
 if(c==='"'&&!f&&!closed){q=true;continue}if(c===","){cell();continue}if(c==="\n"){line();continue}if(c==='"'||closed||c==="\r")bad("Malformed CSV quoting");f+=c}
 if(q)bad("Unclosed CSV quote");if(f||row.length)line();
 if(rows.shift()?.join(",")!==header)bad("CSV header must match the template");
 const cols=header.split(",").length;return rows.map((r,i)=>{if(r.length!==cols)bad("Wrong number of columns at row "+(i+2));return r});
}
export function parse(x:{orders:string,stock:string,lanes:string,start:string}):Input{
 const start=date(x.start);
 const orders=csv(x.orders,HEAD.orders,LIMIT.rows).map((r):O=>{const o={id:id(r[0]),sku:id(r[1]),qty:num(r[2],1,LIMIT.units),created:date(r[3]),due:date(r[4]),priority:num(r[5],1,5),penalty:num(r[6],0,100),lock:r[7]?id(r[7]):"",locked:num(r[8]||"0",0,LIMIT.units)};if(o.created>start||o.created>o.due||Math.abs(o.created-start)>LIMIT.horizon||Math.abs(o.due-start)>LIMIT.horizon)bad("Order dates outside planning window");if(Boolean(o.lock)!==Boolean(o.locked)||o.locked>o.qty)bad("Invalid locked commitment");return o});
 const stock=csv(x.stock,HEAD.stock,LIMIT.rows).map((r):L=>{const l={id:id(r[0]),sku:id(r[1]),warehouse:id(r[2]),qty:num(r[3],0,LIMIT.units),day:date(r[4])};if(Math.abs(l.day-start)>LIMIT.horizon)bad("Supply date outside planning window");return l});
 const lanes=csv(x.lanes,HEAD.lanes,LIMIT.lanes).map((r):Lane=>({order:id(r[0]),warehouse:id(r[1]),transit:num(r[2],0,30),cost:num(r[3],0,1000)}));
 if(!orders.length)bad("At least one order required");
 for(const keys of [orders.map(o=>o.id),stock.map(l=>l.id),lanes.map(l=>l.order+"|"+l.warehouse)])if(new Set(keys).size!==keys.length)bad("Duplicate identity");
 if(lanes.some(l=>!orders.some(o=>o.id===l.order)))bad("Lane references unknown order");
 if(orders.reduce((s,o)=>s+o.qty,0)>LIMIT.units||stock.reduce((s,o)=>s+o.qty,0)>LIMIT.units)bad("Demand and stock each limited to 10,000 units");
 orders.sort((a,b)=>cmp(a.id,b.id));stock.sort((a,b)=>cmp(a.id,b.id));lanes.sort((a,b)=>cmp(a.order,b.order)||cmp(a.warehouse,b.warehouse));const i={start,orders,stock,lanes};prepare(i);return i
}
function alloc(i:Input,l:L,o:O,a:Lane,q:number,locked:boolean):Allocation{const arrival=Math.max(i.start,l.day,o.created)+a.transit,late=Math.max(0,arrival-o.due);return{order:o.id,lot:l.id,qty:q,arrival,late,cost:q*(a.cost+late*o.penalty),locked}}
function prepare(i:Input){
 const stock=new Map(i.stock.map(l=>[l.id,l.qty])),demand=new Map(i.orders.map(o=>[o.id,o.qty])),lanes=new Map(i.lanes.map(l=>[l.order+"|"+l.warehouse,l])),locked:Allocation[]=[];
 for(const o of i.orders){if(!o.locked)continue;const l=i.stock.find(l=>l.id===o.lock),a=l&&lanes.get(o.id+"|"+l.warehouse);if(!l||!a||l.sku!==o.sku||stock.get(l.id)!<o.locked)bad("Cannot honor locked commitment "+o.id);
 stock.set(l!.id,stock.get(l!.id)!-o.locked);demand.set(o.id,o.qty-o.locked);locked.push(alloc(i,l!,o,a!,o.locked,true))}
 const pairs:{l:L,o:O,a:Lane,cost:number}[]=[];
 for(const l of i.stock)for(const o of i.orders){const a=lanes.get(o.id+"|"+l.warehouse);if(a&&l.sku===o.sku&&stock.get(l.id)&&demand.get(o.id)){pairs.push({l,o,a,cost:alloc(i,l,o,a,1,false).cost});if(pairs.length>LIMIT.edges)bad("Too many eligible pairs; limit 5,000")}}
 return{stock,demand,locked,pairs}
}
function summarize(i:Input,rows:Allocation[]):Plan{const cnt=new Map<string,number>();for(const a of rows)cnt.set(a.order,(cnt.get(a.order)||0)+a.qty);const total=i.orders.reduce((s,o)=>s+o.qty,0),fill=rows.reduce((s,a)=>s+a.qty,0);return{rows:rows.sort((a,b)=>cmp(a.order,b.order)||cmp(a.lot,b.lot)||Number(b.locked)-Number(a.locked)),unfilled:i.orders.map(o=>({order:o.id,qty:o.qty-(cnt.get(o.id)||0)})).filter(o=>o.qty>0),total,fill,onTime:rows.reduce((s,a)=>s+(a.late?0:a.qty),0),lateUnitDays:rows.reduce((s,a)=>s+a.qty*a.late,0),priorityScore:rows.reduce((s,a)=>s+a.qty*i.orders.find(o=>o.id===a.order)!.priority,0),cost:rows.reduce((s,a)=>s+a.cost,0)}}
type Edge={to:number,rev:number,cap:number,cost:number};
export function optimize(i:Input,budget=3000):Plan{
 const {stock,demand,locked,pairs}=prepare(i),n=2+i.stock.length+i.orders.length,t=n-1,g:Edge[][]=Array.from({length:n},()=>[]);
 const add=(u:number,v:number,cap:number,cost:number)=>{const e={to:v,rev:g[v].length,cap,cost};g[u].push(e);g[v].push({to:u,rev:g[u].length-1,cap:0,cost:-cost});return e};
 const ln=new Map(i.stock.map((l,k)=>[l.id,k+1])),on=new Map(i.orders.map((o,k)=>[o.id,i.stock.length+k+1]));
 for(const l of i.stock)add(0,ln.get(l.id)!,stock.get(l.id)!,0);
 // Max fill, then maximize weighted priority, then minimize explicit cents. Integer M > total possible cost.
 const M=LIMIT.units*pairs.reduce((s,p)=>Math.max(s,p.cost),0)+1;
 for(const o of i.orders)add(on.get(o.id)!,t,demand.get(o.id)!,(5-o.priority)*M);
 const arcs=pairs.map(p=>{const cap=Math.min(stock.get(p.l.id)!,demand.get(p.o.id)!);return{p,cap,e:add(ln.get(p.l.id)!,on.get(p.o.id)!,cap,p.cost)}});
 const pot=Array(n).fill(0) as number[],begin=Date.now();
 while(true){
 if(Date.now()-begin>budget)bad("Solver time budget exceeded. Reduce scope; no partial plan.");
 const d=Array(n).fill(Infinity) as number[],used=Array(n).fill(false) as boolean[],prev=Array(n).fill(-1) as number[],ix=Array(n).fill(-1) as number[];d[0]=0;
 for(let j=0;j<n;j++){let u=-1;for(let k=0;k<n;k++)if(!used[k]&&(u<0||d[k]<d[u]))u=k;if(u<0||!Number.isFinite(d[u]))break;used[u]=true;
 for(let k=0;k<g[u].length;k++){const e=g[u][k];if(!e.cap||used[e.to])continue;const nd=d[u]+e.cost+pot[u]-pot[e.to];if(nd<d[e.to]){d[e.to]=nd;prev[e.to]=u;ix[e.to]=k}}}
 if(prev[t]<0)break;for(let k=0;k<n;k++)if(Number.isFinite(d[k]))pot[k]+=d[k];
 let q=Infinity;for(let v=t;v;v=prev[v])q=Math.min(q,g[prev[v]][ix[v]].cap);
 for(let v=t;v;v=prev[v]){const e=g[prev[v]][ix[v]];e.cap-=q;g[v][e.rev].cap+=q}
 }
 const p=summarize(i,[...locked,...arcs.filter(a=>a.cap>a.e.cap).map(a=>alloc(i,a.p.l,a.p.o,a.p.a,a.cap-a.e.cap,false))]);verify(i,p);return p
}
export function baseline(i:Input):Plan{
 const{stock,demand,locked,pairs}=prepare(i),rows=[...locked];
 for(const o of [...i.orders].sort((a,b)=>a.created-b.created||cmp(a.id,b.id)))for(const p of pairs.filter(p=>p.o.id===o.id).sort((a,b)=>Math.max(i.start,a.l.day,o.created)+a.a.transit-Math.max(i.start,b.l.day,o.created)-b.a.transit||cmp(a.l.id,b.l.id))){const q=Math.min(stock.get(p.l.id)!,demand.get(o.id)!);if(q){rows.push(alloc(i,p.l,o,p.a,q,false));stock.set(p.l.id,stock.get(p.l.id)!-q);demand.set(o.id,demand.get(o.id)!-q)}}
 const p=summarize(i,rows);verify(i,p);return p
}
export function verify(i:Input,p:Plan){
 const used=new Map<string,number>(),filled=new Map<string,number>(),locks=new Map<string,number>();let cost=0,priority=0,late=0,on=0,totalFill=0;
 for(const r of p.rows){const o=i.orders.find(o=>o.id===r.order),l=i.stock.find(l=>l.id===r.lot),a=l&&i.lanes.find(a=>a.order===r.order&&a.warehouse===l.warehouse);if(!o||!l||!a||o.sku!==l.sku||!Number.isSafeInteger(r.qty)||r.qty<1)bad("Invalid allocation");const dd=Math.max(i.start,l!.day,o!.created)+a!.transit,del=Math.max(0,dd-o!.due);
 if(r.arrival!==dd||r.late!==del||r.cost!==r.qty*(a!.cost+del*o!.penalty))bad("Date/cost mismatch");
 used.set(l!.id,(used.get(l!.id)||0)+r.qty);filled.set(o!.id,(filled.get(o!.id)||0)+r.qty);if(r.locked){if(l!.id!==o!.lock)bad("Lock lot mismatch");locks.set(o!.id,(locks.get(o!.id)||0)+r.qty)}
 cost+=r.cost;priority+=r.qty*o!.priority;late+=r.qty*del;on+=del?0:r.qty;totalFill+=r.qty}
 if(i.stock.some(l=>(used.get(l.id)||0)>l.qty))bad("Supply exceeded");
 const shortages=new Map(p.unfilled.map(s=>[s.order,s.qty]));if(shortages.size!==p.unfilled.length||p.unfilled.some(s=>!i.orders.some(o=>o.id===s.order)||!Number.isSafeInteger(s.qty)||s.qty<1))bad("Invalid shortage");
 let total=0;for(const o of i.orders){total+=o.qty;if((filled.get(o.id)||0)+(shortages.get(o.id)||0)!==o.qty||(locks.get(o.id)||0)!==o.locked)bad("Demand or lock mismatch")}
 if(p.total!==total||p.fill!==totalFill||p.onTime!==on||p.cost!==cost||p.priorityScore!==priority||p.lateUnitDays!==late)bad("Summary mismatch");
}
export function exportPlan(i:Input,p:Plan){verify(i,p);const rows=["order_id,sku,lot_id,warehouse,allocated_qty,unfilled_qty,arrival_date,due_date,late_unit_days,modeled_cost_cents,locked,status"];
 for(const r of p.rows){const o=i.orders.find(o=>o.id===r.order)!,l=i.stock.find(l=>l.id===r.lot)!;rows.push([r.order,o.sku,r.lot,l.warehouse,r.qty,0,dateText(r.arrival),dateText(o.due),r.qty*r.late,r.cost,r.locked?"yes":"no",r.late?"PROPOSED_LATE":"PROPOSED_ON_TIME"].join(","))}
 for(const r of p.unfilled){const o=i.orders.find(o=>o.id===r.order)!;rows.push([r.order,o.sku,"","",0,r.qty,"",dateText(o.due),0,0,"no","UNFILLED"].join(","))}
 return rows.join("\r\n")+"\r\n"
}
