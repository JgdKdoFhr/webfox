#!/bin/sh
# Runtime for the desktop test build, without installing anything system-wide:
# downloads GTK3 + its missing dependencies + fonts as Debian packages (no sudo) and unpacks them into .tools/gtkroot.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
D=$ROOT/.tools/gtk-deb
G=$ROOT/.tools/gtkroot
LIB=$G/usr/lib/x86_64-linux-gnu
mkdir -p "$D" "$G" "$ROOT/.tools/fontconfig"
cd "$D"

PK=libgtk-3-0t64; apt-cache show "$PK" >/dev/null 2>&1 || PK=libgtk-3-0
apt-cache depends --recurse --no-recommends --no-suggests --no-conflicts --no-breaks --no-replaces --no-enhances \
  --no-pre-depends "$PK" 2>/dev/null | grep -E '^[a-z0-9]' | sort -u > all.txt
: > need.txt
while read -r p; do
  dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "install ok installed" || echo "$p" >> need.txt
done < all.txt
# core system packages are never needed from here
grep -vE '^(libc6|libgcc|debconf|dpkg|perl|init-system|systemd|udev|dbus-system|libpam|adduser|base-files|passwd|login|util-linux|coreutils)' \
  need.txt > need2.txt
echo shared-mime-info pulseaudio-utils libpulse0 libegl1 libegl-mesa0 libgl1 libglx-mesa0 libgbm1 \
  mesa-libgallium libgles2 libglvnd0 libdrm2 librsvg2-common xkb-data libasound2t64 libasound2-data \
  fonts-dejavu-core fonts-liberation fonts-noto-color-emoji fonts-droid-fallback | tr ' ' '\n' >> need2.txt
xargs apt-get download -q < need2.txt >/dev/null 2>&1 || true
for d in ./*.deb; do dpkg-deb -x "$d" "$G"; done

LD_LIBRARY_PATH=$LIB "$LIB/glib-2.0/glib-compile-schemas" "$G/usr/share/glib-2.0/schemas"
# GLib identifies image types via the compiled shared-mime-info database; without it every image is "unrecognized"
LD_LIBRARY_PATH=$LIB "$G/usr/bin/update-mime-database" "$G/usr/share/mime" >/dev/null 2>&1

# gdk-pixbuf >= 2.43 (current distros) decodes via glycin, which needs bubblewrap sandboxes and helper
# binaries. Use Debian 13's gdk-pixbuf 2.42 instead (PNG/JPEG built in, classic loader modules) in a compat dir
# that run-desktop.sh puts first on LD_LIBRARY_PATH.
C=$ROOT/.tools/pixbuf-compat
CL=$C/root/usr/lib/x86_64-linux-gnu
mkdir -p "$C/lib" "$C/root"
(cd "$C" && curl -fsSLO "https://deb.debian.org/debian/pool/main/g/gdk-pixbuf/libgdk-pixbuf-2.0-0_2.42.12+dfsg-4+deb13u1_amd64.deb" \
  && apt-get download -q libjpeg62-turbo >/dev/null 2>&1 && for d in ./*.deb; do dpkg-deb -x "$d" root; done)
ln -sf "$(ls "$CL"/libgdk_pixbuf-2.0.so.0.* | head -1)" "$C/lib/libgdk_pixbuf-2.0.so.0"
ln -sf "$(ls "$CL"/libjpeg.so.62.* | head -1)" "$C/lib/libjpeg.so.62"
LD_LIBRARY_PATH=$C/lib:$LIB "$CL/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders" "$CL"/gdk-pixbuf-2.0/2.10.0/loaders/*.so \
  "$LIB"/gdk-pixbuf-2.0/2.10.0/loaders/*.so > "$C/loaders.cache" 2>/dev/null

cat > "$ROOT/.tools/fontconfig/fonts.conf" <<EOF
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<fontconfig>
  <dir>$G/usr/share/fonts</dir>
  <cachedir>$ROOT/.tools/fontconfig/cache</cachedir>
  <include ignore_missing="yes">$G/etc/fonts/conf.d</include>
</fontconfig>
EOF
# FFmpeg: ESR 153 loads libavcodec <= 62, current distros ship 63 -> FFmpeg 7.1 (libavcodec 61) from Debian 13,
# resolved with a private apt index (no sudo, system sources untouched)
A=$ROOT/.tools/apt-trixie; F=$ROOT/.tools/ffmpeg-compat
mkdir -p "$A/lists/partial" "$A/cache/archives/partial" "$A/etc" "$A/deb" "$F/root"
echo "deb [trusted=yes] https://deb.debian.org/debian trixie main" > "$A/etc/sources.list"
cat > "$A/apt.conf" <<EOC
Dir::State "$A"; Dir::State::Lists "$A/lists"; Dir::State::status "/var/lib/dpkg/status";
Dir::Cache "$A/cache"; Dir::Etc::SourceList "$A/etc/sources.list"; Dir::Etc::SourceParts "-";
Debug::NoLocking "1"; APT::Architecture "amd64";
EOC
APT_CONFIG=$A/apt.conf apt-get -q update >/dev/null
(cd "$A/deb" && APT_CONFIG=$A/apt.conf apt-cache depends --recurse --no-recommends --no-suggests --no-conflicts \
   --no-breaks --no-replaces --no-enhances --no-pre-depends libavcodec61 libavutil59 libswresample5 libavformat61 \
   | grep -E '^[a-z0-9]' | sort -u | while read -r p; do
       dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "install ok installed" || echo "$p"; done \
   | grep -vE '^(libc6|libgcc|debconf|dpkg|perl|systemd|udev|adduser|base-files)' \
   | APT_CONFIG=$A/apt.conf xargs apt-get download -q >/dev/null 2>&1 || true
 for d in ./*.deb; do dpkg-deb -x "$d" "$F/root"; done)

# Weston: a small desktop without a screen, for tools/videohole-test.py (the rest of its libraries is in gtkroot)
mkdir -p "$A/deb/weston" "$ROOT/.tools/weston"
(cd "$A/deb/weston" && for p in weston libweston-14-0 libaml0t64 libdisplay-info2 libevdev2 libgudev-1.0-0 libinput10 libjpeg62-turbo \
     libmtdev1t64 libseat1 libwacom9 libwayland-server0; do APT_CONFIG=$A/apt.conf apt-get download -q "$p/trixie"; done >/dev/null
 for d in ./*.deb; do dpkg-deb -x "$d" "$ROOT/.tools/weston"; done)

echo "desktop runtime ready: $(du -sh "$G" | cut -f1) in $G"
