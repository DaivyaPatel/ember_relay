// Measure PNG decoding, separately from any camera measurements.
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { prepareZXingModule, readBarcodes } from "zxing-wasm/reader";
import QRCode from "qrcode";
const { messages } = JSON.parse(
  await readFile("tests/vectors/handoff.json", "utf8"),
);
prepareZXingModule({
  overrides: {
    wasmBinary: new Uint8Array(
      await readFile("node_modules/zxing-wasm/dist/reader/zxing_reader.wasm"),
    ).buffer,
  },
});
const results = [];
const decode = async (png) =>
  readBarcodes(png, {
    formats: ["QRCode"],
    tryHarder: true,
    maxNumberOfSymbols: 2,
  });
await decode(await QRCode.toBuffer("warmup"));
for (let index = 0; index < 10; index++) {
  for (const direction of ["P1", "A1"]) {
    const token = messages[direction].token;
    for (const condition of ["high", "reduced"]) {
      const color =
        condition === "high"
          ? { dark: "#000000", light: "#ffffff" }
          : { dark: "#484848", light: "#a8a8a8" };
      const png = await QRCode.toBuffer(token, {
        color,
        scale: 4 + index,
        margin: 5,
        errorCorrectionLevel: "M",
      });
      let outcome = "failed";
      const start = performance.now();
      let attempts = 0;
      while (attempts < 2) {
        attempts++;
        const found = await decode(png);
        if (performance.now() - start >= 5000) {
          outcome = "timeout";
          break;
        }
        if (found.length === 1 && found[0].text === token) {
          outcome = "success";
          break;
        }
      }
      results.push({
        source: "generated",
        direction,
        condition,
        index: index + 1,
        attempts,
        outcome,
        ms: performance.now() - start,
      });
    }
  }
}
await mkdir(".runtime", { recursive: true });
await writeFile(
  ".runtime/generated-scans.json",
  JSON.stringify(results, null, 2) + "\n",
);
console.log("Generated image trials", results.length);
