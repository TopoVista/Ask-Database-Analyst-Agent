// Client-side freshness fence, not authorization. The API verifies the signed
// Clerk token and authorizes each resource; this only rejects stale identities.
const sessionMismatch = () => new Error("Your account session changed or could not be verified. Sign in again.");
function tokenMatches(token, owner, sessionId) {
  // Explicit development fixture only. Never admitted in production.
  if (process.env.NODE_ENV === "development" && process.env.NEXT_PUBLIC_LOCAL_DEMO === "true"
    && owner === "dev-user" && process.env.NEXT_PUBLIC_LOCAL_DEMO_AUTH_FIXTURE === "true"
    && token === "synthetic-local-browser-fixture") return true;
  try {
    if (typeof token !== "string") return false;
    const parts = token.split(".");
    if (parts.length !== 3 || !parts[0] || !parts[1] || !parts[2]) return false;
    const payload = new TextDecoder().decode(Uint8Array.from(atob(parts[1].replace(/-/g, "+").replace(/_/g, "/")), char => char.charCodeAt(0)));
    const claims = JSON.parse(payload);
    return claims.sub === owner && (!sessionId || claims.sid === sessionId);
  } catch { return false; }
}
export async function ownerBoundToken(owner, isCurrent, getToken, sessionId = null) {
  if (!owner || !isCurrent()) return null;
  const token = await getToken();
  if (!isCurrent()) return null;
  if (!tokenMatches(token, owner, sessionId)) throw sessionMismatch();
  return isCurrent() ? token : null;
}

// Separate verified connection cache from legacy consumers that still use a
// two-part key. A different session of the same user must re-verify.
export const verifiedConnectionKey = (owner, sessionId = null) => ["connections", owner, "verified", sessionId];
export async function ownerBoundRead(owner, isCurrent, getToken, read, signal, sessionId = null) {
  const current = () => Boolean(owner) && !signal?.aborted && isCurrent();
  const stale = () => new DOMException("Account or read scope changed.", "AbortError");
  if (!current()) throw stale();
  const token = await getToken();
  if (!current()) throw stale();
  // Explicit local-only demo without real Clerk; read-only fallback for
  // existing loopback fixtures. Mutations always require a matching token.
  const localRead = process.env.NODE_ENV === "development" && process.env.NEXT_PUBLIC_LOCAL_DEMO === "true"
    && owner === "dev-user" && !sessionId && token === null;
  if (!localRead && !tokenMatches(token, owner, sessionId)) throw sessionMismatch();
  if (!current()) throw stale();
  const result = await read(token);
  if (!current()) throw stale();
  return result;
}
