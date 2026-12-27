// Browser-native on-device recognition only. No fallback, network API, or auto-send.
export interface ResultItem { isFinal: boolean; 0?: { transcript?: string }; }
export interface Recognition {
  processLocally?: boolean; lang: string; continuous: boolean; interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ResultItem> }) => void) | null;
  onerror: (() => void) | null; onend: (() => void) | null;
  start(): void; stop(): void; abort(): void;
}
export interface RecognitionCtor {
  new(): Recognition;
  available?: (options: { langs: string[]; processLocally: true; quality: "dictation" }) => Promise<string>;
}
export type Status = "idle" | "checking" | "listening" | "stopping" | "unavailable" | "error";
export const DICTATION_LIMIT_MS=30000;
export function browserRecognition(): RecognitionCtor | undefined {
  if (typeof window==="undefined") return undefined;
  // Do not use a legacy prefixed implementation which may default to a remote service.
  return (window as unknown as { SpeechRecognition?: RecognitionCtor }).SpeechRecognition;
}
export function createLocalDictation(
  state: (status:Status, detail:string)=>void,
  draft: (text:string)=>void,
  getCtor=browserRecognition,
  clock: {set:(fn:()=>void,delay:number)=>ReturnType<typeof setTimeout>;clear:(id:ReturnType<typeof setTimeout>)=>void} = {
    set:(f,d)=>setTimeout(f,d),clear:id=>clearTimeout(id)
  }
) {
  let generation=0, current:Recognition|null=null,
    phase:Status="idle", timer:ReturnType<typeof setTimeout>|null=null, finalText="";
  const publish=(s:Status,detail:string)=>{phase=s;state(s,detail)};
  const clear=()=>{if(timer!==null)clock.clear(timer);timer=null};
  function detach(abort:boolean) {
    const recognition=current; current=null;
    if(!recognition)return;
    recognition.onend=null;recognition.onerror=null;recognition.onresult=null;
    if(abort)try{recognition.abort()}catch{}
  }
  function cancel(silent=false) {
    generation++; clear(); detach(true); finalText="";
    if(silent)phase="idle";else publish("idle","Dictation cancelled. Draft unchanged.");
  }
  function fail(status:Status,detail:string) {
    generation++;clear();detach(true);finalText="";publish(status,detail);
  }
  function finish(id:number) {
    if(id!==generation)return;
    generation++;clear();detach(false);
    const text=finalText.trim();finalText="";
    publish("idle",text?"Text added to your draft. Review it before sending.":"No final words recognized. You can try again.");
    if(text)draft(text);
  }
  function stop() {
    if(phase==="checking"){cancel();return;}
    if(phase!=="listening"||!current)return;
    const id=generation;clear();publish("stopping","Finalizing local transcript…");
    timer=clock.set(()=>{if(id!==generation)return;const r=current;finish(id);try{r?.abort()}catch{}},1000);
    try{current.stop()}catch{fail("error","Local recognition could not stop normally. Draft unchanged.")}
  }
  async function start() {
    if(phase==="checking"||phase==="listening"||phase==="stopping")return;
    const id=++generation;finalText="";
    const Ctor=getCtor();
    if(!Ctor||typeof Ctor.available!=="function"){fail("unavailable","On-device dictation is unavailable in this browser. Type instead.");return;}
    publish("checking","Checking the installed English (US) language pack…");
    timer=clock.set(()=>{if(id===generation)fail("unavailable","Local language check timed out. Type instead.")},5000);
    try {
      const supported=await Ctor.available({langs:["en-US"],processLocally:true,quality:"dictation"});
      if(id!==generation)return;
      clear();
      if(supported!=="available"){fail("unavailable","An installed English (US) on-device pack is required. No audio recorded. Type instead.");return;}
      const recognition=new Ctor();current=recognition;
      if(!("processLocally" in recognition)){fail("unavailable","This browser cannot require local processing. Type instead.");return;}
      recognition.processLocally=true;
      if(recognition.processLocally!==true){fail("unavailable","This browser did not enable local processing. Type instead.");return;}
      recognition.lang="en-US";recognition.continuous=true;recognition.interimResults=false;
      recognition.onresult=event=>{
        if(id!==generation)return;
        const parts:string[]=[];
        for(let i=0;i<event.results.length;i++) {
          const item=event.results[i];if(item?.isFinal&&item[0]?.transcript)parts.push(item[0].transcript.trim());
        }
        finalText=parts.join(" ").slice(0,4000);
      };
      recognition.onerror=()=>{if(id===generation)fail("error","Local dictation failed or microphone permission was denied. No transcript added.")};
      recognition.onend=()=>finish(id);
      publish("listening","Listening on this device for up to 30 seconds.");
      timer=clock.set(()=>{if(id===generation)stop()},DICTATION_LIMIT_MS);
      recognition.start();
    } catch {if(id===generation)fail("error","Local speech recognition could not start. Type instead.");}
  }
  return {start,stop,cancel};
}
