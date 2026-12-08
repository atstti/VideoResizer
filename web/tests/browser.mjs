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

function failPreviewLoads() {
  const video = document.querySelector("#source");
  let current = video.src;
  Object.defineProperty(video, "src", {
    get: () => current,
    set(url) {
      current = url;
      queueMicrotask(() => video.dispatchEvent(new Event("error")));
    },
  });
}

async function assertMp4(page, width, height) {
  await page.waitForFunction(() => !document.querySelector("#download").hidden || document.querySelector("#status").classList.contains("error"), null, { timeout: 60000 });
  assert(await page.locator("#download").isVisible(), await page.locator("#status").textContent());
  const download = page.waitForEvent("download");
  await page.locator("#download").click();
  const bytes = await readFile(await (await download).path());
  const input = new Input({ formats: ALL_FORMATS, source: new BlobSource(new Blob([bytes])) });
  try {
    const video = await input.getPrimaryVideoTrack();
    const audio = await input.getPrimaryAudioTrack();
    assert(video && audio, "Video and original audio must both be present");
    assert.equal(await video.getCodec(), "avc");
    assert.equal(await audio.getCodec(), "aac");
    assert.equal(await video.getDisplayWidth(), width);
    assert.equal(await video.getDisplayHeight(), height);
    assert(Math.abs(await input.computeDuration() - 5) < .4, "Export should retain the clip duration");
  } finally {
    input.dispose();
  }
}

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
  await page.locator("#preview").press("ArrowRight");
  const zoomReset = page.getByRole("button", { name: "100%に戻す" });
  assert(await zoomReset.isDisabled());
  await page.locator("#zoom").fill("163");
  assert.equal(await page.locator("#zoom-value").textContent(), "163%");
  await zoomReset.tap();
  assert.equal(await page.locator("#zoom").inputValue(), "100");
  assert.equal(await page.locator("#zoom-value").textContent(), "100%");
  assert(await zoomReset.isDisabled());
  assert(await page.locator("input[name=ratio][value='1:1']").isChecked());
  assert.equal(await page.locator("#size").inputValue(), "480");
  assert(await page.locator("input[name=color][value='#ffffff']").isChecked());
  assert(await page.locator("#center-button").isEnabled());
  await page.waitForFunction(() => {
    const ctx = document.querySelector("#preview").getContext("2d");
    return document.querySelector("#source").readyState >= 2 && ctx.getImageData(0, 0, 1, 1).data[0] === 255;
  });
  // Export succeeded in this case, but Android can fail to reopen its media preview.
  await page.evaluate(failPreviewLoads);
  await page.locator("#export").click();
  await assertMp4(page, 480, 480);
  await page.getByText(/静止画プレビュー/).waitFor();
  assert.equal(await page.locator("#file-name").textContent(), "sample.mp4");
  assert.match(await page.locator("#status").textContent(), /書き出し完了/);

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
  await assertMp4(page, 480, 854);
  console.log("Compatibility mode recovered a codec runtime failure and saved a vertical H.264/AAC MP4.");

  await page.reload();
  await page.evaluate(failPreviewLoads);
  await page.locator("#file").setInputFiles("public/assets/sample.mp4");
  await page.getByText(/静止画プレビュー/).waitFor({ timeout: 60000 });
  assert(await page.locator("#play").isDisabled());
  await page.locator("#size").selectOption("480");
  await page.locator("#export").click();
  await assertMp4(page, 480, 854);
  assert.match(await page.locator("#status").textContent(), /書き出し完了/);
  console.log("Initial preview failure retained an editable still and allowed MP4 export.");
} finally {
  await browser.close();
  server.close();
}
