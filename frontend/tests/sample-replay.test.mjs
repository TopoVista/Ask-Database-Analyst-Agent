import test from 'node:test';
import assert from 'node:assert/strict';
import {computeSample,formatRupees,shareOfDecline,makeSampleController} from '../public/sample/replay.mjs';
test('independent synthetic fixture reconstructs four cells and allocations exactly',()=>{
 const r=computeSample();
 assert.deepEqual(r.metric.counterfactualCells,["old_data_new_definition","new_data_old_definition"]);
 assert.equal(r.fixture.old[0].amount_inr,"2100000");
 assert.deepEqual(Object.values(r.cells),["2400000","2100000","2220000","1800000"]);
 assert.deepEqual(Object.values(r.attribution),["-180000","-300000","-120000","-600000","-240000","-360000",true]);
 assert.equal(formatRupees("10000000000000000.02"),"₹10,00,00,00,00,00,00,000.02");
 assert.equal(formatRupees("-600000"),"−₹6,00,000");
 assert.equal(formatRupees("2.005"),"₹2.005");
 assert.equal(shareOfDecline("-240000","-600000"),"40% of decline");
 assert.equal(shareOfDecline("-360000","-600000"),"60% of decline");
 assert.equal(shareOfDecline("1","0"),"Share not shown");
});
test('four evidence traces bind source references, SQL and exact included rows',()=>{
 const p=computeSample(),traces=Object.values(p.evidence);
 assert.deepEqual(traces.map(c=>c.letter),["A","B","C","D"]);
 assert.deepEqual(traces.map(c=>c.rows.map(row=>row.included)),[[true,true],[true,false],[true,true],[true,false]]);
 for(const trace of traces){
  const independent=trace.rows.reduce((sum,row)=>sum+(row.included?BigInt(row.amount_inr):0n),0n);
  assert.equal(String(independent),p.cells[trace.key]);
  assert.equal(trace.sqlEquivalent,p.definitions[trace.definition]);
  assert.equal(trace.snapshotRef,p.metric.snapshotRefs[trace.snapshot]);
  assert.equal(trace.definitionRef,p.metric.definitionRefs[trace.definition]);
 }
 assert.equal(traces[1].rows[1].reason,"Excluded: marketplace");
});
function dom(){
 const nodes=new Map(),listeners=new Map(),focus=[];
 const doc={getElementById(id){
  if(!nodes.has(id))nodes.set(id,{id,hidden:true,disabled:true,textContent:'',attributes:{},addEventListener(event,cb){listeners.set(id+':'+event,cb);},setAttribute(k,v){this.attributes[k]=v;},focus(){focus.push(id);}});
  return nodes.get(id);
 }};
 return {doc,nodes,listeners,focus};
}
test('replay, cell selection, missing evidence, restore and active-result export',()=>{
 const {doc,nodes,listeners,focus}=dom(),exported=[];
 const controller=makeSampleController(doc,r=>exported.push(JSON.parse(JSON.stringify(r))));
 assert.equal(controller.exportActive(),false);
 listeners.get('run:click')();
 assert.equal(nodes.get('results').hidden,false);
 assert.equal(nodes.get('total_change').textContent,'−₹6,00,000');
 assert.equal(nodes.get('reconciles').textContent,'Reconciles exactly');
 assert.equal(nodes.get('download').disabled,false);
 assert.match(nodes.get('status').textContent,/locally/);
 assert.equal(focus.at(-1),'results-title');
 listeners.get('pick_b:click')();
 assert.equal(nodes.get('pick_a').attributes['aria-pressed'],'false');
 assert.equal(nodes.get('pick_b').attributes['aria-pressed'],'true');
 assert.equal(nodes.get('cell_kind').textContent,'Counterfactual');
 assert.equal(nodes.get('row1_rule').textContent,'Excluded: marketplace');
 assert.equal(nodes.get('cell_equation').textContent,'₹21,00,000 = ₹21,00,000');
 listeners.get('download:click')();
 assert.equal(exported.length,1);
 assert.equal(exported[0].evidence.old_data_new_definition.total,"2100000");
 listeners.get('missing:click')();
 assert.equal(nodes.get('results').hidden,true);
 assert.equal(nodes.get('blocked').hidden,false);
 assert.equal(nodes.get('download').disabled,true);
 assert.equal(nodes.get('original_direct').textContent,'Unavailable');
 assert.equal(nodes.get('original_marketplace').textContent,'Unavailable');
 assert.equal(focus.at(-1),'blocked-title');
 assert.match(nodes.get('status').textContent,/Blocked.*snapshot.*missing/);
 assert.equal(controller.select('old_data_new_definition'),null);
 assert.equal(controller.exportActive(),false);
 assert.equal(exported.length,1);
 listeners.get('restore:click')();
 assert.equal(nodes.get('results').hidden,false);
 assert.equal(nodes.get('blocked').hidden,true);
 assert.equal(nodes.get('download').disabled,false);
 assert.equal(nodes.get('original_direct').textContent,'₹21,00,000');
 assert.equal(nodes.get('original_marketplace').textContent,'₹3,00,000');
 assert.equal(controller.getState().selected,'old_data_old_definition');
});

