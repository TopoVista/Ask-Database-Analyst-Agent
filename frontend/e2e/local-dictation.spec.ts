import {test,expect} from "@playwright/test";
test.use({browserName:"chromium",launchOptions:process.env.CHROME_BIN?{executablePath:process.env.CHROME_BIN,args:["--no-sandbox"]}:{}});
for(const width of [390,1440]){
 test("local-only transcript remains editable at "+width,async({page},info)=>{
  await page.setViewportSize({width,height:900});
  let queries=0;
  await page.route("**/api/v1/**",r=>{if(r.request().url().includes("/queries/run"))queries++;return r.fulfill({json:[]})});
  await page.addInitScript(()=>{
    class Mock {
      static async available(o:any){if(!o.processLocally)throw Error("cloud forbidden");return "available"}
      processLocally=false;lang="";continuous=false;interimResults=true;
      onend:any;onresult:any;onerror:any;
      start(){if(!this.processLocally)throw Error("cloud forbidden")}
      stop(){this.onresult?.({results:[{isFinal:true,0:{transcript:"Synthetic spoken note"}}]});this.onend?.()}
      abort(){}
    }
    Object.defineProperty(window,"SpeechRecognition",{value:Mock,configurable:true});
  });
  await page.goto("/dashboard");
  const prompt=page.getByRole("textbox",{name:"Investigation prompt"});
  await prompt.fill("Typed prefix");
  await page.getByRole("button",{name:"Start local dictation"}).click();
  await expect(page.getByText(/Listening on this device/)).toBeVisible();
  await page.getByRole("button",{name:"Stop",exact:true}).click();
  await expect(prompt).toHaveValue("Typed prefix Synthetic spoken note");
  await expect(page.getByText(/Review it before sending/)).toBeVisible();
  await page.screenshot({path:info.outputPath("local-dictation.png")});
  await prompt.fill("Edited manually");
  await page.getByRole("button",{name:"Start local dictation"}).click();
  await page.getByRole("button",{name:"Cancel",exact:true}).click();
  await expect(prompt).toHaveValue("Edited manually");
  expect(queries).toBe(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 });
}

test("explicit submit cannot carry late transcript into a new draft",async({page})=>{
 await page.route("**/api/v1/**",r=>r.fulfill({json:[]}));
 await page.addInitScript(()=>{
  class Mock {
   static async available(){return "available"}
   processLocally=false;lang="";continuous=false;interimResults=false;
   onend:any;onresult:any;onerror:any;
   start(){
    const result=this.onresult,end=this.onend;
    Object.assign(window,{finishStaleDictation:()=>{result?.({results:[{isFinal:true,0:{transcript:"Stale transcript"}}]});end?.()}});
   }
   stop(){} abort(){}
  }
  Object.defineProperty(window,"SpeechRecognition",{value:Mock,configurable:true});
 });
 await page.goto("/dashboard");
 const prompt=page.getByRole("textbox",{name:"Investigation prompt"});
 await prompt.fill("List my Google Drive files");
 await page.getByRole("button",{name:"Start local dictation"}).click();
 await expect(page.getByText(/Listening on this device/)).toBeVisible();
 await page.getByRole("button",{name:"Start investigation"}).click();
 await expect(page.getByText(/Google Drive is off for this chat/)).toBeVisible();
 await page.evaluate(()=>{(window as any).finishStaleDictation()});
 await expect(prompt).toHaveValue("");
});
