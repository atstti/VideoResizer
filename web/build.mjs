import { createHash } from "node:crypto";
import { cp, mkdir, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { join, relative } from "node:path";
import { gzipSync } from "node:zlib";
import { build } from "esbuild";

const dist = "dist";
await rm(dist, { recursive: true, force: true });
await cp("public", dist, { recursive: true });
await cp("node_modules/mediabunny/LICENSE", join(dist, "MPL-2.0.txt"));
const core = "node_modules/@ffmpeg/core";
const { version } = JSON.parse(await readFile(join(core, "package.json"), "utf8"));
const compat = join(dist, "compat", version);
await mkdir(compat, { recursive: true });
await cp(join(core, "dist/esm/ffmpeg-core.js"), join(compat, "ffmpeg-core.js"));
for (const file of ["worker.js", "const.js", "errors.js"]) {
  await cp(join("node_modules/@ffmpeg/ffmpeg/dist/esm", file), join(compat, file));
}
// Limit the size of the deployed asset and the phone's first compatibility download.
await writeFile(join(compat, "ffmpeg-core.wasm.gz"), gzipSync(await readFile(join(core, "dist/esm/ffmpeg-core.wasm"))));
await build({
  entryPoints: { app: "src/app.js" },
  outdir: dist,
  format: "esm",
  bundle: true,
  splitting: true,
  minify: true,
  target: ["chrome94", "safari16.4", "firefox130"],
  define: { __FFMPEG_CORE_VERSION__: JSON.stringify(version) },
  chunkNames: "chunks/[name]-[hash]",
});

const paths = (await readdir(dist, { recursive: true, withFileTypes: true }))
  .filter((entry) => entry.isFile())
  .map((entry) => relative(dist, join(entry.parentPath, entry.name)).split("\\").join("/"))
  .sort();
const digest = createHash("sha256");
for (const path of paths) digest.update(path).update(await readFile(join(dist, path)));

const cache = `videoresizer-${digest.digest("hex").slice(0, 16)}`;
// Cache the canonical page URL. Hosting can redirect index.html to the directory.
const files = JSON.stringify(paths.map((path) => path === "index.html" ? "./" : `./${path}`));
await writeFile(join(dist, "sw.js"), `
const version = ${JSON.stringify(cache)};
const files = ${files};
self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(version)
    .then((cache) => cache.addAll(files.filter((file) => !file.startsWith("./compat/"))))
    .then(() => self.skipWaiting()));
});
self.addEventListener("activate", (event) => {
  // Keep the previous hashed modules available to an editor tab already in use.
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys
    .filter((key) => key.startsWith("videoresizer-") && key !== version).slice(0, -1)
    .map((key) => caches.delete(key)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (event) => {
  const request = event.request;
  const scope = new URL(self.registration.scope);
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== scope.origin ||
      !url.pathname.startsWith(scope.pathname) || request.headers.has("range")) return;
  const route = "." + url.pathname.slice(scope.pathname.length - 1);
  if (request.mode === "navigate" && (route === "./" || route === "./index.html" || route === "./open")) {
    event.respondWith(caches.open(version).then((cache) =>
      cache.match("./").then((saved) => saved || fetch(scope))));
  } else if (files.includes(route) || route.startsWith("./chunks/") || route.startsWith("./compat/")) {
    event.respondWith((async () => {
      const cache = await caches.open(version);
      const saved = await cache.match(route);
      if (saved) return saved;
      if (route.startsWith("./chunks/") || route.startsWith("./compat/")) {
        const earlier = await caches.match(route);
        if (earlier) return earlier;
      }
      const result = await fetch(request);
      if (result.ok && files.includes(route) && route.startsWith("./compat/")) {
        await cache.put(route, result.clone()).catch(() => {});
      }
      return result;
    })());
  }
});
`.trimStart());
