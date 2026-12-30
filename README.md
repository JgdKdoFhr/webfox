<p align="center"><img src="branding/brand-logo.png" alt="webfox" width="320"></p>

<p align="center">
  <a href="https://github.com/JgdKdoFhr/webfox/actions/workflows/ci.yml"><img src="https://github.com/JgdKdoFhr/webfox/actions/workflows/ci.yml/badge.svg" alt="checks"></a>
  <a href="https://github.com/JgdKdoFhr/webfox/actions/workflows/firefox-webos-hosted.yml"><img src="https://github.com/JgdKdoFhr/webfox/actions/workflows/firefox-webos-hosted.yml/badge.svg" alt="Firefox for webOS"></a>
  <a href="https://github.com/JgdKdoFhr/webfox/actions/workflows/webos-deps.yml"><img src="https://github.com/JgdKdoFhr/webfox/actions/workflows/webos-deps.yml/badge.svg" alt="GTK stack for webOS"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MPL--2.0-blue" alt="License: MPL-2.0"></a>
  <img src="https://img.shields.io/badge/status-early%20development-orange" alt="Status: early development">
</p>

# webfox

A real Gecko browser (the engine of Firefox) for LG webOS TVs — with WebExtensions like uBlock Origin and
Privacy Badger — that installs and runs on **unrooted** TVs in Developer Mode.

> **Status: early development, tested on one TV model.** webfox 0.3.0 (based on Firefox ESR 153.9) runs on a 2019 LG
> OLED C9 (webOS TV 4.5, firmware 4.10.x): pages render, menus and popups work, the remote's pointer (hold OK for
> context menus), Back, arrow keys and the on-screen keyboard work, and uBlock Origin and Privacy Badger install and
> run. Expect rough edges and do not sign in to important accounts: Firefox's content sandbox cannot run on webOS
> ([docs/FEATURES.md](docs/FEATURES.md)).
> **Download:** the [releases page](../../releases) has the installation package (IPK); [docs/TESTING.md](docs/TESTING.md)
> explains how to install it and how to report how it runs on your TV. Planning happens in the
> [milestones](../../milestones) and [issues](../../issues).

![webfox on an LG OLED C9: the uBlock Origin page on addons.mozilla.org, with uBlock Origin and Privacy Badger installed](docs/images/webfox-tv.png)

**webfox** is an unofficial, independent build of Mozilla's Gecko engine. It is not made or endorsed by Mozilla.
"Firefox" is a trademark of the Mozilla Foundation; see [TRADEMARKS.md](TRADEMARKS.md).

## What webfox does differently

- **Made for the remote:** Back closes what is open and goes back a page, and asks before it exits; the arrow keys
  move from link to link (a cyan frame shows where you are), Up at the top of a page goes to the toolbar and the
  tabs; LG's keyboard opens only when you click a text field or press OK on it.
- **Built for the TV's memory:** one web content process, capped caches, at most 5 loaded tabs (the least recently
  used ones are unloaded and reload when selected) and a watchdog that frees memory when the TV runs low.
- **Privacy:** no telemetry, studies, AI features or promotions. Security services that protect you (certificate
  revocation, the add-on blocklist, extension updates) stay on; phishing and malware warnings need uBlock Origin or
  your own Google key. What leaves the TV and why: [docs/PRIVACY.md](docs/PRIVACY.md).
- **Its own look:** webfox branding and a dark theme in the webfox colours, legible from the couch; a blank new tab
  page; a WebGL on/off switch in the menu.
- **What works and what is switched off:** every feature webfox turns off or limits, why, and how to switch it back
  on: [docs/FEATURES.md](docs/FEATURES.md). Not possible on the TV: copy and paste, DRM-protected video (Netflix and
  others in the browser), video calls.
- **Still Firefox for websites and extensions:** the user agent and the application ID stay Firefox's, so sites and
  add-ons from addons.mozilla.org treat webfox as Firefox.

## Why this is hard

| webOS reality | What webfox does about it |
|---|---|
| 32-bit ARM userland (soft-float ABI), glibc 2.24, libraries from ~2016 | cross toolchain + a modern GTK/glib/cairo/pango/harfbuzz stack bundled in the app |
| The compositor speaks only `wl_shell` + LG's `wl_webos_shell` (no `xdg_shell`) | a GDK patch adding a webOS shell variant |
| No `wl_subcompositor`, which Firefox's Wayland backend requires | "direct surface" mode in Gecko's widget code (`patches/firefox/`) |
| Popups: the compositor stretches every extra surface of an app to full screen, and its surface-group bookkeeping can crash it | popups as full-screen layers drawn at the popup position, attached so the compositor's bug is never hit ([notes](notes/04-popup-layers-lsm.md)) |
| Unrooted apps run jailed in Developer Mode | everything is installed via the regular developer app installer |
| About 0.7–1 GB of RAM for apps, shared with the TV's own services | fewer processes, smaller caches, tab limit and memory watchdog |

