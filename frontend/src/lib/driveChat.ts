export type DriveChatIntent = "list" | "unsupported" | {kind: "search"; term: string};

export function classifyDriveChatIntent(question: string): DriveChatIntent | null {
  const original = question.trim().replace(/\s+/g, " ").replace(/^[?.!]+|[?.!]+$/g, "");
  let q = original.toLowerCase();
  const source = String.raw`(?:(?:my|our|your|the) )?(?:google )?drive`;
  const explicit = new RegExp(String.raw`\b(?:my|our|your) (?:google )?drive\b|\b(?:in|on|from) ${source}\b|\b(?:google )?drive files?\b`).test(q);
  const named = /\bgoogle drive\b/.test(q) && /\b(?:files?|folders?|documents?|pdfs?|spreadsheets?|reports?|list|search|read|find|show|browse|open|summari[sz]e|upload|download|delete|move)\b/.test(q);
  if (!explicit && !named) return null;
  q = q.replace(/^please /, "").replace(/,? please$/, "").trim();
  const listing = [
    String.raw`(?:list|show(?: me)?|display) (?:the |all )?(?:files? (?:in|on|from) ${source}|${source} files?)`,
    String.raw`(?:what|which) (?:are the )?files? (?:are )?(?:in|on|from) ${source}`,
    String.raw`(?:what|which) files? (?:do i have|are there) (?:in|on) ${source}`,
    String.raw`(?:what is|what's) (?:in|on) ${source}`,
  ];
  if (listing.some((pattern) => new RegExp(`^(?:${pattern})$`).test(q))) return "list";
  const request = original.replace(/^please /i, "").replace(/,? please$/i, "").trim();
  const search = [
    String.raw`(?:search|find|list|show(?: me)?) ${source} files? (?:named|matching|starting with) "([^"]+)"`,
    String.raw`(?:search|look) (?:in )?${source} for "([^"]+)"`,
    String.raw`(?:find|show(?: me)?) "([^"]+)" in ${source}`,
  ];
  for (const pattern of search) {
    const match = request.match(new RegExp(`^(?:${pattern})$`, "i"));
    if (!match) continue;
    const term = match[1].trim();
    if (Array.from(term).length <= 60 && /^[\p{L}\p{N}_ .,'()-]+$/u.test(term) && /[\p{L}\p{N}]/u.test(term)) {
      return {kind: "search", term};
    }
  }
  return "unsupported";
}

export function isDriveChatEnabled(enabledPlugins: readonly string[], consentOwner: string | null, currentUser: string | null): boolean {
  return Boolean(currentUser && consentOwner === currentUser && enabledPlugins.includes("gdrive"));
}

type DriveChatDependencies = {
  isEnabled: () => boolean;
  getToken: () => Promise<string | null>;
  listPlugins: (token: string) => Promise<Array<{id:string; connected:boolean; capabilities:string[]}>>;
  execute: (pluginId: string, action: string, params: Record<string, unknown>, token: string) => Promise<{plugin_id:string; action:string; success:boolean; items: Array<Record<string,unknown>>}>;
};

const OFF = "Google Drive is off for this chat. Open Plugins, connect Google Drive if necessary, enable it for chat, and resend your request. No Drive files or SQL were queried.";
const UNAVAILABLE = "Google Drive is not connected or its file-listing capability is unavailable. Open Plugins and check its connection, then retry. No Drive files or SQL were queried.";
const UNSUPPORTED = `This chat supports bounded Google Drive file-name listing and quoted name search, not file contents or mixed-source analysis. Ask “List my Google Drive files” or ‘Find Google Drive files named "Q4 budget"’, or attach the exact document for analysis. No Drive files or SQL were queried.`;
const FAILED = "Google Drive could not return file names. Check its connection and retry. No SQL was queried.";

export async function answerDriveChat(intent: DriveChatIntent, deps: DriveChatDependencies): Promise<string> {
  if (!deps.isEnabled()) return OFF;
  if (intent === "unsupported") return UNSUPPORTED;
  const term = typeof intent === "object" ? intent.term : "";
  try {
    const token = await deps.getToken();
    if (!token || !deps.isEnabled()) return deps.isEnabled() ? UNAVAILABLE : OFF;
    const catalog = await deps.listPlugins(token);
    const drive = catalog.find((plugin) => plugin.id === "gdrive");
    if (!deps.isEnabled()) return OFF;
    if (!drive?.connected || !Array.isArray(drive.capabilities) || !drive.capabilities.includes("search_files")) return UNAVAILABLE;
    const result = await deps.execute("gdrive", "search_files", { query: term, max_results: 5 }, token);
    if (!deps.isEnabled()) return "Google Drive was turned off while the request was running. Results are hidden. No SQL was queried.";
    if (!result?.success || result.plugin_id !== "gdrive" || result.action !== "search_files" || !Array.isArray(result.items)) return FAILED;
    const names = result.items.slice(0, 5).flatMap((item) => {
      const name = typeof item?.name === "string" ? item.name.trim().replace(/\s+/g, " ").slice(0, 160) : "";
      return name ? [name] : [];
    });
    if (term) {
      if (!names.length) return `Google Drive returned no displayable names with name prefix "${term}" in this bounded search. Other matching names may exist. No file contents or SQL were queried.`;
      return `Google Drive returned these file names with name prefix "${term}" (up to five, not a complete inventory):\n` + names.map((name,index) => `${index+1}. ${name}`).join("\n") + "\nOnly bounded file metadata was retrieved; no file contents or SQL were queried.";
    }
    if (!names.length) return "Google Drive returned no displayable file names in this bounded listing. This does not prove your whole Drive is empty. No file contents or SQL were queried.";
    return "Google Drive returned these file names (up to five, not a complete inventory):\n" + names.map((name,index) => `${index+1}. ${name}`).join("\n") + "\nOnly bounded file metadata was retrieved; no file contents or SQL were queried.";
  } catch {
    return FAILED;
  }
}
