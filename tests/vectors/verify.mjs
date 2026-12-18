import assert from "node:assert/strict";
import { createPublicKey, verify } from "node:crypto";
import { readFileSync } from "node:fs";

const { messages } = JSON.parse(
  readFileSync(
    process.argv[2] ?? new URL("handoff.json", import.meta.url),
    "utf8",
  ),
);
const key = (entry) =>
  createPublicKey({
    key: Buffer.from(entry.spki, "base64url"),
    type: "spki",
    format: "der",
  });

const identities = {};
for (const [kind, other] of [
  ["P1", "A1"],
  ["A1", "P1"],
]) {
  const entry = messages[kind];
  const signer = key(entry);
  assert.equal(signer.asymmetricKeyDetails.namedCurve, "prime256v1");
  identities[kind] = (entry.tokens ?? [entry.token]).map((token) => {
    const parts = token.split(".");
    assert.equal(parts.length, 2);
    const [body, signature] = parts.map((part) =>
      Buffer.from(part, "base64url"),
    );
    assert.ok(verify("sha256", body, signer, signature));
    assert.ok(!verify("sha256", body, key(messages[other]), signature));
    const fields = JSON.parse(body.toString("utf8"));
    assert.equal(fields.length, 5);
    assert.equal(fields[0], kind);
    body[1] ^= 1;
    assert.ok(!verify("sha256", body, signer, signature));
    return fields.slice(1);
  });
}
if (process.argv[2]) process.stdout.write(JSON.stringify(identities));
