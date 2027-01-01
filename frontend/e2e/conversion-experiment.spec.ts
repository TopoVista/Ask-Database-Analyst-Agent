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
  release(); await firstResponse;
  await expect(page.getByText(/CURRENT_SECOND_RESULT/)).toBeVisible();
  await expect(page.getByText(/STALE_FIRST_RESULT/)).toHaveCount(0);
  await values.fill("");
  await expect(run).toBeDisabled();
  await expect(page.getByText(/CURRENT_SECOND_RESULT/)).toHaveCount(0);
  await expect(page.getByText("Executed locally",{exact:true})).toHaveCount(0);
  await page.getByRole("button",{name:"Trend",exact:true}).click();
  await expect(page.getByText(/STALE_FIRST_RESULT|CURRENT_SECOND_RESULT/)).toHaveCount(0);
});
