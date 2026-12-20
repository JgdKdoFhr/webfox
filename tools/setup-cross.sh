#!/bin/sh
# Host tools for cross-building the webOS dependency stack (tools/build-webos-deps.sh), project-local:
#   .tools/hostroot  pkgconf, wayland-scanner, glib generators, gdk-pixbuf-pixdata, gettext (unpacked .debs)
#   .tools/bin       wrappers for them + meson, ninja, patchelf (uv venv .tools/buildvenv)
# Needs tools/setup.sh first (uv, toolchain). Debian/Ubuntu-like host (apt-get download, no sudo).
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
T=$ROOT/.tools
H=$T/hostroot
GL=$T/gtkroot/usr/lib/x86_64-linux-gnu
mkdir -p "$T/bin" "$T/deb-host" "$H"

echo "== host build tools (.debs unpacked into $H)"
(cd "$T/deb-host" && apt-get download -q pkgconf pkgconf-bin libpkgconf7 libwayland-bin libglib2.0-bin \
   libgio-2.0-dev-bin libglib2.0-data libgdk-pixbuf2.0-bin gettext libglib2.0-0t64 >/dev/null 2>&1 || true)
for d in "$T"/deb-host/*.deb; do dpkg-deb -x "$d" "$H"; done
HL=$H/usr/lib/x86_64-linux-gnu

for t in pkgconf wayland-scanner glib-compile-resources gdk-pixbuf-pixdata msgfmt xgettext; do
  cat > "$T/bin/$t" <<EOF
#!/bin/sh
LD_LIBRARY_PATH="$HL:$GL\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}" exec "$H/usr/bin/$t" "\$@"
EOF
  chmod +x "$T/bin/$t"
done
ln -sf pkgconf "$T/bin/pkg-config"
for t in glib-mkenums glib-genmarshal gdbus-codegen; do
  cat > "$T/bin/$t" <<EOF
#!/bin/sh
PYTHONPATH="$H/usr/share/glib-2.0\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 "$H/usr/bin/$t" "\$@"
EOF
  chmod +x "$T/bin/$t"
done
SCHEMAS=$(ls "$HL/glib-2.0/glib-compile-schemas" "$GL/glib-2.0/glib-compile-schemas" 2>/dev/null | head -1)
cat > "$T/bin/glib-compile-schemas" <<EOF
#!/bin/sh
LD_LIBRARY_PATH="$HL:$GL\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}" exec "$SCHEMAS" "\$@"
EOF
chmod +x "$T/bin/glib-compile-schemas"

echo "== meson, ninja, patchelf (uv venv)"
UV_PYTHON_INSTALL_DIR=$T/python UV_CACHE_DIR=$T/uv-cache "$T/bin/uv" venv -q --allow-existing "$T/buildvenv" --python 3.12
VIRTUAL_ENV=$T/buildvenv UV_CACHE_DIR=$T/uv-cache "$T/bin/uv" pip install -q meson ninja patchelf
for t in meson ninja patchelf; do ln -sf "$T/buildvenv/bin/$t" "$T/bin/$t"; done

for t in pkg-config wayland-scanner glib-compile-resources glib-mkenums glib-compile-schemas meson ninja patchelf; do
  printf '   %-24s %s\n' "$t" "$("$T/bin/$t" --version 2>&1 | head -1)"
done
