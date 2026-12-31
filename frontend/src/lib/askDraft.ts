// One ephemeral, owner-bound draft for navigation to the existing analyst.
// No persistence, query string, or external request.
let pending: {owner:string; text:string}|null=null;
export function setAskDraft(owner:string,text:string){pending={owner,text:text.slice(0,1000)}}
export function consumeAskDraft(owner:string){const draft=pending;pending=null;return draft?.owner===owner?draft.text:null}