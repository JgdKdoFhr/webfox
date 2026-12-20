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
echo shared-mime-info librsvg2-common xkb-data libasound2t64 libasound2-data \
  fonts-dejavu-core fonts-liberation fonts-noto-color-emoji | tr ' ' '\n' >> need2.txt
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
echo "desktop runtime ready: $(du -sh "$G" | cut -f1) in $G"
