# Testing webfox on your TV

Thanks for testing! webfox is a Firefox-based browser for LG webOS TVs. It is in development: things will break,
and that is exactly what we want to find out. What works and what is switched off is listed in
[FEATURES.md](FEATURES.md); the known limits of each version are in [CHANGELOG.md](../CHANGELOG.md).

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
2. Install the IPK, a file named like `io.github.jgdkdofhr.webfox_0.2.0_arm.ipk`:
   - **Dev Manager:** add your TV, open **Apps**, choose **Install** and pick the file.
   - **Command line:** `ares-install -d <your-tv> io.github.jgdkdofhr.webfox_0.2.0_arm.ipk`
3. Open **webfox** from the TV's app list.

Updating: install a newer IPK the same way; your bookmarks and settings stay. Removing the app deletes them.

## Checklist

Copy this, fill it in, and send it back.

```
TV model:
webOS version (Settings > Support > TV information):
Developer Mode or rooted:
webfox version (Menu > Help > About webfox, or the IPK file name):

1. Install and start: does the window appear? Roughly how many seconds until you see the browser?
2. Browsing: open 3-4 sites you use. Anything broken, slow or drawn wrong?
3. Address bar: does LG's keyboard come up, and does typing work?
4. Remote: pointer, scroll wheel, OK, Back. Hold OK on a link or a tab for half a second: does a menu open?
5. Menus: the menu button (three lines), context menus, the settings page. Anything off screen or unreadable?
6. Video: a YouTube video at 720p and at 1080p for a few minutes each. Smooth, stuttering, or no picture?
   (Hold OK on the video > Stats for nerds shows the dropped frames.)
7. Extensions: install uBlock Origin from addons.mozilla.org. Does it install and block ads?
8. Memory: use it normally for 20-30 minutes with a few tabs. Did the TV get slow, close the app, or warn about
   memory?
9. Anything else you noticed.
```

## If something goes wrong

Tell us what you did right before it happened, and what the TV showed.

With Developer Mode (ssh) or root you can also send the log, `/tmp/webfox.log` (the previous run's log is
`/tmp/webfox.log.1`). The TV clears both when it restarts. The log can contain addresses of pages you visited:
read it before you send it, and remove anything private.

A yellow bar saying "The security sandbox is disabled" is expected: the webOS app environment cannot run Firefox's
sandbox ([FEATURES.md](FEATURES.md), Security trade-offs). "Don't show again" hides it.
