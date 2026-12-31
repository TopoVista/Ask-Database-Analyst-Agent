import {test,expect} from "@playwright/test";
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
