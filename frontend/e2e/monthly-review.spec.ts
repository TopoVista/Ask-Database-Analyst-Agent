import {test,expect} from "@playwright/test";
test.use({browserName:"chromium",launchOptions:process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN}:{}});
for (const width of [1440,390]){
 test("explicit monthly review uses real form and renders bound synthetic results at "+width,async({page})=>{
  await page.setViewportSize({width,height:900});
  let submitted=false;
  const driveOn=width===1440;
  const driveFile={id:"qa-drive-document",name:"QA exercise.txt",version:"12",mimeType:"text/plain",size:"70",capabilities:{canDownload:true}};
  const fixture={status:"ready",limitations:["Synthetic response, not a live database"],artifact:{kind:"monthly_business_review",data:{months:[{month:"2026-01",actual:100,target:90,actual_minus_target:10,mom_change:null,mom_change_pct:null,trailing_3mo_mean:null,evidence:{actual_row:1,target_row:1}}],coverage:{expected_months:1,actual_observed_months:1,target_observed_months:1,comparable_months:1},summary:{latest_actual_month:"2026-01",latest_actual:100,largest_absolute_target_gap_month:"2026-01",largest_absolute_target_gap_signed:10},interpretation:[]}},source_evidence:{metric_name:"Revenue",unit:"USD",actual:{connection_id:"c1",schema:"public",table:"sales",month_column:"month",actual_column:"actual",query_template:"SELECT...",snapshot:"Observed synthetic rows"},target:{filename:"budget.csv",sha256:"a".repeat(64),input_rows:1,month_column:"month",target_column:"target"}}};
  const driveContext={source_type:"drive_document",source_id:"gdrive:"+driveFile.id,status:"dated_excerpts",eligible_lines:1,omitted_lines:0,excerpts:[{month:"2026-01",line_number:1,excerpt:"2026-01: Synthetic campaign launched.",truncated:false}],provenance:{file_id:driveFile.id,name:driveFile.name,mime_type:driveFile.mimeType,version:driveFile.version,modified_time:"2026-01-01T00:00:00Z",content_sha256:"b".repeat(64),byte_count:70,retrieved_at:"2026-01-02T00:00:00Z"},interpretation:"Context is not causality."};
  await page.route("**/api/v1/**",async route=>{
   const path=new URL(route.request().url()).pathname;
   if(path.endsWith("/connections"))return route.fulfill({json:[{id:"c1",name:"Commerce fixture",is_active:true,db_type:"postgresql"}]});
   if(path.includes("/schema"))return route.fulfill({json:{schema:{tables:{"public.sales":{columns:[{name:"month",type:"date"},{name:"actual",type:"numeric"}]}}}}});
   if(path.endsWith("/plugins"))return route.fulfill({json:[{id:"gdrive",name:"Google Drive",description:"Synthetic fixture",connected:true,capabilities:["search_files","read_text_file"],oauth_configured:true,status:"connected"}]});
   if(path.endsWith("/plugins/gdrive/action")){const req=route.request().postDataJSON();expect(req.action).toBe("search_files");return route.fulfill({json:{success:true,plugin_id:"gdrive",action:"search_files",items:[driveFile]}});}
   if(path.endsWith("/documents/monthly-review")){submitted=true;const raw=route.request().postData()??"";expect(raw).toContain("sales");expect(raw).toContain("confirm_comparable");if(driveOn){expect(raw).toContain("drive_file_id");expect(raw).toContain(driveFile.id);expect(raw).toContain("drive_content_read_confirmed");return route.fulfill({json:{...fixture,source_evidence:{...fixture.source_evidence,drive_context:driveContext}}});}return route.fulfill({json:fixture});}
   return route.fulfill({json:path.endsWith("/datasets")?{datasets:[],total:0}:[]});
  });
  await page.goto("/dashboard");
  await page.getByText("Compare monthly actuals and targets",{exact:true}).click();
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
  await page.screenshot({path:`test-results/monthly-review-${width}.png`,fullPage:false});
 });
}