## Progress

- [x] Device recon (webOS 4.10, Mali-G71 GLES 3.2, memory, compositor protocols) — [notes/](notes/)
- [x] Native Wayland/EGL window on the TV, unrooted — `spikes/hello-wayland`
- [x] Reproducible, project-local dev environment (no system-wide installs) — [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)
- [x] Desktop test build of Firefox ESR 153 + automated tests (pages, codecs, video, audio, extensions, memory)
- [x] GTK 3.24 stack cross-built for webOS; GTK window shows on the TV via the webOS shell patch — `spikes/gtk-hello`
- [x] Firefox on the TV: pages, menus and popups, remote pointer, typing with the on-screen keyboard (M4)
- [x] Memory strip-down: fewer processes, capped caches, tab limit, memory watchdog, slimmer build (M5)
- [x] webfox branding and theme (browser and GTK), version 0.2.0 for the first testers
- [ ] Faster startup (M6): first picture about 3.1 s after the browser process starts on the C9 (warm start), down from about 4.1 s
- [ ] Privacy and security hardening (M7): connection audit done (only Mozilla's Remote Settings besides the pages
  you visit, `tools/net-audit.py`); still open: telemetry and studies removed from the build, the content sandbox
- [x] uBlock Origin and Privacy Badger on the TV
- [ ] TV essentials (M10): the remote's Back and arrow keys (page, toolbar, tabs) done; still open: hardware video
  through LG's decoder (H.264 up to 1080p30 on webOS 4, planned in #47), a TV mode for sites, no screen saver during
  video
- [x] Public repository and first release, 0.3.0 (M9)

## Building

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). In short (Debian/Ubuntu-like host or WSL2):

```sh
tools/setup.sh                    # toolchains and tools into .tools/ (nothing system-wide except direnv)
direnv allow
tools/setup-desktop-runtime.sh    # runtime for the desktop test build
tools/firefox-source.sh sync      # Firefox ESR source with patches/firefox applied
tools/build.sh desktop            # Firefox ESR desktop build (~15 min on 32 cores)
tests/run.py                      # automated tests

tools/build-webos-deps.sh         # GTK stack for webOS (armv7)
tools/build.sh webos              # Firefox for webOS
tools/package-webos.sh            # IPK in build/ipk/
```

On a TV in Developer Mode (its ssh alias goes in `.envrc.local`, e.g. `export FXW_TV_SSH=mytv`):

```sh
tools/tv.sh install build/ipk/io.github.jgdkdofhr.webfox_<version>_arm.ipk   # version: deps/versions.env
tools/tv.sh launch io.github.jgdkdofhr.webfox
```

## Community

- Testing on your TV: [docs/TESTING.md](docs/TESTING.md)
- Changes per version: [CHANGELOG.md](CHANGELOG.md)
- Questions and help: [Discussions](../../discussions), see [SUPPORT.md](SUPPORT.md)
- Contributing: [CONTRIBUTING.md](CONTRIBUTING.md), [Code of Conduct](CODE_OF_CONDUCT.md)
- Security problems: privately, see [SECURITY.md](SECURITY.md)
- How AI is used in this project: [AI-DISCLOSURE.md](AI-DISCLOSURE.md)

## Licenses

- webfox's own code: [MPL-2.0](LICENSE), like Firefox
- `patches/gtk/`: changes to GTK, LGPL-2.1-or-later (GTK's license)
- `patches/gtk/webos-shell.xml` and `patches/gtk/webos-surface-group.xml`: © LG Electronics, Apache-2.0 (headers
  kept); `webos-surface-group.xml` is modified (request order of the TV's compositor), as noted in its header
- `patches/firefox/`: changes to Firefox, MPL-2.0; the webfox branding images in them come from `branding/`
- `branding/` (logo, icons, splash): [CC0](branding/LICENSE); name and logo use: [TRADEMARKS.md](TRADEMARKS.md)
- Firefox, GTK and all other upstream sources are downloaded at build time and keep their own licenses. What the
  package contains, with licenses and source links: [licenses/components.tsv](licenses/components.tsv); every package
  carries this list and the license texts in its folder `licenses/`
