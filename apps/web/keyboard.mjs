import assert from "node:assert/strict";
export function keyboard(page) {
  const key = (k) => page.keyboard.press(k);
  async function tabTo(locator) {
    await locator.waitFor();
    for (let n = 0; n < 24; n++) {
      if (await locator.evaluate((e) => e === document.activeElement)) {
        assert.ok(
          await locator.evaluate(
            (e) => parseFloat(getComputedStyle(e).outlineWidth) >= 2,
          ),
          "missing keyboard focus",
        );
        return;
      }
      await key("Tab");
    }
    throw new Error("Unreachable keyboard target " + locator);
  }
  async function activate(locator) {
    await tabTo(locator);
    await key("Enter");
  }
  return { activate, tabTo };
}
