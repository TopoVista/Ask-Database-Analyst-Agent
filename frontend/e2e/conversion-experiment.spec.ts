import { expect, test } from "@playwright/test";
test.use({browserName:"chromium",launchOptions:process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN}:{}});
const boolNames=["randomized_assignment","independent_unique_units","fixed_horizon_single_outcome","complete_comparable_measurement"];
const numbers=["control_visitors","control_successes","variant_visitors","variant_successes","practical_threshold_pp"];
const skill="conversion_experiment_review";
const specialist={id:"conversion_experiment_analyst",name:"Conversion Experiment Review",description:"Compare aggregate conversion rates.",capabilities:[skill],skills:[skill],available:true,direct_invocation:true,execution_preference:"local",skill_inputs:{[skill]:[...numbers.map(name=>({name,kind:"number",required:true,default:null})),...boolNames.map(name=>({name,kind:"boolean",required:false,default:false}))]}};
for(const width of [1440,390]){
 test(`business-readable aggregate A/B result at ${width}`, async ({page})=>{
  await page.setViewportSize({width,height:900});
  let runs=0;
  await page.route("**/api/v1/**",async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path.endsWith("/specialists"))return route.fulfill({json:{specialists:[specialist],count:1}});
    if(path.endsWith("/specialists/conversion_experiment_analyst/invoke")){
      runs++;
      const body=route.request().postDataJSON();
      expect(body.skill).toBe(skill);
      expect(body.params.control_visitors).toBe(1000);
      expect(body.params.control_successes).toBe(100);
      expect(body.params.variant_visitors).toBe(1000);
      expect(body.params.variant_successes).toBe(180);
      expect(body.params.practical_threshold_pp).toBe(2);
      const confirmed=runs>1;
      for(const name of boolNames)expect(body.params[name]??false).toBe(confirmed);
      const result={control:{visitors:1000,successes:100,conversion_pct:10},variant:{visitors:1000,successes:180,conversion_pct:18},effect_pp:8,practical_threshold_pp:2,design_confirmations:Object.fromEntries(boolNames.map(name=>[name,confirmed])),missing_confirmations:confirmed?[]:boolNames,confidence_interval_pp:confirmed?{nominal_level:0.95,lower:4.9,upper:11.1,method:"Newcombe hybrid Wilson"}:null,significance_test:confirmed?{p_value:2.5e-7,p_value_upper_bound:null,reject_equal_rates:true}:null,decision:confirmed?"practical_improvement_supported":"descriptive_only",decision_reason:confirmed?"The interval is beyond the practical threshold.":"Confirm the experimental design.",limitations:["Counts were supplied, not independently verified.","Does not authorize rollout or establish causation."]};
      return route.fulfill({json:{result,execution_mode:"local"}});
    }
    return route.fulfill({json:[]});
  });
  await page.goto("/specialists");
  await page.getByRole("button",{name:/Conversion Experiment Review/}).first().click();
  for(const [label,value] of [["Control Visitors","1000"],["Control Successes","100"],["Variant Visitors","1000"],["Variant Successes","180"],["Practical Threshold Pp","2"]]){
    await page.getByLabel(new RegExp(label,"i")).fill(value);
  }
  const run=page.getByRole("button",{name:"Run Conversion Experiment Review"});
  await expect(run).toBeEnabled();await run.click();
  const result=page.getByRole("region",{name:"Conversion experiment results"});
  await expect(result.getByRole("heading",{name:"Descriptive results only"})).toBeVisible();
  await expect(result.getByText("Confidence interval and significance test withheld.",{exact:false})).toBeVisible();
  await expect(result.getByText("+8.00 pp",{exact:true})).toBeVisible();
  await expect(result.getByText("Does not authorize rollout or establish causation.")).toBeVisible();
  for(const label of ["Randomized Assignment","Independent Unique Units","Fixed Horizon Single Outcome","Complete Comparable Measurement"]){
    await page.getByLabel(new RegExp(label,"i")).selectOption("true");
  }
  await expect(result).toHaveCount(0);
  await run.click();
  await expect(result.getByRole("heading",{name:"Practical improvement supported"})).toBeVisible();
  await expect(result.getByText("+4.90 to +11.10 pp",{exact:true})).toBeVisible();
  await expect(result.getByText("p = 2.50e-7",{exact:true})).toBeVisible();
  await expect(result.getByText("Does not authorize rollout or establish causation.")).toBeVisible();
  expect(runs).toBe(2);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:`test-results/experiment-${width}.png`,fullPage:false});
 });
}


