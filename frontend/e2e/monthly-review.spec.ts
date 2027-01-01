import {test,expect} from "@playwright/test";
test.use({browserName:"chromium",launchOptions:process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN}:{}});
for (const {width,entry} of [{width:1440,entry:"dashboard"},{width:390,entry:"dashboard"},{width:320,entry:"ask"},{width:390,entry:"ask"},{width:1440,entry:"ask"}]){
 test("explicit monthly review uses real form and renders bound synthetic results via "+entry+" at "+width,async({page})=>{
  await page.setViewportSize({width,height:900});
  let submitted=false;
  const driveOn=entry==="ask"||width===1440;
  const driveFile={id:"qa-drive-document",name:"QA exercise.txt",version:"12",mimeType:"text/plain",size:"70",capabilities:{canDownload:true}};
  const fixture={status:"ready",limitations:["Synthetic response, not a live database"],artifact:{kind:"monthly_business_review",data:{months:[{month:"2026-01",actual:100,target:90,actual_minus_target:10,mom_change:null,mom_change_pct:null,trailing_3mo_mean:null,evidence:{actual_row:1,target_row:1}}],coverage:{expected_months:1,actual_observed_months:1,target_observed_months:1,comparable_months:1},summary:{latest_actual_month:"2026-01",latest_actual:100,largest_absolute_target_gap_month:"2026-01",largest_absolute_target_gap_signed:10},interpretation:[]}},source_evidence:{metric_name:"Revenue",unit:"USD",actual:{connection_id:"c1",schema:"public",table:"sales",month_column:"month",actual_column:"actual",query_template:"SELECT...",snapshot:"Observed synthetic rows"},target:{filename:"budget.csv",sha256:"a".repeat(64),input_rows:1,month_column:"month",target_column:"target"}}};
  const driveContext={source_type:"drive_document",source_id:"gdrive:"+driveFile.id,status:"dated_excerpts",eligible_lines:1,omitted_lines:0,excerpts:[{month:"2026-01",line_number:1,excerpt:"2026-01: Synthetic campaign launched.",truncated:false}],provenance:{file_id:driveFile.id,name:driveFile.name,mime_type:driveFile.mimeType,version:driveFile.version,modified_time:"2026-01-01T00:00:00Z",content_sha256:"b".repeat(64),byte_count:70,retrieved_at:"2026-01-02T00:00:00Z"},interpretation:"Context is not causality."};
  await page.route("**/api/v1/**",async route=>{
   const path=new URL(route.request().url()).pathname;
   if(path.endsWith("/connections"))return route.fulfill({json:[{id:"c1",name:"Commerce fixture",is_active:true,db_type:"postgresql"}]});
   if(path.includes("/schema"))return route.fulfill({json:{schema:{tables:{"public.sales":{columns:[{name:"month",type:"date"},{name:"actual",type:"numeric"}]}}}}});
   if(path.endsWith("/plugins"))return route.fulfill({json:[{id:"gdrive",name:"Google Drive",description:"Synthetic fixture",connected:true,capabilities:["search_files","read_text_file"],oauth_configured:true,status:"connected"}]});
   if(path.endsWith("/plugins/gdrive/action")){const req=route.request().postDataJSON();expect(req.action).toBe("search_files");return route.fulfill({json:{success:true,plugin_id:"gdrive",action:"search_files",items:[driveFile]}});}
   if(path.endsWith("/documents/monthly-review")){submitted=true;const raw=route.request().postData()??"";expect(raw).toContain("sales");expect(raw).not.toContain('name="aggregation"');expect(raw).not.toContain('name="calendar_timezone"');expect(raw).toContain("confirm_comparable");if(driveOn){expect(raw).toContain("drive_file_id");expect(raw).toContain(driveFile.id);expect(raw).toContain("drive_content_read_confirmed");return route.fulfill({json:{...fixture,source_evidence:{...fixture.source_evidence,drive_context:driveContext}}});}return route.fulfill({json:fixture});}
   return route.fulfill({json:path.endsWith("/datasets")?{datasets:[],total:0}:[]});
  });
  await page.goto("/"+entry);
  if(entry==="ask"){
   const question="Compare January monthly actuals with my budget CSV and Google Drive context.";
   await page.getByLabel("Your business question").fill(question);
   await page.getByRole("button",{name:"Match question to task"}).click();
   await expect(page.getByText("Matched task, not an analysis result",{exact:true})).toBeVisible();
   await expect(page.getByRole("region",{name:"Review actuals against targets"})).toHaveCount(0);
   expect(submitted).toBe(false);
   await page.getByRole("button",{name:"Choose monthly evidence"}).click();
   await expect(page.getByLabel("Your business question")).toHaveValue(question);
   expect(page.url()).not.toContain("January");
   expect(submitted).toBe(false);
  }else await page.getByText("Compare monthly actuals and targets",{exact:true}).click();
  const desk=page.getByRole("region",{name:"Review actuals against targets"});
  await desk.getByLabel("Database connection",{exact:true}).selectOption("c1");
  await desk.getByLabel("Inspected table (public schema)").selectOption("public.sales");
  await desk.getByLabel("Database month column").selectOption("month");
  await desk.getByLabel("Database actual column").selectOption("actual");
  await desk.locator('input[type="file"]').setInputFiles({name:"budget.csv",mimeType:"text/csv",buffer:Buffer.from("month,target\n2026-01,90\n")});
  await desk.getByLabel("First month").fill("2026-01");
  await desk.getByLabel("Last month").fill("2026-01");
  await desk.getByLabel("Metric name").fill("Revenue");
  await desk.getByLabel("Unit",{exact:true}).fill("USD");
  const run=desk.getByRole("button",{name:"Run monthly review"});
  await expect(run).toBeDisabled();
  await desk.getByLabel(/I confirm both sources/).check();
  if(driveOn){
   await expect(desk.getByLabel("Add one optional Google Drive context document")).not.toBeChecked();
   await desk.getByLabel("Add one optional Google Drive context document").check();
   await desk.getByLabel("Drive filename prefix").fill("QA exercise");
   await desk.getByRole("button",{name:/Find matching files/}).click();
   await desk.getByLabel("Select exact Drive file",{exact:true}).selectOption(driveFile.id);
   await expect(run).toBeDisabled();
   await desk.getByLabel(/Read the selected file version/).check();
  }
  await run.click();
  const review=page.getByRole("region",{name:"Monthly review results"});
  await expect(review.getByText("Observed comparison",{exact:true})).toBeVisible();
  await expect(review.getByRole("img",{name:/Actual and target bars/})).toBeVisible();
  await expect(review.getByRole("cell",{name:"90",exact:true})).toBeVisible();
  await expect(review.getByText("SELECT...",{exact:true})).toHaveCount(0);
  if(driveOn) await expect(review.getByText("2026-01: Synthetic campaign launched.",{exact:true})).toBeVisible();
  expect(submitted).toBe(true);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:`test-results/monthly-review-${entry}-${width}.png`,fullPage:false});
 });
}

