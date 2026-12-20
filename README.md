<p align="center"><img src="branding/brand-logo.png" alt="webfox" width="320"></p>

<p align="center">
  <a href="https://github.com/JgdKdoFhr/webfox/actions/workflows/ci.yml"><img src="https://github.com/JgdKdoFhr/webfox/actions/workflows/ci.yml/badge.svg" alt="checks"></a>
  <a href="https://github.com/JgdKdoFhr/webfox/actions/workflows/webos-deps.yml"><img src="https://github.com/JgdKdoFhr/webfox/actions/workflows/webos-deps.yml/badge.svg" alt="webOS build"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MPL--2.0-blue" alt="License: MPL-2.0"></a>
  <img src="https://img.shields.io/badge/status-early%20development-orange" alt="Status: early development">
</p>

# webfox

A real Gecko browser (the engine of Firefox) for LG webOS TVs — with WebExtensions like uBlock Origin and
Privacy Badger — that installs and runs on **unrooted** TVs in Developer Mode.

> **Status: early development.** Nothing to install for end users yet. The building blocks are being proven
> one by one on a 2019 LG OLED C9 (webOS 4.5).

**webfox** is an unofficial, independent build of Mozilla's Gecko engine. It is not made or endorsed by Mozilla.
"Firefox" is a trademark of the Mozilla Foundation and is used here only to describe the engine.

## Why this is hard

| webOS reality | What webfox does about it |
|---|---|
| 32-bit ARM userland (soft-float ABI), glibc 2.24, libraries from ~2016 | cross toolchain + a modern GTK/glib/cairo/pango/harfbuzz stack bundled in the app |
| The compositor speaks only `wl_shell` + LG's `wl_webos_shell` (no `xdg_shell`) | a GDK patch adding a webOS shell variant |
| No `wl_subcompositor`, which Firefox's Wayland backend requires | "direct surface" mode in Gecko's widget code (`patches/firefox/`) |
| Unrooted apps run jailed in Developer Mode | everything is installed via the regular developer app installer |
| ~350 MB of free RAM on a 2019 TV | lean defaults, memory budget enforced in tests |

## Progress

- [x] Device recon (webOS 4.10, Mali-G71 GLES 3.2, memory, compositor protocols) — [notes/](notes/)
- [x] Native Wayland/EGL window on the TV, unrooted — `spikes/hello-wayland`
- [x] Reproducible, project-local dev environment (no system-wide installs) — [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)
- [x] Desktop test build of Firefox ESR 153 + automated tests (pages, codecs, video, audio, extensions, memory)
- [x] GTK 3.24 stack cross-built for webOS; GTK window shows on the TV via the webOS shell patch — `spikes/gtk-hello`
- [x] First Firefox build for webOS (glibc 2.24 sysroot, softfp Rust, direct-surface mode); it starts on the TV
- [ ] Gecko on webOS: first page rendered on the TV (currently stops at a startup assertion)
- [ ] Remote control input, audio, video playback on the TV
- [ ] WebExtensions on the TV, memory tuning, packaging, releases

## Building

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). In short (Debian/Ubuntu-like host or WSL2):

```sh
tools/setup.sh                    # toolchains and tools into .tools/ (nothing system-wide except direnv)
direnv allow
tools/setup-desktop-runtime.sh    # runtime for the desktop test build
tools/build.sh desktop            # Firefox ESR desktop build (~15 min on 32 cores)
tests/run.py                      # automated tests
tools/build-webos-deps.sh         # GTK stack for webOS (armv7)
```

## Community

- Questions and help: [Discussions](../../discussions), see [SUPPORT.md](SUPPORT.md)
- Contributing: [CONTRIBUTING.md](CONTRIBUTING.md), [Code of Conduct](CODE_OF_CONDUCT.md)
- Security problems: privately, see [SECURITY.md](SECURITY.md)
- How AI is used in this project: [AI-DISCLOSURE.md](AI-DISCLOSURE.md)

## Licenses

- webfox's own code: [MPL-2.0](LICENSE), like Firefox
- `patches/gtk/`: changes to GTK, LGPL-2.1-or-later (GTK's license)
- `gdk/wayland/protocol/webos-shell.xml` inside the GTK patch: © LG Electronics, Apache-2.0 (header kept)
- `patches/firefox/`: changes to Firefox, MPL-2.0
- `branding/` (logo, icons, splash): [CC0](branding/LICENSE); name and logo use: [TRADEMARKS.md](TRADEMARKS.md)
- Firefox, GTK and all other upstream sources are downloaded at build time and keep their own licenses
