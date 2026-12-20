# Toolchain findings (2026-12-20)

- buildroot-nc4 `2026.11-webos`, variant `arm-webos-linux-gnueabi` (links against webOS system libs), host x86_64
- GCC 16.2.0; relocated in `toolchain/arm-webos-linux-gnueabi_sdk-buildroot` (`./relocate-sdk.sh` after moving)
- ABI: `arm-webos-linux-gnueabi` = soft-float calling convention (softfp) -> Rust target `armv7-unknown-linux-gnueabi`, NOT `gnueabihf`
- glibc symbol baseline in sysroot: max GLIBC_2.12 (compat for old webOS); `libglibc_polyfills.a` provided.
  Rust std / Gecko want >= 2.17 -> either polyfills or raise baseline to the C9's real glibc (check in recon)
- Present in sysroot: wayland-client/server/egl/cursor, wayland-webos-client (+ protocols: webos-shell, webos-extension,
  webos-input-manager, webos-surface-group, webos-foreign, webos-tablet, text/input-method), EGL, GLESv2/3, PulseAudio,
  glib-2.0, fontconfig, freetype, libffi, SDL2 2.32.10 with webOS backend (SDL_webOS.h), SDL2_image/mixer/ttf/net
- Missing (must be built + bundled): GTK3, GDK, cairo, pango, harfbuzz, atk/at-spi, dbus, libepoxy, gdk-pixbuf, libxkbcommon(?)
- Window integration for milestone 3: protocol XML in `sysroot/usr/share/wayland-webos/webos-shell.xml`
