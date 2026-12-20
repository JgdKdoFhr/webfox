#!/bin/sh
# Build hello.c for webOS and package it as an unrooted native IPK.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
SDK=$HERE/../../toolchain/arm-webos-linux-gnueabi_sdk-buildroot
CC=$SDK/bin/arm-webos-linux-gnueabi-gcc
AR=$SDK/bin/arm-webos-linux-gnueabi-ar
APP=org.fxwebos.hello
OUT=$HERE/out; rm -rf "$OUT"; mkdir -p "$OUT/data/usr/palm/applications/$APP/bin" "$OUT/control"

$CC -O2 -Wall -o "$OUT/data/usr/palm/applications/$APP/bin/hello" "$HERE/hello.c" \
  -lwayland-client -lwayland-webos-client -lwayland-egl -lEGL -lGLESv2

cat > "$OUT/data/usr/palm/applications/$APP/appinfo.json" <<EOF
{ "id": "$APP", "version": "0.0.1", "vendor": "firefox-webos", "type": "native",
  "main": "bin/hello", "title": "FX Hello", "icon": "icon.png" }
EOF
# 80x80 icon: tiny valid PNG (solid colour) generated with Python
python3 - "$OUT/data/usr/palm/applications/$APP/icon.png" <<'EOF'
import sys, zlib, struct
w = h = 80
raw = b"".join(b"\x00" + bytes([40, 20, 90]) * w for _ in range(h))
def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
open(sys.argv[1], "wb").write(png)
EOF

cat > "$OUT/control/control" <<EOF
Package: $APP
Version: 0.0.1
Section: misc
Priority: optional
Architecture: arm
Installed-Size: 100
Maintainer: firefox-webos
Description: Wayland/EGL window spike
webOS-Package-Format-Version: 2
webOS-Packager-Version: x.y.x
EOF
printf '2.0\n' > "$OUT/debian-binary"
(cd "$OUT/control" && tar --owner=0 --group=0 -czf ../control.tar.gz .)
(cd "$OUT/data" && tar --owner=0 --group=0 -czf ../data.tar.gz .)
(cd "$OUT" && $AR rc "${APP}_0.0.1_arm.ipk" debian-binary control.tar.gz data.tar.gz)
echo "$OUT/${APP}_0.0.1_arm.ipk"