test("editing specialist inputs clears results and rejects stale in-flight responses", async ({page}) => {
  const forecast={id:"timeseries",name:"Time-Series Forecaster",description:"Synthetic forecast.",capabilities:["forecast"],skills:["forecast","trend"],available:true,direct_invocation:true,execution_preference:"local",skill_inputs:{forecast:[{name:"values",kind:"list",required:true,default:null}],trend:[{name:"values",kind:"list",required:true,default:null}]}};
  let started!:()=>void;
  const firstStarted=new Promise<void>(resolve=>{started=resolve});
  let release!:()=>void;
  const releaseFirst=new Promise<void>(resolve=>{release=resolve});
  let runs=0;
  await page.route("**/api/v1/**",async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path.endsWith("/specialists"))return route.fulfill({json:{specialists:[forecast],count:1}});
    if(path.endsWith("/specialists/timeseries/invoke")){
      const count=++runs;
      if(count===1){started();await releaseFirst;}
      return route.fulfill({json:{result:{marker:count===1?"STALE_FIRST_RESULT":"CURRENT_SECOND_RESULT"},execution_mode:"local"}});
    }
    return route.fulfill({json:[]});
  });
  await page.goto("/specialists");
  await page.getByRole("button",{name:/Time-Series Forecaster/}).click();
  const values=page.getByRole("textbox",{name:/Values/});
  const run=page.getByRole("button",{name:"Run Forecast"});
  await values.fill("10,20,30");
  await run.click(); await firstStarted;
  await values.fill("20,40,60");
  await expect(run).toBeEnabled();
  await run.click();
  await expect(page.getByText(/CURRENT_SECOND_RESULT/)).toBeVisible();
  const firstResponse=page.waitForResponse(response=>response.url().endsWith("/specialists/timeseries/invoke"));
  release(); await (await firstResponse).finished();
  await page.evaluate(()=>new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
  await expect(page.getByText(/CURRENT_SECOND_RESULT/)).toBeVisible();
  await expect(page.getByText(/STALE_FIRST_RESULT/)).toHaveCount(0);
  await values.fill("");
  await expect(run).toBeDisabled();
  await expect(page.getByText(/CURRENT_SECOND_RESULT/)).toHaveCount(0);
  await expect(page.getByText("Executed locally",{exact:true})).toHaveCount(0);
  await page.getByRole("button",{name:"Trend",exact:true}).click();
  await expect(page.getByText(/STALE_FIRST_RESULT|CURRENT_SECOND_RESULT/)).toHaveCount(0);
});


test("replacement CSV invalidates the old answer immediately and only the latest file wins",async({page})=>{
  await page.addInitScript(()=>{
    const original=File.prototype.text;
    const pending=new Map<string,()=>void>();
    Object.defineProperty(window,"releaseFixtureCsv",{value:(name:string)=>{const resume=pending.get(name);if(!resume)throw Error("Fixture read not started: "+name);pending.delete(name);resume();}});
    File.prototype.text=function(){
      if(!["first.csv","second.csv"].includes(this.name))return original.call(this);
      return new Promise<string>(resolve=>pending.set(this.name,()=>resolve(this.name==="first.csv"?"amount\n111":"amount\n222")));
    };
  });
  const sample={id:"fixture",name:"CSV Specialist",description:"Synthetic CSV test.",capabilities:["iqr_detect"],skills:["iqr_detect"],available:true,direct_invocation:true,execution_preference:"local",skill_inputs:{iqr_detect:[{name:"data",kind:"rows",required:true,default:null},{name:"column",kind:"text",required:true,default:null}]}};
  await page.route("**/api/v1/**",route=>{
    const path=new URL(route.request().url()).pathname;
    if(path.endsWith("/specialists"))return route.fulfill({json:{specialists:[sample],count:1}});
    if(path.endsWith("/specialists/fixture/invoke"))return route.fulfill({json:{result:{marker:"OLD_CSV_RESULT"},execution_mode:"local"}});
    return route.fulfill({json:[]});
  });
  await page.goto("/specialists");
  await page.getByRole("button",{name:/CSV Specialist/}).click();
  const data=page.getByRole("textbox",{name:/Data/});
  await data.fill("amount\n10");
  await page.getByRole("textbox",{name:/Column/}).fill("amount");
  const run=page.getByRole("button",{name:"Run Iqr Detect"});
  await run.click();
  await expect(page.getByText(/OLD_CSV_RESULT/)).toBeVisible();
  const file=page.locator('input[type="file"]');
  await file.setInputFiles({name:"first.csv",mimeType:"text/csv",buffer:Buffer.from("amount\n111")});
  await expect(page.getByText(/OLD_CSV_RESULT/)).toHaveCount(0);
  await expect(data).toHaveValue("");
  await expect(run).toBeDisabled();
  // Reselecting the current skill or specialist is a genuine no-op.
  await page.getByRole("button",{name:"Iqr Detect",exact:true}).click();
  await page.getByRole("button",{name:/CSV Specialist/}).click();
  await expect(page.getByRole("textbox",{name:/Column/})).toHaveValue("amount");
  await file.setInputFiles({name:"second.csv",mimeType:"text/csv",buffer:Buffer.from("amount\n222")});
  await page.evaluate(async()=>{(window as unknown as {releaseFixtureCsv:(name:string)=>void}).releaseFixtureCsv("first.csv");await new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())));});
  await expect(data).toHaveValue("");
  await page.evaluate(()=>{(window as unknown as {releaseFixtureCsv:(name:string)=>void}).releaseFixtureCsv("second.csv")});
  await expect(data).toHaveValue("amount\n222");
  await expect(run).toBeEnabled();
  await expect(page.getByText(/OLD_CSV_RESULT/)).toHaveCount(0);
});


