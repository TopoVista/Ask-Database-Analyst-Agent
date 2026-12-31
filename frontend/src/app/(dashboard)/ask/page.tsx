import {AskWorkspace} from "@/components/chat/AskWorkspace";
import {knownTask} from "@/lib/askIntent.mjs";
export default function AskPage({searchParams}:{searchParams:{intent?:string}}){
 return <AskWorkspace initialTask={knownTask(searchParams.intent)?searchParams.intent:undefined}/>;
}