for(const mode of ["sum","count"] as const){
 test(`transaction ${mode} explicitly selects UTC, validates schema and shows receipt`,async({page})=>{
  await page.setViewportSize({width:mode==="sum"?1440:390,height:900});
  const sum=mode==="sum",actual=sum?null:3;
  let submitted=0;
  const fixture={status:sum?"insufficient_overlap":"ready",limitations:["Synthetic transaction review"],artifact:{kind:"monthly_business_review",data:{months:[{month:"2026-01",actual,target:2,actual_minus_target:sum?null:1,mom_change:null,mom_change_pct:null,trailing_3mo_mean:null,evidence:{actual_row:1,target_row:1}}],coverage:{expected_months:1,actual_observed_months:sum?0:1,target_observed_months:1,comparable_months:sum?0:1},summary:{latest_actual_month:sum?null:"2026-01",latest_actual:actual,largest_absolute_target_gap_month:sum?null:"2026-01",largest_absolute_target_gap_signed:sum?null:1},interpretation:[]}},source_evidence:{metric_name:"Orders",unit:sum?"USD":"rows",actual:{connection_id:"c1",schema:"public",table:"orders",month_column:"created_at",actual_column:sum?"amount":"",query_template:"SELECT...",snapshot:"Synthetic",aggregation:mode,calendar_timezone:"UTC",time_field_type:"TIMESTAMP",source_rows:3,monthly_row_counts:[{month:"2026-01",source_rows:3,null_measure_rows:sum?1:null,actual_withheld:sum,aggregate_row:1}],row_limit:10000,start_month:"2026-01",end_month:"2026-01",row_reference:"Aggregate rows",range_policy:"UTC range",null_timestamp_policy:"Excluded null timestamps",duplicate_policy:"Every row once",null_measure_policy:"Null SUM withheld"},target:{filename:"budget.csv",sha256:"a".repeat(64),input_rows:1,month_column:"month",target_column:"target"}}};
  await page.route("**/api/v1/**",async route=>{const path=new URL(route.request().url()).pathname;
   if(path.endsWith("/connections"))return route.fulfill({json:[{id:"c1",name:"Commerce fixture",is_active:true,db_type:"postgresql"}]});
   if(path.includes("/schema"))return route.fulfill({json:{schema:{tables:{"public.orders":{columns:[{name:"created_at",type:"timestamp with time zone"},{name:"month_text",type:"varchar"},{name:"amount",type:"numeric(18,6)"},{name:"approximate",type:"double precision"}]}}}}});
   if(path.endsWith("/documents/monthly-review")){submitted++;const raw=route.request().postData()??"";expect(raw).toContain(`name="aggregation"\r\n\r\n${mode}`);expect(raw).toContain('name="calendar_timezone"\r\n\r\nUTC');expect(raw).toContain('name="confirm_transaction_rows"\r\n\r\ntrue');expect(raw).toContain(`name="actual_column"\r\n\r\n${sum?"amount":""}\r\n`);return route.fulfill({json:fixture});}
   return route.fulfill({json:path.endsWith("/datasets")?{datasets:[],total:0}:[]});});
  await page.goto("/dashboard");await page.getByText("Compare monthly actuals and targets",{exact:true}).click();
  const desk=page.getByRole("region",{name:"Review actuals against targets"});
  await desk.getByLabel("Database connection",{exact:true}).selectOption("c1");await desk.getByLabel("Inspected table (public schema)").selectOption("public.orders");await desk.getByLabel("Actuals calculation",{exact:true}).selectOption(mode);
  const dateField=desk.getByLabel("Transaction date or timestamp",{exact:true});await expect(dateField.getByRole("option",{name:"month_text",exact:true})).toHaveCount(0);await dateField.selectOption("created_at");
  if(sum){const measure=desk.getByLabel("Transaction SUM measure",{exact:true});await expect(measure.getByRole("option",{name:"approximate",exact:true})).toHaveCount(0);await measure.selectOption("amount");}else await expect(desk.getByLabel("Transaction SUM measure",{exact:true})).toHaveCount(0);
  await desk.locator('input[type="file"]').setInputFiles({name:"budget.csv",mimeType:"text/csv",buffer:Buffer.from("month,target\n2026-01,2\n")});await desk.getByLabel("First month").fill("2026-01");await desk.getByLabel("Last month").fill("2026-01");await desk.getByLabel("Metric name").fill("Orders");await desk.getByLabel("Unit",{exact:true}).fill(sum?"USD":"rows");
  const run=desk.getByRole("button",{name:"Run monthly review"});await desk.getByLabel(/I confirm these calculated monthly/).check();await expect(run).toBeDisabled();await desk.getByLabel(/I confirm each source row/).check();await expect(run).toBeEnabled();await run.click();
  const result=desk.getByRole("region",{name:"Monthly review results"});await expect(result.getByText(sum?"Insufficient overlapping observations":"Observed comparison",{exact:true})).toBeVisible();if(sum)await expect(result.getByRole("cell",{name:"Withheld",exact:true})).toBeVisible();await expect(result.getByText(/3 source rows included/)).toBeVisible();expect(submitted).toBe(1);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 });
}
