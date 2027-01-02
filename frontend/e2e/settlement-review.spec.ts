import {createHash} from "node:crypto";
import {expect,test} from "@playwright/test";

test.use({browserName:"chromium",launchOptions:process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN}:{}});
const payment = Buffer.from("payment_id,amount,currency,captured_at\n0000001,100000000000.000001,INR,2025-01-02T00:00:00Z\n");
const payout = Buffer.from("payout_id,payment_id,amount,currency,settled_at\n009,0000001,100000000000.000000,INR,2025-01-03T00:00:00Z\n010,0000001,0.000001,INR,2025-01-04T00:00:00Z\n");
const receipt = (content:Buffer) => ({bytes:content.length,sha256:createHash("sha256").update(content).digest("hex")});
const scope = {window_start:"2025-01-01T00:00:00Z",window_end_exclusive:"2025-02-01T00:00:00Z",observed_through_exclusive:"2025-02-10T00:00:00Z",sla_hours:72,coverage:"unknown"};
const fixture = {status:"observed_only",certified:false,method:"selected_feed_exact_decimal_reconciliation_v1",scope,coverage:{payment_rows:1,payout_rows:2,payment_key_groups:1,classification_counts:{observed_split_exact:1},unmatched_payout_count:0,duplicate_payout_rows:0,max_combined_source_rows:500},cases:[{payment_rows:[1],payout_rows:[1,2],classification:"observed_split_exact",timing:"observed_within_sla",observed_delta:"0.000000",currency:"INR",payment_amount:"100000000000.000001",observed_payout_amount:"100000000000.000001"}],unmatched_payout_rows:[],source_evidence:{payments:receipt(payment),payouts:receipt(payout)}};

test("signed-in fixture reviews explicitly selected exact settlement exports at 320px and refuses a changed receipt",async({page})=>{
  await page.setViewportSize({width:320,height:900});
  let calls=0;
  await page.route("**/api/v1/**",async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path.endsWith("/specialists"))return route.fulfill({json:{specialists:[],count:0}});
    if(path.endsWith("/analytics/settlement-review")){
      calls++;
      expect(route.request().method()).toBe("POST");
      // This runs only with the existing signed-in synthetic fixture job.
      expect((await route.request().allHeaders())["authorization"]).toBe("Bearer synthetic-local-browser-fixture");
      expect(route.request().headers()["content-type"]).toMatch(/^multipart\/form-data; boundary=/);
      const body=route.request().postDataBuffer()?.toString("utf8")??"";
      // The raw CSV is uploaded; input IDs and high precision decimal strings
      // never pass through JavaScript Number or the generic specialist worker.
      expect(body).toContain(payment.toString("utf8"));
      expect(body).toContain(payout.toString("utf8"));
      for(const [field,value] of Object.entries({window_start:scope.window_start,window_end:scope.window_end_exclusive,observed_through:scope.observed_through_exclusive,confirm_selected_feeds:"true",assert_complete_observation:"false"})){
        expect(body).toContain(`name="${field}"\r\n\r\n${value}`);
      }
      if(calls===1)return route.fulfill({json:fixture,headers:{"cache-control":"no-store"}});
      return route.fulfill({json:{...fixture,source_evidence:{...fixture.source_evidence,payments:{...receipt(payment),sha256:"0".repeat(64)}}},headers:{"cache-control":"no-store"}});
    }
    expect(path).not.toMatch(/\/specialists\/[^/]+\/invoke$/);
    return route.fulfill({json:[]});
  });
  await page.goto("/specialists");
  await expect(page.getByText("Sign in to use the specialist workbench.")).toHaveCount(0);
  await expect(page.locator('input[type="file"]')).toHaveCount(0);
  await page.getByText("Payment & settlement review",{exact:true}).click();
  const panel=page.locator("details").filter({hasText:"Payment & settlement review"});
  const run=panel.getByRole("button",{name:"Review observed settlements"});
  await expect(run).toBeDisabled();
  await page.getByLabel(/Successful payments CSV/).setInputFiles({name:"payments.csv",mimeType:"text/csv",buffer:payment});
  await page.getByLabel(/Successful payouts CSV/).setInputFiles({name:"payouts.csv",mimeType:"text/csv",buffer:payout});
  await page.getByLabel("Payment window start (UTC)").fill("2025-01-01T00:00");
  await page.getByLabel("Payment window end, exclusive (UTC)").fill("2025-02-01T00:00");
  await page.getByLabel("Payout observed-through, exclusive (UTC)").fill("2025-02-10T00:00");
  await expect(run).toBeDisabled();expect(calls).toBe(0);
  await page.getByLabel(/I selected successful payments and payouts/).check();
  await expect(run).toBeEnabled();await run.click();
  const result=page.getByRole("region",{name:"Observed settlement results"});
  await expect(result).toBeVisible();
  await expect(result.getByText("Observed result · not certified")).toBeVisible();
  await expect(result.getByText("100000000000.000001",{exact:true})).toHaveCount(2);
  await expect(result.getByText("Observed split exact",{exact:false}).first()).toBeVisible();
  await expect(result.getByText("Last observed payout within 72h")).toBeVisible();
  await expect(result.getByText(/Coverage: unknown/)).toBeVisible();
  await expect(result.getByText("0000001",{exact:true})).toHaveCount(0);
  expect(calls).toBe(1);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:"test-results/observed-settlement-320.png",fullPage:false});
  await run.click();
  await expect(result).toHaveCount(0);
  await expect(panel.getByRole("alert")).toContainText("Result evidence does not match the selected inputs.");
  expect(calls).toBe(2);
  await page.getByText("Payment & settlement review",{exact:true}).click();
  await expect(page.getByRole("button",{name:"Review observed settlements"})).toHaveCount(0);
  await page.getByText("Payment & settlement review",{exact:true}).click();
  await expect(run).toBeDisabled();
  await expect(page.getByLabel(/I selected successful payments and payouts/)).not.toBeChecked();
  await expect(panel.getByRole("alert")).toHaveCount(0);
});

