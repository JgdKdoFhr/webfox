#!/bin/sh
# Build the surface-group layer spike as an unrooted native IPK (only the TV's own libraries are used).
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
SDK=$HERE/../../toolchain/arm-webos-linux-gnueabi_sdk-buildroot
CC=$SDK/bin/arm-webos-linux-gnueabi-gcc
AR=$SDK/bin/arm-webos-linux-gnueabi-ar
APP=org.webfox.layertest
OUT=$HERE/out; rm -rf "$OUT"
A=$OUT/data/usr/palm/applications/$APP
mkdir -p "$A/bin" "$OUT/control"
$CC -O2 -Wall -std=gnu99 -o "$A/bin/layertest" "$HERE/layertest.c" -lwayland-client -lwayland-webos-client -lrt
$CC -O2 -Wall -std=gnu99 -o "$A/bin/layertest2" "$HERE/layertest2.c" -lwayland-client -lwayland-webos-client -lwayland-egl -lEGL -lGLESv2 -lrt
$CC -O2 -Wall -std=gnu99 -o "$A/bin/layertest3" "$HERE/layertest3.c" -lwayland-client -lwayland-webos-client -lwayland-egl -lEGL -lGLESv2 -lrt
$CC -O2 -Wall -std=gnu99 -o "$A/bin/layertest4" "$HERE/layertest4.c" -lwayland-client -lwayland-webos-client -lrt
$CC -O2 -Wall -std=gnu99 -o "$A/bin/layertest5" "$HERE/layertest5.c" -lwayland-client -lwayland-webos-client -lrt
$CC -O2 -Wall -std=gnu99 -o "$A/bin/layertest6" "$HERE/layertest6.c" -lwayland-client -lwayland-webos-client -lrt
cat > "$A/appinfo.json" <<JSON
{ "id": "$APP", "version": "0.0.1", "vendor": "webfox", "type": "native",
  "main": "bin/layertest6", "title": "webfox layer test", "icon": "icon.png" }
JSON
cp "$HERE/../../branding/icon.png" "$A/icon.png"
cat > "$OUT/control/control" <<CTL
Package: $APP
Version: 0.0.1
Section: misc
Priority: optional
Architecture: arm
Installed-Size: $(du -sk "$OUT/data" | cut -f1)
Maintainer: webfox
Description: webOS surface-group layer spike
webOS-Package-Format-Version: 2
webOS-Packager-Version: x.y.x
CTL
printf '2.0\n' > "$OUT/debian-binary"
(cd "$OUT/control" && tar --owner=0 --group=0 -czf ../control.tar.gz .)
(cd "$OUT/data" && tar --owner=0 --group=0 -czf ../data.tar.gz .)
(cd "$OUT" && "$AR" rc "${APP}_0.0.1_arm.ipk" debian-binary control.tar.gz data.tar.gz)
echo "$OUT/${APP}_0.0.1_arm.ipk"
