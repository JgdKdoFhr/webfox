# Maintaining webfox

Notes for maintainers: how issues are triaged, ready-made replies, and what to do when the project suddenly gets a
lot of attention. Commands use the GitHub CLI (`gh`) from the repository root.

## Triage

New issues get the `triage` label from the issue forms. Going through them:

1. **Duplicate?** Close with the duplicate reply, link the original, add `duplicate`.
2. **Not a webfox problem?** Firefox bug (also in official Firefox ESR) or LG/webOS problem: `upstream`, close with
   the upstream reply. Question instead of a bug: convert to a discussion (issue menu: *Convert to discussion*).
3. **Missing information?** Ask, add `needs-info`. No answer after 14 days: close (it can always be reopened).
4. **Valid:** remove `triage`, add an `area:*` label; `good first issue` if it is small and well described.
5. **Device reports:** add `compat:works` or `compat:broken`, update the compatibility list in the README, close.

Security reports never go through issues; if one is posted publicly, copy the essentials into a private advisory,
then delete the issue (or edit out the details) and tell the reporter why.

## Saved replies

GitHub stores saved replies per user (Settings > Saved replies); copy these there.

**Needs log**
> Thanks for the report! To look into it we need the log: on the TV it is `/tmp/webfox.log` (over the developer-mode
> SSH connection, e.g. with webOS Dev Manager). Please paste it here, after removing anything personal.

**Duplicate**
> Thanks! This is already tracked in #NUMBER, so I'm closing this one - please add a thumbs-up and any new details
> there; that helps us prioritise.

**Upstream (Firefox)**
> This also happens in official Firefox ESR, so it's a Firefox bug rather than a webfox one. Please report it to
> Mozilla at https://bugzilla.mozilla.org - feel free to link the report here, and we'll pick up the fix with the next
> ESR update.

**Unsupported TV**
> Thanks for testing! webfox currently targets webOS VERSION and newer in Developer Mode; MODEL runs webOS X, which
> lacks WHAT. We'll keep this open as a device report in case support becomes possible.

**Question, not a bug**
> Thanks! This is a question rather than a bug, so I'm moving it to Discussions (Q&A), where others can find the
> answer too.

**AI-generated PR without testing**
> Thanks for the contribution! We welcome AI-assisted changes, but they need to be disclosed and tested by the
> contributor (see CONTRIBUTING.md and AI-DISCLOSURE.md). Please tell us how you tested this, and on which TV if it
> affects the TV build.

## When a wave of attention hits

Signs: dozens of new issues a day, many duplicates, heated threads. The goal is to keep the issue tracker usable
and yourself sane; nothing has to be answered the same day.

- **Pin a "Known issues / FAQ" issue** (already exists, keep it current) and point people to it.
- **Limit interactions temporarily** (stops new users from commenting/opening issues; 24h, 3 days, 1 week, 1 or 6
  months):
  `gh api -X PUT repos/{owner}/{repo}/interaction-limits -f limit=existing_users -f expiry=three_days`
  (`collaborators_only` is stricter; remove with `gh api -X DELETE repos/{owner}/{repo}/interaction-limits`)
- **Lock a heated thread:** `gh issue lock NUMBER --reason too_heated`
- **Pause Renovate** so its PRs don't add noise: set `"enabled": false` in `renovate.json` (or tick the checkbox
  in the Dependency Dashboard issue), revert later.
- **Bulk-close duplicates** of one topic: search, then close each with the duplicate reply. Don't feel obliged to
  answer every comment.
- **Ask for help:** active, friendly contributors can get the *Triage* role (Settings > Collaborators) - it allows
  labelling, closing and converting issues, but no code changes.

## Changes

Every change, the maintainer's included, has an issue (what and why) and goes into `develop` through a pull request that
links it ("Fixes #n" closes the issue, because `develop` is the default branch). No direct pushes, also not for docs or
typos.

