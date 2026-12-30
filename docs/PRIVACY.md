# Privacy in webfox

webfox is built from Firefox ESR. Firefox talks to Mozilla and partner services in many places. webfox removes the
connections that exist only for Mozilla's product work (telemetry, studies, ads, recommendations) and keeps the ones
that protect you. This page lists both, so you can check what leaves your TV.

webfox has no server of its own and collects nothing. The TV's own software (webOS, LG services) is outside
webfox's control and is not covered here.

## Removed or switched off

All features webfox switches off, also those without a privacy reason, are listed in [FEATURES.md](FEATURES.md).

| What | How |
|---|---|
| Telemetry, usage and health reports | Built without telemetry reporting (it is only on in Mozilla's official builds) and without the crash reporter; all upload prefs off |
| Studies and experiments (Normandy, Shield, Nimbus) | Off, also Firefox Labs, which on its own keeps Nimbus running (`nimbus.labs.enabled`, a webfox patch): Nimbus starts no experiment loader and evaluates nothing |
| New tab feeds, sponsored tiles, stories, weather | New tabs open `about:blank`; all feeds off |
| Captive portal and connectivity checks | Off (`network.captive-portal-service.enabled`, `network.connectivity-service.enabled`) |
| Mozilla account and Sync | Off (`identity.fxaccounts.enabled`); the account button and menu entry are hidden, the settings say "Account settings are unavailable" |
| Firefox Suggest (Merino) in the address bar | Off; the Merino endpoint is empty. Firefox switches Suggest on by itself in some countries, so webfox stores `false` as your own setting once |
| Trending searches in the address bar | Off (`browser.urlbar.suggest.trending`): nothing goes to your search engine before you type |
| Download checks at Google | Off (`browser.safebrowsing.downloads.remote.enabled`): they would send the address, file name and hash of downloaded programs to Google |
| Add-on recommendations on the add-ons page | Off (`extensions.getAddons.showPane`, `browser.discovery.enabled`) |
| Region detection over the network | Off: no lookup at `location.services.mozilla.com`, also not on the first start (`browser.region.network.url` is empty, `browser.region.update.enabled`). The search engines on offer follow the language instead of the country |
| Web Push (`push.services.mozilla.com`) | Off (`dom.push.enabled`): no permanent connection to Mozilla; websites cannot send push notifications |
| Browser updates | Built without the updater; update webfox by installing a new IPK |
| Plugin downloads (OpenH264, Widevine) | Off (`media.gmp-manager.updateEnabled`) |
| System add-on updates (`aus5.mozilla.org`) | Off (`extensions.systemAddon.update.enabled`); Mozilla does not serve them to unofficial builds anyway |

## Kept for security

| Channel | Server | What it sends | Why it stays |
|---|---|---|---|
| Remote Settings | `firefox.settings.services.mozilla.com`; files from `firefox-settings-attachments.cdn.mozilla.net`; the certificates that sign the data from `content-signature-2.cdn.mozilla.net` | On the first start, the current data of about 30 collections and their files (about 25 MB: revocation filters, tracking-protection lists, search engine icons, ...); then a request for changed data about once a day (polling; Web Push is off). No user or device ID | Delivers the security data below: certificate revocation filters, intermediate certificates, the add-on blocklist, tracking-protection lists. Some collections serve features that are off in webfox (for example Mozilla's list of experiments, AI prompts, top sites); Remote Settings keeps them up to date because its first-start bundle contains them, but nothing reads them |
| Certificate revocation (CRLite) | via Remote Settings | Nothing per site: the revocation filters are downloaded and checked locally | Stops connections that use revoked certificates |
| OCSP | The certificate authority of a site | For EV certificates and certificates outside the CRLite data: the certificate's serial number, which tells the authority which site you visit | Revocation check where CRLite has no answer |
| Add-on blocklist | via Remote Settings | Nothing per add-on: the list is downloaded | Disables add-ons that Mozilla found to be malicious |
| Extension updates | `versioncheck.addons.mozilla.org` (add-ons from addons.mozilla.org) or the add-on's own update server | About once a day per add-on: add-on ID and version, the Firefox version webfox is based on, OS, ABI and locale | Security fixes for extensions such as uBlock Origin |
| Tracking-protection lists | via Remote Settings | Nothing per site: the lists are downloaded | Enhanced Tracking Protection |

### Phishing and malware warnings (Safe Browsing)

Firefox gets its phishing and malware lists from Google Safe Browsing and needs a Google API key for that. webfox is
built without a key, and Firefox switches the Google provider off when the key is missing. So out of the box webfox
**does not warn about phishing or malware sites**, and nothing is sent to Google. Tracking protection is not
affected (its lists come from Mozilla). There are two ways to get warnings:

**Without Google: uBlock Origin (recommended).** uBlock Origin checks pages against its lists on the TV; the lists
come from their authors, not from Google. "uBlock filters – Badware risks" and "Online Malicious URL Blocklist" are on
by default, and you can add "Phishing URL Blocklist" in its filter list settings. When a page is on one of these
lists, uBlock Origin shows a warning instead. uBlock Origin installs and runs on the test TV (see [FEATURES.md](FEATURES.md)).

**With your own Google key.** How Safe Browsing works: Firefox downloads lists of shortened fingerprints (hashes) of
dangerous addresses and checks every page on the TV. Only when an address matches does it ask Google, and then it
sends the first few bytes of the fingerprint, not the address. These lookups carry no cookies; the list downloads use
a cookie store of their own, separate from any Google login. Google does see your IP address and when the TV fetches
the lists. The catch with your own key: the key belongs to your Google Cloud project, so Google can link these
requests to your Google account. (In Firefox from Mozilla, everyone shares Mozilla's key.) Google allows the free
Safe Browsing API for non-commercial use only. The lists also take some memory and flash storage.

1. In the Google Cloud console, create a project, enable the "Safe Browsing API" and create an API key for it
   (restrict the key to that API).
2. In webfox, open `about:config`, add a string preference `webfox.safebrowsing.apiKey` and enter the key.
3. Restart webfox. It then updates the lists and checks pages with your key. To switch it off again, reset the
   preference and restart.

Download checks stay off either way (see above).

## Checked

The list above is checked with `tools/net-audit.py` (#25): a fresh profile, a log of every name lookup and HTTP
request from the first second on, through a first start with 3 minutes idle, one page, the add-ons page, the
once-a-day tasks (forced) and a second start. Last run: webfox 0.3.0 on Firefox ESR 153.9.0, desktop build with the
TV's settings. Besides the page itself, only the three Remote Settings servers above were contacted.

## Only when you use a feature

- **Search:** what you type into the address bar goes to your search engine when you search. Search suggestions are
  on, so it also goes there while you type, from the second letter on, but not when it looks like a web address and
  not in private windows. To stop that, switch off search suggestions in the settings (Search); the address bar then
  only suggests from your history, bookmarks, open tabs and earlier searches.
- **Location:** only when a website asks and you allow it. webfox has no Google location key, so location lookups over
  the network do not work.
- **YouTube for TV:** on YouTube's TV interface, webfox identifies itself as an LG TV (webOS TV 22) instead of Firefox,
  because YouTube only shows it to TVs. Other pages and sites are not affected. Switch it off in the menu.
- **Help links** in menus open support.mozilla.org when you select them.
- **Installing extensions** from addons.mozilla.org works like in Firefox.
- **DNS:** webfox uses the TV's DNS; DNS over HTTPS is off unless you switch it on.

## Logs on the TV

webfox writes a log to `/tmp/webfox.log` on the TV (RAM, cleared at restart). It can contain addresses of pages you
visit. It never leaves the TV unless you copy it yourself, so check it for private data before you attach it to an
issue.

## Checking it yourself

All prefs are in `tools/package-webos.sh` (the `webfox-webos.js` block) and the build options in `mozconfigs/webos`.
The connections of a fresh profile are audited in the issue tracker (milestone "M7 – Privacy & security hardening").
