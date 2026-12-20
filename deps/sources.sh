# shellcheck shell=bash
# Upstream source list for the webOS dependency stack, built from deps/versions.env.
# Sourced by tools/build-webos-deps.sh and tools/check-patches.sh. Order = build order.
# shellcheck source=versions.env
. "$(dirname "${BASH_SOURCE[0]}")/versions.env"

mm() { echo "${1%.*}"; }   # major.minor of a x.y.z version (GNOME download paths)

# name|version|url
COMPONENTS=(
  "wayland|$WAYLAND_VERSION|https://gitlab.freedesktop.org/wayland/wayland/-/releases/$WAYLAND_VERSION/downloads/wayland-$WAYLAND_VERSION.tar.xz"
  "wayland-protocols|$WAYLAND_PROTOCOLS_VERSION|https://gitlab.freedesktop.org/wayland/wayland-protocols/-/releases/$WAYLAND_PROTOCOLS_VERSION/downloads/wayland-protocols-$WAYLAND_PROTOCOLS_VERSION.tar.xz"
  "pixman|$PIXMAN_VERSION|https://www.cairographics.org/releases/pixman-$PIXMAN_VERSION.tar.xz"
  "fribidi|$FRIBIDI_VERSION|https://github.com/fribidi/fribidi/releases/download/v$FRIBIDI_VERSION/fribidi-$FRIBIDI_VERSION.tar.xz"
  "harfbuzz|$HARFBUZZ_VERSION|https://github.com/harfbuzz/harfbuzz/releases/download/$HARFBUZZ_VERSION/harfbuzz-$HARFBUZZ_VERSION.tar.xz"
  "cairo|$CAIRO_VERSION|https://www.cairographics.org/releases/cairo-$CAIRO_VERSION.tar.xz"
  "pango|$PANGO_VERSION|https://download.gnome.org/sources/pango/$(mm "$PANGO_VERSION")/pango-$PANGO_VERSION.tar.xz"
  "gdk-pixbuf|$GDK_PIXBUF_VERSION|https://download.gnome.org/sources/gdk-pixbuf/$(mm "$GDK_PIXBUF_VERSION")/gdk-pixbuf-$GDK_PIXBUF_VERSION.tar.xz"
  "at-spi2-core|$AT_SPI2_CORE_VERSION|https://download.gnome.org/sources/at-spi2-core/$(mm "$AT_SPI2_CORE_VERSION")/at-spi2-core-$AT_SPI2_CORE_VERSION.tar.xz"
  "libepoxy|$LIBEPOXY_VERSION|https://github.com/anholt/libepoxy/archive/refs/tags/$LIBEPOXY_VERSION.tar.gz"
  "gtk|$GTK_VERSION|https://download.gnome.org/sources/gtk/$(mm "$GTK_VERSION")/gtk-$GTK_VERSION.tar.xz"
)

# Download + unpack one component into $1/<name>-<version> (pristine), echo the directory
fetch_source() {
  local srcdir=$1 name=$2 ver=$3 url=$4
  local tarball=$srcdir/${url##*/} dir=$srcdir/$name-$ver
  mkdir -p "$srcdir"
  [ -f "$tarball" ] || curl -fsSL -o "$tarball" "$url"
  [ -d "$dir" ] || { mkdir -p "$dir" && tar -xf "$tarball" -C "$dir" --strip-components=1; }
  echo "$dir"
}
