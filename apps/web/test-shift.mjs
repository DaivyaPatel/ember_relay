import { keyboard } from "./keyboard.mjs";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright-core";
const { messages } = JSON.parse(
  await readFile("tests/vectors/handoff.json", "utf8"),
);
const pass = messages.P1.token,
  receipt = messages.A1.token;
const [, site, shift, slot, ticket] = JSON.parse(
  Buffer.from(pass.split(".")[0], "base64url"),
);
const context = { site, shift, team: "North", scope: "sample" };
const ack = { site, shift, slot, ticket, state: "ARRIVED", arrivedAt: 1301 };
const browser = await chromium.launch({ channel: "chrome", headless: true });
const errors = [];
const ids = [];
let recorded = false,
  walk = false,
  arrived = false,
  dropped = false,
  posts = 0,
  down = false;
const qr = { ticket, passCode: pass, ref: "sample-ref" };
try {
  async function open(role) {
    const desk = role === "desk";
    const page = await browser.newPage({
      viewport: { width: desk ? 1100 : 360, height: 900 },
      permissions: [],
    });
    page.setDefaultTimeout(6000);
    page.on("pageerror", (e) => errors.push(e.message));
    const root = desk ? "apps/desk/src/ember_desk/dist" : "apps/web/dist/staff";
    await page.route("**/*", async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (
        url.hostname !== "example.test" ||
        url.search ||
        url.href.includes(ticket)
      ) {
        errors.push("unexpected URL");
        return route.abort();
      }
      const path = url.pathname;
      if (path === "/" || path === "/shift.js")
        return route.fulfill({
          path: root + (path === "/" ? "/index.html" : path),
        });
      if (request.method() !== "POST") return route.fulfill({ status: 404 });
      const data = request.postDataJSON();
      const reply = (json) => route.fulfill({ json });
      switch (path) {
        case "/session":
          return reply(context);
        case "/claims":
          ids.push(data.requestId);
          if (ids.length === 1) return route.abort();
          return reply(qr);
        case "/team-pass":
          return reply(qr);
        case "/desk/availability":
          return reply({
            ...context,
            walk_in_available: !walk,
            delivery: recorded ? "pending" : "none",
            configured: false,
          });
        case "/desk/walk-in":
          walk = true;
          return reply({ state: "recorded" });
        case "/desk/preview":
          if (data.code !== pass) return reply({ state: "review" });
          assert.equal(data.code, pass);
          return reply({
            state: recorded ? "already_recorded" : "ready",
            context: [site, shift, slot],
          });
        case "/desk/confirm":
          assert.equal(data.confirm, "confirm");
          assert.equal(data.code, pass);
          posts++;
          const state = recorded ? "existing" : "recorded";
          recorded = true;
          return reply({ state, receipt, context: [site, shift, slot] });
        case "/receipts":
          assert.equal(data.receipt, receipt);
          arrived = true;
          if (!dropped) {
            dropped = true;
            return route.abort();
          }
          return reply(ack);
        case "/timeline":
          if (down) return route.abort();
          return reply([
            {
              state: arrived ? "ARRIVED" : "ISSUED",
              ref: qr.ref,
              created: 10,
              issued: 20,
              arrived: arrived ? 1301 : null,
              lastContact: 30,
              checked: 1400,
              fresh: false,
              team: context.team,
            },
          ]);
        default:
          errors.push(path);
          return route.abort();
      }
    });
    await page.goto("https://example.test");
    await login(page, role);
    return page;
  }
  async function login(page, role) {
    const { tabTo } = keyboard(page);
    if (role !== "desk") {
      const select = page.locator("select");
      await tabTo(select);
      await page.keyboard.press("Home");
      for (let n = 0; n < ["dispatch", "relay", "control"].indexOf(role); n++)
        await page.keyboard.press("ArrowDown");
      assert.equal(await select.inputValue(), role);
    }
    await tabTo(page.locator("input[type=password]"));
    await page.keyboard.insertText("synthetic");
    await page.keyboard.press("Enter");
    await page.locator(".context").waitFor();
  }
  const button = (page, name) =>
    page.getByRole("button", { name, exact: true });
  const see = (page, name) =>
    page.getByText(name, { exact: false }).first().waitFor();
  const photo = (page, url) =>
    page.locator("input[type=file]").setInputFiles({
      name: "sample.png",
      mimeType: "image/png",
      buffer: Buffer.from(url.split(",")[1], "base64"),
    });
  const dispatch = await open("dispatch");
  await button(dispatch, "Reserve acquisition slot").dblclick();
  await see(dispatch, "Response unknown");
  await dispatch.reload();
  await login(dispatch, "dispatch");
  await keyboard(dispatch).activate(button(dispatch, "Retry same request"));
  await dispatch.locator(".qr").waitFor();
  assert.equal(ids.length, 2);
  assert.equal(ids[0], ids[1]);
  let phone = await open("relay");
  await keyboard(phone).activate(button(phone, "Get team pass"));
  const passImage = await phone.locator(".qr").getAttribute("src");
  await phone.context().setOffline(true);
  assert.ok(await phone.locator(".qr").evaluate((img) => img.naturalWidth > 0));
  await phone.context().setOffline(false);
  await keyboard(phone).activate(button(phone, "Start camera"));
  await see(phone, "Camera unavailable");
  await photo(phone, passImage);
  await see(phone, "does not match");
  const desk = await open("desk");
  desk.on("dialog", (dialog) => dialog.accept());
  for (const sample of ["tampered", "wrong-site", "old-shift"]) {
    await desk.locator("summary").click();
    await desk.locator("textarea").fill(sample);
    await button(desk, "Check code").click();
    await see(desk, "Cannot verify. Check");
    assert.equal(await button(desk, "Confirm transfer").count(), 0);
    assert.equal(posts, 0);
  }
  await button(desk, "Record local job").click();
  await see(desk, "already recorded");
  await photo(desk, passImage);
  await see(desk, "Preview only");
  await button(desk, "हिन्दी").click();
  await see(desk, "पूर्वावलोकन");
  await desk.setViewportSize({ width: 320, height: 800 });
  await desk.evaluate(() => {
    document.documentElement.style.fontSize = "200%";
  });
  assert.ok(
    await desk.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await desk.setViewportSize({ width: 1100, height: 900 });
  await desk.evaluate(() => {
    document.documentElement.style.fontSize = "";
  });
  await button(desk, "English").click();
  await desk.keyboard.press("Escape");
  assert.equal(posts, 0);
  await photo(desk, passImage);
  await button(desk, "Confirm transfer").dblclick();
  await desk.locator(".qr").waitFor();
  assert.equal(posts, 1);
  const original = await desk.locator(".qr").getAttribute("src");
  await desk.reload();
  await login(desk, "desk");
  await photo(desk, passImage);
  await button(desk, "Show original receipt").click();
  assert.equal(await desk.locator(".qr").getAttribute("src"), original);
  await see(desk, "Delivery pending");
  const control = await open("control");
  await see(control, "Awaiting receipt");
  await see(control, "Keep the slot held");
  down = true;
  await keyboard(control).activate(button(control, "Refresh"));
  await see(control, "previous information");
  await photo(phone, original);
  await phone.close();
  phone = await open("relay");
  await keyboard(phone).activate(button(phone, "Get team pass"));
  await keyboard(phone).activate(phone.locator("summary"));
  await keyboard(phone).tabTo(phone.locator("textarea"));
  await phone.keyboard.insertText(receipt);
  await keyboard(phone).activate(button(phone, "Check code"));
  await keyboard(phone).activate(button(phone, "Send receipt"));
  await see(phone, "Delivery unknown");
  await keyboard(phone).activate(button(phone, "Send receipt"));
  await see(phone, "Cloud confirmed transfer");
  down = false;
  await keyboard(control).activate(button(control, "Refresh"));
  await see(control, "Cloud confirmed transfer");
  assert.equal(
    await control.getByText("Keep the slot held", { exact: false }).count(),
    0,
  );
  for (const page of [dispatch, phone, desk, control]) {
    await page.setViewportSize({ width: 320, height: 800 });
    await page.evaluate(() => {
      document.documentElement.style.fontSize = "200%";
    });
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      "horizontal overflow",
    );
    await keyboard(page).activate(button(page, "Sign out"));
    assert.equal(await page.locator(".qr").count(), 0);
  }
  assert.deepEqual(errors, []);
  console.log(
    "Browser handoff passed with intercepted HTTP and real QR image decoding",
  );
} finally {
  await browser.close();
}
