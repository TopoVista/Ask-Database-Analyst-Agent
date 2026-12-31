import {test,expect} from "@playwright/test";
test.use({browserName:"chromium",launchOptions:process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN,args:["--no-sandbox"]}: {}});
test.skip(process.env.METRICTRACE_PUBLIC_ENTRY_TEST!=="1","Explicit signed-out local browser check; never uses live data.");
for(const size of [{width:320,height:640},{width:390,height:844},{width:1440,height:900},{width:1528,height:643}])test("public question copy and computed example "+size.width,async({page,context},info)=>{
 const {width,height}=size;
 await page.setViewportSize(size);
 const origin=new URL(process.env.PLAYWRIGHT_BASE_URL!).origin;
 const unexpected:string[]=[];
 await page.route("**/*",route=>{
  const url=new URL(route.request().url());
  if(url.origin!==origin||url.pathname.startsWith("/api/")||route.request().method()!=="GET"){
   unexpected.push(route.request().method()+" "+url.pathname);return route.abort();
  }
  return route.continue();
 });
 await context.grantPermissions(["clipboard-read","clipboard-write"]);
 await page.goto("/");
 const example=page.getByRole("region",{name:"Why did reported revenue fall?"});
 await expect(example).toContainText("−₹6,00,000.00");
 for(const value of ["₹24,00,000.00","₹21,00,000.00","₹22,20,000.00","₹18,00,000.00"])await expect(example.getByRole("cell",{name:value,exact:true})).toBeVisible();
 await expect(example).toContainText("Not proof of business causality");
 await expect(example).toContainText("Synthetic example / calculated locally");
 await expect(example.getByRole("table")).toBeVisible();
 await expect(example.getByText("Interaction",{exact:true})).toBeVisible();
 await page.evaluate(()=>document.fonts.ready);
 const geometry=await page.evaluate(()=>{
  const heading=document.querySelector(".entry-hero h1")!;
  const table=document.querySelector(".ask-example-matrix")!;
  const hero=document.querySelector(".entry-hero")!;
  const left=document.querySelector(".entry-hero .ask-intro")!.getBoundingClientRect();
  const right=document.querySelector(".entry-proof")!.getBoundingClientRect();
  const boxes=Array.from(table.querySelectorAll("td")).map(e=>{const r=e.getBoundingClientRect();return {x:r.x,right:r.right,bottom:r.bottom}});
  return {width:document.documentElement.scrollWidth,viewport:innerWidth, height:innerHeight, left:{x:left.x,y:left.y,right:left.right},right:{x:right.x,y:right.y,right:right.right}, tableBottom:table.getBoundingClientRect().bottom, heroBottom:hero.getBoundingClientRect().bottom,boxes,headingFont:getComputedStyle(heading).fontFamily,valueFont:getComputedStyle(table.querySelector("td")!).fontFamily,ctaHeight:document.querySelector(".ask-send")!.getBoundingClientRect().height};
 });
 expect(geometry.width).toBeLessThanOrEqual(width);
 expect(geometry.headingFont).toContain("IBM Plex Sans");expect(geometry.valueFont).toContain("IBM Plex Mono");expect(geometry.ctaHeight).toBeGreaterThanOrEqual(44);
 const contrast=await page.evaluate(()=>{
  const lum=(color:string)=>{const channels=color.match(/[\d.]+/g)!.slice(0,3).map(v=>Number(v)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);return channels[0]*.2126+channels[1]*.7152+channels[2]*.0722;};
  const pairs=[[".ask-lead",".editorial-entry"],[".entry-proof-origin",".entry-proof"],[".entry-attribution",".entry-proof"],[".ask-example-matrix td",".ask-example-matrix td"],[".ask-example-delta",".entry-proof"],[".entry-effects dt",".entry-proof"]];
  return pairs.map(([fg,bg])=>{const a=lum(getComputedStyle(document.querySelector(fg)!).color);const b=lum(getComputedStyle(document.querySelector(bg)!).backgroundColor);return {fg,ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};});
 });
 for(const item of contrast)expect(item.ratio,item.fg).toBeGreaterThanOrEqual(4.5);
 const rowLabels=await example.getByRole("rowheader").evaluateAll(headers=>headers.map(header=>{
  const range=document.createRange();range.selectNodeContents(header);
  const fragments=Array.from(range.getClientRects());const bounds=header.getBoundingClientRect();
  return {label:header.textContent,lines:fragments.length,inside:fragments.every(r=>r.left>=bounds.left-1&&r.right<=bounds.right+1)};
 }));
 expect(rowLabels.map(row=>row.label)).toEqual(["Original","Corrected"]);
 for(const row of rowLabels){expect(row.lines,row.label??"row label").toBe(1);expect(row.inside).toBe(true);}
 expect(geometry.boxes).toHaveLength(4);
 for(const box of geometry.boxes){expect(box.x).toBeGreaterThanOrEqual(0);expect(box.right).toBeLessThanOrEqual(width);}
 if(width>=1000){expect(geometry.left.right).toBeLessThan(geometry.right.x);expect(geometry.tableBottom).toBeLessThan(height);}
 else expect(geometry.right.y).toBeGreaterThan(geometry.left.y);
 await page.screenshot({path:info.outputPath("landing-initial-viewport.png"),fullPage:false});
 await page.locator(".entry-method-image").scrollIntoViewIfNeeded();
 await expect(page.locator(".entry-method-image")).toHaveJSProperty("complete",true);
 expect(await page.locator(".entry-method-image").evaluate((image:HTMLImageElement)=>image.naturalWidth)).toBe(1200);
 await page.locator(".entry-method-image").evaluate((image:HTMLImageElement)=>image.decode());
 await page.screenshot({path:info.outputPath("landing-initial-full.png"),fullPage:true});
 await page.getByLabel("Your business question").focus();
 expect(await page.locator(".ask-composer").evaluate(el=>getComputedStyle(el).outlineStyle)).not.toBe("none");
 await expect(page.getByRole("button",{name:"Match question to task"})).toBeDisabled();
 await expect(page.getByRole("button",{name:"Match question to task"})).toHaveText("Match question");

 await page.getByLabel("Your business question").fill("Why did fictional revenue drop by 123?");
 await page.getByRole("button",{name:"Match question to task"}).focus();
 await page.getByRole("button",{name:"Match question to task"}).press("Enter");
 await expect(page.locator(".ask-response")).toBeFocused();
 await expect(page.getByRole("button",{name:"Match question to task"})).toHaveClass(/entry-match-complete/);
 const copy=page.getByRole("button",{name:"Copy question"});
 await expect(copy).toHaveClass(/ask-primary/);
 const forward=page.getByRole("link",{name:"Continue in workspace"});
 await expect(forward).toHaveClass(/ask-secondary/);
 expect(await copy.evaluate(el=>Boolean(el.nextElementSibling?.textContent?.includes("Continue in workspace")))).toBe(true);
 const actions=await page.locator(".entry-handoff-actions").evaluate(el=>Array.from(el.children).map(child=>{const r=child.getBoundingClientRect();return {x:r.x,y:r.y,right:r.right,bottom:r.bottom,height:r.height}}));
 expect(actions).toHaveLength(2);
 for(const action of actions){expect(action.height).toBeGreaterThanOrEqual(44);expect(action.right).toBeLessThanOrEqual(width);}
 if(actions[1].x>=actions[0].right)expect(Math.abs(actions[1].y-actions[0].y)).toBeLessThanOrEqual(1);
 else expect(actions[1].y).toBeGreaterThanOrEqual(actions[0].bottom);

 await expect(forward).toHaveAttribute("href","/ask?intent=replay");
 await page.getByRole("button",{name:"Copy question"}).click();
 await expect(page.getByRole("status")).toContainText("Copied. Paste into Ask");
 expect(await page.evaluate(()=>navigator.clipboard.readText())).toBe("Why did fictional revenue drop by 123?");
 expect(await page.evaluate(()=>JSON.stringify({local:Object.entries(localStorage),session:Object.entries(sessionStorage)}))).not.toContain("fictional revenue");
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.screenshot({path:info.outputPath("public-entry.png"),fullPage:true});
 await forward.click();
 await expect(page).toHaveURL(/\/ask\?intent=replay$/);
 await expect(page.getByRole("heading",{name:"Sign in to your workspace"})).toBeVisible();
 await expect(page.getByLabel("Your business question")).toHaveCount(0);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.screenshot({path:info.outputPath("signed-out.png"),fullPage:true});
 expect(unexpected).toEqual([]);
});
