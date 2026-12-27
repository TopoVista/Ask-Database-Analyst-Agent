import test from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
function load(path, imports = {}) {
  const code = ts.transpileModule(readFileSync(new URL(path, import.meta.url), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const exports = {};
  new Function("exports", "require", code)(exports, (specifier) => imports[specifier] ?? require(specifier));
  return exports;
}
const helpers = load("../src/lib/sessionResume.ts");
const { useChatStore } = load("../src/stores/chatStore.ts", { "@/lib/sessionResume": helpers });
const store = () => useChatStore.getState();
const owner = "clerk-alice";
const session = { id: "s1", user_id: "db-alice", connection_id: "db1", project_id: "p1" };
const row = { id: "r1", session_id: "s1", user_id: "db-alice", user_question: "Saved question", final_insight: "Saved answer", created_at: "2026-12-27T00:00:00Z" };

test("history mapping ignores foreign rows and duplicate history IDs and does not expose raw errors", () => {
  const failed = { ...row, id: "r2", error: "private backend exception" };
  const messages = helpers.resumeTranscript(owner, session, [row, row, failed,
    { ...row, id: "foreign", user_id: "db-bob" },
    { ...row, id: "other", session_id: "s2" }]);
  assert.equal(messages.length, 4);
  assert.ok(messages.every((m) => m.scopeOwnerId === owner && m.plainText));
  assert.doesNotMatch(JSON.stringify(messages), /private backend exception|foreign|other/);
  assert.match(JSON.stringify(messages), /Saved answer/);
});

test("resume pins the exact source and project, clears connectors, and blocks stale owner requests", () => {
  store().syncOwner(owner);
  store().setActiveConnection("old-source");
  store().setDriveChatEnabled(owner, true);
  store().togglePlugin("gmail");
  assert.equal(store().resumeSession(owner, session, [row], true), true);
  assert.equal(store().currentSessionId, session.id);
  assert.equal(store().activeProjectId, "p1");
  assert.equal(store().pinnedConnectionId, "db1");
  assert.deepEqual(store().enabledPlugins, []);
  assert.equal(store().driveChatOwnerId, null);
  store().setActiveConnection("other-source");
  assert.equal(store().activeConnectionId, "db1");
  store().syncOwner("clerk-bob");
  assert.equal(store().activeConnectionId, null);
  assert.equal(store().pinnedConnectionId, null);
  assert.equal(store().activeProjectId, null);
  assert.deepEqual(store().messages, []);
  assert.equal(store().resumeSession(owner, session, [row], true), false);
});

test("unavailable resumed source neither falls back nor silently reactivates; new chat unpins", () => {
  store().syncOwner(owner);
  assert.equal(store().resumeSession(owner, session, [row], false), true);
  assert.equal(store().activeConnectionId, null);
  store().setActiveConnection("other-source");
  store().setActiveConnection("db1");
  assert.equal(store().activeConnectionId, null);
  store().newSession();
  assert.equal(store().pinnedConnectionId, null);
  assert.notEqual(store().currentSessionId, session.id);
  store().setActiveConnection("other-source");
  assert.equal(store().activeConnectionId, "other-source");
});

test("resume response must match backend session owner, project and DB binding", () => {
  assert.equal(helpers.resumeScopeMatches(session, { ...session }), true);
  for (const key of ["id", "user_id", "connection_id", "project_id"]) {
    assert.equal(helpers.resumeScopeMatches(session, { ...session, [key]: "other" }), false);
  }
});