test("owned database settlement review confirms selected source and refuses mismatched database receipt", async ({page})=>{
  await page.setViewportSize({width:320,height:900});
  const selected={connection_id:"11111111-1111-4111-8111-111111111111",schema:"public",payment_table:"captured",payout_table:"settled"};
  let calls=0;
  await page.route("**/api/v1/**",async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path.endsWith("/specialists"))return route.fulfill({json:{specialists:[],count:0}});
    if(path.endsWith("/connections"))return route.fulfill({json:[{id:selected.connection_id,name:"Synthetic PostgreSQL",db_type:"postgresql",is_active:true},{id:"other",name:"SQLite rejected",db_type:"sqlite",is_active:true}]});
    if(path.endsWith("/analytics/settlement-review/database")){
      calls++;
      expect(route.request().postDataJSON()).toEqual({...selected,window_start:scope.window_start,window_end:scope.window_end_exclusive,observed_through:scope.observed_through_exclusive,confirm_selected_feeds:true,assert_complete_observation:false});
      return route.fulfill({json:{...fixture,source_evidence:{...fixture.source_evidence,...selected,kind:"selected_postgresql_tables",calendar_timezone:"UTC",snapshot:"repeatable_read_read_only",payment_table:calls===1?selected.payment_table:"wrong"}}});
    }
    expect(path).not.toMatch(/\/specialists\/[^/]+\/invoke$/);
    return route.fulfill({json:[]});
  });
  await page.goto("/specialists");
  await page.getByText("Payment & settlement review",{exact:true}).click();
  await page.getByLabel("Source type").selectOption("db");
  await page.getByLabel("Owned PostgreSQL connection").selectOption(selected.connection_id);
  await expect(page.getByLabel("Owned PostgreSQL connection").getByRole("option",{name:"SQLite rejected"})).toHaveCount(0);
  await page.getByLabel("Successful payment table").fill(selected.payment_table);
  await page.getByLabel("Successful payout table").fill(selected.payout_table);
  await page.getByLabel("Payment window start (UTC)").fill("2025-01-01T00:00");
  await page.getByLabel("Payment window end, exclusive (UTC)").fill("2025-02-01T00:00");
  await page.getByLabel("Payout observed-through, exclusive (UTC)").fill("2025-02-10T00:00");
  const run=page.getByRole("button",{name:"Review observed settlements"});
  await expect(run).toBeDisabled();
  await page.getByLabel(/I confirm these tables/).check();
  await run.click();
  const result=page.getByRole("region",{name:"Observed settlement results"});
  await expect(result).toContainText("public.captured / public.settled");
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await run.click();
  await expect(result).toHaveCount(0);
  await expect(page.locator("details").filter({hasText:"Payment & settlement review"}).getByRole("alert")).toContainText("Result evidence does not match");
  expect(calls).toBe(2);
});
