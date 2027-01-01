export function ownerBoundToken(owner: string | null, isCurrent: () => boolean, getToken: () => Promise<string | null | undefined>, sessionId?: string | null): Promise<string | null>;
export function verifiedConnectionKey(owner: string | null, sessionId?: string | null): [string, string | null, string, string | null];
export function ownerBoundRead<T>(owner: string | null, isCurrent: () => boolean, getToken: () => Promise<string | null | undefined>, read: (token?: string | null) => Promise<T>, signal?: AbortSignal, sessionId?: string | null): Promise<T>;
