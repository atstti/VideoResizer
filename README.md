# VideoResizer

VideoResizer は、任意のキャンバスに動画を配置し、SNS投稿用の縦長、横長、正方形などの形式に書き出すデスクトップアプリです。動画と設定はローカルで処理します。セットアップ後の利用にインターネット接続は不要です。画面右上のアプリ設定から日本語と英語を切り替えられます。

## スマホ向けWeb版

Web版は `web/` にあります。9:16、16:9、1:1、4:5の比率を選び、動画の配置・拡大率・余白の色を調整して、ブラウザ内でH.264のMP4に変換できます。動画は端末内で処理されます。対応ブラウザからホーム画面へ追加できます。[Web版の起動と対応環境](web/README.md)

## インストール

対象は **macOS Apple Silicon** と **Windows x64** です。配布版には書き出し用のFFmpegとFFprobeを同梱しています。

| 環境 | 起動方法 |
| --- | --- |
| macOS arm64 | DMGを開き、ウィンドウ内の `VideoResizer.app` を同じウィンドウの `Applications` リンクへドラッグします。その後、アプリケーションフォルダの `VideoResizer.app` を開きます。ZIP版は一度展開して `VideoResizer.app` を開きます。 |
| Windows x64 | ZIPを右クリックして「すべて展開」を選び、`VideoResizer` フォルダ内の `VideoResizer.exe` を起動します。同じフォルダの `_internal` にはアプリが使うファイルが入っています。 |

