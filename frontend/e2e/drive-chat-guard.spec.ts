import { test, expect } from "@playwright/test";
test.use({ browserName: "chromium", launchOptions: process.env.CHROME_BIN ? { executablePath: process.env.CHROME_BIN } : {} });

const drive = { id: "gdrive", name: "Google Drive", description: "Synthetic fixture", category: "Google Workspace", auth_type: "oauth2", oauth_configured: true, connected: true, status: "connected", account_label: "Synthetic account", capabilities: ["search_files"], setup_hint: "", token_label: "", supports_webhook: false, last_used_at: null };
const querySse = [
  {type:"insight_token",data:{token:"Synthetic SQL baseline."}},
  {type:"query_result",data:{task_id:"synthetic",task_description:"Synthetic result",sql:"SELECT synthetic_sales FROM fixture",rows:[{synthetic_sales:5}],columns:["synthetic_sales"],success:true,row_count:1}},
  {type:"done",data:{execution_time_ms:1}},
].map(event=>`data: ${JSON.stringify(event)}\n\n`).join("");

test("Drive off bypasses SQL and hides prior SQL artifacts even with an active database", async ({page}) => {
  const calls:string[]=[];
  await page.route("**/api/v1/**",async route=>{
    const path=new URL(route.request().url()).pathname;
    calls.push(path);
    if(path.endsWith("/connections")) return route.fulfill({json:[{id:"synthetic-connection",name:"Fixture DB",is_active:true,db_type:"postgresql"}]});
    if(path.endsWith("/queries/run")) return route.fulfill({status:200,contentType:"text/event-stream",body:querySse});
    return route.fulfill({json:path.endsWith("/plugins")?[drive]:path.endsWith("/datasets")?{datasets:[],total:0}:[]});
  });
  await page.goto("/dashboard");
  await expect(page.getByRole("combobox", {name:"Active database connection"})).toHaveValue("synthetic-connection");
  const prompt=page.getByRole("textbox",{name:"Investigation prompt"});
  const submit=page.getByRole("button",{name:"Start investigation"});
  await prompt.fill("Summarize sales by region");
  await submit.click();
  await expect(page.getByText("Synthetic SQL baseline.")).toBeVisible();
  await expect(page.getByText("SELECT synthetic_sales FROM fixture",{exact:true})).toBeHidden();
  await page.getByText("View data and SQL evidence",{exact:true}).click();
  await expect(page.getByText("SELECT synthetic_sales FROM fixture",{exact:true})).toBeVisible();
  await prompt.fill("What are the files in my Google Drive?");
  await submit.click();
  await expect(page.getByText(/Google Drive is off for this chat/)).toBeVisible();
  await expect(page.getByText("SELECT synthetic_sales FROM fixture",{exact:true})).toHaveCount(0);
  await expect(page.getByText("Specialist coverage",{exact:true})).toHaveCount(0);
  expect(calls.filter(path=>path.endsWith("/queries/run"))).toHaveLength(1);
  expect(calls.some(path=>path.includes("/plugins/gdrive/action"))).toBe(false);
});

test("Drive callback alone stays off; explicit toggle still cannot read without auth token", async ({page}) => {
  let actions=0,queries=0;
  await page.route("**/api/v1/**",async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path.endsWith("/plugins/gdrive/action")) actions++;
    if(path.endsWith("/queries/run")) queries++;
    return route.fulfill({json:path.endsWith("/plugins")?[drive]:path.endsWith("/datasets")?{datasets:[],total:0}:[]});
  });
  await page.goto("/dashboard?plugin_connected=gdrive");
  const dialog=page.getByRole("dialog",{name:"Chat plugins and connectors"});
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("button",{name:"Enable",exact:true})).toBeVisible();
  await dialog.getByRole("button",{name:"Close plugins modal"}).click();
  const prompt=page.getByRole("textbox",{name:"Investigation prompt"});
  const submit=page.getByRole("button",{name:"Start investigation"});
  await prompt.fill("List my Google Drive files");
  await expect(submit).toBeEnabled(); // explicit Drive request needs no database.
  await submit.click();
  await expect(page.getByText(/Google Drive is off for this chat/)).toBeVisible();
  await page.getByRole("button",{name:"Plugins",exact:true}).click();
  await dialog.getByRole("button",{name:"Enable",exact:true}).click();
  await expect(dialog.getByRole("button",{name:"Active in chat",exact:true})).toHaveAttribute("aria-pressed","true");
  await dialog.getByRole("button",{name:"Close plugins modal"}).click();
  await prompt.fill("List my Google Drive files");
  await submit.click();
  await expect(page.getByText(/file-listing capability is unavailable/)).toBeVisible();
  expect(actions).toBe(0); expect(queries).toBe(0);
});

test("malformed dataset response does not crash the conversation",async({page})=>{
  await page.route("**/api/v1/**",async route=>{
    const path=new URL(route.request().url()).pathname;
    return route.fulfill({json:path.endsWith("/connections")?[{id:"synthetic-connection",name:"Fixture DB",is_active:true,db_type:"postgresql"}]:[]});
  });
  await page.goto("/dashboard");
  await expect(page.getByRole("textbox",{name:"Investigation prompt"})).toBeVisible();
  await expect(page.getByText(/Could not load|Unable to load|Failed to load|Dataset list unavailable/i)).toBeVisible();
  await expect(page.getByText("This workspace could not be displayed",{exact:true})).toHaveCount(0);
});
