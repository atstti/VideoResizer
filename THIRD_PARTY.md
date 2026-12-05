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

## その他

- [Pillowのライセンス](https://github.com/python-pillow/Pillow/blob/main/LICENSE)
- [PyInstallerのライセンスとブートローダー例外](https://pyinstaller.org/en/stable/license.html)
- [Pythonのライセンス](https://docs.python.org/3/license.html)
