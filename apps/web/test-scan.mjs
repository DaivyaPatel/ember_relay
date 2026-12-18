import { chromium } from "playwright-core";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const page = await browser.newPage({ offline: true, permissions: [] });
  const errors = [];
  page.setDefaultTimeout(8000);
  const requests = [];
  page.on("request", (r) => {
    if (/^https?:/.test(r.url())) requests.push(r.url());
  });
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(pathToFileURL(resolve("apps/web/dist/scan.html")).href);
  assert.equal(await page.title(), "Ember Relay | Optical test");
  await page.getByText("Ember Relay", { exact: true }).waitFor();
  const status = page.locator("output");
  await page.locator("#camera").click();
  await page.getByText("Camera unavailable", { exact: false }).waitFor();
  assert.equal(await page.evaluate(() => navigator.onLine), false);
  assert.equal(await page.locator("#recovery").getAttribute("open"), "");
  await page.getByText("request manual review", { exact: false }).waitFor();
  await page
    .locator("#photo")
    .setInputFiles(resolve("apps/web/dist/sample-pass.png"));
  await page.getByText("Pass matched", { exact: false }).waitFor();
  assert.equal(await page.evaluate(() => navigator.onLine), false);
  assert.equal(await page.locator("#recovery").getAttribute("open"), null);
  console.log("Offline laptop recovered using saved pass with camera blocked");
  const receipt = await page.locator("#code").getAttribute("src");
  await page.locator("#phone").click();
  const pass = await page.locator("#code").getAttribute("src");
  async function send(buffer, expected) {
    await page
      .locator("#photo")
      .setInputFiles({ name: "input.png", mimeType: "image/png", buffer });
    await page.waitForFunction(
      (text) => document.querySelector("output").textContent.startsWith(text),
      expected,
    );
    console.log(await status.innerText());
  }
  const png = (data) => Buffer.from(data.split(",")[1], "base64");
  await send(Buffer.from("broken image"), "Could not read");
  assert.equal(await page.locator("#recovery").getAttribute("open"), "");
  await send(png(receipt), "Receipt matched");
  await send(png(pass), "Different code");
  await page.locator("#desk").click();
  await send(png(pass), "Pass matched");
  for (const [mode, expected] of [
    ["cropped", "No complete"],
    ["rotated", "Pass matched"],
    ["multiple", "Multiple codes"],
  ]) {
    const image = await page.evaluate(
      async ({ mode, pass, receipt }) => {
        const canvas = document.createElement("canvas");
        canvas.width = mode === "multiple" ? 1200 : 600;
        canvas.height = 600;
        const ctx = canvas.getContext("2d");
        ctx.fillStyle = "white";
        ctx.fillRect(0, 0, canvas.width, 600);
        async function draw(src, x) {
          const img = new Image();
          img.src = src;
          await img.decode();
          ctx.drawImage(img, x, 0, 600, 600);
        }
        if (mode === "rotated") {
          ctx.translate(600, 0);
          ctx.rotate(Math.PI / 2);
        }
        await draw(pass, mode === "cropped" ? -350 : 0);
        if (mode === "multiple") await draw(receipt, 600);
        return canvas.toDataURL();
      },
      { mode, pass, receipt },
    );
    await send(png(image), expected);
  }
  assert.deepEqual(requests, []);
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
