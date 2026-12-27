import test from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
import {readFileSync} from "node:fs";
const js=ts.transpileModule(readFileSync(new URL("../src/lib/monthlyReview.ts",import.meta.url),"utf8"),{compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2020}}).outputText;
const {normalizePublicTable,uniquePublicTableKeys,isMonthlyReviewResponse}=await import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));

test("only unambiguous public identifiers can be sent",()=>{
 assert.equal(normalizePublicTable("orders"),"orders");
 assert.equal(normalizePublicTable("public.orders"),"orders");
 for(const key of ["private.orders","public.deep.orders","public.","public.bad name"]) assert.equal(normalizePublicTable(key),null);
 assert.deepEqual(uniquePublicTableKeys(["orders","public.orders","public.sales","private.sales","simple"]),["public.sales","simple"]);
});
const expected={connectionId:"c1",table:"sales",monthColumn:"month",actualColumn:"actual",csvMonth:"month",csvTarget:"target",start:"2026-01",end:"2026-01",metric:"Revenue",unit:"USD",filename:"budget.csv"};
const fixture=()=>({status:"ready",limitations:[],artifact:{kind:"monthly_business_review",data:{months:[{month:"2026-01",actual:100,target:90,actual_minus_target:10,mom_change:null,mom_change_pct:null,trailing_3mo_mean:null,evidence:{actual_row:1,target_row:1}}],coverage:{expected_months:1,actual_observed_months:1,target_observed_months:1,comparable_months:1},summary:{latest_actual_month:"2026-01",latest_actual:100,largest_absolute_target_gap_month:"2026-01",largest_absolute_target_gap_signed:10},interpretation:[]}},source_evidence:{metric_name:"Revenue",unit:"USD",actual:{connection_id:"c1",schema:"public",table:"sales",month_column:"month",actual_column:"actual",query_template:"SELECT...",snapshot:"Observed"},target:{filename:"budget.csv",sha256:"a".repeat(64),input_rows:1,month_column:"month",target_column:"target"}}});
test("complete bound response accepted",()=>assert.equal(isMonthlyReviewResponse(fixture(),expected),true));
test("malformed or mismatched responses refused before render",()=>{
 for(const mutate of [r=>delete r.artifact.data.coverage,r=>delete r.artifact.data.summary,r=>delete r.source_evidence.target,r=>r.artifact.data.months[0].actual=Infinity,r=>r.artifact.data.months[0].evidence=null,r=>r.artifact.data.months[0].month="2026-02",r=>r.source_evidence.actual.table="other",r=>r.source_evidence.actual.connection_id="c2",r=>r.source_evidence.actual.schema="private",r=>r.artifact.data.coverage.comparable_months=0,r=>r.artifact.data.summary.latest_actual=101,r=>r.limitations=[null],r=>r.status="insufficient_overlap"]){const f=fixture();mutate(f);assert.equal(isMonthlyReviewResponse(f,expected),false);}
});

const {normalizeDriveChoices}=await import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));
const drive={id:"exact-id",name:"Context.txt",version:"7",mimeType:"text/plain"};
test("Drive chooser only accepts exact downloadable supported metadata",()=>{
 const file={...drive,size:"80",capabilities:{canDownload:true}};
 assert.deepEqual(normalizeDriveChoices([file,{...file,id:"https://external.invalid"},{...file,id:"pdf",mimeType:"application/pdf"},{...file,id:"no-download",capabilities:{canDownload:false}},{...file,id:"large",size:"65537"}]),[drive]);
 assert.deepEqual(normalizeDriveChoices([file,{...file,version:"8"}]),[]);
});
test("Drive context is required only when selected, source-bound and dated",()=>{
 const f=fixture();const withDrive={...expected,drive};
 assert.equal(isMonthlyReviewResponse(f,withDrive),false);
 f.source_evidence.drive_context={source_type:"drive_document",source_id:"gdrive:exact-id",status:"dated_excerpts",eligible_lines:1,omitted_lines:0,excerpts:[{month:"2026-01",line_number:1,excerpt:"2026-01: contextual note",truncated:false}],provenance:{file_id:drive.id,name:drive.name,version:drive.version,mime_type:drive.mimeType,content_sha256:"b".repeat(64),byte_count:80,modified_time:"2026-01-01",retrieved_at:"2026-01-02"},interpretation:"Context only; not causal."};
 assert.equal(isMonthlyReviewResponse(f,withDrive),true);assert.equal(isMonthlyReviewResponse(f,expected),false);
 for(const mutate of [r=>r.source_evidence.drive_context.provenance.version="8",r=>r.source_evidence.drive_context.provenance.content_sha256="bad",r=>r.source_evidence.drive_context.excerpts[0].month="2026-02",r=>r.source_evidence.drive_context.excerpts[0].excerpt="undated",r=>r.source_evidence.drive_context.status="no_dated_excerpts",r=>r.source_evidence.drive_context.omitted_lines=1]){const edited=structuredClone(f);mutate(edited);assert.equal(isMonthlyReviewResponse(edited,withDrive),false);}
});

const {eligibleReviewPeriod,eligibleReviewMeasure,transactionReviewFields,validReviewRange}=await import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));
test("transaction selection is explicit, typed and bounded",()=>{
 assert.equal(eligibleReviewPeriod("timestamp with time zone","sum"),true);assert.equal(eligibleReviewPeriod("varchar","sum"),false);assert.equal(eligibleReviewPeriod("date[]","sum"),false);
 assert.equal(eligibleReviewMeasure("numeric(18,6)","sum"),true);assert.equal(eligibleReviewMeasure("double precision","sum"),false);assert.equal(eligibleReviewMeasure("numeric","count"),false);
 assert.deepEqual(transactionReviewFields("monthly",true),{});assert.equal(transactionReviewFields("sum",false),null);assert.deepEqual(transactionReviewFields("count",true),{aggregation:"count",calendar_timezone:"UTC",confirm_transaction_rows:"true"});
 assert.equal(validReviewRange("2026-01","2036-01","sum"),false);assert.equal(validReviewRange("9999-01","9999-12","count"),false);
});
test("transaction receipts bind count, SUM missingness and selected UTC mode",()=>{
 const f=fixture();Object.assign(f.source_evidence.actual,{aggregation:"sum",calendar_timezone:"UTC",time_field_type:"TIMESTAMP",source_rows:3,monthly_row_counts:[{month:"2026-01",source_rows:3,null_measure_rows:0,actual_withheld:false,aggregate_row:1}],row_limit:10000,start_month:"2026-01",end_month:"2026-01",row_reference:"Aggregate rows",range_policy:"UTC boundaries",null_timestamp_policy:"Null dates excluded",duplicate_policy:"Each row once",null_measure_policy:"Null SUM withheld"});
 const exp={...expected,aggregation:"sum"};assert.equal(isMonthlyReviewResponse(f,exp),true);assert.equal(isMonthlyReviewResponse(f,expected),false);
 for(const mutate of [r=>r.source_evidence.actual.calendar_timezone="local",r=>r.source_evidence.actual.source_rows=10001,r=>r.source_evidence.actual.monthly_row_counts[0].aggregate_row=2,r=>r.source_evidence.actual.monthly_row_counts[0].null_measure_rows=1,r=>r.artifact.data.months[0].evidence.actual_row=null]){const edit=structuredClone(f);mutate(edit);assert.equal(isMonthlyReviewResponse(edit,exp),false);}
});
