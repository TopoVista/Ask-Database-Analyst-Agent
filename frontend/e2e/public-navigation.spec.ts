import {test,expect} from "@playwright/test";
test.use({browserName:"chromium",launchOptions:process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN,args:["--no-sandbox"]}:{}});
test.skip(process.env.METRICTRACE_PUBLIC_ENTRY_TEST!=="1","Explicit local public-only browser test.");
for(const width of [320,390,1440])test("consistent keyboard public navigation "+width,async({page},info)=>{
 const height=width===320?640:width===390?844:900;
 await page.setViewportSize({width,height});
 const origin=new URL(process.env.PLAYWRIGHT_BASE_URL!).origin;
 const unexpected:string[]=[];
 await page.route("**/*",r=>{const url=new URL(r.request().url());if(url.origin!==origin||url.pathname.startsWith("/api/")||r.request().method()!=="GET"){unexpected.push(url.pathname);return r.abort()}return r.continue()});
 await page.goto("/");
 const header=page.getByRole("banner");
 const home=header.getByRole("link",{name:"MetricTrace",exact:true});
 const demo=header.getByRole("link",{name:"Local demo",exact:true});
 const workspace=header.getByRole("link",{name:"Open workspace",exact:true});
 async function verify(current:"home"|"demo"){
  await expect(header.getByRole("link")).toHaveCount(3);
  await expect(header.locator('[aria-current="page"]')).toHaveCount(1);
  await expect(current==="home"?home:demo).toHaveAttribute("aria-current","page");
  await expect(workspace).toHaveAttribute("href","/ask");
  const boxes=await header.getByRole("link").evaluateAll(es=>es.map(e=>{const r=e.getBoundingClientRect();return {x:r.x,right:r.right,y:r.y,bottom:r.bottom,height:r.height}}));
  for(const b of boxes){expect(b.x).toBeGreaterThanOrEqual(0);expect(b.right).toBeLessThanOrEqual(width);expect(b.height).toBeGreaterThanOrEqual(44);}
  for(let i=0;i<boxes.length;i++)for(let j=i+1;j<boxes.length;j++){const a=boxes[i],b=boxes[j];expect(a.right<=b.x||b.right<=a.x||a.bottom<=b.y||b.bottom<=a.y).toBe(true);}
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  await home.focus();await page.keyboard.press("Tab");await expect(demo).toBeFocused();
  expect(await demo.evaluate(e=>getComputedStyle(e).outlineStyle)).toBe("solid");
  await page.keyboard.press("Tab");await expect(workspace).toBeFocused();
  return header.boundingBox();
 }
 const landing=await verify("home");
 await expect(page.getByRole("region",{name:"Why did reported revenue fall?"}).getByRole("table")).toBeVisible();
 await page.screenshot({path:info.outputPath("public-home.png")});
 await demo.focus();await page.keyboard.press("Enter");await expect(page).toHaveURL(/\/kpi-review$/);
 const localDemo=await verify("demo");
 expect(localDemo?.height).toBe(landing?.height);
 for(const [name,href] of [["Order planner","/planner"],["open private replay","/replay"],["Ask an investigator","/ask"],["Sign in","/sign-in"],["Daily metric workspace","/observations"]]){
  await expect(page.getByRole("main").getByRole("link",{name,exact:true})).toHaveAttribute("href",href);
 }
 await expect(page.locator(".public-evidence-graphic").getByRole("button",{name:/Example cell D/})).toContainText("18,00,000.00");
 await page.screenshot({path:info.outputPath("public-demo.png")});
 await home.focus();await page.keyboard.press("Enter");await expect(page).toHaveURL(/\/$/);
 await expect(home).toHaveAttribute("aria-current","page");
 expect(unexpected).toEqual([]);
});