import { DEFAULT_SETTINGS, outputSize, paint } from "./composition.js";

const byId = (id) => document.getElementById(id);
const source = byId("source");
const preview = byId("preview");
const context = preview.getContext("2d", { alpha: false });
const frame = byId("preview-frame");
const filePicker = byId("file");
const dropArea = byId("drop-area");
const settingsContent = byId("settings-content");
const zoom = byId("zoom");
const zoomReset = byId("zoom-reset");
const seek = byId("seek");
const play = byId("play");
const status = byId("status");
const progress = byId("progress");
const exportButton = byId("export");
const download = byId("download");
const share = byId("share");
const cancel = byId("cancel");
const sampleButton = byId("sample-button");
const replaceButton = byId("replace-button");
const smallScreen = matchMedia("(max-width: 680px)");
let settings = { ...DEFAULT_SETTINGS };
let file = null;
let sourceUrl = "";
let resultUrl = "";
let result = null;
let job = null;
let media = null;
let nativePreview = false;
let stillFrame = null;
let inspection = null;
let playback = 0;
let drag = null;
let loadToken = 0;
let restoreTime = null;
let deferredInstall = null;

function report(message, error = false) {
  status.textContent = message;
  status.classList.toggle("error", error);
}

function clearResult() {
  if (resultUrl) URL.revokeObjectURL(resultUrl);
  result = null;
  resultUrl = "";
  download.hidden = true;
  download.removeAttribute("href");
  share.hidden = true;
  exportButton.hidden = false;
}

