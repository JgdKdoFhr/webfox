# Development and test environment

Everything is project-local and loaded by [direnv](https://direnv.net) when you `cd` into the repo.
Nothing is installed system-wide except the `direnv` binary in `~/.local/bin`.

## Setup (once)

```sh
tools/setup.sh                 # toolchain, qemu, xz, uv/Python, Rust (+ armv7-unknown-linux-gnueabi) into .tools/
eval "$(direnv hook bash)"     # in your ~/.bashrc
direnv allow                   # in the repo root
tools/fetch-tvroot.sh          # optional: copy runtime libs from your TV for qemu tests (stays local)
```

Machine-specific settings go in `.envrc.local` (git-ignored), e.g. `export FXW_TV_SSH=mytv` (the TV's ssh alias),
`FXW_BETA_OUT` (where `tools/beta-ipk.sh` puts tester IPKs) and `FXW_PRIVATE_PATTERNS` (strings that must never be
in a package, such as your LAN addresses).

| Path | Content | In git |
|---|---|---|
| `toolchain/` | webOS cross toolchain (buildroot-nc4, `arm-webos-linux-gnueabi`, GCC 16) | no |
| `.tools/` | qemu-arm, xz, unzip, uv + Python, rustup/cargo, `tvroot/` (TV runtime libs) | no |
| `.mozbuild/` | Firefox bootstrap toolchains (clang, node, nasm, cbindgen, sysroots) | no |
| `src/` | Firefox ESR source | no |
| `build/` | object dirs (`obj-desktop`, `obj-webos`) | no |

## Automated tests

`tests/run.py` starts a fresh headless desktop build with the package's prefs and checks: page load, rendering, codecs
(H.264/AAC/VP9/AV1/Opus), video playback, the troubleshooting page, audio backend, uBlock Origin + Privacy Badger
install from AMO, uBlock blocking a tracker, skipped Remote Settings lists, and memory after cleaning up: alone
(`--plain-budget`, 300 MB) and with both extensions (`--memory-budget`, 390 MB). The budgets catch growth on the
desktop; whether webfox fits a TV is measured on the TV. The troubleshooting page also needs webfox's chrome code in the
build, as for `memguard-test.py` below. Results: `build/test-out/results.json`.
`tools/fxq.py` queries a running build via Marionette: `gfx`, `media` (MediaSource types, whether 720p/1080p
would play smoothly, about:support's codec table), `addon`, `js`.
`tools/memguard-test.py` checks the tab limiter, memory watchdog and WebGL menu item (`webos/chrome/`) in a running
build that has them installed (IPK, or `defaults/pref/autoconfig.js`, `webfox.cfg`, `webfox/` copied into the GRE dir).
`tools/im-test.sh` checks the on-screen keyboard module (`webos/im-module`) against a fake compositor; it needs no
display and no TV, only the webOS sysroot and Firefox's build sysroot.

`tools/request-order-test.py` tests that LG's Wayland requests (menus, on-screen keyboard) go out with the numbers of the
TV, which differ between webOS versions (#105, `patches/gtk/webos-request-order.h`): a stand-in for the TV's library, the
real client code. It needs the webOS sysroot and gcc.
`tools/screensaver-test.py launcher` tests the part that answers the TV's screen saver against a fake LG library (needs
only gcc); `firefox` tests over Marionette which videos count.
`tools/videoplayer-test.py` tests the launcher's hardware video player (`webos/launcher/videoplayer.c`, protocol in
`videoplayer.h`, #47) against a fake LG player; `--arm` does it with the TV's compiler in qemu.
`tools/hwvideo-test.py` tests the whole way from a page to that player (#58): it starts desktop builds with the fake
LG player and plays Firefox's own H.264 test files, as a file and as a stream. The Firefox side is
`dom/media/platforms/webos` (a patch in `patches/firefox`); `MOZ_LOG=WebOSPlayer:4` shows what it does.
Who gets the TV's only decoder (#60): a video asks for it when it is played, not when it is loaded, and takes it from
the one before, which is paused (`WV_LOST`) and starts over with a new engine at its position when it is played again. A
muted video never takes it from one with sound (`WV_BUSY`); it waits. That matters because the TV has no software decoder
for H.264 (`media.ffmpeg.system-video.enabled` is off): a refused video would be an error there, not a slower video. A
failure in the middle of a video is answered with one new engine. If LG's player never got ready in two tries, the
launcher removes its socket, and Firefox stops offering H.264 (`WebOSPlayer::IsEnabled`).
`tools/videohole-test.py` tests the hole in the window through which that video shows (#59): it runs the desktop build
in a small desktop of its own (Weston) with a magenta background, which has to be visible in the hole and nowhere else,
and compares the hole with the place the player gets. The video's frames are one transparent picture that is drawn as
opaque (`TextureFlags::VIDEO_HOLE`); the compositor reports its place for each frame (`CompositorWidget::SetVideoHole`).
`tools/remote-test.py` checks the remote's keys (`webos/chrome/WebfoxRemote.sys.mjs`, `WebfoxSpatialNav*.sys.mjs`)
in a running build the same way: `back` (menus, dialogs, separate windows, history, exit hint), `arrows` (links and
fields on a test page) and `toolbar` (page, toolbar and tabs); start a fresh browser for each. The keys are sent as
trusted key events (nsITextInputProcessor); the GTK side of the remote (LG's key codes) can only be tested on a TV.
`tools/tv-mode-test.py` checks TV mode (`WebfoxTvMode.sys.mjs`) the same way, against a small web server of its own
instead of YouTube. Run `toolbar` and TV mode in a real window, also a virtual one: focus differs in `--headless`.
`tools/net-audit.py` lists every outgoing connection of a fresh profile through a first start, a page, the add-ons
page, the once-a-day tasks and a second start, from Firefox's own network log (docs/PRIVACY.md, "Checked").
CI also runs `tools/check-features-doc.sh` (everything switched off is in docs/FEATURES.md) and
`tools/check-patches.sh` (patch series apply, generated patches are current). `tools/beta-ipk.sh` prepares a
tester IPK from a CI build (docs/MAINTAINING.md). The full TV build runs in `firefox-webos-hosted` on GitHub's
runners, by itself for every change to the package (docs/MAINTAINING.md, "Changes").

## Three ways to test

1. **Desktop build** (x86_64): same code, runs as a window on the build host (WSLg/Wayland).
   Fast UI and feature iteration. The window layer falls back to xdg-shell when webOS's shell is missing.
2. **ARM under qemu, no TV**: `qemu-arm <binary>` with `QEMU_LD_PREFIX=.tools/tvroot`.
   Headless only (no Mali GPU): page loads, screenshots, extension install, memory checks.
3. **On the TV** (developer mode, unrooted): `tools/tv.sh install|launch|close|remove|log|mem`.

## webOS facts that matter (details in notes/)

- 32-bit userland, soft-float ABI: C target `arm-webos-linux-gnueabi`, Rust target `armv7-unknown-linux-gnueabi`
- Compositor offers `wl_shell` + `wl_webos_shell`, **no xdg_shell**
- Native dev apps: `appinfo.json` with `"type": "native"`, bundled libs in `lib/`, env `APPID`, launch params in `argv[1]`
- Unrooted install: copy IPK to `/media/developer/temp`, call `com.webos.appInstallService/dev/install` via `luna-send-pub`
  (keep its stdin open: it exits on EOF)
- RAM is the hard limit: about 0.7-1 GB available to apps on a 2019 C9 (MemAvailable), shared with the TV's own
  services; measure processes by PSS, summed RSS overstates
- App ID `io.github.jgdkdofhr.webfox`. The app's own folder is not writable in Developer Mode: profile, caches and
  config live in `/media/developer/temp/<app ID>`; the launcher logs to `/tmp/webfox.log` (`.1` = previous run)
- Apps run as a different user than the developer-mode ssh login: from ssh you cannot kill them or read their
  `/proc` details. Quit webfox through Marionette, or install an IPK of the same app (that closes it)
- GTK theme: webfox ships `share/themes/webfox` and selects it with `etc/gtk-3.0/settings.ini` through
  `XDG_CONFIG_DIRS`. If an `org.gnome.desktop.interface` schema were reachable, GDK would ignore settings.ini
- With Marionette on, every page sees `navigator.webdriver = true` and YouTube stops after about a minute: switch
  it off for video tests
