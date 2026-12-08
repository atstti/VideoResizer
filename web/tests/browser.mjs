import assert from "node:assert/strict";
import { createServer } from "node:http";
import { createReadStream } from "node:fs";
import { readFile, stat } from "node:fs/promises";
import { once } from "node:events";
import { extname, resolve, sep } from "node:path";
import { ALL_FORMATS, BlobSource, Input } from "mediabunny";
import { chromium, devices } from "playwright";

const dist = resolve("dist");
const types = {
  ".html": "text/html", ".css": "text/css", ".js": "application/javascript",
  ".webmanifest": "application/manifest+json", ".mp4": "video/mp4", ".png": "image/png", ".webp": "image/webp",
  ".gz": "application/gzip",
};
const server = createServer(async (request, response) => {
  const path = new URL(request.url, "http://localhost").pathname;
  if (path === "/index.html") {
    response.writeHead(307, { Location: "/" }).end();
    return;
  }
  const file = resolve(dist, "." + (path === "/" ? "/index.html" : path));
  try {
    if (!file.startsWith(dist + sep)) throw new Error("Outside test fixture");
    const entry = await stat(file);
    if (!entry.isFile()) throw new Error("Missing test fixture");
    response.writeHead(200, { "Content-Type": types[extname(file)] ?? "text/plain", "Content-Length": entry.size });
    createReadStream(file).pipe(response);
  } catch {
    response.writeHead(404).end();
  }
});
server.listen(0, "127.0.0.1");
await once(server, "listening");

const browser = await chromium.launch({ channel: "chrome" });
try {
  const context = await browser.newContext({ ...devices["Pixel 7"], acceptDownloads: true });
  const page = await context.newPage();
  page.on("pageerror", error => console.error(error));
  const url = `http://127.0.0.1:${server.address().port}/`;
  await page.goto(url);
  assert(await page.getByRole("heading", { name: "動画をリサイズ" }).isVisible());
  assert(await page.locator("#export").isDisabled());
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));

  await page.locator("#file").setInputFiles("public/assets/sample.mp4");
  await page.waitForFunction(() => !document.querySelector("#export").disabled);
  await page.locator("#ratios .ratio").filter({ hasText: "正方形" }).click();
  await page.locator("#size").selectOption("480");
  await page.locator("#swatches label").nth(1).click();
  await page.waitForFunction(() => {
    const ctx = document.querySelector("#preview").getContext("2d");
    return ctx.getImageData(0, 0, 1, 1).data[0] === 255;
  });
  await page.locator("#export").click();
  await page.waitForFunction(() => !document.querySelector("#download").hidden || document.querySelector("#status").classList.contains("error"));
  assert(await page.locator("#download").isVisible(), await page.locator("#status").textContent());
  const downloadEvent = page.waitForEvent("download");
  await page.locator("#download").click();
  const download = await downloadEvent;
  const input = new Input({ formats: ALL_FORMATS, source: new BlobSource(new Blob([await readFile(await download.path())])) });
  try {
    const video = await input.getPrimaryVideoTrack();
    const audio = await input.getPrimaryAudioTrack();
    assert(video && audio, "Video and original audio must both be present");
    assert.equal(await video.getCodec(), "avc");
    assert.equal(await audio.getCodec(), "aac");
    assert.equal(await video.getDisplayWidth(), 480);
    assert.equal(await video.getDisplayHeight(), 480);
    assert(Math.abs(await input.computeDuration() - 5) < .4, "Export should retain the clip duration");
  } finally {
    input.dispose();
  }

  await page.evaluate(() => navigator.serviceWorker.ready.then(() => true));
  await page.reload();
  await page.waitForFunction(() => !!navigator.serviceWorker.controller);
  await context.setOffline(true);
  const offlinePage = await context.newPage();
  await offlinePage.goto(url);
  await offlinePage.locator("#sample-button").click();
  await offlinePage.waitForFunction(() => !document.querySelector("#export").disabled);
  await offlinePage.close();
  console.log("Mobile layout, H.264/AAC MP4 download, and offline app verified.");

  // Reproduce an encoder/decoder that is reported as supported but fails when used.
  await context.setOffline(false);
  await page.addInitScript(() => {
    VideoDecoder.prototype.decode = () => { throw new DOMException("Simulated Android decoder failure", "OperationError"); };
  });
  await page.reload();
  await page.locator("#file").setInputFiles("public/assets/sample.mp4");
  await page.waitForFunction(() => !document.querySelector("#export").disabled);
  await page.locator("#size").selectOption("480");
  await page.locator("#preview").press("ArrowUp");
  await page.locator("#swatches label").nth(1).click();
  const fallbackRequest = page.waitForRequest(req => req.url().endsWith("/ffmpeg-core.wasm.gz"));
  await page.locator("#export").click();
  assert.equal((await fallbackRequest).method(), "GET");
  await page.waitForFunction(() => !document.querySelector("#download").hidden || document.querySelector("#status").classList.contains("error"), null, { timeout: 60000 });
  assert(await page.locator("#download").isVisible(), await page.locator("#status").textContent());
  const fallbackDownload = page.waitForEvent("download");
  await page.locator("#download").click();
  const fallbackBytes = await readFile(await (await fallbackDownload).path());
  const fallback = new Input({ formats: ALL_FORMATS, source: new BlobSource(new Blob([fallbackBytes])) });
  try {
    const video = await fallback.getPrimaryVideoTrack();
    const audio = await fallback.getPrimaryAudioTrack();
    assert(video && audio);
    assert.equal(await video.getCodec(), "avc");
    assert.equal(await audio.getCodec(), "aac");
    assert.equal(await video.getDisplayWidth(), 480);
    assert.equal(await video.getDisplayHeight(), 854);
    assert(Math.abs(await fallback.computeDuration() - 5) < .4);
  } finally {
    fallback.dispose();
  }
  console.log("Compatibility mode recovered a codec runtime failure and saved a vertical H.264/AAC MP4.");
} finally {
  await browser.close();
  server.close();
}
