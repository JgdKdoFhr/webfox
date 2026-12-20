#!/bin/sh
# Run the desktop test build (WSLg/Wayland) with the project-local GTK runtime and a throwaway profile.
#   tools/run-desktop.sh [firefox args]      e.g.  tools/run-desktop.sh https://example.org
#   tools/run-desktop.sh --headless --screenshot out.png https://example.org
set -eu
: "${FXW_ROOT:?run inside the direnv environment}"
G=$FXW_ROOT/.tools/gtkroot
BIN=$FXW_OBJ_DESKTOP/dist/bin/firefox
[ -x "$BIN" ] || { echo "not built yet: $BIN (tools/build.sh desktop)"; exit 1; }
PROFILE=${FXW_PROFILE:-$FXW_ROOT/build/profiles/desktop}
mkdir -p "$PROFILE"

# pixbuf-compat first: gdk-pixbuf 2.42 from Debian 13 (PNG/JPEG built in, classic loaders incl. SVG, no glycin sandbox)
export LD_LIBRARY_PATH="$FXW_ROOT/.tools/pixbuf-compat/lib:$G/usr/lib/x86_64-linux-gnu:$G/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export GSETTINGS_SCHEMA_DIR="$G/usr/share/glib-2.0/schemas"
export GDK_PIXBUF_MODULE_FILE="$FXW_ROOT/.tools/pixbuf-compat/loaders.cache"
# Data dirs: icon themes + the compiled shared-mime-info database (GLib needs it to identify image types)
export XDG_DATA_DIRS="$G/usr/share"
export XKB_CONFIG_ROOT="$G/usr/share/X11/xkb"   # keyboard layouts for Wayland keymaps
export FONTCONFIG_FILE="$FXW_ROOT/.tools/fontconfig/fonts.conf"
export MOZ_ENABLE_WAYLAND=1 GDK_BACKEND=wayland
[ -n "${FXW_DEBUG_LIBS:-}" ] && export LD_DEBUG=libs   # trace library loading
exec "$BIN" --no-remote --profile "$PROFILE" "$@"
