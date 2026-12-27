/** Runtime validation for the portion of the cohort response shown by the UI. */
export type CohortCell={month_offset:number;status:"observed"|"empty_cohort"|"right_censored";eligible_customers:number|null;active_customers:number|null;retention_pct:number|null};
export type CohortResult={status:"ready";artifact:{kind:"cohort_retention";data:{cohort_start:string;cohort_end:string;observed_through:string;month_offsets:number[];cohorts:{acquisition_month:string;cohort_size:number;cells:CohortCell[]}[];weighted_curve:{month_offset:number;eligible_customers:number;active_customers:number;contributing_cohorts:number;retention_pct:number|null}[];coverage:{source_rows:number;acquired_customers:number;customers_with_activity:number;customers_without_recorded_activity:number;distinct_customer_activity_months:number;duplicate_activity_month_rows:number;blank_activity_rows:number;nonempty_cohorts:number;expected_cohorts:number}}};source_evidence:{filename:string;sha256:string;byte_size:number;customer_column:string;acquisition_column:string;activity_column:string;population_and_capture:string;row_limit:number;observation_month_limit:number};limitations:string[]};
export type CohortSelection={filename:string;byteSize:number;customerColumn:string;acquisitionColumn:string;activityColumn:string;start:string;end:string;through:string};
const object=(v:unknown):v is Record<string,unknown>=>typeof v==="object"&&v!==null&&!Array.isArray(v);
const count=(v:unknown):v is number=>typeof v==="number"&&Number.isInteger(v)&&v>=0&&v<=10000;
const month=(v:unknown):v is string=>typeof v==="string"&&/^[0-9]{4}-(?:0[1-9]|1[0-2])$/.test(v)&&!v.startsWith("0000");
const index=(v:string)=>Number(v.slice(0,4))*12+Number(v.slice(5));
const percent=(v:unknown,active:number,eligible:number)=>eligible===0?v===null:typeof v==="number"&&Number.isFinite(v)&&v>=0&&v<=100&&Math.abs(v-active*100/eligible)<=.0051;
export function validCohortRange(start:string,end:string,through:string):boolean{return month(start)&&month(end)&&month(through)&&index(start)<=index(end)&&index(end)<=index(through)&&index(through)-index(start)<36;}
export function isCohortResult(value:unknown,selected:CohortSelection):value is CohortResult {
 if(!object(value)||value.status!=="ready"||!object(value.artifact)||value.artifact.kind!=="cohort_retention"||!object(value.artifact.data)||!object(value.source_evidence)||!Array.isArray(value.limitations)||value.limitations.length>12||!value.limitations.every(v=>typeof v==="string"&&v.length<=1500))return false;
 const d=value.artifact.data,e=value.source_evidence;
 if(e.filename!==selected.filename||e.byte_size!==selected.byteSize||e.customer_column!==selected.customerColumn||e.acquisition_column!==selected.acquisitionColumn||e.activity_column!==selected.activityColumn||e.row_limit!==10000||e.observation_month_limit!==36||typeof e.sha256!=="string"||!/^[a-f0-9]{64}$/.test(e.sha256)||typeof e.population_and_capture!=="string"||e.population_and_capture.length>1000)return false;
 if(!validCohortRange(selected.start,selected.end,selected.through)||d.cohort_start!==selected.start||d.cohort_end!==selected.end||d.observed_through!==selected.through)return false;
 const periods=index(selected.through)-index(selected.start)+1,cohortCount=index(selected.end)-index(selected.start)+1;
 if(!Array.isArray(d.month_offsets)||d.month_offsets.length!==periods||!d.month_offsets.every((v,i)=>v===i)||!Array.isArray(d.cohorts)||d.cohorts.length!==cohortCount||!Array.isArray(d.weighted_curve)||d.weighted_curve.length!==periods||!object(d.coverage))return false;
 const aggregate=Array.from({length:periods},()=>({eligible:0,active:0,cohorts:0}));let total=0,nonempty=0;
 for(const [i,c] of d.cohorts.entries()){
  if(!object(c)||!month(c.acquisition_month)||index(c.acquisition_month)!==index(selected.start)+i||!count(c.cohort_size)||!Array.isArray(c.cells)||c.cells.length!==periods)return false;
  total+=c.cohort_size;nonempty+=c.cohort_size?1:0;
  for(const [offset,cell] of c.cells.entries()){
   if(!object(cell)||cell.month_offset!==offset)return false;
   if(index(c.acquisition_month)+offset>index(selected.through)){if(cell.status!=="right_censored"||cell.eligible_customers!==null||cell.active_customers!==null||cell.retention_pct!==null)return false;continue;}
   if(c.cohort_size===0){if(cell.status!=="empty_cohort"||cell.active_customers!==0||cell.eligible_customers!==0||cell.retention_pct!==null)return false;continue;}
   if(cell.status!=="observed"||cell.eligible_customers!==c.cohort_size||!count(cell.active_customers)||cell.active_customers>c.cohort_size||!percent(cell.retention_pct,cell.active_customers,c.cohort_size))return false;
   aggregate[offset].eligible+=c.cohort_size;aggregate[offset].active+=cell.active_customers;aggregate[offset].cohorts++;
  }
 }
 const coverage=d.coverage;
 const fields=["source_rows","acquired_customers","customers_with_activity","customers_without_recorded_activity","distinct_customer_activity_months","duplicate_activity_month_rows","blank_activity_rows","nonempty_cohorts","expected_cohorts"] as const;
 if(!fields.every(field=>count(coverage[field]))||total<1||total>10000||coverage.acquired_customers!==total||coverage.nonempty_cohorts!==nonempty||coverage.expected_cohorts!==cohortCount||Number(coverage.customers_with_activity)+Number(coverage.customers_without_recorded_activity)!==total||Number(coverage.duplicate_activity_month_rows)+Number(coverage.blank_activity_rows)+Number(coverage.distinct_customer_activity_months)!==coverage.source_rows||aggregate.reduce((s,r)=>s+r.active,0)!==coverage.distinct_customer_activity_months)return false;
 for(const [i,c] of d.weighted_curve.entries()){const a=aggregate[i];if(!object(c)||c.month_offset!==i||c.eligible_customers!==a.eligible||c.active_customers!==a.active||c.contributing_cohorts!==a.cohorts||!percent(c.retention_pct,a.active,a.eligible))return false;}
 return true;
}
