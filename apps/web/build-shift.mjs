import { build } from "esbuild";
import { notices } from "./notices.mjs";
import { mkdir, readFile, writeFile } from "node:fs/promises";
const reader = await readFile(
  "node_modules/zxing-wasm/dist/reader/zxing_reader.wasm",
);
const result = await build({
  entryPoints: ["apps/web/src/shift.tsx"],
  bundle: true,
  metafile: true,
  platform: "browser",
  write: false,
  jsx: "automatic",
  minify: true,
  define: { READER: JSON.stringify(reader.toString("base64")) },
});
const style = await readFile("apps/web/shift.css", "utf8");
const script = result.outputFiles[0].text + (await notices(result.metafile));
for (const mode of ["staff", "desk"]) {
  const path =
    mode === "desk" ? "apps/desk/src/ember_desk/dist" : "apps/web/dist/staff";
  await mkdir(path, { recursive: true });
  await writeFile(path + "/shift.js", script);
  await writeFile(
    path + "/index.html",
    `<!doctype html><html lang="en" data-mode="${mode}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><title>Ember Relay · ${mode}</title><style>${style}</style></head><body><div id="app"></div><script src="/shift.js"></script></body></html>`,
  );
}
