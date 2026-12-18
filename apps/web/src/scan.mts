import { prepareZXingModule, readBarcodes } from "zxing-wasm/reader";
import { selectSample } from "./selection.mts";

declare const READER: string;
declare const SAMPLES: Record<"P1" | "A1", { token: string; image: string }>;
prepareZXingModule({
  overrides: {
    wasmBinary: Uint8Array.from(atob(READER), (c) => c.charCodeAt(0)).buffer,
  },
});
function element<T extends HTMLElement>(
  selector: string,
  type: new () => T,
): T {
  const item = document.querySelector(selector);
  if (!(item instanceof type)) throw new Error("Missing scanner control");
  return item;
}
const video = element("video", HTMLVideoElement);
const photo = element("#photo", HTMLInputElement);
const camera = element("#camera", HTMLButtonElement);
const check = element("#check", HTMLButtonElement);
const stop = element("#stop", HTMLButtonElement);
const status = element("output", HTMLOutputElement);
const recovery = element("#recovery", HTMLDetailsElement);
let phone = false;
let revision = 0;
let stream: MediaStream | undefined;
const canStream =
  "mediaDevices" in navigator &&
  typeof navigator.mediaDevices.getUserMedia === "function";
function report(text: string, matched = false) {
  status.textContent = text;
  status.dataset.match = String(matched);
}
function closeCamera() {
  revision++;
  stream?.getTracks().forEach((t) => {
    t.stop();
  });
  stream = undefined;
  video.srcObject = null;
  video.hidden = check.hidden = stop.hidden = true;
  camera.hidden = !canStream;
  check.disabled = false;
}
function selectRole(isPhone: boolean) {
  closeCamera();
  recovery.open = !canStream;
  phone = isPhone;
  element("#phone", HTMLButtonElement).setAttribute(
    "aria-pressed",
    String(phone),
  );
  element("#desk", HTMLButtonElement).setAttribute(
    "aria-pressed",
    String(!phone),
  );
  element("#code", HTMLImageElement).src = phone
    ? SAMPLES.P1.image
    : SAMPLES.A1.image;
  element("#show", HTMLElement).textContent = phone
    ? "Show pass to laptop"
    : "Show receipt to phone";
  element("#scan", HTMLElement).textContent = phone
    ? "Read laptop receipt"
    : "Read phone pass";
  report(
    camera.hidden
      ? "Choose Use photo, then Camera or an existing image."
      : "Ready for one code.",
  );
}
async function scan(source: ImageBitmap | HTMLVideoElement, id: number) {
  const width =
    source instanceof HTMLVideoElement ? source.videoWidth : source.width;
  const height =
    source instanceof HTMLVideoElement ? source.videoHeight : source.height;
  if (!width || !height) throw new Error("No frame");
  const canvas = document.createElement("canvas");
  const scale = Math.min(1, 2048 / Math.max(width, height));
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const context = canvas.getContext("2d");
  if (!context) throw new Error("No canvas");
  context.fillStyle = "white";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(source, 0, 0, canvas.width, canvas.height);
  const pixels = context.getImageData(0, 0, canvas.width, canvas.height);
  canvas.width = 0;
  const codes = await readBarcodes(pixels, {
    formats: ["QRCode"],
    tryHarder: true,
    tryRotate: true,
    maxNumberOfSymbols: 8,
  });
  if (id !== revision) return;
  const kind = phone ? "A1" : "P1";
  const result = selectSample(
    codes.map((c) => c.bytes),
    SAMPLES[kind].token,
  );
  const messages = {
    missing: "No complete code found. Include all four edges and retry.",
    multiple: "Multiple codes found. Frame just one and retry.",
    other: "Different code. Check the device role and sample.",
    match: phone ? "Receipt matched · A1" : "Pass matched · P1",
  };
  if (result === "match") closeCamera();
  recovery.open = result !== "match";
  report(messages[result], result === "match");
}
async function start() {
  closeCamera();
  const id = revision;
  camera.hidden = true;
  stop.hidden = false;
  report("Waiting for camera access.");
  try {
    const feed = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: "environment" } },
      audio: false,
    });
    if (id !== revision) {
      feed.getTracks().forEach((t) => {
        t.stop();
      });
      return;
    }
    stream = feed;
    video.srcObject = feed;
    video.hidden = false;
    await video.play();
    if (id !== revision) return;
    check.hidden = false;
    report("Center one code, then choose Check frame.");
  } catch {
    if (id === revision) {
      closeCamera();
      recovery.open = true;
      report("Camera unavailable. Check permissions or use a photo.");
    }
  }
}
async function decode(file?: File) {
  if (file) closeCamera();
  const id = ++revision;
  check.disabled = true;
  report("Reading locally…");
  let bitmap: ImageBitmap | undefined;
  try {
    if (file) bitmap = await createImageBitmap(file);
    if (id === revision) await scan(bitmap ?? video, id);
  } catch {
    if (id === revision) {
      recovery.open = true;
      report("Could not read this image. Retry with a clear photo.");
    }
  } finally {
    bitmap?.close();
    if (id === revision) check.disabled = false;
  }
}
photo.onchange = () => {
  const file = photo.files?.[0];
  photo.value = "";
  if (file) void decode(file);
};
camera.onclick = () => {
  void start();
};
check.onclick = () => {
  void decode();
};
stop.onclick = () => {
  closeCamera();
  report("Camera stopped.");
};
element("#phone", HTMLButtonElement).onclick = () => {
  selectRole(true);
};
element("#desk", HTMLButtonElement).onclick = () => {
  selectRole(false);
};
window.addEventListener("pagehide", closeCamera);
selectRole(location.hash === "#phone");
