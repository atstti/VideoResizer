import { FFmpeg } from "@ffmpeg/ffmpeg";
import { outputSize } from "./composition.js";

const assets = new URL(`../compat/${__FFMPEG_CORE_VERSION__}/`, import.meta.url);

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
    "-hide_banner", "-i", "/input/source", "-filter_complex_threads", "1", "-filter_complex", graph,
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

export async function exportSoftware(file, settings, signal, onProgress) {
  const wasm = URL.createObjectURL(await fetchCore(signal));
  const ffmpeg = new FFmpeg();
  const terminate = () => ffmpeg.terminate();
  let diagnostic = "";
  signal.addEventListener("abort", terminate, { once: true });
  try {
    signal.throwIfAborted();
    await ffmpeg.load({
      classWorkerURL: new URL("worker.js", assets).href,
      coreURL: new URL("ffmpeg-core.js", assets).href,
      wasmURL: wasm,
    });
    ffmpeg.on("log", ({ message }) => { diagnostic = `${diagnostic}\n${message}`.slice(-3600); });
    ffmpeg.on("progress", ({ progress }) => {
      if (Number.isFinite(progress)) onProgress(Math.max(0, Math.min(1, progress)));
    });
    await ffmpeg.createDir("/input");
    const mounted = await ffmpeg.mount("WORKERFS", { files: [new File([file], "source")] }, "/input");
    if (!mounted) throw new Error("Cannot mount input video");
    onProgress(0);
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
  } finally {
    signal.removeEventListener("abort", terminate);
    terminate();
    URL.revokeObjectURL(wasm);
  }
}
