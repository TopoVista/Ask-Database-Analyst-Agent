export function ownerBoundToken(owner: string | null, isCurrent: () => boolean, getToken: () => Promise<string | null | undefined>): Promise<string | null>;
