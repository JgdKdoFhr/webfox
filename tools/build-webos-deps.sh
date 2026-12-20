#!/usr/bin/env bash
# Cross-build the GTK3 stack for webOS (armv7, arm-webos-linux-gnueabi) into build/webos-sysroot.
#   tools/build-webos-deps.sh            build everything missing
#   tools/build-webos-deps.sh gtk        (re)build one component
# build/webos-sysroot = copy of the SDK sysroot + everything built here (installed with DESTDIR).
# The libraries we build are bundled into the IPK later; the TV's own copies are too old.
set -euo pipefail
: "${FXW_ROOT:?run inside the direnv environment}"

SYSROOT=$FXW_ROOT/build/webos-sysroot
SRC=$FXW_ROOT/build/webos-deps-src
BLD=$FXW_ROOT/build/webos-deps-build
CROSS=$FXW_ROOT/build/webos-cross.ini
NATIVE=$FXW_ROOT/build/webos-native.ini
LOGDIR=$FXW_ROOT/build/logs/webos-deps
mkdir -p "$SRC" "$BLD" "$LOGDIR"

# name|version|url
COMPONENTS=(
  "wayland|1.26.0|https://gitlab.freedesktop.org/wayland/wayland/-/releases/1.26.0/downloads/wayland-1.26.0.tar.xz"
  "wayland-protocols|1.50|https://gitlab.freedesktop.org/wayland/wayland-protocols/-/releases/1.50/downloads/wayland-protocols-1.50.tar.xz"
  "pixman|0.46.4|https://www.cairographics.org/releases/pixman-0.46.4.tar.xz"
  "fribidi|1.0.18|https://github.com/fribidi/fribidi/releases/download/v1.0.18/fribidi-1.0.18.tar.xz"
  "harfbuzz|15.2.0|https://github.com/harfbuzz/harfbuzz/releases/download/15.2.0/harfbuzz-15.2.0.tar.xz"
  "cairo|1.18.4|https://www.cairographics.org/releases/cairo-1.18.4.tar.xz"
  "pango|1.59.0|https://download.gnome.org/sources/pango/1.59/pango-1.59.0.tar.xz"
  "gdk-pixbuf|2.42.12|https://download.gnome.org/sources/gdk-pixbuf/2.42/gdk-pixbuf-2.42.12.tar.xz"
  "at-spi2-core|2.62.2|https://download.gnome.org/sources/at-spi2-core/2.62/at-spi2-core-2.62.2.tar.xz"
  "libepoxy|1.5.10|https://github.com/anholt/libepoxy/archive/refs/tags/1.5.10.tar.gz"
  "gtk|3.24.52|https://download.gnome.org/sources/gtk/3.24/gtk-3.24.52.tar.xz"
)

# meson options per component (cross: no docs, tests, introspection, X11)
opts() {
  case $1 in
    wayland)           echo "-Ddocumentation=false -Dtests=false -Ddtd_validation=false -Dscanner=false -Dlibraries=true" ;;
    wayland-protocols) echo "-Dtests=false" ;;
    pixman)            echo "-Dtests=disabled -Ddemos=disabled -Dgtk=disabled -Dlibpng=disabled -Dopenmp=disabled -Da64-neon=disabled" ;;
    fribidi)           echo "-Ddocs=false -Dtests=false -Dbin=false" ;;
    harfbuzz)          echo "-Dglib=enabled -Dgobject=enabled -Dfreetype=enabled -Dcairo=disabled -Dicu=disabled -Dtests=disabled -Ddocs=disabled -Dintrospection=disabled -Dutilities=disabled" ;;
    cairo)             echo "-Dxlib=disabled -Dxcb=disabled -Dquartz=disabled -Dtee=disabled -Dpng=enabled -Dfreetype=enabled -Dfontconfig=enabled -Dglib=enabled -Dspectre=disabled -Dtests=disabled -Dgtk_doc=false -Dsymbol-lookup=disabled" ;;
    pango)             echo "-Dintrospection=disabled -Ddocumentation=false -Dman-pages=false -Dbuild-testsuite=false -Dbuild-examples=false -Dxft=disabled -Dlibthai=disabled -Dsysprof=disabled" ;;
    gdk-pixbuf)        echo "-Dpng=enabled -Djpeg=enabled -Dtiff=disabled -Dgif=enabled -Dothers=disabled -Dbuiltin_loaders=png,jpeg,gif -Dgio_sniffing=false -Dintrospection=disabled -Dman=false -Dgtk_doc=false -Dtests=false -Dinstalled_tests=false -Drelocatable=true" ;;
    at-spi2-core)      echo "-Datk_only=true -Dintrospection=disabled -Ddocs=false -Dx11=disabled" ;;
    libepoxy)          echo "-Dglx=no -Degl=yes -Dx11=false -Dtests=false -Ddocs=false" ;;
    gtk)               echo "-Dwayland_backend=true -Dx11_backend=false -Dbroadway_backend=false -Dintrospection=false -Ddemos=false -Dexamples=false -Dtests=false -Dinstalled_tests=false -Dman=false -Dgtk_doc=false -Dcolord=no -Dprint_backends=file -Dcloudproviders=false -Dtracker3=false" ;;
  esac
}

