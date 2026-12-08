# FFmpeg WebAssembly

Compatibility export uses the single-threaded `@ffmpeg/core` 0.12.10 npm distribution, with FFmpeg 5.1.4. The original FFmpeg WebAssembly binary is re-compressed for HTTP distribution and is used as a separate program in a browser worker. The core is distributed under the GNU General Public License version 2 or later. The JavaScript interface from `@ffmpeg/ffmpeg` 0.12.15 is distributed under the MIT License.

- [Core package and source distribution](https://www.npmjs.com/package/@ffmpeg/core/v/0.12.10)
- [Corresponding FFmpeg source](https://github.com/FFmpeg/FFmpeg/tree/n5.1.4)
- [WebAssembly bindings, build scripts, and configuration](https://github.com/ffmpegwasm/ffmpeg.wasm/tree/v0.12.10)
- [Linked libraries, source locations, and exact build options](https://github.com/ffmpegwasm/ffmpeg.wasm/blob/v0.12.10/Dockerfile)
- [JavaScript interface package and source](https://www.npmjs.com/package/@ffmpeg/ffmpeg/v/0.12.15)

The license texts are included as [FFmpeg-GPL-2.0.txt](FFmpeg-GPL-2.0.txt) and [FFmpeg-wasm-MIT.txt](FFmpeg-wasm-MIT.txt).
