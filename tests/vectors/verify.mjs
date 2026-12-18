import assert from "node:assert/strict";
import { createPublicKey, verify } from "node:crypto";
import { readFileSync } from "node:fs";

const { messages } = JSON.parse(
  readFileSync(new URL("handoff.json", import.meta.url), "utf8"),
);
const key = (entry) =>
  createPublicKey({
    key: Buffer.from(entry.spki, "base64url"),
    type: "spki",
    format: "der",
  });

for (const [kind, other] of [
  ["P1", "A1"],
  ["A1", "P1"],
]) {
  const entry = messages[kind];
  const [body, signature] = entry.token
    .split(".")
    .map((part) => Buffer.from(part, "base64url"));
  const signer = key(entry);
  assert.equal(signer.asymmetricKeyDetails.namedCurve, "prime256v1");
  assert.ok(verify("sha256", body, signer, signature));
  assert.ok(!verify("sha256", body, key(messages[other]), signature));
  body[1] ^= 1;
  assert.ok(!verify("sha256", body, signer, signature));
}