- `develop`: all development; pull requests are squash-merged.
- `main`: only releases, merged from `develop` with a **merge commit**. A squash merge would let the branches drift apart.
- Rulesets for both branches enforce pull requests and the merge method. That `main` only gets releases from `develop`
  is up to the maintainer.
- One pull request at a time for changes that build on each other: a pull request based on another open one conflicts
  as soon as the first is squash-merged.

GitHub builds the TV package by itself: on every push to `develop` and to branches named `feat/…`, `fix/…` or `ci/…`
that changes something in the package or its build (the list is in `firefox-webos-hosted.yml`), and for release tags. A
newer push to the same branch replaces the running build. With a filled cache it takes about 15 minutes. By hand, for
example for another branch: `gh workflow run firefox-webos-hosted.yml --ref <branch>`. `tools/beta-ipk.sh <commit>`
fetches and checks the package.

**Caches:** CI may reuse finished parts for pull requests and test builds (the GTK libraries, keyed by everything they
are built from; compiled Firefox objects through sccache). Builds for release tags compile everything from scratch, so that nothing stale ends up in a
published package. Keep it that way when adding a cache.

### Testing on the TV

A test that decides about a release or a beta must run webfox the way users get it:

- The CI package, not a local build. Help > About shows the version and the commit; compare both.
- No debug settings: `/media/developer/temp/webfox-debug.env` must not exist on the TV. It can switch on GPU
  rendering or logging, which users don't have. Its lines show up in `/tmp/webfox.log` as `debug env:`.
- webfox restarted after the installation; check the log for crashes and a clean exit afterwards.

## Versions

webfox's own version (`WEBFOX_VERSION` in `deps/versions.env`) follows [semantic versioning](https://semver.org/),
separate from the Firefox ESR version it is built on.

- While webfox is in development it stays at `0.MINOR.PATCH` (in semver, anything may change before 1.0):
  - MINOR for new features or changed behaviour: a new setting, something switched off, a new Firefox ESR base;
  - PATCH for builds with fixes only.
- `1.0.0` once webfox installs from Homebrew Channel and the tester feedback has settled.
- webOS accepts only plain `x.y.z` app versions, so there is no `0.2.0-beta.1`. A beta is a normal version whose
  GitHub release is marked as a pre-release (tag `v0.2.0`).
- Every IPK that leaves the build machine gets a new version: webOS may skip installing a package whose version is
  already installed, and testers report by version.
- The About dialog and the first line of `/tmp/webfox.log` show version and commit, e.g. `webfox 0.2.0 (c0c17f3)`.
  A `-dirty` suffix marks a local build with uncommitted changes; never hand those out.

## Beta builds for testers

Releases are public, so testers normally use those. For a build between two releases:

1. Raise `WEBFOX_VERSION` (see above) in a pull request into `develop`, merge it, start a test build (see "Changes")
   and wait for it to pass.
2. Test that build on a TV.
3. `tools/beta-ipk.sh <commit>` downloads the CI artifact, checks it (app ID, version, commit, no personal data)
   and writes the IPK, its SHA-256 and the tester guide [TESTING.md](TESTING.md) to `$FXW_BETA_OUT`. Keep the guide's
   "Known limits" current. Only CI builds go out: local builds contain the build machine's home directory in Firefox's
   debug strings. CI keeps packages for 14 days; for an older commit, rebuild it first: `gh run rerun <run id>` runs
   the same commit again.
4. Hand it out; track testers and results in the testing issue (#52: TV model, webOS version, build; no names or
   contact details), and file what they find as separate issues.

## Releases

1. In [CHANGELOG.md](../CHANGELOG.md), move the entries under "Unreleased" into a section for the new version, with
   the date. `WEBFOX_VERSION` must already be that version (see "Versions").
2. Merge that into `develop` as a pull request. If the Firefox side changed, start a test build and try it on a TV
   first. Then open a pull request from `develop` into `main` ("webfox 0.4.0") and merge it with a merge commit.
