// Assemble verified, redacted checkpoints. Never pass raw codes into this page.
import { writeFile } from "node:fs/promises";
import assert from "node:assert/strict";

export async function render(browser, frames) {
  const page = await browser.newPage();
  const result = await page.evaluate(async (shots) => {
    const canvas = document.createElement("canvas");
    canvas.width = 1600;
    canvas.height = 900;
    const ctx = canvas.getContext("2d");
    function label(text, x, y, size, color = "#fafafa", weight = 600) {
      ctx.fillStyle = color;
      ctx.font = weight + " " + size + "px system-ui";
      ctx.fillText(text, x, y);
    }
    const gold = "#ffb667",
      mint = "#76f6df",
      dim = "#bfd1db";
    const images = await Promise.all(
      shots.map(async (shot) => {
        const img = new Image();
        img.src = "data:image/png;base64," + shot.image;
        await img.decode();
        return img;
      }),
    );
    function draw(i) {
      ctx.fillStyle = "#101b22";
      ctx.fillRect(0, 0, 1600, 900);
      label("EMBER RELAY    /    ACQUISITION CONTROL", 60, 66, 24, gold);
      label("LOCAL SIMULATION     •     EDITED CHECKPOINTS", 935, 66, 22, dim);
      if (i === 0 || i === 7) {
        const intro = i === 0;
        label(
          intro
            ? "The edge console loses internet."
            : "Before the desk reconnected",
          60,
          295,
          72,
        );
        label(
          intro
            ? "Can dispatch learn that the team arrived?"
            : "5 of 5 phone relays     /     0 of 5 desk-only retries",
          60,
          397,
          51,
          mint,
        );
        label(
          intro
            ? "One fictional shift. One reserved slot. One separate local job."
            : "Earlier paired software trials used a scheduled 120-second outage.",
          60,
          550,
          34,
        );
        label(
          intro
            ? "A laptop runs the desk. Software stands in for a phone and AWS."
            : "Field timing, physical scans and real capacity remain unverified.",
          60,
          620,
          34,
          dim,
        );
        label(
          intro
            ? "QR images are masked throughout."
            : "The operator decides whether to record a job.",
          60,
          807,
          30,
          gold,
        );
        return;
      }
      const s = shots[i - 1],
        img = images[i - 1];
      label("0" + i + "    /    " + s.title, 60, 152, 44);
      label(s.description, 60, 211, 30, dim, 400);
      const scale = Math.min(977 / img.width, 600 / img.height);
      ctx.drawImage(img, 40, 242, img.width * scale, img.height * scale);
      ctx.fillStyle = "#203541";
      ctx.fillRect(1050, 265, 490, 530);
      const rows = [
        ["REFERENCE", s.ref],
        ["DESK LINK", s.online ? "Restored" : "Disconnected"],
        ["JOBS ON DISK", s.slots.join("  +  ")],
        ["DESK DELIVERY", s.delivery.toUpperCase()],
        ["CONTROL  /  EMULATED", s.state],
      ];
      rows.forEach(([key, value], j) => {
        label(key, 1090, 318 + j * 100, 20, dim);
        label(value, 1090, 359 + j * 100, 31, j === 4 ? mint : gold);
      });
    }
    draw(0);
    const stream = canvas.captureStream(10);
    const recorder = new MediaRecorder(stream, {
      mimeType: "video/webm;codecs=vp8",
      videoBitsPerSecond: 3500000,
    });
    const chunks = [];
    recorder.ondataavailable = (e) => chunks.push(e.data);
    const done = new Promise((resolve) => (recorder.onstop = resolve));
    recorder.start();
    for (let i = 0; i < 8; i++) {
      draw(i);
      const tick = setInterval(() => draw(i), 200);
      await new Promise((r) => setTimeout(r, i === 7 ? 8500 : 6500));
      clearInterval(tick);
    }
    recorder.stop();
    await done;
    stream.getTracks().forEach((t) => t.stop());
    const blob = new Blob(chunks, { type: "video/webm" });
    const video = document.createElement("video");
    video.src = URL.createObjectURL(blob);
    await new Promise((resolve, reject) => {
      video.onloadeddata = resolve;
      video.onerror = reject;
    });
    if (!Number.isFinite(video.duration)) {
      await new Promise((resolve) => {
        video.onseeked = resolve;
        video.currentTime = 1e6;
      });
    }
    const bytes = new Uint8Array(await blob.arrayBuffer());
    let data = "";
    for (let i = 0; i < bytes.length; i += 16384)
      data += String.fromCharCode(...bytes.subarray(i, i + 16384));
    return {
      data: btoa(data),
      duration: video.duration,
      width: video.videoWidth,
      height: video.videoHeight,
    };
  }, frames);
  assert.ok(
    result.duration > 50 && result.duration < 180,
    "Unexpected video duration " + result.duration,
  );
  const file = ".runtime/ember-rehearsal.webm";
  await writeFile(file, Buffer.from(result.data, "base64"));
  console.log(file, result.duration, "seconds", result.width, result.height);
}
