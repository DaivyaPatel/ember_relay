// Synthetic matched trials with one monotonic observer and separate ledgers.
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { setTimeout as sleep } from "node:timers/promises";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { chromium } from "playwright-core";
import assert from "node:assert/strict";
import { readBarcodes, prepareZXingModule } from "zxing-wasm/reader";
import QRCode from "qrcode";
const quick = process.argv.includes("--check");
const clock = () => performance.now() / 1000;
const factor = quick ? 0.03 : 1;
const dir = ".runtime";
await mkdir(dir, { recursive: true });
prepareZXingModule({
  overrides: {
    wasmBinary: new Uint8Array(
      await readFile("node_modules/zxing-wasm/dist/reader/zxing_reader.wasm"),
    ).buffer,
  },
});
const browser = await chromium.launch({ channel: "chrome", headless: true });
const proc = spawn(
  process.env.TRIAL_PYTHON || "python",
  ["tests/outage_service.py"],
  { stdio: ["pipe", "pipe", "inherit"] },
);
const lines = createInterface({ input: proc.stdout })[Symbol.asyncIterator]();
async function ask(op, index = 0, code = "") {
  proc.stdin.write(JSON.stringify({ op, index, code }) + "\n");
  const next = await lines.next();
  if (next.done) throw new Error("Trial service stopped");
  return JSON.parse(next.value);
}
const rows = Array.from({ length: 11 }, (_, i) => ({
  id: i + 1,
  pair: i === 10 ? null : Math.floor(i / 2) + 1,
  condition:
    i === 10
      ? "Both links down"
      : [0, 3].includes(i % 4)
        ? "Synthetic desk-only"
        : "Synthetic phone relay",
  phone: i !== 10,
  cut: null,
  S: null,
  F: null,
  R: null,
  restored: null,
  attempts: [],
  deviations: [],
  final: null,
}));
const out =
  dir + (quick ? "/outage-check.json" : "/outage-" + Date.now() + ".json");
const save = () => writeFile(out, JSON.stringify(rows, null, 2) + "\n");
const guard = setTimeout(() => {
  proc.kill();
  process.exit(1);
}, 300000);
try {
  const page = await browser.newPage({
    viewport: { width: 1050, height: 6500 },
  });
  let snapshot = await ask("status");
  assert.equal(new Set(snapshot.map((r) => r.ref)).size, 11);
  for (const [i, r] of snapshot.entries()) {
    assert.equal(r.state, "ISSUED");
    rows[i].ref = r.ref;
  }
  await page.route("**/*", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/" || path === "/shift.js")
      return route.fulfill({
        path: "apps/web/dist/staff" + (path === "/" ? "/index.html" : path),
      });
    if (path === "/session")
      return route.fulfill({ json: { site: "DEMO7", shift: "simulation" } });
    if (path === "/timeline") return route.fulfill({ json: snapshot });
    return route.abort();
  });
  await page.goto("https://example.test");
  await page.locator("select").selectOption("control");
  await page.locator("input[type=password]").fill("synthetic");
  await page.locator("form button").click();
  await page.getByText("Awaiting receipt", { exact: true }).nth(10).waitFor();
  const expected = new Set();
  async function poll() {
    snapshot = await ask("status");
    for (const r of snapshot) if (r.state === "ARRIVED") expected.add(r.ref);
    await page.getByRole("button", { name: "Refresh", exact: true }).click();
    await page.waitForFunction(
      (n) =>
        document.querySelectorAll(".events").length === 11 &&
        Array.from(document.querySelectorAll("section h2")).filter(
          (h) => h.textContent === "Cloud confirmed transfer",
        ).length === n,
      expected.size,
      { timeout: 3000 },
    );
    const seen = await page.evaluate(() =>
      Array.from(document.querySelectorAll("section"))
        .filter(
          (s) =>
            s.querySelector("h2")?.textContent === "Cloud confirmed transfer" &&
            s.checkVisibility(),
        )
        .map((s) => s.querySelector("small").textContent),
    );
    const observed = clock();
    for (const r of rows)
      if (seen.some((text) => text.endsWith(r.ref))) {
        assert.ok(
          expected.has(r.ref) && r.S !== null,
          "False or unrelated confirmation",
        );
        if (r.F === null && observed - r.cut <= 180 * factor)
          r.F = observed - r.cut;
      }
  }
  const cues = [];
  const add = (at, fn) => cues.push({ at: at * factor, fn });
  for (const [i, r] of rows.entries()) {
    const start = i * 3;
    add(start, async () => {
      r.cut = clock();
      r.start = r.cut - zero;
      await ask(r.phone ? "cut" : "both", i);
    });
    add(start + 30, async () => {
      const receipt = await ask("commit", i);
      r.S = clock() - r.cut;
      if (Math.abs(r.S - 30 * factor) > 1) r.deviations.push("commit cue");
      if (r.condition === "Synthetic phone relay") {
        const png = await QRCode.toBuffer(receipt, { scale: 8, margin: 5 });
        const [scan] = await readBarcodes(png, { formats: ["QRCode"] });
        assert.ok(scan?.text === receipt, "Generated receipt unreadable");
        r.attempts.push(["phone", clock() - r.cut]);
        r.phoneAck = await ask("relay", i, scan.text);
      }
    });
    for (const t of [120, 130, 140])
      add(start + t, async () => {
        if (r.restored !== null) return;
        if (r.R === null) r.R = clock() - r.cut;
        if (Math.abs(r.R - 120 * factor) > 1) r.deviations.push("restore cue");
        r.attempts.push(["desk", clock() - r.cut]);
        const ack = await ask("restore", i);
        if (ack !== null) {
          r.restored = clock() - r.cut;
          if (r.phoneAck !== undefined) assert.equal(ack, r.phoneAck);
        }
      });
    add(start + 180, async () => {
      r.final = await ask("inspect", i);
      assert.equal(r.final.visits, 1);
      if (r.F !== null) assert.ok(r.final.arrival);
      console.log("Run", r.id, r.condition, "complete");
    });
  }
  for (let t = 1; t <= 209; t += quick ? 20 : 2) add(t, poll);
  const startCheck = clock();
  await sleep(250);
  const observed = clock() - startCheck;
  assert.ok(Math.abs(observed - 0.25) < 0.1);
  console.log("Observer calibration", observed);
  const zero = clock();
  console.log(
    "Starting",
    quick ? "fixture check" : "real-time simulation",
    out,
  );
  for (const { at, fn } of cues.sort((a, b) => a.at - b.at)) {
    await sleep(Math.max(0, (zero + at - clock()) * 1000));
    await fn();
    await save();
  }
} finally {
  await save();
  clearTimeout(guard);
  proc.stdin.end();
  const cleanup = setTimeout(() => proc.kill(), 5000);
  cleanup.unref();
  await browser.close();
}
