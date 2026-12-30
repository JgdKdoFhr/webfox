# Contributing to webfox

Thanks for your interest! webfox is an early-stage, spare-time project. Contributions of all sizes help, and you do
not need to be a Gecko expert.

By taking part you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Where help is most useful right now

- **Testing on other TVs**: install a test build in Developer Mode ([docs/TESTING.md](docs/TESTING.md)) and file a
  [device report](../../issues/new?template=device-report.yml) with model, webOS version, webfox version and the log.
- **webOS knowledge**: LG's `wl_webos_shell`, surface groups, input, media pipelines on different webOS versions.
- **Gecko widget work** (`widget/gtk`): the direct-surface mode for compositors without `wl_subcompositor`.
- **Memory**: Firefox has to fit into the 0.7-1 GB a TV leaves to apps, shared with the TV's own services.
- **Docs**: anything you had to figure out yourself is worth writing down.

Questions go to [Discussions](../../discussions), not issues (see [SUPPORT.md](SUPPORT.md)).

## Development setup

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). Everything installs project-locally under `.tools/` via
`tools/setup.sh` and is activated by direnv; nothing system-wide except the direnv binary.

## How changes are made

Every change goes through a pull request, the maintainer's own included; nobody pushes directly. That way everyone can
see what changed and why. Development happens on `develop`; `main` only receives releases.

1. Open an issue first, or pick an existing one: what should change, and why. For bigger changes, wait until we agree
   on the approach.
2. Fork, create a branch from `develop`, make your change.
3. Test it: `tests/run.py` for the desktop build, `tools/remote-test.py` for changes to the remote's keys; on a TV if
   your change affects the webOS build (say which model).
4. Open a pull request into `develop`, link the issue ("Fixes #123") and fill in the template. CI must be green.
   Don't base a pull request on another open one: squash merges make the second one conflict. Wait for the first to be
   merged, or put both changes into one.
5. Pull requests are squash-merged: the PR title becomes the commit title, so make it descriptive.

### Patches to upstream projects

- **Firefox**: work in the Firefox source tree (`tools/firefox-source.sh fetch`), one commit per logical change with a
  clear message, then `tools/firefox-source.sh export` writes `patches/firefox/`. Commit those patch files. Use your
  GitHub noreply address in that tree and no extra trailers with e-mail addresses: the patch files contain them, and
  CI accepts only GitHub noreply addresses in the repository.
- **GTK and the other libraries**: patches live in `patches/<project>/` and are generated reproducibly where possible
  (`patches/gtk/make-patch.py`); `tools/check-patches.sh` must pass.
- Keep patches small and focused; changes that make sense upstream should eventually be offered there.

## Ground rules

- **No personal data** in the repo: no IP or MAC addresses, device names, keys, dev-mode tokens, home directory paths.
  Machine-specific settings belong in `.envrc.local` (git-ignored). CI checks for this.
- **Document what you switch off.** A change that switches a feature off or makes it smaller (a pref, a build option,
  a removed file, a launcher setting) adds it to [docs/FEATURES.md](docs/FEATURES.md): what users notice, why, and how
  to switch it back on. CI checks for this (`tools/check-features-doc.sh`).
- **No Firefox branding** (name, logo) for builds: Mozilla's trademark policy does not allow it for modified builds.
  See [TRADEMARKS.md](TRADEMARKS.md).
- **AI-assisted contributions** are allowed if you say so in the PR (which parts, which tool) and have tested the
  change yourself. Untested, unreviewed AI output will be closed. How the project itself uses AI:
  [AI-DISCLOSURE.md](AI-DISCLOSURE.md).
- **Security problems** are reported privately, never in issues: [SECURITY.md](SECURITY.md).

## Licensing

- Code you contribute is licensed under [MPL-2.0](LICENSE), like Firefox (you keep your copyright).
- Patches to upstream projects are licensed under that project's license (e.g. LGPL-2.1-or-later for GTK).
- Brand assets in `branding/` are CC0.

No CLA and no sign-off line are required.
