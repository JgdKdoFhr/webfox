#!/bin/sh
# Run the desktop test build (WSLg/Wayland) with the project-local runtime and a throwaway profile.
#   tools/run-desktop.sh [firefox args]      e.g.  tools/run-desktop.sh https://example.org
#   tools/run-desktop.sh --headless --screenshot out.png https://example.org
# Env: FXW_PROFILE=<dir> (default build/profiles/desktop), FXW_DEBUG_LIBS=1 (trace library loading)
set -eu
: "${FXW_ROOT:?run inside the direnv environment}"
G=$FXW_ROOT/.tools/gtkroot
GL=$G/usr/lib/x86_64-linux-gnu
BIN=$FXW_OBJ_DESKTOP/dist/bin/firefox
[ -x "$BIN" ] || { echo "not built yet: $BIN (tools/build.sh desktop)"; exit 1; }
PROFILE=${FXW_PROFILE:-$FXW_ROOT/build/profiles/desktop}
mkdir -p "$PROFILE"

# Library search order:
#   pixbuf-compat  gdk-pixbuf 2.42 from Debian 13 (PNG/JPEG built in, classic loaders incl. SVG, no glycin sandbox)
#   gtkroot        GTK3, Mesa (EGL/GBM/d3d12), libpulse, ... unpacked from the host distro
#   /usr/lib/wsl   WSLg's Windows GPU bridge (libd3d12, libdxcore) when running under WSL
#   ffmpeg-compat  FFmpeg 7.1 (libavcodec 61) from Debian 13: ESR 153 loads libavcodec <= 62 only
LP="$FXW_ROOT/.tools/pixbuf-compat/lib:$GL:$GL/pulseaudio:$G/lib/x86_64-linux-gnu"   # pulseaudio/: libpulsecommon (libpulse's RUNPATH points to the system path)
[ -d /usr/lib/wsl/lib ] && LP="$LP:/usr/lib/wsl/lib"
LP="$LP:$FXW_ROOT/.tools/ffmpeg-compat/root/usr/lib/x86_64-linux-gnu"
export LD_LIBRARY_PATH="$LP${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

export GSETTINGS_SCHEMA_DIR="$G/usr/share/glib-2.0/schemas"
export GDK_PIXBUF_MODULE_FILE="$FXW_ROOT/.tools/pixbuf-compat/loaders.cache"
export XDG_DATA_DIRS="$G/usr/share"            # icon themes + compiled shared-mime-info database
export XKB_CONFIG_ROOT="$G/usr/share/X11/xkb"  # keyboard layouts for Wayland keymaps
export FONTCONFIG_FILE="$FXW_ROOT/.tools/fontconfig/fonts.conf"
export MOZ_ENABLE_WAYLAND=1 GDK_BACKEND=wayland

# GPU: Mesa via glvnd from gtkroot; under WSLg the d3d12 Gallium driver talks to the Windows GPU (/dev/dxg)
export __EGL_VENDOR_LIBRARY_DIRS="$G/usr/share/glvnd/egl_vendor.d"
export LIBGL_DRIVERS_PATH="$GL/dri"
export LIBVA_DRIVERS_PATH="$GL/dri"
if [ -e /dev/dxg ]; then
  export GALLIUM_DRIVER=d3d12 LIBVA_DRIVER_NAME=d3d12
  # Prefer the discrete GPU over an integrated one (override with FXW_GPU=<name substring>)
  export MESA_D3D12_DEFAULT_ADAPTER_NAME="${FXW_GPU:-NVIDIA}"
fi

# Audio: WSLg's PulseAudio is reachable at the standard $XDG_RUNTIME_DIR/pulse/native. Do NOT set PULSE_SERVER
# to /mnt/wslg/PulseServer: Firefox's sandboxed audio process may only open the standard socket path.
unset PULSE_SERVER

# Test-profile defaults: hardware video decoding via VA-API (FFmpeg), no first-run noise
cat > "$PROFILE/user.js" <<'EOF'
user_pref("media.ffmpeg.vaapi.enabled", true);
user_pref("media.hardware-video-decoding.force-enabled", true);
// GPU compositing is not possible here: WSLg's d3d12 Mesa driver works only via X11/XWayland, this build is
// Wayland-only (like the TV) -> WebRender runs in software on the desktop; GPU paths are tested on the TV (Mali).
user_pref("browser.aboutwelcome.enabled", false);
user_pref("datareporting.policy.dataSubmissionPolicyBypassNotification", true);
EOF

# Remote control for automated tests (tools/fxq.py): Marionette on localhost only
MARIONETTE=""
if [ -n "${FXW_MARIONETTE_PORT:-}" ]; then
  echo "user_pref(\"marionette.port\", $FXW_MARIONETTE_PORT);" >> "$PROFILE/user.js"; MARIONETTE="--marionette -remote-allow-system-access"
fi
[ -n "${FXW_DEBUG_LIBS:-}" ] && export LD_DEBUG=libs
exec "$BIN" --no-remote --profile "$PROFILE" $MARIONETTE "$@"
