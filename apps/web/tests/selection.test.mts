import assert from "node:assert/strict";
import { test } from "node:test";
import { selectSample } from "../src/selection.mts";

await test("only a single byte-exact sample can match", () => {
  const code = new TextEncoder().encode("sample");
  assert.equal(selectSample([], "sample"), "missing");
  assert.equal(selectSample([code, code], "sample"), "multiple");
  assert.equal(selectSample([code], "sample"), "match");
  assert.equal(selectSample([code], "samplE"), "other");
  assert.equal(selectSample([code], "sample "), "other");
});
