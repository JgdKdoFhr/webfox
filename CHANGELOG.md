# Changelog

All notable changes to webfox. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
webfox uses [semantic versioning](https://semver.org/) for its own version (see
[docs/MAINTAINING.md](docs/MAINTAINING.md), "Versions"). Every release names the Firefox ESR version it is built on.

## [Unreleased]

### Added

- The TV's screen saver stays off while a video with sound or a live stream plays in the visible tab. On other pages it
  starts as before, which protects OLED screens (#50).
- YouTube opens in its interface for TVs, made for the remote. "YouTube for TV" in the menu switches between it and the
  normal website (#49).

### Fixed

- With little free memory, the memory guard switched back and forth between its two warning levels and cleaned up more
  often than intended, which could make the page stutter (#83).
- The troubleshooting page (about:support) stayed empty (#99).
- On newer TVs, webfox sent some requests for menus and the on-screen keyboard with the wrong number, as LG changed
  their order after webOS 4. That probably closed webfox when a menu opened (#105; not yet confirmed on such a TV).

### Changed

- Groundwork for hardware video (#47): the launcher can play H.264 on LG's player, Firefox can send it videos, and the
  page has a hole where the picture shows. Several videos share the TV's one decoder: the one started last plays (#60).
  Off for now, as it is not finished (`media.webos.hwvideo.enabled`).
- Mozilla's lists for features that webfox switches off (AI prompts, experiments, translations) are not stored or kept
  up to date any more (#56).
- The package has the information Homebrew Channel needs to list webfox; it is not listed there yet (#87).

## [0.3.0] - 2026-12-30

First public test version. Firefox ESR 153.9.0. Tested on one TV, an LG OLED C9 (webOS 4.10.2).

### Added

- The remote's Back key works like in TV apps: it closes menus, dialogs and separate windows (About, Library,
  Page Info), leaves fullscreen and goes back a page. A tab opened from a link closes and you are back on the tab it
  came from. On the first page, Back asks "Press Back again to exit webfox" (#48, #54).
- The arrow keys move the focus to the nearest link, button or field in that direction, with a cyan frame, and OK
  opens it; where nothing is left in that direction they scroll as before. Pages that use the arrow keys themselves
  get them first (#48). Up at the top of a page goes to the toolbar, Up again to the tabs: Left and Right move along
  them, OK opens, Down goes back. Thicker focus frames in the toolbar and the tabs. Switch off:
  `webfox.remote.arrowNavigation`.

### Changed

- The package contains the licenses and source links of all bundled software (folder `licenses/`).
- LG's keyboard opens when you click a text field or press OK on it, no longer when a page or the arrow keys move the
  focus to a field, for example a search box that a page focuses when it loads, or the address bar at the start
  (Firefox patch 0016, #48).

### Removed

- The region lookup at `location.services.mozilla.com` on the first start: Firefox made it whenever no region was
  stored, although region updates were already off. Search engines now follow the language instead of the country
  (#25).
- Firefox Labs (the experimental features in the settings): on its own it kept Nimbus, Mozilla's experiments system,
  running (Firefox patch 0017, #25). An audit of all outgoing connections on a fresh profile found nothing else besides
  the pages you visit and Mozilla's Remote Settings (docs/PRIVACY.md).

### Fixed

- Back closed webfox from anywhere, also from Help > About, which had no other way to close (#54): LG's system UI
  kept the key for itself. On webOS 4.10 it hands the key over only when the window also sets its key mask.
- Closing a separate window (About, Library, Page Info) left webfox for the TV's home screen: the TV minimizes the main
  window when a second one opens and does not bring it back by itself (#54).
- Opening LG's keyboard with OK could leave Enter pressed for good: the page then loaded endlessly and the address bar
  could not be used until webfox was restarted. The keyboard now opens when OK is released (#48).

### Known issues

- Video is decoded in software: YouTube plays, 720p is usable, 1080p stutters on a 2019 C9. Sites that offer only
  H.264 or HEVC don't play. No DRM (Netflix and similar). Hardware decoding is in the works (#47).
- Firefox's content sandbox cannot run in the webOS app environment, so a security hole in Firefox could reach
  webfox's data. Don't sign in to important accounts.
- The arrow keys don't reach into frames and some web components; use the pointer there.
- No updates by itself: install a newer version over the old one.

## [0.2.0] - 2026-12-23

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
- H.264 and HEVC videos are no longer offered to sites: the TV's own decoder library decodes only their first frame
  (pages got "file is corrupt"). YouTube uses VP9 and is not affected.

### Removed

- Telemetry, studies, sponsored content, Firefox Suggest, Mozilla account and Sync, AI features, address and
  credit-card autofill, Picture-in-Picture, download checks at Google, trending searches, the address bar's group
  headings ("Firefox Suggest" above your own bookmarks and history). Full list with reasons and
  how to switch things back on: [docs/FEATURES.md](docs/FEATURES.md).

### Known issues

- Video is decoded in software: YouTube plays, 720p is usable, 1080p stutters on a 2019 C9. Sites that offer only
  H.264 or HEVC don't play, and a Jellyfin server has to convert such files. No DRM (Netflix and similar).
- Help > About opens a window without a close button, and Back on the remote then closes webfox (#54).
- Arrow keys scroll the page; moving from link to link is not possible yet.
- Firefox's content sandbox cannot run in the webOS app environment.
- Tested on one TV model so far.

[Unreleased]: https://github.com/JgdKdoFhr/webfox/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/JgdKdoFhr/webfox/releases/tag/v0.3.0
[0.2.0]: https://github.com/JgdKdoFhr/webfox/tree/v0.2.0
