import {test,expect} from "@playwright/test";
test.use({browserName:"chromium"});
test.skip(process.env.METRICTRACE_REAL_LOCAL_INTEGRATION!=="1","Requires local synthetic backend and explicit demo auth");
type Fixture={workspace_id:string;replay_id:string;status:string;inputs:{old_dataset_version:string;new_dataset_version:string;old_definition:string;new_definition:string}};
let fixture:Fixture;
test.beforeAll(async({playwright})=>{
 const api=await playwright.request.newContext({baseURL:process.env.PLAYWRIGHT_BASE_URL});
 try{
  const demo=await api.post("/api/v1/metrictrace/demo");
  // Disposable fixture only. Include a bounded safe HTTP error in CI, never reprovision on failure.
  if(!demo.ok()){
   const error=await demo.json().catch(()=>({}));
   const detail=typeof error.detail==="string"?error.detail.slice(0,180):"No structured error";
   throw new Error("Demo seed HTTP "+demo.status()+"; rate remaining "+(demo.headers()["ratelimit-remaining"]??"unknown")+"; "+detail);
  }
  fixture=await demo.json() as Fixture;
  expect(fixture.status).toBe("completed");
  expect(fixture.inputs.old_dataset_version).toBeTruthy();
  expect(fixture.inputs.new_dataset_version).toBeTruthy();
 }finally{await api.dispose()}
});
for(const width of [390,1440])test("question-first scoped replay at "+width,async({page},info)=>{
 await page.setViewportSize({width,height:900});
 await page.goto("/");
 await expect(page.getByRole("heading",{name:"What changed in your business?"})).toBeVisible();
 await page.getByLabel("Your business question").fill("Why did revenue drop?");
 await page.getByRole("button",{name:"Match question to task"}).click();
 await expect(page.getByRole("heading",{name:"Explain a metric change"})).toBeVisible();
 await expect(page.getByRole("link",{name:"Continue in workspace"})).toHaveAttribute("href","/ask?intent=replay");
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.screenshot({path:info.outputPath("public-question.png"),fullPage:true});
 // Both viewports reuse the same completed, verified seed; no repeated writes to demo state.
 await page.goto("/ask");
 await expect(page.getByLabel("Investigation prompt")).toBeEnabled();
 await page.getByLabel("Investigation prompt").fill("Why did revenue change after the alert?");
 await page.getByRole("button",{name:"Match question to task"}).click();
 await expect(page.getByRole("heading",{name:"Which kind of evidence do you mean?"})).toBeVisible();
 await page.getByRole("region",{name:"Guided evidence workflows"}).getByRole("button",{name:"Explain a metric change",exact:true}).click();
 await expect(page.getByLabel("Which data source?",{exact:false})).toBeVisible();
 await expect(page.getByLabel("Original data version",{exact:false})).toHaveCount(0);
 await page.getByLabel("Which data source?",{exact:false}).selectOption({label:"Monday revenue fixture"});
 await page.getByLabel("Original data version",{exact:false}).selectOption(fixture.inputs.old_dataset_version);
 await page.getByLabel("Corrected data version",{exact:false}).selectOption(fixture.inputs.new_dataset_version);
 await page.getByLabel("Which metric?",{exact:false}).selectOption({label:"Monday revenue"});
 await page.getByLabel("Original metric definition",{exact:false}).selectOption(fixture.inputs.old_definition);
 await page.getByLabel("Proposed metric definition",{exact:false}).selectOption(fixture.inputs.new_definition);
 await expect(page.getByRole("button",{name:"Run comparison"})).toBeEnabled();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.screenshot({path:info.outputPath("private-confirmation.png"),fullPage:true});
 const response=page.waitForResponse(r=>r.url().endsWith("/api/v1/metrictrace/replays")&&r.request().method()==="POST");
 await page.getByRole("button",{name:"Run comparison"}).click();
 const queued=await response;expect(queued.ok(),"Replay submit HTTP "+queued.status()).toBe(true);
 expect(queued.request().postDataJSON()).toEqual({workspace_id:fixture.workspace_id,old_version_id:fixture.inputs.old_dataset_version,new_version_id:fixture.inputs.new_dataset_version,old_definition_id:fixture.inputs.old_definition,new_definition_id:fixture.inputs.new_definition});
 await expect(page).toHaveURL(/\/replay\?replay=/);
 await expect(page.getByRole("heading",{name:"Investigation evidence"})).toBeVisible();
 await page.goto("/dashboard");
 await expect(page.getByRole("button",{name:"Start local dictation"})).toHaveCount(0);
});
test("unverified workspace refuses evidence selection",async({page})=>{
 await page.route("**/api/v1/metrictrace/replay-workspace",route=>route.fulfill({status:403,json:{detail:"Unavailable"}}));
 await page.goto("/ask");
 await page.getByLabel("Investigation prompt").fill("Why did revenue fall?");
 await page.getByRole("button",{name:"Match question to task"}).click();
 await expect(page.getByRole("region",{name:"Required evidence"}).getByRole("alert")).toContainText("access denied (403)");
 await expect(page.getByLabel("Which data source?",{exact:false})).toHaveCount(0);
 await expect(page.getByRole("button",{name:"Run comparison"})).toHaveCount(0);
});