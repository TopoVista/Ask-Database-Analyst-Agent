import test from "node:test";
import assert from "node:assert/strict";
import {parseMonthlyForecastRows} from "../src/lib/monthlyForecastCsv.mjs";
const header="month,actual,metric,unit,scope,evidence_id,kind,closed,calendar";
const body=Array.from({length:6},(_,i)=>`2025-0${i+1},${i===0?"0001.000001":i+1},Revenue,USD,"All orders, confirmed",000${i+1},actual,true,UTC`).join("\n");
const valid=header+"\n"+body;
test("forecast CSV preserves evidence IDs and exact decimal strings with strict boolean",()=>{
 const rows=parseMonthlyForecastRows("\uFEFF"+valid.replaceAll("\n","\r\n")+"\r\n");
 assert.equal(rows[0].evidence_id,"0001");assert.equal(rows[0].actual,"0001.000001");
 assert.equal(rows[0].scope,"All orders, confirmed");assert.equal(rows[0].closed,true);assert.equal(rows[0].month,"2025-01");
});
test("malformed closure, header, field count and quotes are rejected",()=>{
 for(const value of [valid.replace(",true,UTC",",1,UTC"),valid.replace(",true,UTC",",false,UTC"),
   valid.replace("evidence_id","metric"),valid.replace("calendar","calendar,extra"),
   valid.replace(",actual,true,UTC",",actual,true"),valid.replace('"All orders, confirmed"','"All orders, confirmed'),
   valid.replace("0001.000001",""),header+"\n"+body.split("\n").slice(0,5).join("\n")])assert.throws(()=>parseMonthlyForecastRows(value));
});
