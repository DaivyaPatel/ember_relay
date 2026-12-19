import { readFile } from "node:fs/promises";

const files = new Map([
  ["react", "LICENSE"],
  ["react-dom", "LICENSE"],
  ["scheduler", "LICENSE"],
  ["qrcode", "license"],
  ["dijkstrajs", "LICENSE.md"],
  ["zxing-wasm", "LICENSE"],
]);

export async function notices(metafile) {
  const { packages } = JSON.parse(await readFile("package-lock.json", "utf8"));
  const used = new Set();
  for (const file of Object.keys(metafile.inputs)) {
    const match = file.match(/^(.*node_modules\/((?:@[^/]+\/)?[^/]+))\//);
    if (match) used.add(match[1]);
  }
  const sections = [];
  for (const folder of [...used].sort()) {
    const name = folder.split("node_modules/").at(-1);
    const license = files.get(name);
    if (!license || !packages[folder])
      throw new Error("Review the license for " + folder);
    const text = await readFile(folder + "/" + license, "utf8");
    sections.push(name + " " + packages[folder].version + "\n" + text);
    if (name === "zxing-wasm") {
      sections.push(
        "ZXing-C++ and ZXingWasm.cpp (reader)\nhttps://github.com/zxing-cpp/zxing-cpp\nhttps://github.com/Sec-ant/zxing-wasm\n" +
          (await readFile("node_modules/typescript/LICENSE.txt", "utf8")),
      );
    }
  }
  if (!sections.length) throw new Error("No bundled dependency notices found");
  return "\n/*!\n" + sections.join("\n").replaceAll("*/", "* /") + "\n*/\n";
}