make_sysroot() {
  [ -d "$SYSROOT/usr/include" ] && return
  # real copy, NOT hard links: installing into a hard-linked tree would overwrite the SDK's own files
  echo "== creating $SYSROOT (copy of the SDK sysroot)"
  cp -a "$WEBOS_SYSROOT" "$SYSROOT"
}

make_cross() {
  local B=$WEBOS_SDK/bin/$WEBOS_TRIPLE
  cat > "$FXW_ROOT/.tools/bin/webos-pkg-config" <<EOF
#!/bin/sh
# pkg-config for the webOS target: only the cross sysroot, paths prefixed with it
export PKG_CONFIG_SYSROOT_DIR="$SYSROOT"
export PKG_CONFIG_LIBDIR="$SYSROOT/usr/lib/pkgconfig:$SYSROOT/usr/share/pkgconfig"
unset PKG_CONFIG_PATH
exec pkgconf "\$@"
EOF
  chmod +x "$FXW_ROOT/.tools/bin/webos-pkg-config"
  cat > "$FXW_ROOT/.tools/bin/webos-exe-wrapper" <<EOF
#!/bin/sh
# run target (armv7) build-time helpers under qemu with the TV's glibc + our cross sysroot libs
export QEMU_LD_PREFIX="$FXW_ROOT/.tools/tvroot"
export QEMU_SET_ENV="LD_LIBRARY_PATH=$SYSROOT/usr/lib"   # not $SYSROOT/lib: its glibc 2.12 crashes under qemu
exec qemu-arm "\$@"
EOF
  chmod +x "$FXW_ROOT/.tools/bin/webos-exe-wrapper"
  # build-machine pkg-config entries for host tools that cross builds look up with `native: true`
  mkdir -p "$FXW_ROOT/.tools/host-pkgconfig"
  cat > "$FXW_ROOT/.tools/host-pkgconfig/wayland-scanner.pc" <<EOF
wayland_scanner=$FXW_ROOT/.tools/bin/wayland-scanner
Name: Wayland Scanner
Description: Wayland scanner (host tool, unpacked into .tools)
Version: 1.26.0
EOF
  # build-machine compiler for code generators inside the cross builds: Mozilla's bootstrapped clang + sysroot
  local C=$MOZBUILD_STATE_PATH/clang/bin HS=$MOZBUILD_STATE_PATH/sysroot-x86_64-linux-gnu
  cat > "$NATIVE" <<EOF
[binaries]
c = ['$C/clang', '--sysroot=$HS']
cpp = ['$C/clang++', '--sysroot=$HS']
ar = '$C/llvm-ar'
c_ld = 'lld'
cpp_ld = 'lld'
pkg-config = 'pkgconf'
EOF
  cat > "$CROSS" <<EOF
[binaries]
c = '$B-gcc'
cpp = '$B-g++'
ar = '$B-ar'
strip = '$B-strip'
pkg-config = '$FXW_ROOT/.tools/bin/webos-pkg-config'
exe_wrapper = '$FXW_ROOT/.tools/bin/webos-exe-wrapper'
wayland-scanner = '$FXW_ROOT/.tools/bin/wayland-scanner'

[built-in options]
c_args = ['--sysroot=$SYSROOT', '-O2', '-march=armv7-a', '-mfloat-abi=softfp', '-mfpu=neon']
cpp_args = ['--sysroot=$SYSROOT', '-O2', '-march=armv7-a', '-mfloat-abi=softfp', '-mfpu=neon']
c_link_args = ['--sysroot=$SYSROOT', '-Wl,-rpath-link,$SYSROOT/usr/lib', '-Wl,-rpath-link,$SYSROOT/lib']
cpp_link_args = ['--sysroot=$SYSROOT', '-Wl,-rpath-link,$SYSROOT/usr/lib', '-Wl,-rpath-link,$SYSROOT/lib']

[properties]
sys_root = '$SYSROOT'
pkg_config_libdir = '$SYSROOT/usr/lib/pkgconfig:$SYSROOT/usr/share/pkgconfig'
needs_exe_wrapper = true

[host_machine]
system = 'linux'
cpu_family = 'arm'
cpu = 'armv7'
endian = 'little'
EOF
}

