# VideoResizer Web

動画を選び、出力のアスペクト比、解像度、配置と余白を調整してMP4を保存するスマホ向けPWAです。動画ファイルはブラウザ内で処理されます。

アプリはWebCodecsを使い、H.264で動画を書き出します。H.264エンコードに対応するiPhoneのSafari、AndroidやPCのChromeなどが対象です。入力はブラウザとWebCodecsで利用できるコーデックに依存します。音声は互換性のあるAACを引き継ぎ、別形式の音声はブラウザでAACに変換できる場合に保持します。長い動画は書き出し用のメモリを多く消費します。

## ビルド

Node.js 24で `web/` から実行します。

```sh
npm ci
npm run build
```

`dist/` をHTTPS対応の静的ホストから配信します。Service Workerとマニフェストにより、初回の読み込み後はオフラインでも利用できます。ローカルではlocalhostから配信できます。Chromeをインストールした環境で `npm run test:browser` を実行すると、スマホ幅の表示、音声付きMP4の書き出しとオフライン起動を検証します。

## サードパーティ

- Mediabunny 1.66.5を使って動画を読み書きします。ライセンスはMPL-2.0で、配布の `MPL-2.0.txt` に収録しています。[対応するソース](https://github.com/Vanilagy/mediabunny/tree/v1.66.5)
- サンプル動画とポスターにMDNのCC0サンプルを使用しています。[動画](https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4) · [ソース](https://github.com/mdn/interactive-examples/tree/main/live-examples/media/cc0-videos)
