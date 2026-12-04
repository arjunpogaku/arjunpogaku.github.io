// Service worker for one locked course. Pages under c/ do not exist on the server.
// When the browser asks for c/<path>, this worker fetches the encrypted blob e/<hmac(path)>.bin,
// decrypts it with the key saved at unlock time, and hands the browser the real file.
const BASE = new URL("./", self.registration.scope).pathname; // e.g. /learn/foundations/
const C = BASE + "c/";
const DB = "course-keys:" + BASE; // each course keeps its own key
const TYPES = {
  html: "text/html; charset=utf-8", css: "text/css; charset=utf-8", js: "text/javascript; charset=utf-8",
  json: "application/json", png: "image/png", gif: "image/gif", jpg: "image/jpeg", jpeg: "image/jpeg",
  svg: "image/svg+xml", webp: "image/webp", mp4: "video/mp4", webm: "video/webm", mp3: "audio/mpeg",
  pdf: "application/pdf", txt: "text/plain; charset=utf-8", woff2: "font/woff2",
};
const enc = new TextEncoder();
let keys = null;
const cache = new Map(); // a few recently decrypted files, so video seeking stays fast

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("message", (e) => { if (e.data === "reset") { keys = null; cache.clear(); } });

function openDb() {
  return new Promise((res, rej) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore("k");
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
}
async function getKeys() {
  if (keys) return keys;
  try {
    const db = await openDb();
    keys = await new Promise((res) => {
      const q = db.transaction("k").objectStore("k").get("keys");
      q.onsuccess = () => res(q.result || null);
      q.onerror = () => res(null);
    });
  } catch (e) { keys = null; }
  return keys;
}
async function blobName(k, rel) {
  const sig = new Uint8Array(await crypto.subtle.sign("HMAC", k.name, enc.encode("name:" + rel)));
  return Array.from(sig.slice(0, 16), (b) => b.toString(16).padStart(2, "0")).join("");
}

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== location.origin || !url.pathname.startsWith(C)) return;
  e.respondWith(handle(e.request, url));
});

function locked(req, rel) {
  if (req.mode === "navigate") return Response.redirect(new URL(BASE + "?next=" + encodeURIComponent(rel), location.origin).href, 302);
  return new Response("Locked", { status: 403 });
}

async function plainFor(k, rel) {
  if (cache.has(rel)) return cache.get(rel);
  const r = await fetch(BASE + "e/" + (await blobName(k, rel)) + ".bin");
  if (!r.ok) return null;
  const buf = new Uint8Array(await r.arrayBuffer());
  const plain = new Uint8Array(await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: buf.slice(0, 12), additionalData: enc.encode(rel) }, k.aes, buf.slice(12)));
  cache.set(rel, plain);
  if (cache.size > 4) cache.delete(cache.keys().next().value);
  return plain;
}

async function handle(req, url) {
  let rel = decodeURIComponent(url.pathname.slice(C.length));
  if (rel === "" || rel.endsWith("/")) rel += "index.html";
  const k = await getKeys();
  if (!k) return locked(req, rel);
  let plain;
  try { plain = await plainFor(k, rel); } catch (err) { return locked(req, rel); } // wrong or old key
  if (!plain) return new Response("Page not found", { status: 404, headers: { "content-type": "text/plain" } });
  const type = TYPES[rel.split(".").pop().toLowerCase()] || "application/octet-stream";
  const len = plain.length;
  const m = /bytes=(\d*)-(\d*)/.exec(req.headers.get("range") || "");
  if (m) { // Safari needs byte ranges to play video
    let start, end;
    if (m[1] === "") { start = Math.max(0, len - Number(m[2])); end = len - 1; }
    else { start = Number(m[1]); end = m[2] ? Math.min(Number(m[2]), len - 1) : len - 1; }
    if (start >= len || start > end) return new Response(null, { status: 416, headers: { "content-range": `bytes */${len}` } });
    return new Response(plain.slice(start, end + 1), { status: 206, headers: {
      "content-type": type, "content-length": String(end - start + 1),
      "content-range": `bytes ${start}-${end}/${len}`, "accept-ranges": "bytes" } });
  }
  return new Response(plain, { headers: { "content-type": type, "content-length": String(len), "accept-ranges": "bytes" } });
}
