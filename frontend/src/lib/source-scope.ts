// An immutable mount generation. Closing a scope invalidates all work that
// started there, including asynchronous token fetches and late responses.
export function createSourceScopeFence() {
  let generation = 0;
  let active = true;
  return {
    open() { if (!active) { active = true; generation += 1; } },
    close() { active = false; generation += 1; },
    ticket() {
      if (!active) throw new Error("Source workspace changed");
      return generation;
    },
    current(ticket: number) { return active && ticket === generation; },
    assert(ticket: number) {
      if (!active || ticket !== generation) throw new Error("Source workspace changed");
    },
    async run<T>(ticket: number, work: () => Promise<T>): Promise<T> {
      if (!active || ticket !== generation) throw new Error("Source workspace changed");
      const result = await work();
      if (!active || ticket !== generation) throw new Error("Source workspace changed");
      return result;
    },
  };
}
export function sourceScopeKey(userId: string, workspaceId: string) {
  return JSON.stringify([userId, workspaceId]);
}
