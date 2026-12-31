import { test, expect } from "@playwright/test";
test.use({ browserName: "chromium", launchOptions: process.env.CHROME_BIN ? { executablePath: process.env.CHROME_BIN } : {} });

const dataset = { id: "sales-synthetic", name: "Local sales fixture", row_count: 3, descriptor: { columns: [{name:"region"},{name:"amount"}] } };
const result = {dataset_id:dataset.id,dataset_name:dataset.name,operation:"group_sum",columns:["region","sum_amount"],rows:[{region:"East",sum_amount:40},{region:"West",sum_amount:10}],row_count:2,evidence:{input_rows:3,groups_total:2,groups_returned:2,result_limit:100,results_truncated:false,excluded_non_numeric_or_missing_measure_values:0}};

for (const width of [390,1440]) {
  test("bounded dataset evidence remains in actual chat at " + width, async ({page}) => {
    await page.setViewportSize({width,height:900});
    await page.emulateMedia({ reducedMotion: width === 390 ? "reduce" : "no-preference" });
    await page.addInitScript(() => {
      const original = Element.prototype.animate;
      const motion: number[] = [];
      (window as Window & { datasetMotion?: number[] }).datasetMotion = motion;
      Element.prototype.animate = function (...args) {
        if (this.querySelector("table")) {
          const options = args[1];
          if (typeof options === "object" && typeof options.duration === "number") motion.push(options.duration);
        }
        return original.apply(this, args);
      };
    });
    let started = false;
    let release: () => void = () => {};
    const pending = new Promise<void>(resolve => { release = resolve; });
    await page.route("**/api/v1/**", async route => {
      const path = new URL(route.request().url()).pathname;
      if (path === "/api/v1/datasets") return route.fulfill({json:{datasets:[dataset],total:1}});
      if (path === "/api/v1/datasets/" + dataset.id + "/analysis") {
        started = true;
        expect(route.request().postDataJSON()).toEqual({operation:"group_sum",group_by:"region",measure:"amount"});
        await pending;
        return route.fulfill({json:result});
      }
      return route.fulfill({json:[]});
    });
    await page.goto("/dashboard");
    const desk = page.getByRole("region",{name:"Dataset analysis"});
    await expect(desk).toBeVisible();
    await desk.getByLabel("Dataset").selectOption(dataset.id);
    await desk.getByLabel("Analysis").selectOption("group_sum");
    await desk.getByLabel("Group by").selectOption("region");
    await desk.getByLabel(/^Measure/).selectOption("amount");
    const run = desk.getByRole("button",{name:"Run analysis"});
    const before = await run.boundingBox();
    await run.click();
    const busy = desk.getByRole("button",{name:"Running analysis…"});
    await expect(busy).toBeDisabled();
    await expect(desk.getByRole("status")).toContainText("Reading the registered dataset");
    await expect(desk.getByLabel("Measure",{exact:true})).toBeDisabled();
    const during = await busy.boundingBox();
    expect(during?.width).toBe(before?.width);
    expect(during?.height).toBe(before?.height);
    release();
    await expect(page.getByText("Analyze Local sales fixture: sum of amount by region.")).toBeVisible();
    const transcript = page.getByLabel("Investigation conversation");
    await expect(transcript.getByRole("cell",{name:"40",exact:true})).toBeVisible();
    await expect(transcript.getByText("3 input rows · 2 of 2 results",{exact:false})).toBeVisible();
    expect(started).toBe(true);
    const details = transcript.locator("details").filter({hasText:"Hide result rows"});
    const disclosure = details.locator("summary");
    await disclosure.focus();
    await disclosure.press("Enter");
    await expect(transcript.getByRole("cell",{name:"40",exact:true})).toBeHidden();
    await expect(transcript.getByText("3 input rows · 2 of 2 results",{exact:false})).toBeVisible();
    await transcript.locator("summary").filter({hasText:"Show result rows"}).press("Enter");
    await expect(transcript.getByRole("cell",{name:"40",exact:true})).toBeVisible();
    const motion = await page.evaluate(() => (window as Window & { datasetMotion?: number[] }).datasetMotion ?? []);
    if (width === 390) expect(motion).toEqual([]);
    else { expect(motion.length).toBeGreaterThan(0); expect(motion.every(duration => duration === 180)).toBe(true); }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.getByText("Analyze another uploaded dataset",{exact:true}).click();
    await expect(page.getByRole("region",{name:"Dataset analysis"}).getByLabel("Dataset")).toBeVisible();
  });
}

test("completion after leaving the chat does not attach stale evidence",async ({page}) => {
  let requested = false;
  let release: () => void = () => {};
  const wait = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/v1/datasets") return route.fulfill({json:{datasets:[dataset],total:1}});
    if (path === "/api/v1/datasets/" + dataset.id + "/analysis") {
      requested = true;
      await wait;
      return route.fulfill({json:{...result,operation:"schema_summary",rows:[{region:"STALE_SECRET_FIXTURE"}]}});
    }
    return route.fulfill({json:[]});
  });
  await page.goto("/dashboard");
  const desk = page.getByRole("region",{name:"Dataset analysis"});
  await desk.getByLabel("Dataset").selectOption(dataset.id);
  await desk.getByRole("button",{name:"Run analysis"}).click();
  await expect.poll(() => requested).toBe(true);
  await page.getByRole("navigation",{name:"Primary navigation"}).getByRole("link",{name:"Datasets",exact:true}).click();
  await expect(page).toHaveURL(/\/datasets$/);
  release();
  await page.getByRole("navigation",{name:"Primary navigation"}).getByText("Expert tools",{exact:true}).click();
  await page.getByRole("navigation",{name:"Primary navigation"}).getByRole("link",{name:"SQL and document analyst",exact:true}).click();
  await expect(page.getByRole("heading",{name:"What would you like to investigate?"})).toBeVisible();
  await expect(page.getByText("STALE_SECRET_FIXTURE",{exact:true})).toHaveCount(0);
});
