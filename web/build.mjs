import { createHash } from "node:crypto";
import { cp, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { join, relative } from "node:path";
import { build } from "esbuild";

const dist = "dist";
await rm(dist, { recursive: true, force: true });
await cp("public", dist, { recursive: true });
await cp("node_modules/mediabunny/LICENSE", join(dist, "MPL-2.0.txt"));
await build({
  entryPoints: { app: "src/app.js" },
  outdir: dist,
  format: "esm",
  bundle: true,
  splitting: true,
  minify: true,
  target: ["chrome94", "safari16.4", "firefox130"],
  chunkNames: "chunks/[name]-[hash]",
});

const paths = (await readdir(dist, { recursive: true, withFileTypes: true }))
  .filter((entry) => entry.isFile())
  .map((entry) => relative(dist, join(entry.parentPath, entry.name)).split("\\").join("/"))
  .sort();
const digest = createHash("sha256");
for (const path of paths) digest.update(path).update(await readFile(join(dist, path)));

const cache = `videoresizer-${digest.digest("hex").slice(0, 16)}`;
const files = JSON.stringify(paths.map((path) => `./${path}`));
await writeFile(join(dist, "sw.js"), `
const version = ${JSON.stringify(cache)};
const files = ${files};
self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(version).then((cache) => cache.addAll(files)));
});
self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) =>
    Promise.all(keys.filter((key) => key.startsWith("videoresizer-") && key !== version)
      .map((key) => caches.delete(key)))));
});
self.addEventListener("fetch", (event) => {
  const request = event.request;
  const scope = new URL(self.registration.scope);
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== scope.origin ||
      !url.pathname.startsWith(scope.pathname) || request.headers.has("range")) return;
  const route = "." + url.pathname.slice(scope.pathname.length - 1);
  if (request.mode === "navigate" && (route === "./" || route === "./index.html")) {
    event.respondWith(caches.open(version).then((cache) =>
      cache.match("./index.html").then((saved) => saved || fetch(request))));
  } else if (files.includes(route)) {
    event.respondWith(caches.open(version).then((cache) =>
      cache.match(route).then((saved) => saved || fetch(request))));
  }
});
`.trimStart());