function formatTime(seconds) {
  const whole = Math.max(0, Math.floor(seconds || 0));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

function syncPlacementActions() {
  zoomReset.disabled = !!job || settings.zoom === DEFAULT_SETTINGS.zoom;
  byId("center-button").disabled = !!job || !(settings.x || settings.y);
}

function syncActions() {
  exportButton.disabled = !media || !!job;
  seek.disabled = !nativePreview || !media?.duration || !!job;
  play.disabled = !nativePreview || !!job;
  filePicker.disabled = !!job;
  replaceButton.disabled = !!job;
  byId("open-button").disabled = !!job;
  byId("reset").disabled = !!job;
  syncPlacementActions();
  for (const control of settingsContent.querySelectorAll("input, select")) control.disabled = !!job;
}

function refreshTime() {
  const duration = media?.duration ?? 0;
  seek.max = String(duration || 1);
  const position = nativePreview ? source.currentTime : restoreTime ?? 0;
  seek.value = String(position || 0);
  byId("time").textContent = `${formatTime(position)} / ${formatTime(duration)}`;
}

function render() {
  if (!context || !media) return;
  const image = nativePreview && source.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA ? source : stillFrame;
  paint(context, preview.width, preview.height, media.width, media.height, settings,
    (x, y, w, h) => { if (image) context.drawImage(image, x, y, w, h); });
}

function rememberFrame() {
  if (!nativePreview || source.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return;
  const snapshot = document.createElement("canvas");
  const scale = Math.min(1, 720 / Math.max(source.videoWidth, source.videoHeight));
  snapshot.width = Math.max(1, Math.round(source.videoWidth * scale));
  snapshot.height = Math.max(1, Math.round(source.videoHeight * scale));
  const painter = snapshot.getContext("2d");
  if (painter) {
    try { painter.drawImage(source, 0, 0, snapshot.width, snapshot.height); }
    catch { return; }
    stillFrame?.close?.();
    stillFrame = snapshot;
  }
}

function resizePreview() {
  const { width, height } = outputSize(settings);
  const mobile = smallScreen.matches;
  const maxHeight = mobile ? 290 : 348;
  const scale = Math.min(1, 720 / Math.max(width, height));
  preview.width = Math.round(width * scale);
  preview.height = Math.round(height * scale);
  frame.style.setProperty("--frame-width", `${maxHeight * width / height}px`);
  frame.style.setProperty("--frame-ratio", `${width} / ${height}`);
  byId("preview-size").textContent = `${width} × ${height}`;
  render();
}

function settingsChanged(changes, { sizeChanged = false } = {}) {
  settings = { ...settings, ...changes };
  clearResult();
  if (media) report("書き出せます");
  if (sizeChanged) resizePreview();
  else render();
  zoom.value = String(settings.zoom);
  byId("zoom-value").textContent = `${settings.zoom}%`;
  syncPlacementActions();
}

function resetSettings() {
  for (const key of ["ratio", "fit", "color"]) {
    settingsContent.querySelector(`[name="${key}"][value="${DEFAULT_SETTINGS[key]}"]`).checked = true;
  }
  byId("size").value = String(DEFAULT_SETTINGS.size);
  byId("audio").checked = DEFAULT_SETTINGS.audio;
  byId("custom-color").closest("label").classList.remove("selected");
  settingsChanged(DEFAULT_SETTINGS, { sizeChanged: true });
}

function loadFile(next) {
  if (!next || job) return;
  loadToken++;
  inspection?.abort();
  inspection = null;
  restoreTime = null;
  sampleButton.disabled = false;
  source.pause();
  if (sourceUrl) URL.revokeObjectURL(sourceUrl);
  nativePreview = false;
  media = null;
  stillFrame?.close?.();
  stillFrame = null;
  preview.hidden = true;
  byId("empty").hidden = false;
  clearResult();
  file = next;
  replaceButton.hidden = false;
  sampleButton.hidden = true;
  byId("empty-label").textContent = "動画を読み込み中";
  byId("file-name").textContent = file.name;
  byId("file-meta").textContent = "読み込み中";
  report("動画を読み込んでいます");
  sourceUrl = URL.createObjectURL(file);
  source.src = sourceUrl;
  source.load();
  syncActions();
}

function showMedia() {
  byId("empty").hidden = true;
  preview.hidden = false;
  const mode = nativePreview ? "" : stillFrame ? " ・ 静止画プレビュー" : " ・ プレビューなし";
  byId("file-meta").textContent = `${media.width} × ${media.height}${media.duration > 0 ? ` ・ ${formatTime(media.duration)}` : ""}${mode}`;
  syncActions();
  refreshTime();
  render();
}

function fileReady() {
  if (!file || job || inspection || source.src !== sourceUrl || !source.videoWidth || !source.videoHeight) return;
  nativePreview = true;
  media = {
    width: source.videoWidth, height: source.videoHeight,
    duration: Number.isFinite(source.duration) ? source.duration : 0,
  };
  if (restoreTime !== null) {
    if (restoreTime > 0 && media.duration) source.currentTime = Math.min(restoreTime, media.duration);
    restoreTime = null;
  } else {
    report("書き出せます");
  }
  showMedia();
}

async function fileUnavailable() {
  if (!file || job || inspection || source.src !== sourceUrl) return;
  nativePreview = false;
  restoreTime = null;
  if (media) {
    // A playback error must not discard the original file or overwrite an export result.
    showMedia();
    return;
  }

  const pending = new AbortController();
  inspection = pending;
  const selected = file;
  byId("file-meta").textContent = "互換モードで読み込み中";
  report("端末内の互換モードで動画を読み込んでいます");
  try {
    const { inspectSoftware } = await import("./software.js");
    const { poster, ...info } = await inspectSoftware(selected, pending.signal);
    const thumbnail = poster ? await createImageBitmap(poster).catch(() => null) : null;
    if (inspection !== pending || pending.signal.aborted) {
      thumbnail?.close();
      return;
    }
    stillFrame = thumbnail;
    media = info;
    showMedia();
    report("互換モードで書き出せます");
  } catch (error) {
    if (inspection !== pending || pending.signal.aborted) return;
    byId("file-meta").textContent = "読み込みエラー";
    byId("empty-label").textContent = "別の動画を選んでください";
    sampleButton.hidden = false;
    report(error.message || "互換モードで動画を読み込めませんでした。", true);
    console.error(error);
  } finally {
    if (inspection === pending) inspection = null;
  }
}

source.addEventListener("loadedmetadata", fileReady);
source.addEventListener("loadeddata", () => {
  rememberFrame();
  render();
});
source.addEventListener("seeked", render);
source.addEventListener("timeupdate", refreshTime);
source.addEventListener("error", fileUnavailable);
source.addEventListener("play", () => {
  play.classList.add("playing");
  play.setAttribute("aria-label", "一時停止");
  const tick = () => {
    render();
    if (!source.paused && !source.ended) playback = requestAnimationFrame(tick);
  };
  cancelAnimationFrame(playback);
  playback = requestAnimationFrame(tick);
});
source.addEventListener("pause", () => {
  play.classList.remove("playing");
  play.setAttribute("aria-label", "再生");
  cancelAnimationFrame(playback);
  render();
});
play.addEventListener("click", async () => {
  if (!source.paused) source.pause();
  else {
    try { await source.play(); }
    catch { void fileUnavailable(); }
  }
});
seek.addEventListener("input", () => { if (nativePreview) source.currentTime = Number(seek.value); });

byId("open-button").addEventListener("click", () => filePicker.click());
replaceButton.addEventListener("click", () => filePicker.click());
filePicker.addEventListener("change", () => {
  loadFile(filePicker.files[0]);
  filePicker.value = "";
});
sampleButton.addEventListener("click", async () => {
  const token = ++loadToken;
  sampleButton.disabled = true;
  report("サンプルを読み込んでいます");
  try {
    const response = await fetch(new URL("./assets/sample.mp4", import.meta.url));
    if (!response.ok) throw new Error("Sample could not be loaded");
    const sample = await response.blob();
    if (token === loadToken) loadFile(new File([sample], "サンプル.mp4", { type: "video/mp4" }));
  } catch {
    if (token === loadToken) report("サンプルを読み込めませんでした。", true);
  } finally {
    sampleButton.disabled = false;
  }
});

for (const event of ["dragover", "dragenter"]) {
  document.addEventListener(event, (e) => {
    if (e.dataTransfer.types.includes("Files")) {
      e.preventDefault();
      e.dataTransfer.dropEffect = job ? "none" : "copy";
    }
  });
  dropArea.addEventListener(event, (e) => {
    if (!job && e.dataTransfer.types.includes("Files")) dropArea.classList.add("dragging");
  });
}
dropArea.addEventListener("dragleave", (e) => {
  if (!dropArea.contains(e.relatedTarget)) dropArea.classList.remove("dragging");
});
document.addEventListener("drop", (e) => {
  if (!e.dataTransfer.files.length) return;
  e.preventDefault();
  dropArea.classList.remove("dragging");
  loadFile(e.dataTransfer.files[0]);
});

settingsContent.addEventListener("change", (e) => {
  const input = e.target;
  if (input.name === "ratio") settingsChanged({ ratio: input.value }, { sizeChanged: true });
  else if (input.name === "fit") settingsChanged({ fit: input.value });
  else if (input.name === "color") {
    byId("custom-color").closest("label").classList.remove("selected");
    settingsChanged({ color: input.value });
  } else if (input.id === "size") settingsChanged({ size: Number(input.value) }, { sizeChanged: true });
  else if (input.id === "audio") {
    source.muted = !input.checked;
    settingsChanged({ audio: input.checked });
  }
});
byId("custom-color").addEventListener("input", (e) => {
  for (const radio of settingsContent.querySelectorAll('[name="color"]')) radio.checked = false;
  e.target.closest("label").classList.add("selected");
  settingsChanged({ color: e.target.value });
});
zoom.addEventListener("input", () => settingsChanged({ zoom: Number(zoom.value) }));
zoomReset.addEventListener("click", () => settingsChanged({ zoom: DEFAULT_SETTINGS.zoom }));
byId("reset").addEventListener("click", () => { source.muted = false; resetSettings(); });
byId("center-button").addEventListener("click", () => settingsChanged({ x: 0, y: 0 }));

const limitOffset = (value) => Math.max(-2, Math.min(2, value));
preview.addEventListener("pointerdown", (e) => {
  if (!media || job || !e.isPrimary || e.button !== 0) return;
  preview.setPointerCapture(e.pointerId);
  drag = { id: e.pointerId, startX: e.clientX, startY: e.clientY, x: settings.x, y: settings.y };
});
preview.addEventListener("pointermove", (e) => {
  if (!drag || job || drag.id !== e.pointerId) return;
  const bounds = preview.getBoundingClientRect();
  settingsChanged({
    x: limitOffset(drag.x + (e.clientX - drag.startX) / bounds.width),
    y: limitOffset(drag.y + (e.clientY - drag.startY) / bounds.height),
  });
});
preview.addEventListener("lostpointercapture", () => { drag = null; });
preview.addEventListener("keydown", (e) => {
  const vector = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
  if (!vector || !media || job) return;
  e.preventDefault();
  const step = e.shiftKey ? .07 : .02;
  settingsChanged({ x: limitOffset(settings.x + vector[0] * step), y: limitOffset(settings.y + vector[1] * step) });
});

exportButton.addEventListener("click", async () => {
  if (!media || !file || job) return;
  clearResult();
  const resumePreview = nativePreview;
  const position = source.currentTime;
  if (resumePreview) {
    rememberFrame();
    source.pause();
    nativePreview = false;
    // Release the preview decoder before opening another decoder on mobile devices.
    source.removeAttribute("src");
    source.load();
  }
  job = new AbortController();
  const selection = file;
  const options = { ...settings };
  let lock;
  let compatibility = false;
  syncActions();
  cancel.hidden = false;
  cancel.disabled = false;
  progress.hidden = false;
  progress.value = 0;
  report("書き出しを準備しています");
  try {
    lock = await navigator.wakeLock?.request("screen").catch(() => null);
    const { exportVideo } = await import("./export.js");
    const blob = await exportVideo(selection, options, job.signal, {
      useCompatibility: !resumePreview,
      onProgress(fraction) {
        if (job.signal.aborted) return;
        progress.value = fraction;
        const mode = compatibility ? "互換モードで書き出し中" : "書き出し中";
        report(`${Math.floor(Math.min(fraction, .99) * 100)}% ${mode}。画面を開いたままにしてください。`);
      },
      onCompatibility() {
        compatibility = true;
        progress.removeAttribute("value");
        report("端末内の互換モードに切り替えています");
      },
    });
    const name = selection.name.replace(/\.[^.]+$/, "") || "動画";
    const { width, height } = outputSize(options);
    result = new File([blob], `${name}-${width}x${height}.mp4`, { type: "video/mp4" });
    resultUrl = URL.createObjectURL(result);
    download.href = resultUrl;
    download.download = result.name;
    download.hidden = false;
    share.hidden = !navigator.canShare?.({ files: [result] });
    exportButton.hidden = true;
    report("書き出し完了。MP4を保存できます。");
  } catch (error) {
    if (job.signal.aborted) report("書き出しを中止しました");
    else {
      const { ExportIssue } = await import("./export.js").catch(() => ({}));
      report(ExportIssue && error instanceof ExportIssue ? error.message : "書き出しに失敗しました。動画や解像度を変えてお試しください。", true);
      console.error(error);
    }
  } finally {
    if (lock) void lock.release().catch(() => {});
    job = null;
    cancel.hidden = true;
    progress.hidden = true;
    if (resumePreview) {
      restoreTime = position;
      URL.revokeObjectURL(sourceUrl);
      sourceUrl = URL.createObjectURL(selection);
      source.src = sourceUrl;
      source.load();
    }
    syncActions();
  }
});
cancel.addEventListener("click", () => {
  job?.abort();
  cancel.disabled = true;
  report("書き出しを中止しています");
});
share.addEventListener("click", async () => {
  if (!result) return;
  try { await navigator.share({ files: [result] }); }
  catch (error) { if (error.name !== "AbortError") report("共有できませんでした。MP4を保存できます。", true); }
});

window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  deferredInstall = event;
});
byId("install-button").addEventListener("click", async () => {
  if (!deferredInstall) return byId("install-dialog").showModal();
  const prompt = deferredInstall;
  deferredInstall = null;
  await prompt.prompt();
});
window.addEventListener("appinstalled", () => { byId("install-button").hidden = true; });
if (matchMedia("(display-mode: standalone)").matches || navigator.standalone) byId("install-button").hidden = true;
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register(new URL("./sw.js", import.meta.url)).catch(console.warn);
}
smallScreen.addEventListener("change", resizePreview);
resizePreview();
syncActions();
