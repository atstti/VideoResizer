#!/usr/bin/env bash
# Build CLI tools with static codec dependencies. Run in UCRT64 on Windows.
set -euo pipefail
project="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="${1:-$project/build/ffmpeg}"
mkdir -p "$work"
work="$(cd "$work" && pwd)"
archives="$work/downloads"
prefix="$work/install"
licenses="$project/bin/FFmpeg-Licenses"
jobs="${FFMPEG_BUILD_JOBS:-4}"
mkdir -p "$archives" "$prefix" "$licenses"

platform="$(uname -s)"
windows=false
downloader=curl
ext=
if [[ "$platform" == MINGW* || "$platform" == MSYS* || "$platform" == UCRT* ]]; then
    windows=true
    downloader=/usr/bin/curl
    ext=.exe
fi

unpack() {
    local archive="$1" name="$2"
    mkdir -p "$work/$name"
    tar -xf "$archives/$archive" --strip-components=1 -C "$work/$name"
}

while read -r archive sha url; do
    [[ -n "$archive" && "$archive" != \#* ]] || continue
    if ! $windows && [[ "$archive" == nv-codec-headers.tar.gz || "$archive" == libvpl.tar.gz ]]; then
        continue
    fi
    if [[ ! -f "$archives/$archive" ]]; then
        printf 'Downloading %s\n' "$archive"
        "$downloader" --fail --location --silent --show-error --retry 3 --connect-timeout 20 \
            "${url%$'\r'}" -o "$archives/$archive.part"
        mv "$archives/$archive.part" "$archives/$archive"
    fi
    if [[ "$platform" == Darwin ]]; then
        digest="$(shasum -a 256 "$archives/$archive")"
    else
        digest="$(sha256sum "$archives/$archive")"
    fi
    if [[ "${digest%% *}" != "$sha" ]]; then
        printf 'Invalid SHA-256 for %s\n' "$archive" >&2
        exit 1
    fi
    printf 'Verified %s\n' "$archive"
done < "$project/scripts/ffmpeg-sources.txt"

unpack ffmpeg-9.0.2.tar.xz ffmpeg
unpack x264.tar.gz x264
unpack x265.tar.gz x265
unpack zlib.tar.gz zlib

x264_flags=(--enable-static --disable-cli --disable-opencl)
ffmpeg_flags=(--disable-autodetect --disable-doc)
x265_flags=(-DENABLE_SHARED=OFF -DENABLE_CLI=OFF)
if [[ "$(uname -m)" == x86_64 ]] && ! command -v nasm >/dev/null; then
    x264_flags+=(--disable-asm)
    ffmpeg_flags+=(--disable-x86asm)
    x265_flags+=(-DENABLE_ASSEMBLY=OFF)
fi
if $windows; then
    x264_flags+=(--host=x86_64-w64-mingw32)
    x265_flags+=(-DCMAKE_EXE_LINKER_FLAGS=-static)
    ffmpeg_flags+=(--extra-ldflags=-static --enable-amf --enable-ffnvcodec --enable-nvenc
                   --enable-libvpl --enable-d3d11va --enable-dxva2)
elif [[ "$platform" == Darwin ]]; then
    export MACOSX_DEPLOYMENT_TARGET=13.0
    ffmpeg_flags+=(--enable-videotoolbox --enable-audiotoolbox)
fi

cmake_install() {
    local name="$1" source="$2"
    shift 2
    cmake -S "$source" -B "$work/build-$name" -G Ninja \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_INSTALL_LIBDIR=lib "$@"
    cmake --build "$work/build-$name" --parallel "$jobs"
    cmake --install "$work/build-$name"
}

if [[ ! -f "$prefix/.dependencies-built" ]]; then
    cmake_install zlib "$work/zlib" -DZLIB_BUILD_SHARED=OFF -DZLIB_BUILD_TESTING=OFF -DZLIB_BUILD_EXAMPLES=OFF
    if $windows; then
        # zlib 1.3.2 adds an "s" suffix on Windows, but its pkg-config file still links -lz.
        mv "$prefix/lib/libzs.a" "$prefix/lib/libz.a"
    fi
    (
        cd "$work/x264"
        ./configure --prefix="$prefix" "${x264_flags[@]}"
        make -j"$jobs"
        make install
    )
    cmake_install x265 "$work/x265/source" \
        -DCMAKE_POLICY_VERSION_MINIMUM=3.5 "${x265_flags[@]}"
fi

if $windows; then
    unpack nv-codec-headers.tar.gz nv-codec-headers
    unpack libvpl.tar.gz libvpl
    patch -d "$work/libvpl" -p1 --batch --forward < "$project/scripts/libvpl-ucrt.patch"
    make -C "$work/nv-codec-headers" install PREFIX="$prefix"
    if [[ ! -f "$prefix/.dependencies-built" ]]; then
        cmake_install libvpl "$work/libvpl" -DBUILD_SHARED_LIBS=OFF -DINSTALL_EXAMPLES=OFF -DCXX_LIB=-lstdc++
    fi
    # CMake's implicit link flags can contain options that x265 prefixes with an extra -l.
    sed -i 's/^Libs\.private:.*/Libs.private: -lstdc++ -lwinpthread/' "$prefix/lib/pkgconfig/x265.pc"
    if [[ ! -f "$archives/amf-headers.tar.gz" ]]; then
        amf_commit=57ee0cfb0e1a08d9041f77435653794c1b012be0
        git clone --depth 1 --filter=blob:none --sparse --branch v1.5.3 \
            https://github.com/GPUOpen-LibrariesAndSDKs/AMF.git "$work/amf-checkout"
        git -C "$work/amf-checkout" sparse-checkout set amf/public/include
        test "$(git -C "$work/amf-checkout" rev-parse HEAD)" = "$amf_commit"
        git -C "$work/amf-checkout" archive --format=tar --prefix=amf/ HEAD \
            amf/public/include LICENSE.txt | gzip -n > "$archives/amf-headers.tar.gz"
    fi
    unpack amf-headers.tar.gz amf
    mkdir -p "$prefix/include"
    cp -R "$work/amf/amf/public/include" "$prefix/include/AMF"
    cp "$work/amf/LICENSE.txt" "$licenses/AMF-MIT.txt"
    cp "$work/nv-codec-headers/include/ffnvcodec/nvEncodeAPI.h" "$licenses/NVENC-Header-Notice.h"
    cp "$work/libvpl/LICENSE" "$licenses/oneVPL-MIT.txt"
fi

touch "$prefix/.dependencies-built"
export PKG_CONFIG_PATH="$prefix/lib/pkgconfig"
(
    cd "$work/ffmpeg"
    if ! ./configure --prefix="$prefix" --enable-static --disable-shared \
        --disable-network --disable-ffplay --disable-debug --enable-gpl --enable-zlib \
        --enable-libx264 --enable-libx265 --pkg-config-flags=--static \
        "--extra-cflags=-I$prefix/include" "--extra-libs=-L$prefix/lib" "${ffmpeg_flags[@]}"; then
        tail -120 ffbuild/config.log
        exit 1
    fi
    make -j"$jobs" ffmpeg"$ext" ffprobe"$ext"
    cp "ffmpeg$ext" "ffprobe$ext" "$project/bin/"
)
cp "$work/ffmpeg/COPYING.GPLv2" "$licenses/FFmpeg-GPL-2.0.txt"
cp "$work/ffmpeg/LICENSE.md" "$licenses/FFmpeg-LICENSE.md"
cp "$work/x264/COPYING" "$licenses/x264-GPL-2.0.txt"
cp "$work/x265/COPYING" "$licenses/x265-GPL-2.0.txt"
cp "$work/zlib/LICENSE" "$licenses/zlib.txt"
cp "$project/scripts/ffmpeg-sources.txt" "$licenses/Sources.txt"
"$project/bin/ffmpeg$ext" -version
"$project/bin/ffprobe$ext" -version

# Ship the exact upstream source archives, including the Windows-only headers, beside the releases.
if $windows; then
    tar -czf "$project/VideoResizer-FFmpeg-sources.tar.gz" \
        -C "$archives" ffmpeg-9.0.2.tar.xz x264.tar.gz x265.tar.gz zlib.tar.gz \
        nv-codec-headers.tar.gz libvpl.tar.gz amf-headers.tar.gz \
        -C "$project" scripts/build-ffmpeg.sh scripts/ffmpeg-sources.txt scripts/libvpl-ucrt.patch
fi
