#!/bin/sh
# Builds the hardware video spike and packages it as an IPK (its own app id; webfox is not touched).
# The clip comes from make-clip.py: build/hwvideo/clip.hwv
set -eu
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$HERE/../..
SDK=$ROOT/toolchain/arm-webos-linux-gnueabi_sdk-buildroot/bin/arm-webos-linux-gnueabi
APP=org.fxwebos.hwvideo OUT=$ROOT/build/hwvideo A=$ROOT/build/hwvideo/data/usr/palm/applications/org.fxwebos.hwvideo
rm -rf "$OUT/data" "$OUT/control"; mkdir -p "$A/bin" "$OUT/control"
"$SDK-gcc" -std=gnu11 -O2 -Wall -o "$A/bin/hwvideo" "$HERE/hwvideo.c" \
  -lwayland-client -lwayland-webos-client -lwayland-egl -lEGL -lGLESv2 -lpthread -ldl
cp "$OUT/clip.hwv" "$A/bin/"; cp "$HERE/LICENSE.webos-chromium" "$A/"
cp "$ROOT/spikes/hello-wayland/out/data/usr/palm/applications/org.fxwebos.hello/icon.png" "$A/icon.png"
cat > "$A/appinfo.json" <<EOF
{ "id": "$APP", "version": "0.0.1", "vendor": "webfox", "type": "native",
  "main": "bin/hwvideo", "title": "webfox video test", "icon": "icon.png", "resolution": "1920x1080" }
EOF
cat > "$OUT/control/control" <<EOF
Package: $APP
Version: 0.0.1
Section: misc
Priority: optional
Architecture: arm
Installed-Size: 1000
Maintainer: webfox
Description: webfox hardware video spike
webOS-Package-Format-Version: 2
webOS-Packager-Version: x.y.x
EOF
printf '2.0\n' > "$OUT/debian-binary"
(cd "$OUT/control" && tar --owner=0 --group=0 -czf ../control.tar.gz .)
(cd "$OUT/data" && tar --owner=0 --group=0 -czf ../data.tar.gz .)
(cd "$OUT" && rm -f "$APP.ipk" && "$SDK-ar" rc "$APP.ipk" debian-binary control.tar.gz data.tar.gz)
ls -la "$OUT/$APP.ipk"
