import assert from "node:assert/strict";
import { test } from "node:test";
import ts from "typescript";

const project = ts.getParsedCommandLineOfConfigFile(
  "tsconfig.json",
  {},
  {
    ...ts.sys,
    onUnRecoverableConfigFileDiagnostic: (diagnostic) => {
      throw new Error(
        ts.flattenDiagnosticMessageText(diagnostic.messageText, "\n"),
      );
    },
  },
);

await test("browser checks require explicit handling of absent values", () => {
  assert.ok(project);
  assert.equal(project.options.strict, true);
  assert.equal(project.options.noUncheckedIndexedAccess, true);
  assert.equal(project.options.exactOptionalPropertyTypes, true);
});

await test("checks include test sources without emitting JavaScript", () => {
  assert.ok(project);
  assert.deepEqual(project.errors, []);
  assert.ok(
    project.fileNames.some((path) => path.endsWith("/toolchain.test.mts")),
  );
  assert.equal(project.options.noEmit, true);
});
