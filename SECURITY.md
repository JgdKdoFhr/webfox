# Security policy

webfox is in early development: there are no public releases yet (a private beta runs with a few testers), and the
security model (sandboxing, update mechanism) is not finished. Reports are still very welcome.

## Reporting a vulnerability

**Please do not open a public issue.** Use the **Report a vulnerability** button in this repository's Security tab
(GitHub private vulnerability reporting). Only the maintainer sees the report, and we can work on a fix and an advisory
together there.

Please include what you found, how to reproduce it, the TV model and webOS version (if relevant) and the webfox
version or commit.

What to expect: an acknowledgement within 7 days. webfox is maintained in spare time, so fixes may take longer; you
will be kept informed, and credited in the advisory unless you prefer not to be.

## What belongs where

| Problem in | Report to |
|---|---|
| webfox's own code: launcher, packaging, the GTK/webOS patches, the Gecko direct-surface changes, CI | here (private report) |
| Gecko / Firefox itself (also reproducible in official Firefox ESR) | [Mozilla](https://www.mozilla.org/security/bug-bounty/) - their bug bounty may apply |
| GTK, glib, cairo and other bundled libraries (also reproducible upstream) | the upstream project; tell us too, so we can update the bundled version |
| webOS, the TV firmware or LG's developer mode | [LG](https://lgsecurity.lge.com) |

## Known limitations (not vulnerabilities)

These are known and tracked; reports about them are not needed:

- Firefox's process sandboxes are currently disabled on webOS (the app jail has no user namespaces); content
  processes run with the app's permissions inside LG's jail. webfox says so in a warning bar at every start
  ("Don't show again" hides it).
- Firefox ESR security updates reach webfox with a delay: Renovate proposes each update, and every build is tested
  on a TV before it is handed out. Do not use development builds for sensitive browsing.
- Apps installed in Developer Mode run with the developer-mode app permissions LG grants; webfox cannot change that.

## Supported versions

Only the latest commit on `main` and the latest beta or release build receive fixes.
