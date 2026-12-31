const fs = require("node:fs"), path = require("node:path"), ts = require("typescript");
const sourceDir = path.join(__dirname, "../src/components/metric-authoring");
function compile(name) {
  return ts.transpileModule(fs.readFileSync(path.join(sourceDir, name),"utf8"),{compilerOptions:{module:ts.ModuleKind.CommonJS, target:ts.ScriptTarget.ES2020, jsx:ts.JsxEmit.React, esModuleInterop:true}}).outputText;
}
const ctx={workspaceId:"10000000-0000-4000-8000-000000000001",role:"owner",captures:[{id:"20000000-0000-4000-8000-000000000002",sourceId:"30000000-0000-4000-8000-000000000003",name:"Synthetic December order capture",contentHash:"a".repeat(64),ready:true,sourceType:"postgresql",tables:[{schema:"public",table:"orders",columns:[{name:"amount",type:"numeric"},{name:"status",type:"text"},{name:"ratio",type:"double precision"}]}]}]};
const requestId="40000000-0000-4000-8000-000000000004";
const valid={metricName:"Paid revenue",captureId:ctx.captures[0].id,schema:"public",table:"orders",grain:"one row per order",reportStart:"2026-12-01",reportEnd:"2026-12-31",aggregate:"sum",column:"amount",filterColumn:"status",filterValue:"paid",unit:"INR",currency:"INR",attested:true};
const existing={metricName:valid.metricName,sourceId:ctx.captures[0].sourceId,referenceVersionId:valid.captureId,referenceHash:ctx.captures[0].contentHash,expectedVersion:1,scope:{schema:"public",table:"orders",grain:valid.grain,report_start:valid.reportStart,report_end:valid.reportEnd},unit:"INR",currency:"INR",template:{aggregate:"sum",column:"amount",filter_column:"status",filter_value:"paid"}};
const model={exports:{}};new Function("module","exports","require",compile("metricAuthoringDraft.ts"))(model,model.exports,require);
module.exports={sourceDir,compile,ctx,requestId,valid,existing,model:model.exports};
