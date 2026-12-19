import { build } from "esbuild";
import { notices } from "./notices.mjs";
import QRCode from "qrcode";
import { mkdir, readFile, writeFile } from "node:fs/promises";

const { messages } = JSON.parse(
  await readFile("tests/vectors/handoff.json", "utf8"),
);
const samples = {};
for (const kind of ["P1", "A1"]) {
  const token = messages[kind].token;
  samples[kind] = {
    token,
    image: await QRCode.toDataURL(token, {
      margin: 5,
      scale: 12,
      errorCorrectionLevel: "M",
    }),
  };
}
const wasm = await readFile(
  "node_modules/zxing-wasm/dist/reader/zxing_reader.wasm",
);
const result = await build({
  entryPoints: ["apps/web/src/scan.mts"],
  bundle: true,
  metafile: true,
  platform: "browser",
  minify: true,
  write: false,
  define: {
    SAMPLES: JSON.stringify(samples),
    READER: JSON.stringify(wasm.toString("base64")),
  },
});
const html = await readFile("apps/web/scan.html", "utf8");
const script = result.outputFiles[0].text + (await notices(result.metafile));
await mkdir("apps/web/dist", { recursive: true });
await writeFile(
  "apps/web/dist/sample-pass.png",
  Buffer.from(samples.P1.image.split(",")[1], "base64"),
);
await writeFile(
  "apps/web/dist/scan.html",
  html.replace("/* bundle */", () =>
    script.replaceAll(/<\/script/gi, "<\\/script"),
  ),
);
