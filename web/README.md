# VideoResizer Web

動画を選び、出力のアスペクト比、解像度、配置と余白を調整してMP4を保存するスマホ向けPWAです。動画ファイルはブラウザ内で処理されます。

アプリはWebCodecsを使い、H.264で動画を書き出します。ブラウザのコーデックで処理に失敗した場合は、FFmpegを使う互換モードで自動的に再試行します。互換モードの初回利用時は約10 MBの変換プログラムを取得します。両方式とも動画は端末内で処理します。音声の保持をオンにすると、互換モードでは最初の音声トラックをAACに変換します。長い動画や高い出力解像度では処理時間や使用メモリが増えます。

ブラウザの動画再生で読み込めない映像も、互換モードが読み取れる形式なら静止画のプレビューで配置を調整し、MP4に書き出せます。

## ビルド

Node.js 24で `web/` から実行します。

```sh
npm ci
npm run build
```

`dist/` をHTTPS対応の静的ホストから配信します。Service Workerとマニフェストにより、初回の読み込み後はオフラインでも利用できます。ローカルではlocalhostから配信できます。Chromeをインストールした環境で `npm run test:browser` を実行すると、スマホ幅の表示、音声付きMP4の書き出しとオフライン起動を検証します。

## サードパーティ

- Mediabunny 1.66.5を使って動画を読み書きします。ライセンスはMPL-2.0で、配布の `MPL-2.0.txt` に収録しています。[対応するソース](https://github.com/Vanilagy/mediabunny/tree/v1.66.5)
- 互換モードは `@ffmpeg/ffmpeg` 0.12.15（MIT）と単一スレッド版 `@ffmpeg/core` 0.12.10（FFmpeg 5.1.4と依存ライブラリを含むGPL-2.0以降）を使います。ライセンスと対応ソースの取得先は配布の `third-party/FFmpeg-wasm.md` にあります。[対応するソースおよびビルド構成](https://github.com/ffmpegwasm/ffmpeg.wasm/tree/v0.12.10)
- サンプル動画とポスターにMDNのCC0サンプルを使用しています。[動画](https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4) · [ソース](https://github.com/mdn/interactive-examples/tree/main/live-examples/media/cc0-videos)