import { readFileSync } from 'node:fs';
import {buildWorksheet,reconcileFixture,REVIEW_ITEMS,installReview} from '../public/sample/review.mjs';
test('review worksheet uses exact R2 active sample, stable keys and independent export gate',()=>{
 const p=computeSample();
 assert.equal(p.schema,'metrictrace-synthetic-browser-sample/2');
 const diff=reconcileFixture(p.fixture.old,p.fixture.corrected);
 assert.deepEqual(diff.records.map(x=>[x.channel,x.change]),[['direct','-300000'],['marketplace','120000']]);
 assert.equal(diff.net_change,p.attribution.data_effect);
 const mk=(channel,amount_inr,status='paid')=>({channel,amount_inr,status});
 assert.throws(()=>reconcileFixture([mk('a','1'),mk('a','2')],[mk('a','1')]));
 assert.throws(()=>reconcileFixture([],[mk('a','1')]));
 assert.throws(()=>reconcileFixture([mk('a','1.5')],[mk('a','1')]));
 const exact=reconcileFixture([mk('a','9007199254740993'),mk('b','10')],[mk('a','9007199254740994'),mk('c','-1')]);
 assert.equal(exact.net_change,'-10'); assert.equal(exact.records[1].after,null);assert.equal(exact.records[2].before,null);
 for(let mask=0;mask<8;mask++)for(const action of ['', 'both','data','definition','__proto__','toString']){
  const checks=REVIEW_ITEMS.filter((_,i)=>mask&(1<<i)).map(x=>x[0]);
  const w=buildWorksheet(p,checks,action);
  assert.equal(w.status,mask===7&&['both','data','definition'].includes(action)?'reviewer_marked_complete':'review_incomplete');
  assert.equal(w.comparison,p); assert.match(w.scope,/self-attestations/);assert.match(w.guidance.mode,/no skill runtime/);
 }
});
test('actual controllers together prevent stale exports and reset review on missing or replay',()=>{
 const html=readFileSync(new URL('../public/sample/index.html',import.meta.url),'utf8');
 const ids=[...html.matchAll(/ id="([^"]+)"/g)].map(m=>m[1]);assert.equal(new Set(ids).size,ids.length);
 const makeNode=(id)=>({id,hidden:true,disabled:true,textContent:'',open:false,children:[],attributes:{},listeners:{},value:'',setAttribute(k,v){this.attributes[k]=v;},addEventListener(k,v){this.listeners[k]=v;},append(child){this.children.push(child);},replaceChildren(){this.children=[];},focus(){focus=id;}});
 let focus='';const nodes=Object.fromEntries(ids.map(id=>[id,makeNode(id)]));let marks=[];
 nodes['review-form'].querySelectorAll=()=>marks.map(value=>({value}));
 nodes['review-form'].reset=()=>{marks=[];nodes['review-next'].value='';};
 const doc={getElementById(id){assert.ok(Object.hasOwn(nodes,id),'Unknown actual HTML ID: '+id);return nodes[id];},createElement:makeNode};
 const downloaded=[],worksheets=[];
 const review=installReview(doc,{formatRupees,downloadWorksheet:value=>worksheets.push(value)});
 const controller=makeSampleController(doc,value=>downloaded.push(value),review);
 const click=id=>nodes[id].listeners.click();const change=()=>nodes['review-form'].listeners.change();const submit=()=>nodes['review-form'].listeners.submit({preventDefault(){}});
 submit();assert.equal(worksheets.length,0);click('run');assert.equal(focus,'results-title');assert.equal(nodes['review-workflow'].hidden,false);assert.equal(nodes['review-workflow'].open,false);assert.equal(nodes['review-download'].disabled,true);
 assert.equal(nodes['review-diff-body'].children.length,2);assert.match(nodes['review-diff-summary'].textContent,/−₹1,80,000/);
 click('pick_d');assert.equal(nodes.cell_title.textContent,'Cell D evidence');click('download');assert.equal(downloaded.length,1);
 nodes['review-next'].value='both';marks=['scope','counterfactuals'];change();submit();assert.equal(worksheets.length,0);
 marks.push('arithmetic');change();assert.equal(nodes['review-download'].disabled,false);submit();assert.equal(worksheets.length,1);assert.equal(worksheets[0].comparison,downloaded[0]);assert.equal(worksheets[0].comparison.evidence.new_data_new_definition.total,'1800000');
 nodes['review-workflow'].open=true;click('missing');assert.equal(focus,'blocked-title');assert.equal(nodes['review-workflow'].hidden,true);assert.equal(nodes['review-workflow'].open,false);assert.equal(nodes['review-download'].disabled,true);assert.equal(nodes.download.disabled,true);assert.deepEqual(marks,[]);assert.equal(nodes['review-next'].value,'');assert.equal(nodes['review-diff-body'].children.length,0);
 submit();click('download');assert.equal(worksheets.length,1);assert.equal(downloaded.length,1);
 click('restore');assert.equal(focus,'results-title');assert.equal(controller.getState().selected,'old_data_old_definition');assert.equal(nodes.download.disabled,false);assert.equal(nodes['review-download'].disabled,true);assert.deepEqual(marks,[]);
 marks=REVIEW_ITEMS.map(x=>x[0]);nodes['review-next'].value='definition';change();submit();assert.equal(worksheets.length,2);click('run');assert.equal(nodes['review-download'].disabled,true);assert.deepEqual(marks,[]);submit();assert.equal(worksheets.length,2);
});
