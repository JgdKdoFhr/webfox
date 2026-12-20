# Milestone 2: native window spike on the C9 (2026-12-20) - SUCCESS, unrooted

`spikes/hello-wayland`: C program, wl_shell + wl_webos_shell + EGL/GLES2, packaged as IPK.

Install/launch without root (from the build host, `ssh lgtv`):
- copy IPK to /media/developer/temp/
- `sleep 45 | luna-send-pub -i luna://com.webos.appInstallService/dev/install '{"id":"com.ares.defaultName","ipkUrl":"<path>","subscribe":true}'`
  NOTE: luna-send-pub watches stdin and exits on EOF -> stdin must stay open (hence `sleep N |`)
- launch: `luna-send-pub -n 1 luna://com.webos.applicationManager/launch '{"id":"<appid>"}'`
- plain `luna-send` is root-only (0700); `luna-send-pub` is world-executable

Runtime environment of a native dev app:
- env APPID=<app id>, XDG_RUNTIME_DIR=/tmp/xdg, WAYLAND_DISPLAY unset (default socket wayland-0 works)
- argv[1] = launch params JSON, e.g. {"@system_native_app":true,"nid":"<appid>"}
- /tmp is shared with the ssh session (log at /tmp/fxhello.log readable)

Compositor globals (webOS 4.10, Qt-based LSM): wl_compositor v3, wl_shm, wl_output v2, wl_mali, qt_output_extension,
qt_surface_extension, qt_windowmanager, wl_seat v2 (x4), wl_shell v1, text_model_factory, input_method, input_panel,
wl_webos_xinput_extension, wl_starfish_output, wl_starfish_pointer, wl_webos_shell v1, wl_webos_surface_group_compositor,
wl_webos_input_manager
-> **no xdg_shell / zxdg_shell_v6** -> GTK3 (which dropped wl_shell) cannot open windows unmodified.
   Milestone 3: patch GDK Wayland backend: wl_shell_surface + wl_webos_shell_surface (set_property appId, set_state fullscreen)
- text_model_factory / input_method: candidate for on-screen keyboard (webOS IME)

Graphics: EGL 1.4 (ARM), Mali-G71, OpenGL ES 3.2 -> WebRender's GLES path should work
Window: state_changed 3 (fullscreen), exposed; 400 frames / 8 s = 50 fps (panel refresh)
