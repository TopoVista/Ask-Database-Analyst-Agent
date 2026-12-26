import { expect, test } from "@playwright/test";
test.use({ browserName: "chromium", launchOptions: process.env.CHROME_BIN ? { executablePath: process.env.CHROME_BIN } : {} });

const labels = ["old_data_old_definition", "old_data_new_definition", "new_data_old_definition", "new_data_new_definition"];
const dataset = (id: string) => ({id, source_id: "source", source_name: "Orders", captured_at: id === "data-old" ? "2026-01-01T00:00:00Z" : "2026-01-08T00:00:00Z", content_hash: (id === "data-old" ? "d" : "b").repeat(64)});
const definition = (id: string, version: string) => ({id, metric_id: "metric", metric_name: "Revenue", version, sql_hash: (id === "sql-old" ? "a" : "c").repeat(64)});
const workspace = {workspace_id: "workspace", options: {dataset_versions: [dataset("data-old"),dataset("data-new")], metric_definitions:[definition("sql-old","1"), definition("sql-new","2")]}};
const values = ["2400000", "2100000", "2220000", "1800000"];
const attribution = {data_effect: "-180000", definition_effect: "-300000", interaction_effect: "-120000", data_contribution: "-240000", definition_contribution: "-360000", total_change: "-600000", reconciles: true};
const replay = {replay_id:"review", status:"completed", attribution, cells: labels.map((label,i) => ({id: "cell"+i,label,status:"completed",result_inr:values[i],error:null,duration_ms:10,job_id:"job"+i,retryable:false}))};
const receipt = {id:"receipt", replay_id:"review", integrity_sha256:"f".repeat(64), created_at:"2026-01-01T00:00:00Z",
  verification:{valid:true,integrity_valid:true,reconciliation_valid:true,missing_fields:[],note:"Digest matches"},
  evidence_availability:{status:"AVAILABLE",items: labels.flatMap(cell=>[{cell,kind:"dataset",state:"AVAILABLE"},{cell,kind:"definition",state:"AVAILABLE"}]),note:"Availability reflects retained platform metadata; it does not prove source-system retention or custody."},
  receipt:{scope:"platform_four_way_replay",replay_id:"review",created_at:"2026-01-01T00:00:00Z",attribution,cells:Object.fromEntries(labels.map((label,i)=>[label,{result:values[i],duration_ms:10,execution_fingerprint:"e".repeat(64),dataset:{id:i<2?"data-old":"data-new",content_hash:(i<2?"d":"b").repeat(64)},definition:{id:i%2?"sql-new":"sql-old",sql_hash:(i%2?"c":"a").repeat(64)}}])),contract_outcomes:[],limitations:["Not a signature"]}};
