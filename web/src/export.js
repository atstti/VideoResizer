import {
  ALL_FORMATS, BlobSource, BufferTarget, Conversion, Input, Mp4OutputFormat, Output, canEncodeVideo,
} from "mediabunny";
import { outputSize, paint } from "./composition.js";

export class ExportIssue extends Error {}

export async function exportVideo(file, settings, signal, { onProgress, onCompatibility, useCompatibility }) {
  if (!useCompatibility) {
    try {
      return await exportNative(file, settings, signal, onProgress);
    } catch (error) {
      signal.throwIfAborted();
      console.warn("Browser encoding failed; retrying with compatibility mode.", error);
    }
  }
  signal.throwIfAborted();
  onCompatibility();
  try {
    const { exportSoftware } = await import("./software.js");
    return await exportSoftware(file, settings, signal, onProgress);
  } catch (fallbackError) {
    signal.throwIfAborted();
    throw new ExportIssue(fallbackError.message || "互換モードでの書き出しに失敗しました。", { cause: fallbackError });
  }
}

async function exportNative(file, settings, signal, onProgress) {
  const { width, height } = outputSize(settings);
  const bitrate = Math.round(6000000 * width * height / (1920 * 1080));
  if (!(await canEncodeVideo("avc", { width, height, bitrate }))) {
    throw new ExportIssue("このブラウザではH.264に書き出せません。iPhoneはSafari、AndroidはChromeでお試しください。");
  }
  signal.throwIfAborted();

  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d", { alpha: false });
  if (!context) throw new ExportIssue("書き出し用の画面を作成できませんでした。");

  const input = new Input({ source: new BlobSource(file), formats: ALL_FORMATS });
  const target = new BufferTarget();
  const output = new Output({ format: new Mp4OutputFormat({ fastStart: false }), target });
  let cancel;
  try {
    const video = await input.getPrimaryVideoTrack();
    if (!video) throw new ExportIssue("動画トラックを読み込めませんでした。");
    const audio = settings.audio ? await input.getPrimaryAudioTrack() : null;
    signal.throwIfAborted();
    const conversion = await Conversion.init({
      input,
      output,
      tracks: "primary",
      tags: {},
      showWarnings: false,
      video: {
        codec: "avc", bitrate, forceTranscode: true, allowTransformationMetadata: false,
        processedWidth: width, processedHeight: height,
        process(sample) {
          paint(context, width, height, sample.displayWidth, sample.displayHeight, settings,
            (x, y, w, h) => sample.draw(context, x, y, w, h));
          return canvas;
        },
      },
      audio: settings.audio ? { codec: "aac" } : { discard: true },
    });
    cancel = () => { void conversion.cancel().catch(() => {}); };
    signal.addEventListener("abort", cancel, { once: true });
    signal.throwIfAborted();
    if (!conversion.isValid || !conversion.utilizedTracks.includes(video)) {
      throw new ExportIssue("この動画をMP4に変換できませんでした。ブラウザで対応している動画コーデックをご確認ください。");
    }
    if (audio && !conversion.utilizedTracks.includes(audio)) {
      throw new ExportIssue("このブラウザでは映像に音声を付けられません。「音声を残す」をオフにすると書き出せます。");
    }

    conversion.onProgress = onProgress;
    await conversion.execute();
    signal.throwIfAborted();
    if (!target.buffer?.byteLength) throw new ExportIssue("書き出した動画が空でした。");
    return new Blob([target.buffer], { type: "video/mp4" });
  } finally {
    if (cancel) signal.removeEventListener("abort", cancel);
    input.dispose();
    canvas.width = 0;
    canvas.height = 0;
  }
}
