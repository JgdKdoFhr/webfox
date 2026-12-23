# Changelog

All notable changes to webfox. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
webfox uses [semantic versioning](https://semver.org/) for its own version (see
[docs/MAINTAINING.md](docs/MAINTAINING.md), "Versions"). Every release names the Firefox ESR version it is built on.

## [Unreleased]

## [0.2.0] - unreleased

First build for testers. Firefox ESR 153.9.0. Tested on an LG OLED C9 (webOS 4.10.2).

### Added

- Runs on unrooted LG webOS TVs in Developer Mode: native 32-bit ARM build, GTK patched for LG's compositor,
  popups and menus as layers of the app window, LG's on-screen keyboard.
- Memory guard: at most 5 loaded tabs (the least recently used ones unload and reload when selected) and a watchdog
  that frees memory when the TV runs low.
- Hold OK on the remote to open context menus (tabs, links, images, pages).
- webfox branding and a dark theme, also for GTK's menus, tooltips and selection colours; entries in menus and
  panels highlight in the same strong cyan.
- Optional Google Safe Browsing with your own API key (`webfox.safebrowsing.apiKey`); uBlock Origin's malware lists
  are the recommended way without Google.
- Version and commit in the About dialog and in `/tmp/webfox.log`.

### Changed

- Faster start: about 3.1 s from process start to the first picture on the C9 (warm), from about 4.1 s.
- The "security sandbox is disabled" warning can be closed, and "Don't show again" hides it for good.

### Removed

- Telemetry, studies, sponsored content, Firefox Suggest, Mozilla account and Sync, AI features, address and
  credit-card autofill, Picture-in-Picture, download checks at Google, trending searches, the address bar's group
  headings ("Firefox Suggest" above your own bookmarks and history). Full list with reasons and
  how to switch things back on: [docs/FEATURES.md](docs/FEATURES.md).

### Known issues

- No hardware video decoding and no DRM; video playback is not tested on the TV yet.
- Arrow keys scroll the page; moving from link to link is not possible yet.
- Firefox's content sandbox cannot run in the webOS app environment.
- Tested on one TV model so far.

[Unreleased]: https://github.com/JgdKdoFhr/webfox/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/JgdKdoFhr/webfox/releases/tag/v0.2.0
