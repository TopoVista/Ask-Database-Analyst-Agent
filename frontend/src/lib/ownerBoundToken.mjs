// Client-side freshness fence, not an authorization decision. The API still
// verifies the signed Clerk token and authorizes the selected resource.
export async function ownerBoundToken(owner, isCurrent, getToken) {
  if (!owner || !isCurrent()) return null;
  const token = await getToken();
  if (!isCurrent()) return null;
  // Explicit development browser/loopback fixture only. Never enabled in production.
  if (process.env.NODE_ENV === "development" && process.env.NEXT_PUBLIC_LOCAL_DEMO === "true" && owner === "dev-user"
      && process.env.NEXT_PUBLIC_LOCAL_DEMO_AUTH_FIXTURE === "true" && token === "synthetic-local-browser-fixture") return token;
  try {
    if (typeof token !== "string") throw new Error();
    const parts = token.split(".");
    if (parts.length !== 3 || !parts[0] || !parts[1] || !parts[2]) throw new Error();
    const payload = new TextDecoder().decode(Uint8Array.from(atob(parts[1].replace(/-/g, "+").replace(/_/g, "/")), char => char.charCodeAt(0)));
    if (JSON.parse(payload).sub !== owner) throw new Error();
  } catch {
    throw new Error("Your account session changed or could not be verified. Sign in again.");
  }
  return isCurrent() ? token : null;
}
