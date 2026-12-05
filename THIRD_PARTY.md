# サードパーティコンポーネント

VideoResizerの配布物は、依存ライブラリを外部共有ライブラリまたはパッケージ内の別ファイルとして配置します。Windows版では `_internal`、macOS版ではアプリバンドル内の `Contents/Frameworks` と `Contents/Resources` を参照してください。

## Qt / Qt for Python

PySide6、Shiboken6、Qtの 6.12.1 を使用しています。Qt for Pythonの提供する LGPL-3.0 の条件は `licenses/LGPL-3.0.txt` と `licenses/GPL-3.0.txt` を参照してください。

- [Qt 6.12.1の対応ソースと各モジュールのライセンス](https://download.qt.io/official_releases/qt/6.12/6.12.1/)
- [Qt for Python 6.12.1の対応ソース](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/)

## Qt Multimediaが使用するFFmpeg

Qt Multimediaのプレビュー再生用に、Qt for Python 6.12.1のホイールが提供する **FFmpeg 9.0.2** の共有ライブラリが配布物に含まれます。FFmpegはFFmpeg開発者各位の著作物です。Qt提供ビルドのライセンスは **LGPL 2.1以降**で、本文は `licenses/LGPL-2.1.txt` に収録しています。対応ソースとQtによるビルド設定を次の場所で入手できます。

- [FFmpeg 9.0.2の対応ソース一式](https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.gz)
- [Qt 6.12.1のFFmpeg共通ビルド設定](https://github.com/qt/qt5/blob/v6.12.1/coin/provisioning/common/shared/ffmpeg_config_options.txt)
- [Qt 6.12.1のmacOS向けビルド手順](https://github.com/qt/qt5/blob/v6.12.1/coin/provisioning/common/macos/install-ffmpeg-macos.sh)
- [Qt 6.12.1のWindows向けビルド手順](https://github.com/qt/qt5/blob/v6.12.1/coin/provisioning/common/windows/install-ffmpeg-common.ps1)

上記コンポーネントの改変版は、互換性のあるPython、PySide6、FFmpeg共有ライブラリを用意し、このリポジトリのソースからアプリを起動または再パッケージして使用できます。配布物のQt Multimedia用共有ライブラリと、ユーザーがインストールする書き出し用の `ffmpeg` および `ffprobe` は別のコンポーネントです。

## 動画変換用のFFmpegとFFprobe

配布版には、`scripts/build-ffmpeg.sh` でビルドした **FFmpeg 9.0.2** と **FFprobe 9.0.2** が含まれます。独立した実行ファイルとして配置し、VideoResizerから別プロセスで起動します。libx264とlibx265を含むこのビルドは **GPL-2.0以降**です。配布物中の `FFmpeg-Licenses` にFFmpegと各依存コンポーネントのライセンスを収録しています。

同じGitHub Actions実行の成果物 **VideoResizer-FFmpeg-sources.tar.gz** に、実行ファイルに対応するソース、ビルドスクリプト、取得先とハッシュの一覧を収録しています。元のファイルは [ソースの一覧](scripts/ffmpeg-sources.txt) の取得先からも入手できます。Windowsで使うAMFヘッダーは [AMF v1.5.3](https://github.com/GPUOpen-LibrariesAndSDKs/AMF/tree/57ee0cfb0e1a08d9041f77435653794c1b012be0) のものです。

## AI超解像

Real-ESRGANの `realesr-general-x4v3.pth` を、SRVGGNetCompact（64特徴、32中間畳み込み層、PReLU、4倍）で読み込み、PyTorch 2.7.1で入力画像の幅と高さが可変のONNX（opset 17）に変換しています。モデルはBSD-3-Clauseで、本文は `licenses/Real-ESRGAN.txt` に収録しています。[公開ウェイト](https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.2.5.0) · [モデル定義](https://github.com/xinntao/Real-ESRGAN/blob/a4abfb2979a7bbff3f69f58f58ae324608821e27/realesrgan/archs/srvgg_arch.py)

- 元のウェイトのSHA-256 `8dc7edb9ac80ccdc30c3a5dca6616509367f05fbc184ad95b731f05bece96292`
- 配布するONNXのSHA-256 `d2036e16155289abea3b682f000ea24719b1e6c1ccd80d3a74fc80499e9171d2`

推論にはONNX Runtime 1.24.4とNumPyを使用します。それぞれのライセンス通知は配布物の `onnxruntime` と `numpy-*.dist-info` に収録しています。[ONNX Runtimeのソース](https://github.com/microsoft/onnxruntime/tree/v1.24.4) · [NumPyのライセンス](https://numpy.org/doc/stable/license.html)

フレームのタイムスタンプを保持するため、PyAV 17.1.0のホイールに含まれるFFmpeg 8.1.1共有ライブラリを使用します。PyAVのライセンスは `av-*.dist-info`、FFmpegのLGPL 3以降の本文は `licenses/LGPL-3.0.txt` と `licenses/GPL-3.0.txt` に収録しています。互換性のある改変版はアプリのソースから再パッケージできます。[PyAVのソース](https://github.com/PyAV-Org/PyAV/tree/v17.1.0) · [FFmpegの対応ソース](https://ffmpeg.org/releases/ffmpeg-8.1.1.tar.xz) · [ビルド設定と依存ライブラリの取得先](https://github.com/PyAV-Org/pyav-ffmpeg/tree/8.1.1-2)

## その他

- [Pillowのライセンス](https://github.com/python-pillow/Pillow/blob/main/LICENSE)
- [PyInstallerのライセンスとブートローダー例外](https://pyinstaller.org/en/stable/license.html)
- [Pythonのライセンス](https://docs.python.org/3/license.html)
