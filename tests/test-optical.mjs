import { spawn, execFileSync } from "node:child_process";
import { readFile, mkdir } from "node:fs/promises";
import { createInterface } from "node:readline";
import assert from "node:assert/strict";
import { chromium } from "playwright-core";
import { prepareZXingModule, readBarcodes } from "zxing-wasm/reader";
import { resolve } from "node:path";
await mkdir(".runtime", { recursive: true });
const child = spawn(
  process.env.TRIAL_PYTHON || "python",
  ["tests/optical_fixture.py"],
  {
    stdio: ["pipe", "pipe", "inherit"],
    env: {
      ...process.env,
      PYTHONIOENCODING: "utf-8",
      PYTHONPATH: resolve("dist/ember.pyz"),
    },
  },
);
const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
const next = async () => {
  const line = await lines.next();
  if (line.done) throw Error("Fixture stopped");
  return line.value;
};
let browser;
try {
  const { ref, token } = JSON.parse(await next());
  const width = Number((await next()).split(" ")[1]);
  const grid = [];
  for (let line = await next(); line !== "ENDQR"; line = await next()) {
    const cells = Array.from(line.replaceAll(/\u001b\[[0-9;]*m/g, ""), (c) =>
      " ▄▀█".indexOf(c),
    );
    assert.equal(cells.length, width);
    grid.push(
      cells.map((x) => x >> 1),
      cells.map((x) => x & 1),
    );
  }
  assert.match(await next(), /listening/);
  prepareZXingModule({
    overrides: {
      wasmBinary: new Uint8Array(
        await readFile("node_modules/zxing-wasm/dist/reader/zxing_reader.wasm"),
      ).buffer,
    },
  });
  browser = await chromium.launch({ channel: "chrome", headless: true });
  const page = await browser.newPage({ viewport: { width: 360, height: 800 } });
  page.setDefaultTimeout(6000);
  const cases = execFileSync(
    process.env.TRIAL_PYTHON || "python",
    ["tests/qr_cases.py"],
    {
      encoding: "utf8",
      env: { ...process.env, PYTHONPATH: resolve("dist/ember.pyz") },
    },
  )
    .trim()
    .split("\n")
    .map((line) => JSON.parse(line));
  const render = (grid, width, scale) =>
    page.evaluate(
      ({ grid, width, scale }) => {
        const c = document.createElement("canvas");
        c.width = c.height = width * scale;
        const ctx = c.getContext("2d");
        grid.forEach((row, y) =>
          row.forEach((v, x) => {
            ctx.fillStyle = v ? "black" : "white";
            ctx.fillRect(x * scale, y * scale, scale, scale);
          }),
        );
        return c.toDataURL().split(",")[1];
      },
      { grid, width, scale },
    );
  for (const scale of [3, 5, 8]) {
    let ok = 0;
    for (const [url, modules] of cases) {
      const image = await render(modules, modules.length, scale);
      const [decoded] = await readBarcodes(Buffer.from(image, "base64"), {
        formats: ["QRCode"],
      });
      if (decoded?.text === url) ok++;
    }
    console.log(scale, "pixels/module", ok, "/", cases.length);
    assert.equal(ok, 8);
  }
  const png = await render(grid, width, 6);
  const [code] = await readBarcodes(Buffer.from(png, "base64"), {
    formats: ["QRCode"],
  });
  assert.equal(code.text, "http://127.0.0.1:18787/#" + token);
  const urls = [];
  page.on("request", (r) => urls.push(r.url()));
  await page.goto(code.text);
  await page.getByText("Frame on phone").waitFor();
  await page.context().setOffline(true);
  await page.locator("button").click();
  await page.getByText("Delivery unknown").waitFor();
  await page.context().setOffline(false);
  await page.locator("button").click();
  await page.getByText("Frame delivered").waitFor();
  assert.equal(await page.locator("#ref").textContent(), ref);
  assert.equal(await page.locator("#count").textContent(), "8");
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({ path: ".runtime/optical-preview.png" });
  await page.locator("button").click();
  await page.getByText("Already delivered").waitFor();
  assert.equal(await page.locator("#ref").textContent(), ref);
  assert.ok(urls.every((u) => !u.includes(token)));
  console.log(
    "QR decoded, offline retry stored, replay acknowledged, mobile layout fits",
  );
} finally {
  child.stdin.end();
  await browser?.close();
}
