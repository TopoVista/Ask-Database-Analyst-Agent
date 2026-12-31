import test from "node:test";
import assert from "node:assert/strict";
import {matchTask,knownTask,replayReady} from "../src/lib/askIntent.mjs";
test("bounded local intent matching",()=>{
 assert.deepEqual(matchTask("Why did revenue change compared to last week?"),["replay"]);
 assert.deepEqual(matchTask("Why did revenue drop?"),["replay"]);
 assert.deepEqual(matchTask("Investigate the latest alert"),["watch"]);
 assert.deepEqual(matchTask("Compare two dataset snapshots"),["diff"]);
 assert.deepEqual(matchTask("Show sales by city in the database"),["analysis"]);
 assert.deepEqual(matchTask("Check the data contract"),["contract"]);
 assert.deepEqual(matchTask("Why did revenue change after the alert?"),["watch","replay"]);
 assert.deepEqual(matchTask("What should I do?"),[]);
 assert.deepEqual(matchTask("Delete the dataset"),[]);
 assert.deepEqual(matchTask("DROP TABLE orders"),[]);
 assert.equal(knownTask("/external"),false);
});
test("exact compatible source+metric selections required",()=>{
 const options={dataset_versions:[{id:"a",source_id:"x"},{id:"b",source_id:"x"},{id:"z",source_id:"z"}],metric_definitions:[{id:"c",metric_id:"m",unit:"INR",currency:"INR"},{id:"d",metric_id:"m",unit:"INR",currency:"INR"},{id:"e",metric_id:"m",unit:"USD",currency:"USD"}]};
 const choice={source:"x",oldVersion:"a",newVersion:"b",metric:"m",oldDefinition:"c",newDefinition:"d"};
 assert.equal(replayReady(options,choice),true);
 for (const override of [{newVersion:"z"},{newVersion:"a"},{newDefinition:"c"},{newDefinition:"e"},{metric:"wrong"}])assert.equal(replayReady(options,{...choice,...override}),false);
 assert.equal(replayReady(undefined,choice),false);
});