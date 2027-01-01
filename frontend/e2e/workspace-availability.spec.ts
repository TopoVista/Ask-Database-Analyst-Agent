import {test,expect} from "@playwright/test";
test.use({browserName:"chromium",launchOptions:process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN}:{}});
// Existing explicit dev auth fixture; no live backend, provider or mutation.
test.skip(process.env.METRICTRACE_MOCK_WORKSPACE_AVAILABILITY !== "1", "Requires explicit local synthetic frontend auth fixture");
for (const routePath of ["/ask?intent=replay","/replay","/sources"]) {
 test(`503 then verified empty state: ${routePath}`,async({page})=>{
   let reads=0;const mutations:string[]=[];
   await page.route("**/*",route=>new URL(route.request().url()).origin===new URL(process.env.PLAYWRIGHT_BASE_URL!).origin?route.fallback():route.abort());
   await page.route("**/api/v1/**",async route=>{
     const request=route.request();const path=new URL(request.url()).pathname;
     if(request.method()!=="GET"){mutations.push(request.method());await route.abort();return;}
     if(path.endsWith("/replay-workspace")){
       reads++;await route.fulfill(reads===1?{status:503,json:{detail:"fixture unavailable"}}:{status:200,json:{workspace_id:"synthetic-workspace",options:{dataset_versions:[],metric_definitions:[]}}});
     }else if(path.endsWith("/connections"))await route.fulfill({status:200,json:[]});
     else if(path.endsWith("/sources"))await route.fulfill({status:200,json:{sources:[]}});
     else await route.fulfill({status:200,json:[]});
   });
   await page.goto(routePath);
   await expect(page.getByRole("alert").filter({hasText:"service unavailable (HTTP 503)"})).toBeVisible();
   await expect(page.getByText("No registered source yet.")).toHaveCount(0);
   await expect(page.getByLabel("Which data source?",{exact:false})).toHaveCount(0);
   await expect(page.getByRole("button",{name:"Run comparison"})).toHaveCount(0);
   expect(reads).toBe(1);
   await page.getByRole("button",{name:/Retry workspace read/i}).click();
   const empty=routePath.startsWith("/ask")?"No compatible historical inputs are available":routePath==="/replay"?"Replay inputs are not available yet":"No registered source yet.";
   await expect(page.getByText(empty,{exact:false})).toBeVisible();
   expect(reads).toBe(2);expect(mutations).toEqual([]);
 });
}
for(const status of [401,403])test(`HTTP denial ${status} stays hidden`,async({page})=>{
 await page.route("**/*",route=>new URL(route.request().url()).origin===new URL(process.env.PLAYWRIGHT_BASE_URL!).origin?route.fallback():route.abort());
 await page.route("**/api/v1/**",async route=>{
  expect(route.request().method()).toBe("GET");
  if(route.request().url().includes("replay-workspace"))await route.fulfill({status,json:{detail:"fixture denied"}});
  else await route.fulfill({status:200,json:[]});
 });
 await page.goto("/ask?intent=replay");
 await expect(page.getByRole("region",{name:"Required evidence"}).getByRole("alert")).toContainText(status===401?"authentication was rejected (401)":"access denied (403)");
 await expect(page.getByLabel("Which data source?",{exact:false})).toHaveCount(0);
 await expect(page.getByRole("button",{name:"Run comparison"})).toHaveCount(0);
});

test("source navigation shows unknown instead of perpetual loading",async({page})=>{
 let reads=0;
 await page.route("**/*",route=>new URL(route.request().url()).origin===new URL(process.env.PLAYWRIGHT_BASE_URL!).origin?route.fallback():route.abort());
 await page.route("**/api/v1/**",async route=>{
   const request=route.request();expect(request.method()).toBe("GET");const path=new URL(request.url()).pathname;
   if(path.endsWith("/connections")){reads++;await route.fulfill(reads===1?{status:503,json:{detail:"fixture unavailable"}}:{status:200,json:[]});}
   else if(path.endsWith("/replay-workspace"))await route.fulfill({status:200,json:{workspace_id:"synthetic-workspace",options:{dataset_versions:[],metric_definitions:[]}}});
   else await route.fulfill({status:200,json:[]});
 });
 await page.goto("/replay");
 await expect(page.getByRole("button",{name:/Sources: service unavailable.*Retry sources/})).toBeVisible();
 await expect(page.getByText("Sources unknown - Retry",{exact:true})).toBeVisible();
 await expect(page.getByText("No active database",{exact:true})).toHaveCount(0);
 expect(reads).toBe(1);
 await page.getByRole("button",{name:/Sources: service unavailable.*Retry sources/}).click();
 await expect(page.getByText("No active database",{exact:true})).toBeVisible();
 expect(reads).toBe(2);
});

