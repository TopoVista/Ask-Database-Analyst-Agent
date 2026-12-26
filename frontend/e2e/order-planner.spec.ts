import {test,expect} from "@playwright/test";
import fs from "node:fs/promises";
test.use({browserName:"chromium",launchOptions:process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN}:{}});
for(const width of [320,390,1440]){
 test("actual local planner at "+width,async({page},info)=>{
  await page.setViewportSize({width,height:1000});
  let api=0;await page.route("**/api/**",r=>{api++;return r.abort()});
  await page.goto("/planner");await expect(page.getByRole("heading",{name:/Turn constrained stock/})).toBeVisible();
  await expect(page.getByRole("button",{name:"Build fulfillment plan"})).toBeDisabled();
  await page.getByRole("button",{name:"Load synthetic example"}).click();
  await expect(page.getByText("Synthetic example loaded")).toBeVisible();
  await expect(page.getByRole("button",{name:"Build fulfillment plan"})).toBeEnabled();
  if(width===1440)await page.screenshot({path:info.outputPath("synthetic-input.png")});
  await page.getByRole("button",{name:"Build fulfillment plan"}).click();
  await expect(page.getByTestId("allocated-summary")).toHaveText("122 / 123");
  await expect(page.getByRole("row",{name:"Allocated units 112 122"})).toBeVisible();
  await expect(page.getByRole("row",{name:"Late unit-days 40 0"})).toBeVisible();
  await expect(page.getByText("1 unfilled",{exact:true})).toBeVisible();
  const dl=page.waitForEvent("download");await page.getByRole("button",{name:"Export plan CSV"}).click();const d=await dl;
  expect(d.suggestedFilename()).toBe("proposed-fulfillment-plan.csv");
  const content=await fs.readFile(await d.path(),"utf8");expect(content).toContain("SO-105,SEAL,,,0,1");expect(content).toContain("SO-101,VALVE,L-V-WEST,WEST,10");
  expect(await page.locator("main").evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
  await page.getByRole("heading",{name:"Allocation plan",exact:true}).scrollIntoViewIfNeeded();
  await page.screenshot({path:info.outputPath("synthetic-result.png")});
  await page.getByRole("checkbox",{name:"Exceptions only"}).check();await expect(page.getByText("1 unfilled",{exact:true})).toBeVisible();
  await expect(page.getByText("Arrive 2026-12-28",{exact:true})).toHaveCount(0);
  await page.getByRole("textbox",{name:"Orders CSV"}).fill("invalid");
  await expect(page.getByRole("button",{name:"Export plan CSV"})).toHaveCount(0);
  await page.getByRole("button",{name:"Build fulfillment plan"}).click();await expect(page.locator("main").getByRole("alert")).toContainText("header");
  expect(api).toBe(0);
 })
}
test("upload and reset invalidate plan",async({page})=>{
 await page.goto("/planner");
 await page.getByRole("button",{name:"Load synthetic example"}).click();
 await page.getByRole("button",{name:"Build fulfillment plan"}).click();
 await expect(page.getByTestId("allocated-summary")).toHaveText("122 / 123");
 await page.getByLabel("Upload Supply lots CSV").setInputFiles({name:"stock.csv",mimeType:"text/csv",buffer:Buffer.from("lot_id,sku,warehouse,quantity,available_date\nL-SEAL,SEAL,EAST,1,2026-12-28")});
 await expect(page.getByRole("button",{name:"Export plan CSV"})).toHaveCount(0);
 await page.getByRole("button",{name:"Build fulfillment plan"}).click();
 await expect(page.locator("main").getByRole("alert")).toContainText("locked commitment");
 await page.getByRole("button",{name:"Clear inputs"}).click();
 await expect(page.getByRole("button",{name:"Build fulfillment plan"})).toBeDisabled();
});