[GitHub Releases](https://github.com/atstti/VideoResizer/releases/latest) から、OSに合うファイルを取得できます。独自のFFmpegを使う場合は、`VIDEORESIZER_FFMPEG_DIR` に `ffmpeg` と `ffprobe` があるディレクトリを指定できます。

CIの配布物は開発者署名・公証なしで生成されます。macOSではGatekeeper、WindowsではMicrosoft Defender SmartScreenの警告が表示されることがあります。入手元を確認したうえで、macOSなら「システム設定 → プライバシーとセキュリティ」の「このまま開く」、WindowsならSmartScreenの「詳細情報 → 実行」を使えます。組織の管理ポリシーによってはこの操作が制限されます。

### ソースから起動

Python 3.12とFFmpeg 7.0以降を使います。FFmpegとFFprobeを `PATH` に追加するか、プロジェクトの `bin` に置いてください。macOSでは `brew install ffmpeg` でも用意できます。

macOS

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m videoresizer
```

Windows PowerShell

```powershell
py -3.12-64 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m videoresizer
```

引数に動画ファイルを指定して起動することもできます。

## 使い方

1. **動画を開く**を選ぶか、MP4、MOV、MKV、AVI、WebM、M4V、MXF、TS、MPEGなどのローカルファイルをドロップします。プレビュー右上の情報ボタンで解像度、フレームレート、回転、SAR/DAR、色、音声トラックなどを確認できます。
2. **キャンバス**で投稿先に合う比率と解像度を選択します。独自の幅・高さも指定できます。出力寸法は 2〜8192 px の偶数で指定します。低解像度の動画を拡大するときは、**アップスケール → AI超解像（高負荷）** を選ぶと、Real-ESRGAN が映像の細部を推定します。**ノイズ・輪郭補正** はブロックノイズを抑えながら輪郭を整える軽量なモードです。初期設定は **標準** です。
3. **配置モード**を選び、プレビュー上のドラッグとホイール、または拡大率・X/Y欄で調整します。X/Yの原点は中央配置で、右と下が正です。100%は選択した配置モードの基準サイズです。MANUALは直前のモードの基準サイズを引き継ぎます。ORIGINALは、入力の非正方形ピクセルや回転メタデータを補正した表示サイズを使用します。
4. **背景**で単色、縦グラデーション、背景画像、または動画を使ったぼかしを選びます。背景画像は縦横比を保ったままキャンバス全面を覆うように中央で切り抜きます。
5. **書き出し設定**でコンテナ、コーデック、品質、フレームレート、音声、出力先を設定し、**書き出し**を押します。MP4はH.264とHEVC、MOVはそれらとProRes 422の各プロファイルを選択できます。音声の「元音声を維持」は互換トラックをコピーし、残りをAACに変換します。同名出力には連番が付きます。
6. **変換キュー**では、複数ファイルに共通設定を適用するか、選択ごとに個別設定を指定できます。「一括書き出し」で未完了の項目を処理し、「失敗を再処理」で失敗項目のみを再実行できます。ファイル名に `{name}`、`{ratio}`、`{width}`、`{height}` を使えます。
7. **プリセット → 現在の設定を保存**から設定を登録できます。前回の共通設定、出力先、ウィンドウサイズ、言語が JSON に保存されます。ファイルはOSのアプリ設定ディレクトリ内の `settings.json` です。

再生コントロールでシーク、停止、ループ、コマ送り、音量調整を行えます。中央線、セーフエリア、範囲枠はプレビュー表示用です。上下左右の反転、90度回転、Undo/Redoも利用できます。

## プレビューとエンコード

FFmpegが縮小した動画フレームを少数ずつ読み込み、Qtが共通のピクセル座標で合成します。書き出しは元の解像度の素材からFFmpegで処理します。プレビュー再生は負荷を抑えるため24 fpsで、縮小時の補間、ぼかしの近似、コーデックによる色差でプレビューと最終画素に差が出る場合があります。書き出しのフレームレートを「元動画と同じ」にすると、入力のフレームタイムスタンプを引き継ぎます。

アップスケールは、配置後の動画部分を拡大する場合に適用されます。ノイズ・輪郭補正のプレビューには軽量な近似処理を使います。AI超解像は書き出し時に適用され、入力は921,600画素以下かつ長辺1920 px以下に対応します。使用可能な環境では、WindowsでDirectML、macOSでCore MLを使います。CPUでは処理に時間がかかります。アップスケールとハードウェアエンコードは併用できます。

PQ/HLGやHDRメタデータを検出した素材は読み込み時に警告し、書き出しを止めます。VideoToolbox、NVENC、Quick Sync Video、AMFは、FFmpegの対応と短い試験エンコードの両方で確認します。Windowsでは「自動」を選ぶとテスト書き出しに成功した方式から順に試します。書き出し設定の「エンコーダーの診断」で、方式ごとの検出結果を確認できます。同梱FFmpegでNVIDIA NVENCを使う場合、Windows版NVIDIAドライバー551.76以降が必要です。ハードウェア書き出しに失敗した場合は、詳細を確認し、同じジョブをCPUで再試行できます。Qt Multimediaで再生できる音声は、再生中のプレビューで聞けます。

## テストとパッケージのビルド

ソースから起動できる環境で、仮想環境のPythonを使います。

```sh
python -m pip install -r requirements-build.txt
python -m unittest discover -s tests -v
python -m PyInstaller --noconfirm VideoResizer.spec
```

テストはローカル生成した動画で実施します。対象はFIT/FILL、縦横変換、位置・拡大、高画質アップスケール、キャンバス外、背景、回転・SAR、VFR、音声トラック、SDRタグ、4K、日本語と空白のあるパス、キャンセル・異常終了、上書き防止、GUIプレビューと書き出しです。

| ビルド環境 | 生成物 |
| --- | --- |
| macOS Apple Silicon | `dist/VideoResizer.app`。CIではDMGとアプリのZIPも作成します。 |
| Windows x64 | `dist/VideoResizer/VideoResizer.exe` と実行時ライブラリ。CIではフォルダ全体をポータブルZIPにします。 |

配布版の作成手順は `.github/workflows/build.yml` にあります。スクリプト `scripts/build-ffmpeg.sh` は、指定されたソースから `bin` にFFmpegとFFprobeをビルドします。GitHub Actionsは各OSでパッケージから起動し、ドラッグ＆ドロップ、ファイル選択、MP4書き出しを検証します。対応ソースとライセンスは [THIRD_PARTY.md](THIRD_PARTY.md) を参照してください。