install_into_sysroot() {
  local name=$1
  if [ "$name" = wayland ]; then
    # Only the client side: libwayland-egl must stay LG's (the Mali EGL driver depends on its ABI), server not needed
    local stage=$BLD/wayland-stage; rm -rf "$stage"
    DESTDIR="$stage" meson install -C "$BLD/$name" --no-rebuild
    cp -a "$stage"/usr/lib/libwayland-client.so* "$stage"/usr/lib/libwayland-cursor.so* "$SYSROOT/usr/lib/"
    cp -a "$stage"/usr/lib/pkgconfig/wayland-client.pc "$stage"/usr/lib/pkgconfig/wayland-cursor.pc "$SYSROOT/usr/lib/pkgconfig/"
    cp -a "$stage"/usr/include/wayland-client*.h "$stage"/usr/include/wayland-util.h "$stage"/usr/include/wayland-version.h \
          "$stage"/usr/include/wayland-cursor.h "$SYSROOT/usr/include/"
    if [ -d "$stage/usr/share/wayland" ]; then mkdir -p "$SYSROOT/usr/share/wayland" && cp -a "$stage"/usr/share/wayland/. "$SYSROOT/usr/share/wayland/"; fi
  else
    DESTDIR="$SYSROOT" meson install -C "$BLD/$name" --no-rebuild
  fi
}

build_one() {
  local name=$1 ver=$2 url=$3
  local tarball=$SRC/${url##*/} dir=$SRC/$name-$ver log=$LOGDIR/$name.log
  [ -f "$tarball" ] || curl -fsSL -o "$tarball" "$url"
  [ -d "$dir" ] || { mkdir -p "$dir" && tar -xf "$tarball" -C "$dir" --strip-components=1; }
  # local patches (patches/<name>/*.patch) applied once
  if [ -d "$FXW_ROOT/patches/$name" ] && [ ! -f "$dir/.patched" ]; then
    for p in "$FXW_ROOT"/patches/"$name"/*.patch; do patch -d "$dir" -p1 < "$p"; done
    touch "$dir/.patched"
  fi
  echo "== $name $ver"
  rm -rf "$BLD/$name"
  # shellcheck disable=SC2046
  if meson setup "$BLD/$name" "$dir" --cross-file "$CROSS" --native-file "$NATIVE" --prefix=/usr --libdir=lib --buildtype=release \
       --wrap-mode=nodownload -Dbuild.pkg_config_path="$FXW_ROOT/.tools/host-pkgconfig" $(opts "$name") > "$log" 2>&1 \
     && ninja -C "$BLD/$name" >> "$log" 2>&1 \
     && install_into_sysroot "$name" >> "$log" 2>&1; then
    echo "   ok"
  else
    echo "   FAILED, log: $log"; grep -E "ERROR|error:|Dependency .* not found|Program .* not found" "$log" | head -15
    return 1
  fi
}

make_sysroot
make_cross
for c in "${COMPONENTS[@]}"; do
  IFS='|' read -r name ver url <<<"$c"
  if [ $# -gt 0 ]; then [[ " $* " == *" $name "* ]] || continue
  elif [ -f "$BLD/$name/.done-$ver" ]; then echo "== $name $ver (done)"; continue; fi
  build_one "$name" "$ver" "$url"
  touch "$BLD/$name/.done-$ver"
done
echo "all done: $SYSROOT"
