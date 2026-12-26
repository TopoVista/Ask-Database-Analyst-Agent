import { parse,optimize,baseline,exportPlan } from "./engine";
self.onmessage=(event:MessageEvent<{request:number;csv:Parameters<typeof parse>[0]}>)=>{
 const {request,csv}=event.data;
 try{const input=parse(csv),plan=optimize(input),comparison=baseline(input);self.postMessage({request,ok:true,input,plan,comparison,download:exportPlan(input,plan)})}
 catch(e){self.postMessage({request,ok:false,error:e instanceof Error?e.message:"Planning failed."})}
};
