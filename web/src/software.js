import { FFmpeg } from "@ffmpeg/ffmpeg";
import { outputSize } from "./composition.js";

const assets = new URL(`../compat/${__FFMPEG_CORE_VERSION__}/`, import.meta.url);
const input = "/input/source";

function command(settings) {
  const { width, height } = outputSize(settings);
  const color = `0x${settings.color.slice(1)}`;
  const fit = settings.fit === "fit" ? "min" : "max";
  const scale = `${settings.zoom / 100}*${fit}(${width}/(iw*sar),${height}/ih)`;
  const graph = [
    "[0:V:0]split[base][image]",
    `[base]scale=2:2:flags=neighbor,drawbox=c=${color}:t=fill,pad=${width}:${height}:0:0:${color},setsar=1[background]`,
    `[image]scale='max(2,2*round(iw*sar*${scale}/2))':'max(2,2*round(ih*${scale}/2))',setsar=1[foreground]`,
    `[background][foreground]overlay=x='(W-w)/2+${settings.x * width}':y='(H-h)/2+${settings.y * height}':shortest=1,setsar=1[video]`,
  ].join(";");
  const audio = settings.audio ? ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "160k"] : ["-an"];
  return [
    "-hide_banner", "-i", input, "-filter_complex_threads", "1", "-filter_complex", graph,
    "-map", "[video]", ...audio, "-map_metadata", "-1", "-map_chapters", "-1",
    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-threads", "1", "-pix_fmt", "yuv420p",
    "-fps_mode", "passthrough", "output.mp4",
  ];
}

async function fetchCore(signal) {
  try {
    const response = await fetch(new URL("ffmpeg-core.wasm.gz", assets), { signal });
    if (!response.ok || !response.body) throw new Error(`HTTP ${response.status}`);
    const uncompressed = response.body.pipeThrough(new DecompressionStream("gzip"));
    return await new Response(uncompressed, { headers: { "Content-Type": "application/wasm" } }).blob();
  } catch (error) {
    signal.throwIfAborted();
    throw new Error("互換モードを読み込めませんでした。オンラインでページを開き直してください。", { cause: error });
  }
}

async function withSource(file, signal, run) {
  const wasm = URL.createObjectURL(await fetchCore(signal));
  const ffmpeg = new FFmpeg();
  const terminate = () => ffmpeg.terminate();
  signal.addEventListener("abort", terminate, { once: true });
  try {
    signal.throwIfAborted();
    await ffmpeg.load({
      classWorkerURL: new URL("worker.js", assets).href,
      coreURL: new URL("ffmpeg-core.js", assets).href,
      wasmURL: wasm,
    });
    await ffmpeg.createDir("/input");
    const mounted = await ffmpeg.mount("WORKERFS", { files: [new File([file], "source")] }, "/input");
    if (!mounted) throw new Error("端末内の動画ファイルを開けませんでした。");
    return await run(ffmpeg);
  } finally {
    signal.removeEventListener("abort", terminate);
    terminate();
    URL.revokeObjectURL(wasm);
  }
}

export async function inspectSoftware(file, signal) {
  return withSource(file, signal, async (ffmpeg) => {
    const invalid = "互換モードでも、このファイルの映像トラックを読み取れませんでした。";
    // This FFmpeg build can return -1 even with valid ffprobe JSON.
    await ffmpeg.ffprobe([
      "-v", "error", "-select_streams", "V:0", "-show_entries",
      "stream=width,height,sample_aspect_ratio,duration:stream_side_data=rotation:format=duration",
      "-of", "json", "-o", "input.json", input,
    ]);
    let data;
    try { data = JSON.parse(await ffmpeg.readFile("input.json", "utf8")); }
    catch (error) {
      signal.throwIfAborted();
      throw new Error(invalid, { cause: error });
    }
    const video = data.streams?.[0];
    if (!(video?.width > 0 && video.height > 0)) throw new Error(invalid);
    const [numerator, denominator] = (video.sample_aspect_ratio ?? "1:1").split(":").map(Number);
    const sar = numerator > 0 && denominator > 0 ? numerator / denominator : 1;
    const rotation = video.side_data_list?.find((entry) => Number.isFinite(entry.rotation))?.rotation ?? 0;
    const rotated = Math.abs(rotation % 180) === 90;
    const nativeWidth = Math.max(1, Math.round(video.width * sar));
    const width = rotated ? video.height : nativeWidth;
    const height = rotated ? nativeWidth : video.height;
    const duration = [video.duration, data.format?.duration].map(Number).find((s) => Number.isFinite(s) && s > 0) ?? 0;

    // A still from the original file lets the editor remain usable without native playback.
    const scale = "min(1,720/max(iw*sar,ih))";
    const filter = `scale='max(2,2*round(iw*sar*${scale}/2))':'max(2,2*round(ih*${scale}/2))',setsar=1`;
    let poster = null;
    try {
      const code = await ffmpeg.exec([
        "-v", "error", "-i", input, "-map", "0:V:0", "-vf", filter,
        "-frames:v", "1", "-c:v", "mjpeg", "-q:v", "4", "-threads", "1", "preview.jpg",
      ]);
      if (!code) poster = new Blob([await ffmpeg.readFile("preview.jpg")], { type: "image/jpeg" });
    } catch {
      signal.throwIfAborted();
    }
    return { width, height, duration, poster };
  });
}

export async function exportSoftware(file, settings, signal, onProgress) {
  return withSource(file, signal, async (ffmpeg) => {
    let diagnostic = "";
    ffmpeg.on("log", ({ message }) => { diagnostic = `${diagnostic}\n${message}`.slice(-3600); });
    ffmpeg.on("progress", ({ progress }) => {
      if (Number.isFinite(progress)) onProgress(Math.max(0, Math.min(1, progress)));
    });
    onProgress(0);
    try {
      if (await ffmpeg.exec(command(settings))) throw new Error(diagnostic.trim());
      const bytes = await ffmpeg.readFile("output.mp4");
      if (!bytes.byteLength) throw new Error("Empty MP4 output");
      return new Blob([bytes], { type: "video/mp4" });
    } catch (error) {
      signal.throwIfAborted();
      const memory = /out of memory|cannot allocate memory|memory access out of bounds/i.test(`${error} ${diagnostic}`);
      const message = memory
        ? "端末のメモリが不足しました。解像度を下げるか、短い動画でお試しください。"
        : "互換モードでも、この動画をMP4に変換できませんでした。";
      throw new Error(message, { cause: error });
    }
  });
}