3. Tag that merge commit on `main` and push the tag: `git tag -a v0.4.0 <commit> -m "webfox 0.4.0" && git push origin v0.4.0`.
   The `release` workflow does the rest in about 1.5 hours: it checks that the tag is on `main` and matches
   `WEBFOX_VERSION` and the changelog, builds from scratch, checks the package with `tools/beta-ipk.sh`, signs
   a proof of origin for it (build provenance attestation, public and permanent) and creates a **draft** release with
   the IPK, its SHA-256 and the changelog section; below it GitHub lists the pull requests merged since the last
   release (their titles, so make them descriptive). Versions before 1.0.0 are marked as pre-releases.
4. Test the IPK from the draft on a TV (`gh release download v0.4.0`, see "Testing on the TV"), check its origin
   (`gh attestation verify`, command in [TESTING.md](TESTING.md), "Install"), read the notes, and publish the draft by hand.
   If the test fails, delete the draft and release the fix under the next version number. Version tags can't be
   moved or deleted (ruleset "version tags"), so check the commit before pushing one.

## Homebrew Channel

Not listed yet (#87). Every release after 0.3.0 has a `io.github.jgdkdofhr.webfox.manifest.json`
(`tools/homebrew-manifest.sh`), and the draft of the entry is in [webos/homebrew](../webos/homebrew). It gets
submitted once, as a pull request to [webosbrew/apps-repo](https://github.com/webosbrew/apps-repo); after that,
Homebrew Channel takes new versions from the latest release by itself.

- GitHub's "latest release" skips pre-releases, so releases must be published without that mark from then on.
- `webosRelease` is the oldest version webfox was tested on.
- Check a package with their tool before submitting: `webosbrew-ipk-verify --details <ipk>` from
  [dev-toolbox-cli](https://github.com/webosbrew/dev-toolbox-cli).

## Going public

Done on 2026-12-29; kept as a record.

The switch from a private to a public repository, in this order (#55). `tools/gh-go-public.sh` does the API steps;
without `--apply` it only shows them.

**Before** (owner decision: without waiting for tester reports; a TV check of the current build if possible):

1. Take what testers or the release need from CI first: `tools/beta-ipk.sh` for the IPK, the `release` workflow for a
   tag. Step 3 deletes the runs together with their artifacts.
2. Read the issues and comments written since the last scan in #55 for IP addresses, host names, home paths, emails
   and tester names.
3. `tools/gh-go-public.sh before --apply`: removes the self-hosted runner from the repository and deletes every run
   that had a job on it. Their logs show the build machine's home directory and name, and the logs of a public
   repository are public. Runs on GitHub's runners stay. The runner software on the build machine can stay
   installed (unregistered) as the fallback (#29).

**Switch:** Settings → General → Danger Zone → Change repository visibility → Public. From then on
`firefox-webos-hosted` builds on GitHub's runners and `firefox-webos` (self-hosted) skips itself.

**After:**

4. `tools/gh-go-public.sh after --apply`: private vulnerability reporting (#30, `SECURITY.md` points to it), secret
   scanning with push protection, owner approval for workflows from all outside contributors' forks, and the rulesets
   `main` and `develop`: no deletion or force push, changes by pull request with green `lint` and `secrets` checks; the owner
   (admin role) can bypass them only inside a pull request. It also starts the first `firefox-webos-hosted` build.
5. Settings → General → Social preview: upload `branding/social-preview.png` (#31; no API).
6. Record the duration and disk use of that first hosted build in #29. Only if it does not fit (6 hours, disk):
   set up a private build repository with the self-hosted runner, as the fallback.
7. README: point the "Firefox for webOS" badge to `firefox-webos-hosted.yml`.
8. Check `https://github.com/JgdKdoFhr/webfox` while logged out: README, issues, Actions logs, no draft releases.
