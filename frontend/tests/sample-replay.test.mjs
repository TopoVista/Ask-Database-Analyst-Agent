import test from 'node:test';
import assert from 'node:assert/strict';
import {computeSample,formatRupees} from '../public/sample/replay.mjs';

test('independent synthetic fixture reconstructs four cells and allocations exactly',()=>{
 const r=computeSample();
 assert.deepEqual(r.metric.counterfactualCells,["old_data_new_definition","new_data_old_definition"]);
 assert.equal(r.fixture.old[0].amount_inr,"2100000");
 assert.deepEqual(Object.values(r.cells),["2400000","2100000","2220000","1800000"]);
 assert.deepEqual(Object.values(r.attribution),["-180000","-300000","-120000","-600000","-240000","-360000",true]);
 assert.equal(formatRupees("10000000000000000.02"),"₹10,00,00,00,00,00,00,000.02");
 assert.equal(formatRupees("-600000"),"−₹6,00,000");
 assert.equal(formatRupees("2.005"),"₹2.005");
});

test('button wiring reveals exact results and enables sample-only download',async()=>{
 const nodes=new Map(),listeners=new Map();
 globalThis.document={getElementById(id){if(!nodes.has(id))nodes.set(id,{id,hidden:true,disabled:true,textContent:'',addEventListener(event,cb){listeners.set(id+':'+event,cb)}});return nodes.get(id)}};
 try{
  await import('../public/sample/replay.mjs?dom-test');
  listeners.get('run:click')();
  assert.equal(nodes.get('results').hidden,false);
  assert.equal(nodes.get('total_change').textContent,'−₹6,00,000');
  assert.equal(nodes.get('reconciles').textContent,'Reconciles exactly');
  assert.equal(nodes.get('download').disabled,false);
  assert.match(nodes.get('status').textContent,/locally/);
  listeners.get('missing:click')();
  assert.equal(nodes.get('results').hidden,true);
  assert.equal(nodes.get('download').disabled,true);
  assert.match(nodes.get('status').textContent,/Blocked.*snapshot.*missing/);
  listeners.get('run:click')();
  assert.equal(nodes.get('results').hidden,false);
  assert.equal(nodes.get('download').disabled,false);
 }finally{delete globalThis.document}
});
