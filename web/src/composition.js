export const DEFAULT_SETTINGS = {
  ratio: "9:16", size: 1080, fit: "fit", x: 0, y: 0, zoom: 100, color: "#000000", audio: true,
};

const even = (value) => 2 * Math.round(value / 2);

export function outputSize({ ratio, size }) {
  const [horizontal, vertical] = ratio.split(":").map(Number);
  return horizontal >= vertical
    ? { width: even(size * horizontal / vertical), height: size }
    : { width: size, height: even(size * vertical / horizontal) };
}

export function placement(width, height, sourceWidth, sourceHeight, settings) {
  const fit = settings.fit === "fit" ? Math.min : Math.max;
  const scale = fit(width / sourceWidth, height / sourceHeight) * settings.zoom / 100;
  const w = sourceWidth * scale;
  const h = sourceHeight * scale;
  return {
    x: (width - w) / 2 + settings.x * width,
    y: (height - h) / 2 + settings.y * height,
    w, h,
  };
}

export function paint(context, width, height, sourceWidth, sourceHeight, settings, draw) {
  const { x, y, w, h } = placement(width, height, sourceWidth, sourceHeight, settings);
  context.fillStyle = settings.color;
  context.fillRect(0, 0, width, height);
  context.imageSmoothingEnabled = true;
  context.imageSmoothingQuality = "high";
  draw(x, y, w, h);
}
