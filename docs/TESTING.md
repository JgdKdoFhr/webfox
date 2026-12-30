# Testing webfox on your TV

Thanks for testing! webfox is a Firefox-based browser for LG webOS TVs. It is in development: things will break,
and that is exactly what we want to find out. This guide is complete on its own; you need nothing else to test.

## What to expect

What works:

- Browsing with the Magic Remote: point and click, scroll wheel, OK and Back. Hold OK for half a second to open a
  context menu (tabs, links, images).
- Back closes what is open (menus, dialogs, windows such as Help > About, fullscreen), then goes back a page. On the
  first page it asks "Press Back again to exit webfox".
- Typing with LG's on-screen keyboard. It opens when you click a text field or press OK on it, not when a page or
  the arrow keys move to a field.
- The arrow keys move from link to link (cyan frame), OK opens; where nothing is left they scroll. Up at the top of a
  page goes to the toolbar and then the tabs; OK on a tab switches to it.
- Extensions from addons.mozilla.org, including the full uBlock Origin and Privacy Badger.
- At most 5 tabs stay loaded at a time; older tabs unload to save memory and reload when you select them.
- No telemetry, studies, sponsored content or Mozilla account.

Known limits of this version:

- Video is decoded in software. YouTube plays; 720p is fine, 1080p stutters (at least on a 2019 TV).
- Sites that offer video only as H.264 or HEVC don't play, and Jellyfin's direct play doesn't work. That needs
  LG's hardware decoder, which is planned.
- No DRM video (Netflix and similar).
- The arrow keys don't reach into frames and some web components yet; use the pointer there.
- Pages don't get the Back key, so YouTube's TV interface can't use it.
- No copy and paste: webOS offers apps no clipboard.
- Firefox's content sandbox cannot run in webOS's app environment, so a security hole in Firefox could reach
  webfox's data. A yellow bar says so at every start ("Don't show again" hides it). Don't sign in to important
  accounts on a test build.

## What you need

- An LG TV with webOS 4 or newer
- Either LG's **Developer Mode** (no root needed) or a **rooted** TV with Homebrew Channel
- A computer on the same network, with [webOS Dev Manager](https://github.com/webosbrew/dev-manager-desktop) or LG's
  command-line tools (`ares-cli`)

Developer Mode switches itself off after 50 hours unless you renew it (the Developer Mode app or Dev Manager can do
that); apps installed through it go with it.

## Install

1. Check the download: the `.sha256` file next to the IPK holds its checksum (`sha256sum -c <file>.sha256` on Linux
   or macOS, `Get-FileHash` on Windows).
   Optional, for releases after 0.3.0 (not test builds): check that GitHub built the file from this repository, with the
   [GitHub CLI](https://cli.github.com) (signed in):
   `gh attestation verify <file>.ipk --repo JgdKdoFhr/webfox --signer-workflow JgdKdoFhr/webfox/.github/workflows/release.yml`
2. Install the IPK, a file named like `io.github.jgdkdofhr.webfox_0.3.0_arm.ipk`:
   - **Dev Manager:** add your TV, open **Apps**, choose **Install** and pick the file.
   - **Command line:** `ares-install -d <your-tv> io.github.jgdkdofhr.webfox_0.3.0_arm.ipk`
3. Open **webfox** from the TV's app list.

Updating: install a newer IPK the same way; your bookmarks and settings stay. Removing the app deletes them.

## Checklist

Copy this, fill it in, and post it as a
[device report](https://github.com/JgdKdoFhr/webfox/issues/new?template=device-report.yml). It is public: leave out
anything private.

```
TV model:
webOS version (Settings > Support > TV information):
Developer Mode or rooted:
webfox version (Menu > Help > About webfox, or the IPK file name):

1. Install and start: does the window appear? Roughly how many seconds until you see the browser?
2. Browsing: open 3-4 sites you use. Anything broken, slow or drawn wrong?
3. Address bar: does LG's keyboard come up when you click it or press OK, and does typing work?
4. Remote: pointer, scroll wheel, OK. Hold OK on a link or a tab for half a second: does a menu open? Back: does it
   close a menu and Help > About, go back a page, and ask before exiting? Arrow keys: does the cyan frame move to
   the link you expect, and does OK open it? Up at the top of a page: do you get to the toolbar and the tabs?
5. Menus: the menu button (three lines), context menus, the settings page. Anything off screen or unreadable?
6. Video: a YouTube video at 720p and at 1080p for a few minutes each. Smooth, stuttering, or no picture?
   (Hold OK on the video > Stats for nerds shows the dropped frames.)
7. Extensions: install uBlock Origin from addons.mozilla.org. Does it install and block ads?
8. Memory: use it normally for 20-30 minutes with a few tabs. Did the TV get slow, close the app, or warn about
   memory?
9. Anything else you noticed.
```

## If something goes wrong

Open a [bug report](https://github.com/JgdKdoFhr/webfox/issues/new?template=bug.yml): what you did right before it
happened, and what the TV showed.

With Developer Mode (ssh) or root you can also send the log, `/tmp/webfox.log` (the previous run's log is
`/tmp/webfox.log.1`). The TV clears both when it restarts. The log can contain addresses of pages you visited:
read it before you send it, and remove anything private.
