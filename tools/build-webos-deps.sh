#!/usr/bin/env bash
# Cross-build the GTK3 stack for webOS (armv7, arm-webos-linux-gnueabi) into build/webos-sysroot.
#   tools/build-webos-deps.sh            build everything missing
#   tools/build-webos-deps.sh gtk        (re)build one component
#   tools/build-webos-deps.sh cross      build nothing, only write the pkg-config wrapper and the cross files for an
#                                        existing build/webos-sysroot (CI: the sysroot comes from another machine)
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

# shellcheck source=../deps/sources.sh
. "$FXW_ROOT/deps/sources.sh"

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

# The SDK sysroot has glibc 2.12 + Linux 3.10 headers; Firefox needs glibc >= 2.17. The TV runs glibc 2.24 and
# Linux 4.4 -> replace the sysroot's C library with Debian 9's glibc 2.24 (armel = soft-float EABI, call-compatible
# with softfp) and its Linux 4.9 UAPI headers. Debian's multiarch paths are flattened into the SDK layout.
LIBC_DEBS=(
  "g/glibc/libc6_2.24-11+deb9u4_armel.deb 601950cfcf0e9f705d9a2bff65351dd6e86759cb6573d5ca6ba6cbe98ffaf5d8"
  "g/glibc/libc6-dev_2.24-11+deb9u4_armel.deb cd747f52bf0e39a7fd4f7e41508239c779079c40bc39a466372f5bba10c0933f"
  "l/linux/linux-libc-dev_4.9.228-1_armel.deb c2200708e1f31ee6362293bdfafc58938340b0b415a3aaf6aa50c4aaa4d2293a"
)
upgrade_libc() {
  [ -f "$SYSROOT/.glibc-2.24" ] && return
  echo "== glibc 2.24 + Linux 4.9 headers into the sysroot"
  local dl=$FXW_ROOT/build/downloads x=$FXW_ROOT/build/libc-debs M=arm-linux-gnueabi entry path sum deb f
  mkdir -p "$dl"; rm -rf "$x"; mkdir -p "$x"
  for entry in "${LIBC_DEBS[@]}"; do
    read -r path sum <<<"$entry"
    deb=$dl/$(basename "$path")
    [ -f "$deb" ] || curl -fsSL --retry 3 -o "$deb" "https://archive.debian.org/debian/pool/main/$path"
    echo "$sum  $deb" | sha256sum -c --quiet
    local AR=$WEBOS_SDK/bin/$WEBOS_TRIPLE-ar
    (cd "$x" && "$AR" p "$deb" "$("$AR" t "$deb" | grep '^data.tar')" | tar -x --xz)
  done
  # old glibc 2.12: shared libs, static libs, crt files, linker scripts; old kernel headers
  rm -f "$SYSROOT"/lib/*-2.12*.so "$SYSROOT"/usr/lib/{crt1.o,crti.o,crtn.o,Mcrt1.o,Scrt1.o,gcrt1.o}
  for f in ld-linux.so.3 libBrokenLocale libanl libc libcidn libcrypt libdl libm libnsl libnss_compat libnss_dns \
           libnss_files libnss_hesiod libnss_nis libnss_nisplus libpthread libresolv librt libthread_db libutil; do
    rm -f "$SYSROOT/lib/$f".so* "$SYSROOT/lib/$f"-*.so "$SYSROOT/usr/lib/$f".so "$SYSROOT/usr/lib/$f".a \
          "$SYSROOT/usr/lib/$f"_nonshared.a "$SYSROOT/usr/lib/$f"_pic.a
  done
  rm -rf "$SYSROOT"/usr/include/{linux,asm,asm-generic,mtd,rdma,scsi,sound,video,xen,drm,misc}
  cp -a "$x/lib/$M/." "$SYSROOT/lib/"
  cp -a "$x/usr/lib/$M/." "$SYSROOT/usr/lib/"
  cp -a "$x/usr/include/$M/." "$SYSROOT/usr/include/"
  rm -rf "$x/usr/include/$M"
  cp -a "$x/usr/include/." "$SYSROOT/usr/include/"
  # absolute multiarch symlinks (/lib/arm-linux-gnueabi/libm.so.6) -> relative into the flat layout
  find "$SYSROOT/usr/lib" "$SYSROOT/lib" -maxdepth 1 -type l -lname "/lib/$M/*" | while read -r f; do
    ln -sf "../../lib/$(basename "$(readlink "$f")")" "$f"
  done
  # linker scripts (libc.so, libpthread.so): drop the multiarch directories
  for f in "$SYSROOT"/usr/lib/lib*.so; do
    if [ -f "$f" ] && [ ! -L "$f" ] && head -c 200 "$f" | grep -q "GNU ld script"; then
      sed -i "s|/lib/$M/|/lib/|g; s|/usr/lib/$M/|/usr/lib/|g" "$f"
    fi
  done
  rm -rf "$x"
  touch "$SYSROOT/.glibc-2.24"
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
  # (dev machines), else the system clang/lld (CI container)
  local C=${MOZBUILD_STATE_PATH:-/nonexistent}/clang/bin HS=${MOZBUILD_STATE_PATH:-/nonexistent}/sysroot-x86_64-linux-gnu
  if [ -x "$C/clang" ]; then
    printf "[binaries]\nc = ['%s', '--sysroot=%s']\ncpp = ['%s', '--sysroot=%s']\nar = '%s'\n" \
      "$C/clang" "$HS" "$C/clang++" "$HS" "$C/llvm-ar" > "$NATIVE"
  else
    printf "[binaries]\nc = 'clang'\ncpp = 'clang++'\nar = 'llvm-ar'\n" > "$NATIVE"
  fi
  printf "c_ld = 'lld'\ncpp_ld = 'lld'\npkg-config = 'pkgconf'\n" >> "$NATIVE"
  # Run target helpers under qemu only when the TV's runtime libs are present (tools/fetch-tvroot.sh). They are
  # LG firmware and not available in CI; without an exe_wrapper meson just skips running target binaries.
  local EXE_WRAPPER_LINE=""
  [ -f "$FXW_ROOT/.tools/tvroot/lib/libc.so.6" ] && EXE_WRAPPER_LINE="exe_wrapper = '$FXW_ROOT/.tools/bin/webos-exe-wrapper'"
  cat > "$CROSS" <<EOF
[binaries]
c = '$B-gcc'
cpp = '$B-g++'
ar = '$B-ar'
strip = '$B-strip'
pkg-config = '$FXW_ROOT/.tools/bin/webos-pkg-config'
$EXE_WRAPPER_LINE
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

# changes to a component's patches must trigger a rebuild (and a fresh, re-patched source tree)
patch_hash() {
  if [ -d "$FXW_ROOT/patches/$1" ]; then cat "$FXW_ROOT"/patches/"$1"/*.patch | sha256sum | cut -c1-12; else echo none; fi
}

build_one() {
  local name=$1 ver=$2 url=$3
  local dir log=$LOGDIR/$name.log
  dir=$(fetch_source "$SRC" "$name" "$ver" "$url")
  if [ -f "$dir/.patched" ] && [ "$(cat "$dir/.patched")" != "$(patch_hash "$name")" ]; then
    rm -rf "$dir"; dir=$(fetch_source "$SRC" "$name" "$ver" "$url")   # patches changed: start from pristine
  fi
  # local patches (patches/<name>/*.patch) applied once
  if [ -d "$FXW_ROOT/patches/$name" ] && [ ! -f "$dir/.patched" ]; then
    for p in "$FXW_ROOT"/patches/"$name"/*.patch; do patch -d "$dir" -p1 < "$p"; done
    patch_hash "$name" > "$dir/.patched"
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

if [ "${1:-}" = cross ]; then
  [ -d "$SYSROOT/usr/include" ] || { echo "no $SYSROOT"; exit 1; }
  make_cross
  echo "wrappers and cross files written for $SYSROOT"
  exit 0
fi
make_sysroot
upgrade_libc
make_cross
for c in "${COMPONENTS[@]}"; do
  IFS='|' read -r name ver url <<<"$c"
  if [ $# -gt 0 ]; then [[ " $* " == *" $name "* ]] || continue
  elif [ -f "$BLD/$name/.done-$ver-$(patch_hash "$name")" ]; then echo "== $name $ver (done)"; continue; fi
  build_one "$name" "$ver" "$url"
  touch "$BLD/$name/.done-$ver-$(patch_hash "$name")"
done
# webfox's own components (sources in the repo), built against the stack above
build_local() {
  local name=$1 dir=$2 log=$LOGDIR/$1.log hash
  hash=$(cat "$dir"/* "$FXW_ROOT/patches/gtk/webos-request-order.h" | sha256sum | cut -c1-12)
  if [ $# -gt 2 ] || [ ! -f "$BLD/$name/.done-$hash" ]; then
    echo "== $name (local)"
    rm -rf "$BLD/$name"
    if meson setup "$BLD/$name" "$dir" --cross-file "$CROSS" --native-file "$NATIVE" --prefix=/usr --libdir=lib \
         --buildtype=release -Dbuild.pkg_config_path="$FXW_ROOT/.tools/host-pkgconfig" > "$log" 2>&1 \
       && ninja -C "$BLD/$name" >> "$log" 2>&1 \
       && DESTDIR="$SYSROOT" meson install -C "$BLD/$name" --no-rebuild >> "$log" 2>&1; then
      echo "   ok"; touch "$BLD/$name/.done-$hash"
    else
      echo "   FAILED, log: $log"; grep -E "ERROR|error:|warning: implicit" "$log" | head -15; return 1
    fi
  else
    echo "== $name (local, done)"
  fi
}
if [ $# -eq 0 ] || [[ " $* " == *" im-webos "* ]]; then
  build_local im-webos "$FXW_ROOT/webos/im-module"
fi

echo "all done: $SYSROOT"