for(const width of [390,1440])test(`simulation uses verified owner shared connection at ${width}`,async({page})=>{
 await page.setViewportSize({width,height:900});
 let reads=0;const mutations:string[]=[];
 let release!:()=>void;const wait=new Promise<void>(resolve=>{release=resolve;});
 await page.route("**/*",route=>new URL(route.request().url()).origin===new URL(process.env.PLAYWRIGHT_BASE_URL!).origin?route.fallback():route.abort());
 await page.route("**/api/v1/**",async route=>{
   const request=route.request();
   if(request.method()!=="GET"){mutations.push(request.method());return route.abort();}
   if(new URL(request.url()).pathname.endsWith("/connections")){
     reads++;await wait;
     return route.fulfill({json:[{id:"demo",name:"Synthetic active database",is_active:true},{id:"disabled",name:"Inactive database",is_active:false}]});
   }
   return route.fulfill({json:[]});
 });
 await page.goto("/simulation");
 await expect(page.getByRole("button",{name:"Run simulation"})).toBeDisabled();
 await expect(page.getByText("Checking your authorized connections…")).toBeVisible();
 release();
 await expect(page.getByRole("combobox",{name:"Active database connection"})).toHaveValue("demo");
 await expect(page.getByRole("main").getByText("Synthetic active database",{exact:true})).toBeVisible();
 await expect(page.getByRole("button",{name:"Run simulation"})).toBeEnabled();
 expect(reads).toBe(1);expect(mutations).toEqual([]);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.screenshot({path:`test-results/simulation-verified-${width}.png`});
});

test("connections loading and service failure never report an empty inventory",async({page})=>{
 let reads=0; const mutations:string[]=[];
 let release!:()=>void;const wait=new Promise<void>(resolve=>{release=resolve;});
 await page.route("**/*",route=>new URL(route.request().url()).origin===new URL(process.env.PLAYWRIGHT_BASE_URL!).origin?route.fallback():route.abort());
 await page.route("**/api/v1/**",async route=>{
   const request=route.request();
   if(request.method()!=="GET"){mutations.push(request.method());return route.abort();}
   if(new URL(request.url()).pathname.endsWith("/connections")){
     reads++;if(reads===1){await wait;return route.fulfill({status:503,json:{detail:"fixture unavailable"}});}
     return route.fulfill({json:[]});
   }
   return route.fulfill({json:[]});
 });
 await page.goto("/connections");
 await expect(page.getByText("Checking your authorized connections…")).toBeVisible();
 await expect(page.getByText("No connections yet.",{exact:false})).toHaveCount(0);
 release();
 await expect(page.getByRole("alert").filter({hasText:"service unavailable (HTTP 503)"})).toBeVisible();
 await expect(page.getByText("No connections yet.",{exact:false})).toHaveCount(0);
 await page.getByRole("button",{name:"Retry connections",exact:true}).click();
 await expect(page.getByText("No connections yet.",{exact:false})).toBeVisible();
 expect(reads).toBe(2);expect(mutations).toEqual([]);
});

test("simulation clears prior output on editing and ignores a delayed result without auto-run",async({page})=>{
 const requested:string[]=[];let release!:()=>void,started!:()=>void,finished!:()=>void;
 const pending=new Promise<void>(r=>{release=r;});
 const secondStarted=new Promise<void>(r=>{started=r;});
 const secondFinished=new Promise<void>(r=>{finished=r;});
 await page.route("**/*",route=>new URL(route.request().url()).origin===new URL(process.env.PLAYWRIGHT_BASE_URL!).origin?route.fallback():route.abort());
 await page.route("**/api/v1/**",async route=>{
   const req=route.request(),path=new URL(req.url()).pathname;
   if(path.endsWith("/connections"))return route.fulfill({json:[{id:"demo",name:"Synthetic active database",is_active:true}]});
   if(path.endsWith("/simulate/what-if")&&req.method()==="POST"){
     const body=req.postDataJSON();requested.push(body.question);
     if(requested.length===2){started();await pending;}
     try{await route.fulfill({contentType:"text/event-stream",body:"data: "+JSON.stringify({type:"done",data:requested.length===1?"synthetic first result":"late synthetic second result"})+"\n\n"});}catch{}
     if(requested.length===2)finished();
     return;
   }
   if(req.method()!=="GET")return route.abort();
   return route.fulfill({json:[]});
 });
 await page.goto("/simulation");
 const run=page.getByRole("button",{name:"Run simulation"});
 await expect(run).toBeEnabled();
 await run.click();
 await expect(page.getByText("synthetic first result",{exact:true})).toBeVisible();
 const question=page.getByLabel("Scenario question");
 await question.fill("Synthetic second question");
 await expect(page.getByText("synthetic first result",{exact:true})).toHaveCount(0);
 expect(requested).toHaveLength(1);
 await run.click();await secondStarted;
 await page.getByLabel("Change (%)").fill("20");
 release();await secondFinished;
 await expect(page.getByRole("heading",{name:"Output",exact:true})).toHaveCount(0);
 await expect(run).toBeEnabled();
 expect(requested).toEqual(["What if we increase price by 10%?","Synthetic second question"]);
});
