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
| Studies and experiments (Normandy, Shield, Nimbus) | Off |
| New tab feeds, sponsored tiles, stories, weather | New tabs open `about:blank`; all feeds off |
| Captive portal and connectivity checks | Off (`network.captive-portal-service.enabled`, `network.connectivity-service.enabled`) |
| Mozilla account and Sync | Off (`identity.fxaccounts.enabled`); the account button and menu entry are hidden, the settings say "Account settings are unavailable" |
| Firefox Suggest (Merino) in the address bar | Off; the Merino endpoint is empty. Firefox switches Suggest on by itself in some countries, so webfox stores `false` as your own setting once |
| Add-on recommendations on the add-ons page | Off (`extensions.getAddons.showPane`, `browser.discovery.enabled`) |
| Region detection over the network | Off (`browser.region.update.enabled`) |
| Web Push (`push.services.mozilla.com`) | Off (`dom.push.enabled`): no permanent connection to Mozilla; websites cannot send push notifications |
| Browser updates | Built without the updater; update webfox by installing a new IPK |
| Plugin downloads (OpenH264, Widevine) | Off (`media.gmp-manager.updateEnabled`) |
| System add-on updates (`aus5.mozilla.org`) | Off (`extensions.systemAddon.update.enabled`); Mozilla does not serve them to unofficial builds anyway |

## Kept for security

| Channel | Server | What it sends | Why it stays |
|---|---|---|---|
| Remote Settings | `firefox.settings.services.mozilla.com` | A request for changed data, about once a day (polling; Web Push is off). No user or device ID | Delivers the security data below: certificate revocation filters, intermediate certificates, the add-on blocklist, tracking-protection lists |
| Certificate revocation (CRLite) | via Remote Settings | Nothing per site: the revocation filters are downloaded and checked locally | Stops connections that use revoked certificates |
| OCSP | The certificate authority of a site | For EV certificates and certificates outside the CRLite data: the certificate's serial number, which tells the authority which site you visit | Revocation check where CRLite has no answer |
| Add-on blocklist | via Remote Settings | Nothing per add-on: the list is downloaded | Disables add-ons that Mozilla found to be malicious |
| Extension updates | `versioncheck.addons.mozilla.org` (add-ons from addons.mozilla.org) or the add-on's own update server | About once a day per add-on: add-on ID and version, the Firefox version webfox is based on, OS, ABI and locale | Security fixes for extensions such as uBlock Origin |
| Tracking-protection lists | via Remote Settings | Nothing per site: the lists are downloaded | Enhanced Tracking Protection |

### Safe Browsing (phishing and malware warnings) does not work yet

Firefox gets its phishing and malware lists from Google Safe Browsing and needs a Google API key for that. webfox is
built without a key, and Firefox switches the Google provider off when the key is missing. So webfox currently
**does not warn about phishing or malware sites**, and nothing is sent to Google. Tracking protection is not
affected (its lists come from Mozilla). See the issue tracker for how this should be solved.

## Only when you use a feature

- **Search:** what you type into the address bar goes to your search engine when you search; with search suggestions
  on, also while you type.
- **Location:** only when a website asks and you allow it. webfox has no Google location key, so location lookups over
  the network do not work.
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
