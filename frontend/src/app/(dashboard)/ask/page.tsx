import {ChatInterface} from "@/components/chat/ChatInterface";
import {knownTask} from "@/lib/askIntent.mjs";
export default function AskPage({searchParams}:{searchParams:{intent?:string}}){
 return <ChatInterface initialTask={knownTask(searchParams.intent)?searchParams.intent:undefined}/>;
}