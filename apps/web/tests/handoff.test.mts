import { test } from "node:test";
import { translate, type Key } from "../src/words.mts";

import assert from "node:assert/strict";
import {
  merge,
  overdue,
  requestId,
  receiptMatches,
  acknowledged,
  backoff,
  type Visit,
} from "../src/handoff.mts";
await test("missing wording stays visible and both delivery states are distinct", () => {
  assert.equal(translate("missingLabel" as Key, true), "missingLabel");
  for (const hi of [false, true]) {
    assert.notEqual(translate("confirmed", hi), translate("pending", hi));
  }
});
await test("claim retry keeps the same scoped UUID through reload", () => {
  const map = new Map<string, string>();
  const storage = {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => {
      map.set(k, v);
    },
  };
  const id = requestId("one", storage);
  assert.equal(requestId("one", storage), id);
  assert.notEqual(requestId("two", storage), id);
});
await test("context alone never establishes a cloud arrival", () => {
  const ctx = { site: "DEMO7", shift: "test", ticket: "synthetic" };
  const code =
    btoa(JSON.stringify(["A1", "DEMO7", "test", "R1", "synthetic"])).replaceAll(
      "=",
      "",
    ) + ".example";
  assert.ok(receiptMatches(code, ctx));
  assert.ok(!receiptMatches(code, { ...ctx, shift: "other" }));
  assert.ok(!receiptMatches("bad", ctx));
  const ack = { ...ctx, slot: "R1", state: "ARRIVED", arrivedAt: 45 };
  assert.ok(acknowledged(ack, ctx));
  for (const field of Object.keys(ack))
    assert.ok(!acknowledged({ ...ack, [field]: "wrong" }, ctx));
});
await test("arrival is monotonic, oldest unresolved comes first and polling is capped", () => {
  const initial: Visit = {
    ref: "one",
    team: "A",
    state: "ISSUED",
    created: 50,
    issued: 60,
    arrived: null,
    lastContact: 30,
    checked: 350,
    fresh: false,
  };
  const final: Visit = {
    ...initial,
    state: "ARRIVED",
    arrived: 360,
    checked: 361,
  };
  const next = { ...initial, ref: "other", created: 100 };
  assert.equal(overdue(initial, 5), true);
  assert.equal(overdue(initial, 6), false);
  assert.equal(overdue(final, 5), false);
  assert.deepEqual(merge([next], [initial]), [initial, next]);
  assert.deepEqual(merge([final], [initial, next]), [next, final]);
  assert.deepEqual(merge([final], [{ ...initial, checked: 400 }]), [final]);
  assert.equal(backoff(100), 60000);
});
