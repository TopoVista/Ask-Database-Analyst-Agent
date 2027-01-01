import type {ReplayOptions} from "./api";
export type TaskId="replay"|"watch"|"diff"|"analysis"|"monthly"|"contract";
export interface Choice {source:string;oldVersion:string;newVersion:string;metric:string;oldDefinition:string;newDefinition:string}
export const TASKS: {id:TaskId;label:string;prompt:string;description:string}[];
export function matchTask(question:unknown):TaskId[];
export function knownTask(value:unknown):value is TaskId;
export function replayReady(options:ReplayOptions|undefined,choice:Choice):boolean;