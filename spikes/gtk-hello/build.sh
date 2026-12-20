#!/bin/sh
# Build the GTK test app against build/webos-sysroot and package it as an unrooted native IPK
# with all needed libraries bundled (tools/bundle-libs.py). Run inside the direnv environment.
set -eu
: "${FXW_ROOT:?run inside the direnv environment}"
HERE=$(cd "$(dirname "$0")" && pwd)
SYSROOT=$FXW_ROOT/build/webos-sysroot
APP=org.webfox.gtkhello
OUT=$HERE/out; rm -rf "$OUT"
A=$OUT/data/usr/palm/applications/$APP
mkdir -p "$A/bin" "$A/lib" "$A/share/glib-2.0/schemas" "$OUT/control"

CFLAGS=$(webos-pkg-config --cflags gtk+-3.0 gtk+-wayland-3.0)
LIBS=$(webos-pkg-config --libs gtk+-3.0)
"$WEBOS_SDK/bin/$WEBOS_TRIPLE-gcc" --sysroot="$SYSROOT" -O2 -march=armv7-a -mfloat-abi=softfp -mfpu=neon \
  $CFLAGS -o "$A/bin/gtkhello" "$HERE/main.c" $LIBS \
  -rdynamic -Wl,--disable-new-dtags -Wl,-rpath,'$ORIGIN/../lib' -Wl,-rpath-link,"$SYSROOT/usr/lib"

IM=$SYSROOT/usr/lib/gtk-3.0/3.0.0/immodules/libim-webos.so   # on-screen keyboard (webos/im-module)
mkdir -p "$A/lib/gtk-3.0/3.0.0/immodules" && cp "$IM" "$A/lib/gtk-3.0/3.0.0/immodules/"
patchelf --force-rpath --set-rpath '$ORIGIN/../../..' "$A/lib/gtk-3.0/3.0.0/immodules/libim-webos.so"
python3 "$FXW_ROOT/tools/bundle-libs.py" "$SYSROOT" "$A/lib" "$A/bin/gtkhello" "$IM"
[ -n "${KEEP_SYMBOLS:-}" ] || "$WEBOS_SDK/bin/$WEBOS_TRIPLE-strip" --strip-unneeded "$A/bin/gtkhello" "$A"/lib/*.so* 2>/dev/null || true

# GSettings schemas GTK needs (org.gtk.Settings.*), compiled for the app
cp "$SYSROOT"/usr/share/glib-2.0/schemas/org.gtk.Settings.*.gschema.xml "$A/share/glib-2.0/schemas/"
glib-compile-schemas "$A/share/glib-2.0/schemas"

cat > "$A/appinfo.json" <<EOF
{ "id": "$APP", "version": "0.0.1", "vendor": "webfox", "type": "native",
  "main": "bin/gtkhello", "title": "webfox GTK test", "icon": "icon.png" }
EOF
cp "$FXW_ROOT/spikes/hello-wayland/out/data/usr/palm/applications/org.fxwebos.hello/icon.png" "$A/icon.png" 2>/dev/null || true
cat > "$OUT/control/control" <<EOF
Package: $APP
Version: 0.0.1
Section: misc
Priority: optional
Architecture: arm
Installed-Size: $(du -sk "$OUT/data" | cut -f1)
Maintainer: webfox
Description: GTK3 on webOS spike
webOS-Package-Format-Version: 2
webOS-Packager-Version: x.y.x
EOF
printf '2.0\n' > "$OUT/debian-binary"
(cd "$OUT/control" && tar --owner=0 --group=0 -czf ../control.tar.gz .)
(cd "$OUT/data" && tar --owner=0 --group=0 -czf ../data.tar.gz .)
(cd "$OUT" && "$WEBOS_SDK/bin/$WEBOS_TRIPLE-ar" rc "${APP}_0.0.1_arm.ipk" debian-binary control.tar.gz data.tar.gz)
ls -la "$OUT/${APP}_0.0.1_arm.ipk" | awk '{printf "%s  %.1f MB\n", $NF, $5/1048576}'