for (const width of [320,390,1440]) {
  test("actual-only monthly forecast CSV keeps typed evidence at "+width+"px", async ({page})=>{
    await page.setViewportSize({width,height:900});
    const skill="monthly_actual_forecast";
    const specialist={id:"time_series_forecaster",name:"Time-Series Forecaster",description:"Synthetic typed forecast fixture.",capabilities:[skill],skills:[skill],available:true,direct_invocation:true,execution_preference:"local",skill_inputs:{[skill]:[
      {name:"rows",kind:"rows",required:true,default:null},...["metric","unit","scope","as_of_utc"].map(name=>({name,kind:"text",required:true,default:null})),{name:"horizon",kind:"number",required:false,default:1}
    ]}};
    const csv=["month,actual,metric,unit,scope,evidence_id,kind,closed,calendar",...Array.from({length:6},(_,i)=>"2025-0"+(i+1)+","+(i===0?"100000000000.000001":i+1)+",Revenue,USD,All orders,000"+(i+1)+",actual,true,UTC")].join("\n");
    let calls=0;
    await page.route("**/api/v1/**",async route=>{
      const path=new URL(route.request().url()).pathname;
      if(path.endsWith("/specialists"))return route.fulfill({json:{specialists:[specialist],count:1}});
      if(path.endsWith("/specialists/time_series_forecaster/invoke")){
        calls++; const body=route.request().postDataJSON();
        expect(body.skill).toBe(skill);
        expect(body.params.rows[0]).toEqual({month:"2025-01",actual:"100000000000.000001",metric:"Revenue",unit:"USD",scope:"All orders",evidence_id:"0001",kind:"actual",closed:true,calendar:"UTC"});
        expect(body.params.as_of_utc).toBe("2025-07-01");
        expect(body.params.horizon).toBe(2);
        return route.fulfill({json:{result:{source_verification:"caller_supplied_not_verified",marker:"TYPED_FORECAST_FIXTURE"},execution_mode:"local"}});
      }
      return route.fulfill({json:[]});
    });
    await page.goto("/specialists");
    await page.getByRole("button",{name:/Time-Series Forecaster/}).click();
    await expect(page.getByRole("region",{name:"Monthly actual forecast scope"})).toContainText("caller assertions, not independently verified");
    const data=page.getByRole("textbox",{name:/Rows/});
    await data.fill(csv.replace(",true,UTC",",1,UTC"));
    for(const [label,value] of [["Metric","Revenue"],["Unit","USD"],["Scope","All orders"],["As-of UTC date","2025-07-01"]])await page.getByRole("textbox",{name:new RegExp("^"+label,"i")}).fill(value);
    await page.getByLabel(/Forecast horizon/).fill("2");
    const run=page.getByRole("button",{name:"Run Monthly Actual Forecast"});
    await run.click(); await expect(page.getByText("Each monthly CSV row must explicitly use closed=true.")).toBeVisible();expect(calls).toBe(0);
    await data.fill(csv);await run.click();
    await expect(page.getByText(/TYPED_FORECAST_FIXTURE/)).toBeVisible();expect(calls).toBe(1);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await page.screenshot({path:"test-results/monthly-forecast-"+width+".png",fullPage:true});
  });
}
