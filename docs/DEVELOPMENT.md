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

Machine-specific settings (TV ssh alias, IPs) go in `.envrc.local` (git-ignored), e.g. `export FXW_TV_SSH=mytv`.

| Path | Content | In git |
|---|---|---|
| `toolchain/` | webOS cross toolchain (buildroot-nc4, `arm-webos-linux-gnueabi`, GCC 16) | no |
| `.tools/` | qemu-arm, xz, unzip, uv + Python, rustup/cargo, `tvroot/` (TV runtime libs) | no |
| `.mozbuild/` | Firefox bootstrap toolchains (clang, node, nasm, cbindgen, sysroots) | no |
| `src/` | Firefox ESR source | no |
| `build/` | object dirs (`obj-desktop`, `obj-webos`) | no |

## Automated tests

`tests/run.py` starts a fresh headless desktop build and checks: page load, rendering, codecs (H.264/AAC/VP9/AV1/Opus),
video playback, audio backend, uBlock Origin + Privacy Badger install from AMO, uBlock blocking a tracker, and total
memory against the TV budget (`--memory-budget`, default 350 MB). Results: `build/test-out/results.json`.
`tools/fxq.py` queries a running build (gfx, media, addon, js) via Marionette.
`tools/memguard-test.py` checks the tab limiter, memory watchdog and WebGL menu item (`webos/chrome/`) in a running
build that has them installed (IPK, or `defaults/pref/autoconfig.js`, `webfox.cfg`, `webfox/` copied into the GRE dir).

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
- RAM is the hard limit: ~350 MB free on a 2019 C9 while the TV runs
