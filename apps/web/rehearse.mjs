import { keyboard } from "./keyboard.mjs";
// Drive the real desk over loopback. Dispatch and the return phone are local substitutes.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdir, readFile } from "node:fs/promises";
import { createInterface } from "node:readline";
import { chromium } from "playwright-core";
import { prepareZXingModule, readBarcodes } from "zxing-wasm/reader";
await mkdir(".runtime", { recursive: true });
prepareZXingModule({
  overrides: {
    wasmBinary: new Uint8Array(
      await readFile("node_modules/zxing-wasm/dist/reader/zxing_reader.wasm"),
    ).buffer,
  },
});
const browser = await chromium.launch({
  channel: "chrome",
  headless: true,
  args: ["--host-resolver-rules=MAP localhost 127.0.0.1"],
});
const child = spawn(
  process.env.TRIAL_PYTHON || "python",
  ["tests/desk_rehearsal.py"],
  { stdio: ["pipe", "pipe", "inherit"] },
);
const ended = once(child, "close");
const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
async function ask(op, code = "") {
  if (op) child.stdin.write(JSON.stringify({ op, code }) + "\n");
  const result = await lines.next();
  if (result.done) throw new Error("Desk fixture stopped");
  return JSON.parse(result.value);
}
const frames = [];
try {
  const { secret, code, ref } = await ask();
  assert.match(ref, /^[0-9a-f]{12}$/);
  const page = await browser.newPage({
    viewport: { width: 1080, height: 980 },
    serviceWorkers: "block",
    permissions: [],
  });
  page.setDefaultTimeout(8000);
  const origin = "http://localhost:8765";
  const errors = [],
    paths = new Set();
  page.on("pageerror", () => errors.push("script error"));
  page.on("dialog", (dialog) => dialog.accept());
  await page.route("**/*", (route) => {
    const u = new URL(route.request().url());
    if (
      u.origin !== origin ||
      u.search ||
      !/^\/(shift\.js|desk\/(availability|preview|confirm|walk-in))?$/.test(
        u.pathname,
      )
    ) {
      errors.push("unexpected request");
      return route.abort();
    }
    paths.add(u.pathname);
    return route.continue();
  });
  await page.goto(origin);
  const key = (k) => page.keyboard.press(k);
  const button = (name) => page.getByRole("button", { name, exact: true });
  const { activate, tabTo } = keyboard(page);
  const see = (text) =>
    page.getByText(text, { exact: false }).first().waitFor();
  async function frame(
    title,
    description,
    slots,
    state,
    delivery,
    op = "inspect",
    value = "",
  ) {
    const snapshot = await ask(op, value);
    assert.equal(snapshot.status.ref, ref);
    assert.equal(snapshot.status.state, state);
    assert.equal(snapshot.online, op === "restore");
    assert.deepEqual(snapshot.slots, slots);
    assert.equal(snapshot.delivery, delivery);
    if (op === "restore")
      await page
        .getByText("Cloud confirmed transfer", { exact: false })
        .first()
        .waitFor({ timeout: 20000 });
    if (process.argv.includes("--draft")) {
      assert.equal(
        await page.locator("textarea,input[type=password]").count(),
        0,
      );
      const image = await page
        .locator("main")
        .screenshot({ mask: [page.locator(".qr")], maskColor: "#334956" });
      frames.push({
        title,
        description,
        ref,
        slots,
        state,
        delivery,
        online: snapshot.online,
        image: image.toString("base64"),
      });
    }
  }
  await tabTo(page.locator("input[type=password]"));
  await page.keyboard.insertText(secret);
  await key("Enter");
  await activate(button("Record local job"));
  await see("W1 already recorded");
  async function paste() {
    await activate(page.locator("summary"));
    await tabTo(page.locator("textarea"));
    await page.keyboard.insertText(code);
    await activate(button("Check code"));
  }
  await paste();
  await see("Preview only");
  await frame(
    "One slot stays held",
    "W1 records a local job. The signed acquisition permit is still only a preview.",
    ["W1"],
    "ISSUED",
    "none",
  );
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setDeviceMetricsOverride", {
    width: 320,
    height: 400,
    deviceScaleFactor: 2,
    mobile: false,
  });
  assert.ok(
    await page.evaluate(
      () =>
        devicePixelRatio === 2 &&
        innerWidth === 320 &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
    "overflow at 320 CSS pixels",
  );
  await activate(button("Confirm transfer"));
  await cdp.send("Emulation.clearDeviceMetricsOverride");
  const qr = page.locator(".qr");
  await qr.waitFor();
  await see("Delivery pending");
  const original = await qr.getAttribute("src");
  await frame(
    "The desk records the arrival",
    "The operator confirms R1. SQLite stores the job and receipt together.",
    ["R1", "W1"],
    "ISSUED",
    "pending",
  );
  await activate(button("Hide receipt"));
  await paste();
  await see("Already recorded");
  await frame(
    "The same pass returns",
    "A duplicate offers the original receipt. It cannot create a second job.",
    ["R1", "W1"],
    "ISSUED",
    "pending",
  );
  await activate(button("Show original receipt"));
  await qr.waitFor();
  assert.ok((await qr.getAttribute("src")) === original, "receipt changed");
  const [scan] = await readBarcodes(
    new Blob([Buffer.from(original.split(",")[1], "base64")], {
      type: "image/png",
    }),
  );
  assert.ok(scan?.text);
  await frame(
    "A second route to control",
    "Software decodes the receipt image. The simulated desk link is still down.",
    ["R1", "W1"],
    "ISSUED",
    "pending",
  );
  await frame(
    "Control has the receipt",
    "The simulated phone relays it. Control confirms while the desk still says pending.",
    ["R1", "W1"],
    "ARRIVED",
    "pending",
    "relay",
    scan.text,
  );
  await frame(
    "One arrival after reconnect",
    "The original receipt reconciles. Both paths refer to the same arrival.",
    ["R1", "W1"],
    "ARRIVED",
    "confirmed",
    "restore",
  );
  await activate(button("Sign out"));
  await page.locator("input[type=password]").waitFor();
  assert.equal(await qr.count(), 0);
  assert.deepEqual(errors, []);
  assert.ok(paths.has("/shift.js"));
  console.log(
    "Keyboard handoff passed with only loopback requests",
    Array.from(paths),
  );
} finally {
  child.stdin.end();
  try {
    assert.equal((await ended)[0], 0);
    if (frames.length === 6)
      await (await import("./draft.mjs")).render(browser, frames);
  } finally {
    await browser.close();
  }
}
