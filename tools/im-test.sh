#!/usr/bin/env bash
# Host test of the on-screen keyboard module (webos/im-module) with a fake compositor: no TV and no display needed.
# Uses the GTK headers of our webOS sysroot (tools/build-webos-deps.sh), glib's 64-bit config from Firefox's build
# sysroot, and the host's libgtk-3.
set -euo pipefail
cd "$(dirname "$0")/.."
R=$PWD/.mozbuild/sysroot-x86_64-linux-gnu/usr
S=$PWD/build/webos-sysroot/usr/include
O=$PWD/build/im-test
mkdir -p "$O"
.tools/bin/wayland-scanner client-header webos/im-module/text.xml "$O/text-client-protocol.h" 2>/dev/null
.tools/bin/wayland-scanner private-code webos/im-module/text.xml "$O/text-protocol.c" 2>/dev/null
inc=(-isystem "$R/lib/x86_64-linux-gnu/glib-2.0/include")   # before glib-2.0: glibconfig.h for 64 bit
for d in gtk-3.0 glib-2.0 pango-1.0 harfbuzz cairo gdk-pixbuf-2.0 atk-1.0 fribidi freetype2; do inc+=(-isystem "$S/$d"); done
gcc -std=gnu11 -Wall -Wno-unused-function -Wno-deprecated-declarations -Wno-unused-variable -g -I"$O" -Ipatches/gtk "${inc[@]}" \
  -idirafter "$S" \
  tests/im-ok-key-test.c "$O/text-protocol.c" -o "$O/im-ok-key-test" \
  -l:libgtk-3.so.0 -l:libgdk-3.so.0 -l:libgobject-2.0.so.0 -l:libglib-2.0.so.0 \
  -l:libwayland-client.so.0 -l:libpango-1.0.so.0
"$O/im-ok-key-test"
