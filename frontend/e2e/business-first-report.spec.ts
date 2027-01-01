import { test, expect } from "@playwright/test";
test.use({ browserName:"chromium", launchOptions:process.env.CHROME_BIN ? {executablePath:process.env.CHROME_BIN} : {} });
const sse=(events:unknown[])=>events.map(x=>"data: "+JSON.stringify(x)+"\n\n").join("");
for (const {width,entry} of [{width:1440,entry:"ask"},{width:390,entry:"ask"},{width:1440,entry:"dashboard"},{width:390,entry:"dashboard"}]) {
  test("document report renders structured evidence and defaults technical detail closed via "+entry+" at "+width, async ({page})=>{
    await page.setViewportSize({width,height:900});
    const errors:string[]=[];
    page.on("pageerror",error=>errors.push(error.message));
    await page.route("**/api/v1/**", async route=>{
      const path=new URL(route.request().url()).pathname;
      if(path.endsWith("/connections")) return route.fulfill({json:[{id:"synthetic-connection",name:"Fixture DB",is_active:true,db_type:"postgresql"}]});
      if(path.endsWith("/queries/run")) return route.fulfill({status:200,contentType:"text/event-stream",body:sse([
        {type:"query_result",data:{task_id:"q1",task_description:"Monthly revenue",sql:"SELECT month, revenue FROM synthetic_fixture",rows:[{month:"2026-07",revenue:100},{month:"2026-08",revenue:120}],columns:["month","revenue"],success:true,row_count:2}},
        {type:"insight_token",data:{token:"Revenue rose from 100 to 120."}},
        {type:"done",data:{execution_time_ms:1}}
      ])});
      if(path.endsWith("/documents/analyze")) return route.fulfill({status:200,contentType:"text/event-stream",body:sse([
        {type:"report.ready",data:{executive_summary:{objective:"Compare monthly targets",evidence_status:"document_only_unverified",key_findings:["Parsed 1 page"],limitations:["No matching DB table"]},claims:[{claim_text:"Reported figure",validation_status:"unverified_document_claim",citation:{page_number:1,excerpt:"Reported value"}}],arithmetic_checks:[{title:"Definition mismatch",detail:"Compare definitions",status:"warning"}],recommendations:["Attach supporting data"]}},
        {type:"insight_token",data:{token:"Cannot verify actuals against targets."}},
        {type:"done",data:{execution_time_ms:1}}
      ])});
      return route.fulfill({json:path.endsWith("/datasets")?{datasets:[],total:0}:[]});
    });
    await page.goto("/"+entry);
    await expect(page.getByRole("combobox",{name:"Active database connection"})).toHaveValue("synthetic-connection");
    const prompt=page.getByRole("textbox",{name:"Investigation prompt"});
    const start=page.getByRole("button",{name:"Start investigation"});
    await prompt.fill("Analyze revenue");
    await start.click();
    await expect(page.getByText("Revenue rose from 100 to 120.")).toBeVisible();
    await expect(page.getByText("SELECT month, revenue FROM synthetic_fixture",{exact:true})).toBeHidden();
    const disclosure=page.getByText("View data and SQL evidence",{exact:true});
    await disclosure.focus();
    await disclosure.press("Enter");
    await expect(page.getByText("SELECT month, revenue FROM synthetic_fixture",{exact:true})).toBeVisible();
    await disclosure.press("Enter");
    await expect(page.getByText("SELECT month, revenue FROM synthetic_fixture",{exact:true})).toBeHidden();
    await page.getByRole("button",{name:"Attach files or documents"}).click();
    await page.locator('input[type="file"]').setInputFiles({name:"targets.csv",mimeType:"text/csv",buffer:Buffer.from("month,target\n2026-07,120\n")});
    await page.getByRole("button",{name:"Use 1 file"}).click();
    await prompt.fill("Compare targets");
    await start.click();
    await expect(page.getByText("Cannot verify actuals against targets.",{exact:true})).toBeVisible();
    await expect(page.getByText("No Independent Verification",{exact:true})).toBeVisible();
    await expect(page.getByText("No matching DB table",{exact:true})).toBeVisible();
    await expect(page.getByText("Unverifiable",{exact:true})).toBeVisible();
    await expect(page.getByText("WARNING",{exact:true})).toBeVisible();
    await expect(page.getByText("SELECT month, revenue FROM synthetic_fixture",{exact:true})).toHaveCount(0);
    await expect(page.getByText("This workspace could not be displayed",{exact:true})).toHaveCount(0);
    expect(errors).toEqual([]);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await page.screenshot({path:`test-results/business-first-${entry}-${width}.png`,fullPage:false});
  });
}
