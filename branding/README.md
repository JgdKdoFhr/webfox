# webfox brand assets

| File | Size | Use |
|------|------|-----|
| `icon.png` | 80x80 | webOS launcher icon (`appinfo.json` `icon`) |
| `largeIcon.png` | 130x130 | webOS large launcher tile (`largeIcon`) |
| `splashBackground.png` | 1920x1080 | splash screen while the app starts (`splashBackground`) |
| `splashBackground-loading.png` | 1920x1080 | splash variant with a "LAUNCHING..." bar (not used: the bar can't move) |
| `icon-512x512.png` | 512x512 | high-resolution icon (store listings, Homebrew Channel) |
| `brand-logo.png` | 1024x1024 | logo with wordmark (README, website) |
| `emblem-transparent.png` | 738x630 | emblem without background |
| `social-preview.png` | 1280x640 | GitHub social preview (link previews); source: `social-preview.html` |
| `emblem.svg` | vector | emblem without background |
| `icon-tile.svg` | vector | square icon tile on `#0B1622` (source for new icon sizes) |
| `brand-logo.svg` | vector | logo with wordmark, transparent background, white text: for dark backgrounds only |

The SVG wordmark is live text (system font), so it renders differently per system; convert it to paths for
final use.

Theme colour: `#0B1622` (`iconColor`, `bgColor`). `tools/package-webos.sh` copies the webOS files into the IPK.
The browser's own icons and logos (Firefox branding `browser/branding/webfox` in `patches/firefox/`) are rendered from
`icon-tile.svg` and `emblem.svg`; its wordmark is DejaVu Sans / DejaVu Sans Bold as outlines.

License: [CC0 1.0](LICENSE) (generated with Google Gemini, see [AI-DISCLOSURE.md](../AI-DISCLOSURE.md)). Using the
name and logo for modified builds: see [TRADEMARKS.md](../TRADEMARKS.md).

webfox is not affiliated with Mozilla; these assets are deliberately distinct from Firefox's trademarks.
