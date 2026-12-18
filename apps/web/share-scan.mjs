import { createServer } from "node:http";
import { randomBytes } from "node:crypto";
import { readFile } from "node:fs/promises";
import { isIPv4 } from "node:net";
const host = process.argv[2];
if (
  !host ||
  !isIPv4(host) ||
  !/^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(host)
) {
  throw new Error("Supply the laptop's private IPv4 address");
}
const page = await readFile(new URL("./dist/scan.html", import.meta.url));
const path = "/" + randomBytes(9).toString("base64url");
const server = createServer((req, res) => {
  if (req.method !== "GET" || req.url !== path) {
    res.writeHead(404).end();
    return;
  }
  res.writeHead(200, {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
  });
  res.end(page);
});
server.listen(0, host, () => {
  console.log(`http://${host}:${server.address().port}${path}#phone`);
});
setTimeout(
  () => {
    server.close();
    server.closeAllConnections();
  },
  15 * 60 * 1000,
);
