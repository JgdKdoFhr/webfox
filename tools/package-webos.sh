#!/usr/bin/env bash
# Package the webOS build (build/obj-webos) as an unrooted native IPK: build/ipk/org.webfox.browser_<ver>_arm.ipk
#
#   <app>/bin/webfox     launcher (webos/launcher): environment, profile dir, log /tmp/webfox.log
#   <app>/firefox/       Firefox (./mach package staging dir)
#   <app>/lib/           GTK stack + everything else the TV lacks (tools/bundle-libs.py), IM module
#   <app>/share/         GSettings schemas
#
# Run inside the direnv environment after tools/build.sh webos.
set -euo pipefail
: "${FXW_ROOT:?run inside the direnv environment}"
APP=org.webfox.browser
SYSROOT=$FXW_ROOT/build/webos-sysroot
OBJ=$FXW_OBJ_WEBOS
VER=$(sed -n 's/^FIREFOX_ESR_VERSION=//p' "$FXW_ROOT/deps/versions.env")
OUT=$FXW_ROOT/build/ipk
STRIP=$WEBOS_SDK/bin/$WEBOS_TRIPLE-strip

echo "== mach package"
(cd "$FXW_SRC" && MOZCONFIG=$FXW_ROOT/mozconfigs/webos ./mach --no-interactive package >"$FXW_ROOT/build/logs/package-webos.log" 2>&1) \
  || { tail -20 "$FXW_ROOT/build/logs/package-webos.log"; exit 1; }

rm -rf "$OUT/stage"
A=$OUT/stage/data/usr/palm/applications/$APP
mkdir -p "$A/bin" "$A/lib" "$A/share/glib-2.0/schemas" "$OUT/stage/control"
cp -a "$OBJ/dist/firefox" "$A/firefox"

# webOS defaults. popup-layers is also set at runtime when wl_subcompositor is missing; shipping it here does not
# depend on the preferences service being up at that point.
# browser/defaults/preferences: loaded after the GRE and browser defaults, so these win
mkdir -p "$A/firefox/browser/defaults/preferences"
cat > "$A/firefox/browser/defaults/preferences/webfox-webos.js" <<'PREFS'
pref("widget.wayland.popup-layers", true);
// the TV window is fullscreen for GTK; keep the toolbars visible (no F11-style autohide)
pref("browser.fullscreen.autohide", false);
// Memory: on this TV, application memory comes out of the CMA region first, which the compositor and the
// on-screen keyboard need for graphics; with too little left they crash (2026-12-21). Few processes:
pref("fission.autostart", false);                 // no per-site processes (like Firefox for Android)
pref("dom.ipc.processCount", 1);                  // one web content process
pref("dom.ipc.processPrelaunch.enabled", false);  // no spare process kept ready
pref("browser.tabs.remote.separatePrivilegedMozillaWebContentProcess", false);
pref("network.process.enabled", false);           // networking in the main process
pref("browser.cache.memory.capacity", 16384);     // KB
PREFS

echo "== launcher"
"$WEBOS_SDK/bin/$WEBOS_TRIPLE-gcc" -O2 -Wall -Wno-format-truncation -march=armv7-a -mfloat-abi=softfp -mfpu=neon \
  -o "$A/bin/webfox" "$FXW_ROOT/webos/launcher/webfox.c"

echo "== libraries"
IM=$SYSROOT/usr/lib/gtk-3.0/3.0.0/immodules/libim-webos.so
mkdir -p "$A/lib/gtk-3.0/3.0.0/immodules"
cp "$IM" "$A/lib/gtk-3.0/3.0.0/immodules/"
patchelf --force-rpath --set-rpath '$ORIGIN/../../..' "$A/lib/gtk-3.0/3.0.0/immodules/libim-webos.so"
mapfile -t ELFS < <(find "$A/firefox" -type f \( -name "*.so" -o -perm -u+x \) -exec sh -c \
  'head -c4 "$1" | grep -q "ELF" && echo "$1"' _ {} \;)
python3 "$FXW_ROOT/tools/bundle-libs.py" --have "$A/firefox" "$SYSROOT" "$A/lib" "${ELFS[@]}" "$IM"
# Firefox's own binaries find each other via $ORIGIN and the bundled stack in ../lib
for f in "${ELFS[@]}"; do patchelf --force-rpath --set-rpath '$ORIGIN:$ORIGIN/../lib' "$f"; done
"$STRIP" --strip-unneeded "$A/bin/webfox" "$A"/lib/*.so* "${ELFS[@]}" 2>/dev/null || true

cp "$SYSROOT"/usr/share/glib-2.0/schemas/org.gtk.Settings.*.gschema.xml "$A/share/glib-2.0/schemas/"
glib-compile-schemas "$A/share/glib-2.0/schemas"

# brand assets (branding/): launcher icons 80x80 / 130x130, splash 1920x1080
cp "$FXW_ROOT/branding/icon.png" "$FXW_ROOT/branding/largeIcon.png" "$FXW_ROOT/branding/splashBackground.png" "$A/"
cat > "$A/appinfo.json" <<EOF
{
  "id": "$APP",
  "version": "$VER",
  "vendor": "webfox",
  "type": "native",
  "main": "bin/webfox",
  "title": "webfox",
  "icon": "icon.png",
  "largeIcon": "largeIcon.png",
  "splashBackground": "splashBackground.png",
  "iconColor": "#0B1622",
  "bgColor": "#0B1622",
  "resolution": "1920x1080",
  "requiredMemory": 350
}
EOF

cat > "$OUT/stage/control/control" <<EOF
Package: $APP
Version: $VER
Section: misc
Priority: optional
Architecture: arm
Installed-Size: $(du -sk "$OUT/stage/data" | cut -f1)
Maintainer: webfox
Description: webfox - Gecko browser for webOS TVs
webOS-Package-Format-Version: 2
webOS-Packager-Version: x.y.x
EOF
printf '2.0\n' > "$OUT/stage/debian-binary"
(cd "$OUT/stage/control" && tar --owner=0 --group=0 -czf ../control.tar.gz .)
(cd "$OUT/stage/data" && tar --owner=0 --group=0 -czf ../data.tar.gz .)
IPK=$OUT/${APP}_${VER}_arm.ipk
rm -f "$IPK"
(cd "$OUT/stage" && "$WEBOS_SDK/bin/$WEBOS_TRIPLE-ar" rc "$IPK" debian-binary control.tar.gz data.tar.gz)
printf '%s  %.1f MB (installed %.0f MB)\n' "$IPK" "$(stat -c %s "$IPK" | awk '{print $1/1048576}')" \
  "$(du -sk "$OUT/stage/data" | awk '{print $1/1024}')"
