# Recon: LG OLED55C9 (2026-12-20, as user `prisoner`, dev mode, unrooted)

- webOS 4.10.2 (goldilocks2-grampians, image lib32-starfish-dvb-secured), webos_api_version 4.1.0
- Kernel 4.4.84 aarch64, **32-bit userland** (/lib/ld-linux.so.3) -> armv7, soft-float ABI
- CPU: Cortex-A73 (part 0xd09), 3 cores online
- RAM: 2.2 GB total, **~350 MB available** while TV is running; 600 MB swap (zram?), swappiness 100
  -> Firefox must run lean: 1 content process, small caches, no prefetch; measure early (milestone 4)
- glibc **2.24** -> raise link baseline from the SDK's 2.12 to 2.24 (fine for Rust std >= 2.17)
- libstdc++.so.6.0.22 (GCC 6) -> bundle newer libstdc++ from the SDK
- Wayland: socket /tmp/xdg/wayland-0 (root:compositor 0770); prisoner is in group `compositor` (505) -> window without root OK
  WAYLAND_DISPLAY not set in ssh session; apps get it from the app manager
- System libs present: EGL/GLESv2 (+ libEGLfk), wayland-client/egl/cursor/server, wayland-webos-client, wayland-starfish-client,
  cairo 1.14, harfbuzz 1.0, fontconfig, freetype, glib 2.48, dbus 1.10, xkbcommon, pulse, asound, SDL2 2.0.4, ffi 6
  -> all old; bundle our own GTK stack (+ newer cairo/harfbuzz/pango/glib if GTK needs them), keep EGL/GLES/wayland/pulse from system
- Dev app space: 1.7 GB free; /tmp is 1.1 GB tmpfs
- Unrooted native app layout (Moonlight): appinfo.json {"type":"native","main":"bin/..."}, bundled libs in lib/
- Other dev apps installed: Moonlight, Punktfunk client, Jellyfin, Homebrew Channel, YouTube leanback
- SSH: dev-mode key from the TV (Developer Mode app, Key Server) or from Dev Manager; ssh alias `lgtv` (see docs/DEVELOPMENT.md).
  Developer mode expires after 50 h unless renewed (e.g. a cron job calling the dev-mode renew script).
