import {test,expect} from "@playwright/test";
test.use({browserName:"chromium",launchOptions:process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN}:{}});

for(const width of [320,1440])test("one Ask prompt dispatches real analysis path only on explicit start at "+width,async({page})=>{
 await page.setViewportSize({width,height:900});
 const requests:string[]=[];
 await page.route("**/api/v1/**",async route=>{
  const req=route.request(), path=new URL(req.url()).pathname;
  if(req.method()!=="GET")requests.push(path);
  if(path.endsWith("/connections"))return route.fulfill({json:[{id:"db1",name:"Synthetic data source",db_type:"postgresql",is_active:true}]});
  if(path.endsWith("/queries/run")){
   const body=req.postDataJSON();expect(body.question).toBe("Show revenue by region in my connected database.");
   return route.fulfill({status:200,contentType:"text/event-stream",body:'data: {"type":"insight_token","data":{"token":"Synthetic verified result."}}\n\ndata: {"type":"done","data":{"execution_time_ms":1}}\n\n'});
  }
  if(req.method()!=="GET")return route.abort();
  return route.fulfill({json:path.endsWith("/datasets")?{datasets:[],total:0}:[]});
 });
 await page.goto("/ask");
 const prompt=page.getByRole("textbox",{name:"Investigation prompt"});
 const start=page.getByRole("button",{name:"Start investigation"});
 const guide=page.getByRole("region",{name:"Guided evidence workflows"});
 await expect(prompt).toHaveCount(1);
 await expect(page.getByLabel("Your business question")).toHaveCount(0);
 await expect(page.getByRole("combobox",{name:"Active database connection"})).toHaveValue("db1");
 const question="Show revenue by region in my connected database.";
 await prompt.fill(question);
 if(width<1024) await page.getByRole("button",{name:"Open navigation menu"}).click();
 await page.getByRole("navigation",{name:"Primary navigation"}).getByRole("link",{name:"Ask",exact:true}).click();
 await expect(prompt).toHaveValue(question);
 await guide.getByRole("button",{name:"Match question to task"}).click();
 await expect(guide.getByRole("heading",{name:"Ask about connected data"})).toBeVisible();
 expect(requests).toEqual([]);
 await guide.getByRole("button",{name:"Return to question"}).click();
 await expect(prompt).toBeFocused();
 await expect(prompt).toHaveValue(question);
 await prompt.fill("Another question");
 await expect(guide.getByRole("heading",{name:"Ask about connected data"})).toHaveCount(0);
 await prompt.fill(question);
 await expect(guide.getByRole("heading",{name:"Ask about connected data"})).toHaveCount(0);
 await expect(start).toBeEnabled();
 await start.click();
 await expect(page.getByText("Synthetic verified result.",{exact:true})).toBeVisible();
 await expect(page).toHaveURL(/\/ask$/);
 expect(requests.filter(p=>p.endsWith("/queries/run"))).toHaveLength(1);
 await page.getByRole("button",{name:"New investigation",exact:true}).click();
 await expect(prompt).toHaveValue("");
 await expect(page.getByText("Synthetic verified result.",{exact:true})).toHaveCount(0);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test("ambiguous guided question requires explicit task and exact evidence before a replay",async({page})=>{
 const calls:string[]=[];
 await page.route("**/api/v1/**",async route=>{
   const req=route.request(),path=new URL(req.url()).pathname;
   if(req.method()!=="GET"){calls.push(path);return route.abort();}
   if(path.endsWith("/replay-workspace"))return route.fulfill({json:{workspace_id:"synthetic-workspace",options:{dataset_versions:[],metric_definitions:[]}}});
   return route.fulfill({json:path.endsWith("/datasets")?{datasets:[],total:0}:[]});
 });
 await page.goto("/ask");
 const guide=page.getByRole("region",{name:"Guided evidence workflows"});
 await page.getByRole("textbox",{name:"Investigation prompt"}).fill("Why did revenue change after the alert?");
 await guide.getByRole("button",{name:"Match question to task"}).click();
 await expect(guide.getByRole("heading",{name:"Which kind of evidence do you mean?"})).toBeVisible();
 await expect(page.getByRole("region",{name:"Required evidence"})).toHaveCount(0);
 await guide.getByRole("button",{name:"Explain a metric change",exact:true}).click();
 await expect(guide.getByText("No compatible historical inputs are available.",{exact:false})).toBeVisible();
 await expect(guide.getByRole("button",{name:"Run comparison"})).toHaveCount(0);
 expect(calls).toEqual([]);
 await expect(page).toHaveURL(/\/ask$/);
});
