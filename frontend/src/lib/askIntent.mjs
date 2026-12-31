/** Local rule-based intent suggestion. No model, SQL parsing or data selection. */
export const TASKS = [
 {id:"replay", label:"Explain a metric change", prompt:"Why did revenue change compared with the previous period?", description:"Compare exact versions of data and metric definitions."},
 {id:"watch", label:"Investigate a saved check", prompt:"Investigate my latest revenue alert.", description:"Start from a recorded metric observation."},
 {id:"diff", label:"Compare two datasets", prompt:"Compare two dataset snapshots and find changed records.", description:"Use the existing immutable dataset comparison."},
 {id:"analysis", label:"Ask about connected data", prompt:"Show revenue by region in my connected database.", description:"Use the existing SQL and document analyst."},
 {id:"contract", label:"Check a data contract", prompt:"Check a data contract for missing or invalid records.", description:"Review defined checks and their retained outcomes."},
];
export function matchTask(question) {
 const q=String(question??"").trim().toLowerCase();
 if(!q)return [];
 // Explicit destructive or publication requests are not a supported question.
 if(/\b(delete|truncate|insert|overwrite|publish|send|promote|modify)\b/.test(q)||/\b(?:drop|update)\s+(?:table|database|records|rows)\b/.test(q))return [];
 const found=[];
 if(/\b(alert|alerts|watch|saved check|observation|observations|breach)\b/.test(q))found.push("watch");
 if(/\b(contract|contracts|invariant|invariants)\b/.test(q))found.push("contract");
 if(/\b(dataset|datasets|snapshot|snapshots|records|rows)\b/.test(q)&&/\b(compare|diff|difference|changed|added|removed)\b/.test(q))found.push("diff");
 if(/\b(metric|kpi|revenue|margin|profit|sales|conversion|churn|report|reports)\b/.test(q)&&/\b(change|changed|drop|dropped|fell|rise|rose|different|compare|discrepancy|replay|why|restate)\b/.test(q))found.push("replay");
 if(/\b(sql|database|connected|query|document|pdf|upload)\b/.test(q))found.push("analysis");
 return found;
}
export function knownTask(value) {return typeof value==="string"&&TASKS.some(task=>task.id===value);}
export function replayReady(options, choice) {
 if(!options||!choice)return false;
 const a=options.dataset_versions.find(v=>v.id===choice.oldVersion&&v.source_id===choice.source);
 const b=options.dataset_versions.find(v=>v.id===choice.newVersion&&v.source_id===choice.source);
 const c=options.metric_definitions.find(d=>d.id===choice.oldDefinition&&d.metric_id===choice.metric);
 const d=options.metric_definitions.find(d=>d.id===choice.newDefinition&&d.metric_id===choice.metric);
 return Boolean(a&&b&&c&&d&&a.id!==b.id&&c.id!==d.id&&c.unit&&c.unit===d.unit&&(c.currency??null)===(d.currency??null));
}