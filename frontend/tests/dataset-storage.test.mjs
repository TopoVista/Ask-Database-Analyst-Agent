import test from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
import { readFileSync } from "node:fs";
const text = readFileSync(new URL("../src/lib/datasetStorage.ts", import.meta.url), "utf8");
const js = ts.transpileModule(text, { compilerOptions: { module: ts.ModuleKind.ES2022 } }).outputText;
const { datasetStorageNotice } = await import("data:text/javascript;base64," + Buffer.from(js).toString("base64"));

test("dataset storage statuses make only confirmed claims", () => {
  assert.equal(datasetStorageNotice("database_backed").tone, "database");
  assert.match(datasetStorageNotice("database_backed").detail, /Server reports/);
  assert.equal(datasetStorageNotice("local_only").tone, "warning");
  assert.match(datasetStorageNotice("local_only").detail, /restart.*original file/);
  for (const unknown of [undefined, null, true, "durable", "DATABASE_BACKED", "", {}]) {
    assert.equal(datasetStorageNotice(unknown).tone, "unknown");
    assert.match(datasetStorageNotice(unknown).detail, /unconfirmed/);
  }
});