for(const width of [320,390,1440]) test("complete explicit review at "+width, async ({page}, testInfo) => {
  let posts = 0; let saves = 0;
  await page.setViewportSize({width,height:1000});
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if(path.endsWith("/replay-workspace")) return route.fulfill({json:workspace});
    if(path.endsWith("/replays") && route.request().method()==="POST"){
      posts++; expect(route.request().postDataJSON()).toEqual({workspace_id:"workspace",old_version_id:"data-old",new_version_id:"data-new",old_definition_id:"sql-old",new_definition_id:"sql-new"});
      return route.fulfill({json:{replay_id:"review",status:"queued"},status:202});
    }
    if(path.endsWith("/replays/review")) return route.fulfill({json:replay});
    if(path.endsWith("/replays/review/decision-receipt")) {saves++;return route.fulfill({json:receipt,status:201});}
    if(path.endsWith("/decision-receipts/receipt")) return route.fulfill({json:receipt});
    return route.fulfill({json:[]});
  });
  await page.goto("/replay");
  await expect(page.getByRole("heading",{name:"Verify a reported metric change."})).toBeVisible();
  const run = page.getByRole("button",{name:"Run four-way replay"});
  await expect(run).toBeDisabled();
  await page.getByRole("combobox",{name:"Data source",exact:true}).selectOption("source");
  await page.getByRole("combobox",{name:"Metric",exact:true}).selectOption("metric");
  await page.getByRole("combobox",{name:"Original dataset version",exact:true}).selectOption("data-old");
  await page.getByRole("combobox",{name:"Corrected dataset version",exact:true}).selectOption("data-old");
  await expect(run).toBeDisabled();
  await page.getByRole("combobox",{name:"Corrected dataset version",exact:true}).selectOption("data-new");
  await page.getByRole("combobox",{name:"Original metric definition",exact:true}).selectOption("sql-old");
  await page.getByRole("combobox",{name:"Proposed metric definition",exact:true}).selectOption("sql-new");
  await expect(run).toBeDisabled();
  await page.getByRole("checkbox").check();
  await page.getByRole("combobox",{name:"Proposed metric definition",exact:true}).selectOption("sql-old");
  await page.getByRole("combobox",{name:"Proposed metric definition",exact:true}).selectOption("sql-new");
  await expect(run).toBeDisabled();
  await page.getByRole("checkbox").check();
  expect(posts).toBe(0);
  if(width===1440) await page.screenshot({path:testInfo.outputPath("synthetic-input.png"),fullPage:true});
  await run.click();
  await expect(page.getByText("₹-600,000",{exact:true})).toBeVisible();
  await expect(page.getByText("₹2,400,000",{exact:true})).toBeVisible();
  expect(posts).toBe(1); expect(saves).toBe(0);
  await page.getByRole("button",{name:"Save review receipt"}).click();
  await expect(page.getByRole("heading",{name:"Receipt integrity verified"})).toBeVisible();
  await expect(page.getByText(/Business approval remains outstanding/)).toBeVisible();
  expect(saves).toBe(1);
  await page.reload();
  await expect(page.getByRole("heading",{name:"Receipt integrity verified"})).toBeVisible();
  expect(posts).toBe(1); expect(saves).toBe(1);
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button",{name:"Export verified receipt JSON"}).click();
  expect((await downloadPromise).suggestedFilename()).toBe("metrictrace-receipt-receipt.json");
  expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  for (const amount of ["₹-240,000", "₹-360,000"]) {
    const box = await page.getByText(amount,{exact:true}).boundingBox();
    expect(box).not.toBeNull();
    expect(box!.x + box!.width).toBeLessThanOrEqual(width);
  }
  await page.screenshot({path:testInfo.outputPath("synthetic-verified.png"), fullPage:true});
  await page.locator("main").evaluate(el=>el.scrollTo(0,0));
  await page.screenshot({path:testInfo.outputPath("synthetic-result-top.png"), fullPage:true});
});

test("incomplete, mismatched and unavailable evidence block export", async ({page}) => {
  let state = "failed";
  await page.route("**/api/v1/**", async route=>{
    const path = new URL(route.request().url()).pathname;
    if(path.endsWith("/replays/review")) return route.fulfill({json: state === "failed" ? {...replay,status:"failed",cells:replay.cells.map((cell,i)=>i===0?{...cell,status:"failed",error:"Snapshot unavailable"}:cell)} : replay});
    if(path.endsWith("/decision-receipts/receipt")) return route.fulfill({json: state==="wrong" ? {...receipt,replay_id:"other"} : {...receipt,evidence_availability:{...receipt.evidence_availability,status:"MISSING_EVIDENCE",note:"Snapshot unavailable"}}});
    return route.fulfill({json:[]});
  });
  await page.goto("/replay?replay=review");
  await expect(page.getByText(/Receipt blocked: four distinct/)).toBeVisible();
  await expect(page.getByRole("button",{name:"Save review receipt"})).toBeDisabled();
  await expect(page.getByText("Snapshot unavailable",{exact:true})).toBeVisible();
  await expect(page.getByText("₹2,400,000",{exact:true})).toHaveCount(0);
  state="wrong";await page.goto("/replay?replay=review&receipt=receipt");
  await expect(page.getByText(/Receipt does not match this replay/)).toBeVisible();
  await expect(page.getByRole("button",{name:"Export verified receipt JSON"})).toHaveCount(0);
  state="missing";await page.reload();
  await expect(page.getByRole("heading",{name:"Review blocked: evidence not verified"})).toBeVisible();
  await expect(page.getByRole("button",{name:"Export verified receipt JSON"})).toBeDisabled();
});
